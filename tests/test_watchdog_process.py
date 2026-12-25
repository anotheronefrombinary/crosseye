"""The watchdog as a real separate process, with a fake release action (a file)."""

import os
import subprocess
import sys
import time

from eyemouse.watchdog import FAKE_ENV, watchdog_command

PARENT = r"""
import os, sys, time
from eyemouse.core.types import Button
from eyemouse.watchdog import WatchdogClient
wd = WatchdogClient(1.0)
wd.heartbeat()
wd.buttons(frozenset({Button.LEFT}))   # a drag is in progress
mode = sys.argv[1]
if mode == "kill":
    time.sleep(0.5)
    os._exit(1)                         # the main process dies without cleaning up
elif mode == "hang":
    time.sleep(4)                       # the main process stops responding
    os._exit(0)
else:
    for _ in range(6):
        time.sleep(0.4); wd.heartbeat()
    wd.close()                          # normal exit: main releases the button itself
"""


def run_parent(mode, tmp_path):
    out = tmp_path / "released.txt"
    env = dict(os.environ, **{FAKE_ENV: str(out)})
    subprocess.run([sys.executable, "-c", PARENT, mode], env=env, timeout=30)
    return out


def wait_for(path, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if path.exists() and path.read_text().strip():
            return path.read_text().split("\n")[0]
        time.sleep(0.05)
    return None


def test_button_released_when_main_process_is_killed_during_a_drag(tmp_path):
    out = run_parent("kill", tmp_path)
    assert wait_for(out, 3) == "release left"


def test_button_released_when_main_process_stops_responding(tmp_path):
    out = tmp_path / "released.txt"
    env = dict(os.environ, **{FAKE_ENV: str(out)})
    p = subprocess.Popen([sys.executable, "-c", PARENT, "hang"], env=env)
    try:
        assert wait_for(out, 3.5) == "release left"  # released while the parent is still alive
        assert p.poll() is None
    finally:
        p.wait(10)


def test_no_release_on_a_clean_shutdown(tmp_path):
    out = run_parent("clean", tmp_path)
    time.sleep(1.5)
    assert not out.exists()


def test_watchdog_command_runs_the_package():
    assert watchdog_command(1.5)[-3:] == ["watchdog", "--timeout", "1.5"]
