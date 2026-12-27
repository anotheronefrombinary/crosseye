## What and why

<!-- What does this change, and what problem does it solve? -->

## How it was checked

- [ ] `uv run ruff check src tests` and `uv run ruff format src tests`
- [ ] `uv run mypy`
- [ ] `uv run pytest`
- [ ] Tried live with a camera (say what you did and what happened), or: not applicable

## Rules

- [ ] No network access at runtime, no images or video written to disk
- [ ] Tests do not move or click the real mouse
- [ ] Any number I claim was measured and is recorded in `docs/decisions.md`
