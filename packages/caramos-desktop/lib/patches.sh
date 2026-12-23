# Patches on files of other packages, applied again after every update of the owner (design 4.4). The build tool
# installs /usr/share/caramos/patches/<binary>/manifest, one line per target: <name>TAB<target path>TAB<owner>TAB<suffix>
# TAB<local or empty>, and next to it <name>/<series>/<file name>.patch, <file name>.1x-<id>.patch and
# <file name>.1x-blocks. It writes the calls of caramos_patches_apply (configure, triggered, abort-*) and of
# caramos_patches_release (before the diversions go). It needs lib/divert.sh, of which it uses caramos_divert,
# caramos_undivert and several of its questions.
#
# A name is a group of targets that call each other: they are patched together or not at all, the first line is the one
# that the others call. They are written in the order of the lines and given back in the reverse order, so that at no
# moment does a file call something that the other one lacks. Nothing here ever stops dpkg: this runs in the middle of
# a person's update, often with nobody there. When something fails, the owner's files are tried once, and when that
# fails too, or they are not the owner's any more, the files of that group stay as they are. The log says which.
#
# Every step says `|| return`: caramos_patches_apply runs each group in a subshell with `set -e`, but behind `if`, `!`,
# && or || sh ignores it.

# caramos_patches_apply: every group of the package's manifest.
caramos_patches_apply() {
    local folder name names
    folder=$DPKG_ROOT/usr/share/caramos/patches/$DPKG_MAINTSCRIPT_PACKAGE
    if [ ! -f "$folder/manifest" ]; then
        return 0
    fi
    names=$(awk -F '\t' '!seen[$1]++ { print $1 }' "$folder/manifest") || names=
    for name in $names; do
        caramos_patches_alone caramos_patches_group "$folder" "$name"
        if [ "$caramos_patches_status" = 0 ]; then
            continue
        fi
        caramos_patches_tidy "$folder" "$name" || true
        caramos_patches_alone caramos_patches_retreat "$folder" "$name"
        if [ "$caramos_patches_status" = 0 ]; then
            caramos_log "patch: $name failed, using upstream"
        else
            caramos_patches_tidy "$folder" "$name" || true
            caramos_log "patch: $name failed, its files stay as they are"
        fi
    done
    return 0
}

# caramos_patches_alone FUNCTION ARGUMENT...: run it in a subshell with `set -e`; caramos_patches_status is its status.
caramos_patches_alone() {
    local errexit
    errexit=
    case $- in
        *e*) errexit=yes ;;
    esac
    # The status in a statement of its own: a subshell behind || would ignore its own `set -e`.
    set +e
    (
        set -e
        umask 077
        "$@"
    )
    caramos_patches_status=$?
    if [ -n "$errexit" ]; then
        set -e
    fi
}

# caramos_patches_release NAME PATH...: the diversions of a group are about to go (prerm remove, postrm). When one of
# its patched files stays, because its diverted file is damaged or gone, or because a person froze it, the others stay
# too: their diverted files go, so that caramos_undivert keeps them, and the owner's next update brings clean files.
caramos_patches_release() {
    local by diverted kept name path
    name=$1
    shift
    kept=
    for path in "$@"; do
        by=$(dpkg-divert --listpackage "$path") || return
        if [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
            continue
        fi
        caramos_patches_stays "$name" "$path" || return
        if [ -n "$caramos_patches_kept" ]; then
            kept=$path
            break
        fi
    done
    if [ -z "$kept" ]; then
        return 0
    fi
    for path in "$@"; do
        by=$(dpkg-divert --listpackage "$path") || return
        diverted=$(dpkg-divert --truename "$path") || return
        if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ] && [ "$path" != "$kept" ] &&
            caramos_divert_plain "$DPKG_ROOT$path"; then
            rm -f -- "$DPKG_ROOT$diverted" || return
        fi
    done
}

# caramos_patches_stays NAME PATH: will caramos_undivert leave the patched file at PATH, which this package diverts?
# caramos_patches_kept says so, with a log line. A file whose owner is gone goes, and nobody calls it any more.
caramos_patches_stays() {
    local diverted file owners recorded status
    caramos_patches_kept=
    file=$DPKG_ROOT$2
    diverted=$(dpkg-divert --truename "$2") || return
    status=0
    caramos_divert_damaged "$2" || status=$?
    case $status in
        0)
            caramos_log "patch: waiting for $1, $diverted is damaged"
            caramos_patches_kept=yes
            return 0
            ;;
        1) ;;
        *) return "$status" ;;
    esac
    owners=$(caramos_divert_owners "$2") || return
    if [ -z "$owners" ] || ! caramos_divert_plain "$file"; then
        return 0
    fi
    if ! caramos_divert_there "$DPKG_ROOT$diverted"; then
        # Somebody deleted it. But when a removal was cut, it is the original that is at PATH already.
        recorded=$(caramos_recorded_md5 "$owners" "$2") || return
        if [ -n "$recorded" ] && ! caramos_divert_is "$file" "$recorded"; then
            caramos_log "patch: waiting for $1, $diverted is damaged"
            caramos_patches_kept=yes
        fi
    elif caramos_original_fixed "$file" && ! caramos_divert_same "$DPKG_ROOT$diverted" "$file"; then
        caramos_log "patch: $1 stays patched, $2 cannot be changed"
        caramos_patches_kept=yes
    fi
}

# caramos_patches_group FOLDER NAME: FOLDER holds the manifest. The steps of TC-MS-08, 09 and 10.
caramos_patches_group() {
    local back file held other owner present record records suffix target
    records=$(caramos_patches_records "$1" "$2") || return
    back=
    for record in $records; do
        back="$record${back:+ $back}"
    done
    # 1. Ask for every target, and only then divert them. One that this package may not change is never touched.
    caramos_patches_ask "$records" || return
    if [ -n "$caramos_patches_refused" ]; then
        caramos_patches_leave "$2" "$back" || return
        return 0
    fi
    for record in $records; do
        caramos_patches_fields "$record"
        caramos_divert "$target" "$suffix" "$owner" "$held" || return
    done
    # 2. The owner has no such file: it is not installed, or no longer ships it. What it had there goes. Or it is no
    # plain file, such as a link of the owner's new version, or one that a person had made: it is used as it is. (But a
    # folder cannot take the place of a file.)
    other=
    present=
    for record in $records; do
        caramos_patches_fields "$record"
        file=$DPKG_ROOT$target$suffix
        if caramos_patches_folder "$file"; then
            return 1
        fi
        if caramos_divert_there "$file"; then
            present=yes
        fi
        if ! caramos_divert_plain "$file"; then
            other=yes
        fi
    done
    if [ -n "$other" ]; then
        caramos_patches_upstream "$back" || return
        if [ -n "$present" ]; then
            caramos_log "patch: skipped $2, using upstream"
        fi
        return 0
    fi
    # 3. Files edited before the packages came: back to the owner's bytes, or nothing is written.
    caramos_patches_clean "$1/$2" "$2" "$records" "$back" || return
    if [ -n "$caramos_patches_waiting" ]; then
        return 0
    fi
    # 4. The owner's series, then the older ones; 5. or the owner's files.
    caramos_patches_series "$1/$2" "$records" || return
    if [ -n "$caramos_patches_chosen" ]; then
        for record in $records; do
            caramos_patches_fields "$record"
            file=$DPKG_ROOT$target
            if caramos_patches_same "$file.caramos-new" "$file"; then
                rm -f -- "$file.caramos-new" || return
            else
                caramos_settle "$file.caramos-new" "$file" || return
            fi
        done
        caramos_log "patch: applied $2 ($caramos_patches_chosen)"
    else
        caramos_patches_upstream "$back" || return
        caramos_log "patch: skipped $2, using upstream"
    fi
}

# caramos_patches_ask RECORDS: may this package divert and change every target? caramos_patches_refused holds those
# that it may not, each between two spaces, with a log line for each. caramos_patches_frozen says that a person froze
# one of them that is not as its owner ships it, so it may call what a patch adds to another.
caramos_patches_ask() {
    local by diverted file held owner record recorded status suffix target
    caramos_patches_refused=
    caramos_patches_frozen=
    for record in $1; do
        caramos_patches_fields "$record"
        file=$DPKG_ROOT$target
        status=0
        caramos_divert_allowed "$target" "$suffix" "$held" || status=$?
        case $status in
            0)
                if caramos_patches_folder "$file"; then
                    caramos_log "divert: $target cannot be changed, left alone"
                    caramos_patches_refused="${caramos_patches_refused:- }$target "
                fi
                continue
                ;;
            1) caramos_patches_refused="${caramos_patches_refused:- }$target " ;;
            *) return "$status" ;;
        esac
        by=$(dpkg-divert --listpackage "$target") || return
        if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
            diverted=$(dpkg-divert --truename "$target") || return
            if ! caramos_divert_same "$DPKG_ROOT$diverted" "$file"; then
                caramos_patches_frozen=yes
            fi
        elif [ -z "$by" ]; then
            recorded=$(caramos_recorded_md5 "$owner" "$target") || return
            if ! caramos_divert_is "$file" "$recorded"; then
                caramos_patches_frozen=yes
            fi
        fi
    done
}

# caramos_patches_leave NAME RECORDS, the last line first, after caramos_patches_ask has refused a target: undo our
# diversions of the others, so that they follow their owner again. But next to a patched file that a person froze the
# patched ones stay, until the person takes the lock away: dpkg alone could not have updated that file either.
caramos_patches_leave() {
    local by diverted held others owner patched record status suffix target
    others=
    patched=
    for record in $2; do
        caramos_patches_fields "$record"
        by=$(dpkg-divert --listpackage "$target") || return
        if [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
            continue
        fi
        diverted=$(dpkg-divert --truename "$target") || return
        if caramos_divert_there "$DPKG_ROOT$target" &&
            ! caramos_divert_same "$DPKG_ROOT$diverted" "$DPKG_ROOT$target"; then
            patched=yes
        fi
        case "$caramos_patches_refused" in
            *" $target "*) continue ;;
        esac
        others="$others $target"
        status=0
        caramos_divert_damaged "$target" || status=$?
        case $status in
            0)
                # Nothing to give back before the owner's next update.
                caramos_log "patch: waiting for $1, $diverted is damaged"
                return 0
                ;;
            1) ;;
            *) return "$status" ;;
        esac
    done
    if [ -n "$patched" ] && [ -n "$caramos_patches_frozen" ]; then
        others=
    fi
    for target in $others; do
        caramos_undivert "$target" patched || return
    done
    if [ -n "$patched" ] && [ -n "$others" ]; then
        caramos_log "patch: $1 failed, using upstream"
    else
        caramos_log "patch: $1 failed, its files stay as they are"
    fi
}

# caramos_patches_retreat FOLDER NAME: something failed; the owner's files, for the targets that this package diverts.
# Only when every one of the group is as its owner ships it: a diverted file that is damaged, or edited before the
# packages came, is no better than the patched file, and an older form of ours may call what another one lacks.
caramos_patches_retreat() {
    local back by diverted file held owner owners record records recorded suffix target
    records=$(caramos_patches_records "$1" "$2") || return
    back=
    for record in $records; do
        caramos_patches_fields "$record"
        by=$(dpkg-divert --listpackage "$target") || return
        diverted=$(dpkg-divert --truename "$target") || return
        file=$DPKG_ROOT$target
        if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
            if [ "$diverted" != "$target$suffix" ]; then
                return 1
            fi
            file=$DPKG_ROOT$diverted
            back="$record${back:+ $back}"
        fi
        if caramos_divert_plain "$file"; then
            recorded=$(caramos_recorded_md5 "$owner" "$target") || return
            if [ -n "$recorded" ]; then
                caramos_divert_is "$file" "$recorded" || return
            elif [ ! -s "$file" ]; then
                return 1
            fi
        elif caramos_patches_folder "$file"; then
            return 1
        elif ! caramos_divert_there "$file"; then
            # The target goes, unless it is the original: a run was cut before that was copied to its diverted name.
            owners=$(caramos_divert_owners "$target") || return
            if [ -n "$owners" ]; then
                return 1
            fi
        fi
    done
    caramos_patches_upstream "$back"
}

# caramos_patches_records FOLDER NAME: print the lines of a group, each as caramos_patches_fields reads it.
caramos_patches_records() {
    awk -F '\t' -v name="$2" '$1 == name { print $2 "|" $4 "|" $5 "|" $3 }' "$1/manifest"
}

# caramos_patches_fields RECORD: set target, suffix, held (`local` or empty) and owner from
# <target>|<suffix>|<local or empty>|<owner>, for the function that calls it.
caramos_patches_fields() {
    target=${1%%|*}
    owner=${1##*|}
    suffix=${1#*|}
    held=${suffix#*|}
    suffix=${suffix%%|*}
    held=${held%%|*}
}

# caramos_patches_upstream RECORDS, the last line first: each target becomes a copy of what its owner has at the
# diverted name, a link too, or goes when there is nothing.
caramos_patches_upstream() {
    local diverted file held owner record suffix target
    for record in $1; do
        caramos_patches_fields "$record"
        file=$DPKG_ROOT$target
        diverted=$file$suffix
        rm -f -- "$file.caramos-new" || return
        if caramos_divert_there "$diverted"; then
            if ! caramos_patches_same "$diverted" "$file"; then
                caramos_copy "$diverted" "$file" || return
            fi
        elif caramos_divert_there "$file"; then
            rm -f -- "$file" || return
            caramos_patches_rmdir "$(dirname -- "$target")" || return
        fi
    done
}

# caramos_patches_clean GROUP NAME RECORDS BACK: every diverted file that is not what its owner shipped is put back to
# its owner's bytes: by one of the group's patches or older forms, taken back with -R, or without the lines that CaramOS
# marked in it (caramos_patches_unblock). When none does, nothing is written and caramos_patches_waiting says so.
caramos_patches_clean() {
    local diverted file form found held owner record recorded status suffix sum target
    caramos_patches_waiting=
    for record in $3; do
        caramos_patches_fields "$record"
        file=$DPKG_ROOT$target
        diverted=$file$suffix
        recorded=$(caramos_recorded_md5 "$owner" "$target") || return
        sum=$(caramos_md5 "$diverted") || return
        if [ -z "$recorded" ] || [ "$sum" = "$recorded" ]; then
            continue
        fi
        found=
        for form in "$1"/*/"${target##*/}".patch "$1"/*/"${target##*/}".1x-*.patch \
            "$1"/*/"${target##*/}".1x-blocks; do
            if [ ! -f "$form" ]; then
                continue
            fi
            status=0
            case $form in
                *.1x-blocks) caramos_patches_unblock "$file.caramos-orig" "$diverted" "$form" || status=$? ;;
                *) caramos_patches_run "$file.caramos-orig" "$diverted" "$form" -R || status=$? ;;
            esac
            case $status in
                0)
                    sum=$(caramos_md5 "$file.caramos-orig") || return
                    if [ "$sum" = "$recorded" ]; then
                        found=yes
                        break
                    fi
                    ;;
                1) ;;
                *) return "$status" ;;
            esac
        done
        if [ -z "$found" ]; then
            status=0
            caramos_divert_damaged "$target" || status=$?
            case $status in
                0) caramos_log "patch: waiting for $2, ${diverted#"$DPKG_ROOT"} is damaged" ;;
                1) caramos_log "patch: waiting for $2, $target was edited before" ;;
                *) return "$status" ;;
            esac
            caramos_patches_waiting=yes
            for record in $3; do
                caramos_patches_fields "$record"
                rm -f -- "$DPKG_ROOT$target.caramos-orig" || return
            done
            return 0
        fi
    done
    for record in $4; do
        caramos_patches_fields "$record"
        file=$DPKG_ROOT$target
        if [ -e "$file.caramos-orig" ]; then
            caramos_settle "$file.caramos-orig" "$file$suffix" || return
        fi
    done
}

# caramos_patches_series GROUP RECORDS: patch every target into <target>.caramos-new with the series of the owner's
# version, else with the newest older one in which all of them apply. caramos_patches_chosen is the series, or empty.
caramos_patches_series() {
    local fits held own owner record series status suffix target version
    caramos_patches_chosen=
    caramos_patches_fields "${2%% *}"
    status=0
    version=$(dpkg-query -W -f '${Version}' "$owner" 2>/dev/null) || status=$?
    case $status in
        0) ;;
        1) version= ;; # not known to dpkg
        *) return "$status" ;;
    esac
    version=${version#*:}
    own=$(printf '%s\n' "$version" | sed -n 's/^\([0-9][0-9]*\.[0-9][0-9]*\).*/\1/p') || return
    if [ -z "$own" ]; then
        return 0
    fi
    for series in $(caramos_patches_older "$1" "$own"); do
        fits=yes
        for record in $2; do
            caramos_patches_fields "$record"
            status=0
            if [ -f "$1/$series/${target##*/}.patch" ]; then
                caramos_patches_run "$DPKG_ROOT$target.caramos-new" "$DPKG_ROOT$target$suffix" \
                    "$1/$series/${target##*/}.patch" || status=$?
            else
                status=1
            fi
            case $status in
                0) ;;
                1)
                    fits=
                    break
                    ;;
                *) return "$status" ;;
            esac
        done
        if [ -n "$fits" ]; then
            caramos_patches_chosen=$series
            return 0
        fi
    done
    for record in $2; do
        caramos_patches_fields "$record"
        rm -f -- "$DPKG_ROOT$target.caramos-new" || return
    done
}

# caramos_patches_older GROUP SERIES: print SERIES and the older series of the group's folders, newest first (6.10
# after 6.6).
caramos_patches_older() {
    local folder major minor series
    for folder in "$1"/*/; do
        series=${folder%/}
        series=${series##*/}
        case $series in
            *[!0-9.]* | .* | *. | *.*.*) continue ;;
            *.*) ;;
            *) continue ;;
        esac
        major=${series%%.*}
        minor=${series#*.}
        if [ "$major" -lt "${2%%.*}" ] || { [ "$major" -eq "${2%%.*}" ] && [ "$minor" -le "${2#*.}" ]; }; then
            printf '%s\n' "$series"
        fi
    done | sort -t . -k 1,1nr -k 2,2nr
}

# caramos_patches_run TO FROM PATCH [OPTION...], all on disk: patch FROM into TO, with the mode of FROM. 0: done; 1: it
# does not fit, and TO is gone; any other: patch failed or is missing. patch writes TO also when it fails, empty when it
# refuses a file that is patched already: only a status of 0 and some content count.
caramos_patches_run() {
    local from patch status to
    to=$1
    from=$2
    patch=$3
    shift 3
    rm -f -- "$to" || return 2
    status=0
    patch "$@" --batch --forward --fuzz=0 --silent --reject-file=- --no-backup-if-mismatch --output="$to" \
        "$from" "$patch" < /dev/null > /dev/null 2>&1 || status=$?
    if [ "$status" = 0 ] && [ -s "$to" ] && [ ! -L "$to" ]; then
        chmod --reference="$from" -- "$to" || return 2
        return 0
    fi
    rm -f -- "$to" || return 2
    case $status in
        0 | 1) return 1 ;;
        *) return "$status" ;;
    esac
}

# caramos_patches_unblock TO FROM LIST, all on disk, for an older form of which only a checksum is kept: write FROM to TO
# without the lines that CaramOS marked in it, with the mode of FROM. 0: done; 1: LIST has not the SHA-256 of those
# lines, one after the other, and TO is gone; any other: something failed.
caramos_patches_unblock() {
    local listed sum
    rm -f -- "$1" || return 2
    caramos_patches_cut "$2" yes > "$1" || return 2
    sum=$(caramos_sha256 "$1") || return 2
    listed=$(awk -v sum="$sum" '$1 == sum { print "yes"; exit }' "$3") || return 2
    if [ -z "$listed" ]; then
        rm -f -- "$1" || return 2
        return 1
    fi
    caramos_patches_cut "$2" '' > "$1" || return 2
    chmod --reference="$2" -- "$1" || return 2
}

# caramos_patches_cut FILE yes|'': print the blocks of a file, each from the line with CARAMOS_<WORD>_START to the one with
# CARAMOS_<WORD>_END, or everything else. An empty line right before a block goes with it: CaramOS wrote it there.
caramos_patches_cut() {
    awk -v blocks="$2" '
        /CARAMOS_[A-Z_]*_START/ { inside = 1; held = 0 }
        inside {
            if (blocks) print
            if (/CARAMOS_[A-Z_]*_END/) inside = 0
            next
        }
        blocks { next }
        held { print ""; held = 0 }
        $0 == "" { held = 1; next }
        { print }
        END { if (held) print "" }
    ' "$1"
}

# caramos_patches_rmdir FOLDER, a target path: delete the folders that only a patched file needed: empty, and listed by
# no package.
caramos_patches_rmdir() {
    local folder status
    folder=$1
    while [ "$folder" != / ]; do
        status=0
        dpkg-query -S "$folder" > /dev/null 2>&1 || status=$?
        case $status in
            0) return 0 ;;
            1) ;;
            *) return "$status" ;;
        esac
        if ! rmdir -- "$DPKG_ROOT$folder" 2> /dev/null; then
            return 0
        fi
        folder=$(dirname -- "$folder") || return
    done
}

# caramos_patches_tidy FOLDER NAME: delete the temporary files of a group that failed.
caramos_patches_tidy() {
    local target
    for target in $(awk -F '\t' -v name="$2" '$1 == name { print $2 }' "$1/manifest"); do
        rm -f -- "$DPKG_ROOT$target.caramos-new" "$DPKG_ROOT$target.caramos-orig"
    done
}

# caramos_patches_folder FILE, on disk: a folder, not a link to one.
caramos_patches_folder() {
    [ -d "$1" ] && [ ! -L "$1" ]
}

# caramos_patches_same FILE FILE, both on disk: equal, and with the same mode. (Every link has the same.)
caramos_patches_same() {
    caramos_divert_same "$1" "$2" && [ "$(stat -c %a -- "$1")" = "$(stat -c %a -- "$2")" ]
}
