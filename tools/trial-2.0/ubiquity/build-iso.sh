#!/bin/bash
# build-iso.sh: the repository's own ISO steps (scripts/) on Mint 27's Cinnamon ISO, with ubiquity from Mint's repository in place of
# live-installer. Root, in a throw-away machine: this repository in /w/repo, trial packages in /w/debs, Mint's ISO in the drive.
# Every place where the 1.7 scripts had to be bent is marked "27:".
set -eE; trap 'echo "STOPPED at line $LINENO: $BASH_COMMAND"' ERR
cd /w/repo; SCRIPT_DIR=/w/repo; export CI=true MINT_EDITION=cinnamon DEBIAN_FRONTEND=noninteractive
t() { echo "### $(date +%T) $*"; }
sed -i 's/^MINT_VERSION=.*/MINT_VERSION="27"/; s/^CARAMOS_VERSION=.*/CARAMOS_VERSION="1.6.0.1"/' scripts/config.sh                  # 27: number (and two sums)
sed -i 's#/apt/noble noble main#/apt/resolute resolute main#' packages/caramos-desktop/payload/caramos-settings-common/etc/apt/sources.list.d/fcitx5-lotus.list  # 27
for s in config utils extract boot_config overlay ota_bootstrap local_debs packages customize repack; do . scripts/$s.sh; done
WORK_DIR=/w/build; ISO_SHA256=trial; MINT_ISO=/dev/sr0; SQUASHFS_COMP=zstd SQUASHFS_OPTS="-Xcompression-level 3 -b 128K -noappend"
t tools; install_deps
t extract; mkdir -p $WORK_DIR/custom /w/cd; mount -o ro /dev/sr0 /w/cd; rm -rf $WORK_DIR/cache*
[ -d $WORK_DIR/squashfs/usr ] || { rsync -a --exclude=casper/filesystem.squashfs /w/cd/ $WORK_DIR/custom/; unsquashfs -q -n -d $WORK_DIR/squashfs /w/cd/casper/filesystem.squashfs; }
echo trial > $WORK_DIR/source-iso; echo cinnamon > $WORK_DIR/edition
t boot_config; step_boot_config
build_local_debs() { python3 -I "$SCRIPT_DIR/tools/build/local_repo.py" write "$2" /w/debs/*.deb >/dev/null; }                      # the packages built before
eval "$(declare -f add_apt_sources | sed 's/chroot_apt apt-get update/rm -f "$root\/$file"; &/')"                                    # 27: the PPA has no resolute
check_image() { python3 -I -B tools/build/iso_image.py check-root $WORK_DIR/squashfs --edition cinnamon --version "$(packaged_product_version)" --manifest-remove $WORK_DIR/custom/casper/filesystem.manifest-remove || echo "CHECK-ROOT: exit $?"; }
eval "$(declare -f step_overlay | sed '1s/step_overlay/overlay_of_the_repository/')"
step_overlay() {                                                                                                                  # 27: ubiquity in, live-installer out
  t ubiquity; cp $WORK_DIR/custom/casper/filesystem.manifest-remove /w/manifest-remove.mint
  dpkg-query --admindir=$WORK_DIR/squashfs/var/lib/dpkg -W -f '${Package}\n' | sort > /w/before-ubiquity
  chroot_apt apt-get install -y ubiquity ubiquity-frontend-gtk ubiquity-slideshow-mint; chroot_apt apt-get purge -y live-installer
  chroot_apt apt-get install -y --no-install-recommends qemu-guest-agent                                                          # only for this trial: how the machine is driven
  dpkg-query --admindir=$WORK_DIR/squashfs/var/lib/dpkg -W -f '${Package}\n' | sort > /w/after-ubiquity; echo "NEW: $(comm -13 /w/before-ubiquity /w/after-ubiquity | xargs)"; echo "GONE: $(comm -23 /w/before-ubiquity /w/after-ubiquity | xargs)"
  chroot_apt apt-cache policy ubiquity ubiquity-casper casper
  cat /w/manifest-remove.mint; printf '%s\n' ubiquity ubiquity-casper ubiquity-frontend-gtk ubiquity-slideshow-mint ubiquity-ubuntu-artwork >> $WORK_DIR/custom/casper/filesystem.manifest-remove
  sort -u -o $WORK_DIR/custom/casper/filesystem.manifest-remove $WORK_DIR/custom/casper/filesystem.manifest-remove
  overlay_of_the_repository
}
t customize; step_customize
grep -rls '^Suites: resolute' $WORK_DIR/squashfs/etc/apt/sources.list.d/caramos-ppa.sources && echo 'Enabled: no' >> $WORK_DIR/squashfs/etc/apt/sources.list.d/caramos-ppa.sources   # 27: until the PPA has resolute
t repack; check_customized; name_output_iso; step_repack_squashfs
(cd $WORK_DIR/custom; find . -type f ! -name md5sum.txt ! -path './isolinux/isolinux.bin' ! -path './isolinux/boot.cat' -print0 | sort -z | xargs -0 md5sum > md5sum.txt; python3 -I -B $SCRIPT_DIR/tools/build/iso_image.py check-medium . ../squashfs --edition cinnamon || echo "CHECK-MEDIUM: exit $?")
cp $WORK_DIR/squashfs/var/lib/dpkg/status /w/image-status; umount /w/cd; rm -rf $WORK_DIR/squashfs; sync; fstrim /w   # room on the lab's disk before the ISO is written
check_customized() { :; }; name_output_iso() { :; }   # the tree is gone, on purpose
eval "$(declare -f step_repack_iso | sed 's/^ *python3 -I -B .*check-medium.*$/true ||/')"
t iso; step_repack_iso
t done; ls -l /w/repo/*.iso
