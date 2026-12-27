#!/bin/bash
# ============================================================
# CaramOS Build Script
# Remaster từ Linux Mint ISO → CaramOS ISO
#
# Usage:
#   sudo ./build.sh                          # Dev build (lz4, nhanh)
#   sudo ./build.sh --release                 # Release build (xz, nhỏ)
#   sudo ./build.sh /path/to/mint.iso         # Dùng ISO có sẵn
#   sudo ./build.sh --clean                   # Dọn build cũ
#   sudo ./build.sh --quick                   # Dựng lại gói, cài vào work tree có sẵn, đóng ISO
#   sudo ./build.sh --shell                   # Vào chroot để test/sửa
# ============================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/scripts/config.sh"
source "$SCRIPT_DIR/scripts/utils.sh"
source "$SCRIPT_DIR/scripts/extract.sh"
# Cấu hình debug boot: xoá quiet/splash, đổi tên distro, tắt plymouth
source "$SCRIPT_DIR/scripts/boot_config.sh"
source "$SCRIPT_DIR/scripts/overlay.sh"
source "$SCRIPT_DIR/scripts/ota_bootstrap.sh"
source "$SCRIPT_DIR/scripts/local_debs.sh"
source "$SCRIPT_DIR/scripts/packages.sh"
source "$SCRIPT_DIR/scripts/customize.sh"
source "$SCRIPT_DIR/scripts/chroot_shell.sh"
source "$SCRIPT_DIR/scripts/repack.sh"

MODE="full"
ISO_ARG=""
CLEAN_OUTPUT=false
RELEASE=false
DEBUG_BOOT=0

for arg in "$@"; do
    case "$arg" in
        --release)
            [ -z "${CARAMOS_NOCHECK:-}${CARAMOS_ISO_ANY:-}${CARAMOS_NO_PPA:-}" ] ||
                error "Bản phát hành phải qua đủ các bước kiểm tra. Hãy bỏ các biến này rồi chạy lại: unset CARAMOS_NOCHECK CARAMOS_ISO_ANY CARAMOS_NO_PPA"
            RELEASE=true
            SQUASHFS_COMP="xz"
            # Khối 128 KiB như ISO của Mint. Khối 1 MiB nhỏ hơn ISO ~143 MB nhưng mỗi lần đọc phải giải nén tới
            # 8 lần nhiều hơn: bản live 1.5.2 Xfce lên desktop sau 245 s so với 160 s ở máy ảo 1,6 GB RAM, CPU
            # Ivy Bridge (máy phòng máy 2 GB), và máy yếu đọc USB 2.0 tưởng như treo (2026-11-30).
            SQUASHFS_OPTS="-b 128K -Xdict-size 100% -noappend"
            info "Release mode: nén xz (chậm hơn, ISO nhỏ hơn)"
            ;;
        --debug-boot)
            DEBUG_BOOT=1
            info "Debug boot: hiện kernel log, tắt quiet/splash"
            ;;
        --prepare|--boot-only|--overlay-only|--customize-only|--shell|--repack-only|--iso-only|--quick|--clean|--clean-work|--clean-cache|--help|-h)
            MODE="${arg#--}"
            ;;
        *)
            ISO_ARG="$arg"
            ;;
    esac
done

# --- Clean/help modes không cần tải/resolve ISO ---
case "$MODE" in
    help|-h)
        print_dev_help
        exit 0
        ;;
    clean)
        info "Dọn dẹp build..."
        safe_remove_work_dirs
        remove_cache
        rm -rf CaramOS-*.iso linuxmint-*.iso.part ./*.log
        ok "Đã dọn xong. (Mint ISO giữ lại)"
        exit 0
        ;;
    clean-work)
        info "Dọn work tree (giữ cache)..."
        safe_remove_work_dirs
        ok "Đã xoá work tree, cache vẫn giữ lại."
        exit 0
        ;;
    clean-cache)
        info "Dọn toàn bộ build cache/work tree..."
        safe_remove_work_dirs
        remove_cache
        ok "Đã xoá cache/work tree."
        exit 0
        ;;
esac

# --- Kiểm tra ---
[ "$RELEASE" = false ] || check_release_series
check_build_ppa
check_root
install_deps
install_gum

# --- Trap: tự động dọn mount khi build thất bại ---
cleanup_on_fail() {
    [ "${BUILD_OK:-0}" = "1" ] && return 0
    echo ""
    echo -e "\033[0;31m[ERROR ]\033[0m Build thất bại! Đang dọn mount an toàn..."
    umount_chroot
    umount "$WORK_DIR/mnt" 2>/dev/null || true

    if [ "$CLEAN_OUTPUT" = true ]; then
        safe_remove_work_dirs || true
    else
        echo -e "\033[1;33m[ WARN ]\033[0m Giữ lại build dirs để bạn kiểm tra/sửa tiếp."
    fi
}
trap cleanup_on_fail EXIT
# Ctrl+C trong lúc apt chạy: apt và dpkg làm nốt gói đang dở rồi trả về 0, nên không có dòng này thì bash coi như không có
# gì và dựng tiếp tới hết. Có nó, bản dựng dừng ngay sau lệnh đang chạy và dọn mount.
trap 'exit 130' INT

# --- ISO input ---
resolve_iso "$ISO_ARG"

# --- Header ---
print_header

case "$MODE" in
    full)
        CLEAN_OUTPUT=true
        step_extract
        step_boot_config
        step_customize
        step_repack_and_clean
        ;;
    prepare)
        step_extract
        ;;
    boot-only)
        ensure_work_tree
        step_boot_config
        ;;
    overlay-only)
        ensure_work_tree
        step_overlay_only
        ;;
    customize-only)
        ensure_work_tree
        step_customize
        ;;
    shell)
        step_chroot_shell
        ;;
    repack-only)
        ensure_work_tree
        step_repack
        ;;
    iso-only)
        ensure_work_tree
        step_repack_iso
        ;;
    quick)
        ensure_work_tree
        step_boot_config
        # Đủ mọi bước như make build, chỉ bỏ giải nén ISO Mint và các test chạy lúc dựng gói.
        CARAMOS_NOCHECK=1
        step_customize
        step_repack
        ;;
    *)
        error "Mode không hỗ trợ: $MODE. Chạy sudo ./build.sh --help để xem hướng dẫn."
        ;;
esac

BUILD_OK=1

case "$MODE" in
    shell|prepare|boot-only|overlay-only|customize-only)
        ok "Hoàn tất mode: $MODE"
        ;;
    *)
        print_result
        ;;
esac
