"""Holding the NVIDIA and ZFS userspace at the versions published with kernel-zeta."""
import json

from tests.test_tools import FakeShell, make_system
from zeta_installer import install, rebrand, tools, versionlock
from zeta_installer.config import DEFAULTS

GOOD = {"zeta": {"kernel": "6.19.2-1.fc45", "nvidia": "620.85.02", "nvidia-580xx": "580.196.07", "zfs": "2.4.5"}}
INSTALLED = "xorg-x11-drv-nvidia\nxorg-x11-drv-nvidia-cuda\nnvidia-settings\nzfs\nlibzfs6\nbash\n"


def zeta_system(tmp_path):
    root = make_system(tmp_path)          # the Zeta kernel's keys are not in the tree before publication
    path = root / rebrand.STATE.lstrip("/")
    path.write_text(json.dumps(dict(json.loads(path.read_text()), kernel="zeta")))
    return root


def shell(versions=json.dumps(GOOD), curl_code=0, **kw):
    return FakeShell(out={"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": versions},
                     codes={"curl": curl_code}, progs=(), **kw)


def locks(sh):
    return [c for c in sh.ran if c.startswith("dnf versionlock")]


def test_lock_target():
    assert versionlock.lock_target(GOOD) == GOOD["zeta"]
    for bad in (None, [], {}, {"zeta": "x"}, {"zeta": {}}, {"eac": {"nvidia": "1"}}, {"zeta": {"nvidia": 620}},
                {"zeta": {"nvidia": "1 -y"}}):
        assert versionlock.lock_target(bad) is None
    assert versionlock.parse("not json") is None and versionlock.parse(json.dumps(GOOD)) == GOOD["zeta"]


def test_lock_commands_cover_installed_families_only():
    target = GOOD["zeta"]
    cmds = versionlock.lock_commands(target, set(INSTALLED.split()))
    assert "dnf versionlock delete xorg-x11-drv-nvidia" in cmds
    assert "dnf versionlock add 'xorg-x11-drv-nvidia-620.85.02-*'" in cmds
    assert "dnf versionlock add 'nvidia-settings-620.85.02-*'" in cmds
    assert "dnf versionlock add 'zfs-2.4.5-*'" in cmds and "dnf versionlock add 'libzfs6-2.4.5-*'" in cmds
    assert not any("580" in c or "bash" in c or "libva" in c for c in cmds)
    assert cmds.index("dnf versionlock delete zfs") < cmds.index("dnf versionlock add 'zfs-2.4.5-*'")
    assert all(c.startswith("dnf versionlock delete") for c in cmds[:cmds.index("dnf versionlock add 'xorg-x11-drv-nvidia-620.85.02-*'")][:3])
    only580 = versionlock.lock_commands(target, {"xorg-x11-drv-nvidia-580xx", "nvidia-settings-580xx"})
    assert "dnf versionlock add 'xorg-x11-drv-nvidia-580xx-580.196.07-*'" in only580
    assert not any("620" in c or "zfs" in c for c in only580)
    assert versionlock.lock_commands(target, {"bash"}) == []
    assert versionlock.lock_commands({"zfs": "2.4.5"}, {"xorg-x11-drv-nvidia"}) == []


def test_update_locks_before_dnf_upgrade(tmp_path):
    root = zeta_system(tmp_path)
    sh = shell()
    sh.outs["rpm -q dnf5-plugins"] = ""
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    first_add = next(i for i, c in enumerate(sh.ran) if c.startswith("dnf versionlock add"))
    assert first_add < sh.ran.index("dnf upgrade --refresh -y")
    assert "dnf versionlock add 'xorg-x11-drv-nvidia-620.85.02-*'" in sh.ran
    assert any("fedora-45-x86_64/versions.json" in c for c in sh.ran)


def test_lock_unchanged_when_missing(tmp_path):
    root = zeta_system(tmp_path)
    for sh in (shell(curl_code=22, versions=""), shell(versions="<html>404</html>"), shell(versions='{"zeta": 3}')):
        assert tools.update_main(["-y"], root=root, sh=sh) == 0
        assert locks(sh) == []
        assert "dnf upgrade --refresh -y" in sh.ran


def test_lock_failures_never_stop_the_update(tmp_path):
    root = zeta_system(tmp_path)
    sh = shell()
    sh.codes["dnf versionlock"] = 1
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    assert "dnf upgrade --refresh -y" in sh.ran


def test_no_lock_on_other_kernels(tmp_path):
    for kernel in ("fedora", "lts"):
        root = make_system(tmp_path / kernel, kernel=kernel)
        sh = shell()
        assert tools.update_main(["-y"], root=root, sh=sh) == 0
        assert locks(sh) == [] and not any("curl" in c for c in sh.ran)


def test_install_locks_when_nvidia_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(versionlock, "fetch_url", lambda rel: GOOD["zeta"])
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x", kernel="zeta", repos="both", nvidia="open")
    steps = install.plan(cfg, "45")
    titles = [s.title for s in steps]
    pk = titles.index("Kernel, desktop and packages (dnf)")
    lock = next(i for i, t in enumerate(titles) if "Hold" in t)
    assert lock > pk
    cmds = [a.sh for a in steps[lock].actions]
    assert "arch-chroot /mnt/zeta dnf versionlock add 'xorg-x11-drv-nvidia-620.85.02-*'" in cmds
    assert all("580" not in c for c in cmds)
    assert "dnf5-plugins" in install.packages(cfg)
    c580 = [a.sh for s in install.plan(dict(cfg, nvidia="580xx"), "45") if "Hold" in s.title for a in s.actions]
    assert any("xorg-x11-drv-nvidia-580xx-580.196.07-*" in c for c in c580)
    # no hold without the driver, without RPM Fusion, on other kernels, or when versions.json is missing
    for over in ({"nvidia": None}, {"repos": "flatpak"}, {"kernel": "fedora"}):
        assert not any("Hold" in s.title for s in install.plan(dict(cfg, **over), "45"))
    monkeypatch.setattr(versionlock, "fetch_url", lambda rel: None)
    assert not any("Hold" in s.title for s in install.plan(cfg, "45"))
