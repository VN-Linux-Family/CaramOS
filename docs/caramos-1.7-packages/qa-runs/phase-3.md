# Kết quả QA giai đoạn 3 (GĐ3): chuyển máy Linux Mint sang CaramOS

Ghi lại các lần chạy test của GĐ3 theo [qa.md](../qa.md), trên máy ảo Linux Mint cài từ ISO gốc. Cách dựng máy: [tools/qa/convert/README.md](../../../tools/qa/convert/README.md).

## Lần chạy 23/12/2026 (Task 11)

### Chạy bằng gì

- Bản dựng thử `1.7.0~test11` tới `~test29` của `caramos-desktop` và `caramos-ota`, dựng từ một nhánh gộp cục bộ: nhánh `caramos-1.7-packages` cùng các nhánh đang mở của GĐ3 lúc đó. Bản cuối, `~test29`, có mọi chỗ sửa kể bên dưới và nhánh chung tới `22ec55b8`.
- Kho apt có ký, đặt ngay trong phòng máy, đóng vai PPA thử. Chìa ký tạo tại chỗ, chỉ dùng cho lần chạy này. `caramos-convert` không phải sửa gì: nó đọc thêm nguồn trong `/etc/caramos-convert.d/`. PPA chính vẫn được đọc bên cạnh.
- Máy ảo 4 GB RAM, 2 CPU. `seed-person.sh` cho mỗi máy một người dùng đã chỉnh giao diện, có app, PPA, Flatpak và tài liệu riêng.
- Giờ dưới đây là giờ trong máy ảo. Máy chủ lúc đó còn chạy nhiều việc khác, nên số phút là số của một máy chậm.

### Kết quả

| Lần | Máy | Kết quả |
|---|---|---|
| 1 | 22.3 Cinnamon | **Đạt.** Tải 72 MB, cần trống 310 MB, 2 phút 3 giây từ "Bắt đầu" tới "Máy đã là CaramOS". Với ổ đĩa bị hãm còn 250 lệnh/giây, riêng phần cài CaramOS mất 3 phút 40 giây và vẫn xong. Chạy lại lần cuối với `~test29` và bốn tài khoản: đạt, 1 phút 6 giây. |
| 2 | 22.3 Xfce, hai tài khoản | **Đạt.** 2 phút 5 giây. Mỗi tài khoản được chuyển ở lần đăng nhập đầu tiên sau khi khởi động lại, mất chưa tới 1 giây. |
| 3 | Nguồn Lotus người dùng tự thêm | **Đạt.** Tệp `.list` tên khác: được cất vào `/var/lib/caramos/before-caramos/apt`, máy chỉ còn một nguồn Lotus. Dòng nằm trong `sources.list`: cửa sổ chỉ đúng số dòng và cách sửa; sửa xong bấm "Kiểm tra lại" là đi tiếp. |
| 4 | 22.0 Cinnamon, hai lần | **Đạt.** gdebi mở gói. Tải 650 MB, cần trống 800 MB, 10 phút 30 giây. Lần hai có `tlp` và bản sao Timeshift (12 GB, 5 phút): 11 phút 40 giây. `tlp` ở lại, `power-profiles-daemon` không cài, nhật ký ghi rõ lý do. |
| 4 | 22.1 Xfce | **Đạt.** Captain mở gói. Tải 470 MB, cần trống 570 MB, 6 phút 13 giây. |
| 4 | 22.2 Cinnamon | **Đạt.** Captain mở gói. Tải 500 MB, cần trống 480 MB, 5 phút 55 giây. Bản nâng cấp của Mint gỡ `caribou`, cửa sổ có nói trước. |
| 5 | 22.3 Xfce: khách, xrdp, tài khoản chưa đăng nhập lần nào | **Đạt một phần.** Phiên khách và tài khoản mới đều vào CaramOS. Đăng nhập bằng xrdp thì tài khoản chưa được chuyển (W15), lần đăng nhập tại máy sau đó thì được. |
| 6 | Đường lùi 1, chỉ giao diện | **Đạt** trên cả hai bản. `qa_golden.py` so trước và sau: không mất giá trị nào của người dùng. |
| 6 | Đường lùi 2, Timeshift | **Đạt** từ màn hình chữ trên 22.0: về đúng Linux Mint 22, làm "Phần cuối" thì giao diện cũ trở lại. |
| 6 | Đường lùi 3, gỡ gói | **Đạt** trên 22.3 Cinnamon và trên máy từ 22.1 Xfce. `apt update` sạch, máy là Linux Mint 22.3 và vẫn nhận bản cập nhật. |
| 7 | Thư mục nhà mã hóa (ecryptfs), hai tài khoản cùng đăng nhập | **Đạt.** Tài khoản mã hóa đăng xuất giữa lúc cài; lần đăng nhập sau mở được thư mục, được chuyển, bản cất nằm trong thư mục mã hóa. |
| 8 | Bộ gõ: Bamboo (IBus), Unikey (Fcitx 5) | **Đạt.** Trước khi chuyển, cả hai gõ "Tiếng Việt" trong chương trình GTK, Qt, Chrome và terminal. Trước khi khởi động lại vẫn gõ bằng bộ gõ cũ, sau đó gõ bằng Lotus. Lấy lại giao diện Mint thì Bamboo trở lại. |

Nhân Linux của máy từ 22.0, 22.1 và 22.2 giữ nguyên; `dpkg` và `apt` sạch ở mọi máy. Số phút và dung lượng không nằm sẵn trong câu chữ của cửa sổ (cửa sổ hỏi `apt`), nên không có câu nào phải sửa.

Các trường hợp nhỏ cũng đạt: "Để sau" không đổi gì trên máy; mở gói trên máy đã là CaramOS thì bị từ chối, có nói lý do; `systemctl stop` giữa lúc cài thì dpkg vẫn làm xong, lần khởi động sau hoàn tất nốt trong 34 giây; đang cài thì tắt máy và ngủ bị giữ lại; đăng nhập lại giữa lúc cài thì cửa sổ kết quả tự mở.

### So với máy cài từ ISO

Máy 22.3 Cinnamon đã chuyển được so với một máy cài từ ISO 1.7, cùng bản gói. Có 1105 khác biệt; mỗi loại có một dòng lý do trong [golden-allow.txt](../../../tools/qa/convert/golden-allow.txt), không còn khác biệt nào chưa giải thích được. Mới so Cinnamon, chưa so Xfce.

### Lỗi đã sửa trong PR này

| Số | Mức | Lỗi | Kiểm lại trên máy |
|---|---|---|---|
| W2 | Nghiêm trọng | "Khởi động lại" bấm không có tác dụng: cửa sổ chạy ngoài phiên của người dùng nên máy đòi mật khẩu ở nơi không ai gõ được | Rồi |
| W11 | Nặng | Tài khoản vừa chuyển có thể mở lên với Lotus đang tắt, tùy tệp khởi động nào của Fcitx được đọc trước | Rồi |
| W9 | Nặng | Đăng nhập lại trước khi khởi động máy: tài khoản dùng Bamboo không gõ được tiếng Việt | Rồi |
| W10 | Nặng | Bản sao Timeshift không bao giờ được tạo trên Mint 22: Timeshift 24.06 không nhận `--tags O` | Rồi |
| W16 | Nặng | Trên Xfce, nút "Bắt đầu" rơi ra ngoài mép dưới màn hình 1280x800 | Rồi, cả hai bản |
| W5 | Vừa | Lý do từ chối chỉ hiện 5 giây | Rồi |
| W4 | Vừa | Thanh tác vụ người dùng để ở trên thì vẫn ở trên sau khi chuyển | Rồi |
| W8 | Vừa | Màn chào của Linux Mint hiện trên máy đã là CaramOS | Rồi |
| W1 | Vừa | Màn chào, kiểm tra driver và thông báo hiệu ứng của CaramOS hiện ra trước khi khởi động lại | Rồi |
| W3 | Nhỏ | Câu hỏi nằm sau cửa sổ cài đặt trên Cinnamon | Rồi |

`drive.py` cũng được sửa: chờ khi đang cài, và thêm Unikey vào đúng nhóm.

### Lỗi còn để lại

| Số | Mức | Lỗi | Cách làm lại |
|---|---|---|---|
| W15 | Vừa | Đăng nhập bằng xrdp không chuyển tài khoản: phiên xrdp không nói tên desktop nên `97caramos-user-steps` bỏ qua. Đúng với mọi máy CaramOS, không riêng máy đã chuyển. Không mất gì: lần đăng nhập tại máy sẽ chuyển | Cài `xrdp xorgxrdp` trên 22.3 Xfce đã chuyển, đăng nhập từ xa bằng tài khoản chưa đăng nhập lại |
| W13 | Vừa | Trên Cinnamon, sau khi lên Mint 22.3, Trình quản lý cập nhật của Mint tự mở và che trang "Máy đã là CaramOS" cùng nút "Khởi động lại". Gặp ở 22.0 (một lần) và 22.2, không gặp ở 22.1 Xfce. Có vẻ bản cũ đang chạy tự mở lại khi thấy bản mới; chưa chứng minh được | Chuyển 22.0 hoặc 22.2 Cinnamon khi chưa từng mở trình đó |
| W14 | Nhỏ | Máy đã có Fcitx 5 của Ubuntu thì giữ bản đó tới lần cập nhật hệ thống sau. Gõ vẫn được, nhưng khay hiện bàn phím xám thay cho chữ V | `apt install fcitx5` trên Mint 22.3, chuyển, xem `dpkg -l fcitx5` |
| W7 | Nhỏ | Trên Xfce, thanh tác vụ có một biểu tượng trống cho tới khi App Center về trong lần kiểm tra hằng ngày | Chuyển 22.3 Xfce, xem ngay sau lần đăng nhập đầu |
| W6 | Nhỏ | Sau lần tự khởi động lại của bước hoàn tất, menu GRUB dừng 30 giây | Ngắt điện máy giữa lúc cài |
| W12 | Nhỏ | Phím Tab không điền được tên tệp `CACH-QUAY-LAI.txt` vì thư mục chỉ cho đi qua | Gõ `less /var/lib/caramos/before-caramos/C` rồi bấm Tab |

### Còn phải chạy lại lúc phát hành

- Cài từ PPA thử rồi PPA chính, với chìa thật: kho trong phòng máy chỉ đóng vai chúng.
- Tải gói `.deb` từ trang web thật bằng Firefox.
- App Center về trong lần kiểm tra OTA đầu tiên, và biểu tượng trống của W7 mất đi.
- Số phiên bản: bản thử vẫn ghi 1.6.0, bản thật phải ghi 1.7.0 ở `os-release`, màn đăng nhập và GRUB.
- Một lần cập nhật OTA thật trên máy đã chuyển.
- So lại với ISO phát hành, thêm bản Xfce.

### Chưa chạy

- Tài khoản gõ tiếng Trung hay tiếng Nhật, tài khoản không phải quản trị bấm "Khởi động lại", và Mint từng cài `caramos-ota` 1.x rồi gỡ.
- Cùng một tài khoản đăng nhập hai lần một lúc (lần 7 thử hai tài khoản khác nhau).
- Khôi phục Timeshift từ cửa sổ trên desktop: chỉ thử từ màn hình chữ.
- 22.0 Xfce, 22.1 Cinnamon và 22.2 Xfce.
- Card đồ họa thật, Wi-Fi và máy in: máy ảo không có.
