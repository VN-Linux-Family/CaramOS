# CaramOS thành gói .deb: tiêu chí nghiệm thu và bộ test QA

Ngày 19/12/2026, đã cập nhật sau vòng soát 3 (đối chiếu với code và với rootfs của ISO 1.5.4). Đi kèm bản thiết kế `design.md` (bản tiếng Việt: `design.vi.md`), cùng thư mục. Các mã M1–M5, A1–A14, các mục 4.x và "giai đoạn" (GĐ) đều theo bản thiết kế.

Tài liệu này gồm:
1. quy ước;
2. môi trường test;
3. công cụ;
4. tiêu chí nghiệm thu từng điều kiện, có ngưỡng đo được;
5. test case theo từng mảng;
6. điều kiện để xong mỗi giai đoạn;
7. bảng truy vết từ điều kiện tới test case.

## 1. Quy ước

**Mã test case:** `TC-<mảng>-<số>`. Các mảng:

| Mã | Mảng |
|---|---|
| PKG | Dựng gói |
| MS | Script của gói |
| DEF | Mặc định |
| ID | Nhận diện |
| CIN | Bản vá Cinnamon |
| RUN | Bộ chạy theo người dùng |
| HO | Bàn giao |
| OTA | Cập nhật |
| ROL | Phát dần |
| REP | Báo cáo |
| CONV | Chuyển máy Mint |
| ISO | Dựng ISO |
| MINT | Mint cập nhật |
| LAB | Phòng máy |
| APP | App khác |
| PERF | Hiệu năng |
| BOOT | Khởi động / dual-boot |
| REL | Quy trình phát hành |
| REG | Hồi quy tính năng cũ |

**Mức ưu tiên:**
- **P0:** phải qua, không có ngoại lệ.
- **P1:** phải qua. Muốn bỏ qua thì anh phải đồng ý trong PR, ghi rõ lý do.
- **P2:** nên qua. Lỗi thì ghi lại và sửa ở bản sau.

**Loại test:**
- **Tự động (CI):** chạy trong PR checks, mỗi PR đều chạy.
- **VM:** chạy trên VM libvirt theo quy trình hiện có: tạo VM, chụp snapshot, chạy, trả snapshot. Bước nào chạy trong VM thì chạy bằng script chép vào VM (`vm-dev.sh run` / `vmcheck.sh`), không gõ lệnh thẳng qua ssh.
- **Máy thật:** `caramos-real` và các máy tình nguyện.
- **Tay:** người nhìn và đánh giá, ví dụ so ảnh chụp màn hình.

**Kết quả của mỗi lần chạy** được ghi vào `docs/caramos-1.7-packages/qa-runs/<ngày>-<giai đoạn>.md`, gồm: mã TC, môi trường, kết quả (qua / lỗi / bỏ qua kèm lý do), log, ảnh chụp.

**Mức lỗi:**

| Mức | Nghĩa | Hệ quả |
|---|---|---|
| S1 – nghiêm trọng | Máy không khởi động, không đăng nhập được, caramos-ota hỏng, mất dữ liệu hay mất cài đặt người dùng, dpkg dở dang không tự sửa được. | Dừng phát hành, hạ tỷ lệ phát về 0. |
| S2 – nặng | Một tính năng chính hỏng (gõ tiếng Việt, panel, cập nhật), hoặc giao diện sai rõ ràng. | Không được nới tỷ lệ phát. |
| S3 – vừa | Sai lệch nhỏ nhìn thấy được, có cách khắc phục. | Ghi lại, sửa ở bản sau. Anh quyết có chặn hay không. |
| S4 – nhẹ | Chữ, log, thẩm mỹ nhỏ. | Ghi lại. |

## 2. Môi trường test

### 2.1 VM CaramOS đã cài (cho M2, M3, A1, A2)

Mỗi VM được cài sạch từ đúng ISO, rồi cập nhật tới trạng thái ghi trong bảng. Chụp snapshot `qa-base` trước mọi test.

| VM | Nguồn | Bản | Trạng thái |
|---|---|---|---|
| QA-C-1012 | ISO 1.0.12 Cinnamon | không cập nhật (giống máy kẹt) | sạch |
| QA-C-133 | ISO 1.3.3 Cinnamon | không cập nhật (máy kẹt 1.3.3) | sạch |
| QA-C-152 | ISO 1.5.2 Cinnamon | cập nhật tới 1.6.x mới nhất | sạch |
| QA-X-152 | ISO 1.5.2 Xfce | cập nhật tới 1.6.x mới nhất | sạch |
| QA-C-154 | ISO 1.5.4 Cinnamon | cập nhật tới 1.6.x mới nhất | **đã chỉnh** (2.4) |
| QA-X-154 | ISO 1.5.4 Xfce | cập nhật tới 1.6.x mới nhất | **đã chỉnh** (2.4) |
| QA-C-160 | ISO 1.6.0 Cinnamon | 1.6.x mới nhất | sạch, có chọn giao diện Tùy biến |
| QA-X-160 | ISO 1.6.0 Xfce | 1.6.x mới nhất | sạch |
| QA-C-DUAL | Windows 10 + ISO 1.5.4 Cinnamon, UEFI + Secure Boot | 1.6.x mới nhất | dual-boot |
| QA-X-2G | ISO 1.6.0 Xfce, 2 GB RAM, 2 nhân | 1.6.x mới nhất | máy yếu |

### 2.2 VM có tình huống đặc biệt (cho HO, ROL)

Mỗi VM dưới đây là bản sao của QA-C-154 hoặc QA-X-154, rồi đặt thêm tình huống:

| VM | Tình huống | Cách tạo |
|---|---|---|
| QA-PPA-OFF | Nguồn PPA CaramOS bị tắt | Tắt trong Software Sources. |
| QA-HOLD | Một gói cần thiết bị giữ | `apt-mark hold fcitx5` |
| QA-DISK | Ổ còn dưới ngưỡng trống | Ghi một file lớn tới khi còn dưới ngưỡng `DISK` của OTA. |
| QA-ECRYPT | Một tài khoản có thư mục nhà mã hóa (ecryptfs), không đăng nhập lúc bàn giao | `ecryptfs-migrate-home` cho tài khoản thứ hai. |
| QA-MULTI | 5 tài khoản: 2 sạch, 2 đã chỉnh, 1 chưa đăng nhập lần nào | `adduser` |
| QA-LAB30 | 30 tài khoản học sinh, mỗi tài khoản đã đăng nhập ít nhất một lần | script `adduser` + đăng nhập tự động lần lượt |
| QA-BOTH | Máy Cinnamon cài thêm Xfce | `apt install xfce4`; có 2 tài khoản, mỗi tài khoản dùng một desktop. |
| QA-2D | Tài khoản dùng phiên cinnamon2d | Chọn phiên ở màn đăng nhập. |
| QA-ETC | Người dùng đã sửa tay một file CaramOS trong `/etc` | Sửa `/etc/sysctl.d/` hoặc một drop-in lightdm của CaramOS. |
| QA-CLONE-A / -B | Hai máy nhân bản từ một ảnh: cùng `/etc/machine-id`, khác MAC | `virt-clone` giữ nguyên đĩa, đổi MAC. |
| QA-OFFLINE | Máy tắt mạng 2 tháng rồi bật lại | Snapshot ở 1.5.4, đặt đồng hồ VM về sau 60 ngày. |
| QA-OTHERPPA | Có thêm PPA khác và Flatpak | Thêm 1 PPA phổ biến, cài 1 Flatpak. |

### 2.3 VM Mint gốc (cho M4, CONV)

| VM | ISO | Trạng thái |
|---|---|---|
| QA-M220-C | Mint 22.0 Cinnamon | cập nhật hết |
| QA-M221-X | Mint 22.1 Xfce | cập nhật hết |
| QA-M222-C | Mint 22.2 Cinnamon | cập nhật hết |
| QA-M223-C | Mint 22.3 Cinnamon | **đã chỉnh**: panel, theme, hình nền khác mặc định; có PPA khác; có Flatpak |
| QA-M223-X | Mint 22.3 Xfce | sạch, 2 tài khoản |
| QA-M223-UEFI | Mint 22.3 Cinnamon, UEFI + Secure Boot, dual-boot với Windows 10 | sạch |
| QA-M27-C | Mint 27 Cinnamon | sạch |
| QA-M27-X | Mint 27 Xfce | đã chỉnh |
| QA-M223-MATE | Mint 22.3 MATE | để test bị từ chối |
| QA-LMDE | LMDE 7 | để test bị từ chối |
| QA-M21 | Mint 21.3 (jammy) | để test bị từ chối |

### 2.4 Bộ "đã chỉnh" chuẩn

Áp lên mọi VM ghi "đã chỉnh", bằng script `qa-customise.sh`, để lần nào cũng giống hệt nhau.

**Cinnamon:**
- đổi hình nền sang một ảnh riêng;
- đổi theme sang Mint-Y-Dark-Aqua;
- bỏ 1 applet khỏi panel, thêm applet "Weather";
- đổi vị trí panel sang cạnh trên;
- ghim thêm 2 app vào taskbar;
- đổi phím tắt chụp màn hình;
- đổi font giao diện sang cỡ 11;
- tắt lịch âm trong đồng hồ;
- gỡ VLC.

**Xfce:**
- đổi hình nền, theme, cỡ panel (36 px), vị trí panel;
- bỏ plugin đồng hồ CaramOS;
- đổi phím tắt;
- gỡ VLC.

**Cả hai:**
- đặt Firefox làm app mở PDF trong `mimeapps.list`;
- đổi thứ tự bộ gõ Fcitx;
- thêm một mục tự khởi động riêng.

Sau khi áp, script chụp golden-state (3.1) và lưu thành `user-choices.json`: danh sách mọi giá trị người dùng đã chọn. Đây là danh sách phải giữ nguyên ở A2.

### 2.5 Máy thật

- **`caramos-real`:** máy của anh, CaramOS Cinnamon, HD 520, mem=4G. Chỉ đọc qua ssh. Mọi thao tác cài đặt trên máy này do anh tự chạy hoặc anh cho phép từng lần.
- **3 máy tình nguyện:** 1 Cinnamon, 1 Xfce, 1 máy yếu 2–4 GB.
- **1 phòng máy:** tối thiểu 1 máy giáo viên + 3 máy học sinh, có Veyon, có tự đăng nhập.

### 2.6 Môi trường CI

- **Chạy script gói không cần root:** `fakeroot dpkg --root=<dir> --admindir=<dir>/var/lib/dpkg --force-not-root --force-script-chrootless` (mục 3.2).
- **piuparts** trong container resolute, với chroot noble và resolute, thêm `--extra-repo` của Mint (zena/adrien) và PPA.
- **Dựng giống Launchpad cho từng nền** (`launchpad-like-build.sh`): không mạng, không gi, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`.
- **lintian** của noble và resolute.
- **Dựng ISO** trong Docker (quy trình hiện có, không cần sudo).

## 3. Công cụ test cần làm (GĐ0)

### 3.1 `qa-golden` – chụp và so trạng thái máy

**Lệnh `qa-golden capture <tên>`** chạy trong VM bằng root, rồi lần lượt bằng từng tài khoản, và lưu một thư mục gồm:

- **Gói:**
  - `dpkg-query -W -f '${Package} ${Version} ${Status}\n'`;
  - `apt-mark showmanual` / `showhold`;
  - `dpkg-divert --list`.
- **File hệ thống:**
  - sha256 của mọi file trong `/etc` (trừ `shadow`, `gshadow`, `machine-id`, khóa ssh, `NetworkManager/system-connections`);
  - sha256 của mọi file trong `/usr/share/caramos*`, `/usr/share/glib-2.0/schemas/*.override`, `/usr/share/cinnamon` (các file JS đã vá), `/usr/share/linuxmint/adjustments`, `/etc/xdg`, `/usr/share/applications`, `/usr/local/share/applications`.
- **Nhận diện:** `/etc/os-release`, `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/linuxmint/info`, `/etc/caramos-release`, `/etc/issue`, `/etc/issue.net`, `/etc/default/grub` và `grub.d`.
- **Dịch vụ:** `systemctl list-unit-files --state=enabled`, user units, các file autostart.
- **Từng người dùng:**
  - `dconf dump /`;
  - mọi kênh xfconf (`xfconf-query -c <kênh> -lv`);
  - `~/.config/mimeapps.list`, `~/.config/autostart/`, `~/.config/fcitx5/profile`;
  - danh sách applet Cinnamon và cấu hình của chúng (`~/.config/cinnamon/spices`);
  - stamp của bộ chạy theo người dùng.
- **Ảnh chụp:** màn hình sau đăng nhập 30 giây, ở 1366x768 và 1920x1080.
- **Khởi động:** `efibootmgr -v`, `os-prober`, `grub.cfg` (chỉ các dòng menuentry).
- **Đo đạc:** RAM theo cách đo đã thống nhất (MemTotal − MemAvailable, 60 giây sau đăng nhập), thời gian khởi động (`systemd-analyze` và thời điểm desktop hiện lên).

**Lệnh `qa-golden diff <a> <b> --allow <file>`** so hai lần chụp:
- Mọi khác biệt không nằm trong danh sách cho phép (`--allow`) đều bị coi là lỗi.
- Danh sách cho phép được commit cùng PR, mỗi dòng có lý do.
- Khác biệt người dùng nhìn thấy được thì cần anh OK.
- So ảnh chụp: tính tỷ lệ điểm ảnh khác. Trên 0,5% thì đưa người xem.

### 3.2 `ms-harness` – test script gói không cần root

Viết bằng pytest. Mỗi lần test:
1. Dựng một thư mục gốc giả với dpkg admindir trống.
2. Cài các gói giả, ví dụ một gói giả làm chủ file `/etc/foo`.
3. Đặt file cũ, giống như migration đã ghi.
4. Cài gói thật bằng `fakeroot dpkg --root`.
5. Kiểm kết quả.

Có thể chèn lỗi giữa chừng (biến môi trường `QA_FAIL_AT=preinst|unpack|postinst`) để test đường hủy (abort).

### 3.3 `qa-report-sniff` – xem báo cáo gửi đi

Chạy trong VM: chặn yêu cầu của `stats.py` qua một proxy cục bộ, lưu nội dung gửi đi để kiểm.

### 3.4 `qa-rollout-sim` – mô phỏng phát dần

Một máy chủ giả trả về tỷ lệ phát dần (dùng chung với `vm-dev.sh`), có thể giả lập máy chủ không trả lời.

## 4. Tiêu chí nghiệm thu từng điều kiện

Mỗi điều kiện chỉ đạt khi mọi tiêu chí bên dưới đều đúng.

**M1 – Phát hành dễ hơn**
1. Một thay đổi về cấu hình hay giao diện chỉ phải sửa ở **một** chỗ, trong `packages/caramos-desktop/`. Không còn hook, overlay hay migration nào cần sửa kèm.
2. Danh sách bước phát hành 1.7.x **ngắn hơn** danh sách của 1.6.x. Cả hai danh sách được viết ra trong `docs/release-process.md` để so.
3. Một script duy nhất tăng phiên bản mọi gói CaramOS và sinh changelog cho cả hai nền.
4. Chạy thử một lần phát hành giả, từ sửa một file mặc định tới khi gói nằm trên một PPA thử: xong trong **dưới 30 phút** công người, không tính thời gian chờ Launchpad.

**M2 – Máy cũ chạy bình thường**
1. Mọi VM ở 2.1 và 2.2 sau bàn giao: khởi động được, đăng nhập được, desktop hiện lên trong thời gian quy định ở A7.
2. `qa-golden diff` trước và sau bàn giao: không có khác biệt nào ngoài danh sách cho phép.
3. Các tính năng hồi quy REG-01 tới REG-15 đều qua.
4. mintupgrade (tới bước kiểm kho, không nâng thật), Software Sources và Driver Manager mở được và chạy.
5. Máy dual-boot: mục khởi động của Windows và CaramOS giữ nguyên tên và thứ tự.

**M3 – Cập nhật bình thường**
1. Bàn giao chạy qua đường OTA tự động, không có người bấm, không có câu hỏi dpkg nào.
2. Sau bàn giao: `dpkg --audit` rỗng, không gói nào ở trạng thái dở dang.
3. Cắt điện ở 4 thời điểm (trước giải nén, giữa giải nén, giữa postinst, giữa bước đánh dấu): lần khởi động sau, máy tự hoàn tất trong lần kiểm OTA tiếp theo, không cần người.
4. Bản phát hành gói tiếp theo sau bàn giao (1.7.1 thử) tới máy qua `OWN_APPS`, theo đúng tỷ lệ phát dần.
5. Cập nhật hệ thống chạy nền (Ubuntu/Mint) vẫn chạy sau bàn giao.
6. `caramos-ota --check` trả về thành công, Update Center mở được, thông báo chạy được.

**M4 – Cài một cái là Mint thành CaramOS**
1. Trên mọi VM Mint được hỗ trợ (2.3), người dùng chỉ cần mở một file `caramos-convert`, nhập mật khẩu một lần.
2. Sau khi chuyển và khởi động lại: `qa-golden diff` so với một máy cài từ ISO CaramOS cùng nền và cùng bản **không có khác biệt** ngoài danh sách cho phép. Danh sách này có các app người dùng đã cài và dữ liệu riêng.
3. Mọi tài khoản đã có trên máy mang giao diện CaramOS.
4. Mỗi tài khoản có bản sao cài đặt Mint trong `~/.local/share/caramos/before-caramos/`, và trả lại được giao diện cũ từ bản sao này.
5. `caramos-ota --check` thành công. mintupgrade, Software Sources và Driver Manager chạy.
6. Mint MATE, LMDE và Mint 21: bị từ chối với thông báo rõ, máy không bị thay đổi gì (`qa-golden diff` rỗng).

**M5 – Dựng ISO thành công**
1. CI dựng được ISO Cinnamon và Xfce từ gói, cho noble (và resolute ở GĐ5), không lỗi.
2. ISO khởi động được bằng BIOS, UEFI và UEFI + Secure Boot. Phiên live lên tới desktop.
3. Cài **không có mạng** thành công. Lần đăng nhập đầu đúng giao diện CaramOS.
4. `qa-golden diff` giữa máy cài từ ISO mới và máy cài từ ISO dựng kiểu cũ cùng bản: không có khác biệt ngoài danh sách cho phép.
5. Kích thước ISO không tăng quá 3% so với ISO dựng kiểu cũ.
6. `caramos-ota --check` thành công ngay sau cài.

**A1 – Máy rất cũ vẫn lên được.** QA-C-1012 và QA-C-133 đi hết chuỗi OTA tới 1.7.0, bàn giao xong, đạt M2.

**A2 – Giữ lựa chọn của người dùng.** Với mọi VM "đã chỉnh", mọi giá trị trong `user-choices.json` không đổi sau bàn giao. VLC đã gỡ không quay lại. Lựa chọn Tùy biến giữ nguyên, kể cả khi lựa chọn đó trùng mặc định cũ.

**A3 – Mint cập nhật không xóa mất CaramOS.** Sau mỗi lần cập nhật giả lập (MINT-01 tới MINT-06), `qa-golden diff` chỉ có các thay đổi của gói Mint, không mất gì của CaramOS.

**A4 – Gỡ an toàn**
1. Gỡ một app được "khuyên cài" rồi chạy `apt autoremove`: không gỡ mất gói CaramOS nào.
2. Gỡ hẳn các gói CaramOS: piuparts qua trên noble và resolute. Không còn diversion nào. Máy khởi động và đăng nhập được như Mint thường.

**A5 – Launchpad dựng được.** Cả hai nền dựng giống Launchpad trong CI thành công. Lần tải lên PPA thật dựng thành công cả hai nền.

**A6 – Script gói có test tự động.** Toàn bộ MS-xx chạy trong CI, đều qua.

**A7 – Máy yếu không chậm hơn.** Trên QA-X-2G và `caramos-real`, lấy trung vị của 3 lần khởi động:
- RAM sau đăng nhập tăng **không quá 5 MiB**;
- thời gian từ bật máy tới desktop tăng **không quá 2 giây**;
- bộ chạy theo người dùng khi đã cập nhật đủ chạy **dưới 200 ms**.

**A8 – Phòng máy chạy.** Đạt LAB-01 tới LAB-05.

**A9 – App khác không ảnh hưởng.** Test của App Center (chạy qua env-run.sh), Tùy biến và Góp ý & Trợ giúp đều qua. APP-01 tới APP-05 qua.

**A10 – Đường lên Mint 27.** Ở GĐ5: M4 và M5 qua trên resolute.

**A11 – Sửa được bằng OTA sau.** HO-14 qua: một bản sửa gửi bằng OTA tới được máy có bàn giao lỗi.

**A12 – Phát dần.** Đạt ROL-01 tới ROL-08.

**A13 – Theo dõi.** Đạt REP-01 tới REP-06.

**A14 – Máy thật.** Bàn giao trên `caramos-real`, 3 máy tình nguyện và 1 phòng máy ở nấc 5%:
- không có lỗi S1 hay S2;
- người dùng ở các máy đó xác nhận không thấy gì khác lạ sau 3 ngày.

## 5. Test case

Định dạng: **Mã** (mức ưu tiên · loại · giai đoạn) Tên. Sau đó là môi trường / điều kiện trước, các bước, kết quả mong đợi.

### 5.1 PKG – Dựng gói

- **TC-PKG-01** (P0 · CI · GĐ1) Dựng giống Launchpad trên noble.
  - Bước: chạy `launchpad-like-build.sh` với nguồn `caramos-desktop` và chroot noble.
  - Mong đợi: dựng thành công, ra đủ 6 gói nhị phân, không truy cập mạng (chạy trong namespace không có mạng).
- **TC-PKG-02** (P0 · CI · GĐ1) Như PKG-01, cho resolute.
- **TC-PKG-03** (P0 · CI · GĐ1) lintian.
  - Mong đợi: không có lỗi (E:). Cảnh báo (W:) nào còn lại thì có override kèm lý do trong `debian/*.lintian-overrides`.
- **TC-PKG-04** (P0 · CI · GĐ1) Thứ tự phiên bản.
  - Bước: `dpkg --compare-versions` cho các cặp: bản noble mới < bản resolute cùng số < bản không hậu tố; bản 1.6.x hiện tại < bản noble đầu tiên của 1.7.0.
  - Mong đợi: đúng hết.
- **TC-PKG-05** (P1 · CI · GĐ1) Script tăng phiên bản.
  - Bước: chạy script với `1.7.0`.
  - Mong đợi: mọi gói CaramOS cùng lên phiên bản mới, changelog có mục cho noble (`~24.04.1`) và resolute (`~26.04.1`), không sửa file nào ngoài changelog và file phiên bản.
- **TC-PKG-06** (P0 · CI · GĐ1) Gói meta.
  - Bước: đọc `Depends` / `Recommends`.
  - Mong đợi: app nằm ở `Recommends`, không nằm ở `Depends`. `Depends` có `caramos-ota (>= H_seed)`, không có vòng phụ thuộc (kiểm bằng `apt-get -s install` trên chroot).
- **TC-PKG-07** (P0 · CI · GĐ2) Không phụ thuộc mạng lúc dựng.
  - Bước: tìm trong `debian/rules` và script dựng các lệnh `curl`, `wget`, `git clone`.
  - Mong đợi: không có. Font, theme và applet đều đã đóng sẵn vào gói, có file giấy phép trong `debian/copyright`.
- **TC-PKG-09** (P0 · VM · GĐ2) Purge mọi gói CaramOS.
  - Mong đợi: `dpkg-divert --list` không còn mục nào của CaramOS, `os-release` là bản Mint gốc, máy khởi động và đăng nhập được như Mint thường.
- **TC-PKG-10** (P0 · CI · GĐ2) caramos-ota độc lập.
  - Mong đợi: `caramos-ota` không có `Depends` hay `Recommends` vào `caramos-desktop*`. Gỡ meta xong, `caramos-ota --check` vẫn chạy.
- **TC-PKG-11** (P0 · CI · GĐ2) Không trùng file với caramos-ota.
  - Mong đợi: không đường dẫn nào nằm trong cả gói `caramos-ota` lẫn một gói `caramos-desktop` (so `dpkg-deb -c`). Không có `/etc/xdg/caramos-xfce` dưới dạng symlink trong gói nào.
- **TC-PKG-08** (P1 · tay · GĐ2) Tải lên PPA thật cho cả hai nền. Gói arch:all giống nhau được chép từ noble sang resolute. Mong đợi: cả hai Published.

### 5.2 MS – Script của gói (chạy bằng ms-harness)

- **TC-MS-01** (P0 · CI · GĐ2) Nhận file ngoài `/etc` không có chủ.
  - Điều kiện trước: đặt sẵn `/usr/share/caramos/x` với đúng nội dung của gói.
  - Mong đợi: cài thành công, file thuộc gói, nội dung không đổi.
- **TC-MS-02** (P0 · CI · GĐ2) Nhận file trong `/etc` có checksum đã biết.
  - Điều kiện trước: đặt file có checksum nằm trong bảng.
  - Mong đợi: sau khi cài, file là bản của gói, không có `.dpkg-dist`, không có `.caramos-adopt`, không có câu hỏi nào khi chạy với `--force-confdef --force-confold`.
- **TC-MS-03** (P0 · CI · GĐ2) File trong `/etc` người dùng đã sửa.
  - Điều kiện trước: checksum không có trong bảng.
  - Mong đợi: file người dùng giữ nguyên, có `.dpkg-dist`, có một dòng log `adopt: kept user file <đường dẫn>`, không có câu hỏi.
- **TC-MS-04** (P0 · CI · GĐ2) Hủy lúc preinst (`QA_FAIL_AT=preinst`).
  - Mong đợi: file cũ vẫn ở đúng chỗ, nội dung không đổi.
- **TC-MS-05** (P0 · CI · GĐ2) Hủy giữa lúc giải nén.
  - Mong đợi: `postrm abort-install` trả file cũ về chỗ. Chạy `dpkg --configure -a` rồi cài lại thì thành công.
- **TC-MS-06** (P0 · CI · GĐ2) Hủy lúc postinst.
  - Mong đợi: gói ở trạng thái `half-configured`. `dpkg --configure -a` hoàn tất, không mất file.
- **TC-MS-07** (P0 · CI · GĐ2) Symlink trong `/etc` không phải conffile.
  - Mong đợi: `dpkg-query -W -f '${Conffiles}'` không chứa các symlink `/etc/xdg/xdg-cinnamon*`.
- **TC-MS-08** (P0 · CI · GĐ2) Chuyển hướng file và trigger.
  - Bước: cài gói giả làm chủ một file JS, cài `caramos-settings-cinnamon`, rồi nâng gói giả lên bản mới.
  - Mong đợi: `dpkg-divert --list` có mục chuyển hướng. Sau khi nâng, trigger áp lại bản vá vào file mới.
- **TC-MS-09** (P0 · CI · GĐ2) Bản vá không khớp.
  - Bước: nâng gói giả lên bản có nội dung làm bản vá không khớp.
  - Mong đợi: file đích là file gốc chưa vá, có log `patch: skipped <tên>, using upstream`, dpkg không lỗi.
- **TC-MS-10** (P0 · CI · GĐ2) Gỡ và purge.
  - Mong đợi: không còn chuyển hướng, file gốc trở về tên gốc, không còn file nào của CaramOS trong các thư mục của gói.
- **TC-MS-11** (P0 · CI · GĐ2) Chặn cài nhầm bản.
  - Điều kiện trước: `/etc/linuxmint/info` có `EDITION="MATE"`.
  - Mong đợi: preinst của `caramos-desktop-cinnamon` thoát lỗi với thông báo rõ, không gói nào được cài.
- **TC-MS-12** (P0 · CI · GĐ2) Tạo sổ migration.
  - Điều kiện trước: không có `migrations.json`, không có `/etc/caramos-release`.
  - Mong đợi: sau khi cài `caramos-settings-common`, cả hai file đều có. Mọi migration trong sổ được đánh dấu "đã có gói thay". Chạy `caramos-ota --check` trong thư mục gốc giả không báo lỗi sổ.
- **TC-MS-13** (P0 · CI · GĐ2) Đã có sổ thì không ghi đè.
  - Điều kiện trước: có sẵn `migrations.json` của một máy 1.6.
  - Mong đợi: sổ giữ nguyên nội dung.
- **TC-MS-14** (P0 · CI · GĐ2) Script của gói không gọi apt.
  - Bước: tìm trong mọi preinst, postinst, prerm, postrm, triggers.
  - Mong đợi: không có `apt`, `apt-get`, `apt-mark`. Việc đánh dấu cài thủ công do bên cài meta làm, và được kiểm ở HO-01, CONV-01, ISO-08: `apt-mark showmanual` có các gói settings, branding và caramos-ota.
- **TC-MS-15** (P0 · CI · GĐ2) Các file caramos-ota đang có.
  - Mong đợi: khi `caramos-settings-common` đã cài, `Xsession.d/85*` và `96*` của caramos-ota thoát ngay (không làm gì), các khóa trong `zz_caramos-ota.gschema.override` trùng giá trị với `zz_caramos.gschema.override` (không mâu thuẫn), và `/usr/share/caramos-ota/xfce` không còn được thư mục cấu hình Xfce trỏ tới. Khi chưa có thì mọi thứ chạy như cũ.
- **TC-MS-16** (P0 · CI · GĐ2) Bảng checksum và danh sách mặc định cũ đủ.
  - Bước: chạy lại script sinh bảng trên mọi ISO 1.0, 1.3, 1.5, 1.6 và mọi migration, so với bảng trong gói.
  - Mong đợi: với mỗi file `/etc` mà gói nhận, mọi checksum lịch sử đều có trong bảng. Danh sách "mặc định cũ" có mọi giá trị mà migration của 1.6.0 đặt.
- **TC-MS-17** (P0 · CI · GĐ2) piuparts.
  - Bước: install/purge trên chroot noble và resolute, có `--extra-repo` của Mint và PPA.
  - Mong đợi: qua. Sau purge không còn diversion.
- **TC-MS-18** (P0 · CI · GĐ2) Trả bản gốc vào file bị chuyển hướng.
  - Điều kiện trước: gói giả `base-files` có `/etc/issue` là conffile; file trên đĩa đã bị sửa thành nội dung CaramOS (giống máy 1.x).
  - Bước: cài `caramos-branding`.
  - Mong đợi: `/etc/issue.distrib` có md5 đúng bằng md5 dpkg ghi trong Conffiles của gói giả; `/etc/issue` là symlink tới `/etc/caramos/identity/issue`. Nâng gói giả lên bản mới (conffile đổi) với dpkg không có `--force-confold`: không có câu hỏi nào. Lặp lại với một bản gốc mà không bản tham chiếu nào khớp: file giữ nguyên, có log, không lỗi.
- **TC-MS-19** (P0 · CI · GĐ1) `$DPKG_ROOT`.
  - Mong đợi: mọi đường dẫn tuyệt đối trong script của gói đều đi qua `$DPKG_ROOT` (kiểm bằng script lint). Chạy cả bộ MS trong thư mục gốc giả không chạm file nào ngoài thư mục đó (kiểm bằng `strace -e trace=file` hoặc so mtime của `/etc` thật).

### 5.3 DEF – Mặc định

- **TC-DEF-01** (P0 · VM · GĐ2) Mặc định gsettings thắng file của Mint.
  - Bước: trên VM sạch đã cài gói, dùng tài khoản mới, đọc các khóa CaramOS đặt (theme, font, hình nền...).
  - Mong đợi: đúng giá trị CaramOS, không phải giá trị của `mint-artwork`.
- **TC-DEF-02** (P0 · VM · GĐ2) Mục riêng cho từng desktop.
  - Mong đợi: khóa đặt cho Cinnamon không ảnh hưởng phiên Xfce, và ngược lại (QA-BOTH).
- **TC-DEF-03** (P0 · VM · GĐ4) Cơ sở dữ liệu dconf hệ thống.
  - Bước: bàn giao trên QA-C-154 (bàn giao tự động, nên chạy lúc khởi động).
  - Mong đợi:
    - các file `local.d/00–03` của CaramOS không còn; có các file mới `local.d/50-caramos-*` thuộc gói;
    - phím tắt tùy chỉnh `custom0..2` vẫn có trong hệ thống: PrtSc, Super+Shift+S và phím clipboard chạy ở tài khoản mới và tài khoản cũ;
    - các khóa có schema giờ đến từ `zz_caramos.gschema.override` (`gsettings get` trả đúng giá trị ở tài khoản mới);
    - `dconf update` đã chạy trong lúc bàn giao, không có phiên nào mở (journal).
  - Lặp lại với một keyfile `00–03` đã sửa tay: file đó giữ nguyên, có log `adopt: kept user file`.
- **TC-DEF-04** (P0 · VM · GĐ4) Không chạy `dconf update` trong phiên đang mở.
  - Bước: bàn giao lúc đang có người đăng nhập Cinnamon.
  - Mong đợi: Cinnamon không crash (journal không có lỗi của cinnamon), `dconf update` chỉ chạy ở lần khởi động sau.
- **TC-DEF-05** (P0 · VM · GĐ2) Thư mục cấu hình Cinnamon.
  - Mong đợi: trong phiên Cinnamon, `XDG_DATA_DIRS` bắt đầu bằng `/usr/share/cinnamon`, và `XDG_CONFIG_DIRS` có `/etc/xdg/xdg-cinnamon`. Trong phiên cinnamon2d cũng vậy (QA-2D).
- **TC-DEF-06** (P0 · VM · GĐ2) Thư mục cấu hình Xfce.
  - Mong đợi: trên máy cài từ ISO mới, `XDG_CONFIG_DIRS` bắt đầu bằng `/usr/share/caramos/xfce`, rồi tới `/etc/xdg/xdg-xfce`. Trên máy 1.x đã bàn giao còn sót `/etc/xdg/caramos-xfce` (file đã sửa tay), thứ tự là `/usr/share/caramos/xfce`, `/etc/xdg/caramos-xfce`, `/etc/xdg/xdg-xfce`. Tài khoản mới nhận panel, Whisker và Thunar của CaramOS.
- **TC-DEF-07** (P1 · VM · GĐ2) File `.desktop` thay thế.
  - Mong đợi: các mục menu CaramOS ẩn hoặc đổi tên vẫn đúng, đọc từ thư mục thay thế chứ không sửa file của gói khác (kiểm bằng `debsums` của gói gốc: không có file bị đổi).
- **TC-DEF-08** (P1 · VM · GĐ2) Logo theo cơ chế adjustments của Mint.
  - Mong đợi: logo CaramOS hiện trong mọi bộ icon. Sau khi chạy `mintsystem` lại, logo vẫn là của CaramOS.

### 5.4 ID – Nhận diện

- **TC-ID-01** (P0 · VM · GĐ2) Nội dung các file nhận diện.
  - Mong đợi:
    - `/etc/os-release` có `NAME="CaramOS"`, `VERSION` đúng bản, `ID_LIKE` chứa `ubuntu`, `UBUNTU_CODENAME=noble`;
    - `/etc/linuxmint/info` có `CODENAME=zena` và `EDITION` đúng bản;
    - `/etc/lsb-release` có `DISTRIB_ID=CaramOS` và `DISTRIB_CODENAME=zena`;
    - `/etc/issue` và `/etc/issue.net` có chữ CaramOS và số phiên bản.
- **TC-ID-02** (P0 · VM · GĐ2) Chuyển hướng và symlink.
  - Mong đợi: `dpkg-divert --list` có đúng 5 mục: `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net`, `/etc/linuxmint/info`. Mỗi đường dẫn là symlink tới `/etc/caramos/identity/<tên>`. `/etc/os-release` vẫn là symlink gốc của base-files tới `../usr/lib/os-release`. `cat /etc/os-release` ra nội dung CaramOS.
- **TC-ID-03** (P0 · VM · GĐ2) caramos-ota không ghi xuyên qua symlink.
  - Bước: chạy một lần ghi phiên bản.
  - Mong đợi: các file trong `/etc/caramos/identity/` được thay bằng cách ghi file tạm rồi đổi tên (kiểm inode đổi). Symlink giữ nguyên.
- **TC-ID-04** (P0 · VM · GĐ2) mintupgrade nhận máy.
  - Bước: chạy phần kiểm phiên bản của mintupgrade (`VersionCheck`, chỉ đọc).
  - Mong đợi: qua, không báo "unknown version" hay "edition".
- **TC-ID-05** (P0 · VM · GĐ4) Bản gốc được trả lại trên máy 1.x.
  - Môi trường: QA-C-154 và QA-X-154 sau bàn giao (trên máy 1.x các file này đã bị CaramOS sửa từ lúc dựng ISO).
  - Mong đợi: `dpkg --verify base-files mint-info-<bản> ubuntu-system-adjustments` không báo file nào trong 6 file nhận diện và `50_linuxmint.cfg`. Chạy tay `apt install --reinstall base-files mint-info-<bản>` trong Terminal: không có câu hỏi nào, tên máy vẫn là CaramOS.
- **TC-ID-07** (P1 · VM · GĐ2) Mã bản Mint đến từ bảng của caramos-ota.
  - Bước: giả lập caramos-ota có bảng ghi một bản Mint mới cho noble, chạy một lần ghi phiên bản.
  - Mong đợi: `/etc/linuxmint/info` và `/etc/lsb-release` mang mã mới. Không có file `.distrib` nào bị đọc (log).
- **TC-ID-06** (P0 · VM · GĐ2) GRUB.
  - Mong đợi: có `/etc/default/grub.d/60_caramos.cfg` với `GRUB_DISTRIBUTOR="CaramOS"`. `50_linuxmint.cfg` trở về nội dung gốc (md5 khớp dpkg). `GRUB_DISTRIBUTOR` cuối cùng vẫn là `CaramOS`. `efibootmgr` vẫn có mục CaramOS cũ. Sau `update-grub` và cài lại `grub-efi-amd64-signed`, không có mục EFI mới.

### 5.5 CIN – Bản vá Cinnamon

- **TC-CIN-01** (P0 · CI · GĐ1) Áp thử mọi bản vá.
  - Bước: tải gói `cinnamon` mới nhất từ kho Mint (zena, và adrien ở GĐ5), áp mọi bản vá.
  - Mong đợi: mọi bản vá khớp. Bản nào không khớp thì CI đỏ, kèm tên bản vá.
- **TC-CIN-02** (P0 · VM · GĐ2) Bản vá có tác dụng.
  - Mong đợi: mỗi bản vá có một kiểm đo được, chạy bằng script trong VM qua `org.Cinnamon.Eval` hoặc ảnh chụp:
    - taskbar 3 vùng: icon app ghim cỡ 32 px, app đang chạy có chấm bên dưới (đọc kích thước actor);
    - khay hệ thống: thứ tự icon đúng danh sách của CaramOS (đọc thứ tự actor);
    - lịch âm: ô ngày 1/1 âm lịch của tháng hiện có chữ âm lịch đúng;
    - hình nền: trang Hình nền hiện tên CaramOS thay vì tên file;
    - mật khẩu (H-1200): gõ vào ô mật khẩu bằng Lotus, chuỗi preedit không hiện chữ rõ;
    - chỗ trống trên taskbar: có 10 cửa sổ mở thì các app ghim vẫn đủ chỗ, không bị đẩy ra ngoài (đọc vị trí actor).
- **TC-CIN-03** (P0 · VM · GĐ2) Cinnamon cập nhật.
  - Bước: cài một bản `cinnamon` mới hơn (dựng lại từ nguồn với số phiên bản tăng).
  - Mong đợi: trigger áp lại bản vá, Cinnamon khởi động bình thường, CIN-02 vẫn qua.
- **TC-CIN-04** (P0 · VM · GĐ2) Bản vá không khớp trên máy thật.
  - Bước: cài một `cinnamon` có file đã đổi làm bản vá không khớp.
  - Mong đợi: Cinnamon chạy với file gốc (không màn hình đen), journal có log bỏ qua bản vá.
- **TC-CIN-05** (P1 · VM · GĐ2) Applet của CaramOS (Cinnamenu, các applet Task17).
  - Mong đợi: chạy đúng, không phụ thuộc mạng lúc cài, không ghi vào thư mục applet của Mint.

### 5.6 RUN – Bộ chạy theo người dùng

- **TC-RUN-01** (P0 · VM · GĐ2) Tài khoản mới.
  - Bước: tạo tài khoản mới trên máy cài từ ISO mới, đăng nhập.
  - Mong đợi: stamp được ghi ở bước mới nhất, không bước nào chạy (log của bộ chạy), giao diện CaramOS đúng.
- **TC-RUN-02** (P0 · VM · GĐ4) Tài khoản đã có, sạch.
  - Mong đợi: sau bàn giao, `/var/lib/caramos/accounts.json` có uid của mọi tài khoản thật với chế độ `handover`. Ở lần đăng nhập sau, stamp được ghi bằng chính người dùng đó ở bước nền, không bước nào làm lại việc migration đã làm.
- **TC-RUN-03** (P0 · VM · GĐ4) Bước chỉ sửa giá trị còn là mặc định cũ.
  - Bước: thêm một bước thử đổi khóa X. Một tài khoản để X ở mặc định cũ, một tài khoản đã chỉnh X.
  - Mong đợi: tài khoản thứ nhất đổi, tài khoản thứ hai giữ nguyên.
- **TC-RUN-04** (P0 · VM · GĐ4) Lựa chọn Tùy biến trùng mặc định cũ.
  - Mong đợi: bộ chạy nhận ra đó là lựa chọn Tùy biến (trạng thái của Tùy biến) và không đổi.
- **TC-RUN-05** (P0 · VM · GĐ4) Hàng đợi theo người dùng.
  - Điều kiện trước: `QUEUE_DIR` có việc chờ cho một tài khoản.
  - Mong đợi: bàn giao (chạy bằng root) không chạm vào hàng đợi. Ở lần đăng nhập sau, việc chờ chạy trước, rồi mới tới đặt stamp và các bước, và tất cả chạy trước khi desktop lên.
- **TC-RUN-06** (P0 · VM · GĐ4) Thư mục nhà mã hóa (QA-ECRYPT).
  - Mong đợi: lúc bàn giao, thư mục nhà mã hóa chưa mở mà uid vẫn có trong `accounts.json`. Lần đăng nhập đầu sau bàn giao, tài khoản được coi là tài khoản cũ (stamp ở bước nền), giao diện không bị đổi sai.
- **TC-RUN-07** (P0 · VM · GĐ4) Nhiều tài khoản (QA-MULTI).
  - Mong đợi: mỗi tài khoản có stamp riêng do chính nó ghi (`stat` ra đúng uid). Tài khoản có trong `accounts.json` nhưng chưa đăng nhập lần nào được coi là tài khoản cũ. Tài khoản tạo sau bàn giao được coi là mới (stamp ở bước mới nhất).
- **TC-RUN-13** (P0 · VM · GĐ4) Root không ghi gì vào thư mục nhà.
  - Bước: tạo file mốc thời gian, bàn giao, rồi `find /home -newer <mốc> -user root`.
  - Mong đợi: không có kết quả nào.
- **TC-RUN-08** (P1 · VM · GĐ4) Hai desktop (QA-BOTH).
  - Mong đợi: tài khoản Cinnamon chạy các bước của Cinnamon, tài khoản Xfce chạy các bước của Xfce. Chuyển phiên không làm hỏng gì.
- **TC-RUN-09** (P0 · VM · GĐ2) Không có `dconf update` trong phiên.
  - Bước: theo dõi tiến trình suốt lúc đăng nhập (`auditctl` hoặc `execsnoop`).
  - Mong đợi: không có lần chạy `dconf update` nào.
- **TC-RUN-10** (P1 · VM · GĐ2) Tốc độ.
  - Mong đợi: khi đã cập nhật đủ, bộ chạy xong dưới 200 ms, đo trong log của nó.
- **TC-RUN-11** (P0 · VM · GĐ3) Chế độ chuyển máy Mint.
  - Mong đợi: `accounts.json` có các uid của máy Mint với chế độ `converted`. Lần đăng nhập đầu của mỗi tài khoản cũ: bản sao được ghi trước, rồi các khóa và kênh xfconf mà CaramOS đặt mặc định bị đặt lại, nên tài khoản mang giao diện CaramOS. Tài liệu và dữ liệu app không đổi (so sha256 của `~/Documents`, `~/.mozilla`). Lần đăng nhập sau không áp lại.
- **TC-RUN-12** (P1 · VM · GĐ3) Trả lại giao diện Mint.
  - Bước: chạy `caramos-restore-look` bằng tài khoản đó, đăng xuất rồi đăng nhập lại.
  - Mong đợi: `dconf dump /` và các kênh Xfce khớp với lúc trước khi chuyển (trừ các khóa Mint tự đổi khi đăng nhập, liệt kê trong danh sách cho phép).

### 5.7 HO – Bàn giao

Mọi test HO chạy qua đường OTA tự động trên VM, trừ khi ghi khác.

- **TC-HO-01** (P0 · VM · GĐ4) Bàn giao chuẩn.
  - Môi trường: QA-C-160 và QA-X-160.
  - Mong đợi: kết quả "xong", máy đạt M2, `qa-golden diff` sạch. Báo cáo hằng ngày gửi `version` là bản mới, không còn `wait`. `apt-mark showmanual` có các gói settings, branding và caramos-ota.
- **TC-HO-02** (P0 · VM · GĐ4) Đã có gói thì không chạy lại.
  - Bước: chạy bàn giao lần hai; rồi gỡ meta nhưng giữ `caramos-settings-common` và chạy lại; rồi gỡ cả hai và chạy lại.
  - Mong đợi: hai lần đầu thoát ngay, không gọi apt (log), kết quả "xong". Lần thứ ba bàn giao chạy lại và cài đủ.
- **TC-HO-03** (P0 · VM · GĐ4) Không chạy trong lúc dựng ISO.
  - Bước: dựng ISO từ gói, xem log của `ota_bootstrap`.
  - Mong đợi: bước bàn giao báo đã có gói rồi thoát, không truy cập PPA.
- **TC-HO-04** (P0 · VM · GĐ4) Chưa tới lượt phát dần.
  - Bước: đặt tỷ lệ phát 5%, máy ở nhóm 50.
  - Mong đợi: kết quả "chờ", lý do `rollout`. Không thông báo cho người dùng, không đánh dấu đã chạy, phiên bản không tăng, lần kiểm sau thử lại.
- **TC-HO-05** (P0 · VM · GĐ4) Máy chủ phát dần không trả lời.
  - Mong đợi: "chờ", lý do `rollout-unreachable`. Máy không tự coi là đã tới lượt. Đặt đồng hồ VM sau 14 ngày kể từ lúc máy thấy bản đó lần đầu: bàn giao chạy, kể cả khi máy chủ vẫn không trả lời.
- **TC-HO-06** (P0 · VM · GĐ4) Gói chưa Published.
  - Bước: bàn giao khi kho chưa có `caramos-desktop`.
  - Mong đợi: "chờ", lý do `not-published`. Khi gói lên kho, lần kiểm sau bàn giao xong.
- **TC-HO-07a** (P0 · VM · GĐ4) Thiếu chỗ, dọn được (QA-DISK với file lớn đặt trong cache apt).
  - Mong đợi: máy tự dọn cache apt và kernel cũ, rồi bàn giao xong trong cùng lần kiểm.
- **TC-HO-07b** (P0 · VM · GĐ4) Thiếu chỗ, dọn không đủ (QA-DISK với file lớn trong thư mục người dùng).
  - Mong đợi: "chờ", lý do `disk`. Update Center báo rõ cần giải phóng bao nhiêu MB. Xóa file đi thì lần kiểm sau bàn giao xong.
- **TC-HO-08** (P0 · VM · GĐ4) PPA bị tắt (QA-PPA-OFF).
  - Mong đợi (máy đã có bản caramos-ota mới, rồi PPA mới bị tắt): "chờ", lý do `ppa-disabled`. Update Center có thông báo và nút "Bật lại nguồn cập nhật CaramOS". Bấm nút, nhập mật khẩu, thì nguồn được bật, lần kiểm sau bàn giao xong.
- **TC-HO-08b** (P1 · VM · GĐ4) PPA bị tắt từ trước, máy không nhận được bản caramos-ota mới.
  - Bước: đăng một thông báo thử trên kênh thông báo, nhắm các bản cũ hơn 1.7.0.
  - Mong đợi: máy hiện thông báo có link hướng dẫn bật lại nguồn. Bật lại theo hướng dẫn thì máy cập nhật và bàn giao bình thường.
- **TC-HO-09** (P0 · VM · GĐ4) Gói bị giữ (QA-HOLD).
  - Mong đợi: "chờ", lý do `held`. Thông báo trong Update Center nêu đúng tên gói `fcitx5` và đúng lệnh `sudo apt-mark unhold fcitx5`. Chạy lệnh đó thì lần kiểm sau bàn giao xong.
- **TC-HO-10** (P1 · VM · GĐ4) Apt đang bận.
  - Bước: giữ khóa dpkg bằng một tiến trình khác lúc bàn giao.
  - Mong đợi: "chờ", lý do `apt-busy`, không thông báo.
- **TC-HO-11** (P1 · VM · GĐ4) overlayroot.
  - Mong đợi: "chờ", lý do `overlayroot`, không ghi gì xuống đĩa.
- **TC-HO-12** (P0 · VM · GĐ4) Người dùng bấm "Cập nhật ngay".
  - Mong đợi: bỏ qua lượt phát dần và bàn giao xong. Nếu thiếu chỗ hay PPA bị tắt thì vẫn bị chặn như HO-07 và HO-08.
- **TC-HO-13** (P0 · VM · GĐ4) Cắt điện (dùng `virsh destroy`) ở 4 thời điểm: trước giải nén, giữa giải nén, giữa postinst, giữa bước đánh dấu.
  - Mong đợi: mỗi lần, máy khởi động lại bình thường, đăng nhập được. Lần kiểm OTA sau tự hoàn tất. `dpkg --audit` rỗng. Không thiếu file nào trong `/etc` (so golden).
- **TC-HO-14** (P0 · VM · GĐ4) Sửa bằng OTA sau.
  - Bước: cố ý làm bàn giao lỗi (bản thử có lỗi), rồi gửi bản sửa với số phiên bản mới.
  - Mong đợi:
    - Bản lỗi không được thử lại tự động: `FAILED_BEFORE`, có thông báo lỗi cho người dùng.
    - Bản sửa có khóa cập nhật khác, vì `auto_update.py` so `update_key(update)` của bản đang có với bản đã lỗi. Nên lần kiểm tự động sau chạy bản sửa mà không cần người bấm. Bàn giao xong.
- **TC-HO-15** (P0 · VM · GĐ4) App đã gỡ không quay lại.
  - Môi trường: QA-C-154, đã gỡ VLC.
  - Mong đợi: sau bàn giao, VLC vẫn không có. Bàn giao cài với `--no-install-recommends` (xem log apt).
- **TC-HO-16** (P0 · VM · GĐ4) File `/etc` người dùng đã sửa (QA-ETC).
  - Mong đợi: file giữ nguyên, có `.dpkg-dist`, log có dòng `adopt: kept user file`, không có câu hỏi dpkg.
- **TC-HO-17** (P0 · VM · GĐ4) Máy tắt lâu (QA-OFFLINE).
  - Mong đợi: bật lại thì đi hết chuỗi cập nhật, bàn giao xong, đạt M2.
- **TC-HO-18** (P1 · VM · GĐ4) Có PPA khác và Flatpak (QA-OTHERPPA).
  - Mong đợi: bàn giao không đụng tới các nguồn đó. Flatpak vẫn chạy.
- **TC-HO-20** (P0 · VM · GĐ4) Máy bàn giao giống máy cài mới.
  - Bước: bàn giao QA-C-152, QA-X-152, QA-C-154 (trước khi áp bộ "đã chỉnh"), QA-X-154 (trước khi áp bộ "đã chỉnh"), rồi `qa-golden diff` với máy cài từ ISO 1.7.0 cùng bản.
  - Mong đợi: không có khác biệt ngoài danh sách cho phép. Kiểm cả phần giao diện của 1.6.0.
- **TC-HO-21** (P0 · VM · GĐ4) Không có file bị coi nhầm là người dùng sửa.
  - Môi trường: QA-C-1012, QA-C-133, QA-C-152, QA-C-160 sạch.
  - Mong đợi: log bàn giao không có dòng `adopt: kept user file` nào.
- **TC-HO-22** (P1 · VM · GĐ4) Máy đang "chờ" vẫn nhận cập nhật hệ thống.
  - Môi trường: QA-PPA-OFF.
  - Mong đợi: cập nhật hệ thống chạy nền vẫn nâng được gói Ubuntu/Mint.
- **TC-HO-23** (P0 · VM · GĐ4) Công cụ Mint sau bàn giao.
  - Mong đợi: phần kiểm của mintupgrade tới bước kiểm kho, Software Sources, Driver Manager đều mở và chạy.
- **TC-HO-24** (P0 · VM · GĐ4) Bàn giao chạy lúc khởi động.
  - Bước: lần cập nhật tự động diễn ra khi có người đang đăng nhập.
  - Mong đợi: bàn giao không chạy trong phiên; lý do chờ `in-use`; ở lần khởi động sau, bàn giao chạy trước màn đăng nhập (màn Plymouth), rồi máy vào màn đăng nhập bình thường. Chạy tay từ Update Center thì bàn giao chạy ngay và đề nghị khởi động lại.
- **TC-HO-25** (P0 · VM · GĐ4) Dọn file sót của CaramOS.
  - Mong đợi: sau bàn giao, file override `99_caramos` của overlay và các file của `/etc/xdg/caramos-xfce` có checksum đã biết không còn. File đã sửa tay vẫn còn, có log. `glib-compile-schemas` đã chạy, giá trị mặc định không đổi so với trước (golden).
- **TC-HO-19** (P0 · VM · GĐ4) Đánh dấu "đã có gói thay".
  - Mong đợi: sau bàn giao, chạy tiếp các migration mới hơn (bản thử) thì các migration đã được đánh dấu không chạy trên máy đã có gói.

### 5.8 OTA – Cập nhật

- **TC-OTA-01** (P0 · VM · GĐ4) Chuỗi từ 1.0.12 (QA-C-1012) tới 1.7.0. Mong đợi: đạt A1, bàn giao xong.
- **TC-OTA-02** (P0 · VM · GĐ4) Chuỗi từ 1.3.3 (QA-C-133). Mong đợi: như OTA-01.
- **TC-OTA-03** (P0 · VM · GĐ4) Từ 1.5.2, 1.5.4 và 1.6.x, cả hai bản. Mong đợi: như OTA-01.
- **TC-OTA-04** (P0 · VM · GĐ4) Bản sau bàn giao.
  - Bước: phát 1.7.1 thử, chỉ đổi một mặc định.
  - Mong đợi: tới máy qua `OWN_APPS`, theo tỷ lệ phát dần. Mặc định mới có hiệu lực với tài khoản chưa chỉnh khóa đó.
- **TC-OTA-05** (P0 · VM · GĐ2) Máy cài từ ISO dựng bằng gói nhận được bản gói tiếp theo qua OTA. Mong đợi: như OTA-04.
- **TC-OTA-06** (P0 · VM · GĐ4) Cập nhật hệ thống chạy nền vẫn chạy sau bàn giao. Mong đợi: có gói Ubuntu được nâng.
- **TC-OTA-07** (P0 · VM · GĐ4) "Chờ" không bị coi là lỗi.
  - Mong đợi: sau 3 lần kiểm liên tiếp đều "chờ", không có thông báo lỗi nào, trạng thái `FAILED_BEFORE` không được ghi.
- **TC-OTA-09** (P0 · VM · GĐ3) Máy Mint đã chuyển nhận bản gói tiếp theo qua OTA, theo tỷ lệ phát dần.
- **TC-OTA-08** (P1 · VM · GĐ5) Nới khóa codename.
  - Mong đợi: caramos-ota chạy trên Mint 27 đã chuyển. Manifest có cả noble và resolute.

### 5.9 ROL – Phát dần

- **TC-ROL-01** (P0 · CI · GĐ4) Nhóm ổn định.
  - Mong đợi: cùng machine-id và MAC thì luôn ra cùng một nhóm, qua 1.000 lần gọi và sau khởi động lại.
- **TC-ROL-02** (P0 · CI · GĐ4) Phân bố đều.
  - Bước: 10.000 cặp (machine-id, MAC) sinh với hạt giống cố định.
  - Mong đợi: mỗi nhóm 0–99 có 100 ± 40 máy, và kiểm định chi bình phương không bác bỏ phân bố đều ở mức 1%.
- **TC-ROL-03** (P0 · VM · GĐ4) Máy nhân bản (QA-CLONE-A, QA-CLONE-B).
  - Mong đợi: hai máy ra hai nhóm khác nhau. Lặp với 20 MAC: không quá 1 cặp trùng nhóm.
- **TC-ROL-04** (P0 · VM · GĐ4) Tăng tỷ lệ.
  - Bước: đổi 5% thành 25%.
  - Mong đợi: máy ở nhóm 0–4 vẫn tới lượt, máy ở nhóm 5–24 tới lượt từ lần kiểm sau, máy ở nhóm 25 trở lên vẫn "chờ".
- **TC-ROL-05** (P0 · VM · GĐ4) Mã nhóm không bị gửi đi. Mong đợi: trong nội dung bắt được bằng qa-report-sniff không có mã nhóm, machine-id hay MAC.
- **TC-ROL-06** (P1 · VM · GĐ4) Máy không có card mạng cố định (chỉ USB Wi-Fi).
  - Mong đợi: vẫn ra một nhóm ổn định qua các lần khởi động (dùng MAC cố định đầu tiên tìm được, hoặc chỉ machine-id nếu không có).
- **TC-ROL-07** (P1 · VM · GĐ4) Đặt tỷ lệ về 0% (dừng khẩn).
  - Mong đợi: máy chưa bàn giao dừng lại ở "chờ". Máy đã bàn giao không bị ảnh hưởng.
- **TC-ROL-09** (P0 · VM · GĐ4) Phát dần chặn cả việc tự cập nhật của caramos-ota và `OWN_APPS`.
  - Bước: đưa lên PPA thử một bản caramos-ota và một bản plugin Xfce mới, đặt tỷ lệ 5%, máy ở nhóm 50, chạy lần kiểm hằng ngày.
  - Mong đợi: cả hai gói giữ bản cũ, lý do `rollout`. Đặt 100% thì lần kiểm sau nâng cả hai.
- **TC-ROL-10** (P0 · VM · GĐ4) Cập nhật hệ thống chạy nền không lách phát dần.
  - Bước: như ROL-09, rồi chạy `caramos-ota --system-update`.
  - Mong đợi: không gói nào từ PPA CaramOS được nâng. Gói Ubuntu/Mint vẫn được nâng.
- **TC-ROL-08** (P1 · tay · GĐ4) Quy trình dừng khẩn được viết trong `docs/release-process.md`. Mong đợi: người khác làm theo được trong 5 phút.

### 5.10 REP – Báo cáo

- **TC-REP-01** (P0 · VM · GĐ4) Các trạng thái được báo đúng.
  - Bước: chạy qua các trạng thái "chờ" (từng lý do ở HO-04..11), "xong", và "lỗi" bằng cách cho preinst của gói thử thoát lỗi (biến `QA_FAIL_AT=preinst` trong gói thử), mã mong đợi `failed:dpkg`.
  - Mong đợi: báo cáo dùng trường `wait` đang có. Khi chờ, `wait` là mã lý do (`rollout`, `rollout-unreachable`, `not-published`, `ppa-disabled`, `held`, `disk`, `apt-busy`, `overlayroot`, `in-use`...). Khi lỗi, `wait` là `failed`. Khi xong, không có `wait` và `version` là bản mới. Không có trường mới nào khác.
- **TC-REP-02** (P0 · VM · GĐ4) Không có thông tin cá nhân.
  - Mong đợi: nội dung gửi đi chỉ có các trường đã liệt kê. Không có đường dẫn, tên người dùng, tên máy, IP nội bộ, log.
- **TC-REP-03** (P0 · VM · GĐ4) Dòng chữ trong `stats.conf` mô tả đúng những gì được gửi, kể cả các mã chờ mới.
- **TC-REP-04** (P0 · VM · GĐ4) `STATS=no`. Mong đợi: không gửi gì cả (qa-report-sniff rỗng).
- **TC-REP-05** (P1 · VM · GĐ4) Máy nhân bản: hai máy QA-CLONE gửi hai mã máy khác nhau.
- **TC-REP-06** (P1 · tay · GĐ4) Trang thống kê hiển thị số máy theo từng trạng thái và từng lý do.

### 5.11 CONV – Chuyển máy Mint

- **TC-CONV-01** (P0 · VM · GĐ3) Mint 22.3 Cinnamon đã chỉnh (QA-M223-C).
  - Bước: tải `caramos-convert` từ trang thử, bấm mở, nhập mật khẩu, khởi động lại.
  - Mong đợi: đạt M4 mục 1–5.
- **TC-CONV-02** (P0 · VM · GĐ3) Mint 22.3 Xfce có 2 tài khoản. Mong đợi: cả hai tài khoản nhận giao diện CaramOS, có bản sao.
- **TC-CONV-03** (P0 · VM · GĐ3) Mint 22.0, 22.1 và 22.2.
  - Mong đợi: trước khi xác nhận, người dùng được báo là máy sẽ nâng lên Mint 22.3 trước, kèm dung lượng tải ước tính. Sau khi chạy: kho Mint trỏ tới `zena`, Cinnamon 6.6 (`cinnamon --version`), rồi chuyển thành công, đạt M4.
- **TC-CONV-04** (P0 · VM · GĐ3) Mint MATE, LMDE và Mint 21.
  - Mong đợi: bị từ chối với thông báo tiếng Việt rõ ràng, không thêm PPA, không cài gì (`qa-golden diff` rỗng).
- **TC-CONV-05** (P0 · VM · GĐ3) App đang có.
  - Mong đợi: LibreOffice, Thunderbird và các app người dùng đã cài vẫn còn. Các app CaramOS khuyên cài được thêm vào.
- **TC-CONV-06** (P1 · VM · GĐ3) Có PPA khác và Flatpak. Mong đợi: vẫn chạy, nguồn của người dùng không bị đụng.
- **TC-CONV-07** (P0 · VM · GĐ3) Công cụ của Mint.
  - Mong đợi: Update Manager của Mint bị ẩn theo cách CaramOS đang làm, Software Sources, Driver Manager và kiểm phiên bản của mintupgrade đều chạy.
- **TC-CONV-08** (P1 · VM · GĐ3) Chạy lại `caramos-convert` lần hai. Mong đợi: báo đã là CaramOS, không làm gì.
- **TC-CONV-09** (P1 · VM · GĐ3) Mất mạng giữa chừng.
  - Mong đợi: báo lỗi rõ. Chạy lại khi có mạng thì xong. Không để máy nửa Mint nửa CaramOS mà không chạy được.
- **TC-CONV-11** (P0 · VM · GĐ3) Bản sao cài đặt Mint.
  - Mong đợi: mỗi tài khoản có `~/.local/share/caramos/before-caramos/` với `dconf dump /` và các kênh xfconf, chủ sở hữu đúng uid. Bản sao được ghi trước khi bất kỳ giá trị CaramOS nào được áp (so thời gian ghi và log). Tài khoản chưa từng đăng nhập không có bản sao, nhận thẳng giao diện CaramOS. Trả lại từ bản sao (RUN-12) khớp.
- **TC-CONV-12** (P0 · VM · GĐ3) Không đụng `mint-meta`.
  - Mong đợi: `apt-get -s dist-upgrade` không gỡ `mint-meta-*`. Không gói CaramOS nào `Conflicts` với một gói mà `mint-meta` phụ thuộc (kiểm bằng script đọc `Depends` của `mint-meta`).
- **TC-CONV-13** (P0 · VM · GĐ3) Cách `caramos-convert` chạy.
  - Mong đợi:
    - script của gói không gọi apt (MS-14); việc chuyển chạy trong một unit systemd riêng sau khi dpkg nhả khóa;
    - người dùng thấy tiến trình và kết quả;
    - `apt update` không báo lỗi `Signed-By` trùng sau khi chuyển;
    - keyring thuộc caramos-ota, `caramos-convert` đã bị gỡ hẳn (purge);
    - rút mạng giữa chừng: máy là Mint cộng nguồn PPA, mở lại gói thì chạy tiếp và xong.
- **TC-CONV-10** (P0 · VM · GĐ5) Mint 27 Cinnamon và Xfce. Mong đợi: như CONV-01 và CONV-02.

### 5.12 ISO – Dựng ISO

- **TC-ISO-01** (P0 · CI · GĐ2) Dựng ISO Cinnamon và Xfce từ gói. Mong đợi: thành công, có log từng bước.
- **TC-ISO-02** (P0 · VM · GĐ2) Khởi động BIOS, UEFI và UEFI + Secure Boot. Mong đợi: lên desktop live.
- **TC-ISO-03** (P0 · VM · GĐ2) Cài không có mạng (VM không có card mạng). Mong đợi: cài xong, khởi động vào máy đã cài, đăng nhập đúng giao diện.
- **TC-ISO-04** (P0 · VM · GĐ2) So golden giữa ISO mới và ISO dựng kiểu cũ cùng bản, cài rồi chụp. Mong đợi: đạt M5 mục 4.
- **TC-ISO-05** (P0 · VM · GĐ2) Trình cài đặt.
  - Mong đợi: hiện tên CaramOS (không phải Linux Mint), slideshow của CaramOS, gõ được tiếng Việt, bấm Thoát không crash.
- **TC-ISO-06** (P1 · CI · GĐ2) Thông số ISO.
  - Mong đợi: khối squashfs là 128K. Có `vi_VN` biên dịch sẵn. `filesystem.manifest-remove` có trình cài đặt. Các app Mint bị gỡ không có trong ISO. `casper/filesystem.manifest` được dựng lại từ image: có `caramos-ota` và `caramos-desktop-<bản>`, không có `rhythmbox` hay `thunderbird`. `filesystem.size` khớp với image.
- **TC-ISO-07** (P1 · CI · GĐ2) Kích thước ISO không tăng quá 3%.
- **TC-ISO-08** (P0 · VM · GĐ2) Máy vừa cài: `caramos-ota --check` thành công, sổ migration đã có, không migration nào chạy.
- **TC-ISO-09** (P2 · VM · GĐ2) Thời gian khởi động phiên live trên VM 2 GB không chậm hơn ISO kiểu cũ quá 5 giây.

### 5.13 MINT – Mint cập nhật

Mỗi test chạy trên máy đã bàn giao (từ QA-C-154 và QA-X-154), sau đó chụp golden và so.

- **TC-MINT-01** (P0 · VM · GĐ4) `cinnamon` lên bản mới. Mong đợi: CIN-03 qua.
- **TC-MINT-02** (P0 · VM · GĐ4) `mint-artwork` lên bản mới. Mong đợi: mặc định CaramOS vẫn thắng, hình nền và theme đúng.
- **TC-MINT-03** (P0 · VM · GĐ4) `mintsystem` lên bản mới, rồi khởi động lại. Mong đợi: logo, file nhận diện và các adjustments của CaramOS giữ nguyên.
- **TC-MINT-04** (P0 · VM · GĐ4) Một bộ icon (mint-y-icons) lên bản mới. Mong đợi: logo CaramOS có lại ngay sau trigger, không phải chờ khởi động lại.
- **TC-MINT-05** (P1 · VM · GĐ4) `base-files` của Ubuntu lên bản mới. Mong đợi: chuyển hướng `os-release` giữ nguyên, tên CaramOS giữ nguyên.
- **TC-MINT-06** (P1 · VM · GĐ4) Nâng bản nhỏ của Mint do caramos-ota điều khiển (giả lập: bảng mã Mint của caramos-ota trỏ tới một bản mới, kho Mint thử). Mong đợi: ID-07 qua, `dpkg --verify` sạch với các file nhận diện, máy chạy bình thường.

### 5.14 LAB – Phòng máy

- **TC-LAB-01** (P0 · VM · GĐ4) Veyon giáo viên và học sinh, sau bàn giao. Mong đợi: thấy màn hình học sinh, Demo "All screens", khóa màn hình được.
- **TC-LAB-02** (P0 · VM · GĐ4) Tài khoản học sinh tự đăng nhập. Mong đợi: tự đăng nhập vẫn chạy, không hỏi mật khẩu keyring.
- **TC-LAB-03** (P0 · VM · GĐ4) 30 tài khoản trên một máy (QA-LAB30). Mong đợi: bàn giao xong trong thời gian hợp lý (dưới 2 phút cho phần đánh dấu), mỗi tài khoản có stamp đúng.
- **TC-LAB-04** (P0 · VM · GĐ4) Máy nhân bản. Mong đợi: ROL-03 và REP-05 qua.
- **TC-LAB-05** (P1 · máy thật · GĐ4) Một phòng máy thật ở nấc 5%. Mong đợi: buổi học hôm sau chạy bình thường. Thầy cô xác nhận.

### 5.15 APP – App khác

- **TC-APP-01** (P0 · CI · GĐ2) Bộ test App Center (chạy qua env-run.sh, không dùng màn hình thật). Mong đợi: qua.
- **TC-APP-02** (P0 · VM · GĐ4) App Center cài rồi gỡ một app nằm trong "khuyên cài" của meta (VLC). Mong đợi: không gỡ mất meta, A4 mục 1 qua.
- **TC-APP-03** (P0 · VM · GĐ4) Tùy biến: đổi qua lại các giao diện sau bàn giao. Mong đợi: chạy đúng, bộ chạy theo người dùng không đổi lại lựa chọn.
- **TC-APP-04** (P1 · VM · GĐ4) Góp ý & Trợ giúp gửi được báo lỗi có log máy.
- **TC-APP-05** (P1 · VM · GĐ4) Update Center: danh sách cập nhật, cập nhật hệ thống, dọn dẹp, nút "Cập nhật ngay" đều chạy.

### 5.16 PERF – Hiệu năng

- **TC-PERF-01** (P0 · VM · GĐ2) RAM sau đăng nhập trên QA-X-2G, ISO mới so với ISO cũ. Mong đợi: tăng không quá 5 MiB (trung vị 3 lần).
- **TC-PERF-02** (P0 · VM · GĐ4) RAM và thời gian khởi động trước và sau bàn giao trên QA-X-2G. Mong đợi: đạt A7.
- **TC-PERF-03** (P1 · máy thật · GĐ4) Như PERF-02, trên `caramos-real`.
- **TC-PERF-04** (P1 · VM · GĐ2) Đăng nhập lần đầu của tài khoản mới không chậm hơn quá 1 giây.

### 5.17 BOOT – Khởi động và dual-boot

- **TC-BOOT-01** (P0 · VM · GĐ4) QA-C-DUAL sau bàn giao. Mong đợi: menu GRUB có đủ CaramOS và Windows, vào được cả hai. Mục EFI không đổi tên, không có mục mới.
- **TC-BOOT-02** (P0 · VM · GĐ4) Secure Boot bật. Mong đợi: vẫn khởi động được sau bàn giao và sau `update-grub`.
- **TC-BOOT-03** (P1 · VM · GĐ4) Plymouth hiện logo CaramOS lúc khởi động và lúc tắt máy.
- **TC-BOOT-04** (P0 · VM · GĐ3) Máy Mint UEFI chuyển sang CaramOS (QA-M223-UEFI).
  - Bước: chuyển, khởi động lại, rồi cài lại `grub-efi-amd64-signed` và `shim-signed`.
  - Mong đợi: có `/EFI/caramos` và mục NVRAM "CaramOS". Máy khởi động với Secure Boot bật. Menu GRUB có CaramOS và Windows, vào được cả hai. Mục cũ của Mint không làm hỏng việc khởi động. Xóa mục NVRAM "CaramOS" thì máy vẫn khởi động được (fallback).

### 5.18 REL – Quy trình phát hành

- **TC-REL-01** (P0 · tay · GĐ1) Viết và chạy thử danh sách bước phát hành mới. Mong đợi: đạt M1 mục 2–4.
- **TC-REL-02** (P0 · tay · GĐ4) Thứ tự tải lên.
  - Mong đợi: script phát hành từ chối tải caramos-ota có bước bàn giao khi `caramos-desktop` của bản đó chưa Published.
- **TC-REL-03** (P1 · tay · GĐ4) Tăng tỷ lệ phát qua 3 nấc, có ghi lại số liệu báo cáo ở mỗi nấc.

### 5.19 REG – Hồi quy tính năng cũ

Chạy trên máy sau bàn giao, và trên máy cài từ ISO mới. Mỗi test đều là P0, chạy trên VM.

| Mã | Kiểm |
|---|---|
| REG-01 | Gõ tiếng Việt bằng Lotus trong Firefox, LibreOffice, Terminal. Biểu tượng khay đúng sau đăng nhập. |
| REG-02 | Update Center mở, kiểm cập nhật, thông báo bản mới. |
| REG-03 | Control Center Xfce (bản C) mở mọi trang. |
| REG-04 | Phím chụp màn hình (PrtSc, Super+Shift+S). |
| REG-05 | Lịch sử clipboard. |
| REG-06 | Start Menu: tìm app bằng tiếng Việt có và không dấu, gõ tiếp không mất chữ. |
| REG-07 | Chuột phải trên desktop Xfce có New ▸ Folder. |
| REG-08 | In thử bằng máy in ảo. Hàng đợi in mở được. |
| REG-09 | Mở file Office bằng ONLYOFFICE hoặc LibreOffice đúng như cấu hình. |
| REG-10 | Khóa màn hình sau thời gian chờ mặc định (Cinnamon 15+5 phút, Xfce 10 phút). |
| REG-11 | Âm lượng sau khởi động đúng mức đã đặt. |
| REG-12 | Driver Check mở và quét được. |
| REG-13 | Hình nền, theme, con trỏ, font đúng của CaramOS ở tài khoản mới. |
| REG-14 | Thông báo từ kênh thông báo CaramOS hiện được. |
| REG-15 | Tắt máy và khởi động lại không treo. Không có service lỗi mới trong `systemctl --failed`. |

## 6. Điều kiện để xong từng giai đoạn

| Giai đoạn | Test phải qua | Ghi chú |
|---|---|---|
| GĐ0 | Có đủ công cụ ở mục 3. Chụp golden thử trên QA-C-160 và QA-X-160 chạy được. Kiểm biến `XDG_*` trong phiên Cinnamon và cinnamon2d hiện tại (phần đầu của DEF-05). | Có số liệu phân bố phiên bản thật. |
| GĐ1 | PKG-01..05, CIN-01, MS-19, REL-01 | Gói gần rỗng nhưng dựng và lint qua trên cả hai nền. |
| GĐ2 | Mọi P0 của PKG (kể cả PKG-06), MS, ID, CIN; DEF-01/02/05..08; RUN-01/09/10; mọi ISO; OTA-05; PERF-01; APP-01; REG (trên ISO mới) | ISO mới chưa phát cho người dùng. Có thể phát làm bản thử nếu anh muốn. |
| GĐ3 | Mọi P0 của CONV (trừ CONV-10), RUN-11, RUN-12, OTA-09, BOOT-04 | `caramos-convert` chưa công bố công khai trước khi anh duyệt. |
| GĐ4 trước 5% | Mọi P0 của HO, OTA (trừ OTA-08), ROL, REP, MINT, LAB (trừ LAB-05), APP, BOOT (trừ BOOT-04); DEF-03/04; RUN-02..08, RUN-13; ID-05; REL-02; PERF-02; REG (trên máy đã bàn giao); mọi P1 hoặc có anh đồng ý bỏ qua | Ở nấc 5% chạy A14 và LAB-05. |
| GĐ4 25% → 100% | REL-03 ghi số liệu mỗi nấc. Không có lỗi S1/S2 ở nấc trước, mọi `failed:` đều rõ nguyên nhân, ít nhất 3 ngày mỗi nấc | Anh có thể đổi nhịp. |
| GĐ5 | CONV-10, OTA-08, ISO-01..08 cho resolute, CIN-01 với kho adrien, PKG-02 và PKG-08 trên PPA thật | Đủ M4 và M5 trên resolute. |

**Người ký xong một giai đoạn:**
- Tôi: chạy test, ghi kết quả vào `docs/caramos-1.7-packages/qa-runs/`.
- Anh: xem bảng kết quả, ảnh chụp các khác biệt nhìn thấy được, rồi OK trong PR của giai đoạn đó.

## 7. Bảng truy vết

| Điều kiện | Test case |
|---|---|
| M1 | PKG-05, REL-01..03 |
| M2 | HO-01, HO-15, HO-16, HO-20, HO-21, HO-23, HO-24, HO-25, DEF-03, DEF-04, ID-05, RUN-13, OTA-01..03, REG-01..15, BOOT-01 |
| M3 | HO-04..14, HO-22, OTA-04..07, MS-04..06 |
| M4 | CONV-01..13, RUN-11, RUN-12, MS-11, ID-04, OTA-09, BOOT-04 |
| M5 | ISO-01..09, PKG-07, HO-20 (phần 1.6.0 trong gói) |
| A1 | OTA-01, OTA-02, HO-17, HO-21 |
| A2 | RUN-03, RUN-04, HO-15, HO-16, APP-03 |
| A3 | MINT-01..06, CIN-03, CIN-04, ID-05, ID-07, MS-18 |
| A4 | MS-10, MS-17, PKG-06, PKG-09, PKG-11, APP-02 |
| A5 | PKG-01, PKG-02, PKG-08 |
| A6 | MS-01..19 |
| A7 | PERF-01..04, RUN-10 |
| A8 | LAB-01..05, ROL-03, REP-05 |
| A9 | APP-01..05 |
| A10 | CONV-10, OTA-08, ISO-01..08 và CIN-01 chạy trên resolute (GĐ5) |
| A11 | HO-14, ROL-07, PKG-10 |
| A12 | ROL-01..10, HO-05 |
| A13 | REP-01..06 |
| A14 | LAB-05, PERF-03, nấc 5% của GĐ4 |
