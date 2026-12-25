"""M0 step 1: does the MediaPipe wheel open network connections?

Runs the Face Landmarker in a child process and watches that process at OS
level (psutil), because the suspected uploader is native code that a Python
socket patch would not see.

    uv run python m0/netcheck.py                 # synthetic frames, no camera
    uv run python m0/netcheck.py --camera 0      # real camera frames
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "src" / "eyemouse" / "assets" / "face_landmarker.task"

WORKER = r"""
import sys, time
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

model, seconds, camera = sys.argv[1], float(sys.argv[2]), sys.argv[3]
opts = vision.FaceLandmarkerOptions(
    base_options=BaseOptions(model_asset_path=model),
    running_mode=vision.RunningMode.VIDEO,
    output_face_blendshapes=True,
    output_facial_transformation_matrixes=True,
)
cap = None
if camera != "none":
    import cv2
    cap = cv2.VideoCapture(int(camera), cv2.CAP_DSHOW)
rng = np.random.default_rng(0)
frames = faces = 0
start = time.monotonic()
with vision.FaceLandmarker.create_from_options(opts) as lm:
    print("WORKER_READY", flush=True)
    while time.monotonic() - start < seconds:
        if cap is not None:
            ok, bgr = cap.read()
            if not ok:
                continue
            rgb = np.ascontiguousarray(bgr[:, :, ::-1])
        else:
            rgb = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
            time.sleep(0.03)
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = lm.detect_for_video(img, int((time.monotonic() - start) * 1000))
        frames += 1
        faces += bool(res.face_landmarks)
print(f"WORKER_DONE frames={frames} faces={faces}", flush=True)
# Stay alive briefly so a delayed upload at shutdown is still observed.
time.sleep(5)
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=180)
    ap.add_argument("--camera", default="none")
    ap.add_argument("--python", default=sys.executable, help="interpreter of the env to test")
    args = ap.parse_args()

    out_dir = ROOT / "m0" / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    stderr_path = out_dir / "netcheck_stderr.txt"

    with stderr_path.open("w", encoding="utf-8") as err:
        child = subprocess.Popen(
            [args.python, "-c", WORKER, str(MODEL), str(args.seconds), args.camera],
            stdout=subprocess.PIPE,
            stderr=err,
            text=True,
        )
        proc = psutil.Process(child.pid)
        seen: dict[str, float] = {}
        polls = 0
        t0 = time.monotonic()
        while child.poll() is None:
            procs = [proc]
            try:
                procs += proc.children(recursive=True)
            except psutil.Error:
                pass
            for p in procs:
                try:
                    for c in p.net_connections(kind="inet"):
                        if c.raddr:
                            key = f"{c.raddr.ip}:{c.raddr.port}"
                            seen.setdefault(key, round(time.monotonic() - t0, 1))
                        elif c.laddr:
                            key = f"local-socket:{c.laddr.ip}:{c.laddr.port}"
                            seen.setdefault(key, round(time.monotonic() - t0, 1))
                except psutil.Error:
                    pass
            polls += 1
            time.sleep(0.02)
        worker_out = child.stdout.read() if child.stdout else ""

    stderr_text = stderr_path.read_text(encoding="utf-8", errors="replace")
    clearcut_lines = [ln for ln in stderr_text.splitlines() if "clearcut" in ln.lower()]

    import mediapipe

    report = {
        "mediapipe_version_of_this_env": mediapipe.__version__,
        "tested_python": args.python,
        "source": "camera " + args.camera if args.camera != "none" else "synthetic frames",
        "seconds": args.seconds,
        "polls": polls,
        "worker_exit_code": child.returncode,
        "worker_output": worker_out.strip().splitlines(),
        "sockets_seen_first_second": seen,
        "stderr_lines_mentioning_clearcut": clearcut_lines[:10],
    }
    (out_dir / "netcheck.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    remote = [k for k in seen if not k.startswith("local-socket")]
    print("\nRESULT:", "REMOTE CONNECTIONS SEEN" if remote or clearcut_lines else "no network activity seen")
    return 1 if remote or clearcut_lines else 0


if __name__ == "__main__":
    raise SystemExit(main())
