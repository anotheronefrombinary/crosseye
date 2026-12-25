# Decisions

Newest last. Numbers are measured on this machine unless a source is given.

## 2026-12-25: MediaPipe pinned to 0.10.21, Python 3.12

- **Finding:** `mediapipe` 1.5.0 (Windows wheel) opened a TCP connection to `172.217.119.4:443` (a Google address) 62 s after the Face Landmarker was created. Measured with `m0/netcheck.py`: synthetic frames, 200 s, one run. Raw output: `docs/evidence/netcheck_mediapipe_1.5.0.json`.
- **Background:** [mediapipe issue 6291](https://github.com/google-ai-edge/mediapipe/issues/6291). A Google maintainer confirmed telemetry is being rolled out to all platforms and that there will be no official switch to disable it.
- **Decision:** pin `mediapipe==0.10.21` (Feb 2025), the last release reported clean. Same test, 240 s, one run: no socket of any kind seen. Raw output: `docs/evidence/netcheck_mediapipe_0.10.21.json`.
- **Cost:** Python 3.12 instead of 3.14, NumPy 1.26.4, OpenCV 4.11.0.86 (resolved by uv, pinned in `uv.lock`), no upstream fixes. 0.10.21 also pulls in jax, scipy, matplotlib, sentencepiece and sounddevice, which we do not use; M1 checks whether the packaged build can leave them out.
- **Limits of this evidence:** one run per version, a few minutes each. The OS-level network test must become a permanent automated test in M1, and be re-run with the camera.
- **Rejected:** keeping 1.5.0 and blocking its traffic (telemetry code would still ship). **Deferred:** building MediaPipe from source, or running the models on another runtime; reconsidered at the M1 checkpoint.

## 2026-12-25: stack stays Python

- The slow parts (capture, inference) are native code already. Rust has no official MediaPipe binding, so it would mean re-implementing the pipeline before the design is proven.
- Checkpoint at end of M1: packaged size, start-up time and our own Python time per frame (p95 above 5 ms triggers a native-core proposal).

## 2026-12-25: M0 protocol, fixed before any camera data

- Gaze error = distance in cm between the target and the mean prediction over a 300 ms fixation window. Raw per-frame error is reported too.
- Primary gaze model for the stop rule: ridge regression on eye and head features (10 features). "Eyes only" is reported for information.
- Stop rule: p90 above 6 cm in round A, B or C.
- Features are scaled by their calibration spread, with a floor of 5 degrees for head rotation and 3 cm for head position. Reason: the head is still during calibration, so its spread is tiny and a later small movement would be scaled up enormously. Found with synthetic input before any camera data.
- Timestamps use `time.perf_counter()`; on this machine `time.monotonic()` has 15.6 ms resolution, too coarse for frame intervals.
- A gaze run is invalid if the test window is not exactly the panel's physical pixel rectangle.
- 9 calibration points, 12 validation points per round at random positions, never used for fitting.
- Samples dropped: no face, either blink score at or above 0.4, eye features more than 3 robust deviations from the point's median.
- Wink rule: a wink's own-side left/right difference, held 150 ms, must exceed the largest difference in every blink, every 2.5 s rest segment and the wrong side of every wink. Two predefined signals (blendshape difference, eyelid opening from landmarks); pass if at least one separates with zero errors.
- Gaze is measured on the internal panel only. Screen size in cm comes from the user's ruler, not EDID.

## 2026-12-25: smaller choices

- `opencv-contrib-python` only (MediaPipe depends on it); adding `opencv-python` would install two `cv2` packages.
- Model file `models/face_landmarker.task` (float16, version 1), SHA-256 `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`, committed to the repository so the app never downloads it.
- Landmarks 33/133/468 are the subject's right eye and 263/362/473 the left, checked on a sample photo. `m0/wink.py` verifies left/right live with the user.
- M0 uses OpenCV windows, not PySide6, because it is throwaway.
- Working name stays "Eye Mouse" until the M5 name check. Existing uses found: `sspathak/eye-mouse`, `EvelKylenievel/eye_mouse`, a GazePointer feature.

## 2026-12-25: after the first camera run

- **Frame rate.** The scripts asked for 1280x720 and got 10 fps in both good light (brightness 121) and poor light (32), so light was not the cause. The network check used the camera's default mode and got 5155 frames in 180 s (28.6 fps). Cause: the capture mode. `open_camera` now tries modes in order and keeps the first that really delivers 24 fps or more. Which 720p mode works, if any, is not yet measured.
- **Wink run 1 is not accepted as the M0 wink result**, because 10 fps gives one or two frames inside the 150 ms hold window. It is kept as evidence (`docs/evidence/wink_run1_10fps.report.json`).
- What run 1 does show, at 10 fps, n = 20 per kind:
  - Blinks: left/right difference never exceeded 0.1 in any frame of any of the 20 blinks.
  - Left winks: in 4 of 20 the right eye closed as fully as the left (peak scores within 0.05), so they look like blinks. In the others the right eye still closed most of the way.
  - Right winks: 3 of 20 looked like blinks.
  - Rest minute: differences up to 0.26 for single frames and 0.146 sustained, when looking down or with the head pitched.
- **Protocol changes for run 2, made before run 2 data exists:** wink prompts now say "close ONLY that eye, keep the other open"; 10 mouth openings and 10 eyebrow raises are added, scored the same way, to measure the alternatives the brief already requires.
- **Screen size.** The user has no ruler. Using 34.5 x 21.5 cm, computed from the panel's 16.0 inch 16:10 specification; EDID reports 34 x 22 cm. Not confirmed by ruler; reports must say so.
- **Network.** mediapipe 0.10.21 with real camera frames, 180 s, 4955 frames with a face: no sockets seen.

## 2026-12-25: capture backend

- Media Foundation delivers 29 fps at 1280x720 on this camera; DirectShow delivers 10 fps at the same size, with or without an MJPG request. The capture layer must measure the delivered frame rate per mode and not trust the reported value (both report 30).

## 2026-12-25: user decisions after M0 ("do what you recommend")

- **Gaze stays in the plan, behind a hard gate in M3.** The M3 calibration makes the user vary head pose and distance while fixating, so the model sees posture changes; the app detects drift and offers a top-up.
  - **Gate, fixed now:** p90 error of 6 cm or less in both "move and return" and "10 minutes later" rounds, in a fresh session that was not used for tuning, with the M0 error definition.
  - Gaze jumps switch off whenever the head pose is outside the range seen in calibration.
  - If the gate fails, gaze ships off by default and v1 is a head mouse with gaze marked experimental.
- **Click gesture is chosen per user at calibration, not assumed to be winks.** This changes the default in `docs/brief.md` section 3 (the brief itself is left as the user wrote it). Calibration measures winks, eyebrow raise and mouth open and proposes the most reliable.
  - The M0 gesture result is provisional: 10 trials each, and the non-gesture data contained no talking, yawning, smiling or looking up. M2 calibration must include those before proposing a default.

## 2026-12-25: M1 choices

- Eyes-closed pause gesture, checked on M0 recordings: the longest stretch with both blink scores above 0.5 was 0.78 s (during right winks) and 0.60 s in the rest minute. A 2 s hold has margin on this data. Looking at the keyboard for several seconds was not in the data; it is in the M1 user test.
- Head yaw sign: in the M0 calibration, yaw was higher when the user faced screen-left (correlation -0.65 with target x). Cursor x therefore moves with minus yaw. To be confirmed live by the user; both axes have an invert setting.
- Head pose noise with the head still: 0.02 to 0.03 degrees frame to frame, 0.05 to 0.07 degrees around a trend (M0 gaze recording, rounds A and C).
- PySide6 is not added in M1: the M1 app is a console program with sounds. The window-based state indicator is M4.
