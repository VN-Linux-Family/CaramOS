# xfce4-settings (chỉ cho CaramOS 2.x)

Bộ cài đặt của Xfce (xfce4-settings 4.20.1 của Ubuntu 26.04, Linux Mint 27 dùng bản này), đóng gói lại để **ô "Scale"
trong Hiển thị** gõ được số thập phân bằng tiếng Việt, và để **ảnh chụp màn hình không mất khỏi bảng nhớ tạm** (Ctrl+V, Super+V).
Máy 1.x dùng xfce4-settings 4.18, không có cả hai lỗi, nên không cần gói này.

## Vì sao cần gói này

Trong Hiển thị của bản 4.20, ô "Scale" là ô số kiểu "numeric". Ô kiểu này chỉ giữ chữ số và dấu thập phân của ngôn ngữ
máy; tiếng Việt dùng dấu phẩy, nên gõ "1.25" thành "125", bị chặn ở mức cao nhất là 10, và bấm "Apply" làm màn hình to
gấp mười. Hết mười giây đếm ngược, máy phải trả lại cách hiển thị cũ, nhưng nó trả về hồ sơ "Default", mà máy mới cài
chưa bao giờ lưu hồ sơ này, nên màn hình giữ nguyên như thế. Người dùng chỉ thoát được bằng cách đăng xuất (người thử
bản 2.0 ngày 24/12/2026 gặp hai lần).

Trong xfsettingsd của bản 4.20, phần giữ bảng nhớ tạm (của libxfce4ui 4.20.2) đọc mỗi tấm ảnh hai lần, theo hai cách, và hai
cách đó vướng nhau. Lần bấm Print đầu tiên, chương trình chụp chờ mười giây mà không có câu trả lời; từ lần thứ hai,
xfsettingsd từ chối ngay, chương trình chụp kết thúc và tấm ảnh mất theo: Super+V không có, Ctrl+V cũng không. Xfce đã bỏ
cách đọc thứ hai ngày 6/11/2026 (libxfce4ui 73db5028) nhưng chưa đưa vào nhánh 4.20.

## Bản vá

`debian/patches/caramos-clipboard-manager.patch` (`xfsettingsd/`): xfsettingsd mang theo phần giữ bảng nhớ tạm của libxfce4ui
với đúng bản sửa đó của Xfce. Thêm một chỗ của CaramOS: chương trình hỏi bảng nhớ tạm rồi tắt ngay thì xfsettingsd không
tắt theo (tắt là mất chủ đề, phông chữ và phím tắt cho tới khi phiên mở lại nó). Khi Ubuntu có libxfce4ui chứa 73db5028 thì bỏ bản vá này.

`debian/patches/caramos-mirror-a-smaller-display.patch` (`dialogs/display-settings/main.c`): cắm máy chiếu nhỏ hơn màn hình thì
máy chiếu chỉ hiện góc trên bên trái, và cửa sổ nhỏ "Màn hình" đã chọn sẵn "Chiếu giống nhau", nên bấm vào đó không
có gì xảy ra. Giờ bấm là hai màn hình có cùng một cỡ. `make test` thử bằng Xorg với hai màn hình giả.

`debian/patches/caramos-size-before-a-new-display.patch` (`xfsettingsd/`, `common/`): chiếu giống nhau với máy chiếu
1024x768 rồi rút dây, màn hình của máy vẫn ở 1024x768, đăng nhập lại cũng vậy, vì Xfce chỉ có một hồ sơ "Default" và đã ghi
cỡ của máy chiếu vào đó. Giờ xfsettingsd nhớ màn hình đang chạy thế nào trước khi cắm thêm, và trở lại như thế khi rút dây hay
ở lần đăng nhập sau. Người dùng tự đổi cỡ sau đó thì cỡ mới được giữ, kể cả khi đổi lúc hai màn hình đang đặt cạnh nhau. Cắm lại đúng máy chiếu ấy thì vẫn tự chiếu giống nhau.

`debian/patches/caramos-vietnamese-entries.patch` (`po/vi.po`): tên, mô tả và từ tìm kiếm tiếng Việt cho các mục trong menu
(Màn hình, Giao diện, Ứng dụng mặc định...). Mục menu lấy chữ lúc dựng gói nên phải nằm ở đây; chữ trong các cửa sổ
vẫn ở `packages/caramos-desktop/series/resolute/po/xfce4-settings`, và `debian/rules` không cài `vi.po` này để hai bản
không che nhau.

`debian/patches/caramos-display-scale.patch` (`dialogs/display-settings/`):

- ô "Scale" không còn là kiểu "numeric": GTK đọc chữ bằng `g_strtod`, nhận cả "1,25" lẫn "1.25";
- mức cao nhất là 3 thay vì 10: đủ cho mọi màn hình, và gõ nhầm vẫn còn dùng được máy;
- khi bấm "Apply", cách hiển thị đang chạy được lưu thành "Default" trước khi thử cái mới, nên hết giờ đếm ngược là
  máy trở lại đúng như trước, kể cả khi "Default" cũ là của màn hình khác hay từ lâu rồi;
- `display-dialog_ui.h` sinh lại từ `display-dialog.glade` bằng `xdt-csource`, như chế độ maintainer của Xfce làm.

## Nguồn

- **Gói gốc:** gói nguồn `xfce4-settings` 4.20.1-1ubuntu2 của Ubuntu 26.04 (resolute) trên Launchpad. `Makefile` ghim
  SHA-256 của `.orig.tar.bz2` và `.debian.tar.xz`.
- **`debian/`:** đúng `debian/` của Ubuntu (hai bản vá giữ nguyên), thêm năm bản vá, một dòng trong `debian/rules` và một mục changelog.
  `make ubuntu-diff` cho xem khác biệt.
- Giấy phép: GPL-2+ (như xfce4-settings, xem `debian/copyright`).

## Dùng

```bash
make deb     # dựng .deb trong container Ubuntu 26.04 (build/resolute/*.deb)
make test    # ô "Tỷ lệ", đếm ngược, ảnh chụp và chữ trong menu: sai với bản của Ubuntu, đúng với bản này (cần Docker)
make source  # gói nguồn
```

Bản dựng ISO Xfce của Mint 27 lấy `.deb` trong `build/resolute/`, không có thì lấy từ PPA (`scripts/local_debs.sh`). Dựng cho
noble thì `make` từ chối. Phát hành như các gói khác: `make upload-test`, rồi `make upload`.
