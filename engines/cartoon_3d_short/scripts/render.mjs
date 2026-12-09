// Render driver for the cartoon 3D short (Remotion). One bundle, ONE browser per run, parallel tabs:
//   bundle  bundle the project once (with the fonts in --public) -> --out DIR; pass it to the other modes as --bundle
//   gpu     for each --gl backend: the real WebGL renderer (WEBGL_debug_renderer_info, GpuProbe composition) and a
//           1-frame benchmark of the real film; prints one "GPU_RESULT {json}" line per backend
//   stills  one still per shot (the composition's qaFrames) rendered --concurrency at a time + stills.json (QA sheet)
//   full    the whole video, muted H.264 (pipeline.py finish muxes the mix and, in FAST_MODE, upscales with lanczos)
//
//   node engines/cartoon_3d_short/scripts/render.mjs bundle --out build/bundle --public build/public
//   node engines/cartoon_3d_short/scripts/render.mjs gpu    --bundle build/bundle --gl angle-egl,egl
//   node engines/cartoon_3d_short/scripts/render.mjs stills --bundle build/bundle --timeline B/timeline.json --out B/stills --scale 0.5 --concurrency 6
//   node engines/cartoon_3d_short/scripts/render.mjs full   --bundle build/bundle --timeline B/timeline.json --out B/video.mp4 --fps 24 --scale 0.6667 --concurrency 4
// Options: --gl angle-egl|egl|angle|vulkan|swangle (default $REMOTION_GL, else angle-egl on Linux, angle on macOS)
//          --chrome chrome-for-testing|headless-shell  --composition DpjFukuoka25D  --post '{"ink":false}'
//          --frames 10,200 (stills override)  --range 0-47 (full: a test clip of output frames)  --fps 24 (output frame rate; the story keeps the timeline's frames)
// The swiftshader software path is never chosen implicitly: pass --gl swangle explicitly if you really want it.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { selectComposition, renderStill, renderMedia, renderFrames, openBrowser } from "@remotion/renderer";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../..");
const argv = process.argv.slice(2);
const mode = argv[0];
const opt = (k, d) => { const i = argv.indexOf("--" + k); return i >= 0 ? argv[i + 1] : d; };
if (!["bundle", "gpu", "stills", "full"].includes(mode)) {
  console.error("usage: render.mjs bundle|gpu|stills|full [options]  (see the header of this file)");
  process.exit(2);
}
const defaultGl = process.env.REMOTION_GL || (process.platform === "linux" ? "angle-egl" : "angle");
const chromeMode = opt("chrome", process.env.REMOTION_CHROME || "chrome-for-testing");
const compId = opt("composition", "DpjFukuoka25D");
const logLevel = opt("log", "error");
const publicDir = path.resolve(opt("public", path.join(ROOT, "build/public")));
const chromium = (gl) => ({ gl, enableMultiProcessOnLinux: true, ignoreCertificateErrors: false });
const secs = (t0) => (Date.now() - t0) / 1000;
/** "0.5", "2/3" or "0.6667" (snapped to exactly 2/3: 1080x1920 -> 720x1280) */
const parseScale = (v) => { const x = String(v).includes("/") ? Number(v.split("/")[0]) / Number(v.split("/")[1]) : Number(v); return Math.abs(x - 2 / 3) < 0.002 ? 2 / 3 : x; };
const SOFTWARE = /swiftshader|swangle|llvmpipe|softpipe|software|microsoft basic|no webgl|error/i;

const getBundle = async () => {
  const given = opt("bundle");
  if (given && fs.existsSync(path.join(given, "index.html"))) return path.resolve(given);
  fs.mkdirSync(path.join(publicDir, "fonts"), { recursive: true });
  const t0 = Date.now();
  const outDir = mode === "bundle" ? path.resolve(opt("out")) : path.join(os.tmpdir(), "dpj-remotion-bundle");
  const url = await bundle({ entryPoint: path.join(ROOT, "engines/cartoon_3d_short/src/index.ts"), publicDir, outDir });
  console.log(`bundle: ${url} (${secs(t0).toFixed(0)} s, public ${publicDir})`);
  return url;
};
const loadTimeline = (p) => {
  const tl = JSON.parse(fs.readFileSync(p ?? path.join(ROOT, "projects/dpjung_fukuoka_25d/timeline.default.json"), "utf8"));
  delete tl.events; // sound only: keep the props small
  const post = opt("post");
  if (post) tl.post = { ...(tl.post ?? {}), ...JSON.parse(post) };
  const fps = opt("fps");
  if (fps && Number(fps) !== tl.fps) tl.renderFps = Number(fps);
  return tl;
};
/** run jobs with at most n in flight */
const pool = async (items, n, fn) => {
  let next = 0;
  const worker = async () => { while (next < items.length) { const i = next++; await fn(items[i], i); } };
  await Promise.all(Array.from({ length: Math.max(1, Math.min(n, items.length)) }, worker));
};

if (mode === "bundle") {
  if (!opt("out")) { console.error("--out DIR required"); process.exit(2); }
  await getBundle();
  process.exit(0);
}

const serveUrl = await getBundle();

if (mode === "gpu") {
  // probe each backend in its own browser: renderer string from inside Chrome + one real frame, timed
  const gls = opt("gl", defaultGl).split(",").map((s) => s.trim()).filter(Boolean);
  const tl = loadTimeline(opt("timeline"));
  const bench = Number(opt("frame", String(Math.min(tl.frames - 7, tl.shots[0].a + 30))));
  const scale = parseScale(opt("scale", "2/3"));
  for (const gl of gls) {
    const res = { gl, renderer: "", vendor: "", hardware: false, secPerFrame: null, error: null };
    let browser;
    try {
      const chromiumOptions = chromium(gl);
      browser = await openBrowser("chrome", { chromiumOptions, chromeMode, logLevel: "error" });
      const probe = await selectComposition({ serveUrl, id: "GpuProbe", inputProps: {}, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel: "error" });
      const tmp = path.join(os.tmpdir(), `gpu-probe-${gl}.png`);
      await renderStill({ serveUrl, composition: probe, inputProps: {}, frame: 0, output: tmp, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel: "error", overwrite: true,
        onBrowserLog: (l) => { const m = /GPU_RENDERER=(.*)$/.exec(l.text); if (m) Object.assign(res, JSON.parse(m[1])); } });
      res.hardware = !!res.renderer && !SOFTWARE.test(res.renderer);
      if (res.hardware || opt("bench-software")) {
        const comp = await selectComposition({ serveUrl, id: compId, inputProps: tl, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel: "error", timeoutInMilliseconds: 180000 });
        // 6 consecutive frames on one tab, exactly like the full render: frame 1 = page load + world build + shader
        // compile (cold), frames 2-6 = the steady per-frame cost (warm)
        const dir = fs.mkdtempSync(path.join(os.tmpdir(), `gpu-bench-${gl}-`)), ms = [];
        await renderFrames({ serveUrl, composition: comp, inputProps: tl, outputDir: dir, imageFormat: "jpeg", scale, concurrency: 1,
          frameRange: [bench, bench + 5], chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel: "error", timeoutInMilliseconds: 300000,
          onStart: () => undefined, onFrameUpdate: (_n, _i, t) => ms.push(t / 1000) });
        fs.rmSync(dir, { recursive: true, force: true });
        res.coldSec = +ms[0].toFixed(1);
        res.secPerFrame = +(ms.slice(1).reduce((a, b) => a + b, 0) / Math.max(1, ms.length - 1)).toFixed(2);
      }
    } catch (e) {
      res.error = String(e?.message ?? e).split("\n")[0];
    } finally {
      await browser?.close({ silent: true }).catch(() => undefined);
    }
    console.log(`gl=${gl.padEnd(9)} renderer: ${res.renderer || "-"}  ${res.hardware ? "HARDWARE" : "SOFTWARE/none"}` +
      (res.secPerFrame != null ? `  ${res.secPerFrame} s/frame warm (first frame ${res.coldSec} s) at scale ${scale}` : "") + (res.error ? `  error: ${res.error}` : ""));
    console.log("GPU_RESULT " + JSON.stringify(res));
  }
  process.exit(0);
}

const tlPath = opt("timeline"), out = opt("out");
if (!tlPath || !out) { console.error("--timeline and --out are required"); process.exit(2); }
const timeline = loadTimeline(tlPath);
const gl = opt("gl", defaultGl);
if (gl === "swangle") console.warn("WARNING: --gl swangle is CPU software WebGL (minutes per frame).");
const chromiumOptions = chromium(gl);
// close, but never wait more than 15 s on a browser whose tabs crashed
const closeBrowser = (b) => Promise.race([b.close({ silent: true }).catch(() => undefined), new Promise((r) => setTimeout(r, 15000))]);
let browser = await openBrowser("chrome", { chromiumOptions, chromeMode, logLevel });
const composition = await selectComposition({ serveUrl, id: compId, inputProps: timeline, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel, timeoutInMilliseconds: 180000 });
console.log(`composition ${composition.id}: ${composition.width}x${composition.height} @ ${composition.fps} fps, ${composition.durationInFrames} frames (gl=${gl}, ${chromeMode})`);
const scale = parseScale(opt("scale", mode === "stills" ? "0.5" : "1"));
const conc = Number(opt("concurrency", String(mode === "stills" ? 4 : 4)));

if (mode === "stills") {
  fs.mkdirSync(out, { recursive: true });
  const t0 = Date.now();
  const listed = opt("frames");
  if (listed) {
    // explicit story frames: parallel renderStill tabs on the one browser
    const qa = listed.split(",").map((f, i) => ({ id: i, key: "frame", label: "frame " + f, frame: Number(f) }));
    const toOut = (f) => (composition.fps === timeline.fps ? f : Math.min(composition.durationInFrames - 1, Math.round((f * composition.fps) / timeline.fps)));
    const meta = new Array(qa.length);
    let done = 0;
    await pool(qa, conc, async (q, i) => {
      const file = `shot_${String(i).padStart(2, "0")}_${q.key}.png`, t1 = Date.now();
      await renderStill({ serveUrl, composition, inputProps: timeline, frame: toOut(q.frame), output: path.join(out, file), scale, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel: "error", timeoutInMilliseconds: 240000, overwrite: true });
      meta[i] = { file, ...q };
      console.log(`  still ${++done}/${qa.length} f${q.frame} (${secs(t1).toFixed(1)} s)`);
    });
    fs.writeFileSync(path.join(out, "stills.json"), JSON.stringify(meta, null, 1));
    console.log(`stills: ${qa.length} in ${secs(t0).toFixed(1)} s (${conc} tabs in parallel, one browser)`);
  } else {
    // one still per shot: the QA sequence composition (frame i = shot i), rendered by renderFrames with `conc` tabs
    // that each stay loaded (world built once per tab, not once per still)
    const qaTl = { ...timeline, qaSequence: true };
    delete qaTl.renderFps;
    const qaComp = await selectComposition({ serveUrl, id: compId, inputProps: qaTl, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel, timeoutInMilliseconds: 180000 });
    const qa = qaComp.props.qaFrames;
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "dpj-qa-"));
    // each tab holds the whole painted world on the GPU: on an out-of-memory crash, halve the tabs and go again
    for (let c = conc; ; c = Math.max(1, Math.floor(c / 2))) {
      let done = 0;
      try {
        await renderFrames({
          serveUrl, composition: qaComp, inputProps: qaTl, outputDir: tmp, imageFormat: "png", scale, concurrency: c,
          chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel: "error", timeoutInMilliseconds: 240000,
          onStart: () => undefined,
          onFrameUpdate: (_n, idx, ms) => console.log(`  still ${++done}/${qa.length} ${qa[idx]?.key ?? idx} (${(ms / 1000).toFixed(1)} s)`),
        });
        if (c !== conc) console.log(`  (finished with ${c} tab(s) after an out-of-memory retry)`);
        break;
      } catch (e) {
        if (c === 1 || !/memory|crash/i.test(String(e?.message ?? e))) throw e;
        console.log(`  out of memory with ${c} tabs -> retrying with ${Math.max(1, Math.floor(c / 2))} in a fresh browser`);
        // the crash takes the browser down with it: reusing it fails at once with "Target closed"
        await closeBrowser(browser);
        browser = await openBrowser("chrome", { chromiumOptions, chromeMode, logLevel });
      }
    }
    const files = fs.readdirSync(tmp).filter((f) => f.endsWith(".png")).sort((a, b) => Number(a.match(/(\d+)\.png$/)[1]) - Number(b.match(/(\d+)\.png$/)[1]));
    if (files.length !== qa.length) throw new Error(`QA: expected ${qa.length} stills, got ${files.length}`);
    const meta = qa.map((q, i) => {
      const file = `shot_${String(i).padStart(2, "0")}_${q.key}.png`;
      fs.copyFileSync(path.join(tmp, files[i]), path.join(out, file));
      return { file, ...q };
    });
    fs.rmSync(tmp, { recursive: true, force: true });
    fs.writeFileSync(path.join(out, "stills.json"), JSON.stringify(meta, null, 1));
    console.log(`stills: ${qa.length} in ${secs(t0).toFixed(1)} s (${conc} tabs in parallel, one browser)`);
  }
} else {
  const t0 = Date.now();
  let last = -1;
  await renderMedia({
    serveUrl, composition, inputProps: timeline, codec: "h264", crf: 16, x264Preset: "veryfast", pixelFormat: "yuv420p", muted: true,
    outputLocation: out, scale, chromiumOptions, puppeteerInstance: browser, chromeMode, concurrency: conc,
    ...(opt("range") ? { frameRange: opt("range").split("-").map(Number) } : {}),
    imageFormat: "jpeg", jpegQuality: 92, timeoutInMilliseconds: 300000, overwrite: true, logLevel: "error",
    onProgress: ({ progress, renderedFrames }) => {
      const p = Math.floor(progress * 20);
      if (p !== last) { last = p; const el = secs(t0); console.log(`  render ${(progress * 100).toFixed(0)}%  ${renderedFrames} frames  ${el.toFixed(0)} s  (${renderedFrames ? (el / renderedFrames).toFixed(2) : "-"} s/frame)`); }
    },
  });
  console.log(`silent video -> ${out}  (${Math.round(composition.width * scale)}x${Math.round(composition.height * scale)} @ ${composition.fps} fps, ${(secs(t0) / 60).toFixed(1)} min)`);
}
await closeBrowser(browser);
// a browser that lost a tab to an out-of-memory crash can leave handles open: the work is written, so leave
process.exit(0);
