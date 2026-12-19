# CaramOS chuyển sang gói .deb, bỏ dần migration: thiết kế (bản tiếng Việt)

Ngày 19/12/2026. Đã cập nhật theo câu trả lời của anh ngày 19/12 (mục 8). Đây là bản tóm tắt tiếng Việt của bản thiết kế tiếng Anh `2026-12-19-packages-not-migrations-design.md`, viết cho anh đọc và duyệt. Hai bản có cùng nội dung. Chỗ nào cần chính xác từng chi tiết kỹ thuật thì bản tiếng Anh là bản gốc.

Bản thiết kế đã qua 2 vòng soát độc lập:
- **Vòng 1:** kiểm từng dữ kiện kỹ thuật với code và gói thật.
- **Vòng 2:** kiểm xem đã phủ hết yêu cầu chưa, các phần có mâu thuẫn nhau không, và các tình huống ngoài đời.

Cả hai vòng đều tìm ra lỗi thật, và các lỗi đó đã được sửa vào thiết kế.

## 1. Vì sao phải đổi

Hiện CaramOS đưa thay đổi lên máy bằng 3 đường:
- **Chỉ có lúc dựng ISO:** 6 hook (khoảng 1.200 dòng), 320 file đè và `packages.txt`. Máy đã cài sẽ không bao giờ nhận được, trừ khi viết thêm một migration làm lại đúng việc đó.
- **104 migration:** chạy một lần trên mỗi máy, và chạy cả lúc dựng ISO.
- **Gói vá +caramos trên PPA.**

Hệ quả:
- **Máy mới và máy cũ lệch nhau.**
- **47 chỗ vá hoặc đè lên file của gói khác** (Cinnamon, Nemo, mintreport...). Mint cập nhật là có thể lặng lẽ mất bản vá.
- **Muốn biết một máy đang ở trạng thái nào** phải đọc 104 migration theo thứ tự.
- **Lên Mint 27 thì 1 migration hỏng và 17 cái phải sửa.**

## 2. Yêu cầu của anh và mục tiêu

Anh yêu cầu:
- làm lại cách làm để phát hành dễ hơn;
- PHẢI: máy cũ chạy bình thường;
- PHẢI: cập nhật bình thường;
- PHẢI: chạy được trên máy Mint 22 hoặc 27, cài một cái là chuyển luôn sang CaramOS;
- PHẢI: dựng ISO thành công;
- phân tích xem còn phải pass những gì nữa.

**Mục tiêu:**
- Mọi thay đổi chỉ còn một dạng là gói .deb.
- Cùng bộ gói dùng để dựng ISO, cập nhật máy cũ, và chuyển máy Mint sang CaramOS.
- Sau này đường lên CaramOS 2.0 trên Mint 27 dùng lại đúng bộ gói đó.

**Không làm:**
- Bỏ nền Mint.
- Đổi kênh phát hành App Center.
- Thiết kế lại giao diện. Bản 1.6.0 có kế hoạch riêng.

**Coi là thất bại nếu:**
- ghi đè lựa chọn của người dùng;
- dpkg hỏi người dùng giữa chừng, hoặc cập nhật dở dang;
- có máy cũ (kể cả 1.0.x) không lên được bản mới;
- Mint cập nhật làm mất phần của CaramOS;
- làm hỏng công cụ của Mint (mintupgrade, Software Sources, Driver Manager);
- gỡ gói xong máy hỏng;
- caramos-ota ngừng chạy, vì đó là đường duy nhất để gửi bản sửa.

## 3. Cách làm đã chọn

Anh đã đồng ý cách gộp:
1. Dựng gói một lần cho cả hai nền, noble (Mint 22) và resolute (Mint 27).
2. Thử trên ISO mới và trên máy Mint chuyển sang trước.
3. Sau đó mới bàn giao máy 1.x bằng một bước OTA. Bước này được thử trên VM dựng từ mọi ISO cũ và được phát dần.
4. Bản 2.0 trên Mint 27 dùng lại chính bộ gói đó.

## 4. Thiết kế

### 4.1 Các gói

Tất cả nằm trong một gói nguồn `caramos-desktop`, ở `packages/caramos-desktop/`.

- **`caramos-desktop-cinnamon` / `-xfce` (gói meta).** Cài gói này là máy thành CaramOS. Nó chỉ bắt buộc những thứ CaramOS không thể thiếu:
  - `mint-meta`, các gói cấu hình, gói nhận diện, caramos-ota, fcitx5 và Lotus.
  - Các app (VLC, Flameshot...) chỉ ở dạng "khuyên cài" như Mint vẫn làm. Nhờ vậy người dùng gỡ một app sẽ không kéo theo gỡ cả CaramOS.
  - Gói meta tự từ chối khi cài nhầm bản, ví dụ cài bản Cinnamon lên máy MATE.
- **`caramos-settings-common`.** Cấu hình chung:
  - các file cấu hình nhỏ trong `/etc` (apt, sysctl, sudoers, lightdm, polkit, systemd);
  - một file mặc định gsettings duy nhất, đặt tên `zz_` để thắng file của Mint;
  - danh sách mở file mặc định, các file `.desktop` thay thế;
  - các file "adjustments" theo cơ chế của Mint;
  - bộ chạy bước theo từng người dùng (mục 4.3);
  - bảng checksum dùng để nhận lại file cũ (mục 4.5).
- **`caramos-settings-cinnamon`:**
  - cấu hình mặc định của Cinnamon;
  - Cinnamenu và các applet hook 0170 đang tải lúc dựng, nay đóng sẵn vào gói, ghim đúng bản đã test;
  - các bản vá Cinnamon còn lại (mục 4.4).
- **`caramos-settings-xfce`.** Cấu hình mặc định của Xfce, đi qua `61caramos-xfce` đang có sẵn và đã chạy đúng hôm nay.
- **`caramos-branding`:**
  - Plymouth, GRUB, hình nền, logo, màn đăng nhập;
  - font và theme hook 0100 đang tải từ GitHub (Tela, Bibata, Be Vietnam Pro), nay đóng sẵn vào gói, vì Launchpad không có mạng lúc dựng;
  - tên hệ điều hành (mục 4.1.1).

**4.1.1 Tên hệ điều hành** (`os-release`, `lsb-release`, `/etc/linuxmint/info`, `/etc/issue`):
- Gói nhận diện chỉ "chuyển hướng" các file này sang file do caramos-ota ghi.
- caramos-ota vẫn ghi số phiên bản CaramOS mỗi lần cập nhật, như hiện nay.
- Các dòng mintupgrade cần (`CODENAME`, `EDITION`, `UBUNTU_CODENAME`) giữ nguyên.
- Khi Mint ra bản nhỏ (22.3 lên 22.4), caramos-ota đọc mã bản mới của Mint và ghi lại ngay.
- `GRUB_DISTRIBUTOR` giữ giá trị `CaramOS` như hôm nay, để máy dual-boot không bị đổi mục khởi động.

**4.1.2 caramos-ota trên máy dựng bằng gói.** Hôm nay caramos-ota từ chối chạy nếu thiếu `/etc/caramos-release` và sổ migration, mà hai thứ này chỉ migration mới tạo ra. Vì vậy gói cấu hình chung sẽ tạo `/etc/caramos-release`, và đánh dấu sẵn mọi migration là "đã có gói thay".

**4.1.3 Cách gói mới tới máy.** Các gói mới được thêm vào danh sách `OWN_APPS` của OTA ngay từ giai đoạn 2. Gói đi đường OTA và theo cơ chế phát dần. Không dựa vào cập nhật hệ thống chạy nền, vì người dùng có thể tắt nó.

**4.1.4 File caramos-ota đang có** vẫn nằm trong caramos-ota suốt đời 1.x. Chúng tự thành vô hiệu khi máy đã có gói mới, nhờ vậy máy chưa bàn giao vẫn chạy đủ. Chỉ lên 2.0 mới dời chúng đi.

### 4.2 Mỗi loại thay đổi đi đường nào

- **File của mình:** cho vào gói, đặt trong `/usr/share/caramos/`. Chỗ nào cần đường dẫn trong `/etc` thì đặt symlink. dpkg không "đóng băng" symlink, Mint cũng làm như vậy.
- **File của gói khác,** ưu tiên theo thứ tự:
  1. Đặt một file thay thế ở thư mục được đọc trước.
  2. Dùng cơ chế adjustments của Mint, cho logo, âm thanh và mục menu. Mint tự áp lại sau mỗi lần cập nhật. Mình thêm phần áp lại khi bộ icon cập nhật, vì Mint thiếu chỗ này.
  3. Viết applet riêng thay vì vá applet của Mint.
  4. Cuối cùng mới vá code: dpkg ghi nhận bản vá, tự áp lại khi Cinnamon cập nhật, và tự dùng file gốc nếu bản vá không còn khớp. Không còn kiểu sửa thẳng file mà dpkg không biết.
- **Giá trị mặc định:**
  - Chỉ dùng một file mặc định gsettings. Không dùng `gsettings set` để đặt mặc định nữa.
  - Các khóa hiện nằm trong cơ sở dữ liệu dconf hệ thống (`/etc/dconf/db/local.d/00–03`) dời sang file mặc định đó. Bước bàn giao gỡ các file cũ này.
  - Việc cập nhật dconf chạy ở lần khởi động sau, không bao giờ chạy trong phiên đang mở, vì Cinnamon sẽ crash.
- **Cài đặt riêng của người dùng đã có:** dùng bộ chạy bước theo người dùng (mục 4.3).
- **Cài và gỡ app:** gói meta lo phần cài. Phần gỡ xem mục 4.6.
- **Dịch vụ và timer:** cho vào gói.
- **Sửa dữ liệu một lần:** một bước trong bộ chạy theo người dùng, hoặc script của gói chỉ chạy khi nâng từ bản cũ.
- **Việc chỉ làm lúc dựng ISO:** giữ ở bước dựng ISO (mục 4.7).
- **28 mục đã lỗi thời:** bỏ.

### 4.3 Bộ chạy bước theo người dùng

Hiện 42 migration ghi vào cài đặt riêng của người dùng. Giá trị mặc định mới không bao giờ tới được người đã có giá trị riêng, nên cần bộ chạy này:

- **Mỗi bước chỉ đổi một giá trị khi nó còn đúng mặc định cũ của CaramOS.** Người dùng đã tự chỉnh thì giữ nguyên.
- **Danh sách "mặc định cũ" được sinh tự động** từ các migration và các ISO cũ, không viết tay.
- **Thời điểm chạy:** lúc đăng nhập, trước khi desktop hiện lên, qua hook `96caramos-login-actions` đang có. Dựng lại panel đang chạy sẽ làm hỏng panel, nên không chạy sau khi desktop đã lên.
- **Tài khoản mới hoặc máy cài mới:** đánh dấu "đã xong hết" ngay, vì đã nhận mặc định mới.
- **Tài khoản đã có:** lúc bàn giao chỉ được đánh dấu tới đúng bước mà migration cũ đã làm. Hàng đợi việc chờ chạy theo người dùng, bộ chạy xử lý ở lần đăng nhập sau.
- **Không bao giờ tự đổi giao diện mới cho máy cũ.** Anh đã quyết ngày 15/12: máy cũ chỉ được mời sang giao diện mới, không bị chuyển.
- **Cơ chế khóa cài đặt cho phòng máy:** hiện CaramOS chưa có, nên không nằm trong việc này.

### 4.4 Bản vá Cinnamon

6 bản vá code Cinnamon, cùng các chỗ sửa Nemo và mintreport, là phần dễ gãy nhất. Chính phần này hỏng trên Mint 27.

Tôi quyết:
- Cái gì chuyển được thành applet riêng thì chuyển.
- Cái còn lại vá theo kiểu có dpkg ghi nhận (mục 4.2).
- Thêm một bước kiểm tra trong CI: áp thử mọi bản vá vào Cinnamon mới nhất của Mint, báo đỏ ngay khi không khớp. Hôm nay bản vá hỏng thì bị bỏ qua trong im lặng.

Không dựng lại Cinnamon bản riêng: mỗi lần Mint ra bản mới sẽ đè mất, mà ghim lại thì chặn mất bản sửa lỗi của Mint.

### 4.5 Bàn giao máy 1.x

**Trước bàn giao:** máy chạy như hôm nay. Migration chạy theo thứ tự từ bất kỳ bản nào, kể cả 1.0.x.

**Bước bàn giao** là migration cuối cùng. Thứ tự:
1. **Máy đã có gói cấu hình chung thì thoát ngay.** Nhờ vậy ISO mới không chạy nó.
2. **Kiểm nhóm phát dần và dung lượng ổ.** Chưa tới lượt hoặc thiếu chỗ thì báo "chờ", kèm lý do.
3. **Cài gói meta, không kéo theo các app "khuyên cài",** để app người dùng đã gỡ không quay lại. Các gói nhận lại file mà migration đã ghi:
   - **Ngoài `/etc`:** dpkg ghi đè. Nội dung giống hệt nên người dùng không thấy gì.
   - **Trong `/etc`, đúng bản CaramOS đã ghi** (khớp checksum): đổi tên file cũ, gói đặt file mới vào, rồi xóa file cũ. Nếu bị ngắt giữa chừng thì trả file cũ về chỗ, không bao giờ để thiếu file.
   - **Trong `/etc`, người dùng đã sửa:** để nguyên, ghi log.
4. **Gỡ các file dconf cũ của CaramOS,** hẹn cập nhật dconf ở lần khởi động sau.
5. **Đánh dấu trạng thái cho từng tài khoản.**

**Kết quả mới "chờ".** Hôm nay một migration lỗi thì OTA ngừng tự thử lại. Nay thêm kết quả "chờ":
- không tính là lỗi, không báo người dùng, lần kiểm sau thử lại;
- luôn kèm lý do: chưa tới lượt, không liên lạc được máy chủ, gói chưa lên PPA (Launchpad từng chậm 14 giờ), PPA bị tắt, gói bị giữ, apt đang bận, overlayroot, thiếu chỗ;
- người dùng tự bấm "Cập nhật ngay" thì bỏ qua lượt phát dần, nhưng các điều kiện khác vẫn kiểm.

**Thứ tự phát hành:** đưa gói `caramos-desktop` lên trước. Khi nó đã Published mới đưa caramos-ota có bước bàn giao, giống luật plugin-trước-caramos-ota hôm nay.

**Sau bàn giao:**
- Không viết migration mới nữa.
- Migration nào viết trong lúc chuyển thì đi cùng gói thay thế của nó, và không chạy trên máy đã dùng gói.

### 4.6 Chuyển máy Mint sang CaramOS

- **Một thao tác, đúng như anh muốn:** tải một gói nhỏ `caramos-convert` từ trang CaramOS rồi mở nó. Gói tự thêm PPA, rồi cài gói meta đúng bản (Cinnamon hoặc Xfce).
- **Hỗ trợ:** mọi Mint 22.x (đều trên noble) và Mint 27. Bản khác (Mint cũ hơn, LMDE, MATE) bị từ chối, có thông báo rõ.
- **Không đụng tới `mint-meta`,** vì mintupgrade cần nó.
- **App:** máy Mint chuyển sang giữ nguyên app đang có. Việc gỡ bớt app của Mint (LibreOffice, Thunderbird...) chỉ làm trên ISO.
- **Tài khoản đã có trên máy Mint cũng đổi sang giao diện CaramOS** (anh quyết, Q1). Trước khi đổi, máy lưu lại cài đặt Mint của từng tài khoản vào `~/.local/share/caramos/before-caramos/`, để trả lại giao diện cũ được khi cần (tôi quyết).

### 4.7 Dựng ISO

Cách dựng mới:
1. Giải nén ISO Mint.
2. Thêm kho gói vừa dựng.
3. Cài gói meta.
4. Làm các bước chỉ dành cho ISO:
   - menu khởi động trên USB, nhãn đĩa;
   - phiên live;
   - nén squashfs khối 128K;
   - danh sách gói gỡ sau khi cài;
   - bản vá trình cài đặt;
   - gỡ app Mint;
   - locale, giờ, tên máy;
   - biên dịch sẵn `vi_VN`.
5. Đóng gói lại.

Các hook co lại chỉ còn những bước trên. File đè đi vào gói. AGENTS.md, CONTRIBUTING.md và Makefile được cập nhật cùng lúc.

### 4.8 Phiên bản cho hai nền

- **Hậu tố phiên bản:** gói cho noble mang `~24.04.1`, gói cho resolute mang `~26.04.1`, theo hướng dẫn của Launchpad. Đã kiểm thứ tự so sánh phiên bản.
- **Gói giống hệt nhau trên hai nền:** đưa lên noble một lần, rồi chép sang resolute.
- **Khóa "chỉ chạy trên noble" của caramos-ota** nằm ở 2 chỗ: `release.py` và 104 manifest. Cả hai được nới thành "noble hoặc resolute".

### 4.9 Phát hành sau này

1. Sửa gói.
2. Tăng số phiên bản (một script cho mọi gói).
3. Mở PR. CI chạy test, lintian, piuparts, dựng thử như Launchpad cho cả hai nền, và kiểm bản vá.
4. Merge.
5. Đưa lên PPA.
6. Tăng dần tỷ lệ phát.
7. Dựng ISO khi cần.

Không còn viết migration, không còn mỗi thay đổi phải làm hai nơi.

## 5. Những gì phải pass

**5 điều anh yêu cầu:**

| # | Điều kiện | Cách kiểm |
|---|---|---|
| M1 | Phát hành dễ hơn | So danh sách bước phát hành trước và sau. Chạy thử một lần phát hành giả. |
| M2 | Máy cũ chạy bình thường | VM từ ISO 1.0.12, 1.3.x, 1.5.2 và 1.5.4.x, cả Cinnamon lẫn Xfce. Có máy đã chỉnh cài đặt riêng, có một máy dual-boot UEFI với Windows. So trạng thái trước và sau bàn giao. Công cụ Mint vẫn chạy. |
| M3 | Cập nhật bình thường | Cùng bộ VM, đi đúng đường OTA tự động. Có lần cắt điện giữa chừng. Không hỏi gì, không dở dang, lần cập nhật sau vẫn tới. |
| M4 | Cài một cái là Mint 22/27 thành CaramOS | VM Mint 22.0, 22.3 và 27, có máy đang dùng PPA khác, có tài khoản đã chỉnh. Kết quả giống máy cài từ ISO CaramOS. caramos-ota chạy được. Thử cả trường hợp bị từ chối. |
| M5 | Dựng ISO thành công | CI dựng ISO từ gói. Khởi động BIOS, UEFI và Secure Boot. Chạy phiên live, cài không cần mạng, đăng nhập lần đầu. Kết quả giống ISO cũ. |

**14 điều tôi thêm:**

| # | Điều kiện |
|---|---|
| A1 | Máy kẹt ở bản rất cũ (1.0.12, 1.3.3) vẫn lên được bản mới qua OTA. |
| A2 | Lựa chọn của người dùng giữ nguyên: panel, hình nền, theme, lựa chọn Tùy biến (kể cả khi trùng mặc định cũ), app đã gỡ không quay lại. |
| A3 | Mint cập nhật (Cinnamon, artwork, mintsystem, icon, nâng bản nhỏ 22.x) không xóa mất phần của CaramOS. |
| A4 | Gỡ một app rồi chạy autoremove không gỡ mất CaramOS. Gỡ hẳn gói CaramOS thì máy vẫn là Mint chạy tốt. Thử trên cả noble và resolute. |
| A5 | Launchpad dựng được cho cả hai nền. |
| A6 | Script của gói có test tự động, không cần root: nhận file cũ, bị ngắt giữa chừng, gỡ gói. |
| A7 | Máy 2 GB không nặng hơn, không khởi động lâu hơn. |
| A8 | Phòng máy vẫn chạy: Veyon, nhiều tài khoản, tự đăng nhập. Hai máy nhân bản từ một ảnh phải rơi vào hai nhóm phát dần khác nhau. |
| A9 | App Center, Tùy biến và Góp ý & Trợ giúp không bị ảnh hưởng. |
| A10 | Đường lên Mint 27 và 2.0 dựng được (giai đoạn sau). |
| A11 | Lỗi thì sửa được bằng OTA sau, vì caramos-ota không phụ thuộc gói mới. |
| A12 | **Phát dần:** 5%, rồi 25%, rồi 100%. Máy được chia nhóm theo mã máy cộng địa chỉ MAC, không gửi đi đâu. Hiện OTA chưa có cơ chế này. |
| A13 | **Theo dõi:** lần báo "máy đang hoạt động" thêm trạng thái bàn giao (chờ + lý do / xong / lỗi + lý do). Không gửi đường dẫn, tên người dùng hay log. Cần anh đồng ý (Q3). |
| A14 | Chạy trên máy thật trước khi phát rộng: `caramos-real`, vài máy tình nguyện, một phòng máy. |

Mọi chỗ khác biệt mà người dùng nhìn thấy được trong lúc so sánh đều phải được anh OK trong PR trước khi merge.

## 6. Các giai đoạn

Mỗi giai đoạn chỉ xong khi các điều kiện của nó xanh và PR đã merge. Trước giai đoạn 4, máy người dùng không nhận gì, ngoài các bản phát hành thường ở bước 4.1.

- **Mốc phát hành (anh quyết, Q2):** 1.6.0 vẫn ra theo cách migration cũ. Cách mới tới máy người dùng ở **1.7.0**, chính là bản bàn giao. Vì vậy gói ở giai đoạn 2 phải chứa cả những gì migration của 1.6.0 ghi.
- **Giai đoạn 0 – Kiểm tra trước:**
  - kiểm biến môi trường của phiên Cinnamon;
  - làm công cụ chụp và so trạng thái máy;
  - xem số máy theo từng phiên bản.
- **Giai đoạn 1 – Khung gói và CI:** gói gần rỗng; script phiên bản, lintian, test script gói, dựng thử cho hai nền, kiểm bản vá.
- **Giai đoạn 2 – Đổ nội dung vào gói theo từng mảng:** nhận diện, Xfce, Cinnamon, phần chung. Sinh bảng checksum và danh sách mặc định cũ. Ra bản caramos-ota "H_seed": chạy được trên máy dựng bằng gói, nhận cả noble lẫn resolute, có `OWN_APPS`. ISO dựng từ gói phải giống ISO cũ.
- **Giai đoạn 3 – Chuyển máy Mint:** gói `caramos-convert`, thử trên Mint 22.x.
- **Giai đoạn 4 – Bàn giao máy 1.x:**
  1. Ra trước, qua các bản thường: kết quả "chờ", phát dần, theo dõi.
  2. Làm bước bàn giao.
  3. Chạy hết bộ VM, rồi máy thật.
  4. Phát 5%, 25%, 100%. Tôi đề xuất mỗi nấc ít nhất 3 ngày, chỉ đi tiếp khi không còn báo lỗi nào chưa rõ nguyên nhân. Anh có thể chỉnh.
  5. Ngừng viết migration, sau khi anh quyết xử lý máy không bàn giao được (Q4).
- **Giai đoạn 5 – Mint 27:** sửa 17 chỗ, dựng gói resolute, chuyển máy Mint 27, ISO CaramOS 2.0.
- **Giai đoạn 6 – Nâng máy 1.x lên 2.0:** thiết kế riêng.

## 7. Rủi ro

- **Bảng checksum thiếu một bản file cũ.** File đó được coi là người dùng đã sửa nên giữ nguyên. An toàn nhưng không được cập nhật nữa. Có log để bản sau bổ sung. Đặt mặc định trong `/usr/share` sau symlink cũng giảm số file dính chuyện này.
- **Bước bàn giao chạm mọi máy.** Đã có phát dần, kết quả "chờ", theo dõi, VM rồi máy thật trước, và caramos-ota độc lập để luôn gửi được bản sửa.
- **Bản vá Cinnamon** vẫn cần sửa theo từng bản Cinnamon. CI báo đỏ trước khi phát, không còn hỏng lặng lẽ trên máy người dùng.
- **Hai nền làm thời gian CI tăng gần gấp đôi** cho phần gói.
- **Việc lớn, kéo dài nhiều tuần.** Trong thời gian đó, bản sửa cho 1.x vẫn đi bằng migration.

## 8. Anh đã quyết (19/12)

- **Q1: có đổi.** Tài khoản đã có trên máy Mint cũng nhận giao diện CaramOS. Trước khi đổi, máy lưu lại bản sao cài đặt Mint.
- **Q2: 1.6.0 làm theo cách cũ.** Cách mới ra ở 1.7.0.
- **Q3: đồng ý** thêm trạng thái bàn giao vào báo cáo hằng ngày.
- **Q4: theo đề xuất của tôi**, trừ khi anh muốn khác. Từ 1.7.0 ngừng migration cho mọi máy. Máy không bàn giao được không bị bỏ mặc:
  1. **Máy tự sửa được thì tự sửa rồi thử lại.** Thiếu chỗ thì dọn cache apt và kernel cũ, như nút dọn dẹp của Update Center. Apt bận hay Launchpad chậm thì chỉ việc chờ.
  2. **Cần người dùng thì hỏi người dùng.** Update Center hiện thông báo nói rõ nguyên nhân, kèm một nút nếu làm được. Ví dụ PPA bị tắt thì có nút "Bật lại nguồn cập nhật CaramOS" (hỏi mật khẩu quản trị). Gói bị giữ thì chỉ rõ gói nào và cách gỡ giữ.
  3. **Trong lúc chờ, máy vẫn chạy bình thường** ở trạng thái 1.x cuối cùng, và vẫn nhận cập nhật bảo mật của Ubuntu/Mint, vì đường này không cần PPA.
  4. **Báo cáo cho biết bao nhiêu máy kẹt ở lý do nào.** Nếu nhiều máy kẹt, lúc đó anh quyết có làm bản sửa riêng hay không.

## 8a. Các câu hỏi cũ (đã trả lời ở trên)

- **Q1.** Máy Mint đang dùng cài CaramOS lên: tài khoản đã có trên máy có đổi sang giao diện CaramOS (panel, theme, Start menu) không? Hay giữ giao diện Mint, chỉ tài khoản mới mới có giao diện CaramOS?
- **Q2.** Bản 1.6.0 (giao diện mặc định mới) chọn cách nào?
  - Làm thẳng theo gói: 1.6.0 chậm lại tới khi xong giai đoạn 2.
  - Ra theo migration trước rồi chuyển sau: nhanh hơn, nhưng phần giao diện phải làm hai lần.

  Cần trả lời trước giai đoạn 2.
- **Q3.** Có đồng ý thêm trạng thái bàn giao vào lần báo "máy đang hoạt động" hằng ngày, và sửa dòng chữ báo cho người dùng biết những gì được gửi đi không? Không có nó thì chỉ biết có lỗi khi người dùng tự báo.
- **Q4.** Máy mãi không bàn giao được (tự tắt PPA, giữ gói, ổ quá đầy) thì xử lý thế nào?
  - (a) Tiếp tục nhận bản sửa 1.x theo kiểu migration tới khi có 2.0.
  - (b) Hiện thông báo nhờ người dùng sửa nguyên nhân.
  - (c) Để nguyên.

## 9. Để người làm tự quyết

- Cách xếp file trong từng gói.
- Tên các bước của bộ chạy theo người dùng.
- Định dạng của công cụ so trạng thái.
- Bản vá nào chuyển được thành applet riêng.
- Thứ tự các mảng trong giai đoạn 2.
