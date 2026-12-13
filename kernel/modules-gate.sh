#!/bin/bash
# modules-gate.sh RPMDIR RELEASEVER: build ZFS (DKMS, OpenZFS repository) and the NVIDIA driver
# (akmod, RPM Fusion) against the kernel of RPMDIR. Exit 0 only if both modules are built: a
# kernel they cannot build for yet is held back (see the design, "Modules gate").
# Runs as root in a fedora:RELEASEVER container.
set -euo pipefail
rpms=$(cd "${1:?usage: modules-gate.sh RPMDIR RELEASEVER}" && pwd)
rel=${2:?}
devel=$(ls "$rpms"/*-devel-[0-9]*.rpm | grep -v matched | head -1)
kver=$(rpm -qp --provides "$devel" | sed -n 's/^kernel-devel-uname-r = //p' | head -1)
echo "modules-gate: $kver"

dnf -y -q install "$devel" dkms akmods kmodtool rpm-build >/dev/null
# the kernel itself, which the built kmod packages require (its scriptlets need a running system)
dnf -y -q --setopt=tsflags=noscripts install $(ls "$rpms"/*-core-[0-9]*.rpm "$rpms"/*-modules-[0-9]*.rpm) >/dev/null
mkdir -p "/lib/modules/$kver"
ln -sfn "/usr/src/kernels/$kver" "/lib/modules/$kver/build"

# ZFS
# the release package is renamed with each OpenZFS signing key; take the name the docs give now
docs="https://raw.githubusercontent.com/openzfs/openzfs-docs/master/docs/Getting%20Started/Fedora/index.rst"
zrel=$(curl -fsSL "$docs" | grep -o 'zfs-release-[0-9]*-[0-9]*' | head -1)
[ -n "$zrel" ] || { echo "modules-gate: no zfs-release name in the OpenZFS docs" >&2; exit 1; }
dnf -y -q install "https://zfsonlinux.org/fedora/$zrel.fc$rel.noarch.rpm" >/dev/null
dnf -y -q install --setopt=tsflags=noscripts zfs-dkms >/dev/null
zver=$(rpm -q --qf '%{VERSION}' zfs-dkms)
zfs=fail
# noscripts skipped the package's own "dkms add"
dkms add -m zfs -v "$zver" >/dev/null 2>&1 || true
if dkms install --no-depmod -m zfs -v "$zver" -k "$kver" > /tmp/zfs.log 2>&1 && \
   find "/lib/modules/$kver" -name 'zfs.ko*' | grep -q .; then zfs=ok; fi

# NVIDIA
dnf -y -q install "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$rel.noarch.rpm" \
    "https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-$rel.noarch.rpm" >/dev/null
dnf -y -q install --setopt=tsflags=noscripts akmod-nvidia >/dev/null
nvidia=fail
if akmods --force --kernels "$kver" > /tmp/nvidia.log 2>&1 && \
   find "/lib/modules/$kver" -name 'nvidia.ko*' | grep -q .; then nvidia=ok; fi

echo "modules-gate: zfs $zver: $zfs, nvidia $(rpm -q --qf '%{VERSION}' akmod-nvidia): $nvidia"
[ $zfs = ok ] || tail -30 /tmp/zfs.log
[ $nvidia = ok ] || { tail -30 /tmp/nvidia.log; cat /var/cache/akmods/nvidia/*.failed.log 2>/dev/null | tail -30; }
[ $zfs = ok ] && [ $nvidia = ok ]
