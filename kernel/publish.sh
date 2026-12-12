#!/bin/bash
# publish.sh RPMDIR RELEASEVER TAG PAGESDIR: write the dnf repository metadata for the RPMs of
# RPMDIR into PAGESDIR/repo/kernel/fedora-RELEASEVER-x86_64/. The RPMs themselves are served by
# the GitHub Release TAG; nothing else in PAGESDIR (the site) is touched.
set -euo pipefail
rpms=${1:?usage: publish.sh RPMDIR RELEASEVER TAG PAGESDIR}
rel=${2:?} tag=${3:?} pages=${4:?}
out=$pages/repo/kernel/fedora-$rel-x86_64
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
find "$rpms" -name "*.fc$rel.*.rpm" -exec cp {} "$stage"/ \;
[ -n "$(ls "$stage")" ] || { echo "publish: no fc$rel RPMs in $rpms" >&2; exit 1; }
rm -rf "$out"
mkdir -p "$out"
createrepo_c -q --baseurl "https://github.com/knsumed/zeta/releases/download/$tag/" -o "$out" "$stage"
echo "publish: $(ls "$stage" | wc -l) packages listed in $out"
