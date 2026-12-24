#!/bin/bash
# extract.sh UID GID: iso_seed.py's extraction, with the ISO that /work/iso.json names (http_range.py) in the place of a
# local file. Runs as root in the container of this folder (iso_seed.extract_remote starts it), which needs /dev/fuse and
# SYS_ADMIN for the mount. What comes from the server is read as UID:GID, who also owns what is written to /out. The last
# line printed is the number of bytes read from the server.
set -euo pipefail

uid=$1 gid=$2
image=/run/iso.img socket=/run/iso.sock checked=/run/checked mounted=/run/nbdfuse.pid
as_user=(setpriv --reuid "$uid" --regid "$gid" --clear-groups)

# The tools only say that a read failed; http_range.py knows why. Its reason is the last thing said.
trap 'status=$?; [ "$status" = 0 ] || cat "$checked/reason" >&2 2>/dev/null || true; exit "$status"' EXIT

# wait_for FILE PID NAME: until the program has made the file; its own message says why when it has not.
wait_for() {
    until [ -e "$1" ]; do
        kill -0 "$2" 2>/dev/null || { echo "$3 could not open the ISO" >&2; exit 1; }
        sleep 0.1
    done
}

# Every answer of the server is checked, and asked for again when it is wrong, before nbdkit sees it.
install --directory --owner "$uid" --group "$gid" --mode 700 "$checked"
"${as_user[@]}" python3 -IB /tools/build/adoption/http_range.py /work/iso.json "$checked" &
checking=$!
wait_for "$checked/socket" "$checking" http_range.py

# The time limit is above READ_SECONDS, MOST_WAIT and ANSWER_SECONDS (to connect, and for the answer) of http_range.py
# together: that is the one that gives up.
nbdkit --readonly --foreground --unix "$socket" curl url=http://iso/ "unix-socket-path=$checked/socket" timeout=900 &
nbdkit=$!
wait_for "$socket" "$nbdkit" nbdkit
: > "$image"
# kernel_cache: what one program has read is not fetched again for the next one.
nbdfuse --readonly --pidfile "$mounted" -o allow_other -o kernel_cache "$image" --unix "$socket" &
nbdfuse=$!
wait_for "$mounted" "$nbdfuse" nbdfuse

"${as_user[@]}" python3 -IB /tools/build/adoption/iso_seed.py extract --iso "$image" --paths /work/paths --out /out

umount "$image"
wait "$nbdfuse"
kill "$nbdkit" "$checking"
wait "$nbdkit" "$checking" || true
awk '{ bytes += $1 } END { printf "%d\n", bytes }' "$checked/reads"
