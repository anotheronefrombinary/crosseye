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
- Network, mediapipe 0.10.21: no sockets seen. 1 run, 240 s, synthetic frames.
- Gaze error: not measured
- Wink separation: not measured
- Frame rate and processing time: not measured
- Network check with real camera frames: not measured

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

User runs, in order, and pastes the printed output:

1. `uv run python m0/camcheck.py`
2. `uv run python m0/gaze.py --width-cm <ruler> --height-cm <ruler>` (about 14 minutes)
3. `uv run python m0/wink.py` (about 4 minutes)
4. `uv run python m0/perf.py --label good`, then in dim light `uv run python m0/perf.py --label poor`
5. `uv run python m0/netcheck.py --camera 0` (about 3 minutes)

Then write `docs/m0-report.md` and stop for the user's decision.
