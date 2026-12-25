#!/bin/bash
# Cấu hình bootloader + plymouth theo build mode:
#   - Branding (Linux Mint → CaramOS): LUÔN áp dụng, cả dev lẫn release
#   - Dev/Release mode mặc định giữ quiet + splash để hiện Plymouth loading screen
#   - Debug boot mode (--debug-boot) xoá quiet/splash khỏi kernel cmdline
#
# Chạy SAU step_extract, TRƯỚC step_customize.

# Mục "CaramOS (English)" ngay dưới mục đầu, cho người không dùng tiếng Việt (chủ dự án chốt 2026-12-22): bản sao của mục
# đầu, thêm caramos.language=en, từ đó /usr/lib/caramos/live-english đổi phiên chạy thử sang tiếng Anh và tắt sẵn bộ gõ.
# Chạy sau khi các mục đã sửa xong; xoá bản cũ trước, vì make quick chạy lại trên cùng work tree.
add_english_entry() {
    local cfg="$1" kind="$2"
    sed -i '/^# CaramOS English entry: begin$/,/^# CaramOS English entry: end$/d' "$cfg"
    awk -v kind="$kind" -v brand="$BRAND_NAME" '
        function english(line) {
            gsub(/debian-installer\/locale\?=[A-Za-z_]+\.UTF-8/, "debian-installer/locale?=en_US.UTF-8", line)
            sub(/boot=casper/, "boot=casper caramos.language=en", line)
            return line
        }
        function flush_copy() {
            if (!copying) return
            printf "# CaramOS English entry: begin\n%s# CaramOS English entry: end\n", copy
            copying = 0; done = 1
        }
        kind == "grub" {
            print
            if (!done && !copying && /^menuentry /) {
                copying = 1
                copy = "menuentry \"" brand " (English)\" --class linuxmint {\n"
                next
            }
            if (copying) {
                if ($1 == "echo") sub(/echo .*/, "echo -e \047\\n  Loading " brand ", this can take half a minute...\047")
                copy = copy english($0) "\n"
                if (/^}/) flush_copy()
            }
            next
        }
        # isolinux: mục "label live" kéo tới "label" kế tiếp.
        tolower($1) == "label" {
            flush_copy()
            if (!done && $2 == "live") { copying = 1; copy = "label live-en\n\tmenu label " brand " (English)\n"; print; next }
        }
        { print }
        copying && tolower($1) != "menu" && NF { copy = copy english($0) "\n" }
        END { flush_copy() }
    ' "$cfg" > "$cfg.english"
    cat "$cfg.english" > "$cfg"
    rm -f "$cfg.english"
}

# Tên các mục của menu UEFI bằng tiếng Việt, cho ISO 2.x bản Cinnamon. Bản Xfce mặc định tiếng Anh nên giữ nguyên. Menu BIOS
# (isolinux) cũng giữ nguyên, vì phông của nó không có dấu tiếng Việt. Mục OEM để như của Mint (chủ dự án chốt 2026-12-15).
vietnamese_entries() {
    local cfg="$1"
    [ "${UBUNTU_SERIES:-noble}" != noble ] && [ "${MINT_EDITION:-cinnamon}" = cinnamon ] || return 0
    sed -i -E \
        -e "/^menuentry \"Start /{s/ \(compatibility mode\)\"/ (khi màn hình bị lỗi)\"/;s/\"Start ([^\"(]*) 64-bit/\"Dùng thử hoặc cài đặt \1/}" \
        -e "s/^menuentry 'Boot from next volume'/menuentry 'Khởi động từ ổ đĩa khác'/" \
        -e "s/^menuentry 'UEFI Firmware Settings'/menuentry 'Mở cài đặt UEFI (BIOS)'/" \
        -e "s/^menuentry 'Memory test'/menuentry 'Kiểm tra RAM'/" "$cfg"
}

step_boot_config() {
    local ISO_DIR="$WORK_DIR/custom"

    local IS_DEBUG=false
    [ "${DEBUG_BOOT:-0}" = "1" ] && IS_DEBUG=true

    if $IS_DEBUG; then
        info "[2.5/7] Cấu hình debug boot (no quiet/splash)..."
    else
        info "[2.5/7] Cấu hình boot đẹp (branding + Plymouth)..."
    fi

    local BRAND_NAME="CaramOS"
    local BRAND_VERSION="${CARAMOS_VERSION:-0.1}"
    local BRAND_TITLE="${BRAND_NAME} ${BRAND_VERSION} ${MINT_EDITION^} 64-bit"
    local LIVE_USER="caram"
    local LIVE_HOST="caram"
    local LIVE_LOCALE="vi_VN.UTF-8"
    # Bản Xfce mặc định tiếng Anh (hook 0100); trình cài đặt chọn sẵn ngôn ngữ của phiên chạy thử.
    # Ngôn ngữ của phiên chạy thử lấy từ /etc/default/locale trong squashfs (hook 0100). Dòng lệnh chỉ báo cho
    # trình cài đặt, bằng debian-installer/locale?= của casper (24preseed). Không dùng locale=: với nó casper
    # (14locales) chạy locale-gen mỗi lần boot, ~60 tiến trình perl đọc squashfs, chừng 30 s trên máy yếu
    # (2026-11-30), và còn ghi đè /etc/default/locale (mất LC_PAPER của bản Xfce, LANGUAGE của bản Cinnamon).
    if [ "${MINT_EDITION:-cinnamon}" = xfce ]; then
        LIVE_LOCALE="en_US.UTF-8"
    fi

    # Một ảnh cho cả isolinux lẫn GRUB. vesamenu.c32 chỉ vẽ hình nền đúng
    # 640x480; ảnh khác cỡ (hay JPEG đặt đuôi .png) làm boot menu BIOS đen.
    local BOOT_SPLASH="$SCRIPT_DIR/assets/splash.png"

    local ISOLINUX_FILES
    ISOLINUX_FILES=$(find "$ISO_DIR" \
        -path "*/isolinux/*.cfg" -o \
        -path "*/syslinux/*.cfg" \
        2>/dev/null)

    if [ -n "$ISOLINUX_FILES" ]; then
        info "  → Sửa isolinux/syslinux config..."
        echo "$ISOLINUX_FILES" | while IFS= read -r cfg; do
            sed -i \
                -e "s/Welcome to Linux Mint [0-9.]* 64-bit/Welcome to ${BRAND_NAME} ${BRAND_VERSION} 64-bit/gI" \
                -e "s/Start Linux Mint in compatibility mode/Start ${BRAND_NAME} in compatibility mode/gI" \
                -e "s/Start Linux Mint/Start ${BRAND_NAME}/gI" \
                -e "s/Linux Mint [0-9.]* [A-Za-z]* 64-bit/${BRAND_TITLE}/gI" \
                -e "s/Linux Mint/${BRAND_NAME}/gI" \
                -e "s/username=mint/username=${LIVE_USER}/gI" \
                -e "s/hostname=mint/hostname=${LIVE_HOST}/gI" \
                -e "s| *debian-installer/locale?=[^[:space:]]*||gI" \
                -e "s/locale=[^[:space:]]*//gI" \
                -e "s|boot=casper|boot=casper debian-installer/locale?=${LIVE_LOCALE}|gI" \
                "$cfg"

            if $IS_DEBUG; then
                sed -i '/^[[:space:]]*APPEND/s/\bquiet\b//g; /^[[:space:]]*APPEND/s/\bsplash\b//g; /^[[:space:]]*append/s/\bquiet\b//g; /^[[:space:]]*append/s/\bsplash\b//g' "$cfg"
            else
                sed -i '/^[[:space:]]*append[[:space:]].*boot=casper/ {
                    /nomodeset/! {
                        s/\bquiet\b//g
                        s/\bsplash\b//g
                        s/[[:space:]]\+/ /g
                        s/[[:space:]]*--/ quiet splash --/
                    }
                }' "$cfg"
                sed -i '/^[[:space:]]*APPEND[[:space:]].*boot=casper/ {
                    /nomodeset/! {
                        s/\bquiet\b//g
                        s/\bsplash\b//g
                        s/[[:space:]]\+/ /g
                        s/[[:space:]]*--/ quiet splash --/
                    }
                }' "$cfg"
            fi

            if [ "$(basename "$cfg")" = live.cfg ]; then
                add_english_entry "$cfg" isolinux
                sed -i 's/^MENU ROWS 6$/MENU ROWS 7/' "$cfg"   # thêm một mục mà mục cuối vẫn hiện
            fi

            ok "    Đã sửa: $(basename "$cfg")"
        done
    else
        warn "  → Không tìm thấy isolinux/syslinux config, bỏ qua."
    fi

    local GRUB_FILES
    GRUB_FILES=$(find "$ISO_DIR" \
        -path "*/grub/*.cfg" -o \
        -path "*/EFI/boot/*.cfg" \
        2>/dev/null)

    if [ -n "$GRUB_FILES" ]; then
        info "  → Sửa GRUB config..."

        local GRUB_THEME_FILE="$ISO_DIR/boot/grub/live-theme/theme.txt"
        if [ -f "$BOOT_SPLASH" ]; then
            mkdir -p "$ISO_DIR/boot/grub" 2>/dev/null || true
            cp "$BOOT_SPLASH" "$ISO_DIR/boot/grub/splash.png"
        fi

        # Theme của CaramOS (assets/grub/live-theme.txt) thay theme live của Mint. Hình nền riêng 1920x1080
        # (background.png, dựng bằng make-background.py: hoa sen của hình nền CaramOS trên nền tối, logo ở trên)
        # được cắt cho phủ kín màn hình mọi tỉ lệ, không kéo méo; splash.png 640x480 chỉ còn cho menu BIOS. Mục
        # đang chọn có dải cam nhạt (select_*.png). Chữ là DejaVu Sans 24 (menu) và 18, có dấu tiếng Việt: Unifont
        # 16 của Mint quá nhỏ ở độ phân giải gốc của màn hình laptop mà gfxmode=auto chọn. Dòng đếm giờ ghi tiếng Việt.
        local GRUB_ASSETS="$SCRIPT_DIR/assets/grub"
        if [ -f "$ISO_DIR/boot/grub/splash.png" ] && [ -f "$GRUB_ASSETS/live-theme.txt" ]; then
            mkdir -p "$ISO_DIR/boot/grub/live-theme"
            cp "$GRUB_ASSETS/live-theme.txt" "$GRUB_THEME_FILE"
            cp "$GRUB_ASSETS/background.png" "$GRUB_ASSETS/loading.png" "$GRUB_ASSETS/select_c.png" "$GRUB_ASSETS/select_w.png" \
                "$GRUB_ASSETS/dejavu-sans-bold-24.pf2" "$GRUB_ASSETS/dejavu-sans-18.pf2" \
                "$GRUB_ASSETS/dejavu-sans-mono-20.pf2" "$ISO_DIR/boot/grub/live-theme/"
        fi

        echo "$GRUB_FILES" | while IFS= read -r cfg; do
            sed -i \
                -e "s/Start Linux Mint [0-9.]* [A-Za-z]* 64-bit/Start ${BRAND_TITLE}/gI" \
                -e "s/Start Linux Mint/Start ${BRAND_NAME}/gI" \
                -e "s/Linux Mint [0-9.]* [A-Za-z]* 64-bit/${BRAND_TITLE}/gI" \
                -e "s/Linux Mint/${BRAND_NAME}/gI" \
                -e "s/username=mint/username=${LIVE_USER}/gI" \
                -e "s/hostname=mint/hostname=${LIVE_HOST}/gI" \
                -e "s| *'debian-installer/locale?=[^[:space:]]*'||gI" \
                -e "s/locale=[^[:space:]]*//gI" \
                -e "s|boot=casper|boot=casper 'debian-installer/locale?=${LIVE_LOCALE}'|gI" \
                "$cfg"

            if basename "$cfg" | grep -qi "^grub.cfg$"; then
                # make quick/boot-only chạy lại trên cùng work tree: xoá khối
                # cũ, kể cả 4 dòng bản trước chèn vào mọi grub.cfg (chưa từng
                # bật gfxterm nên GRUB ở text mode, không vẽ hình nền).
                sed -i \
                    -e '/^# CaramOS boot menu: begin$/,/^# CaramOS boot menu: end$/d' \
                    -e '/^insmod \(all_video\|gfxterm\|png\)$/d' \
                    -e '/^set background_image=/d' \
                    "$cfg"
            fi

            # Chỉ grub.cfg chính; stub i386-efi/x86_64-efi tự source nó.
            if [ -f "$ISO_DIR/boot/grub/splash.png" ] && [ "$cfg" = "$ISO_DIR/boot/grub/grub.cfg" ]; then
                local GRUB_LOOK="set theme=/boot/grub/live-theme/theme.txt"
                if [ -f "$ISO_DIR/boot/grub/live-theme/dejavu-sans-bold-24.pf2" ]; then
                    GRUB_LOOK="loadfont /boot/grub/live-theme/dejavu-sans-bold-24.pf2\nloadfont /boot/grub/live-theme/dejavu-sans-18.pf2\nloadfont /boot/grub/live-theme/dejavu-sans-mono-20.pf2\n${GRUB_LOOK}"
                fi
                [ -f "$GRUB_THEME_FILE" ] || GRUB_LOOK="background_image -m stretch /boot/grub/splash.png"
                # Không ai bấm phím thì sau 10 giây vào mục đầu (Start CaramOS), như menu BIOS (timeout 100 trong
                # live.cfg của Mint). Trước đây menu UEFI chờ mãi.
                local GRUB_BLOCK="# CaramOS boot menu: begin\ninsmod all_video\ninsmod gfxterm\ninsmod gfxmenu\ninsmod png\nset gfxmode=auto\nterminal_output gfxterm\n${GRUB_LOOK}\nset timeout_style=menu\nset timeout=10\n# CaramOS boot menu: end"
                # Chèn sau loadfont (gfxterm cần font), hoặc lên đầu file.
                local AT_TOP=1
                grep -q '^loadfont ' "$cfg" && AT_TOP=0
                awk -v block="$GRUB_BLOCK" -v top="$AT_TOP" '
                    NR == 1 && top { print block }
                    { print }
                    !top && !done && /^loadfont / { print block; done = 1 }
                ' "$cfg" > "$cfg.caramos"
                cat "$cfg.caramos" > "$cfg"
                rm -f "$cfg.caramos"
            fi

            # Từ lúc chọn mục tới lúc logo động chạy, GRUB đọc vmlinuz và initrd (khoảng 100 MB, chừng nửa phút trên
            # USB chậm). Suốt lúc đó màn hình hiện logo đứng yên, đúng chỗ và đúng cỡ của khung đầu logo động
            # (loading.png, dựng bằng packages/caramos-ota/tools/khe-frames.py); nhân Linux giữ nguyên hình này tới khi
            # Plymouth vẽ tiếp. Xoá dòng cũ trước, vì make quick chạy lại trên cùng work tree.
            if [ "$cfg" = "$ISO_DIR/boot/grub/grub.cfg" ]; then
                # clear và echo: GRUB chỉ vẽ hình nền mới ra màn hình khi có chữ được in.
                local LOADING_LINE="background_image -m stretch /boot/grub/live-theme/loading.png; clear; echo"
                sed -i -e "/^[[:space:]]*echo -e '.*Đang nạp ${BRAND_NAME}, /d" -e "/live-theme\/loading\.png/d" "$cfg"
                sed -i "s#^\([[:space:]]*\)\(linux[[:space:]]\+/casper/vmlinuz\)#\1${LOADING_LINE}\n\1\2#" "$cfg"
            fi

            if $IS_DEBUG; then
                sed -i '/^[[:space:]]*linux/s/\bquiet\b//g; /^[[:space:]]*linux/s/\bsplash\b//g' "$cfg"
            fi

            if [ "$cfg" = "$ISO_DIR/boot/grub/grub.cfg" ]; then
                add_english_entry "$cfg" grub
                vietnamese_entries "$cfg"
            fi

            ok "    Đã sửa: $(basename "$cfg")"
        done
    else
        warn "  → Không tìm thấy GRUB config, bỏ qua."
    fi

    local BANNER_SRC="$BOOT_SPLASH"
    local ISOLINUX_DIR
    ISOLINUX_DIR=$(find "$ISO_DIR" -maxdepth 3 -name "isolinux.bin" \
        -exec dirname {} \; 2>/dev/null | head -1)

    if [ ! -f "$BANNER_SRC" ]; then
        warn "  → Không tìm thấy $BANNER_SRC, bỏ qua boot menu background."
    elif [ -z "$ISOLINUX_DIR" ]; then
        warn "  → Không tìm thấy thư mục isolinux, bỏ qua splash."
    else
        info "  → Set syslinux splash background..."

        # Keep Mint's original gfxboot/isolinux UI. Replacing it with vesamenu
        # makes the boot menu fall back to a black text screen on the Mint ISO.
        cp "$BANNER_SRC" "$ISOLINUX_DIR/splash.png"
        ok "    Đã copy: splash.png → $ISOLINUX_DIR/"

        find "$ISOLINUX_DIR" -name "*.cfg" -type f -print0 | \
            xargs -0 sed -i '/^[[:space:]]*menu[[:space:]]\+background[[:space:]]/Id'

        local INSERT_CFG="$ISOLINUX_DIR/stdmenu.cfg"
        [ ! -f "$INSERT_CFG" ] && INSERT_CFG="$ISOLINUX_DIR/isolinux.cfg"

        if [ -f "$INSERT_CFG" ]; then
            sed -i '1i menu background splash.png' "$INSERT_CFG"
            ok "    Set MENU BACKGROUND trong: $(basename "$INSERT_CFG")"
        else
            warn "    Không tìm thấy cfg phù hợp để thêm MENU BACKGROUND."
        fi

        local MAIN_CFG="$ISOLINUX_DIR/isolinux.cfg"
        if [ -f "$MAIN_CFG" ]; then
            if ! grep -qiE '^[[:space:]]*include[[:space:]]+stdmenu\.cfg' "$MAIN_CFG"; then
                sed -i '/^[[:space:]]*include[[:space:]]\+live\.cfg/i include stdmenu.cfg' "$MAIN_CFG"
                ok "    Đã include stdmenu.cfg trong: isolinux.cfg"
            fi
            if ! grep -qiE '^[[:space:]]*menu[[:space:]]+background[[:space:]]+splash\.png' "$MAIN_CFG"; then
                sed -i '1i menu background splash.png' "$MAIN_CFG"
                ok "    Set MENU BACKGROUND trực tiếp trong: isolinux.cfg"
            fi
        fi
    fi

    info "  → Giữ Plymouth để hiện loading screen CaramOS."
    ok "[2.5/7] Boot config xong."
}
