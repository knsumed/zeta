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


# --- fix round 2 ----------------------------------------------------------------------------

def held_lock():
    return versionlock.rewrite(USER_LOCK, [("xorg-x11-drv-nvidia", "3", "620.85.02")])


def test_failing_rpm_keeps_the_holds(tmp_path):
    root = system(tmp_path, lock=held_lock())
    before = (root / LOCK).read_text()
    versionlock.hold(root, FakeShell(out={"rpm -E": "45\n", "rpm -qa": "", "curl": json.dumps(GOOD)},
                                     codes={"rpm -qa": 1}), force=True)
    assert (root / LOCK).read_text() == before


def test_unreadable_state_keeps_the_holds(tmp_path):
    root = system(tmp_path, kernel="fedora", lock=held_lock())
    before = (root / LOCK).read_text()
    state_file = root / rebrand.STATE.lstrip("/")
    for broken in ('{"distro_name": "Ze', "", "[]", '{"kernel": ""}', "{}"):
        state_file.write_text(broken)
        versionlock.hold(root, shell(), force=True)
        assert (root / LOCK).read_text() == before, broken
    state_file.unlink()
    versionlock.hold(root, shell(), force=True)
    assert (root / LOCK).read_text() == before
    state_file.write_text('{"kernel": "lts"}')
    versionlock.hold(root, shell(), force=True)
    assert "zeta:" not in (root / LOCK).read_text()


def test_state_write_is_atomic(tmp_path, monkeypatch):
    root = system(tmp_path)
    path = root / rebrand.STATE.lstrip("/")
    path.chmod(0o640)
    rebrand._write(root, rebrand.STATE, '{"kernel": "lts"}')
    assert json.loads(path.read_text()) == {"kernel": "lts"} and path.stat().st_mode & 0o777 == 0o640
    monkeypatch.setattr("os.replace", lambda *a: (_ for _ in ()).throw(OSError("full")))
    try:
        rebrand._write(root, rebrand.STATE, "{}")
    except OSError:
        pass
    assert json.loads(path.read_text()) == {"kernel": "lts"}
    assert [p.name for p in path.parent.iterdir()] == ["branding.json"]       # no temp file left


def test_lock_write_uses_a_private_temp_file_and_keeps_the_mode(tmp_path, monkeypatch):
    root = system(tmp_path)
    (root / LOCK).chmod(0o600)
    versionlock.hold(root, shell())
    assert (root / LOCK).stat().st_mode & 0o777 == 0o600
    assert not [p.name for p in (root / LOCK).parent.iterdir() if p.name.startswith(".")]
    monkeypatch.setattr("os.replace", lambda *a: (_ for _ in ()).throw(OSError("full")))
    versionlock.hold(root, shell(json.dumps({"zeta": {"zfs": "9.9.9"}})), force=True)
    assert not [p.name for p in (root / LOCK).parent.iterdir() if p.name.startswith(".")]      # cleaned up


def test_other_toml_layouts_are_left_alone(tmp_path):
    inline = ('version = "1.0"\npackages = [ { name = "htop", comment = "mine", '
              'conditions = [ { key = "evr", comparator = "=", value = "0:3.5.3-1.fc45" } ] } ]\n')
    indented = ('version = "1.0"\n\n  [[packages]]\n  name = "htop"\n  comment = "mine"\n\n'
                '  [[packages.conditions]]\n  key = "evr"\n  comparator = "="\n  value = "0:3.5.3-1.fc45"\n')
    for i, layout in enumerate((inline, "not = [valid toml")):
        root = system(tmp_path / str(i), lock=layout)
        versionlock.hold(root, shell(), force=True)
        assert (root / LOCK).read_text() == layout
        assert versionlock.release(root) in (True, False) and (root / LOCK).read_text() == layout
    # indented tables are valid TOML: Zeta's entries are added, the user's stay exactly as they were
    root = system(tmp_path / "ind", lock=indented)
    versionlock.hold(root, shell(), force=True)
    assert (root / LOCK).read_text().startswith(indented.rstrip("\n")) and entries(root)["htop"] == ["0:3.5.3-1.fc45"]
    assert entries(root)["zfs"][0] == "0:2.4.5"
    # a layout we do understand, with extra keys and comments, keeps all of them
    rich = USER_LOCK.replace('comment = "mine"', 'comment = "mine"\nextra = [1, 2]') + "\n# a note\n"
    root = system(tmp_path / "rich", lock=rich)
    versionlock.hold(root, shell(), force=True)
    assert 'extra = [1, 2]' in (root / LOCK).read_text() and "# a note" in (root / LOCK).read_text()
    assert entries(root)["zfs"][0] == "0:2.4.5"


def test_ctrl_c_in_the_hook_is_quiet(tmp_path, capsys):
    root = system(tmp_path)

    class Interrupted(FakeShell):
        def out(self, cmd):
            raise KeyboardInterrupt
    assert versionlock.hold_main([], root=root, sh=Interrupted()) == 0
    assert capsys.readouterr() == ("", "")


def test_driver_is_installed_at_the_published_version(tmp_path, keys, monkeypatch):
    zeta = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x", kernel="zeta", repos="both", nvidia="open")
    v = versionlock.lock_target(GOOD)
    pk = install.packages(zeta, v)
    assert "xorg-x11-drv-nvidia-620.85.02" in pk and "xorg-x11-drv-nvidia-cuda-620.85.02" in pk
    assert "kernel-zeta-nvidia-open" in pk and "xorg-x11-drv-nvidia" not in pk
    assert "xorg-x11-drv-nvidia-580xx-580.196.07" in install.packages(dict(zeta, nvidia="580xx"), v)
    assert "xorg-x11-drv-nvidia" in install.packages(zeta, None)                    # versions.json missing
    assert "akmod-nvidia" in install.packages(dict(zeta, kernel="fedora"), v)       # other kernels: plain names
    # the install plan fetches versions.json for a zeta + NVIDIA install and uses it
    monkeypatch.setattr(versionlock, "fetch_url", lambda rel: v)
    cmd = next(a.sh for s in install.plan(zeta, "45") for a in s.actions
               if isinstance(a, install.Cmd) and "dnf -y install" in a.sh and "kernel-zeta-nvidia" in a.sh)
    assert "xorg-x11-drv-nvidia-620.85.02" in cmd and "dnf repoquery" in cmd     # only if RPM Fusion still has it
    monkeypatch.setattr(versionlock, "fetch_url", lambda rel: None)
    cmd = next(a.sh for s in install.plan(zeta, "45") for a in s.actions
               if isinstance(a, install.Cmd) and "dnf -y install" in a.sh and "kernel-zeta" in a.sh)
    assert "xorg-x11-drv-nvidia-cuda " in cmd + " " and "620.85.02" not in cmd


def test_zeta_kernel_installs_the_published_driver(tmp_path, keys):
    root = with_gpu(system(tmp_path, kernel="fedora"))
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh()
    sh.outs.update({"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD), "dnf repoquery": AVAILABLE})
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    inst = next(c for c in sh.ran if c.startswith("dnf install -y --allowerasing") and "kernel-zeta" in c)
    assert "xorg-x11-drv-nvidia-620.85.02 xorg-x11-drv-nvidia-cuda-620.85.02 kernel-zeta-nvidia-open" in inst
    assert not (root / install.NVIDIA_DEFERRED.lstrip("/")).exists()
    # an earlier deferral is forgotten once the driver is in
    marker = deferred(root)
    sh = zeta_sh()
    sh.outs.update({"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD), "dnf repoquery": AVAILABLE})
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert not marker.exists()
    # without versions.json: the plain names
    root = with_gpu(system(tmp_path / "off", kernel="fedora"))
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh()
    sh.outs.update({"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": ""})
    sh.codes["curl"] = 22
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    inst = next(c for c in sh.ran if c.startswith("dnf install -y --allowerasing") and "kernel-zeta" in c)
    assert "xorg-x11-drv-nvidia xorg-x11-drv-nvidia-cuda kernel-zeta-nvidia-open" in inst


AVAILABLE = "xorg-x11-drv-nvidia-620.85.02\nxorg-x11-drv-nvidia-cuda-620.85.02\n"


def test_zeta_kernel_skips_a_driver_rpm_fusion_no_longer_has(tmp_path, keys, capsys):
    # RPM Fusion moved on and dropped the version kernel-zeta's module is built for
    root = with_gpu(system(tmp_path, kernel="fedora"))
    (root / f"boot/vmlinuz-{ZKVER}").write_text("")
    sh = zeta_sh()
    sh.outs.update({"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD), "dnf repoquery": ""})
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert "dnf install -y kernel-zeta kernel-zeta-devel" in sh.ran
    assert not any("nvidia" in c for c in sh.ran if c.startswith("dnf install"))    # no newer driver either
    assert not any("remove" in c for c in sh.ran)
    q = next(c for c in sh.ran if c.startswith("dnf repoquery"))
    assert "xorg-x11-drv-nvidia-620.85.02" in q and "xorg-x11-drv-nvidia-cuda-620.85.02" in q
    assert "zeta update" in capsys.readouterr().out
    marker = root / install.NVIDIA_DEFERRED.lstrip("/")
    assert marker.read_text().strip() == "open"              # zeta update catches up from this
    # only part of it: still nothing
    sh = zeta_sh()
    sh.outs.update({"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD),
                    "dnf repoquery": "xorg-x11-drv-nvidia-620.85.02\n"})
    assert tools.kernel_main(["zeta", "-y"], root=root, sh=sh) == 0
    assert not any("nvidia" in c for c in sh.ran if c.startswith("dnf install"))


def deferred(root, family="open"):
    marker = root / install.NVIDIA_DEFERRED.lstrip("/")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(family + "\n")
    return marker


def test_update_installs_the_driver_once_it_is_available(tmp_path, keys):
    root = with_gpu(system(tmp_path, kernel="zeta"))
    marker = deferred(root)
    # still missing upstream: nothing installed, the update succeeds, the driver stays deferred
    sh = shell()
    sh.codes["rpm -q kernel-zeta-nvidia-open"] = 1
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    assert not any(c.startswith("dnf install") for c in sh.ran)
    assert marker.exists()
    sh = shell()
    sh.codes["rpm -q kernel-zeta-nvidia-open"] = 1
    sh.outs["dnf repoquery"] = AVAILABLE
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    inst = "dnf install -y --allowerasing xorg-x11-drv-nvidia-620.85.02 xorg-x11-drv-nvidia-cuda-620.85.02 " \
           "kernel-zeta-nvidia-open"
    assert inst in sh.ran and sh.ran.index(inst) > sh.ran.index("dnf upgrade --refresh -y")
    assert not marker.exists()                       # installed: never again
    # the module is there already (installed some other way): the note goes, nothing installed
    deferred(root)
    sh = shell()
    sh.outs["dnf repoquery"] = AVAILABLE
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    assert not any(c.startswith("dnf install") for c in sh.ran) and not marker.exists()


def test_update_leaves_a_driver_that_was_not_deferred_alone(tmp_path, keys, capsys):
    # removed by the user, or RPM Fusion enabled after the install: not zeta update's business
    root = with_gpu(system(tmp_path, kernel="zeta"))
    sh = shell()
    sh.codes["rpm -q kernel-zeta-nvidia-open"] = 1
    sh.outs["dnf repoquery"] = AVAILABLE
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    assert not any(c.startswith(("dnf install", "dnf repoquery", "rpm -q kernel-zeta-nvidia")) for c in sh.ran)
    sh = shell()
    sh.codes.update({"rpm -q kernel-zeta-nvidia-open": 1, "rpm -q rpmfusion-nonfree-release": 1})
    assert tools.update_main(["-y"], root=root, sh=sh) == 0
    out = capsys.readouterr()
    assert "RPM Fusion" not in out.out + out.err
    # the module is there already, or another kernel: nothing to do
    for r, k in ((root, "zeta"), (with_gpu(system(tmp_path / "f", kernel="fedora")), "fedora")):
        sh = shell()
        sh.outs["dnf repoquery"] = AVAILABLE
        assert tools.update_main(["-y"], root=r, sh=sh) == 0
        assert not any(c.startswith("dnf install") for c in sh.ran)


def test_leaving_kernel_zeta_releases_the_holds_before_dnf(tmp_path):
    from tests.test_tools import kernel_sh
    held = versionlock.rewrite(USER_LOCK, [("xorg-x11-drv-nvidia", "3", "620.85.02"), ("zfs", "0", "2.4.5")])
    seen = {}

    def hooked(root, **codes):
        base = kernel_sh(codes=codes)

        class Hooked(FakeShell):
            def run(self, cmd):
                if cmd.startswith("dnf install") and "kernel-longterm" in cmd:
                    versionlock.hold(root, self, force=True)          # what dnf's pre_base_setup hook runs
                    seen["lock"] = (root / LOCK).read_text()
                return super().run(cmd)
        return Hooked(out=dict(base.outs, **{"rpm -E": "45\n", "rpm -qa": INSTALLED, "curl": json.dumps(GOOD)}),
                      codes=codes)

    root = with_gpu(system(tmp_path, kernel="zeta", lock=held))
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    sh = hooked(root)
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 0
    assert "zeta:" not in seen["lock"]                       # the newest akmod-nvidia can be resolved
    assert list(entries(root)) == ["htop"] and state(root)["kernel"] == "lts"
    # the install fails: still kernel-zeta, still held, as before
    root = with_gpu(system(tmp_path / "fail", kernel="zeta", lock=held))
    sh = hooked(root, **{"dnf install": 1})
    assert tools.kernel_main(["lts", "-y"], root=root, sh=sh) == 1
    assert state(root)["kernel"] == "zeta"
    assert entries(root)["xorg-x11-drv-nvidia"][0] == "3:620.85.02" and "htop" in entries(root)
    # no kernel of it in /boot afterwards: the same
    root = with_gpu(system(tmp_path / "noboot", kernel="zeta", lock=held))
    assert tools.kernel_main(["lts", "-y"], root=root, sh=hooked(root)) == 2
    assert state(root)["kernel"] == "zeta" and entries(root)["zfs"][0] == "0:2.4.5"


def test_leaving_kernel_zeta_forgets_a_deferred_driver(tmp_path):
    from tests.test_tools import kernel_sh
    root = with_gpu(system(tmp_path, kernel="zeta"))
    (root / "boot/vmlinuz-6.18.9-200.lts.fc45.x86_64").write_text("")
    marker = deferred(root)
    assert tools.kernel_main(["lts", "-y"], root=root, sh=kernel_sh(codes={"dnf install": 1})) == 1
    assert marker.exists()                                   # still kernel-zeta: still deferred
    assert tools.kernel_main(["lts", "-y"], root=root, sh=kernel_sh()) == 0
    assert not marker.exists()
