"""Genre profiles (copied from claude_video/kit/audio_genres.py; video grade + hype_bed removed): grade, transitions, pacing, theme colours, music bed and SFX palette.

  GENRES                         suspense_thriller | case_doc | japan_life | warm_story
  profile(name)                  merged profile dict (unknown -> case_doc)
  music_bed(genre, dur, seed)    continuous underscore, stereo float32 48 kHz, RMS 1/4
  sfx(kind, seed)                procedural SFX (v1 kinds + typewriter, paper_flip, marker, bass_drop,
                                 glitch, stinger, horror_riser, clock_tick, bass_hit, swell, check, cam_whoosh;
                                 v2.1 UI: mouse_click, bell_chime, phone_buzz, alarm, beep, radar_ping, card_slam,
                                 glass_crack, buzzer, power_down, denied;
                                 v3 cinema: siren_jp, door_slam, car_engine, dtmf1..dtmf9/dtmf0, whip, resolve_chord,
                                 sweat_sting)
  ambience(kind, dur, seed)      city | room | callcenter | stage  (stereo, RMS 1/4)
  pulse_bed(dur, t_build0, t_build1, t_end, seed)   dark pulsing underscore that accelerates and opens up
  resolve_cues(genre, cues)      semantic scene cues (reveal, pin, type, stamp, ...) -> concrete SFX
  master(in_wav, out_wav, ...)   -14 LUFS integrated, -1 dBTP true peak (4x oversampled limiter,
                                 measured with ffmpeg ebur128 and iterated)

Levels (broadcast rule, unchanged from v1): voice -14 LUFS, music bed -35.5 LUFS under the voice
and -31 LUFS in pauses (VAD-driven ducking), SFX balanced around -20 dB, master -14 LUFS / -1 dBTP.
Everything is synthesised here: no samples, no licences, no keys.
"""
import math
import re
import subprocess

import numpy as np

from . import sfx as AU
from .tools import FFMPEG

SR = 48000
GENRES = ("suspense_thriller", "case_doc", "japan_life", "warm_story")

# colour theme shared by the motion graphics (CSS variables), maps, studio and lower thirds
THEMES = {
    "suspense_thriller": dict(bg0="#06090c", bg1="#121b20", panel="#0d1418", text="#e9efe9", dim="#8fa3a0",
                              accent="#c8272d", accent2="#4fd1c5", hl="#e6262e", paper="#d9d4c7", glass="rgba(14,22,26,.42)"),
    "case_doc": dict(bg0="#0e1217", bg1="#1c232b", panel="#151b22", text="#f1ece2", dim="#9aa4ad",
                     accent="#b82924", accent2="#d99b26", hl="#ffe21a", paper="#efe6d2", glass="rgba(20,26,33,.40)"),
    "japan_life": dict(bg0="#0a1730", bg1="#13284b", panel="#102240", text="#f5f7fb", dim="#a9b8cf",
                       accent="#1fb5a8", accent2="#d99b26", hl="#ffe21a", paper="#f5ead6", glass="rgba(16,34,64,.36)"),
    "warm_story": dict(bg0="#15110e", bg1="#2a211b", panel="#201914", text="#f7ecdc", dim="#bba892",
                       accent="#e0a050", accent2="#c0603a", hl="#ffd166", paper="#f3e6cf", glass="rgba(40,30,22,.38)"),
}

PROFILES = {
    "suspense_thriller": dict(
        label="Suspense / thriller",
        grade=dict(contrast=1.10, sat=0.72, tint=(0.96, 1.0, 1.03), lift=(0.010, 0.014, 0.016), vignette=0.38,
                   gamma=1.04),
        transition=dict(kind="glitch", frames=4), part_xfade="fadeblack", part_xfade_s=0.45,
        scene_sfx="cam_whoosh", pacing=dict(max_scene=6.5, move="dread_push", zoom=0.10),
        map_style="dark_tactical", studio="noir_case_studio", music_bpm=60,
        reveal=["heartbeat", "stinger"], cold=dict(voice_cut=[0.6, 0.9], burst_cut=[0.42, 0.55])),
    "case_doc": dict(
        label="Investigative case documentary",
        grade=dict(contrast=1.07, sat=0.84, tint=(1.0, 0.99, 1.0), lift=(0.016, 0.012, 0.012), vignette=0.30,
                   gamma=1.02),
        transition=dict(kind="cut", frames=0), part_xfade="fade", part_xfade_s=0.35,
        scene_sfx="whoosh", pacing=dict(max_scene=6.0, move="dolly_in", zoom=0.12),
        map_style="buildings_3d", studio="noir_case_studio", music_bpm=84,
        reveal=["bass_drop"], cold=dict(voice_cut=[0.55, 0.8], burst_cut=[0.4, 0.5])),
    "japan_life": dict(
        label="Japan life / explainer",
        grade=dict(contrast=1.04, sat=1.06, tint=(0.99, 1.0, 1.02), lift=(0.008, 0.010, 0.016), vignette=0.18,
                   gamma=0.99),
        transition=dict(kind="flash", frames=3), part_xfade="fade", part_xfade_s=0.3,
        scene_sfx="whoosh_s", pacing=dict(max_scene=5.0, move="orbit_right", zoom=0.12),
        map_style="satellite_3d", studio="tech_desk_studio", music_bpm=96,
        reveal=["chime_s"], cold=dict(voice_cut=[0.5, 0.75], burst_cut=[0.38, 0.48])),
    "warm_story": dict(
        label="Warm real-life story",
        grade=dict(contrast=1.03, sat=0.92, tint=(1.04, 1.0, 0.93), lift=(0.022, 0.015, 0.008), vignette=0.26,
                   gamma=1.0),
        transition=dict(kind="dissolve", frames=10), part_xfade="dissolve", part_xfade_s=0.5,
        scene_sfx="swell", pacing=dict(max_scene=7.0, move="dolly_in", zoom=0.08),
        map_style="satellite_3d", studio="library_studio", music_bpm=66,
        reveal=["swell"], cold=dict(voice_cut=[0.65, 0.95], burst_cut=[0.45, 0.6])),
}


def profile(name):
    p = dict(PROFILES.get(name) or PROFILES["case_doc"])
    p["name"] = name if name in PROFILES else "case_doc"
    p["theme"] = THEMES[p["name"]]
    return p


# ====================================================================== synthesis helpers
def _env(t, a, d):
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-t / d)


def _norm(y):
    y = np.asarray(y, np.float64)
    y = y / (np.abs(y).max() + 1e-9)
    return np.stack([y, y], 1) if y.ndim == 1 else y


def _st(y, width=0.0, seed=0):
    """mono -> stereo with a tiny decorrelation (Haas-ish) for width."""
    if width <= 0:
        return np.stack([y, y], 1)
    d = int(0.0004 * SR + seed % 7)
    r = np.concatenate([np.zeros(d), y[:-d]]) if d else y
    return np.stack([y, (1 - width) * y + width * r], 1)


def _tone(f, n, phase=0.0):
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * f * t + phase)


def _pianoish(f, dur, vel=1.0):
    """Additive 'felt piano' note: slightly inharmonic partials, hammer thump, long decay."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for h, (g, d) in enumerate(((1.0, 1.8), (0.42, 1.1), (0.20, 0.7), (0.10, 0.45), (0.05, 0.3)), 1):
        fh = f * h * (1 + 0.0004 * h * h)
        y += g * np.sin(2 * np.pi * fh * t) * np.exp(-t / (d * (1.4 if f < 300 else 1.0)))
    y *= np.minimum(1, t / 0.006) * vel
    return y


def _lp(x, f, order=2):
    return AU.lowpass(x, f, order)


def _hp(x, f, order=2):
    return AU.highpass(x, f, order)


# ====================================================================== SFX
def sfx(kind, seed=0):
    """Stereo float, peak 1.0.  Unknown kinds fall back to the classic palette (_classic)."""
    rng = np.random.RandomState(seed + 101)
    if kind == "typewriter":                                       # 1.1 s burst of key strikes
        n = int(1.1 * SR)
        y = np.zeros(n)
        t = 0.02
        while t < 1.0:
            a = int(t * SR)
            L = min(int(0.05 * SR), n - a)
            tt = np.arange(L) / SR
            y[a:a + L] += (_hp(rng.normal(0, 1, L), 2000) * _env(tt, 0.0002, 0.006) +
                           0.5 * np.sin(2 * np.pi * rng.uniform(1700, 2600) * tt) * _env(tt, 0.0005, 0.012))
            t += rng.uniform(0.07, 0.14)
        a = int(1.0 * SR)                                          # carriage bell
        L = n - a
        tt = np.arange(L) / SR
        y[a:] += 0.25 * np.sin(2 * np.pi * 2900 * tt) * _env(tt, 0.001, 0.08)
        return _norm(_st(y, 0.3, seed))
    if kind == "paper_flip":
        n = int(0.55 * SR)
        t = np.arange(n) / SR
        x = AU.bandpass(rng.normal(0, 1, n), 1200, 8000)
        env = np.sin(np.pi * np.clip(t / 0.32, 0, 1)) ** 1.5 * (1 + 0.6 * np.sin(2 * np.pi * 31 * t))
        snap = _hp(rng.normal(0, 1, n), 3000) * _env(np.clip(t - 0.3, 0, None), 0.001, 0.02) * (t > 0.3)
        return _norm(_st(x * env + 0.8 * snap, 0.4, seed))
    if kind == "marker":                                           # felt marker swipe
        n = int(0.6 * SR)
        t = np.arange(n) / SR
        x = AU.bandpass(rng.normal(0, 1, n), 2500, 9000) * (0.6 + 0.4 * np.sin(2 * np.pi * 47 * t))
        env = np.clip(t / 0.03, 0, 1) * np.clip((0.55 - t) / 0.08, 0, 1)
        return _norm(_st(x * env, 0.2, seed))
    if kind in ("bass_drop", "bass_hit"):
        dur = 2.2 if kind == "bass_drop" else 1.3
        n = int(dur * SR)
        t = np.arange(n) / SR
        f = (30 + 60 * np.exp(-t / 0.18)) if kind == "bass_drop" else (42 + 70 * np.exp(-t / 0.05))
        y = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(t, 0.003, 0.7 if kind == "bass_drop" else 0.35)
        y += _lp(rng.normal(0, 1, n), 500) * _env(t, 0.001, 0.06) * 0.6
        y = np.tanh(1.6 * y)
        return _norm(y)
    if kind == "glitch":                                           # digital stutter, 0.35 s
        n = int(0.35 * SR)
        y = np.zeros(n)
        a = 0
        while a < n:
            L = int(rng.uniform(0.008, 0.04) * SR)
            seg = rng.normal(0, 1, L) if rng.rand() < 0.5 else np.sign(np.sin(2 * np.pi * rng.uniform(200, 2400) *
                                                                              np.arange(L) / SR))
            y[a:a + L] = seg[:max(0, min(L, n - a))] * rng.uniform(0.3, 1.0) * (rng.rand() > 0.25)
            a += L
        y = np.round(y * 6) / 6                                    # bit crush
        return _norm(_st(_hp(y, 300), 0.6, seed))
    if kind == "stinger":                                          # thriller hit: low boom + dissonant cluster
        n = int(2.0 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * np.cumsum(55 + 40 * np.exp(-t / 0.08)) / SR) * _env(t, 0.002, 0.6)
        for f in (311.1, 329.6, 349.2, 466.2):
            y += 0.16 * np.sin(2 * np.pi * f * t + rng.rand() * 6) * _env(t, 0.01, 0.9)
        y += 0.3 * _hp(rng.normal(0, 1, n), 4000) * _env(t, 0.001, 0.05)
        return _norm(_st(np.tanh(1.3 * y), 0.5, seed))
    if kind == "horror_riser":                                     # 2.4 s detuned swell, ends dead
        n = int(2.4 * SR)
        t = np.arange(n) / SR
        u = t / t[-1]
        y = np.zeros(n)
        for k in range(6):
            f = 110 * 2 ** (k / 12.0 + 0.7 * u ** 2) * (1 + 0.004 * (k - 3))
            y += np.sin(2 * np.pi * np.cumsum(np.full(n, f) if np.isscalar(f) else f) / SR)
        y = y * u ** 2.2 + 0.5 * AU.bandpass(rng.normal(0, 1, n), 1500, 9000) * u ** 3
        y[-int(0.012 * SR):] *= np.linspace(1, 0, int(0.012 * SR))
        return _norm(_st(y, 0.5, seed))
    if kind == "clock_tick":
        n = int(0.25 * SR)
        t = np.arange(n) / SR
        y = (np.sin(2 * np.pi * 4100 * t) + 0.6 * np.sin(2 * np.pi * 2300 * t)) * _env(t, 0.0003, 0.006)
        y += 0.5 * _hp(rng.normal(0, 1, n), 5000) * _env(t, 0.0001, 0.002)
        return _norm(y)
    if kind == "swell":                                            # soft reverse-pad swell (warm_story)
        n = int(1.6 * SR)
        t = np.arange(n) / SR
        u = t / t[-1]
        y = sum(np.sin(2 * np.pi * f * t + rng.rand() * 6) for f in (261.6, 329.6, 392.0, 523.3)) * u ** 2
        y *= np.clip((1 - u) / 0.12, 0, 1)
        return _norm(_st(_lp(y, 2500), 0.5, seed))
    if kind == "check":                                            # tick + soft click
        n = int(0.35 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * np.cumsum(1500 * np.exp(-t / 0.04) + 600) / SR) * _env(t, 0.001, 0.05)
        y += 0.4 * _hp(rng.normal(0, 1, n), 3000) * _env(t, 0.0002, 0.004)
        return _norm(y)
    if kind == "cam_whoosh":                                       # darker, longer whoosh with a click
        y = AU.whoosh(0.7, seed=seed, up=False, lo=120, hi=2600)
        y = y / (np.abs(y).max() + 1e-9)
        y[:int(0.004 * SR)] += 0.3
        return _norm(y)
    v = _sfx_v21(kind, rng, seed)
    if v is not None:
        return v
    v = _sfx_v3(kind, rng, seed)
    if v is not None:
        return v
    return _classic(kind, rng, seed)


def _classic(kind, rng, seed):
    """Classic palette (was kit.doc_kit.sfx in claude_video): whoosh, whoosh_s, boom, chime, riser, subdrop,
    heartbeat, footstep, door_knock.  Unknown kinds -> whoosh."""
    if kind == "boom":
        return AU.boom(seed=seed + 3)
    if kind in ("chime", "chime_s"):
        return _norm(AU.chime(f0=659.0 if kind == "chime" else 880.0, dur=2.0 if kind == "chime" else 1.2, seed=seed))
    if kind == "whoosh_s":
        return _norm(AU.whoosh(0.28, seed=seed, up=True, lo=700, hi=7500))
    if kind == "riser":                                            # 1.7 s noise + tone sweep up, ends dead
        n = int(1.7 * SR)
        t = np.arange(n) / SR
        u = t / t[-1]
        x = AU.highpass(rng.normal(0, 1, n), 1500) * u ** 2.2
        f = 180 * (10 ** (u * 1.0))
        x = x * 0.6 + np.sin(2 * np.pi * np.cumsum(f) / SR) * u ** 1.6 * (0.7 + 0.3 * np.sin(2 * np.pi * (4 + 14 * u) * t))
        x[-int(0.01 * SR):] *= np.linspace(1, 0, int(0.01 * SR))
        return _norm(np.stack([x, x], 1))
    if kind == "subdrop":
        n = int(1.4 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * np.cumsum(32 + 46 * np.exp(-t / 0.25)) / SR) * _env(t, 0.004, 0.55)
        y += AU.lowpass(rng.normal(0, 1, n), 300) * _env(t, 0.001, 0.05) * 0.5
        return _norm(np.stack([y, y], 1))
    if kind == "heartbeat":                                        # lub-dub, felt more than heard
        n = int(0.6 * SR)
        t = np.arange(n) / SR
        y = np.zeros(n)
        for t0, g in ((0.0, 1.0), (0.18, 0.7)):
            tt = np.clip(t - t0, 0, None)
            y += (t >= t0) * g * np.sin(2 * np.pi * (48 + 30 * np.exp(-tt / 0.03)) * tt) * _env(tt, 0.003, 0.07)
        return _norm(np.stack([y, y], 1))
    if kind == "footstep":                                         # soft shoe on wood: thud + scuff
        n = int(0.32 * SR)
        t = np.arange(n) / SR
        y = AU.lowpass(rng.normal(0, 1, n), 420) * _env(t, 0.002, 0.045) * 1.4
        y += AU.bandpass(rng.normal(0, 1, n), 1500, 6000) * _env(np.clip(t - 0.02, 0, None), 0.004, 0.05) * 0.35
        return _norm(_st(y, 0.2, seed))
    if kind == "door_knock":                                       # three knuckle knocks
        n = int(0.9 * SR)
        t = np.arange(n) / SR
        y = np.zeros(n)
        for t0 in (0.0, 0.22, 0.44):
            tt = np.clip(t - t0, 0, None)
            y += (t >= t0) * (np.sin(2 * np.pi * 190 * tt) * _env(tt, 0.001, 0.05) +
                              AU.bandpass(rng.normal(0, 1, n), 800, 3500) * _env(tt, 0.0005, 0.012) * 0.6)
        return _norm(_st(y, 0.15, seed))
    return _norm(AU.whoosh(0.45, seed=seed, up=True, lo=350, hi=5500))


def _sfx_v21(kind, rng, seed):
    """v2.1 UI / digital SFX: mouse_click, bell_chime, phone_buzz, alarm, beep, radar_ping, card_slam,
    glass_crack, buzzer, power_down, denied (None for other kinds)."""
    if kind == "mouse_click":                                      # two-stage micro switch click
        n = int(0.12 * SR)
        t = np.arange(n) / SR
        y = _hp(rng.normal(0, 1, n), 2500) * _env(t, 0.0001, 0.004)
        t2 = np.clip(t - 0.055, 0, None)
        y += 0.6 * _hp(rng.normal(0, 1, n), 3000) * _env(t2, 0.0001, 0.003) * (t > 0.055)
        y += 0.5 * np.sin(2 * np.pi * 3200 * t) * _env(t, 0.0002, 0.006)
        return _norm(y)
    if kind == "bell_chime":                                       # notification bell: two bright partial-rich strikes
        n = int(1.4 * SR)
        t = np.arange(n) / SR
        y = np.zeros(n)
        for t0, f in ((0.0, 1318.5), (0.16, 1760.0)):
            tt = np.clip(t - t0, 0, None)
            for h, a in ((1, 1.0), (2.76, 0.42), (5.4, 0.18)):
                y += a * np.sin(2 * np.pi * f * h * tt) * _env(tt, 0.002, 0.45 / h) * (t >= t0)
        return _norm(_st(y, 0.3, seed))
    if kind == "phone_buzz":                                       # vibrate motor, 0.75 s
        n = int(0.75 * SR)
        t = np.arange(n) / SR
        gate = ((t % 0.38) < 0.28).astype(float)
        y = np.sign(np.sin(2 * np.pi * 150 * t)) * 0.6 + np.sin(2 * np.pi * 300 * t) * 0.4
        y = _lp(y * gate * (1 + 0.3 * np.sin(2 * np.pi * 23 * t)), 1200)
        return _norm(y * np.clip(t / 0.01, 0, 1))
    if kind in ("alarm", "beep"):
        reps = 4 if kind == "alarm" else 2
        n = int((0.18 * reps + 0.1) * SR)
        t = np.arange(n) / SR
        y = np.zeros(n)
        for k in range(reps):
            tt = t - 0.18 * k
            m = (tt >= 0) & (tt < 0.09)
            y[m] += np.sign(np.sin(2 * np.pi * (2900 if kind == "alarm" else 3900) * tt[m])) * 0.5
        return _norm(_lp(y, 7000))
    if kind == "radar_ping":                                       # sonar ping with a soft echo
        n = int(1.6 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * 1450 * t) * _env(t, 0.002, 0.35)
        te = np.clip(t - 0.28, 0, None)
        y += 0.35 * np.sin(2 * np.pi * 1450 * te) * _env(te, 0.01, 0.4) * (t > 0.28)
        return _norm(_st(y, 0.5, seed))
    if kind == "card_slam":                                        # low thump + paper slap
        n = int(0.9 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * np.cumsum(70 + 90 * np.exp(-t / 0.03)) / SR) * _env(t, 0.001, 0.22)
        y += 0.8 * AU.bandpass(rng.normal(0, 1, n), 900, 6000) * _env(t, 0.0005, 0.03)
        return _norm(np.tanh(1.5 * y))
    if kind == "glass_crack":
        n = int(0.8 * SR)
        y = np.zeros(n)
        tt = 0.0
        while tt < 0.5:
            a = int(tt * SR)
            L = min(int(0.02 * SR), n - a)
            y[a:a + L] += _hp(rng.normal(0, 1, L), 3500) * np.exp(-np.arange(L) / (0.003 * SR)) * rng.uniform(0.3, 1.0)
            tt += rng.exponential(0.035)
        return _norm(_st(y, 0.6, seed))
    if kind == "buzzer":                                           # harsh exam-hall buzzer, 0.9 s
        n = int(0.9 * SR)
        t = np.arange(n) / SR
        y = sum(np.sign(np.sin(2 * np.pi * f * t)) for f in (196.0, 207.7)) * 0.5
        y = _lp(y, 2500) * np.clip(t / 0.01, 0, 1) * np.clip((0.9 - t) / 0.05, 0, 1)
        return _norm(y)
    if kind == "power_down":                                       # falling sine + click
        n = int(0.7 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * np.cumsum(900 * np.exp(-t / 0.18) + 60) / SR) * _env(t, 0.002, 0.35)
        y[:int(0.004 * SR)] += 0.6
        return _norm(y)
    if kind == "denied":                                           # two-tone low error beep
        n = int(0.45 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * 330 * t) * ((t < 0.16)) + np.sin(2 * np.pi * 247 * t) * ((t > 0.2) & (t < 0.4))
        return _norm(_lp(y, 3000) * 0.8)
    return None


DTMF = {"1": (697, 1209), "2": (697, 1336), "3": (697, 1477), "4": (770, 1209), "5": (770, 1336),
        "6": (770, 1477), "7": (852, 1209), "8": (852, 1336), "9": (852, 1477), "0": (941, 1336),
        "*": (941, 1209), "#": (941, 1477)}


def _sfx_v3(kind, rng, seed):
    """v3 cinema SFX (None for other kinds)."""
    if kind == "siren_jp":                                        # approaching 'pee-poh' (960 / 770 Hz), 4.5 s
        n = int(4.5 * SR)
        t = np.arange(n) / SR
        hi = (np.floor(t / 0.65) % 2) == 0
        f = np.where(hi, 960.0, 770.0) * (1 + 0.012 * np.exp(-t / 1.2))          # slight Doppler as it nears
        ph = 2 * np.pi * np.cumsum(f) / SR
        y = np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.15 * np.sin(3 * ph)
        edge = np.minimum(1, np.abs(((t + 0.325) % 0.65) - 0.325) / 0.012)          # soft tone switches
        approach = (0.12 + 0.88 * np.clip(t / 3.6, 0, 1) ** 1.6) * np.minimum(1, (4.5 - t) / 0.25)
        y = y * edge * approach
        cut = 900 + 4500 * np.clip(t / 3.6, 0, 1)                                    # distance low-pass opens
        y = np.concatenate([_lp(y[i:i + SR // 4], float(cut[i])) for i in range(0, n, SR // 4)])[:n]
        return _norm(_st(y, 0.3, seed))
    if kind == "door_slam":                                       # car door: body thump + latch click
        n = int(0.7 * SR)
        t = np.arange(n) / SR
        y = np.sin(2 * np.pi * (62 + 60 * np.exp(-t / 0.03)) * t) * _env(t, 0.001, 0.12) * 1.2
        y += _lp(rng.normal(0, 1, n), 900) * _env(t, 0.0005, 0.04)
        tt = np.clip(t - 0.012, 0, None)
        y += _hp(rng.normal(0, 1, n), 2500) * _env(tt, 0.0002, 0.008) * (t > 0.012) * 0.7
        return _norm(_st(y, 0.2, seed))
    if kind == "car_engine":                                      # idling engine rumble pulling up, 3 s
        n = int(3.0 * SR)
        t = np.arange(n) / SR
        rpm = 28 + 14 * np.exp(-t / 0.9)
        ph = 2 * np.pi * np.cumsum(rpm) / SR
        y = (np.sin(ph) + 0.6 * np.sin(2 * ph + 1) + 0.3 * np.sin(3 * ph + 2)) * (0.8 + 0.2 * np.sin(ph / 2))
        y = _lp(y + 0.3 * _lp(rng.normal(0, 1, n), 200), 400) * np.minimum(1, t / 0.4) * np.minimum(1, (3.0 - t) / 0.6)
        return _norm(_st(y, 0.25, seed))
    if kind.startswith("dtmf") and kind[4:] in DTMF:               # keypad tone, 0.16 s
        lo, hi = DTMF[kind[4:]]
        n = int(0.16 * SR)
        t = np.arange(n) / SR
        y = (np.sin(2 * np.pi * lo * t) + np.sin(2 * np.pi * hi * t)) * np.minimum(1, t / 0.004) * \
            np.minimum(1, (0.16 - t) / 0.01)
        y[:int(0.006 * SR)] += _hp(rng.normal(0, 1, int(0.006 * SR)), 3000) * 0.4                      # key tap
        return _norm(y)
    if kind == "whip":                                            # whip-pan whoosh: fast, bright, short
        y = AU.whoosh(0.32, seed=seed, up=True, lo=500, hi=9000)
        y = y / (np.abs(y).max() + 1e-9)
        n = len(y)
        y *= np.linspace(0.4, 1.0, n)[:, None] if y.ndim == 2 else np.linspace(0.4, 1.0, n)
        return _norm(y)
    if kind == "resolve_chord":                                   # warm relief: major add9 swell, 5 s
        n = int(5.0 * SR)
        t = np.arange(n) / SR
        env = np.minimum(1, t / 1.2) * np.minimum(1, (5.0 - t) / 1.8)
        y = np.zeros((n, 2))
        for k, f in enumerate((130.81, 196.0, 261.63, 329.63, 392.0, 587.33)):
            for side, det in ((0, -0.25), (1, 0.25)):
                y[:, side] += np.sin(2 * np.pi * f * (1 + det / 100) * t + k) * (0.5 if k else 0.8) * env
        y[:, 0] += _pianoish(523.25, 5.0, 0.4)[:n]
        y[:, 1] += _pianoish(659.25, 5.0, 0.35)[:n]
        return _norm(_lp(y.T, 3200).T)
    if kind == "sweat_sting":                                     # tense high string swell, 1.6 s
        n = int(1.6 * SR)
        t = np.arange(n) / SR
        y = sum(np.sin(2 * np.pi * f * t + i) for i, f in enumerate((1174.7, 1244.5, 1318.5)))
        y = y * (t / t[-1]) ** 2 * (1 + 0.3 * np.sin(2 * np.pi * 7 * t))
        y[-int(0.02 * SR):] *= np.linspace(1, 0, int(0.02 * SR))
        return _norm(_st(_lp(y, 4000), 0.4, seed))
    if kind == "knife_shing":                                     # sharp metallic blade glint / unsheathing shimmer, 0.75 s
        n = int(0.75 * SR)
        t = np.arange(n) / SR
        scrape = AU.bandpass(rng.normal(0, 1, n), 3200, 9500) * _env(t, 0.002, 0.045) * 0.65
        ring = np.zeros(n)
        for f, amp, dec in ((2450.0, 1.0, 0.28), (3680.0, 0.72, 0.22), (5120.0, 0.48, 0.17), (6750.0, 0.28, 0.12)):
            sweep = f * (1.0 + 0.03 * np.exp(-t / 0.06))
            ring += amp * np.sin(2 * np.pi * np.cumsum(sweep) / SR) * _env(t, 0.004, dec)
        y = scrape + ring * 0.55
        return _norm(_st(y, 0.45, seed))
    if kind == "gavel_slam":                                      # heavy wooden gavel strike + chamber tail, 0.95 s
        from scipy import signal as _sig
        n = int(0.95 * SR)
        t = np.arange(n) / SR
        wood = (np.sin(2 * np.pi * 320.0 * t) * _env(t, 0.0008, 0.045) * 0.9
                + np.sin(2 * np.pi * 860.0 * t) * _env(t, 0.0005, 0.022) * 0.55)
        thud = np.sin(2 * np.pi * np.cumsum(68.0 + 85.0 * np.exp(-t / 0.025)) / SR) * _env(t, 0.001, 0.14) * 1.1
        crack = AU.bandpass(rng.normal(0, 1, n), 900, 4800) * _env(t, 0.0004, 0.015) * 0.75
        dry = np.tanh(1.35 * (wood + thud + crack))
        wet = _sig.fftconvolve(dry, AU.reverb_ir(0.8, seed=seed, decay=4.5)[:, 0])[:n]
        return _norm(_st(dry * 0.78 + wet * 0.35, 0.3, seed))
    if kind == "stamp_slam":                                      # heavy official ink-stamp slam onto file, 0.85 s
        n = int(0.85 * SR)
        t = np.arange(n) / SR
        sub = np.sin(2 * np.pi * np.cumsum(55.0 + 75.0 * np.exp(-t / 0.03)) / SR) * _env(t, 0.001, 0.24) * 1.2
        slap = AU.bandpass(rng.normal(0, 1, n), 700, 5200) * _env(t, 0.0004, 0.025) * 0.9
        wood = np.sin(2 * np.pi * 240.0 * t) * _env(t, 0.0006, 0.035) * 0.65
        return _norm(_st(np.tanh(1.4 * (sub + slap + wood)), 0.25, seed))
    if kind == "pen_write":                                       # quick rhythmic pen-on-notebook scribbles, 1.1 s
        n = int(1.1 * SR)
        t = np.arange(n) / SR
        y = np.zeros(n)
        for t0, dur_s in ((0.05, 0.22), (0.36, 0.26), (0.72, 0.24)):
            tt = t - t0
            m = (tt >= 0) & (tt < dur_s)
            if m.any():
                scr = AU.bandpass(rng.normal(0, 1, int(m.sum())), 1800, 5600)
                env = np.sin(np.pi * tt[m] / dur_s) ** 0.7 * (0.6 + 0.4 * np.sin(2 * np.pi * 28 * tt[m]))
                y[m] += scr * env
        return _norm(_st(y, 0.25, seed))
    return None


def as_stereo(y, n=None):
    """Any bed/clip -> float64 (n, 2).  Mono (n,), (n, 1) and channel-first (2, n) all become (n, 2), so no caller can
    hit a mono/stereo broadcast error when it mixes beds into the stereo bus."""
    y = np.asarray(y, np.float64)
    if y.ndim == 1:
        y = y[:, None]
    if y.ndim == 2 and y.shape[0] == 2 and y.shape[1] != 2:
        y = y.T
    if y.shape[1] == 1:
        y = np.repeat(y, 2, axis=1)
    if y.shape[1] != 2:
        raise ValueError("as_stereo: expected 1 or 2 channels, got shape %s" % (y.shape,))
    if n is not None and len(y) != n:
        raise ValueError("as_stereo: expected %d samples, got %d" % (n, len(y)))
    return y


def ambience(kind, dur, seed=9):
    """Location bed (stereo, RMS 1/4): night city, daytime street, apartment room, interrogation/cell/office, or stage."""
    n = int(dur * SR) + 1
    rng = np.random.RandomState(seed)
    t = np.arange(n) / SR
    if kind == "city":
        y = AU.lowpass(rng.normal(0, 1, (2, n)), 260).T * 1.0                        # traffic rumble
        y += AU.bandpass(rng.normal(0, 1, (2, n)), 500, 1800).T * 0.12 * AU.smooth_env(n, 0.3, rng, 0.2, 1)[:, None]
        y += AU.wind(dur + 0.01, seed)[:n] * 0.35
        for k in range(int(dur / 7) + 1):                                             # a car passing now and then
            c = rng.uniform(0, dur)
            g = np.exp(-((t - c) / 1.4) ** 2)
            y += (AU.lowpass(rng.normal(0, 1, n), 700) * g * 0.8)[:, None] * np.array([0.6 + 0.4 * (k % 2), 1.0 - 0.4 * (k % 2)])
    elif kind == "city_day":
        y = AU.lowpass(rng.normal(0, 1, (2, n)), 340).T * 0.55                        # lighter daytime traffic
        y += AU.bandpass(rng.normal(0, 1, (2, n)), 600, 2400).T * 0.14 * AU.smooth_env(n, 0.5, rng, 0.3, 1)[:, None]
        y += AU.wind(dur + 0.01, seed + 3)[:n] * 0.25
    elif kind == "room":
        y = AU.lowpass(rng.normal(0, 1, (2, n)), 140).T * 0.7                        # city through the glass
        y += np.sin(2 * np.pi * 50 * t)[:, None] * 0.04                               # fridge / mains hum
        y += AU.lowpass(rng.normal(0, 1, (2, n)), 3000).T * 0.03
    elif kind == "interrogation":
        hum = (np.sin(2 * np.pi * 50 * t) + 0.35 * np.sin(2 * np.pi * 100 * t)) * 0.18           # fluorescent hum
        y = np.repeat(hum[:, None], 2, axis=1)                    # stereo from the start: (n, 2), never (n, 1)
        y += AU.lowpass(rng.normal(0, 1, (2, n)), 120).T * 0.45
        y += AU.bandpass(rng.normal(0, 1, (2, n)), 800, 2600).T * 0.025
    elif kind == "callcenter":
        y = (np.sin(2 * np.pi * 60 * t) + 0.5 * np.sin(2 * np.pi * 120 * t) + 0.25 * np.sin(2 * np.pi * 180 * t))[:, None] * 0.5
        y = y + AU.bandpass(rng.normal(0, 1, (2, n)), 3000, 9000).T * 0.05 * (1 + 0.5 * np.sin(2 * np.pi * 0.3 * t))[:, None]
        y += AU.lowpass(rng.normal(0, 1, (2, n)), 200).T * 0.4
    else:
        y = AU.lowpass(rng.normal(0, 1, (2, n)), 90).T * 0.3
    return _rmsnorm(as_stereo(y, n))


def pulse_bed(dur, t0=6.0, t1=26.0, t_end=None, seed=5):
    """Dark pulsing underscore: a low filtered synth pulse whose tempo (84 -> 132 bpm 8ths), level and filter
    rise from t0 to t1 (the threat), then it decays after t_end.  Stereo, RMS 1/4 at full intensity."""
    n = int(dur * SR) + 1
    rng = np.random.RandomState(seed)
    out = np.zeros(n)
    t_end = t1 if t_end is None else t_end
    t = 0.0
    k = 0
    while t < dur:
        u = min(1.0, max(0.0, (t - t0) / max(0.1, t1 - t0)))
        bpm = 84 + 48 * u ** 1.3
        step = 60.0 / bpm / 2
        a = int(t * SR)
        m = int(min(step * 0.9, 0.3) * SR)
        if a + m < n:
            tt = np.arange(m) / SR
            f = (55.0 if k % 4 else 55.0 * 1.5) * (2 if k % 8 == 7 else 1)
            ph = 2 * np.pi * f * tt
            saw = 2 * ((ph / (2 * np.pi)) % 1) - 1
            note = (saw * 0.7 + np.sin(ph) * 0.6) * np.exp(-tt / (0.06 + 0.1 * u))
            out[a:a + m] += note * (0.35 + 0.65 * u) * (1.0 if k % 2 == 0 else 0.7)
        t += step
        k += 1
    lvl = np.clip((np.arange(n) / SR - (t0 - 3.0)) / 3.0, 0.15, 1.0)
    after = np.arange(n) / SR - t_end
    lvl *= np.where(after > 0, np.exp(-np.clip(after, 0, None) / 1.2), 1.0)
    cut = 300 + 1700 * np.clip((np.arange(n) / SR - t0) / max(0.1, t1 - t0), 0, 1)
    blk = SR // 8
    y = np.concatenate([_lp(out[i:i + blk], float(cut[i])) for i in range(0, n, blk)])[:n] * lvl
    y += AU.lowpass(rng.normal(0, 1, n), 60) * 0.1 * lvl
    st = np.stack([y, np.roll(y, int(0.0007 * SR))], 1)
    return (st / 4.0).astype(np.float32)


# semantic cue -> concrete sound per genre ("" = silent)
CUE_MAP = {
    "suspense_thriller": dict(reveal=["heartbeat", "stinger"], pin="clock_tick", type="typewriter", stamp="thud",
                              swipe="marker", flip="paper_flip", tick="clock_tick", slide="cam_whoosh", hit="stinger",
                              check="check", node="clock_tick", whoosh="cam_whoosh", shutter="shutter",
                              string="scratch", riser="horror_riser", chapter="bass_hit", count="clock_tick"),
    "case_doc": dict(reveal=["bass_drop"], pin="shutter", type="typewriter", stamp="thud", swipe="marker",
                     flip="paper_flip", tick="tick", slide="whoosh", hit="bass_hit", check="check", node="pop",
                     whoosh="whoosh", shutter="shutter", string="scratch", riser="riser", chapter="bass_hit",
                     count="tick"),
    "japan_life": dict(reveal=["chime_s"], pin="pop", type="typewriter", stamp="pop", swipe="marker",
                       flip="paper_flip", tick="tick", slide="whoosh_s", hit="chime", check="check", node="pop",
                       whoosh="whoosh_s", shutter="shutter", string="tap", riser="riser", chapter="chime",
                       count="tick"),
    "warm_story": dict(reveal=["swell"], pin="chime_s", type="typewriter", stamp="thud", swipe="marker",
                       flip="paper_flip", tick="", slide="swell", hit="chime_s", check="tap", node="chime_s",
                       whoosh="swell", shutter="", string="", riser="swell", chapter="swell", count=""),
}

TRIM = dict(whoosh=0.8, whoosh_s=0.45, paper=0.9, chime=0.8, chime_s=0.7, thud=1.0, boom=1.5, tick=0.45,
            scratch=0.35, tap=0.8, pop=0.8, shutter=0.65, riser=0.9, subdrop=2.2, heartbeat=1.2, typewriter=0.45,
            paper_flip=0.8, marker=0.55, bass_drop=1.6, bass_hit=1.3, glitch=0.55, stinger=1.0, horror_riser=0.8,
            clock_tick=0.5, swell=0.5, check=0.6, cam_whoosh=0.75,
            mouse_click=0.55, bell_chime=0.55, phone_buzz=0.7, alarm=0.4, beep=0.4, radar_ping=0.45, card_slam=1.1,
            glass_crack=0.55, buzzer=0.5, power_down=0.6, denied=0.5,
            knife_shing=0.75, gavel_slam=0.95, stamp_slam=0.85, pen_write=1.0)


def resolve_cues(genre, cues):
    """[(t, semantic_or_concrete_kind)] -> [(t, concrete_kind)] for this genre."""
    m = CUE_MAP.get(genre, CUE_MAP["case_doc"])
    out = []
    for t, k in cues:
        v = m.get(k, k)
        for kk in (v if isinstance(v, list) else [v]):
            if kk:
                out.append((t + (0.12 if kk == "stinger" else 0.0), kk))
    return out


# ====================================================================== music beds
def _chord_pad(n, chords, bar_s, detune=0.2, seed=0, oct_bass=True):
    rng = np.random.RandomState(seed)
    out = np.zeros((n, 2))
    blk = int(bar_s * SR)
    tt = np.arange(blk) / SR
    env = np.minimum(1, tt / min(2.0, bar_s / 3)) * np.minimum(1, (bar_s - tt) / min(2.0, bar_s / 3))
    for b0 in range(0, n, blk):
        ch = chords[(b0 // blk) % len(chords)]
        m = min(blk, n - b0)
        notes = list(ch) + ([ch[0] / 2] if oct_bass else [])
        for k, f0 in enumerate(notes):
            g = 0.32 if k < len(ch) else 0.45
            for det, side in ((-detune, 0), (detune, 1)):
                f = f0 * (1 + det / 100)
                out[b0:b0 + m, side] += np.sin(2 * np.pi * f * tt[:m] + rng.rand() * 6) * g * env[:m]
    return out


def _rmsnorm(x):
    return (x / (np.sqrt((x ** 2).mean()) + 1e-9) * 0.25).astype(np.float32)


def music_bed(genre, dur, seed=4):
    """Continuous underscore for the whole video (stereo float32, RMS 1/4; the mixer sets the level)."""
    from scipy import signal
    n = int(dur * SR) + 1
    rng = np.random.RandomState(seed)
    t = np.arange(n) / SR
    if genre == "suspense_thriller":
        # sub-bass drone (A1/E2 with slow beating), a dissonant high string cluster that breathes,
        # sparse low piano hits, filtered air -- no pulse: dread lives in the gaps
        drone = (np.sin(2 * np.pi * 55.0 * t) + 0.6 * np.sin(2 * np.pi * 55.4 * t + 1) +
                 0.35 * np.sin(2 * np.pi * 82.4 * t + 2)) * (0.75 + 0.25 * np.sin(2 * np.pi * t / 11.0))
        cl = sum(np.sin(2 * np.pi * f * t + rng.rand() * 6) * (0.5 + 0.5 * np.sin(2 * np.pi * t / p + k))
                 for k, (f, p) in enumerate(((622.3, 13.0), (659.3, 17.0), (698.5, 23.0), (932.3, 19.0))))
        cl = _lp(cl, 2200) * 0.09
        out = np.stack([drone * 0.9 + cl, drone * 0.9 + np.roll(cl, 300)], 1)
        step = 60.0 / 60 * 4
        for j in range(int(dur / step) + 1):
            if rng.rand() < 0.55:
                f = [55.0, 58.27, 49.0, 51.91][j % 4] * 2
                a = int((j * step + rng.uniform(0, 0.4)) * SR)
                y = _pianoish(f, 4.5, 0.55)
                L = min(len(y), n - a)
                if L > 0:
                    out[a:a + L] += y[:L, None] * 0.6
        out += signal.sosfilt(signal.butter(2, [200, 1400], "band", fs=SR, output="sos"),
                              rng.normal(0, 1, (n, 2)), axis=0) * 0.025
        return _rmsnorm(out)
    if genre == "japan_life":
        bpm = profile(genre)["music_bpm"]
        bar = 4 * 60.0 / bpm * 2
        chords = [[174.61, 220.0, 261.63, 329.63], [196.0, 246.94, 293.66, 349.23],
                  [164.81, 196.0, 246.94, 293.66], [220.0, 261.63, 329.63, 392.0]]          # Fmaj7 G7 Em7 Am7
        out = _chord_pad(n, chords, bar, 0.25, seed) * 0.55
        penta = [523.25, 587.33, 659.25, 783.99, 880.0]
        e8 = 60.0 / bpm / 2
        for j in range(int(dur / e8)):                              # plucky pentatonic arp
            if rng.rand() < 0.6:
                f = penta[(j * 3 + (j // 8)) % 5] * (0.5 if j % 16 > 11 else 1)
                a = int(j * e8 * SR)
                L = min(int(0.6 * SR), n - a)
                ts = np.arange(L) / SR
                pl = np.sin(2 * np.pi * f * ts) * np.exp(-ts / 0.18) * np.minimum(1, ts / 0.003) * 0.25
                pan = 0.3 + 0.4 * ((j * 7) % 5) / 4
                out[a:a + L, 0] += pl * (1 - pan)
                out[a:a + L, 1] += pl * pan
        sh = _hp(rng.normal(0, 1, n), 7000)                         # soft shaker on 16ths
        gate = (np.sin(2 * np.pi * t * bpm / 60 * 4) > 0.6) * (0.6 + 0.4 * (np.sin(2 * np.pi * t * bpm / 60 * 2) > 0))
        out += (sh * gate * 0.025)[:, None]
        out = signal.sosfilt(signal.butter(2, 6500, "low", fs=SR, output="sos"), out, axis=0)
        return _rmsnorm(out)
    if genre == "warm_story":
        bpm = profile(genre)["music_bpm"]
        bar = 4 * 60.0 / bpm * 2
        chords = [[261.63, 329.63, 392.0], [196.0, 246.94, 293.66], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63]]
        out = _chord_pad(n, chords, bar, 0.15, seed) * 0.5
        q = 60.0 / bpm
        for j in range(int(dur / q)):                                # felt-piano broken chords
            ch = chords[int(j * q / bar) % 4]
            if j % 4 == 3 and rng.rand() < 0.5:
                continue
            f = ch[[0, 2, 1, 2][j % 4]] * (2 if j % 8 >= 4 else 1)
            a = int((j * q + rng.uniform(0, 0.015)) * SR)
            y = _pianoish(f, 3.0, 0.5 + 0.2 * rng.rand())
            L = min(len(y), n - a)
            if L > 0:
                pan = 0.4 + 0.2 * rng.rand()
                out[a:a + L, 0] += y[:L] * (1 - pan) * 0.35
                out[a:a + L, 1] += y[:L] * pan * 0.35
        out = signal.sosfilt(signal.butter(2, 4200, "low", fs=SR, output="sos"), out, axis=0)
        sw = 0.85 + 0.15 * np.sin(2 * np.pi * t / (bar * 2))         # slow harmonic swell
        return _rmsnorm(out * sw[:, None])
    # case_doc: moody pulsing documentary underscore (Dm Bb F C), muted 8th pulse, soft low kick
    bpm = profile("case_doc")["music_bpm"]
    bar = 4 * 60.0 / bpm * 2
    chords = [[146.83, 174.61, 220.0], [116.54, 146.83, 174.61], [174.61, 220.0, 261.63], [130.81, 164.81, 196.0]]
    out = _chord_pad(n, chords, bar, 0.2, seed) * 0.45
    e8 = 60.0 / bpm / 2
    for j in range(int(dur / e8)):
        ch = chords[int(j * e8 / bar) % 4]
        a = int(j * e8 * SR)
        L = min(int(e8 * SR), n - a)
        ts = np.arange(L) / SR
        y = sum(np.sin(2 * np.pi * ch[0] / 2 * h * ts) / h for h in range(1, 5)) * np.exp(-ts / 0.09)
        y *= np.minimum(1, ts / 0.004) * (0.9 if j % 2 == 0 else 0.55)
        out[a:a + L] += (y * 0.3)[:, None]
    kt = np.arange(int(0.35 * SR)) / SR
    kick = np.sin(2 * np.pi * np.cumsum(90 * np.exp(-kt / 0.05) + 42) / SR) * np.exp(-kt / 0.2)
    for j in range(int(dur / (2 * 60.0 / bpm))):
        a = int(j * 2 * 60.0 / bpm * SR)
        L = min(len(kick), n - a)
        if L > 0:
            out[a:a + L] += (kick[:L] * 0.35)[:, None]
    out = signal.sosfilt(signal.butter(2, 2600, "low", fs=SR, output="sos"), out, axis=0)
    out += signal.sosfilt(signal.butter(2, [300, 2000], "band", fs=SR, output="sos"),
                          rng.normal(0, 1, (n, 2)), axis=0) * 0.015
    return _rmsnorm(out)


# ====================================================================== mastering
def measure(path):
    """(integrated LUFS, true peak dBTP) via ffmpeg ebur128 (4x oversampled true peak)."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true:framelog=quiet",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    i = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", r)
    p = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", r)
    f = lambda v: float(v) if v not in ("-inf",) else -math.inf          # noqa: E731
    return (f(i[-1]) if i else -70.0), (f(p[-1]) if p else -70.0)


def master(in_wav, out_wav, target=-14.0, tp=-1.0, tries=3):
    """Integrated loudness -> target, true peak <= tp: gain, 4x upsample, look-ahead limiter at
    (tp - 0.3) dB, back to 48 kHz, 16-bit; measured and corrected up to `tries` times.
    Returns (LUFS, dBTP)."""
    L0, _ = measure(in_wav)
    gain = target - L0 if math.isfinite(L0) else 0.0
    ceil = tp - 0.3
    res = (L0, 0.0)
    for _k in range(tries):
        af = ("volume=%.3fdB,aresample=192000,alimiter=limit=%.5f:attack=4:release=60:level=false:asc=1,"
              "aresample=48000" % (gain, 10 ** (ceil / 20)))
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", in_wav, "-af", af, "-c:a", "pcm_s16le", "-ar", "48000",
                        out_wav], check=True)
        L, P = measure(out_wav)
        res = (L, P)
        ok_l, ok_p = abs(L - target) <= 0.5, P <= tp + 0.05
        if ok_l and ok_p:
            break
        if not ok_p:
            ceil -= (P - tp) + 0.15
        if not ok_l:
            gain += (target - L)
    return res
