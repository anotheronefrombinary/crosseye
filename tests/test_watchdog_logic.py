from eyemouse.core.watchdog_logic import WatchdogLogic


def test_releases_held_button_when_main_process_dies():
    w = WatchdogLogic(1.5)
    w.feed(0.0, "H")
    w.feed(0.1, "D left")
    assert w.eof() == ["left"]
    assert w.eof() == []


def test_releases_when_main_process_stops_responding():
    w = WatchdogLogic(1.5)
    w.feed(0.0, "D left")
    assert w.tick(1.0) == []
    assert w.tick(1.6) == ["left"]
    assert w.tick(5.0) == []


def test_heartbeats_keep_a_drag_alive():
    w = WatchdogLogic(1.5)
    w.feed(0.0, "D left")
    for i in range(1, 20):
        w.feed(i * 0.5, "H")
        assert w.tick(i * 0.5 + 0.4) == []
    w.feed(10.0, "U left")
    assert w.tick(20.0) == [] and w.eof() == []


def test_nothing_held_means_nothing_released():
    w = WatchdogLogic(1.5)
    w.feed(0.0, "H")
    assert w.tick(100.0) == [] and w.eof() == []
