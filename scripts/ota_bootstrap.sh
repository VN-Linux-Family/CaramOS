#!/bin/bash
# Dựng .deb của caramos-ota và của App Center. local_debs.sh và hai workflow của GitHub dùng hai hàm này.

# Mọi bản dựng từ nhánh caramos-1.7-packages là bản thử (thiết kế 4.8): gói được dựng trong một bản sao của repo đã
# đóng số <gốc>~test<N>-0caramos1 (tools/build/stamp_test_build.py --auto, N lấy từ CARAMOS_TEST_N, mặc định 0), không
# bao giờ ghi vào changelog của cây làm việc. Từ 1.7.0, caramos-ota không còn thấp hơn <gốc>~ nên bản sao không bị đóng
# số. File .deb được chép về packages/caramos-ota/dist-testkit/ như trước.
build_caramos_ota_deb() {
    local ota_dir="$SCRIPT_DIR/packages/caramos-ota"
    local dist_dir="$ota_dir/dist-testkit"
    local stamp_tool="$SCRIPT_DIR/tools/build/stamp_test_build.py"
    local tree deb

    if [ ! -x "$ota_dir/tools/caramos-ota-testkit.sh" ]; then
        error "Không tìm thấy OTA testkit: $ota_dir/tools/caramos-ota-testkit.sh"
    fi
    if [ ! -f "$stamp_tool" ]; then
        error "Không tìm thấy công cụ đóng số bản thử: $stamp_tool"
    fi

    tree="$(mktemp -d)" || error "Không tạo được thư mục tạm để dựng caramos-ota"
    info "  → Đóng số bản thử cho caramos-ota trong bản sao $tree..." >&2
    # -B: không để lại __pycache__ (của root, khi chạy bằng sudo) trong packages/caramos-ota.
    if ! python3 -I -B "$stamp_tool" --repo "$SCRIPT_DIR" --out "$tree" --package caramos-ota --auto >&2; then
        rm -rf "$tree"
        error "Không đóng số được bản thử của caramos-ota (tools/build/stamp_test_build.py)"
    fi

    info "  → Build package caramos-ota để nhúng vào ISO..." >&2
    if ! (cd "$tree/packages/caramos-ota" && ./tools/caramos-ota-testkit.sh build-deb) >&2; then
        rm -rf "$tree"
        error "Build caramos-ota .deb thất bại. Cài build deps rồi chạy lại: sudo apt install build-essential debhelper"
    fi

    deb="$(find "$tree/packages/caramos-ota/dist-testkit" -maxdepth 1 -type f -name 'caramos-ota_*.deb' | sort | tail -n 1)"
    if [ -z "$deb" ] || [ ! -f "$deb" ]; then
        rm -rf "$tree"
        error "Build caramos-ota .deb thất bại: không tìm thấy file trong $tree/packages/caramos-ota/dist-testkit"
    fi

    # Không chép được thì phải dừng: .deb của lần dựng trước có cùng tên và sẽ bị dùng thay.
    if ! { mkdir -p "$dist_dir" && rm -f "$dist_dir"/caramos-ota_*.deb && cp -f "$deb" "$dist_dir/"; }; then
        rm -rf "$tree"
        error "Không ghi được vào $dist_dir. Nếu thư mục này thuộc về root sau một lần dựng bằng sudo, hãy chạy: sudo chown -R --reference='$ota_dir' '$dist_dir'"
    fi
    rm -rf "$tree"
    # Dựng bằng sudo thì trả lại cho người dựng, để lần sau không có sudo vẫn ghi được.
    [ "$(id -u)" != 0 ] || chown --reference="$ota_dir" "$dist_dir" "$dist_dir/${deb##*/}" || true
    printf '%s\n' "$dist_dir/${deb##*/}"
}

build_caramos_app_center_deb() {
    local app_dir="$SCRIPT_DIR/packages/caramos-app-center"

    # Repo riêng VN-Linux-Family/CaramOS-app-center, gắn vào đây bằng git submodule.
    if [ ! -f "$app_dir/Makefile" ]; then
        error "Thiếu App Center ($app_dir). Chạy: git submodule update --init packages/caramos-app-center"
    fi

    info "  → Build package caramos-app-center để nhúng vào ISO..." >&2
    if ! make -C "$app_dir" build >&2; then
        error "Build caramos-app-center .deb thất bại. Cài build deps rồi chạy lại: sudo apt install build-essential debhelper gettext"
    fi

    local deb
    deb="$(find "$app_dir/dist" -maxdepth 1 -type f -name 'caramos-app-center_*.deb' | sort | tail -n 1)"
    if [ -z "$deb" ] || [ ! -f "$deb" ]; then
        error "Build caramos-app-center .deb thất bại: không tìm thấy file trong $app_dir/dist"
    fi

    printf '%s\n' "$deb"
}
