#!/bin/bash
# windows-disk.sh DEVICE NTFS_GB [VIDEOS]: a disk laid out as Windows does it (EFI, MSR, NTFS with files), the rest left empty. Prints the sums. Root.
set -e; D=$1; sfdisk -q --wipe always $D <<S
label: gpt
size=100MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI system partition"
size=16MiB, type=E3C9E316-0B5C-4DB8-817D-F92DF00215AE, name="Microsoft reserved partition"
size=$2GiB, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="Basic data partition"
S
udevadm settle; mkfs.vfat -F 32 ${D}1 >/dev/null; mkfs.ntfs -q -f -L Windows ${D}3 >/dev/null; E=$(mktemp -d) N=$(mktemp -d)
mount ${D}1 $E; mount -t ntfs-3g ${D}3 $N; mkdir -p $E/EFI/Microsoft/Boot $E/EFI/Boot
head -c 1500000 /dev/urandom > $E/EFI/Microsoft/Boot/bootmgfw.efi; cp $E/EFI/Microsoft/Boot/bootmgfw.efi $E/EFI/Boot/bootx64.efi; printf 'BCD' > $E/EFI/Microsoft/Boot/BCD
mkdir -p $N/Windows/System32/config $N/Users/Hoa/Documents "$N/Users/Hoa/Desktop/Ảnh gia đình" "$N/Program Files"; head -c 900000 /dev/urandom > $N/Windows/System32/winload.efi; head -c 5000000 /dev/urandom > $N/Windows/System32/config/SOFTWARE
for i in $(seq 300); do head -c $((RANDOM * 20 + 1)) /dev/urandom > "$N/Users/Hoa/Documents/Báo cáo $i.docx"; done
for i in $(seq ${3:-4}); do head -c 300000000 /dev/urandom > "$N/Users/Hoa/Desktop/Ảnh gia đình/video $i.mp4"; done
echo "Xin chào từ Windows" > "$N/Users/Hoa/Desktop/đọc tôi.txt"
(cd $N && find . -type f -print0 | sort -z | xargs -0 sha256sum); (cd $E && find . -type f -print0 | sort -z | xargs -0 sha256sum | sed 's# ./# EFI:./#')
umount $E $N; sgdisk -p $D >&2 || true
