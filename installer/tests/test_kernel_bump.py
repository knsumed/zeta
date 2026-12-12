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
