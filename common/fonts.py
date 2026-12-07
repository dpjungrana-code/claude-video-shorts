"""Devanagari font lookup (from claude_video/kit/caption.py).  Subtitles are burned by libass, which finds the
font by family name through fontconfig; this module only verifies it is installed and gives its folder."""
import os

FAMILY = "Noto Sans Devanagari"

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


def font_path():
    """Path of the first Noto Sans Devanagari (Bold) font on this machine."""
    env = os.environ.get("DEVANAGARI_FONT")
    if env:
        return env.partition(":")[0]
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    raise FileNotFoundError("Noto Sans Devanagari Bold not found (Linux/Colab: apt-get install fonts-noto-core)")


def fonts_dir():
    return os.path.dirname(font_path())
