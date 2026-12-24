# Cổng GĐ4a: TC-OTA-01 (từ 1.0.12) và TC-OTA-02 (từ 1.3.3)

Ngày 24/12/2026, giờ Việt Nam. Hai máy chưa cập nhật lần nào, cài từ ISO phát hành, rồi để tự đi lên 1.7.0 như máy người dùng.

## Máy và cách làm

- Phòng thử trên devp (laptop không kịp chép ISO: 1 MB/s). Hai máy `qa-old-1012` và `qa-old-133`, 4 GB RAM, đĩa 30 GB.
- ISO: `old-1.0.12-cinnamon.iso` (sha256 `f8b155a4…`) và `old-1.3.3-cinnamon.iso` (sha256 `df27fa0d…`), đúng như SHA256SUMS của bản phát hành.
- Cài không người bấm: `tools/qa/convert/make-vm.sh base` với preseed của nó, thêm một dòng `success_command` ghi `STATS=no`
  vào `/etc/caramos-ota/stats.conf` của máy trước lần khởi động đầu. Bộ máy cũ (1.0.12, 1.3.3) không có phần đếm máy; bản mới
  đọc lại dòng đó, nên máy thử không bao giờ vào số đếm. Bộ công cụ của job 10b-1 (`t10b`), sửa cho hai máy này.
- Đường lên, theo thứ tự:
  1. Như máy người dùng hôm nay, chỉ với PPA chính: khởi động lại cho timer tự chạy, rồi lần kiểm hằng ngày và lần cập nhật
     nền như timer chạy, tới khi không còn gì đổi. Ghi bản đạt được.
  2. Rồi 1.7.0: PPA thử thay bằng kho giả có chữ ký của job 10b-7 đặt ngay trong máy (gói đóng số thật 1.7.0 từ `2e70e81b`),
     vì caramos-ota ~test14 đã bị xóa khỏi PPA thử (diễn tập dừng khẩn). Trang CaramOS của máy là trang giả trong máy (100 %
     cho mọi bản); từ bước này máy không hỏi trang thật nữa. Không cần bản giả một dòng cho số 1.7.0.
  3. Lần kiểm hằng ngày như timer chạy, tới khi máy ghi 1.7.0; khởi động lại; một lần kiểm nữa (không còn gì); xem màn hình.
     Gói Ubuntu của lần cập nhật nền để lại: mirror của phòng thử chỉ cho 0,4 MB/s hôm đó (133 tải 640 MB trong 25 phút).
     Lần cập nhật nền đang tải dở được dừng khi dpkg không chạy (như lúc tắt máy), timer của nó giữ lại cho lần khởi động đó.
     Cập nhật nền không phải điều OTA-01/02 xem; TC-OTA-06 có dòng riêng.

## Bước 1: chỉ PPA chính, như máy người dùng hôm nay

| | 1.3.3 (`qa-old-133`) | 1.0.12 (`qa-old-1012`) |
|---|---|---|
| Sau khi cài | `CaramOS 1.3.3 Cinnamon`, caramos-ota 1.3.3-0caramos1, App Center 0.2.2, `/etc/os-release` là symlink của base-files, audit 0 | `CaramOS 1.0.12 Cinnamon`, caramos-ota 1.0.12-0caramos1, audit 0 |
| Trung tâm cập nhật mở bằng tay | "CaramOS đã được cập nhật", 1.3.3 là mới nhất (ảnh `qa-old-133-before-uc`) | "CaramOS đã được cập nhật", hiện tại 1.0.12, mới nhất 1.0.12 (ảnh `qa-old-1012-before-uc`) |
| Khởi động lại, không ai bấm, chờ 4 phút | không có gì đổi: bộ máy cũ chỉ kiểm theo timer hằng ngày | không có gì đổi |
| Lần kiểm hằng ngày (như timer chạy) | 13:00 → 13:02: bộ máy 1.3.3 tự lên caramos-ota 1.6.0.1-0caramos2, các migration chạy hết, "Migration runner finished successfully", "Automatic update to 1.6.0.1 finished" | 13:03 → 13:06: 1.0.12 tự lên caramos-ota 1.6.0.1-0caramos2, các migration chạy hết, "Automatic update to 1.6.0.1 finished" |
| Lần cập nhật nền | lần 1: 250 gói Ubuntu, 0 gói CaramOS | lần 1: 253 gói, lần 2: 158, lần 3: 155, 0 gói CaramOS |
| Lần kiểm sau đó | "No CaramOS OTA updates are available", audit 0 | như vậy, audit 0 |

Vậy từ PPA chính, cả hai máy tự lên **1.6.0.1** ở lần kiểm hằng ngày đầu tiên có mạng, không ai phải gõ gì: 78 migration từ
1.3.3, 99 migration từ 1.0.12, chạy hết, 0 lỗi. Chỗ "kẹt" đã biết của hai bản cũ thấy đúng như ghi trong lịch sử phát hành:
Trung tâm cập nhật mở bằng tay không hỏi PPA nên nói "đã cập nhật" (sửa ở 1.5.1, nhưng máy kẹt không tự có bản sửa đó), và máy
1.0.x không tự cập nhật lúc bật máy khi mạng chưa vào (sửa ở 1.5.4.2). Người dùng chỉ cần để máy có mạng tới lần kiểm hằng ngày;
mở Trung tâm cập nhật bằng tay không giúp gì ở hai bản này. Máy nào kẹt thật vì nguồn phần mềm hỏng hay bị chặn Launchpad thì dùng lệnh cứu đã ghi:
`sudo apt-get update; sudo apt-get install -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold caramos-ota && sudo caramos-ota --upgrade --yes`.
Ở hai máy này không phải dùng.

Bước 1 dừng sau lần cập nhật nền đang chạy (không cắt apt), không đợi hết mọi gói Ubuntu: phần còn lại đi tiếp ở bước 2.

## Bước 2 và 3: lên 1.7.0 (TC-OTA-01, TC-OTA-02: đạt)

Kho giả trong máy (`apt-cache policy`): caramos-ota 1.7.0-0caramos1 từ "PPA thử" (kho giả). PPA chính hôm nay có
`caramos-desktop-*`, `caramos-settings-common` 1.7.0~test3 làm ứng viên, nhưng không gói nào kéo chúng vào, nên không cài.

| | 1.3.3 → 1.7.0 (`qa-old-133`) | 1.0.12 → 1.7.0 (`qa-old-1012`) |
|---|---|---|
| Lần kiểm hằng ngày 1 (13:35) | "CaramOS OTA engine updated: 1.6.0.1-0caramos2 → 1.7.0-0caramos1", bộ máy mới chạy lại, "installing CaramOS 1.7.0 (0 change(s), from 1.6.0.1)", "No pending migrations; finalizing release metadata for 1.7.0", "Migration runner finished successfully", "Automatic update to 1.7.0 finished" | giống hệt, 13:35:34 → 13:35:41 |
| Sau khởi động lại, lần kiểm nữa | "0 pending migration(s); target 1.7.0; available=False", "No CaramOS OTA updates are available" | như vậy |
| Tên hệ thống | `/etc/os-release` vẫn là symlink của base-files, `CaramOS 1.7.0 Cinnamon`, `/etc/lsb-release` 1.7.0, `/etc/issue` 1.7.0 | như vậy |
| dpkg --audit | rỗng | rỗng |
| Unit lỗi | không có | không có |
| Gói caramos-desktop | không gói nào; không có `/var/lib/caramos/handover-done` | như vậy |
| Crash trong lần khởi động sau | 0 (journal: không segfault, không core dump; cinnamon, nemo-desktop, fcitx5 chạy) | 0 |
| RAM sau khởi động | 946 MiB | 999 MiB |
| Màn hình (1920x1080) | desktop mới, Start menu, đồng hồ, khay có chữ "V" của bộ gõ; gõ Telex "tieengs vieetj" ra "tiếng việt"; Trung tâm cập nhật "CaramOS đã được cập nhật, bạn đang dùng bản mới nhất, 1.7.0" | như vậy; cửa sổ "Chào mừng" của Mint (ghi "CaramOS 1.7.0") hiện ở mỗi lần đăng nhập vì ô "Hiện cửa sổ này khi khởi động" bật từ lúc cài |
| App Center | 1.4.5 | 1.4.5 |

Ảnh: `plan-4a-release/shots-10b/qa-old-133-{before,after}-*.png`, `qa-old-1012-{before,after}-*.png` (controller tải lên).
Log của caramos-ota: [4a-ota-old-log.txt](4a-ota-old-log.txt).

Không có lỗi nặng (S1/S2) nào. Không có bước nào người dùng phải tự bấm hay gõ ở hai máy này.

## REG-01: Writer trên máy Cinnamon đang dùng

Theo ghi chú controller 12:58: trên `qa-old-1012` ở 1.7.0 (Cinnamon, máy 1.x lên qua OTA), 13:40 cài LibreOffice Writer như gói
văn phòng của App Center (`libreoffice-writer libreoffice-calc libreoffice-gtk3` từ Ubuntu, 4:24.2.7), mở Writer, gõ Telex
"Tieengs Vieetj" bằng Lotus: ra "Tiếng Việt" (chữ cuối còn gạch dưới vì Lotus đang soạn chữ, như thường). Bộ gõ: fcitx5, Lotus,
biến môi trường của phiên `GTK_IM_MODULE=fcitx`, `QT_IM_MODULE=fcitx`. Ảnh `qa-old-1012-reg01-writer`. Firefox, terminal và khay
đã được 10b-1 xem ([runs/10b-1](10b-1/README.md#reg-0117-sau-n)), nên dòng REG-01 của máy Cinnamon đang dùng đổi thành đạt.

## Lỗi nhỏ và chỗ chưa xem, để sau 1.7.0 (anh đồng ý 24/12)

- Máy cài từ ISO 1.3.3 có unit `casper-md5check.service` lỗi ngay sau khi cài (của casper, không phải của CaramOS); sau khi lên
  1.7.0 không còn unit lỗi nào.
- Bộ máy 1.6.0.1 (không phải 1.7.0): lần kiểm theo timer chạy đúng lúc lần cập nhật nền đang giữ dpkg ghi
  `[WARN] caramos-ota is up to date, but dpkg could not finish these packages: ?`. Dấu "?" thay cho tên gói; dpkg không hỏng
  (audit rỗng). Chưa xem 1.7.0 có ghi như vậy không.
- Log có một `[ERROR] System update: the install failed (exit code 1); no retry` lúc 13:34: do phép thử dừng lần tải gói Ubuntu
  (xem bước 3), không phải lỗi của máy.
- Gói Ubuntu chưa nâng hết (133 còn 384, 1012 còn 36) vì mirror chậm; Cinnamon của 1012 đã 6.6.9, của 133 còn 6.6.4. Màn hình
  và gõ tiếng Việt đúng ở cả hai. Chưa xem lại sau khi nâng hết.
- Chưa thử đăng nhập bằng mật khẩu ở màn hình đăng nhập: máy tự đăng nhập (như preseed cài), phiên mở bình thường.
- Writer hiện chữ tiếng Anh vì phép thử không cài `libreoffice-l10n-vi` (cài không kèm gói khuyên dùng); App Center có cài gói
  tiếng Việt hay không thì chưa xem ở đây.
- Chưa chạy `qa-golden diff` và REG-01 tới REG-17 trên hai máy này (M2 bước 2, 3): job này chỉ có OTA-01/02 và màn hình chính.
