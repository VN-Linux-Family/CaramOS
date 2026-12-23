# Diversions of files of other packages, undone on removal (design 4.4). tools/maintscripts.py writes the calls of
# caramos_hide, caramos_replace, caramos_diversions_keep and caramos_undivert_all; lib/patches.sh uses caramos_divert,
# lib/patched.sh caramos_undivert, and both several of its questions.
#
# PATH is a target path, and its diverted name is PATH and SUFFIX. A script can be killed before any command here, and
# the next one goes on from there, because of this order: the owner's file is whole at its diverted name before the
# diversion is recorded, and only then does anything take its place at PATH; on the way back it is at PATH again before
# the diversion goes. Read a diversion's state from dpkg and the disk each time, never from what an earlier run did.
#
# OURS says what of this package may stand at PATH: `patched` for a file that lib/patches.sh made, the path of our own
# file for a link to it, or nothing for a hidden file and when nobody knows. Any other file is somebody's. It stays, or
# goes to .dpkg-old next to it, with a log line (caramos_divert_aside). Only a `patched` file is always taken for ours:
# what a person changed in it since is gone, without a line, when it is built again or goes back to its owner.
#
# What stands at the diverted name of a diversion of ours is the owner's, and nothing but the diversion says so. So it
# is moved or deleted before the diversion goes; after that only a second copy of the file at PATH is ours to delete.
# A person can have locked it (caramos_fixed), or put a folder there: it stays, with a log line, and no script fails.
#
# Every step that can fail says `|| return`: in a function that is called behind `if`, `!`, && or ||, and in all that it
# calls, sh ignores `set -e`.

# caramos_hide PATH OWNER LOCAL: nothing at PATH. LOCAL is `local`, to take over a local diversion that a migration
# made, or empty.
caramos_hide() {
    local file
    caramos_divert_original "$1" "$2" "$3" "" || { [ $? = 1 ]; return; } # to leave PATH alone is no failure
    file=$DPKG_ROOT$1
    if caramos_divert_there "$file"; then
        rm -f -- "$file" || return
        sync -- "$(dirname -- "$file")" || return
    fi
}

# caramos_replace PATH OWNER DESTINATION LOCAL: a relative link to our own file at PATH.
caramos_replace() {
    local file folder link own
    own=$(caramos_real "$3") || return
    if [ ! -e "$own" ]; then
        caramos_log "divert: $3 is missing, $1 stays as it is"
        return 0
    fi
    caramos_divert_original "$1" "$2" "$4" "$3" || { [ $? = 1 ]; return; } # as in caramos_hide
    file=$DPKG_ROOT$1
    link=$(caramos_divert_link "$1" "$3") || return
    if [ ! -L "$file" ] || [ "$(readlink -- "$file")" != "$link" ]; then
        folder=$(dirname -- "$1")
        # The owner is not installed. (From inside the root: mkdir -p tries every folder of a path that it is given.)
        if [ ! -d "$DPKG_ROOT$folder" ]; then
            (cd -- "$DPKG_ROOT/" && mkdir -p -- ".$folder") || return
        fi
        rm -f -- "$file.caramos-new" || return
        ln -s -T -- "$link" "$file.caramos-new" || return
        caramos_settle "$file.caramos-new" "$file" || return
    fi
}

# caramos_diversions_keep PATH...: undo this package's other diversions, which an older version made. Its patched files
# have gone back before, but for those that lib/patched.sh holds.
caramos_diversions_keep() {
    local path paths
    paths=$(caramos_divert_list) || return
    for path in $paths; do
        case " $* ${caramos_patched_held:-} " in
            *" $path "*) ;;
            *) caramos_undivert "$path" "" || return ;;
        esac
    done
}

# caramos_undivert_all PATH SUFFIX OWNER LOCAL OURS...: undo them all, these in this order, so that no file is left
# calling one that has already gone back. They stand in the script, because the package's files may be gone by now.
caramos_undivert_all() {
    local by path paths
    while [ $# -gt 0 ]; do
        caramos_divert_tidy "$DPKG_ROOT$1" "$DPKG_ROOT$1$2" || return
        by=$(dpkg-divert --listpackage "$1") || return
        case "$by" in
            "$DPKG_MAINTSCRIPT_PACKAGE") caramos_undivert "$1" "$5" || return ;;
            "")
                # Only on a removal. When an installation is refused (abort-install) or long after the removal (purge) a
                # file of that name is somebody else's.
                case "$caramos_event" in
                    remove | disappear) caramos_divert_finish "$1" "$2" "$3" "$4" "$5" || return ;;
                esac
                ;;
        esac
        shift 5
    done
    paths=$(caramos_divert_list) || return
    for path in $paths; do
        caramos_undivert "$path" "" || return
    done
}

# caramos_divert PATH SUFFIX OWNER LOCAL: divert PATH to PATH and SUFFIX, where the original then is. PATH keeps its
# content until the caller renames something over it. Returns
# - 0 when this package diverts PATH now and may change it. There may be no diverted file: the owner is not installed,
#   or somebody deleted the file. Whoever needs the original looks whether it is there;
# - 1 when PATH is left alone, with a log line and nothing changed;
# - 2 when a command failed.
caramos_divert() {
    local by diverted file owners
    caramos_divert_allowed "$1" "$2" "$4" || return
    file=$DPKG_ROOT$1
    diverted=$(dpkg-divert --truename "$1") || return 2
    by=$(dpkg-divert --listpackage "$1") || return 2
    if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ] && [ "$diverted" != "$1$2" ]; then
        # An older version of this package used another suffix.
        caramos_undivert "$1" "" || return 2
        by=
    fi
    diverted=$file$2
    caramos_divert_tidy "$file" "$diverted" || return 2
    case "$by" in
        "$DPKG_MAINTSCRIPT_PACKAGE")
            # The original is at PATH when a removal was cut (caramos_undivert).
            owners=$(caramos_divert_owners "$1") || return 2
            if [ -n "$owners" ] && caramos_divert_plain "$file" && ! caramos_divert_there "$diverted"; then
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
            caramos_divert_kept "$file" "$diverted" || return 2
            ;;
        *)
            if ! { caramos_divert_copy "$1" "$2" "$3" "$4" && caramos_divert_waiting "$file" "$diverted" &&
                caramos_divert_add "$1" "$2"; }; then
                # Without the diversion nothing would tell later that this is a copy of ours.
                rm -f -- "$diverted.caramos-new" "$diverted.dpkg-new"
                if caramos_divert_same "$diverted" "$file"; then
                    rm -f -- "$diverted"
                fi
                return 2
            fi
            caramos_divert_kept "$file" "$diverted" || return 2
            ;;
    esac
    # From here on dpkg looks only at the diverted name.
    rm -f -- "$file.dpkg-new" || return 2
}

# caramos_undivert PATH OURS: give PATH back to its owner, when this package diverts it. The original goes back in the
# place of what is ours. A file of somebody goes to .dpkg-old for it, but only for what the owner shipped: when the
# diverted file was changed too, both stay where they are. OURS can also be `stays`: the patched file at PATH stays,
# because another one of its group has to (lib/patched.sh). Its original goes, and comes with the owner's next update.
caramos_undivert() {
    local by diverted file left ours owners recorded stays
    by=$(dpkg-divert --listpackage "$1") || return
    if [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
        return 0
    fi
    file=$DPKG_ROOT$1
    diverted=$(dpkg-divert --truename "$1") || return
    ours=$2
    stays=
    if [ "$ours" = stays ]; then
        stays=yes
    fi
    case "$ours|$diverted" in
        stays\|* | *.real) ours=patched ;; # .real is what the build tool gives to patches, and to nothing else
    esac
    diverted=$DPKG_ROOT$diverted
    owners=$(caramos_divert_owners "$1") || return
    recorded=$(caramos_recorded_md5 "$owners" "$1") || return
    caramos_divert_tidy "$file" "$diverted" || return
    left=
    if caramos_divert_folder "$diverted" || { caramos_divert_there "$diverted" && caramos_fixed "$diverted"; }; then
        left=yes
        caramos_log "divert: ${diverted#"$DPKG_ROOT"} cannot be changed, left alone"
    fi
    if caramos_fixed "$file"; then
        caramos_log "divert: $1 cannot be changed, left alone"
        if [ -z "$left" ] && { [ "$ours" = patched ] || caramos_divert_is "$diverted" "$recorded"; }; then
            rm -f -- "$diverted" || return
        fi
    else
        if [ -n "$stays" ] && [ -z "$left" ] && caramos_divert_plain "$file"; then
            rm -f -- "$diverted" || return
        fi
        if [ -n "$stays" ] && caramos_divert_plain "$file" && [ -n "$owners" ]; then
            : # nothing goes back
        elif caramos_divert_folder "$diverted" || ! caramos_divert_there "$diverted"; then
            # A link of ours goes, and a patched file whose owner is gone. Any other is the original, or somebody's.
            if caramos_divert_ours "$1" "$ours" && { [ -L "$file" ] || [ -z "$owners" ]; }; then
                rm -f -- "$file" || return
            fi
            if ! caramos_divert_there "$file"; then
                caramos_divert_rmdir "$(dirname -- "$1")" || return
            fi
        elif ! caramos_divert_there "$file" || caramos_divert_ours "$1" "$ours"; then
            if caramos_divert_broken "$diverted" "$file" "$recorded"; then
                caramos_log "divert: ${diverted#"$DPKG_ROOT"} is damaged, $1 stays as it is"
                if [ -z "$left" ]; then
                    rm -f -- "$diverted" || return
                fi
            else
                caramos_divert_back "$1" "$diverted" "$owners" "$left" || return
            fi
        elif ! caramos_divert_same "$diverted" "$file"; then
            if caramos_divert_is "$diverted" "$recorded"; then
                caramos_divert_aside "$1" || return
                caramos_divert_back "$1" "$diverted" "$owners" "$left" || return
            else
                caramos_log "divert: $1 stays as it is, and ${diverted#"$DPKG_ROOT"} next to it"
            fi
        fi
        caramos_divert_waiting "$diverted" "$file" || return
        caramos_divert_kept "$diverted" "$file" back || return
    fi
    dpkg-divert --quiet --package "$DPKG_MAINTSCRIPT_PACKAGE" --no-rename --remove "$1" || return
    if ! caramos_fixed "$diverted"; then
        rm -f -- "$diverted.dpkg-new" || return
        if caramos_divert_same "$diverted" "$file"; then
            rm -f -- "$diverted" || return
        fi
    fi
}

# caramos_divert_damaged PATH: did a power cut take the diverted file, while a patched file of ours is whole at PATH?
# 0 yes, 1 no, 2 when a command failed.
caramos_divert_damaged() {
    local diverted owners recorded
    diverted=$(dpkg-divert --truename "$1") || return 2
    owners=$(caramos_divert_owners "$1") || return 2
    recorded=$(caramos_recorded_md5 "$owners" "$1") || return 2
    caramos_divert_broken "$DPKG_ROOT$diverted" "$DPKG_ROOT$1" "$recorded"
}

# caramos_divert_allowed PATH SUFFIX LOCAL: may this package divert PATH and change it? Not when somebody else diverts
# it; only when LOCAL is `local`, a local diversion to exactly PATH and SUFFIX is a migration's. (.distrib is also
# dpkg-divert's own default name, so one that no line declares is an administrator's.) And not when a person made sure
# that the file stays as it is, or one of their own at the diverted name: such a file must not stop every later run of
# dpkg.
caramos_divert_allowed() {
    local by diverted
    by=$(dpkg-divert --listpackage "$1") || return 2
    diverted=$(dpkg-divert --truename "$1") || return 2
    case "$by" in
        "" | "$DPKG_MAINTSCRIPT_PACKAGE") ;;
        *)
            if [ "$by" != LOCAL ] || [ "$3" != local ] || [ "$diverted" != "$1$2" ]; then
                caramos_log "divert: $1 is already diverted by $by, left alone"
                return 1
            fi
            ;;
    esac
    if caramos_fixed "$DPKG_ROOT$1"; then
        caramos_log "divert: $1 cannot be changed, left alone"
        return 1
    fi
    if [ -z "$by" ] && caramos_divert_there "$DPKG_ROOT$1$2" && caramos_fixed "$DPKG_ROOT$1$2"; then
        caramos_log "divert: $1$2 cannot be changed, left alone"
        return 1
    fi
}

# caramos_divert_original PATH OWNER LOCAL OURS: caramos_divert to .distrib, for hide and replace, and nothing at PATH
# after it that the caller may not replace.
caramos_divert_original() {
    local by diverted file name
    case " ${caramos_patched_held:-} " in
        *" $1 "*) return 1 ;; # with a log line of lib/patched.sh
    esac
    file=$DPKG_ROOT$1
    diverted=$file.distrib
    by=$(dpkg-divert --listpackage "$1") || return 2
    name=$(dpkg-divert --truename "$1") || return 2
    if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ] && [ "$name" = "$1.distrib" ] &&
        ! caramos_divert_there "$diverted" && caramos_divert_there "$file" && ! caramos_divert_ours "$1" "$4" &&
        ! caramos_fixed "$file"; then
        # It came there while there was no original: it is one now, and comes back at the removal.
        caramos_copy "$file" "$diverted" || return 2
    fi
    caramos_divert "$1" .distrib "$2" "$3" || return
    # What a migration put there goes with its diversion. (When that was cut, nobody knows any more whose file it is.)
    if [ "$by" != LOCAL ] && caramos_divert_there "$file" && ! caramos_divert_ours "$1" "$4" &&
        ! caramos_divert_same "$diverted" "$file"; then
        caramos_divert_aside "$1" || return 2
    fi
}

# caramos_divert_copy PATH SUFFIX OWNER LOCAL: a copy of the file at PATH to its diverted name. A file that is there
# already is somebody's. But for a line with `local` it is the original when it is as the owner shipped it, and the one
# at PATH is not: a run was cut while the local diversion changed hands.
caramos_divert_copy() {
    local diverted file recorded
    file=$DPKG_ROOT$1
    diverted=$file$2
    if ! caramos_divert_there "$file"; then
        return 0
    fi
    if caramos_divert_there "$diverted" && ! caramos_divert_same "$diverted" "$file"; then
        recorded=$(caramos_recorded_md5 "$3" "$1") || return
        if [ "$4" = local ] && caramos_divert_is "$diverted" "$recorded" &&
            ! caramos_divert_is "$file" "$recorded"; then
            return 0
        fi
        caramos_divert_aside "$1$2" || return
    fi
    caramos_copy "$file" "$diverted" || return
}

# caramos_divert_add PATH SUFFIX: record the diversion.
caramos_divert_add() {
    dpkg-divert --quiet --package "$DPKG_MAINTSCRIPT_PACKAGE" --no-rename --divert "$1$2" --add "$1"
}

# caramos_divert_back PATH DIVERTED OWNERS LEFT, DIVERTED on disk: the original to PATH, over what is there. LEFT: it
# cannot be moved nor linked, so PATH gets a copy.
caramos_divert_back() {
    local file
    file=$DPKG_ROOT$1
    if [ -n "$4" ]; then
        caramos_copy "$2" "$file" || return
    elif caramos_divert_plain "$2" && [ -n "$3" ] && [ "${1#/etc/}" = "$1" ]; then
        caramos_settle "$2" "$file" || return
    elif ! caramos_divert_same "$2" "$file"; then
        # These keep the diverted name too until the diversion is gone. A conffile that is not there while its owner is
        # configured was deleted by a person, for all dpkg knows: it would ask, or never install the new version. And a
        # second run would take a link, or a file that no package lists, for one of ours.
        ln -T -- "$2" "$file.caramos-new" || return
        caramos_settle "$file.caramos-new" "$file" || return
    fi
}

# caramos_divert_finish PATH SUFFIX OWNER LOCAL OURS: PATH has no diversion, but a cut run may have left the diverted
# file. Next to the same file at PATH it is a second copy. Next to a link of ours it is the original, and so it is for a
# line with `local` when it is as the owner shipped it: the run was cut while the local diversion changed hands. Any
# other file is not ours.
caramos_divert_finish() {
    local diverted file recorded
    file=$DPKG_ROOT$1
    diverted=$file$2
    if caramos_fixed "$diverted"; then
        return 0
    fi
    rm -f -- "$diverted.dpkg-new" || return
    if ! caramos_divert_there "$diverted" || caramos_divert_folder "$diverted" || caramos_fixed "$file"; then
        return 0
    fi
    recorded=$(caramos_recorded_md5 "$3" "$1") || return
    if caramos_divert_same "$diverted" "$file"; then
        rm -f -- "$diverted" || return
    elif [ -L "$file" ] && caramos_divert_ours "$1" "$5"; then
        caramos_settle "$diverted" "$file" || return
    elif [ "$4" = local ] && caramos_divert_is "$diverted" "$recorded"; then
        if caramos_divert_there "$file"; then
            caramos_divert_aside "$1" || return
        fi
        caramos_settle "$diverted" "$file" || return
    fi
}

# caramos_divert_aside PATH: something is about to take the place of a file that is not ours: it stays as PATH.dpkg-old,
# like a conffile that dpkg replaces. Until then it has both names, so that PATH is never missing. Another file that has
# that name already stays too, and this one gets the next free name (caramos_divert_old).
caramos_divert_aside() {
    local file old
    file=$DPKG_ROOT$1
    caramos_log "divert: replaced $1, which was not ours"
    if caramos_divert_same "$file" "$file.dpkg-old"; then
        return 0 # a run that was cut has kept it already
    fi
    old=$(caramos_divert_old "$file") || return
    if [ "$old" != "$file.dpkg-old" ]; then
        caramos_log "divert: kept $1 as ${old#"$DPKG_ROOT"}"
    fi
    if [ -d "$file" ] && [ ! -L "$file" ]; then
        mv -f -T -- "$file" "$old" || return
    else
        ln -T -- "$file" "$old" || return
    fi
}

# caramos_divert_old FILE, on disk: print the name for a file set aside next to FILE: FILE.dpkg-old, or when something
# has that name, the first free FILE.<n>.dpkg-old. Both end like dpkg's own name, which programs skip when they read a
# folder.
caramos_divert_old() {
    local n old
    old=$1.dpkg-old
    n=1
    while caramos_divert_there "$old"; do
        old=$1.$n.dpkg-old
        n=$((n + 1))
    done
    printf '%s\n' "$old"
}

# caramos_divert_ours PATH OURS: is what stands at PATH of this package's making (OURS: above)? A link that is not the
# expected one was made by an older version when it leads nowhere, to a file of this package or to a folder of CaramOS.
caramos_divert_ours() {
    local file owners target
    file=$DPKG_ROOT$1
    if [ ! -L "$file" ]; then
        [ "$2" = patched ] && caramos_divert_plain "$file"
        return
    fi
    case "$2" in
        /*)
            if [ "$(readlink -- "$file")" = "$(caramos_divert_link "$1" "$2")" ]; then
                return 0
            fi
            ;;
    esac
    target=$(caramos_real "$1") || return
    if ! caramos_divert_there "$target"; then
        return 0
    fi
    target=${target#"$DPKG_ROOT"}
    owners=$(caramos_divert_owners "$target") || return
    case "$target|$owners|" in
        */caramos/* | *"|$DPKG_MAINTSCRIPT_PACKAGE|"*) return 0 ;;
    esac
    return 1
}

# caramos_divert_link PATH DESTINATION: print the text of the link at PATH that leads to our own file.
caramos_divert_link() {
    realpath -m -s --relative-to="$(dirname -- "$1")" -- "$2"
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
    local lines status
    status=0
    lines=$(LC_ALL=C dpkg-query -S "$1" 2>/dev/null) || status=$?
    if [ "$status" -gt 1 ]; then # 1: no package lists it
        echo "dpkg-query -S $1 failed" >&2
        return "$status"
    fi
    printf '%s\n' "$lines" |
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

# caramos_divert_kept FROM TO [back], both on disk: the versions of a conffile that dpkg keeps next to it go with it,
# because that is where dpkg writes the next ones. A person may want the old one (.dpkg-old): it never replaces another.
# On the way to the diverted name it waits where it is when that name is taken; on the way `back` it gets the next free
# name, with a line, so that nothing stays at a diverted name that no diversion explains any more.
caramos_divert_kept() {
    local old
    if caramos_divert_there "$1.dpkg-dist"; then
        mv -f -T -- "$1.dpkg-dist" "$2.dpkg-dist" || return
    fi
    if ! caramos_divert_there "$1.dpkg-old"; then
        return 0
    fi
    if ! caramos_divert_there "$2.dpkg-old"; then
        mv -f -T -- "$1.dpkg-old" "$2.dpkg-old" || return
    elif [ "${3:-}" = back ]; then
        old=$(caramos_divert_old "$2") || return
        caramos_log "divert: kept ${1#"$DPKG_ROOT"}.dpkg-old as ${old#"$DPKG_ROOT"}"
        mv -f -T -- "$1.dpkg-old" "$old" || return
    fi
}

# caramos_divert_rmdir FOLDER, a target path: delete the folders that only our file needed: empty, and of no package.
caramos_divert_rmdir() {
    local folder owners
    folder=$1
    while [ "$folder" != / ]; do
        owners=$(caramos_divert_owners "$folder") || return
        if [ -n "$owners" ] || ! rmdir -- "$DPKG_ROOT$folder" 2>/dev/null; then
            return 0
        fi
        folder=$(dirname -- "$folder")
    done
}

# caramos_divert_tidy FILE DIVERTED, both on disk: delete what a cut run left next to them. By name: migrations left
# backups that are called *.caramos-*-backup. In a folder that a person locked since, it stays too.
caramos_divert_tidy() {
    rm -f -- "$1.caramos-new" "$1.caramos-out" "$1.caramos-orig" "$2.caramos-new" "$2.caramos-out" "$2.caramos-orig" ||
        caramos_fixed "$1.caramos-new"
}

# caramos_divert_broken DIVERTED FILE MD5, both on disk: the same question. It is broken when it is neither what dpkg
# recorded nor the same as the one at PATH; without a record, when it is empty.
caramos_divert_broken() {
    if ! caramos_divert_plain "$1" || ! caramos_divert_plain "$2" || caramos_divert_same "$1" "$2"; then
        return 1
    fi
    if [ -n "$3" ]; then
        ! caramos_divert_is "$1" "$3"
    else
        [ ! -s "$1" ]
    fi
}

# Questions about files on disk. A link counts as itself: it is not followed, and one that leads nowhere is there.
# caramos_divert_there FILE; caramos_divert_folder FILE: a folder; caramos_divert_plain FILE: a regular file;
# caramos_divert_is FILE MD5: a regular file with this checksum, and there is one; caramos_divert_same FILE FILE: both
# are there and equal
caramos_divert_there() {
    [ -e "$1" ] || [ -L "$1" ]
}
caramos_divert_folder() {
    [ -d "$1" ] && [ ! -L "$1" ]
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
