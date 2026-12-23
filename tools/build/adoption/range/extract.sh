#!/bin/bash
# extract.sh URL UID GID: iso_seed.py's extraction, with the ISO at URL in the place of a local file. Runs as root in
# the container of this folder (iso_seed.extract_remote starts it), which needs /dev/fuse and SYS_ADMIN for the mount.
# The ISO itself is parsed as UID:GID, who also owns what is written to /out. The last line printed is the number of
# bytes read from the server.
set -euo pipefail

url=$1 uid=$2 gid=$3
image=/run/iso.img socket=/run/iso.sock log=/run/reads.log mounted=/run/nbdfuse.pid

# wait_for FILE PID NAME: until the program has made the file; its own message says why when it has not.
wait_for() {
    until [ -e "$1" ]; do
        kill -0 "$2" 2>/dev/null || { echo "$3 could not open the ISO" >&2; exit 1; }
        sleep 0.1
    done
}

# A read that fails (a mirror that is busy, a connection that breaks) is tried again for two and a half minutes. One that
# brings nothing more counts as failed after ten.
nbdkit --readonly --foreground --unix "$socket" --filter=log --filter=retry-request curl "url=$url" timeout=600 \
    logfile="$log" retry-request-retries=30 retry-request-delay=5 &
nbdkit=$!
wait_for "$socket" "$nbdkit" nbdkit
: > "$image"
# kernel_cache: what one program has read is not fetched again for the next one.
nbdfuse --readonly --pidfile "$mounted" -o allow_other -o kernel_cache "$image" --unix "$socket" &
nbdfuse=$!
wait_for "$mounted" "$nbdfuse" nbdfuse

setpriv --reuid "$uid" --regid "$gid" --clear-groups \
    python3 -IB /tools/build/adoption/iso_seed.py extract --iso "$image" --paths /work/paths --out /out

umount "$image"
wait "$nbdfuse"
kill "$nbdkit"
wait "$nbdkit" || true
python3 -IB -c '
import re, sys
reads = re.findall(r" Read id=\d+ offset=\S+ count=(0x[0-9a-f]+)", open(sys.argv[1]).read())
print(sum(int(size, 16) for size in reads))
' "$log"
