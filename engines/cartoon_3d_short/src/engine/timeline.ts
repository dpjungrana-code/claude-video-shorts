// The timeline contract between the Python pipeline (engines/cartoon_3d_short/pipeline.py `prepare`) and Remotion.
// pipeline.py writes it from the project.json + the Whisper-aligned voiceover; the composition receives it as its
// input props, so the picture, subtitles and mix all run on the same word timings (zero drift).
import { useCurrentFrame, useVideoConfig } from "remotion";

/** a spoken word: display text, onset / end (s), line index; hl = caption highlight (y = yellow key word, r = crimson twist word) */
export type TLWord = { w: string; t0: number; t1: number; s: number; hl?: "y" | "r" };
/** a motion-graphics accent synced to the voice / SFX (pipeline.py resolves `at` words into t):
 *  date = slam-in date badge (text, sub), stamp = red 不起訴 slam + screen shake, speed = focus speed lines,
 *  shake = screen micro-shake, pop = sticker card (text) */
export type TLGfx = { kind: "date" | "stamp" | "speed" | "shake" | "pop"; t: number; dur?: number; text?: string; sub?: string; color?: string; amp?: number };
export type TLLine = { i: number; text: string; t0: number; t1: number; f0: number; f1: number };
export type TLShot = { id: number; key: string; loc: string; line: number; a: number; b: number; label: string };
export type Timeline = {
  project: string; brand: string; fps: number; frames: number; duration: number; width: number; height: number;
  lines: TLLine[]; words: TLWord[]; shots: TLShot[];
  drop_frame: number | null; drop_time: number | null; voice_end: number; own_voice: boolean; estimated: boolean;
  /** white flash frames after the hook (upstream FLASH_AT) */
  flash: number[];
  /** crossfade length (frames) into a shot, by shot id */
  xfade: Record<string, number>;
  /** motion-graphics accents (date badges, stamp slam, speed lines, shakes) */
  gfx?: TLGfx[];
  /** lip-sync: normalised 0..1 voice loudness per timeline frame (pipeline.py: RMS of the voiceover, build/lipsync.json) */
  lip?: number[];
  /** opt-in: draw characters from static 3x2 AI emotion sheets (public/cast) instead of the articulated rig */
  staticCast?: boolean;
  /** scenes written as data in project.json (a project's jsonscene.ts compiles them; keys override code scenes) */
  scenes?: Record<string, unknown>;
  /** frames the QA contact sheet renders (one representative frame per shot); filled by calculateMetadata */
  qaFrames?: { id: number; key: string; frame: number; label: string }[];
  /** QA stills per second of a shot (continuous scenes are long: several stills each); default 1 per 3.2 s */
  qaEvery?: number;
  /** output frame rate when it differs from `fps` (FAST_MODE renders 24 fps): the story stays on the timeline's frames */
  renderFps?: number;
  /** QA: the composition is qaFrames.length frames long and output frame i shows qaFrames[i] (one still per shot,
   *  rendered by renderFrames so each browser tab stays loaded across many stills) */
  qaSequence?: boolean;
  /** test switches (stills only) */
  post?: Partial<{ ink: boolean; lens: boolean; bloom: boolean; grade: boolean; dpr: number; overlays: boolean }>;
};

export const PUNCT = "।,!?—.:;";
/** strip punctuation for word matching */
const bare = (s: string) => s.replace(/[।,!?—.:;"'“”‘’()…\-]/g, "");

/** 1-3 word caption chunks; break after punctuation and at line ends (same rule as the ASS subtitles of the Blender
 *  engine: audio_sub_composer.chunks) */
export const chunks = (words: TLWord[], wmax = 3, maxChars = 16) => {
  const caps: TLWord[][] = [];
  let cur: TLWord[] = [];
  words.forEach((w, i) => {
    // a punctuation-only token ("—") never flashes alone: it rides on the chunk before it
    if (!bare(w.w).trim()) {
      const tgt = cur.length ? cur : caps[caps.length - 1];
      if (tgt && tgt.length) { const l = tgt[tgt.length - 1]; tgt[tgt.length - 1] = { ...l, w: l.w + " " + w.w.trim() }; }
      if (cur.length && i + 1 < words.length && words[i + 1].s !== w.s) { caps.push(cur); cur = []; }
      return;
    }
    // a highlighted key word opens its own chunk (it lands as the first, punchiest word on screen)
    if (w.hl && cur.length >= 2) { caps.push(cur); cur = []; }
    cur.push(w);
    const L = cur.reduce((a, x) => a + x.w.length, 0);
    const nxtLine = i + 1 < words.length && words[i + 1].s !== w.s;
    const punct = PUNCT.includes(w.w.slice(-1));
    if (punct || nxtLine || cur.length >= wmax || L > maxChars) { caps.push(cur); cur = []; }
  });
  if (cur.length) caps.push(cur);
  return caps;
};

/** time (s) of the first word of line `li` that starts with `sub` (nth match); falls back to a fraction of the line */
export const wordTime = (tl: Timeline, li: number, sub: string, nth = 0, edge: "t0" | "t1" = "t0") => {
  const ws = tl.words.filter((w) => w.s === li);
  const hits = ws.filter((w) => bare(w.w).startsWith(bare(sub)));
  const w = hits[Math.min(nth, hits.length - 1)];
  if (w) return w[edge];
  const L = tl.lines[li];
  return L ? L.t0 + 0.5 * (L.t1 - L.t0) : 0;
};

/** the timeline (story) frame shown at the current output frame: identical at the timeline's fps; at another output
 *  rate (FAST_MODE 24 fps) the nearest story frame, so every shot, word and cut keeps its time */
export const storyFrame = (f: number, tl: Timeline, outFps: number) => {
  if (tl.qaSequence && tl.qaFrames?.length) return tl.qaFrames[Math.max(0, Math.min(tl.qaFrames.length - 1, f))].frame;
  return outFps === tl.fps ? f : Math.max(0, Math.min(tl.frames - 1, Math.round((f * tl.fps) / outFps)));
};
export const useStoryFrame = (tl: Timeline) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  return storyFrame(f, tl, fps);
};

/** voice loudness 0..1 at time t: the pipeline's RMS envelope when present, else a syllable-rate envelope built from
 *  the word timings (text-length estimates / old timelines), so mouths always move on the words */
export const lipAt = (tl: Timeline, t: number) => {
  if (tl.lip && tl.lip.length) return tl.lip[Math.max(0, Math.min(tl.lip.length - 1, Math.round(t * tl.fps)))] ?? 0;
  const w = tl.words.find((x) => t >= x.t0 && t < x.t1);
  if (!w) return 0;
  const n = Math.max(1, Math.round(bare(w.w).length / 2.6)), u = (t - w.t0) / Math.max(0.05, w.t1 - w.t0);
  return 0.3 + 0.65 * Math.abs(Math.sin(Math.PI * n * u));
};
