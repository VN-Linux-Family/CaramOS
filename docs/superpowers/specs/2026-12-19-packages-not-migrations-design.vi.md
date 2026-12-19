# CaramOS chuyển sang gói .deb, bỏ dần migration: thiết kế (bản tiếng Việt)

Ngày 19/12/2026. Đây là bản tiếng Việt của `2026-12-19-packages-not-migrations-design.md`, viết để anh đọc và duyệt. Hai bản có cùng nội dung. Khi cần độ chính xác kỹ thuật từng chi tiết, bản tiếng Anh là bản gốc.

Thiết kế đã qua 3 vòng soát độc lập, và mọi lỗi tìm ra đã được sửa vào đây:
- **Vòng 1:** kiểm từng dữ kiện kỹ thuật với code.
- **Vòng 2:** kiểm độ phủ yêu cầu, chỗ mâu thuẫn và các tình huống ngoài đời.
- **Vòng 3:** soát lại bằng model mạnh nhất, đối chiếu thẳng với code và với ổ đĩa thật bên trong ISO 1.5.4.

Anh đã trả lời 4 câu hỏi ngày 19/12 (mục 8).

## 1. Vì sao phải đổi

Hiện CaramOS đưa thay đổi lên máy bằng 3 đường:
- **Chỉ có lúc dựng ISO:** 6 hook (khoảng 1.200 dòng), 320 file đè và `packages.txt`. Máy đã cài không bao giờ nhận được những thay đổi này, trừ khi viết thêm một migration làm lại đúng việc đó.
- **104 migration:** chạy một lần trên mỗi máy, và chạy cả lúc dựng ISO.
- **Gói vá +caramos trên PPA.**

Hệ quả:
- **Máy mới và máy cũ lệch nhau.**
- **47 chỗ vá hoặc đè lên file của gói khác** (Cinnamon, Nemo, mintreport, tên hệ điều hành...). Mint cập nhật là có thể lặng lẽ mất bản vá.
- **Muốn biết một máy đang ở trạng thái nào** phải đọc 104 migration theo thứ tự.
- **Lên Mint 27:** 1 migration hỏng, 17 migration phải sửa.

## 2. Yêu cầu của anh và mục tiêu

Anh yêu cầu:
- làm lại cách làm để phát hành dễ hơn;
- PHẢI: máy cũ chạy bình thường;
- PHẢI: cập nhật bình thường;
- PHẢI: chạy được trên máy Mint 22 hoặc 27, cài một cái là chuyển luôn sang CaramOS;
- PHẢI: dựng ISO thành công;
- phân tích xem còn phải pass những gì nữa.

**Mục tiêu:**
- Mọi thay đổi chỉ còn một dạng: gói .deb.
- Cùng một bộ gói dùng để dựng ISO, cập nhật máy cũ và chuyển máy Mint.
- Sau này lên CaramOS 2.0 trên Mint 27 cũng dùng lại đúng bộ gói đó.

**Không làm:**
- Bỏ nền Mint.
- Đổi kênh phát hành App Center.
- Thiết kế lại giao diện.

**Coi là thất bại nếu:**
- ghi đè lựa chọn của người dùng;
- dpkg hỏi người dùng giữa chừng, hoặc cập nhật bị dở dang;
- có máy cũ (kể cả 1.0.x) không lên được bản mới;
- Mint cập nhật làm mất phần của CaramOS;
- làm hỏng công cụ của Mint;
- gỡ gói xong máy hỏng;
- caramos-ota ngừng chạy.

## 3. Cách làm đã chọn

1. Dựng gói một lần cho cả hai nền, noble (Mint 22) và resolute (Mint 27).
2. Thử trên ISO mới và trên máy Mint chuyển sang trước.
3. Bàn giao máy 1.x bằng một bước OTA, phát dần.
4. Bản 2.0 dùng lại chính bộ gói đó.

## 4. Thiết kế

### 4.1 Các gói

Tất cả nằm trong một gói nguồn `caramos-desktop`.

- **`caramos-desktop-cinnamon` / `-xfce` (gói meta):**
  - Chỉ bắt buộc những thứ CaramOS không thể thiếu: `mint-meta`, các gói cấu hình, gói nhận diện, caramos-ota, fcitx5 và Lotus.
  - App chỉ ở dạng "khuyên cài", nên gỡ một app không kéo theo gỡ CaramOS.
  - Bên nào cài gói meta (bước bàn giao, `caramos-convert`, bước dựng ISO) thì bên đó đánh dấu các gói cấu hình, nhận diện và caramos-ota là "cài thủ công", để chúng còn lại kể cả khi gói meta bị gỡ. Script của gói không tự làm được việc này, vì apt ghi đè sổ của nó khi chạy xong.
  - Gói meta tự từ chối khi cài nhầm bản (ví dụ cài lên máy MATE).
- **`caramos-settings-common`:**
  - các file cấu hình nhỏ trong `/etc`;
  - một file mặc định gsettings duy nhất, tên `zz_` để thắng file của Mint;
  - các file `.desktop` thay thế;
  - các file "adjustments" theo cơ chế của Mint;
  - bộ chạy theo người dùng và bảng checksum;
  - các nguồn apt CaramOS tự thêm mà chưa gói nào sở hữu: file `caramos-ppa.sources`, kho Lotus và khóa của nó. Keyring PPA vẫn thuộc caramos-ota như hôm nay.
- **`caramos-settings-cinnamon`:**
  - mặc định của Cinnamon;
  - Cinnamenu và các applet Task17, đóng sẵn vào gói;
  - các bản vá Cinnamon còn lại.
- **`caramos-settings-xfce`:** mặc định Xfce nằm ở `/usr/share/caramos/xfce`. Một file mới `62caramos-xfce-defaults` đưa thư mục này lên đầu đường tìm cấu hình.
  - Không dùng lại `/etc/xdg/caramos-xfce`, vì trên mọi máy Xfce đó là thư mục thật, không gói nào sở hữu. dpkg không biến được thư mục thành symlink, nên làm vậy là bàn giao lỗi.
  - Bước bàn giao xóa các file cũ trong đó có checksum đã biết.
  - File `61caramos-xfce` cũ chạy trước `62`, nên thư mục của gói vẫn đứng đầu.
- **`caramos-branding`:** Plymouth, GRUB, hình nền, logo, màn đăng nhập, font và theme (Tela, Bibata, Be Vietnam Pro, đóng sẵn vào gói vì Launchpad không có mạng lúc dựng), và tên hệ điều hành.

**4.1.1 Tên hệ điều hành.** Đã kiểm trên ổ đĩa thật bên trong ISO 1.5.4 Xfce:
- `/etc/os-release` là symlink của base-files trỏ tới `/usr/lib/os-release`.
- `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net` là **file cấu hình** của base-files.
- `/etc/linuxmint/info` là file cấu hình của `mint-info`.
- `GRUB_DISTRIBUTOR` nằm trong `50_linuxmint.cfg`, file cấu hình của `ubuntu-system-adjustments`.

Hook dựng ISO và caramos-ota ghi nội dung CaramOS thẳng vào tất cả các file này, nên trên mọi máy 1.x, file của các gói đó đều đã bị sửa.

Cách làm mới:
- **Chuyển hướng:** gói nhận diện "chuyển hướng" 5 file (`/usr/lib/os-release`, `lsb-release`, `issue`, `issue.net`, `linuxmint/info`) sang chỗ khác (`*.distrib`), rồi đặt symlink trỏ tới `/etc/caramos/identity/`. caramos-ota vẫn ghi nội dung CaramOS vào đó (ghi file tạm rồi đổi tên, không ghi xuyên qua symlink).
- **Trả lại bản gốc:** sau khi chuyển hướng, gói đặt lại bản gốc nguyên vẹn của Mint vào các file `.distrib`. Gói mang sẵn bản tham chiếu của từng bản Mint, và chọn bản có md5 khớp với md5 mà dpkg đã ghi. Không làm bước này thì lần sau base-files hay mint-info cập nhật, dpkg thấy file "đã bị sửa", và ai chạy apt tay sẽ bị hỏi.
- **Mã bản Mint** (zena, adrien...) lấy từ bảng của caramos-ota cho từng nền, như hôm nay. Máy CaramOS không tự nâng bản nhỏ của Mint (Update Manager bị ẩn). Khi CaramOS đưa máy lên bản nhỏ mới, cùng bản caramos-ota đó cập nhật bảng.
- **GRUB:** thêm `60_caramos.cfg` với `GRUB_DISTRIBUTOR="CaramOS"` (đọc sau `50_linuxmint.cfg`), và trả `50_linuxmint.cfg` về bản gốc. Máy 1.x không đổi gì khi khởi động. Máy Mint chuyển sang sẽ có thêm mục khởi động "CaramOS" (`/EFI/caramos`) ở lần cài GRUB tiếp theo. Bố cục này đã test trên máy cài mới ngày 5/10. Phần chuyển máy có test riêng trên VM UEFI.

**4.1.2 caramos-ota trên máy dựng bằng gói.** Hôm nay caramos-ota cần `/etc/caramos-release` và sổ migration, mà hai thứ đó chỉ migration mới tạo ra. Nên gói cấu hình chung sẽ tạo chúng và đánh dấu mọi migration là "đã có gói thay". ISO dựng bằng gói không chạy migration nữa.

**4.1.3 Cách gói tới máy.** Gói mới đi đường OTA, qua danh sách `OWN_APPS`. Thêm 3 điều phát hiện trong code:
- **caramos-ota tự cập nhật chính nó mỗi ngày,** và nâng `OWN_APPS` cùng lúc. Vì vậy cơ chế phát dần phải chặn được cả hai.
- **Cập nhật hệ thống chạy nền hiện chỉ chừa ra caramos-ota và App Center,** nên vẫn tự nâng các gói PPA khác (plugin Xfce, xfdesktop4), đi vòng qua phát dần. Sửa thành: chừa ra mọi gói đến từ PPA CaramOS.
- **App mặc định mới:** nâng gói meta qua apt sẽ cài các app "khuyên cài" mới có trong bản đó, nhưng không cài lại app người dùng đã gỡ. Đó là cách một app mặc định mới tới được máy cũ.

**4.1.4 File caramos-ota đang có** vẫn ở trong caramos-ota suốt đời 1.x:
- Các script tự thành vô hiệu khi máy đã có gói mới.
- File mặc định gsettings của caramos-ota không cần chặn, vì `zz_caramos` đứng sau nên thắng.
- Không file nào được nằm trong cả caramos-ota lẫn gói mới. CI kiểm việc này.

### 4.2 Mỗi loại thay đổi đi đường nào

- **File của mình:**
  - Đặt trong `/usr/share/caramos/`. Chỗ nào cần đường dẫn trong `/etc` thì đặt symlink.
  - Chỗ nào trên máy cũ đang là **thư mục thật** thì không bao giờ đặt symlink vào đó; dùng đường dẫn mới đứng trước trong thứ tự tìm.
  - Mọi script của gói dùng `$DPKG_ROOT` cho đường dẫn, để test được mà không cần root.
- **File của gói khác,** theo thứ tự ưu tiên:
  1. đặt một file thay thế ở thư mục được đọc trước;
  2. dùng cơ chế adjustments của Mint, cho logo, âm thanh, mục menu;
  3. viết applet riêng;
  4. cuối cùng mới vá code, theo cách dpkg biết và tự áp lại khi Cinnamon cập nhật.
- **Giá trị mặc định:**
  - Khóa nào có schema thì vào file mặc định gsettings.
  - Phím tắt tùy chỉnh (`custom0..2`: phím chụp màn hình, phím clipboard) nằm ở những đường dẫn mà file mặc định gsettings **không đặt được** (đã kiểm). Các khóa này ở lại cơ sở dữ liệu dconf hệ thống, đi trong file mới `50-caramos-*` của gói.
  - Bước bàn giao xóa các file cũ `00–03` có checksum đã biết.
  - `dconf update` chỉ chạy khi không có phiên đăng nhập nào: trong lúc bàn giao (chạy lúc khởi động), hoặc ở lần khởi động sau.
- **Cài đặt riêng của người dùng đã có:** dùng bộ chạy theo người dùng.
- **Cài và gỡ app:** gói meta lo phần cài. Phần gỡ xem mục 4.6.
- **Dịch vụ:** cho vào gói.
- **Sửa dữ liệu một lần:** một bước của bộ chạy, hoặc script của gói.
- **Việc chỉ lúc dựng ISO:** giữ ở bước dựng ISO.
- **28 mục lỗi thời:** bỏ.

### 4.3 Bộ chạy bước theo người dùng

- **Mỗi bước chỉ đổi giá trị còn đúng mặc định cũ của CaramOS.** Danh sách mặc định cũ được sinh tự động.
- **Chạy bằng chính người dùng, lúc đăng nhập, trước khi desktop lên,** qua hook `96caramos-login-actions` đang có. Hook so hai file nhỏ bằng shell, nên khi không có gì mới thì không tốn thời gian đăng nhập.
- **Root không bao giờ ghi vào thư mục nhà.** Làm vậy không an toàn, và thư mục nhà mã hóa còn chưa được mở khi người đó đăng xuất. Thiết kế cũ có chỗ này sai, vòng 3 đã sửa.
- **Tài khoản đã có lúc bàn giao:** bước bàn giao ghi danh sách uid vào `/var/lib/caramos/accounts.json`, nằm ngoài mọi thư mục nhà. Ở lần đăng nhập sau, bộ chạy (bằng chính người dùng) làm hai việc:
  1. chạy các việc còn chờ trong hàng đợi;
  2. đặt mốc ở "bước nền", vì mọi việc migration đã làm đều đã có trong tài khoản, rồi chạy các bước sau mốc đó.
- **Tài khoản mới:** không có trong danh sách và chưa có mốc thì được đánh dấu "đã xong hết".
- **Chế độ chuyển máy Mint:** danh sách ghi các tài khoản có sẵn trên máy Mint với chế độ `converted`. Lần đăng nhập đầu sau khi chuyển, bộ chạy làm 3 việc:
  1. lưu bản sao cài đặt (dconf và các file xfconf) vào `~/.local/share/caramos/before-caramos/`;
  2. đặt lại các khóa và kênh mà CaramOS có mặc định, để tài khoản mang giao diện CaramOS. Tài liệu và dữ liệu app không bị đụng tới;
  3. đánh dấu xong.

  Lệnh `caramos-restore-look` (sau này là một nút trong Tùy biến) trả lại giao diện cũ từ bản sao.
- **Không bao giờ tự đổi giao diện mới cho máy 1.x.** Máy cũ chỉ được mời.

### 4.4 Bản vá Cinnamon

- Cái gì chuyển được thành applet riêng thì chuyển.
- Phần còn lại vá theo kiểu dpkg biết: file gốc của Cinnamon luôn được giữ riêng. Mỗi khi Cinnamon cập nhật, bản vá được dựng lại từ file gốc mới. Bản vá không khớp thì dùng file gốc, không bao giờ để màn hình đen.
- CI áp thử mọi bản vá vào Cinnamon mới nhất của Mint, và báo đỏ ngay khi không khớp.

### 4.5 Bàn giao máy 1.x

**Trước bàn giao:** máy chạy như hôm nay.

**Lúc nào chạy:** bước bàn giao không chạy khi có người đang dùng máy. Gặp lúc có người đăng nhập, lần cập nhật tự động để nó cho lần khởi động sau, chạy trước màn đăng nhập (đường "cập nhật lúc khởi động" đang có). Chạy tay từ Update Center thì chạy ngay và đề nghị khởi động lại.

**Các bước:**
1. **Máy đã có gói cấu hình chung thì thoát.**
2. **Kiểm lượt phát dần và dung lượng ổ.** Chưa tới lượt hoặc thiếu chỗ thì "chờ", kèm lý do.
3. **Cài gói meta, không kéo app "khuyên cài".** Gói nhận lại file mà migration đã ghi:
   - **Ngoài `/etc`:** ghi đè, nội dung giống hệt.
   - **Trong `/etc`, khớp checksum:** đổi tên file cũ rồi mới thay. Bị ngắt giữa chừng thì trả lại file cũ.
   - **Trong `/etc`, người dùng đã sửa:** giữ nguyên, ghi log.
   - Bảng checksum lấy từ mọi migration và các ISO 1.0, 1.3, 1.5, 1.6.
   - Sau đó đánh dấu các gói là "cài thủ công".
4. **Dọn các file sót của CaramOS mà gói đã thay** (file mặc định `99_caramos` cũ, các file trong `/etc/xdg/caramos-xfce`, các file dconf `00–03`), nếu checksum khớp. Rồi biên dịch schema và chạy `dconf update`.
5. **Ghi danh sách tài khoản đã có.** Không ghi gì vào thư mục nhà.

**Kết quả "chờ":**
- Không tính là lỗi, không báo người dùng, phiên bản không tăng, lần kiểm sau thử lại.
- Có sẵn các lý do: `overlayroot`, `disk`, `apt-busy`, `ota-busy`. Thêm mới: `rollout` (chưa tới lượt), `rollout-unreachable` (không liên lạc được máy chủ), `not-published` (gói chưa lên PPA), `ppa-disabled`, `held`.
- Không liên lạc được máy chủ thì chờ tối đa 14 ngày kể từ lúc máy thấy bản đó, rồi chạy. Như vậy máy không bao giờ vào được trang CaramOS vẫn cập nhật được, còn lệnh dừng khẩn (0%) vẫn tới mọi máy vào được.
- Người dùng tự bấm "Cập nhật ngay" thì bỏ qua lượt phát dần.

**Thứ tự phát hành:** đưa `caramos-desktop` lên trước. Khi nó đã Published mới đưa caramos-ota có bước bàn giao.

**Sau bàn giao:** không viết migration nữa.

### 4.6 Chuyển máy Mint sang CaramOS

- **Một thao tác:** tải gói `caramos-convert` rồi mở nó.
  - Script của gói không gọi được apt (lúc đó dpkg đang giữ khóa), nên nó chỉ thêm nguồn PPA và khóa, rồi bật một tiến trình riêng.
  - Tiến trình đó chờ dpkg rảnh rồi mới chuyển máy, hiện tiến trình và kết quả cho người dùng.
  - Lỗi giữa chừng thì máy là Mint cộng nguồn PPA; mở lại gói thì chạy tiếp.
  - Xong thì caramos-ota nhận lại khóa, và `caramos-convert` tự gỡ.
- **Hỗ trợ:** mọi Mint 22.x và Mint 27. Bản khác bị từ chối.
- **Mint 22.0, 22.1, 22.2 chạy Cinnamon 6.2 và 6.4** (đã kiểm kho Mint), còn mọi bản vá và test của CaramOS dựa trên Cinnamon 6.6 của Mint 22.3. Vì vậy với các máy này, `caramos-convert` chạy bước nâng bản nhỏ lên 22.3 của chính Mint trước, rồi mới chuyển. Phải tải nhiều, và người dùng được báo trước khi bấm đồng ý (tôi quyết). Máy CaramOS thì đều đã ở 22.3 từ đầu.
- **Tài khoản đã có được đổi sang giao diện CaramOS,** kèm bản sao giao diện cũ (anh quyết, Q1).
- **Không đụng tới `mint-meta`.** Máy Mint chuyển sang giữ nguyên app đang có.
- **Công cụ Mint vẫn chạy.**

### 4.7 Dựng ISO

1. Giải nén ISO Mint.
2. Thêm kho gói vừa dựng.
3. Cài gói meta.
4. Làm các bước chỉ dành cho ISO:
   - menu khởi động, phiên live, squashfs 128K;
   - bản vá trình cài đặt;
   - gỡ app Mint;
   - locale, biên dịch sẵn `vi_VN`;
   - **dựng lại danh sách gói của ISO (filesystem.manifest).** Kiểm ISO 1.5.4 cho thấy danh sách này vẫn là của Mint, còn ghi Rhythmbox và Thunderbird dù đã gỡ.
5. Đóng gói lại.

### 4.8 Phiên bản cho hai nền

- **Hậu tố phiên bản:** gói cho noble mang `~24.04.1`, gói cho resolute mang `~26.04.1`. Lần đầu thêm hậu tố cho một gói đã có thì phải tăng số phiên bản.
- **Khóa "chỉ noble" của caramos-ota** nằm ở 2 chỗ, cả hai được nới.

### 4.9 Phát hành sau này

1. Sửa gói.
2. Tăng số phiên bản.
3. Mở PR, CI chạy hết.
4. Merge.
5. Đưa lên PPA, `caramos-desktop` trước.
6. Tăng dần tỷ lệ phát.
7. Dựng ISO khi cần.

## 5. Những gì phải pass

**5 điều anh yêu cầu:**
- **M1:** phát hành dễ hơn.
- **M2:** máy cũ chạy bình thường. Kiểm thêm: máy dual-boot; Mint tools vẫn chạy.
- **M3:** cập nhật bình thường. Kiểm thêm: cắt điện giữa chừng.
- **M4:** cài một cái là Mint 22/27 thành CaramOS. Kiểm thêm: có bản sao giao diện cũ; caramos-ota chạy được.
- **M5:** dựng ISO thành công.

**14 điều tôi thêm:**
- **A1:** máy rất cũ lên được.
- **A2:** giữ lựa chọn của người dùng.
- **A3:** Mint cập nhật không xóa CaramOS. Kiểm thêm: cài lại base-files bằng tay không bị hỏi gì.
- **A4:** gỡ an toàn.
- **A5:** Launchpad dựng được.
- **A6:** script gói có test không cần root, kể cả bước trả bản gốc.
- **A7:** máy yếu không chậm hơn.
- **A8:** phòng máy, kể cả máy nhân bản.
- **A9:** app khác không ảnh hưởng.
- **A10:** đường lên Mint 27.
- **A11:** sửa được bằng OTA sau.
- **A12 – Phát dần (5% → 25% → 100%):**
  - Chặn cả việc tự cập nhật của caramos-ota, `OWN_APPS` và bước bàn giao.
  - Máy được chia nhóm theo mã máy cộng địa chỉ MAC.
  - Mã máy gửi đi hằng ngày vốn đổi mỗi ngày, nay thêm MAC để máy nhân bản trong phòng lab không bị đếm thành một máy.
- **A13 – Theo dõi:** dùng luôn trường `wait` đang có trong báo cáo hằng ngày (có từ 1.5.4.2), thêm các mã lý do mới. Không thêm trường mới.
- **A14:** máy thật trước khi phát rộng.

Chi tiết cách kiểm từng điều nằm trong tài liệu QA (`2026-12-19-packages-qa.md`).

## 6. Các giai đoạn

- **Mốc phát hành (anh quyết, Q2):** 1.6.0 vẫn làm theo migration. Cách mới ra ở **1.7.0**, chính là bản bàn giao. Gói phải chứa cả phần 1.6.0.
- **Giai đoạn 0 – Kiểm tra trước:**
  - biến môi trường Cinnamon;
  - công cụ so trạng thái máy;
  - số máy theo từng bản;
  - kiểm chủ sở hữu và loại file (file cấu hình hay không) của mọi file sẽ nhận lại. Phần tên hệ điều hành đã làm xong trên ISO Xfce, còn danh sách đầy đủ và ISO Cinnamon.
- **Giai đoạn 1 – Khung gói và CI.**
- **Giai đoạn 2 – Đổ nội dung vào gói,** kèm bản caramos-ota "H_seed".
- **Giai đoạn 3 – Chuyển máy Mint.**
- **Giai đoạn 4 – Bàn giao:**
  1. Ra trước qua các bản thường:
     - kết quả "chờ";
     - phát dần cho cả tự cập nhật, `OWN_APPS` và bàn giao;
     - cập nhật hệ thống không đụng tới gói PPA CaramOS;
     - mã chờ trong báo cáo, sửa mã máy cho phòng lab nhân bản;
     - phần giúp máy kẹt của Q4.
  2. Làm bước bàn giao.
  3. Chạy hết bộ VM, rồi máy thật.
  4. Phát 5%, 25%, 100%, mỗi nấc ít nhất 3 ngày.
  5. Ngừng viết migration.
- **Giai đoạn 5 – Mint 27.**
- **Giai đoạn 6 – Nâng 1.x lên 2.0** (thiết kế riêng). Lưu ý cho giai đoạn này: khi nâng lên 27, file thông tin Mint mới rơi vào `.distrib`, nên phải ghi lại tên hệ điều hành ngay sau bước nâng.

## 7. Rủi ro

- **Bảng checksum thiếu:** file bị coi là người dùng đã sửa nên giữ nguyên. An toàn nhưng không cập nhật. Có log để bổ sung ở bản sau.
- **Bước bàn giao chạm mọi máy:** có phát dần, "chờ", theo dõi, VM rồi máy thật trước. caramos-ota độc lập nên luôn gửi được bản sửa.
- **Bản vá Cinnamon:** CI báo đỏ trước khi phát.
- **Hai nền:** CI lâu hơn.
- **Bản tham chiếu của file gốc:** khi Mint đổi các file nhận diện thì cần bản tham chiếu mới. CI so với gói Mint hiện tại.
- **Máy Mint UEFI chuyển sang có thêm mục khởi động "CaramOS".** Máy cài mới đã qua test này. Có một dòng máy HP đời 2015 từng bị lặp khởi động với mọi bản Linux. Vì vậy phần chuyển máy được test trên VM UEFI, và các lần chuyển đầu tiên trên laptop thật sẽ được theo dõi.
- **Việc lớn, nhiều tuần.**

## 8. Anh đã quyết (19/12)

- **Q1: có đổi giao diện cho tài khoản cũ khi chuyển máy Mint,** kèm bản sao giao diện cũ.
- **Q2: 1.6.0 làm theo cách cũ,** cách mới ra ở 1.7.0.
- **Q3: đồng ý theo dõi trạng thái bàn giao.** Vòng 3 phát hiện trường `wait` đang có làm được việc này, nên chỉ thêm mã lý do, không thêm trường.
- **Q4: theo đề xuất của tôi.** Từ 1.7.0 ngừng migration cho mọi máy. Máy kẹt được giúp theo 4 cách:
  1. **Máy tự sửa được thì tự sửa:** dọn ổ, chờ apt hay Launchpad.
  2. **Cần người dùng thì Update Center báo rõ nguyên nhân,** có nút khi làm được (ví dụ "Bật lại nguồn cập nhật CaramOS").
     - Máy đã tắt PPA từ trước 1.7.0 thì không nhận được code mới. Các máy này được nhắc qua kênh thông báo đang có sẵn trên máy, chọn theo phiên bản, kèm link hướng dẫn.
  3. **Trong lúc chờ, máy vẫn chạy** và vẫn nhận cập nhật bảo mật Ubuntu/Mint.
  4. **Báo cáo cho biết bao nhiêu máy kẹt và vì sao.** Nhiều thì anh quyết có làm bản sửa riêng không.

## 9. Để người làm tự quyết

- Cách xếp file trong gói.
- Tên các bước.
- Định dạng công cụ so trạng thái.
- Bản vá nào chuyển được thành applet.
- Thứ tự các mảng trong giai đoạn 2.
