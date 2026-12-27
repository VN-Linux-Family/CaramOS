# Which computer CaramOS converts, and what the others are told (design 4.6), in POSIX sh. The preinst has a copy of this
# file in it, put there at build time, because it runs before the package is unpacked; the engine reads
# /usr/lib/caramos-convert/support.sh. So there is one table and one text for each answer.

# Linux Mint 27 becomes CaramOS 2, and CaramOS 2 is not out yet: `closed`. The release of 2.0 makes `open` of it, here and
# nowhere else (README.md, "Linux Mint 27").
CARAMOS_CONVERT_MINT_27=closed

# caramos_convert_open_27 ROOT: whether a Linux Mint 27 may be converted. Before the release only where root has made this
# file by hand, for our own tests: nobody else may own or write the file or its folder, as view.py asks of the sources there.
# The preinst and the engine are root; the tests are whoever runs them.
caramos_convert_open_27() {
    local folder me
    if [ "$CARAMOS_CONVERT_MINT_27" = open ]; then
        return 0
    fi
    folder="$1/etc/caramos-convert.d"
    me=$(id -u)
    [ -n "$(find "$folder" -prune -type d -user "$me" ! -perm /022 2>/dev/null)" ] &&
        [ -n "$(find "$folder/caramos-2.0-test" -prune -type f -user "$me" ! -perm /022 2>/dev/null)" ]
}

# caramos_convert_support ROOT ARCH: print one line, `<code> <edition>`, and return 0 when the computer whose files are
# below ROOT ("" for this one) and whose packages are for ARCH can be converted. The code is ok then, and the edition
# cinnamon or xfce. For every other computer it returns 1, and the line is a code of caramos_convert_refusal and `-`.
#
# It reads /etc/linuxmint/info, /etc/os-release and dpkg's status file, and executes none of them. The first answer that
# fits counts:
#   ok -         a conversion was cut here (its journal exists): it may always go on, whatever the computer looks like in
#                the middle. The edition is in the journal and nowhere else: by then the info file can name the wrong one
#   arch         not amd64
#   caramos      a CaramOS desktop from packages, whole or half installed
#   caramos-ota  caramos-ota alone: a CaramOS 1.x computer, or a Mint one with install-caramos-ota.sh
#   not-mint     no info file, or not Mint's base-files (caramos_convert_renamed)
#   lmde         Linux Mint without an Ubuntu below it. Its info file says Cinnamon, so nothing else tells
#   mint-old, mint-27, mint-new
#                another release than those of the table in caramos_convert_answer
#   mate, edition
#                another edition than Cinnamon and Xfce
caramos_convert_support() {
    local answer
    answer=$(caramos_convert_answer "$1" "$2")
    case "$answer" in
        'ok '*)
            printf '%s\n' "$answer"
            return 0
            ;;
    esac
    printf '%s -\n' "$answer"
    return 1
}

# caramos_convert_release ROOT: print the release of the Linux Mint below ROOT and its codename, `22.1 xia`. The engine
# asks here and not the info file, which can still say CaramOS 1.x (caramos_convert_renamed).
caramos_convert_release() {
    local release
    if ! caramos_convert_renamed "$1"; then
        printf '%s %s\n' "$(caramos_convert_value "$1/etc/linuxmint/info" RELEASE)" \
            "$(caramos_convert_value "$1/etc/linuxmint/info" CODENAME)"
        return 0
    fi
    # Mint's base-files has the release in its version: 21.3.0, 13ubuntu10mint22.1.0+xia, 13ubuntu10mint22.3.0.
    release=$(caramos_convert_packages "$1" '^base-files$')
    release=${release#* }
    release=${release##*mint}
    case "${release%.*}" in
        22.0) echo '22 wilma' ;;
        22.1) echo '22.1 xia' ;;
        22.2) echo '22.2 zara' ;;
        22.3) echo '22.3 zena' ;;
        27.0) echo '27 adrien' ;;
        *) printf '%s -\n' "${release%.*}" ;;
    esac
}

# caramos_convert_answer ROOT ARCH: `ok <edition or ->` or a code of caramos_convert_refusal.
caramos_convert_answer() {
    local base edition
    if [ -e "$1/var/lib/caramos/converting" ]; then
        echo 'ok -'
        return 0
    fi
    if [ "$2" != amd64 ]; then
        echo arch
        return 0
    fi
    case "$(caramos_convert_packages "$1" '^caramos-(settings-common|desktop-.*|ota)$')" in
        *caramos-settings-common* | *caramos-desktop-*) echo caramos; return 0 ;;
        *caramos-ota*) echo caramos-ota; return 0 ;;
    esac
    if caramos_convert_renamed "$1"; then
        case "$(caramos_convert_packages "$1" '^base-files$')" in
            *+lmde*) echo lmde; return 0 ;;
            *mint27.*) base=resolute ;;
            *mint[0-9]*) base=noble ;; # or a newer one: the release tells
            *' '1[89].* | *' '2[01].*) base=jammy ;; # or an older one
            *) echo not-mint; return 0 ;;
        esac
        edition=$(caramos_convert_packages "$1" '^mint-info-' | cut -d ' ' -f 1)
        # Each of them has the info file in it, so dpkg lets only one in: the edition that Mint has here.
        edition=${edition#mint-info-}
    else
        if [ ! -e "$1/etc/linuxmint/info" ]; then
            echo not-mint
            return 0
        fi
        base=$(caramos_convert_value "$1/etc/os-release" UBUNTU_CODENAME)
        edition=$(caramos_convert_value "$1/etc/linuxmint/info" EDITION | tr '[:upper:]' '[:lower:]')
    fi
    case "$base" in
        '') echo lmde; return 0 ;;
        bionic | focal | jammy) echo mint-old; return 0 ;;
        resolute) caramos_convert_open_27 "$1" || { echo mint-27; return 0; } ;;
    esac
    case "$base $(caramos_convert_release "$1")" in
        'resolute 27 adrien') ;;
        *' '27*)
            if caramos_convert_open_27 "$1"; then echo mint-new; else echo mint-27; fi
            return 0
            ;;
        'noble 22 wilma' | 'noble 22.0 wilma' | 'noble 22.1 xia' | 'noble 22.2 zara' | 'noble 22.3 zena') ;;
        *) echo mint-new; return 0 ;;
    esac
    case "$edition" in
        cinnamon | xfce) echo "ok $edition" ;;
        mate) echo mate ;;
        *) echo edition ;;
    esac
}

# caramos_convert_renamed ROOT: whether caramos-ota 1.x wrote CaramOS's name into Mint's files. It wrote its own release,
# always the same codename and the first desktop it found, on whatever Linux it was installed, and neither its removal
# nor its purge puts Mint's text back. What this computer is then stands in dpkg's status only: in the version of
# base-files and in which mint-info-<edition> is there. An update of base-files brings back one of the two files.
caramos_convert_renamed() {
    if [ "$(caramos_convert_value "$1/etc/os-release" ID)" = caramos ]; then
        return 0
    fi
    case "$(caramos_convert_value "$1/etc/linuxmint/info" DESCRIPTION)" in
        CaramOS*) return 0 ;;
    esac
    return 1
}

# caramos_convert_value FILE NAME: the value of NAME in a file of NAME=value lines, without its quotes. As in a shell the
# last line counts, but nothing in it is executed. Prints nothing without such a line or file.
caramos_convert_value() {
    sed -n "s/^[[:space:]]*$2[[:space:]]*=[[:space:]]*//p" "$1" 2>/dev/null | sed -n '
        $ {
            s/[[:space:]]*$//
            s/^"\(.*\)"$/\1/
            s/^'\''\(.*\)'\''$/\1/
            p
        }'
}

# caramos_convert_packages ROOT PATTERN: `<name> <version>` of each package whose name matches PATTERN (awk's), from
# dpkg's status file. In any state but removed (only its configuration left) and never installed.
caramos_convert_packages() {
    # RS= reads one stanza at a time, FS one line of it as a field.
    awk -v pattern="$2" -v RS= -F '\n' '
        {
            name = state = version = ""
            for (i = 1; i <= NF; i++) {
                split($i, word, " ")
                if ($i ~ /^Package: /) name = word[2]
                if ($i ~ /^Status: /) state = word[4]
                if ($i ~ /^Version: /) version = word[2]
            }
            if (name ~ pattern && state != "config-files" && state != "not-installed") print name, version
        }' "$1/var/lib/dpkg/status" 2>/dev/null || true
}

# caramos_convert_refusal CODE: print why this computer is not converted and what the person can do, one line in
# Vietnamese and one in English. Returns 1 for a code it does not know.
caramos_convert_refusal() {
    local vi en iso_vi iso_en
    iso_vi='Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới.'
    iso_en='You can download the ISO file at caramos.vietnamlinuxfamily.net and install CaramOS from it.'
    case "$1" in
        arch)
            # Of the system, not of the computer: a 32-bit system runs on many 64-bit processors.
            vi='Hệ điều hành trên máy này không phải bản 64 bit cho chip Intel hoặc AMD, nên không chuyển thẳng sang CaramOS được. Nếu chip của máy đúng là loại đó, bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới.'
            en='The system on this computer is not made for 64-bit Intel or AMD processors, so it cannot be converted to CaramOS. If the processor is one of those, you can download the ISO file at caramos.vietnamlinuxfamily.net and install CaramOS from it.'
            ;;
        caramos)
            vi='Máy này đã là CaramOS rồi, không cần chuyển nữa.'
            en='This computer already runs CaramOS, so there is nothing to convert.'
            ;;
        caramos-ota)
            vi='Máy này đang nhận bản cập nhật của CaramOS rồi, không cần gói này. Bạn mở Trung tâm cập nhật CaramOS để lên bản mới nhất.'
            en='This computer already gets its updates from CaramOS and does not need this package. Open the CaramOS Update Center to get the latest version.'
            ;;
        not-mint)
            vi="Máy này không chạy Linux Mint nên không chuyển thẳng sang CaramOS được. $iso_vi"
            en="This computer does not run Linux Mint, so it cannot be converted to CaramOS. $iso_en"
            ;;
        lmde)
            vi="Máy này chạy LMDE, bản Linux Mint dựa trên Debian, nên không chuyển thẳng sang CaramOS được. $iso_vi"
            en="This computer runs LMDE, the Linux Mint that is based on Debian, and it cannot be converted to CaramOS. $iso_en"
            ;;
        mint-old)
            vi='Máy này đang chạy Linux Mint cũ hơn bản 22. Bạn dùng công cụ nâng cấp của Mint để lên bản 22, rồi mở lại gói này.'
            en='This computer runs a Linux Mint older than version 22. Upgrade it to Linux Mint 22 with the upgrade tool of Mint, then open this package again.'
            ;;
        mint-27)
            vi='Máy này đang chạy Linux Mint 27. CaramOS 2.0 sẽ hỗ trợ bản này, còn CaramOS 1.7 chỉ chuyển được máy Mint 22.'
            en='This computer runs Linux Mint 27. CaramOS 2.0 will support it, while CaramOS 1.7 can only convert Linux Mint 22.'
            ;;
        mint-new)
            vi='Gói này chỉ chuyển được Linux Mint 22, 22.1, 22.2 và 22.3, còn máy này đang chạy bản khác. Bạn xem ở caramos.vietnamlinuxfamily.net đã có gói mới hơn chưa.'
            en='This package can convert Linux Mint 22, 22.1, 22.2 and 22.3, and this computer runs another release. Look for a newer package at caramos.vietnamlinuxfamily.net.'
            if [ "$CARAMOS_CONVERT_MINT_27" = open ]; then
                vi='Gói này chỉ chuyển được Linux Mint 22, 22.1, 22.2, 22.3 và 27, còn máy này đang chạy bản khác. Bạn xem ở caramos.vietnamlinuxfamily.net đã có gói mới hơn chưa.'
                en='This package can convert Linux Mint 22, 22.1, 22.2, 22.3 and 27, and this computer runs another release. Look for a newer package at caramos.vietnamlinuxfamily.net.'
            fi
            ;;
        mate)
            vi="Máy này chạy Linux Mint bản MATE, còn CaramOS chỉ có bản Cinnamon và Xfce. $iso_vi"
            en="This computer runs the MATE edition of Linux Mint, and CaramOS only comes with Cinnamon or Xfce. $iso_en"
            ;;
        edition)
            vi="CaramOS chỉ chuyển được Linux Mint bản Cinnamon và Xfce, còn máy này là bản khác. $iso_vi"
            en="CaramOS can only convert the Cinnamon and Xfce editions of Linux Mint, and this computer runs another one. $iso_en"
            ;;
        *) return 1 ;;
    esac
    printf '%s\n%s\n' "$vi" "$en"
}
