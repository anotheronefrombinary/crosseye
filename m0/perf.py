"""M0 step 5: frame rate and processing time. Run once in good light and once in
poor light. No preview, nothing saved except numbers.

    uv run python m0/perf.py --label good
    uv run python m0/perf.py --label poor
"""

from __future__ import annotations

import argparse
import json
import time

import numpy as np

from common import OUT, Tracker, beep, gaze_features, pct


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True, choices=["good", "poor"])
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=60)
    args = ap.parse_args()

    tr = Tracker(args.camera)
    print(f"Measuring for {args.seconds:.0f} s in {args.label} light. Look at the screen normally.")
    for _ in range(15):  # warm-up frames, not measured
        tr.read()
    ts, read_ms, proc_ms, own_ms, bright, faces = [], [], [], [], [], []
    start = time.perf_counter()
    while time.perf_counter() - start < args.seconds:
        s = tr.read()
        if s is None:
            continue
        a = time.perf_counter()
        if s.face:
            gaze_features(s.lm, s.mat)
        own_ms.append((time.perf_counter() - a) * 1000)
        ts.append(s.t)
        read_ms.append(s.read_ms)
        proc_ms.append(s.proc_ms)
        bright.append(s.brightness)
        faces.append(s.face)
    info = tr.info()
    tr.close()
    beep()

    iv = np.diff(ts) * 1000
    med = float(np.median(iv)) if len(iv) else float("nan")
    report = {
        "label": args.label,
        **info,
        "frames": len(ts),
        "seconds": args.seconds,
        "delivered_fps_mean": round(len(iv) / (ts[-1] - ts[0]), 1) if len(iv) else None,
        "frame_interval_ms_median": round(med, 1),
        "frame_interval_ms_p95": round(pct(iv, 95), 1),
        "long_gaps_over_1.5x_median": int(np.sum(iv > 1.5 * med)) if len(iv) else None,
        "mediapipe_ms_median": round(pct(proc_ms, 50), 1),
        "mediapipe_ms_p95": round(pct(proc_ms, 95), 1),
        "own_python_feature_ms_median": round(pct(own_ms, 50), 3),
        "own_python_feature_ms_p95": round(pct(own_ms, 95), 3),
        "landmark_object_conversion": "included in mediapipe_ms",
        "brightness_mean_0_255": round(float(np.mean(bright)), 1),
        "face_found_fraction": round(float(np.mean(faces)), 3),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"perf_{args.label}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
