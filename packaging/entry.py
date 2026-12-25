"""Entry point for the packaged build."""

import multiprocessing

from eyemouse.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
