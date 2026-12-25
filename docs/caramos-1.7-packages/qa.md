# CaramOS thành gói .deb: tiêu chí nghiệm thu và bộ test QA

Ngày 19/12/2026, cập nhật 20/12 sau vòng soát 4, lần soát lại sau đó (phần G của bài vòng 4) và các quyết định của anh ngày 20/12: 1.7.0 chỉ làm cho noble; 1.7.0 gộp nhánh, còn bàn giao máy 1.x ra ở bản 1.7.0.n (chốt 24/12: 1.7.0.2, vì 1.7.0.1 là bản vá đầu tiên); mọi bản dựng lên PPA thử trước, rồi đổi cùng ngày: tới 1.7.0 bản thử `caramos-desktop` lên PPA chính (2.7). Cập nhật tiếp ngày 21/12, sau rà soát vòng 5 và các quyết định của anh ngày 21/12. Cập nhật ngày 22/12, theo kế hoạch bộ máy của giai đoạn 4a (`plan-phase-4a-engine.md`): các chỗ sửa ghi 22/12/2026. Các test của Mint 27 đã chuyển sang nhánh `caramos-2.0` (cuối mục 6). Đi kèm bản thiết kế `design.md` (bản tiếng Việt: `design.vi.md`), cùng thư mục. Các mã M1–M5, A1–A14, các mục 4.x và "giai đoạn" (GĐ) đều theo bản thiết kế: GĐ4a là phát hành 1.7.0, GĐ4b là bàn giao 1.7.0.n.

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
- **CI hằng ngày:** chạy mỗi ngày trên `main` bằng một workflow có lịch, không chạy trên PR. Lỗi thì mở issue (CIN-01, ID-08).
- **VM:** chạy trên VM libvirt theo quy trình hiện có: tạo VM, chụp snapshot, chạy, trả snapshot. Bước nào chạy trong VM thì chạy bằng script chép vào VM (`vm-dev.sh run` / `vmcheck.sh`), không gõ lệnh thẳng qua ssh.
- **Máy thật:** `caramos-real` và các máy tình nguyện.
- **Tay:** người nhìn và đánh giá, ví dụ so ảnh chụp màn hình.

**Test ghi "GĐ4a, 4b"** chạy ở cả hai cổng: ở GĐ4a trên máy cài từ ISO 1.7.0 và trên máy 1.x đã lên caramos-ota 1.7.0 nhưng chưa bàn giao; ở GĐ4b trên máy đã bàn giao.

**Test ghi "GĐ1, 4a", "GĐ2, 4a" hay "GĐ3, 4a"** chạy lần đầu ở GĐ1, GĐ2 hay GĐ3, rồi chạy lại ở GĐ4a với phần ghi "Từ GĐ4a". Test trên VM thì chạy lại trên bản dựng từ PPA thử có bộ phát dần.

**Kết quả của mỗi lần chạy** được ghi vào `docs/caramos-1.7-packages/qa-runs/phase-<giai đoạn>.md` (đã có `phase-0.md`, `phase-1.md`; sau này `phase-2.md`, `phase-3.md`, `phase-4a.md`, `phase-4b.md`), gồm: mã TC, môi trường, kết quả (qua / lỗi / bỏ qua kèm lý do), log, ảnh chụp.

**Mức lỗi:**

| Mức | Nghĩa | Hệ quả |
|---|---|---|
| S1 – nghiêm trọng | Máy không khởi động, không đăng nhập được, caramos-ota hỏng, mất dữ liệu hay mất cài đặt người dùng, dpkg dở dang không tự sửa được. | Dừng phát hành, hạ tỷ lệ phát về 0. Với 1.7.0, và khi số 0% chưa đủ: anh đồng ý thì gỡ caramos-ota của bản đó khỏi PPA (thiết kế 4.10). |
| S2 – nặng | Một tính năng chính hỏng (gõ tiếng Việt, panel, cập nhật), hoặc giao diện sai rõ ràng. | Không được nới tỷ lệ phát. |
| S3 – vừa | Sai lệch nhỏ nhìn thấy được, có cách khắc phục. | Ghi lại, sửa ở bản sau. Anh quyết có chặn hay không. |
| S4 – nhẹ | Chữ, log, thẩm mỹ nhỏ. | Ghi lại. |

## 2. Môi trường test

### 2.1 VM CaramOS đã cài (cho M2, M3, A1, A2)

Mỗi VM được cài sạch từ đúng ISO, rồi cập nhật tới trạng thái ghi trong bảng. Chụp snapshot `qa-base` trước mọi test. Mọi VM trong bảng khởi động bằng BIOS (SeaBIOS, mặc định của libvirt), trừ QA-C-DUAL (UEFI + Secure Boot).

QA-C-152, QA-X-152, QA-C-154 và QA-X-154 có thêm snapshot `qa-iso`, chụp ngay sau khi cài, trước lần cập nhật đầu tiên. Ngoài thực tế có 19 máy đứng ở 1.5.2 hay 1.5.4 chưa cập nhật lần nào ([research/phase-0-checks.md](research/phase-0-checks.md), mục 4); OTA-03 chạy từ các snapshot này (rà soát vòng 5).

| VM | Nguồn | Bản | Trạng thái |
|---|---|---|---|
| QA-C-1012 | ISO 1.0.12 Cinnamon | không cập nhật (giống máy kẹt) | sạch |
| QA-C-133 | ISO 1.3.3 Cinnamon | không cập nhật (máy kẹt 1.3.3) | sạch |
| QA-C-140 | ISO 1.4.0 Cinnamon | cập nhật tới 1.6.x mới nhất | sạch |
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
| QA-HOLD | Một gói mà bàn giao buộc phải cài bị khóa | Bản sao của QA-X-154: `apt remove xfce4-whiskermenu-plugin`, rồi `apt-mark hold xfce4-whiskermenu-plugin`. Khóa một gói đang cài, như `fcitx5`, thì không chặn gì: gói của mình không đòi phiên bản nào của gói Mint và Ubuntu (đã thử với danh sách gói của hai ISO 1.5.4, 23/12/2026). |
| QA-DISK | Ổ còn dưới ngưỡng trống | Ghi một file lớn tới khi còn dưới ngưỡng `DISK` của OTA. |
| QA-ECRYPT | Một tài khoản có thư mục nhà mã hóa (ecryptfs), không đăng nhập lúc bàn giao | `ecryptfs-migrate-home` cho tài khoản thứ hai. |
| QA-MULTI | 5 tài khoản: 2 sạch, 2 đã chỉnh, 1 chưa đăng nhập lần nào | `adduser` |
| QA-LAB30 | 30 tài khoản học sinh, mỗi tài khoản đã đăng nhập ít nhất một lần | script `adduser` + đăng nhập tự động lần lượt |
| QA-BOTH | Máy Cinnamon cài thêm Xfce | `apt install xfce4`; có 2 tài khoản, mỗi tài khoản dùng một desktop. |
| QA-2D | Tài khoản dùng phiên cinnamon2d | Chọn phiên ở màn đăng nhập. |
| QA-ETC | Người dùng đã sửa tay một file CaramOS trong `/etc` | Sửa `/etc/sysctl.d/` hoặc một drop-in lightdm của CaramOS. |
| QA-CLONE-A / -B | Hai máy nhân bản từ một ảnh: cùng `/etc/machine-id`, khác MAC | `virt-clone` giữ nguyên đĩa, đặt hai MAC cố định, chọn trước bằng hàm tính nhóm với machine-id của ảnh để chắc chắn ra hai nhóm khác nhau (ROL-03, rà soát vòng 5). |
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
| QA-M27-C | Mint 27 Cinnamon | để test bị từ chối (CaramOS 2.0 sẽ hỗ trợ) |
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
- **piuparts** với chroot noble, thêm `--extra-repo` của Mint (zena), kho Lotus và một kho cục bộ chứa caramos-ota vừa dựng với số `~testN` (2.7). Không dùng PPA thử: không PPA nào có caramos-ota H_seed cho CI dùng (rà soát vòng 5).
- **Dựng giống Launchpad cho noble** (`launchpad-like-build.sh`; từ GĐ1, PR #242, script nhận tên gói và dựng không mạng): không mạng, không gi, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`.
- **lintian** của noble.
- **Dựng ISO** trong Docker (quy trình hiện có, không cần sudo).
- **PR vào nhánh `caramos-1.7-packages`:** từ GĐ1 (PR #241), `pr-checks.yml` chạy cả với PR vào nhánh này, như với PR vào `main`.

### 2.7 PPA thử

`ppa:vietnamlinuxfamily/caram-os-test`, anh đã tạo ngày 21/12 (xem đoạn "Đổi" bên dưới). Mọi bản dựng lên đây trước PPA chính, theo đúng thứ tự phát hành (thiết kế 4.9). Chỉ các VM test thêm nó làm nguồn thứ hai; máy người dùng thì không bao giờ. Bản thử mang số có `~` (ví dụ `1.7.0~test1`), nên bản phát hành cùng số thay được nó trên VM (tôi quyết). Mức sàn của gói phụ thuộc cũng viết có `~` (`caramos-ota (>= 1.7.0~)`), để bản thử cũng đạt mức sàn (thiết kế 4.8).

**Đổi (anh quyết 20/12):** chưa tạo PPA thử. Tới 1.7.0, bản thử của `caramos-desktop` lên PPA chính `ppa:vietnamlinuxfamily/caram-os`: chưa máy nào có gói caramos-desktop, nên apt không kéo bản thử về máy người dùng. Vì vậy PKG-08 và hai dòng GĐ0, GĐ1 ở mục 6 dùng PPA chính cho `caramos-desktop`. Ở GĐ0 và GĐ1, VM không cần thêm nguồn. Từ GĐ2a thì cần: các gói `caramos-desktop` phụ thuộc `caramos-ota (>= 1.7.0~)`, mà bản caramos-ota đạt mức sàn đó hiện chỉ có trên PPA thử, nên VM thêm PPA thử làm nguồn thứ hai. `make upload-test` chỉ tải `caramos-desktop` và từ chối khi PPA chính đã có một caramos-desktop không có `~test`. Vẫn cần PPA thử cho mọi bản thử của caramos-ota, cho các test GĐ4a chạy "từ PPA thử", và cho mọi thứ sau 1.7.0. Đoạn này hết hiệu lực từ 23/12: xem đoạn "Đổi lại" bên dưới.

**Thêm (anh quyết 21/12):** bản thử của caramos-ota chỉ lên PPA thử, bằng `make -C packages/caramos-ota upload-test N=<n>` (PR #277), còn `make upload` từ chối mọi số có `~` (PR #275). Anh tạo PPA thử trước bản thử caramos-ota đầu tiên của GĐ2 (đã tạo ngày 21/12). Từ GĐ2e (23/12), `upload-test` của `caramos-desktop` cũng lên PPA thử. Test: PKG-13.

**Đổi lại (23/12, GĐ2e):** PPA thử đã có từ 21/12, và TC-OTA-05 cần cả hai gói nằm trên cùng một PPA, nên bản thử `caramos-desktop` thôi lên PPA chính. `make -C packages/caramos-desktop upload-test N=<n>` chỉ tải lên `ppa:vietnamlinuxfamily/caram-os-test`, tên PPA ghi cứng trong lệnh. Trước khi ký, lệnh hỏi Launchpad xem PPA thử có chưa, bằng đúng công cụ mà lệnh của caramos-ota dùng. Lệnh thôi hỏi PPA chính đã có `caramos-desktop` thật chưa: trên PPA thử không có bản phát hành nào cần giữ. Test: PKG-08, PKG-13.

**Số của bản dựng từ nhánh (rà soát vòng 5, thiết kế 4.8):**
- Mọi bản dựng từ nhánh (ISO, CI, VM) đóng số `<gốc>~test<N>-0caramos1` cho caramos-ota và `caramos-desktop` trong một bản sao, không bao giờ commit. `<gốc>` là số ở dòng đầu changelog của `caramos-desktop` (`1.7.0`). `upload-test` của hai gói là luật này cho lần tải lên.
- ISO dùng cùng N với lần tải lên đi kèm. Bản dựng không đi kèm lần tải lên nào (CI của PR, ISO dựng tại máy) dùng N=0, tức `~test0`; `upload-test` từ chối N=0, nên số này không bao giờ lên PPA.
- CI và piuparts cài từ một kho cục bộ chứa caramos-ota vừa dựng với số đó (MS-17).
- Nhờ vậy, khi đã có mức sàn `(>= 1.7.0~)`, bước dựng ISO và piuparts vẫn cài được gói meta, và VM cài từ ISO nhánh vẫn nhận được bản thử sau (OTA-05). GĐ2 cho `scripts/ota_bootstrap.sh` và các job CI làm việc này trước khi thêm mức sàn.

## 3. Công cụ test cần làm

Mỗi công cụ xong trước test đầu tiên cần nó: `qa-golden` ở GĐ0, `ms-harness` ở GĐ1 (thiết kế, mục 6), `qa-report-sniff` và `qa-rollout-sim` ở GĐ4a, cùng lúc với bộ phát dần.

### 3.1 `qa-golden` – chụp và so trạng thái máy

**Lệnh `qa-golden capture <tên>`** chạy trong VM bằng root, rồi lần lượt bằng từng tài khoản, và lưu một thư mục gồm:

- **Gói:**
  - `dpkg-query -W -f '${Package} ${Version} ${Status}\n'`;
  - `apt-mark showmanual` / `showhold`;
  - `dpkg-divert --list`.
- **File hệ thống:**
  - mọi file, liên kết và thư mục (cả thư mục rỗng) trong các cây dưới đây: sha256 của file, đích của liên kết, quyền và chủ của từng mục;
  - `/etc` (trừ nội dung của `shadow`, `gshadow`, `machine-id`, khóa ssh, `NetworkManager/system-connections`) và `/usr/local`;
  - chương trình và công cụ: `/usr/bin/caramos*`, `/usr/bin/mint-remove-application*`, `/usr/lib/caramos`, `/usr/lib/linuxmint`, `/usr/share/linuxmint`;
  - desktop: `/usr/share/caramos*`, `/usr/share/cinnamon` (các file JS đã vá), `/usr/share/cinnamon2d`, `/usr/share/applications`, `/usr/share/nemo/actions`, `/usr/share/xfce4/helpers`, `/usr/share/xfce4/panel/plugins`, `/usr/share/glib-2.0/schemas/*.override`;
  - giao diện: hình nền CaramOS và hai thư mục `*-background-properties`, theme `CaramOS-Light` và `Cinnamon-Delight`, con trỏ `Bibata-Modern-Classic`, font `be-vietnam-pro`, `/usr/share/pixmaps`, và trong bộ icon `hicolor` chỉ các tên CaramOS ghi;
  - bốn bộ icon tải về (`Tela-circle`, `-light`, `-dark`, `Cinnamon-Delight-Icons`, khoảng 55.000 mục): mỗi thư mục một mã băm chung cho các mục trong đó, còn các tên CaramOS ghi (`caramos*`, `start-here*`, `linuxmint-logo-ring-symbolic*`, `fcitx-lotus*`) thì mỗi mục một dòng riêng;
  - khởi động và bộ cài: `/boot/grub/themes/caramos`, `/usr/share/plymouth/themes`, `/usr/share/ubiquity-slideshow`, `/usr/lib/ubiquity/target-config`, phiên chạy thử tiếng Anh (`/usr/lib/systemd/system/caramos-live-english.service`), CSS của màn đăng nhập (`/var/lib/lightdm/.config/gtk-3.0`);
  - các chỗ khác CaramOS sửa: `/usr/share/distro-info`, `/usr/share/gvfs/remote-volume-monitors`, `/usr/share/package-data-downloads*`;
  - các cây này phủ mọi đường dẫn mà gói 1.7 sẽ nhận (`research/takeover-paths.txt`); một test của `tools/qa` báo lỗi khi có đường dẫn nằm ngoài.
- **Nhận diện:** `/etc/os-release`, `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/linuxmint/info`, `/etc/caramos-release`, `/etc/issue`, `/etc/issue.net`, `/etc/default/grub` và `grub.d`.
- **Dịch vụ:** `systemctl list-unit-files --state=enabled`, user units, các file autostart.
- **Từng người dùng:**
  - `dconf dump /`;
  - mọi kênh xfconf, mỗi giá trị kèm kiểu của nó (`int`, `string`...), từng phần tử của mảng cũng vậy;
  - `~/.config/mimeapps.list`, `~/.config/autostart/`, `~/.config/fcitx5/profile`;
  - danh sách applet Cinnamon và cấu hình của chúng (`~/.config/cinnamon/spices`);
  - cấu hình panel Xfce nằm ngoài xfconf (`~/.config/xfce4/panel/`);
  - stamp của bộ chạy theo người dùng.
- **Ảnh chụp:** màn hình sau đăng nhập 30 giây, ở 1366x768 và 1920x1080.
- **Khởi động:** `efibootmgr -v`, `os-prober`, `grub.cfg` (chỉ các dòng menuentry, UUID thay bằng số thứ tự vì mỗi máy một khác).
- **Đo đạc** (không nằm trong thư mục chụp: đo rồi ghi vào PR hay biên bản test, xem `tools/qa/README.md`): RAM theo cách đo đã thống nhất (MemTotal − MemAvailable, 60 giây sau đăng nhập), thời gian khởi động (`systemd-analyze` và thời điểm desktop hiện lên).

**Lệnh `qa-golden diff <a> <b> --allow <file>`** so hai lần chụp:
- Mọi khác biệt không nằm trong danh sách cho phép (`--allow`) đều bị coi là lỗi.
- Danh sách cho phép được commit cùng PR, mỗi dòng có lý do.
- Khác biệt người dùng nhìn thấy được thì cần anh OK.
- So ảnh chụp: tính tỷ lệ điểm ảnh khác. Trên 0,5% thì đưa người xem.
- Chỗ nào một bên hay cả hai bên không đọc được thì cũng là một khác biệt, loại `not-captured`, kể cả khi hai bên lỗi giống hệt nhau, và cần dòng cho phép riêng. Ví dụ: `efibootmgr` trên VM BIOS.
- Mỗi lần chụp ghi số định dạng trong `meta.json`. Lệnh chỉ so các lần chụp đúng định dạng của nó, còn lại thì từ chối (mã thoát 2): chụp lại cả hai bên bằng cùng một `qa_golden.py`.

### 3.2 `ms-harness` – test script gói không cần root

Viết bằng `unittest` của Python, như test của caramos-ota, để máy dev và CI không phải cài thêm gì. Mỗi lần test:
1. Dựng một thư mục gốc giả với dpkg admindir trống.
2. Cài các gói giả, ví dụ một gói giả làm chủ file `/etc/foo`.
3. Đặt file cũ, giống như migration đã ghi.
4. Cài gói thật bằng `fakeroot dpkg --root`.
5. Kiểm kết quả.

Có thể chèn lỗi giữa chừng (biến môi trường `QA_FAIL_AT=preinst|unpack|postinst`) để test đường hủy (abort), hoặc giết dpkg ngay trước lệnh đổi file thứ n (`QA_KILL_AT=<n>`, 22/12/2026) để test mất điện.

### 3.3 `qa-report-sniff` – xem báo cáo gửi đi

Chạy trong VM: `stats.py` gửi báo cáo tới một máy chủ giả ngay trong VM (biến `CARAMOS_OTA_STATS_URL`), và máy chủ đó lưu lại nội dung để kiểm. Cùng một chương trình với 3.4 (22/12/2026).

### 3.4 `qa-rollout-sim` – mô phỏng phát dần

Một máy chủ giả trả về tỷ lệ phát dần của từng bản CaramOS, giống endpoint thật trên landing (thiết kế 4.10), dùng chung với `vm-dev.sh`. Giả lập được: không trả lời, trả mã lỗi, trả mã 200 với nội dung rác hay sai dạng, trả 0% và 100%, và trả 100 cho bản không có dòng, như endpoint thật (thiết kế 4.10). Chương trình này là `packages/caramos-ota/tests/fake_landing.py`. Nó chạy ngay trong VM, vì quy trình VM không cho mở web server trên máy host (`packages/caramos-ota/VM_DEV_WORKFLOW.md`, 22/12/2026).

## 4. Tiêu chí nghiệm thu từng điều kiện

Mỗi điều kiện chỉ đạt khi mọi tiêu chí bên dưới đều đúng.

**M1 – Phát hành dễ hơn**
1. Một thay đổi về cấu hình hay giao diện chỉ phải sửa ở **một** chỗ, trong `packages/caramos-desktop/`. Không còn hook, overlay hay migration nào cần sửa kèm.
2. Danh sách bước phát hành 1.7.x **ngắn hơn** danh sách của 1.6.x. Cả hai danh sách được viết ra trong `docs/release-process.md` để so.
3. Một script duy nhất đưa caramos-ota và `caramos-desktop` lên số của bản phát hành và sinh changelog. Từ GĐ4a, script đó ghi thêm số phiên bản của các gói PPA khác vào danh sách của bản đó (thiết kế 4.1.3).
4. Chạy thử một lần phát hành giả, từ sửa một file mặc định tới khi gói nằm trên PPA thử (2.7): xong trong **dưới 30 phút** công người, không tính thời gian chờ Launchpad.

**M2 – Máy cũ chạy bình thường**
1. Mọi VM ở 2.1 và 2.2 sau bàn giao: khởi động được, đăng nhập được, desktop hiện lên trong thời gian quy định ở A7.
2. `qa-golden diff` trước và sau bàn giao: không có khác biệt nào ngoài danh sách cho phép.
3. Các tính năng hồi quy REG-01 tới REG-17 đều qua.
4. Software Sources và Driver Manager mở được và chạy. `mintupgrade` không cài được bằng apt; máy đã có sẵn thì lệnh chỉ hiện lời nhắn (TC-ID-04).
5. Máy dual-boot: mục khởi động của Windows và CaramOS giữ nguyên tên và thứ tự.

**M3 – Cập nhật bình thường**
1. Bàn giao chạy qua đường OTA tự động, không có người bấm, không có câu hỏi dpkg nào.
2. Sau bàn giao: `dpkg --audit` rỗng, không gói nào ở trạng thái dở dang.
3. Cắt điện ở 5 thời điểm (trước giải nén, giữa giải nén, giữa postinst, sau khi cài gói mà chưa dọn file cũ, giữa bước đánh dấu): lần khởi động sau, máy tự hoàn tất trong lần kiểm OTA tiếp theo, không cần người.
4. Bản phát hành gói tiếp theo sau bàn giao (một bản thử) tới máy qua đường OTA cho gói PPA (thiết kế 4.1.3), theo đúng tỷ lệ phát dần. Cập nhật hệ thống chạy nền không nâng gói nào từ PPA CaramOS.
5. Cập nhật hệ thống chạy nền (Ubuntu/Mint) vẫn chạy sau bàn giao.
6. `caramos-ota --check` trả về thành công, Update Center mở được, thông báo chạy được.
7. Trước bàn giao, caramos-ota 1.7.0 trên máy 1.x vẫn chạy migration như cũ và không cài gói nào của `caramos-desktop` (OTA-11).

**M4 – Cài một cái là Mint thành CaramOS**
1. Trên mọi VM Mint được hỗ trợ (2.3), người dùng chỉ cần mở một file `caramos-convert`, nhập mật khẩu một lần, rồi khởi động lại theo lời mời.
2. Sau khi chuyển và khởi động lại: `qa-golden diff` so với một máy cài từ ISO CaramOS cùng nền và cùng bản **không có khác biệt** ngoài danh sách cho phép. Danh sách này có các app người dùng đã cài và dữ liệu riêng.
3. Mọi tài khoản đã có trên máy mang giao diện CaramOS.
4. Mỗi tài khoản có bản sao cài đặt Mint trong `~/.local/share/caramos/before-caramos/`, và trả lại được giao diện cũ từ bản sao này.
5. `caramos-ota --check` thành công. Software Sources và Driver Manager chạy. mintupgrade chỉ hiện lời nhắn (TC-ID-04).
6. Mint MATE, LMDE, Mint 21 và Mint 27: bị từ chối với thông báo rõ (với Mint 27: CaramOS 2.0 sẽ hỗ trợ), máy không bị thay đổi gì (`qa-golden diff` rỗng).

**M5 – Dựng ISO thành công**
1. CI dựng được ISO Cinnamon và Xfce từ gói, không lỗi.
2. ISO khởi động được bằng BIOS, UEFI và UEFI + Secure Boot. Phiên live lên tới desktop.
3. Cài **không có mạng** thành công. Lần đăng nhập đầu đúng giao diện CaramOS.
4. `qa-golden diff` giữa máy cài từ ISO mới và máy cài từ ISO dựng kiểu cũ cùng bản: không có khác biệt ngoài danh sách cho phép.
5. Kích thước ISO không tăng quá 3% so với ISO dựng kiểu cũ.
6. `caramos-ota --check` thành công ngay sau cài.

**A1 – Máy rất cũ vẫn lên được.** QA-C-1012 và QA-C-133 đi hết chuỗi OTA tới 1.7.0 và đạt M2 (GĐ4a), rồi lên 1.7.0.n, bàn giao xong và đạt M2 (GĐ4b).

**A2 – Giữ lựa chọn của người dùng.** Với mọi VM "đã chỉnh", mọi giá trị trong `user-choices.json` không đổi sau bàn giao. VLC đã gỡ không quay lại. Lựa chọn Tùy biến giữ nguyên, kể cả khi lựa chọn đó trùng mặc định cũ.

**A3 – Mint cập nhật không xóa mất CaramOS.** Sau mỗi lần cập nhật giả lập (MINT-01 tới MINT-06), `qa-golden diff` chỉ có các thay đổi của gói Mint, không mất gì của CaramOS.

**A4 – Gỡ an toàn**
1. Gỡ một app được "khuyên cài" rồi chạy `apt autoremove`: không gỡ mất gói CaramOS nào.
2. Gỡ hẳn các gói CaramOS: piuparts qua trên noble. Không còn diversion nào. Máy khởi động và đăng nhập được như Mint thường.

**A5 – Launchpad dựng được.** Bản dựng giống Launchpad cho noble trong CI thành công. Bản tải lên PPA thử dựng thành công trên Launchpad, trước khi tải lên PPA chính.

**A6 – Script gói có test tự động.** Toàn bộ MS-xx chạy trong CI, đều qua.

**A7 – Máy yếu không chậm hơn.** Trên QA-X-2G và `caramos-real`, lấy trung vị của 3 lần khởi động:
- RAM sau đăng nhập tăng **không quá 5 MiB**;
- thời gian từ bật máy tới desktop tăng **không quá 2 giây**;
- bộ chạy theo người dùng khi đã cập nhật đủ chạy **dưới 200 ms**.

**A8 – Phòng máy chạy.** Đạt LAB-01 tới LAB-05.

**A9 – App khác không ảnh hưởng.** Test của App Center (chạy qua env-run.sh), Tùy biến và Góp ý & Trợ giúp đều qua. APP-01 tới APP-05 qua.

**A10 – Đường lên Mint 27.** Chuyển sang nhánh `caramos-2.0` (anh quyết, 20/12). Ở 1.7.0 chỉ kiểm mục tiêu "không làm khó 2.0" (G3): PKG-12 qua.

**A11 – Sửa được bằng OTA sau.** HO-14 qua: một bản sửa gửi bằng OTA tới được máy có bàn giao lỗi.

**A12 – Phát dần.** Đạt ROL-01 tới ROL-18 và OTA-10.

**A13 – Theo dõi.** Đạt REP-01 tới REP-07.

**A14 – Máy thật.** Bàn giao trên `caramos-real`, 3 máy tình nguyện và 1 phòng máy ở nấc 5% của GĐ4b:
- không có lỗi S1 hay S2;
- người dùng ở các máy đó xác nhận không thấy gì khác lạ sau 3 ngày.

## 5. Test case

Định dạng: **Mã** (mức ưu tiên · loại · giai đoạn) Tên. Sau đó là môi trường / điều kiện trước, các bước, kết quả mong đợi.

### 5.1 PKG – Dựng gói

- **TC-PKG-01** (P0 · CI · GĐ1) Dựng giống Launchpad trên noble.
  - Bước: chạy `launchpad-like-build.sh` với nguồn `caramos-desktop` và chroot noble.
  - Mong đợi: dựng thành công, ra đủ 6 gói nhị phân, không truy cập mạng (chạy trong namespace không có mạng). Từ GĐ2, làm y như vậy với nguồn `caramos-artwork` (1 gói), trong workflow riêng, chỉ chạy khi gói này đổi (22/12/2026).
- **TC-PKG-03** (P0 · CI · GĐ1) lintian.
  - Mong đợi: không có lỗi (E:). Cảnh báo (W:) nào còn lại thì có override kèm lý do trong `debian/*.lintian-overrides`.
  - Hai lỗi được phép có override kèm lý do (22/12/2026), vì thiết kế 4.1 cần đúng các đường dẫn đó: `package-contains-file-in-etc-skel` (khung thư mục nhà cho tài khoản mới) và `package-installs-apt-sources` (nguồn Lotus). Mọi lỗi khác, kể cả `file-in-usr-local`, thì phải sửa.
- **TC-PKG-04** (P0 · CI · GĐ1) Thứ tự phiên bản.
  - Bước: `dpkg --compare-versions` cho các cặp: bản 1.6.x hiện tại của caramos-ota < bản 1.7.0; bản thử trên PPA thử (`1.7.0~test1`) < bản phát hành 1.7.0; 1.7.0 < bản bàn giao 1.7.0.n.
  - Mong đợi: đúng hết. Không gói nào mang hậu tố nền (`~24.04`).
- **TC-PKG-05** (P1 · CI · GĐ1, 4a) Script tăng phiên bản.
  - Bước: chạy script với `1.7.0`.
  - Mong đợi: caramos-ota và `caramos-desktop` cùng lên `1.7.0`, mỗi changelog có một mục cho noble. Các gói PPA khác (caramos-business, các gói dựng lại) giữ số của chúng. Không sửa file nào ngoài changelog và file phiên bản. Từ GĐ4a: số phiên bản của từng gói PPA được ghi vào danh sách gói của bản đó trong caramos-ota (thiết kế 4.1.3). Danh sách này là file duy nhất script sửa thêm. Danh sách ghi rõ nó thuộc bản nào; danh sách cũ thì `check-release` từ chối và caramos-ota không dựng được (23/12/2026). Dựng lại `caramos-desktop` với đuôi `-0caramos2` thì máy đang ở cùng số bản phát hành nhận được.
- **TC-PKG-06** (P0 · CI · GĐ2) Gói meta và gói cấu hình chung.
  - Bước: đọc `Depends` / `Recommends`.
  - Mong đợi: app nằm ở `Recommends`, không nằm ở `Depends`. Gói meta có `Depends: caramos-ota (>= 1.7.0~)` (mức sàn H_seed), và `caramos-settings-common` cũng tự có dòng đó. `caramos-branding` cũng vậy, vì postinst của nó chạy phần ghi tên hệ điều hành của caramos-ota (thiết kế 4.1.1, rà soát vòng 5). `caramos-branding` còn có `Depends: caramos-settings-common` và `caramos-artwork` (22/12/2026): cấu hình hai gói cùng lúc, gõ tên theo thứ tự nào thì `caramos-settings-common` cũng xong trước, và máy có sổ migration. Mọi app trong `config/packages*.txt` nằm ở `Recommends` của đúng gói meta. `dpkg --compare-versions 1.7.0~test1 ge 1.7.0~` đúng, nên bản thử trên PPA thử đạt mức sàn. Không có vòng phụ thuộc (kiểm bằng `apt-get -s install` trên chroot).
- **TC-PKG-07** (P0 · CI · GĐ2) Không phụ thuộc mạng lúc dựng.
  - Bước: tìm trong `debian/rules` và script dựng các lệnh `curl`, `wget`, `git clone`.
  - Mong đợi: không có. Font, theme và applet đều đã đóng sẵn vào gói, có file giấy phép trong `debian/copyright`. Kiểm cả hai gói nguồn, và cả các script trong `debian/build.d/` (22/12/2026). Nội dung Tela, Bibata, Be Vietnam Pro và Cinnamon-Delight giống từng byte bản trên ISO 1.5.4.
- **TC-PKG-08** (P1 · tay · GĐ1) Tải bản thử lên PPA thử (từ 23/12; từ 20/12 tới 23/12 là PPA chính, anh quyết, xem 2.7).
  - Bước: `make -C packages/caramos-desktop upload-test N=<n>` tải bản `~test<n>` của `caramos-desktop` lên PPA thử mỗi khi có bản mới, cùng số N với bản thử caramos-ota và trước nó. N lớn hơn mọi số thử đã dùng trên cả hai PPA (với 1.7.0 là từ 4: PPA chính còn `~test3`). Từ GĐ1 tới 23/12 lệnh này tải lên PPA chính.
  - Mong đợi: Launchpad dựng xong, gói Published, cài được trên VM có PPA thử làm nguồn thứ hai (2.7), và `apt-cache policy` trên VM cho thấy bản đang cài là `~test<n>` này, từ `caram-os-test`. Từ GĐ4a (`plan-phase-4a-release.md`): `make upload-test N=<n>` tải cả chuỗi, và mọi gói lên PPA thử.
- **TC-PKG-09** (P0 · VM · GĐ2) Purge mọi gói CaramOS.
  - Mong đợi: các file Cinnamon mà CaramOS từng vá là bản của Mint, kể cả sau khi trigger của caramos-ota đã chạy (thiết kế 4.4, 22/12/2026), trừ file còn ở dạng vá chưa biết trên máy 1.x (MS-10); `dpkg-divert --list` không còn mục nào của CaramOS, `os-release` là bản Mint gốc, máy khởi động và đăng nhập được như Mint thường.
  - Thêm ngày 22/12/2026 (kế hoạch 2c): logo của Mint trở lại; các dịch vụ gói đã tắt sẵn được bật lại; không còn `gtk.css` của màn đăng nhập, không còn mục của CaramOS trong `policies.json` của Firefox (mục của người khác vẫn còn); nút Gỡ cài đặt trong menu Start chạy thẳng chương trình của Mint; menu GRUB được ghi lại, không còn theme và tên CaramOS, và màn hình khởi động là của Mint. Cài lại các gói sau khi gỡ thì mọi thứ trở lại như lần cài đầu.
  - Thêm ngày 23/12/2026 (kế hoạch 2e): trên máy chạy bằng gói (được tạo bằng gói, hoặc đã bàn giao từ 1.x), `/etc/caramos-release` và `/var/lib/caramos/handover-done` cũng mất theo, để lần cài sau tạo lại sổ migration. Máy 1.x chưa bàn giao thì giữ cả `/etc/caramos-release` lẫn sổ migration, và lần kiểm đầu tiên sau khi cài lại chạy được. Gỡ xong, `systemctl --failed` và `systemctl --user --failed` trong phiên đang mở không có thêm dịch vụ nào của CaramOS, và `systemctl --user list-units 'caramos-*'` không còn dòng nào, kể cả sau `systemctl --user restart pipewire-pulse` (dịch vụ mức âm lượng dừng hẳn, không thử lại mãi). `/var/log/caramos-ota` thì ở lại, để hỗ trợ còn xem được.
  - Thêm ngày 24/12/2026 (F7 của `qa-runs/phase-4b-rest.md`): tài khoản đang dùng giao diện CaramOS, sau khi gỡ, đăng nhập vào màn hình của Mint có nút Start, trên cả Cinnamon và Xfce; những gì người dùng tự chỉnh vẫn còn. Phiên đang mở lúc gỡ thì chưa đổi gì: `caramos-cinnamon-after-removal` (Xfce: `caramos-xfce-after-removal`) đợi tới lúc đăng xuất, nên trong phiên đó `systemctl --user list-units 'caramos-*'` còn đúng một dòng này. Cài lại CaramOS thì lần đăng nhập kế tiếp có lại giao diện cũ.
- **TC-PKG-10** (P0 · CI · GĐ2) caramos-ota độc lập.
  - Mong đợi: `caramos-ota` không có `Depends` hay `Recommends` vào `caramos-desktop*`. Gỡ meta xong, `caramos-ota --check` vẫn chạy.
- **TC-PKG-11** (P0 · CI · GĐ2) Không trùng file hay tên lệnh với caramos-ota.
  - Mong đợi: không đường dẫn nào nằm trong cả gói `caramos-ota` lẫn một gói `caramos-desktop` (so `dpkg-deb -c`), kể cả nguồn PPA `caramos-ppa.sources` và keyring PPA, hai file chỉ thuộc caramos-ota. Không lệnh nào trùng tên giữa hai bên: `caramos-restore-look` chỉ thuộc caramos-ota, lệnh trả giao diện Mint là `caramos-restore-mint-look`. Không có `/etc/xdg/caramos-xfce` dưới dạng symlink trong gói nào.
- **TC-PKG-12** (P1 · CI · GĐ2) Không gắn với noble (G3).
  - Bước: script lint đọc tên gói, đường dẫn và tên file trong mọi gói `caramos-desktop`, và tìm trong code mới những chỗ đọc tên nền Ubuntu (`UBUNTU_CODENAME`, `VERSION_CODENAME`, `lsb_release -c`).
  - Mong đợi: không tên hay đường dẫn nào chứa `noble` hay `24.04`, trừ bảng mã bản Mint và các bản tham chiếu theo từng bản Mint. Code mới chỉ đọc tên nền qua một hàm.
- **TC-PKG-13** (P0 · CI · GĐ2) Bản thử của caramos-ota và `caramos-desktop` không bao giờ lên PPA chính (anh quyết 21/12; `caramos-desktop` từ 23/12, GĐ2e).
  - Bước: job `ota` chạy `packages/caramos-ota/tests/test_upload_refuses_test_versions.py` và `test_upload_test.py`; job `desktop-scripts` chạy `packages/caramos-desktop/tests/test_upload_test.py`. Từ GĐ4a (`plan-phase-4a-release.md`, Task 15) ba file này không còn: mọi gói lên PPA bằng `tools/release/upload.py`, và job `qa-tools` chạy các ca này trong `tools/release/tests/`.
  - Mong đợi: `make upload` từ chối mọi số có `~`, ở changelog hay chỉ ở file `.changes`. `make upload-test N=<n>` chỉ tải lên `ppa:vietnamlinuxfamily/caram-os-test`, bỏ qua `PPA=` trên dòng lệnh và trong biến môi trường, và từ chối khi: N sai, số gốc lấy từ changelog của `caramos-desktop` có `~` hay không đọc được, file `.changes` không có `~test`, gói nguồn không phải caramos-ota, PPA thử chưa có, Launchpad không trả lời. Hai trường hợp cuối bị từ chối trước khi ký. `upload-test` của `caramos-desktop` cũng vậy, với gói nguồn `caramos-desktop`, và file `.changes` phải mang đúng `~test<n>-0caramos1` của lần chạy đó. Từ GĐ4a: các ca trên giữ nguyên cho mọi gói, trừ ca "PPA thử chưa có", vì PPA thử đã có từ 21/12.
- **TC-PKG-14** (P0 · CI · GĐ2) Hình chưa rõ nguồn không vào bản phát hành (22/12/2026).
  - Vì sao: ISO phát hành dựng từ tag, trước khi có gì lên PPA, và không gọi `make source`. Chỉ kiểm ở `make source` thì hình đã ra công chúng rồi mới bị chặn.
  - Bước: chạy `tools/unconfirmed_copyright.py` của `caramos-desktop`. Rồi làm theo các bước phát hành 1.7.x trong `docs/release-process.md` với một số không có `~test`: `check-release`; bước kiểm trong `build.yml` của tag `v*`; `make source`.
  - Mong đợi: khi còn mục `License: unconfirmed` (năm hình nền, hình hoa sen của menu khởi động từ USB trong `assets/grub/`, và từ 23/12/2026 thêm hình nền slideshow của trình cài đặt, tới khi anh cho biết nguồn), công cụ in mỗi hình một dòng và thoát với mã 1. Cả ba chỗ đều dừng; chỗ đầu nằm trước bước gắn tag, và trong `build.yml` bước kiểm đứng trước bước dựng ISO và mọi bước tải lên. Bản thử `~test`, ISO của nhánh và CI của PR vẫn dựng được. Hết các mục đó thì cả ba chạy bình thường. Từ 23/12/2026, 33 hình có tên trong `tools/unconfirmed_accepted.tsv` vẫn được in ra nhưng không dừng bản phát hành nữa (chủ dự án đồng ý, sẽ thay sau); hình khác chưa rõ nguồn thì vẫn dừng.

### 5.2 MS – Script của gói (chạy bằng ms-harness)

- **TC-MS-01** (P0 · CI · GĐ2) Nhận file ngoài `/etc` không có chủ.
  - Điều kiện trước: đặt sẵn `/usr/share/caramos/x` với đúng nội dung của gói.
  - Mong đợi: cài thành công, file thuộc gói, nội dung không đổi.
- **TC-MS-02** (P0 · CI · GĐ2) Nhận file trong `/etc` có checksum đã biết.
  - Điều kiện trước: đặt file có checksum nằm trong bảng.
  - Mong đợi: sau khi cài, file là bản của gói, không có `.dpkg-dist`, không có `.caramos-adopt`, không có câu hỏi nào khi chạy với `--force-confdef --force-confold`.
- **TC-MS-03** (P0 · CI · GĐ2) File trong `/etc` người dùng đã sửa.
  - Điều kiện trước: checksum không có trong bảng.
  - Mong đợi: file người dùng giữ nguyên, có `.dpkg-dist`, có một dòng log `adopt: kept user file <đường dẫn>`, không có câu hỏi. Đường dẫn không có trong bảng cũng có dòng log này.
  - File dconf của gói (trong `/etc/dconf/db/local.d/`) sửa tay rồi nâng gói lên bản mới: biên dịch cả thư mục thì giá trị sửa tay vẫn thắng. Bản của gói nằm trong `/var/lib/caramos/set-aside/`, không nằm cạnh file (22/12/2026). File trong `/etc/skel/` cũng vậy, vì tài khoản mới chép mọi file có trong thư mục này (23/12/2026).
- **TC-MS-04** (P0 · CI · GĐ2) Hủy lúc preinst (`QA_FAIL_AT=preinst`).
  - Mong đợi: file cũ vẫn ở đúng chỗ, nội dung không đổi.
- **TC-MS-05** (P0 · CI · GĐ2) Hủy giữa lúc giải nén.
  - Mong đợi: `postrm abort-install` trả file cũ về chỗ. Chạy `dpkg --configure -a` rồi cài lại thì thành công.
  - Mất điện sau preinst (giết dpkg, 22/12/2026): file cũ còn ở `.caramos-adopt`; `dpkg --configure -a` không làm nốt được; cài lại thì thành công, không mất gì.
- **TC-MS-06** (P0 · CI · GĐ2) Hủy lúc postinst.
  - Mong đợi: gói ở trạng thái `half-configured`. `dpkg --configure -a` hoàn tất, không mất file.
- **TC-MS-07** (P0 · CI · GĐ2) Thư mục `xdg-cinnamon` có sẵn.
  - Điều kiện trước: thư mục gốc giả có `/etc/xdg/xdg-cinnamon/autostart/` và `/etc/xdg/xdg-cinnamon2d/autostart/` là thư mục thật, chứa các file mà migration đã ghi (checksum đã biết). Làm với ba trạng thái (22/12/2026): ISO 1.5.4 (2 file), 1.5.4.12 (3 file), và sau migration 20261215210000 (5 file ở thư mục đầu, 2 file ở thư mục sau).
  - Bước: cài `caramos-settings-cinnamon`.
  - Mong đợi: cài thành công; hai đường dẫn vẫn là thư mục; các file đó giờ thuộc gói (`dpkg -S`), không có `.dpkg-dist`, và cả hai thư mục có đủ 5 mục giống nhau. Gói không đặt symlink nào ở chỗ mà máy cũ có thư mục thật, và symlink nào gói đặt trong `/etc` cũng không phải conffile (`dpkg-query -W -f '${Conffiles}'`).
- **TC-MS-08** (P0 · CI · GĐ2) Chuyển hướng file và trigger. Từ 22/12/2026, MS-08, MS-09 và MS-10 chạy hai lượt: với gói giả (kế hoạch 2b), và với file thật (kế hoạch 2d) ở từng trạng thái có trên máy 1.x: 8 file của `cinnamon-common` và `nemo-data` trong Mint 22.3, và 3 file plugin của panel Xfce, trong đó file của Whisker, Docklike và khay không lúc nào mất.
  - Bước: cài gói giả làm chủ một file JS, cài `caramos-settings-cinnamon`, rồi nâng gói giả lên bản mới.
  - Mong đợi: `dpkg-divert --list` có mục chuyển hướng. Sau khi nâng, trigger áp lại bản vá vào file mới, kể cả khi hai gói được nâng trong cùng một lượt dpkg.
  - Lặp lại trên file đã bị vá sẵn như máy 1.x (22/12/2026): dạng đã biết thì về đúng md5 dpkg ghi rồi mới vá; dạng chưa biết thì để nguyên, có log `patch: waiting for <tên>, <đường dẫn> was edited before`, và được vá ở lần gói giả cập nhật sau. Đường dẫn có chuyển hướng nội bộ do migration tạo: gói nhận lại. Đường dẫn do gói khác hay quản trị máy chuyển hướng: không đụng tới, có log.
- **TC-MS-09** (P0 · CI · GĐ2) Bản vá không khớp.
  - Bước: nâng gói giả lên bản có nội dung làm bản vá không khớp.
  - Mong đợi: file đích là file gốc chưa vá, có log `patch: skipped <tên>, using upstream`, dpkg không lỗi. Bản vá gồm nhiều file thì cùng áp hoặc không áp file nào.
- **TC-MS-10** (P0 · CI · GĐ2) Gỡ và purge.
  - Mong đợi: không còn chuyển hướng, file gốc trở về tên gốc, không còn file nào của CaramOS trong các thư mục của gói. Kết quả như vậy cả khi gỡ một gói mới giải nén, chưa cấu hình. Riêng file của gói khác còn ở dạng vá chưa biết (MS-08) thì trở về đúng dạng đó (22/12/2026).
  - Giết dpkg ngay trước từng lệnh đổi file, lần lượt hết các lệnh, lúc cài, nâng cấp và gỡ: file ở đường dẫn gốc lúc nào cũng đọc được; làm lại thì sạch; purge thẳng thì không còn chuyển hướng. Lệnh giết phải tới cả tiến trình con đang vá file.
  - Bản cất riêng (`.real`) bị rỗng hay bị cụt như sau khi mất điện: nâng gói hay purge thì file đang dùng vẫn giữ nguyên nội dung, có log nêu file hỏng; gói chủ cập nhật thì trở lại bình thường.
- **TC-MS-11** (P0 · CI · GĐ2) Lớp chặn cuối khi cài nhầm bản.
  - Điều kiện trước: `/etc/linuxmint/info` có `EDITION="MATE"`.
  - Bước: cài thẳng từng gói CaramOS (meta, các gói cấu hình, `caramos-branding`) bằng `dpkg -i`, bỏ qua bước kiểm trước apt.
  - Mong đợi: preinst của mỗi gói thoát lỗi với thông báo rõ, không gói nào được giải nén, không có chuyển hướng nào. Đường chính, kiểm trước khi gọi apt, được test ở CONV-04 và HO-26. Nâng cấp một gói đã cài thì không bao giờ bị chặn. Gói chỉ cần một trong hai dấu hiệu là cài được: một dòng `EDITION` trong `/etc/linuxmint/info` ghi đúng bản, hoặc máy còn gói `mint-info-cinnamon` hay `mint-info-xfce` của bản đó, ở mọi trạng thái trừ đã gỡ. Nhờ vậy máy Xfce có cài thêm Cinnamon, nơi file ghi `EDITION="Cinnamon"`, vẫn cài được gói Xfce. Không có dấu hiệu nào thì từ chối; dòng bị biến thành ghi chú (`#EDITION=…`) hay tên chỉ gần giống (`Xfce Edge`) cũng không tính (sửa 23/12/2026).
- **TC-MS-12** (P0 · CI · GĐ2) Tạo sổ migration.
  - Điều kiện trước: không có `migrations.json`, không có `/etc/caramos-release`.
  - Mong đợi: sau khi cài `caramos-settings-common`, cả hai file đều có. Mọi migration trong sổ được đánh dấu "đã có gói thay", và sổ ghi máy được tạo bằng gói (dòng mà bước bàn giao đọc, HO-03). Các hàm caramos-ota đọc sổ (`parse_key_value_file`, `bootstrap_ledger`, `resolve_plan`) chạy trên thư mục gốc giả: không báo lỗi sổ, không còn migration nào phải chạy. Phần `caramos-ota --check` chạy trên VM cài từ ISO của GĐ2 (TC-ISO-08), vì `caramos-ota` đọc đường dẫn tuyệt đối, không chạy được trong thư mục gốc giả.
- **TC-MS-13** (P0 · CI · GĐ2) Đã có sổ thì không ghi đè.
  - Điều kiện trước: có sẵn `migrations.json` của một máy 1.6.
  - Mong đợi: sổ giữ nguyên nội dung.
- **TC-MS-14** (P0 · CI · GĐ2) Script của gói không gọi apt.
  - Bước: tìm trong mọi preinst, postinst, prerm, postrm, triggers.
  - Mong đợi: không có `apt`, `apt-get`, `apt-mark`. Việc đánh dấu cài thủ công do bên cài meta làm, và được kiểm ở HO-01, CONV-01, ISO-08: `apt-mark showmanual` có các gói settings, branding và caramos-ota.
- **TC-MS-15** (P0 · CI · GĐ2) Các file caramos-ota đang có vẫn chạy.
  - Mong đợi: khi các gói mới đã cài, các file `Xsession.d` 85, 90 và 96 của caramos-ota vẫn chạy y như cũ, không có điều kiện nào dựa vào gói mới. `97caramos-user-steps` của `caramos-settings-common` đứng sau `96caramos-login-actions` theo thứ tự tên file, nên chạy sau. Khóa nào có trong cả `zz_caramos-ota.gschema.override` lẫn `zz_caramos.gschema.override` thì giá trị của `zz_caramos` thắng (`gsettings get` trên schema đã biên dịch). Phần chạy thật trên máy được kiểm ở REG-16, REG-17 và LAB-02.
- **TC-MS-16** (P0 · CI · GĐ2) Bảng checksum và danh sách mặc định cũ đủ.
  - Bước: chạy lại script sinh bảng trên mọi ISO đã phát hành (1.0.x, 1.3.x, 1.4.0, 1.5.x, 1.6.x), ISO 1.7.0 và mọi migration, so với bảng trong gói.
  - Mong đợi: với mỗi file `/etc` mà gói nhận, kể cả nguồn Lotus, mọi checksum lịch sử đều có trong bảng. Danh sách "mặc định cũ" có mọi giá trị mà migration đặt, tới bản bàn giao: các migration của 1.6.x và các migration viết trong lúc chờ bàn giao. Danh sách này không có mặc định của chính Mint (so với ISO Mint 22.3). Migration ghi vào một đường dẫn chưa có trong danh sách theo dõi thì lần chạy báo lỗi, kèm đường dẫn (22/12/2026).
- **TC-MS-17** (P0 · CI · GĐ2) piuparts.
  - Bước: install/purge trên chroot noble, có `--extra-repo` của Mint, kho Lotus và kho cục bộ chứa caramos-ota vừa dựng với số `~testN` (2.6, 2.7).
  - Mong đợi: qua. Sau purge không còn diversion.
  - `/boot` đầy (22/12/2026, thiết kế 4.5 bước 3): cho `update-grub`, rồi `update-initramfs`, báo lỗi hết chỗ lúc `caramos-branding` được cấu hình. Mong đợi: dpkg vẫn thoát với mã 0, gói vẫn cấu hình xong, log ghi nguyên nhân; cấu hình lại khi hết lỗi thì cả hai lệnh được chạy lại. Gỡ và purge khi cả hai lệnh đều lỗi vẫn xong, không gói nào dở dang.
- **TC-MS-18** (P0 · CI · GĐ2) Trả bản gốc vào file bị chuyển hướng.
  - Điều kiện trước: gói giả `base-files` có `/etc/issue` là conffile; file trên đĩa đã bị sửa thành nội dung CaramOS (giống máy 1.x).
  - Bước: cài `caramos-branding`.
  - Mong đợi: `/etc/issue.distrib` có md5 đúng bằng md5 dpkg ghi trong Conffiles của gói giả; `/etc/issue` là symlink tới `/etc/caramos/identity/issue`. Nâng gói giả lên bản mới (conffile đổi) với dpkg không có `--force-confold`: không có câu hỏi nào. Lặp lại với một bản gốc mà không bản tham chiếu nào khớp: file giữ nguyên, có log, không lỗi.
  - Lặp lại cho file của gói khác (thiết kế 4.1.1, bảng cuối; anh quyết 21/12): gói giả `mint-artwork` có `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf` đã bị sửa như hook 0100, gói giả `ubuntu-system-adjustments` có `50_linuxmint.cfg` như hook 0200, và gói giả `systemd-zram-generator` có `zram-generator.conf` như migration v1_0_3 ghi. Riêng `50_linuxmint.cfg` thì được chuyển hướng: bản gốc nằm ở `50_linuxmint.cfg.distrib` (23/12/2026, ID-06). Sau khi cài `caramos-branding` và `caramos-settings-common`: file thêm vào (`60_caramos.cfg`, `00-caramos.conf` của zram; riêng `99_linuxmint.conf` không có file thêm vào, 22/12/2026) đã có trước khi file gốc được trả; file gốc có md5 đúng bằng md5 dpkg ghi; nâng gói giả lên bản có conffile mới thì không có câu hỏi. File có checksum không phải của CaramOS (người dùng đã sửa) thì giữ nguyên, có log.
  - Cài đặt zram của người dùng phải còn tác dụng, không chỉ còn file (22/12/2026). Chạy `zram-generator` trên thư mục gốc giả rồi xem kết quả: file của Mint hay của CaramOS thì có swap bằng nửa RAM; file người dùng đã tắt zram, hoặc đã xóa, thì không có swap; file đặt 512 MB, ưu tiên 5 thì đúng 512 MB, ưu tiên 5; file riêng `10-local.conf` của người quản trị trong `/etc/systemd/zram-generator.conf.d/` cũng vậy. Gỡ gói thì không còn symlink nào trong `/etc/systemd/zram-generator.conf.d/`.
  - `/etc/default/grub` (22/12/2026): chỉ dòng `GRUB_DISTRIBUTOR="CaramOS"` được đổi lại thành dòng của Mint. Thử với bốn nội dung: file của ISO 1.5.4 (md5 sau đó là `2dd326fda84206926add7d39ebbf6c24`), file của máy cài song song Windows (`GRUB_TIMEOUT=10`), file có `nomodeset`, file có tên do người dùng tự đặt (giữ nguyên hết).
- **TC-MS-19** (P0 · CI · GĐ1) `$DPKG_ROOT`.
  - Mong đợi: mọi đường dẫn tuyệt đối trong script của gói đều đi qua `$DPKG_ROOT` (kiểm bằng script lint). Chạy cả bộ MS trong thư mục gốc giả không chạm file nào ngoài thư mục đó (kiểm bằng `strace -e trace=file` hoặc so mtime của `/etc` thật).
- **TC-MS-20** (P0 · CI · GĐ2) Tên hệ điều hành khi giải nén `caramos-branding` bị ngắt.
  - Điều kiện trước: hai thư mục gốc giả, một giống máy 1.x (5 file nhận diện đã mang nội dung CaramOS), một giống máy Mint mới (file của Mint).
  - Bước: cài `caramos-branding`, cho hủy ở từng thời điểm: sau preinst, giữa lúc giải nén, trước postinst (`QA_FAIL_AT`). Các symlink nhận diện do postinst đặt (22/12/2026), nên giết dpkg cả ở từng bước của postinst.
  - Bước thêm (22/12/2026): giải nén `caramos-branding` và `caramos-settings-common`, rồi cấu hình cả hai, gõ tên theo cả hai thứ tự. Mong đợi: lần nào máy cũng có sổ migration ghi là tạo từ gói.
  - Bước thêm (22/12/2026): xóa hoặc làm rỗng từng file trong `os-release`, `lsb-release`, `issue`, `issue.net` rồi mới cài gói; và cài gói xong thì xóa cả `/etc/caramos`, rồi cài lại đúng bản đó, hoặc cài bản sau. Mong đợi: lần nào cũng cài thành công, và cả 5 đường dẫn đọc ra nội dung CaramOS.
  - Mong đợi: ở mọi thời điểm, cả 5 đường dẫn đều đọc ra một file có nội dung, không có symlink nào trỏ vào chỗ trống, và `/etc/caramos/identity/*` có trước khi symlink xuất hiện. Sau `dpkg --configure -a` hoặc cài lại, nội dung là của CaramOS.
- **TC-MS-21** (P0 · CI · GĐ2) Nguồn Lotus không bị trùng.
  - Điều kiện trước: chroot noble có `/etc/apt/sources.list.d/fcitx5-lotus.list` và `/etc/apt/keyrings/fcitx5-lotus.gpg` y như hook 0150 ghi.
  - Bước: cài `caramos-settings-common`, rồi chạy `apt-get update`.
  - Mong đợi: hai file thuộc gói (`dpkg -S`), không có `.dpkg-dist`, máy chỉ có một nguồn Lotus, và `apt-get update` không báo lỗi `Signed-By` mâu thuẫn.
- **TC-MS-22** (P0 · CI · GĐ3) Bốn file apt mỗi file một chủ sau khi chuyển máy (sửa 23/12/2026: `caramos-convert` không còn đặt file nào vào `/etc/apt`, thiết kế 4.6).
  - Điều kiện trước: thư mục gốc giả của một máy Mint đã cài `caramos-convert`; caramos-ota ở đây là gói giả có cùng các file, vì script của gói thật không chạy được trong thư mục gốc giả. Một thư mục gốc giả khác có thêm một nguồn Lotus và một nguồn PPA CaramOS mà người dùng tự thêm ở đường dẫn khác. Một thư mục nữa đã có sẵn file khác nội dung ở cả bốn đường dẫn: khóa Lotus cũ, nguồn đang tắt.
  - Bước: chạy việc chuyển máy cho tới lúc `caramos-convert` tự purge.
  - Mong đợi: cài `caramos-convert` xong mà chưa đồng ý thì `/etc/apt` không đổi. Không có câu hỏi dpkg nào. Sau khi xong, có đủ bốn file: nguồn và keyring PPA thuộc caramos-ota, nguồn và khóa Lotus thuộc `caramos-settings-common` (`dpkg -S`), không có `.dpkg-dist`. Nguồn Lotus của người dùng nằm trong `/var/lib/caramos/before-caramos/`, không quay lại `sources.list.d`. Việc cài hỏng khi chưa gói CaramOS nào được giải nén thì file của người dùng về đúng chỗ cũ, giống từng byte.

### 5.3 DEF – Mặc định

- **TC-DEF-01** (P0 · VM · GĐ2) Mặc định gsettings thắng file của Mint.
  - Bước: trên VM sạch đã cài gói, dùng tài khoản mới, đọc các khóa CaramOS đặt (theme, font, hình nền...).
  - Mong đợi: đúng giá trị CaramOS, không phải giá trị của `mint-artwork`. Trên bản Xfce, `gsettings get` không in cảnh báo dconf nào (22/12/2026: không gói nào của Xfce có file trong `/etc/dconf/db/local.d`, nên gói chung phải mang thư mục trống đó).
- **TC-DEF-02** (P0 · VM · GĐ2) Mục riêng cho từng desktop.
  - Mong đợi: khóa đặt cho Cinnamon không ảnh hưởng phiên Xfce, và ngược lại (QA-BOTH).
- **TC-DEF-03** (P0 · VM · GĐ4b) Cơ sở dữ liệu dconf hệ thống.
  - Bước: bàn giao trên QA-C-154 (bàn giao tự động, nên chạy lúc khởi động).
  - Mong đợi:
    - các file `local.d/00–03` của CaramOS không còn; có file mới `local.d/01-caramos-shortcuts` thuộc `caramos-settings-cinnamon` (đổi tên 22/12/2026, thiết kế 4.2);
    - phím tắt tùy chỉnh `custom0..2` vẫn có trong hệ thống: PrtSc, Super+Shift+S và phím clipboard chạy ở tài khoản mới và tài khoản cũ;
    - các khóa có schema giờ đến từ `zz_caramos.gschema.override` (`gsettings get` trả đúng giá trị ở tài khoản mới);
    - `dconf update` đã chạy trong lúc bàn giao, không có phiên nào mở (journal).
  - Lặp lại với một keyfile `00–03` đã sửa tay: file đó giữ nguyên, có log `adopt: kept user file`. Với `02-caramos-screenshot-keys` sửa lệnh của `custom0`: ở tài khoản mới, Super+Shift+S chạy lệnh đã sửa, hai phím kia vẫn như của CaramOS (22/12/2026).
- **TC-DEF-04** (P0 · VM · GĐ4b) Không chạy `dconf update` trong phiên đang mở.
  - Bước: chạy bàn giao tay từ Update Center lúc đang đăng nhập Cinnamon (bàn giao tự động không bao giờ chạy trong phiên, HO-24).
  - Mong đợi: Cinnamon không crash (journal không có lỗi của cinnamon), `dconf update` chỉ chạy ở lần khởi động sau.
- **TC-DEF-05** (P0 · VM · GĐ2) Thư mục cấu hình Cinnamon.
  - Mong đợi: trong phiên Cinnamon, `XDG_DATA_DIRS` bắt đầu bằng `/usr/share/cinnamon`, và `XDG_CONFIG_DIRS` có `/etc/xdg/xdg-cinnamon`. Trong phiên cinnamon2d (QA-2D), hai thư mục đó là `/usr/share/cinnamon2d` và `/etc/xdg/xdg-cinnamon2d`. Ở cả hai phiên, các file `.desktop` thay thế và các mục tự khởi động của CaramOS đều có hiệu lực (so danh sách app trong menu và các tiến trình tự khởi động).
- **TC-DEF-06** (P0 · VM · GĐ2) Thư mục cấu hình Xfce.
  - Đổi 22/12/2026 (kế hoạch 2d, thiết kế 4.1): file đã sửa tay trong `/etc/xdg/caramos-xfce` phải tiếp tục có tác dụng.
  - Mong đợi: máy không có `/etc/xdg/caramos-xfce` thì `XDG_CONFIG_DIRS` bắt đầu bằng `/usr/share/caramos/xfce`, rồi tới `/etc/xdg/xdg-xfce`. Máy có thư mục đó (máy 1.x còn file đã sửa tay, và mọi máy từ khi caramos-ota 1.6.0 đặt `caramos-order.menu` vào đó) thì thứ tự là `/etc/xdg/caramos-xfce`, `/usr/share/caramos/xfce`, `/etc/xdg/xdg-xfce`.
  - Mong đợi: tài khoản mới nhận panel, Whisker và Docklike của CaramOS; thư mục mở bằng Nemo; Thunar không có trong menu.
  - Thêm (24/12/2026): mở từ menu Start và từ biểu tượng ghim ở thanh tác vụ một app tự hỏi mật khẩu quản trị ("Nguồn Phần mềm") thì hiện cửa sổ hỏi mật khẩu. Mở một app từ biểu tượng ghim, gỡ Docklike khỏi thanh tác vụ, rồi đóng app đó: thanh tác vụ vẫn chạy.
  - Bước: đặt vào `/etc/xdg/caramos-xfce` một `xfce4-notifyd.xml` đã sửa thành góc trên bên trái, rồi đăng nhập một tài khoản mới. Mong đợi: thông báo hiện ở góc trên bên trái, mọi mặc định khác vẫn là của CaramOS. Ở GĐ4b làm lại trên máy 1.x, sửa file trước khi bàn giao.
  - Lưu ý: file cũ được gộp theo từng giá trị (xfconf) hoặc từng khóa (mục khởi động), nên dòng mà người quản trị đã xóa khỏi file 1.x sẽ lấy lại giá trị của CaramOS; muốn bật một mục khởi động bị ẩn (ví dụ Update Manager) bằng file riêng trong `/etc/xdg/caramos-xfce/autostart`, file đó phải có dòng `Hidden=false`. Việc xử lý khi bàn giao thuộc GĐ4b.
- **TC-DEF-07** (P1 · VM · GĐ2) File `.desktop` thay thế.
  - Mong đợi: các mục menu CaramOS ẩn hoặc đổi tên vẫn đúng, đọc từ thư mục thay thế chứ không sửa file của gói khác (kiểm bằng `debsums` của gói gốc: không có file bị đổi).
  - Các mục ẩn trên cả hai bản, đọc từ `/usr/share/{cinnamon,cinnamon2d,xfce4}/applications` (22/12/2026): Trình quản lý cập nhật, Trình quản lý phần mềm, Màn hình chào mừng của Mint, Fcitx 5, Fcitx 5 Migration Wizard, Keyboard layout viewer. Chương trình vẫn mở được bằng lệnh. Không file nào của CaramOS nằm trong `/usr/local`. Tệp vẫn hiện đúng icon trên thanh tác vụ, dù `nemo.desktop` của gói gốc không còn dòng `StartupWMClass`.
  - Mục "Sao chép đường dẫn vào clipboard" khi bấm chuột phải trong Tệp, trên cả hai bản, và trên màn hình nền của Cinnamon: tên tệp nào cũng được chép nguyên vẹn, chọn một tệp hay nhiều tệp. Nhiều tệp thì mỗi tệp một dòng, theo thứ tự đang hiện trong cửa sổ. Tệp trên ổ mạng thì chép đường dẫn trên máy; tệp không có đường dẫn trên máy (ví dụ trong Thùng rác) thì chép địa chỉ dễ đọc, không có `%20`.
- **TC-DEF-08** (P1 · VM · GĐ2) Logo theo cơ chế adjustments của Mint.
  - Mong đợi: logo CaramOS hiện trong mọi bộ icon. Sau khi chạy `mintsystem` lại, logo vẫn là của CaramOS.
  - Đọc icon sau khi khởi động lại máy, không phải ngay sau khi cài (22/12/2026): hôm nay máy nào cũng mất icon `start-here` của CaramOS ở lần khởi động đầu. Kiểm `start-here.png` cỡ 48 của hicolor, Yaru và HighContrast.
- **TC-DEF-09** (P0 · CI, VM · GĐ2) Dịch vụ tắt sẵn (22/12/2026, thiết kế 4.2).
  - Mong đợi: máy cài từ ISO mới có `cups-browsed`, `kerneloops`, `fwupd-refresh.timer` tắt; `ModemManager` tắt trên Xfce, bật trên Cinnamon; `earlyoom` và dịch vụ Lotus bật. Gói gốc lên bản mới thì vẫn tắt. Người dùng bật lại một dịch vụ thì bản CaramOS sau không tắt nó. Gỡ gói thì các dịch vụ bật lại, cài lại thì lại tắt.
  - Ở GĐ4b: máy 1.x đã bật lại `cups-browsed` rồi mới bàn giao thì vẫn bật; máy 1.x đã tắt dịch vụ của Lotus thì vẫn tắt.
- **TC-DEF-10** (P0 · VM · GĐ2) Màn đăng nhập (22/12/2026, thiết kế 4.1.1).
  - Mong đợi: máy cài từ ISO mới không có `/etc/lightdm/slick-greeter.conf`, và màn đăng nhập giống ảnh chụp trên ISO cũ: hình nền Sage Mist, theme, font, con trỏ, tên các tài khoản đọc được, có nút quay lại cạnh danh sách phiên. `gtk.css` trong nhà của tài khoản `lightdm` là symlink tới `/usr/share/caramos/greeter/gtk.css`.
  - Đổi hình nền trong phần cài đặt Màn đăng nhập của Mint: hình mới hiện ra, và cập nhật gói xong vẫn còn.

### 5.4 ID – Nhận diện

- **TC-ID-01** (P0 · VM · GĐ2) Nội dung các file nhận diện.
  - Mong đợi:
    - `/etc/os-release` có `NAME="CaramOS"`, `VERSION` đúng bản, `ID_LIKE` chứa `ubuntu`, `UBUNTU_CODENAME=noble`;
    - `/etc/linuxmint/info` có `CODENAME=zena` và `EDITION` đúng bản;
    - `/etc/lsb-release` có `DISTRIB_ID=CaramOS` và `DISTRIB_CODENAME=zena`;
    - `/etc/issue` và `/etc/issue.net` có chữ CaramOS và số phiên bản.
- **TC-ID-02** (P0 · VM · GĐ2) Chuyển hướng và symlink.
  - Mong đợi: `dpkg-divert --list` có đúng 6 mục của `caramos-branding`: `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net`, `/etc/linuxmint/info`, và `/etc/default/grub.d/50_linuxmint.cfg` của TC-ID-06 (sửa 24/12/2026, trước ghi 5). Mỗi đường dẫn trong 5 mục đầu là symlink tới `/etc/caramos/identity/<tên>`. `/etc/os-release` vẫn là symlink gốc của base-files tới `../usr/lib/os-release`. `cat /etc/os-release` ra nội dung CaramOS.
- **TC-ID-03** (P0 · VM · GĐ2) caramos-ota không ghi xuyên qua symlink (máy đã có chuyển hướng; máy 1.x chưa bàn giao được kiểm ở OTA-11).
  - Bước: chạy một lần ghi phiên bản.
  - Mong đợi: các file trong `/etc/caramos/identity/` được thay bằng cách ghi file tạm rồi đổi tên (kiểm inode đổi). Symlink giữ nguyên.
- **TC-ID-04** (P0 · VM · GĐ2) mintupgrade bị khóa (sửa 24/12/2026, từ 1.7.0.2: công cụ này nâng máy lên Mint 27 và gỡ mất Lotus, `caramos-desktop-<bản>` cùng `caramos-ky-so`).
  - Bước: `sudo apt install mintupgrade`. Rồi cài tay file `.deb` của nó, chạy `sudo mintupgrade` khi máy để tiếng Việt, và lần nữa khi để tiếng Anh.
  - Mong đợi: apt báo không có bản nào để cài. Lệnh hiện lời nhắn đúng ngôn ngữ, nhắc tới Trung tâm cập nhật, và không đổi gì trên máy. Kiểm tự động: `packages/caramos-desktop/tests/test_mintupgrade.py`.
- **TC-ID-04b** (P1 · tự động · GĐ4b) Máy đã lỡ lên Mint 27 bằng mintupgrade.
  - Mong đợi: `caramos-ota --check` gửi lượt đếm với mã `up-byhand`, nói máy cần bản sửa của CaramOS 2.0 rồi dừng, không cài gì. `--upgrade` cũng dừng, kết thúc bằng mã lỗi 1. Tên hệ điều hành giữ nguyên. Trung tâm cập nhật chỉ hiện trang nói về việc này. Kiểm ở `packages/caramos-ota/tests/test_moved_by_mint.py`.
- **TC-ID-05** (P0 · VM · GĐ4b) Bản gốc được trả lại trên máy 1.x.
  - Môi trường: QA-C-154 và QA-X-154 sau bàn giao (trên máy 1.x các file này đã bị CaramOS sửa từ lúc dựng ISO).
  - Mong đợi: `dpkg --verify base-files mint-info-<bản> ubuntu-system-adjustments` không báo file nào trong 6 file nhận diện và `50_linuxmint.cfg`. Với file đang bị chuyển hướng, dpkg 1.22.6 chỉ báo khi file mất, không so nội dung (23/12/2026), nên phải so thêm md5: từng file `.distrib`, trong đó có `/etc/default/grub.d/50_linuxmint.cfg.distrib`, khớp với md5 trong `dpkg-query -W -f '${Conffiles}\n' <gói>` hoặc trong file `md5sums` của gói. Chạy tay `apt install --reinstall base-files mint-info-<bản>` trong Terminal: không có câu hỏi nào, tên máy vẫn là CaramOS.
  - File của gói khác (thiết kế 4.1.1, bảng cuối; anh quyết 21/12):
    - `dpkg --verify mint-artwork bash systemd-zram-generator` không báo `99_linuxmint.conf`, `/etc/skel/.bashrc`, `/etc/skel/.profile` hay `zram-generator.conf`;
    - `/etc/default/grub` có dòng `GRUB_DISTRIBUTOR` của Mint. Trên hai VM này (một hệ điều hành) md5 của file khớp với md5 ucf ghi trong `/var/lib/ucf/hashfile`; máy cài song song Windows thì không khớp, vì trình cài đặt đã đổi `GRUB_TIMEOUT` (22/12/2026);
    - các file thêm vào của CaramOS có mặt (màn đăng nhập không có file nào như vậy, 22/12/2026), và máy chạy y như trước bàn giao: màn đăng nhập cùng hình nền và theme, `zramctl` cùng cỡ và cách nén (so golden);
    - `apt install --reinstall mint-artwork systemd-zram-generator`: không có câu hỏi nào;
    - trên một bản sao có `99_linuxmint.conf` đã sửa tay: file giữ nguyên, có log.
- **TC-ID-06** (P0 · VM · GĐ2) GRUB.
  - Mong đợi: có `/etc/default/grub.d/60_caramos.cfg` với `GRUB_DISTRIBUTOR="CaramOS"` và `GRUB_DISABLE_OS_PROBER=false`. Không còn `50_linuxmint.cfg`; `50_linuxmint.cfg.distrib` có nội dung gốc của Mint (md5 khớp dpkg). Không file `.cfg` nào khác trong thư mục đặt `GRUB_DISTRIBUTOR`. `efibootmgr` vẫn có mục CaramOS cũ. Sau `update-grub` và cài lại `grub-efi-amd64-signed`, không có mục EFI mới.
  - Phần CI (23/12/2026): `test_boot_name.py` hỏi `grub-install` thật xem nó lấy tên nào, với mọi thứ tự mà thư mục có thể trả về; lần nào cũng phải là CaramOS. Cùng file đó thử mọi việc dpkg có thể làm với file của Mint: bản mới cùng nội dung, bản mới khác nội dung, cài lại, gỡ, purge, file người dùng đã sửa, file đã bị xóa.
  - Máy ảo UEFI, đĩa đã có Ubuntu (23/12/2026): cài bằng ISO mới. `efibootmgr` có mục "CaramOS" (`EFI/caramos`) đứng đầu, mục "Ubuntu" và thư mục `EFI/ubuntu` không đổi, cả hai hệ điều hành đều khởi động được. Cài một lần mà đạt thì chưa nói lên điều gì, vì trước khi sửa cũng có khoảng một nửa số lần đạt; phần CI mới là chỗ chứng minh.
- **TC-ID-07** (P1 · VM · GĐ2) Mã bản Mint đến từ bảng của caramos-ota.
  - Bước: giả lập caramos-ota có bảng ghi một bản Mint mới cho noble, chạy một lần ghi phiên bản.
  - Mong đợi: `/etc/linuxmint/info` và `/etc/lsb-release` mang mã mới. Không có file `.distrib` nào bị đọc (log).
- **TC-ID-08** (P0 · CI hằng ngày · GĐ2) Bản tham chiếu của file gốc còn khớp với gói hiện tại của Mint và Ubuntu (rà soát vòng 5).
  - Bước: mỗi ngày, tải bản mới nhất của base-files, `mint-info-cinnamon`, `mint-info-xfce`, `ubuntu-system-adjustments` và các gói ở bảng cuối 4.1.1 của thiết kế (mint-artwork, bash, systemd-zram-generator) cho noble, tính md5 của từng file được trả bản gốc, so với bản tham chiếu mà `caramos-branding` và `caramos-settings-common` mang. Kiểm thêm ba điều (22/12/2026): `.bashrc` và `.profile` của bash không có chữ `mint`; mẫu `/etc/default/grub` của `grub2-common` còn đúng dòng `GRUB_DISTRIBUTOR` mà gói đặt lại; file adjustments logo của `mint-artwork` còn đúng 17 đường dẫn đích.
  - Mong đợi: mọi file có một bản tham chiếu cùng md5. File nào không có thì lần chạy mở issue (hoặc thêm bình luận vào issue đang mở), kèm tên gói, số phiên bản và đường dẫn, như CIN-01. Không tải được gói thì lần chạy đỏ, không mở issue.
  - Tới 1.7.0, các bản tham chiếu chỉ có trên nhánh, còn lịch chạy hằng ngày chỉ chạy từ `main`. Nên workflow nằm trên `main` và lấy mã từ nhánh bằng `ref: caramos-1.7-packages`, còn bản trên nhánh không có `ref:`, đúng như CIN-01 ([research/phase-2-notes.md](research/phase-2-notes.md), mục 10).

### 5.5 CIN – Bản vá Cinnamon

- **TC-CIN-01** (P0 · CI hằng ngày · GĐ1) Áp thử mọi bản vá.
  - Bước: tải gói `cinnamon` mới nhất từ kho Mint (zena), áp mọi bản vá. Chạy mỗi ngày bằng `cinnamon-patches.yml` trên `main`, không chạy trên PR (anh quyết 21/12).
  - Mong đợi: mọi bản vá khớp. Bản nào không khớp thì lần chạy hằng ngày mở issue (hoặc thêm bình luận vào issue đang mở), kèm tên bản vá. Không tải được gói từ kho Mint thì lần chạy đỏ, không mở issue.
  - Từ kế hoạch 2d (22/12/2026): bước kiểm áp chính các file vá trong gói, bằng đúng lệnh `patch` mà gói dùng, vào `cinnamon-common`, `nemo-data` và `mintreport` mới nhất. Chừng nào máy 1.x còn dùng các hàm vá của caramos-ota, nó so thêm: file vá và hàm phải cho ra cùng một nội dung; khác nhau, hoặc chỉ một bên áp được, thì cũng mở issue.
  - Từ GĐ2 (anh quyết 21/12): bước kiểm dùng khóa công khai của kho Mint có trong repo để kiểm chữ ký của file `Release` (chữ ký nằm trong `Release.gpg`; Mint không có `InRelease`), rồi so từng `Packages.gz` với mã băm ghi trong `Release`. Khóa đã so dấu vân tay với dấu Mint công bố. Chữ ký sai không bao giờ được tính là "mọi bản vá khớp".
- **TC-CIN-02** (P0 · VM · GĐ2) Bản vá có tác dụng.
  - Mong đợi: mỗi bản vá có một kiểm đo được, chạy bằng script trong VM qua `org.Cinnamon.Eval` hoặc ảnh chụp:
    - taskbar 3 vùng: icon app ghim cỡ 32 px, app đang chạy có chấm bên dưới (đọc kích thước actor);
    - khay hệ thống: thứ tự icon đúng danh sách của CaramOS (đọc thứ tự actor), icon đúng cỡ mà kiểu CaramOS Looks đang dùng đặt, bản vá không ép cỡ. Kiểu mặc định là 16 px, giống 1.6.0 (sửa 24/12/2026, trước ghi 18 px);
    - lịch âm: ô ngày 1/1 âm lịch của tháng hiện có chữ âm lịch đúng;
    - hình nền: trang Hình nền hiện tên CaramOS thay vì tên file;
    - mật khẩu (H-1200): gõ vào ô mật khẩu bằng Lotus, chuỗi preedit không hiện chữ rõ;
    - chỗ trống trên taskbar: có 10 cửa sổ mở thì các app ghim vẫn đủ chỗ, không bị đẩy ra ngoài (đọc vị trí actor).
- **TC-CIN-03** (P0 · VM · GĐ2) Cinnamon cập nhật.
  - Bước: cài một bản `cinnamon` mới hơn (dựng lại từ nguồn với số phiên bản tăng).
  - Mong đợi: trigger áp lại bản vá, Cinnamon khởi động bình thường, CIN-02 vẫn qua.
  - Trong lúc apt đang cập nhật, các file đã vá vẫn là của bản cũ cho tới khi trigger chạy ở cuối. Trong cùng loạt 6.6 thì không sao, vì 8 file này không đổi. Khi CaramOS chuyển sang một loạt Cinnamon mới, thêm một lần thử: tắt máy ảo (`virsh destroy`) giữa lúc cập nhật, rồi khởi động lại và chạy `dpkg --configure -a`; Cinnamon phải lên được (22/12/2026).
- **TC-CIN-04** (P0 · VM · GĐ2) Bản vá không khớp trên máy thật.
  - Bước: cài một `cinnamon` có file đã đổi làm bản vá không khớp.
  - Mong đợi: Cinnamon chạy với file gốc (không màn hình đen), journal có log bỏ qua bản vá.
- **TC-CIN-05** (P1 · VM · GĐ2) Applet của CaramOS (Cinnamenu, các applet Task17).
  - Mong đợi: chạy đúng, không phụ thuộc mạng lúc cài. Gói không ghi đè file nào trong thư mục applet của Mint; thứ duy nhất nó thêm vào đó là `settings-override.json` của danh sách cửa sổ và của applet âm thanh (22/12/2026). Tài khoản dùng tiếng Việt thấy "Tất cả ứng dụng" trong menu Start dù thư mục của tài khoản không có `~/.local/share/locale`; cửa sổ "Tìm tập tin..." của menu Start và các cửa sổ của applet Thời tiết cũng là tiếng Việt. Tài khoản tạo mới có ba link trong `~/.local/share/locale/vi/LC_MESSAGES`, nên cửa sổ "Giới thiệu" của menu Start và tên phím tắt của nó trong cài đặt bàn phím cũng là tiếng Việt. Kính lúp cạnh kết quả tìm trên web của menu Start nhìn rõ ở cả giao diện sáng và tối. Ở GĐ4b, trên máy cài từ ISO 1.3.4 trở đi: file cài đặt menu Start của tài khoản cũ giữ nguyên từng byte, kể cả khi người dùng đã tắt icon nhóm (cỡ 0).

### 5.6 RUN – Bộ chạy theo người dùng

- **TC-RUN-01** (P0 · VM · GĐ2) Tài khoản mới.
  - Bước: tạo tài khoản mới trên máy cài từ ISO mới, đăng nhập.
  - Mong đợi: stamp được ghi ở bước mới nhất, không bước nào chạy (log của bộ chạy), giao diện CaramOS đúng. Chạy cả trên VM dùng llvmpipe (không có driver đồ họa), nơi `96caramos-cinnamon-effects` ghi dconf ngay trước bộ chạy ở lần đăng nhập đầu: tài khoản vẫn được coi là mới.
- **TC-RUN-02** (P0 · VM · GĐ4b) Tài khoản đã có, sạch.
  - Mong đợi: sau bàn giao, `/var/lib/caramos/accounts.json` có uid của mọi tài khoản thật với chế độ `handover`. Ở lần đăng nhập sau, stamp được ghi bằng chính người dùng đó ở bước nền, không bước nào làm lại việc migration đã làm.
- **TC-RUN-03** (P0 · VM · GĐ4b) Bước chỉ sửa giá trị còn là mặc định cũ.
  - Bước: thêm một bước thử đổi khóa X. Một tài khoản để X ở mặc định cũ, một tài khoản đã chỉnh X.
  - Mong đợi: tài khoản thứ nhất đổi, tài khoản thứ hai giữ nguyên.
- **TC-RUN-04** (P0 · VM · GĐ4b) Lựa chọn Tùy biến trùng mặc định cũ.
  - Mong đợi: bộ chạy nhận ra đó là lựa chọn Tùy biến (trạng thái của Tùy biến) và không đổi.
- **TC-RUN-05** (P0 · VM · GĐ4b) Hàng đợi theo người dùng.
  - Điều kiện trước: `QUEUE_DIR` có việc chờ cho một tài khoản.
  - Mong đợi: bàn giao (chạy bằng root) không chạm vào hàng đợi. Ở lần đăng nhập sau, `96caramos-login-actions` của caramos-ota chạy việc chờ trước, rồi `97caramos-user-steps` mới đặt stamp và chạy các bước, và tất cả chạy trước khi desktop lên (xem thứ tự trong log).
- **TC-RUN-06** (P0 · VM · GĐ4b) Thư mục nhà mã hóa (QA-ECRYPT).
  - Mong đợi: lúc bàn giao, thư mục nhà mã hóa chưa mở mà uid vẫn có trong `accounts.json`. Lần đăng nhập đầu sau bàn giao, tài khoản được coi là tài khoản cũ (stamp ở bước nền), giao diện không bị đổi sai.
- **TC-RUN-07** (P0 · VM · GĐ4b) Nhiều tài khoản (QA-MULTI).
  - Mong đợi: mỗi tài khoản có stamp riêng do chính nó ghi (`stat` ra đúng uid). Tài khoản có trong `accounts.json` nhưng chưa đăng nhập lần nào được coi là tài khoản cũ. Tài khoản tạo sau bàn giao được coi là mới (stamp ở bước mới nhất), kể cả khi `96caramos-cinnamon-effects` vừa ghi dconf cho nó ở lần đăng nhập đầu (VM dùng llvmpipe).
- **TC-RUN-08** (P1 · VM · GĐ4b) Hai desktop (QA-BOTH).
  - Mong đợi: tài khoản Cinnamon chạy các bước của Cinnamon, tài khoản Xfce chạy các bước của Xfce. Chuyển phiên không làm hỏng gì.
- **TC-RUN-09** (P0 · VM · GĐ2) Không có `dconf update` trong phiên.
  - Bước: theo dõi tiến trình suốt lúc đăng nhập (`auditctl` hoặc `execsnoop`).
  - Mong đợi: không có lần chạy `dconf update` nào.
- **TC-RUN-10** (P1 · VM · GĐ2) Tốc độ.
  - Mong đợi: khi đã cập nhật đủ, file `97caramos-user-steps` xong dưới 200 ms và không gọi Python, đo thời gian chạy chính file đó (22/12/2026; lúc này bộ chạy không được gọi, nên không có log để đo). Lần có bước mới thì đo trong log của bộ chạy.
- **TC-RUN-11** (P0 · VM · GĐ3) Chế độ chuyển máy Mint.
  - Mong đợi: `accounts.json` có các uid của máy Mint với chế độ `converted`. Lần đăng nhập đầu của mỗi tài khoản cũ: bản sao được ghi trước, gồm cả `~/.config/cinnamon/spices/` và `~/.config/xfce4/panel/`; rồi các khóa và kênh xfconf mà CaramOS đặt mặc định bị đặt lại và hai thư mục kia được dời đi, nên tài khoản mang giao diện CaramOS, kể cả app ghim trên panel. Tài liệu và dữ liệu app không đổi (so sha256 của `~/Documents`, `~/.mozilla`). Lần đăng nhập sau không áp lại, kể cả khi đồng hồ máy chạy chậm hơn lúc chuyển. Thư mục nhà đã qua một lần chuyển máy trước (mã khác trong mốc và trong bản sao): tài khoản được chuyển, cài đặt Mint hiện tại được lưu vào bản sao mới, bản sao cũ còn nguyên dưới tên khác (22/12/2026).
- **TC-RUN-12** (P1 · VM · GĐ3) Trả lại giao diện Mint.
  - Bước: chạy `caramos-restore-mint-look` bằng tài khoản đó, đăng xuất rồi đăng nhập lại.
  - Mong đợi: các giá trị dconf của riêng tài khoản, các kênh Xfce và hai thư mục `spices`, `panel` khớp với lúc trước khi chuyển (trừ các khóa Mint tự đổi khi đăng nhập, liệt kê trong danh sách cho phép). Lệnh `caramos-restore-look` của caramos-ota trên Xfce vẫn làm đúng việc cũ của nó.
- **TC-RUN-13** (P0 · VM · GĐ4b) Root không ghi gì vào thư mục nhà.
  - Bước: tạo file mốc thời gian, bàn giao, rồi `find /home -newer <mốc> -user root`.
  - Mong đợi: không có kết quả nào.
- **TC-RUN-14** (P1 · VM · GĐ4b) Thư mục nhà có dấu vết CaramOS mà uid không có trong danh sách (giống tài khoản mạng SSSD, LDAP).
  - Bước: sau bàn giao, xóa uid của một tài khoản đã dùng khỏi `accounts.json`, rồi đăng nhập bằng tài khoản đó.
  - Mong đợi: bộ chạy thấy `~/.config/dconf/user` hoặc `~/.local/state/caramos/login-actions.json` có ngày ghi trước dấu xong của bàn giao, và coi đó là tài khoản cũ (stamp ở bước nền), không coi là tài khoản mới. Cài đặt của tài khoản không bị đổi sai.
- **TC-RUN-15** (P0 · VM · GĐ2) Bộ chạy chạy ở lần đăng nhập thường.
  - Điều kiện trước: máy cài từ ISO mới, một tài khoản đăng nhập bằng mật khẩu (không tự đăng nhập), hàng đợi trống. Cài một bản thử có thêm một bước mới.
  - Mong đợi: ở lần đăng nhập sau, `97caramos-user-steps` chạy bước mới trước khi desktop lên, dù `96caramos-login-actions` không có việc gì để làm.

### 5.7 HO – Bàn giao

Mọi test HO chạy qua đường OTA tự động trên VM, trừ khi ghi khác.

- **TC-HO-01** (P0 · VM · GĐ4b) Bàn giao chuẩn.
  - Môi trường: QA-C-160 và QA-X-160.
  - Mong đợi: kết quả "xong", máy đạt M2, `qa-golden diff` sạch. Báo cáo hằng ngày gửi `version` là bản mới, không còn `wait`. `apt-mark showmanual` có các gói settings, branding và caramos-ota. Có dấu xong `/var/lib/caramos/handover-done`.
  - Thêm (23/12/2026): QA-X-160 cài từ ISO 1.6.0 có Whisker và khay hệ thống chạy trong thanh tác vụ mà Docklike thì không. Sau bàn giao cả ba chạy trong thanh tác vụ (không còn tiến trình `wrapper-2.0` của chúng), và `dpkg-divert --list` giống của QA-X-154 sau bàn giao.
- **TC-HO-02** (P0 · VM · GĐ4b) Đã xong thì không chạy lại, dở dang thì làm nốt.
  - Bước: sau bàn giao xong, ép chạy lại bước bàn giao. Trên một bản sao khác, cho bàn giao dừng ngay sau bước 3 (gói đã cài, chưa có dấu xong), rồi để lần kiểm sau chạy.
  - Mong đợi: lần ép chạy lại thoát ngay, không gọi apt (log), kết quả "xong". Trên bản sao dừng giữa chừng, dù dòng của bản bàn giao đã về 0% (23/12/2026), lần kiểm sau chạy lại bước 3 tới 5: các file dconf `00–03` cũ bị xóa, `accounts.json` có đủ tài khoản, có dấu xong, máy đạt M2. Việc có sẵn `caramos-settings-common` không làm bàn giao thoát sớm.
- **TC-HO-03** (P0 · VM · GĐ4b) Không chạy lúc dựng ISO, thoát ngay trên máy cài từ ISO.
  - Bước: dựng ISO từ gói với bản thử của caramos-ota có bước bàn giao, xem log của `ota_bootstrap`. Cài một máy từ ISO 1.7.0, rồi cho lên caramos-ota có bước bàn giao.
  - Mong đợi: `ota_bootstrap` không chạy migration nào. Trên máy đã cài, bước bàn giao đọc thấy sổ ghi máy được tạo bằng gói, thoát ngay, không gọi apt, không truy cập PPA, kết quả "xong".
- **TC-HO-04** (P0 · VM · GĐ4b) Chưa tới lượt phát dần.
  - Bước: đặt tỷ lệ phát 5%, máy ở nhóm 50.
  - Mong đợi: kết quả "chờ", lý do `rollout`. Không thông báo cho người dùng, không đánh dấu đã chạy, phiên bản không tăng, lần kiểm sau thử lại.
- **TC-HO-05** (P0 · VM · GĐ4b) Máy chủ phát dần không trả lời.
  - Mong đợi: "chờ", lý do `rollout-unreachable`. Máy không tự coi là đã tới lượt. Đặt đồng hồ VM sau 14 ngày kể từ lần hỏi hụt đầu tiên: bàn giao chạy, kể cả khi máy chủ vẫn không trả lời (đổi 22/12/2026, thiết kế 4.1.3).
- **TC-HO-06** (P0 · VM · GĐ4b) Gói chưa Published.
  - Bước: trên PPA thử, đưa caramos-ota có bước bàn giao lên khi `caramos-desktop` của cùng bản chưa Published.
  - Mong đợi: "chờ", lý do `not-published`. Khi gói lên kho, lần kiểm sau bàn giao xong.
- **TC-HO-07a** (P0 · VM · GĐ4b) Thiếu chỗ, dọn được (QA-DISK với file lớn đặt trong cache apt).
  - Mong đợi: máy tự dọn cache apt và kernel cũ, rồi bàn giao xong trong cùng lần kiểm.
- **TC-HO-07b** (P0 · VM · GĐ4b) Thiếu chỗ, dọn không đủ (QA-DISK với file lớn trong thư mục người dùng).
  - Mong đợi: "chờ", lý do `disk`. Update Center báo rõ cần giải phóng bao nhiêu MB. Xóa file đi thì lần kiểm sau bàn giao xong.
  - Riêng `/boot` nằm ở phân vùng riêng, còn trống hơn 32 MB nhưng không đủ cho một initrd (22/12/2026): bàn giao xong, không báo lỗi, không gói nào dở dang, log ghi nguyên nhân, máy khởi động lại bình thường bằng initrd cũ.
  - `/boot` ở phân vùng riêng và chỉ đọc (`mount -o remount,ro /boot`, thêm `ro` vào `/etc/fstab`; 23/12/2026): "chờ", lý do `disk`, Update Center nói `/boot` đang bị khóa ghi và mời bấm "Nhờ giúp đỡ". Không gói nào được cài, không báo lỗi. Cho ghi lại thì lần kiểm sau bàn giao xong.
  - Ổ đầy đúng lúc bàn giao cài lại `cinnamon-common` (máy có file lịch của Cinnamon đã bị sửa tay; 23/12/2026): `dpkg -l` không còn gói nào của CaramOS dở dang, và các file cũ của CaramOS 1.x trong `/etc/dconf/db/local.d` đã được dọn. Máy chưa làm xong được thì chưa có `/var/lib/caramos/handover-done`, vẫn đăng nhập bình thường, và lần kiểm sau làm tiếp.
- **TC-HO-08** (P0 · VM · GĐ4b) PPA bị tắt (QA-PPA-OFF).
  - Mong đợi (máy đã có bản caramos-ota mới, rồi PPA mới bị tắt): "chờ", lý do `ppa-disabled`. Update Center có thông báo và nút "Bật lại nguồn cập nhật CaramOS". Bấm nút, nhập mật khẩu, thì nguồn được bật, lần kiểm sau bàn giao xong.
  - Thêm (23/12/2026): trên một bản sao khác, xóa hẳn file nguồn của PPA. Kết quả phải giống hệt.
- **TC-HO-08b** (P1 · VM · GĐ4b) PPA bị tắt từ trước, máy không nhận được bản caramos-ota mới.
  - Bước: đăng một thông báo thử trên kênh thông báo, nhắm các bản cũ hơn 1.7.0.
  - Mong đợi: máy hiện thông báo có link hướng dẫn bật lại nguồn. Bật lại theo hướng dẫn thì máy cập nhật và bàn giao bình thường.
- **TC-HO-09** (P0 · VM · GĐ4b) Gói bị giữ (QA-HOLD).
  - Mong đợi: "chờ", lý do `held`. Thông báo trong Update Center nêu đúng tên gói `xfce4-whiskermenu-plugin` và đúng lệnh `sudo apt-mark unhold xfce4-whiskermenu-plugin`. Chạy lệnh đó thì lần kiểm sau bàn giao xong, thanh tác vụ của các tài khoản vẫn như trước.
  - Thêm (23/12/2026): trên một bản sao của QA-C-154 chỉ giữ `fcitx5` ở bản cũ hơn, bàn giao xong, `fcitx5` vẫn bị giữ và vẫn ở phiên bản cũ.
- **TC-HO-10** (P1 · VM · GĐ4b) Apt đang bận.
  - Bước: giữ khóa dpkg bằng một tiến trình khác lúc bàn giao.
  - Mong đợi: "chờ", lý do `apt-busy`, không thông báo.
- **TC-HO-11** (P1 · VM · GĐ4b) overlayroot.
  - Mong đợi: "chờ", lý do `overlayroot`, không ghi gì xuống đĩa.
- **TC-HO-12** (P0 · VM · GĐ4b) Người dùng bấm "Cập nhật ngay".
  - Điều kiện trước (22/12/2026): máy ở nhóm 50, tỷ lệ 5%. Lúc này cổng giữ lại cả caramos-ota mang bước bàn giao, nên Update Center báo đã cập nhật và không có nút. Chạy `sudo apt install caramos-ota` để có bản mới, rồi mở lại Update Center.
  - Mong đợi: bỏ qua lượt phát dần và bàn giao xong. Thiếu chỗ hay PPA bị tắt thì xử lý như HO-07a, HO-07b và HO-08: dọn được thì dọn rồi chạy, không thì vẫn chờ.
- **TC-HO-13** (P0 · VM · GĐ4b) Cắt điện (dùng `virsh destroy`) ở 5 thời điểm: trước giải nén, giữa giải nén, giữa postinst, sau bước 3 mà trước bước 4 (gói đã cài, chưa dọn file cũ), giữa bước đánh dấu.
  - Mong đợi: mỗi lần, máy khởi động lại bình thường, đăng nhập được. Lần kiểm OTA sau tự hoàn tất. `dpkg --audit` rỗng. Không thiếu file nào trong `/etc` (so golden). Ở thời điểm thứ tư, lần kiểm sau làm nốt bước 4 và 5 (HO-02). Lần đăng nhập đầu tiên sau mỗi lần cắt điện gõ được tiếng Việt (23/12/2026).
- **TC-HO-14** (P0 · VM · GĐ4b) Sửa bằng OTA sau.
  - Bước: cố ý làm bàn giao lỗi (bản thử có lỗi), dừng dòng của bản đó ở 0%, rồi gửi bản sửa với số phiên bản mới, có `HANDOVER_RELEASE` bằng chính số mới đó và dòng 5% riêng (22/12/2026, thiết kế 4.5).
  - Mong đợi:
    - Lần kiểm tự động không cài lại bản lỗi: `FAILED_BEFORE`, có thông báo lỗi cho người dùng. Riêng bàn giao đã bắt đầu dở thì được chạy tiếp ở mỗi lần khởi động, nhiều nhất ba lần (sửa 24/12/2026 theo thiết kế 4.5).
    - Bản sửa có khóa cập nhật khác, vì `auto_update.py` so `update_key(update)` của bản đang có với bản đã lỗi. Nên lần kiểm tự động sau chạy bản sửa mà không cần người bấm. Bàn giao xong.
    - Máy đã nghe 0% cho bản lỗi, rồi bị chặn đường tới trang CaramOS, vẫn bàn giao bằng bản sửa sau 14 ngày.
- **TC-HO-15** (P0 · VM · GĐ4b) App đã gỡ không quay lại.
  - Môi trường: QA-C-154, đã gỡ VLC.
  - Mong đợi: sau bàn giao, VLC vẫn không có. Bàn giao cài với `--no-install-recommends` (xem log apt).
  - Thêm (23/12/2026), hai trường hợp của app Mint, trên các bản sao khác:
    - Gỡ Lịch (`gnome-calendar`), là app mà gói tổng của Mint không cần: Lịch không quay lại, và máy có đủ các gói, kể cả `caramos-desktop-cinnamon`.
    - Gỡ `bulky` trên QA-C-154, `mugshot` trên QA-X-154, `mintbackup` trên cả hai (mỗi app kéo theo `mint-meta-<bản>`): app không quay lại. Máy có `caramos-settings-common`, `caramos-settings-<bản>` và `caramos-branding`, không có `caramos-desktop-<bản>`, và log ghi tên app. Người dùng không thấy gì khác.
- **TC-HO-16** (P0 · VM · GĐ4b) File `/etc` người dùng đã sửa (QA-ETC).
  - Mong đợi: file giữ nguyên, có `.dpkg-dist`, log có dòng `adopt: kept user file`, không có câu hỏi dpkg.
- **TC-HO-17** (P0 · VM · GĐ4b) Máy tắt lâu (QA-OFFLINE).
  - Mong đợi: bật lại thì đi hết chuỗi cập nhật, bàn giao xong, đạt M2.
- **TC-HO-18** (P1 · VM · GĐ4b) Có PPA khác và Flatpak (QA-OTHERPPA).
  - Mong đợi: bàn giao không đụng tới các nguồn đó. Flatpak vẫn chạy.
- **TC-HO-19** (P0 · VM · GĐ4b) Đánh dấu "đã có gói thay".
  - Bước: đưa lên một bản thử có một migration mới hơn bước bàn giao, được đánh dấu "đã có gói thay".
  - Mong đợi: trên máy đã bàn giao, migration đó không chạy. Nếu gói có bước theo người dùng làm cùng việc đó, bước này chạy ở lần đăng nhập sau của tài khoản đã có (`baseline` trong `accounts.json` nhỏ hơn số của bước, 23/12/2026). Trên máy đang chờ bàn giao (như HO-04), migration đó vẫn chạy, bước bàn giao vẫn chờ, và phiên bản không tăng.
- **TC-HO-20** (P0 · VM · GĐ4b) Máy bàn giao giống máy cài mới.
  - Bước: bàn giao QA-C-152, QA-X-152, QA-C-154 (trước khi áp bộ "đã chỉnh"), QA-X-154 (trước khi áp bộ "đã chỉnh"), QA-C-160, QA-X-160 (23/12/2026), rồi `qa-golden diff` với máy cài từ ISO 1.7.0 đã cập nhật lên cùng bản.
  - Mong đợi: không có khác biệt ngoài danh sách cho phép. Kiểm cả phần giao diện của 1.6.x.
- **TC-HO-21** (P0 · VM · GĐ4b) Không có file bị coi nhầm là người dùng sửa.
  - Môi trường: QA-C-1012, QA-C-133, QA-C-140, QA-C-152, QA-X-152, QA-C-160, QA-X-160 sạch. Hai máy 1.6.0 cài từ đúng ISO đã phát hành (23/12/2026).
  - Mong đợi: log bàn giao không có dòng `adopt: kept user file` nào.
- **TC-HO-22** (P1 · VM · GĐ4b) Máy đang "chờ" vẫn nhận cập nhật hệ thống.
  - Môi trường: QA-PPA-OFF.
  - Mong đợi: cập nhật hệ thống chạy nền vẫn nâng được gói Ubuntu/Mint.
- **TC-HO-23** (P0 · VM · GĐ4b) Công cụ Mint sau bàn giao.
  - Mong đợi: Software Sources, Driver Manager đều mở và chạy. mintupgrade chỉ hiện lời nhắn (TC-ID-04).
- **TC-HO-24** (P0 · VM · GĐ4b) Bàn giao chạy lúc khởi động.
  - Bước: lần cập nhật tự động diễn ra khi có người đang đăng nhập.
  - Mong đợi: bàn giao không chạy trong phiên; lý do chờ `in-use`. Trong lần kiểm đó, các gói của bàn giao đã được tải sẵn (`/var/cache/apt/archives`). Ở lần khởi động sau, bàn giao chạy trước màn đăng nhập (màn Plymouth) và chỉ cài từ gói đã tải (log apt không có dòng tải nào), rồi máy vào màn đăng nhập bình thường. Chạy tay từ Update Center thì bàn giao chạy ngay và đề nghị khởi động lại.
- **TC-HO-25** (P0 · VM · GĐ4b) Dọn file sót của CaramOS.
  - Mong đợi: sau bàn giao, file override `99_caramos` của overlay và các file của `/etc/xdg/caramos-xfce` có checksum đã biết không còn. File đã sửa tay vẫn còn, có log. `glib-compile-schemas` đã chạy, giá trị mặc định không đổi so với trước (golden).
- **TC-HO-26** (P0 · VM · GĐ4b) Kiểm bản desktop trước khi gọi apt.
  - Môi trường: QA-BOTH (Cinnamon cài thêm Xfce); một bản sao của QA-C-154 có `EDITION` trong `/etc/linuxmint/info` sửa thành MATE.
  - Mong đợi: trên QA-BOTH, bàn giao cài `caramos-desktop-cinnamon` theo `/etc/linuxmint/info`, không cài gói meta Xfce. Trên bản sao MATE, bước bàn giao ghi lỗi rõ ràng vào log trước khi gọi apt: không gói nào được cài, không có chuyển hướng nào (`qa-golden diff` chỉ khác ở log).
  - Thêm (23/12/2026): trên một bản sao của QA-X-154 chỉ có `mint-info-xfce` mà `EDITION` ghi Cinnamon, bàn giao cài `caramos-desktop-xfce`.
- **TC-HO-27** (P0 · VM · GĐ4b) Thiếu gói lúc khởi động.
  - Bước: để lần kiểm ban ngày tải sẵn gói và hẹn bàn giao lúc khởi động; xóa các gói đã tải trong `/var/cache/apt/archives`; tắt mạng của VM; khởi động lại.
  - Mong đợi: bàn giao trả về "chờ" với mã `not-downloaded` ngay, không chờ mạng, không hiện màn hình cập nhật; màn đăng nhập hiện trong thời gian bình thường (A7). Bật lại mạng thì lần kiểm sau tải lại, và lần khởi động sau đó bàn giao xong.
- **TC-HO-28** (P0 · VM · GĐ4b) Nguồn Lotus trên máy 1.x.
  - Môi trường: QA-C-154, QA-X-154 (có `fcitx5-lotus.list` và khóa do hook 0150 ghi).
  - Mong đợi: sau bàn giao, hai file thuộc `caramos-settings-common` (`dpkg -S`), máy chỉ có một nguồn Lotus, `apt update` không báo lỗi, và Lotus vẫn nâng được từ kho của nó.
- **TC-HO-29** (P0 · VM · GĐ4b) Thư mục `xdg-cinnamon` có sẵn trên máy 1.x.
  - Môi trường: QA-C-152 và QA-C-160 ở 1.6.x mới nhất, đã có `/etc/xdg/xdg-cinnamon/autostart` và `/etc/xdg/xdg-cinnamon2d/autostart` do migration tạo.
  - Mong đợi: bàn giao không lỗi lúc giải nén; hai đường dẫn vẫn là thư mục; các file trong đó có checksum đã biết giờ thuộc `caramos-settings-cinnamon` (`dpkg -S`); các mục tự khởi động trong phiên Cinnamon và cinnamon2d y như trước bàn giao (golden).
- **TC-HO-30** (P0 · VM · GĐ4b) Bản sửa nóng ra lúc bàn giao đang phát dần (rà soát vòng 5, thiết kế 4.1.3 và 4.5).
  - Môi trường: hai bản sao của QA-C-154 ở caramos-ota 1.7.0, một ở nhóm 50, một ở nhóm 3.
  - Bước: đưa lên PPA thử bản bàn giao 1.7.0.n với `qa-rollout-sim` trả 5% cho 1.7.0.n. Sau một lần kiểm, đưa lên bản sửa nóng 1.7.0.(n+1) không có dòng (`qa-rollout-sim` trả 100 cho nó), rồi khởi động lại.
  - Mong đợi: cả hai máy cài caramos-ota 1.7.0.(n+1). Máy nhóm 50: bước bàn giao trả "chờ", lý do `rollout`, log ghi đã kiểm dòng của 1.7.0.n; không gói nào của `caramos-desktop` được cài. Máy nhóm 3: bàn giao xong. Đặt dòng của 1.7.0.n lên 100%: máy nhóm 50 bàn giao ở lần khởi động sau.

- **TC-HO-31** (P0 · VM · GĐ4b) Giao diện chọn trong CaramOS Looks đi qua bàn giao (23/12/2026).
  - Môi trường: QA-C-160 và QA-X-160, mỗi máy ba tài khoản: một tài khoản đã chọn giao diện Windows, một tài khoản đã chọn macOS rồi chỉnh thêm, một tài khoản giữ giao diện cũ và đã trả lời lời mời. Trên QA-X-160, bật thêm đồng hồ và lời nhắn ở màn đăng nhập từ Looks. Một bản sao của QA-C-160 đặt một giao diện cho mọi tài khoản.
  - Bước: chụp ảnh từng tài khoản, bàn giao, đăng nhập lại từng tài khoản, rồi tạo một tài khoản mới.
  - Mong đợi:
    - Ảnh trước và sau giống nhau ở cả ba tài khoản, thanh tác vụ và menu Start chạy được. `~/.config/caramos/look` không đổi. `enabled-extensions` vẫn có `caramos-look@caramos` và mọi mục khác từng có.
    - Không tài khoản cũ nào bị hỏi lại "Chọn giao diện quen thuộc" hay được mời lần nữa. Tài khoản mới được hỏi đúng một lần.
    - Màn đăng nhập của QA-X-160 giữ đồng hồ và lời nhắn (log ghi `slick-greeter.conf` được giữ). Trên bản sao có giao diện chung, `/etc/caramos/look` không đổi và tài khoản mới vào thẳng giao diện chung.
- **TC-HO-32** (P0 · VM · GĐ4b) Mất điện rồi khởi động lại lúc điều kiện xấu (23/12/2026, thiết kế 4.5).
  - Môi trường: bản sao của QA-C-154 và QA-X-154.
  - Bước: cắt điện lúc `caramos-settings-common` đã giải nén mà `caramos-artwork` đang giải nén. Trên các bản sao, khởi động lại với từng điều kiện: pin 30% (đổi `/sys/class/power_supply` bằng `test_power`); pin 5%; ổ đầy; mất mạng khi còn một thay đổi khác đang chờ; các gói đã tải bị xóa và mất mạng; đã tắt tự động cập nhật.
  - Mong đợi: ở mọi bản sao, lần đăng nhập đầu tiên gõ được tiếng Việt và có mặc định của CaramOS. Các file `/etc/profile.d/caramos-fcitx5.sh`, `/etc/dconf/profile/user`, hai mục tự khởi động của Fcitx và Lotus, nguồn Lotus đều có ở tên thật. Với pin 30%, mất mạng và tắt tự động cập nhật, bàn giao xong ngay ở lần khởi động đó. Các trường hợp còn lại xong khi hết điều kiện xấu, không sót file `.dpkg-dist` nào.
  - Thêm ngày 23/12/2026 (vm-cin1): ở mọi bản sao, khi bàn giao còn chưa xong, `apt-get -s autoremove` không gỡ gói CaramOS nào, kể cả khi điện mất trước lúc gói meta được giải nén. Ngay sau lần khởi động với pin yếu, lệnh này chỉ báo dpkg bị ngắt giữa chừng (`dpkg was interrupted`) và không nêu tên gói nào, nên chưa kiểm được gì. Vì vậy chạy lại lệnh vào ba lúc: sau lần sửa đầu tiên trong ngày (lần kiểm tra hằng ngày, hoặc `sudo dpkg --configure -a`); sau một lần bàn giao bị lỗi, ví dụ `preinst` của `caramos-branding` báo lỗi; và ở một bản sao bị cắt điện đúng lúc `caramos-artwork` đang giải nén, vì gói này được giải nén đầu tiên và lâu nhất. Lần cập nhật hệ thống chạy nền ghi vào log rằng nó bỏ qua `autoremove`. Bàn giao xong thì `apt-mark showauto` chỉ còn `caramos-artwork` trong các gói của CaramOS, giống máy cài từ ISO mới.

### 5.8 OTA – Cập nhật

- **TC-OTA-01** (P0 · VM · GĐ4a, 4b) Chuỗi từ 1.0.12 (QA-C-1012). Mong đợi: ở GĐ4a lên tới 1.7.0 qua migration như cũ và đạt M2; ở GĐ4b đi tiếp tới 1.7.0.n, bàn giao xong, đạt A1.
- **TC-OTA-02** (P0 · VM · GĐ4a, 4b) Chuỗi từ 1.3.3 (QA-C-133). Mong đợi: như OTA-01.
- **TC-OTA-03** (P0 · VM · GĐ4a, 4b) Từ 1.5.2 và 1.5.4 chưa cập nhật lần nào (snapshot `qa-iso` của QA-C-152, QA-X-152, QA-C-154, QA-X-154), và từ 1.6.x (QA-C-160, QA-X-160), cả hai bản. Mong đợi: như OTA-01.
- **TC-OTA-04** (P0 · VM · GĐ4b) Bản sau bàn giao.
  - Bước: sau bàn giao, phát một bản thử chỉ đổi một mặc định.
  - Mong đợi: tới máy qua đường OTA cho gói PPA (thiết kế 4.1.3), theo tỷ lệ phát dần. Mặc định mới có hiệu lực với tài khoản chưa chỉnh khóa đó.
- **TC-OTA-05** (P0 · VM · GĐ2, 4a) Máy cài từ ISO dựng bằng gói nhận được bản gói tiếp theo qua đường OTA: log của lần kiểm hằng ngày ghi lần nâng. Từ GĐ4a: theo đúng tỷ lệ phát dần, và cập nhật nền không nâng gói nào từ PPA CaramOS (OTA-06), vì việc chừa gói PPA ra chỉ có từ bộ phát dần.
- **TC-OTA-06** (P0 · VM · GĐ4a, 4b) Cập nhật hệ thống chạy nền vẫn chạy. Mong đợi: có gói Ubuntu được nâng, không gói nào từ PPA CaramOS.
- **TC-OTA-07** (P0 · VM · GĐ4a, 4b) "Chờ" không bị coi là lỗi.
  - Bước: ở GĐ4a dùng một migration thử trả về "chờ"; ở GĐ4b dùng bước bàn giao thật (HO-04).
  - Mong đợi: sau 3 lần kiểm liên tiếp đều "chờ", không có thông báo lỗi nào, trạng thái `FAILED_BEFORE` không được ghi, phiên bản không tăng.
- **TC-OTA-09** (P0 · VM · GĐ3, 4a) Máy Mint đã chuyển nhận bản gói tiếp theo qua đường OTA. Từ GĐ4a: theo đúng tỷ lệ phát dần.
- **TC-OTA-10** (P0 · VM · GĐ4a) Gói dựng lại đi qua OTA theo phát dần.
  - Điều kiện trước: VM có caramos-ota mới của GĐ4a, đã cài một gói dựng lại của CaramOS (ví dụ `fcitx5` +caramos), chưa cài một gói dựng lại khác (ví dụ `captdriver`).
  - Bước: đưa lên PPA thử bản mới của cả hai, đặt tỷ lệ 5%, máy ở nhóm 50; chạy `caramos-ota --system-update` và lần kiểm hằng ngày; rồi đặt 100% và kiểm lại.
  - Mong đợi: ở 5%, không gói nào được nâng, kể cả qua cập nhật nền. Ở 100%, đường OTA nâng `fcitx5` và không cài `captdriver`.
- **TC-OTA-11** (P0 · VM · GĐ4a) caramos-ota 1.7.0 trên máy 1.x chưa bàn giao.
  - Môi trường: QA-C-152, QA-X-152, QA-C-160, QA-X-160 ở 1.6.x mới nhất.
  - Bước: lên caramos-ota 1.7.0 từ PPA thử qua đường OTA thật, không có người bấm.
  - Mong đợi: các migration còn chờ chạy như cũ; không gói nào của `caramos-desktop` được cài; không có bước bàn giao; báo cáo gửi `version` 1.7.0; `/etc/os-release`, `/etc/lsb-release` và `/etc/issue` ghi 1.7.0, và `/etc/os-release` vẫn là symlink của base-files tới `../usr/lib/os-release` (thiết kế 4.1.1, cách ghi khi chưa có chuyển hướng; rà soát vòng 5); `qa-golden diff` so với lúc trước chỉ có khác biệt trong danh sách cho phép; REG-01..17 qua.
- **TC-OTA-12** (P0 · CI + VM · GĐ4a) Mất điện lúc đang nâng các gói CaramOS (thiết kế 4.1.3, 22/12/2026).
  - Phần CI, chạy với apt và dpkg thật (`packages/caramos-desktop/tests/test_apt_repair.py`): ngắt lần nâng ở năm chỗ (đang giải nén `caramos-branding`, `caramos-settings-common`, gói cấu hình của bản, gói meta, và giữa hai gói), mỗi chỗ thử khi PPA vẫn để bản đó và khi PPA đã lên bản sau.
  - Mong đợi (CI): sau một lần kiểm, cả bốn gói ở `ii` cùng một số phiên bản và caramos-ota lên bản mới. Làm lại khi phần sửa gói bị tắt hẳn: caramos-ota vẫn tự lên bản mới ở cả mười trường hợp. Thêm hai trường hợp: một gói mà chính caramos-ota cần (như `pkexec`) đã mới nhưng thư viện của nó còn cũ thì caramos-ota vẫn lên bản mới; còn `apt-mark hold caramos-ota` thì caramos-ota giữ nguyên bản cũ, log ghi rõ vì sao.
  - Môi trường (VM): máy cài từ ISO 1.7.0, ở nhóm 50. Bản thử R của `caramos-settings-common` có preinst dừng lại chờ 60 giây khi có file `/run/qa-hold`, và có đổi một file trong `/etc`.
  - Bước: tạo `/run/qa-hold`, cho nâng lên R, đợi preinst đang chờ thì `virsh destroy`, rồi bật máy lên. Mỗi trường hợp chạy từ một bản chụp của máy lúc này (`dpkg-query` ghi `iHR`):
    1. không có mạng;
    2. có mạng, đã xóa file tải về (`apt-get clean`), dòng tỷ lệ của R đặt ở 5%;
    3. có mạng, cũng đã `apt-get clean`, PPA thử đã lên bản R' cho cả `caramos-desktop` lẫn caramos-ota, dòng của R' ở 5%. Phải xóa file tải về trước: còn file thì máy sửa xong ở bản R ngay từ đầu, rồi caramos-ota chờ tới lượt như mọi máy.
  - Làm lại trường hợp 2 và 3 với lần nâng bị ngắt **giữa hai gói**: trên máy còn ở bản cũ, tải bốn gói của bản R về, chạy `dpkg --unpack` cho `caramos-branding` và `caramos-settings-common`, rồi `dpkg --configure -a`. Lúc này gói nào cũng ở `ii`, `dpkg --audit` không báo gì, chỉ `apt-get check` báo lỗi.
  - Bước thêm: làm y như vậy với App Center (`virsh destroy` lúc đang cài lại App Center), rồi chạy lần kiểm khi có một caramos-ota mới ở 100%.
  - Mong đợi (VM): sau một lần kiểm, cả bộ gói ở trạng thái `ii` cùng một số phiên bản, `dpkg --audit` rỗng, `apt-get check` không báo lỗi, file trong `/etc` có đủ, không còn file `*.caramos-adopt`, và mọi `apt-get install` khác chạy bình thường. Trường hợp 1: không có dòng tải nào trong log apt. Trường hợp 2: cả bộ lên R dù chưa tới lượt, và log không có dòng hỏi tỷ lệ nào cho việc sửa. Trường hợp 3: cả bộ và caramos-ota lên R' cùng lần kiểm dù máy ngoài nhóm 5%; làm lại với dòng của R' ở 0% thì không gói nào lên R', log ghi rõ gói nào đang dở và vì sao. App Center: được cài lại, rồi caramos-ota tự nâng trong cùng lần kiểm.

### 5.9 ROL – Phát dần

- **TC-ROL-01** (P0 · CI · GĐ4a) Nhóm ổn định.
  - Mong đợi: cùng machine-id và MAC thì luôn ra cùng một nhóm, qua 1.000 lần gọi và sau khởi động lại.
- **TC-ROL-02** (P0 · CI · GĐ4a) Phân bố đều.
  - Bước: 10.000 cặp (machine-id, MAC) sinh với hạt giống cố định.
  - Mong đợi: mỗi nhóm 0–99 có 100 ± 40 máy, và kiểm định chi bình phương không bác bỏ phân bố đều ở mức 1%.
- **TC-ROL-03** (P0 · VM · GĐ4a) Máy nhân bản (QA-CLONE-A, QA-CLONE-B).
  - Mong đợi: hai máy ra hai nhóm khác nhau (hai MAC đã chọn trước, 2.2).
  - Bước tiếp: giữ machine-id của ảnh, gọi hàm tính nhóm của caramos-ota với 20 MAC cố định. Mong đợi: ra ít nhất 15 nhóm khác nhau.
  - Danh sách 20 MAC, hai MAC của QA-CLONE và một machine-id cố định nằm trong cùng một file dữ liệu của test, commit ở GĐ4a cùng hàm tính nhóm. Nhóm tính từ cả machine-id lẫn MAC, nên phần 20 MAC chạy trong CI bằng cách gọi thẳng hàm tính nhóm với machine-id đó, không cần VM; ảnh của QA-CLONE cũng được đặt đúng machine-id đó trước khi nhân bản. MAC cố định nên test lần nào cũng ra cùng kết quả; với MAC ngẫu nhiên, mức "ít nhất 15 nhóm" qua 99,7% số lần, còn mức cũ "không quá 1 cặp trùng" chỉ qua 43,5% (rà soát vòng 5). Độ đều của cách chia nhóm do ROL-02 kiểm.
- **TC-ROL-04** (P0 · VM · GĐ4a) Tăng tỷ lệ.
  - Bước: đổi 5% thành 25%.
  - Mong đợi: máy ở nhóm 0–4 vẫn tới lượt, máy ở nhóm 5–24 tới lượt từ lần kiểm sau, máy ở nhóm 25 trở lên vẫn "chờ".
- **TC-ROL-05** (P0 · VM · GĐ4a) Mã nhóm không bị gửi đi. Mong đợi: trong nội dung bắt được bằng qa-report-sniff không có mã nhóm, machine-id hay MAC.
- **TC-ROL-06** (P1 · VM · GĐ4a) Máy không có card mạng cố định (chỉ USB Wi-Fi). Phần máy có card gắn sẵn, cắm thêm đế cắm hay card USB mà nhóm không đổi thì chạy trong CI (22/12/2026).
  - Mong đợi: vẫn ra một nhóm ổn định qua các lần khởi động (dùng MAC cố định đầu tiên tìm được, hoặc chỉ machine-id nếu không có).
- **TC-ROL-07** (P0 · VM · GĐ4a, 4b) Đặt tỷ lệ về 0% (dừng khẩn). P0 vì luật xử lý lỗi S1 dựa vào nó (rà soát vòng 5).
  - Mong đợi: ở GĐ4a, máy chưa lên bản đó giữ nguyên bản đang có, lý do `rollout`; máy đã lên không bị ảnh hưởng. Ở GĐ4b, máy chưa bàn giao dừng ở "chờ"; máy đã bàn giao không bị ảnh hưởng.
  - Thêm (22/12/2026, thiết kế 4.1.3): sau khi máy đã nghe 0%, chặn đường tới máy chủ rồi đặt đồng hồ sau 20 ngày: bản đó vẫn không được cài, và log có dòng của cổng `Rollout <bản>: waits (rollout)`. Phải có dòng này mới tính là qua: đồng hồ đi quá xa thì chứng chỉ của PPA hết hạn, `apt-get update` lỗi trước khi hỏi tới cổng, nên việc không cài không chứng minh được gì. Làm hỏng file trạng thái của cổng lúc máy chủ trả 0%: caramos-ota cũng không tự nâng. Mở lại đường tới máy chủ rồi đưa một bản khác lên: máy theo câu trả lời của bản mới.
- **TC-ROL-08** (P1 · tay · GĐ4a) Quy trình dừng khẩn được viết trong `docs/release-process.md`. Mong đợi: người khác làm theo được trong 5 phút. Quy trình ghi rõ những máy mà lệnh dừng không tới được, và việc phải thay bản bị dừng trên PPA bằng bản sửa mang số mới càng sớm càng tốt: máy đang hỏi hụt sẵn có thể lấy bản bị dừng ngay hôm nó ra (thiết kế 4.10, 22/12/2026). Quy trình cũng ghi hai điều về máy bị mất điện lúc đang nâng (thiết kế 4.1.3): máy nào phải nhờ bản sau mới sửa được bộ gói CaramOS thì trong lúc bản đó bị dừng không cài được gì khác, kể cả bản vá bảo mật; còn gói đứng riêng một mình (như `caramos-business`) mà nằm dở thì apt tự kéo lên bản mới trên PPA, dù bản đó đang bị dừng. Và một điều về máy đã nghe số 0% rồi lại quên: file trạng thái của cổng (`rollout.json`) bị hỏng hay bị xóa, hoặc đĩa đầy đúng hôm máy nghe số 0% nên không ghi lại được. Nếu sau đó trang CaramOS không trả lời thì máy vẫn lấy bản bị dừng, có khi ngay ở lần kiểm kế tiếp. Trang trả lời lại thì lệnh dừng lại có tác dụng. Thêm 23/12/2026, chỉ cần biết chứ không có việc gì phải làm: ổ đĩa đứng hơn hai phút rưỡi đúng lúc máy nghe số 0% thì máy có thể vẫn cài trong lần kiểm đó; đồng hồ máy sai thì 14 ngày chờ có thể hết sớm; còn gói PPA có khi phải chờ trang im lặng tới 27 ngày thay vì 14.
  - Thêm (23/12/2026): quy trình ghi cả cách cuối cùng là gỡ caramos-ota của bản lỗi khỏi PPA khi anh đồng ý, từng chỗ phải bấm, và máy chưa nhận, máy mới tải về, máy đã nhận thì mỗi loại sẽ ra sao. Làm thử một lần trên PPA thử, có bấm giờ: máy chưa nhận giữ bản cũ và báo đã mới nhất, máy đã nhận vẫn chạy, bản sau tới được cả hai. CI: `test_a_withdrawn_engine`.
- **TC-ROL-09** (P0 · VM · GĐ4a) Phát dần chặn cả việc tự cập nhật của caramos-ota và việc nâng gói PPA qua OTA.
  - Bước: đưa lên PPA thử một bản caramos-ota và một bản plugin Xfce mới, đặt tỷ lệ 5%, máy ở nhóm 50, chạy lần kiểm hằng ngày.
  - Mong đợi: cả hai gói giữ bản cũ, lý do `rollout`. Đặt 100% thì lần kiểm sau nâng cả hai.
- **TC-ROL-10** (P0 · VM · GĐ4a) Cập nhật hệ thống chạy nền không lách phát dần.
  - Bước: như ROL-09, rồi chạy `caramos-ota --system-update`.
  - Mong đợi: không gói nào từ PPA CaramOS được nâng. Gói Ubuntu/Mint vẫn được nâng, trừ gói nào chỉ nâng được khi một gói PPA CaramOS đang có trên máy cũng phải đổi theo: gói đó chờ, và log ghi tên gói nó chờ (22/12/2026).
- **TC-ROL-11** (P0 · VM · GĐ4a, 4b) Lỗi ở phần cổng chạy trên máy.
  - Bước: tỷ lệ 5%, máy ở nhóm 50, máy chủ trả lời bình thường. Dùng bản thử mà phần đọc file trạng thái của cổng ném lỗi (file trạng thái hỏng); đưa lên PPA thử một bản caramos-ota mới và một bản gói PPA khác. Câu trả lời hỏng của máy chủ không thuộc test này: xem ROL-16 (rà soát vòng 5).
  - Mong đợi: caramos-ota vẫn tự nâng (cho qua), log ghi lỗi của cổng. Gói PPA khác giữ bản cũ. Ở GĐ4b: bước bàn giao không chạy, kết quả "chờ".
- **TC-ROL-12** (P0 · VM · GĐ4a) 100% nghĩa là không kiểm gì.
  - Bước: đặt 100%, dùng bản thử mà phần tính nhóm ném lỗi (không đọc được machine-id).
  - Mong đợi: máy vẫn nâng mọi gói của bản đó; log ghi đã bỏ qua phần tính nhóm vì tỷ lệ là 100%.
- **TC-ROL-13** (P0 · VM · GĐ4a) Một tỷ lệ cho cả bản, kể cả qua `Depends`.
  - Bước: hai VM, một ở nhóm 10, một ở nhóm 50. Đưa lên PPA thử bản R của caramos-ota và của `caramos-settings-common` (có `Depends: caramos-ota (>= R~)`). Đặt R ở 5%, rồi 25%.
  - Mong đợi: ở 5%, không VM nào nâng gói nào của R; apt không kéo caramos-ota R vào qua `Depends`. Ở 25%, VM nhóm 10 nâng cả hai gói trong cùng một lần kiểm; VM nhóm 50 giữ nguyên.
- **TC-ROL-14** (P0 · VM · GĐ4a) Máy chủ phát dần không trả lời, với việc tự cập nhật và gói PPA.
  - Bước: (1) máy ở nhóm 50 đã nhận câu trả lời 5% cho bản R, rồi chặn đường tới máy chủ và chạy một lần kiểm; (2) đưa lên PPA thử bản R' mới, gồm caramos-ota và một gói PPA, khi đường tới máy chủ đã bị chặn từ trước.
  - Mong đợi: (1) máy theo câu trả lời cuối: không nâng gì của R, lý do `rollout`. (2) Không nâng gì của R', lý do `rollout-unreachable`. Ở cả hai trường hợp, đặt đồng hồ VM sau 14 ngày kể từ lần kiểm đầu tiên không có câu trả lời: máy nâng caramos-ota rồi gói PPA của bản đó, dù máy chủ vẫn không trả lời.
  - Thêm (đổi 22/12/2026, thiết kế 4.1.3): (3) máy đã nhận 5% cho bản R, tắt 20 ngày, bật lại lúc máy chủ không trả lời: máy vẫn chờ, lý do `rollout`. Thời gian tắt máy không tính vào 14 ngày. (4) đường tới máy chủ bị chặn từ đầu: đưa lên bản R', chạy một lần kiểm; 7 ngày sau đưa lên bản R'', chạy một lần kiểm; 14 ngày sau lần kiểm đầu, máy nâng caramos-ota lên R'' rồi nâng gói PPA của R'' trong cùng lần kiểm, không đếm lại từ lúc R'' ra. Ở mọi trường hợp, log phải có dòng của cổng cho lần kiểm đó.
- **TC-ROL-15** (P0 · VM · GĐ4a) Gói PPA chỉ lên tới số mà caramos-ota đang cài ghi trong danh sách.
  - Bước: trên PPA thử, đưa lên bản mới của `caramos-business` mà không kèm caramos-ota mới; chạy lần kiểm hằng ngày. Rồi đưa lên một bản sửa nóng `x.y.z.n` của caramos-ota có ghi bản `caramos-business` đó, đặt 100%, kiểm lại.
  - Mong đợi: lần đầu, `caramos-business` giữ bản cũ, log ghi bản mới chưa có trong danh sách, cập nhật nền cũng không nâng nó. Sau bản sửa nóng, cùng một lần kiểm nâng caramos-ota rồi `caramos-business`.
- **TC-ROL-16** (P0 · VM · GĐ4a) Máy chủ trả câu trả lời không dùng được (rà soát vòng 5).
  - Bước: `qa-rollout-sim` lần lượt trả: mã 200 với nội dung rác (một trang lỗi HTML), mã 500, và JSON sai dạng (thiếu tỷ lệ). Mỗi trường hợp chạy trên hai VM ở nhóm 50: một VM chưa từng nhận câu trả lời cho bản R, một VM đã nhận 5% cho R. Đưa lên PPA thử bản R của caramos-ota và một gói PPA.
  - Mong đợi: VM thứ nhất giữ bản cũ của cả hai gói, lý do `rollout-unreachable`. VM thứ hai theo câu trả lời gần nhất: giữ bản cũ, lý do `rollout`. caramos-ota không tự nâng ở cả hai VM: câu trả lời hỏng không bao giờ được "cho qua". Log ghi câu trả lời không dùng được.
- **TC-ROL-17** (P0 · VM · GĐ4a) Bản không có dòng tỷ lệ là 100% (anh quyết 21/12).
  - Bước: trên bản landing chạy thử (như REP-07), gọi endpoint tỷ lệ cho một bản chưa có dòng trên `/quan-tri`. Rồi đưa lên PPA thử một bản sửa nóng `x.y.z.n` của caramos-ota không có dòng, với `qa-rollout-sim` trả lời như endpoint đó; VM ở nhóm 90.
  - Mong đợi: endpoint trả 100, mã 200, cùng dạng với bản có dòng. VM nâng caramos-ota ở lần kiểm sau, log ghi tỷ lệ 100, không có `rollout-unreachable`.
- **TC-ROL-18** (P0 · CI · GĐ4a) Lệnh tải bản bàn giao dừng khi không tạo được dòng 5% (anh quyết 21/12).
  - Bước: chạy lệnh tải lên của GĐ4a cho một bản bàn giao, với landing giả: một lần trả lỗi khi tạo dòng, một lần không trả lời; rồi một lần tạo được.
  - Mong đợi: hai lần đầu, lệnh dừng trước khi tải gì lên, và in rõ lý do. Lần thứ ba, dòng 5% có trước, rồi mới tới lần tải lên. Lệnh nhận ra bản bàn giao khi số đang tải lên bằng `HANDOVER_RELEASE` của migration bàn giao (thiết kế 4.5). Bản sửa của một lần bàn giao đã bị dừng cũng là bản bàn giao: hằng số mang số mới, nên có dòng 5% riêng (22/12/2026). Một bản không phải bàn giao, kể cả bản sửa nóng 1.7.0.(n+1) ra sau bản bàn giao, thì lệnh không tạo dòng nào.

### 5.10 REP – Báo cáo

- **TC-REP-01** (P0 · VM · GĐ4a, 4b) Các trạng thái được báo đúng.
  - Bước: chạy qua các trạng thái "chờ" (GĐ4a: các mã của cổng phát dần; GĐ4b: từng lý do ở HO-04..11 và HO-27), "xong", và "lỗi" bằng cách cho preinst của gói thử thoát lỗi (biến `QA_FAIL_AT=preinst` trong gói thử).
  - Mong đợi: báo cáo dùng trường `wait` đang có. Khi chờ, `wait` là mã lý do (`rollout`, `rollout-unreachable`, `not-published`, `not-downloaded`, `ppa-disabled`, `held`, `boot-fat`, `disk`, `apt-busy`, `overlayroot`, `in-use`...). Khi lỗi, `wait` là `failed`. Khi xong, không có `wait` và `version` là bản mới. Không có trường mới nào khác.
- **TC-REP-02** (P0 · VM · GĐ4a) Không có thông tin cá nhân.
  - Mong đợi: nội dung gửi đi chỉ có các trường đã liệt kê. Không có đường dẫn, tên người dùng, tên máy, IP nội bộ, log.
- **TC-REP-03** (P0 · VM · GĐ4a) Dòng chữ trong `stats.conf` mô tả đúng những gì được gửi, kể cả các mã chờ mới.
- **TC-REP-04** (P0 · VM · GĐ4a) `STATS=no`. Mong đợi: không gửi gì cả (qa-report-sniff rỗng).
- **TC-REP-05** (P1 · VM · GĐ4a) Máy nhân bản: hai máy QA-CLONE gửi hai mã máy khác nhau.
- **TC-REP-06** (P1 · tay · GĐ4a) Trang thống kê hiển thị số máy theo từng trạng thái và từng lý do.
- **TC-REP-07** (P0 · tay · GĐ4a) Máy chủ landing sẵn sàng trước.
  - Bước: trên bản landing chạy thử (bản xem trước hoặc chạy cục bộ với D1), gửi `/api/active` với từng mã chờ mới; sửa tỷ lệ của một bản trên `/quan-tri` rồi gọi endpoint tỷ lệ.
  - Mong đợi: mỗi mã được lưu đúng tên, không thành `other`; trang thống kê hiện số máy theo từng mã; endpoint trả đúng tỷ lệ vừa sửa trong vài phút. Bản landing này đã lên thật trước khi bản caramos-ota đầu tiên dùng nó rời PPA thử.

### 5.11 CONV – Chuyển máy Mint

- **TC-CONV-01** (P0 · VM · GĐ3) Mint 22.3 Cinnamon đã chỉnh (QA-M223-C).
  - Bước: tải `caramos-convert` từ trang thử, bấm mở, nhập mật khẩu, khởi động lại khi được mời.
  - Mong đợi: cuối quá trình có lời mời khởi động lại, và trước đó không có `dconf update` nào chạy trong phiên. Sau khi khởi động lại: đạt M4 mục 1–5, và `apt-mark showmanual` có các gói settings, branding và caramos-ota.
- **TC-CONV-02** (P0 · VM · GĐ3) Mint 22.3 Xfce có 2 tài khoản. Mong đợi: cả hai tài khoản nhận giao diện CaramOS, có bản sao.
- **TC-CONV-03** (P0 · VM · GĐ3) Mint 22.0, 22.1 và 22.2.
  - Mong đợi: trước khi xác nhận, người dùng được báo là máy sẽ nâng lên Mint 22.3 trước, kèm dung lượng tải ước tính. Sau khi chạy: kho Mint trỏ tới `zena`, `/etc/linuxmint/info` ghi 22.3, trên hai VM Cinnamon có Cinnamon 6.6 (`cinnamon --version`), rồi chuyển thành công, đạt M4.
- **TC-CONV-04** (P0 · VM · GĐ3) Mint MATE, LMDE, Mint 21 và Mint 27.
  - Mong đợi: preinst của `caramos-convert` từ chối với thông báo tiếng Việt rõ ràng (Mint 27: CaramOS 2.0 sẽ hỗ trợ). Không thêm PPA, không thêm khóa, không cài gì (`qa-golden diff` rỗng).
- **TC-CONV-05** (P0 · VM · GĐ3) App đang có.
  - Mong đợi: LibreOffice, Thunderbird và các app người dùng đã cài vẫn còn. Các app CaramOS khuyên cài được thêm vào.
- **TC-CONV-06** (P1 · VM · GĐ3) Có PPA khác và Flatpak. Mong đợi: vẫn chạy, nguồn của người dùng không bị đụng.
- **TC-CONV-07** (P0 · VM · GĐ3) Công cụ của Mint.
  - Mong đợi: Update Manager của Mint bị ẩn theo cách CaramOS đang làm, Software Sources và Driver Manager đều chạy. mintupgrade chỉ hiện lời nhắn (TC-ID-04).
- **TC-CONV-08** (P1 · VM · GĐ3) Chạy lại `caramos-convert` lần hai. Mong đợi: báo đã là CaramOS, không làm gì.
- **TC-CONV-09** (P1 · VM · GĐ3) Mất mạng giữa chừng.
  - Mong đợi: báo lỗi rõ. Chạy lại khi có mạng thì xong. Không để máy nửa Mint nửa CaramOS mà không chạy được. Mất điện lúc đang cài: lần bật sau máy tự làm nốt, không cần mạng, tự khởi động lại đúng một lần rồi mới vào màn đăng nhập (23/12/2026).
- **TC-CONV-11** (P0 · VM · GĐ3) Bản sao cài đặt Mint.
  - Mong đợi: mỗi tài khoản có `~/.local/share/caramos/before-caramos/` với các giá trị dconf của riêng tài khoản (không có giá trị của hệ thống), các kênh xfconf, bản sao của `~/.config/cinnamon/spices/` và `~/.config/xfce4/panel/`, chủ sở hữu đúng uid. Bản sao được ghi trước khi bất kỳ giá trị CaramOS nào được áp (so thời gian ghi và log). Tài khoản chưa từng đăng nhập không có bản sao, nhận thẳng giao diện CaramOS; trên máy không có driver đồ họa (như VM) thì bản sao, nếu có, chỉ chứa giá trị mà `96caramos-cinnamon-effects` vừa ghi, không có cài đặt nào của Mint (23/12/2026). Trả lại từ bản sao (RUN-12) khớp.
- **TC-CONV-12** (P0 · VM · GĐ3) Không đụng `mint-meta`.
  - Mong đợi: `apt-get -s dist-upgrade` không gỡ `mint-meta-*`. Không gói CaramOS nào `Conflicts` với một gói mà `mint-meta` phụ thuộc (kiểm bằng script đọc `Depends` của `mint-meta`).
- **TC-CONV-13** (P0 · VM · GĐ3) Cách `caramos-convert` chạy.
  - Mong đợi:
    - script của gói không gọi apt (MS-14); việc chuyển chạy trong một unit systemd riêng sau khi dpkg nhả khóa;
    - người dùng thấy tiến trình và kết quả;
    - `apt update` không báo lỗi `Signed-By` trùng sau khi chuyển;
    - file nguồn `caramos-ppa.sources` và keyring PPA thuộc caramos-ota, nguồn và khóa Lotus thuộc `caramos-settings-common` (`dpkg -S`), `caramos-convert` đã bị gỡ hẳn (purge);
    - bấm "Để sau" hoặc đóng cửa sổ: máy không đổi gì ngoài file của chính gói (23/12/2026);
    - trang kết quả với nút "Khởi động lại" vẫn còn sau khi unit chuyển máy đã kết thúc; bấm "Để lát nữa", đăng xuất rồi đăng nhập lại thì chưa tài khoản nào bị đổi, khởi động lại xong mới đổi (23/12/2026);
    - bấm "Khởi động lại" ngay lúc nút vừa hiện, bằng tài khoản không có quyền quản trị: máy khởi động lại, không hỏi mật khẩu (23/12/2026);
    - máy đã bật hơn 20 phút trước khi chuyển: trong lúc chuyển, lần cập nhật hệ thống chạy nền của caramos-ota không cài gì, log ghi nó chờ (23/12/2026);
    - rút mạng lúc đang tải: máy vẫn là Mint như cũ, mở lại gói thì tải tiếp và xong. Rút mạng sau khi đã tải đủ: vẫn cài xong.
- **TC-CONV-14** (P0 · VM · GĐ3) App ghim và nút mở app sau khi chuyển, rồi trả lại.
  - Môi trường: QA-M223-C (đã ghim thêm app trên thanh tác vụ) và QA-M223-X (đã thêm nút mở app trên panel, đổi mục yêu thích của Whisker).
  - Mong đợi: sau khi chuyển và đăng nhập, thanh tác vụ và panel là của CaramOS, không còn app ghim hay nút của Mint. Chạy `caramos-restore-mint-look`, đăng xuất rồi đăng nhập lại: app ghim, nút mở app và mục yêu thích của Mint trở lại đúng như trước.
- **TC-CONV-15** (P0 · VM · GĐ3) Nguồn Lotus khi chuyển máy.
  - Môi trường: QA-M223-X (chưa có Lotus, như mọi máy Mint thường); một bản sao của QA-M223-C đã tự thêm nguồn Lotus ở đường dẫn khác (ví dụ `lotus.list`); một bản sao có dòng Lotus ngay trong `/etc/apt/sources.list`.
  - Mong đợi: trên hai máy đầu, `fcitx5-lotus` được cài từ kho Lotus và gõ được tiếng Việt sau khi khởi động lại; máy chỉ có một nguồn Lotus, thuộc `caramos-settings-common`; `apt update` không báo lỗi; file của người dùng nằm trong `/var/lib/caramos/before-caramos/`. Trên máy thứ ba, cửa sổ nêu đúng dòng đó, không có nút "Bắt đầu", và máy không đổi gì ngoài file của chính gói (`qa-golden diff`; sửa 23/12/2026).
- **TC-CONV-16** (P1 · VM · GĐ3) Quay về Mint (thêm 23/12/2026).
  - Môi trường: QA-M223-C đã chuyển xong, một bản có sao lưu Timeshift tạo trước khi chuyển, một bản không có. Thêm một máy đi từ Mint 22.0 hoặc 22.1, không có bản sao lưu.
  - Bước: làm đúng từng dòng trong `/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt`.
  - Mong đợi: có bản sao lưu thì máy khởi động vào Mint 22.3, tài khoản có lại giao diện cũ, tài liệu còn nguyên. Không có bản sao lưu thì sau khi gỡ các gói CaramOS, máy vẫn khởi động và đăng nhập được, `/etc/os-release` là của Mint, nguồn phần mềm của người dùng về chỗ cũ, không còn nguồn PPA của CaramOS, `apt update` không báo lỗi. Máy đi từ 22.0 hoặc 22.1 vẫn dùng kho `zena` của Mint 22.3 và vẫn nhận được bản cập nhật. Sau khi khôi phục Timeshift, bản hướng dẫn đã lưu trong thư mục của người dùng vẫn mở được.
- **TC-CONV-17** (P0 · VM · GĐ3) Tài khoản đã có bộ gõ tiếng Việt khác (thêm 23/12/2026).
  - Môi trường: một bản sao của QA-M223-C có hai tài khoản: một dùng ibus-bamboo (`~/.xinputrc`, `GTK_IM_MODULE=ibus` trong `~/.profile`), một dùng fcitx5-unikey. Thêm tài khoản thứ ba gõ tiếng Trung bằng ibus-libpinyin, và tài khoản thứ tư chưa cài thêm bộ gõ nào.
  - Bước: gõ "Tiếng Việt" kiểu Telex trong app GTK, app Qt, Chrome và Terminal: trước khi chuyển, sau khi chuyển, và sau khi chạy `caramos-restore-mint-look`.
  - Mong đợi: cửa sổ nêu tên cả hai bộ gõ trước khi bấm "Bắt đầu". Sau khi chuyển, cả hai tài khoản gõ được bằng Lotus ở cả bốn nơi. Sau khi trả lại giao diện Mint, mỗi tài khoản gõ được bằng bộ gõ cũ của mình, và Fcitx của CaramOS không tự chạy lại. `~/.profile` không đổi một byte nào trong suốt quá trình. Tài khoản thứ ba vẫn gõ được tiếng Trung bằng ibus ngay từ lần đăng nhập đầu sau khi chuyển, và Fcitx không chạy ở tài khoản đó. Tài khoản thứ tư gõ được bằng Lotus sau khi chuyển, và vẫn gõ được bằng Lotus sau khi trả lại giao diện Mint.
- **TC-CONV-18** (P0 · tự động + VM · GĐ3) Chạy thử trước khi chuyển (thêm 23/12/2026).
  - Môi trường: QA-M223-C, QA-M223-X có hai tài khoản, và QA-M220-C.
  - Bước: chụp golden, bấm "Bắt đầu" rồi không làm gì thêm cho tới trang cuối. Chụp lại sau lần khởi động lại.
  - Mong đợi: thanh tiến trình có chặng "Đang chạy thử trên một bản sao, máy của bạn chưa bị đổi gì", xong chặng đó máy tự chuyển thật, không hỏi thêm. Trong `/var/log/caramos-convert.log`, các dòng `rehearsal:` ghi mọi file bị đổi trong thư mục người dùng và số file hệ thống bị đổi. Chuyển thật xong, danh sách gói giống hệt lúc chạy thử; những file bị đổi so với bản golden khớp với danh sách trong log, trừ file của những bước chạy thử không làm được (dịch vụ, menu khởi động). Ghi lại số phút chạy thử, và dung lượng lớn nhất của `/var/cache/caramos-convert/rehearsal`.
  - Làm thêm trên QA-M223-C, trong lúc đang chạy thử: chép một file lớn vào USB, tháo USB bằng nút của Nemo rồi cắm sang máy khác thì file phải đủ. Cài thêm một gói bằng `apt` thì máy chạy thử lại từ đầu rồi mới chuyển.
- **TC-CONV-19** (P0 · tự động + VM · GĐ3) Chạy thử không đạt (thêm 23/12/2026).
  - Bước: bốn bản sao của QA-M223-X. Máy thứ nhất gặp một gói CaramOS có postinst lỗi. Máy thứ hai có tài khoản thứ hai không đổi được (`~/.config/xfce4` là liên kết trỏ ra ngoài thư mục của tài khoản). Máy thứ ba gặp một gói ghi vào `~/Documents`. Máy thứ tư gặp một gói xóa file trong `/srv/family`, thư mục cả nhà dùng chung.
  - Mong đợi: cửa sổ nêu đúng tên gói, tên tài khoản hoặc đường dẫn file, và nói máy vẫn là Linux Mint như cũ. `qa-golden diff` rỗng ngoài file của chính gói, không có `/var/lib/caramos/converting`. Tài khoản thứ nhất cũng chưa đổi gì. Sửa nguyên nhân rồi bấm "Kiểm tra lại" thì chạy thử lại từ đầu, và chuyển xong.
- **TC-CONV-20** (P1 · VM · GĐ3) Dừng giữa lúc chạy thử (thêm 23/12/2026).
  - Bước: lúc thanh tiến trình đang ở chặng chạy thử, trên ba bản sao: tắt nóng máy ảo; bấm "Dừng lại"; đóng cửa sổ.
  - Mong đợi: tắt máy hay bấm "Dừng lại" thì máy vẫn là Mint như cũ, `qa-golden diff` rỗng ngoài file của chính gói; mở lại gói thì `/var/cache/caramos-convert/rehearsal` không còn. Đóng cửa sổ thì việc chuyển vẫn đi tiếp như lúc đang tải, xong thì cửa sổ mở lại.

- **TC-CONV-21** (P0 · tự động + VM · GĐ3) Tài khoản được kiểm trước khi hỏi (thêm 23/12/2026).
  - Môi trường: một bản sao của QA-M223-C có ba tài khoản: một có `~/.config/dconf/user` bị khóa (`sudo chattr +i`), một có thư mục riêng mã hóa bằng ecryptfs và chủ đã đăng xuất, một bình thường. Một bản sao khác có ổ chứa `/home` gần đầy.
  - Mong đợi: cửa sổ nêu tên tài khoản có tệp bị khóa, đường dẫn của tệp và lệnh `sudo chattr -i -a …` để chép, không có nút "Bắt đầu". Mở khóa rồi bấm "Kiểm tra lại" thì nút "Bắt đầu" hiện ra. Tài khoản mã hóa được nêu tên trong mục "Bạn nên biết" và không chặn việc chuyển; sau khi chuyển, chủ của nó đăng nhập lần đầu thì tài khoản được chuyển như mọi tài khoản khác. Máy có ổ gần đầy thì cửa sổ nêu tên các tài khoản không còn chỗ cất cài đặt cũ. Trong lúc xem, không tệp hay thư mục nào trong các thư mục riêng đổi nội dung, quyền hay thời gian (`qa-golden diff` trước và sau), và log không có tên tệp nào ngoài những chỗ mà việc chuyển đụng tới. Phần tự động: `packages/caramos-convert/tests/test_homes.py`.

### 5.12 ISO – Dựng ISO

- **TC-ISO-01** (P0 · CI · GĐ2) Dựng ISO Cinnamon và Xfce từ gói. Mong đợi: thành công, có log từng bước.
- **TC-ISO-02** (P0 · VM · GĐ2) Khởi động BIOS, UEFI và UEFI + Secure Boot. Mong đợi: lên desktop live.
- **TC-ISO-03** (P0 · VM · GĐ2) Cài không có mạng (VM không có card mạng). Mong đợi: cài xong, khởi động vào máy đã cài, đăng nhập đúng giao diện.
- **TC-ISO-04** (P0 · VM · GĐ2) So golden giữa ISO mới và ISO dựng kiểu cũ cùng bản. Trước hết so từng file của hai ISO, cả phần ngoài lẫn trong image (`iso_image.py files`, `changes`): không còn khác biệt nào chưa ghi lý do, không gói nào cũ hơn (23/12/2026). Rồi cài cả hai và chụp. Mong đợi: đạt M5 mục 4.
- **TC-ISO-05** (P0 · VM · GĐ2) Trình cài đặt.
  - Mong đợi: hiện tên CaramOS (không phải Linux Mint), slideshow của CaramOS, gõ được tiếng Việt, bấm Thoát không crash.
  - Thêm ngày 23/12/2026: trên desktop live, trước khi mở trình cài đặt, gõ được tiếng Việt trong Firefox và trình soạn thảo. Mục khởi động "CaramOS (English)": desktop live và slideshow bằng tiếng Anh, mới vào thì chưa bật gõ tiếng Việt; máy cài xong bằng tiếng Anh, tài khoản tạo sau cũng chưa bật, và người dùng bật lên thì lần đăng nhập sau vẫn bật.
  - Thêm ngày 24/12/2026: cài bằng tiếng Việt, có mạng và không có mạng, thì Firefox trên máy vừa cài nói tiếng Việt từ lần mở đầu; phiên dùng thử tiếng Việt cũng vậy.
- **TC-ISO-06** (P1 · CI · GĐ2) Thông số ISO.
  - Mong đợi: khối squashfs là 128K. Có `vi_VN` biên dịch sẵn. `filesystem.manifest-remove` có trình cài đặt. Các app Mint bị gỡ không có trong ISO. `casper/filesystem.manifest` được dựng lại từ image: có `caramos-ota` và `caramos-desktop-<bản>`, không có `rhythmbox` hay `thunderbird` (so đúng cả tên gói: `thunderbird-locale-*` vẫn còn, trình cài đặt sẽ gỡ). `filesystem.size` khớp với image. Không gói nào CaramOS cần nằm trong `filesystem.manifest-remove` (23/12/2026).
- **TC-ISO-07** (P1 · CI · GĐ2) Kích thước ISO không tăng quá 3% so với ISO 1.6.0 đã phát hành, Cinnamon so với Cinnamon, Xfce so với Xfce (23/12/2026).
- **TC-ISO-08** (P0 · VM · GĐ2) Máy vừa cài: `caramos-ota --check` thành công, sổ migration đã có, không migration nào chạy, `apt-mark showmanual` có các gói settings, branding và caramos-ota. `/etc/caramos-release` mang đúng số `PRODUCT_VERSION` của commit dựng ISO (23/12/2026).
- **TC-ISO-09** (P2 · VM · GĐ2) Thời gian khởi động phiên live trên VM 2 GB không chậm hơn ISO kiểu cũ quá 5 giây.

### 5.13 MINT – Mint cập nhật

Mỗi test chạy trên máy cài từ ISO 1.7.0 (GĐ4a) và trên máy đã bàn giao từ QA-C-154, QA-X-154 (GĐ4b), sau đó chụp golden và so.

- **TC-MINT-01** (P0 · VM · GĐ4a, 4b) `cinnamon` lên bản mới. Mong đợi: CIN-03 qua.
- **TC-MINT-02** (P0 · VM · GĐ4a, 4b) `mint-artwork` lên bản mới. Mong đợi: mặc định CaramOS vẫn thắng, hình nền và theme đúng.
- **TC-MINT-03** (P0 · VM · GĐ4a, 4b) `mintsystem` lên bản mới, rồi khởi động lại. Mong đợi: logo, file nhận diện và các adjustments của CaramOS giữ nguyên.
- **TC-MINT-04** (P0 · VM · GĐ4a, 4b) Một bộ icon (mint-y-icons) lên bản mới. Mong đợi: logo CaramOS có lại ngay sau trigger, không phải chờ khởi động lại.
- **TC-MINT-05** (P1 · VM · GĐ4a, 4b) `base-files` của Ubuntu lên bản mới. Mong đợi: chuyển hướng `os-release` giữ nguyên, tên CaramOS giữ nguyên.
- **TC-MINT-06** (P1 · VM · GĐ4a, 4b) Nâng bản nhỏ của Mint do caramos-ota điều khiển (giả lập: bảng mã Mint của caramos-ota trỏ tới một bản mới, kho Mint thử). Mong đợi: ID-07 qua, `dpkg --verify` sạch với các file nhận diện, máy chạy bình thường.

### 5.14 LAB – Phòng máy

- **TC-LAB-01** (P0 · VM · GĐ4a, 4b) Veyon giáo viên và học sinh. Mong đợi: thấy màn hình học sinh, Demo "All screens", khóa màn hình được.
- **TC-LAB-02** (P0 · VM · GĐ4a, 4b) Tài khoản học sinh tự đăng nhập. Mong đợi: tự đăng nhập vẫn chạy, không hỏi mật khẩu keyring.
- **TC-LAB-03** (P0 · VM · GĐ4b) 30 tài khoản trên một máy (QA-LAB30). Mong đợi: bàn giao xong trong thời gian hợp lý (dưới 2 phút cho phần đánh dấu), mỗi tài khoản có stamp đúng.
- **TC-LAB-04** (P0 · VM · GĐ4a) Máy nhân bản. Mong đợi: ROL-03 và REP-05 qua.
- **TC-LAB-05** (P1 · máy thật · GĐ4b) Một phòng máy thật ở nấc 5%. Mong đợi: buổi học hôm sau chạy bình thường. Thầy cô xác nhận.

### 5.15 APP – App khác

- **TC-APP-01** (P0 · CI · GĐ2) Bộ test App Center (chạy qua env-run.sh, không dùng màn hình thật). Mong đợi: qua.
- **TC-APP-02** (P0 · VM · GĐ4a, 4b) App Center cài rồi gỡ một app nằm trong "khuyên cài" của meta (`flameshot`). Mong đợi: không gỡ mất meta, A4 mục 1 qua.
- **TC-APP-03** (P0 · VM · GĐ4a, 4b) Tùy biến: đổi qua lại các giao diện. Mong đợi: chạy đúng, bộ chạy theo người dùng không đổi lại lựa chọn.
- **TC-APP-04** (P1 · VM · GĐ4a, 4b) Góp ý & Trợ giúp gửi được báo lỗi có log máy.
- **TC-APP-05** (P1 · VM · GĐ4a, 4b) Update Center: danh sách cập nhật, cập nhật hệ thống, dọn dẹp, nút "Cập nhật ngay" đều chạy.

### 5.16 PERF – Hiệu năng

- **TC-PERF-01** (P0 · VM · GĐ2) RAM sau đăng nhập trên QA-X-2G, ISO mới so với ISO cũ. Mong đợi: tăng không quá 5 MiB (trung vị 3 lần).
- **TC-PERF-02** (P0 · VM · GĐ4a, 4b) RAM và thời gian khởi động trên QA-X-2G: trước và sau khi lên caramos-ota 1.7.0 (GĐ4a), trước và sau bàn giao (GĐ4b). Mong đợi: đạt A7.
- **TC-PERF-03** (P1 · máy thật · GĐ4a, 4b) Như PERF-02, trên `caramos-real` (anh cho phép từng lần cài).
- **TC-PERF-04** (P1 · VM · GĐ2) Đăng nhập lần đầu của tài khoản mới không chậm hơn quá 1 giây.

### 5.17 BOOT – Khởi động và dual-boot

- **TC-BOOT-01** (P0 · VM · GĐ4b) QA-C-DUAL sau bàn giao. Mong đợi: menu GRUB có đủ CaramOS và Windows, vào được cả hai. Mục EFI không đổi tên, không có mục mới.
- **TC-BOOT-02** (P0 · VM · GĐ4b) Secure Boot bật. Mong đợi: vẫn khởi động được sau bàn giao và sau `update-grub`.
- **TC-BOOT-03** (P1 · VM · GĐ4b) Plymouth hiện logo CaramOS lúc khởi động và lúc tắt máy.
- **TC-BOOT-04** (P0 · VM · khi phát hành `caramos-convert`) Máy Mint UEFI chuyển sang CaramOS (QA-M223-UEFI). Anh quyết ngày 24/12/2026: ca này cần Windows thật và chỉ liên quan tới `caramos-convert`, gói phát hành riêng sau 1.7.0, nên chuyển từ cổng GĐ3 sang điều kiện phát hành gói đó. 1.7.0 không chờ ca này.
  - Bước: chuyển, khởi động lại, rồi cài lại `grub-efi-amd64-signed` và `shim-signed`.
  - Mong đợi: có `/EFI/caramos` và mục NVRAM "CaramOS". Máy khởi động với Secure Boot bật. Menu GRUB có CaramOS và Windows, vào được cả hai. Mục cũ của Mint không làm hỏng việc khởi động. Xóa mục NVRAM "CaramOS" thì máy vẫn khởi động được (fallback).
- **TC-BOOT-05** (P0 · VM · GĐ4b) GRUB sau khi `/etc/default/grub` được trả bản gốc (thiết kế 4.1.1, bảng cuối; anh quyết 21/12).
  - Môi trường: một VM 1.x khởi động bằng BIOS (QA-C-154) và QA-C-DUAL (UEFI + Secure Boot).
  - Bước: bàn giao, chạy `update-grub`, khởi động lại.
  - Mong đợi: `/etc/default/grub` có dòng `GRUB_DISTRIBUTOR` của Mint (ID-05), có `/etc/default/grub.d/60_caramos.cfg`. Trên QA-C-DUAL, các dòng khác, trong đó có `GRUB_TIMEOUT=10`, giữ nguyên như trước bàn giao (22/12/2026). Menu GRUB ghi CaramOS, máy khởi động được ở cả hai VM. Trên QA-C-DUAL vẫn vào được Windows, và `efibootmgr` không có mục mới hay mục đổi tên.

### 5.18 REL – Quy trình phát hành

- **TC-REL-01** (P0 · tay · GĐ1) Viết và chạy thử danh sách bước phát hành mới. Mong đợi: đạt M1 mục 2–4.
- **TC-REL-02** (P0 · tay · GĐ4a, 4b) Thứ tự tải lên.
  - Mong đợi: script phát hành từ chối tải caramos-ota lên một PPA khi `caramos-desktop` của cùng bản chưa Published trên PPA đó (GĐ4a: caramos-ota 1.7.0; GĐ4b: caramos-ota có bước bàn giao), và từ chối tải lên PPA chính khi bản đó chưa qua PPA thử, hoặc mã nguồn khác với bản đã thử (23/12/2026). "Published" ở đây nghĩa là máy cài được: gói nguồn Published, mọi bản dựng xong, file `Packages` của PPA có đủ các gói ở đúng số đó.
  - Thêm (23/12/2026, CI): ở mỗi lúc chuỗi mới lên được một phần, máy 1.x, máy dựng từ gói và máy vừa cài từ ISO mới đều không mất gói nào và không có nửa bộ gói, cả qua lần kiểm hằng ngày lẫn khi người dùng tự chạy apt (`test_half_release.py`, apt thật).
- **TC-REL-03** (P1 · tay · GĐ4b) Tăng tỷ lệ phát qua 3 nấc, có ghi lại số liệu báo cáo ở mỗi nấc.
- **TC-REL-04, phần thử** (P0 · tay · GĐ4a) Phát hành 1.7.0, làm trước trên PPA thử. Tách làm hai phần ngày 23/12/2026: cổng GĐ4a chỉ đòi được phần này, vì phần thật diễn ra sau cổng.
  - Bước: tải cả chuỗi bằng một lệnh lên PPA thử, `caramos-desktop` cài được rồi mới tới caramos-ota; cắt ngang rồi chạy lại; dựng ISO cùng số N; thử dừng khẩn (ROL-08).
  - Mong đợi: mỗi bước có trong `docs/release-process.md` và làm theo được. Mọi lần chạy thử với PPA chính đều chỉ kiểm, không tải.
- **TC-REL-04, phần thật** (P0 · tay · khi phát hành 1.7.0) Ghi lại sau cổng, vào `qa-runs/phase-4a-release.md`.
  - Bước: gộp nhánh vào `main`, chờ hai bản dựng ISO của `main` xanh trên đúng commit sẽ gắn tag (luật trong AGENTS.md), gắn tag v1.7.0, tải lên PPA chính theo cùng thứ tự.
  - Mong đợi: mỗi bước có trong `docs/release-process.md` và làm theo được, không phải xoay xở thêm. Phía landing (REP-07) đã lên trước. Nút tải trên trang đổi sau cùng, ISO mà nút đang trỏ tới vẫn còn trên R2. Bảng nhận dạng có thêm bản vừa gắn tag, và PR đó đã vào `main`. Trang tải `caramos-convert` chưa công khai khi anh chưa đồng ý.
- **TC-REL-05** (P0 · CI · GĐ2) Mục `RELEASE_HISTORY` tự tạo từ changelog (anh quyết 21/12, M1 mục 2).
  - Bước: chạy phần tự tạo trên mục changelog (có ghi chú phát hành) của 3 bản phát hành gần nhất.
  - Mong đợi: mục tạo ra giống mục viết tay của 3 bản đó trong `release_metadata.py`: đủ tiếng Việt và tiếng Anh, cùng tiêu đề, cùng các dòng ghi chú. Nhờ vậy, danh sách 1.7.x trong `docs/release-process.md` không còn bước viết tay mục `RELEASE_HISTORY` (bước 7 của 1.6.x), và REL-01 đếm lại.

### 5.19 REG – Hồi quy tính năng cũ

Chạy trên máy cài từ ISO mới (GĐ2), trên máy 1.x đã lên caramos-ota 1.7.0 (GĐ4a) và trên máy sau bàn giao (GĐ4b). Mỗi test đều là P0, chạy trên VM.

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
| REG-10 | Khóa màn hình sau thời gian chờ mặc định (Cinnamon 15+10 phút, Xfce 15+15 phút; máy Xfce 1.x chưa bàn giao vẫn là 10+15 phút). |
| REG-11 | Âm lượng sau khởi động đúng mức đã đặt. |
| REG-12 | Driver Check mở và quét được. |
| REG-13 | Hình nền, theme, con trỏ, font đúng của CaramOS ở tài khoản mới. |
| REG-14 | Thông báo từ kênh thông báo CaramOS hiện được. |
| REG-15 | Tắt máy và khởi động lại không treo. Không có service lỗi mới trong `systemctl --failed`. |
| REG-16 | Cinnamon trên máy không có driver đồ họa (VM dùng llvmpipe): hiệu ứng cửa sổ tắt (`96caramos-cinnamon-effects` của caramos-ota). |
| REG-17 | Nemo trên Cinnamon: chuột phải có "Mới" > "Thư mục"; chữ dưới biểu tượng desktop có viền tối, đọc được trên hình nền sáng (các script 85 của caramos-ota). |

## 6. Điều kiện để xong từng giai đoạn

| Giai đoạn | Test phải qua | Ghi chú |
|---|---|---|
| GĐ0 | Có `qa-golden` (3.1). Chụp golden thử chạy được trên hai VM của bản mới nhất: QA-C-160 và QA-X-160, hoặc hai VM 1.5.4 đang có nếu 1.6.0 chưa ra. Kiểm biến `XDG_*` trong phiên Cinnamon và cinnamon2d hiện tại (phần đầu của DEF-05), và ghi lại những gì máy 1.x đang có trong `/etc/xdg/xdg-cinnamon*`. PPA chính trả lời `200`; anh chưa tạo PPA thử (anh quyết 20/12, 2.7). | Có số liệu phân bố phiên bản thật. |
| GĐ1 | Có `ms-harness` (3.2) chạy trong CI; PKG-01, PKG-03..05, PKG-08 (lần đầu lên PPA chính dưới dạng bản `~test`, 2.7), CIN-01, MS-19, REL-01; `pr-checks.yml` chạy cho PR vào `caramos-1.7-packages` | Gói gần rỗng nhưng dựng được, lint qua và lên được PPA chính dưới dạng bản thử. |
| GĐ2 | Mọi P0 của PKG (kể cả PKG-13), MS (trừ MS-22), ID (trừ ID-05), CIN; PKG-12; DEF-01/02/05..10; RUN-01/09/10/15; mọi ISO; OTA-05; PERF-01; APP-01; REG (trên ISO mới); REL-05, và chạy lại REL-01 (danh sách 1.7.x phải ngắn hơn 1.6.x); mọi P1 của giai đoạn này qua hoặc có anh đồng ý bỏ qua | ISO mới chỉ tới người dùng ở 1.7.0 (GĐ4a). Chỉ ký khi đã merge vào nhánh một `main` có caramos-ota 1.6.0, vì PKG-04 cần bản 1.6.x thật (anh quyết 21/12). |
| GĐ3 | Mọi P0 của CONV, MS-22, RUN-11, RUN-12, OTA-09; mọi P1 của giai đoạn này qua hoặc có anh đồng ý bỏ qua | `caramos-convert` chưa công bố công khai trước khi BOOT-04 đạt với Windows thật và anh duyệt. |
| GĐ4a (phát hành 1.7.0) | Có `qa-report-sniff` và `qa-rollout-sim` (3.3, 3.4); REP-07, tức phía landing đã lên trước; mọi P0 của ROL và REP; OTA-01..03 (tới 1.7.0), OTA-05..07, OTA-09..12; LAB-04; MINT-01..06, LAB-01, LAB-02 và APP-02..05 trên máy cài từ ISO 1.7.0; PERF-02 và REG-01..17 trên cả máy cài từ ISO 1.7.0 và máy 1.x đã lên caramos-ota 1.7.0; PERF-03 và REG-01..17 trên `caramos-real` (anh cho phép từng lần cài); REL-02, REL-04 phần thử, và chạy lại REL-01; phần "Từ GĐ4a" của PKG-05; chạy lại mọi P0 của GĐ2 và GĐ3 trên bản dựng từ PPA thử; mọi P1 qua hoặc có anh đồng ý bỏ qua | Chỉ khi đó mới gộp nhánh vào `main` và gắn tag v1.7.0; REL-04 phần thật ghi sau đó. "ISO 1.7.0" và "caramos-ota 1.7.0" ở dòng này là bản thử số N trên PPA thử. Kế hoạch: `plan-phase-4a-release.md`, Task 10b; các ca của bộ phát dần chạy ở `plan-phase-4a-engine.md`, Task 13 (23/12/2026). |
| GĐ4b trước 5% | Mọi P0 của HO; DEF-03/04; ID-05; RUN-02..08, RUN-13, RUN-14; OTA-01..04 (tới 1.7.0.n), OTA-06, OTA-07; phần bàn giao của ROL-07, ROL-11 và REP-01; HO-30 (bản sửa nóng giữa lúc phát dần); MINT-01..06, LAB-01..03, APP-02..05, BOOT-01..03, BOOT-05, PERF-02 và REG-01..17 trên máy đã bàn giao; REL-02; mọi P1 qua hoặc có anh đồng ý bỏ qua | Ở nấc 5% chạy A14, LAB-05 và PERF-03. |
| GĐ4b 25% → 100% | REL-03 ghi số liệu mỗi nấc. Không có lỗi S1/S2 ở nấc trước, mọi báo cáo `failed` đều rõ nguyên nhân, ít nhất 3 ngày mỗi nấc | Anh có thể đổi nhịp. Bàn giao xong 100% thì ngừng viết migration. |

**Đã chuyển sang nhánh `caramos-2.0`** (anh quyết, 20/12): PKG-02 (dựng giống Launchpad cho resolute), OTA-08 (caramos-ota trên Mint 27), CONV-10 (chuyển máy Mint 27), và các lần chạy ISO-01..08, CIN-01 trên resolute. Nội dung cũ được trích lại trong `docs/caramos-2.0/from-1.7-design.md` của nhánh đó. Các mã này để trống ở đây, không dùng lại cho test khác.

**Người ký xong một giai đoạn:**
- Tôi: chạy test, ghi kết quả vào `docs/caramos-1.7-packages/qa-runs/`.
- Anh: xem bảng kết quả, ảnh chụp các khác biệt nhìn thấy được, rồi OK trong PR của giai đoạn đó.

## 7. Bảng truy vết

| Điều kiện | Test case |
|---|---|
| M1 | PKG-05, PKG-08, REL-01..05 |
| M2 | HO-01, HO-15, HO-16, HO-18, HO-20, HO-21, HO-23..26, HO-28, HO-29, HO-31, DEF-03, DEF-04, ID-05, MS-15, RUN-13, OTA-01..03, OTA-11, REG-01..17, BOOT-01..03, BOOT-05 |
| M3 | HO-02, HO-04..14, HO-19, HO-22, HO-27, HO-32, OTA-04..07, OTA-10..12, MS-04..06, MS-20, MS-21, RUN-15, PKG-04, PKG-13 |
| M4 | CONV-01..09, CONV-11..20, RUN-11, RUN-12, MS-11, MS-22, ID-04, OTA-09, BOOT-04 |
| M5 | ISO-01..09, PKG-07, PKG-14, HO-03, HO-20 (phần 1.6.x trong gói), ID-01..03, ID-06, DEF-01, DEF-02, DEF-05..10 |
| A1 | OTA-01, OTA-02, HO-17, HO-21 |
| A2 | RUN-01..09, RUN-14, HO-15, HO-16, HO-31, APP-03 |
| A3 | MINT-01..06, CIN-01..05, ID-05, ID-07, ID-08, MS-18 |
| A4 | MS-10, MS-17, PKG-06, PKG-09, PKG-11, APP-02 |
| A5 | PKG-01, PKG-03, PKG-08 |
| A6 | MS-01..22 |
| A7 | PERF-01..04, RUN-10, HO-27 |
| A8 | LAB-01..05, ROL-03, REP-05 |
| A9 | APP-01..05 |
| A10 | PKG-12 (không làm khó 2.0); phần Mint 27 ở nhánh `caramos-2.0` |
| A11 | HO-14, OTA-12, ROL-07, ROL-11, PKG-10 |
| A12 | ROL-01..18, OTA-10, HO-05, HO-30 |
| A13 | REP-01..07 |
| A14 | LAB-05, PERF-03, nấc 5% của GĐ4b |
