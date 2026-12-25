"""Target-selection benchmark: head aiming; selection by the click gesture, or by dwell if clicks are off.

Protocol (fixed before any result was seen; see docs/decisions.md):
- Round targets, 32 logical px across (physical size = 32 x display scaling), at random
  positions on the primary display, one at a time.
- With a click gesture set: a target is selected by a left click inside it; a left click
  outside it is counted as a wrong click and the trial goes on.
- With clicks off: a target is selected when the cursor stays inside it for DWELL_S.
- A target not selected within TIMEOUT_S is a miss.
- A trial during which control stops (pause, face lost, physical mouse) is void and repeated.
Nothing is estimated: a number that was not measured is written as "not measured".
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import platform
import random
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from eyemouse.config import Config
from eyemouse.core.types import State
from eyemouse.runtime import Runtime

TARGET_LOGICAL_PX = 32
DWELL_S = 0.6
TIMEOUT_S = 15.0
MARGIN_PX = 60
WIN = "Eye Mouse benchmark"


def _machine() -> str:
    """Laptop model from the registry (no process is started)."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as key:
            maker = str(winreg.QueryValueEx(key, "SystemManufacturer")[0])
            model = str(winreg.QueryValueEx(key, "SystemProductName")[0])
        return f"{maker} {model}".strip() or "not measured"
    except (ImportError, OSError):
        return "not measured"


def _pct(v: list[float], q: float) -> float | str:
    return round(float(np.percentile(v, q)), 2) if v else "not measured"


def cmd_benchmark(args: argparse.Namespace, cfg: Config) -> int:
    rt = Runtime(cfg, log=lambda _m: None)
    if args.log:
        rt.session_log = Path("reports")
    worker = threading.Thread(target=rt.run, daemon=True)
    worker.start()
    screen = rt.adapter.displays()[0]
    w, h = screen.right - screen.left, screen.bottom - screen.top
    scale = rt.adapter.primary_scale()
    radius = TARGET_LOGICAL_PX * scale / 2
    seed = args.seed if getattr(args, "seed", None) is not None else int(time.time())
    by_click = cfg.click.left != "none"
    seen_events = 0
    wrong_clicks = 0
    trial_wrong = 0
    rng = random.Random(seed)

    cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
    cv2.moveWindow(WIN, screen.left, screen.top)
    cv2.setWindowProperty(WIN, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    def new_target() -> tuple[float, float]:
        return rng.uniform(MARGIN_PX, w - MARGIN_PX), rng.uniform(MARGIN_PX, h - MARGIN_PX)

    trials: list[dict[str, object]] = []
    voided = 0
    target = new_target()
    t_start: float | None = None
    t_enter: float | None = None
    first_entry: float | None = None
    entries = 0
    aborted = False
    while len(trials) < args.targets:
        now = time.perf_counter()
        active = rt.controller.state is State.ACTIVE
        cx, cy = rt.adapter.cursor_pos()
        cx, cy = cx - screen.left, cy - screen.top
        inside = math.hypot(cx - target[0], cy - target[1]) <= radius

        img = np.zeros((h, w, 3), np.uint8)
        if not active:
            seen_events = len(rt.events)
            if t_start is not None:  # control stopped mid-trial: void it and draw a new target
                voided += 1
                target, t_start, t_enter, first_entry, entries = new_target(), None, None, None, 0
            msg = (
                f"{rt.controller.state.value.upper()}  -  press Ctrl+Alt+P (or close both eyes 2 s) to start"
            )
            cv2.putText(
                img, msg, (60, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (200, 200, 200), 2, cv2.LINE_AA
            )
        else:
            if t_start is None:
                t_start = now
            if inside and t_enter is None:
                t_enter = now
                entries += 1
                if first_entry is None:
                    first_entry = now - t_start
            elif not inside:
                t_enter = None
            done = not by_click and t_enter is not None and now - t_enter >= DWELL_S
            new_events, seen_events = rt.events[seen_events:], len(rt.events)
            for ev in new_events:
                if "click" not in str(ev["event"]) or "right" in str(ev["event"]):
                    continue
                ex, ey = int(ev["x"]) - screen.left, int(ev["y"]) - screen.top  # type: ignore[call-overload]
                if by_click and math.hypot(ex - target[0], ey - target[1]) <= radius:
                    done = True
                elif by_click:
                    wrong_clicks += 1
                    trial_wrong += 1
            timeout = now - t_start >= TIMEOUT_S
            if done or timeout:
                trials.append({
                    "target_px": [round(target[0]), round(target[1])],
                    "hit": bool(done),
                    "time_to_first_entry_s": round(first_entry, 3) if first_entry is not None else None,
                    "time_to_select_s": round(now - t_start, 3) if done else None,
                    "entries": entries,
                    "wrong_clicks": trial_wrong,
                })  # fmt: skip
                target, t_start, t_enter, first_entry, entries = new_target(), None, None, None, 0
                trial_wrong = 0
            colour = (0, 255, 0) if inside else (0, 200, 255)
            cv2.circle(img, (round(target[0]), round(target[1])), round(radius), colour, -1, cv2.LINE_AA)
            cv2.putText(img, f"{len(trials)} / {args.targets}", (30, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                        (120, 120, 120), 2, cv2.LINE_AA)  # fmt: skip
        cv2.imshow(WIN, img)
        if (cv2.waitKey(8) & 0xFF) == 27:
            aborted = True
            break
    rt.stop()
    worker.join(5)
    if args.log:
        rt.write_session()
    cv2.destroyAllWindows()

    hits = [t for t in trials if t["hit"]]
    report = {
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "head and click" if by_click else "head only",
        "aim": cfg.aim.mode,
        "aim_settings": dataclasses.asdict(getattr(cfg.aim, cfg.aim.mode, cfg.aim.relative)),
        "keep_aligned": cfg.aim.keep_aligned,
        "cursor_held_while_an_eye_closes": cfg.aim.eye_hold_on > 0,
        "eyebrow_pitch_correction_deg_per_unit": cfg.aim.pitch_per_brow_deg,
        "selection": f"left click by: {cfg.click.left}" if by_click else f"dwell {DWELL_S} s (clicks off)",
        "wrong_clicks_n": wrong_clicks if by_click else "not measured (clicks are off)",
        "complete": not aborted and len(trials) == args.targets,
        "trials_n": len(trials),
        "voided_trials": voided,
        "hits_n": len(hits),
        "hit_rate": round(len(hits) / len(trials), 3) if trials else "not measured",
        "time_to_first_entry_s_median": _pct([float(t["time_to_first_entry_s"]) for t in trials  # type: ignore[arg-type]
                                              if t["time_to_first_entry_s"] is not None], 50),
        "time_to_select_s_median": _pct([float(t["time_to_select_s"]) for t in hits], 50),  # type: ignore[arg-type]
        "time_to_select_s_p90": _pct([float(t["time_to_select_s"]) for t in hits], 90),  # type: ignore[arg-type]
        "entries_per_target_mean": round(float(np.mean([int(t["entries"]) for t in trials])), 2)  # type: ignore[call-overload]
        if trials else "not measured",
        "target": {
            "logical_px": TARGET_LOGICAL_PX,
            "physical_px": round(2 * radius, 1),
            "display_scaling": scale,
            "size_cm": "not measured (screen size not confirmed by ruler)",
        },
        "timeout_s": TIMEOUT_S,
        "seed": seed,
        "machine": _machine(),
        "os": platform.platform(),
        "screen_px": [w, h],
        "user_note": args.note or "not recorded (lighting, glasses, distance)",
        "pipeline": rt.stats(),
        "trials": trials,
    }  # fmt: skip
    out = (
        Path("reports") / f"benchmark-{'click' if by_click else 'head'}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    )
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "trials"}, indent=2))
    print(f"\nSaved: {out}")
    return 0
