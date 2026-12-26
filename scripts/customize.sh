#!/bin/bash
# Bước 4-6: Chroot + tuỳ biến + dọn dẹp

cleanup_chroot_package_state() {
    local root="$WORK_DIR/squashfs"
    info "  → Dọn trạng thái apt/dpkg cũ trong chroot..."
    # Build only: a mirror that drops a connection (as archive.ubuntu.com did on GitHub runners on 2026-11-23) gets retried
    # instead of failing the whole ISO. remove_build_sources (packages.sh) takes it out again.
    rm -f "$root/var/lib/dpkg/lock-frontend" "$root/var/lib/dpkg/lock" "$root/var/cache/apt/archives/lock" &&
        printf 'Acquire::Retries "5";\n' > "$root$BUILD_RETRIES" || error "Không ghi được vào $root"
    # Lần trước bị ngắt giữa chừng thì còn gói cài dở. Bản dựng này sẽ cài lại các gói của CaramOS.
    chroot_apt dpkg --configure -a ||
        error "Lần dựng trước để lại một gói cài dở mà dpkg không làm tiếp được, xem lỗi ở trên. Chạy make clean-work rồi dựng lại."
}

run_hooks() {
    local hook hook_name
    for hook in "$SCRIPT_DIR/config/hooks/live/"*.hook.chroot; do
        hook_name=$(basename "$hook")
        info "  → Chạy hook: $hook_name"
        cp "$hook" "$WORK_DIR/squashfs/tmp/$hook_name" || error "Không chép được $hook_name vào ảnh"
        HOME=/root CARAMOS_VERSION="$CARAMOS_VERSION" MINT_EDITION="$MINT_EDITION" \
            chroot "$WORK_DIR/squashfs" /bin/bash "/tmp/$hook_name" </dev/null || error "Hook $hook_name lỗi, xem ở trên."
        rm -f "$WORK_DIR/squashfs/tmp/$hook_name"
        ok "Hook $hook_name xong."
    done
}

clean_image() {
    local root="$WORK_DIR/squashfs"
    chroot_apt apt-get clean &&
        # Backups debconf and dpkg keep of their databases from before the last package change.
        rm -f "$root"/var/cache/debconf/*-old "$root"/var/lib/dpkg/*-old "$root/etc/resolv.conf" &&
        chroot "$root" /bin/bash -c 'rm -rf /tmp/* /var/tmp/*' || error "Không dọn được ảnh"
}

# Một đường cho mọi lệnh dựng: make build, make customize-only và make quick đều chạy đủ các bước này, trên work tree mới
# cũng như work tree đã tùy biến. build/customized chỉ có khi bước cuối đã xong; thiếu nó thì repack.sh không đóng gói.
step_customize() {
    # Xem work tree có đúng phiên bản và đúng ISO không, trước khi đổi gì trong đó.
    ensure_work_tree
    # Các gói trong ảnh sẽ được dựng từ đúng mã nguồn này: repack.sh ghi nó vào ISO.
    source_state > "$WORK_DIR/source-state" || error "Không ghi được $WORK_DIR/source-state"
    # filesystem.squashfs của lần đóng gói trước cũng đi, để make iso-only không đóng nó vào ISO mới.
    rm -f "$WORK_DIR/customized" "$WORK_DIR/custom/casper/filesystem.squashfs" ||
        error "Không xóa được dấu của lần dựng trước trong $WORK_DIR"

    info "[4/7] Mount chroot..."
    mount_chroot
    cleanup_chroot_package_state

    info "[5/7] Tuỳ biến CaramOS..."
    # Gói trước, tệp chỉ dùng cho ISO sau: không gói nào ghi đè được lên chúng. Hook chạy khi mọi thứ đã nằm đúng chỗ.
    step_install_packages
    step_installer
    step_language_packs
    step_kernel
    step_overlay
    run_hooks
    step_image_finish
    remove_build_sources
    check_image

    info "[6/7] Dọn dẹp chroot..."
    clean_image
    umount_chroot
    : > "$WORK_DIR/customized" || error "Không ghi được $WORK_DIR/customized"
    ok "Ảnh đã được tùy biến đầy đủ."
}

# make overlay: chỉ chép config/includes.chroot vào ảnh đã tùy biến, để make repack đóng gói được ngay mà không phải dựng và
# cài lại các gói. Ảnh vẫn qua bước hoàn tất và bước kiểm tra, mất vài giây. Chép dở hay kiểm tra lỗi thì mất dấu
# build/customized, và repack.sh từ chối.
step_overlay_only() {
    local customized=false
    ensure_work_tree
    [ ! -f "$WORK_DIR/customized" ] || customized=true
    # filesystem.squashfs chưa có tệp vừa sửa: xóa để make iso-only không đóng nó vào ISO mới.
    rm -f "$WORK_DIR/customized" "$WORK_DIR/custom/casper/filesystem.squashfs" ||
        error "Không xóa được dấu của lần dựng trước trong $WORK_DIR"
    step_overlay
    if [ "$customized" = false ]; then
        warn "Đã chép tệp, nhưng ảnh trong $WORK_DIR/squashfs chưa tùy biến xong nên chưa đóng gói được. Chạy make quick để làm đủ các bước."
        return 0
    fi
    step_image_finish
    check_image
    : > "$WORK_DIR/customized" || error "Không ghi được $WORK_DIR/customized"
}
