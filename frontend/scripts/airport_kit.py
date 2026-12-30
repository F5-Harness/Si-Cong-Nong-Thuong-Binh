"""Bộ dựng hình cho build_airport.py: gom lưới theo vật liệu, khối cơ bản, máy bay, trạm 5G, xe.

Mọi mô hình: x là hướng mũi, y là bên trái, z là trục đứng, đơn vị mét. Hình dáng tự dựng để
minh họa, không theo bản vẽ và không mang màu nhận diện của hãng nào.
"""

import itertools
import math

import bmesh
import bpy


def to_srgb(c):
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def swatch_material(palette):
    """Một vật liệu cho cả bảng màu: mỗi màu là một điểm ảnh, mặt lưới chọn màu bằng tọa độ UV.

    Mỗi vật liệu là một lệnh vẽ trong trình duyệt; để hai chục vật liệu riêng thì cảnh tụt dưới
    60 khung/giây. ``palette``: tên -> (màu tuyến tính, độ phát sáng[, phần phản xạ còn lại]).
    """
    mat = bpy.data.materials.new("swatches")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = 0.45
    shader.inputs["Metallic"].default_value = 0
    base, glow = [], []
    for rgb, strength, *lit in palette.values():
        base += [*(to_srgb(c * (lit[0] if lit else 1.0)) for c in rgb), 1.0]
        glow += [*(to_srgb(c * strength) for c in rgb), 1.0]
    for name, pixels, socket in (("base", base, "Base Color"), ("glow", glow, "Emission Color")):
        image = bpy.data.images.new(name, len(palette), 1)
        image.pixels = pixels
        image.pack()
        node = nodes.new("ShaderNodeTexImage")
        node.image = image
        node.interpolation = "Closest"
        links.new(node.outputs["Color"], shader.inputs[socket])
    shader.inputs["Emission Strength"].default_value = 1.0
    return mat


def mix(a, b, t):
    return [x + (y - x) * t for x, y in zip(a, b, strict=True)]


def circle(n, radius=1.0, phase=0.0):
    return [
        (
            radius * math.cos(phase + 2 * math.pi * k / n),
            radius * math.sin(phase + 2 * math.pi * k / n),
        )
        for k in range(n)
    ]


class Builder:
    """Gom mọi mảnh vào một lưới; ``mat`` ở mọi hàm là tên màu trong bảng màu."""

    def __init__(self, palette):
        self.palette = palette
        self.verts, self.faces, self.face_mats = [], [], []
        self.up_facing = []  # (chỉ số mặt, hướng phải quay về) của các miếng hở

    def add(self, verts, faces, mat, facing=None):
        """Thêm một mảnh. Khối kín để ``facing`` trống; miếng hở phải nêu hướng quay mặt.

        ``mat`` là một tên màu hoặc danh sách dài bằng ``faces``.
        """
        base = len(self.verts)
        self.verts += [tuple(v) for v in verts]
        for i, face in enumerate(faces):
            if facing is not None:
                self.up_facing.append((len(self.faces), facing))
            self.faces.append([base + j for j in face])
            self.face_mats.append(mat[i] if isinstance(mat, list) else mat)

    def loft(self, rings, mat, caps=True):
        """Nối các vòng điểm cùng số điểm. ``mat`` có thể là hàm (đoạn, cạnh) -> vật liệu."""
        n = len(rings[0])
        faces, mats = [], []
        for i in range(len(rings) - 1):
            for k in range(n):
                a, b = i * n + k, i * n + (k + 1) % n
                faces.append([a, b, b + n, a + n])
                mats.append(mat(i, k) if callable(mat) else mat)
        if caps:
            faces += [list(range(n)), list(range((len(rings) - 1) * n, len(rings) * n))]
            mats += [mats[0], mats[-1]]
        self.add([p for ring in rings for p in ring], faces, mats)

    def prism(self, ring, z0, z1, mat):
        self.loft([[(x, y, z) for x, y in ring] for z in (z0, z1)], mat)

    def lathe(self, profile, mat, segments=20, at=(0, 0, 0)):
        """Khối tròn xoay quanh trục đứng; ``profile`` là [(bán kính, z)] từ dưới lên."""
        self.loft(
            [
                [(at[0] + x, at[1] + y, at[2] + z) for x, y in circle(segments, r)]
                for r, z in profile
            ],
            mat,
        )

    def lathe_x(self, profile, mat, segments=12, at=(0, 0, 0)):
        """Khối tròn xoay quanh trục x; ``profile`` là [(bán kính, x)]."""
        self.loft(
            [
                [(at[0] + x, at[1] + a, at[2] + b) for a, b in circle(segments, r)]
                for r, x in profile
            ],
            mat,
        )

    def box(self, center, size, mat, angle=0.0):
        cx, cy, cz = center
        lx, ly, lz = (s / 2 for s in size)
        c, s = math.cos(angle), math.sin(angle)
        corners = ((-lx, -ly), (lx, -ly), (lx, ly), (-lx, ly))
        ring = [(cx + x * c - y * s, cy + x * s + y * c) for x, y in corners]
        self.prism(ring, cz - lz, cz + lz, mat)

    def bar(self, a, b, width, mat):
        """Thanh tiết diện vuông nối hai điểm bất kỳ."""
        d = [q - p for p, q in zip(a, b, strict=True)]
        length = math.sqrt(sum(x * x for x in d))
        d = [x / length for x in d]
        ref = (0, 0, 1) if abs(d[2]) < 0.9 else (1, 0, 0)
        u = cross(d, ref)
        norm = math.sqrt(sum(x * x for x in u))
        u = [x / norm for x in u]
        v = cross(d, u)
        h = width / 2
        rings = [
            [
                tuple(p[i] + h * (su * u[i] + sv * v[i]) for i in range(3))
                for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))
            ]
            for p in (a, b)
        ]
        self.loft(rings, mat)

    def blob(self, center, radius, mat):
        """Bát diện nhỏ: đèn."""
        x, y, z = center
        ring = [(x + a, y + b, z) for a, b in circle(4, radius)]
        verts = [(x, y, z + radius), (x, y, z - radius), *ring]
        faces = [[0, 2 + k, 2 + (k + 1) % 4] for k in range(4)]
        faces += [[1, 2 + (k + 1) % 4, 2 + k] for k in range(4)]
        self.add(verts, faces, mat)

    def build(self, name, sharp_deg=38):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.verts, [], self.faces)
        mesh.materials.append(swatch_material(self.palette))
        names = list(self.palette)
        uv = mesh.uv_layers.new(name="swatch")
        for polygon, color in zip(mesh.polygons, self.face_mats, strict=True):
            u = (names.index(color) + 0.5) / len(names)
            for loop in polygon.loop_indices:
                uv.data[loop].uv = (u, 0.5)
        mesh["colors"] = names  # test đọc lại tên màu từ đây
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.faces.ensure_lookup_table()
        # recalc chọn hướng tùy ý cho miếng hở: ép về đúng phía đã nêu
        for index, facing in self.up_facing:
            face = bm.faces[index]
            face.normal_update()
            if sum(a * b for a, b in zip(face.normal, facing, strict=True)) < 0:
                face.normal_flip()
        bm.to_mesh(mesh)
        bm.free()
        # mặt cong bắt sáng mịn, cạnh gấp hơn sharp_deg vẫn sắc
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.set_sharp_from_angle(angle=math.radians(sharp_deg))
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        return obj


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


# ---------------------------------------------------------------- máy bay ----
def airliner(b, length=40.0, radius=2.0, span=35.0):
    """Máy bay hai động cơ; bánh chạm đất tại z = 0, x = 0 ở giữa thân."""
    k = radius / 2.0
    zc = 3.7 * k  # tâm thân
    nose = length / 2
    front = [
        (0.0, 0.08, -0.42),
        (0.35, 0.5, -0.38),
        (1.0, 0.92, -0.3),
        (1.9, 1.28, -0.2),
        (3.1, 1.62, -0.08),
        (4.6, 1.86, -0.02),
        (6.5, 2.0, 0.0),
    ]
    rear = [
        (14.0, 2.0, 0.0),
        (11.0, 1.84, 0.16),
        (8.0, 1.5, 0.46),
        (5.0, 1.05, 0.84),
        (2.4, 0.62, 1.16),
        (0.8, 0.34, 1.34),
        (0.0, 0.14, 1.42),
    ]
    seg = 16
    stations = [(nose - x * k, r * k, lift * k) for x, r, lift in front]
    stations += [(-nose + x * k, r * k, lift * k) for x, r, lift in rear]

    def paint(i, side):
        a = (360 / seg * (side + 0.5)) % 360
        up = 90 - abs(90 - a) if a < 180 else -1
        if i == 3 and 18 < up < 60:  # kính buồng lái
            return "dark"
        if 205 < a < 335:
            return "belly"
        return "tail" if i >= len(stations) - 5 and i > 6 else "body"

    b.loft(
        [
            [
                (x, r * math.cos(t), zc + lift + r * math.sin(t))
                for t in (2 * math.pi * j / seg for j in range(seg))
            ]
            for x, r, lift in stations
        ],
        paint,
    )

    # cửa sổ khoang khách
    pitch, z_win = 1.15 * k, zc + 0.5 * k
    y_win = math.sqrt(radius**2 - (0.5 * k) ** 2) + 0.03
    for i in range(int((length - 23 * k) / pitch)):
        x = nose - 8.2 * k - i * pitch
        for side in (1, -1):
            w, h = 0.29 * k, 0.3 * k
            quad = [
                (x - w, side * y_win, z_win - h),
                (x + w, side * y_win, z_win - h),
                (x + w, side * (y_win - 0.1 * k), z_win + h),
                (x - w, side * (y_win - 0.1 * k), z_win + h),
            ]
            b.add(quad, [[0, 1, 2, 3]], "warm", facing=(0, side, 0.2))

    foil = [
        (0, 0),
        (0.06, 0.045),
        (0.3, 0.07),
        (0.65, 0.045),
        (1, 0.004),
        (0.65, -0.025),
        (0.3, -0.04),
        (0.06, -0.03),
    ]

    def surface(sections, mat, side):
        """``sections``: (x mép trước, y, z, dây cung, độ dày tương đối)."""
        b.loft(
            [
                [(x - c * chord, side * y, z + t * chord * thick) for c, t in foil]
                for x, y, z, chord, thick in sections
            ],
            mat,
        )

    half = span / 2
    for side in (1, -1):
        z = zc - 0.95 * k
        # cánh gấp khúc ở động cơ, mút cánh cong lên
        surface(
            [
                (6.2 * k, 0.8 * k, z, 8.4 * k, 1.5),
                (2.6 * k, 6.2 * k, z + 0.5 * k, 4.9 * k, 1.3),
                (6.2 * k - 0.52 * (half - 1), half - 1.0, z + 0.085 * half, 1.9 * k, 1.1),
                (6.2 * k - 0.55 * half, half - 0.2, z + 0.085 * half + 0.5 * k, 1.45 * k, 1.0),
                (6.2 * k - 0.6 * half, half + 0.25, z + 0.085 * half + 2.3 * k, 0.7 * k, 1.0),
            ],
            "wing",
            side,
        )
        surface(
            [
                (-nose + 6.4 * k, 0.5 * k, zc + 1.0 * k, 3.9 * k, 1.3),
                (-nose + 2.6 * k, 6.3 * k, zc + 1.5 * k, 1.5 * k, 1.1),
            ],
            "wing",
            side,
        )
        ey, ez = side * 5.75 * k, zc - 1.95 * k
        b.lathe_x(
            [
                (0.98 * k, 5.9 * k),
                (1.16 * k, 5.6 * k),
                (1.24 * k, 4.6 * k),
                (1.12 * k, 2.8 * k),
                (0.8 * k, 1.5 * k),
            ],
            lambda i, _: "tail" if i == 1 else "body",
            at=(0, ey, ez),
        )
        b.lathe_x([(0.94 * k, 5.93 * k), (0.94 * k, 5.95 * k)], "dark", at=(0, ey, ez))
        b.lathe_x([(0.03 * k, 6.25 * k), (0.28 * k, 5.95 * k)], "wing", segments=8, at=(0, ey, ez))
        b.lathe_x([(0.55 * k, 1.6 * k), (0.12 * k, 0.6 * k)], "dark", segments=10, at=(0, ey, ez))
        b.loft(
            [
                [
                    (x + dx, ey + dy, h)
                    for dx, dy in ((-w, -0.14), (w, -0.14), (w, 0.14), (-w, 0.14))
                ]
                for x, w, h in ((3.6 * k, 1.3 * k, ez + 1.05 * k), (2.2 * k, 1.9 * k, z + 0.5 * k))
            ],
            "belly",
        )
        for y in (3.3 * k, 4.0 * k):
            for wx in (-0.95 * k, 0.15 * k):
                wheel(b, "dark", wx - 0.9 * k, side * y, 0.52 * k, 0.3 * k)
        b.bar(
            (-1.3 * k, side * 3.65 * k, 0.5 * k),
            (-1.0 * k, side * 3.4 * k, z),
            0.32 * k,
            "belly",
        )
        b.blob(
            (6.0 * k - 0.55 * half, side * half, z + 0.085 * half + 0.6 * k),
            0.24,
            "red" if side > 0 else "green",
        )
    for y in (0.28 * k, -0.28 * k):
        wheel(b, "dark", nose - 5.4 * k, y, 0.4 * k, 0.22 * k)
    b.bar((nose - 5.4 * k, 0, 0.4 * k), (nose - 5.4 * k, 0, zc - 1.7 * k), 0.24 * k, "belly")

    # cánh đuôi đứng
    b.loft(
        [
            [
                (x - c * chord, t * chord * 1.1 * s, z)
                for c, t, s in (
                    (0, 0, 1),
                    (0.1, 0.045, 1),
                    (0.4, 0.06, 1),
                    (1, 0.004, 1),
                    (1, 0.004, -1),
                    (0.4, 0.06, -1),
                    (0.1, 0.045, -1),
                )
            ]
            for x, z, chord in (
                (-nose + 10.2 * k, zc + 1.45 * k, 8.2 * k),
                (-nose + 7.4 * k, zc + 2.5 * k, 5.6 * k),
                (-nose + 2.9 * k, zc + 7.9 * k, 2.4 * k),
            )
        ],
        "tail",
    )
    b.blob((-nose - 0.1, 0, zc + 1.42 * k), 0.2, "white_light")
    b.blob((0, 0, zc + radius + 0.12), 0.22, "red")


def wheel(b, mat, x, y, radius, width):
    ring = circle(6, radius)
    b.loft(
        [[(x + u, yy, radius + v) for u, v in ring] for yy in (y - width / 2, y + width / 2)], mat
    )


# ------------------------------------------------------- xe phục vụ một ô đỗ ----
def truck(b, x, y, angle, length, body, height, cab="wing"):
    c, s = math.cos(angle), math.sin(angle)

    def at(u, v):
        return x + u * c - v * s, y + u * s + v * c

    b.box((*at(-0.9, 0), 0.7 + height / 2), (length - 2.0, 2.3, height), body, angle)
    b.box((*at(length / 2 - 0.9, 0), 1.35), (1.7, 2.2, 1.7), cab, angle)
    b.box((*at(length / 2 - 0.5, 0), 1.75), (1.0, 2.24, 0.6), "dark", angle)
    b.box((*at(0, 0), 0.45), (length, 2.0, 0.5), "dark", angle)


def ground_crew(b, k=1.0):
    """Xe quanh một máy bay đang đỗ: bên phải (y âm) vì ống lồng ở bên trái."""
    nose = 20 * k
    b.box((nose + 4.5, 0, 0.9), (5.0, 2.6, 1.1), "amber")  # xe kéo đẩy
    b.box((nose + 5.6, 0, 1.8), (1.6, 2.0, 0.8), "dark")
    b.box((nose + 0.6, 0, 0.5), (4.0, 0.25, 0.25), "wing")
    truck(b, 3 * k, -12.5 * k, 0.15, 10.5, "body", 2.2)  # xe tra nạp
    truck(b, -11.5 * k, -5.2 * k, math.pi / 2, 7.5, "body", 3.4 * k)  # xe suất ăn
    # băng chuyền hành lý ở cửa khoang trước
    b.bar((9.5 * k, -7.2, 1.0), (9.5 * k, -2.0 * k, 2.6 * k), 0.9, "wing")
    b.box((9.5 * k, -6.4, 0.6), (1.8, 4.0, 0.7), "amber")
    for i in range(4):  # đoàn xe thùng hành lý
        b.box(
            (13.5 * k + i * 0.4, -9.5 - i * 3.4, 1.05),
            (1.7, 2.6, 1.4),
            "belly" if i % 2 else "wing",
            0.12,
        )
    b.box((13.0 * k, -5.6, 0.9), (1.7, 2.8, 1.1), "amber", 0.12)
    # cột đèn sân đỗ
    lx, ly = nose + 7, -span_half(k) - 3.5
    b.lathe([(0.32, 0), (0.18, 22)], "wing", segments=6, at=(lx, ly, 0))
    b.box((lx - 0.3, ly, 22.3), (0.7, 5.0, 0.5), "wing")
    for dy in (-1.8, -0.6, 0.6, 1.8):
        b.box((lx - 0.8, ly + dy, 22.1), (0.5, 0.9, 0.8), "lamp")


def span_half(k):
    return 17.5 * k


# ---------------------------------------------------------------- trạm 5G ----
def lattice_tower(b, antenna_z=25.0):
    """Tháp ăng-ten lưới thép bốn chân; tâm các tấm ăng-ten nằm đúng ở ``antenna_z``.

    Thanh thép dày hơn thật để còn thấy được khi tháp chỉ cao vài chục điểm ảnh.
    """
    top = antenna_z - 1.9
    levels = [0.5, 4.6, 8.4, 11.9, 15.1, 18.0, 20.7, top]

    def half(z):
        return 2.9 + (0.85 - 2.9) * (z / top) ** 0.8

    corners = ((1, 1), (-1, 1), (-1, -1), (1, -1))

    def leg(i, z):
        return corners[i % 4][0] * half(z), corners[i % 4][1] * half(z), z

    for level, (z0, z1) in enumerate(itertools.pairwise(levels)):
        steel = "steel" if level % 2 else "band"  # sơn xen kẽ như cột thật
        for i in range(4):
            b.bar(leg(i, z0), leg(i, z1), 0.42, steel)
            b.bar(leg(i, z0), leg(i + 1, z1), 0.17, steel)
            b.bar(leg(i + 1, z0), leg(i, z1), 0.17, steel)
            b.bar(leg(i, z1), leg(i + 1, z1), 0.2, steel)
    for x, y in corners:  # móng
        b.box((x * half(0.5), y * half(0.5), 0.3), (1.4, 1.4, 0.6), "concrete")
    # thang cáp chạy giữa tháp
    for y in (-0.28, 0.28):
        b.bar((0, y, 0.5), (0, y, top), 0.09, "dark")
    b.box((0.22, 0, top / 2), (0.1, 0.42, top - 1), "dark")

    # hai sàn công tác có lan can
    for z, r in ((top, 2.5), (17.9, 2.1)):
        b.lathe([(r, z), (r, z + 0.16)], "concrete", segments=12)
        rail = [(x, y, z + 1.0) for x, y in circle(12, r)]
        for p, q in zip(rail, rail[1:] + rail[:1], strict=True):
            b.bar(p, q, 0.08, "steel")
            b.bar((p[0], p[1], z), p, 0.07, "steel")

    # ba sector, mỗi sector ba tấm ăng-ten và khối vô tuyến phía sau
    b.lathe([(0.34, top), (0.3, antenna_z + 2.4), (0.1, antenna_z + 4.6)], "steel", segments=8)
    for sector in range(3):
        a = math.radians(90 + 120 * sector)
        c, s = math.cos(a), math.sin(a)

        def at(u, v, c=c, s=s):
            return u * c - v * s, u * s + v * c

        for dz in (-0.95, 0.95):
            z = antenna_z + dz
            b.bar((*at(0.2, 0), z), (*at(2.35, 0), z), 0.16, "steel")
            b.bar((*at(2.35, -2.0), z), (*at(2.35, 2.0), z), 0.16, "steel")
        for v in (-1.55, 0, 1.55):
            b.box((*at(2.75, v), antenna_z), (0.34, 0.95, 3.0), "panel", a)
            b.box((*at(2.95, v), antenna_z), (0.06, 0.6, 2.6), "signal", a)
            b.box((*at(2.1, v), antenna_z - 0.1), (0.4, 0.62, 1.1), "belly", a)
    b.lathe(
        [(0.2, antenna_z + 2.5), (0.42, antenna_z + 2.7), (0.2, antenna_z + 3.1)],
        "signal",
        segments=8,
    )

    # đĩa vi ba hướng ngang
    for angle_deg, z, r in ((20, 16.4, 1.05), (200, 14.2, 0.85), (110, 19.4, 0.7)):
        a = math.radians(angle_deg)
        d = (math.cos(a), math.sin(a), 0)
        side = (-d[1], d[0], 0)
        start = half(z) + 0.35
        rings = []
        for radius, depth in (
            (0.25 * r, 0),
            (0.8 * r, 0.28 * r),
            (r, 0.6 * r),
            (r, 0.95 * r),
            (0.3 * r, 1.12 * r),
        ):
            rings.append(
                [
                    (
                        d[0] * (start + depth) + side[0] * u,
                        d[1] * (start + depth) + side[1] * u,
                        z + v,
                    )
                    for u, v in circle(16, radius)
                ]
            )
        b.loft(rings, lambda i, _: "panel" if i >= 2 else "belly")
        b.bar((0, 0, z), (d[0] * start, d[1] * start, z), 0.22, "steel")

    # nền, tủ thiết bị, hàng rào
    b.box((0, 0, 0.08), (13, 11, 0.16), "pad")
    for x, y, lx, ly, h in (
        (-4.6, 2.6, 2.0, 3.4, 2.6),
        (-4.7, -1.2, 1.5, 1.4, 2.0),
        (-4.7, -3.2, 1.5, 1.4, 2.0),
    ):
        b.box((x, y, 0.16 + h / 2), (lx, ly, h), "panel")
        b.box((x + lx / 2 + 0.03, y, 0.5 + h / 2), (0.05, ly * 0.6, 0.16), "signal")
        b.box((x, y, 0.2 + h), (lx + 0.3, ly + 0.3, 0.14), "belly")
    posts = [(x, y) for x in (-6.5, -3.25, 0, 3.25, 6.5) for y in (-5.5, 5.5)]
    posts += [(x, y) for x in (-6.5, 6.5) for y in (-1.8, 1.8)]
    for x, y in posts:
        b.box((x, y, 1.1), (0.12, 0.12, 2.0), "steel")
    for z in (1.1, 2.05):
        for y in (-5.5, 5.5):
            b.bar((-6.5, y, z), (6.5, y, z), 0.07, "steel")
        for x in (-6.5, 6.5):
            b.bar((x, -5.5, z), (x, 5.5, z), 0.07, "steel")


def tree(b):
    b.lathe([(0.3, 0), (0.18, 2.6)], "trunk", segments=3)
    for x, y, z, r in ((0, 0, 4.6, 2.6), (1.2, 0.7, 3.6, 1.8)):
        b.lathe([(0.45 * r, z - 0.8 * r), (r, z), (0.3 * r, z + 0.8 * r)], "leaf", 5, (x, y, 0))
