# Cổng GĐ4a: PKG-09, dịch vụ mức âm lượng sau khi gỡ

Ngày 24/12/2026, giờ Việt Nam. Case: [TC-PKG-09](../../qa.md). Phần gỡ và cài lại của case đã đạt trên hai máy cài từ ISO của N = 14: [Cinnamon](../phase-2.md#bản-dựng-cuối-test14), [Xfce](../phase-2.md#bản-dựng-cuối-test14-xfce). Còn một điểm: gỡ xong, nếu dịch vụ âm thanh khởi động lại trong đúng phiên đang mở thì `caramos-sound-level.service` thử chạy lại 11 lần mỗi phút tới lúc đăng xuất.

## Đã sửa

Khi gỡ `caramos-ota`, `postrm` cho các phiên đang mở đọc lại danh sách dịch vụ, nên không phiên nào còn giữ dịch vụ đã gỡ trong bộ nhớ (`packages/caramos-ota/debian/postrm`, test `test_postrm_user_units.py`).

## Xem trên máy

Máy Xfce cài từ ISO của N = 14, `caramos-ota` dựng từ bản sửa, 12:15 tới 12:20. Gỡ cả tám gói CaramOS bằng `apt-get purge` khi đang đăng nhập.

| Lúc | Thấy gì |
|---|---|
| Ngay sau khi gỡ | `caramos-sound-level.service` không còn (`not-found`), không lần nào chạy lại |
| Khởi động lại dịch vụ âm thanh trong phiên, chờ 60 giây | nhật ký có 6 dòng, không dòng nào nhắc tới dịch vụ này |
| Dịch vụ lỗi | không có, cả của phiên lẫn của hệ thống |
| Dịch vụ CaramOS còn lại trong phiên | chỉ `caramos-xfce-after-removal`, chờ tới lúc đăng xuất như thiết kế |

## Xem trên máy Cinnamon

Máy Cinnamon cài từ ISO của N = 14, lên gói dựng từ `51e8b476` bằng một lần cập nhật hằng ngày, 12:54 tới 12:56. Gỡ cả bảy gói CaramOS khi tài khoản Hai đang đăng nhập, dịch vụ mức âm lượng đang chạy.

| Lúc | Thấy gì |
|---|---|
| Ngay sau khi gỡ | `caramos-sound-level.service` không còn (`not-found`), không lần nào chạy lại |
| Khởi động lại dịch vụ âm thanh trong phiên, chờ 60 giây | dịch vụ âm thanh chạy lại bình thường; `caramos-sound-level.service` vẫn `not-found`, số lần chạy lại vẫn là 0 |
| Dịch vụ lỗi trong phiên | không có |
| Dịch vụ CaramOS còn lại trong phiên | chỉ `caramos-cinnamon-after-removal`, chờ tới lúc đăng xuất như thiết kế |
