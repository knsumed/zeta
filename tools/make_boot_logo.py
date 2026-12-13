"""Make the kernel's console boot logo (kernel/logo/logo_zeta_clut224.ppm) from the scythe.

The kernel turns this plain PPM into its built-in logo at build time; it allows 224 colours at
most. The scythe stays white on black, in shades of grey for smooth edges.
"""
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "installer/zeta_installer/assets/logo-dark.png"
OUT = REPO / "kernel/logo/logo_zeta_clut224.ppm"
SIZE = 80
LEVELS = 16          # grey levels, well under the 224 colours allowed


def make(src: Path = SRC, out: Path = OUT):
    rgba = Image.open(src).convert("RGBA")
    # white scythe drawn with transparency: alpha is the brightness on the black console
    img = Image.composite(rgba.convert("L"), Image.new("L", rgba.size, 0), rgba.getchannel("A"))
    img.thumbnail((SIZE, SIZE), Image.LANCZOS)
    canvas = Image.new("L", (SIZE, SIZE), 0)
    canvas.paste(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2))
    step = 255 / (LEVELS - 1)
    px = [round(round(v / step) * step) for v in canvas.get_flattened_data()]
    if 255 not in px:          # keep pure white even if the source has none
        px[px.index(max(px))] = 255
    lines = ["P3", f"{SIZE} {SIZE}", "255"]
    for y in range(SIZE):
        row = px[y * SIZE:(y + 1) * SIZE]
        lines.append(" ".join(f"{v} {v} {v}" for v in row))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    make(*(Path(a) for a in sys.argv[1:]))
