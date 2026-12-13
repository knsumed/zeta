#!/bin/bash
# version-gate.sh RPMDIR "nvidia=X,nvidia-580xx=Y,zfs=Z": exit 0 only if the module packages of
# RPMDIR carry exactly the userspace versions given (the last line of userspace-versions.sh).
# A module package is known by what it provides: nvidia-580xx-kmod (nvidia-580xx), else
# nvidia-kmod (nvidia), zfs-kmod (zfs); the epoch is left out of the comparison. Every key must
# have its package and every package its key: a mismatch holds the publication. Other keys
# (nvidia-580xx-kmodsrc, where the 580xx source comes from) are not versions and are ignored.
set -euo pipefail
rpms=${1:?usage: version-gate.sh RPMDIR \"nvidia=X,nvidia-580xx=Y,zfs=Z\"}
want=${2:-}
[ -n "$want" ] || { echo "usage: version-gate.sh RPMDIR \"nvidia=X,nvidia-580xx=Y,zfs=Z\"" >&2; exit 2; }

declare -A expected found from
IFS=, read -ra pairs <<< "$want"
for kv in "${pairs[@]}"; do
    [[ $kv == *=?* ]] || { echo "version-gate: bad entry '$kv' in '$want'" >&2; exit 2; }
    case ${kv%%=*} in nvidia|nvidia-580xx|zfs) expected[${kv%%=*}]=${kv#*=};; esac
done

# version of a provide "NAME = [E:]V[-R]" -> V
provided() { sed -n "s/^$1 = \(.*\)$/\1/p" <<< "$2" | head -1 | sed 's/^[0-9]*://; s/-[^-]*$//'; }

while IFS= read -r -d '' rpm; do
    provides=$(rpm -qp --provides "$rpm" 2>/dev/null)
    key='' ver=''
    if v=$(provided nvidia-580xx-kmod "$provides") && [ -n "$v" ]; then key=nvidia-580xx ver=$v
    elif v=$(provided nvidia-kmod "$provides") && [ -n "$v" ]; then key=nvidia ver=$v
    elif v=$(provided zfs-kmod "$provides") && [ -n "$v" ]; then key=zfs ver=$v
    fi
    [ -n "$key" ] || continue
    if [ -n "${found[$key]:-}" ] && [ "${found[$key]}" != "$ver" ]; then
        echo "version-gate: two $key versions: ${found[$key]} (${from[$key]}) and $ver ($(basename "$rpm"))" >&2
        exit 1
    fi
    found[$key]=$ver from[$key]=$(basename "$rpm")
done < <(find "$rpms" -name '*.rpm' ! -name '*.src.rpm' -print0 | sort -z)

bad=0
for key in "${!found[@]}"; do
    if [ -z "${expected[$key]:-}" ]; then
        echo "version-gate: $key ${found[$key]} in ${from[$key]}, but no userspace version for $key" >&2; bad=1
    elif [ "${expected[$key]}" != "${found[$key]}" ]; then
        echo "version-gate: $key ${found[$key]} in ${from[$key]}, userspace has ${expected[$key]}" >&2; bad=1
    else
        echo "version-gate: $key ${found[$key]} matches userspace"
    fi
done
for key in "${!expected[@]}"; do
    [ -n "${found[$key]:-}" ] || { echo "version-gate: no $key module package for userspace ${expected[$key]}" >&2; bad=1; }
done
exit $bad
