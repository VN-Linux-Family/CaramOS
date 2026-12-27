#!/bin/sh
# Brings this computer back to CaramOS 1.7, as it was before the upgrade to CaramOS 2.
#
# It works at two places. The entry "Quay về CaramOS 1.7" of the boot menu starts it from an initrd of its own, before anything
# of the computer runs. And when the computer does not start at all, somebody can start it from a live USB of CaramOS or
# Linux Mint, with the disk of the computer opened in the file manager:
#     sudo sh /media/*/*/var/lib/caramos-upgrade/quay-ve.sh
# It mounts the drives of the system by the names below, and lets back.py do the work with the programs of the copy.
[ "$1" != prereqs ] || exit 0

# UUID|options|kind of the drive of /; UUID|options|folder of Timeshift's copy; UUID|folder|kind|options|copy of the others
ROOT='@ROOT@'
SOURCE='@SOURCE@'
DRIVES='@DRIVES@'
FOLDER=var/lib/caramos-upgrade/before-2.0
W=/run/caramos-before
MOUNTED=

if [ -n "$rootmnt" ]; then
  grep -qw caramos.before /proc/cmdline || exit 0
  START=1 T=$rootmnt
else
  START='' T=$W/computer
fi

# The letters of Vietnamese on the console. Of console-setup's fonts only those by the name of Fixed have all of them (the ones
# of Terminus lack ạ, ế, ộ and 30 more, and the console shows a black diamond for each). They are small, so they are doubled
# where that leaves 64 letters in a line: from 1024 pixels on.
letters() {  # COMMAND TO GET INTO THE COPY
  "$@" /usr/bin/setfont Vietnamese-Fixed16 2>/dev/null || return 0
  columns=$("$@" /usr/bin/stty size 2>/dev/null | cut -d ' ' -f 2)
  [ "${columns:-0}" -lt 128 ] || "$@" /usr/bin/setfont -d Vietnamese-Fixed13 2>/dev/null || "$@" /usr/bin/setfont Vietnamese-Fixed16 2>/dev/null
}

say() { printf '\n%s\n%s\n' "$1" "$2"; }
field() { printf '%s\n' "$1" | cut -d '|' -f "$2"; }

attach() {  # UUID KIND OPTIONS PLACE
  n=0
  until [ -e "/dev/disk/by-uuid/$1" ]; do
    [ $n -lt 30 ] || return 1
    n=$((n + 1)); sleep 1
  done
  # The initrd has mounted /usr already, and only to read.
  if grep -q " $4 " /proc/mounts; then mount -o remount,rw "$4"; return; fi
  mount -t "$2" -o "${3:-rw}" "/dev/disk/by-uuid/$1" "$4" && MOUNTED="$4 $MOUNTED"
}

drives() {  # vfat, or all others: each at its place of the computer
  old=$IFS; IFS='
'
  for line in $DRIVES; do
    IFS=$old
    place=$(field "$line" 2) kind=$(field "$line" 3)
    if [ "$1" = vfat ]; then [ "$kind" = vfat ] || continue; else [ "$kind" != vfat ] || continue; fi
    attach "$(field "$line" 1)" "$kind" "$(field "$line" 4)" "$T$place" ||
      give_up "không mở được ổ đĩa của $place." "the drive of $place cannot be opened."
  done
  IFS=$old
}

show() { mount -o bind "$1" "$2" && MOUNTED="$2 $MOUNTED"; }

leave() {  # everything that was mounted, the last first
  sync
  for one in $MOUNTED; do umount "$one" 2>/dev/null || umount -l "$one" 2>/dev/null; done
  MOUNTED=
  sync
}

again() {  # at a start: the computer starts anew
  leave
  [ -z "$START" ] || { sleep "${1:-5}"; reboot -f; sleep 60; }
}

begun() {  # the files are being put back already: back.py has written so at two places
  grep -qs restoring "$T/boot/caramos-before/go" || grep -qs '"state": "restoring"' "$T/$FOLDER/way.json"
}

give_up() {
  if begun; then
    say "Chưa làm tiếp được: $1" "Could not go on: $2"
    say "Việc quay về đang dở, máy chưa dùng được.
Thư mục riêng của mọi người vẫn còn nguyên.
Bạn xem lại chỗ trên rồi bấm Enter để máy làm tiếp." \
      "Going back is only half done.
The computer cannot be used yet.
Everybody's files are safe.
Fix the problem above, then press Enter to continue."
    # The flag stays: the next start has to come here again.
    [ -z "$START" ] || read -r answer || sleep 60
    again 1
    exit 1
  fi
  say "Chưa quay về được: $1" "Could not go back: $2"
  say "Máy vẫn như trước, chưa có gì thay đổi." "Nothing on the computer was changed."
  rm -f "${T:?}/boot/caramos-before/go"
  again 30
  exit 1
}

if [ -z "$START" ]; then
  [ "$(id -u)" = 0 ] || { say "Cần quyền quản trị: thêm sudo ở đầu lệnh." "This needs sudo."; exit 1; }
  if [ "$(findmnt -n -o UUID / | head -n 1)" = "$(field "$ROOT" 1)" ]; then
    say "Máy đang chạy bằng chính ổ đĩa này. Bạn mở Trung tâm cập nhật để quay về, hoặc khởi động từ USB rồi chạy lại lệnh." \
      "The computer runs from this very disk. Use the Update Center, or start from a USB stick and run this again."
    exit 1
  fi
fi
mkdir -p $W $W/source
if [ -n "$START" ]; then
  # Only our words on the screen, not those of the start.
  printf '\033[1;37m\033[2J\033[H'
  # Until the copy is open there is only the one that the initrd has (wayback.LETTERS), for what may go wrong before that.
  setfont /caramos-before.psf 2>/dev/null
  mount -o remount,rw "$T" || give_up "ổ đĩa chỉ cho đọc." "the disk is read-only."
else
  mkdir -p "$T"
  attach "$(field "$ROOT" 1)" "$(field "$ROOT" 3)" "$(field "$ROOT" 2)" "$T" ||
    give_up "không mở được ổ đĩa của máy. Ổ có mật khẩu thì bạn bấm vào nó trong trình quản lý file trước." \
      "the computer's disk cannot be opened. If it is encrypted, unlock it in the file manager first."
fi

drives others

# Where the copy is: beside this file, or Timeshift's.
S=$T/$FOLDER/root
if [ -n "$SOURCE" ]; then
  kind=$(field "$ROOT" 3); [ -z "$(field "$SOURCE" 2)" ] || kind=btrfs
  attach "$(field "$SOURCE" 1)" "$kind" "$(field "$SOURCE" 2)" $W/source ||
    { mount "/dev/disk/by-uuid/$(field "$SOURCE" 1)" $W/source && MOUNTED="$W/source $MOUNTED"; } ||
    give_up "không thấy ổ đĩa chứa bản sao lưu
của Timeshift. Bạn cắm ổ đó vào rồi thử lại." "the drive with Timeshift's snapshot
is not there."
  S=$W/source/$(field "$SOURCE" 3)
fi
for one in dev proc sys; do
  { [ -d "$S/$one" ] && show /$one "$S/$one"; } || give_up "không thấy bản sao hệ thống." "the copy of the system is not there."
done
# Its programs write there, and what is in the copy is counted before anything is put back.
for one in run tmp; do mount -t tmpfs tmpfs "$S/$one" && MOUNTED="$S/$one $MOUNTED"; done
OLD_IFS=$IFS; IFS='
'
for line in $DRIVES; do
  IFS=$OLD_IFS
  # Python, rsync and their libraries, when /usr is a drive of its own.
  if [ "$(field "$line" 2)" = /usr ] && [ -z "$SOURCE" ]; then show "$T/$FOLDER/$(field "$line" 5)" "$S/usr"; fi
done
IFS=$OLD_IFS
# The modules of this kernel are in the copy, and the letters of the Vietnamese language as well.
chroot "$S" /sbin/modprobe -a vfat nls_cp437 nls_iso8859-1 nls_ascii 2>/dev/null
mount -t efivarfs efivarfs "$S/sys/firmware/efi/efivars" 2>/dev/null && MOUNTED="$S/sys/firmware/efi/efivars $MOUNTED"
[ -z "$START" ] || letters chroot "$S"
chroot "$S" /sbin/vgchange -ay >/dev/null 2>&1

drives vfat
show "$T" "$S/mnt" || give_up "không mở được bản sao hệ thống." "the copy cannot be opened."
IFS='
'
for line in $DRIVES; do
  IFS=$OLD_IFS
  place=$(field "$line" 2)
  show "$T$place" "$S/mnt$place" || give_up "không mở được ổ đĩa của $place." "the drive of $place cannot be opened."
done
IFS=$OLD_IFS
[ -z "$SOURCE" ] || cp "$S/../exclude.list" "$T/$FOLDER/" 2>/dev/null

if [ ! -e "$T/boot/caramos-before/go" ]; then
  # No line is longer than 64 letters: the console breaks a longer one in the middle of a word.
  say "Bạn muốn đưa máy về CaramOS 1.7 như trước khi nâng?
Việc này mất khoảng 10 đến 30 phút.
Giữ nguyên: thư mục riêng của mọi người, tài khoản, mật khẩu,
mạng, các ổ đĩa.
Không còn: ứng dụng, máy in và cài đặt chung thêm từ khi lên
CaramOS 2.
Gõ \"co\" rồi bấm Enter để bắt đầu.
Đổi ý thì chỉ bấm Enter, máy khởi động lại như cũ.
" \
    "Take this computer back to CaramOS 1.7, as it was before the
upgrade? It takes about 10 to 30 minutes.
You keep: everybody's files, accounts, passwords, networks,
drives.
You lose: programs, printers and system settings that were added
since CaramOS 2.
Type \"yes\" and press Enter to begin.
Press only Enter to change nothing and restart."
  read -r answer
  # The question shows the word in quotation marks, and some people type them too.
  for one in \" \'; do answer=${answer#"$one"} answer=${answer%"$one"}; done
  case $answer in co|CO|Co|có|yes|YES|Yes) ;; *) again 1; exit 0;; esac
fi

while :; do
  say "Đang quay về CaramOS 1.7. Bạn đừng tắt máy.
Lỡ mất điện thì lần bật sau máy làm tiếp." \
    "Going back to CaramOS 1.7. Do not switch the computer off.
After a power cut it continues at the next start."
  chroot "$S" /usr/bin/python3 -IB "/mnt/$FOLDER/back.py" /mnt ${SOURCE:+/}
  status=$?
  [ $status != 0 ] || break
  [ $status != 3 ] || give_up "bản sao hệ thống không còn nguyên vẹn." "the copy of the system
is not whole."
  [ $status != 4 ] || give_up "ổ đĩa không đủ chỗ trống.
Bạn xóa bớt file lớn trong CaramOS 2 rồi thử lại." \
    "there is not enough room on the disk.
Delete some large files in CaramOS 2 and try again."
  say "Có lỗi, việc quay về chưa xong.
Bạn chụp lại màn hình này để nhắn cho CaramOS,
rồi bấm Enter để làm tiếp." \
    "Something went wrong, and going back is not finished.
Take a picture of this screen, then press Enter to continue."
  read -r answer || sleep 60
done
say "Xong. Máy đã về CaramOS 1.7." "Done. This computer has CaramOS 1.7 again."
[ -n "$START" ] || say "Bạn tắt máy, rút USB rồi bật lại." "Switch the computer off, take the USB stick out and start it."
again
exit 0
