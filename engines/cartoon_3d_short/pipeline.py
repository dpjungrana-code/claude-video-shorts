#!/usr/bin/env python3
"""Cartoon 3D short pipeline (Remotion + three.js picture, Python sound): the glue between a project.json, the
custom voiceover on Drive and the Remotion composition.

  prepare   custom_voiceover.* -> 48 kHz mono, -14 LUFS (common.voice) -> faster-whisper + Needleman-Wunsch DP word
            alignment (common.voice / common.align) -> timeline.json: words, lines, shots (cut on spoken words),
            crossfades, flashes, the 不起訴 drop, the sound events.  --estimate: no voice, a text-length estimate (for
            the committed default props only; never rendered as a final).
  fonts     copy Noto Sans Devanagari / CJK / Latin into the Remotion public dir (fonts/*).
  mix       VO + ducked thriller BGM/pulse + 5-location ambience + SFX + 0.35 s dead silence + sub-bass boom
            (engines/blender_3d_stickman/audio_sub_composer.mix, common.music: stereo-safe) -> mix.wav at -14 LUFS.
  qa        contact sheet of one still per shot -> qa_all_shots.png; fails (exit 1) on any blank / solid-colour wall.
  finish    mux the silent Remotion video with mix.wav, verify duration (video == audio == timeline) and loudness.
  selftest  stereo-shape test of every common.music bed and SFX + a 3 s mix (no media needed).

  python engines/cartoon_3d_short/pipeline.py prepare --project projects/dpjung_fukuoka_25d/project.json \\
         --work /content/drive/MyDrive/claude_video_shorts_media/dpjung_fukuoka_case --build /content/fk25d_build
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
ASC_DIR = os.path.join(ROOT, "engines", "blender_3d_stickman")
sys.path.insert(0, ROOT)
sys.path.insert(0, ASC_DIR)

from common import music as MU  # noqa: E402
from common import voice as VO  # noqa: E402
from common.fonts import font_path, cjk_font_path  # noqa: E402
from common.tools import FFMPEG, FFPROBE  # noqa: E402
import audio_sub_composer as ASC  # noqa: E402
import shot_plan as SP  # noqa: E402

SR = ASC.SR
BRAND = ASC.BRAND
LEAD_F = 2                 # picture cuts land 2 frames before the word onset (reference: 0-3 f)
MIN_SHOT_F = 15            # a word-anchored cut closer than this to the previous cut is dropped
DROP_PRE_F = 8             # the stamp shot starts 8 f before the boom (inside the 0.35 s dead silence)
FLASH_HOOK = True
PUNCT = ASC.PUNCT


# ====================================================================== helpers
def bare(s):
    return re.sub(r"[।,!?—.:;\"'“”‘’()…\-]", "", s)


def word_t0(words, li, sub, nth=0):
    hits = [w for w in words if w["s"] == li and bare(w["w"]).startswith(bare(sub))]
    return hits[min(nth, len(hits) - 1)]["t0"] if hits else None


def estimate_voice(lines_sp, lead=0.45, gap=0.3, cps=28.0):
    """No voice: word timings from text length (~28 Devanagari code points/s). Only for the committed default props."""
    words, spans, t = [], [], lead
    for i, toks in enumerate(lines_sp):
        t0 = t
        for w in toks:
            d = 0.07 + len(w) / cps
            words.append(dict(w=w, t0=round(t, 3), t1=round(t + d, 3), s=i))
            t += d + 0.04
            if w[-1:] in PUNCT:
                t += 0.18
        spans.append((round(t0, 3), round(t - 0.04, 3)))
        t += gap
    return words, spans


def write_wav(path, x):
    wavfile.write(path, SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))


# ====================================================================== prepare
def prepare(a):
    P = ASC.load_project(a.project)                 # branding check: "@Dp Jung" only, never the old handle
    fps = int(P.get("fps", 30))
    W, H = (1080, 1920) if P.get("aspect_ratio", "9:16") == "9:16" else (1920, 1080)
    lines = P["lines"]
    drop = P.get("drop_line")
    say_as = (P.get("voice") or {}).get("say_as") or {}
    sp = [ASC.spoken_tokens(ln["text"], say_as) for ln in lines]
    os.makedirs(a.build, exist_ok=True)

    own = None if a.estimate else VO.find_own_voice(a.work)
    own_v = None
    if own:
        print("voice: your recording", own)
        conv = os.path.join(a.build, "own_voice_norm.wav")
        VO.convert_own_voice(own, conv, lufs=-14.0, tp=-1.5)
        timing = ASC._find_timing_sidecar(own)
        v, words_sp, spans = VO.align_own_voice(conv, [" ".join(t[0]) for t in sp], timing=timing,
                                                use_whisper=not a.no_whisper, language="ne")
        own_v = v
    elif a.estimate:
        words_sp, spans = estimate_voice([t[0] for t in sp])
        v = None
        print("voice: ESTIMATE from text length (default props only)")
    else:
        raise SystemExit("VOICE: no custom_voiceover.* in %s -- upload it to the project's Drive folder "
                         "(or use --estimate for the default props)." % a.work)

    vo_end = spans[-1][1]
    tail = float(P.get("tail", 1.5))
    D = max((len(v) / SR) if v is not None else 0.0, vo_end + tail)
    N = int(math.ceil(D * fps - 1e-6))
    D = N / fps
    if v is not None:
        v = np.concatenate([v, np.zeros(max(0, int(round(D * SR)) - len(v)), np.float32)])[:int(round(D * SR))]
        write_wav(os.path.join(a.build, "voice.wav"), v)

    # display words (say-as groups merged back: "November" shows while "नोभेम्बर" is spoken)
    words = []
    for i in range(len(lines)):
        wl = [w for w in words_sp if w["s"] == i]
        if len(wl) == len(sp[i][0]):
            words += ASC.to_display(wl, sp[i][1][:len(wl)], sp[i][2], i)
        else:
            words += wl
    words = [dict(w=w["w"], t0=round(float(w["t0"]), 3), t1=round(float(w["t1"]), 3), s=int(w["s"])) for w in words]

    timed = [dict(ln, t0=round(spans[i][0], 3), t1=round(spans[i][1], 3)) for i, ln in enumerate(lines)]
    td = ASC._compute_drop_time(timed, drop, own_audio=own_v, words_disp=words)
    drop_f = int(round(td * fps)) if td is not None else None

    # ---- shots: line spans (cut 0.12 s before each line's speech), word-anchored cuts inside a line ----
    spans_l = SP.line_spans(timed, D)
    shots, xfade, flash = [], {}, []
    for li, (ln, (sa, sb)) in enumerate(zip(timed, spans_l)):
        fa, fb = (0 if li == 0 else int(round(sa * fps))), (N if li == len(timed) - 1 else int(round(sb * fps)))
        for k, s in enumerate(ln["shots"]):
            at = s.get("at")
            if k == 0:
                f0 = fa
            elif at == "@drop":
                if drop_f is None:
                    continue
                f0 = drop_f - DROP_PRE_F
            else:
                t = word_t0(words, li, at, s.get("nth", 0))
                if t is None:
                    print("note: line %d: word '%s' not found, shot %s dropped" % (li, at, s["key"]))
                    continue
                f0 = int(round(t * fps)) - LEAD_F
            if shots and f0 - shots[-1]["a"] < MIN_SHOT_F and k > 0:
                print("note: line %d: shot %s at f%d too close to the previous cut, dropped" % (li, s["key"], f0))
                continue
            if fb - f0 < MIN_SHOT_F and k > 0:
                print("note: line %d: shot %s would be %d f, dropped" % (li, s["key"], fb - f0))
                continue
            shots.append(dict(key=s["key"], loc=s["loc"], line=li, a=f0, xf=int(s.get("xfade", 0))))
    for i, s in enumerate(shots):
        s["b"] = shots[i + 1]["a"] if i + 1 < len(shots) else N
    shots = [s for s in shots if s["b"] > s["a"]]
    labels = {}
    out_shots = []
    for i, s in enumerate(shots):
        out_shots.append(dict(id=i, key=s["key"], loc=s["loc"], line=s["line"], a=s["a"], b=s["b"],
                              label="L%d %s" % (s["line"], labels.get(s["key"], s["key"]))))
        if s["xf"] and i > 0:
            xfade[str(i)] = s["xf"]
    if P.get("hook_flash", FLASH_HOOK) and len(timed) > 1:
        first_l1 = next((s for s in out_shots if s["line"] == 1), None)
        if first_l1 is not None:
            flash.append(first_l1["a"])
            xfade.pop(str(first_l1["id"]), None)      # the flash covers the cut out of the hook
    if drop_f is not None:
        flash.append(drop_f)

    # ---- sound events (shared rules with the Blender engine: whip on location change, per-line SFX, the drop) ----
    ev_shots = [dict(loc=s["loc"], move="cut", t0=s["a"] / fps, t1=s["b"] / fps) for s in out_shots]
    events = SP.sound_events(timed, ev_shots, D, fps, {}, drop, drop_time=td)

    tl = dict(project=P["name"], brand=P["channel"], fps=fps, frames=N, duration=round(D, 4), width=W, height=H,
              lines=[dict(i=i, text=ln["text"], t0=ln["t0"], t1=ln["t1"],
                          f0=(0 if i == 0 else int(round(spans_l[i][0] * fps))),
                          f1=(N if i == len(timed) - 1 else int(round(spans_l[i][1] * fps)))) for i, ln in enumerate(timed)],
              words=words, shots=out_shots, drop_frame=drop_f, drop_time=td, voice_end=round(vo_end, 3),
              own_voice=bool(own), estimated=bool(a.estimate), flash=flash, xfade=xfade,
              events=[dict(t=round(e["t"], 3), kind=e["kind"], gain=e.get("gain", 0.6)) for e in events])
    path = os.path.join(a.build, "timeline.json")
    json.dump(tl, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.default_out:
        json.dump(tl, open(a.default_out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("default props ->", a.default_out)
    print("timeline: %.2f s, %d frames @ %d fps, %d lines, %d shots (mean %.2f s), %d sound events, drop %s"
          % (D, N, fps, len(lines), len(out_shots), D / max(1, len(out_shots)), len(events),
             ("%.2f s (f%d)" % (td, drop_f)) if td is not None else "-"))
    for s in out_shots:
        print("  f%5d-%5d  %-22s %s" % (s["a"], s["b"], s["key"], s["loc"]))
    return tl


# ====================================================================== fonts
def fonts(a):
    out = os.path.join(a.public, "fonts")
    os.makedirs(out, exist_ok=True)
    picks = {"devanagari-bold.ttf": font_path(), "cjk-bold.otf": cjk_font_path(), "latin-bold.ttf": None}
    for c in ("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", "/usr/share/fonts/opentype/noto/NotoSans-Bold.ttf",
              os.path.expanduser("~/Library/Fonts/NotoSans-Bold.ttf"), "/Library/Fonts/NotoSans-Bold.ttf"):
        if os.path.exists(c):
            picks["latin-bold.ttf"] = c
            break
    for name, src in picks.items():
        dst = os.path.join(out, name)
        if not src or not os.path.exists(src) or src.lower().endswith(".ttc"):
            # browsers cannot load font collections via FontFace: the system font (fontconfig) is used instead
            print("fonts: %-20s -> system fallback (%s)" % (name, src or "not found"))
            if os.path.exists(dst):
                os.remove(dst)
            continue
        shutil.copyfile(src, dst)
        print("fonts: %-20s <- %s" % (name, src))


# ====================================================================== mix
def _asc_timeline(tl, P):
    """our timeline.json -> the dict audio_sub_composer.mix expects"""
    return dict(project=P, duration=tl["duration"], lines=tl["lines"], drop_time=tl["drop_time"], events=tl["events"],
                shots=[dict(loc=s["loc"], t0=s["a"] / tl["fps"], t1=s["b"] / tl["fps"]) for s in tl["shots"]],
                own_voice=tl["own_voice"])


def mix(a):
    tl = json.load(open(os.path.join(a.build, "timeline.json"), encoding="utf-8"))
    if tl.get("estimated"):
        raise SystemExit("MIX: this timeline is an estimate (no voice) -- run prepare with the custom voiceover first.")
    P = ASC.load_project(a.project)
    out = ASC.mix(_asc_timeline(tl, P), a.build)
    print("mix ->", out)
    return out


# ====================================================================== qa
def _blank_stats(img):
    """-> (luma std, edge density, dominant colour share) on the picture area (subtitle band + watermark masked)"""
    x = np.asarray(img.convert("RGB"), np.float32) / 255.0
    h, w, _ = x.shape
    keep = np.ones((h, w), bool)
    keep[int(0.60 * h):int(0.86 * h), :] = False          # subtitle band
    keep[int(0.93 * h):, int(0.55 * w):] = False           # watermark corner
    y = 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]
    std = float(y[keep].std())
    gx, gy = np.abs(np.diff(y, axis=1)), np.abs(np.diff(y, axis=0))
    e = np.zeros_like(y)
    e[:, :-1] += gx
    e[:-1, :] += gy
    edges = float((e[keep] > 0.06).mean())
    q = (x[keep] * 15).astype(np.int32)
    codes = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    dom = float(np.bincount(codes).max() / len(codes))
    return std, edges, dom


def is_blank(stats):
    std, edges, dom = stats
    return std < 0.045 or edges < 0.006 or dom > 0.55


def qa(a):
    from PIL import Image, ImageDraw, ImageFont
    tl = json.load(open(os.path.join(a.build, "timeline.json"), encoding="utf-8"))
    files = sorted(f for f in os.listdir(a.stills) if f.lower().endswith((".png", ".jpg", ".jpeg")))
    if not files:
        raise SystemExit("QA: no stills in %s" % a.stills)
    meta = {}
    mp = os.path.join(a.stills, "stills.json")
    if os.path.exists(mp):
        meta = {m["file"]: m for m in json.load(open(mp, encoding="utf-8"))}
    cols = a.cols
    tw = a.thumb
    first = Image.open(os.path.join(a.stills, files[0]))
    th = int(round(tw * first.height / first.width))
    pad, cap = 10, 44
    rows = int(math.ceil(len(files) / cols))
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + cap + pad) + pad + 60), (18, 16, 24))
    d = ImageDraw.Draw(sheet)
    try:
        fnt = ImageFont.truetype(a.font or "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 17)
    except OSError:
        fnt = ImageFont.load_default()
    bad = []
    for i, f in enumerate(files):
        im = Image.open(os.path.join(a.stills, f)).convert("RGB")
        st = _blank_stats(im)
        blank = is_blank(st)
        m = meta.get(f, {})
        label = "%s  f%s" % (m.get("label", f), m.get("frame", "?"))
        if blank:
            bad.append((f, label, st))
        r, c = divmod(i, cols)
        x0, y0 = pad + c * (tw + pad), 60 + pad + r * (th + cap + pad)
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x0, y0))
        if blank:
            d.rectangle([x0, y0, x0 + tw - 1, y0 + th - 1], outline=(255, 40, 40), width=6)
        d.text((x0 + 2, y0 + th + 3), label[:34], fill=(255, 90, 90) if blank else (235, 235, 235), font=fnt)
        d.text((x0 + 2, y0 + th + 22), "std %.3f edge %.3f dom %.2f" % st, fill=(150, 150, 170), font=fnt)
    title = "%s  |  %d shots  |  %.1f s  |  blank walls: %d" % (tl["project"], len(files), tl["duration"], len(bad))
    d.text((pad, 18), title, fill=(255, 226, 26), font=fnt)
    sheet.save(a.out)
    print("QA sheet ->", a.out)
    for f, label, st in bad:
        print("  BLANK/SOLID: %s (%s) std %.3f edge %.3f dom %.2f" % (f, label, *st))
    if bad:
        raise SystemExit("QA: %d blank / solid-colour shots -- fix the cameras before the FULL render." % len(bad))
    print("QA: zero blank / solid-colour walls in %d shots" % len(files))


# ====================================================================== finish
def _probe_dur(path, stream):
    out = subprocess.run([FFPROBE, "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip().splitlines()
    return float(out[0]) if out and out[0] not in ("", "N/A") else None


def finish(a):
    tl = json.load(open(os.path.join(a.build, "timeline.json"), encoding="utf-8"))
    mixw = os.path.join(a.build, "mix.wav")
    if not os.path.exists(mixw):
        raise SystemExit("FINISH: no mix.wav in %s -- run mix first" % a.build)
    D = tl["duration"]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tmp = a.out + ".tmp.mp4"
    if a.upscale:
        # FAST_MODE: rendered at 720x1280 -> 1080x1920 with lanczos (NVENC on the GPU when ffmpeg has it)
        w, h = (int(v) for v in a.upscale.lower().split("x"))
        venc = ASC.pick_encoder() + ["-pix_fmt", "yuv420p", "-vf", "scale=%d:%d:flags=lanczos" % (w, h)]
        print("finish: upscaling to %dx%d (lanczos, %s)" % (w, h, venc[1]))
    else:
        venc = ["-c:v", "copy"]
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", a.video, "-i", mixw, "-map", "0:v:0", "-map", "1:a:0"] + venc +
                   ["-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-t", "%.4f" % D, "-movflags", "+faststart", tmp],
                   check=True)
    os.replace(tmp, a.out)
    vd, ad = _probe_dur(a.out, "v:0"), _probe_dur(a.out, "a:0")
    print("final: %s  video %.3f s  audio %.3f s  timeline %.3f s" % (a.out, vd or -1, ad or -1, D))
    if vd is None or ad is None or abs(vd - D) > 0.07 or abs(ad - D) > 0.05:
        raise SystemExit("FINISH: duration mismatch (video %s / audio %s / timeline %.3f)" % (vd, ad, D))
    st = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", a.out, "-af", "ebur128=peak=true", "-f", "null", "-"],
                        capture_output=True, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", st)
    if m:
        print("loudness: %s LUFS integrated" % m[-1])


# ====================================================================== selftest
def selftest(a):
    D, n = 3.0, int(3.0 * SR)
    bad = []
    for k in ("city", "city_day", "room", "interrogation", "callcenter", "stage"):
        y = MU.ambience(k, D, seed=1)
        if y.ndim != 2 or y.shape[1] != 2 or y.shape[0] < n - 2:
            bad.append("ambience %s %s" % (k, y.shape))
    for g in ("suspense_thriller",):
        y = MU.music_bed(g, D, seed=1)
        if y.ndim != 2 or y.shape[1] != 2:
            bad.append("music_bed %s %s" % (g, y.shape))
    y = MU.pulse_bed(D, t0=0.2, t1=2.0, t_end=2.0, seed=1)
    if y.ndim != 2 or y.shape[1] != 2:
        bad.append("pulse_bed %s" % (y.shape,))
    kinds = ["whip", "cam_whoosh", "riser", "boom", "subdrop", "bass_drop", "stamp_slam", "siren_jp", "stinger",
             "door_knock", "heartbeat", "knife_shing", "sweat_sting", "check", "car_engine", "door_slam",
             "gavel_slam", "paper_flip", "bell_chime", "pen_write", "resolve_chord", "footstep"]
    for k in kinds:
        y = MU.sfx(k, seed=3)
        if y.ndim != 2 or y.shape[1] != 2:
            bad.append("sfx %s %s" % (k, y.shape))
    print("selftest: %d ambience beds, music_bed, pulse_bed, %d sfx kinds checked" % (6, len(kinds)))
    if bad:
        raise SystemExit("selftest FAILED (not (n, 2) stereo):\n  " + "\n  ".join(bad))
    print("selftest: every bed and SFX is (n, 2) stereo -- no mono/stereo broadcast bugs")


# ====================================================================== cli
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--project", required=True)
    p.add_argument("--work", default="", help="Drive folder with custom_voiceover.*")
    p.add_argument("--build", required=True)
    p.add_argument("--estimate", action="store_true", help="no voice: text-length timings (default props only)")
    p.add_argument("--no-whisper", action="store_true")
    p.add_argument("--default-out", default="", help="also write the timeline here (committed default props)")
    p = sub.add_parser("fonts")
    p.add_argument("--public", required=True)
    p = sub.add_parser("mix")
    p.add_argument("--project", required=True)
    p.add_argument("--build", required=True)
    p = sub.add_parser("qa")
    p.add_argument("--build", required=True)
    p.add_argument("--stills", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--cols", type=int, default=6)
    p.add_argument("--thumb", type=int, default=300)
    p.add_argument("--font", default="")
    p = sub.add_parser("finish")
    p.add_argument("--build", required=True)
    p.add_argument("--video", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--upscale", default="", help="e.g. 1080x1920: lanczos upscale of a FAST_MODE render")
    sub.add_parser("selftest")
    a = ap.parse_args()
    {"prepare": prepare, "fonts": fonts, "mix": mix, "qa": qa, "finish": finish, "selftest": selftest}[a.cmd](a)


if __name__ == "__main__":
    main()
