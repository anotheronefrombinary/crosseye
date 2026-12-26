"""Command line: eyemouse run | benchmark | selfcheck | watchdog-test."""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import os
import sys
import time
from pathlib import Path

from eyemouse.config import CLICK_SOURCES, PRISM_LANDINGS, RELATIVE_PROFILES, Config
from eyemouse.profile import apply_profile, load_profile


def _config(args: argparse.Namespace) -> Config:
    cfg = Config()
    aim = dataclasses.replace(
        cfg.aim,
        mode=args.aim,
        invert_x=args.invert_x,
        invert_y=args.invert_y,
        relative=RELATIVE_PROFILES[args.profile],
        prism=PRISM_LANDINGS[args.landing],
        keep_aligned=args.keep_aligned,
        eye_hold_on=0.15 if args.eye_hold else 0.0,
    )
    cam = dataclasses.replace(cfg.camera, index=args.camera)
    cfg = dataclasses.replace(cfg, aim=aim, camera=cam, sounds=not args.quiet)
    if not args.no_profile:
        cfg = apply_profile(cfg, load_profile())  # the user's calibrated gestures, if any
    click = cfg.click
    if args.left_click:
        click = dataclasses.replace(click, left=args.left_click)
    if args.right_click:
        click = dataclasses.replace(click, right=args.right_click)
    return dataclasses.replace(cfg, click=click)


_WORDS = {
    "none": "off",
    "wink_left": "wink your left eye (short = click, twice = double click, long = drag)",
    "wink_right": "wink your right eye",
    "mouth": "open your mouth",
    "brow": "raise your eyebrows",
    "dwell": "hold the cursor still for 1 second",
}


def _describe(source: str) -> str:
    return _WORDS.get(source, source)


def cmd_run(args: argparse.Namespace) -> int:
    from eyemouse.runtime import Runtime

    cfg = _config(args)
    rt = Runtime(cfg)
    rt.debug = args.debug
    if args.log:
        rt.session_log = Path("reports")
    print(
        "Eye Mouse (head mouse and clicks, milestone 2). Starts PAUSED.\n"
        "  Ctrl+Alt+P            pause / resume\n"
        "  both eyes closed 2 s  pause / resume, hands-free\n"
        "  Ctrl+Alt+C            recentre\n"
        "  Ctrl+Alt+K            left click at the cursor\n"
        f"  left click            {_describe(cfg.click.left)}\n"
        f"  right click           {_describe(cfg.click.right)}\n"
        "  Ctrl+C in this window quits\n"
        "Moving the physical mouse or touchpad always takes over."
    )
    with contextlib.suppress(KeyboardInterrupt):
        rt.run(args.seconds)
    print(json.dumps(rt.stats(), indent=2))
    if args.log:
        print(f"Session saved (numbers only): {rt.write_session()}")
    return 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    from eyemouse.calibrate import cmd_calibrate as run

    cfg = Config()
    return run(args, dataclasses.replace(cfg, camera=dataclasses.replace(cfg.camera, index=args.camera)))


def cmd_selfcheck(_args: argparse.Namespace) -> int:
    """No camera and no mouse: proves the model and libraries load. Used to test packaged builds."""
    import cv2
    import mediapipe
    import numpy as np

    from eyemouse.tracking import FaceTracker, model_path

    tracker = FaceTracker()
    sample = tracker.process(np.zeros((480, 640, 3), np.uint8), 0.0)
    tracker.close()
    print(json.dumps({
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "mediapipe": mediapipe.__version__,
        "opencv": cv2.__version__,
        "numpy": np.__version__,
        "model": str(model_path()),
        "blank_frame_face_found": sample.face,
    }, indent=2))  # fmt: skip
    print("SELFCHECK OK")
    return 0


def cmd_watchdog(args: argparse.Namespace) -> int:
    from eyemouse.watchdog import run_watchdog

    return run_watchdog(args.timeout)


def cmd_watchdog_test(args: argparse.Namespace) -> int:
    """Holds the REAL left button, then crashes or hangs. The watchdog must release it."""
    from eyemouse.core.types import Button
    from eyemouse.platform.windows import WindowsAdapter
    from eyemouse.watchdog import WatchdogClient

    adapter = WindowsAdapter()
    wd = WatchdogClient(Config().safety.watchdog_timeout_s)
    print("Put the mouse pointer over text in a document (for example Notepad).")
    for n in range(5, 0, -1):
        print(f"  holding the left button down in {n}...")
        time.sleep(1)
    adapter.button(Button.LEFT, True)
    wd.buttons(frozenset({Button.LEFT}))
    print("LEFT BUTTON IS HELD. Move the physical mouse: text gets selected.")
    for _ in range(4):
        wd.heartbeat()
        time.sleep(1)
    if args.hang:
        print("Now this process stops responding (no heartbeats). The button must release within 2 s.")
        time.sleep(6)
        print("Done. If selection stopped while this window was silent, the watchdog works.")
        os._exit(0)
    print("Now this process kills itself. The button must release at once.")
    sys.stdout.flush()
    os._exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(prog="eyemouse")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--aim", choices=["relative", "prism", "joystick", "absolute"], default="prism")
        p.add_argument(
            "--profile",
            choices=sorted(RELATIVE_PROFILES),
            default="balanced",
            help="how quickly the relative mode speeds up with head speed",
        )
        p.add_argument(
            "--landing",
            choices=sorted(PRISM_LANDINGS),
            default="now",
            help="prism only, trial: when the cursor may go fast. now = as soon as the head does; "
            "sustained = only after the head has been fast for half a second; distance = only "
            "after the first degree of a movement",
        )
        p.add_argument(
            "--keep-aligned",
            action="store_true",
            help="prism only, trial: the same head angle always means the same place on the "
            "screen, also after a screen edge or a moment without the face",
        )
        p.add_argument(
            "--eye-hold",
            action="store_true",
            help="trial: hold the cursor while an eye closes (off by default: it stalled the cursor)",
        )
        p.add_argument("--left-click", choices=CLICK_SOURCES, help="what makes a left click")
        p.add_argument("--right-click", choices=CLICK_SOURCES, help="what makes a right click")
        p.add_argument("--no-profile", action="store_true", help="ignore the saved calibration")
        p.add_argument(
            "--log",
            action="store_true",
            help="keep a file in reports/ with state changes, click positions and timing (no images)",
        )
        p.add_argument("--camera", type=int, default=0)
        p.add_argument("--invert-x", action="store_true")
        p.add_argument("--invert-y", action="store_true")
        p.add_argument("--quiet", action="store_true", help="no sounds")

    p = sub.add_parser("run", help="control the mouse with your head")
    common(p)
    p.add_argument("--seconds", type=float, default=None)
    p.add_argument("--debug", action="store_true", help="print head angles and blink scores twice a second")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("benchmark", help="measure target selection and save a report")
    common(p)
    p.add_argument("--mode", choices=["head"], default="head")
    p.add_argument("--seed", type=int, help="same number = same targets, to compare two settings")
    p.add_argument("--targets", type=int, default=100)
    p.add_argument("--note", default="", help="lighting, glasses, distance: free text for the report")
    p.set_defaults(fn=None)

    p = sub.add_parser(
        "calibrate", help="measure your blinks, held winks and other gestures (about 5 minutes)"
    )
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--dry-run", action="store_true", help="show the result without saving it")
    p.add_argument("--from", dest="from_file", metavar="FILE", help="re-use a recording in reports/ (.npz)")
    p.set_defaults(fn=cmd_calibrate)

    p = sub.add_parser("selfcheck", help="check that the model and libraries load (no camera, no mouse)")
    p.set_defaults(fn=cmd_selfcheck)

    p = sub.add_parser("watchdog")  # internal
    p.add_argument("--timeout", type=float, default=1.5)
    p.set_defaults(fn=cmd_watchdog)

    p = sub.add_parser(
        "watchdog-test", help="hold the real left button, then crash; the watchdog must release it"
    )
    p.add_argument("--hang", action="store_true", help="stop responding instead of crashing")
    p.set_defaults(fn=cmd_watchdog_test)

    args = ap.parse_args()
    if args.cmd == "benchmark":
        from eyemouse.benchmark import cmd_benchmark

        return cmd_benchmark(args, _config(args))
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
