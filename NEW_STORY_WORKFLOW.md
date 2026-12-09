# New story in three steps (2.5D Continuous-Camera Japan Storyteller)

A new @Dp Jung short on the same painted Japan sets (night / day street with the パトカー and commuters, 1K
apartment inside its building over the night skyline, prosecutor's office 検事室 + corridor, police 取調室). You
bring a voiceover and a script; the engine films it as **5–7 continuous scenes** with a camera that never stops.

| length | words (Nepali) | lines | scenes |
|---|---|---|---|
| ~60 s | ~195 | 12–14 | 5 |
| ~90 s | ~290 | 18–20 | 6–7 |

A scene is 8–20 s. Inside it, let a character change emotion or prop every 1.5–3 s (one beat per phrase).

---

## Step 1 · Drop the voice in Drive (cast sheets are opt-in)

```
MyDrive/claude_video_shorts_media/<MEDIA_DIR>/
  custom_voiceover.m4a          required (.m4a .mp4a .mp3 .wav … any capitalisation): read the script line by line
  cast/                          optional AI emotion sheets, one file per character
    man.jpeg  girlfriend.png  officer.webp  prosecutor.jpg      (.png .jpg .jpeg .webp, any case)
```

Each cast sheet is a **3×2 grid** of the same character, full body, plain white (or one flat colour) background:

```
| laugh   | cry      | angry |
| shocked | thinking | talk  |
```

Colab Setup copies them into the project and removes the background with an **outer-border flood fill** (only the
backdrop connected to the image edge goes; white eyes, shirts and gloves stay opaque; JPEG noise tolerated). Names the
engine looks for: `man`, `girlfriend` (or `gf`, `woman`), `officer` (or `police`, `cop`), `prosecutor` (or `pros`).
Sheets are **off by default**: every character (and the crowd) is the articulated living rig (walk cycle, lip-sync
from the voice, blinks, facing, props in hand), styled in `src/castlooks.ts`. To use sheets instead, set
`"static_cast_sheets": true` in the project's `project.json`; a missing sheet still falls back to the rig.

## Step 2 · Write the scene timeline (`projects/<name>/project.json`)

Make a folder `projects/<name>/` with one `project.json`. Every time is a **spoken word** (or a line edge), so the
same file fits the estimate and the real, Whisper-aligned voice.

```json
{
  "title": "…", "channel": "@Dp Jung", "engine": "cartoon_3d_short", "composition": "DpjFukuoka25D",
  "media_dir": "<MEDIA_DIR>", "output": "<name>_final.mp4", "aspect_ratio": "9:16", "fps": 30,
  "tail": 2.2, "drop_line": 3, "hook_flash": true,
  "voice": { "say_as": { "Comment": "कमेन्ट", "follow": "फलो" } },
  "lines": [
    { "text": "…पहिलो लाइन… पक्राउ …", "shots": [{ "key": "my_street", "loc": "street_night" }],
      "hl": { "r": ["पक्राउ"] }, "gfx": [{ "kind": "shake", "at": "पक्राउ" }],
      "sfx": [{ "kind": "siren_jp", "at": 0.0, "gain": 0.5 }] },
    { "text": "…दोस्रो लाइन…", "gfx": [{ "kind": "date", "at": "November", "text": "NOV 1", "sub": "11月1日" }] },
    { "text": "…तेस्रो लाइन… छुरी …", "shots": [{ "key": "my_room", "loc": "room", "xfade": 8 }] },
    { "text": "…चौथो लाइन… मुद्दा …", "gfx": [{ "kind": "stamp", "at": "@drop", "text": "不起訴" }] }
  ],
  "scenes": {
    "my_street": {
      "set": "street", "light": "night", "label": "Night street arrest",
      "camera": [
        { "move": "crane", "from": "0", "to": "0:पक्राउ", "center": [2.6, 0, -8], "high": 11, "back": 6.5, "yaw": 0.6,
          "eye": [-1.1, 1.6, -1.3], "settle": [1.0, 1.35, -5.8] },
        { "move": "key", "at": "2", "pos": [0.15, 1.62, -3.7], "look": [0.95, 1.6, -5.6], "fov": 34 }
      ],
      "cast": [
        { "who": "man", "at": [0.9, 0, -5.6], "facing": 1,
          "beats": [["0", "angry"], ["0:पक्राउ", "shocked", "cuffs"], ["1", "pleading", "cuffs"]] },
        { "who": "officer", "at": [1.7, 0, -5.95], "facing": -1,
          "beats": [["0", "neutral", "handcuffs"], ["0:पक्राउ", "angry", "reach", 0.85]] }
      ],
      "props": { "car": { "x": 2.3, "z": [["0", -48], ["0:पक्राउ-0.3", -9.5]] } }
    },
    "my_room": {
      "set": "apt", "light": "interior", "fog": [45, 720],
      "camera": [
        { "move": "doorway", "from": "2", "to": "2.e", "door": [0.95, 1.55, 3.34], "dir": [0, -1],
          "target": [0, 1.3, 0.25], "endPos": [0.72, 1.52, 2.25] },
        { "move": "ecu", "at": "2:छुरी+0.2", "prop": [-1.25, 1.2, 2.075], "dir": [0.5, 0.28, -0.82] },
        { "move": "key", "at": "3", "pos": [0.95, 1.5, 2.55], "look": [-0.1, 1.25, 0.6] },
        { "move": "pullout", "from": "3.s+1", "to": "end", "win": [0.45, 1.45, -3.6], "out": [0, -1],
          "lookIn": [-0.45, 1.2, 0.95] }
      ],
      "cast": [
        { "who": "man", "at": [-0.45, 0, 0.15], "walk": [["2:छुरी", -0.45, 0.15], ["2:छुरी+0.5", -1.0, 1.5]],
          "beats": [["2", "talk"], ["2:छुरी+0.5", "angry", "knife"], ["3", "cry"]] }
      ],
      "props": { "door": [["2", 0], ["2+0.5", 1]], "knife": [["2:छुरी+0.2", 0], ["2:छुरी+0.5", 1]], "card": false }
    }
  }
}
```

* **lines[].shots** opens a scene on that line (optionally on a word: `"at": "छुरी"`; `"xfade": 8` crossfades in).
  Lines without `shots` continue the running scene; the camera never cuts inside a scene.
* **hl**: caption highlight words, `y` yellow `#FFD60A` (key facts), `r` crimson `#FF3B30` (the twist / danger).
* **gfx**: `date` (text + sub), `stamp` (red slam + screen shake, `"at": "@drop"` = the boom of `drop_line`),
  `speed` (speed lines), `shake`, `pop` (sticker text). `at` = a word of that line or seconds after the line starts.
* **Time anchors** (scenes): `"7"` line 7 start · `"7.s"` / `"7.e"` speech on / off · `"7.n"` next line start ·
  `"7:word"` (`#1` = second match) · `"@drop"` · `"end"` · plus / minus seconds (`"5:छुरी+0.3"`).
* **Camera moves**: `key`, `crane` (top-down → eye level), `doorway` (fly through a door), `orbit` (arc around
  people), `ecu` (swoop onto a prop and hold), `pullout` (backwards out of a window to the skyline). They are joined
  into one smooth spline with handheld / drone drift.
* **Acting**: `beats: [[anchor, emotion, prop?, amount?]]` — emotions `neutral talk laugh cry angry shocked thinking
  pleading smug`; props `knife phone notebook handcuffs card stamp box hammer point reach` (amount 0..1 = how far the
  gesture goes) and the poses `cuffs file chest bag shrug`. Who: `man`, `gf`, `cop`, `pros`. `"mode": "sit"` seats them.
* **Props**: `door`, `prosDoor`, `knife` (0 in the block → 1 in his hand), `stamp` (height, `null` hides),
  `stampX`, `mark` (不起訴 imprint) as `[[anchor, value], …]` eased between; `card` (在留カード on the table);
  `car` (`x`, `z` keyframes, `on`).

Useful marks (set-local metres): street road x −4..4, sidewalks x 4..7 at y 0.141, car parking x 2.3 z −9.5;
apartment room x −1.7..1.7, z −3.6..3.2 (door `[0.95,1.55,3.34]` dir `[0,-1]`, window `[0.45,1.45,-3.6]` out
`[0,-1]`, knife `[-1.25,1.2,2.075]`, 在留カード `[0.05,0.364,-1.32]`, cushion seat `[-0.05,0.08,-0.55]`);
prosecutor's office: seat `[0,0.42,-1.55]`, document `[0,0.785,-0.62]`, door `[-0.9,1.5,3.12]` dir `[0,-1]`,
corridor plaque `[-3.3,2.05,3.12]`; 取調室: suspect seat `[-1.0,0.42,0.05]`, officer `[0.2,0,-1.0]`, table `[0,0.76,0]`.
The hand-written Fukuoka scenes in `projects/dpjung_fukuoka_25d/src/shots.ts` are full examples of every move.

Check it on the Mac before Colab (no voice needed: a text-length estimate scaled to your target length):

```
python3 engines/cartoon_3d_short/pipeline.py prepare --project projects/<name>/project.json --build build/<name> --estimate --estimate-total 60
npm run check:signs -- --project projects/<name>/project.json --timeline build/<name>/timeline.json
```

`check:signs` fails on a mirrored / tilted sign, a lens inside a wall prop or the car, a car in a tree, or a frozen camera.

## Step 3 · Run Colab on an L4

Open `colab/render_cartoon_3d.ipynb`, *Runtime → Change runtime type → L4 GPU*, then in **⚙️ Config**:

* `PROJECT_NAME = "<name>"`, `MEDIA_DIR = "<MEDIA_DIR>"`
* `MODE = "QA"` → *Run all* → `qa_all_shots.png` in your Drive folder (stills along every scene, blank-wall check)
* `MODE = "FULL"`, `FAST_MODE = True` → *Run all* → `<name>_final.mp4` (24 fps at 720×1280 on the GPU, lanczos
  upscale to 1080×1920, thriller mix, Nepali captions, @Dp Jung watermark + CTA)

Setup prints the real WebGL renderer (it must be the NVIDIA GPU, never SwiftShader) and the cast sheets it found.
The video ends `tail` seconds after the last spoken word (the @Dp Jung CTA plays over the last scene's motion).
