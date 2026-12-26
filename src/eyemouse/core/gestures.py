"""Face gestures as switches. Pure: timestamps and numbers in, on/off out."""

from __future__ import annotations

import math
from collections import deque

from eyemouse.config import ChannelConfig, ClickConfig
from eyemouse.core.types import FaceSample


def signal(name: str, s: FaceSample) -> float:
    """The number a channel watches.

    A wink is measured as the difference between the two eyes, not as one eye's closure:
    a blink closes both eyes and leaves the difference near zero.
    """
    if name == "wink_left":
        return s.blink_left - s.blink_right
    if name == "wink_right":
        return s.blink_right - s.blink_left
    if name == "mouth":
        return s.jaw_open
    if name == "brow":
        return s.brow_up
    raise ValueError(f"unknown gesture {name!r}")


class Trust:
    """Whether the face scores can be believed on this frame.

    Measured on a real calibration recording: with the head turned towards the keyboard, the
    ceiling or far to one side, and in the first moments after the face is found again, the
    two eyes score very differently (up to 0.65) with no wink at all. Gestures are ignored
    there. The limits are relative to the pose the user had while calibrating.
    """

    def __init__(self, cc: ClickConfig) -> None:
        self.cc = cc
        self._since: float | None = None

    def reset(self) -> None:
        self._since = None

    def update(self, t: float, s: FaceSample) -> bool:
        if not s.face:
            self._since = None
            return False
        if self._since is None:
            self._since = t
        return (
            t - self._since >= self.cc.face_steady_s
            and abs(s.yaw - self.cc.rest_yaw_deg) <= self.cc.pose_yaw_deg
            and abs(s.pitch - self.cc.rest_pitch_deg) <= self.cc.pose_pitch_deg
        )


class Switch:
    """Turns a noisy signal into on/off with a hold time and hysteresis.

    `onset_t` is when the signal first crossed the threshold, which is earlier than the
    moment the switch reports "on". Time-based, so it behaves the same at any frame rate.
    """

    def __init__(self, cfg: ChannelConfig, max_gap_s: float = math.inf) -> None:
        self.cfg = cfg
        self.max_gap_s = max_gap_s
        self.on = False
        self.onset_t = -math.inf
        self._last_t = -math.inf
        self._since: float | None = None
        self._peak = 0.0
        self._rearm_below: float | None = None

    def reset(self) -> None:
        self.on = False
        self._since = None
        self._peak = 0.0
        self._rearm_below = None

    @property
    def rising(self) -> bool:
        """The signal is above the threshold but has not been held long enough yet."""
        return not self.on and self._since is not None

    def update(self, t: float, value: float) -> str | None:
        """Returns "down" or "up" when the switch changes, else None."""
        gap, self._last_t = t - self._last_t, t
        if not self.on and gap > self.max_gap_s:
            self._since = None  # frames were dropped: what the signal did meanwhile was not seen
        if self.on:
            # Released at half of this press's own peak (never below `off`): an eye that
            # reopens slowly after a strong wink does not stretch the press into a drag.
            self._peak = max(self._peak, value)
            if value < max(self.cfg.off, 0.5 * self._peak):
                self.on = False
                self._since = None
                self._rearm_below = max(self.cfg.off, 0.25 * self._peak)
                self._peak = 0.0
                return "up"
            return None
        if self._rearm_below is not None:
            # One wink can dip and rise again while the eye reopens. That is still one press:
            # a new one cannot begin until the signal has come most of the way back down.
            if value >= self._rearm_below:
                return None
            self._rearm_below = None
        if value >= self.cfg.on:
            if self._since is None:
                self._since = t
            if t - self._since >= self.cfg.hold_s:
                self.on = True
                self._peak = value
                self.onset_t = self._since
                return "down"
        else:
            self._since = None
        return None


class Dwell:
    """Fires once when the cursor has stayed within a small circle for long enough.

    It does not fire again until the cursor has left that circle, so a resting cursor
    produces one click, not a stream of them.
    """

    def __init__(self, seconds: float, radius_px: float) -> None:
        self.seconds = seconds
        self.radius = radius_px
        self._anchor: tuple[int, int] | None = None
        self._since = 0.0
        self._fired = True  # nothing fires until the cursor has moved once

    def reset(self) -> None:
        self._anchor = None
        self._fired = True

    def update(self, t: float, pos: tuple[int, int]) -> bool:
        if self._anchor is None:
            self._anchor, self._since = pos, t
            return False
        if math.hypot(pos[0] - self._anchor[0], pos[1] - self._anchor[1]) > self.radius:
            self._anchor, self._since, self._fired = pos, t, False
            return False
        if not self._fired and t - self._since >= self.seconds:
            self._fired = True
            return True
        return False


class EyeClosing:
    """True from the moment an eye starts to close until it is open again.

    A closing eye is a blink score that rises quickly. A fixed level would not do: lowered
    lids (looking down at the screen) and a turned head keep a score raised for as long as
    they last. So the rise is measured against the lowest score of the last moment, and the
    eye counts as open again when the score is back near where it started, or after `max_s`
    (longer closures are the business of the wink switches and the eyes-closed pause).
    """

    def __init__(self, on: float, off: float, rise_s: float, max_s: float) -> None:
        self.on, self.off, self.rise_s, self.max_s = on, off, rise_s, max_s
        self._past: deque[tuple[float, float, float]] = deque()
        self._since = 0.0
        self._level = (0.0, 0.0)
        self.closing = False

    def reset(self) -> None:
        self._past.clear()
        self.closing = False

    def update(self, t: float, s: FaceSample, may_start: bool = True) -> bool:
        if self.on <= 0.0:
            return False
        if self.closing:
            rise = max(s.blink_left - self._level[0], s.blink_right - self._level[1])
            if rise < self.off or t - self._since > self.max_s:
                self.reset()  # a new hold needs a new rise
            return self.closing
        while self._past and t - self._past[0][0] > self.rise_s:
            self._past.popleft()
        if self._past:
            level = (min(p[1] for p in self._past), min(p[2] for p in self._past))
            if may_start and max(s.blink_left - level[0], s.blink_right - level[1]) >= self.on:
                self.closing, self._since, self._level = True, t, level
        self._past.append((t, s.blink_left, s.blink_right))
        return self.closing
