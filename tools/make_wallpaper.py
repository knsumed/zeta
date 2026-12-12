#!/usr/bin/env python3
"""Build the wallpapers: the reaper and his scythe drawn in ASCII, and the name under it,
and the login screen: the scythe alone, smooth, and the name.

Usage: python3 tools/make_wallpaper.py     (needs Pillow, numpy, DejaVu Sans Mono and Inter)

The silhouette is cut out of branding/reaper-source.jpg, then each character cell gets the
character whose density matches how much of the cell the silhouette covers.
Writes installer/zeta_installer/assets/wallpaper-{dark,light}.png and login-{dark,light}.png,
at 3840x2160: dark is white on black, light is the same picture inverted.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "installer" / "zeta_installer" / "assets"
W, H = 3840, 2160
RAMP = " .:-=+*#%@"                    # light to dense, plain ASCII only
CROP = (480, 400, 1230, 1000)          # the reaper and the scythe in the source, above the ground
CUTS = [(0, 0, 70, 150),               # a butterfly wing that would show as stray dots
        (700, 540, 750, 600)]           # a bush at the edge of the ground
THRESHOLD = 50                         # darker than this is the silhouette
ROWS = 60                              # height of the drawing in text lines
CHAR_PX = 22
NAME, NAME_PX, NAME_TRACKING, GAP = "ZETA", 46, 0.42, 110
MONO = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono.ttf"]
SANS = ["/usr/share/fonts/opentype/inter/Inter-Medium.otf",
        "/usr/share/fonts/rsms-inter-fonts/Inter-Medium.otf"]


def font(paths, size):
    path = next((p for p in paths if Path(p).exists()), None)
    if not path:
        raise SystemExit(f"font not found: {paths[0]}")
    return ImageFont.truetype(path, size)


def silhouette() -> np.ndarray:
    grey = np.asarray(ImageOps.grayscale(Image.open(ROOT / "branding" / "reaper-source.jpg")))
    x0, y0, x1, y1 = CROP
    mask = (grey[y0:y1, x0:x1] < THRESHOLD).astype(float)
    for cx0, cy0, cx1, cy1 in CUTS:
        mask[cy0:cy1, cx0:cx1] = 0
    return mask


def ascii_art(mask: np.ndarray, rows: int, char_aspect: float) -> list:
    h, w = mask.shape
    cell_h = h / rows
    cell_w = cell_h * char_aspect
    cols = int(w / cell_w)
    lines = []
    for r in range(rows):
        line = ""
        for c in range(cols):
            cell = mask[int(r * cell_h):int((r + 1) * cell_h), int(c * cell_w):int((c + 1) * cell_w)]
            line += RAMP[min(len(RAMP) - 1, int(cell.mean() * len(RAMP)))]
        lines.append(line.rstrip())
    width = max(len(x) for x in lines)
    lines.append("-" * width)              # the ground he stands on
    return lines


def text_block(lines: list, mono) -> Image.Image:
    adv = mono.getlength("M")
    line_h = round(CHAR_PX * 1.12)
    width = max(len(x) for x in lines)
    img = Image.new("L", (round(adv * width), line_h * len(lines)), 0)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((0, i * line_h), line, font=mono, fill=255)
    return img


def name_strip() -> Image.Image:
    f = font(SANS, NAME_PX * 4)
    track = NAME_TRACKING * NAME_PX * 4
    widths = [f.getlength(c) for c in NAME]
    img = Image.new("L", (round(sum(widths) + track * (len(NAME) - 1)) + 8, NAME_PX * 6), 0)
    d, x = ImageDraw.Draw(img), 4.0
    for c, w in zip(NAME, widths):
        d.text((x, NAME_PX), c, font=f, fill=255)
        x += w + track
    img = img.crop(img.getbbox())
    return img.resize((img.width // 4, img.height // 4), Image.LANCZOS)


def scythe(height: int) -> Image.Image:
    """The scythe as a smooth white-on-black mask: upscaled, blurred and cut again, so no pixels show."""
    grey = ImageOps.grayscale(Image.open(ROOT / "branding" / "scythe-source.jpg"))
    ys, xs = np.where(np.asarray(grey) < 128)
    big = ImageOps.invert(grey.crop((xs.min() - 8, ys.min() - 8, xs.max() + 9, ys.max() + 9)))
    big = big.resize((round(big.width * height * 2 / big.height), height * 2), Image.LANCZOS)
    big = big.filter(ImageFilter.GaussianBlur(height / 260)).point(lambda v: 255 if v > 128 else 0)
    return big.resize((big.width // 2, height), Image.LANCZOS)


def compose(top_img: Image.Image, name: Image.Image, cx: float = 0.5) -> Image.Image:
    """The picture over the name, as one block centred on cx (a fraction of the width)."""
    top = (H - (top_img.height + GAP + name.height)) // 2
    x = round(W * cx)
    dark = Image.new("L", (W, H), 0)
    dark.paste(255, (x - top_img.width // 2, top), top_img)
    dark.paste(255, (x - name.width // 2, top + top_img.height + GAP), name)
    return dark


def save(img: Image.Image, stem: str):
    img.save(OUT / f"{stem}-dark.png", optimize=True)
    ImageOps.invert(img).save(OUT / f"{stem}-light.png", optimize=True)
    print("wrote", OUT / f"{stem}-dark.png", "and", f"{stem}-light.png")


def main():
    mono = font(MONO, CHAR_PX)
    aspect = mono.getlength("M") / (CHAR_PX * 1.12)
    name = name_strip()
    OUT.mkdir(parents=True, exist_ok=True)
    save(compose(text_block(ascii_art(silhouette(), ROWS, aspect), mono), name), "wallpaper")
    # The login and lock screens put the clock, the avatar and the password in the middle:
    # the scythe stands in the left quarter, clear of them.
    save(compose(scythe(round(H * 0.30)), name, cx=0.25), "login")


if __name__ == "__main__":
    main()
