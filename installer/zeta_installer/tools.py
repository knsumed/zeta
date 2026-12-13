"""zeta update, zeta desktop, zeta theme and zeta kernel: look after an installed Zeta.

They reuse the installer's own code (install.wallpaper, boot_splash, ...) with the installed
system as the target, and record what they change in rebrand.STATE.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import branding, gpu, install, kernel_repo, rebrand, versionlock
from .config import DESKTOPS, DISPLAY_MANAGERS, GRAPHICAL_BASE, KERNELS, THEMES, X11_BASE

DM_LINK = "etc/systemd/system/display-manager.service"


class Shell:
    """Runs commands on the real system. Tests give a fake one."""

    def run(self, cmd: str) -> int:
        print(f"$ {cmd}", flush=True)
        return subprocess.run(["bash", "-o", "pipefail", "-c", cmd]).returncode

    def out(self, cmd: str) -> tuple:
        p = subprocess.run(["bash", "-o", "pipefail", "-c", cmd], capture_output=True, text=True)
        return p.returncode, p.stdout

    def has(self, prog: str) -> bool:
        return shutil.which(prog) is not None


def _r(root: Path) -> str:
    return "" if root == Path("/") else str(root)


def _err(cmd: str, msg: str) -> int:
    print(f"zeta {cmd}: {msg}", file=sys.stderr)
    return 2


def _save(root: Path, cfg):
    rebrand._write(root, rebrand.STATE, rebrand.state_json(cfg))


def _apply(acts, sh) -> int:
    """Carry out install actions on the installed system; the first failing command stops it."""
    for a in acts:
        if isinstance(a, install.Cmd):
            code = sh.run(a.sh)
            if code and not a.may_fail:
                return code
        else:
            install.apply(a, log=lambda line: None)
    return 0


# --- zeta update ----------------------------------------------------------------------

UPDATE_USAGE = """\
usage: zeta update [-y]

Updates everything: packages (dnf), Flatpak apps and firmware (fwupd).
On Btrfs, a snapper snapshot is taken before and after, so the update can be undone
with snapper undochange or by booting the snapshot.
  -y   do not ask before installing"""


def update_main(args, root=Path("/"), sh=None) -> int:
    root, sh = Path(root), sh or Shell()
    if args and args[0] in ("-h", "--help"):
        print(UPDATE_USAGE)
        return 0
    if any(a not in ("-y", "--yes") for a in args):
        print(UPDATE_USAGE, file=sys.stderr)
        return 2
    rebrand._as_root("zeta", ["update", *args], root)
    yes = " -y" if args else ""
    pre = None
    if (root / "etc/snapper/configs/root").exists():
        code, out = sh.out("snapper -c root create --type pre --cleanup-algorithm number "
                           "--print-number --description 'zeta update'")
        pre = out.strip() if code == 0 and out.strip().isdigit() else None
        print(f"Snapshot {pre} taken before the update." if pre else "zeta update: no snapshot (snapper failed)")
    versionlock.hold(root, sh, force=True, verbose=True)
    code = sh.run(f"dnf upgrade --refresh{yes}")
    failed = ["packages (dnf)"] if code else []
    if code == 0 and rebrand._load(root).get("kernel") == "zeta" and _nvidia_catch_up(root, sh, yes):
        failed.append("NVIDIA driver")
    if sh.has("flatpak") and sh.run(f"flatpak update{' -y --noninteractive' if yes else ''}"):
        failed.append("Flatpak apps")
    if sh.has("fwupdmgr"):
        sh.run("fwupdmgr refresh --force")
        if sh.run(f"fwupdmgr update{yes}") not in (0, 2):     # 2: nothing to update
            failed.append("firmware")
    if pre:
        sh.out(f"snapper -c root create --type post --pre-number {pre} --cleanup-algorithm number "
               "--description 'zeta update'")
        print(f"Snapshots {pre} (before) and {int(pre) + 1} (after): snapper status {pre}..{int(pre) + 1} "
              "lists what changed.")
    if failed:
        print(f"zeta update: these updates failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    if sh.out("dnf needs-restarting -r")[0] == 1:
        print("Restart to finish the update (a new kernel or system library is in use).")
    else:
        print("Everything is up to date.")
    return 0


# --- zeta desktop ---------------------------------------------------------------------

DESKTOP_USAGE = """\
usage: zeta desktop [list]
       zeta desktop add NAME [-y]
       zeta desktop remove NAME [-y]

Installs or removes a desktop with dnf, with Zeta's wallpaper and login screen.
The first desktop also gets a login screen and starts at boot; removing the last one
goes back to the console."""


def installed_desktops(root: Path, cfg) -> list:
    """From the state, or for systems installed before it was recorded, from what is on disk."""
    if "desktops" in cfg:
        return list(cfg["desktops"])
    found = []
    if (root / f"usr/share/plasma/look-and-feel/{branding.KDE_LNF}").exists():
        found.append("kde")
    if (root / "usr/share/glib-2.0/schemas/90_zeta.gschema.override").exists():
        found.append("gnome")
    return found


def _dm_enabled(root: Path) -> bool:
    return (root / DM_LINK).exists()       # False for a broken link: its login screen was removed


def _desktop_cfg(cfg, name, dm):
    return dict(cfg, desktop=name, display_manager=dm)


def desktop_main(args, root=Path("/"), sh=None) -> int:
    root, sh = Path(root), sh or Shell()
    cfg = rebrand._load(root)
    have = installed_desktops(root, cfg)
    words = [a for a in args if a not in ("-y", "--yes")]
    yes = " -y" if len(words) < len(args) else ""
    if not words or words[0] == "list":
        print("Desktops (* installed):")
        for key, (label, *_rest) in DESKTOPS.items():
            if key != "none":
                print(f"  {'*' if key in have else ' '} {key:<9} {label}")
        print("\nzeta desktop add NAME / zeta desktop remove NAME")
        return 0
    if words[0] in ("-h", "--help", "help"):
        print(DESKTOP_USAGE)
        return 0
    if words[0] not in ("add", "remove") or len(words) != 2:
        print(DESKTOP_USAGE, file=sys.stderr)
        return 2
    action, name = words
    if name not in DESKTOPS or name == "none":
        return _err("desktop", f"unknown desktop \"{name}\". zeta desktop list shows them.")
    rebrand._as_root("zeta", ["desktop", *args], root)
    if action == "add":
        return _add_desktop(root, sh, cfg, have, name, yes)
    if name not in have:
        return _err("desktop", f"{name} was not installed with zeta (zeta desktop list)")
    return _remove_desktop(root, sh, cfg, have, name, yes)


def _add_desktop(root, sh, cfg, have, name, yes) -> int:
    label, pkgs, dm, copr, x11 = DESKTOPS[name]
    first_dm = not _dm_enabled(root)
    if copr and sh.run(f"dnf -y copr enable {copr}"):
        return _err("desktop", f"could not enable the COPR {copr}")
    pkgs = pkgs + GRAPHICAL_BASE + (X11_BASE if x11 else []) + (DISPLAY_MANAGERS[dm][1] if first_dm else [])
    code = sh.run(f"dnf install{yes} {install.KEEP_BRANDING} {' '.join(pkgs)}")
    if code:
        return code
    dcfg = _desktop_cfg(cfg, name, dm if first_dm else "none")
    code = _apply(install.wallpaper(dcfg, _r(root)), sh)
    if first_dm:
        code = code or sh.run(f"systemctl enable --force {dm}") or sh.run("systemctl set-default graphical.target")
    if code:
        return code
    cfg["desktops"] = [*have, name] if name not in have else have
    _save(root, cfg)
    print(f"{label} is installed." + (f" It starts at the next boot (or now: sudo systemctl start {dm})."
                                      if first_dm else " Pick it on the login screen."))
    return 0


def _remove_desktop(root, sh, cfg, have, name, yes) -> int:
    label, pkgs, *_rest = DESKTOPS[name]
    left = [d for d in have if d != name]
    code = sh.run(f"dnf remove{yes} {' '.join(pkgs)}")
    if code:
        return code
    if not left:
        sh.run("systemctl disable display-manager.service")
        sh.run("systemctl set-default multi-user.target")
        msg = "The system starts in the console from the next boot."
    elif not _dm_enabled(root):
        # its login screen went with it: give the remaining desktop its own
        dm = DESKTOPS[left[0]][2]
        code = (sh.run(f"dnf install -y {' '.join(DISPLAY_MANAGERS[dm][1])}") or
                _apply(install.login_screen(_desktop_cfg(cfg, left[0], dm), _r(root)), sh) or
                sh.run(f"systemctl enable --force {dm}"))
        if code:
            return code
        msg = f"The login screen is now {DISPLAY_MANAGERS[dm][0]}."
    else:
        msg = ""
    cfg["desktops"] = left
    _save(root, cfg)
    print(f"{label} is removed. {msg}".strip())
    return 0


# --- zeta theme -----------------------------------------------------------------------

THEME_USAGE = """\
usage: zeta theme [dark|light]

Switches Zeta between white on black (dark) and black on white (light): wallpaper,
login and lock screens, boot splash, GRUB menu, and your own desktop session.
No argument shows the current theme."""


def theme_system(root: Path, sh, theme: str) -> int:
    """Every file the installer wrote in the theme's colours (needs root)."""
    cfg = rebrand._load(root)
    cfg["theme"] = theme
    r, acts = _r(root), []
    for d in installed_desktops(root, cfg):
        dm = cfg.get("display_manager", "auto")
        acts += install.wallpaper(dict(cfg, desktop=d, display_manager=dm if dm != "auto" else DESKTOPS[d][2]), r)
    if (root / branding.THEME_DIR.lstrip("/") / "zeta.plymouth").exists():
        acts += install.boot_splash(cfg, r) + [install.Cmd("plymouth-set-default-theme -R zeta", may_fail=True)]
    if (root / branding.GRUB_THEME_DIR.lstrip("/") / "theme.txt").exists():
        acts += install.grub_menu_theme(cfg, r)
    code = _apply(acts, sh)
    if code == 0:
        _save(root, cfg)
    return code


def theme_session(sh, theme: str):
    """The running desktop session of the user who asked (not root)."""
    if sh.has("plasma-apply-lookandfeel"):
        sh.run(f"plasma-apply-lookandfeel -a {branding.KDE_LNF}")
        sh.run(f"plasma-apply-wallpaperimage {branding.WALLPAPER_DIR}/zeta.png")
    if sh.has("gsettings"):
        scheme = "prefer-dark" if theme == "dark" else "default"
        sh.run(f"gsettings set org.gnome.desktop.interface color-scheme {scheme}")


def theme_main(args, root=Path("/"), sh=None) -> int:
    root, sh = Path(root), sh or Shell()
    cfg = rebrand._load(root)
    if not args or args[0] in ("-h", "--help", "list"):
        print(THEME_USAGE + "\n")
        for key, (label, *_c) in THEMES.items():
            print(f"  {'*' if cfg['theme'] == key else ' '} {key:<6} {label}")
        return 0
    system = args[0] == "--system"
    theme = args[1] if system and len(args) > 1 else args[0]
    if theme not in THEMES:
        return _err("theme", f"unknown theme \"{theme}\" (dark or light)")
    if system or os.geteuid() == 0 or root != Path("/"):
        code = theme_system(root, sh, theme)
        if code == 0 and not system:
            if root == Path("/"):
                # as root, the desktop settings would land in root's own account
                print("Your open desktop session keeps its colours: run zeta theme without sudo to change it too.")
            else:
                theme_session(sh, theme)
    else:
        # the files as root, then the session as the user who asked
        code = sh.run(f"sudo /usr/bin/zeta theme --system {theme}")
        if code == 0:
            theme_session(sh, theme)
    if code == 0 and not system:
        print(f"Theme: {THEMES[theme][0]}. The boot splash and GRUB change at the next boot.")
    return code


# --- zeta kernel ----------------------------------------------------------------------

KERNEL_USAGE = """\
usage: zeta kernel [list]
       zeta kernel NAME [-y] [--force]

Installs a kernel and boots it by default. The current kernel stays installed: pick it
in the boot menu if the new one does not start.
  zeta     the CachyOS kernel built and signed for Zeta (x86-64-v3 CPUs). Under Secure Boot,
           its key is enrolled first: confirm it in MokManager at the next restart.
COPR kernels (lts, cachyos, xanmod) are not signed for Secure Boot; --force installs one
anyway."""


def _family(pkg_name: str) -> str:
    """kernel-cachyos-core -> kernel-cachyos"""
    return re.sub(r"-(core|modules.*|devel.*)$", "", pkg_name)


def current_kernel(sh) -> str:
    code, out = sh.out("grubby --default-kernel")
    m = re.search(r"vmlinuz-(\S+)", out) if code == 0 else None
    if not m:
        return ""
    code, name = sh.out(f"rpm -qf --qf '%{{NAME}}' /lib/modules/{m.group(1)}/vmlinuz")
    fam = _family(name.strip()) if code == 0 else ""
    return next((k for k, (_l, pkgs, _c) in KERNELS.items() if pkgs[0] == fam), "")


def _new_kver(root: Path, sh, pkgs) -> str:
    """The newest kernel version the packages put in /boot."""
    names = " ".join(f"{p} {p}-core" for p in pkgs)
    _code, out = sh.out(f"rpm -ql {names} 2>/dev/null")
    kvers = set(re.findall(r"^/lib/modules/([^/\s]+)/vmlinuz$", out, re.M))
    boot = [(root / f"boot/vmlinuz-{k}", k) for k in kvers]
    boot = [(p.stat().st_mtime, k) for p, k in boot if p.exists()]
    return max(boot)[1] if boot else ""


def kernel_main(args, root=Path("/"), sh=None) -> int:
    root, sh = Path(root), sh or Shell()
    words = [a for a in args if not a.startswith("-")]
    flags = [a for a in args if a.startswith("-")]
    if any(f not in ("-y", "--yes", "--force", "-h", "--help", "--activate") for f in flags):
        print(KERNEL_USAGE, file=sys.stderr)
        return 2
    if "-h" in flags or "--help" in flags:
        print(KERNEL_USAGE)
        return 0
    if "--activate" in flags:
        return activate(root, sh)
    if not words or words[0] == "list":
        cur = current_kernel(sh)
        print("Kernels (* boots by default):")
        for key, (label, *_rest) in KERNELS.items():
            print(f"  {'*' if key == cur else ' '} {key:<8} {label}")
        return 0
    name = words[0]
    if name not in KERNELS or len(words) > 1:
        return _err("kernel", f"unknown kernel \"{' '.join(words)}\". zeta kernel list shows them.")
    rebrand._as_root("zeta", ["kernel", *args], root)
    label, pkgs, source = KERNELS[name]
    yes = " -y" if {"-y", "--yes"} & set(flags) else ""
    if source == "zeta":
        return _zeta_kernel(root, sh, yes)
    copr = source
    if copr and "--force" not in flags and "enabled" in sh.out("mokutil --sb-state")[1]:
        print(f"zeta kernel: Secure Boot is on and {label.split(' (')[0]} is not signed for it: it would not boot.\n"
              "Turn Secure Boot off in the firmware settings first, or add --force.", file=sys.stderr)
        return 1
    if copr and sh.run(f"dnf -y copr enable {copr}"):
        return _err("kernel", f"could not enable the COPR {copr}")
    nv = _nvidia_packages(root, name, sh)
    # Not kernel-zeta any more: its holds go before dnf runs, or the newest akmod-nvidia cannot be
    # resolved against a driver held at kernel-zeta's version. The state names the new kernel first,
    # so the `zeta hold` dnf runs before the transaction keeps them released.
    cfg = rebrand._load(root)
    before = cfg.get("kernel")
    cfg["kernel"] = name
    _save(root, cfg)
    versionlock.release(root)
    code = 1
    try:
        code = sh.run(f"dnf install{yes}{' --allowerasing' if nv else ''} {' '.join(pkgs + nv)}")
        pw = None
        if code == 0 and any(p.startswith("akmod-") for p in pkgs + nv) and _secure_boot(sh):
            # the akmod signs its module with the akmods key: not enrolled, lockdown refuses it
            code, pw = _akmods_key_request(sh)
        if code == 0:
            code = _boot_by_default(root, sh, name)
        if code == 0 and pw:
            print(MOK_STEPS.format(what="the key that signs the NVIDIA driver (akmods)", pw=pw) +
                  "The NVIDIA driver loads once the key is enrolled.")
        if code == 0 and nv:
            _drop_other_module(sh, yes, name)      # only once the new kernel is the default
        if code == 0:
            _nvidia_installed(root)                # kernel-zeta's deferred driver: no longer wanted
    finally:
        if code:
            # back as it was: the previous kernel, and its holds if it was kernel-zeta
            cfg = rebrand._load(root)
            cfg["kernel"] = before
            _save(root, cfg)
            versionlock.hold(root, sh, force=True, verbose=True)
    return code


MOK_STEPS = ("Secure Boot needs {what} first: restart, and on the blue\n"
             "MokManager screen choose Enroll MOK, Continue, Yes, then type this password: {pw}\n")


def _akmods_key_request(sh) -> tuple:
    """(exit code, MOK password) after queueing the akmods key (and DKMS's) for enrolment, as the
    installer does; (0, None) when it is enrolled already. A request already waiting is replaced:
    mokutil skips keys it already has and would keep the earlier password."""
    test = sh.out(f"mokutil --test-key {kernel_repo.AKMODS_CERT}")[1]
    if "already enrolled" in test:
        return 0, None
    pw = kernel_repo.mok_password()
    acts = install.mok_request({"mok_password": pw}, "", zeta=False)
    if "enrollment request" in test:
        acts = [install.Cmd("mokutil --revoke-import", may_fail=True)] + acts
    return _apply(acts, sh), pw


def _nvidia_packages(root, kernel, sh) -> list:
    """The NVIDIA driver and module for this kernel; nothing without a GPU they support, without
    RPM Fusion, or when RPM Fusion no longer has the driver version kernel-zeta's module is built for."""
    ids = gpu.nvidia_ids(root / gpu.SYSFS.relative_to("/"))
    if ids is None:
        print("zeta kernel: could not read the PCI devices, the NVIDIA driver was not checked.", file=sys.stderr)
    family = gpu.nvidia(ids)
    pkgs = gpu.nvidia_packages(family, kernel)
    if pkgs and sh.out("rpm -q rpmfusion-nonfree-release")[0] != 0:
        print("zeta: RPM Fusion is not enabled, so the NVIDIA driver is not installed (nouveau stays). "
              f"Enable RPM Fusion, then run zeta kernel {kernel} again.")
        return []
    if kernel == "zeta" and family:
        pinned = versionlock.pin(pkgs, family, versionlock.published(root, sh))
        specs = [p for p in pinned if p not in pkgs]
        if specs:
            code, out = sh.out(versionlock.repoquery(specs))
            if code or not versionlock.available(specs, out):
                version = specs[0].rsplit("-", 1)[1]
                print(f"zeta: RPM Fusion no longer has NVIDIA driver {version}, the version the Zeta kernel's module "
                      "is built for: no NVIDIA driver for now. zeta update installs it once Zeta's kernel modules "
                      "catch up.")
                rebrand._write(root, install.NVIDIA_DEFERRED, family + "\n")
                return []
        pkgs = pinned
    return pkgs


def _nvidia_catch_up(root, sh, yes) -> int:
    """On kernel-zeta, a driver the install or zeta kernel zeta left for later because RPM Fusion
    did not have the version its module is built for (NVIDIA_DEFERRED): install it once it is there.
    Nothing else: a driver the user removed, or RPM Fusion enabled later, is left alone."""
    marker = root / install.NVIDIA_DEFERRED.lstrip("/")
    if not marker.exists():
        return 0
    family = marker.read_text().strip()
    if family not in ("open", "580xx") or sh.out(f"rpm -q kernel-zeta-nvidia-{family}")[0] == 0:
        _nvidia_installed(root)
        return 0
    nv = _nvidia_packages(root, "zeta", sh)
    if not nv:
        return 0
    code = sh.run(f"dnf install{yes} --allowerasing {' '.join(nv)}")
    if code == 0:
        _nvidia_installed(root)
        _drop_other_module(sh, yes, "zeta")
        versionlock.hold(root, sh, force=True)
    return code


def _nvidia_installed(root):
    """The deferred driver is in (or no longer wanted): zeta update stops looking for it."""
    (root / install.NVIDIA_DEFERRED.lstrip("/")).unlink(missing_ok=True)


def _drop_other_module(sh, yes, kernel):
    """Once the new module is in, remove the other kernel's family (they conflict)."""
    other = ["akmod-nvidia", "akmod-nvidia-580xx"] if kernel == "zeta" else \
        ["kernel-zeta-nvidia-open", "kernel-zeta-nvidia-580xx"]
    old = [p for p in other if sh.out(f"rpm -q {p}")[0] == 0]
    if old:
        sh.run(f"dnf remove{yes} {' '.join(old)}")


def _boot_by_default(root, sh, name) -> int:
    label, pkgs, _source = KERNELS[name]
    kver = _new_kver(root, sh, pkgs)
    if not kver:
        return _err("kernel", f"{pkgs[0]} is installed but no kernel of it was found in /boot")
    core = f"{pkgs[0]}-core"
    package = core if sh.out(f"rpm -q {core}")[0] == 0 else pkgs[0]
    # only akmods pulls grubby in: a system installed without Secure Boot may not have it
    if not sh.has("grubby") and sh.run("dnf install -y grubby"):
        return _err("kernel", "could not install grubby, which sets the default boot entry")
    if sh.run(f"grubby --set-default /boot/vmlinuz-{kver}"):
        return _err("kernel", "could not make it the default boot entry")
    _default_kernel_package(root, package)
    cfg = rebrand._load(root)
    cfg["kernel"] = name
    _save(root, cfg)
    print(f"{label.split(' (')[0]} {kver} boots by default from the next restart. "
          "The previous kernel is still in the boot menu.")
    return 0


SYSCONFIG_KERNEL = install.SYSCONFIG_KERNEL


def _default_kernel_package(root, package):
    """Kernel updates of this package keep the default entry; others are added below it."""
    path = root / SYSCONFIG_KERNEL.lstrip("/")
    lines = path.read_text().splitlines() if path.exists() else ["UPDATEDEFAULT=yes"]
    lines = [l for l in lines if not l.startswith("DEFAULTKERNEL=")] + [f"DEFAULTKERNEL={package}"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def _secure_boot(sh) -> bool:
    return kernel_repo.secure_boot_on(sh.out("mokutil --sb-state")[1])


def _zeta_key_enrolled(sh) -> bool:
    return "already enrolled" in sh.out(f"mokutil --test-key {kernel_repo.SB_CERT_PATH}")[1]


def _zeta_kernel(root, sh, yes) -> int:
    if not kernel_repo.published():
        print("zeta kernel: the Zeta kernel is not published yet.", file=sys.stderr)
        return 1
    if not kernel_repo.x86_64_v3(sh.out(f"{kernel_repo.LDSO} --help")[1]):
        print("zeta kernel: this CPU cannot run the Zeta kernel (it needs x86-64-v3: AVX2, 2013 or later).",
              file=sys.stderr)
        return 1
    if not (root / "etc/default/grub").exists():
        print("zeta kernel: the Zeta kernel needs the GRUB bootloader.", file=sys.stderr)
        return 1
    r = _r(root)
    code = _apply(install.zeta_kernel_repo(r), sh)
    nv = _nvidia_packages(root, "zeta", sh)          # decided before any key is queued for enrolment
    waiting = _secure_boot(sh) and not _zeta_key_enrolled(sh)
    if waiting:
        # the akmods and DKMS keys go in the same request, so NVIDIA and ZFS load once it is confirmed
        pw = kernel_repo.mok_password()
        code = code or sh.run(f"dnf install{yes} akmods dkms") or \
            _apply(install.mok_request({"mok_password": pw}, ""), sh)
    code = code or sh.run(f"dnf install{yes}{' --allowerasing' if nv else ''} {' '.join(KERNELS['zeta'][1] + nv)}")
    if code:
        return code
    if nv:
        _nvidia_installed(root)
        _drop_other_module(sh, yes, "zeta")
    if not waiting:
        code = _boot_by_default(root, sh, "zeta")
        if code == 0:
            versionlock.hold(root, sh, force=True, verbose=True)
        return code
    # the Fedora kernel keeps booting until the key is enrolled; then the unit switches
    rebrand._write(root, f"/etc/systemd/system/{kernel_repo.SERVICE}", kernel_repo.service())
    flag = root / kernel_repo.DONE_FLAG.lstrip("/")
    if flag.exists():
        flag.unlink()
    sh.run(f"systemctl enable {kernel_repo.SERVICE}")
    cfg = rebrand._load(root)
    cfg["kernel"] = "zeta"          # its modules are in: the driver is held at their version from now on
    _save(root, cfg)
    versionlock.hold(root, sh, force=True, verbose=True)
    print("The Zeta kernel is installed. " + MOK_STEPS.format(what="its key", pw=pw) +
          "The Zeta kernel boots by default from the restart after that.")
    return 0


def activate(root: Path, sh) -> int:
    """Run at boot by zeta-kernel-default.service: make kernel-zeta the default once it can boot."""
    flag = root / kernel_repo.DONE_FLAG.lstrip("/")
    if flag.exists() or sh.out("rpm -q kernel-zeta-core")[0] != 0:
        return 0
    if _secure_boot(sh) and not _zeta_key_enrolled(sh):
        print("zeta kernel: the Zeta key is not enrolled yet; the Fedora kernel stays the default.")
        return 0
    code = _boot_by_default(root, sh, "zeta")
    if code == 0:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.touch()
    return code


COMMANDS = {"hold": versionlock.hold_main, "update": update_main, "desktop": desktop_main, "theme": theme_main, "kernel": kernel_main}
