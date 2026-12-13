#!/bin/bash
# boot-test.sh RPMDIR RELEASEVER: boot the kernel RPMs of RPMDIR in a minimal Fedora, in QEMU.
#
# Exit 0 only if the system reaches multi-user.target with that kernel under
# module.sig_enforce=1, loads a signed module, ZFS, and both NVIDIA flavours, and prints
# "ZETA-BOOT-OK <uname -r> modprobe=ok zfs=ok nvidia=ok|nogpu nvidia-580xx=ok|nogpu" on the
# serial console within TIMEOUT seconds (default 600). "nogpu": the module loaded (its signature
# and symbols are good) but refused to bind with "No such device", as it does with no NVIDIA GPU.
# nvidia-open is installed; the 580xx modules (which conflict with it) are only unpacked into
# their own directory and loaded with insmod. Uses KVM when /dev/kvm exists, else TCG (slow:
# raise TIMEOUT).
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
"${dnf[@]}" --setopt=tsflags=noscripts install $(ls "$rpms"/*.rpm | grep -v -e devel -e debug -e nvidia-580xx) >/dev/null
legacy=$(ls "$rpms"/*-nvidia-580xx-[0-9]*.rpm 2>/dev/null | head -1 || true)
[ -n "$legacy" ] || { echo "boot-test: no nvidia-580xx RPM in $rpms" >&2; exit 2; }
(cd "$root" && rpm2cpio "$legacy" | cpio -idm --quiet)
# modprobe nvidia: the open one; the 580xx one is loaded by path
mkdir -p "$root/etc/depmod.d"
echo "search nvidia built-in" > "$root/etc/depmod.d/zeta-boot-test.conf"
depmod -b "$root" "$kver"

# load a module: ok, nogpu (loaded, but no device to bind: "No such device"), or fail
cat > "$root/usr/local/bin/zeta-try-module" <<'EOF'
#!/bin/sh
out=$("$@" 2>&1) && { echo ok; exit; }
echo "$out" > /dev/ttyS0
case $out in *"No such device"*) echo nogpu;; *) echo fail;; esac
EOF
chmod 755 "$root/usr/local/bin/zeta-try-module"

# the marker, printed once multi-user.target is reached, then power off
cat > "$root/etc/systemd/system/zeta-boot-ok.service" <<EOF
[Unit]
Description=Report a successful boot to the boot test
After=multi-user.target
[Service]
Type=oneshot
ExecStart=/bin/sh -c 'm=fail; modprobe btrfs && m=ok; z=fail; modprobe zfs && z=ok; \
    n=\$(/usr/local/bin/zeta-try-module modprobe nvidia); \
    l=\$(/usr/local/bin/zeta-try-module insmod /lib/modules/\$(uname -r)/nvidia-580xx/nvidia.ko*); \
    echo "ZETA-BOOT-OK \$(uname -r) modprobe=\$m zfs=\$z nvidia=\$n nvidia-580xx=\$l" > /dev/ttyS0; systemctl poweroff'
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
grep -a "ZETA-BOOT-OK" "$log" || true
if grep -Eq "ZETA-BOOT-OK $kver modprobe=ok zfs=ok nvidia=(ok|nogpu) nvidia-580xx=(ok|nogpu)" "$log"; then
    echo "boot-test: OK, $kver booted and loaded signed modules, ZFS and NVIDIA"
    exit 0
fi
echo "boot-test: FAILED, last console lines:" >&2
tail -20 "$log" >&2
exit 1
