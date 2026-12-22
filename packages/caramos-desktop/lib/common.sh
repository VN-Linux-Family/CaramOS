# What the shell libraries of the CaramOS packages share, in POSIX sh. tools/maintscripts.py copies the files whose
# functions a maintainer script uses into it: a preinst runs before its own package is unpacked, so it can source
# nothing. It leaves out comment lines and blank lines, also those of a here-document or a string over several lines.
#
# A path argument is a path on the installed system, without $DPKG_ROOT, which the function adds, unless its comment
# says "on disk". A function returns 0; an unexpected error, such as a full disk, fails the script (set -e), and
# `dpkg --configure -a` or the next install goes on from there. In a composed script $caramos_event is the argument dpkg
# gave it (configure, purge...): inside a function $1 is the function's own.

# caramos_log MESSAGE: on the terminal, which apt keeps in term.log, and in the journal. In a fake root or an image
# build ($DPKG_ROOT is set) the journal is the host's, so nothing goes there.
caramos_log() {
    printf '%s\n' "$*"
    if [ -z "$DPKG_ROOT" ] && command -v logger >/dev/null 2>&1; then
        logger -t caramos-packages -- "$*" || true
    fi
}

# caramos_real PATH: print where PATH is on disk, $DPKG_ROOT included. When PATH is a symlink it is followed inside the
# root: an absolute target means the one in $DPKG_ROOT, not the host's.
caramos_real() {
    local path count target
    path=$1
    count=0
    while [ -L "$DPKG_ROOT$path" ] && [ "$count" -lt 20 ]; do
        target=$(readlink -- "$DPKG_ROOT$path")
        case "$target" in
            /*) path=$target ;;
            *) path=$(dirname -- "$path")/$target ;;
        esac
        path=$(realpath -m -s -- "$path")
        count=$((count + 1))
    done
    printf '%s\n' "$DPKG_ROOT$path"
}

# caramos_settle TEMPORARY FINAL, both on disk: give a written file its name. Synced first, and the folder after it: a
# file renamed before it is on the disk can come back from a power cut as an empty one. Every file the libraries write
# gets its name here. (sync follows a link, so a link itself is left to the sync of the folder.)
caramos_settle() {
    if [ ! -L "$1" ]; then
        sync -- "$1"
    fi
    mv -f -T -- "$1" "$2"
    sync -- "$(dirname -- "$2")"
}

# caramos_copy FROM TO, both on disk: a copy with mode and owner; TO is the old file or the whole new one at every
# moment. An old temporary file is removed, never written through: after a kill it can be a link.
caramos_copy() {
    rm -f -- "$2.caramos-new"
    cp -a -T -- "$1" "$2.caramos-new"
    caramos_settle "$2.caramos-new" "$2"
}

# caramos_md5 FILE, caramos_sha256 FILE, on disk: print the checksum of its content.
caramos_md5() {
    md5sum < "$1" | cut -d ' ' -f 1
}
caramos_sha256() {
    sha256sum < "$1" | cut -d ' ' -f 1
}

# caramos_recorded_md5 OWNER PATH: print the md5 dpkg records for PATH as OWNER shipped it: its Conffiles entry, else
# its line in the package's md5sums. OWNER may be a|b, the first that has one counts. Prints nothing when there is no
# record: unknown path, OWNER not installed or only its conffiles left, a conffile not configured yet (`newconffile`).
caramos_recorded_md5() {
    local owner md5
    for owner in $(printf '%s\n' "$1" | tr '|' ' '); do
        md5=$(
            dpkg-query -W -f '${db:Status-Status}\n${Conffiles}\n' "$owner" 2>/dev/null |
                awk -v path="$2" '
                    NR == 1 && ($1 == "config-files" || $1 == "not-installed") { print "gone"; exit }
                    $1 == path && length($2) == 32 { print $2; exit }
                '
        )
        if [ "$md5" = gone ]; then
            continue
        fi
        if [ -z "$md5" ]; then
            md5=$(
                dpkg-query --control-show "$owner" md5sums 2>/dev/null |
                    awk -v path="${2#/}" '$2 == path { print $1; exit }'
            )
        fi
        if [ -n "$md5" ]; then
            printf '%s\n' "$md5"
            return 0
        fi
    done
}
