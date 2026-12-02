#!/bin/bash
# Cấu hình build — đổi version/mirror ở đây

MINT_VERSION="22.3"
# Phiên bản Mint làm nền: cinnamon (mặc định) hoặc xfce (bản nhẹ cho máy 2 GB, phòng máy). Ví dụ:
#   MINT_EDITION=xfce sudo ./build.sh --release
MINT_EDITION="${MINT_EDITION:-cinnamon}"
MINT_ARCH="64bit"
MINT_ISO_NAME="linuxmint-${MINT_VERSION}-${MINT_EDITION}-${MINT_ARCH}.iso"
if [ "$GITHUB_ACTIONS" = "true" ]; then
    MINT_MIRROR="https://mirrors.kernel.org/linuxmint/stable/${MINT_VERSION}/${MINT_ISO_NAME}"
else
    MINT_MIRROR="https://mirror.clearsky.vn/linuxmint/iso/stable/${MINT_VERSION}/${MINT_ISO_NAME}"
fi

# CaramOS product version. `make release VERSION=x` stamps this value.
CARAMOS_VERSION="1.5.2.10"
CARAMOS_CODENAME="Official Release"

# Version metadata ban đầu ghi vào rootfs trước khi chạy OTA bootstrap.
# Giữ 1.0.1 để build ISO luôn chạy đầy đủ migration chain 1.0.1 → latest.
CARAMOS_MIGRATION_BASE_VERSION="1.0.1"

OUTPUT_ISO="CaramOS-${CARAMOS_VERSION}-${MINT_EDITION}-amd64.iso"
WORK_DIR="./build"
# Nén mặc định: lz4 (nhanh cho dev). --release sẽ đổi sang xz (nhỏ, nén lâu)
SQUASHFS_COMP="lz4"
SQUASHFS_OPTS="-noappend"
