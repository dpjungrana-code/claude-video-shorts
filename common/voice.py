"""Voice track + word timings.

Two sources, same output (a Timeline dict):
  * edge-tts (default ne-NP-SagarNeural, +30%): synthesised sentence by sentence,
    cached in assets/tts/ (keyed by text+voice+rate) so re-renders are free.
  * your own recording (custom_voiceover.wav / .mp3 / .m4a / .mp4a ... in the
    Drive project folder): converted by ffmpeg to 48 kHz mono, high-passed and
    loudness-normalised to -14 LUFS (two-pass loudnorm), then aligned to the
    script, best source first:
      1. custom_voiceover.srt / .json next to it (one cue per script line) --
         exact line timing you control;
      2. Whisper word timestamps (faster-whisper, if installed; GPU on Colab) --
         recognised words are mapped onto the script by character position, so
         recognition mistakes do not matter, only the timing is used;
      3. silence detection: sentence breaks snapped to the longest pauses in
         order, words spread over voiced time by character length.
"""
import asyncio
import hashlib
import json
import os
import re
import subprocess

import numpy as np
from scipy.io import wavfile

from .align import align_whisper_to_lines
from .tools import FFMPEG, ROOT

SR = 48000
TTS_CACHE = os.environ.get("STUDIO_TTS_CACHE") or os.path.join(ROOT, "build", "tts_cache")
DEV = re.compile(r"[^ऀ-ॿ0-9A-Za-z]")


# ------------------------------------------------------------------ text
def split_sentences(text):
    if isinstance(text, (list, tuple)):
        out = []
        for t in text:
            out.extend(split_sentences(t))
        return out
    parts = re.split(r"(?<=[।!?\.])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def norm(s):
    return DEV.sub("", s.replace("।", ""))


def load_audio(path):
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"],
                         stdout=subprocess.PIPE, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def _env(v, win=0.01):
    n = int(SR * win)
    k = len(v) // n
    return np.sqrt((v[:k * n].reshape(k, n) ** 2).mean(1) + 1e-12)


def _voiced(v, win=0.01):
    e = _env(v, win)
    thr = max(np.percentile(e, 15) * 3.0, e.max() * 0.04)
    m = e > thr
    # hangover: fill gaps shorter than 80 ms
    run = 0
    for i in range(len(m)):
        if m[i]:
            if 0 < run < 8:
                m[i - run:i] = True
            run = 0
        else:
            run += 1
    return m


def trim(v):
    m = _voiced(v)
    if not m.any():
        return v, 0.0
    i0 = max(0, np.argmax(m) * 480 - 1200)
    i1 = min(len(v), (len(m) - np.argmax(m[::-1])) * 480 + 2400)
    return v[i0:i1], i0 / SR


def squeeze_pauses(v, max_pause=0.22, keep=0.14):
    """Shorten internal pauses longer than max_pause to `keep`. Returns (v, tmap)."""
    m = _voiced(v)
    segs, i, n = [], 0, len(m)
    while i < n:
        if not m[i]:
            j = i
            while j < n and not m[j]:
                j += 1
            if (j - i) * 0.01 > max_pause and i > 0 and j < n:
                segs.append((i * 480, j * 480))
            i = j
        else:
            i += 1
    out, src, dst, pos, acc = [], [0.0], [0.0], 0, 0
    h = int(keep * SR) // 2
    fd = np.linspace(1, 0, h, dtype=np.float32)
    for a, b in segs:
        out += [v[pos:a], v[a:a + h] * fd, v[b - h:b] * fd[::-1]]
        acc += a - pos
        src += [a / SR, b / SR]
        dst += [acc / SR, (acc + 2 * h) / SR]
        acc += 2 * h
        pos = b
    out.append(v[pos:])
    acc += len(v) - pos
    src.append(len(v) / SR)
    dst.append(acc / SR)
    return np.concatenate(out), (lambda t: float(np.interp(t, src, dst)))


# ------------------------------------------------------------------ edge-tts
async def _stream(text, voice, rate, mp3, pitch=None):
    import edge_tts
    kw = dict(rate=rate, boundary="WordBoundary")
    if pitch:
        kw["pitch"] = pitch                                     # e.g. "-12Hz": a deeper male character voice
    com = edge_tts.Communicate(text, voice, **kw)
    bounds = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                bounds.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    return bounds


def _match(tokens, bounds, dur):
    """Token -> (t0, t1) from TTS word boundaries; proportional fill for misses."""
    times = [None] * len(tokens)
    j = 0
    for i, w in enumerate(tokens):
        nw = norm(w)
        for k in range(j, min(j + 4, len(bounds))):
            nb = norm(bounds[k][2])
            if nb and nw and (nb == nw or nw.startswith(nb) or nb.startswith(nw)):
                times[i] = (bounds[k][0], bounds[k][1])
                j = k + 1
                break
    lens = np.array([max(1, len(norm(w))) for w in tokens], float)
    if all(t is None for t in times):
        c = np.concatenate([[0], np.cumsum(lens)]) / lens.sum()
        return [(dur * c[i], dur * c[i + 1]) for i in range(len(tokens))]
    for i in range(len(times)):
        if times[i] is None:
            prev = next((times[k][1] for k in range(i - 1, -1, -1) if times[k]), 0.0)
            nxt = next((times[k][0] for k in range(i + 1, len(times)) if times[k]), dur)
            times[i] = (prev, prev + max(0.05, (nxt - prev) * 0.5))
    return times


def tts_sentence(text, voice="ne-NP-SagarNeural", rate="+30%", pitch=None):
    """-> (audio float32, [(token, t0, t1)]) trimmed; cached on disk."""
    os.makedirs(TTS_CACHE, exist_ok=True)
    key = "%s|%s|%s" % (text, voice, rate) + ("|%s" % pitch if pitch else "")
    h = hashlib.sha1(key.encode()).hexdigest()[:20]
    wav, js = os.path.join(TTS_CACHE, h + ".wav"), os.path.join(TTS_CACHE, h + ".json")
    if os.path.exists(wav) and os.path.exists(js):
        sr, v = wavfile.read(wav)
        return v.astype(np.float32) / 32767.0, [tuple(x) for x in json.load(open(js))]
    mp3 = os.path.join(TTS_CACHE, h + ".mp3")
    bounds = asyncio.run(_stream(text, voice, rate, mp3, pitch))
    v = load_audio(mp3)
    os.remove(mp3)
    tokens = text.split()
    times = _match(tokens, bounds, len(v) / SR)
    v, off = trim(v)
    words = [(w, max(0.0, a - off), max(0.0, b - off)) for w, (a, b) in zip(tokens, times)]
    wavfile.write(wav, SR, (np.clip(v, -1, 1) * 32767).astype(np.int16))
    json.dump(words, open(js, "w"), ensure_ascii=False)
    return v, words


def build_tts(sentences, voice="ne-NP-SagarNeural", rate="+30%", gap=0.22, tight=False):
    parts, words, spans, t = [], [], [], 0.0
    for si, s in enumerate(sentences):
        v, ws = tts_sentence(s, voice, rate)
        if tight:
            v, tm = squeeze_pauses(v)
            ws = [(w, tm(a), tm(b)) for w, a, b in ws]
        parts.append(v)
        words += [dict(w=w, t0=t + a, t1=t + b, s=si) for w, a, b in ws]
        spans.append((t, t + len(v) / SR))
        t += len(v) / SR
        g = np.zeros(int(gap * SR), np.float32)
        parts.append(g)
        t += gap
    return np.concatenate(parts), words, spans


# ------------------------------------------------------------------ your own voice
OWN_VOICE = re.compile(r"(custom_voiceover|voiceover)\.(wav|mp3|m4a|mp4a|mp4|aac|flac|ogg|opus|webm)", re.I)


def find_own_voice(folder):
    """custom_voiceover.<ext> (preferred) or voiceover.<ext> in the project's Drive folder, else None."""
    if not folder or not os.path.isdir(folder):
        return None
    hits = [f for f in os.listdir(folder) if OWN_VOICE.fullmatch(f) and os.path.getsize(os.path.join(folder, f)) > 0]
    hits.sort(key=lambda f: (not f.lower().startswith("custom_"), f.lower()))
    return os.path.join(folder, hits[0]) if hits else None


def convert_own_voice(src, dst, lufs=-14.0, tp=-1.5):
    """Any audio/video container (wav, mp3, m4a, 'mp4a', mp4 ...) -> 48 kHz mono 16-bit wav: 70 Hz high-pass, gentle
    de-click, two-pass EBU R128 loudnorm to `lufs` LUFS / `tp` dBTP.  ffmpeg sniffs the format from the content, so
    an unusual extension is fine."""
    pre = "highpass=f=70,adeclick"
    probe = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", src, "-vn", "-af",
                            pre + ",loudnorm=I=%g:TP=%g:LRA=11:print_format=json" % (lufs, tp), "-f", "null", "-"],
                           capture_output=True, text=True)
    if probe.returncode != 0:
        raise RuntimeError("ffmpeg cannot read %s:\n%s" % (src, probe.stderr[-800:]))
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", probe.stderr)
    if m:
        st = json.loads(m.group(0))
        if st.get("input_i") not in (None, "-inf", "inf"):
            ln = ("loudnorm=I=%g:TP=%g:LRA=11:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:"
                  "offset=%s:linear=true" % (lufs, tp, st["input_i"], st["input_tp"], st["input_lra"],
                                            st["input_thresh"], st["target_offset"]))
        else:
            ln = "loudnorm=I=%g:TP=%g:LRA=11" % (lufs, tp)
    else:
        ln = "loudnorm=I=%g:TP=%g:LRA=11" % (lufs, tp)
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", src, "-vn", "-af", pre + "," + ln, "-ar", str(SR), "-ac", "1",
                    "-c:a", "pcm_s16le", dst], check=True)
    return dst


def _parse_timing(path, n):
    """custom_voiceover.srt / .json -> [(t0, t1)] * n, or None.  JSON: [[t0, t1], ...] or [{"t0":..,"t1":..}, ...]."""
    if not path or not os.path.exists(path):
        return None
    txt = open(path, encoding="utf-8-sig").read()
    if path.lower().endswith(".json"):
        data = json.loads(txt)
        spans = [(float(d["t0"]), float(d["t1"])) if isinstance(d, dict) else (float(d[0]), float(d[1])) for d in data]
    else:
        ts = re.findall(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", txt)

        def sec(h, m_, s_, ms):
            return int(h) * 3600 + int(m_) * 60 + int(s_) + int(ms) / 10 ** len(ms)
        spans = [(sec(*t[:4]), sec(*t[4:])) for t in ts]
    if len(spans) != n:
        print("voice timing: %s has %d cues for %d script lines -- ignored" % (os.path.basename(path), len(spans), n))
        return None
    return spans


def whisper_words(path, language="ne", prompt=None):
    """[(t0, t1, text)] word timestamps from faster-whisper (GPU medium/large-v3 if available, else CPU int8), or None."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    req_size = os.environ.get("STUDIO_WHISPER", "medium")
    sizes = [req_size] if req_size == "small" else [req_size, "small"]
    for size in sizes:
        for dev, ct in (("cuda", "float16"), ("cpu", "int8")):
            try:
                model = WhisperModel(size, device=dev, compute_type=ct)
                kw = dict(language=language, word_timestamps=True, vad_filter=False,
                          condition_on_previous_text=False, beam_size=5)
                if prompt:
                    kw["initial_prompt"] = prompt[:240]
                segs, _ = model.transcribe(path, **kw)
                words = [(w.start, w.end, w.word) for sg in segs for w in (sg.words or [])]
                print("whisper: %s on %s, %d words" % (size, dev, len(words)))
                return words
            except Exception as e:                                  # noqa: BLE001  (no CUDA / cuDNN -> CPU)
                print("whisper (%s on %s) failed: %s" % (size, dev, str(e)[:160]))
    return None


def _spread(toks, a, b, m):
    """Words of one line over its voiced 10 ms frames [a, b) by character length."""
    lens = np.array([max(1, len(norm(w))) for w in toks], float)
    c = np.concatenate([[0], np.cumsum(lens)]) / lens.sum()
    lv = np.concatenate([[0], np.cumsum(m[int(a):int(b)])]).astype(float)
    if lv[-1] <= 0:
        fr = a + c * (b - a)
    else:
        fr = np.interp(c * lv[-1], lv, np.arange(len(lv))) + a
    return fr


def _snap_to_voiced(t, m, window=0.15, edge="start"):
    """Refine a Whisper timestamp `t` to nearest speech onset/offset within `±window` s."""
    i0 = max(0, int((t - window) * 100))
    i1 = min(len(m), int((t + window) * 100))
    if i1 <= i0:
        return t
    seg = m[i0:i1]
    on = np.flatnonzero(seg)
    if not len(on):
        return t
    idx = (i0 + int(on[0])) if edge == "start" else (i0 + int(on[-1]) + 1)
    return round(idx * 0.01, 3)


def align_own_voice(path, sentences, timing=None, use_whisper=True, language="ne"):
    """Recorded voice -> (audio, words, spans): explicit timing file > Whisper DP alignment > pause detection."""
    v = load_audio(path)
    m = _voiced(v)
    spans = _parse_timing(timing, len(sentences))
    if spans:
        print("voice timing: %s (one cue per line)" % os.path.basename(timing))
        words = []
        for si, (s, (t0, t1)) in enumerate(zip(sentences, spans)):
            toks = s.split()
            fr = _spread(toks, t0 * 100, t1 * 100, m)
            words += [dict(w=w, t0=fr[i] * 0.01, t1=fr[i + 1] * 0.01, s=si) for i, w in enumerate(toks)]
        return v, words, spans
    prompt = " ".join(sentences)[:240]
    ww = whisper_words(path, language, prompt=prompt) if use_whisper else None
    on = np.flatnonzero(m)
    if ww and len(on):
        ww = [(a, b, t) for a, b, t in ww if b > a]
        if len(ww) >= max(5, len(sentences) // 2):
            words, spans, stats = align_whisper_to_lines(ww, sentences)
            # Snap line boundaries tightly onto actual VAD speech onset/offset without crossing neighbors
            refined = []
            for si, (t0, t1) in enumerate(spans):
                s_a = _snap_to_voiced(t0, m, 0.15, "start")
                s_b = _snap_to_voiced(t1, m, 0.15, "end")
                if refined:
                    s_a = max(s_a, refined[-1][1])
                s_b = max(s_a + 0.08, s_b)
                refined.append((round(s_a, 3), round(s_b, 3)))
            for si in range(len(refined) - 1):
                if refined[si][1] > refined[si + 1][0]:
                    mid = round(0.5 * (refined[si][1] + refined[si + 1][0]), 3)
                    refined[si] = (refined[si][0], max(refined[si][0] + 0.04, mid))
                    refined[si + 1] = (max(mid, refined[si + 1][0]), max(mid + 0.04, refined[si + 1][1]))
            # Keep first/last word of each line clamped inside the refined line span
            for si, (sa, sb) in enumerate(refined):
                ws = [w for w in words if w["s"] == si]
                if ws:
                    ws[0]["t0"] = max(sa, min(ws[0]["t0"], sb - 0.04))
                    ws[-1]["t1"] = min(sb, max(ws[-1]["t1"], sa + 0.04))
            print("voice alignment: faster-whisper DP (%d/%d script words matched, %d whisper words)"
                  % (stats["matched"], stats["total"], stats["whisper_words"]))
            return v, words, refined
        print("voice alignment: whisper output too sparse (%d words) -- using pause detection" % len(ww))
    _, words, spans = align_audio(path, sentences)
    print("voice alignment: pause detection")
    return v, words, spans


def align_audio(path, sentences):
    """Align a recorded voiceover to the script (no ASR needed)."""
    v = load_audio(path)
    m = _voiced(v)
    n = len(m)
    on = np.flatnonzero(m)
    if len(on) == 0:
        raise ValueError("no speech found in %s" % path)
    f0, f1 = on[0], on[-1] + 1
    # candidate pauses (>=150 ms) inside the speech
    pauses, i = [], f0
    while i < f1:
        if not m[i]:
            j = i
            while j < f1 and not m[j]:
                j += 1
            if j - i >= 15:
                pauses.append(((i + j) / 2, j - i))
            i = j
        else:
            i += 1
    clen = np.array([max(1, len(norm(s))) for s in sentences], float)
    # voiced-time coordinate so expected positions ignore silence
    vc = np.concatenate([[0], np.cumsum(m[f0:f1])]).astype(float)
    total_v = vc[-1]

    def vpos(frame):
        return vc[int(np.clip(frame - f0, 0, len(vc) - 1))]

    N = len(sentences)
    expect = np.cumsum(clen)[:-1] / clen.sum() * total_v
    bounds = []
    if N > 1 and len(pauses) >= N - 1:
        # DP: pick N-1 ordered pauses close to expected voiced positions, prefer long pauses
        P = len(pauses)
        cost = np.full((N, P + 1), np.inf)
        back = np.zeros((N, P + 1), int)
        cost[0, :] = 0
        pv = np.array([vpos(pp[0]) for pp in pauses])
        plog = np.log(np.array([pp[1] for pp in pauses]) / 15.0)
        for k in range(1, N):
            c = np.abs(pv - expect[k - 1]) / max(total_v, 1) * 10 - plog
            if k == 1:
                cost[k, 1:] = c
                back[k, 1:] = 0
                continue
            row = cost[k - 1]
            pm = np.minimum.accumulate(row)                  # best previous choice up to index
            am = np.zeros(len(row), int)
            best = 0
            for q in range(len(row)):
                if row[q] < row[best]:
                    best = q
                am[q] = best
            cost[k, 1:] = pm[:P] + c                         # previous pause index < p
            back[k, 1:] = am[:P]
        p = int(np.argmin(cost[N - 1, 1:])) + 1
        chosen = []
        for k in range(N - 1, 0, -1):
            chosen.append(p - 1)
            p = back[k, p]
        bounds = [pauses[c][0] for c in sorted(chosen)]
    else:
        inv = np.interp(expect, vc, np.arange(len(vc)) + f0)
        bounds = list(inv)
    edges = [f0] + bounds + [f1]
    words, spans = [], []
    for si, s in enumerate(sentences):
        a, b = edges[si], edges[si + 1]
        seg = m[int(a):int(b)]
        on = np.flatnonzero(seg)
        a2, b2 = (a + on[0], a + on[-1] + 1) if len(on) else (a, b)
        spans.append((a2 * 0.01, b2 * 0.01))
        toks = s.split()
        lens = np.array([max(1, len(norm(w))) for w in toks], float)
        c = np.concatenate([[0], np.cumsum(lens)]) / lens.sum()
        lv = np.concatenate([[0], np.cumsum(m[int(a2):int(b2)])]).astype(float)
        frames = np.interp(c * lv[-1], lv, np.arange(len(lv))) + a2
        for i, w in enumerate(toks):
            words.append(dict(w=w, t0=frames[i] * 0.01, t1=frames[i + 1] * 0.01, s=si))
    return v, words, spans


# ------------------------------------------------------------------ captions
def chunk_captions(words, wmin=1, wmax=3, max_chars=None):
    """1-3 (shorts) or 2-5 (youtube) words per caption; break after punctuation."""
    max_chars = max_chars or (16 if wmax <= 3 else 34)
    caps, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        L = sum(len(x["w"]) for x in cur)
        nxt_sent = i + 1 < len(words) and words[i + 1]["s"] != w["s"]
        punct = bool(re.search(r"[,!?।—]$", w["w"]))
        if punct or nxt_sent or len(cur) >= wmax or L > max_chars or (len(cur) >= 2 and L > max_chars * 0.7):
            if len(cur) >= wmin or punct or nxt_sent:
                caps.append(cur)
                cur = []
    if cur:
        caps.append(cur)
    out = []
    for k, c in enumerate(caps):
        t1 = caps[k + 1][0]["t0"] if k + 1 < len(caps) else c[-1]["t1"] + 0.5
        if c[-1]["t1"] + 0.6 < t1:
            t1 = c[-1]["t1"] + 0.6
        out.append(dict(text=" ".join(x["w"] for x in c).rstrip(",—"), t0=c[0]["t0"], t1=t1))
    return out
