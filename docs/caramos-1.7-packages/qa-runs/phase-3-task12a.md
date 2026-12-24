# Kết quả QA giai đoạn 3: máy bị từ chối, UEFI có Secure Boot, chạy thử trước khi chuyển (Task 12, phần A)

Ghi lại các lần chạy của Task 12 phần A theo [qa.md](../qa.md): gói `caramos-convert` phải từ chối những máy nó không chuyển được (TC-CONV-04), máy UEFI có Secure Boot và một hệ điều hành thứ hai vẫn khởi động đúng sau khi chuyển (TC-BOOT-04), và việc chạy thử trên một bản sao trước khi chuyển thật (TC-CONV-18 tới 21). Phần B (mất điện giữa chừng, ổ đầy) có bản ghi riêng. Cách dựng máy: [tools/qa/convert/README.md](../../../tools/qa/convert/README.md).

## Lần chạy 23 và 24/12/2026

### Chạy bằng gì

- Một nhánh gộp cục bộ, không đẩy lên: `caramos-1.7-packages` tại `c861c4db` cùng hai nhánh đang mở lúc đó, Task 14 (chạy thử trên bản sao, #464) và Task 11 (#469). Bản dựng thử `1.7.0~test31`.
- Lần chạy cuối dùng thẳng `caramos-1.7-packages` tại `e25c0f466`, lúc hai nhánh trên đã được gộp, bản dựng `1.7.0~test32`.
- Kho apt có ký đặt trong phòng máy, đóng vai PPA thử. Chìa ký tạo tại chỗ, không ra khỏi phòng máy.
- Máy ảo 4 GB RAM, 2 CPU. Máy chủ lúc đó chạy cùng lúc bảy máy ảo của các việc khác, nên số giây dưới đây là số của một máy chậm.
- Để thử từ chối, máy chạy phiên live của chính ISO Mint, không cài. Gói đọc `/etc/linuxmint/info` và trạng thái của dpkg, hai thứ này trong phiên live giống hệt máy đã cài; trình cài gói (Captain hay gdebi) và thông báo cũng là của chính ISO đó.

### Máy bị từ chối (TC-CONV-04)

Ở cả bốn máy, cửa sổ của trình cài gói chỉ nói chung chung "Package operation failed" và để "Details" đóng. Điều người dùng thật sự đọc được là thông báo của CaramOS ở góc màn hình, thông báo này ở lại tới khi bấm tắt. `qa_golden.py diff` trước và sau: không khác gì, dpkg không ghi gói vào, không có thư mục, log hay nguồn apt nào của gói.

| Máy | Mở gói bằng | Câu người dùng đọc được | Kết quả |
|---|---|---|---|
| Linux Mint 22.3 MATE | Captain 1.1.2 | "Máy này chạy Linux Mint bản MATE, còn CaramOS chỉ có bản Cinnamon và Xfce. Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới." | **Đạt** |
| LMDE 7 | Captain 1.0.7 | "Máy này chạy LMDE, bản Linux Mint dựa trên Debian, nên không chuyển thẳng sang CaramOS được. Bạn có thể tải file ISO ở caramos.vietnamlinuxfamily.net để cài mới." | **Đạt** |
| Linux Mint 21.3 Cinnamon | gdebi | "Máy này đang chạy Linux Mint cũ hơn bản 22. Bạn dùng công cụ nâng cấp của Mint để lên bản 22, rồi mở lại gói này." | **Đạt** |
| Linux Mint 27 Cinnamon | Captain 1.1.9 | "Máy này đang chạy Linux Mint 27. CaramOS 2.0 sẽ hỗ trợ bản này, còn CaramOS 1.7 chỉ chuyển được máy Mint 22." | **Đạt** |

Câu tiếng Anh hiện ngay bên dưới câu tiếng Việt trong cùng thông báo. Trên LMDE 7 và Mint 27, công cụ lái máy thử (`drive.py`) không bấm được nút "Install Package" của Captain, phải bấm qua AT-SPI bằng một script riêng của lần chạy; gói không có lỗi gì ở đây. Mint 27 là bản phát hành thật, tải từ mirror của Mint.

### UEFI có Secure Boot và hệ điều hành thứ hai (TC-BOOT-04): đạt một phần

Máy Mint 22.3 Cinnamon cài bằng UEFI, firmware OVMF có sẵn khóa của Microsoft, Secure Boot bật suốt cả lần chạy (`mokutil --sb-state`: enabled). Không có bản Windows để cài, nên hệ thứ hai là một bản thế chỗ: `\EFI\Microsoft\Boot\bootmgfw.efi` là bản shim có chữ ký của Mint, kèm một GRUB nhỏ in chữ "WINDOWS STAND-IN", một tệp `BCD` rỗng (os-prober cần cả hai tệp), và một mục NVRAM "Windows Boot Manager". Vì vậy kết quả chỉ là "đạt một phần".

- Sau khi chuyển và khởi động lại, menu GRUB dưới Secure Boot có "CaramOS … Cinnamon", mục nâng cao, "Windows Boot Manager (on /dev/vda1)" và "UEFI Firmware Settings", rồi vào desktop CaramOS.
- Cài lại `grub-efi-amd64-signed` và `shim-signed`: có thêm thư mục `/EFI/caramos` và mục NVRAM "CaramOS" đứng đầu; các mục "Ubuntu" và "Windows Boot Manager" vẫn còn.
- Chọn "Windows Boot Manager" một lần bằng `grub-reboot`: bản thế chỗ khởi động được dưới Secure Boot, lần sau lại vào CaramOS.
- Xóa mục NVRAM "CaramOS": máy vẫn khởi động qua mục "Ubuntu" cũ của Mint, vẫn là CaramOS.
- Xóa hết các mục, chỉ còn của firmware: máy khởi động từ đường dự phòng `\EFI\BOOT\BOOTX64.EFI`, shim tự ghi lại "CaramOS" (đứng đầu) và "Ubuntu".

Một điểm nhỏ: đường dự phòng ghi lại cả nhãn "Ubuntu" cho thư mục cũ của Mint vẫn nằm trên phân vùng EFI, nên menu của firmware có cả hai tên.

### Chạy thử trước khi chuyển (TC-CONV-18 tới 21)

| Test | Làm gì | Kết quả |
|---|---|---|
| CONV-18 | Chuyển một máy 22.3 Cinnamon bình thường | Trên nhánh gộp `~test31`: lần đầu **không đạt** vì lỗi F1 bên dưới (chạy thử 158 giây rồi báo "chưa ổn"). Tạo tay cờ chào mừng của Mint cho mọi tài khoản thì **đạt**: chạy thử 424 giây, bản sao chiếm nhiều nhất 730 MB, chạy thử báo 98 gói đổi và so golden sau khi chuyển cũng đúng 98 gói; chạy thử xong máy tự chuyển thật, không hỏi lại. Lần chạy cuối trên `~test32`, máy mới, không tạo cờ: **đạt**. Chạy thử 120 giây, nhiều nhất 792 MB, chuyển xong, khởi động lại vào CaramOS, tài khoản được chuyển ở lần đăng nhập đầu, không có unit nào lỗi, `dpkg --audit` sạch. |
| CONV-19 (1) | Một gói CaramOS có postinst lỗi | **Đạt.** "Chạy thử chưa ổn, máy vẫn là Linux Mint như cũ. / Phần mềm caramos-branding cài không xong. Xử lý xong, bạn bấm Kiểm tra lại." Máy không đổi gì ngoài tệp của chính gói. Sửa kho rồi bấm "Kiểm tra lại": chạy thử lại từ đầu và chuyển xong. |
| CONV-19 (2) | `~/.config/xfce4` của tài khoản thứ hai là liên kết trỏ ra ngoài | **Đạt**, và sớm hơn qa.md mong đợi: bị bắt ngay khi xem tài khoản, trước câu hỏi, chưa cần chạy thử. Cửa sổ nêu tên tài khoản, đường dẫn và cách sửa, không có nút "Bắt đầu". |
| CONV-19 (3) | Một gói CaramOS ghi vào `~/Documents` | **Đạt.** Chạy thử báo việc chuyển sẽ động vào `/home/caram/Documents/caramos-t12a.txt` và tệp tương ứng của ban2. Thư mục Documents thật không có tệp đó. |
| CONV-20 (a) | Tắt điện máy ảo giữa lúc chạy thử | **Đạt.** Máy vẫn là Linux Mint 22.3, không đổi gì ngoài tệp của gói và một tệp CUPS tự ghi lại mỗi lần khởi động. Bản sao dở dang (343 MB) nằm lại tới lần mở gói sau, lúc đó được dọn trước khi cửa sổ hỏi. |
| CONV-20 (b) | Bấm "Dừng lại" giữa lúc chạy thử | **Đạt.** "Máy vẫn là Linux Mint như cũ.", bản sao được dọn, so golden không khác. |
| CONV-20 (c) | Đóng cửa sổ giữa lúc chạy thử | **Đạt.** Việc chuyển chạy tiếp, xong thì cửa sổ tự mở lại với "Máy đã là CaramOS" và nút "Khởi động lại". |
| CONV-21 (a) | Ba tài khoản: một có `~/.config/dconf/user` bị khóa, một có thư mục riêng mã hóa (ecryptfs) đã đăng xuất, một bình thường | **Đạt.** Cửa sổ nêu tên ban2, đường dẫn tệp bị khóa, dòng lệnh `sudo chattr -i -a …` có nút "Chép", không có nút "Bắt đầu". Tài khoản mã hóa được nêu ở mục "Bạn nên biết" và không chặn. Lúc xem, không tệp nào trong các thư mục riêng đổi; log chỉ nêu đúng tệp bị khóa. Mở khóa, bấm "Kiểm tra lại" thì có "Bắt đầu"; chuyển xong, chủ tài khoản mã hóa đăng nhập bằng mật khẩu ở màn hình đăng nhập và vào thẳng giao diện CaramOS như các tài khoản khác. |
| CONV-21 (b) | Ổ chứa `/home` gần đầy | **Đạt.** `/home` được đặt trên một ổ riêng 368 MB rồi làm đầy, để phần kiểm ổ của cả máy không lấn vào. Còn 0,6 MB: "caram: ổ chứa thư mục riêng không còn đủ chỗ để cất cài đặt cũ. Bạn dọn bớt rồi bấm Kiểm tra lại.", không có "Bắt đầu". ban2 không bị nêu vì không có cài đặt cũ nào cần cất. Dọn bớt rồi bấm "Kiểm tra lại" thì có "Bắt đầu". |

Sau mỗi lần chạy thử báo "chưa ổn", máy không có `/var/lib/caramos`, không có dấu đang chuyển; so golden chỉ thấy tệp của chính gói `caramos-convert`.

### Lỗi tìm thấy

- **F1 (nặng, đã được sửa trên nhánh chung trong lúc chạy).** Trên nhánh gộp của Task 14 và Task 11, mọi máy Mint bình thường đều bị chạy thử chặn lại với câu "Việc chuyển sẽ động vào /home/caram/.linuxmint …". Task 11 cho việc chuyển ghi tệp `~/.linuxmint/mintwelcome/norun.flag` để cửa sổ chào mừng của Mint không hiện nữa, nhưng bảng các chỗ việc chuyển được phép đụng tới (Task 14) chưa có tệp này. Hầu hết người dùng chưa từng tick "không hiện lại" ở cửa sổ chào mừng, nên gần như máy nào cũng bị chặn. Commit `9b13abb95` trên `caramos-1.7-packages` đã thêm tệp này vào bảng. Lần chạy cuối trên `~test32`, không tạo cờ bằng tay, máy chuyển được: lỗi đã hết.
- **F2 (nhỏ, chưa sửa).** Dòng log của chạy thử về hệ thống, ví dụ "the system: 53245 added, 164 changed, 676876 removed", không thể đúng: dpkg chỉ biết 519746 tệp, và lần chuyển thật gần như không xóa tệp nào. Lần chạy cuối trên `~test32` vẫn vậy. Dòng log này vì vậy chưa dùng được cho chỗ qa.md cần "số file hệ thống bị đổi". Xem lại: chạy thử bất kỳ, rồi `grep "rehearsal: the system" /var/log/caramos-convert.log`.
- Nhỏ, không phải lỗi: sau dòng "the account maho could not be tried", log ghi tiếp "the account maho: nothing changed", đọc như thể tài khoản đó đã được thử.

Công cụ thử máy (`tools/qa/convert/`), không sửa trong lần này vì nhánh khác đang dùng: `make-vm.sh base --uefi` cần gõ Enter ở GRUB của ISO (không có thời gian chờ khi khởi động bằng UEFI); `drive.py open-deb` chưa biết nút "Cài đặt lại gói" của Captain và không bấm được "Install Package" của Captain 1.0.7 (LMDE 7) và Captain 1.1.9 (Mint 27).

### Còn phải làm lại khi phát hành

- Cài gói từ PPA thật thay cho kho thử trong phòng máy.
- Số phiên bản thật: bản dựng thử mang số 1.6.0.1 của cây lúc đó, nên menu GRUB ghi "CaramOS 1.6.0.1 Cinnamon".
- TC-BOOT-04 với một bản Windows 10 thật trên máy UEFI có Secure Boot.
- Bốn máy bị từ chối, mỗi máy một lần cài thật thay vì phiên live, nếu muốn chắc thêm.
