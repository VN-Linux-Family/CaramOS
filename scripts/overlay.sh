#!/bin/bash
# Chép config/includes.chroot vào rootfs: các tệp chỉ dùng cho ISO (phiên chạy thử, trình cài đặt), không thuộc gói nào.
# Mỗi tệp ở đó có một dòng lý do trong tools/build/image-files.tsv. Mọi thứ khác của CaramOS nằm trong các gói (packages.sh).

step_overlay() {
    local source_dir="$SCRIPT_DIR/config/includes.chroot" root="$WORK_DIR/squashfs" rel
    local -a through=()
    ensure_work_tree
    info "Copy overlay files ($(basename "$source_dir"))..."

    # Copy với owner root:root và bỏ quyền ghi group/other. cp -a giữ nguyên uid/gid của máy build
    # (vd. 1001) và bit g+w do umask, khiến /etc, /usr, /usr/bin, /usr/share trong ISO thuộc về
    # uid đó: trên máy đã cài, user thứ hai (uid 1001) sẽ ghi được vào /etc và /usr.
    # Git chỉ lưu bit thực thi nên go-w không làm mất quyền nào có chủ đích.
    #
    # File thường mà trong rootfs là symlink được ghi xuyên qua symlink như cp -a trước đây.
    # rsync sẽ thay symlink bằng file, và lúc boot systemd-tmpfiles có thể dựng lại symlink cũ
    # (từng xảy ra với /etc/default/locale -> ../locale.conf: phiên live mất tiếng Việt).
    while IFS= read -r -d '' rel; do
        [ -L "$root/$rel" ] && through+=("$rel")
    done < <(cd "$source_dir" && find . -type f -printf '%P\0')
    rsync -a --chown=root:root --chmod=go-w "${through[@]/#/--exclude=/}" "$source_dir/" "$root/" ||
        error "Không chép được $source_dir vào $root"
    for rel in "${through[@]}"; do
        # Resolve symlink bên trong rootfs: symlink tuyệt đối phải trỏ vào rootfs, không phải máy build.
        chroot "$root" /bin/sh -c 'cat > "$1" && chown 0:0 "$1" && chmod go-w "$1"' sh "/$rel" < "$source_dir/$rel" ||
            error "Không ghi được /$rel trong ảnh"
        info "  → Ghi xuyên symlink /$rel -> $(readlink "$root/$rel")"
    done
    ok "Copy overlay xong."
}
