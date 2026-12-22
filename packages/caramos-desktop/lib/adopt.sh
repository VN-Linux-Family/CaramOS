# Take over the files that CaramOS wrote into /etc before it had packages (design 4.5). dpkg takes every file that is
# there already for a person's: it asks about it, and keeps it when nobody answers. So a file whose content is, by its
# checksum, one that CaramOS wrote gets out of the way before the unpack, and is deleted when the package's own is in
# its place. Any other content is a person's: it stays, and dpkg leaves the package's version next to it (.dpkg-dist).
#
# tools/maintscripts.py writes one call of each function for every file that a package ships in /etc. After a kill the
# old file can be at PATH.caramos-adopt only. dpkg then wants the package installed again, and that goes on from there;
# it calls the preinst with `upgrade` for it, so the functions never ask whether this is the first install.

# caramos_adopt_preinst PATH SHA256...: SHA256 are the contents that CaramOS is known to have written to PATH, and the
# one that the package ships.
caramos_adopt_preinst() {
    local file path recorded sha256
    path=$1
    file=$DPKG_ROOT$path
    shift
    if [ ! -e "$file" ] && [ ! -L "$file" ]; then
        return 0
    fi
    caramos_adopt_ask || return
    recorded=$(caramos_adopt_recorded "$path") || return
    if [ -n "$recorded" ]; then
        return 0 # dpkg can tell by itself whether a person changed it
    fi
    if [ -f "$file" ] && [ ! -L "$file" ]; then
        sha256=$(caramos_sha256 "$file") || {
            caramos_log "adopt: cannot read $path" >&2
            return 1
        }
        case " $* " in
            *" $sha256 "*)
                if ! caramos_adopt_fixed "$file"; then
                    mv -f -T -- "$file" "$file.caramos-adopt" || return
                    caramos_log "adopt: took over $path"
                    return 0
                fi
                ;;
        esac
    fi
    caramos_log "adopt: kept user file $path"
}

# caramos_adopt_postinst PATH: dpkg has put the package's file in its place by now.
caramos_adopt_postinst() {
    local file md5 recorded
    file=$DPKG_ROOT$1
    if [ -e "$file.caramos-adopt" ]; then
        if [ ! -e "$file" ] && [ ! -L "$file" ]; then
            # The package's file is not here: an administrator diverted PATH. The old one is still in use.
            caramos_adopt_put_back "$1" || return
        else
            if [ -f "$file" ] && [ ! -L "$file" ]; then
                caramos_adopt_ask || return
                recorded=$(caramos_adopt_recorded "$1") || return
                md5=$(caramos_md5 "$file") || {
                    caramos_log "adopt: cannot read $1" >&2
                    return 1
                }
                # Another content is a file that a person made after a kill, with rights of its own.
                if [ "$md5" = "$recorded" ]; then
                    # dpkg gives the next version of a configuration file the rights of the installed one, but it could
                    # not see this one. A person may have closed it: chmod 600 switches an autostart entry off.
                    cp --attributes-only --preserve=mode,ownership -T -- "$file.caramos-adopt" "$file" || return
                    # dpkg does not sync a configuration file: after a power cut the new one could be empty.
                    sync -- "$file" "$(dirname -- "$file")" || return
                fi
            fi
            rm -f -- "$file.caramos-adopt" || return
        fi
    fi
    case "$1" in
        /etc/dconf/db/*) caramos_adopt_set_aside "$1" || return ;;
    esac
}

# caramos_adopt_postrm PATH: the package goes, or its unpack failed.
caramos_adopt_postrm() {
    local file
    file=$DPKG_ROOT$1
    if [ -e "$file.caramos-adopt" ]; then
        if [ -e "$file" ] || [ -L "$file" ]; then
            rm -f -- "$file.caramos-adopt" || return
        else
            caramos_adopt_put_back "$1" || return
        fi
    fi
    if [ "$caramos_event" = purge ]; then
        case "$1" in
            /etc/dconf/db/*) caramos_adopt_forget "$1" || return ;;
        esac
    fi
}

# caramos_adopt_put_back PATH: the old file gets its name again.
caramos_adopt_put_back() {
    mv -f -T -- "$DPKG_ROOT$1.caramos-adopt" "$DPKG_ROOT$1" || return
    caramos_log "adopt: put back $1"
}

# caramos_adopt_set_aside PATH: dconf reads every file of a folder, whatever its ending, and the last name wins. So the
# version that dpkg leaves next to a keyfile would win over the one in use: .dpkg-dist over a person's, .dpkg-old over
# the package's that a person chose, and .dpkg-new over a link, which dpkg never replaces. They go where only root can
# look, because .dpkg-old is a person's file.
caramos_adopt_set_aside() {
    local aside file kind
    aside=var/lib/caramos/set-aside
    for kind in dpkg-dist dpkg-new dpkg-old; do
        file=$DPKG_ROOT$1.$kind
        if [ ! -e "$file" ] && [ ! -L "$file" ]; then
            continue
        fi
        if caramos_adopt_fixed "$file"; then
            caramos_log "adopt: kept user file $1.$kind"
            continue
        fi
        # From inside the root: mkdir -p tries every folder of a path that it is given.
        (cd -- "$DPKG_ROOT/" && mkdir -p -m 700 -- "$aside" && mkdir -p -- "$aside$(dirname -- "$1")") || return
        # A copy, because /var can be another disk.
        caramos_copy "$file" "$DPKG_ROOT/$aside$1.$kind" || return
        rm -f -- "$file" || return
        caramos_log "adopt: set aside $1.$kind"
    done
}

# caramos_adopt_forget PATH: delete what caramos_adopt_set_aside kept, and the folders that nothing else needs.
caramos_adopt_forget() {
    local aside kind
    aside=$DPKG_ROOT/var/lib/caramos/set-aside
    for kind in dpkg-dist dpkg-new dpkg-old; do
        rm -f -- "$aside$1.$kind" "$aside$1.$kind.caramos-new" || return
    done
    if [ -d "$aside" ]; then
        find "$aside" -depth -type d -empty -delete || return
    fi
    if [ -d "${aside%/*}" ]; then
        rmdir --ignore-fail-on-non-empty -- "${aside%/*}" || return
    fi
}

# caramos_adopt_ask: read what dpkg records of the configuration files of all packages. Once per script, because
# dpkg-query reads its whole database each time.
caramos_adopt_ask() {
    if [ -z "$caramos_adopt_conffiles" ]; then
        caramos_adopt_conffiles=Conffiles:$(dpkg-query -W -f '\n${Conffiles}') || return
    fi
}

# caramos_adopt_recorded PATH, after caramos_adopt_ask: print the md5 of the content that dpkg last put there for a
# package, this one or another: when a file moves from one of our packages to another, dpkg compares it with the record
# of the first. There is none before the first configuration, nor when PATH is a link.
caramos_adopt_recorded() {
    # A path can hold spaces, so it is not simply the first word.
    printf '%s\n' "$caramos_adopt_conffiles" | path=$1 awk '
        index($0, " " ENVIRON["path"] " ") == 1 {
            split(substr($0, length(ENVIRON["path"]) + 3), words, " ")
            if (length(words[1]) == 32) { print words[1]; exit }
        }
    '
}

# caramos_adopt_fixed FILE, on disk: whether no rename can replace FILE because a person wanted it so: it or its folder
# has the attribute i or a (chattr), or something is mounted over it. That is no failure, which would stop apt at every
# try. A full or a read-only disk is one.
caramos_adopt_fixed() {
    if [ ! -L "$1" ] && mountpoint -q -- "$1"; then
        return 0
    fi
    lsattr -d -- "$1" "$(dirname -- "$1")/." 2>/dev/null | grep -q '^[^ ]*[ai]' # /. follows a folder that is a link
}
