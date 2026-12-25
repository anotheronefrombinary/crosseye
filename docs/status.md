# Status

Updated 2026-12-25.

## Current milestone

**M2, clicks: first live test failed because of calibration; fixed; waiting for the user's second test.**

First live session (2026-12-25): calibration rejected every gesture and chose dwell, so only dwell clicks were ever sent (they do work: about 80 real clicks, none caused a takeover). Causes and fixes are in `docs/decisions.md` ("first live M2 session"). In that calibration the user held every wink until the second beep, so they were drags, not clicks; the saved recording cannot set up click gestures. A fresh calibration with quick winks is needed (step 1 below). The profile on disk still says dwell until then.

No wink click has been made on the real mouse yet.

Verified by the agent, without camera or real mouse: 123 fast tests, lint and types clean, calibration re-run on the user's recording and the click logic replayed on the M0 recording.

User's next script:
1. `uv run eyemouse calibrate` (fresh; quick winks, do not hold)
2. `uv run eyemouse benchmark --log --note "wink test"`
3. `uv run eyemouse run --log` (Notepad: click, double click, right click, drag; one click on the second display; look at the keyboard and back; then read for a few minutes)

Atlas still cannot run on this machine (import-isolation guard); work is done directly.

## Machine

- ASUS Vivobook S Flip TN3604YA, Ryzen 7 7730U, 16 GB, Windows 11 Home build 26300
- Camera: "USB2.0 FHD UVC WebCam"
- Internal panel 1920x1200 physical pixels at 125% scaling, about 34 x 22 cm by EDID (ruler measurement pending)
- External Philips 1920x1080 to the right; not used for gaze in v1

## Measured so far

All M0 numbers are in `docs/m0-report.md`. Headlines: gaze p90 2.15 cm after calibration, 25.81 cm at a different distance, 7.23 cm ten minutes later; winks 37 of 40 at zero false detections; mouth and eyebrow gestures separate cleanly; 29 fps with Media Foundation, 10 fps with DirectShow; mediapipe 0.10.21 opens no connection.

## M1: verified by the agent (no camera, no real mouse movement)

- 44 fast tests and the 120 s no-network pipeline test pass; ruff and mypy clean.
- Watchdog releases a held button when its parent process is killed or hangs (real processes, fake release action).
- Whole pipeline runs with a fake camera: stays paused, makes no OS calls while paused.
- Windows adapter on this machine: both displays found in physical pixels, hotkeys register, clean start and shutdown.
- Packaged build runs from a clean folder: model loads, one inference, watchdog works.

## M1: not verified (needs the user)

- Head moves the cursor in the right directions; feel of the three aim modes.
- Pause hotkey and eyes-closed gesture with a real face; looking at the keyboard must not pause.
- Physical mouse and touchpad take over; own movement does not trigger it.
- Face lost and camera unplugged stop control.
- Administrator window is detected.
- Watchdog releases the real left button (`eyemouse watchdog-test`, and `--hang`).
- Head-only benchmark, latency from frame to cursor, 30-minute run.
- Frame rate in poor light with Media Foundation.

## M1: user's first live session (2026-12-25)

Confirmed by the user: head moves the cursor "well", including onto the second display without a false takeover; pause hotkey; eyes-closed pause; physical mouse takes over and control resumes; covering the camera ("works I think"); both watchdog tests released the real button.

Reported problems, cause not yet found: tracking is "lost sometimes"; the head-to-screen relation drifts, and the user re-aligned by pushing the cursor against a screen edge.

Not done: 5 minutes per aim mode ("can't do", reason not given); benchmark ("can't run", error not given; it starts from the agent's shell). Not reported: administrator window, packaged build, timing numbers, keyboard-look test, glasses and lighting.

## Open problems

- Atlas, the user's global execution workflow, fails its precondition check on this machine. Work is done directly.
- mediapipe 0.10.21 is nearly two years old; a long-term answer (source build or another runtime) is still needed.
- Packaged build is 324 MB.
- M0 gesture and gaze results are one person, one session.

## Next step

User runs the M1 test script (in the last agent message of the session and below), then picks an aim mode. Then the M1 checkpoint (size, start-up, Python time) and M2.

1. `uv run eyemouse run` and try each of `--aim relative`, `--aim joystick`, `--aim absolute`
2. `uv run eyemouse watchdog-test` and `uv run eyemouse watchdog-test --hang`
3. `uv run eyemouse benchmark --mode head --note "lighting, glasses, distance"`
