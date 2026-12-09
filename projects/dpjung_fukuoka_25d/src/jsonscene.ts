// Scenes written as DATA: project.json "scenes" -> ShotDefs, so a new story can be choreographed without TypeScript
// (NEW_STORY_WORKFLOW.md step 2). A JSON scene uses the same sets, cast, camera moves (engine camera.ts) and beat
// acting (engine emote.ts / perform.ts) as the hand-written scenes in shots.ts; a key defined in both wins in JSON.
//
// Time anchors (strings, all resolved on the voice-aligned timeline, so the same JSON fits any voice):
//   "7"        line 7 span start (0.12 s before its speech)     "7.s" / "7.e"  its speech onset / end
//   "7.n"      the next line's span start                         "7:छुरी"       onset of the first word of line 7
//   "7:छुरी#2"  the 3rd match of that word                          "@drop"        the 不起訴 boom      "end"  video end
//   any anchor + / - seconds: "5:छुरी+0.3", "9.n-0.2"; a number is seconds from the video start.
// Camera: [{ move: "key" | "crane" | "doorway" | "orbit" | "ecu" | "pullout", ...}] joined into ONE continuous path:
//   key      { at, pos, look, fov?, roll? }
//   crane    { from, to, center, high?, back?, yaw?, eye?, settle?, fov? }
//   doorway  { from, to, door, dir: [x, z], target, approach?, endPos?, fov? }
//   orbit    { from, to, center, r, r1?, a0, a1, h, h1?, look?, fov? }
//   ecu      { at, prop, dir?, dist?, hold? }  (push in on `prop` around `at`, hold, then the path goes on)
//   pullout  { from, to, win, out: [x, z], inside?, far?, rise?, lookIn? }
// Cast: [{ who: "man" | "gf" | "cop" | "pros", at: [x, y, z], walk?: [[anchor, x, z], ...], mode?, facing?,
//          face_to?: [x, z] (turn toward a partner), seat?: m (sit height), own_lines?, slash?,
//          beats: [[anchor, emo, prop?, amount?], ...] }]   walkers face the way they walk; legs cycle on the distance
// Props: { door?, prosDoor?, knife?, stamp?, mark?: [[anchor, value], ...] (eased between), card?: bool,
//          car?: { x, z: [[anchor, z], ...], on? } }
import { rig, chain, Key, topDownCrane, doorwayFlythrough, smoothOrbit, windowDronePullout } from "../../../engines/cartoon_3d_short/src/engine/camera";
import { Beat, Emo, HeldKind } from "../../../engines/cartoon_3d_short/src/engine/emote";
import { perform } from "../../../engines/cartoon_3d_short/src/engine/perform";
import { smooth } from "../../../engines/cartoon_3d_short/src/engine/cast";
import type { Timeline } from "../../../engines/cartoon_3d_short/src/engine/timeline";
import type { LightName } from "../../../engines/cartoon_3d_short/src/engine/lights";
import { SHOTS, ShotDef, Ctx, Props, CAST, walkAt, Way } from "./shots";
import type { SetName, V3 } from "./sets";

type A = string | number;
type Cam = { move: string; [k: string]: unknown };
type CastJ = { who: string; at: V3; walk?: [A, number, number][]; mode?: "stand" | "sit"; facing?: -1 | 0 | 1; face_to?: [number, number]; seat?: number;
  own_lines?: number[]; slash?: number; beats: [A, Emo, string?, number?][] };
export type SceneJSON = {
  set: SetName; light: LightName; label?: string; fog?: [number, number]; dof?: number;
  camera: Cam[]; cast?: CastJ[];
  props?: { [k: string]: unknown };
};

/** an anchor string / number -> seconds on this frame's timeline */
export const anchor = (c: Ctx, a: A): number => {
  if (typeof a === "number") return a;
  const m = /^(.*?)\s*([+-]\s*\d*\.?\d+)?\s*$/.exec(a.trim());
  const base = (m ? m[1] : a).trim(), off = m && m[2] ? Number(m[2].replace(/\s/g, "")) : 0;
  let t: number;
  if (base === "end") t = c.end;
  else if (base === "@drop") t = c.drop;
  else if (base.includes(":")) {
    const [li, rest] = base.split(":"), [w, nth] = rest.split("#");
    t = c.W(Number(li), w, nth ? Number(nth) : 0);
  } else {
    const [li, edge] = base.split("."), L = c.L(Number(li));
    t = edge === "s" ? L.s : edge === "e" ? L.e : edge === "n" ? L.n : L.a;
  }
  return t + off;
};

const ease = (c: Ctx, steps: [A, number][] | undefined, dflt = 0) => {
  if (!steps?.length) return dflt;
  const ts = steps.map(([a, v]) => [anchor(c, a), v] as [number, number]).sort((x, y) => x[0] - y[0]);
  if (c.t <= ts[0][0]) return ts[0][1];
  for (let i = 0; i + 1 < ts.length; i++) if (c.t < ts[i + 1][0]) return ts[i][1] + (ts[i + 1][1] - ts[i][1]) * smooth((c.t - ts[i][0]) / Math.max(1e-3, ts[i + 1][0] - ts[i][0]));
  return ts[ts.length - 1][1];
};

const camKeys = (c: Ctx, moves: Cam[]): Key[] => {
  const parts: Key[][] = [];
  const n = (v: unknown, d?: number) => (typeof v === "number" ? v : d) as number;
  for (const m of moves) {
    const g = (k: string) => m[k] as never;
    const t0 = m.from !== undefined ? anchor(c, g("from")) : 0, t1 = m.to !== undefined ? anchor(c, g("to")) : 0;
    if (m.move === "key") parts.push([{ t: anchor(c, g("at")), pos: g("pos"), look: g("look"), fov: n(m.fov, 40), roll: n(m.roll, 0) }]);
    else if (m.move === "crane") parts.push(topDownCrane({ t0, t1, center: g("center"), high: n(m.high), back: n(m.back), yaw: n(m.yaw), eye: g("eye"), settle: g("settle"), fov: n(m.fov) }));
    else if (m.move === "doorway") parts.push(doorwayFlythrough({ t0, t1, door: g("door"), dir: g("dir"), target: g("target"), approach: n(m.approach), endPos: g("endPos"), fov: n(m.fov) }));
    else if (m.move === "orbit") parts.push(smoothOrbit({ t0, t1, center: g("center"), r: g("r"), r1: n(m.r1), a0: g("a0"), a1: g("a1"), h: g("h"), h1: n(m.h1), look: g("look"), fov: n(m.fov) }));
    else if (m.move === "pullout") parts.push(windowDronePullout({ t0, t1, win: g("win"), out: g("out"), inside: n(m.inside), far: n(m.far), rise: n(m.rise), lookIn: g("lookIn") }));
    else if (m.move === "ecu") {
      const t = anchor(c, g("at")), p = g("prop") as V3, dir = (m.dir as V3) ?? [0, 0.4, 0.92], dist = n(m.dist, 0.34), hold = n(m.hold, 0.6);
      const l = Math.hypot(...dir) || 1, at = (k: number): V3 => [p[0] + (dir[0] / l) * dist * k, p[1] + (dir[1] / l) * dist * k, p[2] + (dir[2] / l) * dist * k];
      parts.push([{ t: t - 0.15, pos: at(1), look: p, fov: 34 }, { t: t + hold, pos: at(0.82), look: p, fov: 32 }]);
    } else throw new Error(`scene camera: unknown move "${m.move}"`);
  }
  return chain(...parts.sort((x, y) => (x[0]?.t ?? 0) - (y[0]?.t ?? 0)));
};

const WHO: Record<string, keyof typeof CAST> = { man: "MAN", gf: "GF", girlfriend: "GF", cop: "COP", officer: "COP", pros: "PROS", prosecutor: "PROS" };

/** one JSON scene -> a ShotDef (pure functions of the frame, like the hand-written ones) */
export const compileScene = (key: string, j: SceneJSON): ShotDef => ({
  set: j.set, light: j.light, label: j.label ?? key, fog: j.fog,
  cam: (c) => rig(camKeys(c, j.camera), c.t, j.set === "street" ? { pos: 0.05, look: 0.03, speed: 0.6 } : { pos: 0.012, look: 0.008 }),
  dof: j.dof ?? 8,
  props: (c) => {
    const P = j.props ?? {}, out: Props = {};
    for (const k of ["door", "prosDoor", "knife", "stamp", "mark", "stampX", "stampZ"] as const) if (P[k] !== undefined) (out as Record<string, number>)[k] = ease(c, P[k] as [A, number][]);
    if (P.card !== undefined) out.card = !!P.card;
    const car = P.car as { x: number; z: [A, number][]; on?: boolean } | undefined;
    if (car) out.car = { x: car.x, z: ease(c, car.z), on: car.on !== false };
    return out;
  },
  cast: (c, cam, out) => {
    for (const p of j.cast ?? []) {
      const who = CAST[WHO[p.who.toLowerCase()]];
      if (!who) throw new Error(`scene ${key}: unknown cast member "${p.who}" (man, gf, cop, pros)`);
      const beats: Beat[] = p.beats.map(([a, emo, prop, to]) => ({ t: anchor(c, a), emo, prop: (prop || null) as HeldKind | null, to, talk: emo === "talk" || undefined }));
      let [x, y, z] = p.at, vel: [number, number] | undefined, dist = 0;
      if (p.walk?.length) {
        // the rig walks on the real path: velocity -> facing, distance -> planted-foot walk cycle
        const w = p.walk.map(([a, wx, wz]) => [anchor(c, a), wx, wz] as Way).sort((u, v) => u[0] - v[0]);
        const q = walkAt(c.t, [[w[0][0], p.at[0], p.at[2]] as Way, ...w].sort((u, v) => u[0] - v[0]));
        x = q.x; z = q.z; vel = q.moving ? [q.vx, q.vz] : undefined; dist = q.dist;
      }
      perform(c, cam, out, who, x, y, z, beats, { mode: p.mode, facing: p.facing, faceTo: p.face_to, seat: p.seat, vel, dist, ownLines: p.own_lines, slash: p.slash, shadow: p.mode !== "sit" });
    }
  },
});

const cache = new WeakMap<object, Record<string, ShotDef>>();
/** the ShotDef for a timeline key: a JSON scene of this timeline, else a hand-written scene from shots.ts */
export const shotDef = (tl: Timeline, key: string): ShotDef | undefined => {
  const js = tl.scenes as Record<string, SceneJSON> | undefined;
  if (js && js[key]) {
    let m = cache.get(js);
    if (!m) { m = {}; cache.set(js, m); }
    return (m[key] ??= compileScene(key, js[key]));
  }
  return SHOTS[key];
};
