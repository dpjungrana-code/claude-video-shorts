# claude-video-shorts — @Dp Jung 3D Stickman Shorts Studio

Nepali vertical Shorts (1080×1920, 30 fps, 60–62 s) with a 3D Blender stickman: off-white round head, Grease Pencil
Line Art ink, a 2D face with 12 expressions, lip-sync, blinks and eye tracking, black 5-finger IK hands that grip props,
a new camera move every 2–3 s, Noto Sans Devanagari subtitles, a 4-track thriller mix and the **@Dp Jung** watermark.
Rendered for free on a Google Colab T4.

**Open in Colab:** `colab/render_blender_3d.ipynb` →
https://colab.research.google.com/github/dpjungrana-code/claude-video-shorts/blob/main/colab/render_blender_3d.ipynb

**2.5D cartoon engine (new):** 2D illustrated characters in a painted 3D world, Remotion + three.js, built on the MIT
skill mromidev/claude-animated-shorts — see `engines/cartoon_3d_short/README.md`. First project:
`projects/dpjung_fukuoka_25d/` (the 20-line Fukuoka 不起訴 case, six continuous-camera scenes). Colab:
`colab/render_cartoon_3d.ipynb` →
https://colab.research.google.com/github/dpjungrana-code/claude-video-shorts/blob/main/colab/render_cartoon_3d.ipynb
New story in three steps: `NEW_STORY_WORKFLOW.md`.

## Layout
```
engines/blender_3d_stickman/
  SKILL.md                 permanent studio rules (format, look, camera, branding, audio)
  stickrig_bpy.py          stickman rig: mesh, armature + IK, 5-finger hands, face shader, presets, pose library
  face_atlas.py            2D face atlases (numpy): 12 expressions x 3 blink states, pupils, 6 visemes
  lookdev_bpy.py           Eevee settings, 3-band toon, gradient sky, lights, Line Art, CC0 .glb auto-toon
  camera_director_bpy.py   13 eased camera moves, hard cuts, room-bounds safety
  sets_bpy.py              Fukuoka room + exterior + props (procedural; CC0 .glb when cached)
  shot_plan.py             shot list + sound events (shared by Blender and the mixer)
  render_project.py        Blender entry: timeline.json -> frames (QA / FULL)
  audio_sub_composer.py    VO, 4-track mix, Devanagari ASS subtitles, watermark, encode, contact sheet
engines/cartoon_3d_short/   2.5D engine: Remotion + three.js (src/), pipeline.py, scripts/, upstream/ (MIT skill docs)
projects/dpjung_fukuoka_25d/ project.json + src/ (signs, textures, sets, shots, world, composition)
common/                    reusable helpers copied from claude_video (TTS/alignment, SFX, music beds, mastering, fonts)
colab/render_blender_3d.ipynb   1-click Colab T4 notebook (Blender stickman)
colab/render_cartoon_3d.ipynb   1-click Colab L4 / T4 notebook (2.5D cartoon: QA contact sheet / FULL render)
NEW_STORY_WORKFLOW.md      voiceover (+ optional cast sheets) -> scene timeline -> Colab, for 60 s / 90 s stories
projects/<name>/project.json    one video = one project.json
tools/fetch_cc0_glb.py     one-time CC0 furniture/prop cache (Poly Haven -> .glb in Drive)
tools/blender_probe.py     checks Eevee + Line Art can render on this machine / GPU
```

## Drive layout
```
MyDrive/claude_video_shorts_media/
  _shared_assets/glb/        CC0 .glb cache (+ CREDITS_CC0.json)
  _shared_assets/blender/    cached Blender 4.2 LTS tarball
  _shared_assets/tts_cache/  edge-tts cache
  <project>/                 optional voiceover.wav|m4a|mp3, optional project.json; outputs land here
  <project>/cast/            optional 2.5D emotion sheets man|girlfriend|officer|prosecutor .png|jpg|jpeg|webp
```

## Local (Mac) use
The audio/subtitle side runs anywhere with Python 3 + numpy + scipy + ffmpeg (with libass):
```
pip install -r requirements.txt
python3 engines/blender_3d_stickman/audio_sub_composer.py selftest
python3 engines/blender_3d_stickman/audio_sub_composer.py prepare --project projects/dpjung_fukuoka_case/project.json \
        --work ~/claude_video_shorts_media/dpjung_fukuoka_case --build build/dpjung_fukuoka_case
blender -b --factory-startup --python-exit-code 1 -P engines/blender_3d_stickman/render_project.py -- \
        --timeline build/dpjung_fukuoka_case/timeline.json --out build/dpjung_fukuoka_case/frames --mode QA
```
Target: Blender 4.2 LTS (the notebook pins 4.2.23). On Colab the setup cell benchmarks the renderer paths and picks
Eevee on the T4 (NVIDIA EGL), else Cycles on the T4; it prints the GPU used and the FULL render estimate per `SPEED`.

Public repo: code and scripts only. Media, `.blend`, `.glb`, `node_modules/`, `build/`, keys and `.env` are ignored by `.gitignore`.
