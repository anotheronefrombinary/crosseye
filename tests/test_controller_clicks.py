"""Clicks through the controller with a fake OS adapter. No real mouse is touched."""

import dataclasses

import pytest

from eyemouse.config import ChannelConfig, ClickConfig, Config
from eyemouse.core.controller import Controller
from eyemouse.core.head_aim import make_aim
from eyemouse.core.types import Button, FaceSample, State
from tests.fakes import FakeAdapter

L, R = Button.LEFT, Button.RIGHT


class Rig:
    def __init__(self, left="wink_left", right="wink_right", fps=30, quick=True, **click):
        if quick:
            # Quick-gesture timing (70 ms to count, 0.8 s grabs): the click rules themselves.
            channels = {
                **ClickConfig().channels,
                "wink_left": ChannelConfig(on=0.07, off=0.035),
                "wink_right": ChannelConfig(on=0.07, off=0.035),
            }
            click = {"channels": channels, "long_press_s": 0.8, "double_window_s": 0.0, **click}
        cfg = Config(click=ClickConfig(left=left, right=right, **click))
        self.ad = FakeAdapter()
        self.events: list[str] = []
        self.event_pos: list[tuple[int, int]] = []
        self.ready: list[float] = []  # when the "let go now" tick came
        self.c = Controller(
            cfg,
            make_aim(cfg.aim),
            self.ad,
            on_event=lambda k, t, p: (
                self.ready.append(t) if k == "ready" else (self.events.append(k), self.event_pos.append(p))
            ),
        )
        self.fps = fps
        self.t = 0.0
        self.yaw = 0.0
        self.c.request_toggle()
        self.go(0.6)  # gestures count only once the face has been tracked steadily

    def go(self, seconds, left=0.0, right=0.0, yaw_rate=0.0, face=True, mouth=0.0, sample=True, pitch=0.0):
        for _ in range(round(seconds * self.fps)):
            self.yaw += yaw_rate / self.fps
            s = FaceSample(self.t, face, self.yaw, pitch, 0.0, left, right, mouth) if sample else None
            self.c.step(self.t, s, True)
            self.t += 1 / self.fps

    @property
    def buttons(self):
        return [(c[1], c[2]) for c in self.ad.calls if c[0] == "button"]


CLICK_L = [(L, True), (L, False)]


def test_normal_blink_does_not_click():
    r = Rig()
    r.go(0.2, left=0.78, right=0.76)
    r.go(0.5)
    assert r.buttons == []


def test_slow_blink_does_not_click():
    r = Rig()
    r.go(0.6, left=0.8, right=0.78)
    r.go(0.5)
    assert r.buttons == []


def test_blink_where_one_eye_leads_by_a_frame_does_not_click():
    r = Rig()
    r.go(1 / 30, left=0.5, right=0.2)
    r.go(0.2, left=0.8, right=0.78)
    r.go(1 / 30, left=0.2, right=0.5)
    r.go(0.5)
    assert r.buttons == []


def test_left_wink_clicks_left_when_it_ends():
    r = Rig()
    r.go(0.3, left=0.7, right=0.1)
    assert r.buttons == []  # nothing until the wink ends
    r.go(0.1)
    assert r.buttons == CLICK_L and r.events == ["left click"]


def test_right_wink_clicks_right():
    r = Rig()
    r.go(0.3, left=0.1, right=0.7)
    r.go(0.1)
    assert r.buttons == [(R, True), (R, False)]


def test_wink_with_partly_closed_second_eye_still_clicks():
    # This user's winks: the other eye closes about halfway too.
    r = Rig()
    r.go(0.3, left=0.7, right=0.45)
    r.go(0.1)
    assert r.buttons == CLICK_L


@pytest.mark.parametrize("fps", [15, 60])
def test_wink_clicks_once_at_15_and_60_fps(fps):
    r = Rig(fps=fps)
    r.go(0.3, left=0.7, right=0.1)
    r.go(0.3)
    assert r.buttons == CLICK_L


def test_wink_clicks_despite_dropped_frames():
    r = Rig()
    r.go(0.1, left=0.7, right=0.1)
    r.go(0.1, sample=False)  # the camera stalled: no information
    r.go(0.1, left=0.7, right=0.1)
    r.go(0.2)
    assert r.buttons == CLICK_L


def test_click_lands_where_the_cursor_was_before_the_wink_began():
    r = Rig()
    r.go(1.0, yaw_rate=-6.0)  # aim somewhere
    r.go(0.5)  # hold still on the target
    aimed = r.ad.pos
    r.go(0.3, left=0.7, right=0.1, yaw_rate=-8.0)  # the wink drags the head along
    r.go(0.1)
    assert r.event_pos == [aimed]
    assert r.ad.pos == aimed


def test_cursor_is_held_still_during_a_wink_and_shortly_after():
    r = Rig()
    r.go(0.5)
    r.go(0.1, left=0.7, right=0.1)  # wink confirmed
    held = r.ad.pos
    r.go(0.2, left=0.7, right=0.1, yaw_rate=-20.0)
    r.go(0.15, yaw_rate=-20.0)  # settling time after the wink
    assert r.ad.pos == held
    r.go(0.5, yaw_rate=-20.0)
    assert r.ad.pos[0] > held[0]


def test_our_own_click_does_not_look_like_the_physical_mouse():
    r = Rig()
    r.go(1.0, yaw_rate=-10.0)
    r.go(0.3, left=0.7, right=0.1, yaw_rate=-10.0)
    r.go(0.5)
    assert r.c.state is State.ACTIVE


def test_wink_that_begins_like_a_blink_still_clicks():
    # Both eyes close, the right one reopens after 0.15 s, the left stays shut for 0.4 s.
    r = Rig()
    r.go(0.15, left=0.75, right=0.7)
    r.go(0.4, left=0.7, right=0.3)
    r.go(0.3)
    assert r.buttons == CLICK_L


def test_resting_difference_between_the_eyes_does_not_hold_the_button():
    # The left eye scores 0.04 higher all the time. A 0.3 s wink must still be a click, not a drag.
    r = Rig()
    r.go(3.0, left=0.24, right=0.20)
    r.go(0.3, left=0.7, right=0.4)
    r.go(1.5, left=0.24, right=0.20)
    assert r.buttons == CLICK_L and r.events == ["left click"]


def test_double_wink_sends_both_clicks_at_the_same_place():
    r = Rig()
    r.go(0.5)
    r.go(0.2, left=0.7, right=0.1)
    r.go(0.15, yaw_rate=-5.0)
    r.go(0.2, left=0.7, right=0.1)
    r.go(0.1)
    assert r.buttons == CLICK_L * 2
    assert r.events == ["left click", "double click"]
    assert r.event_pos[0] == r.event_pos[1]


def test_long_wink_grabs_without_clicking_and_the_next_wink_drops():
    r = Rig()
    r.go(0.5)
    r.go(1.0, left=0.7, right=0.1)
    assert r.buttons == [(L, True)] and r.c.held == {L}
    r.go(0.3)
    start = r.ad.pos
    r.go(1.0, yaw_rate=-8.0)  # drag
    assert r.ad.pos[0] > start[0] and r.c.held == {L}
    r.go(0.5)
    dropped_at = r.ad.pos
    r.go(0.3, left=0.7, right=0.1)
    r.go(0.3)
    assert r.buttons == [(L, True), (L, False)]
    assert r.events == ["grab", "drop"] and r.event_pos[1] == dropped_at


def test_face_lost_during_a_drag_releases_the_button():
    r = Rig()
    r.go(1.0, left=0.7, right=0.1)
    r.go(0.3)
    assert r.c.held == {L}
    r.go(0.5, face=False)
    assert r.c.state is State.FACE_LOST and r.c.held == set()
    assert r.buttons == [(L, True), (L, False)]
    r.go(1.0)  # face back: the old drag is gone and nothing clicks
    r.go(0.3, left=0.7, right=0.1)
    r.go(0.2)
    assert r.buttons[2:] == CLICK_L


def test_physical_mouse_during_a_drag_releases_the_button():
    r = Rig()
    r.go(1.0, left=0.7, right=0.1)
    r.go(0.3)
    r.ad.physical = True
    r.go(0.1)
    assert r.c.state is State.MOUSE_OVERRIDE and r.c.held == set()


def test_pause_gesture_sends_no_click_and_no_drag():
    r = Rig()
    r.go(2.5, left=0.8, right=0.78)
    assert r.c.state is State.PAUSED
    r.go(0.5)
    assert r.buttons == []


def test_uneven_closing_of_both_eyes_that_starts_together_is_not_a_wink():
    # Both eyes shut; after half a second one relaxes a little. Still a closure, not a wink.
    r = Rig()
    r.go(0.5, left=0.8, right=0.78)
    r.go(1.8, left=0.8, right=0.6)
    assert r.c.state is State.PAUSED and r.buttons == []


def test_no_click_while_paused():
    r = Rig()
    r.c.request_toggle()
    r.go(0.2)
    assert r.c.state is State.PAUSED
    n = len(r.ad.calls)
    r.go(0.3, left=0.7, right=0.1)
    r.go(0.3)
    r.c.request_click()
    r.go(0.2)
    assert len(r.ad.calls) == n


def test_mirrored_setup_can_swap_the_eyes_by_remapping():
    r = Rig(left="wink_right", right="wink_left")
    r.go(0.3, left=0.1, right=0.7)
    r.go(0.1)
    assert r.buttons == CLICK_L


def test_mouth_as_the_click_gesture():
    r = Rig(left="mouth", right="none")
    r.go(0.3, mouth=0.6)
    r.go(0.1)
    assert r.buttons == CLICK_L
    r.go(0.5, left=0.7, right=0.1)  # winks do nothing in this setup
    r.go(0.3)
    assert r.buttons == CLICK_L


def test_keyboard_key_clicks_at_the_cursor():
    r = Rig(left="none", right="none")
    r.go(1.0, yaw_rate=-5.0)
    r.c.request_click()
    r.go(1 / 30)  # one frame
    assert r.buttons == CLICK_L
    assert abs(r.event_pos[0][0] - r.ad.pos[0]) <= 2  # the same frame's movement comes after the click


def test_keyboard_click_waits_until_ctrl_and_alt_are_released():
    r = Rig(left="none", right="none")
    r.ad.modifiers = True
    r.c.request_click()
    r.go(0.3)
    assert r.buttons == []  # would have been a Ctrl+Alt+click
    r.ad.modifiers = False
    r.go(0.1)
    assert r.buttons == CLICK_L


def test_keyboard_click_is_dropped_if_the_keys_stay_down():
    r = Rig(left="none", right="none")
    r.ad.modifiers = True
    r.c.request_click()
    r.go(2.5)
    r.ad.modifiers = False
    r.go(0.3)
    assert r.buttons == []


def test_dwell_clicks_once_after_the_cursor_rests():
    r = Rig(left="dwell", right="none")
    r.go(2.0)
    assert r.buttons == []  # the cursor has not been moved yet
    r.go(0.5, yaw_rate=-10.0)
    r.go(1.5)
    assert r.buttons == CLICK_L
    r.go(3.0)
    assert r.buttons == CLICK_L


def test_no_click_source_means_no_clicks():
    r = Rig(left="none", right="none")
    r.go(0.3, left=0.7, right=0.1)
    r.go(0.3)
    assert r.buttons == []


def test_default_config_has_clicks_off():
    assert dataclasses.asdict(Config().click)["left"] == "none"


def test_uneven_eyes_while_looking_at_the_keyboard_do_not_click():
    r = Rig()
    r.go(1.0, left=0.65, right=0.2, pitch=28.0)  # measured on a real recording, no wink involved
    r.go(0.5)
    assert r.buttons == [] and r.c.state is State.ACTIVE
    assert r.c.gestures_ignored == 1  # counted once, for the log


def test_uneven_eyes_right_after_the_face_is_found_again_do_not_click():
    r = Rig()
    r.go(0.1, face=False)
    r.go(0.3, left=0.6, right=0.1)
    r.go(0.5)
    assert r.buttons == []


def test_wink_cut_short_by_turning_away_is_dropped_not_clicked():
    r = Rig()
    r.go(0.3, left=0.7, right=0.1)
    r.go(0.3, left=0.7, right=0.1, pitch=28.0)
    r.go(0.5)
    assert r.buttons == []
    r.go(0.2, left=0.7, right=0.1)  # and the next real wink still works
    r.go(0.5)
    assert r.buttons == CLICK_L


def test_turning_away_during_a_drag_keeps_holding_until_a_wink_drops_it():
    r = Rig()
    r.go(1.0, left=0.7, right=0.1)  # long wink: grab
    r.go(0.5)
    r.go(0.5, pitch=28.0)
    r.go(0.6)
    assert r.buttons == [(L, True)]
    r.go(0.2, left=0.7, right=0.1)
    r.go(0.5)
    assert r.buttons == CLICK_L


# ---- held winks: the default. Close one eye for half a second, hear the tick, let go. ----

WINK_L = {"left": 0.6, "right": 0.25}  # as measured: the other eye stays a little closed
WINK_R = {"left": 0.5, "right": 0.75}  # this user's right wink: the left eye half closes with it


def held(**kw):
    return Rig(quick=False, **kw)


def test_held_blinks_of_any_length_do_not_click():
    r = held()
    r.go(0.2, left=0.78, right=0.76)
    r.go(0.5)
    r.go(0.9, left=0.8, right=0.78)
    r.go(0.5)
    assert r.buttons == [] and r.ready == []


def test_a_quick_wink_does_nothing_and_a_held_one_clicks_when_let_go():
    r = held()
    r.go(0.3, **WINK_L)
    r.go(0.5)
    assert r.buttons == [] and r.ready == []
    t0 = r.t
    r.go(0.7, **WINK_L)
    assert r.buttons == []  # nothing until the eye opens
    assert len(r.ready) == 1 and 0.45 <= r.ready[0] - t0 <= 0.6  # the tick after half a second
    r.go(0.1)
    assert r.buttons == CLICK_L and r.events == ["left click"]


def test_held_right_wink_is_a_right_click():
    r = held()
    r.go(0.7, **WINK_R)
    r.go(0.1)
    assert r.buttons == [(R, True), (R, False)]


def test_held_click_lands_where_the_cursor_was_before_the_eye_closed():
    r = held()
    r.go(1.0, yaw_rate=-5.0)
    r.go(1.0)  # until the cursor has settled
    aimed = r.ad.pos
    r.yaw -= 1.0  # closing the eye nudges the head a degree
    r.go(0.7, **WINK_L)
    r.go(0.1)
    assert r.event_pos == [aimed]


def test_two_held_winks_on_the_same_spot_are_a_double_click():
    r = held()
    r.go(0.7, **WINK_L)
    r.go(0.4)
    r.go(0.7, **WINK_L)
    r.go(0.1)
    assert r.buttons == CLICK_L * 3  # the first click, then both halves of a double click
    assert r.events == ["left click", "double click"]
    assert len({p for p in r.event_pos}) == 1
    r.go(0.4)
    r.go(0.7, **WINK_L)
    r.go(0.1)
    assert r.events[-1] == "left click"  # a third in a row starts again


def test_held_winks_on_one_spot_with_a_pause_between_are_separate_clicks():
    r = held()
    r.go(0.7, **WINK_L)
    r.go(1.3)  # the next one begins more than a second after the click
    r.go(0.7, **WINK_L)
    r.go(0.1)
    assert r.events == ["left click", "left click"] and r.buttons == CLICK_L * 2


def test_head_that_moved_as_the_eye_closed_only_delays_the_click():
    r = held()
    r.go(0.2, yaw_rate=-20.0, **WINK_L)  # 4 degrees while the eye is closing
    r.go(0.7, **WINK_L)  # then still, eye kept closed
    r.go(0.1)
    assert r.buttons == CLICK_L and len(r.ready) == 1


def test_two_held_winks_in_different_places_are_two_clicks():
    r = held()
    r.go(0.7, **WINK_L)
    r.go(0.1)
    r.go(0.5, yaw_rate=-12.0)  # aim somewhere else
    r.go(0.3)
    r.go(0.7, **WINK_L)
    r.go(0.1)
    assert r.events == ["left click", "left click"] and r.buttons == CLICK_L * 2
    assert abs(r.event_pos[1][0] - r.event_pos[0][0]) > 30
    r.go(0.3)
    r.go(0.7, **WINK_L)  # and now a second one here: a double click here
    r.go(0.1)
    assert r.events[-1] == "double click" and r.event_pos[-1] == r.event_pos[1]


def test_held_wink_kept_past_the_limit_grabs_and_the_next_one_drops():
    r = held()
    r.go(1.4, **WINK_L)
    assert r.buttons == []  # still time to let go and click
    r.go(0.3, **WINK_L)
    assert r.buttons == [(L, True)] and r.events == ["grab"]
    r.go(0.2)
    r.go(1.0, yaw_rate=-8.0)
    assert r.buttons == [(L, True)]  # carried along
    r.go(0.3)
    r.go(0.6, **WINK_L)
    assert r.buttons == [(L, True), (L, False)] and r.events == ["grab", "drop"]
    r.go(0.5)
    assert r.buttons == [(L, True), (L, False)]  # the wink that drops does not click as well


def test_held_wink_does_not_count_while_the_head_is_moving():
    r = held()
    r.go(0.8, yaw_rate=-10.0, **WINK_L)  # 8 degrees during the hold: scores cannot be believed
    r.go(0.3)
    assert r.buttons == [] and r.ready == []
    r.go(0.7, **WINK_L)  # head still again
    r.go(0.1)
    assert r.buttons == CLICK_L


def test_held_wink_across_dropped_frames():
    r = held()
    r.go(0.3, **WINK_L)
    r.go(0.15, sample=False)  # a short stall: the hold carries on
    r.go(0.3, **WINK_L)
    r.go(0.1)
    assert r.buttons == CLICK_L
    r = held()
    r.go(0.25, **WINK_L)
    r.go(0.4, sample=False)  # nothing was seen for longer than can be bridged
    r.go(0.25, **WINK_L)
    r.go(0.2)
    assert r.buttons == [] and r.ready == []


@pytest.mark.parametrize("fps", [15, 30, 60])
def test_held_wink_is_one_click_at_any_frame_rate(fps):
    r = held(fps=fps)
    r.go(0.75, **WINK_L)
    r.go(0.2)
    assert r.buttons == CLICK_L and len(r.ready) == 1
    r.go(0.35, **WINK_L)
    r.go(0.2)
    assert r.buttons == CLICK_L


def test_closing_both_eyes_to_pause_never_clicks_with_held_winks():
    r = held()
    r.go(2.3, left=0.85, right=0.7)  # uneven, as real closed eyes are
    assert r.c.state is State.PAUSED and r.buttons == [] and r.ready == []
