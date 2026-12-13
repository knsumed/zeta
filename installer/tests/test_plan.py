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
def test_kernel_and_its_copr(kernel, zeta_keys):
    cmds = commands(cfg(kernel=kernel))
    assert any(KERNELS[kernel][1][0] in x for x in cmds)
    source = KERNELS[kernel][2]
    assert any("copr enable" in x for x in cmds) == bool(source and source != "zeta")


@pytest.fixture
def zeta_keys(tmp_path, monkeypatch):
    """The public keys make-keys.sh puts in the installer package."""
    from zeta_installer import kernel_repo
    (tmp_path / "zeta-secureboot.der").write_bytes(b"0\x82cert")
    (tmp_path / "RPM-GPG-KEY-zeta").write_text("-----BEGIN PGP PUBLIC KEY BLOCK-----\n")
    monkeypatch.setattr(kernel_repo, "KEYS", tmp_path)
    return tmp_path


def writes_of(c):
    return {a.path: a.content for s in install.plan(c, "45") for a in s.actions if isinstance(a, install.Write)}


def copies_of(c):
    return {a.dst: a.src for s in install.plan(c, "45") for a in s.actions if isinstance(a, install.Copy)}


def test_zeta_kernel_comes_from_the_zeta_repo_with_fedora_as_fallback(zeta_keys):
    from zeta_installer import kernel_repo
    c = cfg(kernel="zeta")
    assert install.validate(c) == []
    assert list(KERNELS)[0] == "zeta"
    pkgs = install.packages(c)
    assert {"kernel-zeta", "kernel-zeta-devel", "kernel"} <= set(pkgs)
    repo = writes_of(c)["/mnt/zeta" + kernel_repo.REPO_FILE]
    assert "baseurl=https://knsumed.github.io/zeta/repo/kernel/fedora-$releasever-x86_64/" in repo
    assert "gpgcheck=1" in repo and f"gpgkey=file://{kernel_repo.GPG_KEY_PATH}" in repo
    copies = copies_of(c)
    assert copies["/mnt/zeta" + kernel_repo.GPG_KEY_PATH] == str(zeta_keys / "RPM-GPG-KEY-zeta")
    assert copies["/mnt/zeta" + kernel_repo.SB_CERT_PATH] == str(zeta_keys / "zeta-secureboot.der")
    # the repository is there before dnf installs the kernel
    steps = install.plan(c, "45")
    repo_step = next(i for i, s in enumerate(steps) if any(getattr(a, "path", "").endswith("zeta-kernel.repo") for a in s.actions))
    pkg_step = next(i for i, s in enumerate(steps) if s.title.startswith("Kernel, desktop"))
    assert repo_step < pkg_step
    assert not any("zeta-kernel.repo" in p for p in writes_of(cfg(kernel="fedora")))


def test_cpu_without_v3_falls_back_to_fedora(zeta_keys):
    from zeta_installer import kernel_repo
    v3 = "  x86-64-v4\n  x86-64-v3 (supported, searched)\n  x86-64-v2 (supported, searched)\n"
    v2 = "  x86-64-v4\n  x86-64-v3\n  x86-64-v2 (supported, searched)\n"
    assert kernel_repo.x86_64_v3(v3) and not kernel_repo.x86_64_v3(v2)
    assert kernel_repo.default_kernel(v3) == "zeta"
    assert kernel_repo.default_kernel(v2) == "fedora"
    errs = install.validate(cfg(kernel="zeta", cpu_v3=False))
    assert "This CPU cannot run the Zeta kernel (needs x86-64-v3)" in errs


def test_zeta_kernel_needs_grub(zeta_keys):
    assert "The Zeta kernel needs the GRUB bootloader" in install.validate(cfg(kernel="zeta", bootloader="systemd-boot"))


def test_zeta_kernel_needs_the_published_keys(tmp_path, monkeypatch):
    from zeta_installer import kernel_repo
    monkeypatch.setattr(kernel_repo, "KEYS", tmp_path)        # no keys: the kernel is not published yet
    assert kernel_repo.default_kernel("x86-64-v3 (supported, searched)") == "fedora"
    assert "The Zeta kernel is not published yet" in install.validate(cfg(kernel="zeta"))


def test_fedora_stays_default_until_the_key_is_enrolled(zeta_keys):
    from zeta_installer import kernel_repo
    c = cfg(kernel="zeta", secure_boot=True, mok_password="48151623")
    unit = writes_of(c)["/mnt/zeta/etc/systemd/system/zeta-kernel-default.service"]
    assert "ConditionPathExists=!/var/lib/zeta/kernel-default-done" in unit
    assert "ExecStart=/usr/bin/zeta kernel --activate" in unit
    cmds = commands(c)
    assert any("systemctl --root=/mnt/zeta enable zeta-kernel-default.service" in x for x in cmds)
    # both kernels arrive in one dnf transaction: the Fedora one is made the default explicitly
    sets = [x for x in cmds if "grubby --set-default" in x]
    assert len(sets) == 1 and "grep -v zeta" in sets[0] and sets[0].startswith("arch-chroot /mnt/zeta sh -c ")
    assert not any("grubby --set-default" in x for x in commands(cfg(kernel="fedora")))
    assert "mokutil" in install.packages(c)


def test_zeta_kernel_brings_grubby_for_the_default_switch(zeta_keys):
    # the plan and zeta kernel --activate run grubby; without Secure Boot nothing else pulls it in
    # (akmods does, under Secure Boot), and @core does not have it
    c = cfg(kernel="zeta", secure_boot=False)
    assert any("grubby --set-default" in x for x in commands(c))
    assert "grubby" in install.packages(c)


def test_secure_boot_enrols_all_keys_in_one_request(zeta_keys):
    from zeta_installer import kernel_repo
    c = cfg(kernel="zeta", secure_boot=True, mok_password="48151623")
    assert {"akmods", "dkms"} <= set(install.packages(c))
    cmds = commands(c)
    assert any(x.endswith("kmodgenca -a") for x in cmds) and any(x.endswith("dkms generate_mok") for x in cmds)
    imports = [x for x in cmds if "mokutil --import" in x]
    assert len(imports) == 1
    # inside the new system: kmodgenca's public_key.der is an absolute symlink, which only
    # resolves there (outside, mokutil failed with "Failed to get file status")
    assert imports[0].startswith("arch-chroot /mnt/zeta mokutil --import ")
    for key in (kernel_repo.SB_CERT_PATH, "/etc/pki/akmods/certs/public_key.der", "/var/lib/dkms/mok.pub"):
        assert f" {key} " in imports[0]
    # arch-chroot mounts a fresh /tmp: the hash file is where both sides see it
    assert imports[0].endswith(" --hash-file /var/tmp/zeta-mok.hash")
    assert "mokutil --generate-hash=48151623 > /mnt/zeta/var/tmp/zeta-mok.hash" in cmds
    assert cmds.index("rm -f /mnt/zeta/var/tmp/zeta-mok.hash") > cmds.index(imports[0])


def test_no_mok_request_when_secure_boot_is_off(zeta_keys):
    cmds = commands(cfg(kernel="zeta", secure_boot=False))
    assert not any("mokutil --import" in x for x in cmds)


def test_mok_password_is_eight_digits():
    from zeta_installer import kernel_repo
    pw = kernel_repo.mok_password()
    assert len(pw) == 8 and pw.isdigit() and pw != kernel_repo.mok_password()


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
    # the pictures are only kept in /usr/lib/zeta, for zeta desktop add
    assert not any(isinstance(a, install.Copy) and "wallpaper" in a.src and "/usr/lib/zeta/" not in a.dst
                   for s in plan for a in s.actions)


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


def test_dnf_copr_works_and_updates_keep_the_identity():
    # generic-release ships copr.vendor.conf with an unexpanded %{releasever} (dnf copr enable then
    # asks Copr for "fedora-%{releasever}"), and replaces /etc/os-release and /etc/issue with Generic
    # ones whenever it is updated. Zeta writes its own, and a dnf action runs "zeta refresh" after
    # every transaction that touches generic-release-common.
    c = cfg(distro_name="Zeta btw")
    writes = {a.path: a.content for s in install.plan(c, "45") for a in s.actions if isinstance(a, install.Write)}
    assert writes["/mnt/zeta/etc/dnf/plugins/copr.vendor.conf"] == "[main]\ndistribution = fedora\nreleasever = 45\n"
    assert writes["/mnt/zeta/etc/dnf/libdnf5-plugins/actions.d/zeta.actions"] == \
        "post_transaction:generic-release-common:in::/usr/bin/zeta refresh\n"
    assert any("libdnf5-plugin-actions" in x and "--installroot" in x for x in commands(c))


def test_no_rpmfusion_no_nvidia():
    from zeta_installer.app import nvidia_notice
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x", kernel="fedora", nvidia="open")
    assert "akmod-nvidia" in install.packages(dict(cfg, repos="both"))
    assert "akmod-nvidia" in install.packages(dict(cfg, repos="rpmfusion"))
    assert nvidia_notice(dict(cfg, repos="both")) == ""
    for repos in ("flatpak", "none"):
        pk = install.packages(dict(cfg, repos=repos))
        assert not any("nvidia" in p for p in pk)
        assert "NVIDIA driver not installed: RPM Fusion was not selected" in nvidia_notice(dict(cfg, repos=repos))
    assert nvidia_notice(dict(cfg, repos="flatpak", nvidia=None)) == ""
    z = install.packages(dict(cfg, kernel="zeta", repos="both", nvidia="580xx"))
    assert "kernel-zeta-nvidia-580xx" in z and "akmod-nvidia-580xx" not in z


def test_nvidia_notices():
    from zeta_installer.app import nvidia_notice
    base = dict(DEFAULTS, nvidia=None, nvidia_seen=False, nvidia_unread=False)
    assert nvidia_notice(base) == ""
    assert "not known" in nvidia_notice(dict(base, nvidia_seen=True)) and "nouveau" in nvidia_notice(dict(base, nvidia_seen=True))
    assert "not checked" in nvidia_notice(dict(base, nvidia_unread=True))


# --- final review fixes ------------------------------------------------------------------

def test_akmod_under_secure_boot_enrols_the_akmods_key(zeta_keys):
    # Fedora's kernel with NVIDIA and RPM Fusion: akmod-nvidia signs its module with the akmods key;
    # without that key enrolled, lockdown refuses nvidia.ko and nouveau is blacklisted (black screen)
    from zeta_installer import kernel_repo
    from zeta_installer.app import mok_notice
    for kernel in ("fedora", "lts"):
        c = cfg(kernel=kernel, secure_boot=True, nvidia="open", repos="both", mok_password="48151623")
        pk = install.packages(c)
        assert "akmod-nvidia" in pk and "mokutil" in pk
        cmds = commands(c)
        imports = [x for x in cmds if "mokutil --import" in x]
        assert len(imports) == 1                                      # one request for every key
        assert imports[0].startswith("arch-chroot /mnt/zeta ")
        assert kernel_repo.AKMODS_CERT in imports[0] and kernel_repo.DKMS_CERT in imports[0]
        assert kernel_repo.SB_CERT_PATH not in imports[0]            # no Zeta kernel, no Zeta key
        assert "--hash-file /var/tmp/zeta-mok.hash" in imports[0]
        gen = next(i for i, x in enumerate(cmds) if x.endswith("kmodgenca -a"))
        dnf = next(i for i, x in enumerate(cmds) if "dnf -y install" in x and "akmod-nvidia" in x)
        assert dnf < gen < cmds.index(imports[0]) < cmds.index("rm -f /mnt/zeta/var/tmp/zeta-mok.hash")
        assert "mokutil --generate-hash=48151623 > /mnt/zeta/var/tmp/zeta-mok.hash" in cmds
        text = mok_notice(c)
        assert "48151623" in text and "Enroll MOK" in text and "NVIDIA" in text
        for off in (dict(c, secure_boot=False), dict(c, nvidia=None), dict(c, repos="flatpak")):
            assert not any("mokutil --import" in x for x in commands(off))
            assert mok_notice(off) == ""
    # an akmod asked for by hand needs the key just the same
    c = cfg(secure_boot=True, nvidia=None, extra_packages="akmod-v4l2loopback", mok_password="1")
    assert sum("mokutil --import" in x for x in commands(c)) == 1 and mok_notice(c)


def test_akmod_mok_request_takes_the_dkms_key_only_when_dkms_is_there(tmp_path):
    # the DKMS key goes in the same request when DKMS is installed (zfs-dkms pulls it in)
    import subprocess
    from zeta_installer import kernel_repo
    acts = install.mok_request({"mok_password": "1"}, "", zeta=False)
    gen = [a.sh for a in acts if "dkms" in a.sh and "generate_mok" in a.sh][0]
    imp = [a.sh for a in acts if "mokutil --import" in a.sh][0]
    root = tmp_path / "sys"
    for dkms in (False, True):
        bin_ = tmp_path / f"bin{dkms}"
        bin_.mkdir()
        log = tmp_path / f"log{dkms}"
        for prog in ("mokutil", "dkms") if dkms else ("mokutil",):
            (bin_ / prog).write_text(f"#!/bin/sh\necho {prog} \"$@\" >> {log}\n")
            (bin_ / prog).chmod(0o755)
        if dkms:
            (root / kernel_repo.DKMS_CERT.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        path = f"{bin_}:/usr/bin:/bin"
        for sh in (gen, imp):
            sh = sh.replace(kernel_repo.DKMS_CERT, str(root) + kernel_repo.DKMS_CERT)
            if dkms and "generate_mok" in sh:
                (root / kernel_repo.DKMS_CERT.lstrip("/")).write_text("key")
            assert subprocess.run(["bash", "-o", "pipefail", "-c", sh], env={"PATH": path}).returncode == 0
        ran = log.read_text()
        assert ("dkms generate_mok" in ran) == dkms
        assert (str(root) + kernel_repo.DKMS_CERT in ran) == dkms
        assert f"mokutil --import {kernel_repo.AKMODS_CERT}" in ran


def test_zeta_kernel_without_secure_boot_boots_it_from_the_first_boot(zeta_keys):
    # nothing to enrol: kernel-zeta (with its NVIDIA module) is the default at once, no second boot
    from zeta_installer import kernel_repo
    from zeta_installer.app import mok_notice
    c = cfg(kernel="zeta", secure_boot=False)
    cmds = commands(c)
    sets = [x for x in cmds if "grubby --set-default" in x]
    assert len(sets) == 1 and "grep -v zeta" not in sets[0] and "zeta" in sets[0]
    assert sets[0].startswith("arch-chroot /mnt/zeta sh -c ")
    assert cmds.index(sets[0]) > next(i for i, x in enumerate(cmds) if "grub2-mkconfig" in x)
    w = writes_of(c)
    assert f"/mnt/zeta{kernel_repo.DONE_FLAG}" in w                 # zeta kernel --activate has nothing to do
    assert "DEFAULTKERNEL=kernel-zeta-core" in w["/mnt/zeta/etc/sysconfig/kernel"]
    assert mok_notice(c) == ""
    # under Secure Boot the Fedora kernel stays the default until the key is enrolled
    sb = cfg(kernel="zeta", secure_boot=True, mok_password="48151623")
    assert f"/mnt/zeta{kernel_repo.DONE_FLAG}" not in writes_of(sb)
    assert "/mnt/zeta/etc/sysconfig/kernel" not in writes_of(sb)
    text = mok_notice(sb)
    assert "48151623" in text and "restart once more" in text and "Zeta kernel" in text


def test_pinned_driver_missing_from_rpm_fusion_does_not_fail_the_install(zeta_keys, monkeypatch, tmp_path):
    import subprocess
    from zeta_installer import versionlock
    monkeypatch.setattr(versionlock, "fetch_url", lambda rel: {"nvidia": "620.85.02", "zfs": "2.4.5"})
    monkeypatch.setattr(install, "NVIDIA_LATER", str(tmp_path / "nvidia-later"))
    c = cfg(kernel="zeta", nvidia="open", repos="both")
    cmds = commands(c)
    main = next(x for x in cmds if "dnf -y install" in x and "kernel-zeta" in x and "repoquery" not in x)
    assert "nvidia" not in main                                     # the system installs whatever happens
    nv = [x for x in cmds if "dnf repoquery" in x]
    assert len(nv) == 1 and cmds.index(nv[0]) > cmds.index(main)
    assert "xorg-x11-drv-nvidia-620.85.02" in nv[0] and "kernel-zeta-nvidia-open" in nv[0]
    # run it against a fake arch-chroot: dnf repoquery answers what the repositories have
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "log"
    (bin_ / "arch-chroot").write_text(
        f"#!/bin/bash\nshift\nif [ \"$2\" = repoquery ]; then printf \"$AVAILABLE\"; else echo \"$@\" >> {log}; fi\n")
    (bin_ / "arch-chroot").chmod(0o755)
    env = {"PATH": f"{bin_}:/usr/bin:/bin"}
    for available, installed in (("xorg-x11-drv-nvidia-620.85.02\\nxorg-x11-drv-nvidia-cuda-620.85.02\\n", True),
                                 ("xorg-x11-drv-nvidia-cuda-620.85.02\\n", False), ("", False)):
        log.write_text("")
        r = subprocess.run(["bash", "-o", "pipefail", "-c", nv[0]], env=dict(env, AVAILABLE=available))
        assert r.returncode == 0
        ran = log.read_text()
        assert ("dnf -y install" in ran and "xorg-x11-drv-nvidia-620.85.02" in ran) == installed
        assert install.nvidia_deferred() == (not installed)
        # kept in the new system too, for zeta update: only a deferred driver is caught up later
        assert (f"echo open > {install.NVIDIA_DEFERRED}" in ran) == (not installed)
        assert "nvidia" not in ran.replace(install.NVIDIA_DEFERRED, "") or installed   # never a newer driver
    # versions.json unreachable: the plain names, as before (zeta hold takes over)
    monkeypatch.setattr(versionlock, "fetch_url", lambda rel: None)
    cmds = commands(c)
    assert not any("dnf repoquery" in x for x in cmds)
    assert any("dnf -y install" in x and "kernel-zeta-nvidia-open" in x for x in cmds)


def test_nvidia_notices_match_the_case():
    from zeta_installer.app import nvidia_notice
    base = dict(DEFAULTS, nvidia=None, nvidia_seen=False, nvidia_unread=False)
    # an id in neither list may be too old or newer than the lists: say only what is known
    seen = nvidia_notice(dict(base, nvidia_seen=True))
    assert "not known to this Zeta version" in seen and "nouveau" in seen and "too old" not in seen
    unread = dict(base, nvidia_unread=True)
    assert "zeta kernel fedora" in nvidia_notice(dict(unread, kernel="fedora", repos="both"))
    assert "zeta kernel zeta" not in nvidia_notice(dict(unread, kernel="fedora", repos="both"))
    assert "zeta kernel zeta" in nvidia_notice(dict(unread, kernel="zeta", repos="rpmfusion"))
    off = nvidia_notice(dict(unread, kernel="zeta", repos="none"))
    assert "RPM Fusion" in off
    later = nvidia_notice(dict(base, nvidia="open", kernel="zeta", repos="both", nvidia_later=True))
    assert "zeta update" in later and "not installed" in later


def test_a_new_install_forgets_an_earlier_driver_note(tmp_path, monkeypatch):
    marker = tmp_path / "nvidia-later"
    marker.write_text("")
    monkeypatch.setattr(install, "NVIDIA_LATER", str(marker))
    monkeypatch.setattr(install, "plan", lambda c: [])
    install.run(cfg(), lambda m: None, lambda a, b: None, dry_run=False)
    assert not install.nvidia_deferred()
