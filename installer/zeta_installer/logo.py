"""The Zeta logo for the tty, fastfetch and /etc/issue: a classic scythe.

The art in art/*.txt is generated from branding/scythe-source.jpg by
tools/make_logo.py (jp2a). Plain ASCII only: the bare Linux console font
has nothing else.
"""
from pathlib import Path

ART = Path(__file__).parent / "art"

# key: label shown in the installer
VARIANTS = {
    "scythe-small": "Scythe, small",
    "scythe-medium": "Scythe, medium",
    "scythe-large": "Scythe, large",
    "name": "Name only",
}
DEFAULT = "scythe-medium"


def spaced(name: str) -> str:
    return " ".join(name.upper())


def render(variant: str, name: str = "Zeta") -> str:
    """The logo with the name underneath, every line padded to one width (safe to centre as a block)."""
    lines = []
    if variant != "name":
        lines = (ART / f"{variant}.txt").read_text().rstrip("\n").split("\n") + [""]
    lines.append(spaced(name))
    width = max(len(line) for line in lines)
    art = [line.ljust(width) for line in lines[:-1]]
    return "\n".join(art + [lines[-1].center(width)])


def frames(variant: str, name: str = "Zeta") -> list:
    """Opening animation: the logo is revealed line by line, bottom first."""
    lines = render(variant, name).split("\n")
    blank = " " * len(lines[0])
    return ["\n".join([blank] * (len(lines) - n) + lines[len(lines) - n:]) for n in range(1, len(lines) + 1)]
