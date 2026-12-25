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
    click = dataclasses.replace(
        cfg.click,
        channels=channels,
        left=left if left in CLICK_SOURCES else cfg.click.left,
        right=right if right in CLICK_SOURCES else cfg.click.right,
    )
    return dataclasses.replace(cfg, click=click)


def channel_dict(c: ChannelConfig) -> dict[str, float]:
    return {"on": round(c.on, 4), "off": round(c.off, 4)}
