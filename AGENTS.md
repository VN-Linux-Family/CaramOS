# CaramOS - Bản phân phối Linux (ISO Remaster)

## Tổng quan dự án

CaramOS là bản phân phối Linux dựa trên Linux Mint 22 (Ubuntu 24.04 LTS), thiết kế cho người dùng Việt Nam. Phương pháp build: ISO Remaster — giải nén ISO gốc → cài các gói `.deb` của CaramOS → thêm vài tệp chỉ ISO cần (phiên chạy thử, trình cài đặt) → đóng gói lại (squashfs + xorriso).

Từ 1.7.0, mọi thứ của CaramOS trên máy (mặc định, giao diện, panel, bộ gõ, tên hệ thống, icon, font) nằm trong các gói. Cùng một gói vừa vào ISO mới, vừa tới máy đang dùng qua OTA, nên sửa một chỗ là đủ. `config/` chỉ còn những gì chỉ ISO cần.

## Cấu trúc dự án

```
./
├── build.sh              # Script build chính (điểm khởi đầu)
├── Makefile              # Các target build
├── scripts/              # Các module build
│   ├── config.sh         # Version, ISO Mint và SHA-256 của nó, mirror
│   ├── utils.sh          # Log, kiểm tra root, cài deps, tải và kiểm ISO
│   ├── extract.sh        # Mount ISO + rsync + unsquashfs
│   ├── customize.sh      # Chroot: gói → overlay → hooks → kiểm ảnh
│   ├── local_debs.sh     # Dựng các gói .deb của CaramOS thành một kho apt cục bộ
│   ├── ota_bootstrap.sh  # Dựng .deb của caramos-ota và App Center (local_debs.sh gọi)
│   ├── packages.sh       # Cài các gói đó vào ảnh, gỡ ứng dụng Mint không dùng
│   ├── overlay.sh        # Copy config/includes.chroot vào rootfs
│   ├── repack.sh         # mksquashfs + xorriso → ISO
│   ├── boot_config.sh    # Boot menu + Plymouth branding
│   ├── chroot_shell.sh   # Debug chroot
│   └── debug_iso.sh      # Kiểm tra boot splash/Plymouth
├── packages/
│   ├── caramos-desktop/  # Sáu gói: hai metapackage, cấu hình chung, Cinnamon, Xfce, tên hệ thống (README.md)
│   ├── caramos-artwork/  # Icon, font, con trỏ, theme (gói nguồn riêng, số phiên bản riêng)
│   ├── caramos-ota/      # Gói OTA: Update Center, Control Center, migration cho máy 1.x
│   ├── xfce4-caramos-plugin/  # Các plugin Xfce của CaramOS (bản Xfce)
│   └── caramos-app-center/  # Git submodule VN-Linux-Family/CaramOS-app-center (App Center)
├── config/               # Chỉ những gì ISO cần mà máy đã cài không cần
│   ├── hooks/live/       # 5 hook: ngôn ngữ, tên trình cài đặt, sửa Ubiquity, câu hỏi cuối phiên chạy thử, initramfs
│   │   └── NNNN-ten.hook.chroot  # Đặt tên theo thứ tự ưu tiên (0100, 0200...)
│   ├── includes.chroot/  # Tệp của phiên chạy thử và trình cài đặt, copy vào rootfs
│   └── copyright         # Nguồn và giấy phép của hình trong trình cài đặt
├── tools/build/          # Kiểm ảnh (iso_image.py), kho cục bộ, image-files.tsv (lý do từng tệp trong config/)
├── tools/session/        # Mở thử phiên Cinnamon hay Xfce trên màn hình ảo: panel, menu, thanh tác vụ có lên không
├── docker-compose.yml    # Cấu hình Docker builder
├── Dockerfile            # Ubuntu 24.04 base cho containerized build
└── assets/              # Logo, banner images
```

## Lệnh build

### Build Local (Chỉ Ubuntu/Mint/Debian)

- `make build` — Build dev đầy đủ (nén lz4, nhanh)
- `make release` — Build release (nén xz, ISO nhỏ hơn). Đóng số vào cây (`prepare-release`, `check-release`) rồi dựng ISO trên máy này, không đưa gì lên PPA hay GitHub; cách phát hành ở [docs/release-process.md](docs/release-process.md)
- `make prepare` — Giải nén ISO ra build/ để sửa/test nhanh
- `make quick` — Prepare nếu cần → dựng lại các gói → cài lại vào work tree → overlay + hooks → repack. Mất vài phút: sửa gói nào thì chạy lệnh này
- `make overlay` — Chỉ copy `config/includes.chroot` vào rootfs; chạy tiếp `make repack` là cách nhanh hơn khi chỉ sửa một tệp của phiên chạy thử hay trình cài đặt. Lần đầu, khi chưa có work tree, thì `make quick`. Xóa hay đổi tên một tệp ở đó thì `make clean-work` rồi `make quick`, vì lệnh này không xóa tệp cũ khỏi work tree
- `make customize-only` — Dựng và cài các gói + overlay + hooks, không repack
- `make repack` — Repack squashfs + ISO từ work tree có sẵn
- `make iso-only` — Tạo lại ISO chỉ từ build/custom
- `make shell` — Vào chroot build/squashfs để debug thủ công
- `make boot-only` — Chỉ áp dụng boot config + Plymouth branding
- `make clean` — Xóa toàn bộ build/cache/output (giữ source ISO)

### Build Docker (Mọi hệ điều hành)

- `make docker-build` — Build dev trong Docker container
- `make docker-release` — Build release trong Docker container, cũng đóng số rồi chỉ dựng ISO
- `make docker-clean` — Clean build qua Docker

### Debug

- `make debug-iso` — Kiểm tra trạng thái boot menu/Plymouth
- `make debug-iso ISO=ten_file.iso` — Kiểm tra ISO cụ thể

### Tham số

- `make build ISO=linuxmint-22.3-cinnamon-64bit.iso` — Build từ ISO có sẵn (phải đúng SHA-256 trong `scripts/config.sh`)
- `MINT_EDITION=xfce make build` — Bản Xfce. Trước đó dựng trên máy mình (cần Docker) các gói Xfce chưa lên PPA: `make -C packages/xfce4-caramos-plugin deb`, và `make -C packages/caramos-gtk-trim deb`, `make -C packages/xfce4-panel deb` khi hai gói này chưa phát hành. Với Mint 27 thêm `make -C packages/xfce4-settings deb` và `make -C packages/xfce4-taskmanager deb`, và thanh tác vụ của Ubuntu 26.04 khi chưa phát hành: `make -C packages/xfce4-panel source SERIES=resolute` rồi `make -C packages/xfce4-panel deb SERIES=resolute`. Thiếu gói nào thì bản dựng dừng và in đúng lệnh cần chạy
- `MINT_VERSION=27 make build` — CaramOS 2.x trên Linux Mint 27 (mặc định là 22.3, CaramOS 1.x). Số này chọn ISO Mint, tên series Ubuntu (`UBUNTU_SERIES`: `noble` hay `resolute`) và các gói dựng cho series đó
- `CARAMOS_BUILD_PPA=test` — chỉ cho 2.x: lúc dựng, apt lấy các gói lẻ từ PPA thử thay cho PPA chính. ISO phát hành 2.x cần nó, vì được dựng trước khi PPA chính có gói ([docs/release-process.md](docs/release-process.md), mục "ISO dựng trên máy của mình")
- Không đặt `CARAMOS_TEST_N` khi dựng trên máy mình: bản dựng nào từ nhánh cũng tự đóng số thử `~test0`. Số khác 0 chỉ dành cho ISO đi cùng một lần tải lên PPA thử

## Quy trình build

```
1. extract.sh     ISO Mint (kiểm SHA-256) → giải nén một lần vào build/cache*/
   → build/squashfs/ (rootfs, work tree được tùy biến)
   → build/custom/ (các tệp của đĩa ISO: boot, casper)

2. customize.sh   chroot vào build/squashfs/
   → local_debs.sh: dựng caramos-ota, sáu gói caramos-desktop, caramos-artwork, App Center
     (+ các gói Xfce) thành một kho apt cục bộ
   → packages.sh: gỡ ứng dụng Mint không dùng, cài caramos-desktop-<bản> và mọi gói nó khuyên dùng
   → overlay.sh: copy config/includes.chroot/ (sau gói, để không gói nào ghi đè)
   → các hook trong config/hooks/live/
   → tools/build/iso_image.py check-root: ảnh phải đúng là CaramOS, có lỗi thì dừng
   → ghi build/customized

3. repack.sh      mksquashfs build/squashfs/ → build/custom/casper/filesystem.squashfs
   → xorriso → CaramOS-VERSION-cinnamon-amd64.iso (thiếu build/customized thì từ chối)
```

## Quy ước

### Hook Files

- Vị trí: `config/hooks/live/`
- Đặt tên: `NNNN-ten.hook.chroot` (prefix 4 số thứ tự)
- Thứ tự thực thi: Tăng dần theo số (0100, 0200, 0900...)
- Ví dụ: `0100-caramos-setup.hook.chroot`
- Hook chỉ làm việc riêng của ảnh ISO. Thứ gì máy đã cài cũng cần thì vào gói, không vào hook hay overlay.
- Mỗi tệp trong `config/` (hook, tệp overlay) có một dòng lý do trong `tools/build/image-files.tsv`; thiếu dòng thì `tools/build/tests/test_image_files.py` báo đỏ. Chạy test đó: `python3 -B -m unittest discover -s tools/build/tests -t tools/build -p test_image_files.py`

### Bash Scripts

- Dùng `set -e` để xử lý lỗi
- Tất cả scripts trong `scripts/` đều có thể chạy độc lập với `--help`

### Cấu hình Version

- Chỉnh sửa `scripts/config.sh` để thay đổi: MINT_VERSION (kèm MINT_ISO_SHA256 của từng ISO), CARAMOS_VERSION, MIRROR
- Nén mặc định: lz4 (dev nhanh), xz cho release
- Bản sửa nóng tới máy người dùng có số CaramOS mới dạng `x.y.z.n`, ví dụ `make -C packages/caramos-ota prepare-release VERSION=1.5.2.1`, và thường không dựng ISO (tag `ota-x.y.z.n`). Khi ISO đã ra có lỗi mà bản cập nhật không chữa được, hay khi thay một bản có ISO vừa ra đã lỗi nặng, bản sửa nóng có ISO riêng: `make tag-release VERSION=x.y.z.n ISO=1` gắn tag `vx.y.z.n`, như 1.7.0.1. Không chỉ tăng đuôi `-0caramosN`: đuôi này chỉ dành cho lần dựng lại gói mà trên máy không đổi gì. Chi tiết trong [docs/release-version-tracking.md](docs/release-version-tracking.md).
  - Mọi bản, sửa nóng hay có ISO, đi theo 12 bước trong [docs/release-process.md](docs/release-process.md): đóng số bằng `prepare-release`, rồi ba lệnh ở thư mục gốc `make upload-test N=<n>` (PPA thử), `make tag-release VERSION=x` (gắn tag) và `make upload-release VERSION=x` (PPA chính). Lần dựng lại gói mà trên máy không đổi gì: `make -C packages/caramos-ota prepare-rebuild`. Bản vừa ra có lỗi nặng: mục "Dừng khẩn" của cùng tài liệu.

### Câu chữ: tiếng Việt viết trước, tiếng Anh viết riêng

Chủ dự án 21/12: hai ngôn ngữ chạy song song, không dịch từ tiếng Anh sang tiếng Việt. Áp dụng cho mọi chữ người dùng thấy (app, thông báo, trang web, bài đăng).

- Viết câu tiếng Việt trước, như người Việt vẫn nói với nhau. Không nghĩ bằng tiếng Anh rồi dịch ra.
- Câu tiếng Anh (msgid, `en.json`) viết riêng cho người đọc tiếng Anh, theo ý, không dịch từng chữ của câu tiếng Việt.
- Đọc to câu tiếng Việt trước khi gửi: nghe như dịch thì viết lại.
- Câu đã bị gạch: "Bạn quen dùng máy nào?" (nay là "Chọn giao diện quen thuộc"), "Chọn một kiểu, máy đổi ngay." (nay là "Bấm vào một giao diện để dùng ngay."), "Lúc nào cũng đổi lại được trong CaramOS Looks." (nay là "Bạn có thể tùy chỉnh lại sau trong CaramOS Looks."). Thêm ví dụ trong `docs/design-system.md` mục 7 của caramos-looks.

### Output

- ISO output: `CaramOS-${CARAMOS_VERSION}-cinnamon-amd64.iso`; ISO dựng thử từ nhánh có thêm số thử, `CaramOS-${CARAMOS_VERSION}-test<N>-cinnamon-amd64.iso`
- Build artifacts: thư mục `./build/`
- Source ISO được giữ nguyên trong cache/ sau khi extract

## Lưu ý quan trọng

### Yêu cầu

- Build cần **sudo/root** (mount, chroot, loop operations)
- Build local: Ubuntu 24.04/Mint 22/Debian base
- Build Docker hoạt động trên mọi hệ điều hành (macOS, Windows, mọi distro Linux)

### Khuyến nghị dùng Docker

Dùng Docker để build nếu không dùng Ubuntu 24.04:

```bash
docker compose up --build builder
# hoặc đơn giản:
make docker-build
```

### CI/CD

GitHub Actions chạy trên Ubuntu 24.04 runners:

- `.github/workflows/pr-checks.yml` chạy cho mỗi PR, vài phút: test + migration (`make validate`) + gói `.deb` của caramos-ota dựng bằng root như lúc dựng ISO, gói nguồn caramos-ota dựng như Launchpad (`.github/scripts/launchpad-like-build.sh`: không có gi, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`), gói nguồn `caramos-desktop` dựng như Launchpad cộng lintian, các gói của `caramos-desktop` cài rồi gỡ trong fake root không cần root (chia hai nửa chạy song song), test App Center bằng root, gói `.deb` và test trong fake root của caramos-convert, gói `.deb` và test của caramos-upgrade, gói `.deb` của caramos-business, caramos-ky-so, caramos-gtk-trim, xfce4-caramos-plugin, xfce4-panel, xfce4-settings, xfce4-taskmanager và xfdesktop4 (gói nào PR không sửa thì không có check; tên các gói đó ghi trong phần tóm tắt của lần chạy), test của `tools/qa`, `tools/build`, `tools/session`, `tools/lunar` và `tools/release`, kiểm tra cú pháp các script dựng ISO. PR không sửa gói nhỏ nào có 9 check, cộng một check cho mỗi workflow theo đường dẫn. Mọi check của PR phải xanh mới được merge. Bộ đầy đủ chạy sau mỗi lần merge vào `main` hay `caramos-1.7-packages` và khi bấm Run workflow; `tools/release/upload.py` đòi bộ đó xanh trên đúng commit trước khi tải lên PPA. Trên `caramos-1.7-packages`, lần merge mới hủy lần chạy của lần merge trước.
- Vài workflow chỉ chạy khi PR sửa đúng chỗ của nó: `desktop-piuparts.yml`, `adoption-tables.yml`, `artwork.yml`, `apt-repair.yml`, `diversion-sweeps.yml`. Chạy thì cũng phải xanh.
- `.github/workflows/build.yml` dựng hai ISO (Cinnamon, Xfce), mỗi bản khoảng 10 phút. Không chạy cho PR nữa: chạy khi push lên `main`, khi push tag `v*` (bản phát hành: R2, SourceForge, GitHub Release) và khi bấm Run workflow. Cần ISO của một PR thì bấm Run workflow trên nhánh của PR. Việc đầu tiên của nó (`tools/release/iso_gate.py`) từ chối tag có số không hợp với nhánh, series hay Linux Mint.
- **CaramOS 2.x phát hành từ `caramos-2.0`, không từ `main`.** GitHub chưa dựng ISO 2.x: hai ISO dựng trên máy của mình rồi đưa cho `make tag-release` bằng `HOME_ISO=`. Nhánh, series, số Mint và nơi dựng ISO của mỗi dòng nằm ở một chỗ, `caramos_ota/series.py`. Các check riêng của 2.x là `resolute.yml` và `resolute-builds.yml`; `upload.py` đòi chúng xanh trên đúng commit trước khi tải lên PPA chính. Cách làm: [docs/release-process.md](docs/release-process.md), mục cuối.
- **Trước khi gắn tag phát hành của 1.x (`v*` hay `ota-*`), hai bản dựng ISO mới nhất của `main` phải xanh, và phải là của đúng commit sẽ gắn tag.** Bản dựng ISO lỗi trên `main` chỉ hiện ở tab Actions, không chặn gì, nên phải tự xem:
  `gh run list -R VN-Linux-Family/CaramOS --workflow build.yml --branch main --event push -L 1 --json headSha,status,conclusion`
  `headSha` phải bằng commit sẽ gắn tag, `conclusion` phải là `success`. Đỏ thì đọc log trước: lỗi hạ tầng (Launchpad 503, mirror) thì `gh run rerun <id> --failed`; lỗi thật thì sửa bằng PR rồi đợi bản dựng mới của `main`.
  Tag chỉ gắn bằng `make tag-release VERSION=x` (bước 7 của [docs/release-process.md](docs/release-process.md)). Lệnh kiểm việc trên cùng mọi check khác của commit đó, hỏi gõ lại số, rồi mới gắn và push tag. Lệnh `gh` ở trên để bạn tự xem lý do khi nó từ chối.

### Kiểm tra sao cho đủ mà không phí

Đọc [docs/cach-kiem-tra.md](docs/cach-kiem-tra.md) trước khi sửa lỗi hay thử một bản. Tóm tắt: rà hết một lượt và ghi 20 đến 30 lỗi, sửa hết theo khu vực, dựng đúng một cặp ISO, rồi rà lại toàn bộ đúng **một** lần. Sửa lỗi nào thì chạy test của lỗi đó, không thử lại tất cả. Chỉ lỗi chặn người dùng (mất dữ liệu, không vào được máy, không cài hay cập nhật được, không gõ được tiếng Việt) mới giữ bản phát hành lại. Lỗi nhỏ sửa quá một giờ chưa xong thì ghi lại rồi chuyển sang đợt sau. Một lỗi phải thử tới vòng thứ ba là dấu hiệu hỏng ở cách làm: dừng và đem ra bàn với cả nhóm.

### App Center (submodule)

- `packages/caramos-app-center` là git submodule của repo riêng `VN-Linux-Family/CaramOS-app-center`, có version riêng và phát hành bằng GitHub Release, không qua PPA (`make -C packages/caramos-app-center release VERSION=x`, rồi push tag; workflow ký `latest.json` bằng chìa App Center).
- Clone: `git clone --recurse-submodules ...` hoặc `git submodule update --init`. Build ISO dựng gói từ submodule (`scripts/ota_bootstrap.sh`).
- Sửa App Center: commit + push trong submodule trước, rồi commit con trỏ submodule trong CaramOS.
- `caramos-ota` (`caramos_ota/app_center.py`) cài và cập nhật App Center từ GitHub Release trong lần kiểm tra OTA hằng ngày, sau khi kiểm tra chữ ký bằng chìa `usr/share/caramos-ota/keys/caramos-app-center-release.gpg`.

### Git Workflow

- Định dạng commit: prefix `[build]`, `[config]`, `[assets]`, `[docs]`
- AGENTS.md: Commit lên Git để team share context
- Không cần .claudeignore — project không phải TypeScript/Node.js

### Khi nào hỏi chủ dự án

Chủ dự án chốt ngày 22/12/2026. Mục đích: công việc dài không bị dừng giữa chừng để chờ trả lời.

- **Có phương án rõ ràng tốt hơn thì chọn luôn và làm tiếp.** Không dừng lại hỏi. Ghi vào sổ: câu hỏi, các phương án, phương án đã chọn, lý do, và phải sửa gì nếu chủ dự án chọn khác.
- **Xong cả phần việc dài mới hỏi, gom một lần, bằng ô chọn** (`AskUserQuestion`). Phương án đã làm đứng đầu và ghi "(Recommended)".
  - Chủ dự án chọn đúng phương án đó: không phải làm gì thêm.
  - Chủ dự án chọn khác: lúc đó mới sửa.
- **Việc quan trọng về bảo mật hoặc bên thứ ba** (tài khoản, khóa, dịch vụ bên ngoài): làm trước bằng bản giả lập (mock) để phần còn lại không bị chặn. Không phát hành, không nối vào dịch vụ thật. Xong xuôi thì hỏi một lần, được đồng ý mới nối thật.
- Quy tắc này nói khi nào hỏi, không bỏ bước kiểm nào: PR, CI xanh và duyệt vẫn như cũ. Phát hành (tag, PPA chính, ISO, GitHub Release) chỉ làm khi chủ dự án bảo.

## Đóng góp

Để xem hướng dẫn chi tiết về đóng góp (kiến trúc, sửa gói, quy trình test), xem [CONTRIBUTING.md](CONTRIBUTING.md).

Bảng tra nhanh:

| Muốn làm gì | Sửa ở đâu | Rồi chạy |
| --- | --- | --- |
| Đổi một mặc định, theme, panel, tệp hệ thống | `packages/caramos-desktop/` (README của nó, mục "How content gets into a package") | `make -C packages/caramos-desktop test`, rồi `make quick` |
| Sửa một thứ chỉ cho Mint 27 (CaramOS 2.x), máy 1.x không đổi | `packages/caramos-desktop/series/resolute/` (README của thư mục `series/`) | `make -C packages/caramos-desktop test-debs SERIES=resolute` |
| Thêm một ứng dụng có sẵn: vào ISO mới, và được cài cả trên máy đang chạy bằng gói ở lần cập nhật sau | `packages/caramos-desktop/debian/caramos-desktop-<cinnamon\|xfce>.d/10-apps.recommends` | `make quick` |
| Đổi icon, font, theme, con trỏ | `packages/caramos-artwork/` | `make quick` |
| Sửa trình cài đặt hay phiên chạy thử | `config/includes.chroot/` hoặc một hook, kèm một dòng trong `tools/build/image-files.tsv` | `make overlay && make repack` (lần đầu, hay sửa hook: `make quick`) |
| Đưa thay đổi tới máy đang dùng 1.x, từ 1.7.0 tới khi bàn giao đạt 100% | thêm một migration đánh dấu "superseded by package" (`packages/caramos-ota/MIGRATIONS.md`, trường `superseded_by_package`; `docs/release-process.md`, bước 1) | test của caramos-ota |
| Debug trong chroot | — | `make shell` |
| Test toàn bộ sau thay đổi | — | `make quick`, rồi thử ISO trong VM |
