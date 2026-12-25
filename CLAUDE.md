# Eye Mouse

Webcam mouse control: gaze picks the area, the head picks the pixel, a wink clicks.

At the start of every session read `docs/brief.md`, `docs/status.md` and this file.

## Commands

- Install: `uv sync` (Python 3.12, versions pinned in `pyproject.toml` and `uv.lock`)
- Network check: `uv run python m0/netcheck.py`
- M0 scripts (the user runs anything that opens the camera): `m0/camcheck.py`, `m0/gaze.py`, `m0/wink.py`, `m0/perf.py`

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
- Atlas (the user's global workflow) could not start here: its precondition check fails on this Windows shell. Work directly unless that is fixed.
