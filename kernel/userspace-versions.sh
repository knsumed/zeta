#!/bin/bash
# userspace-versions.sh RELEASEVER: print the newest NVIDIA, NVIDIA 580xx and ZFS versions that
# RPM Fusion and OpenZFS ship for Fedora RELEASEVER, as "nvidia=X,nvidia-580xx=Y,zfs=Z" (the
# argument of bump.py --modules). Runs as root in a fedora:RELEASEVER container.
set -euo pipefail
rel=${1:?usage: userspace-versions.sh RELEASEVER}

dnf -y -q install "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$rel.noarch.rpm" \
    "https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-$rel.noarch.rpm" >/dev/null
# the release package is renamed with each OpenZFS signing key; take the name the docs give now
docs="https://raw.githubusercontent.com/openzfs/openzfs-docs/master/docs/Getting%20Started/Fedora/index.rst"
zrel=$(curl -fsSL "$docs" | grep -o 'zfs-release-[0-9]*-[0-9]*' | head -1)
[ -n "$zrel" ] || { echo "userspace-versions: no zfs-release name in the OpenZFS docs" >&2; exit 1; }
dnf -y -q install "https://zfsonlinux.org/fedora/$zrel.fc$rel.noarch.rpm" >/dev/null

latest() {
    local v
    v=$(dnf -q repoquery --latest-limit 1 --qf '%{version}\n' "$1" | sort -V | tail -1)
    [ -n "$v" ] || { echo "userspace-versions: no $1 in the repositories" >&2; exit 1; }
    echo "$v"
}
echo "nvidia=$(latest xorg-x11-drv-nvidia),nvidia-580xx=$(latest xorg-x11-drv-nvidia-580xx),zfs=$(latest zfs)"
