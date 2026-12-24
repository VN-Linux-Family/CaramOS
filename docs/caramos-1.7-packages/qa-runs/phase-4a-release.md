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
