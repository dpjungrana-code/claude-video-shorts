// Continuous-camera rig ("never stop moving" choreography). A scene's camera is ONE path through timed keys: positions
// and look points are interpolated with a centripetal Catmull-Rom spline, and time is mapped onto the key index with a
// monotone cubic (Fritsch-Carlson), so speed changes smoothly between keys of any spacing (C1 motion, no jumps, no
// holds). On top: a deterministic handheld / drone micro-drift (sum of incommensurate sines), so no frame is frozen.
// Everything is a pure function of time: any frame renders identically in any order (Remotion renders out of order).
//
// The five named moves return key lists; concatenate them (`chain`) for a whole scene without a single cut:
//   windowDronePullout   inside a room -> backwards out through the window -> rising reveal of the skyline
//   doorwayFlythrough    a corridor -> forward through an open doorway -> into the furnished room
//   smoothOrbit          a continuous arc around one or two characters (dialogue, arguments, tension)
//   topDownCrane         bird's-eye overhead, tilting down into eye level
//   ecuSwoop             push-in to an extreme close-up of a prop, a short creep, then pull back out
export type V3 = [number, number, number];
export type Cam = { pos: V3; look: V3; fov: number; roll: number };
export type Key = { t: number; pos: V3; look: V3; fov?: number; roll?: number };

const clamp01 = (x: number) => Math.max(0, Math.min(1, x));
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const len = (a: V3) => Math.hypot(a[0], a[1], a[2]);
export const lerp3 = (a: V3, b: V3, u: number): V3 => [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u];

/** centripetal Catmull-Rom point between p1 and p2 (u in 0..1), alpha 0.5: no cusps or overshoot loops */
const catmull = (p0: V3, p1: V3, p2: V3, p3: V3, u: number): V3 => {
  const tj = (ti: number, a: V3, b: V3) => ti + Math.max(1e-4, Math.sqrt(len(sub(b, a))));
  const t0 = 0, t1 = tj(t0, p0, p1), t2 = tj(t1, p1, p2), t3 = tj(t2, p2, p3), t = t1 + (t2 - t1) * u;
  const L = (a: V3, b: V3, ta: number, tb: number) => lerp3(a, b, (t - ta) / (tb - ta));
  const A1 = L(p0, p1, t0, t1), A2 = L(p1, p2, t1, t2), A3 = L(p2, p3, t2, t3);
  const B1 = L(A1, A2, t0, t2), B2 = L(A2, A3, t1, t3);
  return L(B1, B2, t1, t2);
};
const ext = (a: V3, b: V3): V3 => [2 * a[0] - b[0], 2 * a[1] - b[1], 2 * a[2] - b[2]];
const along = (pts: V3[], s: number): V3 => {
  const n = pts.length;
  if (n === 1) return pts[0];
  const i = Math.max(0, Math.min(n - 2, Math.floor(s))), u = clamp01(s - i);
  const p0 = i > 0 ? pts[i - 1] : ext(pts[0], pts[1]), p3 = i + 2 < n ? pts[i + 2] : ext(pts[n - 1], pts[n - 2]);
  return catmull(p0, pts[i], pts[i + 1], p3, u);
};

/** monotone cubic time -> key index (Fritsch-Carlson): continuous speed across unevenly spaced keys */
const timeToIndex = (ts: number[], t: number) => {
  const n = ts.length;
  if (n < 2 || t <= ts[0]) return 0;
  if (t >= ts[n - 1]) return n - 1;
  const d = ts.slice(1).map((v, i) => 1 / Math.max(1e-3, v - ts[i])); // slope of index over time per segment
  const m = ts.map((_, i) => (i === 0 ? d[0] : i === n - 1 ? d[n - 2] : (d[i - 1] * d[i] > 0 ? (2 * d[i - 1] * d[i]) / (d[i - 1] + d[i]) : 0)));
  let i = 0;
  while (i < n - 2 && t > ts[i + 1]) i++;
  const h = ts[i + 1] - ts[i], u = (t - ts[i]) / h, u2 = u * u, u3 = u2 * u;
  return (2 * u3 - 3 * u2 + 1) * i + (u3 - 2 * u2 + u) * h * m[i] + (-2 * u3 + 3 * u2) * (i + 1) + (u3 - u2) * h * m[i + 1];
};

export type Drift = { pos?: number; look?: number; roll?: number; speed?: number; seed?: number };
/** handheld / drone micro-drift: a few cm and a fraction of a degree, never periodic within a scene */
export const drift = (t: number, d: Drift = {}) => {
  const s = d.seed ?? 1, w = d.speed ?? 1, P = d.pos ?? 0.018, Lk = d.look ?? 0.012, R = d.roll ?? 0.004;
  const n = (k: number) => Math.sin(t * w * (0.53 + 0.11 * k) + s * 1.7 + k * 2.1) * 0.6 + Math.sin(t * w * (1.31 + 0.07 * k) + s * 0.9 + k * 4.3) * 0.4;
  return { dp: [P * n(1), P * 0.7 * n(2), P * n(3)] as V3, dl: [Lk * n(4), Lk * n(5), Lk * n(6)] as V3, dr: R * n(7) };
};

/** the rig: camera at time t (s) on the path through `keys` (sorted by t), with micro-drift */
export const rig = (keys: Key[], t: number, d: Drift | false = {}): Cam => {
  const ks = monotone(keys);
  const s = timeToIndex(ks.map((k) => k.t), t);
  const pos = along(ks.map((k) => k.pos), s), look = along(ks.map((k) => k.look), s);
  const i = Math.max(0, Math.min(ks.length - 2, Math.floor(s))), u = clamp01(s - i), e = u * u * (3 - 2 * u);
  const a = ks[i], b = ks[Math.min(ks.length - 1, i + 1)];
  const fov = (a.fov ?? 40) + ((b.fov ?? 40) - (a.fov ?? 40)) * e, roll = (a.roll ?? 0) + ((b.roll ?? 0) - (a.roll ?? 0)) * e;
  if (d === false) return { pos, look, fov, roll };
  const q = drift(t, d);
  return { pos: [pos[0] + q.dp[0], pos[1] + q.dp[1], pos[2] + q.dp[2]], look: [look[0] + q.dl[0], look[1] + q.dl[1], look[2] + q.dl[2]], fov, roll: roll + q.dr };
};

/** keys sorted, with at least 4 frames between them (word anchors can collide or come out of order) */
export const monotone = (keys: Key[], minGap = 0.14) => {
  const ks = keys.slice().sort((x, y) => x.t - y.t).map((k) => ({ ...k }));
  for (let i = 1; i < ks.length; i++) if (ks[i].t < ks[i - 1].t + minGap) ks[i].t = ks[i - 1].t + minGap;
  return ks;
};
/** join move key lists into one scene path (a later move's first key replaces an earlier key at the same time) */
export const chain = (...parts: Key[][]) => {
  const out: Key[] = [];
  for (const p of parts) {
    if (!p.length) continue;
    while (out.length && out[out.length - 1].t >= p[0].t - 0.05) out.pop();
    out.push(...p);
  }
  return monotone(out);
};

// ---------------- the five named moves ----------------
const polar = (c: V3, r: number, ang: number, h: number): V3 => [c[0] + r * Math.sin(ang), h, c[2] + r * Math.cos(ang)];

/** inside a room at the window -> backwards through the window -> up and out to the skyline.
 *  win = window centre, out = unit outward normal (x, z); lookIn = what the lens watches while backing out (default
 *  straight into the room); look = the final target outside (default the window) */
export const windowDronePullout = (o: { t0: number; t1: number; win: V3; out: [number, number]; inside?: number; far?: number; rise?: number; look?: V3; lookIn?: V3; fov?: number }): Key[] => {
  const { t0, t1, win, out } = o, D = t1 - t0, inside = o.inside ?? 1.6, far = o.far ?? 26, rise = o.rise ?? 10;
  const at = (k: number, h: number): V3 => [win[0] + out[0] * k, win[1] + h, win[2] + out[1] * k];
  const look = o.look ?? win;
  return [
    { t: t0, pos: at(-inside, 0.05), look: o.lookIn ?? at(-inside - 3, -0.25), fov: o.fov ?? 44 },  // in the room, looking in
    { t: t0 + 0.22 * D, pos: at(-0.35, 0.02), look: o.lookIn ?? at(-2.6, -0.2), fov: o.fov ?? 44 },  // backing to the glass
    { t: t0 + 0.42 * D, pos: at(2.2, 0.4), look: lerp3(at(-2.0, 0), look, 0.5), fov: 46 },           // just outside
    { t: t0 + 0.72 * D, pos: at(far * 0.45, rise * 0.45), look, fov: 50 },
    { t: t1, pos: at(far, rise), look: [look[0], look[1] + rise * 0.25, look[2]], fov: 52 },         // the glowing city
  ];
};

/** forward along a corridor, through an open doorway (door = centre of the opening at eye level, dir = unit inward
 *  direction x, z), ending inside looking at `target` */
export const doorwayFlythrough = (o: { t0: number; t1: number; door: V3; dir: [number, number]; target: V3; approach?: number; fov?: number; endPos?: V3 }): Key[] => {
  const { t0, t1, door, dir, target } = o, D = t1 - t0, A = o.approach ?? 4.5;
  const at = (k: number, h = 0): V3 => [door[0] + dir[0] * k, door[1] + h, door[2] + dir[1] * k];
  return [
    { t: t0, pos: at(-A, 0.15), look: at(0.5, -0.05), fov: o.fov ?? 42 },
    { t: t0 + 0.45 * D, pos: at(-0.9, 0.05), look: at(2.5, -0.1), fov: o.fov ?? 42 },
    { t: t0 + 0.65 * D, pos: at(0.55, 0.0), look: lerp3(at(3, -0.1), target, 0.6), fov: (o.fov ?? 42) + 2 },
    { t: t1, pos: o.endPos ?? lerp3(at(1.4, 0), target, 0.25), look: target, fov: (o.fov ?? 42) + 2 },
  ];
};

/** continuous arc around a centre: angle a0 -> a1 (radians, 0 = +z side), radius r0 -> r1, height h */
export const smoothOrbit = (o: { t0: number; t1: number; center: V3; r: number; r1?: number; a0: number; a1: number; h: number; h1?: number; look?: V3; fov?: number; n?: number }): Key[] => {
  const n = o.n ?? Math.max(4, Math.ceil(Math.abs(o.a1 - o.a0) / 0.35)), out: Key[] = [];
  for (let i = 0; i <= n; i++) {
    const u = i / n;
    out.push({ t: o.t0 + (o.t1 - o.t0) * u, pos: polar(o.center, o.r + ((o.r1 ?? o.r) - o.r) * u, o.a0 + (o.a1 - o.a0) * u, o.h + ((o.h1 ?? o.h) - o.h) * u), look: o.look ?? o.center, fov: o.fov ?? 40 });
  }
  return out;
};

/** bird's-eye overhead (straight down, slight yaw; `back` m off the vertical tilts it into a steep 3/4 view) ->
 *  craning down and tilting into eye level */
export const topDownCrane = (o: { t0: number; t1: number; center: V3; high?: number; eye?: V3; yaw?: number; fov?: number; settle?: V3; back?: number }): Key[] => {
  const { t0, t1, center } = o, D = t1 - t0, H = o.high ?? 14, yaw = o.yaw ?? 0, b0 = o.back ?? 0.35;
  const eye = o.eye ?? [center[0] + 3.2 * Math.sin(yaw), 1.6, center[2] + 3.2 * Math.cos(yaw)];
  const over = (h: number, back: number): V3 => [center[0] + back * Math.sin(yaw), h, center[2] + back * Math.cos(yaw)];
  return [
    { t: t0, pos: over(H, b0), look: [center[0], 0, center[2]], fov: o.fov ?? 46 },
    { t: t0 + 0.4 * D, pos: over(H * 0.55, Math.max(1.2, b0 * 0.8)), look: [center[0], 0.3, center[2]], fov: o.fov ?? 46 },
    { t: t0 + 0.75 * D, pos: lerp3(over(H * 0.25, 2.4), eye, 0.5), look: [center[0], 0.9, center[2]], fov: 44 },
    { t: t1, pos: eye, look: o.settle ?? [center[0], 1.3, center[2]], fov: 42 },
  ];
};

/** from a framing (from/fromLook) push in to an ECU of `prop` (camera `dist` m away along `dir`), creep in for `hold`
 *  seconds, then pull back to `back` (default: where it came from) */
export const ecuSwoop = (o: { t0: number; t1: number; from: V3; fromLook: V3; prop: V3; dir?: V3; dist?: number; hold?: number; back?: V3; backLook?: V3; fov?: number }): Key[] => {
  const { t0, t1, from, fromLook, prop } = o, D = t1 - t0, d0 = o.dist ?? 0.32;
  const v = o.dir ?? sub(from, prop), l = len(v) || 1, u: V3 = [v[0] / l, v[1] / l, v[2] / l];
  const near = (k: number): V3 => [prop[0] + u[0] * d0 * k, prop[1] + u[1] * d0 * k, prop[2] + u[2] * d0 * k];
  const hold = Math.min(o.hold ?? 0.35 * D, 0.6 * D), tin = t0 + 0.5 * (D - hold);
  return [
    { t: t0, pos: from, look: fromLook, fov: o.fov ?? 40 },
    { t: tin, pos: near(1), look: prop, fov: 34 },
    { t: tin + hold, pos: near(0.8), look: prop, fov: 32 },
    { t: t1, pos: o.back ?? from, look: o.backLook ?? fromLook, fov: o.fov ?? 40 },
  ];
};

/** a short drifting hold that still moves (dolly a few cm toward the look point) */
export const glideHold = (o: { t0: number; t1: number; pos: V3; look: V3; push?: number; fov?: number }): Key[] => {
  const k = o.push ?? 0.12;
  return [{ t: o.t0, pos: o.pos, look: o.look, fov: o.fov ?? 40 }, { t: o.t1, pos: lerp3(o.pos, o.look, k), look: o.look, fov: o.fov ?? 40 }];
};
