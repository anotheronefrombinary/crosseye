"""MediaPipe Face Landmarker wrapper: one camera frame in, one FaceSample out.

Frames are passed to the model unmirrored, so "left" in the blendshapes is the
user's own left (checked live with the user in M0).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import numpy.typing as npt

from eyemouse.core.types import FaceSample

BS_BLINK_LEFT, BS_BLINK_RIGHT = 9, 10  # eyeBlinkLeft, eyeBlinkRight
BS_BROW_UP, BS_JAW_OPEN = 3, 25  # browInnerUp, jawOpen


def model_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    if getattr(sys, "frozen", False):
        return base / "eyemouse" / "assets" / "face_landmarker.task"
    return base / "assets" / "face_landmarker.task"


def head_angles(mat: Any) -> tuple[float, float, float]:
    """Yaw, pitch, roll in degrees from the 4x4 face transformation matrix."""
    yaw = math.degrees(math.atan2(-mat[2][0], math.hypot(mat[0][0], mat[1][0])))
    pitch = math.degrees(math.atan2(mat[2][1], mat[2][2]))
    roll = math.degrees(math.atan2(mat[1][0], mat[0][0]))
    return yaw, pitch, roll


class FaceTracker:
    def __init__(self) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        path = model_path()
        if not path.exists():
            raise FileNotFoundError(f"Model file missing: {path}")
        self._mp = mp
        # The model is read into memory here, so a path with non-ASCII characters is not a problem.
        opts = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=path.read_bytes()),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        self._lm = vision.FaceLandmarker.create_from_options(opts)
        self._last_ms = -1

    def process(self, rgb: npt.NDArray[Any], t: float) -> FaceSample:
        """`rgb` is an HxWx3 uint8 image; `t` is when the frame arrived, in seconds."""
        ts_ms = max(int(t * 1000), self._last_ms + 1)
        self._last_ms = ts_ms
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        res = self._lm.detect_for_video(image, ts_ms)
        if not (res.face_landmarks and res.face_blendshapes and res.facial_transformation_matrixes):
            return FaceSample(t, False)
        yaw, pitch, roll = head_angles(res.facial_transformation_matrixes[0])
        bs = res.face_blendshapes[0]
        return FaceSample(
            t, True, yaw, pitch, roll,
            bs[BS_BLINK_LEFT].score, bs[BS_BLINK_RIGHT].score, bs[BS_JAW_OPEN].score, bs[BS_BROW_UP].score,
        )  # fmt: skip

    def close(self) -> None:
        self._lm.close()
