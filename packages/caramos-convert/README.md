# caramos-convert

Gói biến máy đang chạy Linux Mint 22.x thành CaramOS, không cần cài lại máy. Người dùng tải một file `.deb` từ trang
CaramOS rồi mở lên. Thiết kế: mục 4.6 của [design.md](../../docs/caramos-1.7-packages/design.md); kế hoạch và thứ tự
các việc: [plan-phase-3.md](../../docs/caramos-1.7-packages/plan-phase-3.md).

**Mới có phần vỏ:** gói nhận hay từ chối máy và khởi động `caramos-convert.service`. Chương trình mà dịch vụ này chạy
(`src/engine`) hiện chỉ ghi kết quả kiểm tra vào nhật ký hệ thống rồi kết thúc, chưa chuyển gì. Gói chưa phát hành.

## Máy nào chuyển được

`support/support.sh` trả lời, và chỉ một nơi này trả lời. Lúc dựng gói, file được chép vào `preinst`; chương trình
chuyển đổi đọc chính file đó ở `/usr/lib/caramos-convert/support.sh`.

| Máy | Mã | Kết quả |
| --- | --- | --- |
| Linux Mint 22, 22.1, 22.2, 22.3, bản Cinnamon hoặc Xfce | `ok` | cài được |
| Đang chuyển dở (có `/var/lib/caramos/converting`) | `ok` | luôn được làm tiếp |
| Không phải amd64 | `arch` | từ chối |
| Đã là CaramOS từ gói 1.7, kể cả mới cài một phần | `caramos` | từ chối |
| Có `caramos-ota`: CaramOS 1.x, hoặc Mint đã chạy `install-caramos-ota.sh` | `caramos-ota` | từ chối, chỉ sang Trung tâm cập nhật |
| Không phải Linux Mint | `not-mint` | từ chối |
| LMDE (file thông tin ghi "Cinnamon", nhưng không có bản Ubuntu bên dưới) | `lmde` | từ chối |
| Mint 20, 21 | `mint-old` | từ chối, chỉ cách nâng lên Mint 22 |
| Mint 27 | `mint-27` | từ chối, CaramOS 2.0 sẽ hỗ trợ |
| Bản Mint khác | `mint-new` | từ chối |
| Bản MATE, bản khác | `mate`, `edition` | từ chối |

Gói từ chối trong `preinst`, trước khi giải nén, nên máy còn nguyên như cũ. Lý do được in bằng tiếng Việt và tiếng
Anh. Trình cài gói có cửa sổ thường giấu phần chữ đó, nên người đang ngồi trước máy còn thấy một thông báo.

Khi Mint có bản 22.x mới, thêm bản đó vào `caramos_convert_code`, vào câu trả lời `mint-new` và vào `tests/machines.py`,
rồi ra bản mới của gói này.

## Trong gói có gì

- `apt/`: bản sao nguồn và khóa của PPA CaramOS (từ `caramos-ota`) và của kho Lotus (từ `caramos-settings-common`),
  cài vào `/usr/share/caramos-convert/apt/`. Gói không đặt gì vào `/etc/apt`: mở gói chưa phải là đồng ý chuyển, và
  người chọn "Để sau" không được nhận gói của CaramOS qua Trình quản lý cập nhật. Đổi khóa hay địa chỉ ở hai gói kia
  thì chép lại vào đây; test báo đỏ khi hai bên lệch nhau.
- `debian/postinst`: ghi lại ai đã mở gói, rồi khởi động dịch vụ. Dịch vụ đang chuyển dở thì để yên.
- `debian/prerm`: không cho gỡ gói khi máy đang chuyển dở, vì không còn gói thì không ai làm nốt được.
- `debian/postrm`: gỡ sạch (`purge`) thì xóa phần đã tải. Đường quay về (`/var/lib/caramos/before-caramos/`) và nhật ký
  `/var/log/caramos-convert.log` được giữ lại.

## Dựng và test

- `make test`: dựng gói ngay trên máy rồi chạy test. Test cài và gỡ gói trong một hệ thống giả của
  `packages/caramos-desktop/tests`, nên chỉ chạy được trong bản checkout đầy đủ và không chạy bằng root. Cần
  `debhelper`, `fakeroot`, `strace`, `gpg`.
- `make deb`: dựng trong container Ubuntu 24.04 và kiểm tra bằng lintian.

Gói **không bao giờ** đưa lên PPA: máy Linux Mint chưa có PPA của CaramOS nên không ai thấy gói ở đó. Vì vậy Makefile
không có `make source` và `make upload`.
