#!/usr/bin/env bash
# Chuyển máy Linux Mint 22 sang CaramOS: file này chỉ tải và cài chương trình "Chuyển sang CaramOS", rồi mở nó lên.
# Máy chưa đổi gì cho tới khi bạn đồng ý trong chương trình đó. Cách chạy:
#   curl -fsSL https://caramos.vietnamlinuxfamily.net/install-caramos-mint.sh | sudo bash
#
# Turns a Linux Mint 22 computer into CaramOS: this file only downloads and installs the program "Convert to CaramOS"
# and opens it. Nothing on the computer changes until you say yes in that program.
#
# What it does, in this order (packages/caramos-convert/README.md, "Một dòng lệnh trên trang"):
#   1. root, amd64, Linux Mint; else it stops and says how to run it
#   2. downloads caramos-convert_<version>_all.deb into a new private folder, and stops when its SHA-256 is not the one
#      written below
#   3. asks support.sh of that very file, before it is installed, whether this computer can be converted, and prints
#      its answer when it cannot
#   4. apt-get update, then apt-get install of the file, without questions; waits while another installer runs
#   5. opens the window "Chuyển sang CaramOS" for the person who typed sudo, or asks in this terminal without a screen
# It never converts by itself, never adds a software source and never writes into /etc/apt or /etc/caramos-release.
# `curl … | sudo sh`: the shell of that name cannot read what follows, and would end with words of its own. No
# `if`: a download that is cut after its first letter would run a program called `i`.
[ -n "${BASH_VERSION:-}" ] || {
    echo "Dòng lệnh này cần bash, máy chưa đổi gì. Bạn chạy lại với chữ bash ở cuối:" >&2
    echo "This needs bash, and nothing was changed. Run it again with bash at the end:" >&2
    echo "    curl -fsSL https://caramos.vietnamlinuxfamily.net/install-caramos-mint.sh | sudo bash" >&2
    exit 1
}
# Everything from here to the last line is in braces: bash runs nothing before it has read the closing one, so a download
# that was cut runs nothing, wherever the cut is.
{
set -euo pipefail

# Filled by `make -C packages/caramos-convert web` from the published .deb. The unfilled file stops at once.
DEB_VERSION='@VERSION@'
DEB_URL='@URL@'
DEB_SHA256='@SHA256@'

SELF_URL='https://caramos.vietnamlinuxfamily.net/install-caramos-mint.sh'
PAGE_URL='https://caramos.vietnamlinuxfamily.net/linux-mint/'
# The computer whose files are read; the tests put a made-up one here.
ROOT=''
TTY='/dev/tty'
# How long another installer (Mint's Update Manager) may hold apt's lock: 90 times 10 seconds.
WAIT_SECONDS=10
WAIT_TRIES=90
UNIT='caramos-convert.service'

WORK=''
VI_ONLY=''
COLOUR=''
# Set while a conversion that was cut waits to be finished: the person said yes to it before.
GOES_ON=''
# True as long as no conversion has begun; empty when one was cut (check_computer).
UNCHANGED_VI=' Máy chưa đổi gì.'
UNCHANGED_EN=' Nothing on the computer has changed.'

# -- what the person reads -------------------------------------------------------------------------------------------
setup_language() {
    local lang=${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}
    if [ -z "$lang" ] && [ -r "$ROOT/etc/default/locale" ]; then
        lang=$(sed -n 's/^LANG=["'\'']\{0,1\}\([^"'\'']*\).*/\1/p' "$ROOT/etc/default/locale" | tail -n 1)
    fi
    case "$lang" in
        vi*) VI_ONLY=1 ;;
    esac
    if [ -t 1 ]; then
        COLOUR=1
    fi
}

# say VIETNAMESE ENGLISH: the Vietnamese line, and the English one below it unless the computer speaks Vietnamese.
say() {
    printf '%s\n' "$1"
    if [ -z "$VI_ONLY" ] && [ -n "${2:-}" ]; then
        if [ -n "$COLOUR" ]; then
            printf '\033[2m%s\033[0m\n' "$2"
        else
            printf '%s\n' "$2"
        fi
    fi
}

step() {
    printf '\n'
    if [ -n "$COLOUR" ]; then
        printf '\033[1;34m==>\033[0m '
    else
        printf '==> '
    fi
    say "$@"
}

# stop VIETNAMESE ENGLISH: the reason, and the end with status 1. The private folder goes with the trap.
stop() {
    printf '\n' >&2
    say "$@" >&2
    exit 1
}

cleanup() {
    if [ -n "$WORK" ] && [ -d "$WORK" ]; then
        rm -rf -- "$WORK"
    fi
}

# -- 1. the computer -------------------------------------------------------------------------------------------------
check_filled() {
    case "$DEB_VERSION" in
        '' | *@*) unfilled ;;
    esac
    case "$DEB_SHA256" in
        *[!0-9a-f]*) unfilled ;;
    esac
    if [ "${#DEB_SHA256}" -ne 64 ]; then
        unfilled
    fi
    case "$DEB_URL" in
        https://*/caramos-convert_"$DEB_VERSION"_all.deb) ;;
        *) unfilled ;;
    esac
}

unfilled() {
    stop 'File này là bản mẫu chưa điền phiên bản và mã kiểm tra, nên không làm gì cả. Bạn dùng file trên trang caramos.vietnamlinuxfamily.net.' \
        'This is the unfilled template of the script, so it does nothing. Use the one on caramos.vietnamlinuxfamily.net.'
}

check_root() {
    if [ "$(id -u)" != 0 ]; then
        stop "Cần chạy bằng quyền quản trị. Bạn gõ lại đúng dòng này, có chữ sudo: curl -fsSL $SELF_URL | sudo bash" \
            "It needs administrator rights. Type the line again, with sudo: curl -fsSL $SELF_URL | sudo bash"
    fi
}

# Only what can be told without the package. Which releases and editions it converts, support.sh of the package says.
check_computer() {
    local arch
    # A conversion that was cut may always go on, whatever the computer looks like in the middle (support.sh).
    if [ -e "$ROOT/var/lib/caramos/converting" ]; then
        GOES_ON=1 UNCHANGED_VI='' UNCHANGED_EN=''
        return 0
    fi
    if ! command -v dpkg >/dev/null 2>&1 || ! command -v apt-get >/dev/null 2>&1; then
        stop "Máy này không chạy Linux Mint nên không chuyển thẳng sang CaramOS được. Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới." \
            "This computer does not run Linux Mint, so it cannot be converted to CaramOS. You can download the ISO file at caramos.vietnamlinuxfamily.net and install CaramOS from it."
    fi
    arch=$(dpkg --print-architecture 2>/dev/null || true)
    if [ "$arch" != amd64 ]; then
        stop 'Hệ điều hành trên máy này không phải bản 64 bit cho chip Intel hoặc AMD, nên không chuyển thẳng sang CaramOS được.' \
            'The system on this computer is not made for 64-bit Intel or AMD processors, so it cannot be converted to CaramOS.'
    fi
    if [ ! -e "$ROOT/etc/linuxmint/info" ]; then
        stop "Máy này không chạy Linux Mint nên không chuyển thẳng sang CaramOS được. Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới." \
            "This computer does not run Linux Mint, so it cannot be converted to CaramOS. You can download the ISO file at caramos.vietnamlinuxfamily.net and install CaramOS from it."
    fi
}

# -- 2. the file -----------------------------------------------------------------------------------------------------
make_work() {
    if ! WORK=$(mktemp -d "${TMPDIR:-/tmp}/caramos-mint.XXXXXXXX" 2>/dev/null); then
        WORK=''
        stop "Ổ đĩa hết chỗ hoặc không ghi được, nên chưa tải được gì. Bạn dọn bớt file (ví dụ trong Thùng rác và thư mục Tải về) rồi chạy lại dòng lệnh.$UNCHANGED_VI" \
            "The disk is full or cannot be written, so nothing was downloaded. Free some space (the Trash and the Downloads folder, for example), then run the line again.$UNCHANGED_EN"
    fi
    # apt reads the file as the user _apt. Nobody but root can write here.
    chmod 0755 "$WORK"
}

# fetch URL FILE. curl takes https only, also after a redirect. wget follows a redirect to http as well (its --https-only
# is for recursive downloads): there the SHA-256 alone keeps a wrong file out. Both give up a download that stands still:
# curl by --speed-time, without which it waits for ever, wget by --timeout. --retry-max-time: no new try after that, or
# four of them would take two and a half minutes.
fetch() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 20 --speed-limit 1 --speed-time 30 \
            --retry-max-time 30 -o "$2" "$1" </dev/null
    elif command -v wget >/dev/null 2>&1; then
        wget -q --tries=3 --timeout=20 -O "$2" "$1" </dev/null
    else
        stop 'Máy không có curl hay wget để tải file. Bạn cài một trong hai (sudo apt install curl) rồi chạy lại.' \
            'Neither curl nor wget is installed, so the file cannot be downloaded. Install one of them (sudo apt install curl), then run this again.'
    fi
}

download() {
    local got status=0
    DEB="$WORK/caramos-convert_${DEB_VERSION}_all.deb"
    step "Tải chương trình Chuyển sang CaramOS ${DEB_VERSION}…" "Downloading Convert to CaramOS ${DEB_VERSION}…"
    fetch "$DEB_URL" "$DEB" || status=$?
    case "$status" in
        0) ;;
        22 | 8) # the server answered with an error: curl, wget
            stop "Máy chủ không có file này, có thể vì đã có bản mới hơn. Bạn mở trang $PAGE_URL, chép lại dòng lệnh rồi chạy.$UNCHANGED_VI" \
                "The server does not have this file, maybe because there is a newer version. Open $PAGE_URL, copy the line again and run it.$UNCHANGED_EN"
            ;;
        23 | 3) # the file could not be written: curl, wget
            disk_full >&2
            exit 1
            ;;
        *)
            stop "Không tải được file. Bạn kiểm tra mạng rồi chạy lại dòng lệnh.$UNCHANGED_VI" \
                "The file could not be downloaded. Check the network and run the line again.$UNCHANGED_EN"
            ;;
    esac
    got=$(sha256sum "$DEB" | cut -d ' ' -f 1)
    if [ "$got" != "$DEB_SHA256" ]; then
        stop "File tải về không đúng mã kiểm tra (SHA-256), có thể vì tải bị đứt giữa chừng, nên không cài. Bạn chạy lại dòng lệnh sau ít phút.$UNCHANGED_VI Mã cần có: $DEB_SHA256, mã của file: $got" \
            "The downloaded file does not have the right SHA-256 sum, maybe because the download broke off, so it is not installed. Run the line again in a few minutes.$UNCHANGED_EN Expected $DEB_SHA256, got $got"
    fi
    say 'File đúng mã kiểm tra SHA-256.' 'The SHA-256 sum of the file is right.'
}

# -- 3. the package's own answer -------------------------------------------------------------------------------------
check_support() {
    local answer code text
    if ! dpkg-deb --fsys-tarfile "$DEB" | tar -xOf - ./usr/lib/caramos-convert/support.sh >"$WORK/support.sh"; then
        if no_room; then
            printf '\n' >&2
            disk_full >&2
            exit 1
        fi
        stop 'File tải về không đọc được, nên không cài. Bạn chạy lại dòng lệnh sau ít phút.' \
            'The downloaded file cannot be read, so it is not installed. Run the line again in a few minutes.'
    fi
    # shellcheck disable=SC2016 # expanded by sh
    if answer=$(sh -c '. "$1" && caramos_convert_support "$2" "$3"' support "$WORK/support.sh" "$ROOT" \
            "$(dpkg --print-architecture)" </dev/null); then
        return 0
    fi
    code=${answer% *}
    # shellcheck disable=SC2016
    if ! text=$(sh -c '. "$1" && caramos_convert_refusal "$2"' support "$WORK/support.sh" "$code" </dev/null); then
        text="caramos-convert: $code"
    fi
    printf '\n' >&2
    if [ -n "$VI_ONLY" ]; then
        printf '%s\n' "$text" | head -n 1 >&2
    else
        printf '%s\n' "$text" >&2
    fi
    exit 1
}

# -- 4. apt ----------------------------------------------------------------------------------------------------------
# apt_once LOG ARGS: one apt-get, its words on the screen and in LOG. Its own status counts: on a full disk tee fails, also
# when the install worked. In English, because `locked` and `why` look for
# English words: sudo keeps the language, so apt would speak Vietnamese on a Vietnamese computer.
apt_once() {
    local log=$1 status=0
    shift
    LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive apt-get -q "$@" </dev/null 2>&1 | tee "$log" || status=${PIPESTATUS[0]}
    return "$status"
}

locked() {
    grep -qE 'Could not get lock|Unable to acquire the dpkg frontend lock|Unable to lock (the )?(administration )?director' "$1"
}

# apt_run LOG ARGS: apt_once, again and again while another installer holds the lock.
apt_run() {
    local log=$1 tries=0 told=''
    while true; do
        if apt_once "$@"; then
            return 0
        fi
        if ! locked "$log"; then
            return 1
        fi
        tries=$((tries + 1))
        if [ "$tries" -ge "$WAIT_TRIES" ]; then
            return 1
        fi
        if [ -z "$told" ]; then
            told=1
            say 'Trình cập nhật của Linux Mint hoặc một chương trình cài đặt khác đang chạy. Mình đợi nó xong rồi làm tiếp, bạn không cần làm gì.' \
                'The Update Manager of Linux Mint or another installer is running. This waits until it is done; you do not need to do anything.'
        fi
        sleep "$WAIT_SECONDS"
    done
}

# Whether not even a small file can be written any more.
no_room() {
    ! { head -c 65536 /dev/zero >"$WORK/room"; } 2>/dev/null
}

disk_full() {
    say 'Ổ đĩa hết chỗ. Bạn dọn bớt file (ví dụ trong Thùng rác và thư mục Tải về) rồi chạy lại dòng lệnh.' \
        'The disk is full. Free some space (the Trash and the Downloads folder, for example), then run the line again.'
}

# why LOG: what went wrong in apt's words, said in plain ones, and what to do.
why() {
    if locked "$1"; then
        say 'Một chương trình cài đặt khác vẫn chạy sau 15 phút. Bạn đợi nó xong (hoặc khởi động lại máy) rồi chạy lại dòng lệnh.' \
            'Another installer was still running after 15 minutes. Wait until it is done, or restart the computer, then run the line again.'
    elif grep -qE "dpkg was interrupted|dpkg --configure -a" "$1"; then
        say 'Lần cài phần mềm trước trên máy bị ngắt giữa chừng. Bạn chạy lệnh sudo dpkg --configure -a, đợi xong rồi chạy lại dòng lệnh.' \
            'An earlier install on this computer was cut off. Run sudo dpkg --configure -a, wait until it ends, then run the line again.'
    elif grep -qE 'No space left on device|You don.t have enough free space' "$1" || no_room; then
        disk_full
    elif grep -q 'without --allow-downgrades' "$1"; then
        say 'Máy đã có bản mới hơn của chương trình này. Bạn mở "Chuyển sang CaramOS" trong menu, hoặc gõ sudo caramos-convert.' \
            'This computer already has a newer version of the program. Open "Convert to CaramOS" in the menu, or type sudo caramos-convert.'
    elif grep -qE 'Unmet dependencies|held broken packages|unmet dependencies' "$1"; then
        say 'Máy đang có gói phần mềm hỏng hoặc thiếu, nên apt không cài được. Bạn mở Trình quản lý cập nhật, cài hết bản cập nhật, rồi chạy lại dòng lệnh.' \
            'Some packages on this computer are broken or missing, so apt cannot install. Open the Update Manager, install all updates, then run the line again.'
    elif grep -qE 'Temporary failure resolving|Could not resolve|Failed to fetch|Could not connect' "$1"; then
        say 'Máy không tải được phần mềm cần thêm. Bạn kiểm tra mạng rồi chạy lại dòng lệnh.' \
            'The computer could not download the software it needs. Check the network and run the line again.'
    else
        say 'apt báo lỗi ở các dòng phía trên, dòng bắt đầu bằng E:. Bạn chụp lại màn hình rồi gửi cho CaramOS ở trang caramos.vietnamlinuxfamily.net.' \
            'apt says what went wrong above, in the lines that begin with E:. Take a picture of the screen and send it to CaramOS through caramos.vietnamlinuxfamily.net.'
    fi
}

installed() {
    [ "$(dpkg-query -W -f='${Status}' caramos-convert 2>/dev/null || true)" = 'install ok installed' ]
}

install_package() {
    step 'Cập nhật danh sách phần mềm của máy…' 'Updating the list of software…'
    if ! apt_run "$WORK/update.log" update; then
        if locked "$WORK/update.log"; then
            stop_after "$WORK/update.log"
            return 0
        fi
        # A source that does not answer must not stop it here: what the package needs is mostly there already, and the
        # program names every such source before it asks.
        say 'Có nguồn phần mềm không cập nhật được (xem các dòng phía trên). Mình vẫn thử cài tiếp.' \
            'A software source could not be updated (see above). The installation is tried anyway.'
    fi
    step 'Cài chương trình Chuyển sang CaramOS…' 'Installing Convert to CaramOS…'
    if ! apt_run "$WORK/install.log" install -y --no-install-recommends \
            -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$DEB"; then
        stop_after "$WORK/install.log"
        return 0
    fi
    if ! installed; then
        stop_after "$WORK/install.log"
    fi
    say "Đã cài xong.$UNCHANGED_VI" "Installed.$UNCHANGED_EN"
}

# stop_after LOG: the reason, and the end. Only a conversion that was cut goes on with the program that is there already:
# it repairs what the cut left behind, which apt may refuse to touch.
stop_after() {
    if [ -n "$GOES_ON" ] && installed; then
        printf '\n'
        say 'apt chưa cài được bản vừa tải, có thể vì lần chuyển trước bị ngắt giữa chừng. Chương trình có sẵn trên máy sẽ sửa và làm tiếp.' \
            'apt could not install the file, maybe because the conversion was cut off. The program that is already here repairs that and continues.'
        return 0
    fi
    printf '\n' >&2
    why "$1" >&2
    say 'Máy chưa chuyển sang CaramOS.' 'The computer has not been converted.' >&2
    exit 1
}

# -- 5. the window, or this terminal ---------------------------------------------------------------------------------
# is_mine SESSION SEAT: an active graphical session of the person who typed sudo, on this seat (empty: on none).
is_mine() {
    local values
    values=$(loginctl show-session "$1" -p User -p Type -p Class -p Active -p Remote -p Seat 2>/dev/null || true)
    if [ -n "$2" ]; then
        case "$values" in
            *Remote=yes*) return 1 ;;
        esac
    elif grep -q '^Seat=.' <<<"$values"; then
        return 1
    fi
    grep -qx "User=$SUDO_UID" <<<"$values" && grep -qx 'Class=user' <<<"$values" && grep -qx 'Active=yes' <<<"$values" &&
        grep -qxE 'Type=(x11|wayland)' <<<"$values"
}

# Whether the person who typed sudo has a screen for the window, as the engine finds them (person.py): the active local
# graphical session of seat0 is theirs, or they work from afar (xrdp) in a desktop without a seat. Not over ssh, even
# when they are logged in at the screen as well.
has_screen() {
    local uid=${SUDO_UID:-} own session values
    case "$uid" in
        '' | 0 | *[!0-9]*) return 1 ;;
    esac
    command -v loginctl >/dev/null 2>&1 || return 1
    # A terminal of the desktop runs in the person's user manager; ssh and a text console in a session of their own.
    own=$(sed -n 's|.*/session-\([^/]*\)\.scope$|\1|p' "$ROOT/proc/self/cgroup" 2>/dev/null | head -n 1)
    if [ -n "$own" ]; then
        values=$(loginctl show-session "$own" -p Type -p Remote 2>/dev/null || true)
        case "$values" in
            *Remote=yes*) return 1 ;;
        esac
        case "$values" in
            *Type=x11* | *Type=wayland*) ;;
            *) return 1 ;;
        esac
    fi
    session=$(loginctl show-seat seat0 -p ActiveSession --value 2>/dev/null || true)
    if [ -n "$session" ] && is_mine "$session" seat0; then
        return 0
    fi
    for session in $(loginctl show-user "$uid" -p Sessions --value 2>/dev/null || true); do
        if is_mine "$session" ''; then
            return 0
        fi
    done
    return 1
}

# Whether caramos-convert.service runs or is about to: the postinst has just started it.
unit_busy() {
    case "$(systemctl is-active "$UNIT" 2>/dev/null || true)" in
        active | activating | reloading) return 0 ;;
    esac
    [ -n "$(systemctl list-jobs --no-legend "$UNIT" 2>/dev/null || true)" ]
}

menu_hint() {
    say 'Bạn gõ sudo caramos-convert hoặc mở "Chuyển sang CaramOS" trong menu.' \
        'Type sudo caramos-convert or open "Convert to CaramOS" in the menu.'
}

goes_on() {
    say 'Lần chuyển trước bị ngắt giữa chừng. Bạn đã đồng ý từ trước nên chương trình làm tiếp, không hỏi lại.' \
        'The conversion was cut off before its end. You said yes to it then, so the program continues without another question.'
}

open_window() {
    local status=0
    step 'Mở cửa sổ Chuyển sang CaramOS…' 'Opening the window Convert to CaramOS…'
    # The postinst started it for the person who typed sudo (SUDO_UID): a second start would replace that window.
    if ! unit_busy; then
        caramos-convert --window </dev/null >/dev/null 2>&1 || status=$?
    fi
    printf '\n'
    case "$status" in
        0 | 5) ;; # 5: it works already
        *)
            say 'Chưa mở được cửa sổ.' 'The window could not be opened.'
            menu_hint
            return 0
            ;;
    esac
    if [ -n "$GOES_ON" ]; then
        goes_on
        say 'Cửa sổ không hiện thì bạn mở "Chuyển sang CaramOS" trong menu.' \
            'If no window comes up, open "Convert to CaramOS" in the menu.'
        return 0
    fi
    say 'Cửa sổ "Chuyển sang CaramOS" đang mở trên màn hình. Chương trình xem máy, nói rõ cái gì giữ nguyên, cái gì sẽ đổi, rồi hỏi bạn.' \
        'The window "Convert to CaramOS" is opening on the screen. It looks at the computer, tells you what stays and what changes, and asks you.'
    say 'Bạn bấm đồng ý thì chương trình chạy thử trọn việc chuyển trên một bản sao của máy trước, ổn rồi mới chuyển thật. Bấm "Để sau" thì máy giữ nguyên.' \
        'Only after your yes does it try the whole conversion on a copy of the computer, and then do the real one. "Later" leaves everything as it is.'
    say 'Cửa sổ không hiện thì bạn mở "Chuyển sang CaramOS" trong menu.' \
        'If no window comes up, open "Convert to CaramOS" in the menu.'
}

in_terminal() {
    local tries=0 status=0
    # The postinst started the unit, which ends at once when nobody can see its window. Unless a conversion that was
    # cut goes on: then the text form says so.
    while unit_busy && [ "$tries" -lt 30 ]; do
        tries=$((tries + 1))
        sleep 1
    done
    if ! { : <"$TTY"; } 2>/dev/null; then
        printf '\n'
        say 'Không có màn hình nào để mở cửa sổ. Bạn gõ lệnh sudo caramos-convert để chương trình chạy ngay trong terminal.'"$UNCHANGED_VI" \
            'There is no screen for the window. Type sudo caramos-convert and the program runs in the terminal.'"$UNCHANGED_EN"
        return 0
    fi
    step 'Không có màn hình nào để mở cửa sổ, nên chương trình chạy ngay trong terminal này.' \
        'There is no screen for the window, so the program runs in this terminal.'
    if [ -n "$GOES_ON" ]; then
        goes_on
    else
        say 'Chương trình xem máy rồi hỏi. Bạn đồng ý thì nó chạy thử trên một bản sao của máy trước, ổn rồi mới chuyển thật. Trả lời không thì máy giữ nguyên.' \
            'It looks at the computer, then asks. After your yes it first tries everything on a copy of the computer, and only then does the real one. No leaves everything as it is.'
    fi
    printf '\n'
    # shellcheck disable=SC2094 # a terminal, not a file
    caramos-convert <"$TTY" >"$TTY" 2>&1 || status=$?
    case "$status" in
        0 | 5) ;;
        *)
            printf '\n'
            say 'Lúc nào muốn chuyển, bạn gõ sudo caramos-convert hoặc mở "Chuyển sang CaramOS" trong menu.' \
                'Whenever you want to convert, type sudo caramos-convert or open "Convert to CaramOS" in the menu.'
            ;;
    esac
}

main() {
    # stdin is the pipe from curl, which may still hold text after the end: no program here may read it. Questions
    # come from the terminal ($TTY).
    exec </dev/null
    # The .deb must be readable for apt's user _apt and writable for root only, whatever the shell had before.
    umask 022
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    setup_language
    check_filled
    say "Dòng lệnh này tải và cài chương trình Chuyển sang CaramOS ${DEB_VERSION}, rồi mở nó lên. Máy chỉ đổi khi bạn đồng ý trong chương trình đó." \
        "This downloads and installs Convert to CaramOS ${DEB_VERSION}, then opens it. The computer changes only when you say yes there."
    say "Nội dung file lệnh này: $SELF_URL. Hướng dẫn: $PAGE_URL" "This script: $SELF_URL. Guide: $PAGE_URL"
    check_root
    check_computer
    make_work
    download
    check_support
    install_package
    if has_screen; then
        open_window
    else
        in_terminal
    fi
}

main "$@"
}
