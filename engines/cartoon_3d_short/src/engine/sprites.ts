// Optional AI emotion sheets for the cast: `cast/<name>.(png|jpg|jpeg|webp)` in the Remotion public dir, a 3 x 2 grid
//   top row    [laugh,   cry,      angry]
//   bottom row [shocked, thinking, talk ]
// pipeline.py `cast` copies them from Drive (<MEDIA_DIR>/cast/) and removes the background ahead of time; this loader
// repeats the same removal in the browser when a sheet still has an opaque border (a file dropped in by hand), slices
// the six cells and trims each to its figure (feet on the card's sole line). A character without a sheet falls back
// to the drawn bean-head (toon.ts) automatically: nothing in a scene changes.
//
// Background removal = OUTER-BORDER FLOOD FILL, never a global colour key: only background-coloured pixels connected
// to the image border become transparent (white: min(R,G,B) > 235, which absorbs JPEG noise; a solid colour: within
// 28 of the border median), so white eyes, white shirts and white gloves inside the outline stay 100 % opaque. The
// figure's 1 px rim is feathered (partial alpha + colour decontamination) for an anti-aliased edge.
import { useLayoutEffect, useState } from "react";
import { continueRender, delayRender, getStaticFiles, staticFile } from "remotion";
import { drawHeld } from "./toon";
import type { Pen, Prop } from "./toon";
import { Emo, SHEET_CELL } from "./emote";

export const SHEET_EXT = /\.(png|jpe?g|webp)$/i;
type Cell = { cv: HTMLCanvasElement; w: number; h: number };
const sheets = new Map<string, Cell[]>();
let loadP: Promise<void> | null = null, done = false;

/** true where a pixel looks like background (white with JPEG tolerance, or close to the border's solid colour) */
const bgTest = (bg: [number, number, number]) => {
  const white = bg[0] > 225 && bg[1] > 225 && bg[2] > 225;
  return (r: number, g: number, b: number) =>
    white ? Math.min(r, g, b) > 235 : Math.hypot(r - bg[0], g - bg[1], b - bg[2]) < 28;
};
const median = (a: number[]) => { const s = a.slice().sort((x, y) => x - y); return s[s.length >> 1] ?? 255; };

/** in-place outer-border flood fill on RGBA pixels; returns false if the border is already transparent (prepared) */
export const keyBorder = (px: Uint8ClampedArray, W: number, H: number) => {
  const border: number[] = [];
  for (let x = 0; x < W; x++) border.push(x, (H - 1) * W + x);
  for (let y = 0; y < H; y++) border.push(y * W, y * W + W - 1);
  const opaque = border.filter((i) => px[4 * i + 3] > 250).length;
  if (opaque < 0.5 * border.length) return false;
  const bg: [number, number, number] = [0, 1, 2].map((c) => median(border.map((i) => px[4 * i + c]))) as [number, number, number];
  const isBg = bgTest(bg);
  const seen = new Uint8Array(W * H), q = new Int32Array(W * H);
  let qh = 0, qt = 0;
  for (const i of border) if (!seen[i] && isBg(px[4 * i], px[4 * i + 1], px[4 * i + 2])) { seen[i] = 1; q[qt++] = i; }
  while (qh < qt) {
    const i = q[qh++], x = i % W, y = (i / W) | 0;
    const nb = [x > 0 ? i - 1 : -1, x < W - 1 ? i + 1 : -1, y > 0 ? i - W : -1, y < H - 1 ? i + W : -1];
    for (const j of nb) if (j >= 0 && !seen[j] && isBg(px[4 * j], px[4 * j + 1], px[4 * j + 2])) { seen[j] = 1; q[qt++] = j; }
  }
  for (let i = 0; i < W * H; i++) if (seen[i]) px[4 * i + 3] = 0;
  // 1 px feather: figure pixels touching the background get partial alpha by how far they are from the background
  // colour, and that colour is removed from them (no white halo)
  for (let i = 0; i < W * H; i++) {
    if (seen[i]) continue;
    const x = i % W, y = (i / W) | 0;
    const edge = (x > 0 && seen[i - 1]) || (x < W - 1 && seen[i + 1]) || (y > 0 && seen[i - W]) || (y < H - 1 && seen[i + W]);
    if (!edge) continue;
    const d = Math.hypot(px[4 * i] - bg[0], px[4 * i + 1] - bg[1], px[4 * i + 2] - bg[2]);
    const a = Math.max(0.35, Math.min(1, d / 120));
    for (let c = 0; c < 3; c++) px[4 * i + c] = Math.max(0, Math.min(255, (px[4 * i + c] - (1 - a) * bg[c]) / a));
    px[4 * i + 3] = Math.round(255 * a);
  }
  return true;
};

/** slice a keyed sheet into 6 cells, each trimmed to its figure's alpha bounding box */
const slice = (img: HTMLImageElement): Cell[] => {
  const W = img.naturalWidth, H = img.naturalHeight, cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const g = cv.getContext("2d", { willReadFrequently: true })!;
  g.drawImage(img, 0, 0);
  const data = g.getImageData(0, 0, W, H);
  keyBorder(data.data, W, H);
  g.putImageData(data, 0, 0);
  const cells: Cell[] = [];
  for (let r = 0; r < 2; r++) for (let c = 0; c < 3; c++) {
    const x0 = Math.round((c * W) / 3), x1 = Math.round(((c + 1) * W) / 3), y0 = Math.round((r * H) / 2), y1 = Math.round(((r + 1) * H) / 2);
    let bx0 = x1, bx1 = x0, by0 = y1, by1 = y0;
    for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) if (data.data[4 * (y * W + x) + 3] > 24) {
      if (x < bx0) bx0 = x; if (x > bx1) bx1 = x; if (y < by0) by0 = y; if (y > by1) by1 = y;
    }
    if (bx1 <= bx0 || by1 <= by0) { bx0 = x0; bx1 = x1 - 1; by0 = y0; by1 = y1 - 1; }
    const w = bx1 - bx0 + 1, h = by1 - by0 + 1, out = document.createElement("canvas");
    out.width = w; out.height = h;
    out.getContext("2d")!.drawImage(cv, bx0, by0, w, h, 0, 0, w, h);
    cells.push({ cv: out, w, h });
  }
  return cells;
};

const loadImg = (src: string) => new Promise<HTMLImageElement>((ok, bad) => {
  const im = new Image(); im.onload = () => ok(im); im.onerror = () => bad(new Error("cannot load " + src)); im.src = src;
});
/** load every sheet in public/cast (a .png wins over a .jpg of the same name: it is the prepared one) */
export const loadSheets = () => {
  if (!loadP) loadP = (async () => {
    const files = getStaticFiles().map((f) => f.name).filter((n) => /^cast\//i.test(n) && SHEET_EXT.test(n))
      .sort((a, b) => Number(/\.png$/i.test(b)) - Number(/\.png$/i.test(a)));
    for (const f of files) {
      const name = f.replace(/^cast\//i, "").replace(SHEET_EXT, "").toLowerCase();
      if (sheets.has(name)) continue;
      try { sheets.set(name, slice(await loadImg(staticFile(f)))); console.log(`cast sheet: ${name} <- ${f}`); }
      catch (e) { console.warn(`cast sheet ${f} skipped: ${(e as Error).message}`); }
    }
    done = true;
  })();
  return loadP;
};
/** holds the frame until the sheets are sliced (instant when public/cast is empty) */
/** enabled = timeline.staticCast (opt-in): when off, nothing is fetched and the articulated rig draws everyone */
export const useSheets = (enabled = true) => {
  const [ok, setOk] = useState(done || !enabled);
  useLayoutEffect(() => {
    if (done || !enabled) { setOk(true); return; }
    const h = delayRender("cast sheets", { timeoutInMilliseconds: 60000 });
    let open = true, live = true;
    const release = () => { if (open) { open = false; continueRender(h); } };
    loadSheets().finally(() => { if (live) setOk(true); release(); });
    return () => { live = false; release(); };
  }, [enabled]);
  return ok;
};

/** the first of `names` that has a sheet, or null (-> drawn bean-head) */
export const sheetFor = (names: string[] | undefined) => {
  for (const n of names ?? []) if (sheets.has(n.toLowerCase())) return n.toLowerCase();
  return null;
};
export const sheetNames = () => [...sheets.keys()];

/** draw one emotion cell into the 600 x 1000 card design space: feet on the sole line (975), ~800 units tall,
 *  centred; `mirror` flips it to face the other way; `sit` keeps the upper ~60 % with the hips on the sole line (the
 *  card is placed at seat height); `prop` = the beat's hand-held prop, drawn at the figure's right hand (toon.ts
 *  drawHeld: knife, phone, notebook, handcuffs, card, stamp, box, hammer) or cuffs at the wrists */
export const drawSheet = (p: Pen, name: string, emo: Emo, o: { mirror?: boolean; height?: number; sit?: boolean; prop?: Prop } = {}) => {
  const cells = sheets.get(name);
  if (!cells) return;
  const c = cells[SHEET_CELL[emo]], H0 = o.height ?? 800, k = Math.min(H0 / c.h, 580 / c.w), w = c.w * k, h = c.h * k, g = p.g;
  const keep = o.sit ? 0.6 : 1;
  g.save();
  if (o.mirror) { g.translate(600, 0); g.scale(-1, 1); }
  g.imageSmoothingQuality = "high";
  g.drawImage(c.cv, 0, 0, c.w, c.h * keep, 300 - w / 2, 975 - h * keep, w, h * keep);
  g.restore();
  const pr = o.prop;
  if (!pr || pr === "chest" || pr === "shrug") return;
  const u = 2.4 * (h / 800), top = 975 - h * keep;
  // hands of a typical full-figure sheet: ~58 % down the figure, at the sides of the torso
  const hx = 300 + (o.mirror ? -1 : 1) * Math.min(w * 0.42, 150), hy = top + h * 0.58;
  if (pr === "cuffs") {
    for (const dx of [-14, 14]) { p.ell(300 + dx * u, hy + 4 * u, 9 * u, 7 * u, null, 3.6 * u); p.arc(300 + dx * u, hy + 4 * u, 9 * u, 7 * u, 0, 360, 2.2 * u, "#c9ccd2"); }
    p.stroke([[300 - 5 * u, hy + 4 * u], [300 + 5 * u, hy + 4 * u]], 2.2 * u, "#8d949c");
  } else if (pr === "file" || pr === "notebook") {
    drawHeld(p, ["notebook", 0], 300 - (o.mirror ? -1 : 1) * Math.min(w * 0.3, 110), hy, u * 1.3);
  } else if (pr === "bag") {
    p.poly([[hx - 22 * u, hy + 8 * u], [hx + 22 * u, hy + 8 * u], [hx + 22 * u, hy + 38 * u], [hx - 22 * u, hy + 38 * u]], "#4a3426", 2.2 * u);
  } else if (Array.isArray(pr)) drawHeld(p, pr, hx, hy - (pr[0] === "knife" || pr[0] === "phone" ? 40 * u * pr[1] : 0), u * 1.25);
};
