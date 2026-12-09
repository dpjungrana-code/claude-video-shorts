// Fonts for subtitles (Noto Sans Devanagari Bold) and in-world Japanese signs (Noto Sans CJK JP). pipeline.py copies
// the font files it finds on the machine into the bundle's public/fonts/ (Colab: apt fonts-noto-core / fonts-noto-cjk);
// they are loaded as "DPJ Devanagari" / "DPJ CJK" first, and the system families follow as fallbacks. Every canvas
// texture with text is drawn only after this resolves (useFonts holds the render), so no sign is ever cached in a
// fallback font.
import { useLayoutEffect, useState } from "react";
import { continueRender, delayRender, getStaticFiles, staticFile } from "remotion";

export const DEV_STACK = '"DPJ Devanagari", "Noto Sans Devanagari", "Noto Sans Devanagari UI", "Kohinoor Devanagari", "Devanagari Sangam MN", sans-serif';
export const CJK_STACK = '"DPJ CJK", "Noto Sans CJK JP", "Noto Sans JP", "Hiragino Sans", "Hiragino Kaku Gothic ProN", "Yu Gothic", sans-serif';
export const LATIN_STACK = '"DPJ Latin", "Noto Sans", "Helvetica Neue", Arial, sans-serif';

/** [family, file, weight range]: captions ask for 900 -> the Black / ExtraBold file when pipeline.py found one,
 *  else the browser falls back to the Bold face (the thick caption outline carries the weight either way) */
const FILES: [string, string, string][] = [
  ["DPJ Devanagari", "fonts/devanagari-bold.ttf", "100 799"],
  ["DPJ Devanagari", "fonts/devanagari-black.ttf", "800 900"],
  ["DPJ CJK", "fonts/cjk-bold.otf", "100 900"],
  ["DPJ Latin", "fonts/latin-bold.ttf", "100 799"],
  ["DPJ Latin", "fonts/latin-black.ttf", "800 900"],
];
/** sample text per stack: forces the browser to resolve (and load) the glyphs we draw */
export const CJK_SAMPLE = "福岡地方検察庁不起訴在留カード警察署取調室県警月日中洲居酒屋ラーメン薬局誠実正義書道号室検事キャリア開発表彰状防犯コンビニ処分通知書";
export const DEV_SAMPLE = "प्रेमिकालाई छुरी देखाएर धम्की नेपाली पुरुष फुकुओका";

let fontsP: Promise<void> | null = null;
let fontsDone = false;
/** never wait forever on one font: a slow / missing file falls back to the system Noto after `ms` */
const within = (p: Promise<unknown>, ms: number) => Promise.race([p, new Promise((r) => setTimeout(r, ms))]);
export const loadFonts = () => {
  if (!fontsP) {
    fontsP = (async () => {
      // only the files pipeline.py `fonts` copied (a missing one falls back to the system Noto via fontconfig)
      const have = new Set(getStaticFiles().map((f) => f.name));
      await within(Promise.allSettled(FILES.filter(([, file]) => have.has(file)).map(async ([family, file, weight]) => {
        const ff = new FontFace(family, `url(${staticFile(file)})`, { weight });
        await ff.load();
        document.fonts.add(ff);
      })), 20000);
      await within(Promise.allSettled([
        document.fonts.load(`700 64px ${DEV_STACK}`, DEV_SAMPLE),
        document.fonts.load(`900 64px ${DEV_STACK}`, DEV_SAMPLE),
        document.fonts.load(`900 64px ${LATIN_STACK}`, "FOLLOW NOV 16 @Dp Jung"),
        document.fonts.load(`900 64px ${CJK_STACK}`, CJK_SAMPLE),
        document.fonts.load(`700 64px ${LATIN_STACK}`, "NOV 16 @Dp Jung"),
      ]), 15000);
      await within(document.fonts.ready, 5000);
      fontsDone = true;
    })();
  }
  return fontsP;
};

/** true once the fonts are in; holds the frame (delayRender) until then. The handle is created in a layout effect,
 *  so a render React throws away can never leak an uncleared handle. */
export const useFonts = () => {
  const [ok, setOk] = useState(fontsDone);
  useLayoutEffect(() => {
    if (fontsDone) { setOk(true); return; }
    const h = delayRender("fonts", { timeoutInMilliseconds: 60000 });
    let open = true, live = true;
    const release = () => { if (open) { open = false; continueRender(h); } };
    loadFonts().finally(() => { if (live) setOk(true); release(); });
    return () => { live = false; release(); };
  }, []);
  return ok;
};
