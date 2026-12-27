# xfdesktop4

Màn hình nền của bản Xfce (xfdesktop 4.18.1 của Ubuntu 24.04), đóng gói lại cho PPA của CaramOS để menu chuột phải
trên màn hình nền có **Mới ▸ Thư mục** (phiên tiếng Anh: **New ▸ Folder**), đúng các bước trong sách Tin học.

## Vì sao cần gói này

Sách Tin học dạy: chuột phải lên màn hình nền, chọn Mới, rồi Thư mục. Trình quản lý tệp (Nemo) đã có menu "Mới" với
"Thư mục" ở đầu (migration `20261118090000_files_new_menu`, `po/nemo` của caramos-ota). Màn hình nền của bản Xfce thì
khác: xfdesktop 4.18 để "Create Folder..." ngay trên menu, còn các loại tài liệu nằm trong menu con "Create Document".
Đổi chữ bằng bản dịch (`po/xfdesktop/en.po` của caramos-ota) không đổi được cách sắp xếp menu, nên phải vá mã.

## Nguồn

- **Gói gốc:** gói nguồn `xfdesktop4` 4.18.1-1build3 của Ubuntu 24.04 trên Launchpad. `Makefile` ghim SHA-256 của
  `.dsc`, `.orig.tar.bz2` và `.debian.tar.xz` (lấy từ `.dsc` đã ký của Ubuntu).
- **`debian/`:** đúng `debian/` của Ubuntu 4.18.1-1build3 (Ubuntu không có bản vá nào), thêm `debian/patches/` và một
  mục changelog. `make ubuntu-diff` cho xem khác biệt.
- Giấy phép: GPL-2+ (như xfdesktop).

## Bản vá

- `debian/patches/caramos-new-folder-submenu.patch` (`src/xfdesktop-file-icon-manager.c`, hàm
  `xfdesktop_file_icon_manager_populate_context_menu`): chỗ của "Create Folder..." giờ là một menu con "New": đầu tiên
  "Folder" (vẫn hộp đặt tên như trước), một vạch ngăn, rồi những gì "Create Document" có (các mẫu trong
  `~/Templates`, rồi "Empty File"). "Create Launcher..." và "Create URL Link..." giữ nguyên. Menu của biểu tượng thư
  mục, tệp không có mục tạo thư mục nên không đổi. Chữ là hai chuỗi mới "_New", "_Folder"; bản vá thêm bản dịch tiếng
  Việt vào `po/vi.po` ("_Mới", "_Thư mục", như Nemo).
- `debian/patches/caramos-vietnamese.patch` (`po/vi.po`): bản dịch gốc là của xfdesktop 4.4 (2006), nên phiên tiếng Việt
  có "Trash", "File System" trên màn hình nền, "Copy", "Paste", "Move to Trash" trong menu chuột phải, và gần hết cửa sổ
  cài đặt màn hình nền là tiếng Anh. Bản vá thêm đủ chữ tiếng Việt cho những gì người dùng nhìn thấy. Chữ của dòng lệnh
  (`xfdesktop --help`) để nguyên. `make test` báo đỏ khi một chữ mới của xfdesktop chưa có tiếng Việt.
- `debian/patches/caramos-ctrl-wheel-icon-size.patch` (`src/xfdesktop-application.c`): giữ Ctrl và lăn chuột trên màn
  hình nền thì biểu tượng to ra hay nhỏ lại, như trong Tệp tin (Nemo). Mỗi nấc đổi khoảng một phần mười, từ 24 tới
  128 px. Bấm vào màn hình nền rồi thì Ctrl với +, - và 0 cũng vậy; 0 trả về cỡ của hệ thống. Cỡ nằm ở đúng mục mà cửa
  sổ cài đặt màn hình nền ghi (`/desktop-icons/icon-size`). Lăn chuột không giữ Ctrl vẫn chuyển cho trình quản lý cửa sổ.

## CaramOS 2.x (resolute)

xfdesktop 4.20 vẫn để "Create Folder..." ngay trên menu, nên bản vá vẫn cần. Nguồn gốc ở đây là gói của Mint 27
(`4.20.1-1ubuntu3+mint27`), không phải của Ubuntu, vì máy 2.x dùng bản của Mint. `series/resolute/` có SHA-256, bản vá đã
chuyển sang 4.20 (cả Ctrl và lăn chuột), bản dịch tiếng Việt có đủ các chữ mới của 4.20 (`caramos-compile-vietnamese.patch` biên dịch lại nó, vì
gói của Mint mang sẵn bản đã biên dịch) và `caramos-wallpaper.patch`: ảnh nền dựng sẵn trong chương trình là ảnh của
CaramOS thay cho ảnh của Mint. `caramos-second-screen-wallpaper.patch`: cắm thêm màn hình lần đầu thì
màn hình đó dùng luôn ảnh nền của màn hình đang có, không hiện ảnh khác. `make test` xem bản 4.18; cây nguồn 4.20 thì chạy `tests/test_vietnamese.py <cây nguồn>`.
Dựng bằng `make source SERIES=resolute`, số `4.20.1-1ubuntu3+mint27+caramos4`. Mint ưu tiên kho của mình (700), nên
máy 2.x cần luật ưu tiên của `caramos-desktop` thì mới nhận gói từ PPA.

## Dùng

```bash
make deb          # dựng .deb trong container Ubuntu 24.04 (build/*.deb)
make test         # phiên tiếng Việt không còn chữ tiếng Anh nào (cần gettext, dpkg-dev)
make source       # gói nguồn cho PPA
make upload-test  # HEAD lên PPA thử (kiểm tra, dựng, ký, gửi: tools/release/README.md)
make upload       # như trên, lên PPA chính, sau khi đã thử; hỏi gõ lại số phiên bản
make ubuntu-diff  # so debian/ với của Ubuntu
```

Khi dựng ISO bản Xfce, `scripts/packages.sh` cài `xfdesktop4` và `xfdesktop4-data` sau các gói của CaramOS: có sẵn
`build/*.deb` thì cài bản đó, không thì lấy từ PPA. Bản dựng dừng lại nếu gói vẫn là bản của Ubuntu
(`tools/build/iso_image.py check-root`), vì vậy phải đưa gói lên PPA trước khi gắn tag. Máy đã cài thì nhận bản mới qua lần kiểm tra cập nhật hằng ngày của caramos-ota (`caramos_ota/own_apps.py`
nâng gói đã cài lên đúng số ghi trong danh sách gói của bản CaramOS đang cài và không cài gói chưa có, nên bản Cinnamon
không bị đụng tới), kể cả khi tắt tự cài bản vá hệ thống. Danh sách đó được viết lại mỗi lần phát hành CaramOS, nên
bản mới của gói tới máy cùng bản CaramOS kế tiếp: sửa gói thì để mục changelog ở `UNRELEASED` cho tới lúc đó (mục 9
của [packages/README.md](../README.md)).

Phiên bản `4.18.1-1build3+caramosN` cao hơn bản của Ubuntu nên APT chọn bản trên PPA. Nếu Ubuntu ra bản cập nhật
xfdesktop4 (4.18.1-1ubuntu0.x chẳng hạn), bản đó cao hơn và thay gói này; khi đó phải dựng lại gói trên nền bản cập
nhật đó (`UBUNTU_VERSION`, các SHA-256 trong `Makefile`, `debian/`).
