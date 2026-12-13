"""kernel/bump.py: follow CachyOS kernel releases in the spec."""
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec_ = importlib.util.spec_from_file_location("bump", REPO / "kernel/bump.py")
bump = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(bump)

SPEC = """\
%define _basekver 7.3
%define _stablekver 8
%define _cachyos_release 1
%define _zeta_build 2
Name: kernel-zeta
"""


def test_newest_tag_ignores_release_candidates():
    tags = ["cachyos-7.3.8-1", "cachyos-7.3.10-1", "cachyos-7.3.9-2", "cachyos-7.4.0-rc3-1", "v7.3", "cachyos-6.18.20-1"]
    assert bump.newest_tag(tags, "latest") == "cachyos-7.3.10-1"
    assert bump.newest_tag(tags, "6.18") == "cachyos-6.18.20-1"
    assert bump.newest_tag(["v7.3"], "latest") is None


def test_a_higher_cachyos_release_of_the_same_version_wins():
    assert bump.newest_tag(["cachyos-7.3.8-1", "cachyos-7.3.8-3", "cachyos-7.3.8-2"], "latest") == "cachyos-7.3.8-3"


def test_a_new_minor_version_wins_once_released():
    assert bump.newest_tag(["cachyos-7.3.12-1", "cachyos-7.4.1-1"], "latest") == "cachyos-7.4.1-1"


def test_a_new_tag_sets_the_macros_and_resets_the_zeta_build():
    out = bump.bump(SPEC, "cachyos-7.4.1-2", kernel_changed=False)
    assert "%define _basekver 7.4\n" in out and "%define _stablekver 1\n" in out
    assert "%define _cachyos_release 2\n" in out and "%define _zeta_build 1\n" in out
    assert out.endswith("Name: kernel-zeta\n")


def test_same_tag_with_a_change_under_kernel_raises_the_zeta_build():
    out = bump.bump(SPEC, "cachyos-7.3.8-1", kernel_changed=True)
    assert "%define _zeta_build 3\n" in out and "%define _stablekver 8\n" in out


def test_same_tag_without_change_leaves_the_spec_alone():
    assert bump.bump(SPEC, "cachyos-7.3.8-1", kernel_changed=False) == SPEC
    assert bump.bump(SPEC, None, kernel_changed=False) == SPEC


def test_an_older_tag_never_downgrades():
    assert bump.bump(SPEC, "cachyos-7.3.7-4", kernel_changed=False) == SPEC


def test_cli_reports_changed_or_unchanged(tmp_path, capsys):
    spec = tmp_path / "kernel-zeta.spec"
    spec.write_text(SPEC)
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1"]) == 0
    assert capsys.readouterr().out.strip() == "unchanged"
    assert bump.main([str(spec), "--tag", "cachyos-7.3.9-1"]) == 0
    assert capsys.readouterr().out.strip() == "changed 7.3.9-1.1"
    assert "%define _stablekver 9\n" in spec.read_text()


def kernel_dir(tmp_path, spec=SPEC):
    d = tmp_path / "kernel"
    (d / "patches").mkdir(parents=True)
    (d / "logo").mkdir()
    (d / "kernel-zeta.spec").write_text(spec)
    (d / "zeta.config").write_text("-e LOGO\n")
    (d / "patches/0001.patch").write_text("p\n")
    (d / "logo/l.ppm").write_text("P3\n")
    (d / "bump.py").write_text("# script\n")
    return d


def test_inputs_hash_follows_what_goes_into_the_kernel_only(tmp_path):
    d = kernel_dir(tmp_path)
    h = bump.inputs_hash(d)
    (d / "bump.py").write_text("# changed script\n")
    (d / "README.md").write_text("doc\n")
    assert bump.inputs_hash(d) == h                     # scripts and docs do not rebuild the kernel
    spec = d / "kernel-zeta.spec"
    spec.write_text(bump.bump(SPEC, "cachyos-7.3.9-1", False))
    assert bump.inputs_hash(d) == h                     # nor do the version macros
    (d / "zeta.config").write_text("-e LOGO\n-e FOO\n")
    assert bump.inputs_hash(d) != h
    spec.write_text(SPEC + "%install\nnew line\n")
    assert bump.inputs_hash(d) != h


def test_cli_raises_the_build_when_the_inputs_changed_whatever_the_event(tmp_path, capsys):
    d = kernel_dir(tmp_path, SPEC.replace("Name:", "%define _zeta_inputs none\nName:"))
    spec = d / "kernel-zeta.spec"
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1"]) == 0
    assert capsys.readouterr().out.strip() == "changed 7.3.8-1.3"          # recorded hash was stale
    assert f"%define _zeta_inputs {bump.inputs_hash(d)}\n" in spec.read_text()
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1"]) == 0
    assert capsys.readouterr().out.strip() == "unchanged"
    assert bump.main([str(spec), "--tag", "cachyos-7.3.9-1"]) == 0
    assert capsys.readouterr().out.strip() == "changed 7.3.9-1.1"
    assert f"%define _zeta_inputs {bump.inputs_hash(d)}\n" in spec.read_text()


MODULES_SPEC = SPEC.replace("Name:", "%define _nv_ver 620.85.02\n%define _nv580_ver 580.196.07\n%define _zfs_ver 2.4.5\nName:")
VERSIONS = "nvidia=620.90.01,nvidia-580xx=580.196.07,zfs=2.4.5"


def test_set_modules_changes_versions_and_counts_as_a_change(tmp_path, capsys):
    out = bump.set_modules(MODULES_SPEC, {"nvidia": "620.90.01", "nvidia-580xx": "580.200.01", "zfs": "2.4.6"})
    assert "%define _nv_ver 620.90.01\n" in out
    assert "%define _nv580_ver 580.200.01\n" in out
    assert "%define _zfs_ver 2.4.6\n" in out
    d = kernel_dir(tmp_path, MODULES_SPEC.replace("Name:", "%define _zeta_inputs none\nName:"))
    spec = d / "kernel-zeta.spec"
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1"]) == 0
    capsys.readouterr()
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1", "--modules", "nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.5"]) == 0
    assert capsys.readouterr().out.strip() == "unchanged"
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1", "--modules", VERSIONS]) == 0
    assert capsys.readouterr().out.strip() == "changed 7.3.8-1.4"           # the macros are inside the inputs hash
    assert "%define _nv_ver 620.90.01\n" in spec.read_text()
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1", "--modules", VERSIONS]) == 0
    assert capsys.readouterr().out.strip() == "unchanged"


KMODSRC = "updates/45/x86_64/x/xorg-x11-drv-nvidia-580xx-kmodsrc-580.196.07-2.fc45.x86_64.rpm"


def test_modules_string_sets_where_the_580xx_source_rpm_is(tmp_path, capsys):
    # RPM Fusion moves the kmodsrc RPM on its own (rebuild -3, releases -> updates, a new Fedora):
    # bump.py follows it from userspace-versions.sh, and a move rebuilds the kernel
    spec_text = MODULES_SPEC.replace("Name:", f"%define _nv580_kmodsrc {KMODSRC}\n%define _zeta_inputs none\nName:")
    d = kernel_dir(tmp_path, spec_text)
    spec = d / "kernel-zeta.spec"
    same = f"nvidia=620.85.02,nvidia-580xx=580.196.07,zfs=2.4.5,nvidia-580xx-kmodsrc={KMODSRC}"
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1", "--modules", same]) == 0
    capsys.readouterr()
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1", "--modules", same]) == 0
    assert capsys.readouterr().out.strip() == "unchanged"
    moved = "updates/46/x86_64/x/xorg-x11-drv-nvidia-580xx-kmodsrc-580.196.07-3.fc46.x86_64.rpm"
    assert bump.main([str(spec), "--tag", "cachyos-7.3.8-1", "--modules", same.replace(KMODSRC, moved)]) == 0
    assert capsys.readouterr().out.strip() == "changed 7.3.8-1.4"
    assert f"%define _nv580_kmodsrc {moved}\n" in spec.read_text()
    assert f"%define _zeta_inputs {bump.inputs_hash(d)}\n" in spec.read_text()


def test_real_spec_takes_the_580xx_source_from_the_macro():
    spec = (Path(bump.__file__).parent / "kernel-zeta.spec").read_text()
    assert "Source11:       https://download1.rpmfusion.org/nonfree/fedora/%{_nv580_kmodsrc}\n" in spec
    value = next(l.split()[2] for l in spec.splitlines() if l.startswith("%define _nv580_kmodsrc "))
    nv580 = next(l.split()[2] for l in spec.splitlines() if l.startswith("%define _nv580_ver "))
    assert value.split("/")[0] in ("updates", "releases")
    assert f"/xorg-x11-drv-nvidia-580xx-kmodsrc-{nv580}-" in value and value.endswith(".x86_64.rpm")
