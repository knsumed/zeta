#!/usr/bin/env python3
"""Follow CachyOS kernel releases in kernel-zeta.spec.

  bump.py SPEC [--tags-from-git URL | --tag TAG] [--branch latest|X.Y] [--kernel-changed]
  [--modules nvidia=X,nvidia-580xx=Y,zfs=Z,nvidia-580xx-kmodsrc=PATH]

Prints "changed VERSION-REL" after updating SPEC, or "unchanged". A newer CachyOS tag sets
the version macros and resets the Zeta build to 1; the same tag with a change to what goes into
the kernel (--kernel-changed, or a hash of the inputs that differs from the _zeta_inputs macro)
raises the Zeta build so dnf sees a newer package.
"""
import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

TAG = re.compile(r"cachyos-(\d+)\.(\d+)\.(\d+)-(\d+)")
CACHYOS_GIT = "https://github.com/CachyOS/linux.git"


def _key(tag: str):
    m = TAG.fullmatch(tag)
    return tuple(int(x) for x in m.groups()) if m else None


def newest_tag(tags: list, branch: str = "latest"):
    """The newest final release tag; branch "X.Y" keeps to that series."""
    found = [(k, t) for t in tags if (k := _key(t))]
    if branch != "latest":
        major, minor = (int(x) for x in branch.split("."))
        found = [(k, t) for k, t in found if k[:2] == (major, minor)]
    return max(found)[1] if found else None


def _macro(text: str, name: str) -> int:
    return int(re.search(rf"^%define {name} (\S+)$", text, re.M).group(1).split(".")[-1])


def _set(text: str, name: str, value) -> str:
    return re.sub(rf"^%define {name} \S+$", f"%define {name} {value}", text, count=1, flags=re.M)


def current(text: str):
    base = re.search(r"^%define _basekver (\d+)\.(\d+)$", text, re.M)
    return (int(base.group(1)), int(base.group(2)), _macro(text, "_stablekver"), _macro(text, "_cachyos_release"))


def bump(spec_text: str, tag, kernel_changed: bool) -> str:
    new = _key(tag) if tag else None
    if new and new > current(spec_text):
        major, minor, patch, rel = new
        out = _set(spec_text, "_basekver", f"{major}.{minor}")
        out = _set(out, "_stablekver", patch)
        out = _set(out, "_cachyos_release", rel)
        return _set(out, "_zeta_build", 1)
    if kernel_changed:
        return _set(spec_text, "_zeta_build", _macro(spec_text, "_zeta_build") + 1)
    return spec_text


MODULE_MACROS = {"nvidia": "_nv_ver", "nvidia-580xx": "_nv580_ver", "zfs": "_zfs_ver",
                 "nvidia-580xx-kmodsrc": "_nv580_kmodsrc"}


def set_modules(spec_text: str, versions: dict) -> str:
    """Set the userspace driver versions (keys nvidia, nvidia-580xx, zfs) and where RPM Fusion keeps
    the 580xx source RPM (key nvidia-580xx-kmodsrc). These macros stay in the inputs hash, so a
    new module version or source RPM raises the Zeta build."""
    out = spec_text
    for key, macro in MODULE_MACROS.items():
        if key in versions:
            out = _set(out, macro, versions[key])
    return out


VERSION_MACROS = re.compile(r"^%define (_basekver|_stablekver|_cachyos_release|_zeta_build|_zeta_inputs) .*\n?", re.M)


def inputs_hash(kernel_dir) -> str:
    """Hash of what goes into the kernel: the spec without its version macros, the config
    options, the patches and the boot logo. Scripts and docs are left out."""
    d = Path(kernel_dir)
    h = hashlib.sha256()
    h.update(VERSION_MACROS.sub("", (d / "kernel-zeta.spec").read_text()).encode())
    files = [d / "zeta.config", *sorted((d / "patches").glob("*")), *sorted((d / "logo").glob("*"))]
    for f in files:
        if f.is_file():
            h.update(f.relative_to(d).as_posix().encode() + b"\0" + f.read_bytes())
    return h.hexdigest()[:16]


def remote_tags(url: str) -> list:
    out = subprocess.run(["git", "ls-remote", "--tags", "--refs", url], check=True, capture_output=True, text=True).stdout
    return [line.rsplit("/", 1)[-1] for line in out.splitlines()]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("spec")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--tags-from-git", metavar="URL", nargs="?", const=CACHYOS_GIT)
    src.add_argument("--tag")
    p.add_argument("--branch", default="latest")
    p.add_argument("--kernel-changed", action="store_true")
    p.add_argument("--modules", metavar="nvidia=X,nvidia-580xx=Y,zfs=Z,nvidia-580xx-kmodsrc=PATH",
                   help="userspace driver versions (userspace-versions.sh)")
    a = p.parse_args(argv)
    spec = Path(a.spec)
    original = text = spec.read_text()
    if a.modules:
        text = set_modules(text, dict(kv.split("=", 1) for kv in a.modules.split(",")))
        spec.write_text(text)       # the inputs hash reads the spec from disk
    tag = a.tag if a.tag else newest_tag(remote_tags(a.tags_from_git), a.branch) if a.tags_from_git else None
    recorded = re.search(r"^%define _zeta_inputs (\S+)$", text, re.M)
    inputs = inputs_hash(spec.parent) if recorded else None
    out = bump(text, tag, a.kernel_changed or (recorded is not None and recorded.group(1) != inputs))
    if recorded:
        out = _set(out, "_zeta_inputs", inputs)
    if out == original:
        print("unchanged")
        return 0
    spec.write_text(out)
    major, minor, patch, rel = current(out)
    print(f"changed {major}.{minor}.{patch}-{rel}.{_macro(out, '_zeta_build')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
