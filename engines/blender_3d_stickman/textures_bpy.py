"""Pure-numpy procedural & pre-rendered storytelling textures (runs inside Blender without Pillow).

All procedural images are built bottom-up (row 0 = bottom) in normalized [0, 1] UV coordinates, matching
Blender's `image.pixels` layout, packed as sRGB RGBA images.
"""
import math
import os

import numpy as np

# ---------------------------------------------------------------------- raster drawing primitives
class Canvas:
    def __init__(self, w, h, bg=(0.04, 0.05, 0.09, 1.0)):
        self.w, self.h = int(w), int(h)
        self.img = np.zeros((self.h, self.w, 4), np.float32)
        self.img[..., :] = bg
        xs = (np.arange(self.w, dtype=np.float32) + 0.5) / self.w
        ys = (np.arange(self.h, dtype=np.float32) + 0.5) / self.h
        self.X, self.Y = np.meshgrid(xs, ys)

    def blend(self, cov, color):
        c = np.clip(cov, 0.0, 1.0)[..., None]
        col = np.asarray(color, np.float32)
        if len(col) == 3:
            col = np.append(col, 1.0)
        self.img = self.img * (1.0 - c * col[3]) + col * (c * col[3])

    def rect(self, x0, y0, x1, y1, color, r=0.0):
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        hx, hy = max(1e-4, (x1 - x0) * 0.5 - r), max(1e-4, (y1 - y0) * 0.5 - r)
        dx = np.maximum(np.abs(self.X - cx) - hx, 0.0)
        dy = np.maximum(np.abs(self.Y - cy) - hy, 0.0)
        d = np.hypot(dx, dy) - r
        aa = 1.5 / max(self.w, self.h)
        self.blend(np.clip(0.5 - d / aa, 0.0, 1.0), color)

    def circle(self, cx, cy, rad, color, aspect=None):
        asp = (self.w / self.h) if aspect is None else aspect
        d = np.hypot((self.X - cx) * asp, self.Y - cy) - rad
        aa = 1.5 / self.h
        self.blend(np.clip(0.5 - d / aa, 0.0, 1.0), color)

    def ring(self, cx, cy, rad, thick, color, aspect=None):
        asp = (self.w / self.h) if aspect is None else aspect
        d = np.abs(np.hypot((self.X - cx) * asp, self.Y - cy) - rad) - thick * 0.5
        aa = 1.5 / self.h
        self.blend(np.clip(0.5 - d / aa, 0.0, 1.0), color)

    def line(self, p0, p1, thick, color):
        ax, ay = p0
        bx, by = p1
        vx, vy = bx - ax, by - ay
        L2 = vx * vx + vy * vy + 1e-12
        t = np.clip(((self.X - ax) * vx + (self.Y - ay) * vy) / L2, 0.0, 1.0)
        d = np.hypot(self.X - (ax + t * vx), self.Y - (ay + t * vy)) - thick * 0.5
        aa = 1.5 / max(self.w, self.h)
        self.blend(np.clip(0.5 - d / aa, 0.0, 1.0), color)

    def polyline(self, pts, thick, color):
        for a, b in zip(pts[:-1], pts[1:]):
            self.line(a, b, thick, color)


# Minimal geometric 3x5 vector font for clean crisp UI labels (A-Z, 0-9, ?, :, !, -)
_GLYPHS = {
    "0": [((0, 0), (1, 0), (1, 1), (0, 1), (0, 0))],
    "1": [((0.25, 0.8), (0.55, 1), (0.55, 0)), ((0.2, 0), (0.9, 0))],
    "2": [((0, 0.82), (0.2, 1), (0.85, 1), (1, 0.82), (1, 0.58), (0, 0), (1, 0))],
    "3": [((0, 1), (1, 1), (1, 0.52), (0.25, 0.52)), ((1, 0.52), (1, 0), (0, 0))],
    "4": [((0, 1), (0, 0.45), (1, 0.45)), ((0.8, 1), (0.8, 0))],
    "5": [((1, 1), (0, 1), (0, 0.55), (0.85, 0.55), (1, 0.4), (1, 0.1), (0.8, 0), (0, 0))],
    "6": [((0.9, 1), (0.2, 1), (0, 0.7), (0, 0), (1, 0), (1, 0.5), (0, 0.5))],
    "7": [((0, 1), (1, 1), (0.35, 0))],
    "8": [((0, 0), (1, 0), (1, 1), (0, 1), (0, 0)), ((0, 0.5), (1, 0.5))],
    "9": [((1, 0.5), (0, 0.5), (0, 1), (1, 1), (1, 0), (0.15, 0))],
    "*": [((0.5, 0.8), (0.5, 0.2)), ((0.15, 0.65), (0.85, 0.35)), ((0.15, 0.35), (0.85, 0.65))],
    "#": [((0.3, 0.9), (0.25, 0.1)), ((0.75, 0.9), (0.7, 0.1)), ((0.1, 0.65), (0.9, 0.65)), ((0.1, 0.35), (0.9, 0.35))],
    "?": [((0.1, 0.78), (0.3, 1), (0.85, 1), (1, 0.8), (0.95, 0.58), (0.5, 0.48), (0.5, 0.26)), ((0.5, 0.08), (0.5, 0.0))],
    ":": [((0.5, 0.72), (0.5, 0.64)), ((0.5, 0.28), (0.5, 0.20))],
    "!": [((0.5, 1.0), (0.5, 0.28)), ((0.5, 0.08), (0.5, 0.0))],
    "-": [((0.15, 0.5), (0.85, 0.5))],
    "I": [((0.2, 1), (0.8, 1)), ((0.5, 1), (0.5, 0)), ((0.2, 0), (0.8, 0))],
    "N": [((0, 0), (0, 1), (1, 0), (1, 1))],
    "C": [((1, 0.85), (0.75, 1), (0.2, 1), (0, 0.8), (0, 0.2), (0.2, 0), (0.75, 0), (1, 0.15))],
    "O": [((0, 0.2), (0, 0.8), (0.2, 1), (0.8, 1), (1, 0.8), (1, 0.2), (0.8, 0), (0.2, 0), (0, 0.2))],
    "M": [((0, 0), (0, 1), (0.5, 0.45), (1, 1), (1, 0))],
    "G": [((1, 0.85), (0.75, 1), (0.2, 1), (0, 0.8), (0, 0.2), (0.2, 0), (0.95, 0), (0.95, 0.48), (0.55, 0.48))],
    "A": [((0, 0), (0.5, 1), (1, 0)), ((0.2, 0.38), (0.8, 0.38))],
    "L": [((0, 1), (0, 0), (1, 0))],
    "E": [((1, 1), (0, 1), (0, 0), (1, 0)), ((0, 0.5), (0.75, 0.5))],
    "F": [((1, 1), (0, 1), (0, 0)), ((0, 0.52), (0.75, 0.52))],
    "R": [((0, 0), (0, 1), (0.85, 1), (1, 0.82), (0.85, 0.52), (0, 0.52)), ((0.45, 0.52), (1, 0))],
    "Z": [((0, 1), (1, 1), (0, 0), (1, 0))],
    "H": [((0, 1), (0, 0)), ((1, 1), (1, 0)), ((0, 0.5), (1, 0.5))],
    "2": [((0, 0.82), (0.2, 1), (0.85, 1), (1, 0.82), (1, 0.58), (0, 0), (1, 0))],
    " ": [],
}


def draw_text(cv, text, x0, y0, cw, ch, gap, thick, color):
    x = x0
    for ch_ in text.upper():
        for seg in _GLYPHS.get(ch_, ()):
            pts = [(x + px * cw, y0 + py * ch) for px, py in seg]
            cv.polyline(pts, thick, color)
        x += cw + gap


def _draw_strokes(cv, strokes, x0, y0, w, h, thick, color):
    for seg in strokes:
        cv.polyline([(x0 + px * w, y0 + py * h) for px, py in seg], thick, color)


# Japanese vector glyphs in normalized [0, 1]x[0, 1] box (y up)
_JP = {
    "警": [
        ((0.08, 0.90), (0.48, 0.90)), ((0.18, 0.96), (0.18, 0.82)), ((0.38, 0.96), (0.38, 0.82)),
        ((0.08, 0.77), (0.46, 0.77), (0.46, 0.58), (0.34, 0.58)),
        ((0.15, 0.71), (0.32, 0.71), (0.32, 0.63), (0.15, 0.63), (0.15, 0.71)),
        ((0.62, 0.96), (0.55, 0.76)), ((0.60, 0.86), (0.92, 0.86)),
        ((0.86, 0.86), (0.72, 0.64), (0.56, 0.58)), ((0.63, 0.78), (0.92, 0.58)),
        ((0.50, 0.53), (0.50, 0.46)), ((0.14, 0.46), (0.86, 0.46)),
        ((0.24, 0.37), (0.76, 0.37)), ((0.24, 0.28), (0.76, 0.28)),
        ((0.22, 0.19), (0.78, 0.19), (0.78, 0.05), (0.22, 0.05), (0.22, 0.19)),
    ],
    "察": [
        ((0.50, 0.96), (0.50, 0.86)),
        ((0.12, 0.74), (0.12, 0.86), (0.88, 0.86), (0.88, 0.74)),
        ((0.24, 0.76), (0.12, 0.56)), ((0.22, 0.72), (0.44, 0.72), (0.32, 0.48), (0.12, 0.38)),
        ((0.20, 0.60), (0.34, 0.54)),
        ((0.56, 0.72), (0.84, 0.72), (0.68, 0.52)), ((0.54, 0.62), (0.90, 0.38)),
        ((0.28, 0.38), (0.72, 0.38)), ((0.18, 0.27), (0.82, 0.27)),
        ((0.50, 0.27), (0.50, 0.05), (0.42, 0.09)),
        ((0.30, 0.19), (0.16, 0.08)), ((0.70, 0.19), (0.86, 0.08)),
    ],
    "コ": [((0.15, 0.84), (0.85, 0.84), (0.85, 0.16), (0.15, 0.16))],
    "ン": [((0.18, 0.82), (0.42, 0.66)), ((0.18, 0.18), (0.86, 0.62))],
    "ビ": [((0.25, 0.90), (0.25, 0.20), (0.82, 0.20)), ((0.25, 0.58), (0.80, 0.68)),
           ((0.72, 0.88), (0.78, 0.76)), ((0.84, 0.88), (0.90, 0.76))],
    "ニ": [((0.20, 0.72), (0.80, 0.72)), ((0.12, 0.26), (0.88, 0.26))],
    "ラ": [((0.24, 0.86), (0.76, 0.86)), ((0.16, 0.62), (0.84, 0.62), (0.68, 0.28), (0.30, 0.12))],
    "ー": [((0.48, 0.88), (0.48, 0.12))],
    "メ": [((0.78, 0.86), (0.22, 0.14)), ((0.26, 0.68), (0.76, 0.32))],
    "止": [((0.52, 0.90), (0.52, 0.14)), ((0.52, 0.52), (0.84, 0.52)),
           ((0.26, 0.60), (0.26, 0.14)), ((0.10, 0.14), (0.90, 0.14))],
    "ま": [((0.16, 0.74), (0.84, 0.74)), ((0.20, 0.50), (0.80, 0.50)),
           ((0.52, 0.90), (0.52, 0.18), (0.36, 0.10), (0.24, 0.20), (0.44, 0.30), (0.82, 0.16))],
    "れ": [((0.28, 0.90), (0.28, 0.10)),
           ((0.12, 0.68), (0.42, 0.68), (0.14, 0.30), (0.68, 0.72), (0.72, 0.22), (0.88, 0.18))],
}


# ---------------------------------------------------------------------- storytelling textures
def make_phone_incoming(w=360, h=720):
    cv = Canvas(w, h, (0.04, 0.05, 0.11, 1.0))
    # subtle midnight gradient
    cv.img[..., 2] += 0.08 * (1.0 - cv.Y)
    # top status bar: 23:00
    draw_text(cv, "23:00", 0.31, 0.91, 0.055, 0.042, 0.022, 0.012, (0.85, 0.92, 1.0, 1.0))
    # pulsing crimson alert halo
    cv.ring(0.5, 0.65, 0.22, 0.015, (0.95, 0.18, 0.24, 0.6))
    cv.ring(0.5, 0.65, 0.17, 0.018, (1.0, 0.26, 0.30, 0.95))
    cv.circle(0.5, 0.65, 0.14, (0.14, 0.18, 0.34, 1.0))
    # badge star inside caller avatar
    cv.circle(0.5, 0.66, 0.055, (0.95, 0.78, 0.26, 1.0))
    cv.circle(0.5, 0.66, 0.025, (0.14, 0.18, 0.34, 1.0))
    # INCOMING CALL label
    draw_text(cv, "INCOMING CALL", 0.09, 0.46, 0.048, 0.036, 0.016, 0.010, (0.55, 0.85, 1.0, 1.0))
    # bold "警察?"
    _draw_strokes(cv, _JP["警"], 0.14, 0.27, 0.28, 0.14, 0.016, (1.0, 1.0, 1.0, 1.0))
    _draw_strokes(cv, _JP["察"], 0.45, 0.27, 0.28, 0.14, 0.016, (1.0, 1.0, 1.0, 1.0))
    draw_text(cv, "?", 0.76, 0.28, 0.10, 0.12, 0.01, 0.018, (1.0, 0.32, 0.32, 1.0))
    # red decline + green accept buttons
    cv.circle(0.27, 0.13, 0.085, (0.90, 0.18, 0.22, 1.0))
    cv.line((0.22, 0.13), (0.32, 0.13), 0.016, (1, 1, 1, 1))
    cv.circle(0.73, 0.13, 0.085, (0.14, 0.78, 0.42, 1.0))
    cv.polyline([(0.68, 0.12), (0.72, 0.10), (0.78, 0.16)], 0.016, (1, 1, 1, 1))
    return cv.img


def make_phone_dial110(w=360, h=720):
    cv = Canvas(w, h, (0.04, 0.06, 0.12, 1.0))
    cv.rect(0.06, 0.78, 0.94, 0.93, (0.08, 0.13, 0.24, 1.0), r=0.04)
    # Header "1 1 0" in glowing white/cyan
    draw_text(cv, "110", 0.24, 0.81, 0.13, 0.085, 0.06, 0.022, (0.55, 0.96, 1.0, 1.0))
    keys = [("1", True), ("2", False), ("3", False),
            ("4", False), ("5", False), ("6", False),
            ("7", False), ("8", False), ("9", False),
            ("*", False), ("0", True), ("#", False)]
    for idx, (lab, hi) in enumerate(keys):
        r, c = divmod(idx, 3)
        cx = 0.23 + c * 0.27
        cy = 0.65 - r * 0.13
        bg = (0.18, 0.55, 0.88, 1.0) if hi else (0.12, 0.16, 0.26, 1.0)
        cv.circle(cx, cy, 0.095, bg)
        if hi:
            cv.ring(cx, cy, 0.098, 0.012, (0.75, 0.98, 1.0, 1.0))
        draw_text(cv, lab, cx - 0.032, cy - 0.028, 0.064, 0.056, 0.0, 0.014,
                  (1.0, 1.0, 1.0, 1.0) if hi else (0.78, 0.84, 0.94, 1.0))
    # emerald call button
    cv.circle(0.50, 0.11, 0.09, (0.12, 0.82, 0.42, 1.0))
    cv.polyline([(0.44, 0.11), (0.49, 0.09), (0.56, 0.13)], 0.016, (1, 1, 1, 1))
    return cv.img


def make_warning_card(w=640, h=360):
    cv = Canvas(w, h, (0.11, 0.02, 0.06, 1.0))
    cv.rect(0.03, 0.05, 0.97, 0.95, (0.20, 0.03, 0.09, 1.0), r=0.04)
    cv.rect(0.03, 0.90, 0.97, 0.95, (0.98, 0.14, 0.22, 1.0))
    cv.rect(0.03, 0.05, 0.97, 0.10, (0.98, 0.14, 0.22, 1.0))
    # warning triangle on left
    tri = [(0.11, 0.30), (0.29, 0.30), (0.20, 0.72), (0.11, 0.30)]
    cv.polyline(tri, 0.026, (1.0, 0.82, 0.14, 1.0))
    draw_text(cv, "!", 0.185, 0.37, 0.03, 0.22, 0.0, 0.024, (1.0, 0.82, 0.14, 1.0))
    draw_text(cv, "FREEZE!", 0.34, 0.42, 0.072, 0.20, 0.016, 0.022, (1.0, 0.96, 0.96, 1.0))
    return cv.img


def make_sign_konbini(w=256, h=640):
    cv = Canvas(w, h, (0.06, 0.10, 0.18, 1.0))
    cv.rect(0.05, 0.84, 0.95, 0.96, (0.06, 0.72, 0.88, 1.0), r=0.03)
    cv.rect(0.05, 0.74, 0.95, 0.84, (0.12, 0.78, 0.42, 1.0))
    cv.rect(0.05, 0.66, 0.95, 0.74, (0.96, 0.45, 0.12, 1.0))
    draw_text(cv, "24H", 0.18, 0.87, 0.16, 0.06, 0.04, 0.022, (1, 1, 1, 1))
    for k, ch in enumerate(("コ", "ン", "ビ", "ニ")):
        _draw_strokes(cv, _JP[ch], 0.22, 0.50 - k * 0.145, 0.56, 0.115, 0.024, (0.96, 0.98, 1.0, 1.0))
    return cv.img


def make_sign_ramen(w=256, h=640):
    cv = Canvas(w, h, (0.58, 0.06, 0.08, 1.0))
    cv.rect(0.06, 0.04, 0.94, 0.96, (0.78, 0.10, 0.12, 1.0), r=0.04)
    cv.rect(0.11, 0.07, 0.89, 0.93, (0.12, 0.04, 0.05, 1.0), r=0.03)
    for k, ch in enumerate(("ラ", "ー", "メ", "ン")):
        _draw_strokes(cv, _JP[ch], 0.22, 0.74 - k * 0.20, 0.56, 0.15, 0.026, (1.0, 0.88, 0.45, 1.0))
    return cv.img


def make_sign_tomare(w=320, h=320):
    cv = Canvas(w, h, (0.86, 0.10, 0.14, 1.0))
    cv.rect(0.04, 0.04, 0.96, 0.96, (0.98, 0.98, 0.98, 1.0))
    cv.rect(0.08, 0.08, 0.92, 0.92, (0.86, 0.10, 0.14, 1.0))
    for k, ch in enumerate(("止", "ま", "れ")):
        _draw_strokes(cv, _JP[ch], 0.08 + k * 0.29, 0.34, 0.25, 0.32, 0.028, (1.0, 1.0, 1.0, 1.0))
    return cv.img


def make_scam_monitor(variant=0, w=512, h=320):
    cv = Canvas(w, h, (0.02, 0.05, 0.10, 1.0))
    for gy in (0.2, 0.4, 0.6, 0.8):
        cv.line((0.05, gy), (0.95, gy), 0.004, (0.08, 0.25, 0.38, 0.7))
    for gx in (0.2, 0.4, 0.6, 0.8):
        cv.line((gx, 0.1), (gx, 0.9), 0.004, (0.08, 0.25, 0.38, 0.7))
    if variant == 0:
        cv.ring(0.38, 0.52, 0.24, 0.015, (0.14, 0.84, 1.0, 1.0))
        cv.ring(0.38, 0.52, 0.12, 0.012, (1.0, 0.22, 0.28, 1.0))
        cv.circle(0.38, 0.52, 0.035, (1.0, 0.25, 0.30, 1.0))
        for k in range(6):
            cv.rect(0.68, 0.78 - k * 0.11, 0.93 - (k % 2) * 0.06, 0.83 - k * 0.11,
                    (1.0, 0.26, 0.32, 0.9) if k == 0 else (0.18, 0.75, 0.95, 0.85))
    else:
        pts = [(0.08 + k * 0.04, 0.48 + 0.22 * math.sin(k * 0.9) * math.cos(k * 0.35)) for k in range(22)]
        cv.polyline(pts, 0.016, (0.18, 0.92, 1.0, 1.0))
        cv.rect(0.08, 0.74, 0.92, 0.88, (0.85, 0.12, 0.20, 0.95), r=0.02)
        draw_text(cv, "CALLING...", 0.12, 0.77, 0.045, 0.07, 0.015, 0.012, (1, 1, 1, 1))
    return cv.img


def make_atm_card_face(w=512, h=320):
    cv = Canvas(w, h, (0.10, 0.16, 0.34, 1.0))
    cv.rect(0.0, 0.70, 1.0, 0.88, (0.88, 0.68, 0.24, 1.0))
    cv.rect(0.10, 0.42, 0.25, 0.60, (0.94, 0.78, 0.32, 1.0), r=0.02)
    draw_text(cv, "BANK", 0.62, 0.74, 0.055, 0.09, 0.018, 0.014, (0.10, 0.14, 0.24, 1.0))
    draw_text(cv, "1108-4920", 0.10, 0.18, 0.055, 0.09, 0.016, 0.014, (0.92, 0.95, 1.0, 1.0))
    return cv.img


BUILDERS = {
    "phone_incoming": make_phone_incoming,
    "phone_dial110": make_phone_dial110,
    "warning_card": make_warning_card,
    "sign_konbini": make_sign_konbini,
    "sign_ramen": make_sign_ramen,
    "sign_tomare": make_sign_tomare,
    "scam_monitor_0": lambda: make_scam_monitor(0),
    "scam_monitor_1": lambda: make_scam_monitor(1),
    "atm_card_face": make_atm_card_face,
}


def load_or_make(name, tex_dir=None):
    """Return a packed Blender Image for `name`: load <tex_dir>/<name>.png if present, else generate in numpy."""
    import bpy
    existing = bpy.data.images.get("tex_" + name)
    if existing is not None:
        return existing
    if tex_dir:
        png = os.path.join(tex_dir, name + ".png")
        if os.path.exists(png):
            img = bpy.data.images.load(png)
            img.name = "tex_" + name
            img.colorspace_settings.name = "sRGB"
            img.pack()
            return img
    arr = BUILDERS[name]()
    h, w = arr.shape[:2]
    img = bpy.data.images.new("tex_" + name, w, h, alpha=True)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(arr.ravel())
    img.update()
    img.pack()
    return img
