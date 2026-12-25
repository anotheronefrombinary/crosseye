"""The safety state machine and pointer loop.

Pure logic: it is given timestamps and samples, and talks to the operating
system only through an OSAdapter. It never reads a clock, camera or screen.

Rules it enforces:
- Starts paused. While paused it makes no adapter calls at all.
- Any reason to stop (pause, face lost, camera lost, physical mouse, administrator
  window) stops movement and releases every held button.
- Holding both eyes closed toggles pause, and is the only gesture active while paused.
"""

from __future__ import annotations

import math
import queue
from collections.abc import Callable

from eyemouse.config import Config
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

    # ---- requests from other threads (hotkeys) -------------------------------------------

    def request_toggle(self) -> None:
        self._requests.put("toggle")

    def request_recentre(self) -> None:
        self._requests.put("recentre")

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

    def _toggle(self, t: float) -> None:
        if self.state is State.PAUSED:
            self._face_since = None
            self._set(State.ACTIVE, t)
        else:
            self._set(State.PAUSED, t)

    def _usable(self, s: FaceSample | None) -> bool:
        sc = self.cfg.safety
        return s is not None and s.face and abs(s.yaw) <= sc.max_yaw_deg and abs(s.pitch) <= sc.max_pitch_deg

    # ---- the loop ------------------------------------------------------------------------

    def step(self, t: float, sample: FaceSample | None, camera_ok: bool = True) -> None:
        """Advance to time `t`. `sample` is the newest frame, or None if none arrived."""
        sc = self.cfg.safety
        while not self._requests.empty():
            req = self._requests.get()
            if req == "toggle":
                self._toggle(t)
            elif req == "recentre" and self.state is State.ACTIVE:
                self._recentre()

        face = camera_ok and self._usable(sample)

        # Eyes-closed gesture: works in every state, and is the only thing that works while paused.
        # A step without a new frame carries no information, and a single frame below the
        # threshold (or a short tracking dropout) does not restart the count.
        both_closed = (
            face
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
        if not external and self.state is State.MOUSE_OVERRIDE:
            # While the user has the mouse, any cursor change at all is theirs. Touchpads do
            # not always show up as a physical device, and slow positioning moves few pixels.
            external = self._expected is not None and pos != self._expected
        elif not external and self._expected is not None:
            far = self._dist(pos, self._expected) > sc.cursor_mismatch_px
            far_prev = (
                self._prev_expected is None or self._dist(pos, self._prev_expected) > sc.cursor_mismatch_px
            )
            external = far and far_prev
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
            return
        if self._closed_since is not None and t - self._closed_since >= sc.eyes_closed_freeze_s:
            self.aim.reset()  # eyes closed: do not move, and start fresh when they open
            return
        dx, dy = self.aim.update(t, sample.yaw, sample.pitch)
        if self._expected is None:
            self._expected = pos
        if dx == 0.0 and dy == 0.0:
            return
        fx = self._expected[0] + self._frac[0] + dx
        fy = self._expected[1] + self._frac[1] + dy
        ix, iy = clamp_to_displays(round(fx), round(fy), self.adapter.displays())
        # Keep the sub-pixel remainder only when we were not clamped at an edge.
        self._frac = (fx - ix if abs(fx - ix) <= 0.5 else 0.0, fy - iy if abs(fy - iy) <= 0.5 else 0.0)
        if (ix, iy) == self._expected:
            return
        if self.adapter.move_to(ix, iy):
            self._prev_expected, self._expected = self._expected, (ix, iy)
        else:
            self._last_admin_poll = -math.inf  # refused: find out why on the next step

    def _recentre(self) -> None:
        """Cursor to the middle of the primary display, and the current head pose becomes neutral."""
        cx, cy = self.adapter.displays()[0].centre
        self._restart_aim()
        if self.adapter.move_to(cx, cy):
            self._expected = (cx, cy)

    @staticmethod
    def _dist(a: tuple[int, int], b: tuple[int, int]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])
