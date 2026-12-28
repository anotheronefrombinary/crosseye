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

## 2026-12-25: M1 build decisions

- **Three head-aim candidates** behind one interface (`core/head_aim.py`), from `docs/research-head-aim.md`: `relative` (default, speed-dependent gain 6 to 110 px per degree, 0.06 degree dead band), `joystick` (rate control, 1.2 degree dead zone), `absolute` (fixed 64 px per degree). Starting values come from a synthetic sweep, not from use: a 15 degree turn in 0.4 s travels about 1500 px, 0.3 degrees in 1.5 s travels about 1.4 px. The winner is chosen from the user's feel trials and the benchmark; nothing is decided yet.
- **One Euro filter speed estimate** uses raw-to-raw differences as in the original paper. A first version used the filtered value and made cursor travel depend on frame rate (114 px at 15 fps against 328 px at 60 fps for the same head movement); the 15-versus-60 fps test caught it.
- **Cursor placement: `SetCursorPos`**, exact physical pixels under per-monitor DPI awareness v2. `SendInput` absolute coordinates need a 0..65535 conversion with no documented rounding rule; no single formula was exact under all plausible rules. Known limit: programs that read raw mouse input (some games) will not see the movement. Buttons use `SendInput`.
- **Physical mouse: Raw Input plus a position check.** Raw Input events with a device handle count as physical. Precision touchpads are documented to report no handle, and "injected input has no handle" is undocumented, so the controller also treats a cursor found more than 8 px from both of the last two positions it set as taken over (same idea as Tracky Mouse). Whether our own `SetCursorPos` moves are ever flagged as physical, and whether a real mouse and the touchpad are detected: not yet tested (user test). While the user has the mouse, any cursor change at all keeps control suspended.
- **Administrator windows.** Windows does not report that input was refused, so the app polls the foreground window's elevation every 0.5 s, stops, and tells the user. No bypass.
- **No low-level mouse hook.** It sits in the path of every real mouse event and is removed silently if slow.
- **Cursor updates once per camera frame** (about 30 per second). Smoother output between frames is a possible later candidate; it is not built, so that any stutter the user reports has one known cause.
- **Benchmark protocol, fixed before results:** 100 round targets of 32 logical px (40 physical px at 125%) at random positions on the primary display; selected by dwelling 0.6 s (clicks do not exist until M2); 15 s timeout counts as a miss; a trial during which control stops is void and repeated; seed and every trial saved in `reports/`.
- **Watchdog:** child process fed by a pipe: heartbeat every loop, button changes as they happen. Releases held buttons on pipe close (main process died) or 1.5 s of silence (main process hung). Tested as real processes with a fake release action.
- **Packaged build (rough, PyInstaller one-folder):** 324 MB. Start to help text 0.2 s; start, load model and one inference 2.8 s. Runs from a clean folder with a minimal environment; watchdog works inside it; Windows Defender scan of the exe found no threats. jax, jaxlib, scipy and sentencepiece are excluded; matplotlib and sounddevice are still pulled in by `import mediapipe`. Size is the open item for the M1 checkpoint.
- **Security review findings fixed:** the laptop model is read from the registry instead of starting PowerShell by name; the watchdog child is started with `-P` so the current directory is not on its import path.

## 2026-12-25: checks on recorded data before the first live M1 session

- **Axis signs, settled from geometry.** In the unmirrored M0 frames, the nose tip's offset from the eye-corner midpoint correlates with yaw at 0.72 (wink recording) and 0.90 (gaze recording) in the direction "positive yaw = user turned to their left", and with pitch at 0.78 and 0.84 in the direction "positive pitch = nod down". So cursor x follows minus yaw and cursor y follows plus pitch. The earlier -0.65 correlation with gaze targets was weak evidence and is superseded. Still to be confirmed live.
- **Replay of recorded head pose through the three candidates.** The recordings were not a pointing task (the user was looking at dots or around the screen), so this shows how each mode reacts to unintended head motion, not how well it points.
  - Cursor extent during 24 gaze fixations of 1.5 s (rounds A and C): relative median 2.1 px, worst 145 px; absolute median 24 px, worst 590 px; joystick median 0 px, worst 2294 px.
  - Rest minute, head moving 6.9 degrees in yaw and 13.7 in pitch: relative travelled 69 x 117 px; absolute 431 x 1097 px; joystick ran off by tens of thousands of pixels, because the head sat away from its neutral pose.
  - Reading: relative is the most forgiving of small head motion; joystick needs the user to come back to neutral deliberately. Pointing quality is not measured until the live benchmark.
- **Eyes-closed gesture.** The count now ignores steps without a new frame and survives dropouts up to 150 ms. The 0.5 threshold is not measured for a held closure (M0 has none); `eyemouse run --debug` prints the blink scores so the first live session shows the real values.

## 2026-12-25: first feel trial of the three aim modes, and the gain curve

User's words: relative "is more accurate but it's hard to drag the mouse, I nearly broke my neck to aim, then recalibrate and aim"; joystick "is very bad"; absolute "is very fast but hard to aim".

- **Joystick is dropped as a default candidate.** It stays in the code for comparison until the benchmark.
- **Cause of the neck strain, found by simulation, not by guessing:** the first relative curve reached full gain only at 30 degrees per second, with a slow (squared) start. An unhurried 10 degree turn in 1.5 s moved the cursor 140 px, and a brisk one in 0.8 s moved 419 px, so crossing the screen needed a hard flick or several repositionings.
- **Three profiles for the relative mode** (`--profile`), same slow gain of 6 px per degree and top gain of 110. Pixels travelled for a turn of (20 deg, 0.6 s), (10, 0.8), (10, 1.5), (5, 0.5), (3, 1.0), (1, 1.0), and cursor wander over the 24 recorded M0 fixations (median / 75th percentile):
  - `precise` (first version, full gain at 30 deg/s, squared): 2008, 419, 140, 116, 19, 6 px; wander 2.1 / 7.5 px.
  - `balanced` (new default, full gain at 15 deg/s, squared): 2122, 922, 464, 391, 25, 6 px; wander 2.1 / 7.5 px.
  - `fast` (full gain at 12 deg/s, straight line from 2 deg/s): 2156, 1003, 839, 460, 89, 6 px; wander 2.1 / 12.7 px.
- These are simulated head turns. Which profile the user prefers: not yet tested.
- Absolute at 64 px per degree was "hard to aim"; its fixation wander on the recordings was 24 px median, which fits. Not tuned further for now.

## 2026-12-25: M1 closed by the user; M2 started

- User on the `balanced` and `fast` profiles: "both is norm". `balanced` stays the default.
- M1 items **not measured**: head-only benchmark (100 targets), 5-minute trials, frame-to-cursor timing on the real camera, keyboard-look test, packaged exe with a camera, poor-light frame rate.
- Open: cause of "loses track sometimes"; whether to keep the cursor moving over administrator windows (current behaviour, stop and tell, stays until the user answers).
- The user does not paste console output, so from M2 `run` and `benchmark` write a numeric session file to `reports/` (state changes with reason and time, click events, exit statistics; no images) that the agent reads.
- The agent never starts `run` or `benchmark` from its own shell.

## 2026-12-25: M2 clicks, built; nothing confirmed live yet

**Wink detectors compared on the M0 recording** (20 left winks, 20 right winks, 20 blinks, 60 s rest, 10 mouth, 10 brow; events counted by replaying the real switch, not by peak scores). Three signals, each swept over 4 thresholds and 3 hold times:
- Winner: **blendshape difference** (own eye minus other eye), threshold 0.07 held 70 ms: 19/20 left, 19/20 right, 0 false events.
- Loser: **eyelid-opening difference from landmarks**: needs threshold 0.14 for 0 false events, and then finds 17/20 left, 19/20 right.
- Loser: **average of the two**: at 0.10, 18/20 and 19/20 with 0 false; no better than the blendshape alone and one more thing to calibrate.
- Limits: tuned and scored on the same 5 minutes of one person. At threshold 0.05 the same signal gives 2 to 4 false events, so the margin is thin. This user's winks close the other eye to 0.33 to 0.65 as well; several are close to blinks. The 50-per-eye and 30-minute tests are not done.

**How far a gesture moves the cursor** (M0 recording replayed through the balanced relative aim; not a pointing task): left wink median 2 px, worst 6; right wink median 5, worst 351; mouth median 258; brow median 222. Head angle change during the gesture: wink about 1 degree, mouth and brow about 5. So the click must not use the cursor position at confirmation.

**Design, as built**
- A wink is the difference between the eyes held for 70 ms, with hysteresis; all timing is in seconds, never frames.
- At confirmation the cursor goes back to where it was 0.15 s before the gesture began (0.3 s for mouth and brow), stays there during the gesture and for 0.2 s after, and the aim restarts. These three times are starting values, not measured.
- One click machine: a short press clicks when it ends; a second within the system double-click time (read from Windows) is sent at the same position; 0.8 s grabs; the next press drops and does not click. Right click never drags.
- Closing both eyes: a wink in progress stops the both-eyes timer, and a both-eyes closure that began first can never turn into a wink. So the pause gesture sends no click.
- Leaving the active state for any reason releases the button and forgets a drag.
- Alternatives: mouth, eyebrows, dwell (1 s within 14 px, fires once until the cursor leaves), keyboard (Ctrl+Alt+K). Any source can be given to left or right click (`--left-click`, `--right-click`, or the saved profile).
- **Clicks are off by default** until calibration or an explicit option turns them on.

**Calibration (`eyemouse calibrate`, about 4 minutes, hands-free)** records normal behaviour (talking, smiling, looking up and down), 8 blinks, 3 holds of both eyes closed, 10 winks per eye, 8 mouth, 8 brow. For each gesture the threshold is set above the strongest other behaviour (1.3 times, at least +0.02), or halfway to the user's weakest gesture when that is higher. A gesture is usable at 90% or more detected and no false event in the rest of the recording. Left click: winks if both eyes are usable, else the best other gesture, else dwell. Saved to `%APPDATA%\EyeMouse\profile.json`; the numeric recording goes to `reports/`. Run on the M0 recording it gives 18/20 and 19/20 winks, 10/10 mouth and brow, no false events, and chooses winks.

**Benchmark with clicks, protocol fixed before results:** as the M1 protocol, but a target is selected by a left click inside it; a left click outside is a wrong click and the trial continues; 15 s timeout is a miss.

**Open risks to check in the first live session**
- Whether our own button events are reported by Windows as physical mouse use (they would suspend control after each click). The session file records any takeover that follows a click.
- Whether an uneven closing of both eyes starts a drag before the pause.
- Whether mouth and brow clicks land on target despite the head movement they cause.

## 2026-12-25: the M0 recording replayed through the whole click logic

The detector numbers above came from the bare threshold. Replaying the same recording through the real controller (fake mouse) first gave **10 of 20 left winks, and 7 of them became drags**. Causes, found in the data, and fixed without lowering a threshold:

1. **Resting difference between the eyes.** With both eyes open this user's left eye scored 0.03 to 0.04 higher than the right for minutes at a time, which is the level of the release threshold, so a left wink was never released and turned into a drag. Fix: the resting difference is followed slowly and taken out (`EyeBias`).
2. **The eye reopens slowly.** After a wink the difference lingers at about a quarter of its peak for up to a second. Fix: a press is released at half of its own peak, and a new one cannot begin until the signal is back under a quarter of that peak, so one wink with two humps is one click.
3. **Winks that begin like a blink.** This user closes both eyes and then reopens one. The both-eyes-closed rule started first and blocked the wink. Fix: a wink that has begun within the first 0.25 s wins; a closure that has lasted longer can never become a wink.

After the fixes, same recording, default thresholds: **left 17/20, right 20/20, no click in 20 blinks, 60 s of rest, 10 mouth and 10 brow trials, no pause, no drag.** The three missed left winks include two whose difference peaks at 0.08, barely above a blink.

Calibration now scores every gesture through the real controller, not the bare threshold. On this recording it reports left wink 17/20 (not usable, under 90%), right wink 20/20, mouth 10/10, brow 10/10, and chooses **mouth for left click and right wink for right click**.

All of this is one recording of one person, used for both fixing and scoring. Not measured: 50 winks per eye in a fresh session, missed-click rate in real use, accidental clicks in 30 minutes of reading.

Also: the keyboard click (Ctrl+Alt+K) waits until the modifier keys are up, otherwise it would be a Ctrl+Alt+click. The session file is opt-in (`--log`), rewritten at every event, and records why each takeover happened.

## 2026-12-25: first live M2 session (user), and what it broke

What the user ran: `calibrate`, `benchmark --log`, `run --log`. Files in `reports/`.

Measured:
- Calibration rejected all four gestures (0 detected each) and silently chose dwell. Every click in both sessions is `left click (dwell)`. The user's winks, mouth and eyebrows were never connected. "It clicks by itself" was dwell.
- Benchmark with dwell: 27 of 27 targets hit, 6 wrong clicks, median 4.7 s to select, stopped at 27 of 100.
- About 80 real clicks were sent with no takeover following them; the one takeover tagged after a click came 5.07 s later. So this app's own clicks do not trigger "physical mouse in use". Drags: not measured.
- Both-eyes-closed pause: worked (user).

Causes found in the recording (`reports/calibration-20261225-231922.npz`), all three are faults of the app, not of the user:
1. The "behave normally" step asks for looking at the ceiling and the keyboard. With the head turned that far, and in the first moments after the face is found again, the eye scores differ by up to 0.65 with no wink. Calibration treated that as "must never fire" and put the left-wink threshold at 0.81, above the strongest wink (0.43). The running app had no such limit either, so a low threshold would have clicked whenever the user looked at the keyboard.
2. `EyeBias` (the resting-eye correction added after the M0 replay) was dragged by repeated winks: it crept from 0.044 to 0.096 during the left winks and then re-learned to a value taken in the middle of a right wink (+0.14 the wrong way). Right winks 4 to 10 scored 0.02 to 0.15 after correction; uncorrected they are 0.17 to 0.31.
3. "0 detected, 0 false" was printed as if it were a measurement, when no threshold could have worked.

Changes:
- `Trust` (in `core/gestures.py`, used by the controller, so calibration's replay inherits it): gestures count only when the face has been tracked for 0.5 s without a break and the head is within 20 degrees of yaw and 15 of pitch from the resting pose. The resting pose is measured in calibration and saved in the profile. A gesture in progress when trust is lost is dropped without a click; a drag under way keeps holding. Gate chosen from a sweep on the recording: no gate 0.63, 25/20 degrees 0.21 and 0.29, 20/15 degrees 0.14 and 0.11 (highest unintended left and right level). A head-speed gate did nothing.
- `EyeBias` removed. Compared on both recordings (current, median re-learn, rolling median, quiet-frame average, none): none separates best on the new recording (left weakest 0.365 against 0.176 unintended; right 0.163 against 0.107) and is no worse on the M0 one (17 and 19 of 20, 0 false, was 17 and 20). The offset it corrected (0.03 to 0.04) only mattered at the uncalibrated default threshold of 0.07.
- A gesture whose threshold cannot sit below the user's weakest deliberate one is reported as "cannot be told apart", with both numbers.
- Nothing usable now means gesture clicks off (keyboard key still works), not dwell. Dwell while reading cannot meet 1 accidental click per 10 minutes (6 wrong in 27 targets measured). It stays available with `--left-click dwell`. This changes what the user experiences; the user is told and asked in the handover.
- `calibrate --from FILE` re-uses a saved recording. Calibration ends with plain words on how to click.
- Switching on discards mouse movement from before (seen twice: active then "physical mouse in use" within 3 to 8 ms).
- Mouth and eyebrows are not rescued by rewording the prompt: this user reaches 0.66 (yawn) against a weakest deliberate 0.60, and 0.96 against 0.92. They are real false-click sources for this person.

Result on the user's recording after the gate and the bias removal: thresholds 0.296 (left) and 0.151 (right), 0 false actions in 52 other segments. But see the next point: none of the left winks was a click.

Second finding, after review: the user held every wink until the second beep (above threshold from about 0.2 s to 1.6 s after the cue; the step before says "open them at the second beep"). Held past 0.8 s, each left wink was a grab or a drop. Counting "any action" as detected hid that: "9 of 10" contained 0 clicks. The M0 recording (quick winks) replayed at these thresholds gives 0 of 20 left clicks and 10 of 20 right: this user's quick winks are much weaker than held ones.
- Calibration now counts clicks only; held trials are reported as "held longer than 0.8 s, which is a drag". On the saved recording both winks now come out not usable, so `--from` on it turns gesture clicks off. A fresh calibration is needed.
- Gesture cues are 1.0 s with no second beep (the beep stays for the both-eyes-closed step) and say "once, quickly. Do not hold it."
- The 0.8 s drag limit and the thresholds were not moved to make it pass.
- `--log` now also writes `reports/session-<stamp>-frames.npz`: per frame the scores, head pose, state, whether gestures counted, left button held, cursor. Numbers only, opt-in (the brief allows this). The session file counts gestures ignored by the pose and face limit. Reason: two predictions from replays have failed live; the next session must leave data.

Open:
- Quick winks at thresholds set from quick winks: not measured. They may turn out too weak to separate (M0: weakest 0.06, median 0.18, against 0.14 to 0.18 unintended today).
- The right wink has a thin margin (0.163 against 0.107).
- Only 40% of the "natural" step survives the pose limit, so the accidental-click rate must come from the reading test.
- One session shows active then paused within 8 ms after the hotkey. Cause not found.
- Clicks on the second display (head turned more): not measured.

## 2026-12-26: second live M2 session: quick winks cannot be told apart; aiming is hard

Fresh calibration with quick winks (`reports/calibration-20261226-000009.npz`): nothing usable, gesture clicks off.
- Quick winks: the other eye closes almost as far (for example 0.77 against 0.74). Sustained difference 0.07 to 0.26 (left) and 0.07 to 0.22 (right); unintended difference at a normal head pose 0.17 and 0.19. They overlap. This is the M0 stop rule again, now with the pose limit in place.
- Held winks (first calibration) did separate: 0.27 to 0.43 against 0.14 to 0.18, because the other eye reopens after about half a second. The user said holding tires the eye.
- Mouth: 0.79 unintended against 0.56 deliberate. Eyebrows: 0.88 against 0.91.
- No threshold was moved. Decision on the click gesture is the user's.

Aiming (user: "really hard to aim", slow head movement leaves the cursor behind until the head is fully turned). Benchmark, head only, dwell 0.6 s: 25 of 25, median 5.58 s to select, 4.03 s to first entry, stopped at 25 of 100. Frame log of that session: below 2 deg/s of head speed (28% of the time) the cursor did not move in more than half of the frames; the head ranged over yaw -26 to 22 and pitch -22 to 30 degrees. Cause as first written here (the dead band) was wrong; corrected in the next entry.

## 2026-12-26: aiming, cause and new candidates; eyebrows; held wink chosen

User: "do what you recommend, fix aiming first"; also: the cursor follows raised eyebrows.

Cause of the hard aiming (correction of the entry above): not the dead band (0.06 degrees). The relative curve's slow gain is 6 px per degree and its fast gain 110, an 18x ratio. A turn out and a slower turn back do not cancel. Simulated with noise like the measured one: 10 degrees out at 25 deg/s then back at 2 deg/s moves the cursor 1021 px out and 63 px back. The head ends up turned with the cursor far from where it started; in the benchmark the head ranged over about 50 degrees.

Candidates, same simulated turns, the real 60 s rest recording (M0) and the benchmark's head trace replayed open-loop:

| mode | out fast / back slow, px left over | 10 deg at 2 deg/s, px | 3 deg at 1 deg/s, px | rest jitter, px rms | cursor x not explained by head angle, px rms |
|---|---|---|---|---|---|
| relative balanced (was default) | 958 | 64 | 18 | 3.6 | 452 |
| relative "even" (30 to 80 px/deg) | 453 | 317 | 89 | 8.2 | 263 |
| absolute (64 px/deg) | 4 | 641 | 191 | 13.5 | 26 |
| prism (new) | 255 | 382 | 52 | 7.3 | 101 |

- `prism`: constant 64 px/deg, slow movement scaled to a quarter for precision, the resulting lag limited to 4 degrees and paid back during fast movement (offset recovery after PRISM, Frees, Kessler and Kay 2007). Bounded drift and fine control together.
- Absolute has no drift but 13.5 px of rest jitter against a 32 px target, which fits the user's "very fast but hard to aim".
- Replay is open-loop: it cannot show time to target. The user's benchmark and trial decide. Default not changed yet.
- Losers so far: joystick (user: "very bad"), relative balanced (drift, measured above).

Eyebrows: in three recordings the tracked pitch changes by -3.2, -3.8 and -4.0 degrees per unit of eyebrow score within the eyebrow trials. A pose from the nose points alone, and from eye corners plus nose, moves as well (3.4 to 6.6 degrees), and in the image the inner eye corners rise 5.8 px and the nose tip 7.9 px: so part is a real small head tilt and part the tracker; they cannot be separated with this data. Rigid-point pose was therefore rejected (no better, noisier at rest for two of three point sets). Built instead: calibration measures the slope and the controller subtracts it from pitch before aiming. Cross-checked between recordings: the pitch change during an eyebrow raise drops 5.3 to 2.4, 4.5 to 1.7 and 8.3 to 6.0 degrees. It is a partial fix. The mouth slope is not consistent (-4 to -10), so it is not corrected. The matrix pose is still used for the gesture and face-lost limits.

Clicks: the user chose the held wink (hold about half a second to click). This departs from the brief's short-wink click because quick winks cannot be told from blinks for this user (entry above). Not built yet; the 0.8 s drag limit must be re-derived when it is.

Gaze: still M3 behind its gate (two of three M0 rounds failed). Until then the head must cover the whole screen alone.

Check of the eyebrow correction on ordinary aiming (the benchmark frame log of 2026-12-26): the eyebrow score stayed at or below 0.13 (99th percentile 0.057) while aiming; replaying prism with and without the correction changes cursor y by 4 px rms, 26 px at most. It does not work against upward aiming in that session. `benchmark --seed N` gives two settings the same targets; reports now carry the aim settings. Twenty targets cannot rank close results (two earlier runs of one mode differed by about 1 s median); the user's feel decides.

## 2026-12-26: first live trial of prism: blinks move the cursor, head and cursor lose each other

User, after two benchmarks and a short free run: aiming "got better"; a blink moves the cursor a little, which is the moment of a click; head and cursor do not stay aligned and are re-aligned by hand ("it doesn't calibrate itself"); works across both screens. The user did not say which of prism and even felt better.

Benchmarks (seed 7, dwell 0.6 s, stopped early by the user; prism ran first, so the order favours even): prism 38 targets, 4.05 s median to select, 2.17 s to first entry; relative even 32 targets, 4.21 s and 2.32 s. Both about 2 entries per target. The difference ranks nothing. The earlier relative balanced run was 5.58 s and 4.03 s with other targets. The free prism run had about 75 s of active use when the user wrote, not five minutes.

Blink, cause found in the frame log (run session, 85.7 s, head otherwise still): the tracked pitch jumps 0.86 degrees in one frame as the eyes shut and creeps back over 0.3 s. Prism follows the jump at nearly full gain and the way back at the slow gain, so the cursor went 31 px down and came 5 px back. Any speed-dependent gain does this. The eyebrow score moves 0.01 to 0.03 in a blink, so the eyebrow correction is not involved. In the calibration recordings the pitch change at a blink is -0.1 to -0.9 degrees in one and -0.1 to -0.5 in the other, and positive in the run session; a wink held shut moved yaw up to 1.85 and pitch up to 1.67 degrees. The sign is not constant.

- Rejected: subtracting a measured share of the blink score from pitch (as for the eyebrows). The sign differs between recordings.
- Rejected: holding the cursor whenever a blink score is above its 2 s median. A turned head and lowered lids raise the scores for long, and it held the cursor through whole head turns (1 s freeze, then a jump of up to 3646 px in replay).
- Rejected: a hold for every quick rise. Most blinks come with a head turn: 26 of 39 holds in the prism benchmark ended in a catch-up of more than 100 px.
- Built: the cursor is held when a blink score rises 0.15 within 0.2 s while the head moves slower than 10 deg/s; it ends when the score is back within 0.08 of where it started, after 0.6 s, or when the head angle has changed more than 2 degrees (a closing eye explains up to 1.7). The head movement made during the hold is applied at its end. `--no-eye-hold` switches it off.

Blinks with the head in the same place 0.8 s later (within 0.3 degrees), cursor left over, prism, replayed through the real Controller:

| recording | blinks | before: median / p90 / max px | after: median / p90 / max px |
|---|---|---|---|
| calibration 2026-12-26 00:00 | 18 | 5 / 12 / 21 | 4 / 6 / 8 |
| calibration 2026-12-25 23:19 | 5 | 12 / 19 / 21 | 2 / 3 / 3 |

The run session has no blink that passes that filter (the head was moving). Holds in the three live recordings after the change: 18 to 25 each, 2 to 5% of frames, median 0.07 to 0.10 s; catch-up at the end 79 to 120 px median, 306 px at most (the head had started to move).

Head and cursor losing each other, causes found in the code and the frame logs:

1. `aim.reset()` on the eyes-closed freeze and after every gesture forgot the head movement made meanwhile (and prism's lag). The freeze starts when both blink scores have been at or above 0.5 for 0.25 s, which also happens with lowered lids: 4 freezes in the prism benchmark lost 23.9 degrees of yaw.
2. The freeze outlived the eyes by up to 0.15 s (it tested the timer, which tolerates short gaps, not the eyes).
3. Screen edges drop the movement beyond them (deliberate, the hand re-alignment the user described): 23 episodes in the prism benchmark, up to 38 degrees.
4. A gap in tracking or the head beyond 40 degrees of yaw (the second screen) restarts aiming where the cursor stands.
5. Pause, recentre and the physical mouse (deliberate).

Built: 1 and 2 fixed for all modes (the cursor is held and the movement counts afterwards; pinned by tests). For 3 and 4 a trial flag `--keep-aligned` (prism only): movement beyond an edge and during a tracking gap is remembered, so the same head angle means the same place on the screen, within prism's 4 degree lag. Not the default: it removes the edge re-alignment the user has been using, and a changed sitting position then needs Ctrl+Alt+C or a pause and resume.

Head-to-cursor relation in prism, spread of the middle 90% of the time, replayed on a screen without edges (open-loop: the head movement was recorded under the old behaviour):

| recording | before, x / y deg | after, x / y | after with `--keep-aligned`, x / y |
|---|---|---|---|
| prism benchmark | 21.1 / 51.1 | 20.9 / 47.5 | 3.6 / 3.3 |
| even benchmark | 7.7 / 9.5 | 3.2 / 4.3 | 3.2 / 4.3 |
| free run (contains pauses and touchpad use, which start a new relation) | 42.0 / 14.8 | 44.0 / 15.7 | 20.5 / 15.7 |

Checks that limit these claims (same replay, cursor seeded from the recorded position):

- The default barely changes the alignment in replay (21.1 to 20.9 and 42.0 to 44.0 degrees in x). Only the flag does, and only open-loop.
- With `--keep-aligned` on the real two screens the replayed cursor sat at a screen edge in 99%, 74% and 28% of the frames of the three recordings (5%, 0% and 11% in the recordings themselves). The head movement was made under the old behaviour, where the user let the head wander (pitch 15 degrees or more for most of the prism benchmark), so this overstates it; but it shows the price: one head angle per screen point. The two screens are 3840 px, 60 degrees of yaw at 64 px per degree; the tracker is not trusted beyond 40 degrees and gestures count only within 20 degrees of the resting pose. A fixed relation therefore cannot serve both screens fully; the gaze stage (M3) is what the design has for that.
- Freezes and holds now end in a catch-up step. Replayed default: the cursor stood still for 4 frames or more while the head moved over 2 degrees, then stepped, 8 times in the prism benchmark (median 136 px, largest 851 px), once in the even benchmark (112 px), 3 times in the free run (largest 204 px). The eye-closing holds alone: at most 306 px. The eyes-closed freeze has no limit on what it stores.
- The blink hold is verified on the cued calibration blinks only.

Not measured: any of this live. Whether the benchmark's target exits come from blinks (the log has no target positions). A blink score that stays high with the head tilted back (44% of frames with pitch below 0 in the free run had both scores at or above 0.5) still freezes the cursor and can trigger the eyes-closed pause; cause known, not fixed.

## 2026-12-26: second live trial: blink hold fails; held-wink click built

User, after three runs (prism; prism without the blink hold; prism with `--keep-aligned`): the blink hold "can't say it works as you said", without it "way better", keep-aligned "ok".

**Blink hold (cursor held while an eye closes): loser, off by default.** `--eye-hold` keeps it available.
- Live, replayed through the real Controller on the user's own frames: session 140049, 44 holds in 159 s active, median 0.28 s, p90 0.60 s (the cap), 9.8% of active frames held; session 141244 (with keep-aligned), 32 holds in 92 s, median 0.24 s, p90 0.61 s, 10.3% held. 30% and 41% of the holds came from a score rise under 0.3. Recorded cursor step in the two frames after a hold: p90 202 px and 148 px.
- The replay on older recordings had predicted 2 to 5% of frames and 0.07 to 0.10 s. Third prediction from replay that failed live.
- Cause: the release rule (score back within 0.08 of where it started) is often not met within 0.6 s; scores stay raised after lid and pose changes. The threshold was not retuned.
- The comparison is not clean: session 140049 also ran slow (frame to cursor 42.5 ms median against 14.9 and 14.7 ms in the other two, 16.8% of frame intervals over 60 ms, two "camera lost" right after switching on, 54 s face lost). Cause of the slow run: not found.
- So a blink again leaves the cursor a little off (31 px in the one live example). A click by held wink lands where the cursor was before the eye closed, so the click itself is not displaced.

**Default aim mode: `prism`.** The user's benchmarks do not rank prism and even (4.05 s and 4.21 s); the user kept using prism and said aiming got better. Losers: joystick, relative balanced. `--keep-aligned` stays a trial option ("ok", no more said).

**Wink signal for held winks, two candidates on the same data** (calibration 231922 with held winks; calibration 000009; seven live sessions, 636 s active and trusted, unlabelled):
- A, left score minus right score (as before): held 0.5 s, weakest deliberate left 0.33 and right 0.13; strongest unintended in 231922 0.06 and 0.04, in 000009 0.11 and 0.10.
- B, the same difference measured as a rise above its median of the last 3 s: weakest deliberate 0.00 (left) and 0.06 (right), and a wink of the other eye raises it to 0.12 and 0.30. The trials follow each other within 4 s, so the median contains the winks. Loser in this form.
- Winner: A. Its weakness: live, the eyes score unevenly for seconds at ordinary head poses (right minus left about 0.13 with the head a little turned or tilted back, own-eye score unchanged from before). The 45 s "natural" step did not show that. Calibration has a new 25 s step for it (nose to each corner, lean back).
- Rule "not a wink if both eyes score 0.5 or more": rejected. In this user's right winks the left eye stays at 0.47 to 0.56.

**Held-wink click, as built**
- A wink counts after it has been held 0.5 s (`WINK_HOLD_S`). A tick sounds; letting go clicks, at the place the cursor had 0.15 s before the eye began to close.
- Kept on until the grab limit, it grabs (low tone); the next held wink drops. The limit is 0.5 s plus twice the user's slowest time to open the eye after the tick, at least 1.0 s and at most 2.5 s after the tick (default 1.5 s from the start). Calibration measures it: the wink steps now say "close and keep closed, open at the tick", tick 0.9 s after the cue, also shown on screen ("OPEN your eye now"). The doubling and the two bounds are choices, not measurements.
- Double click: a second held wink that begins within 1.0 s after a click, on the same spot (30 px), is sent as a double click of its own (two clicks), because two held winks cannot fit into the system's double-click time. Elsewhere, or later, it is an ordinary click. Both values are starting values. Known cost: clicking the same button again within a second sends three clicks. The user is asked whether to keep this.
- Calibration switches on only gestures it found reliable; a right wink that is not stays off even when the left one is used.
- A gesture is dropped while it is being held if the head moves more than 3 degrees (deliberate held winks: 0.1 to 2.4 degrees), or if no frame arrives for more than 0.25 s.
- Departs from the brief (a short wink clicks; two quick winks double-click): the user chose the held wink because quick winks cannot be told from blinks for them.

**What the recordings say, none of it live**
- Calibration 231922 re-analysed with the new logic: thresholds 0.211 (left) and 0.101 (right), 0 false actions in the other segments; but 8 of 10 left and 2 of 10 right winks were held past 1.5 s (the user was told to hold until a second beep), so both come out "not usable" on that recording. A new calibration is needed.
- Seven live sessions replayed with those thresholds (859 s active, unlabelled: it is not known whether the user winked on purpose): left wink 0 clicks and 2 grabs (session 140049 at 54 s and 144 s, left eye closed 1.7 s and 3.1 s at the rest pose); right wink 10 right clicks. With the right threshold at 0.15: 2. The target is at most 1 accidental click in 10 minutes, so this user's right wink does not pass on this data; the left one depends on what those two closures were.
- Not measured: any held-wink click on the real mouse, the tick, drags, double clicks, 50 winks per eye, 30 minutes of reading.


## 2026-12-26: why the cursor slips off targets: the gain lurches; two landing candidates

User: aiming "is not as efficient as it should", asked what is left to improve with the head alone. No new recording; everything below is from the recordings already in `reports/` and `m0/out/`.

**The two dwell benchmarks rebuilt from their frame logs.** The targets follow from the seed, so the trials can be replayed on the logged cursor. The rebuild reproduces every trial: prism (benchmark 014905 with session 014526) 38 of 38 targets and entry counts, time to select within 0.09 s; even (015227 with 014930) 32 of 32, within 0.07 s (one trial was voided before the frame log began). This answers "whether the target exits come from blinks", which the entry of the first prism trial left unmeasured.

Exits from a target before the 0.6 s dwell completed:

| | prism (40 exits, 38 trials) | even (35 exits, 32 trials) |
|---|---|---|
| passed straight through, inside under 0.25 s | 31 | 22 |
| left with the head nearly still (under 2 deg/s) | 6 | 6 |
| left with the head moving | 2 | 6 |
| a blink within 0.35 s before | 1 | 1 |

- Time lost after the first entry, beyond the dwell itself: median 0.81 s (prism) and 0.78 s (even); 66% and 62% of the trials lost some. The last 100 px before the first entry took 0.81 s and 0.91 s of the 2.14 s and 2.31 s.
- So blinks are not what makes the user lose targets in these runs. The blink nudge is real (31 px in the one live example) but rare here.
- The pass-throughs, prism, replayed through the real `PrismAim` (33 entries; the replayed steps correlate 0.90 with the logged ones): 0.2 s before the entry the head moved 2.1 deg/s, gain share 0.26, cursor 46 px/s; at the entry 8.5 deg/s, gain share 0.86, cursor 681 px/s; 0.1 s later 5.3 deg/s. Gain share was 0.6 or more in 88% of them. The cursor went a median 52 px past the centre (target radius 20 px) and was back inside after 0.77 s.
- Cause: between 2 and 10 deg/s the prism gain rises fourfold, so the cursor speed rises with about the square of the head speed (3 deg/s gives 66 px/s, 8 deg/s gives 416 px/s). A small quick correction of about a degree gets nearly the full gain at once. The same asymmetry is what leaves the cursor off after a blink (jump out at high gain, way back at low gain).
- Not the cause: the filter. The cursor follows the head angle with a delay of 10 to 25 ms in replay (0 to 20 ms with a ten times higher beta), and the cursor travel with the head still is the same for every candidate. Camera delay before the frame arrives: not measured.

**Blink shift, where it comes from.** `m0/out/wink.npz` is the only recording with landmarks. The head rotation was fitted again on landmarks that lids, brows and jaw should not move (Kabsch against the rest pose, x and y in pixels), and compared with the matrix angles over the cued blinks found (11):
- pitch change at a blink, median: matrix 0.22 deg; all 478 landmarks 0.14; nose, eye corners and face sides 0.36; nose bridge and eye corners 1.21; sides, nose tip and outer corners 0.55. Frame-to-frame noise at rest is the same for all (0.015 to 0.018 deg median).
- No rigid subset removes it, and two make it worse: the shift is in the landmarks the network puts out, not in the fit. Rejected: own pose fit on rigid landmarks. (For raised eyebrows the same subsets cut the pitch change from 3.87 to 1.2 to 1.5 deg median; the measured subtraction already handles that.)
- The agent had told the user it would subtract the blink shift like the eyebrow shift. That was already rejected (entry of the first prism trial: the sign differs between recordings) and was not tried again.
- Limits: one recording, one head pose, blinks of 0.22 deg where the live example was 0.86 deg.

**Landing candidates, built behind `--landing` (prism only), default unchanged ("now")**
- `sustained`: the gain may rise from slow to full no faster than over 0.5 s of fast movement; it falls at once.
- `distance`: the gain stays slow for the first degree of a movement and reaches full at 3 degrees; a movement ends when the head is slower than 2 deg/s.
- In both, what the slow start holds back goes into the prism offset and is given back while the head is fast, so long movements lose little.

Replay on the same recorded head movement. It shows what each mapping does with the movements the user made under the old one, not what the user would do with it; three replay predictions have failed live before.

| candidate | the 33 lurches: cursor travel in 0.25 s, median px | top speed, median px/s | 39 long approaches: distance covered against now, median / lowest tenth | cursor left after a cued blink, median px (4, 3 and 17 blinks) |
|---|---|---|---|---|
| now | 101 | 1097 | 1.00 / 1.00 | 10.7, 6.8, 2.5 |
| wide (full gain at 20 deg/s) | 68 | 682 | 0.73 / 0.60 | 5.2, 5.1, 2.5 |
| sustained 0.2 s | 100 | 928 | 0.98 / 0.88 | 8.2, 6.7, 2.5 |
| sustained 0.3 s | 86 | 910 | 0.93 / 0.73 | 6.9, 6.0, 2.5 |
| sustained 0.5 s | 69 | 654 | 0.83 / 0.62 | 4.8, 5.3, 2.5 |
| distance 0.5 to 2 deg | 84 | 903 | 0.99 / 0.87 | 2.6, 3.8, 2.5 |
| distance 1 to 3 deg | 56 | 575 | 0.96 / 0.66 | 2.6, 3.8, 2.5 |

- Blink columns: the two calibration recordings (4 and 3 usable blinks) and the M0 recording (17). On the 17 no candidate changes anything (median 2.5 px, p90 6.6 px for all): those blinks shift the angle by about 0.2 deg and never leave the slow gain. So: less left over on 7 blinks, no change on 17.
- Where the cursor was before a lurch (logged, not replayed): 0.2 s before the entry a median 63 px from the centre (23 of 33 within 100 px, 1 beyond 200 px); 0.5 s before, 69 px. Logged cursor speed 56 px/s in the 0.1 to 0.3 s before and 478 px/s at the entry. So most are a correction of about 60 px that went about 115 px. The entries were picked for being short, so part of the speed jump is by selection. With `distance` the same 63 px needs about 2.5 deg of head movement, where the lurch did it in about 1.5: the user may fall short instead.
- The earlier dwell runs with the relative mode gave 3.69 s and 5.58 s on different days, code and seeds, so the run-to-run spread is not known. The user script repeats `now` at the end for that.
- Side effect of both candidates: the slow start of every movement puts the cursor further behind the head, and at the 4 deg limit the cursor follows one to one, which is a lurch of its own. Replayed on three live sessions, the cursor is behind the head by a median 0.5 to 0.7 deg now, 0.8 to 1.5 deg with `distance` and 1.6 to 2.2 deg with `sustained`; at the limit in 0 to 0.9% of frames now, 0 to 2.5% with `distance`, 3.6 to 9.5% with `sustained`. A test caught it: after a fast 10 deg movement `sustained` gave a following 1.5 deg correction the full gain. `sustained` is therefore the weaker candidate before any live trial.
- `_share` and `_run` are cleared when the head stands still (inside the dead band) and on a hold, so a movement after a gesture starts fine.
- Rejected without building a switch: wide (pays most on long movements for the same effect), sustained 0.2 and 0.3 s, distance 0.5 to 2 deg (little effect on the lurches).
- To the user: sustained 0.5 s and distance 1 to 3 deg, each against "now" on the seed-7 benchmark. Nothing here is confirmed with a camera. No default changes before the user has tried them.
- Not looked at yet: the 6 exits per run with the head nearly still; drift over time; the head tilted back.

## 2026-12-27: landing candidates, user's benchmark; where head and cursor separate

User ran seed 7, 40 targets, dwell selection, in this order: now, distance, sustained, now again; then 2.4 minutes of free use with `--landing distance` ("feels norm"). All four runs rebuilt from their frame logs (targets 40/40 each; entries 40, 39, 40, 40 of 40).

| run | select median s | p90 s | entries per target | exits before the dwell ended | of those straight through | last 100 px to first entry, median s |
|---|---|---|---|---|---|---|
| now | 3.26 | 4.67 | 1.62 | 25 | 20 | 0.86 |
| distance | 3.01 | 4.10 | 1.43 | 16 (39 trials) | 13 | 0.90 |
| sustained | 3.15 | 4.45 | 1.77 | 31 | 28 | 0.79 |
| now again | 3.41 | 5.79 | 1.90 | 36 | 28 | 0.85 |

- Paired by target: distance minus now, median -0.21 s (faster on 22 of 38); sustained minus now -0.10 s (21 of 40); now again minus now +0.46 s (14 of 39 faster). The two `now` runs differ by more than distance differs from the first, so the time difference is not established. `distance` is the best of the four on every measure, once, in a fixed order.
- "Falls short" does not show: the last 100 px took 0.90 s with distance against 0.86 and 0.85 s. The user reported no such feeling.
- `sustained` sits inside the spread of the two `now` runs, with more straight-through exits than the first: loser. The switch stays for now; no default change yet (5 minutes of use asked, 2.4 given).
- `now again` is not a clean repeat: an edge moved the relation by 21 deg at 27 s, and at 74 s the app paused by itself for 8 s. Both blink scores had stood at 0.51 to 0.58 for over 2 s with the head still (a closed eye in the same run reads about 0.76), which the eyes-closed pause (0.5) takes for closed eyes. Trials before the pause 3.04 s median (13), after 3.61 s (27). Known cause, not fixed, threshold not touched.
- Against 2026-12-26 (prism, 4.05 s): all four are faster; practice and conditions are not separated from anything else.

**User: "watching directly in camera and mouse is way off (after mouse lost track)". Checked on the free run (session 041657):**

- The relation between head angle and cursor stood within 17.0 to 19.5 deg (x) for the first 60 s of use.
- 85.9 s: yaw passed 40 deg (second screen), state "face lost" for 0.9 s. The head came back 10 deg before control resumed, and aiming restarted where the cursor stood: relation 17.5 to 27.5 deg. This is the "lost track" the user means (cause 4 of 2026-12-26).
- 88.9 to 90.5 s: the user's own correction, looking down against the bottom edge (pitch to 32 deg): y relation moved by 17 deg. At 90.6 s the face was not found for two frames at that pitch and yaw came back 21 deg different, a restart: x relation 27 to 5 deg. More edge episodes followed (13% of active frames at an edge).
- No restart inside normal tracking (0 steps over 20 deg or gaps over 0.25 s among face frames).
- Without edges and gaps the relation holds: benchmark `now`, 21.4 to 27.6 deg x over 160 s (prism's lag is 4 deg each way).
- The relation is whatever head pose and cursor position were at switch-on: facing the camera (yaw 0) meant x = 1590, 920, 1150, 1200 and 1100 px in the five runs.
- Replay of the free run through the real Controller with `--keep-aligned` (open loop): relation spread 5.4 / 5.9 deg (x / y) against 20.2 / 16.4 recorded; the replayed cursor is at an edge in 26% of frames against 13%.
- Limits: a fixed relation cannot reach all of the second screen (3840 px is 60 deg of yaw, tracking is trusted to 40). The app has no independent knowledge of where the user looks before the gaze stage; the user's idea of correcting at known positions is what a fixed relation does, and Ctrl+Alt+C sets it (cursor to the middle of the main screen, current pose becomes that point).
- Next: the user tries `run --landing distance --keep-aligned`. If a fixed relation is right but too rigid (touchpad use and pause still start a new relation), the second candidate is a soft version: the difference is paid back during fast movement instead of being dropped or held. Not built.

## 2026-12-27: keep-aligned trial failed: recentre was taken for the physical mouse

User, after `run --landing distance --keep-aligned` (session 062118, about 150 s active): "did it but not well, cursor is not coming".

- The session shows 13 switches to "physical mouse in use" with the reason "the cursor was N px from where this app put it" (N = 2250, 163, 688, 450, 699, 47, 24, 26, 30, 796, 126, 309, 1186) and one from Raw Input. That reason had not appeared in any earlier session. One came 2.3 s after switching on, where the script said to press Ctrl+Alt+C.
- Reading of the code: `_recentre` moved the cursor and forgot the place before the jump, so a position read that does not yet show the middle counts as the user's mouse. Each time control stopped for 0.8 s and aiming restarted, so the pose taken as "middle of the screen" was a later one.
- Not proven: the log did not record recentre presses, and the frame log of this session cannot be read (14 KB for 68 577 frames, broken compressed stream), so whether the read was late or the jump did not land is unknown. Neither can be tried by the agent (it would move the real cursor).
- Fix: recentre keeps the place before the jump as a known position, as every ordinary move does, so both cases stay in control; it is now logged as an event with the position read back straight after the jump, which will show which case it is. Test with an adapter whose reads lag.
- Frame log: now written to a second file and swapped in, under a lock. Cause of the broken file suspected (the write at shutdown meeting the periodic one, or the process ending mid-write), not proven.
- The trial therefore says nothing yet about a fixed relation. Also possible in "cursor is not coming": with a fixed relation the cursor waits at an edge until the head comes back all the way (the known price), and the head passed 40 deg of yaw six times in 150 s.

## 2026-12-28: README figure, history rewrite, first pre-release

- README figure `docs/img/benchmark-path.png`: a chart drawn from numbers (benchmark-head-20261227-040914 and its session frame log: cursor positions and target positions only). It is not a camera image or a screenshot, so the rule against writing images does not apply; the caption says what it is. A screen recording is still missing and can only come from the user.
- History rewritten with git-filter-repo: the prefix of the local project path removed from six evidence files in old commits. Checked: no match for the user name in any commit, tip tree hash unchanged (f2dd3db), 38 commits before and after, same author. Old hashes cited earlier in this file's git history no longer exist.
- Version 0.1.0a1, tag `v0.1.0a1`, GitHub pre-release with source only. No packaged build attached: the last one was built at M1 and has not been rebuilt or checked since.
