"""Blender entry point: timeline.json (from audio_sub_composer.py prepare) -> animated scene -> PNG frames.

    blender -b --factory-startup -P engines/blender_3d_stickman/render_project.py -- \
        --timeline BUILD/timeline.json --out BUILD/frames --mode QA|FULL [--glb-dir DIR] [--save-blend f.blend]

QA   : 4 composed check shots at 50 % resolution (qa_1.png .. qa_4.png) for the contact sheet -- wide room,
       face close-up, hand grip, OTS + lip-sync (shot_plan.qa_plan) -- plus a camera audit of every timeline shot
       through the same unobstructed-camera solver FULL uses.  --frames renders timeline frames instead.
FULL : every frame as f_0001.png ...; existing frames are kept, so a re-run after a disconnect resumes.
       --fps-mode 30 (every frame) | 24 (time-remapped to 24 fps, 1440 frames) | 15 (animated on twos: odd frames
       only; audio_sub_composer finish repeats each one -> 30 fps).  --part k/n renders every n-th of those frames so
       n Blender processes can share the GPU (the notebook runs 2).  Writes render_info.json for the encoder.
--engine eevee (default) | cycles (GPU fallback when there is no OpenGL GPU for Eevee), --samples N.
"""
import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import camera_director_bpy as CD  # noqa: E402
import lookdev_bpy as LD  # noqa: E402
import sets_bpy as SETS  # noqa: E402
import shot_plan as SP  # noqa: E402
import stickrig_bpy as SR  # noqa: E402

T0 = time.time()


def log(*a):
    print("[%6.1fs]" % (time.time() - T0), *a, flush=True)


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", default="QA", choices=("QA", "FULL"))
    ap.add_argument("--glb-dir", default=None)
    ap.add_argument("--save-blend", default=None)
    ap.add_argument("--frames", default=None, help="QA: comma separated frame numbers (default: 4 picked frames)")
    ap.add_argument("--engine", default=os.environ.get("STUDIO_ENGINE", "eevee"), choices=("eevee", "cycles"))
    ap.add_argument("--samples", type=int, default=None, help="render samples (FULL default: Eevee 24, Cycles 12)")
    ap.add_argument("--fps-mode", default="30", choices=("30", "24", "15"))
    ap.add_argument("--part", default="0/1", help="k/n: this process renders every n-th frame, offset k")
    ap.add_argument("--bench-samples", type=int, default=None, help="QA: samples of the full-quality timing frame")
    return ap.parse_args(argv)


def time_remap(scene, src_fps, dst_fps):
    """Render a src_fps animation at dst_fps with Blender's time stretching.  The direction of frame_map_old/new is
    verified with frame_current_final (frame dst_fps must show time src_fps)."""
    r = scene.render
    for old, new in ((dst_fps, src_fps), (src_fps, dst_fps)):
        r.frame_map_old, r.frame_map_new = old, new
        scene.frame_set(dst_fps)
        if abs(scene.frame_current_final - src_fps) < 0.05:
            return True
    r.frame_map_old = r.frame_map_new = 100
    return False


def resolve_point(name, f, chars, S):
    if name is None:
        return None
    if name in chars:
        return chars[name].world_point(f, "head")
    if name in S.props:
        return S.props[name].matrix_world.translation.copy()
    if name in S.anchors:
        return Vector(S.anchors[name])
    return None


def summarize(report, log, what):
    ok = sum(1 for r in report if r["ok"] and not r["changed"])
    moved = [r for r in report if r["ok"] and r["changed"]]
    bad = [r for r in report if not r["ok"]]
    log("camera %s: %d shots -- %d clear as planned, %d re-angled/pulled in, %d NOT fully clear"
        % (what, len(report), ok, len(moved), len(bad)))


def main():
    a = parse()
    tl = json.load(open(a.timeline, encoding="utf-8"))
    P, fps, N = tl["project"], tl["fps"], tl["frames"]
    W, H = (1920, 1080) if P.get("aspect_ratio") == "16:9" else (1080, 1920)
    os.makedirs(a.out, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, N
    eng = LD.setup_render(scene, W, H, fps, a.mode, engine=a.engine,
                          samples=a.samples if a.mode == "FULL" else None)
    LD.gradient_sky(scene, **(P.get("sky") or {}))
    LD.key_lights(scene, mood=P.get("mood", "night"))
    log("engine", eng, "| %dx%d @ %d fps, %d frames, mode %s" % (W, H, fps, N, a.mode))

    tex_dir = os.path.join(os.path.dirname(os.path.abspath(a.timeline)), "textures")
    S = SETS.build(P.get("set", "fukuoka_room"), scene, a.glb_dir, P.get("glb"), P.get("props"),
                   tex_dir=tex_dir if os.path.isdir(tex_dir) else None)
    log("set built:", len(S.props), "props")

    ccoll = bpy.data.collections.new("Cast")
    scene.collection.children.link(ccoll)
    chars = {}
    for i, (name, c) in enumerate(P["cast"].items()):
        ch = SR.Character(name, c.get("preset", "civilian"), c.get("colors"), c.get("glasses"),
                          location=c.get("spawn", (0, 0)), yaw_deg=c.get("yaw", 0.0), collection=ccoll,
                          nframes=N, fps=fps, seed=i + 1)
        chars[name] = ch
        enter = c.get("enter_line")
        if enter is not None and 0 < enter < len(tl["lines"]):             # hidden until their entrance
            kh = SR.Keys(ch.mesh, name + "_vis")
            kh.add("hide_render", 0, 0, 1.0, "CONSTANT")
            kh.add("hide_render", 0, tl["lines"][enter]["f0"], 0.0, "CONSTANT")
            kh.flush()
    log("cast:", ", ".join("%s(%s)" % (n, c.preset) for n, c in chars.items()))

    # ------------------------------------------------------------------ acting
    ctx = dict(fps=fps, props=S.props, anchors=S.anchors, chars=chars)
    expr = {n: c.get("expr", "neutral") for n, c in P["cast"].items()}
    lines = tl["lines"]
    for i, ln in enumerate(lines):
        f0, f1 = ln["f0"], ln["f1"]
        for name, ch in chars.items():
            default = "talk" if ln.get("speaker") == name else "idle"
            specs = SP.action_list((ln.get("act") or {}).get(name, default))
            t = f0
            for k, spec in enumerate(specs):
                fe = f1 if (k == len(specs) - 1 or not spec.get("dur")) else min(f1, t + int(round(spec["dur"] * fps)))
                do = spec.get("do", "idle")
                fn = SR.ACTIONS.get(do, SR.act_idle)
                kw = {}
                if do == "walk":
                    kw = dict(to=spec.get("to"), face_yaw=spec.get("face"), keep=tuple(spec.get("keep", ())))
                elif do in ("phone", "hold", "pocket_grab"):
                    pname = spec.get("prop", {"phone": "phone", "hold": "case_file", "pocket_grab": "atm_card"}[do])
                    prop = S.props.get(pname)
                    kw = dict(prop=prop, offset=SETS.GRIP_OFFSET.get(pname))
                    if do == "phone":
                        if spec.get("pick") and prop is not None:
                            kw["pick_from"] = tuple(prop.location)
                        if spec.get("tremble"):
                            kw["tremble"] = True
                    if do == "pocket_grab":
                        kw["side"] = spec.get("side", "L")
                elif do == "point":
                    kw = dict(target=resolve_point(spec.get("at"), t, chars, S))
                fn(ch, t, fe, ctx, **kw)
                t = fe
            if (ln.get("expr") or {}).get(name):
                expr[name] = ln["expr"][name]
            ch.set_expression(f0, f1, expr[name])
        sp = ln.get("speaker")
        if sp in chars:
            fs0, fs1 = ln["fs0"], ln["fs1"]
            chars[sp].lipsync(fs0, fs1 + 1, tl["visemes"][fs0:fs1 + 1])
    for ch in chars.values():
        ch.flush()
    log("acting keyed")

    # ------------------------------------------------------------------ camera (unobstructed-camera solver)
    occ = CD.Occluders(S.occluders, chars, bpy.context.evaluated_depsgraph_get())
    log("camera occluders:", ", ".join(sorted(occ.trees)))
    D = CD.Director(scene, S.room, fps, chars, S.props, S.anchors, occluders=occ,
                    rooms=getattr(S, "rooms", None), log=log)
    qa_shots = None
    if a.mode == "QA" and not a.frames:
        log("camera audit of the FULL timeline:")
        for sh in tl["shots"]:
            D.solve(sh, sh["f0"], min(sh["f1"], N + 1))
        summarize(D.report, log, "timeline")
        D.report = []
        qa_shots = SP.qa_plan(lines, P, tl.get("drop_frame"), tl.get("visemes"))
        D.bake(qa_shots, N)
        summarize(D.report, log, "QA")
        for k, q in enumerate(qa_shots, 1):
            log("QA %d: frame %d  %-9s %s (line %d)" % (k, q["f0"], q["move"], q["label"], q["line"] + 1))
    else:
        D.bake(tl["shots"], N)
        summarize(D.report, log, "timeline")

    # ------------------------------------------------------------------ eyes / head tracking + face
    line_of = [0] * (N + 2)
    for i, ln in enumerate(lines):
        for f in range(ln["f0"], min(ln["f1"], N + 1)):
            line_of[f] = i
    for i in range(1, N + 2):
        if line_of[i] == 0 and i > lines[0]["f1"]:
            line_of[i] = line_of[i - 1]
    for name, ch in chars.items():
        def target(f, name=name, ch=ch):
            ln = lines[line_of[min(max(f, 1), N + 1)]]
            spk = ln.get("speaker")
            dflt = "camera" if (spk == name or spk not in chars) else spk
            spec = (ln.get("look") or {}).get(name, dflt)
            if spec == "camera":
                cp = D.cam_pos(f)
                if cp is not None and (cp - ch.world_point(f, "head")).length < 12.0:
                    return cp
                return None
            if spec == "front":
                return None
            if spec == "down":
                return ch.world_point(f, "head") + ch.front(f) * 0.8 - Vector((0, 0, 0.9))
            return resolve_point(spec, f, chars, S)
        look = ch.bake_look(target)
        ch.bake_face(look)
        ch.flush()
    log("eyes, blinks, lip-sync keyed")

    # ------------------------------------------------------------------ animated scene props & lights
    anim = getattr(S, "animated", None) or {}
    if "patrol_lights" in anim:
        lamps = anim["patrol_lights"]
        pflash = anim.get("patrol_flash")
        for f in range(1, N + 1, 7):
            left_on = ((f // 7) % 2) == 0
            for idx, (lo, mat) in enumerate(lamps):
                emi = next((n for n in mat.node_tree.nodes if n.type == "EMISSION"), None)
                if emi is not None:
                    emi.inputs["Strength"].default_value = 12.0 if ((idx == 0) == left_on) else 0.6
                    emi.inputs["Strength"].keyframe_insert("default_value", frame=f)
            if pflash is not None:
                pflash.data.energy = 260.0 if left_on else 170.0
                pflash.data.keyframe_insert("energy", frame=f)
                pflash.location.x = 2.05 if left_on else 2.75
                pflash.keyframe_insert("location", frame=f)
    if "hero_atm_card" in anim:
        card = anim["hero_atm_card"]
        base_loc = card.location.copy()
        base_rot = card.rotation_euler.copy()
        for f in range(1, N + 1, 3):
            t = f / fps
            card.location = (base_loc.x, base_loc.y, base_loc.z + 0.025 * math.sin(t * 2.4))
            card.rotation_euler = (base_rot.x + 0.06 * math.sin(t * 1.7),
                                   base_rot.y + 0.08 * math.cos(t * 1.3),
                                   base_rot.z + 0.05 * math.sin(t * 1.1))
            card.keyframe_insert("location", frame=f)
            card.keyframe_insert("rotation_euler", frame=f)
    if "hero_phone_call" in anim:
        hp = anim["hero_phone_call"]
        base_loc = hp.location.copy()
        buzz_ts = [e["t"] for e in tl.get("events", []) if e["kind"] == "phone_buzz"]
        for f in range(1, N + 1, 2):
            t = (f - 1) / fps
            vib = any(0.0 <= t - bt <= 0.65 for bt in buzz_ts)
            dx = 0.004 * (1 if (f % 4 == 0) else -1) if vib else 0.0
            hp.location = (base_loc.x + dx, base_loc.y, base_loc.z)
            hp.keyframe_insert("location", frame=f)
    if "hero_dial_hand" in anim:
        dh = anim["hero_dial_hand"]
        kh = SR.Keys(dh, "hero_dial_hand_act")
        # keypad button offsets in world space for 1 -> 1 -> 0
        key_pos = {"dtmf1": Vector((-50.032, -0.042, 1.245)), "dtmf0": Vector((-50.002, -0.052, 1.158))}
        rest_p = Vector((-49.94, -0.08, 1.15))
        kh.vec("location", 1, rest_p, "BEZIER")
        dtmf_ev = [e for e in tl.get("events", []) if e["kind"] in key_pos]
        for e in dtmf_ev:
            fc = SP.t2f(e["t"], fps)
            tgt_p = key_pos[e["kind"]]
            hover_p = tgt_p + Vector((0.02, -0.035, 0.0))
            kh.vec("location", max(1, fc - 4), hover_p, "BEZIER")
            kh.vec("location", fc, tgt_p, "BEZIER")
            kh.vec("location", fc + 3, hover_p, "BEZIER")
        if not dtmf_ev:
            kh.vec("location", 1, key_pos["dtmf1"], "BEZIER")
        kh.flush()

    LD.line_art(scene, color=P.get("ink", "#1B1820"), thickness=P.get("line_thickness"))
    log("line art on")
    if a.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.save_blend))

    # ------------------------------------------------------------------ render
    if a.mode == "QA":
        if a.frames:
            frames = [int(x) for x in a.frames.split(",")]
        else:
            frames = [q["f0"] for q in qa_shots]
        times = []
        for k, f in enumerate(frames[:8], 1):
            scene.frame_set(f)
            scene.render.filepath = os.path.join(os.path.abspath(a.out), "qa_%d.png" % k)
            t1 = time.time()
            bpy.ops.render.render(write_still=True)
            times.append(time.time() - t1)
            log("QA frame %d -> qa_%d.png  (%.2f s)" % (f, k, times[-1]))
        if not a.frames:
            # one frame at FULL quality (100 %, FULL samples, a new frame so Line Art recomputes) for the estimate
            scene.render.resolution_percentage = 100
            bs = a.bench_samples or (12 if a.engine == "cycles" else 24)
            if a.engine == "cycles":
                scene.cycles.samples = bs
            else:
                LD._set(scene.eevee, "taa_render_samples", bs)
            scene.frame_set(frames[0] + 1)
            scene.render.filepath = os.path.join(os.path.abspath(a.out), "bench_full.png")
            t1 = time.time()
            bpy.ops.render.render(write_still=True)
            log("BENCH full-quality frame (%dx%d, %d samples, %s): %.2f s   QA frames avg %.2f s"
                % (W, H, bs, eng, time.time() - t1, sum(times[1:] or times) / len(times[1:] or times)))
    else:
        k, n = (int(x) for x in a.part.split("/"))
        step, out_fps, n_out = 1, fps, N
        if a.fps_mode == "15":
            step = 2                                   # animated on twos; finish repeats every frame
        elif a.fps_mode == "24":
            if time_remap(scene, fps, 24):
                out_fps, n_out = 24, int(round(N * 24.0 / fps))
            else:
                log("WARNING: time remap unavailable; rendering all %d frames at %d fps" % (N, fps))
        scene.frame_start, scene.frame_end, scene.frame_step = 1 + k * step, n_out, step * n
        todo = len(range(scene.frame_start, n_out + 1, scene.frame_step))
        json.dump(dict(fps_mode=a.fps_mode if out_fps != fps or step != 1 else "30", out_fps=out_fps, step=step,
                       count=n_out, engine=eng, samples=a.samples),
                  open(os.path.join(a.out, "render_info.json"), "w"))
        log("FULL part %d/%d: %d frames (of %d, step %d) at %d fps out" % (k + 1, n, todo, n_out, step, out_fps))
        scene.render.filepath = os.path.join(os.path.abspath(a.out), "f_")
        stats = {"n": 0, "t": time.time()}

        def post(sc, *_):
            stats["n"] += 1
            if stats["n"] % 20 == 0 or stats["n"] == 3:
                el = time.time() - stats["t"]
                left = (todo - stats["n"]) * el / stats["n"]
                log("part %d: %d/%d frames  %.2f s/frame  ~%.1f min left" % (k + 1, stats["n"], todo, el / stats["n"],
                                                                              left / 60))
        bpy.app.handlers.render_post.append(post)
        bpy.ops.render.render(animation=True)
    log("done")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
