# CaramOS OTA

> **Package:** `caramos-ota`
>
> **Commands:** `caramos-ota`, `caramos-ota-notifier`, `caramos-ota-update`
>
> **Target OS:** CaramOS 1.x
>
> **PPA:** `ppa:vietnamlinuxfamily/caram-os`
>
> **Model:** schema 2 timestamp migrations + ledger

`caramos-ota` là hệ thống cập nhật OTA riêng của CaramOS. Nó không thay thế APT; nó dùng APT/PPA làm lớp vận chuyển package, còn thay đổi hệ thống CaramOS được điều phối bằng migration đã review.

> [!IMPORTANT]
> Model hiện tại không dùng manifest tổng kiểu latest release. Migration mới dùng timestamp ID. Manifest schema 2 không chứa `release`, `version`, `from_version`, hoặc `to_version`. Runner chạy mọi timestamp migration chưa apply theo thứ tự lexical dựa trên ledger.

---

## 1. Đọc nhanh cho contributor

1. `caramos-ota` là orchestrator: check OS/repo/state, ghi state, gọi updater.
2. `caramos-ota-notifier` là desktop UI: đọc state và gọi `pkexec caramos-ota --upgrade --yes` sau khi user xác nhận.
3. `caramos-ota-update` là migration runner: chạy timestamp migrations chưa apply theo thứ tự lexical.
4. Ledger quyết định migration nào đã chạy; product version không chọn migration mới.
5. Manifest schema 2 chỉ chứa metadata UI/log, không chứa release/version/from/to.
6. Không chọn migration mới bằng product version.
7. Legacy `v1_0_2..v1_0_12` chỉ để tương thích và coi như frozen.
8. Migration vẫn dùng APT/PPA để cài package; không tải `.deb` thủ công.
9. Lần kiểm hằng ngày (systemd timer) nâng chính caramos-ota, rồi các gói CaramOS khác từ PPA, và chuẩn bị state;
   migration thì nó không chạy (mục 2). Check xong, `caramos-ota-auto-update.service` tự cài bản cập nhật khi Tự
   động cập nhật đang bật (mặc định bật) và không có gì ngăn; migration `"unattended": "nobody-logged-in"` chờ đến
   lúc không ai đăng nhập. Phần một migration làm đổi màn hình của người đang đăng nhập có thể để tới lần đăng nhập sau
   của người đó (`caramos_ota_update/deferred.py`), để migration vẫn là `"anytime"`. Xem `caramos_ota/auto_update.py`
   và `MIGRATIONS.md`. Cùng bước đăng nhập ấy cho người được LightDM đăng nhập tự động một chùm chìa khoá không mật khẩu
   làm mặc định (`caramos_ota_update/autologin_keyring.py`), để Zalo, Lark giữ đăng nhập.
10. Local `make compile`, `make validate`, `make build` không cần `VERSION`. Chỉ `make prepare-release VERSION=x.y.z` nhận product version.

---

## 2. Kiến trúc tổng thể

```text
caramos_ota_update/migrations/
  ├── v1_0_2 ... v1_0_12        # legacy compatibility, frozen
  └── YYYYMMDDHHMMSS_slug/      # schema 2 timestamp migration
      ├── manifest.json         # metadata, no release/version/from/to
      └── migration.py          # reviewed system changes

caramos-ota --check             # caramos-ota-check.timer: mỗi ngày, và 10 tới 20 phút sau khi mở máy
  ├── verify CaramOS identity
  ├── đếm máy đang dùng, mỗi ngày một lần (caramos_ota/stats.py; tắt: /etc/caramos-ota/stats.conf STATS=no)
  ├── cùng lần đếm: đã mở việc lên CaramOS 2 chưa? Mở rồi thì xem máy này vướng gì (caramos_ota/upgrade_look.py)
  ├── sửa bộ gói CaramOS mà lần mất điện trước để dở dang (caramos_ota/unfinished.py)
  ├── verify PPA/keyring, apt-get update
  ├── tới lượt máy này chưa (caramos_ota/rollout.py)? Tới thì nâng caramos-ota rồi chạy tiếp bằng bản mới
  ├── nâng các gói khác từ PPA, không quá số trong danh sách của bản (caramos_ota/own_apps.py, ppa_packages.json)
  ├── inspect packaged migration metadata
  ├── compare timestamp IDs with ledger
  └── write /var/lib/caramos-ota/state.json

caramos-ota --auto-upgrade      # caramos-ota-auto-update.service, sau mỗi lần check thành công
  ├── tắt (/etc/caramos-ota/auto-update.conf), không có bản cập nhật, hay có lý do chờ: dừng, ghi lý do
  ├── caramos-ota --upgrade --yes --unattended
  └── ghi /var/lib/caramos-ota/auto-update.json → caramos-ota-auto-update-notify.path của từng người dùng

caramos-ota-notifier
  ├── read state.json
  ├── show GTK dialog nếu có unapplied migration
  └── pkexec caramos-ota --upgrade --yes

caramos-ota --upgrade
  └── caramos-ota-update
      ├── load ledger
      ├── sort unapplied timestamp IDs lexically
      ├── run each migration
      ├── record each successful ID in ledger
      └── update state/log
```

### Lần kiểm hằng ngày

Thứ tự trên không đổi chỗ được, vì mỗi bước lo cho bước sau:

- **Sửa trước đã.** Máy tắt ngang lúc đang cài thì có thể còn một bộ gói nửa cũ nửa mới, và apt từ chối mọi lần cài sau
  đó. caramos-ota ghép lại bộ gói bằng các file apt đã tải, nên thường không cần mạng.
- **Rồi tới chính caramos-ota.** Bản mới có thể mang bản sửa cho mọi thứ khác, kể cả cho lần kiểm này. Module nào của
  caramos-ota hỏng thì đường này vẫn phải chạy: `cli.py` không được import `rollout`, `release_packages`, `machine`,
  `unfinished` ở đầu file. Ai đã giữ nó lại (`apt-mark hold caramos-ota`) thì nó ở yên: lần kiểm báo một dòng rồi đi
  tiếp, không tính là lỗi.
- **Rồi tới các gói còn lại,** theo danh sách của bản caramos-ota vừa cài xong. Mạng đang tính tiền theo dung lượng, pin
  yếu hay ổ gần đầy (`auto_update.conditions`) thì riêng bước này đợi lần kiểm sau, log có dòng
  `CaramOS packages wait: metered (…)`. Người dùng tự bấm kiểm tra hay cập nhật thì không phải đợi.

Công tắc Tự động cập nhật chỉ quyết định việc migration có tự cài hay không. Lần kiểm vẫn chạy và vẫn nâng gói khi công
tắc này tắt.

### Phát dần

Một bản CaramOS có thể ra từng nấc: 5% số máy, rồi 25%, rồi tất cả. Tỷ lệ của mỗi bản đặt ở trang quản trị
`/quan-tri` của trang CaramOS. Mỗi máy thuộc một trong 100 nhóm (0 tới 99) và nhận bản đó khi số nhóm nhỏ hơn tỷ lệ.
Nhóm tính từ machine-id và địa chỉ card mạng nên không đổi từ ngày này sang ngày khác, và các máy nhân bản từ một ổ đĩa
vẫn rải ra nhiều nhóm. Máy tự tính, tự quyết: câu hỏi gửi đi chỉ có số của bản CaramOS, còn số nhóm không được gửi, không
vào log và không ghi ra file nào.

| Trang CaramOS trả lời | Máy làm gì |
|---|---|
| 100, hoặc bản không có dòng tỷ lệ | nhận ngay, không xét gì thêm |
| từ 1 tới 99 | nhận khi nhóm của máy nhỏ hơn số đó |
| 0 | không nhận. Trang im lặng sau đó thì vẫn không nhận |
| không trả lời, hoặc trả lời sai dạng | theo câu trả lời gần nhất về bản đó; chưa có câu nào thì chờ |

Trang im lặng mãi thì máy cũng không bị bỏ lại: 14 ngày sau lần hỏi hụt đầu tiên, máy nhận bản mới, trừ bản đã nghe là
0%. Thời gian tắt máy trước lần hỏi hụt đó không tính. Máy có bộ gói CaramOS đang hỏng mà chỉ bản mới sửa được thì khỏi
chờ lượt; riêng bản đang ở 0% thì máy này cũng phải chờ.

Cổng này hỏi hai lần: trước khi caramos-ota tự nâng, và trước khi nâng các gói đi cùng bản đang cài. Nếu lỗi nằm ở phần
chạy trên máy (chẳng hạn không tính được nhóm) thì caramos-ota vẫn tự nâng, còn các gói khác chờ; riêng bản đang ở 0% thì
caramos-ota cũng đứng lại. Ổ đĩa đầy nên không ghi lại được câu trả lời: caramos-ota vẫn theo câu trả lời vừa nhận, chưa
tới lượt thì chờ, và cập nhật ngay nếu trang không trả lời; các gói khác chờ tới khi ổ có chỗ, trừ khi bản đó đã ở 100%.
Lý do chờ lúc này không ghi lại được, nên `--status` không hiện. File trạng thái hỏng chỉ ảnh hưởng một câu hỏi: tới câu hỏi về các
gói, ngay trong lần kiểm đó, máy đã dùng file mới và xét như thường.

Địa chỉ để hỏi là `rollout.URL`, trang CaramOS. Để trống thì máy không hỏi ai và nhận mọi bản ngay, nên từ 1.7.0 test
không cho dựng gói khi địa chỉ này trống.

Phát dần chỉ giữ được đường cập nhật của caramos-ota. Ai tự chạy `apt upgrade` hay mở Trình quản lý cập nhật của Mint
thì nhận luôn bản mới nhất trên PPA.

Muốn biết vì sao một máy còn ở bản cũ: `sudo caramos-ota --status` có dòng `Next version: … waits (rollout)`, và log
trong `/var/log/caramos-ota/` có dòng `Rollout <số bản>: …` cho mỗi lần hỏi. Đủ luật, theo thứ tự xét, nằm ở đầu file
`caramos_ota/rollout.py`.

### Danh sách gói của mỗi bản

PPA chỉ giữ số mới nhất của mỗi gói, nên máy chưa tới lượt cũng nhìn thấy gói của bản sau. Vì vậy mỗi caramos-ota mang
theo `caramos_ota/ppa_packages.json`, ghi số của từng gói thuộc về bản đó:

| Khóa | Nội dung |
|---|---|
| `release` | bản CaramOS mà danh sách này được viết cho |
| `with_this_release` | các gói của `caramos-desktop`: theo số của bản, PPA dựng lại lần thứ mấy cũng nhận |
| `packages` | mọi gói khác trên PPA, mỗi gói một số |
| `may_remove` | gói cũ được phép gỡ, và gói trong danh sách mà lần nâng của nó cần gỡ gói cũ ấy |

Lần kiểm chỉ nâng gói **đã có trên máy**, tới đúng số trong danh sách là dừng. Gói PPA không có tên trong danh sách thì
để nguyên và được nhắc trong log. Gói đang hold cũng để nguyên. Mọi gói vào chung một lệnh apt, chạy thử trước. Nếu lệnh ấy
định gỡ gói, hay kéo theo gói PPA ngoài danh sách, thì từng gói được thử riêng, gói nào không ổn thì ở lại.

`make prepare-release` viết lại file này ở mỗi bản, trừ `may_remove` là phần điền tay (mục 7).

### rollout.json

Những gì máy nhớ về phát dần nằm ở `/var/lib/caramos-ota/rollout.json`:

```json
{
  "schema": 1,
  "self_update_unanswered_since": 1767776400,
  "releases": {
    "1.7.0.2": {"asked": 1767603600, "unanswered_since": 1766394000, "let_through": true},
    "1.7.0.3": {"asked": 1767776400, "percent": 5, "unanswered_since": 1767776400}
  },
  "waiting": {"release": "1.7.0.3", "reason": "rollout"}
}
```

- `percent`: câu trả lời gần nhất dùng được về bản đó. `asked`: lần hỏi gần nhất, dù có trả lời hay không.
- `unanswered_since`, `self_update_unanswered_since`: lần hỏi hụt đầu tiên, để đếm 14 ngày. caramos-ota đếm liền qua
  các bản, vì bản mới ra đều đặn dưới 14 ngày một lần thì đếm riêng từng bản sẽ không bao giờ đủ.
- `let_through`: caramos-ota của bản này đã qua vì hết 14 ngày, nên các gói của nó đi theo mà không đếm lại.
- `waiting`: bản đang chờ và lý do, cho `--status` và số liệu thống kê hằng ngày.

Đừng xóa file này trên máy người dùng: máy sẽ quên cả lệnh dừng 0% đã nghe. File không đọc được thì caramos-ota đổi tên
nó thành `rollout.json.corrupt` và bắt đầu một file mới từ câu hỏi kế tiếp.

### Thử trên máy thử

Hai biến môi trường cho máy thử vào vai bất kỳ máy nào:

| Biến | Việc |
|---|---|
| `CARAMOS_OTA_ROLLOUT_URL` | hỏi địa chỉ này thay cho trang CaramOS |
| `CARAMOS_OTA_ROLLOUT_BUCKET` | coi máy này thuộc nhóm đó, từ 0 tới 99 |

Lần kiểm còn đếm máy đang dùng, nên máy thử phải đặt cả `CARAMOS_OTA_STATS_URL`, không thì nó vào số liệu thật.
Sau lần đếm, máy hỏi thêm trang có mời lên CaramOS 2 chưa: đặt `CARAMOS_OTA_OFFER_URL` để câu hỏi đó cũng không tới trang thật.
`tests/fake_landing.py` đóng vai trang CaramOS cho cả ba địa chỉ. Ví dụ, trên một VM, bản 1.7.0~test5 đang ở 5% và máy
thuộc nhóm 4:

```bash
echo '{"mode": "ok", "rows": {"1.7.0~test5": 5}}' > rows.json
python3 -I fake_landing.py --port 8017 --rows rows.json --log reports.jsonl &
sudo env CARAMOS_OTA_ROLLOUT_URL=http://127.0.0.1:8017/api/rollout \
         CARAMOS_OTA_STATS_URL=http://127.0.0.1:8017/api/active \
         CARAMOS_OTA_OFFER_URL=http://127.0.0.1:8017/api/upgrade-offer \
         CARAMOS_OTA_ROLLOUT_BUCKET=4 caramos-ota --check
```

Không cần VM thì có `tests/test_engine_chain.py`: cả lần kiểm hằng ngày chạy thật, từ dòng lệnh tới file trạng thái, trên
một máy dựng bằng code (`tests/engine_world.py`) có apt, dpkg và đồng hồ giả. Bộ test này đi qua đủ một đợt phát: 5%, 25%,
0%, trang im lặng, máy tắt cả kỳ nghỉ, mất điện giữa chừng. Có yêu cầu nào định đi ra khỏi máy thì test báo đỏ.

---

## 3. Ba command chính

| Command | Nhiệm vụ |
|---|---|
| `caramos-ota` | CLI/orchestrator. Check update state và gọi updater khi upgrade. |
| `caramos-ota-notifier` | Desktop notifier. Không parse migration logic, không chạy APT trực tiếp. |
| `caramos-ota-update` | Root-only runner. Chạy migration chưa apply theo ledger. |

Các lệnh thường dùng:

```bash
sudo caramos-ota --status
sudo caramos-ota --check
sudo caramos-ota --dry-run
sudo caramos-ota --upgrade
sudo caramos-ota --upgrade --yes
sudo caramos-ota --repair
sudo caramos-ota --auto-update off   # hoặc on (mặc định)
sudo caramos-ota --stats off         # không đếm máy bạn trong số máy CaramOS đang dùng mỗi ngày (on: mặc định)
sudo caramos-ota --upgrade-offer on  # muốn được mời lên CaramOS 2 trong đợt đầu (off: mặc định; ask: máy này đã được mời chưa)
sudo caramos-ota --auto-upgrade
sudo caramos-ota-update --dry-run
sudo caramos-ota-update
```

---

## 4. Migration metadata

### 4.1 Layout

```text
usr/lib/python3/dist-packages/caramos_ota_update/migrations/
├── v1_0_2/ ... v1_0_12/      # legacy compatibility, frozen
└── 20260806120000_example/
    ├── manifest.json         # schema 2 metadata
    └── migration.py          # apply logic
```

### 4.2 Manifest schema 2

```json
{
  "schema": 2,
  "title": "CaramOS có bản cập nhật mới",
  "summary": "Bản cập nhật này áp dụng thay đổi hệ thống đã được review.",
  "severity": "normal",
  "release_notes_vi": [
    "Cập nhật cấu hình desktop."
  ],
  "release_notes_en": [
    "Update desktop configuration."
  ]
}
```

Quy tắc:

- Manifest schema 2 không có `release`, `version`, `from_version`, `to_version`.
- Metadata được đóng gói trong package, không tải JSON điều khiển từ mạng ở runtime.
- Manifest không chứa command, shell script inline, package install plan, hoặc URL tải `.deb`.
- Logic thật nằm trong Python/shell migration đã review.
- Không chạy shell/command lấy từ JSON metadata.
- Nếu schema breaking, phát hành bridge updater trước.

### 4.3 Legacy migrations

`v1_0_2..v1_0_12` là compatibility layer cho model cũ.

- Không dùng `vX_Y_Z` làm template cho migration mới.
- Không thêm `v1_0_13` hoặc version legacy mới.
- Không sửa legacy migration nếu không có migration-fix bắt buộc.
- Migration mới phải dùng timestamp ID và schema 2 manifest.

### 4.4 Bước chuyển máy sang gói

`20270105100000_hand_over_to_packages` cài các gói của `caramos-desktop` lên máy CaramOS 1.x; từ đó các gói lo phần cấu
hình thay cho migration. Các file:

- `caramos_ota/handover.py`: máy đã chuyển được chưa, và vì sao phải chờ;
- `caramos_ota/handover_download.py`: tải gói từ trước, lúc máy đang có mạng;
- `caramos_ota_update/handover_step.py`: cài, dọn file cũ, ghi dấu đã xong.

Máy nào được chuyển trước là theo tỷ lệ phát của bản có số nằm trong `HANDOVER_RELEASE`. Khi nào thì đổi số này: xem
`MIGRATIONS.md`.

---

## 5. Migration runner và ledger

Runner cần:

- tìm timestamp migration directories;
- sort theo lexical ID;
- bỏ qua ID đã có trong ledger;
- chạy dry-run không sửa hệ thống và không ghi ledger;
- ghi state/log trước/sau mỗi migration;
- chỉ ghi ID vào ledger sau khi migration thành công;
- dừng ngay khi fail;
- chạy tiếp từ timestamp chưa apply đầu tiên trong lần sau.

State chính:

```text
/var/lib/caramos-ota/state.json
```

Log:

```text
/var/log/caramos-ota/YYYY-MM-DD.log
```

State nên phản ánh:

```json
{
  "last_check": "2026-08-06T16:00:00+07:00",
  "available_update": {
    "detected_at": "2026-08-06T16:00:00+07:00",
    "pending_migrations": [
      "20260806120000_example"
    ]
  },
  "transaction": {
    "status": "failed",
    "current_migration": "20260806120000_example",
    "log": "/var/log/caramos-ota/2026-08-06.log"
  }
}
```

---

## 6. Build và test local

Local build/validate không cần product version:

```bash
cd packages/caramos-ota
make compile
make validate
make build
```

Inspect package:

```bash
cd packages/caramos-ota
make inspect
```

Cần có:

```text
/usr/bin/caramos-ota
/usr/bin/caramos-ota-notifier
/usr/bin/caramos-ota-update
/usr/lib/python3/dist-packages/caramos_ota/
/usr/lib/python3/dist-packages/caramos_ota_notifier/
/usr/lib/python3/dist-packages/caramos_ota_update/
/usr/lib/python3/dist-packages/caramos_ota_update/migrations/
```

VM test nhanh (setup VM một lần theo [VM_DEV_WORKFLOW.md](VM_DEV_WORKFLOW.md)):

```bash
cd packages/caramos-ota
make vm-reset        # revert VM về snapshot sạch, vài giây
make ship            # build .deb + cài vào VM + chuẩn bị state
make test            # migration E2E qua CLI
make test-notifier   # mở Trung tâm cập nhật trong desktop VM
make vm-logs         # kéo state/log/journal về dist-testkit/vm-logs/
make vm-shot         # chụp màn hình VM về dist-testkit/vm-shots/
```

Lặp nhanh khi đang sửa Python/applet, không build `.deb`:

```bash
make vm-reset sync
```

`make vm-e2e` chạy liền `vm-reset → ship → test → vm-logs`.

Kỳ vọng chung:

- Không phải CaramOS thì fail closed.
- `--check` không chạy migration và không cài gói CaramOS mới. Nó có nâng caramos-ota và các gói từ PPA CaramOS đã có trên máy.
- `--dry-run` không sửa hệ thống và không ghi ledger.
- Updater in danh sách timestamp migration sẽ chạy.
- Migration lỗi thì fail closed, không đoán target.

---

## 7. Quy trình release OTA mới

1. Tạo timestamp migration mới, ví dụ `YYYYMMDDHHMMSS_slug/`.
2. Thêm `manifest.json` schema 2, không có `release`, `version`, `from_version`, `to_version`.
3. Thêm logic migration đã review.
4. Chạy local compile/validate/build không truyền `VERSION`.
5. Test VM bằng ledger flow.
6. Maintainer chọn product version tại thời điểm release.
7. Đóng số trong nhánh của thay đổi, rồi làm tiếp 12 bước của [docs/release-process.md](../../docs/release-process.md):

```bash
make -C packages/caramos-ota prepare-release VERSION=x.y.z
make upload-test N=<n>             # ở thư mục gốc, sau khi PR đã merge: PPA thử
make tag-release VERSION=x.y.z     # gắn tag, khi chủ dự án bảo
make upload-release VERSION=x.y.z  # từ commit của tag: PPA chính
```

8. Trước khi gắn tag, kiểm trên VM bằng bản thử từ PPA thử. Sau PPA chính không kiểm lại trên VM: cùng mã nguồn đã được kiểm.

`make release` ở thư mục gốc đóng số vào cây rồi dựng ISO trên máy này, không đưa gì lên đâu. `make upload` trong thư mục này chỉ gửi riêng caramos-ota; bản phát hành dùng `make upload-release`, gửi cả bộ đúng thứ tự.

Product version chỉ xuất hiện ở release command và artifact phát hành. Không hardcode product version vào migration schema 2 hoặc local validate.

Khi phát hành còn phải nhớ:

- **Gói lẻ trên PPA đi cùng bản CaramOS kế tiếp.** Đưa fcitx5 hay Veyon mới lên PPA mà chưa có caramos-ota mới thì không
  máy nào nhận qua lần kiểm hằng ngày. Cách sửa một gói lẻ: mục 9 của [packages/README.md](../README.md).
- **`may_remove` chỉ nhận gói mà máy đang có** ở vế thứ hai: gói trong danh sách, đã cài sẵn, mà lần nâng của nó cần gỡ
  gói cũ. Ghi vào đó tên một gói phụ thuộc mới thì lần gỡ không bao giờ được phép, và lần nâng ấy chờ mãi.
- **Không bao giờ đổi tên hiển thị của PPA trên Launchpad.** Tên đó nằm trong chỉ mục mà apt đã ghi nhớ; tên khác đi
  thì `apt-get update` báo lỗi cho tới khi có người đồng ý bằng tay. caramos-ota từ 1.7.0 tự chấp nhận tên mới; máy ở
  bản cũ hơn thì kẹt lại, không nhận được cả bản sửa. Lỡ đổi rồi thì đặt lại đúng tên cũ.

---

## 8. Repair và rollback

### Repair

```bash
sudo caramos-ota --repair
```

Chạy hai lệnh dưới đây. Còn phần mềm chưa cài xong thì tải lại danh sách phần mềm rồi sửa tiếp như `--check`, kể cả
chính caramos-ota. Vẫn không xong thì in tên những gói còn lại và kết thúc với mã 5. Có chương trình khác đang cài phần
mềm thì dừng với mã 10, đợi nó xong rồi chạy lại:

```bash
dpkg --configure -a
apt-get --fix-broken install --yes
```

### Rollback

Bản chỉ gồm các gói thì `--rollback` nói là không có gì để hoàn tác (PPA không giữ bản cũ). Rollback không nên hứa quá nhiều trong v1. Migration có thể sửa config, xóa/cài package hoặc thay đổi state. Ưu tiên:

- transaction log rõ;
- repair APT/dpkg;
- chạy tiếp từ migration cuối thành công theo ledger;
- support thủ công nếu migration fail.

Nếu cần rollback thật, mỗi migration phải có `rollback(context)` riêng và được test riêng.

---

## 9. Security / safety rules

- Không chạy shell với input từ JSON metadata.
- Không dùng `shell=True` nếu không bắt buộc.
- Không tải `.deb` thủ công từ Internet.
- Không tự thêm PPA.
- Lần kiểm hằng ngày chỉ động tới những gì đã có trên máy: caramos-ota, App Center, các gói từ PPA CaramOS, bộ giao diện của CaramOS Looks, bản cập nhật Zalo đang chờ và WPS Office cài dở. Migration chỉ tự chạy qua `caramos-ota-auto-update.service`, khi Tự động cập nhật đang bật.
- Cập nhật hệ thống nền (`caramos_ota/system_update.py`, `caramos-ota-system-update.timer`, mỗi ngày một lần): khi công tắc "Tự cài bản vá hệ thống" bật (`SYSTEM_UPDATES` trong `/etc/caramos-ota/auto-update.conf`, mặc định bật), máy cắm sạc và mạng không tính dung lượng. Lượt bản vá bảo mật và lượt còn lại chạy xen kẽ, mỗi lượt tối đa 150 gói. Không bao giờ: gỡ gói (`--no-remove`), đè cấu hình (`--force-confold`), đụng caramos-ota, caramos-app-center, mọi gói từ PPA CaramOS (đã có lần kiểm hằng ngày lo), driver NVIDIA, gói đang hold. Gói Ubuntu nào chỉ nâng được khi một gói đang hold, hay một gói PPA CaramOS đang có trên máy, cũng phải đổi theo thì chờ, và log ghi tên gói nó chờ. Kernel đi cùng module NVIDIA dựng sẵn; máy dùng `nvidia-dkms` không có module cho kernel mới thì giữ kernel cũ. Driver tự dựng khác (DKMS: VirtualBox, DisplayLink, Wi-Fi Realtek...) được dựng thử cho kernel mới trước (`caramos_ota/dkms_trial.py`): không dựng được thì kernel chờ, các gói khác vẫn cài, và Trung tâm cập nhật nói đang chờ driver nào. Máy đã kẹt từ trước vì một kernel như vậy (`dpkg` dở dang, `apt` luôn báo lỗi) được gỡ kẹt trong lượt này (`caramos_ota/old_kernel.py`): kernel mới cài nốt mà không có driver đó, máy vẫn khởi động kernel đang dùng, driver không bị gỡ; khi driver chạy được với kernel mới thì máy tự chuyển sang. Ai đã tự chọn mục khởi động trong GRUB thì lựa chọn đó giữ nguyên. Bản mới của chính gói driver cũng được dựng thử với kernel đang có trên máy, không dựng được thì chờ. Chờ quá ba tháng thì mỗi người dùng được báo một lần là kernel này không còn bản vá bảo mật. Khi Kiểm tra driver cài module NVIDIA dựng sẵn mà có kernel mới đi kèm, kernel đó cũng được thử như vậy; driver khác không chạy được với nó thì driver NVIDIA được dựng cho kernel đang dùng. Driver nào Kiểm tra driver cài mà không dựng được thì được gỡ lại. Kernel cũng chờ khi `/boot` không đủ chỗ; ổ hệ thống không đủ chỗ thì lần đó không cài gì. Cài kernel xong chỉ báo cần khởi động lại, không tự khởi động lại.
- Migration phải log rõ từng action.
- Migration phải tránh duplicate config khi chạy lại.
- Package install phải đi qua APT/PPA.
- Ledger chỉ ghi sau khi migration thành công, hoặc khi máy này không cần chạy nó (`desktops`, `superseded_by_package`).

---

## 10. Contributor checklist

- [ ] Entry point `/usr/bin/*` mỏng, logic nằm trong package Python.
- [ ] Migration mới có timestamp ID lexical.
- [ ] Manifest schema 2 không có `release`, `version`, `from_version`, `to_version`.
- [ ] Manifest có `unattended`: `anytime` hoặc `nobody-logged-in` (xem `MIGRATIONS.md`).
- [ ] Manifest có `superseded_by_package`: tên gói `caramos-desktop` có cùng thay đổi, hoặc `null` (xem `MIGRATIONS.md`).
- [ ] Không thêm cơ chế chọn migration theo product version.
- [ ] Legacy `v1_0_2..v1_0_12` không bị sửa nếu không có migration-fix bắt buộc.
- [ ] Migration có dry-run hoặc context hỗ trợ dry-run.
- [ ] Migration idempotent hoặc có guard rõ.
- [ ] `make compile` pass.
- [ ] `make validate` pass.
- [ ] `make build` pass.
- [ ] `.deb` chứa đủ CLI, notifier, updater, migrations.
- [ ] Test install local trong VM pass.
- [ ] `caramos-ota --check` không chạy migration, không cài gói CaramOS mới, không nâng gói quá số trong danh sách của bản.
- [ ] `caramos-ota-update --dry-run` không sửa hệ thống.
- [ ] Migration lỗi thì fail closed, không đoán target.
- [ ] Release thật đóng số bằng `make prepare-release VERSION=x.y.z` và lên PPA chính bằng `make upload-release VERSION=x.y.z` ở thư mục gốc, từ commit của tag.

---

## 11. Tóm tắt

```text
caramos-ota
  = check + state + gọi updater

caramos-ota-notifier
  = desktop UI

caramos-ota-update
  = timestamp migration runner

schema 2 manifest
  = UI/log metadata, no release/version/from/to

ledger
  = nguồn sự thật cho migration đã apply

PPA/APT
  = nguồn package thật
```

Muốn phát hành OTA mới thì thêm timestamp migration schema 2, test local/VM không truyền version, rồi maintainer chạy `make prepare-release VERSION=x.y.z` khi đóng product release.
