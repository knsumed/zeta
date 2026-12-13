"""Keep the NVIDIA and ZFS userspace at the versions kernel-zeta's modules were built for.

kernel/publish.sh writes versions.json next to the kernel repository's metadata. `zeta hold`
turns it into dnf5 version locks (rewriting Zeta's own entries in /etc/dnf/versionlock.toml, marked
by a "zeta:" comment, and leaving the user's locks alone). dnf runs it before every command (see
HOLD_ACTION), `zeta update` and `zeta kernel` run it too, so a plain `dnf upgrade` cannot move the
driver past the prebuilt module. Anything missing or unreadable means "leave the locks as they are".
"""
import json
import os
import tempfile
import time
import tomllib
import subprocess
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


FAMILY = {"open": "nvidia", "580xx": "nvidia-580xx"}


def pin(pkgs: list, nvidia: Optional[str], target: Optional[dict]) -> list:
    """The driver packages at the version kernel-zeta's module was built for (name-version, as dnf
    takes it); the plain names when versions.json is not available."""
    family = FAMILY.get(nvidia or "")
    version = (target or {}).get(family or "")
    if not version:
        return list(pkgs)
    return [f"{p}-{version}" if p in LOCKED[family] else p for p in pkgs]


def repoquery(specs: list, prefix: str = "") -> str:
    """dnf command printing name-version of each spec the repositories have (one line each, nothing
    for a missing one; dnf exits 0 either way)."""
    return f"{prefix}dnf repoquery -q --available --qf '%{{name}}-%{{version}}\\n' {' '.join(specs)}"


def available(specs: list, out: str) -> bool:
    """From repoquery's output: every pinned name-version is there."""
    return set(specs) <= set(out.split())


def fetch_url(rel: str) -> Optional[dict]:
    """versions.json for the installer (no Shell around it); None when unreachable or garbled."""
    try:
        p = subprocess.run(["curl", "-fsS", "-m", "10", url(rel)], capture_output=True, text=True)
    except OSError:
        return None
    return parse(p.stdout) if p.returncode == 0 else None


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


def _foreign(text: str) -> list:
    """Everything in a lock file that is not Zeta's, parsed (raises ValueError if it is not TOML)."""
    data = tomllib.loads(text)
    packages = [p for p in data.get("packages", []) if not str(p.get("comment", "")).startswith(MARK)]
    return [{k: v for k, v in data.items() if k not in ("packages", "version")}, packages]


def _apply(root: Path, items: list) -> bool:
    """Write Zeta's entries; True if the file now holds them. Never raises, never writes a file
    that does not parse or that changes the user's own locks."""
    path = root / LOCK_FILE.lstrip("/")
    tmp = None
    try:
        old = path.read_text() if path.exists() else ""
        if not items and not any(_owned(b) for b in _blocks(old)[1]):
            return True                                     # nothing of ours to remove
        new = rewrite(old, items)
        if new == old:
            return True
        if _foreign(new) != _foreign(old):
            return False                                    # a layout we do not know: leave it alone
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        with os.fdopen(fd, "w") as f:
            f.write(new)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, path.stat().st_mode & 0o7777 if path.exists() else 0o644)
        os.replace(tmp, path)
        tmp = None
        return True
    except (OSError, ValueError):
        return False
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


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


def published(root, sh) -> Optional[dict]:
    """The published versions right now (cache refreshed), for installing the matching driver."""
    return _target(Path(root), sh, True, time.time())


def _installed(sh) -> Optional[dict]:
    """name -> epoch of every installed package; None when rpm failed (then nothing may change)."""
    code, out = sh.out("rpm -qa --qf '%{NAME} %{EPOCH}\\n'")
    if code != 0:
        return None
    found = {}
    for line in out.splitlines():
        name, _, epoch = line.partition(" ")
        found[name] = epoch if epoch.isdigit() else "0"
    return found


def _kernel(root: Path) -> Optional[str]:
    """The everyday kernel from the state; None unless the state parses and names one."""
    try:
        kernel = json.loads((root / rebrand.STATE.lstrip("/")).read_text()).get("kernel")
    except (OSError, ValueError, AttributeError):
        return None
    return kernel if isinstance(kernel, str) and kernel else None


def hold(root, sh, force: bool = False, verbose: bool = False, now: Optional[float] = None) -> None:
    """With kernel-zeta as the kernel: hold the installed NVIDIA/ZFS userspace at its published
    versions. With another kernel: release Zeta's holds. Without versions.json the locks stay."""
    root = Path(root)
    kernel = _kernel(root)
    if kernel is None:
        return                                              # state unreadable: change nothing
    if kernel != "zeta":
        release(root)
        return
    target = _target(root, sh, force, time.time() if now is None else now)
    if not target:
        if verbose:
            print("zeta: the versions kernel-zeta was built for are not available now; "
                  "the NVIDIA and ZFS holds stay as they are.")
        return
    installed = _installed(sh)
    if installed is None:
        return
    items = entries(target, installed)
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
    except BaseException:          # also Ctrl-C: dnf must never see a traceback from here
        pass
    return 0
