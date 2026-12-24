#!/bin/bash
# feed.sh (in the lab): brings this tree and the trial packages into the build machine and starts build-iso.sh there.
set -e; M="python3 tools/trial-2.0/ubiquity/m.py"; $M wait m27u-build 100
$M sh m27u-build <<'S'
set -e; mkfs.btrfs -q -f /dev/vdb; mkdir -p /w; mount -o compress=zstd:1,discard=async /dev/vdb /w; mkdir -p /w/repo /w/debs; chown -R caram /w/repo /w/debs; lsblk -o NAME,SIZE,FSTYPE,LABEL; nproc
S
IP=$(virsh -c qemu:///system domifaddr caramconv-m27u-build | awk '$3=="ipv4"{split($4,a,"/");print a[1]}'); K="ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o BatchMode=yes"
rsync -a --exclude=.git -e "$K" ./ caram@$IP:/w/repo/; rsync -a -e "$K" "$LAB_OUT/debs/" --include='*.deb' --exclude='*' caram@$IP:/w/debs/
$M bg m27u-build <<'S'
bash /w/repo/tools/trial-2.0/ubiquity/build-iso.sh > /w/build.log 2>&1; echo "BUILD EXIT $?" >> /w/build.log
S
$M sh m27u-build 100 <<'S' > "$LAB_OUT/windows-files.sha256"
bash /w/repo/tools/trial-2.0/ubiquity/windows-disk.sh /dev/vdc 16
S
wc -l "$LAB_OUT/windows-files.sha256"
