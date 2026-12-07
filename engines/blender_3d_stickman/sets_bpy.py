"""Sets and props, built from code (closed solids, CLEAR gaps between touching parts: nothing coplanar, so no
z-fighting).  If a CC0 .glb of the same role is cached in MyDrive/claude_video_shorts_media/_shared_assets/glb/ it
replaces the procedural piece (auto toon-shaded by lookdev_bpy.import_glb).

Multi-location 3D world for `fukuoka_room`:
  1. Moody 11 PM 1K Apartment (`x in [-2.5, 2.5], y in [-1.8, 2.6], z in [0, 2.7]`)
  2. Full 3D Fukuoka Night City Street (4-story mansion exterior, 14+ buildings with lit windows, asphalt road,
     `止まれ` crosswalk, `コンビニ` & `ラーメン` neon signs, vending machines, utility poles, streetlights, patrol car)
  3. Dark Scammer Call-Center Cutaway Set (`x in [27.7, 32.3], y in [-2.0, 2.0]`)
  4. Hero Storytelling Prop ECU Bays (`x = -30, -40, -50`: incoming call, ATM freeze warning, 110 dial with fingers)
"""
import math

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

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
        self.rooms = {}             # {"room": Room, "callcenter": Room}
        self.occluders = {}         # {"shell": [...], "furniture": [...], "exterior": [...], "callcenter": [...]}
        self.animated = {}          # animated props/lights keyed by render_project.py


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
    """A wall slab spanning x0..x1 (thickness y0..y1, height z0..z1) with rectangular holes
    [(xc, w, hz0, hz1)].  Built from boxes that touch only along edges of the hole."""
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
    """Same as wall_x for a wall running along y (rotated copy)."""
    tmp = MeshBuilder()
    wall_x(tmp, mat, x0, x1, y0, y1, z0, z1, holes)
    R = Matrix(((0, 1, 0), (1, 0, 0), (0, 0, 1)))                     # swap x <-> y
    verts = [tuple(R @ Vector(v)) for v in tmp.V]
    faces = [tuple(reversed(f)) for f in tmp.F]                        # the swap mirrors: flip winding back
    base = len(mb.V)
    mb.V += verts
    mb.VG += ["set"] * len(verts)
    mi = mb.mat(mat)
    for f in faces:
        mb.F.append(tuple(base + i for i in f))
        mb.FM.append(mi)
        mb.SM.append(False)


def window_panes(c, w, z0, z1, bar=0.05):
    """Centres (u, z) of the 4 glass panes left by window_frame (upper panes first)."""
    g = CLEAR
    zh = (z0 + z1) / 2 + 0.05
    us = ((c - w / 2 + bar + g + c - 0.015) / 2, (c + 0.015 + c + w / 2 - bar - g) / 2)
    zs = ((zh + 0.015 + z1 - bar - g) / 2, (z0 + bar + g + zh - 0.015) / 2)
    return [(u, z) for z in zs for u in us]


def window_frame(mb, mat, plane, axis, c, w, z0, z1, depth, bar=0.05):
    """Frame + cross mullion inside a hole; `axis`='x' for walls along x (plane = wall centre y)."""
    g = CLEAR
    pieces = [  # (u centre, z centre, u size, z size)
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
def desk(coll, at, yaw=0.0, w=1.3, d=0.65, h=0.75):
    mb = MeshBuilder()
    top, leg = LD.toon("#7C5A43"), LD.toon("#3A3845")
    mb.box((0, 0, h - 0.02), (w, d, 0.04), top, "set")
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * (w / 2 - 0.06), sy * (d / 2 - 0.06), (h - 0.04 - CLEAR) / 2), (0.05, 0.05, h - 0.04 - CLEAR),
                   leg, "set")
    mb.box((w / 2 - 0.25, 0, h - 0.04 - CLEAR - 0.09), (0.42, d - 0.16, 0.16), top, "set")
    o = _obj(mb, "desk", coll)
    o.location, o.rotation_euler = (at[0], at[1], 0.0), (0, 0, yaw)
    return o, h


def chair(coll, at, yaw=0.0):
    mb = MeshBuilder()
    seat, leg = LD.toon("#8A6454"), LD.toon("#3A3845")
    mb.box((0, 0, 0.45), (0.44, 0.42, 0.05), seat, "set")
    mb.box((0, 0.19, 0.475 + CLEAR + 0.21), (0.44, 0.04, 0.42), seat, "set")
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * 0.19, sy * 0.17, (0.425 - CLEAR) / 2), (0.035, 0.035, 0.425 - CLEAR), leg, "set")
    o = _obj(mb, "chair", coll)
    o.location, o.rotation_euler = (at[0], at[1], 0.0), (0, 0, yaw)
    return o


def shelf(coll, at, yaw=0.0):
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
    o = _obj(mb, "shelf", coll)
    o.location, o.rotation_euler = (at[0], at[1], 0.0), (0, 0, yaw)
    return o


def plant(coll, at):
    mb = MeshBuilder()
    mb.lathe([(0.0, 0.0), (0.13, 0.0), (0.16, 0.34), (0.15, 0.36), (0.0, 0.36)], LD.toon("#9B6B56"), "set")
    leaf = LD.toon("#4E8763")
    rng = np.random.RandomState(5)
    for k in range(6):
        a = k / 6 * 2 * math.pi
        mb.sphere((0.1 * math.cos(a), 0.1 * math.sin(a), 0.62 + rng.uniform(-0.06, 0.1)), 0.17, leaf, "set", seg=24)
    mb.sphere((0, 0, 0.82), 0.2, leaf, "set", seg=24)
    o = _obj(mb, "plant", coll)
    o.location = (at[0], at[1], 0.0)
    return o


def desk_lamp(coll, at, z):
    mb = MeshBuilder()
    metal = LD.toon("#B89068")
    mb.lathe([(0.0, 0.0), (0.08, 0.0), (0.08, 0.02), (0.0, 0.02)], metal, "set")
    mb.tube([(0, 0, 0.015), (0.03, 0.05, 0.3), (0.1, 0.1, 0.42)], 0.012, metal, "set", sides=12)
    mb.lathe([(0.0, 0.0), (0.11, 0.0), (0.05, 0.12), (0.0, 0.12)], metal, "set", centre=(0.12, 0.12, 0.32))
    mb.sphere((0.12, 0.12, 0.34), 0.03, LD.emission_material("lamp_bulb", "#FFD58A", 4.5), "set", seg=16)
    o = _obj(mb, "desk_lamp", coll)
    o.location = (at[0], at[1], z + CLEAR)
    return o


def wall_clock(coll, at, y_wall, z=2.0):
    """Clock on the back wall showing 11:00 (the story starts 'raati 11 baje')."""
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
def prop_phone(coll, name="phone", tex_dir=None, show_call=True):
    mb = MeshBuilder()
    mb.box((0, 0, 0), (0.072, 0.150, 0.009), LD.toon("#1D1C22"), "set")
    o = _obj(mb, name, coll)
    if show_call:
        img = TX.load_or_make("phone_incoming", tex_dir)
        _emissive_card(name + "_screen", 0.064, 0.138, img, 2.2, coll,
                       loc=(0, 0, 0.0045 + CLEAR * 0.4 + 0.001),
                       rot_euler=(-math.pi / 2, 0, 0), parent=o)
    else:
        mb_s = MeshBuilder()
        mb_s.box((0, 0, 0.0045 + CLEAR * 0.4 + 0.0008), (0.064, 0.138, 0.0016),
                 LD.emission_material("burner_screen", "#FF4058", 1.2), "set")
        so = _obj(mb_s, name + "_screen", coll)
        so.parent = o
    return o


def prop_card(coll, name="atm_card", tex_dir=None):
    mb = MeshBuilder()
    mb.box((0, 0, 0), (0.054, 0.086, 0.0024), LD.toon("#D6B268"), "set")
    mb.box((0.0, -0.022, 0.0012 + CLEAR * 0.4 + 0.0005), (0.012, 0.016, 0.001), LD.toon("#A88438"), "set")
    return _obj(mb, name, coll)


def prop_file(coll, name="case_file", tex_dir=None):
    mb = MeshBuilder()
    mb.box((0, 0, 0), (0.23, 0.31, 0.012), LD.toon("#B8A57E"), "set")
    mb.box((0.0, 0.0, 0.006 + CLEAR * 0.4 + 0.0008), (0.17, 0.05, 0.0016), LD.toon("#A8242A"), "set")
    return _obj(mb, name, coll)


def prop_cup(coll, name="coffee_cup", tex_dir=None):
    mb = MeshBuilder()
    mug = LD.toon("#B87A68")
    mb.lathe([(0.0, 0.0), (0.035, 0.0), (0.04, 0.095), (0.034, 0.095), (0.03, 0.012), (0.0, 0.012)], mug, "set")
    mb.tube([(0.035, 0, 0.075), (0.062, 0, 0.07), (0.064, 0, 0.035), (0.038, 0, 0.025)], 0.008, mug, "set", sides=10)
    return _obj(mb, name, coll)


PROP_MAKERS = {"phone": prop_phone, "scammer_phone": prop_phone, "atm_card": prop_card,
               "case_file": prop_file, "coffee_cup": prop_cup}
GRIP_OFFSET = {  # socket-space offset (phone tucked against side ear without blocking face)
    "phone": Matrix.Translation((0.0, 0.015, 0.008)),
    "scammer_phone": Matrix.Translation((0.0, 0.015, 0.008)),
    "atm_card": Matrix.Translation((0, 0.01, -0.024)),
    "case_file": Matrix.Translation((0.0, 0.10, -0.026)) @ Matrix.Rotation(math.pi / 2, 4, "Y"),
}


# ====================================================================== street + exterior helpers
def _build_patrol_car(coll, loc=(2.4, -5.6, 0.0), yaw_deg=12.0):
    """Japanese black-and-white patrol car (パトカー) with flashing red lightbar."""
    mb = MeshBuilder()
    black = LD.toon("#171922")
    white = LD.toon("#E4E7F0")
    glass = LD.toon("#131D30")
    tire = LD.toon("#121216")
    rim = LD.toon("#8D95A8")
    gold = LD.emission_material("patrol_badge", "#F5C84B", 1.2)
    head = LD.emission_material("patrol_headlight", "#FFF3D6", 4.0)
    tail = LD.emission_material("patrol_taillight", "#FF2430", 3.0)

    # Lower black body + white upper doors + black roof + white cabin pillars
    mb.box((0, 0, 0.44), (1.76, 4.30, 0.50), black, "set")
    mb.box((0, -0.05, 0.72), (1.78, 2.20, 0.12), white, "set")          # iconic white side doors
    mb.box((0, -0.15, 1.05), (1.52, 2.10, 0.56), white, "set")          # cabin upper
    mb.box((0, -0.15, 1.345), (1.46, 1.98, 0.04), white, "set")         # roof
    mb.box((0, -0.15, 1.08), (1.54, 1.60, 0.42), glass, "set")          # side windows
    mb.box((0, -1.21, 1.06), (1.40, 0.04, 0.42), glass, "set")          # windshield
    mb.box((0, 0.91, 1.06), (1.40, 0.04, 0.42), glass, "set")           # rear glass
    # Bumpers + headlights + taillights + gold police crest
    mb.box((0, -2.17, 0.34), (1.78, 0.08, 0.22), black, "set")
    mb.box((0, 2.17, 0.34), (1.78, 0.08, 0.22), black, "set")
    mb.box((0, -2.16, 0.58), (0.14, 0.03, 0.14), gold, "set")
    for sx in (-0.64, 0.64):
        mb.box((sx, -2.16, 0.55), (0.30, 0.04, 0.14), head, "set")
        mb.box((sx, 2.16, 0.55), (0.30, 0.04, 0.14), tail, "set")
    # 4 wheels
    Rw = Matrix.Rotation(math.pi / 2, 3, "Y")
    for sx in (-0.82, 0.82):
        for sy in (-1.32, 1.32):
            mb.lathe([(0, -0.11), (0.31, -0.11), (0.31, 0.11), (0, 0.11)], tire, "set",
                     centre=(sx, sy, 0.31), rot=Rw, seg=24)
            mb.lathe([(0, -0.12), (0.17, -0.12), (0.17, 0.12), (0, 0.12)], rim, "set",
                     centre=(sx, sy, 0.31), rot=Rw, seg=18)
    # Lightbar mount
    mb.box((0, -0.15, 1.40), (1.12, 0.24, 0.07), black, "set")
    car = _obj(mb, "patrol_car", coll)
    car.location = loc
    car.rotation_euler = (0, 0, math.radians(yaw_deg))

    # Two independent red roof beacon pods so they can alternate L/R flashing
    lamps = []
    for side, sx in (("L", -0.34), ("R", 0.34)):
        mb_l = MeshBuilder()
        mat = LD.emission_material("patrol_beacon_" + side, "#FF1828", 10.0 if side == "L" else 0.8)
        mb_l.box((0, 0, 0), (0.38, 0.22, 0.14), mat, "set")
        lo = _obj(mb_l, "patrol_light_" + side, coll)
        lo.parent = car
        lo.location = (sx, -0.15, 1.50)
        lo.rotation_euler = (0, 0, math.radians(12 if side == "L" else -12))
        lamps.append((lo, mat))
    return car, lamps


def _build_fukuoka_street(scene, coll, tex_dir, X0, X1, Y0, Y1, H):
    """Full 3D Fukuoka Night City Street: 4-story apartment exterior, 14+ multi-story buildings, asphalt road,
    止まれ crosswalk, コンビニ/ラーメン neon signs, vending machines, utility poles, streetlights, patrol car."""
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

    # Sidewalks & asphalt road (road runs along X at y in [-9.6, -3.4], apartment sits on y >= -1.88)
    ext.box((0, -6.5, -0.045), (180, 180, 0.08), sidewalk, "set")
    ext.box((0, -6.5, -0.004), (160, 6.2, 0.008), asphalt, "set")
    ext.box((0, -3.38, 0.03), (160, 0.18, 0.07), curb, "set")
    ext.box((0, -9.62, 0.03), (160, 0.18, 0.07), curb, "set")
    # Crosswalk (zebra stripes) + stop bar + dashed road centerline
    for k in range(7):
        ext.box((-1.3, -9.0 + k * 0.83, 0.004), (2.4, 0.42, 0.006), stripe, "set")
    ext.box((0.55, -7.9, 0.004), (0.34, 2.8, 0.006), stripe, "set")
    for kx in range(-32, 34, 4):
        if abs(kx + 1.0) > 2.2:
            ext.box((kx, -6.5, 0.004), (1.8, 0.12, 0.006), yellow_line, "set")

    # Ramesh's 4-story apartment building (マンション) wrapping around the 1K interior shell without blocking windows
    apt_wall = LD.toon("#53586E")
    apt_trim = LD.toon("#70768E")
    balc_rail = LD.toon("#242836")
    # Upper stories z = 2.84 .. 11.4
    ext.box((0.0, 1.65, 7.12), (10.8, 6.9, 8.56), apt_wall, "set")
    # Left & right ground-floor neighbor wings (outside x in [-2.75, 2.75])
    ext.box((-4.15, 1.65, 1.42), (2.50, 6.9, 2.84), apt_wall, "set")
    ext.box((4.15, 1.65, 1.42), (2.50, 6.9, 2.84), apt_wall, "set")
    # Concrete balcony slabs + railings on floors 2..4
    for fz in (2.82, 5.65, 8.48):
        ext.box((0.0, -2.18, fz), (10.8, 0.85, 0.14), apt_trim, "set")
        ext.box((0.0, -2.56, fz + 0.46), (10.7, 0.06, 0.82), balc_rail, "set")
    # Lit neighbor windows on floors 2..4 and flanking wings
    for fz in (4.1, 6.9, 9.7):
        for wx in (-3.8, -1.2, 1.4, 3.8):
            ext.box((wx, -1.82, fz), (1.1, 0.06, 1.15), lit_warm if (int(wx + fz) % 2 == 0) else lit_cool, "set")
    ext.box((-4.1, -1.82, 1.5), (1.0, 0.06, 1.0), lit_cool, "set")
    ext.box((4.1, -1.82, 1.5), (1.0, 0.06, 1.0), lit_warm, "set")
    # Roof parapet + water tank + red aviation beacon
    ext.box((0.0, 1.65, 11.65), (11.0, 7.1, 0.5), apt_trim, "set")
    ext.box((-2.5, 0.5, 12.6), (1.5, 1.5, 1.6), apt_trim, "set")

    # Multi-story Fukuoka night city buildings:
    # 1) Flanking street blocks (left x=-34..-6.2, right x=6.2..34 along y in [-1.4, 7.5])
    # 2) Across the street (y in [-11.5, -24], visible out Ramesh's window and wide street shots)
    # 3) Distant skyline towers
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
    # Konbini storefront awning on left flanking building (-8.6, -1.6, 1.8)
    ext.box((-8.6, -1.65, 2.55), (4.6, 0.6, 0.42), LD.emission_material("konbini_fascia", "#18C4A8", 1.9), "set")
    ext.box((-8.6, -1.55, 1.2), (4.0, 0.1, 2.2), LD.emission_material("konbini_glass", "#B8F2FF", 1.4), "set")
    # Distant Fukuoka skyline + Fukuoka Tower spire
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

    # 2 Japanese vending machines on sidewalk (-4.3, -2.35) and (4.5, -2.35)
    for vx, vcol in ((-4.3, "#E6ECF5"), (4.5, "#C83238")):
        ext.box((vx, -2.35, 0.92), (1.05, 0.72, 1.84), LD.toon(vcol), "set")
        ext.box((vx, -2.72, 1.16), (0.86, 0.03, 0.92), lit_cool, "set")
        ext.box((vx, -2.72, 0.42), (0.72, 0.03, 0.24), LD.toon("#161922"), "set")

    # Utility poles (電柱) + crossbars + transformers + sagging overhead power lines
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

    # Streetlights along both sides of the road
    for lx, sy, sdir in ((-9.0, -3.2, -1), (-1.8, -3.2, -1), (6.5, -3.2, -1),
                         (-6.0, -9.8, 1), (3.0, -9.8, 1)):
        ext.tube([(lx, sy, 0.0), (lx, sy, 4.2), (lx, sy + sdir * 0.65, 4.55)], 0.06, pole_mat, "set", sides=10)
        ext.sphere((lx, sy + sdir * 0.72, 4.48), 0.19, lit_lamp, "set", seg=16)

    # 止まれ stop sign pole
    ext.tube([(0.95, -3.25, 0.0), (0.95, -3.25, 2.25)], 0.04, pole_mat, "set", sides=8)
    ext_o = _obj(ext, "exterior", coll)

    # Emissive sign cards: コンビニ, ラーメン, 止まれ (excluded from Line Art so text stays razor sharp)
    _emissive_card("sign_konbini", 0.95, 2.35, TX.load_or_make("sign_konbini", tex_dir), 2.4, coll,
                   loc=(-6.15, -1.95, 3.9), rot_euler=(0, 0, math.radians(-12)))
    _emissive_card("sign_ramen", 0.90, 2.25, TX.load_or_make("sign_ramen", tex_dir), 2.4, coll,
                   loc=(6.15, -1.95, 4.0), rot_euler=(0, 0, math.radians(12)))
    _emissive_card("sign_tomare", 0.65, 0.65, TX.load_or_make("sign_tomare", tex_dir), 1.5, coll,
                   loc=(0.95, -3.32, 2.25), rot_euler=(0, 0, 0))

    # Japanese patrol car + flashing red lightbar
    car, lamps = _build_patrol_car(coll, loc=(2.4, -5.6, 0.0), yaw_deg=12.0)

    # Night city local fill lights (shadow-free so zero extra shadow-map cost)
    _local_light(scene, "Street_Lamp_Fill_L", "POINT", 260.0, "#FFD89E", (-2.0, -5.8, 4.0), size=0.6)
    _local_light(scene, "Street_Lamp_Fill_R", "POINT", 220.0, "#7EE8FF", (-6.2, -3.6, 3.2), size=0.5)
    _local_light(scene, "Vending_Glow", "POINT", 95.0, "#9AE0FF", (-4.3, -3.2, 1.3), size=0.4)
    pflash = _local_light(scene, "Patrol_Flash", "POINT", 240.0, "#FF1828", (2.4, -5.6, 1.95), size=0.35)

    # Moon (excluded from Line Art)
    moon = MeshBuilder()
    moon.sphere((-36.0, -135.0, 56.0), 5.8, LD.emission_material("moon", "#EEF3FF", 1.6), "set", seg=32)
    mo = _obj(moon, "moon", coll)
    if hasattr(mo, "lineart"):
        mo.lineart.usage = "EXCLUDE"
    return ext_o, mo, car, lamps, pflash


# ====================================================================== dark scammer call-center cutaway
def _build_callcenter(scene, coll, pcoll, tex_dir):
    """Dark Scammer Call-Center Cutaway Set at x=30.0 (desk + 2 angled glowing monitors + dark server racks)."""
    CX, CY, CZ = 30.0, 0.0, 0.0
    X0, X1, Y0, Y1, H, T = CX - 2.3, CX + 2.3, -2.0, 2.0, 2.7, 0.12
    mb = MeshBuilder()
    w_dark = LD.toon("#131724")
    f_dark = LD.toon("#0D1018")
    c_dark = LD.toon("#0A0C12")
    mb.box((CX, 0.0, -0.03), (X1 - X0 + 2 * T, Y1 - Y0 + 2 * T, 0.06), f_dark, "set")
    mb.box((CX, 0.0, H + 0.04), (X1 - X0 + 2 * T, Y1 - Y0 + 2 * T, 0.08), c_dark, "set")
    wall_x(mb, w_dark, Y0 - T, Y0, X0 - T, X1 + T, 0.0, H)
    wall_x(mb, w_dark, Y1, Y1 + T, X0 - T, X1 + T, 0.0, H)
    wall_y(mb, w_dark, X0 - T, X0, Y0, Y1, 0.0, H)
    wall_y(mb, w_dark, X1, X1 + T, Y0, Y1, 0.0, H)
    # Red ominous neon accent strip on back wall behind scammer
    mb.box((CX, Y0 + 0.03, 1.92), (3.4, 0.03, 0.05), LD.emission_material("cc_red_bar", "#FF1E38", 3.2), "set")
    cc_shell = _obj(mb, "cc_shell", coll)

    # Furniture: scammer desk at (30.0, 0.55), two angled monitors leaving clear sightline to scammer at (30.0, -0.15)
    fmb = MeshBuilder()
    d_mat = LD.toon("#1D2230")
    rack_mat = LD.toon("#161A26")
    red_led = LD.emission_material("cc_led_red", "#FF2438", 2.8)
    cyan_led = LD.emission_material("cc_led_cyan", "#2AE2FF", 2.4)
    # Desk
    fmb.box((CX, 0.55, 0.73), (1.85, 0.72, 0.04), d_mat, "set")
    for sx in (-0.84, 0.84):
        for sy in (-0.28, 0.28):
            fmb.box((CX + sx, 0.55 + sy, 0.35), (0.05, 0.05, 0.70), d_mat, "set")
    # Keyboard + mouse
    fmb.box((CX, 0.40, 0.76), (0.44, 0.14, 0.015), LD.toon("#252B3B"), "set")
    # Two monitor housings flanking center (scammer sees them from y=-0.15; camera at y=1.35 sees their backs + glows)
    for mx, ang in ((CX - 0.62, -26.0), (CX + 0.62, 26.0)):
        R = Matrix.Rotation(math.radians(ang), 3, "Z")
        fmb.box((mx, 0.66, 0.83), (0.14, 0.12, 0.16), d_mat, "set", rot=R)
        fmb.box((mx, 0.66, 1.08), (0.62, 0.03, 0.38), LD.toon("#141822"), "set", rot=R)
    # Server racks along back wall behind scammer (y = -1.68)
    for rx in (CX - 1.45, CX + 1.45):
        fmb.box((rx, -1.68, 1.15), (0.68, 0.45, 2.30), rack_mat, "set")
        for kz in range(5):
            fmb.box((rx, -1.44, 0.45 + kz * 0.40), (0.48, 0.02, 0.03),
                    red_led if kz % 2 == 0 else cyan_led, "set")
    cc_furn = _obj(fmb, "cc_furniture", coll)

    # Emissive monitor screens facing scammer (-Y)
    for idx, (mx, ang) in enumerate(((CX - 0.62, -26.0), (CX + 0.62, 26.0))):
        img = TX.load_or_make("scam_monitor_%d" % idx, tex_dir)
        _emissive_card("cc_screen_%d" % idx, 0.58, 0.34, img, 2.3, coll,
                       loc=(mx, 0.635, 1.08), rot_euler=(0, 0, math.radians(ang)))

    # Scammer burner phone on desk
    sc_phone = prop_phone(pcoll, "scammer_phone", tex_dir=tex_dir, show_call=False)
    sc_phone.location = (CX - 0.25, 0.36, 0.75 + CLEAR)
    sc_phone.rotation_euler = (0, 0, 0.25)

    # Confined dramatic cyan + crimson lighting inside callcenter
    _local_light(scene, "Scam_Blue", "POINT", 120.0, "#2CA8FF", (CX, 0.40, 1.10), size=0.35)
    _local_light(scene, "Scam_Red", "SPOT", 240.0, "#FF1E38", (CX + 1.25, -1.35, 2.15),
                 rot_deg=(-55, 0, 145), size=0.3, shadow=True, spot_deg=65.0)
    return cc_shell, cc_furn, sc_phone


# ====================================================================== hero prop ECU bays
def _build_hero_hand(coll, name, palm_loc, rot_euler=(0, 0, 0), finger_curls=None, scale=1.45):
    """Articulated black 5-finger stickman hand mesh (separate hero hand prop for ECU close-ups)."""
    from stickrig_bpy import FINGERS, HAND_HEX, THUMB
    mb = MeshBuilder()
    hand = LD.toon(HAND_HEX)
    s = scale
    # Palm ellipsoid in local XY/Z (palm lies in XZ plane, fingers point +Z, normal -Y toward screen/cam)
    mb.sphere((0, 0, 0), 1.0, hand, "set", seg=24, scale=(0.036 * s, 0.017 * s, 0.042 * s))
    mb.sphere((0, 0, -0.038 * s), 0.020 * s, hand, "set", seg=16)
    mb.tube([(0, 0, -0.18 * s), (0, 0, -0.038 * s)], 0.019 * s, LD.toon("#2B2A30"), "set", sides=14)
    curls = dict(thumb=0.45, index=0.65, middle=0.75, ring=0.80, pinky=0.85)
    if finger_curls:
        curls.update(finger_curls)
    for fname, yo, l1, l2, r in FINGERS:
        # map finger spread across X (index at -0.022 .. pinky at +0.021)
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
    """Three isolated dark ECU bays at x = -30, -40, -50 for close-up storytelling props."""
    animated = {}

    def bay_box(cx, col_hex):
        mb = MeshBuilder()
        m = LD.toon(col_hex)
        # Back + sides + floor + ceiling (open on -Y for the camera)
        mb.box((cx, 0.65, 1.25), (1.8, 0.08, 1.8), m, "set")
        mb.box((cx - 0.90, 0.0, 1.25), (0.08, 1.4, 1.8), m, "set")
        mb.box((cx + 0.90, 0.0, 1.25), (0.08, 1.4, 1.8), m, "set")
        mb.box((cx, 0.0, 0.35), (1.8, 1.4, 0.08), m, "set")
        mb.box((cx, 0.0, 2.15), (1.8, 1.4, 0.08), m, "set")
        o = _obj(mb, "hero_bay_%d" % int(abs(cx)), coll)
        if hasattr(o, "lineart"):
            o.lineart.usage = "EXCLUDE"
        return o

    # --- Bay 1 (-30): Glowing 3D smartphone showing "INCOMING CALL: 警察?" gripped cleanly on edges
    bay_box(-30.0, "#090C18")
    _local_light(scene, "Hero_Call_Blue", "POINT", 45.0, "#42A8FF", (-30.4, -0.45, 1.55), size=0.25)
    _local_light(scene, "Hero_Call_Red", "POINT", 35.0, "#FF2A40", (-29.6, -0.42, 1.15), size=0.25)
    mb1 = MeshBuilder()
    mb1.box((0, 0, 0), (0.115, 0.014, 0.230), LD.toon("#181A24"), "set")
    mb1.box((-0.059, 0, 0.03), (0.004, 0.005, 0.032), LD.toon("#363B4E"), "set")
    mb1.box((0.059, 0, 0.01), (0.004, 0.005, 0.022), LD.toon("#363B4E"), "set")
    phone_call = _obj(mb1, "hero_phone_call", coll)
    phone_call.location = (-30.0, 0.0, 1.25)
    phone_call.rotation_euler = (math.radians(-6), math.radians(8), math.radians(-5))
    _emissive_card("hero_phone_call_scr", 0.102, 0.210, TX.load_or_make("phone_incoming", tex_dir), 2.3, coll,
                   loc=(0.0, -0.0085, 0.0), parent=phone_call)
    # Articulated black 5-finger hand gripping the outer left/bottom edges without blocking the screen
    _build_hero_hand(coll, "hero_call_hand", palm_loc=(0.042, 0.028, -0.035),
                     rot_euler=(math.radians(8), math.radians(-10), math.radians(86)),
                     finger_curls=dict(thumb=0.35, index=0.60, middle=0.70, ring=0.75, pinky=0.80),
                     scale=1.35).parent = phone_call
    animated["hero_phone_call"] = phone_call

    # --- Bay 2 (-40): Floating 3D ATM card + red warning "खाता फ्रिज!"
    bay_box(-40.0, "#100810")
    _local_light(scene, "Hero_ATM_Red", "POINT", 55.0, "#FF2236", (-39.65, -0.55, 1.50), size=0.3)
    _local_light(scene, "Hero_ATM_Gold", "POINT", 40.0, "#FFD280", (-40.45, -0.55, 1.10), size=0.3)
    _emissive_card("hero_warning_panel", 0.44, 0.245, TX.load_or_make("warning_card", tex_dir), 2.0, coll,
                   loc=(-40.0, 0.14, 1.32))
    mb2 = MeshBuilder()
    mb2.box((0, 0, 0), (0.24, 0.008, 0.15), LD.toon("#1E2C58"), "set")
    mb2.box((-0.06, -0.005, 0.005), (0.035, 0.003, 0.028), LD.toon("#E8C460"), "set")
    atm_card = _obj(mb2, "hero_atm_card", coll)
    atm_card.location = (-40.0, -0.04, 1.15)
    atm_card.rotation_euler = (math.radians(-12), math.radians(-14), math.radians(10))
    _emissive_card("hero_atm_face", 0.232, 0.142, TX.load_or_make("atm_card_face", tex_dir), 1.35, coll,
                   loc=(0.0, -0.005, 0.0), parent=atm_card)
    animated["hero_atm_card"] = atm_card

    # --- Bay 3 (-50): ECU of articulated black fingers dialing 1-1-0 on glowing keypad
    bay_box(-50.0, "#080C16")
    _local_light(scene, "Hero_Dial_Cyan", "POINT", 48.0, "#50D2FF", (-50.35, -0.55, 1.45), size=0.25)
    _local_light(scene, "Hero_Dial_Warm", "POINT", 38.0, "#FFE0B0", (-49.65, -0.45, 1.10), size=0.25)
    mb3 = MeshBuilder()
    mb3.box((0, 0, 0), (0.120, 0.015, 0.240), LD.toon("#181A24"), "set")
    phone_dial = _obj(mb3, "hero_phone_dial", coll)
    phone_dial.location = (-50.0, 0.02, 1.24)
    phone_dial.rotation_euler = (math.radians(-28), math.radians(6), math.radians(-6))
    _emissive_card("hero_phone_dial_scr", 0.106, 0.218, TX.load_or_make("phone_dial110", tex_dir), 2.3, coll,
                   loc=(0.0, -0.0088, 0.0), parent=phone_dial)
    # Left black hand cradling bottom-left edge of phone
    _build_hero_hand(coll, "hero_dial_hold_L", palm_loc=(-0.052, 0.025, -0.055),
                     rot_euler=(math.radians(8), math.radians(12), math.radians(-84)),
                     finger_curls=dict(thumb=0.30, index=0.65, middle=0.72, ring=0.78, pinky=0.82),
                     scale=1.32).parent = phone_dial
    # Right black 5-finger hand with extended index finger poised over the glowing 1-1-0 keypad
    dial_hand = _build_hero_hand(coll, "hero_dial_hand", palm_loc=(-49.94, -0.08, 1.15),
                                 rot_euler=(math.radians(-38), math.radians(-18), math.radians(24)),
                                 finger_curls=dict(thumb=0.55, index=0.14, middle=0.95, ring=1.0, pinky=1.0),
                                 scale=1.35)
    animated["hero_dial_hand"] = dial_hand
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

    # 1. Moody 11 PM 1K Apartment Shell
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
    # baseboards (CLEAR off the wall faces)
    base = LD.toon("#4E392C")
    for a, b in ((X0 + CLEAR + 0.02, door_c - door_w / 2 - CLEAR), (door_c + door_w / 2 + CLEAR, X1 - CLEAR - 0.02)):
        shell.box(((a + b) / 2, Y1 - CLEAR - 0.008, 0.05), (b - a, 0.016, 0.10), base, "set")
    shell.box((X1 - CLEAR - 0.008, (Y0 + Y1) / 2, 0.05), (0.016, Y1 - Y0 - 2 * CLEAR - 0.04, 0.10), base, "set")
    # deep night rug
    shell.box((0.2, 0.55, 0.002 + 0.004), (2.2, 1.6, 0.008), LD.toon("#384A6B"), "set")
    # door (open, swung into the room so the officer can walk in)
    door = LD.toon("#6B4E3B")
    hinge = Vector((door_c - door_w / 2 + CLEAR, Y1 - CLEAR, 0.0))
    Rz = Matrix.Rotation(math.radians(-100), 3, "Z")
    shell.box(hinge + Rz @ Vector((door_w / 2 - 0.02, -0.025, 0)) + Vector((0, 0, door_h / 2)),
              (door_w - 0.04, 0.04, door_h - 0.01), door, "set", rot=Rz)
    # curtains + rod on the front window, inside
    cur = LD.toon("#7E424A")
    shell.tube([(win_c - win_w / 2 - 0.25, Y0 + 0.06, 2.38), (win_c + win_w / 2 + 0.25, Y0 + 0.06, 2.38)],
               0.015, LD.toon("#3A3845"), "set", sides=10)
    for sx in (-1, 1):
        shell.box((win_c + sx * (win_w / 2 + 0.16), Y0 + 0.06, 1.35), (0.26, 0.05, 2.0), cur, "set")
    # wall posters on left wall + back wall (CLEAR off walls, adds rich lived-in 1K detail)
    shell.box((X0 + CLEAR + 0.01, -0.65, 1.65), (0.016, 0.52, 0.68), LD.toon("#2C354A"), "set")
    shell.box((X0 + CLEAR + 0.02, -0.65, 1.65), (0.008, 0.44, 0.60), LD.toon("#B55E4E"), "set")
    shell.box((0.65, Y1 - CLEAR - 0.01, 1.75), (0.48, 0.016, 0.62), LD.toon("#2B3040"), "set")
    shell.box((0.65, Y1 - CLEAR - 0.02, 1.75), (0.40, 0.008, 0.54), LD.toon("#5A7E99"), "set")
    shell_o = _obj(shell, "room_shell", coll)
    S.objects.append(shell_o)

    # 2. Full 3D Fukuoka Night Street + Patrol Car
    ext_o, mo, car, lamps, pflash = _build_fukuoka_street(scene, coll, tex_dir, X0, X1, Y0, Y1, H)
    S.objects.extend([ext_o, mo, car])
    S.animated["patrol_lights"] = lamps
    S.animated["patrol_flash"] = pflash

    # 3. Furniture inside apartment (CC0 .glb if cached, else procedural)
    def furn(role, maker, at, yaw=0.0, height=None, **kw):
        path = LD.glb_path(glb_dir, glb_map.get(role))
        if path:
            o = LD.import_glb(path, role, (at[0], at[1], kw.get("z", 0.0)), math.degrees(yaw), height=height,
                              collection=coll)
            if o is not None:
                print("[set] %s <- %s" % (role, path))
                return o, height
        return maker(coll, at, yaw) if role != "plant" else (maker(coll, at), None)

    d, desk_h = furn("desk", desk, (-1.45, 2.12), math.pi, height=0.75)
    chair(coll, (-1.45, 1.55), math.pi) if not LD.glb_path(glb_dir, glb_map.get("chair")) else \
        furn("chair", chair, (-1.45, 1.55), math.pi, height=0.9)
    # Place tall bookshelf on front-left wall (-2.26, -0.65) so right wall behind police officer stays 100% clear!
    furn("shelf", shelf, (-2.26, -0.65), math.pi / 2, height=1.8)
    # Low futon/bed-sofa along right front corner (height 0.50m, below shoulder/head height)
    bed_mb = MeshBuilder()
    bed_mb.box((2.06, -0.75, 0.16), (0.82, 1.65, 0.32), LD.toon("#4E4239"), "set")
    bed_mb.box((2.06, -0.75, 0.36), (0.76, 1.55, 0.09), LD.toon("#465978"), "set")
    bed_mb.box((2.06, -1.32, 0.45), (0.48, 0.28, 0.10), LD.toon("#D6CFC2"), "set")
    _obj(bed_mb, "futon_bed", coll)

    furn("plant", plant, (-2.15, -1.45), 0.0, height=0.95)
    desk_h = desk_h or 0.75
    if LD.glb_path(glb_dir, glb_map.get("lamp")):
        LD.import_glb(LD.glb_path(glb_dir, glb_map["lamp"]), "lamp", (-1.95, 2.25, desk_h + CLEAR), 200, height=0.45,
                      collection=coll)
    else:
        desk_lamp(coll, (-2.0, 2.2), desk_h)
    wall_clock(coll, -0.2, Y1, 2.05)

    # Props on the desk (origin = grip point)
    top = desk_h + CLEAR
    places = {"phone": ((-1.15, 1.98, top + 0.0045), 0.3), "atm_card": ((-1.35, 1.95, top + 0.0012), -0.4),
              "case_file": ((-1.75, 2.05, top + 0.006), 0.15), "coffee_cup": ((-1.95, 1.92, top), 0.0)}
    for name in props_spec or ("phone", "atm_card", "case_file", "coffee_cup"):
        if name == "scammer_phone":
            continue
        maker = PROP_MAKERS.get(name)
        if maker is None:
            continue
        o = maker(pcoll, name, tex_dir=tex_dir) if name == "phone" else maker(pcoll, name)
        (x, y, z), yaw = places.get(name, ((-1.2, 1.9, top + 0.01), 0.0))
        o.location, o.rotation_euler = (x, y, z), (0, 0, yaw)
        S.props[name] = o

    # 4. Dark Scammer Call-Center Cutaway Set (at x = 30)
    cc_shell, cc_furn, sc_phone = _build_callcenter(scene, coll, pcoll, tex_dir)
    S.props["scammer_phone"] = sc_phone

    # 5. Hero Storytelling Prop ECU Bays (at x = -30, -40, -50)
    hero_anim = _build_hero_bays(scene, coll, tex_dir)
    S.animated.update(hero_anim)

    panes = [Vector((u, Y0 - T / 2, z)) for u, z in window_panes(win_c, win_w, win_z0, win_z1)]
    S.room = Room(X0, X1, Y0, Y1, 0.0, H, margin=WALL_CLEAR,
                  window=dict(center=Vector((win_c, Y0 - T / 2, (win_z0 + win_z1) / 2)), out=Vector((0, -1, 0)),
                              w=win_w, h=win_z1 - win_z0, panes=panes))
    S.rooms = {
        "room": S.room,
        "callcenter": Room(27.7, 32.3, -2.0, 2.0, 0.0, 2.7, margin=0.25),
    }
    # what can block the camera (props are left out: they move with the hands)
    ignore = {shell_o.name, ext_o.name, mo.name, car.name, cc_shell.name, cc_furn.name}
    S.occluders = dict(
        shell=[shell_o],
        exterior=[ext_o, car],
        furniture=[o for o in coll.objects if o.name not in ignore and not o.name.startswith(("hero_", "sign_", "cc_", "patrol_"))],
        callcenter=[cc_shell, cc_furn],
    )
    S.anchors = {
        "desk": (-1.45, 2.12, desk_h), "door": (door_c, Y1, 1.2), "window": (win_c, Y0, 1.4),
        "desk_phone": tuple(S.props["phone"].location) if "phone" in S.props else (-1.15, 1.98, top),
        "patrol_car": (2.4, -5.6, 0.9), "street_center": (0.0, -5.4, 1.8),
        "scammer_desk": (30.0, 0.35, 1.25),
        "hero_call": (-30.0, 0.0, 1.25), "hero_atm": (-40.0, 0.0, 1.25), "hero_dial": (-50.0, 0.0, 1.25),
    }
    return S
