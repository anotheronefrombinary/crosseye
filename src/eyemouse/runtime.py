"""Wires camera -> face tracking -> controller -> OS adapter. Runs off the interface thread."""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable
from typing import Any

import cv2
import numpy as np

from eyemouse.capture import Camera
from eyemouse.config import Config
from eyemouse.core.controller import Controller
from eyemouse.core.head_aim import make_aim
from eyemouse.core.types import FaceSample, State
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
        self.controller = Controller(
            cfg, make_aim(cfg.aim), self.adapter, on_state=self._on_state, on_buttons=self.watchdog.buttons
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

    def _on_state(self, old: State, new: State) -> None:
        self.log(f"[{time.strftime('%H:%M:%S')}] {new.value}")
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
                self.latency_ms.append((time.perf_counter() - t) * 1000)
                if last_t is not None:
                    self.frame_dt_ms.append((t - last_t) * 1000)
                last_t = t
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        self.controller.release_all()
        self.watchdog.close()
        self.camera.stop()
        self.adapter.stop()
        self.tracker.close()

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
