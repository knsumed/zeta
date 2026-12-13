"""Holding the NVIDIA and ZFS userspace at the versions published with kernel-zeta."""
import json
import tomllib
from pathlib import Path

from tests.test_tools import FakeShell, ZKVER, make_system, state, zeta_sh, keys, with_gpu    # noqa: F401
from zeta_installer import install, rebrand, tools, versionlock
from zeta_installer.config import DEFAULTS

GOOD = {"zeta": {"kernel": "6.19.2-1.fc45", "nvidia": "620.85.02", "nvidia-580xx": "580.196.07", "zfs": "2.4.5"}}
INSTALLED = ("xorg-x11-drv-nvidia 3\nxorg-x11-drv-nvidia-cuda 3\nnvidia-settings 3\nzfs 0\nlibzfs6 (none)\nbash 0\n"
             "libva-nvidia-driver 0\n")
USER_LOCK = 'version = "1.0"\n\n[[packages]]\nname = "htop"\ncomment = "mine"\n\n[[packages.conditions]]\n' \
            'key = "evr"\ncomparator = "="\nvalue = "0:3.5.3-1.fc45"\n'
LOCK = "etc/dnf/versionlock.toml"


def system(tmp_path, kernel="zeta", lock=USER_LOCK):
    root = make_system(tmp_path)          # the Zeta kernel's keys are not in the tree before publication
    path = root / rebrand.STATE.lstrip("/")
    path.write_text(json.dumps(dict(json.loads(path.read_text()), kernel=kernel)))
    if lock is not None:
        (root / LOCK).parent.mkdir(parents=True, exist_ok=True)
        (root / LOCK).write_text(lock)
    return root


def shell(versions=json.dumps(GOOD), curl_code=0, **kw):
    return FakeShell(out={"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": versions}, codes={"curl": curl_code}, **kw)


def entries(root):
    data = tomllib.loads((root / LOCK).read_text())
    return {p["name"]: [c["value"] for c in p.get("conditions", [])] for p in data["packages"]}


def test_lock_target():
    assert versionlock.lock_target(GOOD) == {k: v for k, v in GOOD["zeta"].items() if k != "kernel"}
    for bad in (None, [], {}, {"zeta": "x"}, {"zeta": {}}, {"eac": {"nvidia": "1"}}, {"zeta": {"nvidia": 620}},
                {"zeta": {"nvidia": "1 -y"}}, {"zeta": {"nvidia": '1"\n[x]'}}):
        assert versionlock.lock_target(bad) is None
    assert versionlock.parse("not json") is None and versionlock.parse(json.dumps(GOOD))["zfs"] == "2.4.5"


def test_hold_covers_installed_packages_and_leaves_the_users_locks(tmp_path):
    root = system(tmp_path)
    versionlock.hold(root, shell())
    held = entries(root)
    assert held["xorg-x11-drv-nvidia"] == ["3:620.85.02", "3:620.85.02.0"]       # epoch of the installed package
    assert held["libzfs6"] == ["0:2.4.5", "0:2.4.5.0"] and held["zfs"][0] == "0:2.4.5"
    assert held["htop"] == ["0:3.5.3-1.fc45"]                                    # the user's lock, untouched
    assert not any("580" in n or n in ("bash", "libva-nvidia-driver") for n in held)
    assert "comment = \"mine\"" in (root / LOCK).read_text()
    # a new run replaces Zeta's entries, never duplicates them
    versionlock.hold(root, shell(json.dumps({"zeta": dict(GOOD["zeta"], nvidia="625.1.1")})), force=True)
    assert entries(root)["xorg-x11-drv-nvidia"][0] == "3:625.1.1"
    assert (root / LOCK).read_text().count('name = "xorg-x11-drv-nvidia"') == 1
    # only the 580xx family is installed: only it is held
    only = FakeShell(out={"rpm -E": "45\n", "rpm -qa": "xorg-x11-drv-nvidia-580xx 3\n", "curl": json.dumps(GOOD)})
    versionlock.hold(root, only, force=True)
    assert set(entries(root)) == {"htop", "xorg-x11-drv-nvidia-580xx"}


def test_hold_creates_the_lock_file(tmp_path):
    root = system(tmp_path, lock=None)
    versionlock.hold(root, shell())
    assert entries(root)["zfs"][0] == "0:2.4.5"


def test_lock_unchanged_when_missing(tmp_path):
    root = system(tmp_path)
    versionlock.hold(root, shell())
    before = (root / LOCK).read_text()
    # unreachable, garbled, wrong shape: the locks stay as they are
    for sh in (shell(curl_code=22, versions=""), shell(versions="<html>404</html>"), shell(versions='{"zeta": 3}')):
        (root / "var/cache/zeta/versions.json").unlink(missing_ok=True)
        (root / "var/cache/zeta/versions.checked").unlink(missing_ok=True)
        versionlock.hold(root, sh, force=True)
        assert (root / LOCK).read_text() == before
    # no cache yet, no network
    fresh = system(tmp_path / "b")
    versionlock.hold(fresh, shell(curl_code=7, versions=""))
    assert (fresh / LOCK).read_text() == USER_LOCK
    # offline later: the cached versions are still enforced
    versionlock.hold(root, shell(curl_code=7, versions=""), force=True)
    assert entries(root)["zfs"][0] == "0:2.4.5"


def test_update_still_runs_without_versions_json(tmp_path):
    root = system(tmp_path)
    sh = shell(curl_code=22, versions="")
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    assert "dnf upgrade --refresh -y" in sh.ran and (root / LOCK).read_text() == USER_LOCK


def test_update_holds_before_dnf_upgrade(tmp_path, capsys):
    root = system(tmp_path)
    seen = {}

    class Sh(FakeShell):
        def run(self, cmd):
            if cmd.startswith("dnf upgrade"):
                seen["lock"] = (root / LOCK).read_text()
            return super().run(cmd)
    sh = Sh(out={"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD)})
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    assert 'value = "3:620.85.02"' in seen["lock"]
    assert any("fedora-45-x86_64/versions.json" in c for c in sh.ran)
    assert "Holding NVIDIA 620.85.02, ZFS 2.4.5" in capsys.readouterr().out


def test_holds_released_on_other_kernels(tmp_path):
    held = versionlock.rewrite(USER_LOCK, [("xorg-x11-drv-nvidia", "3", "620.85.02"), ("zfs", "0", "2.4.5")])
    for kernel in ("fedora", "lts"):
        root = system(tmp_path / kernel, kernel=kernel, lock=held)
        sh = shell()
        assert tools.update_main(["-y"], root=root, sh=sh) == 0
        assert (root / LOCK).read_text().count("zeta:") == 0 and list(entries(root)) == ["htop"]
        assert not any("curl" in c for c in sh.ran)
        assert "dnf upgrade --refresh -y" in sh.ran
    # leaving kernel-zeta with zeta kernel NAME releases the holds at once
    root = system(tmp_path / "leave", kernel="zeta", lock=held)
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    from tests.test_tools import kernel_sh
    assert tools.kernel_main(["lts", "-y"], root=root, sh=kernel_sh()) == 0
    assert list(entries(root)) == ["htop"] and state(root)["kernel"] == "lts"


def test_zeta_kernel_zeta_applies_the_hold(tmp_path, keys):
    root = system(tmp_path, kernel="fedora")
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh()
    sh.outs.update({"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD)})
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert entries(root)["xorg-x11-drv-nvidia"][0] == "3:620.85.02" and state(root)["kernel"] == "zeta"
    # waiting for the Secure Boot key: the modules are in, the hold starts now too
    root = system(tmp_path / "sb", kernel="fedora")
    sh = zeta_sh(sb="SecureBoot enabled")
    sh.outs.update({"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD)})
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert entries(root)["zfs"][0] == "0:2.4.5"


def test_hold_is_cached_and_quiet(tmp_path, capsys):
    root = system(tmp_path)
    sh = shell()
    versionlock.hold(root, sh, now=1000)
    versionlock.hold(root, sh, now=1000)
    assert sum(c.startswith("curl") for c in sh.ran) == 1       # dnf runs it every time: no network in between
    import os
    os.utime(root / "var/cache/zeta/versions.checked", (0, 0))
    versionlock.hold(root, sh)
    assert sum(c.startswith("curl") for c in sh.ran) == 2
    assert versionlock.hold_main([], root=root, sh=shell(curl_code=22, versions="")) == 0
    assert capsys.readouterr().out == ""


def test_hold_never_fails_dnf(tmp_path, capsys):
    root = system(tmp_path)
    class Boom(FakeShell):
        def out(self, cmd):
            raise RuntimeError("boom")
    assert versionlock.hold_main([], root=root, sh=Boom()) == 0
    (root / LOCK).chmod(0o444)
    (root / LOCK).parent.chmod(0o555)
    try:
        assert versionlock.hold_main([], root=root, sh=shell()) == 0
    finally:
        (root / LOCK).parent.chmod(0o755)
    assert capsys.readouterr().out == ""


def test_install_hooks_the_hold_into_dnf_and_ships_the_code():
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x")
    writes = {a.path: a.content for s in install.plan(cfg, "45") for a in s.actions if isinstance(a, install.Write)}
    action = writes["/mnt/zeta/etc/dnf/libdnf5-plugins/actions.d/zeta-hold.actions"]
    assert action.startswith("pre_base_setup:") and "enabled=host-only" in action and action.endswith("/usr/bin/zeta hold\n")
    for f in ("versionlock.py", "gpu.py", "kernel_repo.py", "nvidia-open-pciids.txt", "nvidia-noopen-pciids.txt"):
        assert f in rebrand.FILES and (Path(install.__file__).parent / f).exists()
    assert "hold" in tools.COMMANDS
