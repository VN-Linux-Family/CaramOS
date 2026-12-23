# Put back what CaramOS changed in the files of other packages (design 4.1.1). What a person changed there stays.
#
# Every step that can fail says `|| return`: when the call stands in a condition (`caramos_put_back ... || true`, `if`)
# sh ignores `set -e` in the function too, and the next step would go on with half a file.

# caramos_put_back PATH OWNER SUFFIX SHA256...: give OWNER's file its original content, the reference copy with the md5
# that dpkg records. dpkg then no longer takes the file for edited, and asks nobody about it at OWNER's next update.
# SUFFIX is `-` for a file in use: only a content that CaramOS wrote (SHA256...) goes back. It is the same for one that
# a .hide line of this package keeps out of use, at the name the diversion gives it: a person's stays there, and comes
# back when the package goes. Otherwise SUFFIX is what a diversion of this package added to the name of PATH: nobody
# reads that file, so whatever is there goes back. Without such a diversion the file is somebody else's.
caramos_put_back() {
    local path owner suffix by file diverted recorded md5 sha256 replace copy
    path=$1
    owner=$2
    suffix=${3#-}
    shift 3
    diverted=$path$suffix
    by=$(dpkg-divert --listpackage "$path") || return
    if [ -z "$by" ] || [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
        if [ -n "$suffix" ]; then
            return 0
        fi
    elif [ -z "$suffix" ]; then
        diverted=$(dpkg-divert --truename "$path") || return
    fi
    file=$DPKG_ROOT$diverted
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
        if md5=$(caramos_md5 "$file"); then
            if [ "$md5" = "$recorded" ]; then
                return 0
            fi
        elif [ -z "$suffix" ]; then # else it goes back, whatever a damaged disk left of it
            caramos_original_unreadable "$path" || return
        fi
        if [ -z "$suffix" ]; then
            sha256=$(caramos_sha256 "$file") || caramos_original_unreadable "$path" || return
            case " $* " in
                *" $sha256 "*) replace=yes ;;
            esac
        fi
    fi
    if [ -n "$suffix" ] && { [ -f "$file" ] || [ -L "$file" ]; }; then
        replace=yes
    fi
    if [ "$replace" = no ] || caramos_fixed "$file"; then
        caramos_log "original: kept user file $path"
        return 0
    fi
    for copy in "$DPKG_ROOT"/usr/share/caramos/originals/*"$path"; do
        if [ ! -f "$copy" ]; then
            continue
        fi
        md5=$(caramos_md5 "$copy") || caramos_original_unreadable "${copy#"$DPKG_ROOT"}" || return
        if [ "$md5" != "$recorded" ]; then
            continue
        fi
        cp --preserve=mode -T -- "$copy" "$file.caramos-new" || return
        if [ ! -L "$file" ]; then # else it keeps the mode of the copy
            cp --attributes-only --preserve=mode,ownership -T -- "$file" "$file.caramos-new" || return
        fi
        caramos_settle "$file.caramos-new" "$file" || return
        caramos_log "original: put back $path"
        return 0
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
    number=$(LC_ALL=C grep -naxF -e "$2" -- "$file") || [ "$?" = 1 ] || caramos_original_unreadable "$1" || return
    number=$(printf '%s\n' "$number" | cut -d : -f 1) || return
    case "$number" in
        '' | *[!0-9]*) return 0 ;; # none, or one number per line: several
    esac
    if caramos_fixed "$file"; then
        caramos_log "original: kept user file $1"
        return 0
    fi
    new=$(printf '%s\n' "$3" | LC_ALL=C sed 's/[\\&/]/\\&/g') || return
    # Mode and owner before the first byte: a person may have closed the file to others.
    cp --attributes-only --preserve=mode,ownership -T -- "$file" "$file.caramos-new" || return
    # sed, not awk: it adds no line end to a last line that has none.
    LC_ALL=C sed "${number}s/.*/$new/" < "$file" > "$file.caramos-new" || return
    caramos_settle "$file.caramos-new" "$file" || return
    caramos_log "original: put back one line of $1"
}

# caramos_original_unreadable PATH: say which file it is, because md5sum and sha256sum do not, and fail.
caramos_original_unreadable() {
    caramos_log "original: cannot read $1" >&2
    return 1
}
