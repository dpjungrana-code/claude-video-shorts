// One acting character per frame: the beat list (emote.ts) -> a card placement for the world. Uses the character's
// 3x2 AI emotion sheet when public/cast has one (sprites.ts), else the drawn bean-head with animated brows, tears,
// sweat, veins, blinks, open mouths and the hand-held prop. Squash / stretch, breathing and the beat pop are mesh
// scales (Place.sx / sy), so they never force a canvas redraw.
import { person, blob, lidAt, tier, Stage, CamInfo, Who, FrontOpts } from "./cast";
import { act, bodyScale, Beat } from "./emote";
import { sheetFor, drawSheet } from "./sprites";
import { Timeline } from "./timeline";
import type { Expr, Prop } from "./toon";

export type PerformOpts = {
  mode?: FrontOpts["mode"]; phase?: number; facing?: -1 | 0 | 1; ownLines?: number[]; shadow?: boolean; scale?: number;
  slash?: number; face?: Expr; tilt?: number;
};
const FRONT = { side: false, mirror: false };

export const perform = (c: { t: number; tl: Timeline }, cam: CamInfo, out: Stage, who: Who, x: number, y: number, z: number, beats: Beat[], o: PerformOpts = {}) => {
  const A = act(beats, c.t, { tl: c.tl, ownLines: o.ownLines });
  const sheet = sheetFor(who.sheet);
  const sc = o.scale ?? 1;
  let [sx, sy] = bodyScale(c.t, A.since, who.i, sheet ? 1 : 0.5);
  if (sheet) {
    // a sheet has one talk cell: talking = the talk cell + a small 5 Hz mouth bob of the whole card
    const emo = A.expr === "talk" && A.emo === "neutral" ? "talk" : A.emo;
    if (A.expr !== A.beat.emo && /talk|yell|grin|worried/.test(A.expr)) sy *= 1.012;
    const d = cam.pos.distanceTo({ x, y: y + 1.2 * sc, z } as never) / sc, [w, h, k] = tier(d);
    // the beat's prop rides on the sheet (gesture amount in 0.1 steps: one canvas per step)
    const prop = (Array.isArray(A.prop) ? [A.prop[0], Math.round(A.prop[1] * 10) / 10] : A.prop) as Prop, sit = o.mode === "sit";
    out.places.push({ key: `SH|${sheet}|${emo}|${sit ? "s" : ""}|${JSON.stringify(prop)}`, x, y, z, scale: sc, sx, sy, size: [w, h, k], draw: (p) => drawSheet(p, sheet, emo, { sit, prop }) });
  } else {
    const fo: FrontOpts = {
      mode: o.mode ?? "stand", phase: o.phase, expr: o.face ?? A.expr, prop: A.prop, look: A.look, headTilt: A.headTilt, tilt: o.tilt,
      facing: A.facing ?? o.facing, wave: A.wave, blink: lidAt(c.t, who.i, A.swaps), fxT: A.fxT, slash: o.slash,
    };
    const pl = person(cam, who, x, y, z, FRONT, fo, {}, sc);
    pl.sx = sx; pl.sy = sy;
    out.places.push(pl);
  }
  if (o.shadow !== false) blob(cam, out, x, y, z, sc);
  return A;
};
