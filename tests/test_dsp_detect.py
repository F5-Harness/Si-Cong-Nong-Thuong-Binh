"""Unit, analytical, and integration tests for clutter suppression, AoA, and ``detect()`` (#73)."""

from __future__ import annotations

import copy
import math

import numpy as np
import pytest
from scipy.constants import c

from airguard.channel.simulate import simulate
from airguard.dsp import (
    detect,
    estimate_aoa,
    range_doppler_spectrum,
    suppress_clutter,
)
from airguard.io.config import cpi_duration_s, deep_merge, load_scenario
from airguard.io.mock import bistatic_measurements
from airguard.types import Detection


def _make_detect_cfg(
    *,
    num_tones: int = 256,
    srs_per_cpi: int = 64,
    gnb_antennas: int = 4,
    range_fft_size: int = 512,
    doppler_fft_size: int = 64,
    clutter_method: str = "gram_svd",
    clutter_rank: int = 1,
    fft_dtype: str = "complex64",
    min_snr_db: float = 12.0,
    max_peaks_per_ue: int = 1,
) -> dict:
    return {
        "run": {"seed": 7, "cpi_ms": round(srs_per_cpi * 2.5)},
        "channel": {
            "carrier_hz": 3.75e9,
            "tone_spacing_hz": 60.0e3,
            "num_tones": num_tones,
            "srs_period_s": 2.5e-3,
            "srs_per_cpi": srs_per_cpi,
            "gnb_antennas": gnb_antennas,
            "antenna_spacing_wavelengths": 0.5,
            "antenna_axis": [0.0, 1.0, 0.0],
            "gnb_m": [0.0, 0.0, 25.0],
            "ues_m": [[-240.0, 0.0, 2.0], [0.0, -240.0, 2.0]],
        },
        "dsp": {
            "range_doppler": {
                "window": "hann",
                "range_fft_size": range_fft_size,
                "doppler_fft_size": doppler_fft_size,
            },
            "detect": {
                "clutter_method": clutter_method,
                "clutter_rank": clutter_rank,
                "fft_dtype": fft_dtype,
                "min_snr_db": min_snr_db,
                "guard_range_bins": 6,
                "guard_doppler_bins": 3,
                "max_peaks_per_ue": max_peaks_per_ue,
            },
        },
    }


def _synth_channel(
    num_tones: int,
    num_srs: int,
    num_ant: int,
    *,
    range_m: float,
    rdot_bi_mps: float,
    theta_rad: float,
    amplitude: complex = 1.0 + 0.0j,
    carrier_hz: float = 3.75e9,
    tone_spacing_hz: float = 60.0e3,
    srs_period_s: float = 2.5e-3,
    spacing: float = 0.5,
) -> np.ndarray:
    """Single-UE synthetic echo tensor of shape ``(N, K, M)``."""
    wavelength_m = c / carrier_hz
    f_d_hz = -rdot_bi_mps / wavelength_m
    n = np.arange(num_ant, dtype=np.float64)[:, None, None]
    k = np.arange(num_tones, dtype=np.float64)[None, :, None]
    m = np.arange(num_srs, dtype=np.float64)[None, None, :]
    steering = np.exp(2j * np.pi * spacing * n * math.sin(theta_rad))
    range_phase = np.exp(-2j * np.pi * k * tone_spacing_hz * (range_m / c))
    doppler_phase = np.exp(2j * np.pi * f_d_hz * m * srs_period_s)
    return amplitude * steering * range_phase * doppler_phase


# --- suppress_clutter ---------------------------------------------------------------------


@pytest.mark.parametrize("shape", [(2, 4, 64, 16), (2, 16, 16), (2, 16, 64)])
@pytest.mark.parametrize("rank", [1, 2, 3])
def test_suppress_clutter_gram_svd_matches_full_svd(shape, rank):
    rng = np.random.default_rng(7)
    h = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) / np.sqrt(2)
    # Add strong static clutter (constant along m)
    static = 30.0 * (rng.standard_normal(shape[:-1]) + 1j * rng.standard_normal(shape[:-1]))
    h_full = h + static[..., np.newaxis]

    got = suppress_clutter(h_full, method="gram_svd", rank=rank)

    # Reference truncated SVD via np.linalg.svd
    u, s, vh = np.linalg.svd(h_full, full_matrices=False)
    clutter_ref = (u[..., :rank] * s[..., np.newaxis, :rank]) @ vh[..., :rank, :]
    expected = h_full - clutter_ref

    # Gram + eigh agrees with full SVD up to float64 numerical precision
    np.testing.assert_allclose(got, expected, rtol=1e-10, atol=1e-10)


def test_suppress_clutter_rank_zero_and_mean_method():
    rng = np.random.default_rng(7)
    h_moving = rng.standard_normal((2, 4, 32, 16)) + 1j * rng.standard_normal((2, 4, 32, 16))
    static = 50.0 * np.ones((2, 4, 32, 1), dtype=np.complex128)
    h = h_moving + static

    # rank=0 returns an unchanged copy (E2 SVD-off ablation)
    no_op = suppress_clutter(h, method="gram_svd", rank=0)
    np.testing.assert_array_equal(no_op, h)
    assert no_op is not h

    # method="mean" removes exact constant DC clutter completely
    mean_removed = suppress_clutter(static, method="mean")
    np.testing.assert_allclose(mean_removed, 0.0, atol=1e-12)


@pytest.mark.parametrize(
    ("h", "kwargs", "exc", "match"),
    [
        (np.ones((4, 4)), {"method": 123}, TypeError, "string"),
        (np.ones((4, 4)), {"method": "pca"}, ValueError, "Unsupported clutter method"),
        (np.ones((4, 4)), {"method": "gram_svd", "rank": True}, TypeError, "integer"),
        (np.ones((4, 4)), {"method": "gram_svd", "rank": 1.5}, TypeError, "integer"),
        (np.ones((4, 4)), {"method": "gram_svd", "rank": -1}, ValueError, "rank"),
        (np.ones((4, 4)), {"method": "gram_svd", "rank": 4}, ValueError, "min\\(K, M\\)"),
        (np.ones((4,)), {"method": "gram_svd", "rank": 1}, ValueError, "at least 2"),
        (np.zeros((0, 4)), {"method": "gram_svd", "rank": 0}, ValueError, "non-empty"),
        (np.full((4, 4), np.nan + 0j), {"method": "mean"}, ValueError, "finite"),
    ],
)
def test_suppress_clutter_rejects_invalid_inputs(h, kwargs, exc, match):
    with pytest.raises(exc, match=match):
        suppress_clutter(h, **kwargs)


# --- estimate_aoa -------------------------------------------------------------------------


@pytest.mark.parametrize("n_ant", [2, 4])
@pytest.mark.parametrize("theta_deg", [-80.0, -35.0, 0.0, 22.5, 65.0])
def test_estimate_aoa_recovers_exact_angle_and_is_phase_invariant(n_ant, theta_deg):
    theta_true = math.radians(theta_deg)
    n = np.arange(n_ant, dtype=np.float64)
    y = np.exp(1j * 1.7) * np.exp(1j * np.pi * n * math.sin(theta_true))

    theta_hat = estimate_aoa(y, 0.5)

    # Bartlett MLE bounded refinement recovers noiseless angle to < 1e-6 rad
    np.testing.assert_allclose(theta_hat, theta_true, rtol=0.0, atol=1e-6)


@pytest.mark.parametrize(
    ("vec", "spacing", "exc", "match"),
    [
        (np.array([1.0 + 0j]), 0.5, ValueError, "length >= 2"),
        (np.ones((2, 2)), 0.5, ValueError, "1D"),
        (np.array([1.0, np.nan]), 0.5, ValueError, "finite"),
        (np.zeros(4, dtype=np.complex128), 0.5, ValueError, "non-zero"),
        (np.ones(4), 0.0, ValueError, "> 0"),
        (np.ones(4), True, TypeError, "real number"),
    ],
)
def test_estimate_aoa_rejects_invalid_inputs(vec, spacing, exc, match):
    with pytest.raises(exc, match=match):
        estimate_aoa(vec, spacing)


# --- detect() analytical, noise-only, multi-peak, and config checks -----------------------


@pytest.mark.parametrize("clutter_method", ["gram_svd", "mean"])
@pytest.mark.parametrize("fft_dtype", ["complex64", "complex128"])
def test_detect_recovers_synthetic_target_under_strong_static_clutter(clutter_method, fft_dtype):
    rng = np.random.default_rng(7)
    cfg = _make_detect_cfg(clutter_method=clutter_method, fft_dtype=fft_dtype)
    ch = cfg["channel"]
    k_n, m_n, n_ant = ch["num_tones"], ch["srs_per_cpi"], ch["gnb_antennas"]

    targets = [
        (720.0, -9.5, math.radians(24.0)),
        (1340.0, 6.2, math.radians(-18.0)),
    ]
    ue_tensors = []
    for r_true, rdot_true, theta_true in targets:
        echo = _synth_channel(
            k_n,
            m_n,
            n_ant,
            range_m=r_true,
            rdot_bi_mps=rdot_true,
            theta_rad=theta_true,
            amplitude=0.5,
        )
        # +30 dB static direct path (DC in slow-time)
        direct = _synth_channel(
            k_n, m_n, n_ant, range_m=240.0, rdot_bi_mps=0.0, theta_rad=0.0, amplitude=15.0
        )
        noise = (
            rng.standard_normal((n_ant, k_n, m_n)) + 1j * rng.standard_normal((n_ant, k_n, m_n))
        ) / np.sqrt(2)
        ue_tensors.append(direct + echo + noise)
    h = np.stack(ue_tensors, axis=0)

    dets = detect(h, cfg, cpi=3)

    assert len(dets) == 2
    for u, (r_true, rdot_true, theta_true) in enumerate(targets):
        d = dets[u]
        assert isinstance(d, Detection)
        assert (d.cpi, d.ue_id) == (3, u)
        assert d.power_db > 20.0
        # Sub-bin parabolic interpolation + Bartlett AoA keeps errors well below 1 FFT bin
        assert abs(d.r_bi - r_true) < 3.0
        assert abs(d.rdot_bi - rdot_true) < 0.25
        assert abs(d.theta - theta_true) < 0.05


def test_detect_returns_empty_for_pure_noise_and_zero_tensor():
    rng = np.random.default_rng(7)
    cfg = _make_detect_cfg(min_snr_db=12.0)
    shape = (2, 4, 256, 64)
    noise = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) / np.sqrt(2)

    assert detect(noise, cfg, cpi=0) == []
    assert detect(np.zeros(shape, dtype=np.complex128), cfg, cpi=0) == []


def test_detect_resolves_two_peaks_when_max_peaks_is_two():
    rng = np.random.default_rng(7)
    cfg = _make_detect_cfg(max_peaks_per_ue=2)
    ch = cfg["channel"]
    k_n, m_n, n_ant = ch["num_tones"], ch["srs_per_cpi"], ch["gnb_antennas"]

    direct = _synth_channel(
        k_n, m_n, n_ant, range_m=240.0, rdot_bi_mps=0.0, theta_rad=0.0, amplitude=25.0
    )
    e1 = _synth_channel(
        k_n, m_n, n_ant, range_m=550.0, rdot_bi_mps=-8.0, theta_rad=0.3, amplitude=1.0
    )
    e2 = _synth_channel(
        k_n, m_n, n_ant, range_m=1500.0, rdot_bi_mps=7.0, theta_rad=-0.4, amplitude=0.8
    )
    noise = (
        rng.standard_normal((n_ant, k_n, m_n)) + 1j * rng.standard_normal((n_ant, k_n, m_n))
    ) / np.sqrt(2)
    h = np.stack([direct + e1 + e2 + noise, direct + e1 + noise], axis=0)

    dets = detect(h, cfg, cpi=0)

    ue0 = [d for d in dets if d.ue_id == 0]
    ue1 = [d for d in dets if d.ue_id == 1]
    assert len(ue0) == 2
    assert len(ue1) == 1
    ranges_ue0 = sorted(d.r_bi for d in ue0)
    assert abs(ranges_ue0[0] - 550.0) < 3.0
    assert abs(ranges_ue0[1] - 1500.0) < 3.0


def test_detect_handles_noiseless_exact_bin_echo_without_cancellation():
    """Exact-bin noiseless echo (rect window + mean clutter + complex128) must not drop."""
    cfg = _make_detect_cfg(
        num_tones=64,
        srs_per_cpi=32,
        range_fft_size=64,
        doppler_fft_size=32,
        clutter_method="mean",
        fft_dtype="complex128",
    )
    cfg["dsp"]["range_doppler"]["window"] = "rect"
    dr = c / (64 * 60.0e3)
    df = 1.0 / (32 * 2.5e-3)
    lam = c / 3.75e9
    # Exact FFT bins (range bin 10, Doppler bin +5) -> zero spectral leakage outside peak bin
    e = _synth_channel(
        64,
        32,
        4,
        range_m=10.0 * dr,
        rdot_bi_mps=-5.0 * df * lam,
        theta_rad=0.25,
        amplitude=1.0,
    )
    h = np.stack([e, e], axis=0)

    dets = detect(h, cfg, cpi=0)

    assert len(dets) == 2
    for d in dets:
        assert d.power_db >= 100.0
        np.testing.assert_allclose(d.r_bi, 10.0 * dr, atol=0.05)
        np.testing.assert_allclose(d.rdot_bi, -5.0 * df * lam, atol=1e-3)
        np.testing.assert_allclose(d.theta, 0.25, atol=1e-5)


def test_detect_multi_peak_sorted_by_descending_power_db():
    """Per-UE detections must be ordered by descending power_db even under rect+mean."""
    cfg = _make_detect_cfg(
        num_tones=64,
        srs_per_cpi=32,
        range_fft_size=64,
        doppler_fft_size=32,
        clutter_method="mean",
        fft_dtype="complex128",
        max_peaks_per_ue=2,
    )
    cfg["dsp"]["range_doppler"]["window"] = "rect"
    cfg["dsp"]["detect"]["guard_range_bins"] = 2
    cfg["dsp"]["detect"]["guard_doppler_bins"] = 2
    rng = np.random.default_rng(7)
    e1 = _synth_channel(64, 32, 4, range_m=600.0, rdot_bi_mps=-8.0, theta_rad=0.2, amplitude=2.0)
    e2 = _synth_channel(64, 32, 4, range_m=1800.0, rdot_bi_mps=6.0, theta_rad=-0.2, amplitude=1.5)
    noise = 0.05 * (rng.standard_normal((4, 64, 32)) + 1j * rng.standard_normal((4, 64, 32)))
    h = np.stack([e1 + e2 + noise, e1 + noise], axis=0)

    dets = detect(h, cfg, cpi=0)

    ue0 = [d for d in dets if d.ue_id == 0]
    assert len(ue0) == 2
    assert ue0[0].power_db >= ue0[1].power_db


def test_detect_raises_when_guard_box_covers_entire_map():
    cfg = _make_detect_cfg(num_tones=16, srs_per_cpi=8, range_fft_size=16, doppler_fft_size=8)
    cfg["dsp"]["detect"]["guard_range_bins"] = 20
    cfg["dsp"]["detect"]["guard_doppler_bins"] = 20
    h = np.ones((2, 4, 16, 8), dtype=np.complex128)
    with pytest.raises(ValueError, match="Guard window covers entire"):
        detect(h, cfg, cpi=0)


@pytest.mark.parametrize(
    ("mutator", "exc", "match"),
    [
        (lambda c: c.pop("dsp"), KeyError, "dsp"),
        (lambda c: c["dsp"].pop("detect"), KeyError, "dsp\\.detect"),
        (lambda c: c["dsp"].__setitem__("detect", None), KeyError, "dsp\\.detect"),
        (lambda c: c.__setitem__("dsp", "bad"), TypeError, "cfg\\['dsp'\\]"),
        (lambda c: c["dsp"].__setitem__("detect", []), TypeError, "dsp'\\]\\['detect'\\]"),
        (lambda c: c["dsp"]["detect"].pop("clutter_method"), KeyError, "clutter_method"),
        (lambda c: c["dsp"]["detect"].pop("clutter_rank"), KeyError, "clutter_rank"),
        (lambda c: c["dsp"]["detect"].pop("fft_dtype"), KeyError, "fft_dtype"),
        (lambda c: c["dsp"]["detect"].pop("min_snr_db"), KeyError, "min_snr_db"),
        (lambda c: c["dsp"]["detect"].pop("guard_range_bins"), KeyError, "guard_range_bins"),
        (lambda c: c["dsp"]["detect"].pop("guard_doppler_bins"), KeyError, "guard_doppler_bins"),
        (lambda c: c["dsp"]["detect"].pop("max_peaks_per_ue"), KeyError, "max_peaks_per_ue"),
        (lambda c: c["dsp"]["detect"].__setitem__("fft_dtype", "float32"), ValueError, "fft_dtype"),
        (lambda c: c["dsp"]["detect"].__setitem__("fft_dtype", 123), TypeError, "fft_dtype"),
        (lambda c: c["dsp"]["detect"].__setitem__("clutter_rank", True), TypeError, "clutter_rank"),
        (lambda c: c["dsp"]["detect"].__setitem__("min_snr_db", True), TypeError, "min_snr_db"),
        (
            lambda c: c["dsp"]["detect"].__setitem__("max_peaks_per_ue", 0),
            ValueError,
            "max_peaks_per_ue",
        ),
    ],
)
def test_detect_rejects_missing_or_invalid_config(mutator, exc, match):
    cfg = _make_detect_cfg(num_tones=16, srs_per_cpi=8, range_fft_size=16, doppler_fft_size=8)
    mutator(cfg)
    h = np.ones((2, 4, 16, 8), dtype=np.complex128)
    with pytest.raises(exc, match=match):
        detect(h, cfg, cpi=0)


def test_detect_rejects_wrong_h_shape_and_bad_cpi():
    cfg = _make_detect_cfg(num_tones=16, srs_per_cpi=8, range_fft_size=16, doppler_fft_size=8)
    with pytest.raises(ValueError, match="shape"):
        detect(np.ones((4, 16, 8), dtype=np.complex128), cfg, cpi=0)
    with pytest.raises(ValueError, match="leading axes"):
        detect(np.ones((1, 4, 16, 8), dtype=np.complex128), cfg, cpi=0)
    with pytest.raises(ValueError, match="cpi"):
        detect(np.ones((2, 4, 16, 8), dtype=np.complex128), cfg, cpi=-1)
    with pytest.raises(TypeError, match="cpi"):
        detect(np.ones((2, 4, 16, 8), dtype=np.complex128), cfg, cpi=True)


# --- Integration on real S1 channel (including complex64 vs complex128 parity #73) --------


def test_detect_on_real_s1_hits_all_pairs_and_matches_complex128_bins(config_dir):
    """On S1 seed 7 (5 CPIs x 2 UEs), complex64 and complex128 hit exact same FFT bins
    and match true mid-CPI geometry within smoke tolerances."""
    cfg_64 = load_scenario("S1", config_dir)
    cfg_128 = deep_merge(copy.deepcopy(cfg_64), {"dsp": {"detect": {"fft_dtype": "complex128"}}})
    cpi_s = cpi_duration_s(cfg_64)
    ch = cfg_64["channel"]
    ues = np.asarray(ch["ues_m"], dtype=float)
    gnb = np.asarray(ch["gnb_m"], dtype=float)
    axis = np.asarray(ch["antenna_axis"], dtype=float)
    start_m = np.asarray(cfg_64["scenario"]["uav"]["start_m"], dtype=float)
    vel_mps = np.asarray(cfg_64["scenario"]["uav"]["velocity_mps"], dtype=float)

    n_test_cpis = 5
    rngs = np.random.default_rng(7).spawn(n_test_cpis)
    for cpi_idx, cpi_rng in enumerate(rngs):
        h = simulate(cfg_64, cpi_rng, t_start=cpi_idx * cpi_s)
        dets_64 = detect(h, cfg_64, cpi_idx)
        dets_128 = detect(h, cfg_128, cpi_idx)

        assert len(dets_64) == 2
        assert len(dets_128) == 2

        # Verify raw peak FFT bin indices match identically between complex64 and complex128
        h_clean = suppress_clutter(
            h,
            method=cfg_64["dsp"]["detect"]["clutter_method"],
            rank=cfg_64["dsp"]["detect"]["clutter_rank"],
        )
        sp64 = range_doppler_spectrum(h_clean, cfg_64, fft_dtype="complex64")
        sp128 = range_doppler_spectrum(h_clean, cfg_128, fft_dtype="complex128")
        p64 = (
            sp64.spectrum.real.astype(np.float64) ** 2 + sp64.spectrum.imag.astype(np.float64) ** 2
        ).sum(axis=1)
        p128 = (sp128.spectrum.real**2 + sp128.spectrum.imag**2).sum(axis=1)

        t_mid = (cpi_idx + 0.5) * cpi_s
        r_true, rdot_true, theta_true = bistatic_measurements(
            start_m + vel_mps * t_mid, vel_mps, ues, gnb, axis
        )

        for u in range(2):
            assert int(np.argmax(p64[u])) == int(np.argmax(p128[u]))
            # Interpolated values agree tightly between complex64 and complex128
            np.testing.assert_allclose(dets_64[u].r_bi, dets_128[u].r_bi, atol=1e-2)
            np.testing.assert_allclose(dets_64[u].rdot_bi, dets_128[u].rdot_bi, atol=1e-3)
            np.testing.assert_allclose(dets_64[u].theta, dets_128[u].theta, atol=1e-3)

            # Match true mid-CPI geometry well inside smoke tolerances (9 m, 0.5 m/s)
            assert abs(dets_64[u].r_bi - float(r_true[u])) < 3.5
            assert abs(dets_64[u].rdot_bi - float(rdot_true[u])) < 0.45
            assert abs(dets_64[u].theta - float(theta_true)) < 0.15
