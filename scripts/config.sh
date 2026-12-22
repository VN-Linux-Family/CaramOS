#!/bin/bash
# Cấu hình build — đổi version/mirror ở đây

MINT_VERSION="22.3"
# Phiên bản Mint làm nền: cinnamon (mặc định) hoặc xfce (bản nhẹ cho máy 2 GB, phòng máy). Ví dụ:
#   MINT_EDITION=xfce sudo ./build.sh --release
MINT_EDITION="${MINT_EDITION:-cinnamon}"
MINT_ARCH="64bit"
MINT_ISO_NAME="linuxmint-${MINT_VERSION}-${MINT_EDITION}-${MINT_ARCH}.iso"
# SHA-256 của ISO gốc, lấy từ sha256sum.txt của Mint. Đổi MINT_VERSION thì thay cả hai dòng: resolve_iso (utils.sh) dừng
# khi tệp ISO có SHA-256 khác, và không tải gì khi phiên bản Mint chưa có dòng nào ở đây.
case "${MINT_VERSION}-${MINT_EDITION}" in
    22.3-cinnamon) MINT_ISO_SHA256="a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4" ;;
    22.3-xfce)     MINT_ISO_SHA256="45a835b5dddaf40e84d776549e0b19b3fbd49673b6cc6434ebddbfcd217df776" ;;
    *)             MINT_ISO_SHA256="" ;;
esac
if [ "$GITHUB_ACTIONS" = "true" ]; then
    MINT_MIRROR="https://mirrors.kernel.org/linuxmint/stable/${MINT_VERSION}/${MINT_ISO_NAME}"
else
    MINT_MIRROR="https://mirror.clearsky.vn/linuxmint/iso/stable/${MINT_VERSION}/${MINT_ISO_NAME}"
fi

# CaramOS product version. `make release VERSION=x` stamps this value.
CARAMOS_VERSION="1.6.0"
CARAMOS_CODENAME="Official Release"

# Version metadata ban đầu ghi vào rootfs trước khi chạy OTA bootstrap.
# Giữ 1.0.1 để build ISO luôn chạy đầy đủ migration chain 1.0.1 → latest.
CARAMOS_MIGRATION_BASE_VERSION="1.0.1"

# Tên ISO (OUTPUT_ISO) không đặt ở đây: name_output_iso (repack.sh) lấy theo phiên bản caramos-ota trong ảnh.
WORK_DIR="./build"
# Nén mặc định: lz4 (nhanh cho dev). --release sẽ đổi sang xz (nhỏ, nén lâu)
SQUASHFS_COMP="lz4"
# Khối 128 KiB cho cả bản dev lẫn release (lý do ở --release trong build.sh)
SQUASHFS_OPTS="-b 128K -noappend"
# Mã khởi động MBR trong gói isolinux. ISO thiếu nó thì ghi ra USB không boot được trên máy BIOS.
ISOHYBRID_MBR="/usr/lib/ISOLINUX/isohdpfx.bin"
