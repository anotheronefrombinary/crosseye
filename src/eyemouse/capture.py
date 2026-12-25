"""Camera capture on its own thread. Only the newest frame is kept; there is no queue.

Capture modes are tried in order and the first one that really delivers the
wanted frame rate is used. The frame rate a driver reports is not trusted: on
the development laptop DirectShow reported 30 fps at 720p and delivered 10.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")  # much faster camera start

import cv2  # noqa: E402
import numpy.typing as npt  # noqa: E402

from eyemouse.config import CameraConfig  # noqa: E402


@dataclass(frozen=True)
class Mode:
    name: str
    backend: int
    width: int | None
    height: int | None
    fourcc: str | None


MODES = [
    Mode("720p, Media Foundation", cv2.CAP_MSMF, 1280, 720, None),
    Mode("720p MJPG, DirectShow", cv2.CAP_DSHOW, 1280, 720, "MJPG"),
    Mode("camera default, Media Foundation", cv2.CAP_MSMF, None, None, None),
    Mode("camera default, DirectShow", cv2.CAP_DSHOW, None, None, None),
]


def _fourcc_text(cap: cv2.VideoCapture) -> str:
    v = int(cap.get(cv2.CAP_PROP_FOURCC))
    return "".join(chr((v >> (8 * i)) & 0xFF) for i in range(4)) if v > 0 else "?"


def open_mode(
    index: int, mode: Mode, measure_s: float = 1.0
) -> tuple[cv2.VideoCapture | None, dict[str, object]]:
    cap = cv2.VideoCapture(index, mode.backend)
    info: dict[str, object] = {"mode": mode.name, "opened": cap.isOpened(), "fps": 0.0}
    if not cap.isOpened():
        return None, info
    if mode.width and mode.height:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, mode.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, mode.height)
    if mode.fourcc:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*mode.fourcc))
    cap.set(cv2.CAP_PROP_FPS, 30)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    for _ in range(8):
        if not cap.read()[0]:
            cap.release()
            return None, info
    start, n = time.perf_counter(), 0
    while time.perf_counter() - start < measure_s:
        n += bool(cap.read()[0])
    info.update(
        fps=round(n / (time.perf_counter() - start), 1),
        width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        format=_fourcc_text(cap),
    )
    return cap, info


def open_best(cfg: CameraConfig) -> tuple[cv2.VideoCapture | None, list[dict[str, object]]]:
    """The first mode that delivers cfg.min_fps, else the fastest one, else None."""
    probe: list[dict[str, object]] = []
    for mode in MODES:
        cap, info = open_mode(cfg.index, mode)
        probe.append(info)
        if cap is not None and float(info["fps"]) >= cfg.min_fps:  # type: ignore[arg-type]
            info["chosen"] = True
            return cap, probe
        if cap is not None:
            cap.release()
    working = [i for i, p in enumerate(probe) if float(p["fps"]) > 0]  # type: ignore[arg-type]
    if not working:
        return None, probe
    best = max(working, key=lambda i: float(probe[i]["fps"]))  # type: ignore[arg-type]
    cap, info = open_mode(cfg.index, MODES[best], measure_s=0.3)
    probe[best]["chosen"] = cap is not None
    return cap, probe


class Camera:
    """Reads frames on a background thread and hands out only the newest one."""

    def __init__(self, cfg: CameraConfig) -> None:
        self.cfg = cfg
        self.probe: list[dict[str, object]] = []
        self.ok = False
        self._cond = threading.Condition()
        self._frame: npt.NDArray[Any] | None = None
        self._t = 0.0
        self._seq = 0
        self._stop = threading.Event()
        self._opened_once = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="eyemouse-camera", daemon=True)

    def start(self, wait_s: float = 30.0) -> bool:
        """Start capturing. Returns False if no camera mode worked on the first try."""
        self._thread.start()
        self._opened_once.wait(wait_s)
        return self.ok

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(3)

    def newest(self, after_seq: int, timeout: float) -> tuple[int, npt.NDArray[Any], float] | None:
        """The newest frame if it is newer than `after_seq`, waiting up to `timeout` seconds."""
        with self._cond:
            if self._seq <= after_seq:
                self._cond.wait(timeout)
            if self._seq <= after_seq or self._frame is None:
                return None
            return self._seq, self._frame, self._t

    def _loop(self) -> None:
        while not self._stop.is_set():
            cap, self.probe = open_best(self.cfg)
            self.ok = cap is not None
            self._opened_once.set()
            if cap is None:
                self._stop.wait(self.cfg.reopen_every_s)
                continue
            failures = 0
            while not self._stop.is_set() and failures < 10:
                got, frame = cap.read()
                t = time.perf_counter()
                if not got:
                    failures += 1
                    continue
                failures = 0
                with self._cond:
                    self._frame, self._t = frame, t
                    self._seq += 1
                    self._cond.notify_all()
            cap.release()
            if not self._stop.is_set():
                self.ok = False  # camera disconnected or taken by another app
                self._stop.wait(self.cfg.reopen_every_s)
