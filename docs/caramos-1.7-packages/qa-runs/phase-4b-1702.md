# Kết quả QA giai đoạn 4b, bàn giao thành 1.7.0.2 trên nền 1.7.0.1

Đêm 24 sang 25/12/2026, giờ Việt Nam, từ 22:22. Lúc 04:36 phòng thử tự tắt, 04:49 chạy lại; từ 07:52 tới 08:05 nó treo; những việc đang chạy lúc đó được làm lại từ đầu. Đây là lần chạy đầu tiên của bản bàn giao mang số 1.7.0.2, dựng trên 1.7.0.1 đã đóng số: nhảy thẳng từ 1.6.0.1 và từ 1.7.0, đi qua 1.7.0.1 với những thứ người dùng tự chỉnh, chạy lại TC-HO-07b với lần khởi động thứ hai khi ổ vẫn đầy, và RAM cùng thời gian khởi động của máy 2 GB. Tất cả chạy trên máy ảo của phòng thử, mỗi lúc một máy.

## Máy, gói, kho

- Máy Cinnamon và máy Xfce là bản sao của máy cài từ ISO 1.6.0. Tài khoản `caram` tự đăng nhập. Các bảng của lần mở máy đầu tiên đã được trả lời: "Xong" ở bảng chọn giao diện và ở App Center.
- Mỗi máy lên 1.6.0.1, rồi lên `caramos-ota` 1.7.0 bằng một lần kiểm hằng ngày và một lần khởi động lại. `caramos-ota` 1.7.0 dựng từ tag v1.7.0. Mỗi mốc có một bản chụp để quay lại.
- Gói thử: 1.7.0.1 từ 066ce9c9, và 1.7.0.2 từ nhánh bàn giao cộng bước bàn giao cộng việc đóng số. `~test185` là aff90992. `~test187` là ee2cbbce, có thêm ba bản sửa ở mục "Lỗi thấy trong lúc chạy". `~test190` có cả bốn bản sửa. `~test192` là 3d9a8fcb, có thêm main tới 463b99fc và bốn bản sửa của lần xem lại độc lập. `~test193` là c599991d, có thêm main tới ca36e05e. `~test194` là 59e1cf62, có thêm ba bản sửa của phiên ho-old. `~test195` là 33e0a00d, đủ năm bản sửa của phiên đó. `~test196` là 230858a6, có thêm bản sửa mật khẩu đang hiện. Không gói nào được tải lên đâu.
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
| 05:25 tới 05:37 | **1.5.2 chưa cập nhật lần nào lên thẳng 1.7.0.2** (TC-OTA-03, TC-HO-21) | Xfce, máy cài từ ISO 1.5.2, `~test190` | Một lần kiểm hằng ngày, một lần khởi động lại, gõ thử | **Đạt.** Một lần kiểm và một lần khởi động là xong: màn đăng nhập của lần đó lên ở giây 105. Đủ gói, 14 chỗ dời file, `dpkg --audit` trống, không file nào bị coi nhầm là người dùng sửa. Thanh, hình nền và giao diện cũ giữ nguyên, có bảng mời chọn giao diện mới. Gõ "tiếng việt" đúng. Icon App Center từ tròn thành vuông bo góc, do App Center mới có icon khác, không phải do bàn giao |
| 07:18 tới 07:35, 08:26 tới 08:30 | **TC-HO-07a, chạy lại với số mà cửa sổ nói** | Cinnamon, 1.7.0, `~test192`, rồi `~test193` | Còn trống 700 MiB, kiểm, đọc số trong Trung tâm cập nhật, xóa đúng số đó, kiểm lại, khởi động lại | **Đạt cả hai lần, lần sau chạy trên `~test193`.** Máy thiếu 404 MiB, cửa sổ nói 550. Xóa 550 xong thì lần kiểm sau tải ngay và lần khởi động sau bàn giao xong, desktop lên ở giây 30: `dpkg --audit` trống, có `handover-done`, 19 chỗ dời file. Lần đầu không gõ thử được: ô gõ của bộ thử không mở ra, chưa rõ vì sao, chữ rơi vào ô tìm trên desktop. Lần sau ô mở ngay và gõ "tiếng việt" đúng |
| 07:38 tới 07:49 | **Chạy lại sau khi nhập hết main: 1.6.0.1 lên thẳng 1.7.0.2** (TC-HO-01, TC-HO-21) | Xfce, `~test193` | Máy mới từ ISO 1.6.0. Một lần kiểm, khởi động lại, gõ thử, thêm một lần kiểm và một lần khởi động | **Đạt.** Desktop lên ở giây 53. Đủ gói, 14 chỗ dời file, `dpkg --audit` trống, không file nào bị coi nhầm là người dùng sửa. Desktop trước và sau như nhau. Gõ "tiếng việt" đúng ngay lần đầu |
| 10:50 tới 10:58 | **1.5.2 chưa cập nhật lần nào lên thẳng 1.7.0.2** (TC-OTA-03, TC-HO-20, TC-HO-21, TC-HO-29) | Cinnamon, máy cài từ ISO 1.5.2, `~test194` | Một lần kiểm hằng ngày, một lần khởi động lại, gõ thử, thêm một lần kiểm và một lần khởi động; rồi so toàn bộ trạng thái với máy 1.6.0 đã bàn giao | **Đạt.** Một lần kiểm và một lần khởi động là xong: màn đăng nhập của lần đó lên ở giây 80, lần sau nữa ở giây 7. Đủ gói, 19 chỗ dời file, `dpkg --audit` trống, không file nào bị coi nhầm là người dùng sửa. Hai thư mục tự chạy của Cinnamon vẫn là thư mục, cả mười file thuộc `caramos-settings-cinnamon`. Hình nền và thanh cũ giữ nguyên, có bảng mời chọn giao diện mới. Gõ "tiếng việt" đúng. So với máy 1.6.0 chỉ khác: bản cập nhật Ubuntu, gói tiếng Việt và slide của bộ cài, các thư viện Qt mà mỗi ISO có, thư mục `.git` còn sót trong hai theme, tên máy và khóa riêng |
| 04:15 tới 04:28, 06:45 tới 06:51 | **TC-HO-21, TC-HO-29**, từ 1.6.0.1 | Xfce và Cinnamon, `~test190` | Bàn giao thêm một lần từ 1.6.0.1, ghi lại toàn bộ trạng thái máy để so | **Đạt.** Không file nào bị coi nhầm là người dùng sửa. Trên Cinnamon, `/etc/xdg/xdg-cinnamon/autostart` và `/etc/xdg/xdg-cinnamon2d/autostart` vẫn là thư mục, cả mười file trong đó nay thuộc `caramos-settings-cinnamon`, và những gì tự chạy trong phiên y như trước. Gõ "tiếng việt" đúng |
| 06:15 | TC-HO-20, so hai máy đã bàn giao | Xfce, máy từ 1.5.2 với máy từ 1.6.0 | So toàn bộ trạng thái, bỏ các khác biệt đã có trong danh sách cho phép | **Đạt phần này.** Phần hệ thống chỉ khác những gì [phase-4b.md](phase-4b.md) đã ghi cho máy 1.5.4: bản cập nhật Ubuntu, gói tiếng Việt và slide của bộ cài, thư mục `.git` còn sót trong hai theme, tên máy. Phần tài khoản khác vì mỗi máy giữ một giao diện. |
| 10:18 tới 10:48 | **TC-HO-20, so với máy cài từ ISO**, và 1.7.0 cài từ ISO lên thẳng 1.7.0.2 (TC-HO-03) | Xfce, máy cài từ ISO 1.7.0 đã phát hành, `~test194` | Năm lần kiểm và khởi động lại, gõ thử, rồi so toàn bộ trạng thái với máy 1.6.0 đã bàn giao | **Đạt.** Máy từ ISO không có gì để bàn giao: lên 1.7.0.2 ngay ở lần kiểm đầu, `dpkg --audit` trống, gõ "tiếng việt" đúng. Phần hệ thống khác nhau ở những chỗ giải thích được: bản cập nhật Ubuntu và Firefox; file mà ISO cũ chép thêm (72 file của các mục chuột phải Nemo, `caramos-fetch.sh`, `.gitkeep`); chữ "Linux Mint" mà 1.x đã đổi thành "CaramOS" ngay trong chương trình của Mint, và sẽ về bản gốc khi Mint cập nhật gói đó; phần "CaramOS (English)" chỉ ISO mới có; tên máy và khóa riêng của từng máy |
| 11:24 tới 11:36 | **TC-HO-20, so với máy cài từ ISO** (TC-HO-03) | Cinnamon, máy cài từ ISO 1.7.0 đã phát hành, `~test195` | Như máy Xfce | **Đạt.** Lên 1.7.0.2 ngay ở lần kiểm đầu, không có gì để bàn giao, desktop lên ở giây 5 tới 8, gõ "tiếng việt" đúng, không có gì bị chết. Khác máy 1.6.0 ở đúng những chỗ của bản Xfce, thêm: các applet, extension và theme cũ mà ISO 1.6.0 chép thêm, con trỏ Bibata của Mint mà 1.x đã chép đè, và những thiết lập tài khoản đã lưu từ 1.6.0 |
| 11:46 tới 11:56 | **1.6.0.1 lên thẳng 1.7.0.2, rồi đổi mật khẩu và khóa màn hình** (TC-HO-01) | Cinnamon, `~test196` | Bàn giao; Lotus đang bật thì vào Chi tiết tài khoản, chọn "Hiện mật khẩu", gõ mật khẩu mới "dduongw 2026"; khóa màn hình, bấm con mắt, gõ lại mật khẩu đó | **Đạt.** Ô mật khẩu giữ đúng "dduongw 2026", không thành "đương 2026". Màn hình khóa cũng giữ đúng khi con mắt mở, và mở khóa được. Sau đó gõ "tiếng việt" trong cửa sổ thường vẫn đúng |

## Lỗi thấy trong lúc chạy

Ba lỗi đầu chỉ gặp khi ổ không còn byte nào, lỗi 4 gặp khi ổ gần đầy. Cả bốn có từ trước bàn giao, đã sửa và có test. Bản sửa của ba lỗi đầu đã thấy trên máy.

1. **Giao diện của tài khoản mất hẳn.** Lần đăng nhập đầu tiên sau một bản cập nhật, CaramOS Looks làm lại các bản sao applet. Ổ đầy thì nó xóa bản cũ, không ghi được bản mới, rồi vẫn đánh dấu là đã làm xong, nên có chỗ lại cũng không làm nữa. Nay còn dưới 64 MiB thì nó không đụng gì và để lần đăng nhập sau làm (`refresh()` trong `customize/engine.py`). caramos-looks cần cùng thay đổi này.
2. **Trung tâm cập nhật không nói ổ đầy.** Còn 0 byte thì lý do không ghi được vào `state.json`. Nay cửa sổ tự đo ổ.
3. **Gõ tiếng Việt mất hẳn.** Fcitx ghi `profile` thành file rỗng, lần sau tự tạo một bản chỉ có tiếng Anh. Nay bước đăng nhập của CaramOS coi file rỗng là chưa có, và khi chưa có chỗ để chép thì cho Fcitx đọc mặc định ngay trong `/etc/skel`. Tài khoản đã bị trước bản sửa thì chưa tự lành: người dùng thêm Lotus lại trong phần cài đặt của Fcitx.
4. **Trung tâm cập nhật bảo xóa hơi thiếu.** Số được đo ngay sau khi máy dọn kho gói của apt, rồi apt lại ghi khoảng 60 MB. Ai xóa đúng số đó thì bị bảo xóa thêm lần nữa. Nay câu này nói một số tròn, có dư 100 MB: thiếu 404 thì nói 550.

## Fcitx lên chậm một lần

Lúc 03:08, ở lần khởi động cuối của máy Xfce có hai tài khoản, hơn một phút sau khi vào desktop vẫn chưa thấy chữ V trên thanh, nên gõ ra "tieengs vieetj". Lần đó ổ của phòng thử nghẽn: nhật ký của máy đứng yên tới giây 59, dịch vụ của Lotus tới giây 71 mới nhận bàn phím. Bước đăng nhập của CaramOS đã ghi trước chuyện hiếm này (khoảng một trong 26 lần khi ổ quá tải) và có lần xem lại sau 20 giây; lần này chưa kịp thấy nó làm lại hay chưa.

Để biết có phải do bàn giao không, máy Xfce được khởi động thêm mười lần sau bàn giao và mười lần ở 1.7.0. Cả 20 lần Fcitx đều chạy và gõ "tiếng việt" đúng. Vậy chưa thấy dấu hiệu nào là do bàn giao.

## Bốn lỗi do lần xem lại độc lập tìm ra

Một phiên khác đọc lại cả nhánh và thấy bốn chỗ. Cả bốn đã sửa trong 3d9a8fcb, mỗi chỗ có một test đỏ trước khi sửa.

1. Khi máy tự dọn chỗ cho bàn giao, nó có thể gỡ mất nhân Linux đang được giữ lại vì driver chưa dựng xong cho nhân mới. Nay nhân đó được giữ. Đây là lỗi nặng nhất trong bốn lỗi.
2. Sau lần dọn dẹp hằng tuần bên cạnh một nhân được giữ, máy không ghi là đã dọn. Lỗi này do lúc nhập main vào nhánh.
3. Lệnh trong terminal nói số chỗ cần xóa khác với Trung tâm cập nhật.
4. Máy có thể làm lại menu khởi động lúc một nhân Linux còn cài dở.

Không máy nào trong bản ghi này có nhân được giữ vì driver. Phiên field-1702 chạy máy đó.

## Máy từ 1.0.12, 1.3.3 và 1.4.0 (TC-HO-21, TC-OTA-01, TC-OTA-02)

Phiên ho-old chạy sáng 25/12, 08:05 tới 11:36, trên máy cài từ các ISO đã phát hành, gói `~test191` (8ef59bc8). Mỗi máy đi hai đường: qua 1.7.0 và 1.7.0.1, và lên thẳng 1.7.0.2.

| Máy | Qua 1.7.0 và 1.7.0.1 | Lên thẳng 1.7.0.2 |
|---|---|---|
| 1.0.12 Cinnamon | Đạt, mỗi bước một lần kiểm và một lần khởi động | Tới nơi, nhưng thanh bị cắt ở dưới: lỗi 1 |
| 1.3.3 Cinnamon | Đạt | Đạt |
| 1.4.0 Cinnamon | Đạt | Đạt, một file cất nhầm: lỗi 4 |
| 1.4.0 Xfce | Đạt | Đạt |

Gõ tiếng Việt, tìm app, âm thanh và mạng đều chạy. File người dùng sửa tay vẫn giữ dòng của họ. Phiên đó thấy bốn lỗi, cả bốn đã sửa trong nhánh:

1. **Nặng: thanh 32 điểm của 1.0.12 nằm dưới các đảo cao 48 điểm,** nên icon bị cắt ở dưới. Migration cũ chỉ sửa cho tài khoản đang đăng nhập. Nay một bước đăng nhập sửa cho từng tài khoản (fbd38851). Đã thấy trên máy trước và sau bản sửa.
2. **Nặng: một nguồn phần mềm bên ngoài báo lỗi thì máy cũ hơn 1.0.18 đứng lại mãi** (d6f88cb7). Bản sửa đã chạy trên chính máy bị đứng.
3. **Nhẹ: máy từ ISO trước 10/10/2026 không nhận gói `caramos-desktop-<bản>`,** vì ISO đó thiếu `fcitx5-frontend-gtk2` và bàn giao tưởng người dùng đã gỡ (d931d4a3). Thấy trên máy lúc 11:47: gỡ `fcitx5-frontend-gtk2` khỏi một máy 1.6.0.1 rồi bàn giao, `caramos-desktop-cinnamon` vẫn vào đủ.
4. **Nhẹ: một file giao diện do 1.4.0 ghi bị cất riêng như của người dùng** (33e0a00d). Chỉ có test, chưa thấy lại trên máy.

## Còn lại

Mọi P0 không cần bản cuối của GĐ4b đã đạt. Còn hai case, cả hai chờ chính việc phát hành:

- **TC-HO-03:** log của bản dựng ISO đầu tiên của main sau khi bước bàn giao được nhập.
- **TC-REL-02:** lần tải 1.7.0.2 đã đóng số lên PPA thử.

Máy có nhân Linux được giữ lại vì driver (evdi-dkms, ổ mã hóa, Cinnamon) do phiên field-1702 chạy ngày 25/12, không phải phiên này. Theo sổ của phiên đó, máy bàn giao xong và vẫn khởi động bằng nhân 6.14 có driver, cả khi đi qua 1.7.0.1 lẫn khi đi thẳng từ 1.6.0.1 lúc bốn gói nhân còn cài dở. Đi thẳng thì bốn gói đó vẫn dở cho tới lần cập nhật hệ thống sau, và menu khởi động không có nhân nào thiếu initrd.
