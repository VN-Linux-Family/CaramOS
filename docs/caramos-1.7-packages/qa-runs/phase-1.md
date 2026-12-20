# Kết quả QA giai đoạn 1 (GĐ1)

Ghi lại các lần chạy test của GĐ1 theo [qa.md](../qa.md). Mỗi phần một lần chạy, có ngày, kết quả và chỗ còn thiếu. Phần nghiệm thu GĐ1 (hàng GĐ1 của qa.md mục 6) sẽ thêm vào cuối file.

## Chạy thử bấm giờ phát hành (TC-REL-01, M1 mục 4)

Ngày 20/12/2026. Giờ ghi theo UTC, lấy từ file bấm giờ ghi trong lúc chạy và từ log của các lệnh; các file này không nằm trong repo.

### Làm gì

Theo [plan-phase-0-1.md](../plan-phase-0-1.md), Task 11 Step 2, và các bước 1.7.x trong [release-process.md](../../release-process.md):

- Làm trên nhánh nháp `caramos-1.7-dryrun-scratch`, không bao giờ merge. PR mở để chạy check rồi đóng, vì merge sẽ đặt số 1.7.0 của caramos-ota lên nhánh trước khi phát hành.
- Thay đổi: một dòng trong phần mô tả dài của gói `caramos-settings-common` (`packages/caramos-desktop/debian/control`). GĐ1 chưa có file mặc định nào trong gói, nên kế hoạch chọn dòng này.
- `make -C packages/caramos-ota prepare-release VERSION=1.7.0` đóng số vào `scripts/config.sh`, changelog của caramos-ota, `release_metadata.py` và `constants.py`. Changelog của `caramos-desktop` để nguyên vì đã là `1.7.0-0caramos1`.
- `make -C packages/caramos-desktop upload-test N=2` chạy từ nhánh nháp. Phần chặn thấy trên PPA chính chỉ có bản `1.7.0~test1`, nên cho tải. Lệnh ký rồi tải `1.7.0~test2-0caramos1` lên `ppa:vietnamlinuxfamily/caram-os`.

### Bấm giờ

**Đồng hồ thứ nhất: từ lúc bắt đầu sửa tới khi Launchpad nhận gói.**

| Giờ (UTC) | Việc | Mất | Loại |
|---|---|---|---|
| 15:04:15 | Bắt đầu | | |
| 15:04:24 | Sửa xong dòng mô tả (bước 1 của 1.7.x) | 9 giây | tay |
| 15:04:24 | `prepare-release` xong (bước 3) | dưới 1 giây | tay |
| 15:04:42 | Commit, push, mở PR #257 (bước 5) | 18 giây | tay |
| 15:14:51 | Check xanh hết, 10/10 | 10 phút 9 giây | chờ CI |
| 15:15:06 | Đóng PR, không merge | 15 giây | tay |
| 15:15:24 | `upload-test N=2` tải lên xong (bước 6) | 18 giây | tay |
| 15:16:11 | Launchpad nhận gói (Accepted) | 47 giây | chờ Launchpad |

Tổng: **11 phút 56 giây**. Trong đó khoảng 10 phút chờ CI, khoảng 1 phút làm tay.

**Không tính: chờ Launchpad.** Từ Accepted (15:16:11) tới Published (15:30:00): 13 phút 49 giây (bước 7).

**Đồng hồ thứ hai: từ Published tới khi kiểm xong trên VM (bước 8).**

| Giờ (UTC) | Việc | Mất | Loại |
|---|---|---|---|
| 15:30:00 | Published | | |
| 16:20 | Lấy được khóa VM | khoảng 50 phút | chờ VM (VM đang dùng cho việc khác) |
| 16:23:50 | Kiểm xong trên VM | 3 phút 50 giây | tay |

Tổng: 53 phút 50 giây. Khoảng 50 phút trong đó là chờ khóa VM, không phải một bước phát hành.

Để so: bản `1.7.0~test1` (Task 10) tải lên lúc 13:05:57, dựng xong 13:08:07, Published 13:44:37, khoảng 39 phút từ lúc tải lên. Lần này, từ lúc tải lên (15:15:24) tới Published là 14 phút 36 giây.

### Kiểm trên VM

VM cài CaramOS 1.5.4.12 Cinnamon, đã đọc PPA chính nên không phải thêm nguồn. Lệnh chạy bằng file script copy vào VM.

- `apt-get install -y caramos-desktop-cinnamon` cài `caramos-desktop-cinnamon`, `caramos-settings-common`, `caramos-settings-cinnamon` và `caramos-branding`, cả bốn ở bản `1.7.0~test2-0caramos1`.
- `dpkg --audit` không báo gì.
- `caramos-ota --check` trả về 0 trước và sau khi cài.
- Lần chạy đầu, `caramos-ota --check` trả về 5. Nguyên nhân: một lần thử khác trên cùng VM để gói caramos-ota ở trạng thái hold của apt, nên bước tự nâng caramos-ota đã lỗi sẵn lúc 14:48 và 15:48, trước khi cài gói thử. Bỏ hold cho lần kiểm này thì cả hai lần `--check` đều qua. Lỗi này không do gói thử gây ra.
- Xong thì đưa VM về snapshot trước khi thử.

### Kết quả so với tiêu chí

Tiêu chí của kế hoạch: dưới 30 phút công người, không tính thời gian chờ Launchpad.

**Đạt.** Phần làm tay khoảng 5 phút (1 phút ở đồng hồ thứ nhất, 3 phút 50 giây ở đồng hồ thứ hai). Tính cả thời gian chờ CI thì khoảng 16 phút (11 phút 56 giây cộng 3 phút 50 giây). Chỉ không tính chờ Launchpad và chờ khóa VM.

### Chưa phủ

- **Chưa có file mặc định thật.** Thay đổi chỉ là một dòng mô tả gói. Kế hoạch ghi: chạy lại ở GĐ2 với một file mặc định thật, và kiểm thay đổi đó có trên VM. Lần này cũng không kiểm riêng dòng mô tả đã đổi trên VM.
- **Bước 2 và bước 4 của 1.7.x không có trong lần chạy.** Bước 2 là chạy test và `lp-build` trên máy mình; bước 4 là thêm mục `RELEASE_HISTORY` bằng tay. Kế hoạch không đưa hai bước này vào lần chạy thử, nên thời gian của chúng chưa được tính. Lần chạy ở GĐ2 nên tính cả hai.
- **Lệnh gõ liền nhau.** Người làm đã biết sẵn các lệnh. Người làm lần đầu sẽ mất thêm thời gian đọc [release-process.md](../../release-process.md).
- **Bước 6 chạy từ nhánh nháp,** không phải từ commit vừa merge như release-process.md viết, vì PR không được merge.
- **Chờ khóa VM** (khoảng 50 phút) là do VM dùng chung, không thuộc quy trình. Có VM riêng cho việc phát hành thì phần này mất.

### M1 mục 2 (số bước): chưa đạt

Lần chạy này chỉ đo M1 mục 4. M1 mục 2 đòi danh sách 1.7.x ngắn hơn 1.6.x. Theo [release-process.md](../../release-process.md), mục "So hai danh sách", hôm nay hai danh sách dài bằng nhau, 15 bước mỗi bên. 1.7.x chỉ còn 14 bước khi có phần tự sinh `RELEASE_HISTORY` từ changelog, và phần này chưa được giao cho giai đoạn nào. Vì vậy TC-REL-01 (mong đợi đạt M1 mục 2 tới 4) **chưa đạt trọn**: mục 4 đạt, mục 2 chưa.
