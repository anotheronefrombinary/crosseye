"""The whole pipeline with a fake camera and a fake OS adapter. MediaPipe runs for real."""

import threading
import time

import psutil
import pytest

from eyemouse.config import Config
from eyemouse.core.types import State
from eyemouse.runtime import Runtime
from tests.fakes import FakeCamera, FakeInputAdapter, FakeWatchdog


def make_runtime():
    ad, wd = FakeInputAdapter(), FakeWatchdog()
    rt = Runtime(Config(sounds=False), log=lambda m: None, adapter=ad, camera=FakeCamera(), watchdog=wd)
    return rt, ad, wd


def test_pipeline_runs_stays_paused_and_never_touches_the_mouse():
    rt, ad, wd = make_runtime()
    rt.run(seconds=2.0)
    assert rt.controller.state is State.PAUSED
    assert ad.calls == []
    assert len(rt.latency_ms) > 20 and wd.beats > 20
    assert [h[1] for h in ad.hotkeys] == ["P", "C", "K"]


def test_pipeline_without_a_face_goes_to_face_lost_and_does_not_move():
    rt, ad, _ = make_runtime()
    rt.controller.request_toggle()
    rt.run(seconds=2.0)
    assert rt.controller.state is State.FACE_LOST
    assert ad.moves == []


@pytest.mark.slow
def test_running_pipeline_opens_no_network_connection():
    """Fails if anything in the pipeline talks to the network. Watches this process at OS level,
    because a native library would not go through Python's socket module.
    mediapipe 1.5.0 connected after 62 s in the same kind of test, so this runs for 120 s."""
    rt, _, _ = make_runtime()
    seen: set[str] = set()
    stop = threading.Event()

    def watch():
        me = psutil.Process()
        while not stop.is_set():
            procs = [me, *me.children(recursive=True)]
            for p in procs:
                try:
                    for c in p.net_connections(kind="inet"):
                        seen.add(f"{c.laddr} -> {c.raddr}")
                except psutil.Error:
                    pass
            time.sleep(0.02)

    th = threading.Thread(target=watch, daemon=True)
    th.start()
    rt.run(seconds=120.0)
    time.sleep(3)
    stop.set()
    th.join(2)
    assert seen == set(), f"network sockets opened: {seen}"


def test_session_file_holds_events_and_numbers_only(tmp_path):
    rt, _, _ = make_runtime()
    rt.controller.request_toggle()
    rt.run(seconds=1.5)
    out = rt.write_session(tmp_path)
    import json

    body = json.loads(out.read_text(encoding="utf-8"))
    assert [e["to"] for e in body["events"] if e["event"] == "state"][:2] == ["active", "face lost"]
    assert body["events"][1]["why"] == "no face found in the picture"
    assert body["click"]["left"] == "none"


def test_opt_in_frame_log_is_numbers_only_and_off_by_default(tmp_path):
    import numpy as np

    rt, _, _ = make_runtime()
    rt.run(seconds=0.5)
    assert list(tmp_path.iterdir()) == []  # nothing is kept unless asked for

    rt, _, _ = make_runtime()
    rt.session_log = tmp_path
    rt.run(seconds=1.0)
    files = sorted(p.name for p in tmp_path.iterdir())
    assert len(files) == 1 and files[0].endswith("-frames.npz")
    with np.load(tmp_path / files[0], allow_pickle=False) as d:
        assert d["frames"].ndim == 2 and d["frames"].shape[1] == len(d["columns"]) == 13
        assert d["frames"].dtype == np.float64  # scores and angles, never pictures
