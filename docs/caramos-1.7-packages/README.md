# CaramOS 1.7: chuyển sang gói .deb

Thư mục này chứa toàn bộ tài liệu của việc chuyển CaramOS từ "hook dựng ISO + migration" sang gói .deb. Theo quyết định của anh Dũng ngày 19/12/2026, cách làm mới tới máy người dùng ở bản **1.7.0**. Bản 1.6.0 vẫn làm theo cách cũ trên `main`.

## Nhánh

- **Mọi tài liệu và mọi việc của dự án này nằm trên nhánh `caramos-1.7-packages`,** tách khỏi `main`. Nhánh chỉ được gộp vào `main` khi phát hành 1.7.0.
- **Mỗi thay đổi** đi một nhánh con và một PR nhắm vào `caramos-1.7-packages`, không nhắm vào `main`.
- **CI:** `pr-checks.yml` hiện chỉ chạy cho PR vào `main`. Giai đoạn 1 sẽ thêm nhánh này vào danh sách để PR vào nhánh cũng được kiểm.
- **Đồng bộ:** nhánh định kỳ merge `main` vào để theo kịp các bản 1.6.x.

## Tài liệu

| File | Nội dung |
|---|---|
| `design.vi.md` | Bản thiết kế tiếng Việt, để đọc và duyệt. |
| `design.md` | Bản thiết kế tiếng Anh, bản gốc kỹ thuật. Đã qua 3 vòng soát. |
| `qa.md` | Tiêu chí nghiệm thu và bộ test QA: 164 test case, 15 test hồi quy, môi trường test, công cụ test, điều kiện xong từng giai đoạn, bảng truy vết. |
| `research/inventory.md` | Kiểm kê 217 mục tùy biến CaramOS hiện có (hook, overlay, migration, gói PPA), xếp theo loại. |
| `research/distro-research.md` | Cách Mint, Ubuntu, Pop!_OS, Zorin và elementary đưa cấu hình vào gói, có bằng chứng từ gói thật và thử dpkg. |
| `research/mint27-migrations-audit.md` | Kiểm từng migration với Linux Mint 27 (Ubuntu 26.04 "resolute"). |
| `research/mint27-kiem-tra.md` | Báo cáo tiếng Việt ngày 19/12: máy CaramOS có lên Mint 27 được không, migration có chạy trên Mint 27 không. |
| `qa-runs/` | Kết quả các lần chạy test (tạo khi bắt đầu test). |

## Trạng thái (20/12/2026)

- **Thiết kế:** anh đã duyệt. Đã trả lời 4 câu hỏi (mục 8 của thiết kế). Đã qua 3 vòng soát.
- **Lịch sử review:** PR #231 (nhắm vào `main`) đã đóng, không merge, vì tài liệu chuyển sang nhánh này.
- **Việc tiếp theo:** kế hoạch chi tiết cho giai đoạn 0 (kiểm tra trước, công cụ test) và giai đoạn 1 (khung gói, CI).
