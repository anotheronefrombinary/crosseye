# Status

Updated 2026-12-26.

## Current milestone

**M2 (clicks) waits for the user's calibration and trial. In parallel, by the user's choice: head aiming, then the gaze test.**

Head aiming (2026-12-26, from existing recordings only, details in `docs/decisions.md`):
- Both dwell benchmarks were rebuilt exactly from their frame logs. The cursor leaves a target mostly by shooting straight through it (31 of 40 exits with prism, 22 of 35 with even); a blink was near 1 exit in each run.
- Cause: the gain follows head speed at once, so a quick correction of about a degree lurches (46 px/s, then 681 px/s).
- Two candidates behind `--landing sustained` and `--landing distance`; the default (`now`) is unchanged. In replay `distance` halves the lurch; it leaves less after a blink on 7 blinks and changes nothing on 17; replay has been wrong three times, so only the user's benchmark counts.
- The blink shift is in the network's landmarks, not in the pose fit (one recording). Subtracting it stays rejected.

Clicks (unchanged since the last round): held-wink click built, nothing confirmed live. Open question to the user: in session 140049 the left eye was closed for 1.7 s and 3.1 s. On purpose? Also open: keep the double-click rule (a second held wink within 1 s on the same spot)?

Known, not fixed: a blink leaves the cursor a little off; with the head tilted back the blink scores stay high (cursor freezes, can pause); session 140049 ran slow, cause not found; drift between head and cursor over time.

Verified by the agent, without camera or real mouse, on the last commit of 2026-12-26: `uv run pytest -q` 168 passed, 1 deselected; `uv run ruff check src tests` all checks passed; `uv run mypy` no issues in 21 source files; the 120 s no-network test passed. The packaged build has not been rebuilt since M1.

User's next script:
1. `uv run eyemouse benchmark --seed 7 --targets 40 --log --left-click none --note "now"`
2. `uv run eyemouse benchmark --seed 7 --targets 40 --log --left-click none --landing distance --note "distance"`
3. `uv run eyemouse benchmark --seed 7 --targets 40 --log --left-click none --landing sustained --note "sustained"`
4. `now` once more (same command as 1, note "now again"): the difference between the two `now` runs is the noise
5. Five minutes of ordinary use with the one that felt best: `uv run eyemouse run --log --landing <name>`
6. Still owed from the last round: `uv run eyemouse calibrate`, then clicking, a double click and a drag

Not started: the gaze pass/fail test (M3 gate). It needs one recording session with landmarks at several head poses, which the blink question needs as well.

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
