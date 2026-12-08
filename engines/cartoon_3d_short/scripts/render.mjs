// Render driver for the cartoon 3D short (Remotion): bundle once, then either
//   stills  one still per shot (the composition's qaFrames) + stills.json, for pipeline.py qa (contact sheet)
//   full    the whole 1080x1920 30 fps video, muted H.264 (the mix is muxed by pipeline.py finish)
//   gpu     print the WebGL renderer Chrome gets with the chosen --gl backend (T4 check)
//
//   node engines/cartoon_3d_short/scripts/render.mjs stills --timeline B/timeline.json --out B/stills --scale 0.5
//   node engines/cartoon_3d_short/scripts/render.mjs full   --timeline B/timeline.json --out B/video_silent.mp4
// Options: --gl angle-egl|egl|angle|swangle|vulkan (default: $REMOTION_GL or angle-egl on Linux, angle on macOS)
//          --chrome chrome-for-testing|headless-shell (default chrome-for-testing: the GPU-capable build)
//          --public DIR (Remotion public dir with fonts/, default build/public)  --frames 10,200 (stills override)
//          --concurrency N  --composition DpjFukuoka25D  --bundle DIR (reuse a bundle)  --post '{"ink":false}'
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { selectComposition, renderStill, renderMedia, openBrowser, RenderInternals } from "@remotion/renderer";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../..");
const argv = process.argv.slice(2);
const mode = argv[0];
const opt = (k, d) => { const i = argv.indexOf("--" + k); return i >= 0 ? argv[i + 1] : d; };
if (!["stills", "full", "gpu"].includes(mode)) {
  console.error("usage: render.mjs stills|full|gpu --timeline timeline.json --out DIR|file.mp4 [options]");
  process.exit(2);
}
const gl = opt("gl", process.env.REMOTION_GL || (process.platform === "linux" ? "angle-egl" : "angle"));
const chromeMode = opt("chrome", process.env.REMOTION_CHROME || "chrome-for-testing");
const chromiumOptions = { gl, enableMultiProcessOnLinux: true, ignoreCertificateErrors: false };
const compId = opt("composition", "DpjFukuoka25D");
const logLevel = opt("log", "info");

const gpuInfo = async () => {
  try {
    const info = await RenderInternals.getChromiumGpuInformation({
      browserExecutable: null, indent: false, logLevel: "error", chromiumOptions, timeoutInMilliseconds: 60000,
      onBrowserDownload: () => ({ version: null, onProgress: () => undefined }), chromeMode,
    });
    const pick = info.filter((x) => /webgl|gpu_compositing|rasterization|video_decode/i.test(x.feature));
    for (const x of pick) console.log(`  ${x.feature.padEnd(28)} ${x.status}`);
    return info;
  } catch (e) {
    console.log("  (gpu info unavailable: " + (e?.message ?? e) + ")");
    return [];
  }
};

if (mode === "gpu") {
  console.log(`GPU check: gl=${gl} chrome=${chromeMode}`);
  const info = await gpuInfo();
  const webgl = info.find((x) => x.feature === "webgl2" || x.feature === "webgl");
  console.log(webgl && /hardware accelerated/i.test(webgl.status) && !/software|unavailable|disabled/i.test(webgl.status) ? "GPU: hardware WebGL OK" : "GPU: WebGL is NOT hardware accelerated with this backend");
  process.exit(0);
}

const tlPath = opt("timeline");
const out = opt("out");
if (!tlPath || !out) { console.error("--timeline and --out are required"); process.exit(2); }
const timeline = JSON.parse(fs.readFileSync(tlPath, "utf8"));
delete timeline.events; // sound only: keep the props small
const post = opt("post");
if (post) timeline.post = { ...(timeline.post ?? {}), ...JSON.parse(post) };
const publicDir = path.resolve(opt("public", path.join(ROOT, "build/public")));
fs.mkdirSync(path.join(publicDir, "fonts"), { recursive: true });

let serveUrl = opt("bundle");
if (!serveUrl) {
  console.log("bundling ...");
  serveUrl = await bundle({
    entryPoint: path.join(ROOT, "engines/cartoon_3d_short/src/index.ts"),
    publicDir, outDir: path.join(os.tmpdir(), "dpj-remotion-bundle"),
    onProgress: (p) => { if (p % 25 === 0) process.stdout.write(`  bundle ${p}%\n`); },
  });
}
const browser = await openBrowser("chrome", { chromiumOptions, chromeMode, logLevel });
const composition = await selectComposition({ serveUrl, id: compId, inputProps: timeline, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel, timeoutInMilliseconds: 120000 });
console.log(`composition ${composition.id}: ${composition.width}x${composition.height} ${composition.fps} fps, ${composition.durationInFrames} frames (gl=${gl}, ${chromeMode})`);
const scale = Number(opt("scale", mode === "stills" ? "0.5" : "1"));

if (mode === "stills") {
  fs.mkdirSync(out, { recursive: true });
  const listed = opt("frames");
  const qa = listed
    ? listed.split(",").map((f, i) => ({ id: i, key: "frame", label: "frame " + f, frame: Number(f) }))
    : composition.props.qaFrames;
  const meta = [];
  for (const [i, q] of qa.entries()) {
    const file = `shot_${String(i).padStart(2, "0")}_${q.key}.png`;
    const t0 = Date.now();
    await renderStill({ serveUrl, composition, inputProps: timeline, frame: q.frame, output: path.join(out, file), scale, chromiumOptions, puppeteerInstance: browser, chromeMode, logLevel: "error", timeoutInMilliseconds: 180000, overwrite: true });
    meta.push({ file, ...q });
    console.log(`  still ${i + 1}/${qa.length} f${q.frame} ${q.key} (${((Date.now() - t0) / 1000).toFixed(1)} s)`);
  }
  fs.writeFileSync(path.join(out, "stills.json"), JSON.stringify(meta, null, 1));
} else {
  const conc = Number(opt("concurrency", String(Math.max(1, Math.min(4, Math.floor(os.cpus().length / 2))))));
  let last = -1;
  await renderMedia({
    serveUrl, composition, inputProps: timeline, codec: "h264", crf: 17, pixelFormat: "yuv420p", muted: true,
    outputLocation: out, scale, chromiumOptions, puppeteerInstance: browser, chromeMode, concurrency: conc,
    imageFormat: "jpeg", jpegQuality: 92, timeoutInMilliseconds: 240000, overwrite: true, logLevel: "error",
    onProgress: ({ progress, renderedFrames }) => { const p = Math.floor(progress * 20); if (p !== last) { last = p; console.log(`  render ${(progress * 100).toFixed(0)}% (${renderedFrames} frames)`); } },
  });
  console.log("silent video ->", out);
}
await browser.close({ silent: true });
