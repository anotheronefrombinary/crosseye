"""M0 step 2: camera check. Shows a mirrored preview for a few seconds (in memory
only, nothing is saved) and reports what the camera actually delivers.

    uv run python m0/camcheck.py              # camera 0
    uv run python m0/camcheck.py --camera 1
"""

from __future__ import annotations

import argparse
import json

import cv2
import numpy as np

from common import OUT, Tracker, esc_pressed, head_pose, pct, set_dpi_aware


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=12)
    args = ap.parse_args()
    set_dpi_aware()

    print("Cameras that open (index: yes/no):")
    for i in range(3):
        c = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        print(f"  {i}: {'yes' if c.isOpened() else 'no'}")
        c.release()

    tr = Tracker(args.camera, keep_frame=True)
    info = tr.info()
    print("Camera settings in use:", info)
    print("Look at the screen. Preview closes by itself. Esc stops early.")

    ts, faces, bright, dist = [], [], [], []
    start = None
    while True:
        s = tr.read()
        if s is None:
            continue
        start = start or s.t
        if s.t - start > args.seconds:
            break
        ts.append(s.t)
        faces.append(s.face)
        bright.append(s.brightness)
        if s.face:
            dist.append(abs(head_pose(s.mat)[5]))
        view = cv2.flip(s.frame, 1)
        msg = f"face: {'yes' if s.face else 'NO'}  light: {s.brightness:.0f}/255"
        if s.face:
            msg += f"  distance: {dist[-1]:.0f} cm"
        cv2.putText(view, msg, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2, cv2.LINE_AA)
        cv2.imshow("camera check (mirrored preview)", view)
        if esc_pressed():
            break
    tr.close()
    cv2.destroyAllWindows()

    iv = np.diff(ts)
    report = {
        "camera_index": args.camera,
        **info,
        "frames": len(ts),
        "delivered_fps": round(1 / float(np.median(iv)), 1) if len(iv) else None,
        "note": "delivered_fps here includes drawing the preview",
        "face_found_fraction": round(float(np.mean(faces)), 3) if faces else None,
        "brightness_mean_0_255": round(float(np.mean(bright)), 1) if bright else None,
        "distance_cm_median": round(pct(dist, 50), 1) if dist else None,
    }
    problems = []
    if report["face_found_fraction"] is not None and report["face_found_fraction"] < 0.95:
        problems.append("Face not found in every frame: face the camera and check nothing covers it.")
    if report["brightness_mean_0_255"] is not None and report["brightness_mean_0_255"] < 70:
        problems.append("The picture is dark: add light in front of you, not behind.")
    if report["delivered_fps"] is not None and report["delivered_fps"] < 24:
        problems.append("Frame rate is below 24 fps: more light usually raises it.")
    report["problems"] = problems
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "camcheck.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
