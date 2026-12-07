"""Shot list + sound events from the timed script (pure Python: shared by Blender and the audio composer, so cuts,
whooshes and footsteps land on the same frames).

Zero-blink pacing: every line is cut into shots of ~2.5 s (1.7-3.3 s), each a different camera move; a line may
name its own moves ("camera": [...]); otherwise CYCLE fills in, never repeating the previous move.
"""
import math

MOVES = ("drone_fly_in", "window_push_in", "orbit_360", "ots", "ecu_hand", "ecu_eyes", "mcu", "dutch_tilt",
         "low_angle", "high_angle", "crash_zoom", "medium", "wide", "establish", "tracking",
         "street_wide", "street_patrol", "scammer_cutaway", "scammer_ots",
         "hero_call", "hero_atm", "hero_dial", "eye_push")
CYCLE = ("medium", "ecu_eyes", "ots", "dutch_tilt", "low_angle", "ecu_hand", "orbit_360", "high_angle",
         "crash_zoom", "window_push_in", "wide")
MOVE_LOC = {
    "street_wide": "street", "street_patrol": "street", "drone_fly_in": "street",
    "scammer_cutaway": "callcenter", "scammer_ots": "callcenter",
    "hero_call": "hero", "hero_atm": "hero", "hero_dial": "hero",
}
SHOT_LEN = 2.5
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
        n = max(1, int(round(L / SHOT_LEN)))
        if len(cams) > n and L >= len(cams) * 1.15:
            n = len(cams)
        speaker = ln.get("speaker")
        cast = ln.get("_cast", ())
        base_subject = ln.get("focus") or (speaker if speaker in cast else main)
        base_counter = ln.get("counter")
        for k in range(n):
            subject = base_subject
            counter = base_counter
            loc_over = None
            if k < len(cams):
                spec = cams[k]
                if isinstance(spec, dict):
                    move = spec.get("move", "medium")
                    subject = spec.get("subject", subject)
                    counter = spec.get("counter", counter)
                    loc_over = spec.get("loc")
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
            if move.startswith("scammer_") and "scammer" in cast:
                subject = "scammer"
            loc = loc_over or MOVE_LOC.get(move, "room")
            ta, tb = a + L * k / n, a + L * (k + 1) / n
            shots.append(dict(f0=t2f(ta, fps), f1=t2f(tb, fps), t0=round(ta, 3), t1=round(tb, 3), move=move,
                              subject=subject, counter=counter, line=i, loc=loc,
                              var=((i * 7 + k * 3) % 5 - 2) / 2.0))
            prev = move
    shots[-1]["f1"] = t2f(duration, fps) + 1
    return shots


GRIP_ACTS = ("phone", "hold", "pocket_grab")
PICK_GRIP = 7 + 10 + 3     # stickrig act_phone with "pick": hand on the phone at T_IN + 10; +3 = lifting it
OPEN_MOUTH = ("A", "AA", "O", "E")


def qa_plan(lines, project, drop_frame=None, visemes=None):
    """The 4 QA contact-sheet shots, each one frame, all through the same unobstructed-camera solver as FULL.
    project.json "qa": [{"line": i, "at": 0..1, "move": ..., "subject": ..., "counter": ..., "hand": "R"}]
    replaces the automatic picks.  -> [{f0, f1, move, subject, counter, line, var, label, loc?, hand?}]"""
    cast = list(project.get("cast") or {})
    main = cast[0] if cast else None
    others = [c for c in cast if c not in (main, "scammer")]
    enter = {n: (c.get("enter_line") or 0) for n, c in (project.get("cast") or {}).items()}

    def frame(i, at):
        ln = lines[i]
        return int(ln["f0"] + min(max(at, 0.0), 0.98) * max(1, ln["f1"] - ln["f0"]))

    def acts(ln, name):
        return [a.get("do") for a in action_list((ln.get("act") or {}).get(name))]

    def present(i):
        return [n for n in cast if n != "scammer" and enter[n] <= i]

    def shot(f, move, subject, counter, i, label, **kw):
        d = dict(f0=f, f1=f + 1, move=move, subject=subject, counter=counter, line=i, var=0.0, label=label,
                 loc=kw.pop("loc", MOVE_LOC.get(move, "room")))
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

    n = len(lines)
    all_cams = [c if isinstance(c, str) else c.get("move", "") for ln in lines for c in (ln.get("camera") or [])]
    multi_loc = ("scammer" in cast) or any(m in all_cams for m in ("street_wide", "street_patrol", "hero_dial", "hero_call"))
    if multi_loc:
        i_phone = next((i for i in range(n) if "phone" in acts(lines[i], main) and i > 0), min(3, n - 1))
        i_scam = next((i for i in range(n) if "scammer_cutaway" in (lines[i].get("camera") or [])), min(1, n - 1))
        i_hero = next((i for i in range(n) if "hero_dial" in (lines[i].get("camera") or [])),
                      next((i for i in range(n) if "hero_call" in (lines[i].get("camera") or [])), 0))
        h_move = "hero_dial" if "hero_dial" in all_cams else "hero_call"
        return [
            shot(frame(0, 0.2), "street_wide", main, None, 0, "Fukuoka Night Street + Patrol Car"),
            shot(frame(i_phone, 0.35), "mcu", main, None, i_phone, "Moody 11PM Apartment (Phone at Ear)"),
            shot(frame(i_scam, 0.35), "scammer_cutaway", "scammer" if "scammer" in cast else main, None, i_scam,
                 "Dark Scammer Silhouette Cutaway"),
            shot(frame(i_hero, 0.45), h_move, main, None, i_hero, "Hero Prop ECU (110 Dial + Fingers)"),
        ]

    out = []
    # 1 -- establish: the last line before the CTA with everybody in the room and nobody walking
    room_cast = [c for c in cast if c != "scammer"]
    pool = [i for i in range(n) if len(present(i)) == len(room_cast) and not any("walk" in acts(lines[i], c) for c in room_cast)]
    i1 = ([i for i in pool if i < n - 1] or pool or [n // 2])[-1]
    out.append(shot(frame(i1, 0.5), "establish", main, others[0] if others else None, i1, "wide room"))
    # 2 -- protagonist close-up, ~0.7 s after the drop (the twist face) or mid-film
    if drop_frame:
        f2 = drop_frame + 20
        i2 = max([i for i in range(n) if lines[i]["f0"] <= f2] or [0])
    else:
        i2 = n // 2
        f2 = frame(i2, 0.5)
    out.append(shot(f2, "mcu", main, None, i2, "face close-up"))
    # 3 -- the hand gripping a prop: phone / held prop first, else the pocket grab
    pick = None
    for kinds in (("phone", "hold"), ("pocket_grab",)):
        for i in range(n):
            for spec in action_list((lines[i].get("act") or {}).get(main)):
                if spec.get("do") in kinds:
                    pick = (i, spec)
                    break
            if pick:
                break
        if pick:
            break
    if pick:
        i3, spec = pick
        side = spec.get("side", "L") if spec.get("do") == "pocket_grab" else "R"
        if spec.get("do") == "phone" and spec.get("pick"):
            f3 = lines[i3]["f0"] + PICK_GRIP
        else:
            f3 = frame(i3, 0.6 if spec.get("do") != "pocket_grab" else 0.25)
        out.append(shot(f3, "ecu_hand", main, None, i3, "hand grip", hand=side))
    else:
        out.append(shot(frame(n // 3, 0.5), "ecu_hand", main, None, n // 3, "hand"))
    # 4 -- over the protagonist's shoulder onto another character while they speak (mouth open)
    i4 = next((i for i in range(n) if lines[i].get("speaker") in others), None)
    if i4 is not None:
        ln = lines[i4]
        a, b = ln.get("fs0", ln["f0"]), ln.get("fs1", ln["f1"] - 1)
        mid = (a + b) // 2
        f4 = mid
        if visemes:
            opens = [f for f in range(a, b + 1) if f < len(visemes) and visemes[f] in OPEN_MOUTH]
            if opens:
                f4 = min(opens, key=lambda f: abs(f - mid))
        out.append(shot(f4, "ots", ln["speaker"], main, i4, "OTS + lip-sync"))
    elif others:
        i4 = next((i for i in range(n) if len(present(i)) > 1), n - 1)
        out.append(shot(frame(i4, 0.5), "ots", others[0], main, i4, "OTS"))
    else:
        out.append(shot(frame(n - 1, 0.5), "medium", main, None, n - 1, "medium"))
    return out


def walk_footsteps(t_start, dist, fps):
    """Footstep times (s) of a walk that starts at t_start and covers `dist` metres (same curve as act_walk:
    TURN_FRAMES of turning, then smoothstep-eased travel; a step lands every HALF_STRIDE metres)."""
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
        if cur.get("loc", "room") != prev.get("loc", "room") or cur["move"] == "crash_zoom":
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
            if cue.get("until_drop") and td is not None:
                t_cur = a + at
                t_lim = td - DEAD_SILENCE - 0.12
                step0 = float(cue.get("every", 0.78))
                step1 = float(cue.get("every_end", 0.40))
                span = max(0.5, t_lim - t_cur)
                while t_cur < t_lim:
                    u = min(1.0, max(0.0, (t_cur - (a + at)) / span))
                    ev.append(dict(t=t_cur, kind=kind, gain=round(gain * (0.70 + 0.35 * u), 3)))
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
                if spec.get("do") == "walk" and spec.get("to") and name in pos:
                    x0, y0 = pos[name]
                    x1, y1 = spec["to"]
                    for t in walk_footsteps(ta, math.hypot(x1 - x0, y1 - y0), fps):
                        if t < b:
                            ev.append(dict(t=t, kind="footstep", gain=0.32))
                    pos[name] = (x1, y1)
                if spec.get("dur"):
                    ta += t2f(spec["dur"], fps) / fps - 1.0 / fps

    if td is not None:
        # Remove any non-drop event starting inside the 0.35s dead-silence window [td - DEAD_SILENCE, td)
        h0, h1 = td - DEAD_SILENCE, td
        ev = [e for e in ev if not (h0 - 0.02 <= e["t"] < h1)]
        ev.append(dict(t=max(0.0, td - DEAD_SILENCE - 1.7), kind="riser", gain=0.48))
        ev.append(dict(t=td, kind="boom", gain=1.0))
        ev.append(dict(t=td, kind="subdrop", gain=0.80))
        ev.append(dict(t=td, kind="bass_drop", gain=0.65))
    ev.sort(key=lambda e: e["t"])
    return ev
