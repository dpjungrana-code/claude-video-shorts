"""Sets and props, built from code (closed solids, CLEAR gaps between touching parts: nothing coplanar, so no
z-fighting).  If a CC0 .glb of the same role is cached in MyDrive/claude_video_shorts_media/_shared_assets/glb/ it
replaces the procedural piece (auto toon-shaded by lookdev_bpy.import_glb).

Multi-location 3D world for `fukuoka_room` (5 rich 3D locations + Hero ECU bays):
  1. Set 1  (Night Street, y in [-14, -2]): 14+ lit buildings, コンビニ/ラーメン/止まれ, crosswalk, flashing パトカー
     Set 1B (Daytime Street, x=130): sunlit Japanese street, shops, vending machines, crosswalk, street trees
  2. Set 2  (Japanese 1K Apartment, x in [-2.5, 2.5], y in [-1.8, 2.6]): CC0 .glb furniture, kitchen counter, clock
  3. Set 3  (Spotlight Stage, x=-30): spinning 在留カード / VISA + wooden gavel + crimson "भिसा खतरामा!" stamp
     Set 3B (Detention Cell, x=30): moody concrete cell + blue slit light + jail bars with 48 cm center opening
  4. Set 4  (Prosecutors Office 福岡地方検察庁, x=60): stone exterior facade + executive office & desk
  5. Set 5  (Police Interrogation Room 警察署, x=90): hanging cone lamp + wooden table + notebook & pen
  6. Hero ECU Bays (x=-40, -50, -60, -70): 5-finger hand gripping knife, 不起訴 stamp slam, magnifier, jacket grab
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

import lookdev_bpy as LD
import textures_bpy as TX
from camera_director_bpy import WALL_CLEAR, Room
from stickrig_bpy import CLEAR, MeshBuilder

GLB_DEFAULTS = {          # role -> Poly Haven CC0 asset id (tools/fetch_cc0_glb.py caches these)
    "desk": "metal_office_desk", "chair": "WoodenChair_01", "shelf": "wooden_bookshelf_worn",
    "plant": "potted_plant_01", "lamp": "desk_lamp_arm_01", "cabinet": "drawer_cabinet",
}


class SetInfo:
    def __init__(self):
        self.room, self.props, self.anchors, self.objects = None, {}, {}, []
        self.rooms = {}             # loc -> Room
        self.occluders = {}         # group -> [objects]
        self.animated = {}          # animated props/lights/cards keyed by render_project.py


def _coll(scene, name):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in scene.collection.children:
        scene.collection.children.link(c)
    return c


def _obj(mb, name, coll):
    o = mb.build(name, coll)
    for vg in list(o.vertex_groups):
        o.vertex_groups.remove(vg)
    return o


def _emissive_card(name, w, h, img, strength, coll, loc=(0, 0, 0), rot_euler=(0, 0, 0), parent=None,
                   exclude_lineart=True):
    """Single-quad UV-mapped emissive card facing -Y in local space (width along X, height along Z)."""
    hx, hz = w * 0.5, h * 0.5
    verts = [(-hx, 0.0, -hz), (hx, 0.0, -hz), (hx, 0.0, hz), (-hx, 0.0, hz)]
    faces = [(0, 1, 2, 3)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    uv_layer = me.uv_layers.new(name="UVMap")
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for li, uv in enumerate(uvs):
        uv_layer.data[li].uv = uv
    me.materials.append(LD.image_emission_material("mat_" + name, img, strength=strength))
    me.update()
    o = bpy.data.objects.new(name, me)
    coll.objects.link(o)
    o.location = loc
    o.rotation_euler = rot_euler
    if parent is not None:
        o.parent = parent
    if exclude_lineart and hasattr(o, "lineart"):
        o.lineart.usage = "EXCLUDE"
    return o


def _local_light(scene, name, kind, energy, hex_color, loc, rot_deg=(0, 0, 0), size=0.3, shadow=False,
                 spot_deg=70.0):
    data = bpy.data.lights.get(name) or bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = LD.lin(hex_color)
    LD._set(data, "use_shadow", shadow)
    if kind != "SUN":
        data.shadow_soft_size = size
    if kind == "SPOT":
        LD._set(data, "spot_size", math.radians(spot_deg))
        LD._set(data, "spot_blend", 0.6)
    o = bpy.data.objects.get(name) or bpy.data.objects.new(name, data)
    if o.name not in scene.collection.objects:
        scene.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    if LD.CYCLES["on"]:
        LD._set(o, "visible_diffuse", False)
    return o


def wall_x(mb, mat, y0, y1, x0, x1, z0, z1, holes=()):
    holes = sorted(holes)
    xs = x0
    for xc, w, hz0, hz1 in holes:
        a, b = xc - w / 2, xc + w / 2
        if a > xs:
            mb.box(((xs + a) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (a - xs, y1 - y0, z1 - z0), mat, "set")
        if hz0 > z0:
            mb.box((xc, (y0 + y1) / 2, (z0 + hz0) / 2), (w, y1 - y0, hz0 - z0), mat, "set")
        if hz1 < z1:
            mb.box((xc, (y0 + y1) / 2, (hz1 + z1) / 2), (w, y1 - y0, z1 - hz1), mat, "set")
        xs = b
    if x1 > xs:
        mb.box(((xs + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (x1 - xs, y1 - y0, z1 - z0), mat, "set")


def wall_y(mb, mat, x0, x1, y0, y1, z0, z1, holes=()):
    tmp = MeshBuilder()
    wall_x(tmp, mat, x0, x1, y0, y1, z0, z1, holes)
    R = Matrix(((0, 1, 0), (1, 0, 0), (0, 0, 1)))
    verts = [tuple(R @ Vector(v)) for v in tmp.V]
    faces = [tuple(reversed(f)) for f in tmp.F]
    base = len(mb.V)
    mb.V += verts
    mb.VG += ["set"] * len(verts)
    mi = mb.mat(mat)
    for f in faces:
        mb.F.append(tuple(base + i for i in f))
        mb.FM.append(mi)
        mb.SM.append(False)


def window_panes(c, w, z0, z1, bar=0.05):
    g = CLEAR
    zh = (z0 + z1) / 2 + 0.05
    us = ((c - w / 2 + bar + g + c - 0.015) / 2, (c + 0.015 + c + w / 2 - bar - g) / 2)
    zs = ((zh + 0.015 + z1 - bar - g) / 2, (z0 + bar + g + zh - 0.015) / 2)
    return [(u, z) for z in zs for u in us]


def window_frame(mb, mat, plane, axis, c, w, z0, z1, depth, bar=0.05):
    g = CLEAR
    pieces = [
        (c, z0 + bar / 2 + g, w - 2 * g, bar), (c, z1 - bar / 2 - g, w - 2 * g, bar),
        (c - w / 2 + bar / 2 + g, (z0 + z1) / 2, bar, z1 - z0 - 2 * g - 2 * bar - 2 * g),
        (c + w / 2 - bar / 2 - g, (z0 + z1) / 2, bar, z1 - z0 - 2 * g - 2 * bar - 2 * g),
        (c, (z0 + z1) / 2, 0.03, z1 - z0 - 2 * bar - 4 * g),
        (c, (z0 + z1) / 2 + 0.05, w - 2 * bar - 4 * g, 0.03),
    ]
    for u, z, su, sz in pieces:
        if axis == "x":
            mb.box((u, plane, z), (su, depth, sz), mat, "set")
        else:
            mb.box((plane, u, z), (depth, su, sz), mat, "set")


# ====================================================================== furniture (procedural fallbacks)
def desk(coll, at, yaw=0.0, w=1.3, d=0.65, h=0.75, name="desk"):
    mb = MeshBuilder()
    top, leg = LD.toon("#7C5A43"), LD.toon("#3A3845")
    mb.box((0, 0, h - 0.02), (w, d, 0.04), top, "set")
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * (w / 2 - 0.06), sy * (d / 2 - 0.06), (h - 0.04 - CLEAR) / 2), (0.05, 0.05, h - 0.04 - CLEAR),
                   leg, "set")
    mb.box((w / 2 - 0.25, 0, h - 0.04 - CLEAR - 0.09), (0.42, d - 0.16, 0.16), top, "set")
    o = _obj(mb, name, coll)
    o.location, o.rotation_euler = (at[0], at[1], 0.0), (0, 0, yaw)
    return o, h


def chair(coll, at, yaw=0.0, name="chair"):
    mb = MeshBuilder()
    seat, leg = LD.toon("#8A6454"), LD.toon("#3A3845")
    mb.box((0, 0, 0.45), (0.44, 0.42, 0.05), seat, "set")
    mb.box((0, 0.19, 0.475 + CLEAR + 0.21), (0.44, 0.04, 0.42), seat, "set")
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * 0.19, sy * 0.17, (0.425 - CLEAR) / 2), (0.035, 0.035, 0.425 - CLEAR), leg, "set")
    o = _obj(mb, name, coll)
    o.location, o.rotation_euler = (at[0], at[1], 0.0), (0, 0, yaw)
    return o


def shelf(coll, at, yaw=0.0, name="shelf"):
    mb = MeshBuilder()
    wood = LD.toon("#6B4E3B")
    W, D, H = 0.9, 0.32, 1.8
    for sx in (-1, 1):
        mb.box((sx * (W / 2 - 0.015), 0, H / 2), (0.03, D, H), wood, "set")
    for k in range(5):
        mb.box((0, 0, 0.02 + k * (H - 0.04) / 4), (W - 0.06 - 2 * CLEAR, D, 0.03), wood, "set")
    rng = np.random.RandomState(3)
    pal = ["#9E5B52", "#4E7096", "#B39356", "#5E8C76", "#7D6299", "#A8745E"]
    for k in range(4):
        z0 = 0.035 + k * (H - 0.04) / 4 + CLEAR
        x = -W / 2 + 0.05
        while x < W / 2 - 0.12:
            bw, bh = rng.uniform(0.03, 0.06), rng.uniform(0.2, 0.32)
            mb.box((x + bw / 2, 0.0, z0 + bh / 2), (bw, D * 0.8, bh), LD.toon(pal[rng.randint(len(pal))]), "set")
            x += bw + CLEAR * 1.5
    o = _obj(mb, name, coll)
    o.location, o.rotation_euler = (at[0], at[1], 0.0), (0, 0, yaw)
    return o


def plant(coll, at, name="plant"):
    mb = MeshBuilder()
    mb.lathe([(0.0, 0.0), (0.13, 0.0), (0.16, 0.34), (0.15, 0.36), (0.0, 0.36)], LD.toon("#9B6B56"), "set")
    leaf = LD.toon("#4E8763")
    rng = np.random.RandomState(5)
    for k in range(6):
        a = k / 6 * 2 * math.pi
        mb.sphere((0.1 * math.cos(a), 0.1 * math.sin(a), 0.62 + rng.uniform(-0.06, 0.1)), 0.17, leaf, "set", seg=24)
    mb.sphere((0, 0, 0.82), 0.2, leaf, "set", seg=24)
    o = _obj(mb, name, coll)
    o.location = (at[0], at[1], 0.0)
    return o


def desk_lamp(coll, at, z, name="desk_lamp"):
    mb = MeshBuilder()
    metal = LD.toon("#B89068")
    mb.lathe([(0.0, 0.0), (0.08, 0.0), (0.08, 0.02), (0.0, 0.02)], metal, "set")
    mb.tube([(0, 0, 0.015), (0.03, 0.05, 0.3), (0.1, 0.1, 0.42)], 0.012, metal, "set", sides=12)
    mb.lathe([(0.0, 0.0), (0.11, 0.0), (0.05, 0.12), (0.0, 0.12)], metal, "set", centre=(0.12, 0.12, 0.32))
    mb.sphere((0.12, 0.12, 0.34), 0.03, LD.emission_material("lamp_bulb", "#FFD58A", 4.5), "set", seg=16)
    o = _obj(mb, name, coll)
    o.location = (at[0], at[1], z + CLEAR)
    return o


def wall_clock(coll, at, y_wall, z=2.0):
    mb = MeshBuilder()
    R = Matrix.Rotation(-math.pi / 2, 3, "X")
    face, ink = LD.toon("#EFE6D6"), LD.toon("#201E26")
    y = y_wall - CLEAR - 0.02
    mb.lathe([(0.0, -0.02), (0.2, -0.02), (0.22, 0.0), (0.2, 0.02), (0.0, 0.02)], LD.toon("#9E5B52"), "set",
             centre=(0, y, 0), rot=R)
    mb.lathe([(0.0, -0.002), (0.17, -0.002), (0.17, 0.002), (0.0, 0.002)], face, "set",
             centre=(0, y - 0.02 - CLEAR - 0.002, 0), rot=R)
    yh = y - 0.02 - 2 * CLEAR - 0.008
    for ang, L, w in ((math.radians(90 + 30), 0.09, 0.012), (math.radians(90), 0.13, 0.008)):
        c = Vector((math.cos(ang) * L / 2, yh, math.sin(ang) * L / 2))
        mb.box(c, (L, 0.006, w), ink, "set", rot=Matrix.Rotation(ang, 3, "Y").transposed())
    o = _obj(mb, "wall_clock", coll)
    o.location = (at, 0.0, z)
    return o


# ====================================================================== props (origin = grip point)
def prop_kitchen_knife(coll, name="kitchen_knife", tex_dir=None):
    """Kitchen knife: dark riveted handle centered at origin, steel blade extending along +Y."""
    mb = MeshBuilder()
    handle = LD.toon("#221E20")
    rivet = LD.toon("#B8BDC8")
    blade = LD.toon("#D6DCE6")
    edge = LD.toon("#F2F5FA")
    mb.box((0.0, -0.04, 0.0), (0.020, 0.125, 0.028), handle, "set")
    for ry in (-0.075, -0.040, -0.005):
        mb.box((0.0, ry, 0.0), (0.024, 0.007, 0.007), rivet, "set")
    mb.box((0.0, 0.026, 0.0), (0.018, 0.012, 0.032), rivet, "set")
    mb.box((0.0, 0.125, 0.002), (0.005, 0.185, 0.036), blade, "set")
    mb.box((0.0, 0.228, 0.008), (0.004, 0.045, 0.022), edge, "set")
    return _obj(mb, name, coll)


def prop_briefcase(coll, name="briefcase", tex_dir=None):
    mb = MeshBuilder()
    leather = LD.toon("#332924")
    clasp = LD.toon("#D8B85C")
    mb.box((0.0, 0.0, -0.155), (0.09, 0.36, 0.26), leather, "set")
    mb.box((0.0, 0.0, -0.018), (0.03, 0.11, 0.026), leather, "set")
    for sy in (-0.09, 0.09):
        mb.box((0.048, sy, -0.08), (0.008, 0.03, 0.032), clasp, "set")
    return _obj(mb, name, coll)


def prop_handcuffs(coll, name="handcuffs", tex_dir=None):
    mb = MeshBuilder()
    steel = LD.toon("#9BA3B4")
    for sx in (-0.045, 0.045):
        pts = [(sx + 0.030 * math.cos(a), 0.030 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 18, endpoint=False)]
        mb.tube(pts, 0.007, steel, "set", sides=8, closed=True)
    mb.tube([(-0.015, 0.0, 0.0), (0.015, 0.0, 0.0)], 0.006, steel, "set", sides=8)
    return _obj(mb, name, coll)


def prop_notebook(coll, name="notebook", tex_dir=None):
    mb = MeshBuilder()
    mb.box((0.0, 0.0, 0.0), (0.16, 0.22, 0.016), LD.toon("#243048"), "set")
    mb.box((0.0, 0.0, 0.010), (0.148, 0.205, 0.006), LD.toon("#F2ECE0"), "set")
    return _obj(mb, name, coll)


def prop_pen(coll, name="pen", tex_dir=None):
    mb = MeshBuilder()
    mb.tube([(0.0, -0.06, 0.0), (0.0, 0.07, 0.0)], 0.006, LD.toon("#1D2230"), "set", sides=10)
    mb.tube([(0.0, 0.07, 0.0), (0.0, 0.09, 0.0)], [0.006, 0.0015], LD.toon("#D8B85C"), "set", sides=10)
    return _obj(mb, name, coll)


def prop_magnifying_glass(coll, name="magnifying_glass", tex_dir=None):
    mb = MeshBuilder()
    handle = LD.toon("#4A3222")
    brass = LD.toon("#D6B254")
    glass = LD.toon("#BCE8FF")
    mb.tube([(0.0, -0.08, 0.0), (0.0, 0.04, 0.0)], 0.012, handle, "set", sides=12)
    pts = [(0.075 * math.cos(a), 0.125 + 0.075 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 28, endpoint=False)]
    mb.tube(pts, 0.009, brass, "set", sides=10, closed=True)
    mb.lathe([(0.0, -0.003), (0.066, -0.003), (0.066, 0.003), (0.0, 0.003)], glass, "set", centre=(0.0, 0.125, 0.0))
    return _obj(mb, name, coll)


def prop_file(coll, name="case_file", tex_dir=None):
    mb = MeshBuilder()
    mb.box((0, 0, 0), (0.24, 0.32, 0.014), LD.toon("#D6C6A4"), "set")
    mb.box((0.0, 0.0, 0.008 + CLEAR * 0.4), (0.18, 0.06, 0.002), LD.toon("#B8242C"), "set")
    return _obj(mb, name, coll)


def prop_cup(coll, name="coffee_cup", tex_dir=None):
    mb = MeshBuilder()
    mug = LD.toon("#B87A68")
    mb.lathe([(0.0, 0.0), (0.035, 0.0), (0.04, 0.095), (0.034, 0.095), (0.03, 0.012), (0.0, 0.012)], mug, "set")
    mb.tube([(0.035, 0, 0.075), (0.062, 0, 0.07), (0.064, 0, 0.035), (0.038, 0, 0.025)], 0.008, mug, "set", sides=10)
    return _obj(mb, name, coll)


PROP_MAKERS = {
    "kitchen_knife": prop_kitchen_knife,
    "briefcase": prop_briefcase,
    "handcuffs": prop_handcuffs,
    "notebook": prop_notebook,
    "pen": prop_pen,
    "magnifying_glass": prop_magnifying_glass,
    "case_file": prop_file,
    "coffee_cup": prop_cup,
}
GRIP_OFFSET = {
    "kitchen_knife": Matrix.Translation((0.0, 0.02, 0.012)) @ Matrix.Rotation(math.radians(-65), 4, "X"),
    "briefcase": Matrix.Translation((0.0, 0.01, -0.015)),
    "handcuffs": Matrix.Translation((0.035, 0.01, 0.0)),
    "pen": Matrix.Translation((0.0, 0.01, 0.0)) @ Matrix.Rotation(math.radians(-45), 4, "X"),
    "magnifying_glass": Matrix.Translation((0.0, 0.02, 0.01)) @ Matrix.Rotation(math.radians(-50), 4, "X"),
    "case_file": Matrix.Translation((0.0, 0.10, -0.026)) @ Matrix.Rotation(math.pi / 2, 4, "Y"),
}


# ====================================================================== Set 1 (Night) & Set 1B (Day) Street
def _build_patrol_car(coll, loc=(2.4, -5.6, 0.0), yaw_deg=14.0):
    """Japanese black-and-white patrol car (パトカー) with alternating red/blue lightbar."""
    mb = MeshBuilder()
    black = LD.toon("#171922")
    white = LD.toon("#E4E7F0")
    glass = LD.toon("#131D30")
    tire = LD.toon("#121216")
    rim = LD.toon("#8D95A8")
    gold = LD.emission_material("patrol_badge", "#F5C84B", 1.2)
    head = LD.emission_material("patrol_headlight", "#FFF3D6", 4.0)
    tail = LD.emission_material("patrol_taillight", "#FF2430", 3.0)

    mb.box((0, 0, 0.44), (1.76, 4.30, 0.50), black, "set")
    mb.box((0, -0.05, 0.72), (1.78, 2.20, 0.12), white, "set")
    mb.box((0, -0.15, 1.05), (1.52, 2.10, 0.56), white, "set")
    mb.box((0, -0.15, 1.345), (1.46, 1.98, 0.04), white, "set")
    mb.box((0, -0.15, 1.08), (1.54, 1.60, 0.42), glass, "set")
    mb.box((0, -1.21, 1.06), (1.40, 0.04, 0.42), glass, "set")
    mb.box((0, 0.91, 1.06), (1.40, 0.04, 0.42), glass, "set")
    mb.box((0, -2.17, 0.34), (1.78, 0.08, 0.22), black, "set")
    mb.box((0, 2.17, 0.34), (1.78, 0.08, 0.22), black, "set")
    mb.box((0, -2.16, 0.58), (0.14, 0.03, 0.14), gold, "set")
    for sx in (-0.64, 0.64):
        mb.box((sx, -2.16, 0.55), (0.30, 0.04, 0.14), head, "set")
        mb.box((sx, 2.16, 0.55), (0.30, 0.04, 0.14), tail, "set")
    Rw = Matrix.Rotation(math.pi / 2, 3, "Y")
    for sx in (-0.82, 0.82):
        for sy in (-1.32, 1.32):
            mb.lathe([(0, -0.11), (0.31, -0.11), (0.31, 0.11), (0, 0.11)], tire, "set",
                     centre=(sx, sy, 0.31), rot=Rw, seg=24)
            mb.lathe([(0, -0.12), (0.17, -0.12), (0.17, 0.12), (0, 0.12)], rim, "set",
                     centre=(sx, sy, 0.31), rot=Rw, seg=18)
    mb.box((0, -0.15, 1.40), (1.12, 0.24, 0.07), black, "set")
    car = _obj(mb, "patrol_car", coll)
    car.location = loc
    car.rotation_euler = (0, 0, math.radians(yaw_deg))

    lamps = []
    for side, sx, col_hex, init_s in (("L", -0.34, "#FF1828", 11.0), ("R", 0.34, "#2476FF", 0.8)):
        mb_l = MeshBuilder()
        mat = LD.emission_material("patrol_beacon_" + side, col_hex, init_s)
        mb_l.box((0, 0, 0), (0.38, 0.22, 0.14), mat, "set")
        lo = _obj(mb_l, "patrol_light_" + side, coll)
        lo.parent = car
        lo.location = (sx, -0.15, 1.50)
        lo.rotation_euler = (0, 0, math.radians(12 if side == "L" else -12))
        lamps.append((lo, mat))
    return car, lamps


def _build_fukuoka_street(scene, coll, tex_dir, X0, X1, Y0, Y1, H):
    """Set 1: Full 3D Fukuoka Night Street (14+ lit buildings, コンビニ/ラーメン/止まれ, crosswalk, パトカー)."""
    ext = MeshBuilder()
    sidewalk = LD.toon("#2C303F")
    curb = LD.toon("#464B5E")
    asphalt = LD.toon("#1A1D28")
    stripe = LD.toon("#D9DCE6")
    yellow_line = LD.toon("#D69E2E")
    pole_mat = LD.toon("#2B2D3A")
    wire_mat = LD.toon("#14151D")
    lit_warm = LD.emission_material("city_win_warm", "#FFD184", 1.8)
    lit_cool = LD.emission_material("city_win_cool", "#9AD4FF", 1.5)
    lit_lamp = LD.emission_material("street_lamp_bulb", "#FFE8B8", 3.2)

    ext.box((0, -6.5, -0.045), (140, 140, 0.08), sidewalk, "set")
    ext.box((0, -6.5, -0.004), (120, 6.2, 0.008), asphalt, "set")
    ext.box((0, -3.38, 0.03), (120, 0.18, 0.07), curb, "set")
    ext.box((0, -9.62, 0.03), (120, 0.18, 0.07), curb, "set")
    for k in range(7):
        ext.box((-1.3, -9.0 + k * 0.83, 0.004), (2.4, 0.42, 0.006), stripe, "set")
    ext.box((0.55, -7.9, 0.004), (0.34, 2.8, 0.006), stripe, "set")
    for kx in range(-32, 34, 4):
        if abs(kx + 1.0) > 2.2:
            ext.box((kx, -6.5, 0.004), (1.8, 0.12, 0.006), yellow_line, "set")

    # 4-story apartment exterior wrapping the 1K room without blocking front window
    apt_wall = LD.toon("#53586E")
    apt_trim = LD.toon("#70768E")
    balc_rail = LD.toon("#242836")
    ext.box((0.0, 1.65, 7.12), (10.8, 6.9, 8.56), apt_wall, "set")
    ext.box((-4.15, 1.65, 1.42), (2.50, 6.9, 2.84), apt_wall, "set")
    ext.box((4.15, 1.65, 1.42), (2.50, 6.9, 2.84), apt_wall, "set")
    for fz in (2.82, 5.65, 8.48):
        ext.box((0.0, -2.18, fz), (10.8, 0.85, 0.14), apt_trim, "set")
        ext.box((0.0, -2.56, fz + 0.46), (10.7, 0.06, 0.82), balc_rail, "set")
    for fz in (4.1, 6.9, 9.7):
        for wx in (-3.8, -1.2, 1.4, 3.8):
            ext.box((wx, -1.82, fz), (1.1, 0.06, 1.15), lit_warm if (int(wx + fz) % 2 == 0) else lit_cool, "set")
    ext.box((-4.1, -1.82, 1.5), (1.0, 0.06, 1.0), lit_cool, "set")
    ext.box((4.1, -1.82, 1.5), (1.0, 0.06, 1.0), lit_warm, "set")
    ext.box((0.0, 1.65, 11.65), (11.0, 7.1, 0.5), apt_trim, "set")
    ext.box((-2.5, 0.5, 12.6), (1.5, 1.5, 1.6), apt_trim, "set")

    # 14+ multi-story Fukuoka night city buildings
    rng = np.random.RandomState(23)
    b_pal = ["#2A314A", "#343B56", "#252B42", "#3D4058", "#2B384F", "#38324E"]
    blocks = [
        (-10.5, 2.2, 6.6, 7.2, 12.0), (-18.0, 2.5, 7.4, 7.6, 16.5), (-26.5, 3.0, 8.0, 8.2, 14.0),
        (10.5, 2.2, 6.6, 7.2, 13.5), (18.2, 2.4, 7.6, 7.6, 18.0), (26.8, 3.0, 8.2, 8.2, 15.0),
        (-28.0, -15.5, 7.5, 6.8, 13.0), (-19.5, -15.2, 7.2, 6.4, 17.5), (-11.0, -15.0, 6.8, 6.2, 11.5),
        (-3.2, -15.4, 6.4, 6.6, 14.5), (4.8, -15.2, 7.0, 6.4, 19.0), (13.0, -15.0, 7.2, 6.6, 13.5),
        (21.5, -15.5, 7.6, 6.8, 16.5), (30.0, -16.0, 8.0, 7.0, 12.0),
    ]
    for idx, (bx, by, bw, bd, bh) in enumerate(blocks):
        ext.box((bx, by, bh / 2), (bw, bd, bh), LD.toon(b_pal[idx % len(b_pal)]), "set")
        face_y = (by - bd / 2 - CLEAR - 0.02) if by > -5.0 else (by + bd / 2 + CLEAR + 0.02)
        for fz in np.arange(1.4, bh - 1.0, 1.55):
            for fx in np.arange(bx - bw / 2 + 0.85, bx + bw / 2 - 0.7, 1.25):
                if rng.rand() < 0.62:
                    m_w = lit_warm if rng.rand() < 0.68 else lit_cool
                    ext.box((fx, face_y, fz), (0.58, 0.04, 0.72), m_w, "set")
    ext.box((-8.6, -1.65, 2.55), (4.6, 0.6, 0.42), LD.emission_material("konbini_fascia", "#18C4A8", 1.9), "set")
    ext.box((-8.6, -1.55, 1.2), (4.0, 0.1, 2.2), LD.emission_material("konbini_glass", "#B8F2FF", 1.4), "set")
    for tx, ty, tw, th in ((-22, 22, 8, 28), (-6, 26, 9, 34), (10, 24, 8, 30), (24, 22, 9, 26),
                           (-16, -34, 9, 26), (4, -38, 10, 32), (22, -35, 9, 24)):
        ext.box((tx, ty, th / 2), (tw, tw, th), LD.toon("#181E34"), "set")
        fy = ty - tw / 2 - 0.05 if ty > 0 else ty + tw / 2 + 0.05
        for fz in np.arange(4.0, th - 2.0, 2.6):
            for fx in np.arange(tx - tw / 2 + 1.2, tx + tw / 2 - 1.0, 1.8):
                if rng.rand() < 0.45:
                    ext.box((fx, fy, fz), (0.7, 0.06, 0.9), lit_warm if rng.rand() < 0.6 else lit_cool, "set")
    ext.box((14.0, -56.0, 38.0), (4.8, 4.8, 76.0), LD.toon("#1E2846"), "set")
    ext.box((14.0, -56.0, 79.0), (1.4, 1.4, 8.0), LD.emission_material("tower_spire", "#4FE3FF", 2.0), "set")

    for vx, vcol in ((-4.3, "#E6ECF5"), (4.5, "#C83238")):
        ext.box((vx, -2.35, 0.92), (1.05, 0.72, 1.84), LD.toon(vcol), "set")
        ext.box((vx, -2.72, 1.16), (0.86, 0.03, 0.92), lit_cool, "set")
        ext.box((vx, -2.72, 0.42), (0.72, 0.03, 0.24), LD.toon("#161922"), "set")

    poles_x = (-12.0, -5.0, 4.0, 12.0)
    for px in poles_x:
        ext.tube([(px, -3.1, 0.0), (px, -3.1, 6.2)], 0.11, pole_mat, "set", sides=10)
        ext.box((px, -3.1, 5.75), (1.15, 0.09, 0.09), pole_mat, "set")
        ext.box((px, -3.1, 5.25), (0.95, 0.08, 0.08), pole_mat, "set")
        ext.tube([(px + 0.22, -3.05, 4.25), (px + 0.22, -3.05, 4.80)], 0.16, pole_mat, "set", sides=12)
    for x0, x1 in zip(poles_x[:-1], poles_x[1:]):
        for off_y, pz in ((-0.38, 5.78), (0.38, 5.78), (0.0, 5.28)):
            pts = []
            for k in range(9):
                u = k / 8.0
                sag = -0.34 * 4.0 * u * (1.0 - u)
                pts.append((x0 + (x1 - x0) * u, -3.1 + off_y, pz + sag))
            ext.tube(pts, 0.015, wire_mat, "set", sides=6)

    for lx, sy, sdir in ((-9.0, -3.2, -1), (-1.8, -3.2, -1), (6.5, -3.2, -1),
                         (-6.0, -9.8, 1), (3.0, -9.8, 1)):
        ext.tube([(lx, sy, 0.0), (lx, sy, 4.2), (lx, sy + sdir * 0.65, 4.55)], 0.06, pole_mat, "set", sides=10)
        ext.sphere((lx, sy + sdir * 0.72, 4.48), 0.19, lit_lamp, "set", seg=16)

    ext.tube([(0.95, -3.25, 0.0), (0.95, -3.25, 2.25)], 0.04, pole_mat, "set", sides=8)
    ext_o = _obj(ext, "exterior", coll)

    _emissive_card("sign_konbini", 0.95, 2.35, TX.load_or_make("sign_konbini", tex_dir), 2.4, coll,
                   loc=(-6.15, -1.95, 3.9), rot_euler=(0, 0, math.radians(-12)))
    _emissive_card("sign_ramen", 0.90, 2.25, TX.load_or_make("sign_ramen", tex_dir), 2.4, coll,
                   loc=(6.15, -1.95, 4.0), rot_euler=(0, 0, math.radians(12)))
    _emissive_card("sign_tomare", 0.65, 0.65, TX.load_or_make("sign_tomare", tex_dir), 1.5, coll,
                   loc=(0.95, -3.32, 2.25), rot_euler=(0, 0, 0))

    car, lamps = _build_patrol_car(coll, loc=(2.4, -5.6, 0.0), yaw_deg=14.0)

    _local_light(scene, "Street_Lamp_Fill_L", "POINT", 280.0, "#FFD89E", (-1.5, -5.8, 4.0), size=0.6)
    _local_light(scene, "Street_Lamp_Fill_R", "POINT", 220.0, "#7EE8FF", (-6.2, -3.6, 3.2), size=0.5)
    _local_light(scene, "Vending_Glow", "POINT", 95.0, "#9AE0FF", (-4.3, -3.2, 1.3), size=0.4)
    pflash = _local_light(scene, "Patrol_Flash", "POINT", 260.0, "#FF1828", (2.4, -5.6, 1.95), size=0.35)

    moon = MeshBuilder()
    moon.sphere((-36.0, -135.0, 56.0), 5.8, LD.emission_material("moon", "#EEF3FF", 1.6), "set", seg=32)
    mo = _obj(moon, "moon", coll)
    if hasattr(mo, "lineart"):
        mo.lineart.usage = "EXCLUDE"
    return ext_o, mo, car, lamps, pflash


def _build_day_street(scene, coll, tex_dir):
    """Set 1B: Bright Daytime 3D Fukuoka Commercial Street centered at x = 130.0, y = -5.5 (zero patrol car)."""
    DX = 130.0
    mb = MeshBuilder()
    sidewalk = LD.toon("#C8C2B8")
    curb = LD.toon("#9E9890")
    asphalt = LD.toon("#4C505C")
    stripe = LD.toon("#F2F4F8")
    pole_mat = LD.toon("#666C7A")
    trunk = LD.toon("#6E4F3A")
    leaf = LD.toon("#4C9858")

    # Sidewalk & daytime road
    mb.box((DX, -5.5, -0.045), (54, 38, 0.08), sidewalk, "set")
    mb.box((DX, -6.5, -0.004), (54, 6.0, 0.008), asphalt, "set")
    mb.box((DX, -3.48, 0.03), (54, 0.18, 0.07), curb, "set")
    mb.box((DX, -9.52, 0.03), (54, 0.18, 0.07), curb, "set")
    for k in range(7):
        mb.box((DX - 0.5, -9.0 + k * 0.83, 0.004), (2.2, 0.42, 0.006), stripe, "set")
    for kx in range(-22, 24, 4):
        if abs(kx) > 2.2:
            mb.box((DX + kx, -6.5, 0.004), (1.8, 0.12, 0.006), stripe, "set")

    # Daytime commercial Japanese buildings along y = +1.5 (behind sidewalk) and y = -13.5 (across street)
    day_pal = ["#D9CDBF", "#C4D1DE", "#E2CFC2", "#CBD8CD", "#D6C8D9", "#DCD5C4"]
    win_day = LD.toon("#6688AA")
    awning_pal = ["#2F8E7B", "#C84E44", "#4A6E9E", "#D69238"]
    blds = [
        (DX - 11.5, 2.0, 7.2, 6.2, 11.5), (DX - 3.8, 1.8, 7.0, 5.8, 9.5),
        (DX + 3.8, 1.9, 7.2, 6.0, 13.0), (DX + 11.8, 2.1, 7.4, 6.2, 10.5),
        (DX - 9.0, -14.0, 8.0, 6.5, 12.0), (DX + 0.0, -14.2, 7.8, 6.5, 15.0),
        (DX + 9.2, -14.0, 8.0, 6.5, 11.0),
    ]
    for idx, (bx, by, bw, bd, bh) in enumerate(blds):
        mb.box((bx, by, bh / 2), (bw, bd, bh), LD.toon(day_pal[idx % len(day_pal)]), "set")
        face_y = (by - bd / 2 - CLEAR - 0.02) if by > -5.0 else (by + bd / 2 + CLEAR + 0.02)
        if by > -5.0:
            mb.box((bx, face_y - 0.35, 2.75), (bw * 0.72, 0.75, 0.22), LD.toon(awning_pal[idx % len(awning_pal)]), "set")
            mb.box((bx, face_y, 1.25), (bw * 0.60, 0.06, 1.9), win_day, "set")
        for fz in np.arange(3.8, bh - 1.0, 2.2):
            for fx in np.arange(bx - bw / 2 + 1.0, bx + bw / 2 - 0.9, 1.4):
                mb.box((fx, face_y, fz), (0.72, 0.05, 0.95), win_day, "set")

    # 2 colorful Japanese vending machines along daytime sidewalk
    for vx, vcol in ((DX - 5.2, "#E8EEF6"), (DX + 4.8, "#D43C44")):
        mb.box((vx, -1.65, 0.92), (1.05, 0.72, 1.84), LD.toon(vcol), "set")
        mb.box((vx, -2.02, 1.16), (0.86, 0.03, 0.92), LD.toon("#B6ECFF"), "set")

    # Street trees & daylight poles
    for tx in (DX - 8.2, DX - 1.6, DX + 6.8):
        mb.tube([(tx, -3.15, 0.0), (tx, -3.15, 2.1)], 0.09, trunk, "set", sides=10)
        mb.sphere((tx, -3.15, 2.55), 0.72, leaf, "set", seg=18)
    for lx in (DX - 6.0, DX + 2.5, DX + 10.0):
        mb.tube([(lx, -3.22, 0.0), (lx, -3.22, 4.3)], 0.05, pole_mat, "set", sides=8)

    day_o = _obj(mb, "day_street", coll)
    _emissive_card("day_sign_konbini", 0.85, 2.1, TX.load_or_make("sign_konbini", tex_dir), 1.4, coll,
                   loc=(DX - 7.3, -1.25, 3.6), rot_euler=(0, 0, math.radians(-10)))
    _local_light(scene, "Day_Street_Bounce", "POINT", 360.0, "#FFF6E6", (DX, -4.5, 4.5), size=1.0)
    return day_o


# ====================================================================== Set 3 (Stage) & Set 3B (Detention Cell)
def _build_stage(scene, coll, tex_dir):
    """Set 3: Dark Dramatic Spotlight Stage at x = -30.0 (spinning Residence Card + gavel + 'भिसा खतरामा!')."""
    SX = -30.0
    mb = MeshBuilder()
    dark = LD.toon("#0B0D14")
    plinth = LD.toon("#181C28")
    wood = LD.toon("#6A3E24")
    brass = LD.toon("#D6B254")
    mb.box((SX, 0.0, -0.04), (5.0, 5.0, 0.08), dark, "set")
    mb.box((SX, 0.0, 2.95), (5.0, 5.0, 0.08), dark, "set")
    wall_x(mb, dark, 2.1, 2.25, -32.4, -27.6, 0.0, 2.9)
    wall_y(mb, dark, -32.5, -32.35, -2.2, 2.2, 0.0, 2.9)
    wall_y(mb, dark, -27.65, -27.5, -2.2, 2.2, 0.0, 2.9)
    # Dark pedestal + wooden gavel sounding block
    mb.lathe([(0.0, 0.0), (0.65, 0.0), (0.62, 0.84), (0.0, 0.84)], plinth, "set", centre=(SX, 0.0, 0.0))
    mb.lathe([(0.0, 0.845), (0.18, 0.845), (0.18, 0.905), (0.0, 0.905)], wood, "set", centre=(SX, -0.18, 0.0))
    stage_o = _obj(mb, "stage_shell", coll)

    # Spinning 3D Japanese Residence Card (在留カード / VISA)
    cm = MeshBuilder()
    cm.box((0.0, 0.0, 0.0), (0.64, 0.018, 0.40), LD.toon("#DCE6F0"), "set")
    visa_card = _obj(cm, "hero_visa_card", coll)
    visa_card.location = (SX, 0.12, 1.38)
    _emissive_card("hero_visa_front", 0.62, 0.385, TX.load_or_make("zairyu_card", tex_dir), 1.6, coll,
                   loc=(0.0, -0.011, 0.0), parent=visa_card)
    _emissive_card("hero_visa_back", 0.62, 0.385, TX.load_or_make("zairyu_card", tex_dir), 1.2, coll,
                   loc=(0.0, 0.011, 0.0), rot_euler=(0, 0, math.pi), parent=visa_card)

    # Heavy 3D Wooden Gavel (pivoted from handle end at (SX + 0.36, -0.18, 0.94))
    gm = MeshBuilder()
    gm.tube([(0.0, 0.0, 0.0), (-0.36, 0.0, 0.0)], 0.020, wood, "set", sides=14)
    gm.lathe([(0.0, -0.11), (0.068, -0.11), (0.068, 0.11), (0.0, 0.11)], wood, "set",
             centre=(-0.36, 0.0, 0.0), rot=Matrix.Rotation(math.pi / 2, 3, "X"), seg=20)
    for sy in (-0.08, 0.08):
        gm.lathe([(0.0, -0.012), (0.072, -0.012), (0.072, 0.012), (0.0, 0.012)], brass, "set",
                 centre=(-0.36, sy, 0.0), rot=Matrix.Rotation(math.pi / 2, 3, "X"), seg=20)
    gavel = _obj(gm, "hero_gavel", coll)
    gavel.location = (SX + 0.36, -0.18, 0.97)

    # Crimson "भिसा खतरामा!" stamp card
    visa_danger = _emissive_card("visa_danger_card", 0.72, 0.29, TX.load_or_make("badge_visa_danger", tex_dir), 2.1, coll,
                                 loc=(SX, -0.30, 1.08))

    _local_light(scene, "Stage_Spot", "SPOT", 420.0, "#FFF2DC", (SX, -0.45, 2.72), rot_deg=(12, 0, 0),
                 size=0.25, shadow=True, spot_deg=52.0)
    _local_light(scene, "Stage_Red_Rim", "POINT", 95.0, "#FF2438", (SX + 1.1, 0.9, 1.6), size=0.3)
    return stage_o, visa_card, gavel, visa_danger


def _build_cell(scene, coll):
    """Set 3B: Moody Detention Cell at x = 30.0 (bench + high barred window + front jail bars with 48 cm center gap)."""
    CX = 30.0
    mb = MeshBuilder()
    wall = LD.toon("#464D5C")
    floor = LD.toon("#333844")
    ceil = LD.toon("#2C313C")
    bench = LD.toon("#5D626E")
    iron = LD.toon("#1C2028")

    mb.box((CX, 0.0, -0.03), (4.6, 4.2, 0.06), floor, "set")
    mb.box((CX, 0.0, 2.74), (4.6, 4.2, 0.08), ceil, "set")
    wall_x(mb, wall, -2.12, -2.0, CX - 2.2, CX + 2.2, 0.0, 2.7)
    wall_x(mb, wall, 2.0, 2.12, CX - 2.2, CX + 2.2, 0.0, 2.7)
    wall_y(mb, wall, CX - 2.32, CX - 2.2, -2.0, 2.0, 0.0, 2.7)
    wall_y(mb, wall, CX + 2.2, CX + 2.32, -2.0, 2.0, 0.0, 2.7)
    # Concrete bench where man sits at (30.0, -0.45)
    mb.box((CX, -0.48, 0.225), (1.75, 0.56, 0.45), bench, "set")
    # Horizontal top/bottom bar rails + vertical steel bars at y = 0.65 leaving a 48 cm center opening [-0.24..+0.24]
    mb.box((CX, 0.65, 0.14), (2.8, 0.04, 0.04), iron, "set")
    mb.box((CX, 0.65, 2.38), (2.8, 0.04, 0.04), iron, "set")
    for dx in (-1.20, -0.96, -0.72, -0.48, -0.24, 0.24, 0.48, 0.72, 0.96, 1.20):
        mb.tube([(CX + dx, 0.65, 0.0), (CX + dx, 0.65, 2.7)], 0.018, iron, "set", sides=10)
    cell_o = _obj(mb, "cell_shell", coll)

    _local_light(scene, "Cell_Blue_Spot", "SPOT", 220.0, "#6BA8FF", (CX - 0.6, 1.45, 2.35), rot_deg=(-52, 0, 160),
                 size=0.35, shadow=True, spot_deg=65.0)
    _local_light(scene, "Cell_Fill", "POINT", 55.0, "#8AB4EE", (CX, 1.2, 1.6), size=0.5)
    return cell_o


# ====================================================================== Set 4: Prosecutors Office (福岡地方検察庁)
def _build_prosecutor(scene, coll, tex_dir):
    """Set 4: 3D Fukuoka Prosecutors Office exterior facade + interior office at x = 60.0."""
    PX = 60.0
    mb = MeshBuilder()
    stone = LD.toon("#C8C2B4")
    stone_d = LD.toon("#928D82")
    glass = LD.toon("#203048")
    wood = LD.toon("#6B4A35")
    wall_i = LD.toon("#B5AA98")
    floor_i = LD.toon("#523C2E")

    # Exterior facade at y = -9.5 (open plaza y in [-18, -9.8] for exterior establishing shot)
    mb.box((PX, -13.5, -0.04), (16.0, 10.0, 0.08), LD.toon("#8A867C"), "set")
    for st in range(3):
        mb.box((PX, -10.4 + st * 0.35, 0.12 + st * 0.18), (6.4 - st * 0.3, 0.9, 0.24), stone_d, "set")
    mb.box((PX, -7.2, 3.6), (11.5, 4.6, 7.2), stone, "set")
    for cx in (-3.6, -1.6, 1.6, 3.6):
        mb.lathe([(0.0, 0.6), (0.30, 0.6), (0.26, 5.2), (0.32, 5.4), (0.0, 5.4)], stone_d, "set",
                 centre=(PX + cx, -9.75, 0.0), seg=18)
    mb.box((PX, -9.52, 1.75), (2.2, 0.08, 2.4), glass, "set")
    mb.box((PX, -9.65, 5.8), (12.0, 5.0, 0.6), stone_d, "set")

    # Interior office (x in [57.5, 62.5], y in [-2.2, 2.2], z in [0, 2.8])
    mb.box((PX, 0.0, -0.03), (5.2, 4.6, 0.06), floor_i, "set")
    mb.box((PX, 0.0, 2.84), (5.2, 4.6, 0.08), LD.toon("#DDD6CA"), "set")
    wall_x(mb, wall_i, -2.32, -2.2, PX - 2.5, PX + 2.5, 0.0, 2.8)
    wall_x(mb, wall_i, 2.2, 2.32, PX - 2.5, PX + 2.5, 0.0, 2.8)
    wall_y(mb, wall_i, PX - 2.62, PX - 2.5, -2.2, 2.2, 0.0, 2.8)
    wall_y(mb, wall_i, PX + 2.5, PX + 2.62, -2.2, 2.2, 0.0, 2.8)
    # Executive desk at (60.0, 0.25, h=0.75) + chair at (60.0, 0.92) + case folder + stamp block
    mb.box((PX, 0.25, 0.73), (1.75, 0.80, 0.04), wood, "set")
    mb.box((PX, 0.25, 0.36), (1.60, 0.66, 0.70), LD.toon("#4E3526"), "set")
    proc_o = _obj(mb, "prosecutor_set", coll)

    chair(coll, (PX, 0.92), yaw=math.pi, name="prosecutor_chair")
    shelf(coll, (PX - 1.55, 1.98), yaw=0.0, name="prosecutor_shelf_L")
    shelf(coll, (PX + 1.55, 1.98), yaw=0.0, name="prosecutor_shelf_R")
    desk_lamp(coll, (PX - 0.65, 0.38), 0.75, name="prosecutor_lamp")

    # Closed/open case folder on prosecutor desk
    fm = MeshBuilder()
    fm.box((0, 0, 0), (0.28, 0.36, 0.018), LD.toon("#D6C6A4"), "set")
    fm.box((0, 0, 0.012), (0.22, 0.10, 0.004), LD.toon("#C2242A"), "set")
    proc_folder = _obj(fm, "prosecutor_folder", coll)
    proc_folder.location = (PX, 0.14, 0.762)

    # Plaques
    _emissive_card("sign_prosecutor_ext", 3.6, 0.96, TX.load_or_make("sign_prosecutor", tex_dir), 1.4, coll,
                   loc=(PX, -9.85, 3.65))
    _emissive_card("sign_prosecutor_int", 1.5, 0.40, TX.load_or_make("sign_prosecutor", tex_dir), 1.3, coll,
                   loc=(PX, 2.16, 1.88), rot_euler=(0, 0, math.pi))

    _local_light(scene, "Pros_Ext_Fill", "POINT", 240.0, "#FFF2DF", (PX, -12.8, 3.5), size=0.8)
    _local_light(scene, "Pros_Desk_Key", "SPOT", 260.0, "#FFE4BA", (PX - 0.5, -0.8, 2.55), rot_deg=(28, 0, -15),
                 size=0.35, shadow=True, spot_deg=68.0)
    _local_light(scene, "Pros_Fill", "POINT", 110.0, "#DDE8FF", (PX, -1.2, 2.1), size=0.5)
    return proc_o, proc_folder


# ====================================================================== Set 5: Interrogation Room (警察署)
def _build_interrogation(scene, coll, tex_dir):
    """Set 5: Moody 3D Police Interrogation Room at x = 90.0 (single hanging cone lamp + wooden table)."""
    IX = 90.0
    mb = MeshBuilder()
    wall = LD.toon("#5D6472")
    floor = LD.toon("#3B404C")
    ceil = LD.toon("#323640")
    wood = LD.toon("#7C563C")
    metal = LD.toon("#242832")

    mb.box((IX, 0.0, -0.03), (5.2, 4.6, 0.06), floor, "set")
    mb.box((IX, 0.0, 2.74), (5.2, 4.6, 0.08), ceil, "set")
    wall_x(mb, wall, -2.32, -2.2, IX - 2.5, IX + 2.5, 0.0, 2.7)
    wall_x(mb, wall, 2.2, 2.32, IX - 2.5, IX + 2.5, 0.0, 2.7)
    wall_y(mb, wall, IX - 2.62, IX - 2.5, -2.2, 2.2, 0.0, 2.7)
    wall_y(mb, wall, IX + 2.5, IX + 2.62, -2.2, 2.2, 0.0, 2.7)
    # One-way observation mirror on right wall (+X)
    mb.box((IX + 2.48, 0.0, 1.45), (0.04, 2.2, 1.05), LD.toon("#1A2230"), "set")
    mb.box((IX + 2.46, 0.0, 1.45), (0.02, 2.08, 0.94), LD.toon("#111722"), "set")
    # Wooden interrogation table at (90.0, 0.0, h=0.75)
    mb.box((IX, 0.0, 0.73), (1.35, 0.78, 0.04), wood, "set")
    for sx in (-0.58, 0.58):
        for sy in (-0.30, 0.30):
            mb.box((IX + sx, sy, 0.355), (0.05, 0.05, 0.71), metal, "set")
    # Hanging overhead cone lamp at (90.0, 0.0, 2.15) — clear above heads
    mb.tube([(IX, 0.0, 2.70), (IX, 0.0, 2.28)], 0.012, metal, "set", sides=8)
    mb.lathe([(0.0, 0.0), (0.22, 0.0), (0.07, 0.18), (0.0, 0.18)], metal, "set", centre=(IX, 0.0, 2.10))
    mb.sphere((IX, 0.0, 2.11), 0.055, LD.emission_material("interrog_bulb", "#FFE8B0", 6.0), "set", seg=16)
    inter_o = _obj(mb, "interrogation_set", coll)

    chair(coll, (IX, -0.62), yaw=0.0, name="interrog_chair_man")
    chair(coll, (IX, 0.62), yaw=math.pi, name="interrog_chair_off")

    _emissive_card("sign_keisatsusho_L", 1.15, 0.38, TX.load_or_make("sign_keisatsusho", tex_dir), 1.5, coll,
                   loc=(IX - 2.45, 0.0, 1.72), rot_euler=(0, 0, -math.pi / 2))
    _emissive_card("sign_keisatsusho_B", 1.15, 0.38, TX.load_or_make("sign_keisatsusho", tex_dir), 1.5, coll,
                   loc=(IX, 2.15, 1.85), rot_euler=(0, 0, math.pi))

    _local_light(scene, "Interrog_Cone", "SPOT", 340.0, "#FFE4B0", (IX, 0.0, 2.08), rot_deg=(0, 0, 0),
                 size=0.22, shadow=True, spot_deg=72.0)
    _local_light(scene, "Interrog_Rim", "POINT", 65.0, "#7AA6E8", (IX + 1.8, -1.6, 1.9), size=0.5)
    return inter_o


# ====================================================================== Hero prop ECU bays
def _build_hero_hand(coll, name, palm_loc, rot_euler=(0, 0, 0), finger_curls=None, scale=1.45):
    """Articulated black 5-finger stickman hand mesh (separate hero hand prop for ECU close-ups)."""
    from stickrig_bpy import FINGERS, HAND_HEX, THUMB
    mb = MeshBuilder()
    hand = LD.toon(HAND_HEX)
    s = scale
    mb.sphere((0, 0, 0), 1.0, hand, "set", seg=24, scale=(0.036 * s, 0.017 * s, 0.042 * s))
    mb.sphere((0, 0, -0.038 * s), 0.020 * s, hand, "set", seg=16)
    mb.tube([(0, 0, -0.18 * s), (0, 0, -0.038 * s)], 0.019 * s, LD.toon("#2B2A30"), "set", sides=14)
    curls = dict(thumb=0.45, index=0.65, middle=0.75, ring=0.80, pinky=0.85)
    if finger_curls:
        curls.update(finger_curls)
    for fname, yo, l1, l2, r in FINGERS:
        x0 = yo * s * 1.1
        base = Vector((x0, 0.0, 0.038 * s))
        c = curls.get(fname, 0.7)
        a1, a2 = c * 1.15, c * 1.95
        p1 = base + Vector((0.0, -math.sin(a1) * l1 * s, math.cos(a1) * l1 * s))
        p2 = p1 + Vector((0.0, -math.sin(a2) * l2 * s, math.cos(a2) * l2 * s))
        mb.tube([base, p1], r * s, hand, "set", sides=12)
        mb.sphere(base, r * s * 1.1, hand, "set", seg=12)
        mb.tube([p1, p2], r * s * 0.92, hand, "set", sides=12)
        mb.sphere(p1, r * s * 1.05, hand, "set", seg=12)
        mb.sphere(p2, r * s * 0.95, hand, "set", seg=12)
    _, l1, l2, r = THUMB
    c = curls.get("thumb", 0.45)
    t0 = Vector((-0.032 * s, -0.010 * s, -0.005 * s))
    t1 = t0 + Vector((-0.45 * l1 * s, -math.sin(c) * 0.65 * l1 * s, 0.65 * l1 * s))
    t2 = t1 + Vector((-0.15 * l2 * s, -math.sin(c * 1.4) * 0.8 * l2 * s, 0.75 * l2 * s))
    mb.tube([t0, t1], r * s, hand, "set", sides=12)
    mb.tube([t1, t2], r * s * 0.92, hand, "set", sides=12)
    mb.sphere(t2, r * s * 0.95, hand, "set", seg=12)
    o = _obj(mb, name, coll)
    o.location = palm_loc
    o.rotation_euler = rot_euler
    return o


def _build_hero_bays(scene, coll, tex_dir):
    """Four isolated dark ECU bays at x = -40, -50, -60, -70 for dramatic close-up story beats."""
    animated = {}

    def bay_box(cx, col_hex):
        mb = MeshBuilder()
        m = LD.toon(col_hex)
        mb.box((cx, 0.65, 1.25), (1.8, 0.08, 1.8), m, "set")
        mb.box((cx - 0.90, 0.0, 1.25), (0.08, 1.4, 1.8), m, "set")
        mb.box((cx + 0.90, 0.0, 1.25), (0.08, 1.4, 1.8), m, "set")
        mb.box((cx, 0.0, 0.35), (1.8, 1.4, 0.08), m, "set")
        mb.box((cx, 0.0, 2.15), (1.8, 1.4, 0.08), m, "set")
        o = _obj(mb, "hero_bay_%d" % int(abs(cx)), coll)
        if hasattr(o, "lineart"):
            o.lineart.usage = "EXCLUDE"
        return o

    # --- Bay 1 (-40): ECU black 5-finger hand gripping kitchen knife handle on counter + metallic glint
    bay_box(-40.0, "#4E5870")
    tile_mb = MeshBuilder()
    tile_a, tile_b = LD.toon("#5D6882"), LD.toon("#3E465B")
    for kz in range(4):
        tile_mb.box((-40.0, 0.58, 1.12 + kz * 0.16), (1.64, 0.03, 0.13), tile_a if kz % 2 == 0 else tile_b, "set")
    tile_o = _obj(tile_mb, "hero_knife_tiles", coll)
    if hasattr(tile_o, "lineart"):
        tile_o.lineart.usage = "EXCLUDE"
    _local_light(scene, "Hero_Knife_Key", "POINT", 95.0, "#FFF0D8", (-40.35, -0.55, 1.55), size=0.2)
    _local_light(scene, "Hero_Knife_Rim", "POINT", 70.0, "#88C8FF", (-39.55, -0.35, 1.35), size=0.2)
    _local_light(scene, "Hero_Knife_BackRim", "POINT", 110.0, "#A6CEFF", (-39.95, 0.36, 1.42), size=0.35)
    kb = MeshBuilder()
    kb.box((-40.0, 0.10, 1.05), (1.5, 0.70, 0.06), LD.toon("#5C4332"), "set")          # counter top
    kb.box((-40.0, 0.02, 1.095), (0.48, 0.32, 0.024), LD.toon("#A87E52"), "set")       # cutting board
    _obj(kb, "hero_knife_counter", coll)

    km = MeshBuilder()
    # Kitchen knife centered along X: handle on right (+X), gleaming blade extending left (-X)
    km.box((0.11, 0.0, 0.0), (0.16, 0.024, 0.032), LD.toon("#1E1A1C"), "set")
    for rx in (0.06, 0.11, 0.16):
        km.box((rx, 0.0, 0.0), (0.008, 0.028, 0.008), LD.toon("#C4CAD6"), "set")
    km.box((0.025, 0.0, 0.0), (0.014, 0.022, 0.036), LD.toon("#C4CAD6"), "set")
    km.box((-0.11, 0.0, -0.004), (0.26, 0.005, 0.048), LD.toon("#DCE2EC"), "set")
    km.box((-0.24, 0.0, 0.004), (0.06, 0.004, 0.026), LD.toon("#F4F8FF"), "set")
    knife_hero = _obj(km, "hero_knife_prop", coll)
    knife_hero.location = (-40.02, -0.02, 1.15)
    knife_hero.rotation_euler = (math.radians(12), math.radians(-8), math.radians(-8))
    # Metallic glint strip sliding along blade
    gm = MeshBuilder()
    gm.box((0.0, -0.005, 0.0), (0.032, 0.002, 0.044), LD.emission_material("knife_glint_mat", "#FFFFFF", 7.0), "set")
    glint = _obj(gm, "hero_knife_glint", coll)
    glint.parent = knife_hero
    glint.location = (-0.02, 0.0, -0.002)
    animated["hero_knife_glint"] = glint
    # Articulated black 5-finger hero hand wrapped firmly around knife handle
    _build_hero_hand(coll, "hero_knife_hand", palm_loc=(0.125, 0.016, 0.015),
                     rot_euler=(math.radians(78), math.radians(18), math.radians(-92)),
                     finger_curls=dict(thumb=0.65, index=0.92, middle=0.94, ring=0.94, pinky=0.92),
                     scale=1.42).parent = knife_hero
    animated["hero_knife_prop"] = knife_hero

    # --- Bay 2 (-50): Prosecutor desk + giant red 不起訴 (मुद्दा नचलाउने!) stamp slamming onto case file
    bay_box(-50.0, "#100D14")
    _local_light(scene, "Hero_Stamp_Key", "POINT", 95.0, "#FFE4C2", (-50.25, -0.55, 1.62), size=0.25)
    _local_light(scene, "Hero_Stamp_Red", "POINT", 60.0, "#FF2638", (-49.65, -0.45, 1.32), size=0.25)
    sb = MeshBuilder()
    sb.box((-50.0, 0.08, 1.05), (1.5, 0.72, 0.06), LD.toon("#5C3D2B"), "set")
    sb.box((-50.0, -0.02, 1.095), (0.44, 0.34, 0.022), LD.toon("#EAE0CC"), "set")
    _obj(sb, "hero_stamp_desk", coll)
    fukiso_card = _emissive_card("hero_fukiso_card", 0.42, 0.236, TX.load_or_make("stamp_fukiso", tex_dir), 2.2, coll,
                                 loc=(-50.0, -0.04, 1.28))
    st_m = MeshBuilder()
    st_m.box((0, 0, 0), (0.24, 0.14, 0.045), LD.toon("#7C4828"), "set")
    st_m.box((0, 0, -0.028), (0.23, 0.13, 0.012), LD.toon("#C82028"), "set")
    st_m.lathe([(0.0, 0.022), (0.026, 0.022), (0.032, 0.14), (0.044, 0.18), (0.0, 0.18)],
               LD.toon("#5E341B"), "set")
    stamp_blk = _obj(st_m, "hero_stamp_block", coll)
    stamp_blk.location = (-50.0, -0.02, 1.145)
    animated["hero_stamp_block"] = stamp_blk
    animated["hero_fukiso_card"] = fukiso_card

    # --- Bay 3 (-60): ECU prosecutor's black hand holding magnifying glass over 不起訴 case file
    bay_box(-60.0, "#4A5268")
    _local_light(scene, "Hero_Mag_Key", "POINT", 90.0, "#FFEBD0", (-60.2, -0.55, 1.60), size=0.25)
    _local_light(scene, "Hero_Mag_BackRim", "POINT", 85.0, "#B8D4FF", (-60.0, 0.36, 1.45), size=0.35)
    mb3 = MeshBuilder()
    mb3.box((-60.0, 0.08, 1.05), (1.5, 0.72, 0.06), LD.toon("#5C3D2B"), "set")
    mb3.box((-60.0, 0.02, 1.095), (0.48, 0.36, 0.020), LD.toon("#E8DEC8"), "set")
    _obj(mb3, "hero_mag_desk", coll)
    _emissive_card("hero_mag_doc", 0.40, 0.225, TX.load_or_make("stamp_fukiso", tex_dir), 1.4, coll,
                   loc=(-60.0, 0.02, 1.108), rot_euler=(-math.pi / 2, 0, 0))
    mg = MeshBuilder()
    mg.tube([(0.0, 0.0, 0.0), (-0.11, 0.0, 0.0)], 0.013, LD.toon("#3D281A"), "set", sides=12)
    pts = [(-0.20 + 0.085 * math.cos(a), 0.085 * math.sin(a), 0.0) for a in np.linspace(0, 2 * math.pi, 28, endpoint=False)]
    mg.tube(pts, 0.011, LD.toon("#E0B954"), "set", sides=10, closed=True)
    mg.lathe([(0.0, -0.004), (0.075, -0.004), (0.075, 0.004), (0.0, 0.004)], LD.toon("#B8E6FF"), "set",
             centre=(-0.20, 0.0, 0.0))
    mag_obj = _obj(mg, "hero_magnifier", coll)
    mag_obj.location = (-59.95, -0.02, 1.22)
    mag_obj.rotation_euler = (math.radians(-18), math.radians(8), math.radians(12))
    _build_hero_hand(coll, "hero_mag_hand", palm_loc=(-0.03, 0.012, 0.015),
                     rot_euler=(math.radians(78), math.radians(10), math.radians(-85)),
                     finger_curls=dict(thumb=0.55, index=0.88, middle=0.90, ring=0.90, pinky=0.88),
                     scale=1.35).parent = mag_obj
    animated["hero_magnifier"] = mag_obj

    # --- Bay 4 (-70): ECU black hand grabbing purple jacket collar + grazing knife blade
    bay_box(-70.0, "#4E5268")
    _local_light(scene, "Hero_Grab_Key", "POINT", 95.0, "#FFE4C8", (-70.25, -0.60, 1.50), size=0.25)
    _local_light(scene, "Hero_Grab_BackRim", "POINT", 90.0, "#C4B8FF", (-70.0, 0.36, 1.45), size=0.35)
    jm = MeshBuilder()
    purple = LD.toon("#7B4B94")
    purple_d = LD.toon("#5D3572")
    shirt = LD.toon("#EFE6DA")
    jm.box((-70.0, 0.08, 1.18), (0.48, 0.16, 0.42), purple, "set")
    jm.box((-70.0, 0.01, 1.24), (0.14, 0.04, 0.30), shirt, "set")
    jm.box((-70.11, -0.01, 1.24), (0.08, 0.045, 0.30), purple_d, "set", rot=Matrix.Rotation(math.radians(14), 3, "Y"))
    jm.box((-69.89, -0.01, 1.24), (0.08, 0.045, 0.30), purple_d, "set", rot=Matrix.Rotation(math.radians(-14), 3, "Y"))
    _obj(jm, "hero_jacket_torso", coll)
    _build_hero_hand(coll, "hero_jacket_hand", palm_loc=(-69.92, -0.055, 1.24),
                     rot_euler=(math.radians(24), math.radians(-22), math.radians(74)),
                     finger_curls=dict(thumb=0.75, index=0.95, middle=0.96, ring=0.96, pinky=0.94),
                     scale=1.38)
    # Grazing knife for Line 7 close-up
    gk = MeshBuilder()
    gk.box((0.0, 0.0, 0.0), (0.24, 0.005, 0.044), LD.toon("#DCE2EC"), "set")
    gk.box((0.14, 0.0, 0.0), (0.12, 0.020, 0.028), LD.toon("#1E1A1C"), "set")
    graze_k = _obj(gk, "hero_graze_knife", coll)
    graze_k.location = (-70.20, -0.04, 1.18)
    graze_k.rotation_euler = (math.radians(10), math.radians(-12), math.radians(18))
    animated["hero_graze_knife"] = graze_k
    return animated


# ====================================================================== main build
def build(set_name, scene, glb_dir=None, glb_map=None, props_spec=None, tex_dir=None):
    S = SetInfo()
    glb_map = dict(GLB_DEFAULTS, **(glb_map or {}))
    coll = _coll(scene, "Set")
    pcoll = _coll(scene, "Props")
    X0, X1, Y0, Y1, H, T = -2.5, 2.5, -1.8, 2.6, 2.7, 0.12
    win_c, win_w, win_z0, win_z1 = -0.6, 1.4, 0.8, 2.0
    door_c, door_w, door_h = 1.6, 0.9, 2.1
    side_c, side_w, side_z0, side_z1 = 0.6, 1.2, 0.9, 1.9

    # 1. Detailed 3D Japanese 1K Apartment Shell (Set 2)
    shell = MeshBuilder()
    wall = LD.toon("#8C7D72")
    side_wall = LD.toon("#7D7068")
    floor = LD.toon("#5E4536")
    ceil = LD.toon("#6E6560")
    shell.box((0, (Y0 + Y1) / 2, -0.03), (X1 - X0 + 2 * T, Y1 - Y0 + 2 * T, 0.06), floor, "set")
    shell.box((0, (Y0 + Y1) / 2, H + 0.04), (X1 - X0 + 2 * T, Y1 - Y0 + 2 * T, 0.08), ceil, "set")
    wall_x(shell, wall, Y0 - T, Y0, X0 - T, X1 + T, 0.0, H, [(win_c, win_w, win_z0, win_z1)])
    wall_x(shell, wall, Y1, Y1 + T, X0 - T, X1 + T, 0.0, H, [(door_c, door_w, 0.0, door_h)])
    wall_y(shell, side_wall, X0 - T, X0, Y0, Y1, 0.0, H, [(side_c, side_w, side_z0, side_z1)])
    wall_y(shell, side_wall, X1, X1 + T, Y0, Y1, 0.0, H)
    frame = LD.toon("#CFC6BA")
    window_frame(shell, frame, Y0 - T / 2, "x", win_c, win_w, win_z0, win_z1, T + 0.04)
    base = LD.toon("#4E392C")
    for a, b in ((X0 + CLEAR + 0.02, door_c - door_w / 2 - CLEAR), (door_c + door_w / 2 + CLEAR, X1 - CLEAR - 0.02)):
        shell.box(((a + b) / 2, Y1 - CLEAR - 0.008, 0.05), (b - a, 0.016, 0.10), base, "set")
    shell.box((X1 - CLEAR - 0.008, (Y0 + Y1) / 2, 0.05), (0.016, Y1 - Y0 - 2 * CLEAR - 0.04, 0.10), base, "set")
    shell.box((0.2, 0.45, 0.006), (2.2, 1.6, 0.008), LD.toon("#384A6B"), "set")
    # Open entrance door swung inside against right side
    door = LD.toon("#6B4E3B")
    hinge = Vector((door_c - door_w / 2 + CLEAR, Y1 - CLEAR, 0.0))
    Rz = Matrix.Rotation(math.radians(-100), 3, "Z")
    shell.box(hinge + Rz @ Vector((door_w / 2 - 0.02, -0.025, 0)) + Vector((0, 0, door_h / 2)),
              (door_w - 0.04, 0.04, door_h - 0.01), door, "set", rot=Rz)
    cur = LD.toon("#7E424A")
    shell.tube([(win_c - win_w / 2 - 0.25, Y0 + 0.06, 2.38), (win_c + win_w / 2 + 0.25, Y0 + 0.06, 2.38)],
               0.015, LD.toon("#3A3845"), "set", sides=10)
    for sx in (-1, 1):
        shell.box((win_c + sx * (win_w / 2 + 0.16), Y0 + 0.06, 1.35), (0.26, 0.05, 2.0), cur, "set")
    shell.box((X0 + CLEAR + 0.01, -0.65, 1.65), (0.016, 0.52, 0.68), LD.toon("#2C354A"), "set")
    shell.box((X0 + CLEAR + 0.02, -0.65, 1.65), (0.008, 0.44, 0.60), LD.toon("#B55E4E"), "set")
    shell_o = _obj(shell, "room_shell", coll)
    S.objects.append(shell_o)

    # 1K Kitchen counter along back-left wall (x in [-2.25, -0.45], y in [1.96, 2.54], height 0.85 m)
    km = MeshBuilder()
    km.box((-1.35, 2.25, 0.415), (1.76, 0.56, 0.83), LD.toon("#DFD8CE"), "set")
    km.box((-1.35, 2.25, 0.842), (1.80, 0.60, 0.026), LD.toon("#C2C8D2"), "set")
    km.box((-1.80, 2.25, 0.858), (0.50, 0.38, 0.010), LD.toon("#7F8896"), "set")   # sink basin
    km.tube([(-1.80, 2.46, 0.86), (-1.80, 2.46, 1.04), (-1.80, 2.34, 1.04)], 0.014, LD.toon("#B8C0CE"), "set", sides=10)
    km.box((-1.05, 2.16, 0.862), (0.36, 0.24, 0.014), LD.toon("#B88B5A"), "set")   # cutting board
    kitchen_o = _obj(km, "kitchen_counter", coll)

    # 2. Full 3D Fukuoka Night Street (Set 1) & Daytime Street (Set 1B)
    ext_o, mo, car, lamps, pflash = _build_fukuoka_street(scene, coll, tex_dir, X0, X1, Y0, Y1, H)
    day_o = _build_day_street(scene, coll, tex_dir)
    S.objects.extend([ext_o, mo, car, day_o])
    S.animated["patrol_lights"] = lamps
    S.animated["patrol_flash"] = pflash

    # 3. Apartment Furniture (CC0 .glb if cached, else procedural; bookshelf safely at front-left)
    def furn(role, maker, at, yaw=0.0, height=None, **kw):
        path = LD.glb_path(glb_dir, glb_map.get(role))
        if path:
            o = LD.import_glb(path, role, (at[0], at[1], kw.get("z", 0.0)), math.degrees(yaw), height=height,
                              collection=coll)
            if o is not None:
                print("[set] %s <- %s" % (role, path))
                return o, height
        return maker(coll, at, yaw) if role != "plant" else (maker(coll, at), None)

    furn("shelf", shelf, (-2.26, -0.65), math.pi / 2, height=1.8)
    chair(coll, (0.35, 1.85), math.pi, name="apt_chair")
    bed_mb = MeshBuilder()
    bed_mb.box((2.06, -0.75, 0.16), (0.82, 1.65, 0.32), LD.toon("#4E4239"), "set")
    bed_mb.box((2.06, -0.75, 0.36), (0.76, 1.55, 0.09), LD.toon("#465978"), "set")
    bed_mb.box((2.06, -1.32, 0.45), (0.48, 0.28, 0.10), LD.toon("#D6CFC2"), "set")
    _obj(bed_mb, "futon_bed", coll)
    furn("plant", plant, (-2.15, -1.45), 0.0, height=0.95)
    wall_clock(coll, -0.2, Y1, 2.05)

    # 4. Set 3 (Spotlight Stage), Set 3B (Detention Cell), Set 4 (Prosecutors Office), Set 5 (Interrogation Room)
    stage_o, visa_card, gavel, visa_danger = _build_stage(scene, coll, tex_dir)
    cell_o = _build_cell(scene, coll)
    proc_o, proc_folder = _build_prosecutor(scene, coll, tex_dir)
    inter_o = _build_interrogation(scene, coll, tex_dir)
    S.animated["hero_visa_card"] = visa_card
    S.animated["hero_gavel"] = gavel
    S.animated["visa_danger_card"] = visa_danger
    S.animated["prosecutor_folder"] = proc_folder

    # 5. Hero ECU Bays
    S.animated.update(_build_hero_bays(scene, coll, tex_dir))

    # 6. Diegetic Story Graphic Cards (toggled per line by render_project.py — NEVER on character foreheads!)
    line_cards = [
        (_emissive_card("card_qmark_night", 0.56, 0.56, TX.load_or_make("badge_qmark", tex_dir), 2.2, coll,
                        loc=(-0.95, -5.0, 2.15)), [0]),
        (_emissive_card("card_nov1", 0.72, 0.405, TX.load_or_make("badge_nov1", tex_dir), 1.9, coll,
                        loc=(130.65, -3.2, 2.05)), [1]),
        (_emissive_card("card_no_injury", 0.68, 0.255, TX.load_or_make("badge_no_injury", tex_dir), 2.0, coll,
                        loc=(0.85, 0.45, 1.95)), [6]),
        (_emissive_card("card_nov16", 0.56, 0.56, TX.load_or_make("badge_nov16", tex_dir), 1.7, coll,
                        loc=(61.45, -9.8, 3.10)), [10]),
        (_emissive_card("card_qmark_proc", 0.52, 0.52, TX.load_or_make("badge_qmark", tex_dir), 2.2, coll,
                        loc=(60.75, 0.55, 1.82)), [11]),
        (_emissive_card("card_majak", 0.68, 0.34, TX.load_or_make("badge_majak", tex_dir), 2.1, coll,
                        loc=(90.85, -0.55, 1.78)), [14]),
        (_emissive_card("card_count_10", 0.52, 0.24, TX.load_or_make("badge_count_10", tex_dir), 2.0, coll,
                        loc=(-1.72, 2.15, 1.25)), [17]),
    ]
    S.animated["line_cards"] = line_cards

    # 7. Props
    top_k = 0.870
    places = {
        "kitchen_knife": ((-1.05, 2.16, top_k), 1.57),
        "briefcase": ((129.8, -3.5, 0.56), 0.0),
        "handcuffs": ((0.0, -5.0, 0.78), 0.0),
        "notebook": ((90.08, 0.24, 0.758), 0.15),
        "pen": ((90.14, 0.24, 0.772), 0.3),
        "case_file": ((60.0, 0.14, 0.764), 0.0),
        "magnifying_glass": ((60.28, 0.20, 0.766), 0.25),
        "coffee_cup": ((-1.52, 2.12, 0.856), 0.0),
    }
    for name in props_spec or tuple(PROP_MAKERS):
        maker = PROP_MAKERS.get(name)
        if maker is None:
            continue
        o = maker(pcoll, name, tex_dir=tex_dir)
        (x, y, z), yaw = places.get(name, ((0.0, 0.0, 0.85), 0.0))
        o.location, o.rotation_euler = (x, y, z), (0, 0, yaw)
        S.props[name] = o

    # 8. Rooms, Occluders, Anchors
    panes = [Vector((u, Y0 - T / 2, z)) for u, z in window_panes(win_c, win_w, win_z0, win_z1)]
    S.room = Room(X0, X1, Y0, Y1, 0.0, H, margin=WALL_CLEAR,
                  window=dict(center=Vector((win_c, Y0 - T / 2, (win_z0 + win_z1) / 2)), out=Vector((0, -1, 0)),
                              w=win_w, h=win_z1 - win_z0, panes=panes))
    S.rooms = {
        "room": S.room,
        "street_night": Room(-28.0, 28.0, -13.0, -2.5, 0.0, 12.0, margin=0.45),
        "street_day": Room(105.0, 155.0, -13.0, -1.8, 0.0, 12.0, margin=0.45),
        "stage": Room(-32.4, -27.6, -2.2, 2.1, 0.0, 2.9, margin=0.30),
        "cell": Room(27.8, 32.2, -2.0, 2.0, 0.0, 2.7, margin=0.30),
        "prosecutor": Room(57.5, 62.5, -2.2, 2.2, 0.0, 2.8, margin=0.35),
        "interrogation": Room(87.5, 92.5, -2.2, 2.2, 0.0, 2.7, margin=0.35),
    }
    apt_ignore = {shell_o.name, ext_o.name, mo.name, car.name, day_o.name, stage_o.name, cell_o.name,
                  proc_o.name, inter_o.name, visa_card.name, gavel.name, proc_folder.name}
    S.occluders = dict(
        shell=[shell_o],
        exterior=[ext_o, car],
        day_exterior=[day_o],
        furniture=[o for o in coll.objects if o.name not in apt_ignore
                   and not o.name.startswith(("hero_", "sign_", "card_", "patrol_", "day_", "prosecutor_",
                                              "interrog_", "visa_"))],
        stage=[stage_o],
        cell=[cell_o],
        prosecutor=[proc_o],
        interrogation=[inter_o],
    )
    S.anchors = {
        "door": (door_c, Y1, 1.2), "window": (win_c, Y0, 1.4), "counter": (-1.15, 2.16, 0.92),
        "patrol_car": (2.4, -5.6, 0.9), "street_center": (0.0, -5.4, 1.8),
        "day_street_center": (130.0, -3.5, 1.3),
        "stage_visa": (-30.0, 0.10, 1.26),
        "cell_man": (30.0, -0.45, 1.12),
        "prosecutor_ext": (60.0, -9.8, 2.8), "prosecutor_desk": (60.0, 0.14, 0.85),
        "interrog_table": (90.0, 0.0, 0.85), "interrog_notes": (90.08, 0.24, 0.78),
        "hero_knife": (-40.0, -0.02, 1.15), "hero_stamp": (-50.0, -0.02, 1.16),
        "hero_magnifier": (-60.0, 0.02, 1.16), "hero_jacket_grab": (-70.0, 0.0, 1.22),
    }
    return S
