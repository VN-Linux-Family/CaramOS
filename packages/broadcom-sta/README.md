# broadcom-sta

Driver Wi-Fi `wl` của Broadcom cho CaramOS 2.x (Ubuntu 26.04 "resolute"): đúng bản `6.30.223.271-33` của Debian, thêm
trường `Modaliases` mà bản của Ubuntu 24.04 có, dựng lại với số `6.30.223.271-33caramos1`.

## Vì sao cần gói này

Card Wi-Fi BCM4352, BCM4360, BCM43142, BCM43228 (MacBook, Dell, HP đời cũ) chỉ chạy bằng driver `wl` của Broadcom. CaramOS
2.x dùng nhân 7.3, và bản `6.30.223.271-29ubuntu1` của Ubuntu 26.04 không dựng được cho nhân này (`strncpy` không còn,
cfg80211 đổi). Bản `-33` của Debian (29/11/2026) dựng được cho cả 7.0 và 7.3 (`make test`).

Bản của Ubuntu 24.04 có trường `Modaliases`, nhờ đó `ubuntu-drivers` và Kiểm tra driver biết gói này dành cho card nào và
tự đề nghị cài. Bản của Ubuntu 26.04 và của Debian mất trường này. `patches/0001-modaliases.patch` thêm lại đúng danh sách
của Ubuntu 24.04. Bản vá sửa phần đóng gói (`debian/control`), nên `Makefile` áp nó vào cây nguồn trước khi đóng gói
nguồn, không đặt nó vào `debian/patches`.

Máy CaramOS 1.x dùng bản của Ubuntu 24.04 như trước. `Makefile` từ chối dựng cho noble.

## Số phiên bản

`6.30.223.271-33caramos1`, không có dấu `+`:

| So với | Kết quả |
| --- | --- |
| `-29ubuntu1` (Ubuntu 26.04 hôm nay), `-33` (Debian), `-33build1` (Ubuntu dựng lại không đổi gì) | gói này cao hơn, máy nhận gói này |
| `-33ubuntu0.1`, `-33ubuntu1` (Ubuntu sửa bản -33), `-34` (Debian ra bản mới) | gói kia cao hơn, máy nhận bản của Ubuntu |

Với `-33+caramos1` thì bản `-33ubuntu1` của Ubuntu không bao giờ tới máy (dấu `+` xếp sau chữ cái). `packages/tests/
test_series.py` thử các số này bằng `dpkg --compare-versions`.

Khi Ubuntu có bản mới hơn, `tools/qa/rebuild_alerts.py` (chạy mỗi ngày) mở issue. Phải xem bản đó còn trường
`Modaliases` không: không còn thì Kiểm tra driver không tự đề nghị cài cho máy mới nữa, và gói này phải dựng lại trên bản
đó (sửa `UBUNTU_VERSION`, `VERSION`, ba SHA-256).

## Secure Boot

Module `wl` do DKMS dựng trên máy nên không có chữ ký của Canonical. Trên máy bật Secure Boot, Ubuntu ký nó bằng khóa MOK
của máy (`/var/lib/shim-signed/mok/`). Khóa đó phải được nạp vào firmware một lần, ở màn hình xanh "Perform MOK
management" khi khởi động lại, bằng mật khẩu đặt lúc cài. Chưa nạp thì nhân từ chối module, Wi-Fi không lên. Kiểm tra
driver đã nói đúng điều này (`analysis.py`, `_mok_note` và câu "Secure Boot blocks it ... update-secureboot-policy
--enroll-key"). Chi tiết thử được và chưa thử được: `plan-m27/pkgs-report.md` của đợt việc m20-pkgs.

## Giấy phép

Phần nhị phân `wlc_hybrid.o_shipped` là của Broadcom, không mở mã. Giấy phép của Broadcom (trong `debian/copyright` của
gói) cho phép sao chép và phát hành lại "complete, unmodified and only for use with a Broadcom Product", kèm bản giấy
phép, và bên phát hành cam kết bồi thường cho Broadcom nếu bị kiện vì việc phát hành. Debian để gói trong `non-free`,
Ubuntu trong `restricted`.

- Kho mã CaramOS không chứa tệp nào của Broadcom: chỉ có `Makefile`, bản vá `debian/control` và SHA-256 của ba tệp nguồn
  Debian, tải về lúc dựng.
- PPA: Launchpad cho phép nội dung theo "Ubuntu main and restricted Component License Policy". Gói này nằm trong
  `restricted` của Ubuntu, nên hợp. **Chưa tải lên**: chủ dự án quyết có nhận điều khoản bồi thường không
  (`plan-m27/pkgs-report.md`, "Cần anh quyết").

## Dựng và thử

```bash
make source       # gói nguồn → build/resolute/
make deb          # dựng như Launchpad, lintian → build/resolute/debs/
make test         # Ubuntu 26.04 + header thật của 7.0.0-56 và 7.3.0-23: DKMS dựng module, so card, hỏi UbuntuDrivers
make upload-test  # HEAD lên PPA thử (tools/release/README.md)
```
