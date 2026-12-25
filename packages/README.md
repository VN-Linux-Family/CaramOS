# CaramOS packages

Thư mục `packages/` chứa các Debian source package do CaramOS tự duy trì. Đây là lớp migration riêng của distro. Với OTA, CaramOS chốt model migration theo version: các thay đổi branding/cấu hình sau phát hành nằm trong `caramos-ota-update` migrations, không tách mỗi thay đổi thành một migration riêng.

> [!IMPORTANT]
> Kiến trúc OTA mới của CaramOS là **version migration-driven OTA**: migration index chỉ báo `release`, còn việc cập nhật thật được chạy theo chuỗi migration trong `caramos-ota-update`.

---

## 1. Mục tiêu của `packages/`

CaramOS là ISO remaster dựa trên Linux Mint/Ubuntu. Sau khi phát hành ISO, ta vẫn cần cập nhật các thành phần riêng mà không bắt user tải lại ISO.

Các package trong thư mục này dùng để:

- Cài/cập nhật công cụ OTA của CaramOS.
- Cài/cập nhật branding, wallpaper, icon, theme, cấu hình desktop.
- Cài/cập nhật cấu hình hệ thống mặc định.
- Cung cấp migration để nâng CaramOS từ version này lên version khác.
- Đẩy bản vá nhỏ qua PPA sau khi ISO đã phát hành.
- Kiểm thử pipeline build/upload PPA.

---

## 2. Kiến trúc OTA mới

Thay vì manifest liệt kê từng package cần `min_version`, CaramOS OTA dùng model giống database migration:

```text
current CaramOS version
  └── migration A -> B
      └── migration B -> C
          └── migration C -> D
              └── target/latest version
```

Ba command chính:

| Command | Vai trò |
|---|---|
| `caramos-ota` | Orchestrator: check OS/repo, tải manifest, so current/latest version, ghi state, gọi updater. |
| `caramos-ota-notifier` | Desktop UI: đọc state, hiện popup, gọi `pkexec caramos-ota --upgrade --yes`. |
| `caramos-ota-update` | Migration runner: chạy từng migration version theo thứ tự. |

Flow tổng thể:

```text
Contributor sửa package hoặc migration
  └── build .deb
      └── upload PPA ppa:vietnamlinuxfamily/caram-os
          └── cập nhật migration index release
              └── máy user chạy caramos-ota --check
                  ├── tải migration index
                  ├── thấy release > current_version
                  └── ghi available_update vào state

User đồng ý update
  └── caramos-ota --upgrade
      └── caramos-ota-update --target <release>
          ├── chạy migration current -> next
          ├── ghi state sau mỗi migration thành công
          ├── chạy migration next -> target
          └── cập nhật /etc/caramos-release
```

Điểm quan trọng:

- PPA vẫn là nơi chứa `.deb` thật sự.
- Migration metadata **không chứa script**, không chứa URL tải `.deb`.
- Manifest chỉ là metadata release: `release`, release notes, schema, codename/channel.
- Logic thay đổi hệ thống nằm trong migration code đã được đóng gói, review và cài qua APT.
- `caramos-ota` không nên biến thành mini package manager.
- `caramos-ota-update` mới là nơi quyết định update từng version làm gì.

---

## 3. Vai trò của `caramos-ota`

`caramos-ota` là package trung tâm trong `packages/`.

Nó gồm 3 phần:

```text
caramos-ota package
├── /usr/bin/caramos-ota              # check + orchestrator
├── /usr/bin/caramos-ota-notifier     # desktop notifier
└── /usr/bin/caramos-ota-update       # migration runner
```

Trách nhiệm tách rõ:

### `caramos-ota`

- Xác minh máy đang chạy đúng CaramOS.
- Xác minh PPA/keyring CaramOS đã được cài từ ISO.
- Tải manifest OTA online.
- Fallback sang migration-local manifest nếu online lỗi.
- So sánh `current_version` với `release`.
- Ghi `/var/lib/caramos-ota/state.json`.
- Khi upgrade, gọi `caramos-ota-update`.
- Không tự nhét toàn bộ migration logic vào CLI chính.

### `caramos-ota-notifier`

- Chạy trong desktop session.
- Đọc state do `caramos-ota --check` ghi.
- Hiện popup tiếng Việt.
- Khi user bấm cập nhật, gọi:

```bash
pkexec /usr/bin/caramos-ota --upgrade --yes
```

Notifier không tự parse manifest, không tự chạy APT, không tự quyết định update.

### `caramos-ota-update`

- Chạy với quyền root.
- Đọc current version và target version.
- Tìm chuỗi migration cần chạy.
- Chạy từng migration theo thứ tự.
- Ghi transaction/log sau từng bước.
- Cập nhật `/etc/caramos-release` khi migration thành công.
- Nếu lỗi, dừng ở version cuối cùng đã thành công để lần sau chạy tiếp.

---

## 4. Migration metadata và migration-local manifest

Có 2 loại manifest:

| Loại manifest | Vị trí | Vai trò |
|---|---|---|
| Migration metadata | `caramos_ota_update/migrations/migration.json` | Danh sách version migration được đóng gói. |
| Migration-local manifest | `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/migration.json` | Metadata đóng gói theo từng migration. |

### 4.1 URL manifest

`caramos-ota` build URL từ `/etc/caramos-release`:

```text
caramos_ota_update/migrations/migration.json
```

Ví dụ:

```text
caramos_ota_update/migrations/migration.json
https://caramos.vietnamlinuxfamily.net/ota/beta/noble/manifest.json
https://caramos.vietnamlinuxfamily.net/ota/stable/oracular/manifest.json
```

Cấu trúc deploy trên server:

```text
/ota/
├── stable/
│   ├── noble/
│   │   └── manifest.json
│   └── oracular/
│       └── manifest.json
└── beta/
    └── noble/
        └── manifest.json
```

### 4.2 Mẫu manifest mới

Manifest v1 theo migration model:

```json
{
  "schema": 1,
  "channel": "stable",
  "codename": "noble",
  "current_series": "1.x",
  "release": "1.0.2",
  "min_client_version": "1.0.2-0caramos1",
  "release_notes_vi": [
    "Cập nhật WPS Office.",
    "Sửa cấu hình input method.",
    "Cập nhật branding CaramOS."
  ],
  "release_notes_en": [
    "Update WPS Office.",
    "Fix input method configuration.",
    "Update CaramOS branding."
  ]
}
```

Quy tắc:

- `schema` giữ tương thích lâu nhất có thể.
- `channel` và `codename` phải khớp URL và `/etc/caramos-release`.
- `release` là target version mà migration runner có thể chạy tới.
- `min_client_version` là version tối thiểu của package `caramos-ota` có thể hiểu manifest này.
- Manifest không chứa command, shell script, URL `.deb` hoặc package action.
- Nếu cần logic mới, phát hành `caramos-ota` mới qua PPA trước, rồi mới nâng manifest.

---

## 5. Migration model

Migration là một bước nâng CaramOS từ version này sang version kế tiếp.

Ví dụ:

```text
1.0.2 -> 1.0.3
1.0.3 -> 1.0.4
1.0.4 -> 1.0.5
```

Source nên có dạng:

```text
packages/caramos-ota/
└── usr/lib/python3/dist-packages/
    └── caramos_ota_update/
        ├── __init__.py
        ├── cli.py
        ├── runner.py
        ├── context.py
        ├── apt.py
        └── migrations/
            ├── __init__.py
            ├── v1_0_2_to_v1_0_3.py
            ├── v1_0_3_to_v1_0_4.py
            └── v1_0_4_to_v1_0_5.py
```

Một migration nên khai báo rõ:

```python
FROM_VERSION = "1.0.3"
TO_VERSION = "1.0.2"
DESCRIPTION = "Install WPS Office and update Vietnamese input defaults"


def run(context):
    context.apt_install([
        "wps-office",
        "fcitx5",
    ])
    context.ensure_service_enabled("fcitx5")
    context.update_release_file("1.0.2")
```

Rule cho migration:

- Mỗi migration chỉ đi từ một version sang version kế tiếp.
- Migration phải idempotent càng nhiều càng tốt.
- Không append config mù quáng gây duplicate.
- Không tải `.deb` thủ công nếu có thể cài qua APT/PPA.
- Mỗi bước nguy hiểm phải log rõ.
- Nếu fail, dừng ngay, giữ state/log để debug.
- Không nhét nhiều release vào một migration khổng lồ.

---

## 6. Cấu trúc thư mục `packages/`

```text
packages/
├── README.md
├── caramos-ota/
│   ├── README.md
│   ├── README_EN.md
│   ├── IMPLEMENTATION_PLAN.md
│   ├── debian/
│   ├── etc/
│   ├── lib/
│   └── usr/
├── caram-os-demo/
│   ├── debian/
│   └── ...
├── caramos-convert/
│   ├── README.md
│   ├── Makefile
│   ├── apt/
│   ├── data/
│   ├── debian/
│   ├── src/
│   ├── support/
│   └── tests/
├── caramos-gtk-trim/
│   ├── Makefile
│   ├── data/
│   ├── debian/
│   └── src/
├── caramos-ky-so/
│   ├── README.md
│   ├── Makefile
│   ├── debian/
│   ├── tests/
│   └── usr/
├── opensc/
│   ├── README.md
│   ├── Makefile
│   └── patches/
├── printer-driver-captdriver/
│   ├── README.md
│   ├── Makefile
│   ├── upstream-refs.txt
│   ├── debian/
│   ├── tests/
│   └── tools/
├── xfce4-docklike-plugin/
│   ├── README.md
│   ├── Makefile
│   └── debian/
├── xfce4-caramos-plugin/
│   ├── README.md
│   ├── Makefile
│   ├── debian/
│   └── src/
├── xfce4-panel/
│   ├── README.md
│   ├── Makefile
│   ├── debian/
│   └── tests/
├── xfdesktop4/
│   ├── README.md
│   ├── Makefile
│   └── debian/
├── *.deb
├── *.buildinfo
└── *.changes
```

### `caramos-ota/`

Source Debian package của OTA. Đây là package vận hành thật và là nơi chứa CLI, notifier, updater, migration runner.

Tài liệu chi tiết:

- [caramos-ota/README.md](./caramos-ota/README.md)

### `printer-driver-captdriver/`

Driver mã nguồn mở captdriver cho máy in Canon CAPT (LBP2900/LBP2900B...), đóng gói cho PPA. Mã upstream được tải theo commit đã ghim lúc build, repo chỉ giữ `debian/` (bản vá, PPD có device ID, script tự sửa hàng in) và máy in ảo `tests/vlbp2900.py` để thử không cần máy thật. Cắm máy in vào là Driver Check của `caramos-ota` báo ngay và đề nghị cài gói này. Khi upstream thay đổi: `make check-upstream` cho biết có gì mới, `make bump` nâng lên commit mới (mục "Bảo trì" trong README của gói).

Tài liệu chi tiết:

- [printer-driver-captdriver/README.md](./printer-driver-captdriver/README.md)

### `veyon/4.11/`

Veyon 4.11 cho Phòng máy, đóng gói cho PPA từ packaging của Debian. Bản này dùng Qt 6 và giữ đúng năm tên gói của Veyon 4.7.5 trong Ubuntu, nên apt nâng tại chỗ. `packages/veyon/` là công thức cũ `4.7.5+caramos1`.

Mỗi ngày, workflow `.github/workflows/veyon-upstream.yml` xem Veyon có bản ổn định mới hơn bản gói đang dựng không. Có thì workflow:

1. đổi số phiên bản ngay trên máy chạy CI;
2. dựng gói như Launchpad dựng;
3. chạy `make test`;
4. mở issue "Veyon x.y.z: …". Gói đã dựng và nhật ký nằm ở mục Artifacts của lần chạy.

Workflow không commit và không đưa gì lên PPA. Khi có issue báo dựng và test xong:

1. `make -C packages/veyon/4.11 bump NEW=x.y.z`, rồi commit.
2. Thử trên phòng máy ảo, gồm máy giáo viên và máy học sinh cài từ bản CaramOS mới nhất: khóa màn hình, chiếu màn hình, tin nhắn, máy cập nhật lệch nhau.
3. Gói lên PPA cùng bản CaramOS kế tiếp: `make upload-test N=<n>` rồi `make upload-release VERSION=x` ở thư mục gốc gửi nó trước caramos-ota ([docs/release-process.md](../docs/release-process.md)).
4. Thêm một migration mới trong `caramos-ota` gọi `upgrade_to(context, VERSION)` của `20261126120000_computer_lab_veyon_4_11`, như `20261205100000_computer_lab_veyon_4_11_6`, để máy Phòng máy tự lên bản này, rồi phát hành `caramos-ota`. Không có migration thì bản mới chỉ hiện trong Trình quản lý cập nhật.

Issue báo không qua sẽ ghi bước bị dừng và phần cuối nhật ký. Sửa gói xong thì chạy lại workflow bằng tay (Run workflow, nhập version). Trên máy mình, `make check-upstream` làm đúng bước kiểm tra đó.

### `caramos-convert/`

Biến máy Linux Mint 22.x (Cinnamon hoặc Xfce) thành CaramOS mà không cần cài lại máy, từ CaramOS 1.7.0. Người dùng tải
file `.deb` từ trang CaramOS; gói không lên PPA, vì máy Mint chưa có PPA của CaramOS. Máy không chuyển được thì gói từ
chối trước khi ghi bất cứ thứ gì. Đang làm, chưa phát hành. Test: `make test`; dựng: `make deb`.
Cách đưa file tới người dùng: [docs/release-process.md](../docs/release-process.md#caramos-convert-file-deb-cho-máy-linux-mint).

Tài liệu chi tiết:

- [caramos-convert/README.md](./caramos-convert/README.md)

### `caramos-upgrade/`

Đưa máy CaramOS 1.x (Linux Mint 22.3) lên CaramOS 2.x (Linux Mint 27) mà không cần cài lại máy. Mới có phần xem trước:
`caramos-upgrade --check` nói máy có lên được không, tải bao nhiêu, gói nào tới, gói nào đi và điều gì đang cản. Đang
làm, chưa phát hành. Test: `make test`; dựng: `make deb`.

Tài liệu chi tiết:

- [caramos-upgrade/README.md](./caramos-upgrade/README.md)

### `caramos-gtk-trim/`

Một module GTK 3 viết bằng C. Mọi chương trình GTK 3 của phiên làm việc nạp nó qua `GTK_MODULES`
(`/etc/X11/Xsession.d/91caramos-trim`). 30 giây sau khi chương trình khởi động, và 5 giây sau mỗi lần đổi theme, icon,
con trỏ hay font (áp một kiểu của CaramOS Looks), module gọi `malloc_trim(0)`. glibc giữ lại phần bộ nhớ chương trình
đã trả nếu nó nằm giữa heap; lệnh này trả phần đó cho máy. Đo trên máy ảo ngày 21/12: sau khi đăng nhập, bản Xfce dùng
ít hơn 24 MiB và bản Cinnamon ít hơn 51 MiB; sau khi thử 12 kiểu trong một phiên, ít hơn 113 MiB (Xfce) và 152 MiB
(Cinnamon). Test (`make -C src check`, trong `dpkg-buildpackage`) chạy trên Xvfb. Dựng: `make deb`. Đưa lên PPA:
`make upload-test`, rồi `make upload` ([tools/release/README.md](../tools/release/README.md)).

### `caramos-ky-so/`

Ký số CaramOS: hai công cụ "Kiểm tra chữ ký PDF" và "Ký PDF" (ký bằng USB token qua PKCS#11), cài từ bước Chữ ký số của App Center. pyHanko được kèm sẵn trong gói, vì Ubuntu 24.04 không có. Chứng thư gốc của NEAC và Ban Cơ yếu đi kèm chỉ dùng để kiểm tra giấy tờ, không vào kho chứng thư chung của máy. Gói đòi bản OpenSC của CaramOS ở `opensc/`. Test: `make test-docker`; dựng: `make source`, `make deb`; đưa lên PPA: `make upload`.

Tài liệu chi tiết:

- [caramos-ky-so/README.md](./caramos-ky-so/README.md)

### `fcitx5-lotus/`

Lotus dựng lại cho CaramOS 2.x, số cao hơn bản noble; không dựng cho 1.x. Chi tiết: [fcitx5-lotus/README.md](fcitx5-lotus/README.md).

### `broadcom-sta/`, `evdi/` và `caramos-canon-capt-libs/`

Ba gói chỉ cho CaramOS 2.x (Ubuntu 26.04), không dựng cho 1.x:

- `broadcom-sta/`: driver Wi-Fi `wl` của Broadcom, bản `-33` của Debian (bản của Ubuntu 26.04 không dựng được cho nhân
  7.3), thêm lại trường `Modaliases` để Kiểm tra driver tự đề nghị cài. Phần nhị phân là của Broadcom: không có tệp nào
  của nó trong kho mã. [broadcom-sta/README.md](./broadcom-sta/README.md)
- `evdi/`: module của màn hình DisplayLink, bản 1.15.1 của Debian dựng lại không vá. [evdi/README.md](./evdi/README.md)
- `caramos-canon-capt-libs/`: `libxml2` và ICU của Ubuntu 24.04 (i386) trong một thư mục riêng, cho driver CAPT 2.71 của
  Canon mà Kiểm tra driver tải từ Canon. [caramos-canon-capt-libs/README.md](./caramos-canon-capt-libs/README.md)

### `opensc/`

OpenSC 0.25 của Ubuntu 24.04 cộng năm bản vá lấy từ dự án OpenSC. Có các bản vá này thì OpenSC đọc được token Feitian ePass2003 mà phần lớn nhà cung cấp chữ ký số ở Việt Nam phát (kiểu dữ liệu ENTERSAFE-ESPK, PR #3835 chưa được nhận vào mã chính thức), báo được số lần thử mã PIN, và nối lại kết nối bảo mật với token khi bị lỗi. Repo chỉ giữ bản vá và công thức: `make source` tải đúng gói nguồn của Ubuntu theo SHA-256 rồi thêm bản vá. Khi OpenSC phát hành bản có đủ các sửa lỗi này thì bỏ gói. Khi Ubuntu ra bản opensc mới hơn, phải dựng lại công thức trên bản đó, vì bản của Ubuntu sẽ thay bản của CaramOS trên máy người dùng.

Tài liệu chi tiết:

- [opensc/README.md](./opensc/README.md)

### `xfce4-docklike-plugin/` và `xfce4-caramos-plugin/`

Hai plugin thanh tác vụ của bản Xfce, đóng gói cho PPA:

- Docklike là đảo giữa (ứng dụng ghim và đang chạy). Ubuntu 24.04 không có gói này.
- `xfce4-caramos-plugin` giữ chỗ cho Control Center của `caramos-ota` trong đảo phải.

Khi dựng ISO bản Xfce, `scripts/packages.sh` cài cả hai: có `build/*.deb` thì cài bản đó, không có thì lấy từ PPA.
Vì vậy phải đưa hai gói lên PPA trước khi gắn tag bản phát hành đầu tiên có Xfce.

Tài liệu chi tiết:

- [xfce4-docklike-plugin/README.md](./xfce4-docklike-plugin/README.md)
- [xfce4-caramos-plugin/README.md](./xfce4-caramos-plugin/README.md)

### `xfce4-panel/`

Thanh tác vụ của bản Xfce: xfce4-panel 4.18.4 của Ubuntu 24.04 (gói nguồn 4.18.4-1ubuntu0.1, SHA-256 ghim trong
`Makefile`) thêm một bản vá của chính Xfce (có từ 4.20.4), để biểu tượng khay kiểu cũ (XEmbed: chương trình chạy bằng
Wine như LINE, IBus, ứng dụng đời cũ) hiện ra khi khay chạy trong thanh tác vụ như trên CaramOS, và một bản vá
của CaramOS để thanh tác vụ không mất khi khởi động lại. Dựng ISO, phát hành và tới máy như `xfdesktop4/`. Khi Ubuntu ra bản xfce4-panel mới hơn, phải dựng lại gói trên bản đó; bản cho
Ubuntu 26.04 (4.20.7) chỉ có bản vá thứ hai, trong `series/resolute/`. Test: `make deb`, rồi `make test` (cần Docker).

Tài liệu chi tiết:

- [xfce4-panel/README.md](./xfce4-panel/README.md)

### `xfce4-settings/`

Bộ cài đặt của Xfce cho CaramOS 2.x (xfce4-settings 4.20.1 của Ubuntu 26.04), thêm ba bản vá: tên tiếng Việt trong menu, ô "Tỷ lệ" của trang Hiển thị
gõ được số thập phân bằng tiếng Việt, và ảnh chụp màn hình không còn mất khỏi bảng nhớ tạm. Không dựng cho 1.x, vì bản 4.18
của Mint 22.3 không có hai lỗi đó. Test: `make deb`, rồi `make test` (cần Docker).

Tài liệu chi tiết:

- [xfce4-settings/README.md](./xfce4-settings/README.md)

### `xfce4-taskmanager/`

Quản lý tác vụ của Xfce cho CaramOS 2.x (xfce4-taskmanager 1.5.8 của Ubuntu 26.04), thêm hai bản vá: danh sách không còn đầy
"bwrap", và chữ tiếng Việt đủ cả cửa sổ. Không dựng cho 1.x. Test: `make deb`, rồi `make test` (cần Docker).

Tài liệu chi tiết:

- [xfce4-taskmanager/README.md](./xfce4-taskmanager/README.md)

### `xfdesktop4/`

Màn hình nền của bản Xfce: xfdesktop 4.18.1 của Ubuntu 24.04 (gói nguồn `xfdesktop4` 4.18.1-1build3, SHA-256 ghim
trong `Makefile`) thêm một bản vá để menu chuột phải có **New ▸ Folder** (tiếng Việt: **Mới ▸ Thư mục**) như Nemo và
sách Tin học: "Folder" rồi các mẫu tài liệu và "Empty File" trong một menu con "New". `debian/` là của Ubuntu cộng
bản vá và một mục changelog (`make ubuntu-diff`). ISO bản Xfce cài nó cùng hai plugin thanh tác vụ (dừng dựng nếu
thiếu, nên phải lên PPA trước khi gắn tag); máy đã cài nhận bản mới qua lần kiểm tra hằng ngày của caramos-ota
(`caramos_ota/own_apps.py` nâng gói đã cài lên đúng số ghi trong danh sách gói của bản CaramOS đang cài, nên bản mới
tới máy cùng bản CaramOS kế tiếp; xem mục 9). Khi Ubuntu ra bản xfdesktop4 mới hơn, phải dựng lại gói trên bản đó.

Tài liệu chi tiết:

- [xfdesktop4/README.md](./xfdesktop4/README.md)

### `caram-os-demo/`

Package demo dùng để kiểm thử PPA/build/install flow. Không phải package vận hành chính của distro.

### Hai series: noble (CaramOS 1.x) và resolute (CaramOS 2.x)

Mỗi gói có một nguồn, dựng được cho cả hai: `make source` cho noble, `make source SERIES=resolute` cho resolute (ra
`build/resolute/`). `series.mk` giữ phần chung. Gói là nguồn của Ubuntu hay Mint cộng bản vá thì dùng thêm
`ubuntu-source.mk`, và phần riêng của resolute (phiên bản gốc, SHA-256, bản vá đã chuyển) nằm trong
`series/resolute/` của gói. Changelog trong git luôn ghi noble; bản dựng cho resolute đóng số trong bản sao dưới `build/`.

Một PPA chỉ nhận một số phiên bản của một nguồn một lần, dù là series nào, nên bản cho resolute phải có số riêng:

| Loại gói | noble | resolute | Vì sao |
| --- | --- | --- | --- |
| Nguồn của mình | `2.21.0` | `2.21.0+26.04.1` | Cao hơn bản noble nên máy nâng cấp nhận nó; thấp hơn `2.21.1` |
| Nguồn của mình, dựng lại riêng cho resolute | `2.21.0` | `2.21.0+26.04.2` | `SERIES_BUILD=2` |
| Nguồn của Ubuntu cộng bản vá | `5.1.7-1build3+caramos2` | `5.1.19-1caramos1` | Cao hơn `5.1.19-1` và `5.1.19-1build1`; thấp hơn `5.1.19-1ubuntu0.1`, nên bản vá bảo mật của Ubuntu vẫn tới máy |
| Nguồn của Mint cộng bản vá | `4.18.1-1build3+caramos1` | `4.20.1-1ubuntu3+mint27+caramos1` | Cao hơn bản của Mint |
| Nguồn của Ubuntu cộng bản vá, chỉ cho resolute (`xfce4-settings`, `xfce4-taskmanager`) | không có | `4.20.1-1ubuntu2+caramos1` | Changelog trong git ghi thẳng `resolute` |
| Lotus | của Lotus: `7.1.2-1` | `7.1.2-1+26.04.1` | [fcitx5-lotus/README.md](fcitx5-lotus/README.md) |
| Nguồn của Debian, chỉ cho resolute | không có | `6.30.223.271-33caramos1` | Cao hơn `-33` và `-33build1`; thấp hơn `-33ubuntu1` và `-34`, nên bản sửa của Ubuntu vẫn tới máy ([broadcom-sta/README.md](broadcom-sta/README.md)) |
| Gói của mình, chỉ cho resolute | không có | `1.0` | Changelog ghi thẳng `resolute`, không có bản noble để xếp trên ([caramos-canon-capt-libs/README.md](caramos-canon-capt-libs/README.md)) |

Đuôi `~...` thì sai: nó xếp thấp hơn bản noble, và máy nâng cấp giữ bản cũ. Hai bản của cùng một changelog đi lên PPA
cùng một đợt: để noble đi trước một số thì máy nâng cấp lại có số cao hơn bản resolute. Máy 1.x không bao giờ nhận bản
resolute, vì mỗi series có một mục riêng trong PPA. `tests/test_series.py` thử các số này bằng `dpkg --compare-versions`:

```bash
python3 -B -m unittest discover -s packages/tests
```

Dựng thử như Launchpad (không mạng, không HOME, chạy cả test, rồi lintian), series đọc từ gói nguồn:

```bash
make -C packages/opensc source SERIES=resolute
LINTIAN=errors .github/scripts/launchpad-like-build.sh packages/opensc/build/resolute/opensc_*.dsc /tmp/opensc-debs
```

`veyon/` (4.7.5) và `caram-os-demo/` chỉ có cho noble: gói đầu đã được `veyon/4.11/` thay, gói sau chỉ để thử PPA.

### Output build

Các file `.deb`, `.buildinfo`, `.changes` là output của `dpkg-buildpackage`. Không nên commit nếu không có lý do release rõ ràng.

---

## 7. Thêm update CaramOS mới

Giả sử muốn nâng CaramOS từ `1.0.3` lên `1.0.2`.

### Bước 1: Thêm migration

Tạo file:

```text
packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/v1_0_3_to_v1_0_4.py
```

Migration chứa các action cần thiết:

- cài/nâng package qua APT;
- xóa package cũ nếu cần;
- sửa config;
- enable/disable service;
- cập nhật branding;
- cập nhật `/etc/caramos-release` sau khi thành công.

### Bước 2: Tăng version `caramos-ota`

Sửa:

```text
packages/caramos-ota/debian/changelog
```

Ví dụ:

```text
caramos-ota (1.0.2-0caramos1) noble; urgency=medium
```

### Bước 3: Build và test

```bash
cd packages/caramos-ota
python3 -m py_compile \
  usr/bin/caramos-ota \
  usr/bin/caramos-ota-notifier \
  usr/bin/caramos-ota-update \
  usr/lib/python3/dist-packages/caramos_ota/*.py \
  usr/lib/python3/dist-packages/caramos_ota_notifier/*.py \
  usr/lib/python3/dist-packages/caramos_ota_update/*.py \
  usr/lib/python3/dist-packages/caramos_ota_update/migrations/*.py

dpkg-buildpackage -us -uc -b
```

### Bước 4: Upload PPA

Đây là cách của 1.0.x, giữ lại để đọc. Từ 1.7.0, `caramos-ota` lên `ppa:vietnamlinuxfamily/caram-os` cùng cả bộ gói của bản, theo 12 bước của [docs/release-process.md](../docs/release-process.md).

### Bước 5: Cập nhật migration index

Sau khi PPA publish xong, đổi:

```json
{
  "release": "1.0.2",
  "min_client_version": "1.0.2-0caramos1"
}
```

Nếu client cũ chưa hiểu migration model, cần bridge rollout: phát hành bản bridge trước, manifest cũ yêu cầu update lên bridge, sau đó mới publish manifest mới.

---

## 8. Compile, build và test cho contributor

### 8.1 Chuẩn bị môi trường

Test tốt nhất trong VM CaramOS/Linux Mint 22/Ubuntu 24.04.

```bash
sudo apt update
sudo apt install --yes build-essential devscripts debhelper dh-python python3 python3-gi gir1.2-gtk-3.0
```

### 8.2 Compile Python

```bash
cd packages/caramos-ota
python3 -m py_compile \
  usr/bin/caramos-ota \
  usr/bin/caramos-ota-notifier \
  usr/bin/caramos-ota-update \
  usr/lib/python3/dist-packages/caramos_ota/*.py \
  usr/lib/python3/dist-packages/caramos_ota_notifier/*.py \
  usr/lib/python3/dist-packages/caramos_ota_update/*.py \
  usr/lib/python3/dist-packages/caramos_ota_update/migrations/*.py
```

Nếu package update module chưa tồn tại trong source hiện tại, compile các path đang có trước; khi refactor xong phải thêm `caramos_ota_update` vào checklist.

### 8.3 Validate manifest bundled

```bash
cd packages/caramos-ota
python3 -m json.tool usr/lib/python3/dist-packages/caramos_ota_update/migrations/migration.json >/dev/null
```

Manifest migration model cần có:

```text
schema
channel
codename
release
release_notes_vi/release_notes_en
```

### 8.4 Build Debian package

```bash
cd packages/caramos-ota
dpkg-buildpackage -us -uc -b
```

Output nằm ở thư mục cha `packages/`.

### 8.5 Inspect `.deb`

```bash
cd packages
dpkg-deb -c caramos-ota_1.0.2-0caramos1_all.deb
```

Cần thấy:

```text
/usr/bin/caramos-ota
/usr/bin/caramos-ota-notifier
/usr/bin/caramos-ota-update
/usr/lib/python3/dist-packages/caramos_ota/
/usr/lib/python3/dist-packages/caramos_ota_notifier/
/usr/lib/python3/dist-packages/caramos_ota_update/
caramos_ota_update/migrations/migration.json
/lib/systemd/system/caramos-ota-check.service
/lib/systemd/system/caramos-ota-check.timer
/etc/xdg/autostart/caramos-ota-notifier.desktop
```

### 8.6 Test install local trong VM

```bash
cd packages
sudo apt install ./caramos-ota_1.0.2-0caramos1_all.deb
```

Kiểm tra:

```bash
command -v caramos-ota
command -v caramos-ota-notifier
command -v caramos-ota-update
caramos-ota --version
```

### 8.7 Test check/update

```bash
sudo caramos-ota --status
sudo caramos-ota --check
sudo caramos-ota --dry-run
sudo caramos-ota-update --target 1.0.2 --dry-run
```

Kỳ vọng:

- `--check` không chạy migration, không cài gói CaramOS mới; caramos-ota và các gói CaramOS đã có trên máy thì có nâng.
- `--dry-run` không sửa hệ thống.
- Nếu không phải CaramOS, fail closed.
- Nếu migration index lỗi, fail closed và log rõ lỗi.
- Updater in đúng migration path cần chạy.

### 8.8 Test offline manifest

```bash
cd packages/caramos-ota
PYTHONPATH=usr/lib/python3/dist-packages python3 - <<'PY'
from pathlib import Path
import json

path = Path("usr/lib/python3/dist-packages/caramos_ota_update/migrations/migration.json")
manifest = json.loads(path.read_text(encoding="utf-8"))
assert manifest["schema"] == 1
assert manifest["codename"]
assert manifest["release"]
print("migration-local manifest OK")
PY
```

### 8.9 Test migration thật trong VM snapshot

```text
1. Cài ISO hoặc VM ở version cũ.
2. Cài/PPA publish caramos-ota mới có migration.
3. Cập nhật manifest release.
4. Chạy sudo caramos-ota --check.
5. Chạy sudo caramos-ota-update --target <version> --dry-run.
6. Chạy sudo caramos-ota --upgrade.
7. Kiểm tra /etc/caramos-release đã lên version mới.
8. Kiểm tra log/state không báo failed.
```

### 8.10 Cleanup trước khi commit

Không commit output build/cache:

```bash
find packages -name '__pycache__' -type d -prune -exec rm -rf {} +
rm -f packages/*.deb packages/*.buildinfo packages/*.changes packages/*.dsc packages/*.tar.*
```

---

## 9. Quy ước version

Package CaramOS nên dùng suffix rõ ràng:

```text
1.0.2-0caramos1
```

Ý nghĩa:

- `1.0.2`: version CaramOS/OTA nội bộ.
- `0caramos1`: Debian packaging revision dành cho CaramOS.

Khi upload PPA, version mới phải lớn hơn version cũ theo Debian version comparison.

### Sửa một gói lẻ giữa hai bản phát hành

Từ CaramOS 1.7.0, máy chỉ nâng một gói lẻ của CaramOS (fcitx5, Veyon, xfce4-caramos-plugin, caramos-business...) lên
đúng số ghi trong danh sách gói của bản CaramOS đang cài (`caramos_ota/ppa_packages.json`). Danh sách này do
`make -C packages/caramos-ota prepare-release VERSION=x` viết lại mỗi lần phát hành, theo số ở đầu changelog của từng
gói. Vì vậy bản mới của một gói lẻ tới máy người dùng cùng bản CaramOS kế tiếp, không sớm hơn.

- Gói có `debian/changelog`: thêm mục changelog với `UNRELEASED` thay cho `noble` và để nguyên như thế trong pull
  request. Người chuẩn bị bản phát hành sẽ đổi thành `noble` và cho gói số của nó. Đặt số riêng ngay trong pull
  request thì test `test_the_list_matches_the_changelogs` (`tools/qa/tests/test_ppa_package_list.py`) báo đỏ.
- Gói đã có trên PPA mà còn mục `UNRELEASED` thì `prepare-release` và `check-release` dừng và nêu tên thư mục: thay
  đổi đó sẽ bị bỏ lại trên mọi máy nếu cứ phát hành. Gói chưa từng lên PPA (`caramos-gtk-trim`) chỉ được nhắc tên và
  không vào danh sách.
- `fcitx5/`, `opensc/` và `veyon/` không có `debian/` (gói nguồn của Ubuntu cộng bản vá) nên không có dấu
  `UNRELEASED`: sửa thì giữ nguyên `VERSION` trong `Makefile`. Người chuẩn bị bản phát hành nâng `VERSION`; trước đó
  bước gắn tag không cho qua. `make print-version` của ba thư mục này in số đang dùng.
- Số trên PPA mà cao hơn số trong git thì `prepare-release` dừng và in cả hai số: ai đó đã đưa lên một bản không có
  trong git. Đưa bản đó vào git trước, với đúng số ấy hoặc số cao hơn (mục changelog; `VERSION` trong `Makefile` với
  `fcitx5/`, `opensc/` và `veyon/`), rồi chạy lại `prepare-release`.

---

## 10. Policy cho contributor

- Không nhét toàn bộ logic vào một file `/usr/bin` dài.
- CLI entrypoint chỉ nên mỏng, logic nằm trong Python package.
- Update hệ thống phải chạy qua migration rõ version.
- Migration phải idempotent càng nhiều càng tốt.
- Không tự thêm PPA trong OTA; PPA/keyring phải đến từ ISO.
- Không tải `.deb` thủ công từ manifest.
- Không chạy script từ Internet.
- Lần kiểm hằng ngày chỉ động tới những gì đã có trên máy: caramos-ota, App Center, các gói CaramOS, bộ giao diện của CaramOS Looks, bản cập nhật Zalo đang chờ và WPS Office cài dở. Migration đi đường riêng (mục 2 của [caramos-ota/README.md](./caramos-ota/README.md)).
- Luôn test trong VM/snapshot trước khi release.

---

## 11. Checklist trước khi release OTA

- [ ] Migration mới có `FROM_VERSION` và `TO_VERSION` rõ ràng.
- [ ] Migration chạy được dry-run.
- [ ] Migration idempotent hoặc có guard chống chạy lặp.
- [ ] `python3 -m py_compile` pass.
- [ ] `dpkg-buildpackage -us -uc -b` pass.
- [ ] `.deb` chứa `caramos-ota`, `caramos-ota-notifier`, `caramos-ota-update`.
- [ ] Cài local `.deb` trong VM pass.
- [ ] `caramos-ota --check` không chạy migration, không cài gói CaramOS mới, không nâng gói quá số trong danh sách của bản.
- [ ] `caramos-ota-update --dry-run` không sửa hệ thống.
- [ ] Migration metadata `release` trỏ tới version có migration tương ứng.
- [ ] Offline/migration-local manifest vẫn parse được.
- [ ] Nếu đổi schema, đã có bridge rollout.
- [ ] Không commit output build/cache ngoài ý muốn.

---

## 12. Tóm tắt

```text
caramos-ota
  = check + state + gọi updater

caramos-ota-notifier
  = UI desktop + gọi caramos-ota

caramos-ota-update
  = migration runner theo version

migration index
  = release + release notes + min_client_version

PPA
  = nơi chứa package .deb thật
```

Nói ngắn gọn: **CaramOS OTA không còn là package manifest manager; nó là hệ thống nâng version CaramOS bằng migration có thứ tự.**

---

## 13. Release hiện tại: CaramOS 1.5.2 (`caramos-ota` 1.5.2)

Người release PPA: **dungleviet**.

CaramOS 1.5.2 là bản mới nhất của dòng phát hành chính thức (Official Release) bắt đầu từ 1.3.0; các bản 1.0.x
trước đó là Open Beta. Từ 1.4.0 có hai bản: Cinnamon và Xfce (bản nhẹ cho máy 2 GB và phòng máy ở trường học).

| Thành phần | Bản phát hành |
|---|---|
| ISO | `CaramOS-1.5.2-cinnamon-amd64.iso` và `CaramOS-1.5.2-xfce-amd64.iso`: GitHub Release `v1.5.2` (`SHA256SUMS`, `SHA256SUMS-xfce`); tệp ISO trên Cloudflare R2 (`download.caramos.vietnamlinuxfamily.net`, nút tải trên landing, từ 1.5.1) và SourceForge (link dự phòng) |
| `caramos-ota` | `1.5.2-0caramos7` trên PPA `ppa:vietnamlinuxfamily/caram-os` |
| `xfce4-docklike-plugin`, `xfce4-caramos-plugin` | `0.4.2-0caramos1` và `1.1.0` trên cùng PPA (lên PPA từ 1.4.0; 1.1.0 từ 1.5.1 có thêm dải Hiện màn hình nền): đảo giữa và chỗ của Control Center trên thanh tác vụ bản Xfce |
| `fastfetch` | `2.71.0-0caramos1` trên cùng PPA (từ 1.5.1, ticket H-1203): bản backport cho noble, cấu hình mặc định có logo CaramOS; migration `20261124130000_install_fastfetch` cài nó |
| `caramos-business` | `0.3.1` trên cùng PPA (lên PPA từ 1.5.0): CaramOS Doanh nghiệp, cài từ App Center |
| `fcitx5` | `5.1.7-1build3+caramos1` trên cùng PPA (từ 1.5.1, `packages/fcitx5`): fcitx5 của Ubuntu 24.04 thêm một bản vá để khay hiện đúng bộ gõ đang dùng (chữ V của Lotus) ngay khi đăng nhập; migration `20261125090000_fcitx5_tray_shows_input_method` nâng cấp nó trên bản Cinnamon |
| `veyon` | `4.11.7+repack1-0caramos1` trên cùng PPA (`packages/veyon/4.11`): Veyon 4.11.7, bản mới nhất, dựng từ packaging của Debian trên Qt 6 với cùng năm tên gói. Bản này vá ba lỗi bảo mật nặng: tài khoản học sinh có thể chạy lệnh bằng quyền root, thu bài có thể ghi vào thư mục ẩn hay tệp có sẵn của giáo viên, WebAPI chuyển tệp bằng quyền root. Bài thu về nằm trong `~/Veyon`, mỗi lần thu một thư mục. Bản vá 1004 vẫn giữ; bản vá 1005 cho test của Veyon chạy được với Qt 6.4. Gói vẫn dùng libvncserver của Ubuntu (`-DWITH_BUNDLED_LIBVNC=OFF`). Migration `20261212120000_computer_lab_veyon_4_11_7` nâng nó trên máy Phòng máy. Trước đó: `4.11.6+repack1-0caramos1` (từ CaramOS 1.5.4.4) hết lỗi Veyon Server chạy nặng một nhân CPU sau khi mạng rớt, và lỗi Demo một màn hình chỉ hiện góc trên bên trái khi máy giáo viên đặt tỉ lệ hiển thị trên 100%; migration `20261205100000_computer_lab_veyon_4_11_6`. `4.11.5+repack1-0caramos2` (từ CaramOS 1.5.2.7). `0caramos2` thêm bản vá 1004: máy giáo viên có từ hai màn hình thì Demo mặc định chiếu màn hình chính; migration `20261130120000_computer_lab_demo_main_screen` nâng nó trên máy giáo viên và bật hỏi lại trước khi tắt máy. `0caramos1` từ `caramos-ota` 1.5.2-0caramos4; migration `20261126120000_computer_lab_veyon_4_11` nâng cấp nó trên máy Phòng máy đã cài Veyon. Trước đó (1.5.2): `4.7.5+repack1-1ubuntu5+caramos1` (`packages/veyon`, migration `20261125120100_veyon_lock_and_demo_show`). Workflow `veyon-upstream` báo mỗi khi Veyon có bản mới |
| `printer-driver-captdriver` | `0.2.1~git20260813.f2d2da8-0caramos1` trên cùng PPA (lên PPA từ 1.3.7, không đổi từ đó); Kiểm tra driver cài nó khi thấy máy in Canon CAPT mà captdriver chạy được |
| Driver CAPT của Canon | Không có trên PPA (điều khoản của Canon cấm phát tán lại): từ 1.3.9, Kiểm tra driver tải `linux-capt-drv-v271-uken.tar.gz` từ Canon về máy người dùng, sau khi người dùng đồng ý điều khoản, và kiểm tra SHA-256 (`caramos_driver_check/canon_capt.py`) |
| App Center | `caramos-app-center` 0.4.2, GitHub Release của repo `VN-Linux-Family/CaramOS-app-center` (từ 0.4.0 mở được liên kết cài `caramos-app://install/<Flathub id>` của apps.vietnamlinuxfamily.net; từ 0.4.1 làm nốt lần cài bị ngắt, `dpkg --configure -a`, trước khi cài hay gỡ; từ 0.4.2 cửa sổ chọn ứng dụng lần đầu chỉ tự mở một lần) |

Máy CaramOS cũ không cần cài lại ISO:

- Từ 1.0.2 trở lên: Trung tâm cập nhật tự báo bản 1.5.2 (Tự động cập nhật cài nó luôn), hoặc chạy `sudo caramos-ota --upgrade --yes`.
- Từ 1.0.1: cài Trung tâm cập nhật một lần bằng
  `curl -fsSL https://caramos.vietnamlinuxfamily.net/install-caramos-ota.sh | sudo bash`.

Chuỗi migration được đóng gói trong `caramos-ota` 1.5.2:

```text
1.0.1 → 1.0.2 → … → 1.0.12                         migration legacy v1_0_2 … v1_0_12, đóng băng
20260715090258_install_control_center → …
  → 20261125130300_apps_site_install_links             63 timestamp migration, chạy theo ledger; migration nào
                                                       ghi "desktops" chỉ chạy trên bản đó (cinnamon hoặc xfce)
```

Quy trình release của 1.5.2 có ở lịch sử git. Từ 1.7.0 làm theo 12 bước của
[docs/release-process.md](../docs/release-process.md). App Center vẫn được phát hành và trỏ submodule trước, vì ISO đóng
gói App Center từ submodule. Mọi gói của bản (gói lẻ có số mới, `caramos-artwork`, `caramos-desktop`, rồi caramos-ota)
lên PPA bằng một lệnh, đúng thứ tự; không còn `make source upload` từng gói:

```bash
# 1. App Center (khi có thay đổi): commit trong submodule rồi tag
make -C packages/caramos-app-center release VERSION=x
git -C packages/caramos-app-center push origin HEAD vx

# 2. CaramOS: đóng số trong nhánh của thay đổi, PR, merge
make -C packages/caramos-ota prepare-release VERSION=x.y.z

# 3. Ở thư mục gốc: PPA thử, kiểm trên VM, gắn tag, PPA chính
make upload-test N=<n>
make tag-release VERSION=x.y.z
make upload-release VERSION=x.y.z
```

Sau khi PPA publish, kiểm tra candidate:

```bash
sudo apt update
apt-cache policy caramos-ota
```

ISO build dùng `CARAMOS_VERSION` cho tên ISO. Từ 1.7.0, ISO không chạy migration nữa: nó dựng và cài các gói của CaramOS (`scripts/packages.sh`), rồi `tools/build/iso_image.py check-root` dừng bản dựng khi ảnh thiếu gói, sai phiên bản hay thiếu tệp cần có (Start Menu đã vá nằm trong gói `caramos-settings-cinnamon`).
