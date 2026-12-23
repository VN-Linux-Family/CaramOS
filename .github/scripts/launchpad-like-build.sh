#!/bin/bash
# Build caramos-ota the way Launchpad's PPA builder does, inside a plain ubuntu:24.04 container:
#   .github/scripts/launchpad-like-build.sh <folder with packages/caramos-ota from `git archive`>
# Launchpad builds the source package (no git, no submodule, no config/), as a user whose HOME does not exist
# (/sbuild-nonexistent), with LANG=C.UTF-8 and LC_ALL=C.UTF-8, with gpg but without python3-gi, in a deep folder
# (/build/<pkg>-XXXX/<pkg>-<version>). Each of these broke a PPA build once while the runner's ISO build passed.
# Needs docker. pr-checks.yml runs it on every pull request; by hand, before `make upload` of a clean clone:
#   d=$(mktemp -d) && git archive HEAD packages/caramos-ota | tar -x -C "$d" && .github/scripts/launchpad-like-build.sh "$d"
set -euo pipefail

tree=${1:?usage: $0 <folder that holds packages/caramos-ota>}
src="$(cd "${tree}/packages/caramos-ota" && pwd)"
test -f "${src}/debian/changelog"

docker run --rm -v "${src}:/src:ro" ubuntu:24.04 bash -euo pipefail -c '
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends build-essential debhelper dpkg-dev fakeroot gettext gpg gpg-agent gpgv python3 >/dev/null
  # No python3-gi: Launchpad does not install it, so every GTK test must skip.
  if python3 -c "import gi" 2>/dev/null; then echo "python3-gi is installed: not like Launchpad" >&2; exit 1; fi

  version=$(dpkg-parsechangelog -l /src/debian/changelog -S Version)
  # The source package, as `make source` makes it (debian/source/options drops dist-testkit and vm.local.env).
  mkdir -p /pkg && cp -a /src "/pkg/caramos-ota-${version}"
  (cd /pkg && dpkg-source -b "caramos-ota-${version}" >/dev/null)
  ls -l /pkg/caramos-ota_"${version}".*

  useradd -u 2001 -M -d /sbuild-nonexistent buildd
  mkdir -p /build/caramos-ota-Q2xk7a && cp /pkg/caramos-ota_"${version}".* /build/caramos-ota-Q2xk7a/
  chown -R buildd:buildd /build
  setpriv --reuid=buildd --regid=buildd --clear-groups \
    env -i PATH=/usr/bin:/bin HOME=/sbuild-nonexistent LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    bash -euo pipefail -c "
      cd /build/caramos-ota-Q2xk7a
      dpkg-source -x caramos-ota_${version}.dsc caramos-ota-${version} >/dev/null
      cd caramos-ota-${version}
      dpkg-buildpackage -us -uc -b
    "
  ls -l /build/caramos-ota-Q2xk7a/*.deb
'
