import numpy as np

from eyemouse.calibrate import PHASES, analyse, record, to_profile
from eyemouse.config import Config
from eyemouse.core.types import FaceSample
from eyemouse.profile import apply_profile

FPS = 30


def synthetic(wink_left_other=0.1, wink_right_other=0.1, talk_jaw=0.25, seed=0):
    """A person with clean gestures by default. `*_other` is how far the other eye closes in a wink."""
    rng = np.random.default_rng(seed)
    rows = []
    t = 0.0
    for ph in PHASES:
        for k in range(ph.trials):
            n = round((ph.cue_s + ph.relax_s) * FPS)
            for i in range(n):
                on = 0.3 * FPS <= i < 0.8 * FPS
                bl = br = jaw = brow = 0.0
                if ph.name == "natural":
                    jaw = talk_jaw * abs(np.sin(i / 7))
                    bl = br = 0.75 if i % 90 < 5 else 0.0
                elif ph.name == "blink" and 0.3 * FPS <= i < 0.5 * FPS:
                    bl, br = 0.78, 0.76
                elif ph.name == "closed" and i < ph.cue_s * FPS:
                    bl, br = 0.8, 0.77
                elif ph.name == "wink_left" and on:
                    bl, br = 0.7, wink_left_other
                elif ph.name == "wink_right" and on:
                    bl, br = wink_right_other, 0.7
                elif ph.name == "mouth" and on:
                    jaw = 0.7
                elif ph.name == "brow" and on:
                    brow = 0.8
                noise = rng.normal(0, 0.008, 4)
                rows.append((t, True, 0.0, 0.0, bl + noise[0], br + noise[1], jaw + noise[2], brow + noise[3],
                             ph.name, k))  # fmt: skip
                t += 1 / FPS
    names = (
        "t",
        "face",
        "yaw",
        "pitch",
        "blink_left",
        "blink_right",
        "jaw_open",
        "brow_up",
        "phase",
        "trial",
    )
    return {n: np.array(c) for n, c in zip(names, zip(*rows, strict=True), strict=True)}


def test_clean_winker_gets_winks_for_both_buttons():
    r = analyse(synthetic())
    assert r["chosen"] == {"left": "wink_left", "right": "wink_right"}
    for g in ("wink_left", "wink_right", "mouth", "brow"):
        assert r["gestures"][g]["detected"] == r["gestures"][g]["trials"]
        assert r["gestures"][g]["false_activations_in_everything_else"] == 0


def test_person_who_cannot_wink_gets_another_gesture_not_a_bad_wink():
    # Both eyes close the same amount in every "wink": it cannot be told from a blink.
    r = analyse(synthetic(wink_left_other=0.69, wink_right_other=0.69))
    assert not r["gestures"]["wink_left"]["usable"] and not r["gestures"]["wink_right"]["usable"]
    assert r["chosen"]["left"] in ("brow", "mouth") and r["chosen"]["right"] in ("brow", "mouth")
    assert r["chosen"]["left"] != r["chosen"]["right"]


def test_person_who_can_wink_only_the_right_eye():
    r = analyse(synthetic(wink_left_other=0.69))
    assert r["chosen"]["left"] != "wink_left" and r["chosen"]["right"] == "wink_right"


def test_talking_with_a_wide_mouth_raises_the_mouth_threshold_above_talking():
    r = analyse(synthetic(talk_jaw=0.5))
    assert r["gestures"]["mouth"]["threshold_on"] > 0.5
    assert r["gestures"]["mouth"]["false_activations_in_everything_else"] == 0


def test_nothing_usable_falls_back_to_dwell():
    rec = synthetic(wink_left_other=0.69, wink_right_other=0.69)
    rec["jaw_open"] = np.zeros_like(rec["jaw_open"])
    rec["brow_up"] = np.zeros_like(rec["brow_up"])
    assert analyse(rec)["chosen"] == {"left": "dwell", "right": "none"}


def test_profile_from_result_is_accepted_by_the_app():
    r = analyse(synthetic())
    cfg = apply_profile(Config(), to_profile(r))
    assert cfg.click.left == "wink_left"
    assert cfg.click.channels["wink_left"].on == r["gestures"]["wink_left"]["threshold_on"]


def test_recording_runs_every_phase_hands_free_and_can_be_aborted():
    clock = {"t": 0.0}

    def tick():
        clock["t"] += 1 / FPS
        return clock["t"]

    beeps = []
    rec = record(
        lambda: FaceSample(clock["t"], True), lambda *_: True, lambda f, d: beeps.append(f), clock=tick
    )
    assert set(rec["phase"].tolist()) == {p.name for p in PHASES}
    assert len(beeps) > 40
    assert record(lambda: None, lambda *_: False, lambda f, d: None, clock=tick) is None
