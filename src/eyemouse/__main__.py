"""Command line: eyemouse run | benchmark | selfcheck | watchdog-test."""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import os
import sys
import time

from eyemouse.config import RELATIVE_PROFILES, Config


def _config(args: argparse.Namespace) -> Config:
    cfg = Config()
    aim = dataclasses.replace(
        cfg.aim,
        mode=args.aim,
        invert_x=args.invert_x,
        invert_y=args.invert_y,
        relative=RELATIVE_PROFILES[args.profile],
    )
    cam = dataclasses.replace(cfg.camera, index=args.camera)
    return dataclasses.replace(cfg, aim=aim, camera=cam, sounds=not args.quiet)


def cmd_run(args: argparse.Namespace) -> int:
    from eyemouse.runtime import Runtime

    rt = Runtime(_config(args))
    rt.debug = args.debug
    print(
        "Eye Mouse (head mouse, milestone 1). Starts PAUSED.\n"
        "  Ctrl+Alt+P            pause / resume\n"
        "  both eyes closed 2 s  pause / resume, hands-free\n"
        "  Ctrl+Alt+C            recentre\n"
        "  Ctrl+C in this window quits\n"
        "Moving the physical mouse or touchpad always takes over."
    )
    with contextlib.suppress(KeyboardInterrupt):
        rt.run(args.seconds)
    print(json.dumps(rt.stats(), indent=2))
    return 0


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
        p.add_argument("--aim", choices=["relative", "joystick", "absolute"], default="relative")
        p.add_argument(
            "--profile",
            choices=sorted(RELATIVE_PROFILES),
            default="balanced",
            help="how quickly the relative mode speeds up with head speed",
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
    p.add_argument("--targets", type=int, default=100)
    p.add_argument("--note", default="", help="lighting, glasses, distance: free text for the report")
    p.set_defaults(fn=None)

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
