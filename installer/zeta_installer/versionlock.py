"""Keep the NVIDIA and ZFS userspace at the versions kernel-zeta's modules were built for.

kernel/publish.sh writes versions.json next to the kernel repository's metadata. `zeta update`
reads it and holds the installed userspace at those versions with `dnf versionlock` (dnf5-plugins),
so a newer RPM Fusion driver never meets an older prebuilt module. Anything missing or unreadable
means "leave the lock as it is".
"""
import json
import subprocess
from fnmatch import fnmatchcase
from typing import Optional

URL = "https://knsumed.github.io/zeta/repo/kernel/fedora-{rel}-x86_64/versions.json"
PLUGIN = "dnf5-plugins"

_NVIDIA = ["xorg-x11-drv-nvidia", "xorg-x11-drv-nvidia-libs", "xorg-x11-drv-nvidia-cuda",
           "xorg-x11-drv-nvidia-cuda-libs", "xorg-x11-drv-nvidia-power", "xorg-x11-drv-nvidia-xorg-libs",
           "nvidia-settings", "nvidia-modprobe", "nvidia-persistenced"]
# RPM Fusion's 580xx branch has its own names, except nvidia-modprobe and nvidia-persistenced,
# which both branches share (they follow the current branch, so they are held under "nvidia").
_580XX = ["xorg-x11-drv-nvidia-580xx", "xorg-x11-drv-nvidia-580xx-libs", "xorg-x11-drv-nvidia-580xx-cuda",
          "xorg-x11-drv-nvidia-580xx-cuda-libs", "xorg-x11-drv-nvidia-580xx-power",
          "xorg-x11-drv-nvidia-580xx-xorg-libs", "nvidia-settings-580xx"]
LOCKED = {
    "nvidia": _NVIDIA,
    "nvidia-580xx": _580XX,
    "zfs": ["zfs", "libzfs*", "libzpool*", "libnvpair*", "libuutil*"],
}


def url(rel: str) -> str:
    return URL.format(rel=rel)


def parse(text: str) -> Optional[dict]:
    try:
        return lock_target(json.loads(text))
    except (ValueError, TypeError):
        return None


def lock_target(versions) -> Optional[dict]:
    """The "zeta" entry of versions.json, or None when it is missing or malformed."""
    if not isinstance(versions, dict):
        return None
    zeta = versions.get("zeta")
    if not isinstance(zeta, dict):
        return None
    clean = {k: v for k, v in zeta.items() if isinstance(v, str) and v and all(c not in v for c in " */\\'\"$;&|`")}
    return clean if any(k in LOCKED and k in clean for k in zeta) else None


def fetch(sh, rel: str) -> Optional[dict]:
    """versions.json from the Zeta kernel repository; None when unreachable or garbled."""
    code, out = sh.out(f"curl -fsS -m 20 {url(rel)}")
    return parse(out) if code == 0 else None


def fetch_url(rel: str) -> Optional[dict]:
    """The same, outside any shell wrapper (the installer plan)."""
    try:
        p = subprocess.run(["curl", "-fsS", "-m", "20", url(rel)], capture_output=True, text=True)
    except OSError:
        return None
    return parse(p.stdout) if p.returncode == 0 else None


def names(family: str, installed: set) -> list:
    """The installed packages of a family (its patterns matched against what is installed)."""
    found = {n for n in installed for p in LOCKED[family] if fnmatchcase(n, p)}
    return sorted(found)


def lock_commands(target: dict, installed: set) -> list:
    """Release the old holds, then hold each installed package of a family at its published version."""
    cmds = []
    for family in LOCKED:
        version = target.get(family)
        pkgs = names(family, installed)
        if not version or not pkgs:
            continue
        cmds += [f"dnf versionlock delete {p}" for p in pkgs]
        cmds += [f"dnf versionlock add '{p}-{version}-*'" for p in pkgs]
    return cmds


def install_commands(target: Optional[dict], nvidia: Optional[str], chroot: str) -> list:
    """For the install plan: hold the driver that was just installed (all names of its family)."""
    family = {"open": "nvidia", "580xx": "nvidia-580xx"}.get(nvidia or "")
    if not target or not family or family not in target:
        return []
    pkgs = [p for p in LOCKED[family] if "*" not in p]
    return [f"{chroot}dnf versionlock add '{p}-{target[family]}-*'" for p in pkgs]


def describe(target: dict, installed: set) -> str:
    held = [f"{label} {target[f]}" for f, label in (("nvidia", "NVIDIA"), ("nvidia-580xx", "NVIDIA 580xx"), ("zfs", "ZFS"))
            if target.get(f) and names(f, installed)]
    return ", ".join(held)
