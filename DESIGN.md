# Giao diện ứng dụng CaramOS

Hướng dẫn chung cho các ứng dụng hệ thống của CaramOS: Trung tâm cập nhật, App Center, Tùy biến, Kiểm tra driver, Góp ý & hỗ trợ, Phòng máy, Doanh nghiệp, Ký số. Áp dụng từ bản thiết kế lại ngày 21/11/2026; từ ngày 11/12/2026 mọi ứng dụng theo kiểu của Tùy biến (caramos-looks).

## Hướng đi: là một phần của hệ thống

Đây là công cụ hệ thống, không phải trang quảng cáo. Chúng phải trông như một phần của máy, giống Cài đặt hay Tệp: bình tĩnh, gọn, đáng tin.

Ngày 11/12/2026 chủ dự án chọn Tùy biến làm mẫu cho mọi ứng dụng CaramOS: "UI của caramos looks khá oce, giờ toàn bộ UI của mấy cái app của CaramOS chuyển về style đó hết". Kiểu đó là libadwaita gần như nguyên bản:
- **Màu nhấn của hệ thống.** Nút chính, công tắc, mục đang chọn và thanh tiến trình theo màu nhấn người dùng chọn trong Cài đặt. Ứng dụng không đặt màu nhấn riêng.
- **Nút phụ xám** của libadwaita. Không tô màu nền nút.
- **Thanh bên** (nếu ứng dụng có nhiều trang) theo mẫu libadwaita, mỗi trang một biểu tượng symbolic.
- **Phông Be Vietnam Pro**: phông giao diện của CaramOS, làm cho tiếng Việt.
- **Biểu tượng của ứng dụng**, ở thanh tác vụ, menu và phần giới thiệu. Đây là chỗ CaramOS hiện rõ nhất.

Bỏ màu xanh rừng riêng, nút xanh nhạt và vạch cam của bản 2/12/2026.

Mọi thứ còn lại theo mẫu của GTK 4 và libadwaita: thanh tiêu đề trơn, nền trung tính, danh sách khung, trang trạng thái.

Điểm nhấn duy nhất là chữ: tiêu đề tiếng Việt rõ, đủ lớn, đủ dãn dòng cho dấu, viết bằng lời thường.

## Không dùng

Những thứ dưới đây làm giao diện trông như sinh ra từ mẫu có sẵn:

- Nền màu kem, thanh tiêu đề hay khối "hero" có dải màu chuyển.
- Chia mọi thứ thành thẻ bo tròn giống nhau có bóng mờ.
- Lời chào kiểu quảng cáo ("Chào mừng đến với…"), nhãn nhỏ phía trên tiêu đề ("BẢN CẬP NHẬT MỚI").
- Danh sách đánh dấu ✓ xanh và – cam; biểu tượng đứng trước mỗi câu chỉ để trang trí.
- Nhãn bo tròn khắp nơi ("Chọn một", "Đề xuất", "Flathub", "Kênh: stable").
- Chuỗi thông tin nối bằng dấu chấm giữa ("5 ứng dụng · 3 GB"). Viết thành câu: "5 ứng dụng, khoảng 3 GB".
- Tiêu đề tô màu, vạch màu trước tiêu đề mục, nút tô nền màu nhạt.
- Đánh số 1, 2, 3 cho những thứ không phải các bước nối tiếp.
- Từ kỹ thuật với người dùng: migration, systemd, timer, kênh stable, severity, gói, PPA. Những từ này chỉ được nằm trong phần "Chi tiết" thu gọn.

## Màu

Mọi màu lấy từ libadwaita: màu nhấn theo hệ thống, nền, chữ, lỗi, cảnh báo đều là biến của nó (`@accent_bg_color`, `@window_bg_color`, `@error_color`, `@warning_color`…). Ứng dụng chỉ đặt thêm một màu: đường kẻ mảnh quanh và giữa các dòng của danh sách khung.

| Vai trò | Sáng | Tối |
|---|---|---|
| Viền danh sách, đường kẻ (`@caramos_line_color`) | `rgba(0,0,0,0.09)` | `rgba(255,255,255,0.08)` |
| Trạng thái "Hoạt động" | `@success_color` | `@success_color` |
| Trạng thái "Cần xử lý", cập nhật bảo mật | `@warning_color` | `@warning_color` |
| Lỗi, "Không hoạt động" | `@error_color` | `@error_color` |

Ứng dụng GTK 3 (Control Center trên Xfce) dùng màu nhấn người dùng chọn trong Control Center.

## Chữ

Dùng phông của hệ thống: Be Vietnam Pro 10pt. Không đặt lại phông trong CSS của ứng dụng. Độ đậm và cỡ tiêu đề theo các lớp của libadwaita (`.title-1`, `.title-2`, `.heading`), không ghi đè.

| Vai trò | Lớp | Ghi chú |
|---|---|---|
| Tiêu đề trang | `.page-title` (1.8em) | màu chữ thường |
| Tiêu đề mục | tiêu đề của `AdwPreferencesGroup` | |
| Tiêu đề trang trạng thái | `.title-2` | `.title-1` đẩy nút ra khỏi cửa sổ nhỏ |
| Chữ thường | | mỗi dòng không quá 70 ký tự |
| Chữ phụ | `.dim-label` | |

## Bố cục

- Lề cửa sổ 24px. Khoảng cách giữa hai mục 24px. Nội dung nằm trong `AdwClamp` (khoảng 560–1100px tùy ứng dụng) để không thành một dải hẹp trên màn Full HD, cũng không trải hết bề ngang.
- Danh sách khung (`boxed-list`): bo góc 12px, viền mảnh, không bóng. Mỗi dòng cách lề 12px trên dưới, 14px hai bên. Các dòng ngăn bằng đường kẻ.
- Nút theo mẫu libadwaita: nút chính `.suggested-action` (màu nhấn), nút phụ xám, nút xóa `.destructive-action`. Chỉ trang trạng thái mới dùng nút viên thuốc (`.pill`).
- Cửa sổ nhỏ nhất (thường 380x360) vẫn thấy đủ nút. Chữ gói dòng nằm ngoài vùng cuộn phải có bề ngang tối thiểu (`width-chars`), vì GTK 4 tính chiều cao nội dung theo bề ngang hẹp nhất.
- Căn trái. Chỉ trang trạng thái (xong, lỗi, không có gì mới) mới căn giữa.
- Thanh hành động ở đáy: chữ gợi ý bên trái, các nút bên phải, nút chính ở ngoài cùng bên phải.

## Thành phần

**Phần giới thiệu.** Biểu tượng của ứng dụng 48–64px bên trái, cạnh đó là tiêu đề trang và một câu. Chỉ đặt ở trang đầu của mỗi ứng dụng.

**Tiêu đề mục.** Tiêu đề của `AdwPreferencesGroup`, không có vạch hay màu. Gợi ý ngắn (ví dụ "Không bắt buộc") nằm bên phải, màu chữ phụ.

**Danh sách khung.** `AdwPreferencesGroup` với `AdwActionRow`, `AdwSwitchRow`, `AdwExpanderRow`. Chứa thông tin dạng hàng: ứng dụng, thay đổi, lựa chọn, phần cứng. Mỗi hàng gồm biểu tượng (nếu có thật), tên, một câu mô tả màu chữ phụ, và điều khiển ở bên phải. Trạng thái viết thành chữ ở bên phải, không dùng nhãn bo tròn: màu thành công cho "Hoạt động", màu cảnh báo cho "Cần xử lý", màu lỗi cho "Không hoạt động", chữ phụ cho "Không có".

**Trang trạng thái.** Dùng cho các trang xong, lỗi, không có gì mới. Gồm biểu tượng symbolic 64px màu chữ phụ, tiêu đề, một hai câu, rồi các nút.

**Thông tin phụ.** Viết thành câu. Ví dụ: "Từ Flathub, khoảng 1,3 GB." hay "Đề xuất cho hầu hết mọi người."

**Chi tiết kỹ thuật.** Đặt trong một ô mở rộng "Chi tiết", thu gọn sẵn. Log được phép dùng phông monospace.

## Lời

- Viết từ phía người dùng, bằng câu thường, câu chủ động. Nút nói đúng điều sẽ xảy ra: "Cập nhật", "Cài đặt", "Để sau", "Thử lại".
- Một hành động giữ đúng một tên suốt luồng. Nút "Cập nhật" dẫn tới "Đang cập nhật…" rồi "Đã cập nhật".
- Lỗi nói rõ chuyện gì xảy ra và cách sửa, không xin lỗi, không mơ hồ.
- Trang trống chỉ ra việc có thể làm tiếp.
