"""Renderer probe + benchmark: can this Blender render the studio's look here, on which GPU, and how fast?

    blender -b --factory-startup --python-exit-code 1 -P tools/blender_probe.py -- [--engine eevee|cycles]
            [--quick] [--glb-dir DIR]

Builds the real Fukuoka room, both characters (idle animation) and the Grease Pencil Line Art at 1080 x 1920, then
renders an animation: frames 1-4 at 8 samples and 5-7 at 24 (Eevee) / 16 (Cycles) samples.  The steady-state
seconds per frame are the gaps between written frames (the first frame of each run, with shader compilation, is
not counted), so Line Art, PNG writing and scene evaluation are all included.  Prints one line:

    PROBE_OK engine=<engine> renderer=<OpenGL renderer> s_lo=8 t_lo=<s/frame> s_hi=24 t_hi=<s/frame> build=<s>

and exits 0, or exits 1.  --quick renders only the 8-sample run (software OpenGL is slow).
"""
import argparse
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "engines", "blender_3d_stickman"))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import lookdev_bpy as LD  # noqa: E402
import sets_bpy as SETS  # noqa: E402
import stickrig_bpy as SR  # noqa: E402


def gl_renderer():
    try:
        import gpu
        return "%s | %s" % (gpu.platform.renderer_get(), gpu.platform.version_get())
    except Exception as e:                                  # noqa: BLE001
        return "unknown (%s)" % e


def run(scene, f0, f1, samples, engine, out):
    if engine == "cycles":
        scene.cycles.samples = samples
    else:
        LD._set(scene.eevee, "taa_render_samples", samples)
    scene.frame_start, scene.frame_end, scene.frame_step = f0, f1, 1
    scene.render.filepath = os.path.join(out, "probe_")
    stamps = []

    def wrote(*_):
        stamps.append(time.time())
    bpy.app.handlers.render_write.append(wrote)
    try:
        bpy.ops.render.render(animation=True)
    finally:
        bpy.app.handlers.render_write.remove(wrote)
    gaps = sorted(b - a for a, b in zip(stamps, stamps[1:]))
    if not gaps:
        raise RuntimeError("no frames written")
    return gaps[len(gaps) // 2]


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default=os.environ.get("STUDIO_ENGINE", "eevee"), choices=("eevee", "cycles"))
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--glb-dir", default=None)
    a = ap.parse_args(argv)
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    eng = LD.setup_render(sc, 1080, 1920, 30, "FULL", engine=a.engine, samples=8)
    sc.render.use_overwrite, sc.render.use_placeholder = True, False
    LD.gradient_sky(sc)
    LD.key_lights(sc)
    S = SETS.build("fukuoka_room", sc, a.glb_dir)
    coll = bpy.data.collections.new("Cast")
    sc.collection.children.link(coll)
    cast = [SR.Character("ramesh", "student", None, True, location=(0.2, 1.4), yaw_deg=-60, collection=coll,
                         nframes=10, fps=30, seed=1),
            SR.Character("officer", "japanese_police", None, None, location=(1.1, 1.3), yaw_deg=80, collection=coll,
                         nframes=10, fps=30, seed=2)]
    ctx = dict(fps=30, props=S.props, anchors=S.anchors, chars={c.name: c for c in cast})
    for c in cast:
        SR.act_talk(c, 1, 9, ctx)
        c.flush()
    cam = bpy.data.objects.new("probe_cam", bpy.data.cameras.new("probe_cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.lens = 26.0
    cam.rotation_mode = "QUATERNION"
    tgt = Vector((0.65, 1.35, 1.1))
    for f in range(1, 9):                        # the camera moves every frame, so Line Art recomputes every frame
        p = Vector((0.4 + 0.05 * f, -1.0, 1.6))
        cam.location = p
        cam.rotation_quaternion = (tgt - p).normalized().to_track_quat("-Z", "Y")
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_quaternion", frame=f)
    LD.line_art(sc)
    build = time.time() - t0
    out = tempfile.mkdtemp(prefix="probe_")
    hi = 16 if a.engine == "cycles" else 24
    t_lo = run(sc, 1, 4, 8, a.engine, out)
    t_hi = t_lo * hi / 8.0 if a.quick else run(sc, 5, 7, hi, a.engine, out)
    print("PROBE_OK engine=%s renderer=%s s_lo=8 t_lo=%.3f s_hi=%d t_hi=%.3f build=%.1f"
          % (eng.replace(" ", "_"), gl_renderer().replace(" ", "_"), t_lo, hi, t_hi, build), flush=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
