"""Camera director: one camera, a hard cut every 2-3 s, a smooth eased move inside each shot, room-bounds safety.

Moves (shot_plan.MOVES): drone_fly_in, window_push_in, orbit_360, ots, ecu_hand, ecu_eyes, dutch_tilt, low_angle,
high_angle, crash_zoom, medium, wide, tracking.  Each move is a function (director, shot, frame, u) -> (position,
look-at point, roll, lens mm) with u in [0, 1) eased by smootherstep.  Every frame is keyed (LINEAR), so cuts are
frame-exact and nothing interpolates across them.

Safety: positions are clamped inside the room box minus a margin and pushed out of every character's personal space;
only drone_fly_in / window_push_in may be outside, and only until they pass the window plane.
"""
import math

import bpy
from mathutils import Quaternion, Vector

from stickrig_bpy import Keys, smoothstep

UP = Vector((0, 0, 1))


class Room:
    def __init__(self, xmin, xmax, ymin, ymax, zmin, zmax, margin=0.22, window=None):
        self.lo = Vector((xmin, ymin, zmin))
        self.hi = Vector((xmax, ymax, zmax))
        self.m = margin
        self.window = window          # dict(center=Vector, out=Vector (unit, pointing outside), w=, h=)

    def clamp(self, p):
        m = self.m
        return Vector((min(max(p.x, self.lo.x + m), self.hi.x - m),
                       min(max(p.y, self.lo.y + m), self.hi.y - m),
                       min(max(p.z, self.lo.z + m), self.hi.z - m)))

    def outside_window(self, p):
        """True while p is on the outside of the window wall plane."""
        if not self.window:
            return False
        return (p - self.window["center"]).dot(self.window["out"]) > 0.0

    def max_radius(self, c):
        m = self.m + 0.05
        return min(c.x - self.lo.x, self.hi.x - c.x, c.y - self.lo.y, self.hi.y - c.y) - m


def catmull(P, s):
    """Centripetal-free uniform Catmull-Rom through points P at s in [0, 1]."""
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


class Director:
    def __init__(self, scene, room, fps, chars, props=None, anchors=None):
        self.scene, self.room, self.fps = scene, room, fps
        self.chars, self.props, self.anchors = chars, props or {}, anchors or {}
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

    def counter_point(self, sh, f):
        c = sh.get("counter")
        if c and (c in self.chars or c in self.props or c in self.anchors):
            return self.point(c, "head", f)
        S = self.point(sh["subject"], "head", f)
        return S + self.front(sh["subject"], f) * 2.5 - Vector((0, 0, 0.2))

    # ------------------------------------------------------------------ bake
    def bake(self, shots, nframes):
        prev_q = None
        for sh in shots:
            fn = MOVES.get(sh["move"], mv_medium)
            f0, f1 = sh["f0"], min(sh["f1"], nframes + 1)
            n = max(1, f1 - f0)
            for f in range(f0, f1):
                u = (f - f0) / n
                pos, tgt, roll, lens = fn(self, sh, f, u)
                pos = self.safe(pos, sh["move"], f)
                pos = pos + self.drift(f, 0.006 if lens < 60 else 0.0025)
                q = (tgt - pos).normalized().to_track_quat("-Z", "Y")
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
        """Room box (minus margin) + characters' personal space; exterior allowed only for the window moves
        while they are still outside the window plane."""
        if move in ("drone_fly_in", "window_push_in") and self.room.outside_window(p):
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
    tgt = S - Vector((0, 0, 0.14))
    pos = tgt + dirv * (1.6 - 0.18 * _e(u)) + Vector((0, 0, 0.04))
    return d.keep_clear(pos, f), tgt, 0.0, 35.0


def mv_wide(d, sh, f, u):
    S = d.point(sh["subject"], "chest", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.45 * sh.get("var", 0.0) + 0.15 * (_e(u) - 0.5))
    pos = S + dirv * 2.7 + Vector((0, 0, 0.45))
    return pos, S + Vector((0, 0, 0.05)), 0.0, 26.0


def mv_ecu_eyes(d, sh, f, u):
    E = d.point(sh["subject"], "eyes", f)
    fr = d.front(sh["subject"], f)
    pos = E + _orbit_dir(fr, 0.12 * sh.get("var", 0.0)) * (1.32 - 0.16 * _e(u))
    return pos, E, 0.0, 66.0


def mv_ecu_hand(d, sh, f, u):
    side = "hand.R"
    H = d.point(sh["subject"], side, f) if sh["subject"] in d.chars else d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    off = fr * 0.50 + side_of(fr) * 0.24 + Vector((0, 0, 0.10))
    pos = H + off * (1.0 - 0.18 * _e(u))
    return d.keep_clear(pos, f, 0.30), H, 0.0, 52.0


def mv_ots(d, sh, f, u):
    A = d.point(sh["subject"], "head", f)
    B = d.counter_point(sh, f)
    fwd = flat(B - A)
    sgn = 1.0 if sh.get("var", 0.0) >= 0 else -1.0
    pos = A - fwd * (0.62 + 0.06 * (1 - _e(u))) + side_of(fwd) * 0.30 * sgn + Vector((0, 0, 0.10))
    tgt = B.lerp(A, 0.15) - Vector((0, 0, 0.08))
    return pos, tgt, 0.0, 38.0


def mv_dutch(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    sgn = 1.0 if sh.get("var", 0.0) >= 0 else -1.0
    dirv = _orbit_dir(fr, 0.55 * sgn)
    tgt = S - Vector((0, 0, 0.12))
    pos = tgt + dirv * (1.45 - 0.2 * _e(u))
    return d.keep_clear(pos, f), tgt, math.radians(14.0) * sgn, 32.0


def mv_low(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.3 * sh.get("var", 0.0) + 0.12 * _e(u))
    base = Vector((S.x, S.y, 0.0)) + dirv * 1.55
    return d.keep_clear(Vector((base.x, base.y, 0.42)), f), S - Vector((0, 0, 0.1)), 0.0, 24.0


def mv_high(d, sh, f, u):
    S = d.point(sh["subject"], "chest", f)
    fr = d.front(sh["subject"], f)
    dirv = _orbit_dir(fr, 0.4 * sh.get("var", 0.0) - 0.1 * _e(u))
    base = Vector((S.x, S.y, 0.0)) + dirv * 1.5
    return d.keep_clear(Vector((base.x, base.y, 2.35)), f), S, 0.0, 28.0


def mv_crash_zoom(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    pos = S + _orbit_dir(fr, 0.25 * sh.get("var", 0.0)) * 2.4 - Vector((0, 0, 0.1))
    k = smoothstep(min(1.0, u / 0.16))
    return d.keep_clear(pos, f), S - Vector((0, 0, 0.04 * k)), 0.0, 26.0 + (72.0 - 26.0) * k


def mv_orbit(d, sh, f, u):
    C = d.point(sh["subject"], "chest", f)
    fr = d.front(sh["subject"], f)
    r = min(1.45, d.room.max_radius(C))
    phi = math.atan2(fr.y, fr.x)
    if r >= 0.85:
        th = phi + 2 * math.pi * _e(u) * (1 if sh.get("var", 0.0) >= 0 else -1)
    else:                                                      # tight spot: half orbit in front instead
        r = max(0.85, r)
        th = phi - math.pi / 2 + math.pi * _e(u)
    pos = C + Vector((math.cos(th), math.sin(th), 0.0)) * r + Vector((0, 0, 0.38))
    return pos, C + Vector((0, 0, 0.28)), 0.0, 28.0


def mv_tracking(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    fr = d.front(sh["subject"], f)
    pos = S + side_of(fr) * 1.7 + fr * 0.7 - Vector((0, 0, 0.12))
    return d.keep_clear(pos, f), S - Vector((0, 0, 0.12)), 0.0, 32.0


def mv_window_push(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    w = d.room.window
    if not w:
        return mv_medium(d, sh, f, u)
    W = w["center"]
    inward = -w["out"]
    start = W + w["out"] * 0.9 + Vector((0, 0, 0.05))
    end = S + flat(W - S) * 1.5 - Vector((0, 0, 0.08))
    pos = start.lerp(end, _e(u) * 0.85)
    return pos, S - Vector((0, 0, 0.12)) + inward * 0.0, 0.0, 30.0 + 6.0 * _e(u)


def mv_drone(d, sh, f, u):
    S = d.point(sh["subject"], "head", f)
    w = d.room.window
    if not w:
        return mv_wide(d, sh, f, u)
    W, out = w["center"], w["out"]
    side = Vector((out.y, -out.x, 0.0))
    P = [W + out * 16.0 + side * 6.0 + Vector((0, 0, 8.0)),
         W + out * 7.0 + side * 2.0 + Vector((0, 0, 2.6)),
         W + out * 1.6 + Vector((0, 0, 0.1)),
         W - out * 0.4,
         S + flat(W - S) * 1.6 - Vector((0, 0, 0.1))]
    s = _e(u)
    pos = catmull(P, s)
    look_w = W + Vector((0, 0, -0.25))
    k = smoothstep((s - 0.25) / 0.5)
    return pos, look_w.lerp(S - Vector((0, 0, 0.12)), k), 0.0, 22.0 + 12.0 * s


MOVES = {"drone_fly_in": mv_drone, "window_push_in": mv_window_push, "orbit_360": mv_orbit, "ots": mv_ots,
         "ecu_hand": mv_ecu_hand, "ecu_eyes": mv_ecu_eyes, "dutch_tilt": mv_dutch, "low_angle": mv_low,
         "high_angle": mv_high, "crash_zoom": mv_crash_zoom, "medium": mv_medium, "wide": mv_wide,
         "tracking": mv_tracking}
