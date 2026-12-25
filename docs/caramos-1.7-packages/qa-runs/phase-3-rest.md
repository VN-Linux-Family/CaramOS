# Kết quả QA giai đoạn 3: những ca còn lại

Ghi lại các ca của giai đoạn 3 trong [qa.md](../qa.md) mà tới ngày 24/12/2026 chưa ai nhìn thấy trên máy: công cụ của Mint sau khi chuyển (TC-CONV-07), bản sao cài đặt (TC-CONV-11), `mint-meta` (TC-CONV-12), khởi động lại bằng tài khoản thường và máy đã bật lâu (TC-CONV-13), người gõ tiếng Trung (TC-CONV-17), phần còn thiếu của chạy thử (TC-CONV-18), đồng hồ chạy chậm và thư mục riêng đã chuyển ở máy khác (TC-RUN-11); và các máy bị từ chối, mất mạng giữa chừng, chạy thử hỏng, tài khoản gây vướng (TC-CONV-04, 09, 19, 21). Các ca khác nằm ở [phase-3.md](phase-3.md), [phase-3-task12a.md](phase-3-task12a.md) và [phase-3-cuts.md](phase-3-cuts.md).

## Lần chạy 24/12/2026

### Chạy bằng gì

- Nhánh gộp `caramos-1.7-together-3` tại `504a9733b`, bản dựng thử `1.7.0~test71`. Hai bản sửa của F2 được dựng riêng và cài đè lên máy Xfce đã chuyển.
- Kho apt có ký đặt trong phòng máy, đóng vai PPA. Trang tải gói cũng ở đó.
- Hai máy ảo 4 GB RAM, 2 CPU, không có driver đồ họa: Linux Mint 22.3 Cinnamon và 22.3 Xfce, cài từ ISO của Mint rồi dùng như một người thật (đổi giao diện, thêm kho, thêm và gỡ app, có tài liệu). Máy chủ chạy cùng lúc tám, chín máy ảo khác, nên số giây dưới đây là số của một máy chậm.
- Năm tài khoản trên máy Cinnamon: `caram` là quản trị viên; `ban2` là tài khoản thường; `gotrung` và `gotrung2` gõ tiếng Trung; `moi` chưa từng đăng nhập trên Mint. Ba tài khoản trên máy Xfce: `caram`, `ban2` và `gotrung`.
- USB trên máy Xfce là một ổ ảo 2 GB cắm vào cổng USB, một phân vùng VFAT, trên đó có gói `caramos-convert`.
- Tiếng Việt và tiếng Trung được gõ bằng bàn phím của máy ảo, rồi đọc lại chữ trong tệp mà chương trình đã lưu.

### Kết quả

| Ca | Làm gì | Kết quả |
|---|---|---|
| CONV-07, Cinnamon | Mở "Nguồn Phần mềm" từ menu, gõ mật khẩu quản trị viên. Bật rồi tắt "Kho mã nguồn", xem trang PPA, cập nhật danh sách gói. Mở "Quản lý Trình điều khiển". Cài `mintupgrade` từ kho của Mint rồi chạy | **Đạt.** "Kho chính thức" ghi zena và noble với đúng máy chủ của Mint. Bật "Kho mã nguồn" thì có thêm tệp nguồn, tắt thì tệp mất. Trang PPA có kho của CaramOS. Quản lý Trình điều khiển tìm xong và báo không cần thêm driver, đúng với máy ảo. `mintupgrade` 2026.12.22.1 qua bước kiểm phiên bản và nguồn điện, rồi dừng ở "Hệ điều hành của bạn chưa được cập nhật", như trên một máy Mint còn bản cập nhật chưa cài. Không cho chạy tiếp |
| CONV-11, Cinnamon | So bản sao của từng tài khoản với cài đặt đọc từ tài khoản đó trước khi chuyển | **Đạt.** Xem bên dưới |
| CONV-12 | `tools/qa/mint_meta_conflicts.py`, công cụ mới | **Đạt.** 844 gói mà `mint-meta-cinnamon` cần và 574 gói mà `mint-meta-xfce` cần, đối chiếu với 10 gói của bản dựng này và 34 gói đang có trên PPA: không gói nào `Conflicts` hay `Breaks` gói nào, theo cả hai chiều. `apt-get -s dist-upgrade` trên máy đã chuyển: 537 gói được nâng, không gói nào bị gỡ |
| CONV-13, tài khoản thường | `ban2` mở gói, một quản trị viên gõ mật khẩu hộ; `ban2` bấm "Khởi động lại" | **Đạt.** Không hỏi mật khẩu, máy tắt ngay, 52 giây sau có desktop |
| CONV-13, máy đã bật lâu | Bấm "Bắt đầu" khi máy đã chạy 21 phút, cho hai lịch kiểm tra của `caramos-ota` nổ đúng lúc đang chuyển | **Đạt.** Lần kiểm tra OTA dừng vì không lấy được khóa. Lần cập nhật hệ thống ghi "another program holds the CaramOS update lock; trying again in 15 minutes" và không cài gì. Lịch sử apt chỉ có lượt của việc chuyển |
| CONV-17, tiếng Trung, Cinnamon | `gotrung` bật IBus bằng cửa sổ "Phương thức nhập" của Mint; `gotrung2` chỉ thêm Pinyin trong cài đặt bàn phím của Cinnamon | **Đạt.** Trước khi chuyển, "nihao" và phím cách ra "你好". Ngay lần đăng nhập đầu sau khi chuyển, cả hai vẫn gõ ra "你好" trong trình soạn thảo và terminal, bằng IBus và Super+Space như cũ, Fcitx không chạy. Trả lại giao diện Mint rồi đăng nhập lại: vẫn "你好" |
| RUN-11, đồng hồ chậm | Đặt đồng hồ phần cứng về năm 2019, tắt giờ mạng, khởi động lại rồi mới đăng nhập `ban2` lần đầu | **Đạt.** Xem bên dưới |
| RUN-11, thư mục riêng đã chuyển ở máy khác | Lấy thư mục riêng của ba tài khoản đã chuyển, đặt vào một máy Mint khác, đổi vài cài đặt trên Mint, rồi chuyển máy đó | **Đạt.** Xem bên dưới |
| CONV-07, Xfce | Như trên máy Cinnamon | **Đạt sau khi sửa F2.** Lần đầu "Nguồn Phần mềm" không mở được từ menu. Với bản đã sửa: cửa sổ mật khẩu hiện ra, "Kho chính thức" ghi zena và noble, bật rồi tắt "Kho mã nguồn" thì tệp nguồn có rồi mất, trang PPA mở được. Quản lý Trình điều khiển báo không cần thêm driver. `mintupgrade` dừng ở cùng một bước như trên Cinnamon. `dpkg --audit`, `apt-get check` sạch, `dist-upgrade` thử: 518 gói được nâng, không gói nào bị gỡ |
| CONV-11, Xfce | Như trên máy Cinnamon, thêm thư mục và các kênh cài đặt của Xfce | **Đạt.** Xem bên dưới |
| CONV-17, tiếng Trung, Xfce | `gotrung` dùng IBus chọn bằng `im-config`, Pinyin trong danh sách của IBus, đổi bằng Ctrl+cách | **Đạt.** "你好" trước khi chuyển, ở lần đăng nhập đầu, lần sau, và cả sau khi trả lại giao diện Mint. Biểu tượng của IBus thì mất, xem F4 |
| CONV-18, phần còn thiếu, Xfce với ba tài khoản | Mở gói từ USB, chép tệp vào USB rồi rút ra, cài một gói bằng `apt` đúng lúc đang chạy thử | **Đạt.** Xem bên dưới |

### Bản sao cài đặt (TC-CONV-11)

`ban2`, `gotrung`, `gotrung2`, `caram` trên máy Cinnamon:

- Mọi tệp trong `~/.local/share/caramos/before-caramos` thuộc đúng tài khoản, không có tệp của người khác. Thư mục để quyền 0700, tệp 0600.
- `spices/` giống từng byte. `dconf.ini` là đúng các giá trị riêng của tài khoản, đọc từ cơ sở dữ liệu của tài khoản trước khi chuyển, không lẫn giá trị của hệ thống. Có thêm hai giá trị `desktop-effects-workspace` và `startup-animation` mà `96caramos-cinnamon-effects` ghi ngay trước đó trên máy không có driver đồ họa.
- Bản sao được ghi trước, rồi mới tới dấu mốc của tài khoản và các cài đặt mới.
- 55 tệp trong Documents và hồ sơ Firefox của `ban2`, ba tài liệu của `caram` không đổi.
- `moi`, chưa từng đăng nhập trên Mint: bản sao chỉ có hai giá trị trên, không có cài đặt nào của Mint. Đúng như qa.md mong đợi.

`caram`, `ban2`, `gotrung` trên máy Xfce: chủ, quyền và thứ tự như trên. Cơ sở dữ liệu dconf giống từng byte, `dconf.ini` chỉ có giá trị riêng của tài khoản (14, 12 và 21 giá trị). Thư mục thanh tác vụ và các kênh cài đặt của Xfce giống bản đọc trước khi chuyển, trừ hai tệp của `caram` mà chính `caram` đổi sau lúc đọc (cỡ biểu tượng trong Thunar, một thông báo về ổ đĩa).

### Đồng hồ chậm và thư mục riêng đã chuyển (TC-RUN-11)

Đồng hồ phần cứng ở năm 2019 thì lúc khởi động systemd tự đẩy giờ lên ngày nó được dựng, 15/10/2026. Một máy vừa bật vì vậy chậm nhất là 70 ngày so với lúc chuyển, không chậm hàng năm được.

- `ban2` đăng nhập lần đầu lúc đồng hồ ghi 15/10/2026: được chuyển một lần, được hỏi chọn giao diện, gõ ra "Tiếng Việt". Đăng nhập lần hai với đồng hồ vẫn chậm: không chuyển lại, cài đặt vừa đổi còn nguyên. Đăng nhập lần ba khi đồng hồ đã đúng: cũng không chuyển lại.
- Giờ bị đặt về 01/03/2019 khi máy đang chạy, rồi `gotrung` đăng nhập lần đầu: vẫn được chuyển đúng một lần.

Máy thứ hai với thư mục riêng của máy thứ nhất: mã của lần chuyển mới khác mã trong thư mục, nên tài khoản được chuyển lần nữa. Bản sao cũ được đổi tên thành `before-caramos.<mã cũ>` và giống từng byte so với trước (13 và 14 tệp). Bản sao mới giữ cài đặt đang dùng trên Mint: hình nền, kiểu danh sách, cỡ chữ vừa đổi. Hai trường hợp đã thấy:

- `caram` đang dùng một giao diện của CaramOS Looks: việc chuyển cất cài đặt nhưng không đặt lại gì, giao diện đang dùng giữ nguyên, không hỏi lại.
- `gotrung` đã trả lại giao diện Mint từ trước: các khóa được đặt lại, tài khoản được hỏi chọn giao diện như tài khoản mới, vẫn gõ được tiếng Trung.

Trước khi máy thứ hai được chuyển, `caram` nhìn thấy trên Mint một desktop CaramOS thiếu nút Start, vì applet đó không có trên Mint. Đó là việc của thư mục riêng dùng chung cho hai hệ, không phải của việc chuyển; chuyển xong thì đủ lại.

### Chạy thử với USB và `apt` (TC-CONV-18)

- Cắm USB vào thì Mint tự mở ra. Captain mở gói từ đó, cửa sổ chào hiện ra: tải 72 MB, cần 630 MB.
- Lần chạy thử thứ nhất mất 43 giây. Cùng lúc `apt-get install cowsay` chạy xong ngay, không phải đợi. Vì máy đã đổi, việc chuyển kiểm tra lại từ đầu, chạy thử lần hai (68 giây), rồi mới chuyển thật. Từ "Bắt đầu" tới "Máy đã là CaramOS" là 4 phút 40 giây.
- Chép 400 MB vào USB trong lúc chạy thử được. Rút USB ra trong lúc chạy thử cũng được, sau khi đóng Captain: khi cửa sổ Captain còn mở gói trên USB thì desktop báo USB đang bận, đúng như với mọi gói khác. Cắm lại, tệp đã chép còn nguyên.
- Bản chạy thử nói đúng việc đã xảy ra: danh sách gói giống hệt máy thật (1990 gói, 117 gói đổi), và mọi đường dẫn mà nó nêu trong ba thư mục riêng đều đổi đúng như vậy. Thư mục tạm lớn nhất 775 MB.
- Thư mục riêng của `ban2` và `gotrung` không đổi gì cho tới khi chính họ đăng nhập.

### Lỗi tìm thấy

- **F1 (nhỏ, chưa sửa).** Người gõ tiếng Trung bằng IBus không còn thấy trên thanh tác vụ là đang bật bộ gõ nào. Thanh tác vụ của Mint có applet bàn phím ("中", "us", bấm vào để đổi), thanh của CaramOS thì không, vì ở đó Lotus tự hiện chữ V hay E, mà Lotus không chạy cho tài khoản này. Vẫn gõ được, vẫn đổi được bằng Super+Space, và người dùng tự thêm được applet "Bàn phím" vào thanh tác vụ. Sửa hẳn thì phải có một bố cục thanh tác vụ riêng cho những tài khoản này. Xem lại: chuyển một máy Mint Cinnamon có tài khoản đã thêm `('ibus', 'libpinyin')` vào danh sách bàn phím.
- **F2 (vừa, đã sửa).** Trên CaramOS Xfce, app nào tự hỏi mật khẩu quản trị viên thì bấm vào không mở và cũng không báo gì, dù mở từ menu hay ghim ở thanh tác vụ. Đã thấy với "Nguồn Phần mềm", 5 trên 5 lần. Cài đặt màn hình đăng nhập và công cụ quản trị của Mint có cùng kiểu tệp `.desktop` (`Exec=pkexec`). Menu Start và thanh tác vụ mở app qua một tiến trình trung gian kết thúc ngay, mà `pkexec` không chạy cho chương trình đã mất tiến trình cha. Lỗi không do việc chuyển: 1.6.0 dùng cùng mã đó. Đã sửa trong `xfce4-caramos-plugin` 2.21.1 và `xfce4-docklike-plugin` 0.4.2-0caramos3, rồi thấy cửa sổ mật khẩu và "Nguồn Phần mềm" mở ra trên máy đã chuyển.
- **F3 (nhỏ, chưa sửa).** "Nguồn Phần mềm" hiện PPA của CaramOS như đang tắt, dù `apt` vẫn đọc kho này. Công cụ của Mint coi tệp `.sources` không có dòng `Enabled:` là đã tắt, mà `caramos-ppa.sources` không có dòng đó. Ai bấm bật rồi tắt thì tệp có `Enabled: no` và máy thôi nhận gói của CaramOS, cho tới khi người dùng bấm nút bật lại kho trong Trung tâm cập nhật. Thêm một dòng `Enabled: yes` là đủ, nhưng tệp này nằm trên mọi máy đã cài và nhiều chỗ kiểm tra đúng từng byte của nó.
- **F4 (vừa, chưa sửa, đã rõ nguyên nhân).** Trên CaramOS Xfce, biểu tượng khay kiểu cũ (XEmbed), ví dụ của IBus, có chỗ trên thanh tác vụ nhưng không được vẽ. Phần khay của Xfce chỉ vẽ đúng chỗ khi chạy trong tiến trình riêng, còn CaramOS cho nó chạy trong thanh tác vụ để đỡ tốn RAM (bản vá `systray-in-panel`, có từ 1.5.4.10). Trên Mint chưa chuyển thì biểu tượng hiện bình thường. Bỏ bản vá thì biểu tượng hiện lại, nhưng tốn thêm khoảng 10 MB và nền thanh tác vụ ở chỗ đó sáng hơn hẳn phần còn lại. Sửa ba dòng trong `plugins/systray/systray.c` của `xfce4-panel` thì biểu tượng hiện đúng, nền cũng đúng (đã thử trên máy), nhưng phải có bản `xfce4-panel` riêng trên PPA. Xem lại: chạy một chương trình có `Gtk.StatusIcon` trên CaramOS Xfce.

### Còn phải làm lại khi phát hành

- Cài gói từ PPA thật thay cho kho thử trong phòng máy.
- `xfce4-docklike-plugin` 0.4.2-0caramos3 phải lên PPA cùng bản này, nếu không F2 chỉ hết ở menu Start.
- `mintupgrade` tới Mint 27: từ 1.7.0.2 apt không cài được công cụ này, và trên máy đã có sẵn thì lệnh chỉ hiện lời nhắn vì sao không nên dùng, không chạy tới bước kiểm kho (TC-ID-04 của [qa.md](../qa.md)). Xem lại: gõ `mintupgrade` trên máy cài từ ISO 1.7.0 rồi lên 1.7.0.2, phải thấy lời nhắn đó. Đường nâng cấp lên Mint 27 thuộc CaramOS 2.0.

## Lần chạy thứ hai, 24/12/2026: máy không chuyển được và lần chuyển bị chặn

Bốn ca cuối của giai đoạn 3: gói mở trên hệ chưa hỗ trợ (TC-CONV-04), rút mạng lúc đang tải (TC-CONV-09), chạy thử không đạt (TC-CONV-19), tài khoản có vấn đề (TC-CONV-21).

### Chạy bằng gì

- Nhánh gộp tại `246a4472`, bản dựng thử `1.7.0~test81`; sau khi sửa F5 thì dựng lại thành `~test82` từ `beabd57f`. Lượt MATE đầu tiên và một lượt TC-CONV-19 bỏ dở (đã chạy lại từ đầu) dùng `~test81`, mọi lượt khác dùng `~test82`. Gói lấy từ kho có ký đặt trong phòng máy.
- TC-CONV-04: phiên chạy thử, không cài. ISO tải từ máy chủ chính thức của Mint, `sha256sum.txt` có chữ ký đúng của Linux Mint ISO Signing Key, và tệp ISO khớp mã.
- Ba ca còn lại: một máy ảo Linux Mint 22.3 Xfce có hai tài khoản `caram` (quản trị viên) và `ban2`, mỗi trường hợp bắt đầu lại từ cùng một bản lưu. Ổ đĩa phòng máy không đủ chỗ cho thêm một máy Cinnamon. Trên Cinnamon đã có lượt trước cho TC-CONV-19 (ba trường hợp đầu) và TC-CONV-21, trong [phase-3-task12a.md](phase-3-task12a.md).
- So máy trước và sau bằng `qa_golden.py`.

### Kết quả

| Ca | Làm gì | Kết quả |
|---|---|---|
| CONV-04, Mint 22.3 MATE | Mở gói bằng trình cài gói của máy, một lần giao diện tiếng Anh, một lần tiếng Việt | **Đạt sau khi sửa F5.** "Máy này chạy Linux Mint bản MATE, còn CaramOS chỉ có bản Cinnamon và Xfce. Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới." |
| CONV-04, LMDE 7 | Như trên | **Đạt.** "Máy này chạy LMDE, bản Linux Mint dựa trên Debian, nên không chuyển thẳng sang CaramOS được. …" |
| CONV-04, Mint 21.3 | Như trên, trình cài gói là gdebi | **Đạt.** "Máy này đang chạy Linux Mint cũ hơn bản 22. Bạn dùng công cụ nâng cấp của Mint để lên bản 22, rồi mở lại gói này." |
| CONV-04, Mint 27 | Như trên | **Đạt.** "Máy này đang chạy Linux Mint 27. CaramOS 2.0 sẽ hỗ trợ bản này, còn CaramOS 1.7 chỉ chuyển được máy Mint 22." |
| CONV-19, gói cài lỗi | `caramos-branding` có script cài đặt bị lỗi | **Đạt.** "Chạy thử chưa ổn, máy vẫn là Linux Mint như cũ. Phần mềm caramos-branding cài không xong. Xử lý xong, bạn bấm Kiểm tra lại." |
| CONV-19, tài khoản không chuyển được | `~/.config/xfce4` của `ban2` là liên kết tới `/srv/ban2/xfce4` | **Đạt.** Báo ngay ở trang đầu, chưa có nút "Bắt đầu": "ban2: /home/ban2/.config/xfce4 là liên kết trỏ ra ngoài thư mục riêng của tài khoản. Bạn chép phần đó vào hẳn trong thư mục riêng, thay cho liên kết, rồi bấm Kiểm tra lại." |
| CONV-19, gói ghi vào tài liệu | Một gói ghi thêm tệp vào `~/Documents` | **Đạt.** Nêu đúng đường dẫn và tên của cả hai tài khoản. Trong thư mục thật không có tệp nào như vậy |
| CONV-19, gói xóa tệp chung | Một gói xóa `/srv/family/anh-cuoi.jpg` | **Đạt.** "Việc chuyển sẽ làm mất hoặc đổi /srv/family/anh-cuoi.jpg, một file không thuộc phần mềm nào." Ảnh còn nguyên |
| CONV-21, tệp bị khóa | `sudo chattr +i` trên `~/.config/dconf/user` của `ban2` | **Đạt.** Nêu tên `ban2`, đường dẫn, lệnh `sudo chattr -i -a …` và nút "Chép"; không có "Bắt đầu". Mở khóa, bấm "Kiểm tra lại" thì "Bắt đầu" hiện ra |
| CONV-21, thư mục riêng mã hóa | `maho` mã hóa cả thư mục riêng, `rieng` chỉ mã hóa `~/Private`; cả hai đã đăng xuất | **Đạt.** `maho` được nêu tên trong mục "Bạn nên biết" và không chặn việc chuyển. Chuyển xong, từng người gõ mật khẩu ở màn hình đăng nhập: thư mục mở ra, tài khoản được chuyển, lá thư của `maho` còn nguyên |
| CONV-21, ổ gần đầy | `/home` nằm trên ổ riêng, chỉ còn 596 KB | **Đạt.** "caram: ổ chứa thư mục riêng không còn đủ chỗ để cất cài đặt cũ. Bạn dọn bớt rồi bấm Kiểm tra lại." Dọn xong, bấm "Kiểm tra lại" thì "Bắt đầu" hiện ra. Dừng ở đó, không chuyển tiếp |
| CONV-09 | Cho mạng chậm lại, bấm "Bắt đầu", rút mạng khi đã tải 17 MB, cắm lại, bấm "Thử lại" | **Đạt.** 31 giây sau khi rút: "Chưa tải đủ, máy vẫn là Linux Mint như cũ. Phần đã tải được giữ lại." Bấm "Thử lại": 10 giây sau tải xong phần còn lại, chạy thử rồi chuyển xong |

### Máy có bị đổi gì không

- **TC-CONV-04:** 11156 mục trên MATE, 9584 trên LMDE, 11802 trên Mint 21.3, 10457 trên Mint 27, giống hệt nhau trước và sau. Hai dòng về khởi động không đọc được trong phiên chạy thử, cả trước lẫn sau. Không có kho mới, khóa mới, gói mới hay thư mục nào của CaramOS.
- **TC-CONV-19 và lần rút mạng:** chỉ có thêm tệp của chính gói `caramos-convert`. CUPS tự ghi lại `subscriptions.conf` của nó sau mỗi lần khởi động. Không có `/var/lib/caramos`.
- **TC-CONV-21, lúc đang xem các tài khoản:** so nội dung, quyền và thời gian của từng tệp trong các thư mục riêng, ở lượt có `maho` và lượt ổ gần đầy. Chỉ khác nhật ký của phiên đang mở, gói vừa tải và tệp của công cụ thử. Lượt có tệp bị khóa thì không so kiểu này.
- **Sửa xong rồi chuyển:** cả bốn trường hợp của TC-CONV-19 đều chạy thử lại từ đầu (38 tới 67 giây) và chuyển xong. Hai lần chuyển ở TC-CONV-09 và TC-CONV-21 cũng vậy. Sau mỗi lần, `dpkg --audit` và `apt-get check` sạch, `caramos-convert` đã tự gỡ, tài liệu không đổi. `caram` được chuyển ở lần đăng nhập đầu, mất 0,8 tới 1,2 giây.

### Lỗi tìm thấy

- **F5 (vừa, đã sửa).** Trên Linux Mint MATE, thông báo từ chối biến mất trước khi kịp đọc. Còn lại chỉ có cửa sổ của trình cài gói ghi "Hoạt động gói thất bại", nên người dùng không biết vì sao. MATE đóng mọi thông báo sau 7 giây, kể cả loại quan trọng, trừ khi thông báo ghi rõ là không có hạn. Đã sửa trong `caramos-convert` (`--expire-time=0`), có test. Với bản đã sửa, thông báo vẫn còn trên màn hình hơn một phút sau. Xem lại: mở gói trên phiên chạy thử của Linux Mint 22.3 MATE rồi đợi 10 giây.

### Còn phải biết

- Lượt này không có máy Cinnamon cho TC-CONV-09, 19 và 21. Gói xóa tệp trong `/srv/family` mới thấy trên Xfce.
- `maho` và `rieng` chưa từng đăng nhập trên Mint, nên không có cài đặt cũ để cất. Chưa thử một tài khoản mã hóa đã dùng lâu.
