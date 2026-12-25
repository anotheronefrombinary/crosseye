# Build Eye Mouse

You are the lead engineer on **Eye Mouse** (working name), an open source desktop app that controls the mouse using only a laptop's built-in webcam. The user looks at a target, nudges their head to aim, and winks to click.

The design below is settled. Do not re-open it or run a new brainstorming session. Start by writing an implementation plan, show it to me, and wait for my approval before writing product code. If you find a technical fact that breaks part of the design, stop and tell me, with your evidence and a proposed alternative.

## 1. Why this exists

Users: people who cannot use a mouse comfortably, and developers who want hands-free pointing.

Head-controlled mice and webcam gaze demos already exist. Eye Mouse must be better at four things:

1. Easy to install and set up.
2. Eyes and head working together, not one or the other.
3. Winks that click reliably and do not fire by accident.
4. Accuracy numbers that are measured and published honestly.

**It has failed if** it demos well but someone cannot use it for 15 minutes to browse the web, or if it clicks things the user did not intend.

## 2. The constraint that shapes everything

Webcam gaze is wrong by roughly 2-5 cm on screen. Filtering reduces shake but does not remove this error. Never design a feature that needs gaze alone to hit a small target. Gaze picks the area; the head picks the pixel.

## 3. How it behaves

### Pointing
- **Gaze jump:** when gaze settles in a place farther from the cursor than the measured gaze error, the cursor jumps there. Derive the jump distance from the user's calibration error. Require a short, stable fixation so that glances do not move the cursor.
- **Head aim:** small head rotations move the cursor relatively, with a dead zone and an acceleration curve. Slow movement must allow pixel-level control.
- **No fighting:** block gaze jumps while the head is aiming and for a short period after. The eyes counter-rotate while the head turns, and gaze estimates drift with head pose, so this lock is essential.
- **Head-only mode:** the app must remain fully usable with gaze turned off.
- **Recentre:** give the user a way to reset the neutral head position.

### Clicking
| Action | Input |
|---|---|
| Left click | Left eye wink |
| Right click | Right eye wink |
| Double click | Two quick left winks |
| Drag | Long left wink to grab, another left wink to drop |
| Scroll | Scroll mode, toggled by a configurable gesture; head tilt controls speed |

- Left and right always mean the **user's own** eyes. Webcam mirroring makes this easy to get backwards. Test it explicitly.
- Ignore normal two-eye blinks completely.
- Closing one eye partly closes the other. Use the difference between the eyes, thresholds calibrated per user, hysteresis, a minimum hold (start at 250 ms) and a cooldown.
- **Click where the user was aiming.** Keep a short cursor history. At wink onset, freeze the cursor, then click at the position from just before the eye began to close, not where the cursor was when the wink was confirmed.
- Resolve single, double and long winks with one explicit state machine:
  - Send a single click as soon as a valid short wink ends. Do not wait to see whether a second wink follows.
  - If a second left wink ends within the system double-click time, send the second click at the **same position** as the first, so the OS recognises a double click.
  - A wink held past the long-wink threshold (start at 800 ms) becomes a drag and must not also send a click.
- Many people cannot wink each eye separately. Provide alternatives in v1: dwell click, a mouth or eyebrow gesture, and a keyboard key. Every action can be remapped.

### Safety and control
- The app starts paused and never clicks before the user turns it on.
- A global hotkey pauses and resumes at any time. There must also be a hands-free way to do both: a deliberate gesture that is hard to trigger by accident, such as holding both eyes closed for 2 seconds, with a sound to confirm. While paused, only this gesture is active.
- The physical mouse always wins: when it moves, suspend control, then resume after a short idle period. Do not mistake the app's own injected movement for the physical mouse.
- If the face is lost, tracking confidence drops or the camera disconnects: stop moving, do not click, and release any held button.
- A crashed process cannot clean up after itself. Use a small separate watchdog process that releases held buttons if the main process dies or stops responding. Test it by killing the main process during a drag.
- Show a small, always-visible state indicator: active, paused, face lost, scroll or drag.
- Give visual and optional sound feedback for each click.

### Calibration
- Camera check first: face visible, enough light, distance, frame rate.
- 9 points for gaze, then separate validation points that were **not** used for fitting. Report the error from the validation points only.
- Then a wink calibration: normal blinks, left winks, right winks.
- It must be possible to complete hands-free. Advance automatically; never require a click.
- Discard samples taken during blinks or fast eye movement. Detect poor calibration and explain in plain words what to fix.
- Save profiles locally. Offer a quick top-up calibration when accuracy drifts.

## 4. Privacy

- All processing happens on the device. No accounts, no telemetry, and no network access at runtime.
- Never write video or images to disk. Bundle the model file with the app.
- Add a test that fails if the running pipeline opens a network connection. Check whether any dependency sends usage data; if it does, disable it or tell me.
- An opt-in debug recording may store numeric landmarks and blink scores only. Explain clearly what it contains.

## 5. Technology

- Python, in the newest version that all key dependencies support
- MediaPipe Face Landmarker (landmarks, iris, blendshapes, face transformation matrix)
- OpenCV for capture, NumPy for maths, PySide6 for the interface
- MIT license

Check current documentation for every library before using it. Do not rely on memory for APIs, versions or supported Python versions. Pin the versions.

**Platform:** detect the OS of this machine and build that adapter first. Windows is the main target; if this machine is a Mac, build the macOS adapter first and tell me. Keep all OS-specific code behind one interface so that other systems can be added.

Handle these known problems:
- **Windows:** per-monitor DPI scaling, coordinates across multiple displays, and the fact that a normal process cannot control windows running as administrator. Detect the last case and tell the user; do not try to bypass it.
- **macOS:** Camera and Accessibility permissions, with clear guidance when they are missing.
- **Cameras:** frame rate dropping in low light, wrong default camera, camera in use by another app.
- v1 may support gaze on one chosen display only. State this clearly in the README.

## 6. Architecture

```
camera -> face tracking -> features -> gaze estimate ----\
                                    -> head pose ---------> pointer fusion -> smoothing -> OS adapter
                                    -> wink detection -> click state machine --------------/
```

- Capture keeps only the newest frame. Never build up a queue of old frames.
- Processing runs off the interface thread.
- Gaze estimation, fusion, filters, wink detection and click logic are pure modules. They take timestamped data and have no camera, screen or OS dependency. Inject the clock.
- Use timestamps, never frame counts, so behaviour is the same at 15, 30 or 60 fps.
- Start gaze with a simple regularised regression on eye and head features. Put it behind an interface. Use a heavier model only if measurements show that it is better on this hardware, and check its license and its weights' license first.
- Use a One Euro filter or something measurably better. Reset filters after a gaze jump so the cursor does not glide.
- Keep all tunable values in one typed, documented configuration.

## 7. Targets

These are goals to measure, not claims to make. Report the number of trials with every result, and fix the test protocol before looking at results. Use at least 100 target selections per mode, 50 intentional winks per eye and 30 minutes of normal reading. Randomise target positions and mode order. Convert pixels to centimetres using the real screen size, confirmed by the user. Sizes in px mean logical pixels at 100% scaling; also report the physical size.

| Measure | Target |
|---|---|
| Gaze error on validation points | median 3 cm or less, 90th percentile 5 cm or less |
| Hitting a 32 px target with eyes, head and wink | 95% or more |
| Intentional winks detected | 95% or more |
| Accidental clicks during normal reading | 1 or fewer per 10 minutes |
| Processing time, frame received to cursor moved | 95th percentile 50 ms or less |
| Continuous use | 30 minutes with no crash or memory growth |

Build a `benchmark` command that measures these and saves a report with the laptop model, camera, lighting, distance and whether the user wears glasses. Compare three modes on the same task: head only, gaze only, and combined. If combined is not better than head only, tell me plainly.

**Never invent, estimate or round up a result.** If something was not measured, write "not measured".

### Aim for the best result this hardware can give

The targets above are the minimum, not the finish line. For the three parts that decide whether this product is good - **gaze estimation, pointer feel, and wink detection** - do the following:

1. Research current methods first, including recent papers and open source projects. Summarise what is worth trying and why.
2. Build at least two serious candidates for each part and compare them on the same recorded numeric data and the same live test. Keep the winner and record the losers with their numbers in `docs/decisions.md`.
3. After reaching a target, find the largest remaining source of error and work on that. Continue until two well-reasoned attempts in a row give no meaningful improvement, then stop and show me the results.
4. Check improvements on data that was not used for tuning, so that you do not tune to one session or one person.
5. Tell me what now limits the result: camera, lighting, method or user. Say what it would take to go further.

Numbers are not enough for pointer feel. After each change to it, ask me to use it for 5 minutes and tell you what feels wrong.

Do not spend this effort on the rest of the app. There, simple and reliable is the goal.

## 8. Working order

Stop at the end of each milestone. Show me what works, what does not, and the exact steps to test it myself. Wait for my reply before continuing.

- **M0 - Feasibility test.** A small throwaway script with no mouse control. It decides whether the design holds on real hardware by measuring:
  1. Gaze error on validation points straight after a 9-point calibration.
  2. The same error after I move my head, lean back and return, and again 10 minutes later. Good error that disappears when I move is a failure.
  3. Whether left winks, right winks and normal blinks separate cleanly, 20 of each.
  4. Real frame rate and processing time, in good and poor light.

  Stop and discuss options with me if the 90th percentile gaze error is above 6 cm in test 1 or 2, or if winks and blinks overlap.
- **M1 - Head mouse.** Tested core, OS adapter, head aiming, pause hotkey, physical mouse priority and all fail-safe behaviour. Also produce a rough packaged build now and run it outside the development environment, because MediaPipe and its model file can be difficult to package.
- **M2 - Clicks.** Wink calibration, the click state machine, pre-wink click position, double click, drag and the alternatives to winking.
- **M3 - Gaze.** Full calibration, gaze jump and fusion with the head.
- **M4 - Usable app.** First-run setup, settings, state indicator, scroll and profiles.
- **M5 - Release.** Final benchmark, installer, CI and documentation. Before release, help me run a test with at least 5 other people, including glasses wearers and, if possible, people who cannot use a mouse comfortably. Results from one person do not show that it works for others.

## 9. Testing

- Write tests first for the pure modules. Use synthetic timestamped sequences.
- Required cases: normal blink, slow blink, left wink, right wink, partly closed second eye, double wink, long wink, face lost during a drag, frame drops, 15 vs 60 fps, mirrored camera, no movement while paused, and physical mouse taking over.
- Use a fake OS adapter in automated tests. Tests must never move or click the real mouse.
- **You cannot test this with your own eyes.** Anything that needs a face and a camera must be tested by me. Give me a short numbered script, tell me what to expect, and ask for the output. Do not say a camera feature works until I confirm it.
- Build the `benchmark` command in stages: head-only in M1, winks in M2, all three modes in M3.
- Before saying anything is done, run the tests, linter and type checker, and show the real output.

## 10. Open source quality

- README: what it does, a short demo placeholder, installation, first use, measured results, honest limits, privacy and troubleshooting.
- LICENSE, CONTRIBUTING, CHANGELOG, issue templates, architecture notes, and a guide to adding an OS adapter.
- Credit earlier work. Learn from projects such as Project Gameface, Tracky Mouse and PolyMouse, but do not copy code. PolyMouse is copyleft, so its code cannot go into this MIT project.
- List third-party licenses, including the model file.
- Do not describe it as a medical device or promise results for any condition.
- Check whether the name "Eye Mouse" is already in use and suggest alternatives if so.

## 11. Rules

- Do not build in v1: voice control, on-screen keyboard, cloud features, mobile, custom model training, or snapping to buttons. Leave room for button snapping and a zoom mode for people who cannot move their head; list both in the roadmap.
- This work will span many sessions. Keep a short `CLAUDE.md` with commands and rules, and `docs/status.md` with the current milestone, measured results, open problems and next step. Copy this brief to `docs/brief.md`. Read all three at the start of each session.
- Prefer simple code. Add a dependency only when it clearly earns its place.
- Make small commits with clear messages. Do not create a public repository, push, publish a package or release anything without asking me.
- When something fails, find the cause before changing thresholds. Do not hide a problem by adding more smoothing.
- Make minor decisions yourself and record them in `docs/decisions.md`. Ask me only when the answer changes what the user experiences.

## Start now

1. Inspect this machine: OS, Python, cameras, screen size and scaling.
2. Check the current state of the libraries above.
3. Write the plan, with M0 in full detail and later milestones in outline.
4. List the three biggest risks and how M0 tests them.
5. Show me the plan and wait for my approval.
