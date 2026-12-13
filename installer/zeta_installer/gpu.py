"""Which NVIDIA driver a machine needs, from `lspci -nn`."""
import re
import subprocess
from pathlib import Path
from typing import Optional

PCIIDS = Path(__file__).parent / "nvidia-noopen-pciids.txt"


def _load(path: Path = PCIIDS) -> set:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return set()
    return {l.strip().lower() for l in lines if l.strip() and not l.startswith("#")}


# GPUs the open kernel modules (and the current driver) do not support: they get the 580xx driver
NOOPEN = _load()

# display classes: VGA, 3D (hybrid laptops) and other display controllers
_GPU = re.compile(r"\[03(?:00|02|80)\].*\[10de:([0-9a-fA-F]{4})\]")


def lspci() -> str:
    try:
        return subprocess.run(["lspci", "-nn"], capture_output=True, text=True).stdout
    except OSError:
        return ""


def nvidia(lspci_nn: str, noopen: set = NOOPEN) -> Optional[str]:
    """None without an NVIDIA GPU, "580xx" when one needs the legacy branch, else "open".
    Other vendors' GPUs are ignored: on a hybrid laptop the NVIDIA one decides."""
    ids = [m.group(1).lower() for l in lspci_nn.splitlines() if (m := _GPU.search(l))]
    if not ids:
        return None
    return "580xx" if any(i in noopen for i in ids) else "open"


def nvidia_packages(family: Optional[str], kernel: str) -> list:
    if family is None:
        return []
    suffix = "" if family == "open" else "-580xx"
    pkgs = [f"xorg-x11-drv-nvidia{suffix}", f"xorg-x11-drv-nvidia{suffix}-cuda"]
    return pkgs + [f"kernel-zeta-nvidia-{family}" if kernel == "zeta" else f"akmod-nvidia{suffix}"]
