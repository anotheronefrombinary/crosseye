# Status

Updated 2026-12-25.

## Current milestone

**M0 finished; both stop rules fired.** See `docs/m0-report.md`. Waiting for the user's decision on gaze and on the default click gesture before M1.

## Machine

- ASUS Vivobook S Flip TN3604YA, Ryzen 7 7730U, 16 GB, Windows 11 Home build 26300
- Camera: "USB2.0 FHD UVC WebCam"
- Internal panel 1920x1200 physical pixels at 125% scaling, about 34 x 22 cm by EDID (ruler measurement pending)
- External Philips 1920x1080 to the right; not used for gaze in v1

## Measured so far

All M0 numbers are in `docs/m0-report.md`. Headlines: gaze p90 2.15 cm after calibration, 25.81 cm at a different distance, 7.23 cm ten minutes later; winks 37 of 40 at zero false detections; mouth and eyebrow gestures separate cleanly; 29 fps with Media Foundation, 10 fps with DirectShow; mediapipe 0.10.21 opens no connection.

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

User decides: (1) gaze stays in the plan with a posture-robust calibration and a hard gate in M3, or is dropped from v1; (2) default click gesture chosen per user at calibration instead of always winks. Then start M1 (head mouse), which depends on neither.
