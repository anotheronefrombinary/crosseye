from eyemouse.config import Config
from eyemouse.profile import apply_profile, load_profile, save_profile


def test_profile_round_trip_and_apply(tmp_path):
    p = tmp_path / "profile.json"
    save_profile({"left": "mouth", "right": "wink_right", "channels": {"mouth": {"on": 0.5, "off": 0.25}}}, p)
    cfg = apply_profile(Config(), load_profile(p))
    assert cfg.click.left == "mouth" and cfg.click.right == "wink_right"
    assert cfg.click.channels["mouth"].on == 0.5
    assert cfg.click.channels["wink_left"].on == Config().click.channels["wink_left"].on


def test_missing_or_broken_profile_keeps_defaults(tmp_path):
    assert load_profile(tmp_path / "nope.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert load_profile(bad) is None
    assert apply_profile(Config(), None) == Config()


def test_nonsense_values_in_a_profile_are_ignored():
    prof = {
        "left": "explode",
        "channels": {"mouth": {"on": 0.1, "off": 0.5}, "brow": {"on": "x"}, "tail": {}},
    }
    cfg = apply_profile(Config(), prof)
    assert cfg.click == Config().click
