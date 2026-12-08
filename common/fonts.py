"""Devanagari & Japanese CJK font lookup.  Subtitles and card PNGs are rendered by libass, which finds the
font by family name through fontconfig; this module verifies installation and provides font directories."""
import os

FAMILY = "Noto Sans Devanagari"
CJK_FAMILY = "Noto Sans CJK JP"

FONT_CANDIDATES = [
    # $DEVANAGARI_FONT (path) overrides everything
    os.path.expanduser("~/Library/Fonts/NotoSansDevanagari-Bold.ttf"),
    "/Library/Fonts/NotoSansDevanagari-Bold.ttf",
    os.path.expanduser("~/Library/Fonts/NotoSansDevanagari-VariableFont_wdth,wght.ttf"),
    # Linux / Colab (apt: fonts-noto-core)
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagariUI-Bold.ttf",
]

CJK_FONT_CANDIDATES = [
    # Linux / Colab (apt: fonts-noto-cjk)
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    # macOS fallbacks
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
    "/Library/Fonts/NotoSansJP-Bold.ttf",
]


def font_path():
    """Path of the first Noto Sans Devanagari (Bold) font on this machine."""
    env = os.environ.get("DEVANAGARI_FONT")
    if env:
        return env.partition(":")[0]
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    raise FileNotFoundError("Noto Sans Devanagari Bold not found (Linux/Colab: apt-get install fonts-noto-core)")


def cjk_font_path():
    """Path of an installed Noto Sans CJK JP font (or macOS Japanese fallback), else None."""
    env = os.environ.get("CJK_FONT")
    if env:
        p = env.partition(":")[0]
        return p if os.path.exists(p) else None
    for path in CJK_FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


def cjk_family():
    return CJK_FAMILY


def fonts_dir():
    return os.path.dirname(font_path())
