"""Click-gesture calibration: record the user's own blinks, winks and other gestures, then
choose thresholds and say which gesture is reliable enough to click with.

Hands-free: every step starts by itself. Only numbers are recorded (head angles and four
face scores per frame); no picture is kept or written.
"""

from __future__ import annotations

import dataclasses
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from eyemouse.config import ChannelConfig, Config
from eyemouse.core.controller import Controller
from eyemouse.core.gestures import EyeBias
from eyemouse.core.head_aim import make_aim
from eyemouse.core.types import Button, FaceSample, State
from eyemouse.platform.base import Rect

Arr = npt.NDArray[Any]


@dataclass(frozen=True)
class Phase:
    name: str
    text: str
    trials: int
    cue_s: float  # the instruction is shown and the gesture is expected
    relax_s: float


PHASES = (
    Phase("natural", "Behave normally: look around the screen, read this aloud, smile,\n"
          "look up at the ceiling, look down at the keyboard, yawn.", 1, 45.0, 0.0),
    Phase("blink", "Blink once, normally", 8, 1.2, 1.3),
    Phase("closed", "Close BOTH eyes. Open them at the second beep.", 3, 3.0, 2.0),
    Phase("wink_left", "Wink your LEFT eye", 10, 1.5, 1.5),
    Phase("wink_right", "Wink your RIGHT eye", 10, 1.5, 1.5),
    Phase("mouth", "Open your mouth, then close it", 8, 1.5, 1.5),
    Phase("brow", "Raise your eyebrows, then relax", 8, 1.5, 1.5),
)  # fmt: skip
GESTURES = ("wink_left", "wink_right", "mouth", "brow")
MIN_DETECTION = 0.9
CHUNK_S = 3.0  # the long "natural" phase is cut into pieces this long for counting


def signals(rec: dict[str, Arr]) -> dict[str, Arr]:
    """Same definitions as core.gestures.signal, for whole recordings, including the resting eye bias."""
    diff = rec["blink_left"] - rec["blink_right"]
    bias, corrected = EyeBias(), np.zeros(len(diff))
    for i, (ti, di, ok) in enumerate(zip(rec["t"], diff, rec["face"], strict=True)):
        corrected[i] = di - (bias.update(float(ti), float(di)) if ok else bias.value)
    return {
        "wink_left": corrected,
        "wink_right": -corrected,
        "mouth": rec["jaw_open"],
        "brow": rec["brow_up"],
    }


def sustained(t: Arr, x: Arr, hold_s: float) -> float:
    """The highest level that x stays at or above for at least hold_s."""
    best, j, n = 0.0, 0, len(t)
    for i in range(n):
        j = max(j, i)
        while j < n and t[j] - t[i] < hold_s:
            j += 1
        if j >= n:
            break
        best = max(best, float(x[i : j + 1].min()))
    return best


def _segments(rec: dict[str, Arr]) -> list[tuple[str, Arr]]:
    """(phase, frame indices) for every trial; the natural phase is cut into chunks."""
    out: list[tuple[str, Arr]] = []
    t, phase, trial, face = rec["t"], rec["phase"], rec["trial"], rec["face"]
    for name in dict.fromkeys(phase.tolist()):
        for k in np.unique(trial[phase == name]):
            idx = np.where((phase == name) & (trial == k) & face)[0]
            if len(idx) < 3:
                continue
            if name == "natural":
                bins = ((t[idx] - t[idx[0]]) // CHUNK_S).astype(int)
                out += [(name, idx[bins == b]) for b in np.unique(bins) if (bins == b).sum() >= 3]
            else:
                out.append((name, idx))
    return out


class _NoMouse:
    """Stands in for the operating system while a recording is replayed. Touches nothing."""

    def __init__(self) -> None:
        self.pos = (960, 540)

    def displays(self) -> list[Rect]:
        return [Rect(0, 0, 1920, 1080)]

    def cursor_pos(self) -> tuple[int, int]:
        return self.pos

    def move_to(self, x: int, y: int) -> bool:
        self.pos = (x, y)
        return True

    def button(self, button: Button, down: bool) -> bool:
        return True

    def modifier_keys_down(self) -> bool:
        return False

    def physical_mouse_activity(self) -> bool:
        return False

    def foreground_is_elevated(self) -> bool:
        return False


def _replay(rec: dict[str, Arr], gesture: str, ch: ChannelConfig, cfg: Config) -> Arr:
    """Run the whole recording through the real controller with `gesture` as the left click.
    Returns the frame index of every action it would have taken."""
    channels = {**cfg.click.channels, gesture: ch}
    click = dataclasses.replace(cfg.click, left=gesture, right="none", channels=channels)
    cfg = dataclasses.replace(cfg, click=click)
    at: list[int] = []
    frame = {"i": 0}

    def on_event(kind: str, _t: float, _pos: tuple[int, int]) -> None:
        at.append(frame["i"])  # click, grab or drop: each is the gesture being acted on

    c = Controller(cfg, make_aim(cfg.aim), _NoMouse(), on_event=on_event)
    c.request_toggle()
    cols = [rec[k] for k in ("t", "face", "yaw", "pitch", "blink_left", "blink_right", "jaw_open", "brow_up")]
    for i, (t, face, yaw, pitch, bl, br, jaw, brow) in enumerate(zip(*cols, strict=True)):
        frame["i"] = i
        sample = FaceSample(float(t), bool(face), float(yaw), float(pitch), 0.0, float(bl), float(br),
                            float(jaw), float(brow))  # fmt: skip
        c.step(float(t), sample, True)
        if c.state is State.PAUSED:  # the both-eyes-closed trials pause it; carry on
            c.request_toggle()
    return np.array(at, dtype=int)


def analyse(rec: dict[str, Arr], cfg: Config | None = None) -> dict[str, Any]:
    """Thresholds and a recommendation from one recording. Every number is counted, none assumed."""
    cfg = cfg or Config()
    t, segs, sig = rec["t"], _segments(rec), signals(rec)
    result: dict[str, Any] = {"frames": int(len(t)), "face_found": round(float(rec["face"].mean()), 3)}
    gestures: dict[str, Any] = {}
    for g in GESTURES:
        base = cfg.click.channels[g]
        pos = [idx for name, idx in segs if name == g]
        neg = [(name, idx) for name, idx in segs if name != g]
        if len(pos) < 3 or not neg:
            gestures[g] = {"usable": False, "why": "not recorded"}
            continue
        neg_levels = [(sustained(t[i], sig[g][i], base.hold_s), name) for name, i in neg]
        worst, worst_phase = max(neg_levels)
        levels = sorted(sustained(t[i], sig[g][i], base.hold_s) for i in pos)
        # Lowest safe threshold: clearly above everything that is not this gesture. If the
        # gesture itself is much stronger than that, sit halfway, so neither side is close.
        on = max(worst * 1.3, worst + 0.02, 0.05)
        if levels[0] > on:  # even the user's weakest gesture is above it
            on = (on + levels[0]) / 2
        on = round(on, 4)
        ch = ChannelConfig(on=on, off=round(on / 2, 4), hold_s=base.hold_s, lookback_s=base.lookback_s)
        fired = _replay(rec, g, ch, cfg)  # the full click logic, not the bare threshold
        detected = sum(bool(np.isin(fired, i).any()) for i in pos)
        false = sum(int(np.isin(fired, i).sum()) for _, i in neg)
        head = [float(max(np.ptp(rec["yaw"][i]), np.ptp(rec["pitch"][i]))) for i in pos]
        rate = detected / len(pos)
        gestures[g] = {
            "trials": len(pos),
            "detected": detected,
            "detection_rate": round(rate, 3),
            "false_activations_in_everything_else": false,
            "everything_else_segments": len(neg),
            "threshold_on": ch.on,
            "threshold_off": ch.off,
            "strongest_other_behaviour": {"level": round(worst, 4), "during": worst_phase},
            "weakest_and_median_gesture_level": [round(levels[0], 4), round(levels[len(levels) // 2], 4)],
            "head_movement_during_gesture_deg_median": round(float(np.median(head)), 2),
            "usable": rate >= MIN_DETECTION and false == 0,
        }
    result["gestures"] = gestures

    def ok(g: str) -> bool:
        return bool(gestures[g].get("usable"))

    def rank(g: str) -> tuple[float, int]:
        return (-gestures[g]["detection_rate"], GESTURES.index(g))

    left_options = sorted((g for g in ("wink_left", "brow", "mouth") if ok(g)), key=rank)
    if "wink_left" in left_options and ok("wink_right"):
        left = "wink_left"  # the design's first choice when both eyes work
    else:
        left = left_options[0] if left_options else "dwell"
    right_options = sorted((g for g in ("wink_right", "brow", "mouth") if ok(g) and g != left), key=rank)
    right = "wink_right" if left == "wink_left" else right_options[0] if right_options else "none"
    result["chosen"] = {"left": left, "right": right}
    result["note"] = (
        "Thresholds were set on this same recording, so these rates are the best case. "
        "The benchmark measures the real rate."
    )
    return result


def to_profile(result: dict[str, Any]) -> dict[str, Any]:
    channels = {
        g: {"on": v["threshold_on"], "off": v["threshold_off"]}
        for g, v in result["gestures"].items()
        if "threshold_on" in v
    }
    return {
        "calibrated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "left": result["chosen"]["left"],
        "right": result["chosen"]["right"],
        "channels": channels,
    }


# ---- recording ---------------------------------------------------------------------------


def record(
    next_sample: Callable[[], FaceSample | None],
    show: Callable[[str, str, bool], bool],
    beep: Callable[[int, int], None],
    speed: float = 1.0,
    clock: Callable[[], float] = time.perf_counter,
) -> dict[str, Arr] | None:
    """Run all phases. `show(title, text, cue)` draws one screen and returns False to abort.
    `speed` above 1 shortens every step (tests)."""
    rows: list[tuple[float, bool, float, float, float, float, float, float, str, int]] = []

    def run(seconds: float, title: str, text: str, cue: bool, phase: str, trial: int) -> bool:
        end = clock() + seconds / speed
        while clock() < end:
            if not show(title, text, cue):
                return False
            s = next_sample()
            if s is not None and phase:
                rows.append(
                    (
                        s.t,
                        s.face,
                        s.yaw,
                        s.pitch,
                        s.blink_left,
                        s.blink_right,
                        s.jaw_open,
                        s.brow_up,
                        phase,
                        trial,
                    )
                )
        return True

    if not run(
        5.0, "Click calibration", "Sit as you normally do. It starts by itself.\nEsc stops it.", False, "", -1
    ):
        return None
    for n, ph in enumerate(PHASES, 1):
        title = f"Step {n} of {len(PHASES)}"
        if not run(4.0, title, "Next: " + ph.text, False, "", -1):
            return None
        for k in range(ph.trials):
            beep(880, 80)
            count = f"   ({k + 1} of {ph.trials})" if ph.trials > 1 else ""
            if not run(ph.cue_s, title, ph.text + count, True, ph.name, k):
                return None
            if ph.relax_s:
                beep(440, 80)
                if not run(ph.relax_s, title, "relax", False, ph.name, k):
                    return None
    cols: list[Any] = list(zip(*rows, strict=True)) if rows else [[] for _ in range(10)]
    names = (
        "t",
        "face",
        "yaw",
        "pitch",
        "blink_left",
        "blink_right",
        "jaw_open",
        "brow_up",
        "phase",
        "trial",
    )
    return {name: np.array(col) for name, col in zip(names, cols, strict=True)}


def cmd_calibrate(args: Any, cfg: Config) -> int:
    import cv2

    from eyemouse.capture import Camera
    from eyemouse.platform.windows import WindowsAdapter, beep
    from eyemouse.profile import save_profile
    from eyemouse.tracking import FaceTracker

    adapter = WindowsAdapter()
    screen = adapter.displays()[0]
    w, h = screen.right - screen.left, screen.bottom - screen.top
    camera, tracker = Camera(cfg.camera), FaceTracker()
    if not camera.start():
        print("No camera could be opened. Close other apps that use the camera and try again.")
        return 1
    win = "Eye Mouse calibration"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.moveWindow(win, screen.left, screen.top)
    cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    state = {"seq": 0, "face": False}

    def next_sample() -> FaceSample | None:
        got = camera.newest(state["seq"], timeout=0.05)
        if got is None:
            return None
        state["seq"], frame, t = got
        s = tracker.process(np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), t)
        state["face"] = s.face
        return s

    def show(title: str, text: str, cue: bool) -> bool:
        img = np.zeros((h, w, 3), np.uint8)
        cv2.putText(img, title, (80, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (150, 150, 150), 2, cv2.LINE_AA)
        colour = (80, 255, 80) if cue else (220, 220, 220)
        for i, line in enumerate(text.split("\n")):
            cv2.putText(
                img, line, (80, h // 2 - 40 + 70 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.6, colour, 3, cv2.LINE_AA
            )
        if not state["face"]:
            warn = "I cannot see your face"
            cv2.putText(img, warn, (80, h - 80), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (60, 60, 255), 2, cv2.LINE_AA)
        cv2.imshow(win, img)
        return (cv2.waitKey(1) & 0xFF) != 27

    try:
        rec = record(next_sample, show, beep)
    finally:
        cv2.destroyAllWindows()
        camera.stop()
        tracker.close()
    if rec is None:
        print("Calibration stopped. Nothing was saved.")
        return 1
    result = analyse(rec, cfg)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    Path("reports").mkdir(exist_ok=True)
    np.savez_compressed(Path("reports") / f"calibration-{stamp}.npz", **rec)  # numbers only
    (Path("reports") / f"calibration-{stamp}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    if args.dry_run:
        print("Dry run: your settings were not changed.")
    else:
        print(f"Saved your settings: {save_profile(to_profile(result))}")
    print(f"Left click: {result['chosen']['left']}.  Right click: {result['chosen']['right']}.")
    return 0
