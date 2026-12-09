#!/usr/bin/env python3
"""Cartoon 3D short pipeline (Remotion + three.js picture, Python sound): the glue between a project.json, the
custom voiceover on Drive and the Remotion composition.

  prepare   custom_voiceover.* -> 48 kHz mono, -14 LUFS (common.voice) -> faster-whisper + Needleman-Wunsch DP word
            alignment (common.voice / common.align) + end-drift repair (VAD) -> timeline.json: words (+ caption
            highlights), lines, scenes / shots (cut on spoken words; a line without `shots` continues the running
            scene), crossfades, flashes, the 不起訴 drop, motion-graphics cues (gfx), the sound events. The video
            ends `tail` s after the LAST VOICED FRAME (trailing silence in the file is dropped).
            --estimate: no voice, a text-length estimate (default props only; --estimate-total scales it).
  cast      optional AI emotion sheets (3x2: laugh cry angry / shocked thinking talk) from the Drive cast folder:
            png / jpg / jpeg / webp (any case) -> outer-border flood-fill background removal (JPEG tolerance
            min(RGB) > 235, 1 px soft feathered edge; white eyes / shirts / gloves inside the outline stay opaque)
            -> <name>.png in each --dst (project cast/ + Remotion public/cast/). No files: nothing to do.
  fonts     copy Noto Sans Devanagari (Bold + Black) / CJK / Latin (Bold + Black) into the Remotion public dir.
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
import glob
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


def mark_highlights(words, lines):
    """caption highlight per word from project.json lines[i].hl = {"y": [...], "r": [...]} (word prefixes)"""
    for i, ln in enumerate(lines):
        hl = ln.get("hl") or {}
        for col in ("r", "y"):
            for sub in hl.get(col, []):
                for w in words:
                    if w["s"] == i and "hl" not in w and bare(w["w"]) and bare(w["w"]).startswith(bare(sub)):
                        w["hl"] = col
    return words


def resolve_gfx(lines, words, spans_l, drop_t):
    """motion-graphics cues: lines[i].gfx = [{kind, at: word | seconds after the line span start | "@drop", ...}]"""
    out = []
    for i, ln in enumerate(lines):
        for g in ln.get("gfx") or []:
            at = g.get("at", 0.0)
            if at == "@drop":
                t = drop_t
            elif isinstance(at, str):
                t = word_t0(words, i, at, g.get("nth", 0))
            else:
                t = spans_l[i][0] + float(at)
            if t is None:
                print("note: line %d: gfx %s at '%s' not found, skipped" % (i, g.get("kind"), at))
                continue
            e = {k: v for k, v in g.items() if k not in ("at", "nth")}
            e["t"] = round(float(t) + float(g.get("offset", 0.0)), 3)
            e.pop("offset", None)
            out.append(e)
    return sorted(out, key=lambda e: e["t"])


def repair_drift(words, spans, m, n_lines):
    """End drift fix: Whisper often loses the last seconds of a Nepali read (hallucinated / unmatched tail words get
    spread to the end of its LAST word, often far into trailing silence). Clamp everything to the last voiced 10 ms
    frame, and re-spread a line's words over its voiced frames (by character length) when the aligned words look
    implausible (a word > 1.6 s, or a line whose words sit > 0.5 s away from the voiced-frame spread)."""
    on = np.flatnonzero(m)
    if not len(on):
        return words, spans, 0
    last = (on[-1] + 1) * 0.01
    spans = [(min(a, last - 0.1), min(b, last)) for a, b in spans]
    fixed = 0
    for li in range(n_lines):
        ws = [w for w in words if w["s"] == li]
        if not ws:
            continue
        a, b = spans[li]
        b = max(b, a + 0.08)
        fr = VO._spread([w["w"] for w in ws], a * 100, b * 100, m) * 0.01
        dev = max(abs(w["t0"] - fr[k]) for k, w in enumerate(ws))
        long_w = max(w["t1"] - w["t0"] for w in ws)
        if dev > 0.5 or long_w > 1.6 or ws[-1]["t1"] > last + 0.02:
            for k, w in enumerate(ws):
                w["t0"], w["t1"] = round(float(fr[k]), 3), round(float(max(fr[k] + 0.04, fr[k + 1] - 0.02)), 3)
            fixed += 1
        for w in ws:
            w["t0"], w["t1"] = min(w["t0"], last - 0.04), min(w["t1"], last)
    return words, spans, fixed


def _lis(vals):
    """indices of a longest strictly increasing subsequence of vals (monotone anchors)"""
    import bisect
    tails, tidx, prev = [], [], [-1] * len(vals)
    for i, v in enumerate(vals):
        k = bisect.bisect_left(tails, v)
        if k == len(tails):
            tails.append(v)
            tidx.append(i)
        else:
            tails[k], tidx[k] = v, i
        prev[i] = tidx[k - 1] if k else -1
    out, i = [], tidx[-1] if tidx else -1
    while i >= 0:
        out.append(i)
        i = prev[i]
    return out[::-1]


def anchor_words(words, m, min_conf=0.6, tol=1.1):
    """Caption timing = the voice, word by word (fixes captions lagging the voice near the end).
    1. ANCHORS: words Whisper actually heard (DP match similarity >= min_conf) keep Whisper's own start time.
    2. The kept anchors are the best monotone CHAIN (DP over all anchors, first / last voiced frame as fixed ends) in
       which every gap between consecutive anchors takes about the voiced time its characters need at the narrator's
       mean rate (chars per voiced second, +-45 % / +-0.6 s): a run of false matches seconds late (a repeated word, a
       Whisper drift near the end, a hallucinated tail) cannot fit before the voice ends and is dropped as a whole.
    3. Every other word is re-spread by character length over the VOICED 10 ms frames between its anchors (pauses
       are skipped, never stretched across); words after the last anchor end on the last voiced frame, never in
       trailing silence or on a hallucinated Whisper tail.
    4. A word never runs over a pause: its end is cut at the first >= 0.2 s silence, and an onset in silence moves to
       the next voiced frame (<= 0.25 s).
    Returns (words, n_anchors, n_rejected)."""
    on = np.flatnonzero(m)
    if not len(on) or not words:
        return words, 0, 0
    first, last = on[0] * 0.01, (on[-1] + 1) * 0.01
    cv = np.concatenate([[0], np.cumsum(m)]).astype(float) * 0.01      # voiced seconds before 10 ms frame i
    V = lambda t: cv[int(np.clip(round(t * 100), 0, len(m)))]          # noqa: E731
    chars = np.array([max(1, len(VO.norm(w["w"]))) for w in words], float)
    cum = np.concatenate([[0], np.cumsum(chars)])
    cand = [i for i, w in enumerate(words) if w.get("c", 0) >= min_conf and first - 0.1 <= w["t0"] < last]
    # the narrator's mean rate (chars per VOICED second); a chain of anchors is plausible when every gap between two
    # consecutive anchors (and the first / last voiced frame) takes about the voiced time its characters need
    R = cum[-1] / max(0.5, V(last) - V(first))
    C = [0.0] + [cum[i] for i in cand] + [cum[-1]]
    T = [first] + [words[i]["t0"] for i in cand] + [last]
    P = [V(t) for t in T]
    Wt = [0.0] + [words[i].get("c", 0) for i in cand] + [0.0]

    def ok(i, j):
        if T[j] <= T[i] and j != len(T) - 1:
            return False
        exp, dv = (C[j] - C[i]) / R, P[j] - P[i]
        return abs(dv - exp) <= max(tol * 0.55, 0.45 * exp)
    best, back = [-1e9] * len(T), [-1] * len(T)
    best[0] = 0.0
    for j in range(1, len(T)):
        for i in range(j):
            if best[i] > -1e8 and best[i] + Wt[j] > best[j] and ok(i, j):
                best[j], back[j] = best[i] + Wt[j], i
    chain, j = [], len(T) - 1
    if best[j] > -1e8:
        while j > 0:
            j = back[j]
            if j > 0:
                chain.append(cand[j - 1])
    keep = sorted(chain)
    rejected = len(cand) - len(keep)
    bounds = [(-1, first)] + [(i, words[i]["t0"]) for i in keep] + [(len(words), last)]
    for (ia, ta), (ib, tb) in zip(bounds[:-1], bounds[1:]):
        run = list(range(ia + 1, ib))
        if not run:
            continue
        a = ta if ia < 0 else min(max(words[ia]["t0"] + 0.06, words[ia]["t1"]), tb)
        if ia >= 0:                                                    # the anchor's own end, cut at a pause
            j0, j1 = int(words[ia]["t0"] * 100), int(a * 100)
            sil = np.flatnonzero(~m[j0:j1]) if j1 > j0 else []
            a = words[ia]["t0"] + 0.06 if len(sil) and len(sil) > 20 else a
        b = max(a + 0.05 * len(run), tb)
        # a run across line breaks: lines are separated by the narrator's pauses -> cut the voiced stretch at the
        # longest pauses (one per line break) and spread each line's words inside its own section
        groups = [[run[0]]]
        for k in run[1:]:
            (groups[-1].append(k) if words[k]["s"] == words[groups[-1][-1]]["s"] else groups.append([k]))
        # slots in time order: [the left anchor's line] + the run's lines + [the right anchor's line], one pause per
        # line change between consecutive slots (the anchors' own lines keep their side of the pause)
        pre = ia >= 0 and words[ia]["s"] != words[run[0]]["s"]
        post = ib < len(words) and words[ib]["s"] != words[run[-1]]["s"]
        nslot = len(groups) + int(pre) + int(post)
        secs = None
        if nslot > 1:
            j0, j1 = int(a * 100), int(b * 100)
            sil, runs, st = ~m[j0:j1], [], None
            for q in range(len(sil) + 1):
                if q < len(sil) and sil[q]:
                    st = q if st is None else st
                elif st is not None:
                    if q - st >= 12:
                        runs.append((q - st, j0 + st, j0 + q))
                    st = None
            runs = sorted(sorted(runs, reverse=True)[:nslot - 1], key=lambda r: r[1])
            if len(runs) == nslot - 1:
                edges = [a] + [x for r in runs for x in (r[1] * 0.01, r[2] * 0.01)] + [b]
                pieces = [(edges[2 * i], edges[2 * i + 1]) for i in range(nslot)]
                secs = pieces[int(pre):int(pre) + len(groups)]
        for gi, grp in enumerate(groups if secs else [run]):
            sa, sb = secs[gi] if secs else (a, b)
            sb = max(sb, sa + 0.05 * len(grp))
            fr = VO._spread([words[k]["w"] for k in grp], sa * 100, sb * 100, m) * 0.01
            for n, k in enumerate(grp):
                words[k]["t0"], words[k]["t1"] = round(float(fr[n]), 3), round(float(max(fr[n] + 0.04, fr[n + 1] - 0.02)), 3)
    for n, w in enumerate(words):
        f0 = int(w["t0"] * 100)
        if 0 <= f0 < len(m) and not m[f0]:                            # onset in silence -> the next voiced frame
            nxt = np.flatnonzero(m[f0:f0 + 26])
            if len(nxt):
                w["t0"] = round((f0 + nxt[0]) * 0.01, 3)
        nx0 = words[n + 1]["t0"] if n + 1 < len(words) else last
        t1 = min(w["t1"], max(w["t0"] + 0.04, nx0))
        j0, j1 = int(w["t0"] * 100), int(t1 * 100)
        if j1 > j0 + 20:                                               # never run a word across a >= 0.2 s pause
            gap = np.convolve(~m[j0:j1], np.ones(20), "valid")
            hit = np.flatnonzero(gap >= 20)
            if len(hit):
                t1 = max(w["t0"] + 0.06, (j0 + hit[0]) * 0.01)
        w["t1"] = round(min(t1, last), 3)
        w["t0"] = round(min(w["t0"], last - 0.04), 3)
    return words, len(keep), rejected


def lip_envelope(v, fps, n):
    """per-frame (fps) lip-sync loudness 0..1 from the voice: RMS over a 1.5-frame window in dB, normalised between
    the 8th and 97th percentile of voiced frames, gated by the VAD, fast attack / soft release (mouths close on pauses)"""
    hop = SR / float(fps)
    m = VO._voiced(v)
    x = np.zeros(n)
    for f in range(n):
        a, b = int(max(0, (f - 0.25) * hop)), int(min(len(v), (f + 1.25) * hop))
        if b > a:
            x[f] = float(np.sqrt(np.mean(np.square(v[a:b], dtype=np.float64))))
    db = 20 * np.log10(x + 1e-6)
    vf = np.array([bool(m[min(len(m) - 1, int(f / fps * 100))]) if len(m) else False for f in range(n)])
    if vf.sum() < 5:
        return [0.0] * n
    lo, hi = np.percentile(db[vf], 8), np.percentile(db[vf], 97)
    y = np.clip((db - lo) / max(1e-3, hi - lo), 0, 1) * np.where(vf, 1.0, 0.25)
    out, prev = np.zeros(n), 0.0
    for f in range(n):
        prev = y[f] if y[f] >= prev else max(y[f], prev * 0.55)
        out[f] = prev if prev >= 0.06 else 0.0
    return [round(float(q), 2) for q in out]


def lip_from_words(words, fps, n):
    """no voice (--estimate): a syllable-rate envelope from the word timings, same shape as lip_envelope"""
    out = [0.0] * n
    for w in words:
        k = max(1, int(round(len(bare(w["w"])) / 2.6)))
        for f in range(max(0, int(w["t0"] * fps)), min(n, int(math.ceil(w["t1"] * fps)))):
            u = (f / fps - w["t0"]) / max(0.05, w["t1"] - w["t0"])
            out[f] = round(0.3 + 0.65 * abs(math.sin(math.pi * k * u)), 2)
    return out


def scale_estimate(words, spans, total, tail, lead=0.45):
    """--estimate-total: stretch the text-length estimate so the voice ends `tail` s before `total` (the real
    voiceover's length), so the committed default props move like the final film"""
    end = spans[-1][1]
    k = max(0.2, (total - tail - lead) / max(0.1, end - lead))
    f = lambda t: round(lead + (t - lead) * k, 3)  # noqa: E731
    for w in words:
        w["t0"], w["t1"] = f(w["t0"]), f(w["t1"])
    return words, [(f(a), f(b)) for a, b in spans]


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
        if a.estimate_total:
            words_sp, spans = scale_estimate(words_sp, spans, a.estimate_total, float(P.get("tail", 1.5)))
        v = None
        print("voice: ESTIMATE from text length (default props only%s)"
              % (", scaled to %.1f s" % a.estimate_total if a.estimate_total else ""))
    else:
        raise SystemExit("VOICE: no custom_voiceover.* in %s -- upload it to the project's Drive folder "
                         "(or use --estimate for the default props)." % a.work)

    if v is not None and any("c" in w for w in words_sp):
        words_sp, n_anc, n_rej = anchor_words(words_sp, VO._voiced(v))
        print("captions: %d Whisper word anchors kept, %d false / drifting anchors dropped; every other word re-spread "
              "over the voiced frames between anchors (no caption lag, no stretching across pauses)" % (n_anc, n_rej))
        spans = [(min(w["t0"] for w in words_sp if w["s"] == i), max(w["t1"] for w in words_sp if w["s"] == i))
                 if any(w["s"] == i for w in words_sp) else spans[i] for i in range(len(sp))]
    if v is not None:
        words_sp, spans, nfix = repair_drift(words_sp, spans, VO._voiced(v), len(sp))
        if nfix:
            print("voice alignment: %d line(s) re-spread over their voiced frames (end-drift repair)" % nfix)
        on = np.flatnonzero(VO._voiced(v))
        last_voiced = (on[-1] + 1) * 0.01 if len(on) else spans[-1][1]
        if len(v) / SR - last_voiced > 1.0:
            print("voice: %.1f s of trailing silence after the last word dropped" % (len(v) / SR - last_voiced))
    vo_end = spans[-1][1] if v is None else max(spans[-1][1], last_voiced)
    tail = float(P.get("tail", 1.5))
    # the video ends `tail` s after the voice (the CTA finale), never on the file's trailing silence: no dragging end
    D = vo_end + tail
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
    words = mark_highlights(words, lines)

    timed = [dict(ln, t0=round(spans[i][0], 3), t1=round(spans[i][1], 3)) for i, ln in enumerate(lines)]
    td = ASC._compute_drop_time(timed, drop, own_audio=own_v, words_disp=words)
    drop_f = int(round(td * fps)) if td is not None else None

    # ---- shots: line spans (cut 0.12 s before each line's speech), word-anchored cuts inside a line ----
    spans_l = SP.line_spans(timed, D)
    shots, xfade, flash = [], {}, []
    for li, (ln, (sa, sb)) in enumerate(zip(timed, spans_l)):
        fa, fb = (0 if li == 0 else int(round(sa * fps))), (N if li == len(timed) - 1 else int(round(sb * fps)))
        for k, s in enumerate(ln.get("shots") or []):          # no shots: the running scene continues
            at = s.get("at")
            if k == 0 and not at:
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
            if shots and f0 - shots[-1]["a"] < MIN_SHOT_F and (k > 0 or at):
                print("note: line %d: shot %s at f%d too close to the previous cut, dropped" % (li, s["key"], f0))
                continue
            if fb - f0 < MIN_SHOT_F and (k > 0 or at):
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

    gfx = resolve_gfx(timed, words, spans_l, td)

    # ---- lip-sync: per-frame voice loudness (the rig's mouths), also saved as build/lipsync.json ----
    lip = lip_envelope(v, fps, N) if v is not None else lip_from_words(words, fps, N)
    json.dump(dict(fps=fps, frames=N, source="voice RMS" if v is not None else "word estimate", lip=lip),
              open(os.path.join(a.build, "lipsync.json"), "w"), separators=(",", ":"))
    print("lipsync: %d frames (%s), %.0f %% open" % (N, "voice RMS" if v is not None else "word estimate",
                                                      100.0 * sum(1 for q in lip if q > 0.1) / max(1, N)))

    # ---- sound events (shared rules with the Blender engine: whip on location change, per-line SFX, the drop) ----
    ev_shots = [dict(loc=s["loc"], move="cut", t0=s["a"] / fps, t1=s["b"] / fps) for s in out_shots]
    events = SP.sound_events(timed, ev_shots, D, fps, {}, drop, drop_time=td)

    tl = dict(project=P["name"], brand=P["channel"], fps=fps, frames=N, duration=round(D, 4), width=W, height=H,
              lines=[dict(i=i, text=ln["text"], t0=ln["t0"], t1=ln["t1"],
                          f0=(0 if i == 0 else int(round(spans_l[i][0] * fps))),
                          f1=(N if i == len(timed) - 1 else int(round(spans_l[i][1] * fps)))) for i, ln in enumerate(timed)],
              words=words, shots=out_shots, drop_frame=drop_f, drop_time=td, voice_end=round(vo_end, 3),
              own_voice=bool(own), estimated=bool(a.estimate), flash=flash, xfade=xfade, gfx=gfx,
              lip=lip, staticCast=bool(P.get("static_cast_sheets", False)),
              **({"scenes": P["scenes"]} if P.get("scenes") else {}),
              qaEvery=float(P.get("qa_every", 3.2)),
              events=[dict(t=round(e["t"], 3), kind=e["kind"], gain=e.get("gain", 0.6)) for e in events])
    path = os.path.join(a.build, "timeline.json")
    json.dump(tl, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.default_out:
        json.dump(tl, open(a.default_out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("default props ->", a.default_out)
    print("timeline: %.2f s, %d frames @ %d fps, %d lines, %d scene shots (mean %.2f s), %d sound events, %d gfx, drop %s"
          % (D, N, fps, len(lines), len(out_shots), D / max(1, len(out_shots)), len(events), len(gfx),
             ("%.2f s (f%d)" % (td, drop_f)) if td is not None else "-"))
    for s in out_shots:
        print("  f%5d-%5d  %-22s %s" % (s["a"], s["b"], s["key"], s["loc"]))
    return tl


# ====================================================================== fonts
def fonts(a):
    out = os.path.join(a.public, "fonts")
    os.makedirs(out, exist_ok=True)
    dev = font_path()
    dirs = [os.path.dirname(dev), "/usr/share/fonts/truetype/noto", "/usr/share/fonts/opentype/noto",
            os.path.expanduser("~/Library/Fonts"), "/Library/Fonts"]

    def find(*names):
        for d in dirs:
            for n in names:
                hits = sorted(glob.glob(os.path.join(d, n)))
                if hits:
                    return hits[0]
        return None
    # the captions are Black (900): Noto Sans Devanagari Black / ExtraBold when installed (Colab: fonts-noto-core)
    picks = {"devanagari-bold.ttf": dev, "cjk-bold.otf": cjk_font_path(),
             "devanagari-black.ttf": find("NotoSansDevanagari-Black.ttf", "NotoSansDevanagari-ExtraBold.ttf",
                                          "NotoSansDevanagariUI-Black.ttf", "NotoSansDevanagari*Black*.ttf"),
             "latin-bold.ttf": find("NotoSans-Bold.ttf"),
             "latin-black.ttf": find("NotoSans-Black.ttf", "NotoSans-ExtraBold.ttf")}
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


# ====================================================================== cast (optional AI emotion sheets)
CAST_EXT = (".png", ".jpg", ".jpeg", ".webp")


def key_border(rgba, tol=235, feather=1):
    """Outer-border flood fill: only background pixels CONNECTED TO THE IMAGE BORDER become transparent, so white
    eyes, shirts and gloves inside a character's outline stay 100% opaque (global white keying would punch them out).
    Background = white-ish (min(R, G, B) > tol: survives JPEG noise) or, for a coloured backdrop, within 28 of the
    border's median colour. Edge: a `feather` px soft alpha ramp + colour decontamination (no white fringe)."""
    from scipy import ndimage
    x = rgba.astype(np.float32)
    H, W = x.shape[:2]
    if (x[[0, -1], :, 3] < 250).mean() > 0.5 and (x[:, [0, -1], 3] < 250).mean() > 0.5:
        return rgba, False                                    # already cut out: keep it
    rgb = x[..., :3]
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    med = np.median(border, axis=0)
    if med.min() > tol - 15:
        cand = rgb.min(axis=2) > tol
    else:
        cand = np.abs(rgb - med).max(axis=2) < 28
    lab, n = ndimage.label(cand)
    edge_ids = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    bg = np.isin(lab, edge_ids[edge_ids > 0])
    alpha = np.where(bg, 0.0, x[..., 3] / 255.0)
    if feather > 0:
        dist = ndimage.distance_transform_edt(~bg)            # px from the background, inside the figure
        ramp = np.clip(dist / (feather + 1.0), 0.0, 1.0)
        rim = (~bg) & (dist <= feather)
        alpha = np.where(rim, alpha * np.maximum(0.35, ramp), alpha)
        # decontaminate the rim: remove the backdrop colour mixed into the anti-aliased edge
        a = np.clip(alpha[..., None], 0.05, 1.0)
        bgc = med if med.min() <= tol - 15 else np.array([255.0, 255.0, 255.0])
        rgb = np.where(rim[..., None], np.clip((rgb - bgc * (1 - a)) / a, 0, 255), rgb)
    out = np.dstack([rgb, alpha * 255.0]).round().astype(np.uint8)
    return out, True


def cast(a):
    """Drive cast/ -> keyed PNG sheets in every --dst (empty / missing folder: nothing to do, the bean-heads draw)"""
    from PIL import Image
    src = a.src
    files = sorted(f for f in os.listdir(src) if f.lower().endswith(CAST_EXT)) if src and os.path.isdir(src) else []
    if not files:
        print("cast: no sheets in %s -- the drawn bean-head cast is used" % (src or "(none)"))
        return 0
    # one sheet per name: prefer .png, then .webp, .jpg, .jpeg
    best = {}
    for f in files:
        stem, ext = os.path.splitext(f)
        k = stem.lower()
        rank = CAST_EXT.index(ext.lower())
        if k not in best or rank < best[k][0]:
            best[k] = (rank, f)
    for d in a.dst:
        os.makedirs(d, exist_ok=True)
    for k, (_, f) in sorted(best.items()):
        im = Image.open(os.path.join(src, f)).convert("RGBA")
        out, keyed = key_border(np.asarray(im))
        img = Image.fromarray(out, "RGBA")
        for d in a.dst:
            img.save(os.path.join(d, k + ".png"))
        print("cast: %-12s <- %-22s %dx%d %s" % (k, f, im.width, im.height,
                                                    "border flood-fill keyed" if keyed else "alpha kept"))
    return len(best)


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
    # outer-border flood fill: white background goes, white eyes / gloves enclosed by an outline stay opaque
    img = np.full((60, 60, 4), 255, np.uint8)
    img[10:50, 10:50, :3] = 30                                 # dark outline / body
    img[20:30, 20:30, :3] = 250                                # white eye (JPEG-ish) inside the outline
    img[2:5, 2:5, :3] = 241                                    # near-white JPEG noise on the backdrop
    out, keyed = key_border(img)
    if not keyed or out[0, 0, 3] != 0 or out[3, 3, 3] != 0 or out[25, 25, 3] != 255 or out[30, 30, 3] != 255:
        bad.append("key_border: alpha bg %d noise %d eye %d body %d" % (out[0, 0, 3], out[3, 3, 3], out[25, 25, 3], out[30, 30, 3]))
    # end drift: a hallucinated tail word stretched into trailing silence is pulled back onto the voice
    m = np.zeros(1000, bool)
    m[50:400] = True
    ws = [dict(w="aa", t0=0.5, t1=1.5, s=0), dict(w="bb", t0=1.5, t1=2.6, s=0), dict(w="cc", t0=2.6, t1=9.0, s=0)]
    ws, sp2, nf = repair_drift(ws, [(0.5, 9.0)], m, 1)
    if ws[-1]["t1"] > 4.0 + 1e-6 or sp2[0][1] > 4.0 + 1e-6 or nf != 1:
        bad.append("repair_drift: tail %.2f span %.2f fixed %d" % (ws[-1]["t1"], sp2[0][1], nf))
    # caption anchoring: 20 lines of synthetic speech with pauses, a Whisper that drifts 5 s late on the last lines
    # (false matches + an unmatched tail spread onto a hallucinated word far in the trailing silence)
    rng = np.random.default_rng(7)
    m2, truth, t = np.zeros(12000, bool), [], 0.5
    for li in range(20):
        for k in range(6):
            d = 0.25 + 0.2 * rng.random()
            truth.append(dict(w="शब्द" + "क" * int(1 + 3 * rng.random()), t0=round(t, 3), t1=round(t + d, 3), s=li))
            m2[int(t * 100):int((t + d) * 100)] = True
            t += d + 0.05
        t += 0.6 + 0.6 * rng.random()                                   # pause between lines
    endv = (np.flatnonzero(m2)[-1] + 1) * 0.01
    wh = [dict(w["w"] and w, c=0.9) for w in truth]
    wh = [dict(w, t0=w["t0"] + rng.normal(0, 0.03), t1=w["t1"]) for w in wh]
    for k in range(len(wh) - 30, len(wh) - 14):                         # drifting false matches near the end
        if k % 3 == 0:
            wh[k] = dict(wh[k], t0=wh[k]["t0"] + 5.0, t1=wh[k]["t1"] + 5.0, c=0.7)
        else:
            wh[k] = dict(wh[k], c=0.0)
    for k in range(len(wh) - 14, len(wh)):                               # unmatched tail spread to a hallucination
        wh[k] = dict(wh[k], t0=endv + 8.0 + 0.1 * k, t1=endv + 8.1 + 0.1 * k, c=0.0)
    fixed_w, _, nrej = anchor_words([dict(w) for w in wh], m2)
    err = np.array([abs(a["t0"] - b["t0"]) for a, b in zip(fixed_w, truth)])
    if np.percentile(err, 95) > 0.45 or err.max() > 1.2 or max(w["t1"] for w in fixed_w) > endv + 1e-6:
        bad.append("anchor_words: p95 %.2f s, max %.2f s, rejected %d" % (np.percentile(err, 95), err.max(), nrej))
    lp = lip_envelope((np.sin(np.arange(SR) * 0.05) * np.repeat([0.0, 0.3, 0.0, 0.3, 0.0], SR // 5)).astype(np.float32), 30, 30)
    if max(lp) < 0.5 or lp[2] > 0.05 or lp[15] > 0.05:
        bad.append("lip_envelope: %s" % lp)
    print("selftest: caption anchors p95 error %.2f s (max %.2f s, %d false anchors dropped), lip envelope checked"
          % (np.percentile(err, 95), err.max(), nrej))
    print("selftest: %d ambience beds, music_bed, pulse_bed, %d sfx kinds, border keying, drift repair checked" % (6, len(kinds)))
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
    p.add_argument("--estimate-total", type=float, default=0.0, help="scale the estimate to this video length (s)")
    p.add_argument("--no-whisper", action="store_true")
    p.add_argument("--default-out", default="", help="also write the timeline here (committed default props)")
    p = sub.add_parser("cast")
    p.add_argument("--src", default="", help="Drive folder with <name>.png|jpg|jpeg|webp emotion sheets")
    p.add_argument("--dst", nargs="+", required=True, help="output folders (project cast/, Remotion public/cast/)")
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
    {"prepare": prepare, "fonts": fonts, "cast": cast, "mix": mix, "qa": qa, "finish": finish,
     "selftest": selftest}[a.cmd](a)


if __name__ == "__main__":
    main()
