// The @Dp Jung Fukuoka 2.5D short as a Remotion composition. Input props = the timeline pipeline.py writes from the
// Whisper-aligned custom voiceover (timeline.json); calculateMetadata sizes the video to the voice and lists one QA
// frame per shot. The film shell (post chain, crossfade layers, subtitles, watermark, CTA) is the engine's Short.
import React, { useMemo } from "react";
import { CalculateMetadataFunction } from "remotion";
import { Short, Film } from "../../../engines/cartoon_3d_short/src/engine/Short";
import { Timeline } from "../../../engines/cartoon_3d_short/src/engine/timeline";
import { useFonts } from "../../../engines/cartoon_3d_short/src/engine/fonts";
import { SHOTS } from "./shots";
import { FukuokaWorld } from "./world";

const FLASH = [1, 0.7, 0.4, 0.15];

/** every shot key in the timeline must exist here; shots must tile [0, frames) */
export const validate = (tl: Timeline) => {
  const bad = tl.shots.filter((s) => !SHOTS[s.key]).map((s) => s.key);
  if (bad.length) throw new Error(`timeline uses unknown shot keys: ${bad.join(", ")}`);
  tl.shots.forEach((s, i) => {
    if (s.id !== i) throw new Error(`shot ${i} has id ${s.id}`);
    if (s.b <= s.a) throw new Error(`shot ${i} (${s.key}) is empty`);
    if (i && s.a !== tl.shots[i - 1].b) throw new Error(`gap/overlap before shot ${i} (${s.key})`);
  });
  if (tl.shots[0].a !== 0 || tl.shots[tl.shots.length - 1].b !== tl.frames) throw new Error("shots do not cover the video");
  if (/surakshit/i.test(tl.brand) || tl.brand !== "@Dp Jung") throw new Error("BRANDING: this studio is @Dp Jung only");
};

export const shotAt = (tl: Timeline, f: number) => {
  let lo = 0, hi = tl.shots.length - 1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (tl.shots[m].a <= f) lo = m; else hi = m - 1; }
  return lo;
};

export const makeFilm = (tl: Timeline): Film => ({
  tl,
  makeWorld: () => new FukuokaWorld(tl),
  layersAt: (f) => {
    const i = shotAt(tl, f), s = tl.shots[i];
    // fading INTO the next shot (second half of a crossfade, before its first frame)
    const n = tl.shots[i + 1], xn = n ? tl.xfade[String(n.id)] ?? 0 : 0;
    if (n && xn && f >= n.a - Math.floor(xn / 2)) return [{ id: i, alpha: 1 }, { id: n.id, alpha: (f - (n.a - Math.floor(xn / 2)) + 1) / (xn + 1) }];
    const x = tl.xfade[String(s.id)] ?? 0;
    if (i > 0 && x && f < s.a + Math.ceil(x / 2)) return [{ id: i - 1, alpha: 1 }, { id: i, alpha: (f - (s.a - Math.floor(x / 2)) + 1) / (x + 1) }];
    return [{ id: i, alpha: 1 }];
  },
  flashAt: (f) => { for (const a of tl.flash) { const k = f - a; if (k >= 0 && k < FLASH.length) return FLASH[k]; } return 0; },
  background: "#05040a",
});

export const Fukuoka: React.FC<Timeline> = (tl) => {
  const ready = useFonts(); // signs and subtitles are painted with the bundled Noto fonts: wait for them
  // the props object is new on every render: key the film (and so the world, built once per tab) on the timeline's
  // stable contents, never on the props object, or every frame would rebuild all six sets
  const film = useMemo(() => makeFilm(tl), [tl.shots, tl.words, tl.lines, tl.flash, tl.xfade, tl.qaFrames, tl.qaSequence, tl.renderFps, tl.post]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!ready) return null;
  return <Short film={film} />;
};

export const calculateMetadata: CalculateMetadataFunction<Timeline> = ({ props }) => {
  validate(props);
  const qaFrames = props.shots.map((s) => ({ id: s.id, key: s.key, label: s.label, frame: Math.min(s.b - 1, s.a + Math.round(0.6 * (s.b - s.a))) }));
  // QA sequence: one output frame per shot (see Timeline.qaSequence)
  if (props.qaSequence) return { durationInFrames: qaFrames.length, fps: props.fps, width: props.width, height: props.height, props: { ...props, qaFrames } };
  // FAST_MODE: render at renderFps (24) over the same duration; story frames are mapped in useStoryFrame
  const fps = props.renderFps && props.renderFps !== props.fps ? props.renderFps : props.fps;
  const durationInFrames = fps === props.fps ? props.frames : Math.ceil((props.frames * fps) / props.fps - 1e-6);
  return { durationInFrames, fps, width: props.width, height: props.height, props: { ...props, qaFrames } };
};
