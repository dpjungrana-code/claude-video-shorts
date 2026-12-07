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
from common.fonts import FAMILY, font_path  # noqa: E402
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
    if BRAND not in P["lines"][-1]["text"]:
        raise SystemExit('BRANDING: the closing CTA (last line) must contain "%s".' % BRAND)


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
    """Per-frame viseme names ('' = mouth at rest) from spoken words + the voice envelope."""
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
            if e < 0.07:
                vis = ""
            elif vis == "AA" and e < 0.45:
                vis = "A"
            out[f] = vis
    return out


# ====================================================================== prepare
def find_voiceover(work):
    if not work or not os.path.isdir(work):
        return None
    for f in sorted(os.listdir(work)):
        if re.fullmatch(r"voiceover\.(wav|m4a|mp3|aac|flac)", f, re.I):
            return os.path.join(work, f)
    return None


def prepare(a):
    P = load_project(a.project)
    os.makedirs(a.build, exist_ok=True)
    fps = int(P.get("fps", 30))
    vcfg = P.get("voice") or {}
    say_as = vcfg.get("say_as") or {}
    lines = P["lines"]
    drop = P.get("drop_line")
    sp = [spoken_tokens(ln["text"], say_as) for ln in lines]
    own = find_voiceover(a.work)
    words_sp, spans = [], []
    if own:
        print("voice: your recording", own)
        v, ws, spans = VO.align_audio(own, [" ".join(t[0]) for t in sp])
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
            vi, ws = VO.tts_sentence(" ".join(sp[i][0]), voice, rate)
            parts.append(vi.astype(np.float32))
            words_sp += [dict(w=w, t0=t + x0, t1=t + x1, s=i) for w, x0, x1 in ws]
            spans.append((t, t + len(vi) / SR))
            t += len(vi) / SR
        v = np.concatenate(parts)
        print("voice: edge-tts %s %s" % (vcfg.get("name", "ne-NP-SagarNeural"), vcfg.get("rate", "+12%")))
    dmin, dmax = (P.get("duration") or {}).get("min", 60.0), (P.get("duration") or {}).get("max", 62.0)
    vo_end = spans[-1][1]
    D = max(dmin, vo_end + float(P.get("tail", 1.2)), len(v) / SR if own else 0.0)
    if D > dmax + 1e-6:
        raise SystemExit("DURATION: the voice runs %.1f s (+ tail) > %.0f s.  Raise voice.rate (now %s) or trim the "
                         "script." % (vo_end, dmax, vcfg.get("rate", "+12%")))
    N = int(round(D * fps))
    D = N / fps
    v = np.concatenate([v, np.zeros(max(0, int(D * SR) - len(v)), np.float32)])[:int(D * SR)]
    wavfile.write(os.path.join(a.build, "voice.wav"), SR, (np.clip(v, -1, 1) * 32767).astype(np.int16))

    # display words (say-as groups merged back), per line timing
    words_disp = []
    for i in range(len(lines)):
        wl = [w for w in words_sp if w["s"] == i]
        if own:
            words_disp += wl
        else:
            words_disp += to_display(wl, sp[i][1][:len(wl)], sp[i][2], i)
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
    events = SP.sound_events(timed, shots, D, fps, spawn, drop)
    vis = visemes_per_frame(words_sp, v, N, fps)
    tl = dict(project=P, fps=fps, frames=N, duration=D, lines=timed, shots=shots, events=events, visemes=vis,
              words=words_disp, drop_frame=SP.t2f(timed[drop]["t0"], fps) if drop else None,
              drop_time=timed[drop]["t0"] if drop else None, voice_end=vo_end, own_voice=bool(own))
    json.dump(tl, open(os.path.join(a.build, "timeline.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    W, H = (1920, 1080) if P.get("aspect_ratio") == "16:9" else (1080, 1920)
    write_ass(os.path.join(a.build, "subs.ass"), words_disp, D, W, H, vo_end)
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


def write_ass(path, words, D, W, H, vo_end):
    vert = H > W
    size, mv, wm, mr, mb = (96, 560, 54, 36, 44) if vert else (66, 96, 40, 32, 28)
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
Style: WM,%s,%d,&H20FFFFFF,&H000000FF,%s,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,3,0,%d,%d,1
Style: CTA,%s,%d,%s,%s,%s,&H90000000,-1,0,0,0,100,100,0,0,1,%d,%d,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (W, H, FAMILY, size, white, yellow, ink, 8 if vert else 6, 3, mv, FAMILY, wm, ink, mr, mb,
       FAMILY, int(size * 1.1), white, yellow, ink, 9, 3)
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
    if D - vo_end > 0.8:                                                  # end card in the tail
        ev.append("Dialogue: 2,%s,%s,CTA,,0,0,0,,{\\fad(200,0)\\c%s}%s{\\c%s}\\Nलाई फलो गर्नुहोस्"
                  % (_ass_t(vo_end + 0.15), _ass_t(D), yellow, BRAND, white))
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


def mix(tl, build):
    D = tl["duration"]
    n = int(D * SR)
    vo = _read_mono(os.path.join(build, "voice.wav"))[:n]
    vo = np.concatenate([vo, np.zeros(n - len(vo), np.float32)])
    act = VO._voiced(vo)                                                  # 10 ms frames
    rms = np.sqrt((vo[:len(act) * 480].reshape(-1, 480) ** 2).mean(1))
    vo_rms = rms[act].mean() if act.any() else 0.1
    vo = vo * (0.12 / (vo_rms + 1e-9))                                    # track 1: VO at ~-18 dBFS RMS
    speech = np.repeat(act.astype(np.float32), 480)
    speech = np.concatenate([speech, np.zeros(max(0, n - len(speech)), np.float32)])[:n]
    genre = tl["project"].get("genre", "suspense_thriller")
    bgm = MU.music_bed(genre, D, seed=4)[:n] * 0.34                       # track 2: BGM (RMS ~0.085 un-ducked)
    duck_db = np.where(speech > 0.5, -13.0, -4.0)
    duck = _smooth_gain(10 ** (duck_db / 20.0))
    bus = np.zeros((n, 2), np.float32)                                    # track 3: SFX / foley / whooshes
    for k, e in enumerate(tl["events"]):
        if e["kind"] in ("boom", "subdrop", "riser"):
            continue
        AU.place(bus, MU.sfx(e["kind"], seed=k), e["t"], 0.55 * e.get("gain", 0.6))
    drop = np.zeros((n, 2), np.float32)                                   # track 4: the drop
    g_bgm = np.ones(n, np.float32)
    g_sfx = np.ones(n, np.float32)
    td = tl.get("drop_time")
    if td:
        for k, e in enumerate(tl["events"]):
            if e["kind"] in ("boom", "subdrop", "riser"):
                AU.place(drop, MU.sfx(e["kind"], seed=k), e["t"], 0.8 * e.get("gain", 0.6))
        h0, h1 = int((td - 0.3) * SR), int(td * SR)                       # the 0.3 s hole before the boom
        r = int(0.008 * SR)
        for g in (g_bgm, g_sfx):
            g[h0 - r:h0] = np.linspace(1, 0, r)
            g[h0:h1] = 0.0
        back = g_bgm[h1:h1 + int(1.5 * SR)]                               # BGM swells back in after the boom
        g_bgm[h1:h1 + len(back)] = np.linspace(0, 1, len(back)) ** 2
        drop[h0:h1] = 0.0
    out = vo[:, None] + bgm * (duck * g_bgm)[:, None] + bus * g_sfx[:, None] + drop
    if td:
        out[h0:h1] = 0.0                                                  # silence, whatever the voice does
    out = out / max(1.0, np.abs(out).max() / 0.95)
    raw = os.path.join(build, "mix_raw.wav")
    wavfile.write(raw, SR, (out * 32767).astype(np.int16))
    final = os.path.join(build, "mix.wav")
    L, TP = MU.master(raw, final, target=-14.0, tp=-1.0)
    if td:                                                                # mastering must not refill the hole
        sr, m = wavfile.read(final)
        m[int((td - 0.3) * SR):int(td * SR)] = 0
        wavfile.write(final, sr, m)
    print("mix: %.1f LUFS, %.1f dBTP  (VO | ducked %s BGM | %d SFX | drop at %s)"
          % (L, TP, genre, len(tl["events"]), ("%.2f s" % td) if td else "-"))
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
