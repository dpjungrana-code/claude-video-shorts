"""Shot list + sound events from the timed script (pure Python: shared by Blender and the audio composer, so cuts,
whooshes and footsteps land on the same frames).

Zero-blink pacing: every line is cut into shots of ~2.5 s (1.7-3.3 s), each a different camera move; a line may
name its own moves ("camera": [...]); otherwise CYCLE fills in, never repeating the previous move.
"""
import math

MOVES = ("drone_fly_in", "window_push_in", "orbit_360", "ots", "ecu_hand", "ecu_eyes", "dutch_tilt",
         "low_angle", "high_angle", "crash_zoom", "medium", "wide", "tracking")
CYCLE = ("medium", "ecu_eyes", "ots", "dutch_tilt", "low_angle", "ecu_hand", "orbit_360", "high_angle",
         "crash_zoom", "window_push_in", "wide")
SHOT_LEN = 2.5
WALK_SPEED = 0.95          # m/s  (stickrig_bpy.act_walk uses the same numbers)
HALF_STRIDE = 0.36
TURN_FRAMES = 6


def t2f(t, fps):
    """Time (s) -> Blender frame (frames start at 1)."""
    return 1 + int(round(t * fps))


def action_list(spec):
    """A line's action for one character: "idle" | {"do": ...} | [{"do": ..., "dur": s}, ...] -> list of dicts."""
    if spec is None:
        return []
    if isinstance(spec, (str, dict)):
        spec = [spec]
    return [{"do": s} if isinstance(s, str) else dict(s) for s in spec]


def line_spans(lines, duration):
    """Each line owns [start, next start): the cut lands 0.12 s before its speech (first line from 0)."""
    out = []
    for i, ln in enumerate(lines):
        a = 0.0 if i == 0 else max(0.0, ln["t0"] - 0.12)
        b = duration if i == len(lines) - 1 else max(a + 0.5, lines[i + 1]["t0"] - 0.12)
        out.append((a, b))
    return out


def plan_shots(lines, duration, fps, main, seed=0):
    """-> [{f0, f1, move, subject, counter, line, var}] covering frames 1..N+1 contiguously."""
    spans = line_spans(lines, duration)
    shots, prev, k_cycle = [], None, seed % len(CYCLE)
    for i, (ln, (a, b)) in enumerate(zip(lines, spans)):
        L = b - a
        n = max(1, int(round(L / SHOT_LEN)))
        cams = list(ln.get("camera") or [])
        speaker = ln.get("speaker")
        subject = ln.get("focus") or (speaker if speaker in ln.get("_cast", ()) else main)
        counter = ln.get("counter")
        for k in range(n):
            if k < len(cams):
                move = cams[k]
            else:
                move = CYCLE[k_cycle % len(CYCLE)]
                k_cycle += 1
                if move == prev:
                    move = CYCLE[k_cycle % len(CYCLE)]
                    k_cycle += 1
            if move not in MOVES:
                move = "medium"
            ta, tb = a + L * k / n, a + L * (k + 1) / n
            shots.append(dict(f0=t2f(ta, fps), f1=t2f(tb, fps), t0=round(ta, 3), t1=round(tb, 3), move=move,
                              subject=subject, counter=counter, line=i, var=((i * 7 + k * 3) % 5 - 2) / 2.0))
            prev = move
    shots[-1]["f1"] = t2f(duration, fps) + 1
    return shots


def walk_footsteps(t_start, dist, fps):
    """Footstep times (s) of a walk that starts at t_start and covers `dist` metres (same curve as act_walk:
    TURN_FRAMES of turning, then smoothstep-eased travel; a step lands every HALF_STRIDE metres)."""
    if dist < 0.05:
        return []
    tw0 = t_start + TURN_FRAMES / fps
    T = dist / WALK_SPEED + 2.0 / fps
    out, k = [], 1
    # invert the smootherstep numerically
    while k * HALF_STRIDE < dist:
        target = k * HALF_STRIDE / dist
        lo, hi = 0.0, 1.0
        for _ in range(30):
            m = (lo + hi) / 2
            s = m * m * m * (m * (m * 6 - 15) + 10)
            lo, hi = (m, hi) if s < target else (lo, m)
        out.append(tw0 + lo * T)
        k += 1
    out.append(tw0 + T)
    return out


def sound_events(lines, shots, duration, fps, cast_spawn, drop_line=None):
    """Sound cue list [{t, kind, gain}] from cuts, per-line cues, walks and the drop."""
    ev = []
    for sh in shots[1:]:
        ev.append(dict(t=max(0.0, sh["t0"] - 0.16), kind="cam_whoosh", gain=0.22))
    pos = {k: tuple(v) for k, v in cast_spawn.items()}
    spans = line_spans(lines, duration)
    for i, (ln, (a, b)) in enumerate(zip(lines, spans)):
        for cue in ln.get("sfx") or []:
            kind, at, gain = cue["kind"], float(cue.get("at", 0.0)), float(cue.get("gain", 0.6))
            reps, every = int(cue.get("repeat", 1)), float(cue.get("every", 0.8))
            for r in range(reps):
                t = a + at + r * every
                if t < b:
                    ev.append(dict(t=t, kind=kind, gain=gain))
        for name, specs in (ln.get("act") or {}).items():
            ta = a
            for spec in action_list(specs):
                if spec.get("do") == "walk" and spec.get("to") and name in pos:
                    x0, y0 = pos[name]
                    x1, y1 = spec["to"]
                    for t in walk_footsteps(ta, math.hypot(x1 - x0, y1 - y0), fps):
                        if t < b:
                            ev.append(dict(t=t, kind="footstep", gain=0.32))
                    pos[name] = (x1, y1)
                if spec.get("dur"):
                    ta += t2f(spec["dur"], fps) / fps - 1.0 / fps
    if drop_line is not None and 0 < drop_line < len(lines):
        td = lines[drop_line]["t0"]
        ev.append(dict(t=max(0.0, td - 0.3 - 1.7), kind="riser", gain=0.45))
        ev.append(dict(t=td, kind="boom", gain=1.0))
        ev.append(dict(t=td, kind="subdrop", gain=0.7))
    ev.sort(key=lambda e: e["t"])
    return ev
