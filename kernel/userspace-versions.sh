#!/bin/bash
# userspace-versions.sh RELEASEVER: print the newest NVIDIA, NVIDIA 580xx and ZFS versions that
# RPM Fusion and OpenZFS ship for Fedora RELEASEVER, as
# "nvidia=X,nvidia-580xx=Y,zfs=Z,nvidia-580xx-kmodsrc=PATH" (the argument of bump.py --modules).
# PATH is where RPM Fusion keeps the newest xorg-x11-drv-nvidia-580xx-kmodsrc RPM (the 580xx
# source), relative to https://download1.rpmfusion.org/nonfree/fedora/, e.g.
# updates/45/x86_64/x/xorg-x11-drv-nvidia-580xx-kmodsrc-580.196.07-2.fc45.x86_64.rpm: its tree
# (releases or updates), Fedora release and package release change on their own.
# Runs as root in a fedora:RELEASEVER container.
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
nv580=$(latest xorg-x11-drv-nvidia-580xx)
kmodsrc=$(dnf -q repoquery --latest-limit 1 --location xorg-x11-drv-nvidia-580xx-kmodsrc | sort -V | tail -1 |
    sed 's#^.*/nonfree/fedora/##')
case $kmodsrc in
    releases/*/xorg-x11-drv-nvidia-580xx-kmodsrc-"$nv580"-*.rpm|updates/*/xorg-x11-drv-nvidia-580xx-kmodsrc-"$nv580"-*.rpm) ;;
    *) echo "userspace-versions: no xorg-x11-drv-nvidia-580xx-kmodsrc $nv580 in RPM Fusion (got '$kmodsrc')" >&2; exit 1;;
esac
echo "nvidia=$(latest xorg-x11-drv-nvidia),nvidia-580xx=$nv580,zfs=$(latest zfs),nvidia-580xx-kmodsrc=$kmodsrc"
