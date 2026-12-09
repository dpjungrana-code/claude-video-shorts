// Per-beat character acting inside ONE continuous camera move: every narration beat (~1.5-3 s) a character can switch
// emotion, pose and hand-held prop without a cut. A beat list is [time, state] steps; the state at time t is the last
// step at or before t + LEAD (reactions land 2 frames before the word, like the cuts used to). Every switch gets a
// blink (lidAt swaps) and a squash-and-stretch "beat pop"; between switches the body breathes and talking mouths flap
// on the spoken words. Works for both the drawn bean-heads (toon.ts faces) and the 3x2 emotion sprite sheets.
import { Expr, Prop } from "./toon";
import { LEAD } from "./cast";
import { Timeline } from "./timeline";

/** the story-level emotions (what a scene writer picks); mapped onto toon faces and sprite-sheet cells */
export type Emo = "neutral" | "talk" | "laugh" | "cry" | "angry" | "shocked" | "thinking" | "pleading" | "smug";
export const EMOS: Emo[] = ["neutral", "talk", "laugh", "cry", "angry", "shocked", "thinking", "pleading", "smug"];
/** drawn-face expression per emotion (closed mouth); `talk` frames swap in OPEN below */
export const FACE_OF: Record<Emo, Expr> = {
  neutral: "neutral", talk: "talk", laugh: "laugh", cry: "cry", angry: "angry", shocked: "shock",
  thinking: "thinking", pleading: "pleading", smug: "smug",
};
/** the open-mouth variant used on talking frames */
const OPEN: Partial<Record<Emo, Expr>> = { neutral: "talk", angry: "yell", thinking: "talk", smug: "grin", pleading: "worried", talk: "talk" };
/** 3x2 sheet layout: top row [laugh, cry, angry], bottom row [shocked, thinking, talk]; other emotions borrow a cell */
export const SHEET_CELL: Record<Emo, number> = { laugh: 0, cry: 1, angry: 2, shocked: 3, thinking: 4, talk: 5, neutral: 5, pleading: 1, smug: 0 };

export type HeldKind = "knife" | "phone" | "notebook" | "handcuffs" | "card" | "stamp" | "box" | "hammer" | "point" | "reach";
/** one acting beat: emotion, optional prop (k animates 0 -> `to` over `ease` s from the beat), pose extras */
export type Beat = {
  t: number; emo: Emo;
  prop?: HeldKind | "cuffs" | "file" | "shrug" | "chest" | "bag" | null; to?: number; ease?: number;
  /** talk = mouth flaps on this beat even if it is not the character's own line */ talk?: boolean;
  look?: number; headTilt?: number; facing?: -1 | 0 | 1; wave?: boolean;
  /** turn toward this set-local point [x, z] (a talk partner, the door) while standing */ faceTo?: [number, number];
};
export type Acting = { expr: Expr; prop: Prop; swaps: number[]; since: number; beat: Beat; look?: number; headTilt?: number; facing?: -1 | 0 | 1; wave?: number; emo: Emo; fxT: number;
  /** the previous beat's emotion (brows / lids blend from it) and the character's mouth is on the voice this frame */
  prev: Emo; talking: boolean };

const smooth = (x: number) => { const u = Math.max(0, Math.min(1, x)); return u * u * (3 - 2 * u); };
/** mouth open on this frame? (flaps ~5 Hz while a word of `lines` is being spoken) */
export const speaking = (tl: Timeline, t: number, lines: number[] | null) =>
  tl.words.some((w) => (!lines || lines.includes(w.s)) && t >= w.t0 && t < w.t1 - 0.04) && Math.floor(t * 30 / 3) % 2 === 0;

/** a word of `lines` (null = any line) is being spoken at t: the lip-sync envelope then drives the mouth */
export const onVoice = (tl: Timeline, t: number, lines: number[] | null) =>
  tl.words.some((w) => (!lines || lines.includes(w.s)) && t >= w.t0 - 0.03 && t < w.t1);

/** the acting state at time t from a beat list (sorted or not) */
export const act = (beats: Beat[], t: number, o: { tl?: Timeline; ownLines?: number[] } = {}): Acting => {
  const bs = beats.slice().sort((a, b) => a.t - b.t);
  let i = 0;
  for (let k = 0; k < bs.length; k++) if (t >= bs[k].t - LEAD) i = k;
  const b = bs[i] ?? { t: 0, emo: "neutral" as Emo };
  const since = t - (b.t - LEAD);
  const talkNow = (b.talk || (o.ownLines && o.tl)) && o.tl ? speaking(o.tl, t, b.talk ? null : o.ownLines ?? null) : false;
  const talking = (b.talk || (o.ownLines && o.tl)) && o.tl ? onVoice(o.tl, t, b.talk ? null : o.ownLines ?? null) : false;
  const base = FACE_OF[b.emo];
  const expr: Expr = talkNow && b.emo !== "cry" && b.emo !== "laugh" && b.emo !== "shocked" ? OPEN[b.emo] ?? base : base;
  let prop: Prop = null;
  if (b.prop === "cuffs" || b.prop === "file" || b.prop === "shrug" || b.prop === "chest" || b.prop === "bag") prop = b.prop;
  else if (b.prop) {
    // the gesture animates in from the previous beat's amount (same prop) or from rest
    const prev = bs[i - 1], k0 = prev && prev.prop === b.prop ? prev.to ?? 1 : 0, k1 = b.to ?? 1;
    const k = k0 + (k1 - k0) * smooth(since / (b.ease ?? 0.35));
    const kind = b.prop === "notebook" ? "notebook" : b.prop;
    prop = [kind, kind === "notebook" ? (t * 1.3) % 1 : k] as Prop;
  }
  return {
    expr, prop, since, beat: b, emo: b.emo, prev: (bs[i - 1] ?? b).emo, talking: !!talking, swaps: bs.slice(1).map((x) => x.t), look: b.look, headTilt: b.headTilt, facing: b.facing,
    wave: b.wave ? Math.sin(t * 8) : undefined,
    fxT: Math.floor(t * 8) / 8, // face effects at 8 fps: each step is one canvas, reused by every tab frame in it
  };
};

/** squash-and-stretch [sx, sy] on a beat switch (`since` s ago) + breathing; amp 1 = sprite sheets, ~0.5 drawn cards */
export const bodyScale = (t: number, since: number, seed = 0, amp = 1): [number, number] => {
  const br = 0.011 * amp * Math.sin((t + seed * 0.37) * (2 * Math.PI / 3.1));
  let sx = 1 - 0.5 * br, sy = 1 + br;
  if (since >= 0 && since < 0.42) {
    // anticipation squash -> stretch -> damped settle (a spring hit)
    const k = Math.exp(-since * 9) * Math.cos(since * 26), a = 0.075 * amp * k;
    sx *= 1 + a; sy *= 1 - a;
  }
  return [Math.round(sx * 400) / 400, Math.round(sy * 400) / 400];
};
