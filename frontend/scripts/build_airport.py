"""Dựng mô hình 3D sân bay và trạm 5G bằng Blender chạy nền.

Chạy trong thư mục frontend/:
    blender --background --factory-startup --python-exit-code 1 --python scripts/build_airport.py

Ra các file .glb trong public/airport/ và src/map/airport-props.json (chỗ đặt máy bay, cây, đèn).
Vị trí lấy từ src/map/tsn-airport.json (OpenStreetMap, ODbL), màu lấy từ token trong
src/index.css. Hình dáng và chiều cao chỉ để minh họa. Trục: x đông, y bắc, z cao (m),
gốc tại khóa ``anchor``.
"""

import itertools
import json
import math
import random
import re
import sys
from pathlib import Path

import bmesh
import bpy

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))  # Blender không tự thêm thư mục của script

import airport_kit as kit  # noqa: E402
from airport_kit import Builder, mix  # noqa: E402

DATA = json.loads((ROOT / "src/map/tsn-airport.json").read_text(encoding="utf-8"))
CSS = (ROOT / "src/index.css").read_text(encoding="utf-8")
OUT = ROOT / "public/airport"
PROPS = ROOT / "src/map/airport-props.json"
M_PER_DEG = 40.03e6 / 360  # cùng hằng số với deck.gl (src/map/view.ts)
LON0, LAT0 = DATA["anchor"]
WIDEBODY = 1.45  # cổng có hai ống lồng: máy bay thân rộng, to hơn ngần này


def xy(point):
    lon, lat = point
    return ((lon - LON0) * M_PER_DEG * math.cos(math.radians(LAT0)), (lat - LAT0) * M_PER_DEG)


def token(name):
    match = re.search(rf"--color-{name}:\s*#([0-9a-fA-F]{{6}})", CSS)
    if not match:
        raise ValueError(f"Không thấy token màu {name} trong index.css")
    srgb = [int(match[1][i : i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]


def palette():
    """Bảng màu duy nhất của mọi mô hình: tên -> (màu tuyến tính, độ phát sáng[, phần phản xạ]).

    Phần phản xạ dưới 1 giữ cho màu đèn không cháy thành trắng khi có nắng chiếu vào.
    """
    line, muted, ink, accent, surface, danger, warning = (
        token(n) for n in ("line", "muted", "ink", "accent", "surface", "danger", "warning")
    )
    cream = mix(ink, [1.0, 0.6, 0.12], 0.68)  # đèn trong nhà: trắng ấm
    return {
        "wall": (mix(line, muted, 0.35), 0),
        "slab": (mix(muted, ink, 0.45), 0),
        "roof": (mix(muted, ink, 0.4), 0),
        "hangar_roof": (mix(line, muted, 0.6), 0),
        "rib": (mix(line, muted, 0.3), 0),
        "warm": (cream, 0.9, 0.12),
        "warm_dim": (mix(line, cream, 0.4), 0.7, 0.3),
        "cool": (mix(line, muted, 0.55), 0.25),
        "skylight": (mix(muted, cream, 0.75), 0.5, 0.25),
        "body": (mix(ink, [1, 1, 1], 0.6), 0.1),
        "belly": (mix(muted, ink, 0.25), 0),
        "wing": (mix(muted, ink, 0.45), 0),
        # màu nhấn sáng dành cho trạm 5G, đuôi máy bay chỉ ngả xanh
        "tail": (mix(line, accent, 0.4), 0),
        "dark": (mix(token("canvas"), surface, 0.6), 0),
        "amber": (mix(line, warning, 0.55), 0),
        "red": (danger, 2.0),
        "green": ([0.1, 0.9, 0.45], 1.5),
        "white_light": (ink, 2.0),
        "lamp": (cream, 2.5),
        "concrete": (mix(line, muted, 0.6), 0),
        "pad": (mix(line, muted, 0.2), 0),
        "steel": (mix(ink, accent, 0.12), 0.35),
        "band": (mix(line, accent, 0.75), 0.45),
        "panel": ([1, 1, 1], 0.45),
        "signal": (accent, 1.6),
        "leaf": ([0.02, 0.085, 0.075], 0),
        "trunk": ([0.03, 0.03, 0.035], 0),
    }


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return Builder(palette())


def export(builder, name):
    builder.build(name)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_extras=True,
    )
    print(f"{path.name}: {path.stat().st_size / 1024:.0f} KB, {len(builder.faces)} mặt")


# ------------------------------------------------------------- hình học phẳng ----
def edges(ring):
    return zip(ring, ring[1:] + ring[:1], strict=True)


def inside(point, ring):
    x, y = point
    hit = False
    for (xi, yi), (xj, yj) in edges(ring):
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
    return hit


def segment_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2 if length2 else 0
    t = max(0, min(1, t))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def ring_distance(p, ring):
    return min(segment_distance(p, a, b) for a, b in edges(ring))


def clean(ring, min_edge=0.5):
    """Bỏ điểm khép trùng và điểm sát nhau, trả về đa giác ngược chiều kim đồng hồ."""
    out = []
    for p in ring:
        if not out or math.dist(p, out[-1]) > min_edge:
            out.append(p)
    if math.dist(out[0], out[-1]) <= min_edge:
        out.pop()
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in edges(out))
    return out if area > 0 else out[::-1]


def outset(ring, d):
    """Nới đa giác ngược chiều kim đồng hồ ra ``d`` mét, góc nhọn bị hãm lại."""
    out = []
    for i, p in enumerate(ring):
        a, b = ring[i - 1], ring[(i + 1) % len(ring)]
        n = []
        for u, v in ((a, p), (p, b)):
            length = math.dist(u, v)
            n.append(((v[1] - u[1]) / length, (u[0] - v[0]) / length))
        dot = n[0][0] * n[1][0] + n[0][1] * n[1][1]
        k = d / max(1 + dot, 0.6)
        out.append((p[0] + (n[0][0] + n[1][0]) * k, p[1] + (n[0][1] + n[1][1]) * k))
    return out


def long_axis(ring):
    """Hình chữ nhật bao nhỏ nhất: (góc trục dài, tâm, dài, rộng)."""
    best = None
    for step in range(180):
        a = math.radians(step)
        c, s = math.cos(a), math.sin(a)
        u = [x * c + y * s for x, y in ring]
        v = [-x * s + y * c for x, y in ring]
        length, width = max(u) - min(u), max(v) - min(v)
        if length >= width and (best is None or length * width < best[0]):
            mu, mv = (max(u) + min(u)) / 2, (max(v) + min(v)) / 2
            best = (length * width, a, (mu * c - mv * s, mu * s + mv * c), length, width)
    return best[1:]


# ------------------------------------------------------------------ mái, nhà ga ----
def curved_roof(b, ring, height, mat, step, skirt):
    """Mái cong phủ kín đa giác: lưới ô ``step`` mét, độ cao theo hàm ``height(x, y)``."""
    angle, center, length, width = long_axis(ring)
    c, s = math.cos(angle), math.sin(angle)
    bm = bmesh.new()
    bm.faces.new([bm.verts.new((x, y, 0)) for x, y in ring])
    for normal, extent in (((c, s, 0), length), ((-s, c, 0), width)):
        n = max(2, round(extent / step))
        for k in range(1, n):
            d = -extent / 2 + extent * k / n
            bmesh.ops.bisect_plane(
                bm,
                geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                plane_co=(center[0] + normal[0] * d, center[1] + normal[1] * d, 0),
                plane_no=normal,
            )
    bm.verts.index_update()
    verts = [(v.co.x, v.co.y, height(v.co.x, v.co.y)) for v in bm.verts]
    b.add(verts, [[v.index for v in f.verts] for f in bm.faces], mat, facing=(0, 0, 1))
    # diềm mái
    for edge in bm.edges:
        if len(edge.link_faces) != 1:
            continue
        p, q = (verts[v.index] for v in edge.verts)
        mid = edge.link_faces[0].calc_center_median()
        out = (q[1] - p[1], p[0] - q[0], 0)
        if out[0] * (p[0] - mid.x) + out[1] * (p[1] - mid.y) < 0:
            out = (-out[0], -out[1], 0)
        low = min(p[2], q[2]) - skirt
        b.add([p, q, (q[0], q[1], low), (p[0], p[1], low)], [[0, 1, 2, 3]], mat, facing=out)
    bm.free()


class Terminal:
    """Nhà ga: tường kính hai tầng, mái phồng theo khoảng cách tới mép, mái hiên phía đường bộ."""

    def __init__(self, building):
        self.ring = clean([xy(p) for p in building["polygon"]])
        self.eave = building["height_m"] + 3
        self.roof_ring = outset(self.ring, 2.2)
        self.angle, self.center, self.length, self.width = long_axis(self.ring)
        self.reach = min(self.width / 2, 42)
        self.rise = min(self.reach * 0.34, 13)
        self.wave = 1.6 if self.length > 400 else 0.0  # nhà dài: mái gợn sóng nhẹ

    def roof_height(self, x, y):
        d = min(ring_distance((x, y), self.roof_ring) / self.reach, 1)
        u = (x - self.center[0]) * math.cos(self.angle) + (y - self.center[1]) * math.sin(
            self.angle
        )
        bump = self.rise * math.sin(d * math.pi / 2)
        return self.eave + 0.4 + bump + self.wave * d * math.sin(u * 2 * math.pi / 96)

    def shell(self, b, rng):
        b.prism(self.ring, 0, self.eave, "wall")
        curved_roof(b, self.roof_ring, self.roof_height, "roof", 9, 1.3)
        floors = ((0.06, 0.44), (0.53, 0.93))
        for p, q in edges(self.ring):
            length = math.dist(p, q)
            if length < 3:
                continue
            ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
            nx, ny = uy, -ux
            bays = max(1, round(length / 5.5))
            for floor, (lo, hi) in enumerate(floors):
                for k in range(bays):
                    s0, s1 = length * k / bays + 0.3, length * (k + 1) / bays - 0.3
                    quad = [
                        (p[0] + ux * s + nx * 0.12, p[1] + uy * s + ny * 0.12, self.eave * h)
                        for s, h in ((s0, lo), (s1, lo), (s1, hi), (s0, hi))
                    ]
                    # tầng trên là sảnh chờ, sáng đều hơn tầng dưới
                    lit = rng.random() < (0.8 if floor else 0.45)
                    pane = "warm" if lit else rng.choice(("warm_dim", "cool"))
                    b.add(quad, [[0, 1, 2, 3]], pane, facing=(nx, ny, 0))

    def canopy(self, b, roots, footprints):
        """Mái hiên có cột ở các cạnh dài không gắn ống lồng (phía đường bộ)."""
        for p, q in edges(self.ring):
            length = math.dist(p, q)
            if length < 45 or any(segment_distance(r, p, q) < 25 for r in roots):
                continue
            ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
            nx, ny = uy, -ux
            angle = math.atan2(uy, ux)
            depth, z = 11.0, self.eave * 0.5

            def at(s, out, p=p, ux=ux, uy=uy, nx=nx, ny=ny):
                return p[0] + ux * s + nx * out, p[1] + uy * s + ny * out

            if any(inside(at(length / 2, depth), ring) for ring in footprints):
                continue
            b.box((*at(length / 2, depth / 2), z), (length - 4, depth, 0.7), "slab", angle)
            b.box((*at(length / 2, depth), z - 0.05), (length - 4, 0.25, 0.35), "lamp", angle)
            for k in range(int(length // 14) + 1):
                s = 4 + (length - 8) * k / max(1, int(length // 14))
                b.box((*at(s, depth - 1.5), z / 2), (0.8, 0.8, z), "slab", angle)

    def ribs(self, b):
        """Gân mái cách nhau 24 m và dải lấy sáng xen giữa, ôm theo mặt mái."""
        c, s = math.cos(self.angle), math.sin(self.angle)
        n = max(2, round(self.length / 24))
        cells = max(4, round(self.width / 4))
        for k in range(1, 2 * n):
            u = -self.length / 2 + self.length * k / (2 * n)
            rib = k % 2 == 0
            half = 0.7 if rib else 1.0
            for i in range(cells):
                v0, v1 = (-self.width / 2 + self.width * j / cells for j in (i, i + 1))
                quad = [
                    (self.center[0] + a * c - v * s, self.center[1] + a * s + v * c)
                    for a, v in ((u - half, v0), (u + half, v0), (u + half, v1), (u - half, v1))
                ]
                middle = [sum(p[j] for p in quad) / 4 for j in (0, 1)]
                if not all(inside(p, self.roof_ring) for p in quad):
                    continue
                depth = ring_distance(middle, self.roof_ring)
                if not rib and depth < 12:
                    continue
                top = [(x, y, self.roof_height(x, y) + (0.7 if rib else 0.9)) for x, y in quad]
                b.add(top, [[0, 1, 2, 3]], "rib" if rib else "skylight", facing=(0, 0, 1))


def hangar(b, ring):
    eave = 9
    angle, center, _, width = long_axis(ring)
    rise = min(width * 0.3, 15)
    b.prism(ring, 0, eave, "wall")
    roof = outset(ring, 0.6)
    half = max(
        abs(-(x - center[0]) * math.sin(angle) + (y - center[1]) * math.cos(angle)) for x, y in roof
    )

    def height(x, y):
        v = -(x - center[0]) * math.sin(angle) + (y - center[1]) * math.cos(angle)
        return eave + 0.2 + rise * math.sqrt(max(0, 1 - (v / half) ** 2))

    curved_roof(b, roof, height, "hangar_roof", 7, 0.5)
    # cửa hangar sáng đèn ở hai đầu hồi
    for p, q in edges(ring):
        along = abs(math.cos(math.atan2(q[1] - p[1], q[0] - p[0]) - angle))
        length = math.dist(p, q)
        if along > 0.5 or length < 25:
            continue
        ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
        quad = [
            (p[0] + ux * s + uy * 0.4, p[1] + uy * s - ux * 0.4, z)
            for s, z in (
                (length * 0.12, 0.3),
                (length * 0.88, 0.3),
                (length * 0.88, 8),
                (length * 0.12, 8),
            )
        ]
        b.add(quad, [[0, 1, 2, 3]], "warm_dim", facing=(uy, -ux, 0))


def city_windows(b, rng, buildings):
    """Cửa sổ sáng đèn thưa trên nhà quanh sân bay, để khối nhà không trơ ở cảnh đêm."""
    for building in buildings:
        ring, height = clean([xy(p) for p in building["polygon"]]), building["height_m"]
        if len(ring) < 3:
            continue
        for p, q in edges(ring):
            length = math.dist(p, q)
            if length < 6:
                continue
            ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
            for z in range(2, int(height) - 1, 4):
                s = rng.uniform(1, 9)
                while s < length - 4:
                    w = rng.choice((1.6, 1.6, 3.2, 6.0))
                    if s + w < length - 1 and rng.random() < 0.4:
                        quad = [
                            (p[0] + ux * a + uy * 0.15, p[1] + uy * a - ux * 0.15, z + h)
                            for a, h in ((s, 0), (s + w, 0), (s + w, 1.7), (s, 1.7))
                        ]
                        pane = rng.choice(("warm", "warm_dim", "warm_dim", "cool"))
                        b.add(quad, [[0, 1, 2, 3]], pane, facing=(uy, -ux, 0))
                    s += w + rng.uniform(3, 14)


def control_tower(b, x, y):
    at = (x, y, 0)
    b.lathe([(17, 0), (17, 6.5), (15.8, 7.2)], "wall", 28, at)
    b.lathe([(16.9, 2), (17.12, 2.1), (17.12, 5.2), (16.9, 5.3)], "warm", 28, at)
    # thân thắt eo, sáu sống đứng
    shaft = [(6.6, 7), (5.0, 22), (4.4, 40), (4.8, 50), (7.6, 57)]
    b.lathe(shaft, "body", 24, at)
    for k in range(6):
        a = 2 * math.pi * k / 6
        for (r0, z0), (r1, z1) in itertools.pairwise(shaft):
            b.bar(
                (x + (r0 + 0.2) * math.cos(a), y + (r0 + 0.2) * math.sin(a), z0),
                (x + (r1 + 0.2) * math.cos(a), y + (r1 + 0.2) * math.sin(a), z1),
                0.8,
                "belly",
            )
    b.lathe([(7.6, 57), (11.4, 59), (11.4, 60.6), (10.2, 61)], "slab", 24, at)
    for px, py in kit.circle(24, 11.2):
        b.bar((x + px, y + py, 60.6), (x + px, y + py, 61.9), 0.12, "wing")
    b.lathe([(11.35, 61.8), (11.35, 62)], "wing", 24, at)
    # buồng kính nghiêng ra ngoài, có đố
    b.lathe([(8.6, 61), (11.2, 67.6)], "warm", 16, at)
    for k in range(16):
        a = 2 * math.pi * k / 16
        b.bar(
            (x + 8.65 * math.cos(a), y + 8.65 * math.sin(a), 61),
            (x + 11.25 * math.cos(a), y + 11.25 * math.sin(a), 67.6),
            0.35,
            "dark",
        )
    b.lathe([(12.6, 67.6), (12.9, 68.6), (11, 69.8), (4, 71)], "body", 24, at)
    b.lathe([(3.4, 70.6), (3.4, 73), (2.8, 73.4)], "belly", 16, at)
    b.lathe([(0.5, 73), (0.22, 92)], "wing", 8, at)
    for px, py, h in ((7, 0, 78), (-6, 4, 76), (-3, -7, 77)):
        b.lathe([(0.16, 69.5), (0.1, h)], "wing", 5, (x + px, y + py, 0))
    b.lathe(
        [(0.4, 73.4), (2.6, 74.6), (3.1, 76.6), (2.3, 78.8), (0.3, 79.8)],
        "body",
        16,
        (x + 1, y, 0),
    )
    b.blob((x, y, 92.6), 0.9, "red")


# ------------------------------------------------------------- ống lồng, chỗ đỗ ----
def jet_bridge(b, path, height):
    """Ống lồng: trụ xoay ở gốc, hai đoạn lồng nhau có dải cửa sổ, buồng ốp vào máy bay."""
    b.lathe(
        [(2.6, height - 1.7), (2.6, height + 1.7), (1.6, height + 2.1)],
        "slab",
        14,
        (*path[0], 0),
    )
    b.lathe([(0.9, 0), (0.9, height - 1.7)], "wall", 8, (*path[0], 0))
    for i, (p, q) in enumerate(itertools.pairwise(path)):
        length = math.dist(p, q)
        if length < 1:
            continue
        angle = math.atan2(q[1] - p[1], q[0] - p[0])
        parts = (
            ((0.0, 0.56, 3.3, 3.2), (0.5, 1.0, 2.8, 2.7))
            if length > 18
            else ((0.0, 1.0, 3.1, 3.0),)
        )
        for s0, s1, w, h in parts:
            s = (s0 + s1) / 2
            mid = (p[0] + (q[0] - p[0]) * s, p[1] + (q[1] - p[1]) * s)
            span = length * (s1 - s0) + 0.6
            b.box((*mid, height), (span, w, h), "slab" if i else "wing", angle)
            b.box((*mid, height + 0.35), (span - 1.2, w + 0.12, 0.7), "warm", angle)
    end, before = path[-1], path[-2]
    angle = math.atan2(end[1] - before[1], end[0] - before[0])
    b.box((*end, height), (3.4, 4.0, 3.6), "belly", angle)
    mid = [(a * 0.3 + c * 0.7) for a, c in zip(before, end, strict=True)]
    b.box((*mid, height / 2 - 0.6), (0.9, 2.2, height - 1.6), "wall", angle)
    b.box((*mid, 0.5), (1.2, 3.6, 1.0), "dark", angle)


def plan_stands(terminals, bridges, footprints):
    """Chỗ đỗ suy từ đầu ngoài ống lồng: mũi quay vào nhà ga, cửa trước bên trái khớp ống lồng."""
    walls = [e for t in terminals for e in edges(t.ring) if math.dist(*e) > 20]
    stands = []
    for path in bridges:
        root, end = path[0], path[-1]
        a, c = min(walls, key=lambda e: segment_distance(root, *e))
        length = math.dist(a, c)
        # pháp tuyến ngoài của tường; mũi máy bay ngược lại
        hx, hy = -(c[1] - a[1]) / length, (c[0] - a[0]) / length
        twin = sum(math.dist(end, other[-1]) < 13 for other in bridges) > 1
        k = WIDEBODY if twin else 1.0
        door = (12.8 * k, 2.0 * k + 1.7)  # cửa trước bên trái
        x = end[0] - (hx * door[0] - hy * door[1])
        y = end[1] - (hy * door[0] + hx * door[1])
        if any(math.dist((x, y), (sx, sy)) < 17.5 * (k + sk) + 3 for sx, sy, _, sk in stands):
            continue
        spots = [(x + hx * d, y + hy * d) for d in (-20 * k, 0, 20 * k)]
        if any(inside(p, ring) for p in spots for ring in footprints):
            continue
        stands.append((x, y, math.degrees(math.atan2(hy, hx)), k))
    return stands


def scatter(rng, footprints, count, gap, offset):
    """Điểm rải quanh nhà: cách tường ``offset`` mét, không nằm trên sân đỗ, đường lăn, nhà."""
    aprons = [[xy(p) for p in a["polygon"]] for a in DATA["aprons"]]
    lanes = [
        pair
        for way, clear in ((DATA["taxiways"], 30), (DATA["runways"], 110))
        for w in way
        for pair in ((*e, clear) for e in itertools.pairwise([xy(p) for p in w["path"]]))
    ]
    out = []
    for _ in range(count * 40):
        if len(out) == count:
            break
        ring = rng.choice(footprints)
        a, c = rng.choice(list(edges(ring)))
        length = math.dist(a, c)
        t, d = rng.random(), rng.uniform(*offset)
        p = (
            a[0] + (c[0] - a[0]) * t + (c[1] - a[1]) / length * d,
            a[1] + (c[1] - a[1]) * t - (c[0] - a[0]) / length * d,
        )
        if any(math.dist(p, q) < gap for q in out):
            continue
        near = [r for r in footprints if math.dist(p, r[0]) < 400]
        if any(inside(p, r) for r in near + aprons):
            continue
        if any(segment_distance(p, u, v) < clear for u, v, clear in lanes):
            continue
        out.append((round(p[0], 1), round(p[1], 1)))
    return out


def build():
    rng = random.Random(7)
    footprints = [clean([xy(p) for p in x["polygon"]]) for x in DATA["buildings"]]
    footprints = [r for r in footprints if len(r) > 2]
    terminals = [Terminal(x) for x in DATA["buildings"] if x["kind"] == "terminal"]

    def from_wall(p):
        return min(ring_distance(p, t.ring) for t in terminals)

    # OSM vẽ ống lồng theo chiều bất kỳ: cho đi từ nhà ga ra máy bay
    bridges = [[xy(p) for p in x["path"]] for x in DATA["jetBridges"]]
    bridges = [p if from_wall(p[0]) <= from_wall(p[-1]) else p[::-1] for p in bridges if len(p) > 1]

    b = reset()
    for t in terminals:
        t.shell(b, rng)
        t.canopy(b, [p[0] for p in bridges], footprints)
    for x in DATA["buildings"]:
        if x["kind"] == "hangar":
            hangar(b, clean([xy(p) for p in x["polygon"]]))
    export(b, "airport")

    # đài và ống lồng tách file để mỗi file dưới trần 1 MB của pre-commit
    b = reset()
    for tower in DATA["towers"]:
        control_tower(b, *xy(tower["position"]))
    for path in bridges:
        jet_bridge(b, path, 4.6)
    export(b, "airport-bridges")

    b = reset()
    for t in terminals:
        t.ribs(b)
    # cửa sổ nhà quanh sân bay đi chung file với gân mái: hai thứ đều không đổ bóng
    near = [x for x in DATA["buildings"] if from_wall(xy(x["polygon"][0])) < 750]
    city_windows(b, rng, [x for x in near if x["kind"] in ("inside", "outside")])
    export(b, "airport-ribs")

    b = reset()
    kit.airliner(b)
    kit.ground_crew(b)  # luôn đi cùng máy bay: chung file thì bớt một lệnh vẽ
    export(b, "aircraft")

    b = reset()
    kit.lattice_tower(b)
    export(b, "gnb-tower")

    b = reset()
    kit.tree(b)
    export(b, "tree")

    stands = plan_stands(terminals, bridges, footprints)
    near = [r for r in footprints if from_wall(r[0]) < 600]
    props = {
        "note": "Sinh bởi scripts/build_airport.py; mét đông/bắc quanh anchor, chỉ để minh họa",
        "stands": [
            {"x": round(x, 1), "y": round(y, 1), "heading_deg": round(h, 1), "scale": k}
            for x, y, h, k in stands
        ],
        "trees": scatter(rng, near, 260, 7, (4, 14)),
        "lamps": scatter(rng, footprints, 320, 45, (5, 12)),
    }
    PROPS.write_text(json.dumps(props, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in props.items() if k != "note"})


if __name__ == "__main__":
    build()
