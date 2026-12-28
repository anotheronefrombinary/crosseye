# Eye Mouse

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-lightgrey.svg)
![Status: experimental](https://img.shields.io/badge/status-experimental-orange.svg)

Hands-free mouse control with an ordinary laptop webcam. The design: **gaze picks the area, the head picks the pixel, a wink clicks.** Everything runs on your own machine.

"Eye Mouse" is a working name; the repository is called `crosseye`.

![Cursor path of a recorded head-only run: 40 targets on a 1920x1200 screen](docs/img/benchmark-path.png)

*A plot, not a screenshot: the cursor path of one recorded head-only benchmark run (2026-12-27, 40 of 40 targets of 20 px radius, each selected by resting on it for 0.6 s, median 3.01 s per target, `--landing distance`). Drawn from the numeric session log by [`docs/img/benchmark_path.py`](docs/img/benchmark_path.py). One person, one laptop, one run. There is no screen recording yet.*

> **Experimental.** This is a work in progress, developed and tested by one person on one laptop. It is not a medical device and not yet a finished product.

## Where it stands

| Part | State |
|---|---|
| Head aiming | Works; used live. Still being tuned. |
| Pause, physical-mouse takeover, safety watchdog | Work; confirmed live. |
| Click by held wink | Built; not yet confirmed live. |
| Gaze (picking the area with the eyes) | Not built. Feasibility with a plain webcam is still an open test. |
| macOS, Linux | Not started. The OS layer is one small adapter, see [`docs/adding-an-os-adapter.md`](docs/adding-an-os-adapter.md). |
| Releases | One source-only pre-release, [`v0.1.0a1`](https://github.com/anotheronefrombinary/crosseye/releases). No installer. |

Every number this project claims was measured and is written down, failures included, in [`docs/decisions.md`](docs/decisions.md). What is unmeasured is called "not measured". The current state is in [`docs/status.md`](docs/status.md).

## Privacy

- All processing happens on the device. No accounts, no telemetry, no network access at runtime.
- An automated test fails if the running pipeline opens a network connection.
- Video and images are never written to disk. The optional log holds numbers only: head angles, blink scores, cursor positions.
- The face model is bundled; nothing is downloaded at runtime.
- MediaPipe is pinned to 0.10.21 on purpose: newer wheels contain telemetry (evidence in [`docs/decisions.md`](docs/decisions.md)).

## Quick start

Requirements: Windows 10 or 11, a webcam, Python 3.12 and [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/anotheronefrombinary/crosseye.git
cd crosseye
uv sync
uv run eyemouse selfcheck
uv run eyemouse run
```

`selfcheck` loads the model without touching the camera or the mouse. `run` starts **paused**.

| Control | Action |
|---|---|
| Ctrl+Alt+P | Pause / resume |
| Both eyes closed for 2 s | Pause / resume, hands-free |
| Ctrl+Alt+C | Recentre: cursor to the middle of the main screen |
| Ctrl+Alt+K | Left click at the cursor |
| Ctrl+C in the terminal | Quit |

Moving the physical mouse or touchpad always takes over. Windows running as administrator cannot be controlled by a normal process; the app detects this and tells you, and does not try to get around it.

Other commands:

```
uv run eyemouse calibrate     # measure your blinks and winks (about 5 minutes)
uv run eyemouse benchmark     # timed target selection, saves a numeric report
uv run eyemouse run --help    # aim modes and trial options
```

## How it works

1. **Capture.** Frames come from the webcam through OpenCV (Media Foundation).
2. **Tracking.** MediaPipe Face Landmarker gives 478 face landmarks, blink scores and a head pose per frame.
3. **Aiming.** Head yaw and pitch are filtered (One Euro filter) and turned into cursor movement. Slow head movement gives fine control, fast movement crosses the screen.
4. **Clicking.** A wink held for about half a second clicks; holding longer grabs for a drag. Ordinary blinks are ignored.
5. **Safety.** A separate watchdog process releases any held button if the app crashes or hangs.

The core (`src/eyemouse/core`) knows nothing about cameras, screens or the operating system, so it is tested without any of them.

## Project layout

```
src/eyemouse/core/       aiming, filters, gestures, clicks, state machine (pure logic)
src/eyemouse/platform/   OS adapters (Windows today)
src/eyemouse/            capture, tracking, runtime, calibration, benchmark, CLI
tests/                   unit tests with a fake OS adapter
docs/                    brief, decisions with measurements, status, research notes
m0/                      throwaway feasibility scripts, kept as a record
packaging/               PyInstaller build script
```

## Roadmap

- [x] **M0** Feasibility: frame rate, wink separability, network check
- [x] **M1** Head mouse
- [ ] **M2** Clicks (in progress)
- [ ] **M3** Gaze, behind a pass/fail feasibility test
- [ ] **M4** Usable app: settings, start-up, packaging
- [ ] **M5** First release

Out of scope for the first version: voice control, on-screen keyboard, cloud features, mobile, custom model training, snapping to buttons.

## Development

```
uv run pytest                  # fast tests
uv run pytest -m slow          # 120 s no-network check
uv run ruff check src tests
uv run ruff format src tests
uv run mypy
```

Automated tests use a fake OS adapter and never move or click the real mouse. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Contributing

Issues and pull requests are welcome, especially test reports from other cameras, faces, glasses and lighting. Please read [`CONTRIBUTING.md`](CONTRIBUTING.md) first. Security reports: [`SECURITY.md`](SECURITY.md).

## Licence and credits

MIT, see [`LICENSE`](LICENSE). Third-party components and their licences are listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

- Face tracking: [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) (Google, Apache 2.0)
- Smoothing: the One Euro filter (Casiez, Roussel and Vogel, 2012)
- The precision zone in head aiming follows the idea of PRISM (Frees, Kessler and Kay, 2007)
