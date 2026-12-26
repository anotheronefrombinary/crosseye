"""The user's own click settings, measured by `eyemouse calibrate`. Numbers only, kept on this device."""

from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
from typing import Any

from eyemouse.config import CLICK_SOURCES, ChannelConfig, Config


def profile_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "EyeMouse" / "profile.json"


def load_profile(path: Path | None = None) -> dict[str, Any] | None:
    p = path or profile_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_profile(profile: dict[str, Any], path: Path | None = None) -> Path:
    p = path or profile_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return p


def apply_profile(cfg: Config, profile: dict[str, Any] | None) -> Config:
    """Thresholds and gesture choices from the profile; anything missing or malformed keeps its default."""
    if not profile:
        return cfg
    channels = dict(cfg.click.channels)
    for name, raw in (profile.get("channels") or {}).items():
        if name in channels and isinstance(raw, dict):
            try:
                on, off = float(raw["on"]), float(raw["off"])
            except (KeyError, TypeError, ValueError):
                continue
            if 0 < off < on:
                channels[name] = dataclasses.replace(channels[name], on=on, off=off)
    left, right = profile.get("left"), profile.get("right")

    def angle(key: str, default: float) -> float:
        value = profile.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= 45:
            return float(value)
        return default

    grab = profile.get("long_press_s")
    if not (isinstance(grab, (int, float)) and not isinstance(grab, bool) and 1.0 <= grab <= 5.0):
        grab = cfg.click.long_press_s
    click = dataclasses.replace(
        cfg.click,
        channels=channels,
        long_press_s=float(grab),
        rest_yaw_deg=angle("rest_yaw_deg", cfg.click.rest_yaw_deg),
        rest_pitch_deg=angle("rest_pitch_deg", cfg.click.rest_pitch_deg),
        left=left if left in CLICK_SOURCES else cfg.click.left,
        right=right if right in CLICK_SOURCES else cfg.click.right,
    )
    aim = cfg.aim
    brow = profile.get("pitch_per_brow_deg")
    if isinstance(brow, (int, float)) and not isinstance(brow, bool) and -8.0 <= brow <= 0.0:
        aim = dataclasses.replace(aim, pitch_per_brow_deg=float(brow))
    return dataclasses.replace(cfg, click=click, aim=aim)


def channel_dict(c: ChannelConfig) -> dict[str, float]:
    return {"on": round(c.on, 4), "off": round(c.off, 4)}
