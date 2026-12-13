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
    assert {"kernel-zeta", "kernel-zeta-core", "kernel-zeta-modules", "kernel-zeta-devel"} <= names
    assert not any("nvidia" in n for n in names)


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
    assert {"build", "verify", "modules", "boot"} <= needs
    assert set(jobs["verify"]["needs"]) >= {"build"} and set(jobs["boot"]["needs"]) >= {"build"}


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


def test_modules_gate_follows_the_current_zfs_release_package():
    gate = (KERNEL / "modules-gate.sh").read_text()
    assert "zfs-release-2-8" not in gate                          # renamed upstream: 404 once replaced
    assert "openzfs-docs" in gate and "Fedora" in gate             # the name the OpenZFS docs give now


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


def test_modules_gate_installs_the_kernel_the_kmods_require():
    gate = (KERNEL / "modules-gate.sh").read_text()
    assert "--setopt=tsflags=noscripts install" in gate and "-core-[0-9]" in gate


def test_boot_test_enforces_module_signatures():
    assert "module.sig_enforce=1" in (KERNEL / "boot-test.sh").read_text()


def test_modules_gate_adds_the_zfs_module_before_building():
    assert 'dkms add -m zfs -v "$zver"' in (KERNEL / "modules-gate.sh").read_text()


def test_mok_keys_are_trusted_for_modules():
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
