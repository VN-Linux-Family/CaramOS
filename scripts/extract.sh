#!/bin/bash
# Bước 1-3: Extract ISO + filesystem (có cache)
#
# Hàm này cũng được gọi từ trong if hay trước ||, nơi `set -e` không có tác dụng: lệnh nào cũng tự kiểm tra lỗi.

step_extract() {
    info "[1/7] Chuẩn bị thư mục build..."
    # Dọn work tree cũ, và mount cũ nếu build trước bị lỗi.
    safe_remove_work_dirs
    mkdir -p "$WORK_DIR"/{mnt,custom} || error "Không tạo được thư mục trong $WORK_DIR"

    # --- Cache: giữ bản extract gốc, chỉ extract 1 lần; mỗi phiên bản Mint một cache (Cinnamon giữ tên cũ) ---
    local suffix=""
    [ "${MINT_EDITION:-cinnamon}" = cinnamon ] || suffix="-${MINT_EDITION}"
    CACHE_DIR="$WORK_DIR/cache${suffix}"
    local CACHE_ISO_DIR="$WORK_DIR/cache_iso${suffix}"
    # SHA-256 của ISO mà cache được tạo ra, ghi sau cùng: cache của một ISO khác hoặc bị ngắt giữa chừng thì làm lại.
    local cache_iso_sha256="$CACHE_DIR.sha256"
    if [ -n "$ISO_SHA256" ] && [ "$(cat "$cache_iso_sha256" 2>/dev/null)" = "$ISO_SHA256" ]; then
        info "[2/7] Dùng cache (skip extract ISO)..."
        ok "Cache found."
    else
        [ ! -e "$CACHE_DIR" ] || info "Cache cũ của ISO khác, hoặc chưa làm xong. Làm lại..."
        rm -rf "$cache_iso_sha256" "$CACHE_DIR" "$CACHE_ISO_DIR"
        info "[2/7] Extract ISO (lần đầu, sau này dùng cache)..."
        mount -o loop,ro "$MINT_ISO" "$WORK_DIR/mnt" || error "Không mở được $MINT_ISO (mount -o loop)"
        rsync -a --exclude='casper/filesystem.squashfs' "$WORK_DIR/mnt/" "$WORK_DIR/custom/" ||
            error "Không chép được nội dung của $MINT_ISO"
        ok "Extract ISO xong."

        info "[3/7] Extract filesystem.squashfs (3-5 phút, chỉ lần đầu)..."
        unsquashfs -d "$CACHE_DIR" "$WORK_DIR/mnt/casper/filesystem.squashfs" ||
            error "Không giải nén được filesystem.squashfs của $MINT_ISO"
        umount "$WORK_DIR/mnt" || error "Không đóng được $WORK_DIR/mnt"

        # Lưu bản ISO content riêng cho cache
        cp -a "$WORK_DIR/custom" "$CACHE_ISO_DIR" && printf '%s\n' "$ISO_SHA256" > "$cache_iso_sha256" ||
            error "Không ghi được cache vào $WORK_DIR"
        ok "Extract + cache xong."
    fi

    # Copy từ cache ra bản làm việc
    info "  → Copy từ cache..."
    cp -a "$CACHE_DIR" "$WORK_DIR/squashfs" && cp -a "$CACHE_ISO_DIR/." "$WORK_DIR/custom/" ||
        error "Không chép được cache ra work tree. Kiểm tra dung lượng ổ đĩa."
    # Ghi sau cùng: check_work_tree (utils.sh) chỉ nhận một work tree đầy đủ, đúng phiên bản và đúng ISO.
    printf '%s\n' "$ISO_SHA256" > "$WORK_DIR/source-iso" && printf '%s\n' "$MINT_EDITION" > "$WORK_DIR/edition" ||
        error "Không ghi được vào $WORK_DIR"
    ok "Sẵn sàng tuỳ biến."
}
