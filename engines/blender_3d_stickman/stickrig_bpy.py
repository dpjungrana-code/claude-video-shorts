"""@Dp Jung 3D stickman rig (Blender 4.2 LTS bpy; pure-data API, no viewport needed, runs with `blender -b`).

Look: off-white round head (#F5EFE6, 48 x 32 segments) with a 2D face (face_atlas: 12 expressions, 3 blink states,
6 visemes, moving pupils) composited in the head shader -- no decal geometry, so nothing can z-fight; matte pastel
outfit (32-segment lathe); slim dark stick limbs; black 5-finger hands (2 bones per finger) with IK arms + legs.

Geometry is one mesh per character, rigidly skinned (each part 100 % to one bone) to an armature that faces -Y.
Every stacked surface (glasses, cap, belt, collar, badge) sits CLEAR metres off the surface it hugs.

    ch = Character("man", preset="nepali_man", location=(-0.9, 1.0), yaw_deg=0)
    ch.hand("R", frame, (x, y, z))          # IK wrist target, armature space (x: character's left, -y: front)
    ch.curl("R", frame, 0.85)               # finger curl 0..1 (grip)
    ch.attach(prop_obj, "R", f_on, f_off)   # prop snaps into the palm grip socket (Child Of)
    ch.set_expression(f0, f1, "shocked"); ch.lipsync(frames -> viseme); ch.bake(...)

Presets: civilian, student, detective (glasses), japanese_police (navy uniform, cap with gold badge, belt).
"""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

import face_atlas as FA
import lookdev_bpy as LD

SEG = 32                  # radial segments of every round part (head: 48 x 32)
CLEAR = 0.004             # clearance between a hugging part and the surface under it (no z-fighting)

HEAD_HEX = "#F5EFE6"
LIMB_HEX = "#2B2A30"
HAND_HEX = "#141317"
INK_HEX = "#1B1820"

PRESETS = {
    "civilian":        dict(outfit="#9EC5E8", shoe="#3A3540", collar="#7FA6CC"),
    "student":         dict(outfit="#A8D8C0", shoe="#3A3540", collar="#86BBA2", backpack="#F2C28C"),
    "detective":       dict(outfit="#D9C3A5", shoe="#3A3036", collar="#BFA582", glasses=True, belt="#6B5847"),
    "nepali_man":      dict(outfit="#D8A234", shoe="#2A2628", collar="#E8C268", pants="#24314A", belt="#2A2420",
                            glasses=True, hair="short_male", hair_color="#1F1A18", scale=1.0),
    "nepali_woman":    dict(outfit="#7B4B94", shoe="#3A2D36", collar="#9564AE", inner_shirt="#EFE6DA",
                            skirt="#3F6BA8", hair="shoulder_female", hair_color="#5B3A29", scale=0.96),
    "japanese_police": dict(outfit="#2B3B5E", shoe="#1C1D24", collar="#F0F3F8", tie="#1B2234", cap="police",
                            badge=True, belt="#1C1E26", radio=True, pants="#222E4A", scale=1.03),
    "prosecutor":      dict(outfit="#252936", shoe="#18181E", collar="#F2F4F8", inner_shirt="#F2F4F8",
                            tie="#B8242C", glasses=True, badge=True, pants="#212430",
                            hair="short_male", hair_color="#23242C", scale=1.02),
}

FINGERS = (  # name, y offset at the knuckle row, proximal length, distal length, radius
    ("index", -0.022, 0.034, 0.029, 0.0085),
    ("middle", -0.0075, 0.037, 0.031, 0.0088),
    ("ring", 0.0075, 0.034, 0.028, 0.0085),
    ("pinky", 0.021, 0.027, 0.022, 0.0078),
)
THUMB = ("thumb", 0.026, 0.024, 0.0095)
FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")


def smoothstep(u):
    u = min(1.0, max(0.0, u))
    return u * u * u * (u * (u * 6 - 15) + 10)


# ====================================================================== keyframes
class Keys:
    """Collect keyframes, then write them sorted, one F-Curve per (data path, index)."""

    def __init__(self, id_data, action_name):
        self.id = id_data
        self.name = action_name
        self.k = {}

    def add(self, path, index, frame, value, interp="BEZIER"):
        self.k.setdefault((path, index), {})[int(round(frame))] = (float(value), interp)

    def vec(self, path, frame, values, interp="BEZIER"):
        for i, v in enumerate(values):
            self.add(path, i, frame, v, interp)

    def flush(self):
        if not self.k:
            return None
        ad = self.id.animation_data or self.id.animation_data_create()
        act = ad.action
        if act is None:
            act = bpy.data.actions.new(self.name)
            ad.action = act
        for (path, idx), kd in self.k.items():
            fc = act.fcurves.find(path, index=idx) or act.fcurves.new(path, index=idx)
            for f in sorted(kd):
                v, interp = kd[f]
                kp = fc.keyframe_points.insert(f, v, options={"FAST"})
                kp.interpolation = interp
            fc.update()
        self.k = {}
        return act


def fcurve_value(id_data, path, index, frame, default=0.0):
    ad = id_data.animation_data
    if ad is None or ad.action is None:
        return default
    fc = ad.action.fcurves.find(path, index=index)
    return fc.evaluate(frame) if fc else default


# ====================================================================== mesh builder
class MeshBuilder:
    """Accumulates parts (verts in armature rest space), each with a material slot and a bone (vertex group)."""

    def __init__(self):
        self.V, self.F, self.FM, self.SM, self.VG = [], [], [], [], []
        self.mats = []

    def mat(self, m):
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def _add(self, verts, faces, mat, group, smooth=True):
        base = len(self.V)
        self.V += [tuple(v) for v in verts]
        self.VG += [group] * len(verts)
        mi = self.mat(mat)
        for f in faces:
            self.F.append(tuple(base + i for i in f))
            self.FM.append(mi)
            self.SM.append(smooth)
        return base, len(verts)

    # --- surface of revolution around local Z; profile = [(r, z), ...] bottom -> top; r == 0 makes a pole
    def lathe(self, prof, mat, group, centre=(0, 0, 0), seg=SEG, scale=(1, 1, 1), rot=None, smooth=True):
        c = Vector(centre)
        R = rot or Matrix.Identity(3)
        verts, faces, rings = [], [], []
        for r, z in prof:
            if r <= 1e-9:
                rings.append([len(verts)])
                verts.append(Vector((0, 0, z)))
            else:
                ring = []
                for j in range(seg):
                    a = 2 * math.pi * j / seg
                    ring.append(len(verts))
                    verts.append(Vector((r * math.cos(a), r * math.sin(a), z)))
                rings.append(ring)
        for lo, hi in zip(rings[:-1], rings[1:]):
            if len(lo) == 1 and len(hi) > 1:                          # bottom pole
                for j in range(seg):
                    faces.append((lo[0], hi[(j + 1) % seg], hi[j]))
            elif len(hi) == 1 and len(lo) > 1:                        # top pole
                for j in range(seg):
                    faces.append((lo[j], lo[(j + 1) % seg], hi[0]))
            elif len(lo) > 1 and len(hi) > 1:
                for j in range(seg):
                    faces.append((lo[j], lo[(j + 1) % seg], hi[(j + 1) % seg], hi[j]))
        sx, sy, sz = scale
        verts = [c + R @ Vector((v.x * sx, v.y * sy, v.z * sz)) for v in verts]
        return self._add(verts, faces, mat, group, smooth)

    def sphere(self, centre, r, mat, group, seg=SEG, rings=None, scale=(1, 1, 1), rot=None):
        rings = rings or max(16, seg // 2)
        prof = [(r * math.cos(t), r * math.sin(t)) for t in np.linspace(-math.pi / 2, math.pi / 2, rings + 1)]
        prof[0], prof[-1] = (0.0, -r), (0.0, r)
        return self.lathe(prof, mat, group, centre, seg, scale, rot)

    # --- tube along a polyline (parallel-transport frames); r scalar or per point
    def tube(self, pts, r, mat, group, sides=16, closed=False, caps=True):
        P = [Vector(p) for p in pts]
        n = len(P)
        rs = [r] * n if isinstance(r, (int, float)) else list(r)
        T = []
        for k in range(n):
            if closed:
                t = P[(k + 1) % n] - P[(k - 1) % n]
            else:
                t = P[min(k + 1, n - 1)] - P[max(k - 1, 0)]
            T.append(t.normalized())
        ref = Vector((0, 0, 1)) if abs(T[0].z) < 0.9 else Vector((1, 0, 0))
        N = [(ref - T[0] * ref.dot(T[0])).normalized()]
        for k in range(1, n):
            q = T[k - 1].rotation_difference(T[k])
            v = q @ N[-1]
            N.append((v - T[k] * v.dot(T[k])).normalized())
        verts, faces = [], []
        for k in range(n):
            B = T[k].cross(N[k])
            for j in range(sides):
                a = 2 * math.pi * j / sides
                verts.append(P[k] + rs[k] * (math.cos(a) * N[k] + math.sin(a) * B))
        rng = n if closed else n - 1
        for k in range(rng):
            k2 = (k + 1) % n
            for j in range(sides):
                j2 = (j + 1) % sides
                faces.append((k * sides + j, k * sides + j2, k2 * sides + j2, k2 * sides + j))
        if caps and not closed:
            c0 = len(verts)
            verts.append(P[0])
            c1 = len(verts)
            verts.append(P[-1])
            last = (n - 1) * sides
            for j in range(sides):
                j2 = (j + 1) % sides
                faces.append((c0, j2, j))
                faces.append((c1, last + j, last + j2))
        return self._add(verts, faces, mat, group, True)

    def box(self, centre, size, mat, group, rot=None):
        c = Vector(centre)
        R = rot or Matrix.Identity(3)
        hx, hy, hz = (s / 2 for s in size)
        vs = [c + R @ Vector((sx * hx, sy * hy, sz * hz))
              for sx, sy, sz in ((-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
                                 (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))]
        faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        return self._add(vs, faces, mat, group, smooth=False)

    def build(self, name, collection, uv_fn=None):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.V, [], self.F)
        for m in self.mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.FM)
        me.polygons.foreach_set("use_smooth", self.SM)
        me.validate(clean_customdata=False)
        if uv_fn is not None:                                         # per-vertex UV maps
            nl = len(me.loops)
            vi = np.empty(nl, np.int32)
            me.loops.foreach_get("vertex_index", vi)
            for uv_name, per_vertex in uv_fn(np.asarray(self.V, np.float32)).items():
                layer = me.uv_layers.new(name=uv_name)
                layer.data.foreach_set("uv", per_vertex[vi].astype(np.float32).ravel())
        me.update()
        obj = bpy.data.objects.new(name, me)
        collection.objects.link(obj)
        groups = {}
        for i, g in enumerate(self.VG):
            groups.setdefault(g, []).append(i)
        for g, idx in groups.items():
            obj.vertex_groups.new(name=g).add(idx, 1.0, "REPLACE")
        return obj


# ====================================================================== skeleton
def _sk(s):
    """Rest joint positions (armature space, metres, facing -Y; +X is the character's LEFT)."""
    P = lambda x, y, z: Vector((x * s, y * s, z * s))  # noqa: E731
    j = dict(
        head_c=P(0, 0, 1.42), R=0.26 * s,
        hips=P(0, 0, 0.73), spine=P(0, 0, 0.86), neck=P(0, 0, 1.10), head=P(0, 0, 1.19), top=P(0, 0, 1.60),
        torso_z=(0.70 * s, 1.17 * s), torso_r=(0.145 * s, 0.160 * s), torso_y=0.82,
    )
    for S, x in (("L", 1), ("R", -1)):
        j["sh." + S] = P(x * 0.165, 0.0, 1.075)
        j["el." + S] = P(x * 0.215, 0.035, 0.830)
        j["wr." + S] = P(x * 0.245, 0.0, 0.600)
        j["ht." + S] = P(x * 0.250, 0.0, 0.535)       # hand tip = knuckle row
        j["hp." + S] = P(x * 0.075, 0.0, 0.730)
        j["kn." + S] = P(x * 0.080, -0.030, 0.400)
        j["an." + S] = P(x * 0.085, 0.0, 0.075)
        j["to." + S] = P(x * 0.085, -0.100, 0.030)
    return j


def side_sign(S):
    return 1.0 if S == "L" else -1.0


def torso_radius(j, z):
    """Torso (lathe) radius at height z (x radius; y radius = x * torso_y)."""
    z0, z1 = j["torso_z"]
    t = (z - (z0 + z1) / 2) / ((z1 - z0) / 2)
    if abs(t) >= 1:
        return 0.0
    rb, rt = j["torso_r"]
    return (rb + (rt - rb) * (t + 1) / 2) * (1 - abs(t) ** 4) ** 0.25


def _hand_frame(j, S):
    """(palm normal, across-palm, down-the-hand) unit vectors of side S at rest."""
    sg = side_sign(S)
    n = Vector((-sg, 0, 0))                                 # palm faces the body
    d = (j["ht." + S] - j["wr." + S]).normalized()
    n = (n - d * n.dot(d)).normalized()
    a = d.cross(n)
    return n, a, d


def _finger_chain(j, S, s):
    """[(bone, head, tail, radius, parent)] for the five fingers of side S."""
    sg = side_sign(S)
    n, a, d = _hand_frame(j, S)
    out = []
    for name, yo, l1, l2, r in FINGERS:
        base = j["ht." + S] + Vector((0, yo * s, 0))
        dirv = (d + Vector((0, yo * 0.8, 0))).normalized()
        k = base + dirv * l1 * s
        t = k + dirv * l2 * s
        out.append(("%s_1.%s" % (name, S), base, k, r * s, "hand." + S))
        out.append(("%s_2.%s" % (name, S), k, t, r * s * 0.95, "%s_1.%s" % (name, S)))
    name, l1, l2, r = THUMB
    base = j["wr." + S] + Vector((-sg * 0.012 * s, -0.028 * s, -0.022 * s))
    dirv = Vector((-sg * 0.25, -0.55, -0.80)).normalized()
    k = base + dirv * l1 * s
    t = k + dirv * l2 * s
    out.append(("thumb_1.%s" % S, base, k, r * s, "hand." + S))
    out.append(("thumb_2.%s" % S, k, t, r * s * 0.95, "thumb_1.%s" % S))
    return out


def _grip_socket(j, S, s):
    n, a, d = _hand_frame(j, S)
    mid = (j["wr." + S] + j["ht." + S]) / 2
    h = mid + n * 0.032 * s + d * 0.045 * s
    return h, h + d * 0.05 * s, n


# ====================================================================== armature
def build_armature(name, j, s, collection):
    data = bpy.data.armatures.new(name + "_rig")
    arm = bpy.data.objects.new(name + "_rig", data)
    collection.objects.link(arm)
    data.display_type = "STICK"
    vl = bpy.context.view_layer
    for o in vl.objects:
        o.select_set(False)
    vl.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    E = data.edit_bones
    front = Vector((0, -1, 0))

    def bone(n, h, t, parent=None, roll_to=front, connect=False):
        b = E.new(n)
        b.head, b.tail = Vector(h), Vector(t)
        b.align_roll(Vector(roll_to))
        if parent:
            b.parent = E[parent]
            b.use_connect = connect
        return b

    bone("hips", j["hips"], j["spine"])
    bone("spine", j["spine"], j["neck"], "hips", connect=True)
    bone("neck", j["neck"], j["head"], "spine", connect=True)
    bone("head", j["head"], j["top"], "neck", connect=True)
    for S in ("L", "R"):
        n, a, d = _hand_frame(j, S)
        bone("upper_arm." + S, j["sh." + S], j["el." + S], "spine")
        bone("forearm." + S, j["el." + S], j["wr." + S], "upper_arm." + S, connect=True)
        bone("hand." + S, j["wr." + S], j["ht." + S], "forearm." + S, roll_to=n, connect=True)
        for bn, h, t, r, par in _finger_chain(j, S, s):
            bone(bn, h, t, par, roll_to=n, connect=bn.endswith("_2." + S))
        gh, gt, gn = _grip_socket(j, S, s)
        bone("grip." + S, gh, gt, "hand." + S, roll_to=gn)
        bone("hand_ik." + S, j["wr." + S], j["ht." + S], None, roll_to=n)
        bone("thigh." + S, j["hp." + S], j["kn." + S], "hips")
        bone("shin." + S, j["kn." + S], j["an." + S], "thigh." + S, connect=True)
        bone("foot." + S, j["an." + S], j["to." + S], "shin." + S, roll_to=(0, 0, 1), connect=True)
        bone("foot_ik." + S, j["an." + S], j["to." + S], None, roll_to=(0, 0, 1))
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in arm.pose.bones:
        pb.rotation_mode = "XYZ"
    for S in ("L", "R"):
        ik = arm.pose.bones["forearm." + S].constraints.new("IK")
        ik.target, ik.subtarget, ik.chain_count = arm, "hand_ik." + S, 2
        ik = arm.pose.bones["shin." + S].constraints.new("IK")
        ik.target, ik.subtarget, ik.chain_count = arm, "foot_ik." + S, 2
        cr = arm.pose.bones["foot." + S].constraints.new("COPY_ROTATION")   # feet stay flat on the floor
        cr.target, cr.subtarget = arm, "foot_ik." + S
    return arm


# ====================================================================== head / face shader
_ATLAS = {}


def face_images():
    """The three face atlases as packed Non-Color images (built once, shared by every character)."""
    if _ATLAS and all(i.name in bpy.data.images for i in _ATLAS.values()):
        return _ATLAS
    for k, arr in FA.build_atlases().items():
        h, w = arr.shape[:2]
        img = bpy.data.images.new("face_" + k, w, h, alpha=True)
        img.colorspace_settings.name = "Non-Color"
        img.pixels.foreach_set(arr.ravel())
        img.update()
        img.pack()
        _ATLAS[k] = img
    return _ATLAS


class _NB:
    """Tiny node-graph builder."""

    def __init__(self, nt):
        self.nt, self.N, self.L = nt, nt.nodes, nt.links
        self.x = -2400

    def node(self, typ, **props):
        n = self.N.new(typ)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (self.x, 0)
        self.x += 30
        return n

    def link(self, a, b):
        self.L.new(a, b)

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = float(v)
            else:
                self.link(v, n.inputs[i])
        return n.outputs[0]

    def value(self, name, v=0.0):
        n = self.node("ShaderNodeValue")
        n.name = n.label = name
        n.outputs[0].default_value = v
        return n.outputs[0]

    def mix(self, a_col, b_rgba, fac):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type="MIX")
        self.link(fac, LD.sock(n.inputs, "Factor", "VALUE"))
        if isinstance(a_col, tuple):
            LD.sock(n.inputs, "A", "RGBA").default_value = a_col
        else:
            self.link(a_col, LD.sock(n.inputs, "A", "RGBA"))
        LD.sock(n.inputs, "B", "RGBA").default_value = b_rgba
        return LD.sock(n.outputs, "Result", "RGBA")


def head_material(name, head_hex=HEAD_HEX, silhouette=False):
    """Toon head material with the face composited into the albedo:
    base -> eye white -> pupils (masked by the white) -> catch-light -> blush -> eye ink -> mouth interior -> teeth
    -> mouth ink.  Keyframed Value nodes: eyes_idx, pupil_idx, mouth_idx, look_u, look_v (cell units)."""
    imgs = face_images()
    mat = LD.toon_material(name, head_hex)
    nb = _NB(mat.node_tree)
    uvn = nb.node("ShaderNodeUVMap", uv_map="FaceUV")
    sep = nb.node("ShaderNodeSeparateXYZ")
    nb.link(uvn.outputs["UV"], sep.inputs["Vector"])
    U, V = sep.outputs["X"], sep.outputs["Y"]
    mk = nb.node("ShaderNodeUVMap", uv_map="FaceMask")
    msep = nb.node("ShaderNodeSeparateXYZ")
    nb.link(mk.outputs["UV"], msep.inputs["Vector"])
    front = nb.math("GREATER_THAN", msep.outputs["X"], 0.12)

    def layer(key, idx_name, off_u=None, off_v=None):
        (u0, v0, u1, v1), (cols, rows) = FA.LAYERS[key]
        idx = nb.value(idx_name)
        cu = nb.math("MULTIPLY_ADD", U, 1.0 / (u1 - u0), -u0 / (u1 - u0), clamp=off_u is None)
        cv = nb.math("MULTIPLY_ADD", V, 1.0 / (v1 - v0), -v0 / (v1 - v0), clamp=off_v is None)
        if off_u is not None:
            cu = nb.math("SUBTRACT", cu, off_u, clamp=True)
            cv = nb.math("SUBTRACT", cv, off_v, clamp=True)
        row = nb.math("FLOOR", nb.math("MULTIPLY_ADD", idx, 1.0 / cols, 0.5 / cols))
        col = nb.math("MULTIPLY_ADD", row, -float(cols), idx)
        au = nb.math("MULTIPLY", nb.math("ADD", cu, col), 1.0 / cols)
        av = nb.math("MULTIPLY", nb.math("ADD", cv, row), 1.0 / rows)
        comb = nb.node("ShaderNodeCombineXYZ")
        nb.link(au, comb.inputs["X"])
        nb.link(av, comb.inputs["Y"])
        tex = nb.node("ShaderNodeTexImage", image=imgs[key], interpolation="Linear", extension="EXTEND")
        nb.link(comb.outputs["Vector"], tex.inputs["Vector"])
        sc = nb.node("ShaderNodeSeparateColor")
        nb.link(tex.outputs["Color"], sc.inputs["Color"])
        return [nb.math("MULTIPLY", sc.outputs[c], front) for c in ("Red", "Green", "Blue")]

    look_u, look_v = nb.value("look_u"), nb.value("look_v")
    e_white, e_ink, e_blush = layer("eyes", "eyes_idx")
    p_ink, p_hi, _ = layer("pupils", "pupil_idx", look_u, look_v)
    m_ink, m_in, m_teeth = layer("mouth", "mouth_idx")
    white = LD.lin4("#FF5566") if silhouette else (0.97, 0.97, 0.97, 1.0)
    ink = LD.lin4("#05060A") if silhouette else LD.lin4(INK_HEX)
    col = nb.mix(LD.lin4(head_hex), white, e_white)
    col = nb.mix(col, ink, nb.math("MULTIPLY", p_ink, e_white))
    col = nb.mix(col, white, nb.math("MULTIPLY", p_hi, e_white))
    if not silhouette:
        col = nb.mix(col, LD.lin4("#F49A9A"), nb.math("MULTIPLY", e_blush, 0.75))
    col = nb.mix(col, ink, e_ink)
    if not silhouette:
        col = nb.mix(col, LD.lin4("#7A2530"), m_in)
        col = nb.mix(col, white, m_teeth)
        col = nb.mix(col, ink, m_ink)
    nb.link(col, LD.toon_albedo_socket(mat))
    return mat


# ====================================================================== character
class Character:
    def __init__(self, name, preset="civilian", colors=None, glasses=None, location=(0, 0), yaw_deg=0.0,
                 collection=None, nframes=1800, fps=30, seed=0):
        p = dict(PRESETS.get(preset, PRESETS["civilian"]))
        p.update({k: v for k, v in (colors or {}).items() if v})
        if glasses is not None:
            p["glasses"] = glasses
        self.name, self.preset, self.p = name, preset, p
        self.s = s = p.get("scale", 1.0)
        self.j = j = _sk(s)
        self.fps, self.N = fps, nframes
        self.rng = np.random.RandomState(seed)
        self.coll = collection or bpy.context.scene.collection
        self.arm = build_armature(name, j, s, self.coll)
        self.head_mat = head_material("head_" + name, head_hex=p.get("head", HEAD_HEX),
                                      silhouette=bool(p.get("silhouette")))
        self.mesh = self._build_mesh()
        self.mesh.parent = self.arm
        mod = self.mesh.modifiers.new("Armature", "ARMATURE")
        mod.object = self.arm
        self.arm.location = (location[0], location[1], 0.0)
        self.arm.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        self.K = Keys(self.arm, name + "_act")
        self.KF = Keys(self.head_mat.node_tree, name + "_face")
        self.place_track = [(0, Vector((location[0], location[1], 0.0)), math.radians(yaw_deg))]
        self.K.vec("location", 0, self.arm.location, "LINEAR")
        self.K.add("rotation_euler", 2, 0, self.arm.rotation_euler.z, "LINEAR")
        # per-frame face tracks
        self.expr = np.zeros(nframes + 2, np.int32)
        self.viseme = np.full(nframes + 2, -1, np.int32)
        self.head_add = np.zeros((nframes + 2, 3), np.float32)      # pitch, yaw, tilt added by actions
        self.props = {}
        self.rest_pose(0)

    # ------------------------------------------------------------------ geometry
    def _build_mesh(self):
        j, s, p = self.j, self.s, self.p
        mb = MeshBuilder()
        head, limb, hand = self.head_mat, LD.toon(LIMB_HEX), LD.toon(HAND_HEX)
        leg_mat = LD.toon(p["pants"]) if p.get("pants") else limb
        outfit, shoe = LD.toon(p["outfit"]), LD.toon(p["shoe"])
        R, hc = j["R"], j["head_c"]
        mb.sphere(hc, R, head, "head", seg=48, rings=32)
        mb.tube([j["neck"] - Vector((0, 0, 0.03 * s)), j["head"] + Vector((0, 0, 0.04 * s))], 0.024 * s, limb, "neck")
        # torso: boxy-round lathe, flattened front-back
        z0, z1 = j["torso_z"]
        prof = []
        for t in np.sin(np.linspace(-math.pi / 2, math.pi / 2, 30)):
            z = (z0 + z1) / 2 + t * (z1 - z0) / 2
            prof.append((torso_radius(j, z), z))
        prof[0], prof[-1] = (0.0, z0), (0.0, z1)
        base, cnt = mb.lathe(prof, outfit, "spine", scale=(1, j["torso_y"], 1))
        pants_mat_idx = mb.mat(leg_mat) if p.get("pants") else None
        for i in range(base, base + cnt):                            # lower torso follows the hips bone
            if mb.V[i][2] < j["spine"].z:
                mb.VG[i] = "hips"
        if pants_mat_idx is not None:
            for fi, poly in enumerate(mb.F):
                if all(mb.V[vi][2] < j["spine"].z - 0.06 * s for vi in poly):
                    mb.FM[fi] = pants_mat_idx
        if p.get("inner_shirt"):                                     # crisp V-front shirt panel under jacket/suit
            im = LD.toon(p["inner_shirt"])
            for kz, w_x in ((0.96, 0.040), (1.03, 0.054), (1.10, 0.064)):
                rr = torso_radius(j, kz * s) * j["torso_y"]
                mb.box((0.0, -(rr + CLEAR + 0.002 * s), kz * s), (w_x * s, 0.012 * s, 0.072 * s), im, "spine")
        if p.get("tie"):                                             # tapered tie down center chest
            tm = LD.toon(p["tie"])
            for kz, w_x, h_z in ((1.09, 0.024, 0.030), (1.02, 0.020, 0.085), (0.93, 0.028, 0.090)):
                rr = torso_radius(j, kz * s) * j["torso_y"]
                mb.box((0.0, -(rr + CLEAR + 0.011 * s), kz * s), (w_x * s, 0.010 * s, h_z * s), tm, "spine")
        if p.get("skirt"):                                           # flared skirt around hips
            sk_mat = LD.toon(p["skirt"])
            sk_prof = [(0.145 * s, 0.78 * s), (0.165 * s, 0.72 * s), (0.205 * s, 0.56 * s),
                       (0.220 * s, 0.45 * s), (0.0, 0.45 * s)]
            mb.lathe(sk_prof, sk_mat, "hips", scale=(1, j["torso_y"] * 1.05, 1))
        if p.get("collar"):
            zc = z1 - 0.045 * s
            rc = torso_radius(j, zc)
            self._ring(mb, zc, rc + CLEAR + 0.011 * s, 0.011 * s, LD.toon(p["collar"]), "spine")
        if p.get("belt"):
            zb = j["spine"].z - 0.07 * s
            rb = torso_radius(j, zb)
            self._ring(mb, zb, rb + CLEAR + 0.012 * s, 0.013 * s, LD.toon(p["belt"]), "hips")
        if p.get("radio"):                                           # police hip radio + shoulder mic clip
            rm = LD.toon("#171922")
            zb = j["spine"].z - 0.06 * s
            rb = torso_radius(j, zb)
            mb.box((-(rb + CLEAR + 0.026 * s), 0.0, zb), (0.034 * s, 0.052 * s, 0.095 * s), rm, "hips")
            mb.tube([(-(rb + CLEAR + 0.026 * s), 0.0, zb + 0.048 * s),
                     (-(rb + CLEAR + 0.026 * s), 0.0, zb + 0.14 * s)], 0.004 * s, rm, "hips", sides=8)
            mb.box((-0.11 * s, -(torso_radius(j, 1.04 * s) * j["torso_y"] + CLEAR + 0.012 * s), 1.04 * s),
                   (0.036 * s, 0.020 * s, 0.052 * s), rm, "spine")
        if p.get("badge"):                                           # gold badge on the left chest
            zb = 1.0 * s
            x = 0.07 * s
            rr = torso_radius(j, zb)
            y = -math.sqrt(max(rr * rr - x * x, 0.0)) * j["torso_y"] - CLEAR - 0.004 * s
            mb.lathe([(0.0, -0.004 * s), (0.02 * s, -0.004 * s), (0.02 * s, 0.004 * s), (0.0, 0.004 * s)],
                     LD.toon("#E2B84F"), "spine", centre=(x, y, zb), rot=Matrix.Rotation(math.pi / 2, 3, "X"))
        if p.get("backpack"):                                        # little backpack on the back
            zb = 0.98 * s
            rr = torso_radius(j, zb) * j["torso_y"]
            mb.sphere((0, rr + 0.055 * s + CLEAR, zb), 1.0, LD.toon(p["backpack"]), "spine",
                      scale=(0.13 * s, 0.06 * s, 0.16 * s))
        # arms, hands, fingers
        for S in ("L", "R"):
            sg = side_sign(S)
            sh_in = j["sh." + S] - Vector((sg * 0.03 * s, 0, 0))
            mb.tube([sh_in, j["el." + S]], 0.021 * s, limb, "upper_arm." + S)
            mb.sphere(j["el." + S], 0.0235 * s, limb, "forearm." + S, seg=16)
            mb.tube([j["el." + S], j["wr." + S]], 0.020 * s, limb, "forearm." + S)
            mb.sphere(j["wr." + S], 0.021 * s, hand, "hand." + S, seg=16)
            n, a, d = _hand_frame(j, S)
            rot = Matrix((n, a, d)).transposed()                     # columns: palm normal, across, down
            mid = j["wr." + S] + d * 0.036 * s
            mb.sphere(mid, 1.0, hand, "hand." + S, seg=24, scale=(0.017 * s, 0.034 * s, 0.040 * s), rot=rot)
            for bn, h, t, r, par in _finger_chain(j, S, s):
                mb.tube([h, t], r, hand, bn, sides=12)
                mb.sphere(h, r * 1.12, hand, bn, seg=12)
                if bn.endswith("_2." + S):
                    mb.sphere(t, r * 1.02, hand, bn, seg=12)
            # legs + shoes
            hp_in = j["hp." + S] + Vector((0, 0, 0.05 * s))
            mb.tube([hp_in, j["kn." + S]], 0.025 * s if p.get("pants") else 0.022 * s, leg_mat, "thigh." + S)
            mb.sphere(j["kn." + S], 0.026 * s if p.get("pants") else 0.0245 * s, leg_mat, "shin." + S, seg=16)
            mb.tube([j["kn." + S], j["an." + S]], 0.023 * s if p.get("pants") else 0.021 * s, leg_mat, "shin." + S)
            mb.sphere(j["an." + S], 0.023 * s, shoe, "foot." + S, seg=16)
            sc = (j["an." + S] + j["to." + S]) / 2 + Vector((0, -0.01 * s, -0.005 * s))
            mb.sphere(sc, 1.0, shoe, "foot." + S, seg=24, scale=(0.042 * s, 0.078 * s, 0.034 * s))
        if p.get("hair") == "short_male":
            self._hair_short(mb, LD.toon(p.get("hair_color", "#1F1A18")))
        elif p.get("hair") == "shoulder_female":
            self._hair_shoulder(mb, LD.toon(p.get("hair_color", "#5B3A29")))
        if p.get("glasses"):
            self._glasses(mb, LD.toon("#242028"))
        if p.get("cap") == "police":
            self._police_cap(mb)
        hcv = np.asarray(hc, np.float32)

        def uv_fn(V):
            loc = V - hcv
            n = len(V)
            face = np.stack([loc[:, 0] / (2 * R) + 0.5, loc[:, 2] / (2 * R) + 0.5], 1)
            mask = np.stack([-loc[:, 1] / R, np.zeros(n, np.float32)], 1)
            return {"FaceUV": face, "FaceMask": mask}
        return mb.build(self.name + "_body", self.coll, uv_fn)

    def _hair_short(self, mb, mat):
        """Short dark hair crown + neat swept fringe clear of forehead/brows."""
        R, hc, s = self.j["R"], self.j["head_c"], self.s
        rh = R + CLEAR + 0.010 * s
        # tilted upper/back hair cap
        mb.sphere(hc + Vector((0, 0.032 * s, 0.046 * s)), 1.0, mat, "head", seg=32, rings=18,
                  scale=(rh * 0.96, rh * 0.96, rh * 0.88))
        # neat upper-forehead locks well above eyebrows (z > hc + 0.58*R)
        for sx, dx, dz in ((-0.32, 0.045, 0.0), (0.0, 0.055, 0.012), (0.32, 0.045, 0.0)):
            c = hc + Vector((sx * R, -R * 0.55, R * 0.72 + dz * s))
            mb.sphere(c, 1.0, mat, "head", seg=16, scale=(0.068 * s, 0.048 * s, 0.040 * s))

    def _hair_shoulder(self, mb, mat):
        """Smooth brown shoulder-length hair: crown cap + side framing strands + back drape."""
        R, hc, s = self.j["R"], self.j["head_c"], self.s
        rh = R + CLEAR + 0.012 * s
        # top & back crown cap
        mb.sphere(hc + Vector((0, 0.025 * s, 0.044 * s)), 1.0, mat, "head", seg=32, rings=18,
                  scale=(rh * 1.02, rh * 1.00, rh * 0.92))
        # side-parted bangs clear above eyes
        for sx, ang in ((-0.26, -0.25), (0.28, 0.25)):
            c = hc + Vector((sx * R, -R * 0.58, R * 0.70))
            mb.sphere(c, 1.0, mat, "head", seg=18, scale=(0.085 * s, 0.050 * s, 0.045 * s),
                      rot=Matrix.Rotation(ang, 3, "Y"))
        # left & right shoulder-length framing drapes (well clear of face front, hugging sides/back)
        for sg in (-1, 1):
            pts = [
                hc + Vector((sg * (R * 0.86), 0.01 * s, R * 0.42)),
                hc + Vector((sg * (R * 1.04 + CLEAR), 0.04 * s, 0.0)),
                hc + Vector((sg * (R * 1.02 + CLEAR), 0.06 * s, -R * 0.65)),
                hc + Vector((sg * (R * 0.95 + CLEAR), 0.08 * s, -R * 1.15)),
            ]
            mb.tube(pts, [0.045 * s, 0.052 * s, 0.048 * s, 0.036 * s], mat, "head", sides=14)
        # back curtain behind neck down to shoulder level
        for bx in (-0.12, 0.0, 0.12):
            pts = [
                hc + Vector((bx * s, R * 0.72, R * 0.28)),
                hc + Vector((bx * s, R * 0.88 + CLEAR, -R * 0.45)),
                hc + Vector((bx * s, R * 0.84 + CLEAR, -R * 1.18)),
            ]
            mb.tube(pts, [0.065 * s, 0.072 * s, 0.058 * s], mat, "head", sides=14)

    def _ring(self, mb, z, rx, tube_r, mat, group, n=SEG * 2):
        ry = rx * self.j["torso_y"] + (1 - self.j["torso_y"]) * tube_r
        pts = [(rx * math.cos(a), ry * math.sin(a), z) for a in np.linspace(0, 2 * math.pi, n, endpoint=False)]
        mb.tube(pts, tube_r, mat, group, sides=12, closed=True)

    def _on_head(self, u, v, lift):
        """Face coords (u, v) -> point on the head sphere lifted `lift` along the normal (front hemisphere)."""
        R, hc = self.j["R"], self.j["head_c"]
        x, z = (u - 0.5) * 2 * R, (v - 0.5) * 2 * R
        y = -math.sqrt(max(R * R - x * x - z * z, 0.0))
        return hc + Vector((x, y, z)).normalized() * (R + lift)

    def _glasses(self, mb, mat):
        """Clean thin round glasses that hug the head: rims, bridge and temples follow the sphere at R + lift."""
        tr = 0.0055 * self.s
        lift = tr + CLEAR
        rim = 0.105
        R, hc = self.j["R"], self.j["head_c"]
        for sg in (-1, 1):
            cu, cv = 0.5 + sg * FA.EYE_C, FA.EYE_V - 0.004
            pts = [self._on_head(cu + rim * math.cos(a), cv + rim * 0.92 * math.sin(a), lift)
                   for a in np.linspace(0, 2 * math.pi, 64, endpoint=False)]
            mb.tube(pts, tr, mat, "head", sides=10, closed=True)
            # temple: from the outer rim point around the side of the head to just behind the ear
            p0 = self._on_head(cu + sg * rim, cv, lift) - hc
            z = p0.z
            rz = math.sqrt(max((R + lift) ** 2 - z * z, 1e-6))
            a0 = math.atan2(p0.y, p0.x)
            a1 = math.radians(5.0) if sg > 0 else math.radians(-185.0)    # sweep round the side, not the face
            arc = [hc + Vector((rz * math.cos(a), rz * math.sin(a), z - 0.02 * self.s * max(0.0, (k / 23.0) - 0.7)))
                   for k, a in enumerate(np.linspace(a0, a1, 24))]
            mb.tube(arc, tr * 0.9, mat, "head", sides=8)
        bridge = [self._on_head(0.5 + t * (FA.EYE_C - rim), FA.EYE_V + 0.012 * (1 - t * t), lift)
                  for t in np.linspace(-1, 1, 12)]
        mb.tube(bridge, tr * 0.9, mat, "head", sides=8)

    def _police_cap(self, mb):
        """Japanese police cap: navy band + crown, black visor, gold badge -- all outside the head sphere."""
        R, hc, s = self.j["R"], self.j["head_c"], self.s
        navy, dark, gold = LD.toon("#3E4C70"), LD.toon("#1C1C22"), LD.toon("#E2B84F")
        h0 = 0.42 * R
        r0 = math.sqrt(R * R - h0 * h0) + CLEAR + 0.006 * s                 # band hugs the head at its base
        band_top = h0 + 0.30 * R
        mb.lathe([(0.0, h0), (r0, h0), (r0, band_top), (0.0, band_top)], LD.toon("#2F3A57"), "head", centre=hc)
        crown = [(0.0, band_top - 0.01 * s), (r0 * 1.02, band_top - 0.01 * s), (r0 * 1.12, R * 0.92),
                 (r0 * 1.12, R * 1.05), (r0 * 0.9, R + CLEAR + 0.03 * s), (0.0, R + CLEAR + 0.032 * s)]
        mb.lathe(crown, navy, "head", centre=hc)
        # visor: half disc in front of the band, slightly drooping
        pts, n = [], 24
        for a in np.linspace(math.pi, 2 * math.pi, n):
            pts.append(Vector((r0 * 1.05 * math.cos(a), r0 * 0.62 * math.sin(a) - r0 * 0.75, 0.0)))
        vs, faces = [], []
        th = 0.012 * s
        tilt = Matrix.Rotation(math.radians(-12), 3, "X")
        for zoff in (0.0, th):
            for q in pts:
                vs.append(hc + Vector((0, 0, h0 + 0.01 * s)) + tilt @ (q + Vector((0, 0, zoff))))
        vs.append(hc + Vector((0, -r0 * 0.75, h0 + 0.01 * s)))
        vs.append(hc + Vector((0, -r0 * 0.75, h0 + 0.01 * s + th)))
        c0, c1 = len(vs) - 2, len(vs) - 1
        for i in range(n - 1):
            faces.append((c0, i + 1, i))
            faces.append((c1, n + i, n + i + 1))
            faces.append((i, i + 1, n + i + 1, n + i))
        faces.append((c0, 0, n, c1))
        faces.append((c0, c1, 2 * n - 1, n - 1))
        mb._add(vs, faces, dark, "head", smooth=False)
        # badge on the band front
        by = -(r0 + CLEAR + 0.003 * s)
        mb.lathe([(0.0, -0.003 * s), (0.026 * s, -0.003 * s), (0.026 * s, 0.003 * s), (0.0, 0.003 * s)], gold, "head",
                 centre=hc + Vector((0, by, (h0 + band_top) / 2)), rot=Matrix.Rotation(math.pi / 2, 3, "X"))

    # ------------------------------------------------------------------ pose keys
    def _ik_loc(self, bone, P):
        ml = self.arm.data.bones[bone].matrix_local
        return ml.to_3x3().inverted() @ (Vector(P) - ml.translation)

    def hand(self, S, f, P, interp="BEZIER"):
        self.K.vec('pose.bones["hand_ik.%s"].location' % S, f, self._ik_loc("hand_ik." + S, P), interp)

    def foot(self, S, f, P, interp="BEZIER"):
        self.K.vec('pose.bones["foot_ik.%s"].location' % S, f, self._ik_loc("foot_ik." + S, P), interp)

    def rot(self, bone, f, xyz, interp="BEZIER"):
        self.K.vec('pose.bones["%s"].rotation_euler' % bone, f, xyz, interp)

    def hips(self, f, dz=0.0, dx=0.0, interp="BEZIER"):
        self.K.vec('pose.bones["hips"].location', f, (dx, dz, 0.0), interp)   # hips bone: local Y is world up

    def curl(self, S, f, amt, fingers=None, interp="BEZIER"):
        """amt 0..1 for all fingers, or `fingers` = {name: amount} overrides (e.g. pointing: index 0)."""
        for name in FINGER_NAMES:
            a = (fingers or {}).get(name, amt)
            k1, k2 = (0.75, 0.85) if name == "thumb" else (1.45, 1.35)
            self.rot("%s_1.%s" % (name, S), f, (a * k1, 0, 0), interp)
            self.rot("%s_2.%s" % (name, S), f, (a * k2, 0, 0), interp)

    def M(self, S, x, y, z):
        """Mirror helper: x is measured outwards from the body for side S."""
        return Vector((side_sign(S) * x * self.s, y * self.s, z * self.s))

    def rest_pose(self, f, interp="BEZIER"):
        for S in ("L", "R"):
            self.hand(S, f, self.M(S, 0.235, -0.03, 0.61), interp)
            self.foot(S, f, self.j["an." + S], interp)
            self.curl(S, f, 0.3, interp=interp)
        self.hips(f, 0.0, 0.0, interp)
        self.rot("spine", f, (0, 0, 0), interp)

    # ------------------------------------------------------------------ placement
    def place(self, f, xy, yaw, interp="BEZIER"):
        self.K.vec("location", f, (xy[0], xy[1], 0.0), interp)
        self.K.add("rotation_euler", 2, f, yaw, interp)
        self.place_track.append((int(f), Vector((xy[0], xy[1], 0.0)), yaw))
        self.place_track.sort(key=lambda t: t[0])

    def teleport(self, f, xy, yaw_rad):
        """Hard cut placement to another 3D set at frame f without interpolating across the cut."""
        f = int(f)
        if f > 1:
            prev_p, prev_y = self.pose_at(f - 1)
            self.K.vec("location", f - 1, prev_p, "CONSTANT")
            self.K.add("rotation_euler", 2, f - 1, prev_y, "CONSTANT")
        self.place(f, xy, yaw_rad, "CONSTANT")

    def pose_at(self, f):
        """(position, yaw) from the placement keys (last key at or before f)."""
        best = self.place_track[0]
        for t in self.place_track:
            if t[0] <= f:
                best = t
        return best[1].copy(), best[2]

    def world_matrix(self, f):
        loc = Vector([fcurve_value(self.arm, "location", i, f, self.arm.location[i]) for i in range(3)])
        yaw = fcurve_value(self.arm, "rotation_euler", 2, f, self.arm.rotation_euler.z)
        return Matrix.Translation(loc) @ Matrix.Rotation(yaw, 4, "Z")

    def world_point(self, f, what="head"):
        """World position of 'head' / 'eyes' / 'chest' / 'hand.R' / 'hand.L' / 'feet' at frame f (from F-Curves)."""
        Mw = self.world_matrix(f)
        if what.startswith("hand."):
            S = what[-1]
            ml = self.arm.data.bones["hand_ik." + S].matrix_local
            loc = Vector([fcurve_value(self.arm, 'pose.bones["hand_ik.%s"].location' % S, i, f) for i in range(3)])
            p = ml.translation + ml.to_3x3() @ loc
            return Mw @ p
        z = {"head": self.j["head_c"].z, "eyes": self.j["head_c"].z + 0.03 * self.s,
             "chest": 1.0 * self.s, "feet": 0.05}[what]
        return Mw @ Vector((0, 0, z))

    def front(self, f):
        return (self.world_matrix(f).to_3x3() @ Vector((0, -1, 0))).normalized()

    # ------------------------------------------------------------------ props
    def attach(self, prop, S, f_on, f_off=None, offset=None):
        """Prop snaps into the palm socket of side S at f_on (fingers should curl ~0.85 there); released at f_off.
        Reuses existing constraint on `prop` if already created so a prop can be grabbed and released multiple times."""
        cname = "grip_%s_%s" % (self.name, S)
        con = prop.constraints.get(cname)
        if con is None:
            con = prop.constraints.new("CHILD_OF")
            con.name = cname
            con.target, con.subtarget = self.arm, "grip." + S
            B = prop.matrix_basis.copy()
            con.inverse_matrix = (offset or Matrix.Identity(4)) @ B.inverted()
            LD._set(con, "set_inverse_pending", False)
        k = self.props.setdefault(prop.name, Keys(prop, prop.name + "_act"))
        path = 'constraints["%s"].influence' % con.name
        if (path, 0) not in k.k:
            k.add(path, 0, 0, 0.0, "CONSTANT")
        if f_on > 1:
            k.add(path, 0, f_on - 1, 0.0, "CONSTANT")
        k.add(path, 0, f_on, 1.0, "CONSTANT")
        if f_off is not None:
            k.add(path, 0, f_off, 0.0, "CONSTANT")
        return con

    # ------------------------------------------------------------------ face
    def set_expression(self, f0, f1, expr):
        self.expr[max(0, f0):min(self.N + 2, f1)] = FA.EXPR.get(expr, 0)

    def lipsync(self, f0, f1, visemes):
        """visemes: per-frame list of viseme names ('' = between words -> expression mouth) for frames f0..f1."""
        for k, f in enumerate(range(f0, min(f1, self.N + 1))):
            v = visemes[k] if k < len(visemes) else ""
            self.viseme[f] = FA.VIS[v] if v in FA.VIS else -1

    def bake_face(self, look=None):
        """Blinks (every 2.5-4 s, 4 frames) + expressions + mouth -> CONSTANT keys on change.
        look: optional (N+1, 2) array of pupil offsets (face units) -> look_u / look_v keys."""
        N, fps = self.N, self.fps
        blink = np.zeros(N + 2, np.int32)
        t = self.rng.uniform(0.6, 2.0)
        while t * fps < N:
            f = int(t * fps)
            for k, b in enumerate((1, 2, 2, 1)):
                if f + k <= N:
                    blink[f + k] = b
            t += self.rng.uniform(2.5, 4.0)
        names = FA.EXPRESSIONS
        eyes = np.array([FA.eyes_index(names[e], 0 if FA.eyes_closed_style(names[e]) else b)
                         for e, b in zip(self.expr, blink)])
        pupil = np.array([FA.pupil_size(names[e]) for e in self.expr])
        mouth = np.where(self.viseme >= 0, self.viseme, [FA.mouth_index(names[e]) for e in self.expr])
        for name, arr in (("eyes_idx", eyes), ("pupil_idx", pupil), ("mouth_idx", mouth)):
            path = 'nodes["%s"].outputs[0].default_value' % name
            prev = None
            for f in range(0, N + 1):
                if arr[f] != prev:
                    self.KF.add(path, 0, f, int(arr[f]), "CONSTANT")
                    prev = arr[f]
        if look is not None:
            (u0, v0, u1, v1), _ = FA.LAYERS["pupils"]
            for f in range(0, N + 1, 2):
                self.KF.add('nodes["look_u"].outputs[0].default_value', 0, f, look[f, 0] / (u1 - u0), "LINEAR")
                self.KF.add('nodes["look_v"].outputs[0].default_value', 0, f, look[f, 1] / (v1 - v0), "LINEAR")

    def bake_look(self, target_fn, frames=None, max_yaw=55.0, max_pitch=25.0, tau=0.30):
        """Head + eyes track target_fn(f) -> world point (None = straight ahead).  Head turns with a low-pass
        (tau s) inside +-max_yaw / +-max_pitch; the pupils take the rest of the angle (eye tracking)."""
        N, fps = self.N, self.fps
        look = np.zeros((N + 2, 2), np.float32)
        hy = hp = 0.0
        a = 1.0 - math.exp(-1.0 / (tau * fps))
        for f in range(0, N + 1):
            tgt = target_fn(f)
            Mw = self.world_matrix(f)
            hc = Mw @ self.j["head_c"]
            if tgt is None:
                yaw = pitch = 0.0
            else:
                d = Mw.to_3x3().inverted() @ (Vector(tgt) - hc)
                yaw = math.atan2(d.x, -d.y) if d.length > 1e-6 else 0.0
                pitch = -math.atan2(d.z, math.hypot(d.x, d.y))       # + = nod down
                if abs(yaw) > math.radians(150):                     # target behind: don't snap around
                    yaw, pitch = 0.0, 0.0
            dy = max(-math.radians(max_yaw), min(math.radians(max_yaw), yaw))
            dp = max(-math.radians(max_pitch), min(math.radians(max_pitch), pitch))
            hy += (dy - hy) * a
            hp += (dp - hp) * a
            add = self.head_add[f]
            if f % 2 == 0:
                self.rot("head", f, (hp * 0.75 + add[0], hy * 0.8 + add[1], add[2]), "LINEAR")
                self.rot("neck", f, (hp * 0.25, hy * 0.2, 0.0), "LINEAR")
            ry, rp = yaw - hy, pitch - hp
            look[f, 0] = max(-0.034, min(0.034, math.sin(ry) * 0.06))
            look[f, 1] = max(-0.022, min(0.022, -math.sin(rp) * 0.05))
        return look

    def flush(self):
        self.K.flush()
        self.KF.flush()
        for k in self.props.values():
            k.flush()


# ====================================================================== pose library
# Every action keys its pose from f0 + T_IN (eased from whatever came before) and animates until f1.
T_IN = 7


def act_idle(ch, f0, f1, ctx):
    rng = ch.rng
    f = f0 + T_IN
    ch.rest_pose(f)
    side = 1
    while f + 20 < f1:
        f += int(rng.uniform(1.2, 1.8) * ch.fps)
        side = -side
        for S in ("L", "R"):
            ch.hand(S, min(f, f1), ch.M(S, 0.235 + rng.uniform(-0.01, 0.015), -0.03 + rng.uniform(-0.03, 0.01), 0.61))
        ch.rot("spine", min(f, f1), (rng.uniform(-0.02, 0.02), 0.0, 0.025 * side))
        ch.hips(min(f, f1), 0.004 * side)


def act_talk(ch, f0, f1, ctx, energy=1.0):
    rng = ch.rng
    f = f0 + T_IN
    ch.rot("spine", f, (0.04, 0, 0))
    while f < f1 - 6:
        S = "R" if rng.rand() < 0.6 else "L"
        o = "L" if S == "R" else "R"
        ch.hand(S, f, ch.M(S, rng.uniform(0.14, 0.27), rng.uniform(-0.30, -0.18) * energy, rng.uniform(0.84, 1.02)))
        ch.curl(S, f, rng.uniform(0.1, 0.35))
        ch.hand(o, f, ch.M(o, rng.uniform(0.17, 0.24), rng.uniform(-0.16, -0.06), rng.uniform(0.66, 0.82)))
        ch.curl(o, f, 0.35)
        ch.head_add[f:f + 10, 0] += rng.uniform(-0.05, 0.08)
        f += int(rng.uniform(0.55, 0.85) * ch.fps)
    ch.rot("spine", f1, (0.02, 0, 0))


def act_point(ch, f0, f1, ctx, target=None):
    """Right arm points at a world target (or forward)."""
    f = f0 + T_IN
    Mi = ch.world_matrix(f0).inverted()
    sh = ch.j["sh.R"]
    d = (Mi @ Vector(target) - sh).normalized() if target is not None else Vector((-0.25, -0.95, 0.25)).normalized()
    ch.hand("R", f, sh + d * 0.47 * ch.s)
    ch.curl("R", f, 0.9, {"index": 0.0, "thumb": 0.5})
    ch.hand("L", f, ch.M("L", 0.22, -0.06, 0.66))
    ch.rot("spine", f, (0.06, 0.0, 0.0))
    ch.hand("R", f1, sh + d * 0.47 * ch.s)


def act_think(ch, f0, f1, ctx):
    f = f0 + T_IN
    ch.hand("R", f, ch.M("R", 0.05, -0.25, 1.12))
    ch.curl("R", f, 0.75, {"index": 0.35})
    ch.hand("L", f, ch.M("L", -0.06, -0.17, 0.92))                  # forearm across the chest
    ch.curl("L", f, 0.55)
    ch.rot("spine", f, (0.05, 0, -0.03))
    ch.head_add[f0 + T_IN:f1, 2] += 0.12                             # head tilt
    ch.head_add[f0 + T_IN:f1, 0] += 0.06
    ch.hand("R", f1, ch.M("R", 0.05, -0.24, 1.13))


def act_phone(ch, f0, f1, ctx, prop=None, pick_from=None, offset=None, tremble=False):
    """Pick the phone up (if it is lying somewhere) and hold it cleanly against the right ear/side of head
    (never blocking nose, mouth, or eyes)."""
    f = f0 + T_IN
    if prop is not None and pick_from is not None:
        Mi = ch.world_matrix(f0).inverted()
        reach = Mi @ Vector(pick_from)
        ch.hand("R", f, reach + Vector((0, 0, 0.04)))
        ch.curl("R", f, 0.2)
        ch.rot("spine", f, (0.22, 0, 0))
        f += 10
        ch.hand("R", f, reach + Vector((0, 0, 0.03)))
        ch.curl("R", f, 0.85)
        ch.attach(prop, "R", f, offset=offset)
        f += 12
        ch.rot("spine", f, (0.02, 0, 0))
    elif prop is not None and not any(c.name.startswith("grip_") for c in prop.constraints):
        ch.attach(prop, "R", f0, offset=offset)
    ear_pose = ch.M("R", 0.34, 0.045, 1.33)
    ch.hand("R", f, ear_pose)
    ch.curl("R", f, 0.85)
    ch.hand("L", f, ch.M("L", 0.20, -0.08, 0.68))
    ch.head_add[f:f1, 2] -= 0.05
    if tremble and f1 - f > 12:
        k = 0
        ft = f + 4
        while ft < f1 - 4:
            jit = 0.012 if (k % 2 == 0) else -0.012
            ch.hand("R", ft, ear_pose + Vector((jit * 0.5, 0.0, jit)))
            ch.hand("L", ft, ch.M("L", 0.20 + jit, -0.10, 0.70 + jit))
            ft += 3
            k += 1
    ch.hand("R", f1, ear_pose)


def act_hold(ch, f0, f1, ctx, prop=None, offset=None):
    """Hold a prop in front of the chest with both hands and look at it."""
    f = f0 + T_IN
    if prop is not None and not any(c.name.startswith("grip_") for c in prop.constraints):
        ch.attach(prop, "R", f0, offset=offset)
    ch.hand("R", f, ch.M("R", 0.12, -0.28, 0.95))
    ch.hand("L", f, ch.M("L", 0.12, -0.28, 0.95))
    ch.curl("R", f, 0.85)
    ch.curl("L", f, 0.6)
    ch.head_add[f:f1, 0] += 0.25
    ch.hand("R", f1, ch.M("R", 0.12, -0.27, 0.96))


def act_salute(ch, f0, f1, ctx):
    f = f0 + T_IN
    ch.hand("R", f, ch.M("R", 0.20, -0.13, 1.50))
    ch.curl("R", f, 0.0, {"thumb": 0.4})
    ch.rot("spine", f, (-0.03, 0, 0))
    ch.hand("L", f, ch.M("L", 0.23, -0.02, 0.61))
    hold = min(f1, f + int(1.2 * ch.fps))
    ch.hand("R", hold, ch.M("R", 0.20, -0.13, 1.50))
    if hold + 10 < f1:
        ch.rest_pose(hold + 10)


def act_shock(ch, f0, f1, ctx):
    f = f0 + 3
    ch.hips(f, 0.07)
    ch.rot("spine", f, (-0.18, 0, 0))
    for S in ("L", "R"):
        ch.hand(S, f, ch.M(S, 0.30, -0.10, 1.32))
        ch.curl(S, f, 0.0)
    ch.hips(f + 6, 0.0)
    ch.rot("spine", f + 14, (-0.08, 0, 0))
    for S in ("L", "R"):
        ch.hand(S, f + 14, ch.M(S, 0.27, -0.14, 1.18))


def act_wave(ch, f0, f1, ctx):
    f = f0 + T_IN
    k = 0
    ch.curl("R", f, 0.0, {"thumb": 0.3})
    ch.hand("L", f, ch.M("L", 0.23, -0.03, 0.61))
    while f < f1 - 4:
        ch.hand("R", f, ch.M("R", 0.30 + 0.06 * (k % 2), -0.08, 1.45))
        f += 7
        k += 1


def act_slam(ch, f0, f1, ctx):
    """Both hands slam down in front (desk) -- pair with a 'bass_hit' SFX at f0 + 9."""
    f = f0 + 5
    for S in ("L", "R"):
        ch.hand(S, f, ch.M(S, 0.22, -0.30, 1.05))
        ch.curl(S, f, 0.9)
        ch.hand(S, f + 4, ch.M(S, 0.21, -0.40, 0.80), "LINEAR")
    ch.rot("spine", f + 4, (0.3, 0, 0))
    ch.hips(f + 4, -0.03)
    ch.hips(f + 14, 0.0)
    ch.rot("spine", f + 18, (0.12, 0, 0))


def act_nod(ch, f0, f1, ctx):
    f = f0 + T_IN
    while f + 8 < f1:
        ch.head_add[f:f + 6, 0] += 0.18
        f += int(0.7 * ch.fps)
    act_idle(ch, f0, f1, ctx)


def act_pocket_grab(ch, f0, f1, ctx, prop=None, side="L", offset=None):
    """Reach into the back pocket, the prop appears in the hand while it is hidden behind the hip, look at it."""
    S = side
    ch.hand(S, f0 + 6, ch.M(S, 0.17, 0.11, 0.75))
    ch.curl(S, f0 + 6, 0.4)
    ch.curl(S, f0 + 10, 0.85)
    if prop is not None:
        ch.attach(prop, S, f0 + 10, offset=offset)
    ch.hand(S, min(f1, f0 + 22), ch.M(S, 0.12, -0.26, 0.98))
    ch.head_add[f0 + 16:f1, 0] += 0.22


def act_walk(ch, f0, f1, ctx, to=None, face_yaw=None, speed=0.95, keep=()):
    """Walk to `to` (world xy) with planted feet (stride phase from travelled distance), arm swing, hip bob.
    keep: hand sides that keep their current pose (e.g. ["R"] while holding the phone to the ear)."""
    if to is None:
        return act_idle(ch, f0, f1, ctx)
    fps = ch.fps
    p0, yaw0 = ch.pose_at(f0)
    p1 = Vector((to[0], to[1], 0.0))
    dvec = p1 - p0
    dist = dvec.length
    if dist < 0.05:
        return act_idle(ch, f0, f1, ctx)
    head = math.atan2(dvec.x, -dvec.y)
    dyaw = (head - yaw0 + math.pi) % (2 * math.pi) - math.pi
    head = yaw0 + dyaw
    turn = 6
    fw0 = f0 + turn
    fw1 = min(f1 - 2, fw0 + int(dist / speed * fps) + 2)
    ch.place(f0, p0.xy, yaw0)
    ch.place(fw0, p0.xy, head)
    L = 0.36 * ch.s                     # half stride
    H = 0.06 * ch.s
    n = max(1, fw1 - fw0)
    for f in range(fw0, fw1 + 1, 2):
        u = (f - fw0) / n
        s = smoothstep(u)
        pos = p0 + dvec * s
        ch.place(f, pos.xy, head, "LINEAR")
        trav = dist * s
        ph = math.pi * trav / L
        for S, off in (("L", 0.0), ("R", math.pi)):
            q = (ph + off) % (2 * math.pi)
            if q < math.pi:                                          # stance: foot slides back under the body
                y, z = -L / 2 + L * q / math.pi, 0.0
            else:                                                    # swing: lift and bring forward
                w = (q - math.pi) / math.pi
                y, z = L / 2 - L * smoothstep(w), H * math.sin(w * math.pi)
            ramp = min(1.0, u * 6, (1 - u) * 6)                     # ease the stride in and out
            ch.foot(S, f, ch.j["an." + S] + Vector((0, y * ramp, z * ramp)), "LINEAR")
            o = "L" if S == "R" else "R"
            if o not in keep:
                ch.hand(o, f, ch.M(o, 0.235, -0.03 + y * 0.55 * ramp, 0.62 + abs(y) * 0.12 * ramp), "LINEAR")
        ch.hips(f, -0.018 * abs(math.sin(ph)) * min(1.0, u * 6, (1 - u) * 6), interp="LINEAR")
    end = fw1 + 6
    for S in ("L", "R"):
        ch.foot(S, end, ch.j["an." + S])
    if face_yaw is not None:
        fy = yaw0 + ((math.radians(face_yaw) - yaw0 + math.pi) % (2 * math.pi) - math.pi)
        ch.place(min(f1, end + 6), p1.xy, fy)
    fe = min(f1, end + 6)
    for S in ("L", "R"):
        if S not in keep:
            ch.hand(S, fe, ch.M(S, 0.235, -0.03, 0.61))
    ch.hips(fe, 0.0)


def act_cuffed(ch, f0, f1, ctx, prop=None, offset=None):
    """Hands bound together in front of waist, slumped tense posture."""
    f = f0 + T_IN
    if prop is not None:
        ch.attach(prop, "R", f0, f_off=f1, offset=offset)
    ch.hips(f, -0.02)
    ch.rot("spine", f, (0.14, 0.0, 0.0))
    ch.hand("R", f, ch.M("R", 0.06, -0.22, 0.76))
    ch.hand("L", f, ch.M("L", 0.06, -0.22, 0.76))
    ch.curl("R", f, 0.80)
    ch.curl("L", f, 0.80)
    ch.head_add[f:f1, 0] += 0.14
    ch.hand("R", f1, ch.M("R", 0.06, -0.21, 0.76))
    ch.hand("L", f1, ch.M("L", 0.06, -0.21, 0.76))


def act_escort(ch, f0, f1, ctx):
    """Officer firmly guiding suspect alongside with extended hand."""
    f = f0 + T_IN
    ch.rot("spine", f, (0.04, 0.0, -0.04))
    ch.hand("L", f, ch.M("L", 0.22, -0.28, 0.96))
    ch.curl("L", f, 0.35)
    ch.hand("R", f, ch.M("R", 0.22, -0.06, 0.64))
    ch.curl("R", f, 0.45)
    ch.hand("L", f1, ch.M("L", 0.22, -0.26, 0.96))


def act_argue(ch, f0, f1, ctx):
    """Heated argument: leaning forward with emphatic alternating hand gestures."""
    rng = ch.rng
    f = f0 + T_IN
    ch.rot("spine", f, (0.10, 0.0, 0.0))
    k = 0
    while f < f1 - 5:
        S = "R" if k % 2 == 0 else "L"
        o = "L" if S == "R" else "R"
        ch.hand(S, f, ch.M(S, rng.uniform(0.12, 0.24), rng.uniform(-0.36, -0.24), rng.uniform(0.92, 1.12)))
        ch.curl(S, f, 0.25 if k % 3 else 0.75, {"index": 0.05})
        ch.hand(o, f, ch.M(o, rng.uniform(0.16, 0.25), rng.uniform(-0.22, -0.10), rng.uniform(0.78, 0.94)))
        ch.curl(o, f, 0.45)
        ch.head_add[f:min(f1, f + 8), 0] += rng.uniform(-0.06, 0.08)
        f += int(rng.uniform(0.38, 0.58) * ch.fps)
        k += 1
    ch.rot("spine", f1, (0.06, 0.0, 0.0))


def act_grab_collar(ch, f0, f1, ctx):
    """Lunging forward and clamping right 5-finger hand onto partner's jacket collar."""
    f = f0 + T_IN
    ch.rot("spine", f, (0.16, 0.0, -0.08))
    ch.hand("R", f, ch.M("R", 0.08, -0.34, 1.06))
    ch.curl("R", f, 0.15)
    f_grab = min(f1 - 2, f + 10)
    ch.hand("R", f_grab, ch.M("R", 0.02, -0.44, 1.10))
    ch.curl("R", f_grab, 0.92)
    ch.hand("L", f_grab, ch.M("L", 0.20, -0.18, 0.85))
    ch.curl("L", f_grab, 0.75)
    ch.hand("R", f1, ch.M("R", 0.02, -0.43, 1.10))


def act_recoil(ch, f0, f1, ctx):
    """Defensive recoil: leaning back, raised palms facing threat."""
    f = f0 + 4
    ch.hips(f, 0.02)
    ch.rot("spine", f, (-0.16, 0.0, 0.0))
    for S in ("L", "R"):
        ch.hand(S, f, ch.M(S, 0.22, -0.26, 1.12))
        ch.curl(S, f, 0.10)
    ch.rot("spine", f1, (-0.12, 0.0, 0.0))
    for S in ("L", "R"):
        ch.hand(S, f1, ch.M(S, 0.24, -0.24, 1.08))


def act_knife_threat(ch, f0, f1, ctx, prop=None, offset=None, tremble=True):
    """Gripping kitchen knife prop in right hand and brandishing it forward."""
    f = f0 + T_IN
    if prop is not None:
        ch.attach(prop, "R", f0, f_off=f1, offset=offset)
    pose = ch.M("R", 0.14, -0.40, 1.06)
    ch.rot("spine", f, (0.12, 0.0, -0.08))
    ch.hand("R", f, pose)
    ch.curl("R", f, 0.92)
    ch.hand("L", f, ch.M("L", 0.22, -0.16, 0.84))
    ch.curl("L", f, 0.65)
    if tremble and f1 - f > 12:
        ft = f + 4
        k = 0
        while ft < f1 - 4:
            jit = 0.014 if (k % 2 == 0) else -0.014
            ch.hand("R", ft, pose + Vector((jit * 0.5, 0.0, jit)))
            ft += 4
            k += 1
    ch.hand("R", f1, pose)


def act_place_knife(ch, f0, f1, ctx, prop=None, offset=None):
    """Deep calming breath, smoothly setting the kitchen knife down on counter and stepping hand back."""
    f = f0 + T_IN
    if prop is not None:
        f_rel = min(f1 - 4, f0 + max(18, int((f1 - f0) * 0.45)))
        ch.attach(prop, "R", f0, f_off=f_rel, offset=offset)
    else:
        f_rel = f0 + 18
    # inhale expand + lower knife smoothly
    ch.rot("spine", f, (-0.04, 0.0, 0.0))
    ch.hand("R", f, ch.M("R", 0.14, -0.30, 1.02))
    ch.curl("R", f, 0.88)
    ch.hand("R", f_rel, ch.M("R", 0.12, -0.34, 0.88))
    ch.curl("R", f_rel, 0.15)
    ch.rot("spine", f_rel, (0.06, 0.0, 0.0))
    # step hand back cleanly
    f_back = min(f1, f_rel + 12)
    ch.hand("R", f_back, ch.M("R", 0.23, -0.05, 0.64))
    ch.curl("R", f_back, 0.25)
    ch.hand("L", f_back, ch.M("L", 0.23, -0.05, 0.64))
    ch.rot("spine", f_back, (0.0, 0.0, 0.0))


def _sit_base(ch, f):
    """Seated hips & planted knees/feet pose for chair/bench scenes."""
    ch.hips(f, -0.27)
    for S in ("L", "R"):
        ch.foot(S, f, ch.j["an." + S] + Vector((0.0, -0.22 * ch.s, 0.0)))


def act_sit_nervous(ch, f0, f1, ctx):
    """Seated nervously (detention cell / interrogation wait): hunched shoulders, clasped hands."""
    f = f0 + T_IN
    _sit_base(ch, f)
    ch.rot("spine", f, (0.14, 0.0, 0.0))
    ch.hand("R", f, ch.M("R", 0.05, -0.26, 0.72))
    ch.hand("L", f, ch.M("L", 0.05, -0.26, 0.72))
    ch.curl("R", f, 0.75)
    ch.curl("L", f, 0.75)
    ch.head_add[f:f1, 0] += 0.15
    ch.hand("R", f1, ch.M("R", 0.05, -0.25, 0.72))
    ch.hand("L", f1, ch.M("L", 0.05, -0.25, 0.72))


def act_sit_talk(ch, f0, f1, ctx):
    """Seated at table speaking nervously with expressive two-hand gestures."""
    rng = ch.rng
    f = f0 + T_IN
    _sit_base(ch, f)
    ch.rot("spine", f, (0.08, 0.0, 0.0))
    while f < f1 - 6:
        for S in ("L", "R"):
            ch.hand(S, f, ch.M(S, rng.uniform(0.11, 0.24), rng.uniform(-0.32, -0.20), rng.uniform(0.84, 1.00)))
            ch.curl(S, f, rng.uniform(0.15, 0.45))
        ch.head_add[f:min(f1, f + 9), 0] += rng.uniform(-0.05, 0.07)
        f += int(rng.uniform(0.45, 0.75) * ch.fps)
    _sit_base(ch, f1)


def act_sit_shrug(ch, f0, f1, ctx):
    """Seated defensive shrug: both hands spread palms-up above table, head tilted."""
    f = f0 + T_IN
    _sit_base(ch, f)
    ch.rot("spine", f, (-0.04, 0.0, 0.0))
    for S in ("L", "R"):
        ch.hand(S, f, ch.M(S, 0.26, -0.24, 0.92))
        ch.curl(S, f, 0.08)
    ch.head_add[f:f1, 2] += 0.14
    _sit_base(ch, f1)
    for S in ("L", "R"):
        ch.hand(S, f1, ch.M(S, 0.27, -0.23, 0.93))


def act_sit_write(ch, f0, f1, ctx, prop=None, offset=None):
    """Seated officer writing notes in notebook on table."""
    f = f0 + T_IN
    _sit_base(ch, f)
    if prop is not None:
        ch.attach(prop, "R", f0, f_off=f1, offset=offset)
    ch.rot("spine", f, (0.14, 0.0, 0.0))
    ch.hand("L", f, ch.M("L", 0.12, -0.32, 0.80))
    ch.curl("L", f, 0.40)
    k = 0
    while f < f1 - 4:
        dx = 0.025 if (k % 2 == 0) else -0.025
        dy = -0.31 if (k % 3 == 0) else -0.35
        ch.hand("R", f, ch.M("R", 0.08 + dx, dy, 0.79))
        ch.curl("R", f, 0.85)
        f += 6
        k += 1
    _sit_base(ch, f1)


def act_sit_stamp(ch, f0, f1, ctx):
    """Prosecutor seated at desk raising stamp high and slamming down onto case file."""
    f = f0 + T_IN
    _sit_base(ch, f)
    ch.rot("spine", f, (0.04, 0.0, 0.0))
    ch.hand("L", f, ch.M("L", 0.16, -0.30, 0.80))
    ch.curl("L", f, 0.35)
    f_up = min(f1 - 8, f + 12)
    f_hit = min(f1 - 2, f_up + 5)
    ch.hand("R", f_up, ch.M("R", 0.10, -0.28, 1.12))
    ch.curl("R", f_up, 0.88)
    ch.hand("R", f_hit, ch.M("R", 0.06, -0.36, 0.78), "LINEAR")
    ch.rot("spine", f_hit, (0.18, 0.0, 0.0))
    ch.hand("R", f1, ch.M("R", 0.06, -0.36, 0.78))


def act_sit_inspect(ch, f0, f1, ctx, prop=None, offset=None):
    """Prosecutor inspecting file with magnifying glass then closing folder decisively."""
    f = f0 + T_IN
    _sit_base(ch, f)
    if prop is not None:
        f_rel = min(f1 - 8, f0 + max(16, int((f1 - f0) * 0.6)))
        ch.attach(prop, "R", f0, f_off=f_rel, offset=offset)
    else:
        f_rel = f0 + 20
    ch.rot("spine", f, (0.14, 0.0, 0.0))
    ch.hand("L", f, ch.M("L", 0.18, -0.30, 0.79))
    ch.curl("L", f, 0.45)
    ch.hand("R", f, ch.M("R", 0.06, -0.34, 0.90))
    ch.curl("R", f, 0.88)
    ch.hand("R", f_rel - 4, ch.M("R", 0.14, -0.32, 0.88))
    # decisively bring hands together to close folder
    ch.hand("R", min(f1, f_rel + 6), ch.M("R", 0.04, -0.34, 0.78))
    ch.hand("L", min(f1, f_rel + 6), ch.M("L", 0.04, -0.34, 0.78))
    ch.rot("spine", min(f1, f_rel + 6), (0.04, 0.0, 0.0))


def act_walk_briefcase(ch, f0, f1, ctx, to=None, face_yaw=None, speed=0.95, prop=None, offset=None):
    """Walk while carrying a briefcase in the right hand."""
    if prop is not None:
        ch.attach(prop, "R", f0, f_off=f1, offset=offset)
    ch.hand("R", f0, ch.M("R", 0.24, -0.02, 0.56))
    ch.curl("R", f0, 0.90)
    act_walk(ch, f0, f1, ctx, to=to, face_yaw=face_yaw, speed=speed, keep=("R",))


ACTIONS = {"idle": act_idle, "talk": act_talk, "point": act_point, "think": act_think, "phone": act_phone,
           "hold": act_hold, "salute": act_salute, "shock": act_shock, "wave": act_wave, "slam": act_slam,
           "nod": act_nod, "walk": act_walk, "pocket_grab": act_pocket_grab,
           "cuffed": act_cuffed, "escort": act_escort, "argue": act_argue, "grab_collar": act_grab_collar,
           "recoil": act_recoil, "knife_threat": act_knife_threat, "place_knife": act_place_knife,
           "sit_nervous": act_sit_nervous, "sit_talk": act_sit_talk, "sit_shrug": act_sit_shrug,
           "sit_write": act_sit_write, "sit_stamp": act_sit_stamp, "sit_inspect": act_sit_inspect,
           "walk_briefcase": act_walk_briefcase}
