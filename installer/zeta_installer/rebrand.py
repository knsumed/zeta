"""zeta-logo and zeta-name: change the logo size or the distro name on an installed system.

The installer copies this package to /usr/lib/zeta and records its choices in STATE; both
commands re-render the same files the installer wrote, with the same code.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import branding, logo
from .config import DEFAULTS

STATE = "/etc/zeta/branding.json"
KEYS = ("distro_name", "logo", "theme", "boot_theme", "kernel", "display_manager")
# size given to zeta-logo: logo variant
SIZES = {"small": "scythe-small", "medium": "scythe-medium", "large": "scythe-large", "none": "name"}
NAME_RE = r"[\w .-]{1,40}"
ISSUE_FILES = ("/etc/issue",)
NAME_USAGE = ("usage: zeta-name NEW NAME\n\nRenames the system: os-release, the logo, the console login,\n"
              "the GRUB menu and the boot splash.")


def state_json(cfg) -> str:
    state = {k: cfg[k] for k in KEYS}
    state["os_id"] = cfg.get("os_id") or branding.distro_id(cfg)
    state["desktops"] = cfg["desktops"] if "desktops" in cfg else [d for d in [cfg.get("desktop", "none")] if d != "none"]
    return json.dumps(state, indent=2) + "\n"


def _load(root: Path) -> dict:
    cfg = {k: DEFAULTS[k] for k in KEYS}
    try:
        cfg.update(json.loads((root / STATE.lstrip("/")).read_text()))
    except (OSError, ValueError):
        cfg["kernel"] = cfg["display_manager"] = ""   # unknown: not recorded before Zeta 0.2
    cfg.setdefault("os_id", branding.distro_id(cfg))
    return cfg


def _rpm_fedora() -> str:
    return subprocess.run(["rpm", "-E", "%fedora"], capture_output=True, text=True).stdout.strip()


def refresh_main(args=None, root=Path("/"), run=None, fedora=_rpm_fedora) -> int:
    """Put Zeta's identity back after dnf updated generic-release-common, which replaces
    /etc/os-release and /etc/issue with Generic ones. dnf runs this (zeta.actions)."""
    root = Path(root)
    _as_root("zeta", ["refresh"], root)
    cfg, rel = _load(root), fedora()
    osr = root / "etc/os-release"
    if osr.is_symlink():
        osr.unlink()                       # the package's link to /usr/lib/os-release: keep its file intact
    _write(root, "/etc/os-release", branding.os_release(cfg, rel))
    _write_logo(root, cfg)
    _write(root, "/etc/dnf/plugins/copr.vendor.conf", branding.copr_vendor_conf(rel))
    # boot entries made during the same transaction were titled from the Generic os-release
    entries = root / "boot/loader/entries"
    for e in sorted(entries.glob("*.conf")) if entries.is_dir() else []:
        lines = e.read_text().split("\n")
        m = re.fullmatch(r"title .*Generic.*\((\S+)\)", lines[0])
        if m:
            lines[0] = f"title {cfg['distro_name']} {rel} ({m.group(1)})"
            e.write_text("\n".join(lines))
    return 0


def _write(root: Path, path: str, content: str):
    p = root / path.lstrip("/")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)


def _exists(root: Path, path: str) -> bool:
    return (root / path.lstrip("/")).exists()


def _as_root(cmd: str, args: list, root: Path):
    """On the real system, run again through sudo when not root."""
    if root == Path("/") and os.geteuid() != 0:
        os.execvp("sudo", ["sudo", f"/usr/bin/{cmd}", *args])


def _write_logo(root: Path, cfg):
    _write(root, branding.LOGO_TXT, branding.logo_txt(cfg))
    for f in ISSUE_FILES:
        _write(root, f, branding.issue(cfg))
    _write(root, STATE, state_json(cfg))


def logo_main(args=None, root=Path("/"), run=None) -> int:
    args = sys.argv[1:] if args is None else args
    root = Path(root)
    cfg = _load(root)
    if not args or args[0] in ("-h", "--help"):
        print("usage: zeta-logo SIZE\n\nSizes (fastfetch and the console login):")
        for size, variant in SIZES.items():
            mark = "*" if cfg["logo"] == variant else " "
            print(f"  {mark} {size:<7} {logo.VARIANTS[variant]}")
        return 0
    if args[0] not in SIZES:
        print(f"zeta-logo: unknown size \"{args[0]}\" (small, medium, large, none)", file=sys.stderr)
        return 2
    _as_root("zeta-logo", args, root)
    cfg["logo"] = SIZES[args[0]]
    _write_logo(root, cfg)
    print(logo.render(cfg["logo"], cfg["distro_name"]))
    return 0


def _set_os_release(root: Path, name: str):
    p = root / "etc/os-release"
    text = p.read_text() if p.exists() else ""
    version = re.search(r"^VERSION_ID=\"?([^\"\n]*)", text, re.M)
    pretty = f"{name} {version.group(1)}" if version else name
    lines = [line for line in text.splitlines() if not line.startswith(("NAME=", "PRETTY_NAME="))]
    p.write_text("\n".join([f'NAME="{name}"', f'PRETTY_NAME="{pretty}"'] + lines) + "\n")


def name_main(args=None, root=Path("/"), run=None) -> int:
    args = sys.argv[1:] if args is None else args
    root = Path(root)
    run = run or (lambda cmd: subprocess.run(cmd).returncode)
    name = " ".join(args).strip()
    if args and args[0] in ("-h", "--help"):
        print(NAME_USAGE)
        return 0
    if not re.fullmatch(NAME_RE, name):
        if args:
            print(f"zeta-name: invalid name \"{name}\" (letters, digits, spaces, . - _; 40 at most)", file=sys.stderr)
        print(NAME_USAGE, file=sys.stderr)
        return 2
    _as_root("zeta-name", args, root)
    cfg = _load(root)
    cfg["distro_name"] = name
    _set_os_release(root, name)
    _write_logo(root, cfg)
    if _exists(root, branding.THEME_DIR + "/zeta.plymouth"):
        _write(root, branding.THEME_DIR + "/zeta.plymouth", branding.plymouth_theme(cfg))
    if _exists(root, branding.GRUB_THEME_DIR + "/theme.txt"):
        _write(root, branding.GRUB_THEME_DIR + "/theme.txt", branding.grub_theme(cfg))
    grub = root / "etc/default/grub"
    if grub.exists():
        lines = [line for line in grub.read_text().splitlines() if not line.startswith("GRUB_DISTRIBUTOR=")]
        grub.write_text("\n".join([f'GRUB_DISTRIBUTOR="{name}"'] + lines) + "\n")
        if run(["grub2-mkconfig", "-o", "/boot/grub2/grub.cfg"]) != 0:
            print("zeta-name: grub2-mkconfig failed, the boot menu keeps the old name", file=sys.stderr)
    print(f"The system is now called {name}.")
    return 0


ZETA_HELP = """\
usage: zeta COMMAND [ARGS]

Zeta's own commands. zeta COMMAND --help tells more about one.

  zeta update [-y]             Update packages, Flatpak apps and firmware, with a
                               Btrfs snapshot before and after.
  zeta desktop [list]          List the desktops, * for the installed ones.
  zeta desktop add NAME        Install a desktop (Zeta wallpaper and login screen).
  zeta desktop remove NAME     Remove it; without a desktop, boot to the console.
  zeta theme [dark|light]      White on black or black on white, everywhere.
  zeta kernel [list]           List the kernels, * for the one that boots.
  zeta kernel NAME [--force]   Install fedora, lts, cachyos or xanmod and boot it.
  zeta logo [SIZE]             Logo size for fastfetch and the console login:
                               small, medium, large, none (also zeta-logo).
  zeta name NAME               Rename the system (also zeta-name).
  zeta refresh                 Put Zeta's name and logo back after a system update
                               (dnf runs it by itself).
  zeta --version               Show the Zeta version.
  zeta --help                  Show this help.

Changes to the system ask for your password (sudo)."""


def zeta_main(args=None, root=Path("/"), run=None, fedora=_rpm_fedora, sh=None) -> int:
    from . import __version__
    args = sys.argv[1:] if args is None else args
    if not args or args[0] in ("-h", "--help", "help"):
        print(ZETA_HELP)
        return 0
    if args[0] in ("-V", "--version", "version"):
        print(f"Zeta {__version__}")
        return 0
    if args[0] == "refresh":
        return refresh_main(args[1:], root=root, run=run, fedora=fedora)
    from . import tools
    if args[0] in tools.COMMANDS:
        return tools.COMMANDS[args[0]](args[1:], root=root, sh=sh)
    commands = {"logo": logo_main, "name": name_main}
    if args[0] not in commands:
        print(f"zeta: unknown command \"{args[0]}\". See zeta --help.", file=sys.stderr)
        return 2
    return commands[args[0]](args[1:], root=root, run=run)


# the files the installer copies to /usr/lib/zeta/zeta_installer for these commands
FILES = ["__init__.py", "branding.py", "config.py", "install.py", "lists.py", "logo.py", "rebrand.py", "tools.py",
         "art/scythe-small.txt", "art/scythe-medium.txt", "art/scythe-large.txt",
         *[f"assets/{n}-{t}.png" for n in ("wallpaper", "login", "logo", "logo-small", "pixel") for t in ("dark", "light")]]
LIB = "/usr/lib/zeta"


def launcher(func: str) -> str:
    return (f"#!/usr/bin/python3\nimport sys\nsys.path.insert(0, \"{LIB}\")\n"
            f"from zeta_installer.rebrand import {func}\nsys.exit({func}())\n")
