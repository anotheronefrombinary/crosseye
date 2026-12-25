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
