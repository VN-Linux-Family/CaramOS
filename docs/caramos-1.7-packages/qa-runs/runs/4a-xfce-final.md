# GĐ4a, bản Xfce với nội dung cuối của 1.7.0: APP-03 và REG-06

Ngày 24/12/2026, từ 12:27, giờ Việt Nam.

- **Máy:** `qa-x14-n` trong phòng thử, cài từ ISO Xfce của N = 14 (`e4613306`), màn hình 1920x1080, phiên tiếng Việt.
- **Nội dung:** cài đè bằng `dpkg` các gói dựng từ commit `46ea3d33`: `caramos-ota` và các gói `caramos-desktop` của bản Xfce (đóng số `~test16`, chỉ để phân biệt), `xfce4-caramos-plugin` 2.22.0. Đây là nội dung sẽ đóng số 1.7.0, nhưng không phải ISO hay gói của PPA. App Center trên máy vẫn là 1.4.4.
- **Cách làm:** chuột và phím gửi vào máy như người ngồi trước máy, từng ảnh được xem lại. Ảnh ở `plan-release/shots-xfce-final/` trên máy của người chạy, không đưa vào kho.

## APP-03

Chọn trong CaramOS Looks bằng chuột: bấm giao diện, bấm "Áp dụng", rồi bấm "Giữ". Sáu giao diện, mỗi giao diện cả sáng lẫn tối.

| Giao diện | Sáng | Tối | Menu Start |
|---|---|---|---|
| CaramOS | được | được | bảng ứng dụng, mở ở cả sáng và tối |
| Windows | được | được | menu ở giữa, mở ở cả sáng và tối |
| macOS | được | được | Launchpad, mở ở cả sáng và tối |
| Unity xưa | được | được | Launchpad, đã mở ở bản sáng |
| Hyprland | được | được | danh sách chữ mở bằng phím Super, mở ở cả sáng và tối |
| CaramOS cổ điển | được | được | menu CaramOS, đã mở ở bản sáng |

- Ở mỗi lần đổi đều thấy: thanh tác vụ, icon, hình nền, chữ "V" của bộ gõ, đồng hồ.
- Không bấm "Giữ" trong 15 giây thì máy tự về giao diện trước, đúng như thiết kế.
- Sau giao diện cuối (CaramOS sáng): đăng xuất bằng nút nguồn của menu Start (máy hỏi lại một lần), màn hình đăng nhập hiện ra, gõ mật khẩu vào lại. Giao diện, icon, hình nền và thanh y nguyên, bộ gõ chạy, gõ "máy tính" trong menu Start ra đúng app.
- **Trang chào mừng:** tài khoản mới "Lê Văn Minh" đăng nhập lần đầu, trang tự hiện. Bấm lần lượt Windows, Hyprland, CaramOS cổ điển, macOS (đều tối): màn hình đổi theo đúng từng giao diện. Trang này có năm giao diện, không có Unity. Hai tài khoản mới nữa cũng đăng nhập được, không sập.
- Nhật ký không có lần sập nào.

## REG-06

| Việc | Thấy gì |
|---|---|
| Tìm không dấu và có dấu | "may tinh" và "máy tính" (gõ Telex) đều ra Máy tính ở giao diện CaramOS. Windows thử "máy tính", bấm Enter thì máy tính bỏ túi mở. macOS và Hyprland thử "may tinh", ra đúng. |
| Bấm vào tệp khi còn đang tìm | Ổ đĩa máy thử được làm chậm để việc tìm kéo dài, nhà có 60.000 tệp. Giao diện CaramOS: 11 lần bấm trúng một ô tệp đang hiện, 10 lần mở đúng tệp, 1 lần không mở (xem dưới). Không tính ba lần thử khác: hai lần bấm vào chỗ chưa có ô nào, một lần kiểm tra quá sớm nên không rõ kết quả. Giao diện Windows: 4 trên 4, nhưng chỉ một lần thấy rõ trên ảnh là máy còn đang tìm. |
| App đã ghim | Hiện đủ ở giao diện CaramOS và Windows; mở CaramOS Looks bằng cách bấm ô ghim. |
| Chuột phải vào app | Giao diện CaramOS (sáng, tối): "Bỏ ghim", "Đưa ra màn hình nền", "Gỡ cài đặt". Hyprland: "Đưa ra màn hình nền", "Gỡ cài đặt". Menu kiểu Windows không có menu chuột phải. |
| Nút nguồn | Giao diện CaramOS (sáng, tối): Ngủ, Khởi động lại, Tắt máy, Đăng xuất. Windows: Ngủ, Tắt máy, Khởi động lại. |

## Lỗi nhỏ và chỗ chưa xem, để sau 1.7.0 (anh đồng ý 24/12)

- **S3, thỉnh thoảng mất một cú bấm vào tệp khi menu còn đang tìm** (1 trên 11 lần ở giao diện CaramOS, trên ổ đĩa bị làm chậm). Menu vẫn mở, không có gì mở ra; bấm lại thì được. Bản sửa của 2.21.2 giữ ô tệp đứng yên trong lúc nút chuột đang được nhấn, nên phần còn sót có lẽ là lúc ô vừa được vẽ lại ngay trước khi nhấn. Chưa kiểm chứng nguyên nhân này.
- **S4:** menu Start kiểu Windows không có menu chuột phải, nên không bỏ ghim hay gỡ app từ đó được.
- **S4:** ở giao diện sáng, chữ dưới icon trên màn hình nền (trắng, có bóng) khó đọc hơn giao diện tối.
- **Chưa xem:** chuột phải và bấm tệp khi đang tìm trong Launchpad (macOS, Unity); menu Start của Unity tối và CaramOS cổ điển tối; năm giao diện còn lại sau khi đăng nhập lại (chỉ đăng nhập lại với giao diện cuối); nút "Sáng" trên trang chào mừng.
