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

## Continuous-Camera Japan Storyteller (v2)
A short is **5–7 continuous scenes**, not 30 cuts: inside a scene the camera never stops and the characters act per
beat. Everything is still a pure function of the frame (renders in any order, in parallel tabs).
* **camera rig** (`camera.ts`): keys through a centripetal Catmull-Rom spline, time mapped by a monotone cubic (C1,
  no holds), plus deterministic handheld / drone micro-drift. Reusable moves: `windowDronePullout`,
  `doorwayFlythrough`, `smoothOrbit`, `topDownCrane`, `ecuSwoop`, `glideHold`; `chain()` joins them into one path.
  Keys are anchored on spoken words, so a scene fits any voice timing.
* **acting** (`emote.ts` + `perform.ts`): a beat list per character switches emotion (`neutral talk laugh cry angry
  shocked thinking pleading smug`), pose and hand-held prop (`knife phone notebook handcuffs card stamp box hammer`)
  every ~1.5–3 s; blink on each switch, squash-and-stretch beat pop, breathing, mouths flap on spoken words. Drawn
  faces gained brows, tears, sweat drops, the anger vein, wailing / pleading mouths (`toon.ts`).
* **living character rig** (`rig.ts`, the default for every cast member AND the crowd): one Canvas2D `drawRig()`
  redrawn per frame from a `Look` (hair style, glasses, bindi, zip jacket / suit / police uniform with badge, tie,
  pin, duty belt, gloves, peaked cap) and a `RigPose`. Two-segment legs walk by distance travelled (feet stay
  planted), settle when stopped and bend when seated; six facings from yaw (front, 3/4, profile, back), turned toward
  the `faceTo` partner; shoulder→elbow→wrist IK puts props in a gripping hand (cuffs on both wrists, the stamp in the
  prosecutor's hand, `arm3d.ts` for a real 3D arm reaching onto the desk); five lip shapes from
  `build/lipsync.json` (30 fps RMS envelope of the voice) shaded by emotion; blinks every 2.5–4.5 s, pupil gaze,
  wedge brows, tears / sweat / anger vein; sun-following crescent face shading and thick-thin ink lines.
  Looks for this story live in `projects/dpjung_fukuoka_25d/src/castlooks.ts`.
* **AI emotion sheets** (`sprites.ts`, **opt-in**: `"static_cast_sheets": true` in project.json, default false):
  `public/cast/<name>.(png|jpg|jpeg|webp)`, a 3×2 grid (top *laugh cry
  angry*, bottom *shocked thinking talk*), background removed by an **outer-border flood fill** (white with JPEG
  tolerance min(RGB) > 235, 1 px feathered rim) so white eyes / shirts / gloves stay opaque; sliced, trimmed, and
  given the beat's hand-held prop and a seated crop. Off by default, a character without a sheet, or one with a `look`, uses the rig.
  `pipeline.py cast` does the same keying ahead of time (Colab Setup runs it on `<MEDIA_DIR>/cast/`).
* **world kit**: `windows.ts` (instanced lit / unlit window grids with HDR glow, an instanced skyline `City` with roof
  beacons), `crowd.ts` (instanced, billboarded commuters in suits looping on sidewalks), `patrolcar.ts` (Crown-style
  パトカー from bevelled extruded profiles, white over black, V-shaped 赤色灯 with alternating red / blue glow).
* **motion graphics** (`Motion.tsx`, `timeline.gfx`): NOV 1 / NOV 16 date slams, the red 不起訴 stamp slam with a
  screen micro-shake, speed lines, sticker pops — synced to words by `pipeline.py`.
* **captions** (`Overlay.tsx`): 1–3 words in the centre third (~62 % height), Noto Sans Devanagari Black (900) with a
  thick outline + drop shadow, spring pop per chunk and per active word, key words yellow `#FFD60A` / crimson
  `#FF3B30` (`hl` in project.json). The CTA springs in on the last line and finishes centred in the 2 s tail.
* **timing**: `prepare` repairs Whisper end drift (lines re-spread over their voiced frames when the aligned words are
  implausible, everything clamped to the last voiced frame) and ends the video `tail` s after the last voiced frame
  (a voice file's trailing silence no longer drags the last shot).
* **checks**: `npm run check:signs` poses every scene every 10 frames: no mirrored / tilted text, lens never below a
  floor or inside a prop / the car, the car clear of trees and poles, the camera never frozen.

## Layout
```
src/index.ts, src/Root.tsx   Remotion entry + compositions (default props = projects/*/timeline.default.json)
src/engine/                  the reusable engine (upstream files + the changes above)
  Short.tsx                  film shell: post chain, crossfade layers, flash, screen shake, overlays
  Overlay.tsx fonts.ts       captions / watermark / CTA, bundled Noto fonts (Bold + Black)
  Motion.tsx                 date badges, 不起訴 stamp slam, speed lines, pops
  camera.ts                  continuous camera rig + the named moves
  emote.ts perform.ts        per-beat acting -> a living rig card (or an opt-in sheet)
  rig.ts arm3d.ts            articulated Canvas2D character rig, 3D reaching arm
  sprites.ts                 opt-in AI emotion sheets (flood-fill keying, slicing)
  crowd.ts windows.ts        instanced commuters, lit window grids, skyline
  patrolcar.ts               the curved パトカー
  timeline.ts                the timeline contract written by pipeline.py
scripts/render.mjs           bundle + QA stills (every ~3 s of each scene) / full muted render / GPU check
scripts/check-shots.ts       scene keys, sign orientation, lens / car clearance, camera-never-stops (no browser)
pipeline.py                  prepare (voice, Whisper alignment + drift repair, scenes, gfx) · cast · fonts · mix · qa · finish · selftest
upstream/                    the MIT skill's docs and templates (reference only, not compiled)
```
A project (e.g. `projects/dpjung_fukuoka_25d/`) supplies `project.json` (lines; a scene key on the first line of each
scene, optionally starting on a word with `at`; caption highlights `hl`; motion graphics `gfx`; SFX) and `src/`
(signs, painted textures, sets, scene shots, world, composition). New story: `NEW_STORY_WORKFLOW.md` (repo root).

## Run
Colab (L4 / T4): `colab/render_cartoon_3d.ipynb` (`MODE = "QA"` → `qa_all_shots.png`, `MODE = "FULL"` → final MP4).
Setup registers the NVIDIA EGL ICD (`/usr/share/glvnd/egl_vendor.d/10_nvidia.json` → `libEGL_nvidia.so.0`), then
`render.mjs gpu` prints the WebGL renderer Chrome really gets (`WEBGL_debug_renderer_info`) and a warm s/frame
benchmark; it stops rather than fall back to SwiftShader unless `ALLOW_CPU_FALLBACK`. `FAST_MODE` renders 24 fps at
720×1280 (`--fps 24 --scale 2/3`) and `pipeline.py finish --upscale 1080x1920` upscales with lanczos.

Speed notes: the project is bundled once (`render.mjs bundle`) and every step reuses it; one browser per run;
QA stills are one "QA sequence" (output frame i = QA still i) rendered by `renderFrames`, so each tab builds the world
once instead of once per still; out-of-memory crashes retry with fewer tabs. The crowd, window grids, skyline and
car are instanced (a few draw calls for hundreds of people / thousands of windows).

Local:
```
npm ci
npm run typecheck && npm run check:signs
python3 engines/cartoon_3d_short/pipeline.py selftest
python3 engines/cartoon_3d_short/pipeline.py prepare --project projects/dpjung_fukuoka_25d/project.json \
        --work <drive>/claude_video_shorts_media/dpjung_fukuoka_case --build build/fk25d
python3 engines/cartoon_3d_short/pipeline.py fonts --public build/public
python3 engines/cartoon_3d_short/pipeline.py cast --src <drive>/claude_video_shorts_media/dpjung_fukuoka_case/cast --dst build/public/cast   # optional
node engines/cartoon_3d_short/scripts/render.mjs bundle --out build/bundle --public build/public
node engines/cartoon_3d_short/scripts/render.mjs gpu    --bundle build/bundle
node engines/cartoon_3d_short/scripts/render.mjs stills --bundle build/bundle --timeline build/fk25d/timeline.json --out build/fk25d/stills
python3 engines/cartoon_3d_short/pipeline.py qa --build build/fk25d --stills build/fk25d/stills --out build/fk25d/qa_all_shots.png
python3 engines/cartoon_3d_short/pipeline.py mix --project projects/dpjung_fukuoka_25d/project.json --build build/fk25d
node engines/cartoon_3d_short/scripts/render.mjs full --bundle build/bundle --timeline build/fk25d/timeline.json --out build/fk25d/video.mp4 --fps 24 --scale 2/3
python3 engines/cartoon_3d_short/pipeline.py finish --build build/fk25d --video build/fk25d/video.mp4 --out build/fk25d/final.mp4 --upscale 1080x1920
```
`npm run studio` opens Remotion Studio on the estimated default timeline (`prepare --estimate --estimate-total 109.9
--default-out projects/dpjung_fukuoka_25d/timeline.default.json` regenerates it).
