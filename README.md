# Eye Mouse (working name)

Control the mouse with a laptop webcam. The goal: gaze picks the area, the head picks the pixel, a wink clicks.

**Status: early and experimental.** Windows only so far. Not a medical device.

What exists today:

- Head aiming works and has been used live by one person on one machine.
- Clicking by a held wink is built but not yet confirmed live.
- Gaze is not built. Whether it is feasible with a plain webcam is still an open test.
- No installer and no release.

The measured results, including the failures, are in [`docs/decisions.md`](docs/decisions.md) and [`docs/status.md`](docs/status.md). The design brief is [`docs/brief.md`](docs/brief.md).

## Privacy

- All processing happens on the device. No accounts, no telemetry, no network access at runtime; a test fails if the running pipeline opens a connection.
- No video or images are ever written to disk. The opt-in log holds numbers only (angles and blink scores).

## Run from source

Needs Windows, Python 3.12 and [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run eyemouse run
```

It starts paused. Ctrl+Alt+C recentres; the other keys are listed at start-up. Moving the physical mouse or touchpad always takes over.

Tests: `uv run pytest`. They use a fake OS adapter and never move the real mouse.

## Licence

MIT, see [`LICENSE`](LICENSE). The bundled face model (`src/eyemouse/assets/face_landmarker.task`) is Google's MediaPipe Face Landmarker, distributed under the Apache License 2.0.
