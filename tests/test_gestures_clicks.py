import pytest

from eyemouse.config import ChannelConfig
from eyemouse.core.clicks import Act, ClickMachine
from eyemouse.core.gestures import Dwell, Switch, signal
from eyemouse.core.types import FaceSample

CH = ChannelConfig(on=0.07, off=0.035, hold_s=0.07)


def play(switch, fps, profile, seconds):
    """profile(t) -> signal value. Returns [(event, t)]."""
    out = []
    for i in range(int(seconds * fps)):
        t = i / fps
        ev = switch.update(t, profile(t))
        if ev:
            out.append((ev, round(t, 3)))
    return out


def wink(start, length, height=0.3):
    return lambda t: height if start <= t < start + length else 0.0


def test_wink_signal_is_the_difference_between_the_eyes():
    blink = FaceSample(0, True, blink_left=0.8, blink_right=0.78)
    left = FaceSample(0, True, blink_left=0.7, blink_right=0.4)
    assert signal("wink_left", blink) < 0.07 and signal("wink_right", blink) < 0.07
    assert signal("wink_left", left) > 0.07 > signal("wink_right", left)


def test_left_and_right_are_not_swapped():
    s = FaceSample(0, True, blink_left=0.7, blink_right=0.1)
    assert signal("wink_left", s) > 0 > signal("wink_right", s)


def test_mouth_and_brow_signals():
    s = FaceSample(0, True, jaw_open=0.6, brow_up=0.2)
    assert signal("mouth", s) == 0.6 and signal("brow", s) == 0.2
    with pytest.raises(ValueError):
        signal("nose", s)


@pytest.mark.parametrize("fps", [15, 30, 60])
def test_switch_fires_once_per_wink_at_any_frame_rate(fps):
    ev = play(Switch(CH), fps, wink(0.5, 0.3), 1.5)
    assert [e for e, _ in ev] == ["down", "up"]


@pytest.mark.parametrize("fps", [15, 30, 60])
def test_switch_ignores_a_spike_shorter_than_the_hold_time(fps):
    # The two eyes never close at exactly the same moment, so a blink gives a short spike.
    assert play(Switch(CH), fps, wink(0.5, 0.04), 1.5) == []


def test_switch_onset_is_the_first_crossing_not_the_confirmation():
    sw = Switch(CH)
    play(sw, 60, wink(0.5, 0.3), 0.7)
    assert sw.onset_t == pytest.approx(0.5, abs=0.02)


def test_switch_survives_a_dip_that_stays_above_half_of_the_peak():
    def sig(t):
        return 0.2 if 0.7 <= t < 0.75 else (0.3 if 0.5 <= t < 1.0 else 0.0)

    assert [e for e, _ in play(Switch(CH), 60, sig, 1.5)] == ["down", "up"]


def test_slowly_reopening_eye_does_not_stretch_the_press():
    # Strong wink for 0.3 s, then the difference lingers at a quarter of the peak for a second.
    def sig(t):
        return 0.3 if 0.5 <= t < 0.8 else (0.06 if 0.8 <= t < 1.8 else 0.0)

    ev = play(Switch(CH), 60, sig, 2.5)
    assert [e for e, _ in ev] == ["down", "up"]
    assert ev[1][1] < 0.85


def test_one_wink_with_two_humps_is_one_press():
    def sig(t):
        if 0.5 <= t < 0.7 or 0.8 <= t < 1.0:
            return 0.3
        return 0.1 if 0.7 <= t < 0.8 else 0.0  # dips to a third of the peak in between

    assert [e for e, _ in play(Switch(CH), 60, sig, 2.0)] == ["down", "up"]


def test_two_separate_winks_are_two_presses():
    def sig(t):
        return 0.3 if 0.5 <= t < 0.7 or 0.9 <= t < 1.1 else 0.02

    assert [e for e, _ in play(Switch(CH), 60, sig, 2.0)] == ["down", "up", "down", "up"]


def test_trust_needs_a_steady_face_and_a_head_near_the_resting_pose():
    from eyemouse.config import ClickConfig
    from eyemouse.core.gestures import Trust
    from eyemouse.core.types import FaceSample

    tr = Trust(ClickConfig(rest_yaw_deg=5.0))

    def at(t, yaw=5.0, pitch=0.0, face=True):
        return tr.update(t, FaceSample(t, face, yaw, pitch, 0.0, 0.0, 0.0))

    assert not at(0.0) and not at(0.3)  # face only just found
    assert at(0.6)
    assert at(0.7, yaw=24.0) and not at(0.8, yaw=26.0)  # 20 degrees either side of rest (5)
    assert not at(0.9, pitch=16.0) and at(1.0, pitch=-14.0)
    assert not at(1.1, face=False) and not at(1.2) and at(1.7)


def test_dwell_fires_once_and_rearms_after_moving_away():
    d = Dwell(1.0, 14.0)
    fired = [d.update(i / 30, (100, 100)) for i in range(90)]
    assert not any(fired)  # never moved yet: a cursor that is simply lying there does not click
    assert not d.update(3.0, (400, 100))
    fired = [d.update(3.0 + i / 30, (400 + (i % 3), 100)) for i in range(1, 90)]
    assert fired.count(True) == 1
    assert not d.update(6.5, (401, 100))


# ---- click machine -----------------------------------------------------------------------


def run_machine(m, events, until, fps=30):
    """events: {time: "down"/"up"}; returns [(act, t)]. Onset is taken as the event time."""
    out = []
    pending = sorted(events.items())
    onset = 0.0
    for i in range(int(until * fps) + 1):
        t = i / fps
        ev = None
        if pending and pending[0][0] <= t:
            et, ev = pending.pop(0)
            if ev == "down":
                onset = et
        a = m.step(t, ev, onset)
        if a:
            out.append((a.act, round(t, 2), a.onset_t))
    return out


def machine():
    return ClickMachine(long_press_s=0.8, double_click_s=0.5)


def test_short_press_clicks_when_it_ends_without_waiting():
    out = run_machine(machine(), {1.0: "down", 1.2: "up"}, 3.0)
    assert [(a, t) for a, t, _ in out] == [(Act.CLICK, 1.2)]


def test_two_quick_presses_make_a_double_click_at_the_same_place():
    out = run_machine(machine(), {1.0: "down", 1.2: "up", 1.4: "down", 1.6: "up"}, 3.0)
    assert [a for a, _, _ in out] == [Act.CLICK, Act.CLICK_SAME_PLACE]


def test_two_slow_presses_are_two_single_clicks():
    out = run_machine(machine(), {1.0: "down", 1.2: "up", 2.0: "down", 2.2: "up"}, 3.0)
    assert [a for a, _, _ in out] == [Act.CLICK, Act.CLICK]


def test_three_quick_presses_are_a_double_click_then_a_single():
    ev = {1.0: "down", 1.1: "up", 1.3: "down", 1.4: "up", 1.6: "down", 1.7: "up"}
    assert [a for a, _, _ in run_machine(machine(), ev, 3.0)] == [Act.CLICK, Act.CLICK_SAME_PLACE, Act.CLICK]


def test_long_press_grabs_and_sends_no_click():
    out = run_machine(machine(), {1.0: "down", 2.5: "up"}, 4.0)
    assert [(a, t) for a, t, _ in out] == [(Act.GRAB, 1.8)]


def test_next_press_drops_and_does_not_click():
    m = machine()
    out = run_machine(m, {1.0: "down", 2.5: "up", 4.0: "down", 4.2: "up"}, 6.0)
    assert [a for a, _, _ in out] == [Act.GRAB, Act.DROP]
    assert not m.dragging


def test_grab_carries_the_onset_of_its_press():
    out = run_machine(machine(), {1.0: "down", 2.5: "up"}, 4.0)
    assert out[0][2] == 1.0


def test_reset_forgets_a_drag_and_a_press_in_progress():
    m = machine()
    run_machine(m, {1.0: "down"}, 2.0)
    assert m.dragging
    m.reset()
    assert not m.dragging
    assert m.step(5.0, "up", 1.0) is None


def test_right_click_machine_never_drags():
    m = ClickMachine(0.8, 0.5, allow_drag=False)
    out = run_machine(m, {1.0: "down", 3.0: "up"}, 4.0)
    assert [a for a, _, _ in out] == [Act.CLICK]


def test_eye_closing_is_a_quick_rise_and_not_a_raised_level():
    from eyemouse.core.gestures import EyeClosing

    def s(t, v):
        return FaceSample(t, True, blink_left=v, blink_right=0.1)

    e = EyeClosing(on=0.15, off=0.08, rise_s=0.2, max_s=0.6)
    t = 0.0
    for _ in range(30):  # lids slowly lowered (looking down): 0.1 to 0.6 over two seconds
        t += 1 / 30
        assert not e.update(t, s(t, 0.1 + 0.25 * t))
    level = 0.1 + 0.25 * t
    t += 1 / 30
    assert e.update(t, s(t, level + 0.3))  # a blink on top of it
    t += 1 / 30
    assert e.update(t, s(t, level + 0.1))  # reopening, not there yet
    t += 1 / 30
    assert not e.update(t, s(t, level))  # open again
    # an eye that stays shut is somebody else's business after `max_s`
    t += 1.0
    e.update(t, s(t, level))
    t += 1 / 30
    assert e.update(t, s(t, 0.9))
    for _ in range(25):
        t += 1 / 30
        e.update(t, s(t, 0.9))
    assert not e.closing
    # ... and not when it may not start (the head is moving), or when switched off
    e.reset()
    e.update(10.0, s(10.0, 0.1))
    assert not e.update(10.03, s(10.03, 0.8), may_start=False)
    off = EyeClosing(on=0.0, off=0.08, rise_s=0.2, max_s=0.6)
    off.update(0.0, s(0.0, 0.1))
    assert not off.update(0.03, s(0.03, 0.9))
