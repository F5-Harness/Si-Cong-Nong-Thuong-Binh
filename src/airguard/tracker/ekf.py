"""Single-target 3D bistatic localization (Gauss-Newton) and 6D EKF tracker (#83).

Conventions aligned with ``docs/math/channel.md`` and ``docs/data-contract.md``:

* State vector ``x = [x, y, z, vx, vy, vz]^T`` in local ENU coordinates (m, m/s).
* Measurements ``Detection(cpi, ue_id, r_bi, rdot_bi, theta, power_db)`` refer to
  **mid-CPI** ``t_mid = (cpi + 0.5) * cpi_s``; emitted ``Track`` states are propagated
  forward by ``+0.5 * cpi_s`` to **end-CPI** ``t_end = (cpi + 1) * cpi_s``.
* Nonlinear measurement model uses the exact 3D ULA cone angle
  ``sin(theta) = ((p - p_gNB) . e_axis) / ||p - p_gNB||`` (Gurung et al. 2026,
  arXiv:2608.05826, Sec. III-A & Sec. V-E; MULTI-SCOUT 2025, arXiv:2507.02613).
* Track lifecycle (#60): CPIs of a single ``track_id`` are strictly contiguous; a
  dropped track is never resurrected and re-acquisition allocates a new ``track_id``.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.constants import c
from scipy.optimize import least_squares

from airguard.io.config import cpi_duration_s
from airguard.types import Detection, Track

_INIT_ALTITUDES_M = (10.0, 60.0, 160.0)
_VEL_RIDGE_LAMBDA = 1e-4


@dataclass(frozen=True, slots=True)
class _TrackerParams:
    sigma_r_bi_m: float
    sigma_rdot_bi_mps: float
    sigma_theta_rad: float
    process_accel_xy_mps2: float
    process_accel_z_mps2: float
    init_pos_std_m: float
    init_vel_std_mps: float
    max_altitude_m: float
    gate_mahalanobis: float


def _positive_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise TypeError(f"{name} must be a real number, got {type(value).__name__} {value!r}")
    result = float(value)
    if not math.isfinite(result) or result <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {value!r}")
    return result


def _load_tracker_params(cfg: Mapping[str, Any]) -> _TrackerParams:
    if "tracker" not in cfg or cfg["tracker"] is None:
        raise KeyError("Missing required config section 'tracker'")
    tr = cfg["tracker"]
    if not isinstance(tr, Mapping):
        raise TypeError(f"cfg['tracker'] must be a mapping, got {type(tr).__name__}")

    def req(key: str) -> float:
        if key not in tr or tr[key] is None:
            raise KeyError(f"Missing required config key 'tracker.{key}'")
        return _positive_float(f"tracker.{key}", tr[key])

    return _TrackerParams(
        sigma_r_bi_m=req("sigma_r_bi_m"),
        sigma_rdot_bi_mps=req("sigma_rdot_bi_mps"),
        sigma_theta_rad=req("sigma_theta_rad"),
        process_accel_xy_mps2=req("process_accel_xy_mps2"),
        process_accel_z_mps2=req("process_accel_z_mps2"),
        init_pos_std_m=req("init_pos_std_m"),
        init_vel_std_mps=req("init_vel_std_mps"),
        max_altitude_m=req("max_altitude_m"),
        gate_mahalanobis=req("gate_mahalanobis"),
    )


def _load_geometry(
    cfg: Mapping[str, Any],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], float]:
    ch = cfg["channel"]
    gnb_m = np.asarray(ch["gnb_m"], dtype=np.float64)
    ues_m = np.asarray(ch["ues_m"], dtype=np.float64)
    axis = np.asarray(ch["antenna_axis"], dtype=np.float64)
    if gnb_m.shape != (3,) or not np.all(np.isfinite(gnb_m)):
        raise ValueError(f"channel.gnb_m must be a finite 3D vector, got {gnb_m!r}")
    if (
        ues_m.ndim != 2
        or ues_m.shape[1] != 3
        or ues_m.shape[0] < 1
        or not np.all(np.isfinite(ues_m))
    ):
        raise ValueError(f"channel.ues_m must have shape (U >= 1, 3), got {ues_m.shape}")
    axis_norm = float(np.linalg.norm(axis))
    if axis.shape != (3,) or not np.all(np.isfinite(axis)) or axis_norm <= 0.0:
        raise ValueError(f"channel.antenna_axis must be a finite non-zero 3D vector, got {axis!r}")
    e_axis = axis / axis_norm
    tone_spacing_hz = _positive_float("channel.tone_spacing_hz", ch["tone_spacing_hz"])
    r_max_m = c / tone_spacing_hz
    return gnb_m, ues_m, e_axis, r_max_m


def measurement_model(
    state: NDArray[np.float64],
    ues_m: NDArray[np.float64],
    gnb_m: NDArray[np.float64],
    e_axis: NDArray[np.float64],
    ue_ids: Sequence[int],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Evaluate nonlinear measurement vector ``h(x)`` and analytical Jacobian ``H = dh/dx``.

    For each ``u`` in ``ue_ids``, appends 3 scalar measurements ``[r_bi_u, rdot_bi_u, theta_u]``.

    Args:
        state: 6D state ``[x, y, z, vx, vy, vz]`` (m, m/s).
        ues_m: UE positions, shape ``(U, 3)`` (m).
        gnb_m: gNB position, shape ``(3,)`` (m).
        e_axis: Unit ULA axis vector, shape ``(3,)``.
        ue_ids: Ordered UE indices observed at this CPI.

    Returns:
        ``(h_vec, H_mat)`` with shapes ``(3 * len(ue_ids),)`` and ``(3 * len(ue_ids), 6)``.
    """
    p = state[:3]
    v = state[3:]
    d_g = p - gnb_m
    r2 = float(np.linalg.norm(d_g))
    if r2 <= 1e-9:
        raise ValueError("State coincides with gNB position")
    u2 = d_g / r2

    s_raw = float(np.dot(d_g, e_axis) / r2)
    s_clipped = float(np.clip(s_raw, -1.0, 1.0))
    theta = math.asin(s_clipped)
    cos_theta = math.sqrt(max(1.0 - s_clipped * s_clipped, 1e-12))
    dtheta_dp = (e_axis - s_clipped * u2) / (r2 * cos_theta)

    # Perpendicular projection of v onto plane normal to u2
    dv_gnb_dp = (v - float(np.dot(v, u2)) * u2) / r2

    m_dim = 3 * len(ue_ids)
    h_vec = np.empty(m_dim, dtype=np.float64)
    h_jac = np.zeros((m_dim, 6), dtype=np.float64)

    for idx, u in enumerate(ue_ids):
        d_u = p - ues_m[u]
        r1 = float(np.linalg.norm(d_u))
        if r1 <= 1e-9:
            raise ValueError(f"State coincides with UE {u} position")
        u1 = d_u / r1
        u_sum = u1 + u2
        dv_ue_dp = (v - float(np.dot(v, u1)) * u1) / r1

        base = 3 * idx
        h_vec[base] = r1 + r2
        h_vec[base + 1] = float(np.dot(v, u_sum))
        h_vec[base + 2] = theta

        h_jac[base, :3] = u_sum
        h_jac[base + 1, :3] = dv_ue_dp + dv_gnb_dp
        h_jac[base + 1, 3:] = u_sum
        h_jac[base + 2, :3] = dtheta_dp

    return h_vec, h_jac


def localize_3d(
    dets_by_ue: Mapping[int, Detection],
    ues_m: NDArray[np.float64],
    gnb_m: NDArray[np.float64],
    e_axis: NDArray[np.float64],
    *,
    sigma_r_bi_m: float,
    sigma_theta_rad: float,
    r_max_m: float,
    max_altitude_m: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Estimate initial 3D position ``p`` (m) and velocity ``v`` (m/s) from >= 2 UE detections.

    Solves bounded nonlinear least squares (Trust-Region Reflective Gauss-Newton) in the
    physical half-space ``x >= gnb_m[0] + 1.0, 0 <= z <= max_altitude_m`` (aligned with
    ``docs/math/channel.md`` Sec. 7.1 item 4, which assumes the UAV stays in ``x > 0``
    east of the gNB), then solves regularized linear least squares for horizontal velocity
    from bistatic range rates ``rdot_bi``.
    """
    ue_ids = sorted(dets_by_ue)
    if len(ue_ids) < 2:
        raise ValueError(f"3D localization requires at least 2 UEs, got {len(ue_ids)}")
    if r_max_m <= 1.0:
        raise ValueError(f"r_max_m must be > 1.0 m, got {r_max_m!r}")

    r_obs = np.array([dets_by_ue[u].r_bi for u in ue_ids], dtype=np.float64)
    rdot_obs = np.array([dets_by_ue[u].rdot_bi for u in ue_ids], dtype=np.float64)
    theta_obs = np.array([dets_by_ue[u].theta for u in ue_ids], dtype=np.float64)
    # Power-weighted mean theta for initial guess (shifted by max dB to prevent overflow/underflow)
    power_db = np.array([dets_by_ue[u].power_db for u in ue_ids], dtype=np.float64)
    weights = 10.0 ** np.clip((power_db - float(np.max(power_db))) / 10.0, -300.0, 0.0)
    sin_guess = float(np.clip(np.sum(weights * np.sin(theta_obs)) / np.sum(weights), -0.98, 0.98))
    cos_guess = math.sqrt(max(1.0 - sin_guess * sin_guess, 0.04))

    inv_sr = 1.0 / sigma_r_bi_m
    inv_st = 1.0 / sigma_theta_rad
    # Estimate rough slant distance R2 from average bistatic range
    baselines = np.linalg.norm(ues_m[ue_ids] - gnb_m, axis=-1)
    r2_guess = float(np.clip(0.5 * np.mean(r_obs - 0.5 * baselines), 50.0, 0.5 * r_max_m))

    def residuals(p: NDArray[np.float64]) -> NDArray[np.float64]:
        d_g = p - gnb_m
        r2 = max(float(np.linalg.norm(d_g)), 1e-6)
        s = float(np.clip(np.dot(d_g, e_axis) / r2, -1.0, 1.0))
        theta_pred = math.asin(s)
        r1s = np.linalg.norm(p - ues_m[ue_ids], axis=-1)
        res_r = (r1s + r2 - r_obs) * inv_sr
        res_t = (theta_pred - theta_obs) * inv_st
        return np.concatenate([res_r, res_t])

    def jacobian(p: NDArray[np.float64]) -> NDArray[np.float64]:
        d_g = p - gnb_m
        r2 = max(float(np.linalg.norm(d_g)), 1e-6)
        u2 = d_g / r2
        s = float(np.clip(np.dot(d_g, e_axis) / r2, -1.0, 1.0))
        cos_t = math.sqrt(max(1.0 - s * s, 1e-12))
        dtheta_dp = (e_axis - s * u2) / (r2 * cos_t)

        d_u = p - ues_m[ue_ids]
        r1s = np.maximum(np.linalg.norm(d_u, axis=-1), 1e-6)
        u1s = d_u / r1s[:, np.newaxis]

        n_u = len(ue_ids)
        jac = np.empty((2 * n_u, 3), dtype=np.float64)
        jac[:n_u] = (u1s + u2) * inv_sr
        jac[n_u:] = dtheta_dp * inv_st
        return jac

    lower = np.array([gnb_m[0] + 1.0, gnb_m[1] - r_max_m, 0.0], dtype=np.float64)
    upper = np.array([gnb_m[0] + r_max_m, gnb_m[1] + r_max_m, max_altitude_m], dtype=np.float64)

    # Unit vector perpendicular to e_axis in the horizontal plane with positive x component
    ref_x = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    perp = ref_x - float(np.dot(ref_x, e_axis)) * e_axis
    perp_norm = float(np.linalg.norm(perp))
    if perp_norm <= 1e-9:
        ref_y = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        perp = ref_y - float(np.dot(ref_y, e_axis)) * e_axis
        perp_norm = float(np.linalg.norm(perp))
    e_perp = perp / perp_norm

    best_sol = None
    for z0 in _INIT_ALTITUDES_M:
        z_clamped = min(z0, max_altitude_m)
        horiz = math.sqrt(max(r2_guess * r2_guess - (z_clamped - gnb_m[2]) ** 2, 100.0))
        guess_vec = horiz * (cos_guess * e_perp + sin_guess * e_axis)
        x0 = np.array(
            [
                np.clip(gnb_m[0] + guess_vec[0], lower[0], upper[0]),
                np.clip(gnb_m[1] + guess_vec[1], lower[1], upper[1]),
                z_clamped,
            ],
            dtype=np.float64,
        )
        sol = least_squares(
            residuals, x0, jac=jacobian, bounds=(lower, upper), method="trf", ftol=1e-10, xtol=1e-10
        )
        if best_sol is None or sol.cost < best_sol.cost:
            best_sol = sol

    assert best_sol is not None
    p_hat = best_sol.x.astype(np.float64)

    # Estimate horizontal velocity from bistatic range rates A_xy @ v_xy = rdot_obs
    d_g = p_hat - gnb_m
    u2 = d_g / max(float(np.linalg.norm(d_g)), 1e-6)
    d_u = p_hat - ues_m[ue_ids]
    u1s = d_u / np.maximum(np.linalg.norm(d_u, axis=-1), 1e-6)[:, np.newaxis]
    a_xy = (u1s + u2)[:, :2]  # (U, 2)
    gram_xy = a_xy.T @ a_xy + _VEL_RIDGE_LAMBDA * np.eye(2)
    v_xy = np.linalg.solve(gram_xy, a_xy.T @ rdot_obs)
    v_hat = np.array([float(v_xy[0]), float(v_xy[1]), 0.0], dtype=np.float64)
    return p_hat, v_hat


def _transition_matrices(
    dt: float, accel_xy: float, accel_z: float
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Constant-velocity state transition ``F(dt)`` and process noise ``Q(dt)`` (6x6)."""
    f_mat = np.eye(6, dtype=np.float64)
    f_mat[0, 3] = dt
    f_mat[1, 4] = dt
    f_mat[2, 5] = dt

    dt2 = dt * dt
    dt3 = dt2 * dt
    dt4 = dt2 * dt2
    q_mat = np.zeros((6, 6), dtype=np.float64)
    for axis_idx, sigma_a in enumerate((accel_xy, accel_xy, accel_z)):
        var_a = sigma_a * sigma_a
        p_idx, v_idx = axis_idx, axis_idx + 3
        q_mat[p_idx, p_idx] = 0.25 * dt4 * var_a
        q_mat[p_idx, v_idx] = 0.5 * dt3 * var_a
        q_mat[v_idx, p_idx] = 0.5 * dt3 * var_a
        q_mat[v_idx, v_idx] = dt2 * var_a
    return f_mat, q_mat


def _ekf_update(
    x_pred: NDArray[np.float64],
    p_pred: NDArray[np.float64],
    z_vec: NDArray[np.float64],
    h_pred: NDArray[np.float64],
    h_jac: NDArray[np.float64],
    r_mat: NDArray[np.float64],
    *,
    max_altitude_m: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64], float]:
    """Single Joseph-form EKF measurement update with physical altitude state projection."""
    innov = z_vec - h_pred
    s_mat = h_jac @ p_pred @ h_jac.T + r_mat
    d2 = float(innov @ np.linalg.solve(s_mat, innov))

    k_gain = np.linalg.solve(s_mat, h_jac @ p_pred).T
    x_upd = x_pred + k_gain @ innov
    ikh = np.eye(6, dtype=np.float64) - k_gain @ h_jac
    p_upd = ikh @ p_pred @ ikh.T + k_gain @ r_mat @ k_gain.T
    p_upd = 0.5 * (p_upd + p_upd.T)

    # Constrained state projection onto physical airspace z in [0, max_altitude_m]
    # prevents underground mirror flip at long range (Simon 2010, IET CTA Sec. 3.2).
    if x_upd[2] < 0.0:
        x_upd[2] = 0.0
        if x_upd[5] < 0.0:
            x_upd[5] = 0.0
    elif x_upd[2] > max_altitude_m:
        x_upd[2] = max_altitude_m
        if x_upd[5] > 0.0:
            x_upd[5] = 0.0

    return x_upd, p_upd, d2


def _make_track_at_cpi_end(
    track_id: int,
    cpi: int,
    x_mid: NDArray[np.float64],
    half_cpi_s: float,
    max_altitude_m: float,
) -> Track:
    """Propagate mid-CPI state ``x_mid`` forward by ``+0.5 * cpi_s`` to end-CPI."""
    p_end = x_mid[:3] + half_cpi_s * x_mid[3:]
    p_end[2] = float(np.clip(p_end[2], 0.0, max_altitude_m))
    v_end = x_mid[3:]
    return Track(
        track_id=track_id,
        cpi=cpi,
        x=float(p_end[0]),
        y=float(p_end[1]),
        z=float(p_end[2]),
        vx=float(v_end[0]),
        vy=float(v_end[1]),
        vz=float(v_end[2]),
    )


def track(detections: Sequence[Detection], cfg: Mapping[str, Any]) -> list[Track]:
    """Track a UAV in 3D ENU from multi-CPI detections using Gauss-Newton + 6D EKF.

    Args:
        detections: Sequence of :class:`~airguard.types.Detection` from ``detect()``,
            with measurements referenced at mid-CPI ``(cpi + 0.5) * cpi_s``.
        cfg: Merged scenario configuration from ``airguard.io.config.load_scenario``.

    Returns:
        List of :class:`~airguard.types.Track` ordered by ``cpi``, with state estimated
        at end-CPI ``(cpi + 1) * cpi_s``. Each ``track_id`` has strictly contiguous CPIs
        and is never reused after dropout.

    Raises:
        KeyError, TypeError, ValueError: Missing/invalid config or detection with
            ``ue_id`` outside ``channel.ues_m``.
    """
    params = _load_tracker_params(cfg)
    gnb_m, ues_m, e_axis, r_max_m = _load_geometry(cfg)
    cpi_s = cpi_duration_s(cfg)
    half_cpi_s = 0.5 * cpi_s
    num_ues = ues_m.shape[0]

    if not detections:
        return []

    # Group detections by CPI, retaining strongest detection per UE (single-UAV v1)
    by_cpi: dict[int, dict[int, Detection]] = {}
    for d in detections:
        if d.ue_id >= num_ues:
            raise ValueError(f"Detection ue_id={d.ue_id} out of range for {num_ues} configured UEs")
        ue_map = by_cpi.setdefault(d.cpi, {})
        prev = ue_map.get(d.ue_id)
        if prev is None or d.power_db > prev.power_db:
            ue_map[d.ue_id] = d

    min_cpi = min(by_cpi)
    max_cpi = max(by_cpi)
    f_step, q_step = _transition_matrices(
        cpi_s, params.process_accel_xy_mps2, params.process_accel_z_mps2
    )
    p_init_diag = np.array(
        [
            params.init_pos_std_m**2,
            params.init_pos_std_m**2,
            params.init_pos_std_m**2,
            params.init_vel_std_mps**2,
            params.init_vel_std_mps**2,
            params.init_vel_std_mps**2,
        ],
        dtype=np.float64,
    )

    tracks: list[Track] = []
    next_track_id = 0
    active_id: int | None = None
    x_mid: NDArray[np.float64] | None = None
    p_cov: NDArray[np.float64] | None = None

    def start_new_track(cpi_idx: int, ue_map: Mapping[int, Detection]) -> None:
        nonlocal next_track_id, active_id, x_mid, p_cov
        p0, v0 = localize_3d(
            ue_map,
            ues_m,
            gnb_m,
            e_axis,
            sigma_r_bi_m=params.sigma_r_bi_m,
            sigma_theta_rad=params.sigma_theta_rad,
            r_max_m=r_max_m,
            max_altitude_m=params.max_altitude_m,
        )
        x_mid = np.concatenate([p0, v0])
        p_cov = np.diag(p_init_diag)
        active_id = next_track_id
        next_track_id += 1
        tracks.append(
            _make_track_at_cpi_end(active_id, cpi_idx, x_mid, half_cpi_s, params.max_altitude_m)
        )

    for cpi_idx in range(min_cpi, max_cpi + 1):
        ue_map = by_cpi.get(cpi_idx)
        if not ue_map:
            # No detections at this CPI: drop active track rather than fabricating positions
            active_id = None
            x_mid = None
            p_cov = None
            continue

        if active_id is None:
            if len(ue_map) >= 2:
                start_new_track(cpi_idx, ue_map)
            # Single-UE detection with no active track cannot resolve 3D position: skip
            continue

        assert x_mid is not None and p_cov is not None
        # Predict from (cpi - 1) mid-CPI to cpi mid-CPI
        x_pred = f_step @ x_mid
        p_pred = f_step @ p_cov @ f_step.T + q_step

        ue_ids = sorted(ue_map)
        z_vec = np.empty(3 * len(ue_ids), dtype=np.float64)
        r_diag = np.empty(3 * len(ue_ids), dtype=np.float64)
        for idx, u in enumerate(ue_ids):
            det = ue_map[u]
            base = 3 * idx
            z_vec[base] = det.r_bi
            z_vec[base + 1] = det.rdot_bi
            z_vec[base + 2] = det.theta
            r_diag[base] = params.sigma_r_bi_m**2
            r_diag[base + 1] = params.sigma_rdot_bi_mps**2
            r_diag[base + 2] = params.sigma_theta_rad**2
        r_mat = np.diag(r_diag)

        try:
            h_pred, h_jac = measurement_model(x_pred, ues_m, gnb_m, e_axis, ue_ids)
        except ValueError:
            active_id = None
            x_mid = None
            p_cov = None
            if len(ue_map) >= 2:
                start_new_track(cpi_idx, ue_map)
            continue

        x_upd, p_upd, d2 = _ekf_update(
            x_pred,
            p_pred,
            z_vec,
            h_pred,
            h_jac,
            r_mat,
            max_altitude_m=params.max_altitude_m,
        )

        if not math.isfinite(d2) or d2 > params.gate_mahalanobis:
            # Innovation failed gate: terminate old track; re-init with new track_id if >= 2 UEs
            active_id = None
            x_mid = None
            p_cov = None
            if len(ue_map) >= 2:
                start_new_track(cpi_idx, ue_map)
            continue

        if not np.all(np.isfinite(x_upd)) or not np.all(np.isfinite(p_upd)):
            active_id = None
            x_mid = None
            p_cov = None
            continue

        x_mid = x_upd
        p_cov = p_upd
        tracks.append(
            _make_track_at_cpi_end(active_id, cpi_idx, x_mid, half_cpi_s, params.max_altitude_m)
        )

    return tracks
