# Put back what CaramOS changed in the files of other packages (design 4.1.1). What a person changed there stays.
#
# A step whose failure would put half a text in place says `|| return`: in `caramos_put_back ... || true` the shell
# ignores `set -e`, also inside the function.

# caramos_put_back PATH OWNER SUFFIX SHA256...: give OWNER's file its original content, the reference copy with the md5
# that dpkg records. dpkg then no longer takes the file for edited, and asks nobody about it at OWNER's next update.
# SUFFIX is `-` for a file in use: only a content that CaramOS wrote (SHA256...) goes back. Otherwise it is what a
# diversion added to the name of PATH: nobody reads that file, so whatever is there goes back.
caramos_put_back() {
    local path owner suffix file recorded sha256 known copy
    path=$1
    owner=$2
    suffix=${3#-}
    shift 3
    file=$DPKG_ROOT$path$suffix
    rm -f -- "$file.caramos-new"
    if [ ! -e "$file" ] && [ ! -L "$file" ]; then
        return 0
    fi
    recorded=$(caramos_recorded_md5 "$owner" "$path")
    if [ -z "$recorded" ]; then
        caramos_log "original: no record of $path, left as it is"
        return 0
    fi
    known=
    if [ -L "$file" ]; then
        known=$suffix
    elif [ -f "$file" ]; then
        if [ "$(caramos_md5 "$file")" = "$recorded" ]; then
            return 0
        fi
        sha256=$(caramos_sha256 "$file")
        case " $* " in
            *" ${sha256:-unreadable} "*) known=yes ;;
            *) known=$suffix ;;
        esac
    fi
    if [ -z "$known" ]; then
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
    rm -f -- "$file.caramos-new"
    if [ ! -f "$file" ] || [ -L "$file" ]; then
        return 0
    fi
    # LC_ALL=C and -a: the file may hold bytes that are no text in the language of the system.
    number=$(LC_ALL=C grep -naxF -e "$2" -- "$file" | cut -d : -f 1)
    case "$number" in
        '' | *[!0-9]*) return 0 ;; # none, or one number per line: several
    esac
    new=$(printf '%s\n' "$3" | LC_ALL=C sed 's/[\\&/]/\\&/g')
    # sed, not awk: it adds no line end to a last line that has none.
    LC_ALL=C sed "${number}s/.*/$new/" < "$file" > "$file.caramos-new" || return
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
