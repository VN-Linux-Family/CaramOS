# GĐ4a, lần xem cuối: hai ISO của bản 1.7.0 đã đóng số

Ngày 24/12/2026, từ 13:28 tới 14:20, giờ Việt Nam.

- **ISO:** lần dựng [51522970816](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51522970816), commit `e0ad1575`. So với `88ed3668`, ngoài tài liệu chỉ khác một dòng ở hai tệp `adoption-inputs.json` và `releases.json`.
  - Cinnamon, SHA-256 `8c4eebe15199993d53965d3192f4fe1d60e7eed0b555fb8c09e6fc4a227a1213`
  - Xfce, SHA-256 `10b777b8ea3e303ec98e10851c4822b77ba9e4e105c0f69e14ca45be15c9b7d4`
- **Máy:** `qa-fin-c` (Cinnamon, UEFI) và `qa-fin-x` (Xfce, BIOS) trong phòng thử, màn hình 1920x1080, ổ đĩa GPT.
- **Cách làm:** dùng chuột và phím như người mới cài máy, xem lại từng ảnh. Lệnh qua SSH chỉ dùng để đọc số phiên bản và nhật ký, đặt tệp thử, mở trang tin và làm chậm ổ đĩa. Ảnh nằm trên máy của người chạy, không đưa vào kho.
- **Thống kê:** đặt `STATS=no` vào máy vừa cài trước lần khởi động đầu tiên.

**Kết quả:** không thấy lỗi S1 hay S2. Có một lỗi S3, đã có từ 1.6.0.1.

## Phiên chạy thử và cài đặt

| Việc | Cinnamon, UEFI | Xfce, BIOS |
|---|---|---|
| Menu khởi động ghi CaramOS 1.7.0 | đạt | đạt |
| Vào desktop chạy thử | đạt, tiếng Việt | đạt, tiếng Anh như thiết kế |
| Gõ Telex | đạt | đạt |
| Bấm "Thoát" giữa chừng | đạt: hỏi "Bạn có chắc muốn dừng cài đặt không?", thoát không có cửa sổ lỗi, mở lại được | đạt, như bên trái |
| Múi giờ chọn sẵn Hồ Chí Minh (có mạng) | đạt | đạt |
| Gõ họ tên có dấu | đạt, "Trần Thị Hoa" | đạt, "Nguyễn Văn Thử" |
| Cài cả ổ đĩa, không đứng ở "Đang cấu hình hệ thống đích" | đạt, khoảng 4 phút rưỡi | đạt, khoảng 4 phút rưỡi |

## Lần đăng nhập đầu

| Việc | Cinnamon | Xfce |
|---|---|---|
| Lời chào, câu hỏi chọn giao diện, thanh tác vụ | đạt | đạt |
| Nút nguồn trong menu Start: Ngủ, Khởi động lại, Tắt máy, Đăng xuất | đạt | đạt |
| Chuột phải, "Đưa ra màn hình nền" | đạt | đạt |
| Chuột phải, "Gỡ cài đặt" | đạt: nêu tên gói và hỏi lại. Đã bấm "Thôi", không gỡ thật | đạt, như bên trái |
| Bấm vào app và vào tệp khi menu còn đang tìm, ổ đĩa bị làm chậm | đạt, mỗi loại một lần | đạt, mỗi loại một lần |
| Đồng hồ, lịch có ngày âm | đạt | đạt |
| Mạng và âm thanh ở khay | đạt: bảng mở ra, có mạng, có thanh âm lượng | đạt, như bên trái |
| Đổi hình nền | đạt | đạt |
| "Sao chép đường dẫn" của tệp tên dài, có dấu | đạt, dán ra đủ | đạt, dán ra đủ |

Máy ảo không có loa thật nên chưa nghe tiếng.

## Số phiên bản và sức khỏe của máy

| Việc | Cinnamon | Xfce |
|---|---|---|
| Thông tin hệ thống | đạt, "CaramOS 1.7.0 - Cinnamon 64-bit" | đạt, "CaramOS 1.7.0 - Xfce 64-bit" |
| neofetch | đạt, CaramOS 1.7.0 | đạt, CaramOS 1.7.0 |
| `caramos-ota` | `1.7.0-0caramos1` | `1.7.0-0caramos1` |
| Trung tâm cập nhật: "Bạn đang dùng bản mới nhất, 1.7.0." | đạt | đạt |
| Trang tin của 1.7.0 | đạt, đọc cả tiếng Việt và tiếng Anh | đạt, tiếng Việt |
| `dpkg --audit`, `systemctl --failed` (máy và người dùng) | không có gì | không có gì |
| Nhật ký: lỗi hay lần sập của chương trình CaramOS | không có | không có |

- Máy cài mới không tự hiện trang tin. Trang này được mở với dữ liệu "vừa lên từ 1.6.0.1", chỉ để đọc chữ.
- `fastfetch` có trong máy nhưng chưa xem kết quả của nó.
- Gói trong ISO mang đúng số `1.7.0-0caramos1`, không có đuôi thử. Hai máy này vì vậy không dùng để thử cập nhật từ bản thử lên 1.7.0 được.

## Khởi động lại và đổi giao diện

- Khởi động lại từ nút nguồn của menu Start, đăng nhập lại: hình nền tự chọn, icon và thanh tác vụ y nguyên, bộ gõ chạy. **Đạt** trên cả hai bản.
- Cinnamon, mở Lịch rồi đổi sang giao diện Windows và quay về, hai lượt: vẫn cùng một tiến trình Cinnamon, không rơi vào chế độ dự phòng. **Đạt.**
- Xfce: đổi sang giao diện Windows, không bấm "Giữ", máy tự quay về CaramOS. **Đạt**, trừ hình nền (dưới đây).

## Lỗi thấy trong lần này

- **S3, mất hình nền tự chọn khi thử một giao diện rồi quay về.** Thấy hai lần trên Cinnamon, một lần trên Xfce. Đổi hình nền, thử giao diện Windows trong CaramOS Looks, rồi quay về: hình nền mặc định hiện ra thay cho hình đã chọn. Lý do: `save_orig()` trong `apply.py` chỉ ghi lại desktop ở lần áp dụng đầu tiên, nên hình nền chọn sau đó không được nhớ. Mã của 1.6.0.1 cũng như vậy. Cách chữa cho người dùng: chọn lại hình nền.
- **S4, chữ:**
  - Còn tiếng Anh trong phiên tiếng Việt: "Cut", "Copy", "Pin" trong menu chuột phải của trình quản lý tệp; câu nhắc rút đĩa cài. Riêng Xfce (đã biết) còn "Trash", vài mục chuột phải và cả cửa sổ đổi hình nền.
  - Trang tin là một khối chữ dày, các ý không có dấu đầu dòng hay khoảng cách. Bản tiếng Anh bị ngắt dòng giữa lệnh `--stats off`.
  - Hình giới thiệu lúc cài nói quá: "Bảo mật tuyệt đối", "miễn nhiễm hoàn toàn".
  - Vài câu của trình cài đặt nghe lạ: "Vài thứ khác", "sẽ làm xóa".
- **S4, hiển thị:**
  - Tên icon trên màn hình nền khó đọc khi hình nền sáng.
  - Xfce: icon máy tính trên màn hình nền tên là "Máy tính bỏ túi", trong menu là "Máy tính".
  - Lúc cài, khung hình giới thiệu đen một thoáng giữa hai hình.
  - Xfce: cửa sổ trình cài đặt sáng trong khi desktop tối.
- **S4, khác:**
  - Tìm "giới thiệu" (gõ không dấu) trong menu Start của Xfce không ra Thông tin hệ thống; tìm "thông tin" thì ra.
  - Trình cài đặt giữ kiểu bàn phím của ngôn ngữ được chọn đầu tiên. Lỡ chọn tiếng Nhật rồi đổi sang tiếng Việt thì phải tự chọn lại bàn phím.
  - Cinnamon, sau khi khởi động lại: nhật ký phiên có một dòng báo `nemo-autostart.desktop` không chạy được. Icon trên màn hình nền vẫn hiện và trình quản lý tệp không sập. Chưa tìm lý do.
