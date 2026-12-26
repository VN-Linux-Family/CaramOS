#!/bin/bash
# CaramOS trong ảnh ISO là các gói .deb: dựng gói, cho apt trong ảnh thấy chúng, gỡ ứng dụng của Mint mà CaramOS không
# dùng, cài gói, rồi dọn những gì chỉ lúc dựng mới cần (docs/caramos-1.7-packages/design.md, mục 4.7).
#
# step_customize (customize.sh) gọi các hàm ở đây. Mọi hàm đều tự kiểm tra lỗi từng lệnh: `set -e` không có tác dụng khi
# hàm được gọi trong if hay trước ||.

# Những gì chỉ lúc dựng mới có trong ảnh. iso_image.py check-root báo lỗi khi còn sót.
BUILD_REPO=/tmp/caramos-local
BUILD_SOURCE=/etc/apt/sources.list.d/zz-caramos-local.list
BUILD_PIN=/etc/apt/preferences.d/zz-caramos-local.pref
BUILD_RETRIES=/etc/apt/apt.conf.d/99caramos-build-retries
# Có chữ caramos-local trong tên, nên check-root cũng báo khi tệp này còn sót trong ảnh.
BUILD_TEST_PPA=/etc/apt/sources.list.d/zz-caramos-local-test-ppa.list

# Ứng dụng có sẵn trên ISO Mint mà CaramOS không có; App Center cài lại được khi người dùng cần.
MINT_APPS=('libreoffice*' thunderbird hexchat drawing hypnotix rhythmbox)
# Mint 27 thêm sysstat: nó ghi số liệu của máy vào đĩa mỗi 10 phút để người quản trị xem lại, không chương trình nào của máy đọc.
# CaramOS 1.x không có.
MINT_APPS+=(sysstat)

# Các gói Mint đã có sẵn mà bản trong ISO Mint cũ hơn kho của Ubuntu (firefox: kho của Mint). Không gói nào của CaramOS đòi
# bản mới, nên không ghi tên ra đây thì ISO mang chứng chỉ gốc của năm 2024 và curl thiếu bản vá bảo mật, tới khi người dùng
# cập nhật hệ thống lần đầu. Thiếu tên nào thì `iso_image.py changes` báo, vì gói đó có phiên bản thấp hơn ISO trước; riêng
# firefox thì chỉ test_image_files.py báo, vì ISO 1.6.0 cũng mang bản cũ của Mint. Tám gói tiếng khác của Firefox trong ISO
# Mint (de, en, es, fr, it, nl, pt, ru) tự lên cùng firefox, vì apt nâng mọi gói của cùng một gói nguồn.
NEWER_THAN_MINT=(ca-certificates curl wget xz-utils liblzma5 file unzip fontconfig power-profiles-daemon firefox)

# Trình cài đặt tải gói tiếng Việt của Firefox từ kho Mint, và Firefox chỉ nhận gói cùng số phiên bản chính với mình (gói 162.0
# cho 162.*). Firefox trong ISO Mint cũ hơn, nên máy cài mới có Firefox tiếng Anh tới lần cập nhật hệ thống đầu tiên. Cả hai
# vào ảnh cùng một lúc: Firefox nói tiếng Việt từ lần mở đầu, ở phiên dùng thử tiếng Việt cũng vậy.
FIREFOX_VIETNAMESE=firefox-locale-vi
# Mint 27 có fastfetch của Ubuntu, không biết CaramOS; Mint 22.3 không có, nên các gói của CaramOS tự kéo bản trên PPA về.
[ "${UBUNTU_SERIES:-noble}" = noble ] || NEWER_THAN_MINT+=(fastfetch)

# chroot_apt <apt-get|apt-mark|dpkg> <tham số…>: đường duy nhất để đổi gói trong ảnh.
#
# Không ai ngồi trả lời: câu hỏi của debconf nhận giá trị mặc định, còn câu hỏi của dpkg về một tệp cấu hình gặp stdin đã hết
# nên dpkg dừng. Đừng thêm --force-conf*: lúc dựng ISO, câu hỏi đó luôn là lỗi của một gói hay của overlay.
# HOME là của root trong ảnh: `sudo -E` giữ HOME của người dựng, và đường dẫn đó đã từng nằm lại trong ảnh.
chroot_apt() {
    local tool="$1"
    shift
    [ "$tool" != apt-get ] || set -- -o DPkg::Lock::Timeout="${APT_LOCK_TIMEOUT:-600}" "$@"
    chroot "$WORK_DIR/squashfs" /usr/bin/env HOME=/root DEBIAN_FRONTEND=noninteractive "$tool" "$@" </dev/null
}

# Tên các gói đang được cài trong ảnh, mỗi dòng một tên.
installed_packages() {
    dpkg-query --admindir="$WORK_DIR/squashfs/var/lib/dpkg" -W -f '${db:Status-Status} ${Package}\n' |
        sed -n 's/^installed //p'
}

# image_files_of <gói> <tệp…>: chép vào ảnh vài tệp nằm trong .deb vừa dựng của gói đó.
image_files_of() (
    set -o pipefail
    umask 022
    package="$1"
    shift
    dpkg-deb --fsys-tarfile "$WORK_DIR/debs/${package}"_*.deb | tar -x -C "$WORK_DIR/squashfs" -p "${@/#/./}"
)

# Kho vừa dựng, kho PPA của CaramOS và kho Lotus vào ảnh trước khi có gói nào của CaramOS. Bốn tệp của hai kho sau lấy từ
# chính các .deb sẽ sở hữu chúng, dựng cho đúng bản Ubuntu của ảnh: nội dung giống hệt thì dpkg nhận luôn mà không hỏi.
# CARAMOS_NO_PPA=1: PPA chưa có gói nào cho bản Ubuntu của ảnh (resolute trước lần tải lên đầu tiên), Launchpad trả 404 và
# `apt-get update --error-on=any` dừng bản dựng. apt lúc dựng khi đó không đọc PPA; tệp nguồn vẫn vào ảnh cùng caramos-ota.
# CARAMOS_BUILD_PPA=test: chỉ trong lúc dựng, apt đọc PPA thử thay cho PPA chính. ISO 2.x được dựng trước khi gắn tag, còn PPA
# chính chỉ nhận gói sau tag, nên lúc đó nó chưa có các gói lẻ của bản này. PPA thử thì có: đó là bản đã thử, và
# tools/release/home_iso.py so số của từng gói với commit. Máy cài từ ISO vẫn đọc PPA mà caramos-ota ghi.
add_apt_sources() {
    local root="$WORK_DIR/squashfs" repo_tool="$SCRIPT_DIR/tools/build/local_repo.py"

    rm -rf "${root:?}$BUILD_REPO" && mkdir -p "$root$BUILD_REPO" "$root/etc/apt/preferences.d" &&
        cp "$WORK_DIR/debs"/* "$root$BUILD_REPO/" && chmod -R a+rX "$root$BUILD_REPO" &&
        case "${CARAMOS_NO_PPA:-}/${CARAMOS_BUILD_PPA:-}" in
            1/*) ;;
            /test) image_files_of caramos-ota usr/share/keyrings/caramos-archive-keyring.gpg &&
                printf 'deb [signed-by=%s] %s %s main\n' /usr/share/keyrings/caramos-archive-keyring.gpg \
                    https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu "$UBUNTU_SERIES" \
                    > "$root$BUILD_TEST_PPA" && chmod 644 "$root$BUILD_TEST_PPA" ;;
            *) image_files_of caramos-ota etc/apt/sources.list.d/caramos-ppa.sources \
                usr/share/keyrings/caramos-archive-keyring.gpg ;;
        esac &&
        image_files_of caramos-settings-common etc/apt/sources.list.d/fcitx5-lotus.list \
            etc/apt/keyrings/fcitx5-lotus.gpg &&
        python3 -I -B "$repo_tool" sources "$BUILD_REPO" > "$root$BUILD_SOURCE" &&
        python3 -I -B "$repo_tool" pin > "$root$BUILD_PIN" && chmod 644 "$root$BUILD_SOURCE" "$root$BUILD_PIN" ||
        error "Không đặt được các kho apt vào ảnh"
    chroot_apt apt-get update --error-on=any ||
        error "apt trong ảnh không đọc được một kho gói, xem lỗi ở trên. Kiểm tra mạng rồi chạy lại."
}

remove_build_sources() {
    local root="$WORK_DIR/squashfs"
    rm -rf "${root:?}$BUILD_REPO" "$root$BUILD_SOURCE" "$root$BUILD_PIN" "$root$BUILD_RETRIES" "$root$BUILD_TEST_PPA" \
        "$root"/var/lib/apt/lists/*caramos-local* "$root"/var/lib/apt/lists/*_caram-os-test_* || error "Không dọn được kho gói tạm trong ảnh"
}

remove_mint_apps() {
    local installed name pattern
    local -a names=()
    installed="$(installed_packages)" && [ -n "$installed" ] || error "Không đọc được danh sách gói của ảnh"
    while read -r name; do
        for pattern in "${MINT_APPS[@]}"; do
            # shellcheck disable=SC2053 # $pattern là mẫu, không phải chuỗi
            [[ "$name" != $pattern ]] || names+=("$name")
        done
    done <<<"$installed"
    if [ "${#names[@]}" -gt 0 ]; then
        info "  → Gỡ ${#names[@]} gói của Mint mà CaramOS không dùng..."
        chroot_apt apt-get purge -y "${names[@]}" || error "Không gỡ được ứng dụng của Mint"
    fi
    chroot_apt apt-get autoremove -y || error "apt-get autoremove lỗi"
}

# Gói của kho vừa dựng luôn được cài lại, kể cả khi ảnh đã có đúng phiên bản đó: bản thử giữ nguyên số ~test0 dù nội dung
# gói đã đổi, và người vừa sửa gói rồi chạy make quick phải thấy nội dung mới.
install_local() {
    chroot_apt apt-get install -y --no-install-recommends --reinstall --allow-downgrades "$@"
}

# Những gói của kho vừa dựng không có tên trong lệnh cài đầu tiên: plugin thanh tác vụ và các gói dựng sẵn khác của bản Xfce.
other_local_packages() {
    local deb name
    for deb in "$WORK_DIR/debs"/*.deb; do
        name="$(dpkg-deb -f "$deb" Package)" || return
        case "$name" in
            caramos-desktop-*|caramos-settings-*|caramos-branding|caramos-artwork|caramos-ota|caramos-app-center) ;;
            *-dev|gir1.2-*) ;;  # xfce4-panel dựng ra cả hai gói cho người lập trình: máy không cần
            *) printf '%s\n' "$name" ;;
        esac
    done
}

# apt chỉ cài gói bắt buộc; gói mà các gói của CaramOS khuyên dùng thì cài theo tên. Một gói vừa cài có thể khuyên dùng thêm
# gói khác, nên hỏi lại tới khi không còn tên nào.
install_recommended() {
    local names round
    for round in 1 2 3 4; do
        names="$(python3 -I -B "$SCRIPT_DIR/tools/build/iso_image.py" recommended "$WORK_DIR/squashfs")" ||
            error "Không đọc được các gói mà CaramOS khuyên dùng (tools/build/iso_image.py)"
        [ -n "$names" ] || return 0
        [ "$round" -lt 4 ] || break
        info "  → Cài các gói CaramOS khuyên dùng: ${names//$'\n'/ }"
        # shellcheck disable=SC2086 # mỗi dòng một tên gói
        chroot_apt apt-get install -y --no-install-recommends $names ||
            error "Không cài được các gói CaramOS khuyên dùng: ${names//$'\n'/ }"
    done
    error "Cài ba lần mà ảnh vẫn thiếu các gói CaramOS khuyên dùng: ${names//$'\n'/ }"
}

# Mint 27 đổi trình cài đặt sang live-installer (chưa cài được cạnh Windows). CaramOS 2.x giữ Ubiquity, có trong kho của Mint 27
# và chạy được nhờ hook 0250. Ubiquity tự gỡ những gói có tên trong filesystem.manifest-remove khi cài xong; tệp của Mint 27
# không có tên nó. Tệp đó lại có tên vài gói mà CaramOS cần trên máy đã cài (fdisk): chúng ra khỏi danh sách gỡ.
step_installer() {
    local remove="$WORK_DIR/custom/casper/filesystem.manifest-remove" names
    [ "${UBUNTU_SERIES:-noble}" != noble ] || return 0
    info "  → Đổi trình cài đặt sang Ubiquity..."
    chroot_apt apt-get install -y ubiquity ubiquity-frontend-gtk ubiquity-slideshow-mint &&
        chroot_apt apt-get purge -y live-installer || error "Không cài được Ubiquity vào ảnh"
    names="$(python3 -I -B "$SCRIPT_DIR/tools/build/iso_image.py" removes "$WORK_DIR/squashfs" --manifest-remove "$remove")" ||
        error "Không đọc được $remove"
    chmod u+w "$remove" &&
        printf '%s\n' "$names" ubiquity ubiquity-casper ubiquity-frontend-gtk ubiquity-slideshow-mint ubiquity-ubuntu-artwork |
            sort -u > "$remove" || error "Không ghi được $remove"
}

# ISO Mint có gói ngôn ngữ của tám thứ tiếng, không có tiếng Việt. Trình cài đặt tải gói đó từ mạng, nên cài lúc không có mạng thì nhiều
# chỗ trên máy mới là tiếng Anh, phiên chạy thử cũng vậy. hunspell-vi là từ điển kiểm tra chính tả, có mạng thì trình cài đặt cũng tải.
# Mấy gói này (kéo theo hai gói -base) chỉ thêm khoảng 2 MB.
step_language_packs() {
    [ "${UBUNTU_SERIES:-noble}" != noble ] || return 0
    chroot_apt apt-get install -y --no-install-recommends language-pack-vi language-pack-gnome-vi hunspell-vi ||
        error "Không cài được gói ngôn ngữ tiếng Việt vào ảnh"
}

# Nhân Linux của Mint 27 là 7.0. CaramOS 2.x dùng nhân mới hơn trong kho của Ubuntu; tên danh sách gói của nó ghi ở một chỗ
# duy nhất, caramos_ota/series.py, để máy đã cài cập nhật đúng nhân mà ISO mang theo. Nhân cũ ra khỏi ảnh: còn hai nhân thì
# ISO nặng thêm và phiên chạy thử có thể nhận nhầm initrd. Mint 22.3 giữ nguyên nhân của nó.
step_kernel() {
    local kernel release name old=""
    [ "${UBUNTU_SERIES:-noble}" != noble ] || return 0
    kernel="$(PYTHONPATH="$SCRIPT_DIR/packages/caramos-ota/usr/lib/python3/dist-packages" python3 -s -B -c \
        'import sys; from caramos_ota import series; print(series.BY_UBUNTU[sys.argv[1]].kernel)' "$UBUNTU_SERIES")" &&
        [ -n "$kernel" ] || error "Không đọc được tên nhân Linux trong caramos_ota/series.py"
    info "  → Đổi nhân Linux sang linux-$kernel..."
    chroot_apt apt-get install -y --no-install-recommends "linux-$kernel" || error "Không cài được linux-$kernel vào ảnh"
    release="$(dpkg-query --admindir="$WORK_DIR/squashfs/var/lib/dpkg" -W -f '${Depends}' "linux-image-$kernel" |
        grep -oE 'linux-image-[0-9][^ ,]*' | head -1)" && release="${release#linux-image-}" && [ -n "$release" ] ||
        error "Không đọc được phiên bản nhân của linux-image-$kernel"
    for name in $(installed_packages); do
        case "$name" in
            "linux-$kernel"|"linux-image-$kernel"|"linux-headers-$kernel") ;;
            linux-generic*|linux-image-generic*|linux-headers-generic*) old+=" $name" ;;
            linux-*-"${release%-generic}"|linux-*-"$release") ;;
            linux-*-[0-9]*.[0-9]*.[0-9]*-[0-9]*) old+=" $name" ;;
        esac
    done
    # shellcheck disable=SC2086 # tên các gói, cách nhau một dấu cách
    [ -z "$old" ] || chroot_apt apt-get purge -y $old || error "Không gỡ được nhân cũ của Mint:$old"
    ok "Nhân của ảnh: $release"
}

step_install_packages() {
    local edition="$MINT_EDITION" others before manual
    local -a ours=("caramos-desktop-$edition" "caramos-settings-$edition" caramos-settings-common caramos-branding
        caramos-artwork caramos-ota caramos-app-center)

    info "  → Dựng các gói của CaramOS..."
    rm -rf "$WORK_DIR/debs" || error "Không xóa được $WORK_DIR/debs"
    build_local_debs "$edition" "$WORK_DIR/debs" || error "Chưa dựng được các gói của CaramOS, xem lỗi ở trên."

    add_apt_sources
    before="$(installed_packages)" || error "Không đọc được danh sách gói của ảnh"
    remove_mint_apps

    info "  → Cài CaramOS..."
    install_local "${ours[@]}" || error "Không cài được các gói của CaramOS, xem lỗi của apt ở trên."
    chroot_apt apt-get install -y --no-install-recommends --only-upgrade "${NEWER_THAN_MINT[@]}" ||
        error "Không nâng cấp được các gói cũ của ISO Mint"
    chroot_apt apt-get install -y --no-install-recommends "$FIREFOX_VIETNAMESE" ||
        error "Không cài được gói tiếng Việt của Firefox"
    if [ "$edition" = xfce ]; then
        # Các gói này có sẵn trong ISO Mint, bản của Ubuntu: apt không tự đổi sang bản vá của PPA CaramOS (menu
        # "New ▸ Folder" của màn hình nền, biểu tượng khay kiểu cũ của thanh tác vụ; với Mint 27 thêm ô tỷ lệ của trang
        # Hiển thị và ảnh chụp không mất khỏi bảng nhớ tạm, và Quản lý tác vụ tiếng Việt).
        others="$(other_local_packages)" || error "Không đọc được các gói trong $WORK_DIR/debs"
        [ "${UBUNTU_SERIES:-noble}" = noble ] || others+=$'\n'"xfce4-settings"$'\n'"xfce4-helpers"$'\n'"xfce4-taskmanager"
        others="$(printf '%s\n' xfdesktop4 xfdesktop4-data xfce4-panel libxfce4panel-2.0-4 "$others" | sed '/^$/d' | sort -u)"
        # shellcheck disable=SC2086 # mỗi dòng một tên gói
        install_local $others || error "Không cài được các gói của bản Xfce: ${others//$'\n'/ }"
    fi
    install_recommended

    # Gói cài theo tên thì apt không tự gỡ. Gỡ Lotus thì Fcitx không mất theo (H-1273). Gỡ một ứng dụng của Mint thì apt gỡ
    # luôn mint-meta-<bản> và metapackage của CaramOS: những gì metapackage này cần, như bộ gõ, phải còn sau `apt autoremove`.
    manual="$(python3 -I -B "$SCRIPT_DIR/tools/build/iso_image.py" manual "$WORK_DIR/squashfs" --edition "$edition")" ||
        error "Không đọc được các gói mà caramos-desktop-$edition cần"
    # shellcheck disable=SC2086 # mỗi dòng một tên gói
    chroot_apt apt-mark manual "${ours[@]}" $manual && chroot_apt apt-mark auto caramos-artwork ||
        error "apt-mark lỗi"

    # Work tree đã có CaramOS từ lần dựng trước: gói mà bản cũ cần còn bản mới không cần thì gỡ, vì work tree mới không có nó.
    if [[ $'\n'"$before"$'\n' == *$'\ncaramos-ota\n'* ]]; then
        chroot_apt apt-get autoremove -y || error "apt-get autoremove lỗi"
    fi
    ok "Đã cài các gói của CaramOS."
}

# Những gì gói để lại cho lúc máy khởi động, vì trong chroot không có D-Bus: ảnh phải có sẵn. Schema và font thì trigger của
# dpkg đã lo.
step_image_finish() {
    local root="$WORK_DIR/squashfs"
    info "  → Hoàn tất ảnh..."
    chroot "$root" dconf compile /etc/dconf/db/local /etc/dconf/db/local.d &&
        rm -f "$root/var/lib/caramos-ota/dconf-update-pending" ||
        error "Không dựng được cơ sở dữ liệu dconf của ảnh"
    # hicolor nhận thêm icon của trình cài đặt từ overlay, không qua dpkg.
    chroot "$root" gtk-update-icon-cache -f /usr/share/icons/hicolor || error "Không dựng được icon cache của hicolor"
}

# Phiên bản CaramOS mà gói caramos-ota của repo này mang theo.
packaged_product_version() {
    sed -n 's/^PRODUCT_VERSION = "\([^"]*\)"$/\1/p' \
        "$SCRIPT_DIR/packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_metadata.py"
}

# Một dòng `FAIL <mục>: <điều sai>` cho mỗi lỗi của ảnh.
check_image() {
    local version
    version="$(packaged_product_version)" && [ -n "$version" ] ||
        error "Không đọc được PRODUCT_VERSION trong release_metadata.py của caramos-ota"
    python3 -I -B "$SCRIPT_DIR/tools/build/iso_image.py" check-root "$WORK_DIR/squashfs" --edition "$MINT_EDITION" \
        --version "$version" --manifest-remove "$WORK_DIR/custom/casper/filesystem.manifest-remove" ||
        error "Ảnh chưa đúng là CaramOS $version, xem các dòng FAIL ở trên. Sửa đúng chỗ các dòng đó nêu rồi chạy lại make quick. Nếu lỗi do lần chạy trước để lại trong $WORK_DIR, chạy make clean-work trước."
}
