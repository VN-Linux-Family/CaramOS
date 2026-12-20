# CaramOS 2.0: Mint 27

Thư mục này giữ phần việc của CaramOS 2.0 trên Linux Mint 27 (Ubuntu 26.04 "resolute"). Phần này chưa làm.

## Vì sao có nhánh này

Ngày 20/12/2026, anh Dũng quyết định tách mọi việc về Mint 27 ra khỏi bản 1.7.0, làm sau trên nhánh này:
- chuyển máy Mint 27 sang CaramOS;
- dựng gói cho resolute;
- ISO CaramOS 2.0;
- nâng máy 1.x lên 2.0.

Bản 1.7.0 chỉ làm trên Mint 22 (noble), trên nhánh `caramos-1.7-packages`.

## Tài liệu

| File | Nội dung |
|---|---|
| `from-1.7-design.md` | Các đoạn về Mint 27 và hai nền, chép nguyên văn từ thiết kế và bộ QA của 1.7 (commit 464f649) trước khi tách. Đây là đầu vào cho thiết kế 2.0, chưa phải quyết định. |
| `research/mint27-kiem-tra.md` | Báo cáo tiếng Việt ngày 19/12: máy CaramOS có lên Mint 27 được không, migration có chạy trên Mint 27 không. |
| `research/mint27-migrations-audit.md` | Kiểm từng migration với Mint 27: 1 migration hỏng, 17 migration phải sửa. |

## Khi bắt đầu 2.0

- Merge `caramos-1.7-packages` (hoặc `main`, nếu 1.7.0 đã phát hành) vào nhánh này trước, vì 2.0 dùng lại bộ gói của 1.7.
- Viết thiết kế riêng cho 2.0, dựa trên các file ở trên và trên 1.7.0 lúc đó.
- Nhiều migration trong bản kiểm Mint 27 sẽ đã thành gói ở 1.7.0. Cần kiểm lại theo gói, không theo migration.
