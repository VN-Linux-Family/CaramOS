# Ký xong giai đoạn 0 (GĐ0)

Ngày 20/12/2026. Kiểm trên nhánh `caramos-1.7-packages` ở commit `65b1afb` (merge PR #254). Các mục lấy từ dòng GĐ0
của [qa.md](../qa.md), mục 6. Số PR là PR trên `VN-Linux-Family/CaramOS`, đều đã gộp vào `caramos-1.7-packages`.

## Kết quả

| # | Mục của GĐ0 | Kết quả | Bằng chứng |
|---|---|---|---|
| 1 | Có `qa-golden` (qa.md 3.1) | đạt | [`tools/qa/qa_golden.py`](../../../tools/qa/qa_golden.py), hướng dẫn [`tools/qa/README.md`](../../../tools/qa/README.md), test [`tools/qa/tests/test_qa_golden.py`](../../../tools/qa/tests/test_qa_golden.py) (#239; đọc mảng xfconf và giữ đủ lý do lỗi ở #246; chụp CSS màn hình đăng nhập ở #253). Job `qa-tools` của `pr-checks.yml` chạy các test này cho mỗi PR vào nhánh. Chạy lại ở `65b1afb` ngày 20/12: 23 test của qa-golden qua, cả thư mục `tools/qa/tests` 47 test qua. |
| 2 | Chụp golden thử chạy được trên hai VM (1.6.0 chưa ra nên dùng hai VM 1.5.4) | đạt | [research/phase-0-checks.md](../research/phase-0-checks.md), mục 3; [golden-trial/allow.txt](golden-trial/allow.txt) (#244). `caram1.5.4n` (Cinnamon) và `caramxfce1.5.4c` (Xfce), cả hai 1.5.4.12: hai lần chụp liền nhau không khác gì; sau khi đổi thì Xfce ra đúng 2 khác biệt, Cinnamon ra 3 (một thay đổi dconf kéo theo khóa GNOME tương ứng, là chính thay đổi đó, không phải nhiễu). Danh sách cho phép rỗng. |
| 3 | Kiểm `XDG_*` trong phiên Cinnamon và cinnamon2d (phần đầu DEF-05) | đạt | [research/phase-0-checks.md](../research/phase-0-checks.md), mục 1 (#244). Cinnamon: `XDG_CONFIG_DIRS=/etc/xdg/xdg-cinnamon:/etc/xdg`, `XDG_DATA_DIRS` bắt đầu bằng `/usr/share/cinnamon`. cinnamon2d: `/etc/xdg/xdg-cinnamon2d` và `/usr/share/cinnamon2d`. cinnamon2d không đọc thư mục của Cinnamon thường, nên file phải nằm ở cả hai bộ thư mục (thiết kế 4.1). |
| 4 | Ghi những gì máy 1.x đang có trong `/etc/xdg/xdg-cinnamon*` | đạt | [research/phase-0-checks.md](../research/phase-0-checks.md), mục 2 (#244). Trên VM `caram1.5.4n` và máy thật `caramos-real` (cả hai 1.5.4.12): `/etc/xdg/xdg-cinnamon/autostart/` có 3 file không thuộc gói nào, kèm sha256; `xdg-cinnamon2d`, `/usr/share/cinnamon/applications`, `/usr/share/cinnamon2d` không có. Cả 3 file đã có trong [takeover-paths.txt](../research/takeover-paths.txt). |
| 5 | PPA chính trả lời `200` | đạt | Kiểm 20/12/2026 lúc 13:06:53 UTC và 15:01:53 UTC, cả hai lần `200`: `curl -s -o /dev/null -w '%{http_code}\n' https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os` |
| 6 | Anh chưa tạo PPA thử (anh quyết 20/12, qa.md 2.7) | đạt | Cùng lệnh với `.../+archive/ubuntu/caram-os-test` lúc 15:02:08 UTC trả `404`: PPA đó chưa có. Quyết định ghi ở qa.md 2.7, thiết kế mục 6 và kế hoạch (#254). |
| 7 | Ghi chú của GĐ0: có số liệu phân bố phiên bản thật | đạt | [research/phase-0-checks.md](../research/phase-0-checks.md), mục 4 (#244). Ngày đủ gần nhất trước 20/12: 267 máy, 97,4% trên 1.5.x (85,4% trên 1.5.4.12), 2,2% trên 1.0.12, không máy nào trên 1.3.x; Cinnamon 239, Xfce 28. |

Cả 7 mục đạt, không mục nào chưa đạt.

Việc thứ tư của giai đoạn 0 trong thiết kế (mục 6) không nằm trong dòng GĐ0 của qa.md nhưng đã làm: bảng chủ sở
hữu và loại file của 489 đường dẫn sẽ nhận lại, trên cả hai ISO 1.5.4,
[research/file-owners.md](../research/file-owners.md) và [research/takeover-paths.txt](../research/takeover-paths.txt),
làm bằng [`tools/qa/file_owners.py`](../../../tools/qa/file_owners.py) (#240). Bảng này còn thiếu một số đường dẫn hệ
thống mà migration ghi (xem "Còn mở").

## Những gì chưa thử ở GĐ0

Không chặn mục nào ở trên, nhưng ghi rõ để không hiểu nhầm:

- Lần chụp thử chỉ chụp trạng thái máy. Chưa chụp màn hình trên VM và chưa đo RAM, thời gian khởi động. So ảnh chụp
  chỉ mới được thử bằng test (`test_image_diff_ratio`, các test kích cỡ ảnh). Theo README, RAM và thời gian khởi động
  đo riêng và ghi vào PR hoặc báo cáo test, không nằm trong thư mục chụp như qa.md 3.1 viết.
- Lần chụp thử làm trước #246 và #253, nên không so được với bản chụp làm bằng `qa_golden.py` mới: lần so thật đầu
  tiên phải chụp cả hai phía bằng cùng một bản.

## Còn mở

Chuyển sang giai đoạn 2, chi tiết ở [research/phase-2-notes.md](../research/phase-2-notes.md):

- các đường dẫn hệ thống migration có ghi nhưng chưa có trong takeover-paths.txt và file-owners.md (mục 1 của file đó);
- giới hạn còn lại của qa-golden (mục 4) và các điều phải quyết từ bảng chủ sở hữu file (mục 5);
- liệt kê lại `/etc/xdg/xdg-cinnamon*` trên QA-C-160 khi 1.6.0 ra, vì migration `20261215210000_lighten_cinnamon_session`
  thêm file vào cả hai thư mục ([research/phase-0-checks.md](../research/phase-0-checks.md), mục 2);
- PPA thử vẫn cần có trước bản thử caramos-ota đầu tiên và mọi thứ sau 1.7.0 (qa.md 2.7).

Anh OK trong PR này là xong giai đoạn 0 (qa.md 6, "Người ký xong một giai đoạn").
