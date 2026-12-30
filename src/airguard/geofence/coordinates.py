"""WGS84 geographic (EPSG:4326/4979) to local ENU (m) coordinate conversion (#28).

Conventions aligned with ``config/base.yaml`` (#11) and ``docs/data-contract.md``:

* Geographic inputs follow GeoJSON / WGS84 order: longitude ``lon_deg`` in ``[-180, 180]``,
  latitude ``lat_deg`` in ``[-90, 90]``, and altitude ``alt_m`` (m). Technically WGS84 uses
  ellipsoidal height while OSM ``ele`` is height above mean sea level (MSL); because the
  origin and all points in this repository share the same vertical datum, the locally
  constant geoid undulation cancels out in relative ENU coordinates.
* Output coordinates are in the local **East-North-Up (ENU)** tangent plane in meters
  ``(east_m, north_m, up_m)``, centered at ``origin`` (gNB ground foot near Tan Son Nhat
  International Airport).
* Two-step geodetic transformation:
  1. WGS84 geodetic ``(lon, lat, h)`` -> geocentric ECEF ``(X, Y, Z)`` via ``pyproj``
     (``EPSG:4979 -> EPSG:4978``, NIMA TR8350.2, 3rd ed., 2000, Ch. 4).
  2. Orthogonal ECEF-to-topocentric ENU rotation at ``(phi_0, lambda_0)``
     (IOGP / EPSG Guidance Note 7-2, *Geocentric/Topocentric Conversions*, EPSG:9837).
"""

from __future__ import annotations

import json
import math
import numbers
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pyproj import Transformer


@dataclass(frozen=True, slots=True)
class EnuOrigin:
    """Origin of the local ENU frame in WGS84 geodetic coordinates.

    Attributes:
        lat_deg: Origin latitude (degrees, in ``[-90, 90]``).
        lon_deg: Origin longitude (degrees, in ``[-180, 180]``).
        alt_m: Origin vertical height (m, default ``0.0``; shared vertical datum
            across origin and transformed points, see module docstring).
    """

    lat_deg: float
    lon_deg: float
    alt_m: float = 0.0

    def __post_init__(self) -> None:
        for name in ("lat_deg", "lon_deg", "alt_m"):
            val = getattr(self, name)
            if isinstance(val, bool) or not isinstance(val, numbers.Real):
                raise TypeError(f"{name} must be a real number, got {type(val).__name__} {val!r}")
            fval = float(val)
            if not math.isfinite(fval):
                raise ValueError(f"{name} must be finite, got {val!r}")
            object.__setattr__(self, name, fval)
        if not (-90.0 <= self.lat_deg <= 90.0):
            raise ValueError(f"lat_deg must be in [-90, 90], got {self.lat_deg!r}")
        if not (-180.0 <= self.lon_deg <= 180.0):
            raise ValueError(f"lon_deg must be in [-180, 180], got {self.lon_deg!r}")


@lru_cache(maxsize=1)
def _wgs84_to_ecef_transformer() -> Transformer:
    # 3D WGS84 geodetic (EPSG:4979: lon, lat, h) to geocentric ECEF (EPSG:4978: X, Y, Z).
    # Ref: NIMA TR8350.2 (3rd ed., 2000), Department of Defense World Geodetic System 1984, Ch. 4.
    return Transformer.from_crs("EPSG:4979", "EPSG:4978", always_xy=True)


def _contains_bool(value: object) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, (list, tuple)):
        return any(_contains_bool(item) for item in value)
    return False


def _as_numeric_float64(name: str, value: ArrayLike) -> NDArray[np.float64]:
    if not isinstance(value, np.ndarray) and _contains_bool(value):
        raise TypeError(f"{name} must contain real numbers (not bool), got {value!r}")
    arr = np.asarray(value)
    if not (np.issubdtype(arr.dtype, np.integer) or np.issubdtype(arr.dtype, np.floating)):
        raise TypeError(
            f"{name} must contain real numbers (not bool or strings), got dtype {arr.dtype}"
        )
    return arr.astype(np.float64, copy=False)


def origin_from_config(cfg: Mapping[str, Any]) -> EnuOrigin:
    """Read ENU origin from ``cfg["channel"]["origin_wgs84"]``.

    All three keys (``lat_deg``, ``lon_deg``, ``alt_m``) are required; no fallback
    section or silent altitude default is used so geofence polygons stay aligned
    with the channel coordinate frame.

    Raises:
        KeyError: Missing ``channel``, ``channel.origin_wgs84``, or any of
            ``lat_deg``, ``lon_deg``, ``alt_m``.
        TypeError, ValueError: Malformed section or invalid coordinate values.
    """
    if "channel" not in cfg or cfg["channel"] is None:
        raise KeyError("Missing required config section 'channel'")
    channel_cfg = cfg["channel"]
    if not isinstance(channel_cfg, Mapping):
        raise TypeError(f"cfg['channel'] must be a mapping, got {type(channel_cfg).__name__}")
    if "origin_wgs84" not in channel_cfg or channel_cfg["origin_wgs84"] is None:
        raise KeyError("Missing required config key 'channel.origin_wgs84'")
    raw = channel_cfg["origin_wgs84"]
    if not isinstance(raw, Mapping):
        raise TypeError(
            f"cfg['channel']['origin_wgs84'] must be a mapping, got {type(raw).__name__}"
        )
    for key in ("lat_deg", "lon_deg", "alt_m"):
        if key not in raw or raw[key] is None:
            raise KeyError(f"Missing required config key 'channel.origin_wgs84.{key}'")
    return EnuOrigin(
        lat_deg=raw["lat_deg"],
        lon_deg=raw["lon_deg"],
        alt_m=raw["alt_m"],
    )


def to_enu(
    lon_deg: ArrayLike,
    lat_deg: ArrayLike,
    alt_m: ArrayLike = 0.0,
    *,
    origin: EnuOrigin,
) -> NDArray[np.float64]:
    """Convert WGS84 ``(lon_deg, lat_deg, alt_m)`` to local ENU ``(east, north, up)`` (m).

    Accepts scalars or broadcastable NumPy arrays.

    Args:
        lon_deg: WGS84 longitude (degrees, ``[-180, 180]``).
        lat_deg: WGS84 latitude (degrees, ``[-90, 90]``).
        alt_m: Vertical height in the same datum as ``origin.alt_m`` (m, default ``0.0``).
        origin: Local ENU frame origin ``EnuOrigin``.

    Returns:
        ``float64`` array of shape ``(*broadcast_shape, 3)`` containing
        ``(east_m, north_m, up_m)`` in meters. Scalar inputs return shape ``(3,)``.

    Raises:
        TypeError: Boolean or non-real coordinate inputs.
        ValueError: Non-finite values or out-of-range latitude/longitude.
    """
    lon_arr, lat_arr, alt_arr = np.broadcast_arrays(
        _as_numeric_float64("lon_deg", lon_deg),
        _as_numeric_float64("lat_deg", lat_deg),
        _as_numeric_float64("alt_m", alt_m),
    )
    if not (
        np.all(np.isfinite(lon_arr))
        and np.all(np.isfinite(lat_arr))
        and np.all(np.isfinite(alt_arr))
    ):
        raise ValueError("lon_deg, lat_deg, and alt_m must contain only finite values")
    if np.any((lat_arr < -90.0) | (lat_arr > 90.0)):
        raise ValueError("lat_deg must be in [-90, 90] degrees")
    if np.any((lon_arr < -180.0) | (lon_arr > 180.0)):
        raise ValueError("lon_deg must be in [-180, 180] degrees")

    # Step 1: WGS84 geodetic (lon, lat, h) -> ECEF (X, Y, Z) via pyproj.
    # X = (N(phi) + h) cos(phi) cos(lam), Y = (N(phi) + h) cos(phi) sin(lam),
    # Z = (N(phi)(1 - e^2) + h) sin(phi).
    # Ref: NIMA TR8350.2 (3rd ed., 2000), Department of Defense World Geodetic System 1984, Sec. 4.1.
    transformer = _wgs84_to_ecef_transformer()
    x0, y0, z0 = transformer.transform(origin.lon_deg, origin.lat_deg, origin.alt_m)
    x, y, z = transformer.transform(lon_arr, lat_arr, alt_arr)

    dx = np.asarray(x, dtype=np.float64) - float(x0)
    dy = np.asarray(y, dtype=np.float64) - float(y0)
    dz = np.asarray(z, dtype=np.float64) - float(z0)

    # Step 2: Orthogonal rotation from ECEF delta to local topocentric ENU at (phi_0, lam_0):
    #   e = -sin(lam_0) * dx + cos(lam_0) * dy
    #   n = -sin(phi_0) * cos(lam_0) * dx - sin(phi_0) * sin(lam_0) * dy + cos(phi_0) * dz
    #   u =  cos(phi_0) * cos(lam_0) * dx + cos(phi_0) * sin(lam_0) * dy + sin(phi_0) * dz
    # Ref: IOGP / EPSG Guidance Note 7-2, Coordinate Conversions and Transformations
    #      including Formulas — Geocentric/Topocentric Conversions (EPSG:9837).
    phi0 = math.radians(origin.lat_deg)
    lam0 = math.radians(origin.lon_deg)
    sin_phi, cos_phi = math.sin(phi0), math.cos(phi0)
    sin_lam, cos_lam = math.sin(lam0), math.cos(lam0)

    east_m = -sin_lam * dx + cos_lam * dy
    north_m = -sin_phi * cos_lam * dx - sin_phi * sin_lam * dy + cos_phi * dz
    up_m = cos_phi * cos_lam * dx + cos_phi * sin_lam * dy + sin_phi * dz

    return np.stack([east_m, north_m, up_m], axis=-1)


def to_enu_from_config(
    lon_deg: ArrayLike,
    lat_deg: ArrayLike,
    cfg: Mapping[str, Any],
    alt_m: ArrayLike = 0.0,
) -> NDArray[np.float64]:
    """Convert WGS84 coordinates to local ENU (m) using ``origin_wgs84`` from ``cfg``."""
    return to_enu(lon_deg, lat_deg, alt_m, origin=origin_from_config(cfg))


def load_geojson(path: str | Path) -> dict[str, Any]:
    """Load a UTF-8 GeoJSON file and validate that its root is a ``FeatureCollection``."""
    file_path = Path(path)
    with file_path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise ValueError(f"{file_path}: expected a GeoJSON FeatureCollection")
    if not isinstance(data.get("features"), list):
        raise ValueError(f"{file_path}: 'features' must be a list")
    return data


def geojson_feature_to_enu(
    feature: Mapping[str, Any],
    origin: EnuOrigin,
    *,
    alt_m: float | None = None,
) -> NDArray[np.float64]:
    """Convert a GeoJSON ``Polygon`` (exterior ring) or ``LineString`` feature to ENU (m).

    Args:
        feature: GeoJSON ``Feature`` mapping.
        origin: Local ENU frame origin ``EnuOrigin``.
        alt_m: Altitude assigned to all vertices (m); if ``None``, uses the 3rd
            coordinate of each GeoJSON vertex when present, otherwise ``origin.alt_m``.

    Returns:
        ``float64`` array of shape ``(P, 3)`` containing ``(east_m, north_m, up_m)``
        for all ``P`` vertices.

    Raises:
        TypeError: Non-real or boolean ``alt_m`` override.
        ValueError: Unsupported geometry type, ``Polygon`` with interior rings (holes),
            or empty/malformed coordinate array.
    """
    geom = feature.get("geometry")
    if not isinstance(geom, Mapping):
        raise ValueError("Feature is missing 'geometry'")
    geom_type = geom.get("type")
    coords = geom.get("coordinates")

    if geom_type == "Polygon":
        if not coords or not coords[0]:
            raise ValueError("Polygon has no exterior coordinate ring")
        if len(coords) > 1:
            raise ValueError("Polygon with interior rings (holes) is not supported")
        ring = coords[0]
    elif geom_type == "LineString":
        if not coords:
            raise ValueError("LineString has no coordinates")
        ring = coords
    else:
        raise ValueError(f"Only Polygon or LineString geometries are supported, got {geom_type!r}")

    pts = np.asarray(ring, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] < 2:
        raise ValueError(f"Each GeoJSON vertex must have at least [lon, lat], got {pts.shape}")

    lons = pts[:, 0]
    lats = pts[:, 1]
    if alt_m is not None:
        if isinstance(alt_m, bool) or not isinstance(alt_m, numbers.Real):
            raise TypeError(f"alt_m must be a real number, got {type(alt_m).__name__} {alt_m!r}")
        alts: ArrayLike = float(alt_m)
    elif pts.shape[1] >= 3:
        alts = pts[:, 2]
    else:
        alts = origin.alt_m

    return to_enu(lons, lats, alts, origin=origin)
