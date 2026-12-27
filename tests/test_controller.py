from eyemouse.config import AimConfig, Config
from eyemouse.core.controller import Controller
from eyemouse.core.head_aim import make_aim
from eyemouse.core.types import Button, FaceSample, State
from eyemouse.platform.base import Rect, clamp_to_displays
from tests.fakes import FakeAdapter

FPS = 30


def make(mode="relative"):
    cfg = Config(aim=AimConfig(mode=mode))
    ad = FakeAdapter()
    states: list[State] = []
    c = Controller(cfg, make_aim(cfg.aim), ad, on_state=lambda old, new: states.append(new))
    return c, ad, states


def feed(
    c,
    t0,
    seconds,
    yaw=lambda t: 0.0,
    pitch=lambda t: 0.0,
    blink=(0.0, 0.0),
    face=True,
    fps=FPS,
    camera_ok=True,
):
    t = t0
    for i in range(int(seconds * fps)):
        t = t0 + i / fps
        s = FaceSample(t, face, yaw(t - t0), pitch(t - t0), 0.0, blink[0], blink[1]) if camera_ok else None
        c.step(t, s, camera_ok)
    return t + 1 / fps


def activate(c, t=0.0):
    c.request_toggle()
    return feed(c, t, 0.2)


def test_starts_paused_and_makes_no_os_calls_while_paused():
    c, ad, _ = make()
    feed(c, 0.0, 3, yaw=lambda t: -10 * t)
    assert c.state is State.PAUSED
    assert ad.calls == []


def test_hotkey_toggle_activates_and_head_moves_cursor_right():
    c, ad, states = make()
    t = activate(c)
    assert c.state is State.ACTIVE
    feed(c, t, 1, yaw=lambda t: -10 * t)
    assert ad.pos[0] > 960 + 30
    assert ad.pos[1] == 600
    assert states == [State.ACTIVE]


def test_pause_stops_movement():
    c, ad, _ = make()
    t = activate(c)
    c.request_toggle()
    t = feed(c, t, 0.1)
    n = len(ad.calls)
    feed(c, t, 1, yaw=lambda t: -10 * t)
    assert c.state is State.PAUSED and len(ad.calls) == n


def test_normal_blink_does_not_pause_or_move():
    c, ad, _ = make()
    t = activate(c)
    t = feed(c, t, 0.3, blink=(0.9, 0.9))  # a slow blink
    feed(c, t, 0.5)
    assert c.state is State.ACTIVE and ad.moves == []


def test_eyes_closed_two_seconds_pauses_then_resumes_once_each():
    c, ad, states = make()
    t = activate(c)
    t = feed(c, t, 3.0, blink=(0.9, 0.9))  # held well past 2 s: must toggle once, not twice
    assert c.state is State.PAUSED
    t = feed(c, t, 1.0)
    t = feed(c, t, 2.2, blink=(0.9, 0.9))
    assert c.state is State.ACTIVE
    assert states == [State.ACTIVE, State.PAUSED, State.ACTIVE]


def test_eyes_closed_gesture_survives_missing_frames_and_a_flicker():
    c, _, _ = make()
    t = activate(c)
    for i in range(75):  # 2.5 s of closed eyes at 30 fps
        if i % 10 == 5:
            c.step(t, None, True)  # no new frame arrived in time: no information
        elif i == 33:
            c.step(t, FaceSample(t, True, 0, 0, 0, 0.45, 0.45), True)  # one frame just under the threshold
        else:
            c.step(t, FaceSample(t, True, 0, 0, 0, 0.9, 0.9), True)
        t += 1 / FPS
    assert c.state is State.PAUSED


def test_eyes_reopened_for_a_quarter_second_restarts_the_count():
    c, _, _ = make()
    t = activate(c)
    t = feed(c, t, 1.5, blink=(0.9, 0.9))
    t = feed(c, t, 0.25)
    feed(c, t, 1.5, blink=(0.9, 0.9))
    assert c.state is State.ACTIVE


def test_one_eye_closed_never_toggles_pause():
    c, _, _ = make()
    t = activate(c)
    feed(c, t, 4.0, blink=(0.9, 0.1))
    assert c.state is State.ACTIVE


def test_cursor_frozen_while_eyes_closed():
    c, ad, _ = make()
    t = activate(c)
    # The freeze starts after 0.25 s of closed eyes; from then on the head must not move the cursor.
    t = feed(c, t, 0.4, yaw=lambda t: -10 * t, blink=(0.9, 0.9))
    frozen_at = ad.pos
    feed(c, t, 1.0, yaw=lambda t: -4 - 10 * t, blink=(0.9, 0.9))
    assert ad.pos == frozen_at


def test_face_lost_stops_and_releases_held_button():
    c, ad, _ = make()
    t = activate(c)
    assert c.press(Button.LEFT)  # a drag in progress
    t = feed(c, t, 0.5, face=False)
    assert c.state is State.FACE_LOST
    assert ("button", Button.LEFT, False) in ad.calls
    assert c.held == frozenset()
    n = len(ad.moves)
    feed(c, t, 0.2, face=False, yaw=lambda t: -10 * t)
    assert len(ad.moves) == n


def test_face_returns_without_cursor_jump():
    c, ad, _ = make()
    t = activate(c)
    t = feed(c, t, 0.5, face=False)
    before = ad.pos
    t = feed(c, t, 1.0, yaw=lambda t: 15.0)  # face back, head now turned 15 degrees
    assert c.state is State.ACTIVE
    assert ad.pos == before


def test_implausible_pose_counts_as_face_lost():
    c, _, _ = make()
    t = activate(c)
    feed(c, t, 0.5, yaw=lambda t: 55.0)
    assert c.state is State.FACE_LOST


def test_camera_lost_stops_and_releases_then_recovers():
    c, ad, _ = make()
    t = activate(c)
    c.press(Button.LEFT)
    t = feed(c, t, 0.3, camera_ok=False)
    assert c.state is State.CAMERA_LOST and c.held == frozenset()
    feed(c, t, 1.0)
    assert c.state is State.ACTIVE


def test_physical_mouse_takes_over_then_control_resumes_after_idle():
    c, ad, _ = make()
    t = activate(c)
    c.press(Button.LEFT)
    ad.physical = True
    t = feed(c, t, 0.1, yaw=lambda t: -10 * t)
    assert c.state is State.MOUSE_OVERRIDE and c.held == frozenset()
    n = len(ad.moves)
    ad.physical = True
    t = feed(c, t, 0.5, yaw=lambda t: -10 * t)
    assert len(ad.moves) == n  # still suspended
    t = feed(c, t, 1.0)
    assert c.state is State.ACTIVE


def test_slow_touchpad_use_keeps_control_suspended():
    # Touchpads may not report as a physical device, and slow positioning moves 1 px per frame.
    c, ad, _ = make()
    t = activate(c)
    ad.pos = (ad.pos[0] + 200, ad.pos[1])
    t = feed(c, t, 0.1)
    assert c.state is State.MOUSE_OVERRIDE
    for _ in range(90):  # 3 s of 1 px per frame, well past the 0.8 s resume time
        ad.pos = (ad.pos[0] + 1, ad.pos[1])
        c.step(t, FaceSample(t, True), True)
        t += 1 / FPS
    assert c.state is State.MOUSE_OVERRIDE
    feed(c, t, 1.0)
    assert c.state is State.ACTIVE


def test_cursor_moved_by_something_else_is_detected_without_raw_input():
    c, ad, _ = make()
    t = activate(c)
    t = feed(c, t, 0.5, yaw=lambda t: -4 * t)
    ad.pos = (ad.pos[0] + 300, ad.pos[1])  # touchpad, touchscreen, another program
    feed(c, t, 0.1)
    assert c.state is State.MOUSE_OVERRIDE


def test_own_movement_is_not_mistaken_for_the_physical_mouse():
    c, ad, states = make()
    t = activate(c)
    feed(c, t, 3, yaw=lambda t: -12 * (t % 1.0))  # repeated fast sweeps
    assert State.MOUSE_OVERRIDE not in states and len(ad.moves) > 10


def test_administrator_window_stops_control_and_is_not_bypassed():
    c, ad, _ = make()
    t = activate(c)
    ad.elevated = True
    ad.refuse = True  # the system refuses our input for such windows
    before = ad.pos
    t = feed(c, t, 1.0, yaw=lambda t: -10 * t)
    assert c.state is State.ADMIN_WINDOW and ad.pos == before
    assert len(ad.moves) <= 1  # one refused attempt at most, then we stop trying
    ad.elevated = False
    ad.refuse = False
    feed(c, t, 1.0)
    assert c.state is State.ACTIVE


def test_recentre_moves_cursor_to_primary_centre():
    c, ad, _ = make()
    t = activate(c)
    t = feed(c, t, 0.5, yaw=lambda t: -10 * t)
    c.request_recentre()
    feed(c, t, 0.1)
    assert ad.pos == (960, 600)


class _LateAdapter(FakeAdapter):
    """The next two reads after a move still show the old place (suspected on Windows, 2026-12-27)."""

    def __init__(self) -> None:
        super().__init__()
        self._stale: tuple[int, int] | None = None
        self._reads = 0

    def move_to(self, x: int, y: int) -> bool:
        before = self.pos
        ok = super().move_to(x, y)
        if ok:
            self._stale, self._reads = before, 2
        return ok

    def cursor_pos(self) -> tuple[int, int]:
        if self._reads > 0 and self._stale is not None:
            self._reads -= 1
            return self._stale
        return self.pos


def test_recentre_is_not_taken_for_the_physical_mouse():
    # The read straight after the jump can still show the old place, far from the middle.
    cfg = Config(aim=AimConfig(mode="prism"))
    ad = _LateAdapter()
    ad.pos = (3200, 400)
    events: list[str] = []
    c = Controller(cfg, make_aim(cfg.aim), ad, on_event=lambda kind, t, pos: events.append(kind))
    t = activate(c)
    c.request_recentre()
    t = feed(c, t + 1 / FPS, 0.3)
    assert c.state is State.ACTIVE
    assert ad.pos == (960, 600)
    assert any(e.startswith("recentre") for e in events)
    feed(c, t + 1 / FPS, 0.5, yaw=lambda t: -10 * t)
    assert c.state is State.ACTIVE and ad.pos[0] > 960


def test_press_refused_while_not_active():
    c, ad, _ = make()
    assert not c.press(Button.LEFT)
    assert ad.calls == []


def test_cursor_stays_on_a_display_across_monitors_of_different_height():
    displays = [Rect(0, 0, 1920, 1200), Rect(1920, 0, 3840, 1080)]
    assert clamp_to_displays(5000, 500, displays) == (3839, 500)
    assert clamp_to_displays(2500, 1150, displays) == (2500, 1079)  # below the shorter display
    assert clamp_to_displays(-5, -5, displays) == (0, 0)
    assert clamp_to_displays(1930, 1150, displays) == (1919, 1150)  # nearer to the taller display


def test_joystick_mode_works_through_controller():
    c, ad, _ = make("joystick")
    t = activate(c)
    feed(c, t, 2, yaw=lambda t: -4.0)
    assert ad.pos[0] > 960 + 100


def test_mouse_movement_from_before_switching_on_is_not_a_takeover():
    # Seen in a real session: paused -> active -> "physical mouse in use" within 8 ms.
    cfg = Config()
    ad = FakeAdapter()
    c = Controller(cfg, make_aim(cfg.aim), ad)
    ad.physical = True  # the user moved the mouse while the app was paused
    c.request_toggle()
    c.step(0.0, FaceSample(0.0, True, 0.0, 0.0, 0.0, 0.0, 0.0), True)
    assert c.state is State.ACTIVE


def test_raised_eyebrows_do_not_move_the_cursor_once_the_tilt_is_calibrated():
    import dataclasses

    def moved(per_brow):
        cfg = Config()
        cfg = dataclasses.replace(cfg, aim=dataclasses.replace(cfg.aim, pitch_per_brow_deg=per_brow))
        ad = FakeAdapter()
        c = Controller(cfg, make_aim(cfg.aim), ad)
        c.request_toggle()
        for i in range(90):
            t = i / 30
            brow = min(max((t - 1.0) / 0.3, 0.0), 1.0)  # eyebrows go up after one second
            # the tracked pitch tilts by -4 degrees per unit of eyebrow score, as measured
            c.step(t, FaceSample(t, True, 0.0, -4.0 * brow, 0.0, 0.0, 0.0, 0.0, brow), True)
        return abs(ad.pos[1] - 600)

    assert moved(0.0) > 100  # uncorrected: the cursor follows the eyebrows
    assert moved(-4.0) <= 2


# ---- a closing eye, and keeping head and cursor aligned ------------------------------------


def _frames(c, t, n, yaw, pitch, blink, dt=1 / FPS):
    """Feed n frames; yaw, pitch and blink are functions of the frame number."""
    for i in range(n):
        c.step(t, FaceSample(t, True, yaw(i), pitch(i), 0.0, blink(i), blink(i)), True)
        t += dt
    return t


def _blink_with_tilt(eye_hold: bool) -> tuple[int, int]:
    """Head still. A blink tilts the tracked pitch 0.9 degrees in one frame; it creeps back in 0.4 s."""
    aim_cfg = AimConfig(mode="prism", eye_hold_on=0.15 if eye_hold else 0.0)
    cfg = Config(aim=aim_cfg)
    ad = FakeAdapter()
    c = Controller(cfg, make_aim(cfg.aim), ad)
    t = activate(c)
    t = _frames(c, t, 30, lambda i: 0.0, lambda i: 0.0, lambda i: 0.2)
    start = ad.pos
    t = _frames(c, t, 3, lambda i: 0.0, lambda i: 0.9, lambda i: 0.7)  # eyes shut, angle jumps
    t = _frames(
        c, t, 12, lambda i: 0.0, lambda i: 0.9 * (1 - (i + 1) / 12), lambda i: 0.7 - 0.5 * (i + 1) / 12
    )
    _frames(c, t, 30, lambda i: 0.0, lambda i: 0.0, lambda i: 0.2)
    return ad.pos[0] - start[0], ad.pos[1] - start[1]


def test_a_blink_does_not_leave_the_cursor_somewhere_else():
    # Measured on the user's recording: the angle jumps as the eye shuts and creeps back, and the
    # jump was followed at full speed but the way back at a quarter.
    assert abs(_blink_with_tilt(eye_hold=True)[1]) <= 3
    assert abs(_blink_with_tilt(eye_hold=False)[1]) >= 15  # what it did before


def test_a_blink_during_a_head_turn_does_not_freeze_the_cursor():
    cfg = Config(aim=AimConfig(mode="prism", eye_hold_on=0.15))
    ad = FakeAdapter()
    c = Controller(cfg, make_aim(cfg.aim), ad)
    t = activate(c)
    t = _frames(c, t, 30, lambda i: 0.0, lambda i: 0.0, lambda i: 0.2)
    c.holds = 0
    xs = []
    for n in range(45):  # 20 degrees a second, a blink in the middle
        b = 0.7 if 20 <= n < 26 else 0.2
        t = _frames(c, t, 1, lambda _, n=n: -20 * n / FPS, lambda _: 0.0, lambda _, b=b: b)
        xs.append(ad.pos[0])
    assert c.holds == 0
    assert all(b > a for a, b in zip(xs[5:], xs[6:], strict=False))  # it never stood still


def test_a_hold_ends_when_the_head_moves_more_than_a_closing_eye_can_explain():
    cfg = Config(aim=AimConfig(mode="prism", eye_hold_on=0.15))
    ad = FakeAdapter()
    c = Controller(cfg, make_aim(cfg.aim), ad)
    t = activate(c)
    t = _frames(c, t, 30, lambda i: 0.0, lambda i: 0.0, lambda i: 0.2)
    x0, c.holds = ad.pos[0], 0
    # The eye shuts while the head is still, then the head turns 6 degrees with the eye still shut.
    t = _frames(c, t, 2, lambda i: 0.0, lambda i: 0.0, lambda i: 0.7)
    assert c.holds == 1 and ad.pos[0] == x0
    _frames(c, t, 9, lambda i: -(i + 1) * 6 / 9, lambda i: 0.0, lambda i: 0.7)
    assert ad.pos[0] >= x0 + (6 - 4) * 64 - 2  # released after about 2 degrees; within the prism lag


def test_eyes_closed_for_a_while_keeps_the_head_movement_made_meanwhile():
    # Before, the movement made while the cursor was frozen was thrown away, so head and cursor
    # ended up related differently every time the lids dropped during a turn.
    cfg = Config(aim=AimConfig(mode="prism"))
    ad = FakeAdapter()
    c = Controller(cfg, make_aim(cfg.aim), ad)
    t = activate(c)
    t = _frames(c, t, 30, lambda i: 0.0, lambda i: 0.0, lambda i: 0.2)
    x0 = ad.pos[0]
    t = _frames(c, t, 24, lambda i: -(i + 1) * 8 / 24, lambda i: 0.0, lambda i: 0.8)  # 0.8 s shut, 8 deg
    assert ad.pos[0] - x0 < 3 * 64  # frozen once the eyes had been shut for a moment
    _frames(c, t, 30, lambda i: -8.0, lambda i: 0.0, lambda i: 0.2)
    lag = cfg.aim.prism.max_offset_deg * cfg.aim.prism.px_per_deg
    assert 8 * 64 - lag - 2 <= ad.pos[0] - x0 <= 8 * 64 + 2


def _edge_and_back(keep: bool) -> int:
    cfg = Config(aim=AimConfig(mode="prism", keep_aligned=keep))
    ad = FakeAdapter()
    ad._displays = [Rect(0, 0, 1920, 1200)]
    c = Controller(cfg, make_aim(cfg.aim), ad)
    t = activate(c)
    t = feed(c, t, 1.5, yaw=lambda s: -20 * s)  # 30 degrees right: 960 px to the edge, 960 beyond
    assert ad.pos[0] == 1919
    t = feed(c, t, 0.5, yaw=lambda s: -30 + 20 * s)  # 10 degrees back
    return ad.pos[0]


def test_screen_edge_clutches_by_default_and_keeps_the_relation_when_asked():
    assert _edge_and_back(keep=False) < 1919 - 6 * 64  # default: the cursor leaves the edge at once
    assert _edge_and_back(keep=True) == 1919  # trial: still beyond the edge, 5 degrees to go


def _face_lost_while_turning(keep: bool) -> int:
    cfg = Config(aim=AimConfig(mode="prism", keep_aligned=keep))
    ad = FakeAdapter()
    c = Controller(cfg, make_aim(cfg.aim), ad)
    t = activate(c)
    t = feed(c, t, 1.0)
    x0 = ad.pos[0]
    t = feed(c, t, 1.0, face=False)  # face not found for a second; the head turns 5 degrees meanwhile
    assert c.state is State.FACE_LOST
    feed(c, t, 1.5, yaw=lambda s: -5.0)
    assert c.state is State.ACTIVE
    return ad.pos[0] - x0


def test_head_movement_made_while_the_face_was_lost():
    assert _face_lost_while_turning(keep=False) == 0  # default: start again where the cursor stands
    assert _face_lost_while_turning(keep=True) >= 5 * 64 - 4 * 64 - 2  # trial: follow, within the lag


def test_pause_still_starts_a_new_relation_when_keeping_aligned():
    cfg = Config(aim=AimConfig(mode="prism", keep_aligned=True))
    ad = FakeAdapter()
    c = Controller(cfg, make_aim(cfg.aim), ad)
    t = activate(c)
    t = feed(c, t, 1.0)
    c.request_toggle()
    t = feed(c, t, 0.5)
    c.request_toggle()
    x0 = ad.pos[0]
    feed(c, t, 1.0, yaw=lambda s: -10.0)  # the head is somewhere else when control comes back
    assert ad.pos[0] == x0
