"""Hợp đồng dữ liệu trong airguard.types: tạo được, bất biến, từ chối giá trị sai."""

import dataclasses
import json
import math

import numpy as np
import pytest

from airguard.types import ALERT_LEVELS, Alert, Detection, Track

VALID_DETECTION = {
    "cpi": 0,
    "ue_id": 1,
    "r_bi": 512.0,
    "rdot_bi": -8.0,
    "theta": 0.3,
    "power_db": 12.5,
}
VALID_TRACK = {
    "track_id": 0,
    "cpi": 4,
    "x": 800.0,
    "y": 0.0,
    "z": 120.0,
    "vx": -8.0,
    "vy": 0.0,
    "vz": 0.0,
}
VALID_ALERT = {
    "cpi": 3,
    "t": 1.28,
    "track_id": 0,
    "level": "canh_bao",
    "zone_id": "Z-MOCK",
    "distance_m": 120.5,
}


def test_detection_import_path_from_issue_10_works():
    from airguard.types import Detection as Imported

    assert Imported is Detection


def test_alert_levels_are_ordered_low_to_high():
    assert ALERT_LEVELS == ("theo_doi", "canh_bao", "khan")


@pytest.mark.parametrize(
    ("cls", "fields"),
    [(Detection, VALID_DETECTION), (Track, VALID_TRACK), (Alert, VALID_ALERT)],
)
def test_valid_values_construct_and_are_frozen(cls, fields):
    obj = cls(**fields)
    defaults = {
        f.name: f.default for f in dataclasses.fields(cls) if f.default is not dataclasses.MISSING
    }
    assert dataclasses.asdict(obj) == {**defaults, **fields}
    first_field = next(iter(fields))
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(obj, first_field, 1)


@pytest.mark.parametrize(
    ("cls", "base", "field", "bad"),
    [
        (Detection, VALID_DETECTION, "cpi", -1),
        (Detection, VALID_DETECTION, "ue_id", -1),
        (Detection, VALID_DETECTION, "r_bi", -1.0),
        (Detection, VALID_DETECTION, "theta", math.pi / 2 + 1e-6),
        (Detection, VALID_DETECTION, "power_db", math.nan),
        (Detection, VALID_DETECTION, "rdot_bi", math.inf),
        (Track, VALID_TRACK, "track_id", -1),
        (Track, VALID_TRACK, "cpi", -1),
        (Track, VALID_TRACK, "x", math.nan),
        (Track, VALID_TRACK, "vz", -math.inf),
        (Alert, VALID_ALERT, "t", -0.1),
        (Alert, VALID_ALERT, "t", math.nan),
        (Alert, VALID_ALERT, "track_id", -1),
        (Alert, VALID_ALERT, "level", "nguy_hiem"),
        (Alert, VALID_ALERT, "cpi", -1),
        (Alert, VALID_ALERT, "distance_m", -0.1),
        (Alert, VALID_ALERT, "distance_m", math.inf),
        (Alert, VALID_ALERT, "distance_m", math.nan),
        (Alert, VALID_ALERT, "zone_id", ""),
        (Alert, VALID_ALERT, "zone_id", "  "),
    ],
)
def test_invalid_field_raises_value_error(cls, base, field, bad):
    with pytest.raises(ValueError, match=field):
        cls(**{**base, field: bad})


@pytest.mark.parametrize("theta", [-math.pi / 2, 0.0, math.pi / 2])
def test_detection_theta_boundaries_are_accepted(theta):
    assert Detection(**{**VALID_DETECTION, "theta": theta}).theta == theta


def test_numpy_scalars_become_python_numbers_and_serialize_to_json():
    d = Detection(
        cpi=np.int64(3),
        ue_id=np.intp(1),
        r_bi=np.float64(512.0),
        rdot_bi=np.float32(-8.0),
        theta=0,
        power_db=np.float64(12.5),
    )
    row = dataclasses.asdict(d)
    assert [type(row[k]) for k in row] == [int, int, float, float, float, float]
    assert json.loads(json.dumps(row)) == row


def test_numpy_scalars_in_alert_become_python_types_and_serialize_to_json():
    a = Alert(
        cpi=np.int64(3),
        t=np.float64(1.28),
        track_id=np.intp(0),
        level=np.str_("canh_bao"),
        zone_id=np.str_("Z-MOCK"),
        distance_m=np.float32(120.5),
    )
    row = dataclasses.asdict(a)
    assert [type(row[k]) for k in row] == [int, float, int, str, str, float]
    assert json.loads(json.dumps(row)) == row


@pytest.mark.parametrize(
    ("distance_m", "level"),
    [
        pytest.param(0.0, "canh_bao", id="trong-vung-cam-bay-ngoai-hanh-lang"),
        pytest.param(0.0, "theo_doi", id="tren-tran-hanh-lang-3d"),
        pytest.param(0.0, "khan", id="trong-hanh-lang"),
        pytest.param(12.0, "khan", id="geofence-giu-muc-sau-khi-ra-khoi-vung"),
    ],
)
def test_alert_level_is_not_derived_from_distance(distance_m, level):
    # distance_m = 0 chỉ nói hình chiếu ngang của track nằm trong đa giác zone_id. Mức do
    # geofence quyết định theo vùng hai lớp (vùng cấm bay, hành lang 3D), nên Alert không
    # ép quan hệ nào giữa distance_m và level (#61).
    alert = Alert(**{**VALID_ALERT, "distance_m": distance_m, "level": level})
    assert (alert.distance_m, alert.level) == (distance_m, level)


@pytest.mark.parametrize(
    ("cls", "base", "field", "bad"),
    [
        (Detection, VALID_DETECTION, "cpi", 1.5),
        (Detection, VALID_DETECTION, "ue_id", True),
        (Detection, VALID_DETECTION, "r_bi", "512"),
        (Detection, VALID_DETECTION, "power_db", False),
        (Track, VALID_TRACK, "track_id", 0.0),
        (Track, VALID_TRACK, "x", None),
        (Alert, VALID_ALERT, "track_id", "0"),
        (Alert, VALID_ALERT, "t", True),
        (Alert, VALID_ALERT, "cpi", True),
        (Alert, VALID_ALERT, "zone_id", 5),
        (Alert, VALID_ALERT, "zone_id", None),
        (Alert, VALID_ALERT, "distance_m", "1"),
    ],
)
def test_wrong_type_raises_type_error(cls, base, field, bad):
    with pytest.raises(TypeError, match=field):
        cls(**{**base, field: bad})


# --- Track.cov: hiệp phương sai 6×6 của [x, y, z, vx, vy, vz] (#71) ---


def _spd_cov(seed=0):
    """Ma trận 6×6 xác định dương, đối xứng đúng tuyệt đối (cộng M với Mᵀ là giao hoán)."""
    a = np.random.default_rng(seed).standard_normal((6, 6))
    m = a @ a.T
    return (m + m.T) / 2 + 6.0 * np.eye(6)


def test_track_cov_defaults_to_none():
    assert Track(**VALID_TRACK).cov is None


@pytest.mark.parametrize("as_list", [False, True], ids=["numpy", "list"])
def test_track_cov_is_stored_as_nested_python_float_tuples(as_list):
    p = _spd_cov()
    tr = Track(**VALID_TRACK, cov=p.tolist() if as_list else p)
    assert isinstance(tr.cov, tuple) and len(tr.cov) == 6
    assert all(isinstance(row, tuple) and len(row) == 6 for row in tr.cov)
    assert all(type(v) is float for row in tr.cov for v in row)
    np.testing.assert_array_equal(np.array(tr.cov), p)


def test_track_cov_accepts_numpy_integer_matrix():
    tr = Track(**VALID_TRACK, cov=np.eye(6, dtype=np.int64))
    assert all(type(v) is float for row in tr.cov for v in row)


def test_track_with_cov_round_trips_through_json():
    tr = Track(**VALID_TRACK, cov=_spd_cov())
    row = json.loads(json.dumps(dataclasses.asdict(tr)))
    assert Track(**row) == tr


@pytest.mark.parametrize(
    "bad",
    [
        np.eye(3),
        np.eye(6)[:, :5],
        np.ones(36),
        np.eye(6)[..., np.newaxis],
        [[1.0] * 6] * 5,
        [[1.0] * 6] * 5 + [[1.0] * 5],
    ],
    ids=["3x3", "6x5", "flat-36", "6x6x1", "5-rows", "short-row"],
)
def test_track_cov_wrong_shape_raises_value_error(bad):
    with pytest.raises(ValueError, match=r"cov(\[\d\])* phải"):
        Track(**VALID_TRACK, cov=bad)


@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_track_cov_non_finite_raises_value_error(bad):
    p = _spd_cov()
    p[2, 2] = bad
    # Khớp cả câu: NaN trên đường chéo cũng làm hỏng kiểm đối xứng, mà lỗi đó cũng nhắc cov[2][2].
    with pytest.raises(ValueError, match=r"cov\[2\]\[2\] phải là số hữu hạn"):
        Track(**VALID_TRACK, cov=p)


def test_track_cov_must_be_exactly_symmetric():
    # Tracker phải tự đối xứng hóa P trước khi tạo Track; không có ngưỡng sai số.
    # Lệch đúng 1 ULP: mọi ngưỡng sai số dù nhỏ đến đâu cũng sẽ nhận ma trận này.
    p = _spd_cov()
    p[0, 1] = np.nextafter(p[0, 1], np.inf)
    with pytest.raises(ValueError, match="đối xứng") as excinfo:
        Track(**VALID_TRACK, cov=p)
    # Thông điệp in số kiểu Python, không in repr của NumPy.
    assert "np.float64" not in str(excinfo.value)


@pytest.mark.parametrize(
    "bad",
    [np.zeros((6, 6)), np.diag([1.0] * 5 + [-1.0]), np.diag([1.0] * 5 + [0.0])],
    ids=["zero", "negative-eigenvalue", "singular"],
)
def test_track_cov_must_be_positive_definite(bad):
    with pytest.raises(ValueError, match="xác định dương"):
        Track(**VALID_TRACK, cov=bad)


@pytest.mark.parametrize(
    "bad_element", [True, "1", None, 1j], ids=["bool", "str", "none", "complex"]
)
def test_track_cov_element_of_wrong_type_raises_type_error(bad_element):
    rows = np.eye(6).tolist()
    rows[1][1] = bad_element
    with pytest.raises(TypeError, match=r"cov\[1\]\[1\]"):
        Track(**VALID_TRACK, cov=rows)


@pytest.mark.parametrize(
    "bad",
    [1.0, "abc", {"a": 1}, np.eye(6, dtype=bool), [1.0] * 6],
    ids=["float", "str", "dict", "bool-array", "flat-6"],
)
def test_track_cov_that_is_not_a_real_matrix_raises_type_error(bad):
    with pytest.raises(TypeError, match=r"cov(\[\d\])* phải"):
        Track(**VALID_TRACK, cov=bad)
