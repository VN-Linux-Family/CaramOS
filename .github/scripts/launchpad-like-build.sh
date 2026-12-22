#!/bin/bash
# Build a CaramOS source package the way Launchpad's PPA builder does, inside a plain ubuntu:24.04 container:
#   .github/scripts/launchpad-like-build.sh TREE [PACKAGE] [OUT]
# TREE holds packages/PACKAGE from `git archive`; PACKAGE defaults to caramos-ota. With OUT, the built .deb files are
# copied there. With LINTIAN=1, lintian runs on the source package and the .deb files and fails on any error (E:) or
# warning (W:) that no lintian-overrides file overrides (TC-PKG-03).
# Launchpad builds the source package (no git, no submodule, no config/), without network, as a user whose HOME does
# not exist (/sbuild-nonexistent), with LANG=C.UTF-8 and LC_ALL=C.UTF-8, without python3-gi, in a deep folder
# (/build/<pkg>-XXXX/<pkg>-<version>). Each of these broke a PPA build once while the runner's ISO build passed.
# Only the images need the network: caramos-lp-noble (ubuntu:24.04 and the build tools) and, for LINTIAN=1,
# caramos-lp-noble-lintian. The build and lintian run with none. lintian has its own image because it pulls in gpg,
# which the build image must not have: caramos-ota's tests then try to make keys without gpg-agent and fail.
# Needs docker. pr-checks.yml runs it on every pull request; by hand, before `make upload` of a clean clone:
#   d=$(mktemp -d) && git archive HEAD packages/caramos-ota | tar -x -C "$d" && .github/scripts/launchpad-like-build.sh "$d"
#   d=$(mktemp -d) && git archive HEAD packages/caramos-desktop | tar -x -C "$d" && \
#     LINTIAN=1 .github/scripts/launchpad-like-build.sh "$d" caramos-desktop "$d/out"
set -euo pipefail

usage="usage: $0 TREE [PACKAGE] [OUT]"
tree=${1:?${usage}}
pkg=${2:-caramos-ota}
out=${3:-}
src="$(cd "${tree}/packages/${pkg}" && pwd)"
test -f "${src}/debian/changelog"
image=caramos-lp-noble
lintian_image=caramos-lp-noble-lintian

docker build --quiet --tag "${image}" - >/dev/null <<'EOF'
FROM ubuntu:24.04
RUN export DEBIAN_FRONTEND=noninteractive \
 && apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends build-essential debhelper dpkg-dev fakeroot gettext python3 >/dev/null \
 && rm -rf /var/lib/apt/lists/*
EOF
if [ "${LINTIAN:-}" = 1 ]; then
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

docker run --rm --network none -v "${src}:/src:ro" -v "${work}:/work" \
  -e PKG="${pkg}" -e WORK_OWNER="$(id -u):$(id -g)" \
  "${image}" bash -euo pipefail -c '
  # No python3-gi: Launchpad does not install it, so every GTK test must skip.
  if python3 -c "import gi" 2>/dev/null; then echo "python3-gi is installed: not like Launchpad" >&2; exit 1; fi

  version=$(dpkg-parsechangelog -l /src/debian/changelog -S Version)
  # The source package, as `make source` makes it (the debian/source/options of caramos-ota drops what must not be
  # uploaded).
  mkdir -p /pkg && cp -a /src "/pkg/${PKG}-${version}"
  (cd /pkg && dpkg-source -b "${PKG}-${version}" >/dev/null)
  ls -l /pkg/"${PKG}_${version}".*

  useradd -u 2001 -M -d /sbuild-nonexistent buildd
  mkdir -p "/build/${PKG}-Q2xk7a" && cp /pkg/"${PKG}_${version}".* "/build/${PKG}-Q2xk7a/"
  chown -R buildd:buildd /build
  setpriv --reuid=buildd --regid=buildd --clear-groups \
    env -i PATH=/usr/bin:/bin HOME=/sbuild-nonexistent LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    bash -euo pipefail -c "
      cd /build/${PKG}-Q2xk7a
      dpkg-source -x ${PKG}_${version}.dsc ${PKG}-${version} >/dev/null
      cd ${PKG}-${version}
      dpkg-buildpackage -us -uc -b
    "
  ls -l "/build/${PKG}-Q2xk7a/"*.deb

  cp /pkg/"${PKG}_${version}".* /work/source/
  cp "/build/${PKG}-Q2xk7a/"*.deb /work/debs/
  chown -R "${WORK_OWNER}" /work/source /work/debs
'

if [ "${LINTIAN:-}" = 1 ]; then
  docker run --rm --network none -v "${work}:/work:ro" "${lintian_image}" bash -euo pipefail -c '
    useradd -u 2001 -M -d /sbuild-nonexistent buildd
    setpriv --reuid=buildd --regid=buildd --clear-groups \
      env -i PATH=/usr/bin:/bin HOME=/sbuild-nonexistent LANG=C.UTF-8 LC_ALL=C.UTF-8 \
      lintian --display-info --fail-on error,warning /work/source/*.dsc /work/debs/*.deb
  '
fi

if [ -n "${out}" ]; then
  mkdir -p "${out}"
  cp "${work}/debs/"*.deb "${out}/"
fi
