"""Initial Range-Doppler peak detector and ULA AoA estimator for the pipeline (#73).

Implements ``detect(h, cfg, cpi) -> list[Detection]`` matching the contract in
``src/airguard/types.py`` and ``docs/data-contract.md``:

1. Static clutter suppression in ``complex128`` (Gram-matrix SVD or slow-time mean).
2. 2D Range-Doppler complex spectrum via :func:`airguard.dsp.range_doppler_spectrum`
   (configurable ``complex64`` or ``complex128`` FFT precision) and non-coherent power
   combining across receive antennas.
3. Iterative peak selection above ``dsp.detect.min_snr_db`` relative to the guard-excluded
   mean noise floor, with 3-point parabolic sub-bin refinement in range and Doppler.
4. Bartlett matched-filter MLE for 3D ULA cone angle ``theta in [-pi/2, pi/2]``
   (Zhang et al. 2021, doi:10.1109/JSTSP.2021.3113120, Sec. II-A;
   Gurung et al. 2026, arXiv:2608.05826, Eq. (1) & (24)).
"""

from __future__ import annotations

import math
import numbers
import operator
from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import ArrayLike
from scipy.constants import c
from scipy.optimize import minimize_scalar

from airguard.dsp.clutter import suppress_clutter
from airguard.dsp.range_doppler import range_doppler_spectrum
from airguard.types import Detection

_AOA_GRID_POINTS = 361
_SIN_GRID = np.linspace(-1.0, 1.0, _AOA_GRID_POINTS, dtype=np.float64)
_MAX_NOISELESS_SNR_DB = 120.0


def _require_detect_cfg(cfg: Mapping[str, Any]) -> Mapping[str, Any]:
    if "dsp" not in cfg or cfg["dsp"] is None:
        raise KeyError("Missing required config section 'dsp'")
    dsp_cfg = cfg["dsp"]
    if not isinstance(dsp_cfg, Mapping):
        raise TypeError(f"cfg['dsp'] must be a mapping, got {type(dsp_cfg).__name__}")
    if "detect" not in dsp_cfg or dsp_cfg["detect"] is None:
        raise KeyError("Missing required config section 'dsp.detect'")
    det_cfg = dsp_cfg["detect"]
    if not isinstance(det_cfg, Mapping):
        raise TypeError(f"cfg['dsp']['detect'] must be a mapping, got {type(det_cfg).__name__}")
    return det_cfg


def _require_key(mapping: Mapping[str, Any], prefix: str, key: str) -> Any:
    if key not in mapping or mapping[key] is None:
        raise KeyError(f"Missing required config key '{prefix}.{key}'")
    return mapping[key]


def _int_at_least(name: str, value: object, minimum: int) -> int:
    if isinstance(value, bool):
        raise TypeError(f"{name} must be an integer, got bool {value!r}")
    try:
        result = operator.index(value)
    except TypeError:
        raise TypeError(
            f"{name} must be an integer, got {type(value).__name__} {value!r}"
        ) from None
    if result < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {result!r}")
    return result


def _finite_real(name: str, value: object, *, strictly_positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise TypeError(f"{name} must be a real number, got {type(value).__name__} {value!r}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if strictly_positive and result <= 0.0:
        raise ValueError(f"{name} must be > 0, got {value!r}")
    return result


def estimate_aoa(
    antenna_vec: ArrayLike,
    antenna_spacing_wavelengths: float,
) -> float:
    """Estimate 3D ULA cone angle ``theta`` (rad) in ``[-pi/2, pi/2]`` via Bartlett MLE.

    Maximizes ``|a(sin_theta)^H @ y|^2`` where ``a_n(s) = exp(j * 2*pi*eta*n*s)``
    matches ``airguard.channel.simulate.steering_vector``.

    Args:
        antenna_vec: Complex snapshot across ``N >= 2`` ULA elements at a single
            Range-Doppler peak, shape ``(N,)``.
        antenna_spacing_wavelengths: Inter-element spacing ``eta = d / lambda`` (> 0).

    Returns:
        Estimated cone angle ``theta`` in ``[-pi/2, pi/2]`` (rad).

    Raises:
        TypeError, ValueError: Invalid spacing, ``N < 2``, non-finite or zero snapshot.
    """
    eta = _finite_real(
        "antenna_spacing_wavelengths", antenna_spacing_wavelengths, strictly_positive=True
    )
    y = np.asarray(antenna_vec, dtype=np.complex128)
    if y.ndim != 1 or y.size < 2:
        raise ValueError(f"antenna_vec must be 1D with length >= 2, got shape {y.shape}")
    if not np.all(np.isfinite(y)):
        raise ValueError("antenna_vec must contain only finite values")
    if float(np.vdot(y, y).real) <= 0.0:
        raise ValueError("antenna_vec must have non-zero norm")

    n = np.arange(y.size, dtype=np.float64)
    # Coarse Bartlett scan across sin(theta) in [-1, 1] using steering convention exp(+j 2pi eta n s)
    steering = np.exp(2j * np.pi * eta * np.outer(_SIN_GRID, n))  # (G, N)
    resp = np.abs(np.conj(steering) @ y) ** 2
    idx = int(np.argmax(resp))
    step = 2.0 / (_AOA_GRID_POINTS - 1)
    lo = max(-1.0, float(_SIN_GRID[idx]) - step)
    hi = min(1.0, float(_SIN_GRID[idx]) + step)

    def neg_power(s: float) -> float:
        a = np.exp(2j * np.pi * eta * n * s)
        val = np.vdot(a, y)
        return -float(val.real * val.real + val.imag * val.imag)

    opt = minimize_scalar(neg_power, bounds=(lo, hi), method="bounded", options={"xatol": 1e-8})
    sin_hat = float(np.clip(opt.x, -1.0, 1.0))
    return float(math.asin(sin_hat))


def _parabolic_offset(y_prev: float, y_curr: float, y_next: float) -> float:
    """Quadratic 3-point sub-bin offset in ``[-0.5, 0.5]`` around a local maximum."""
    if y_prev <= 0.0 or y_curr <= 0.0 or y_next <= 0.0:
        return 0.0
    lp, lc, ln = math.log(y_prev), math.log(y_curr), math.log(y_next)
    denom = lp - 2.0 * lc + ln
    if denom >= 0.0 or lc < lp or lc < ln:
        return 0.0
    return float(np.clip(0.5 * (lp - ln) / denom, -0.5, 0.5))


def detect(
    h: ArrayLike,
    cfg: Mapping[str, Any],
    cpi: int,
) -> list[Detection]:
    """Detect UAV echoes on a CPI channel tensor ``h[u, n, k, m]``.

    Args:
        h: Complex channel array of shape ``(U, N, K, M)`` (UEs, gNB antennas,
            SRS tones, SRS occasions).
        cfg: Merged scenario configuration from ``airguard.io.config.load_scenario``.
        cpi: Zero-based CPI index.

    Returns:
        List of :class:`~airguard.types.Detection` ordered by ``ue_id`` (and
        descending ``power_db`` within each UE). Measurements refer to mid-CPI
        ``(cpi + 0.5) * cpi_s`` with ``f_D = -rdot_bi / lambda``.

    Raises:
        KeyError: Missing required key in ``channel``, ``dsp.range_doppler``, or
            ``dsp.detect``.
        TypeError, ValueError: Invalid array shape, non-finite values, or invalid
            configuration parameters.
    """
    cpi_idx = _int_at_least("cpi", cpi, 0)
    h_arr = np.asarray(h, dtype=np.complex128)
    if h_arr.ndim != 4:
        raise ValueError(f"h must have shape (U, N, K, M), got shape {h_arr.shape}")

    ch = cfg["channel"]
    num_ues = len(ch["ues_m"])
    num_ant = _int_at_least("channel.gnb_antennas", ch["gnb_antennas"], 2)
    if h_arr.shape[0] != num_ues or h_arr.shape[1] != num_ant:
        raise ValueError(
            f"h leading axes (U, N) = {h_arr.shape[:2]} do not match config ({num_ues}, {num_ant})"
        )
    carrier_hz = _finite_real("channel.carrier_hz", ch["carrier_hz"], strictly_positive=True)
    spacing = _finite_real(
        "channel.antenna_spacing_wavelengths",
        ch["antenna_spacing_wavelengths"],
        strictly_positive=True,
    )
    wavelength_m = c / carrier_hz

    det_cfg = _require_detect_cfg(cfg)
    clutter_method = _require_key(det_cfg, "dsp.detect", "clutter_method")
    clutter_rank = _int_at_least(
        "dsp.detect.clutter_rank", _require_key(det_cfg, "dsp.detect", "clutter_rank"), 0
    )
    fft_dtype = _require_key(det_cfg, "dsp.detect", "fft_dtype")
    min_snr_db = _finite_real(
        "dsp.detect.min_snr_db", _require_key(det_cfg, "dsp.detect", "min_snr_db")
    )
    guard_r = _int_at_least(
        "dsp.detect.guard_range_bins", _require_key(det_cfg, "dsp.detect", "guard_range_bins"), 0
    )
    guard_d = _int_at_least(
        "dsp.detect.guard_doppler_bins",
        _require_key(det_cfg, "dsp.detect", "guard_doppler_bins"),
        0,
    )
    max_peaks = _int_at_least(
        "dsp.detect.max_peaks_per_ue", _require_key(det_cfg, "dsp.detect", "max_peaks_per_ue"), 1
    )

    # 1. Suppress static clutter in complex128 before any float32 FFT cast
    h_clean = suppress_clutter(h_arr, method=clutter_method, rank=clutter_rank)

    # 2. 2D Range-Doppler complex spectrum and non-coherent antenna power sum
    rd_spec = range_doppler_spectrum(h_clean, cfg, fft_dtype=fft_dtype)
    spec = rd_spec.spectrum  # (U, N, N_r, N_d)
    power_u = (spec.real * spec.real + spec.imag * spec.imag).sum(
        axis=1, dtype=np.float64
    )  # (U, N_r, N_d)

    range_m = rd_spec.range_m
    doppler_hz = rd_spec.doppler_hz
    n_r, n_d = range_m.size, doppler_hz.size
    dr_m = float(range_m[1] - range_m[0]) if n_r > 1 else 0.0
    df_hz = float(doppler_hz[1] - doppler_hz[0]) if n_d > 1 else 0.0

    detections: list[Detection] = []
    for u in range(num_ues):
        pmap = power_u[u]
        if float(np.sum(pmap)) <= 0.0:
            continue

        work = pmap if max_peaks == 1 else pmap.copy()
        active_mask = None if max_peaks == 1 else np.ones((n_r, n_d), dtype=bool)
        ue_dets: list[Detection] = []

        for peak_idx in range(max_peaks):
            flat_idx = int(np.argmax(work))
            r_idx, d_idx = divmod(flat_idx, n_d)
            peak_power = float(work[r_idx, d_idx])
            if peak_power <= 0.0:
                break

            r_lo = max(0, r_idx - guard_r)
            r_hi = min(n_r, r_idx + guard_r + 1)
            d_unique = np.unique(np.arange(d_idx - guard_d, d_idx + guard_d + 1) % n_d)

            if active_mask is None:
                bg_cells = n_r * n_d - (r_hi - r_lo) * d_unique.size
                if bg_cells <= 0:
                    raise ValueError(
                        "Guard window covers entire Range-Doppler map; "
                        "reduce guard_range_bins or guard_doppler_bins"
                    )
                # Sum non-guard regions directly to avoid catastrophic (total - guard) cancellation
                bg_sum = float(np.sum(pmap[:r_lo, :])) + float(np.sum(pmap[r_hi:, :]))
                if d_unique.size < n_d:
                    d_out = np.ones(n_d, dtype=bool)
                    d_out[d_unique] = False
                    bg_sum += float(np.sum(pmap[r_lo:r_hi, d_out]))
                noise_floor = bg_sum / bg_cells
            else:
                bg_mask = active_mask.copy()
                bg_mask[r_lo:r_hi, d_unique] = False
                bg_cells = int(np.count_nonzero(bg_mask))
                if bg_cells <= 0:
                    if peak_idx == 0:
                        raise ValueError(
                            "Guard window covers entire Range-Doppler map; "
                            "reduce guard_range_bins or guard_doppler_bins"
                        )
                    break
                noise_floor = float(np.sum(pmap[bg_mask])) / bg_cells

            if noise_floor <= 0.0:
                snr_db = _MAX_NOISELESS_SNR_DB
            else:
                snr_db = min(_MAX_NOISELESS_SNR_DB, 10.0 * math.log10(peak_power / noise_floor))
            if snr_db < min_snr_db:
                break

            # Sub-bin parabolic interpolation along range (clamped) and Doppler (cyclic)
            if 0 < r_idx < n_r - 1:
                delta_r = _parabolic_offset(
                    float(pmap[r_idx - 1, d_idx]),
                    peak_power,
                    float(pmap[r_idx + 1, d_idx]),
                )
            else:
                delta_r = 0.0

            if n_d >= 3:
                delta_d = _parabolic_offset(
                    float(pmap[r_idx, (d_idx - 1) % n_d]),
                    peak_power,
                    float(pmap[r_idx, (d_idx + 1) % n_d]),
                )
            else:
                delta_d = 0.0

            r_bi_m = max(0.0, float(range_m[r_idx]) + delta_r * dr_m)
            f_d_hz = float(doppler_hz[d_idx]) + delta_d * df_hz
            rdot_bi_mps = -f_d_hz * wavelength_m
            theta_rad = estimate_aoa(spec[u, :, r_idx, d_idx], spacing)

            ue_dets.append(
                Detection(
                    cpi=cpi_idx,
                    ue_id=u,
                    r_bi=r_bi_m,
                    rdot_bi=rdot_bi_mps,
                    theta=theta_rad,
                    power_db=snr_db,
                )
            )

            if active_mask is not None:
                work[r_lo:r_hi, d_unique] = 0.0
                active_mask[r_lo:r_hi, d_unique] = False
                if not np.any(active_mask):
                    break

        ue_dets.sort(key=lambda det: det.power_db, reverse=True)
        detections.extend(ue_dets)

    return detections
