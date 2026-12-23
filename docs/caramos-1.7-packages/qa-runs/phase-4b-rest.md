# Kết quả QA giai đoạn 4b, phần còn lại cho máy thật

Ngày 23/12/2026, giờ Việt Nam, 18:20 tới 22:00. Đây là các case của [qa.md](../qa.md) mà các lần rà soát để lại cho máy thật. Chúng chạy trên hai máy ảo của máy laptop, mỗi lúc một máy. Những gì Task 16 của GĐ4b đã có trong `phase-4b.md` (bản ghi của Task 16) thì không chạy lại ở đây. Trong lúc chạy không sửa gì trong sản phẩm. Thấy lỗi nào thì ghi lại ngay lúc thấy: mức độ, cách thấy lại, file, cách sửa đề xuất. Các bản sửa làm sau đó, tối cùng ngày, xem mục [Sau đợt chạy](#sau-đợt-chạy-lỗi-nào-đã-sửa-lỗi-nào-còn).

**Kết quả: 11 case đạt, 2 case trượt:** case a (F2, F3) và ổ đầy cả phần của root (F5). Tổng cộng có 7 lỗi (F1 đến F7) và 2 điểm nhỏ (N1, N2). Hai lỗi nặng của gói Xfce là F2 và F3, cả hai nằm ở đường gỡ rồi cài lại của #445. Lỗi nặng thứ ba là F5: ổ đầy và mất điện lúc bàn giao để lại một file `.pyc` hỏng, rồi file đó chặn bàn giao mãi mãi.

**Sau đợt chạy:** F1, F2, F3, F5, F6, F7 và N2 đã sửa, mỗi lỗi có test (F7 sửa sau cùng, ngày 24/12). F4 và N1 để lại như giới hạn đã biết.

## Sau đợt chạy: lỗi nào đã sửa, lỗi nào còn

| Lỗi | Tình trạng | Test giữ nó |
|---|---|---|
| F1 | đã sửa | `caramos-ota/tests/test_xfce_set_aside.py`: `test_only_when_caramos_is_back` |
| F2 | đã sửa | `caramos-desktop/tests/test_xfce_removal.py`: `test_the_unit_waits_for_the_session_not_for_systemd`, `test_the_xfconfd_of_the_session_ends_first` |
| F3 | đã sửa | `caramos-ota/tests/test_xfce_set_aside.py`: lớp `PutBackTests` |
| F4 | còn, giới hạn đã biết | không |
| F5 | đã sửa | `caramos-ota/tests/test_byte_code.py` |
| F6 | đã sửa | `caramos-ota/tests/test_boot_update.py`: lớp `FullDriveTests` |
| F7 | đã sửa | `test_cinnamon_removal`, `test_cinnamon_set_aside` |
| N1 | còn, không phải code của CaramOS | không |
| N2 | đã sửa | `caramos-ota/tests/test_handover_step.py`: `test_the_note_of_a_repair_that_hung_goes_with_the_record` |

Mỗi test trên đều đỏ với code cũ và xanh với code mới.

**Chạy lại trên `caramxfce2a`, 22:37 tới 22:56,** với gói dựng từ nhánh này (`1.7.0~test931`, không tải lên đâu), lan dùng giao diện mới và đang đăng nhập. Cả năm thứ tự đều đạt:

| Thứ tự | Kết quả |
|---|---|
| gỡ hết, đăng xuất, đăng nhập | panel của Mint, đủ nút Start, khay và đồng hồ. Agent của geoclue vẫn giữ phiên cũ ở `closing`, nhưng xfconfd cũ đã tắt |
| rồi bấm nút Start của Mint, cài lại, đăng xuất, đăng nhập | giao diện như trước khi gỡ: dock, ngày, ngày âm, giờ, mạng, âm lượng, icon và font. Không có thông báo "bị hỏng" |
| gỡ rồi cài lại ngay trong một phiên, đăng xuất, đăng nhập | như trước khi gỡ |
| gỡ, khởi động lại, cài lại, khởi động lại, đăng nhập | như trước khi gỡ |
| chỉ gỡ `caramos-settings-xfce`, đăng xuất, đăng nhập; rồi cài lại riêng gói đó | lần đầu là panel của Mint, không có thông báo nào; sau khi cài lại là giao diện như cũ |

Trên máy đó còn 182 file `.pyc` từ những lần root chạy trước đó, phần lớn là lần nâng cấp của bản 1.6.0. Sau một lần chạy `caramos-ota-check` và `caramos-ota-boot-update` của bản mới thì còn 0.

**Case ổ đầy (F5, F6) chưa chạy lại trên máy ảo.** Thay vào đó, `caramos-ota-update` chạy bằng root trong container trên một ổ tmpfs đầy thật, chừa lại 8 tới 240 KB. Với code cũ, chừa 8 và 20 KB thì các lần chạy sau đều báo "marshal data too short", dù ổ đã trống lại. Với code mới thì không file `.pyc` nào được ghi, và lần nào cũng chạy được.

## Máy, gói, kho

| | `caramxfce2a` (Xfce, 2 GB) | `caram2a` (Cinnamon, 4 GB) |
|---|---|---|
| Bắt đầu từ | snapshot `first-login` (CaramOS 1.5.4.12) | như bên trái |
| Chuẩn bị | caramos-ota 1.6.0 và plugin 2.20.0 của tag v1.6.0, `--upgrade` lên 1.6.0, tiếng Việt, Full HD, thêm tài khoản `lan` (mật khẩu thử lấy từ file, không in ra), lan đăng nhập lần đầu và nhận giao diện mới | như bên trái, không có plugin; lần kiểm hằng ngày lúc khởi động tự đưa máy lên 1.6.0 |
| Case | a, b, c, d, e | b |

Gói được dựng hai lượt trên máy chủ dựng, không tải lên đâu cả:

- Lượt đầu lúc 18:40, từ `81a23ddf`: `911` là cây như hiện có, `912` thêm bước bàn giao 1.7.0.1 (như commit `cb8d7acb` của lab), `915` có danh sách ghi caramos-business 0.4.4, fcitx5 `+caramos3` và captdriver `-0caramos2`.
- Lượt hai lúc 20:00, từ `49ec0e42` (đã có #455, #461, #462): `921`, `922` và `925`, tương ứng với ba bản trên.

Case a chạy trên 911. Từ case b trở đi mọi thứ chạy trên lượt 92x.

**Kho gói là kho cục bộ đặt trong máy ảo**, mượn công cụ của job 4a (`qa-4a/guest`) và ký bằng chìa riêng của job này. Kho trả lời ở đúng địa chỉ của PPA thử. Trang CaramOS giả cũng nằm trong máy ảo và trả lời tỷ lệ phát dần. Không có gì được tải lên, trang thật không đếm lần nào.

Kho có các cây sau:

- n4 = 921 (business 0.4.3);
- n5 = 921 cộng business 0.4.4;
- n6 = 922;
- n7 = 925 cộng fcitx5 `+caramos3` và một gói captdriver rỗng.

Ở case e, cây n6 chạy trên máy laptop để gói đi qua dây mạng của máy ảo. Ảnh chụp và log nằm ở `caramos-dev/caramos-1.7/vm-rest/` (`shots/`, `runs/`, `report.md`). Lúc kết thúc, hai máy ảo đã tắt, snapshot `vmr-*` đã xóa và khóa đã trả. Mục "Cách thấy lại" dưới đây vì vậy kể các bước, không kể tên snapshot.

## Bảng kết quả

| Giờ | Máy | Case | Kết quả |
|---|---|---|---|
| 18:41–19:45 | X | **a, PR #445**: gỡ hết rồi cài lại, có bấm và không bấm nút Start của Mint, đăng xuất, đợi 15 giây, đăng nhập | **trượt ở đường quay lại** (F2, F3). Không lần nào có nút Start thứ hai. File của người dùng trên màn hình nền, phím tắt và hình nền đều còn |
| 20:10 | X | **b, TC-PKG-09 khi phiên đang mở** | **đạt**: gỡ xong sau 88 giây, không còn diversion nào, không dịch vụ nào lỗi. Lệnh `--machine` của prerm chỉ dừng đúng sáu unit của CaramOS ở cả hai phiên. Panel, fcitx5, xed và Thunar vẫn chạy. Chữ thành ô vuông (F4) |
| 21:52 | C | **b, như trên, trên Cinnamon** | **đạt**: gỡ xong sau 39 giây, cũng đúng sáu unit. Cinnamon không khởi động lại, không cửa sổ nào đóng. F4 rộng hơn: cả đồng hồ trên panel. F7 sau khi đăng nhập lại |
| 20:17 | X | **Cửa sổ mật khẩu (pkexec) của bàn giao trong Trung tâm cập nhật** | **đạt**: có cửa sổ "Cần xác thực để cài bản cập nhật CaramOS". Bấm "Thôi" thì hiện "Chưa cập nhật" cùng hai nút Thử lại và Đóng, máy không đổi gì. Câu của polkit dịch chưa hay (N1) |
| 20:20 | X | **TC-HO-32, cắt điện ngay trước metapackage** | **đạt**: lần khởi động sau cấu hình bốn gói đã giải nén rồi cài metapackage, mất 28,5 giây tới màn đăng nhập, gõ được "tiếng việt" |
| 20:23 | X | **TC-HO-32, cắt lúc caramos-artwork vừa giải nén** | **đạt**: 33,3 giây, gõ được tiếng Việt, audit 0 |
| 20:26 | X | **TC-HO-32, ổ đầy cả phần dành cho root** | **trượt** (F5, F6) |
| 20:36 | X | **TC-HO-27, bản sửa bị treo** | **đạt**: hết giờ thì systemd dừng nó, màn đăng nhập hiện ở giây 244, gõ được tiếng Việt. Lần khởi động sau bàn giao xong trong 24 giây (N2) |
| 20:47 | X | **TC-HO-08b** | **đạt**: thông báo hiện ra cùng nút "Xem cách bật lại". Bật lại nguồn thì máy cập nhật và bàn giao |
| 20:56–21:15 | X | **e, rút dây mạng lúc đang tải** | **đạt**: máy chờ `not-downloaded`, không có gì bắt đầu cả. Lần kiểm sau tải lại, lần khởi động không mạng sau đó bàn giao xong |
| 21:16 | X | **TC-ROL-15, nửa đầu** | **đạt**: caramos-business giữ bản 0.4.3, log có câu "this caramos-ota does not list it", cập nhật nền bỏ qua nó |
| 21:22 | X | **TC-OTA-10 ở 5 %** | **đạt**: máy chờ `rollout`, không gói nào lên bản mới, cả lúc cập nhật nền |
| 21:34 | X | **TC-OTA-10 và TC-ROL-15 ở 100 %** | **đạt**: một lần kiểm đưa caramos-ota lên trước, rồi business lên 0.4.4 và fcitx5 lên `+caramos3`. Không cài captdriver |

## Lỗi và điểm nhỏ

### F1 (nhẹ, Xfce): chỉ gỡ `caramos-settings-xfce` thì lần đăng nhập sau dựng lại giao diện CaramOS, kèm câu "Thanh tác vụ bị hỏng nên CaramOS đã dựng lại theo kiểu bạn chọn."

- **Cách thấy lại:** máy Xfce có gói 911, tài khoản dùng giao diện mới. Chạy `apt-get purge caramos-settings-xfce` (gói này kéo theo caramos-desktop-xfce), đăng xuất rồi đăng nhập.
- **Nguyên nhân:** `xfce.bars_broken()` trả `SET_ASIDE` mỗi khi còn file đã cất, không xét xem CaramOS có được cài lại không.
- **File:** `packages/caramos-ota/usr/share/caramos-ota/customize/xfce.py`, `engine.py` (đoạn sửa ở khoảng dòng 4725).
- **Đề xuất:** chỉ coi là `SET_ASIDE` khi `caramos-settings-xfce` đã được cài lại. Trường hợp đó dùng một câu riêng như "CaramOS đã trả lại giao diện bạn chọn", không dùng chữ "bị hỏng".
- **Đã sửa:** chỉ coi là `SET_ASIDE` khi có file mặc định của `caramos-settings-xfce` (`/usr/share/caramos/xfce/…/xfce4-panel.xml`). Ai chỉ gỡ gói đó thì giữ panel của Mint. Không cần câu riêng nữa, vì khi cài lại thì file cũ về chỗ trước khi phiên mở (F3).

### F2 (nặng, Xfce, mục I2 của #445 lúc đăng xuất): gỡ khi phiên đang mở, rồi đăng xuất và đăng nhập lại thì thanh tác vụ lại hỏng như I2

Thanh tác vụ chỉ còn một dải tối với bốn nút ở giữa, không có nút Start, đồng hồ hay khay. Chỉ khởi động lại máy mới hết.

- **Cách thấy lại:** máy Xfce có gói 911 và đã làm bước 4 của 4b, lan đang đăng nhập. Gỡ bảy gói, đăng xuất từ menu, đợi 25 giây, đăng nhập. Đã thấy ba lần, cả khi tắt tự đăng nhập.
- **Nguyên nhân:** lượt thứ hai của #445 là một unit tạm của `systemd --user`. Unit này chỉ chạy khi trình quản lý unit của lan dừng, mà lúc đăng xuất nó không dừng: agent demo của geoclue (và applet máy in của Mint) giữ phiên ở trạng thái `closing`. Vì vậy xfconfd cũ, vẫn nhớ thanh tác vụ của CaramOS, phục vụ luôn lần đăng nhập sau.
- **File:** `packages/caramos-desktop/debian/caramos-settings-xfce.d/50-accounts.postrm`.
- **Đề xuất:** đừng đợi trình quản lý dừng. Có hai cách:
  - Sau lượt đầu, bảo xfconfd của phiên đang mở quên panel (`xfconf-query -c xfce4-panel -p / -r -R` chạy bằng tài khoản đó), rồi chạy lại lượt xử lý file.
  - Gắn unit với phiên thay vì với trình quản lý, hoặc theo dõi `xfce4-panel.xml`.

  Kèm theo nên có một test với phiên còn sót tiến trình lúc đăng xuất. Trong lúc chờ sửa, hướng dẫn gỡ có thể dặn "khởi động lại máy sau khi gỡ".
- **Đã sửa:** unit tạm giờ đợi `xfce4-session` của tài khoản kết thúc, không đợi trình quản lý unit nữa. Khi phiên hết, nó tắt xfconfd (để xfconfd ghi nốt những gì còn nhớ), cất file như lượt đầu, rồi tắt nốt xfconfd nào vừa được gọi dậy. Lần đăng nhập sau có một xfconfd mới, đọc file của Mint. Khởi động lại máy thì `systemd --user` dừng unit và việc đó vẫn được làm, như trước.

### F3 (nặng, Xfce, đường quay lại của #445): gỡ rồi cài lại CaramOS thì tài khoản không có lại thanh tác vụ như cũ

- **Cài lại, rồi đăng xuất, đợi 15 giây, đăng nhập**, có bấm hay không bấm nút Start của Mint cũng vậy. Thanh tác vụ có kiểu CaramOS, nhưng không có dock, đồng hồ, khay hay Control Center.
  - Bước sửa lúc đăng nhập ghi panel bằng số hiệu của CaramOS (`1 100 3 5 6`), nhưng tài khoản lại đang giữ giá trị của Mint cho đúng các số đó, và giá trị của Mint thắng.
  - Font vẫn là "Ubuntu 10".
- **Cài lại rồi khởi động lại máy**, kể cả khi chưa từng đăng nhập vào panel của Mint. Nút Start và dock đúng, nhưng đảo bên phải không có ngày, ngày âm, giờ, mạng và âm lượng: panel-1 còn `1 100 3 6`, mất plugin 5 (caramos-control-center). Trước #445, cùng các bước này vẫn trả lại đủ giao diện (vm-xfce1, phần F).
- **Cách thấy lại:** như F2, rồi cài lại bằng `apt-get install caramos-desktop-xfce`.
- **File:** `customize/engine.py` (bước sửa lúc đăng nhập), `customize/xfce.py`, `caramos-settings-xfce.d/50-accounts.postrm`.
- **Đề xuất:** khi gặp `SET_ASIDE`, đặt lại file `xfce4-panel.xml.caramos-removed*` mới nhất nào còn nhắc tới plugin của CaramOS, và xóa các mục `plugin-N` mà giao diện không tự ghi. Thêm test cho tài khoản đang giữ giá trị plugin-1 tới 15 của Mint.
- **Đã sửa:** khi các gói trở lại, bước làm mới giao diện trước lúc phiên mở (`Xsession.d/97caramos-look-refresh`) đặt lại chính các file đã cất: thanh tác vụ, `gtk.css`, và tên theme, icon, con trỏ trong `xsettings.xml`. Trước đó nó tắt xfconfd còn sót của phiên cũ. Vì vậy không còn phải dựng lại thanh tác vụ trong phiên, là chỗ làm mất Control Center.
  - Nếu người dùng đã sửa panel của Mint thì panel của họ ở lại. Theme, icon, con trỏ hay `gtk.css` mà họ đã tự chọn sau khi gỡ cũng vậy.
  - `caramos-ota` có thêm một trigger ở `/usr/share/caramos/xfce`, nên chỉ cài lại `caramos-settings-xfce` cũng đủ.

### F4 (nhẹ, cả hai bản): trong phiên đang mở lúc gỡ, mọi chữ biến thành ô vuông

Bị cả menu, thanh bên của trình quản lý file, ô tìm của menu Start và ngày trên panel. Trên Cinnamon bị luôn cả đồng hồ và cửa sổ chào mừng. Chỉ tên cửa sổ còn đọc được.

- **Cách thấy lại:** máy có gói 921, tài khoản dùng giao diện mới đang đăng nhập, mở sẵn xed và trình quản lý file. Gỡ các gói bằng `tools/purgeall.sh xfce|cinnamon`.
- **Nguyên nhân:** font của phiên là "Be Vietnam Pro 10", font này đi theo caramos-artwork. Các chương trình GTK đang chạy không tự đổi sang font khác.
- **File:** `caramos-settings-xfce.d/50-accounts.postrm`. Bên Cinnamon không có bước nào chạy bằng tài khoản đang đăng nhập.
- **Đề xuất:** với tài khoản đang đăng nhập, đặt `/Gtk/FontName` (Xfce) hoặc `org.cinnamon.desktop.interface font-name` (Cinnamon) về font mặc định của Mint, nếu font đang dùng là của caramos-artwork. Hoặc chấp nhận lỗi này và dặn trong hướng dẫn gỡ.
- **Giới hạn đã biết của 1.7.0:** gỡ các gói CaramOS trên một máy CaramOS là việc hiếm. Đăng xuất rồi đăng nhập lại là hết trên Xfce (đã thấy lại lúc 22:45). Trên Cinnamon, font của tài khoản vẫn mang tên cũ, nhưng chương trình mở sau khi gỡ tự lấy font khác, nên chữ đọc được.

### F5 (nặng, thấy trên Xfce, Cinnamon chạy cùng code): sau khi cắt điện lúc bàn giao rồi khởi động trên ổ đầy, một file `.pyc` bị cụt chặn bàn giao mãi mãi

Lỗi còn nguyên cả khi ổ đã có chỗ trống lại, cả khi bấm từ Trung tâm cập nhật.

- **Cách thấy lại:** máy Xfce với engine 1.7.0.1, bàn giao đang chờ. Chạy `tools/cut.sh rootfull <snapshot> unpack fillroot=3 fillroot=3 fillroot=3`: điện tắt khi dpkg bắt đầu cài caramos-artwork, và các lần khởi động sau chỉ còn 16 MiB cho root, 0 cho người dùng.
  1. **Lần khởi động đầu sau khi cắt:** bước sửa không xong, rồi ghi kết quả cũng lỗi (F6). Xorg không chạy được trên ổ đầy nên LightDM khởi động lại liên tục và màn hình đen; phần này là của Linux, không phải của CaramOS.
  2. **Dọn chỗ trống rồi khởi động lại:** lần nào cũng báo `Migration 20261228100000_hand_over_to_packages failed: marshal data too short`. Sau ba lần thì ra câu "3 starts did not finish CaramOS 1.7.0.1; the Update Center offers it".
  3. **Chạy bằng root `caramos-ota-update --target 1.7.0.1 --only 20261228100000_hand_over_to_packages`** (Trung tâm cập nhật chạy đúng lệnh này sau khi nhập mật khẩu): cũng lỗi y như vậy.

  Máy ở lại 1.6.0 với bàn giao đã bắt đầu. Gõ tiếng Việt và màn hình nền vẫn dùng được.
- **Nguyên nhân:** `caramos_ota_update/__pycache__/leftovers.cpython-312.pyc` chỉ còn 36864 byte, được ghi lúc 20:27:15 trong lần khởi động trên ổ đầy. `_write_atomic` của Python không kiểm tra lần ghi bị thiếu khi ổ đầy, rồi vẫn đổi tên file dở dang vào đúng chỗ. Phần đầu của file còn nguyên, nên Python tin file đó và không đọc lại mã nguồn.
  - Gói caramos-ota không có sẵn `.pyc` từ lúc cài (prerm có ghi: chúng sinh ra từ các lần root chạy).
  - Một file `.pyc` rỗng (0 byte) thì vô hại, vì Python dịch lại.
- **Bằng chứng:** chỉ xóa hai file `.pyc` đó thì cùng lệnh trên chạy tiếp tới "Waiting: in-use".
- **File:** các unit chạy bằng root của caramos-ota, trong đó có `caramos-ota-boot-update.service`; `debian/postinst`, `debian/prerm`.
- **Đề xuất:** chạy các dịch vụ root với `PYTHONDONTWRITEBYTECODE=1` (helper pkexec và các lệnh `python3 -I -m` của postinst thì thêm `-B`). Hoặc dịch sẵn các module một lần trong postinst (`py3compile -p caramos-ota`) và giữ bước dọn của prerm. Cách nào cũng nên kèm một test: có một file `.pyc` cụt cạnh `leftovers.py` thì `caramos-ota-update` vẫn phải chạy được.
- **Đã sửa:** không chương trình nào của caramos-ota chạy bằng root còn ghi `.pyc`: `caramos-ota`, `caramos-ota-update`, các helper gọi qua pkexec, `engine.py system` và các lệnh `python3` trong script của gói. Ngoài ra `caramos-ota` và `caramos-ota-update` xóa mọi `__pycache__` của gói trước khi nạp module đầu tiên, nên máy đã có file cụt cũng tự qua được.
  - Không đặt biến môi trường trong unit, vì `python3 -I` bỏ qua `PYTHONDONTWRITEBYTECODE`, và người chạy bằng `sudo` không đi qua unit. Không dùng `py3compile` lúc cài, vì nó ghi file theo đúng cách bị lỗi ở trên.
  - Cái giá: mỗi lần chạy, Python dịch lại mã nguồn. Đo trên một máy bàn mạnh: phần chạy trước khi màn hình nền hiện ra thêm khoảng 10 mili giây, cửa sổ Trung tâm cập nhật và Driver Check thêm khoảng 30, lệnh `caramos-ota` thêm 46 tới 61.
  - Các gói khác: chương trình root của caramos-desktop và caramos-convert vốn đã chạy với `-B`. caramos-business (`caramos-business-helper`, `caramos-business-server`) hết lỗi này từ bản 0.4.3.
  - **Còn một giới hạn:** máy ở 1.6.0 trở về trước mà đã có sẵn file cụt thì có thể không tự nhận được 1.7.0, vì bản cũ hỏng ngay lúc bắt đầu kiểm tra. `sudo apt update && sudo apt upgrade` đưa caramos-ota lên bản mới, sau đó máy tự chạy tiếp.

### F6 (nhẹ): trên ổ đầy, bước cập nhật lúc khởi động kết thúc bằng traceback của Python

`write_result` (`auto_update.py`, dòng 916) gặp `OSError: [Errno 28]`, nên unit lỗi mà log không có dòng nào của nó, và file `state.json.tmp` bị để lại.

- **Đề xuất:** bắt `OSError` trong `write_result`, ghi một dòng "ổ đầy, không ghi được kết quả", rồi xóa file `.tmp`.
- **Đã sửa:** không ghi được kết quả hay `state.json` thì journal có một câu nói rõ file nào và vì sao, việc cập nhật đi tiếp tới hết, và không để lại file `.tmp`. Nếu ngay cả `boot-update-pending` cũng không ghi được số lần thử thì lần khởi động đó chưa cài gì, để lần sau làm: lần thử không được đếm có thể lặp mãi.

### F7 (nhẹ, Cinnamon, mở rộng lỗi 4 của vm-cin1): sau khi gỡ, tài khoản dùng giao diện mới đăng nhập vào một màn hình đen, không có nút Start

Icon là Mint-Y, panel vẫn nhắc tới applet của CaramOS. Trong dconf của tài khoản vẫn còn `caramos-dark`, `Tela-circle-dark`, "Be Vietnam Pro 10" và hình nền trong `/usr/share/backgrounds/caramos/`, mà tất cả những thứ đó đã mất theo gói.

- **Cách thấy lại:** máy Cinnamon có gói 921, lan đang đăng nhập. Chạy `tools/purgeall.sh cinnamon`, đăng xuất, đăng nhập lại.
- **Đề xuất:** làm cho Cinnamon như #445 đã làm cho Xfce. Lúc purge, với tài khoản nào có giá trị trỏ tới theme, icon, font, hình nền hay applet của các gói CaramOS thì `dconf reset` các khóa đó. Hoặc ghi vào TC-PKG-09 rằng tài khoản như vậy giữ giao diện hỏng, và đó là chủ ý.
- **Đã sửa (24/12).** Lúc trước ghi là giới hạn đã biết, vì tưởng phải ghi từng khóa qua D-Bus của phiên đang mở. Thật ra không cần D-Bus: `dconf` đọc được riêng file cài đặt của tài khoản, và dựng lại được cả file đó trong một bước.
  - **Lúc gỡ hẳn (purge)**, `caramos-settings-cinnamon` xem từng tài khoản, bằng quyền của chính tài khoản đó. Giá trị nào trỏ tới thứ đã đi theo gói (theme, icon, con trỏ, font, hình nền, applet, extension) thì bỏ, để Mint dùng mặc định của nó. Mọi giá trị khác giữ nguyên. Tài khoản không có giá trị nào như vậy thì không bị đụng tới.
  - **Ai đang đăng nhập** thì màn hình không đổi. Việc này đợi tới lúc họ đăng xuất hoặc tắt máy.
  - **Không mất gì:** những giá trị đã bỏ nằm ở `~/.config/dconf/user.caramos-removed`. Cài lại CaramOS thì lần đăng nhập Cinnamon kế tiếp trả giao diện về như cũ, trừ chỗ người dùng đã tự đổi trong lúc dùng Mint.
  - **Đã thấy trên máy thử (24/12, máy Cinnamon, gói dựng từ nhánh sửa).** lan dùng giao diện Windows sáng, có hình nền riêng, đồng hồ hiện giây và hiện file ẩn. mai dùng giao diện CaramOS tối, đúng trường hợp của F7.
    - lan đang đăng nhập lúc gỡ: màn hình giữ nguyên (chữ trên panel thành ô vuông, là F4). Đăng xuất rồi đăng nhập lại thì vào màn hình của Mint, có nút Start, menu mở được. Hình nền riêng, giây trên đồng hồ và file ẩn vẫn còn.
    - lan khởi động lại máy thay vì đăng xuất: kết quả như trên.
    - mai không đăng nhập lúc gỡ: đăng nhập vào màn hình của Mint, có nút Start và hình nền của Mint.
    - Cài lại CaramOS, sau khi cả hai đã dùng qua màn hình của Mint: đăng nhập là có lại đúng giao diện cũ của từng người.
  - **Giới hạn còn lại:**
    - Panel có một applet của CaramOS thì cả panel về mặc định của Mint, kể cả applet người dùng tự thêm vào đó. Cài lại CaramOS thì có lại.
    - Mất điện sau khi gỡ mà chưa kịp đăng xuất, thư mục nhà đang khóa mã hóa, hoặc ổ đầy: tài khoản đó vẫn gặp màn hình đen như trước. Cài lại CaramOS thì hết. Bản Xfce cũng vậy.
    - `apt remove` (không phải `purge`) không đụng tới cài đặt của ai, như trước.

### N1 (điểm nhỏ, không phải code của CaramOS): câu polkit dưới tiêu đề cửa sổ mật khẩu dịch chưa hay

Câu đó là "Một ứng dụng là cố gắng thực hiện một hành động đòi hỏi các đặc quyền…". Đây là bản dịch tiếng Việt của Ubuntu cho polkit.

- **Đề xuất:** để nguyên cho 1.7.0. Sau đó gửi bản dịch tốt hơn cho nhóm dịch của Ubuntu, ví dụ "Ứng dụng này cần quyền quản trị. Bạn hãy nhập mật khẩu để tiếp tục."
- **Để nguyên,** như đề xuất.

### N2 (điểm nhỏ): sau một lần sửa bị treo, file `/var/lib/caramos-ota/boot-repair-begun` nằm lại cả khi bàn giao đã xong

- **Đề xuất:** gọi `_forget_repair()` ngay ở lần khởi động ghi dấu bàn giao xong (`auto_update.py`).
- **Đã sửa:** file đó được xóa cùng lúc với bản ghi bàn giao (`handover.finished()`), dù bàn giao xong ở lần khởi động hay từ Trung tâm cập nhật.

## Chi tiết từng case

### a. Xfce, PR #445

- 911 cài bằng các tùy chọn của 4b: 2 gói nâng bản (plugin 2.20.0 lên 2.21.0 qua `Breaks` mới), 5 gói mới, mất 23 giây, audit 0. Bước 4 của 4b dọn 264 file. Tự đăng nhập đã tắt.
- Có hai biến thể:
  - **a1:** sau khi gỡ, bấm nút Start (Whisker) của Mint.
  - **a2:** không bấm.
- Cả hai đều dẫn tới F3, và còn F2 nếu đăng xuất thay vì khởi động lại.
- Không lần nào có nút Start thứ hai. File `ghi-chu-cua-lan.txt` trên màn hình nền, phím tắt Ctrl+Alt+N và hình nền đều còn.

### b. TC-PKG-09 khi phiên đang mở

- Xfce, 20:10, gói 921. Gỡ bảy gói xong với mã 0 sau 88 giây. Lúc 20:11:21, cả hai trình quản lý unit (của phiên lan, và của caram chỉ có phiên ssh) dừng trong vòng 0,1 giây đúng sáu unit:
  - daily-wallpaper.timer
  - auto-update-notify.path
  - notices.timer
  - reboot-notice.path
  - sound-level.service ("Got SIGINT, exiting")
  - templates.timer (vốn không chạy)

  Ngoài sáu unit đó không có gì dừng hay khởi động lại.
- Cinnamon, 21:52, gói 921. Gỡ sáu gói mất 39 giây, cũng đúng sáu unit đó ở hai phiên. `cinnamon --replace`, nemo-desktop, fcitx5, xed và Nemo vẫn giữ tiến trình. Đăng xuất rồi đăng nhập lại thì phiên cũ cũng nằm ở `closing` như trên Xfce, nhưng lần đăng nhập mới vẫn là một Cinnamon chạy được (F7).

### c. Bàn giao: pkexec, cắt điện, ổ đầy, bản sửa treo, TC-HO-08b

- **Chuẩn bị.** Từ 1.6.0, lan đang đăng nhập, cây n6. Lần kiểm hằng ngày đưa engine lên 1.7.0.1 trong 89 giây, chờ `in-use`, tải 5 gói (7,2 MB) và ghi `boot-update-pending`.
- **Cửa sổ mật khẩu.** Mở Trung tâm cập nhật từ menu Start (gõ "trung tam cap nhat" là ra): "CaramOS 1.7.0.1 — Bạn đang dùng 1.6.0". Bấm "Cập nhật" thì hiện "Đang cập nhật lên CaramOS 1.7.0.1 / Đang chuẩn bị…" và cửa sổ polkit "Mật khẩu cho caram:" (lan không phải quản trị).
  - Lỗi do cách test: lần đầu mở Trung tâm cập nhật từ helper ssh thì polkit báo ngay "Not authorized", vì tiến trình không thuộc phiên nào. Mở từ menu Start thì đúng.
- **Các lần cắt điện** dùng `cut-arm.sh` của 4b, chép thêm hai thời điểm `meta` và `artdone`.
  - **Cắt trước metapackage:** ổ giữ lại bốn gói đã giải nén mà chưa cấu hình. Lần khởi động sau cấu hình chúng (conffile giữ nguyên, `keep`), rồi cài `caramos-desktop-xfce`.
  - **Cắt sau khi giải nén artwork:** lần khởi động sau giải nén lại artwork đè lên chính nó (`upgrade 0.1 0.1`), rồi cài tiếp.
  - Cả hai lần: có thông báo "Đã cập nhật CaramOS"; năm file của bộ gõ và nguồn Lotus ở đúng tên thật; 13 diversion; không còn file nào bị cất riêng ra, chỉ trừ `ca-certificates.conf.dpkg-old` của Ubuntu.
- **Bản sửa treo:** dùng `short-times.sh` (giới hạn 3 phút và 1 phút), cắt ở `common`, rồi cho postinst của settings-common treo.
  - Màn cập nhật hiện "Đang cập nhật CaramOS. Có máy mất 10 phút. Đừng tắt máy.".
  - Ở giây 183,7, caramos-ota báo "Asked to stop while repairing unfinished packages; finishing first". Tới giây 244 thì bị kill.
  - Màn đăng nhập hiện ngay sau đó, gõ được "tiếng việt", settings-common ở trạng thái `iF`, audit ra 11 dòng.
  - Lần khởi động sau xong trong 24,0 giây, audit 0. Lần sau nữa mất 3,5 giây.
- **TC-HO-08b.**
  1. Tắt hai nguồn của CaramOS như Software Sources làm (`Enabled: no`). Máy không nhận gì mới.
  2. Đặt một thông báo thử, cấp `warning`, `max_version` 1.6.99.99, lấy qua `CARAMOS_OTA_NOTICES_URL` (file `guest/hob/thong-bao.json`). Cửa sổ "Thông báo từ CaramOS" hiện câu "Máy bạn đang tắt nguồn cập nhật của CaramOS" cùng hai nút "Xem cách bật lại" và "Đã hiểu".
  3. Bấm "Xem cách bật lại" thì Firefox mở đúng link. Máy thử không vào được trang thật, nên trang hiện "Không thể kết nối".
  4. Bật lại nguồn: lần kiểm sau đưa engine lên 1.7.0.1, lần khởi động sau bàn giao xong.
  - Chưa kiểm ở đây: bản thân trang hướng dẫn. Trang này do repo khác đưa lên trang web (plan 4b, Task 17).

### d. TC-ROL-15 và TC-OTA-10 từ kho cục bộ (Xfce)

- **Chuẩn bị.** Máy có 921 và caramos-business 0.4.3. Lần kiểm hằng ngày đã đưa fcitx5 lên `+caramos2` (bản dựng lại trong danh sách của 921). Chưa cài printer-driver-captdriver.
  - `/etc/caramos-release` của bản thử ghi 1.6.0.1. Đây là chuyện đã biết của bản thử (con dấu chỉ nâng danh sách khi changelog đã phát hành), không phải lỗi.
- **Cây n7, đứng thay cho bản sửa nóng `x.y.z.n`.** Ở đây chỉ số thử là mới.
  - `1.7.0~test925` có trong danh sách business 0.4.4, fcitx5 `+caramos3` và captdriver `-0caramos2`.
  - Sáu gói fcitx5 dựng lại từ cache của apt, chỉ đổi số (`tools/repack3.sh`).
  - captdriver là một gói rỗng.
- **Ở 5 %, máy ở nhóm 50:** máy chờ `rollout`. Với từng gói fcitx5, log ghi "is on the PPA, but this caramos-ota does not list it". Cập nhật nền bỏ qua chúng với lý do `caramos-ppa`.
- **Ở 100 %:** trong cùng một lần kiểm, engine lên trước. Rồi lượt chạy tiếp theo (với `--skip-self-update`) nâng business lên 0.4.4 và sáu gói fcitx5 lên `+caramos3`, tổng cộng 12 gói đổi. Không cài captdriver.

### e. Rút dây mạng giữa lúc tải (PR #446)

- **Cách dựng.** Kho thử chạy trên máy laptop, trong mạng ảo của máy thử (`tools/hostppa.py`, gói `.deb` đi ra khoảng 150 KB/s, tự tắt sau 10 phút). Proxy apt của máy ảo trỏ về đó. "Dây mạng" là link của chính máy ảo này, rút và cắm lại bằng `virsh domif-setlink`.
- **Rút lúc đang tải engine, trong 150 giây:** lần kiểm thoát với mã 5 ("OTA self-update failed"). Máy vẫn ở 1.6.0, không đổi gì, trên màn hình không hiện gì. systemd hẹn lần kiểm thử lại sau một giờ.
- **Rút lúc đang tải `caramos-artwork`:**
  - Log ghi "Handover: apt-get --download-only failed … Connection timed out", rồi "waits: not-downloaded (the handover); the next daily check tries again".
  - Không có `handover.json`, không có `boot-update-pending`, không có gì bắt đầu cả.
- **Cắm dây lại:** lần kiểm sau tải đủ 5 gói. Lần khởi động sau đó, dù rút dây ngay từ lúc khởi động, vẫn bàn giao xong (36,9 giây). Máy lên 1.7.0.1, audit 0.

## Công cụ

Mọi thứ nằm trong `caramos-dev/caramos-1.7/vm-rest/tools/`, phần lớn chép từ `qa-4a` và lab 4b, đổi đường dẫn:

- `q.sh`: mọi lệnh chạy trong máy ảo đi qua đây, như script được chép vào máy.
- `cut.sh`, `cut-arm.sh`: hai thời điểm cắt mới `meta` và `artdone`.
- `ga.sh`: dùng guest agent khi ổ đầy không chép được script nữa.
- `hob.sh`, `proxy.sh`, `hostppa.py`, `repack3.sh`.
