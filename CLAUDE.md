# Eye Mouse

Webcam mouse control: gaze picks the area, the head picks the pixel, a wink clicks.

At the start of every session read `docs/brief.md`, `docs/status.md` and this file.

## Commands

- Install: `uv sync` (Python 3.12, versions pinned in `pyproject.toml` and `uv.lock`)
- Tests: `uv run pytest` (fast) and `uv run pytest -m slow` (120 s no-network check)
- Lint and types: `uv run ruff check src tests`, `uv run ruff format src tests`, `uv run mypy`
- Run: `uv run eyemouse run [--aim prism|relative|joystick|absolute] [--landing now|sustained|distance] [--keep-aligned] [--eye-hold]` (the user runs it; it opens the camera and moves the mouse)
- Calibrate click gestures: `uv run eyemouse calibrate` (user only; saves `%APPDATA%\EyeMouse\profile.json`; `--from reports/<file>.npz --dry-run` re-analyses a recording and is safe for the agent)
- Benchmark: `uv run eyemouse benchmark --note "..."` (user only; never start `run` or `benchmark` from the agent's shell)
- Results the user produced are in `reports/` (session, calibration and benchmark files, numbers only)
- Packaged build: `.\packaging\build.ps1`, then `build\dist\eyemouse\eyemouse.exe selfcheck`
- M0 scripts in `m0/` are throwaway and kept only as a record

## Rules

- The design in `docs/brief.md` is settled. If a technical fact breaks it, stop and tell the user with evidence.
- Do not upgrade `mediapipe` past 0.10.21 without re-running the network check: newer wheels contain telemetry (see `docs/decisions.md`).
- Never write images or video to disk. Logs are numeric only.
- Camera features are tested by the user, not by the agent. Never say one works until the user confirms.
- Never invent, estimate or round up a result. Unmeasured means "not measured".
- Automated tests use a fake OS adapter and never move or click the real mouse.
- Fix the cause before changing a threshold. Do not hide problems with more smoothing.
- Small commits. No push, public repository, package or release without asking.
- Minor decisions go in `docs/decisions.md`; ask the user only when the answer changes what users experience.
- Stop at the end of each milestone and wait for the user.
