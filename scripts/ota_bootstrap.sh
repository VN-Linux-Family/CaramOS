#!/bin/bash
# Build/install bundled CaramOS OTA inside the ISO rootfs and run migrations.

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

packaged_caramos_product_version() {
    PYTHONPATH="packages/caramos-ota/usr/lib/python3/dist-packages" python3 - <<'PY'
from caramos_ota.release_metadata import PRODUCT_VERSION

print(PRODUCT_VERSION)
PY
}

install_caramos_ota_and_run_migrations() {
    local deb="$1"
    local app_center_deb="$2"
    local target_version
    local from_version
    target_version="$(packaged_caramos_product_version)"
    from_version="${CARAMOS_MIGRATION_BASE_VERSION:-1.0.1}"

    # Cài hai gói cùng lúc để Recommends: caramos-app-center của caramos-ota dùng bản vừa build, không lấy từ PPA.
    info "  → Cài caramos-ota và caramos-app-center vào ISO rootfs..."
    cp "$deb" "$WORK_DIR/squashfs/tmp/caramos-ota-local.deb"
    cp "$app_center_deb" "$WORK_DIR/squashfs/tmp/caramos-app-center-local.deb"
    chroot "$WORK_DIR/squashfs" /bin/bash -c '
        set -e
        export DEBIAN_FRONTEND=noninteractive
        APT_LOCK_TIMEOUT="${APT_LOCK_TIMEOUT:-600}"
        apt-get -o DPkg::Lock::Timeout="$APT_LOCK_TIMEOUT" install -y /tmp/caramos-ota-local.deb /tmp/caramos-app-center-local.deb
        rm -f /tmp/caramos-ota-local.deb /tmp/caramos-app-center-local.deb
        command -v caramos-ota
        command -v caramos-ota-notifier
        command -v caramos-ota-update
        command -v caramos-app-center
    '
    ok "Đã cài caramos-ota và caramos-app-center vào ISO rootfs."

    # Always invoke updater: same-release timestamp migrations may still be pending.
    info "  → Chạy OTA migrations trong ISO rootfs: $from_version -> $target_version"
    CARAMOS_VERSION="$from_version" TARGET_VERSION="$target_version" \
    chroot "$WORK_DIR/squashfs" /bin/bash -c '
        set -e
        caramos-ota-update --from "$CARAMOS_VERSION" --target "$TARGET_VERSION" --dry-run
        caramos-ota-update --from "$CARAMOS_VERSION" --target "$TARGET_VERSION"
    '
    ok "OTA migrations đã chạy xong trong ISO rootfs tới $target_version."
}

# Hook 0170 tải Cinnamenu từ nhánh master của cinnamon-spices lúc build. Các bản vá Start Menu là migration, và
# migration để nguyên một Cinnamenu nó không nhận ra (đúng như phải làm trên máy người dùng), nên một Cinnamenu
# mới của upstream sẽ vào ISO mà không có bản vá. Dừng build thay vì phát hành Start Menu thiếu bản vá.
verify_start_menu_fixes() {
    local applet_dir="$WORK_DIR/squashfs/usr/share/cinnamon/applets/Cinnamenu@json"
    local cinnamon_version
    [ -d "$applet_dir" ] || return 0
    cinnamon_version="$(chroot "$WORK_DIR/squashfs" dpkg-query -W -f='${Version}' cinnamon 2>/dev/null || true)"
    info "  → Kiểm tra bản vá Start Menu (Cinnamenu) trong ISO rootfs..."
    if ! PYTHONPATH="$SCRIPT_DIR/packages/caramos-ota/usr/lib/python3/dist-packages" \
        python3 - "$applet_dir" "$cinnamon_version" <<'PY'
import importlib
import json
import re
import sys
from pathlib import Path

root, cinnamon = Path(sys.argv[1]), sys.argv[2]
# migration id: (the file of the loaded folder it patches, what the fix does)
FIXES = {
    "20261105120100_search_menu_while_composing": ("applet.js", "search while an input method composes a word"),
    "20261105120200_start_menu_file_search_without_freeze": ("applet.js", "file search without freezing the desktop"),
    "20261111090000_start_menu_ctrl_scroll_icon_size": ("appsview.js", "Ctrl + mouse wheel resizes the app icons"),
    "20261216100100_start_menu_caramos_first": ("categoriesview.js", "the CaramOS folder first, also in a saved order"),
}


def version(text):
    return tuple(int(part) for part in re.findall(r"\d+", text)[:3])


# The folder Cinnamon loads for a multiversion applet: the highest version folder not newer than Cinnamon.
loaded = root
metadata = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
if metadata.get("multiversion"):
    folders = [path for path in root.iterdir()
               if path.is_dir() and re.fullmatch(r"[1-9]\d*\.\d+(\.\d+)?", path.name)
               and (not cinnamon or version(path.name) <= version(cinnamon))]
    if folders:
        loaded = max(folders, key=lambda path: version(path.name))
def text(name):
    path = loaded / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


missing = [f"{migration_id} ({what}, {name})" for migration_id, (name, what) in FIXES.items()
           if importlib.import_module(f"caramos_ota_update.migrations.{migration_id}.migration").MARKER not in text(name)]
if missing:
    print(f"{loaded} (Cinnamon {cinnamon or '?'}) lacks: " + "; ".join(missing))
    sys.exit(1)
print(f"{loaded} (Cinnamon {cinnamon or '?'}) has the CaramOS Start Menu fixes")
PY
    then
        error "Cinnamenu tải về không nhận bản vá Start Menu của CaramOS. Sửa các migration trên cho bản Cinnamenu mới, hoặc ghim hook 0170 vào commit cinnamon-spices đã test."
    fi
    ok "Start Menu có đủ bản vá của CaramOS."
}

# Bản Xfce: hai plugin thanh tác vụ do CaramOS dựng và đưa lên PPA. Docklike (xfce4-docklike-plugin) là đảo giữa:
# Ubuntu 24.04 không có gói này. xfce4-caramos-plugin là chỗ của Control Center (của caramos-ota) ở đảo phải.
# xfdesktop4 và xfdesktop4-data: màn hình nền của Ubuntu dựng lại với bản vá "New ▸ Folder" (packages/xfdesktop4);
# bản +caramos cao hơn bản của Ubuntu có sẵn trong ISO Mint, nên apt-get install nâng nó lên bản của PPA.
# Nguồn PPA vào ISO cùng caramos-ota, nên bước này chạy sau.
# Có .deb dựng sẵn (make -C packages/<thư mục> deb) thì cài bản đó, để dựng thử trước khi gói lên PPA.
install_xfce_panel_plugins() {
    local entry dir name arch deb plugin_want plugin_have
    local -a local_debs=() from_ppa=()
    # <thư mục trong packages/>:<gói>:<kiến trúc trong tên .deb>
    for entry in xfce4-docklike-plugin:xfce4-docklike-plugin:amd64 xfce4-caramos-plugin:xfce4-caramos-plugin:amd64 \
        xfdesktop4:xfdesktop4:amd64 xfdesktop4:xfdesktop4-data:all; do
        IFS=: read -r dir name arch <<<"$entry"
        deb="$(find "$SCRIPT_DIR/packages/$dir/build" -maxdepth 1 -type f -name "${name}_*_${arch}.deb" \
            2>/dev/null | sort | tail -n 1)"
        if [ -n "$deb" ]; then
            info "  → Cài $name từ $deb..."
            cp "$deb" "$WORK_DIR/squashfs/tmp/$name-local.deb"
            local_debs+=("/tmp/$name-local.deb")
        else
            info "  → Cài $name từ PPA CaramOS..."
            from_ppa+=("$name")
        fi
    done
    chroot "$WORK_DIR/squashfs" /bin/bash -s -- "${#from_ppa[@]}" "${local_debs[@]}" "${from_ppa[@]}" <<'CHROOT'
set -e
export DEBIAN_FRONTEND=noninteractive
lock="-o DPkg::Lock::Timeout=${APT_LOCK_TIMEOUT:-600}"
n_ppa="$1"; shift
if [ "$n_ppa" -gt 0 ]; then
    apt-get $lock update
fi
apt-get $lock install -y "$@"
rm -f /tmp/*-local.deb
CHROOT
    chroot "$WORK_DIR/squashfs" test -f /usr/share/xfce4/panel/plugins/docklike.desktop \
        || error "Thiếu Docklike (xfce4-docklike-plugin): thanh tác vụ bản Xfce sẽ không có đảo giữa."
    chroot "$WORK_DIR/squashfs" test -f /usr/share/xfce4/panel/plugins/caramos-control-center.desktop \
        || error "Thiếu xfce4-caramos-plugin: thanh tác vụ bản Xfce sẽ không có Control Center."
    # xfce4-panel.xml của ISO có plugin Hiện màn hình nền (caramos-show-desktop, xfce4-caramos-plugin từ 1.1.0).
    chroot "$WORK_DIR/squashfs" test -f /usr/share/xfce4/panel/plugins/caramos-show-desktop.desktop \
        || error "xfce4-caramos-plugin cũ hơn 1.1.0: thanh tác vụ bản Xfce sẽ báo thiếu plugin Hiện màn hình nền."
    # Launchpad nhận nguồn xong có khi vài giờ sau mới dựng, trong lúc đó PPA vẫn đưa bản cũ. Bản 1.6.0 dựng thử ngày
    # 22/12 có plugin 2.0.0, nên menu Start và khay của CaramOS Looks không hiện: plugin trong ISO phải đủ mới.
    plugin_want="$(sed -n '1s/.*(\(.*\)).*/\1/p' "$SCRIPT_DIR/packages/xfce4-caramos-plugin/debian/changelog")"
    plugin_have="$(chroot "$WORK_DIR/squashfs" dpkg-query -W -f='${Version}' xfce4-caramos-plugin)"
    dpkg --compare-versions "$plugin_have" ge "$plugin_want" \
        || error "xfce4-caramos-plugin trong ISO là $plugin_have, cần $plugin_want. Đợi Launchpad dựng xong rồi chạy lại, hoặc dựng .deb (make -C packages/xfce4-caramos-plugin deb)."
    # Khi PPA chưa có xfdesktop4 của CaramOS, apt-get giữ bản của Ubuntu mà không báo lỗi: kiểm tra phiên bản.
    chroot "$WORK_DIR/squashfs" /bin/bash -c 'for p in xfdesktop4 xfdesktop4-data; do
            dpkg --compare-versions "$(dpkg-query -W -f="\${Version}" "$p")" ge 4.18.1-1build3+caramos1 || exit 1
        done' \
        || error "xfdesktop4 vẫn là bản của Ubuntu: màn hình nền bản Xfce sẽ không có New ▸ Folder. Đưa packages/xfdesktop4 lên PPA (make -C packages/xfdesktop4 source upload) hoặc dựng .deb (make -C packages/xfdesktop4 deb)."
    ok "Đã cài Docklike, Control Center của CaramOS cho thanh tác vụ và màn hình nền có New ▸ Folder."
}

step_ota_bootstrap() {
    local deb app_center_deb
    deb="$(build_caramos_ota_deb)"
    app_center_deb="$(build_caramos_app_center_deb)"
    install_caramos_ota_and_run_migrations "$deb" "$app_center_deb"
    # Start Menu (Cinnamenu) chỉ có ở bản Cinnamon; các plugin thanh tác vụ của CaramOS chỉ có ở bản Xfce.
    if [ "${MINT_EDITION:-cinnamon}" = cinnamon ]; then
        verify_start_menu_fixes
    else
        install_xfce_panel_plugins
    fi
}
