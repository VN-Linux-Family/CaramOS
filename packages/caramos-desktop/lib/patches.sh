# Patches on files of other packages, applied again after every update of the owner (design 4.4). The build tool
# installs /usr/share/caramos/patches/<binary>/manifest, one line per target: <name>TAB<target path>TAB<owner>TAB<suffix>
# TAB<local or empty>, and next to it <name>/<series>/<file name>.patch and <file name>.1x-<id>.patch. It writes the
# calls of caramos_patches_apply (configure, triggered, abort-*) and of caramos_patches_release (before the diversions
# go). It needs lib/divert.sh, of which it uses caramos_divert, caramos_undivert and caramos_divert_damaged.
#
# A name is a group of targets that call each other: they are patched together or not at all, the first line is the one
# that the others call. They are written in the order of the lines and given back in the reverse order, so that at no
# moment does a file call something that the other one lacks. Nothing here ever stops dpkg: this runs in the middle of
# a person's update, often with nobody there. What fails is logged, and the files of that group stay as they are.
#
# Every step says `|| return`: caramos_patches_apply runs each group in a subshell with `set -e`, but behind `if`, `!`,
# && or || sh ignores it.

# caramos_patches_apply: every group of the package's manifest.
caramos_patches_apply() {
    local errexit folder name names status
    folder=$DPKG_ROOT/usr/share/caramos/patches/$DPKG_MAINTSCRIPT_PACKAGE
    if [ ! -f "$folder/manifest" ]; then
        return 0
    fi
    names=$(awk -F '\t' '!seen[$1]++ { print $1 }' "$folder/manifest") || names=
    errexit=
    case $- in
        *e*) errexit=yes ;;
    esac
    for name in $names; do
        # The status in a statement of its own: a subshell behind || would ignore its own `set -e`.
        set +e
        (
            set -e
            umask 077
            caramos_patches_group "$folder" "$name"
        )
        status=$?
        if [ -n "$errexit" ]; then
            set -e
        fi
        if [ "$status" != 0 ]; then
            caramos_patches_tidy "$folder" "$name" || true
            caramos_log "patch: $name failed, its files stay as they are"
        fi
    done
    return 0
}

# caramos_patches_release NAME PATH...: the diversions of a group are about to go (prerm remove, postrm). When the
# diverted file of one of them is damaged, its patched file stays (caramos_undivert), so the others stay too: their
# diverted files go, and the owner's next update brings clean files for all of them.
caramos_patches_release() {
    local by damaged diverted name path status
    name=$1
    shift
    damaged=
    for path in "$@"; do
        by=$(dpkg-divert --listpackage "$path") || return
        if [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
            continue
        fi
        status=0
        caramos_divert_damaged "$path" || status=$?
        case $status in
            0)
                damaged=$(dpkg-divert --truename "$path") || return
                break
                ;;
            1) ;;
            *) return "$status" ;;
        esac
    done
    if [ -z "$damaged" ]; then
        return 0
    fi
    caramos_log "patch: waiting for $name, $damaged is damaged"
    for path in "$@"; do
        by=$(dpkg-divert --listpackage "$path") || return
        diverted=$(dpkg-divert --truename "$path") || return
        if [ "$by" = "$DPKG_MAINTSCRIPT_PACKAGE" ] && [ "$diverted" != "$damaged" ] &&
            caramos_patches_plain "$DPKG_ROOT$path"; then
            rm -f -- "$DPKG_ROOT$diverted" || return
        fi
    done
}

# caramos_patches_group FOLDER NAME: FOLDER holds the manifest. The steps of TC-MS-08, 09 and 10.
caramos_patches_group() {
    local back file held line lines missing owner present record records status suffix target
    lines=$(awk -F '\t' -v name="$2" '$1 == name { print $2 "|" $4 "|" $5 "|" $3 }' "$1/manifest") || return
    records=
    back=
    for line in $lines; do
        records="${records:+$records }$line"
        back="$line${back:+ $back}"
    done
    # 1. Divert every target. One that this package does not hold is never touched, nor are the others.
    for record in $records; do
        caramos_patches_fields "$record"
        status=0
        caramos_divert "$target" "$suffix" "$owner" "$held" || status=$?
        case $status in
            0) ;;
            1)
                caramos_log "patch: $2 failed, its files stay as they are"
                return 0
                ;;
            *) return "$status" ;;
        esac
    done
    # 2. No file of the owner: it is not installed, or no longer ships it. What it had there goes.
    missing=
    present=
    for record in $records; do
        caramos_patches_fields "$record"
        if caramos_patches_plain "$DPKG_ROOT$target$suffix"; then
            present=yes
        else
            missing=yes
        fi
    done
    if [ -n "$missing" ]; then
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

# caramos_patches_upstream RECORDS, the last line first: each target becomes a copy of its owner's file, or goes when
# there is none.
caramos_patches_upstream() {
    local diverted file held owner record suffix target
    for record in $1; do
        caramos_patches_fields "$record"
        file=$DPKG_ROOT$target
        diverted=$file$suffix
        rm -f -- "$file.caramos-new" || return
        if caramos_patches_plain "$diverted"; then
            if ! caramos_patches_same "$diverted" "$file"; then
                caramos_copy "$diverted" "$file" || return
            fi
        elif [ -e "$file" ] || [ -L "$file" ]; then
            rm -f -- "$file" || return
            caramos_patches_rmdir "$(dirname -- "$target")" || return
        fi
    done
}

# caramos_patches_clean GROUP NAME RECORDS BACK: every diverted file that is not what its owner shipped is put back to
# its owner's bytes by one of the group's patches or older forms, taken back with -R. When one cannot, nothing is
# written and caramos_patches_waiting says so.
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
        for form in "$1"/*/"${target##*/}".patch "$1"/*/"${target##*/}".1x-*.patch; do
            if [ ! -f "$form" ]; then
                continue
            fi
            status=0
            caramos_patches_run "$file.caramos-orig" "$diverted" "$form" -R || status=$?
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

# caramos_patches_plain FILE, on disk: a regular file, not a link. caramos_patches_same FILE FILE: both, and equal.
caramos_patches_plain() {
    [ -f "$1" ] && [ ! -L "$1" ]
}
caramos_patches_same() {
    caramos_patches_plain "$1" && caramos_patches_plain "$2" && cmp -s -- "$1" "$2"
}
