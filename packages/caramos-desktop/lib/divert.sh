# Diversions of files of other packages, undone on removal (design 4.4). tools/maintscripts.py writes the calls of
# caramos_hide, caramos_replace, caramos_diversions_keep and caramos_undivert_all; lib/patches.sh uses caramos_divert.
#
# PATH is a target path, and its diverted name is PATH and SUFFIX. A script can be killed before any command here, and
# the next one goes on from there, because of this order: the owner's file is whole at its diverted name before the
# diversion is recorded, and only then does anything take its place at PATH; on the way back it is at PATH again before
# the diversion goes. Read a diversion's state from dpkg and the disk each time, never from what an earlier run did.
#
# Every step that can fail says `|| return`: in a function that is called behind `if`, `!`, && or ||, and in all that it
# calls, sh ignores `set -e`.

# caramos_hide PATH OWNER LOCAL: nothing at PATH. LOCAL is `local`, to take over a local diversion that a migration
# made, or empty.
caramos_hide() {
    local file
    caramos_divert_original "$1" "$2" "$3" || { [ $? = 1 ]; return; } # to leave PATH alone is no failure
    file=$DPKG_ROOT$1
    if caramos_divert_there "$file"; then
        rm -f -- "$file" || return
        sync -- "$(dirname -- "$file")" || return
    fi
}

# caramos_replace PATH OWNER DESTINATION LOCAL: a relative link to our own file at PATH.
caramos_replace() {
    local file folder link
    if [ ! -e "$(caramos_real "$3")" ]; then
        caramos_log "divert: $3 is missing, $1 stays as it is"
        return 0
    fi
    caramos_divert_original "$1" "$2" "$4" || { [ $? = 1 ]; return; } # as in caramos_hide
    file=$DPKG_ROOT$1
    folder=$(dirname -- "$1")
    link=$(realpath -m -s --relative-to="$folder" -- "$3") || return
    if [ ! -L "$file" ] || [ "$(readlink -- "$file")" != "$link" ]; then
        # The owner is not installed. (From inside the root: mkdir -p tries every folder of a path that it is given.)
        if [ ! -d "$DPKG_ROOT$folder" ]; then
            (cd -- "$DPKG_ROOT/" && mkdir -p -- ".$folder") || return
        fi
        rm -f -- "$file.caramos-new" || return
        ln -s -T -- "$link" "$file.caramos-new" || return
        caramos_settle "$file.caramos-new" "$file" || return
    fi
}

# caramos_diversions_keep PATH...: undo this package's other diversions, which an older version made.
caramos_diversions_keep() {
    local path paths
    paths=$(caramos_divert_list) || return
    for path in $paths; do
        case " $* " in
            *" $path "*) ;;
            *) caramos_undivert "$path" || return ;;
        esac
    done
}

# caramos_undivert_all PATH SUFFIX OWNER...: undo them all, these in this order, so that no file is left calling one
# that has already gone back. The names stand in the script, because the package's files may be gone by now.
caramos_undivert_all() {
    local by path paths
    while [ $# -gt 0 ]; do
        caramos_divert_tidy "$DPKG_ROOT$1" "$DPKG_ROOT$1$2" || return
        by=$(dpkg-divert --listpackage "$1") || return
        case "$by" in
            "$DPKG_MAINTSCRIPT_PACKAGE") caramos_undivert "$1" || return ;;
            "")
                # Only on a removal. When an installation is refused (abort-install) or long after the removal (purge) a
                # file of that name is somebody else's.
                if [ "$caramos_event" = remove ]; then
                    caramos_divert_finish "$1" "$2" "$3" || return
                fi
                ;;
        esac
        shift 3
    done
    paths=$(caramos_divert_list) || return
    for path in $paths; do
        caramos_undivert "$path" || return
    done
}

# caramos_divert PATH SUFFIX OWNER LOCAL: divert PATH to PATH and SUFFIX, where the original then is. PATH keeps its
# content until the caller renames something over it. Returns 0 when this package diverts PATH now and may change it, 1
# when PATH is left alone, with a log line and nothing changed, and 2 when a command failed.
caramos_divert() {
    local by diverted file
    caramos_divert_allowed "$1" "$2" "$4" || return
    file=$DPKG_ROOT$1
    diverted=$file$2
    caramos_divert_tidy "$file" "$diverted" || return 2
    by=$(dpkg-divert --listpackage "$1") || return 2
    if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ] && [ "$(dpkg-divert --truename "$1")" != "$1$2" ]; then
        # An older version of this package used another suffix.
        caramos_undivert "$1" || return 2
        by=
    fi
    case "$by" in
        "$DPKG_MAINTSCRIPT_PACKAGE")
            # The original is at PATH when a removal was cut (caramos_undivert).
            if ! caramos_divert_there "$diverted" && caramos_divert_plain "$file" &&
                [ -n "$(caramos_divert_owners "$1")" ]; then
                caramos_copy "$file" "$diverted" || return 2
            fi
            ;;
        LOCAL)
            caramos_log "divert: took over the local diversion of $1"
            if ! caramos_divert_there "$diverted.dpkg-new"; then
                caramos_divert_waiting "$file" "$diverted" || return 2
            fi
            dpkg-divert --quiet --local --no-rename --remove "$1" || return 2
            caramos_divert_add "$1" "$2" || return 2
            ;;
        *)
            if ! { caramos_divert_copy "$1" "$2" "$3" && caramos_divert_waiting "$file" "$diverted" &&
                caramos_divert_add "$1" "$2"; }; then
                # Without the diversion nothing would tell later that this is a copy of ours.
                rm -f -- "$diverted.caramos-new" "$diverted.dpkg-new"
                if caramos_divert_same "$diverted" "$file"; then
                    rm -f -- "$diverted"
                fi
                return 2
            fi
            ;;
    esac
    # From here on dpkg looks only at the diverted name.
    rm -f -- "$file.dpkg-new" || return 2
    caramos_divert_kept "$file" "$diverted" || return 2
}

# caramos_undivert PATH: give PATH back to its owner, when this package diverts it. The diverted file replaces what
# stands at PATH, unless it is damaged or PATH cannot be changed.
caramos_undivert() {
    local by diverted file owners
    by=$(dpkg-divert --listpackage "$1") || return
    if [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
        return 0
    fi
    file=$DPKG_ROOT$1
    diverted=$(dpkg-divert --truename "$1") || return
    diverted=$DPKG_ROOT$diverted
    owners=$(caramos_divert_owners "$1") || return
    caramos_divert_tidy "$file" "$diverted" || return
    if caramos_divert_frozen "$file"; then
        caramos_log "divert: $1 cannot be changed, left alone"
        rm -f -- "$diverted" || return
    elif caramos_divert_damaged "$1"; then
        caramos_log "divert: ${diverted#"$DPKG_ROOT"} is damaged, $1 stays as it is"
        rm -f -- "$diverted" || return
    elif caramos_divert_plain "$diverted" && [ -n "$owners" ] && [ "${1#/etc/}" = "$1" ]; then
        caramos_settle "$diverted" "$file" || return
    elif caramos_divert_there "$diverted"; then
        # These keep the diverted name too until the diversion is gone. A conffile that is not there while its owner is
        # configured was deleted by a person, for all dpkg knows: it would ask, or never install the new version. And a
        # second run would take a link, or a file that no package lists, for one of ours.
        if ! caramos_divert_same "$diverted" "$file"; then
            ln -T -- "$diverted" "$file.caramos-new" || return
            caramos_settle "$file.caramos-new" "$file" || return
        fi
    elif [ -L "$file" ] || [ -z "$owners" ]; then
        rm -f -- "$file" || return
        caramos_divert_rmdir "$(dirname -- "$1")"
    fi
    caramos_divert_waiting "$diverted" "$file" || return
    caramos_divert_kept "$diverted" "$file" || return
    dpkg-divert --quiet --package "$DPKG_MAINTSCRIPT_PACKAGE" --no-rename --remove "$1" || return
    rm -f -- "$diverted" "$diverted.dpkg-new" || return
}

# caramos_divert_allowed PATH SUFFIX LOCAL: may this package divert PATH and change it? Not when somebody else diverts
# it; only when LOCAL is `local`, a local diversion to exactly PATH and SUFFIX is a migration's. (.distrib is also
# dpkg-divert's own default name, so one that no line declares is an administrator's.) And not when a person made sure
# that the file stays as it is: such a file must not stop every later run of dpkg.
caramos_divert_allowed() {
    local by
    by=$(dpkg-divert --listpackage "$1") || return 2
    case "$by" in
        "" | "$DPKG_MAINTSCRIPT_PACKAGE") ;;
        *)
            if [ "$by" != LOCAL ] || [ "$3" != local ] || [ "$(dpkg-divert --truename "$1")" != "$1$2" ]; then
                caramos_log "divert: $1 is already diverted by $by, left alone"
                return 1
            fi
            ;;
    esac
    if caramos_divert_frozen "$DPKG_ROOT$1"; then
        caramos_log "divert: $1 cannot be changed, left alone"
        return 1
    fi
}

# caramos_divert_original PATH OWNER LOCAL: caramos_divert to .distrib, for hide and replace. They leave no file of
# their own at PATH, so one that came there since, while there is no diverted file, is somebody's: it is kept, although
# no package lists it.
caramos_divert_original() {
    local by
    by=$(dpkg-divert --listpackage "$1") || return 2
    if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ] && ! caramos_divert_there "$DPKG_ROOT$1.distrib" &&
        caramos_divert_plain "$DPKG_ROOT$1"; then
        caramos_copy "$DPKG_ROOT$1" "$DPKG_ROOT$1.distrib" || return 2
    fi
    caramos_divert "$1" .distrib "$2" "$3"
}

# caramos_divert_copy PATH SUFFIX OWNER: a copy of the file at PATH to its diverted name. A file that is there already
# is the original only when a run was cut while a local diversion changed hands: then it is as the owner shipped it, and
# the one at PATH is not. Any other is from another time, and the one at PATH counts.
caramos_divert_copy() {
    local recorded
    if ! caramos_divert_there "$DPKG_ROOT$1"; then
        return 0
    fi
    recorded=$(caramos_recorded_md5 "$3" "$1") || return
    if ! caramos_divert_is "$DPKG_ROOT$1$2" "$recorded" || caramos_divert_is "$DPKG_ROOT$1" "$recorded"; then
        caramos_copy "$DPKG_ROOT$1" "$DPKG_ROOT$1$2" || return
    fi
}

# caramos_divert_add PATH SUFFIX: record the diversion.
caramos_divert_add() {
    dpkg-divert --quiet --package "$DPKG_MAINTSCRIPT_PACKAGE" --no-rename --divert "$1$2" --add "$1"
}

# caramos_divert_finish PATH SUFFIX OWNER: PATH has no diversion, but a cut run may have left the diverted file. Next to
# the same file at PATH it is a second copy. As the owner shipped it, next to something else, it is the original: the
# run was cut while a local diversion changed hands. Any other file is not ours.
caramos_divert_finish() {
    local diverted file recorded
    file=$DPKG_ROOT$1
    diverted=$file$2
    rm -f -- "$diverted.dpkg-new" || return
    recorded=$(caramos_recorded_md5 "$3" "$1") || return
    if caramos_divert_same "$diverted" "$file"; then
        rm -f -- "$diverted" || return
    elif caramos_divert_is "$diverted" "$recorded" && ! caramos_divert_frozen "$file"; then
        caramos_settle "$diverted" "$file" || return
    fi
}

# caramos_divert_damaged PATH: did a power cut take the diverted file, while a file of ours is whole at PATH? That is so
# when it is neither what dpkg recorded nor the same as the one at PATH; without a record, when it is empty.
caramos_divert_damaged() {
    local diverted file recorded
    file=$DPKG_ROOT$1
    diverted=$DPKG_ROOT$(dpkg-divert --truename "$1")
    if ! caramos_divert_plain "$file" || ! caramos_divert_plain "$diverted" ||
        caramos_divert_same "$diverted" "$file"; then
        return 1
    fi
    recorded=$(caramos_recorded_md5 "$(caramos_divert_owners "$1")" "$1")
    if [ -n "$recorded" ]; then
        ! caramos_divert_is "$diverted" "$recorded"
    else
        [ ! -s "$diverted" ]
    fi
}

# caramos_divert_frozen FILE, on disk: did a person make sure that nothing replaces this file: chattr +i or +a, or
# something mounted over it? Then it gets no second name either, although its folder takes new files. (On a full or
# read-only disk the folder takes none, and the next command says so.)
caramos_divert_frozen() {
    local name status
    name=$1.caramos-orig
    if ! caramos_divert_plain "$1"; then
        return 1
    fi
    status=1
    rm -f -- "$name"
    if ! ln -T -- "$1" "$name" 2>/dev/null && touch -- "$name" 2>/dev/null; then
        status=0
    fi
    rm -f -- "$name"
    return "$status"
}

# caramos_divert_list: print the paths that this package diverts.
caramos_divert_list() {
    local all
    all=$(LC_ALL=C dpkg-divert --list) || return
    printf '%s\n' "$all" |
        awk -v package="$DPKG_MAINTSCRIPT_PACKAGE" '$1 == "diversion" && $6 == "by" && $7 == package { print $3 }'
}

# caramos_divert_owners PATH: print the packages that list PATH, as a|b; nothing when none does. Whoever diverts it is
# no owner.
caramos_divert_owners() {
    { LC_ALL=C dpkg-query -S "$1" 2>/dev/null || true; } |
        awk '!/^(diversion by|local diversion) / { sub(/: \/.*/, ""); gsub(/, /, "|"); print; exit }'
}

# caramos_divert_waiting FROM TO, both on disk: the new version of a conffile (.dpkg-new) that its unpacked package has
# not configured yet gets TO's name too. dpkg looks for it next to the file, wherever that is at the moment, and without
# it the old content would stay. The caller deletes the other name when the diversion has changed.
caramos_divert_waiting() {
    rm -f -- "$2.dpkg-new" || return
    if caramos_divert_there "$1.dpkg-new"; then
        ln -T -- "$1.dpkg-new" "$2.dpkg-new" || return
    fi
}

# caramos_divert_kept FROM TO, both on disk: the versions of a conffile that dpkg keeps next to it go with it, because
# that is where dpkg writes the next ones.
caramos_divert_kept() {
    local kind
    for kind in dpkg-dist dpkg-old; do
        if caramos_divert_there "$1.$kind"; then
            mv -f -T -- "$1.$kind" "$2.$kind" || return
        fi
    done
}

# caramos_divert_rmdir FOLDER, a target path: delete the folders that only our file needed: empty, and of no package.
caramos_divert_rmdir() {
    local folder
    folder=$1
    while [ "$folder" != / ] && [ -z "$(caramos_divert_owners "$folder")" ] &&
        rmdir -- "$DPKG_ROOT$folder" 2>/dev/null; do
        folder=$(dirname -- "$folder")
    done
}

# caramos_divert_tidy FILE DIVERTED, both on disk: delete what a cut run left next to them. By name: migrations left
# backups that are called *.caramos-*-backup.
caramos_divert_tidy() {
    rm -f -- "$1.caramos-new" "$1.caramos-out" "$1.caramos-orig" "$2.caramos-new" "$2.caramos-out" "$2.caramos-orig"
}

# Questions about files on disk. A link counts as itself: it is not followed, and one that leads nowhere is there.
# caramos_divert_there FILE; caramos_divert_plain FILE: a regular file; caramos_divert_is FILE MD5: a regular file with
# this checksum, and there is one; caramos_divert_same FILE FILE: both are there and equal
caramos_divert_there() {
    [ -e "$1" ] || [ -L "$1" ]
}
caramos_divert_plain() {
    [ -f "$1" ] && [ ! -L "$1" ]
}
caramos_divert_is() {
    [ -n "$2" ] && caramos_divert_plain "$1" && [ "$(caramos_md5 "$1")" = "$2" ]
}
caramos_divert_same() {
    if [ -L "$1" ] && [ -L "$2" ]; then
        [ "$(readlink -- "$1")" = "$(readlink -- "$2")" ]
    else
        caramos_divert_plain "$1" && caramos_divert_plain "$2" && cmp -s -- "$1" "$2"
    fi
}
