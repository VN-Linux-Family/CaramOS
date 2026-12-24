# Task 10b-1: máy đang dùng, N=13

Máy trong phòng thử: `qa-b1-c` (Cinnamon) và `qa-b1-x` (Xfce), cài từ ISO 1.6.0 phát hành (base-caramos160c/x), rồi tự cập nhật như máy người dùng: lần kiểm hằng ngày đưa caramos-ota lên 1.6.0.1-0caramos2, các lần cập nhật nền chạy tới khi không còn gói nào để nâng. Lần đăng nhập đầu trả lời như phần đông người dùng: "Xong" ở cửa sổ chọn giao diện, "Để sau" ở phần chọn ứng dụng của App Center. Đếm máy tắt (`STATS=no`) trước lần kiểm đầu tiên. Ảnh 1920x1080 ở `plan-4a-release/shots-10b/` (controller tải lên). Giờ là giờ Việt Nam, ngày 24/12/2026.

## Các bước và số đo

| Bước | qa-b1-x (Xfce) | qa-b1-c (Cinnamon) |
|---|---|---|
| Trước: 1.6.0.1, hết gói để nâng (snapshot u16) | 07:59; RAM 692-693 MiB 60 s sau desktop; âm lượng 40%; audit 0 | 08:14; Doanh nghiệp dựng lúc 08:29 (caramos-business 0.4.2 từ PPA chính, vai trò quản trị, máy chủ nội bộ chạy); RAM 1017 MiB lúc chụp u16, không cùng cách đo với các dòng dưới |
| (a) PPA thử thêm vào, chỉ gói lẻ của N cài theo tên, timer kiểm vẫn bị mask | xfce4-caramos-plugin 2.20.0 → 2.21.0, gói lẻ duy nhất; RAM 702-704 MiB; không crash; audit 0 | caramos-business 0.4.2 → 0.4.3, gói lẻ duy nhất; máy chủ khởi động lại, vẫn "serving … on UDP 47021 and HTTP 47022", vai trò admin; audit 0 |
| (b) bỏ mask, lần kiểm hằng ngày như timer chạy, không ai bấm | 08:37 caramos-ota 1.7.0~test13-0caramos1 trong một lần kiểm; lần kiểm thứ hai: "CaramOS OTA engine is already up to date" | 08:55 caramos-ota 1.7.0~test13-0caramos1 trong một lần kiểm; lần thứ hai không còn gì |
| Sau N, khởi động lại | RAM 703-707 MiB; 3,1 s tới userspace, desktop 36 s sau kernel; không crash; audit 0 | RAM 983 MiB; 6,6 s tới userspace, desktop 13 s sau kernel; không crash; audit 0 |

Dòng log của lần kiểm (b) trên qa-b1-x, như máy ghi:

```
2026-12-24T08:37:48 [INFO] Skipping OTA self-update because --skip-self-update is set
2026-12-24T08:37:52 [INFO] Migration update detection complete: 0 pending migration(s); target 1.6.0.1; available=False
```

Sau (b) trên cả hai máy: `/etc/os-release -> ../usr/lib/os-release` (của base-files), không có gói `caramos-desktop` nào, không có `/var/lib/caramos/handover-done`, `/etc/caramos-ota/stats.conf` có chữ mới và vẫn `STATS=no`.

## Bản thử không mang số

`release_metadata.py` trong gói `caramos-ota_1.7.0~test13-0caramos1_all.deb` của PPA thử có `PRODUCT_VERSION = "1.6.0.1"`: `stamp_test_build.py` chỉ đóng số vào changelog và danh sách gói. Nên máy lên engine 1.7 mà vẫn ghi 1.6.0.1 ở mọi nơi ("target 1.6.0.1"). Số 1.7.0 vào cây ở Task 12 bước 4 (`prepare-release VERSION=1.7.0`).

Bản giả để xem phần ghi số (không phải đường thật): trên bản sao n13 của qa-b1-x, sửa đúng dòng đó thành `"1.7.0"` trong bản đã cài, rồi lần kiểm hằng ngày:

```
2026-12-24T08:49:50 [INFO] Migration update detection complete: 0 pending migration(s); target 1.7.0; available=True
2026-12-24T08:49:58 [INFO] No pending migrations; finalizing release metadata for 1.7.0
2026-12-24T08:49:58 [INFO] Migration runner finished successfully
```

`/etc/os-release` vẫn là symlink và ghi 1.7.0; lsb-release, issue, issue.net, caramos-release, linuxmint/info và menu GRUB đều 1.7.0 ([diff-x-n13-num.txt](diff-x-n13-num.txt)).

## qa-golden

- [diff-x-u16-n13.txt](diff-x-u16-n13.txt): qa-b1-x trước (a) → sau N, với [golden-allow-4a-in-use.txt](../../../golden-allow-4a-in-use.txt): 56 khác biệt được phép, 0 không được phép.
- Cinnamon: bản chụp n13-qa-b1-c đã có trong phòng thử lúc 09:00, chưa so được (xem "Còn mở").

## Lỗi cũ của 1.6.x thấy trên máy đầu tiên (S1)

Tắt máy giữa lần cập nhật nền đầu tiên của máy 1.6.0: preinst của network-manager treo lúc tắt máy, 15 phút, rồi systemd giết cả dpkg ([cut16-shutdown-journal.txt](cut16-shutdown-journal.txt)). Sau đó 1.6.0.1 không sửa được, và lần kiểm hằng ngày báo "Failed to update caramos-ota before checking/running migrations": máy đó không tự lên 1.7.0. Máy đã có caramos-ota 1.7 thì lần cập nhật nền tự chạy `apt-get --fix-broken install` ([cut16-cured-by-1.7-journal.txt](cut16-cured-by-1.7-journal.txt)). Chi tiết trong báo cáo của Task 10b-1.

## Còn mở

Từ 09:03 máy laptop không tới được máy mạnh (devp), nơi có phòng thử. Lúc đó đang chạy: REG-01..17 trên qa-b1-x (s11-regs, bắt đầu 09:01) và ảnh sau N của qa-b1-c. Chưa làm: so qa-golden của Cinnamon, gõ lại tiếng Việt trên Cinnamon, OTA-10, REP-03 phần nội dung gửi đi, PERF-02 trên máy 2 GB, máy đã tùy biến, OTA-03 từ 1.5.4 và 1.5.2, OTA-01, OTA-02, ~test14.
