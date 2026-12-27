"""The safety state machine and pointer loop.

Pure logic: it is given timestamps and samples, and talks to the operating
system only through an OSAdapter. It never reads a clock, camera or screen.

Rules it enforces:
- Starts paused. While paused it makes no adapter calls at all.
- Any reason to stop (pause, face lost, camera lost, physical mouse, administrator
  window) stops movement and releases every held button.
- Holding both eyes closed toggles pause, and is the only gesture active while paused.
- Clicks happen only while active. A click lands where the cursor was just before the
  gesture began, and the cursor is held still while the gesture lasts.
"""

from __future__ import annotations

import math
import queue
from collections import deque
from collections.abc import Callable

from eyemouse.config import Config
from eyemouse.core.clicks import Act, Action, ClickMachine
from eyemouse.core.gestures import Dwell, EyeClosing, Switch, Trust, signal
from eyemouse.core.head_aim import HeadAim
from eyemouse.core.types import Button, FaceSample, State
from eyemouse.platform.base import OSAdapter, clamp_to_displays


class Controller:
    def __init__(
        self,
        cfg: Config,
        aim: HeadAim,
        adapter: OSAdapter,
        on_state: Callable[[State, State], None] | None = None,
        on_buttons: Callable[[frozenset[Button]], None] | None = None,
        on_event: Callable[[str, float, tuple[int, int]], None] | None = None,
    ) -> None:
        self.cfg = cfg
        self.aim = aim
        self.adapter = adapter
        self._on_state = on_state
        self._on_buttons = on_buttons
        self.state = State.PAUSED
        self._requests: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._held: set[Button] = set()
        self._last_face_t = -math.inf
        self._face_since: float | None = None
        self._closed_since: float | None = None
        self._closed_last_t = -math.inf
        self._closed_fired = False
        self._expected: tuple[int, int] | None = None
        self._prev_expected: tuple[int, int] | None = None
        self._frac = (0.0, 0.0)
        self._last_external_t = -math.inf
        self._last_admin_poll = -math.inf
        self.why_no_face = ""  # plain words, for the session log
        self.why_override = ""
        # Clicks.
        self._on_event = on_event
        cc = cfg.click
        self._sources = {Button.LEFT: cc.left, Button.RIGHT: cc.right}
        self._switches = {
            b: Switch(cc.channels[src], cc.max_sample_gap_s)
            for b, src in self._sources.items()
            if src in cc.channels
        }
        self._machines = {
            Button.LEFT: ClickMachine(cc.long_press_s, cc.double_click_s, True, cc.double_window_s),
            Button.RIGHT: ClickMachine(cc.long_press_s, cc.double_click_s, False),
        }
        self._rise_pose: dict[Button, tuple[float, float]] = {}  # head angle when a gesture began
        self._dwell = {
            b: Dwell(cc.dwell_s, cc.dwell_radius_px) for b, src in self._sources.items() if src == "dwell"
        }
        self._trust = Trust(cc)
        ac = cfg.aim
        self._eye_closing = EyeClosing(ac.eye_hold_on, ac.eye_hold_off, ac.eye_rise_s, ac.eye_hold_max_s)
        self._open_pose = (0.0, 0.0)  # head angle at the last frame with the eyes open
        self.holds = 0  # times the cursor was held for a closing eye (for the opt-in numeric log)
        self.gesture_trusted = False  # for the opt-in numeric log
        self.gestures_ignored = 0  # gestures that came while the face scores could not be believed
        self._ignoring: set[Button] = set()
        self._history: deque[tuple[float, tuple[int, int]]] = deque()
        self._press_pos: dict[Button, tuple[int, int]] = {}
        self._last_click_pos: tuple[int, int] | None = None
        self._settle_until = -math.inf
        self._key_click_t: float | None = None

    # ---- requests from other threads (hotkeys) -------------------------------------------

    def request_toggle(self) -> None:
        self._requests.put("toggle")

    def request_recentre(self) -> None:
        self._requests.put("recentre")

    def request_click(self) -> None:
        """A left click at the cursor, from the keyboard alternative."""
        self._requests.put("click")

    # ---- buttons (used by the click logic in M2 and by the watchdog self-test) -----------

    @property
    def held(self) -> frozenset[Button]:
        return frozenset(self._held)

    def press(self, button: Button) -> bool:
        if self.state is not State.ACTIVE or button in self._held:
            return False
        if not self.adapter.button(button, True):
            return False
        self._held.add(button)
        self._notify_buttons()
        return True

    def release(self, button: Button) -> None:
        if button in self._held:
            self.adapter.button(button, False)
            self._held.discard(button)
            self._notify_buttons()

    def release_all(self) -> None:
        for b in list(self._held):
            self.release(b)

    def _notify_buttons(self) -> None:
        if self._on_buttons:
            self._on_buttons(frozenset(self._held))

    # ---- state ---------------------------------------------------------------------------

    def _set(self, new: State, t: float) -> None:
        if new is self.state:
            return
        old, self.state = self.state, new
        if new is not State.ACTIVE:
            self.release_all()
            self._reset_clicks()
        else:
            if old is State.FACE_LOST and self.cfg.aim.keep_aligned:
                self._expected = self._prev_expected = None  # the aim keeps its relation
            else:
                self._restart_aim()
            self._last_face_t = t
        if self._on_state:
            self._on_state(old, new)

    def _restart_aim(self) -> None:
        self.aim.reset()
        self._expected = None
        self._prev_expected = None
        self._frac = (0.0, 0.0)

    def _reset_clicks(self) -> None:
        for sw in self._switches.values():
            sw.reset()
        for m in self._machines.values():
            m.reset()
        for d in self._dwell.values():
            d.reset()
        self._trust.reset()
        self._history.clear()
        self._press_pos.clear()
        self._rise_pose.clear()
        self._settle_until = -math.inf
        self._key_click_t = None

    def _toggle(self, t: float) -> None:
        if self.state is State.PAUSED:
            self._face_since = None
            self.adapter.physical_mouse_activity()  # movement from before now is not a takeover
            self._set(State.ACTIVE, t)
        else:
            self._set(State.PAUSED, t)

    def _usable(self, s: FaceSample | None) -> bool:
        sc = self.cfg.safety
        if s is None:
            return False  # no new frame: says nothing about the face
        if not s.face:
            self.why_no_face = "no face found in the picture"
            return False
        if abs(s.yaw) > sc.max_yaw_deg or abs(s.pitch) > sc.max_pitch_deg:
            self.why_no_face = f"head turned too far (yaw {s.yaw:.0f}, pitch {s.pitch:.0f} degrees)"
            return False
        return True

    # ---- the loop ------------------------------------------------------------------------

    def step(self, t: float, sample: FaceSample | None, camera_ok: bool = True) -> None:
        """Advance to time `t`. `sample` is the newest frame, or None if none arrived."""
        sc = self.cfg.safety
        while not self._requests.empty():
            req = self._requests.get()
            if req == "toggle":
                self._toggle(t)
            elif req == "recentre" and self.state is State.ACTIVE:
                self._recentre(t)
            elif req == "click" and self.state is State.ACTIVE and self.cfg.click.key_click:
                self._key_click_t = t

        face = camera_ok and self._usable(sample)

        # Eyes-closed gesture: works in every state, and is the only thing that works while paused.
        # A step without a new frame carries no information, and a single frame below the
        # threshold (or a short tracking dropout) does not restart the count.
        # A wink in progress is not "both eyes closed", even if the other eye half closes with it.
        winking = any(sw.on or sw.rising for sw in self._switches.values())
        both_closed = (
            face
            and not winking
            and sample is not None
            and sample.blink_left >= sc.eyes_closed_score
            and sample.blink_right >= sc.eyes_closed_score
        )
        if both_closed:
            self._closed_last_t = t
            if self._closed_since is None:
                self._closed_since = t
            if not self._closed_fired and t - self._closed_since >= sc.eyes_closed_toggle_s:
                self._closed_fired = True
                self._toggle(t)
        elif self._closed_since is not None and t - self._closed_last_t > sc.eyes_closed_gap_s:
            self._closed_since = None
            self._closed_fired = False

        if self.state is State.PAUSED:
            return

        # Camera and face.
        if face:
            self._last_face_t = t
            if self._face_since is None:
                self._face_since = t
        else:
            self._face_since = None
        if not camera_ok:
            self._set(State.CAMERA_LOST, t)
        elif self.state is State.CAMERA_LOST:
            self._set(State.FACE_LOST, t)
        if self.state is State.ACTIVE and t - self._last_face_t > sc.face_lost_after_s:
            self._set(State.FACE_LOST, t)
        face_back = self._face_since is not None and t - self._face_since >= sc.face_return_after_s
        if self.state is State.FACE_LOST and face_back:
            self._set(State.ACTIVE, t)
        if self.state in (State.CAMERA_LOST, State.FACE_LOST):
            return

        # Administrator window in front: we are not allowed to control it, and we do not try.
        if t - self._last_admin_poll >= sc.admin_poll_s:
            self._last_admin_poll = t
            elevated = self.adapter.foreground_is_elevated()
            if elevated and self.state is not State.ADMIN_WINDOW:
                self._set(State.ADMIN_WINDOW, t)
            elif not elevated and self.state is State.ADMIN_WINDOW:
                self._set(State.ACTIVE, t)
        if self.state is State.ADMIN_WINDOW:
            return

        # The physical mouse always wins.
        pos = self.adapter.cursor_pos()
        external = self.adapter.physical_mouse_activity()
        if external:
            self.why_override = "a physical mouse or touchpad reported movement"
        if not external and self.state is State.MOUSE_OVERRIDE:
            # While the user has the mouse, any cursor change at all is theirs. Touchpads do
            # not always show up as a physical device, and slow positioning moves few pixels.
            external = self._expected is not None and pos != self._expected
            if external:
                self.why_override = "the cursor moved while the user had the mouse"
        elif not external and self._expected is not None:
            far = self._dist(pos, self._expected) > sc.cursor_mismatch_px
            far_prev = (
                self._prev_expected is None or self._dist(pos, self._prev_expected) > sc.cursor_mismatch_px
            )
            external = far and far_prev
            if external:
                gap = self._dist(pos, self._expected)
                self.why_override = f"the cursor was {gap:.0f} px from where this app put it"
        if external:
            self._last_external_t = t
            self._set(State.MOUSE_OVERRIDE, t)
        elif self.state is State.MOUSE_OVERRIDE and t - self._last_external_t >= sc.mouse_idle_resume_s:
            self._set(State.ACTIVE, t)
        if self.state is not State.ACTIVE:
            # Track the cursor so that only new movement counts as the physical mouse.
            self._expected, self._prev_expected = pos, None
            return

        if not face or sample is None:
            if sample is not None:
                self._trust.reset()  # a frame without a usable face
                self._eye_closing.reset()
            return
        if self._expected is None:
            self._expected = pos
        # Raised eyebrows tilt the tracked angle; take the measured share out (0 if not calibrated).
        pitch = sample.pitch - self.cfg.aim.pitch_per_brow_deg * sample.brow_up
        # A wink often starts like a blink (both eyes close, one reopens), so a wink that has
        # already begun is not treated as closed eyes.
        if (
            not winking
            and both_closed  # now, not a moment ago: the timer outlives the eyes by a short gap
            and self._closed_since is not None
            and t - self._closed_since >= sc.eyes_closed_freeze_s
        ):
            # Eyes closed: do not move. Where the head went meanwhile counts when they open.
            self.aim.hold(t, sample.yaw, pitch)
            self._eye_closing.update(t, sample, may_start=False)
            for sw in self._switches.values():
                sw.reset()  # and a long closure of both eyes is never a wink
            return
        was_closing = self._eye_closing.closing
        slow = self.aim.speed < self.cfg.aim.eye_hold_below_deg_s
        closing = self._eye_closing.update(t, sample, may_start=slow)
        if closing and math.hypot(sample.yaw - self._open_pose[0], pitch - self._open_pose[1]) > (
            self.cfg.aim.eye_hold_max_move_deg
        ):
            self._eye_closing.reset()  # more than a closing eye can explain: the head is moving
            closing = False
        if not closing:
            self._open_pose = (sample.yaw, pitch)
        held = self._gestures(t, sample)  # the cursor stays still during a gesture
        self._history.append((t, self._expected))
        while self._history and t - self._history[0][0] > 2.0:
            self._history.popleft()
        if held or closing:
            # A closing eye shifts the tracked angle, quickly out and slowly back, so following
            # it would leave the cursor somewhere else after every blink.
            self.aim.hold(t, sample.yaw, pitch)
            if closing:
                self.holds += not was_closing
                for dwell in self._dwell.values():
                    dwell.reset()  # a cursor that is being held is not "holding still to click"
            return
        dx, dy = self.aim.update(t, sample.yaw, pitch)
        if dx == 0.0 and dy == 0.0:
            return
        fx = self._expected[0] + self._frac[0] + dx
        fy = self._expected[1] + self._frac[1] + dy
        ix, iy = clamp_to_displays(round(fx), round(fy), self.adapter.displays())
        # Keep the sub-pixel remainder. At an edge the rest is dropped ("clutch") or kept ("keep").
        keep = self.cfg.aim.keep_aligned
        self._frac = (
            fx - ix if keep or abs(fx - ix) <= 0.5 else 0.0,
            fy - iy if keep or abs(fy - iy) <= 0.5 else 0.0,
        )
        if (ix, iy) == self._expected:
            return
        if self.adapter.move_to(ix, iy):
            self._prev_expected, self._expected = self._expected, (ix, iy)
        else:
            self._last_admin_poll = -math.inf  # refused: find out why on the next step

    # ---- clicks ------------------------------------------------------------------------

    def _pos_before(self, t0: float) -> tuple[int, int]:
        """Where the cursor was at time `t0` (the newest known position not later than it)."""
        assert self._expected is not None
        best = self._history[0][1] if self._history else self._expected
        for ht, hp in self._history:
            if ht > t0:
                break
            best = hp
        return best

    def _place(self, pos: tuple[int, int]) -> None:
        if pos != self._expected and self.adapter.move_to(*pos):
            self._prev_expected, self._expected = self._expected, pos
            self._frac = (0.0, 0.0)

    def _emit(self, kind: str, t: float) -> None:
        if self._on_event and self._expected is not None:
            self._on_event(kind, t, self._expected)

    def _click(self, button: Button, pos: tuple[int, int], t: float, kind: str) -> None:
        self._place(pos)
        if self.press(button):
            self.release(button)
            self._last_click_pos = pos
            self._emit(kind, t)

    def _do(self, button: Button, action: Action, t: float) -> None:
        pos = self._press_pos.get(button, self._expected)
        assert pos is not None
        act = action.act
        if act in (Act.CLICK_SAME_PLACE, Act.DOUBLE) and (
            button is not Button.LEFT
            or self._last_click_pos is None
            or self._dist(pos, self._last_click_pos) > self.cfg.click.double_radius_px
        ):
            # Aimed somewhere else since the last click: an ordinary click, not a double click.
            self._machines[button].not_a_double()
            act = Act.CLICK
        if act is Act.CLICK:
            self._click(button, pos, t, f"{button.value} click")
        elif act is Act.CLICK_SAME_PLACE:
            assert self._last_click_pos is not None
            self._click(button, self._last_click_pos, t, "double click")
        elif act is Act.DOUBLE:
            # Too late for the system to join it to the first click: send both halves now.
            assert self._last_click_pos is not None
            self._click(button, self._last_click_pos, t, "double click")
            if self.press(button):
                self.release(button)
        elif action.act is Act.GRAB:
            self._place(pos)
            if self.press(button):
                self._emit("grab", t)
            else:
                self._machines[button].reset()
        elif action.act is Act.DROP:
            self._place(pos)
            self.release(button)
            self._emit("drop", t)

    def _gestures(self, t: float, sample: FaceSample) -> bool:
        """Run the click logic for this frame. True means: hold the cursor still."""
        assert self._expected is not None
        hold = False
        trusted = self.gesture_trusted = self._trust.update(t, sample)
        for button, sw in self._switches.items():
            if not trusted:
                if signal(self._sources[button], sample) < sw.cfg.on:
                    self._ignoring.discard(button)
                elif button not in self._ignoring:
                    self._ignoring.add(button)
                    self.gestures_ignored += 1
                # Head turned away, or the face only just found again: the scores mean nothing
                # here. A gesture that was in progress is dropped without clicking.
                sw.reset()
                self._machines[button].cancel_press()
                self._press_pos.pop(button, None)
                self._rise_pose.pop(button, None)
                continue
            began = self._rise_pose.get(button)
            if began is not None and max(abs(sample.yaw - began[0]), abs(sample.pitch - began[1])) > (
                self.cfg.click.gesture_max_move_deg
            ):
                sw.reset()  # the head moved while the gesture was being held: start again
                self._rise_pose.pop(button, None)
            ev = sw.update(t, signal(self._sources[button], sample))
            if sw.rising:
                self._rise_pose.setdefault(button, (sample.yaw, sample.pitch))
            else:
                self._rise_pose.pop(button, None)
            if ev == "down":
                # Back to where the user was aiming before the gesture disturbed the head.
                self._press_pos[button] = self._pos_before(sw.onset_t - sw.cfg.lookback_s)
                self._place(self._press_pos[button])
                self._emit("ready", t)  # held long enough: letting go now clicks
            elif ev == "up":
                self._settle_until = t + self.cfg.click.settle_s
            action = self._machines[button].step(t, ev, sw.onset_t)
            if action:
                self._do(button, action, t)
            hold = hold or sw.on
        hold = hold or t < self._settle_until
        if self._key_click_t is not None:
            # The hotkey is Ctrl+Alt+K: wait until the keys are up, or the click would be
            # a Ctrl+Alt+click. Give up after 2 s.
            if t - self._key_click_t > 2.0:
                self._key_click_t = None
            elif not self.adapter.modifier_keys_down():
                self._key_click_t = None
                self._click(Button.LEFT, self._expected, t, "left click (key)")
        if not hold:
            for button, dwell in self._dwell.items():
                if dwell.update(t, self._expected):
                    self._click(button, self._expected, t, f"{button.value} click (dwell)")
        return hold

    def _recentre(self, t: float) -> None:
        """Cursor to the middle of the primary display, and the current head pose becomes neutral."""
        before = self.adapter.cursor_pos()
        cx, cy = self.adapter.displays()[0].centre
        self._restart_aim()
        if self.adapter.move_to(cx, cy):
            # Our own jump: a position read that still shows the old place is not the user's mouse.
            self._expected, self._prev_expected = (cx, cy), before
            landed = self.adapter.cursor_pos()
            late = "" if landed == (cx, cy) else f" (cursor read back at {landed[0]}, {landed[1]})"
            self._emit("recentre" + late, t)

    @staticmethod
    def _dist(a: tuple[int, int], b: tuple[int, int]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])
