# Kết quả QA giai đoạn 3 (GĐ3): chuyển máy Linux Mint sang CaramOS

Ghi lại các lần chạy test của GĐ3 theo [qa.md](../qa.md), trên máy ảo Linux Mint cài từ ISO gốc. Cách dựng máy: [tools/qa/convert/README.md](../../../tools/qa/convert/README.md).

## Lần chạy 23/12/2026 (Task 11)

### Chạy bằng gì

- Bản dựng thử `1.7.0~test11` tới `~test29` của `caramos-desktop` và `caramos-ota`, dựng từ một nhánh gộp cục bộ: nhánh `caramos-1.7-packages` cùng các nhánh đang mở của GĐ3 lúc đó. Bản cuối, `~test29`, có nhánh chung tới `22ec55b8` và mọi chỗ sửa kể bên dưới, trừ W13 và W17: hai lỗi này được sửa sau review, chưa chạy lại trên máy.
- Kho apt có ký, đặt ngay trong phòng máy, đóng vai PPA thử. Chìa ký tạo tại chỗ, chỉ dùng cho lần chạy này. `caramos-convert` không phải sửa gì: nó đọc thêm nguồn trong `/etc/caramos-convert.d/`. PPA chính vẫn được đọc bên cạnh.
- Máy ảo 4 GB RAM, 2 CPU. `seed-person.sh` cho mỗi máy một người dùng đã chỉnh giao diện, có app, PPA, Flatpak và tài liệu riêng.
- Giờ dưới đây là giờ trong máy ảo. Máy chủ lúc đó còn chạy nhiều việc khác, nên số phút là số của một máy chậm.

### Kết quả

| Lần | Máy | Kết quả |
|---|---|---|
| 1 | 22.3 Cinnamon | **Đạt.** Tải 72 MB, cần trống 310 MB, 2 phút 3 giây từ "Bắt đầu" tới "Máy đã là CaramOS". Với ổ đĩa bị hãm còn 250 lệnh/giây, riêng phần cài CaramOS mất 3 phút 40 giây và vẫn xong. Chạy lại lần cuối với `~test29` và bốn tài khoản: đạt, 1 phút 6 giây. |
| 2 | 22.3 Xfce, hai tài khoản | **Đạt.** 2 phút 5 giây. Mỗi tài khoản được chuyển ở lần đăng nhập đầu tiên sau khi khởi động lại, mất chưa tới 1 giây. |
| 3 | Nguồn Lotus người dùng tự thêm | **Đạt.** Tệp `.list` tên khác: được cất vào `/var/lib/caramos/before-caramos/apt`, máy chỉ còn một nguồn Lotus. Dòng nằm trong `sources.list`: cửa sổ chỉ đúng số dòng và cách sửa; sửa xong bấm "Kiểm tra lại" là đi tiếp. |
| 4 | 22.0 Cinnamon, hai lần | **Đạt.** gdebi mở gói. Tải 650 MB, cần trống 800 MB, 10 phút 30 giây. Lần hai có `tlp` và bản sao Timeshift (12 GB, 5 phút): 11 phút 40 giây. `tlp` ở lại, `power-profiles-daemon` không cài, nhật ký ghi rõ lý do. |
| 4 | 22.1 Xfce | **Đạt.** Captain mở gói. Tải 470 MB, cần trống 570 MB, 6 phút 13 giây. |
| 4 | 22.2 Cinnamon | **Đạt.** Captain mở gói. Tải 500 MB, cần trống 480 MB, 5 phút 55 giây. Bản nâng cấp của Mint gỡ `caribou`, cửa sổ có nói trước. |
| 5 | 22.3 Xfce: khách, xrdp, tài khoản chưa đăng nhập lần nào | **Đạt một phần.** Phiên khách và tài khoản mới đều vào CaramOS. Đăng nhập bằng xrdp thì tài khoản chưa được chuyển (W15), lần đăng nhập tại máy sau đó thì được. |
| 6 | Đường lùi 1, chỉ giao diện | **Đạt** trên cả hai bản. `qa_golden.py` so trước và sau: không mất giá trị nào của người dùng. |
| 6 | Đường lùi 2, Timeshift | **Đạt** từ màn hình chữ trên 22.0: về đúng Linux Mint 22, làm "Phần cuối" thì giao diện cũ trở lại. |
| 6 | Đường lùi 3, gỡ gói | **Đạt** trên 22.3 Cinnamon và trên máy từ 22.1 Xfce. `apt update` sạch, máy là Linux Mint 22.3 và vẫn nhận bản cập nhật. |
| 7 | Thư mục nhà mã hóa (ecryptfs), hai tài khoản cùng đăng nhập | **Đạt.** Tài khoản mã hóa đăng xuất giữa lúc cài; lần đăng nhập sau mở được thư mục, được chuyển, bản cất nằm trong thư mục mã hóa. |
| 8 | Bộ gõ: Bamboo (IBus), Unikey (Fcitx 5) | **Đạt một phần.** Trước khi chuyển, cả hai gõ "Tiếng Việt" trong chương trình GTK, Qt, Chrome và terminal. Trước khi khởi động lại vẫn gõ bằng bộ gõ cũ, sau đó gõ bằng Lotus. Lấy lại giao diện Mint thì Bamboo trở lại. Chưa xem hai đường về còn lại: tài khoản Unikey, và tài khoản trước đó không có bộ gõ nào ([3 T11b](#làm-tiếp-trong-3-t11b)). |

Nhân Linux của máy từ 22.0, 22.1 và 22.2 giữ nguyên; `dpkg` và `apt` sạch ở mọi máy. Số phút và dung lượng không nằm sẵn trong câu chữ của cửa sổ (cửa sổ hỏi `apt`), nên không có câu nào phải sửa.

Các trường hợp nhỏ cũng đạt: "Để sau" không đổi gì trên máy; mở gói trên máy đã là CaramOS thì bị từ chối, có nói lý do; `systemctl stop` giữa lúc cài thì dpkg vẫn làm xong, lần khởi động sau hoàn tất nốt trong 34 giây; đang cài thì tắt máy và ngủ bị giữ lại; đăng nhập lại giữa lúc cài thì cửa sổ kết quả tự mở.

### So với máy cài từ ISO

Máy 22.3 Cinnamon đã chuyển được so với một máy cài từ ISO 1.7, cùng bản gói. Có 1105 khác biệt; mỗi loại có một dòng lý do trong [golden-allow.txt](../../../tools/qa/convert/golden-allow.txt), không còn khác biệt nào chưa giải thích được. Mới so Cinnamon, chưa so Xfce.

Khác biệt lớn nhất mà người dùng nhìn thấy: tài khoản vừa chuyển mở ra với giao diện sáng mặc định của gói và không được hỏi "Chọn giao diện quen thuộc". Tài khoản đầu tiên của máy cài từ ISO thì có nền tối, có lịch âm và được hỏi. Đã quyết ngày 23/12: tài khoản vừa chuyển cũng được hỏi và bắt đầu giống như vậy, phần này làm trong [3 T11b](#làm-tiếp-trong-3-t11b).

Cho tới lúc đó, 28 dòng cho phép khác biệt này nằm riêng một mục ở cuối tệp. `qa_golden.py` cho qua theo tên khóa, không xét giá trị, nên các dòng ấy cũng che mất W4 nếu lỗi này quay lại. Vì vậy phải so riêng các khóa đó với một tài khoản trên máy cài từ ISO được tạo khi không có tệp đánh dấu `~/.config/caramos/look/first-run`. Lần chạy này chưa so như thế.

### Lỗi đã sửa trong PR này

| Số | Mức | Lỗi | Kiểm lại trên máy |
|---|---|---|---|
| W2 | Nghiêm trọng | "Khởi động lại" bấm không có tác dụng: cửa sổ chạy ngoài phiên của người dùng nên máy đòi mật khẩu ở nơi không ai gõ được | Rồi |
| W11 | Nặng | Tài khoản vừa chuyển có thể mở lên với Lotus đang tắt, tùy tệp khởi động nào của Fcitx được đọc trước | Rồi |
| W9 | Nặng | Đăng nhập lại trước khi khởi động máy: tài khoản dùng Bamboo không gõ được tiếng Việt | Rồi |
| W10 | Nặng | Bản sao Timeshift không bao giờ được tạo trên Mint 22: Timeshift 24.06 không nhận `--tags O` | Rồi |
| W16 | Nặng | Trên Xfce, nút "Bắt đầu" rơi ra ngoài mép dưới màn hình 1280x800 | Rồi, cả hai bản |
| W5 | Vừa | Lý do từ chối chỉ hiện 5 giây. Nay thông báo ở lại tới khi được đóng; mở gói lại lần nữa thì có thêm một thông báo nữa | Rồi, trên Cinnamon. Chưa xem trên Xfce |
| W4 | Vừa | Thanh tác vụ người dùng để ở trên thì vẫn ở trên sau khi chuyển | Rồi |
| W8 | Vừa | Màn chào của Linux Mint hiện trên máy đã là CaramOS | Rồi. Nếu đăng nhập lại khi máy chưa khởi động lại thì nó vẫn hiện, vì lúc đó tài khoản chưa được chuyển |
| W1 | Vừa | Màn chào, kiểm tra driver và thông báo hiệu ứng của CaramOS hiện ra trước khi khởi động lại | Rồi |
| W13 | Vừa | Trên Cinnamon, sau khi lên Mint 22.3, Trình quản lý cập nhật của Mint tự mở và che trang "Máy đã là CaramOS" cùng nút "Khởi động lại". Gặp ở 22.0 (một lần) và 22.2, không gặp ở 22.1 Xfce. Nay trang kết quả lên trước mặt, đúng một lần | Chưa, chạy lại trong 3 T11b |
| W17 | Vừa | Người gõ Unikey bằng Fcitx 5 lấy lại giao diện Mint rồi thì mỗi lần đăng nhập, cấu hình Lotus của CaramOS lại được chép vào tài khoản. Lỗi do chỗ sửa W11 gây ra, tìm thấy lúc review | Chưa, chạy lại trong 3 T11b |
| W3 | Nhỏ | Câu hỏi nằm sau cửa sổ cài đặt trên Cinnamon | Rồi |

`drive.py` cũng được sửa: chờ khi đang cài, và thêm Unikey vào đúng nhóm.

### Lỗi còn để lại

| Số | Mức | Lỗi | Cách làm lại |
|---|---|---|---|
| W14 | Nhỏ | Máy đã có Fcitx 5 của Ubuntu thì giữ bản đó tới lần `caramos-ota` tự kiểm tra gói, thường trong vòng một ngày. Trong lúc ấy gõ vẫn được, nhưng khay hiện bàn phím xám thay cho chữ V, và đổi giao diện có thể làm màn hình đứng tới 25 giây | `apt install fcitx5` trên Mint 22.3, chuyển, xem `dpkg -l fcitx5` |
| W7 | Nhỏ | Trên Xfce, thanh tác vụ có một biểu tượng trống cho tới khi App Center về trong lần kiểm tra hằng ngày | Chuyển 22.3 Xfce, xem ngay sau lần đăng nhập đầu |
| W6 | Nhỏ | Sau lần tự khởi động lại của bước hoàn tất, menu GRUB dừng 30 giây | Ngắt điện máy giữa lúc cài |
| W12 | Nhỏ | Phím Tab không điền được tên tệp `CACH-QUAY-LAI.txt` vì thư mục chỉ cho đi qua | Gõ `less /var/lib/caramos/before-caramos/C` rồi bấm Tab |
| W18 | Nhỏ | Mở "Chào mừng" từ menu trước khi khởi động lại thì không có gì hiện ra, cũng không có lời giải thích. Khởi động lại là hết | Chuyển máy, chọn "Để lát nữa", đăng nhập lại rồi mở từ menu |

### Làm tiếp trong 3 T11b

Đã quyết ngày 23/12, làm ngay sau khi PR này được gộp:

- Tài khoản vừa chuyển được hỏi "Chọn giao diện quen thuộc" và bắt đầu giống tài khoản đầu tiên của máy cài từ ISO.
- W15 (mức vừa): đăng nhập từ xa bằng xrdp cũng chuyển tài khoản. Hiện giờ phiên xrdp không nói tên desktop nên `97caramos-user-steps` bỏ qua; máy CaramOS nào cũng vậy, không riêng máy đã chuyển. Không mất gì: lần đăng nhập tại máy sau đó vẫn chuyển. Cách làm lại: cài `xrdp xorgxrdp` trên 22.3 Xfce đã chuyển, đăng nhập từ xa bằng tài khoản chưa đăng nhập lại.

Cần chạy trên máy ảo trong cùng việc đó:

- Tài khoản gõ Unikey bằng Fcitx 5 chạy `caramos-restore-mint-look`, đăng nhập lại hai lần: vẫn gõ bằng Unikey, và trong `~/.config` không có gì mới của Lotus (W17).
- Tài khoản trước đó không có bộ gõ nào, sau khi lấy lại giao diện Mint: vẫn gõ được bằng Lotus.
- W13 trên 22.2 Cinnamon: nút "Khởi động lại" có còn bị che không. Chưa rõ Trình quản lý cập nhật mở trước hay sau trang kết quả; nếu nó mở sau thì chỗ sửa hiện nay chưa đủ. Ghi lại giờ mở và tiến trình cha của `mintUpdate.py`.

### Còn phải chạy lại lúc phát hành

- Cài từ PPA thử rồi PPA chính, với chìa thật: kho trong phòng máy chỉ đóng vai chúng.
- Tải gói `.deb` từ trang web thật bằng Firefox.
- App Center về trong lần kiểm tra OTA đầu tiên, và biểu tượng trống của W7 mất đi.
- Số phiên bản: bản thử vẫn ghi 1.6.0, bản thật phải ghi 1.7.0 ở `os-release`, màn đăng nhập và GRUB.
- Một lần cập nhật OTA thật trên máy đã chuyển.
- So lại với ISO phát hành, thêm bản Xfce. Mục "Comes with 3 T11b" của `golden-allow.txt` đã bỏ trong 3 T11b, xem phần dưới.

### Chưa chạy

- Tài khoản gõ tiếng Trung hay tiếng Nhật, tài khoản không phải quản trị bấm "Khởi động lại", và Mint từng cài `caramos-ota` 1.x rồi gỡ.
- Cùng một tài khoản đăng nhập hai lần một lúc (lần 7 thử hai tài khoản khác nhau).
- Khôi phục Timeshift từ cửa sổ trên desktop: chỉ thử từ màn hình chữ.
- 22.0 Xfce, 22.1 Cinnamon và 22.2 Xfce.
- Card đồ họa thật, Wi-Fi và máy in: máy ảo không có.

## Lần chạy 23 và 24/12/2026 (Task 11b)

### Chạy bằng gì

- Bản dựng thử `1.7.0~test41` tới `~test45`, dựng từ một nhánh gộp cục bộ: nhánh của PR này, `caramos-1.7-packages` mới nhất (đã có #469 và #464), cộng #473 (lúc đó còn mở, nay đã gộp). Không có #473 thì không máy Mint nào chuyển được (F1 bên dưới).
- Kho apt có ký trong phòng máy, đóng vai PPA thử như ở Task 11. Máy ảo 4 GB RAM, 2 CPU.
- Máy cài từ ISO 1.7 chưa dựng lại được (đĩa gốc đang bị việc khác giữ), nên so với ảnh 25 và bản chụp `170c-iso23` của Task 11.

### Kết quả

| Máy | Việc | Kết quả |
|---|---|---|
| 22.3 Xfce | Chuyển, đăng nhập lần đầu | **Đạt.** Nền tối, lịch âm trên thanh tác vụ, màn chào của CaramOS, bước "Giao diện" hỏi "Chọn giao diện quen thuộc". Giống tài khoản đầu tiên của máy cài từ ISO, chỉ thiếu bước "Ứng dụng": App Center về trong lần kiểm tra hằng ngày (W7). |
| 22.3 Xfce | Đăng nhập lần hai | **Đạt.** Không hỏi lại, giao diện giữ nguyên. |
| 22.3 Xfce | Đăng nhập lần đầu bằng xrdp | **Đạt**, sau một lần hỏng vì máy chủ quá tải (F2). Phiên xrdp có `DESKTOP_SESSION=xfce`, tài khoản được chuyển, có thanh tác vụ của CaramOS, được hỏi giao diện ngay trong cửa sổ RDP. Tài khoản tạo sau khi chuyển, đăng nhập lần đầu bằng xrdp, cũng có giao diện tối và màn chào như máy cài từ ISO. W15 đã sửa. |
| 22.3 Xfce | Lấy lại giao diện Mint | **Đạt.** Giao diện Mint, không hỏi, cả ở lần đăng nhập sau. Tài khoản trước đó không có bộ gõ vẫn gõ "Tiếng Việt" bằng Lotus. |
| 22.3 Cinnamon, có tài khoản Bamboo và Unikey | Chuyển, đăng nhập lần đầu | **Đạt.** Được hỏi, nền tối, lịch âm. Những gì của người dùng mà việc chuyển vẫn giữ (Firefox mở PDF, mục tự chạy riêng) vẫn còn. |
| 22.3 Cinnamon | Unikey sau khi lấy lại giao diện Mint (W17) | **Đạt.** Gõ "Tiếng Việt" bằng Unikey ở hai lần đăng nhập liền, `~/.config` không có gì mới của Lotus. W17 đã sửa, nay xem trên máy. |
| 22.2 Cinnamon | Chuyển | **Đạt sau khi sửa F3.** Hai lần chạy thử trước bị từ chối. Chuyển xong được hỏi giao diện. 28 khóa của giao diện bằng đúng máy cài từ ISO, nên mục "Comes with 3 T11b" của `golden-allow.txt` được bỏ. |
| 22.2 Cinnamon | W13 | **Đã rõ nguyên nhân.** Xem bên dưới. |

### W13: vì sao Trình quản lý cập nhật che trang kết quả

Không phải do gói `mintupdate` mới tự mở lại như Task 11 đoán. Không có tiến trình mới nào; cửa sổ là của `mintUpdate` chạy từ lúc đăng nhập (23:09:38, cha là systemd). Trên máy chưa bao giờ đi hết trang chào của Trình quản lý cập nhật (`show-welcome-page` vẫn là `true`), chương trình tự cấm cập nhật. Lần làm mới tự động đầu tiên đến sau `refresh-minutes` (10 phút), thấy đang bị cấm thì gọi `show_window()`. Lần này cửa sổ hiện lúc 23:19:42, đúng 10 phút sau khi đăng nhập, giữa lúc đang chạy thử trên bản sao, chưa đụng gì tới máy.

Vì vậy `present()` một lần chỉ đủ khi trang kết quả đến sau mốc 10 phút đó (lần này kết quả đến lúc 23:54 và nằm trên, ảnh 13). Nếu chuyển xong trước mốc đó, thường gặp với 22.3 vì chỉ mất 2 phút, thì Trình quản lý cập nhật vẫn hiện ra sau và che nút "Khởi động lại", như ảnh 32 của Task 11. Trang báo chạy thử chưa ổn thì không bao giờ được đưa lên trước: lần này nó đến lúc 23:22, sau cửa sổ của Mint, mà vẫn nằm dưới (ảnh 15). Lỗi này không sửa ở đây, xem mục "Cần anh quyết" trong PR.

### Lỗi tìm thấy

| Số | Mức | Lỗi | Tình trạng |
|---|---|---|---|
| F3 | Nghiêm trọng | Chạy thử từ chối mọi máy Mint 22.0 tới 22.2: Mint nâng lên 22.3 thì xóa bộ nhớ đệm Python của Warpinator trong `/usr/libexec` và viết lại `ubuntu-text.plymouth`, mà không gói nào ghi tên hai loại tệp này | Đã sửa trong PR này, có test. Xem trên 22.2 Cinnamon: lần chạy thử thứ ba qua |
| F1 | Nghiêm trọng | Khi đã có cả #469 và #464: chạy thử từ chối mọi tài khoản chưa tắt hẳn màn chào của Mint, vì `convert.places()` không ghi `~/.linuxmint/mintwelcome/norun.flag`. Ba test `PlacesTests` của nhánh chung đỏ vì lỗi này | Đã sửa trong #473, nay đã gộp. Dấu `first-run` của PR này cũng có trong `places()` |
| F2 | Vừa | Máy quá tải: `timeout 60` dừng `user-steps` sau khi đã đóng dấu nhưng trước khi ghi dấu `first-run`. Tài khoản đó không được hỏi giao diện, và còn sót một tệp `.first-run.caramos-new-N` | Chưa sửa. Gặp một lần, lúc máy chủ chậm tới mức mỗi dòng log cách nhau 4 giây |

Thấy thêm, không phải lỗi của gói: tài khoản do `seed-person.sh` tạo ngoài phiên có `user-dirs.locale` là C, nên mỗi lần đăng nhập Mint hỏi đổi tên thư mục sang tiếng Việt. Trên Cinnamon, màn chào mở thẳng vào bước "Giao diện" vì Driver Check đã kiểm tra lần đầu trước đó. Trên 22.2, 14 khóa trợ năng và `input-sources` có giá trị bằng mặc định do Cinnamon của Mint 22.2 ghi ra, người dùng không thấy khác gì.

### Còn phải chạy lại lúc phát hành

- So với ISO phát hành, cả bản Xfce, khi đĩa gốc `caramos17c/x` được thả ra.
- Chuyển một máy 22.0 và 22.1 sau khi sửa F3.
- Kho apt thật (PPA thử, PPA chính) với chìa thật.

## Lần chạy 24/12/2026: Mint 22.0 và 22.1 (Task 13m, TC-CONV-03)

### Chạy bằng gì

- Bản dựng thử `1.7.0~test61` từ `d737ae6f8` và `~test62` từ `504a9733b`, là nhánh gộp đi vào bản phát hành. `caramos-convert` dựng từ cùng hai commit đó. `caramos-artwork` 0.1, `caramos-gtk-trim` và `xfce4-caramos-plugin` 2.21.0 lấy lại từ Task 11.
- Kho apt có ký trong phòng máy, đóng vai PPA thử. Máy ảo 4 GB RAM, 2 CPU, máy chủ chạy nhiều việc khác cùng lúc.
- `seed-person.sh` cho mỗi máy một người dùng đã chỉnh giao diện, có app, PPA, Flatpak và tài liệu riêng, thêm một tài khoản chưa đăng nhập lần nào.

### Kết quả

Cả bốn lần, chạy thử đều qua ngay lần đầu và không có lỗi nào phải sửa.

| Máy | Bản | Kết quả | Tải / cần trống | Tải về | Chạy thử | Lên 22.3 | Cài CaramOS | Cả quá trình |
|---|---|---|---|---|---|---|---|---|
| 22.0 Cinnamon, như lúc vừa cài | `~test61` | **Đạt** | 650 MB / 2,4 GB | 1 phút 8 giây | 3 phút 30 giây | 2 phút 28 giây | 1 phút 1 giây | 8 phút 14 giây |
| 22.0 Cinnamon, đã cập nhật hết | `~test61` | **Đạt** | 400 MB / 1,7 GB | 39 giây | 3 phút 53 giây | 2 phút 21 giây | 1 phút 9 giây | 8 phút 9 giây |
| 22.1 Xfce, như lúc vừa cài | `~test61` | **Đạt** | 470 MB / 2,0 GB | 1 phút 8 giây | 3 phút 43 giây | 1 phút 35 giây | 1 phút 42 giây | 8 phút 13 giây |
| 22.0 Cinnamon, như lúc vừa cài | `~test62` | **Đạt** | 650 MB / 2,4 GB | 1 phút 8 giây | 5 phút 28 giây | 5 phút 24 giây | 1 phút 23 giây | 13 phút 28 giây, máy chủ quá tải |

"Cả quá trình" tính từ lúc bấm "Bắt đầu" tới "Máy đã là CaramOS".

- Trước khi bấm "Bắt đầu", cửa sổ nói máy sẽ lên Linux Mint 22.3 trước, kèm dung lượng tải. Trên 22.0, cửa sổ còn nêu tên những gói mà bản nâng cấp của Mint gỡ: `apturl`, `apturl-common`, `caribou`, `gdebi`, `gdebi-core`, `libcscreensaver0`, `synaptic`. Trên 22.1 Xfce không gỡ gói nào.
- Sau khi chuyển: kho Mint là `zena`, Cinnamon 6.6.9 trên máy Cinnamon, `dpkg --audit` rỗng, `apt-get check` không báo lỗi, `dist-upgrade` không gỡ gói nào, các gói `mint-meta-*`, LibreOffice, Thunderbird, git từ PPA riêng và Flatseal vẫn còn, tài liệu của hai tài khoản không đổi. `caramos-convert` đã bị gỡ hẳn.
- "Khởi động lại" có tác dụng ngay, không hỏi mật khẩu, cả bốn lần.
- Lần đăng nhập đầu của cả hai tài khoản: có giao diện CaramOS, được hỏi "Chọn giao diện quen thuộc", gõ được "Tiếng Việt" trong xed và terminal, có mạng và biểu tượng âm thanh. Người dùng chính đăng nhập lần hai thì không bị hỏi lại.
- W13: ở lần chạy đầu trên 22.0, trang "Máy đã là CaramOS" nằm trước cửa sổ của Trình quản lý cập nhật.

Thấy thêm, không phải lỗi của gói: trên 22.1 Xfce, bấm "Khởi động lại" bằng AT-SPI trong lúc màn hình đang khóa thì máy đòi mật khẩu, vì phiên lúc đó không hoạt động. Mở khóa rồi bấm lại, máy khởi động lại ngay.

### Chưa chạy

- 22.0 Xfce: phòng máy không có đĩa gốc lẫn ISO.
- 22.1 Cinnamon, 22.2 Xfce, và 22.1 đã cập nhật hết.
- 22.1 Xfce với `~test62`. Từ `d737ae6f8` tới `504a9733b`, phần chạy thử chỉ cho qua thêm hai loại tệp. Những chỗ đổi ở bước đăng nhập (`caramos_user_steps`, các tệp trong `Xsession.d`) mới xem trên 22.0 Cinnamon.
- So với máy cài từ ISO (`qa_golden.py`).
