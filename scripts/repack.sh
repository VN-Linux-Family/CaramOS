#!/bin/bash
# Bước 7: Đóng gói squashfs + ISO

clean_virtual_dirs() {
    local SFS="$WORK_DIR/squashfs"
    refuse_mounted_rootfs

    # Dọn file tạm trước khi pack. Nếu build bị Ctrl+C giữa hook
    # (đặc biệt WPS repack cũ), /tmp có thể còn .deb/data.tar.xz/opt rất lớn
    # và make quick sẽ vô tình đóng gói chúng vào ISO.
    rm -rf "$SFS/tmp"/* "$SFS/var/tmp"/* 2>/dev/null || true

    # Đảm bảo các virtual fs dir trống sạch trước khi pack vào squashfs.
    # KHÔNG dùng -e proc/sys/dev/run để loại trừ — nếu loại trừ, các thư mục
    # này sẽ KHÔNG TỒN TẠI trong squashfs, casper sẽ không có chỗ để mount
    # devtmpfs/proc/sysfs vào → /dev/null không tồn tại → boot crash.
    # Các dir phải có mặt nhưng TRỐNG; chúng đã được umount ở step_customize.
    # /dev thì khác: ảnh của Mint có sẵn vài tệp thiết bị trong đó (null, random, urandom...), phải để nguyên. Trình cài đặt có
    # lúc chạy lệnh trong hệ thống mới khi /dev chưa được gắn. Thiếu /dev/random thì ai chọn "Mã hóa thư mục chính của tôi" sẽ
    # đứng mãi ở "Đang tạo tài khoản người dùng", lúc đó ổ đĩa đã bị xóa (mọi ISO trước 1.7.0.2).
    for dir in proc sys run; do
        if [ -d "$SFS/$dir" ]; then
            # Xoá nội dung bên trong nhưng giữ thư mục gốc
            find "$SFS/$dir" -mindepth 1 -delete 2>/dev/null || true
        else
            # Thư mục không tồn tại → tạo lại để casper có chỗ mount
            mkdir -p "$SFS/$dir"
        fi
    done
    [ -c "$SFS/dev/null" ] && [ -c "$SFS/dev/random" ] && [ -c "$SFS/dev/urandom" ] ||
        error "Ảnh thiếu các tệp thiết bị của Mint trong $SFS/dev (bản dựng cũ đã xóa chúng), nên trình cài đặt sẽ đứng khi mã hóa thư mục chính. Chạy make clean-work rồi dựng lại."
}

# Chỉ đóng gói một ảnh mà step_customize (customize.sh) đã làm xong mọi bước, kể cả bước kiểm tra.
check_customized() {
    ensure_work_tree
    if [ ! -f "$WORK_DIR/customized" ]; then
        error "Ảnh trong $WORK_DIR/squashfs chưa tùy biến xong: chưa chạy, hoặc lần trước bị dừng giữa chừng. Chạy make customize-only rồi make repack, hoặc make quick để làm cả hai."
    fi
}

step_repack_squashfs() {
    check_customized
    umount_chroot
    clean_virtual_dirs

    info "  → Tạo filesystem.squashfs (${SQUASHFS_COMP})..."
    mksquashfs "$WORK_DIR/squashfs" "$WORK_DIR/custom/casper/filesystem.squashfs" \
        -comp $SQUASHFS_COMP $SQUASHFS_OPTS
    ok "squashfs xong."

    # FAT32 không chứa được file >= 4 GiB. Người dùng Windows hay giải nén ISO
    # ra USB FAT32; squashfs lớn hơn thì cách đó hỏng dù ISO vẫn boot được.
    local sfs_bytes
    sfs_bytes=$(stat -c %s "$WORK_DIR/custom/casper/filesystem.squashfs")
    if [ "$sfs_bytes" -ge $((4 * 1024 * 1024 * 1024)) ]; then
        warn "filesystem.squashfs $((sfs_bytes / 1024 / 1024)) MiB >= 4 GiB: không copy được ra USB FAT32 (chỉ ghi kiểu DD/Ventoy)."
    fi

    # Danh sách gói của ảnh. ISO tới 1.6.0 mang nguyên danh sách của Mint.
    python3 -I -B "$SCRIPT_DIR/tools/build/iso_image.py" manifest "$WORK_DIR/squashfs" \
        > "$WORK_DIR/custom/casper/filesystem.manifest"

    # Cập nhật filesystem.size
    printf '%s' "$(du -sx --block-size=1 "$WORK_DIR/squashfs" | cut -f1)" \
        > "$WORK_DIR/custom/casper/filesystem.size"

    # Live ISO boot dùng build/custom/casper/initrd.lz, KHÔNG tự dùng file
    # /boot/initrd.img-* trong squashfs. Hook Plymouth đã regenerate initramfs
    # trong rootfs, nên phải copy file mới này ra casper/initrd.lz. Nhân đi cùng nó: ảnh của Mint 27 có nhân khác nhân của
    # ISO Mint, và initrd chỉ có module của đúng nhân mình.
    local latest_initrd
    latest_initrd=$(ls -1 "$WORK_DIR"/squashfs/boot/initrd.img-* 2>/dev/null | sort -V | tail -1 || true)
    if [ -n "$latest_initrd" ] && [ -f "$latest_initrd" ]; then
        cp "$latest_initrd" "$WORK_DIR/custom/casper/initrd.lz"
        ok "live initrd đã cập nhật: $(basename "$latest_initrd") → casper/initrd.lz"
        local kernel="${latest_initrd/initrd.img-/vmlinuz-}"
        if [ -f "$kernel" ]; then
            install -m 644 "$kernel" "$WORK_DIR/custom/casper/vmlinuz" || error "Không chép được $kernel ra casper/vmlinuz"
            ok "live kernel đã cập nhật: $(basename "$kernel") → casper/vmlinuz"
        fi
    else
        warn "không tìm thấy initrd.img-* trong rootfs để cập nhật casper/initrd.lz"
    fi
}

# Đặt OUTPUT_ISO theo phiên bản caramos-ota trong ảnh. Bản dựng từ nhánh có ~test<N> trong phiên bản
# (tools/build/stamp_test_build.py) và mang -test<N> trong tên, để không ai nhầm nó với ISO phát hành cùng số.
name_output_iso() {
    local version test_part=""
    version=$(dpkg-query --admindir="$WORK_DIR/squashfs/var/lib/dpkg" -W -f '${Version}' caramos-ota) || version=""
    if [ -z "$version" ]; then
        error "Hệ thống trong $WORK_DIR/squashfs chưa phải CaramOS (chưa có gói caramos-ota). Chạy make quick: lệnh này tùy biến hệ thống rồi đóng gói ISO."
    fi
    if [[ "$version" =~ ~test([0-9]+) ]]; then
        test_part="-test${BASH_REMATCH[1]}"
    fi
    OUTPUT_ISO="CaramOS-${CARAMOS_VERSION}${test_part}-${MINT_EDITION}-amd64.iso"
}

# Mã nguồn mà bản dựng này dùng: commit, và số tệp khác với commit đó (sửa, thêm hay xóa; tệp trong .gitignore không tính).
# Cây không có .git, hay .git của một worktree nằm ngoài container, thì là "unknown".
source_state() {
    local commit changes
    # safe.directory: root dựng trong cây của người khác, git sẽ từ chối nếu không có dòng này.
    local -a git=(git -c "safe.directory=*" -C "$SCRIPT_DIR")
    if commit="$("${git[@]}" rev-parse --verify 'HEAD^{commit}' 2>/dev/null)" &&
        [ "$(cd "$SCRIPT_DIR" && pwd -P)" = "$("${git[@]}" rev-parse --show-toplevel 2>/dev/null)" ] &&
        changes="$("${git[@]}" --no-optional-locks status --porcelain --untracked-files=all 2>/dev/null)"; then
        printf 'COMMIT=%s\nLOCAL_CHANGES=%s\n' "$commit" "$(printf '%s' "$changes" | grep -c '^' || true)"
    else
        printf 'COMMIT=unknown\nLOCAL_CHANGES=unknown\n'
    fi
}

# .disk/caramos-build: ISO này được dựng từ đâu. tools/release/home_iso.py đọc nó trước khi một ISO dựng trên máy của mình
# được gắn vào tag của bản phát hành. Mã nguồn đổi giữa lúc dựng gói và lúc đóng gói thì không commit nào đúng cho cả ISO.
write_build_record() {
    local state
    state="$(source_state)"
    [ "$state" = "$(cat "$WORK_DIR/source-state" 2>/dev/null)" ] || state=$'COMMIT=unknown\nLOCAL_CHANGES=unknown'
    mkdir -p "$WORK_DIR/custom/.disk" &&
        printf '%s\nVERSION=%s\nMINT_VERSION=%s\nEDITION=%s\n' "$state" "$CARAMOS_VERSION" "$MINT_VERSION" "$MINT_EDITION" \
            > "$WORK_DIR/custom/.disk/caramos-build" || error "Không ghi được $WORK_DIR/custom/.disk/caramos-build"
}

# ISO dùng isolinux mà thiếu mã MBR thì vẫn boot được từ đĩa và máy ảo, nhưng ghi ra USB thì máy BIOS không khởi động được.
check_usb_boot_code() {
    if [ -f "$WORK_DIR/custom/isolinux/isolinux.bin" ] && [ ! -f "$ISOHYBRID_MBR" ]; then
        error "Thiếu $ISOHYBRID_MBR: ISO ghi ra USB sẽ không boot được trên máy BIOS. Cài gói isolinux rồi chạy lại: sudo apt install isolinux"
    fi
}

# extract.sh không chép filesystem.squashfs của Mint sang build/custom, chỉ step_repack_squashfs tạo ra tệp này. Thiếu nó
# thì ISO vẫn đóng gói được nhưng bên trong không có hệ thống nào để chạy hay để cài.
check_squashfs() {
    if [ ! -f "$WORK_DIR/custom/casper/filesystem.squashfs" ]; then
        error "Chưa có $WORK_DIR/custom/casper/filesystem.squashfs, tức là ISO sẽ không có hệ thống bên trong. Chạy make repack: lệnh này nén hệ thống rồi đóng gói ISO."
    fi
}

step_repack_iso() {
    check_customized
    name_output_iso
    check_squashfs
    check_usb_boot_code
    write_build_record

    # Cập nhật md5sum. Bỏ isolinux.bin và boot.cat như Mint: xorriso sửa
    # isolinux.bin (-boot-info-table) và tạo lại boot.cat sau khi hash.
    cd "$WORK_DIR/custom"
    # Trang đầu của trình cài đặt có liên kết "ghi chú phát hành", lấy địa chỉ từ tệp này. Trong ISO Mint đó là trang của Linux Mint.
    [ ! -e .disk/release_notes_url ] || echo "https://caramos.vietnamlinuxfamily.net/" > .disk/release_notes_url
    find . -type f ! -name 'md5sum.txt' \
        ! -path './isolinux/isolinux.bin' ! -path './isolinux/boot.cat' -print0 \
        | sort -z | xargs -0 md5sum > md5sum.txt 2>/dev/null || true

    info "  → Kiểm tra nội dung ISO..."
    python3 -I -B "$SCRIPT_DIR/tools/build/iso_image.py" check-medium . ../squashfs --edition "$MINT_EDITION" ||
        error "Nội dung ISO trong $WORK_DIR/custom không khớp với ảnh, xem các dòng FAIL ở trên. Chạy make repack để đóng gói lại từ đầu."

    # Tạo ISO — detect boot structure từ ISO Mint
    info "  → Tạo ISO..."

    # -J -joliet-long: Windows Explorer và WinRAR không đọc Rock Ridge. Thiếu
    # Joliet thì chúng thấy tên ISO9660 (CASPER/VMLINUZ., MANIFEST_REMOVE) và
    # USB giải nén từ ISO không boot được (#68). Giống .disk/mkisofs của Mint.
    # Nhãn ổ của USB cài đặt, vd. "CaramOS 1.5.1 Cinnamon" (như Mint: "Linux Mint 22.3 Cinnamon 64-bit"). Không chỉ
    # "CaramOS": trình cài đặt đặt tên "CaramOS" cho phân vùng hệ thống của máy đã cài (target-config
    # 50caramos_root_label), và GParted, Disks không nên hiện hai ổ "CaramOS". Không gì tìm USB theo nhãn này: GRUB tìm
    # tệp /.disk/info, casper so uuid= với .disk/casper-uuid-generic. ISO 9660 cho tối đa 32 ký tự (dài hơn thì xorriso
    # dừng); Joliet chỉ giữ 16 ký tự đầu, nên Windows hiện "CaramOS 1.5.1 Ci".
    XORRISO_ARGS=(
        -as mkisofs
        -r -J -joliet-long
        -iso-level 3
        -full-iso9660-filenames
        -volid "CaramOS ${CARAMOS_VERSION} ${MINT_EDITION^}"
    )

    # BIOS boot: isolinux (Mint) hoặc GRUB
    if [ -f "isolinux/isolinux.bin" ]; then
        info "    Boot: isolinux (BIOS)"
        XORRISO_ARGS+=(
            -b isolinux/isolinux.bin
            -c isolinux/boot.cat
            -no-emul-boot -boot-load-size 4 -boot-info-table
        )
    elif [ -f "boot/grub/bios.img" ]; then
        info "    Boot: GRUB (BIOS)"
        XORRISO_ARGS+=(
            -eltorito-boot boot/grub/bios.img
            -no-emul-boot -boot-load-size 4 -boot-info-table
            --grub2-boot-info --grub2-mbr /usr/lib/grub/i386-pc/boot_hybrid.img
        )
    fi

    # UEFI boot
    if [ -f "EFI/boot/efiboot.img" ]; then
        info "    Boot: EFI"
        XORRISO_ARGS+=(
            -eltorito-alt-boot
            -e EFI/boot/efiboot.img
            -no-emul-boot
            -append_partition 2 0xef EFI/boot/efiboot.img
        )
    elif [ -f "boot/grub/efi.img" ]; then
        info "    Boot: GRUB EFI"
        XORRISO_ARGS+=(
            -eltorito-alt-boot
            -e boot/grub/efi.img
            -no-emul-boot
            -append_partition 2 0xef boot/grub/efi.img
        )
    fi

    # Isohybrid (cho ghi USB)
    if [ -f "isolinux/isolinux.bin" ]; then
        XORRISO_ARGS+=(-isohybrid-mbr "$ISOHYBRID_MBR")
    fi

    XORRISO_ARGS+=(-output "$SCRIPT_DIR/$OUTPUT_ISO" .)

    xorriso "${XORRISO_ARGS[@]}"

    cd "$SCRIPT_DIR"
}

step_repack() {
    info "[7/7] Đóng gói ISO..."
    # step_repack_iso cũng làm ba bước này, nhưng khi đó đã mất nhiều phút nén squashfs.
    check_customized
    name_output_iso
    check_usb_boot_code
    step_repack_squashfs
    step_repack_iso
}

step_repack_and_clean() {
    step_repack
    safe_remove_work_dirs
}
