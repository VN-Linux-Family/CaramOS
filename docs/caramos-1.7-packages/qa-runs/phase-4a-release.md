# Kết quả QA của việc phát hành 1.7.0 (GĐ4a, phần phát hành)

Ghi lại các lần chạy thử theo [plan-phase-4a-release.md](../plan-phase-4a-release.md) và [qa.md](../qa.md). Mỗi phần một lần chạy, có ngày, kết quả và chỗ còn thiếu.

## Đọc danh sách 12 bước như người lạ (TC-REL-01, việc 8)

Ngày 23/12/2026, giờ Việt Nam. Người đọc chưa từng phát hành theo danh sách mới; chỉ bắt đầu từ AGENTS.md và [release-process.md](../../release-process.md). Làm trên một clone nháp của nhánh việc 8, nhánh `scratch-1.7.0.1`, với một bản giả 1.7.0.1, tới bước 4. Không push, không mở PR, không tải gì lên; clone đã xóa. Thời gian đọc của một người được ước theo số chữ, 150 chữ một phút; thời gian chạy lệnh là giờ thật.

| Bước | Làm gì | Giờ | Kết quả |
|---|---|---|---|
| Đọc phần đầu tới hết bước 4 | 427 chữ | khoảng 3 phút | Đủ để bắt đầu |
| 1 | Thêm `clock-show-seconds=true` vào `packages/caramos-desktop/gschema/50-cinnamon.override`, commit | 14:45:32 – 14:45:33 | Xong. Với 1.7.0.1 thật còn cần một migration có `superseded_by_package` cho máy 1.x; câu ở bước 1 lúc đầu không nói viết nó ở đâu (vấp 1) |
| 2 | `make -C packages/caramos-desktop test` trên máy mạnh (`remote/rtest.sh`) | 14:45:37 – 14:53:33 (382 giây chạy, phần còn lại chờ chỗ trên máy mạnh) | 1251 test, 29 lỗi trong 2 file. 3 lỗi của `test_defaults.py` là do chính thay đổi ở bước 1: khóa mới phải có một dòng trong `tests/data/effective-defaults/50-cinnamon.tsv`. Thông báo lỗi chỉ in tên khóa, không in tên bảng; tên bảng nằm trong docstring đầu file test (vấp 3, ghi cho người giữ `caramos-desktop`). 26 lỗi còn lại ở `test_upload_test.py`, một trong bốn file cũ mà việc 15 bỏ, không liên quan tới bước này |
| 2 | `make -C packages/caramos-desktop lp-build` | | Không chạy: container Docker của nó không giới hạn bộ nhớ, máy này thiếu bộ nhớ. Job `desktop-launchpad` của PR chạy đúng việc này |
| 3 | `prepare-release VERSION=1.7.0.1` | 14:46:42 – 14:46:46 | Dừng, đúng như bước 3 báo trước: `caramos-business` 0.4.3 và `xfce4-caramos-plugin` 2.21.0 còn `UNRELEASED`. Câu của bước 3 lúc đầu bảo "với một số mới", trong khi lệnh chỉ đòi tăng số khi PPA đã có số đó (vấp 2) |
| 3 | Đổi hai chữ `UNRELEASED` thành `noble`, chạy lại | 14:46:58 – 14:47:02 | Ghi sáu file, như lệnh in ra |
| 3 | Viết khối ghi chú (4 dòng), `release-history` | 14:47:15 – 14:47:17 | `release_history.py` có mục mới |
| 3 | `check-release VERSION=1.7.0.1` | 14:47:18 | Dừng: 33 hình chưa rõ nguồn. Đúng: chưa phát hành được khi chủ dự án chưa xác nhận nguồn hình (việc 11). Lệnh in đủ tên file phải sửa |
| 3 | Thử lại sau khi giả xác nhận nguồn trong bản nháp | 14:47:30 – 14:47:42 | Lần đầu còn 5 hình nền của `caramos-desktop` (file `copyright.d/40-pictures` chỉ hiện ra sau khi các file kia đã sạch); lần hai qua, exit 0 |
| 4 | PR vào `main` | | Không làm (không push). PR sẽ có 10 file, 37 dòng thêm, 8 dòng bớt |

**Công người tới bước 4,** không tính lúc chờ test: khoảng 3 phút đọc, cộng 2 phút gõ lệnh và sửa file, cộng việc viết ghi chú. Thử tới PPA thử (M1 mục 4, dưới 30 phút) để việc 10 bấm giờ.

**Tìm và đọc phần dừng khẩn.** Từ AGENTS.md (mục Cấu hình Version, nay có câu chỉ tới "Dừng khẩn") sang release-process.md, rồi tới tiêu đề "Dừng khẩn": dưới nửa phút. Cả phần dài 652 chữ, khoảng 4 phút rưỡi đọc hết. Phần cần cho cách 1 (đặt 0%) là hai dòng, dưới một phút; bốn bước của cách 2 khoảng một phút rưỡi. Bảng và danh sách tám loại máy đọc sau, khi đã dừng xong. Chưa ai bấm thật trên `/quan-tri` hay Launchpad: việc 10 bấm giờ cách 2.

**Đã sửa sau lần đọc:** vấp 1 (bước 1 chỉ tới `MIGRATIONS.md`, trường `superseded_by_package`), vấp 2 (bước 3: "tăng số khi PPA đã có số ấy"), và AGENTS.md có câu chỉ tới "Dừng khẩn". Vấp 3 thuộc test của `caramos-desktop`, không thuộc danh sách bước.

## Cả chuỗi trên PPA thử (việc 10: TC-REL-01, TC-REL-02, TC-REL-04 "phần thử", TC-PKG-08)

Ngày 23 và 24/12/2026, giờ Việt Nam. Mọi gói đi lên `ppa:vietnamlinuxfamily/caram-os-test`; PPA chính chỉ được hỏi với `--check-only`. Hai máy thử là `caram2a` (Cinnamon) và `caramxfce2a` (Xfce), cài từ ISO 1.5.4, đã cập nhật tới 1.5.4.12.

**Kết luận:** lệnh `make upload-test` chạy được với Launchpad thật. Máy 1.6.0.1 nhận được bản thử qua lần kiểm hằng ngày, và các gói desktop cài được từ PPA thử. Dừng khẩn làm được: 35 phút sau khi xóa, PPA thôi phát bản lỗi. Commit đã đóng số 1.7.0 cũng đi hết con đường này (N=16): sau một lần kiểm hằng ngày, máy 1.6.0.1 thành CaramOS 1.7.0.

### Các lượt gửi

| N | Commit | Gửi gì | Giờ | Kết quả |
|---|---|---|---|---|
| 12 | c861c4db | chỉ `caramos-artwork` 0.1 | 23/12, 21:14 – 21:16 | Launchpad nhận, nhưng gói `medium` phải chờ tới 23:19 mới có máy dựng. Tôi dừng lượt này lúc 22:14 để sửa cho mọi gói đi với `urgency=high` (#474). Các gói sau của N=12 không gửi |
| 13 | 3a4588e8 | `caramos-business` 0.4.3, `caramos-gtk-trim` 1.0.0, `xfce4-caramos-plugin` 2.21.0, `caramos-artwork` 0.2, `caramos-desktop`, `caramos-ota` | 24/12, 03:46:21 – 03:48:39 | Cả sáu gói dựng xong lúc 04:03, không gói nào lỗi. PPA có đủ lúc 06:20, máy thấy từ 06:23 tới 06:25 |
| 14 | e4613306 | `xfce4-caramos-plugin` 2.21.1, `xfce4-docklike-plugin` 0.4.2-0caramos3, `xfce4-panel` 4.18.4-1ubuntu0.1+caramos1, `caramos-desktop`, `caramos-ota` | 24/12, 07:26:40 – 07:32 | Cả năm gói đã gửi, dù bị cắt ngang một lần (xem dưới). Launchpad nhận hết lúc 07:33. Máy dựng bắt đầu lúc 10:58, sau 3 giờ 25 phút, và dựng xong cả năm lúc 11:14, không gói nào lỗi |
| 15 | eb381aa7 | `caramos-desktop`, `caramos-ota` (các gói lẻ giống N=14) | 24/12, từ 11:03 | Đi theo thứ tự thường, không có `TOGETHER=1`. `caramos-desktop` chỉ được gửi lúc 11:52, sau khi PPA phát ba gói lẻ của N=14 từ 11:45. Nó dựng xong lúc 12:16. PPA phát nó lúc 13:37, và lệnh gửi `caramos-ota` lúc 13:42 |
| 16 | 7ede4269, commit đã đóng số 1.7.0 | `xfce4-caramos-plugin` 2.22.0, `caramos-desktop`, `caramos-ota` | 24/12, 14:44:22 – 14:46 | Gửi trong 2 phút, bằng `TOGETHER=1`. Dựng xong cả ba lúc 15:04, PPA phát đủ lúc 15:30: 45 phút từ lúc gửi tới lúc máy cài được |

N=13, N=14 và N=16 gửi bằng `TOGETHER=1` (mọi gói một lượt, chờ một lần), vì Launchpad ghi lại kho chậm.

### Công người và thời gian chờ (TC-REL-01, M1 mục 4)

Một người làm bước 5 mất khoảng **5 phút**: đọc bước 5, chuyển tới commit vừa merge, mở khóa chữ ký, chạy lần kiểm bản vá Cinnamon khi lệnh đòi, gõ `make upload-test`, rồi xem bảng cuối. Lệnh không hỏi gì trên PPA thử. Cộng với khoảng 5 phút của bước 1 tới 4 (phần trên), cả lượt phát hành thử vẫn dưới 30 phút công người. Con số 5 phút là ước theo việc phải làm, vì người chạy lần này là trợ lý chứ không phải một người mới.

| Chờ gì | Bao lâu |
|---|---|
| Các kiểm tra trên commit vừa merge phải xanh | khoảng 35 phút |
| Dựng và ký gói trên máy mình, rồi gửi | 2 phút (6 gói), 5 phút (5 gói, có một lần bị cắt) |
| Launchpad hiện gói đã nhận | 1 tới 9 phút |
| Launchpad dựng gói `high` | N=13, gửi lúc 03:48: bắt đầu sau 20 giây, xong hết sau 15 phút. N=14, gửi lúc 07:30: bắt đầu sau 3 giờ 25 phút, xong hết sau 16 phút nữa. N=15, gửi lúc 11:52 và 13:42: bắt đầu sau 18 và 4 phút. N=16, gửi lúc 14:46: bắt đầu sau 2 phút |
| Launchpad dựng gói `medium` | 2 giờ (`caramos-artwork` 0.1 ở N=12); 12 tới 19 giờ (các bản trước đó) |
| Từ lúc dựng xong tới lúc PPA có gói | 2 giờ 17 phút (N=13), 31 phút (N=14), 81 và 32 phút (hai gói của N=15), 26 phút (N=16), 1 giờ 45 phút (`caramos-ota` 1.6.0.1 trên PPA chính) |

### Từ chối và cắt ngang

| Thử | Kết quả |
|---|---|
| `upload.py caramos-ota --ppa main --check-only` và `release.py upload --ppa main --version 1.7.0 --check-only` | Từ chối cả hai, không gửi gì. Lý do in ra gồm: chưa có tag, chưa qua PPA thử, còn thiếu gói |
| `upload.py caramos-desktop --ppa main --check-only` khi ~test14 dựng xong nhưng chưa cài được | Từ chối: chưa có tag (3), chưa có `caramos-artwork` 0.2 trên PPA chính (7), chưa thử vì PPA thử còn phát ~test13 (9) |
| `upload.py caramos-desktop --ppa main --check-only` từ commit của N=13, khi ~test14 đã cài được | Từ chối: file khác với bản đã thử là ~test14 (9) |
| `upload.py caramos-ota --ppa test --n 15 --check-only` khi `caramos-desktop` ~test15 chưa lên | Từ chối: `caramos-desktop` ~test15 chưa có (7), các gói lẻ của bản này chưa cài được (8) |
| Commit chưa merge | Từ chối (kiểm 3, 4) |
| Commit mới hơn lần kiểm bản vá Cinnamon gần nhất | Từ chối (kiểm 11), kèm lệnh phải chạy |
| `make -C packages/caramos-ota upload-test N=13` khi 13 đã lên | Từ chối (kiểm 2) |
| `make upload-test N=13` chạy lại | Không gửi gì |
| Ctrl-C lúc 03:53:10, khi N=13 đang chờ Launchpad | Thoát với mã 130, không để lại thư mục nào. Chạy lại đúng lệnh đó: chờ tiếp, không gửi lại gói nào |
| Ctrl-C lúc 07:29:42, khi N=14 mới gửi được hai trong năm gói | Thoát với mã 130. Chạy lại đúng lệnh đó: nhận ra hai gói đã gửi, chỉ gửi ba gói còn lại |

### Trên máy

| Thử | Cinnamon (`caram2a`) | Xfce (`caramxfce2a`) |
|---|---|---|
| 1.5.4.12 (đủ bản vá của Mint) lên 1.6.0.1 từ PPA chính, qua lần kiểm hằng ngày | PASS, khoảng nửa phút | PASS, khoảng nửa phút |
| 1.6.0.1 lên ~test13, có người đang đăng nhập, qua lần kiểm hằng ngày | PASS: `caramos-ota` ~test13 | PASS: `caramos-ota` ~test13 và `xfce4-caramos-plugin` 2.21.0 |
| Cài các gói desktop ~test13 theo tên (TC-PKG-08) | PASS: 5 gói mới, 0 gói bị gỡ | PASS: 6 gói mới, 0 gói bị gỡ |
| 1.6.0.1 lên ~test14 qua lần kiểm hằng ngày, rồi cài các gói desktop ~test14 theo tên | PASS: `caramos-ota` ~test14; 5 gói mới, 0 gói bị gỡ | PASS: `caramos-ota` ~test14 và `xfce4-caramos-plugin` 2.21.1; 6 gói mới, 0 gói bị gỡ |
| 1.6.0.1 lên bản đóng số 1.7.0 dựng trên máy mình (không gửi đi đâu), chủ dự án tự bấm trong Trung tâm cập nhật | PASS: báo có 1 bản cập nhật, bấm cập nhật xong thì `/etc/caramos-release` ghi 1.7.0 | PASS, dùng ổn định, không thấy lỗi |
| Nửa bản phát hành (24/12, 13:38 – 13:44): PPA có `caramos-desktop` ~test15 mà chưa có `caramos-ota` ~test15, máy đang ở ~test14 | PASS: lần kiểm hằng ngày không đổi gì. Người dùng tự chạy `apt-get dist-upgrade` thì 15 gói lên bản mới, trong đó có 4 gói desktop ~test15, 0 gói bị gỡ | PASS: lần kiểm hằng ngày không đổi gì. `apt-get dist-upgrade` đưa 11 gói lên bản mới, trong đó có 4 gói desktop ~test15, 0 gói bị gỡ |
| 1.6.0.1 lên ~test16 qua lần kiểm hằng ngày, không ai bấm gì | PASS: `caramos-release`, `os-release`, `lsb-release`, `issue` và Trung tâm cập nhật đều ghi 1.7.0; lần kiểm sau không còn gì để cập nhật | PASS, như bên Cinnamon; thêm `xfce4-caramos-plugin` 2.22.0, `xfce4-docklike-plugin` 0.4.2-0caramos3 và `xfce4-panel` +caramos1 |
| Sau mỗi bước: `dpkg --audit`, `apt-get check`, dịch vụ lỗi, khởi động lại | không báo gì, desktop lên bình thường | không báo gì, desktop lên bình thường |

`apt-cache policy` cho thấy bản đang cài là `~test13`, lấy từ `caram-os-test`. Máy 1.6 chỉ nhận `caramos-ota` và gói lẻ; các gói desktop tới máy cũ ở bản bàn giao 1.7.0.n. Các bản thử trước N=16 vẫn tự xưng là 1.6.0.1 trong `caramos-ota --version` và trong log, vì đóng số thử chỉ đổi changelog; từ N=16, commit đã đóng số nên chúng ghi 1.7.0 ([tools/build/README.md](../../../tools/build/README.md)).

### Lỗi tìm ra nhờ Launchpad thật, đã sửa

| Lỗi | Hậu quả | Sửa |
|---|---|---|
| Gói gửi với `urgency=medium` | chờ máy dựng nhiều giờ | mọi gói đi với `high` (#474) |
| `caramos-ota` 1.6.0.1-0caramos1 không dựng được trên Launchpad (test cần thư mục nhà) | bản 1.7 cũng sẽ lỗi như vậy | #459, vào nhánh 1.7 qua #473 |
| Chờ PPA quá 2 giờ thì lệnh bỏ cuộc | N=13 đã phải chờ 2 giờ 17 phút | chờ tới 8 giờ (#477) |
| Bốn nhóm chờ nhau trên PPA thử | mỗi lượt thử có thể mất cả ngày | `TOGETHER=1`, chỉ cho PPA thử (#477) |
| Một câu trả lời "không có gói này" sau khi gói đã hiện | sau một giờ lệnh báo nhầm là Launchpad không nhận | gói đã thấy một lần thì không tính là thiếu (#481) |
| Launchpad có hai máy giữ sẵn câu trả lời, cũ tới nửa giờ | N=13 chờ thêm hơn 20 phút sau khi mọi gói đã có; trên PPA chính có thể từ chối nhầm `caramos-ota` | hỏi Launchpad kèm yêu cầu không lấy bản lưu (#483) |

### Các hàng của cổng GĐ4a

#### REL-01

Đạt M1 mục 2 tới 4:

- mục 2: danh sách bước ngắn hơn của 1.6.x, xem "So với 1.6.x" trong [release-process.md](../../release-process.md);
- mục 3: `prepare-release` đưa cả bộ lên số mới và ghi số của các gói PPA vào danh sách của bản, đã chạy với bản giả 1.7.0.1 (phần trên);
- mục 4: từ sửa một file mặc định tới khi gói nằm trên PPA thử mất khoảng 10 phút công người, dưới 30 phút. Đây là hai lần đo ghép lại: bước 1 tới 4 với bản giả 1.7.0.1, bước 5 với N=13 và N=14. Cả hai đều do trợ lý làm, số phút của người là ước theo chữ phải đọc và lệnh phải gõ.

#### REL-02

- `caramos-ota` bị từ chối khi `caramos-desktop` cùng bản chưa cài được từ PPA đó: có, hỏi Launchpad thật lúc 11:34 ngày 24/12.
- Gói chưa cài được từ PPA thử bị từ chối lên PPA chính: có, cùng lúc.
- Mã nguồn khác với bản đã thử bị từ chối lên PPA chính: có, từ commit của N=13 (3a4588e8), `caramos-desktop` bị từ chối vì các file của nó khác bản đã thử là ~test14.
- "Published" nghĩa là máy cài được: N=15 chờ tới khi file `Packages` có đủ gói, dù Launchpad đã dựng xong từ 11:14.
- Mỗi lúc chuỗi mới lên được một phần: `test_half_release.py` trong CI, với apt thật.

#### REL-04, phần thử

| Việc | Kết quả |
|---|---|
| Cả chuỗi bằng một lệnh | `make upload-test N=13`, `N=14` và `N=15` |
| Cắt ngang rồi chạy lại | N=13 lúc đang chờ, N=14 lúc mới gửi hai trong năm gói. Không gói nào bị gửi hai lần hay bị bỏ sót |
| ISO cùng số N | [lần dựng 51501739088](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51501739088) với `test_n=15`, từ đúng commit eb381aa7: hai bản đều xanh, 25 phút, các gói CaramOS trong đó mang số ~test15 |
| `caramos-desktop` cài được rồi mới tới `caramos-ota` | Có, với N=15 theo thứ tự thường: ba gói lẻ được PPA phát lúc 11:45, `caramos-desktop` được gửi lúc 11:52; `caramos-desktop` được phát lúc 13:37, `caramos-ota` được gửi lúc 13:42. Trước đó lệnh từ chối `caramos-ota` ~test15 khi chưa có `caramos-desktop` ~test15 |
| Dừng khẩn | xem [ROL-08](#rol-08) |
| PPA chính | chỉ kiểm (`--check-only`), không tải gì |

#### ROL-08

Ngày 24/12/2026, bằng cách 2 của "Dừng khẩn" (gỡ khỏi PPA).

| Lúc | Việc |
|---|---|
| 12:11:44 | xóa `caramos-ota` ~test14 khỏi PPA thử. Launchpad ghi "Deleted" ngay |
| 12:47:18 | PPA thôi phát nó, sau **35 phút**. Lần đo trước (~test3) là 87 phút. Máy kiểm tra trong quãng này vẫn nhận bản bị dừng |

| Máy, sau 12:47 | Kết quả |
|---|---|
| Xfce ở 1.6.0.1, chưa nhận ~test14 | lần kiểm hằng ngày giữ nguyên `caramos-ota` 1.6.0.1-0caramos2. Trung tâm cập nhật ghi "CaramOS is up to date", bản 1.6.0.1. Các gói desktop ~test14 còn trên PPA nhưng không gói nào tự vào máy |
| Cinnamon đã ở ~test14 | lần kiểm hằng ngày không đổi gì, khởi động lại desktop lên bình thường |
| Cả hai | `dpkg --audit` rỗng, `apt-get check` không lỗi, không dịch vụ nào lỗi |

Bản kế tiếp, ~test15, được PPA phát lúc 14:32. Mỗi máy nhận nó chỉ sau một lần kiểm hằng ngày, không ai bấm gì: máy Xfce từ 1.6.0.1, máy Cinnamon từ ~test14 (cùng các gói desktop ~test15). Sau đó `dpkg --audit` rỗng, `apt-get check` không lỗi, khởi động lại bình thường.

Việc xóa làm qua API của Launchpad, cùng yêu cầu "Request deletion" như trên trang web; tên các nút trên trang thì chưa ai đối chiếu, vì cần đăng nhập.

### Còn mở

| Việc | Vì sao còn mở |
|---|---|
| Máy cài từ ISO của N (2e việc 15, bước 2 và 3) | Làm trong cổng, phần 10b-2, trên ISO dựng với `test_n=13` |
