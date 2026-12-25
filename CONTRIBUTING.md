# Hướng dẫn đóng góp — CaramOS

Cảm ơn bạn đã quan tâm đến CaramOS! Tài liệu này nói CaramOS được làm ra thế nào, muốn sửa một thứ thì sửa ở
đâu, dựng và thử ra sao.

> [README tiếng Việt](README.md) · [English](CONTRIBUTING_EN.md)

---

## Mục lục

- [CaramOS là các gói](#caramos-là-các-gói)
- [Sửa ở đâu](#sửa-ở-đâu)
- [Cấu trúc dự án](#cấu-trúc-dự-án)
- [Dựng ISO](#dựng-iso)
- [Sửa gói và thử nhanh](#sửa-gói-và-thử-nhanh)
- [Máy đang dùng 1.x và migration](#máy-đang-dùng-1x-và-migration)
- [Quy trình đóng góp](#quy-trình-đóng-góp)
- [Tiêu chuẩn code](#tiêu-chuẩn-code)
- [Báo lỗi và đề xuất](#báo-lỗi-và-đề-xuất)

---

## CaramOS là các gói

Từ bản 1.7.0, mọi thứ CaramOS thêm vào Linux Mint nằm trong các gói `.deb`: mặc định của tài khoản mới, panel,
bộ gõ, tên hệ thống, màn hình khởi động, hình nền, icon, font, theme. Máy Linux Mint 22 cài gói
`caramos-desktop-cinnamon` hay `caramos-desktop-xfce` là thành CaramOS (gói `caramos-convert` lo việc này cho người
dùng). Một bản cập nhật của gói tới máy đang dùng qua OTA, giống như nó vào ISO mới. Vì vậy sửa ở gói là đủ, không
phải viết lại thay đổi ở chỗ khác.

ISO vẫn được dựng bằng cách remaster ISO của Linux Mint, nhưng bước tùy biến bây giờ là cài các gói đó:

```text
ISO Linux Mint (kiểm SHA-256)
  → giải nén rootfs
  → dựng các gói .deb của CaramOS thành một kho apt cục bộ
  → trong chroot: gỡ ứng dụng Mint không dùng, cài caramos-desktop-<bản> và mọi gói nó khuyên dùng
  → chép các tệp chỉ ISO cần (config/includes.chroot/), chạy 5 hook
  → kiểm ảnh (tools/build/iso_image.py check-root): sai thì dừng
  → nén squashfs + xorriso → ISO CaramOS
```

Các gói:

| Gói | Thư mục nguồn | Có gì |
|---|---|---|
| `caramos-desktop-cinnamon`, `caramos-desktop-xfce` | `packages/caramos-desktop/` | Metapackage: cài kèm các gói dưới đây và các ứng dụng có sẵn trong ISO |
| `caramos-settings-common` | `packages/caramos-desktop/` | Những gì hai bản dùng chung: mặc định của tài khoản, bộ gõ, dịch vụ, Firefox, menu |
| `caramos-settings-cinnamon`, `caramos-settings-xfce` | `packages/caramos-desktop/` | Mặc định riêng của Cinnamon và của Xfce: panel, menu Start, phím tắt |
| `caramos-branding` | `packages/caramos-desktop/` | Tên hệ thống, menu khởi động, màn hình đăng nhập, logo, hình nền; chọn màn hình khởi động nào được dùng |
| `caramos-artwork` | `packages/caramos-artwork/` | Icon Tela, font Be Vietnam Pro, con trỏ, theme. Có số phiên bản riêng |
| `caramos-ota` | `packages/caramos-ota/` | Trung tâm cập nhật, Control Center, Kiểm tra driver, Góp ý & hỗ trợ, màn hình khởi động đang dùng (`caramos-khe`), và migration cho máy 1.x |
| `xfce4-caramos-plugin` | `packages/xfce4-caramos-plugin/` | Các plugin Xfce của CaramOS |

App Center là repo riêng
[VN-Linux-Family/CaramOS-app-center](https://github.com/VN-Linux-Family/CaramOS-app-center), gắn vào
`packages/caramos-app-center` bằng git submodule, có phiên bản riêng và phát hành bằng GitHub Release (không qua
PPA): push tag `vX.Y.Z` là xong, máy CaramOS tự cài bản mới trong lần kiểm tra OTA hằng ngày sau khi kiểm tra
chữ ký. Thêm hay sửa ứng dụng gợi ý: làm trong repo đó (xem README của nó), không cần ra bản CaramOS mới.

Landing page nằm ở repo riêng [VN-Linux-Family/caramos-landing](https://github.com/VN-Linux-Family/caramos-landing).

---

## Sửa ở đâu

| Bạn muốn | Sửa ở | Rồi chạy |
|---|---|---|
| Đổi một mặc định, theme, panel hay một tệp hệ thống | `packages/caramos-desktop/`. README của thư mục đó, mục "How content gets into a package", nói tệp nào đặt ở đâu | `make -C packages/caramos-desktop test`, rồi `make quick` |
| Thêm một ứng dụng có sẵn, trên ISO mới và cả [máy đang dùng](#thêm-một-ứng-dụng-có-sẵn) | `10-apps.recommends` của metapackage: `packages/caramos-desktop/debian/caramos-desktop-cinnamon.d/` hoặc `caramos-desktop-xfce.d/` | `make quick` |
| Đổi icon, font, theme, con trỏ | `packages/caramos-artwork/` | `make quick` |
| Sửa trình cài đặt hay phiên chạy thử từ USB | `config/includes.chroot/` hoặc một hook trong `config/hooks/live/`, kèm một dòng lý do trong `tools/build/image-files.tsv` | `make overlay && make repack`; lần đầu, hay sửa hook, thì `make quick` |
| Đưa thay đổi tới máy đang dùng 1.x, từ 1.7.0 tới khi bàn giao đạt 100% | thêm một migration ([bên dưới](#máy-đang-dùng-1x-và-migration)) | test của caramos-ota |

Gói nào cũng có README riêng: đọc nó trước khi sửa. `tools/build/tests/test_image_files.py` báo đỏ khi
`config/` có một tệp mà `image-files.tsv` không ghi lý do: tệp mà máy đã cài cũng cần thì phải vào gói.
Chạy test đó:

```bash
python3 -B -m unittest discover -s tools/build/tests -t tools/build -p test_image_files.py
```

### Thêm một ứng dụng có sẵn

Một dòng mới trong `10-apps.recommends` không chỉ đổi ISO. Máy đang chạy bằng gói cũng tự cài ứng dụng đó khi nhận bản
CaramOS có dòng này, nên chỉ thêm thứ mà hầu hết mọi người đều cần. Ai gỡ ứng dụng đó đi thì các bản sau không cài lại.
Máy 1.x thì khác: lúc bàn giao sang gói, máy không cài thêm ứng dụng nào trong danh sách, và sau đó chỉ nhận những dòng
mới thêm về sau.

---

## Cấu trúc dự án

```text
CaramOS/
├── build.sh                         # Điểm bắt đầu dựng ISO
├── Makefile                         # make build/release/quick/docker-build...
├── scripts/                         # Các bước dựng ISO
│   ├── config.sh                    # Số phiên bản, ISO Mint và SHA-256 của nó, mirror
│   ├── extract.sh                   # Mount ISO + unsquashfs
│   ├── customize.sh                 # Gói → overlay → hook → kiểm ảnh
│   ├── local_debs.sh                # Dựng các gói .deb thành kho apt cục bộ
│   ├── ota_bootstrap.sh             # Dựng .deb của caramos-ota và App Center
│   ├── packages.sh                  # Cài các gói vào ảnh
│   ├── overlay.sh                   # Chép config/includes.chroot vào ảnh
│   ├── repack.sh                    # mksquashfs + xorriso
│   ├── boot_config.sh               # Menu khởi động của USB
│   └── utils.sh                     # Log, công cụ dựng, tải và kiểm ISO
├── config/                          # Chỉ những gì ISO cần mà máy đã cài không cần
│   ├── includes.chroot/             # Tệp của phiên chạy thử và trình cài đặt
│   ├── hooks/live/                  # 5 hook: ngôn ngữ, tên trình cài đặt, sửa Ubiquity, câu hỏi cuối phiên chạy thử, initramfs
│   └── copyright                    # Nguồn và giấy phép của hình trong trình cài đặt
├── packages/
│   ├── caramos-desktop/             # Sáu gói của CaramOS, cùng một số phiên bản
│   ├── caramos-artwork/             # Icon, font, con trỏ, theme
│   ├── caramos-ota/                 # Trung tâm cập nhật và các công cụ, migration cho máy 1.x
│   ├── xfce4-caramos-plugin/        # Plugin Xfce
│   ├── caramos-app-center/          # App Center (git submodule: VN-Linux-Family/CaramOS-app-center)
│   └── ...                          # Các gói khác CaramOS dựng lại (fcitx5, xfdesktop4, xfce4-panel, xfce4-settings, xfce4-taskmanager, fastfetch...)
├── tools/build/                     # Kiểm ảnh ISO, kho cục bộ, đóng số bản thử, image-files.tsv
├── docs/                            # Tài liệu phát hành; docs/caramos-1.7-packages/ là thiết kế của 1.7
├── assets/                          # Logo, banner, ảnh chụp màn hình
└── .github/workflows/               # CI và phát hành
```

Tài liệu chi tiết:

- [packages/caramos-desktop/README.md](packages/caramos-desktop/README.md): các gói, cách đưa nội dung vào gói, test
- [packages/caramos-ota/README.md](packages/caramos-ota/README.md): Trung tâm cập nhật và OTA
- [tools/build/README.md](tools/build/README.md): các công cụ mà bản dựng ISO dùng
- [docs/release-process.md](docs/release-process.md): các bước phát hành
- [docs/cach-kiem-tra.md](docs/cach-kiem-tra.md): kiểm tra sao cho đủ mà không phí, lỗi nào thử tới đâu

---

## Dựng ISO

### Dựng trên máy mình

Cần Ubuntu 24.04, Linux Mint 22 hay Debian tương đương, có `sudo`, và chừng 20 GB trống cho work tree và ISO.

Clone kèm submodule App Center (repo đã clone trước đó thì chạy `git submodule update --init`):

```bash
git clone --recurse-submodules https://github.com/VN-Linux-Family/CaramOS.git
```

`build.sh` tự cài các công cụ nó cần (squashfs-tools, xorriso, debhelper...) khi máy còn thiếu.

Dựng bản dev, nén `lz4` cho nhanh:

```bash
make build
```

Dựng từ ISO Mint có sẵn (phải đúng SHA-256 ghi trong `scripts/config.sh`, nếu không bản dựng dừng):

```bash
make build ISO=linuxmint-22.3-cinnamon-64bit.iso
```

Dựng bản Xfce:

```bash
make -C packages/xfce4-caramos-plugin deb    # chạy trên máy mình, lệnh này dùng Docker
make -C packages/caramos-gtk-trim deb        # chỉ khi gói này chưa lên PPA
make -C packages/xfce4-panel deb             # chỉ khi gói này chưa lên PPA
MINT_EDITION=xfce make build
```

Gói Xfce nào đã có trên PPA thì bản dựng lấy từ PPA. Gói nào đang sửa (changelog ghi `UNRELEASED`) thì phải có
`.deb` dựng sẵn trong `build/` của nó; thiếu thì bản dựng dừng và in đúng lệnh cần chạy.

Đừng đặt `CARAMOS_TEST_N`. Bản dựng từ nhánh nào cũng tự đóng số thử `~test0` cho caramos-ota và
`caramos-desktop`. Số khác 0 chỉ dùng cho ISO đi cùng một lần tải lên PPA thử.

`make release VERSION=x.y.z` đóng số phát hành rồi dựng bản nén `xz`; việc này là của người phát hành
([docs/release-process.md](docs/release-process.md)).

### Dựng trong Docker

Dùng Docker nếu máy không phải Ubuntu, Mint hay Debian:

```bash
make docker-build
MINT_EDITION=xfce make docker-build
```

Lệnh `make -C packages/xfce4-caramos-plugin deb` vẫn chạy trên máy mình, không chạy trong container.

---

## Sửa gói và thử nhanh

`make build` dựng từ đầu rồi xóa `build/` khi xong. Để sửa và thử nhiều lần, giữ lại work tree:

| Bạn sửa gì | Chạy gì |
|---|---|
| Một gói (`packages/caramos-desktop`, `caramos-artwork`, `caramos-ota`...) | `make quick` |
| Một tệp trong `config/includes.chroot/` | lần đầu `make quick`; các lần sau, khi `build/` vẫn còn, chỉ cần `make overlay && make repack` |
| Một hook | `make quick` |
| Menu khởi động của USB | lần đầu `make quick`; các lần sau, khi `build/` vẫn còn, chỉ cần `make boot-only && make iso-only` |
| Số phiên bản | `make -C packages/caramos-ota prepare-release VERSION=x.y.z`, bước 3 của [docs/release-process.md](docs/release-process.md) |

`make quick` dựng lại mọi gói, cài lại chúng vào work tree đang có, chép overlay, chạy hook, kiểm ảnh rồi đóng ISO.
Thường mất vài phút. Lần đầu lâu hơn: phải giải nén ISO Mint, và `caramos-artwork` mất 5 tới 20 phút để dựng; bản
`.deb` của nó được giữ lại trong `packages/caramos-artwork/dist/` cho tới khi nguồn của nó đổi. `make quick` không
chạy test của các gói, nên chạy test đó riêng trước khi mở PR.

`make overlay` chỉ chép những gì có trong `config/includes.chroot/`. Sửa một tệp của gói rồi chạy `make overlay`
thì ISO không đổi gì. Lệnh này cũng không xóa gì: xóa hay đổi tên một tệp ở đó thì chạy `make clean-work` rồi
`make quick`, nếu không ISO vẫn còn tệp cũ.

Bị ngắt giữa chừng (Ctrl+C, mất điện), `make repack` sẽ từ chối đóng ISO từ work tree dở dang. Chạy lại
`make quick`; nếu bản dựng bảo chạy `make clean-work` thì làm theo, cache của ISO Mint vẫn được giữ.

Test của `caramos-desktop` cài và gỡ sáu gói trong một thư mục giả, không cần root:

```bash
make -C packages/caramos-desktop test
```

Cần `build-essential`, `dpkg-dev`, `debhelper`, `fakeroot` và `strace`. Bộ test dài (20 tới 40 phút trên máy
yếu); PR nào cũng chạy nó trên GitHub. Lúc đang sửa thì chạy riêng tệp test liên quan, như README của gói hướng dẫn.

Debug trong chroot:

```bash
make shell
```

---

## Máy đang dùng 1.x và migration

Máy cài từ ISO 1.x chưa chạy trên gói. Chúng được bàn giao sang gói ở bản 1.7.0.n, phát dần 5%, 25% rồi 100%. Từ
1.7.0 tới khi bàn giao đạt 100%, máy 1.x vẫn nhận thay đổi qua migration của caramos-ota.

Vì vậy, trong khoảng đó, thay đổi nào cần tới cả máy 1.x thì làm hai chỗ, trong cùng một PR:

1. sửa ở gói, như bảng [Sửa ở đâu](#sửa-ở-đâu);
2. thêm một migration làm cùng việc, với `superseded_by_package` trong `manifest.json` ghi tên gói đã có thay đổi
   đó. Máy chạy trên gói bỏ qua migration này.

Cách viết migration, các trường của `manifest.json` và cách test:
[packages/caramos-ota/MIGRATIONS.md](packages/caramos-ota/MIGRATIONS.md). Các bước đưa tới máy người dùng:
[docs/release-process.md](docs/release-process.md), phần 1.7.x. Bàn giao xong thì không viết migration mới nữa.

Quy tắc cho migration:

- Migration phải chạy lại được mà không hỏng gì, hoặc có điều kiện chặn chạy lặp.
- Không tải hay chạy script từ internet trong migration.
- Không tải `.deb` bằng tay; dùng APT và PPA đã cấu hình sẵn.
- Không ghi cứng tên người dùng như `caram` hay `mint`; phải tìm người dùng thật của desktop.
- Ghi log từng việc bằng `context.log(...)`.
- `dry-run` không được sửa hệ thống.
- Lệnh trong phiên người dùng như `systemctl --user`, `gsettings`, `fcitx5` phải có thời hạn ngắn và đường lui.

Test caramos-ota:

```bash
cd packages/caramos-ota
make compile
make validate
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests
```

`make test` của caramos-ota chạy migration trên máy ảo
([packages/caramos-ota/VM_DEV_WORKFLOW.md](packages/caramos-ota/VM_DEV_WORKFLOW.md)), không chạy trên máy mình.

---

## Quy trình đóng góp

1. Fork repo.
2. Tạo branch từ `main`, hoặc từ branch mà người duyệt chỉ định.
3. Mỗi thay đổi nhỏ và rõ phạm vi.
4. Test theo loại thay đổi.
5. Commit với message có prefix.
6. Mở Pull Request và mô tả:
   - thay đổi gì;
   - vì sao cần;
   - đã thử thế nào;
   - máy 1.x có cần migration không.

Mọi check của PR phải xanh mới được merge.

### Vai trò đóng góp

| Vai trò | Công việc |
|---|---|
| Tester | Thử ISO và bản cập nhật trên máy thật hoặc máy ảo, báo lỗi kèm log và ảnh |
| Developer | Sửa gói, script dựng ISO, sửa lỗi |
| Designer | Hình nền, icon, banner, nhận diện |
| Writer | README, hướng dẫn cho người dùng, changelog |

Khi đổi số phiên bản, xem danh sách trong
[docs/release-version-tracking.md](docs/release-version-tracking.md).

---

## Tiêu chuẩn code

### Commit message

Dự án dùng prefix ngắn, dễ nhìn:

```text
[build] script dựng ISO, Docker, CI, gói
[config] tệp của ISO trong config/, cấu hình hệ thống
[assets] logo, hình nền, ảnh chụp màn hình
[docs] README, hướng dẫn, changelog
[ota] caramos-ota, migration, Trung tâm cập nhật
[release] đóng số phiên bản, tag, thông tin phát hành
```

### Bash

- Dùng `set -e` hoặc tự kiểm lỗi từng lệnh. `set -e` không có tác dụng trong một hàm được gọi trong `if` hay
  trước `||`: khi đó mỗi lệnh cần `|| return` của nó.
- Log rõ đoạn nào đang làm gì.
- Không tải hay chạy script không kiểm soát.
- Script trong `scripts/` nên có `--help` nếu chạy riêng được.

### Script của gói

- Đường dẫn hệ thống trong script của gói đi qua `$DPKG_ROOT`; test của `caramos-desktop` kiểm việc này.
- Script của gói là `sh`, không phải `bash`; lintian chạy trên mỗi PR.

### Python

- Ưu tiên thư viện chuẩn, tránh thêm dependency nếu không cần.
- Không ghi cứng tên người dùng hay đường dẫn thư mục nhà.
- Kiểm tệp có tồn tại trước khi sửa hay xóa.

---

## Báo lỗi và đề xuất

Tạo issue tại: <https://github.com/VN-Linux-Family/CaramOS/issues>

Báo lỗi nên có:

- phiên bản CaramOS đang dùng;
- cài từ ISO nào, hay đã cập nhật qua OTA;
- cách làm lại lỗi;
- kết quả mong đợi;
- log liên quan, nhất là `/var/log/caramos-ota/` nếu lỗi khi cập nhật;
- ảnh hay video nếu là lỗi giao diện.

Đề xuất tính năng nên có:

- mô tả ngắn;
- vì sao cần;
- chỉ cho ISO mới, hay cho cả máy đang dùng.

---

<p align="center">
  <strong>CaramOS</strong> — Sweet & Simple Linux<br>
  <a href="https://github.com/VN-Linux-Family/CaramOS">github.com/VN-Linux-Family/CaramOS</a>
</p>
