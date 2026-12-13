"""Keep the NVIDIA and ZFS userspace at the versions kernel-zeta's modules were built for.

kernel/publish.sh writes versions.json next to the kernel repository's metadata. `zeta hold`
turns it into dnf5 version locks (rewriting Zeta's own entries in /etc/dnf/versionlock.toml, marked
by a "zeta:" comment, and leaving the user's locks alone). dnf runs it before every command (see
HOLD_ACTION), `zeta update` and `zeta kernel` run it too, so a plain `dnf upgrade` cannot move the
driver past the prebuilt module. Anything missing or unreadable means "leave the locks as they are".
"""
import json
import os
import time
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Optional

from . import rebrand

URL = "https://knsumed.github.io/zeta/repo/kernel/fedora-{rel}-x86_64/versions.json"
LOCK_FILE = "/etc/dnf/versionlock.toml"
CACHE = "/var/cache/zeta/versions.json"
CHECKED = "/var/cache/zeta/versions.checked"
TTL = 300                     # seconds between looks at versions.json (dnf runs the hold every time)
MARK = "zeta:"
# Before dnf reads the locks (pre_base_setup), and only on the running system, not in an installroot.
HOLD_ACTION = "pre_base_setup:::enabled=host-only:/usr/bin/zeta hold\n"
HOLD_ACTION_FILE = "/etc/dnf/libdnf5-plugins/actions.d/zeta-hold.actions"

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
LABELS = {"nvidia": "NVIDIA", "nvidia-580xx": "NVIDIA 580xx", "zfs": "ZFS"}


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
    clean = {k: v for k, v in zeta.items()
             if isinstance(v, str) and v and all(c.isalnum() or c in "._+~^" for c in v)}   # goes into a file
    return clean if any(k in LOCKED for k in clean) else None


def names(family: str, installed) -> list:
    """The installed packages of a family (its patterns matched against what is installed)."""
    return sorted({n for n in installed for p in LOCKED[family] if fnmatchcase(n, p)})


def entries(target: dict, installed: dict) -> list:
    """(name, epoch, version) for each installed package of a family published in versions.json."""
    return [(n, installed[n], target[f]) for f in LOCKED if target.get(f) for n in names(f, installed)]


# --- /etc/dnf/versionlock.toml: Zeta's entries are the blocks with a "zeta:" comment ---------

def _blocks(text: str) -> tuple:
    head, blocks = [], []
    for line in text.splitlines(keepends=True):
        if line.startswith("[[packages]]"):
            blocks.append([])
        (blocks[-1] if blocks else head).append(line)
    return "".join(head), ["".join(b) for b in blocks]


def _owned(block: str) -> bool:
    return any(l.strip().startswith(f'comment = "{MARK}') for l in block.splitlines())


def render(items: list) -> str:
    # upper bound: nothing sorts between VERSION and VERSION.0 except its own releases
    return "".join(
        f'[[packages]]\nname = "{n}"\ncomment = "{MARK} held at the version kernel-zeta was built for"\n\n'
        f'[[packages.conditions]]\nkey = "evr"\ncomparator = ">="\nvalue = "{e}:{v}"\n\n'
        f'[[packages.conditions]]\nkey = "evr"\ncomparator = "<"\nvalue = "{e}:{v}.0"\n\n'
        for n, e, v in items)


def rewrite(text: str, items: list) -> str:
    head, blocks = _blocks(text)
    kept = "".join(b if b.endswith("\n\n") else b.rstrip("\n") + "\n\n" for b in blocks if not _owned(b))
    head = head or 'version = "1.0"\n'
    return head.rstrip("\n") + "\n\n" + kept + render(items)


def _apply(root: Path, items: list) -> bool:
    """Write Zeta's entries; True if the file now holds them. Never raises."""
    path = root / LOCK_FILE.lstrip("/")
    try:
        old = path.read_text() if path.exists() else ""
        if not items and not any(_owned(b) for b in _blocks(old)[1]):
            return True                                     # nothing of ours to remove
        new = rewrite(old, items)
        if new != old:
            tmp = path.with_name(path.name + ".zeta")
            tmp.write_text(new)
            os.replace(tmp, path)
        return True
    except OSError:
        return False


def release(root: Path) -> bool:
    """Drop every hold Zeta put; the user's own locks stay."""
    return _apply(Path(root), [])


# --- versions.json: fetched at most every TTL seconds, kept in the cache ----------------------

def _cached(root: Path) -> Optional[dict]:
    try:
        return parse((root / CACHE.lstrip("/")).read_text())
    except OSError:
        return None


def _target(root: Path, sh, force: bool, now: float) -> Optional[dict]:
    stamp = root / CHECKED.lstrip("/")
    try:
        fresh = not force and now - stamp.stat().st_mtime < TTL
    except OSError:
        fresh = False
    if not fresh:
        rel = sh.out("rpm -E %fedora")[1].strip()
        code, out = sh.out(f"curl -fsS -m 3 {url(rel)}") if rel.isdigit() else (1, "")
        fetched = parse(out) if code == 0 else None
        try:
            stamp.parent.mkdir(parents=True, exist_ok=True)
            if fetched:
                (root / CACHE.lstrip("/")).write_text(json.dumps({"zeta": fetched}))
            stamp.touch()
        except OSError:
            pass
        if fetched:
            return fetched
    return _cached(root)


def _installed(sh) -> dict:
    code, out = sh.out("rpm -qa --qf '%{NAME} %{EPOCH}\\n'")
    found = {}
    for line in out.splitlines() if code == 0 else []:
        name, _, epoch = line.partition(" ")
        found[name] = epoch if epoch.isdigit() else "0"
    return found


def hold(root, sh, force: bool = False, verbose: bool = False, now: Optional[float] = None) -> None:
    """With kernel-zeta as the kernel: hold the installed NVIDIA/ZFS userspace at its published
    versions. With another kernel: release Zeta's holds. Without versions.json the locks stay."""
    root = Path(root)
    if rebrand._load(root).get("kernel") != "zeta":
        release(root)
        return
    target = _target(root, sh, force, time.time() if now is None else now)
    if not target:
        if verbose:
            print("zeta: the versions kernel-zeta was built for are not available now; "
                  "the NVIDIA and ZFS holds stay as they are.")
        return
    items = entries(target, _installed(sh))
    if _apply(root, items) and verbose and items:
        have = {i[0] for i in items}
        held = ", ".join(f"{LABELS[f]} {target[f]}" for f in LOCKED if target.get(f) and names(f, have))
        print(f"Holding {held}: kernel-zeta's modules are built for exactly these versions, "
              "a newer driver would not load with them.")


def hold_main(args, root=Path("/"), sh=None) -> int:
    """zeta hold [--refresh]: quiet, fast and never failing, because dnf runs it before every command."""
    from .tools import Shell
    root = Path(root)
    try:
        if root == Path("/") and os.geteuid() != 0:
            return 0
        hold(root, sh or Shell(), force="--refresh" in args, verbose="--refresh" in args)
    except Exception:
        pass
    return 0
