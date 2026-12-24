# xfce4-taskmanager (chỉ cho CaramOS 2.x)

Quản lý tác vụ của Xfce (xfce4-taskmanager 1.5.8 của Ubuntu 26.04, Linux Mint 27 dùng bản này), đóng gói lại để danh sách
**không còn đầy "bwrap"** và **mọi chữ đều là tiếng Việt**.

## Vì sao cần gói này

Từ Ubuntu 26.04, chương trình nào mở ảnh cũng nhờ glycin đọc giúp. Mỗi tấm ảnh có một "bwrap" và một bộ đọc ảnh chạy trong đó,
khoảng một phút sau mới tắt. Mở một thư mục ảnh là danh sách có thêm 5 đến 30 dòng "bwrap" (Tệp tin vẽ ảnh thu nhỏ cũng bằng
cách này), người dùng xếp theo tên thì gần như không thấy gì khác. Trên CaramOS 1.x không có chuyện này.

Bản tiếng Việt của Xfce làm từ năm 2014, chỉ có 23 trong 80 câu: menu chuột phải của một tiến trình, câu hỏi trước khi kết
thúc, phần cài đặt đều là tiếng Anh. Bản 1.5.7 trên máy 1.x cũng vậy; ở đó cách chữa rẻ hơn là thêm chữ vào bản dịch của
caramos-ota (`po/`), không cần dựng lại gói.

## Bản vá

- `debian/patches/caramos-picture-loaders.patch` (`src/process-tree-view.c`): dòng nào có `/glycin-` hay
  `/cinnamon-desktop-thumbnailer` trong lệnh thì không hiện. Bật "Hiện mọi tiến trình" thì vẫn thấy, và số CPU, bộ nhớ ở cuối cửa sổ vẫn tính cả chúng. "bwrap" của
  Flatpak hay của chương trình khác không bị giấu.
- `debian/patches/caramos-vietnamese.patch` (`po/vi.po`): đủ 80 câu. `debian/rules` xóa `vi.gmo` có sẵn trong gói nguồn, nếu không gói sẽ mang bản dịch cũ.

Các tên cột quen thuộc (PID, PPID, VSZ, RSS, UID, CPU) giữ nguyên.

## Nguồn

- **Gói gốc:** gói nguồn `xfce4-taskmanager` 1.5.8-1build1 của Ubuntu 26.04 (resolute) trên Launchpad. `Makefile` ghim
  SHA-256 của `.orig.tar.bz2` và `.debian.tar.xz`.
- **`debian/`:** đúng `debian/` của Ubuntu, thêm hai bản vá, bước xóa `vi.gmo` cũ trong `debian/rules` và một mục changelog. `make ubuntu-diff` cho xem khác biệt.
- Giấy phép: GPL-2+ (như xfce4-taskmanager, xem `debian/copyright`).

## Dùng

```bash
make deb     # dựng .deb trong container Ubuntu 26.04 (build/resolute/*.deb)
make test    # danh sách và chữ: sai với bản của Ubuntu, đúng với bản này (cần Docker)
make source  # gói nguồn
```

Bản dựng ISO Xfce của Mint 27 lấy `.deb` trong `build/resolute/`, không có thì lấy từ PPA (`scripts/local_debs.sh`). Dựng cho
noble thì `make` từ chối. Phát hành như các gói khác: `make upload-test`, rồi `make upload`.
