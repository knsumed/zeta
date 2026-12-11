#!/bin/bash
# Build the Zeta live ISO. Run as root on Fedora (SELinux permissive):
#     sudo setenforce 0 && sudo ./iso/build-iso.sh [fedora-release]
# The result is out/zeta-<release>-x86_64.iso and must stay under 1.5 GB.
set -euo pipefail

here=$(cd "$(dirname "$0")/.." && pwd)
rel=${1:-$(rpm -E %fedora)}
out=$here/out
work=$(mktemp -d /var/tmp/zeta-build.XXXXXX)
max_bytes=1500000000
trap 'rm -rf "$work"' EXIT

[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
command -v livemedia-creator >/dev/null || dnf -y install lorax lorax-lmc-novirt anaconda-tui

# Embed the installer package in the kickstart, so the build needs no extra repository.
payload=$work/installer.b64
tar -cz -C "$here/installer" --exclude=__pycache__ zeta_installer | base64 -w 76 > "$payload"
awk -v f="$payload" '$0 == "@INSTALLER@" { while ((getline line < f) > 0) print line; next } { print }' \
    "$here/iso/zeta.ks.in" > "$work/zeta.ks"

rm -rf "$out"
livemedia-creator --make-iso --no-virt --ks "$work/zeta.ks" \
    --project Zeta --releasever "$rel" --volid "ZETA-$rel" \
    --iso-only --iso-name "zeta-$rel-x86_64.iso" \
    --resultdir "$out" --tmp "$work"

iso=$out/zeta-$rel-x86_64.iso
size=$(stat -c %s "$iso")
echo "$iso: $((size / 1000000)) MB"
if [ "$size" -gt "$max_bytes" ]; then
    echo "ISO is over the 1.5 GB limit" >&2
    exit 1
fi
