#!/bin/bash
# boot-test.sh RPMDIR RELEASEVER: boot the kernel RPMs of RPMDIR in a minimal Fedora, in QEMU.
#
# Exit 0 only if the system reaches multi-user.target with that kernel, loads a signed module
# and prints "ZETA-BOOT-OK <uname -r> modprobe=ok" on the serial console within TIMEOUT
# seconds (default 600). Uses KVM when /dev/kvm exists, else TCG (slow: raise TIMEOUT).
# Runs as root in a Fedora container with dnf, dracut, e2fsprogs and qemu-system-x86.
# BREAK=1 boots a truncated copy of the kernel image, to check that a kernel that does not boot
# fails the test.
set -euo pipefail
rpms=$(cd "${1:?usage: boot-test.sh RPMDIR RELEASEVER}" && pwd)
rel=${2:?usage: boot-test.sh RPMDIR RELEASEVER}
timeout=${TIMEOUT:-600}
work=$(mktemp -d /var/tmp/boot-test.XXXX)
root=$work/root
log=${LOG:-$work/serial.log}

core=$(ls "$rpms"/*-core-[0-9]*.rpm | grep -v modules-core | head -1)
kver=$(rpm -qp --provides "$core" | sed -n 's/^kernel-uname-r = //p' | head -1)
[ -n "$kver" ] || { echo "boot-test: no kernel-uname-r in $core" >&2; exit 2; }
echo "boot-test: $kver"

# the system: @core, then the kernel without its scriptlets (kernel-install needs a running
# system; the initramfs is made below)
mkdir -p "$root"
dnf=(dnf -y -q --installroot="$root" --use-host-config --releasever="$rel" --setopt=install_weak_deps=False --nogpgcheck)
"${dnf[@]}" install @core >/dev/null
"${dnf[@]}" --setopt=tsflags=noscripts install $(ls "$rpms"/*.rpm | grep -v -e devel -e debug) >/dev/null
depmod -b "$root" "$kver"

# the marker, printed once multi-user.target is reached, then power off
cat > "$root/etc/systemd/system/zeta-boot-ok.service" <<EOF
[Unit]
Description=Report a successful boot to the boot test
After=multi-user.target
[Service]
Type=oneshot
ExecStart=/bin/sh -c 'm=fail; modprobe btrfs && m=ok; echo "ZETA-BOOT-OK \$(uname -r) modprobe=\$m" > /dev/ttyS0; systemctl poweroff'
[Install]
WantedBy=multi-user.target
EOF
ln -sf /etc/systemd/system/zeta-boot-ok.service "$root/etc/systemd/system/multi-user.target.wants/zeta-boot-ok.service"
echo "/dev/vda / ext4 defaults 0 1" > "$root/etc/fstab"
systemctl --root="$root" set-default multi-user.target >/dev/null 2>&1

# an initramfs from the target's modules, then the disk image (no loop device needed)
dracut -q --force --no-hostonly --kver "$kver" --kmoddir "$root/lib/modules/$kver" \
    --add-drivers "virtio_blk virtio_pci ext4" "$work/initrd.img"
vmlinuz=$work/vmlinuz
cp "$root/lib/modules/$kver/vmlinuz" "$vmlinuz"
[ "${BREAK:-0}" = 1 ] && truncate -s 2M "$vmlinuz"
truncate -s 4G "$work/disk.raw"
mkfs.ext4 -q -F -d "$root" "$work/disk.raw"

accel=(-accel tcg -cpu max)
[ -e /dev/kvm ] && accel=(-accel kvm -cpu host)
: > "$log"
timeout "$timeout" qemu-system-x86_64 "${accel[@]}" -m 2G -smp 2 -nographic -no-reboot \
    -kernel "$vmlinuz" -initrd "$work/initrd.img" \
    -drive file="$work/disk.raw",format=raw,if=virtio \
    -append "root=/dev/vda rw console=ttyS0 selinux=0 panic=-1 module.sig_enforce=1" \
    -serial file:"$log" -monitor none -display none >/dev/null 2>&1 || true

rm -rf "$work/disk.raw" "$root"
if grep -q "ZETA-BOOT-OK $kver modprobe=ok" "$log"; then
    echo "boot-test: OK, $kver booted and loaded a module"
    exit 0
fi
echo "boot-test: FAILED, last console lines:" >&2
tail -20 "$log" >&2
exit 1
