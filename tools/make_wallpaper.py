#!/usr/bin/env python3
"""Build the wallpapers from branding/scythe-source.jpg: a scythe and the name, nothing else.

Usage: python3 tools/make_wallpaper.py [font.otf]   (needs Pillow, numpy and the Inter font)

Writes installer/zeta_installer/assets/wallpaper-{dark,light}.png at 3840x2160:
dark is white on black, light is the same picture inverted.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "installer" / "zeta_installer" / "assets"
W, H = 3840, 2160
SCYTHE_H = 0.30                 # share of the screen height
NAME = "ZETA"
NAME_PX = 46
NAME_TRACKING = 0.42            # extra space between letters, in ems
GAP = 120                       # between the scythe and the name
FONTS = ["/usr/share/fonts/opentype/inter/Inter-Medium.otf",
         "/usr/share/fonts/rsms-inter-fonts/Inter-Medium.otf",
         "/usr/share/fonts/inter/Inter-Medium.otf"]


def scythe(height: int) -> Image.Image:
    """The scythe as a smooth white-on-black mask: upscaled, blurred and cut again, so no pixels show."""
    grey = ImageOps.grayscale(Image.open(ROOT / "branding" / "scythe-source.jpg"))
    ys, xs = np.where(np.asarray(grey) < 128)
    grey = grey.crop((xs.min() - 8, ys.min() - 8, xs.max() + 9, ys.max() + 9))
    big = ImageOps.invert(grey)
    scale = height * 2 / big.height
    big = big.resize((round(big.width * scale), height * 2), Image.LANCZOS)
    big = big.filter(ImageFilter.GaussianBlur(height / 260))
    big = big.point(lambda v: 255 if v > 128 else 0)
    return big.resize((big.width // 2, height), Image.LANCZOS)


def name_strip(font_path: str) -> Image.Image:
    font = ImageFont.truetype(font_path, NAME_PX * 4)
    track = NAME_TRACKING * NAME_PX * 4
    widths = [font.getlength(c) for c in NAME]
    total = sum(widths) + track * (len(NAME) - 1)
    img = Image.new("L", (round(total) + 8, NAME_PX * 6), 0)
    d, x = ImageDraw.Draw(img), 4.0
    for c, w in zip(NAME, widths):
        d.text((x, NAME_PX), c, font=font, fill=255)
        x += w + track
    img = img.crop(img.getbbox())
    return img.resize((img.width // 4, img.height // 4), Image.LANCZOS)


def main():
    font = next((f for f in sys.argv[1:] + FONTS if Path(f).exists()), None)
    if not font:
        sys.exit("Inter Medium not found: give the path of a font file")
    mark, name = scythe(round(H * SCYTHE_H)), name_strip(font)
    block = mark.height + GAP + name.height
    top = (H - block) // 2
    dark = Image.new("L", (W, H), 0)
    dark.paste(255, ((W - mark.width) // 2, top), mark)
    dark.paste(255, ((W - name.width) // 2, top + mark.height + GAP), name)
    OUT.mkdir(parents=True, exist_ok=True)
    dark.save(OUT / "wallpaper-dark.png", optimize=True)
    ImageOps.invert(dark).save(OUT / "wallpaper-light.png", optimize=True)
    print("wrote", OUT / "wallpaper-dark.png", "and wallpaper-light.png")


if __name__ == "__main__":
    main()
