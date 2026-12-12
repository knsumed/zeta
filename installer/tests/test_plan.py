"""The plan is checked as data: no disk is touched."""
import pytest

from zeta_installer import install
from zeta_installer.config import DEFAULTS, DESKTOPS, KERNELS
from zeta_installer import logo


def cfg(**over):
    c = dict(DEFAULTS, disk="/dev/vda", username="ana", password="s3cret")
    c.update(over)
    return c


def commands(c):
    return [a.sh for s in install.plan(c, "45") for a in s.actions if isinstance(a, install.Cmd)]


def test_defaults_are_valid_once_disk_and_user_are_set():
    assert install.validate(cfg()) == []
    assert len(install.validate(dict(DEFAULTS))) >= 3


@pytest.mark.parametrize("bad", [dict(username="Ana B"), dict(username="root"), dict(hostname="a b"),
                                 dict(extra_packages="vim; rm -rf /"), dict(distro_name='x"; reboot'),
                                 dict(disk="vda")])
def test_unsafe_answers_are_rejected(bad):
    assert install.validate(cfg(**bad))


@pytest.mark.parametrize("desktop", list(DESKTOPS))
def test_desktops_come_from_dnf_only(desktop):
    c = cfg(desktop=desktop)
    pkgs = install.packages(c)
    for p in DESKTOPS[desktop][1]:
        assert p in pkgs
    cmds = commands(c)
    line = next(x for x in cmds if "dnf -y install" in x and "arch-chroot" in x and "kernel" in x)
    assert all(p in line for p in DESKTOPS[desktop][1])
    # desktop groups pull Fedora's own release and logo packages, which conflict with the generic ones
    assert "--exclude='fedora-release*'" in line and "--exclude='fedora-logos*'" in line
    if DESKTOPS[desktop][3]:
        assert any(f"copr enable {DESKTOPS[desktop][3]} fedora-45-x86_64" in x for x in cmds)
    enabled = any("enable --force " + install.display_manager(c) in x for x in cmds)
    assert enabled == (desktop != "none")


@pytest.mark.parametrize("kernel", list(KERNELS))
def test_kernel_and_its_copr(kernel):
    cmds = commands(cfg(kernel=kernel))
    assert any(KERNELS[kernel][1][0] in x for x in cmds)
    copr = KERNELS[kernel][2]
    assert any("copr enable" in x for x in cmds) == bool(copr)


def test_auto_layouts():
    assert install.layout(cfg()) == {"efi": "/dev/vda1", "boot": "/dev/vda2", "root": "/dev/vda3"}
    assert install.layout(cfg(disk="/dev/nvme0n1", bootloader="systemd-boot")) == {
        "efi": "/dev/nvme0n1p1", "boot": None, "root": "/dev/nvme0n1p2"}


def test_manual_mode_never_wipes_the_disk():
    c = cfg(partitioning="manual", part_efi="/dev/sda1", part_boot="/dev/sda5", part_root="/dev/sda6")
    assert install.validate(c) == []
    cmds = commands(c)
    assert not any("sgdisk" in x or "wipefs" in x for x in cmds)
    assert any("mkfs.btrfs" in x and "/dev/sda6" in x for x in cmds)
    assert install.validate(dict(c, part_root="/dev/sda5"))     # same partition twice


def test_password_never_appears_in_a_command_line():
    c = cfg(root_mode="both")
    for s in install.plan(c, "45"):
        for a in s.actions:
            if isinstance(a, install.Cmd):
                assert "s3cret" not in a.sh
    stdin = [a.stdin for s in install.plan(c, "45") for a in s.actions if isinstance(a, install.Cmd) and a.stdin]
    assert stdin == ["ana:s3cret\n", "root:s3cret\n"]


def test_branding_is_black_and_white_and_not_fedora():
    files = {a.path: a.content for s in install.plan(cfg(), "45") for a in s.actions if isinstance(a, install.Write)}
    osr = files["/mnt/zeta/etc/os-release"]
    assert 'NAME="Zeta"' in osr and "ID=zeta" in osr and "ID_LIKE=fedora" in osr
    script = files["/mnt/zeta/usr/share/plymouth/themes/zeta/zeta.script"]
    assert "0.00, 0.00, 0.00" in script
    theme = files["/mnt/zeta/boot/grub2/themes/zeta/theme.txt"]
    colours = {w.strip('"') for w in theme.split() if w.startswith('"#')}
    assert colours == {"#000000", "#ffffff"}


def test_dry_run_runs_nothing(monkeypatch):
    monkeypatch.setattr(install.subprocess, "Popen", lambda *a, **k: pytest.fail("ran a command"))
    monkeypatch.setattr(install, "host_releasever", lambda: "45")
    log = []
    install.run(cfg(desktop="kde"), log.append, lambda a, b: None, dry_run=True)
    assert any("@kde-desktop" in line for line in log)
    assert "Dry run finished" in log[-1]


def test_every_logo_is_one_plain_ascii_block():
    for variant in logo.VARIANTS:
        art = logo.render(variant, "Zeta")
        assert art.isascii() and "Z E T A" in art
        assert len({len(line) for line in art.split("\n")}) == 1
        assert logo.frames(variant, "Zeta")[-1] == art


def test_logo_reaches_the_installed_system():
    files = {a.path: a.content for s in install.plan(cfg(logo="scythe-small"), "45") for a in s.actions
             if isinstance(a, install.Write)}
    assert files["/mnt/zeta/usr/share/zeta/logo.txt"].rstrip("\n") == logo.render("scythe-small", "Zeta")
    assert logo.render("scythe-small", "Zeta") in files["/mnt/zeta/etc/issue"]


def test_zsh_is_the_default_shell():
    cmds = commands(cfg())
    assert any("install @core" in x and " zsh " in x for x in cmds)
    assert any("useradd -m -s /bin/zsh" in x for x in cmds)
    assert any("usermod -s /bin/zsh root" in x for x in cmds)
    assert any("SHELL=/bin/zsh" in x and "/etc/default/useradd" in x for x in cmds)


def test_kde_gets_the_wallpaper_and_its_own_login_screen():
    c = cfg(desktop="kde", theme="light")
    plan = install.plan(c)
    writes = {a.path: a for s in plan for a in s.actions if isinstance(a, install.Write)}
    copies = {a.dst: a.src for s in plan for a in s.actions if isinstance(a, install.Copy)}
    assert copies["/mnt/zeta/usr/share/wallpapers/Zeta/contents/images/3840x2160.png"].endswith("wallpaper-light.png")
    assert "LookAndFeelPackage=org.zeta.desktop" in writes["/mnt/zeta/etc/xdg/kdeglobals"].content
    defaults = writes["/mnt/zeta/usr/share/plasma/look-and-feel/org.zeta.desktop/contents/defaults"].content
    assert "Image=Zeta" in defaults and "BreezeLight" in defaults
    cmds = commands(c)
    assert any("enable --force plasmalogin" in x for x in cmds)
    assert any("--exclude=plasma-setup" in x for x in cmds)
    # the ASCII reaper on the desktop, the scythe on the login screen
    assert copies["/mnt/zeta/usr/share/backgrounds/zeta/zeta.png"].endswith("wallpaper-light.png")
    assert copies["/mnt/zeta/usr/share/backgrounds/zeta/login.png"].endswith("login-light.png")
    assert any("[Greeter][Wallpaper][org.kde.image][General]" in x and "login.png" in x
               and x.endswith(">> /mnt/zeta/etc/plasmalogin.conf") for x in cmds)
    # the lock screen shows the scythe too, not the Plasma default
    lock = writes["/mnt/zeta/etc/xdg/kscreenlockerrc"].content
    assert "[Greeter][Wallpaper][org.kde.image][General]" in lock and "login.png" in lock


def test_console_install_has_no_wallpaper():
    plan = install.plan(cfg())
    assert not any(isinstance(a, install.Copy) and "wallpaper" in a.src for s in plan for a in s.actions)


def test_any_language_keyboard_and_timezone_fedora_ships():
    c = cfg(language="ast_ES.UTF-8", keymap="fr-bepo", timezone="America/Montreal", desktop="kde")
    assert install.validate(c) == []
    cmds = commands(c)
    assert any("glibc-langpack-ast" in x for x in cmds)
    assert any("zoneinfo/America/Montreal" in x for x in cmds)
    writes = {a.path: a.content for s in install.plan(c, "45") for a in s.actions if isinstance(a, install.Write)}
    assert "KEYMAP=fr-bepo" in writes["/mnt/zeta/etc/vconsole.conf"]
    assert any('"XkbVariant" "bepo"' in v for v in writes.values())
    assert install.validate(cfg(timezone="Mars/Olympus")) != []


def test_dnf_copr_works_on_the_installed_system():
    # generic-release ships copr.vendor.conf with an unexpanded %{releasever}: dnf copr enable
    # then asks Copr for "fedora-%{releasever}" and fails. Zeta overrides it in /etc, and a dnf
    # action keeps the release right after every update of generic-release (system upgrades).
    c = cfg(distro_name="Zeta btw")
    plan = install.plan(c, "45")
    writes = {a.path: a.content for s in plan for a in s.actions if isinstance(a, install.Write)}
    cmds = commands(c)
    script = writes["/mnt/zeta/usr/libexec/zeta/copr-releasever"]
    assert "distribution = fedora" in script and "rpm -E %fedora" in script
    assert "/etc/dnf/plugins/copr.vendor.conf" in script
    assert writes["/mnt/zeta/etc/dnf/libdnf5-plugins/actions.d/zeta.actions"] == \
        "post_transaction:generic-release-common:in::/usr/libexec/zeta/copr-releasever\n"
    assert any("libdnf5-plugin-actions" in x and "--installroot" in x for x in cmds)
    i = next(n for n, x in enumerate(cmds) if "chmod 755 /mnt/zeta/usr/libexec/zeta/copr-releasever" in x)
    assert cmds[i + 1] == "arch-chroot /mnt/zeta /usr/libexec/zeta/copr-releasever"
