"""kernel-zeta: its dnf repository, its keys, and who can run it.

The public keys come from kernel/keys/make-keys.sh, which copies them into KEYS; until they are
there, kernel-zeta is not published and the Zeta kernel cannot be chosen.
"""
import secrets
import subprocess
from pathlib import Path

KEYS = Path(__file__).parent / "keys"
REPO_FILE = "/etc/yum.repos.d/zeta-kernel.repo"
GPG_KEY_PATH = "/etc/pki/rpm-gpg/RPM-GPG-KEY-zeta"
SB_CERT_PATH = "/etc/pki/zeta/zeta-secureboot.der"
AKMODS_CERT = "/etc/pki/akmods/certs/public_key.der"
DKMS_CERT = "/var/lib/dkms/mok.pub"
DONE_FLAG = "/var/lib/zeta/kernel-default-done"
SERVICE = "zeta-kernel-default.service"
LDSO = "/usr/lib64/ld-linux-x86-64.so.2"


def gpg_key() -> Path:
    return KEYS / "RPM-GPG-KEY-zeta"


def sb_cert() -> Path:
    return KEYS / "zeta-secureboot.der"


def published() -> bool:
    return gpg_key().is_file() and sb_cert().is_file()


def repo_file() -> str:
    return ("[zeta-kernel]\n"
            "name=Zeta kernel (kernel-zeta) - Fedora $releasever\n"
            "baseurl=https://knsumed.github.io/zeta/repo/kernel/fedora-$releasever-x86_64/\n"
            "enabled=1\n"
            "gpgcheck=1\n"
            "repo_gpgcheck=0\n"
            f"gpgkey=file://{GPG_KEY_PATH}\n")


def service() -> str:
    return ("[Unit]\n"
            "Description=Boot kernel-zeta by default once its Secure Boot key is enrolled\n"
            f"ConditionPathExists=!{DONE_FLAG}\n"
            "After=local-fs.target\n\n"
            "[Service]\n"
            "Type=oneshot\n"
            "ExecStart=/usr/bin/zeta kernel --activate\n\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n")


def x86_64_v3(ldso_help: str) -> bool:
    """From `ld.so --help`, which marks the levels this CPU supports."""
    return "x86-64-v3 (supported" in ldso_help


def ldso_help() -> str:
    try:
        return subprocess.run([LDSO, "--help"], capture_output=True, text=True).stdout
    except OSError:
        return ""


def default_kernel(help_text: str) -> str:
    return "zeta" if published() and x86_64_v3(help_text) else "fedora"


def secure_boot_on(sb_state: str) -> bool:
    return "SecureBoot enabled" in sb_state


def live_secure_boot() -> bool:
    try:
        return secure_boot_on(subprocess.run(["mokutil", "--sb-state"], capture_output=True, text=True).stdout)
    except OSError:
        return False


def mok_password() -> str:
    """Typed once in MokManager, which reads a US keyboard: digits are where they are on most layouts."""
    return "".join(secrets.choice("0123456789") for _ in range(8))
