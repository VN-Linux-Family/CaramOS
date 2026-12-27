# CaramOS OTA migrations

Tài liệu này mô tả model migration hiện tại cho `caramos-ota`.

## Model hiện tại

CaramOS OTA dùng **schema 2 timestamp migrations**:

- Mỗi migration mới là một thư mục có ID timestamp lexical, ví dụ `20260806120000_install_control_center/`.
- Runner lấy mọi timestamp migration chưa apply, sort theo tên thư mục, rồi chạy theo thứ tự lexical.
- Ledger lưu timestamp ID đã apply. Migration đã có trong ledger không chạy lại.
- Ledger mất (có người xóa `/var/lib/caramos-ota`): máy từ 1.6.0 trở lên thì caramos-ota lập lại, coi mọi migration ra
  cùng bản đang cài hoặc trước đó là đã chạy, vì số bản chỉ tăng khi mọi migration đã xong. Máy cũ hơn thì vẫn dừng với
  mã 6. Ledger còn đó mà đọc không được thì không bị thay.
- Timestamp migration không có product version riêng.
- Manifest schema 2 không chứa `release`, `version`, `from_version`, hoặc `to_version`.
- Legacy migrations `v1_0_2` đến `v1_0_12` được giữ để tương thích và coi như frozen.

## Layout

```text
usr/lib/python3/dist-packages/caramos_ota_update/migrations/
├── v1_0_2/ ... v1_0_12/      # legacy compatibility, frozen
├── 20260806120000_example/
│   ├── manifest.json         # schema 2 metadata, no release/version/from/to
│   └── migration.py          # logic apply đã review
└── ...
```

## Manifest schema 2

Ví dụ:

```json
{
  "schema": 2,
  "unattended": "anytime",
  "superseded_by_package": "caramos-settings-common",
  "codename": "noble",
  "severity": "normal",
  "size": "Thiết lập desktop",
  "size_en": "Desktop settings",
  "title": "Cập nhật CaramOS",
  "summary": "Áp dụng thay đổi hệ thống đã được review.",
  "title_en": "CaramOS update",
  "summary_en": "Apply reviewed system changes.",
  "release_notes_vi": [
    "Cập nhật cấu hình desktop."
  ],
  "release_notes_en": [
    "Update desktop configuration."
  ]
}
```

Quy tắc:

- Chữ hiển thị có hai bản: `title`, `summary`, `size` bằng tiếng Việt; `title_en`, `summary_en`, `size_en` bằng
  tiếng Anh cho phiên đăng nhập không phải tiếng Việt. Trung tâm cập nhật liệt kê mỗi thay đổi bằng `title` (đậm)
  và `summary`; `size` của các migration đang chờ nằm trong mục "Chi tiết" thu gọn, mỗi phần một dòng, nên `size`
  cũng phải là tiếng Việt, dạng "Tên phần (dung lượng)", ví dụ "Thanh tác vụ (dưới 1 MB)".
- `severity` là `normal`, `feature`, `important` hoặc `security`. Người dùng chỉ thấy `security`: một dòng cảnh
  báo "Bản cập nhật bảo mật" ở đầu danh sách, khi bất kỳ migration nào đang chờ có mức này. Các mức khác chỉ chọn
  `title` đại diện cho cả bản cập nhật, dùng trong lời nhắn và nhật ký gửi kèm khi nhờ hỗ trợ.

- `desktops` (`["cinnamon"]` hoặc `["xfce"]`): migration chỉ dành cho một bản. Bản kia không coi nó là bản cập
  nhật, không liệt kê nó; runner ghi nó là đã xong mà không chạy.
- `if_installed` (danh sách tên gói): migration chỉ đổi gì đó trên máy có ít nhất một gói trong danh sách, ví dụ các
  lần nâng Veyon của Phòng máy (`["libveyon-core"]`). Máy không có gói nào trong đó không coi nó là bản cập nhật, và
  Trung tâm cập nhật không liệt kê tên, ghi chú hay dung lượng của nó. Runner vẫn chạy nó cùng bản cập nhật kế tiếp,
  nên `migration.py` phải tự kiểm tra và không làm gì khi thiếu gói.
- `codename`: dòng Ubuntu mà migration viết cho, luôn là `noble`. Máy CaramOS 2.x (`resolute`) không được mời migration
  nào: gói đã mang sẵn mọi thay đổi. Sổ của máy lên từ 1.x giữ nguyên các dòng cũ (`caramos_ota/series.py`).
- `superseded_by_package` (tên một gói của `caramos-desktop`, hoặc `null`): gói nào đã làm cùng thay đổi này, để máy
  chạy bằng gói không chạy migration nữa. Migration mới phải có trường này; cách chọn nằm ở mục
  [Hệ thống dựng từ gói](#hệ-thống-dựng-từ-gói-systems-built-from-packages).
- Không thêm `release`, `version`, `from_version`, `to_version` vào manifest schema 2.
- Không thêm command, shell script inline, URL tải `.deb`, hoặc package list điều khiển runtime vào manifest.
- Manifest chỉ phục vụ UI/log/check metadata.
- Logic thay đổi hệ thống nằm trong `migration.py` hoặc module migration đã review.
- Không chạy shell từ dữ liệu JSON.

## Tự động cập nhật: trường `unattended`

Từ bản có Tự động cập nhật (migration `20261123100000_automatic_updates`), bản cập nhật tự cài sau lần kiểm tra
hằng ngày, trong lúc người dùng có thể đang làm việc, nếu Tự động cập nhật đang bật (mặc định bật; tắt trong Trung
tâm cập nhật hoặc `sudo caramos-ota --auto-update off`). Xem `caramos_ota/auto_update.py`.

Mỗi migration phải nói nó có được chạy lúc đó không, bằng trường `unattended` trong manifest:

- `"anytime"`: chạy được cả khi có người đang dùng máy. Những gì nó đổi chỉ hiện ra từ lần đăng nhập sau, hoặc
  không nhìn thấy được (phím tắt, tệp, gói mới, mẫu tài liệu). Khi `context.unattended` là `True` (bản cập nhật tự
  chạy), migration bỏ những bước làm màn hình của người đang làm việc thay đổi ngay: tải lại applet
  (`org.Cinnamon.ReloadXlet`), khởi động Fcitx, khởi động lại Nemo, panel hay xfwm4. Thay đổi đó hiện từ lần đăng
  nhập sau. Cập nhật từ Trung tâm cập nhật (`context.unattended` là `False`) vẫn làm như trước.
- `"nobody-logged-in"`: nó đổi cái người dùng đang nhìn (dựng lại panel, đổi hình nền, khởi động lại Fcitx, xóa
  hàng đợi máy in) hoặc chạy `dconf update`, thứ Cinnamon 6.6 không chịu được khi đang chạy. Bản cập nhật tự chạy có
  migration này sẽ chờ đến lúc không ai mở phiên đồ họa. Từ CaramOS 1.5.2.1, nó được cài ở lần khởi động sau, trước
  màn hình đăng nhập (`caramos-ota-boot-update.service`, `auto_update.boot_run`); trong lúc chờ, Trung tâm cập nhật
  vẫn hiện bản cập nhật. Từ 1.5.4.2 chỉ còn các migration legacy (CaramOS 1.0.2 đến 1.0.12) là loại này.

**Migration mới luôn là `"anytime"`.** Danh sách `nobody-logged-in` đã đóng ở `20261105120000_keep_lotus_settings`
(CaramOS 1.3.4): việc cập nhật lúc khởi động chỉ diễn ra một lần, với máy từ 1.3.3 trở về trước, và màn hình khởi
động hứa với người dùng như vậy (owner, 2026-11-27). Migration mới đổi cái người dùng đang nhìn thì để phần đó lại
cho lần đăng nhập sau như dưới đây. Ngoại lệ duy nhất là bước bàn giao sang gói
(`20270105100000_hand_over_to_packages`): cả bộ gói CaramOS không tự cài vào lúc có người đang dùng máy.

Từ 1.5.4.2, mười migration timestamp từng là `nobody-logged-in` (`20260715090258_install_control_center` đến
`20261105120000_keep_lotus_settings`) cũng đổi sang `"anytime"` theo cách dưới đây. Lý do: máy 1.0.x chỉ cài được
chúng lúc khởi động, và nếu lúc đó chưa có mạng trong 30 giây (Wi-Fi chỉ lưu cho người dùng, mạng chậm) thì máy kẹt
ở bản cũ mãi. Giờ chúng cài được ngay trong phiên; phần người đang đăng nhập nhìn thấy (panel, Lotus, biểu tượng
trên màn hình nền) chờ lần đăng nhập sau, còn `dconf update` chờ lần khởi động sau.

Một migration đổi thiết lập riêng của từng người (panel, biểu tượng trên màn hình nền) vẫn là `"anytime"` được nếu nó
để phần nhìn thấy lại cho lần đăng nhập sau của người đang đăng nhập (`caramos_ota_update/deferred.py`):

- Với mỗi người dùng, gọi `deferred.wait_for_login(context, MIGRATION, STEP, username, uid)`. Khi bản cập nhật tự
  chạy và người đó đang đăng nhập, hàm này ghi bước `STEP` vào `/var/lib/caramos-ota/login-actions/<uid>.json` và
  trả `True`: migration bỏ qua người đó. Còn lại (cập nhật từ Trung tâm cập nhật, người chưa đăng nhập) nó trả
  `False` và migration đổi luôn như trước.
- `LOGIN_ACTIONS = {STEP: hàm}` trong migration: ở lần đăng nhập sau, trước khi màn hình nền khởi động,
  `/etc/X11/Xsession.d/96caramos-login-actions` gọi `hàm(session)` dưới quyền người đó (`session.gsettings(...)`,
  `session.run([...])`), mỗi bước một lần. Hàm đọc lại thiết lập lúc đó, nên thay đổi người dùng làm trong lúc chờ
  vẫn được giữ. Hàng đợi chỉ chứa tên migration và tên bước, không chứa lệnh.
- `dconf update` (dựng lại `/etc/dconf/db/local`, Cinnamon 6.6 chết khi đang chạy) lúc có người đăng nhập thì gọi
  `deferred.dconf_update_at_next_start(context)`: `caramos-ota-dconf-update.service` chạy nó ở lần khởi động sau,
  trước khi ai đăng nhập được.

Ví dụ: `20261124100000_show_desktop_button`, `20261124140000_show_trash_on_desktop`.

Thiếu trường này thì coi như `"nobody-logged-in"`, và mọi migration legacy cũng vậy. Test
`tests/test_auto_update.py` bắt mọi timestamp migration ghi rõ giá trị, và giữ danh sách các migration
`nobody-logged-in`.

## Không để dpkg hỏi

Bản cập nhật chạy không có terminal (Trung tâm cập nhật, lần kiểm tra hằng ngày, Tự động cập nhật), và bước tự cập
nhật chạy bản `caramos-ota` đang cài. Một câu hỏi của dpkg làm bản cập nhật dừng, và máy không cập nhật được nữa
(ticket H-1207: tệp cấu hình `/etc/xdg/mimeapps.list` của 1.4.0 và 1.5.0, trên máy đã có sẵn tệp cùng tên).

- Migration cài, thay hay gỡ gói bằng `context.apt_install`, `context.apt_replace`, `context.apt_remove`, không gọi
  `apt-get` trực tiếp. Các hàm này chạy với `--force-confdef --force-confold` và `DEBIAN_FRONTEND=noninteractive`:
  tệp cấu hình người dùng đã sửa được giữ nguyên.
- Gói không thêm tệp cấu hình trong `/etc` mang tên mà người dùng hay chương trình khác có thể đã tạo. Thiết lập mặc
  định của hệ thống để trong `/usr/share` khi chuẩn cho phép, ví dụ `/usr/share/applications/<desktop>-mimeapps.list`.

## Gói có thể đã bị gỡ

Từ App Center 1.0, người dùng gỡ được phần lớn những gì có trên máy ở mục Đã cài. Việc này áp dụng cả với gói có sẵn từ
lúc cài máy và gói do bản cập nhật CaramOS thêm vào. Chỉ những gì App Center khóa thì không gỡ được (`protected.json`
trong `packages/caramos-app-center`). Vì vậy, migration không được coi một gói là lúc nào cũng có.

- Migration sửa tệp, cấu hình hay dịch vụ của một gói đã có từ trước thì kiểm tra gói còn cài không rồi mới làm. Xem
  ví dụ `20261120100300_external_monitor_brightness`:
  `context.run_command(["dpkg-query", "-W", "-f=${db:Status-Abbrev}", gói], allow_fail=True)`. Nếu kết quả bắt đầu
  bằng `ii` thì gói còn cài.
- Nếu gói không còn, migration làm một trong hai việc: cài lại bằng `context.apt_install`, hoặc bỏ qua bước đó. Nếu
  cài lại không được thì ghi log rồi làm tiếp, như ví dụ trên. Không bao giờ để migration lỗi vì thiếu gói, vì migration
  lỗi không được ghi vào ledger và chặn mọi migration sau nó.
- Chỉ cài lại khi bản cập nhật thật sự cần gói đó. Người dùng tự gỡ thì thường là họ không muốn giữ nó. Hộp thoại gỡ của
  App Center báo trước cho họ: "CopyQ do CaramOS thêm qua bản cập nhật. Một bản cập nhật sau có thể cài lại nó."
- Migration cài thêm gói mới bằng `context.apt_install` thì thêm tên gói vào `caramos_update_added` trong
  `usr/share/caramos-app-center/classify.json` của App Center. App Center dùng danh sách này, cùng với
  `/var/log/apt/history.log`, để xếp gói vào "Có sẵn trong CaramOS" thay vì "Bạn tự cài". Gói nằm trong danh sách này
  cũng không bị đưa vào tệp danh sách ứng dụng mà người dùng xuất ra.

## Bước chưa làm được: kết quả chờ

Từ 1.7, một timestamp migration có ba kết quả: xong, lỗi, hoặc chờ (design 4.5 trong
`docs/caramos-1.7-packages/design.md`). Chờ nghĩa là lúc này chưa làm được nhưng không có gì hỏng, ví dụ máy chưa tới
lượt nhận bản mới, gói chưa có trên PPA, ổ đĩa sắp đầy. Migration báo chờ bằng cách raise trong `run()`:

```python
from caramos_ota_update.pending import MigrationPending

raise MigrationPending("disk", "/: cần 1536 MiB, còn 512 MiB")
```

Khi nào báo chờ:

- Trước khi đổi bất cứ thứ gì, hoặc ở chỗ mà chạy lại từ đầu vẫn an toàn. Lần sau `run()` chạy lại từ đầu.
- Lỗi thật thì cứ để nó lỗi. Bước chờ không báo lỗi cho ai, nên một lỗi giấu dưới kết quả chờ sẽ không ai biết.
- `MigrationPending` là một `Exception`: đừng raise nó bên trong một khối `try ... except Exception` của migration.
- Migration legacy không được báo chờ. Mỗi bản legacy đi tiếp từ bản ngay trước nó, không bỏ qua bước nào được, nên
  runner coi đó là lỗi.

Tham số đầu là mã lý do, phải có trong `auto_update.REASONS`. Mã lạ là lỗi lập trình (`ValueError`) và migration lỗi.
Trung tâm cập nhật có sẵn câu giải thích cho từng mã, và báo cáo hằng ngày gửi mã đó.

| Mã | Khi nào |
|---|---|
| `rollout` | Bản này đang phát dần, chưa tới lượt máy này. |
| `rollout-unreachable` | Không hỏi được trang CaramOS xem đã tới lượt chưa. |
| `not-published` | Gói chưa có trên PPA. |
| `not-downloaded` | Gói chưa tải xong. |
| `ppa-disabled` | Nguồn phần mềm của CaramOS bị tắt hoặc không còn. |
| `held` | Có gói đang bị giữ ở bản cũ (`apt-mark hold`). |
| `disk` | Ổ đĩa không đủ chỗ. |
| `boot-fat` | `/boot` có định dạng FAT, dpkg không thay được file của `caramos-branding` ở đó. |
| `apt-busy`, `ota-busy` | APT, dpkg hoặc một lần chạy caramos-ota khác đang bận. |
| `overlayroot` | Ổ hệ thống đang bị đóng băng. |
| `live` | Đang chạy từ USB cài đặt. |
| `in-use` | Có người đang mở máy làm việc, nên chờ lần khởi động sau. |

Tham số thứ hai, `detail`, nói rõ hơn cho người đọc nhật ký. Nó nằm trong nhật ký và `state.json`. Với vài mã, Trung
tâm cập nhật dùng nó trong câu giải thích trên máy, ví dụ tên ổ đĩa đang thiếu chỗ. Báo cáo hằng ngày không gửi nó.
Nhật ký được gửi kèm khi người dùng nhờ giúp đỡ, nên không ghi vào đó machine-id, địa chỉ MAC hay nhóm phát dần của máy.

Sau đó:

- Migration đó không được ghi vào ledger. Các migration sau nó vẫn chạy và được ghi là xong như thường. Vì vậy
  migration viết sau một bước có thể chờ không được coi là bước đó đã chạy.
- Phiên bản CaramOS của máy chưa tăng, cho tới khi không còn bước nào chờ.
- Một bước có thể chờ nhiều tuần, mà `state.json` chỉ giữ 20 lần chạy gần nhất. Vì vậy các lần chạy liền nhau cùng chờ
  một kế hoạch chỉ giữ lại lần mới nhất, với `waiting_since` là lúc đầu tiên thấy kế hoạch đó phải chờ. Có thể bước đó
  đã chờ từ trước: lần đầu gặp nó thường còn các bước khác để chạy, nên kế hoạch lúc ấy khác, và lần chạy ấy vẫn nằm
  ngay trước trong `state.json`.
- Runner in `Waiting: <ID>: <mã>` cho từng bước chờ và thoát với mã 11 (`EXIT_PENDING`). Nếu một migration sau đó lỗi,
  hoặc hết giờ của lần cập nhật lúc khởi động, thì kết quả là lỗi hoặc hết giờ, không phải chờ.
- Tự động cập nhật ghi lần thử là `skipped` kèm mã của bước chờ đầu tiên. Nó không tính là lỗi, không có thông báo, và
  lần kiểm tra hằng ngày sau chạy lại bước đó (`apt-busy`, `ota-busy`: 15 phút sau). Riêng `disk`, `ppa-disabled`,
  `held` và `boot-fat` thì người dùng phải tự xử lý, nên Trung tâm cập nhật mở ra ở lần đăng nhập sau.
- Nếu bước đó chạy lúc khởi động thì cờ `boot-update-pending` được xóa. Cờ này đếm số lần khởi động: để lại thì lần khởi
  động nào cũng hiện màn hình cập nhật, và sau ba lần máy sẽ thôi không tự cập nhật bản đó nữa.

Bước chuyển máy sang các gói (`…_hand_over_to_packages`) có đường riêng lúc khởi động, vì các gói của nó đã được tải về
từ hôm trước. Khi chỉ còn bước này, hoặc khi nó đã bắt đầu mà bị cắt ngang, `boot_run()` chạy riêng nó, không cần mạng:
`caramos-ota --upgrade --yes --unattended --offline`, rồi `caramos-ota-update --only <ID>`. Migration không có gì để làm
trên máy này (của bản kia, hoặc của gói không được cài) thì không tính là còn lại; migration của bản kia được `--only`
ghi luôn là đã xong. Nếu bước đó đã bắt đầu thì các migration khác chỉ chạy sau khi nó xong. Không migration nào khác dùng
`--offline`.

`HANDOVER_RELEASE` trong `migration.py` của bước này là số của bản đầu tiên mang nó. Máy xét tỷ lệ phát theo số đó, kể cả
khi đang ở bản mới hơn. Bàn giao bị dừng ở 0% thì bản sửa đổi cả code lẫn `HANDOVER_RELEASE` thành số của chính nó, trong
cùng một PR. Bản sửa nóng cho việc khác không động tới số này. Test `test_the_number` báo đỏ khi số này lớn hơn số của
caramos-ota (từ 1.7.0), nên bước chỉ vào được `main` cùng lúc với `prepare-release` của bản mang nó.

Hai trường hợp riêng, hiện chỉ bước bàn giao sang gói (`caramos_ota_update/handover_step.py`) dùng:

- **Từ chối.** Máy này không làm được bước đó và chưa có gì bị đổi: raise `MigrationRefused` cùng lý do. Các migration
  sau vẫn chạy và được ghi vào ledger như sau một bước chờ, nhưng lần cập nhật kết thúc là lỗi, kèm lý do đó. Khi đã
  đổi thứ gì rồi thì để lỗi bình thường, runner dừng ngay ở đó.
- **Chờ khi đã làm dở.** Đặt `ends_plan = True` trên `MigrationPending` thì không migration nào sau bước đó chạy, cho
  tới khi nó xong.

Dấu báo CaramOS Looks chép lại các applet của hệ thống (`look-sources-changed`) chỉ được đặt khi có ít nhất một
migration chạy xong. Một lần chạy mà bước nào cũng chờ hoặc bị từ chối thì không đặt, vì việc chép lại làm lần đăng nhập
sau chậm tới 30 giây.

## Ghi tệp trong thư mục nhà

Bước nào chạy bằng root mà ghi tệp trong thư mục nhà của người dùng thì ghi qua `caramos_ota_update.home_files`
(`file_in`, `write`): tệp và thư mục mới thuộc về đúng người đó. Trong nhà có một thư mục là liên kết dẫn ra ngoài thì
`home_files` báo `NotUsable`: ghi lý do vào log, bỏ qua nhà đó và làm tiếp những nhà khác.

## Kiểu người dùng chọn trong CaramOS Looks

Từ CaramOS 1.6.0, người dùng chọn được kiểu macOS, Windows, Unity trong CaramOS Looks (`caramos-customize`), trên cả
Cinnamon lẫn Xfce. Mỗi kiểu tự sắp thanh tác vụ, theme, icon và con trỏ của riêng người đó. Bản cập nhật không được
đổi những thứ này sau lưng họ.

- Migration đổi bố cục thanh (Cinnamon: `enabled-applets`, `panels-height`, `panel-zone-icon-sizes`...; Xfce: kênh
  `xfce4-panel`), theme, icon hay con trỏ (Xfce: `/Net/ThemeName`, `/Net/IconThemeName`, `/Gtk/CursorThemeName`,
  `/general/theme` của xfwm4) của từng người thì bỏ qua người đã chọn kiểu khác CaramOS, trên mọi desktop. Dùng
  `caramos_ota_update.look`:
  - trong vòng lặp qua người dùng, trước `deferred.wait_for_login`:
    `if look.keeps_custom_look(context, username, home): continue`;
  - bước chờ lần đăng nhập sau thì bọc lại: `LOGIN_ACTIONS = {LOGIN_STEP: look.unless_custom_look(step_at_login)}`.
- `look.user_has_custom_look(home)` đọc `~/.config/caramos/look/active.json`. Chưa mở CaramOS Looks hay đã chọn lại
  "CaramOS" thì là `False`, migration làm như cũ.
- Thay đổi chung của cả máy (tệp hệ thống, dconf mặc định cho tài khoản mới) vẫn làm. Kiểu của người dùng nằm trong
  thiết lập riêng của họ nên không bị ảnh hưởng.
- Các migration có bước chờ đăng nhập đụng thanh tác vụ đã được thêm kiểm tra này: `20260715090258`, `20260803120000`,
  `20261012180000`, `20261018120000`, `20261124100000` (cả Cinnamon lẫn Xfce), `20261205100100`. Máy cũ cập nhật lúc người
  dùng đang làm việc, rồi họ chọn một kiểu ngay trong phiên đó: bước chờ không xếp lại thanh của kiểu ở lần đăng nhập
  sau. Bước đó được tính là đã chạy, nên không quay lại nếu sau này họ chọn lại "CaramOS"; CaramOS Looks trả lại thanh họ
  có trước khi chọn kiểu.
- `tests/test_custom_look_guard.py` kiểm luật này cho mọi migration mới đụng các khóa trên.

## Ledger

Runner dùng ledger để biết timestamp migration nào đã chạy thành công.

Quy tắc:

- Migration chỉ được ghi vào ledger sau khi chạy thành công, hoặc khi máy này không cần chạy nó (`desktops`,
  `superseded_by_package`).
- Nếu migration fail hoặc báo chờ, ID không được ghi vào ledger.
- Lần chạy sau chạy mọi timestamp chưa có trong ledger, kể cả bước đã báo chờ nằm trước những bước đã xong.
- Thứ tự chạy là lexical theo ID timestamp, không theo product version.
- Timestamp ID và ledger là đủ để xác định migration chưa apply.

## Legacy compatibility

Các migration legacy `v1_0_2` đến `v1_0_12` tồn tại để hỗ trợ máy đã phát hành trước model timestamp.

Quy tắc:

- Không đổi manifest/code legacy nếu không có migration-fix bắt buộc.
- Không thêm version legacy mới kiểu `v1_0_13`.
- Migration mới phải dùng timestamp ID và schema 2 manifest.
- Tài liệu hoặc test có thể nhắc legacy `v1_0_2..v1_0_12`, nhưng không dùng chúng làm template cho migration mới.

## Hệ thống dựng từ gói (Systems built from packages)

Từ 1.7, máy có thể được dựng thẳng từ các gói `caramos-desktop` (design 4.1.2 trong
`docs/caramos-1.7-packages/design.md`). Máy như vậy lúc đầu không có ledger, cũng không có `/etc/caramos-release`,
mà caramos-ota không chạy khi thiếu một trong hai. Những gì các migration 1.x làm thì các gói đã làm sẵn, nên không
được chạy lại chúng.

Postinst của `caramos-settings-common` gọi:

```bash
"$DPKG_ROOT/usr/lib/caramos-ota/caramos-package-helper" seed --root "${DPKG_ROOT:-/}" --by caramos-settings-common
```

Lệnh này (`caramos_ota_update/seed.py`):

- Chỉ làm khi chưa có ledger và chưa có `/etc/caramos-release`. Máy 1.0.x có `/etc/caramos-release` mà không có
  ledger: để `bootstrap_ledger` của caramos-ota lo như trước, vì seed ở đó sẽ ghi là đã chạy những migration chưa hề
  chạy. Máy đã có ledger (nâng cấp từ 1.6) thì giữ nguyên ledger, không ghi gì.
- Ghi ledger trước: mọi timestamp migration có `"source": "superseded-by-package"`, không có migration legacy, kèm
  bản ghi `"seeded": {"at": ..., "by": <gói>, "version": <PRODUCT_VERSION>}`. Bước bàn giao (design 4.5) đọc bản ghi
  này (`is_seeded`) để biết máy được dựng từ gói.
- Rồi mới ghi `/etc/caramos-release` (ghi file tạm rồi đổi tên, quyền 0644). `save_ledger` fsync file ledger và thư
  mục của nó trước, nên dù mất điện thì ledger cũng đã nằm trên đĩa trước file release. Nếu bị ngắt giữa hai lần ghi,
  chạy lại postinst (`dpkg --configure -a`) sẽ thấy ledger đã seed mà thiếu file release, và ghi nốt file đó.
- Từ chối (thoát 1, báo lỗi) khi ledger hay file release là symlink, khi một symlink dẫn thư mục của chúng ra ngoài
  `--root`, hoặc khi `--root` rỗng hay không phải đường dẫn tuyệt đối.
- Không ghi gì khác: không log dưới `/var/log/caramos-ota`, không `__pycache__` (`python3 -IB`), không gọi apt. Kết
  quả in ra terminal của lần chạy dpkg (dưới apt thì vào `/var/log/apt/term.log`).

Migration ra sau lúc seed thì có chạy hay không là do trường `superseded_by_package` trong manifest của nó (design
4.5). Máy chạy bằng gói gồm máy có ledger đã seed và máy 1.x đã bàn giao xong (`seed.runs_on_packages`):

- Tên gói, ví dụ `"caramos-settings-cinnamon"`: gói đó có cùng thay đổi. Máy chạy bằng gói không chạy migration này.
  Runner ghi nó vào ledger với `"source": "superseded-by-package"`, kể cả khi đã hết giờ của lần cập nhật lúc khởi
  động, và ghi nhật ký `Skipping migration <ID>: <gói> does it`. Ở đó nó không phải là bản cập nhật: Trung tâm cập nhật
  không liệt kê nó, Tự động cập nhật không chờ mọi người đăng xuất vì nó. Migration và thay đổi trong gói đi cùng một
  PR. Bước bàn giao cũng ghi tên gói, `caramos-settings-common`: máy đã chạy bằng gói thì không còn gì để chuyển, nên
  Trung tâm cập nhật không mời nữa.
- `null`: máy nào cũng phải chạy, vì không gói nào làm thay được, ví dụ một lần sửa lỗi trong dữ liệu mà gói không đụng
  tới. Nó chạy trên mọi máy đang có vào lúc nó ra. Máy cài mới hay chuyển đổi sau đó thì seed ghi nó là đã xong,
  như mọi migration khác: hệ thống mới không có gì phải sửa.

Máy 1.x chưa bàn giao chạy cả hai loại như trước, kể cả khi bước bàn giao đang chờ. Runner xét lại trước từng
migration, nên khi bàn giao vừa xong thì những migration có tên gói đứng sau nó, trong cùng lần cập nhật, cũng được bỏ
qua.

Chỉ những migration có sẵn trong 1.7.0 mới được thiếu trường này, vì seed của 1.7.0 đã có chúng. Migration nào thêm vào
sau cũng phải có trường, kể cả khi ID của nó cũ, tức là viết trước 1.7.0 mà sau đó mới merge: không seed nào của 1.7.0
có nó, nên nếu thiếu trường thì máy dựng từ gói cũng chạy nó. `tests/test_superseded.py` kiểm bằng hai mốc:

- `SEEDED_UP_TO`: migration nào mới hơn mốc này mà thiếu trường thì test nêu tên nó.
- `WITHOUT_THE_FIELD`: số migration không có trường. Thêm một migration mang ID cũ mà quên trường thì số này lệch.

Test báo lỗi thì thêm trường vào manifest. Riêng PR merge `main` trước khi phát hành 1.7.0 thì nâng cả hai mốc theo các
migration mới của `main`. Từ 1.7.0 trở đi, không đổi hai mốc này nữa.

## Build và validate

Local build/validate không cần product version:

```bash
cd packages/caramos-ota
make compile
make validate
make build
```

Release mới là lúc duy nhất cung cấp product version:

```bash
cd packages/caramos-ota
make prepare-release VERSION=x.y.z
```

Không hardcode target release vào manifest, docs test local, hoặc script validate.

## Checklist migration mới

- [ ] Thư mục migration dùng timestamp ID lexical.
- [ ] `manifest.json` dùng `schema: 2`.
- [ ] Manifest không có `release`, `version`, `from_version`, `to_version`.
- [ ] Manifest có `unattended`; với `"anytime"`, mọi bước làm thay đổi màn hình đang mở đều bỏ qua khi
      `context.unattended` là `True`.
- [ ] Manifest có `superseded_by_package`: tên gói `caramos-desktop` có cùng thay đổi, thêm trong cùng PR, hoặc `null`
      khi máy nào cũng phải chạy migration này.
- [ ] Không thêm cơ chế chọn migration theo product version.
- [ ] Migration idempotent hoặc có guard rõ.
- [ ] Migration timestamp mới có một dòng trong `RELEASED_STEPS` (`caramos_ota_update/ledger.py`): bản CaramOS mang nó
      và 14 số đầu của ID. Máy lỡ xóa `/var/lib/caramos-ota` thì caramos-ota dựa vào đó để lập lại ledger.
- [ ] Migration chỉ báo chờ (`MigrationPending`) khi chưa đổi gì hoặc chạy lại vẫn an toàn, và không báo chờ cho lỗi thật.
- [ ] Mọi gói migration đụng tới đều có thể đã bị gỡ. Migration kiểm tra trước, rồi cài lại hoặc bỏ qua, và không lỗi.
- [ ] Gói mới mà migration cài thêm có tên trong `caramos_update_added` của App Center.
- [ ] Migration đổi bố cục thanh, theme, icon hay con trỏ của từng người thì bỏ qua người đã chọn kiểu trong CaramOS Looks
      (`look.keeps_custom_look`, `look.unless_custom_look`).
- [ ] ID mới có trong `tests/test_migration_registry.py` và `tests/test_migration_runner.py` (danh sách và số đếm);
      migration chỉ cho một bản thì có thêm trong `XFCE_ONLY` hay `CINNAMON_ONLY` của `tests/test_migration_desktops.py`.
- [ ] Mục 3 của `docs/caramos-1.7-packages/research/inventory.md` có một dòng cho migration, và số trong tiêu đề của mục
      tăng thêm một. Kiểm ở gốc repo: `PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages python3 -B -m unittest
      discover -s tools/qa/tests -t tools/qa -p test_inventory_migrations.py`.
- [ ] `dry-run` không sửa hệ thống.
- [ ] `make compile` pass.
- [ ] `make validate` pass.
- [ ] `make build` pass.
- [ ] VM test chạy qua ledger, không phụ thuộc hardcoded target.
