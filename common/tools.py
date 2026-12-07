"""Binary lookup: $FFMPEG / $FFPROBE override, else the one on PATH (Colab: apt ffmpeg)."""
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tool(name):
    return os.environ.get(name.upper()) or shutil.which(name) or name


FFMPEG = _tool("ffmpeg")
FFPROBE = _tool("ffprobe")
