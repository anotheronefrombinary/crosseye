# Changelog

Notable changes. There is no release yet; everything below is on `main`.

## Unreleased

### Added
- Head aiming with four modes (`prism` default, `relative`, `joystick`, `absolute`), One Euro filtering and an eyebrow correction.
- Landing candidates for `prism` (`--landing sustained|distance`) and a trial option `--keep-aligned`.
- Click by held wink with double click and drag; dwell click; click hotkey.
- Gesture calibration and a seeded target-selection benchmark.
- Pause by hotkey or by closing both eyes; physical mouse takeover; administrator-window detection.
- Watchdog process that releases held buttons after a crash or hang.
- Test that fails if the pipeline opens a network connection.
- Opt-in numeric session log.

### Fixed
- Recentre was taken for physical mouse use.
- The frame log could be left unreadable by an interrupted write.

### Known problems
- Clicking by held wink is not confirmed live.
- A blink leaves the cursor slightly off.
- The eyes-closed pause can trigger with half-closed eyes.
- Head and cursor lose their relation at screen edges and when tracking is lost.
