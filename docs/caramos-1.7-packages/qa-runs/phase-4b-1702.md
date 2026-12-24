# Kết quả QA giai đoạn 4b, bàn giao thành 1.7.0.2 trên nền 1.7.0.1

Đêm 24 sang 25/12/2026, giờ Việt Nam, từ 22:22. Đây là lần chạy đầu tiên của bản bàn giao mang số 1.7.0.2, dựng trên 1.7.0.1 đã đóng số: nhảy thẳng từ 1.6.0.1 và từ 1.7.0, đi qua 1.7.0.1 với những thứ người dùng tự chỉnh, chạy lại TC-HO-07b với lần khởi động thứ hai khi ổ vẫn đầy, và RAM cùng thời gian khởi động của máy 2 GB. Tất cả chạy trên máy ảo của phòng thử, mỗi lúc một máy.

## Máy, gói, kho

- Máy Cinnamon và máy Xfce là bản sao của máy cài từ ISO 1.6.0. Tài khoản `caram` tự đăng nhập. Các bảng của lần mở máy đầu tiên đã được trả lời: "Xong" ở bảng chọn giao diện và ở App Center.
- Mỗi máy lên 1.6.0.1, rồi lên `caramos-ota` 1.7.0 bằng một lần kiểm hằng ngày và một lần khởi động lại. `caramos-ota` 1.7.0 dựng từ tag v1.7.0. Mỗi mốc có một bản chụp để quay lại.
- Gói thử: 1.7.0.1 từ 066ce9c9, và 1.7.0.2 từ nhánh bàn giao cộng bước bàn giao cộng việc đóng số. `~test185` là aff90992. `~test187` là ee2cbbce, có thêm ba bản sửa ở mục "Lỗi thấy trong lúc chạy". Không gói nào được tải lên đâu.
- Kho PPA và trang CaramOS là bản giả lập trong phòng thử, dưới đúng tên thật. Nguồn của Ubuntu và Mint là nguồn thật.

## Kết quả

| Giờ | Case | Máy | Đã làm | Kết quả |
|---|---|---|---|---|
| 22:37 tới 22:45 | **1.7.0 lên thẳng 1.7.0.2** (TC-HO-01, TC-OTA-03) | Cinnamon, `~test185` | Một lần kiểm hằng ngày, khởi động lại, gõ thử, rồi thêm một lần kiểm và một lần khởi động | **Đạt.** Lần kiểm tải 7,8 MiB rồi chờ lần khởi động sau. Lần khởi động đó màn đăng nhập lên ở giây 123 (phòng thử đang chạy chín máy). Sáu gói vào đủ, có `handover-done`, 19 chỗ dời file, `dpkg --audit` trống, không có gì bị chết. Desktop trước và sau như nhau, cả sau lần khởi động thêm. Gõ "tiếng việt" đúng |
| 22:46 tới 23:00 | **1.7.0.1 lên 1.7.0.2, giữ những thứ tự chỉnh** (TC-HO-01) | Cinnamon, `~test185`, hai tài khoản | `caram`: thanh lên trên, ghim lại app, hình nền khác, bộ icon khác, thêm thời tiết. `mac`: giao diện macOS, dock và hình nền tự chọn. Chụp và ghi lại mọi thiết lập trước và sau bàn giao, đăng nhập cả hai | **Đạt.** Ảnh trước và sau của cả hai tài khoản như nhau: vị trí thanh, app ghim, hình nền, icon, dock. Những dòng dconf mất đi là mặc định cũ của CaramOS, nay gói giữ |
| 23:01 tới 23:32 | **TC-HO-07b, thêm lần khởi động thứ hai khi ổ vẫn đầy** | Cinnamon, `~test185` | Như lần trước: Cinnamon 6.6.9, ổ đầy đúng lúc dpkg cài lại `cinnamon-common`; để nguyên 0 byte, khởi động lần hai; rồi trả chỗ | **Bàn giao đạt, thấy ba lỗi khác.** Cả hai lần khởi động đều đăng nhập được, chỉ `cinnamon-common` dở dang. Có chỗ lại thì một lần kiểm và một lần khởi động là lành. Ba lỗi nằm ở mục dưới, cả ba sửa ngay trong đêm |
| 23:35 tới 23:41 | Đối chứng của TC-HO-07b | Cinnamon, 1.7.0, không có bản cập nhật nào | Làm đầy ổ, khởi động hai lần, trả chỗ, khởi động | Nút Start và giờ trên thanh cũng mất khi ổ còn 0 byte, vì Cinnamon ghi thiết lập của nó thành file rỗng. Gõ tiếng Việt cũng mất. Vậy hai việc này không do bàn giao |
| 23:43 tới 00:02 | **TC-HO-07b, chạy lại cả ca** | Cinnamon, `~test187` | Như trên, có ba bản sửa | **Đạt.** Lần khởi động nào cũng đăng nhập được. Trung tâm cập nhật nói "Ổ đĩa sắp đầy nên bản cập nhật chưa cài được. Bạn xóa bớt khoảng 1568 MB là được". Ở lần khởi động thứ hai, còn 0 byte, vẫn gõ "tiếng việt" đúng. Trả chỗ, một lần kiểm và một lần khởi động là xong: `dpkg --audit` trống, có `handover-done`, 19 chỗ dời file |
| 01:31 tới 01:36 | **1.6.0.1 lên thẳng 1.7.0.2, không qua 1.7.0 và 1.7.0.1** (TC-HO-01, TC-HO-21, TC-OTA-03) | Cinnamon, `~test187` | Một lần kiểm hằng ngày, khởi động lại, gõ thử, thêm một lần kiểm và một lần khởi động | **Đạt.** Tải 7,8 MiB, chờ lần khởi động sau. Màn đăng nhập của lần đó lên ở giây 50, desktop ở giây 53; lần sau nữa desktop lên ở giây 8. Sáu gói vào đủ, 19 chỗ dời file, `dpkg --audit` trống, không có gì bị chết. Ảnh desktop trước và sau như nhau. Gõ "tiếng việt" đúng. File thay đổi trong thư mục nhà chỉ là các bản sao applet mà CaramOS Looks làm lại |
| 01:45 tới 01:51 | TC-HO-07a, ổ gần đầy | Cinnamon, 1.7.0, `~test187` | Còn trống 700 MiB, kiểm, đọc câu trong Trung tâm cập nhật, xóa đúng số đó cộng 15 MiB, kiểm lại | **Máy vẫn dùng bình thường, nhưng thấy lỗi 4 ở dưới.** Trung tâm cập nhật bảo xóa khoảng 404 MB. Xóa xong thì lần kiểm sau vẫn còn thiếu 49 MiB |
| 02:38 tới 02:42 | **1.6.0.1 lên thẳng 1.7.0.2, không qua 1.7.0 và 1.7.0.1** (TC-HO-01, TC-HO-21, TC-OTA-03) | Xfce, `~test190` | Như máy Cinnamon | **Đạt.** Tải 7,0 MiB. Màn đăng nhập lên ở giây 50, lần sau nữa desktop lên ở giây 5. Đủ gói, 14 chỗ dời file, `dpkg --audit` trống, không file nào bị coi nhầm là người dùng sửa. Desktop trước và sau như nhau, chỉ nhãn "Trash" thành "Thùng rác". Gõ "tiếng việt" đúng |
| 02:50 tới 03:08 | **1.7.0.1 lên 1.7.0.2, giữ những thứ tự chỉnh** (TC-HO-01) | Xfce, `~test190`, hai tài khoản | Như máy Cinnamon: `caram` có thanh ở trên, app ghim ở dưới, hình nền và bộ icon khác; `mac` có giao diện macOS với dock và hình nền tự chọn | **Đạt.** Ảnh trước và sau của cả hai tài khoản như nhau. Cấu hình Xfce không đổi dòng nào; các dòng dconf mất đi là mặc định cũ của CaramOS, nay gói giữ. Ở lần khởi động cuối, gõ thử không ra tiếng Việt vì Fcitx chưa lên: xem "Fcitx lên chậm" |
| 03:10 tới 03:16 | **1.7.0 lên thẳng 1.7.0.2** (TC-HO-01, TC-OTA-03) | Xfce, `~test190` | Như máy Cinnamon | **Đạt.** Đủ gói, `dpkg --audit` trống, gõ "tiếng việt" đúng, desktop như nhau |
| 03:17 tới 04:07 | **TC-PERF-02** | Xfce, máy 2 GB, `~test190` | Ba lần khởi động ở 1.7.0, bàn giao, ba lần khởi động nữa. Rồi mười lần khởi động ở mỗi bên với 4 GB, vì ba lần đầu bị ổ của phòng thử làm nhiễu | **Đạt.** RAM 90 giây sau khi vào desktop, máy 2 GB: 581, 583, 576 MiB trước, 550, 547, 553 MiB sau. Desktop bắt đầu lên, trung vị của mười lần: 7,5 giây trước, 5,5 giây sau. Ba lần của máy 2 GB dao động từ 7 tới 41 giây nên không dùng để kết luận |

## Lỗi thấy trong lúc chạy

Ba lỗi đầu chỉ gặp khi ổ không còn byte nào, lỗi 4 gặp khi ổ gần đầy. Cả bốn có từ trước bàn giao, đã sửa và có test. Bản sửa của ba lỗi đầu đã thấy trên máy.

1. **Giao diện của tài khoản mất hẳn.** Lần đăng nhập đầu tiên sau một bản cập nhật, CaramOS Looks làm lại các bản sao applet. Ổ đầy thì nó xóa bản cũ, không ghi được bản mới, rồi vẫn đánh dấu là đã làm xong, nên có chỗ lại cũng không làm nữa. Nay còn dưới 64 MiB thì nó không đụng gì và để lần đăng nhập sau làm (`refresh()` trong `customize/engine.py`). caramos-looks cần cùng thay đổi này.
2. **Trung tâm cập nhật không nói ổ đầy.** Còn 0 byte thì lý do không ghi được vào `state.json`. Nay cửa sổ tự đo ổ.
3. **Gõ tiếng Việt mất hẳn.** Fcitx ghi `profile` thành file rỗng, lần sau tự tạo một bản chỉ có tiếng Anh. Nay bước đăng nhập của CaramOS coi file rỗng là chưa có, và khi chưa có chỗ để chép thì cho Fcitx đọc mặc định ngay trong `/etc/skel`. Tài khoản đã bị trước bản sửa thì chưa tự lành: người dùng thêm Lotus lại trong phần cài đặt của Fcitx.
4. **Trung tâm cập nhật bảo xóa hơi thiếu.** Số được đo ngay sau khi máy dọn kho gói của apt, rồi apt lại ghi khoảng 60 MB. Ai xóa đúng số đó thì bị bảo xóa thêm lần nữa. Nay câu này nói một số tròn, có dư 100 MB: thiếu 404 thì nói 550.

## Fcitx lên chậm một lần

Lúc 03:08, ở lần khởi động cuối của máy Xfce có hai tài khoản, hơn một phút sau khi vào desktop vẫn chưa thấy chữ V trên thanh, nên gõ ra "tieengs vieetj". Lần đó ổ của phòng thử nghẽn: nhật ký của máy đứng yên tới giây 59, dịch vụ của Lotus tới giây 71 mới nhận bàn phím. Bước đăng nhập của CaramOS đã ghi trước chuyện hiếm này (khoảng một trong 26 lần khi ổ quá tải) và có lần xem lại sau 20 giây; lần này chưa kịp thấy nó làm lại hay chưa.

Để biết có phải do bàn giao không, máy Xfce được khởi động thêm mười lần sau bàn giao và mười lần ở 1.7.0. Cả 20 lần Fcitx đều chạy và gõ "tiếng việt" đúng. Vậy chưa thấy dấu hiệu nào là do bàn giao.
