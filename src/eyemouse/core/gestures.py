"""Face gestures as switches. Pure: timestamps and numbers in, on/off out."""

from __future__ import annotations

import math

from eyemouse.config import ChannelConfig
from eyemouse.core.types import FaceSample


def signal(name: str, s: FaceSample, eye_bias: float = 0.0) -> float:
    """The number a channel watches.

    A wink is measured as the difference between the two eyes, not as one eye's closure:
    a blink closes both eyes and leaves the difference near zero. `eye_bias` is the
    difference this person shows with both eyes open (see EyeBias); it is taken out.
    """
    if name == "wink_left":
        return s.blink_left - s.blink_right - eye_bias
    if name == "wink_right":
        return s.blink_right - s.blink_left + eye_bias
    if name == "mouth":
        return s.jaw_open
    if name == "brow":
        return s.brow_up
    raise ValueError(f"unknown gesture {name!r}")


class EyeBias:
    """The left-minus-right eye score a person shows at rest, followed slowly.

    The two eyes rarely score the same when open (one recording sat at +0.03 to +0.04 for
    minutes), and that offset would otherwise count as part of a wink. Values far from the
    current level (a wink) are ignored, unless that lasts so long that the level itself
    must have changed.
    """

    GATE = 0.04
    TAU_S = 2.0
    RELEARN_S = 5.0

    def __init__(self) -> None:
        self.value = 0.0
        self._last_t: float | None = None
        self._far_since: float | None = None

    def update(self, t: float, diff: float) -> float:
        if self._last_t is None:
            self.value, self._last_t = diff, t
            return self.value
        dt, self._last_t = max(t - self._last_t, 0.0), t
        if abs(diff - self.value) <= self.GATE:
            self._far_since = None
            self.value += (diff - self.value) * (1 - math.exp(-dt / self.TAU_S))
        elif self._far_since is None:
            self._far_since = t
        elif t - self._far_since >= self.RELEARN_S:
            self.value, self._far_since = diff, None
        return self.value


class Switch:
    """Turns a noisy signal into on/off with a hold time and hysteresis.

    `onset_t` is when the signal first crossed the threshold, which is earlier than the
    moment the switch reports "on". Time-based, so it behaves the same at any frame rate.
    """

    def __init__(self, cfg: ChannelConfig) -> None:
        self.cfg = cfg
        self.on = False
        self.onset_t = -math.inf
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
