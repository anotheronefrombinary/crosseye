"""Wires camera -> face tracking -> controller -> OS adapter. Runs off the interface thread."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from eyemouse.capture import Camera
from eyemouse.config import Config
from eyemouse.core.controller import Controller
from eyemouse.core.head_aim import make_aim
from eyemouse.core.types import Button, FaceSample, State
from eyemouse.tracking import FaceTracker
from eyemouse.watchdog import WatchdogClient

_TONES = {State.ACTIVE: (880, 120), State.PAUSED: (440, 200)}
_OTHER_TONE = (300, 90)


def make_adapter() -> Any:
    if sys.platform == "win32":
        from eyemouse.platform.windows import WindowsAdapter

        return WindowsAdapter()
    raise SystemExit(f"No adapter for {sys.platform} yet. See docs/adding-an-os-adapter.md.")


class Runtime:
    def __init__(
        self,
        cfg: Config,
        log: Callable[[str], None] = print,
        adapter: Any = None,
        camera: Any = None,
        watchdog: Any = None,
    ) -> None:
        """`adapter`, `camera` and `watchdog` can be replaced by test doubles."""
        self.cfg = cfg
        self.log = log
        self.adapter = adapter or make_adapter()
        self.camera = camera or Camera(cfg.camera)
        self.tracker = FaceTracker()
        self.watchdog = watchdog or WatchdogClient(cfg.safety.watchdog_timeout_s)
        dct = getattr(self.adapter, "double_click_time_s", None)
        if dct is not None:
            cfg = dataclasses.replace(cfg, click=dataclasses.replace(cfg.click, double_click_s=dct()))
            self.cfg = cfg
        self.events: list[dict[str, object]] = []  # state changes and clicks: numbers and words only
        self._t0 = time.perf_counter()
        self._stamp = time.strftime("%Y%m%d-%H%M%S")
        self.session_log: Path | None = None  # opt-in: a folder to keep the session file in
        # With the session log on: one row of numbers per frame (scores, head pose, state, cursor).
        self._frames: list[tuple[float, ...]] = []
        self._frames_lock = threading.Lock()
        self._frames_saved_t = 0.0
        self.controller = Controller(
            cfg,
            make_aim(cfg.aim),
            self.adapter,
            on_state=self._on_state,
            on_buttons=self.watchdog.buttons,
            on_event=self._on_event,
        )
        self.latency_ms: list[float] = []
        self.frame_dt_ms: list[float] = []
        self.last_sample: FaceSample | None = None
        self.debug = False
        self._last_debug = 0.0
        self._stop = threading.Event()
        hk = cfg.hotkeys
        self.adapter.add_hotkey(hk.pause_modifiers, hk.pause_key, self.controller.request_toggle)
        self.adapter.add_hotkey(hk.recentre_modifiers, hk.recentre_key, self.controller.request_recentre)
        self.adapter.add_hotkey(hk.click_modifiers, hk.click_key, self.controller.request_click)

    def _on_event(self, kind: str, t: float, pos: tuple[int, int]) -> None:
        self.events.append({"s": round(t - self._t0, 3), "event": kind, "x": pos[0], "y": pos[1]})
        if kind != "ready":
            self._autosave()
            self.log(f"[{time.strftime('%H:%M:%S')}] {kind} at {pos[0]}, {pos[1]}")
        if self.cfg.sounds and sys.platform == "win32":
            from eyemouse.platform.windows import beep

            # "ready": the gesture has been held long enough, let go to click. Lower and longer: grabbed.
            beep(*{"ready": (1000, 60), "grab": (600, 80), "drop": (800, 40)}.get(kind, (1500, 25)))

    def _on_state(self, old: State, new: State) -> None:
        why = ""
        if new is State.FACE_LOST:
            why = self.controller.why_no_face
        elif new is State.MOUSE_OVERRIDE:
            why = self.controller.why_override
        last = self.events[-1] if self.events else None
        entry: dict[str, object] = {
            "s": round(time.perf_counter() - self._t0, 3),
            "event": "state",
            "from": old.value,
            "to": new.value,
        }
        if why:
            entry["why"] = why
        if new is State.MOUSE_OVERRIDE and last and "click" in str(last["event"]):
            entry["seconds_after_our_own_click"] = round(float(entry["s"]) - float(last["s"]), 3)  # type: ignore[arg-type]
        self.events.append(entry)
        self._autosave()
        self.log(f"[{time.strftime('%H:%M:%S')}] {new.value}" + (f" ({why})" if why else ""))
        if new is State.ADMIN_WINDOW:
            self.log(
                "  The window in front runs as administrator. Windows does not let a normal app control it.\n"
                "  Switch to another window, or use the physical mouse there."
            )
        if self.cfg.sounds and sys.platform == "win32":
            from eyemouse.platform.windows import beep

            beep(*_TONES.get(new, _OTHER_TONE))

    def stop(self) -> None:
        self._stop.set()

    def run(self, seconds: float | None = None) -> None:
        """Process frames until stop() is called, or for `seconds`."""
        self.adapter.start()
        for err in self.adapter.hotkey_errors:
            self.log("WARNING: " + err)
        if not self.adapter.raw_input_ok:
            self.log(
                "WARNING: could not listen for the physical mouse; using the cursor-position check only."
            )
        if not self.camera.start():
            self.log(
                "No camera could be opened. Close other apps that use the camera (Teams, Zoom,\n"
                "browser tabs, the Camera app), or choose another one with --camera 1. Still trying..."
            )
        for p in self.camera.probe:
            mark = " <- in use" if p.get("chosen") else ""
            self.log(f"  camera mode {p['mode']}: {p.get('width', '?')}x{p.get('height', '?')} "
                     f"{p.get('format', '')} at {p['fps']} fps{mark}")  # fmt: skip
        seq, last_t = 0, None
        end = None if seconds is None else time.perf_counter() + seconds
        try:
            while not self._stop.is_set() and (end is None or time.perf_counter() < end):
                got = self.camera.newest(seq, timeout=0.1)
                self.watchdog.heartbeat()
                if got is None:
                    self.controller.step(time.perf_counter(), None, camera_ok=self.camera.ok)
                    continue
                seq, frame, t = got
                rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                sample = self.tracker.process(rgb, t)
                self.last_sample = sample
                if self.debug and t - self._last_debug >= 0.5:
                    self._last_debug = t
                    self.log(
                        f"  {self.controller.state.value:22s} face={sample.face} "
                        f"yaw={sample.yaw:6.1f} pitch={sample.pitch:6.1f} "
                        f"blinkL={sample.blink_left:.2f} blinkR={sample.blink_right:.2f} "
                        f"cursor={self.adapter.cursor_pos()}"
                    )
                self.controller.step(t, sample, camera_ok=True)
                if self.session_log is not None:
                    self._record_frame(t, sample)
                self.latency_ms.append((time.perf_counter() - t) * 1000)
                if last_t is not None:
                    self.frame_dt_ms.append((t - last_t) * 1000)
                last_t = t
        finally:
            self.shutdown()

    FRAME_COLUMNS = (
        "s", "face", "yaw", "pitch", "blink_left", "blink_right", "jaw_open", "brow_up",
        "state", "gestures_count", "left_held", "cursor_x", "cursor_y",
    )  # fmt: skip

    def _record_frame(self, t: float, s: FaceSample) -> None:
        c = self.controller
        x, y = self.adapter.cursor_pos()
        self._frames.append(
            (t - self._t0, s.face, s.yaw, s.pitch, s.blink_left, s.blink_right, s.jaw_open, s.brow_up,
             list(State).index(c.state), c.gesture_trusted, Button.LEFT in c.held, x, y)
        )  # fmt: skip
        if t - self._frames_saved_t >= 20.0:
            self._frames_saved_t = t
            self.write_frames()

    def write_frames(self) -> None:
        """The opt-in numeric log: scores and angles per frame. Never images."""
        if self.session_log is None or not self._frames:
            return
        # Written whole to a second file and then swapped in, one writer at a time: the last
        # write at shutdown can meet the periodic one, and a half-written log cannot be read.
        with contextlib.suppress(OSError), self._frames_lock:
            self.session_log.mkdir(exist_ok=True)
            final = self.session_log / f"session-{self._stamp}-frames.npz"
            part = final.with_name(final.name + ".part.npz")
            np.savez_compressed(
                part,
                columns=np.array(self.FRAME_COLUMNS),
                states=np.array([st.value for st in State]),
                frames=np.array(self._frames, dtype=np.float64),
            )
            os.replace(part, final)

    def shutdown(self) -> None:
        self.write_frames()
        self.controller.release_all()
        self.watchdog.close()
        self.camera.stop()
        self.adapter.stop()
        self.tracker.close()

    def _autosave(self) -> None:
        """With the session log on, rewrite it at every event, so closing the window loses nothing."""
        if self.session_log is not None:
            with contextlib.suppress(OSError):
                self.write_session(self.session_log)

    def write_session(self, folder: Path = Path("reports")) -> Path:
        """Save what happened in this session: state changes, clicks and timing. No images."""
        folder.mkdir(exist_ok=True)
        out = folder / f"session-{self._stamp}.json"
        cc = self.cfg.click
        body = {
            "date": time.strftime("%Y-%m-%d %H:%M:%S"),
            "seconds": round(time.perf_counter() - self._t0, 1),
            "aim": self.cfg.aim.mode,
            "aim_settings": dataclasses.asdict(
                getattr(self.cfg.aim, self.cfg.aim.mode, self.cfg.aim.relative)
            ),
            "eyebrow_pitch_correction_deg_per_unit": self.cfg.aim.pitch_per_brow_deg,
            "click": {
                "left": cc.left,
                "right": cc.right,
                "channels": {k: dataclasses.asdict(v) for k, v in cc.channels.items()},
            },
            "keep_aligned": self.cfg.aim.keep_aligned,
            "cursor_held_for_a_closing_eye_n": self.controller.holds
            if self.cfg.aim.eye_hold_on > 0
            else "off",
            "gestures_ignored_head_turned_away_or_face_just_found": self.controller.gestures_ignored,
            "gestures_count_within_deg_of": {
                "yaw": [cc.rest_yaw_deg, cc.pose_yaw_deg],
                "pitch": [cc.rest_pitch_deg, cc.pose_pitch_deg],
            },
            "stats": self.stats(),
            "events": self.events,
        }
        out.write_text(json.dumps(body, indent=2), encoding="utf-8")
        return out

    def stats(self) -> dict[str, object]:
        def pct(v: list[float], q: float) -> float | str:
            return round(float(np.percentile(v, q)), 1) if v else "not measured"

        return {
            "frames": len(self.latency_ms),
            "frame_received_to_cursor_moved_ms_median": pct(self.latency_ms, 50),
            "frame_received_to_cursor_moved_ms_p95": pct(self.latency_ms, 95),
            "frame_interval_ms_median": pct(self.frame_dt_ms, 50),
            "frame_interval_ms_p95": pct(self.frame_dt_ms, 95),
            "camera_modes_tried": self.camera.probe,
        }
