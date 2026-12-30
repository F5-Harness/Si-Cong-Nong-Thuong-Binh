"""Unit and integration tests for 3D localization and 6D EKF tracker (#83)."""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np
import pytest

from airguard.channel.trajectory import scenario_trajectory
from airguard.io.config import cpi_duration_s, load_scenario
from airguard.tracker import localize_3d, measurement_model, track
from airguard.tracker.ekf import (
    _ekf_update,
    _load_geometry,
    _load_tracker_params,
    _make_track_at_cpi_end,
    _transition_matrices,
)
from airguard.types import Detection, Track


def _synthetic_detections(
    cfg: dict[str, Any],
    start_m: tuple[float, float, float],
    vel_mps: tuple[float, float, float],
    cpis: list[int],
    *,
    ue_subset_by_cpi: dict[int, list[int]] | None = None,
    noise_std: tuple[float, float, float] | None = None,
    rng: np.random.Generator | None = None,
    power_db: float = 25.0,
) -> list[Detection]:
    """Generate mid-CPI detections from exact bistatic geometry (+ optional Gaussian noise)."""
    gnb_m, ues_m, e_axis, _ = _load_geometry(cfg)
    cpi_s = cpi_duration_s(cfg)
    p0 = np.array(start_m, dtype=np.float64)
    v0 = np.array(vel_mps, dtype=np.float64)
    all_ues = list(range(ues_m.shape[0]))
    dets: list[Detection] = []

    for cpi in cpis:
        t_mid = (cpi + 0.5) * cpi_s
        state = np.concatenate([p0 + t_mid * v0, v0])
        ue_ids = all_ues if ue_subset_by_cpi is None else ue_subset_by_cpi[cpi]
        h_vec, _ = measurement_model(state, ues_m, gnb_m, e_axis, ue_ids)
        for idx, u in enumerate(ue_ids):
            r_bi, rdot_bi, theta = h_vec[3 * idx : 3 * idx + 3]
            if noise_std is not None:
                assert rng is not None
                r_bi = max(0.0, r_bi + float(rng.normal(0.0, noise_std[0])))
                rdot_bi = rdot_bi + float(rng.normal(0.0, noise_std[1]))
                theta = float(
                    np.clip(
                        theta + float(rng.normal(0.0, noise_std[2])),
                        -math.pi / 2 + 1e-6,
                        math.pi / 2 - 1e-6,
                    )
                )
            dets.append(
                Detection(
                    cpi=cpi,
                    ue_id=u,
                    r_bi=float(r_bi),
                    rdot_bi=float(rdot_bi),
                    theta=float(theta),
                    power_db=power_db,
                )
            )
    return dets


class TestMeasurementModel:
    def test_analytical_jacobian_matches_finite_differences(self) -> None:
        cfg = load_scenario("S1")
        gnb_m, ues_m, e_axis, _ = _load_geometry(cfg)
        state = np.array([420.0, 510.0, 120.0, -3.5, -5.2, 0.8], dtype=np.float64)
        _, h_jac = measurement_model(state, ues_m, gnb_m, e_axis, [0, 1])

        eps = 1e-6
        fd_jac = np.zeros_like(h_jac)
        for j in range(6):
            step = np.zeros(6, dtype=np.float64)
            step[j] = eps
            hp, _ = measurement_model(state + step, ues_m, gnb_m, e_axis, [0, 1])
            hm, _ = measurement_model(state - step, ues_m, gnb_m, e_axis, [0, 1])
            fd_jac[:, j] = (hp - hm) / (2.0 * eps)

        np.testing.assert_allclose(h_jac, fd_jac, atol=1e-6, rtol=1e-6)

    def test_single_ue_measurement_model_shape(self) -> None:
        cfg = load_scenario("S1")
        gnb_m, ues_m, e_axis, _ = _load_geometry(cfg)
        state = np.array([500.0, -120.0, 80.0, -4.0, 2.0, -0.5], dtype=np.float64)
        h_vec, h_jac = measurement_model(state, ues_m, gnb_m, e_axis, [1])
        assert h_vec.shape == (3,)
        assert h_jac.shape == (3, 6)

    def test_coincident_with_gnb_or_ue_raises(self) -> None:
        cfg = load_scenario("S1")
        gnb_m, ues_m, e_axis, _ = _load_geometry(cfg)
        with pytest.raises(ValueError, match="gNB"):
            measurement_model(np.concatenate([gnb_m, np.zeros(3)]), ues_m, gnb_m, e_axis, [0])
        with pytest.raises(ValueError, match="UE 0"):
            measurement_model(np.concatenate([ues_m[0], np.zeros(3)]), ues_m, gnb_m, e_axis, [0])


class TestLocalize3D:
    def test_noiseless_recovers_exact_3d_position_and_horizontal_velocity(self) -> None:
        cfg = load_scenario("S1")
        gnb_m, ues_m, e_axis, r_max_m = _load_geometry(cfg)
        params = _load_tracker_params(cfg)
        p_true = np.array([450.0, 320.0, 120.0], dtype=np.float64)
        v_true = np.array([-3.0, -6.0, 0.0], dtype=np.float64)

        h_vec, _ = measurement_model(np.concatenate([p_true, v_true]), ues_m, gnb_m, e_axis, [0, 1])
        dets = {
            u: Detection(
                cpi=0,
                ue_id=u,
                r_bi=float(h_vec[3 * u]),
                rdot_bi=float(h_vec[3 * u + 1]),
                theta=float(h_vec[3 * u + 2]),
                power_db=30.0,
            )
            for u in (0, 1)
        }
        p_hat, v_hat = localize_3d(
            dets,
            ues_m,
            gnb_m,
            e_axis,
            sigma_r_bi_m=params.sigma_r_bi_m,
            sigma_theta_rad=params.sigma_theta_rad,
            r_max_m=r_max_m,
            max_altitude_m=params.max_altitude_m,
        )
        np.testing.assert_allclose(p_hat, p_true, atol=1e-2)
        np.testing.assert_allclose(v_hat[:2], v_true[:2], atol=1e-2)
        assert v_hat[2] == 0.0

    @pytest.mark.parametrize("power_db", [4000.0, -4000.0])
    def test_extreme_power_db_does_not_overflow_or_produce_nan(self, power_db: float) -> None:
        cfg = load_scenario("S1")
        gnb_m, ues_m, e_axis, r_max_m = _load_geometry(cfg)
        params = _load_tracker_params(cfg)
        p_true = np.array([450.0, 320.0, 120.0], dtype=np.float64)
        v_true = np.array([-3.0, -6.0, 0.0], dtype=np.float64)
        h_vec, _ = measurement_model(np.concatenate([p_true, v_true]), ues_m, gnb_m, e_axis, [0, 1])
        dets = {
            u: Detection(
                cpi=0,
                ue_id=u,
                r_bi=float(h_vec[3 * u]),
                rdot_bi=float(h_vec[3 * u + 1]),
                theta=float(h_vec[3 * u + 2]),
                power_db=power_db,
            )
            for u in (0, 1)
        }
        p_hat, v_hat = localize_3d(
            dets,
            ues_m,
            gnb_m,
            e_axis,
            sigma_r_bi_m=params.sigma_r_bi_m,
            sigma_theta_rad=params.sigma_theta_rad,
            r_max_m=r_max_m,
            max_altitude_m=params.max_altitude_m,
        )
        np.testing.assert_allclose(p_hat, p_true, atol=1e-2)
        assert np.all(np.isfinite(v_hat))

    def test_low_altitude_below_gnb_avoids_upper_mirror_trap(self) -> None:
        """Low-altitude target below gNB (z=10 m < 25 m) in a unique-root region converges cleanly.

        Note: at [450, 320, 10] the 2-UE (r_bi0, r_bi1, theta) system has two exact zero-residual
        positive roots (z=10.0 m and mirror z=33.95 m), making tie-breaking 1-ULP dependent;
        [300, -100, 10] has a unique positive-altitude root while still below gNB height.
        """
        cfg = load_scenario("S1")
        gnb_m, ues_m, e_axis, r_max_m = _load_geometry(cfg)
        params = _load_tracker_params(cfg)
        p_true = np.array([300.0, -100.0, 10.0], dtype=np.float64)
        v_true = np.array([-3.0, -4.0, 0.0], dtype=np.float64)
        h_vec, _ = measurement_model(np.concatenate([p_true, v_true]), ues_m, gnb_m, e_axis, [0, 1])
        dets = {
            u: Detection(
                cpi=0,
                ue_id=u,
                r_bi=float(h_vec[3 * u]),
                rdot_bi=float(h_vec[3 * u + 1]),
                theta=float(h_vec[3 * u + 2]),
                power_db=30.0,
            )
            for u in (0, 1)
        }
        p_hat, _ = localize_3d(
            dets,
            ues_m,
            gnb_m,
            e_axis,
            sigma_r_bi_m=params.sigma_r_bi_m,
            sigma_theta_rad=params.sigma_theta_rad,
            r_max_m=r_max_m,
            max_altitude_m=params.max_altitude_m,
        )
        np.testing.assert_allclose(p_hat, p_true, atol=1e-2)

    def test_requires_at_least_two_ues(self) -> None:
        cfg = load_scenario("S1")
        gnb_m, ues_m, e_axis, r_max_m = _load_geometry(cfg)
        params = _load_tracker_params(cfg)
        one_det = {
            0: Detection(cpi=0, ue_id=0, r_bi=1200.0, rdot_bi=-5.0, theta=0.1, power_db=20.0)
        }
        with pytest.raises(ValueError, match="at least 2 UEs"):
            localize_3d(
                one_det,
                ues_m,
                gnb_m,
                e_axis,
                sigma_r_bi_m=params.sigma_r_bi_m,
                sigma_theta_rad=params.sigma_theta_rad,
                r_max_m=r_max_m,
                max_altitude_m=params.max_altitude_m,
            )


class TestTrackPhysicsAndTiming:
    def test_noiseless_level_flight_recovers_exact_end_cpi_state(self) -> None:
        """Detections are mid-CPI (cpi + 0.5)*T; emitted Tracks must be end-CPI (cpi + 1)*T."""
        cfg = load_scenario("S1")
        cpi_s = cpi_duration_s(cfg)
        start_m = (500.0, 400.0, 120.0)
        vel_mps = (-4.0, -5.0, 0.0)
        n_cpi = 20

        dets = _synthetic_detections(cfg, start_m, vel_mps, list(range(n_cpi)))
        tracks = track(dets, cfg)

        assert len(tracks) == n_cpi
        assert all(isinstance(tr, Track) for tr in tracks)
        assert [tr.cpi for tr in tracks] == list(range(n_cpi))
        assert {tr.track_id for tr in tracks} == {0}

        for tr in tracks:
            t_end = (tr.cpi + 1) * cpi_s
            t_mid = (tr.cpi + 0.5) * cpi_s
            p_end = np.array(start_m) + t_end * np.array(vel_mps)
            p_mid = np.array(start_m) + t_mid * np.array(vel_mps)
            np.testing.assert_allclose([tr.x, tr.y, tr.z], p_end, atol=0.1)
            np.testing.assert_allclose([tr.vx, tr.vy, tr.vz], vel_mps, atol=0.1)
            # Half-CPI displacement is 0.16 * sqrt(41) ~= 1.02 m -> distinguishes end-CPI from mid-CPI
            assert math.hypot(tr.x - p_mid[0], tr.y - p_mid[1]) > 0.9

    def test_noiseless_climbing_uav_converges_to_3d_position_and_vz(self) -> None:
        """EKF learns uninitialized vertical velocity vz over consecutive CPIs."""
        cfg = load_scenario("S1")
        cpi_s = cpi_duration_s(cfg)
        start_m = (500.0, 400.0, 90.0)
        vel_mps = (-4.0, -5.0, 1.5)
        n_cpi = 70

        dets = _synthetic_detections(cfg, start_m, vel_mps, list(range(n_cpi)))
        tracks = track(dets, cfg)

        assert len(tracks) == n_cpi
        assert {tr.track_id for tr in tracks} == {0}
        for tr in tracks[50:]:
            t_end = (tr.cpi + 1) * cpi_s
            p_end = np.array(start_m) + t_end * np.array(vel_mps)
            np.testing.assert_allclose([tr.x, tr.y, tr.z], p_end, atol=0.5)
            np.testing.assert_allclose([tr.vx, tr.vy, tr.vz], vel_mps, atol=0.2)

    def test_noisy_fixed_seed_ekf_reduces_error_below_thresholds(self) -> None:
        """With realistic measurement noise (seed 7), EKF meets accuracy targets and beats raw."""
        cfg = load_scenario("S1")
        cpi_s = cpi_duration_s(cfg)
        gnb_m, ues_m, e_axis, r_max_m = _load_geometry(cfg)
        params = _load_tracker_params(cfg)
        start_m = (400.0, 680.0, 120.0)
        vel_mps = (-2.0, -6.7, 0.0)
        n_cpi = 100

        rng = np.random.default_rng(7)
        noise_std = (0.5, 0.25, 0.01)
        dets = _synthetic_detections(
            cfg, start_m, vel_mps, list(range(n_cpi)), noise_std=noise_std, rng=rng
        )
        tracks = track(dets, cfg)
        assert len(tracks) == n_cpi
        assert {tr.track_id for tr in tracks} == {0}

        # Compare against raw per-CPI localize_3d
        by_cpi: dict[int, dict[int, Detection]] = {}
        for d in dets:
            by_cpi.setdefault(d.cpi, {})[d.ue_id] = d

        raw_h_err, raw_z_err = [], []
        ekf_h_err, ekf_z_err = [], []
        for tr in tracks:
            p_raw, _ = localize_3d(
                by_cpi[tr.cpi],
                ues_m,
                gnb_m,
                e_axis,
                sigma_r_bi_m=params.sigma_r_bi_m,
                sigma_theta_rad=params.sigma_theta_rad,
                r_max_m=r_max_m,
                max_altitude_m=params.max_altitude_m,
            )
            p_mid = np.array(start_m) + (tr.cpi + 0.5) * cpi_s * np.array(vel_mps)
            p_end = np.array(start_m) + (tr.cpi + 1) * cpi_s * np.array(vel_mps)
            raw_h_err.append(math.hypot(p_raw[0] - p_mid[0], p_raw[1] - p_mid[1]))
            raw_z_err.append(abs(p_raw[2] - p_mid[2]))
            ekf_h_err.append(math.hypot(tr.x - p_end[0], tr.y - p_end[1]))
            ekf_z_err.append(abs(tr.z - p_end[2]))

        raw_h_rmse = float(np.sqrt(np.mean(np.square(raw_h_err))))
        raw_z_rmse = float(np.sqrt(np.mean(np.square(raw_z_err))))
        ekf_h_rmse = float(np.sqrt(np.mean(np.square(ekf_h_err))))
        ekf_z_rmse = float(np.sqrt(np.mean(np.square(ekf_z_err))))

        # Proposed thresholds for synthetic measurement noise: horizontal < 5 m, altitude < 15 m
        assert ekf_h_rmse < 5.0
        assert ekf_z_rmse < 15.0
        assert ekf_h_rmse < raw_h_rmse
        assert ekf_z_rmse < raw_z_rmse


class TestTrackLifecycleAndRobustness:
    def test_empty_detections_returns_empty_list(self) -> None:
        cfg = load_scenario("S1")
        assert track([], cfg) == []

    def test_single_ue_only_without_active_track_does_not_fabricate_track(self) -> None:
        cfg = load_scenario("S1")
        dets = _synthetic_detections(
            cfg,
            (500.0, 300.0, 100.0),
            (-4.0, -2.0, 0.0),
            [0, 1, 2],
            ue_subset_by_cpi={0: [0], 1: [1], 2: [0]},
        )
        assert track(dets, cfg) == []

    def test_single_ue_dropout_mid_track_updates_smoothly_without_breaking_id(self) -> None:
        cfg = load_scenario("S1")
        cpi_s = cpi_duration_s(cfg)
        start_m = (500.0, 300.0, 100.0)
        vel_mps = (-4.0, -3.0, 0.0)
        ue_subset = {c: [0, 1] for c in range(10)}
        ue_subset[4] = [0]
        ue_subset[5] = [1]

        dets = _synthetic_detections(
            cfg, start_m, vel_mps, list(range(10)), ue_subset_by_cpi=ue_subset
        )
        tracks = track(dets, cfg)

        assert [tr.cpi for tr in tracks] == list(range(10))
        assert {tr.track_id for tr in tracks} == {0}
        for tr in tracks:
            p_end = np.array(start_m) + (tr.cpi + 1) * cpi_s * np.array(vel_mps)
            assert math.hypot(tr.x - p_end[0], tr.y - p_end[1]) < 1.0

    def test_gap_drops_track_and_reacquisition_allocates_new_track_id(self) -> None:
        cfg = load_scenario("S1")
        dets = _synthetic_detections(
            cfg,
            (500.0, 300.0, 100.0),
            (-4.0, -3.0, 0.0),
            [0, 1, 2, 5, 6, 7],
        )
        tracks = track(dets, cfg)

        assert [(tr.track_id, tr.cpi) for tr in tracks] == [
            (0, 0),
            (0, 1),
            (0, 2),
            (1, 5),
            (1, 6),
            (1, 7),
        ]

    def test_prefers_strongest_detection_when_multiple_peaks_per_ue(self) -> None:
        cfg = load_scenario("S1")
        dets = _synthetic_detections(cfg, (500.0, 300.0, 100.0), (-4.0, -3.0, 0.0), [0, 1])
        # Inject weaker bogus detections both before and after true detection
        bogus_pre = Detection(cpi=0, ue_id=0, r_bi=3000.0, rdot_bi=40.0, theta=-1.0, power_db=5.0)
        bogus_post = Detection(cpi=0, ue_id=1, r_bi=3200.0, rdot_bi=35.0, theta=1.0, power_db=6.0)
        tracks = track([bogus_pre, *dets, bogus_post], cfg)
        assert len(tracks) == 2
        assert abs(tracks[0].x - 500.0) < 2.0

    def test_mahalanobis_gate_breaks_track_on_large_jump_and_reinits(self) -> None:
        cfg = load_scenario("S1")
        dets_a = _synthetic_detections(cfg, (500.0, 300.0, 100.0), (-2.0, -2.0, 0.0), [0, 1, 2])
        # Jump 900 m away at CPI 3-4: must fail gate and start track_id = 1
        dets_b = _synthetic_detections(cfg, (1400.0, 300.0, 100.0), (-2.0, -2.0, 0.0), [3, 4])
        tracks = track(dets_a + dets_b, cfg)

        assert [(tr.track_id, tr.cpi) for tr in tracks] == [
            (0, 0),
            (0, 1),
            (0, 2),
            (1, 3),
            (1, 4),
        ]

    def test_ekf_covariance_stays_symmetric_positive_definite(self) -> None:
        """EKF covariance P must remain symmetric positive-definite across 2-UE and 1-UE updates."""
        cfg = load_scenario("S1")
        cpi_s = cpi_duration_s(cfg)
        gnb_m, ues_m, e_axis, _ = _load_geometry(cfg)
        params = _load_tracker_params(cfg)
        f_step, q_step = _transition_matrices(
            cpi_s, params.process_accel_xy_mps2, params.process_accel_z_mps2
        )
        x = np.array([450.0, 320.0, 120.0, -3.0, -5.0, 0.0], dtype=np.float64)
        p_cov = np.diag([params.init_pos_std_m**2] * 3 + [params.init_vel_std_mps**2] * 3)
        rng = np.random.default_rng(7)

        for step in range(25):
            x_pred = f_step @ x
            p_pred = f_step @ p_cov @ f_step.T + q_step
            ue_ids = [0, 1] if step % 3 != 0 else [step % 2]
            h_pred, h_jac = measurement_model(x_pred, ues_m, gnb_m, e_axis, ue_ids)
            r_diag = np.tile(
                [params.sigma_r_bi_m**2, params.sigma_rdot_bi_mps**2, params.sigma_theta_rad**2],
                len(ue_ids),
            )
            z_vec = h_pred + rng.normal(0.0, np.sqrt(r_diag))
            x, p_cov, _ = _ekf_update(
                x_pred,
                p_pred,
                z_vec,
                h_pred,
                h_jac,
                np.diag(r_diag),
                max_altitude_m=params.max_altitude_m,
            )
            np.testing.assert_allclose(p_cov, p_cov.T, atol=1e-12)
            eigvals = np.linalg.eigvalsh(p_cov)
            assert float(eigvals.min()) > 0.0

    def test_altitude_avoids_underground_mirror_flip_under_long_range_doppler_bias(self) -> None:
        """Constrained EKF update keeps mid-CPI altitude in [0, max_altitude_m] without clipping output."""
        cfg = load_scenario("S1")
        cpi_s = cpi_duration_s(cfg)
        half_cpi_s = 0.5 * cpi_s
        gnb_m, ues_m, e_axis, _ = _load_geometry(cfg)
        p0 = np.array([1250.0, 1250.0, 100.0])
        v0 = np.array([-7.0, 0.0, 0.0])
        dets = []
        for cpi in range(100):
            state = np.concatenate([p0 + (cpi + 0.5) * cpi_s * v0, v0])
            h_vec, _ = measurement_model(state, ues_m, gnb_m, e_axis, [0, 1])
            for u in (0, 1):
                dets.append(
                    Detection(
                        cpi=cpi,
                        ue_id=u,
                        r_bi=float(h_vec[3 * u]),
                        rdot_bi=float(h_vec[3 * u + 1]) - 0.14,  # simulates #94 wideband bias
                        theta=float(h_vec[3 * u + 2]),
                        power_db=30.0,
                    )
                )
        tracks = track(dets, cfg)
        assert len(tracks) == 100
        # Mid-CPI posterior state (tr.z - 0.5 * T * tr.vz) stays inside physical bounds
        # without silently clipping the linearly propagated end-CPI track output.
        z_mids = [tr.z - half_cpi_s * tr.vz for tr in tracks]
        assert min(z_mids) >= -1e-12
        assert max(z_mids) <= cfg["tracker"]["max_altitude_m"] + 1e-12
        assert min(tr.z for tr in tracks) > -5.0

    def test_make_track_at_cpi_end_propagates_without_silent_altitude_clip(self) -> None:
        """End-CPI output must propagate linearly without silently clipping altitude z."""
        x_low = np.array([100.0, 200.0, 0.2, 1.0, -2.0, -5.0], dtype=np.float64)
        tr_low = _make_track_at_cpi_end(0, 3, x_low, half_cpi_s=0.16)
        assert tr_low.z == pytest.approx(0.2 + 0.16 * (-5.0), abs=1e-12)

        x_high = np.array([100.0, 200.0, 499.8, 0.0, 0.0, 5.0], dtype=np.float64)
        tr_high = _make_track_at_cpi_end(1, 4, x_high, half_cpi_s=0.16)
        assert tr_high.z == pytest.approx(499.8 + 0.16 * 5.0, abs=1e-12)

    def test_mahalanobis_gate_single_ue_outlier_drops_without_fabricating(self) -> None:
        cfg = load_scenario("S1")
        dets = _synthetic_detections(cfg, (500.0, 300.0, 100.0), (-2.0, -2.0, 0.0), [0, 1])
        outlier = Detection(cpi=2, ue_id=0, r_bi=4000.0, rdot_bi=30.0, theta=-1.2, power_db=25.0)
        tracks = track([*dets, outlier], cfg)
        assert [(tr.track_id, tr.cpi) for tr in tracks] == [(0, 0), (0, 1)]


class TestConfigAndInputValidation:
    def test_missing_tracker_section_raises(self) -> None:
        cfg = load_scenario("S1")
        del cfg["tracker"]
        with pytest.raises(KeyError, match="tracker"):
            track([], cfg)

    def test_non_mapping_tracker_section_raises(self) -> None:
        cfg = load_scenario("S1")
        cfg["tracker"] = "bad"
        with pytest.raises(TypeError, match="mapping"):
            track([], cfg)

    @pytest.mark.parametrize(
        "missing_key",
        [
            "sigma_r_bi_m",
            "sigma_rdot_bi_mps",
            "sigma_theta_rad",
            "process_accel_xy_mps2",
            "process_accel_z_mps2",
            "init_pos_std_m",
            "init_vel_std_mps",
            "max_altitude_m",
            "gate_mahalanobis",
        ],
    )
    def test_missing_required_tracker_key_raises(self, missing_key: str) -> None:
        cfg = load_scenario("S1")
        del cfg["tracker"][missing_key]
        with pytest.raises(KeyError, match=missing_key):
            track([], cfg)

    @pytest.mark.parametrize("bad_val", [True, "5.0"])
    def test_non_numeric_tracker_param_raises_type_error(self, bad_val: Any) -> None:
        cfg = load_scenario("S1")
        cfg["tracker"]["sigma_r_bi_m"] = bad_val
        with pytest.raises(TypeError, match="sigma_r_bi_m"):
            track([], cfg)

    @pytest.mark.parametrize("bad_val", [0.0, -1.0, float("nan"), float("inf")])
    def test_non_positive_or_non_finite_tracker_param_raises_value_error(
        self, bad_val: float
    ) -> None:
        cfg = load_scenario("S1")
        cfg["tracker"]["sigma_r_bi_m"] = bad_val
        with pytest.raises(ValueError, match="sigma_r_bi_m"):
            track([], cfg)

    def test_out_of_range_ue_id_raises(self) -> None:
        cfg = load_scenario("S1")
        bad_det = Detection(cpi=0, ue_id=9, r_bi=1000.0, rdot_bi=0.0, theta=0.0, power_db=20.0)
        with pytest.raises(ValueError, match="ue_id=9"):
            track([bad_det], cfg)

    def test_invalid_channel_geometry_raises(self) -> None:
        base = load_scenario("S1")

        cfg1 = copy.deepcopy(base)
        cfg1["channel"]["gnb_m"] = [0.0, 0.0]
        with pytest.raises(ValueError, match="gnb_m"):
            track([], cfg1)

        cfg2 = copy.deepcopy(base)
        cfg2["channel"]["ues_m"] = []
        with pytest.raises(ValueError, match="ues_m"):
            track([], cfg2)

        cfg3 = copy.deepcopy(base)
        cfg3["channel"]["antenna_axis"] = [0.0, 0.0, 0.0]
        with pytest.raises(ValueError, match="antenna_axis"):
            track([], cfg3)


class TestEndToEndShortS1:
    def test_pipeline_short_s1_seed7_produces_accurate_horizontal_track(self) -> None:
        """Real simulate -> detect -> track on first 10 CPIs of S1 (seed 7)."""
        from airguard.pipeline import run

        cfg = load_scenario("S1")
        cfg["scenario"]["duration_s"] = 3.2  # 10 CPIs
        res = run(cfg)
        cpi_s = cpi_duration_s(cfg)

        assert res.n_cpi == 10
        assert len(res.tracks) == 10
        assert {tr.track_id for tr in res.tracks} == {0}

        h_errs = []
        z_errs = []
        for tr in res.tracks:
            p_true, _ = scenario_trajectory(cfg, (tr.cpi + 1) * cpi_s)
            h_errs.append(math.hypot(tr.x - p_true[0], tr.y - p_true[1]))
            z_errs.append(abs(tr.z - p_true[2]))
        h_rmse = float(np.sqrt(np.mean(np.square(h_errs))))
        z_rmse = float(np.sqrt(np.mean(np.square(z_errs))))
        assert h_rmse < 5.0
        assert z_rmse < 20.0
