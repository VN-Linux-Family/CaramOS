#!/bin/bash
# auto.sh NAME bios|uefi DISK[:...] 'METHOD' (in the lab, detached): starts the trial ISO, installs unattended, restarts into the new system,
# runs check-installed.sh there. Pictures and texts: $LAB_OUT/NAME/.
set -u; N=$1 F=$2 DISK=$3 METHOD=$4; T=tools/trial-2.0/ubiquity; m() { python3 $T/m.py "$@"; }; O=$LAB_OUT/$N; mkdir -p "$O"; t() { echo "### $(date +%T) $*"; }
[ "${RESUME:-0}" = 1 ] || { t create; m create $N $F $CARAMCONV_DIR/iso/m27u.iso $DISK | tail -2; sleep 8; m do $N "shot $N/00-boot-menu"; }
m wait $N 240 || exit 1; t "agent answers"
for _ in $(seq 40); do echo 'pgrep -x cinnamon >/dev/null && pgrep -x nemo-desktop >/dev/null' | m sh $N && break; sleep 3; done; sleep 12; t desktop; m do $N "shot $N/01-live"
# what was found after the ISO was built: the hook as it is now, once more
fix() { m put $N config/includes.chroot/usr/lib/ubiquity/caramos-bin/bwrap /tmp/bwrap; m put $N config/includes.chroot/usr/lib/ubiquity/target-config/50caramos_root_label /tmp/50; { echo 'install -D -m 755 /tmp/bwrap /usr/lib/ubiquity/caramos-bin/bwrap; install -m 755 /tmp/50 /usr/lib/ubiquity/target-config/50caramos_root_label'; cat config/hooks/live/0250-ubiquity-fixes.hook.chroot; } | m sh $N; }
fix; [ "${ONLY_FIX:-0}" = 0 ] || exit 0
m put $N $T/install.seed /tmp/install.seed; { echo "DISK=/dev/vda METHOD='$METHOD'"; cat $T/start-install.sh; } | m sh $N
s=$SECONDS i=2
while m wait $N 6 >/dev/null; do
  n=$(( (SECONDS - s) / 30 )); [ "$n" = "${last:-x}" ] || { last=$n; m do $N "shot $N/$(printf %02d $i)-install" >/dev/null; i=$((i+1)); t "$((SECONDS - s)) s"; m sh $N < $T/progress.sh | tail -14; }
  # the log of the installer, as it stands: gone with the live session otherwise
  echo 'cat /var/log/syslog /var/log/installer/debug /tmp/ubiquity.out 2>/dev/null | grep -viE "passw|crypt"' | m sh $N > "$O/live.log.new" 2>/dev/null && [ -s "$O/live.log.new" ] && mv "$O/live.log.new" "$O/live.log"
  [ $((SECONDS - s)) -lt 2400 ] || { t "gave up"; exit 1; }; sleep 5
done
t "the live session went away after $((SECONDS - s)) s"; m do $N "sleep 8; shot $N/80-end; key ret; sleep 12; shot $N/81-menu"
m wait $N 200 || { m do $N "shot $N/82-stuck; key ret"; m wait $N 150; } ; echo hostname | m sh $N; sleep 25; m do $N "shot $N/83-login"
t check; m sh $N 100 < $T/check-installed.sh > "$O/installed.txt"; t "done: $(wc -l < "$O/installed.txt") lines"
