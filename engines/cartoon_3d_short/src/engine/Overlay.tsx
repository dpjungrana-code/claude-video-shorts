// Burned-in overlays for @Dp Jung shorts: Noto Sans Devanagari Bold subtitles (1-3 word chunks, thick ink outline,
// the spoken word in yellow, a small pop on each new chunk), the subtle "@Dp Jung" watermark bottom-right and the
// closing "@Dp Jung" call to action. Everything is timed from the Whisper-aligned words in the timeline (same words
// the mix uses), so the last subtitle ends exactly with the voice.
import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { Timeline, chunks, TLWord } from "./timeline";
import { DEV_STACK, LATIN_STACK } from "./fonts";

const INK = "#140f14", YELLOW = "#ffe21a";
const FORBIDDEN = /surakshit/i;

/** text with a thick outside outline: an ink stroke layer under a clean fill layer (identical layout) */
const Outlined: React.FC<{ parts: { text: string; color: string }[]; size: number; stroke: number; family: string; style?: React.CSSProperties }> = ({ parts, size, stroke, family, style }) => {
  const base: React.CSSProperties = { fontFamily: family, fontWeight: 700, fontSize: size, lineHeight: 1.25, textAlign: "center", whiteSpace: "pre-wrap", ...style };
  const body = (stroke: boolean) => parts.map((p, i) => (
    <span key={i} style={stroke ? { color: INK } : { color: p.color }}>{p.text}</span>
  ));
  return (
    <div style={{ position: "relative" }}>
      <div style={{ ...base, WebkitTextStroke: `${stroke}px ${INK}`, position: "absolute", inset: 0 }}>{body(true)}</div>
      <div style={{ ...base, position: "relative" }}>{body(false)}</div>
    </div>
  );
};

export const Subtitles: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useCurrentFrame(), t = f / tl.fps;
  const caps = React.useMemo(() => chunks(tl.words), [tl.words]);
  let cur: TLWord[] | null = null, start = 0;
  for (let i = 0; i < caps.length; i++) {
    const cap = caps[i], a = cap[0].t0, nxt = i + 1 < caps.length ? caps[i + 1][0].t0 : cap[cap.length - 1].t1 + 0.5;
    const end = Math.min(nxt, cap[cap.length - 1].t1 + 0.45);
    if (t >= a && t < end) { cur = cap; start = a; break; }
  }
  if (!cur) return null;
  const active = cur.findIndex((w, k) => t >= w.t0 && (k + 1 >= cur!.length || t < cur![k + 1].t0));
  const parts = cur.map((w, k) => ({ text: (k ? " " : "") + w.w, color: k === Math.max(0, active) ? YELLOW : "#ffffff" }));
  const pop = Math.min(1, (t - start) / 0.09), sc = 0.88 + 0.12 * pop;
  const W = tl.width, s = W / 1080;
  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center", paddingBottom: 470 * s, paddingLeft: 60 * s, paddingRight: 60 * s }}>
      <div style={{ transform: `scale(${sc})` }}>
        <Outlined parts={parts} size={92 * s} stroke={16 * s} family={DEV_STACK} />
      </div>
    </AbsoluteFill>
  );
};

export const Watermark: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const s = tl.width / 1080;
  if (FORBIDDEN.test(tl.brand)) throw new Error("BRANDING: this studio is @Dp Jung only");
  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "flex-end", padding: `0 ${36 * s}px ${44 * s}px 0`, opacity: 0.6 }}>
      <Outlined parts={[{ text: tl.brand, color: "#ffffff" }]} size={46 * s} stroke={7 * s} family={LATIN_STACK} />
    </AbsoluteFill>
  );
};

/** closing call to action: a card during the last line, then centre-screen in the tail after the voice */
export const CTA: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useCurrentFrame(), t = f / tl.fps, s = tl.width / 1080;
  const last = tl.lines[tl.lines.length - 1];
  if (!last || t < last.t0) return null;
  const tail = t >= tl.voice_end + 0.1 && tl.duration - tl.voice_end > 0.7;
  const k = Math.min(1, (t - (tail ? tl.voice_end + 0.1 : last.t0)) / 0.25);
  return (
    <AbsoluteFill style={{ justifyContent: tail ? "center" : "flex-start", alignItems: "center", paddingTop: tail ? 0 : 230 * s, opacity: k }}>
      <div style={{ transform: `scale(${0.9 + 0.1 * k})`, display: "flex", flexDirection: "column", alignItems: "center", gap: 10 * s,
        background: "rgba(20,15,30,0.55)", borderRadius: 36 * s, padding: `${26 * s}px ${48 * s}px` }}>
        <Outlined parts={[{ text: tl.brand, color: YELLOW }]} size={(tail ? 120 : 84) * s} stroke={12 * s} family={LATIN_STACK} />
        <Outlined parts={[{ text: "Share · Follow · Comment", color: "#ffffff" }]} size={(tail ? 54 : 44) * s} stroke={8 * s} family={LATIN_STACK} />
      </div>
    </AbsoluteFill>
  );
};
