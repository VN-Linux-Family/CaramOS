#!/bin/bash
# The base tarballs of the piuparts run and the dependency check of caramos-desktop (TC-MS-17, TC-PKG-06;
# tools/build/README.md):
#   [SERIES=resolute] tools/build/piuparts-base.sh OUT.tgz [EDITION]
# A chroot of SERIES, noble without it (debootstrap, main and universe of archive.ubuntu.com), with what a machine of
# that series, Mint 22.3 or Mint 27, reads on top of Ubuntu: Mint's source with Mint's archive key (tools/qa/keys/linuxmint-archive.gpg), Lotus's source and key as
# caramos-settings-common ships them, and Mint's pins (official-package-repositories.pref, copied from the 1.5.4 ISO),
# the same file on Mint 27's, so Mint's `upstream` wins as on machines. Each source is its own file under /etc/apt/sources.list.d/: piuparts
# writes /etc/apt/sources.list from its own --mirror and keeps those (review round 2 P27).
# Without EDITION this is the plain base, where `apt-get -s install` resolves the whole dependency set. With EDITION
# (cinnamon or xfce), mint-meta-<edition>, mint-info-<edition>, fcitx5 and fcitx5-lotus are installed in it too (review
# round 1 P5), so piuparts installs and purges only the CaramOS packages and caramos-ota, and Mint's and Ubuntu's own
# leftovers never show up as CaramOS failures. mint-info-<edition> by name: mint-meta-core depends on the virtual
# mint-info, which every edition's package provides, and the CaramOS packages refuse a machine of another edition.
# Runs as root (debootstrap, chroot, mount); needs debootstrap and gpg. Exit 0, or 2 on a bad argument.
set -euo pipefail

usage="usage: $0 OUT.tgz [cinnamon|xfce]"
out=${1:-}
edition=${2:-}
case "${out}" in
  *.tgz) ;;
  *) echo "${usage}" >&2; exit 2 ;;
esac
case "${edition}" in
  ''|cinnamon|xfce) ;;
  *) echo "${usage}" >&2; exit 2 ;;
esac
if [ "$(id -u)" != 0 ]; then
  echo "$0: must run as root" >&2
  exit 2
fi

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "${here}/../.." && pwd)"
mint_key="${repo}/tools/qa/keys/linuxmint-archive.gpg"
mint_pref="${here}/official-package-repositories.pref"
mirror=http://archive.ubuntu.com/ubuntu
series=${SERIES:-noble}
# Mint's codename, from the one table of the series; it refuses a series we do not build for.
mint=$(python3 -IB "${repo}/packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py" mint "${series}")
mint_line="deb [signed-by=/etc/apt/keyrings/linuxmint-archive.gpg] http://packages.linuxmint.com ${mint} main upstream import backport"
# What machines get, not what Lotus's site gives today: a day when Lotus signs with another key stops the base below.
desktop="${repo}/packages/caramos-desktop"
lotus=payload/caramos-settings-common/etc/apt
lotus_key="${desktop}/${lotus}/keyrings/fcitx5-lotus.gpg"
lotus_list="${desktop}/series/${series}/${lotus}/sources.list.d/fcitx5-lotus.list"
[ -f "${lotus_list}" ] || lotus_list="${desktop}/${lotus}/sources.list.d/fcitx5-lotus.list"

root="$(mktemp -d "${TMPDIR:-/tmp}/piuparts-base.XXXXXX")"
# gpg's own home, outside the base: three bases built side by side raced for /root/.gnupg ("File exists").
gnupg="$(mktemp -d "${TMPDIR:-/tmp}/piuparts-gnupg.XXXXXX")"
mounted=()
cleanup() {
  local i
  for ((i = ${#mounted[@]} - 1; i >= 0; i--)); do
    umount -l "${mounted[i]}" 2>/dev/null || true
  done
  rm -rf --one-file-system "${root}" "${gnupg}"
}
trap cleanup EXIT

in_root() {
  chroot "${root}" env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 "$@"
}

# minbase, as piuparts makes its own bases. mktemp made the folder 0700, where apt's _apt user cannot read.
chmod 0755 "${root}"
debootstrap --variant=minbase --components=main,universe "${series}" "${root}" "${mirror}"

cp /etc/resolv.conf "${root}/etc/resolv.conf"
for fs in proc sys dev/pts; do
  mount --bind "/${fs}" "${root}/${fs}"
  mounted+=("${root}/${fs}")
done
# ca-certificates first, from Ubuntu alone: Lotus's source is https.
in_root apt-get -q install -y --no-install-recommends ca-certificates

mkdir -p "${root}/etc/apt/keyrings" "${root}/etc/apt/sources.list.d" "${root}/etc/apt/preferences.d"
install -m 0644 "${mint_key}" "${root}/etc/apt/keyrings/linuxmint-archive.gpg"
install -m 0644 "${lotus_key}" "${root}/etc/apt/keyrings/fcitx5-lotus.gpg"
gpg --homedir "${gnupg}" --show-keys --with-colons "${root}/etc/apt/keyrings/fcitx5-lotus.gpg" | awk -F: '$1 == "fpr" { print "Lotus key: " $10; exit }'
printf '%s\n' "${mint_line}" > "${root}/etc/apt/sources.list.d/linuxmint.list"
install -m 0644 "${lotus_list}" "${root}/etc/apt/sources.list.d/fcitx5-lotus.list"
install -m 0644 "${mint_pref}" "${root}/etc/apt/preferences.d/official-package-repositories.pref"

# Every source must work: a key or a source that fails stops the base here, not in piuparts.
in_root apt-get -q update --error-on=any
if [ -n "${edition}" ]; then
  # Without recommends, as piuparts installs.
  in_root apt-get -q install -y --no-install-recommends "mint-meta-${edition}" "mint-info-${edition}" fcitx5 fcitx5-lotus
  in_root dpkg-query -W "mint-meta-${edition}" "mint-info-${edition}" fcitx5 fcitx5-lotus
fi
in_root apt-get clean
rm -rf "${root}"/var/lib/apt/lists/*

for ((i = ${#mounted[@]} - 1; i >= 0; i--)); do
  umount "${mounted[i]}"
done
mounted=()
rm -f "${root}/etc/resolv.conf"

mkdir -p "$(dirname "${out}")"
tar -C "${root}" --numeric-owner -czf "${out}.tmp" .
mv "${out}.tmp" "${out}"
ls -l "${out}"
