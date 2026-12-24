# The way back of the files that lib/patches.sh patched, and the record of them that it needs (design 4.4).
# tools/maintscripts.py writes the calls of caramos_patched_changed (configure and abort-remove, before the diversions
# of older versions go), caramos_patched_withdraw and caramos_patches_release (both before all diversions go). They
# stand in every package: an older version may have had patches. It needs lib/divert.sh.
#
# A name is a group of targets that call each other, and its first line is the one that the others call. So its files
# go back together, the last line first, and what stays, stays together: no file may call what another one lacks. dpkg
# keeps the diversions in no order, and the manifest of the version that patched the files is gone once a newer one is
# unpacked. So the names, the order and the diverted names are recorded in /var/lib/caramos/patches/<binary>: a line
# with the md5 of the rest, then `<name> <patched or upstream> <target path> <suffix> <md5 of the name's patches>` for
# every target, sorted by name; the last field is the last column of the manifest, and records of older builds lack it.
# `patched`: a file of that name may be patched. It is recorded before the first one is. `upstream`: all of them are
# their owner's. Without a record, or with a damaged one, the diversions go in the order in which dpkg lists them.
#
# Every step says `|| return`, as in lib/divert.sh.

# caramos_patched_changed PATH...: give back every name that this version of the package has no more, or with other
# lines or other patches, before anything else changes. lib/patches.sh then starts from the owners' files: neither the
# old files with the new ones nor a part of the old ones are ever in use together. PATH are all targets of this
# version. When a file of such a name has to stay (caramos_patches_stays) and this version wants one of its targets,
# the whole name stays as it is: caramos_patched_held holds its targets, which nothing changes until the owner's next
# update, or the person, lets them go back. dpkg tells us of that update only while this version has a `.patches` line
# for a file of that owner; else they go back when the package is configured the next time. With `all` instead of paths,
# as lib/patches.sh asks after an owner's update, every such name is held.
caramos_patched_changed() {
    local changed held lines manifest name targets
    caramos_patched_held=
    lines=$(caramos_patched_lines) || return
    if [ -z "$lines" ]; then
        return 0
    fi
    manifest=$DPKG_ROOT/usr/share/caramos/patches/$DPKG_MAINTSCRIPT_PACKAGE/manifest
    if [ ! -f "$manifest" ]; then
        manifest=/dev/null
    fi
    changed=$(printf '%s\n' "$lines" | awk '
        NR == FNR && !($1 in was) { names[++count] = $1 }
        NR == FNR { was[$1] = was[$1] $3 "|" $4 "|" $5 " "; next }
        { now[$1] = now[$1] $2 "|" $4 "|" $6 " " }
        END { for (i = 1; i <= count; i++) if (was[names[i]] != now[names[i]]) print names[i] }
    ' - FS='\t' "$manifest") || return
    # Until all of them are done, for whoever goes on after a failure.
    for name in $changed; do
        targets=$(caramos_patched_targets "$lines" "$name") || return
        caramos_patched_held="$caramos_patched_held $targets"
    done
    held=
    for name in $changed; do
        targets=$(caramos_patched_targets "$lines" "$name") || return
        caramos_patched_older "$name" "$*" $targets || {
            caramos_log "patch: $name failed, its files stay as they are"
            return 1
        }
        if [ -n "$caramos_patched_kept" ]; then
            held="$held $targets"
        fi
    done
    caramos_patched_held=$held
}

# caramos_patched_older NAME WANTED PATH...: give back one name of an older version, unless caramos_patched_kept says
# that it has to stay. WANTED are the targets of this version, with a blank between them, or `all`.
caramos_patched_older() {
    local all name path wanted
    name=$1
    all=$2
    shift 2
    caramos_patched_ask "$name" "$@" || return
    wanted=
    for path in "$@"; do
        case " $all " in
            *" $path "* | ' all ') wanted=yes ;;
        esac
    done
    if [ -n "$caramos_patched_kept" ] && [ -n "$wanted" ]; then
        return 0
    fi
    caramos_patched_back "$@" || return
    caramos_patched_kept=
    caramos_patched_remember "$name" || return
}

# caramos_patched_withdraw: the package goes: give back every recorded name.
caramos_patched_withdraw() {
    local lines name names targets
    lines=$(caramos_patched_lines) || return
    names=$(printf '%s\n' "$lines" | awk 'NF && !seen[$1]++ { print $1 }') || return
    for name in $names; do
        targets=$(caramos_patched_targets "$lines" "$name") || return
        caramos_patches_release "$name" $targets || return
    done
    caramos_patched_forget || return
}

# caramos_patches_release NAME PATH...: give the files of a name back to their owners, the last one first. When one of
# them has to stay (caramos_patches_stays), the others stay too, without their diversions, and the owner's next update
# brings clean files. The one that has to goes last, so that a second run after a kill sees the same.
caramos_patches_release() {
    caramos_patched_ask "$@" || return
    shift
    caramos_patched_back "$@" || return
}

# caramos_patched_ask NAME PATH...: does one of the files have to stay? caramos_patched_kept is its path, or empty.
caramos_patched_ask() {
    local by name path state
    caramos_patched_kept=
    name=$1
    shift
    state=$(caramos_patched_state "$name") || return
    if [ "$state" = upstream ]; then
        return 0 # none of them is patched
    fi
    for path in "$@"; do
        by=$(dpkg-divert --listpackage "$path") || return
        if [ "$by" != "$DPKG_MAINTSCRIPT_PACKAGE" ]; then
            continue
        fi
        caramos_patches_stays "$name" "$path" || return
        if [ -n "$caramos_patched_kept" ]; then
            return 0
        fi
    done
}

# caramos_patched_back PATH...: what caramos_patches_release does after caramos_patched_ask.
caramos_patched_back() {
    local back ours path
    back=
    for path in "$@"; do
        back="$path $back"
    done
    ours=patched
    if [ -n "$caramos_patched_kept" ]; then
        ours=stays
    fi
    for path in $back; do
        if [ "$path" != "$caramos_patched_kept" ]; then
            caramos_undivert "$path" "$ours" || return
        fi
    done
    if [ -n "$caramos_patched_kept" ]; then
        caramos_undivert "$caramos_patched_kept" patched || return
    fi
}

# caramos_patches_stays NAME PATH: will caramos_undivert leave the patched file at PATH, which this package diverts?
# Because its diverted file is damaged, gone or a folder, or because a person froze it. caramos_patched_kept is then
# PATH, else empty, and a log line says it. A file whose owner is gone goes, and nobody calls it any more.
caramos_patches_stays() {
    local diverted file owners recorded status
    caramos_patched_kept=
    file=$DPKG_ROOT$2
    diverted=$(dpkg-divert --truename "$2") || return
    status=0
    caramos_divert_damaged "$2" || status=$?
    case $status in
        0) caramos_patched_kept=$2 ;;
        1) ;;
        *) return "$status" ;;
    esac
    owners=$(caramos_divert_owners "$2") || return
    if [ -z "$caramos_patched_kept" ] && [ -n "$owners" ] && caramos_divert_plain "$file"; then
        if caramos_divert_folder "$DPKG_ROOT$diverted" || ! caramos_divert_there "$DPKG_ROOT$diverted"; then
            # Somebody deleted it. But when a removal was cut, it is the original that is at PATH already.
            recorded=$(caramos_recorded_md5 "$owners" "$2") || return
            if [ -n "$recorded" ] && ! caramos_divert_is "$file" "$recorded"; then
                caramos_patched_kept=$2
            fi
        elif caramos_fixed "$file" && ! caramos_divert_same "$DPKG_ROOT$diverted" "$file"; then
            caramos_log "patch: $1 stays patched, $2 cannot be changed"
            caramos_patched_kept=$2
            return 0
        fi
    fi
    if [ -z "$caramos_patched_kept" ]; then
        return 0
    fi
    if caramos_divert_folder "$DPKG_ROOT$diverted"; then
        caramos_log "patch: $1 stays patched, $diverted is a folder"
    else
        caramos_log "patch: waiting for $1, $diverted is damaged"
    fi
}

# caramos_patched_lines: print the lines of the record. Nothing when there is none, or when it is not whole any more: a
# disk that cannot read it must not stop dpkg either.
caramos_patched_lines() {
    local end file lines sum
    end='
'
    file=$DPKG_ROOT/var/lib/caramos/patches/$DPKG_MAINTSCRIPT_PACKAGE
    if [ ! -f "$file" ]; then
        return 0
    fi
    lines=$(cat -- "$file") || lines=
    sum=$(printf '%s\n' "${lines#*"$end"}" | md5sum) || return
    if [ "${lines%%"$end"*}" = "${sum%% *}" ]; then
        printf '%s\n' "${lines#*"$end"}"
    fi
}

# caramos_patched_targets LINES NAME: print the targets of a name, in their order, with a blank after each.
caramos_patched_targets() {
    printf '%s\n' "$1" | awk -v name="$2" '$1 "" == name "" { printf "%s ", $3 }'
}

# caramos_patched_state NAME: print `patched` or `upstream`; nothing when the name is not recorded.
caramos_patched_state() {
    local end lines
    end='
'
    lines=$(caramos_patched_lines) || return
    case "$end$lines" in
        *"$end$1 patched "*) echo patched ;;
        *"$end$1 upstream "*) echo upstream ;;
    esac
}

# caramos_patched_remember NAME [STATE RECORDS]: record these lines for the name, instead of what it had; without STATE
# the name goes. RECORDS are those of caramos_patches_records; the md5 of the name's patches comes from the manifest.
caramos_patched_remember() {
    local file lines manifest new patches records status sum
    lines=$(caramos_patched_lines) || return
    records=$(printf '%s ' ${3:-}) || return
    patches=
    manifest=$DPKG_ROOT/usr/share/caramos/patches/$DPKG_MAINTSCRIPT_PACKAGE/manifest
    if [ -n "${2:-}" ] && [ -f "$manifest" ]; then
        patches=$(awk -F '\t' -v name="$1" '$1 "" == name "" { print $6; exit }' "$manifest") || return
    fi
    new=$(printf '%s\n' "$lines" | LC_ALL=C awk -v name="$1" -v state="${2:-}" -v records="$records" \
        -v patches="$patches" '
        BEGIN {
            count = split(records, record, " ")
            for (i = 1; i <= count; i++) {
                split(record[i], field, "|")
                own = own name " " state " " field[1] " " field[2] (patches == "" ? "" : " " patches) "\n"
            }
        }
        !NF || $1 "" == name "" { next }
        $1 "" > name "" { printf "%s", own; own = "" }
        { print }
        END { printf "%s", own }
    ') || return
    if [ "$new" = "$lines" ]; then
        return 0
    fi
    if [ -z "$new" ]; then
        caramos_patched_forget
        return
    fi
    sum=$(printf '%s\n' "$new" | md5sum) || return
    file=$DPKG_ROOT/var/lib/caramos/patches/$DPKG_MAINTSCRIPT_PACKAGE
    status=0
    (
        umask 022
        if [ ! -d "${file%/*}" ]; then
            # From inside the root: mkdir -p tries every folder of a path that it is given.
            cd -- "$DPKG_ROOT/" && mkdir -p -- var/lib/caramos/patches && sync -- var/lib/caramos var/lib || exit
        fi
        printf '%s\n%s\n' "${sum%% *}" "$new" > "$file.caramos-new" || exit
    ) || status=$?
    if [ "$status" = 0 ]; then
        caramos_settle "$file.caramos-new" "$file" || status=$?
    fi
    if [ "$status" != 0 ]; then
        rm -f -- "$file.caramos-new"
        return "$status"
    fi
}

# caramos_patched_forget: no name is patched any more: delete the record, and the folders that nothing else needs.
caramos_patched_forget() {
    local folder record
    folder=$DPKG_ROOT/var/lib/caramos/patches
    record=${folder:?}/${DPKG_MAINTSCRIPT_PACKAGE:?}
    if [ -d "$folder" ]; then
        rm -f -- "$record" "$record.caramos-new" || return
    fi
    for folder in "$folder" "${folder%/*}"; do
        if [ -d "$folder" ]; then
            rmdir --ignore-fail-on-non-empty -- "$folder" || return
        fi
    done
}
