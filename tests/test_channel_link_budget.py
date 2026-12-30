import copy

import numpy as np
import pytest

from airguard.channel.link_budget import (
    coverage_area_m2,
    coverage_mask,
    echo_snr_db,
    max_range_m,
)
from airguard.io.config import load_scenario

LINK_BUDGET_KEYS = [
    "ue_tx_power_dbm",
    "ue_antenna_gain_dbi",
    "gnb_element_gain_dbi",
    "uav_rcs_dbsm",
    "noise_figure_db",
    "noise_temperature_k",
    "min_cpi_snr_db",
]


@pytest.fixture
def cfg(config_dir):
    return load_scenario("S1", config_dir)


@pytest.fixture
def monostatic_cfg(cfg):
    cfg = copy.deepcopy(cfg)
    cfg["channel"]["ues_m"] = [cfg["channel"]["gnb_m"]] * 2
    return cfg


def at_distance(cfg, distance_m):
    return np.add(cfg["channel"]["gnb_m"], [distance_m, 0.0, 0.0])


def integration_gain_db(cfg):
    ch = cfg["channel"]
    return 10 * np.log10(ch["num_tones"] * ch["srs_per_cpi"])


def test_echo_snr_matches_hand_calculation(monostatic_cfg):
    monostatic_cfg["channel"]["link_budget"] = {
        "ue_tx_power_dbm": 23.0,
        "ue_antenna_gain_dbi": 0.0,
        "gnb_element_gain_dbi": 8.0,
        "uav_rcs_dbsm": -20.0,
        "noise_figure_db": 5.0,
        "noise_temperature_k": 290.0,
        "min_cpi_snr_db": 23.1,
    }
    tone_power_dbm = 23.0 - 32.127
    path_db = 8.0 - 20.0 - 21.944 - 32.976
    noise_dbm = -174.0 + 25.0 + 19.771 + 5.0 + 0.025

    snr = echo_snr_db(monostatic_cfg, at_distance(monostatic_cfg, 1.0))

    # Các số hạng tính tay làm tròn 3 chữ số, tổng sai số dưới 0.01 dB.
    np.testing.assert_allclose(snr, tone_power_dbm + path_db - noise_dbm, atol=0.01)
    np.testing.assert_allclose(max_range_m(monostatic_cfg), 90.4, atol=0.1)


def test_echo_snr_drops_12_db_when_range_doubles(monostatic_cfg):
    near = echo_snr_db(monostatic_cfg, at_distance(monostatic_cfg, 100.0))
    far = echo_snr_db(monostatic_cfg, at_distance(monostatic_cfg, 200.0))

    np.testing.assert_allclose(near - far, 40 * np.log10(2), rtol=1e-10)


def test_echo_snr_uses_product_of_both_legs(cfg):
    ch = cfg["channel"]
    uav = np.array([400.0, 200.0, 120.0])
    r_tx = np.linalg.norm(uav - np.array(ch["ues_m"]), axis=-1)
    r_rx = np.linalg.norm(uav - np.array(ch["gnb_m"]))

    snr = echo_snr_db(cfg, uav)

    assert snr.shape == (2,)
    np.testing.assert_allclose(snr[0] - snr[1], -20 * np.log10(r_tx[0] / r_tx[1]), rtol=1e-10)
    margin_db = snr + integration_gain_db(cfg) - ch["link_budget"]["min_cpi_snr_db"]
    expected = 40 * np.log10(max_range_m(cfg) / np.sqrt(r_tx * r_rx))
    np.testing.assert_allclose(margin_db, expected, rtol=1e-10)


def test_echo_snr_shape_is_ue_then_positions(cfg):
    uav = np.full((4, 5, 3), 300.0)

    assert echo_snr_db(cfg, uav).shape == (2, 4, 5)
    assert coverage_mask(cfg, uav).shape == (4, 5)


@pytest.mark.parametrize("site", ["gnb_m", "ue"])
def test_echo_snr_rejects_uav_at_antenna(cfg, site):
    ch = cfg["channel"]
    position = ch["ues_m"][0] if site == "ue" else ch[site]

    with pytest.raises(ValueError, match="trùng"):
        echo_snr_db(cfg, position)


def test_snr_at_max_range_equals_threshold(monostatic_cfg):
    uav = at_distance(monostatic_cfg, max_range_m(monostatic_cfg))

    snr_cpi = echo_snr_db(monostatic_cfg, uav) + integration_gain_db(monostatic_cfg)

    threshold = monostatic_cfg["channel"]["link_budget"]["min_cpi_snr_db"]
    np.testing.assert_allclose(snr_cpi, threshold, rtol=1e-10)


def test_max_range_does_not_depend_on_num_tones(cfg):
    expected = max_range_m(cfg)
    cfg["channel"]["num_tones"] //= 2

    np.testing.assert_allclose(max_range_m(cfg), expected, rtol=1e-12)


def test_max_range_grows_with_fourth_root_of_rcs(cfg):
    expected = max_range_m(cfg) * 10 ** (10 / 40)
    cfg["channel"]["link_budget"]["uav_rcs_dbsm"] += 10

    np.testing.assert_allclose(max_range_m(cfg), expected, rtol=1e-12)


def test_coverage_requires_every_ue(cfg):
    ch = cfg["channel"]
    ch["link_budget"]["uav_rcs_dbsm"] = 0.0
    r_max = max_range_m(cfg)
    near_first_ue = np.add(ch["ues_m"][0], [0.0, 100.0, 0.0])
    r_rx = np.linalg.norm(near_first_ue - np.array(ch["gnb_m"]))
    ranges = np.sqrt(np.linalg.norm(near_first_ue - np.array(ch["ues_m"]), axis=-1) * r_rx)

    assert ranges[0] < r_max < ranges[1]
    assert not coverage_mask(cfg, near_first_ue)
    ch["ues_m"] = ch["ues_m"][:1]
    assert coverage_mask(cfg, near_first_ue)


def test_coverage_area_is_circle_when_ues_coincide_with_gnb(monostatic_cfg):
    altitude = monostatic_cfg["channel"]["gnb_m"][2]
    expected = np.pi * max_range_m(monostatic_cfg) ** 2

    area = coverage_area_m2(monostatic_cfg, altitude, step_m=1.0)

    # Lưới 1 m trên hình tròn bán kính khoảng 90 m: sai số đếm ô ở biên dưới 0.5%.
    np.testing.assert_allclose(area, expected, rtol=5e-3)


def test_coverage_area_is_zero_above_max_range(monostatic_cfg):
    altitude = monostatic_cfg["channel"]["gnb_m"][2] + max_range_m(monostatic_cfg) + 1.0

    assert coverage_area_m2(monostatic_cfg, altitude, step_m=5.0) == 0.0


@pytest.mark.parametrize("step_m", [0.0, -1.0])
def test_coverage_area_rejects_non_positive_step(cfg, step_m):
    with pytest.raises(ValueError, match="step_m"):
        coverage_area_m2(cfg, 100.0, step_m)


@pytest.mark.parametrize("key", LINK_BUDGET_KEYS)
def test_max_range_requires_every_link_budget_key(cfg, key):
    del cfg["channel"]["link_budget"][key]

    with pytest.raises(KeyError, match=key):
        max_range_m(cfg)
