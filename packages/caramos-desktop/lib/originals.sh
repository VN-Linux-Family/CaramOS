# Put back what CaramOS changed in the files of other packages (design 4.1.1). What a person changed there stays.
#
# Every step that can fail says `|| return`: when the call stands in a condition (`caramos_put_back ... || true`, `if`)
# sh ignores `set -e` in the function too, and the next step would go on with half a file.

# caramos_put_back PATH OWNER SUFFIX SHA256...: give OWNER's file its original content, the reference copy with the md5
# that dpkg records. dpkg then no longer takes the file for edited, and asks nobody about it at OWNER's next update.
# SUFFIX is `-` for a file in use: only a content that CaramOS wrote (SHA256...) goes back. Otherwise it is what a
# diversion of this package added to the name of PATH: nobody reads that file, so whatever is there goes back. Without
# such a diversion the file is somebody else's.
caramos_put_back() {
    local path owner suffix by file recorded sha256 replace copy
    path=$1
    owner=$2
    suffix=${3#-}
    shift 3
    if [ -n "$suffix" ]; then
        by=$(dpkg-divert --listpackage "$path") || return
        if [ -z "$by" ] || [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
            return 0
        fi
    fi
    file=$DPKG_ROOT$path$suffix
    rm -f -- "$file.caramos-new" || return
    if [ ! -e "$file" ] && [ ! -L "$file" ]; then
        return 0
    fi
    recorded=$(caramos_recorded_md5 "$owner" "$path") || return
    if [ -z "$recorded" ]; then
        caramos_log "original: no record of $path, left as it is"
        return 0
    fi
    # Whether what is there may go. Not a link in use, nor a folder: a person made it.
    replace=no
    if [ -f "$file" ] && [ ! -L "$file" ]; then
        if [ "$(caramos_md5 "$file")" = "$recorded" ]; then
            return 0
        fi
        sha256=$(caramos_sha256 "$file")
        case " $* " in
            *" ${sha256:-unreadable} "*) replace=yes ;;
        esac
    fi
    if [ -n "$suffix" ] && { [ -f "$file" ] || [ -L "$file" ]; }; then
        replace=yes
    fi
    if [ "$replace" = no ] || caramos_original_fixed "$file"; then
        caramos_log "original: kept user file $path"
        return 0
    fi
    for copy in "$DPKG_ROOT"/usr/share/caramos/originals/*"$path"; do
        if [ -f "$copy" ] && [ "$(caramos_md5 "$copy")" = "$recorded" ]; then
            cp --preserve=mode -T -- "$copy" "$file.caramos-new" || return
            caramos_original_settle "$file" || return
            caramos_log "original: put back $path"
            return 0
        fi
    done
    caramos_log "original: no copy of $path matches $recorded, left as it is"
}

# caramos_line_back PATH OLD NEW: in a regular file with exactly one line OLD, that line becomes NEW, and every other
# byte stays. For a file that a person or the installer may have edited as well (/etc/default/grub).
caramos_line_back() {
    local file number new
    file=$DPKG_ROOT$1
    rm -f -- "$file.caramos-new" || return
    if [ ! -f "$file" ] || [ -L "$file" ]; then
        return 0
    fi
    # LC_ALL=C and -a: the file may hold bytes that are no text in the language of the system. grep exits 1 when there
    # is no such line, and 2 when it could not read the file.
    number=$(LC_ALL=C grep -naxF -e "$2" -- "$file") || [ "$?" = 1 ] || return
    number=$(printf '%s\n' "$number" | cut -d : -f 1) || return
    case "$number" in
        '' | *[!0-9]*) return 0 ;; # none, or one number per line: several
    esac
    if caramos_original_fixed "$file"; then
        caramos_log "original: kept user file $1"
        return 0
    fi
    new=$(printf '%s\n' "$3" | LC_ALL=C sed 's/[\\&/]/\\&/g') || return
    # sed, not awk: it adds no line end to a last line that has none. Closed to everybody else until it has the mode of
    # the file, which a person may have closed.
    (
        umask 077
        LC_ALL=C sed "${number}s/.*/$new/" < "$file" > "$file.caramos-new"
    ) || return
    caramos_original_settle "$file" || return
    caramos_log "original: put back one line of $1"
}

# caramos_original_settle FILE, on disk: FILE.caramos-new holds the new content; it gets FILE's mode and owner, then its
# name. In the place of a link it keeps its own.
caramos_original_settle() {
    if [ ! -L "$1" ]; then
        cp --attributes-only --preserve=mode,ownership -T -- "$1" "$1.caramos-new" || return
    fi
    caramos_settle "$1.caramos-new" "$1"
}

# caramos_original_fixed FILE, on disk: whether no rename can replace FILE because a person wanted it so: it or its
# folder has the attribute i or a (chattr), or something is mounted over it. That is no failure, which would stop apt at
# every try. A full or a read-only disk is one.
caramos_original_fixed() {
    if [ ! -L "$1" ] && mountpoint -q -- "$1"; then
        return 0
    fi
    lsattr -d -- "$1" "$(dirname -- "$1")" 2>/dev/null | grep -q '^[^ ]*[ai]'
}
