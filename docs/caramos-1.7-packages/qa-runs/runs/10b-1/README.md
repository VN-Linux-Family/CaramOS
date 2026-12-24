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

## OTA-10

qa-b1-c từ u16 (1.6.0.1, caramos-business 0.4.2 đã cài, xfce4-caramos-plugin không cài), PPA thử thêm vào, trang giả chạy ngay trong máy (`fake_landing.py` ở 127.0.0.1:8017, drop-in `CARAMOS_OTA_ROLLOUT_URL` cho bốn unit), máy ở nhóm 50.

```
09:28:33 [INFO] Rollout 1.7.0~test13: 5%
09:28:33 [INFO] Rollout 1.7.0~test13: waits (rollout): this computer's turn has not come (5%)
09:28:33 [INFO] CaramOS packages wait: rollout (this computer's turn has not come (5%))
09:28:50 [INFO] System update skipped: caramos-business (caramos-ppa)
09:28:50 [INFO] System update: nothing to install
09:29:11 [INFO] CaramOS packages wait: rollout (this computer's turn has not come (5%))
(trang giả đổi sang 100%)
09:29:31 [INFO] Rollout 1.7.0~test13: goes: it is out for every computer (100%), this computer's group is not looked at
09:29:31 [INFO] Updating CaramOS packages: caramos-business 0.4.2 → 0.4.3
```

Sau đó: caramos-business 0.4.3, vai trò admin, máy chủ "serving … on UDP 47021 and HTTP 47022", xfce4-caramos-plugin không cài, audit 0. Lần kiểm 1 cũng nâng caramos-ota 1.6.0.1 → 1.7.0~test13: bản 1.6.0.1 chưa có cổng phát dần.

## OTA-03

Từ 1.6.0: hai máy đầu (`qa-b1-c`, `qa-b1-x` cài từ ISO 1.6.0), như ở trên.

Từ 1.5.4 chưa cập nhật lần nào: `qa-b1-c` dựng lại lúc 10:56 từ đĩa gốc base-caramos154c, `qa-b1-x` lúc 11:27 từ base-caramos154x. Chỉ thêm PPA thử, giữ đếm máy tắt, rồi lần kiểm hằng ngày và lần cập nhật nền như timer chạy, tới khi không còn gói nào để nâng. Cinnamon ([ota03-c-154-log.txt](ota03-c-154-log.txt)):

- 10:57 lần kiểm đầu: engine 1.5.4 tự lên N (log ghi "1.6.0.1-0caramos2" vì bản thử không mang số), 30 migration chờ, chạy hết, "Migration runner finished successfully", 0 lỗi; 110 migration trong sổ.
- Bốn lần cập nhật nền tới hết gói, lần kiểm sau đó 0 migration chờ; audit 0.
- Số 1.7.0 bằng bản giả một dòng (như ở trên): "target 1.7.0; available=True", "No pending migrations; finalizing release metadata for 1.7.0"; `/etc/os-release` vẫn symlink và ghi 1.7.0; không gói caramos-desktop nào; không crash.
- Sau khởi động lại: RAM 935-938 MiB, desktop 34 s sau kernel. Màn đăng nhập, desktop (cửa sổ "CaramOS có giao diện mới" của Looks hiện ở lần đăng nhập đầu sau khi lên, như máy 1.5.4 lên 1.6), Start, Trung tâm cập nhật ("CaramOS đã được cập nhật", 1.7.0), Phòng máy, lịch, Cài đặt hệ thống, gõ "tiếng việt" đúng (ảnh `qa-b1-c-ota03-*`, `qa-b1-c-num-typing2-typing`).

Xfce (`qa-b1-x`): lần kiểm đầu lúc 11:28 đưa engine 1.5.4 lên N và chạy các migration như cũ, rồi các lần cập nhật nền tới hết gói. Lúc 11:45 ~test14 ra trên PPA thử, timer của máy tự lên caramos-ota ~test14 (trang thật chưa có dòng cho bản đó, nên 100%); gói mới ghi đè bản giả số lúc đó, nên lần đầu máy vẫn ghi 1.6.0.1 (ảnh `qa-b1-x-ota03-uc`). Đặt lại bản giả trên engine ~test14, lúc 12:02-12:05 ([ota03-x-154-log.txt](ota03-x-154-log.txt)):

- Tự cập nhật tắt: lần kiểm "target 1.7.0; available=True", "Automatic update: off ... the Update Center asks first"; Trung tâm cập nhật báo "CaramOS 1.7.0, bạn đang dùng 1.6.0.1" với nút "Cập nhật" (REG-02, ảnh `qa-b1-x-now-uc-new`).
- Bật tự cập nhật: "No pending migrations; finalizing release metadata for 1.7.0", "Automatic update to 1.7.0 finished". Sau khởi động lại: `/etc/os-release` vẫn symlink, os-release, lsb-release, issue, caramos-release ghi 1.7.0; không gói caramos-desktop, không bàn giao; không crash; audit 0; Trung tâm cập nhật "CaramOS đã được cập nhật, 1.7.0" (ảnh `qa-b1-x-now-uc-170`).
- Màn đăng nhập, desktop, Start, chuột phải, Phòng máy, khay, lịch, gõ "tiếng việt" đúng (ảnh `qa-b1-x-ota03-*`, `qa-b1-x-num-typing2-typing`).

Từ 1.5.2 (QA-C-152, QA-X-152), và OTA-01 (1.0.12), OTA-02 (1.3.3): không chạy được, xem "Còn mở".

## REP-03

Đếm máy chỉ bật khi cả bốn unit gửi tới trang giả trong máy, tắt ngay sau đó. Mã máy và mã nhóm che đi.

| | Chữ trong `stats.conf` (1.7) | Đã thấy gửi |
|---|---|---|
| id | "a number that changes every day" | qa-b1-c, qa-b1-x: 64 số hex |
| version | "the CaramOS version" | "1.6.0.1" (bản thử không mang số) |
| edition | "the edition" | "cinnamon", "xfce" |
| setting | "whether the computer is in a Computer Lab or in CaramOS Business" | "business" (qa-b1-c), "home" (qa-b1-x) |
| role | "its role there" | "admin" (qa-b1-c); máy ở nhà không có |
| org | "a group number that also changes every day" | 16 số hex (qa-b1-c); máy ở nhà không có |
| wait | "why a newer version is not installed yet: rollout, rollout-unreachable, not-published, not-downloaded, ppa-disabled, held, disk, battery, metered, in-use, no-network, failed and the like" | không có ở hai máy này: không bản CaramOS mới nào đang chờ lúc gửi. TC-REP-01 (máy cài từ ISO, cùng engine) thấy rollout, rollout-unreachable, not-published, not-downloaded, ppa-disabled, held, failed; TC-REP-02 thấy báo cáo chỉ có id, version, edition, setting, wait |

Nội dung gửi của qa-b1-c (n13, máy Doanh nghiệp):

```
{"id": "<64 số hex>", "version": "1.6.0.1", "edition": "cinnamon", "setting": "business", "role": "admin", "org": "<16 số hex>"}
```

Của qa-b1-x (1.5.4 → N, engine ~test14, ở nhà): `{"id": "<64 số hex>", "version": "1.6.0.1", "edition": "xfce", "setting": "home"}`.

## qa-golden

- [diff-x-u16-n13.txt](diff-x-u16-n13.txt): qa-b1-x trước (a) → sau N, với [golden-allow-4a-in-use.txt](../../../golden-allow-4a-in-use.txt): 56 khác biệt được phép, 0 không được phép.
- [diff-c-u16-n13.txt](diff-c-u16-n13.txt): qa-b1-c trước (a) → sau N: 65 khác biệt được phép, 0 không được phép (biểu tượng của caramos-business 0.4.3, `calendar.js` do postinst của caramos-ota 1.7 ghi lại bản vá âm lịch: lịch trước và sau giống hệt, `subscriptions.conf` của cupsd).
- [diff-c-cust.txt](diff-c-cust.txt): máy đã tùy biến (qa.md 2.4) trước → sau N: 0 không được phép; mọi chỉnh sửa của người dùng còn nguyên.

## REG-01..17 sau N

Chạy trên `n13` của cả hai máy (s11-regs), rồi những ảnh chưa rõ chụp lại ở `u16` và `n13` để so trước và sau (ảnh `qa-b1-*-reg13-*`, `qa-b1-*-u16-*`, `qa-b1-*-n13-*`).

| REG | Xfce | Cinnamon |
|---|---|---|
| 01 gõ tiếng Việt | Firefox, terminal, ô gõ thử đúng; Writer đúng sau khi cài LibreOffice | Firefox, terminal, ô gõ thử đúng (u16, a13, n13); máy không có bộ văn phòng |
| 02 Update Center | mở, "CaramOS đã được cập nhật" | như Xfce |
| 03 Control Center Xfce | bảng ở khay mở (âm lượng, mạng, lịch); chưa bấm từng trang | không áp dụng |
| 04 PrtSc, Super+Shift+S | ảnh vào clipboard; flameshot mở | như Xfce |
| 05 clipboard | CopyQ chạy; Super+V không thấy cửa sổ, ở u16 cũng vậy | Super+V hiện "Đã bật lịch sử clipboard", u16 cũng vậy |
| 06 Start, tìm tiếng Việt | "tep", "tế", "cài đặt" ra đúng | như Xfce |
| 07 New ▸ Folder | chuột phải desktop có "Mới ▸" (u16 và n13 như nhau); Thunar có "Tạo thư mục..." | không áp dụng (xem 17) |
| 08 máy in ảo | in 2 lệnh, giữ và thả hàng đợi, Hàng đợi in mở | như Xfce, có thông báo "Printing completed" |
| 09 file văn phòng | không có bộ văn phòng (phần chọn ứng dụng đã "Để sau"); cài LibreOffice thì docx mở bằng Writer, xlsx gắn với Calc | không có bộ văn phòng |
| 10 khóa màn hình | khóa lúc khoảng 25 phút, ở u16 cũng vậy (REG-10 ghi 10 phút) | chưa đo được: bộ công cụ phòng thử tắt khóa, lần đặt lại mặc định bị dconf hết giờ |
| 11 âm lượng sau khởi động | 35% giữ | 35% giữ |
| 12 Driver Check | mở, quét được | mở, quét được |
| 13 hình nền, theme ở tài khoản mới | chưa thử tài khoản mới | chưa thử tài khoản mới |
| 14 thông báo | thông báo thử phục vụ trong máy hiện | như Xfce |
| 15 tắt, khởi động lại | tắt 8 s, bật lại không lỗi, audit 0 | tắt 6 s, như Xfce |
| 16 hiệu ứng trên llvmpipe | không áp dụng | `desktop-effects-workspace` false, `startup-animation` false |
| 17 Nemo, chữ trên desktop | không áp dụng | chuột phải desktop có "Mới ▸"; chữ có viền tối nhưng mờ trên nền sáng, u16 cũng vậy |

Lượt thêm 11:40-12:20, trên hai máy lên từ 1.5.4 (sau N; Xfce đã tự lên engine ~test14). Phòng thử chạy 9 máy nên make-vm không cho quay về snapshot; các lượt này chạy trên máy như nó đang là, không qua snapshot:

- REG-02 Xfce: tự cập nhật tắt, bản 1.7.0 chờ (số bằng bản giả): Trung tâm cập nhật báo "CaramOS 1.7.0, bạn đang dùng 1.6.0.1", nút "Cập nhật" (xem OTA-03).
- REG-03 Xfce: bảng ở khay, từng trang: thiết bị phát, thiết bị thu, mạng dây (địa chỉ, cổng, DNS), VPN, chế độ nguồn, màu nhấn mở; Wi-Fi, Bluetooth không có thiết bị trên máy ảo.
- REG-05 Xfce: Super+V lần đầu bật lịch sử; sau ba lần chép, Super+V có đủ ba mục.
- REG-13 hai bản: tài khoản mới "moi" (adduser): theme, icon Tela-circle, con trỏ Bibata-Modern-Classic-CaramOS, font Be Vietnam Pro 10, hình nền CaramOS; đăng nhập lần đầu ra giao diện CaramOS và cửa sổ chào lần đầu.
- REG-10 Cinnamon: khóa màn hình trả về mặc định (idle-delay 900 s, lock-enabled, lock-delay 600 s); ở phút 26 màn hình chờ đang chạy, bấm phím thì máy đòi mật khẩu của Caram (ảnh `qa-b1-c-num-idle`, `qa-b1-c-now-office-writer2`). Đo lại từng phút: màn hình chờ bật ở phút 15, phút 26 bấm phím thì đòi mật khẩu (ảnh `qa-b1-c-now-idle26-key`).
- REG-01, REG-09 Cinnamon: cài LibreOffice như khi chọn bộ văn phòng: docx mở bằng Writer (ảnh `qa-b1-c-num-office-docx`); xlsx gắn với Calc.

Thanh tác vụ Xfce: ở u16 có khe giữa thanh chính và cụm khay (tại x = 1280), ở n13 liền một dải. Lý do: máy cài ở 1280 px, phép thử đổi sang 1920; 1.6.0.1 giữ ảnh dải 1280 px, caramos-ota 1.7 làm lại ảnh theo bề rộng màn hình (74323b4a). Máy cài thẳng ở 1920 thì đã có dải 1920 từ trước.

## Lỗi cũ của 1.6.x thấy trên máy đầu tiên (S1)

Tắt máy giữa lần cập nhật nền đầu tiên của máy 1.6.0: preinst của network-manager treo lúc tắt máy, 15 phút, rồi systemd giết cả dpkg ([cut16-shutdown-journal.txt](cut16-shutdown-journal.txt)). Sau đó 1.6.0.1 không sửa được, và lần kiểm hằng ngày báo "Failed to update caramos-ota before checking/running migrations": máy đó không tự lên 1.7.0. Máy đã có caramos-ota 1.7 thì lần cập nhật nền tự chạy `apt-get --fix-broken install` ([cut16-cured-by-1.7-journal.txt](cut16-cured-by-1.7-journal.txt)). Chi tiết trong báo cáo của Task 10b-1.

## Lỗi nhỏ và chỗ chưa xem, để sau 1.7.0 (anh đồng ý 24/12)

- REG-10 trên Xfce: máy 1.x tắt màn hình ở phút 10 và khóa ở khoảng phút 25 (light-locker đếm 15 phút sau khi màn hình tắt), không phải 10 phút như REG-10 ghi. Máy vẫn tự khóa và đòi mật khẩu. Ở 1.6.0.1 cũng vậy, N không đổi gì (S3, có từ 1.6.0).
- REG-10 trên Cinnamon: mặc định là màn hình chờ ở phút 15 và khóa sau đó 10 phút (lock-delay 600 s), tức phút 25, không phải 15+5 như qa.md ghi; máy cài từ ISO cũng vậy. Trên máy phòng thử, bộ công cụ tắt khóa, đã trả về mặc định trước khi đo.
- REG-09 trên Cinnamon: ảnh mở xlsx bằng Calc bị hộp khôi phục tài liệu của LibreOffice che (phép thử đóng Writer bằng cách giết tiến trình); chỉ thấy xlsx gắn với Calc trong `xdg-mime`.
- REG-13: tài khoản mới mở ở 1280x800 vì màn hình của tài khoản đó chưa đặt 1920x1080 như tài khoản chính; ảnh chụp ở cỡ đó.
- REG-03: trang Wi-Fi và Bluetooth không mở được trên máy ảo (không có thiết bị); TC-REG-03 của máy cài từ ISO (10b-4) đã xem hai trang đó với thiết bị giả.
- REP-03: các mã chờ disk, battery, metered, in-use, no-network (có từ 1.5.4.2, không mới ở 1.7) không xem lại ở lượt này; mã chờ không thấy trên chính máy 1.x vì lúc gửi không có bản mới nào chờ.
- Ô tìm nhanh của nemo-desktop (gõ khi không có cửa sổ nào) nhận Telex thành "tieengs việt": chữ đầu không thành tiếng Việt. Có từ trước N (S4).

## Còn mở

- OTA-01 (1.0.12), OTA-02 (1.3.3) và phần 1.5.2 của OTA-03: ba ISO tới phòng thử lúc 11:43 (`$CARAMCONV_DIR/iso/old-*.iso`, sha256 khớp). Phòng thử chạy 9 máy của các job khác, make-vm không cho dựng đĩa gốc; cài ISO và lên N mất hơn một giờ mỗi máy, không kịp giờ đóng số 13:15. Bộ công cụ đã sẵn (`old1012c`, `old133c`, `old152c` trong make-vm của job, kịch bản s25).
- TC-ROL-15: cần một bản thử caramos-business mới hơn 0.4.3 và một bản caramos-ota ghi nó.
- TC-PERF-02: đã chuyển cho job 10b-4 (ghi chú controller 10:08).
- Số 1.7.0 ở mọi dòng xem bằng bản giả một dòng; xem lại một lần với N đã đóng số.
