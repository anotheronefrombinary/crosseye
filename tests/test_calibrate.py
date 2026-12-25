import numpy as np

from eyemouse.calibrate import PHASES, analyse, how_to_click, record, to_profile
from eyemouse.config import Config
from eyemouse.core.types import FaceSample
from eyemouse.profile import apply_profile

FPS = 30


def synthetic(wink_left_other=0.1, wink_right_other=0.1, talk_jaw=0.25, seed=0, hold_s=0.5):
    """A person with clean gestures by default. `*_other` is how far the other eye closes in a wink."""
    rng = np.random.default_rng(seed)
    rows = []
    t = 0.0
    for ph in PHASES:
        for k in range(ph.trials):
            n = round((ph.cue_s + ph.relax_s) * FPS)
            for i in range(n):
                on = 0.3 * FPS <= i < (0.3 + hold_s) * FPS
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


def test_nothing_usable_turns_gesture_clicks_off_and_says_so():
    rec = synthetic(wink_left_other=0.69, wink_right_other=0.69)
    rec["jaw_open"] = np.zeros_like(rec["jaw_open"])
    rec["brow_up"] = np.zeros_like(rec["brow_up"])
    r = analyse(rec)
    assert r["chosen"] == {"left": "none", "right": "none"}  # not dwell: that is the user's choice
    text = how_to_click(r)
    assert "OFF" in text and "Ctrl+Alt+K" in text and "dwell" in text


def test_a_gesture_the_person_also_makes_without_meaning_to_is_reported_as_inseparable():
    # A yawn in the natural phase opens the mouth as far as the deliberate gesture does.
    rec = synthetic()
    yawn = (rec["phase"] == "natural") & (rec["t"] > 10) & (rec["t"] < 12)
    rec["jaw_open"] = np.where(yawn, 0.75, rec["jaw_open"])
    g = analyse(rec)["gestures"]["mouth"]
    assert not g["usable"] and "cannot be told apart" in g["why_not"]
    assert g["threshold_on"] > g["weakest_and_median_gesture_level"][0]


def test_head_turned_away_and_face_just_found_do_not_spoil_the_winks():
    # Looking at the keyboard makes the eyes score unevenly (measured: up to 0.65 with no wink).
    # Those frames are ignored by the running app, so they must not raise the threshold either.
    rec = synthetic()
    nat = rec["phase"] == "natural"
    away = nat & (rec["t"] > 10) & (rec["t"] < 14)
    rec["pitch"] = np.where(away, 28.0, rec["pitch"])
    rec["blink_left"] = np.where(away, 0.65, rec["blink_left"])
    lost = nat & (rec["t"] > 20) & (rec["t"] < 21)
    rec["face"] = np.where(lost, False, rec["face"])
    back = nat & (rec["t"] >= 21) & (rec["t"] < 21.3)
    rec["blink_left"] = np.where(back, 0.5, rec["blink_left"])
    r = analyse(rec)
    assert r["chosen"] == {"left": "wink_left", "right": "wink_right"}
    assert r["gestures"]["wink_left"]["strongest_other_behaviour"]["level"] < 0.2
    assert r["gestures"]["wink_left"]["false_activations_in_everything_else"] == 0


def test_rest_pose_is_measured_and_saved():
    rec = synthetic()
    rec["yaw"] = rec["yaw"] + 7.0  # camera off to one side
    r = analyse(rec)
    assert r["rest_pose_deg"] == {"yaw": 7.0, "pitch": 0.0}
    cfg = apply_profile(Config(), to_profile(r))
    assert cfg.click.rest_yaw_deg == 7.0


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


def test_winks_held_until_the_cue_ends_are_drags_and_are_not_called_reliable():
    # First live calibration: the user held every wink about 1.5 s. Each became a grab or a
    # drop, none a click, and the report still said "9 of 10".
    r = analyse(synthetic(hold_s=1.4))
    g = r["gestures"]["wink_left"]
    assert g["detected"] == 0 and g["held_so_long_it_became_a_drag"] >= 9
    assert not g["usable"] and "drag" in g["why_not"]
    assert r["chosen"]["left"] != "wink_left"


def test_eyebrow_tilt_is_measured_and_reaches_the_aim_settings():
    rec = synthetic()
    rec["pitch"] = rec["pitch"] - 4.0 * np.clip(rec["brow_up"], 0, 1)
    r = analyse(rec)
    assert -4.3 < r["pitch_change_per_unit_of_eyebrow_score_deg"] < -3.7
    cfg = apply_profile(Config(), to_profile(r))
    assert cfg.aim.pitch_per_brow_deg == r["pitch_change_per_unit_of_eyebrow_score_deg"]
    assert abs(analyse(synthetic())["pitch_change_per_unit_of_eyebrow_score_deg"]) < 0.1
