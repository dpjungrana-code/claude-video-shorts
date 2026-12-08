# cartoon_3d_short — 2.5D cartoon shorts (Remotion + three.js)

**2D illustrated characters in a painted, textured 3D world**: flat ink-outlined character cards lit by the scene,
painted canvas textures on every surface, a world ink-line pass, thin-lens depth of field, bloom on light sources only,
PBR-Neutral tone mapping + a measured colour grade, and gliding push-in cameras. No 3D sphere heads, no 3D bubble hair,
no blank walls, no motion-graphics filler.

Built on the MIT skill **[mromidev/claude-animated-shorts](https://github.com/mromidev/claude-animated-shorts)**
(no-from-scratch rule): its pipeline is reused as is (`ink.ts`, `lensblur.ts`, `shade.ts`, `cardshade.ts`, `paint.ts`
unchanged; `grade.ts`, `lights.ts`, `toon.ts`, `cast.ts`, `build.ts`, `Short.tsx` adapted). The skill's text (SKILL.md,
STYLE_BIBLE.md, the eight measurement reports, the templates) is kept for reference in `upstream/` at commit
`upstream/UPSTREAM_COMMIT`; its reference frames and sheets are private study material and are **not** in this repo.
The full skill is installed for Claude Code at `~/.claude/skills/cartoon-3d-short`.

## What changed for @Dp Jung
* lights / grades for **night street, 1K apartment, office, interrogation room, spotlight stage** (measured night and
  interior targets of the upstream reports), camera-relative key light frozen per shot
* characters: glasses, bindi, tie, zip jacket, police cap + badge, long hair; expressions angry / yell / scared / sad /
  thinking / worried / determined / talk; props knife, cuffs, file, notebook, stamp, bag, reach, point, shrug; jacket slash
* every in-world text is a `signPlane()` (FrontSide, no negative scale): from behind it is invisible, never mirrored;
  `npm run check:signs` proves it for every shot
* the **picture is timed by the voice**: `pipeline.py prepare` aligns `custom_voiceover.*` (faster-whisper + DP,
  `common/voice.py`), cuts land 2 frames before the spoken word, subtitles use the same word timings (zero drift)
* sound reuses the studio mixer (`engines/blender_3d_stickman/audio_sub_composer.mix`, `common/music.py`):
  ducked thriller BGM + pulse, location ambience, SFX, 0.35 s dead silence + sub-bass boom on the twist
* Noto Sans Devanagari Bold outlined subtitles, subtle **@Dp Jung** watermark bottom-right, **@Dp Jung** closing CTA

## Layout
```
src/index.ts, src/Root.tsx   Remotion entry + compositions (default props = projects/*/timeline.default.json)
src/engine/                  the reusable engine (upstream files + the changes above)
  Short.tsx                  film shell: post chain, crossfade layers, flash, overlays
  Overlay.tsx fonts.ts       subtitles / watermark / CTA, bundled Noto fonts
  timeline.ts                the timeline contract written by pipeline.py
scripts/render.mjs           bundle + QA stills (one per shot) / full muted render / GPU check
scripts/check-shots.ts       shot keys + sign orientation check (no browser)
pipeline.py                  prepare (voice, Whisper alignment, shots) · fonts · mix · qa · finish · selftest
upstream/                    the MIT skill's docs and templates (reference only, not compiled)
```
A project (e.g. `projects/dpjung_fukuoka_25d/`) supplies `project.json` (lines, per-line shot keys + the word each
cuts on, SFX) and `src/` (signs, painted textures, sets, shots, world, composition).

## Run
Colab (L4 / T4): `colab/render_cartoon_3d.ipynb` (`MODE = "QA"` → `qa_all_shots.png`, `MODE = "FULL"` → final MP4).
Setup registers the NVIDIA EGL ICD (`/usr/share/glvnd/egl_vendor.d/10_nvidia.json` → `libEGL_nvidia.so.0`), then
`render.mjs gpu` prints the WebGL renderer Chrome really gets (`WEBGL_debug_renderer_info`) and a warm s/frame
benchmark; it stops rather than fall back to SwiftShader unless `ALLOW_CPU_FALLBACK`. `FAST_MODE` renders 24 fps at
720×1280 (`--fps 24 --scale 2/3`) and `pipeline.py finish --upscale 1080x1920` upscales with lanczos.

Speed notes: the project is bundled once (`render.mjs bundle`) and every step reuses it; one browser per run;
QA stills are one "QA sequence" (output frame i = shot i) rendered by `renderFrames`, so each tab builds the world
once instead of once per still; out-of-memory crashes retry with fewer tabs.

Local:
```
npm ci
npm run typecheck && npm run check:signs
python3 engines/cartoon_3d_short/pipeline.py selftest
python3 engines/cartoon_3d_short/pipeline.py prepare --project projects/dpjung_fukuoka_25d/project.json \
        --work <drive>/claude_video_shorts_media/dpjung_fukuoka_case --build build/fk25d
python3 engines/cartoon_3d_short/pipeline.py fonts --public build/public
node engines/cartoon_3d_short/scripts/render.mjs bundle --out build/bundle --public build/public
node engines/cartoon_3d_short/scripts/render.mjs gpu    --bundle build/bundle
node engines/cartoon_3d_short/scripts/render.mjs stills --bundle build/bundle --timeline build/fk25d/timeline.json --out build/fk25d/stills
python3 engines/cartoon_3d_short/pipeline.py qa --build build/fk25d --stills build/fk25d/stills --out build/fk25d/qa_all_shots.png
python3 engines/cartoon_3d_short/pipeline.py mix --project projects/dpjung_fukuoka_25d/project.json --build build/fk25d
node engines/cartoon_3d_short/scripts/render.mjs full --bundle build/bundle --timeline build/fk25d/timeline.json --out build/fk25d/video.mp4 --fps 24 --scale 2/3
python3 engines/cartoon_3d_short/pipeline.py finish --build build/fk25d --video build/fk25d/video.mp4 --out build/fk25d/final.mp4 --upscale 1080x1920
```
`npm run studio` opens Remotion Studio on the estimated default timeline.
