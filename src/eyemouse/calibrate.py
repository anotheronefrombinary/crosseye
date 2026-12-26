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

from eyemouse.config import WINK_HOLD_S, ChannelConfig, Config
from eyemouse.core.controller import Controller
from eyemouse.core.gestures import Trust, signal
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
    end_beep: bool = False  # only where the user must wait for it; elsewhere it invites holding the gesture
    tick_s: float = 0.0  # held winks: a tick this long after the cue says "open your eye now"


PHASES = (
    Phase("natural", "Behave normally: look around the screen, read this aloud, smile,\n"
          "look up at the ceiling, look down at the keyboard, yawn.", 1, 45.0, 0.0),
    # Live, the eyes scored unevenly for seconds at ordinary head poses (0.13 with the head a
    # little turned or tilted back), which the step above did not bring out.
    Phase("poses", "Keep looking at the screen. Slowly point your nose at each corner\n"
          "of the screen, one after the other. Then lean back a little.", 1, 25.0, 0.0),
    Phase("blink", "Blink once, normally", 8, 1.2, 1.3),
    Phase("closed", "Close BOTH eyes. Open them at the second beep.", 3, 3.0, 2.0, True),
    Phase("wink_left", "Close your LEFT eye and keep it closed.\nOpen it when you hear the tick.",
          10, 2.2, 2.0, tick_s=0.9),
    Phase("wink_right", "Close your RIGHT eye and keep it closed.\nOpen it when you hear the tick.",
          10, 2.2, 2.0, tick_s=0.9),
    Phase("mouth", "Open your mouth and close it at once", 8, 1.0, 2.0),
    Phase("brow", "Raise your eyebrows and relax at once", 8, 1.0, 2.0),
)  # fmt: skip
GESTURES = ("wink_left", "wink_right", "mouth", "brow")
MIN_DETECTION = 0.9
CHUNK_S = 3.0  # the long phases are cut into pieces this long for counting
CHUNKED = ("natural", "poses")
GRAB_AFTER_S = (1.0, 2.5)  # shortest and longest time allowed between the tick and a grab


def rest_pose(rec: dict[str, Arr]) -> tuple[float, float]:
    """The head pose the user sits in: the median over the blink trials, where nothing else is asked."""
    m = (rec["phase"] == "blink") & rec["face"]
    if not m.any():
        m = rec["face"].astype(bool)
    if not m.any():
        return 0.0, 0.0
    return round(float(np.median(rec["yaw"][m])), 1), round(float(np.median(rec["pitch"][m])), 1)


def pitch_per_brow(rec: dict[str, Arr]) -> float:
    """How much the tracked pitch changes per unit of eyebrow score, within the eyebrow trials
    (each trial's own median removed, so a change of posture between trials does not count).
    0 when it cannot be measured or is outside what has been seen (-8 to 0)."""
    xs, ys = [], []
    for k in np.unique(rec["trial"][rec["phase"] == "brow"]):
        i = np.where((rec["phase"] == "brow") & (rec["trial"] == k) & rec["face"])[0]
        if len(i) >= 5:
            xs.append(rec["brow_up"][i] - np.median(rec["brow_up"][i]))
            ys.append(rec["pitch"][i] - np.median(rec["pitch"][i]))
    if not xs:
        return 0.0
    x, y = np.concatenate(xs), np.concatenate(ys)
    if float((x * x).sum()) < 1.0:  # the eyebrows hardly moved
        return 0.0
    slope = float((x * y).sum() / (x * x).sum())
    return round(slope, 2) if -8.0 <= slope <= 0.0 else 0.0


def _samples(rec: dict[str, Arr]) -> list[FaceSample]:
    cols = [rec[k] for k in ("t", "face", "yaw", "pitch", "blink_left", "blink_right", "jaw_open", "brow_up")]
    return [
        FaceSample(float(t), bool(face), float(yaw), float(pitch), 0.0, float(bl), float(br),
                   float(jaw), float(brow))
        for t, face, yaw, pitch, bl, br, jaw, brow in zip(*cols, strict=True)
    ]  # fmt: skip


def signals(rec: dict[str, Arr], cfg: Config) -> tuple[dict[str, Arr], Arr]:
    """Every gesture's signal for the whole recording, and the frames on which the running app
    would believe it (the same Trust the controller uses)."""
    samples, trust = _samples(rec), Trust(cfg.click)
    trusted = np.array([trust.update(s.t, s) for s in samples], dtype=bool)
    return {g: np.array([signal(g, s) for s in samples]) for g in GESTURES}, trusted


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


def _level(t: Arr, x: Arr, idx: Arr, trusted: Arr, hold_s: float) -> float:
    """The highest sustained level within `idx`, counting only unbroken runs of trusted frames."""
    keep = idx[trusted[idx]]
    if len(keep) == 0:
        return 0.0
    runs = np.split(keep, np.where(np.diff(keep) != 1)[0] + 1)
    return max(sustained(t[r], x[r], hold_s) for r in runs)


def _segments(rec: dict[str, Arr]) -> list[tuple[str, Arr]]:
    """(phase, frame indices) for every trial; the natural phase is cut into chunks."""
    out: list[tuple[str, Arr]] = []
    t, phase, trial, face = rec["t"], rec["phase"], rec["trial"], rec["face"]
    for name in dict.fromkeys(phase.tolist()):
        for k in np.unique(trial[phase == name]):
            idx = np.where((phase == name) & (trial == k) & face)[0]
            if len(idx) < 3:
                continue
            if name in CHUNKED:
                bins = ((t[idx] - t[idx[0]]) // CHUNK_S).astype(int)
                out += [(name, idx[bins == b]) for b in np.unique(bins) if (bins == b).sum() >= 3]
            else:
                out.append((name, idx))
    return out


def release_delays(rec: dict[str, Arr], x: Arr, phase: str, off: float) -> list[float]:
    """For every trial of `phase` in which the signal was up when the tick came: seconds from
    the tick until it fell below `off`. Empty for recordings made before there was a tick."""
    if "after_tick" not in rec:
        return []
    out: list[float] = []
    t, after = rec["t"], rec["after_tick"].astype(bool)
    for k in np.unique(rec["trial"][rec["phase"] == phase]):
        idx = np.where((rec["phase"] == phase) & (rec["trial"] == k))[0]
        later = idx[after[idx]]
        if len(later) == 0 or len(later) == len(idx) or x[later[0] - 1] < off:
            continue
        below = later[x[later] < off]
        out.append(float(t[below[0] if len(below) else later[-1]] - t[later[0]]))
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


def _replay(rec: dict[str, Arr], gesture: str, ch: ChannelConfig, cfg: Config) -> tuple[Arr, Arr]:
    """Run the whole recording through the real controller with `gesture` as the left click.
    Returns the frame index of every action it would have taken, and whether each was a click
    (as opposed to the grab or drop of a drag, which is what a held gesture produces)."""
    channels = {**cfg.click.channels, gesture: ch}
    click = dataclasses.replace(cfg.click, left=gesture, right="none", channels=channels)
    cfg = dataclasses.replace(cfg, click=click)
    at: list[int] = []
    is_click: list[bool] = []
    frame = {"i": 0}

    def on_event(kind: str, _t: float, _pos: tuple[int, int]) -> None:
        if kind == "ready":
            return  # only says that letting go would click now
        at.append(frame["i"])
        is_click.append("click" in kind)

    c = Controller(cfg, make_aim(cfg.aim), _NoMouse(), on_event=on_event)
    c.request_toggle()
    for i, sample in enumerate(_samples(rec)):
        frame["i"] = i
        c.step(sample.t, sample, True)
        if c.state is State.PAUSED:  # the both-eyes-closed trials pause it; carry on
            c.request_toggle()
    return np.array(at, dtype=int), np.array(is_click, dtype=bool)


def analyse(rec: dict[str, Arr], cfg: Config | None = None) -> dict[str, Any]:
    """Thresholds and a recommendation from one recording. Every number is counted, none assumed."""
    cfg = cfg or Config()
    yaw0, pitch0 = rest_pose(rec)
    cfg = dataclasses.replace(
        cfg, click=dataclasses.replace(cfg.click, rest_yaw_deg=yaw0, rest_pitch_deg=pitch0)
    )
    t, segs = rec["t"], _segments(rec)
    sig, trusted = signals(rec, cfg)
    result: dict[str, Any] = {
        "frames": int(len(t)),
        "face_found": round(float(rec["face"].mean()), 3),
        "rest_pose_deg": {"yaw": yaw0, "pitch": pitch0},
        "gestures_ignored_beyond_deg": {"yaw": cfg.click.pose_yaw_deg, "pitch": cfg.click.pose_pitch_deg},
        "frames_where_gestures_count": round(float(trusted.mean()), 3),
        "pitch_change_per_unit_of_eyebrow_score_deg": pitch_per_brow(rec),
    }
    gestures: dict[str, Any] = {}
    plans: dict[str, Any] = {}
    delays: list[float] = []
    for g in GESTURES:
        base = cfg.click.channels[g]
        pos = [idx for name, idx in segs if name == g]
        neg = [(name, idx) for name, idx in segs if name != g]
        if len(pos) < 3 or not neg:
            gestures[g] = {"usable": False, "why": "not recorded"}
            continue
        neg_levels = [(_level(t, sig[g], i, trusted, base.hold_s), name) for name, i in neg]
        worst, worst_phase = max(neg_levels)
        levels = sorted(_level(t, sig[g], i, trusted, base.hold_s) for i in pos)
        # Lowest safe threshold: clearly above everything that is not this gesture. If the
        # gesture itself is much stronger than that, sit halfway, so neither side is close.
        on = max(worst * 1.3, worst + 0.02, 0.05)
        if levels[0] > on:  # even the user's weakest gesture is above it
            on = (on + levels[0]) / 2
        on = round(on, 4)
        ch = ChannelConfig(on=on, off=round(on / 2, 4), hold_s=base.hold_s, lookback_s=base.lookback_s)
        slow = release_delays(rec, sig[g], g, ch.off)
        delays += slow
        plans[g] = (pos, neg, worst, worst_phase, levels, ch, slow)
    # A held gesture clicks when it is let go, and grabs if it is kept. The limit between the
    # two comes from how long this user takes to open the eye after the tick, doubled.
    grab_s = cfg.click.long_press_s
    if delays:
        grab_s = round(WINK_HOLD_S + min(max(2 * max(delays), GRAB_AFTER_S[0]), GRAB_AFTER_S[1]), 2)
    cfg = dataclasses.replace(cfg, click=dataclasses.replace(cfg.click, long_press_s=grab_s))
    result["hold_this_long_to_grab_s"] = grab_s
    for g, (pos, neg, worst, worst_phase, levels, ch, slow) in plans.items():
        fired, is_click = _replay(rec, g, ch, cfg)  # the full click logic, not the bare threshold
        clicks, drags = fired[is_click], fired[~is_click]
        detected = sum(bool(np.isin(clicks, i).any()) for i in pos)
        held = sum(bool(np.isin(drags, i).any()) and not np.isin(clicks, i).any() for i in pos)
        false = sum(int(np.isin(fired, i).sum()) for _, i in neg)
        head = [float(max(np.ptp(rec["yaw"][i]), np.ptp(rec["pitch"][i]))) for i in pos]
        rate = detected / len(pos)
        usable = rate >= MIN_DETECTION and false == 0
        why = ""
        if not usable and levels[0] <= ch.on:
            # Not a measurement of the detector: there is no level that keeps the two apart.
            why = (
                f"cannot be told apart: you reached {worst:.2f} without meaning to (during "
                f"'{worst_phase}'), and your weakest deliberate one was {levels[0]:.2f}"
            )
        elif not usable and held > len(pos) - detected - held:
            why = (
                f"{held} of {len(pos)} were held longer than {cfg.click.long_press_s} s, which is a drag, "
                f"not a click; only {detected} were short enough to click"
            )
        elif not usable:
            why = f"clicked on {detected} of {len(pos)}, fired {false} times during other behaviour"
        gestures[g] = {
            "trials": len(pos),
            "detected": detected,
            "held_so_long_it_became_a_drag": held,
            "detection_rate": round(rate, 3),
            "false_activations_in_everything_else": false,
            "everything_else_segments": len(neg),
            "threshold_on": ch.on,
            "threshold_off": ch.off,
            "strongest_other_behaviour": {"level": round(worst, 4), "during": worst_phase},
            "weakest_and_median_gesture_level": [round(levels[0], 4), round(levels[len(levels) // 2], 4)],
            "head_movement_during_gesture_deg_median": round(float(np.median(head)), 2),
            **(
                {
                    "seconds_to_open_the_eye_after_the_tick_median_and_slowest": [
                        round(float(np.median(slow)), 2),
                        round(max(slow), 2),
                    ]
                }
                if slow
                else {}
            ),
            "usable": usable,
            **({"why_not": why} if why else {}),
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
        # Nothing reliable: clicks stay off rather than fall back to dwell, which clicks whenever
        # the cursor rests (measured: 6 wrong clicks in 27 targets). Dwell is the user's choice.
        left = left_options[0] if left_options else "none"
    right_options = sorted((g for g in ("wink_right", "brow", "mouth") if ok(g) and g != left), key=rank)
    # Only what was found reliable: a wink that is not costs wrong clicks and holds the cursor.
    both_winks = left == "wink_left" and ok("wink_right")
    right = "wink_right" if both_winks else right_options[0] if right_options else "none"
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
        "rest_yaw_deg": result["rest_pose_deg"]["yaw"],
        "rest_pitch_deg": result["rest_pose_deg"]["pitch"],
        "pitch_per_brow_deg": result["pitch_change_per_unit_of_eyebrow_score_deg"],
        "long_press_s": result["hold_this_long_to_grab_s"],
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
    rows: list[tuple[float, bool, float, float, float, float, float, float, str, int, bool]] = []

    def run(
        seconds: float, title: str, text: str, cue: bool, phase: str, trial: int, after: bool = False
    ) -> bool:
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
                        after,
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
            if ph.tick_s:
                if not run(ph.tick_s, title, ph.text + count, True, ph.name, k):
                    return None
                beep(1000, 60)  # the same tick the running app gives when a held wink is ready
            # The tick is also shown: a user who does not hear it would hold every wink too long.
            text = "OPEN your eye now" if ph.tick_s else ph.text + count
            if not run(ph.cue_s - ph.tick_s, title, text, True, ph.name, k, bool(ph.tick_s)):
                return None
            if ph.relax_s:
                if ph.end_beep:
                    beep(440, 80)
                if not run(ph.relax_s, title, "relax", False, ph.name, k, bool(ph.tick_s)):
                    return None
    cols: list[Any] = list(zip(*rows, strict=True)) if rows else [[] for _ in range(11)]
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
        "after_tick",
    )
    return {name: np.array(col) for name, col in zip(names, cols, strict=True)}


NAMES = {
    "wink_left": "close your left eye until the tick, then open it",
    "wink_right": "close your right eye until the tick, then open it",
    "mouth": "open your mouth",
    "brow": "raise your eyebrows",
    "dwell": "hold the cursor still for a second",
}


def how_to_click(result: dict[str, Any]) -> str:
    """The outcome in plain words."""
    left, right = result["chosen"]["left"], result["chosen"]["right"]
    lines = []
    for g, v in result["gestures"].items():
        if v.get("usable"):
            lines.append(f"  {NAMES[g]}: reliable ({v['detected']} of {v['trials']} clicked, no false ones)")
        else:
            lines.append(f"  {NAMES[g]}: not reliable. {v.get('why_not') or v.get('why', '')}")
    if left == "none":
        lines.append("No gesture was reliable enough, so gesture clicks are OFF.")
        lines.append("Ctrl+Alt+K clicks at the cursor. To click by holding still: add  --left-click dwell")
    else:
        grab = result.get("hold_this_long_to_grab_s", 1.5)
        lines.append(f"Left click: {NAMES[left]}.")
        lines.append("  Twice in a row on the same spot = double click.")
        lines.append(f"  Keep it going {grab} s, until the low tone = grab. Once more = drop.")
        lines.append(f"Right click: {NAMES[right]}." if right != "none" else "Right click: none.")
        lines.append("Gestures are ignored while your head is turned far away from the screen.")
        lines.append("Stuck in a drag? Make the left-click gesture once more, or press Ctrl+Alt+P.")
    return "\n".join(lines)


def _finish(rec: dict[str, Arr], cfg: Config, save_recording: bool, dry_run: bool) -> int:
    from eyemouse.profile import save_profile

    result = analyse(rec, cfg)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    Path("reports").mkdir(exist_ok=True)
    if save_recording:
        np.savez_compressed(Path("reports") / f"calibration-{stamp}.npz", **rec)  # numbers only
    (Path("reports") / f"calibration-{stamp}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    if dry_run:
        print("Dry run: your settings were not changed.")
    else:
        print(f"Saved your settings: {save_profile(to_profile(result))}")
    print(how_to_click(result))
    return 0


def cmd_calibrate(args: Any, cfg: Config) -> int:
    import cv2

    from eyemouse.capture import Camera

    if args.from_file:
        # Work out the settings again from an earlier recording (numbers only), without the camera.
        with np.load(args.from_file, allow_pickle=False) as data:
            return _finish({k: data[k] for k in data.files}, cfg, False, args.dry_run)

    from eyemouse.platform.windows import WindowsAdapter, beep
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
    return _finish(rec, cfg, True, args.dry_run)
