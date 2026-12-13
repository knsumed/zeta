"""Which NVIDIA driver a machine needs, from the PCI devices in sysfs."""
from pathlib import Path
from typing import Optional

PCIIDS = Path(__file__).parent / "nvidia-noopen-pciids.txt"


def _load(path: Path = PCIIDS) -> set:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return set()
    return {l.strip().lower() for l in lines if l.strip() and not l.startswith("#")}


# GPUs the 580xx driver is for (NVIDIA's legacy branch 580.xx), and those the current driver and open modules support.
# Any other NVIDIA id (Kepler and older, or newer than these lists) keeps the open-source nouveau driver.
NOOPEN = _load()
OPEN = _load(PCIIDS.with_name("nvidia-open-pciids.txt"))

SYSFS = Path("/sys/bus/pci/devices")
# display classes: VGA, 3D (hybrid laptops) and other display controllers; the HDMI audio function is not one
_DISPLAY = ("0x0300", "0x0302", "0x0380")


def nvidia_ids(sysfs: Path = SYSFS):
    """Device ids of the NVIDIA GPUs, read from sysfs (no pciutils needed); None when the PCI bus cannot be read."""
    try:
        devs = sorted(sysfs.iterdir())
    except OSError:
        return None
    ids = []
    for d in devs:
        try:
            if (d / "class").read_text().strip()[:6] in _DISPLAY and (d / "vendor").read_text().strip() == "0x10de":
                ids.append((d / "device").read_text().strip()[2:].lower())
        except OSError:
            continue
    return ids


def nvidia(ids, noopen: set = NOOPEN, opened: set = OPEN) -> Optional[str]:
    """None without a GPU the drivers support, "580xx" when one needs the legacy branch, else "open".
    Other vendors' GPUs are not in ids: on a hybrid laptop the NVIDIA one decides."""
    ids = [i.lower() for i in ids or []]
    if any(i in noopen for i in ids):
        return "580xx"
    return "open" if any(i in opened for i in ids) else None


def nvidia_packages(family: Optional[str], kernel: str) -> list:
    if family is None:
        return []
    suffix = "" if family == "open" else "-580xx"
    pkgs = [f"xorg-x11-drv-nvidia{suffix}", f"xorg-x11-drv-nvidia{suffix}-cuda"]
    return pkgs + [f"kernel-zeta-nvidia-{family}" if kernel == "zeta" else f"akmod-nvidia{suffix}"]
