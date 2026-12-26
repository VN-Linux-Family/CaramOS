#!/bin/bash
# Hàm tiện ích dùng chung

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

HAS_GUM=false
command -v gum &>/dev/null && HAS_GUM=true

APT_LOCK_TIMEOUT="${APT_LOCK_TIMEOUT:-600}"
APT_GET=(apt-get -o DPkg::Lock::Timeout="${APT_LOCK_TIMEOUT}")

preseed_noninteractive_packages() {
    export DEBIAN_FRONTEND=noninteractive
    echo "ttf-mscorefonts-installer msttcorefonts/accepted-mscorefonts-eula select true" | debconf-set-selections 2>/dev/null || true
    echo "ttf-mscorefonts-installer msttcorefonts/present-mscorefonts-eula note" | debconf-set-selections 2>/dev/null || true
}
info()  {
    if $HAS_GUM; then
        gum log --level info "$1"
    else
        echo -e "${CYAN}[CaramOS]${NC} $1"
    fi
}

ok() {
    if $HAS_GUM; then
        gum log --level info "✅ $1"
    else
        echo -e "${GREEN}[  OK  ]${NC} $1"
    fi
}

warn() {
    if $HAS_GUM; then
        gum log --level warn "$1"
    else
        echo -e "${YELLOW}[ WARN ]${NC} $1"
    fi
}

error() {
    if $HAS_GUM; then
        gum log --level error "$1"
    else
        echo -e "${RED}[ERROR ]${NC} $1"
    fi
    exit 1
}

# --- Spinner: chạy lệnh với animation chờ ---
run_step() {
    local title="$1"
    shift
    if $HAS_GUM; then
        gum spin --spinner dot --title "$title" -- "$@"
    else
        info "$title"
        "$@"
    fi
}

# --- Header đẹp ---
print_header() {
    if $HAS_GUM; then
        gum style \
            --border rounded --border-foreground 212 \
            --padding "1 3" --margin "1 0" --bold \
            "🍬 CaramOS ${CARAMOS_VERSION}" \
            "" \
            "Input:  ${MINT_ISO}"
    else
        echo ""
        echo "============================================"
        echo -e "  ${CYAN}CaramOS ${CARAMOS_VERSION}${NC} — Build từ Linux Mint"
        echo "============================================"
        echo "  Input:  $MINT_ISO"
        echo ""
    fi
}

# --- Kết quả ---
print_result() {
    local size
    size=$(du -h "$OUTPUT_ISO" | cut -f1)
    if $HAS_GUM; then
        gum style \
            --border double --border-foreground 82 \
            --padding "1 3" --margin "1 0" --bold \
            "✅ Build thành công!" \
            "" \
            "ISO:   ${OUTPUT_ISO}" \
            "Size:  ${size}" \
            "" \
            "Ghi USB:" \
            "  sudo dd if=${OUTPUT_ISO} of=/dev/sdX bs=4M status=progress" \
            "" \
            "Test VM:" \
            "  qemu-system-x86_64 -m 4G -cdrom ${OUTPUT_ISO} -boot d -enable-kvm"
    else
        echo ""
        echo "============================================"
        echo -e "  ${GREEN}✅ Build thành công!${NC}"
        echo ""
        echo "  ISO:  $OUTPUT_ISO"
        echo "  Size: $size"
        echo ""
        echo "  Ghi USB:"
        echo "    sudo dd if=$OUTPUT_ISO of=/dev/sdX bs=4M status=progress"
        echo ""
        echo "  Test VM:"
        echo "    qemu-system-x86_64 -m 4G -cdrom $OUTPUT_ISO -boot d -enable-kvm"
        echo "============================================"
    fi
}

# --- Checks ---
check_root() {
    if [ "$(id -u)" -ne 0 ]; then
        error "Cần chạy với sudo: sudo ./build.sh"
    fi
}

install_deps() {
    local DEPS="squashfs-tools xorriso rsync wget curl isolinux build-essential debhelper dpkg-dev fakeroot gettext patch strace python3 python3-gi python3-pil python3-yaml"
    local MISSING=""
    for cmd in unsquashfs mksquashfs xorriso rsync wget curl dpkg-buildpackage dpkg-scanpackages dh msgfmt patch strace python3; do
        command -v "$cmd" &>/dev/null || MISSING="yes"
    done
    # Test của App Center, chạy khi dựng gói, cần hai module này.
    python3 -c 'import gi, yaml' 2>/dev/null || MISSING="yes"
    # Gói isolinux không có lệnh nào, chỉ nhận ra qua tệp mà repack.sh cần.
    [ -f "$ISOHYBRID_MBR" ] || MISSING="yes"
    if [ -n "$MISSING" ]; then
        preseed_noninteractive_packages
        info "Cài công cụ build..."
        { "${APT_GET[@]}" update -qq && "${APT_GET[@]}" install -y $DEPS; } ||
            error "Máy còn thiếu công cụ build mà apt không cài được. Kiểm tra mạng, rồi chạy lại hoặc tự cài: sudo apt install $DEPS"
        ok "Đã cài xong công cụ."
    fi
}

install_gum() {
    # Skip trong CI hoặc không có terminal
    if [ -n "$CI" ] || [ ! -t 1 ]; then
        return 0
    fi
    if ! command -v gum &>/dev/null; then
        info "Cài gum (UI đẹp cho terminal)..."
        mkdir -p /etc/apt/keyrings
        curl -fsSL https://repo.charm.sh/apt/gpg.key | gpg --dearmor -o /etc/apt/keyrings/charm.gpg
        echo "deb [signed-by=/etc/apt/keyrings/charm.gpg] https://repo.charm.sh/apt/ * *" \
            > /etc/apt/sources.list.d/charm.list
        "${APT_GET[@]}" update -qq
        "${APT_GET[@]}" install -y gum
        HAS_GUM=true
        ok "Đã cài gum."
    fi
}

# Đúng khi tệp $1 là ISO gốc của Mint (MINT_ISO_SHA256 trong config.sh), hoặc khi người chạy nhận một ISO khác. ISO_SHA256
# giữ giá trị vừa tính, cho wrong_iso, cho cache (extract.sh) và cho check_work_tree.
is_mint_iso() {
    info "Kiểm tra SHA-256 của $1..."
    ISO_SHA256=$(sha256sum < "$1" | cut -d' ' -f1)
    if [ "${CARAMOS_ISO_ANY:-}" = 1 ] && [ -n "$ISO_SHA256" ]; then
        warn "CARAMOS_ISO_ANY=1: nhận $1 mà không so với ISO gốc của Mint. SHA-256 của tệp: $ISO_SHA256."
        return 0
    fi
    [ -n "$MINT_ISO_SHA256" ] && [ "$ISO_SHA256" = "$MINT_ISO_SHA256" ]
}

# Dừng vì tệp $1 không phải ISO gốc của Mint; $2 là việc nên làm tiếp.
wrong_iso() {
    error "$1 không phải ISO gốc của Linux Mint ${MINT_VERSION} ${MINT_EDITION}. SHA-256 của tệp: ${ISO_SHA256}. SHA-256 đúng: ${MINT_ISO_SHA256:-chưa có trong scripts/config.sh}. $2"
}

# Tải ISO của Mint về $MINT_ISO_NAME.part, đúng SHA-256 rồi mới đổi tên. Lần tải bị ngắt giữa chừng để lại tệp .part, lần
# build sau tải tiếp từ đó; tệp mang tên $MINT_ISO_NAME luôn là ISO hoàn chỉnh hoặc tệp người dùng tự đặt vào.
download_mint_iso() {
    local part="$MINT_ISO_NAME.part" wrong=0 try
    if [ -z "$MINT_ISO_SHA256" ] && [ "${CARAMOS_ISO_ANY:-}" != 1 ]; then
        error "Chưa tải ISO: scripts/config.sh chưa có MINT_ISO_SHA256 cho Linux Mint ${MINT_VERSION} ${MINT_EDITION}, nên tải về cũng không kiểm tra được. Lấy giá trị này trong sha256sum.txt của Mint."
    fi
    info "Tải Linux Mint ${MINT_VERSION} ${MINT_EDITION} (~3 GB)..."
    # Up to 5 tries, resuming (-c): one "Unable to establish SSL connection" from the mirror failed the 1.4.0
    # release build of the Xfce edition, whose ISO was not in GitHub's cache yet.
    for try in 1 2 3 4 5; do
        if wget --progress=bar:force -c "$MINT_MIRROR" -O "$part"; then
            is_mint_iso "$part" && break
            # Xóa trước khi thử lại, nếu không wget -c sẽ tải nối vào tệp sai. Lần sai đầu có thể do phần dở của một tệp
            # khác; tải lại từ đầu mà vẫn sai thì mirror đang có tệp khác, tải thêm nữa cũng vậy.
            rm -f "$part"
            wrong=$((wrong + 1))
            if [ "$wrong" = 2 ] || [ "$try" = 5 ]; then
                wrong_iso "Tệp tải từ $MINT_MIRROR" "Đã xóa tệp này. Hãy tải ISO từ nơi khác rồi chạy: sudo ./build.sh /đường/dẫn/tới.iso"
            fi
            warn "Tệp vừa tải có SHA-256 sai ($ISO_SHA256), đã xóa. Tải lại từ đầu..."
        else
            [ "$try" = 5 ] && error "Không tải được $MINT_ISO_NAME sau 5 lần thử"
            warn "Tải $MINT_ISO_NAME lỗi (lần $try), thử lại sau 20 giây..."
            sleep 20
        fi
    done
    mv "$part" "$MINT_ISO_NAME"
}

resolve_iso() {
    if [ -n "$1" ] && [ -f "$1" ]; then
        MINT_ISO="$1"
        info "Dùng ISO: $MINT_ISO"
    elif [ -f "$MINT_ISO_NAME" ]; then
        MINT_ISO="$MINT_ISO_NAME"
        info "Tìm thấy ISO: $MINT_ISO"
    else
        download_mint_iso
        MINT_ISO="$MINT_ISO_NAME"
        ok "Tải xong: $MINT_ISO"
        return 0
    fi
    # Tệp của người dùng: sai thì dừng, không bao giờ xóa.
    is_mint_iso "$MINT_ISO" ||
        wrong_iso "$MINT_ISO" "Tệp vẫn được giữ nguyên. Hãy tải lại ISO, hoặc xóa tệp này để script tự tải. Nếu muốn thử một bản Mint khác: sudo CARAMOS_ISO_ANY=1 ./build.sh /đường/dẫn/tới.iso"
}

# Dừng khi work tree chưa làm xong, là của phiên bản khác hoặc lấy từ một ISO khác. Mọi lệnh dùng lại work tree đi qua đây
# trước khi sửa gì trong đó.
check_work_tree() {
    local edition iso
    edition="$(cat "$WORK_DIR/edition" 2>/dev/null)" && iso="$(cat "$WORK_DIR/source-iso" 2>/dev/null)" ||
        error "Work tree trong $WORK_DIR chưa làm xong, hoặc do một bản build.sh cũ hơn tạo ra. Chạy make clean-work rồi chạy lại."
    [ "$edition" = "$MINT_EDITION" ] ||
        error "Work tree trong $WORK_DIR là của bản ${edition^}, còn lần này dựng bản ${MINT_EDITION^}. Chạy make clean-work trước."
    [ "$iso" = "$ISO_SHA256" ] ||
        error "Work tree trong $WORK_DIR lấy từ một ISO khác, không phải $MINT_ISO. Chạy make clean-work trước."
}

# Số của bản phát hành phải thuộc về Linux Mint đang dùng làm nền: một ISO mang số 2.0.0 trên nền Mint 22.3 là một bản chưa
# từng có ai thử. Bản dựng thử (không có --release) thì không hỏi.
check_release_series() {
    local series
    series="$(python3 -IB "$SERIES_TABLE" of_release "$CARAMOS_VERSION")" ||
        error "CARAMOS_VERSION=$CARAMOS_VERSION trong scripts/config.sh không thuộc bản Ubuntu nào."
    [ "$series" = "$UBUNTU_SERIES" ] ||
        error "CaramOS $CARAMOS_VERSION không dựng trên Linux Mint $MINT_VERSION. Hãy chạy lại với MINT_VERSION=$(python3 -IB "$SERIES_TABLE" mint_version "$series")."
}

# CARAMOS_BUILD_PPA (add_apt_sources) chỉ dành cho bản dựng có PPA chính chưa kịp nhận gói. ISO 1.x lấy gói từ PPA chính.
check_build_ppa() {
    case "${CARAMOS_BUILD_PPA:-}" in
        "") ;;
        test) [ "$UBUNTU_SERIES" != noble ] ||
            error "CARAMOS_BUILD_PPA=test chỉ dành cho CaramOS 2.x (MINT_VERSION=27). Hãy bỏ biến này rồi chạy lại: unset CARAMOS_BUILD_PPA" ;;
        *) error "CARAMOS_BUILD_PPA chỉ nhận giá trị test, không phải '$CARAMOS_BUILD_PPA'." ;;
    esac
}

ensure_work_tree() {
    if [ ! -d "$WORK_DIR/squashfs" ] || [ ! -d "$WORK_DIR/custom" ]; then
        warn "Chưa có work tree. Đang prepare trước..."
        step_extract
    fi
    check_work_tree
}

mount_chroot() {
    local root="$WORK_DIR/squashfs"
    ensure_work_tree

    { mountpoint -q "$root/dev" || mount --bind /dev "$root/dev"; } &&
        { mountpoint -q "$root/dev/pts" || mount --bind /dev/pts "$root/dev/pts"; } &&
        { mountpoint -q "$root/proc" || mount -t proc proc "$root/proc"; } &&
        { mountpoint -q "$root/sys" || mount -t sysfs sysfs "$root/sys"; } ||
        error "Không mount được /dev, /proc hay /sys vào $root"

    # Mint/Ubuntu thường để /etc/resolv.conf là symlink tới systemd-resolved.
    # Trong chroot symlink này có thể dangling, cp sẽ lỗi "not writing through
    # dangling symlink". Xoá link trước rồi copy file thật từ host vào.
    rm -f "$root/etc/resolv.conf" && cp /etc/resolv.conf "$root/etc/resolv.conf" ||
        error "Không chép được /etc/resolv.conf vào $root"
}

umount_chroot() {
    sync 2>/dev/null || true
    umount "$WORK_DIR/squashfs/proc"    2>/dev/null || umount -lf "$WORK_DIR/squashfs/proc"    2>/dev/null || true
    umount "$WORK_DIR/squashfs/sys"     2>/dev/null || umount -lf "$WORK_DIR/squashfs/sys"     2>/dev/null || true
    umount "$WORK_DIR/squashfs/dev/pts" 2>/dev/null || umount -lf "$WORK_DIR/squashfs/dev/pts" 2>/dev/null || true
    umount "$WORK_DIR/squashfs/dev"     2>/dev/null || umount -lf "$WORK_DIR/squashfs/dev"     2>/dev/null || true
}

# Dừng khi còn thứ gì đang mount trong rootfs, trước khi xóa trong đó: /dev ở đó là /dev của máy đang dựng.
refuse_mounted_rootfs() {
    local root targets target
    local -a mounted=()
    # findmnt chỉ in nguyên chữ có dấu (~/Tài liệu) trong locale UTF-8; ở locale C nó in \xc3..., không khớp với $root.
    root="$(realpath -m "$WORK_DIR/squashfs")" && targets="$(LC_ALL=C.UTF-8 findmnt -lno TARGET)" ||
        error "Không đọc được danh sách mount của máy này (findmnt), nên không biết trong $WORK_DIR/squashfs còn mount gì không. Dừng lại, chưa xóa gì."
    while IFS= read -r target; do
        [[ "$target" != "$root"/* ]] || mounted+=("$target")
    done <<<"$targets"
    [ "${#mounted[@]}" -eq 0 ] ||
        error "Vẫn còn mount trong $WORK_DIR/squashfs, dừng lại để bảo vệ máy này. Gỡ ra rồi chạy lại: sudo umount -l ${mounted[*]@Q}"
}

safe_remove_work_dirs() {
    sync 2>/dev/null || true
    umount_chroot
    umount "$WORK_DIR/mnt" 2>/dev/null || true
    refuse_mounted_rootfs

    # edition và customized (customize.sh) đi trước: xóa giữa chừng thì phần còn lại không giống một work tree dùng được.
    rm -rf "$WORK_DIR/edition" "$WORK_DIR/customized" "$WORK_DIR/source-iso" "$WORK_DIR/debs" \
        "$WORK_DIR/squashfs" "$WORK_DIR/custom" "$WORK_DIR/mnt" ||
        error "Không xóa hết được work tree trong $WORK_DIR, xem lỗi ở trên."
}

# Bản đã giải nén của ISO Mint, của mọi phiên bản (extract.sh).
remove_cache() {
    rm -rf "$WORK_DIR"/cache "$WORK_DIR"/cache[-_.]*
}

print_dev_help() {
    cat <<EOF
CaramOS Dev Build Modes:
  sudo ./build.sh --prepare        Tạo build/squashfs + build/custom, giữ để sửa nhanh
  sudo ./build.sh --boot-only      Chỉ áp dụng boot config/branding
  sudo ./build.sh --overlay-only   Chỉ copy config/includes.chroot (tệp của ISO, không thuộc gói nào) vào rootfs
  sudo ./build.sh --customize-only Dựng và cài các gói CaramOS + overlay + hooks trên rootfs hiện có
  sudo ./build.sh --shell          Vào chroot build/squashfs để test/sửa thủ công
  sudo ./build.sh --repack-only    Đóng lại filesystem.squashfs + ISO, giữ work tree
  sudo ./build.sh --iso-only       Chỉ tạo lại ISO từ build/custom
  sudo ./build.sh --quick          Prepare nếu cần → boot-only → customize-only (không chạy test của gói) → repack-only
  sudo ./build.sh --clean-work     Xoá work tree, giữ cache
  sudo ./build.sh --clean-cache    Xoá toàn bộ build cache/work tree

Sửa một gói trong packages/: --quick, mất vài phút. Chỉ sửa một tệp trong config/includes.chroot: --overlay-only rồi
--repack-only; lần đầu, hay sau khi xóa một tệp ở đó (chạy --clean-work trước), thì --quick.
Bản Xfce: MINT_EDITION=xfce (qua sudo: sudo --preserve-env=MINT_EDITION), sau khi đã chạy
make -C packages/xfce4-caramos-plugin deb trên máy mình. Để trống CARAMOS_TEST_N khi dựng thử.
EOF
}
