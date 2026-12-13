"""Turn the answers into an installation plan, and run it.

The plan is plain data (a list of steps holding shell commands and files to
write), so it can be shown in simulation mode and checked by the tests
without touching a disk.
"""
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from shlex import quote as q
from typing import Callable, Optional

from . import branding, gpu, kernel_repo, rebrand, versionlock
from .config import (DESKTOPS, DISPLAY_MANAGERS, GRAPHICAL_BASE, KERNELS, KEYMAPS, LANGUAGES, TIMEZONES, X11_BASE,
                     colors)

ROOT = "/mnt/zeta"
PKG = Path(__file__).parent
ASSETS = PKG / "assets"
RELEASEVER_FILE = "/etc/zeta/releasever"
# Desktop groups pull fedora-release-<edition> and fedora-logos, which conflict with the generic-release
# and generic-logos packages installed with the base system.
# The first-boot wizards (plasma-setup, gnome-initial-setup, initial-setup) would ask again for the
# account the installer has already made: KDE's even replaces the login screen until it is done.
KEEP_BRANDING = ("--exclude='fedora-release*' --exclude='fedora-logos*' "
                 "--exclude=plasma-setup --exclude=gnome-initial-setup --exclude='initial-setup*'")
CA_ANCHORS = "/etc/pki/ca-trust/source/anchors"
# On the live system: left by the install when RPM Fusion no longer has the driver version kernel-zeta's
# module is built for, so the last screen can say the driver comes later.
NVIDIA_LATER = "/tmp/zeta-nvidia-later"
# In the installed system: the driver was left for later on purpose (its family inside); only then does
# zeta update install it, and the note goes once it is in or the system leaves kernel-zeta.
NVIDIA_DEFERRED = "/var/lib/zeta/nvidia-deferred"
SYSCONFIG_KERNEL = "/etc/sysconfig/kernel"     # DEFAULTKERNEL: the kernel package whose updates stay the default


@dataclass
class Cmd:
    sh: str
    stdin: Optional[str] = None   # never logged (used for passwords)
    may_fail: bool = False


@dataclass
class Write:
    path: str
    content: str


@dataclass
class Copy:
    src: str
    dst: str


@dataclass
class Step:
    title: str
    actions: list = field(default_factory=list)


def host_releasever(default: str = "45") -> str:
    """Fedora release the live ISO was built from."""
    try:
        return Path(RELEASEVER_FILE).read_text().strip()
    except OSError:
        pass
    try:
        out = subprocess.run(["rpm", "-E", "%fedora"], capture_output=True, text=True).stdout.strip()
        if out.isdigit():
            return out
    except OSError:
        pass
    return default


def part(disk: str, n: int) -> str:
    return f"{disk}{'p' if disk[-1:].isdigit() else ''}{n}"


def layout(cfg) -> dict:
    """Which partition plays which role. boot is None with systemd-boot."""
    grub = cfg["bootloader"] == "grub"
    if cfg["partitioning"] == "manual":
        return {"efi": cfg["part_efi"], "boot": cfg["part_boot"] if grub else None, "root": cfg["part_root"]}
    d = cfg["disk"]
    if grub:
        return {"efi": part(d, 1), "boot": part(d, 2), "root": part(d, 3)}
    return {"efi": part(d, 1), "boot": None, "root": part(d, 2)}


def display_manager(cfg) -> str:
    dm = cfg["display_manager"]
    return DESKTOPS[cfg["desktop"]][2] if dm == "auto" else dm


def validate(cfg) -> list:
    errs = []
    if cfg["partitioning"] == "manual":
        lay = layout(cfg)
        for role, label in (("efi", "EFI"), ("root", "root"), ("boot", "/boot")):
            if role == "boot" and cfg["bootloader"] != "grub":
                continue
            if not re.fullmatch(r"/dev/[\w/-]+", lay[role] or ""):
                errs.append(f"No {label} partition chosen")
        used = [v for v in lay.values() if v]
        if len(set(used)) != len(used):
            errs.append("The same partition is chosen twice")
    elif not re.fullmatch(r"/dev/[\w/-]+", cfg["disk"]):
        errs.append("No target disk chosen")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", cfg["username"]):
        errs.append("Invalid user name (lowercase letters, digits, - and _)")
    elif cfg["username"] == "root":
        errs.append("The user cannot be called root")
    if not cfg["password"]:
        errs.append("No password set")
    elif "\n" in cfg["password"] or ":" in cfg["username"]:
        errs.append("Invalid password")
    if cfg["kernel"] == "zeta":
        if not kernel_repo.published():
            errs.append("The Zeta kernel is not published yet")
        elif cfg.get("cpu_v3") is False:
            errs.append("This CPU cannot run the Zeta kernel (needs x86-64-v3)")
        if cfg["bootloader"] != "grub":
            # grubby picks the boot entries; systemd-boot would leave it without a default
            errs.append("The Zeta kernel needs the GRUB bootloader")
    for key, known in (("language", LANGUAGES), ("keymap", KEYMAPS), ("timezone", TIMEZONES)):
        if cfg[key] not in known:
            errs.append(f"Unknown {key}: {cfg[key]}")
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]{0,62})", cfg["hostname"]):
        errs.append("Invalid hostname (letters, digits, hyphens)")
    if not re.fullmatch(r"[\w .-]{1,40}", cfg["distro_name"]):
        errs.append("Invalid distro name (letters, digits, spaces, 40 at most)")
    for p in cfg["extra_packages"].split():
        if not re.fullmatch(r"@?[A-Za-z0-9][A-Za-z0-9._+:-]*", p):
            errs.append(f"Invalid extra package: {p}")
    return errs


def packages(cfg, versions: Optional[dict] = None) -> list:
    """Everything installed with dnf inside the new system (never from the ISO)."""
    pkgs = list(KERNELS[cfg["kernel"]][1])
    if cfg["kernel"] == "zeta":
        # the Fedora kernel stays as a fallback in the boot menu; mokutil and grubby for the default
        # switch (only akmods pulls grubby in, and only under Secure Boot)
        pkgs += ["kernel", "mokutil", "grubby"] + (["akmods", "dkms"] if cfg.get("secure_boot") else [])
    label, de_pkgs, _, _, x11 = DESKTOPS[cfg["desktop"]]
    if de_pkgs:
        pkgs += de_pkgs + GRAPHICAL_BASE + (X11_BASE if x11 else [])
        pkgs += DISPLAY_MANAGERS[display_manager(cfg)][1]
    pkgs.append(f"glibc-langpack-{LANGUAGES[cfg['language']][1]}")
    if cfg["filesystem"] == "btrfs":
        pkgs.append("snapper")
    if cfg["swap"] == "zram":
        pkgs.append("zram-generator-defaults")
    if cfg["repos"] in ("both", "flatpak"):
        pkgs.append("flatpak")
    if cfg["boot_theme"] != "off":
        # Without the label plugin, plymouthd crashes as soon as it runs a script theme.
        pkgs += ["plymouth-plugin-script", "plymouth-plugin-label"]
    if cfg["repos"] in ("both", "rpmfusion"):
        nv = gpu.nvidia_packages(cfg.get("nvidia"), cfg["kernel"])
        # kernel-zeta's module is built for one driver version: install that one, not RPM Fusion's newest
        pkgs += versionlock.pin(nv, cfg.get("nvidia"), versions) if cfg["kernel"] == "zeta" else nv
    pkgs += cfg["extra_packages"].split()
    if akmod_mok(cfg):
        pkgs.append("mokutil")
    return list(dict.fromkeys(pkgs))


def akmod_mok(cfg) -> bool:
    """Under Secure Boot without the Zeta kernel: an akmod (akmod-nvidia) signs its module with the
    akmods key, which must be enrolled or lockdown refuses the module (with kernel-zeta, mok_request
    enrols it anyway)."""
    if not cfg.get("secure_boot") or cfg.get("kernel") == "zeta":
        return False
    nv = gpu.nvidia_packages(cfg.get("nvidia"), cfg.get("kernel", "")) if cfg.get("repos") in ("both", "rpmfusion") else []
    return any(p.startswith("akmod-") for p in nv + cfg.get("extra_packages", "").split())


def nvidia_pinned(cfg, versions: Optional[dict]) -> tuple:
    """(packages, pinned name-version specs) of the NVIDIA driver held at kernel-zeta's version;
    ([], []) when nothing is pinned (another kernel, no versions.json, no driver)."""
    if cfg["kernel"] != "zeta" or cfg["repos"] not in ("both", "rpmfusion"):
        return [], []
    nv = gpu.nvidia_packages(cfg.get("nvidia"), "zeta")
    pinned = versionlock.pin(nv, cfg.get("nvidia"), versions)
    specs = [p for p in pinned if p not in nv]
    return (pinned, specs) if specs else ([], [])


def nvidia_when_available(pkgs: list, specs: list, family: str, r: str = ROOT) -> Cmd:
    """Install the pinned driver only if RPM Fusion still has that exact version; never a newer one,
    which kernel-zeta's module would not load with. Otherwise the install goes on without it, and
    leaves NVIDIA_DEFERRED in the new system for zeta update."""
    msg = ("RPM Fusion no longer has the NVIDIA driver version the Zeta kernel's module is built for: "
           "no NVIDIA driver for now. zeta update installs it once Zeta's kernel modules catch up.")
    return Cmd(f"rm -f {NVIDIA_LATER}; "
               f"if [ \"$({versionlock.repoquery(specs, chroot(r))} | sort -u | wc -l)\" -eq {len(specs)} ]; "
               f"then {chroot(r)}dnf -y install {KEEP_BRANDING} {' '.join(pkgs)}; "
               f"else echo {q(msg)}; touch {NVIDIA_LATER}; "
               f"{chroot(r)}sh -c {q(f'mkdir -p {os.path.dirname(NVIDIA_DEFERRED)} && echo {family} > {NVIDIA_DEFERRED}')}; fi")


def nvidia_deferred() -> bool:
    """True when the install left the NVIDIA driver for later (see nvidia_when_available)."""
    return os.path.exists(NVIDIA_LATER)


def chroot(r: str) -> str:
    """Prefix that runs a command inside the system at r: arch-chroot during the install, nothing
    on the installed system itself (r == "")."""
    return f"arch-chroot {r} " if r else ""


def wallpaper(cfg, r: str = ROOT) -> list:
    """The Zeta wallpaper, both versions; the chosen colours are the default where the desktop allows it."""
    w, t = branding.WALLPAPER_DIR, cfg["theme"]
    acts = [Copy(str(ASSETS / "wallpaper-dark.png"), f"{r}{w}/zeta-dark.png"),
            Copy(str(ASSETS / "wallpaper-light.png"), f"{r}{w}/zeta-light.png"),
            Copy(str(ASSETS / f"wallpaper-{t}.png"), f"{r}{w}/zeta.png"),
            Copy(str(ASSETS / f"login-{t}.png"), f"{r}{w}/login.png")]
    acts += login_screen(cfg, r)
    if cfg["desktop"] == "kde":
        kp, lnf = f"{r}/usr/share/wallpapers/Zeta", f"{r}/usr/share/plasma/look-and-feel/{branding.KDE_LNF}"
        acts += [Copy(str(ASSETS / f"wallpaper-{t}.png"), f"{kp}/contents/images/3840x2160.png"),
                 Write(f"{kp}/metadata.json", branding.kde_wallpaper_metadata()),
                 Write(f"{lnf}/metadata.json", branding.kde_lnf_metadata()),
                 Write(f"{lnf}/contents/defaults", branding.kde_lnf_defaults(cfg)),
                 Write(f"{r}/etc/xdg/kdeglobals", f"[KDE]\nLookAndFeelPackage={branding.KDE_LNF}\n"),
                 # the lock screen shows the scythe, like the login screen
                 Write(f"{r}/etc/xdg/kscreenlockerrc", "[Greeter][Wallpaper][org.kde.image][General]\n"
                       f"Image=file://{w}/login.png\n")]
    if cfg["desktop"] == "gnome":
        acts += [Write(f"{r}/usr/share/glib-2.0/schemas/90_zeta.gschema.override", branding.gnome_background_override()),
                 Cmd(f"{chroot(r)}glib-compile-schemas /usr/share/glib-2.0/schemas")]
    return acts


def login_screen(cfg, r: str = ROOT) -> list:
    """The scythe on the login screen, for the login screens that take a picture from a file."""
    img = f"{branding.WALLPAPER_DIR}/login.png"
    dm = display_manager(cfg)
    if dm == "plasmalogin":
        # Plasma Login reads its wallpaper from plasmalogin.conf only (its conf.d is ignored in 6.8).
        conf = f"{r}/etc/plasmalogin.conf"
        return [Cmd(f"grep -qs '^Image=file://{img}$' {conf} || "
                    f"printf '\\n[Greeter][Wallpaper][org.kde.image][General]\\nImage=file://{img}\\n' >> {conf}")]
    if dm == "lightdm":
        return [Write(f"{r}/usr/share/lightdm/lightdm-gtk-greeter.conf.d/90-zeta.conf",
                      f"[greeter]\nbackground={img}\n")]
    return []


def boot_splash(cfg, r: str = ROOT) -> list:
    """The Plymouth theme files (the theme is selected once installed)."""
    if cfg["boot_theme"] == "off":
        return []
    t, d = cfg["theme"], f"{r}{branding.THEME_DIR}"
    return [Write(f"{d}/zeta.plymouth", branding.plymouth_theme(cfg)),
            Write(f"{d}/zeta.script", branding.plymouth_script(cfg)),
            Copy(str(ASSETS / f"logo-{t}.png"), f"{d}/logo.png"),
            Copy(str(ASSETS / f"pixel-{t}.png"), f"{d}/bar.png")]


def grub_menu_theme(cfg, r: str = ROOT) -> list:
    """The GRUB theme files: read at each boot, no grub2-mkconfig needed when they change."""
    if cfg["boot_theme"] == "off":
        return []
    t, g = cfg["theme"], f"{r}{branding.GRUB_THEME_DIR}"
    return [Write(f"{g}/theme.txt", branding.grub_theme(cfg)),
            Copy(str(ASSETS / f"logo-small-{t}.png"), f"{g}/logo.png"),
            Copy(str(ASSETS / f"pixel-{t}.png"), f"{g}/select_c.png"),
            Cmd(f"mkdir -p {r}/boot/grub2/fonts && cp {r}/usr/share/grub/unicode.pf2 {r}/boot/grub2/fonts/", may_fail=True)]


def coprs(cfg) -> list:
    return [c for c in (KERNELS[cfg["kernel"]][2], DESKTOPS[cfg["desktop"]][3]) if c and c != "zeta"]


def zeta_kernel_repo(r: str = ROOT) -> list:
    """The Zeta kernel repository and its keys (written before dnf installs the kernel)."""
    return [Write(f"{r}{kernel_repo.REPO_FILE}", kernel_repo.repo_file()),
            Copy(str(kernel_repo.gpg_key()), f"{r}{kernel_repo.GPG_KEY_PATH}"),
            Copy(str(kernel_repo.sb_cert()), f"{r}{kernel_repo.SB_CERT_PATH}")]


def mok_request(cfg, r: str = ROOT, zeta: bool = True) -> list:
    """Under Secure Boot: the Zeta key and the akmods and DKMS keys (NVIDIA, ZFS), enrolled in
    one request that the user confirms once in MokManager at the next boot.
    Without the Zeta kernel (zeta=False, for akmod-nvidia): the akmods key, and the DKMS key in the
    same request when DKMS is installed.
    The import runs inside the new system: kmodgenca's public_key.der is an absolute symlink."""
    hash_file = "/var/tmp/zeta-mok.hash"          # not /tmp: arch-chroot mounts a fresh one
    if zeta:
        keys = " ".join((kernel_repo.SB_CERT_PATH, kernel_repo.AKMODS_CERT, kernel_repo.DKMS_CERT))
        gen = [Cmd(f"{chroot(r)}kmodgenca -a"), Cmd(f"{chroot(r)}dkms generate_mok")]
        imp = Cmd(f"{chroot(r)}mokutil --import {keys} --hash-file {hash_file}")
    else:
        dk = kernel_repo.DKMS_CERT
        gen = [Cmd(f"{chroot(r)}kmodgenca -a"),
               Cmd(f"{chroot(r)}sh -c 'if command -v dkms >/dev/null; then dkms generate_mok; fi'")]
        imp = Cmd(f"{chroot(r)}sh -c 'mokutil --import {kernel_repo.AKMODS_CERT} $(test -e {dk} && echo {dk}) "
                  f"--hash-file {hash_file}'")
    return gen + [Cmd(f"mokutil --generate-hash={cfg['mok_password']} > {r}{hash_file}"),
                  imp,
                  Cmd(f"rm -f {r}{hash_file}")]


def plan(cfg, releasever: Optional[str] = None) -> list:
    rel = releasever or host_releasever()
    r = ROOT
    lay = layout(cfg)
    efi, boot, root = lay["efi"], lay["boot"], lay["root"]
    btrfs = cfg["filesystem"] == "btrfs"
    grub = cfg["bootloader"] == "grub"
    name = cfg["distro_name"]
    ch = f"arch-chroot {r}"
    steps = [Step("Network check", [
        Cmd("curl -sSf -m 20 -o /dev/null 'https://mirrors.fedoraproject.org/metalink?repo=fedora-" + rel + "&arch=x86_64'"),
    ])]

    # --- disk ---------------------------------------------------------------
    disk_actions = []
    if cfg["partitioning"] == "auto":
        d = q(cfg["disk"])
        if grub:
            table = f"sgdisk -n1:0:+600M -t1:ef00 -c1:EFI -n2:0:+1G -t2:8300 -c2:boot -n3:0:0 -t3:8300 -c3:{branding.distro_id(cfg)} {d}"
        else:
            table = f"sgdisk -n1:0:+2G -t1:ef00 -c1:EFI -n2:0:0 -t2:8300 -c2:{branding.distro_id(cfg)} {d}"
        disk_actions += [Cmd(f"wipefs -af {d}"), Cmd(f"sgdisk --zap-all {d}"), Cmd(table),
                         Cmd(f"partprobe {d}; udevadm settle"), Cmd(f"mkfs.vfat -F32 {q(efi)}")]
    else:
        # Manual mode keeps an existing EFI partition (dual boot) and only formats it if it is not FAT.
        disk_actions.append(Cmd(f"blkid -s TYPE -o value {q(efi)} | grep -qx vfat || mkfs.vfat -F32 {q(efi)}"))
    if boot:
        disk_actions.append(Cmd(f"mkfs.ext4 -F -L boot {q(boot)}"))
    disk_actions.append(Cmd(f"mkfs.btrfs -f -L {branding.distro_id(cfg)} {q(root)}" if btrfs
                            else f"mkfs.ext4 -F -L {branding.distro_id(cfg)} {q(root)}"))
    steps.append(Step("Partitioning and formatting", disk_actions))

    mount = [Cmd(f"mkdir -p {r}")]
    if btrfs:
        mount += [Cmd(f"mount {q(root)} {r}"), Cmd(f"btrfs subvolume create {r}/@"),
                  Cmd(f"btrfs subvolume create {r}/@home"), Cmd(f"umount {r}"),
                  Cmd(f"mount -o subvol=@,compress=zstd:1 {q(root)} {r}"), Cmd(f"mkdir -p {r}/home"),
                  Cmd(f"mount -o subvol=@home,compress=zstd:1 {q(root)} {r}/home")]
    else:
        mount.append(Cmd(f"mount {q(root)} {r}"))
    if boot:
        mount += [Cmd(f"mkdir -p {r}/boot"), Cmd(f"mount {q(boot)} {r}/boot")]
    mount += [Cmd(f"mkdir -p {r}/boot/efi"), Cmd(f"mount {q(efi)} {r}/boot/efi")]
    steps.append(Step("Mounting", mount))

    # --- base system --------------------------------------------------------
    base = ["@core", "dnf5-plugins", "NetworkManager", "sudo", "zsh", "fastfetch", "plymouth", "efibootmgr", "python3",
            "libdnf5-plugin-actions"]
    base += ["grub2-efi-x64", "grub2-tools", "grub2-common", "shim-x64"] if grub else ["systemd-boot", "sdubby"]
    if btrfs:
        base.append("btrfs-progs")
    dnf_root = f"dnf -y --installroot={r} --use-host-config --releasever={rel}"
    steps.append(Step("Base system (dnf)", [
        Cmd(f"{dnf_root} install {' '.join(base)}"),
        # Fedora's name and logos may not ship in a renamed distro: use the generic ones.
        Cmd(f"{dnf_root} swap fedora-release-common generic-release --allowerasing", may_fail=True),
        Cmd(f"{dnf_root} swap fedora-logos generic-logos --allowerasing", may_fail=True),
        # Behind a TLS-inspecting proxy the live system was given an extra CA: the new system
        # needs it too, or dnf fails as soon as it runs inside it.
        Cmd(f"a={CA_ANCHORS}; if ls $a/* >/dev/null 2>&1; then cp $a/* {r}$a/ && {ch} update-ca-trust; fi"),
    ]))

    # --- identity, before the kernel is installed so boot entries carry the right name ---
    subvol = " rootflags=subvol=@" if btrfs else ""
    brand = [
        Write(f"{r}/etc/os-release", branding.os_release(cfg, rel)),
        Write(f"{r}/etc/issue", branding.issue(cfg)),
        Write(f"{r}{branding.LOGO_TXT}", branding.logo_txt(cfg)),
        Write(f"{r}/etc/xdg/fastfetch/config.jsonc", branding.fastfetch(cfg)),
        # dnf copr enable, and the identity kept across generic-release updates: see branding
        Write(f"{r}/etc/dnf/plugins/copr.vendor.conf", branding.copr_vendor_conf(rel)),
        Write(f"{r}/etc/dnf/libdnf5-plugins/actions.d/zeta.actions", branding.DNF_ACTION),
        # before every dnf command: NVIDIA and ZFS userspace held at kernel-zeta's versions (zeta hold)
        Write(f"{r}{versionlock.HOLD_ACTION_FILE}", versionlock.HOLD_ACTION),
        # zeta and zeta-logo: look after the installed system with the installer's own code
        Write(f"{r}{rebrand.STATE}", rebrand.state_json(cfg)),
        *[Copy(str(PKG / f), f"{r}{rebrand.LIB}/zeta_installer/{f}") for f in rebrand.FILES],
        # the Zeta kernel's public keys, for zeta kernel zeta (once they are published)
        *[Copy(str(k), f"{r}{rebrand.LIB}/zeta_installer/keys/{k.name}")
          for k in (kernel_repo.sb_cert(), kernel_repo.gpg_key()) if kernel_repo.published()],
        Write(f"{r}/usr/bin/zeta-logo", rebrand.launcher("logo_main")),
        Write(f"{r}/usr/bin/zeta", rebrand.launcher("zeta_main")),
        Cmd(f"chmod 755 {r}/usr/bin/zeta-logo {r}/usr/bin/zeta"),
        Write(f"{r}/etc/skel/.config/fastfetch/config.jsonc", branding.fastfetch(cfg)),
        # zsh is the default shell. A ~/.zshrc also keeps zsh from opening its first-run wizard.
        Write(f"{r}/etc/skel/.zshrc", branding.ZSHRC),
        Write(f"{r}/root/.zshrc", branding.ZSHRC),
        Cmd(f"sed -i 's|^SHELL=.*|SHELL=/bin/zsh|' {r}/etc/default/useradd"),
        Write(f"{r}/etc/hostname", cfg["hostname"] + "\n"),
        Write(f"{r}/etc/locale.conf", f"LANG={cfg['language']}\n"),
        Write(f"{r}/etc/vconsole.conf", f"KEYMAP={cfg['keymap']}\n"),
        Write(f"{r}/etc/X11/xorg.conf.d/00-keyboard.conf", branding.x11_keyboard(cfg)),
        Write(f"{r}/etc/dracut.conf.d/zeta.conf", 'hostonly="no"\n'),
        Cmd(f"ln -sf ../usr/share/zoneinfo/{q(cfg['timezone'])} {r}/etc/localtime"),
        Cmd(f"systemd-machine-id-setup --root={r}"),
        Cmd(f"genfstab -U {r} | grep -v zram > {r}/etc/fstab"),
        Cmd(f"mkdir -p {r}/etc/kernel && echo \"root=UUID=$(blkid -s UUID -o value {q(root)}) ro{subvol} rhgb quiet\" > {r}/etc/kernel/cmdline"),
    ]
    brand += boot_splash(cfg, r)
    steps.append(Step(f"{name} identity", brand))

    # --- extra repositories -------------------------------------------------
    repo = []
    if cfg["repos"] in ("both", "rpmfusion"):
        url = "https://mirrors.rpmfusion.org/{0}/fedora/rpmfusion-{0}-release-" + rel + ".noarch.rpm"
        repo.append(Cmd(f"{ch} dnf -y install {url.format('free')} {url.format('nonfree')}"))
    for c in coprs(cfg):
        # The chroot is given explicitly because os-release no longer says ID=fedora.
        repo.append(Cmd(f"{ch} dnf -y copr enable {c} fedora-{rel}-x86_64"))
    if cfg["kernel"] == "zeta":
        repo += zeta_kernel_repo(r)
    if repo:
        steps.append(Step("Extra repositories", repo))

    # --- bootloader part 1, kernel, desktop ---------------------------------
    if grub:
        pre = [Write(f"{r}/etc/default/grub", branding.default_grub(cfg))]
    else:
        pre = [Write(f"{r}/etc/kernel/install.conf", "layout=bls\n"),
               Cmd(f"{ch} bootctl install --esp-path=/boot/efi")]
    steps.append(Step("Boot preparation", pre))
    versions = None
    if cfg["kernel"] == "zeta" and cfg.get("nvidia") and cfg["repos"] in ("both", "rpmfusion"):
        versions = versionlock.fetch_url(rel)        # None offline: the plain names, `zeta hold` takes over
    later, specs = nvidia_pinned(cfg, versions)
    main = [p for p in packages(cfg, versions) if p not in later]
    pkg_step = [Cmd(f"{ch} dnf -y install {KEEP_BRANDING} {' '.join(main)}")]
    if later:
        # the driver kernel-zeta's module is built for may have left RPM Fusion: the install goes on without it
        pkg_step.append(nvidia_when_available(later, specs, cfg["nvidia"], r))
    steps.append(Step("Kernel, desktop and packages (dnf)", pkg_step))

    # --- bootloader part 2 --------------------------------------------------
    post = []
    if cfg["boot_theme"] != "off":
        post.append(Cmd(f"{ch} plymouth-set-default-theme zeta"))
    if grub:
        post += grub_menu_theme(cfg, r)
        post += [
            Cmd(f"printf 'search --no-floppy --fs-uuid --set=dev %s\\nset prefix=($dev)/grub2\\nexport $prefix\\nconfigfile $prefix/grub.cfg\\n' "
                f"\"$(blkid -s UUID -o value {q(boot)})\" > {r}/boot/efi/EFI/fedora/grub.cfg"),
            Cmd(f"{ch} grub2-mkconfig -o /boot/grub2/grub.cfg"),
            # shim also registers itself on first boot, so a failure here is not fatal.
            Cmd(f"efibootmgr -c -d /dev/$(lsblk -no PKNAME {q(efi)}) -p $(cat /sys/class/block/$(basename {q(efi)})/partition) "
                f"-L {q(name)} -l '\\EFI\\fedora\\shimx64.efi'", may_fail=True),
        ]
    if cfg["kernel"] == "zeta" and cfg.get("secure_boot"):
        # Fedora's kernel boots until the Zeta key is enrolled; then zeta-kernel-default.service switches
        post.append(Cmd(f"{ch} sh -c 'grubby --set-default \"$(ls /boot/vmlinuz-*.fc* | grep -v zeta | sort -V | tail -1)\"'"))
    elif cfg["kernel"] == "zeta":
        # nothing to enrol: kernel-zeta, with its NVIDIA module, boots from the first boot on
        post += [Cmd(f"{ch} sh -c 'grubby --set-default \"$(ls /boot/vmlinuz-*.zeta.* | sort -V | tail -1)\"'"),
                 # kernel-zeta updates keep the default entry (as zeta kernel zeta does)
                 Write(f"{r}{SYSCONFIG_KERNEL}", "UPDATEDEFAULT=yes\nDEFAULTKERNEL=kernel-zeta-core\n")]
    post.append(Cmd(f"{ch} dracut --regenerate-all --force"))
    steps.append(Step("Bootloader", post))

    # --- accounts -----------------------------------------------------------
    user, mode = cfg["username"], cfg["root_mode"]
    groups = "" if mode == "root" else "-G wheel "
    acc = [Cmd(f"{ch} useradd -m -s /bin/zsh {groups}{q(user)}"),
           Cmd(f"{ch} usermod -s /bin/zsh root"),
           Cmd(f"{ch} chpasswd", stdin=f"{user}:{cfg['password']}\n")]
    acc.append(Cmd(f"{ch} passwd -l root") if mode == "sudo"
               else Cmd(f"{ch} chpasswd", stdin=f"root:{cfg['password']}\n"))
    steps.append(Step("Accounts", acc))

    # --- finishing touches --------------------------------------------------
    fin = []
    if cfg["swap"] == "file":
        fin.append(Cmd(f"btrfs filesystem mkswapfile --size 4g {r}/swapfile" if btrfs else
                       f"fallocate -l 4G {r}/swapfile && chmod 600 {r}/swapfile && mkswap {r}/swapfile"))
        fin.append(Cmd(f"echo '/swapfile none swap defaults 0 0' >> {r}/etc/fstab"))
    if cfg["swap"] != "zram":
        fin.append(Cmd(f"{ch} dnf -y remove zram-generator-defaults", may_fail=True))
    if btrfs:
        fin += [Cmd(f"{ch} snapper --no-dbus -c root create-config /", may_fail=True),
                Cmd(f"systemctl --root={r} enable snapper-timeline.timer snapper-cleanup.timer", may_fail=True)]
    if cfg["repos"] in ("both", "flatpak"):
        fin.append(Cmd(f"{ch} flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo", may_fail=True))
    fin.append(Cmd(f"systemctl --root={r} enable NetworkManager"))
    if cfg["kernel"] == "zeta":
        # Fedora's kernel boots until the Zeta key is enrolled; then this unit switches to kernel-zeta
        fin += [Write(f"{r}/etc/systemd/system/{kernel_repo.SERVICE}", kernel_repo.service()),
                Cmd(f"systemctl --root={r} enable {kernel_repo.SERVICE}")]
        if cfg.get("secure_boot"):
            fin += mok_request(cfg, r)
        else:
            fin.append(Write(f"{r}{kernel_repo.DONE_FLAG}", ""))      # already the default: nothing to activate
    elif akmod_mok(cfg):
        # akmod-nvidia signs its module with the akmods key: enrolled at the next boot, or no driver
        fin += mok_request(cfg, r, zeta=False)
    if cfg["desktop"] != "none":
        fin += wallpaper(cfg)
    dm = display_manager(cfg)
    if cfg["desktop"] != "none" and dm != "none":
        # --force: a desktop group may already have enabled its own login screen (KDE enables plasmalogin).
        fin += [Cmd(f"systemctl --root={r} enable --force {dm}"), Cmd(f"systemctl --root={r} set-default graphical.target")]
    # Files were written from outside the running system: let SELinux relabel on first boot.
    fin += [Cmd(f"touch {r}/.autorelabel"), Cmd("sync"), Cmd(f"umount -R {r}")]
    steps.append(Step("Finishing", fin))
    return steps


def _run_cmd(c: Cmd, log) -> int:
    p = subprocess.Popen(["bash", "-o", "pipefail", "-c", c.sh], stdin=subprocess.PIPE if c.stdin else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    if c.stdin:
        p.stdin.write(c.stdin)
        p.stdin.close()
    for line in p.stdout:
        log("    " + line.rstrip())
    return p.wait()


def apply(a, log, dry_run: bool = False, title: str = "", run_cmd=None):
    """Carry out one action. A failing command raises, unless it may fail."""
    if isinstance(a, Write):
        log(f"  write {a.path}")
        if not dry_run:
            p = Path(a.path)
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.is_symlink():      # /etc/os-release is a symlink into /usr/lib
                p.unlink()
            p.write_text(a.content)
    elif isinstance(a, Copy):
        log(f"  copy {os.path.basename(a.src)} -> {a.dst}")
        if not dry_run:
            Path(a.dst).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(a.src, a.dst)
    else:
        log(f"  $ {a.sh}")
        if not dry_run:
            code = (run_cmd or _run_cmd)(a, log)
            if code and a.may_fail:
                log(f"    (ignored: exit code {code})")
            elif code:
                raise RuntimeError(f"step \"{title}\": the command failed (exit code {code})")


def run(cfg, log: Callable[[str], None], progress: Callable[[int, int], None], dry_run: bool = True):
    """Execute the plan. In dry-run mode nothing is touched, the plan is only printed."""
    steps = plan(cfg)
    if not dry_run:
        Path(NVIDIA_LATER).unlink(missing_ok=True)        # from an earlier attempt in this live session
    total = sum(len(s.actions) for s in steps)
    done = 0
    for i, s in enumerate(steps, 1):
        log(f"[{i}/{len(steps)}] {s.title}")
        for a in s.actions:
            apply(a, log, dry_run, s.title)
            done += 1
            progress(done, total)
    log("")
    log("Dry run finished: nothing was changed." if dry_run else "Installation finished. Remove the USB stick, then reboot.")
