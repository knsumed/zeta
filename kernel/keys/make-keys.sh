#!/bin/bash
# Make Zeta's two kernel signing keys, on your own computer, once.
#
#   kernel/keys/make-keys.sh OUTDIR              make the keys, upload them as GitHub Actions
#                                                secrets, copy the public parts into the installer
#                                                (installer/zeta_installer/keys/)
#   kernel/keys/make-keys.sh --no-upload OUTDIR  only make the keys
#
# Needs openssl, gpg, and for the upload gh (gh auth login). The private keys stay in OUTDIR:
# keep a copy of that directory offline (USB stick). Losing the Secure Boot key means every
# machine has to enrol a new one.
set -euo pipefail
umask 077

REPO=knsumed/zeta
upload=1
if [ "${1:-}" = "--no-upload" ]; then upload=0; shift; fi
out=${1:?usage: make-keys.sh [--no-upload] OUTDIR}
pub=$(cd "$(dirname "$0")/../../installer/zeta_installer" && pwd)/keys

if [ -e "$out/zeta-secureboot.key" ] || [ -e "$out/zeta-rpm.asc" ]; then
    echo "make-keys: keys already exist in $out, nothing done" >&2
    exit 1
fi
mkdir -p "$out"

# 1. Secure Boot: an X.509 code-signing certificate, enrolled with mokutil, used by sbsign
openssl req -new -x509 -newkey rsa:2048 -nodes -sha256 -days 7300 \
    -subj "/CN=Zeta Secure Boot/" \
    -addext "basicConstraints=critical,CA:FALSE" \
    -addext "keyUsage=digitalSignature" \
    -addext "extendedKeyUsage=codeSigning" \
    -keyout "$out/zeta-secureboot.key" -out "$out/zeta-secureboot.crt" 2>/dev/null
openssl x509 -in "$out/zeta-secureboot.crt" -outform der -out "$out/zeta-secureboot.der"

# 2. RPM signing: a GPG key without passphrase (the CI cannot type one)
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
trap 'rm -rf "$GNUPGHOME"' EXIT
gpg --batch --quiet --passphrase '' --quick-generate-key "Zeta kernel" rsa4096 sign 20y
gpg --batch --quiet --armor --export-secret-keys "Zeta kernel" > "$out/zeta-rpm.asc"
gpg --batch --quiet --armor --export "Zeta kernel" > "$out/RPM-GPG-KEY-zeta"
chmod 600 "$out/zeta-secureboot.key" "$out/zeta-rpm.asc"
chmod 644 "$out/zeta-secureboot.crt" "$out/zeta-secureboot.der" "$out/RPM-GPG-KEY-zeta"

if [ $upload = 1 ]; then
    gh secret set ZETA_SB_KEY -R "$REPO" < "$out/zeta-secureboot.key"
    gh secret set ZETA_SB_CERT -R "$REPO" < "$out/zeta-secureboot.crt"
    gh secret set ZETA_GPG_KEY -R "$REPO" < "$out/zeta-rpm.asc"
    mkdir -p "$pub"
    cp "$out/zeta-secureboot.der" "$out/RPM-GPG-KEY-zeta" "$pub/"
    echo "Secrets uploaded. Commit installer/zeta_installer/keys/ (the two public keys), then push."
fi
echo "Keys in $out. Keep a copy of that directory offline; never commit the .key or .asc files."
