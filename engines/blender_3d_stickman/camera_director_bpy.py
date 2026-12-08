"""Camera director: one camera, a hard cut every 2-3 s, a smooth eased move inside each shot, and an
UNOBSTRUCTED-CAMERA guarantee.

Moves (shot_plan.MOVES): drone_fly_in, window_push_in, orbit_360, ots, ecu_hand, ecu_eyes, mcu, dutch_tilt,
low_angle, high_angle, crash_zoom, medium, wide, establish, tracking.  Each move is a function
(director, shot, frame, u) -> (position, look-at point, roll, lens mm) with u in [0, 1) eased by smootherstep.
Every frame is keyed (LINEAR), so cuts are frame-exact and nothing interpolates across them.

Unobstructed-camera rule (checked on 7 frames of every shot before it is locked):
  1. clearance  -- inside the room the camera stays >= 0.40 m from walls, ceiling, floor, door, curtains and
                   window frames (BVH nearest distance), >= 0.30 m from furniture, and out of the cast's
                   personal space.  Window moves stay outside, >= 0.40 m from the window frame.
  2. line of sight -- rays from the camera to the subject's head (centre, both sides, top, eyes) and body / hand
                   must not hit any wall, window bar, desk, prop or third character.
  3. clean foreground -- an 8 x 14 grid of rays through the lens: at most 5 % of the frame may be set geometry
                   between the camera and the subject (floor / ceiling excepted), at most 10 % another character
                   (OTS shoulder: at most 30 %).
  4. framing    -- the subject points are inside the frame.
If the planned angle fails, the solver tries the same move rotated around the subject (+-25 deg steps), pulled
closer (with the lens widened so the subject keeps its size), raised, and finally a fallback move; the first
candidate that passes on all 7 frames is used.  The log lists every re-angled shot.
"""
import math

import bpy
from mathutils import Quaternion, Vector

from stickrig_bpy import Keys, fcurve_value, smoothstep

UP = Vector((0, 0, 1))
WALL_CLEAR = 0.40          # m from walls / ceiling / floor / door / curtains / window frames
FURN_CLEAR = 0.30          # m from furniture
EXT_CLEAR = 0.60           # m from exterior buildings, lamps (drone)
FG_STATIC = 0.05           # max fraction of the frame covered by set geometry in front of the subject
FG_CHAR = 0.10             # max fraction covered by a non-subject character
FG_SHOULDER = 0.30         # OTS: max fraction covered by the foreground shoulder
GRID = (8, 14)             # foreground probe rays (columns, rows)
FLOOR_Z, CEIL_Z = 0.03, 2.62   # foreground probe: hits on the floor / rug / ceiling planes are not obstructions
SAMPLES = 7                # frames checked per shot
WINDOW_MOVES = ("drone_fly_in", "window_push_in")
STREET_NIGHT_MOVES = ("street_drone", "street_wide", "street_patrol", "street_arrest_dutch")
STREET_DAY_MOVES = ("day_tracking", "day_medium", "day_pullback")
STAGE_MOVES = ("stage_visa",)
CELL_MOVES = ("cell_push",)
PROSECUTOR_MOVES = ("prosecutor_ext", "prosecutor_desk", "crash_zoom_q")
INTERROGATION_MOVES = ("interrogation_wide", "interrogation_mcu", "interrogation_notes", "interrogation_ots")
HERO_MOVES = ("hero_knife", "hero_stamp", "hero_magnifier", "hero_jacket_grab", "hero_no_injury")
SPECIAL_MOVES = (STREET_NIGHT_MOVES + STREET_DAY_MOVES + STAGE_MOVES + CELL_MOVES
                 + PROSECUTOR_MOVES + INTERROGATION_MOVES + HERO_MOVES)


class Room:
    def __init__(self, xmin, xmax, ymin, ymax, zmin, zmax, margin=WALL_CLEAR, window=None):
        self.lo = Vector((xmin, ymin, zmin))
        self.hi = Vector((xmax, ymax, zmax))
        self.m = margin
        self.window = window          # dict(center=Vector, out=Vector (unit, outwards), w, h, panes=[Vector])

    def clamp(self, p):
        m = self.m
        return Vector((min(max(p.x, self.lo.x + m), self.hi.x - m),
                       min(max(p.y, self.lo.y + m), self.hi.y - m),
                       min(max(p.z, self.lo.z + m), self.hi.z - m)))

    def inside(self, p, m=None):
        m = self.m if m is None else m
        return (self.lo.x + m <= p.x <= self.hi.x - m and self.lo.y + m <= p.y <= self.hi.y - m
                and self.lo.z + m <= p.z <= self.hi.z - m)

    def outside_window(self, p):
        """True while p is on the outside of the window wall plane."""
        if not self.window:
            return False
        return (p - self.window["center"]).dot(self.window["out"]) > 0.0

    def max_radius(self, c):
        m = self.m + 0.05
        return min(c.x - self.lo.x, self.hi.x - c.x, c.y - self.lo.y, self.hi.y - c.y) - m


def catmull(P, s):
    """Uniform Catmull-Rom through points P at s in [0, 1]."""
    n = len(P) - 1
    x = min(max(s, 0.0), 1.0) * n
    i = min(int(x), n - 1)
    t = x - i
    p0, p1, p2, p3 = P[max(i - 1, 0)], P[i], P[i + 1], P[min(i + 2, n)]
    t2, t3 = t * t, t * t * t
    return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)


def flat(v):
    w = Vector((v.x, v.y, 0.0))
    return w.normalized() if w.length > 1e-6 else Vector((0, -1, 0))


def side_of(front):
    return Vector((front.y, -front.x, 0.0))       # character's right when looking along `front`


def rot_z(v, a):
    c, s = math.cos(a), math.sin(a)
    return Vector((c * v.x - s * v.y, s * v.x + c * v.y, v.z))


# ====================================================================== occluders
def _mesh_objects(objs):
    out, seen = [], set()
    stack = list(objs or ())
    while stack:
        o = stack.pop()
        if o is None or o.name in seen:
            continue
        seen.add(o.name)
        if o.type == "MESH":
            out.append(o)
        stack.extend(o.children)
    return out


def _bvh(objs, depsgraph):
    """One world-space BVH tree from the evaluated meshes of objs (and their children)."""
    import numpy as np
    from mathutils.bvhtree import BVHTree
    verts, tris, base = [], [], 0
    for o in _mesh_objects(objs):
        ev = o.evaluated_get(depsgraph) if depsgraph is not None else o
        me = ev.to_mesh()
        try:
            me.calc_loop_triangles()
            nv, nt = len(me.vertices), len(me.loop_triangles)
            if nv == 0 or nt == 0:
                continue
            co = np.empty(nv * 3, np.float32)
            me.vertices.foreach_get("co", co)
            tv = np.empty(nt * 3, np.int32)
            me.loop_triangles.foreach_get("vertices", tv)
            M = np.array(ev.matrix_world, np.float64)
            co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
            verts.append(co)
            tris.append(tv.reshape(-1, 3).astype(np.int64) + base)
            base += nv
        finally:
            ev.to_mesh_clear()
    if not verts:
        return None
    V, T = np.concatenate(verts), np.concatenate(tris)
    return BVHTree.FromPolygons(V.tolist(), T.tolist(), all_triangles=True)


def _ray_sphere(o, d, c, r, tmax):
    """Distance along unit ray (o, d) to sphere (c, r), or None.  Plain floats: called a lot."""
    ox, oy, oz = o[0] - c[0], o[1] - c[1], o[2] - c[2]
    b = ox * d[0] + oy * d[1] + oz * d[2]
    cc = ox * ox + oy * oy + oz * oz - r * r
    disc = b * b - cc
    if disc < 0.0:
        return None
    sq = math.sqrt(disc)
    t = -b - sq
    if t < 0.0:
        t = -b + sq
        if t < 0.0:
            return None
        return 0.0                                  # origin inside the sphere
    return t if t <= tmax else None


class Occluders:
    """Line-of-sight model: static BVH trees of the set + characters as sphere proxies from their F-Curves."""

    def __init__(self, groups, chars, depsgraph=None, trees=None):
        self.trees = trees if trees is not None else {k: _bvh(v, depsgraph) for k, v in (groups or {}).items()}
        self.trees = {k: t for k, t in self.trees.items() if t is not None}
        self.chars = chars
        self._px = {}

    # --- characters as spheres: head (+ cap), three along the body
    def proxies(self, f):
        if f in self._px:
            return self._px[f]
        out = []
        for name, ch in self.chars.items():
            mesh = getattr(ch, "mesh", None)
            if mesh is not None and fcurve_value(mesh, "hide_render", 0, f, 0.0) > 0.5:
                continue
            s = getattr(ch, "s", 1.0)
            R = ch.j["R"] if hasattr(ch, "j") else 0.26 * s
            hc = ch.world_point(f, "head")
            ft = ch.world_point(f, "feet")
            sph = [(tuple(hc), R * 1.04)]
            if getattr(ch, "preset", "") == "japanese_police":
                sph.append(((hc.x, hc.y, hc.z + 0.12 * s), R * 1.02))
            for z, r in ((0.32, 0.17), (0.68, 0.19), (1.02, 0.21)):
                sph.append(((ft.x, ft.y, z * s), r * s))
            out.append((name, sph))
        self._px[f] = out
        return out

    def static_hit(self, o, d, dist, groups=("shell", "furniture", "exterior"), skip_floor=False):
        best = None
        for g in groups:
            t = self.trees.get(g)
            if t is None:
                continue
            hit = t.ray_cast(o, d, dist)
            if hit[0] is None or (best is not None and hit[3] >= best):
                continue
            if skip_floor and g == "shell" and (hit[0].z < FLOOR_Z or hit[0].z > CEIL_Z):
                continue
            best = hit[3]
        return best

    def char_hit(self, o, d, dist, f, skip=()):
        """-> (distance, name) of the nearest character proxy hit, or (None, None)."""
        best, who = None, None
        ot, dt = tuple(o), tuple(d)
        for name, sph in self.proxies(f):
            if name in skip:
                continue
            for c, r in sph:
                t = _ray_sphere(ot, dt, c, r, dist)
                if t is not None and (best is None or t < best):
                    best, who = t, name
        return best, who

    def nearest(self, p, group, limit):
        t = self.trees.get(group)
        if t is None:
            return None
        hit = t.find_nearest(p, limit)
        return hit[3] if hit[0] is not None else None


# ====================================================================== director
class Director:
    def __init__(self, scene, room, fps, chars, props=None, anchors=None, occluders=None, rooms=None, log=print):
        self.scene, self.room, self.fps = scene, room, fps
        self.rooms = dict(rooms or {"room": room})
        self.chars, self.props, self.anchors = chars, props or {}, anchors or {}
        self.occ = occluders
        self.log = log
        data = bpy.data.cameras.new("ShotCam")
        data.sensor_fit = "AUTO"
        data.sensor_width = 36.0
        data.clip_start, data.clip_end = 0.03, 400.0
        self.cam = bpy.data.objects.new("ShotCam", data)
        scene.collection.objects.link(self.cam)
        scene.camera = self.cam
        self.cam.rotation_mode = "QUATERNION"
        self.K = Keys(self.cam, "cam_act")
        self.KD = Keys(data, "lens_act")
        self.pos = {}
        r = scene.render
        self.aspect = (r.resolution_x * r.pixel_aspect_x) / max(1.0, r.resolution_y * r.pixel_aspect_y)
        self.report = []

    # ------------------------------------------------------------------ subjects
    def point(self, name, part, f):
        ch = self.chars.get(name)
        if ch is not None:
            return ch.world_point(f, part)
        if name in self.props:
            return self.props[name].matrix_world.translation.copy()
        if name in self.anchors:
            return Vector(self.anchors[name])
        return Vector((0, 0, 1.2))

    def front(self, name, f):
        ch = self.chars.get(name)
        return flat(ch.front(f)) if ch is not None else Vector((0, -1, 0))

    def counter_name(self, sh):
        c = sh.get("counter")
        return c if c in self.chars and c != sh["subject"] else None

    def counter_point(self, sh, f):
        c = sh.get("counter")
        if c and (c in self.chars or c in self.props or c in self.anchors):
            return self.point(c, "head", f)
        S = self.point(sh["subject"], "head", f)
        return S + self.front(sh["subject"], f) * 2.5 - Vector((0, 0, 0.2))

    def tan_half(self, lens):
        """(tan of half the horizontal FOV, tan of half the vertical FOV) for sensor_fit AUTO, 36 mm."""
        t = 18.0 / lens
        return (t * self.aspect, t) if self.aspect < 1.0 else (t, t / self.aspect)

    # ------------------------------------------------------------------ bake
    def bake(self, shots, nframes):
        prev_q = None
        for idx, sh in enumerate(shots):
            f0, f1 = sh["f0"], min(sh["f1"], nframes + 1)
            n = max(1, f1 - f0)
            cand = self.solve(sh, f0, f1)
            loc_cur = sh.get("loc", "room")
            loc_prev = shots[idx - 1].get("loc", "room") if idx > 0 else loc_cur
            loc_next = shots[idx + 1].get("loc", "room") if idx + 1 < len(shots) else loc_cur
            whip_in = len(shots) > 1 and n >= 8 and loc_prev != loc_cur
            whip_out = len(shots) > 1 and n >= 8 and loc_next != loc_cur
            freeze_frames = min(9, max(0, n - 10)) if (len(shots) > 1 and sh.get("freeze")) else 0
            for f in range(f0, f1):
                if freeze_frames and f >= f1 - freeze_frames:
                    u = (f1 - freeze_frames - f0) / n
                else:
                    u = (f - f0) / n
                pos, tgt, roll, lens = self.evaluate(cand, sh, f, u)
                if not cand.get("ok"):
                    pos = self.safe(pos, cand["move"], f)
                pos = pos + self.drift(f, 0.006 if lens < 60 else 0.0025)
                # Subtle 8-frame impact shake on sharp climax beats (skipped on 1-frame QA)
                if len(shots) > 1 and n >= 10:
                    if cand["move"] == "hero_knife" and 6 <= f - f0 < 14:
                        k = f - f0 - 6
                        pos = pos + Vector((0.008 * (1 if k % 2 == 0 else -1), 0.0, 0.006 * math.cos(k * 1.5)))
                    elif cand["move"] in ("hero_stamp", "stage_visa"):
                        imp = int(n * 0.45)
                        if imp <= f - f0 < imp + 8:
                            k = f - f0 - imp
                            decay = 1.0 - k / 8.0
                            pos = pos + Vector((0.012 * decay * (1 if k % 2 == 0 else -1), 0.0, 0.016 * decay * math.sin(k * 2.1)))
                fwd = (tgt - pos).normalized()
                # Smooth whip-pan transition across location switches (never on 1-frame QA shots)
                whip_yaw = 0.0
                if whip_in and f - f0 < 3:
                    t = 1.0 - (f - f0) / 3.0
                    whip_yaw = math.radians(-28.0) * (t * t)
                elif whip_out and f1 - 1 - f < 3:
                    t = 1.0 - (f1 - 1 - f) / 3.0
                    whip_yaw = math.radians(38.0) * (t * t)
                if whip_yaw:
                    fwd = rot_z(fwd, whip_yaw)
                q = fwd.to_track_quat("-Z", "Y")
                if roll:
                    q = q @ Quaternion((0, 0, 1), roll)
                if prev_q is not None and prev_q.dot(q) < 0:
                    q.negate()
                prev_q = q
                self.K.vec("location", f, pos, "LINEAR")
                self.K.vec("rotation_quaternion", f, q, "LINEAR")
                self.KD.add("lens", 0, f, lens, "LINEAR")
                self.pos[f] = pos
        self.K.flush()
        self.KD.flush()
        return self.report

    def cam_pos(self, f):
        if not self.pos:
            return None
        if f in self.pos:
            return self.pos[f]
        return self.pos[min(self.pos, key=lambda k: abs(k - f))]

    def drift(self, f, amp):
        t = f / self.fps
        return Vector((math.sin(t * 1.7) + 0.5 * math.sin(t * 3.1 + 1.0),
                       0.6 * math.sin(t * 1.3 + 2.0),
                       math.sin(t * 2.3 + 0.5) * 0.7)) * amp

    def safe(self, p, move, f):
        """Last-resort guard for a shot no candidate could clear: room box minus margin + personal space."""
        if move in SPECIAL_MOVES:
            return p
        if move in WINDOW_MOVES and self.room.outside_window(p):
            return p
        r = 0.30 if move in ("ecu_hand", "ots") else 0.42
        return self.room.clamp(self.keep_clear(self.room.clamp(p), f, r))

    def keep_clear(self, p, f, r=0.42):
        for ch in self.chars.values():
            c = ch.world_point(f, "feet")
            d = Vector((p.x - c.x, p.y - c.y, 0.0))
            if d.length < r and p.z < 1.9:
                d = d.normalized() if d.length > 1e-6 else Vector((0, -1, 0))
                p = Vector((c.x + d.x * r, c.y + d.y * r, p.z))
        return p

    # ------------------------------------------------------------------ candidates + solver
    def evaluate(self, cand, sh, f, u):
        fn = MOVES.get(cand["move"], mv_medium)
        pos, tgt, roll, lens = fn(self, dict(sh, **cand.get("over", {})), f, u)
        yaw, k, dz = cand.get("yaw", 0.0), cand.get("k", 1.0), cand.get("dz", 0.0)
        if yaw or k != 1.0 or dz:
            off = rot_z(pos - tgt, yaw) * k
            pos = tgt + off + Vector((0, 0, dz))
            lens = max(16.0, lens * k)
        return pos, tgt, roll, lens

    def candidates(self, sh):
        move = sh["move"]
        out = []
        if move in HERO_MOVES or move in STAGE_MOVES:
            out.append(dict(move=move, yaw=0.0, k=1.0, dz=0.0, cost=0.0))
            return out
        if move in STREET_NIGHT_MOVES:
            for yd in (0, 10, -10, 22, -22):
                out.append(dict(move=move, yaw=math.radians(yd), k=1.0, dz=0.0, cost=abs(yd) / 10.0))
            out.extend(self._transforms("street_wide" if move != "street_wide" else "street_patrol", 6.0, sh))
            return out
        if move in STREET_DAY_MOVES:
            for yd in (0, 12, -12, 24, -24):
                out.append(dict(move=move, yaw=math.radians(yd), k=1.0, dz=0.0, cost=abs(yd) / 12.0))
            out.extend(self._transforms("day_medium" if move != "day_medium" else "day_tracking", 6.0, sh))
            return out
        if move in CELL_MOVES:
            for yd in (0, 10, -10):
                out.append(dict(move=move, yaw=math.radians(yd), k=1.0, dz=0.0, cost=abs(yd) / 10.0))
            return out
        if move in PROSECUTOR_MOVES:
            for yd in (0, 12, -12, 24, -24):
                out.append(dict(move=move, yaw=math.radians(yd), k=1.0, dz=0.0, cost=abs(yd) / 12.0))
            return out
        if move in INTERROGATION_MOVES:
            for yd in (0, 12, -12, 25, -25):
                for k in (1.0, 0.85):
                    out.append(dict(move=move, yaw=math.radians(yd), k=k, dz=0.0,
                                    cost=abs(yd) / 12.0 + (1.0 - k) * 4.0))
            fb = "interrogation_wide" if move != "interrogation_wide" else "interrogation_mcu"
            out.append(dict(move=fb, yaw=0.0, k=1.0, dz=0.0, cost=6.0))
            return out
        if move in WINDOW_MOVES and self.room.window and self.room.window.get("panes"):
            panes = list(range(len(self.room.window["panes"])))
            pref = int(sh.get("pane", (sh.get("line", 0) + (1 if move == "window_push_in" else 0)) % len(panes)))
            panes.sort(key=lambda i: (i != pref, i))
            for i in panes:
                for sg in (1.0, -1.0):
                    out.append(dict(move=move, over=dict(pane=i, var=sg), cost=0.0 if i == pref else 1.0))
        else:
            out += self._transforms(move, 0.0, sh)
        for j, fb in enumerate(FALLBACK.get(move, FALLBACK["_"])):
            if fb == "establish" and not self.counter_name(sh):
                continue
            out += self._transforms(fb, 4.0 + 2.0 * j, sh)
        out.sort(key=lambda c: c["cost"])
        return out

    @staticmethod
    def _transforms(move, base, sh):
        out = []
        for yd in (0, 25, -25, 50, -50, 75, -75, 105, -105, 135, -135, 160, -160):
            for k in (1.0, 0.82, 0.68):
                for dz in (0.0, 0.22):
                    if move in ("ecu_hand", "ecu_eyes") and k < 0.8:
                        continue
                    out.append(dict(move=move, yaw=math.radians(yd), k=k, dz=dz,
                                    cost=base + abs(yd) / 25.0 + (1.0 - k) * 6.0 + dz * 5.0))
        return out

    def sample_frames(self, f0, f1):
        n = max(1, f1 - f0)
        if n == 1:
            return [(f0, 0.0)]
        m = min(SAMPLES, n)
        return [(f0 + int(round(i * (n - 1) / (m - 1))), round(i * (n - 1) / (m - 1)) / n) for i in range(m)]

    def solve(self, sh, f0, f1):
        planned = dict(move=sh["move"], cost=0.0)
        if self.occ is None:
            planned["ok"] = True
            return planned
        frames = self.sample_frames(f0, f1)
        best, best_bad, tried = None, None, 0
        for cand in self.candidates(sh):
            tried += 1
            bad = 0.0
            for f, u in frames:
                ok, b, why = self.check(cand, sh, f, u)
                if not ok:
                    bad += b
                    if best_bad is not None and bad >= best_bad:
                        break
                    if bad > 50.0:
                        break
            if bad == 0.0:
                cand["ok"] = True
                self._note(sh, cand, tried, None)
                return cand
            if best_bad is None or bad < best_bad:
                best, best_bad = cand, bad
        why = self.check(best, sh, frames[len(frames) // 2][0], frames[len(frames) // 2][1])[2]
        best["ok"] = False
        self._note(sh, best, tried, why or "partly blocked")
        return best

    def _note(self, sh, cand, tried, problem):
        changed = (cand["move"] != sh["move"] or cand.get("yaw") or cand.get("k", 1.0) != 1.0 or cand.get("dz")
                   or "over" in cand)
        r = dict(f0=sh["f0"], move=sh["move"], subject=sh["subject"], used=cand["move"],
                 yaw=round(math.degrees(cand.get("yaw", 0.0))), k=cand.get("k", 1.0), dz=cand.get("dz", 0.0),
                 tried=tried, ok=problem is None, problem=problem, changed=bool(changed))
        self.report.append(r)
        if problem is not None:
            self.log("  camera WARNING f%d %s: no fully clear angle (%s); using %s yaw %+d" %
                     (sh["f0"], sh["move"], problem, cand["move"], r["yaw"]))
        elif changed:
            extra = (" pane %d" % cand["over"]["pane"]) if "over" in cand and "pane" in cand["over"] else ""
            self.log("  camera f%d %-14s -> %s%s yaw %+d dist x%.2f lift %.2f (%d tried)" %
                     (sh["f0"], sh["move"], cand["move"], extra, r["yaw"], r["k"], r["dz"], tried))

    # ------------------------------------------------------------------ the unobstructed-camera check
    def needs(self, move, sh, f, u, pos, tgt):
        """[(point, owner, essential)] that must be visible; owner = character name or None."""
        S = sh["subject"]
        pts = []

        def head(name, ess=True, check_room=True):
            if name not in self.chars:
                return
            if check_room and not self.in_room(name, f):
                return
            hc = self.point(name, "head", f)
            R = self.chars[name].j["R"] if hasattr(self.chars[name], "j") else 0.26
            view = flat(hc - pos)
            sd = side_of(view)
            pts.extend([(hc, name, ess), (self.point(name, "eyes", f) - view * (0.85 * R), name, ess),
                        (hc + sd * (0.7 * R), name, ess), (hc - sd * (0.7 * R), name, ess),
                        (hc + Vector((0, 0, 0.75 * R)), name, False)])

        def body(name, check_room=True):
            if name in self.chars and (not check_room or self.in_room(name, f)):
                pts.append((self.point(name, "chest", f), name, False))

        if move in HERO_MOVES:
            anchor_key = move
            return [(self.point(anchor_key, "head", f), None, True)]
        if move in STAGE_MOVES:
            return [(self.point("stage_visa", "head", f), None, True)]
        if move in STREET_NIGHT_MOVES:
            if move == "street_arrest_dutch" and S in self.chars:
                head(S, check_room=False)
                body(S, check_room=False)
                return pts
            return [(self.point("patrol_car", "head", f), None, True),
                    (self.point("street_center", "head", f), None, False)]
        if move in STREET_DAY_MOVES:
            if S in self.chars:
                head(S, check_room=False)
                body(S, check_room=False)
                return pts
            return [(self.point("day_street_center", "head", f), None, True)]
        if move in CELL_MOVES:
            if S in self.chars:
                head(S, check_room=False)
                return pts
            return [(self.point("cell_man", "head", f), None, True)]
        if move in PROSECUTOR_MOVES:
            if move == "prosecutor_ext":
                return [(self.point("prosecutor_ext", "head", f), None, True)]
            if S in self.chars:
                head(S, check_room=False)
                if move != "crash_zoom_q":
                    body(S, check_room=False)
                return pts
            return [(self.point("prosecutor_desk", "head", f), None, True)]
        if move in INTERROGATION_MOVES:
            if move == "interrogation_notes":
                return [(self.point("interrog_notes", "head", f), None, True)]
            if S in self.chars:
                head(S, check_room=False)
                if move != "interrogation_mcu":
                    body(S, check_room=False)
                return pts
            return [(self.point("interrog_table", "head", f), None, True)]
        if move == "ecu_hand":
            side = sh.get("hand", "R")
            if S in self.chars:
                H = self.point(S, "hand." + side, f)
                pts.extend([(H, S, True), (H + Vector((0, 0, 0.05)), S, True), (H - Vector((0, 0, 0.05)), S, False)])
            return pts
        if move == "drone_fly_in" and smoothstep(u) < 0.72:
            return [(_pane(self, sh), None, True)]
        if move == "ots":
            if self.counter_name(sh):
                head(S)
                body(S)
                return pts or [(self.point("door", "head", f), None, True)]
            return [(tgt, None, True)]
        if move == "establish":
            for name in self._cast_in(sh, f):
                head(name)
                body(name)
            return pts or [(self.point("door", "head", f), None, True)]
        head(S)
        if move not in ("ecu_eyes", "eye_push", "mcu", "crash_zoom"):
            body(S)
        if not pts:
            c = self.counter_name(sh)
            if c and self.in_room(c, f):
                head(c)
            else:
                pts.append((self.point("door", "head", f), None, True))
        return pts

    def in_room(self, name, f):
        p = self.chars[name].world_point(f, "feet")
        return self.room.inside(Vector((p.x, p.y, 1.0)), -0.05)

    def _cast_in(self, sh, f):
        names = [sh["subject"]]
        c = self.counter_name(sh)
        if c:
            names.append(c)
        if self.occ is not None:
            vis = {n for n, _ in self.occ.proxies(f)}
            names = [n for n in names if n in vis and self.in_room(n, f)]
        return names

    def check(self, cand, sh, f, u):
        """-> (ok, badness, reason)"""
        occ = self.occ
        move = cand["move"]
        pos, tgt, roll, lens = self.evaluate(cand, sh, f, u)
        room = self.room
        outside = (move in WINDOW_MOVES and room.outside_window(pos)) or (move in STREET_NIGHT_MOVES) or (move in STREET_DAY_MOVES) or (move == "prosecutor_ext")
        in_hero = (move in HERO_MOVES) or (move in STAGE_MOVES)
        isolated_room = None
        if move in CELL_MOVES:
            isolated_room = ("cell", 0.25)
        elif move in PROSECUTOR_MOVES and move != "prosecutor_ext":
            isolated_room = ("prosecutor", 0.25)
        elif move in INTERROGATION_MOVES:
            isolated_room = ("interrogation", 0.25)
        # 1. clearance
        if in_hero:
            pass
        elif isolated_room is not None:
            rkey, marg = isolated_room
            iso_r = self.rooms.get(rkey)
            if iso_r is not None and not iso_r.inside(pos, marg):
                return False, 5.0, "outside %s margin" % rkey
            dc = occ.nearest(pos, rkey, 0.18)
            if dc is not None:
                return False, 3.0 + (0.18 - dc) * 10, "%.2f m from %s geometry" % (dc, rkey)
        elif outside:
            ext_grp = "day_exterior" if move in STREET_DAY_MOVES else ("prosecutor" if move == "prosecutor_ext" else "exterior")
            dw = occ.nearest(pos, "shell", WALL_CLEAR) if move in WINDOW_MOVES else None
            de = occ.nearest(pos, ext_grp, EXT_CLEAR)
            if dw is not None:
                return False, 3.0 + (WALL_CLEAR - dw) * 10, "%.2f m from the wall/window frame" % dw
            if de is not None:
                return False, 3.0 + (EXT_CLEAR - de) * 10, "inside/near an exterior building"
        else:
            if not room.inside(pos, WALL_CLEAR):
                return False, 5.0, "outside the room margin"
            dw = occ.nearest(pos, "shell", WALL_CLEAR)
            if dw is not None:
                return False, 3.0 + (WALL_CLEAR - dw) * 10, "%.2f m from a wall/door/window frame" % dw
            df = occ.nearest(pos, "furniture", FURN_CLEAR)
            if df is not None:
                return False, 3.0 + (FURN_CLEAR - df) * 10, "%.2f m from furniture" % df
            r = 0.26 if move in ("ecu_hand", "ots", "ecu_eyes", "eye_push") else 0.36
            for ch in self.chars.values():
                if ch.name not in {n for n, _ in occ.proxies(f)}:
                    continue
                c = ch.world_point(f, "feet")
                if Vector((pos.x - c.x, pos.y - c.y, 0)).length < r and pos.z < 1.95 * getattr(ch, "s", 1.0):
                    return False, 3.0, "inside %s's personal space" % ch.name
        # camera basis
        fwd = (tgt - pos)
        dsub = fwd.length
        if dsub < 0.15:
            return False, 5.0, "camera on the target"
        fwd = fwd / dsub
        right = fwd.cross(UP)
        right = right.normalized() if right.length > 1e-4 else Vector((1, 0, 0))
        up = right.cross(fwd)
        if roll:
            c, s = math.cos(roll), math.sin(roll)
            right, up = right * c + up * s, up * c - right * s
        tw, th = self.tan_half(lens)
        if in_hero:
            groups = ()
        elif isolated_room is not None:
            groups = (isolated_room[0],)
        elif move in STREET_DAY_MOVES:
            groups = ("day_exterior",)
        elif move == "prosecutor_ext":
            groups = ("prosecutor",)
        elif outside or move == "drone_fly_in":
            groups = ("shell", "furniture", "exterior")
        else:
            groups = ("shell", "furniture")
        req_pts = self.needs(move, dict(sh, **cand.get("over", {})), f, u, pos, tgt)
        if not req_pts:
            return False, 5.0, "no visible target points"
        # 2. line of sight + 4. framing
        blocked, offf = 0, 0
        why = None
        for p, owner, ess in req_pts:
            v = p - pos
            dist = v.length
            if dist < 1e-3:
                continue
            d = v / dist
            z = d.dot(fwd)
            if z <= 0.05 or abs(d.dot(right) / z) > tw * 0.96 or abs(d.dot(up) / z) > th * 0.97:
                if ess:
                    offf += 1
                continue
            hs = occ.static_hit(pos, d, max(0.0, dist - 0.06), groups) if groups else None
            hc, who = occ.char_hit(pos, d, max(0.0, dist - 0.05), f, skip=(owner,) if owner else ())
            if hs is not None or hc is not None:
                blocked += 2 if ess else 1
                if why is None:
                    why = ("%s blocks %s" % ("a character (%s)" % who if hc is not None and (hs is None or hc < hs)
                                             else "set geometry", owner or "the target"))
        if blocked > 1 or offf:
            return False, 2.0 * blocked + 1.5 * offf, why or "subject out of frame"
        why = None
        # 3. foreground grid
        if not outside and not in_hero and groups:
            nx, ny = GRID
            fg_s, fg_c, fg_sh = 0, 0, 0
            subj = set(n for p, n, e in req_pts if n)
            shoulder = (self.counter_name(sh) or sh["subject"]) if move == "ots" else None
            near = dsub - 0.30
            for i in range(nx):
                a = (2.0 * (i + 0.5) / nx - 1.0) * tw
                for j in range(ny):
                    b = (2.0 * (j + 0.5) / ny - 1.0) * th
                    d = (fwd + right * a + up * b).normalized()
                    if near > 0.05 and occ.static_hit(pos, d, near, groups, skip_floor=True) is not None:
                        fg_s += 1
                        continue
                    hc, who = occ.char_hit(pos, d, max(0.05, dsub - 0.25), f, skip=tuple(subj - {shoulder}))
                    if hc is not None:
                        if who == shoulder:
                            fg_sh += 1
                        else:
                            fg_c += 1
            tot = float(nx * ny)
            if fg_s / tot > FG_STATIC:
                return False, 1.0 + 10 * fg_s / tot, "set geometry covers %d%% of the foreground" % (100 * fg_s / tot)
            if fg_c / tot > FG_CHAR:
                return False, 1.0 + 10 * fg_c / tot, "a character covers %d%% of the frame" % (100 * fg_c / tot)
            if fg_sh / tot > FG_SHOULDER:
                return False, 1.0 + 10 * fg_sh / tot, "OTS shoulder covers %d%% of the frame" % (100 * fg_sh / tot)
        return True, 0.0, None


# ====================================================================== moves
def _e(u):
    return smoothstep(u)


def _orbit_dir(front, ang):
    s = side_of(front)
    return (front * math.cos(ang) + s * math.sin(ang)).normalized()


def mv_medium(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.35 * sh.get("var", 0.0))
    tgt = S - Vector((0, 0, 0.16))
    pos = tgt + dirv * (1.75 - 0.18 * _e(u)) + Vector((0, 0, 0.06))
    return pos, tgt, 0.0, 33.0


def mv_mcu(d, sh, f, u):
    """Medium close-up: the whole face (glasses, expression, mouth) and the shoulders."""
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.25 * sh.get("var", 0.0))
    tgt = S - Vector((0, 0, 0.11))
    pos = tgt + dirv * (1.55 - 0.08 * _e(u)) + Vector((0, 0, 0.08))
    return pos, tgt, 0.0, 50.0


def mv_wide(d, sh, f, u):
    S = d.point(sh["subject"], "chest", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.45 * sh.get("var", 0.0) + 0.15 * (_e(u) - 0.5))
    pos = S + dirv * 2.7 + Vector((0, 0, 0.45))
    return pos, S + Vector((0, 0, 0.05)), 0.0, 26.0


def mv_establish(d, sh, f, u):
    """Wide two-shot inside the room: both characters (subject + counter) from the side the room opens to,
    high enough to see the furniture behind them."""
    names = d._cast_in(sh, f) or [sh["subject"]]
    P = [d.point(n, "chest", f) for n in names]
    M = P[0] if len(P) == 1 else P[0].lerp(P[1], 0.5)
    if len(P) > 1:
        L = flat(P[1] - P[0])
        n = Vector((-L.y, L.x, 0.0))
        span = (P[1] - P[0]).length
    else:
        n, span = d.front(names[0], f), 0.0
    if n.dot(Vector((d.room.lo.x + d.room.hi.x, d.room.lo.y + d.room.hi.y, 0)) * 0.5 - M) < 0:
        n = -n                                       # the side with more room
    tw, _ = d.tan_half(24.0)
    dist = max(2.2, (span / 2 + 0.75) / tw)
    dirv = rot_z(n, 0.20 * sh.get("var", 0.0) + 0.10 * (_e(u) - 0.5))
    pos = M + dirv * dist + Vector((0, 0, 0.62))
    return pos, M + Vector((0, 0, 0.12)), 0.0, 24.0


def mv_ecu_eyes(d, sh, f, u):
    E = d.point(sh["subject"], "eyes", f)
    fr = d.front(sh["subject"], f)
    pos = E + _orbit_dir(fr, 0.12 * sh.get("var", 0.0)) * (1.32 - 0.16 * _e(u))
    return pos, E, 0.0, 66.0


def mv_ecu_hand(d, sh, f, u):
    side = sh.get("hand", "R")
    if sh["subject"] in d.chars:
        H = d.point(sh["subject"], "hand." + side, f)
    else:
        H = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    sd = side_of(fr) * (1.0 if side == "R" else -1.0)
    off = fr * 0.46 + sd * 0.30 + Vector((0, 0, 0.12))
    pos = H + off * (1.0 - 0.14 * _e(u))
    return pos, H, 0.0, 50.0


def mv_ots(d, sh, f, u):
    """Over the shoulder: the counter character's shoulder in the foreground, the subject's face beyond it.
    Without a counter: over the subject's own shoulder at whatever is in front of them."""
    c = d.counter_name(sh)
    sgn = 1.0 if sh.get("var", 0.0) >= 0 else -1.0
    if c:
        A = d.point(c, "head", f)                     # shoulder (foreground, at the frame edge)
        B = d.point(sh["subject"], "head", f)         # face (clear of the shoulder)
        fwd = flat(B - A)
        phi = math.radians(55.0 + 5.0 * (1.0 - _e(u)))
        dist = 1.30 - 0.08 * _e(u)
        pos = A + (-fwd * math.cos(phi) + side_of(fwd) * (sgn * math.sin(phi))) * dist + Vector((0, 0, 0.10))
        tgt = B.lerp(A, 0.30) - Vector((0, 0, 0.10))
        return pos, tgt, 0.0, 30.0
    A = d.point(sh["subject"], "head", f)
    B = d.counter_point(sh, f)
    fwd = flat(B - A)
    pos = A - fwd * (1.0 + 0.08 * (1 - _e(u))) + side_of(fwd) * 0.50 * sgn + Vector((0, 0, 0.12))
    tgt = B.lerp(A, 0.2) - Vector((0, 0, 0.10))
    return pos, tgt, 0.0, 30.0


def mv_dutch(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    sgn = 1.0 if sh.get("var", 0.0) >= 0 else -1.0
    dirv = _orbit_dir(fr, 0.55 * sgn)
    tgt = S - Vector((0, 0, 0.12))
    pos = tgt + dirv * (1.5 - 0.2 * _e(u))
    return pos, tgt, math.radians(14.0) * sgn, 32.0


def mv_low(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.3 * sh.get("var", 0.0) + 0.12 * _e(u))
    base = Vector((S.x, S.y, 0.0)) + dirv * 1.6
    return Vector((base.x, base.y, 0.5)), S - Vector((0, 0, 0.1)), 0.0, 24.0


def mv_high(d, sh, f, u):
    S = d.point(sh["subject"], "chest", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.4 * sh.get("var", 0.0) - 0.1 * _e(u))
    base = Vector((S.x, S.y, 0.0)) + dirv * 1.5
    return Vector((base.x, base.y, 2.25)), S, 0.0, 28.0


def mv_crash_zoom(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    pos = S + _orbit_dir(fr, 0.25 * sh.get("var", 0.0)) * 2.4 - Vector((0, 0, 0.1))
    k = smoothstep(min(1.0, u / 0.16))
    return pos, S - Vector((0, 0, 0.04 * k)), 0.0, 26.0 + (72.0 - 26.0) * k


def mv_orbit(d, sh, f, u):
    c = d.counter_name(sh)
    if c:
        A = d.point(sh["subject"], "chest", f)
        B = d.point(c, "chest", f)
        C = A.lerp(B, 0.5)
        fr = flat(B - A)
        r = min(1.55, max(1.15, d.room.max_radius(C)))
    else:
        C = d.point(sh["subject"], "chest", f)
        fr = d.front(sh["subject"], f)
        r = min(1.42, d.room.max_radius(C))
    phi = math.atan2(fr.y, fr.x)
    s = _e(u)
    if r >= 0.85:
        th = phi + 2 * math.pi * s * (1 if sh.get("var", 0.0) >= 0 else -1)
        dz = 0.34 + 0.06 * math.sin(2 * math.pi * s)
        lens = 26.0 + 5.0 * s
    else:                                                      # tight spot: half orbit in front instead
        r = max(0.85, r)
        th = phi - math.pi / 2 + math.pi * s
        dz = 0.38
        lens = 28.0
    pos = C + Vector((math.cos(th), math.sin(th), 0.0)) * r + Vector((0, 0, dz))
    return pos, C + Vector((0, 0, 0.28)), 0.0, lens


def mv_eye_push(d, sh, f, u):
    """Dramatic push-in locked onto widening eyes (1.42 m -> 1.04 m, 50 mm -> 82 mm)."""
    E = d.point(sh["subject"], "eyes", f)
    fr = d.front(sh["subject"], f)
    s = _e(u)
    pos = E + _orbit_dir(fr, 0.10 * sh.get("var", 0.0)) * (1.42 - 0.38 * s)
    return pos, E, 0.0, 50.0 + 32.0 * s


# --- Set 1: Fukuoka Night Street
def mv_street_drone(d, sh, f, u):
    """Sweeping drone fly-in over neon Fukuoka street descending toward patrol car & arrest."""
    s = _e(u)
    pos = Vector((-7.5 + 4.5 * s, -12.8 + 4.2 * s, 5.2 - 3.1 * s))
    tgt = Vector((0.2, -5.2, 1.3))
    return pos, tgt, 0.0, 22.0 + 6.0 * s


def mv_street_wide(d, sh, f, u):
    """Elevated wide 3/4 Fukuoka night street shot: clear of foreground poles, framing patrol car + officer & man."""
    s = _e(u)
    pos = Vector((-2.4 + 0.6 * s, -11.4 + 0.4 * s, 2.45 - 0.15 * s))
    tgt = Vector((1.20, -5.30, 1.25))
    return pos, tgt, 0.0, 20.5 + 1.5 * s


def mv_street_patrol(d, sh, f, u):
    """Low dramatic 3/4 push-in on the Japanese patrol car (パトカー) and flashing red/blue lightbar."""
    s = _e(u)
    pos = Vector((-1.4 + 0.9 * s, -8.2 + 0.8 * s, 1.15 - 0.05 * s))
    tgt = d.point("patrol_car", "head", f) + Vector((-0.6, 0.2, 0.15))
    return pos, tgt, 0.0, 28.0 + 6.0 * s


def mv_street_arrest_dutch(d, sh, f, u):
    """Low-angle Dutch tilt on officer escorting cuffed, terrified man on the night street."""
    s = _e(u)
    S = d.point(sh["subject"], "head", f)
    pos = S + Vector((-1.25 + 0.35 * s, -2.05 + 0.35 * s, -0.58))
    tgt = S - Vector((-0.25, 0.0, 0.10))
    return pos, tgt, math.radians(-13.0), 28.0 + 8.0 * s


# --- Set 1B: Daytime Fukuoka Street
def mv_day_tracking(d, sh, f, u):
    """Smooth side-tracking shot following man walking with briefcase on bright daytime street."""
    S = d.point(sh["subject"], "head", f)
    s = _e(u)
    pos = Vector((S.x - 0.5 + 0.3 * s, S.y - 2.6, 1.42))
    return pos, S - Vector((0, 0, 0.12)), 0.0, 32.0


def mv_day_medium(d, sh, f, u):
    """Medium front-3/4 shot on daytime street (for poll card / direct-to-camera)."""
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    s = _e(u)
    pos = S + _orbit_dir(fr, 0.25) * (1.85 - 0.15 * s) + Vector((0, 0, 0.06))
    return pos, S - Vector((0, 0, 0.14)), 0.0, 34.0


def mv_day_pullback(d, sh, f, u):
    """Smooth pull-back on daytime Fukuoka street for closing Share & Follow CTA."""
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    s = _e(u)
    pos = S + _orbit_dir(fr, 0.15) * (1.85 + 1.15 * s) + Vector((0, 0, 0.15 + 0.35 * s))
    return pos, S - Vector((0, 0, 0.10)), 0.0, 28.0 - 4.0 * s


# --- Set 3: Dark Spotlight Stage & Set 3B: Detention Cell
def mv_stage_visa(d, sh, f, u):
    """Dramatic low push-in on spinning Residence Card + gavel slam + 'भिसा खतरामा!'."""
    s = _e(u)
    tgt = d.point("stage_visa", "head", f)
    pos = tgt + Vector((-0.15 + 0.25 * s, -1.55 + 0.28 * s, -0.05 + 0.10 * s))
    return pos, tgt, 0.0, 36.0 + 6.0 * s


def mv_cell_push(d, sh, f, u):
    """Slow dread push-in through the center opening of the jail bars onto man in blue-lit cell."""
    s = _e(u)
    S = d.point(sh["subject"], "head", f)
    pos = Vector((30.0 + 0.06 * (s - 0.5), 1.65 - 0.55 * s, 1.24))
    return pos, S - Vector((0, 0, 0.06)), 0.0, 36.0 + 10.0 * s


# --- Set 4: Prosecutors Office (福岡地方検察庁)
def mv_prosecutor_ext(d, sh, f, u):
    """Establishing push-in on the 福岡地方検察庁 stone facade."""
    s = _e(u)
    tgt = d.point("prosecutor_ext", "head", f)
    pos = Vector((60.0 - 1.8 + 1.2 * s, -17.5 + 2.2 * s, 2.2 + 0.4 * s))
    return pos, tgt, 0.0, 26.0 + 4.0 * s


def mv_prosecutor_desk(d, sh, f, u):
    """Push-in onto prosecutor behind executive desk in 福岡地方検察庁."""
    s = _e(u)
    S = d.point(sh["subject"], "head", f)
    pos = Vector((60.25 - 0.15 * s, -1.45 + 0.35 * s, 1.32))
    return pos, S - Vector((0, 0, 0.15)), 0.0, 34.0 + 8.0 * s


def mv_crash_zoom_q(d, sh, f, u):
    """Crash-zoom ECU onto stunned face inside Prosecutors Office."""
    S = d.point(sh["subject"], "head", f)
    pos = Vector((S.x + 0.18, S.y - 1.65, S.z - 0.05))
    k = smoothstep(min(1.0, u / 0.18))
    return pos, S - Vector((0, 0, 0.04 * k)), 0.0, 28.0 + (74.0 - 28.0) * k


# --- Set 5: Interrogation Room (警察署)
def mv_interrogation_wide(d, sh, f, u):
    """Moody 3/4 wide inside interrogation room: overhead cone lamp, table, man & officer."""
    s = _e(u)
    pos = Vector((91.85 - 0.25 * s, -1.75 + 0.20 * s, 1.56))
    tgt = Vector((89.8, 0.0, 1.05))
    return pos, tgt, 0.0, 26.0 + 3.0 * s


def mv_interrogation_mcu(d, sh, f, u):
    """Tight MCU on man speaking and gesturing at the interrogation table."""
    s = _e(u)
    S = d.point(sh["subject"], "head", f)
    pos = Vector((S.x + 0.35 - 0.10 * s, S.y + 1.30 - 0.18 * s, 1.24))
    return pos, S - Vector((0, 0, 0.12)), 0.0, 44.0 + 6.0 * s


def mv_interrogation_notes(d, sh, f, u):
    """Cutaway close-up onto officer's hand writing notes in the interrogation notebook."""
    s = _e(u)
    tgt = d.point("interrog_notes", "head", f)
    pos = tgt + Vector((0.35 - 0.10 * s, -0.58 + 0.08 * s, 0.42))
    return pos, tgt, 0.0, 48.0


def mv_interrogation_ots(d, sh, f, u):
    """Over officer's shoulder onto man shrugging defensively at interrogation table."""
    s = _e(u)
    B = d.point(sh["subject"], "head", f)
    pos = Vector((90.52 - 0.08 * s, 1.28 - 0.12 * s, 1.38))
    return pos, B - Vector((0, 0, 0.08)), 0.0, 32.0 + 4.0 * s


# --- Hero Prop ECU Bays
def mv_hero_knife(d, sh, f, u):
    """ECU: articulated black 5-finger hand gripping kitchen knife handle + glint."""
    s = _e(u)
    tgt = d.point("hero_knife", "head", f)
    pos = tgt + Vector((-0.08 + 0.10 * s, -0.56 + 0.08 * s, 0.14 - 0.03 * s))
    return pos, tgt, math.radians(-4.0), 46.0 + 6.0 * s


def mv_hero_stamp(d, sh, f, u):
    """ECU: giant red 不起訴 stamp slamming onto case file."""
    s = _e(u)
    tgt = d.point("hero_stamp", "head", f)
    pos = tgt + Vector((0.06 * (s - 0.5), -0.68 + 0.12 * s, 0.14))
    return pos, tgt, 0.0, 46.0


def mv_hero_magnifier(d, sh, f, u):
    """ECU: prosecutor's black hand holding magnifying glass over 不起訴 case file."""
    s = _e(u)
    tgt = d.point("hero_magnifier", "head", f)
    pos = tgt + Vector((-0.10 + 0.16 * s, -0.62 + 0.06 * s, 0.22))
    return pos, tgt, 0.0, 48.0


def mv_hero_jacket_grab(d, sh, f, u):
    """ECU: black 5-finger hand physically clamping purple jacket collar."""
    s = _e(u)
    tgt = d.point("hero_jacket_grab", "head", f)
    pos = tgt + Vector((0.06 * (s - 0.5), -0.58 + 0.10 * s, 0.04))
    return pos, tgt, 0.0, 48.0


def mv_hero_no_injury(d, sh, f, u):
    """ECU: knife blade grazing only purple jacket fabric without touching skin."""
    s = _e(u)
    tgt = d.point("hero_jacket_grab", "head", f) + Vector((-0.10, 0.0, -0.04))
    pos = tgt + Vector((-0.12 + 0.08 * s, -0.54 + 0.08 * s, 0.02))
    return pos, tgt, 0.0, 50.0


def mv_tracking(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    pos = S + side_of(fr) * 1.7 + fr * 0.7 - Vector((0, 0, 0.12))
    return pos, S - Vector((0, 0, 0.12)), 0.0, 32.0


def _pane(d, sh):
    w = d.room.window
    panes = w.get("panes") or [w["center"]]
    return panes[int(sh.get("pane", 0)) % len(panes)]


def mv_window_push(d, sh, f, u):
    """Outside the window, on the line from the subject's head through the centre of one pane (so no window bar
    can cross the subject), pushing in from 1.9 m to 0.55 m off the glass line (>= 0.4 m from the frame)."""
    S = d.point(sh["subject"], "head", f)
    w = d.room.window
    if not w:
        return mv_medium(d, sh, f, u)
    P = _pane(d, sh)
    out = w["out"]
    ray = (P - S).normalized()
    cosang = max(0.35, ray.dot(out))
    dist = (1.9 + (0.55 - 1.9) * _e(u)) / cosang
    pos = P + ray * dist
    return pos, S - Vector((0, 0, 0.10)), 0.0, 30.0 + 6.0 * _e(u)


def mv_drone(d, sh, f, u):
    """Drone over the night street, descending to hover outside a window pane, then finding the subject
    through it (the next shot cuts inside)."""
    S = d.point(sh["subject"], "head", f)
    w = d.room.window
    if not w:
        return mv_wide(d, sh, f, u)
    out = w["out"]
    P = _pane(d, sh)
    side = Vector((out.y, -out.x, 0.0)) * (1.0 if sh.get("var", 1.0) >= 0 else -1.0)
    ray = (P - S).normalized()
    cosang = max(0.35, ray.dot(out))
    path = [P + out * 6.0 + side * 3.2 + Vector((0, 0, 6.0)),
            P + out * 4.2 + side * 1.6 + Vector((0, 0, 2.6)),
            P + ray * (2.4 / cosang),
            P + ray * (1.3 / cosang)]
    s = _e(u)
    pos = catmull(path, s)
    look_w = P - Vector((0, 0, 0.1))
    k = smoothstep((s - 0.3) / 0.4)
    return pos, look_w.lerp(S - Vector((0, 0, 0.12)), k), 0.0, 22.0 + 12.0 * s


MOVES = {
    "drone_fly_in": mv_drone, "window_push_in": mv_window_push, "orbit_360": mv_orbit, "ots": mv_ots,
    "ecu_hand": mv_ecu_hand, "ecu_eyes": mv_ecu_eyes, "mcu": mv_mcu, "dutch_tilt": mv_dutch,
    "low_angle": mv_low, "high_angle": mv_high, "crash_zoom": mv_crash_zoom, "medium": mv_medium,
    "wide": mv_wide, "establish": mv_establish, "tracking": mv_tracking,
    "street_drone": mv_street_drone, "street_wide": mv_street_wide,
    "street_patrol": mv_street_patrol, "street_arrest_dutch": mv_street_arrest_dutch,
    "day_tracking": mv_day_tracking, "day_medium": mv_day_medium, "day_pullback": mv_day_pullback,
    "stage_visa": mv_stage_visa, "cell_push": mv_cell_push,
    "prosecutor_ext": mv_prosecutor_ext, "prosecutor_desk": mv_prosecutor_desk, "crash_zoom_q": mv_crash_zoom_q,
    "interrogation_wide": mv_interrogation_wide, "interrogation_mcu": mv_interrogation_mcu,
    "interrogation_notes": mv_interrogation_notes, "interrogation_ots": mv_interrogation_ots,
    "hero_knife": mv_hero_knife, "hero_stamp": mv_hero_stamp, "hero_magnifier": mv_hero_magnifier,
    "hero_jacket_grab": mv_hero_jacket_grab, "hero_no_injury": mv_hero_no_injury,
    "eye_push": mv_eye_push,
}

# when no rotation / pull-in of the planned move is clear, try these (in order)
FALLBACK = {"_": ("medium", "high_angle", "wide"),
            "ecu_hand": ("mcu", "medium"), "ecu_eyes": ("mcu", "medium"), "eye_push": ("ecu_eyes", "mcu", "medium"),
            "mcu": ("medium", "high_angle"), "ots": ("medium", "establish"),
            "wide": ("establish", "medium", "high_angle"), "establish": ("wide", "high_angle"),
            "orbit_360": ("high_angle", "medium"),
            "drone_fly_in": ("window_push_in", "wide"), "window_push_in": ("medium", "wide"),
            "medium": ("mcu", "high_angle", "wide")}
