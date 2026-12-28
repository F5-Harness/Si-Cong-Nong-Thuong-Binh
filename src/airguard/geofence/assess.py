"""3-level 3D geofence alert assessment for Tan Son Nhat Airport (#84).

Implements two-layer airspace assessment aligned with proposal Sec. 7.5,
``docs/ux/persona-flow.md``, and ``docs/data-contract.md`` (schema v2):

1. **No-fly polygon** (``kind = "no_fly"``): airport boundary loaded from
   ``data/geo/tsn.geojson`` (``feature_type == "aerodrome_boundary"``).
2. **3D approach corridors** (``kind = "corridor"``): built around each runway
   (``feature_type == "runway"``) with lateral half-width ``W``, approach
   extension ``E`` beyond each threshold, and sloped ceiling
   ``z_ceil(d_end) = safety_margin_m + d_end * tan(approach_slope_deg)``
   where ``d_end = max(0, -s, s - L_rwy)`` is the along-axis distance past the
   nearest runway threshold.

Alert levels (ascending):

* ``theo_doi``: outside the no-fly polygon and outside (or above the 3D ceiling
  of) every approach corridor (both current and predicted ``t_pred_s`` ahead).
* ``canh_bao``: inside/on the no-fly polygon, not triggering ``khan``.
* ``khan``: current position or linear ``t_pred_s`` prediction is inside any 3D
  approach corridor (within 2D footprint and ``z <= z_ceil``).

Per-``track_id`` hysteresis escalates immediately and requires
``hysteresis_cpis`` consecutive lower-level CPIs before stepping down.
"""

from __future__ import annotations

import math
import numbers
import operator
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from airguard.geofence.coordinates import (
    geojson_feature_to_enu,
    load_geojson,
    origin_from_config,
)
from airguard.io.config import cpi_duration_s
from airguard.types import ALERT_LEVELS, Alert, AlertLevel, Track

_BOUNDARY_TOL_M = 1e-9
_LEVEL_RANK: dict[AlertLevel, int] = {
    "theo_doi": 0,
    "canh_bao": 1,
    "khan": 2,
}
_RANK_TO_LEVEL: tuple[AlertLevel, ...] = ("theo_doi", "canh_bao", "khan")


@dataclass(frozen=True, slots=True)
class _GeofenceParams:
    geojson_path: Path
    corridor_half_width_m: float
    corridor_extension_m: float
    approach_slope_deg: float
    corridor_safety_margin_m: float
    t_pred_s: float
    hysteresis_cpis: int


@dataclass(frozen=True, slots=True)
class NoFlyZone:
    """2D horizontal no-fly polygon zone in local ENU coordinates (m)."""

    zone_id: str
    name: str
    polygon_xy: NDArray[np.float64]  # closed ring shape (P, 2)

    def contains_2d(self, x: float, y: float) -> bool:
        inside, _ = _point_in_polygon_2d(x, y, self.polygon_xy)
        return inside

    def horizontal_distance_m(self, x: float, y: float) -> float:
        _, dist = _point_in_polygon_2d(x, y, self.polygon_xy)
        return dist

    def to_meta_dict(self) -> dict[str, Any]:
        return {
            "id": self.zone_id,
            "name": self.name,
            "kind": "no_fly",
            "polygon_m": [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in self.polygon_xy],
        }


@dataclass(frozen=True, slots=True)
class ApproachCorridor3D:
    """3D runway approach corridor with 3-degree sloped ceiling in local ENU (m)."""

    zone_id: str
    name: str
    p0_xy: NDArray[np.float64]  # threshold 0 ENU (2,)
    p1_xy: NDArray[np.float64]  # threshold 1 ENU (2,)
    unit_axis: NDArray[np.float64]  # unit vector from p0 to p1 (2,)
    unit_normal: NDArray[np.float64]  # left-hand unit normal (2,)
    runway_length_m: float
    half_width_m: float
    extension_m: float
    slope_deg: float
    safety_margin_m: float
    polygon_xy: NDArray[np.float64]  # closed 5-point 2D footprint (5, 2)

    def _local_coords(self, x: float, y: float) -> tuple[float, float]:
        dx = x - float(self.p0_xy[0])
        dy = y - float(self.p0_xy[1])
        s = dx * float(self.unit_axis[0]) + dy * float(self.unit_axis[1])
        c_perp = dx * float(self.unit_normal[0]) + dy * float(self.unit_normal[1])
        return s, c_perp

    def ceiling_m(self, s: float) -> float:
        """Sloped 3D ceiling altitude (m ENU) at along-axis coordinate ``s``."""
        d_end = max(0.0, -s, s - self.runway_length_m)
        return self.safety_margin_m + d_end * math.tan(math.radians(self.slope_deg))

    def horizontal_distance_m(self, x: float, y: float) -> float:
        """Horizontal Euclidean distance (m) from ``(x, y)`` to the 2D corridor footprint."""
        s, c_perp = self._local_coords(x, y)
        ds = max(0.0, -self.extension_m - s, s - (self.runway_length_m + self.extension_m))
        dc = max(0.0, abs(c_perp) - self.half_width_m)
        dist = math.hypot(ds, dc)
        return 0.0 if dist <= _BOUNDARY_TOL_M else dist

    def contains_3d(self, x: float, y: float, z: float) -> bool:
        """Return True iff ``(x, y, z)`` lies inside or on the 3D corridor volume."""
        s, c_perp = self._local_coords(x, y)
        in_length = (
            (-self.extension_m - _BOUNDARY_TOL_M)
            <= s
            <= (self.runway_length_m + self.extension_m + _BOUNDARY_TOL_M)
        )
        in_width = abs(c_perp) <= (self.half_width_m + _BOUNDARY_TOL_M)
        if not (in_length and in_width):
            return False
        return z <= self.ceiling_m(s) + _BOUNDARY_TOL_M

    def intersects_segment_3d(
        self,
        x: float,
        y: float,
        z: float,
        vx: float,
        vy: float,
        vz: float,
        t_pred_s: float,
    ) -> bool:
        """Return True iff linear path ``p + v * t`` intersects the 3D corridor for ``t in [0, t_pred_s]``.

        Splits the corridor into its 3 convex linear-inequality slabs (threshold-0 extension,
        runway body, threshold-1 extension) and clips ``[0, t_pred_s]`` in O(1), preventing
        corner-clipping or climb-through tunneling between ``t = 0`` and ``t = t_pred_s``.
        """
        if t_pred_s <= 0.0:
            return self.contains_3d(x, y, z)

        s0, c0 = self._local_coords(x, y)
        vs = vx * float(self.unit_axis[0]) + vy * float(self.unit_axis[1])
        vc = vx * float(self.unit_normal[0]) + vy * float(self.unit_normal[1])
        slope_tan = math.tan(math.radians(self.slope_deg))
        w = self.half_width_m
        ext = self.extension_m
        rwy_len = self.runway_length_m
        margin = self.safety_margin_m

        # Clip [0, t_pred_s] to lateral strip |c0 + vc * t| <= w
        t_lo, t_hi = _clip_linear_ineq(0.0, t_pred_s, vc, c0 - w)
        t_lo, t_hi = _clip_linear_ineq(t_lo, t_hi, -vc, -c0 - w)
        if t_lo > t_hi:
            return False

        # Slab 1: over runway 0 <= s(t) <= rwy_len, z(t) <= margin
        lo, hi = _clip_linear_ineq(t_lo, t_hi, -vs, -s0)
        lo, hi = _clip_linear_ineq(lo, hi, vs, s0 - rwy_len)
        lo, hi = _clip_linear_ineq(lo, hi, vz, z - margin)
        if lo <= hi:
            return True

        # Slab 2: threshold-0 approach -ext <= s(t) <= 0, z(t) <= margin - slope_tan * s(t)
        lo, hi = _clip_linear_ineq(t_lo, t_hi, -vs, -s0 - ext)
        lo, hi = _clip_linear_ineq(lo, hi, vs, s0)
        lo, hi = _clip_linear_ineq(lo, hi, vz + slope_tan * vs, z + slope_tan * s0 - margin)
        if lo <= hi:
            return True

        # Slab 3: threshold-1 approach rwy_len <= s(t) <= rwy_len + ext,
        #         z(t) <= margin + slope_tan * (s(t) - rwy_len)
        lo, hi = _clip_linear_ineq(t_lo, t_hi, -vs, rwy_len - s0)
        lo, hi = _clip_linear_ineq(lo, hi, vs, s0 - rwy_len - ext)
        lo, hi = _clip_linear_ineq(
            lo, hi, vz - slope_tan * vs, z - slope_tan * (s0 - rwy_len) - margin
        )
        return lo <= hi

    def to_meta_dict(self) -> dict[str, Any]:
        return {
            "id": self.zone_id,
            "name": self.name,
            "kind": "corridor",
            "polygon_m": [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in self.polygon_xy],
            "runway_endpoints_m": [
                [round(float(self.p0_xy[0]), 4), round(float(self.p0_xy[1]), 4)],
                [round(float(self.p1_xy[0]), 4), round(float(self.p1_xy[1]), 4)],
            ],
            "half_width_m": float(self.half_width_m),
            "extension_m": float(self.extension_m),
            "slope_deg": float(self.slope_deg),
            "safety_margin_m": float(self.safety_margin_m),
        }


def _finite_real(
    name: str,
    value: object,
    *,
    minimum: float | None = None,
    strictly_greater_than: float | None = None,
    strictly_less_than: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise TypeError(f"{name} must be a real number, got {type(value).__name__} {value!r}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if minimum is not None and result < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value!r}")
    if strictly_greater_than is not None and result <= strictly_greater_than:
        raise ValueError(f"{name} must be > {strictly_greater_than}, got {value!r}")
    if strictly_less_than is not None and result >= strictly_less_than:
        raise ValueError(f"{name} must be < {strictly_less_than}, got {value!r}")
    return result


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


def _resolve_geojson_path(raw_path: object) -> Path:
    if not isinstance(raw_path, (str, Path)) or not str(raw_path).strip():
        raise TypeError(f"geofence.geojson_path must be a non-empty path string, got {raw_path!r}")
    candidate = Path(raw_path)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    repo_candidate = Path(__file__).resolve().parents[3] / candidate
    if repo_candidate.exists():
        return repo_candidate
    return candidate


def _load_geofence_params(cfg: Mapping[str, Any]) -> _GeofenceParams:
    if "geofence" not in cfg or cfg["geofence"] is None:
        raise KeyError("Missing required config section 'geofence'")
    gf = cfg["geofence"]
    if not isinstance(gf, Mapping):
        raise TypeError(f"cfg['geofence'] must be a mapping, got {type(gf).__name__}")

    def req(key: str) -> Any:
        if key not in gf or gf[key] is None:
            raise KeyError(f"Missing required config key 'geofence.{key}'")
        return gf[key]

    return _GeofenceParams(
        geojson_path=_resolve_geojson_path(req("geojson_path")),
        corridor_half_width_m=_finite_real(
            "geofence.corridor_half_width_m",
            req("corridor_half_width_m"),
            strictly_greater_than=0.0,
        ),
        corridor_extension_m=_finite_real(
            "geofence.corridor_extension_m",
            req("corridor_extension_m"),
            minimum=0.0,
        ),
        approach_slope_deg=_finite_real(
            "geofence.approach_slope_deg",
            req("approach_slope_deg"),
            strictly_greater_than=0.0,
            strictly_less_than=90.0,
        ),
        corridor_safety_margin_m=_finite_real(
            "geofence.corridor_safety_margin_m",
            req("corridor_safety_margin_m"),
            minimum=0.0,
        ),
        t_pred_s=_finite_real("geofence.t_pred_s", req("t_pred_s"), minimum=0.0),
        hysteresis_cpis=_int_at_least("geofence.hysteresis_cpis", req("hysteresis_cpis"), 1),
    )


def _clip_linear_ineq(t_lo: float, t_hi: float, a: float, b: float) -> tuple[float, float]:
    """Intersect ``[t_lo, t_hi]`` with ``{t : a * t + b <= _BOUNDARY_TOL_M}``."""
    if t_lo > t_hi:
        return t_lo, t_hi
    if abs(a) <= 1e-15:
        return (t_lo, t_hi) if b <= _BOUNDARY_TOL_M else (1.0, 0.0)
    bound = (_BOUNDARY_TOL_M - b) / a
    if a > 0.0:
        return t_lo, min(t_hi, bound)
    return max(t_lo, bound), t_hi


def _ensure_closed_ring(pts_xy: NDArray[np.float64]) -> NDArray[np.float64]:
    if pts_xy.ndim != 2 or pts_xy.shape[1] != 2 or pts_xy.shape[0] < 3:
        raise ValueError(f"Polygon requires at least 3 2D vertices, got shape {pts_xy.shape}")
    if not np.allclose(pts_xy[0], pts_xy[-1], atol=1e-9):
        closed = np.vstack([pts_xy, pts_xy[0:1]])
    else:
        closed = pts_xy.copy()
        closed[-1] = closed[0]
    if closed.shape[0] < 4:
        raise ValueError(
            f"Polygon requires at least 3 distinct 2D vertices (4 closed vertices), "
            f"got {closed.shape[0]}"
        )
    return closed


def _point_in_polygon_2d(
    px: float,
    py: float,
    polygon_xy: NDArray[np.float64],
) -> tuple[bool, float]:
    """Return ``(inside_or_on_boundary, horizontal_distance_m)`` for a closed 2D polygon."""
    x1 = polygon_xy[:-1, 0]
    y1 = polygon_xy[:-1, 1]
    x2 = polygon_xy[1:, 0]
    y2 = polygon_xy[1:, 1]

    # Exact Euclidean distance to every polygon edge
    vx = x2 - x1
    vy = y2 - y1
    len_sq = vx * vx + vy * vy
    wx = px - x1
    wy = py - y1
    proj = np.where(len_sq > 0.0, (wx * vx + wy * vy) / np.where(len_sq > 0.0, len_sq, 1.0), 0.0)
    t_clamped = np.clip(proj, 0.0, 1.0)
    cx = x1 + t_clamped * vx
    cy = y1 + t_clamped * vy
    min_dist = float(np.min(np.hypot(px - cx, py - cy)))

    if min_dist <= _BOUNDARY_TOL_M:
        return True, 0.0

    # Standard half-open ray casting to +x
    straddles = (y1 > py) != (y2 > py)
    dy = np.where(straddles, y2 - y1, 1.0)
    x_intersect = x1 + (py - y1) * (x2 - x1) / dy
    crossings = int(np.count_nonzero(straddles & (px < x_intersect)))
    if crossings % 2 == 1:
        return True, 0.0
    return False, min_dist


def _build_corridor_from_runway(
    feature: Mapping[str, Any],
    runway_enu: NDArray[np.float64],
    params: _GeofenceParams,
) -> ApproachCorridor3D:
    if runway_enu.shape[0] < 2:
        raise ValueError("Runway LineString must have at least 2 vertices")
    p0 = runway_enu[0, :2].astype(np.float64)
    p1 = runway_enu[-1, :2].astype(np.float64)
    diff = p1 - p0
    length_m = float(np.linalg.norm(diff))
    if length_m <= 0.0:
        raise ValueError("Runway endpoints must be distinct")

    u_hat = diff / length_m
    n_hat = np.array([-u_hat[1], u_hat[0]], dtype=np.float64)

    props = feature.get("properties") or {}
    raw_id_val = props.get("id")
    if not isinstance(raw_id_val, str) or not raw_id_val.strip():
        raise ValueError(f"Runway feature must have a non-empty string 'id', got {raw_id_val!r}")
    raw_id = raw_id_val.strip()
    if raw_id.startswith("TSN-RWY-"):
        zone_id = "TSN-CORRIDOR-" + raw_id[len("TSN-RWY-") :]
    else:
        zone_id = f"{raw_id}-CORRIDOR"
    ref_val = props.get("ref") or props.get("name") or raw_id
    ref = str(ref_val).strip()
    name = f"Hành lang tiếp cận {ref}"

    ext = params.corridor_extension_m
    hw = params.corridor_half_width_m
    corners = np.array(
        [
            p0 - ext * u_hat - hw * n_hat,
            p1 + ext * u_hat - hw * n_hat,
            p1 + ext * u_hat + hw * n_hat,
            p0 - ext * u_hat + hw * n_hat,
            p0 - ext * u_hat - hw * n_hat,
        ],
        dtype=np.float64,
    )
    return ApproachCorridor3D(
        zone_id=zone_id,
        name=name,
        p0_xy=p0,
        p1_xy=p1,
        unit_axis=u_hat,
        unit_normal=n_hat,
        runway_length_m=length_m,
        half_width_m=hw,
        extension_m=ext,
        slope_deg=params.approach_slope_deg,
        safety_margin_m=params.corridor_safety_margin_m,
        polygon_xy=corners,
    )


def load_zones(cfg: Mapping[str, Any]) -> tuple[list[NoFlyZone], list[ApproachCorridor3D]]:
    """Load no-fly polygon(s) and 3D runway approach corridors in local ENU from ``cfg``.

    Raises:
        KeyError, TypeError, ValueError, FileNotFoundError: Invalid config or GeoJSON
            missing required aerodrome boundary or runway features.
    """
    params = _load_geofence_params(cfg)
    origin = origin_from_config(cfg)
    geojson = load_geojson(params.geojson_path)

    no_fly_zones: list[NoFlyZone] = []
    corridors: list[ApproachCorridor3D] = []
    seen_ids: set[str] = set()

    for feature in geojson["features"]:
        props = feature.get("properties") or {}
        ftype = props.get("feature_type")
        geom = feature.get("geometry") or {}
        gtype = geom.get("type")
        if ftype == "aerodrome_boundary":
            if gtype != "Polygon":
                raise ValueError(
                    f"{params.geojson_path}: 'aerodrome_boundary' feature must have Polygon "
                    f"geometry, got {gtype!r}"
                )
            raw_id = props.get("id")
            if not isinstance(raw_id, str) or not raw_id.strip():
                raise ValueError(
                    f"{params.geojson_path}: 'aerodrome_boundary' feature must have a non-empty "
                    f"string 'id', got {raw_id!r}"
                )
            zone_id = raw_id.strip()
            if zone_id in seen_ids:
                raise ValueError(f"{params.geojson_path}: duplicate zone_id {zone_id!r}")
            seen_ids.add(zone_id)
            enu = geojson_feature_to_enu(feature, origin)
            poly = _ensure_closed_ring(enu[:, :2].astype(np.float64))
            raw_name = props.get("name")
            name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else zone_id
            no_fly_zones.append(NoFlyZone(zone_id=zone_id, name=name, polygon_xy=poly))
        elif ftype == "runway":
            if gtype != "LineString":
                raise ValueError(
                    f"{params.geojson_path}: 'runway' feature must have LineString geometry, "
                    f"got {gtype!r}"
                )
            enu = geojson_feature_to_enu(feature, origin)
            corr = _build_corridor_from_runway(feature, enu, params)
            if corr.zone_id in seen_ids:
                raise ValueError(f"{params.geojson_path}: duplicate zone_id {corr.zone_id!r}")
            seen_ids.add(corr.zone_id)
            corridors.append(corr)

    if not no_fly_zones:
        raise ValueError(
            f"{params.geojson_path}: missing required 'aerodrome_boundary' Polygon feature"
        )
    if not corridors:
        raise ValueError(f"{params.geojson_path}: missing required 'runway' LineString feature")
    return no_fly_zones, corridors


def build_zones_meta(cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return JSON-serializable ``meta.zones`` entries for no-fly and 3D corridor layers."""
    no_fly_zones, corridors = load_zones(cfg)
    return [z.to_meta_dict() for z in no_fly_zones] + [c.to_meta_dict() for c in corridors]


def _evaluate_raw(
    tr: Track,
    no_fly_zones: Sequence[NoFlyZone],
    corridors: Sequence[ApproachCorridor3D],
    t_pred_s: float,
) -> tuple[AlertLevel, str, float]:
    """Evaluate instantaneous (pre-hysteresis) ``(level, zone_id, distance_m)`` for one track."""
    best_rank = -1
    best_dist = math.inf
    best_zone_id = ""
    best_order = 0

    all_ordered: list[tuple[int, AlertLevel, str, float]] = []
    order = 0
    for zone in no_fly_zones:
        inside = zone.contains_2d(tr.x, tr.y)
        dist = 0.0 if inside else zone.horizontal_distance_m(tr.x, tr.y)
        level: AlertLevel = "canh_bao" if inside else "theo_doi"
        all_ordered.append((order, level, zone.zone_id, dist))
        order += 1

    for corr in corridors:
        in_now = corr.contains_3d(tr.x, tr.y, tr.z)
        in_pred = corr.intersects_segment_3d(tr.x, tr.y, tr.z, tr.vx, tr.vy, tr.vz, t_pred_s)
        dist = corr.horizontal_distance_m(tr.x, tr.y)
        level = "khan" if (in_now or in_pred) else "theo_doi"
        all_ordered.append((order, level, corr.zone_id, dist))
        order += 1

    for idx, level, zid, dist in all_ordered:
        rank = _LEVEL_RANK[level]
        if (
            rank > best_rank
            or (rank == best_rank and dist < best_dist - _BOUNDARY_TOL_M)
            or (rank == best_rank and abs(dist - best_dist) <= _BOUNDARY_TOL_M and idx < best_order)
        ):
            best_rank = rank
            best_dist = dist
            best_zone_id = zid
            best_order = idx

    return _RANK_TO_LEVEL[best_rank], best_zone_id, best_dist


def assess(tracks: Sequence[Track], cfg: Mapping[str, Any]) -> list[Alert]:
    """Assess 3-level geofence alerts (``theo_doi``, ``canh_bao``, ``khan``) for tracks.

    Args:
        tracks: Sequence of :class:`~airguard.types.Track` from ``track()``.
        cfg: Merged scenario configuration from ``airguard.io.config.load_scenario``.

    Returns:
        List of :class:`~airguard.types.Alert` with exact 1-to-1 correspondence and
        ordering with ``tracks``. Each ``Alert.t`` equals ``(cpi + 1) * cpi_s``.

    Raises:
        KeyError, TypeError, ValueError, FileNotFoundError: Invalid config or GeoJSON.
    """
    params = _load_geofence_params(cfg)
    cpi_s = cpi_duration_s(cfg)
    no_fly_zones, corridors = load_zones(cfg)

    if not tracks:
        return []

    zone_by_id: dict[str, NoFlyZone | ApproachCorridor3D] = {
        z.zone_id: z for z in (*no_fly_zones, *corridors)
    }

    # Process chronologically per track_id while preserving input order in returned list
    indexed = sorted(enumerate(tracks), key=lambda item: (item[1].cpi, item[1].track_id, item[0]))
    out: list[Alert | None] = [None] * len(tracks)

    # Per-track hysteresis state: track_id -> (last_cpi, held_rank, held_zone_id, lower_streak)
    state: dict[int, tuple[int, int, str, int]] = {}

    for orig_idx, tr in indexed:
        prev = state.get(tr.track_id)
        if prev is not None:
            last_cpi = prev[0]
            if tr.cpi == last_cpi:
                raise ValueError(f"Duplicate (cpi={tr.cpi}, track_id={tr.track_id}) in tracks")
            if tr.cpi != last_cpi + 1:
                raise ValueError(
                    f"Non-contiguous CPIs for track_id={tr.track_id}: "
                    f"got cpi={tr.cpi} after cpi={last_cpi}"
                )

        raw_level, raw_zone_id, raw_dist = _evaluate_raw(
            tr, no_fly_zones, corridors, params.t_pred_s
        )
        raw_rank = _LEVEL_RANK[raw_level]

        if prev is None:
            emit_rank = raw_rank
            emit_zone_id = raw_zone_id
            emit_dist = raw_dist
            state[tr.track_id] = (tr.cpi, emit_rank, emit_zone_id, 0)
        else:
            _, held_rank, held_zone_id, lower_streak = prev
            if raw_rank >= held_rank:
                # Immediate escalation or holding same level with updated controlling zone
                emit_rank = raw_rank
                emit_zone_id = raw_zone_id
                emit_dist = raw_dist
                state[tr.track_id] = (tr.cpi, emit_rank, emit_zone_id, 0)
            else:
                new_streak = lower_streak + 1
                if new_streak >= params.hysteresis_cpis:
                    emit_rank = raw_rank
                    emit_zone_id = raw_zone_id
                    emit_dist = raw_dist
                    state[tr.track_id] = (tr.cpi, emit_rank, emit_zone_id, 0)
                else:
                    emit_rank = held_rank
                    emit_zone_id = held_zone_id
                    emit_dist = zone_by_id[held_zone_id].horizontal_distance_m(tr.x, tr.y)
                    state[tr.track_id] = (tr.cpi, held_rank, held_zone_id, new_streak)

        out[orig_idx] = Alert(
            cpi=tr.cpi,
            t=(tr.cpi + 1) * cpi_s,
            track_id=tr.track_id,
            level=_RANK_TO_LEVEL[emit_rank],
            zone_id=emit_zone_id,
            distance_m=emit_dist,
        )

    assert all(a is not None for a in out)
    return [a for a in out if a is not None]


__all__ = [
    "ALERT_LEVELS",
    "ApproachCorridor3D",
    "NoFlyZone",
    "assess",
    "build_zones_meta",
    "load_zones",
]
