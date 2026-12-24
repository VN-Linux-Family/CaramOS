# Cổng GĐ4a, phần 10b-2: máy cài từ ISO của N

Ngày 24/12/2026, giờ Việt Nam. N = 13, commit `3a4588e81`, hai ISO của lần dựng [51434560318](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318).

## Đã đổi gì từ lần chạy bộ phát dần

Lần chạy sớm của bộ phát dần (`e7585444`) còn dùng được cho những case mà file quyết định không đổi. `git diff --stat e7585444 3a4588e81` trên các file của bộ phát dần:

| File | Đổi gì | Có chạm case nào |
|---|---|---|
| `rollout.py` | Nối địa chỉ thật của trang; đĩa đầy lúc trang vừa trả lời thì theo câu trả lời | Câu trả lời, nhóm máy và luật chờ không đổi |
| `own_apps.py` | Gói CaramOS chờ khi mạng tính tiền, pin yếu, đĩa gần đầy, nếu không ai bấm | Bước nâng gói: OTA-05, OTA-06 |
| `unfinished.py` | Lúc bàn giao đã bắt đầu thì phần sửa được kéo thêm gói ngoài | OTA-12 |
| `cli.py`, `stats.py`, `runner.py` | Người dùng giữ caramos-ota (`hold`) thì ghi là chờ; phân biệt người bấm và máy tự chạy; ghi lần tự cập nhật lỗi qua các lần kiểm sau | OTA-12 |
| `machine.py`, `release_packages.py`, `pending.py` | Không đổi | |

Vì vậy OTA-06 và OTA-12 được chạy lại ở đây, trên máy cài từ ISO, như qa.md đòi.

## Cài máy

Mỗi bản một máy ảo 4 GB, cài bằng tay qua trình cài đặt của ISO, có mạng, 17 phút. SHA-256 của hai ISO khớp `SHA256SUMS` của lần dựng.

| | Cinnamon | Xfce |
|---|---|---|
| SHA-256 của ISO | `5ad376125f0665772a87d49757aee71f5a7ca0ab972a91463b41f07f8e8bde41` | `32c1cab5373c6b45a5e81809f405de591fb60dd0d9493fcfeec485980dc5ebc4` |
| Ngôn ngữ | Tiếng Việt | Tiếng Anh |
| Trang bản đồ tự chọn | Bangkok (để nguyên) | Bangkok (bấm lại vào TP. Hồ Chí Minh) |
| `/etc/timezone` sau khi cài | Asia/Bangkok | Asia/Ho_Chi_Minh |
| `/etc/default/locale` sau khi cài | `LANG` là vi_VN, tám dòng `LC_*` là th_TH.UTF-8 | `LANG` là en_US.UTF-8, tám dòng `LC_*` là vi_VN |
| Dấu tiền tệ | ฿ | ₫ |

Gói trên cả hai máy: `caramos-ota` và các gói `caramos-desktop` 1.7.0~test13-0caramos1, `caramos-artwork` 0.2, App Center 1.4.4. Máy Xfce có thêm `xfce4-caramos-plugin` 2.21.0 và `caramos-gtk-trim` 1.0.0. `dpkg --audit` không báo gì, không service nào lỗi. Hai máy không gửi thống kê (`STATS=no` ghi trước lần bật đầu tiên).

## REG

Chạy từ snapshot chụp sau lần đăng nhập đầu, mỗi case có hình.

| Case | Thấy gì |
|---|---|
| REG-01 | Gõ Telex ra đúng "tiếng việt" trong Terminal (đọc lại từ file), "tiếng việt xin chào" trong Firefox và LibreOffice Writer. Khay hiện V ngay sau đăng nhập. |
| REG-02 | Update Center mở, kiểm xong ghi "CaramOS đã được cập nhật", hai công tắc tự động đều bật. Bản mới báo ra sao thì xem ở OTA-05. |
| REG-04 | PrtSc: ảnh vào clipboard (`image/png`). Super+Shift+S: Flameshot mở, chọn được vùng. |
| REG-05 | Super+V: lần đầu bật lịch sử và giữ mục đang có; từ đó giữ đủ ba mục vừa chép. |
| REG-06 | Cinnamon: gõ "may tinh", "maytinh" và "máy tính" đều ra Máy tính bỏ túi, gõ "tep" ra Tệp tin. Chữ gõ liền không mất. Xfce: đặt phiên sang tiếng Việt rồi gõ "may tinh", "máy tính", "tep", kết quả đúng như vậy. |
| REG-08 | Máy in ảo in hai trang, hàng đợi trống sau đó. Việc bị giữ lại thì hiện trong cửa sổ Hàng đợi in. |
| REG-09 | Máy chưa có bộ văn phòng: mở .docx thì hiện lời hướng dẫn cài từ App Center. Cài LibreOffice rồi: .docx mở bằng Writer, .xlsx mở bằng Calc, chữ tiếng Việt đúng. |
| REG-10 | Cinnamon: phút 15 hiện màn hình chờ, tới phút 33 bấm phím thì máy đòi mật khẩu; khóa sau 25 phút theo cài đặt mặc định (15 + 10). Xfce: phút 10 màn hình tắt, phút 25 khóa và đòi mật khẩu, không phải 15 và 30 như đã định. Xem [lỗi REG-10 trên Xfce](#reg-10-trên-xfce). |
| REG-11 | Đặt 37%, khởi động lại vẫn 37%, không tắt tiếng. |
| REG-12 | Kiểm tra driver quét xong: máy đã đủ driver, nhận đúng là máy ảo. |
| REG-13 | Tài khoản mới có đúng hình nền Indigo Night, theme tối của CaramOS, icon Tela, con trỏ và font Be Vietnam Pro. |
| REG-14 | Thông báo từ máy chủ giả trong máy thử hiện lên, đúng tiếng của máy. |
| REG-15 | Khởi động lại rồi tắt máy đều xong, không service nào lỗi, không app nào sập. Từ lúc ra lệnh tắt tới lúc tắt hẳn: Cinnamon 5 giây, Xfce 32 giây. |
| REG-16 | Máy vẽ bằng llvmpipe, `desktop-effects-workspace` là false. |
| REG-03 | Xfce: mở từng trang của Control Center: mạng dây, VPN, chế độ nguồn, màu nhấn, loa, micro. Panel không sập. Máy ảo không có Wi-Fi và Bluetooth nên hai ô này báo "No device" và "Unavailable", không có trang để mở: case mới đạt một phần. |
| REG-07 | Xfce: chuột phải trên desktop, "New" có "Folder" đứng đầu, rồi tới mẫu văn bản Việt Nam, Excel, PowerPoint, Word. |
| REG-17 | Cinnamon: chuột phải trên desktop có "Mới" rồi "Thư mục". Trên nền gần trắng, chữ dưới biểu tượng desktop vẫn có viền tối và đọc được. |

## REG-10 trên Xfce

Mức S3, có sẵn từ 1.6.0. Trình quản lý nguồn của Xfce giữ mức tắt màn hình riêng là 10 phút, và `light-locker` đếm 15 phút từ lúc màn hình tắt, nên máy tắt màn hình ở phút 10 và khóa ở phút 25. Máy vẫn tự khóa, chỉ sai giờ so với mức đã định (15 và 30). Bản sửa đã viết và đã đo ở cổng GĐ2, commit `b480ba91` trên nhánh `caramos-1.7-gate-xfce-lock`, chưa có trong N = 13. N = 14 có bản sửa này (`72a91f03`).

## OTA-06

Máy ở nhóm 50. PPA thử là một kho giả ngay trong máy, có bản 901 của `caramos-ota` và cả bộ gói `caramos-desktop`.

| Bước | Thấy gì |
|---|---|
| Lần kiểm hằng ngày khi 901 ở 5% | Không gói nào đổi. Log: `waits (rollout): this computer's turn has not come (5%)`. |
| Cập nhật hệ thống chạy nền, lượt bảo mật | 150 gói Ubuntu được nâng, không gói CaramOS nào. |
| Lượt sau của cập nhật nền (đọc từ log của máy Xfce) | Log ghi bỏ qua đủ năm gói CaramOS: `caramos-branding`, `caramos-desktop-xfce`, `caramos-settings-common`, `caramos-settings-xfce` vì `caramos-ppa`, và `caramos-ota` vì `protected`. |
| Lần kiểm khi 901 lên 100% | `caramos-ota` và cả bộ gói cùng lên 901, `dpkg --audit` rỗng. |

## OTA-12

Ngắt điện (`virsh destroy`) giữa lúc nâng bộ gói từ bản thử 13 lên bản R (901), rồi bật lại và chạy một lần kiểm hằng ngày. Máy ở nhóm 50. R và R' (902) dựng trong lab từ đúng commit của N. R và R' nằm trong một kho giả ngay trong máy, trang phát dần cũng là máy chủ giả.

Hai kiểu ngắt: **giữa một gói** (preinst của `caramos-settings-common` đang chờ, gói này còn `iHR`, ba gói kia `iU`) và **giữa hai gói** (gói nào cũng `ii`, chỉ `apt-get check` báo lỗi).

| Trường hợp | Mong đợi | Cinnamon | Xfce |
|---|---|---|---|
| 1. Giữa một gói, không mạng | Sửa xong bằng file đã tải, không tải gì | Đạt, cả bộ lên R | Đạt, cả bộ lên R |
| 3. Giữa một gói, đã xóa file tải, R' ở 5% | Cả bộ và caramos-ota lên R' dù máy ngoài nhóm 5% | Đạt | Đạt |
| 3 với R' ở 0% | Không gói nào lên R', log ghi gói nào dở và vì sao | Đạt | Đạt |
| Giữa hai gói, R' ở 5% | Như trường hợp 3 | Đạt | Đạt |
| Giữa hai gói, R' ở 0% | Như trên, với 0% | Đạt | Đạt |

Sau mỗi lần sửa xong: `dpkg --audit` rỗng, `apt-get check` không báo lỗi, file trong `/etc` đủ (Cinnamon 36, Xfce 26), không còn file `*.caramos-adopt` hay `*.dpkg-new`, và `apt-get install` một gói khác chạy bình thường. Với R' ở 0%, máy đứng nguyên tình trạng dở, đúng như thiết kế.

Trường hợp 2 và bước thêm với App Center không làm lại ở đây; hai phần này đã chạy ở bộ phát dần, xem [phase-4a.md](../phase-4a.md), "TC-OTA-12, mất điện lúc đang nâng".

Dòng log khi máy được đi trước lượt: `Rollout 1.7.0~test902: goes: this computer does not wait for its turn this time, only for a stop`. Khi bị dừng: `waits (rollout): the release is stopped (0%)`.

## MINT

Mỗi gói của Mint được cài lại với số phiên bản cao hơn, như khi Mint ra bản mới. Trước và sau mỗi bước chụp toàn bộ file, gói và cài đặt của máy bằng `qa-golden` rồi so.

| Case | Thấy gì |
|---|---|
| MINT-01 | Chỉ có ở Cinnamon. Kho Mint lúc này chỉ còn Cinnamon 6.6.9, nên máy được thử thẳng với nội dung của bản 6.6.9 (ISO mang 6.6.4). Tám file mà CaramOS thay hoặc vá vẫn là của CaramOS, Cinnamon lên bình thường sau khi khởi động lại, không sập, journal không có lỗi nào của Cinnamon. Khác biệt còn lại là file của chính Cinnamon. |
| MINT-02 | `mint-artwork`: chỉ số phiên bản của gói đổi. Hình nền, theme và icon mặc định vẫn của CaramOS. |
| MINT-03 | `mintsystem`, rồi khởi động lại: tên hệ thống, `/etc/lsb-release`, `/etc/linuxmint/info` và logo vẫn của CaramOS. |
| MINT-04 | `mint-y-icons`: cả 836 file logo đúng ngay sau khi cài xong, chưa cần khởi động lại. |
| MINT-05 | `base-files`: `/etc/os-release` vẫn trỏ tới bản của CaramOS, `dpkg --verify` các gói giữ tên hệ thống không báo gì. |
| MINT-06 | Bản caramos-ota giả biết Mint 22.4 "zlab", kho Mint giả có 5 gói Mint mới. Sau lần kiểm tra hằng ngày, tên hệ thống vẫn là CaramOS, chỉ mã Mint đổi thành `zlab`. Sau hai lần cập nhật hệ thống, năm gói Mint lên bản mới, `/etc/linuxmint/info` gốc của Mint ghi 22.4. `dpkg --verify` các gói giữ tên hệ thống không báo gì, máy khởi động lại bình thường, không sập, không unit nào lỗi. |

Số chuyển hướng file của CaramOS giữ nguyên suốt các bước: Cinnamon 18, Xfce 13.

Ở MINT-06, `dpkg --verify mint-artwork` có báo một file logo (`linuxmint-logo-ring-symbolic.svg`): CaramOS thay logo này bằng logo của mình, không phải file nhận diện.


## APP

| Case | Thấy gì |
|---|---|
| APP-03 | Lần lượt sáu giao diện: Windows, macOS, Unity, Hyprland, CaramOS cổ điển, CaramOS. Đổi xong là dùng được ngay. Đăng nhập lại thì lựa chọn y nguyên, bộ chạy theo người dùng không đổi gì lại, không app nào sập. Cửa sổ CaramOS Looks mở đúng tiếng của máy và chỉ đúng giao diện đang dùng. |

### APP-05, Trung tâm cập nhật

Máy cài từ ISO không còn thay đổi nào chờ cài, nên ba thay đổi cũ được lấy ra khỏi sổ của máy để có việc chờ.

- Xfce: cửa sổ mở ra báo "An update for CaramOS 1.6.0.1", liệt kê đúng hai thay đổi của bản Xfce, không nhắc thay đổi chỉ dành cho Cinnamon. Bấm "Update" thì máy hỏi mật khẩu, gõ sai thì báo và cho gõ lại, gõ đúng thì cài xong và báo "CaramOS was updated".
- Công tắc "Install system fixes automatically" tắt rồi bật lại được, file cài đặt đổi theo.
- Cập nhật hệ thống và dọn dẹp chạy nền, xem ở OTA-06 và MINT-06: nhật ký có "apt-get autoremove done" và "unused Flatpak runtimes removed".
- Trang CaramOS không trả lời thì cửa sổ vẫn cài các thay đổi, còn gói mới thì chờ, đúng như thiết kế của phát dần.
- Cinnamon: như Xfce, bằng tiếng Việt. Lần này trang giả mở 100 % cho bản mới, nên bấm "Cập nhật" thì cả hai máy lên bản mới của cả năm gói rồi cài luôn hai thay đổi.

### APP-02, cài rồi gỡ VLC trong App Center

Gói meta giờ không còn khuyên cài VLC, nên máy mới không có sẵn. Trong App Center: mở trang VLC, bấm "Cài đặt", gõ mật khẩu, VLC vào máy và nút đổi thành "Mở" và "Gỡ". Bấm "Gỡ", xác nhận, VLC ra khỏi máy. Gói `caramos-desktop-cinnamon` và `caramos-desktop-xfce` còn nguyên, `apt-get check` không báo gì, `apt autoremove` chỉ nhắc tới thư viện của VLC. Case này hỏi về app còn nằm trong danh sách khuyên cài, nên mới đạt một phần: còn phải làm lại với `flameshot`.

### APP-04, Góp ý và hỗ trợ

Gửi tới máy chủ giả nằm trong chính máy thử, không gửi gì lên trang thật. Báo lỗi kèm thông tin máy và nhật ký (khoảng 17 kB) tới nơi, địa chỉ mạng trong nhật ký đã bị che, cửa sổ hiện mã yêu cầu.

## LAB

Máy giáo viên là máy Cinnamon, máy học sinh là máy Xfce, ghép với nhau bằng ứng dụng Phòng máy, Veyon 4.11.7.

- LAB-01: máy giáo viên thấy màn hình và tên học sinh. Bấm khóa thì máy học sinh hiện màn hình khóa, mở khóa thì trở lại như cũ. Demo toàn màn hình: máy học sinh thấy trọn màn hình của giáo viên, bấm dừng thì trở lại như cũ. Máy ảo chỉ có một màn hình, nên phần "All screens" với máy chiếu làm màn hình thứ hai chưa được xem ở đây và case này mới đạt một phần.
- LAB-02: tài khoản học sinh tự đăng nhập sau khi khởi động lại, không có hộp nào hỏi mật khẩu keyring.

## PERF

Hai máy Xfce 2 GB, bật lần lượt từng máy: máy cài từ ISO của N và máy 1.6.0 đã phát hành. Máy 1.6.0 được cài tự động bằng kịch bản, không qua trình cài đặt. RAM đo 60 giây sau khi desktop bắt đầu. Thời gian tính từ lúc kernel chạy tới lúc panel bắt đầu.

| Vòng | RAM 1.6.0 | RAM của N | Tới panel, 1.6.0 | Tới panel, N | Bước theo người dùng, N |
|---|---|---|---|---|---|
| 1 | 628 MiB | 602 MiB | 4,10 s | 3,38 s | 68 tới 83 ms |
| 2 | 622 MiB | 612 MiB | 6,29 s | 4,91 s | 82 tới 93 ms |
| 3 | 620 MiB | 612 MiB | 4,27 s | 20,75 s | 61 tới 66 ms |
| 4 | 627 MiB | 602 MiB | 4,71 s | 4,40 s | 63 tới 64 ms |
| Trung vị | 624,5 MiB | 607 MiB | 4,49 s | 4,66 s | |

Theo mức A7: RAM giảm khoảng 17 MiB (cho phép tăng 5), thời gian tăng 0,17 giây (cho phép 2), bước theo người dùng dưới 200 ms. Lần 20,75 giây rơi vào lúc máy chủ thử đang tải nặng (tải 16, các lần khác từ 6 tới 10) và không lặp lại ở vòng sau. Riêng ba vòng đầu cũng đạt: 612 so với 622 MiB, 4,91 so với 4,27 giây. Vòng 5 và 6 đã định đo thêm nhưng dừng lại vì máy chủ hết chỗ chạy.

## Thấy thêm

- **Biểu tượng của LibreOffice gần như không thấy trên Cinnamon với giao diện tối** (mức S3): nút đậm, nghiêng, căn lề màu tối trên nền tối. Nguyên nhân: `cinnamon-session` đặt biến `GNOME_DESKTOP_SESSION_ID`, có biến này thì LibreOffice 24.2.7 của Ubuntu lấy bộ biểu tượng cho nền sáng. Theme tối của Mint cũng bị như vậy, nên đây không phải lỗi do gói của CaramOS. Xfce không bị. Để sau 1.7.0.
- Firefox bằng tiếng Anh trên máy cài tiếng Việt: ISO mang Firefox 146.0.1, còn trình cài đặt tải gói tiếng Việt 162.0.2. Đã sửa trong bước dựng ISO của N = 14.
- Định dạng số và tiền theo Thái Lan khi chọn Bangkok: đã sửa trong N = 14.

## Chưa chạy ở phần này

OTA-05 và lượt REG-01, 02, 13, 15 sau khi lên N+1 cần ~test14. Tới lúc phần này kết thúc, PPA thử vẫn chỉ có ~test13, nên các case đó chuyển sang lượt chạy của N = 14. REG-10 trên Xfce cũng được xem lại ở lượt đó.
