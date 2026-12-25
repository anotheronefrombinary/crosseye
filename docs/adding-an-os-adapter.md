# Adding an OS adapter

All operating-system code sits behind `OSAdapter` in `src/eyemouse/platform/base.py`. The core never imports anything OS-specific.

1. Create `src/eyemouse/platform/<system>.py` with a class that implements every method of `OSAdapter`:
   - `displays()`: every display as a `Rect` in physical pixels, primary first.
   - `cursor_pos()` and `move_to(x, y)`: exact physical pixels in one coordinate space that spans all displays.
   - `button(button, down)`: press or release at the cursor.
   - `physical_mouse_activity()`: true if a real pointing device was used since the last call. It must never be true for the app's own input. If the system cannot tell, return false; the controller's cursor-position check still works.
   - `foreground_is_elevated()`: true if the window in front may not be controlled. Never try to get around it.
2. Add `add_hotkey(modifiers, key, callback)`, `start()`, `stop()`, `hotkey_errors` and `raw_input_ok`, as the runtime uses them (see `WindowsAdapter`).
3. Return your adapter from `make_adapter()` in `src/eyemouse/runtime.py`.
4. Give the watchdog a way to release a button on your system in `_release()` in `src/eyemouse/watchdog.py`.
5. Run the test suite: the core tests use a fake adapter and must pass unchanged.

macOS notes for whoever builds it: Camera and Accessibility permissions must be checked at start, with plain guidance when either is missing.
