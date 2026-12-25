# caramos_edition_guard "EDITION...": refuse a Linux Mint edition that is not one of them (TC-MS-11). The preinst runs
# it on `install` only: refusing an update would leave dpkg half done on an unattended machine.
#
# The machine is of a listed edition when
#   - an EDITION line of /etc/linuxmint/info names it (a link there is followed inside $DPKG_ROOT), or
#   - its package mint-info-<edition in lower case> is there, in any state but removed (`config-files`,
#     `not-installed`).
# Both count, because neither alone is always right. The file is all a machine without such a package has. And
# caramos-ota's identity writer names the first desktop it finds, Cinnamon before Xfce: an Xfce machine with Cinnamon
# added says EDITION="Cinnamon", and only mint-info-xfce still tells that it is an Xfce machine (its handover installs
# caramos-settings-xfce for the first time there).
#
# The file is read leniently, so that a right machine is never refused for its spelling: a byte order mark, CRLF line
# ends, spaces around `=`, double, single or no quotes, any case (`XFCE`, `xfce`). Every EDITION line counts, not only
# the last one as `.` would read it. An empty value names nothing. A file that cannot be read names nothing either, and
# the package decides.
#
# Otherwise it prints on stderr why, and that nothing was changed (and on the Cinnamon edition, asked for Xfce, what the
# person can do), and returns 1: the preinst fails before the unpack, so dpkg leaves the machine as it was.
caramos_edition_guard() {
    local info named edition package state wanted
    info=$(caramos_real /etc/linuxmint/info) || return
    # Not `|| return`: a missing or unreadable file is one of the cases above, and the package decides then.
    named=$(caramos_edition_named "$1" "$info" 2>/dev/null) || named=
    case "$named" in
        +) return 0 ;;
    esac
    for edition in $1; do
        package=mint-info-$(printf '%s' "$edition" | tr '[:upper:]' '[:lower:]') || return
        # dpkg-query fails for a package it does not know: that is no package.
        state=$(dpkg-query -W -f '${db:Status-Status}' "$package" 2>/dev/null) || state=
        case "$state" in
            '' | not-installed | config-files) ;;
            *) return 0 ;;
        esac
    done
    wanted=$(printf '%s\n' "$1" | sed 's/ \{1,\}/ or /g') || return
    if [ -n "$named" ]; then
        printf '%s: this package is for Linux Mint %s; /etc/linuxmint/info says EDITION="%s". Nothing was changed.\n' \
            "${DPKG_MAINTSCRIPT_PACKAGE:-caramos}" "$wanted" "${named#-}" >&2
    else
        printf '%s: this package is for Linux Mint %s; %s Nothing was changed.\n' \
            "${DPKG_MAINTSCRIPT_PACKAGE:-caramos}" "$wanted" \
            '/etc/linuxmint/info names no edition, and no mint-info package of it is installed.' >&2
    fi
    case "$1:$named" in
        Xfce:-[Cc][Ii][Nn][Nn][Aa][Mm][Oo][Nn]) caramos_edition_no_xfce_here >&2 ;;
    esac
    return 1
}

# caramos_edition_no_xfce_here: what a person is told who asked apt for CaramOS's Xfce on the Cinnamon edition, in the
# language of their terminal. There is no way to add it there, and the refusal alone reads like a fault.
caramos_edition_no_xfce_here() {
    case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in
        vi*)
            printf '%s\n' 'Máy này cài bản Cinnamon, còn gói này là của bản Xfce.' \
                'Hiện chưa có cách thêm Xfce của CaramOS vào máy bản Cinnamon.' \
                'Muốn dùng bản Xfce, bạn sao lưu dữ liệu rồi cài lại máy bằng bộ cài CaramOS Xfce.'
            ;;
        *)
            printf '%s\n' 'This computer has the Cinnamon edition, and this package belongs to the Xfce edition.' \
                "CaramOS's Xfce desktop cannot be added to the Cinnamon edition yet." \
                'To have it, back up your files and install the computer again from the CaramOS Xfce image.'
            ;;
    esac
}

# caramos_edition_named "EDITION..." FILE, FILE on disk: print `+` when an EDITION line of FILE names one of them,
# else `-<the last value it names>`, else nothing.
caramos_edition_named() {
    awk -v wanted="$1" -v bom="$(printf '\357\273\277')" -v quote="'" '
        BEGIN { count = split(tolower(wanted), list, " ") }
        {
            sub(/\r$/, "")
            if (NR == 1 && index($0, bom) == 1) {
                $0 = substr($0, length(bom) + 1)
            }
        }
        /^[ \t]*EDITION[ \t]*=/ {
            value = $0
            sub(/^[ \t]*EDITION[ \t]*=[ \t]*/, "", value)
            sub(/[ \t]+$/, "", value)
            first = substr(value, 1, 1)
            if (length(value) >= 2 && (first == "\"" || first == quote) && substr(value, length(value)) == first) {
                value = substr(value, 2, length(value) - 2)
            }
            sub(/^[ \t]+/, "", value)
            sub(/[ \t]+$/, "", value)
            if (value == "") {
                next
            }
            last = value
            for (i = 1; i <= count; i++) {
                if (tolower(value) == list[i]) {
                    found = 1
                }
            }
        }
        END {
            if (found) {
                print "+"
            } else if (last != "") {
                print "-" last
            }
        }
    ' "$2" || return
}
