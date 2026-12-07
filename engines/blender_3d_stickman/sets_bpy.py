"""Sets and props, built from code (closed solids, CLEAR gaps between touching parts: nothing coplanar, so no
z-fighting).  If a CC0 .glb of the same role is cached in MyDrive/claude_video_shorts_media/_shared_assets/glb/ it
replaces the procedural piece (auto toon-shaded by lookdev_bpy.import_glb).

    S = build("fukuoka_room", scene, glb_dir, glb_map)
    S.room (camera_director_bpy.Room), S.props {name: obj}, S.anchors {name: (x, y, z)}, S.spawn_ok(xy)

Room "fukuoka_room": a small Fukuoka apartment at night, 5.0 x 4.4 x 2.7 m.  Front wall (y = -1.8) has the big
window the drone flies through; back wall has the door (x = 1.6) and a wall clock at 11:00; left wall a side window.
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

import lookdev_bpy as LD
from camera_director_bpy import WALL_CLEAR, Room
from stickrig_bpy import CLEAR, MeshBuilder

GLB_DEFAULTS = {          # role -> Poly Haven CC0 asset id (tools/fetch_cc0_glb.py caches these)
    "desk": "metal_office_desk", "chair": "WoodenChair_01", "shelf": "wooden_bookshelf_worn",
    "plant": "potted_plant_01", "lamp": "desk_lamp_arm_01", "cabinet": "drawer_cabinet",
}


class SetInfo:
    def __init__(self):
        self.room, self.props, self.anchors, self.objects = None, {}, {}, []
        self.occluders = {}         # {"shell": [...], "furniture": [...], "exterior": [...]} for the camera BVH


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
    top, leg = LD.toon("#C9A27E"), LD.toon("#6E6A78")
    mb.box((0, 0, h - 0.02), (w, d, 0.04), top, "set")
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.box((sx * (w / 2 - 0.06), sy * (d / 2 - 0.06), (h - 0.04 - CLEAR) / 2), (0.05, 0.05, h - 0.04 - CLEAR),
                   leg, "set")
    mb.box((w / 2 - 0.25, 0, h - 0.04 - CLEAR - 0.09), (0.42, d - 0.16, 0.16), top, "set")   # drawer block
    o = _obj(mb, "desk", coll)
    o.location, o.rotation_euler = (at[0], at[1], 0.0), (0, 0, yaw)
    return o, h


def chair(coll, at, yaw=0.0):
    mb = MeshBuilder()
    seat, leg = LD.toon("#E8B8A0"), LD.toon("#6E6A78")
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
    wood = LD.toon("#B98E6A")
    W, D, H = 0.9, 0.32, 1.8
    for sx in (-1, 1):
        mb.box((sx * (W / 2 - 0.015), 0, H / 2), (0.03, D, H), wood, "set")
    for k in range(5):
        mb.box((0, 0, 0.02 + k * (H - 0.04) / 4), (W - 0.06 - 2 * CLEAR, D, 0.03), wood, "set")
    rng = np.random.RandomState(3)
    pal = ["#E89A8C", "#8CB8E8", "#F2D08C", "#A8D8C0", "#C7A8E8", "#F2B6A0"]
    for k in range(4):
        z0 = 0.035 + k * (H - 0.04) / 4 + CLEAR                     # on the board, CLEAR above it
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
    mb.lathe([(0.0, 0.0), (0.13, 0.0), (0.16, 0.34), (0.15, 0.36), (0.0, 0.36)], LD.toon("#E0A58A"), "set")
    leaf = LD.toon("#8CC9A0")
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
    metal = LD.toon("#F2C9A0")
    mb.lathe([(0.0, 0.0), (0.08, 0.0), (0.08, 0.02), (0.0, 0.02)], metal, "set")
    mb.tube([(0, 0, 0.015), (0.03, 0.05, 0.3), (0.1, 0.1, 0.42)], 0.012, metal, "set", sides=12)
    mb.lathe([(0.0, 0.0), (0.11, 0.0), (0.05, 0.12), (0.0, 0.12)], metal, "set", centre=(0.12, 0.12, 0.32))
    mb.sphere((0.12, 0.12, 0.34), 0.03, LD.emission_material("lamp_bulb", "#FFE3B0", 3.0), "set", seg=16)
    o = _obj(mb, "desk_lamp", coll)
    o.location = (at[0], at[1], z + CLEAR)
    return o


def wall_clock(coll, at, y_wall, z=2.0):
    """Clock on the back wall showing 11:00 (the story starts 'raati 11 baje')."""
    mb = MeshBuilder()
    R = Matrix.Rotation(-math.pi / 2, 3, "X")                         # lathe axis Z -> +Y... facing -Y
    face, ink = LD.toon("#FFF7EA"), LD.toon("#2B2A30")
    y = y_wall - CLEAR - 0.02
    mb.lathe([(0.0, -0.02), (0.2, -0.02), (0.22, 0.0), (0.2, 0.02), (0.0, 0.02)], LD.toon("#E89A8C"), "set",
             centre=(0, y, 0), rot=R)
    mb.lathe([(0.0, -0.002), (0.17, -0.002), (0.17, 0.002), (0.0, 0.002)], face, "set",
             centre=(0, y - 0.02 - CLEAR - 0.002, 0), rot=R)
    yh = y - 0.02 - 2 * CLEAR - 0.008
    for ang, L, w in ((math.radians(90 + 30), 0.09, 0.012), (math.radians(90), 0.13, 0.008)):   # 11 and 12
        c = Vector((math.cos(ang) * L / 2, yh, math.sin(ang) * L / 2))
        mb.box(c, (L, 0.006, w), ink, "set", rot=Matrix.Rotation(ang, 3, "Y").transposed())
    o = _obj(mb, "wall_clock", coll)
    o.location = (at, 0.0, z)
    return o


# ====================================================================== props (origin = grip point; handle along local X)
def prop_phone(coll, name="phone"):
    mb = MeshBuilder()
    mb.box((0, 0, 0), (0.072, 0.150, 0.009), LD.toon("#1D1C22"), "set")
    mb.box((0, 0, 0.0045 + CLEAR * 0.4 + 0.0008), (0.064, 0.138, 0.0016),
           LD.emission_material("phone_screen", "#9FD8FF", 1.6), "set")
    return _obj(mb, name, coll)


def prop_card(coll, name="atm_card"):
    mb = MeshBuilder()
    mb.box((0, 0, 0), (0.054, 0.086, 0.0024), LD.toon("#F2D08C"), "set")
    mb.box((0.0, -0.022, 0.0012 + CLEAR * 0.4 + 0.0005), (0.012, 0.016, 0.001), LD.toon("#C9A24F"), "set")
    return _obj(mb, name, coll)


def prop_file(coll, name="case_file"):
    mb = MeshBuilder()
    mb.box((0, 0, 0), (0.23, 0.31, 0.012), LD.toon("#E9D6A6"), "set")
    mb.box((0.0, 0.0, 0.006 + CLEAR * 0.4 + 0.0008), (0.17, 0.05, 0.0016), LD.toon("#C8272D"), "set")
    return _obj(mb, name, coll)


def prop_cup(coll, name="coffee_cup"):
    mb = MeshBuilder()
    mug = LD.toon("#F2B6A0")
    mb.lathe([(0.0, 0.0), (0.035, 0.0), (0.04, 0.095), (0.034, 0.095), (0.03, 0.012), (0.0, 0.012)], mug, "set")
    mb.tube([(0.035, 0, 0.075), (0.062, 0, 0.07), (0.064, 0, 0.035), (0.038, 0, 0.025)], 0.008, mug, "set", sides=10)
    return _obj(mb, name, coll)


PROP_MAKERS = {"phone": prop_phone, "atm_card": prop_card, "case_file": prop_file, "coffee_cup": prop_cup}
GRIP_OFFSET = {  # socket-space offset (prop handle across the palm, long side along the fingers)
    "phone": Matrix.Translation((0, 0.0, -0.022)),
    "atm_card": Matrix.Translation((0, 0.01, -0.024)),
    "case_file": Matrix.Translation((0.0, 0.10, -0.026)) @ Matrix.Rotation(math.pi / 2, 4, "Y"),
}


# ====================================================================== the Fukuoka room
def build(set_name, scene, glb_dir=None, glb_map=None, props_spec=None):
    S = SetInfo()
    glb_map = dict(GLB_DEFAULTS, **(glb_map or {}))
    coll = _coll(scene, "Set")
    pcoll = _coll(scene, "Props")
    X0, X1, Y0, Y1, H, T = -2.5, 2.5, -1.8, 2.6, 2.7, 0.12
    win_c, win_w, win_z0, win_z1 = -0.6, 1.4, 0.8, 2.0
    door_c, door_w, door_h = 1.6, 0.9, 2.1
    side_c, side_w, side_z0, side_z1 = 0.6, 1.2, 0.9, 1.9

    shell = MeshBuilder()
    wall = LD.toon("#EFE3D3")
    floor = LD.toon("#D9B99B")
    shell.box((0, (Y0 + Y1) / 2, -0.03), (X1 - X0 + 2 * T, Y1 - Y0 + 2 * T, 0.06), floor, "set")
    shell.box((0, (Y0 + Y1) / 2, H + 0.04), (X1 - X0 + 2 * T, Y1 - Y0 + 2 * T, 0.08), LD.toon("#F5EFE6"), "set")
    wall_x(shell, wall, Y0 - T, Y0, X0 - T, X1 + T, 0.0, H, [(win_c, win_w, win_z0, win_z1)])
    wall_x(shell, wall, Y1, Y1 + T, X0 - T, X1 + T, 0.0, H, [(door_c, door_w, 0.0, door_h)])
    wall_y(shell, LD.toon("#E8DCCB"), X0 - T, X0, Y0, Y1, 0.0, H, [(side_c, side_w, side_z0, side_z1)])
    wall_y(shell, LD.toon("#E8DCCB"), X1, X1 + T, Y0, Y1, 0.0, H)
    frame = LD.toon("#FFFFFF")
    window_frame(shell, frame, Y0 - T / 2, "x", win_c, win_w, win_z0, win_z1, T + 0.04)
    # baseboards (CLEAR off the wall faces)
    base = LD.toon("#C9A27E")
    for a, b in ((X0 + CLEAR + 0.02, door_c - door_w / 2 - CLEAR), (door_c + door_w / 2 + CLEAR, X1 - CLEAR - 0.02)):
        shell.box(((a + b) / 2, Y1 - CLEAR - 0.008, 0.05), (b - a, 0.016, 0.10), base, "set")   # not across the door
    shell.box((X1 - CLEAR - 0.008, (Y0 + Y1) / 2, 0.05), (0.016, Y1 - Y0 - 2 * CLEAR - 0.04, 0.10), base, "set")
    # rug
    shell.box((0.2, 0.55, 0.002 + 0.004), (2.2, 1.6, 0.008), LD.toon("#B8C8E8"), "set")
    # door (open, swung into the room so the officer can walk in)
    door = LD.toon("#B98E6A")
    hinge = Vector((door_c - door_w / 2 + CLEAR, Y1 - CLEAR, 0.0))
    Rz = Matrix.Rotation(math.radians(-100), 3, "Z")
    shell.box(hinge + Rz @ Vector((door_w / 2 - 0.02, -0.025, 0)) + Vector((0, 0, door_h / 2)),
              (door_w - 0.04, 0.04, door_h - 0.01), door, "set", rot=Rz)
    # curtains on the front window, inside
    cur = LD.toon("#E89A8C")
    for sx in (-1, 1):
        shell.box((win_c + sx * (win_w / 2 + 0.16), Y0 + 0.06, 1.35), (0.26, 0.05, 2.0), cur, "set")
    shell_o = _obj(shell, "room_shell", coll)
    S.objects.append(shell_o)

    # exterior: ground, road, Fukuoka-ish blocks with lit windows, a tower, street lamps, moon
    ext = MeshBuilder()
    ground, road = LD.toon("#9A93AE"), LD.toon("#6F6984")
    lit = LD.emission_material("window_lit", "#FFD99A", 1.5)
    ext.box((0, 0, -0.07), (160, 160, 0.1), ground, "set")
    ext.box((0, -5.0, -0.017), (160, 3.6, 0.006), road, "set")
    rng = np.random.RandomState(11)
    pal = ["#C7B8E0", "#B8D0E8", "#E8C8B8", "#D8D0C0", "#B8D8C8", "#E0B8C8"]
    for row_y, depth in ((-9.0, 5.0), (-17.0, 6.0), (-27.0, 8.0)):
        x = -40.0
        while x < 40.0:
            w = rng.uniform(4.0, 8.0)
            h = rng.uniform(5.0, 16.0) * (1.0 + 0.4 * (row_y < -15))
            cx = x + w / 2
            ext.box((cx, row_y - depth / 2, h / 2), (w - 0.4, depth, h), LD.toon(pal[rng.randint(len(pal))]), "set")
            for fz in np.arange(1.2, h - 0.8, 1.6):
                for fx in np.arange(cx - w / 2 + 0.9, cx + w / 2 - 0.8, 1.3):
                    if rng.rand() < 0.55:
                        ext.box((fx, row_y + CLEAR + 0.02, fz), (0.6, 0.04, 0.7), lit, "set")
            x += w
    tower = LD.toon("#B8D0E8")
    ext.box((14.0, -70.0, 40.0), (5.0, 5.0, 80.0), tower, "set")
    ext.box((14.0, -70.0, 82.0), (2.2, 2.2, 4.0), LD.toon("#E8C8B8"), "set")
    for lx in (-8.0, -2.0, 4.0, 10.0):
        ext.tube([(lx, -3.0, 0.0), (lx, -3.0, 3.2), (lx + 0.5, -3.2, 3.5)], 0.06, LD.toon("#4A4660"), "set", sides=10)
        ext.sphere((lx + 0.6, -3.25, 3.45), 0.18, LD.emission_material("street_lamp", "#FFF0C8", 2.0), "set", seg=16)
    ext_o = _obj(ext, "exterior", coll)
    S.objects.append(ext_o)
    moon = MeshBuilder()
    moon.sphere((-40.0, -150.0, 60.0), 6.0, LD.emission_material("moon", "#FFF3D6", 1.4), "set", seg=32)
    mo = _obj(moon, "moon", coll)
    mo.lineart.usage = "EXCLUDE"

    # furniture (CC0 .glb if cached, else procedural)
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
    furn("shelf", shelf, (2.25, 0.9), -math.pi / 2, height=1.8)
    furn("plant", plant, (-2.15, -1.45), 0.0, height=0.95)
    desk_h = desk_h or 0.75
    if LD.glb_path(glb_dir, glb_map.get("lamp")):
        LD.import_glb(LD.glb_path(glb_dir, glb_map["lamp"]), "lamp", (-1.95, 2.25, desk_h + CLEAR), 200, height=0.45,
                      collection=coll)
    else:
        desk_lamp(coll, (-2.0, 2.2), desk_h)
    wall_clock(coll, -0.2, Y1, 2.05)

    # props on the desk (origin = grip point)
    top = desk_h + CLEAR
    places = {"phone": ((-1.15, 1.98, top + 0.0045), 0.3), "atm_card": ((-1.35, 1.95, top + 0.0012), -0.4),
              "case_file": ((-1.75, 2.05, top + 0.006), 0.15), "coffee_cup": ((-1.95, 1.92, top), 0.0)}
    for name in props_spec or ("phone", "atm_card", "case_file", "coffee_cup"):
        maker = PROP_MAKERS.get(name)
        if maker is None:
            continue
        o = maker(pcoll, name)
        (x, y, z), yaw = places.get(name, ((-1.2, 1.9, top + 0.01), 0.0))
        o.location, o.rotation_euler = (x, y, z), (0, 0, yaw)
        S.props[name] = o

    panes = [Vector((u, Y0 - T / 2, z)) for u, z in window_panes(win_c, win_w, win_z0, win_z1)]
    S.room = Room(X0, X1, Y0, Y1, 0.0, H, margin=WALL_CLEAR,
                  window=dict(center=Vector((win_c, Y0 - T / 2, (win_z0 + win_z1) / 2)), out=Vector((0, -1, 0)),
                              w=win_w, h=win_z1 - win_z0, panes=panes))
    # what can block the camera (props are left out: they move with the hands)
    S.occluders = dict(shell=[shell_o], exterior=[ext_o],
                       furniture=[o for o in coll.objects if o.name not in (shell_o.name, ext_o.name, mo.name)])
    S.anchors = {"desk": (-1.45, 2.12, desk_h), "door": (door_c, Y1, 1.2), "window": (win_c, Y0, 1.4),
                 "desk_phone": tuple(S.props["phone"].location) if "phone" in S.props else (-1.15, 1.98, top)}
    return S
