#!/bin/bash
# Cấu hình build — đổi version/mirror ở đây

# Linux Mint làm nền: 22.3 (CaramOS 1.x, mặc định) hoặc 27 (CaramOS 2.x). Ví dụ: MINT_VERSION=27 make build
MINT_VERSION="${MINT_VERSION:-22.3}"
# Tên bản Ubuntu mà Mint đó dựa trên, lấy từ bảng caramos_ota/series.py. Các gói của CaramOS được dựng cho bản này:
# stamp_test_build.py đọc tên ở đây.
SERIES_TABLE="$(dirname "${BASH_SOURCE[0]}")/../packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/series.py"
UBUNTU_SERIES="$(python3 -IB "$SERIES_TABLE" of_mint "$MINT_VERSION")" || {
    # Không bao giờ đoán là noble: với tên này stamp_test_build.py và Makefile của các gói từ chối dựng.
    echo "scripts/config.sh: không đọc được bảng $SERIES_TABLE (cần python3)" >&2
    UBUNTU_SERIES=unknown
}
export UBUNTU_SERIES
# Phiên bản Mint làm nền: cinnamon (mặc định) hoặc xfce (bản nhẹ cho máy 2 GB, phòng máy). Ví dụ:
#   MINT_EDITION=xfce make build
MINT_EDITION="${MINT_EDITION:-cinnamon}"
MINT_ARCH="64bit"
MINT_ISO_NAME="linuxmint-${MINT_VERSION}-${MINT_EDITION}-${MINT_ARCH}.iso"
# SHA-256 của ISO gốc, lấy từ sha256sum.txt của Mint. Thêm một bản Mint thì thêm cả hai dòng: resolve_iso (utils.sh) dừng
# khi tệp ISO có SHA-256 khác, và không tải gì khi phiên bản Mint chưa có dòng nào ở đây.
case "${MINT_VERSION}-${MINT_EDITION}" in
    22.3-cinnamon) MINT_ISO_SHA256="a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4" ;;
    22.3-xfce)     MINT_ISO_SHA256="45a835b5dddaf40e84d776549e0b19b3fbd49673b6cc6434ebddbfcd217df776" ;;
    27-cinnamon)   MINT_ISO_SHA256="ec7a7bf20016d2fcc571f3ab677a153086d190c2a956fd15d85e822f48aabbec" ;;
    27-xfce)       MINT_ISO_SHA256="fe25a1fd43be35ca11634d9c4f351900d5dabc31599d89924eada674b9b8ff25" ;;
    *)             MINT_ISO_SHA256="" ;;
esac
if [ "$GITHUB_ACTIONS" = "true" ]; then
    MINT_MIRROR="https://mirrors.kernel.org/linuxmint/stable/${MINT_VERSION}/${MINT_ISO_NAME}"
else
    MINT_MIRROR="https://mirror.clearsky.vn/linuxmint/iso/stable/${MINT_VERSION}/${MINT_ISO_NAME}"
fi

# CaramOS product version. `make release VERSION=x` stamps this value.
CARAMOS_VERSION="2.0.0"
CARAMOS_CODENAME="Official Release"

# Tên ISO (OUTPUT_ISO) không đặt ở đây: name_output_iso (repack.sh) lấy theo phiên bản caramos-ota trong ảnh.
WORK_DIR="./build"
# Nén mặc định: lz4 (nhanh cho dev). --release sẽ đổi sang xz (nhỏ, nén lâu)
SQUASHFS_COMP="lz4"
# Khối 128 KiB cho cả bản dev lẫn release (lý do ở --release trong build.sh)
SQUASHFS_OPTS="-b 128K -noappend"
# Mã khởi động MBR trong gói isolinux. ISO thiếu nó thì ghi ra USB không boot được trên máy BIOS.
ISOHYBRID_MBR="/usr/lib/ISOLINUX/isohdpfx.bin"
