// Every piece of in-world Japanese / English text in the Fukuoka short, painted on canvases (left-to-right only: no
// vertical shop signs, so nothing can read in the wrong direction). They are mounted with engine/build.ts signPlane()
// (FrontSide, no negative scale), so a sign seen from behind is invisible instead of mirrored. SIGNS lists them all for
// the QA "signs sheet" and for scripts/check-shots.ts.
import { ctex, rng } from "../../../engines/cartoon_3d_short/src/engine/paint";
import { CJK_STACK, LATIN_STACK } from "../../../engines/cartoon_3d_short/src/engine/fonts";

type G = CanvasRenderingContext2D;
const rr = (g: G, x: number, y: number, w: number, h: number, r: number) => {
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
};
/** draw one line of text centred at (cx, cy), shrunk to fit maxW; weight 900 for kanji */
const text = (g: G, s: string, cx: number, cy: number, px: number, maxW: number, col: string, stack = CJK_STACK, weight = 900, stroke?: [string, number]) => {
  g.font = `${weight} ${px}px ${stack}`;
  const w = g.measureText(s).width, k = Math.min(1, maxW / Math.max(1, w));
  g.save(); g.translate(cx, cy); g.scale(k, 1);
  g.textAlign = "center"; g.textBaseline = "middle"; g.direction = "ltr";
  if (stroke) { g.lineJoin = "round"; g.lineWidth = stroke[1]; g.strokeStyle = stroke[0]; g.strokeText(s, 0, 0); }
  g.fillStyle = col; g.fillText(s, 0, 0);
  g.restore();
};

export type SignSpec = { key: string; w: number; h: number; label: string; draw: (g: G, r: () => number) => void };
const spec = (key: string, w: number, h: number, label: string, draw: (g: G, r: () => number) => void): SignSpec => ({ key, w, h, label, draw });

/** a glowing shop / street sign: coloured panel, light border, one line of big text, optional small line */
const panel = (key: string, main: string, small: string, bg: string, fg: string, border = "#ffffff") =>
  spec(key, 768, 256, `${main} ${small}`.trim(), (g) => {
    rr(g, 6, 6, 756, 244, 26); g.fillStyle = bg; g.fill();
    g.lineWidth = 10; g.strokeStyle = border; g.stroke();
    rr(g, 22, 22, 724, 212, 18); g.lineWidth = 3; g.strokeStyle = "rgba(255,255,255,0.35)"; g.stroke();
    text(g, main, 384, small ? 112 : 128, 140, 680, fg);
    if (small) text(g, small, 384, 205, 44, 640, fg, LATIN_STACK, 700);
  });

/** a November wall calendar with the given days circled in red (and earlier circled days crossed out) */
const calendar = (key: string, circled: number[]) => spec(key, 512, 640, `11月 calendar (${circled.join(", ")})`, (g) => {
  g.fillStyle = "#fdfaf2"; g.fillRect(0, 0, 512, 640);
  g.fillStyle = "#3a6fb0"; g.fillRect(0, 0, 512, 150);
  text(g, "11月", 256, 80, 110, 420, "#ffffff");
  g.font = `700 30px ${LATIN_STACK}`; g.textAlign = "center"; g.textBaseline = "middle";
  for (let d = 1; d <= 30; d++) {
    const c = (d + 5) % 7, row = Math.floor((d + 5) / 7), x = 44 + c * 70, y = 196 + row * 82;
    g.fillStyle = c === 0 ? "#d4373b" : "#1d1d28"; g.fillText(String(d), x, y);
    if (circled.includes(d)) { g.lineWidth = 6; g.strokeStyle = "#d4373b"; g.beginPath(); g.arc(x, y, 30, 0, Math.PI * 2); g.stroke(); }
  }
});
/** a hanging calligraphy scroll: the characters stacked top to bottom, each one upright (never mirrored or rotated) */
const scroll = (key: string, chars: string, label: string) => spec(key, 256, 768, label, (g, r) => {
  g.fillStyle = "#6b4a2e"; g.fillRect(0, 0, 256, 768);
  g.fillStyle = "#f3ead6"; g.fillRect(22, 40, 212, 688);
  for (let i = 0; i < 300; i++) { g.fillStyle = `rgba(150,120,80,${0.05 * r()})`; g.fillRect(22 + r() * 212, 40 + r() * 688, 3, 3); }
  g.fillStyle = "#3a2a1a"; g.fillRect(0, 0, 256, 26); g.fillRect(0, 742, 256, 26);
  const n = chars.length, step = 560 / n;
  [...chars].forEach((ch, i) => text(g, ch, 128, 120 + step * (i + 0.5), Math.min(190, step * 0.95), 200, "#16110c"));
  g.fillStyle = "#c62f2f"; g.fillRect(160, 660, 36, 36);
});
/** a door plaque: one big line + an optional small English line */
const plaque = (key: string, main: string, small: string, bg = "#f2f2ee", fg = "#16191f") => spec(key, 640, 220, main, (g) => {
  rr(g, 4, 4, 632, 212, 12); g.fillStyle = bg; g.fill(); g.lineWidth = 8; g.strokeStyle = "#2a2f3a"; g.stroke();
  text(g, main, 320, small ? 100 : 112, 120, 580, fg);
  if (small) text(g, small, 320, 184, 34, 460, "#2a2f3a", LATIN_STACK, 800);
});

export const SIGNS = {
  // ---- night street (Fukuoka, Nakasu-style): neon panels on projecting boards
  ramen: panel("s_ramen", "ラーメン", "RAMEN", "#c8282e", "#fff6e0"),
  izakaya: panel("s_izakaya", "居酒屋", "IZAKAYA", "#2a3f8f", "#ffe9a8", "#ffd35a"),
  karaoke: panel("s_karaoke", "カラオケ", "KARAOKE", "#7a2a8c", "#ffffff", "#ff9be8"),
  pharmacy: panel("s_pharmacy", "薬局", "PHARMACY", "#1f7a4f", "#ffffff"),
  nakasu: panel("s_nakasu", "中洲", "NAKASU · FUKUOKA", "#1a1a24", "#ffd35a", "#ffd35a"),
  // ---- patrol car door (both sides): white door, black kanji "Fukuoka Prefectural Police"
  carDoor: spec("s_cardoor", 640, 256, "福岡県警 POLICE", (g) => {
    g.fillStyle = "#f4f4f2"; g.fillRect(0, 0, 640, 256);
    text(g, "福岡県警", 320, 110, 128, 560, "#111318");
    text(g, "POLICE", 320, 208, 50, 300, "#111318", LATIN_STACK, 800);
  }),
  carRear: spec("s_carrear", 512, 128, "POLICE", (g) => {
    g.fillStyle = "#111318"; g.fillRect(0, 0, 512, 128);
    text(g, "POLICE", 256, 66, 92, 440, "#f4f4f2", LATIN_STACK, 900);
  }),
  // ---- day street: the date billboard
  nov1: spec("s_nov1", 768, 512, "11月1日 NOV 1", (g) => {
    rr(g, 8, 8, 752, 496, 30); g.fillStyle = "#fff8ea"; g.fill(); g.lineWidth = 12; g.strokeStyle = "#1d1d28"; g.stroke();
    g.fillStyle = "#d4373b"; rr(g, 8, 8, 752, 128, 30); g.fill(); g.fillRect(8, 100, 752, 36);
    text(g, "FUKUOKA", 384, 72, 70, 600, "#ffffff", LATIN_STACK, 900);
    text(g, "11月1日", 384, 270, 190, 680, "#1d1d28");
    text(g, "NOV 1", 384, 425, 110, 600, "#d4373b", LATIN_STACK, 900);
  }),
  // ---- apartment wall calendar (November, the 1st circled)
  calendar: spec("s_calendar", 512, 640, "11月 calendar", (g) => {
    g.fillStyle = "#fdfaf2"; g.fillRect(0, 0, 512, 640);
    g.fillStyle = "#3a6fb0"; g.fillRect(0, 0, 512, 150);
    text(g, "11月", 256, 80, 110, 420, "#ffffff");
    g.fillStyle = "#1d1d28"; g.font = `700 30px ${LATIN_STACK}`; g.textAlign = "center"; g.textBaseline = "middle";
    for (let d = 1; d <= 30; d++) {
      const c = (d + 5) % 7, row = Math.floor((d + 5) / 7), x = 44 + c * 70, y = 196 + row * 82;
      g.fillStyle = c === 0 ? "#d4373b" : "#1d1d28"; g.fillText(String(d), x, y);
      if (d === 1) { g.lineWidth = 6; g.strokeStyle = "#d4373b"; g.beginPath(); g.arc(x, y, 30, 0, Math.PI * 2); g.stroke(); }
    }
  }),
  // ---- the residence card (front face only)
  zairyu: spec("s_zairyu", 1024, 640, "在留カード RESIDENCE CARD", (g, r) => {
    const gr = g.createLinearGradient(0, 0, 1024, 640); gr.addColorStop(0, "#d9ecf7"); gr.addColorStop(0.5, "#f3f0fa"); gr.addColorStop(1, "#dff3e6");
    rr(g, 4, 4, 1016, 632, 44); g.fillStyle = gr; g.fill(); g.lineWidth = 8; g.strokeStyle = "#5a6b8c"; g.stroke();
    for (let i = 0; i < 40; i++) { g.strokeStyle = `rgba(120,140,200,${0.08 + 0.06 * r()})`; g.lineWidth = 2; g.beginPath(); g.arc(760, 380, 60 + i * 9, 3.6, 5.6); g.stroke(); }
    text(g, "在留カード", 330, 78, 92, 520, "#1d2a52");
    text(g, "RESIDENCE CARD", 800, 80, 40, 360, "#1d2a52", LATIN_STACK, 800);
    g.fillStyle = "#1d2a52"; g.fillRect(40, 132, 944, 6);
    const rows: [string, string][] = [["氏名", "NAME ●●●● ●●●●"], ["国籍・地域", "NEPAL"], ["在留資格", "就労 WORK"], ["在留期間", "●年 ●●●●"]];
    rows.forEach(([a, b], i) => {
      text(g, a, 130, 200 + i * 92, 44, 190, "#1d2a52");
      text(g, b, 460, 200 + i * 92, 44, 420, "#26304a", LATIN_STACK, 700);
      g.fillStyle = "rgba(29,42,82,0.25)"; g.fillRect(40, 236 + i * 92, 640, 3);
    });
    rr(g, 720, 160, 250, 320, 16); g.fillStyle = "#c9d6e8"; g.fill(); g.lineWidth = 5; g.strokeStyle = "#5a6b8c"; g.stroke();
    g.fillStyle = "#7d8aa6"; g.beginPath(); g.arc(845, 280, 62, 0, Math.PI * 2); g.fill();
    g.beginPath(); g.ellipse(845, 470, 105, 110, 0, Math.PI, 0); g.fill();
    text(g, "JAPAN", 845, 560, 44, 220, "#1d2a52", LATIN_STACK, 900);
  }),
  // ---- Fukuoka District Public Prosecutors Office: plaque over the entrance + gate plaque
  kensatsu: spec("s_kensatsu", 1280, 288, "福岡地方検察庁", (g) => {
    rr(g, 6, 6, 1268, 276, 18); g.fillStyle = "#e9e4d8"; g.fill(); g.lineWidth = 10; g.strokeStyle = "#5c5547"; g.stroke();
    text(g, "福岡地方検察庁", 640, 120, 150, 1180, "#1e1b17");
    text(g, "FUKUOKA DISTRICT PUBLIC PROSECUTORS OFFICE", 640, 236, 40, 1150, "#3c372f", LATIN_STACK, 700);
  }),
  nov16: spec("s_nov16", 640, 420, "11月16日 NOV 16", (g) => {
    rr(g, 8, 8, 624, 404, 26); g.fillStyle = "#fff8ea"; g.fill(); g.lineWidth = 12; g.strokeStyle = "#1d1d28"; g.stroke();
    g.fillStyle = "#1d4f8f"; rr(g, 8, 8, 624, 100, 26); g.fill(); g.fillRect(8, 80, 624, 28);
    text(g, "福岡", 320, 60, 64, 400, "#ffffff");
    text(g, "11月16日", 320, 222, 150, 580, "#1d1d28");
    text(g, "NOV 16", 320, 352, 84, 460, "#1d4f8f", LATIN_STACK, 900);
  }),
  // ---- the decision document on the prosecutor's desk, and the red stamp imprint (transparent canvas)
  document: spec("s_document", 768, 1024, "処分通知書", (g) => {
    g.fillStyle = "#fbf8f0"; g.fillRect(0, 0, 768, 1024);
    text(g, "処分通知書", 384, 110, 84, 600, "#1d1b17");
    g.fillStyle = "#1d1b17"; g.fillRect(80, 170, 608, 5);
    const rows: [string, string][] = [["被疑者", "ネパール国籍 32歳 男性"], ["罪名", "脅迫"], ["日付", "11月16日"], ["処分", ""]];
    rows.forEach(([a, b], i) => {
      text(g, a, 170, 250 + i * 90, 46, 180, "#1d1b17");
      if (b) text(g, b, 470, 250 + i * 90, 44, 400, "#2b2823");
      g.fillStyle = "rgba(29,27,23,0.3)"; g.fillRect(80, 288 + i * 90, 608, 3);
    });
    g.fillStyle = "rgba(29,27,23,0.18)";
    for (let i = 0; i < 6; i++) g.fillRect(90, 650 + i * 52, 560 - (i % 3) * 90, 14);
    text(g, "福岡地方検察庁", 520, 960, 40, 300, "#1d1b17");
  }),
  fukisoStamp: spec("s_fukiso", 640, 320, "不起訴 (stamp)", (g, r) => {
    g.clearRect(0, 0, 640, 320);
    rr(g, 18, 18, 604, 284, 26); g.lineWidth = 22; g.strokeStyle = "#d21f26"; g.stroke();
    text(g, "不起訴", 320, 162, 210, 560, "#d21f26");
    // worn ink: knock out small specks so it reads as a rubber stamp
    g.globalCompositeOperation = "destination-out";
    for (let i = 0; i < 420; i++) { g.fillStyle = `rgba(0,0,0,${0.35 + 0.5 * r()})`; g.beginPath(); g.arc(r() * 640, r() * 320, 1 + 3 * r(), 0, Math.PI * 2); g.fill(); }
    g.globalCompositeOperation = "source-over";
  }),
  kenji: spec("s_kenji", 512, 160, "検事 nameplate", (g) => {
    rr(g, 4, 4, 504, 152, 14); g.fillStyle = "#2b2f3a"; g.fill(); g.lineWidth = 6; g.strokeStyle = "#c9a54a"; g.stroke();
    text(g, "検事", 256, 82, 96, 420, "#f1e2b0");
  }),
  // ---- police station
  keisatsusho: spec("s_keisatsusho", 1024, 256, "警察署 POLICE STATION", (g) => {
    rr(g, 6, 6, 1012, 244, 16); g.fillStyle = "#1c2a4a"; g.fill(); g.lineWidth = 10; g.strokeStyle = "#e8c45a"; g.stroke();
    text(g, "警察署", 512, 112, 140, 900, "#ffffff");
    text(g, "POLICE STATION", 512, 208, 42, 600, "#e8c45a", LATIN_STACK, 800);
  }),
  torishirabe: spec("s_torishirabe", 640, 220, "取調室", (g) => {
    rr(g, 4, 4, 632, 212, 12); g.fillStyle = "#f2f2ee"; g.fill(); g.lineWidth = 8; g.strokeStyle = "#2a2f3a"; g.stroke();
    text(g, "取調室", 320, 104, 130, 560, "#16191f");
    text(g, "INTERROGATION", 320, 186, 34, 420, "#2a2f3a", LATIN_STACK, 800);
  }),
  // ---- vending machine front (drinks, no brand names)
  vending: spec("s_vending", 512, 1024, "vending machine", (g, r) => {
    g.fillStyle = "#eef3f8"; g.fillRect(0, 0, 512, 1024);
    g.fillStyle = "#1f6fd0"; g.fillRect(0, 0, 512, 90);
    text(g, "つめた〜い", 256, 48, 52, 440, "#ffffff");
    const cols = ["#d4373b", "#2a8f4f", "#f0a32a", "#3a6fb0", "#7a2a8c", "#e8e2d0"];
    for (let row = 0; row < 4; row++) for (let i = 0; i < 6; i++) {
      const x = 30 + i * 78, y = 120 + row * 150;
      rr(g, x + 10, y, 48, 96, 10); g.fillStyle = cols[Math.floor(r() * cols.length)]; g.fill();
      g.fillStyle = "rgba(255,255,255,0.5)"; g.fillRect(x + 16, y + 10, 8, 70);
      rr(g, x + 6, y + 104, 56, 20, 4); g.fillStyle = "#1d1d28"; g.fill();
      text(g, `${100 + 10 * Math.floor(r() * 8)}`, x + 34, y + 114, 16, 50, "#7cf27c", LATIN_STACK, 700);
    }
    g.fillStyle = "#1d1d28"; g.fillRect(60, 760, 392, 180);
  }),
  // ---- continuous-camera upgrade: clocks, calendars, scrolls, plaques, certificate, convenience store, poster
  clock: spec("s_clock", 512, 512, "wall clock face", (g) => {
    g.clearRect(0, 0, 512, 512);
    g.beginPath(); g.arc(256, 256, 250, 0, Math.PI * 2); g.fillStyle = "#2a2f3a"; g.fill();
    g.beginPath(); g.arc(256, 256, 226, 0, Math.PI * 2); g.fillStyle = "#fbf8f0"; g.fill();
    for (let i = 0; i < 60; i++) {
      const a = (i / 60) * Math.PI * 2, r0 = i % 5 ? 206 : 190;
      g.strokeStyle = "#1d1d28"; g.lineWidth = i % 5 ? 4 : 10;
      g.beginPath(); g.moveTo(256 + Math.sin(a) * r0, 256 - Math.cos(a) * r0); g.lineTo(256 + Math.sin(a) * 218, 256 - Math.cos(a) * 218); g.stroke();
    }
    for (const [n, a] of [["12", 0], ["3", 90], ["6", 180], ["9", 270]] as const) {
      const rad = (a * Math.PI) / 180;
      text(g, n, 256 + Math.sin(rad) * 150, 256 - Math.cos(rad) * 150, 64, 120, "#1d1d28", LATIN_STACK, 900);
    }
  }),
  cal1: calendar("s_cal1", [1]),
  cal16: calendar("s_cal16", [1, 16]),
  seijitsu: scroll("s_seijitsu", "誠実", "誠実 scroll"),
  seigi: scroll("s_seigi", "正義", "正義 scroll"),
  shodo: scroll("s_shodo", "書道", "書道 scroll"),
  room305: plaque("s_room305", "305号室", "", "#e9e4d8"),
  kenjishitsu: plaque("s_kenjishitsu", "検事室", "PROSECUTOR"),
  career: plaque("s_career", "キャリア開発室", "CAREER DEVELOPMENT"),
  kensatsuPlate: plaque("s_kensatsu_plate", "福岡地方検察庁", "FUKUOKA DISTRICT PROSECUTORS", "#e9e4d8"),
  certificate: spec("s_certificate", 512, 384, "表彰状 certificate", (g) => {
    g.fillStyle = "#6e4a30"; g.fillRect(0, 0, 512, 384);
    g.fillStyle = "#fbf6e8"; g.fillRect(24, 24, 464, 336);
    g.strokeStyle = "#c9a54a"; g.lineWidth = 6; g.strokeRect(40, 40, 432, 304);
    text(g, "表彰状", 256, 120, 84, 360, "#1d1b17");
    g.fillStyle = "rgba(29,27,23,0.25)"; for (let i = 0; i < 4; i++) g.fillRect(90, 190 + i * 30, 332 - (i % 2) * 60, 10);
    g.fillStyle = "#c62f2f"; g.beginPath(); g.arc(400, 310, 22, 0, Math.PI * 2); g.fill();
  }),
  conbini: panel("s_conbini", "コンビニ", "24H OPEN", "#1f8a4c", "#ffffff", "#d7f5e2"),
  bouhan: spec("s_bouhan", 384, 512, "防犯 poster", (g) => {
    g.fillStyle = "#f6f1e2"; g.fillRect(0, 0, 384, 512);
    g.fillStyle = "#1c2a4a"; g.fillRect(0, 0, 384, 150);
    text(g, "防犯", 192, 80, 110, 320, "#ffffff");
    g.fillStyle = "#e8c45a"; g.beginPath(); g.arc(192, 300, 90, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#1c2a4a"; g.beginPath(); g.arc(192, 300, 60, 0, Math.PI * 2); g.fill();
    text(g, "STOP CRIME", 192, 450, 46, 330, "#1c2a4a", LATIN_STACK, 900);
  }),
  // ---- effect cards (screen-facing): question mark, "x10", comment bubble
  question: spec("fx_question", 256, 384, "?", (g) => {
    text(g, "?", 128, 196, 340, 240, "#ffd84a", LATIN_STACK, 900, ["#241726", 26]);
  }),
  ten: spec("fx_ten", 512, 320, "x10", (g) => {
    text(g, "×10", 256, 166, 230, 470, "#ffffff", LATIN_STACK, 900, ["#241726", 28]);
  }),
  comment: spec("fx_comment", 512, 420, "comment bubble", (g) => {
    g.beginPath(); g.ellipse(256, 180, 230, 160, 0, 0, Math.PI * 2); g.moveTo(140, 300); g.lineTo(90, 410); g.lineTo(220, 320); g.closePath();
    g.fillStyle = "#ffffff"; g.fill(); g.lineWidth = 16; g.strokeStyle = "#241726"; g.stroke();
    text(g, "?", 256, 186, 230, 200, "#d4373b", LATIN_STACK, 900);
  }),
} satisfies Record<string, SignSpec>;
export type SignName = keyof typeof SIGNS;

/** the (cached) texture of a sign */
export const signTex = (n: SignName) => { const s = SIGNS[n]; return ctex(s.key, s.w, s.h, (g, r) => s.draw(g, r)); };
/** aspect ratio h / w */
export const signAR = (n: SignName) => SIGNS[n].h / SIGNS[n].w;
export { rng };
