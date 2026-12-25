#!/bin/bash
# Build a CaramOS source package the way Launchpad's PPA builder does, inside a plain Ubuntu container:
#   .github/scripts/launchpad-like-build.sh TREE [PACKAGE] [OUT]
#   .github/scripts/launchpad-like-build.sh SOURCE.dsc [OUT]
# TREE holds packages/PACKAGE from `git archive`; PACKAGE defaults to caramos-ota. It is built with the tools below and
# nothing else, which is all that these packages need. SOURCE.dsc is what `make source` of any package made, with its
# _source.changes beside it; its Build-Depends are installed first, into an image of its own that starts from
# build-essential and fakeroot alone, as Launchpad's chroot does: a Build-Depends that the .dsc lacks fails here too.
# The changelog says for which series the package is, and the container is of that series. With OUT, the built .deb files
# are copied there. With LINTIAN=1, lintian runs on the source package and the .deb files and fails on any error (E:) or
# warning (W:) that no lintian-overrides file overrides (TC-PKG-03); with LINTIAN=errors on errors alone.
# Launchpad builds the source package (no git, no submodule, no config/), without network, as a user whose HOME does
# not exist (/sbuild-nonexistent), with LANG=C.UTF-8 and LC_ALL=C.UTF-8, with gpg but without python3-gi, in a deep
# folder (/build/<pkg>-XXXX/<pkg>-<version>). Each of these broke a PPA build once while the runner's ISO build passed.
# Only the images need the network: caramos-lp-<series> (Ubuntu and the build tools) and, for LINTIAN,
# caramos-lp-<series>-lintian. The build and lintian run with none. lintian has its own image, so that the build has only
# what Launchpad gives it.
# DEB_BUILD_OPTIONS goes to the build: parallel=2 for a small computer. Launchpad sets none that matters here.
# Needs docker. pr-checks.yml runs it on every pull request; by hand, before `make upload` of a clean clone:
#   d=$(mktemp -d) && git archive HEAD packages/caramos-ota | tar -x -C "$d" && .github/scripts/launchpad-like-build.sh "$d"
#   d=$(mktemp -d) && git archive HEAD packages/caramos-desktop | tar -x -C "$d" && \
#     LINTIAN=1 .github/scripts/launchpad-like-build.sh "$d" caramos-desktop "$d/out"
set -euo pipefail

usage="usage: $0 TREE [PACKAGE] [OUT] | $0 SOURCE.dsc [OUT]"
scripts=$(cd "$(dirname "$0")" && pwd)
src='' dsc=''
if [[ ${1:?${usage}} == *.dsc ]]; then
  dsc=$(realpath "$1")
  pkg=$(basename "${dsc}")
  pkg=${pkg%%_*}
  out=${2:-}
  series=$(sed -n 's/^Distribution: //p' "${dsc%.dsc}_source.changes")
else
  pkg=${2:-caramos-ota}
  out=${3:-}
  src="$(cd "$1/packages/${pkg}" && pwd)"
  series=$(sed -nE '1s/^[^ ]+ \([^)]+\) ([^;]+);.*/\1/p' "${src}/debian/changelog")
fi
# A number that no release has taken yet says UNRELEASED; the release writes "noble" there, so it is built for noble.
[ "${series}" != UNRELEASED ] || series=noble
case "${series}" in
  noble) base=ubuntu:24.04 ;;
  resolute) base=ubuntu:26.04 ;;
  *) echo "$0: the changelog says '${series}': only noble and resolute are known here" >&2; exit 2 ;;
esac
image="caramos-lp-${series}"
tools="build-essential debhelper dpkg-dev fakeroot gettext gpg gpg-agent gpgv python3"
if [ -n "${dsc}" ]; then
  image="caramos-lp-${series}-bare"
  tools="build-essential fakeroot"
fi
lintian_image="${image}-lintian"
fail_on=error
[ "${LINTIAN:-}" = errors ] || fail_on=error,warning

docker build --quiet --tag "${image}" - >/dev/null <<EOF
FROM ${base}
RUN export DEBIAN_FRONTEND=noninteractive \
 && apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends ${tools} >/dev/null \
 && rm -rf /var/lib/apt/lists/*
EOF
if [ -n "${LINTIAN:-}" ]; then
  docker build --quiet --tag "${lintian_image}" - >/dev/null <<EOF
FROM ${image}
RUN export DEBIAN_FRONTEND=noninteractive \
 && apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends lintian >/dev/null \
 && rm -rf /var/lib/apt/lists/*
EOF
fi

# The source package and the .deb files come out here, owned by the caller and readable by lintian's user. The caller
# makes both folders: root's files in them can then be removed even when the build is cut short before the chown.
work=$(mktemp -d)
trap 'rm -rf "${work}"' EXIT
chmod 0755 "${work}"
mkdir -m 0755 "${work}/source" "${work}/debs"

if [ -n "${dsc}" ]; then
  # The files that the .dsc names, and no other that happens to lie beside it.
  (cd "$(dirname "${dsc}")" && cp "$(basename "${dsc}")" \
    $(sed -n '/^Files:/,/^[^ ]/s/^ [0-9a-f]\{32\} [0-9]* //p' "${dsc}") "${work}/source/")
  docker build --quiet --tag "${image}-${pkg}" -f - "${work}/source" >/dev/null <<EOF
FROM ${image}
COPY *.dsc /tmp/
RUN export DEBIAN_FRONTEND=noninteractive \
 && apt-get update -qq \
 && apt-get build-dep -y -qq /tmp/*.dsc >/dev/null \
 && rm -rf /var/lib/apt/lists/*
EOF
  docker run --rm --network none -v "${work}:/work" -v "${scripts}:/scripts:ro" -e WORK_OWNER="$(id -u):$(id -g)" \
    -e DEB_BUILD_OPTIONS "${image}-${pkg}" bash -euo pipefail -c '
    trap "chown -R ${WORK_OWNER} /work/debs" EXIT
    /scripts/build-as-buildd.sh /work/source/*.dsc /work/debs
  '
else
  docker run --rm --network none -v "${src}:/src:ro" -v "${work}:/work" -v "${scripts}:/scripts:ro" \
    -e PKG="${pkg}" -e WORK_OWNER="$(id -u):$(id -g)" -e DEB_BUILD_OPTIONS "${image}" bash -euo pipefail -c '
    trap "chown -R ${WORK_OWNER} /work/source /work/debs" EXIT
    # No python3-gi: Launchpad does not install it, so every GTK test must skip.
    if python3 -c "import gi" 2>/dev/null; then echo "python3-gi is installed: not like Launchpad" >&2; exit 1; fi

    version=$(dpkg-parsechangelog -l /src/debian/changelog -S Version)
    # The source package, as `make source` makes it (the debian/source/options of caramos-ota drops what must not be
    # uploaded).
    mkdir -p /pkg && cp -a /src "/pkg/${PKG}-${version}"
    (cd /pkg && dpkg-source -b "${PKG}-${version}" >/dev/null)
    ls -l /pkg/"${PKG}_${version}".*
    cp /pkg/"${PKG}_${version}".* /work/source/
    /scripts/build-as-buildd.sh "/work/source/${PKG}_${version}.dsc" /work/debs
  '
fi

if [ -n "${LINTIAN:-}" ]; then
  docker run --rm --network none -v "${work}:/work:ro" "${lintian_image}" bash -euo pipefail -c '
    useradd -u 2001 -M -d /sbuild-nonexistent buildd
    setpriv --reuid=buildd --regid=buildd --clear-groups \
      env -i PATH=/usr/bin:/bin HOME=/sbuild-nonexistent LANG=C.UTF-8 LC_ALL=C.UTF-8 \
      lintian --display-info --fail-on '"${fail_on}"' /work/source/*.dsc /work/debs/*.deb
  '
fi

if [ -n "${out}" ]; then
  mkdir -p "${out}"
  cp "${work}/debs/"*.deb "${out}/"
fi
