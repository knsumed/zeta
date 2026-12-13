"""The kernel/ scripts: keys, spec, logo, publishing, workflow. Tests that need rpm tools are
skipped where they are missing (run them in the zeta-builder container)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
KERNEL = REPO / "kernel"


def need(*progs):
    missing = [p for p in progs if not shutil.which(p)]
    return pytest.mark.skipif(bool(missing), reason=f"needs {', '.join(missing)}")


def sh(*args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


# --- keys -----------------------------------------------------------------------------

@need("openssl", "gpg")
def test_make_keys_creates_a_secure_boot_cert_and_gpg_key(tmp_path):
    installer_keys = REPO / "installer/zeta_installer/keys"
    before = (sorted(p.name for p in (KERNEL / "keys").iterdir()), installer_keys.exists())
    out = tmp_path / "keys"
    r = sh("bash", str(KERNEL / "keys/make-keys.sh"), "--no-upload", str(out))
    assert r.returncode == 0, r.stderr
    subject = sh("openssl", "x509", "-in", str(out / "zeta-secureboot.crt"), "-noout", "-subject").stdout
    assert "CN=Zeta Secure Boot" in subject.replace(" = ", "=")      # openssl versions space it differently
    assert sh("openssl", "x509", "-inform", "der", "-in", str(out / "zeta-secureboot.der"), "-noout").returncode == 0
    purpose = sh("openssl", "x509", "-in", str(out / "zeta-secureboot.crt"), "-noout", "-ext", "extendedKeyUsage").stdout
    assert "Code Signing" in purpose
    shown = sh("gpg", "--show-keys", "--with-colons", str(out / "RPM-GPG-KEY-zeta")).stdout
    assert shown.count("\npub:") + shown.startswith("pub:") == 1 and "Zeta kernel" in shown
    for private in ("zeta-secureboot.key", "zeta-rpm.asc"):
        assert (out / private).stat().st_mode & 0o777 == 0o600
    assert "PRIVATE KEY" in (out / "zeta-rpm.asc").read_text()
    assert (sorted(p.name for p in (KERNEL / "keys").iterdir()), installer_keys.exists()) == before


@need("openssl", "gpg")
def test_make_keys_never_overwrites(tmp_path):
    out = tmp_path / "keys"
    assert sh("bash", str(KERNEL / "keys/make-keys.sh"), "--no-upload", str(out)).returncode == 0
    key = (out / "zeta-secureboot.key").read_text()
    r = sh("bash", str(KERNEL / "keys/make-keys.sh"), "--no-upload", str(out))
    assert r.returncode != 0 and "already" in r.stderr
    assert (out / "zeta-secureboot.key").read_text() == key


# --- spec, config, logo ---------------------------------------------------------------

def spec_nevr(spec: Path) -> str:
    r = sh("rpmspec", "-q", "--srpm", "--qf", "%{VERSION}-%{RELEASE}\n", "--define", "dist .fc45", str(spec))
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def macro(text: str, name: str) -> str:
    return next(line.split()[2] for line in text.splitlines() if line.startswith(f"%define {name} "))


@need("rpmspec")
def test_spec_release_carries_the_zeta_build():
    text = (KERNEL / "kernel-zeta.spec").read_text()
    expected = (f"{macro(text, '_basekver')}.{macro(text, '_stablekver')}-"
                f"{macro(text, '_cachyos_release')}.{macro(text, '_zeta_build')}.zeta.fc45")
    assert spec_nevr(KERNEL / "kernel-zeta.spec") == expected
    r = sh("rpmspec", "-q", "--qf", "%{NAME}\n", "--define", "dist .fc45", str(KERNEL / "kernel-zeta.spec"))
    names = set(r.stdout.split())
    assert {"kernel-zeta", "kernel-zeta-core", "kernel-zeta-modules", "kernel-zeta-devel",
            "kernel-zeta-nvidia-open", "kernel-zeta-nvidia-580xx", "kernel-zeta-zfs"} <= names


@need("rpmspec", "rpmdev-vercmp")
def test_rebuild_of_the_same_tag_sorts_newer(tmp_path):
    text = (KERNEL / "kernel-zeta.spec").read_text()
    build = int(macro(text, "_zeta_build"))
    bumped = tmp_path / "kernel-zeta.spec"
    bumped.write_text(text.replace(f"%define _zeta_build {build}\n", f"%define _zeta_build {build + 1}\n"))
    old, new = spec_nevr(KERNEL / "kernel-zeta.spec"), spec_nevr(bumped)
    r = sh("rpmdev-vercmp", new, old)
    assert r.returncode == 11, r.stdout            # 11: first is newer


def test_spec_carries_the_lockdown_patch_and_mglru_thrashing_protection():
    text = (KERNEL / "kernel-zeta.spec").read_text()
    assert "Patch2:         patches/0001-lockdown-in-efi-secure-boot.patch" in text
    assert "w /sys/kernel/mm/lru_gen/min_ttl_ms - - - - 1000" in text
    assert "%{_tmpfilesdir}/kernel-zeta.conf" in text


def test_spec_signs_only_when_given_the_key():
    text = (KERNEL / "kernel-zeta.spec").read_text()
    assert "%if 0%{?_sb_key:1}" in text and "sbsign --key %{_sb_key} --cert %{_sb_cert}" in text
    assert "Source3:        zeta.config" in text and "Source4:        logo_zeta_clut224.ppm" in text


def test_zeta_config_has_every_option_of_the_design():
    opts = (KERNEL / "zeta.config").read_text()
    for o in ("-e SCHED_CLASS_EXT", "-e PREEMPT_DYNAMIC", "-e PREEMPT\n", "-e TCP_CONG_BBR3", "-e DEFAULT_BBR3",
              "-e SECURITY_LOCKDOWN_LSM_EARLY", "-e LOCK_DOWN_IN_EFI_SECURE_BOOT",
              "-e LRU_GEN\n", "-e LRU_GEN_ENABLED", "-e MODULE_SIG\n", "-e LOGO\n", "-e LOGO_LINUX_CLUT224"):
        assert o in opts


def test_check_config_names_what_is_missing(tmp_path):
    good = tmp_path / "good"
    good.write_text("\n".join(["CONFIG_SCHED_BORE=y", "CONFIG_SCHED_CLASS_EXT=y", "CONFIG_HZ_1000=y", "CONFIG_HZ=1000",
                               "CONFIG_X86_64_VERSION=3", "CONFIG_LTO_CLANG_THIN=y", "CONFIG_PREEMPT_DYNAMIC=y",
                               "CONFIG_PREEMPT=y", "CONFIG_TCP_CONG_BBR3=y", "CONFIG_DEFAULT_BBR3=y",
                               'CONFIG_DEFAULT_TCP_CONG="bbr3"', "CONFIG_SECURITY_LOCKDOWN_LSM_EARLY=y",
                               "CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT=y", "CONFIG_LRU_GEN=y", "CONFIG_LRU_GEN_ENABLED=y",
                               "CONFIG_MODULE_SIG=y", "CONFIG_LOGO=y", "CONFIG_LOGO_LINUX_CLUT224=y", "CONFIG_SECONDARY_TRUSTED_KEYRING=y",
                               "CONFIG_INTEGRITY_PLATFORM_KEYRING=y", "CONFIG_INTEGRITY_MACHINE_KEYRING=y",
                               "CONFIG_LOAD_UEFI_KEYS=y"]) + "\n")
    assert sh("bash", str(KERNEL / "check-config.sh"), str(good)).returncode == 0
    bad = tmp_path / "bad"
    bad.write_text(good.read_text().replace("CONFIG_TCP_CONG_BBR3=y", "CONFIG_TCP_CONG_BBR3=m"))
    r = sh("bash", str(KERNEL / "check-config.sh"), str(bad))
    assert r.returncode == 1 and "CONFIG_TCP_CONG_BBR3=y" in r.stdout


def test_boot_logo_is_a_224_colour_ppm_in_black_and_white():
    from PIL import Image
    ppm = KERNEL / "logo/logo_zeta_clut224.ppm"
    assert ppm.read_bytes()[:2] in (b"P3", b"P6")
    img = Image.open(ppm).convert("RGB")
    assert img.size == (80, 80)
    colours = img.getcolors(10000)
    assert len(colours) <= 224
    assert all(r == g == b for _n, (r, g, b) in colours)
    counts = {c: n for n, c in colours}
    assert counts.get((0, 0, 0), 0) > 80 * 80 // 2          # the console's black around the scythe
    assert 80 * 80 // 50 < counts.get((255, 255, 255), 0) < 80 * 80 // 3   # a white scythe, not a white square


# --- publishing and the workflow ------------------------------------------------------

def fake_rpm(tmp_path, rpms, name, provides=(), version="7.3.8", release="1.1.zeta.fc45"):
    spec = tmp_path / f"{name}.spec"
    spec.write_text(f"Name: {name}\nVersion: {version}\nRelease: {release}\nSummary: t\nLicense: GPL\n"
                    + "".join(f"Provides: {p}\n" for p in provides)
                    + "BuildArch: noarch\n%description\nt\n%files\n")
    r = sh("rpmbuild", "-bb", "--define", f"_rpmdir {rpms}", "--define", f"_topdir {tmp_path}/top", str(spec))
    assert r.returncode == 0, r.stderr


MODULE_RPMS = {"kernel-zeta-nvidia-open": ["nvidia-kmod = 3:620.85.02"],
               "kernel-zeta-nvidia-580xx": ["nvidia-kmod = 3:580.196.07", "nvidia-580xx-kmod = 3:580.196.07"],
               "kernel-zeta-zfs": ["zfs-kmod = 2.4.5"]}


@need("rpmbuild")
def test_version_gate(tmp_path):
    rpms = tmp_path / "rpms"
    rpms.mkdir()
    for name in ("kernel-zeta", "kernel-zeta-core"):
        fake_rpm(tmp_path, rpms, name)
    for name, provides in MODULE_RPMS.items():
        fake_rpm(tmp_path, rpms, name, provides)
    gate = lambda v: sh("bash", str(KERNEL / "version-gate.sh"), str(rpms), v)
    r = gate("nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.5")
    assert r.returncode == 0, r.stdout + r.stderr
    # the whole line of userspace-versions.sh: where the 580xx source is, which is not a version
    r = gate("nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.5,"
             "nvidia-580xx-kmodsrc=updates/45/x86_64/x/xorg-x11-drv-nvidia-580xx-kmodsrc-580.196.07-2.fc45.x86_64.rpm")
    assert r.returncode == 0, r.stdout + r.stderr
    r = gate("nvidia=620.90.01,nvidia-580xx=580.196.07,zfs=2.4.5")
    assert r.returncode == 1 and "nvidia" in r.stderr and "620.85.02" in r.stderr and "620.90.01" in r.stderr
    r = gate("nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.6")
    assert r.returncode == 1 and "zfs" in r.stderr and "2.4.6" in r.stderr
    r = gate("nvidia=620.85.02,nvidia-580xx=580.200.01,zfs=2.4.5")
    assert r.returncode == 1 and "nvidia-580xx" in r.stderr
    # a module the userspace side has no version for, or a version no module provides, holds it too
    r = gate("nvidia=620.85.02,zfs=2.4.5")
    assert r.returncode == 1 and "nvidia-580xx" in r.stderr
    for f in rpms.rglob("kernel-zeta-zfs-*.rpm"):
        f.unlink()
    r = gate("nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.5")
    assert r.returncode == 1 and "zfs" in r.stderr
    assert gate("").returncode == 2


@need("createrepo_c", "rpmbuild")
def test_publish_writes_versions_json(tmp_path):
    import json
    rpms = tmp_path / "rpms"
    rpms.mkdir()
    for name in ("kernel-zeta", "kernel-zeta-core"):
        fake_rpm(tmp_path, rpms, name, release="1.3.zeta.fc45")
    for name, provides in MODULE_RPMS.items():
        fake_rpm(tmp_path, rpms, name, provides, release="1.3.zeta.fc45")
    pages = tmp_path / "pages"
    repo = pages / "repo/kernel/fedora-45-x86_64"
    repo.mkdir(parents=True)
    (repo / "versions.json").write_text(json.dumps({"zeta": {"kernel": "old"}, "other": {}}))
    r = sh("bash", str(KERNEL / "publish.sh"), str(rpms), "45", "kernel-7.3.8-1.3.zeta", str(pages))
    assert r.returncode == 0, r.stderr
    assert (repo / "repodata/repomd.xml").exists()
    assert json.loads((repo / "versions.json").read_text()) == {
        "zeta": {"kernel": "7.3.8-1.3.zeta.fc45", "nvidia": "620.85.02", "nvidia-580xx": "580.196.07", "zfs": "2.4.5"}}


@need("createrepo_c", "rpmbuild")
def test_publish_only_writes_repo_metadata(tmp_path):
    rpms = tmp_path / "rpms"
    rpms.mkdir()
    for name in ("kernel-zeta", "kernel-zeta-core"):
        spec = tmp_path / f"{name}.spec"
        spec.write_text(f"Name: {name}\nVersion: 7.3.8\nRelease: 1.1.zeta.fc45\nSummary: t\nLicense: GPL\n"
                        "BuildArch: noarch\n%description\nt\n%files\n")
        r = sh("rpmbuild", "-bb", "--define", f"_rpmdir {rpms}", "--define", f"_topdir {tmp_path}/top", str(spec))
        assert r.returncode == 0, r.stderr
    pages = tmp_path / "pages"
    (pages / "img").mkdir(parents=True)
    (pages / "index.html").write_text("<html>site</html>")
    r = sh("bash", str(KERNEL / "publish.sh"), str(rpms), "45", "kernel-7.3.8-1.1.zeta", str(pages))
    assert r.returncode == 0, r.stderr
    repo = pages / "repo/kernel/fedora-45-x86_64"
    assert (repo / "repodata/repomd.xml").exists()
    assert (pages / "index.html").read_text() == "<html>site</html>"
    assert not list(pages.rglob("*.rpm"))
    import gzip
    primary = next((repo / "repodata").glob("*primary.xml*"))
    text = gzip.open(primary, "rt").read() if primary.suffix == ".gz" else sh("zstd", "-dc", str(primary)).stdout
    assert 'xml:base="https://github.com/knsumed/zeta/releases/download/kernel-7.3.8-1.1.zeta/"' in text
    assert sorted(p.relative_to(pages).parts[0] for p in pages.iterdir()) == ["img", "index.html", "repo"]


def workflow():
    import yaml
    return yaml.safe_load((REPO / ".github/workflows/kernel.yml").read_text())


def test_workflow_never_prints_secrets():
    for job in workflow()["jobs"].values():
        for step in job.get("steps", []):
            run = step.get("run", "")
            if "secrets." in run or any("secrets." in str(v) for v in step.get("env", {}).values()):
                assert "set -x" not in run and "echo ${{ secrets" not in run and "echo \"${{ secrets" not in run
                assert "umask 077" in run
            assert "${{ secrets" not in run, f"secret pasted into a script: {step.get('name')}"


def test_workflow_publish_needs_every_gate():
    jobs = workflow()["jobs"]
    needs = set(jobs["publish"]["needs"])
    assert {"build", "verify", "boot"} <= needs
    assert set(jobs["verify"]["needs"]) >= {"build"} and set(jobs["boot"]["needs"]) >= {"build"}


def test_kernel_workflow_gates_versions():
    text = (REPO / ".github/workflows/kernel.yml").read_text()
    assert "modules-gate" not in text and not (KERNEL / "modules-gate.sh").exists()
    jobs = workflow()["jobs"]
    decide = next(st["run"] for st in jobs["watch"]["steps"] if st.get("id") == "decide")
    assert "kernel/userspace-versions.sh" in decide and "| tail -1" in decide
    bump_line = next(line for line in decide.splitlines() if "kernel/bump.py" in line)
    assert "--modules" in bump_line
    runs = [st.get("run", "") for st in jobs["publish"]["steps"]]
    gate = next(i for i, r in enumerate(runs) if "kernel/version-gate.sh" in r)
    create = next(i for i, r in enumerate(runs) if "gh release create" in r)
    assert gate < create                                     # a mismatch holds the whole publication
    assert "kernel/userspace-versions.sh" in runs[gate] and "| tail -1" in runs[gate]


def test_watch_lets_bump_decide_and_rebases_before_pushing():
    run = next(st["run"] for st in workflow()["jobs"]["watch"]["steps"] if st.get("id") == "decide")
    assert "--kernel-changed" not in run and "git diff" not in run        # bump.py hashes the inputs itself
    assert "git pull --rebase origin main" in run
    assert "isDraft" in run                                                # a draft release means: build again


def test_release_stays_a_draft_until_the_repository_is_published():
    steps = workflow()["jobs"]["publish"]["steps"]
    runs = [st.get("run", "") for st in steps]
    create = next(i for i, r in enumerate(runs) if "gh release create" in r)
    pages = next(i for i, r in enumerate(runs) if "git push origin HEAD:gh-pages" in r)
    final = next(i for i, r in enumerate(runs) if "--draft=false" in r)
    assert "--draft" in runs[create] and create < pages < final


def test_boot_test_installs_the_kernel_without_its_scriptlets():
    boot = (KERNEL / "boot-test.sh").read_text()
    # kernel-install needs a running system; the test makes the initramfs itself
    assert "install @core >" in boot.replace(" \\\n    ", " ")
    assert "--setopt=tsflags=noscripts" in boot


def test_out_of_tree_modules_build_with_the_llvm_toolchain():
    # ThinLTO objects are LLVM bitcode; NVIDIA's makefile passes LD=ld (GNU), which cannot link them
    spec = (KERNEL / "kernel-zeta.spec").read_text()
    devel_install = spec.index('cp --parents `find  -type f -name "Makefile*"')
    fragment = spec.index("LLVM ?= 1")
    assert fragment > devel_install
    assert "override LD := ld.lld" in spec
    assert "MAKEOVERRIDES := $(filter-out LD=%%,$(MAKEOVERRIDES))" in spec   # %% is a literal % in a spec
    assert "ifneq ($(M)$(KBUILD_EXTMOD),)" in spec          # in-tree builds are left alone


def test_boot_test_enforces_module_signatures():
    assert "module.sig_enforce=1" in (KERNEL / "boot-test.sh").read_text()


def test_boot_test_loads_zfs_and_nvidia():
    boot = (KERNEL / "boot-test.sh").read_text()
    assert "modprobe zfs" in boot and "modprobe nvidia" in boot
    assert "No such device" in boot                        # no GPU in the VM: the module refuses to bind
    for word in ("nvidia=", "nogpu", "zfs="):
        assert word in boot
    assert "ZETA-BOOT-OK" in boot
    ok = next(line for line in boot.splitlines() if line.startswith("if grep") and "ZETA-BOOT-OK" in line)
    assert "zfs=ok" in ok and "nvidia=(ok|nogpu)" in ok and "nvidia-580xx=(ok|nogpu)" in ok
    assert sh("bash", "-n", str(KERNEL / "boot-test.sh")).returncode == 0


def test_zeta_config_no_longer_mentions_mokmanager():
    assert "MokManager" not in (KERNEL / "zeta.config").read_text()


def test_spec_builds_signed_nvidia_and_zfs_subpackages():
    spec = (KERNEL / "kernel-zeta.spec").read_text()
    assert "_build_nv" not in spec
    assert ("Source10:       https://github.com/NVIDIA/open-gpu-kernel-modules/archive/%{_nv_ver}/"
            "open-gpu-kernel-modules-%{_nv_ver}.tar.gz") in spec
    src11 = next(line for line in spec.splitlines() if line.startswith("Source11:"))
    assert src11 == "Source11:       https://download1.rpmfusion.org/nonfree/fedora/%{_nv580_kmodsrc}"
    assert "%define _nv580_kmodsrc updates/" in spec or "%define _nv580_kmodsrc releases/" in spec
    assert "xorg-x11-drv-nvidia-580xx-kmodsrc-" in spec
    assert ("Source12:       https://github.com/openzfs/zfs/releases/download/zfs-%{_zfs_ver}/zfs-%{_zfs_ver}.tar.gz"
            in spec)

    def package(name):
        start = spec.index(f"%package {name}\n")
        return spec[start:spec.index("%description", start)]

    open_, legacy, zfs = package("nvidia-open"), package("nvidia-580xx"), package("zfs")
    assert "Provides:       nvidia-kmod = 3:%{_nv_ver}\n" in open_           # RPM Fusion's epoch is 3
    assert "Provides:       nvidia-kmod = 3:%{_nv580_ver}\n" in legacy
    assert "Provides:       nvidia-580xx-kmod = 3:%{_nv580_ver}\n" in legacy  # what xorg-x11-drv-nvidia-580xx requires
    assert "Provides:       zfs-kmod = %{_zfs_ver}\n" in zfs
    for p in (open_, legacy):
        assert "Conflicts:      akmod-nvidia\n" in p
    assert "Conflicts:      zfs-dkms\n" in zfs
    for p in (open_, legacy, zfs):
        assert "Requires:       %{name}-core = %{_rpmver}\n" in p              # %{version}-%{release}
        assert "installonlypkg(kernel-module)" in p

    # built with the kernel's LLVM toolchain, from the kernel's own build tree
    build = spec[spec.index("%build\n"):spec.index("%install\n")]
    assert build.count("%make_build %{_module_args}") == 2           # open and 580xx (%make_build has LLVM=1)
    assert "KERNEL_LLVM=1" in build and "--with-linux=%{_builddir}/linux-%{_tag}" in build

    # installed by kbuild's modules_install, which strips them and signs them with the kernel's
    # build key (MODULE_SIG_ALL); nothing touches a module after that
    install = spec[spec.index("%install\n"):spec.index("%package core")]
    for d in ("nvidia", "nvidia-580xx", "zfs"):
        line = next(l for l in install.splitlines() if f"INSTALL_MOD_DIR={d} " in l)
        assert "modules_install" in line and "M=" in line and "INSTALL_MOD_STRIP=1" in line
    kernel_modules = install.index("INSTALL_MOD_STRIP=1 DEPMOD=/doesnt/exist modules_install")
    assert all(install.index(f"INSTALL_MOD_DIR={d} ") > kernel_modules for d in ("nvidia", "nvidia-580xx", "zfs"))
    assert "zstd --rm" not in install and "sign-file" not in install
    check = install.index('[ -n "$(modinfo -F signer "$ko")" ] || { echo "not signed: $ko" >&2; exit 1; }')
    assert check > max(install.index(f"INSTALL_MOD_DIR={d} ") for d in ("nvidia", "nvidia-580xx", "zfs"))
    assert "%{_kernel_dir}/{nvidia,nvidia-580xx,zfs}/*.ko*" in install
    assert "%license %{_defaultlicensedir}/%{name}-nvidia-open/COPYING" in spec
    assert "%license %{_defaultlicensedir}/%{name}-nvidia-580xx/LICENSE" in spec
    assert "%license %{_defaultlicensedir}/%{name}-zfs/LICENSE" in spec


def test_firmware_keys_are_trusted_for_modules():
    opts = (KERNEL / "zeta.config").read_text()
    checks = (KERNEL / "check-config.sh").read_text()
    for o in ("SECONDARY_TRUSTED_KEYRING", "INTEGRITY_PLATFORM_KEYRING", "INTEGRITY_MACHINE_KEYRING", "LOAD_UEFI_KEYS"):
        assert f"-e {o}\n" in opts and f"CONFIG_{o}=y" in checks


def test_workflow_watches_cachyos_and_kernel_changes():
    wf = workflow()
    on = wf[True] if True in wf else wf["on"]      # yaml reads the key on as True
    assert on["schedule"][0]["cron"] == "17 */6 * * *"
    assert "kernel/**" in on["push"]["paths"] and "workflow_dispatch" in on


def test_userspace_versions_script_prints_three_keys():
    text = (KERNEL / "userspace-versions.sh").read_text()
    for needle in ("xorg-x11-drv-nvidia-580xx", "zfs-release", "repoquery", "nvidia=", "nvidia-580xx=", "zfs="):
        assert needle in text
    assert sh("bash", "-n", str(KERNEL / "userspace-versions.sh")).returncode == 0


FAKE_DNF = r"""#!/bin/bash
# stands in for dnf: repoquery answers from FAKE_* variables
case "$*" in
  *repoquery*--location*xorg-x11-drv-nvidia-580xx-kmodsrc*) echo "$FAKE_LOCATION";;
  *repoquery*xorg-x11-drv-nvidia-580xx) echo 580.196.07;;
  *repoquery*xorg-x11-drv-nvidia) echo 620.85.02;;
  *repoquery*zfs) echo 2.4.5;;
  *install*) ;;
  *) echo "fake dnf: $*" >&2; exit 1;;
esac
"""


def run_userspace_versions(tmp_path, location):
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "dnf").write_text(FAKE_DNF)
    (bin_ / "curl").write_text("#!/bin/sh\necho 'dnf install zfs-release-3-2'\n")
    for f in bin_.iterdir():
        f.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "FAKE_LOCATION": location}
    return sh("bash", str(KERNEL / "userspace-versions.sh"), "45", env=env)


def test_userspace_versions_emits_where_the_580xx_source_is(tmp_path):
    path = "updates/45/x86_64/x/xorg-x11-drv-nvidia-580xx-kmodsrc-580.196.07-2.fc45.x86_64.rpm"
    r = run_userspace_versions(tmp_path, f"https://mirror.example.org/rpmfusion/nonfree/fedora/{path}")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[-1] == f"nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.5,nvidia-580xx-kmodsrc={path}"
    # a kmodsrc of another version than the 580xx userspace stops it
    r = run_userspace_versions(tmp_path, "https://m.example.org/nonfree/fedora/updates/45/x86_64/x/"
                                         "xorg-x11-drv-nvidia-580xx-kmodsrc-580.200.01-1.fc45.x86_64.rpm")
    assert r.returncode == 1 and "kmodsrc" in r.stderr
