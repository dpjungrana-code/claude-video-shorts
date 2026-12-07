"""2D face texture atlases for the 3D stickman head: numpy only, so it runs inside Blender (bundled numpy)
and outside it (preview / tests: `python3 face_atlas.py out_dir`).

Face space: the head sphere is front-projected (orthographic, along -Y) onto "face units":
    u = x / (2R) + 0.5,   v = z / (2R) + 0.5        (head centre = (0.5, 0.5); 1 face unit = head diameter)
Each layer covers a rectangle of face space and is an atlas of cells; the head shader picks the cell with a
keyframed index (CONSTANT interpolation), so expressions, blinks and visemes are frame-exact.

Channels (all Non-Color data; colours are applied in the shader so one atlas serves every character):
    EYES   R = eye-white / pupil mask   G = ink (outlines, lids, brows, lashes)   B = blush
    PUPIL  R = pupil ink                 G = catch-light
    MOUTH  R = ink outline               G = mouth interior                        B = teeth

Pixel rows are bottom-up (Blender's image.pixels order), so drawing is done in y-up face units directly.
"""
import math

import numpy as np

PPU = 640                     # pixels per face unit (head diameter = 640 px: crisp down to an eye ECU at 1080 wide)

# name, layer rect (u0, v0, u1, v1) in face units, atlas columns, rows
EYES_RECT = (0.17, 0.46, 0.83, 0.91)
MOUTH_RECT = (0.30, 0.17, 0.70, 0.47)
EYES_GRID = (6, 6)            # 12 expressions x 3 blink states (open, half, closed)
PUPIL_GRID = (3, 1)           # normal, small, big
MOUTH_GRID = (6, 3)           # 12 expression rest mouths + 6 visemes

EYE_C = 0.17                  # eye centres at u = 0.5 +- EYE_C
EYE_V = 0.625                 # eye centre height
EYE_RX, EYE_RY = 0.074, 0.090
MOUTH_SCALE = 1.3          # mouth shapes are drawn at this scale around MOUTH_C
MOUTH_C = (0.5, 0.335)

EXPRESSIONS = ["neutral", "happy", "laugh", "sad", "angry", "surprised",
               "shocked", "worried", "thinking", "suspicious", "determined", "scared"]
EXPR = {n: i for i, n in enumerate(EXPRESSIONS)}

# visemes (mouth atlas index = 12 + k); "rest" means: use the expression's own mouth
VISEMES = ["M", "E", "A", "AA", "O", "F"]
VIS = {n: 12 + i for i, n in enumerate(VISEMES)}

# eye params: open (y scale), lid (upper-lid tilt: + = inner corner lower = angry), low (lower-lid raise 0..1),
# brow (dy, inner raise, arch), pupil (0 normal 1 small 2 big), blush, sweat, eyes style
_E = dict(open=1.0, lid=0.0, low=0.0, brow=(0.0, 0.0, 0.010), pupil=0, blush=0.0, sweat=False, style="normal")
EYE_PARAMS = {
    "neutral":    dict(),
    "happy":      dict(low=0.35, brow=(0.012, 0.0, 0.018), blush=0.55),
    "laugh":      dict(style="arc_happy", brow=(0.020, 0.0, 0.020), blush=0.85),
    "sad":        dict(open=0.85, lid=-0.30, brow=(-0.004, 0.030, -0.004), pupil=2),
    "angry":      dict(open=0.85, lid=0.55, brow=(-0.018, -0.040, 0.0)),
    "surprised":  dict(open=1.18, brow=(0.040, 0.004, 0.022), pupil=1),
    "shocked":    dict(open=1.25, brow=(0.050, 0.012, 0.026), pupil=1, sweat=True),
    "worried":    dict(open=0.95, lid=-0.18, brow=(0.012, 0.034, -0.004), sweat=True),
    "thinking":   dict(open=0.9, low=0.15, brow=(0.010, -0.010, 0.012), style="asym"),
    "suspicious": dict(open=0.55, lid=0.10, low=0.30, brow=(-0.006, -0.016, 0.0), style="asym"),
    "determined": dict(open=0.9, lid=0.35, low=0.18, brow=(-0.010, -0.030, 0.004)),
    "scared":     dict(open=1.15, lid=-0.10, brow=(0.034, 0.036, -0.006), pupil=1, sweat=True),
}
MOUTH_OF = {"neutral": "flat", "happy": "smile", "laugh": "grin", "sad": "frown", "angry": "grit",
            "surprised": "small_o", "shocked": "big_o", "worried": "wavy", "thinking": "smirk_side",
            "suspicious": "smirk", "determined": "tight", "scared": "wavy_open"}
MOUTH_SHAPES = ["flat", "smile", "grin", "frown", "grit", "small_o", "big_o", "wavy", "smirk_side", "smirk",
                "tight", "wavy_open"]          # indices 0..11 (expression mouths are looked up through MOUTH_OF)


def mouth_index(expr):
    return MOUTH_SHAPES.index(MOUTH_OF[expr])


# ====================================================================== SDF canvas
class Cell:
    """A drawing surface for one atlas cell: face-unit coordinates (y up), ppu pixels per unit."""

    def __init__(self, rect, nch=3, ppu=PPU, du=0.0, dv=0.0):
        self.u0, self.v0, self.u1, self.v1 = rect
        self.w = int(round((self.u1 - self.u0) * ppu))
        self.h = int(round((self.v1 - self.v0) * ppu))
        self.ppu = ppu
        xs = self.u0 + (np.arange(self.w) + 0.5) / ppu - du
        ys = self.v0 + (np.arange(self.h) + 0.5) / ppu - dv
        self.X, self.Y = np.meshgrid(xs.astype(np.float32), ys.astype(np.float32))
        self.ch = np.zeros((nch, self.h, self.w), np.float32)

    # --- coverage from signed distance (face units) -> 0..1 with 1-pixel antialiasing
    def cov(self, d):
        return np.clip(0.5 - d * self.ppu, 0.0, 1.0)

    def add(self, c, a):
        np.maximum(self.ch[c], a, out=self.ch[c])

    def sub(self, c, a):
        self.ch[c] *= (1.0 - a)

    def finish(self, pad=3):
        self.ch[:, :pad, :] = 0
        self.ch[:, -pad:, :] = 0
        self.ch[:, :, :pad] = 0
        self.ch[:, :, -pad:] = 0
        return self.ch


def sd_ellipse(X, Y, cx, cy, rx, ry):
    k = np.sqrt(((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2)
    return (k - 1.0) * min(rx, ry)


def sd_halfplane(X, Y, p, n):
    """Signed distance to the half plane {q: (q - p).n <= 0} (n need not be unit)."""
    nx, ny = n
    L = math.hypot(nx, ny)
    return ((X - p[0]) * nx + (Y - p[1]) * ny) / L


def d_segment(X, Y, a, b):
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy + 1e-12
    t = np.clip(((X - ax) * vx + (Y - ay) * vy) / L2, 0.0, 1.0)
    return np.hypot(X - (ax + t * vx), Y - (ay + t * vy))


def d_polyline(X, Y, pts):
    d = np.full(X.shape, 1e9, np.float32)
    for a, b in zip(pts[:-1], pts[1:]):
        np.minimum(d, d_segment(X, Y, a, b), out=d)
    return d


def inside_poly(X, Y, pts):
    """Even-odd point-in-polygon, vectorised over the grid."""
    ins = np.zeros(X.shape, bool)
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if y1 == y2:
            continue
        cond = (Y >= min(y1, y2)) & (Y < max(y1, y2))
        xint = x1 + (Y - y1) * (x2 - x1) / (y2 - y1)
        ins ^= cond & (X < xint)
    return ins


def sd_poly(X, Y, pts):
    d = d_polyline(X, Y, list(pts) + [pts[0]])
    return np.where(inside_poly(X, Y, pts), -d, d)


def qbez(p0, p1, p2, n=24):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2 = map(np.asarray, (p0, p1, p2))
    return [tuple(p) for p in ((1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2)]


def arc(cx, cy, rx, ry, a0, a1, n=28):
    return [(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in np.linspace(a0, a1, n)]


def stroke(cell, c, pts, width):
    cell.add(c, cell.cov(d_polyline(cell.X, cell.Y, pts) - width / 2))


# ====================================================================== eyes
INK_W = 0.0105               # outline width (face units)
LID_W = 0.0175               # upper lid / lash line
BROW_W = 0.020


def _eye(cell, side, p, blink):
    """side -1 = character's right (viewer's left), +1 = character's left."""
    X, Y = cell.X, cell.Y
    cx, cy = 0.5 + side * EYE_C, EYE_V
    rx, ry = EYE_RX, EYE_RY * p["open"]
    inner = -side                                   # direction (in u) towards the nose
    if p["style"] == "arc_happy":                   # ^ ^ closed laughing eyes
        stroke(cell, 1, arc(cx, cy - 0.022, rx * 0.95, ry * 0.75, math.radians(20), math.radians(160)), LID_W)
        return
    # upper lid line: through (cx, cy + ry*lid_h) tilted down towards the inner corner for + lid
    lid_h = {0: 1.0, 1: 0.12, 2: -1.0}[blink]
    asym = p["style"] == "asym" and side > 0
    tilt = p["lid"] * 0.55 + (0.18 if asym else 0.0)
    if blink == 2:
        stroke(cell, 1, arc(cx, cy - 0.005, rx * 1.02, ry * 0.32, math.radians(200), math.radians(340)), LID_W)
        return
    py = cy + ry * (lid_h if blink else 1.15) - (0.012 if asym else 0.0)
    nrm = (inner * tilt, 1.0)                       # half plane below the lid line
    d_e = sd_ellipse(X, Y, cx, cy, rx, ry)
    d_lid = sd_halfplane(X, Y, (cx, py - (0.0 if blink == 0 else 0.0)), nrm)
    low_y = cy - ry * (1.0 - 1.15 * p["low"])
    d_low = -sd_halfplane(X, Y, (cx, low_y), (0.0, 1.0))
    d = np.maximum(np.maximum(d_e, d_lid), d_low)  # visible eye white
    cell.add(0, cell.cov(d + INK_W * 0.35))
    cell.add(1, cell.cov(np.abs(d) - INK_W / 2))  # outline
    # heavier upper lid: the part of the lid boundary that lies on the white
    on_lid = cell.cov(np.abs(d_lid) - LID_W / 2) * cell.cov(np.maximum(d_e, d_low) - LID_W * 0.4)
    top = cell.cov(np.abs(d_e) - LID_W / 2) * (Y > cy + ry * 0.35) * cell.cov(d_lid)
    cell.add(1, np.maximum(on_lid, top))
    # outer lash flick
    ox = cx - inner * rx * 0.92
    stroke(cell, 1, [(ox, cy + ry * 0.45 * min(1.0, lid_h + 0.3)), (ox - inner * 0.016, cy + ry * 0.62)], INK_W)


def _brow(cell, side, p):
    dy, inner_raise, arch = p["brow"]
    cx = 0.5 + side * EYE_C
    inner = -side
    by = EYE_V + EYE_RY * 1.18 + 0.040 + dy
    if p["style"] == "asym" and side > 0:
        dy2 = 0.018
    else:
        dy2 = 0.0
    a = (cx + inner * 0.062, by + inner_raise + dy2)
    b = (cx - inner * 0.070, by - inner_raise * 0.25 + dy2)
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + arch * 2)
    stroke(cell, 1, qbez(a, m, b), BROW_W)


def _blush(cell, side, amt):
    if amt <= 0:
        return
    cx, cy = 0.5 + side * (EYE_C + 0.045), EYE_V - EYE_RY - 0.045
    d = sd_ellipse(cell.X, cell.Y, cx, cy, 0.055, 0.024)
    cell.add(2, np.clip(-d / 0.02, 0, 1) * amt)
    for k in (-1, 0, 1):                            # three little hatch lines
        x = cx + k * 0.022
        stroke_c = d_segment(cell.X, cell.Y, (x + 0.006, cy + 0.012), (x - 0.006, cy - 0.012))
        cell.add(2, cell.cov(stroke_c - 0.004) * amt)


def _sweat(cell):
    cx, cy = 0.5 + EYE_C + 0.11, EYE_V + 0.10
    pts = [(cx, cy + 0.05)] + arc(cx, cy, 0.024, 0.026, math.radians(-10), math.radians(-170), 18)[::-1]
    d = sd_poly(cell.X, cell.Y, pts)
    cell.add(0, cell.cov(d))
    cell.add(1, cell.cov(np.abs(d) - INK_W * 0.4))


def eye_cell(expr, blink):
    p = dict(_E, **EYE_PARAMS[expr])
    c = Cell(EYES_RECT)
    for side in (-1, 1):
        _eye(c, side, p, blink)
        _brow(c, side, p)
        _blush(c, side, p["blush"])
    if p["sweat"]:
        _sweat(c)
    return c.finish()


def pupil_cell(size):
    c = Cell(EYES_RECT, nch=2)
    r = (0.030, 0.017, 0.038)[size]
    for side in (-1, 1):
        cx, cy = 0.5 + side * EYE_C, EYE_V - 0.006
        c.add(0, c.cov(sd_ellipse(c.X, c.Y, cx, cy, r, r * 1.12)))
        c.add(1, c.cov(sd_ellipse(c.X, c.Y, cx - r * 0.38, cy + r * 0.45, r * 0.30, r * 0.30)))
        if size != 1:
            c.add(1, c.cov(sd_ellipse(c.X, c.Y, cx + r * 0.35, cy - r * 0.40, r * 0.13, r * 0.13)))
    return c.finish()


# ====================================================================== mouths
def _open_mouth(c, pts, teeth_top=0.0, teeth_bot=0.0):
    """Filled open mouth: interior (G), optional teeth bands (B), ink outline (R)."""
    d = sd_poly(c.X, c.Y, pts)
    inside = c.cov(d)
    c.add(1, inside)
    ys = [p[1] for p in pts]
    top, bot = max(ys), min(ys)
    if teeth_top > 0:
        c.add(2, inside * (c.Y > top - (top - bot) * teeth_top))
    if teeth_bot > 0:
        c.add(2, inside * (c.Y < bot + (top - bot) * teeth_bot))
    c.add(0, c.cov(np.abs(d) - INK_W / 2))


def _ell(cx, cy, rx, ry, n=40):
    return arc(cx, cy, rx, ry, 0, 2 * math.pi * (n - 1) / n, n)


def mouth_cell(shape):
    c = Cell(MOUTH_RECT)
    mx, my = MOUTH_C
    c.X = mx + (c.X - mx) / MOUTH_SCALE         # draw in scaled coordinates (lines get MOUTH_SCALE thicker too)
    c.Y = my + (c.Y - my) / MOUTH_SCALE
    W = INK_W * 1.35
    if shape == "flat":
        stroke(c, 0, [(mx - 0.05, my), (mx + 0.05, my)], W)
    elif shape == "smile":
        stroke(c, 0, qbez((mx - 0.075, my + 0.018), (mx, my - 0.05), (mx + 0.075, my + 0.018)), W)
    elif shape == "grin":
        top = qbez((mx - 0.085, my + 0.022), (mx, my + 0.012), (mx + 0.085, my + 0.022), 12)
        bot = qbez((mx + 0.085, my + 0.022), (mx, my - 0.095), (mx - 0.085, my + 0.022), 20)[1:-1]
        _open_mouth(c, top + bot, teeth_top=0.30)
    elif shape == "frown":
        stroke(c, 0, qbez((mx - 0.065, my - 0.02), (mx, my + 0.035), (mx + 0.065, my - 0.02)), W)
    elif shape == "grit":
        pts = [(mx - 0.07, my + 0.025), (mx + 0.07, my + 0.025), (mx + 0.07, my - 0.025), (mx - 0.07, my - 0.025)]
        _open_mouth(c, pts, teeth_top=1.0)
        for k in (-2, -1, 0, 1, 2):
            stroke(c, 0, [(mx + k * 0.026, my + 0.024), (mx + k * 0.026, my - 0.024)], INK_W * 0.7)
        stroke(c, 0, [(mx - 0.07, my), (mx + 0.07, my)], INK_W * 0.7)
    elif shape == "small_o":
        _open_mouth(c, _ell(mx, my - 0.005, 0.022, 0.028))
    elif shape == "big_o":
        _open_mouth(c, _ell(mx, my - 0.02, 0.042, 0.062), teeth_top=0.12)
    elif shape == "wavy":
        xs = np.linspace(mx - 0.07, mx + 0.07, 40)
        stroke(c, 0, [(x, my + 0.010 * math.sin((x - mx) / 0.07 * 3 * math.pi)) for x in xs], W)
    elif shape == "smirk_side":
        stroke(c, 0, qbez((mx - 0.03, my - 0.004), (mx + 0.03, my - 0.012), (mx + 0.075, my + 0.018)), W)
    elif shape == "smirk":
        stroke(c, 0, qbez((mx - 0.07, my - 0.006), (mx, my - 0.016), (mx + 0.065, my + 0.016)), W)
    elif shape == "tight":
        stroke(c, 0, qbez((mx - 0.055, my - 0.006), (mx, my + 0.006), (mx + 0.055, my - 0.006)), W * 1.15)
    elif shape == "wavy_open":
        xs = np.linspace(mx - 0.065, mx + 0.065, 24)
        top = [(x, my + 0.012 + 0.008 * math.sin((x - mx) / 0.065 * 3 * math.pi)) for x in xs]
        bot = [(x, my - 0.030 + 0.008 * math.sin((x - mx) / 0.065 * 3 * math.pi + 1)) for x in xs[::-1]]
        _open_mouth(c, top + bot, teeth_top=0.35)
    # ---------------- visemes
    elif shape == "M":
        stroke(c, 0, qbez((mx - 0.045, my + 0.002), (mx, my - 0.006), (mx + 0.045, my + 0.002)), W * 1.2)
    elif shape == "E":
        top = qbez((mx - 0.075, my + 0.012), (mx, my + 0.022), (mx + 0.075, my + 0.012), 12)
        bot = qbez((mx + 0.075, my + 0.012), (mx, my - 0.040), (mx - 0.075, my + 0.012), 16)[1:-1]
        _open_mouth(c, top + bot, teeth_top=0.40)
    elif shape == "A":
        _open_mouth(c, _ell(mx, my - 0.012, 0.050, 0.042), teeth_top=0.18)
    elif shape == "AA":
        top = qbez((mx - 0.07, my + 0.015), (mx, my + 0.03), (mx + 0.07, my + 0.015), 12)
        bot = qbez((mx + 0.07, my + 0.015), (mx, my - 0.15), (mx - 0.07, my + 0.015), 20)[1:-1]
        _open_mouth(c, top + bot, teeth_top=0.16)
    elif shape == "O":
        _open_mouth(c, _ell(mx, my - 0.012, 0.032, 0.045))
    elif shape == "F":
        pts = [(mx - 0.055, my + 0.012), (mx + 0.055, my + 0.012), (mx + 0.05, my - 0.012), (mx - 0.05, my - 0.012)]
        _open_mouth(c, pts, teeth_top=0.75)
        stroke(c, 0, qbez((mx - 0.06, my - 0.016), (mx, my - 0.030), (mx + 0.06, my - 0.016)), W)
    else:
        raise ValueError(shape)
    return c.finish()


# ====================================================================== atlases
def _assemble(cells, grid):
    """cells: list of (nch, h, w) arrays, index k -> col k % cols, row k // cols (row 0 = bottom)."""
    cols, rows = grid
    nch, h, w = cells[0].shape
    out = np.zeros((rows * h, cols * w, 4), np.float32)
    out[..., 3] = 1.0
    for k, cdata in enumerate(cells):
        cx, cy = k % cols, k // cols
        for ch in range(nch):
            out[cy * h:(cy + 1) * h, cx * w:(cx + 1) * w, ch] = cdata[ch]
    return out


def build_atlases():
    """-> dict name -> (H, W, 4) float32 RGBA (bottom-up rows), plus the grid info."""
    eyes = [eye_cell(e, b) for e in EXPRESSIONS for b in range(3)]
    pupils = [pupil_cell(s) for s in range(3)]
    mouths = [mouth_cell(s) for s in MOUTH_SHAPES + VISEMES]
    return {
        "eyes": _assemble(eyes, EYES_GRID),
        "pupils": _assemble(pupils, PUPIL_GRID),
        "mouth": _assemble(mouths, MOUTH_GRID),
    }


LAYERS = {   # layer -> (rect, grid)   used by the shader builder
    "eyes": (EYES_RECT, EYES_GRID),
    "pupils": (EYES_RECT, PUPIL_GRID),
    "mouth": (MOUTH_RECT, MOUTH_GRID),
}


def eyes_index(expr, blink):
    return EXPR[expr] * 3 + blink


def pupil_size(expr):
    return dict(_E, **EYE_PARAMS[expr])["pupil"]


def eyes_closed_style(expr):
    return EYE_PARAMS[expr].get("style") == "arc_happy"


# ====================================================================== preview (outside Blender)
def preview(out_dir):
    """Composite every expression (open eyes + rest mouth) and every viseme on an off-white disc -> PNG."""
    import os
    from PIL import Image
    A = build_atlases()
    os.makedirs(out_dir, exist_ok=True)
    for k, a in A.items():
        Image.fromarray((np.flipud(a[..., :3]) * 255).astype(np.uint8)).save(os.path.join(out_dir, "atlas_%s.png" % k))
    S = 320
    tiles = []
    for e in EXPRESSIONS:
        for blink in (0, 2):
            tiles.append(_compose(A, eyes_index(e, blink), pupil_size(e), mouth_index(e), S))
    for v in VISEMES:
        tiles.append(_compose(A, eyes_index("neutral", 0), 0, VIS[v], S))
    cols = 8
    rows = (len(tiles) + cols - 1) // cols
    sheet = np.ones((rows * S, cols * S, 3), np.float32) * 0.2
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        sheet[r * S:(r + 1) * S, c * S:(c + 1) * S] = t
    Image.fromarray((sheet * 255).astype(np.uint8)).save(os.path.join(out_dir, "faces_preview.png"))


def _compose(A, ei, ps, mi, S):
    """Reference implementation of the head shader's compositing (CPU, for previews)."""
    head = np.array([0xF5, 0xEF, 0xE6]) / 255.0
    ink = np.array([0.08, 0.07, 0.07])
    ys, xs = np.mgrid[0:S, 0:S]
    u = (xs + 0.5) / S
    v = 1 - (ys + 0.5) / S
    col = np.zeros((S, S, 3)) + 0.2
    disc = (u - 0.5) ** 2 + (v - 0.5) ** 2 < 0.25
    col[disc] = head

    def sample(atlas, rect, grid, idx, du=0.0, dv=0.0):
        u0, v0, u1, v1 = rect
        cu = np.clip((u - u0) / (u1 - u0) - du, 0, 1)
        cv = np.clip((v - v0) / (v1 - v0) - dv, 0, 1)
        cols, rows = grid
        H, W = atlas.shape[:2]
        au = (cu + idx % cols) / cols
        av = (cv + idx // cols) / rows
        return atlas[np.clip((av * H).astype(int), 0, H - 1), np.clip((au * W).astype(int), 0, W - 1)]

    e = sample(A["eyes"], EYES_RECT, EYES_GRID, ei)
    p = sample(A["pupils"], EYES_RECT, PUPIL_GRID, ps)
    m = sample(A["mouth"], MOUTH_RECT, MOUTH_GRID, mi)
    mix = lambda c, k, a: c * (1 - a[..., None] * disc[..., None]) + np.asarray(k) * (a[..., None] * disc[..., None])  # noqa
    col = mix(col, [1, 1, 1], e[..., 0])
    col = mix(col, ink, p[..., 0] * e[..., 0])
    col = mix(col, [1, 1, 1], p[..., 1] * e[..., 0])
    col = mix(col, [0.96, 0.55, 0.55], e[..., 2] * 0.7)
    col = mix(col, ink, e[..., 1])
    col = mix(col, [0.45, 0.13, 0.15], m[..., 1])
    col = mix(col, [1, 1, 1], m[..., 2])
    col = mix(col, ink, m[..., 0])
    return col


if __name__ == "__main__":
    import sys
    preview(sys.argv[1] if len(sys.argv) > 1 else "build/face_preview")
