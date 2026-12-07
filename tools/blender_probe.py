"""Can this Blender render Eevee + Grease Pencil Line Art here, and on which GPU?

    blender -b --factory-startup --python-exit-code 1 -P tools/blender_probe.py

Prints 'PROBE_OK renderer=<GL renderer> engine=<engine> seconds=<t>' and exits 0, or exits 1.
The Colab notebook tries: plain background  ->  VirtualGL (EGL on the T4)  ->  Xvfb (software GL, slow).
"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "engines", "blender_3d_stickman"))

import bpy  # noqa: E402

import lookdev_bpy as LD  # noqa: E402


def main():
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    eng = LD.setup_render(sc, 270, 480, 30, "FULL")
    sc.eevee.taa_render_samples = 4
    LD.gradient_sky(sc)
    LD.key_lights(sc)
    me = bpy.data.meshes.new("probe")
    me.from_pydata([(-.5, -.5, 0), (.5, -.5, 0), (.5, .5, 0), (-.5, .5, 0), (-.5, -.5, 1), (.5, -.5, 1), (.5, .5, 1),
                    (-.5, .5, 1)], [], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    ob = bpy.data.objects.new("probe", me)
    sc.collection.objects.link(ob)
    me.materials.append(LD.toon_material("probe_toon", "#F5EFE6"))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    cam.location = (2.2, -2.6, 1.8)
    cam.rotation_euler = (1.15, 0, 0.7)
    sc.camera = cam
    LD.line_art(sc)
    sc.render.filepath = os.path.join(tempfile.gettempdir(), "blender_probe.png")
    bpy.ops.render.render(write_still=True)
    renderer = "?"
    try:
        import gpu
        renderer = gpu.platform.renderer_get()
    except Exception as e:                                  # noqa: BLE001
        renderer = "unknown (%s)" % e
    print("PROBE_OK renderer=%s engine=%s seconds=%.1f" % (renderer, eng, time.time() - t0), flush=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
