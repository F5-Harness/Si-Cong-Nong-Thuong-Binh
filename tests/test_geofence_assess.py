"""Unit and integration tests for 3-level 3D geofence alert assessment (#84)."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from airguard.geofence import (
    ApproachCorridor3D,
    NoFlyZone,
    assess,
    build_zones_meta,
    load_zones,
)
from airguard.geofence.assess import _point_in_polygon_2d
from airguard.io.config import cpi_duration_s, load_scenario
from airguard.types import Alert, Track


def _corridor_point(
    corr: ApproachCorridor3D, s: float, c_perp: float, z: float
) -> tuple[float, float, float]:
    xy = corr.p0_xy + s * corr.unit_axis + c_perp * corr.unit_normal
    return float(xy[0]), float(xy[1]), float(z)


def _track(
    cpi: int,
    x: float,
    y: float,
    z: float,
    vx: float = 0.0,
    vy: float = 0.0,
    vz: float = 0.0,
    track_id: int = 0,
) -> Track:
    return Track(track_id=track_id, cpi=cpi, x=x, y=y, z=z, vx=vx, vy=vy, vz=vz)


class TestLoadZonesAndMeta:
    def test_load_zones_from_tsn_geojson(self) -> None:
        cfg = load_scenario("S1")
        no_fly, corridors = load_zones(cfg)
        assert len(no_fly) == 1
        assert no_fly[0].zone_id == "TSN-AERODROME"
        assert isinstance(no_fly[0], NoFlyZone)
        assert np.allclose(no_fly[0].polygon_xy[0], no_fly[0].polygon_xy[-1])

        assert [c.zone_id for c in corridors] == [
            "TSN-CORRIDOR-07L-25R",
            "TSN-CORRIDOR-07R-25L",
        ]
        for corr in corridors:
            assert isinstance(corr, ApproachCorridor3D)
            assert corr.runway_length_m > 3000.0
            assert corr.polygon_xy.shape == (5, 2)
            assert np.allclose(corr.polygon_xy[0], corr.polygon_xy[-1])

    def test_corridor_distance_matches_polygon_distance(self) -> None:
        cfg = load_scenario("S1")
        _, corridors = load_zones(cfg)
        corr = corridors[0]
        rng = np.random.default_rng(7)
        pts = rng.uniform(-5000.0, 5000.0, size=(50, 2))
        for x, y in pts:
            d_analytic = corr.horizontal_distance_m(float(x), float(y))
            _, d_poly = _point_in_polygon_2d(float(x), float(y), corr.polygon_xy)
            assert d_analytic == pytest.approx(d_poly, abs=1e-6)

    def test_build_zones_meta_is_contract_compliant_and_json_serializable(self) -> None:
        cfg = load_scenario("S1")
        zones = build_zones_meta(cfg)
        assert len(zones) == 3
        assert zones[0]["id"] == "TSN-AERODROME"
        assert zones[0]["kind"] == "no_fly"
        assert zones[0]["polygon_m"][0] == zones[0]["polygon_m"][-1]

        for z in zones[1:]:
            assert z["kind"] == "corridor"
            assert z["polygon_m"][0] == z["polygon_m"][-1]
            assert len(z["runway_endpoints_m"]) == 2
            assert z["half_width_m"] == cfg["geofence"]["corridor_half_width_m"]
            assert z["extension_m"] == cfg["geofence"]["corridor_extension_m"]
            assert z["slope_deg"] == cfg["geofence"]["approach_slope_deg"]
            assert z["safety_margin_m"] == cfg["geofence"]["corridor_safety_margin_m"]

        serialized = json.dumps(zones, allow_nan=False)
        assert "TSN-CORRIDOR-07L-25R" in serialized


class TestAlertLevelsAndBoundaries:
    def test_each_alert_level_and_zone_distance_contract(self) -> None:
        cfg = load_scenario("S1")
        no_fly, corridors = load_zones(cfg)
        c0 = corridors[0]
        cpi_s = cpi_duration_s(cfg)

        # 1. Far outside everything -> theo_doi
        a_out = assess([_track(0, 5000.0, 5000.0, 100.0)], cfg)[0]
        assert isinstance(a_out, Alert)
        assert a_out.level == "theo_doi"
        assert a_out.distance_m > 0.0
        assert a_out.t == pytest.approx(cpi_s)
        # Verify distance matches the reported controlling zone
        zone_map = {z.zone_id: z for z in (*no_fly, *corridors)}
        assert a_out.distance_m == pytest.approx(
            zone_map[a_out.zone_id].horizontal_distance_m(5000.0, 5000.0)
        )

        # 2. Inside aerodrome but well outside both corridors -> canh_bao
        # (900, 1250) is inside TSN-AERODROME and >500 m north of 07L/25R
        a_warn = assess([_track(0, 900.0, 1250.0, 100.0)], cfg)[0]
        assert a_warn.level == "canh_bao"
        assert a_warn.zone_id == "TSN-AERODROME"
        assert a_warn.distance_m == 0.0

        # 3. Inside corridor 07L/25R below ceiling -> khan
        x, y, z = _corridor_point(c0, 1000.0, 0.0, 100.0)
        a_khan0 = assess([_track(0, x, y, z)], cfg)[0]
        assert a_khan0.level == "khan"
        assert a_khan0.zone_id == "TSN-CORRIDOR-07L-25R"
        assert a_khan0.distance_m == 0.0

        # 4. Inside corridor 07R/25L below ceiling -> khan
        c1 = corridors[1]
        x1, y1, z1 = _corridor_point(c1, 1000.0, 0.0, 100.0)
        a_khan1 = assess([_track(0, x1, y1, z1)], cfg)[0]
        assert a_khan1.level == "khan"
        assert a_khan1.zone_id == "TSN-CORRIDOR-07R-25L"
        assert a_khan1.distance_m == 0.0

    def test_exact_boundary_cases(self) -> None:
        cfg = load_scenario("S1")
        no_fly, corridors = load_zones(cfg)
        c0 = corridors[0]

        # Every vertex and edge midpoint of TSN-AERODROME must be treated as inside (dist == 0)
        poly = no_fly[0].polygon_xy
        for i in range(len(poly) - 1):
            vx, vy = float(poly[i, 0]), float(poly[i, 1])
            assert no_fly[0].contains_2d(vx, vy)
            assert no_fly[0].horizontal_distance_m(vx, vy) == 0.0
            mid = 0.5 * (poly[i] + poly[i + 1])
            assert no_fly[0].contains_2d(float(mid[0]), float(mid[1]))
            assert no_fly[0].horizontal_distance_m(float(mid[0]), float(mid[1])) == 0.0

        # Exact midpoint of an aerodrome edge far from corridors -> canh_bao with distance_m == 0
        edge_pt = None
        for i in range(len(poly) - 1):
            mid = 0.5 * (poly[i] + poly[i + 1])
            if all(
                c.horizontal_distance_m(float(mid[0]), float(mid[1])) > 300.0 for c in corridors
            ):
                edge_pt = mid
                break
        assert edge_pt is not None
        a_edge = assess([_track(0, float(edge_pt[0]), float(edge_pt[1]), 100.0)], cfg)[0]
        assert a_edge.level == "canh_bao"
        assert a_edge.zone_id == "TSN-AERODROME"
        assert a_edge.distance_m == 0.0

        # Exact lateral boundary of corridor (|c_perp| == half_width_m) -> khan, distance_m == 0
        x_lat, y_lat, z_lat = _corridor_point(c0, 1000.0, c0.half_width_m, 100.0)
        a_lat = assess([_track(0, x_lat, y_lat, z_lat)], cfg)[0]
        assert a_lat.level == "khan"
        assert a_lat.zone_id == c0.zone_id
        assert a_lat.distance_m == 0.0

        # Exact sloped 3D ceiling boundary on approach extension -> khan
        s_ext = -1500.0
        z_ceil = c0.ceiling_m(s_ext)
        assert z_ceil == pytest.approx(
            cfg["geofence"]["corridor_safety_margin_m"] + 1500.0 * math.tan(math.radians(3.0))
        )
        x_c, y_c, _ = _corridor_point(c0, s_ext, 0.0, z_ceil)
        a_ceil = assess([_track(0, x_c, y_c, z_ceil)], cfg)[0]
        assert a_ceil.level == "khan"
        assert a_ceil.zone_id == c0.zone_id
        assert a_ceil.distance_m == 0.0

    def test_inside_corridor_2d_footprint_but_above_3d_slope_is_not_khan(self) -> None:
        cfg = load_scenario("S1")
        no_fly, corridors = load_zones(cfg)
        c0 = corridors[0]

        # Case A: directly over runway (inside TSN-AERODROME) but z > safety_margin_m -> canh_bao
        z_above_rwy = c0.safety_margin_m + 50.0
        x, y, _ = _corridor_point(c0, 1000.0, 0.0, z_above_rwy)
        assert no_fly[0].contains_2d(x, y)
        a_over_rwy = assess([_track(0, x, y, z_above_rwy)], cfg)[0]
        assert a_over_rwy.level == "canh_bao"
        assert a_over_rwy.zone_id == "TSN-AERODROME"
        assert a_over_rwy.distance_m == 0.0

        # Case B: over approach extension OUTSIDE TSN-AERODROME, above 3-deg ceiling -> theo_doi
        s_ext = -2000.0
        z_ceil = c0.ceiling_m(s_ext)
        x2, y2, _ = _corridor_point(c0, s_ext, 0.0, z_ceil + 20.0)
        assert not no_fly[0].contains_2d(x2, y2)
        a_over_ext = assess([_track(0, x2, y2, z_ceil + 20.0)], cfg)[0]
        assert a_over_ext.level == "theo_doi"
        assert a_over_ext.zone_id == c0.zone_id
        assert a_over_ext.distance_m == 0.0

        # Same horizontal point but below ceiling -> khan
        a_below_ext = assess([_track(0, x2, y2, z_ceil - 10.0)], cfg)[0]
        assert a_below_ext.level == "khan"
        assert a_below_ext.zone_id == c0.zone_id
        assert a_below_ext.distance_m == 0.0

    def test_prediction_triggers_khan_before_entering_corridor(self) -> None:
        cfg = load_scenario("S1")
        _, corridors = load_zones(cfg)
        c0 = corridors[0]

        # 25 m laterally outside corridor 07L/25R on extension outside aerodrome
        s_ext = -2000.0
        offset = c0.half_width_m + 25.0
        x, y, z = _corridor_point(c0, s_ext, offset, 120.0)
        # Moving inward along -unit_normal at 7 m/s -> 35 m in t_pred=5 s -> inside corridor!
        v_in = -7.0 * c0.unit_normal
        a_in = assess([_track(0, x, y, z, float(v_in[0]), float(v_in[1]), 0.0)], cfg)[0]
        assert a_in.level == "khan"
        assert a_in.zone_id == c0.zone_id
        assert a_in.distance_m == pytest.approx(25.0, abs=1e-4)

        # Moving outward along +unit_normal -> NOT khan
        v_out = 7.0 * c0.unit_normal
        a_out = assess([_track(0, x, y, z, float(v_out[0]), float(v_out[1]), 0.0)], cfg)[0]
        assert a_out.level == "theo_doi"

        # Moving inward horizontally, but climbing rapidly above ceiling by t_pred -> NOT khan
        a_climb = assess([_track(0, x, y, z, float(v_in[0]), float(v_in[1]), 40.0)], cfg)[0]
        assert a_climb.level == "theo_doi"

        # Corner-clipping segment: outside at t=0 and outside at t=t_pred, but passes through
        # the 3D corridor at t ~= 1.5 s -> continuous segment check must still trigger khan
        xc, yc, zc = _corridor_point(c0, -c0.extension_m - 5.0, c0.half_width_m - 10.0, 100.0)
        v_clip = 5.0 * c0.unit_axis + 5.0 * c0.unit_normal
        a_clip = assess([_track(0, xc, yc, zc, float(v_clip[0]), float(v_clip[1]), 0.0)], cfg)[0]
        assert a_clip.level == "khan"
        assert a_clip.zone_id == c0.zone_id
        assert a_clip.distance_m > 0.0


class TestHysteresisAndOrdering:
    def test_hysteresis_holds_level_and_steps_down_after_hysteresis_cpis(self) -> None:
        cfg = load_scenario("S1")
        cfg["geofence"]["hysteresis_cpis"] = 3
        _, corridors = load_zones(cfg)
        c0 = corridors[0]

        p_in = _corridor_point(c0, -2000.0, 0.0, 100.0)
        p_out = _corridor_point(c0, -2000.0, c0.half_width_m + 50.0, 100.0)

        tracks = [
            _track(0, *p_out),  # theo_doi
            _track(1, *p_in),  # immediate escalation -> khan
            _track(2, *p_out),  # exit streak 1 -> hold khan (dist == 50 m > 0!)
            _track(3, *p_out),  # exit streak 2 -> hold khan
            _track(4, *p_out),  # exit streak 3 == hysteresis_cpis -> step down to theo_doi
        ]
        alerts = assess(tracks, cfg)
        assert [a.level for a in alerts] == ["theo_doi", "khan", "khan", "khan", "theo_doi"]
        assert alerts[2].zone_id == c0.zone_id
        assert alerts[2].distance_m == pytest.approx(50.0, abs=1e-4)
        assert alerts[3].zone_id == c0.zone_id
        assert alerts[3].distance_m == pytest.approx(50.0, abs=1e-4)

    def test_hysteresis_resets_if_track_reenters_before_stepdown(self) -> None:
        cfg = load_scenario("S1")
        cfg["geofence"]["hysteresis_cpis"] = 3
        _, corridors = load_zones(cfg)
        c0 = corridors[0]

        p_in = _corridor_point(c0, -2000.0, 0.0, 100.0)
        p_out = _corridor_point(c0, -2000.0, c0.half_width_m + 50.0, 100.0)

        tracks = [
            _track(0, *p_in),  # khan
            _track(1, *p_out),  # streak 1 -> hold khan
            _track(2, *p_in),  # back in -> reset streak to 0
            _track(3, *p_out),  # streak 1 -> hold khan
            _track(4, *p_out),  # streak 2 -> hold khan
            _track(5, *p_out),  # streak 3 -> step down to theo_doi
        ]
        alerts = assess(tracks, cfg)
        assert [a.level for a in alerts] == ["khan", "khan", "khan", "khan", "khan", "theo_doi"]

    def test_multi_track_isolation_and_input_order_preserved(self) -> None:
        cfg = load_scenario("S1")
        _, corridors = load_zones(cfg)
        c0 = corridors[0]
        p_in = _corridor_point(c0, -2000.0, 0.0, 100.0)
        p_out = _corridor_point(c0, -2000.0, c0.half_width_m + 50.0, 100.0)

        # Interleaved and reverse-CPI order
        tracks = [
            _track(1, *p_out, track_id=0),
            _track(0, *p_in, track_id=0),
            _track(0, *p_out, track_id=1),
            _track(1, *p_out, track_id=1),
        ]
        alerts = assess(tracks, cfg)
        assert [(a.cpi, a.track_id) for a in alerts] == [(1, 0), (0, 0), (0, 1), (1, 1)]
        # Track 0 holds khan at CPI 1 due to hysteresis; Track 1 stays theo_doi
        assert [a.level for a in alerts] == ["khan", "khan", "theo_doi", "theo_doi"]

    def test_empty_tracks_returns_empty_list(self) -> None:
        cfg = load_scenario("S1")
        assert assess([], cfg) == []

    def test_duplicate_cpi_and_non_contiguous_cpi_per_track_id_raise(self) -> None:
        cfg = load_scenario("S1")
        with pytest.raises(ValueError, match="Duplicate"):
            assess([_track(0, 5000.0, 5000.0, 100.0), _track(0, 5000.0, 5000.0, 100.0)], cfg)
        with pytest.raises(ValueError, match="Non-contiguous"):
            assess([_track(0, 5000.0, 5000.0, 100.0), _track(3, 5000.0, 5000.0, 100.0)], cfg)


class TestRealScenarioTrajectories:
    def test_s1_transitions_through_all_three_levels(self) -> None:
        """S1 trajectory starts outside aerodrome, enters aerodrome, then corridor."""
        cfg = load_scenario("S1")
        cpi_s = cpi_duration_s(cfg)
        p0 = np.array(cfg["scenario"]["uav"]["start_m"], dtype=float)
        v0 = np.array(cfg["scenario"]["uav"]["velocity_mps"], dtype=float)
        tracks = [_track(c, *(p0 + (c + 1) * cpi_s * v0), *v0) for c in range(187)]
        alerts = assess(tracks, cfg)
        levels = [a.level for a in alerts]
        assert levels[0] == "theo_doi"
        assert "canh_bao" in levels
        assert levels[-1] == "khan"
        assert levels.index("canh_bao") < levels.index("khan")

    def test_s2_crosses_aerodrome_without_entering_corridor(self) -> None:
        """S2 trajectory enters TSN-AERODROME (canh_bao) and never triggers khan."""
        cfg = load_scenario("S2")
        cpi_s = cpi_duration_s(cfg)
        p0 = np.array(cfg["scenario"]["uav"]["start_m"], dtype=float)
        v0 = np.array(cfg["scenario"]["uav"]["velocity_mps"], dtype=float)
        tracks = [_track(c, *(p0 + (c + 1) * cpi_s * v0), *v0) for c in range(187)]
        alerts = assess(tracks, cfg)
        levels = [a.level for a in alerts]
        assert levels[0] == "theo_doi"
        assert "canh_bao" in levels
        assert "khan" not in levels

    def test_s3_grazes_corridor_boundary_sensitive_to_half_width(self) -> None:
        """S3 starts just outside the configured corridor half-width and crosses into khan.

        Measures distance from S3 trajectory to the corridor built from
        ``geofence.corridor_half_width_m`` so changing corridor width turns this test red (#101).
        """
        cfg = load_scenario("S3")
        cpi_s = cpi_duration_s(cfg)
        p0 = np.array(cfg["scenario"]["uav"]["start_m"], dtype=float)
        v0 = np.array(cfg["scenario"]["uav"]["velocity_mps"], dtype=float)
        tracks = [_track(c, *(p0 + (c + 1) * cpi_s * v0), *v0) for c in range(187)]

        _, corridors = load_zones(cfg)
        dists = [min(cor.horizontal_distance_m(tr.x, tr.y) for cor in corridors) for tr in tracks]
        alerts = assess(tracks, cfg)
        levels = [a.level for a in alerts]

        # At configured half-width, S3 starts ~21 m outside corridor (canh_bao) and grazes into khan
        assert 5.0 < dists[0] < 35.0
        assert min(dists) == 0.0
        assert levels[0] == "canh_bao"
        assert "khan" in levels

        # Narrowing corridor half-width pulls S3 strictly outside for the entire 60 s run
        narrow_cfg = copy.deepcopy(cfg)
        narrow_cfg["geofence"]["corridor_half_width_m"] = (
            cfg["geofence"]["corridor_half_width_m"] - 40.0
        )
        _, narrow_corridors = load_zones(narrow_cfg)
        narrow_dists = [
            min(cor.horizontal_distance_m(tr.x, tr.y) for cor in narrow_corridors) for tr in tracks
        ]
        assert min(narrow_dists) > 0.0
        assert "khan" not in [a.level for a in assess(tracks, narrow_cfg)]

        # Widening corridor half-width places S3 inside from CPI 0
        wide_cfg = copy.deepcopy(cfg)
        wide_cfg["geofence"]["corridor_half_width_m"] = (
            cfg["geofence"]["corridor_half_width_m"] + 40.0
        )
        _, wide_corridors = load_zones(wide_cfg)
        assert (
            min(cor.horizontal_distance_m(tracks[0].x, tracks[0].y) for cor in wide_corridors)
            == 0.0
        )
        assert assess(tracks, wide_cfg)[0].level == "khan"


class TestConfigAndGeoJsonValidation:
    def test_missing_geofence_section_raises(self) -> None:
        cfg = load_scenario("S1")
        del cfg["geofence"]
        with pytest.raises(KeyError, match="geofence"):
            assess([], cfg)

    def test_non_mapping_geofence_section_raises(self) -> None:
        cfg = load_scenario("S1")
        cfg["geofence"] = []
        with pytest.raises(TypeError, match="mapping"):
            assess([], cfg)

    @pytest.mark.parametrize(
        "missing_key",
        [
            "geojson_path",
            "corridor_half_width_m",
            "corridor_extension_m",
            "approach_slope_deg",
            "corridor_safety_margin_m",
            "t_pred_s",
            "hysteresis_cpis",
        ],
    )
    def test_missing_required_geofence_key_raises(self, missing_key: str) -> None:
        cfg = load_scenario("S1")
        del cfg["geofence"][missing_key]
        with pytest.raises(KeyError, match=missing_key):
            assess([], cfg)

    @pytest.mark.parametrize(
        ("key", "bad_val", "exc"),
        [
            ("geojson_path", "", TypeError),
            ("geojson_path", 123, TypeError),
            ("corridor_half_width_m", True, TypeError),
            ("corridor_half_width_m", 0.0, ValueError),
            ("corridor_half_width_m", float("nan"), ValueError),
            ("corridor_extension_m", -1.0, ValueError),
            ("approach_slope_deg", 0.0, ValueError),
            ("approach_slope_deg", 90.0, ValueError),
            ("corridor_safety_margin_m", -5.0, ValueError),
            ("t_pred_s", -0.1, ValueError),
            ("hysteresis_cpis", True, TypeError),
            ("hysteresis_cpis", 1.5, TypeError),
            ("hysteresis_cpis", 0, ValueError),
        ],
    )
    def test_invalid_geofence_param_raises(
        self, key: str, bad_val: Any, exc: type[Exception]
    ) -> None:
        cfg = load_scenario("S1")
        cfg["geofence"][key] = bad_val
        with pytest.raises(exc):
            assess([], cfg)

    def test_geojson_missing_required_features_raises(self, tmp_path: Path) -> None:
        cfg = copy.deepcopy(load_scenario("S1"))
        no_rwy = tmp_path / "no_rwy.geojson"
        no_rwy.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"id": "A", "feature_type": "aerodrome_boundary"},
                            "geometry": {
                                "type": "Polygon",
                                "coordinates": [
                                    [
                                        [106.65, 10.81],
                                        [106.66, 10.81],
                                        [106.66, 10.82],
                                        [106.65, 10.81],
                                    ]
                                ],
                            },
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        cfg["geofence"]["geojson_path"] = str(no_rwy)
        with pytest.raises(ValueError, match="runway"):
            load_zones(cfg)

        no_aero = tmp_path / "no_aero.geojson"
        no_aero.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"id": "R", "feature_type": "runway"},
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[106.65, 10.81], [106.66, 10.82]],
                            },
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        cfg["geofence"]["geojson_path"] = str(no_aero)
        with pytest.raises(ValueError, match="aerodrome_boundary"):
            load_zones(cfg)

        wrong_geom = tmp_path / "wrong_geom.geojson"
        wrong_geom.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"id": "A", "feature_type": "aerodrome_boundary"},
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[106.65, 10.81], [106.66, 10.82]],
                            },
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        cfg["geofence"]["geojson_path"] = str(wrong_geom)
        with pytest.raises(ValueError, match="Polygon"):
            load_zones(cfg)

        dup_id = tmp_path / "dup_id.geojson"
        dup_id.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {
                                "id": "SAME-CORRIDOR",
                                "feature_type": "aerodrome_boundary",
                            },
                            "geometry": {
                                "type": "Polygon",
                                "coordinates": [
                                    [
                                        [106.65, 10.81],
                                        [106.66, 10.81],
                                        [106.66, 10.82],
                                        [106.65, 10.81],
                                    ]
                                ],
                            },
                        },
                        {
                            "type": "Feature",
                            "properties": {"id": "SAME", "feature_type": "runway"},
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[106.65, 10.81], [106.66, 10.82]],
                            },
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        cfg["geofence"]["geojson_path"] = str(dup_id)
        with pytest.raises(ValueError, match="duplicate zone_id"):
            load_zones(cfg)

        degen_poly = tmp_path / "degen_poly.geojson"
        degen_poly.write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"id": "A", "feature_type": "aerodrome_boundary"},
                            "geometry": {
                                "type": "Polygon",
                                "coordinates": [
                                    [[106.65, 10.81], [106.66, 10.81], [106.65, 10.81]]
                                ],
                            },
                        },
                        {
                            "type": "Feature",
                            "properties": {"id": "R1", "feature_type": "runway"},
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[106.65, 10.81], [106.66, 10.82]],
                            },
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        cfg["geofence"]["geojson_path"] = str(degen_poly)
        with pytest.raises(ValueError, match="distinct"):
            load_zones(cfg)
