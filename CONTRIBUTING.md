# Contributing

Thank you for looking. This project is young, so the most useful contributions right now are test reports and small, focused fixes.

## Ways to help

- **Try it and report.** Camera model, lighting, glasses, what worked and what did not. Use the bug report form.
- **Fix a bug.** Open an issue first if the change is larger than a few lines.
- **Add an OS adapter.** See [`docs/adding-an-os-adapter.md`](docs/adding-an-os-adapter.md).

## Setup

Windows, Python 3.12 and [uv](https://docs.astral.sh/uv/):

```
uv sync
uv run pytest
```

## Before you open a pull request

```
uv run ruff check src tests
uv run ruff format src tests
uv run mypy
uv run pytest
```

All four must pass. The CI workflow runs the same commands.

## Rules of this project

These are not style preferences; a pull request that breaks one will not be merged.

1. **No network at runtime.** No telemetry, no downloads, no accounts. Do not upgrade `mediapipe` past 0.10.21 without re-running the network check (`uv run pytest -m slow`).
2. **Never write images or video to disk.** Logs are numbers only.
3. **Tests never touch the real mouse.** Use the fake adapter in `tests/fakes.py`.
4. **No invented numbers.** A claim about accuracy, speed or feel needs a measurement, and the measurement goes into `docs/decisions.md`. What was not measured is written as "not measured".
5. **Find the cause before changing a threshold.** Do not hide a problem with more smoothing.
6. **Camera features are confirmed by a person with a camera**, not by a passing unit test. Say in the pull request what you tried live.
7. **No copyleft code.** The project is MIT. In particular, do not copy from PolyMouse.
8. **Do not bypass operating-system protections**, for example to control administrator windows.

## Commits and pull requests

- Small commits with a clear message that says what changed and why.
- One topic per pull request.
- New behaviour comes with a test. A bug fix comes with a test that failed before the fix.

## Licence

By contributing you agree that your contribution is licensed under the MIT licence of this project.
