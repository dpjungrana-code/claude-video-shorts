"""Pure-Python monotonic DP / fuzzy word-sequence alignment for Whisper transcripts -> exact Nepali script lines.

No third-party dependencies (stdlib only: re, difflib, math), so it runs both inside Blender/Colab and in local tests.
"""
import difflib
import re

# Devanagari -> simplified phonetic Latin mapping for cross-script & noisy-ASR fuzzy matching
_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "c", "छ": "ch", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "b",
    "श": "s", "ष": "s", "स": "s", "ह": "h",
    "ड़": "d", "ढ़": "dh", "फ़": "ph", "ज़": "j", "क़": "k", "ख़": "kh", "ग़": "g", "य़": "y",
}
_VOWEL_INDEP = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
}
_MATRA = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
}
_DIGITS = {"०": "0", "१": "1", "२": "2", "३": "3", "४": "4", "५": "5", "६": "6", "७": "7", "८": "8", "९": "9"}

_LEXICON = {
    "november": "nobhembar", "nobhembar": "nobhembar", "nobhembara": "nobhembar", "nabhembar": "nobhembar",
    "comment": "kament", "kament": "kament", "kamenta": "kament", "koment": "kament",
    "share": "seyar", "seyar": "seyar", "seyer": "seyar", "sher": "seyar",
    "follow": "phalo", "phalo": "phalo", "pholo": "phalo",
    "1": "ek", "ek": "ek", "eka": "ek",
    "16": "sohra", "sohra": "sohra", "sora": "sohra", "sohrah": "sohra",
    "32": "battis", "battis": "battis", "battisa": "battis",
    "34": "cautis", "cautis": "cautis", "chautis": "cautis",
    "10": "das", "das": "das", "dasa": "das",
    "1k": "ekke",
}
_CLEAN_RE = re.compile(r"[^ऀ-ॿ0-9a-zA-Z]")
_PUNCT_ONLY_RE = re.compile(r"^[\s।,!?—\.\-:;'\"()\[\]·…]+$")


def norm_token(s):
    """Strip punctuation while keeping Devanagari, ASCII letters, and digits."""
    if not s:
        return ""
    s = s.translate(str.maketrans(_DIGITS))
    return _CLEAN_RE.sub("", s).lower()


def _dev_to_latin(text):
    """Transliterate Devanagari + ASCII token into a normalized phonetic Latin string."""
    s = norm_token(text)
    if not s:
        return ""
    if s in _LEXICON:
        return _LEXICON[s]
    out = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        # handle nukta combinations
        if i + 1 < n and s[i + 1] == "़":
            pair = ch + "़"
            if pair in _CONS:
                ch = pair
                i += 1
        if ch in _CONS:
            out.append(_CONS[ch])
            nxt = s[i + 1] if i + 1 < n else ""
            if nxt == "्":
                i += 1  # halanta suppresses inherent vowel
            elif nxt in _MATRA:
                out.append(_MATRA[nxt])
                i += 1
            elif nxt not in ("ँ", "ं", "ः"):
                out.append("a")
        elif ch in _VOWEL_INDEP:
            out.append(_VOWEL_INDEP[ch])
        elif ch in _MATRA:
            out.append(_MATRA[ch])
        elif ch in ("ँ", "ं"):
            out.append("n")
        elif ch in ("ः", "्", "़"):
            pass
        elif "a" <= ch <= "z" or "0" <= ch <= "9":
            out.append(ch)
        i += 1
    lat = "".join(out)
    # Collapse common Nepali phonetic variations (schwa deletion at word end, v/b, s/sh, c/ch, ph/f)
    lat = lat.replace("f", "ph").replace("v", "b").replace("w", "b").replace("z", "j").replace("q", "k")
    if len(lat) > 3 and lat.endswith("a"):
        lat = lat[:-1]
    lat = re.sub(r"(.)\1+", r"\1", lat)
    return _LEXICON.get(lat, lat)


def word_similarity(a, b):
    """Similarity in [0.0, 1.0] between script word `a` and Whisper word `b`."""
    na, nb = norm_token(a), norm_token(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    la, lb = _dev_to_latin(na), _dev_to_latin(nb)
    if not la or not lb:
        return 0.0
    if la == lb:
        return 0.98
    if (la in lb or lb in la) and min(len(la), len(lb)) >= 3:
        ratio = min(len(la), len(lb)) / max(len(la), len(lb))
        return max(0.70, ratio)
    r_phon = difflib.SequenceMatcher(None, la, lb).ratio()
    r_raw = difflib.SequenceMatcher(None, na, nb).ratio()
    return max(r_phon, r_raw)


def _flatten_script(lines):
    """-> [(line_idx, raw_word, norm_lat, weight)]"""
    flat = []
    for li, line in enumerate(lines):
        for w in line.split():
            if _PUNCT_ONLY_RE.match(w):
                # attach pure punctuation (like '—') to previous word if possible, else keep weight 0.2
                if flat and flat[-1][0] == li:
                    pli, pw, plat, pwt = flat[-1]
                    flat[-1] = (pli, pw + " " + w, plat, pwt)
                continue
            nw = norm_token(w)
            lat = _dev_to_latin(w)
            wt = max(1.0, float(len(nw) or len(lat) or 1))
            flat.append((li, w, lat, wt))
    return flat


def align_whisper_to_lines(whisper_words, lines):
    """Align Whisper [(t0, t1, text), ...] monotonically onto exact `lines` via Needleman-Wunsch DP.

    Returns:
      words_out: [dict(w=exact_script_word, t0=float, t1=float, s=line_idx, c=match_similarity_or_0), ...]
      spans:     [(line_t0, line_t1), ...] of length len(lines)
      stats:     dict(matched=int, total=int, match_ratio=float, whisper_words=int)
    """
    ww = [(float(a), float(b), str(t)) for a, b, t in (whisper_words or ()) if float(b) > float(a) and norm_token(str(t))]
    script = _flatten_script(lines)
    M, K = len(script), len(ww)
    if M == 0:
        return [], [(0.0, 0.0)] * len(lines), dict(matched=0, total=0, match_ratio=0.0, whisper_words=K)
    if K == 0:
        return [], [(0.0, 0.0)] * len(lines), dict(matched=0, total=M, match_ratio=0.0, whisper_words=0)

    # Precompute raw texts for fast similarity calls
    s_raw = [x[1] for x in script]
    w_raw = [t for _, _, t in ww]

    NEG_INF = -1e12
    dp = [[NEG_INF] * (K + 1) for _ in range(M + 1)]
    # back pointers: (prev_i, prev_j, op) where op in ("11", "12_w", "21_s", "skip_s", "skip_w")
    bt = [[None] * (K + 1) for _ in range(M + 1)]
    dp[0][0] = 0.0
    GAP = 0.40
    for i in range(1, M + 1):
        dp[i][0] = dp[i - 1][0] - GAP
        bt[i][0] = (i - 1, 0, "skip_s")
    for j in range(1, K + 1):
        dp[0][j] = dp[0][j - 1] - GAP
        bt[0][j] = (0, j - 1, "skip_w")

    for i in range(1, M + 1):
        si = s_raw[i - 1]
        fi = i / M
        dp_i = dp[i]
        dp_i1 = dp[i - 1]
        dp_i2 = dp[i - 2] if i >= 2 else None
        bt_i = bt[i]
        for j in range(1, K + 1):
            wj = w_raw[j - 1]
            diag_pen = 0.14 * abs(fi - j / K)
            # skip script word or whisper word
            best = dp_i1[j] - GAP
            op = (i - 1, j, "skip_s")
            v_sw = dp_i[j - 1] - GAP
            if v_sw > best:
                best = v_sw
                op = (i, j - 1, "skip_w")
            # 1-to-1 match
            sim11 = word_similarity(si, wj)
            v11 = dp_i1[j - 1] + 2.0 * sim11 - 0.30 - diag_pen
            if v11 > best:
                best = v11
                op = (i - 1, j - 1, "11")
            # 1 script word <- 2 whisper words (Whisper split a compound word)
            if j >= 2:
                sim12 = word_similarity(si, w_raw[j - 2] + wj)
                v12 = dp_i1[j - 2] + 2.0 * sim12 - 0.42 - diag_pen
                if v12 > best:
                    best = v12
                    op = (i - 1, j - 2, "12_w")
            # 2 script words <- 1 whisper word (Whisper merged two short words)
            if i >= 2:
                sim21 = word_similarity(s_raw[i - 2] + si, wj)
                v21 = dp_i2[j - 1] + 2.0 * sim21 - 0.42 - diag_pen
                if v21 > best:
                    best = v21
                    op = (i - 2, j - 1, "21_s")
            dp_i[j] = best
            bt_i[j] = op

    # Backtrack matched spans for each script token index 0..M-1
    assigned = [None] * M
    conf = [0.0] * M          # match similarity per script word (0 = interpolated, not heard by Whisper)
    matched = 0
    ci, cj = M, K
    while ci > 0 or cj > 0:
        pi, pj, op = bt[ci][cj]
        if op == "11":
            sim = word_similarity(s_raw[ci - 1], w_raw[cj - 1])
            if sim >= 0.35:
                assigned[ci - 1] = (ww[cj - 1][0], ww[cj - 1][1])
                conf[ci - 1] = sim
                matched += 1
        elif op == "12_w":
            sim = word_similarity(s_raw[ci - 1], w_raw[cj - 2] + w_raw[cj - 1])
            if sim >= 0.35:
                assigned[ci - 1] = (ww[cj - 2][0], ww[cj - 1][1])
                conf[ci - 1] = sim
                matched += 1
        elif op == "21_s":
            sim = word_similarity(s_raw[ci - 2] + s_raw[ci - 1], w_raw[cj - 1])
            if sim >= 0.35:
                a0, b0 = ww[cj - 1][0], ww[cj - 1][1]
                w1, w2 = script[ci - 2][3], script[ci - 1][3]
                mid = a0 + (b0 - a0) * (w1 / max(1.0, w1 + w2))
                assigned[ci - 2] = (a0, mid)
                assigned[ci - 1] = (mid, b0)
                conf[ci - 2] = conf[ci - 1] = sim * 0.8     # split by length: a weaker anchor
                matched += 2
        ci, cj = pi, pj

    # Interpolate any unmatched script words monotonically by character weight between matched anchors
    t_start, t_end = ww[0][0], ww[-1][1]
    i = 0
    while i < M:
        if assigned[i] is not None:
            i += 1
            continue
        j = i
        while j < M and assigned[j] is None:
            j += 1
        left_t = assigned[i - 1][1] if i > 0 else t_start
        right_t = assigned[j][0] if j < M else t_end
        if right_t <= left_t:
            right_t = left_t + 0.06 * (j - i)
        wts = [script[k][3] for k in range(i, j)]
        tot = sum(wts) or 1.0
        acc = 0.0
        for k, wt in zip(range(i, j), wts):
            a = left_t + (right_t - left_t) * (acc / tot)
            acc += wt
            b = left_t + (right_t - left_t) * (acc / tot)
            assigned[k] = (a, max(a + 0.04, b))
        i = j

    # Expand multi-token display words (e.g. if punctuation was attached) back to exact split words
    # Note: we kept every non-punct word 1:1 in `script` except standalone '—' attached to previous word.
    # Let's emit one dict per exact space-separated token from each line, splitting 'w —' cleanly.
    raw_words_out = []
    cur_t = t_start
    for k, (li, raw_w, _, _) in enumerate(script):
        a, b = assigned[k]
        a = max(cur_t, float(a))
        b = max(a + 0.04, float(b))
        cur_t = b
        parts = raw_w.split()
        if len(parts) == 1:
            raw_words_out.append(dict(w=parts[0], t0=round(a, 3), t1=round(b, 3), s=li, c=round(conf[k], 3)))
        else:
            raw_words_out.append(dict(w=parts[0], t0=round(a, 3), t1=round(b, 3), s=li, c=round(conf[k], 3)))
            for extra in parts[1:]:
                raw_words_out.append(dict(w=extra, t0=round(b, 3), t1=round(b + 0.04, 3), s=li))

    # Ensure every line has a clean span (non-overlapping, monotonic)
    spans = []
    for li in range(len(lines)):
        ws = [w for w in raw_words_out if w["s"] == li]
        if ws:
            spans.append((ws[0]["t0"], ws[-1]["t1"]))
        else:
            prev_end = spans[-1][1] if spans else t_start
            spans.append((prev_end, prev_end + 0.5))
    for li in range(len(spans) - 1):
        if spans[li][1] > spans[li + 1][0]:
            mid = round(0.5 * (spans[li][1] + spans[li + 1][0]), 3)
            spans[li] = (spans[li][0], max(spans[li][0] + 0.04, mid))
            spans[li + 1] = (spans[li][1], max(spans[li][1] + 0.04, spans[li + 1][1]))

    stats = dict(matched=matched, total=M, match_ratio=round(matched / max(1, M), 3), whisper_words=K)
    return raw_words_out, spans, stats
