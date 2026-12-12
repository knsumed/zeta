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
    before = sorted(p.name for p in (KERNEL / "keys").iterdir())
    out = tmp_path / "keys"
    r = sh("bash", str(KERNEL / "keys/make-keys.sh"), "--no-upload", str(out))
    assert r.returncode == 0, r.stderr
    subject = sh("openssl", "x509", "-in", str(out / "zeta-secureboot.crt"), "-noout", "-subject").stdout
    assert "CN = Zeta Secure Boot" in subject
    assert sh("openssl", "x509", "-inform", "der", "-in", str(out / "zeta-secureboot.der"), "-noout").returncode == 0
    purpose = sh("openssl", "x509", "-in", str(out / "zeta-secureboot.crt"), "-noout", "-ext", "extendedKeyUsage").stdout
    assert "Code Signing" in purpose
    shown = sh("gpg", "--show-keys", "--with-colons", str(out / "RPM-GPG-KEY-zeta")).stdout
    assert shown.count("\npub:") + shown.startswith("pub:") == 1 and "Zeta kernel" in shown
    for private in ("zeta-secureboot.key", "zeta-rpm.asc"):
        assert (out / private).stat().st_mode & 0o777 == 0o600
    assert "PRIVATE KEY" in (out / "zeta-rpm.asc").read_text()
    assert sorted(p.name for p in (KERNEL / "keys").iterdir()) == before


@need("openssl", "gpg")
def test_make_keys_never_overwrites(tmp_path):
    out = tmp_path / "keys"
    assert sh("bash", str(KERNEL / "keys/make-keys.sh"), "--no-upload", str(out)).returncode == 0
    key = (out / "zeta-secureboot.key").read_text()
    r = sh("bash", str(KERNEL / "keys/make-keys.sh"), "--no-upload", str(out))
    assert r.returncode != 0 and "already" in r.stderr
    assert (out / "zeta-secureboot.key").read_text() == key
