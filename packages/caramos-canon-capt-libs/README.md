# caramos-canon-capt-libs

Hai thư viện của Ubuntu 24.04 mà driver CAPT 2.71 của Canon cần và Ubuntu 26.04 không còn, cho CaramOS 2.x: `libxml2`
2.9.14 và ICU 74, bản i386, giữ nguyên tệp của Ubuntu, đặt trong một thư mục riêng.

## Vì sao cần gói này

Kiểm tra driver tải driver CAPT 2.71 của Canon về máy cho các máy in Canon mà captdriver không chạy (LBP6300dn, LBP3300...,
`caramos_driver_check/canon_capt.py`). Trên Ubuntu 26.04:

- các chương trình theo dõi máy in 32-bit của Canon (`captmon*`) cần `libxml2.so.2`, mà Ubuntu 26.04 chỉ có
  `libxml2.so.16`;
- gói của Canon đòi gói tên `libxml2` và `libglade2-0`, mà Ubuntu 26.04 không có, nên apt từ chối cài.

Gói này mang `libxml2.so.2`, `libicuuc.so.74`, `libicudata.so.74` (i386) của Ubuntu 24.04 vào
`/usr/lib/caramos-canon-capt/i386-linux-gnu/`, và đứng tên thay cho `libxml2` và `libglade2-0` để apt nhận gói của Canon.

## Không chương trình nào khác thấy chúng

- Trình nạp thư viện không tự tìm trong thư mục này (không có tệp trong `/etc/ld.so.conf.d`).
- Chỉ dịch vụ `caramos-canon-capt.service` được báo, qua tệp drop-in `10-libraries.conf` của gói
  (`Environment=LD_LIBRARY_PATH=...`). Daemon `ccpd` của Canon truyền biến đó cho các `captmon*` nó mở.
- Tên tệp (`libxml2.so.2`, `.so.74`) khác hẳn tên của Ubuntu 26.04 (`libxml2.so.16`, ICU 78), nên không thể che thư viện
  của hệ thống, kể cả trong dịch vụ đó.
- Gói chỉ có trên máy đã cài driver của Canon: Kiểm tra driver cài nó cùng driver (chỉ trên 2.x), và gỡ nó khi gỡ driver.
- Gói đòi `cndrvcups-common` của Canon. Nếu không, vì nó đứng tên `libxml2`, apt sẽ tự lấy nó khi người dùng mở một tệp
  `.deb` cũ nào đó cần `libxml2`: chương trình đó cài được mà không chạy được. `cndrvcups-common` không có trong kho nào,
  nên apt báo thiếu `libxml2` như trên Ubuntu 26.04 (`packages/tests/test_series.py`).

Hai công cụ đồ họa của Canon (`captstatusui`, `cngplp`) không chạy được với gói này: chúng cần GTK 2 và libglade. In không
cần chúng, và CaramOS không mở chúng.

## Bản vá bảo mật

`libxml2` 2.9.14 cũ, và hay có lỗi bảo mật. Ubuntu vẫn vá bản này cho 24.04 (`noble-security`) tới 2029. Cách theo:

1. Ubuntu ra bản vá `libxml2` (hay `icu`) cho noble: sửa đường dẫn và SHA-256 trong `NOBLE_DEBS` của `Makefile`, thêm một
   mục changelog (số `1.1`, `1.2`...), dựng và tải lên. Máy nhận như mọi bản cập nhật.
2. Rủi ro còn lại nhỏ: chỉ `captmon*` nạp thư viện này, và chúng chỉ đọc tệp cấu hình của Canon và trạng thái máy in qua
   USB hay mạng nội bộ, không đọc XML từ Internet.

`tools/qa/rebuild_alerts.py` so bản trong `NOBLE_DEBS` với `noble-security` và `noble-updates` mỗi ngày
(`.github/workflows/rebuild-alerts.yml`), và mở một issue khi có bản mới.

## Giấy phép

`libxml2`: MIT (vài tệp ISC). ICU: giấy phép Unicode, kiểu MIT. Cả hai cho phép phát hành lại, kể cả trên PPA, miễn kèm
thông báo bản quyền (`/usr/share/doc/caramos-canon-capt-libs/copyright.*`; `copyright.icu-LICENSE.gz` là tệp giấy phép đầy
đủ của ICU 74.2, vì tệp của Ubuntu thiếu phần mã của bên khác). Driver của Canon không bao giờ nằm trong gói
này, trong kho mã hay trong PPA: giấy phép của Canon không cho ai ngoài Canon phát hành nó.

## Dựng và thử

```bash
make source       # gói nguồn (debian/ và hai tệp .deb của Ubuntu) → build/resolute/
make deb          # dựng như Launchpad, lintian → build/resolute/debs/
make test CANON=linux-capt-drv-v271-uken.tar.gz   # tệp Kiểm tra driver tải từ Canon; thử trong Ubuntu 26.04
```

`make test` cài gói của Canon cùng gói này, kiểm từng chương trình của Canon tìm đủ thư viện, mở `ccpd` như dịch vụ mở,
xem `captmon2` nạp `libxml2` từ thư mục riêng, rồi in một trang qua hàng đợi: một lần ra tệp (bộ lọc của Canon, cả
`captfilter` 32-bit), một lần tới `ccpd`, nơi trang chờ máy in.
