# Which computer CaramOS converts, and what the others are told (design 4.6), in POSIX sh. The preinst has a copy of this
# file in it, put there at build time, because it runs before the package is unpacked; the engine reads
# /usr/lib/caramos-convert/support.sh. So there is one table and one text for each answer.

# caramos_convert_support ROOT ARCH: print one line, `<code> <edition>`, and return 0 when the computer whose files are
# below ROOT ("" for this one) and whose packages are for ARCH can be converted. The code is ok then, and the edition
# cinnamon or xfce. For every other computer it returns 1, and the line is a code of caramos_convert_refusal and `-`.
#
# It reads /etc/linuxmint/info, /etc/os-release and dpkg's status file, and executes none of them. The first answer that
# fits counts:
#   ok           a conversion was cut here (its journal exists): it may always go on, whatever the computer looks like in
#                the middle. Without a known edition in the info file the line is `ok -`; the journal has the edition
#   arch         not amd64
#   caramos      a CaramOS desktop from packages, whole or half installed
#   caramos-ota  caramos-ota alone: a CaramOS 1.x computer, or a Mint one with install-caramos-ota.sh
#   not-mint     no info file
#   lmde         Linux Mint without an Ubuntu below it. Its info file says Cinnamon, so nothing else tells
#   mint-old, mint-27, mint-new
#                another release than those of the table in caramos_convert_code
#   mate, edition
#                another edition than Cinnamon and Xfce
caramos_convert_support() {
    local edition code
    edition=$(caramos_convert_value "$1/etc/linuxmint/info" EDITION | tr '[:upper:]' '[:lower:]')
    case "$edition" in
        cinnamon | xfce | mate) ;;
        *) edition=- ;;
    esac
    code=$(caramos_convert_code "$1" "$2" "$edition")
    if [ "$code" = ok ]; then
        case "$edition" in
            mate) edition=- ;;
        esac
        printf 'ok %s\n' "$edition"
        return 0
    fi
    printf '%s -\n' "$code"
    return 1
}

# caramos_convert_code ROOT ARCH EDITION: the code of caramos_convert_support.
caramos_convert_code() {
    local ours base release codename
    if [ -e "$1/var/lib/caramos/converting" ]; then
        echo ok
        return 0
    fi
    if [ "$2" != amd64 ]; then
        echo arch
        return 0
    fi
    ours=$(caramos_convert_ours "$1/var/lib/dpkg/status")
    if [ -n "$ours" ]; then
        echo "$ours"
        return 0
    fi
    if [ ! -e "$1/etc/linuxmint/info" ]; then
        echo not-mint
        return 0
    fi
    base=$(caramos_convert_value "$1/etc/os-release" UBUNTU_CODENAME)
    release=$(caramos_convert_value "$1/etc/linuxmint/info" RELEASE)
    codename=$(caramos_convert_value "$1/etc/linuxmint/info" CODENAME)
    case "$base" in
        '') echo lmde; return 0 ;;
        focal | jammy) echo mint-old; return 0 ;;
        resolute) echo mint-27; return 0 ;;
    esac
    case "$release" in
        27*) echo mint-27; return 0 ;;
    esac
    case "$base $release $codename" in
        'noble 22 wilma' | 'noble 22.0 wilma' | 'noble 22.1 xia' | 'noble 22.2 zara' | 'noble 22.3 zena') ;;
        *) echo mint-new; return 0 ;;
    esac
    case "$3" in
        cinnamon | xfce) echo ok ;;
        mate) echo mate ;;
        *) echo edition ;;
    esac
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

# caramos_convert_ours STATUS: caramos or caramos-ota when dpkg's status file has such a package in any state but removed
# (only its configuration left) or never installed.
caramos_convert_ours() {
    awk '
        /^Package: / { name = $2 }
        /^Status: / && $4 != "config-files" && $4 != "not-installed" {
            if (name == "caramos-settings-common" || name ~ /^caramos-desktop-/) desktop = 1
            if (name == "caramos-ota") ota = 1
        }
        END {
            if (desktop) print "caramos"
            else if (ota) print "caramos-ota"
        }' "$1" 2>/dev/null || true
}

# caramos_convert_refusal CODE: print why this computer is not converted and what the person can do, one line in
# Vietnamese and one in English. Returns 1 for a code it does not know.
caramos_convert_refusal() {
    local vi en iso_vi iso_en
    iso_vi='Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới.'
    iso_en='You can download the ISO file at caramos.vietnamlinuxfamily.net and install CaramOS from it.'
    case "$1" in
        arch)
            vi='CaramOS chỉ chạy trên máy 64 bit dùng chip Intel hoặc AMD, máy này thì không phải. Bạn cứ dùng tiếp hệ điều hành đang có trên máy.'
            en='CaramOS only runs on 64-bit Intel and AMD computers, and this is not one of them. You can keep using the system that is on it.'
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
