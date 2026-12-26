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
    # Slow and fast gain only 2.7x apart (the others: 18x), so going out fast and coming back
    # slowly leaves the head much less turned.
    "even": RelativeAimConfig(gain_slow_px_per_deg=30.0, gain_fast_px_per_deg=80.0, curve_exponent=1.0),
}


@dataclass(frozen=True)
class PrismAimConfig:
    """Head angle maps to cursor position with one gain, and slow movement is scaled down for
    precision. The distance the cursor falls behind because of that is limited, and is given
    back while the head moves fast (offset recovery, after PRISM: Frees, Kessler and Kay 2007).
    The head therefore cannot end up turned away from where the cursor is."""

    px_per_deg: float = 64.0  # 30 degrees of yaw spans 1920 px
    slow_scale: float = 0.25  # share of the gain used for slow movement (16 px per degree)
    speed_slow_deg_s: float = 2.0  # at or below this: slow_scale
    speed_fast_deg_s: float = 10.0  # at or above this: full gain, and the offset is given back
    max_offset_deg: float = 4.0  # the cursor is never further than this behind the head
    recover_share: float = 0.5  # while fast: extra movement, as a share of the head movement
    dead_band_deg: float = 0.03
    vertical_scale: float = 1.3
    # Two candidates against the lurch at the target (docs/decisions.md, 2026-12-26): a short
    # head movement of a degree or so reaches 8 deg/s for a moment, and the gain followed it at
    # once (cursor 46 px/s, then 681 px/s, measured). Both are off at 0, which is the behaviour
    # before them.
    # "sustained": the gain may rise from slow to full no faster than over this many seconds
    # of fast movement. It falls at once.
    rise_s: float = 0.0
    # "distance": the gain stays slow for the first `run_start_deg` degrees of a movement and
    # reaches full at `run_full_deg`. A movement ends when the head is slower than
    # speed_slow_deg_s.
    run_start_deg: float = 0.0
    run_full_deg: float = 0.0


# The landing candidates by name, for the command line.
PRISM_LANDINGS: dict[str, PrismAimConfig] = {
    "now": PrismAimConfig(),
    "sustained": PrismAimConfig(rise_s=0.5),
    "distance": PrismAimConfig(run_start_deg=1.0, run_full_deg=3.0),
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
    mode: str = "prism"  # "prism", "relative", "joystick" or "absolute"
    # Raising the eyebrows tilts the tracked head angle (measured: -3.2 to -4.0 degrees of pitch
    # per unit of eyebrow score in three recordings). `eyemouse calibrate` measures it; the
    # controller takes it out before aiming. 0 = no correction.
    pitch_per_brow_deg: float = 0.0
    # A closing eye shifts the tracked head angle (measured: 0.2 to 1.7 degrees, sign not
    # constant, so it cannot be subtracted). The cursor is held from the moment a blink score
    # has risen by `eye_hold_on` within `eye_rise_s` until it is back within `eye_hold_off` of
    # where it started, at most `eye_hold_max_s`. The head movement made meanwhile is applied
    # when the hold ends. 0 for `eye_hold_on` switches it off, and off is the default: live, the
    # holds lasted a median 0.24 to 0.28 s and often the full 0.6 s (a tenth of the time), and
    # the user found aiming "way better" without (docs/decisions.md). `--eye-hold` uses 0.15.
    eye_hold_on: float = 0.0
    eye_hold_off: float = 0.08
    eye_rise_s: float = 0.2
    # Only while the head moves slower than this. Most blinks come during a head turn, where
    # a hold would be a freeze followed by a jump (measured: 26 of 39 holds over 100 px).
    eye_hold_below_deg_s: float = 10.0
    # A hold ends when the head angle has changed by more than this since the eye was open: a
    # closing eye explains up to 1.7 degrees, more is the head moving.
    eye_hold_max_move_deg: float = 2.0
    eye_hold_max_s: float = 0.6
    # Trial, "prism" mode only. Off: head movement past a screen edge, or made while the face
    # was not tracked, is dropped, so head and cursor end up related differently (pushing
    # against an edge re-aligns them by hand). On: it is remembered, so the same head angle
    # always means the same place on the screen, to within the prism lag. Pausing, recentring
    # and the physical mouse still start a new relation.
    keep_aligned: bool = False
    absolute_px_per_deg: float = 64.0  # "absolute" mode: 30 degrees of yaw spans 1920 px
    invert_x: bool = False
    invert_y: bool = False
    max_gap_s: float = 0.25  # a longer gap between samples restarts aiming instead of jumping
    max_step_deg: float = 20.0  # a larger change between two samples is a tracking glitch
    filter: FilterConfig = field(default_factory=FilterConfig)
    relative: RelativeAimConfig = field(default_factory=RelativeAimConfig)
    joystick: JoystickAimConfig = field(default_factory=JoystickAimConfig)
    prism: PrismAimConfig = field(default_factory=PrismAimConfig)


@dataclass(frozen=True)
class ChannelConfig:
    """One face gesture used as a switch. It is "on" after the signal has stayed at or above
    `on` for `hold_s`, and "off" again when the signal falls below `off`."""

    on: float
    off: float
    hold_s: float = 0.07  # winks: WINK_HOLD_S
    lookback_s: float = 0.15  # the click lands where the cursor was this long before the gesture began


# A wink clicks only when it is held this long. A quick wink cannot be told from a blink for
# the first user: the other eye closes almost as far. Held, the other eye reopens, and the
# difference between the eyes stays up (docs/decisions.md). The user chose "about half a second".
WINK_HOLD_S = 0.5


def _default_channels() -> dict[str, ChannelConfig]:
    # Starting values (docs/decisions.md). `eyemouse calibrate` replaces them with values
    # measured for the current user.
    return {
        "wink_left": ChannelConfig(on=0.2, off=0.1, hold_s=WINK_HOLD_S),
        "wink_right": ChannelConfig(on=0.2, off=0.1, hold_s=WINK_HOLD_S),
        "mouth": ChannelConfig(on=0.35, off=0.2, lookback_s=0.3),
        "brow": ChannelConfig(on=0.45, off=0.25, lookback_s=0.3),
    }


CLICK_SOURCES = ("none", "wink_left", "wink_right", "mouth", "brow", "dwell")


@dataclass(frozen=True)
class ClickConfig:
    """Which gesture does what. Every action can be given any source, or "none"."""

    left: str = "none"  # click, double click and drag
    right: str = "none"  # right click
    # A gesture held this long, counted from when it began, grabs (drag) instead of clicking.
    # It has to leave time to hear the "ready" tick of a held wink and open the eye again;
    # `eyemouse calibrate` measures how long the user takes and replaces this value.
    long_press_s: float = 1.5
    double_click_s: float = 0.5  # replaced by the system's double-click time at start
    # Two held winks cannot follow each other within the system's double-click time. A second
    # one that begins this soon after a click, at the same place, is sent as a double click
    # (two clicks). Starting values, not measured.
    double_window_s: float = 1.0
    double_radius_px: float = 30.0
    # A gesture counts only if the head stayed within this many degrees while it was being
    # held: a moving or turned head changes the eye scores by itself (measured: deliberate held
    # winks moved the head 0.1 to 2.4 degrees).
    gesture_max_move_deg: float = 3.0
    max_sample_gap_s: float = 0.25  # a hold is not believed across a longer gap between frames
    # Gestures count only while the head is within this many degrees of the resting pose
    # (measured by `eyemouse calibrate`) and the face has been tracked without a break.
    rest_yaw_deg: float = 0.0
    rest_pitch_deg: float = 0.0
    pose_yaw_deg: float = 20.0
    pose_pitch_deg: float = 15.0
    face_steady_s: float = 0.5
    settle_s: float = 0.2  # the cursor stays frozen this long after a gesture ends
    dwell_s: float = 1.0
    dwell_radius_px: float = 14.0
    key_click: bool = True  # the click hotkey sends a left click
    channels: dict[str, ChannelConfig] = field(default_factory=_default_channels)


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
    """Global hotkeys as (modifiers, virtual key). Defaults: Ctrl+Alt+P, Ctrl+Alt+C and Ctrl+Alt+K (click)."""

    pause_modifiers: tuple[str, ...] = ("ctrl", "alt")
    pause_key: str = "P"
    recentre_modifiers: tuple[str, ...] = ("ctrl", "alt")
    recentre_key: str = "C"
    click_modifiers: tuple[str, ...] = ("ctrl", "alt")
    click_key: str = "K"


@dataclass(frozen=True)
class Config:
    aim: AimConfig = field(default_factory=AimConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    click: ClickConfig = field(default_factory=ClickConfig)
    sounds: bool = True
