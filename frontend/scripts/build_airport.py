"""Dựng mô hình 3D sân bay (airport.glb) bằng Blender chạy nền.

Chạy trong thư mục frontend/:
    blender --background --factory-startup --python scripts/build_airport.py

Vị trí lấy từ src/map/tsn-airport.json (OpenStreetMap, ODbL), màu lấy từ token trong
src/index.css. Hình dáng và chiều cao chỉ để minh họa. Trục: x đông, y bắc, z cao (m),
gốc tại khóa ``anchor``.
"""

import itertools
import json
import math
import re
from pathlib import Path

import bmesh
import bpy

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "src/map/tsn-airport.json").read_text(encoding="utf-8"))
CSS = (ROOT / "src/index.css").read_text(encoding="utf-8")
OUT = ROOT / "public/airport"
M_PER_DEG = 40.03e6 / 360  # cùng hằng số với deck.gl (src/map/view.ts)
LON0, LAT0 = DATA["anchor"]


def xy(point):
    lon, lat = point
    return ((lon - LON0) * M_PER_DEG * math.cos(math.radians(LAT0)), (lat - LAT0) * M_PER_DEG)


def token(name):
    match = re.search(rf"--color-{name}:\s*#([0-9a-fA-F]{{6}})", CSS)
    if not match:
        raise ValueError(f"Không thấy token màu {name} trong index.css")
    srgb = [int(match[1][i : i + 2], 16) / 255 for i in (0, 2, 4)]
    return [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]


def material(name, rgb, glow=0.0, rough=0.6, metal=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (*rgb, 1)
    node.inputs["Roughness"].default_value = rough
    node.inputs["Metallic"].default_value = metal
    if glow:
        node.inputs["Emission Color"].default_value = (*rgb, 1)
        node.inputs["Emission Strength"].default_value = glow
    return mat


def mix(a, b, t):
    return [x + (y - x) * t for x, y in zip(a, b, strict=False)]


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def add_mesh(name, verts, faces, mat):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def prism(name, ring, z0, z1, mat):
    """Khối đứng theo đa giác ``ring`` [(x, y)] không lặp điểm cuối."""
    n = len(ring)
    verts = [(x, y, z0) for x, y in ring] + [(x, y, z1) for x, y in ring]
    faces = [list(range(n)), list(range(n, 2 * n))]
    faces += [[i, (i + 1) % n, (i + 1) % n + n, i + n] for i in range(n)]
    return add_mesh(name, verts, faces, mat)


def lathe(name, profile, mat, segments=20, at=(0, 0, 0), caps=True):
    """Khối tròn xoay quanh trục đứng; ``profile`` là [(bán kính, z)] từ dưới lên."""
    verts, faces = [], []
    for radius, z in profile:
        for k in range(segments):
            a = 2 * math.pi * k / segments
            verts.append((at[0] + radius * math.cos(a), at[1] + radius * math.sin(a), at[2] + z))
    for ring in range(len(profile) - 1):
        for k in range(segments):
            a, b = ring * segments + k, ring * segments + (k + 1) % segments
            faces.append([a, b, b + segments, a + segments])
    if caps:
        faces.append(list(range(segments)))
        faces.append(list(range((len(profile) - 1) * segments, len(profile) * segments)))
    return add_mesh(name, verts, faces, mat)


def box(name, center, size, mat, angle=0.0):
    cx, cy, cz = center
    lx, ly, lz = (s / 2 for s in size)
    c, s = math.cos(angle), math.sin(angle)
    ring = [
        (cx + x * c - y * s, cy + x * s + y * c)
        for x, y in ((-lx, -ly), (lx, -ly), (lx, ly), (-lx, ly))
    ]
    return prism(name, ring, cz - lz, cz + lz, mat)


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


def arched_roof(name, ring, eave, rise, mat):
    """Mái vòm: trụ nửa elip dọc trục dài, cắt theo đúng mặt bằng nhà."""
    angle, (cx, cy), length, width = long_axis(ring)
    c, s = math.cos(angle), math.sin(angle)
    half, n = width / 2 + 0.5, 16
    section = [
        (half * math.cos(math.pi * i / n), eave + rise * math.sin(math.pi * i / n))
        for i in range(n + 1)
    ]
    section += [(-half, eave - 0.4), (half, eave - 0.4)]
    m = len(section)
    verts = []
    for u in (-length / 2 - 1, length / 2 + 1):
        verts += [(cx + u * c - v * s, cy + u * s + v * c, z) for v, z in section]
    faces = [list(range(m)), list(range(m, 2 * m))]
    faces += [[i, (i + 1) % m, (i + 1) % m + m, i + m] for i in range(m)]
    roof = add_mesh(name, verts, faces, mat)
    cutter = prism(name + "-cut", ring, eave - 1, eave + rise + 2, mat)
    modifier = roof.modifiers.new("cut", "BOOLEAN")
    modifier.operation = "INTERSECT"
    modifier.solver = "EXACT"
    modifier.object = cutter
    bpy.context.view_layer.objects.active = roof
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.data.objects.remove(cutter)
    return roof


def roof_ribs(name, ring, eave, rise, mat):
    """Gân ngang rộng 2 m, cách nhau 24 m, ôm theo mái vòm để thấy độ cong."""
    angle, (cx, cy), length, width = long_axis(ring)
    c, s = math.cos(angle), math.sin(angle)
    half, n = width / 2 + 0.5, 16

    def at(u, v):
        return (cx + u * c - v * s, cy + u * s + v * c)

    for k in range(1, int(length // 24) + 1):
        u = -length / 2 + k * 24
        for i in range(n):
            (v0, z0), (v1, z1) = (
                (half * math.cos(math.pi * j / n), eave + rise * math.sin(math.pi * j / n) + 0.4)
                for j in (i, i + 1)
            )
            if not inside(at(u, (v0 + v1) / 2), ring):
                continue
            verts = [
                (*at(u - 1, v0), z0),
                (*at(u + 1, v0), z0),
                (*at(u + 1, v1), z1),
                (*at(u - 1, v1), z1),
            ]
            rib = add_mesh(f"{name}-{k}-{i}", verts, [[0, 1, 2, 3]], mat)
            # miếng phẳng đứng riêng: recalc_face_normals chọn hướng tùy ý, ép quay lên
            if rib.data.polygons[0].normal.z < 0:
                rib.data.flip_normals()


def facade(name, ring, z0, z1, mat, mullion):
    """Dải kính sáng quanh nhà, có đố đứng mỗi 14 m."""
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1], strict=False))
    for i, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1], strict=False)):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < 4:
            continue
        nx, ny = (dy / length, -dx / length) if area > 0 else (-dy / length, dx / length)
        p, q = (a[0] + nx * 0.4, a[1] + ny * 0.4), (b[0] + nx * 0.4, b[1] + ny * 0.4)
        add_mesh(f"{name}-glass{i}", [(*p, z0), (*q, z0), (*q, z1), (*p, z1)], [[0, 1, 2, 3]], mat)
        for k in range(1, int(length // 14) + 1):
            t = k * 14 / length
            box(
                f"{name}-m{i}-{k}",
                (p[0] + dx * t + nx * 0.2, p[1] + dy * t + ny * 0.2, (z0 + z1) / 2),
                (0.7, 0.7, z1 - z0 + 1.2),
                mullion,
                math.atan2(dy, dx),
            )


def airliner(mats):
    """Máy bay cỡ A320, mũi theo +x, bánh chạm đất tại z = 0. Trả về danh sách object mẫu."""
    body, wing, accent, dark = mats
    parts = []
    z = 4.0
    # thân: các vòng tròn dọc trục x
    stations = [
        (19.0, 0.15, 0),
        (17.6, 1.1, 0),
        (15.5, 1.75, 0),
        (12.0, 2.0, 0),
        (-8.0, 2.0, 0),
        (-13.0, 1.55, 0.45),
        (-18.5, 0.35, 1.3),
    ]
    seg = 10
    verts, faces = [], []
    for x, r, lift in stations:
        for k in range(seg):
            a = 2 * math.pi * k / seg
            verts.append((x, r * math.cos(a), z + lift + r * math.sin(a)))
    for i in range(len(stations) - 1):
        for k in range(seg):
            a, b = i * seg + k, i * seg + (k + 1) % seg
            faces.append([a, b, b + seg, a + seg])
    faces += [list(range(seg)), list(range((len(stations) - 1) * seg, len(stations) * seg))]
    parts.append(add_mesh("fuselage", verts, faces, body))

    def slab(name, outline, z0, z1, mat):
        parts.append(prism(name, outline, z0, z1, mat))

    for side in (1, -1):
        slab(
            f"wing{side}",
            [(3.5, side * 1.6), (-5.5, side * 17.9), (-7.6, side * 17.9), (-4.6, side * 1.6)],
            z - 1.0,
            z - 0.6,
            wing,
        )
        slab(
            f"tail{side}",
            [(-13.0, side * 0.8), (-17.6, side * 6.2), (-19.0, side * 6.2), (-17.4, side * 0.8)],
            z + 0.8,
            z + 1.1,
            wing,
        )
        engine = lathe(
            f"engine{side}",
            [(0.95, -1.9), (1.15, -1.0), (1.0, 1.4), (0.7, 2.0)],
            accent,
            segments=8,
        )
        engine.rotation_euler = (0, math.pi / 2, 0)
        engine.location = (0.6, side * 5.9, z - 2.0)
        parts.append(engine)
        parts.append(box(f"gear{side}", (-2.0, side * 3.0, 1.1), (1.2, 0.7, 2.2), dark))
    parts.append(box("gear-nose", (13.0, 0, 1.1), (0.8, 0.5, 2.2), dark))
    # cánh đuôi đứng
    fin = [(-12.0, z + 1.6), (-16.6, z + 8.4), (-18.8, z + 8.4), (-18.2, z + 1.8)]
    verts = [(x, -0.18, h) for x, h in fin] + [(x, 0.18, h) for x, h in fin]
    faces = [[0, 1, 2, 3], [4, 5, 6, 7]] + [
        [i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4] for i in range(4)
    ]
    parts.append(add_mesh("fin", verts, faces, accent))
    # hàng cửa sổ sáng hai bên
    for side in (1, -1):
        parts.append(
            box(f"windows{side}", (2.0, side * 1.96, z + 0.55), (20.0, 0.12, 0.35), accent)
        )
    return parts


def place_copies(parts, x, y, heading, tag):
    """Đặt bản sao liên kết (dùng chung lưới) của cả máy bay."""
    holder = bpy.data.objects.new(f"plane{tag}", None)
    bpy.context.collection.objects.link(holder)
    holder.location = (x, y, 0)
    holder.rotation_euler = (0, 0, heading)
    for part in parts:
        copy = part.copy()
        bpy.context.collection.objects.link(copy)
        copy.parent = holder


def inside(point, ring):
    x, y = point
    hit = False
    for (xi, yi), (xj, yj) in zip(ring, ring[-1:] + ring[:-1], strict=False):
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
    return hit


def merge():
    """Gộp mọi mảnh thành một lưới (mỗi vật liệu một primitive) để trình duyệt vẽ nhẹ."""
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for obj in bpy.context.scene.objects:
        obj.select_set(obj.type == "MESH")
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.join()
    for obj in [o for o in bpy.context.scene.objects if o.type == "EMPTY"]:
        bpy.data.objects.remove(obj)


def export(name):
    merge()
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT / name),
        export_format="GLB",
        export_yup=True,
        export_apply=True,
    )
    print(f"{name}: {(OUT / name).stat().st_size / 1024:.0f} KB")


def build_airport():
    reset()
    line, muted, ink, accent, surface, danger = (
        token(n) for n in ("line", "muted", "ink", "accent", "surface", "danger")
    )
    wall = material("wall", mix(line, muted, 0.25))
    roof = material("roof", mix(muted, ink, 0.55), rough=0.35)
    hangar_roof = material("hangar-roof", mix(line, muted, 0.6), rough=0.4)
    # kính dịu hơn màu accent, vốn dành cho trạm 5G và mục đang chọn
    glass = material("glass", mix(muted, ink, 0.7), glow=0.55, rough=0.1)
    white = material("white", ink, rough=0.3)
    wing = material("wing", mix(muted, ink, 0.5), rough=0.4)
    dark = material("dark", surface)
    beacon = material("beacon", danger, glow=3.0)

    footprints, terminals, roofs = [], [], []
    for i, b in enumerate(DATA["buildings"]):
        ring = [xy(p) for p in b["polygon"]]
        if ring[0] == ring[-1]:
            ring = ring[:-1]
        if len(ring) < 3:
            continue
        footprints.append(ring)
        if b["kind"] == "terminal":
            terminals.append(ring)
            eave = b["height_m"] + 3
            prism(f"terminal{i}", ring, 0, eave, wall)
            facade(f"terminal{i}", ring, eave * 0.25, eave * 0.85, glass, roof)
            rise = min(long_axis(ring)[3] * 0.18, 14)
            arched_roof(f"troof{i}", ring, eave, rise, roof)
            roofs.append((f"rib{i}", ring, eave, rise))
        elif b["kind"] == "hangar":
            prism(f"hangar{i}", ring, 0, 9, wall)
            width = long_axis(ring)[3]
            arched_roof(f"hroof{i}", ring, 9, min(width * 0.32, 16), hangar_roof)

    for i, tower in enumerate(DATA["towers"]):
        at = (*xy(tower["position"]), 0)
        lathe(f"tower-base{i}", [(16, 0), (16, 6), (12, 8)], wall, at=at)
        lathe(f"tower-shaft{i}", [(8, 8), (5, 30), (4.6, 52), (6.5, 58)], white, at=at)
        lathe(f"tower-cab{i}", [(8, 58), (13, 68)], glass, segments=12, at=at)
        lathe(
            f"tower-roof{i}", [(14.5, 68), (14.5, 70), (9, 73), (2, 74)], white, segments=12, at=at
        )
        lathe(f"tower-mast{i}", [(0.8, 74), (0.5, 92)], wing, segments=8, at=at)
        lathe(
            f"tower-dome{i}",
            [(0.5, 74), (3.6, 76), (4.2, 79), (3.0, 82), (0.3, 83.5)],
            white,
            at=(at[0] + 7, at[1], 0),
        )
        lathe(f"tower-light{i}", [(0.2, 92), (1.6, 93.5), (0.2, 95)], beacon, segments=8, at=at)

    model = airliner((white, wing, material("tail", accent, glow=0.35), dark))
    placed = []

    def nearest_terminal(p):
        return min(math.dist(p, v) for ring in terminals for v in ring)

    for bridge in DATA["jetBridges"]:
        path = [xy(p) for p in bridge["path"]]
        if len(path) < 2:
            continue
        for a, b in itertools.pairwise(path):
            length = math.dist(a, b)
            angle = math.atan2(b[1] - a[1], b[0] - a[0])
            box(
                "bridge",
                ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 5.5),
                (length + 1, 3.2, 3.0),
                wing,
                angle,
            )
        inner, outer = sorted((path[0], path[-1]), key=nearest_terminal)
        lathe("bridge-leg", [(0.8, 0), (0.8, 4)], dark, segments=8, at=(*outer, 0))
        away = math.dist(inner, outer)
        if away < 1:
            continue
        ux, uy = (outer[0] - inner[0]) / away, (outer[1] - inner[1]) / away
        center = (outer[0] + ux * 20, outer[1] + uy * 20)
        if any(math.dist(center, c) < 40 for c in placed):
            continue
        if any(inside(center, ring) for ring in footprints):
            continue
        placed.append(center)
        place_copies(model, *center, math.atan2(-uy, -ux), len(placed))
    for part in model:
        bpy.data.objects.remove(part)
    print(f"máy bay đỗ: {len(placed)}, nhà ga: {len(terminals)}")
    export("airport.glb")

    # gân mái tách file riêng để mỗi file dưới trần 1 MB của pre-commit
    reset()
    rib = material("rib", token("line"), rough=0.5)
    for name, ring, eave, rise in roofs:
        roof_ribs(name, ring, eave, rise, rib)
    export("airport-ribs.glb")


if __name__ == "__main__":
    build_airport()
