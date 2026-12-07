"""One-time cache of CC0 3D furniture & props (Poly Haven, https://polyhaven.com -- every asset is CC0) as
single-file .glb in MyDrive/claude_video_shorts_media/_shared_assets/glb/.

Runs inside Blender (Blender converts each downloaded glTF to one .glb):
    blender -b --factory-startup -P tools/fetch_cc0_glb.py -- --out "<glb dir>" [--res 1k] [--assets a,b,c]

Already cached files are skipped, so re-running only fetches what is missing.  sets_bpy.GLB_DEFAULTS maps scene
roles (desk, chair, shelf, plant, lamp, cabinet) to these ids; anything missing falls back to procedural models.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request

import bpy

API = "https://api.polyhaven.com"
HEADERS = {"User-Agent": "claude-video-shorts-cc0-cache/1.0"}
ASSETS = [
    # room furniture (sets_bpy roles)
    "metal_office_desk", "WoodenChair_01", "wooden_bookshelf_worn", "potted_plant_01", "desk_lamp_arm_01",
    "drawer_cabinet",
    # extra furniture for future sets
    "SchoolDesk_01", "SchoolChair_01", "Sofa_01", "CoffeeTable_01", "ArmChair_01", "Shelf_01", "GreenChair_01",
    "modern_ceiling_lamp_01", "potted_plant_02", "Television_01", "korean_public_payphone_01", "street_lamp_01",
    # small props
    "binder_notebook", "cardboard_box_01", "Camera_01", "Lantern_01", "alarm_clock_01", "Megaphone_01",
    "WetFloorSign_01", "vintage_telephone_wall_clock",
]


def get(url, tries=3):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
                return r.read()
        except Exception as e:                                         # noqa: BLE001
            if k == tries - 1:
                raise
            print("  retry", url, e)
            time.sleep(2 * (k + 1))


def download_gltf(asset, res, tmp):
    files = json.loads(get("%s/files/%s" % (API, asset)))
    g = files["gltf"].get(res) or files["gltf"][sorted(files["gltf"])[0]]
    g = g["gltf"]
    d = os.path.join(tmp, asset)
    os.makedirs(d, exist_ok=True)
    main = os.path.join(d, asset + ".gltf")
    open(main, "wb").write(get(g["url"]))
    for rel, info in g.get("include", {}).items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(get(info["url"]))
    return main


def to_glb(gltf, glb):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=gltf)
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--res", default="1k")
    ap.add_argument("--assets", default=None)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    assets = a.assets.split(",") if a.assets else ASSETS
    credits_path = os.path.join(a.out, "CREDITS_CC0.json")
    credits = json.load(open(credits_path)) if os.path.exists(credits_path) else {}
    tmp = tempfile.mkdtemp(prefix="cc0_")
    ok = skip = fail = 0
    for asset in assets:
        glb = os.path.join(a.out, asset + ".glb")
        if os.path.exists(glb) and os.path.getsize(glb) > 0:
            skip += 1
            continue
        try:
            info = json.loads(get("%s/info/%s" % (API, asset)))
            print("fetch %-28s %s" % (asset, info.get("name", "")), flush=True)
            local = os.path.join(tmp, asset + ".glb")
            to_glb(download_gltf(asset, a.res, tmp), local)
            shutil.copyfile(local, glb)
            credits[asset] = dict(name=info.get("name"), authors=list((info.get("authors") or {}).keys()),
                                  license="CC0 1.0", source="https://polyhaven.com/a/%s" % asset)
            ok += 1
        except Exception as e:                                         # noqa: BLE001
            print("  FAILED %s: %s" % (asset, e), flush=True)
            fail += 1
    json.dump(credits, open(credits_path, "w"), indent=1)
    shutil.rmtree(tmp, ignore_errors=True)
    print("CC0 cache: %d new, %d already cached, %d failed -> %s" % (ok, skip, fail, a.out))


main()
