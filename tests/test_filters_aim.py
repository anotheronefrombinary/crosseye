import math

import pytest

from eyemouse.config import AimConfig
from eyemouse.core.filters import OneEuroFilter
from eyemouse.core.head_aim import JoystickAim, RelativeAim, make_aim


def run(aim, fps, seconds, yaw_fn, pitch_fn=lambda t: 0.0):
    x = y = 0.0
    n = int(seconds * fps)
    for i in range(n + 1):
        t = i / fps
        dx, dy = aim.update(t, yaw_fn(t), pitch_fn(t))
        x += dx
        y += dy
    return x, y


def test_one_euro_converges_and_reduces_noise():
    f = OneEuroFilter(1.0, 0.0, 1.0)
    out = [f(i / 30, 5.0 + (0.05 if i % 2 else -0.05)) for i in range(120)]
    assert abs(out[-1] - 5.0) < 0.02
    assert max(out[60:]) - min(out[60:]) < 0.03  # input swings 0.1


def test_one_euro_same_result_at_15_and_60_fps():
    def final(fps):
        f = OneEuroFilter(1.2, 0.12, 1.0)
        v = 0.0
        for i in range(int(2 * fps) + 1):
            t = i / fps
            v = f(t, 10.0 * min(t, 1.0))  # ramp for 1 s, then hold
        return v

    assert final(15) == pytest.approx(final(60), abs=0.1)


def test_relative_still_head_with_jitter_does_not_move():
    aim = RelativeAim(AimConfig())
    x, y = run(aim, 30, 5, lambda t: 3.0 + 0.03 * math.sin(40 * t), lambda t: 0.03 * math.cos(37 * t))
    assert (x, y) == (0.0, 0.0)


def test_relative_direction_user_right_is_cursor_right_and_nod_down_is_down():
    # Measured in M0: facing screen-right lowers yaw; nodding down raises pitch.
    x, _ = run(RelativeAim(AimConfig()), 30, 1, lambda t: -10.0 * t)
    assert x > 0
    _, y = run(RelativeAim(AimConfig()), 30, 1, lambda t: 0.0, lambda t: 5.0 * t)
    assert y > 0


def test_relative_invert_flags_for_mirrored_setups():
    x, y = run(
        RelativeAim(AimConfig(invert_x=True, invert_y=True)), 30, 1, lambda t: -10.0 * t, lambda t: 5.0 * t
    )
    assert x < 0 and y < 0


def test_relative_slow_movement_gives_pixel_level_control():
    # 0.5 degrees over 2 seconds: slow. Expect a few pixels, not tens.
    x, _ = run(RelativeAim(AimConfig()), 30, 2.5, lambda t: -0.25 * min(t, 2.0))
    assert 1.0 < x < 6.0


def test_relative_fast_movement_crosses_far():
    # 15 degrees in 0.4 s with a natural speed profile: fast. Expect most of a 1920 px screen.
    def yaw(t):
        return -15.0 * (0.5 - 0.5 * math.cos(math.pi * min(t / 0.4, 1.0)))

    x, _ = run(RelativeAim(AimConfig()), 30, 2.0, yaw)
    assert x > 900


def test_relative_ordinary_turn_covers_a_useful_distance():
    # 10 degrees in 0.8 s is an unhurried head turn. The first curve gave about 420 px,
    # which made the user strain; the default must give at least twice that.
    def yaw(t):
        return -10.0 * (0.5 - 0.5 * math.cos(math.pi * min(t / 0.8, 1.0)))

    x, _ = run(RelativeAim(AimConfig()), 30, 2.0, yaw)
    assert x > 800


@pytest.mark.parametrize("mode", ["relative", "joystick"])
def test_same_travel_at_15_and_60_fps(mode):
    def yaw(t):
        return -8.0 * min(t / 0.8, 1.0)

    a, _ = run(make_aim(AimConfig(mode=mode)), 15, 2.0, yaw)
    b, _ = run(make_aim(AimConfig(mode=mode)), 60, 2.0, yaw)
    assert a > 50 and b > 50
    assert a == pytest.approx(b, rel=0.15)


def test_frame_drop_does_not_cause_a_jump():
    aim = RelativeAim(AimConfig())
    run(aim, 30, 1, lambda t: 0.0)
    # 1 s without frames while the head turned 10 degrees: no movement for that gap.
    dx, dy = aim.update(2.0, -10.0, 0.0)
    assert (dx, dy) == (0.0, 0.0)
    dx, dy = aim.update(2.033, -10.0, 0.0)
    assert (dx, dy) == (0.0, 0.0)


def test_tracking_glitch_is_ignored():
    aim = RelativeAim(AimConfig())
    run(aim, 30, 1, lambda t: 0.0)
    assert aim.update(1.05, 35.0, 0.0) == (0.0, 0.0)  # impossible 35 degree step


def test_joystick_dead_zone_and_speed():
    aim = JoystickAim(AimConfig(mode="joystick"))
    x, _ = run(aim, 30, 2, lambda t: 0.0 if t < 0.1 else -1.0)  # inside the 1.2 degree dead zone
    assert x == 0.0
    aim = JoystickAim(AimConfig(mode="joystick"))
    x, _ = run(aim, 30, 3, lambda t: 0.0 if t < 0.1 else -2.2)  # 1 degree outside
    assert 100 < x < 200  # about 60 px/s for about 2.9 s


def test_joystick_returning_to_neutral_stops():
    aim = JoystickAim(AimConfig(mode="joystick"))
    run(aim, 30, 1, lambda t: 0.0 if t < 0.1 else -5.0)
    tail = [aim.update(1.0 + i / 30, 0.0, 0.0) for i in range(1, 90)]
    assert tail[-1] == (0.0, 0.0)


def test_absolute_mode_returns_to_start_when_head_returns():
    aim = make_aim(AimConfig(mode="absolute"))
    x, _ = run(aim, 30, 4, lambda t: -6.0 * math.sin(math.pi * min(t, 2.0) / 2.0))  # out and back
    assert abs(x) < 8
    aim = make_aim(AimConfig(mode="absolute"))
    x, _ = run(aim, 30, 3, lambda t: -10.0 * min(t, 1.0))
    assert 600 < x < 660  # 10 degrees at 64 px per degree


def test_make_aim_rejects_unknown_mode():
    with pytest.raises(ValueError):
        make_aim(AimConfig(mode="nope"))


# ---- prism: position-like with a precision zone ---------------------------------------------


def _drive(aim, moves, fps=30):
    """`moves` is a list of (degrees of yaw, degrees per second). Returns the cursor x after each move."""
    t, yaw, x, out = 0.0, 0.0, 0.0, []
    aim.update(t, yaw, 0.0)
    for deg, speed in moves:
        n = max(round(abs(deg) / speed * fps), 1)
        for _ in range(n):
            t += 1 / fps
            yaw += deg / n
            x += aim.update(t, yaw, 0.0)[0]
        for _ in range(fps):  # a second of rest
            t += 1 / fps
            x += aim.update(t, yaw, 0.0)[0]
        out.append(x)
    return out


def test_prism_out_fast_and_back_slowly_leaves_at_most_the_offset_limit():
    from eyemouse.config import PrismAimConfig

    c = PrismAimConfig()
    aim = make_aim(AimConfig(mode="prism"))
    out, back = _drive(aim, [(10, 25), (-10, 2)])
    assert abs(out) > 0.9 * 10 * c.px_per_deg
    assert abs(back) <= c.max_offset_deg * c.px_per_deg + 1  # the old curve left about 950 px
    # ... and the same for the mode it replaces, to show the difference is real
    rel = make_aim(AimConfig(mode="relative"))
    _, left = _drive(rel, [(10, 25), (-10, 2)])
    assert abs(left) > 3 * abs(back)


def test_prism_gives_the_offset_back_during_the_next_fast_movement():
    aim = make_aim(AimConfig(mode="prism"))
    _drive(aim, [(10, 25), (-10, 2)])
    assert math.hypot(*aim.offset_deg) > 3.0
    _drive(aim, [(12, 25)])
    assert math.hypot(*aim.offset_deg) < 1.0  # the slow end of the movement adds a little again


def _nudge(landing, fps=30):
    """A slow approach, then a quick degree and a half (about the speed measured at the user's lurches)."""
    from eyemouse.config import PRISM_LANDINGS

    aim = make_aim(AimConfig(mode="prism", prism=PRISM_LANDINGS[landing]))
    creep, after = _drive(aim, [(2, 1.5), (1.5, 9)], fps)
    return after - creep


@pytest.mark.parametrize("landing", ["sustained", "distance"])
@pytest.mark.parametrize("fps", [15, 30, 60])
def test_prism_landing_candidates_keep_a_quick_short_nudge_fine(landing, fps):
    from eyemouse.config import PrismAimConfig

    c = PrismAimConfig()
    now, new = abs(_nudge("now", fps)), abs(_nudge(landing, fps))
    fine = 1.5 * c.px_per_deg * c.slow_scale  # what the nudge would give at the fine gain
    assert now > 2 * fine  # the lurch
    assert new < 0.75 * now
    assert new >= 0.9 * fine  # but never less than the fine gain


@pytest.mark.parametrize("landing", ["sustained", "distance"])
def test_prism_landing_candidates_still_cross_the_screen(landing):
    from eyemouse.config import PRISM_LANDINGS, PrismAimConfig

    c = PrismAimConfig()
    (now,) = _drive(make_aim(AimConfig(mode="prism")), [(25, 25)])
    (new,) = _drive(make_aim(AimConfig(mode="prism", prism=PRISM_LANDINGS[landing])), [(25, 25)])
    # What the slow start held back is given back while the head is fast, up to the offset limit.
    assert abs(new) > abs(now) - c.max_offset_deg * c.px_per_deg
    assert abs(new) > 0.8 * abs(now)


@pytest.mark.parametrize("landing", ["sustained", "distance"])
def test_prism_landing_candidates_leave_less_behind_after_a_jump_and_slow_return(landing):
    """A blink: the tracked pitch jumps within a frame and creeps back over a third of a second."""
    from eyemouse.config import PRISM_LANDINGS

    def left_over(name):
        aim = make_aim(AimConfig(mode="prism", prism=PRISM_LANDINGS[name]))
        y, t = 0.0, 0.0
        for i in range(90):
            t = i / 30
            pitch = 0.0 if i < 30 else 0.86 * max(0.0, 1 - (i - 30) / 10)
            y += aim.update(t, 0.0, pitch)[1]
        return abs(y)

    assert left_over("now") > 8
    assert left_over(landing) < 0.5 * left_over("now")


@pytest.mark.parametrize("landing", ["sustained", "distance"])
def test_prism_landing_candidates_forget_the_movement_on_a_hold_and_at_rest(landing):
    from eyemouse.config import PRISM_LANDINGS

    def fast(aim):
        t, yaw = 0.0, 0.0
        aim.update(t, yaw, 0.0)
        for _ in range(12):  # 10 degrees at 25 deg/s
            t += 1 / 30
            yaw += 25 / 30
            aim.update(t, yaw, 0.0)
        return t, yaw

    aim = make_aim(AimConfig(mode="prism", prism=PRISM_LANDINGS[landing]))
    t, yaw = fast(aim)
    assert aim._share > 0.5
    aim.hold(t + 1 / 30, yaw, 0.0)  # a gesture holds the cursor
    assert aim._share == 0.0 and aim._run == 0.0

    aim = make_aim(AimConfig(mode="prism", prism=PRISM_LANDINGS[landing]))
    t, yaw = fast(aim)
    for _ in range(60):  # the head comes to rest
        t += 1 / 30
        aim.update(t, yaw, 0.0)
    assert aim._share == 0.0 and aim._run == 0.0


def test_prism_landing_now_is_the_unchanged_default():
    from eyemouse.config import PRISM_LANDINGS, PrismAimConfig

    assert PRISM_LANDINGS["now"] == PrismAimConfig() == AimConfig().prism


def test_prism_slow_movement_is_finer_than_fast_but_always_moves_the_cursor():
    from eyemouse.config import PrismAimConfig

    c = PrismAimConfig()
    (slow,) = _drive(make_aim(AimConfig(mode="prism")), [(2, 1)])
    assert 0.6 * 2 * c.px_per_deg * c.slow_scale < abs(slow) < 1.3 * 2 * c.px_per_deg * c.slow_scale
    (far,) = _drive(make_aim(AimConfig(mode="prism")), [(20, 1)])  # slow all the way still gets there
    assert abs(far) > (20 - c.max_offset_deg - 1) * c.px_per_deg
