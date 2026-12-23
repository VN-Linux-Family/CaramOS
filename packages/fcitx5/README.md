# fcitx5

fcitx5 5.1.7 của Ubuntu 24.04 (`5.1.7-1build3`) thêm hai bản vá, đóng gói cho PPA của CaramOS thành
`5.1.7-1build3+caramos2`:

- khay hệ thống hiện đúng bộ gõ đang dùng (chữ V của Lotus) ngay từ lúc đăng nhập (từ `+caramos1`);
- đổi chủ đề hay bộ biểu tượng (nút Chế độ tối chẳng hạn) không còn làm cả màn hình đứng 25 giây (`+caramos2`).

## Lỗi

Trên bản Cinnamon, ngay sau khi đăng nhập, biểu tượng bộ gõ ở khay là chữ "A" (biểu tượng bàn phím), dù Lotus đã bật
và gõ Telex vẫn ra tiếng Việt. Bấm vào một ô nhập chữ thì nó mới thành "V". Bấm vào chữ "A" để bật tiếng Việt thì lại
tắt tiếng Việt thật (fcitx chuyển sang `keyboard-us`).

Nguyên nhân nằm trong fcitx5 (vẫn còn ở nhánh master của upstream, tháng 11/2026):

- Khay X11 (`XCBTrayWindow::paint`, khay mà Cinnamon hiện) vẽ biểu tượng của `lastFocusedInputContext()`: chỉ ô nhập
  chữ **đang** có con trỏ. Không ô nào có con trỏ (lúc mới đăng nhập, khi đang ở màn hình nền hay panel) thì nó vẽ
  `input-keyboard`. Menu của khay trong cùng tệp thì dùng `mostRecentInputContext()`, hàm có tính đến trạng thái dùng
  chung (`ShareInputState=All` của CaramOS).
- `ClassicUI::uiForInputContext()` bỏ qua sự kiện của ô không có con trỏ, nên đổi bộ gõ lúc không ô nào có con trỏ
  (bấm vào khay, chọn trong menu, D-Bus) thì khay không vẽ lại.

Thử sửa từ phía Cinnamon (cho ô nhập của chính Cinnamon nhận rồi nhả con trỏ lúc đăng nhập) không giữ được: mỗi lần
khay vẽ lại mà không có ô nào có con trỏ thì nó quay về "A".

## Bản vá 1: chữ V ở khay

`caramos-tray-icon-without-focus.patch` (DEP-3), hai chỗ:

1. `src/ui/classic/xcbtraywindow.cpp`: `paint()` dùng `mostRecentInputContext()`.
2. `src/ui/classic/classicui.cpp`: sự kiện đổi bộ gõ lúc không ô nào có con trỏ vẽ lại khay ở mọi màn hình.

Đã thử trên máy ảo CaramOS 1.5.0 (Cinnamon): đăng nhập là thấy "V"; bấm thì thành "A" (tiếng Anh thật), bấm lần nữa
về "V"; gõ "vieejt" ra "việt".

## Bản vá 2: không đứng máy khi đổi chủ đề

Trên bản Cinnamon, bật hay tắt Chế độ tối, đổi chủ đề hay bộ biểu tượng thì có lúc cả màn hình đứng im khoảng 25 giây
(3 trong 8 lần bấm nút Chế độ tối trên máy ảo CaramOS 1.5.4). Tùy biến giao diện (caramos-looks) gặp lỗi này ở khoảng
một nửa số lần đổi giao diện.

Chuỗi nguyên nhân:

1. Đổi chủ đề làm XSETTINGS đổi. `XCBUI::readXSettings()` (`src/ui/classic/xcbui.cpp`) **grab X server**, đọc
   XSETTINGS rồi gọi `xcb_ungrab_server()`. Lệnh nhả chỉ nằm trong bộ đệm của XCB, đến khi vòng sự kiện của fcitx5
   flush mới được gửi đi (upstream bỏ các lệnh flush tay từ 2024, vẫn vậy ở master tháng 12/2026).
2. Trước lúc đó fcitx5 hỏi Lotus icon khay. Lotus (`fcitx5-lotus` 7.0/7.1, `LotusEngine::isDarkMode`) chạy
   `dbus-send ... org.freedesktop.portal.Settings.ReadOne color-scheme` bằng `popen` và đứng chờ.
3. Portal hỏi `xdg-desktop-portal-xapp`. Đây là chương trình X, nên không chạy được khi X server đang bị grab. Cinnamon
   và mọi chương trình X khác cũng vậy.
4. 25 giây sau portal bỏ cuộc, `dbus-send` trả về, fcitx5 chạy tiếp, flush, và mọi thứ chạy lại.

Bằng chứng trên máy ảo: lúc Cinnamon đứng, `xprop -root` cũng treo; `dbus-monitor` thấy `ReadOne` của `dbus-send`
(con của `fcitx5`) chờ 25,0 giây, `impl.portal.Settings.Read` của xapp trả lời sau 25,1 giây, `org.Cinnamon.Eval` sau
25,4 giây. Tắt fcitx5, hoặc đặt màu icon Lotus cố định (`IconTheme=Dark`, Lotus không hỏi portal nữa), thì không lần nào
đứng.

`caramos-xsettings-ungrab-at-once.patch` (DEP-3) thêm `xcb_flush(conn_)` ngay sau hai lệnh `xcb_ungrab_server()` của
`XCBUI` (`refreshManager()` và `readXSettings()`), nên X server được nhả trước khi việc khác chạy.

## CaramOS 2.x (resolute)

fcitx5 5.1.19 của Ubuntu 26.04 vẫn còn cả hai lỗi, nên hai bản vá được giữ và áp nguyên vẹn. Phần riêng nằm ở
`series/resolute/recipe.mk`; dựng bằng `make source SERIES=resolute`, số `5.1.19-1caramos1`. Bản cập nhật bảo mật của
Ubuntu (`5.1.19-1ubuntu0.1`) xếp trên số này và thay gói; khi đó làm lại như mục "Khi Ubuntu cập nhật fcitx5".
`tools/ubuntu-check.py` hiện chỉ theo dõi noble.

## Dựng và đưa lên PPA

```
make source   # nguồn của Ubuntu 5.1.7-1build3 + bản vá → build/*.dsc, build/*_source.changes (Docker ubuntu:24.04)
make deb      # các gói .deb từ nguồn đó, để thử trên máy ảo → build/debs/
make upload-test  # HEAD lên PPA thử (kiểm tra, dựng, ký, gửi: tools/release/README.md)
make upload       # như trên, lên PPA chính, sau khi đã thử; hỏi gõ lại số phiên bản
```

`libclassicui.so` nằm trong gói `fcitx5-modules`.

## Đến máy người dùng

caramos-ota chỉ tự cài chính nó và các gói do migration chỉ định. Migration
`20261125090000_fcitx5_tray_shows_input_method` đưa `+caramos1` tới máy, migration
`20261209200000_fcitx5_no_freeze_at_theme_change` đưa `+caramos2` (cả hai chỉ bản Cinnamon). Chúng nâng các gói fcitx5
đang có trên máy lên bản này, không cài thêm gói nào và giữ dấu "cài tự động" của chúng. ISO Cinnamon mới lấy nó từ
cùng các migration; `scripts/customize.sh` dừng build nếu `fcitx5-modules` cũ hơn `+caramos2`.

## Khi Ubuntu cập nhật fcitx5

Bản cập nhật của Ubuntu (`5.1.7-1ubuntu0.x`) xếp trên `5.1.7-1build3+caramos2`, nên apt sẽ thay gói này bằng gói của
Ubuntu và hai lỗi trên quay lại. Khi đó dựng lại gói này trên bản của Ubuntu: sửa `UBUNTU_VERSION` và `VERSION` trong
`Makefile`, kiểm tra các bản vá còn áp được, `make upload`, rồi đổi `FIXED_VERSION` của migration trong một migration
mới.

Mỗi thứ Hai, workflow `.github/workflows/fcitx5-ubuntu.yml` chạy `tools/ubuntu-check.py`: Ubuntu có fcitx5 mới hơn `UBUNTU_VERSION` thì nó mở issue "fcitx5 của Ubuntu có bản mới".
