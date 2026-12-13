#!/bin/bash
# publish.sh RPMDIR RELEASEVER TAG PAGESDIR: write the dnf repository metadata for the RPMs of
# RPMDIR into PAGESDIR/repo/kernel/fedora-RELEASEVER-x86_64/. The RPMs themselves are served by
# the GitHub Release TAG; nothing else in PAGESDIR (the site) is touched.
# Also writes versions.json next to repodata/: {"zeta": {"kernel": VR, "nvidia": X,
# "nvidia-580xx": Y, "zfs": Z}}, the versions `zeta update` locks userspace to.
# Needs rpm, createrepo_c and python3.
set -euo pipefail
rpms=${1:?usage: publish.sh RPMDIR RELEASEVER TAG PAGESDIR}
rel=${2:?} tag=${3:?} pages=${4:?}
out=$pages/repo/kernel/fedora-$rel-x86_64
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
find "$rpms" -name "*.fc$rel.*.rpm" -exec cp {} "$stage"/ \;
[ -n "$(ls "$stage")" ] || { echo "publish: no fc$rel RPMs in $rpms" >&2; exit 1; }

# the versions of this set: the kernel's VERSION-RELEASE, and each module package's provide
core=$(ls "$stage"/*-core-[0-9]*.rpm | grep -v modules-core | head -1)
versions="kernel=$(rpm -qp --qf '%{VERSION}-%{RELEASE}' "$core")"
for f in "$stage"/*.rpm; do
    p=$(rpm -qp --provides "$f")
    for pair in nvidia-580xx-kmod:nvidia-580xx nvidia-kmod:nvidia zfs-kmod:zfs; do
        v=$(sed -n "s/^${pair%%:*} = //p" <<< "$p" | head -1 | sed 's/^[0-9]*://; s/-[^-]*$//')
        if [ -n "$v" ]; then versions+=",${pair#*:}=$v"; break; fi
    done
done
rm -rf "$out"
mkdir -p "$out"
createrepo_c -q --baseurl "https://github.com/knsumed/zeta/releases/download/$tag/" -o "$out" "$stage"
python3 -I - "$versions" "$out/versions.json" <<'PY'
import json, sys
pairs, dest = sys.argv[1:]
zeta = dict(kv.split("=", 1) for kv in pairs.split(","))
with open(dest, "w") as f:
    json.dump({"zeta": zeta}, f, indent=2, sort_keys=True)
    f.write("\n")
PY
echo "publish: $(ls "$stage"/*.rpm | wc -l) packages listed in $out, versions $versions"
