# Thư viện đóng gói kèm (vendor)

Ubuntu 24.04 không có pyHanko và pyhanko-certvalidator. Chúng được chép nguyên vào `usr/lib/caramos-ky-so/vendor`
từ wheel thuần Python trên PyPI (không có mã biên dịch), vì bản dựng trên Launchpad không có mạng.

| Thư viện | Bản | Giấy phép | Wheel | SHA-256 của wheel |
|---|---|---|---|---|
| pyHanko | 0.21.0 | MIT (một phần lấy từ PyPDF2: BSD-3-clause) | `pyHanko-0.21.0-py3-none-any.whl` | `0a4de2c26a55c85ee6da79fc995a7fc6a61b7520270f03251caf8977ba27ccb8` |
| pyhanko-certvalidator | 0.26.8 | MIT | `pyhanko_certvalidator-0.26.8-py3-none-any.whl` | `72a6872366fc7ceed0c7f5c61634e5ae5962ae75c169679b367aafcda9b9bdb9` |

Vì sao 0.21.0: từ 0.22.0, pyHanko đòi `cryptography>=42.0.1` (0.25.2 trở đi đòi 43.0.3, 0.35.0 trở đi đòi 48), mà
Ubuntu 24.04 có `python3-cryptography` 41.0.7. 0.21.0 đòi `cryptography>=41.0.5`, `pyhanko-certvalidator>=0.26.2,<0.27`,
`asn1crypto>=1.5.1`, `qrcode>=7.3.1`, `tzlocal>=4.3`, `click>=8.1.3`, `requests>=2.31.0`, `pyyaml>=6.0` (đọc từ
metadata trên PyPI). certvalidator 0.26.8 đòi thêm `oscrypto>=1.1.0` và `uritools>=3.0.1`. Mọi thư viện còn lại lấy từ
Ubuntu: `python3-asn1crypto` 1.5.1, `python3-cryptography` 41.0.7, `python3-oscrypto` 1.3.0-5 (đã có bản vá đọc số
phiên bản OpenSSL 3.0.10 trở lên và bỏ module `imp`), `python3-qrcode`, `python3-tzlocal`, `python3-requests`,
`python3-yaml`, `python3-uritools`, `python3-pil`. `click` chỉ dùng cho dòng lệnh của pyHanko, ứng dụng không dùng tới.

Ký qua token dùng `python3-pykcs11` của Ubuntu (GPL-2+), không dùng `python-pkcs11` (cần biên dịch). Không dùng
PyMuPDF hay thư viện AGPL nào.

Cập nhật: tải wheel, so SHA-256 với PyPI, giải nén `pyhanko/` và `pyhanko_certvalidator/` đè lên thư mục vendor, chép
file LICENSE vào `vendor/licenses/`, sửa bảng trên và `debian/copyright`, rồi chạy `make test-docker`.
