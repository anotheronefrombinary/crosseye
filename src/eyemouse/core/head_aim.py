"""Turn head angles into cursor movement. Several candidates behind one interface.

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

    def hold(self, t: float, yaw: float, pitch: float) -> None:
        """Take the sample but do not move. Where the head went meanwhile counts on the next update."""

    @property
    def speed(self) -> float:
        """Head speed at the last sample, in degrees per second (filtered)."""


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
            _Base.reset(self)  # the filters only; what else is forgotten is up to _on_restart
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

    @property
    def speed(self) -> float:
        return math.hypot(self._fy.speed, self._fp.speed)

    def hold(self, t: float, yaw: float, pitch: float) -> None:
        # The filters keep running; the anchor (where the cursor stands, in head angle) stays.
        self._filtered(t, yaw, pitch)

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
        return c.gain_slow_px_per_deg + (c.gain_fast_px_per_deg - c.gain_slow_px_per_deg) * float(
            s**c.curve_exponent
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


class PrismAim(_Base):
    """Position-like with a precision zone. See PrismAimConfig.

    `_offset` is how far (in degrees of head angle) the cursor is behind the place a plain
    constant-gain mapping would have put it. Slow movement adds to it, up to a limit; fast
    movement pays it back.
    """

    def __init__(self, cfg: AimConfig) -> None:
        super().__init__(cfg)
        self._anchor: tuple[float, float] | None = None
        self._offset = (0.0, 0.0)
        self._share = 0.0  # how far the gain is between slow (0) and full (1)
        self._run = 0.0  # degrees travelled in the current movement

    def _on_restart(self) -> None:
        # After a gap in the samples the cursor normally starts again from where it stands.
        # With keep_aligned the anchor stays, so the head movement made during the gap counts.
        self._share = self._run = 0.0
        if not self.cfg.keep_aligned:
            self._anchor = None
            self._offset = (0.0, 0.0)

    def reset(self) -> None:
        super().reset()
        self._anchor = None
        self._offset = (0.0, 0.0)
        self._share = self._run = 0.0

    def hold(self, t: float, yaw: float, pitch: float) -> None:
        super().hold(t, yaw, pitch)
        self._share = self._run = 0.0  # whatever comes after a hold is a new movement

    @property
    def offset_deg(self) -> tuple[float, float]:
        return self._offset

    def update(self, t: float, yaw: float, pitch: float) -> tuple[float, float]:
        f = self._filtered(t, yaw, pitch)
        if f is None:
            return 0.0, 0.0
        fy, fp, dt = f
        if self._anchor is None:
            self._anchor = (fy, fp)
            return 0.0, 0.0
        c = self.cfg.prism
        ay, ap = self._anchor
        oy, op = fy - ay, fp - ap
        dist = math.hypot(oy, op)
        if dist <= c.dead_band_deg:
            self._share = self._run = 0.0  # the head stands still: the next movement starts fine
            return 0.0, 0.0
        k = (dist - c.dead_band_deg) / dist
        dyaw, dpitch = oy * k, op * k
        self._anchor = (ay + dyaw, ap + dpitch)

        speed = math.hypot(self._fy.speed, self._fp.speed)
        s = (speed - c.speed_slow_deg_s) / (c.speed_fast_deg_s - c.speed_slow_deg_s)
        s = min(max(s, 0.0), 1.0)
        if c.run_full_deg > 0.0:
            # The start of every movement is fine, however quick it is.
            self._run = self._run + math.hypot(dyaw, dpitch) if speed > c.speed_slow_deg_s else 0.0
            ramp = (self._run - c.run_start_deg) / (c.run_full_deg - c.run_start_deg)
            s = min(s, max(ramp, 0.0))
        if c.rise_s > 0.0:
            # Speed has to last before it counts; slowing down counts at once.
            s = min(s, self._share + dt / c.rise_s)
        self._share = s
        scale = c.slow_scale + (1.0 - c.slow_scale) * s
        my, mp = dyaw * scale, dpitch * scale  # what the cursor follows, in degrees
        ox, oq = self._offset[0] + dyaw - my, self._offset[1] + dpitch - mp
        # Never further behind than the limit: beyond it the cursor follows one to one.
        mag = math.hypot(ox, oq)
        if mag > c.max_offset_deg:
            over = (mag - c.max_offset_deg) / mag
            my, mp = my + ox * over, mp + oq * over
            ox, oq = ox * (1 - over), oq * (1 - over)
            mag = c.max_offset_deg
        # Moving fast: give the offset back, a little with every degree travelled.
        if s >= 1.0 and mag > 0.0:
            give = min(mag, c.recover_share * math.hypot(dyaw, dpitch)) / mag
            my, mp = my + ox * give, mp + oq * give
            ox, oq = ox * (1 - give), oq * (1 - give)
        self._offset = (ox, oq)
        sx, sy = self._signs()
        return sx * c.px_per_deg * my, sy * c.px_per_deg * c.vertical_scale * mp


def make_aim(cfg: AimConfig) -> HeadAim:
    if cfg.mode == "relative":
        return RelativeAim(cfg)
    if cfg.mode == "prism":
        return PrismAim(cfg)
    if cfg.mode == "joystick":
        return JoystickAim(cfg)
    if cfg.mode == "absolute":
        # Head angle maps straight to cursor position: the mouse-like mapping with one fixed gain.
        g = cfg.absolute_px_per_deg
        fixed = replace(cfg.relative, gain_slow_px_per_deg=g, gain_fast_px_per_deg=g, dead_band_deg=0.03)
        return RelativeAim(replace(cfg, relative=fixed))
    raise ValueError(f"unknown aim mode {cfg.mode!r}; use 'relative', 'prism', 'joystick' or 'absolute'")
