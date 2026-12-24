#!/bin/bash
# The part of launchpad-like-build.sh that runs inside the container, as root:
#   build-as-buildd.sh DSC OUT
# Builds the binary packages of a source package as Launchpad's builder does and copies them to OUT: from the source
# package alone, as a user whose HOME does not exist, with LANG and LC_ALL C.UTF-8, in a deep folder. The tests of the
# package run too. The caller has installed the Build-Depends and taken the network away.
set -euo pipefail

dsc=$(realpath "${1:?usage: $0 DSC OUT}")
out=$(realpath "${2:?usage: $0 DSC OUT}")
name=$(basename "${dsc}" .dsc)   # <source>_<version>
pkg=${name%%_*} version=${name#*_}
folder="/build/${pkg}-Q2xk7a"

useradd -u 2001 -M -d /sbuild-nonexistent buildd
mkdir -p "${folder}"
cp "${dsc}" "${folder}/"
# The files that the .dsc names, and no other that happens to lie beside it.
sed -n '/^Files:/,/^[^ ]/s/^ [0-9a-f]\{32\} [0-9]* //p' "${dsc}" | while read -r file; do
  cp "$(dirname "${dsc}")/${file}" "${folder}/"
done
chown -R buildd:buildd /build

setpriv --reuid=buildd --regid=buildd --clear-groups \
  env -i PATH=/usr/bin:/bin HOME=/sbuild-nonexistent LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    DEB_BUILD_OPTIONS="${DEB_BUILD_OPTIONS:-}" \
  bash -euo pipefail -c '
    cd "$1"
    dpkg-source -x "$2.dsc" source >/dev/null
    mv source "$3"
    cd "$3"
    dpkg-buildpackage -us -uc -b
  ' build "${folder}" "${name}" "${pkg}-${version}"

ls -l "${folder}/"*.deb
cp "${folder}/"*.deb "${out}/"
