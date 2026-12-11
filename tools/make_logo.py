#!/usr/bin/env python3
"""Build every form of the logo from branding/scythe-source.jpg.

Usage: python3 tools/make_logo.py            (needs Pillow, numpy and jp2a)

Writes, into installer/zeta_installer/:
  art/scythe-{small,medium,large}.txt   ASCII for the tty, made with jp2a
  assets/logo-{dark,light}.png          boot splash (white or black on transparent)
  assets/logo-small-{dark,light}.png    the same for GRUB, which draws images at their own size
  assets/pixel-{dark,light}.png         one solid colour, for bars and selections
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "installer" / "zeta_installer"
sys.path.insert(0, str(ROOT / "installer"))
from zeta_installer.config import THEMES  # noqa: E402

CHARS = " .:-=+*#%@"                    # light to dense, plain ASCII only
SIZES = {"small": 18, "medium": 26, "large": 38}
PNG_WIDTH = 360
SMALL_WIDTH = 120


def cropped() -> Image.Image:
    grey = ImageOps.grayscale(Image.open(ROOT / "branding" / "scythe-source.jpg"))
    ys, xs = np.where(np.asarray(grey) < 128)
    return grey.crop((xs.min() - 6, ys.min() - 6, xs.max() + 7, ys.max() + 7))


def to_ascii(img: Image.Image, cols: int) -> str:
    img = ImageOps.autocontrast(img.filter(ImageFilter.MinFilter(5)), cutoff=1)
    with tempfile.NamedTemporaryFile(suffix=".jpg") as tmp:
        img.save(tmp.name, quality=95)
        out = subprocess.run(["jp2a", f"--width={cols}", "--invert", f"--chars={CHARS}", tmp.name],
                             capture_output=True, text=True, check=True).stdout
    lines = [line.rstrip() for line in out.split("\n")]
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(lines) + "\n"


def main():
    img = cropped()
    (PKG / "art").mkdir(exist_ok=True)
    (PKG / "assets").mkdir(exist_ok=True)
    for name, cols in SIZES.items():
        text = to_ascii(img, cols)
        (PKG / "art" / f"scythe-{name}.txt").write_text(text)
        print(f"--- scythe-{name}\n{text}")
    alpha = img.point(lambda v: 0 if v > 225 else 255 if v < 60 else round((225 - v) * 255 / 165))
    alpha = alpha.resize((PNG_WIDTH, PNG_WIDTH * alpha.height // alpha.width), Image.LANCZOS)
    for key, (_, fg, _bg) in THEMES.items():
        rgb = tuple(int(fg[i:i + 2], 16) for i in (1, 3, 5))
        logo = Image.new("RGBA", alpha.size, rgb + (0,))
        logo.putalpha(alpha)
        logo.save(PKG / "assets" / f"logo-{key}.png", optimize=True)
        small = logo.resize((SMALL_WIDTH, SMALL_WIDTH * logo.height // logo.width), Image.LANCZOS)
        small.save(PKG / "assets" / f"logo-small-{key}.png", optimize=True)
        Image.new("RGBA", (4, 4), rgb + (255,)).save(PKG / "assets" / f"pixel-{key}.png")
    print("logo PNG size:", alpha.size, "small:", small.size)


if __name__ == "__main__":
    main()
