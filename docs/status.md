# Status

Updated 2026-12-25.

## Current milestone

**M0, feasibility test.** Scripts are written. Waiting for the user to run the camera steps.

## Machine

- ASUS Vivobook S Flip TN3604YA, Ryzen 7 7730U, 16 GB, Windows 11 Home build 26300
- Camera: "USB2.0 FHD UVC WebCam"
- Internal panel 1920x1200 physical pixels at 125% scaling, about 34 x 22 cm by EDID (ruler measurement pending)
- External Philips 1920x1080 to the right; not used for gaze in v1

## Measured so far

- Network, mediapipe 1.5.0: one remote connection (172.217.119.4:443) at 62 s. 1 run, 200 s, synthetic frames.
- Network, mediapipe 0.10.21: no sockets seen. 1 run of 240 s on synthetic frames, 1 run of 180 s on camera frames.
- Frame rate at 1280x720 as first requested: 9.9 fps good light, 10.0 fps poor light (60 s each). Camera default mode: 28.6 fps (180 s).
- MediaPipe time per frame at 720p: median 17.1 ms, p95 35.0 ms (good light, 593 frames); median 16.0, p95 35.3 (poor light, 600 frames).
- Own Python feature time per frame: median 0.05 ms, p95 0.11 ms.
- Face found: 100% of frames in good and poor light. Distance about 44 cm.
- Wink separation, run 1 at 10 fps: overlap under the fixed rule (not accepted, frame rate too low; details in decisions.md).
- Gaze error: not measured
- Wink separation at a valid frame rate: not measured

## Verified without a camera

- `m0/gaze.py` and `m0/wink.py` run start to finish with synthetic input (`--fake`); their numbers from that mode mean nothing.
- `m0/camcheck.py` and `m0/perf.py` have never been executed beyond `--help`.
- No tests, linter or type checker exist yet; M0 is throwaway code.
- Feature extraction runs on a sample photo with mediapipe 0.10.21.
- Not verified: anything involving the real camera, and whether the fullscreen window covers the internal panel correctly.

## Open problems

- Atlas, the user's global execution workflow, fails its precondition check on this machine (session variables empty, import isolation off). Work was done directly.
- mediapipe 0.10.21 is nearly two years old; a long-term answer (source build or another runtime) is still needed.

## Next step

User runs and pastes the output:

1. `uv run python m0/perf.py --label good` (shows which camera mode reaches 24 fps)
2. `uv run python m0/gaze.py --width-cm 34.5 --height-cm 21.5` (about 14 minutes)
3. `uv run python m0/wink.py` (about 5 minutes, now with mouth and eyebrow trials)

Then write `docs/m0-report.md` and stop for the user's decision.
