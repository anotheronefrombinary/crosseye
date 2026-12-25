"""Plain data passed between the pure modules."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class FaceSample:
    """One processed camera frame. `t` is seconds on a monotonic clock, taken when the frame arrived."""

    t: float
    face: bool
    yaw: float = 0.0  # degrees
    pitch: float = 0.0  # degrees
    roll: float = 0.0  # degrees
    blink_left: float = 0.0  # 0 open .. 1 closed, the USER'S left eye
    blink_right: float = 0.0
    jaw_open: float = 0.0  # 0 closed .. 1 wide open
    brow_up: float = 0.0  # 0 relaxed .. 1 raised


class State(Enum):
    PAUSED = "paused"
    ACTIVE = "active"
    FACE_LOST = "face lost"
    CAMERA_LOST = "camera lost"
    MOUSE_OVERRIDE = "physical mouse in use"
    ADMIN_WINDOW = "administrator window in front"


class Button(Enum):
    LEFT = "left"
    RIGHT = "right"
