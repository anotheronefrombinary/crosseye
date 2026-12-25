"""Turn head angles into cursor movement. Two candidates behind one interface.

Both take timestamped yaw and pitch in degrees and return a cursor delta in
pixels. Neither knows about cameras, screens or the operating system.

Sign convention (measured in M0, confirmed live by the user in M1): turning the
head towards screen-right lowers yaw, and nodding down raises pitch.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Protocol

from eyemouse.config import AimConfig
from eyemouse.core.filters import OneEuroFilter


class HeadAim(Protocol):
    def reset(self) -> None:
        """Forget history. The next sample becomes the new starting point (and neutral pose)."""

    def update(self, t: float, yaw: float, pitch: float) -> tuple[float, float]:
        """Return the cursor movement (dx, dy) in pixels for this sample."""


class _Base:
    def __init__(self, cfg: AimConfig) -> None:
        self.cfg = cfg
        f = cfg.filter
        self._fy = OneEuroFilter(f.min_cutoff_hz, f.beta, f.d_cutoff_hz)
        self._fp = OneEuroFilter(f.min_cutoff_hz, f.beta, f.d_cutoff_hz)
        self._t: float | None = None
        self._raw: tuple[float, float] | None = None

    def reset(self) -> None:
        self._fy.reset()
        self._fp.reset()
        self._t = None
        self._raw = None

    def _filtered(self, t: float, yaw: float, pitch: float) -> tuple[float, float, float] | None:
        """Filtered (yaw, pitch, dt), or None when this sample only (re)starts the history."""
        cfg = self.cfg
        glitch = self._raw is not None and (
            abs(yaw - self._raw[0]) > cfg.max_step_deg or abs(pitch - self._raw[1]) > cfg.max_step_deg
        )
        gap = self._t is not None and (t - self._t > cfg.max_gap_s or t <= self._t)
        if self._t is None or glitch or gap:
            self.reset()
            self._on_restart()
            self._t, self._raw = t, (yaw, pitch)
            self._fy(t, yaw)
            self._fp(t, pitch)
            return None
        dt = t - self._t
        self._t, self._raw = t, (yaw, pitch)
        return self._fy(t, yaw), self._fp(t, pitch), dt

    def _on_restart(self) -> None:
        pass

    def _signs(self) -> tuple[float, float]:
        return (1.0 if self.cfg.invert_x else -1.0), (-1.0 if self.cfg.invert_y else 1.0)


class RelativeAim(_Base):
    """Mouse-like: the cursor moves by the change in head angle times a speed-dependent gain.

    Slow head movement uses a low gain (pixel-level control); fast movement uses a
    high gain (crossing the screen). A small dead band removes jitter at rest.
    """

    def __init__(self, cfg: AimConfig) -> None:
        super().__init__(cfg)
        self._anchor: tuple[float, float] | None = None

    def _on_restart(self) -> None:
        self._anchor = None

    def _gain(self, speed: float) -> float:
        c = self.cfg.relative
        s = (speed - c.speed_slow_deg_s) / (c.speed_fast_deg_s - c.speed_slow_deg_s)
        s = min(max(s, 0.0), 1.0)
        return (
            c.gain_slow_px_per_deg + (c.gain_fast_px_per_deg - c.gain_slow_px_per_deg) * s**c.curve_exponent
        )

    def update(self, t: float, yaw: float, pitch: float) -> tuple[float, float]:
        f = self._filtered(t, yaw, pitch)
        if f is None:
            return 0.0, 0.0
        fy, fp, _dt = f
        if self._anchor is None:
            self._anchor = (fy, fp)
            return 0.0, 0.0
        # Dead band: the anchor is dragged behind the filtered angle at a fixed distance.
        ay, ap = self._anchor
        oy, op = fy - ay, fp - ap
        dist = math.hypot(oy, op)
        band = self.cfg.relative.dead_band_deg
        if dist <= band:
            return 0.0, 0.0
        k = (dist - band) / dist
        dyaw, dpitch = oy * k, op * k
        self._anchor = (ay + dyaw, ap + dpitch)
        gain = self._gain(math.hypot(self._fy.speed, self._fp.speed))
        sx, sy = self._signs()
        return sx * gain * dyaw, sy * gain * self.cfg.relative.vertical_scale * dpitch


class JoystickAim(_Base):
    """Joystick-like: the head's offset from a neutral pose sets the cursor speed.

    The neutral pose is the pose at the first sample after reset().
    """

    def __init__(self, cfg: AimConfig) -> None:
        super().__init__(cfg)
        self._neutral: tuple[float, float] | None = None

    def _on_restart(self) -> None:
        # A gap or glitch keeps the neutral pose; only reset() clears it.
        pass

    def reset(self) -> None:
        super().reset()
        self._neutral = None

    def update(self, t: float, yaw: float, pitch: float) -> tuple[float, float]:
        keep = self._neutral
        f = self._filtered(t, yaw, pitch)  # may call reset() on a gap or glitch
        if f is None:
            self._neutral = keep if keep is not None else (yaw, pitch)
            return 0.0, 0.0
        fy, fp, dt = f
        assert self._neutral is not None
        c = self.cfg.joystick
        sx, sy = self._signs()
        ox = sx * (fy - self._neutral[0])
        oy = sy * (fp - self._neutral[1]) * c.vertical_scale
        mag = math.hypot(ox, oy)
        if mag <= c.dead_zone_deg:
            return 0.0, 0.0
        speed = min(c.speed_px_s_per_deg * (mag - c.dead_zone_deg) ** c.exponent, c.max_speed_px_s)
        return ox / mag * speed * dt, oy / mag * speed * dt


def make_aim(cfg: AimConfig) -> HeadAim:
    if cfg.mode == "relative":
        return RelativeAim(cfg)
    if cfg.mode == "joystick":
        return JoystickAim(cfg)
    if cfg.mode == "absolute":
        # Head angle maps straight to cursor position: the mouse-like mapping with one fixed gain.
        g = cfg.absolute_px_per_deg
        fixed = replace(cfg.relative, gain_slow_px_per_deg=g, gain_fast_px_per_deg=g, dead_band_deg=0.03)
        return RelativeAim(replace(cfg, relative=fixed))
    raise ValueError(f"unknown aim mode {cfg.mode!r}; use 'relative', 'joystick' or 'absolute'")
