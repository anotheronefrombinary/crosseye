"""All tunable values, in one typed and documented place.

Units are in the field names: `_s` seconds, `_deg` degrees, `_px` physical pixels.
Angles come from the MediaPipe face transformation matrix.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FilterConfig:
    """One Euro filter on head angles (Casiez et al. 2012)."""

    min_cutoff_hz: float = 1.2  # lower = steadier at rest, more lag
    beta: float = 0.12  # higher = less lag when moving fast (per deg/s)
    d_cutoff_hz: float = 3.0  # smoothing of the speed estimate


@dataclass(frozen=True)
class RelativeAimConfig:
    """Mouse-like head aiming: the cursor moves by the change in head angle."""

    dead_band_deg: float = 0.06  # head changes smaller than this never move the cursor
    gain_slow_px_per_deg: float = 6.0  # used below speed_slow: pixel-level control
    gain_fast_px_per_deg: float = 110.0  # used above speed_fast: crossing the screen
    speed_slow_deg_s: float = 3.0
    speed_fast_deg_s: float = 15.0  # full gain at an ordinary head turn, not only a flick
    curve_exponent: float = 2.0  # 1 = gain rises in a straight line with speed, 2 = slow start
    vertical_scale: float = 1.3  # nodding is harder than turning


# Gain curves for the relative mode, compared on the same simulated head turns and the
# recorded M0 fixations (numbers in docs/decisions.md).
RELATIVE_PROFILES: dict[str, RelativeAimConfig] = {
    "precise": RelativeAimConfig(speed_fast_deg_s=30.0),  # first version: needs a hard flick
    "balanced": RelativeAimConfig(),
    "fast": RelativeAimConfig(speed_slow_deg_s=2.0, speed_fast_deg_s=12.0, curve_exponent=1.0),
}


@dataclass(frozen=True)
class JoystickAimConfig:
    """Joystick-like head aiming: the offset from neutral sets the cursor speed."""

    dead_zone_deg: float = 1.2  # no movement while the head is this close to neutral
    speed_px_s_per_deg: float = 60.0  # cursor speed one degree outside the dead zone
    exponent: float = 1.8  # how quickly speed grows with offset
    max_speed_px_s: float = 2500.0
    vertical_scale: float = 1.3


@dataclass(frozen=True)
class AimConfig:
    mode: str = "relative"  # "relative", "joystick" or "absolute"
    absolute_px_per_deg: float = 64.0  # "absolute" mode: 30 degrees of yaw spans 1920 px
    invert_x: bool = False
    invert_y: bool = False
    max_gap_s: float = 0.25  # a longer gap between samples restarts aiming instead of jumping
    max_step_deg: float = 20.0  # a larger change between two samples is a tracking glitch
    filter: FilterConfig = field(default_factory=FilterConfig)
    relative: RelativeAimConfig = field(default_factory=RelativeAimConfig)
    joystick: JoystickAimConfig = field(default_factory=JoystickAimConfig)


@dataclass(frozen=True)
class SafetyConfig:
    face_lost_after_s: float = 0.25  # no usable face for this long: stop and release buttons
    face_return_after_s: float = 0.4  # the face must be back this long before control resumes
    max_yaw_deg: float = 40.0  # beyond this the pose estimate is not trusted
    max_pitch_deg: float = 35.0
    mouse_idle_resume_s: float = 0.8  # resume this long after the physical mouse stops
    cursor_mismatch_px: float = 8.0  # backstop: cursor found this far from where we put it
    eyes_closed_score: float = 0.5  # both blink scores at or above this count as closed
    eyes_closed_toggle_s: float = 2.0  # hold both eyes closed this long to pause or resume
    eyes_closed_gap_s: float = 0.15  # the closed-eyes timer survives dropouts this short
    eyes_closed_freeze_s: float = 0.25  # stop the cursor once both eyes have been closed this long
    admin_poll_s: float = 0.5  # how often to check for an administrator window
    watchdog_timeout_s: float = 1.5  # watchdog releases buttons after this much silence


@dataclass(frozen=True)
class CameraConfig:
    index: int = 0
    min_fps: float = 24.0  # a capture mode must really deliver this to be chosen
    reopen_every_s: float = 1.0


@dataclass(frozen=True)
class HotkeyConfig:
    """Global hotkeys as (modifiers, virtual key). Defaults: Ctrl+Alt+P and Ctrl+Alt+C."""

    pause_modifiers: tuple[str, ...] = ("ctrl", "alt")
    pause_key: str = "P"
    recentre_modifiers: tuple[str, ...] = ("ctrl", "alt")
    recentre_key: str = "C"


@dataclass(frozen=True)
class Config:
    aim: AimConfig = field(default_factory=AimConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    sounds: bool = True
