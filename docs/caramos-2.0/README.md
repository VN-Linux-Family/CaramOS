# CaramOS 2.0: Mint 27

Thư mục này giữ phần việc của CaramOS 2.0 trên Linux Mint 27 (Ubuntu 26.04 "resolute").

## Vì sao có nhánh này

Ngày 20/12/2026, chủ dự án quyết định tách mọi việc về Mint 27 ra khỏi bản 1.7.0, làm sau trên nhánh này:
- chuyển máy Mint 27 sang CaramOS;
- dựng gói cho resolute;
- ISO CaramOS 2.0;
- nâng máy 1.x lên 2.0.

Bản 1.7.0 chỉ làm trên Mint 22 (noble), trên nhánh `caramos-1.7-packages`.

## Tài liệu

| File | Nội dung |
|---|---|
| `release-notes.md` | Những dòng phải có trong ghi chú phát hành của 2.0. |
| `from-1.7-design.md` | Các đoạn về Mint 27 và hai nền, chép nguyên văn từ thiết kế và bộ QA của 1.7 (commit 464f649) trước khi tách. Đây là đầu vào cho thiết kế 2.0, chưa phải quyết định. |
| `research/mint27-kiem-tra.md` | Báo cáo tiếng Việt ngày 19/12: máy CaramOS có lên Mint 27 được không, migration có chạy trên Mint 27 không. |
| `research/mint27-migrations-audit.md` | Kiểm từng migration với Mint 27: 1 migration hỏng, 17 migration phải sửa. |

## Nhánh và cách nhận `main`

1.x và 2.x dựng từ cùng một nguồn. Nhánh `caramos-2.0` là `main` cộng thêm phần của Mint 27.

**2.0 nhận `main` vào ở mỗi lần phát hành của 1.x, và trước mỗi lần dựng ISO 2.0.** Ngày 24/12/2026, máy xem thử đầu tiên thiếu 47 thay đổi của 1.7.0 vì bỏ bước này: ISO được dựng từ một điểm cũ của nhánh 1.7. Trước khi dựng ISO 2.0:

1. `git fetch origin && git log --oneline HEAD..origin/main` phải trống. Còn dòng nào thì merge `origin/main` trước.
2. Merge, không rebase và không squash: `tools/release/upload.py` (`REFACTORS`) ghi mã của vài commit trên nhánh này, và chúng phải còn trong lịch sử.
3. Chỗ nào hai bên khác nhau thì lấy của `main`, trừ khi 2.0 có lý do viết sẵn.
4. Một bản vá hay một tệp chỉ dành cho noble thì xem 2.0 có cần bản tương ứng trong `series/resolute/` không. Test `packages/tests/test_series.py` báo khi thiếu.
5. Dựng ISO xong, cài một máy và xem các thay đổi vừa nhận có thật trên máy đó.
   Bản dựng tự dừng khi ISO 2.0 thiếu một gói mà ISO 1.x cuối cùng có và chưa ai ghi lý do (`tools/build/dropped-packages.tsv`). Chương trình người dùng vẫn cần thì thêm vào danh sách gói của 2.0, đừng ghi lý do cho qua.

## Phát hành 2.x

2.x phát hành từ nhánh này, 1.x vẫn từ `main`. Các bước nằm trong [release-process.md](../release-process.md): làm theo thứ tự chung, và đọc mục cuối của trang đó, "CaramOS 2.x: những chỗ làm khác", có cả ISO dựng trên máy của mình và cách dừng khẩn.

## Nhân Linux: đổi ở một chỗ

Mint 27 có nhân 7.0. CaramOS 2.x dùng nhân 7.3 trong kho của Ubuntu, qua danh sách gói `linux-generic-hwe-26.04-edge`.

Tên danh sách chỉ ghi ở **`caramos_ota/series.py`, trường `kernel` của dòng `resolute`**. Bước `step_kernel` của `scripts/packages.sh`, phép kiểm ảnh trong `tools/build/iso_image.py` và phần cập nhật hệ thống của máy đã cài đều đọc từ đó. Driver Check không cần đổi: công cụ của Ubuntu chọn module NVIDIA theo danh sách nhân đang có trên máy, rồi Driver Check cài thêm đúng danh sách đó. Nhờ vậy máy không bao giờ có module NVIDIA của danh sách này với nhân của danh sách kia.

**Trước khi phát hành 2.0.0, xem `linux-generic-hwe-26.04` đã có nhân 7.3 chưa** (`apt-cache policy linux-generic-hwe-26.04` trên Ubuntu 26.04):

- Có rồi thì đổi thành `generic-hwe-26.04`. Danh sách `-edge` nhảy sang nhân mới sớm hơn, không hợp cho máy người dùng.
- Chưa có thì giữ `generic-hwe-26.04-edge`.

Không lấy nhân 7.4 hay nhân nào ở ngoài kho của Ubuntu.
