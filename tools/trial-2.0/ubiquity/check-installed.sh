# check-installed.sh (root, in the installed system)
h() { echo; echo "== $*"; }
h system; . /etc/os-release; echo "$PRETTY_NAME"; uname -r; [ -d /sys/firmware/efi ] && { echo UEFI; mokutil --sb-state; efibootmgr | cut -c1-110; } || echo BIOS; systemd-analyze 2>/dev/null | head -1; systemctl --failed --no-legend
h disk; lsblk -o NAME,SIZE,FSTYPE,LABEL,PARTLABEL,MOUNTPOINTS | grep -v loop; grep -v '^#' /etc/fstab; swapon --show --noheadings; df -h / | tail -1
h boot menu; grep -E '^\s*(menuentry|submenu) ' /boot/grub/grub.cfg | cut -d"'" -f2; grep -c "class caramos" /boot/grub/grub.cfg; grep -h . /etc/default/grub.d/*.cfg /etc/default/grub | grep -v '^ *#'; [ -d /boot/efi/EFI ] && (cd /boot/efi && find . -type f | sort)
h language and keyboard; cat /etc/default/locale; ls -l /etc/default/locale; locale -a | grep -i vi_; cat /etc/default/keyboard; cat /etc/timezone; readlink /etc/localtime; hostname; timedatectl show -p Timezone -p LocalRTC -p NTPSynchronized 2>/dev/null
h accounts; awk -F: '$3>=1000&&$3<60000{print $1,$3,$5,$6}' /etc/passwd; id $(awk -F: '$3==1000{print $1}' /etc/passwd); passwd -S root | cut -d' ' -f1,2; grep -rs autologin /etc/lightdm | grep -v '#' ; who
h live packages; dpkg -l | awk '/^ii/{print $2}' | grep -E '^(ubiquity|casper|live-installer|libdebian-installer|mint-live|oem-config|dpkg-repack|lupin|user-setup|localechooser)' || echo "none of ubiquity, casper, live-installer"; ls -d /usr/lib/ubiquity /usr/share/ubiquity /cdrom /rofs /usr/share/applications/ubiquity.desktop /usr/share/ubiquity-slideshow /etc/casper.conf 2>/dev/null
dpkg -l | awk '/^rc/{print "rc:",$2}' | xargs; dpkg -l | grep -E '^ii +(grub|shim|os-prober|mokutil)' | awk '{print $2,$3}'
h dpkg; dpkg --audit && echo "audit: empty"; apt-get check 2>&1 | tail -1
h apt update; for i in 1 2 3 4 5 6; do getent hosts archive.ubuntu.com >/dev/null && break; sleep 3; done; apt-get update 2>&1 | grep -vE '^(Hit|Get|Ign)' ; echo "exit ${PIPESTATUS[0]}"; cat /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null | grep -E '^(deb|Suites|URIs|Enabled)'
h simulated upgrade; apt-get -s dist-upgrade > /tmp/up.txt 2>&1; echo "exit $?"; grep -E '^(E:|W:)|upgraded,|Upgrading:|Summary|Removing: |REMOVED' -A1 /tmp/up.txt | tail -8; grep '^Remv' /tmp/up.txt; apt-get -s autoremove 2>/dev/null | grep '^Remv' | awk '{print $2}' | xargs
h ours; dpkg -l | awk '/^ii +(caramos|fcitx5-lotus)/{print $2,$3}'; ls -la /var/log/installer | awk '{print $1,$3,$9}'
h journal errors; journalctl -b -p 3 --no-pager -o cat | cut -c1-170 | sort | uniq -c | sort -rn | head -12
