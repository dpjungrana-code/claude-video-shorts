"""Shot list + sound events from the timed script (pure Python: shared by Blender and the audio composer, so cuts,
whooshes and footsteps land on the same frames).

Zero-blink pacing: every line is cut into shots of ~2.2-2.6 s (never > 3.4 s), each a different camera move;
a line may name its own moves ("camera": [...]); otherwise CYCLE fills in, never repeating the previous move.
"""
import math

MOVES = (
    # Set 1 (Fukuoka Night Street)
    "street_drone", "street_wide", "street_patrol", "street_arrest_dutch",
    # Set 1B (Daytime Fukuoka Street)
    "day_tracking", "day_medium", "day_pullback",
    # Set 2 (1K Apartment)
    "drone_fly_in", "window_push_in", "orbit_360", "ots", "ecu_hand", "ecu_eyes", "eye_push",
    "mcu", "dutch_tilt", "low_angle", "high_angle", "crash_zoom", "medium", "wide", "establish", "tracking",
    # Set 3 (Spotlight Stage) & Set 3B (Detention Cell)
    "stage_visa", "cell_push",
    # Set 4 (Prosecutors Office 福岡地方検察庁)
    "prosecutor_ext", "prosecutor_desk", "crash_zoom_q",
    # Set 5 (Police Interrogation Room 警察署)
    "interrogation_wide", "interrogation_mcu", "interrogation_notes", "interrogation_ots",
    # Hero Prop ECU Bays
    "hero_knife", "hero_stamp", "hero_magnifier", "hero_jacket_grab", "hero_no_injury",
)
CYCLE = ("medium", "ecu_eyes", "ots", "dutch_tilt", "low_angle", "ecu_hand", "orbit_360", "high_angle",
         "crash_zoom", "window_push_in", "wide")
MOVE_LOC = {
    "street_drone": "street_night", "street_wide": "street_night",
    "street_patrol": "street_night", "street_arrest_dutch": "street_night",
    "day_tracking": "street_day", "day_medium": "street_day", "day_pullback": "street_day",
    "stage_visa": "stage",
    "cell_push": "cell",
    "prosecutor_ext": "prosecutor", "prosecutor_desk": "prosecutor", "crash_zoom_q": "prosecutor",
    "interrogation_wide": "interrogation", "interrogation_mcu": "interrogation",
    "interrogation_notes": "interrogation", "interrogation_ots": "interrogation",
    "hero_knife": "hero", "hero_stamp": "hero", "hero_magnifier": "hero",
    "hero_jacket_grab": "hero", "hero_no_injury": "hero",
}
SHOT_LEN = 2.4
DEAD_SILENCE = 0.35        # total dead silence (s) right before the drop boom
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
    """-> [{f0, f1, move, subject, counter, line, var, loc}] covering frames 1..N+1 contiguously."""
    spans = line_spans(lines, duration)
    shots, prev, k_cycle = [], None, seed % len(CYCLE)
    for i, (ln, (a, b)) in enumerate(zip(lines, spans)):
        L = b - a
        cams = list(ln.get("camera") or [])
        n = max(1, int(math.ceil(L / 3.2)))
        n = max(n, int(round(L / SHOT_LEN)))
        if len(cams) > n:
            n = len(cams)
        speaker = ln.get("speaker")
        cast = ln.get("_cast", ())
        base_subject = ln.get("focus") or (speaker if speaker in cast else main)
        base_counter = ln.get("counter")
        base_loc = ln.get("loc", "room")
        for k in range(n):
            subject = base_subject
            counter = base_counter
            loc_over = None
            freeze = False
            if k < len(cams):
                spec = cams[k]
                if isinstance(spec, dict):
                    move = spec.get("move", "medium")
                    subject = spec.get("subject", subject)
                    counter = spec.get("counter", counter)
                    loc_over = spec.get("loc")
                    freeze = bool(spec.get("freeze", False))
                else:
                    move = spec
            else:
                move = CYCLE[k_cycle % len(CYCLE)]
                k_cycle += 1
                if move == prev:
                    move = CYCLE[k_cycle % len(CYCLE)]
                    k_cycle += 1
            if move not in MOVES:
                move = "medium"
            loc = loc_over or MOVE_LOC.get(move, base_loc)
            ta, tb = a + L * k / n, a + L * (k + 1) / n
            shots.append(dict(f0=t2f(ta, fps), f1=t2f(tb, fps), t0=round(ta, 3), t1=round(tb, 3), move=move,
                              subject=subject, counter=counter, line=i, loc=loc, freeze=freeze,
                              var=((i * 7 + k * 3) % 5 - 2) / 2.0))
            prev = move
    shots[-1]["f1"] = t2f(duration, fps) + 1
    return shots


GRIP_ACTS = ("phone", "hold", "pocket_grab")
PICK_GRIP = 7 + 10 + 3
OPEN_MOUTH = ("A", "AA", "O", "E")


def qa_plan(lines, project, drop_frame=None, visemes=None):
    """The 4 QA contact-sheet shots, each one frame, all through the same unobstructed-camera solver as FULL."""
    cast = list(project.get("cast") or {})
    main = cast[0] if cast else None

    def frame(i, at):
        i = min(max(0, i), len(lines) - 1)
        ln = lines[i]
        return int(ln["f0"] + min(max(at, 0.0), 0.98) * max(1, ln["f1"] - ln["f0"]))

    def shot(f, move, subject, counter, i, label, **kw):
        d = dict(f0=f, f1=f + 1, move=move, subject=subject, counter=counter, line=i, var=0.0, label=label,
                 loc=kw.pop("loc", MOVE_LOC.get(move, lines[i].get("loc", "room"))))
        d.update(kw)
        return d

    custom = project.get("qa")
    if custom:
        out = []
        for k, q in enumerate(custom[:8]):
            i = int(q.get("line", 0))
            mv = q.get("move", "medium")
            out.append(shot(frame(i, float(q.get("at", 0.5))), mv, q.get("subject", main),
                            q.get("counter"), i, q.get("label", "qa%d" % (k + 1)),
                            **{k2: q[k2] for k2 in ("hand", "var", "pane", "loc") if k2 in q}))
        return out

    # Fallback 4 QA shots for the real Fukuoka story
    return [
        shot(frame(0, 0.35), "street_wide", main, "officer", 0,
             "Fukuoka Night Street + Patrol Car", loc="street_night"),
        shot(frame(min(3, len(lines) - 1), 0.45), "ots", main, "girlfriend", min(3, len(lines) - 1),
             "3D Apartment Argument (OTS)", loc="room"),
        shot(frame(min(5, len(lines) - 1), 0.35), "hero_knife", main, None, min(5, len(lines) - 1),
             "ECU 5-Finger Hand Gripping Knife", loc="hero"),
        shot(frame(min(12, len(lines) - 1), 0.45), "interrogation_wide", main, "officer", min(12, len(lines) - 1),
             "3D Interrogation Room", loc="interrogation"),
    ]


def walk_footsteps(t_start, dist, fps):
    """Footstep times (s) of a walk that starts at t_start and covers `dist` metres."""
    if dist < 0.05:
        return []
    tw0 = t_start + TURN_FRAMES / fps
    T = dist / WALK_SPEED + 2.0 / fps
    out, k = [], 1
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


def sound_events(lines, shots, duration, fps, cast_spawn, drop_line=None, drop_time=None):
    """Sound cue list [{t, kind, gain}] from cuts (whip-pan on location switch), accelerating heartbeat,
    per-line SFX, footsteps, and the 0.35 s dead-silence + sub-bass drop."""
    ev = []
    td = drop_time if drop_time is not None else (
        lines[drop_line]["t0"] if (drop_line is not None and 0 < drop_line < len(lines)) else None
    )
    for prev, cur in zip(shots, shots[1:]):
        if cur.get("loc", "room") != prev.get("loc", "room") or cur["move"] in ("crash_zoom", "crash_zoom_q"):
            ev.append(dict(t=max(0.0, cur["t0"] - 0.14), kind="whip", gain=0.45))
        else:
            ev.append(dict(t=max(0.0, cur["t0"] - 0.16), kind="cam_whoosh", gain=0.22))

    pos = {k: tuple(v) for k, v in cast_spawn.items()}
    spans = line_spans(lines, duration)
    for i, (ln, (a, b)) in enumerate(zip(lines, spans)):
        for cue in ln.get("sfx") or []:
            kind = cue["kind"]
            at = float(cue.get("at", 0.0))
            gain = float(cue.get("gain", 0.6))
            if cue.get("until_line") is not None or (cue.get("until_drop") and td is not None):
                if cue.get("until_line") is not None:
                    ul = min(len(spans) - 1, int(cue["until_line"]))
                    t_lim = spans[ul][1] - 0.08
                else:
                    t_lim = td - DEAD_SILENCE - 0.12
                t_cur = a + at
                step0 = float(cue.get("every", 0.72))
                step1 = float(cue.get("every_end", 0.38))
                span = max(0.5, t_lim - t_cur)
                while t_cur < t_lim:
                    u = min(1.0, max(0.0, (t_cur - (a + at)) / span))
                    ev.append(dict(t=t_cur, kind=kind, gain=round(gain * (0.72 + 0.35 * u), 3)))
                    t_cur += step0 + (step1 - step0) * (u ** 1.15)
                continue
            reps = int(cue.get("repeat", 1))
            every = float(cue.get("every", 0.8))
            for r in range(reps):
                t = a + at + r * every
                if t < b:
                    ev.append(dict(t=t, kind=kind, gain=gain))
        for name, specs in (ln.get("act") or {}).items():
            ta = a
            for spec in action_list(specs):
                if spec.get("do") in ("walk", "walk_briefcase") and spec.get("to") and name in pos:
                    x0, y0 = pos[name]
                    x1, y1 = spec["to"]
                    for t in walk_footsteps(ta, math.hypot(x1 - x0, y1 - y0), fps):
                        if t < b:
                            ev.append(dict(t=t, kind="footstep", gain=0.30))
                    pos[name] = (x1, y1)
                if spec.get("dur"):
                    ta += t2f(spec["dur"], fps) / fps - 1.0 / fps

    if td is not None:
        h0, h1 = td - DEAD_SILENCE, td
        ev = [e for e in ev if not (h0 - 0.02 <= e["t"] < h1)]
        ev.append(dict(t=max(0.0, td - DEAD_SILENCE - 1.7), kind="riser", gain=0.46))
        ev.append(dict(t=td, kind="boom", gain=1.0))
        ev.append(dict(t=td, kind="subdrop", gain=0.82))
        ev.append(dict(t=td, kind="bass_drop", gain=0.65))
        ev.append(dict(t=td, kind="stamp_slam", gain=0.88))
    ev.sort(key=lambda e: e["t"])
    return ev
