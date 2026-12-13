#!/bin/bash
# check-config.sh .config: print every option of the Zeta design missing from a built kernel
# config, and exit 1 if any is.
cfg=${1:?usage: check-config.sh .config}
missing=0
while read -r want; do
    if ! grep -qxF "$want" "$cfg"; then
        echo "missing: $want"
        missing=1
    fi
done <<'WANT'
CONFIG_SCHED_BORE=y
CONFIG_SCHED_CLASS_EXT=y
CONFIG_HZ_1000=y
CONFIG_HZ=1000
CONFIG_X86_64_VERSION=3
CONFIG_LTO_CLANG_THIN=y
CONFIG_PREEMPT_DYNAMIC=y
CONFIG_PREEMPT=y
CONFIG_TCP_CONG_BBR3=y
CONFIG_DEFAULT_BBR3=y
CONFIG_DEFAULT_TCP_CONG="bbr3"
CONFIG_SECURITY_LOCKDOWN_LSM_EARLY=y
CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT=y
CONFIG_LRU_GEN=y
CONFIG_LRU_GEN_ENABLED=y
CONFIG_MODULE_SIG=y
CONFIG_SECONDARY_TRUSTED_KEYRING=y
CONFIG_INTEGRITY_PLATFORM_KEYRING=y
CONFIG_INTEGRITY_MACHINE_KEYRING=y
CONFIG_LOAD_UEFI_KEYS=y
CONFIG_LOGO=y
CONFIG_LOGO_LINUX_CLUT224=y
WANT
exit $missing
