"""zeta-logo and zeta refresh, run against a fake installed system in a temporary directory."""
import json

import pytest

from zeta_installer import branding, install, logo, rebrand
from zeta_installer.config import DEFAULTS


@pytest.fixture
def system(tmp_path):
    """An installed Zeta (GRUB, boot theme on), built from the installer's own Write actions."""
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x", desktop="kde")
    for step in install.plan(cfg, "45"):
        for a in step.actions:
            if isinstance(a, install.Write) and a.path.startswith(install.ROOT):
                p = tmp_path / a.path[len(install.ROOT) + 1:]
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(a.content)
    (tmp_path / "etc/default/grub").write_text(branding.default_grub(cfg) + "GRUB_EXTRA=kept\n")
    ran = []
    return tmp_path, ran, lambda cmd: ran.append(cmd) or 0


def read(root, path):
    return (root / path.lstrip("/")).read_text()


def test_install_records_the_branding_and_ships_the_commands():
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x")
    plan = install.plan(cfg, "45")
    writes = {a.path: a.content for s in plan for a in s.actions if isinstance(a, install.Write)}
    copies = {a.dst for s in plan for a in s.actions if isinstance(a, install.Copy)}
    state = json.loads(writes["/mnt/zeta" + rebrand.STATE])
    assert state == {"distro_name": "Zeta", "logo": "scythe-medium", "theme": "dark", "boot_theme": "logo", "os_id": "zeta",
                     "kernel": "fedora", "display_manager": "auto", "desktops": []}
    assert "/mnt/zeta/usr/bin/zeta-name" not in writes
    for cmd in ("zeta-logo", "zeta"):
        assert f"/mnt/zeta/usr/bin/{cmd}" in writes
    assert "/mnt/zeta/usr/lib/zeta/zeta_installer/rebrand.py" in copies
    assert "/mnt/zeta/usr/lib/zeta/zeta_installer/art/scythe-large.txt" in copies
    assert "/mnt/zeta/usr/lib/zeta/zeta_installer/tools.py" in copies
    assert "/mnt/zeta/usr/lib/zeta/zeta_installer/assets/login-light.png" in copies
    assert any("chmod 755 /mnt/zeta/usr/bin/zeta-logo /mnt/zeta/usr/bin/zeta" in a.sh
               for s in plan for a in s.actions if isinstance(a, install.Cmd))


def test_zeta_logo_changes_the_size(system, capsys):
    root, ran, run = system
    assert rebrand.logo_main(["large"], root=root, run=run) == 0
    assert read(root, branding.LOGO_TXT) == logo.render("scythe-large", "Zeta") + "\n"
    assert read(root, "/etc/issue").startswith(logo.render("scythe-large", "Zeta"))
    assert json.loads(read(root, rebrand.STATE))["logo"] == "scythe-large"
    assert rebrand.logo_main(["none"], root=root, run=run) == 0
    assert read(root, branding.LOGO_TXT) == "Z E T A\n"


def test_zeta_logo_without_argument_lists_the_sizes(system, capsys):
    root, ran, run = system
    assert rebrand.logo_main([], root=root, run=run) == 0
    out = capsys.readouterr().out
    assert "small" in out and "large" in out and "* medium" in out
    assert rebrand.logo_main(["huge"], root=root, run=run) == 2


def test_zeta_help_lists_the_commands(system, capsys):
    root, ran, run = system
    for args in ([], ["--help"], ["-h"], ["help"]):
        assert rebrand.zeta_main(args, root=root, run=run) == 0
        out = capsys.readouterr().out
        assert "zeta-logo" in out and "zeta name" not in out and "--version" in out
    assert rebrand.zeta_main(["--version"], root=root, run=run) == 0
    assert capsys.readouterr().out.strip() == "Zeta 0.1.0"
    assert rebrand.zeta_main(["frobnicate"], root=root, run=run) == 2


def test_zeta_dispatches_to_the_commands(system, capsys):
    root, ran, run = system
    assert rebrand.zeta_main(["logo", "small"], root=root, run=run) == 0
    assert json.loads(read(root, rebrand.STATE))["logo"] == "scythe-small"
    assert rebrand.zeta_main(["name", "Nova"], root=root, run=run) == 2      # removed


def test_install_ships_the_zeta_command():
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x")
    plan = install.plan(cfg, "45")
    writes = {a.path: a.content for s in plan for a in s.actions if isinstance(a, install.Write)}
    assert "zeta_main" in writes["/mnt/zeta/usr/bin/zeta"]
    assert any("chmod 755" in a.sh and "/mnt/zeta/usr/bin/zeta " in a.sh + " "
               for s in plan for a in s.actions if isinstance(a, install.Cmd))


def test_zeta_refresh_repairs_the_identity_after_a_generic_release_update(system):
    """dnf replaces /etc/os-release and /etc/issue with Generic ones whenever generic-release-common
    is updated (an upgrade to the next Fedora, or a plain update); zeta refresh puts Zeta back."""
    root, ran, run = system
    # a system installed with another name (before the name question was removed) keeps it
    state = json.loads(read(root, rebrand.STATE))
    (root / rebrand.STATE.lstrip("/")).write_text(json.dumps(dict(state, distro_name="Nova")))
    (root / "usr/lib").mkdir(parents=True, exist_ok=True)
    (root / "usr/lib/os-release").write_text('NAME=Generic\nID=generic\nVERSION_ID=46\nPRETTY_NAME="Generic 46 (Generic)"\n')
    (root / "etc/os-release").unlink()
    (root / "etc/os-release").symlink_to("../usr/lib/os-release")
    (root / "etc/issue").write_text("\\S\nKernel \\r on an \\m (\\l)\n")
    entries = root / "boot/loader/entries"
    entries.mkdir(parents=True)
    (entries / "abc-7.1.fc46.x86_64.conf").write_text("title Generic 46 (Generic) (7.1.fc46.x86_64)\nversion 7.1\n")
    (entries / "abc-7.0.fc45.x86_64.conf").write_text("title Nova 45 (7.0.fc45.x86_64)\nversion 7.0\n")

    assert rebrand.zeta_main(["refresh"], root=root, run=run, fedora=lambda: "46") == 0
    osr = root / "etc/os-release"
    assert not osr.is_symlink() and "Generic" not in osr.read_text()
    lines = osr.read_text().splitlines()
    assert 'NAME="Nova"' in lines and "VERSION_ID=46" in lines and 'PRETTY_NAME="Nova 46"' in lines
    assert "Generic" in (root / "usr/lib/os-release").read_text()      # the package's own file is left alone
    assert "N O V A" in read(root, "/etc/issue")
    assert "releasever = 46" in read(root, "/etc/dnf/plugins/copr.vendor.conf")
    assert (entries / "abc-7.1.fc46.x86_64.conf").read_text().startswith("title Nova 46 (7.1.fc46.x86_64)\n")
    assert (entries / "abc-7.0.fc45.x86_64.conf").read_text().startswith("title Nova 45 (7.0.fc45.x86_64)\n")


def test_install_ships_the_kernel_repo_code_and_the_published_keys(tmp_path, monkeypatch):
    from zeta_installer import kernel_repo
    cfg = dict(DEFAULTS, disk="/dev/vda", username="ana", password="x")
    lib = "/mnt/zeta/usr/lib/zeta/zeta_installer/"
    monkeypatch.setattr(kernel_repo, "KEYS", tmp_path)
    copies = {a.dst for s in install.plan(cfg, "45") for a in s.actions if isinstance(a, install.Copy)}
    assert lib + "kernel_repo.py" in copies and not any("/keys/" in c for c in copies)
    (tmp_path / "zeta-secureboot.der").write_bytes(b"c")
    (tmp_path / "RPM-GPG-KEY-zeta").write_text("k")
    copies = {a.dst: a.src for s in install.plan(cfg, "45") for a in s.actions if isinstance(a, install.Copy)}
    assert copies[lib + "keys/zeta-secureboot.der"] == str(tmp_path / "zeta-secureboot.der")


def test_help_names_the_zeta_kernel(capsys):
    rebrand.zeta_main(["--help"])
    assert "zeta, fedora, lts, cachyos or xanmod" in capsys.readouterr().out
