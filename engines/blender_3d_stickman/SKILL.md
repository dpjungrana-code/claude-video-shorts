---
name: dpjung-3d-stickman-shorts
description: Permanent studio rules + workflow for "@Dp Jung" 60–62 s vertical Nepali Shorts made with the Blender 3D stickman engine (Eevee + Grease Pencil Line Art), rendered free on a Google Colab T4. Use whenever a new @Dp Jung short, a project.json, a scene, a character or a render setting is made or changed.
---

# @Dp Jung — 3D Blender Stickman Shorts Studio

Every video made with this engine follows these rules. They are checked in code where they can be
(`audio_sub_composer.py check_branding`, duration guard, `shot_plan`), and by eye on the QA contact sheet.

## 1. Format
| | Shorts (default) | Long-form (later) |
|---|---|---|
| `aspect_ratio` in project.json | `"9:16"` | `"16:9"` |
| Resolution | 1080 × 1920 | 1920 × 1080 |
| Frame rate | 30 fps | 30 fps |
| Length | **60–62 s** (`duration.min/max`; prepare refuses > 62 s) | set `duration` |
| Language | Nepali (Devanagari) VO + subtitles | same |

Length is held by the voice: if the VO + tail is longer than 62 s, raise `voice.rate` or trim the script; if it
is shorter than 60 s, the tail is filled with the CTA end card and music (keep that tail under ~2.5 s).

## 2. Characters (stickrig_bpy.py)
- **Head**: off-white round 3D sphere `#F5EFE6`, 48 × 32 segments (every round part ≥ 32 segments).
- **Outlines**: Grease Pencil **Line Art** over the whole scene, dark ink `#1B1820`, crease 140°, contour +
  intersections. No outline shaders, no inverted hulls.
- **Face**: 2D textures composited inside the head shader (no decal planes → nothing can z-fight):
  - 12 expressions: `neutral happy laugh sad angry surprised shocked worried thinking suspicious determined scared`
  - audio **lip-sync**: 6 visemes (`M E A AA O F`) from the Devanagari text + the voice envelope
  - natural **blinks** every 2.5–4 s (4 frames: half, closed, closed, half)
  - **eye tracking**: the head turns towards the look target with a soft lag (±55° yaw, ±25° pitch); the
    pupils take the rest of the angle.
- **Body**: matte pastel outfit (lathe, flattened front-back); slim dark stick limbs `#2B2A30`; black
  **5-finger hands** `#141317` (2 bones per finger) on **IK arms** (+ IK legs with flat feet). Props are
  physically gripped: they snap into a palm socket (`grip.L/R`, Child Of) while the fingers curl to ~0.85.
- **Zero z-fighting**: anything that hugs another surface sits `CLEAR = 4 mm` off it (glasses, cap, collar,
  belt, badge, papers, clock hands…). Contact faces between furniture parts are separated the same way.
- **Glasses** hug the head: rims, bridge and temples are tubes that follow the sphere at R + tube + CLEAR.
- **Presets**: `civilian`, `student`, `detective` (glasses, belt), `japanese_police` (navy uniform, cap with
  gold badge, chest badge, belt, light-blue collar). Override colours per character with `"colors"`.

## 3. Look (lookdev_bpy.py)
- Eevee (Next on 4.2), **Standard** view transform (exact pastels), soft sun shadows (7° sun angle).
- **3-band toon**: Diffuse → Shader to RGB → luminance → constant Color Ramp (cool-violet shadow / mid /
  light) × albedo → Emission. (Blender's Toon BSDF node is Cycles-only, so this is the Eevee equivalent; cast
  shadows band too.)
- **Gradient sky dome** in the world shader (indigo top → peach horizon), also the soft ambient fill.
- CC0 `.glb` props from `MyDrive/claude_video_shorts_media/_shared_assets/glb/` are imported, scaled, and
  **auto-toon-shaded** (average base colour → pastelised toon material). Missing assets fall back to procedural
  models, so a render never fails because of the cache.

## 4. Camera: zero-blink pacing (camera_director_bpy.py + shot_plan.py)
- A **new angle or move every 2–3 s** (shots of ~2.5 s, never the same move twice in a row).
- Moves: `drone_fly_in` (exterior → through the window), `window_push_in`, `orbit_360`, `ots`
  (over the shoulder), `ecu_eyes`, `ecu_hand`, `dutch_tilt` (14°), `low_angle`, `high_angle`, `crash_zoom`,
  `medium`, `wide`, `tracking`. Name them per line in `"camera"`; the planner fills the rest.
- Smootherstep easing inside every shot, hard cuts between shots, tiny handheld drift.
- **Room-bounds safety**: the camera is clamped inside the room minus 22 cm and kept out of every character's
  personal space; only the window moves may start outside, until they pass the window plane.
- Open with `drone_fly_in`. Put `ecu_eyes` / `dutch_tilt` on the twist. End wide or medium on the CTA.

## 5. Branding (strict)
- Watermark **`@Dp Jung`** bottom-right on every frame (ASS style `WM`).
- The closing line (last line of project.json) **must contain `@Dp Jung`** and is spoken in the VO
  (`say_as` turns it into "डीपी जङ" for the voice; the subtitle shows `@Dp Jung`). A 1–2 s end card repeats it.
- `"channel": "@Dp Jung"` in every project.json.
- **Zero `@surakshit_nepal`** anywhere: prepare aborts if it appears in project.json.

## 6. Subtitles
- **Noto Sans Devanagari Bold**, white with a thick dark outline + shadow, current word in yellow, 1–3 words
  per chunk, pop-in on each chunk, at ~71 % of the height (clear of the Shorts UI).
- Burned with ffmpeg's **`ass` filter, `shaping=complex`**. Never the `subtitles` filter: it shapes "simple"
  and breaks conjuncts/reph (गर्नुहोस् renders as गर्‌नुहोस्).

## 7. Audio: 4-track thriller mix (audio_sub_composer.py)
1. **VO**: your own `voiceover.(wav|m4a|mp3)` in the Drive project folder (aligned to the script), else
   edge-tts `ne-NP-SagarNeural` (per line `"voice"` override, e.g. `ne-NP-HemkalaNeural`).
2. **Suspense BGM**: synthesised `suspense_thriller` bed, **ducked** −13 dB under speech, −4 dB in gaps.
3. **SFX / foley**: a whoosh on every cut, footsteps from the walk cycle (frame-locked), per-line cues
   (`phone_buzz`, `heartbeat`, `stinger`, `door_knock`, `beep`, `glitch`, `bell_chime`, …).
4. **The drop** (`"drop_line"`): riser → **0.3 s of total silence** → boom + sub drop on the first word of
   the twist line; the BGM swells back over 1.5 s.
Master: −14 LUFS integrated, −1 dBTP true peak.

## 8. project.json essentials
```json
{ "channel": "@Dp Jung", "aspect_ratio": "9:16", "fps": 30, "duration": {"min": 60, "max": 62},
  "genre": "suspense_thriller", "set": "fukuoka_room", "drop_line": 5,
  "voice": {"name": "ne-NP-SagarNeural", "rate": "+0%", "say_as": {"@Dp Jung": "डीपी जङ"}},
  "cast": {"ramesh": {"preset": "student", "glasses": true, "spawn": [-1.15, 1.62], "yaw": 180},
           "officer": {"preset": "japanese_police", "spawn": [1.6, 3.4], "enter_line": 7}},
  "lines": [{"text": "…", "speaker": "narrator|<cast>", "focus": "<cast>", "counter": "<cast>",
             "act": {"ramesh": {"do": "phone", "pick": true}}, "expr": {"ramesh": "shocked"},
             "look": {"ramesh": "camera|front|down|<cast>|<prop>|door"},
             "camera": ["ecu_hand", "ots"], "sfx": [{"kind": "glitch", "at": 0.9, "gain": 0.35}]}] }
```
Actions: `idle talk point think phone hold salute shock wave slam nod walk pocket_grab`
(`walk`: `to`, `face`, `keep: ["R"]`; a list of actions with `dur` runs them in sequence within the line).

## 9. Workflow (Colab: `colab/render_blender_3d.ipynb`)
1. Write `projects/<name>/project.json` (or drop it in `MyDrive/claude_video_shorts_media/<name>/`), push.
2. Colab → `PROJECT_NAME`, `MODE = "QA"` → 4 composed check frames at half resolution as one contact sheet + the
   seconds of one full-quality frame and the FULL estimate. Check: faces, outlines, grips, framing.
3. `MODE = "FULL"` → full 60 s render + mix + subtitles → `<name>_final.mp4` in the Drive folder.
   `SPEED`: `fast` = animated on twos (900 rendered frames, each shown twice → 30 fps), 8 samples · `balanced` = 24 fps
   (time-remapped, 1440 frames), 12 samples · `best` = 30 fps, 24 samples. `PARALLEL = 2` Blender processes share the GPU.

**Renderer (setup cell probe, benchmarked on the real room + cast + Line Art at 1080×1920):**
Eevee on the T4 through NVIDIA EGL (headless; the notebook registers the driver's glvnd ICD, which Colab lacks — without
it Blender's EGL lands on Mesa → `EGL_BAD_MATCH` → software llvmpipe) → Eevee through VirtualGL → **Cycles on the T4**
(OptiX/CUDA, few samples + denoiser, Line Art via Xvfb) → software Eevee. Eevee is the reference look; the Cycles
fallback approximates the 3 bands (sun-angle Toon BSDFs calibrated to the band colours, cast shadows kept, no warm/rim
light bands), so check its QA sheet before a FULL render.
Never commit media, `.blend`, `.glb`, keys or `.env` (see `.gitignore`); the repo is public.
