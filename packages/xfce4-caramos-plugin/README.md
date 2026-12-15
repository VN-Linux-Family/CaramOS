# xfce4-caramos-plugin

Plugin thanh tác vụ Xfce của CaramOS, đóng gói cho PPA. Trên CaramOS Xfce nó gồm hai plugin trong thanh tác vụ:

- `caramos-control-center`: Control Center trong đảo phải (giữa khay hệ thống và nút Góp ý & hỗ trợ), như applet
  Control Center của bản Cinnamon. Đồng hồ và lịch âm, nút mạng/âm lượng/pin, bảng điều khiển và ô hiện mức âm lượng
  đều nằm ở đây;
- `caramos-show-desktop`: dải hẹp ở cuối thanh tác vụ để hiện màn hình nền.

## Control Center viết bằng C

Từ bản 2.0.0, Control Center viết bằng C và GTK 3 (`src/control-center/`, dựng thành `libcaramos-control-center.so`),
chạy ngay trong thanh tác vụ (`X-XFCE-Internal=true`): không còn ô XEmbed, không còn tiến trình Python riêng, và
không còn bước "chạy lại sau 3 giây". Thanh tác vụ có lỗi và tắt thì xfce4-session tự mở lại nó.

Mã không được chặn vòng lặp chính của thanh tác vụ: không gọi D-Bus đồng bộ, không `g_spawn_sync`, không vòng lặp
libpulse chặn, không `nm_client_new` (dùng `nm_client_new_async`).

Bản Python trong `caramos-ota` (`packages/caramos-ota/usr/share/caramos-ota/xfce/control-center/`) vẫn còn đó làm
mẫu đối chiếu, nhưng plugin 2.0.0 không chạy nó. Gói này vẫn phụ thuộc `caramos-ota` vì dùng chung:

- bản dịch (`po/caramos-control-center`, domain `caramos-control-center`);
- thiết lập màu nhấn (schema `net.vietnamlinuxfamily.caramos.control-center`);
- chương trình phụ nó chạy (`caramos-volume`, bộ chọn màu nhấn).

Giữ nguyên tên D-Bus `net.vietnamlinuxfamily.caramos.ControlCenter`, giao diện `org.gtk.Actions` với hai action `osd`
(tham số `output` hoặc `input`) và `toggle`.

## Dùng

```bash
make deb      # dựng .deb trong container Ubuntu 24.04 (build/*.deb)
make source   # gói nguồn cho PPA
make upload   # ký và đưa lên ppa:vietnamlinuxfamily/caram-os
```

Thư viện cần để dựng (đã ghi trong `debian/control`): `libgtk-3-dev libxfce4panel-2.0-dev libxfconf-0-dev libnm-dev
libpulse-dev libxrandr-dev libjson-glib-dev libx11-dev gettext`. Test cần thêm `xvfb xauth dbus dbus-x11 xfconf
python3`.

Chạy test (cần một màn hình; không có `DISPLAY` thì test màn hình tự bỏ qua; test cần pulseaudio cũng bỏ qua nếu
không cài):

```bash
make -C src check        # test đơn vị
make -C src check-asan   # như trên, với ASan/UBSan
```

`debian/rules` chạy `make check` khi dựng gói, kể cả trên Launchpad (không màn hình, không mạng).

Khi dựng ISO bản Xfce, `scripts/ota_bootstrap.sh` (`install_xfce_panel_plugins`) cài gói này sau caramos-ota:

- có sẵn `build/*.deb` thì cài bản đó, để dựng thử trước khi đưa gói lên PPA;
- không có thì cài từ PPA.

Vì vậy, khi phát hành bản đầu tiên có Xfce, phải đưa gói lên PPA trước khi gắn tag (cùng lúc với
`xfce4-docklike-plugin`).

## Cấu hình liên quan

- Vị trí trên thanh tác vụ:
  `config/includes.chroot.xfce/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml` (plugin-5).
- Hình dáng nút trong đảo phải: `#caramos-cc-indicator` trong
  `packages/caramos-ota/usr/share/caramos-ota/xfce/panel-islands.css`.
- Phím âm lượng chạy `caramos-volume` (đổi âm lượng bằng `wpctl`, rồi nhờ Control Center hiện mức âm lượng):
  `xfce4-keyboard-shortcuts.xml` cùng thư mục với `xfce4-panel.xml`.
- nm-applet vẫn chạy để hỏi mật khẩu Wi-Fi và VPN, nhưng ẩn biểu tượng, vì mạng đã hiện trên nút Control Center:
  `config/includes.chroot.xfce/etc/dconf/db/local.d/03-caramos-xfce-nm-applet`.

Test: `tests/` của gói này (C), và `packages/caramos-ota/tests/test_xfce_panel_islands.py`.
