#!/bin/sh
CARAMOS_COLOR_LOGO="/usr/share/caramos/ascii-logo-color.ansi"
CARAMOS_ASCII_LOGO="/usr/share/caramos/ascii-logo.txt"
CARAMOS_LOGO_WIDTH=42

# Final CaramOS logo: màu 42x18.
# Không dùng `neofetch --ascii file.ansi` vì neofetch tính sai width với ANSI escape.
# Thay vào đó lấy `neofetch --stdout` rồi ghép cạnh logo, có strip ANSI để tính padding.
if [ -f "$CARAMOS_COLOR_LOGO" ] || [ -f "$CARAMOS_ASCII_LOGO" ]; then
    logo_file="$CARAMOS_COLOR_LOGO"
    [ -f "$logo_file" ] || logo_file="$CARAMOS_ASCII_LOGO"

    info_file="$(mktemp)" || exit 1
    /usr/bin/neofetch --stdout "$@" > "$info_file"

    awk -v logo_width="$CARAMOS_LOGO_WIDTH" -v info_file="$info_file" '
        function visible_len(s, t) {
            t = s
            gsub(/\033\[[0-9;]*[[:alpha:]]/, "", t)
            return length(t)
        }
        BEGIN {
            width = logo_width + 0
            info_count = 0
            while ((getline line < info_file) > 0) {
                info[++info_count] = line
            }
            close(info_file)
        }
        {
            logo[++logo_count] = $0
        }
        END {
            max = logo_count > info_count ? logo_count : info_count
            for (i = 1; i <= max; i++) {
                line = logo[i]
                pad = width - visible_len(line)
                if (pad < 0) pad = 0
                printf "%s%*s  %s\n", line, pad, "", info[i]
            }
        }
    ' "$logo_file"

    rm -f "$info_file"
    exit 0
fi

exec /usr/bin/neofetch "$@"
