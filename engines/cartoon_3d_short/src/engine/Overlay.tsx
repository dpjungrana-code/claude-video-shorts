// Burned-in overlays for @Dp Jung shorts.
//   Captions   punchy Nepali captions: 1-3 words at a time, Noto Sans Devanagari Black (ExtraBold / Bold fallback) with a
//              thick dark outline and a drop shadow, centred at ~70 % of the height (68-72 %: just below the characters'
//              mouths / chins in close-ups, never over a face, still clear of the YouTube / TikTok bottom UI), spring
//              pop-in on every chunk, the spoken word pops again, key words in yellow #FFD60A and twist words in crimson
//              #FF3B30. Every chunk is timed from its words' own Whisper start / end (pipeline.py anchor_words): it
//              appears on its first word and leaves 0.4 s after its last word, never stretched across a pause.
//   Watermark  the subtle "@Dp Jung" bottom-right.
//   CTA        the closing "@Dp Jung" call to action: a card that springs in on the last line, then a centre-screen
//              animated finale (bouncing letters, pulsing Follow pill, shimmer, wiggling bell) that keeps moving to
//              the very last frame, so the end never drags.
import React from "react";
import { AbsoluteFill, spring } from "remotion";
import { Timeline, chunks, TLWord, useStoryFrame } from "./timeline";
import { DEV_STACK, LATIN_STACK } from "./fonts";

const INK = "#0e0a12", YELLOW = "#FFD60A", RED = "#FF3B30";
const FORBIDDEN = /surakshit/i;
/** captions appear a hair before the word onset (reading lead), never after it */
const CAP_LEAD = 0.06;
/** caption centre line (fraction of the frame height) */
const CAP_Y = 0.7;

/** text with a thick outside outline + drop shadow: a stroke layer under a clean fill layer (identical layout) */
const Outlined: React.FC<{ parts: { text: string; color: string; scale?: number }[]; size: number; stroke: number; family: string; weight?: number; shadow?: number; style?: React.CSSProperties }> =
  ({ parts, size, stroke, family, weight = 700, shadow = 0, style }) => {
    const base: React.CSSProperties = { fontFamily: family, fontWeight: weight, fontSize: size, lineHeight: 1.22, textAlign: "center", whiteSpace: "pre-wrap", ...style };
    const body = (ink: boolean) => parts.map((p, i) => (
      <span key={i} style={{ color: ink ? INK : p.color, display: "inline-block", transform: p.scale && p.scale !== 1 ? `scale(${p.scale})` : undefined, transformOrigin: "50% 70%" }}>{p.text}</span>
    ));
    return (
      <div style={{ position: "relative" }}>
        <div style={{ ...base, WebkitTextStroke: `${stroke}px ${INK}`, position: "absolute", inset: 0, filter: shadow ? `drop-shadow(0 ${shadow}px 0 rgba(0,0,0,0.55))` : undefined }}>{body(true)}</div>
        <div style={{ ...base, position: "relative" }}>{body(false)}</div>
      </div>
    );
  };

export const Subtitles: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useStoryFrame(tl), t = f / tl.fps;
  const caps = React.useMemo(() => chunks(tl.words, 3, 16), [tl.words]);
  let cur: TLWord[] | null = null, start = 0;
  for (let i = 0; i < caps.length; i++) {
    const cap = caps[i], a = cap[0].t0 - CAP_LEAD, nxt = i + 1 < caps.length ? caps[i + 1][0].t0 - CAP_LEAD : cap[cap.length - 1].t1 + 0.5;
    const end = Math.min(nxt, cap[cap.length - 1].t1 + 0.4);
    if (t >= a && t < end) { cur = cap; start = a; break; }
  }
  if (!cur) return null;
  const active = cur.findIndex((w, k) => t >= w.t0 - CAP_LEAD && (k + 1 >= cur!.length || t < cur![k + 1].t0 - CAP_LEAD));
  const parts = cur.map((w, k) => {
    const on = k === Math.max(0, active), since = t - (w.t0 - CAP_LEAD);
    const pop = on ? 1 + 0.12 * Math.max(0, 1 - since / 0.18) : 1;
    return { text: (k ? " " : "") + w.w, color: w.hl === "r" ? RED : w.hl === "y" ? YELLOW : on ? "#ffffff" : "#f4f1ea", scale: pop };
  });
  const sp = spring({ frame: Math.max(0, Math.round((t - start) * tl.fps)), fps: tl.fps, config: { damping: 11, stiffness: 260, mass: 0.55 } });
  const sc = 0.55 + 0.45 * sp, s = tl.width / 1080, H = tl.height;
  const key = cur.some((w) => w.hl);
  return (
    <AbsoluteFill style={{ justifyContent: "flex-start", alignItems: "center", paddingTop: CAP_Y * H - (key ? 72 : 64) * s, paddingLeft: 56 * s, paddingRight: 56 * s }}>
      <div style={{ transform: `scale(${sc}) rotate(${key ? (1 - sp) * -4 : 0}deg)`, transformOrigin: "50% 60%" }}>
        <Outlined parts={parts} size={(key ? 118 : 104) * s} stroke={22 * s} weight={900} shadow={9 * s} family={DEV_STACK} />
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

/** a small bell (subscribe-style) drawn in SVG, wiggling */
const Bell: React.FC<{ size: number; rot: number }> = ({ size, rot }) => (
  <svg width={size} height={size} viewBox="0 0 64 64" style={{ transform: `rotate(${rot}deg)`, transformOrigin: "50% 10%" }}>
    <path d="M32 6c-11 0-18 8-18 20v12l-6 8h48l-6-8V26C50 14 43 6 32 6z" fill={YELLOW} stroke={INK} strokeWidth={5} strokeLinejoin="round" />
    <circle cx={32} cy={52} r={6} fill={YELLOW} stroke={INK} strokeWidth={5} />
  </svg>
);

/** closing call to action: springs in on the last line, then the centre-screen finale until the last frame */
export const CTA: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useStoryFrame(tl), t = f / tl.fps, s = tl.width / 1080;
  const last = tl.lines[tl.lines.length - 1];
  if (!last || t < last.t0) return null;
  if (FORBIDDEN.test(tl.brand)) throw new Error("BRANDING: this studio is @Dp Jung only");
  const tail = t >= tl.voice_end + 0.05 && tl.duration - tl.voice_end > 0.5;
  const t0 = tail ? tl.voice_end + 0.05 : last.t0, fr = Math.round((t - t0) * tl.fps);
  const sp = spring({ frame: fr, fps: tl.fps, config: { damping: 10, stiffness: 180, mass: 0.7 } });
  const pulse = 1 + 0.05 * Math.sin(t * 7.5), bell = 18 * Math.sin(t * 14) * Math.exp(-((t - t0) % 1.6) * 2.2);
  const shimmer = ((t - t0) * 0.7) % 1.4;
  const letters = tl.brand.split("");
  const brandSize = (tail ? 132 : 88) * s;
  return (
    <AbsoluteFill style={{ justifyContent: tail ? "center" : "flex-start", alignItems: "center", paddingTop: tail ? 0 : 210 * s }}>
      <div style={{ transform: `translateY(${(1 - sp) * (tail ? 120 : -160) * s}px) scale(${0.7 + 0.3 * sp})`, opacity: Math.min(1, sp * 1.4),
        display: "flex", flexDirection: "column", alignItems: "center", gap: 14 * s, position: "relative", overflow: "hidden",
        background: "rgba(16,12,28,0.62)", borderRadius: 40 * s, padding: `${28 * s}px ${52 * s}px`, border: `${4 * s}px solid rgba(255,214,10,0.85)` }}>
        <div style={{ position: "absolute", top: 0, bottom: 0, width: 90 * s, left: `${(shimmer - 0.2) * 100}%`, transform: "skewX(-20deg)",
          background: "linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,0.28), rgba(255,255,255,0))" }} />
        <div style={{ display: "flex", alignItems: "center", gap: 16 * s }}>
          <Bell size={(tail ? 92 : 64) * s} rot={bell} />
          <div style={{ display: "flex" }}>
            {letters.map((ch, i) => {
              const b = tail ? Math.max(0, Math.sin(t * 6 - i * 0.45)) * 14 * s : 0;
              return <div key={i} style={{ transform: `translateY(${-b}px)` }}><Outlined parts={[{ text: ch === " " ? " " : ch, color: YELLOW }]} size={brandSize} stroke={13 * s} weight={900} shadow={7 * s} family={LATIN_STACK} /></div>;
            })}
          </div>
        </div>
        <div style={{ display: "flex", gap: 18 * s, alignItems: "center" }}>
          <div style={{ transform: `scale(${pulse})`, background: RED, borderRadius: 999, padding: `${10 * s}px ${34 * s}px`, border: `${4 * s}px solid ${INK}` }}>
            <Outlined parts={[{ text: "FOLLOW", color: "#ffffff" }]} size={(tail ? 54 : 40) * s} stroke={6 * s} weight={900} family={LATIN_STACK} />
          </div>
          <Outlined parts={[{ text: "Share · Comment", color: "#ffffff" }]} size={(tail ? 46 : 36) * s} stroke={7 * s} family={LATIN_STACK} />
        </div>
      </div>
    </AbsoluteFill>
  );
};
