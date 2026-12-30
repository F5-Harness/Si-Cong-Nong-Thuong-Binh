"""Quỹ đường truyền radar hai trạm: SNR của echo, tầm phát hiện và vùng phủ (SI, dB)."""

from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.constants import Boltzmann, c

from airguard.channel.geometry import bistatic_geometry


def echo_snr_db(cfg: dict[str, Any], uav: ArrayLike) -> NDArray[np.float64]:
    """Tính SNR của echo trên mỗi mẫu ``H[k, m]`` (dB) theo phương trình radar hai trạm.

    Args:
        cfg: Cấu hình đã gộp, có khối ``channel.link_budget``.
        uav: Tọa độ ENU của UAV (m), hình dạng ``(..., 3)``.

    Returns:
        SNR trước tích lũy trên một anten (dB), hình dạng ``(num_ues, ...)``.

    Raises:
        ValueError: Nếu UAV trùng vị trí UE hoặc gNB.
    """
    mean_range = _mean_range_m(cfg, uav)
    if np.any(mean_range == 0.0):
        raise ValueError("UAV không được trùng vị trí UE hoặc gNB")
    return _snr_at_1m_db(cfg) - 40 * np.log10(mean_range)


def max_range_m(cfg: dict[str, Any]) -> float:
    """Tính ``sqrt(R1 * R2)`` lớn nhất (m) mà SNR sau một CPI còn đạt ``min_cpi_snr_db``."""
    ch = cfg["channel"]
    gain_db = 10 * np.log10(ch["num_tones"] * ch["srs_per_cpi"])
    margin_db = _snr_at_1m_db(cfg) + gain_db - ch["link_budget"]["min_cpi_snr_db"]
    return float(10 ** (margin_db / 40))


def coverage_mask(cfg: dict[str, Any], uav: ArrayLike) -> NDArray[np.bool_]:
    """Cho biết vị trí nào được phủ bởi mọi UE.

    Args:
        cfg: Cấu hình đã gộp, có khối ``channel.link_budget``.
        uav: Tọa độ ENU của UAV (m), hình dạng ``(..., 3)``.

    Returns:
        Mảng bool hình dạng ``(...)``.
    """
    return np.all(_mean_range_m(cfg, uav) <= max_range_m(cfg), axis=0)


def coverage_area_m2(cfg: dict[str, Any], altitude_m: float, step_m: float) -> float:
    """Tính diện tích phủ (m²) tại độ cao ENU ``altitude_m`` (m) trên lưới ô vuông ``step_m`` (m).

    Raises:
        ValueError: Nếu ``step_m`` không dương.
    """
    if step_m <= 0:
        raise ValueError(f"step_m phải > 0, nhận {step_m!r}")
    ch = cfg["channel"]
    gnb = np.asarray(ch["gnb_m"], dtype=float)
    baseline = np.linalg.norm(np.asarray(ch["ues_m"], dtype=float) - gnb, axis=-1)
    half_width = max_range_m(cfg) + baseline.max()
    num_cells = int(np.ceil(half_width / step_m))
    offset = (np.arange(-num_cells, num_cells) + 0.5) * step_m
    x, y = np.meshgrid(gnb[0] + offset, gnb[1] + offset)
    points = np.stack([x, y, np.full_like(x, altitude_m)], axis=-1)
    return float(np.count_nonzero(coverage_mask(cfg, points)) * step_m**2)


def _snr_at_1m_db(cfg: dict[str, Any]) -> float:
    """Tính SNR mỗi mẫu (dB) khi ``R1 = R2 = 1 m``."""
    ch = cfg["channel"]
    lb = ch["link_budget"]
    wavelength = c / ch["carrier_hz"]
    tone_power_dbw = lb["ue_tx_power_dbm"] - 30 - 10 * np.log10(ch["num_tones"])
    gain_db = lb["ue_antenna_gain_dbi"] + lb["gnb_element_gain_dbi"] + lb["uav_rcs_dbsm"]
    spreading_db = 20 * np.log10(wavelength) - 30 * np.log10(4 * np.pi)
    noise_w = Boltzmann * lb["noise_temperature_k"] * ch["subcarrier_spacing_hz"]
    noise_dbw = 10 * np.log10(noise_w) + lb["noise_figure_db"]
    return float(tone_power_dbw + gain_db + spreading_db - noise_dbw)


def _mean_range_m(cfg: dict[str, Any], uav: ArrayLike) -> NDArray[np.float64]:
    """Tính ``sqrt(R1 * R2)`` (m) cho từng UE, hình dạng ``(num_ues, ...)``."""
    ch = cfg["channel"]
    uav = np.asarray(uav, dtype=float)
    ues = np.asarray(ch["ues_m"], dtype=float)
    ues = ues.reshape(len(ues), *(1,) * (uav.ndim - 1), 3)
    geometry = bistatic_geometry(ues, ch["gnb_m"], uav)
    return np.sqrt(geometry.r_tx * geometry.r_rx)
