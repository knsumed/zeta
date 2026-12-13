"""zeta update, desktop, theme and kernel, run against a fake installed system and a fake shell."""
import json

import pytest

from zeta_installer import branding, install, rebrand, tools
from zeta_installer.config import DEFAULTS


class FakeShell:
    def __init__(self, out=None, codes=None, progs=()):
        self.ran, self.outs, self.codes, self.progs = [], out or {}, codes or {}, set(progs)

    def _code(self, cmd):
        return next((c for k, c in self.codes.items() if cmd.startswith(k)), 0)

    def run(self, cmd):
        self.ran.append(cmd)
        return self._code(cmd)

    def out(self, cmd):
        self.ran.append(cmd)
        return self._code(cmd), next((o for k, o in self.outs.items() if cmd.startswith(k)), "")

    def has(self, prog):
        return prog in self.progs


def make_system(tmp_path, **over):
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x", **over)
    for step in install.plan(cfg, "45"):
        for a in step.actions:
            if isinstance(a, (install.Write, install.Copy)) and (a.path if isinstance(a, install.Write) else a.dst).startswith(install.ROOT):
                dst = tmp_path / (a.path if isinstance(a, install.Write) else a.dst)[len(install.ROOT) + 1:]
                dst.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(a, install.Write):
                    dst.write_text(a.content)
                else:
                    dst.write_bytes(open(a.src, "rb").read())
    if cfg["desktop"] != "none":
        dm = tmp_path / tools.DM_LINK
        dm.parent.mkdir(parents=True, exist_ok=True)
        dm.write_text("[Unit]\n")
    return tmp_path


def state(root):
    return json.loads((root / rebrand.STATE.lstrip("/")).read_text())


# --- zeta update ----------------------------------------------------------------------

def test_update_snapshots_around_dnf_flatpak_and_firmware(tmp_path):
    root = make_system(tmp_path)
    (root / "etc/snapper/configs").mkdir(parents=True)
    (root / "etc/snapper/configs/root").write_text("")
    sh = FakeShell(out={"snapper -c root create --type pre": "41\n"}, codes={"fwupdmgr update": 2},
                   progs={"flatpak", "fwupdmgr"})
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    order = [c.split()[0] for c in sh.ran]
    assert order == ["snapper", "dnf", "flatpak", "fwupdmgr", "fwupdmgr", "snapper", "dnf"]
    assert sh.ran[1] == "dnf upgrade --refresh -y"
    assert "--type post --pre-number 41" in sh.ran[5]


def test_update_without_btrfs_or_extras_just_runs_dnf_and_asks(tmp_path, capsys):
    root = make_system(tmp_path, filesystem="ext4")
    sh = FakeShell(codes={"dnf needs-restarting": 1})
    assert tools.update_main([], root=root, sh=sh) == 0
    assert sh.ran == ["dnf upgrade --refresh", "dnf needs-restarting -r"]
    assert "Restart" in capsys.readouterr().out


def test_update_reports_a_failure(tmp_path):
    root = make_system(tmp_path)
    assert tools.update_main([], root=root, sh=FakeShell(codes={"dnf upgrade": 1})) == 1
    assert tools.update_main(["--bogus"], root=root, sh=FakeShell()) == 2


# --- zeta desktop ---------------------------------------------------------------------

def test_desktop_list_marks_the_installed_one(tmp_path, capsys):
    root = make_system(tmp_path, desktop="kde")
    assert tools.desktop_main([], root=root, sh=FakeShell()) == 0
    out = capsys.readouterr().out
    assert "* kde" in out and "  gnome" in out and "none" not in out


def test_first_desktop_on_a_console_system_gets_a_login_screen(tmp_path):
    root = make_system(tmp_path)
    sh = FakeShell()
    assert tools.desktop_main(["add", "kde", "-y"], root=root, sh=sh) == 0
    dnf = sh.ran[0]
    assert dnf.startswith("dnf install -y ") and "@kde-desktop" in dnf and "plasma-login-manager" in dnf
    assert "--exclude='fedora-release*'" in dnf and "@fonts" in dnf
    assert "systemctl enable --force plasmalogin" in sh.ran
    assert "systemctl set-default graphical.target" in sh.ran
    assert (root / f"usr/share/plasma/look-and-feel/{branding.KDE_LNF}/contents/defaults").exists()
    assert (root / "usr/share/backgrounds/zeta/zeta.png").exists()
    assert (root / "etc/xdg/kscreenlockerrc").exists()
    assert state(root)["desktops"] == ["kde"]


def test_second_desktop_keeps_the_login_screen_and_enables_its_copr(tmp_path):
    root = make_system(tmp_path, desktop="kde")
    sh = FakeShell()
    assert tools.desktop_main(["add", "hyprland"], root=root, sh=sh) == 0
    assert sh.ran[0] == "dnf -y copr enable lionheartp/Hyprland"
    assert sh.ran[1].startswith("dnf install ") and "hyprland" in sh.ran[1] and "sddm" not in sh.ran[1]
    assert not any("systemctl" in c for c in sh.ran)
    assert state(root)["desktops"] == ["kde", "hyprland"]


def test_removing_the_last_desktop_goes_back_to_the_console(tmp_path):
    root = make_system(tmp_path, desktop="kde")
    sh = FakeShell()
    assert tools.desktop_main(["remove", "kde", "-y"], root=root, sh=sh) == 0
    assert sh.ran[0] == "dnf remove -y @kde-desktop"
    assert "systemctl set-default multi-user.target" in sh.ran
    assert state(root)["desktops"] == []


def test_removing_a_desktop_whose_login_screen_others_used(tmp_path):
    root = make_system(tmp_path, desktop="kde")
    tools.desktop_main(["add", "sway"], root=root, sh=FakeShell())
    (root / tools.DM_LINK).unlink()                       # plasmalogin went with KDE
    sh = FakeShell()
    assert tools.desktop_main(["remove", "kde"], root=root, sh=sh) == 0
    assert "dnf install -y sddm" in sh.ran and "systemctl enable --force sddm" in sh.ran
    assert state(root)["desktops"] == ["sway"]


def test_desktop_refuses_unknown_or_not_installed(tmp_path):
    root = make_system(tmp_path)
    assert tools.desktop_main(["add", "windows"], root=root, sh=FakeShell()) == 2
    assert tools.desktop_main(["remove", "gnome"], root=root, sh=FakeShell()) == 2
    assert tools.desktop_main(["add"], root=root, sh=FakeShell()) == 2


def test_systems_from_before_the_state_find_their_desktop_on_disk(tmp_path):
    root = make_system(tmp_path, desktop="kde")
    s = state(root)
    del s["desktops"]
    (root / rebrand.STATE.lstrip("/")).write_text(json.dumps(s))
    assert tools.installed_desktops(root, rebrand._load(root)) == ["kde"]


# --- zeta theme -----------------------------------------------------------------------

def test_theme_switches_every_picture_and_the_boot_screens(tmp_path, capsys):
    root = make_system(tmp_path, desktop="kde")
    sh = FakeShell(progs={"plasma-apply-lookandfeel"})
    assert tools.theme_main(["light"], root=root, sh=sh) == 0
    assets = install.ASSETS
    assert (root / "usr/share/backgrounds/zeta/zeta.png").read_bytes() == (assets / "wallpaper-light.png").read_bytes()
    assert (root / "usr/share/backgrounds/zeta/login.png").read_bytes() == (assets / "login-light.png").read_bytes()
    assert "ColorScheme=BreezeLight" in (root / f"usr/share/plasma/look-and-feel/{branding.KDE_LNF}/contents/defaults").read_text()
    assert (root / f"{branding.THEME_DIR.lstrip('/')}/logo.png").read_bytes() == (assets / "logo-light.png").read_bytes()
    assert "plymouth-set-default-theme -R zeta" in sh.ran
    assert (root / f"{branding.GRUB_THEME_DIR.lstrip('/')}/logo.png").read_bytes() == (assets / "logo-small-light.png").read_bytes()
    assert f"plasma-apply-lookandfeel -a {branding.KDE_LNF}" in sh.ran
    assert state(root)["theme"] == "light"
    # plasmalogin.conf is appended to only once
    tools.theme_main(["dark"], root=root, sh=FakeShell())
    assert state(root)["theme"] == "dark"


def test_theme_lists_and_refuses_unknown(tmp_path, capsys):
    root = make_system(tmp_path)
    assert tools.theme_main([], root=root, sh=FakeShell()) == 0
    assert "* dark" in capsys.readouterr().out
    assert tools.theme_main(["blue"], root=root, sh=FakeShell()) == 2


def test_theme_on_gnome_sets_the_session_colour_scheme(tmp_path):
    root = make_system(tmp_path, desktop="gnome")
    sh = FakeShell(progs={"gsettings"})
    assert tools.theme_main(["light"], root=root, sh=sh) == 0
    assert "gsettings set org.gnome.desktop.interface color-scheme default" in sh.ran


# --- zeta kernel ----------------------------------------------------------------------

def kernel_sh(sb="SecureBoot disabled", kver="6.18.9-200.lts.fc45.x86_64", **kw):
    return FakeShell(out={"mokutil": sb, "rpm -ql": f"/lib/modules/{kver}/vmlinuz\n/lib/modules/{kver}/config\n",
                          "grubby --default-kernel": "/boot/vmlinuz-7.3.8-300.fc45.x86_64\n",
                          "rpm -qf": "kernel-core"}, **kw)


def test_kernel_installs_from_copr_and_boots_it_by_default(tmp_path):
    root = make_system(tmp_path)
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    sh = kernel_sh()
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert "dnf -y copr enable kwizart/kernel-longterm-6.18" in sh.ran
    assert "dnf install -y kernel-longterm" in sh.ran
    assert sh.ran[-1] == "grubby --set-default /boot/vmlinuz-6.18.9-200.lts.fc45.x86_64"
    assert not any("remove" in c for c in sh.ran)
    assert state(root)["kernel"] == "lts"


def test_kernel_installs_grubby_before_it_needs_it(tmp_path):
    # systems installed with the Fedora kernel and no Secure Boot have no grubby
    root = make_system(tmp_path)
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    sh = kernel_sh()
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert sh.ran.index("dnf install -y grubby") < sh.ran.index("grubby --set-default /boot/vmlinuz-6.18.9-200.lts.fc45.x86_64")
    sh = kernel_sh(progs={"grubby"})
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert "dnf install -y grubby" not in sh.ran
    sh = kernel_sh(codes={"dnf install -y grubby": 1})
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 2
    assert not any(c.startswith("grubby --set-default") for c in sh.ran)


def test_kernel_refuses_a_copr_kernel_under_secure_boot_unless_forced(tmp_path):
    root = make_system(tmp_path)
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    sh = kernel_sh(sb="SecureBoot enabled")
    assert tools.kernel_main(["cachyos"], root=root, sh=sh) == 1
    assert not any(c.startswith("dnf") for c in sh.ran)
    assert tools.kernel_main(["lts", "--force"], root=root, sh=kernel_sh(sb="SecureBoot enabled")) == 0


def test_kernel_list_shows_the_default(tmp_path, capsys):
    root = make_system(tmp_path)
    assert tools.kernel_main([], root=root, sh=kernel_sh()) == 0
    assert "* fedora" in capsys.readouterr().out
    assert tools.kernel_main(["linux-zen"], root=root, sh=kernel_sh()) == 2


def test_zeta_dispatches_the_tools_and_documents_them(tmp_path, capsys):
    root = make_system(tmp_path)
    rebrand.zeta_main(["--help"], root=root)
    help_ = capsys.readouterr().out
    for cmd in ("zeta update", "zeta desktop add", "zeta theme", "zeta kernel"):
        assert cmd in help_
    sh = FakeShell()
    assert rebrand.zeta_main(["update"], root=root, sh=sh) == 0
    assert sh.ran[0] == "dnf upgrade --refresh"


# --- zeta kernel zeta -----------------------------------------------------------------

ZKVER = "7.3.8-1.1.zeta.fc45.x86_64"
V3 = "  x86-64-v3 (supported, searched)\n"


@pytest.fixture
def keys(tmp_path_factory, monkeypatch):
    from zeta_installer import kernel_repo
    d = tmp_path_factory.mktemp("keys")
    (d / "zeta-secureboot.der").write_bytes(b"cert")
    (d / "RPM-GPG-KEY-zeta").write_text("key\n")
    monkeypatch.setattr(kernel_repo, "KEYS", d)
    return d


def zeta_sh(sb="SecureBoot disabled", enrolled=False, ldso=V3, **kw):
    from zeta_installer import kernel_repo
    test = f"{kernel_repo.SB_CERT_PATH} is {'already' if enrolled else 'not'} enrolled\n"
    return FakeShell(out={"mokutil --sb-state": sb, "mokutil --test-key": test, f"{kernel_repo.LDSO} --help": ldso,
                          "rpm -ql": f"/lib/modules/{ZKVER}/vmlinuz\n"}, **kw)


def test_zeta_kernel_writes_its_repository_and_boots_it(tmp_path, keys):
    from zeta_installer import kernel_repo
    root = make_system(tmp_path)
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh()
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert "baseurl=https://knsumed.github.io/zeta/" in (root / kernel_repo.REPO_FILE.lstrip("/")).read_text()
    assert (root / kernel_repo.SB_CERT_PATH.lstrip("/")).read_bytes() == b"cert"
    assert not any("copr" in c for c in sh.ran)
    assert "dnf install -y kernel-zeta kernel-zeta-devel" in sh.ran
    assert [c for c in sh.ran if not c.startswith(("rpm -E", "curl", "rpm -qa"))][-1] == f"grubby --set-default /boot/vmlinuz-{ZKVER}"
    assert state(root)["kernel"] == "zeta"


def test_zeta_kernel_refuses_an_old_cpu(tmp_path, keys):
    root = make_system(tmp_path)
    sh = zeta_sh(ldso="  x86-64-v3\n  x86-64-v2 (supported, searched)\n")
    assert tools.kernel_main(["zeta"], root=root, sh=sh) == 1
    assert not any(c.startswith("dnf") for c in sh.ran)


def test_zeta_kernel_is_not_offered_before_it_is_published(tmp_path, monkeypatch):
    from zeta_installer import kernel_repo
    monkeypatch.setattr(kernel_repo, "KEYS", tmp_path / "none")
    root = make_system(tmp_path)
    assert tools.kernel_main(["zeta"], root=root, sh=zeta_sh()) == 1


def test_zeta_kernel_under_secure_boot_asks_for_the_key_first(tmp_path, keys, capsys):
    from zeta_installer import kernel_repo
    root = make_system(tmp_path)
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh(sb="SecureBoot enabled", enrolled=False)
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    imports = [c for c in sh.ran if c.startswith("mokutil --import")]
    # the akmods and DKMS keys go in the same request, or NVIDIA and ZFS fail after enrolment
    assert imports == [f"mokutil --import {kernel_repo.SB_CERT_PATH} {kernel_repo.AKMODS_CERT} {kernel_repo.DKMS_CERT} "
                       "--hash-file /var/tmp/zeta-mok.hash"]
    assert "dnf install -y akmods dkms" in sh.ran and "kmodgenca -a" in sh.ran
    assert any(c.startswith("mokutil --generate-hash=") for c in sh.ran)
    assert "dnf install -y kernel-zeta kernel-zeta-devel" in sh.ran
    assert not any("grubby --set-default" in c for c in sh.ran)            # Fedora keeps booting
    assert f"systemctl enable {kernel_repo.SERVICE}" in sh.ran
    assert (root / f"etc/systemd/system/{kernel_repo.SERVICE}").exists()
    assert "Enroll MOK" in capsys.readouterr().out


def test_zeta_kernel_under_secure_boot_with_the_key_enrolled(tmp_path, keys):
    root = make_system(tmp_path)
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh(sb="SecureBoot enabled", enrolled=True)
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert not any(c.startswith("mokutil --import") for c in sh.ran)
    assert [c for c in sh.ran if not c.startswith(("rpm -E", "curl", "rpm -qa"))][-1] == f"grubby --set-default /boot/vmlinuz-{ZKVER}"


def test_activate_switches_once_the_key_is_enrolled(tmp_path, keys):
    from zeta_installer import kernel_repo
    root = make_system(tmp_path)
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    waiting = zeta_sh(sb="SecureBoot enabled", enrolled=False)
    assert tools.kernel_main(["--activate"], root=root, sh=waiting) == 0
    assert not any("grubby" in c for c in waiting.ran)
    assert not (root / kernel_repo.DONE_FLAG.lstrip("/")).exists()
    ready = zeta_sh(sb="SecureBoot enabled", enrolled=True)
    assert tools.kernel_main(["--activate"], root=root, sh=ready) == 0
    assert ready.ran[-1] == f"grubby --set-default /boot/vmlinuz-{ZKVER}"
    assert (root / kernel_repo.DONE_FLAG.lstrip("/")).exists()
    assert state(root)["kernel"] == "zeta"


def test_activate_without_kernel_zeta_does_nothing(tmp_path, keys):
    root = make_system(tmp_path)
    sh = zeta_sh(codes={"rpm -q kernel-zeta-core": 1})
    assert tools.kernel_main(["--activate"], root=root, sh=sh) == 0
    assert not any("grubby" in c for c in sh.ran)


def test_copr_kernels_still_refuse_secure_boot(tmp_path, keys):
    root = make_system(tmp_path)
    assert tools.kernel_main(["cachyos"], root=root, sh=zeta_sh(sb="SecureBoot enabled")) == 1


def test_zeta_kernel_becomes_the_kernel_dnf_updates_keep_default(tmp_path, keys):
    root = make_system(tmp_path)
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    (root / "etc/sysconfig").mkdir(parents=True, exist_ok=True)
    (root / "etc/sysconfig/kernel").write_text("UPDATEDEFAULT=yes\nDEFAULTKERNEL=kernel-core\n")
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=zeta_sh()) == 0
    conf = (root / "etc/sysconfig/kernel").read_text()
    assert "DEFAULTKERNEL=kernel-zeta-core\n" in conf and "UPDATEDEFAULT=yes" in conf
    assert tools.kernel_main(["fedora", "-y"], root=root, sh=kernel_sh(kver="7.3.9-300.fc45.x86_64")) in (0, 2)


def test_zeta_kernel_needs_grub(tmp_path, keys):
    root = make_system(tmp_path, bootloader="systemd-boot")
    sh = zeta_sh()
    assert tools.kernel_main(["zeta"], root=root, sh=sh) == 1
    assert not any(c.startswith("dnf") for c in sh.ran)


def with_gpu(root, dev="0x2684", cls="0x030000"):
    d = root / "sys/bus/pci/devices/0000:01:00.0"
    d.mkdir(parents=True)
    for n, v in (("class", cls), ("vendor", "0x10de"), ("device", dev)):
        (d / n).write_text(v + "\n")
    return root


def test_zeta_kernel_installs_nvidia_module(tmp_path, keys):
    root = make_system(tmp_path)
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    with_gpu(root)
    sh = zeta_sh()
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    inst = next(c for c in sh.ran if c.startswith("dnf install -y --allowerasing") and "kernel-zeta" in c)
    assert "kernel-zeta-nvidia-open" in inst and "xorg-x11-drv-nvidia-cuda" in inst
    assert sh.ran.index("dnf remove -y akmod-nvidia akmod-nvidia-580xx") > sh.ran.index(inst)
    # the install fails: nothing is removed
    root2 = with_gpu(make_system(tmp_path / "b"))
    sh = zeta_sh(codes={"dnf install": 1})
    assert tools.kernel_main(["zeta", "-y"], root=root2, sh=sh) == 1
    assert not any("remove" in c for c in sh.ran)


def test_other_kernel_installs_akmod_and_drops_the_zeta_module(tmp_path):
    root = make_system(tmp_path)
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    with_gpu(root)
    sh = kernel_sh()
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert "dnf install -y --allowerasing kernel-longterm xorg-x11-drv-nvidia xorg-x11-drv-nvidia-cuda akmod-nvidia" in sh.ran
    assert "dnf remove -y kernel-zeta-nvidia-open kernel-zeta-nvidia-580xx" in sh.ran


def test_kernel_without_nvidia_gpu_installs_nothing_extra(tmp_path):
    root = make_system(tmp_path)
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    sh = kernel_sh()
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert "dnf install -y kernel-longterm" in sh.ran and not any("remove" in c for c in sh.ran)


def test_old_nvidia_gpu_keeps_nouveau(tmp_path):
    root = with_gpu(make_system(tmp_path), dev="0x1180")      # GTX 680
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    sh = kernel_sh()
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert "dnf install -y kernel-longterm" in sh.ran and not any("nvidia" in c for c in sh.ran)


def test_kernel_without_rpm_fusion_skips_the_driver(tmp_path, keys, capsys):
    # xorg-x11-drv-nvidia and akmod-nvidia only exist in RPM Fusion: without it dnf refused the whole switch
    root = with_gpu(make_system(tmp_path))
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    sh = kernel_sh(codes={"rpm -q rpmfusion-nonfree-release": 1})
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert "dnf install -y kernel-longterm" in sh.ran and not any("nvidia" in c for c in sh.ran)
    assert "RPM Fusion" in capsys.readouterr().out
    # zeta under Secure Boot: checked before the key is queued
    root = with_gpu(make_system(tmp_path / "z"))
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh(sb="SecureBoot enabled", codes={"rpm -q rpmfusion-nonfree-release": 1})
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert "dnf install -y kernel-zeta kernel-zeta-devel" in sh.ran and not any("nvidia" in c for c in sh.ran)
    imp = next(i for i, c in enumerate(sh.ran) if c.startswith("mokutil --import"))
    assert sh.ran.index("rpm -q rpmfusion-nonfree-release") < imp


# --- zeta kernel fedora|lts under Secure Boot: the akmods key -------------------------

FKVER = "7.3.8-300.fc45.x86_64"


def akmods_sh(sb="SecureBoot enabled", test="not enrolled", **kw):
    from zeta_installer import kernel_repo
    sh = kernel_sh(sb=sb, kver=FKVER, **kw)
    sh.outs = {"mokutil --test-key": f"{kernel_repo.AKMODS_CERT} is {test}\n", **sh.outs}
    return sh


def test_other_kernel_under_secure_boot_enrols_the_akmods_key(tmp_path, capsys):
    # akmod-nvidia's module is signed with the akmods key: not enrolled, lockdown refuses it (black screen)
    from zeta_installer import kernel_repo
    root = with_gpu(make_system(tmp_path))
    (root / f"boot/vmlinuz-{FKVER}").write_text("")
    sh = akmods_sh()
    assert tools.kernel_main(["fedora", "-y"], root=root, sh=sh) == 0
    inst = "dnf install -y --allowerasing kernel xorg-x11-drv-nvidia xorg-x11-drv-nvidia-cuda akmod-nvidia"
    assert f"mokutil --test-key {kernel_repo.AKMODS_CERT}" in sh.ran
    # the same request as the installer's: the akmods key, and DKMS's when it is there
    req = [a.sh for a in install.mok_request({"mok_password": "PW"}, "", zeta=False)]
    imp = next(c for c in sh.ran if "mokutil --import" in c)
    assert imp == req[3] and "kmodgenca -a" in sh.ran
    gen = next(c for c in sh.ran if c.startswith("mokutil --generate-hash="))
    pw = gen.split("=")[1].split()[0]
    assert sh.ran.index(inst) < sh.ran.index(imp) < sh.ran.index(f"grubby --set-default /boot/vmlinuz-{FKVER}")
    out = capsys.readouterr().out
    assert "Enroll MOK" in out and pw in out and "restart" in out.lower()
    assert state(root)["kernel"] == "fedora"
    # a request already waiting: replaced, so the password printed is the one that works
    root = with_gpu(make_system(tmp_path / "pending"))
    (root / f"boot/vmlinuz-{FKVER}").write_text("")
    sh = akmods_sh(test="already in the enrollment request")
    assert tools.kernel_main(["fedora", "-y"], root=root, sh=sh) == 0
    assert sh.ran.index("mokutil --revoke-import") < sh.ran.index(next(c for c in sh.ran if "mokutil --import" in c))


def test_other_kernel_leaves_mok_alone_when_not_needed(tmp_path, capsys):
    for sb, test, gpu_ in (("SecureBoot enabled", "already enrolled", True),     # enrolled before
                           ("SecureBoot disabled", "not enrolled", True),         # nothing checks signatures
                           ("SecureBoot enabled", "not enrolled", False)):        # no akmod installed
        root = make_system(tmp_path / f"{sb[11:]}-{test[:3]}-{gpu_}")
        if gpu_:
            with_gpu(root)
        (root / f"boot/vmlinuz-{FKVER}").write_text("")
        sh = akmods_sh(sb=sb, test=test)
        assert tools.kernel_main(["fedora", "-y"], root=root, sh=sh) == 0
        assert not any("mokutil --import" in c or "kmodgenca" in c or "revoke" in c for c in sh.ran)
        assert "Enroll MOK" not in capsys.readouterr().out


def test_other_kernel_stays_as_it_was_when_the_key_request_fails(tmp_path):
    root = with_gpu(make_system(tmp_path))
    (root / f"boot/vmlinuz-{FKVER}").write_text("")
    sh = akmods_sh(codes={"kmodgenca": 1})
    assert tools.kernel_main(["fedora", "-y"], root=root, sh=sh) == 1
    assert not any(c.startswith("grubby --set-default") for c in sh.ran)
