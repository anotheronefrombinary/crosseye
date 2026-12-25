"""M0 step 3: gaze error after a 9-point calibration, in three rounds.

    uv run python m0/gaze.py --width-cm 34.4 --height-cm 21.5
    uv run python m0/gaze.py --analyse m0/out/gaze.npz      # re-run the analysis only

Round A: validation straight after calibration.
Round B: after you look away, turn your head, lean back and return.
Round C: 10 minutes later.
Validation points are never used for fitting. Esc stops at any time.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import time
from pathlib import Path

import cv2
import numpy as np

from common import (
    BS_BLINK_L,
    BS_BLINK_R,
    OUT,
    Recorder,
    beep,
    esc_pressed,
    fullscreen_window,
    gaze_features,
    make_tracker,
    pct,
    primary_screen_px,
    set_dpi_aware,
    text_screen,
)

WIN = "gaze test"
SETTLE_S, RECORD_S = 1.0, 1.5
FIX_WINDOW_S = 0.3  # error is computed on the mean of 300 ms fixation windows
BLINK_DROP = 0.4
VARIANTS = {
    "eyes+head (primary, decides pass/fail)": list(range(10)),
    "eyes only": [0, 1, 2, 3],
}


class Abort(Exception):
    pass


def show_text(tr, w, h, lines, seconds, countdown=True):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        left = end - time.perf_counter()
        extra = [f"{int(left // 60)}:{int(left % 60):02d}"] if countdown else []
        text_screen(WIN, w, h, lines + extra)
        tr.read()  # keep the camera buffer fresh
        if esc_pressed():
            raise Abort


def run_points(tr, rec, w, h, phase, points):
    for k, (px, py) in enumerate(points):
        if hasattr(tr, "pose_shift"):
            tr.pose_shift = 1.0 if phase == "valB" else 0.0
        if hasattr(tr, "look_at"):
            tr.look_at(px / w, py / h)
        start = time.perf_counter()
        while True:
            el = time.perf_counter() - start
            if el > SETTLE_S + RECORD_S:
                break
            img = np.zeros((h, w, 3), np.uint8)
            radius = int(40 - 28 * min(el / SETTLE_S, 1.0))
            colour = (0, 200, 255) if el < SETTLE_S else (0, 255, 0)
            cv2.circle(img, (int(px), int(py)), radius, colour, 3, cv2.LINE_AA)
            cv2.circle(img, (int(px), int(py)), 4, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.imshow(WIN, img)
            s = tr.read()
            if esc_pressed():
                raise Abort
            if s is not None and el >= SETTLE_S:
                rec.add(s, phase, k, px, py)
        beep(660, 40)


def capture(args) -> Path:
    set_dpi_aware()
    w, h = primary_screen_px()
    tr = make_tracker(args.camera, args.fake)
    cam_info = tr.info()
    rec = Recorder()
    rect = fullscreen_window(WIN, w, h)
    if rect != (0, 0, w, h):
        print(f"WARNING: window is {rect}, expected (0, 0, {w}, {h}). Dot positions may be wrong.")
    rng = np.random.default_rng(args.seed)
    grid = [(w * fx, h * fy) for fy in (0.1, 0.5, 0.9) for fx in (0.1, 0.5, 0.9)]
    rng.shuffle(grid)

    def val_points():
        return [(w * rng.uniform(0.08, 0.92), h * rng.uniform(0.08, 0.92)) for _ in range(args.val_points)]

    t = args.time_scale
    out = OUT / ("gaze_fake.npz" if args.fake else "gaze.npz")
    try:
        show_text(tr, w, h, ["Gaze test. Sit comfortably, about arm's length from the screen.",
                             "Keep your head still and follow each dot with your eyes only.",
                             "Look at the white centre until the dot moves. Esc stops."], 10 * t)
        run_points(tr, rec, w, h, "cal", grid)
        show_text(tr, w, h, ["Calibration done. Now 12 test dots."], 3 * t)
        run_points(tr, rec, w, h, "valA", val_points())
        show_text(tr, w, h, ["Now MOVE: look away from the screen, turn your head left and right,",
                             "lean back, then sit back the way you sat before.",
                             "Test dots start when the timer ends."], 20 * t)
        beep()
        run_points(tr, rec, w, h, "valB", val_points())
        show_text(tr, w, h, [f"Wait {args.wait_minutes:g} minutes. Relax, move, look around. Do not close this window.",
                             "You will hear three beeps. Then sit back the way you sat before."],
                  args.wait_minutes * 60 * t)
        for _ in range(3):
            beep()
        show_text(tr, w, h, ["Sit as before. Test dots start now."], 6 * t)
        run_points(tr, rec, w, h, "valC", val_points())
        show_text(tr, w, h, ["Done. Thank you."], 2 * t, countdown=False)
    except Abort:
        print("Stopped with Esc. Saving what was recorded.")
    finally:
        tr.close()
        cv2.destroyAllWindows()
        rec.save(out, screen_w_px=w, screen_h_px=h, width_cm=args.width_cm, height_cm=args.height_cm,
                 camera=cam_info, fake=args.fake, window_rect=list(rect))
    return out


# Smallest spread used when scaling each feature. Head features barely vary during
# calibration (the head is still), so without a floor a later 2 cm shift would count
# as many standard deviations. Floors: 5 degrees for rotation, 3 cm for position.
SD_FLOOR = np.array([1e-6] * 4 + [5.0] * 3 + [3.0] * 3)


def fit_ridge(x, y, lam, floor):
    mu, sd = x.mean(0), np.maximum(x.std(0), floor)
    z = np.hstack([(x - mu) / sd, np.ones((len(x), 1))])
    reg = lam * np.eye(z.shape[1])
    reg[-1, -1] = 0
    coef = np.linalg.solve(z.T @ z + reg, z.T @ y)
    return mu, sd, coef


def predict(model, x):
    mu, sd, coef = model
    return np.hstack([(x - mu) / sd, np.ones((len(x), 1))]) @ coef


def analyse(path: Path) -> dict:
    d = np.load(path, allow_pickle=False)
    meta = ast.literal_eval(str(d["meta"]))
    w, h = meta["screen_w_px"], meta["screen_h_px"]
    cmx, cmy = meta["width_cm"] / w, meta["height_cm"] / h
    phase, trial, t, target = d["phase"], d["trial"], d["t"], d["target"]
    feats = np.array([gaze_features(lm, m) for lm, m in zip(d["lm"], d["mat"])]) if len(t) else np.zeros((0, 10))
    ok = d["face"] & (np.maximum(d["bs"][:, BS_BLINK_L], d["bs"][:, BS_BLINK_R]) < BLINK_DROP)

    # Per point: drop samples whose eye features are far from that point's median
    # (eye still moving, or a tracking glitch).
    keep = np.zeros(len(t), bool)
    dropped = {"no_face_or_blink": int((~ok).sum()), "eye_moving_outlier": 0}
    for ph in np.unique(phase):
        for k in np.unique(trial[phase == ph]):
            idx = np.where((phase == ph) & (trial == k) & ok)[0]
            if len(idx) < 5:
                continue
            e = feats[idx, :4]
            med = np.median(e, 0)
            mad = np.median(np.abs(e - med), 0) * 1.4826 + 1e-4
            good = (np.abs(e - med) <= 3 * mad).all(1)
            dropped["eye_moving_outlier"] += int((~good).sum())
            keep[idx[good]] = True

    cal = keep & (phase == "cal")
    report: dict = {
        "file": str(path),
        "screen_px": [w, h],
        "screen_cm": [meta["width_cm"], meta["height_cm"]],
        "camera": meta.get("camera"),
        "window_rect": meta.get("window_rect"),
        "window_ok": meta.get("window_rect") == [0, 0, w, h],
        "samples_total": int(len(t)),
        "samples_dropped": dropped,
        "calibration_points_with_data": int(len(np.unique(trial[cal]))),
        "calibration_samples": int(cal.sum()),
        "error_definition": "distance in cm between the target and the mean prediction over a 300 ms fixation window",
        "variants": {},
    }
    if cal.sum() < 30 or report["calibration_points_with_data"] < 9:
        report["problem"] = "Not enough calibration data (need all 9 points). Not measured."
        return report

    cal_pose = np.median(feats[cal, 4:], 0)
    for name, cols in VARIANTS.items():
        x, y = feats[cal][:, cols], target[cal]
        # Pick the ridge strength by leaving out one calibration point at a time.
        best = None
        for lam in (0.01, 0.1, 1, 10, 100):
            errs = []
            for k in np.unique(trial[cal]):
                tr_ = trial[cal] != k
                m = fit_ridge(x[tr_], y[tr_], lam, SD_FLOOR[cols])
                p = predict(m, x[~tr_])
                errs.append(np.hypot((p[:, 0] - y[~tr_][:, 0]) * cmx, (p[:, 1] - y[~tr_][:, 1]) * cmy).mean())
            score = float(np.mean(errs))
            if best is None or score < best[0]:
                best = (score, lam)
        model = fit_ridge(x, y, best[1], SD_FLOOR[cols])
        v: dict = {"ridge_lambda": best[1], "calibration_leave_one_point_out_cm": round(best[0], 2), "rounds": {}}
        for ph in ("valA", "valB", "valC"):
            sel = keep & (phase == ph)
            if not sel.any():
                v["rounds"][ph] = "not measured"
                continue
            win_err, raw_err, per_point, bias = [], [], {}, []
            for k in np.unique(trial[sel]):
                idx = np.where(sel & (trial == k))[0]
                p = predict(model, feats[idx][:, cols])
                dx, dy = (p[:, 0] - target[idx, 0]) * cmx, (p[:, 1] - target[idx, 1]) * cmy
                raw_err += list(np.hypot(dx, dy))
                bins = ((t[idx] - t[idx][0]) // FIX_WINDOW_S).astype(int)
                pe = []
                for b in np.unique(bins):
                    mb = bins == b
                    if mb.sum() >= 3:
                        pe.append(float(math.hypot(dx[mb].mean(), dy[mb].mean())))
                        bias.append((dx[mb].mean(), dy[mb].mean()))
                win_err += pe
                if pe:
                    per_point[int(k)] = round(float(np.mean(pe)), 2)
            pose = np.median(feats[sel, 4:], 0) - cal_pose
            v["rounds"][ph] = {
                "points_with_data": len(per_point),
                "fixation_windows_n": len(win_err),
                "median_cm": round(pct(win_err, 50), 2),
                "p90_cm": round(pct(win_err, 90), 2),
                "raw_per_frame_n": len(raw_err),
                "raw_per_frame_median_cm": round(pct(raw_err, 50), 2),
                "raw_per_frame_p90_cm": round(pct(raw_err, 90), 2),
                "mean_offset_cm_x_y": [round(float(np.mean([b[0] for b in bias])), 2),
                                       round(float(np.mean([b[1] for b in bias])), 2)] if bias else None,
                "error_cm_per_point": per_point,
                "head_change_vs_calibration": {
                    "yaw_deg": round(float(pose[0]), 1), "pitch_deg": round(float(pose[1]), 1),
                    "roll_deg": round(float(pose[2]), 1), "x_cm": round(float(pose[3]), 1),
                    "y_cm": round(float(pose[4]), 1), "distance_cm": round(float(pose[5]), 1),
                },
            }
        report["variants"][name] = v

    prim = report["variants"][next(iter(VARIANTS))]["rounds"]
    p90s = {ph: (r["p90_cm"] if isinstance(r, dict) else None) for ph, r in prim.items()}
    report["stop_rule"] = "p90 above 6 cm in any round (primary variant) means stop and discuss"
    report["p90_cm_by_round_primary"] = p90s
    if any(v is None or math.isnan(v) for v in p90s.values()):
        report["verdict"] = "INCOMPLETE: at least one round was not measured"
    else:
        report["verdict"] = "PASS" if all(v <= 6.0 for v in p90s.values()) else "STOP AND DISCUSS"
    if not report["window_ok"]:
        report["verdict"] = "INVALID: the test window did not cover the screen exactly; " + report["verdict"]
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width-cm", type=float, help="visible screen width, measured with a ruler")
    ap.add_argument("--height-cm", type=float, help="visible screen height, measured with a ruler")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--wait-minutes", type=float, default=10)
    ap.add_argument("--val-points", type=int, default=12)
    ap.add_argument("--seed", type=int, default=int(time.time()))
    ap.add_argument("--analyse", type=Path)
    ap.add_argument("--fake", action="store_true", help="synthetic input, only to test that the script runs")
    ap.add_argument("--time-scale", type=float, default=1.0, help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.analyse:
        path = args.analyse
    else:
        if not args.width_cm or not args.height_cm:
            ap.error("--width-cm and --height-cm are required (measure the lit part of the screen with a ruler)")
        path = capture(args)
    report = analyse(path)
    out = path.with_suffix(".report.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nSaved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
