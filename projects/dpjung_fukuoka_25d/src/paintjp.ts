// Hand-painted Canvas2D textures for the Fukuoka sets, in the skill's texture rules (upstream reports/textures.md):
// per-tile colour jitter (+-10 %), soft blotches across tiles, seams painted in as dark tints (never pure black), no
// large flat areas. Cached by key through paint.ts ctex().
import * as THREE from "three";
import { ctex, jit } from "../../../engines/cartoon_3d_short/src/engine/paint";

type G = CanvasRenderingContext2D;
type R = () => number;
const U = (r: R, a: number, b: number) => a + (b - a) * r();
const blotch = (g: G, x: number, y: number, rad: number, rgb: string, a: number) => {
  const gr = g.createRadialGradient(x, y, 0, x, y, rad);
  gr.addColorStop(0, `rgba(${rgb},${a})`); gr.addColorStop(1, `rgba(${rgb},0)`);
  g.fillStyle = gr; g.fillRect(x - rad, y - rad, 2 * rad, 2 * rad);
};
const blotches = (g: G, r: R, W: number, H: number, n: number, dark = "60,50,60", light = "255,250,240", a = 0.08) => {
  for (let i = 0; i < n; i++) blotch(g, U(r, 0, W), U(r, 0, H), U(r, 40, 160), r() < 0.6 ? dark : light, a * U(r, 0.5, 1.2));
};
const rep = (t: THREE.Texture, x: number, y: number) => { t.repeat.set(x, y); return t; };

// ---------------- street ----------------
export const asphalt = () => ctex("jp_asphalt", 1024, 1024, (g, r) => {
  g.fillStyle = "#5d5f6e"; g.fillRect(0, 0, 1024, 1024);
  blotches(g, r, 1024, 1024, 40, "30,30,45", "150,150,170", 0.12);
  for (let i = 0; i < 9000; i++) { g.fillStyle = r() < 0.5 ? "rgba(30,30,40,0.35)" : "rgba(190,190,205,0.28)"; g.fillRect(r() * 1024, r() * 1024, 2, 2); }
  for (let i = 0; i < 5; i++) { // tar crack repairs
    g.strokeStyle = "rgba(25,25,35,0.55)"; g.lineWidth = 5; g.beginPath();
    let x = r() * 1024, y = r() * 1024; g.moveTo(x, y);
    for (let k = 0; k < 6; k++) { x += U(r, -60, 60); y += U(r, 20, 80); g.lineTo(x, y); }
    g.stroke();
  }
});
export const sidewalk = () => ctex("jp_sidewalk", 1024, 1024, (g, r) => {
  g.fillStyle = "#8f877c"; g.fillRect(0, 0, 1024, 1024);
  const S = 128;
  for (let y = 0; y < 1024; y += S) for (let x = 0; x < 1024; x += S) {
    g.fillStyle = jit(r, r() < 0.8 ? "#c9c0b1" : "#b9a993", 0.08, 6, 0.2); g.fillRect(x + 4, y + 4, S - 8, S - 8);
    g.fillStyle = "rgba(255,255,255,0.12)"; g.fillRect(x + 4, y + 4, S - 8, 5);
  }
  blotches(g, r, 1024, 1024, 18, "80,70,60", "255,250,235", 0.1);
});
/** yellow tactile paving strip (Japan) */
export const tactile = () => ctex("jp_tactile", 256, 256, (g) => {
  g.fillStyle = "#e8b625"; g.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 4; i++) { g.fillStyle = "#c99a1a"; g.fillRect(28 + i * 60, 20, 22, 216); g.fillStyle = "rgba(255,240,170,0.6)"; g.fillRect(30 + i * 60, 22, 6, 212); }
});

/** mid-rise facade with a grid of aluminium windows / balconies; `lit` = the night overlay (only lit windows, alpha) */
const facadeGrid = (wm: number, hm: number, seed: number) => {
  const cols = Math.max(2, Math.floor(wm / 2.4)), floors = Math.max(2, Math.floor(hm / 3.1));
  const out: { x: number; y: number; w: number; h: number; lit: boolean; warm: boolean }[] = [];
  let s = seed;
  const rnd = () => { s = (s * 16807 + 11) % 2147483647; return (s % 10000) / 10000; };
  for (let fl = 1; fl < floors; fl++) for (let c = 0; c < cols; c++) {
    const cw = wm / cols, x = c * cw + 0.35, y = hm - (fl + 1) * (hm / floors) + 0.55;
    out.push({ x, y, w: cw - 0.7, h: hm / floors - 1.2, lit: rnd() < 0.62, warm: rnd() < 0.75 });
  }
  return out;
};
export const jpFacade = (key: string, wm: number, hm: number, wall: string, seed: number, shopCol: string) => {
  const PX = Math.min(64, 2048 / Math.max(wm, hm)), W = Math.round(wm * PX), H = Math.round(hm * PX), m = (v: number) => v * PX;
  return ctex("jpf_" + key, W, H, (g, r) => {
    g.fillStyle = wall; g.fillRect(0, 0, W, H);
    // tile courses
    for (let y = 0; y < H; y += m(0.3)) { g.fillStyle = "rgba(0,0,0,0.05)"; g.fillRect(0, y, W, 2); }
    blotches(g, r, W, H, Math.round(wm * hm / 6) + 6, "70,60,70", "255,255,250", 0.09);
    for (let i = 0; i < 6; i++) { const x = U(r, 0, W); const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, "rgba(60,50,60,0.16)"); gr.addColorStop(1, "rgba(60,50,60,0)"); g.fillStyle = gr; g.fillRect(x, 0, U(r, 6, 20), H); }
    for (const w of facadeGrid(wm, hm, seed)) {
      g.fillStyle = "#3b4256"; g.fillRect(m(w.x), m(w.y), m(w.w), m(w.h));                       // dark glass
      g.fillStyle = "rgba(150,180,220,0.35)"; g.fillRect(m(w.x), m(w.y), m(w.w), m(w.h) * 0.35);  // sky reflection
      g.strokeStyle = "#c9cdd4"; g.lineWidth = Math.max(2, m(0.06)); g.strokeRect(m(w.x), m(w.y), m(w.w), m(w.h));
      g.beginPath(); g.moveTo(m(w.x + w.w / 2), m(w.y)); g.lineTo(m(w.x + w.w / 2), m(w.y + w.h)); g.stroke();
      g.fillStyle = "rgba(220,225,232,0.9)"; g.fillRect(m(w.x - 0.1), m(w.y + w.h) - 2, m(w.w + 0.2), m(0.12)); // balcony rail
      for (let k = 0; k < w.w / 0.25; k++) g.fillRect(m(w.x + k * 0.25), m(w.y + w.h * 0.6), 2, m(w.h * 0.4));
    }
    // ground-floor shop front
    g.fillStyle = shopCol; g.fillRect(0, H - m(3.1), W, m(0.7));
    g.fillStyle = "#454c60"; g.fillRect(m(0.3), H - m(2.4), W - m(0.6), m(2.4));
    g.fillStyle = "rgba(255,230,180,0.25)"; g.fillRect(m(0.3), H - m(2.4), W - m(0.6), m(0.9));
    g.strokeStyle = "#d2d6dc"; g.lineWidth = m(0.06);
    for (let x = m(0.3); x < W - m(0.3); x += m(1.4)) { g.beginPath(); g.moveTo(x, H - m(2.4)); g.lineTo(x, H); g.stroke(); }
  });
};
/** night overlay: only the lit windows (warm / cool), transparent elsewhere; drawn unlit with HDR colour */
export const jpFacadeNight = (key: string, wm: number, hm: number, seed: number) => {
  const PX = Math.min(32, 1024 / Math.max(wm, hm)), W = Math.round(wm * PX), H = Math.round(hm * PX), m = (v: number) => v * PX;
  const t = ctex("jpn_" + key, W, H, (g, r) => {
    g.clearRect(0, 0, W, H);
    for (const w of facadeGrid(wm, hm, seed)) if (w.lit) {
      g.fillStyle = w.warm ? "#ffd99a" : "#cfe4ff"; g.fillRect(m(w.x) + 2, m(w.y) + 2, m(w.w) - 4, m(w.h) - 4);
      g.fillStyle = "rgba(120,80,60,0.55)"; g.fillRect(m(w.x + w.w * U(r, 0.1, 0.6)), m(w.y) + 2, m(w.w * 0.18), m(w.h) - 4); // curtain
    }
    g.fillStyle = "#ffe7b8"; g.fillRect(m(0.3), H - m(2.4), W - m(0.6), m(2.3)); // shop window glow
  });
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
  return t;
};
export const roofTop = () => ctex("jp_rooftop", 512, 512, (g, r) => {
  g.fillStyle = "#8b8e98"; g.fillRect(0, 0, 512, 512); blotches(g, r, 512, 512, 12, "40,40,50", "220,220,230", 0.12);
});

// ---------------- interiors ----------------
export const wallpaper = (key: string, base: string, stripe: string) => ctex("jp_wp_" + key, 512, 512, (g, r) => {
  g.fillStyle = base; g.fillRect(0, 0, 512, 512);
  for (let x = 0; x < 512; x += 32) { g.fillStyle = stripe; g.fillRect(x, 0, 10, 512); }
  for (let i = 0; i < 260; i++) { g.fillStyle = "rgba(255,255,255,0.25)"; g.beginPath(); g.arc(r() * 512, r() * 512, 2, 0, 7); g.fill(); }
  blotches(g, r, 512, 512, 10, "90,70,70", "255,255,250", 0.07);
});
export const woodFloor = (key = "jp_floor", base = "#c98f58") => ctex(key, 1024, 1024, (g, r) => {
  const B = 1024 / 8;
  for (let i = 0; i < 8; i++) {
    let y = -U(r, 0, 300);
    while (y < 1024) {
      const len = U(r, 260, 520), col = jit(r, base, 0.1, 5, 0.15);
      g.fillStyle = col; g.fillRect(i * B + 2, y + 2, B - 4, len - 4);
      for (let k = 0; k < 7; k++) { g.strokeStyle = "rgba(90,50,25,0.22)"; g.lineWidth = 2; g.beginPath(); const x = i * B + U(r, 8, B - 8); g.moveTo(x, y + 6); g.bezierCurveTo(x + 6, y + len * 0.3, x - 6, y + len * 0.6, x + 3, y + len - 6); g.stroke(); }
      g.fillStyle = "rgba(255,240,215,0.15)"; g.fillRect(i * B + 2, y + 2, 6, len - 4);
      g.fillStyle = "rgba(70,35,20,0.55)"; g.fillRect(i * B, y + len - 2, B, 3);
      y += len;
    }
    g.fillStyle = "rgba(70,35,20,0.55)"; g.fillRect(i * B, 0, 3, 1024);
  }
});
export const curtain = (key: string, col: string) => ctex("jp_curtain_" + key, 512, 512, (g) => {
  g.fillStyle = col; g.fillRect(0, 0, 512, 512);
  for (let x = 0; x < 512; x += 2) { const k = 0.5 + 0.5 * Math.sin((x / 512) * Math.PI * 12); g.fillStyle = `rgba(20,10,30,${0.32 * k})`; g.fillRect(x, 0, 2, 512); g.fillStyle = `rgba(255,255,255,${0.12 * (1 - k)})`; g.fillRect(x, 0, 2, 512); }
});
export const velvet = () => ctex("jp_velvet", 1024, 512, (g, r) => {
  g.fillStyle = "#6d1a2e"; g.fillRect(0, 0, 1024, 512);
  for (let x = 0; x < 1024; x += 2) { const k = 0.5 + 0.5 * Math.sin((x / 1024) * Math.PI * 22 + 0.6 * Math.sin(x / 90)); g.fillStyle = `rgba(15,5,20,${0.5 * k})`; g.fillRect(x, 0, 2, 512); g.fillStyle = `rgba(255,170,190,${0.16 * (1 - k)})`; g.fillRect(x, 0, 2, 512); }
  blotches(g, r, 1024, 512, 8, "20,0,20", "255,200,220", 0.1);
});
export const stageFloor = () => ctex("jp_stagefloor", 1024, 1024, (g, r) => {
  const B = 1024 / 10;
  for (let i = 0; i < 10; i++) { g.fillStyle = jit(r, "#5a3a2a", 0.12, 6, 0.2); g.fillRect(i * B + 2, 0, B - 4, 1024); g.fillStyle = "rgba(255,220,180,0.08)"; g.fillRect(i * B + 2, 0, 5, 1024); g.fillStyle = "rgba(20,10,10,0.6)"; g.fillRect(i * B, 0, 3, 1024); }
  blotches(g, r, 1024, 1024, 14, "20,10,10", "255,220,180", 0.1);
});
/** soft radial light pool (alpha) for the spot on the stage floor (additive, unlit) */
export const lightPool = () => ctex("jp_pool", 512, 512, (g) => {
  const gr = g.createRadialGradient(256, 256, 0, 256, 256, 256);
  gr.addColorStop(0, "rgba(255,236,200,0.85)"); gr.addColorStop(0.55, "rgba(255,226,180,0.45)"); gr.addColorStop(0.8, "rgba(255,210,160,0.12)"); gr.addColorStop(1, "rgba(255,200,150,0)");
  g.fillStyle = gr; g.fillRect(0, 0, 512, 512);
});
export const halo = () => ctex("jp_halo", 256, 256, (g) => {
  const gr = g.createRadialGradient(128, 128, 0, 128, 128, 128);
  gr.addColorStop(0, "rgba(255,255,255,1)"); gr.addColorStop(0.2, "rgba(255,255,255,0.5)"); gr.addColorStop(0.5, "rgba(255,255,255,0.12)"); gr.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = gr; g.fillRect(0, 0, 256, 256);
});
export const blocks = () => ctex("jp_blocks", 1024, 1024, (g, r) => {
  g.fillStyle = "#7f8f88"; g.fillRect(0, 0, 1024, 1024);
  const BW = 256, BH = 128;
  for (let y = 0, row = 0; y < 1024; y += BH, row++) for (let x = -(row % 2) * BW / 2; x < 1024; x += BW) {
    g.fillStyle = jit(r, "#a9bab1", 0.06, 4, 0.15); g.fillRect(x + 5, y + 5, BW - 10, BH - 10);
    g.fillStyle = "rgba(255,255,255,0.12)"; g.fillRect(x + 5, y + 5, BW - 10, 6);
    for (let k = 0; k < 30; k++) { g.fillStyle = "rgba(60,70,65,0.3)"; g.fillRect(x + 8 + r() * (BW - 16), y + 8 + r() * (BH - 16), 3, 3); }
  }
  blotches(g, r, 1024, 1024, 16, "50,60,55", "240,250,245", 0.1);
});
export const lino = () => ctex("jp_lino", 512, 512, (g, r) => {
  g.fillStyle = "#6f7a86"; g.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 4000; i++) { g.fillStyle = r() < 0.5 ? "rgba(40,45,55,0.5)" : "rgba(200,205,215,0.45)"; g.fillRect(r() * 512, r() * 512, 3, 2); }
  for (let x = 0; x < 512; x += 128) { g.fillStyle = "rgba(30,30,40,0.4)"; g.fillRect(x, 0, 2, 512); g.fillRect(0, x, 512, 2); }
});
export const carpet = () => ctex("jp_carpet", 512, 512, (g, r) => {
  g.fillStyle = "#56627c"; g.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 6000; i++) { g.fillStyle = r() < 0.5 ? "rgba(30,35,55,0.35)" : "rgba(160,170,200,0.3)"; g.fillRect(r() * 512, r() * 512, 2, 2); }
  for (let x = 0; x < 512; x += 64) { g.fillStyle = "rgba(255,255,255,0.05)"; g.fillRect(x, 0, 32, 512); }
});
export const panelWood = () => ctex("jp_panelwood", 512, 512, (g, r) => {
  for (let i = 0; i < 4; i++) { g.fillStyle = jit(r, "#9a6a42", 0.08, 4, 0.15); g.fillRect(i * 128, 0, 128, 512); g.fillStyle = "rgba(50,25,10,0.5)"; g.fillRect(i * 128, 0, 4, 512); g.fillStyle = "rgba(255,230,200,0.12)"; g.fillRect(i * 128 + 4, 0, 6, 512); }
  for (let k = 0; k < 40; k++) { g.strokeStyle = "rgba(70,40,20,0.2)"; g.lineWidth = 2; g.beginPath(); const x = r() * 512; g.moveTo(x, 0); g.bezierCurveTo(x + 10, 170, x - 10, 340, x + 4, 512); g.stroke(); }
});
export const binders = () => ctex("jp_binders", 1024, 512, (g, r) => {
  g.fillStyle = "#5b3d27"; g.fillRect(0, 0, 1024, 512);
  for (let shelf = 0; shelf < 2; shelf++) {
    let x = 12;
    const y0 = 14 + shelf * 250;
    while (x < 1010) {
      const w = U(r, 34, 70), h = U(r, 180, 226), col = jit(r, ["#2f5f9a", "#c8473f", "#2f7a4f", "#e8c46a", "#3a3a48", "#f1ece0"][Math.floor(r() * 6)], 0.08, 4, 0.2);
      g.fillStyle = col; g.fillRect(x, y0 + 230 - h, w - 4, h);
      g.fillStyle = "rgba(255,255,255,0.75)"; g.fillRect(x + 8, y0 + 230 - h + 24, w - 20, 34);
      g.fillStyle = "rgba(0,0,0,0.25)"; g.fillRect(x + w - 8, y0 + 230 - h, 4, h);
      x += w;
    }
    g.fillStyle = "#3e2817"; g.fillRect(0, y0 + 230, 1024, 20);
  }
});
/** skyline seen through a window: night (lit windows, violet sky) or day (blue sky, pale towers) */
export const skyline = (night: boolean) => ctex(night ? "jp_sky_n" : "jp_sky_d", 1024, 512, (g, r) => {
  const gr = g.createLinearGradient(0, 0, 0, 512);
  if (night) { gr.addColorStop(0, "#0e1238"); gr.addColorStop(0.7, "#3a3378"); gr.addColorStop(1, "#5a4a8a"); }
  else { gr.addColorStop(0, "#5b95dc"); gr.addColorStop(0.75, "#a9c8ec"); gr.addColorStop(1, "#d9e6f2"); }
  g.fillStyle = gr; g.fillRect(0, 0, 1024, 512);
  for (let layer = 0; layer < 2; layer++) {
    let x = -20;
    while (x < 1040) {
      const w = U(r, 50, 130), h = U(r, 120, 330) * (layer ? 1 : 0.75), y = 512 - h;
      g.fillStyle = night ? (layer ? "#1a1a3c" : "#2a2858") : (layer ? "#8ea6c4" : "#b9c9de");
      g.fillRect(x, y, w, h);
      for (let wy = y + 10; wy < 500; wy += 16) for (let wx = x + 6; wx < x + w - 8; wx += 12) {
        if (night ? r() < 0.4 : r() < 0.6) { g.fillStyle = night ? (r() < 0.8 ? "#ffd27a" : "#bfe0ff") : "rgba(230,240,255,0.8)"; g.fillRect(wx, wy, 6, 8); }
      }
      x += w + U(r, 2, 14);
    }
  }
  if (night) for (let i = 0; i < 60; i++) { g.fillStyle = "rgba(255,255,255,0.7)"; g.fillRect(r() * 1024, r() * 200, 2, 2); }
});
export const himalaya = () => ctex("jp_himalaya", 512, 384, (g) => {
  const gr = g.createLinearGradient(0, 0, 0, 384); gr.addColorStop(0, "#4f8fd8"); gr.addColorStop(1, "#cfe3f6");
  g.fillStyle = gr; g.fillRect(0, 0, 512, 384);
  g.fillStyle = "#6a7fa6"; g.beginPath(); g.moveTo(0, 300); g.lineTo(120, 150); g.lineTo(200, 230); g.lineTo(300, 90); g.lineTo(420, 210); g.lineTo(512, 160); g.lineTo(512, 384); g.lineTo(0, 384); g.fill();
  g.fillStyle = "#f6f8fc"; g.beginPath(); g.moveTo(260, 150); g.lineTo(300, 90); g.lineTo(345, 152); g.lineTo(318, 140); g.lineTo(300, 160); g.lineTo(282, 142); g.fill();
  g.fillStyle = "#3f7a4a"; g.fillRect(0, 330, 512, 54);
  g.lineWidth = 16; g.strokeStyle = "#f1ece0"; g.strokeRect(8, 8, 496, 368);
});
export const blanket = () => ctex("jp_blanket", 512, 512, (g) => {
  g.fillStyle = "#e9a23b"; g.fillRect(0, 0, 512, 512);
  for (let y = 0; y < 512; y += 64) for (let x = 0; x < 512; x += 64) { g.fillStyle = (x + y) % 128 ? "rgba(200,60,50,0.55)" : "rgba(255,240,200,0.4)"; g.fillRect(x + 8, y + 8, 48, 48); }
});
export const cabinet = () => ctex("jp_cabinet", 512, 256, (g, r) => {
  g.fillStyle = "#efe7d8"; g.fillRect(0, 0, 512, 256);
  for (let i = 0; i < 4; i++) { g.strokeStyle = "rgba(90,80,70,0.6)"; g.lineWidth = 4; g.strokeRect(i * 128 + 6, 6, 116, 244); g.fillStyle = "#8d949c"; g.fillRect(i * 128 + 100, 30, 8, 60); }
  blotches(g, r, 512, 256, 6, "90,80,70", "255,255,255", 0.08);
});
export const steelDoor = () => ctex("jp_steeldoor", 256, 512, (g, r) => {
  g.fillStyle = "#5d6f86"; g.fillRect(0, 0, 256, 512);
  g.strokeStyle = "rgba(20,30,45,0.6)"; g.lineWidth = 6; g.strokeRect(20, 20, 216, 472);
  g.fillStyle = "rgba(255,255,255,0.1)"; g.fillRect(24, 24, 208, 10);
  g.fillStyle = "#c9ccd2"; g.fillRect(200, 250, 26, 12);
  blotches(g, r, 256, 512, 6, "20,30,45", "255,255,255", 0.08);
});
export const glassMirror = () => ctex("jp_mirror", 512, 256, (g) => {
  const gr = g.createLinearGradient(0, 0, 512, 256); gr.addColorStop(0, "#1c2430"); gr.addColorStop(0.45, "#2f3d4e"); gr.addColorStop(0.5, "#4a5c70"); gr.addColorStop(0.56, "#2f3d4e"); gr.addColorStop(1, "#18202b");
  g.fillStyle = gr; g.fillRect(0, 0, 512, 256);
});
export const stoneClad = () => ctex("jp_stoneclad", 1024, 1024, (g, r) => {
  g.fillStyle = "#b9ad99"; g.fillRect(0, 0, 1024, 1024);
  for (let y = 0; y < 1024; y += 170) for (let x = 0; x < 1024; x += 340) { g.fillStyle = jit(r, "#d8ccb6", 0.06, 4, 0.15); g.fillRect(x + 4, y + 4, 332, 162); g.fillStyle = "rgba(255,255,255,0.12)"; g.fillRect(x + 4, y + 4, 332, 6); }
  blotches(g, r, 1024, 1024, 14, "90,80,60", "255,250,240", 0.1);
});
// ---------------- continuous-camera upgrade: building exterior, blinds, book spines ----------------
/** beige mansion exterior tiles (small 45 x 95 mm tiles in courses, per-tile jitter) */
export const aptTile = () => ctex("jp_apttile", 1024, 1024, (g, r) => {
  g.fillStyle = "#a99a86"; g.fillRect(0, 0, 1024, 1024);
  for (let y = 0; y < 1024; y += 32) for (let x = (y / 32) % 2 ? -32 : 0; x < 1024; x += 64) { g.fillStyle = jit(r, "#cdbfa8", 0.07, 4, 0.12); g.fillRect(x + 2, y + 2, 60, 28); }
  blotches(g, r, 1024, 1024, 18, "80,70,60", "255,250,240", 0.09);
});
/** horizontal office blinds over a dark night window */
export const blinds = () => ctex("jp_blinds", 512, 512, (g, r) => {
  g.fillStyle = "#1b2238"; g.fillRect(0, 0, 512, 512);
  for (let y = 0; y < 512; y += 22) { g.fillStyle = jit(r, "#d9dde2", 0.05, 2, 0.05); g.fillRect(0, y, 512, 15); g.fillStyle = "rgba(0,0,0,0.25)"; g.fillRect(0, y + 13, 512, 2); }
  g.fillStyle = "#8d949c"; g.fillRect(120, 0, 4, 512); g.fillRect(390, 0, 4, 512);
});
/** a shelf of book spines (varied colours, heights, a few lying flat) */
export const books = () => ctex("jp_books", 1024, 256, (g, r) => {
  g.fillStyle = "#3e2817"; g.fillRect(0, 0, 1024, 256);
  let x = 6;
  const cols = ["#2f5f9a", "#c8473f", "#e8c46a", "#2f7a4f", "#7a2a8c", "#e9e4d8", "#1d1d28", "#d98a3a"];
  while (x < 1010) {
    const w = U(r, 16, 38), h = U(r, 150, 236);
    g.fillStyle = jit(r, cols[Math.floor(r() * cols.length)], 0.1, 6, 0.15); g.fillRect(x, 250 - h, w, h);
    g.fillStyle = "rgba(255,255,255,0.35)"; g.fillRect(x + 3, 250 - h + 18, w - 6, 5); g.fillRect(x + 3, 250 - h + 30, w - 6, 3);
    x += w + U(r, 0, 3);
    if (r() < 0.06) x += U(r, 30, 60);
  }
});
export { rep };
