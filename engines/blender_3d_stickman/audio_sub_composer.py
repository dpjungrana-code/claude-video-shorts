"""Audio + subtitle composer for the @Dp Jung 3D stickman Shorts (plain Python: numpy / scipy / ffmpeg + libass).

  prepare   project.json -> voice.wav + timeline.json (line timing, shots, visemes, sound events) + subs.ass
            Voice: your own recording in the Drive folder (voiceover.wav / .m4a / .mp3) aligned to the script, else
            edge-tts Nepali (ne-NP-SagarNeural by default).  Duration is held to 60-62 s.
  finish    frames + 4-track mix -> <name>_final.mp4 in the Drive folder
            track 1 VO (loudest) | track 2 suspense BGM, ducked under the voice | track 3 whooshes on every cut,
            footsteps, per-line foley | track 4 the drop: riser -> 0.3 s of total silence -> boom + sub drop.
            Mastered to -14 LUFS / -1 dBTP; Noto Sans Devanagari Bold subtitles (thick outline, word highlight)
            and the "@Dp Jung" watermark (bottom-right) burned in by libass.
  contact   QA frames -> one contact sheet PNG in the Drive folder
  selftest  font, libass, encoder, edge-tts availability

    python3 engines/blender_3d_stickman/audio_sub_composer.py prepare --project projects/X/project.json \
        --work /content/drive/MyDrive/claude_video_shorts_media/X --build /content/X_build
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys

import numpy as np
from scipy.io import wavfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from common import music as MU  # noqa: E402
from common import sfx as AU  # noqa: E402
from common import voice as VO  # noqa: E402
from common.fonts import CJK_FAMILY, FAMILY, cjk_font_path, font_path  # noqa: E402
from common.tools import FFMPEG  # noqa: E402
import shot_plan as SP  # noqa: E402

SR = 48000
BRAND = "@Dp Jung"
FORBIDDEN = ("surakshit_nepal", "surakshit nepal", "@surakshit")
PUNCT = "।,!?—.:;"


# ====================================================================== project + branding
def load_project(path):
    P = json.load(open(path, encoding="utf-8"))
    P.setdefault("name", os.path.basename(os.path.dirname(os.path.abspath(path))))
    check_branding(P)
    return P


def check_branding(P):
    blob = json.dumps(P, ensure_ascii=False).lower()
    for bad in FORBIDDEN:
        if bad in blob:
            raise SystemExit("BRANDING: '%s' found in project.json -- this studio is @Dp Jung only." % bad)
    if P.get("channel") != BRAND:
        raise SystemExit('BRANDING: project.json "channel" must be "%s".' % BRAND)


# ====================================================================== say-as (display text -> spoken text)
def _strip(tok):
    k = len(tok)
    while k > 0 and tok[k - 1] in PUNCT:
        k -= 1
    return tok[:k], tok[k:]


def spoken_tokens(text, say_as):
    """-> (spoken tokens, display group id per spoken token, display tokens).  say_as keys may span tokens."""
    disp = text.split()
    keys = sorted(((k.split(), v.split()) for k, v in (say_as or {}).items()), key=lambda kv: -len(kv[0]))
    out, gid, groups, i = [], [], [], 0
    while i < len(disp):
        hit = None
        for kt, vt in keys:
            n = len(kt)
            if i + n <= len(disp):
                core = [_strip(t)[0] for t in disp[i:i + n]]
                if core == kt:
                    hit = (n, vt)
                    break
        if hit:
            n, vt = hit
            tail = _strip(disp[i + n - 1])[1]
            sp = list(vt)
            sp[-1] = sp[-1] + tail
            groups.append(" ".join(disp[i:i + n]))
            out += sp
            gid += [len(groups) - 1] * len(sp)
            i += n
        else:
            groups.append(disp[i])
            out.append(disp[i])
            gid.append(len(groups) - 1)
            i += 1
    return out, gid, groups


def to_display(words_sp, gid, groups, line_idx):
    """Spoken word timings -> display word timings (a say-as group spans its spoken words)."""
    out = {}
    for w, g in zip(words_sp, gid):
        d = out.setdefault(g, dict(w=groups[g], t0=w["t0"], t1=w["t1"], s=line_idx))
        d["t0"], d["t1"] = min(d["t0"], w["t0"]), max(d["t1"], w["t1"])
    return [out[g] for g in sorted(out)]


# ====================================================================== visemes
_LABIAL = set("पफबभम")
_MATRA = {"ा": "AA", "ि": "E", "ी": "E", "ृ": "E", "े": "E", "ै": "E", "ु": "O", "ू": "O", "ो": "O", "ौ": "O"}
_INDEP = {"अ": "A", "आ": "AA", "इ": "E", "ई": "E", "ए": "E", "ऐ": "E", "ऋ": "E", "उ": "O", "ऊ": "O", "ओ": "O", "औ": "O"}
_LATIN = {"a": "A", "e": "E", "i": "E", "y": "E", "o": "O", "u": "O", "w": "O", "m": "M", "b": "M", "p": "M",
          "f": "F", "v": "F"}


def word_visemes(word):
    """Rough viseme sequence of a Nepali (Devanagari) or Latin word."""
    seq, chars, i = [], list(word), 0
    while i < len(chars):
        c = chars[i]
        o = ord(c)
        if 0x915 <= o <= 0x939 or c in "क़ख़ग़ज़ड़ढ़फ़य़":
            if c in _LABIAL:
                seq.append("M")
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt == "़":
                i += 1
                nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt in _MATRA:
                seq.append(_MATRA[nxt])
                i += 1
            elif nxt == "्":
                i += 1
            else:
                seq.append("A")
        elif c in _INDEP:
            seq.append(_INDEP[c])
        elif c.lower() in _LATIN:
            seq.append(_LATIN[c.lower()])
        i += 1
    return seq or ["A"]


def visemes_per_frame(words_sp, v, nframes, fps):
    """Per-frame viseme names ('' = mouth at rest) driven by spoken words + voiceover RMS envelope."""
    hop = SR // fps
    k = len(v) // hop
    env = np.sqrt((v[:k * hop].reshape(k, hop) ** 2).mean(1) + 1e-12) if k else np.zeros(1)
    env = env / (np.percentile(env, 98) + 1e-9)
    out = [""] * (nframes + 2)
    for w in words_sp:
        f0, f1 = SP.t2f(w["t0"], fps), max(SP.t2f(w["t0"], fps), SP.t2f(w["t1"], fps) - 1)
        seq = word_visemes(w["w"])
        n = f1 - f0 + 1
        for j, f in enumerate(range(f0, f1 + 1)):
            if f >= len(out):
                break
            e = env[min(f - 1, len(env) - 1)] if len(env) else 1.0
            vis = seq[min(len(seq) - 1, j * len(seq) // max(n, 1))]
            if e < 0.08:
                vis = ""
            elif vis == "AA" and e < 0.42:
                vis = "A"
            elif vis == "M" and e > 0.55:
                vis = "A"
            out[f] = vis
    # Envelope-driven fallback on voiced frames inside speech spans if word boundaries leave brief gaps
    for f in range(1, min(len(out), len(env) + 1)):
        e = env[min(f - 1, len(env) - 1)]
        if e < 0.08:
            out[f] = ""
        elif not out[f] and e >= 0.24:
            out[f] = "AA" if e > 0.62 else ("A" if e > 0.38 else "E")
    return out


# ====================================================================== prepare
def _find_timing_sidecar(voice_path):
    stem = os.path.splitext(voice_path)[0]
    for ext in (".srt", ".json", ".SRT", ".JSON"):
        p = stem + ext
        if os.path.exists(p):
            return p
    return None


def _render_card_png(out_png, w, h, bg_hex, box_cmds, ass_styles, ass_events, fonts_dir_override=None):
    ass_path = out_png[:-4] + ".ass"
    fdir = (fonts_dir_override or os.path.dirname(font_path())).replace(":", "\\:")
    ass_txt = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n%s\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n%s\n"
        % (w, h, "\n".join(ass_styles), "\n".join(ass_events))
    )
    open(ass_path, "w", encoding="utf-8").write(ass_txt)
    vf_parts = list(box_cmds) + ["ass=%s:shaping=complex:fontsdir=%s" % (ass_path.replace(":", "\\:"), fdir)]
    vf = ",".join(vf_parts)
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi",
                    "-i", "color=c=%s:s=%dx%d:d=0.2" % (bg_hex, w, h),
                    "-vf", vf, "-frames:v", "1", out_png], check=True)
    if os.path.exists(ass_path):
        os.remove(ass_path)


def _render_story_cards(build_dir):
    """Pre-render crisp Devanagari + Japanese CJK PNG badges/stamps via FFmpeg + libass."""
    try:
        tex_dir = os.path.join(build_dir, "textures")
        os.makedirs(tex_dir, exist_ok=True)
        dev_p = font_path()  # verify Devanagari font is available before running cards
        cjk_p = cjk_font_path()
        if cjk_p:
            try:
                both_dir = os.path.commonpath([os.path.dirname(dev_p), os.path.dirname(cjk_p)])
            except ValueError:
                both_dir = os.path.dirname(cjk_p)
        else:
            both_dir = None

        cards = [
            ("badge_nov1.png", 640, 360, "0x0F1C36", False,
             ["drawbox=x=12:y=12:w=616:h=336:color=0x38B6FF@0.95:t=8",
              "drawbox=x=24:y=24:w=592:h=312:color=0x16294A@0.90:t=fill"],
             ["Style: Top,%s,110,&H0066E0FF,&H00FFFFFF,&H00081020,&H80000000,-1,0,0,0,100,100,2,0,1,6,2,8,24,24,42,1" % FAMILY,
              "Style: Bot,%s,54,&H00FFFFFF,&H00FFFFFF,&H00081020,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,24,24,52,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Top,,0,0,0,,NOV 1",
              "Dialogue: 1,0:00:00.00,0:00:05.00,Bot,,0,0,0,,फुकुओका · ३२ वर्ष"]),
            ("badge_no_injury.png", 640, 240, "0x0B2418", False,
             ["drawbox=x=10:y=10:w=620:h=220:color=0x22E588@0.95:t=8",
              "drawbox=x=20:y=20:w=600:h=200:color=0x113824@0.90:t=fill"],
             ["Style: Main,%s,74,&H0098FFD0,&H00FFFFFF,&H00071A10,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,5,24,24,0,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,{\\c&H0055FF88&}✓ {\\c&H00FFFFFF&}चोट लागेन"]),
            ("badge_visa_danger.png", 640, 260, "0x24070D", False,
             ["drawbox=x=10:y=10:w=620:h=240:color=0xFF283C@0.96:t=10",
              "drawbox=x=22:y=22:w=596:h=216:color=0x3D0A14@0.92:t=fill"],
             ["Style: Main,%s,78,&H00FFFFFF,&H00FFFFFF,&H00120408,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,5,24,24,0,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,{\\c&H0044D4FF&}! {\\c&H00FFFFFF&}भिसा खतरामा!"]),
            ("badge_nov16.png", 512, 512, "0xF4EFE6", False,
             ["drawbox=x=0:y=0:w=512:h=136:color=0xC8242E@1.0:t=fill",
              "drawbox=x=10:y=10:w=492:h=492:color=0x221E26@0.95:t=8"],
             ["Style: Mo,%s,72,&H00FFFFFF,&H00FFFFFF,&H0048080E,&H00000000,-1,0,0,0,100,100,4,0,1,3,0,8,20,20,30,1" % FAMILY,
              "Style: Day,%s,220,&H00201C26,&H00FFFFFF,&H00FFFFFF,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,2,20,20,66,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Mo,,0,0,0,,NOV",
              "Dialogue: 1,0:00:00.00,0:00:05.00,Day,,0,0,0,,16"]),
            ("badge_majak.png", 512, 256, "0x1E162C", False,
             ["drawbox=x=10:y=10:w=492:h=236:color=0xFFBE28@0.96:t=8",
              "drawbox=x=20:y=20:w=472:h=216:color=0x2B1E3E@0.90:t=fill"],
             ["Style: Main,%s,96,&H003CE2FF,&H00FFFFFF,&H00100818,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,5,20,20,0,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,मजाक?"]),
            ("badge_count_10.png", 480, 220, "0x102826", False,
             ["drawbox=x=8:y=8:w=464:h=204:color=0x48E5C2@0.95:t=8",
              "drawbox=x=18:y=18:w=444:h=184:color=0x163834@0.92:t=fill"],
             ["Style: Main,%s,84,&H00FFFFFF,&H00FFFFFF,&H00081A18,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,5,20,20,0,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,{\\c&H00D4FF98&}१ → १०"]),
            ("badge_qmark.png", 360, 360, "0x160A18", False,
             ["drawbox=x=12:y=12:w=336:h=336:color=0xFF3448@0.96:t=10",
              "drawbox=x=24:y=24:w=312:h=312:color=0x260E22@0.92:t=fill"],
             ["Style: Main,%s,240,&H0038D8FF,&H00FFFFFF,&H00140610,&H80000000,-1,0,0,0,100,100,0,0,1,8,3,5,10,10,0,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,?"]),
            # Japanese CJK cards (only pre-rendered when Noto Sans CJK JP is installed; else numpy stroke fallback)
            ("stamp_fukiso.png", 640, 360, "0x24070B", True,
             ["drawbox=x=12:y=12:w=616:h=336:color=0xFF2834@0.98:t=12",
              "drawbox=x=28:y=28:w=584:h=304:color=0x340810@0.92:t=fill"],
             ["Style: JP,%s,124,&H003838FF,&H00FFFFFF,&H00FFFFFF,&H80000000,-1,0,0,0,100,100,8,0,1,5,2,8,20,20,26,1" % CJK_FAMILY,
              "Style: NP,%s,54,&H0038E0FF,&H00FFFFFF,&H00120408,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,20,20,34,1" % FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,JP,,0,0,0,,不起訴",
              "Dialogue: 1,0:00:00.00,0:00:05.00,NP,,0,0,0,,मुद्दा नचलाउने!"]),
            ("sign_prosecutor.png", 800, 220, "0xEAE4D6", True,
             ["drawbox=x=10:y=10:w=780:h=200:color=0x2B303E@0.95:t=8"],
             ["Style: Main,%s,72,&H00262420,&H00FFFFFF,&H00F8F4EC,&H00000000,-1,0,0,0,100,100,4,0,1,2,0,5,20,20,0,1" % CJK_FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,福岡地方検察庁"]),
            ("sign_keisatsusho.png", 640, 220, "0x1D2538", True,
             ["drawbox=x=10:y=10:w=620:h=200:color=0xE2B84F@0.95:t=8"],
             ["Style: Main,%s,84,&H0078D4FF,&H00FFFFFF,&H000C101C,&H80000000,-1,0,0,0,100,100,6,0,1,4,2,5,20,20,0,1" % CJK_FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,警察署"]),
            ("zairyu_card.png", 640, 400, "0xE0EAF4", True,
             ["drawbox=x=0:y=0:w=640:h=96:color=0x1475BC@1.0:t=fill",
              "drawbox=x=0:y=96:w=640:h=16:color=0x2EC2B8@1.0:t=fill",
              "drawbox=x=38:y=142:w=154:h=200:color=0xBCCCE0@1.0:t=fill",
              "drawbox=x=78:y=170:w=74:h=74:color=0x475775@1.0:t=fill",
              "drawbox=x=60:y=252:w=110:h=88:color=0x475775@1.0:t=fill",
              "drawbox=x=230:y=158:w=260:h=28:color=0x3D4C66@1.0:t=fill",
              "drawbox=x=230:y=208:w=330:h=24:color=0x576B8A@1.0:t=fill",
              "drawbox=x=230:y=254:w=220:h=24:color=0x576B8A@1.0:t=fill",
              "drawbox=x=496:y=268:w=98:h=72:color=0xE6B842@1.0:t=fill"],
             ["Style: Head,%s,54,&H00FFFFFF,&H00FFFFFF,&H00201008,&H00000000,-1,0,0,0,100,100,4,0,1,2,0,7,26,26,18,1" % CJK_FAMILY,
              "Style: Visa,%s,52,&H00FFFFFF,&H00FFFFFF,&H00201008,&H00000000,-1,0,0,0,100,100,4,0,1,2,0,9,26,26,18,1" % CJK_FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Head,,0,0,0,,在留カード",
              "Dialogue: 1,0:00:00.00,0:00:05.00,Visa,,0,0,0,,VISA"]),
            ("sign_tomare.png", 320, 320, "0xDC1A24", True,
             ["drawbox=x=12:y=12:w=296:h=296:color=0xFAFAFA@1.0:t=12",
              "drawbox=x=26:y=26:w=268:h=268:color=0xDC1A24@1.0:t=fill"],
             ["Style: Main,%s,84,&H00FFFFFF,&H00FFFFFF,&H00141020,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,5,10,10,0,1" % CJK_FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Main,,0,0,0,,止まれ"]),
            ("sign_konbini.png", 256, 640, "0x0F1A2E", True,
             ["drawbox=x=12:y=24:w=232:h=78:color=0x0FB8E0@1.0:t=fill",
              "drawbox=x=12:y=102:w=232:h=62:color=0x1EC86B@1.0:t=fill",
              "drawbox=x=12:y=164:w=232:h=48:color=0xF5731E@1.0:t=fill"],
             ["Style: Top,%s,48,&H00FFFFFF,&H00FFFFFF,&H00081020,&H00000000,-1,0,0,0,100,100,2,0,1,2,0,8,10,10,40,1" % CJK_FAMILY,
              "Style: Vert,%s,86,&H00FFFFFF,&H00FFFFFF,&H00081020,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,10,10,42,1" % CJK_FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Top,,0,0,0,,24H",
              "Dialogue: 1,0:00:00.00,0:00:05.00,Vert,,0,0,0,,コ\\Nン\\Nビ\\Nニ"]),
            ("sign_ramen.png", 256, 640, "0x940F14", True,
             ["drawbox=x=14:y=24:w=228:h=592:color=0xC81A1F@1.0:t=fill",
              "drawbox=x=28:y=44:w=200:h=552:color=0x1F0A0C@1.0:t=fill"],
             ["Style: Vert,%s,104,&H0073E0FF,&H00FFFFFF,&H00100408,&H00000000,-1,0,0,0,100,100,0,0,1,4,2,5,10,10,0,1" % CJK_FAMILY],
             ["Dialogue: 1,0:00:00.00,0:00:05.00,Vert,,0,0,0,,ラ\\Nー\\Nメ\\Nン"]),
        ]
        for fname, cw, ch, bg, needs_cjk, boxes, styles, evs in cards:
            if needs_cjk and not cjk_p:
                continue
            fdir_ov = both_dir if (needs_cjk and both_dir) else None
            _render_card_png(os.path.join(tex_dir, fname), cw, ch, bg, boxes, styles, evs, fonts_dir_override=fdir_ov)
    except Exception as e:  # noqa: BLE001
        print("story cards pre-render skipped (using numpy fallbacks):", e)


def _compute_drop_time(timed, drop, own_audio=None, words_disp=None):
    if drop is None or not (0 <= drop < len(timed)):
        return None
    td = timed[drop]["t0"]
    # Anchor onto the twist reveal ("— मुद्दा नै नचलाउने!") when present in line `drop`
    if words_disp:
        line_words = [w for w in words_disp if w["s"] == drop]
        after_dash = False
        for w in line_words:
            if "—" in w["w"]:
                after_dash = True
                continue
            if after_dash or w["w"].startswith("मुद्दा"):
                td = w["t0"]
                break
    if own_audio is not None:
        # Snap to the nearest pause resumption >= 0.18 s within +-0.60 s of the twist word onset
        v_m = VO._voiced(own_audio)
        f0 = max(int(timed[drop]["t0"] * 100), int((td - 0.60) * 100))
        f1 = min(int(timed[drop]["t1"] * 100), int((td + 0.60) * 100), len(v_m))
        best_j = None
        best_dist = 1e9
        i = f0
        while i < f1:
            if not v_m[i]:
                j = i
                while j < f1 and not v_m[j]:
                    j += 1
                if j - i >= 18 and i > f0 and j < f1:
                    dist = abs(j * 0.01 - td)
                    if dist < best_dist:
                        best_dist = dist
                        best_j = j
                i = j
            else:
                i += 1
        if best_j is not None:
            return round(best_j * 0.01, 3)
    return round(td, 3)


def prepare(a):
    P = load_project(a.project)
    os.makedirs(a.build, exist_ok=True)
    fps = int(P.get("fps", 30))
    vcfg = P.get("voice") or {}
    say_as = vcfg.get("say_as") or {}
    lines = P["lines"]
    drop = P.get("drop_line")
    sp = [spoken_tokens(ln["text"], say_as) for ln in lines]
    own = VO.find_own_voice(a.work)
    words_sp, spans = [], []
    own_v = None
    if own:
        print("voice: your recording", own)
        conv = os.path.join(a.build, "own_voice_norm.wav")
        VO.convert_own_voice(own, conv, lufs=-14.0, tp=-1.5)
        timing_path = _find_timing_sidecar(own)
        v, ws, spans = VO.align_own_voice(conv, [" ".join(t[0]) for t in sp],
                                          timing=timing_path, use_whisper=True, language="ne")
        own_v = v
        words_sp = ws
    else:
        lead, gap, dgap = float(P.get("lead_in", 0.6)), float(P.get("gap", 0.24)), float(P.get("drop_gap", 0.62))
        parts, t = [np.zeros(int(lead * SR), np.float32)], lead
        for i, ln in enumerate(lines):
            if i > 0:
                g = dgap if i == drop else gap
                parts.append(np.zeros(int(g * SR), np.float32))
                t += g
            voice = ln.get("voice") or vcfg.get("name", "ne-NP-SagarNeural")
            rate = ln.get("rate") or vcfg.get("rate", "+12%")
            pitch = ln.get("pitch") or vcfg.get("pitch")
            vi, ws = VO.tts_sentence(" ".join(sp[i][0]), voice, rate, pitch=pitch)
            parts.append(vi.astype(np.float32))
            words_sp += [dict(w=w, t0=t + x0, t1=t + x1, s=i) for w, x0, x1 in ws]
            spans.append((t, t + len(vi) / SR))
            t += len(vi) / SR
        v = np.concatenate(parts)
        print("voice: edge-tts %s %s" % (vcfg.get("name", "ne-NP-SagarNeural"), vcfg.get("rate", "+12%")))
    dmin, dmax = (P.get("duration") or {}).get("min", 60.0), (P.get("duration") or {}).get("max", 90.0)
    vo_end = spans[-1][1]
    tail = float(P.get("tail", 1.5))
    if own:
        D = max(len(v) / SR, vo_end + tail)
        if D < dmin or D > dmax + 1e-6:
            print("note: custom voiceover duration %.2f s (project target %.0f-%.0f s)" % (D, dmin, dmax))
    else:
        D = max(dmin, vo_end + tail)
        if D > dmax + 1e-6:
            raise SystemExit("DURATION: the voice runs %.1f s (+ tail) > %.0f s.  Raise voice.rate (now %s) or trim the "
                             "script." % (vo_end, dmax, vcfg.get("rate", "+12%")))
    N = int(round(D * fps))
    D = N / fps
    v = np.concatenate([v, np.zeros(max(0, int(D * SR) - len(v)), np.float32)])[:int(D * SR)]
    wavfile.write(os.path.join(a.build, "voice.wav"), SR, (np.clip(v, -1, 1) * 32767).astype(np.int16))

    # display words (say-as groups merged back), per line timing (works for BOTH own voice and TTS)
    words_disp = []
    for i in range(len(lines)):
        wl = [w for w in words_sp if w["s"] == i]
        if len(wl) == len(sp[i][0]):
            words_disp += to_display(wl, sp[i][1][:len(wl)], sp[i][2], i)
        else:
            words_disp += wl
    timed = []
    for i, ln in enumerate(lines):
        d = dict(ln)
        d["t0"], d["t1"] = round(spans[i][0], 3), round(spans[i][1], 3)
        d["fs0"], d["fs1"] = SP.t2f(spans[i][0], fps), SP.t2f(spans[i][1], fps)
        d["_cast"] = list(P["cast"])
        timed.append(d)
    for (sa, sb), d in zip(SP.line_spans(timed, D), timed):
        d["f0"], d["f1"] = SP.t2f(sa, fps), SP.t2f(sb, fps)
    timed[-1]["f1"] = N + 1
    shots = SP.plan_shots(timed, D, fps, main=list(P["cast"])[0])
    spawn = {n: c.get("spawn", (0, 0)) for n, c in P["cast"].items()}
    td = _compute_drop_time(timed, drop, own_audio=own_v, words_disp=words_disp)
    events = SP.sound_events(timed, shots, D, fps, spawn, drop, drop_time=td)
    vis = visemes_per_frame(words_sp, v, N, fps)
    _render_story_cards(a.build)
    tl = dict(project=P, fps=fps, frames=N, duration=D, lines=timed, shots=shots, events=events, visemes=vis,
              words=words_disp, drop_frame=SP.t2f(td, fps) if td is not None else None,
              drop_time=td, voice_end=vo_end, own_voice=bool(own))
    json.dump(tl, open(os.path.join(a.build, "timeline.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    W, H = (1920, 1080) if P.get("aspect_ratio") == "16:9" else (1080, 1920)
    write_ass(os.path.join(a.build, "subs.ass"), words_disp, D, W, H, vo_end, lines=timed)
    print("timeline: %.2f s, %d frames @ %d fps, %d lines, %d shots (mean %.2f s), %d sound events"
          % (D, N, fps, len(lines), len(shots), D / len(shots), len(events)))
    for d in timed:
        print("  [%5.2f-%5.2f] %-8s %s" % (d["t0"], d["t1"], d.get("speaker", ""), d["text"][:70]))
    return tl


# ====================================================================== subtitles (ASS)
def _ass_t(t):
    t = max(0.0, t)
    return "%d:%02d:%05.2f" % (int(t // 3600), int(t % 3600 // 60), t % 60)


def chunks(words, wmax=3, max_chars=18):
    """1-3 word caption chunks; break after punctuation and at line ends (keeps the word dicts)."""
    caps, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        L = sum(len(x["w"]) for x in cur)
        nxt_line = i + 1 < len(words) and words[i + 1]["s"] != w["s"]
        punct = w["w"][-1:] in PUNCT
        if punct or nxt_line or len(cur) >= wmax or L > max_chars:
            caps.append(cur)
            cur = []
    if cur:
        caps.append(cur)
    return caps


def write_ass(path, words, D, W, H, vo_end, lines=None):
    vert = H > W
    size, mv, wm, mr, mb = (94, 540, 54, 36, 44) if vert else (66, 96, 40, 32, 28)
    white, yellow, ink = "&H00FFFFFF", "&H001AE2FF", "&H00140F14"
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,%s,%d,%s,%s,%s,&H90000000,-1,0,0,0,100,100,0,0,1,%d,%d,2,60,60,%d,1
Style: WM,%s,%d,&H30FFFFFF,&H000000FF,%s,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,3,0,%d,%d,1
Style: CTA,%s,%d,%s,%s,%s,&H90000000,-1,0,0,0,100,100,0,0,1,%d,%d,5,60,60,0,1
Style: HUD,%s,%d,%s,%s,%s,&HC8141028,-1,0,0,0,100,100,0,0,3,18,0,8,48,48,%d,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (W, H, FAMILY, size, white, yellow, ink, 8 if vert else 6, 3, mv, FAMILY, wm, ink, mr, mb,
       FAMILY, int(size * 1.15), white, yellow, ink, 9, 3,
       FAMILY, 54 if vert else 40, white, yellow, "&H001A1424", 150 if vert else 48)
    ev = []
    caps = chunks(words)
    for ci, cap in enumerate(caps):
        nxt = caps[ci + 1][0]["t0"] if ci + 1 < len(caps) else cap[-1]["t1"] + 0.5
        end = min(nxt, cap[-1]["t1"] + 0.45)
        for k, w in enumerate(cap):
            t0 = cap[0]["t0"] if k == 0 else w["t0"]
            t1 = cap[k + 1]["t0"] if k + 1 < len(cap) else end
            if t1 <= t0:
                continue
            txt = " ".join(("{\\c%s}%s{\\c%s}" % (yellow, x["w"], white)) if x is w else x["w"] for x in cap)
            pop = "{\\fscx88\\fscy88\\t(0,90,\\fscx100\\fscy100)}" if k == 0 else ""
            ev.append("Dialogue: 1,%s,%s,Sub,,0,0,0,,%s%s" % (_ass_t(t0), _ass_t(t1), pop, txt.replace("\n", " ")))
    ev.append("Dialogue: 0,%s,%s,WM,,0,0,0,,%s" % (_ass_t(0), _ass_t(D), BRAND))
    if lines:
        for idx, ln in enumerate(lines):
            hud = ln.get("hud")
            if not hud:
                continue
            ht0, ht1 = ln["t0"], ln["t1"]
            if idx == len(lines) - 1:
                ht1 = D
            bg_c = ln.get("hud_bg", "&H00181228")
            ev.append("Dialogue: 2,%s,%s,HUD,,0,0,0,,{\\fad(120,120)\\3c%s}%s"
                      % (_ass_t(ht0), _ass_t(ht1), bg_c, hud))
    if D - vo_end > 0.7:                                                  # end card in the 1.5 s closing beat
        ev.append("Dialogue: 3,%s,%s,CTA,,0,0,0,,{\\fad(180,0)\\c%s}%s{\\c%s}\\NShare · Follow · Comment"
                  % (_ass_t(vo_end + 0.10), _ass_t(D), yellow, BRAND, white))
    open(path, "w", encoding="utf-8").write(head + "\n".join(ev) + "\n")


# ====================================================================== mix
def _read_mono(path):
    sr, x = wavfile.read(path)
    x = x.astype(np.float32) / (32768.0 if x.dtype == np.int16 else 1.0)
    return x if x.ndim == 1 else x.mean(1)


def _smooth_gain(target, att=0.06, rel=0.35):
    """One-pole attack/release smoothing of a gain curve (per sample)."""
    a_att, a_rel = 1 - math.exp(-1 / (att * SR)), 1 - math.exp(-1 / (rel * SR))
    g = np.empty_like(target)
    cur = target[0]
    step = 64                                                             # block-wise for speed
    for i in range(0, len(target), step):
        tgt = target[i:i + step].min()
        a = a_att if tgt < cur else a_rel
        cur += (tgt - cur) * (1 - (1 - a) ** step)
        g[i:i + step] = cur
    return g


def _ambience_track(tl, D, n):
    """Build multi-location crossfaded ambience bed across all 5 sets + hero stage."""
    loc_map = {
        "street_night": "city", "street": "city",
        "street_day": "city_day",
        "room": "room",
        "stage": "stage", "hero": "stage",
        "cell": "interrogation", "prosecutor": "interrogation", "interrogation": "interrogation",
    }
    shots = tl.get("shots") or []
    needed = sorted({loc_map.get(sh.get("loc", "room"), "room") for sh in shots} or {"room"})
    beds = {k: MU.ambience(k, D, seed=11 + i)[:n] for i, k in enumerate(needed)}
    weights = {k: np.zeros(n, np.float32) for k in needed}
    fade = int(0.15 * SR)
    for sh in shots:
        k = loc_map.get(sh.get("loc", "room"), "room")
        i0 = max(0, min(n, int(sh["t0"] * SR)))
        i1 = max(i0, min(n, int(sh["t1"] * SR)))
        weights[k][i0:i1] = 1.0
    # smooth weights at boundaries so crossfades are click-free
    amb = np.zeros((n, 2), np.float32)
    tot = np.zeros(n, np.float32)
    win = max(1, fade)
    ker = np.ones(win, np.float32) / win
    for k, w in weights.items():
        ws = np.convolve(w, ker, mode="same")
        tot += ws
        amb += beds[k] * ws[:, None]
    amb /= np.maximum(1.0, tot)[:, None]
    return amb * 0.15


def mix(tl, build):
    D = tl["duration"]
    n = int(D * SR)
    vo = _read_mono(os.path.join(build, "voice.wav"))[:n]
    vo = np.concatenate([vo, np.zeros(n - len(vo), np.float32)])
    act = VO._voiced(vo)                                                  # 10 ms frames
    rms = np.sqrt((vo[:len(act) * 480].reshape(-1, 480) ** 2).mean(1))
    vo_rms = rms[act].mean() if act.any() else 0.1
    vo_target = 0.14
    vo = vo * (vo_target / (vo_rms + 1e-9))                               # track 1: VO at ~-17 dBFS RMS
    speech = np.repeat(act.astype(np.float32), 480)
    speech = np.concatenate([speech, np.zeros(max(0, n - len(speech)), np.float32)])[:n]

    genre = tl["project"].get("genre", "suspense_thriller")
    lines = tl.get("lines") or []
    td = tl.get("drop_time")
    dead_s = getattr(SP, "DEAD_SILENCE", 0.35)
    # Track 2: BGM + accelerating pulse bed (ducked -24 dB under real voiceover)
    bgm_raw = MU.music_bed(genre, D, seed=4)[:n]
    bgm_rms = float(np.sqrt((bgm_raw ** 2).mean())) + 1e-9
    bgm_base = bgm_raw * (vo_target / bgm_rms)
    if genre == "suspense_thriller":
        t_build0 = float(lines[1]["t0"]) if len(lines) > 1 else 6.0
        t_build1 = float(td - dead_s) if td else 26.0
        if t_build1 <= t_build0 + 1.0:
            t_build1 = min(D, t_build0 + 12.0)
        pulse_raw = MU.pulse_bed(D, t0=t_build0, t1=t_build1, t_end=t_build1, seed=5)[:n]
        pulse_rms = float(np.sqrt((pulse_raw ** 2).mean())) + 1e-9
        bgm = bgm_base * 0.72 + pulse_raw * (vo_target / pulse_rms) * 0.65
    else:
        bgm = bgm_base
    duck_db = np.where(speech > 0.5, -24.0, -14.0)
    duck = _smooth_gain(10 ** (duck_db / 20.0))

    # Track 2b: 5-location ambience, lightly ducked under voice
    amb = _ambience_track(tl, D, n)
    amb_duck = _smooth_gain(10 ** (np.where(speech > 0.5, -14.0, -6.0) / 20.0))

    # Track 3: punchy SFX + tonal/long SFX (gently ducked under voice)
    bus = np.zeros((n, 2), np.float32)
    tonal_bus = np.zeros((n, 2), np.float32)
    TONAL_SFX = ("resolve_chord", "siren_jp", "car_engine")
    DROP_SFX = ("boom", "subdrop", "bass_drop", "riser")
    for k, e in enumerate(tl["events"]):
        kind = e["kind"]
        if kind in DROP_SFX:
            continue
        clip = MU.sfx(kind, seed=k)
        if kind in TONAL_SFX:
            AU.place(tonal_bus, clip, e["t"], 0.48 * e.get("gain", 0.6))
        else:
            AU.place(bus, clip, e["t"], 0.62 * e.get("gain", 0.6))
    tonal_duck = _smooth_gain(10 ** (np.where(speech > 0.5, -6.0, 0.0) / 20.0))

    # Track 4: the drop (0.35 s dead silence + deep sub-bass boom)
    drop = np.zeros((n, 2), np.float32)
    g_bgm = np.ones(n, np.float32)
    g_amb = np.ones(n, np.float32)
    g_sfx = np.ones(n, np.float32)
    h0 = h1 = 0
    zero_master = False
    if td:
        for k, e in enumerate(tl["events"]):
            if e["kind"] in DROP_SFX:
                AU.place(drop, MU.sfx(e["kind"], seed=k), e["t"], 0.82 * e.get("gain", 0.6))
        h0 = max(0, int((td - dead_s) * SR))
        h1 = min(n, int(td * SR))
        r = min(h0, int(0.008 * SR))
        for g in (g_bgm, g_amb, g_sfx):
            if r > 0:
                g[h0 - r:h0] = np.linspace(1, 0, r)
            g[h0:h1] = 0.0
        for g in (g_bgm, g_amb):
            back = g[h1:h1 + int(1.5 * SR)]
            if len(back):
                g[h1:h1 + len(back)] = np.linspace(0, 1, len(back)) ** 2
        drop[h0:h1] = 0.0
        zero_master = (not tl.get("own_voice")) or (speech[h0:h1].mean() < 0.15)
    out = (vo[:, None]
           + bgm * (duck * g_bgm)[:, None]
           + amb * (amb_duck * g_amb)[:, None]
           + (bus + tonal_bus * tonal_duck[:, None]) * g_sfx[:, None]
           + drop)
    if td and zero_master and h1 > h0:
        out[h0:h1] = 0.0                                                  # total 0.35 s dead silence before the boom
    out = out / max(1.0, np.abs(out).max() / 0.95)
    raw = os.path.join(build, "mix_raw.wav")
    wavfile.write(raw, SR, (out * 32767).astype(np.int16))
    final = os.path.join(build, "mix.wav")
    L, TP = MU.master(raw, final, target=-14.0, tp=-1.0)
    if td and zero_master and h1 > h0:                                    # mastering must not refill the dead-silence hole
        sr, m = wavfile.read(final)
        m[h0:h1] = 0
        wavfile.write(final, sr, m)
    print("mix: %.1f LUFS, %.1f dBTP  (VO | ducked %s BGM+pulse | 5-loc amb | %d SFX | %.2fs silence+drop at %s)"
          % (L, TP, genre, len(tl["events"]), dead_s, ("%.2f s" % td) if td else "-"))
    return final


# ====================================================================== encode
def pick_encoder():
    try:
        enc = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    except OSError:
        enc = ""
    if "h264_nvenc" in enc:
        test = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                               "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True)
        if test.returncode == 0:
            return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "12M",
                    "-maxrate", "20M", "-bufsize", "24M", "-profile:v", "high"]
    return ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-profile:v", "high"]


def finish(a):
    tl = json.load(open(os.path.join(a.build, "timeline.json"), encoding="utf-8"))
    name = a.name or tl["project"].get("name", "project")
    fps, N = tl["fps"], tl["frames"]
    frames = os.path.join(a.build, "frames")
    info_p = os.path.join(frames, "render_info.json")
    info = json.load(open(info_p)) if os.path.exists(info_p) else {}
    fps, N, step = info.get("out_fps", fps), info.get("count", N), info.get("step", 1)

    def ok(i):
        p = os.path.join(frames, "f_%04d.png" % i)
        return os.path.exists(p) and os.path.getsize(p) > 0          # 0 bytes = placeholder of a frame in progress
    need = [i for i in range(1, N + 1, step) if not ok(i)]
    if need:
        raise SystemExit("FRAMES: %d of %d still missing in %s (first: %d) -- run the render cell (FULL) again; "
                         "it resumes." % (len(need), len(range(1, N + 1, step)), frames, need[0]))
    if step > 1:                                  # animated on twos: repeat each rendered frame to fill the gaps
        for i in range(1, N + 1):
            if i % step != 1 % step and not ok(i):
                src, dst = os.path.join(frames, "f_%04d.png" % (i - (i - 1) % step)), os.path.join(frames, "f_%04d.png" % i)
                if os.path.exists(dst):
                    os.remove(dst)
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copyfile(src, dst)
        print("on twos: %d rendered frames -> %d frames at %d fps" % (len(range(1, N + 1, step)), N, fps))
    wav = mix(tl, a.build)
    os.makedirs(a.work, exist_ok=True)
    out = os.path.join(a.work, "%s_final.mp4" % name)
    tmp = os.path.join(a.build, "final_tmp.mp4")
    vf = "ass=subs.ass:shaping=complex"      # NOT the subtitles filter: it shapes "simple" (broken conjuncts/reph)
    try:
        vf += ":fontsdir=%s" % os.path.dirname(font_path()).replace(":", "\\:")
    except FileNotFoundError:
        print("warning: Noto Sans Devanagari not found; libass falls back to another font")
    cmd = [FFMPEG, "-v", "error", "-y", "-framerate", str(fps), "-start_number", "1", "-i", "frames/f_%04d.png",
           "-i", os.path.basename(wav), "-vf", vf] + pick_encoder() + [
        "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", os.path.basename(tmp)]
    print("encode:", " ".join(cmd[cmd.index("-vf"):cmd.index("-pix_fmt")]))
    subprocess.run(cmd, cwd=a.build, check=True)
    shutil.copyfile(tmp, out)
    for f, dst in (("subs.ass", "%s_subs.ass" % name), ("mix.wav", "%s_mix.wav" % name),
                   ("timeline.json", "%s_timeline.json" % name)):
        shutil.copyfile(os.path.join(a.build, f), os.path.join(a.work, dst))
    print("saved:", out)
    return out


def contact(a):
    tl = json.load(open(os.path.join(a.build, "timeline.json"), encoding="utf-8"))
    name = a.name or tl["project"].get("name", "project")
    fr = os.path.join(a.build, "frames")
    qa = sorted((f for f in os.listdir(fr) if re.fullmatch(r"qa_\d+\.png", f)), key=lambda f: int(f[3:-4]))
    if not qa:
        raise SystemExit("no QA frames in %s" % fr)
    os.makedirs(a.work, exist_ok=True)
    out = os.path.join(a.work, "%s_QA_contact.png" % name)
    cmd = [FFMPEG, "-v", "error", "-y"]
    for f in qa:
        cmd += ["-i", os.path.join(fr, f)]
    pad = "".join("[%d:v]pad=iw+16:ih+16:8:8:color=0x1B1820[p%d];" % (i, i) for i in range(len(qa)))
    stack = "".join("[p%d]" % i for i in range(len(qa))) + ("hstack=inputs=%d" % len(qa) if len(qa) > 1 else "null")
    cmd += ["-filter_complex", pad + stack, "-frames:v", "1", out]
    subprocess.run(cmd, check=True)
    print("contact sheet:", out)
    return out


def selftest(a):
    ok = True
    try:
        print("font:", font_path())
    except FileNotFoundError as e:
        ok = False
        print("FONT MISSING:", e)
    print("cjk font:", cjk_font_path() or "missing (apt-get install fonts-noto-cjk; using vector fallback)")
    filt = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    has_ass = re.search(r"\bass\s+V->V", filt) is not None
    print("ffmpeg:", FFMPEG, "| libass 'ass' filter:", has_ass)
    ok &= has_ass
    print("encoder:", pick_encoder()[1])
    try:
        import edge_tts  # noqa: F401
        print("edge-tts: ok")
    except ImportError:
        print("edge-tts: missing (pip install edge-tts) -- only needed without your own voiceover")
    try:
        import faster_whisper  # noqa: F401
        print("faster-whisper: ok")
    except ImportError:
        print("faster-whisper: missing (optional; improves custom voiceover alignment)")
    print("SELFTEST", "OK" if ok else "FAILED")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("prepare", "finish", "contact", "selftest"))
    ap.add_argument("--project", help="projects/<name>/project.json")
    ap.add_argument("--work", help="Drive folder for this project (inputs + outputs)")
    ap.add_argument("--build", help="fast local build folder")
    ap.add_argument("--name", help="output file prefix (default: project name)")
    a = ap.parse_args()
    {"prepare": prepare, "finish": finish, "contact": contact, "selftest": selftest}[a.cmd](a)


if __name__ == "__main__":
    main()
