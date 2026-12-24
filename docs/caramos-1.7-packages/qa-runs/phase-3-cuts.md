# Kết quả QA giai đoạn 3 (GĐ3): mất điện và đầy ổ đĩa giữa lúc chuyển máy

Ghi lại phần B của Task 12 trong [plan-phase-3.md](../plan-phase-3.md): rút điện giữa lúc chuyển (bước 2) và ổ đĩa đầy (bước 3), theo [qa.md](../qa.md) TC-CONV-09 và TC-CONV-20. Các lần chuyển không bị cắt nằm ở `phase-3.md` của Task 11.

## Lần chạy 23/12/2026

### Chạy bằng gì

- Hai máy ảo cài từ ISO gốc, 4 GB RAM, 2 CPU: QA-M223-C (22.3 Cinnamon) và QA-M221-X (22.1 Xfce), mỗi máy hai tài khoản đã chỉnh giao diện (`seed-person.sh`).
- Bản dựng thử từ một nhánh gộp cục bộ: `caramos-1.7-packages` cùng Task 11 (#469) và Task 14 (#464), lúc đó chưa merge. Lượt cuối (Z) dựng từ nhánh của PR này sau khi hai PR kia đã merge, cộng dòng chữa X2 của #473.
- Rút điện bằng `virsh destroy`. Máy được đưa về ngay sau lúc bắt đầu chuyển thật, chờ tới đúng chỗ cần cắt, dpkg bị giữ lại ở đó, rồi mới rút điện. Sau đó mỗi giây chụp màn hình một lần cho tới lúc vào tới desktop.

### Kết quả

| Chạy | Máy | Chuyện gì xảy ra, lúc nào | Sau đó |
| --- | --- | --- | --- |
| D | 22.3 Cinnamon | Rút điện khi đang tải | Vẫn là Linux Mint như cũ: so cả hệ thống (10.072 mục, 2 tài khoản) không khác gì. Mở lại thì chuyển tiếp được |
| C5 | 22.3 Cinnamon | Rút điện khi đang chạy thử trên bản sao | Vẫn là Linux Mint như cũ, so cả hệ thống không khác gì, không còn gì bị mount. Mở lại thì bản sao dở được dọn, bấm "Bắt đầu" là chuyển xong |
| E2 | 22.1 Xfce | Rút điện hai lần khi đang lên Mint 22.3 (`mint`), rút cáp mạng sau lần đầu | Tự làm nốt trong 7 phút, tự khởi động lại một lần, vào CaramOS |
| Z1 | 22.3 Cinnamon, bản dựng cuối | Rút điện hai lần: khi đang bung `caramos-artwork` và cửa sổ đang mở, rồi trong postinst của `caramos-settings-common` ở lần bật sau, lúc này đã rút cáp mạng | Làm nốt trong 16 giây, khởi động lại trong 8 giây, vào CaramOS 38 giây sau khi có điện |
| Z2 | 22.1 Xfce, bản dựng cuối | Như E2, lần rút thứ hai khi `mint` đang cài | Tự làm nốt trong 6 phút rưỡi, khởi động lại trong 6 giây, không gặp menu GRUB, vào CaramOS; gõ tiếng Việt được |
| C1 | 22.3 Cinnamon, đĩa 120 lần đọc ghi mỗi giây | Rút điện khi đang bung `caramos-artwork` | Tự làm nốt, tự khởi động lại một lần, vào CaramOS. Đĩa chậm nên 88 giây sau khi bật mới hiện câu báo |
| E1 | 22.1 Xfce | Rút điện hai lần: khi đang bung gói thứ 150, rồi trong một postinst ở lần bật sau, lúc này đã rút cáp mạng | Tự làm nốt, tự khởi động lại một lần, vào CaramOS |
| C2 | 22.3 Cinnamon, rút cáp mạng, tắt Plymouth | Rút điện trong postinst của `caramos-settings-cinnamon` | Làm nốt trong 9 giây, tự khởi động lại một lần, vào CaramOS |
| C4 | 22.3 Cinnamon, thêm gói thử `caramconv-late-unit` | Rút điện khi đang bung `caramos-settings-common`; postinst của gói thử chờ một unit không bao giờ chạy được | Máy không treo: sau 25 giây lệnh chờ bị ngắt, các gói khác vào đủ, tới lượt đăng nhập, có cửa sổ "Chưa chuyển xong" |
| C3 | 22.3 Cinnamon | Rút điện khi đang gỡ `caramos-convert` | Vào thẳng CaramOS. dpkg còn dở, xem mục "Rút điện lúc gỡ" |
| D2 | 22.3 Cinnamon | Rút cáp mạng khi đang tải | Lúc đầu cửa sổ đứng mãi (X9). Sau khi chữa: có câu báo, cắm cáp rồi bấm "Thử lại" là chuyển xong |
| L1 | 22.3 Cinnamon | Ổ đĩa còn 500 MB từ trước | Không cho bắt đầu: "Ổ chứa / chỉ còn trống 521 MB, mà cần ít nhất 1,2 GB." |
| F1 | 22.3 Cinnamon | Chương trình khác chiếm hết ổ đĩa khi đang chạy thử | Dừng trong 2 giây, vẫn là Linux Mint, có câu báo rõ. Dọn chỗ rồi bấm "Kiểm tra lại" là chuyển xong |
| F2 | 22.3 Cinnamon | Chương trình khác chiếm hết ổ đĩa khi đang cài | Dừng lại sau 27 giây, sổ ghi tiến độ còn nguyên, cửa sổ hiện "Chưa chuyển xong". Dọn chỗ rồi bấm "Thử lại" là chuyển xong. Nếu chỉ hết phần của người dùng (ext4 giữ 5 % cho root) thì việc cài vẫn chạy tới cùng |

Sau mỗi lần chuyển xong: `dpkg --audit` và `apt-get check` không báo gì, không unit nào hỏng, hai tài khoản được ghi là đã chuyển đúng một lần. Ở lần đăng nhập đầu, gõ `Tieengs Vieetj` ra "Tiếng Việt" trên cả Cinnamon và Xfce.

Hai câu trên màn hình khởi động hiện đủ dấu khi có Plymouth. Khi không có Plymouth thì không, xem X6.

Lần bật ngay sau khi rút điện có thể đứng 30 giây ở menu GRUB rồi tự chạy tiếp. Đó là cách Ubuntu xử lý một lần khởi động bị cắt ngang, không phải do việc chuyển máy.

### Rút điện lúc gỡ `caramos-convert`

Máy vào thẳng CaramOS và người dùng không thấy gì lạ. Nhưng `apt install` báo "dpkg bị ngắt giữa chừng" cho tới lần kiểm tra đầu tiên của `caramos-ota`: việc đầu tiên nó làm là `dpkg --configure -a`. Sau đó lần cài gói kế tiếp tự gỡ nốt `caramos-convert`. Làm tay bằng `sudo dpkg --configure -a` rồi `sudo apt purge caramos-convert` cũng sạch. Máy tự lành được nên không cần thêm mã cho trường hợp này.

### Lỗi tìm thấy

| Lỗi | Mức | Chữa |
| --- | --- | --- |
| X2. Sau khi gộp #469 và #464, lần chạy thử từ chối mọi máy: `norun.flag` của màn hình chào Mint không nằm trong danh sách chỗ được đổi | Chặn phát hành | Đã chữa ở #473 (`convert.py`, một dòng) |
| X4. Mint 22.1 bị chạy thử từ chối vì ba loại tệp do chương trình của Mint tự ghi: `__pycache__` trong `/usr/libexec`, `mimeapps.list`, `ubuntu-text.plymouth` | Chặn phát hành | Đã chữa ở PR này. Cần chạy thử thêm trên 22.0 và 22.2 |
| X9. Mất mạng khi đang tải thì cửa sổ đứng mãi ở "Đang tải phần mềm", không có "Thử lại". Lỗi của apt dài 239 KB, còn cửa sổ bỏ mọi tin quá 64 KB | Cao | Đã chữa ở PR này, đã thấy đúng trên máy: sau 31 giây hiện "Chưa tải đủ, máy vẫn là Linux Mint như cũ. Phần đã tải được giữ lại.", cắm cáp rồi bấm "Thử lại" là chuyển xong |
| X1. Màn hình 1280x800 trên Mint 22.1 Xfce: nút "Bắt đầu" nằm một nửa dưới mép màn hình | Cao | Đã chữa ở PR này. Cửa sổ có được đẩy lên, nhưng thiếu 47 px: GTK không tính thanh tiêu đề vào chiều cao cửa sổ. Phần chữ nay chỉ cao tới mức còn đủ chỗ cho thanh tiêu đề và hàng nút, dài hơn thì cuộn. Đã xem ở 1024x600, 1280x800, 1366x768, cả chữ to và tỉ lệ 2, với trình quản lý cửa sổ của Xfce và của Cinnamon (Muffin) trong container, và một lần trên máy ảo 22.1 Xfce 1280x800: hai nút hiện trọn |
| X3. Lần chạy thử đi qua cả bản sao của chính nó, tốn thêm hơn 2 phút | Vừa | Đã chữa ở PR này: 3 phút 24 giây còn 1 phút 22 giây |
| X6. Không có Plymouth thì câu báo trên màn hình khởi động mất chữ: "hoàn t♦t vi♦c cài đ♦t" | Vừa | Đã chữa ở PR này: đổi sang font console có đủ chữ Việt, đã thấy đúng trên máy |
| X7. Lần tự khởi động lại đứng 30 giây ở menu GRUB, vì CaramOS chỉ báo "khởi động tốt" khi đã vào desktop | Vừa | Đã chữa ở PR này: 43 giây còn 7 giây |
| X11. Đầy ổ đĩa khi đang cài: cửa sổ không nói là hết chỗ, chỉ mục "Chi tiết" mới có "No space left on device" | Vừa | Đã chữa ở PR này: "Ổ đĩa hết chỗ giữa chừng nên máy phải dừng lại. Bạn xóa bớt file không cần, đổ thùng rác, rồi bấm Thử lại." Cửa sổ nhắc lúc đăng nhập và lệnh trong terminal cũng nói vậy. Mới thử bằng test và ảnh chụp cửa sổ, chưa làm đầy ổ đĩa trên máy ảo lần nữa |
| X5. Câu "Xong. Máy sẽ tự tắt rồi bật lại một lần…" chỉ hiện khoảng 2 giây | Nhỏ | Đã chữa ở PR này: câu ở lại thêm 5 giây rồi máy mới khởi động lại. Chưa xem lại trên máy |
| X8. Khi chuyển chưa xong, màn hình chào của Mint che cửa sổ "Chưa chuyển xong" lúc đăng nhập | Nhỏ | Đã chữa ở PR này: cửa sổ nằm trên cùng trong 30 giây đầu. Sau đó, trên Xfce, cửa sổ đang nhận bàn phím có thể nằm đè lên. Đã thử trong container với một cửa sổ mở sau, chưa xem lại trên máy |
| X10. Trang báo thiếu chỗ vẫn ghi "Cần tải dưới 1 MB, cần trống dưới 1 MB" | Nhỏ | Đã chữa ở PR này: chưa tính được dung lượng thì không ghi câu đó |

### Còn phải chạy lại lúc phát hành

- Mất mạng và rút điện khi đang tải từ PPA thật, với đường truyền thật (ở đây là kho ký tạm trong phòng thử).
- Rút điện ở `mint` khi kho của Mint đã có bản mới hơn lúc thử.
- Một lượt trên máy thật có đĩa quay: thời gian tới câu báo đầu tiên, và font của console với card đồ họa thật.
- Làm đầy ổ đĩa khi đang cài (F2) và xem câu báo hết chỗ; xem câu "Xong. Máy sẽ tự tắt rồi bật lại một lần…" có đủ lâu để đọc không.
- Chạy thử không bị từ chối trên Mint 22.0, 22.1, 22.2, cả hai bản, với gói đã phát hành.
