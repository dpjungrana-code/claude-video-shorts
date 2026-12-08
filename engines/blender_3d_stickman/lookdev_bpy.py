"""Look development for the @Dp Jung 3D stickman studio (Blender 4.2 LTS; guarded for 4.1 / 4.3+).

  setup_render(scene, w, h, fps, mode,     Eevee (Next) settings (or the Cycles GPU fallback), Standard view
               engine, samples)            transform, PNG output
  toon_material(name, hex)                 3-band toon (see below) -> material
  toon_albedo_socket(mat)                  the socket a custom albedo (e.g. the face composite) links into
  emission_material(name, hex, strength)   flat glowing colour (city windows, lamp bulbs, screens)
  gradient_sky(scene, top, horizon, ground) world shader: vertical gradient sky dome + soft ambient
  key_lights(scene, ...)                   sun key with soft shadows + warm practical + cool rim
  line_art(scene, ...)                     Grease Pencil Line Art (dark ink) over the whole scene
  import_glb(path, ...)                    import a CC0 .glb, normalise size, auto-toon every material

Toon shading: Blender's "Toon BSDF" node is Cycles-only (Eevee renders it as plain diffuse), so the 3-band look is
built the Eevee way:  Diffuse BSDF -> Shader to RGB -> luminance -> Color Ramp (CONSTANT, 3 stops: tinted shadow /
mid / light) -> x albedo -> Emission.  Cast shadows are included (Shader to RGB sees them), so they band too.

Cycles fallback (only when engine="cycles", i.e. no OpenGL GPU for Eevee): Shader to RGB does not exist in Cycles, so
each toon material gets a second, Cycles-only output: albedo x shadow band as emission + two Toon BSDFs (hard edge)
that add the mid and light bands where the key sun reaches the surface (cast shadows included).  Their strength is
calibrated against the sun with a tiny test render, so the bands land on the same colours.  The Eevee node tree is
not touched.
"""
import math
import os

import bpy

# band thresholds on the lit luminance and the colour each band multiplies the albedo by
BANDS = ((0.0, (0.44, 0.45, 0.62)),       # shadow: moody night cool indigo tint
         (0.38, (0.78, 0.78, 0.88)),      # mid
         (0.76, (1.0, 1.0, 1.0)))         # light


# ====================================================================== colour
def srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_srgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def lin(h):
    """'#F5EFE6' -> linear RGB tuple (node colour sockets are scene-linear)."""
    return tuple(srgb_to_lin(c) for c in hex_srgb(h))


def lin4(h, a=1.0):
    return lin(h) + (a,)


def pastelize(rgb_lin, amount=0.25, sat=0.8):
    """Push a (linear) colour towards a matte pastel: less saturation, a bit lighter."""
    r, g, b = rgb_lin
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    r, g, b = (y + (c - y) * sat for c in (r, g, b))
    return tuple(c + (0.85 - c) * amount for c in (r, g, b))


# ====================================================================== helpers
def _set(obj, attr, value):
    """Set an attribute only if this Blender version has it (API differs between 4.1 / 4.2 / 4.3+)."""
    if obj is not None and hasattr(obj, attr):
        try:
            setattr(obj, attr, value)
            return True
        except (TypeError, ValueError, AttributeError):
            return False
    return False


def sock(sockets, name, typ=None):
    """Socket by name (and type, for nodes like Mix that have several sockets with the same name)."""
    for s in sockets:
        if s.name == name and (typ is None or s.type == typ):
            return s
    raise KeyError("socket %s/%s not found in %s" % (name, typ, [(s.name, s.type) for s in sockets]))


def new_material(name):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return mat


# ====================================================================== render settings
CYCLES = {"on": False, "unit": None, "sun": 2.6, "device": None}
CYCLES_BAND_DEG = (72.0, 40.0)      # key-sun angle where the mid / light band starts (matches the Eevee thresholds)


def pick_engine(scene):
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            return eng
        except TypeError:
            continue
    raise RuntimeError("no Eevee engine in this Blender build")


def setup_render(scene, width, height, fps, mode="FULL", engine=None, samples=None):
    """engine: "eevee" (default; $STUDIO_ENGINE) or "cycles" (GPU fallback).  samples: render samples override."""
    engine = (engine or os.environ.get("STUDIO_ENGINE") or "eevee").lower()
    if engine == "cycles":
        eng = setup_cycles(scene, samples or (8 if mode == "QA" else 12))
    else:
        eng = pick_engine(scene)
    r = scene.render
    r.resolution_x, r.resolution_y = width, height
    r.resolution_percentage = 50 if mode == "QA" else 100
    r.fps, r.fps_base = int(fps), 1.0
    r.film_transparent = False
    _set(r, "use_motion_blur", False)
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.compression = 15
    r.use_overwrite = mode == "QA"            # FULL: resume after a disconnect (existing frames are kept)
    r.use_placeholder = mode != "QA"
    ee = scene.eevee
    samples = samples or (8 if mode == "QA" else 24)
    _set(ee, "taa_render_samples", samples)
    _set(ee, "use_shadows", True)             # 4.2 (Eevee Next)
    _set(ee, "shadow_ray_count", 2)           # soft shadow quality (4.2)
    _set(ee, "shadow_step_count", 6)
    _set(ee, "use_soft_shadows", True)        # 4.1 legacy Eevee
    _set(ee, "shadow_cube_size", "1024")
    _set(ee, "shadow_cascade_size", "2048")
    _set(ee, "use_gtao", True)                # contact AO (legacy); Eevee Next has it always on via horizon scan
    _set(ee, "gtao_distance", 0.4)
    _set(ee, "use_bloom", False)
    _set(ee, "use_raytracing", False)         # toon look: no screen-space reflections needed
    vs = scene.view_settings
    vs.view_transform = "Standard"            # flat, exact pastel colours (AgX/Filmic would desaturate them)
    _set(vs, "look", "None")
    vs.exposure, vs.gamma = 0.0, 1.0
    scene.display_settings.display_device = "sRGB"
    return eng


def cycles_gpu():
    """Enable the GPU for Cycles: OptiX, else CUDA.  -> (device type, device name)."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for typ in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = typ
        except (TypeError, ValueError):
            continue
        try:
            prefs.refresh_devices()
        except AttributeError:
            prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == typ]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == typ
            return typ, gpus[0].name
    return "CPU", "CPU"


def setup_cycles(scene, samples):
    typ, name = cycles_gpu()
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device = "GPU" if typ != "CPU" else "CPU"
    c.samples = int(samples)
    _set(c, "use_adaptive_sampling", False)
    for k in ("max_bounces", "diffuse_bounces", "glossy_bounces", "transmission_bounces", "volume_bounces"):
        _set(c, k, 0)                         # toon: direct light only (the shadow band is the ambient)
    _set(c, "transparent_max_bounces", 4)
    _set(c, "caustics_reflective", False)
    _set(c, "caustics_refractive", False)
    c.use_denoising = True
    if not _set(c, "denoiser", "OPTIX" if typ == "OPTIX" else "OPENIMAGEDENOISE"):
        _set(c, "denoiser", "OPENIMAGEDENOISE")
    _set(c, "denoising_input_passes", "RGB_ALBEDO")
    _set(c, "denoising_use_gpu", True)
    _set(scene.render, "use_persistent_data", True)
    CYCLES.update(on=True, device="%s %s" % (typ, name))
    CYCLES["unit"] = _calibrate_toon(c.device)
    print("[lookdev] Cycles %s, %d samples, toon unit %s" % (CYCLES["device"], c.samples, CYCLES["unit"]), flush=True)
    return "CYCLES/%s (%s)" % (typ, name)


def _toon_theory(size):
    return 0.5 / (math.pi * (1.0 - math.cos(size * math.pi / 2)))


def _calibrate_toon(device):
    """Radiance of a white Toon BSDF (sizes of CYCLES_BAND_DEG) lit head-on by a sun of strength 1, measured with a
    16 x 16 test render (falls back to the closed form of Cycles' toon BSDF)."""
    import tempfile
    sizes = [d / 90.0 for d in CYCLES_BAND_DEG]
    out = []
    for size in sizes:
        val = None
        sc = None
        try:
            sc = bpy.data.scenes.new("toon_calib")
            sc.render.engine = "CYCLES"
            sc.cycles.device = device
            sc.cycles.samples = 16
            _set(sc.cycles, "use_denoising", False)
            for k in ("max_bounces", "diffuse_bounces"):
                _set(sc.cycles, k, 0)
            sc.render.resolution_x = sc.render.resolution_y = 16
            sc.render.resolution_percentage = 100
            sc.render.image_settings.file_format = "OPEN_EXR"
            sc.view_settings.view_transform = "Standard"
            me = bpy.data.meshes.new("calib_plane")
            me.from_pydata([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [], [(0, 1, 2, 3)])
            pl = bpy.data.objects.new("calib_plane", me)
            sc.collection.objects.link(pl)
            mat = new_material("calib_toon")
            n = mat.node_tree.nodes
            o = n.new("ShaderNodeOutputMaterial")
            t = n.new("ShaderNodeBsdfToon")
            t.component = "DIFFUSE"
            t.inputs["Color"].default_value = (1, 1, 1, 1)
            t.inputs["Size"].default_value = size
            t.inputs["Smooth"].default_value = 0.0
            mat.node_tree.links.new(t.outputs[0], o.inputs["Surface"])
            me.materials.append(mat)
            sun = bpy.data.objects.new("calib_sun", bpy.data.lights.new("calib_sun", "SUN"))
            sun.data.energy, sun.data.angle = 1.0, math.radians(7.0)
            sc.collection.objects.link(sun)
            cam = bpy.data.objects.new("calib_cam", bpy.data.cameras.new("calib_cam"))
            cam.data.type, cam.data.ortho_scale = "ORTHO", 1.0
            cam.location = (0, 0, 3)
            sc.collection.objects.link(cam)
            sc.camera = cam
            path = os.path.join(tempfile.gettempdir(), "toon_calib.exr")
            sc.render.filepath = path
            bpy.ops.render.render(write_still=True, scene=sc.name)
            img = bpy.data.images.load(path)
            px = list(img.pixels[:])
            vals = [px[i] for i in range(0, len(px), 4)]
            val = sorted(vals)[len(vals) // 2]
            bpy.data.images.remove(img)
        except Exception as e:                                         # noqa: BLE001
            print("[lookdev] toon calibration render failed (%s): using the closed form" % e, flush=True)
        finally:
            if sc is not None:
                bpy.data.scenes.remove(sc)
        theory = _toon_theory(size)
        if val is None or not (theory / 8 < val < theory * 8):
            val = theory
        out.append(val)
    return tuple(out)


# ====================================================================== toon
def toon_material(name, hex_color=None, rgb_lin=None, bands=BANDS):
    """3-band toon material.  Albedo from hex_color (sRGB hex) or rgb_lin (linear tuple)."""
    mat = new_material(name)
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = N.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)
    dif = N.new("ShaderNodeBsdfDiffuse")
    dif.location = (-600, 0)
    dif.inputs["Color"].default_value = (1, 1, 1, 1)
    s2r = N.new("ShaderNodeShaderToRGB")
    s2r.location = (-400, 0)
    bw = N.new("ShaderNodeRGBToBW")
    bw.location = (-220, 0)
    ramp = N.new("ShaderNodeValToRGB")
    ramp.name = ramp.label = "toon_bands"
    ramp.location = (-40, 0)
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    while len(cr.elements) < len(bands):
        cr.elements.new(0.5)
    for el, (pos, col) in zip(cr.elements, bands):
        el.position = pos
        el.color = tuple(col) + (1.0,)
    mul = N.new("ShaderNodeVectorMath")
    mul.name = mul.label = "albedo_x_band"
    mul.operation = "MULTIPLY"
    mul.location = (280, 0)
    alb = rgb_lin if rgb_lin is not None else lin(hex_color or "#CCCCCC")
    mul.inputs[0].default_value = alb
    emi = N.new("ShaderNodeEmission")
    emi.location = (520, 0)
    emi.inputs["Strength"].default_value = 1.0
    L.new(dif.outputs["BSDF"], s2r.inputs["Shader"])
    L.new(s2r.outputs["Color"], bw.inputs["Color"])
    L.new(bw.outputs["Val"], ramp.inputs["Fac"])
    L.new(ramp.outputs["Color"], mul.inputs[1])
    L.new(mul.outputs["Vector"], emi.inputs["Color"])
    L.new(emi.outputs["Emission"], out.inputs["Surface"])
    if CYCLES["on"]:
        _cycles_toon_branch(mat, out, mul, alb, bands)
    mat.diffuse_color = tuple(alb) + (1.0,)          # viewport / workbench colour
    _set(mat, "use_backface_culling", False)
    return mat


def toon_albedo_socket(mat):
    n = mat.node_tree.nodes.get("albedo_in")         # Cycles fallback: one albedo feeds both outputs
    return n.inputs[0] if n is not None else mat.node_tree.nodes["albedo_x_band"].inputs[0]


def _cycles_toon_branch(mat, out, mul, alb, bands):
    """Cycles-only output: albedo x shadow band (emission) + Toon BSDFs adding the mid / light bands under the sun."""
    N, L = mat.node_tree.nodes, mat.node_tree.links
    out.target = "EEVEE"
    a_in = N.new("ShaderNodeVectorMath")
    a_in.name = a_in.label = "albedo_in"
    a_in.operation = "ADD"
    a_in.inputs[0].default_value = alb
    a_in.inputs[1].default_value = (0.0, 0.0, 0.0)
    a_in.location = (60, -260)
    L.new(a_in.outputs["Vector"], mul.inputs[0])
    sh, mid, li = (b[1] for b in bands[:3])
    unit = CYCLES["unit"] or tuple(_toon_theory(d / 90.0) for d in CYCLES_BAND_DEG)
    sun = max(1e-3, CYCLES["sun"])

    def scaled(vec, name, y):
        m = N.new("ShaderNodeVectorMath")
        m.operation = "MULTIPLY"
        m.name = m.label = name
        m.location = (300, y)
        L.new(a_in.outputs["Vector"], m.inputs[0])
        m.inputs[1].default_value = vec
        return m

    base = scaled(tuple(sh), "cy_shadow", -260)
    emi = N.new("ShaderNodeEmission")
    emi.location = (520, -260)
    L.new(base.outputs["Vector"], emi.inputs["Color"])
    shader = emi.outputs["Emission"]
    for k, (lo, hi) in enumerate(((sh, mid), (mid, li))):
        g = 1.0 / (unit[k] * sun)
        m = scaled(tuple((hi[i] - lo[i]) * g for i in range(3)), "cy_band%d" % k, -420 - 160 * k)
        t = N.new("ShaderNodeBsdfToon")
        t.component = "DIFFUSE"
        t.inputs["Size"].default_value = CYCLES_BAND_DEG[k] / 90.0
        t.inputs["Smooth"].default_value = 0.0
        t.location = (520, -420 - 160 * k)
        L.new(m.outputs["Vector"], t.inputs["Color"])
        add = N.new("ShaderNodeAddShader")
        add.location = (720, -300 - 160 * k)
        L.new(shader, add.inputs[0])
        L.new(t.outputs[0], add.inputs[1])
        shader = add.outputs[0]
    oc = N.new("ShaderNodeOutputMaterial")
    oc.target = "CYCLES"
    oc.location = (900, -300)
    L.new(shader, oc.inputs["Surface"])
    _set(mat.cycles, "emission_sampling", "NONE")      # flat colour, not a light source


def emission_material(name, hex_color, strength=1.0):
    mat = new_material(name)
    N, L = mat.node_tree.nodes, mat.node_tree.links
    out = N.new("ShaderNodeOutputMaterial")
    emi = N.new("ShaderNodeEmission")
    emi.inputs["Color"].default_value = lin4(hex_color)
    emi.inputs["Strength"].default_value = strength
    L.new(emi.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = lin4(hex_color)
    if CYCLES["on"]:
        _set(mat.cycles, "emission_sampling", "NONE")  # glows like in Eevee, lights nothing
    return mat


def image_emission_material(name, img, strength=1.8):
    """Flat glowing image texture (phone UI, neon signs, monitors, warning cards)."""
    mat = new_material(name)
    N, L = mat.node_tree.nodes, mat.node_tree.links
    out = N.new("ShaderNodeOutputMaterial")
    uv = N.new("ShaderNodeUVMap")
    tex = N.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = "Linear"
    tex.extension = "CLIP"
    emi = N.new("ShaderNodeEmission")
    emi.inputs["Strength"].default_value = strength
    L.new(uv.outputs["UV"], tex.inputs["Vector"])
    L.new(tex.outputs["Color"], emi.inputs["Color"])
    L.new(emi.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = (0.1, 0.1, 0.1, 1.0)
    if CYCLES["on"]:
        _set(mat.cycles, "emission_sampling", "NONE")
    return mat


_TOON_CACHE = {}


def toon(hex_color):
    """Shared toon material per colour (keeps the material count and shader compile time down)."""
    key = hex_color.upper()
    m = _TOON_CACHE.get(key)
    if m is None or m.name not in bpy.data.materials:
        m = toon_material("toon_" + key.lstrip("#"), key)
        _TOON_CACHE[key] = m
    return m


# ====================================================================== sky + lights
def gradient_sky(scene, top="#2E3566", horizon="#F3B8A5", ground="#3A3550", ambient=0.55, stars=None):
    """World shader 'sky dome': vertical gradient by view direction (no geometry: nothing to z-fight, nothing for
    Line Art to outline).  `ambient` scales how much it lights the scene (fills the toon shadow band)."""
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    N, L = nt.nodes, nt.links
    tc = N.new("ShaderNodeTexCoord")
    sep = N.new("ShaderNodeSeparateXYZ")
    ramp = N.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "EASE"
    cr.elements[0].position, cr.elements[0].color = 0.40, lin4(ground)
    cr.elements[1].position, cr.elements[1].color = 1.0, lin4(top)
    e = cr.elements.new(0.52)
    e.color = lin4(horizon)
    mapr = N.new("ShaderNodeMapRange")              # z in [-1, 1] -> [0, 1]
    mapr.inputs["From Min"].default_value = -1.0
    mapr.inputs["From Max"].default_value = 1.0
    bg_cam = N.new("ShaderNodeBackground")          # what the camera sees
    bg_cam.inputs["Strength"].default_value = 1.0
    bg_amb = N.new("ShaderNodeBackground")          # what lights the scene
    bg_amb.inputs["Strength"].default_value = ambient
    lp = N.new("ShaderNodeLightPath")
    mix = N.new("ShaderNodeMixShader")
    out = N.new("ShaderNodeOutputWorld")
    L.new(tc.outputs["Generated"], sep.inputs["Vector"])
    L.new(sep.outputs["Z"], mapr.inputs["Value"])
    L.new(mapr.outputs["Result"], ramp.inputs["Fac"])
    sky_col = ramp.outputs["Color"]
    use_stars = bool(stars) if stars is not None else (ambient <= 0.35)
    if use_stars:
        vor = N.new("ShaderNodeTexVoronoi")
        vor.inputs["Scale"].default_value = 135.0
        st_lt = N.new("ShaderNodeMath")
        st_lt.operation = "LESS_THAN"
        st_lt.inputs[1].default_value = 0.035
        hi_gt = N.new("ShaderNodeMath")
        hi_gt.operation = "GREATER_THAN"
        hi_gt.inputs[1].default_value = 0.14
        st_m = N.new("ShaderNodeMath")
        st_m.operation = "MULTIPLY"
        st_mix = N.new("ShaderNodeMix")
        st_mix.data_type = "RGBA"
        st_mix.blend_type = "ADD"
        L.new(tc.outputs["Generated"], vor.inputs["Vector"])
        L.new(vor.outputs["Distance"], st_lt.inputs[0])
        L.new(sep.outputs["Z"], hi_gt.inputs[0])
        L.new(st_lt.outputs["Value"], st_m.inputs[0])
        L.new(hi_gt.outputs["Value"], st_m.inputs[1])
        L.new(st_m.outputs["Value"], sock(st_mix.inputs, "Factor", "VALUE"))
        L.new(sky_col, sock(st_mix.inputs, "A", "RGBA"))
        sock(st_mix.inputs, "B", "RGBA").default_value = (0.90, 0.94, 1.0, 1.0)
        night_cam = sock(st_mix.outputs, "Result", "RGBA")
    else:
        night_cam = sky_col

    # Daytime Fukuoka sky gradient blended by Value node "day_mix" (0 = night, 1 = day)
    day_ramp = N.new("ShaderNodeValToRGB")
    dcr = day_ramp.color_ramp
    dcr.interpolation = "EASE"
    dcr.elements[0].position, dcr.elements[0].color = 0.40, lin4("#8BB0D6")
    dcr.elements[1].position, dcr.elements[1].color = 1.0, lin4("#3A7FD5")
    de = dcr.elements.new(0.52)
    de.color = lin4("#CCE8FF")
    L.new(mapr.outputs["Result"], day_ramp.inputs["Fac"])

    day_val = N.new("ShaderNodeValue")
    day_val.name = day_val.label = "day_mix"
    day_val.outputs[0].default_value = 0.0

    cam_blend = N.new("ShaderNodeMix")
    cam_blend.data_type = "RGBA"
    cam_blend.blend_type = "MIX"
    L.new(day_val.outputs[0], sock(cam_blend.inputs, "Factor", "VALUE"))
    L.new(night_cam, sock(cam_blend.inputs, "A", "RGBA"))
    L.new(day_ramp.outputs["Color"], sock(cam_blend.inputs, "B", "RGBA"))
    L.new(sock(cam_blend.outputs, "Result", "RGBA"), bg_cam.inputs["Color"])

    amb_blend = N.new("ShaderNodeMix")
    amb_blend.data_type = "RGBA"
    amb_blend.blend_type = "MIX"
    L.new(day_val.outputs[0], sock(amb_blend.inputs, "Factor", "VALUE"))
    L.new(sky_col, sock(amb_blend.inputs, "A", "RGBA"))
    L.new(day_ramp.outputs["Color"], sock(amb_blend.inputs, "B", "RGBA"))
    L.new(sock(amb_blend.outputs, "Result", "RGBA"), bg_amb.inputs["Color"])

    L.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
    L.new(bg_amb.outputs["Background"], mix.inputs[1])
    L.new(bg_cam.outputs["Background"], mix.inputs[2])
    L.new(mix.outputs["Shader"], out.inputs["Surface"])
    if CYCLES["on"]:                                # Cycles: the sky is only seen, the shadow band is the ambient
        out.target = "EEVEE"
        black = N.new("ShaderNodeBackground")
        black.inputs["Strength"].default_value = 0.0
        mix_c = N.new("ShaderNodeMixShader")
        out_c = N.new("ShaderNodeOutputWorld")
        out_c.target = "CYCLES"
        L.new(lp.outputs["Is Camera Ray"], mix_c.inputs["Fac"])
        L.new(black.outputs["Background"], mix_c.inputs[1])
        L.new(bg_cam.outputs["Background"], mix_c.inputs[2])
        L.new(mix_c.outputs["Shader"], out_c.inputs["Surface"])
    return world


def _light(scene, name, kind, energy, hex_color, loc, rot_deg=(0, 0, 0), size=None):
    data = bpy.data.lights.get(name) or bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = lin(hex_color)
    _set(data, "use_shadow", True)
    if kind == "SUN":
        data.angle = math.radians(size if size is not None else 6.0)      # soft shadow penumbra
    elif size is not None:
        data.shadow_soft_size = size
    obj = bpy.data.objects.get(name) or bpy.data.objects.new(name, data)
    if obj.name not in scene.collection.objects:
        scene.collection.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    return obj


def key_lights(scene, key_energy=None, mood="night"):
    """Sun key (soft shadows) + warm practical lamp + cool rim (moody 11 PM pool lighting for night)."""
    if mood == "night":
        ke = 1.25 if key_energy is None else key_energy
        key = _light(scene, "Key_Sun", "SUN", ke, "#98B8FF", (3, -4, 6), (52, 0, 38), size=7.0)
        warm = _light(scene, "Practical_Warm", "POINT", 130.0, "#FFB366", (-1.82, 2.02, 1.18), size=0.25)
        rim = _light(scene, "Rim_Cool", "SPOT", 95.0, "#6E9CFF", (-0.6, -1.55, 1.55), (-72, 0, 180), size=0.35)
        _set(rim.data, "spot_size", math.radians(82))
        _set(rim.data, "spot_blend", 0.65)
        hall = _light(scene, "Hallway_Fill", "POINT", 65.0, "#FFDDB8", (1.5, 2.25, 2.15), size=0.4)
        _set(hall.data, "use_shadow", False)
        extra = (warm, rim, hall)
    else:
        ke = 2.6 if key_energy is None else key_energy
        key = _light(scene, "Key_Sun", "SUN", ke, "#FFF4E6", (3, -4, 6), (52, 0, 38), size=7.0)
        warm = _light(scene, "Practical_Warm", "POINT", 25.0, "#FFC58A", (-1.6, 1.9, 1.9), size=0.4)
        rim = _light(scene, "Rim_Cool", "SPOT", 120.0, "#AFC8FF", (1.8, 2.4, 2.4), (-55, 0, 145), size=0.3)
        _set(rim.data, "spot_size", math.radians(70))
        _set(rim.data, "spot_blend", 0.6)
        extra = (warm, rim)
    CYCLES["sun"] = ke
    if CYCLES["on"]:                                # Cycles toon bands are calibrated to the key sun only
        for o in extra:
            _set(o, "visible_diffuse", False)
    return key, warm, rim


# ====================================================================== line art
def _gp_material(name, hex_color):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if not mat.is_grease_pencil:
        bpy.data.materials.create_gpencil_data(mat)
    mat.grease_pencil.color = lin4(hex_color)
    _set(mat.grease_pencil, "show_fill", False)
    return mat


def line_art(scene, color="#1B1820", thickness=None, crease_deg=140.0, frame=None):
    """Scene-wide Line Art in a dark ink.  thickness: legacy GP (<= 4.2) stroke thickness (default 22 at 1080 wide);
    on 4.3+ (Grease Pencil v3) it is converted to a radius.  Objects can opt out with obj.lineart.usage='EXCLUDE'."""
    frame = scene.frame_start if frame is None else frame
    scale = scene.render.resolution_x / 1080.0 * scene.render.resolution_percentage / 100.0
    thickness = thickness or 22
    mat = _gp_material("LineArt_Ink", color)
    coll = getattr(bpy.data, "grease_pencils_v3", None) or bpy.data.grease_pencils   # 4.3/4.4 v3 | <=4.2 or 4.5+
    gp = coll.new("LineArt")
    obj = bpy.data.objects.new("LineArt", gp)
    scene.collection.objects.link(obj)
    gp.materials.append(mat)
    try:
        layer = gp.layers.new("Lines", set_active=True)
    except TypeError:
        layer = gp.layers.new("Lines")
    layer.frames.new(frame)
    if hasattr(obj, "grease_pencil_modifiers"):                      # legacy Grease Pencil (<= 4.2 LTS, pinned)
        _set(gp, "stroke_depth_order", "2D")
        mod = obj.grease_pencil_modifiers.new("LineArt", "GP_LINEART")
        _set(mod, "thickness", max(1, int(round(thickness * max(scale, 0.5)))))
    else:                                                            # Grease Pencil v3 (4.3+)
        mod = obj.modifiers.new("LineArt", "LINEART")
        _set(mod, "radius", 0.0011 * thickness / 22.0 * max(scale, 0.5))
    _set(mod, "source_type", "SCENE")
    _set(mod, "target_layer", "Lines")
    _set(mod, "target_material", mat)
    for flag, v in (("use_contour", True), ("use_crease", True), ("use_intersection", True),
                    ("use_material", True), ("use_edge_mark", True), ("use_loose", False),
                    ("use_crease_on_smooth", False), ("use_crease_on_sharp", True),
                    ("use_overlap_edge_type_support", False)):
        _set(mod, flag, v)
    _set(mod, "crease_threshold", math.radians(crease_deg))
    _set(mod, "opacity", 1.0)
    obj.lineart.usage = "EXCLUDE"
    return obj


# ====================================================================== CC0 .glb props
def _material_base_color(mat):
    """Average base colour (linear) of a glTF-imported material: Principled Base Color value or texture mean."""
    try:
        import numpy as np
    except ImportError:
        np = None
    if not mat or not mat.use_nodes:
        return (0.6, 0.6, 0.6)
    for n in mat.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            s = n.inputs["Base Color"]
            if s.is_linked:
                src = s.links[0].from_node
                img = getattr(src, "image", None)
                if img is not None and np is not None and img.size[0] > 0:
                    px = np.empty(img.size[0] * img.size[1] * img.channels, np.float32)
                    img.pixels.foreach_get(px)
                    px = px.reshape(-1, img.channels)[::7, :3]
                    m = px.mean(0)                                    # sRGB-ish image data -> linearise
                    return tuple(srgb_to_lin(float(c)) for c in m)
                return (0.6, 0.6, 0.6)
            c = s.default_value
            return (c[0], c[1], c[2])
    return (0.6, 0.6, 0.6)


def auto_toon(objs, amount=0.22):
    """Replace every material on the given objects by a toon material of its (pastelised) average colour."""
    done = {}
    for o in objs:
        if o.type != "MESH":
            continue
        for slot in o.material_slots:
            m = slot.material
            if m is None:
                continue
            if m.name not in done:
                done[m.name] = toon_material("toon_glb_" + m.name, rgb_lin=pastelize(_material_base_color(m), amount))
            slot.material = done[m.name]
        if not o.material_slots:
            o.data.materials.append(toon("#B9B4AA"))


def import_glb(path, name, location=(0, 0, 0), yaw_deg=0.0, height=None, max_size=None, collection=None):
    """Import a .glb/.gltf, parent it under an empty `name`, scale it to `height` (or so its largest side is
    `max_size`), stand it on z = location.z, auto-toon it.  Returns the empty (None if the file is missing)."""
    from mathutils import Vector
    if not path or not os.path.exists(path):
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    if not new:
        return None
    root = bpy.data.objects.new(name, None)
    (collection or bpy.context.scene.collection).objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
    for o in new:                                                    # keep everything in one collection
        if collection is not None and o.name not in collection.objects:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            collection.objects.link(o)
    bpy.context.view_layer.update()
    pts = []
    for o in new:
        if o.type == "MESH":
            pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    if pts:
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        size = hi - lo
        s = 1.0
        if height:
            s = height / max(size.z, 1e-6)
        elif max_size:
            s = max_size / max(size.x, size.y, size.z, 1e-6)
        centre = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
        for o in new:
            if o.parent is root:
                o.location = (o.location - centre) * s
                o.scale = o.scale * s
    root.location = location
    root.rotation_euler = (0, 0, math.radians(yaw_deg))
    auto_toon(new)
    return root


def glb_path(glb_dir, asset):
    """Find <asset>.glb (or .gltf) in the shared asset cache."""
    if not glb_dir or not asset:
        return None
    for ext in (".glb", ".gltf"):
        p = os.path.join(glb_dir, asset + ext)
        if os.path.exists(p):
            return p
        p = os.path.join(glb_dir, asset, asset + ext)
        if os.path.exists(p):
            return p
    return None
