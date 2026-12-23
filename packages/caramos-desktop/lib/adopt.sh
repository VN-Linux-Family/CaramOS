# Take over the files that CaramOS wrote into /etc before it had packages (design 4.5). dpkg takes every file that is
# there already for a person's: it asks about it, and keeps it when nobody answers. So a file whose content is, by its
# checksum, one that CaramOS wrote gets out of the way before the unpack, and is deleted when the package's own is in
# its place. Any other content is a person's: it stays, and dpkg leaves the package's version next to it (.dpkg-dist).
#
# dpkg gives a file its name and notes the checksum after that. After a power cut in between it says `newconffile` until
# the package's next version, for which the file would be a person's, or a new one when a person has deleted it. That
# version's preinst knows better: the installed postinst names the content that was put there.
#
# tools/maintscripts.py writes one call of each function for every file that a package ships in /etc. After a kill the
# old file can be at PATH.caramos-adopt only. dpkg then wants the package installed again, and that goes on from there;
# it calls the preinst with `upgrade` for it, so the functions never ask whether this is the first install.

# caramos_adopt_preinst PATH SHA256...: SHA256 are the contents that CaramOS is known to have written to PATH, and the
# one that the package ships.
caramos_adopt_preinst() {
    local file md5 ours path recorded sha256
    path=$1
    file=$DPKG_ROOT$path
    shift
    if [ ! -e "$file" ] && [ ! -L "$file" ]; then
        caramos_adopt_note_deleted "$path" || return
        return 0
    fi
    caramos_adopt_ask || return
    recorded=$(caramos_adopt_recorded "$path") || return
    case "$recorded" in
        'own '*) return 0 ;; # dpkg can tell by itself whether a person changed it
    esac
    if [ -n "$recorded" ] && [ -f "$file" ] && [ ! -L "$file" ]; then
        # dpkg compares it with what another package had there, one of ours before the file moved, or a removed one. If
        # it were gone, dpkg would take it for deleted by a person.
        md5=$(caramos_md5 "$file") || caramos_adopt_unreadable "$path" || return
        if [ "other $md5" = "$recorded" ]; then
            return 0
        fi
    elif [ -f "$file" ] && [ ! -L "$file" ]; then
        sha256=$(caramos_sha256 "$file") || caramos_adopt_unreadable "$path" || return
        ours=
        case " $* " in
            *" $sha256 "*) ours=yes ;;
            *) if [ "$sha256" = "$(caramos_adopt_installed "$path")" ]; then ours=yes; fi ;;
        esac
        if [ -n "$ours" ] && ! caramos_fixed "$file"; then
            mv -f -T -- "$file" "$file.caramos-adopt" || return
            caramos_log "adopt: took over $path"
            return 0
        fi
    fi
    caramos_log "adopt: kept user file $path"
}

# caramos_adopt_postinst PATH SHA256: dpkg has put the package's file in its place by now; SHA256 is its content. What
# dpkg records of it does not count here: dpkg notes the checksum after it has moved the file, and after a cut in
# between it never does (it says `newconffile` until the package's next version).
caramos_adopt_postinst() {
    local file sha256
    file=$DPKG_ROOT$1
    caramos_adopt_sums="$caramos_adopt_sums $1=$2 " # for caramos_adopt_shipped
    if [ -e "$DPKG_ROOT/var/lib/caramos/deleted$1" ]; then
        # dpkg has a record of the file from now on, and takes its absence for a person's wish by itself.
        if [ -f "$file" ] && [ ! -L "$file" ] && ! caramos_fixed "$file"; then
            sha256=$(caramos_sha256 "$file") || caramos_adopt_unreadable "$1" || return
            if [ "$sha256" = "$2" ]; then
                rm -f -- "$file" || return
                caramos_log "adopt: $1 stays deleted"
            fi
        fi
        caramos_adopt_drop_note "$1" || return # last: after a kill the above needs it again
    fi
    # After a cut between the unpack and this script, caramos-ota put a copy of the old file at PATH before the login
    # screen (its unfinished.put_back). dpkg took the copy for a person's file and kept it: while nobody has changed
    # it since, the package's file takes its place. Whoever configures the package, apt of a person included.
    # dpkg leaves no .dpkg-dist when the old content is the package's: one with another content is an older one.
    if [ -f "$file.dpkg-dist" ] && [ ! -L "$file.dpkg-dist" ] && [ -f "$file" ] && [ ! -L "$file" ] &&
        [ -f "$file.caramos-adopt" ] && [ ! -L "$file.caramos-adopt" ] &&
        cmp -s -- "$file" "$file.caramos-adopt" && ! caramos_fixed "$file"; then
        sha256=$(caramos_sha256 "$file.dpkg-dist") || caramos_adopt_unreadable "$1.dpkg-dist" || return
        if [ "$sha256" = "$2" ]; then
            # The copy's rights count below: a person may have closed it since.
            cp --attributes-only --preserve=mode,ownership -T -- "$file" "$file.caramos-adopt" || return
            mv -f -T -- "$file.dpkg-dist" "$file" || return
            caramos_log "adopt: replaced the put-back copy of $1"
        fi
    fi
    if [ -e "$file.caramos-adopt" ]; then
        if [ ! -e "$file" ] && [ ! -L "$file" ]; then
            # The package's file is not here: an administrator diverted PATH. The old one is still in use.
            caramos_adopt_put_back "$1" || return
        else
            if [ -f "$file" ] && [ ! -L "$file" ]; then
                sha256=$(caramos_sha256 "$file") || caramos_adopt_unreadable "$1" || return
                # Another content is a file that a person made after a kill, with rights of its own.
                if [ "$sha256" = "$2" ]; then
                    # dpkg gives the next version of a configuration file the rights of the installed one, but it could
                    # not see this one. A person may have closed it: chmod 600 switches an autostart entry off. Only
                    # what would let others change CaramOS's content goes: root runs some of these files.
                    chmod go-w,ug-s -- "$file.caramos-adopt" || return
                    cp --attributes-only --preserve=mode,ownership -T -- "$file.caramos-adopt" "$file" || return
                    # dpkg does not sync a configuration file: after a power cut the new one could be empty.
                    sync -- "$file" "$(dirname -- "$file")" || return
                fi
            fi
            rm -f -- "$file.caramos-adopt" || return
        fi
    fi
    if caramos_adopt_alone "$1"; then
        caramos_adopt_set_aside "$1" || return
    fi
}

# caramos_adopt_shipped PATH, in the postinst at `configure`, after the calls of caramos_adopt_postinst: print the sha256
# of what this package ships at PATH, nothing when it ships no file there. For a fragment that has to tell the package's
# file from a person's: after a cut dpkg's record does not (caramos_adopt_postinst).
caramos_adopt_shipped() {
    local rest
    case "$caramos_adopt_sums" in
        *" $1="*)
            rest=${caramos_adopt_sums#*" $1="}
            printf '%s\n' "${rest%% *}"
            ;;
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
    if [ -e "$DPKG_ROOT/var/lib/caramos/deleted$1" ]; then
        caramos_adopt_drop_note "$1" || return
    fi
    if [ "$caramos_event" = purge ] && caramos_adopt_alone "$1"; then
        caramos_adopt_forget "$1" || return
    fi
}

# caramos_adopt_put_back PATH: the old file gets its name again.
caramos_adopt_put_back() {
    mv -f -T -- "$DPKG_ROOT$1.caramos-adopt" "$DPKG_ROOT$1" || return
    caramos_log "adopt: put back $1"
}

# caramos_adopt_unreadable PATH: say which file it is, because sha256sum and md5sum do not, and fail.
caramos_adopt_unreadable() {
    caramos_log "adopt: cannot read $1" >&2
    return 1
}

# caramos_adopt_alone PATH: whether PATH is in a folder of which every file is used, whatever its ending, so that no
# other version may lie next to it. dconf reads all of them, and the last name wins; useradd copies all of /etc/skel
# into a new home.
caramos_adopt_alone() {
    case "$1" in
        /etc/dconf/db/* | /etc/skel/*) return 0 ;;
    esac
    return 1
}

# caramos_adopt_set_aside PATH: move what dpkg leaves next to the version in use: .dpkg-dist next to a person's,
# .dpkg-old next to the package's that a person chose, .dpkg-new next to a link, which dpkg never replaces. They go
# where only root can look, because .dpkg-old is a person's file.
caramos_adopt_set_aside() {
    local aside file kind
    aside=var/lib/caramos/set-aside
    for kind in dpkg-dist dpkg-new dpkg-old; do
        file=$DPKG_ROOT$1.$kind
        if [ ! -e "$file" ] && [ ! -L "$file" ]; then
            continue
        fi
        if caramos_fixed "$file"; then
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

# caramos_adopt_installed PATH, in the preinst: print the sha256 of what the installed version put at PATH, as its
# postinst names it (caramos_adopt_postinst PATH SHA256). Nothing when it names none, or when there is no such script: at
# the first install, or after a removal.
caramos_adopt_installed() {
    dpkg-query --control-show "$DPKG_MAINTSCRIPT_PACKAGE" postinst 2>/dev/null | path=$1 awk '
        BEGIN { call = "caramos_adopt_postinst "; plain = ENVIRON["path"] " "; quoted = "\047" ENVIRON["path"] "\047 " }
        {
            sub(/^[ \t]+/, "")
            if (index($0, call) != 1) { next }
            words = substr($0, length(call) + 1)
            if (index(words, plain) == 1) {
                sum = substr(words, length(plain) + 1)
            } else if (index(words, quoted) == 1) {
                sum = substr(words, length(quoted) + 1)
            } else {
                next
            }
            if (length(sum) == 64 && sum !~ /[^0-9a-f]/) { print sum; exit }
        }
    '
}

# caramos_adopt_note_deleted PATH, in the preinst, when nothing is at PATH: note it for the postinst when a person has
# deleted the file and dpkg cannot tell, because a cut kept it from noting the checksum. dpkg would lay the file down
# again. The file was there when dpkg has a record of another file of the package: it was configured. Its .dpkg-new or
# our .caramos-adopt says that the file has yet to come, and --force-confmiss that somebody wants it back.
caramos_adopt_note_deleted() {
    local file folder
    file=$DPKG_ROOT$1
    case ",$DPKG_FORCE," in
        *,confmiss,*) return 0 ;;
    esac
    if [ -e "$file.dpkg-new" ] || [ -L "$file.dpkg-new" ] || [ -e "$file.caramos-adopt" ]; then
        return 0
    fi
    caramos_adopt_ask || return
    if [ "$(caramos_adopt_lost "$1")" != lost ]; then
        return 0
    fi
    folder=var/lib/caramos/deleted$(dirname -- "$1") || return
    # From inside the root: mkdir -p tries every folder of a path that it is given.
    (cd -- "$DPKG_ROOT/" && mkdir -p -- "$folder") || return
    : > "$DPKG_ROOT/var/lib/caramos/deleted$1" || return
}

# caramos_adopt_drop_note PATH: delete the note of caramos_adopt_note_deleted, and the folders that nothing else needs.
caramos_adopt_drop_note() {
    local notes
    notes=$DPKG_ROOT/var/lib/caramos/deleted
    rm -f -- "$notes$1" || return
    find "$notes" -depth -type d -empty -delete || return
    rmdir --ignore-fail-on-non-empty -- "${notes%/*}" || return
}

# caramos_adopt_ask: read what dpkg records of the configuration files of all packages. Once per script, because
# dpkg-query reads its whole database each time.
caramos_adopt_ask() {
    if [ -z "$caramos_adopt_conffiles" ]; then
        caramos_adopt_conffiles=$(dpkg-query -W -f '${Package}\n${Conffiles}\n') || return
    fi
}

# caramos_adopt_recorded PATH, after caramos_adopt_ask: print `own` and the md5 of the content that dpkg last put there
# for this package, else `other` and that of another package. dpkg compares the file with either. There is none before
# the first configuration, nor when PATH is a link.
caramos_adopt_recorded() {
    # A path can hold spaces, so it is not simply the first word. A package's name stands before its lines.
    printf '%s\n' "$caramos_adopt_conffiles" | path=$1 awk '
        !/^ / { package = $0 }
        index($0, " " ENVIRON["path"] " ") == 1 {
            split(substr($0, length(ENVIRON["path"]) + 3), words, " ")
            if (length(words[1]) != 32) { next }
            if (package == ENVIRON["DPKG_MAINTSCRIPT_PACKAGE"]) { own = words[1] } else { other = words[1] }
        }
        END { if (own != "") { print "own " own } else if (other != "") { print "other " other } }
    '
}

# caramos_adopt_lost PATH, after caramos_adopt_ask: print `lost` when dpkg says `newconffile` of this package's PATH and
# has a checksum of another file of the package.
caramos_adopt_lost() {
    printf '%s\n' "$caramos_adopt_conffiles" | path=$1 awk '
        !/^ / { own = ($0 == ENVIRON["DPKG_MAINTSCRIPT_PACKAGE"]) }
        own && index($0, " " ENVIRON["path"] " newconffile") == 1 { lost = 1 }
        own && / [0-9a-f]+( obsolete)?$/ {
            count = split($0, words, " ")
            sum = words[count] == "obsolete" ? words[count - 1] : words[count]
            if (length(sum) == 32) { others = 1 }
        }
        END { if (lost && others) { print "lost" } }
    '
}
