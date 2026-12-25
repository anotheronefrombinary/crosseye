"""M0 step 4: do left winks, right winks and normal blinks separate?

    uv run python m0/wink.py
    uv run python m0/wink.py --analyse m0/out/wink.npz     # re-run the analysis only

Order: a left/right label check, 20 normal blinks, 20 left winks, 20 right
winks, then 60 seconds of normal looking. Each prompt comes with a beep.
LEFT always means YOUR left eye. Esc stops at any time.
"""

from __future__ import annotations

import argparse
import ast
import json
import time
from pathlib import Path

import cv2
import numpy as np

from common import (
    BS_BLINK_L,
    BS_BLINK_R,
    BS_BROW_UP,
    BS_JAW_OPEN,
    L_EAR,
    OUT,
    R_EAR,
    Recorder,
    beep,
    ear,
    esc_pressed,
    fullscreen_window,
    make_tracker,
    primary_screen_px,
    set_dpi_aware,
    text_screen,
)

WIN = "wink test"
TRIAL_S = 2.5
HOLD_S = 0.15  # a difference must last this long to count
REST_S = 60


class Abort(Exception):
    pass


def phase_loop(tr, rec, w, h, lines, seconds, phase, trial=-1):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        text_screen(WIN, w, h, lines)
        s = tr.read()
        if esc_pressed():
            raise Abort
        if s is not None and phase:
            rec.add(s, phase, trial)


def capture(args) -> Path:
    set_dpi_aware()
    w, h = primary_screen_px()
    tr = make_tracker(args.camera, args.fake)
    cam_info = tr.info()
    rec = Recorder()
    fullscreen_window(WIN, w, h)
    act = getattr(tr, "act", lambda _h: None)
    n, t = args.trials, args.time_scale
    out = OUT / ("wink_fake.npz" if args.fake else "wink.npz")
    try:
        phase_loop(tr, rec, w, h, ["Wink test. LEFT always means YOUR left eye.",
                                   "First: a check that left and right are not swapped."], 6 * t, "")
        beep()
        act("hold_left")
        phase_loop(tr, rec, w, h, ["Close your LEFT eye now and keep it closed", "until the next beep."], 4, "check_left")
        act("")
        beep()
        blocks = [
            ("blink", "BLINK normally with both eyes", "Now 20 normal blinks, one per beep."),
            ("left", "Close ONLY your LEFT eye for half a second. Keep the right eye open.", "Now 20 LEFT winks, one per beep."),
            ("right", "Close ONLY your RIGHT eye for half a second. Keep the left eye open.", "Now 20 RIGHT winks, one per beep."),
            ("mouth", "Open your mouth for half a second", "Now 10 mouth openings, one per beep."),
            ("brow", "Raise your eyebrows for half a second", "Now 10 eyebrow raises, one per beep."),
        ]
        for phase, prompt, intro in blocks:
            phase_loop(tr, rec, w, h, [intro, "Keep both eyes open between beeps."], 5 * t, "")
            for k in range(n if phase in ("blink", "left", "right") else max(n // 2, 1)):
                beep()
                act(phase)
                phase_loop(tr, rec, w, h, [prompt, f"{k + 1} / {n}"], TRIAL_S, phase, k)
        act("")
        phase_loop(tr, rec, w, h, ["Last part: one minute of normal looking.",
                                   "Look around this screen and blink whenever you need to.",
                                   "Do not wink."], REST_S * t, "rest")
        beep()
        phase_loop(tr, rec, w, h, ["Done. Thank you."], 2 * t, "")
    except Abort:
        print("Stopped with Esc. Saving what was recorded.")
    finally:
        tr.close()
        cv2.destroyAllWindows()
        rec.save(out, camera=cam_info, fake=args.fake)
    return out


def sustained(t: np.ndarray, d: np.ndarray) -> float:
    """Largest value that d stays above for at least HOLD_S."""
    best = -np.inf
    j = 0
    for i in range(len(t)):
        while j < len(t) and t[j] - t[i] < HOLD_S:
            j += 1
        if j >= len(t):
            break
        best = max(best, float(d[i : j + 1].min()))
    return best if np.isfinite(best) else 0.0


def analyse(path: Path) -> dict:
    d = np.load(path, allow_pickle=False)
    meta = ast.literal_eval(str(d["meta"]))
    phase, trial, t, face = d["phase"], d["trial"], d["t"], d["face"]
    bl, br = d["bs"][:, BS_BLINK_L].astype(float), d["bs"][:, BS_BLINK_R].astype(float)
    report: dict = {"file": str(path), "camera": meta.get("camera"), "frames": int(len(t)),
                    "face_found_fraction": round(float(face.mean()), 3) if len(t) else None}

    # Label check: while the user holds their LEFT eye closed, which score is higher?
    chk = (phase == "check_left") & face & (t > (t[phase == "check_left"].min() + 1.5 if (phase == "check_left").any() else 0))
    if chk.sum() < 5:
        report["label_check"] = "not measured"
        swap = False
    else:
        diff = float(np.mean(bl[chk] - br[chk]))
        swap = diff < -0.15
        report["label_check"] = {
            "eyeBlinkLeft_minus_eyeBlinkRight_while_user_left_eye_closed": round(diff, 3),
            "result": "labels correct (blendshape Left = user's left)" if diff > 0.15
            else "LABELS SWAPPED: blendshape Left is the user's right; analysis swaps them" if swap
            else "UNCLEAR: the two eyes did not differ during the check",
        }

    earl = np.array([ear(lm, L_EAR) for lm in d["lm"]]) if len(t) else np.zeros(0)
    earr = np.array([ear(lm, R_EAR) for lm in d["lm"]]) if len(t) else np.zeros(0)
    if face.sum() > 10:
        cl = 1 - earl / np.percentile(earl[face], 90)
        cr = 1 - earr / np.percentile(earr[face], 90)
    else:
        cl, cr = np.zeros(len(t)), np.zeros(len(t))
    signals = {
        "blendshape difference (eyeBlinkLeft - eyeBlinkRight)": bl - br,
        "eyelid opening difference (from landmarks)": cl - cr,
    }
    report["trials_recorded"] = {p: int(len(np.unique(trial[phase == p]))) for p in ("blink", "left", "right")}
    report["rule"] = (f"separable = every wink's own-side difference, held for {int(HOLD_S * 1000)} ms, is larger than "
                      "the largest difference in any blink, any rest segment and the wrong side of any wink")
    report["signals"] = {}
    any_sep = False
    for name, sig in signals.items():
        sig = np.where(face, -sig if swap else sig, 0.0)
        pos, neg, detail = [], [], {}
        for p in ("blink", "left", "right"):
            sl, sr = [], []
            for k in np.unique(trial[phase == p]):
                m = (phase == p) & (trial == k)
                sl.append(sustained(t[m], sig[m]))
                sr.append(sustained(t[m], -sig[m]))
            sl, sr = np.array(sl), np.array(sr)
            if p == "blink":
                neg += list(np.maximum(sl, sr))
            elif p == "left":
                pos += list(sl)
                neg += list(sr)
            else:
                pos += list(sr)
                neg += list(sl)
            detail[p] = {"n": len(sl), "left_side_score_min_med_max": [round(float(f(sl)), 3) for f in (np.min, np.median, np.max)] if len(sl) else None,
                         "right_side_score_min_med_max": [round(float(f(sr)), 3) for f in (np.min, np.median, np.max)] if len(sr) else None}
        rest = phase == "rest"
        rest_scores = []
        if rest.any():
            seg = ((t[rest] - t[rest][0]) // TRIAL_S).astype(int)
            for b in np.unique(seg):
                m = seg == b
                rest_scores.append(max(sustained(t[rest][m], sig[rest][m]), sustained(t[rest][m], -sig[rest][m])))
            neg += rest_scores
        detail["rest"] = {"segments": len(rest_scores), "score_max": round(float(max(rest_scores)), 3) if rest_scores else None}
        entry: dict = {"per_phase": detail}
        if pos and neg:
            pos_a, neg_a = np.array(pos), np.array(neg)
            margin = float(pos_a.min() - neg_a.max())
            entry.update({
                "winks_n": len(pos), "non_winks_n": len(neg),
                "weakest_wink_score": round(float(pos_a.min()), 3),
                "strongest_non_wink_score": round(float(neg_a.max()), 3),
                "margin": round(margin, 3),
                "winks_at_or_below_strongest_non_wink": int((pos_a <= neg_a.max()).sum()),
                "non_winks_at_or_above_weakest_wink": int((neg_a >= pos_a.min()).sum()),
                "separable": margin > 0,
            })
            any_sep = any_sep or margin > 0
        else:
            entry["separable"] = "not measured"
        report["signals"][name] = entry
    # Alternative gestures: does the score in its own trials stand clear of everything else?
    report["alternative_gestures"] = {}
    rest = phase == "rest"
    for gname, col in (("mouth", BS_JAW_OPEN), ("brow", BS_BROW_UP)):
        sc = np.where(face, d["bs"][:, col].astype(float), 0.0)
        own = [sustained(t[m], sc[m]) for k in np.unique(trial[phase == gname]) for m in [(phase == gname) & (trial == k)]]
        other = [sustained(t[m], sc[m]) for p in ("blink", "left", "right", "mouth", "brow") if p != gname
                 for k in np.unique(trial[phase == p]) for m in [(phase == p) & (trial == k)]]
        if rest.any():
            seg = ((t[rest] - t[rest][0]) // TRIAL_S).astype(int)
            other += [sustained(t[rest][seg == b], sc[rest][seg == b]) for b in np.unique(seg)]
        report["alternative_gestures"][gname] = "not measured" if not own or not other else {
            "trials_n": len(own), "other_segments_n": len(other),
            "weakest_gesture_score": round(float(min(own)), 3),
            "strongest_other_score": round(float(max(other)), 3),
            "margin": round(float(min(own) - max(other)), 3),
            "separable": min(own) > max(other),
        }
    complete = all(report["trials_recorded"][p] >= 20 for p in ("blink", "left", "right")) and (phase == "rest").any()
    report["verdict"] = ("INCOMPLETE: fewer than 20 trials of each kind or no rest minute" if not complete
                         else "PASS (at least one signal separates cleanly)" if any_sep else "STOP AND DISCUSS (overlap)")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--analyse", type=Path)
    ap.add_argument("--fake", action="store_true", help="synthetic input, only to test that the script runs")
    ap.add_argument("--time-scale", type=float, default=1.0, help=argparse.SUPPRESS)
    args = ap.parse_args()
    path = args.analyse or capture(args)
    report = analyse(path)
    out = path.with_suffix(".report.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nSaved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
