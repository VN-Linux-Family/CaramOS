# xfce4-settings (chỉ cho CaramOS 2.x)

Bộ cài đặt của Xfce (xfce4-settings 4.20.1 của Ubuntu 26.04, Linux Mint 27 dùng bản này), đóng gói lại để **ô "Scale"
trong Hiển thị** gõ được số thập phân bằng tiếng Việt. Máy 1.x dùng xfce4-settings 4.18, chọn tỉ lệ từ danh sách, nên
không cần gói này.

## Vì sao cần gói này

Trong Hiển thị của bản 4.20, ô "Scale" là ô số kiểu "numeric". Ô kiểu này chỉ giữ chữ số và dấu thập phân của ngôn ngữ
máy; tiếng Việt dùng dấu phẩy, nên gõ "1.25" thành "125", bị chặn ở mức cao nhất là 10, và bấm "Apply" làm màn hình to
gấp mười. Hết mười giây đếm ngược, máy phải trả lại cách hiển thị cũ, nhưng nó trả về hồ sơ "Default", mà máy mới cài
chưa bao giờ lưu hồ sơ này, nên màn hình giữ nguyên như thế. Người dùng chỉ thoát được bằng cách đăng xuất (người thử
bản 2.0 ngày 24/12/2026 gặp hai lần).

## Bản vá

`debian/patches/caramos-display-scale.patch` (`dialogs/display-settings/`):

- ô "Scale" không còn là kiểu "numeric": GTK đọc chữ bằng `g_strtod`, nhận cả "1,25" lẫn "1.25";
- mức cao nhất là 3 thay vì 10: đủ cho mọi màn hình, và gõ nhầm vẫn còn dùng được máy;
- khi bấm "Apply", cách hiển thị đang chạy được lưu thành "Default" trước khi thử cái mới, nên hết giờ đếm ngược là
  máy trở lại đúng như trước, kể cả khi "Default" cũ là của màn hình khác hay từ lâu rồi;
- `display-dialog_ui.h` sinh lại từ `display-dialog.glade` bằng `xdt-csource`, như chế độ maintainer của Xfce làm.

## Nguồn

- **Gói gốc:** gói nguồn `xfce4-settings` 4.20.1-1ubuntu2 của Ubuntu 26.04 (resolute) trên Launchpad. `Makefile` ghim
  SHA-256 của `.orig.tar.bz2` và `.debian.tar.xz`.
- **`debian/`:** đúng `debian/` của Ubuntu (hai bản vá giữ nguyên), thêm một bản vá và một mục changelog.
  `make ubuntu-diff` cho xem khác biệt.
- Giấy phép: GPL-2+ (như xfce4-settings, xem `debian/copyright`).

## Dùng

```bash
make deb     # dựng .deb trong container Ubuntu 26.04 (build/*.deb)
make test    # ô "Scale" bằng tiếng Việt và đếm ngược: sai với bản của Ubuntu, đúng với build/*.deb (cần Docker)
make source  # gói nguồn
```

Chưa nối vào PPA, CI hay bản dựng ISO: đó là việc của lần phát hành 2.0.
