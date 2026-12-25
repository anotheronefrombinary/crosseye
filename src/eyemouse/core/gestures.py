"""Face gestures as switches. Pure: timestamps and numbers in, on/off out."""

from __future__ import annotations

import math

from eyemouse.config import ChannelConfig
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

    def reset(self) -> None:
        self.on = False
        self._since = None

    @property
    def rising(self) -> bool:
        """The signal is above the threshold but has not been held long enough yet."""
        return not self.on and self._since is not None

    def update(self, t: float, value: float) -> str | None:
        """Returns "down" or "up" when the switch changes, else None."""
        if self.on:
            if value < self.cfg.off:
                self.on = False
                self._since = None
                return "up"
            return None
        if value >= self.cfg.on:
            if self._since is None:
                self._since = t
            if t - self._since >= self.cfg.hold_s:
                self.on = True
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
