// Anime-style kinetic accents over the picture, synced to the voice / SFX through timeline.gfx (pipeline.py resolves
// each accent's anchor word into a time): slam-in date badges (NOV 1 / NOV 16), the red 不起訴 stamp slam with a screen
// micro-shake, focus speed lines on shock beats, sticker pops. All of it is HTML/SVG over the canvas: crisp at any
// render scale, never part of the 3D world (so never mirrored), and a pure function of the frame.
import React from "react";
import { AbsoluteFill, spring } from "remotion";
import { Timeline, TLGfx, useStoryFrame } from "./timeline";
import { CJK_STACK, LATIN_STACK } from "./fonts";

const INK = "#0e0a12";
const active = (g: TLGfx, t: number, pre = 0) => t >= g.t - pre && t < g.t + (g.dur ?? 2);

/** screen shake offset (px at 1080 wide) at story time t: decaying, sign-flipping, from stamp / shake accents */
export const shakeAt = (tl: Timeline, t: number): [number, number] => {
  let x = 0, y = 0;
  for (const g of tl.gfx ?? []) {
    if (g.kind !== "stamp" && g.kind !== "shake") continue;
    const k = t - g.t;
    if (k < 0 || k > 0.45) continue;
    const a = (g.amp ?? (g.kind === "stamp" ? 26 : 14)) * Math.exp(-k * 9);
    x += a * Math.sin(k * 95); y += 0.7 * a * Math.cos(k * 77);
  }
  return [x, y];
};

const DateBadge: React.FC<{ g: TLGfx; t: number; fps: number; s: number }> = ({ g, t, fps, s }) => {
  const k = t - g.t, dur = g.dur ?? 2.4, sp = spring({ frame: Math.round(k * fps), fps, config: { damping: 9, stiffness: 240, mass: 0.6 } });
  const out = Math.max(0, (k - (dur - 0.3)) / 0.3);
  return (
    <AbsoluteFill style={{ justifyContent: "flex-start", alignItems: "flex-start", padding: `${300 * s}px 0 0 ${60 * s}px` }}>
      <div style={{ transform: `translateX(${-out * 700 * s}px) scale(${2.2 - 1.2 * sp}) rotate(${-7 + 3 * (1 - sp)}deg)`, transformOrigin: "0% 50%",
        opacity: Math.min(1, sp * 2), background: g.color ?? "#d4373b", border: `${7 * s}px solid ${INK}`, borderRadius: 18 * s,
        boxShadow: `${10 * s}px ${12 * s}px 0 rgba(0,0,0,0.45)`, padding: `${14 * s}px ${34 * s}px`, display: "flex", flexDirection: "column", alignItems: "center" }}>
        <div style={{ fontFamily: LATIN_STACK, fontWeight: 900, fontSize: 92 * s, color: "#fff", lineHeight: 1, letterSpacing: 2 * s }}>{g.text}</div>
        {g.sub && <div style={{ fontFamily: CJK_STACK, fontWeight: 900, fontSize: 40 * s, color: "#ffe9a8", lineHeight: 1.2 }}>{g.sub}</div>}
      </div>
    </AbsoluteFill>
  );
};

const Stamp: React.FC<{ g: TLGfx; t: number; s: number }> = ({ g, t, s }) => {
  const k = t - g.t, dur = g.dur ?? 2.8;
  // 5-frame slam from 3x above the paper, a tiny overshoot, then hold and fade
  const slam = k < 0 ? 0 : Math.min(1, k / 0.17), sc = 1 + 2.2 * (1 - slam) ** 2 - (k > 0.17 && k < 0.3 ? 0.06 * Math.sin((k - 0.17) / 0.13 * Math.PI) : 0);
  const fade = Math.min(1, Math.max(0, (dur - k) / 0.4));
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", paddingBottom: 380 * s }}>
      {k >= 0.17 && <div style={{ position: "absolute", width: 760 * s, height: 760 * s, borderRadius: "50%", opacity: Math.max(0, 0.5 - (k - 0.17) * 1.5) * fade,
        background: "radial-gradient(circle, rgba(255,59,48,0.55) 0%, rgba(255,59,48,0) 70%)", transform: `scale(${0.6 + (k - 0.17) * 2})` }} />}
      <div style={{ transform: `scale(${sc}) rotate(-11deg)`, opacity: (k < 0 ? 0 : Math.min(1, 0.35 + slam)) * fade,
        border: `${18 * s}px solid #d21f26`, borderRadius: 30 * s, padding: `${6 * s}px ${40 * s}px`, background: "rgba(255,248,236,0.16)",
        fontFamily: CJK_STACK, fontWeight: 900, fontSize: 210 * s, color: "#d21f26", lineHeight: 1.1, letterSpacing: 6 * s,
        textShadow: `0 0 ${2 * s}px rgba(120,0,0,0.6)` }}>{g.text ?? "不起訴"}</div>
    </AbsoluteFill>
  );
};

/** radial focus speed lines from the frame edge toward the centre, flickering at 12 fps */
const Speed: React.FC<{ g: TLGfx; t: number; W: number; H: number }> = ({ g, t, W, H }) => {
  const k = t - g.t, dur = g.dur ?? 0.9, a = Math.min(1, k / 0.08) * Math.min(1, (dur - k) / 0.25);
  const step = Math.floor(t * 12), n = 46, cx = W / 2, cy = H * 0.42, lines: React.ReactNode[] = [];
  for (let i = 0; i < n; i++) {
    const r = Math.sin((i + 1) * 91.3 + step * 17.1) * 43758.5453, h = r - Math.floor(r);
    const ang = (i / n) * Math.PI * 2 + h * 0.08, inner = (0.36 + 0.14 * h) * Math.max(W, H), outer = Math.max(W, H);
    const w = (0.004 + 0.01 * h) * W;
    const p = (rr: number, d: number) => `${cx + rr * Math.cos(ang + d)},${cy + rr * Math.sin(ang + d)}`;
    lines.push(<polygon key={i} points={`${p(inner, 0)} ${p(outer, w / outer)} ${p(outer, -w / outer)}`} fill="#ffffff" />);
  }
  return <AbsoluteFill style={{ opacity: 0.75 * Math.max(0, a) }}><svg width={W} height={H}>{lines}</svg></AbsoluteFill>;
};

const Pop: React.FC<{ g: TLGfx; t: number; fps: number; s: number }> = ({ g, t, fps, s }) => {
  const k = t - g.t, sp = spring({ frame: Math.round(k * fps), fps, config: { damping: 8, stiffness: 260, mass: 0.5 } });
  const fade = Math.min(1, Math.max(0, ((g.dur ?? 1.6) - k) / 0.25));
  return (
    <AbsoluteFill style={{ justifyContent: "flex-start", alignItems: "flex-end", padding: `${380 * s}px ${90 * s}px 0 0` }}>
      <div style={{ transform: `scale(${sp}) rotate(${8 * Math.sin(t * 5)}deg)`, opacity: fade, fontFamily: LATIN_STACK, fontWeight: 900, fontSize: 150 * s,
        color: g.color ?? "#FFD60A", WebkitTextStroke: `${10 * s}px ${INK}`, paintOrder: "stroke fill" }}>{g.text}</div>
    </AbsoluteFill>
  );
};

export const Motion: React.FC<{ tl: Timeline }> = ({ tl }) => {
  const f = useStoryFrame(tl), t = f / tl.fps, s = tl.width / 1080;
  const on = (tl.gfx ?? []).filter((g) => active(g, t, 0.02));
  if (!on.length) return null;
  return (
    <>
      {on.map((g, i) => g.kind === "date" ? <DateBadge key={i} g={g} t={t} fps={tl.fps} s={s} />
        : g.kind === "stamp" ? <Stamp key={i} g={g} t={t} s={s} />
        : g.kind === "speed" ? <Speed key={i} g={g} t={t} W={tl.width} H={tl.height} />
        : g.kind === "pop" ? <Pop key={i} g={g} t={t} fps={tl.fps} s={s} /> : null)}
    </>
  );
};
