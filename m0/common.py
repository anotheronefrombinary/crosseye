"""Shared helpers for the throwaway M0 feasibility scripts.

Nothing here controls the mouse. Nothing here writes images to disk: logs are
numeric only (timestamps, landmarks, blendshape scores, head matrix, targets).
"""

from __future__ import annotations

import ctypes
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models" / "face_landmarker.task"
OUT = ROOT / "m0" / "out"

# Landmark indices (MediaPipe face mesh, 478 points with iris).
# Checked on a sample photo: 33/133/468 are on the image-left side of an
# unmirrored frame, which is the SUBJECT'S RIGHT eye; 263/362/473 are the
# subject's left eye.
R_OUTER, R_INNER, R_IRIS = 33, 133, 468
L_OUTER, L_INNER, L_IRIS = 263, 362, 473
R_EAR = (33, 160, 158, 133, 153, 144)
L_EAR = (263, 387, 385, 362, 380, 373)
BS_BLINK_L, BS_BLINK_R = 9, 10  # eyeBlinkLeft, eyeBlinkRight (subject's side)
BS_BROW_UP, BS_JAW_OPEN = 3, 25  # browInnerUp, jawOpen


def set_dpi_aware() -> None:
    """Per-monitor DPI awareness. Must run before any window is created."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)


def primary_screen_px() -> tuple[int, int]:
    """Physical pixel size of the primary display (call set_dpi_aware first)."""
    u = ctypes.windll.user32
    return int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))


def beep(freq: int = 880, ms: int = 120) -> None:
    try:
        import winsound

        winsound.Beep(freq, ms)
    except Exception:
        pass


# Capture modes tried in order of preference. The first one that really delivers
# 24 fps or more is used. Found on the first M0 run: asking this camera for 720p
# gave 10 fps in any light, while its default mode gave about 29 fps.
CAMERA_MODES = [
    ("720p MJPG (DirectShow)", cv2.CAP_DSHOW, 1280, 720, "MJPG"),
    ("720p (Media Foundation)", cv2.CAP_MSMF, 1280, 720, None),
    ("480p MJPG (DirectShow)", cv2.CAP_DSHOW, 640, 480, "MJPG"),
    ("camera default (DirectShow)", cv2.CAP_DSHOW, None, None, None),
]
MIN_FPS = 24.0


def _open_mode(index: int, mode: tuple) -> tuple[cv2.VideoCapture | None, dict]:
    name, backend, w, h, fourcc = mode
    cap = cv2.VideoCapture(index, backend)
    res = {"mode": name, "opened": cap.isOpened(), "fps": 0.0, "width": 0, "height": 0}
    if not cap.isOpened():
        return None, res
    if w:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
    if fourcc:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
    cap.set(cv2.CAP_PROP_FPS, 30)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    for _ in range(8):  # warm-up
        if not cap.read()[0]:
            cap.release()
            return None, res
    start, n = time.perf_counter(), 0
    while time.perf_counter() - start < 1.5:
        if cap.read()[0]:
            n += 1
    res.update(fps=round(n / (time.perf_counter() - start), 1),
               width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    return cap, res


def open_camera(index: int) -> tuple[cv2.VideoCapture, dict]:
    """Open the camera in the best mode that really delivers MIN_FPS."""
    probe = []
    for mode in CAMERA_MODES:
        cap, res = _open_mode(index, mode)
        probe.append(res)
        print(f"  camera mode {res['mode']}: {res['width']}x{res['height']} at {res['fps']} fps")
        if cap is not None and res["fps"] >= MIN_FPS:
            return cap, {"chosen": res, "probe": probe}
        if cap is not None:
            cap.release()
    if not any(r["opened"] for r in probe):
        raise SystemExit(
            f"Camera {index} could not be opened. Close other apps that use the camera "
            "(Teams, Zoom, browser tabs, the Camera app) or try --camera 1."
        )
    best = max(range(len(probe)), key=lambda i: probe[i]["fps"])
    cap, res = _open_mode(index, CAMERA_MODES[best])
    if cap is None:
        raise SystemExit(f"Camera {index} opened but delivered no frame. Is it in use by another app?")
    print(f"  WARNING: no mode reached {MIN_FPS:.0f} fps; using {res['mode']}")
    return cap, {"chosen": res, "probe": probe}


@dataclass
class Sample:
    t: float  # seconds, time.perf_counter(), taken when the frame was received
    face: bool
    lm: np.ndarray  # (478, 3) float32, normalised image coordinates; zeros if no face
    bs: np.ndarray  # (52,) float32 blendshape scores
    mat: np.ndarray  # (4, 4) float32 face transformation matrix (cm)
    read_ms: float  # time blocked waiting for the camera frame
    proc_ms: float  # MediaPipe time for this frame
    brightness: float  # mean pixel value 0..255
    frame: np.ndarray | None = None  # BGR frame, in memory only, for preview


class Tracker:
    """Camera + Face Landmarker. Frames go to the model UNMIRRORED."""

    def __init__(self, camera: int, keep_frame: bool = False) -> None:
        self.cap, self.mode = open_camera(camera)
        self.keep_frame = keep_frame
        opts = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODEL)),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        self.lm = vision.FaceLandmarker.create_from_options(opts)
        self.t0 = time.perf_counter()
        self._last_ms = -1

    def info(self) -> dict:
        c = self.cap
        return {
            "width": int(c.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(c.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "reported_fps": float(c.get(cv2.CAP_PROP_FPS)),
            "backend": c.getBackendName(),
            "mode": self.mode["chosen"]["mode"],
            "probe": self.mode["probe"],
        }

    def read(self) -> Sample | None:
        a = time.perf_counter()
        ok, bgr = self.cap.read()
        b = time.perf_counter()
        if not ok:
            return None
        t = time.perf_counter()
        ts_ms = max(int((t - self.t0) * 1000), self._last_ms + 1)
        self._last_ms = ts_ms
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        res = self.lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts_ms)
        c = time.perf_counter()
        face = bool(res.face_landmarks) and bool(res.face_blendshapes) and bool(res.facial_transformation_matrixes)
        if face:
            lm = np.array([(p.x, p.y, p.z) for p in res.face_landmarks[0]], dtype=np.float32)
            bs = np.array([c_.score for c_ in res.face_blendshapes[0]], dtype=np.float32)
            mat = np.asarray(res.facial_transformation_matrixes[0], dtype=np.float32)
        else:
            lm = np.zeros((478, 3), np.float32)
            bs = np.zeros(52, np.float32)
            mat = np.zeros((4, 4), np.float32)
        return Sample(
            t=t,
            face=face,
            lm=lm,
            bs=bs,
            mat=mat,
            read_ms=(b - a) * 1000,
            proc_ms=(c - b) * 1000,
            brightness=float(bgr[::8, ::8].mean()),
            frame=bgr if self.keep_frame else None,
        )

    def close(self) -> None:
        self.lm.close()
        self.cap.release()


class FakeTracker:
    """Synthetic samples so the script flow can be smoke-tested without a camera.

    Only for checking that the scripts run. Its numbers mean nothing.
    """

    def __init__(self, fps: float = 30.0) -> None:
        self.dt = 1 / fps
        self.rng = np.random.default_rng(1)
        self.base = self.rng.uniform(0.3, 0.7, (478, 3)).astype(np.float32)
        self.base[[R_OUTER, R_INNER, L_OUTER, L_INNER], :2] = [(0.40, 0.4), (0.46, 0.4), (0.60, 0.4), (0.54, 0.4)]
        self.gaze = (0.5, 0.5)
        self.hint = ""
        self.hint_t = 0.0
        self.pose_shift = 0.0  # 1.0 = head moved 2 cm and 3 degrees

    def info(self) -> dict:
        return {"width": 0, "height": 0, "reported_fps": 1 / self.dt, "backend": "FAKE"}

    def look_at(self, nx: float, ny: float) -> None:
        self.gaze = (nx, ny)

    def act(self, hint: str) -> None:
        self.hint, self.hint_t = hint, time.perf_counter()

    def read(self) -> Sample:
        time.sleep(self.dt)
        lm = self.base.copy()
        gx, gy = self.gaze
        n = self.rng.normal(0, 0.0004, (2, 2))
        lm[R_IRIS, :2] = (0.43 + 0.02 * (gx - 0.5), 0.4 + 0.01 * (gy - 0.5)) + n[0]
        lm[L_IRIS, :2] = (0.57 + 0.02 * (gx - 0.5), 0.4 + 0.01 * (gy - 0.5)) + n[1]
        bs = np.zeros(52, np.float32)
        age = time.perf_counter() - self.hint_t
        if 0.3 < age < 0.7:
            if self.hint in ("blink", "left"):
                bs[BS_BLINK_L] = 0.8
            if self.hint in ("blink", "right"):
                bs[BS_BLINK_R] = 0.8
            if self.hint == "left":
                bs[BS_BLINK_R] = 0.3
            if self.hint == "right":
                bs[BS_BLINK_L] = 0.3
        if 0.3 < age < 0.9 and self.hint == "mouth":
            bs[BS_JAW_OPEN] = 0.7
        if 0.3 < age < 0.9 and self.hint == "brow":
            bs[BS_BROW_UP] = 0.7
        if self.hint == "hold_left":
            bs[BS_BLINK_L], bs[BS_BLINK_R] = 0.8, 0.2
        j = self.rng.normal(0, 0.05, 4)
        yaw = math.radians(3.0 * self.pose_shift + j[0])
        mat = np.eye(4, dtype=np.float32)
        mat[0, 0], mat[0, 2], mat[2, 0], mat[2, 2] = math.cos(yaw), math.sin(yaw), -math.sin(yaw), math.cos(yaw)
        mat[:3, 3] = (2.0 * self.pose_shift + j[1], j[2], -50 + 2.0 * self.pose_shift + j[3])
        return Sample(time.perf_counter(), True, lm, bs, mat, self.dt * 1000, 5.0, 120.0)

    def close(self) -> None:
        pass


def make_tracker(camera: int, fake: bool) -> "Tracker | FakeTracker":
    return FakeTracker() if fake else Tracker(camera)


class Recorder:
    """Collects numeric samples and saves them as one replayable .npz file."""

    def __init__(self) -> None:
        self.rows: list[tuple[Sample, str, int, float, float]] = []

    def add(self, s: Sample, phase: str, trial: int = -1, tx: float = math.nan, ty: float = math.nan) -> None:
        self.rows.append((s, phase, trial, tx, ty))

    def save(self, path: Path, **meta: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        r = self.rows
        np.savez_compressed(
            path,
            t=np.array([x[0].t for x in r]),
            face=np.array([x[0].face for x in r]),
            lm=np.stack([x[0].lm for x in r]) if r else np.zeros((0, 478, 3), np.float32),
            bs=np.stack([x[0].bs for x in r]) if r else np.zeros((0, 52), np.float32),
            mat=np.stack([x[0].mat for x in r]) if r else np.zeros((0, 4, 4), np.float32),
            read_ms=np.array([x[0].read_ms for x in r]),
            proc_ms=np.array([x[0].proc_ms for x in r]),
            brightness=np.array([x[0].brightness for x in r]),
            phase=np.array([x[1] for x in r]),
            trial=np.array([x[2] for x in r]),
            target=np.array([(x[3], x[4]) for x in r]),
            meta=np.array(repr(meta)),
        )


def eye_uv(lm: np.ndarray, outer: int, inner: int, iris: int) -> tuple[float, float]:
    """Iris centre in eye-corner coordinates: u along the corner axis (0..1), v across it."""
    o, i, c = lm[outer, :2], lm[inner, :2], lm[iris, :2]
    axis = i - o
    n = float(np.dot(axis, axis)) or 1e-9
    d = c - o
    u = float(np.dot(d, axis)) / n
    v = float(axis[0] * d[1] - axis[1] * d[0]) / n
    return u, v


def ear(lm: np.ndarray, idx: tuple[int, ...]) -> float:
    """Eye aspect ratio: eyelid opening divided by eye width."""
    p = lm[list(idx), :2]
    w = float(np.linalg.norm(p[0] - p[3])) or 1e-9
    return float(np.linalg.norm(p[1] - p[5]) + np.linalg.norm(p[2] - p[4])) / (2 * w)


def head_pose(mat: np.ndarray) -> tuple[float, float, float, float, float, float]:
    """Yaw, pitch, roll in degrees and translation in cm from the face matrix."""
    r = mat[:3, :3]
    yaw = math.degrees(math.atan2(-r[2, 0], math.hypot(r[0, 0], r[1, 0])))
    pitch = math.degrees(math.atan2(r[2, 1], r[2, 2]))
    roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    return yaw, pitch, roll, float(mat[0, 3]), float(mat[1, 3]), float(mat[2, 3])


def gaze_features(lm: np.ndarray, mat: np.ndarray) -> np.ndarray:
    """10 features: iris position in both eyes, head rotation and translation."""
    ru, rv = eye_uv(lm, R_OUTER, R_INNER, R_IRIS)
    lu, lv = eye_uv(lm, L_OUTER, L_INNER, L_IRIS)
    return np.array([ru, rv, lu, lv, *head_pose(mat)], dtype=np.float64)


def pct(values: np.ndarray | list[float], q: float) -> float:
    return float(np.percentile(np.asarray(values, dtype=float), q)) if len(values) else math.nan


def text_screen(win: str, w: int, h: int, lines: list[str], scale: float = 1.2) -> None:
    img = np.zeros((h, w, 3), np.uint8)
    y = h // 2 - len(lines) * 30
    for ln in lines:
        (tw, _), _ = cv2.getTextSize(ln, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        cv2.putText(img, ln, ((w - tw) // 2, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (230, 230, 230), 2, cv2.LINE_AA)
        y += int(60 * scale)
    cv2.imshow(win, img)


def fullscreen_window(name: str, w: int, h: int) -> tuple[int, int, int, int]:
    """Open a fullscreen window on the primary display and return its real rectangle."""
    cv2.namedWindow(name, cv2.WINDOW_NORMAL)
    cv2.moveWindow(name, 0, 0)
    cv2.setWindowProperty(name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    cv2.imshow(name, np.zeros((h, w, 3), np.uint8))
    for _ in range(10):
        cv2.waitKey(30)
    return tuple(int(v) for v in cv2.getWindowImageRect(name))


def esc_pressed(wait_ms: int = 1) -> bool:
    return (cv2.waitKey(wait_ms) & 0xFF) == 27
