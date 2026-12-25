#!/bin/bash
# Dựng các gói .deb của CaramOS mà một ISO cần, rồi xếp vào một kho apt cục bộ (tools/build/local_repo.py).
# Không cần root. Nạp config.sh, utils.sh và ota_bootstrap.sh trước tệp này.

# build.sh đặt SCRIPT_DIR; ở nơi khác (Docker, desktop-piuparts.yml) thì lấy thư mục gốc của repo chứa tệp này.
SCRIPT_DIR="${SCRIPT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"

# build_local_debs <cinnamon|xfce> <thư mục> [--without-app-center]
#
# <thư mục> phải chưa có hoặc đang trống. Xong việc, nó là một kho apt có caramos-ota, sáu gói của caramos-desktop,
# caramos-artwork, caramos-app-center và, với xfce, các gói đã dựng sẵn trong packages/{xfce4-caramos-plugin,
# caramos-gtk-trim,xfce4-docklike-plugin,xfce4-panel,xfce4-settings,xfce4-taskmanager,xfdesktop4}/build/. Có lỗi ở bước nào thì dừng ở bước đó và không tạo kho.
#
#   CARAMOS_NOCHECK=1       không chạy test khi dựng gói
#   CARAMOS_TEST_N=<n>      số của bản thử (mặc định 0; xem tools/build/stamp_test_build.py)
#   CARAMOS_ARTWORK_DEB=…   dùng .deb caramos-artwork có sẵn; đường dẫn tương đối tính từ thư mục gốc của repo
#
# Chạy trong shell con: `exit` của error và trap ở đây không đụng tới build.sh. Shell con không dừng theo `set -e` khi
# hàm được gọi trong if hoặc trước ||, nên lệnh nào cũng tự kiểm tra lỗi.
build_local_debs() (
    edition="${1:-}" out="${2:-}" app_center=yes
    case "$edition" in
        cinnamon|xfce) ;;
        *) error "build_local_debs: phiên bản phải là cinnamon hoặc xfce, không phải '$edition'" ;;
    esac
    [ -n "$out" ] || error "build_local_debs: thiếu thư mục cho kho .deb"
    shift 2
    for option in "$@"; do
        case "$option" in
            --without-app-center) app_center=no ;;
            *) error "build_local_debs: không có tùy chọn $option" ;;
        esac
    done
    # CARAMOS_DEBS_DIR=<thư mục>: các gói đã dựng sẵn cho đúng bản Ubuntu của ảnh, không dựng gì ở đây. Dùng khi PPA chưa có gói
    # nào cho bản Ubuntu đó (ISO thử của 2.0 trước lần tải lên đầu tiên).
    if [ -n "${CARAMOS_DEBS_DIR:-}" ]; then
        python3 -I "$SCRIPT_DIR/tools/build/local_repo.py" write "$out" "$CARAMOS_DEBS_DIR"/*.deb >/dev/null ||
            error "Không tạo được kho .deb ở $out từ $CARAMOS_DEBS_DIR"
        ok "Kho .deb lấy từ $CARAMOS_DEBS_DIR"
        exit 0
    fi
    # Những gì có thể sai thì xem trước, đừng để dựng hơn chục phút rồi mới báo.
    out="$(realpath -m -- "$out")" || error "Không đọc được đường dẫn $out"
    if [ -e "$out" ] && [ -n "$(ls -A "$out")" ]; then
        error "$out đã có nội dung. Kho .deb cần một thư mục mới hoặc trống, để không lẫn gói cũ."
    fi
    if [ "$app_center" = yes ] && [ ! -f "$SCRIPT_DIR/packages/caramos-app-center/Makefile" ]; then
        error "Thiếu App Center. Chạy: git submodule update --init packages/caramos-app-center"
    fi

    work="$(mktemp -d)" || error "Không tạo được thư mục tạm để dựng .deb"
    trap 'rm -rf "$work"' EXIT
    debs="$work/debs"
    mkdir "$debs" || exit 1
    if [ "${CARAMOS_NOCHECK:-}" = 1 ]; then
        export DEB_BUILD_OPTIONS="${DEB_BUILD_OPTIONS:+$DEB_BUILD_OPTIONS }nocheck"
    fi

    [ -z "${CARAMOS_ARTWORK_DEB:-}" ] || take_given_artwork || exit 1
    [ "$edition" != xfce ] || take_xfce_debs || exit 1
    # Hai hàm của ota_bootstrap.sh in đường dẫn .deb, khi lỗi thì in lời báo lỗi, đều ra stdout.
    deb="$(build_caramos_ota_deb)" || { printf '%s\n' "$deb" >&2; exit 1; }
    cp "$deb" "$debs/" || exit 1
    build_desktop_debs || exit 1
    if [ "$app_center" = yes ]; then
        # App Center dựng ngay trong thư mục của nó và để kết quả cả ở thư mục cha: dựng trong một bản sao, để
        # packages/ không đổi (chạy bằng sudo thì các tệp đó còn thuộc về root).
        mkdir -p "$work/app-center/packages" &&
            cp -a "$SCRIPT_DIR/packages/caramos-app-center" "$work/app-center/packages/" || exit 1
        deb="$(SCRIPT_DIR="$work/app-center" build_caramos_app_center_deb)" || { printf '%s\n' "$deb" >&2; exit 1; }
        cp "$deb" "$debs/" || exit 1
    fi
    [ -n "${CARAMOS_ARTWORK_DEB:-}" ] || build_artwork_deb || exit 1

    python3 -I "$SCRIPT_DIR/tools/build/local_repo.py" write "$out" "$debs"/*.deb >/dev/null ||
        error "Không tạo được kho .deb ở $out"
    ok "Kho .deb của CaramOS cho bản $edition: $out"
    printf '  %s\n' "$out"/*.deb | sed 's|/.*/||'
)

# Các hàm dưới đây chỉ chạy bên trong build_local_debs: chúng đọc $work và $debs, và để .deb vào $debs.

# Sáu gói của caramos-desktop, dựng trong một bản sao đã đóng số bản thử. Test của chúng là việc của pr-checks.yml.
build_desktop_debs() {
    local tree="$work/desktop" package version
    info "  → Dựng các gói của caramos-desktop..."
    python3 -I -B "$SCRIPT_DIR/tools/build/stamp_test_build.py" --repo "$SCRIPT_DIR" --out "$tree" \
        --package caramos-desktop --auto ||
        error "Không đóng số được bản thử của caramos-desktop (tools/build/stamp_test_build.py)"
    (cd "$tree/packages/caramos-desktop" &&
        DEB_BUILD_OPTIONS="${DEB_BUILD_OPTIONS:+$DEB_BUILD_OPTIONS }nocheck" dpkg-buildpackage -us -uc -b) ||
        error "Dựng caramos-desktop thất bại, xem lỗi ở trên."
    version="$(dpkg-parsechangelog -l "$tree/packages/caramos-desktop/debian/changelog" -S Version)" || return
    for package in $(sed -n 's/^Package: //p' "$tree/packages/caramos-desktop/debian/control"); do
        cp "$tree/packages/${package}_${version}_all.deb" "$debs/" ||
            error "Dựng caramos-desktop xong mà thiếu gói $package bản $version."
    done
}

# Đúng khi $1 là gói caramos-artwork còn nguyên vẹn, có phiên bản như trong changelog. Gói này không bao giờ mang số bản
# thử. Tệp bị cụt (máy tắt đột ngột) vẫn đọc được tên và phiên bản, nên phải đọc hết phần nội dung.
is_our_artwork() {
    local version
    version="$(dpkg-parsechangelog -l "$SCRIPT_DIR/packages/caramos-artwork/debian/changelog" -S Version)" || return
    [ "$(dpkg-deb -f "$1" Package Version)" = "$(printf 'Package: caramos-artwork\nVersion: %s' "$version")" ] &&
        dpkg-deb --fsys-tarfile "$1" >/dev/null
}

take_given_artwork() {
    local deb="$CARAMOS_ARTWORK_DEB"
    case "$deb" in /*) ;; *) deb="$SCRIPT_DIR/$deb" ;; esac
    [ -f "$deb" ] ||
        error "CARAMOS_ARTWORK_DEB: không có tệp $deb. Trong Docker, hãy để tệp trong repo và ghi đường dẫn tính từ đó."
    is_our_artwork "$deb" ||
        error "CARAMOS_ARTWORK_DEB: $deb không phải gói caramos-artwork nguyên vẹn, có phiên bản như trong changelog của repo."
    info "  → Dùng $deb (CARAMOS_ARTWORK_DEB)"
    cp "$deb" "$debs/"
}

# SHA-256 của mọi thứ đi vào .deb caramos-artwork: loại tệp, quyền, đường dẫn, đích của liên kết và nội dung, trừ
# debian/content-history mà chỉ công cụ phát hành đọc. Không dùng git được: trong Docker, .git của một worktree chỉ ra
# ngoài /app.
artwork_inputs_sha256() (
    set -o pipefail
    cd "$SCRIPT_DIR/packages/caramos-artwork" || exit
    find_inputs() { find debian files vendor/*.tar.xz -path debian/content-history -prune -o "$@" | LC_ALL=C sort -z; }
    { find_inputs -printf '%y %m %p %l\0' && find_inputs -type f -print0 | xargs -0 sha256sum; } |
        sha256sum | cut -d' ' -f1
)

# Dùng lại .deb trong packages/caramos-artwork/dist/ khi nó được dựng từ đúng những tệp đang có; không thì dựng rồi giữ
# ở đó.
build_artwork_deb() {
    local source="$SCRIPT_DIR/packages/caramos-artwork" tree="$work/artwork" inputs deb
    local dist="$source/dist"
    inputs="$(artwork_inputs_sha256)" || error "Không đọc được các tệp của packages/caramos-artwork"
    if [ "$(cat "$dist/inputs.sha256" 2>/dev/null)" = "$inputs" ]; then
        for deb in "$dist"/caramos-artwork_*_all.deb; do
            if is_our_artwork "$deb"; then
                info "  → Dùng lại $deb"
                cp "$deb" "$debs/"
                return
            fi
        done
    fi
    info "  → Dựng caramos-artwork, mất 5 đến 20 phút. Lần sau dùng lại, cho tới khi gói này có thay đổi..."
    mkdir -p "$tree/vendor" && cp -a "$source/debian" "$source/files" "$tree/" &&
        cp -a "$source"/vendor/*.tar.xz "$tree/vendor/" || return
    (cd "$tree" && dpkg-buildpackage -us -uc -b) || error "Dựng caramos-artwork thất bại, xem lỗi ở trên."
    cp "$work"/caramos-artwork_*_all.deb "$debs/" || return
    # inputs.sha256 ghi sau cùng: lần dựng bị ngắt giữa chừng thì lần sau dựng lại.
    rm -rf "$dist" && mkdir "$dist" && cp "$work"/caramos-artwork_*_all.deb "$dist/" &&
        printf '%s\n' "$inputs" > "$dist/inputs.sha256" || return
    # `make -C packages/caramos-artwork test` xóa dist/ mà không có sudo. Không đổi được chủ thì .deb vẫn dùng được.
    [ "$(id -u)" != 0 ] || chown -R --reference="$source" "$dist" || true
}

# Các gói này của bản Xfce cần nhiều gói -dev nên không dựng ở đây: gói đã phát hành thì apt lấy từ PPA, gói đang sửa thì người
# dựng tự chạy make deb. Bản dựng cho Ubuntu 26.04 (resolute) nằm trong build/resolute/ với số riêng (packages/series.mk),
# nên .deb của Mint 22.3 không lọt vào ảnh Mint 27. Kho cục bộ được ưu tiên hơn PPA, nên .deb của một bản khác trong build/ không được vào kho.
take_xfce_debs() {
    local name source version distribution deb found folder=build make_deb=deb
    [ "$UBUNTU_SERIES" = noble ] || { folder="build/$UBUNTU_SERIES" make_deb="deb SERIES=$UBUNTU_SERIES"; }
    local -a names=(xfce4-caramos-plugin caramos-gtk-trim xfce4-docklike-plugin xfce4-panel xfdesktop4)
    # Hai gói chỉ dành cho Mint 27: bản của Mint 22.3 không có những lỗi mà chúng chữa.
    [ "$UBUNTU_SERIES" = noble ] || names+=(xfce4-settings xfce4-taskmanager)
    for name in "${names[@]}"; do
        source="$SCRIPT_DIR/packages/$name"
        if [ "$UBUNTU_SERIES" = noble ]; then
            version="$(dpkg-parsechangelog -l "$source/debian/changelog" -S Version)"
        else
            # Gói không gọi series.mk chỉ dành cho Mint 22.3.
            grep -q '^include .*series\.mk$' "$source/Makefile" || continue
            version="$(set -o pipefail; make -s -C "$source" print-version SERIES="$UBUNTU_SERIES" | cut -d' ' -f2)"
        fi && distribution="$(dpkg-parsechangelog -l "$source/debian/changelog" -S Distribution)" || return
        found=no
        # packages/ubuntu-source.mk (xfdesktop4, xfce4-panel, xfce4-docklike-plugin cho resolute) để .deb trong debs/.
        for deb in "$source/$folder"/*.deb "$source/$folder"/debs/*.deb; do
            [ -f "$deb" ] || continue
            if [ "$(dpkg-deb -f "$deb" Version)" = "$version" ]; then
                info "  → Dùng $deb, bản $version, dựng lúc $(date -r "$deb" '+%H:%M %d/%m/%Y')"
                cp "$deb" "$debs/" || return
                found=yes
            else
                warn "Bỏ qua $deb: không phải bản $version của $name lúc này."
            fi
        done
        if [ "$found" = no ] && [ "$distribution" = UNRELEASED ]; then
            error "$name $version chưa phát hành nên PPA không có. Dựng trước rồi chạy lại: make -C packages/$name $make_deb"
        fi
    done
}
