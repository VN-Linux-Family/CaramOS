# Kết quả QA giai đoạn 2 (GĐ2)

Ghi lại các lần chạy test của GĐ2 theo [qa.md](../qa.md). GĐ2 chia làm 5 phần, từ 2a tới 2e ([plan-phase-2.md](../plan-phase-2.md)). Mỗi phần có một mục ở đây. Biên bản ký xong GĐ2 nằm ở mục 2e.

## 2a: bản thử caramos-ota đầu tiên lên PPA thử, kiểm trên VM

Ngày 21/12/2026. Giờ ghi theo UTC. Lần chạy tay đầu tiên của `rebuild-alerts` là lúc 23:57 UTC cùng ngày, tức 06:57 sáng 22/12 giờ VN. Làm theo [plan-phase-2a.md](../plan-phase-2a.md), Task 12.

Đầu nhánh lúc viết: `caramos-1.7-packages` ở `726a09e2` (merge #302). Task 1 tới Task 11 đều đã merge, mỗi task một PR, và mọi check đều xanh trước khi merge.

### Bản thử số 3 trên Launchpad

- **N = 3.** Đây là số nhỏ nhất mà chưa gói `caramos-desktop` nào trên PPA chính dùng. GĐ1 đã dùng `~test1` và `~test2`. caramos-ota dùng cùng số.
- **Dựng từ `ef58b49f`** (merge #301). Sau commit này nhánh chỉ có thêm #302, và #302 không sửa gì trong `packages/` hay `scripts/`. Vì vậy gói trên PPA giống hệt gói dựng từ đầu nhánh.
- **Lệnh:** `make -C packages/caramos-desktop upload-test N=3` tải lên PPA chính. `make -C packages/caramos-ota upload-test N=3` tải lên PPA thử.

| PPA | Gói | Số | Published (UTC) |
|---|---|---|---|
| PPA chính, [`caram-os`](https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/caram-os/+packages) | gói nguồn `caramos-desktop` và 6 gói nhị phân: `caramos-desktop-cinnamon`, `caramos-desktop-xfce`, `caramos-settings-common`, `caramos-settings-cinnamon`, `caramos-settings-xfce`, `caramos-branding` | `1.7.0~test3-0caramos1` | 17:12:02 |
| PPA thử, [`caram-os-test`](https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/caram-os-test/+packages) | `caramos-ota` | `1.7.0~test3-0caramos1` | 17:13:04 |

- caramos-ota trên PPA chính vẫn là `1.5.4.12-0caramos1`, bản đã phát hành (Published 15/12, 21:27 UTC). Không có số `~test` nào của caramos-ota lên PPA chính.
- Tôi đọc lại bằng `getPublishedSources` của Launchpad lúc 00:00 UTC ngày 22/12. Cả ba vẫn như bảng trên. `~test1` và `~test2` của `caramos-desktop` nay là Superseded.
- Lúc 16:42 chưa có gì của test3. Khoảng 17:02 các gói nhị phân đang Pending. Tới 17:12–17:13 thì Published, lúc VM thứ hai còn đang dựng. Nên bước kiểm trên VM không phải chờ Launchpad.

### Hai VM thử: `caram2a` và `caramxfce2a`

Trước khi tạo VM, máy chủ còn 87 GB trống. Tạo xong hai VM và snapshot thì còn 73 GB. RAM trống khoảng 10 GB, đủ chạy từng VM một, nên phần Xfce không phải để lại cho 2e.

| | `caram2a` (Cinnamon) | `caramxfce2a` (Xfce) |
|---|---|---|
| ISO | `CaramOS-1.5.4-cinnamon-amd64.iso` chính thức | `CaramOS-1.5.4-xfce-amd64.iso` chính thức |
| RAM, vCPU | 4096 MB, 4 | 2048 MB, 2 |
| Đĩa | qcow2 40 GB, khởi động BIOS | như bên trái |
| Preseed | `tools/vm-install-preseed.cfg` (tiếng Việt), thêm một dòng (xem dưới) | bản preseed Xfce tiếng Anh, thêm cùng dòng |
| Từ lúc tạo tới snapshot | khoảng 34 phút, trong đó cài mất 975 giây | khoảng 28 phút, trong đó cài mất 892 giây |
| Snapshot | `first-login`, chỉ một snapshot | `first-login`, chỉ một snapshot |

**Cách dựng.** Cài từ ISO bằng luồng `vm154.sh` và `vm154x.sh`. Mỗi VM có khóa riêng trong lúc dùng. Cài xong, máy ở 1.5.4 với caramos-ota `1.5.4-0caramos1` từ ISO. Sau đó tôi chạy `caramos-ota --upgrade --yes` thật để lên caramos-ota 1.5.4.12 từ PPA chính. Lệnh thoát 0, mất 49 giây trên Cinnamon và 47 giây trên Xfce.

**Đếm máy tắt ngay từ lúc cài xong.** Máy 1.5.4 vừa cài chạy lần kiểm đầu 10–20 phút sau lần khởi động đầu tiên, mà bước chuẩn bị VM lâu hơn thế.
- Vì vậy dòng thêm vào preseed (`ubiquity/success_command`) ghi `STATS=no` vào `/etc/caramos-ota/stats.conf`. Nó cũng mask bốn unit: `caramos-ota-check.timer`, `caramos-ota-check.service`, `caramos-ota-system-update.timer` và `caramos-ota-auto-update.service`.
- Trước khi nâng caramos-ota, cả bốn unit đều `masked`, journal không có lần kiểm nào, và không có `stats.json`.
- Nâng xong thì bỏ mask. Postinst của caramos-ota không bật được `caramos-ota-system-update.timer` khi unit còn bị mask, nên tôi bật tay, đúng như postinst làm.
- Phiên live không bị đếm, vì `stats.py` bỏ qua USB live.

**Snapshot `first-login`** của cả hai VM có:
- caramos-ota `1.5.4.12-0caramos1` từ PPA chính, và `/etc/caramos-release` ghi `VERSION="1.5.4.12"`;
- `STATS=no`. `caramos-ota --stats off` trả lời "The daily count of this computer is off.". Không có `/var/lib/caramos-ota/stats.json`, tức máy chưa bao giờ được đếm;
- `dpkg --audit` trống, `/etc/os-release` trỏ tới `../usr/lib/os-release`;
- các timer OTA vẫn bật như postinst để lại. Trong lần khởi động đang lưu ở snapshot thì chúng đã dừng. Khởi động lại thật thì chúng chạy lại.

Hai VM được giữ cho 2b–2e, xóa khi ký xong 2e. Khi xóa, dùng `virsh undefine <vm> --snapshots-metadata --storage vda`, không dùng `--remove-all-storage`.

### Kiểm trên VM

Script `vm-check.sh <cinnamon|xfce>` chạy trong VM. Lần chạy nào cũng bắt đầu từ snapshot `first-login`. Script, log và các file dựng VM nằm ở `~/caramos-dev/qa-2a/` trên máy dev, không vào repo.

Script làm theo thứ tự:
1. dừng timer kiểm và timer cập nhật nền, mask các service kiểm, tự cập nhật và cập nhật nền, chỉ trong lần khởi động này;
2. ghi sha256 của sổ `/var/lib/caramos-ota/migrations.json` và của `/etc/caramos-release`, và `readlink /etc/os-release`;
3. thêm PPA thử (`add-apt-repository -y ppa:vietnamlinuxfamily/caram-os-test`), chạy `apt-get update`, rồi `apt-get install -y caramos-desktop-<bản>`;
4. so từng mong đợi của Step 6, mỗi mong đợi in một dòng `PASS` hay `FAIL`;
5. chạy một lần ghi phiên bản: `/usr/lib/caramos-ota/caramos-package-helper identity`;
6. gỡ bốn gói (`apt-get remove -y caramos-desktop-<bản> caramos-settings-common caramos-settings-<bản> caramos-branding`), rồi chạy lại `caramos-ota --check`.

Chạy xong lần nào thì đưa VM về `first-login` lần đó. Log không in mật khẩu, machine-id, khóa hay dấu vân tay SSH. Tôi đã grep lại các log được giữ để chắc chắn.

**Lần chạy đầu trên `caram2a` lỗi. Lỗi do script, không do gói.**
- Lần đầu (17:46:35), script truyền `-o Dpkg::Use-Pty=0` cho apt. Không có pty thì apt không ghi output của maintainer script vào `/var/log/apt/term.log`. Phần mới của file chỉ có hai dòng "Log started" và "Log ended".
- Vì vậy mong đợi về dòng seed báo `FAIL: term.log of this install has the seed line -- no such line in the new part of /var/log/apt/term.log`. Thật ra output của `apt-get install` vẫn có dòng `seed: ledger exists, nothing to do` từ postinst của `caramos-settings-common`.
- Mọi mong đợi khác của lần đầu đều PASS.
- Tôi bỏ tùy chọn đó, để apt dùng Use-Pty mặc định. Rồi đưa VM về `first-login` và chạy lại: qua hết. Log lần đầu được giữ ở `caram2a-check-run1-usepty0.log`.

#### `caram2a` (Cinnamon), lần chạy thứ hai, 17:48:42, 82 giây

| Mong đợi | Kết quả | Bằng chứng |
|---|---|---|
| Đếm máy tắt trước mọi lần kiểm | PASS | `STATS=no` |
| `apt-get install -y caramos-desktop-cinnamon` thành công | PASS | thoát 0; `1 upgraded, 4 newly installed, 0 to remove` |
| caramos-ota `1.7.0~test3-0caramos1` từ PPA thử | PASS | `*** 1.7.0~test3-0caramos1 500` từ `caram-os-test`. Bản `1.5.4.12-0caramos1` của PPA chính không được chọn |
| `caramos-desktop-cinnamon` `1.7.0~test3-0caramos1` từ PPA chính | PASS | nguồn duy nhất là `caram-os` |
| `caramos-settings-common`, cùng số, từ PPA chính | PASS | như trên |
| `caramos-settings-cinnamon`, cùng số, từ PPA chính | PASS | như trên |
| `caramos-branding`, cùng số, từ PPA chính | PASS | như trên |
| `term.log` của lần cài có dòng seed | PASS | `seed: ledger exists, nothing to do` |
| sha256 của sổ migration không đổi | PASS | `d674daf8…705406` trước và sau; vẫn vậy tới cuối lần chạy |
| `/etc/os-release` vẫn là symlink | PASS | `../usr/lib/os-release` |
| `dpkg --audit` trống | PASS | không in gì |
| `caramos-ota --check` thoát 0, đếm máy đã tắt | PASS | thoát 0 |
| Lần ghi phiên bản báo `identity: direct` | PASS | `identity: direct, 0 files written` |
| `/etc/os-release` vẫn là symlink sau lần ghi | PASS | `../usr/lib/os-release` |
| Gỡ bốn gói thành công | PASS | thoát 0; caramos-ota vẫn ở `1.7.0~test3-0caramos1` |
| `caramos-ota --check` thoát 0 sau khi gỡ | PASS | thoát 0 |

Script kết luận: `RESULT cinnamon: PASS (all expectations)`.

#### `caramxfce2a` (Xfce), 17:51:01, 79 giây

| Mong đợi | Kết quả | Bằng chứng |
|---|---|---|
| Đếm máy tắt trước mọi lần kiểm | PASS | `STATS=no` |
| `apt-get install -y caramos-desktop-xfce` thành công | PASS | thoát 0; `1 upgraded, 4 newly installed, 0 to remove` |
| caramos-ota `1.7.0~test3-0caramos1` từ PPA thử | PASS | `*** 1.7.0~test3-0caramos1 500` từ `caram-os-test`. Bản `1.5.4.12-0caramos1` của PPA chính không được chọn |
| `caramos-desktop-xfce` `1.7.0~test3-0caramos1` từ PPA chính | PASS | nguồn duy nhất là `caram-os` |
| `caramos-settings-common`, cùng số, từ PPA chính | PASS | như trên |
| `caramos-settings-xfce`, cùng số, từ PPA chính | PASS | như trên |
| `caramos-branding`, cùng số, từ PPA chính | PASS | như trên |
| `term.log` của lần cài có dòng seed | PASS | `seed: ledger exists, nothing to do` |
| sha256 của sổ migration không đổi | PASS | `d9233a80…1457c4` trước và sau; vẫn vậy tới cuối lần chạy |
| `/etc/os-release` vẫn là symlink | PASS | `../usr/lib/os-release` |
| `dpkg --audit` trống | PASS | không in gì |
| `caramos-ota --check` thoát 0, đếm máy đã tắt | PASS | thoát 0 |
| Lần ghi phiên bản báo `identity: direct` | PASS | `identity: direct, 0 files written` |
| `/etc/os-release` vẫn là symlink sau lần ghi | PASS | `../usr/lib/os-release` |
| Gỡ bốn gói thành công | PASS | thoát 0; caramos-ota vẫn ở `1.7.0~test3-0caramos1` |
| `caramos-ota --check` thoát 0 sau khi gỡ | PASS | thoát 0 |

Script kết luận: `RESULT xfce: PASS (all expectations)`.

Trên cả hai VM, `/etc/caramos-release` giữ nguyên từng byte qua lần cài và lần ghi phiên bản (sha256 `d872c8b0…042d6e`, `VERSION="1.5.4.12"`).

**Phần VM này phủ gì:**
- **TC-PKG-08, phần của 2a:** VM đọc PPA chính và thêm PPA thử làm nguồn thứ hai. Gói cài được. apt tự lấy caramos-ota của PPA thử để đạt mức sàn `caramos-ota (>= 1.7.0~)`. Đây cũng là mức sàn của PKG-06, lần này qua apt thật.
- **TC-MS-13 trên máy thật:** máy 1.5.4.12 đã có sổ, nên bước seed không ghi gì. Sổ và `/etc/caramos-release` giữ nguyên từng byte.
- **TC-PKG-10, phần VM:** gỡ bốn gói xong, caramos-ota vẫn còn và `caramos-ota --check` vẫn chạy.
- **Luật ghi tên hệ điều hành của OTA-11, phần VM:** máy chưa có chuyển hướng thì chạy chế độ `direct`, và symlink giữ nguyên. Lần ghi không ghi file nào, vì máy đã ở 1.5.4.12, đúng số mà caramos-ota ghi (xem phát hiện 3). Nên lần này chưa thấy một lần ghi thật đổi nội dung file. Phần đó thuộc OTA-11, ở 4a.

### CI của Task 1–11

Mỗi PR dưới đây chạy `pr-checks.yml` trên commit đầu của PR. Task 9 và Task 10 chạy thêm `desktop-piuparts.yml`. Tôi đọc link bằng `gh api repos/VN-Linux-Family/CaramOS/commits/<sha>/check-runs` và `gh api repos/VN-Linux-Family/CaramOS/pulls/<n>`. PR #285 tới #302 vào `caramos-1.7-packages`; #303 vào `main`.

| Task | PR | Commit đầu PR | Merge | Lần chạy | Check xanh |
|---|---|---|---|---|---|
| 1. Harness và lint sẵn cho maintainer script thật | #285 | `118deab4` | `cf45bdc8` | [50764646473](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50764646473) | 11/11 |
| 2. Mọi bản dựng từ nhánh là bản thử | #287 | `35b5d5ff` | `622fe5b9` | [50775143896](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50775143896) | 11/11 |
| 3. caramos-ota tạo sổ migration trên máy dựng từ gói | #289 | `9ac10288` | `d9c5462a` | [50782882053](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50782882053) | 11/11 |
| 4. Bộ ghi tên hệ điều hành hai chế độ | #291 | `29deb1fb` | `dff76379` | [50788892772](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50788892772) | 11/11 |
| 5. Đường OTA nâng mọi gói của PPA CaramOS | #292 | `c5d19e0b` | `15fe74ca` | [50794836776](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50794836776) | 11/11 |
| 6. `caramos-settings-common` tạo sổ qua caramos-ota; mức sàn | #294 | `c2b06ac1` | `35351b2b` | [50801449055](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50801449055) | 11/11 |
| 7. Luật gói trong CI | #295 | `c40d8c6f` | `6457b2dd` | [50806279270](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50806279270) | 11/11 |
| 8. Khóa kho Mint, kiểm chữ ký `Release` | #296 | `5bc93f43` | `08238e49` | [50813070366](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50813070366) | 11/11 |
| 9. Kho gói cục bộ, piuparts, kiểm phụ thuộc | #300 | `4370dbad` | `e7fd9af8` | [50838358772](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50838358772), piuparts [50838358997](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50838358997) | 12/12 |
| 10. `RELEASE_HISTORY` sinh từ changelog | #301 | `ec0d1754` | `ef58b49f` | [50845381541](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50845381541), piuparts [50845381473](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50845381473) | 12/12 |
| 11. Báo gói dựng lại có bản mới | #302 | `c7a8e493` | `726a09e2` | [50849701491](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50849701491) | 11/11 |
| 11. Lịch chạy hằng ngày trên `main` | #303 | `6a80c50e` | `1b5565e3` | [50852505361](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50852505361) | 8/8 |

Từng test case, PR chứng minh nó, và dòng thấy trong log CI. Tên job là tên trong [pr-checks.yml](../../../.github/workflows/pr-checks.yml): `ota` là "caramos-ota tests + .deb (as root, like the ISO build)", `desktop-scripts` là "caramos-desktop packages in a fake root, without root", `qa-tools` là "tools/qa tests".

| Test | PR | Test hay job | Thấy trong log |
|---|---|---|---|
| TC-MS-12 | #294 (helper từ #289) | `test_ms12_seed_on_empty_system`, job `desktop-scripts`. caramos-ota bản thử được giải nén vào gốc giả, nên helper seed chạy thật ở đó | `... ok`; 80 test, qua hết, 1 bỏ qua (`test_above_caramos_ota_1_6`, PKG-04, đã biết từ GĐ1). Phần `caramos-ota --check` trên máy vừa cài là ISO-08 ở 2e |
| TC-MS-13 | #289, #294 | #289: `test_seed_skips_existing_ledger`, `test_seed_skips_existing_release_file`, `test_seed_skips_existing_ledger_with_release_file`, `test_cut_after_ledger_resumes`, job `ota`. #294: `test_ms13_existing_ledger_unchanged`, sổ giống máy 1.5.4, trong gốc giả | cả năm `... ok`. Job `ota` của #289: 2770 test, `OK (skipped=49)`. Không test nào của 2a bị bỏ qua: 49 test bỏ qua là test giao diện thiếu GTK, Pillow, ffmpeg hay test không chạy bằng root |
| TC-MS-14 | #295 | `test_no_package_script_calls_apt` và 5 test ngược: bắt `apt-get`, bắt `apt` và `apt-mark`, bắt đường dẫn tuyệt đối, bắt trong file `triggers`, và không báo nhầm thư mục `apt` hay chữ khác. Job `desktop-scripts` | `... ok`; 125 test, qua hết, 1 bỏ qua (như trên) |
| TC-MS-17 | #300 (chạy lại ở #301) | `desktop-piuparts.yml`: piuparts install/purge trên nền noble của từng bản, có kho gói cục bộ chứa caramos-ota `~test0` | `INFO: PASS: All tests.` cho cả Cinnamon và Xfce. Sau purge, `post_purge_caramos_diversions` in `dpkg-divert --list` và không có mục nào của CaramOS. Job mất 10 phút (dựng nền 3,5 phút khi không có cache, mỗi bản khoảng 1 phút) |
| TC-PKG-06, phần tĩnh | #294 (số `~test0` từ #287) | `test_pkg06_floor`, job `desktop-scripts`: bốn gói có `caramos-ota (>= 1.7.0~)`; `1.7.0~test1` và `1.7.0~test0` đạt sàn, `1.6.9-0caramos1` không đạt; không app nào nằm ở `Depends` | `... ok` |
| TC-PKG-06, `apt-get -s` | #300 | `apt-get -s install caramos-desktop-<bản>` trong nền noble đầy đủ, cùng workflow | `Inst caramos-ota (1.7.0~test0-0caramos1 CaramOS-local:local [all])` cho cả hai bản, kèm 4 gói của bản đó; không có "dependency loop" |
| TC-PKG-07 | #295 | `test_no_network_in_the_build`, `test_vendored_files_have_a_copyright_stanza` và 6 test ngược | `... ok`. Hôm nay gói chưa có file đóng sẵn nào, nên phần `debian/copyright` chưa có gì thật để kiểm; nó có việc từ 2c |
| TC-PKG-10 | #295 | `test_caramos_ota_control_names_no_desktop_package`, `test_built_caramos_ota_names_no_desktop_package` và 3 test ngược | `... ok`. Phần VM ở trên |
| TC-PKG-11 | #295 | `test_nothing_is_shared_with_caramos_ota` và 8 test ngược (đường dẫn chung, lệnh chung, nguồn PPA và keyring, `caramos-restore-look`, symlink `etc/xdg/caramos-xfce`) | `... ok` |
| TC-PKG-12 | #295 (hàm `ubuntu_codename()` và bảng `MINT_BASES` từ #291) | 5 test của `Pkg12Tests`, trong đó có `test_version_metadata_is_the_only_place_naming_the_codename`, và 12 test ngược | `... ok` |
| TC-REL-05 | #301 | `test_generated_equals_hand_written` (mọi mục, không chỉ 3 mục mới nhất) và `test_stamped_tree_in_sync`, job `ota`; `test_main_entries_kept` (cả lịch sử của `main`), job `qa-tools` | cả ba `... ok`. Job `ota`: 2853 test, `OK (skipped=49)` |
| TC-ID-03, phần unit | #291 | `test_diverted_mode_atomic`, job `ota`: mỗi file nhận diện có inode mới, symlink giữ nguyên, không còn file tạm | `... ok`; 2798 test, `OK (skipped=49)` |
| TC-ID-07, phần unit | #291 | `test_diverted_mode_never_reads_distrib`: với bảng Mint giả `zara`, `info` và `lsb-release` ghi `zara`, không output nào có chữ `poison` của file `.distrib` | `... ok` |
| TC-OTA-11, phần unit | #291 | `test_direct_mode_keeps_os_release_symlink`: ghi xong, `/etc/os-release` vẫn trỏ tới `../usr/lib/os-release` | `... ok`. Phần VM ở trên |
| TC-CIN-01 | #296 | 9 test của `ReleaseSignatureTest`, job `qa-tools`: chữ ký đúng; chữ ký sai, không có chữ ký, `Release` bị sửa, mã băm sai, `Packages` thiếu trong `Release`, khóa hết hạn, khóa bị thu hồi đều thoát 2 | `... ok`. Kiểm `Release` cùng `Release.gpg` tách rời, vì kho Mint không có `InRelease`. Lần chạy hằng ngày ở mục dưới |

Bốn PR còn lại không có test case riêng trong danh sách của Step 7. Log cho thấy chúng làm đúng việc của mình:
- **#285 (Task 1):** các test `TracedTests` chạy dưới `strace` (`test_purge_is_traced`, `test_failed_call_is_traced_too`), và `test_fails_without_strace_in_ci` qua. Harness có thể nói chắc "không ghi gì ra ngoài gốc giả" cho MS-12 nhờ phần này.
- **#287 (Task 2):** job `ota` dựng `caramos-ota_1.7.0~test0-0caramos1_all.deb`. Job dựng `caramos-desktop` như Launchpad ra đủ 6 gói `1.7.0~test0-0caramos1`.
- **#292 (Task 5):** 15 test `test_own_apps` qua, trong đó có `test_every_former_own_app_is_still_upgraded`, `test_held_and_half_installed_apps_stay`, `test_a_failure_never_stops_the_check`. Đây là phần unit của OTA-05; phần VM ở 2e.
- **#302 (Task 11):** 20 test của bản báo gói dựng lại, job `qa-tools`: `Ran 83 tests`, `OK`, so với 63 test trước PR.

### Hai lần chạy hằng ngày

Cả hai workflow nằm trên `main`, vì GitHub chỉ chạy lịch từ nhánh mặc định. Chúng lấy code từ nhánh bằng `ref: caramos-1.7-packages`.

| Workflow | Lịch (giờ VN) | Lần chạy tay | Commit của nhánh đã kiểm | Kết quả |
|---|---|---|---|---|
| `cinnamon-patches.yml` (CIN-01) | 08:23 | [50815824283](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50815824283), 21/12 13:54 UTC | `08238e49` (merge #296) | xanh. `Release signed by 302F0738F465C1535761F965A6616109451BBBF2`, `9 changes apply to cinnamon-common 6.6.9+zena, nemo-data 6.6.3+zena` |
| `rebuild-alerts.yml` (lần chạy đầu tiên) | 08:37 | [50930252825](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50930252825), 21/12 23:57 UTC | `726a09e2` (merge #302) | xanh. `Mint zena Release signed by 302F0738F465C1535761F965A6616109451BBBF2`, `Ubuntu noble and Mint zena: nothing newer that would replace opensc 0.25.0~rc1-1ubuntu0.2, xfdesktop4 4.18.1-1build3, veyon 4.11.7+repack1-0caramos1` |

Lúc viết (00:00 UTC ngày 22/12), chưa tới giờ chạy theo lịch đầu tiên của `rebuild-alerts`.

### Phát hiện cần mang theo

1. **caramos-ota bản thử đưa ra 5 migration chưa chạy, ở cùng số 1.5.4.12.**
   - Cài caramos-ota `1.7.0~test3` xong, `caramos-ota --check` báo `5 update(s) available`. `state.json` ghi cập nhật từ 1.5.4.12 lên 1.5.4.12, với các migration:
     - `20261215150000_cinnamon_no_firmware_refresh`
     - `20261215210000_lighten_cinnamon_session`
     - `20261215220000_bluetooth_waits_flameshot_dbus`
     - `20261218100000_app_center_desktop_icon`
     - `20261220120000_lunar_mark_orange`
   - Đây là migration của `main`, chưa phát hành, vào nhánh qua lần đồng bộ với `main`. Chúng sẽ đi cùng 1.6.0 trên `main`.
   - Ai cài caramos-ota từ PPA thử cũng nhận 5 migration này. Máy có tự cập nhật sẽ chạy chúng sau một lần kiểm.
   - Trên hai VM, dịch vụ tự cập nhật bị mask trong lúc thử, nên không migration nào chạy: sha256 của sổ không đổi tới cuối mỗi lần chạy.
   - Xfce cũng thấy đủ 5 migration, kể cả hai cái có chữ "cinnamon" trong tên. Tôi chưa kiểm chúng có tự bỏ qua trên Xfce không.
   - Ở 2e, OTA-05 tải bản N+1 và theo dõi lần kiểm hằng ngày. Khi đọc khác biệt lúc đó, nhớ rằng mọi migration từ `main` sẽ chạy trên VM dựng từ gói, tới khi bộ chạy biết "đã có gói thay" ([plan-phase-2.md](../plan-phase-2.md), 2e).
2. **Postinst của `caramos-branding` không in dòng `identity:` nào.** `caramos-branding` hôm nay chưa có script. Việc cho postinst của nó gọi `caramos-package-helper identity` thuộc 2c ([plan-phase-2.md](../plan-phase-2.md), mục 2c). Phần chạy trên máy 1.x chưa bàn giao là OTA-11, ở 4a.
3. **Trên bản dựng từ nhánh, số caramos-ota ghi ra vẫn là 1.5.4.12.**
   - `PRODUCT_VERSION` vẫn là `1.5.4.12`, và bước đóng số bản thử không sửa nó. Vì vậy seed trên máy mới ghi `VERSION="1.5.4.12"`, không ghi `1.7.0~test<N>`. Lần ghi tên hệ điều hành cũng ghi theo số đó.
   - Trên VM, dòng tiêu đề của `--check` vẫn ghi `CaramOS OTA Updater v1.5.4.12-0caramos1`, dù đã cài `1.7.0~test3`.
   - Bước kiểm ISO-08 ở 2e phải mong đợi số này, trừ khi lúc đó có quyết định khác.
4. **Đã sửa: purge caramos-ota để sót `__pycache__`** (Task 9, #300). piuparts tìm ra lỗi này. Prerm của caramos-ota nay xóa `__pycache__` trong các thư mục module mà gói mang, cả dưới `dist-packages` lẫn `/usr/share/caramos-ota`, theo `$DPKG_ROOT`. Bản sửa nằm trên nhánh, tới máy người dùng cùng 1.7.0.
5. **Sau purge còn `/etc/caramos-release` và `/var/log/caramos-ota/`.** piuparts bỏ qua hai chỗ này có chủ ý: file thứ nhất là của caramos-ota, còn postrm của caramos-ota giữ log để hỗ trợ. Purge hết mọi gói CaramOS thì có xóa hai chỗ này không là việc của TC-PKG-09 ở 2e.
6. **Log của 2a không nằm trong repo.** Chúng ở `~/caramos-dev/qa-2a/`: hai log kiểm (`caram2a-check.log`, `caramxfce2a-check.log`), log lần đầu lỗi (`caram2a-check-run1-usepty0.log`), log nâng lên 1.5.4.12 và log dựng VM.

### Để lại cho 2e

- **TC-MS-12, phần `caramos-ota --check`** trên máy vừa cài từ ISO dựng bằng gói (ISO-08). Hai VM của 2a đã có sổ từ trước, nên seed trên máy trống chưa chạy trên VM nào. Lúc đó mong đợi `VERSION="1.5.4.12"` (phát hiện 3).
- **TC-ID-03 và TC-ID-07 trên VM.** Cần các chuyển hướng của `caramos-branding`, có từ 2c.
- **TC-PKG-10, phần VM**, chạy lại trên VM cài từ ISO mới.
- **TC-OTA-05 trên VM:** tải bản N+1 và theo dõi lần kiểm hằng ngày (phát hiện 1).
- **TC-PKG-09:** purge mọi gói CaramOS, cùng câu hỏi ở phát hiện 5.
- **Link CI** của MS-12, MS-13, MS-14, MS-17, PKG-06, PKG-07, PKG-10, PKG-11, PKG-12 và REL-05 trên đầu nhánh lúc ký. Những luật này lớn dần theo 2c và 2d.
- **TC-CIN-01 và bản báo gói dựng lại:** lần chạy hằng ngày mới nhất phải xanh lúc ký.
- **TC-PKG-04:** `test_above_caramos_ota_1_6` phải chạy và qua sau khi nhánh merge `main` có 1.6.0. *Xong ngày 23/12:* nhánh đã merge `main` `aa7465f0` (caramos-ota `1.6.0-0caramos1`), test báo `ok` khi chạy cả bộ test của `caramos-desktop` trên máy phát triển (764 test, 23 bỏ qua, không lỗi). Chỉ còn thiếu link log của job `desktop-scripts` trong PR merge.
- **TC-REL-01:** chạy lại bấm giờ với danh sách 1.7.x đã bớt bước 4.
- **Hai VM** `caram2a` và `caramxfce2a`, ở snapshot `first-login`, dùng tiếp cho 2b–2e. Xóa khi ký xong 2e.
- **TC-OTA-11** không thuộc GĐ2. Nó chạy ở 4a, trên máy 1.x thật.

## 2b: bộ máy chung của các gói

Ghi ngày 23/12/2026, ở việc 12 của [plan-phase-2b.md](../plan-phase-2b.md). Phần 2b không có VM nào: mọi thứ dưới đây chạy trong CI, trên thư mục gốc giả và trên gói `.deb` thật dựng từ nhánh. Phần cần VM để lại cho 2e, ở cuối mục.

**Việc 9 đã xong phần cuối ngày 23/12:** đã đọc đủ 30 ISO cũ, từ 1.0.1 tới 1.5.3.1. Bảng checksum giờ có mọi ISO CaramOS đã phát hành, tới 1.6.0. Khi có ISO 1.7.0 thì thêm ISO đó vào bảng.

### CI của các việc 1–13

Mỗi PR chạy `pr-checks.yml` trên commit đầu của PR, kèm `desktop-piuparts.yml`; PR nào đụng tới chuyển hướng thì chạy `diversion sweeps`, đổi bảng checksum thì chạy `adoption tables`, đổi thư viện script thì chạy `apt repair`. Tôi đọc link và đếm check bằng `gh api repos/VN-Linux-Family/CaramOS/pulls/<n>`, `.../actions/runs?head_sha=<sha>` và `.../commits/<sha>/check-runs`. Mọi PR vào `caramos-1.7-packages`, check nào cũng xanh.

| Việc | PR | Commit đầu PR | Merge | Lần chạy | Check xanh |
|---|---|---|---|---|---|
| 1. Công cụ ghép script, gói giả và bộ thử lỗi | #327 | `9fb5b23f` | `bf65db8b` | [51011844110](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51011844110), piuparts [51011844077](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51011844077) | 12/12 |
| 2. Nhận lại file cũ trong `/etc` | #344 | `d12480bf` | `78c2d7ee` | [51063996552](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51063996552), piuparts [51063996505](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51063996505) | 12/12 |
| 3. Trả file của gói khác về bản gốc | #334 | `fe507f7f` | `c9f0ea5b` | [51031050741](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51031050741), piuparts [51031050400](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51031050400) | 12/12 |
| 4. Chặn cài nhầm bản | #357 | `f715dc32` | `1d89a0dd` | [51109471631](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51109471631), piuparts [51109471589](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51109471589) | 12/12 |
| 5. Ẩn hoặc thay file của gói khác | #340 | `54b563c6` | `fe4af278` | [51050883350](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51050883350), piuparts [51050883316](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51050883316), sweeps [51050883499](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51050883499) | 13/13 |
| 6. Mẫu lấy từ các ISO đã phát hành | #333 | `46d26e17` | `e3739a95` | [51027419099](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51027419099), piuparts [51027419091](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51027419091) | 12/12 |
| 7. Chạy lại mọi bản caramos-ota cũ trên mẫu | #338 | `85bbd572` | `29451e47` | [51047002323](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51047002323), piuparts [51047002542](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51047002542) | 12/12 |
| 8. Bảng checksum và danh sách mặc định cũ | #351 | `5cac52ec` | `37205aad` | [51088741129](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51088741129), piuparts [51088741104](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51088741104), bảng [51088741150](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51088741150) | 13/13 |
| 9, nửa đầu. Thêm hai ISO 1.6.0 | #422 | `ebe0b2a8` | `2c5cbb89` | [51253815410](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253815410), piuparts [51253815327](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253815327), bảng [51253815307](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253815307) | 15/15 |
| 9, phần tải. Công cụ đọc 30 ISO cũ theo từng đoạn, PR này mới thử với máy chủ giả | #424 | `15471ef6` | `6ca804b4` | [51271661732](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51271661732), piuparts [51271661856](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51271661856), bảng [51271661704](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51271661704) | 15/15 |
| 10. Bộ chạy theo tài khoản | #342 | `1a8deff5` | `d3becf53` | [51094402142](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51094402142), piuparts [51094401990](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51094401990) | 12/12 |
| 11. Chế độ chuyển tài khoản Mint | #370 | `afdb72e6` | `8e5fa4f0` | [51184418891](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51184418891), piuparts [51184419055](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51184419055) | 12/12 |
| 12, nửa đầu. Việc còn lại của các thư viện | #394 | `f07c71aa` | `8d3f3675` | [51238453542](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51238453542), piuparts [51238453617](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51238453617), sweeps [51238453547](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51238453547), bảng [51238453714](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51238453714), apt repair [51238453746](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51238453746) | 15/15 |
| 12, nửa sau. Biên bản này và tài liệu cho người làm tiếp | #439 | `17748288` | `c9505b81` | [51305148666](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51305148666), piuparts [51305148369](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51305148369), sweeps [51305148349](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51305148349), bảng [51305148466](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51305148466), apt repair [51305148401](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51305148401) | 12/12 |
| 13. Bản vá tự áp lại sau mỗi lần Mint cập nhật | #352 | `fac12af7` | `4cfbed9d` | [51102016393](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51102016393), piuparts [51102016409](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51102016409), sweeps [51102016445](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51102016445) | 13/13 |
| Test chạy bốn file cùng lúc | #396 | `49287e75` | `b874c571` | [51232944435](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51232944435), piuparts [51232944326](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51232944326), sweeps [51232944405](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51232944405), apt repair [51232944389](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51232944389) | 14/14 |

Phần cuối của việc 9, bảng checksum từ các ISO cũ, là PR [#468](https://github.com/VN-Linux-Family/CaramOS/pull/468), cũng là PR ghi dòng này. Kết quả các lần chạy nằm ở mục Checks của PR.

### Từng test case và test chứng minh nó

Job `desktop-scripts` của `pr-checks.yml` chạy cả thư mục `packages/caramos-desktop/tests`, job `qa-tools` chạy `tools/build/tests`.

| Test | Kết quả | Test | Ghi chú |
|---|---|---|---|
| TC-MS-01 | đạt | `test_adopt.py`: `test_ms01_unowned_file_outside_etc` | |
| TC-MS-02 | đạt | `test_adopt.py`: `test_ms02_known_checksum`; `test_machinery.py`: `test_real_table_adopts` | test sau dùng bảng thật và file `00-caramos-theme` thật của ISO 1.5.4 |
| TC-MS-03 | đạt | `test_adopt.py`: `test_ms03_user_file`, `test_ms03_path_without_history`, `test_dconf_edit_stays_in_force`, `test_new_account_gets_no_second_version`; `test_machinery.py`: `test_real_table_adopts`, lượt đổi một byte | |
| TC-MS-04 | đạt | `test_adopt.py`: `test_ms04_fail_at_preinst` | |
| TC-MS-05 | đạt | `test_adopt.py`: `test_ms05_fail_at_unpack`, `test_killed_after_preinst` | |
| TC-MS-06 | đạt | `test_adopt.py`: `test_ms06_fail_at_postinst` | |
| TC-MS-08 | đạt, với gói giả | `test_patches.py`: `test_ms08_owner_update_is_patched_again`, `test_both_upgraded_in_one_run`, lớp `FormerFormTests` | lượt với file thật ở mục 2d |
| TC-MS-09 | đạt, với gói giả | `test_patches.py`: `test_ms09_patch_does_not_fit`, `test_group_all_or_none` | như trên |
| TC-MS-10 | đạt, với gói giả | `test_patches.py`: `test_ms10_remove_and_purge`; `test_divert.py`: lớp `RemovalTests`; các lớp `KilledAnywhereTests` | giết dpkg trước từng lệnh: `make test` chạy một phần, `diversion sweeps` chạy đủ |
| TC-MS-11 | đạt | `test_edition_guard.py`, trên gói thật và file `info` thật của Mint 22.3 và CaramOS | luật sau khi duyệt #357 |
| TC-MS-15 | đạt | `test_user_steps_snippet.py`: `test_ms15_order_and_override` | phần chạy thật trên máy: REG-16, REG-17, LAB-02 |
| TC-MS-16 | đạt với mọi ISO đã phát hành | `tools/build/tests/test_adoption_tables.py`: các test `test_ms16_*`, `test_adoption_inputs_current`; `test_lunar_forms.py`; `adoption tables` dựng lại cả bảng | 34 ISO, từ 1.0.1 tới 1.6.0, và mọi bản caramos-ota. ISO 1.7.0 thêm vào khi có |
| TC-RUN-01, phần CI | đạt | `test_user_steps.py`: `test_new_account_is_stamped`, `test_new_account_after_96_wrote_dconf` | |
| TC-RUN-09, phần CI | đạt | `test_user_steps.py`: `test_no_dconf_update`, và lệnh `dconf` giả kiểm mọi lần gọi trong các test khác | |
| TC-RUN-10, phần CI | đạt | `test_user_steps_snippet.py`: `test_up_to_date_login_starts_nothing`, `test_up_to_date_login_forks_nothing` | không chạy tiến trình nào; số ms đo trên VM |
| TC-RUN-14, phần CI | đạt | `test_user_steps.py`: `test_old_home_not_listed`, `test_old_home_not_listed_when_the_handover_was_cut`, `test_old_login_actions_count_too` | |
| TC-RUN-15, phần CI | đạt | `test_user_steps_snippet.py`: `test_password_login_runs_new_step` | |
| Cả bộ máy cùng lúc | đạt | `test_machinery.py`: `test_both_editions_install_and_purge`, `test_upgrade_to_next_test_build` | gói thật của từng bản Cinnamon và Xfce, hai lượt riêng: cài rồi purge; cài, nâng lên bản thử kế tiếp (cùng nội dung, số phiên bản mới) rồi purge. Purge xong chỉ còn phần của caramos-ota và của hệ thống |
| Máy 1.x đi hết đường | đạt, với gói giả | `test_machinery.py`: `test_walk_1x_cinnamon`, `test_walk_1x_xfce` | cài, chủ file cập nhật, nâng cấp, gỡ, purge. Cuối đường mọi file đúng từng byte bản mới nhất của chủ nó, không còn chuyển hướng hay file phụ. Gói cài vào là một gói nhỏ chỉ để thử: script do công cụ thật ghép từ thư viện thật, bản vá chỉ thêm một dòng ghi chú. Chủ của các file cũng là gói giả, mang file thật của Mint 22.3 (Docklike lấy từ ISO 1.5.4). File của 1.x lấy từ ISO 1.5.4, trừ hai chỗ test tự đặt ra: bản riêng của ba file plugin Xfce, và lịch âm cũ, vì repo chỉ giữ checksum của nó |

### Để lại cho 2e

- **TC-RUN-01, 09, 10, 15 trên VM** cài từ ISO dựng từ gói: tài khoản mới, kể cả trên VM không có driver đồ họa; theo dõi `dconf update` suốt lúc đăng nhập; đo thời gian của `97caramos-user-steps`, mức cần đạt là dưới 200 ms; một bản thử có thêm bước mới.
- **Cổng MS trên gói của ISO đó,** và TC-MS-16 với ISO đó.

### Để lại cho 4b

- **Không bàn giao máy Xfce nào trước khi sáu ISO Xfce cũ có trong bảng.** Nếu thiếu, file cũ của CaramOS bị coi là file người dùng đã sửa, và từ đó luôn thắng bản của gói.
- **`accounts.json`** (S7): `id` mới mỗi lần ghi. Mức sàn của Cinnamon trên máy 1.x là 0, không phải 4 như ví dụ trong S7.
- **Xóa file cũ** chỉ theo `leftovers.txt` (S3), không bao giờ chỉ vì file có trong bảng checksum.
- **File Cinnamon ở dạng vá không ai biết** (`patch: waiting for`): cài lại gói chủ của file khi bản đang cài còn tải được, nếu không thì để tới lần Mint cập nhật.
- **Chọn gói meta:** máy có cả hai desktop ghi `EDITION="Cinnamon"`, nên không chọn theo mình `/etc/linuxmint/info` được. Máy MATE của TC-HO-26 có gói `mint-info-cinnamon`, và LMDE 7 cũng vậy: bước kiểm trước apt phải tự từ chối, vì lớp chặn trong preinst cho qua.
- **Tài khoản bị bỏ sau ba lần chuyển không xong** (giai đoạn 3): dòng `convert <id> 3` còn trong stamp, và chưa có gì báo cho người dùng.

## 2c: tên hệ thống, logo, icon, theme và cấu hình chung

Ghi ngày 23/12/2026, ở việc 14 của [plan-phase-2c.md](../plan-phase-2c.md). Phần 2c không có VM nào: mọi thứ dưới đây chạy trong CI, trên gói `.deb` thật dựng từ nhánh. Phần cần VM để lại cho 2e, ở cuối mục.

### CI của các việc 1–14

Mỗi PR chạy `pr-checks.yml` trên commit đầu của PR; PR nào đụng tới gói thì chạy thêm `desktop-piuparts.yml`, đụng tới chuyển hướng thì chạy `diversion sweeps`, đổi bảng checksum thì chạy `adoption tables`, đổi thư viện script thì chạy `apt repair`. PR của `caramos-artwork` chạy workflow riêng của gói đó. Tôi đọc link bằng `gh api repos/VN-Linux-Family/CaramOS/pulls/<n>` và `gh api repos/VN-Linux-Family/CaramOS/actions/runs?head_sha=<sha>`. Mọi PR vào `caramos-1.7-packages`, check nào cũng xanh.

| Việc | PR | Commit đầu PR | Merge | Lần chạy | Check xanh |
|---|---|---|---|---|---|
| 1. Thứ tự cấu hình, ứng dụng đi kèm, bước dựng | #335 | `02d978b2` | `7adff402` | [51033302075](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51033302075), piuparts [51033302640](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51033302640) | 12/12 |
| 2. Gói `caramos-artwork` | #337 | `a6874dbb` | `27bc3310` | [51047726355](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51047726355), artwork [51047726563](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51047726563) | 12/12 |
| 3. Con trỏ lấy hình từ `caramos-artwork` | #347 | `646c6ce4` | `f263be18` | [51059042481](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51059042481), piuparts [51059042456](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51059042456) | 12/12 |
| 4. Logo, hình nền, chặn hình chưa rõ nguồn | #341 | `c18c2059` | `75d596bc` | [51092269827](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51092269827), piuparts [51092269858](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51092269858) | 12/12 |
| 5. Tên hệ thống | #355 | `7a5d538a` | `6035a590` | [51167832737](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51167832737), piuparts [51167832709](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51167832709), sweeps [51167832689](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51167832689), bảng [51167832723](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51167832723) | 14/14 |
| 6. Menu khởi động, màn hình khởi động | #373 | `c83c293e` | `f667fc04` | [51188042694](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51188042694), piuparts [51188042793](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51188042793), sweeps [51188044916](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51188044916), bảng [51188042809](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51188042809), apt [51188042920](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51188042920) | 15/15 |
| 7. Màn đăng nhập | #359 | `c05e845e` | `a41768a0` | [51125388934](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51125388934), piuparts [51125388770](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51125388770), sweeps [51125388838](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51125388838) | 13/13 |
| 8. Mặc định của tài khoản mới | #356 | `07ef7d34` | `1dd85384` | [51120022787](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51120022787), piuparts [51120022770](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51120022770) | 12/12 |
| 9. Bộ gõ, nguồn Lotus | #383 | `a99ce9c9` | `b7d237ed` | [51239657866](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51239657866), piuparts [51239657999](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51239657999), apt [51239657861](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51239657861) | 13/13 |
| 10. zram, `earlyoom`, dịch vụ tắt sẵn | #361 | `d0153963` | `6d2e1efa` | [51132243787](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51132243787), piuparts [51132243609](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51132243609), sweeps [51132243592](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51132243592) | 13/13 |
| 11. Firefox | #348 | `d2436862` | `419a01b3` | [51083091003](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51083091003), piuparts [51083091095](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51083091095) | 12/12 |
| 12. Menu, Tệp, tài khoản mới | #360 | `cd38736e` | `6b79abd6` | [51123630567](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51123630567), piuparts [51123630826](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51123630826), bảng [51123630596](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51123630596) | 13/13 |
| 13. Bản gốc của Mint và Ubuntu | #328 | `019c37f3` | `59f4db55` | [51030502847](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51030502847), piuparts [51030502130](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51030502130) | 12/12 |
| 14b. Các điểm nhỏ còn lại | #365 | `bfd9ebf3` | `b658ca27` | [51149157014](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51149157014), piuparts [51149157206](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51149157206), sweeps [51149157038](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51149157038), bảng [51149156945](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51149156945) | 14/14 |
| 14a. Không bỏ sót gì | #420 | `fe8cb67b` | xem PR | [51253071242](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253071242), piuparts [51253070626](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253070626), sweeps [51253070694](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253070694), bảng [51253070668](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253070668), apt [51253070614](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51253070614) | 17/17 |

Dòng 14a ghi lần chạy ở commit đem đi duyệt. Sau đó PR có thêm một commit sửa theo bài duyệt, chỉ đụng tới test, danh sách và tài liệu, không đổi gì trong gói; lần chạy của commit đó và commit merge xem ở PR #420.

Từng test case và test chứng minh nó. Job `desktop-scripts` của `pr-checks.yml` chạy cả thư mục `packages/caramos-desktop/tests`, job `qa-tools` chạy `tools/qa/tests`. Cột PR ghi nơi test được viết; từ đó PR nào cũng chạy lại nó.

| Test | PR | Test | Ghi chú |
|---|---|---|---|
| TC-PKG-06 | #335, #361 | `test_order_and_apps.py`: ứng dụng nằm ở `Recommends`, `caramos-branding` cần `caramos-settings-common` và `caramos-artwork`, gõ tên hai gói theo thứ tự nào thì gói chung cũng được cấu hình trước. `desktop-piuparts.yml` chạy `apt-get -s install` cho từng gói meta: đủ gói, không có vòng phụ thuộc | |
| TC-PKG-07 | #335, #337, #341 | `test_package_rules.py`: không `curl`, `wget`, `git clone` trong `debian/rules`, `debian/build.d/` và mọi script chúng gọi; file mang theo nào cũng có giấy phép. `caramos-artwork/tests/test_artwork.py`: Tela, Bibata, Be Vietnam Pro, Cinnamon-Delight giống từng byte bản trên ISO 1.5.4 | job `desktop-launchpad` còn dựng gói khi không có mạng |
| TC-PKG-11 | có từ 2a | `test_package_rules.py`: không file nào, lệnh nào trùng với gói caramos-ota thật; xanh ở mọi PR của 2c | |
| TC-PKG-14 | #341 | `test_pictures.py`, `test_release_pictures.py`: `check-release`, bản dựng ISO của tag `v*` và `make source` đều dừng khi còn hình chưa rõ nguồn, bản thử thì không | hôm nay công cụ báo 33 file, nên chưa phát hành được: sáu hình ở mục 6, cuối `plan-phase-2c.md`; các bản sao và ảnh chụp có những hình đó; hình nền của các slide trong trình cài đặt; và tám hình quả khế của nút Start từ bản 1.6.0 |
| TC-MS-18 | #355, #373, #359, #361 | `test_identity.py`, `test_boot.py`, `test_greeter.py`, `test_system.py`: file của Mint trở lại đúng md5 dpkg ghi, gói gốc lên bản mới thì không có câu hỏi, file người dùng đã sửa thì giữ nguyên. zram chạy thật trên thư mục gốc giả, với từng kiểu cài đặt của người dùng | `/etc/default/grub` thử với bốn nội dung |
| TC-MS-20 | #355 | `test_identity.py`, lớp `EveryMomentTests`: giết dpkg trước từng lệnh, trên máy 1.x và máy Mint mới; lúc nào cả 5 đường dẫn cũng đọc ra nội dung | bản quét đủ chạy trong `diversion sweeps` |
| TC-MS-21 | #383 | `test_input_method.py`: hai file của hook 0150 về tay gói, không có `.dpkg-dist`; `apt-get` đọc nguồn thì thấy một nguồn Lotus, không lỗi `Signed-By`. Nguồn Lotus người dùng tự thêm vẫn là nguồn duy nhất | `apt-get update --print-uris`, không mở kết nối nào |
| TC-ID-08 | #328, #360 | `tools/qa/tests/test_original_copies_check.py`: bản gốc đổi thì báo, không tải được thì đỏ mà không mở issue | lần chạy thật: xem dưới |
| TC-DEF-01, phần CI | #356 | `test_defaults.py`: từng khóa có đúng giá trị CaramOS khi override của Mint cũng có mặt; Xfce không in cảnh báo dconf | đọc `gsettings` trên VM ở 2e |
| TC-DEF-02, phần CI | #356 | `test_defaults.py`: mục `:X-Cinnamon` và `:XFCE`, giá trị của từng phiên | |
| TC-DEF-07, phần CI | #360 | `test_menu.py`: sáu mục ẩn trong cả ba thư mục, chương trình vẫn mở được bằng lệnh, không file nào trong `/usr/local` | |
| TC-DEF-08, phần CI | #341 | `test_pictures.py`: `20-caramos.overwrite` có đúng 17 đường dẫn đích của Mint và đứng sau file của Mint; chạy chương trình của Mint thì logo là của CaramOS, gỡ gói thì logo Mint trở lại | |
| TC-DEF-09, phần CI | #361 | `test_system.py`: bốn dịch vụ tắt trên máy mới, máy 1.x không bị đụng tới, người dùng bật lại thì bản sau không tắt, gỡ gói thì bật lại | |
| TC-DEF-10, phần CI | #359, #365 | `test_greeter.py`: link tới css của gói, css riêng của người dùng ở lại; tên các tài khoản đủ tương phản trên nền sáng và nền tối | |
| TC-ID-01, 02, 03, phần CI | #355 | `test_identity.py`: 5 chuyển hướng, 5 link, nội dung của CaramOS; caramos-ota ghi bằng cách thay file, không ghi xuyên qua link | |
| TC-ID-06, phần CI | #373 | `test_boot.py`: tên cuối cùng là CaramOS, `50_linuxmint.cfg` về đúng md5; `update-grub` hay `update-initramfs` hỏng thì menu và initrd cũ còn nguyên, gói vẫn cài xong | `efibootmgr` và máy UEFI ở 2e |
| Đối chiếu đủ | #420 | `test_coverage_2c.py`: mỗi đường dẫn dùng chung trong `takeover-paths.txt` có đúng một dòng, mỗi dòng đúng với gói đã dựng, mỗi file của `caramos-branding`, `caramos-settings-common` và `caramos-artwork` có dòng, file cũ nằm trong danh sách xóa hoặc có lý do ở lại. 230 nội dung đọc từ ISO 1.5.4 và 1.6.0 (`forms-2c.tsv`) đều có trong bảng checksum; không luật nào của ba file `golden-allow-2c*.txt` che mất một file bị thiếu, kể cả file của `caramos-artwork` và file ở các dòng in đậm | dùng chung `coverage_tables.py` với test của 2d |

### So bản gốc mỗi ngày (TC-ID-08)

Chưa có lần chạy hằng ngày nào: GitHub chỉ chạy lịch từ `main`, mà `original-copies.yml` mới có trên nhánh. PR đưa nó vào `main` nằm trong lượt duyệt cuối của anh; nếu không, nó vào `main` cùng 1.7.

Tôi chạy tay đúng lệnh của workflow ngày 23/12/2026, 04:44 UTC, với kho thật của Mint (ký ngày 22/12) và Ubuntu: thoát mã 0, "11 files have their reference copy and 6 are as expected". Trong đó có `base-files 13ubuntu10mint22.3.0`, `ubuntu-system-adjustments 2025.12.16-zena`, `mint-artwork 1.9.3`, `systemd-zram-generator 1.1.2-3` và `grub2-common 2.12-1ubuntu7.3`.

### Để lại cho 2e

- **TC-DEF-01, 02, 07, 08, 09, 10 trên VM,** cả hai bản. Riêng DEF-08 đọc icon sau khi khởi động lại máy; DEF-09 xem bốn dịch vụ sau lần khởi động đầu của máy cài từ ISO.
- **TC-ID-01, 02, 03, 04, 06 trên VM,** thêm một máy UEFI và một máy cài song song hệ điều hành khác: `/etc/default/grub` của hai loại máy này mới chỉ tính bằng test. TC-PKG-09: gỡ sạch mọi gói CaramOS, rồi cài lại.
- **Gõ tiếng Việt trong phiên thật,** cả hai bản, trên máy nâng từ 1.x và máy cài mới.
- **Nhìn bằng mắt:** màn hình khởi động và lúc tắt máy; màn đăng nhập, gồm tên các tài khoản khác trên nền sáng và nền tối; khóa phiên Xfce rồi mở lại; hộp hỏi mật khẩu của máy mã hóa ổ đĩa.
- **Bấm "Gỡ cài đặt"** trên một mục bị ẩn mà người dùng đã ghim: phải qua bước hỏi của CaramOS, không gỡ mất desktop.
- **Cửa sổ chọn hình nền của Xfce:** xem nó hiện những hình nào. Bảy hình nền cũ không còn trong `/usr/share/backgrounds/caramos` của ISO mới (dòng 6 của "Golden differences").
- **Tệp trên thanh tác vụ** có đúng icon không, vì `nemo.desktop` của Mint không còn dòng `StartupWMClass`.
- **`golden-allow-2c.txt`:** gộp với các danh sách của 2d và 2e khi so ISO mới với ISO dựng theo cách cũ (TC-ISO-04). `golden-allow-2c-cinnamon.txt` chỉ gộp thêm khi so hai ISO Cinnamon, `golden-allow-2c-xfce.txt` khi so hai ISO Xfce: thứ gì vốn giống nhau trên hai ISO của một bản mà lại khác đi thì là lỗi. Các dòng in đậm của kế hoạch 2c không có luật: chúng đi cùng danh sách 2e gửi anh, và các file của chúng ghi thành chú thích ở cuối `golden-allow-2c.txt`.

## 2d: nội dung gói Cinnamon và gói Xfce

Ghi ngày 23/12/2026, ở việc 10 của [plan-phase-2d.md](../plan-phase-2d.md). Phần 2d không có VM nào: mọi thứ dưới đây chạy trong CI, trên gói `.deb` thật dựng từ nhánh. Phần cần VM để lại cho 2e, ở cuối mục.

### CI của các việc 1–12

Mỗi PR chạy `pr-checks.yml` trên commit đầu của PR; PR nào đụng tới gói thì chạy thêm `desktop-piuparts.yml`, PR nào đụng tới chuyển hướng thì chạy `diversion sweeps`, PR nào đổi bảng checksum thì chạy `adoption tables`. Tôi đọc link bằng `gh api repos/VN-Linux-Family/CaramOS/pulls/<n>` và `gh api repos/VN-Linux-Family/CaramOS/actions/runs?head_sha=<sha>`. Mọi PR vào `caramos-1.7-packages`, check nào cũng xanh.

| Việc | PR | Commit đầu PR | Merge | Lần chạy | Check xanh |
|---|---|---|---|---|---|
| 1. File vá và file thật để thử | #317 | `188887fd` | `5b9bc575` | [50976993558](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50976993558), piuparts [50976993639](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50976993639) | 12/12 |
| 2. Kiểm hằng ngày đọc file vá | #346 | `93e695a6` | `23c6e890` | [51059722186](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51059722186) | 11/11 |
| 3. Gói Cinnamon vá file của Mint | #362 | `36e52d85` | `f5c78f0e` | [51121610281](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51121610281), piuparts [51121610334](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51121610334), sweeps [51121610248](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51121610248) | 13/13 |
| 4. Logo CaramOS trong System Reports | #363 | `0d86ce43` | `ac97e160` | [51193004545](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51193004545), piuparts [51193004626](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51193004626), sweeps [51193004413](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51193004413) | 13/13 |
| 5. Menu Start, Thời tiết, Blur Overview trong gói | #339 | `7954e239` | `1fa43233` | [51049636091](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51049636091), piuparts [51049636062](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51049636062) | 12/12 |
| 6. Mặc định của phiên Cinnamon | #376 | `e068d61a` | `35503dac` | [51172696200](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51172696200), piuparts [51172696750](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51172696750), sweeps [51172696171](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51172696171), bảng [51172696204](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51172696204) | 14/14 |
| 7. Mặc định của Xfce | #375 | `292d4a6d` | `8f02b70a` | [51188443693](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51188443693), piuparts [51188443550](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51188443550) | 12/12 |
| 8. Plugin chạy trong panel Xfce | #364 | `3a152b9d` | `7270160f` | [51145388357](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51145388357), piuparts [51145388685](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51145388685), sweeps [51145388341](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51145388341) | 13/13 |
| 9. `caramos-launcher` tìm thư mục mới | #322 | `8f3679df` | `ae4383e4` | [50980115717](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50980115717) | 11/11 |
| 11. Những gì 1.6.0 thêm | #393 | `9061a5a5` | `cc1e193b` | [51229599903](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51229599903), piuparts [51229599807](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51229599807), bảng [51229599780](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51229599780) | 13/13 |
| 12. Danh sách tệp cũ được xóa | #353 | `aee8c059` | `e0bc4fd2` | [51105804076](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51105804076), piuparts [51105804077](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51105804077), bảng [51105803933](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51105803933) | 13/13 |

Việc 10 là [#414](https://github.com/VN-Linux-Family/CaramOS/pull/414), merge vào `caramos-1.7-packages` ngày 23/12/2026 (`5fb4fa1c`).

Từng test case và test chứng minh nó. Job `desktop-scripts` của `pr-checks.yml` chạy cả thư mục `packages/caramos-desktop/tests`, job `qa-tools` chạy `tools/qa/tests`.

| Test | PR | Test | Ghi chú |
|---|---|---|---|
| TC-MS-07 | #376 | `tests/test_cinnamon_session.py`: hai thư mục `xdg-cinnamon` và `xdg-cinnamon2d` là thư mục thật ở cả ba trạng thái của máy 1.x, file thuộc gói, không có `.dpkg-dist` | phần CI. Phần VM là TC-DEF-05 ở 2e |
| TC-MS-08 | #362, #363, #364 | `test_cinnamon_real_files.py` (8 file thật của `cinnamon-common` và `nemo-data`, dạng 1.x đã biết và chưa biết), `test_mintreport_look.py`, `test_xfce_plugins.py` (3 file plugin, có chuyển hướng cũ của migration) | lượt với gói giả là của 2b |
| TC-MS-09 | #362, #363 | như trên: bản vá không khớp thì dùng file gốc, có log `patch: skipped`, nhóm `lunar` áp cả hai file hoặc không file nào | |
| TC-MS-10 | #362, #364 | gỡ và purge trên file thật; giết dpkg trước từng lệnh trong `diversion sweeps` | sweeps chạy đủ khi PR đụng tới chuyển hướng |
| TC-CIN-01, phần CI | #346 | `tools/qa/tests/test_cinnamon_patch_check.py`: bước kiểm hằng ngày áp chính các file vá bằng đúng lệnh `patch` của gói | lần chạy hằng ngày đầu tiên trên file vá: xem dưới |
| TC-DEF-01, phần CI | 2c Task 8, #376, #375 | `test_defaults.py`, `test_cinnamon_session.py`, `test_xfce_defaults.py`: khóa trong override gộp, đúng giá trị của CaramOS | phần đọc `gsettings` trên VM ở 2e |
| TC-DEF-02, phần CI | 2c Task 8, #375 | `test_defaults.py` (mục `:X-Cinnamon` và `:XFCE`), `test_xfce_defaults.py` | |
| TC-DEF-06, phần CI | #375, #393 | `test_xfce_defaults.py`: thứ tự `XDG_CONFIG_DIRS` khi có và không có `/etc/xdg/caramos-xfce`, file quản trị viên đã sửa vẫn thắng | |
| TC-CIN-05, phần CI | #339 | `test_spices.py`: không tải gì lúc dựng, gói chỉ thêm hai `settings-override.json` vào thư mục applet của Mint, ba link tiếng Việt trong `/etc/skel` | |
| Đối chiếu đủ | PR này | `test_coverage_2d.py`: mỗi đường dẫn của 2d trong `takeover-paths.txt` có đúng một dòng, mỗi migration ghi vào tài khoản (44) có một dòng, mỗi dòng đúng với gói đã dựng, mỗi file của hai gói có dòng, file cũ trên ISO 1.5.4 có dòng, và nằm trong danh sách xóa hoặc có lý do ở lại; không luật nào của hai file `golden-allow-2d*.txt` rộng tới mức che mất một file bị thiếu | |

### Lần chạy hằng ngày trên file vá (TC-CIN-01)

`cinnamon-patches.yml` đọc file vá từ #346 (merge 22/12 12:58 UTC). Lần chạy theo lịch gần nhất là [51002102955](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51002102955), 22/12 07:38 UTC, xanh, nhưng chạy trước #346 nên vẫn kiểm các hàm vá cũ. Lúc viết (23/12 03:40 UTC), lần chạy của 23/12 chưa có. 2e ghi link lần chạy đầu tiên trên file vá.

### Để lại cho 2e

- **TC-DEF-01, 02, 05, 06 trên VM:** đọc `gsettings` ở tài khoản mới trên hai bản; khóa của Cinnamon không lọt sang phiên Xfce và ngược lại; `XDG_DATA_DIRS` và `XDG_CONFIG_DIRS` của phiên Cinnamon và cinnamon2d; thứ tự thư mục Xfce khi có và không có `/etc/xdg/caramos-xfce`; Thunar không có trong menu, kể cả trên máy Xfce cài thêm Cinnamon.
- **TC-CIN-02, 03, 04, 05 trên VM:** từng bản vá có tác dụng, khay 18 px, số cửa sổ và dấu thông báo trên taskbar; Cinnamon cập nhật thì trigger vá lại; bản vá không khớp thì Cinnamon vẫn lên bằng file gốc; menu Start tiếng Việt, kính lúp nhìn rõ ở giao diện sáng và tối.
- **Phiên `cinnamon2d`** khởi động có đủ ba mục tự khởi động mới với nó (`org.gnome.Evolution-alarm-notify`, `mintupdate`, `print-applet`: chúng giấu biểu tượng Update Manager và hàng đợi in khỏi khay, và nhắc lịch chỉ chạy khi có sự kiện đầu tiên).
- **Dải tối dưới Docklike và Whisker** (C1 của bài duyệt việc 8, `customize/engine.py`): ai đó nhìn trên VM.
- **Cài plugin Xfce:** `caramos-settings-xfce` chỉ `Recommends` `xfce4-docklike-plugin` và `xfce4-caramos-plugin` (hai gói này chỉ có trên PPA CaramOS). Bản dựng ISO cài chúng theo tên, như `install_xfce_panel_plugins` hôm nay.
- **`golden-allow-2d.txt`:** 2e gộp với `golden-allow-2c.txt` khi so ISO mới với ISO dựng theo cách cũ (TC-ISO-04). Các dòng in đậm của "Golden differences" trong kế hoạch 2d không nằm trong file này: chúng đi cùng danh sách 2e gửi anh, và các file của chúng ghi thành chú thích ở cuối file. `golden-allow-2d-xfce.txt` chỉ gộp thêm khi so hai ISO Xfce: thứ chỉ ISO Xfce bỏ đi mà mất trên Cinnamon là lỗi. Hình nền, giao diện và bộ icon phải xem bằng mắt trên ảnh chụp, vì khóa dconf của chúng nằm trong danh sách được phép khác.
- **Cho 4b:** mức sàn của Cinnamon trong `accounts.json` của máy 1.x phải là 0 (ví dụ trong S7 của kế hoạch 2b ghi 4).

## 2e: ISO dựng từ gói

Làm theo [plan-phase-2e.md](../plan-phase-2e.md). Giờ ghi theo UTC.

### Bốn ISO để so (Task 7)

Mọi so sánh của 2e ("ISO mới có mất gì so với cách dựng cũ không") lấy hai cặp ISO này làm mốc:

- **Bản mốc:** dựng một lần theo cách cũ, tức là overlay, hook và migration. Nó dựng từ nhánh `caramos-1.7-iso-reference` ở `66032370`, là `d9184585` (merge #366, CaramOS 1.6.0) cộng một commit chỉ sửa `build.yml`: nén `xz` như bản phát hành, và kiểm sha256 của ISO Mint. Lần chạy [51160545826](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51160545826), 22/12/2026, 20:21–20:49, cả hai bản đều xanh. GitHub chỉ giữ file tới 29/12.
- **Bản đã phát hành:** CaramOS 1.6.0 (`v1.6.0`, `aa7465f0`), tải từ `download.caramos.vietnamlinuxfamily.net`. sha256 khớp với `SHA256SUMS` và `SHA256SUMS-xfce` của GitHub Release. Đây là thứ người dùng đang có thật.

| ISO | Cỡ (byte) | sha256 | `filesystem.squashfs` (byte) | `filesystem.size` | Số gói đã cài |
|---|---|---|---|---|---|
| Mốc, Cinnamon | 2991894528 | `0daace30335081ef27fa5e23d1b5eee55f986a2777326cca182da37d6a4dcf1b` | 2527617024 | 7536926720 | 2066 |
| Mốc, Xfce | 2877140992 | `a83d1f0d1ede9bcd16a01b79f6a2a2ac94b39a3e071e167f6d80a545e266006b` | 2412732416 | 7236300800 | 2045 |
| 1.6.0, Cinnamon | 2991894528 | `5f21afd085dc9b73d3b7c21667ce036dccaca092cbd2bcbe42c75011dbfc50a6` | 2527555584 | 7536746496 | 2066 |
| 1.6.0, Xfce | 2877140992 | `1dd675df043e41b42b4e55290332d332e0eb69df385c9c630d08518053a24e90` | 2412675072 | 7235784704 | 2045 |

- **Cỡ ISO bằng nhau từng byte là do phần đệm ở cuối.** `xorriso` chèn thêm ở cuối ISO cho tròn, còn squashfs bên trong khác nhau khoảng 60 kB. So cỡ ở TC-ISO-07 vì vậy phải lấy `filesystem.squashfs`, không lấy cỡ ISO.
- **Cách dựng cũ trên nhánh vẫn cho ra đúng các gói của 1.6.0.** So danh sách gói trong `var/lib/dpkg/status`: bản Cinnamon chỉ khác số của `caramos-ota` (`1.6.0-0caramos1` thành `1.7.0~test0-0caramos1`); bản Xfce khác thêm `xfce4-caramos-plugin` (`2.20.0` thành `2.21.0`, số chưa phát hành của nhánh). Mọi gói khác cùng tên, cùng số.
- **ISO Mint đúng bản đã biết:** cả hai job có bước tính sha256 của ISO Mint 22.3 và so với bảng số liệu trong kế hoạch. Bước này xanh.
- **Nơi giữ:** `~/caramos-dev/caramos-1.7/iso/reference/` và `~/caramos-dev/caramos-1.7/iso/1.6.0/`, ngoài repo. Danh sách gói của cả bốn nằm ở `iso/reference/out/`.
- **Danh sách gói thật** (`iso_image.py manifest`, 23/12/2026) nằm ở `iso/reference/out/<bản>/filesystem.manifest.real`. Cả bốn ISO vẫn mang nguyên `casper/filesystem.manifest` của Mint, đề ngày 8/1/2026. Task 8 mới thay file đó bằng danh sách thật.

| ISO | Số dòng | sha256 của danh sách thật |
|---|---|---|
| Mốc, Cinnamon | 2066 | `5577e3dfa8e36bccab82b7fbb43fe46891027bf15400dbdcb484168c5b2db184` |
| Mốc, Xfce | 2045 | `480ac8a8149cfd51a66c29c04924c127ae956120feef1638990cdad2cf07b1e7` |
| 1.6.0, Cinnamon | 2066 | `8b5bc6bd7dc01500725f6fd8142d1648c798395e727ea5d0f41c8f6b1db7c150` |
| 1.6.0, Xfce | 2045 | `cd01795f19dbbe5787b3b69a8a816fbd32605f9193eca1cd94ba4dbfa9262be6` |

- **So từng file bằng `iso_image.py files`, 1.6.0 với bản mốc, 23/12/2026:** trên mỗi ISO, phần ngoài squashfs (menu khởi động, nhãn ổ, vùng khởi động) giống hệt nhau. Trong hệ thống, Cinnamon có 9 dòng khác và Xfce có 10, dòng nào cũng là dấu của lần dựng: giờ dựng trong `etc/caramos-customized` và `etc/mdadm/mdadm.conf`, sổ và bản lưu của `caramos-ota` (tên có giờ), chỉ mục của `command-not-found`, và giờ sửa ghi bên trong hai ảnh PNG của slide trình cài đặt. Phần khác nhau do `caramos-ota` và plugin Xfce khác số bản thì công cụ tự giải thích được: 43 đường dẫn ở Cinnamon, 52 ở Xfce. Vậy cách dựng cũ trên nhánh vẫn cho ra đúng 1.6.0.
- **File mà gói có ghi nhưng ISO không có**, giống nhau ở bản mốc và 1.6.0, đã có dòng giải thích trong `expected-files.tsv`: `etc/apparmor.d/disable` và `lib64.usr-is-merged` ở cả hai bản (ảnh gốc của Mint cũng không có), thêm `linuxmint.xml` của `mint-artwork` ở Cinnamon (cách dựng của CaramOS gỡ).

### Khởi động, phiên chạy thử và trình cài đặt (Task 12)

Chạy ngày 23/12/2026 bằng qemu trên một máy dựng có KVM, trong container, máy ảo không có card mạng, màn hình 1280x800. Các bước làm bằng phím và chuột, xem kết quả trên ảnh chụp màn hình.

- **ISO mới:** hai bản nén `xz` dựng từ nhánh của Task 8 (Cinnamon ở `63398470`, Xfce ở `ee464db7`). Menu ghi "CaramOS 1.6.0" vì đó là số của nhánh lúc dựng.
- **ISO để so:** 1.6.0 đã phát hành, sha256 khớp bảng ở trên. Bản mốc của Task 7 không dùng ở đây.

| Ca | Cinnamon | Xfce |
|---|---|---|
| TC-ISO-02 BIOS, UEFI, UEFI có Secure Boot | Đạt | Đạt |
| TC-ISO-02 "compatibility mode", "OEM install" | Đạt, như 1.6.0 | Đạt, như 1.6.0 |
| TC-ISO-05 trình cài đặt | Đạt, trừ ô tên không gõ được tiếng Việt (đã sửa ở PR này) | Đạt |
| TC-ISO-03 cài không có mạng | Đạt (UEFI có Secure Boot) | Đạt (BIOS) |
| TC-ID-06 GRUB trên máy cài UEFI | Lần này **không đạt**, lỗi mới so với 1.6.0. Đã sửa, [chạy lại ngày 24/12: đạt](#cài-cạnh-ubuntu-và-xfce-cạnh-cinnamon-chạy-lại-ngày-2412) | Không thử, cùng gói `caramos-branding` |
| TC-ISO-09 thời gian khởi động | Không thử | Đạt, chênh chưa tới 0,2 giây |

**TC-ISO-02.**
- Cả sáu lần đều có menu USB mang tên CaramOS, logo đứng yên rồi logo chuyển động, desktop, giờ Việt Nam (+07). Cinnamon vào bằng tiếng Việt, Xfce bằng tiếng Anh, như 1.6.0.
- Secure Boot: `mokutil --sb-state` báo "SecureBoot enabled". Khi bật Secure Boot, chữ trong menu là font có sẵn của GRUB; 1.6.0 cũng vậy.
- "Compatibility mode" vào tới desktop. Trên Xfce, hình nền lúc này là hình khác với khi khởi động thường; 1.6.0 cũng vậy.
- "OEM install" mở trình cài đặt chế độ OEM, cùng cửa sổ và cùng chữ như 1.6.0.

**TC-ISO-05.**
- Mọi trang ghi CaramOS, không trang nào ghi Linux Mint. Trình cài đặt mang đúng số của bản dựng (`misc.py`: 1.6.0). Slide chạy bằng ngôn ngữ chọn ở trang đầu.
- Ổ có Ubuntu gần đầy (phân vùng 39 GB, đã dùng 28 GB): trang "Cài CaramOS bên cạnh Ubuntu" báo cần dọn thêm khoảng 10 GB và khóa nút "Cài đặt ngay" (hook 0250).
- "Thoát" hỏi lại một lần rồi về desktop. Chờ 20 giây không có cửa sổ báo lỗi.
- Trên desktop, "Tiếng Việt" gõ được trong Firefox và trình soạn thảo, Ctrl+Shift tắt rồi bật lại được.
- **Lỗi, đã sửa:** ô "Tên của bạn" trên Cinnamon ra "Nguyeenx Vawn Thuwr", Ctrl+Shift không có tác dụng. 1.6.0 cũng vậy, Xfce thì không. `im_switch.py` của Ubiquity xóa `GTK_IM_MODULE` mỗi lần đặt ngôn ngữ, GTK khi đó dùng bộ gõ `ibus` mà Cinnamon báo. Hook 0250 nay giữ bộ gõ của phiên. Chạy hook đó trong phiên chạy thử rồi mở trình cài đặt từ biểu tượng trên desktop thì gõ được "Nguyễn Văn Thử". **Chưa thử trên một ISO dựng có sẵn bản sửa.**
- **"CaramOS (English)":** trên cả hai bản, mới vào thì gõ ra chữ thường, bấm Ctrl+Shift một lần thì gõ được "Tiếng Việt". Trên Xfce đã cài hẳn một máy từ mục này: trình cài đặt và slide bằng tiếng Anh, máy cài xong dùng tiếng Anh, bộ gõ tắt sẵn ở cả tài khoản đầu và tài khoản tạo sau.
- Bật bằng Ctrl+Shift chỉ có tác dụng trong phiên đó, lần đăng nhập sau bộ gõ lại tắt sẵn. Muốn bật hẳn thì đổi trong cài đặt Fcitx; việc thay đổi này được giữ lại mới chỉ có test (`test_typing_off.py`), chưa thử trên máy.

**TC-ISO-03.** Cả hai bản cài xong, khởi động lại vào máy đã cài, đăng nhập thấy desktop CaramOS, màn chào mừng rồi trang chọn ứng dụng của App Center (báo chưa có mạng). Danh sách `caramos-*` bằng danh sách trong ISO: 7 gói ở Cinnamon, 8 gói ở Xfce, cùng số. `ubiquity` đã được gỡ.

**Cài UEFI có Secure Boot cạnh Ubuntu 24.04 (Cinnamon).** Menu khởi động có cả CaramOS và Ubuntu. Màn khởi động, màn đăng nhập và màn tắt máy đều của CaramOS.

- **TC-ID-06 không đạt:** `efibootmgr` không có mục "CaramOS". GRUB cài vào `EFI/ubuntu`, đè lên bản của Ubuntu.
- **Nguyên nhân:** `grub-install` đọc các file trong `/etc/default/grub.d` theo thứ tự của thư mục trên đĩa, không theo tên (thấy bằng `strace`). `50_linuxmint.cfg` bản gốc ghi `GRUB_DISTRIBUTOR="Ubuntu"`, `60_caramos.cfg` ghi "CaramOS", file nào đọc sau thì thắng. Thử trên 60 hệ thống file ext4 mới: "Ubuntu" thắng 32 lần. Vậy máy nào bị là do may rủi.
- **1.6.0 không bị**, vì cả hai chỗ đều ghi "CaramOS". Đã cài 1.6.0 theo cùng cách: có mục "CaramOS" đứng đầu, mục "Ubuntu" còn nguyên.
- **Cách sửa đề xuất cho `caramos-branding`:** chuyển hướng file của Mint sang một tên không có đuôi `.cfg` (`dpkg-divert --rename --divert /etc/default/grub.d/50_linuxmint.cfg.mint`). Đã thử tay trên máy vừa cài: cài lại `grub-efi-amd64-signed` tạo đúng một mục "CaramOS" đứng đầu; cài lại lần nữa và `update-grub` không thêm mục nào; `dpkg --verify` sạch. Máy 1.x được bàn giao cũng nhận `50_linuxmint.cfg` bản gốc nên có thể gặp cùng lỗi ở lần cập nhật GRUB sau đó; điều này suy từ mã, chưa thử.

**TC-ISO-09 (Xfce, 2 GB, 2 CPU).** Tính từ lúc bật máy tới dòng đầu tiên thanh tác vụ ghi ra, gồm cả 10 giây chờ của menu. Thanh tác vụ không ghi vào journal, nên lấy dòng đầu trong `~/.xsession-errors`. Máy dựng còn chạy việc khác nên không lúc nào có tải dưới 4 như kế hoạch muốn. Vì vậy số liệu chính là các cặp bật cùng một lúc, hai ISO chịu cùng một tải.

| Cặp | 1.6.0 (giây) | ISO mới (giây) | Tải của máy lúc bật |
|---|---|---|---|
| 1 | 46,6 | 46,5 | 35,2 |
| 2 | 38,6 | 38,5 | 26,6 |
| 3 | 32,1 | 32,5 | 13,6 |
| 4 | 31,4 | 30,5 | 6,0 |
| Trung vị | 35,4 | 35,5 | |

ISO mới chậm hơn chưa tới 0,2 giây, giới hạn là chậm hơn 5 giây: đạt. Đồng hồ máy ảo có thể lệch khoảng 1 giây.

Trước đó có ba lần bật xen kẽ, từng máy một: 1.6.0 46,3, 33,4, 48,2 giây; ISO mới 47,2, 40,2 giây, lần thứ ba của ISO mới không lấy được số. Các số này nhảy theo tải của máy (13 đến 31) nên không dùng để kết luận.

### Cài cạnh Ubuntu, và Xfce cạnh Cinnamon: chạy lại ngày 24/12

Giờ Việt Nam. ISO Cinnamon của lần chạy [51434560318](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318): commit `3a4588e81`, bản thử 13, sha256 `5ad37612…8bde41`. Các gói bên trong là `1.7.0~test13`, menu ghi "CaramOS 1.6.0.1" vì nhánh còn mang số đó.

**TC-ID-06: đạt.** Máy ảo UEFI bật Secure Boot, ổ 45 GB đã có Ubuntu 24.04.5. Cài bằng tay, tiếng Việt, có mạng, chọn "Cài CaramOS bên cạnh Ubuntu".

| Phải thấy | Đã thấy |
|---|---|
| `60_caramos.cfg` | Có `GRUB_DISTRIBUTOR="CaramOS"` và `GRUB_DISABLE_OS_PROBER=false`. Không file `.cfg` nào khác trong thư mục đặt `GRUB_DISTRIBUTOR` |
| File của Mint | Không còn `50_linuxmint.cfg`. `50_linuxmint.cfg.distrib` có md5 `3dacba81…ba05`, đúng md5 dpkg ghi |
| `efibootmgr` | Đúng một mục "CaramOS" (`EFI/caramos/shimx64.efi`), đứng đầu. Mục "Ubuntu" còn nguyên |
| `EFI/ubuntu` | Mọi file có cùng sha256 như trước khi cài, `EFI/BOOT` cũng vậy |
| Sau `update-grub`, rồi cài lại `grub-efi-amd64-signed` | Danh sách `efibootmgr` không đổi, `EFI/ubuntu` không đổi |
| Menu khởi động | "CaramOS 1.6.0.1 Cinnamon", "Ubuntu 24.04.5 LTS (24.04) (on /dev/vda1)", mỗi hệ thêm một mục "Advanced options" |
| Cả hai hệ khởi động | CaramOS và Ubuntu đều vào được từ menu này. Ubuntu cũng vào được bằng mục riêng của nó trong firmware |
| Logo | Có lúc bật máy và lúc tắt máy, rồi tới màn đăng nhập của CaramOS |

- Từ `3a4588e81` tới nhánh hiện nay không có thay đổi nào về GRUB hay `caramos-branding`, nên kết quả này còn đúng cho nhánh.
- **Trang chọn nơi ở tự chọn "Bangkok".** Để nguyên thì máy có `Asia/Bangkok` trong `/etc/timezone`, và `/etc/default/locale` có `LANG="vi_VN"` nhưng tám dòng `LC_*` là `th_TH.UTF-8`. `ec7e0827` sửa lỗi này, ISO ở trên chưa có nó.
- Lần bấm "Cài đặt ngay" đầu tiên báo "Unable to satisfy all constraints on the partition". Lỗi của ổ thử: ảnh Ubuntu được nới rộng mà bảng phân vùng chưa nới theo. Chạy `sgdisk -e` rồi cài lại thì xong.
- Lần bật máy thứ hai, menu chờ 30 giây. Đúng như CaramOS định: chưa ai đăng nhập đủ một phút thì lần trước chưa được tính là khởi động tốt. Đăng nhập xong thì trở lại 10 giây.

**Xfce cạnh Cinnamon: đạt với gói của nhánh, trên cả hai loại máy.**

| Máy | Trước khi có gói của nhánh | Với `~test95` dựng từ nhánh |
|---|---|---|
| CaramOS 1.6.0, tự cập nhật lên 1.6.0.1, rồi `apt install xfce4` | Thanh tác vụ của Xfce thiếu khay hệ thống và đồng hồ, cả ở tài khoản mới lẫn tài khoản đã dùng Cinnamon | Lần đăng nhập sau có lại thanh đủ món của Xfce. Tài khoản mới có ngay |
| Cài từ ISO ở trên, rồi `apt install xfce4` | Hỏng y như vậy | Như trên |

Cinnamon của các tài khoản đó giữ mọi cài đặt như trước khi cập nhật (thanh tác vụ, applet, theme, hình nền). Tài khoản vào Xfce trước rồi mới vào Cinnamon giống hệt tài khoản chưa từng vào Xfce.

**Ứng dụng cần mật khẩu trên Xfce (F2): lỗi có từ 1.6.0.1, plugin của nhánh sửa được.** Chạy trên máy Xfce 1.6.0.1. Nguồn phần mềm, Màn hình đăng nhập và Quản trị hệ thống, mở từ menu Start và từ thanh tác vụ:

| Plugin | Kết quả |
|---|---|
| `xfce4-caramos-plugin` 2.20.0, `xfce4-docklike-plugin` 0.4.2-0caramos2 (đã phát hành) | 0 trên 6 lần mở được. `pkexec` báo "Refusing to render service to dead parents" |
| 2.21.1 và 0.4.2-0caramos3 (dựng từ nhánh) | 6 trên 6 lần hiện ô mật khẩu; gõ mật khẩu thì cả ba mở |

- Máy tính bỏ túi, `htop` trong cửa sổ dòng lệnh, DOSBox Staging (Flatpak) và Firefox mở được từ cả hai chỗ, và vẫn mở khi thanh tác vụ khởi động lại.
- Menu chuột phải của desktop không có danh sách ứng dụng. Mục cần mật khẩu ở đó, "Mở với tư cách Root", chạy được cả trước khi sửa.
- **Chưa làm:** phần này trên máy cài từ ISO Xfce của lần chạy trên, vì ổ đĩa phòng thử hết chỗ.
- **Lỗi cũ, thấy thêm:** `xfce4-panel --restart` đôi khi làm mất hẳn thanh tác vụ: 2 trên 60 lần với plugin đã phát hành, 4 trên 60 với plugin của nhánh. Tiến trình mới khởi động khi tiến trình cũ còn giữ tên trên D-Bus, nên tưởng đã có thanh tác vụ và tự thoát. Có bản vá thử cho `xfce4-panel`: 0 trên 40 lần. Bản vá chưa vào nhánh.

### So máy cài từ ISO mới với máy cài từ 1.6.0 (Task 11, TC-ISO-04)

Chạy ngày 23/12/2026 trên một máy dựng có KVM. Bốn máy ảo cài tự động, mỗi máy BIOS, 4 GB RAM, 4 CPU, ổ 40 GB, không có card mạng. Trên mỗi máy: đăng nhập tài khoản đầu, tạo tài khoản thứ hai rồi đăng nhập, chụp màn hình ở 1366x768 và 1920x1080, chạy `qa_golden.py capture` bằng root.

- **Bên cũ: ISO 1.6.0 đã phát hành,** sha256 khớp bảng ở trên. Không cài từ bản mốc của Task 7, vì 1.6.0 là thứ người dùng đang có và danh sách gói của hai bản chỉ khác hai dòng. Hệ quả: những gì `caramos-ota` thay đổi trên nhánh sau 1.6.0 cũng hiện ra, mỗi chỗ có một luật ghi số PR.
- **Bên mới: ISO nén `lz4`,** Cinnamon dựng ở `f836d1c9`, Xfce ở `d1ce33e9`. Hai commit này chưa có #445 và chưa có 1.6.0.1 (#456).

| | Cinnamon | Xfce |
|---|---|---|
| `qa_golden.py diff` | mã thoát 0 | mã thoát 0 |
| Chỗ khác, đều có luật | 1581 | 1149 |
| File và thư mục được ghi, 1.6.0 rồi ISO mới | 8997, 8208 | 7692, 7361 |
| RAM đang dùng sau khi đăng nhập khoảng 110 giây, 1.6.0 rồi ISO mới | 899 MiB, 897 MiB | 695 MiB, 675 MiB |
| Dịch vụ lỗi trên máy mới | 0 | 0 |
| `apt-get -s autoremove` trên máy mới | không gỡ gì | không gỡ gì |
| Giá trị mặc định đọc bằng `gsettings` ở tài khoản chưa chọn gì (TC-DEF-01) | 48, đúng cả 48 | 35, đúng cả 35 |

**Luật dùng để so.** Gộp `golden-allow-2c.txt`, `golden-allow-2d.txt`, `golden-allow-2e.txt`, các danh sách riêng của từng bản, rồi luật của những gói mới hơn vì ISO dựng sau (`iso_image.py changes … --rules`, không lưu trong repo). 15 luật về khóa dconf của Cinnamon nằm trong `golden-allow-2d.txt` nhờ #455. Sau khi #455 merge đã so lại bằng đúng các danh sách trên nhánh, kết quả vẫn là 0. Từ vòng sửa sau lần duyệt, `qa_golden.py diff` so `enabled-applets` của Cinnamon mà không tính số chỗ của từng applet: Cinnamon đánh số lại các chỗ ở bên phải cho liền nhau, còn mất một applet, đổi thứ tự hay đổi số instance thì vẫn báo. Luật cho khóa này ở danh sách chung bị bỏ, nên Cinnamon còn 1581 chỗ khác. Trên Xfce, 1.6.0 còn khóa này từ các file dconf cũ, máy mới không có: luật nằm trong `golden-allow-2e-xfce.txt`, cạnh `next-applet-id`.

**Luật chỉ đúng cho cặp máy này,** không ghi vào danh sách. Lần so sau gặp lại thì xem theo cách dưới đây:

- **Xfce, bảy ảnh màn hình khác nhau 0,57 đến 1,25 %.** Hai icon App Center và Tệp tin trên desktop đổi chỗ cho nhau. Bỏ cột icon ra thì các ảnh chỉ còn khác 0,02 đến 0,31 %. Desktop xếp icon theo thứ tự file được ghi lên ổ, và thứ tự đó tùy ổ của từng máy: 20 hệ thống file ext4 mới cho thứ tự này 12 lần, thứ tự kia 8 lần. Tạo hai file theo thứ tự ngược lại thì hai icon đổi chỗ. 1.6.0 cũng vậy.
- **Xfce, `known-legacy-items` của khay ở tài khoản thứ hai** có thêm "networkmanager applet". Icon mạng của Mint hiện ra một thoáng rồi tự ẩn, khay có lúc kịp ghi tên nó. Khởi động lại nó 80 lần, nửa số lần lấy thiết lập từ schema, nửa từ dconf như 1.6.0: khay ghi tên nó một lần. Không ảnh nào có icon này.
- **Cinnamon, ảnh 1920x1080 của tài khoản thứ hai.** Máy 1.6.0 được chụp 2 giây sau khi đổi độ phân giải, lúc hình nền chưa kịp vẽ lại. Ảnh của tài khoản đầu thì bằng nhau.

**Nhìn bằng mắt** 25 cửa sổ trên Cinnamon và 35 trên Xfce, mở cùng một cách trên hai máy. Mọi chỗ khác đều nằm trong danh sách gửi anh ở PR của Task 11, có ảnh trước và sau. Hình nền, giao diện, bộ icon và con trỏ như 1.6.0 trên mọi ảnh.

- **Dòng 1 của 2d không xảy ra:** icon kiểu cũ trong khay vẫn 16 px, không thành 18 px. File khay đúng là đã trở lại cỡ của Mint, nhưng extension `caramos-look@caramos` của CaramOS Looks giữ 16 px, cả ở "CaramOS cổ điển". Đo bằng một chương trình vẽ icon theo cỡ mà khay đưa: 16 với cả hai file.
- **Chrome** (dòng 14 của 2c) chỉ thử bằng một file `.desktop` khai báo như Chrome, vì máy không có mạng. Việc cài Chrome thật từ App Center chưa thử.
- **TC-CIN-05:** kính lúp của menu Start và mũi tên của Thời tiết thấy rõ trên giao diện sáng và giao diện tối.
- **Mở cửa sổ Tệp tin thì taskbar hiện đúng icon Tệp tin** trên cả hai bản. Không cần thêm `nemo.desktop` vào các thư mục của việc 12 trong 2c.
- **Phiên `cinnamon2d`** lên được, Trình quản lý cập nhật không còn trong khay.

**ISO của nhánh sau khi có #445 và #456.** Hai ISO được dựng lại từ `d8e9f12c` và so file với ISO đã cài ở trên: ngoài file của các PR đã merge, chỉ có số phiên bản và changelog khác. `iso_image.py changes` và `files` so với 1.6.0 đều ra mã 0, sau khi thêm dòng còn thiếu cho `caramos-launcher` (#448) vào `expected-files.tsv`. Số phiên bản ở bốn chỗ (#456: menu GRUB, menu isolinux, tên đĩa, `/etc/caramos-release`) không có dòng: từ vòng sửa sau lần duyệt, `iso_image.py files` thay số `VERSION` của mỗi ISO bằng một chữ giữ chỗ rồi mới so bốn chỗ đó, nên mất mục "CaramOS (English)", tên đĩa thành "Linux Mint" hay sai `NAME` vẫn bị báo. Luật cho các file mới đã có trong danh sách của 2e, đọc từ ISO chứ chưa thấy trên máy cài. Các PR sau đó (#455, #458, #461, #462) chưa có trong ISO nào của lần so này.

**Thời gian khởi động của Cinnamon: chưa kết luận được bằng giây.** Bật xen kẽ phiên chạy thử của ISO 1.6.0 và ISO `d8e9f12c` (cùng nén `xz`, 4 GB, 4 CPU), sáu cặp, lấy giây thứ mấy thì Cinnamon bắt đầu chạy. Máy dựng lúc đó có tải từ 9 đến 57.

| Cặp | 1 | 2 | 3 | 4 | 5 | 6 | Trung vị |
|---|---|---|---|---|---|---|---|
| 1.6.0 (giây) | 33,3 | 19,3 | 16,9 | 45,9 | 25,7 | 21,8 | 23,7 |
| ISO mới (giây) | 29,6 | 19,1 | 26,1 | 47,2 | 53,2 | 37,3 | 33,5 |

Ở những lần chậm, mọi bước đều chậm theo cùng một mức, kể cả nhân Linux và `ldconfig.service` vốn giống nhau trên hai ISO. Vậy đó là do máy dựng bận. Chia cho thời gian của `ldconfig.service` trong cùng lần bật thì hai bên bằng nhau: trung vị 4,97 ở 1.6.0 và 4,67 ở ISO mới. Trên bốn máy đã cài, `systemd-analyze` báo Cinnamon 3,1 giây (1.6.0) và 3,9 giây (mới), Xfce 3,3 và 3,5 giây, mỗi máy đo một lần. Muốn có số chắc chắn cho Cinnamon thì đo trên máy thật hoặc lúc máy dựng rảnh; Xfce đã có số ở TC-ISO-09 phía trên.

**Cho lần so sau:** hai ISO khác số phiên bản, như 1.6.0 với 1.6.0.1, sẽ báo thêm ba dòng: `/etc/caramos-release` hai lần (loại `files` và `identity`) và menu GRUB (loại `boot`). Đã thử bằng cách sửa số trong bản ghi của máy Xfce. Ba dòng này cố ý không có luật, vì luật cho chúng thì mất luôn tên CaramOS cũng không ai biết. Xem ba dòng đó bằng mắt: chỉ con số được khác.

**Thêm ngày 24/12/2026, cho lần so trên ISO của commit chốt (Task 16).** Đối chiếu code đã merge sau `f836d1c9` và `d1ce33e9` với bản ghi của hai máy ở trên: lần so sau sẽ báo thêm đúng 13 file, giống nhau ở hai bản. Cả 13 luật đã vào `golden-allow-2e.txt`. 11 luật ghi số PR (#469, #478, #479), hai luật của CaramOS Looks ghi số commit (`4e779c41`) vì thay đổi đó chưa có PR. `expected-files.tsv` thêm một dòng cho `ubi-timezone.py` của trình cài đặt (hook 0250 vừa sửa file này). File này bớt mười dòng của `xfce4-caramos-plugin`: gói lên 2.21.1 thì số phiên bản đã giải thích các file đó, giữ dòng lại thì lần so của bản Xfce báo lỗi. Các luật này đọc từ code, chưa thấy trên máy cài. Sửa thử bản ghi cũ theo code mới rồi so: mã 0 ở cả hai bản.

### Trình cài đặt: Thoát, chữ cảnh báo và múi giờ

Chạy ngày 24/12/2026 trên ISO N=14 (Cinnamon và Xfce), trong phiên chạy thử đã chạy đúng code của hook 0250 ở nhánh `caramos-1.7-iso-quit`. Bốn chỗ sửa được xem: cài tiếng Anh ở Việt Nam ra định dạng Việt Nam (`fa2c3c70`), chữ cảnh báo đọc được trên nền tối (`96b1b7d0`), câu hỏi dừng có hai nút khác nhau (`f9d83a73`), bấm "Thoát" ở trang bàn phím không hiện cửa sổ lỗi (`11b3a47e`). Cả bốn vào được 1.7.0. Báo cáo đầy đủ và hình nằm ngoài repo, ở `plan-small/iso-quit-report.md` và `plan-small/iso-quit-shots/`.

- **Thoát.** Bản tiếng Việt hỏi "Dừng cài đặt?", hai nút "Cài tiếp" và "Dừng cài đặt". Bản tiếng Anh giữ nguyên. Đã bấm "Thoát" ở mọi trang có nút này (ngôn ngữ, bàn phím, codec, kiểu cài đặt, "Vài thứ khác", cài cạnh hệ điều hành có sẵn), bằng tiếng Việt và tiếng Anh trên Cinnamon, ở trang ngôn ngữ và bàn phím trên Xfce. Lần nào cũng về desktop, không có cửa sổ lỗi, mở lại cài bình thường. Sau khi thoát không còn ổ nào gắn vào `/target`. Trang múi giờ và trang tài khoản không có nút "Thoát", vì lúc đó máy đã bắt đầu chép file.
- **Chữ cảnh báo.** Dòng "Cảnh báo:" ở trang kiểu cài đặt và các lỗi ở trang tài khoản đọc rõ trên nền tối (Cinnamon) lẫn nền sáng (Xfce).
- **Múi giờ.** Khi trang dò vị trí trả lời "Việt Nam, Bangkok" (dùng câu trả lời giả, vì hôm nay dịch vụ thật đã trả lời Hồ Chí Minh), bản cài tiếng Anh chọn sẵn Hồ Chí Minh. Máy cài xong: `Asia/Ho_Chi_Minh`, tiếng Anh, định dạng `vi_VN`, giờ đúng. Khi trả lời là Thái Lan thì giữ Bangkok. Chọn tay Kamchatka trên bản đồ thì máy cài xong theo đúng Kamchatka.
- **Lỗi tìm thấy và đã sửa: cài đặt đứng ở "Configuring target system".** Lần cài tiếng Anh đứng 9 phút và sẽ đứng mãi. Nguyên nhân là script `50caramos_root_label` của mình (có từ 1.5.1) để `sfdisk` in chữ vào kênh Ubiquity dùng để nói chuyện với debconf. Sửa ở `6f7a1b49`, có test. Sau khi sửa, cài một lần tiếng Việt (Xfce) và một lần tiếng Anh (Cinnamon), cả hai chạy hết không cần ai đụng tay, khởi động và đăng nhập được.

**Lỗi nhỏ và chỗ chưa xem, để sau 1.7.0 (anh đồng ý 24/12):**

- Cài tiếng Anh ở Việt Nam thì số viết dấu phẩy thập phân (định dạng `vi_VN`). Đây là luật của Ubiquity.
- Mức mật khẩu "Tạm được" vẫn màu cam đậm của Ubiquity, trên nền sáng hơi khó đọc.
- Cài bằng tiếng Việt từ Thái Lan thì chọn sẵn Hồ Chí Minh (chỗ sửa cũ của 1.7.0). Bản đồ đổi được.
- Sau khi thoát ở trang ngôn ngữ, bàn phím, codec, log của trình cài đặt có một dòng lỗi đã được bắt. Người dùng không thấy gì.
- Chưa chạy: "Thoát" ở trang codec, kiểu cài đặt, "Vài thứ khác" của Xfce, Xfce bằng tiếng Anh, câu trả lời Campuchia. Hai bản dùng cùng trình cài đặt và cùng hook.

### Tập một bản sửa nóng theo danh sách 1.7.x (TC-REL-01, Task 16 bước 3)

Ngày 24/12/2026, giờ Việt Nam, trong một clone nháp của nhánh. Trước hết giả như 1.7.0 đã ra. Rồi làm bản sửa nóng 1.7.0.1: màn hình bản Xfce tối sau 20 phút thay vì 15, gồm một file mặc định, một migration có `superseded_by_package` và test của nó. Không push, không tải gì lên, không dùng khóa ký thật. Launchpad, GitHub, trang CaramOS, `dput`, `git push` và khóa ký là bản giả; `make source` và mọi phép kiểm khác là thật.

| Bước | Lệnh chạy | Kết quả |
|---|---|---|
| 1. Sửa gói | dưới 1 giây (thay đổi viết sẵn) | Commit được. Thiếu tên migration trong test và trong `inventory.md` (lỗi 1) |
| 2. Chạy test | 322 giây trên máy mạnh; chia hai nửa chạy cùng lúc: 238 giây | 1515 test, 1 lỗi (lỗi 2), sửa xong thì không còn lỗi. `lp-build` không chạy: container của nó không giới hạn bộ nhớ, và job "dựng như Launchpad" của PR làm đúng việc này |
| 3. Đóng số, ghi chú | 2 giây | `prepare-release`, `release-history`, `check-release` đều qua |
| 4. Bảng adoption, PR | bảng: 33 phút trên laptop đang bận (`--jobs 2`), mã 0; `--check-inputs`: 2 giây | Không mở PR |
| 5. PPA thử | 26 giây, cộng 33 phút chờ giả | `caramos-desktop` rồi `caramos-ota`, không hỏi câu nào |
| 6. Kiểm trên VM | | Không làm: việc này không được dùng máy ảo |
| 7. Gắn tag | 4 giây | Một câu hỏi (gõ lại số). Tag `ota-1.7.0.1` chỉ có trong clone nháp |
| 8. PPA chính, `--check-only` | 2 giây | "Nothing stands in the way", không gửi gì |
| 9, 10 | | Không áp dụng cho bản sửa nóng |
| 11, 12. Landing, ghi chú | | Không làm: hai bước này đưa nội dung ra ngoài |

**Số bước.** Cả danh sách: 12, so với 15 của 1.6.x. Bản sửa nóng thường: 10, so với 14. Danh sách 1.7.x ngắn hơn, M1 mục 2 đạt. Đếm từng bước ở [gates.md](gates.md), "Đếm bước phát hành".

**Thời gian của người, từ đầu tới lúc gói nằm trên PPA thử: ước 15 phút, chưa đo.** Đọc phần đầu và bước 1 tới 5 hết khoảng 5 phút (807 chữ, 150 chữ một phút). Gõ lệnh và sửa file mặc định khoảng 3 phút. Viết ghi chú hai thứ tiếng và mở PR khoảng 7 phút. Thay đổi nào còn cần migration cho máy 1.x thì thêm khoảng 10 tới 15 phút, tức sát mức 30 phút của M1 mục 4. Người thật bấm giờ khi tải cả bộ lên PPA thử (GĐ4a, Task 10b). Danh sách 1.6.x chưa ai bấm giờ, nên chỉ so được số bước, không so được số phút.

**Lỗi tìm ra, đã sửa trong PR này:**

1. **Bước 1 không nói migration mới còn phải ghi tên ở đâu.** Làm đúng theo trang thì check của PR đỏ ở `test_migration_registry`, `test_migration_runner`, `test_migration_desktops` và `test_inventory_migrations`. Nay bước 1 và "Checklist migration mới" trong `MIGRATIONS.md` ghi đủ.
2. **Bản sửa nóng đầu tiên sau 1.7.0 sẽ có PR đỏ.** `test_identity.py` ghi cứng số 1.7.0.1 làm "số khác với số của gói". Khi gói mang đúng số đó thì không file nào phải viết lại, và test báo lỗi. Test nay dùng số 99.0.
3. **Bước 4 không nói cách biết bảng adoption có phải viết lại không.** `adoption_tables.py --check-inputs` trả lời trong vài giây, không cần Docker. Nay có trong trang.

### Bảng ký GĐ2 (Task 16)

Điền lúc 24/12/2026, 05:00 giờ Việt Nam. **Chưa ký được.** Trong 88 case của hàng GĐ2 ([qa.md](../qa.md), mục 6), 62 case đạt, 10 case đạt nhưng phải làm lại trên commit chốt, 16 case còn chờ. Commit chốt chưa có; có rồi thì điền số và lần chạy của nó.

- **Link CI** là của `3a4588e81`. Có commit chốt thì chạy `t16-links.py <commit> --refs` (ở `~/caramos-dev/caramos-1.7/plan-2e/`, ngoài repo) rồi thay cụm link ở cuối bảng.
- **"Máy C", "máy X"** là máy Cinnamon và Xfce cài từ ISO dựng ở `49ec0e42` (~test11), do job 2e-13b chạy các Task 13 tới 15. Biên bản của job đó ở mục [Cổng GĐ2 trên máy cài từ ISO](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315); các dòng PKG-09, PKG-10, CIN-03, CIN-04, ISO-05, ISO-09, PERF-01, PERF-04, REG-02, REG-05, REG-07, REG-10 và REG-13 đã sửa theo biên bản đó lúc 08:00.
- **"Đạt, làm lại":** kết quả đã đạt, nhưng code liên quan đổi sau `49ec0e42`, nên theo bước 1 của Task 16 phải chạy lại trên commit chốt.
- **"Chờ":** cột cuối ghi chờ gì.

| Case | Mức | Kết quả | Bằng chứng | Còn chờ, ghi chú |
|---|---|---|---|---|
| PKG-01 | P0 | đạt | [dựng như Launchpad][ci-nguồn] | – |
| PKG-03 | P0 | đạt | [dựng như Launchpad][ci-nguồn] | – |
| PKG-04 | P0 | đạt | [gói 2/2][ci-gói-2], `test_above_caramos_ota_1_6` báo `ok` | – |
| PKG-06 | P0 | đạt | [gói 1/2][ci-gói-1], [piuparts][ci-piuparts] | – |
| PKG-07 | P0 | đạt | [gói 2/2][ci-gói-2], [dựng như Launchpad][ci-nguồn] | – |
| PKG-09 | P0 | **làm lại trên ~test14** | [biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315): máy X đạt ở ~test11 (gỡ hết, khởi động như Mint, cài lại thành CaramOS); máy C trượt ở ~test11: sau khi gỡ, panel Cinnamon không có menu Start | lỗi của máy C đã sửa ở #479 (`50-accounts.postrm` của `caramos-settings-cinnamon`); xem lại cả hai bản trên ~test14 |
| PKG-10 | P0 | đạt | [biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315): máy C, X ở ~test11, gỡ gói tổng rồi `caramos-ota --check` chạy được | – |
| PKG-11 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| PKG-12 | P1 | đạt | [gói 2/2][ci-gói-2] | – |
| PKG-13 | P0 | đạt | [tools/release][ci-tools] | – |
| PKG-14 | P0 | đạt | [gói 1/2][ci-gói-1], [caramos-ota][ci-ota] | 33 hình anh đã đồng ý ngày 23/12, sẽ thay sau |
| MS-01 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-02 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-03 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-04 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-05 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-06 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-07 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-08 | P0 | đạt | [gói 1/2][ci-gói-1], [gói 2/2][ci-gói-2] | – |
| MS-09 | P0 | đạt | [gói 1/2][ci-gói-1], [gói 2/2][ci-gói-2] | – |
| MS-10 | P0 | đạt | [gói 1/2][ci-gói-1], [gói 2/2][ci-gói-2], [cắt ngang dpkg][ci-cắt] | – |
| MS-11 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-12 | P0 | đạt | [gói 2/2][ci-gói-2]; máy C, X (cùng ISO-08) | – |
| MS-13 | P0 | đạt | [gói 2/2][ci-gói-2], [caramos-ota][ci-ota] | – |
| MS-14 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-15 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-16 | P0 | đạt | [tools][ci-tools], [viết lại mọi bảng][ci-bảng] | thêm ISO 1.7.0 vào bảng sau khi gắn tag |
| MS-17 | P0 | đạt | [piuparts][ci-piuparts] | – |
| MS-18 | P0 | đạt | [gói 1/2][ci-gói-1], [gói 2/2][ci-gói-2] | – |
| MS-19 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| MS-20 | P0 | đạt | [gói 1/2][ci-gói-1], [gói 2/2][ci-gói-2], [cắt ngang dpkg][ci-cắt] | – |
| MS-21 | P0 | đạt | [gói 2/2][ci-gói-2] | – |
| DEF-01 | P0 | đạt | máy C, X: 48 và 21 khóa, khóa nào cũng thắng; [Task 11](#so-máy-cài-từ-iso-mới-với-máy-cài-từ-160-task-11-tc-iso-04) | – |
| DEF-02 | P0 | đạt, làm lại | máy C, lần thứ ba | nhóm g07, vì `4e779c41` sửa CaramOS Looks trên máy có Xfce cạnh Cinnamon. Hai lần đầu hỏng do phòng thử; lần đạt dùng `xfdesktop4` của Ubuntu, chưa phải bản trên PPA của CaramOS |
| DEF-05 | P0 | đạt, làm lại | máy C, cả phiên Software Rendering | nhóm g03, vì #469 sửa mục tự chạy của Fcitx |
| DEF-06 | P0 | đạt | máy X | – |
| DEF-07 | P1 | đạt | máy C, X | – |
| DEF-08 | P1 | đạt | máy C, X | – |
| DEF-09 | P0 | đạt | máy C, X, trước và sau khi khởi động lại; [gói 1/2][ci-gói-1] | – |
| DEF-10 | P0 | đạt | máy C, X | – |
| ID-01 | P0 | đạt | máy C, X | – |
| ID-02 | P0 | đạt | máy C, X | đúng là 6 chuyển hướng, không phải 5: thêm file GRUB của ID-06 |
| ID-03 | P0 | đạt | máy C, X | – |
| ID-04 | P0 | đạt | máy C | – |
| ID-06 | P0 | đạt | [chạy lại ngày 24/12](#cài-cạnh-ubuntu-và-xfce-cạnh-cinnamon-chạy-lại-ngày-2412), ISO của `3a4588e81` | trượt ở `63398470`, sửa ở #462 |
| ID-07 | P1 | đạt | máy C, X | – |
| ID-08 | P0 | **chờ** | chạy tay 23/12, mã 0 ([So bản gốc mỗi ngày](#so-bản-gốc-mỗi-ngày-tc-id-08)) | `original-copies.yml` chưa có trên `main` nên chưa từng chạy hằng ngày; cần một PR nhỏ vào `main` |
| CIN-01 | P0 | đạt | [lần chạy 23/12][ngày-bản-vá] | lúc ký phải có lần chạy mới, không quá một ngày |
| CIN-02 | P0 | đạt | máy C: nút, chấm, số cửa sổ, khay, tên hình nền; ô mật khẩu chỉ hiện dấu chấm (H-1200) | – |
| CIN-03 | P0 | đạt | [biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315): máy C, Cinnamon dựng lại cùng file, 10 file vá vẫn là của CaramOS (gói ~test11) | – |
| CIN-04 | P0 | đạt | [biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315): máy C, file khay đổi thì để bản Mint, nhật ký ghi lý do, desktop chạy (gói ~test11) | – |
| CIN-05 | P1 | đạt | máy C: kính lúp trên nền sáng và nền tối, "Tất cả ứng dụng", ba link tiếng Việt; Thời tiết: [Task 11](#so-máy-cài-từ-iso-mới-với-máy-cài-từ-160-task-11-tc-iso-04) | – |
| RUN-01 | P0 | đạt, làm lại | máy C, X, ba tài khoản mỗi máy | nhóm g03, vì #479 sửa bộ chạy theo tài khoản |
| RUN-09 | P0 | đạt, làm lại | máy C, X | nhóm g03, cùng lý do |
| RUN-10 | P1 | đạt, làm lại | máy C, X: 0 tới 2 mili giây, không gọi Python | nhóm g03, cùng lý do |
| RUN-15 | P0 | đạt, làm lại | máy C, X | nhóm g10, vì #478 sửa phần cập nhật |
| OTA-05 | P0 | đạt, làm lại | máy C, X, năm gói từ ~test11 lên ~test12, từ trang giả của phòng thử | nhóm g10, vì #478 sửa phần cập nhật |
| ISO-01 | P0 | đạt | [Cinnamon][ci-iso-c], [Xfce][ci-iso-x] | – |
| ISO-02 | P0 | đạt | [Task 12](#khởi-động-phiên-chạy-thử-và-trình-cài-đặt-task-12) | – |
| ISO-03 | P0 | đạt | [Task 12](#khởi-động-phiên-chạy-thử-và-trình-cài-đặt-task-12) | – |
| ISO-04 | P0 | **chờ** | đạt ở `f836d1c9` và `d1ce33e9`: [Task 11](#so-máy-cài-từ-iso-mới-với-máy-cài-từ-160-task-11-tc-iso-04) | làm lại trên ISO của commit chốt |
| ISO-05 | P0 | **chờ** | [Task 12](#khởi-động-phiên-chạy-thử-và-trình-cài-đặt-task-12); ô "Tên của bạn" gõ được tiếng Việt trên cả hai bản (ISO ở `49ec0e42`); bản cài bằng tiếng Anh ở ~test11: máy và các trang đầu bằng tiếng Anh, bộ gõ tắt sẵn ở cả hai tài khoản ([biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315)) | Ctrl+Shift trong máy cài bằng tiếng Anh: cửa sổ thử của phòng thử không qua Fcitx, trong xed thì Ctrl+Shift bật và gõ được "tiếng việt"; xem lại trên ~test14 bằng chương trình thật. Trang múi giờ có mạng trên ISO của commit chốt |
| ISO-06 | P1 | đạt | [Cinnamon][ci-iso-c], [Xfce][ci-iso-x], bước kiểm ảnh | – |
| ISO-07 | P1 | đạt | Cinnamon 2.904.163.613 byte (nhỏ hơn 1.6.0 2,9 %), Xfce 2.857.047.154 byte (nhỏ hơn 0,7 %) | cỡ của file nén trên GitHub, gần bằng cỡ ISO |
| ISO-08 | P0 | **chờ** | đạt ở `49ec0e42`: máy C, X, 99 migration đã có gói thay, không bước nào chạy | làm lại trên ISO của commit chốt |
| ISO-09 | P2 | đạt | Xfce: [Task 12](#khởi-động-phiên-chạy-thử-và-trình-cài-đặt-task-12) | Cinnamon chưa đo: máy dựng không lúc nào rảnh trong job 2e-13b; P2, không chặn ký |
| APP-01 | P0 | đạt | [App Center][ci-app-center] | – |
| PERF-01 | P0 | **chờ** | đo một lần trên máy 4 GB: không tăng (Task 11) | máy 2 GB, ba lần mỗi ISO: nhóm g09 chưa chạy trong job 2e-13b (phải chạy một mình, máy dựng luôn bận); làm trên ~test14 |
| PERF-04 | P1 | **chờ** | – | nhóm g09 chưa chạy trong job 2e-13b; làm trên ~test14 |
| REL-01 | P0 | **chờ** | danh sách ngắn hơn và lần tập bản sửa nóng ở trên | thời gian của người ở lần tải thật lên PPA thử, dưới 30 phút (GĐ4a, Task 10b) |
| REL-05 | P0 | đạt | [caramos-ota][ci-ota], [tools][ci-tools] | – |
| REG-01 | P0 | đạt, làm lại | máy C, X: khay, Terminal, Firefox, LibreOffice | nhóm g08, vì #469 sửa mục tự chạy của Fcitx |
| REG-02 | P0 | **chờ** | máy C, X: mở được, kiểm được, báo đã mới nhất; ~test11 lên ~test12 xong trong hai phút ([biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315)) | thông báo có bản mới chưa thấy trong ảnh (ảnh chụp sau đó chỉ có câu hỏi giao diện); xem lại trên ~test14 |
| REG-03 | P0 | đạt, làm lại | biên bản `vm-xfce1`, phần C (máy 1.6.0 đổi sang gói) | xem lại trên máy X, vì #479 sửa chiều cao của Control Center |
| REG-04 | P0 | đạt | biên bản `vm-cin1` và `vm-xfce1`, phần C | – |
| REG-05 | P0 | **chờ** | Cinnamon: biên bản `vm-cin1` | Xfce ở ~test11: lần bấm Super+V đầu chỉ hiện thông báo "Đã bật lịch sử clipboard", chưa thấy danh sách; xem lại trên ~test14 |
| REG-06 | P0 | đạt, làm lại | biên bản `vm-cin1` và `vm-xfce1`, phần C | xem lại trên máy X, vì `xfce4-caramos-plugin` 2.21.1 đổi cách menu Start mở ứng dụng |
| REG-07 | P0 | **chờ** | – | máy X ở ~test11: chụp hai lần, chưa thấy menu chuột phải trong ảnh (lỗi cách bấm của script, chưa sửa); xem lại trên ~test14 |
| REG-08 | P0 | đạt | máy C, X | – |
| REG-09 | P0 | đạt | máy C, X: mở bằng LibreOffice | – |
| REG-10 | P0 | **làm lại trên ~test14** | máy C ở ~test11: tối ở phút 15, khóa ở phút 25: đạt; máy X ở ~test11: **trượt**, tối ở phút 10, khóa ở phút 25; cùng máy với bốn khóa `dpms` đặt 15: tối ở phút 15, khóa ở phút 30 ([biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315)) | Xfce đã sửa (`72a91f03`, có trong ~test14); đo lại trên ISO ~test14 |
| REG-11 | P0 | đạt | máy C, X | – |
| REG-12 | P0 | đạt | máy C, X | – |
| REG-13 | P0 | đạt một phần | máy C, X ở ~test11, tài khoản mới hai: hình nền Indigo Night, panel, theme và chữ của CaramOS sau cửa sổ chào mừng ([biên bản 2e-13b](#cổng-gđ2-trên-máy-cài-từ-iso-task-1315)) | con trỏ không có trong ảnh; xem lại trên ~test14 |
| REG-14 | P0 | đạt | máy C, X, từ trang giả của phòng thử | – |
| REG-15 | P0 | đạt | máy C, X | – |
| REG-16 | P0 | đạt | máy C | – |
| REG-17 | P0 | đạt | máy C | chữ dưới biểu tượng desktop đọc được nhưng độ tương phản yếu trên hình nền Sage Mist, nên nhìn lại trên màn hình thật |

[ci-nguồn]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905/job/158913028235
[ci-gói-1]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905/job/158913028590
[ci-gói-2]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905/job/158913028345
[ci-ota]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905/job/158913028361
[ci-tools]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905/job/158913028263
[ci-piuparts]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427940289/job/158913028207
[ci-cắt]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939935/job/158913026554
[ci-bảng]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939949/job/158913026518
[ci-app-center]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905/job/158913144648
[ci-iso-c]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318/job/158935894586
[ci-iso-x]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318/job/158935895138
[ngày-bản-vá]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427997479
[ngày-dựng-lại]: https://github.com/VN-Linux-Family/CaramOS/actions/runs/51279383560

**Việc phải làm trước khi ký,** ngoài những gì job 2e-13b đang chạy:

1. Chốt commit, dựng hai ISO nén `xz`, chạy lại `t16-links.py`.
2. Làm lại ISO-04 và ISO-08 trên hai ISO đó, rồi các case "đạt, làm lại", REG-10 trên Xfce và trang múi giờ của ISO-05.
3. ID-08: đưa `original-copies.yml` lên `main` bằng một PR nhỏ, rồi có một lần chạy hằng ngày xanh.
4. Đưa biên bản của job 2e-13b vào repo và sửa các dòng "chờ" ở trên theo nó.

#### Cần anh quyết: P1 chưa đạt

P1 chưa đạt thì anh đồng ý mới được bỏ qua. Trong chín case P1 của hàng này (PKG-12, ID-07, CIN-05, DEF-07, DEF-08, RUN-10, ISO-06, ISO-07, PERF-04), tám case đã đạt nên không cần hỏi (RUN-10 còn làm lại trên commit chốt). Còn một:

| Câu hỏi | Các cách | Tôi khuyên | Nếu anh chọn khác |
|---|---|---|---|
| **PERF-04.** Lần đăng nhập đầu tiên của một tài khoản mới có chậm hơn 1.6.0 quá 1 giây không? Chưa đo xong. Nếu chậm hơn, người dùng thấy màn hình chờ lâu hơn một chút, đúng một lần cho mỗi tài khoản. Phần do CaramOS thêm vào đo được 0 tới 2 mili giây | a) đợi số đo rồi mới ký; b) ký luôn, đo sau | **a.** Máy ảo đang chạy sẵn, số đo có trong cùng đợt. Đo ra dưới 1 giây thì câu hỏi này bỏ. Đo ra quá 1 giây thì tôi hỏi lại, kèm con số | b: ký sớm hơn, nhưng nếu máy chậm đi thật thì tới 1.7.0 mới biết |

### Cổng GĐ2 trên máy cài từ ISO (Task 13–15)

Chạy từ tối 23/12 tới sáng 24/12/2026, giờ Việt Nam, trong phòng thử trên máy dựng. Job dừng lúc 07:40 theo lệnh của controller, để lấy máy cho lần chạy cuối trên ~test14, nên không phải nhóm nào cũng chạy xong. Mọi kết quả dưới đây là của **bản dựng ~test11** (hai ISO dựng ở `49ec0e42`), trừ chỗ ghi ~test12 (các gói bản thử 12 do phòng thử dựng, cài lên máy ~test11 qua PPA giả).

- **Máy:** máy C (Cinnamon) và máy X (Xfce) cài từ hai ISO đó, máy E cài từ mục "CaramOS (English)" của ISO Cinnamon. Ba đĩa gốc cài không cần tay người, giữ lại sau job.
- **Bản giả:** PPA của CaramOS và trang CaramOS là bản giả trong phòng thử (hai trạng thái, có và không có ~test12). Chưa tải lên PPA thử thật, chưa chạy trên máy thật hay phòng máy trường học: các việc này để lúc phát hành.
- **Script của cổng** nằm ngoài repo (`plan-2e/gate/`). Lỗi của script đã sửa trong lúc chạy và ghi ở báo cáo của job; dòng nào trượt vì script thì đã chạy lại, hoặc chấm lại từ cùng dữ liệu sau khi sửa phép kiểm (có test trước).

**Gói `caramos-*` trên máy vừa cài (~test11):**

| Gói | Máy C | Máy X |
|---|---|---|
| caramos-app-center | 1.4.4 | 1.4.4 |
| caramos-artwork | 0.1 | 0.1 |
| caramos-branding | 1.7.0~test11-0caramos1 | 1.7.0~test11-0caramos1 |
| caramos-desktop-cinnamon / -xfce | 1.7.0~test11-0caramos1 | 1.7.0~test11-0caramos1 |
| caramos-ota | 1.7.0~test11-0caramos1 | 1.7.0~test11-0caramos1 |
| caramos-settings-common | 1.7.0~test11-0caramos1 | 1.7.0~test11-0caramos1 |
| caramos-settings-cinnamon / -xfce | 1.7.0~test11-0caramos1 | 1.7.0~test11-0caramos1 |
| caramos-gtk-trim | – | 1.0.0 |
| xfce4-caramos-plugin | – | 2.21.0 |
| fcitx5 | 5.1.7-1build3+caramos2 | 5.1.7-1build3+caramos2 |
| fcitx5-lotus | 7.1.1-1 | 7.1.1-1 |

Sau nhóm g10, năm gói `caramos-branding`, `caramos-desktop-*`, `caramos-ota`, `caramos-settings-common`, `caramos-settings-*` lên `1.7.0~test12-0caramos1`.

**Kết quả theo nhóm** (C / X; "đạt" là đạt trên ~test11 nếu không ghi khác):

| Nhóm | Case | Kết quả |
|---|---|---|
| ISO, trước khi cài | so ISO mới với bản mốc | đạt cả hai: khác bản mốc chỉ ở số của caramos-ota, ở Xfce thêm `fcitx5` +caramos2; tên trong menu khởi động đọc từ file của ISO là "CaramOS 1.6.0.1" |
| ISO, trước khi cài | ô "Tên của bạn" trong trình cài đặt (quyết định 70) | đạt cả hai: gõ ra "Nguyễn Văn Thử", Ctrl+Shift tắt được |
| g02 máy mới | ISO-08, DEF-09, ID-01, ID-02 (6 chuyển hướng), ID-03, ID-04, ID-07, DEF-08, DEF-10 | đạt / đạt |
| g03 tài khoản | DEF-01, DEF-05, DEF-06, DEF-07, DEF-08, RUN-01, RUN-09, RUN-10, màn đăng nhập | đạt / đạt |
| g04 CaramOS Looks | chào mừng, câu hỏi giao diện, kiểu Windows, "CaramOS cổ điển", kiểu mặc định, giữ sau lần đăng nhập sau; góc nóng (X) | đạt / đạt |
| g06 Cinnamon | CIN-02 (khay 16 px), CIN-02 ô mật khẩu (H-1200), CIN-03, CIN-05 | đạt / – |
| g07 hai desktop | DEF-02 | đạt / – (Xfce cài thêm bằng `xfdesktop4` của Ubuntu) |
| g08 hồi quy | REG-01, 08, 09, 11, 12, 14, 15, 16, 17 | đạt / đạt (REG-16, 17 chỉ ở C) |
| g08 hồi quy | REG-05, REG-07 | – / chưa thấy (xem "Còn phải xem lại") |
| g15 khóa màn hình | REG-10 | đạt (tối 15, khóa 25) / **trượt** (tối 10, khóa 25) |
| g10 cập nhật | OTA-05, RUN-15, mô phỏng T15-1 (5 trên 5 gói) | đạt / đạt, ~test11 lên ~test12 |
| g11 Cinnamon cập nhật | CIN-03, CIN-04 | đạt / – |
| g12 từng gói một | T15-4, xuôi và ngược thứ tự, mỗi bước khởi động lại | đạt / đạt, gói ~test12 |
| g13 gỡ và cài lại | PKG-10 | đạt / đạt |
| g13 gỡ và cài lại | PKG-09 | **trượt** / đạt |
| g05 tiếng Anh | máy và trang đầu bằng tiếng Anh, file, ngôn ngữ, bộ gõ tắt sẵn ở cả hai tài khoản | máy E: đạt |
| g05 tiếng Anh | Ctrl+Shift bật bộ gõ; còn bật ở lần đăng nhập sau | máy E: chưa kết luận (xem dưới) |

**Phát hiện:**

1. **Xfce khóa màn hình sớm hơn lời hứa (REG-10, trượt trên ~test11).** Màn hình tối ở phút 10 và tắt ở phút 15, light-locker khóa ở phút 25. Migration `20261125130000` hứa tối 15 phút, khóa 30 phút. Nguyên nhân: `xfce4-power-manager.xml` của `caramos-settings-xfce` không đặt bốn khóa `dpms`, nên dùng số của Xfce. 1.6.0 cũng vậy. Thử trên máy X với bốn khóa đặt 15 thì tối ở phút 15, khóa ở phút 30. Đã sửa trên nhánh chung (`72a91f03`, có trong ~test14).
2. **Gỡ hết gói trên Cinnamon thì panel không còn menu Start (PKG-09, trượt trên ~test12).** Mỗi tài khoản giữ `enabled-applets` của riêng mình, có `Cinnamenu@json` và `caramos-printers@caramos`, hai applet đi theo gói. Xfce không bị vì có `50-accounts.postrm`. Đã sửa ở #479 (`50-accounts.postrm` của `caramos-settings-cinnamon`). Xem lại trên ~test14.
3. **Desktop Xfce còn tiếng Anh trong phiên tiếng Việt.** Biểu tượng "Trash" và cửa sổ cài đặt desktop bằng tiếng Anh. Bản dịch tiếng Việt trong `xfdesktop4` 4.18.1-1build3+caramos1 có "Home" nhưng không có "Trash" và "File System". Lỗi này đã có từ trước 1.7.0. Cách sửa nhỏ nhất: thêm các câu đó vào `vi.po` của `packages/xfdesktop4`. Chưa làm.
4. **Trình chọn hình nền của Xfce (#465, M6).** Thư mục "CaramOS" hiện 5 hình nền, mỗi hình một lần. Hình mặc định chỉ hiện hai lần nếu người dùng tự chọn `/usr/share/backgrounds/caramos`. Cách sửa nhỏ nhất: đưa `default.png` ra `/usr/share/backgrounds/caramos-default.png`, như Task 11 đề xuất. Chưa làm.
5. **Gỡ rồi cài lại bằng gói tổng (ghi lại, không phải lỗi của gói).** Bốn gói `caramos-branding`, `caramos-ota`, `caramos-settings-common`, `caramos-settings-*` được cài thành phụ thuộc tự động, không phải "manual" như trên ISO. Hướng dẫn quay lại CaramOS nên ghi tên các gói đó trong lệnh `apt install`.
6. **Nhỏ:** chữ dưới biểu tượng desktop trên hình nền Sage Mist đọc được nhưng tương phản yếu (REG-17). "Document Scanner" còn tiếng Anh. Thông báo mạng của `network-manager-applet` có tiêu đề tiếng Việt nhưng thân tiếng Anh (bản dịch của Ubuntu).

**Gõ tiếng Việt trong máy cài bằng tiếng Anh (máy E, ~test11), chưa kết luận.** Cấu hình Fcitx của cả hai tài khoản đúng: có `keyboard-us` và `lotus`, phím bật Ctrl+Shift trái và phải, biến môi trường của phiên trỏ tới Fcitx, Lotus chạy cho từng người. Bộ gõ tắt sẵn ở lần đăng nhập đầu: đạt.

Trong cửa sổ thử của phòng thử (một ô nhập GTK3 viết bằng Python), Ctrl+Shift không bật được bộ gõ. Bật bằng `fcitx5-remote -o` thì khay hiện "V" nhưng chữ gõ vào vẫn là chữ thường. Vậy phím trong cửa sổ đó không đi qua Fcitx. Trong xed, mở cùng cách và cùng phút, gõ ra "tiếng việt", và Ctrl+Shift tắt được. Tôi đoán đây là lỗi của cửa sổ thử, không phải của CaramOS, nhưng chưa chứng minh.

Phải xem lại trên ~test14 bằng chương trình thật (xed hoặc Firefox), lưu chữ ra file rồi đọc. Các bước:

1. Mới đăng nhập: gõ ra chữ thường.
2. Bấm Ctrl+Shift: gõ ra "tiếng việt".
3. Tài khoản tạo sau: lần đăng nhập đầu tắt sẵn, Ctrl+Shift bật được.
4. Đăng nhập lại: xem bộ gõ có còn bật không. Bản tóm tắt của Task 13 đòi "còn bật ở lần sau". Task 12 thì ghi Ctrl+Shift chỉ có tác dụng trong phiên, muốn bật hẳn phải đổi trong cài đặt Fcitx. Dòng này cần anh đọc lại.

**Không làm được trong job này:**
- PERF-01 và PERF-04 (nhóm g09): phải chạy một mình, mà máy dựng lúc nào cũng có việc khác.
- Cặp khởi động phiên chạy thử Cinnamon (1.6.0 với ISO mới): máy dựng không lúc nào rảnh (tải 12 tới 16, cần dưới 4).
- REG-03, 04, 06 trên máy cài từ ISO.
- ID-06.

**Còn phải xem lại trên ~test14:**
- PKG-09 cả hai bản.
- REG-10 trên Xfce.
- ISO-05: Ctrl+Shift trong máy cài bằng tiếng Anh, theo các bước ở trên.
- REG-02: thông báo có bản mới.
- REG-05 (danh sách của Super+V trên Xfce) và REG-07 (menu chuột phải trên Xfce).
- REG-13: con trỏ của tài khoản mới.
- PERF-01, PERF-04.
- Các case "đạt, làm lại" của bảng ký ở trên.

### Bản dựng cuối (~test14)

ISO Cinnamon của lần dựng [51467357987](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467357987), commit `e4613306`, gói `~test14`, số bên trong 1.6.0.1. Chạy ngày 24/12/2026 trong máy ảo, màn hình 1920x1080. Bản Xfce ở phần riêng, do người khác chạy.

| Case | Mức | Kết quả | Bằng chứng | Còn chờ, ghi chú |
|---|---|---|---|---|
| PKG-09 | P0 | đạt | gỡ mọi gói CaramOS: file, dịch vụ, logo, tên và màn hình khởi động của Mint trở lại, `dpkg --audit` trống, không dịch vụ nào lỗi. Lần đăng nhập sau vào desktop của Mint, có nút Start. Hình nền, cỡ chữ, đồng hồ có giây, file ẩn và file riêng của người dùng còn nguyên. Cài lại thì giao diện CaramOS trở lại, cả hai applet người dùng tự thêm | Thanh tác vụ có applet của CaramOS nên về hẳn mặc định của Mint; applet tự thêm chỉ hiện lại khi cài lại CaramOS. Biểu tượng "App Center CaramOS" trên màn hình nền còn lại, bấm không mở gì. Trong phiên đang mở lúc gỡ, đồng hồ hiện ô vuông tới lúc đăng xuất vì mất font (đều S4). Lúc gỡ ở ~test14 còn một điểm: khởi động lại `pipewire-pulse` trong đúng phiên đã gỡ thì dịch vụ mức âm lượng thử lại mỗi 5 giây tới lúc đăng xuất. Đã sửa ở `5b745df7` và xem lại trên cả hai máy, [chi tiết](runs/4a-pkg09.md) |
| PKG-10 | P0 | đạt | gỡ gói gộp xong, `caramos-ota --check` vẫn chạy | – |
| PKG-05 | P1 | đạt | CI trên đúng commit `e4613306`: `test_prepare_release.py` xanh ([lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057638622)) | – |
| PKG-06 | P0 | đạt | CI trên `e4613306`: `test_order_and_apps.py` ([lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057640080)); `apt-get -s install` cả hai gói gộp trên hệ thống noble, đủ gói, không có vòng phụ thuộc ([cài thử](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276230/job/159047266819)) | – |
| PKG-07 | P0 | đạt | CI trên `e4613306`: `test_package_rules.py` ([lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057640080)). Font, theme, icon, con trỏ giống từng byte bản trên ISO 1.5.4: `test_artwork.py` chạy ngày 23/12 ở `e25c0f46` ([lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068215)) | `git diff e25c0f46 e4613306 -- packages/caramos-artwork` trống, nên lần chạy đó vẫn tính |
| PKG-11 | P0 | đạt | CI trên `e4613306`: `test_package_rules.py` ([lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057640080)) | – |
| PKG-13 | P0 | đạt | CI trên `e4613306`: `tools/release/tests/` ([lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057639276)) | – |
| PKG-14 | P0 | đạt | CI trên `e4613306`: `test_pictures.py`, `test_release_pictures.py` ([lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057686925)) | 33 hình anh đã đồng ý ngày 23/12, sẽ thay sau |
| CIN-02 | P0 | đạt | bốn app ghim cỡ 32 px, app đang mở có chấm, hai cửa sổ thì có số 2; khay 16 px đúng thứ tự; ô mùng 1/1 âm lịch đúng; 14 cửa sổ mở mà app ghim vẫn đủ chỗ; trang Hình nền ghi CaramOS; ô mật khẩu chỉ hiện chấm tròn | – |
| CIN-03 | P0 | đạt | cập nhật thật từ kho của Mint, `cinnamon` 6.6.4 lên 6.6.9: trigger vá lại đủ bảy bản vá, 10 file vá là của CaramOS, đăng nhập lại desktop bình thường, CIN-02 đo lại vẫn đạt | – |
| CIN-04 | P0 | đạt | gói `cinnamon` dựng lại, file khay đã đổi: nhật ký ghi "skipped tray-order, using upstream", sáu bản vá kia vẫn áp, Cinnamon chạy với khay của Mint, không màn hình đen, `dpkg --audit` trống | – |
| DEF-01, 08, 09, 10, ID-01 tới 04, ID-07 | P0, P1 | đạt | máy vừa cài và sau khi khởi động lại: giá trị mặc định, logo, dịch vụ tắt sẵn, tên CaramOS ở mọi chỗ, màn hình khởi động và màn hình đăng nhập | – |
| DEF-02 | P0 | đạt | cài thêm `xfce4`: phiên Xfce giữ nguyên dáng của Xfce, phiên Cinnamon giữ giao diện CaramOS | – |
| DEF-05 | P0 | đạt | phiên Cinnamon: hai thư mục cấu hình đứng đầu, sáu mục menu ẩn đúng, Fcitx chạy một lần. Phiên Software Rendering: ba tài khoản mới, Fcitx chạy sau 4,0 tới 4,7 giây, desktop đứng sau 4,3 tới 5,1 giây | Lần đầu ở phiên Software Rendering bị trượt, Fcitx không chạy: máy chủ đang rất bận, Cinnamon mất 54,6 giây mới lên. Ba lần chạy lại lúc máy rảnh đều đạt. Xem "Bộ gõ khi máy quá tải" ở dưới |
| DEF-07 | P1 | đạt | không file `.desktop` nào của gói khác bị đổi. "Sao chép đường dẫn": tên có dấu, khoảng trắng (cả ở đầu) và ký tự đặc biệt; một và nhiều file; trong Tệp tin, trên màn hình nền và trong Thùng rác | Đường dẫn ra đủ, theo thứ tự của cửa sổ; Thùng rác ra `trash:///` với tên đọc được |
| RUN-01 | P0 | đạt | bốn tài khoản mới, cả phiên Software Rendering: ghi bước mới nhất, không bước nào chạy, giao diện CaramOS | – |
| RUN-09 | P0 | đạt | hai lần đăng nhập, không có `dconf update` nào | – |
| RUN-10 | P1 | đạt | 0 mili giây cả năm lần đo, không gọi Python | – |
| RUN-15 | P0 | đạt | bước mới của `~test15` chạy một lần, trước khi desktop lên, lần đăng nhập sau không chạy lại | – |
| OTA-05 | P0 | đạt | lần kiểm hằng ngày đưa năm gói từ `~test14` lên `~test15`, không hỏi gì, `dpkg --audit` trống | Kho gói là kho giả của phòng máy. Bản 1.7.0 trên PPA thử thì xem riêng |
| ISO-02 | P0 | đạt | BIOS, UEFI, UEFI có Secure Boot (`mokutil`: "SecureBoot enabled") đều vào tới màn hình nền của phiên chạy thử; menu có "Start CaramOS 1.6.0.1" và "CaramOS (English)" | Có Secure Boot thì menu dùng chữ có sẵn của GRUB, như 1.6.0 |
| ISO-03 | P0 | đạt | máy không có card mạng: cài xong, khởi động từ ổ, vào được desktop; danh sách gói bằng danh sách trên ISO, trừ công cụ của phiên chạy thử và các ngôn ngữ không dùng; `dpkg --audit` trống | – |
| ISO-04 | P0 | đạt | so từng file của hai ISO, rồi so máy cài từ ISO này với máy cài từ 1.6.0, hai tài khoản: 1.621 chỗ khác đều có trong danh sách cho phép | Ngoài danh sách chỉ có số phiên bản (1.6.0 thành 1.6.0.1) và `mimeinfo.cache` của `/usr/share/cinnamon`, file tạm sinh ra khi cài bằng tay |
| ISO-05 | P0 | đạt một phần | cài bằng tiếng Việt (có mạng, không mạng) và bằng tiếng Anh, tên gõ có dấu, tên CaramOS và slideshow đúng; máy tiếng Anh, cả tài khoản tạo sau: bộ gõ tắt sẵn | "Thoát" ở trang bàn phím hiện cửa sổ lỗi, xem ở dưới. Máy tiếng Anh: Ctrl+Shift chỉ bật cho phiên đang mở; muốn lần sau vẫn bật thì tick "Active By Default" trong cài đặt Fcitx |
| ISO-06, ISO-07 | P1 | đạt | bước kiểm ảnh của lần dựng xanh; ISO nặng 2.941.562.880 byte, nhỏ hơn 1.6.0 (2.991.894.528) 1,7% | – |
| ISO-08 | P0 | đạt | 99 migration đã có gói thay, năm gói ghi là cài tay, Trung tâm cập nhật báo "CaramOS đã được cập nhật", 1.6.0.1 | – |
| REG-01 | P0 | đạt | chữ V trong khay; gõ đúng "tiếng việt" trong Terminal, "tiếng việt xin chào" trong Firefox và LibreOffice Writer | Lần đầu mở, Writer hiện cửa sổ "Mẹo của ngày"; chữ gõ lúc đó không vào trang |
| REG-02 | P0 | đạt một phần | Trung tâm cập nhật mở được, kiểm được | Máy cài từ ISO: bản chỉ gồm gói cài im lặng, sửa ở 1.7.0.1; chạy lại 24/12: máy cài từ ISO lên 1.7.0.1 có báo, chính 1.7.0.1 báo ([runs/4a-10b7.md](runs/4a-10b7.md#reg-02)) |
| REG-04 | P0 | đạt | PrtSc chép ảnh vào clipboard và báo; Super+Shift+S mở Flameshot | – |
| REG-05 | P0 | đạt | Super+V hiện danh sách, chọn mục thứ ba thì dán được | Danh sách bắt đầu từ lần bấm Super+V đầu tiên; lần đó có thông báo |
| REG-06 | P0 | đạt | "maytinh", "may tinh" và "máy tính" gõ Telex đều ra Máy tính bỏ túi, không mất chữ | Menu Start đã đổi sau bản này; xem lại ở [nội dung cuối](#menu-start-và-sáu-giao-diện-xem-lại-trên-nội-dung-cuối) |
| REG-08, 09, 11, 12, 14, 15, 16, 17 | P0 | đạt | in ra PDF và hàng đợi in; mở file docx; âm lượng 37% còn nguyên sau khi khởi động lại; Kiểm tra driver; thông báo của CaramOS; không gói hay dịch vụ nào lỗi; hiệu ứng tự tắt khi không có card đồ họa; "Mới" và "Thư mục" trong menu chuột phải | Chữ dưới biểu tượng trên hình nền sáng đọc được nhưng nhạt, như đã ghi |
| REG-10 | P0 | đạt | tài khoản mới, không chạm vào máy 34 phút: màn hình tối ở phút 15; chạm vào thì phải nhập mật khẩu, đúng mật khẩu là về desktop | Phút khóa lấy từ cài đặt (15 phút, rồi 10 phút nữa thì khóa), chưa thử đánh thức máy giữa phút 15 và phút 25 |
| REG-13 | P0 | đạt | tài khoản mới: hình nền Indigo Night, giao diện `caramos-dark`, chữ Be Vietnam Pro, con trỏ `caramos-windows-cursors` nhìn thấy trong ảnh | – |

**"Thoát" ở trang bàn phím của trình cài đặt.** Bấm "Thoát", đồng ý, thì hiện cửa sổ "Trình cài đặt đã bị ngắt" (`ValueError`, `ubi-console-setup.py` dòng 841). Ổ đĩa chưa bị đụng tới, mở lại trình cài đặt thì vẫn cài được. Lỗi của Ubuntu, có từ 1.5.2, cả trên Xfce (S3). Ở trang đầu thì "Thoát" sạch.

**Firefox:** tiếng Việt ngay lần mở đầu ở ba nơi: phiên chạy thử, máy cài khi có mạng, máy cài khi không có mạng. Máy cài bằng tiếng Anh thì Firefox tiếng Anh.

**Múi giờ khi cài bằng tiếng Anh, có mạng.** Trang múi giờ chọn sẵn Bangkok. Nếu cứ bấm tiếp, máy có `/etc/timezone` là Asia/Bangkok, tám dòng `LC_*` là `th_TH.UTF-8` và tiền tệ hiện ฿. Giờ vẫn đúng vì cùng UTC+7. Cài bằng tiếng Việt thì luôn là Asia/Ho_Chi_Minh, không có dòng `LC_*` nào, tiền tệ ₫. Lỗi đã biết, để cho bản nhỏ kế tiếp, không chặn bản này.

**Nhỏ, có từ trước:**

- Ở ô tên đăng nhập của trình cài đặt, bộ gõ đang bật nên `caram` gõ tay thành `cảm`. Tên tự sinh từ họ tên thì đúng.
- Chữ báo lỗi của trình cài đặt màu đỏ sẫm trên nền tối, khó đọc.
- Câu "Please remove the installation medium…" lúc tắt máy là tiếng Anh ở cả hai ngôn ngữ.

**Bộ gõ khi máy quá tải (S3).** Một lần đăng nhập trong lượt này không có bộ gõ, cùng kiểu với lần thấy ở phần Xfce. Cả hai lần đều vào lúc ổ đĩa máy chủ quá tải. Nhật ký của lần này cho thấy Fcitx có khởi động (lúc 08:53:47) và còn ghi file cấu hình tới 08:54:36, nhưng 8 giây sau thì không còn chạy, và không có gì bật nó lại. Cùng lúc đó nhiều chương trình khác báo D-Bus không trả lời kịp trong 25 giây. Đăng xuất rồi đăng nhập lại là có. Cách bật bộ gõ vẫn như 1.6.0.1. Hướng sửa: như ghi ở phần Xfce.

#### RAM sau đăng nhập (PERF-01)

Máy ảo 2 GB, 4 nhân, màn hình 1920x1080, một tài khoản mới đã đóng các trang chào. Bản cũ là máy cài từ ISO 1.6.0, bản mới là máy cài từ ISO của ~test14. Hai máy bật lần lượt, mỗi lúc một máy, khởi động lại trước mỗi lần đo. Số đo là `MemTotal − MemAvailable`, tính bằng MiB, 60 giây sau khi desktop bắt đầu chạy. Đo thêm ở giây 180, vì ổ đĩa máy chủ bận thì ở giây 60 desktop có thể chưa nạp xong.

Máy chủ không có lúc nào rảnh trong ngày, nên đo năm lần thay vì ba. "Tải" là tải trung bình một phút của máy chủ (24 luồng) ngay trước lần đo.

| Cinnamon, lần | 1.6.0: tải | giây 60 | giây 180 | ~test14: tải | giây 60 | giây 180 |
|---|---|---|---|---|---|---|
| 1 | 12,4 | 827 | 823 | 11,4 | 821 | 821 |
| 2 | 9,9 | 829 | 830 | 13,1 | 830 | 832 |
| 3 | 9,4 | 827 | 819 | 12,8 | 822 | 827 |
| 4 | 10,4 | 830 | 824 | 5,0 | 826 | 824 |
| 5 | 6,7 | 821 | 819 | 26,4 | 817 | 821 |
| **Trung vị** | | **827** | **823** | | **822** | **824** |

Cinnamon: giảm 5 MiB ở giây 60, tăng 1 MiB ở giây 180. Giới hạn là tăng 5 MiB. **Đạt.**

| Xfce, lần | 1.6.0: tải | giây 60 | giây 180 | ~test14: tải | giây 60 | giây 180 |
|---|---|---|---|---|---|---|
| 1 | 25,4 | 624 | 622 | 12,5 | 603 | 594 |
| 2 | 8,5 | 624 | 621 | 2,8 | 601 | 601 |
| 3 | 3,3 | 625 | 622 | 5,1 | 607 | 594 |
| 4 | 5,1 | 633 | 628 | 4,3 | 608 | 605 |
| 5 | 3,7 | 623 | 625 | 5,6 | 608 | 603 |
| **Trung vị** | | **624** | **622** | | **607** | **601** |

Xfce: giảm 17 MiB ở giây 60, giảm 21 MiB ở giây 180. **Đạt.** Lần nào của ~test14 cũng thấp hơn mọi lần của 1.6.0.

#### Menu Start và sáu giao diện, xem lại trên nội dung cuối

Sau ~test14, menu Start của CaramOS Looks đổi thêm ba chỗ: bấm một file mở được ngay cả khi menu còn đang tìm, chuột phải có "Đưa ra màn hình nền" và "Gỡ cài đặt", và có nút nguồn cạnh ô tìm. Vì vậy máy cài từ ISO này nhận gói dựng từ `edb3f34c` bằng một lần cập nhật hằng ngày (kho giả, không hỏi gì, `dpkg --audit` trống), rồi xem lại ngày 24/12/2026. App Lịch đã được mở một lần trước khi đổi giao diện, vì đó là lúc 1.6.0 bị sập. Mọi lần gõ và bấm đều là phím và chuột thật của máy ảo. Mỗi màn hình đều có ảnh và đã được mở ra xem.

| Case | Mức | Kết quả | Thấy gì | Ghi chú |
|---|---|---|---|---|
| APP-03 | P0 | đạt | lần lượt Windows, macOS, CaramOS, Unity, Hyprland, CaramOS cổ điển: đổi xong dùng được ngay, Cinnamon không khởi động lại lần nào, đăng nhập lại thì giao diện y nguyên, không chương trình nào sập, không dịch vụ nào lỗi | Trên cùng máy này, lúc còn ở ~test14, mở Lịch rồi đổi giao diện thì Cinnamon sập cả hai lần thử. Đó là lỗi của 1.6.0, bản cuối đã hết |
| REG-06 | P0 | đạt | "bao cao" và "báo cáo" gõ Telex đều ra đúng file, "ca" ra app và cài đặt; Enter mở kết quả đầu; mũi tên giữ đúng chỗ khi file hiện thêm | Menu Hyprland và menu cổ điển cũng tìm ra |
| REG-06, bấm khi menu còn đang tìm | P0 | đạt | menu CaramOS: 9 trên 9 lần bấm file và 8 trên 8 lần bấm app; menu macOS: 6 trên 6 và 5 trên 5; menu Windows: 8 trên 8 và 4 trên 4 | Thư mục nhà có 4.121 thư mục và file để menu phải tìm lâu |
| Chuột phải và nút nguồn | | đạt | CaramOS: "Bỏ ghim", "Đưa ra màn hình nền", "Gỡ cài đặt"; nút nguồn có Ngủ, Khởi động lại, Tắt máy, Đăng xuất. Hyprland: hai mục đầu của phần mới, không có nút nguồn, đúng như thiết kế | Từng mục được xem riêng ở job khác |

**Lỗi nhỏ, để sau 1.7.0 (anh đồng ý 24/12):**

- Ngay sau khi đổi từ giao diện macOS sang CaramOS, có một lần bấm phím Super mà menu Start không mở, bấm lần nữa thì mở. Năm lần đổi sang CaramOS thì gặp một lần (S4).
- Khi menu còn đang tìm, danh sách xếp file mới nhất lên đầu nên file ở dòng đầu có thể đổi ngay trước lúc bấm. Bấm vào thì mở đúng file đang hiện (S4).
- Khi danh sách dài hơn khung menu (gõ "ca" chẳng hạn), bấm vào chỗ ngay dưới khung thì có thể mở app đang bị cuộn khuất ở đó. Ví dụ bấm nút Start để đóng menu lại mở "Chụp màn hình". Có từ 1.6.0, đã có bản sửa thử chạy đúng (S3).
- Trong menu cổ điển, nhóm file có tiêu đề "Files" chưa dịch (S4).
- Tìm "ca" ra cả biểu tượng App Center trong thư mục Màn hình nền, và mở nó bằng trình soạn thảo văn bản (S4).

#### Bản 1.7.0 lên máy Cinnamon đã cài từ ISO (N = 16)

Chạy ngày 24/12/2026, 15:42 tới 16:07. Đây là máy Cinnamon cài từ ISO N = 14, có ba tài khoản, đang ở ~test14. Gói là bản ~test16 mà Launchpad dựng trên PPA thử từ commit `7ede4269`. Máy ảo nhận gói qua kho giả chép từ PPA đó, đã so mã kiểm tra từng gói. Nội dung giống bản phát hành, chỉ khác đuôi `~test16` ở số của gói. Mỗi màn hình đều có ảnh và đã được mở ra xem.

| Case | Mức | Kết quả | Thấy gì | Ghi chú |
|---|---|---|---|---|
| OTA-05 | P0 | đạt | lần kiểm tra hằng ngày tự cài năm gói, không hỏi gì, `dpkg --audit` trống, không dịch vụ nào lỗi, `caramos-artwork` giữ nguyên; `/etc/caramos-release` ghi 1.7.0 | Mất 219 giây, máy chủ đang bận |
| REG-02, mở và kiểm tra | P0 | đạt | quản trị viên thấy "CaramOS đã được cập nhật", "Bạn đang dùng bản mới nhất, 1.7.0." | Tài khoản không phải quản trị viên được báo nhờ người quản trị máy |
| REG-13 | P0 | đạt | đăng nhập bằng mật khẩu: hình nền, theme, biểu tượng, thanh tác vụ của CaramOS | – |
| APP-03, sau khi mở Lịch | P0 | đạt | đổi sang giao diện Windows rồi về CaramOS, Cinnamon không khởi động lại | Chỉ hai giao diện; đủ sáu giao diện xem ở phần trên |
| REG-01 | P0 | đạt | chữ V ở khay; "tiếng việt" trong Trình dòng lệnh, "tiếng việt xin chào" trong Firefox và LibreOffice Writer | – |
| REG-15 | P0 | đạt | khởi động lại 63 giây, không dịch vụ nào lỗi | – |
| "Đưa ra màn hình nền" | | đạt | bấm ở Firefox: biểu tượng hiện ngay, bấm đúp mở được Firefox, không hỏi gì; mục này không còn trong menu khi biểu tượng đã có | – |
| "Gỡ cài đặt" | | đạt | hỏi trước và liệt kê các gói sẽ gỡ. Firefox: đóng câu hỏi thì không gỡ gì. LibreOffice Writer: bấm OK, gõ mật khẩu, gỡ xong thì menu Start không còn Writer, `dpkg --audit` trống, các gói CaramOS còn nguyên | – |
| Nút nguồn | | đạt | có Ngủ, Khởi động lại, Tắt máy, Đăng xuất | Chưa bấm từng mục |

### Bản dựng cuối (~test14), Xfce

Chạy ngày 24/12/2026, trên ISO Xfce dựng từ `e4613306` ([lần dựng](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467357987)), sha256 `18d94547a2bb31363368eddbc991c218b922b42a4ed2b9da165b74817991e9c5`. Máy ảo 4 GB, màn hình 1920x1080. Mỗi màn hình người dùng thấy đều có ảnh và đã được mở ra xem.

- **Máy N:** BIOS, có mạng, cài bằng tiếng Việt. **Máy O:** UEFI có Secure Boot, không có card mạng, cài bằng tiếng Việt. **Máy E:** UEFI, có mạng, cài từ mục "CaramOS (English)".
- Trong ISO này gói mang số 1.7.0~test14, còn số phiên bản CaramOS vẫn là 1.6.0.1. Số 1.7.0 chỉ có ở bản dựng để phát hành.
- **"Kho giả"** là kho gói trên chính máy ảo, có bản ~test901 của các gói CaramOS, cộng một bước đăng nhập mới để thử RUN-15.

| Case | Mức | Kết quả | Bằng chứng | Ghi chú |
|---|---|---|---|---|
| ISO-02 | P0 | đạt | máy N (BIOS), E (UEFI), O (UEFI có Secure Boot): menu USB, logo CaramOS, desktop | – |
| ISO-03 | P0 | đạt | máy O | – |
| ISO-05, cài bằng tiếng Việt | P0 | đạt | máy N, O | Trang múi giờ chọn sẵn Hồ Chí Minh cả khi có mạng lẫn không. Cài xong: `Asia/Ho_Chi_Minh`, mọi mục định dạng là `vi_VN`. Gõ được "Nguyễn Văn Thử" vào ô tên. Mọi trang và slide ghi CaramOS |
| ISO-05, "CaramOS (English)" | P0 | đạt | máy E | Desktop, slide và máy cài xong đều bằng tiếng Anh, bộ gõ tắt sẵn. Múi giờ ra Bangkok vì trang dò vị trí trả lời như vậy; chỗ sửa của 1.7.0 chỉ áp dụng khi cài bằng tiếng Việt |
| ISO-05, nút "Thoát" | P0 | đạt, có lỗi cũ | máy O | Bấm "Thoát" ở trang bàn phím thì hiện cửa sổ báo trình cài đặt bị ngắt. Bấm "Đóng" là về desktop, mở lại cài bình thường, ổ đĩa chưa bị đụng tới. 1.5.2 cũng vậy. Sửa sau 1.7.0 |
| ISO-06 | P1 | đạt | đọc từ file ISO: khối 128K, có `vi_VN`, danh sách gói và danh sách gỡ đúng | – |
| ISO-07 | P1 | đạt | tăng 0,68% so với 1.6.0 | giới hạn 3% |
| Firefox tiếng Việt từ lần mở đầu | P0 | đạt | máy N (có mạng), O (không mạng), phiên dùng thử | Phiên dùng thử của Xfce mặc định là tiếng Anh, như 1.6.0; Firefox đi theo ngôn ngữ của phiên |
| REG-07 | P0 | đạt | máy O | "Mới ▸ Thư mục" tạo được thư mục, đặt được tên có dấu |
| ISO-04 | P0 | đạt | gói: không gói nào cũ đi so với ISO 1.6.0; máy cài xong: 1176 chỗ khác đều có lý do trong danh sách | Còn 8 chỗ chưa có trong danh sách, đều giải thích được: số phiên bản 1.6.0 thành 1.6.0.1 (menu GRUB và hai dòng trong `/etc/caramos-release`), Firefox và gói ngôn ngữ của nó, fcitx5-lotus mới hơn, xfce4-panel và thư viện của nó là bản có `+caramos1` |
| ISO-08 | P0 | đạt | máy N, tài khoản Hai: 99 migration đã có gói thay, năm gói được đánh dấu cài tay. Máy E tự kiểm tra lúc 09:16: 0 migration chờ | – |
| DEF-01, DEF-07, DEF-08 | P0, P1 | đạt | máy N, tài khoản Hai | – |
| DEF-06 | P0 | đạt | máy N, tài khoản Hai và Mai; máy E | File của quản trị viên đưa thông báo lên góc trên bên trái, các mặc định khác giữ nguyên. App tự hỏi mật khẩu mở được từ menu Start ("Nguồn Phần mềm") và từ biểu tượng ghim (Timeshift). Mở Tệp tin từ biểu tượng ghim, gỡ Docklike rồi đóng Tệp tin: thanh tác vụ vẫn chạy |
| DEF-02, cài thêm Cinnamon cạnh Xfce | P0 | đạt ở phiên Xfce, có lỗi cũ ở phiên Cinnamon | máy E, `apt install cinnamon` | Phiên Xfce vẫn như trước. Phiên Cinnamon có thanh tác vụ của CaramOS nhưng không có menu Start, vì `Cinnamenu` chỉ nằm trong `caramos-settings-cinnamon`. 1.6.0 cũng vậy. Cài `caramos-desktop-cinnamon` thì có. S3, sửa sau 1.7.0 |
| RUN-01, RUN-09, RUN-10 | P0, P1 | đạt | máy N, tài khoản Hai đăng nhập hai lần, Mai một lần: dấu mốc đúng, không có `dconf update`, 0 tới 2 mili giây | – |
| PKG-09, gỡ hết | P0 | đạt | máy N, làm ba lần: đủ file, dịch vụ, logo, màn hình khởi động và tên của Mint; màn hình của Mint có nút Start và menu mở được; `dpkg` sạch, không dịch vụ nào lỗi | Hai tài khoản có đồ riêng (file, hình nền, phím tắt, cỡ chữ, app khởi động cùng máy, app mặc định, dấu trang) đều còn đủ. `caramos-xfce-after-removal` chờ tới lúc đăng xuất. Trong phiên đang mở, chữ trên thanh tác vụ thành ô vuông cho tới lúc đăng xuất (lỗi F4 đã biết) |
| PKG-09, cài lại | P0 | đạt | máy N: lần đăng nhập sau, màn hình của tài khoản Thử giống hệt trước khi gỡ; tài khoản Hai có lại theme, biểu tượng, chiều cao thanh và hình nền riêng. ID-01, ID-02, DEF-09 đạt | Lần thử đầu kho giả thiếu `xfce4-caramos-plugin` bản 2.21 nên giao diện bị dựng lại từ đầu. Khi phát hành, gói đó phải có trên PPA trước `caramos-desktop` |
| PKG-09, dịch vụ âm lượng | P0 | đạt, có một điểm nhỏ | máy N | Gỡ xong dịch vụ dừng và không chạy lại. Nếu PipeWire khởi động lại trong đúng phiên đó, nó thử lại 11 lần mỗi phút và ghi 55 dòng nhật ký mỗi phút, không có gì hiện ra, hết khi đăng xuất. S4 |
| Biểu tượng khay kiểu cũ | P0 | đạt | máy E: biểu tượng GtkStatusIcon và biểu tượng X11 đều hiện, các phần khác của thanh ở đúng chỗ | Sau lần cập nhật hệ thống 150 gói, `xfce4-panel` vẫn là `4.18.4-1ubuntu0.1+caramos1` |
| Sao chép đường dẫn trong Tệp tin | P0 | đạt | máy E: tám tên có dấu cách, dấu tiếng Việt và ký tự đặc biệt | Mỗi file một dòng, đúng thứ tự trong cửa sổ, đúng từng byte |
| OTA-05 | P0 | đạt | máy N lên ~test901 từ kho giả: caramos-ota tự cập nhật trước, rồi bốn gói còn lại, không hỏi gì, không gỡ gói nào, `dpkg --audit` trống, màn hình như trước | Mất 1050 giây vì ổ đĩa máy chủ đang quá tải |
| RUN-15 | P0 | đạt | máy N, tài khoản Mai, gõ mật khẩu ở màn hình đăng nhập: bước mới chạy đúng một lần, trước khi màn hình nền hiện, lần đăng nhập sau không chạy lại | – |
| REG-01 | P0 | đạt | máy N: gõ Telex trong Trình dòng lệnh, thanh địa chỉ Firefox và LibreOffice Writer đều ra "tiếng việt xin chào" | Máy E có một lần đăng nhập không có bộ gõ, xem ghi chú dưới bảng |
| REG-02 | P0 | đạt | máy E: Update Center mở từ menu Start, kiểm tra xong báo CaramOS đang ở bản mới nhất | Bản mới chỉ gồm gói thì máy tự cài, không báo gì (ghi ở phần Cinnamon); chạy lại 24/12: máy cài từ ISO lên 1.7.0.1 có báo, chính 1.7.0.1 báo ([runs/4a-10b7.md](runs/4a-10b7.md#reg-02)) |
| REG-03 | P0 | đạt | máy E, màn hình 1920x1080 và 1366x768: mạng dây, VPN, chế độ nguồn, loa, micro, nút Nguồn, Cài đặt, lịch, trợ giúp | Phần mở ra luôn nằm trong màn hình. Máy ảo không có Wi-Fi và Bluetooth |
| REG-04 | P0 | đạt | máy E: PrtSc chép ảnh 1920x1080 vào clipboard, Super+Shift+S mở Flameshot | – |
| REG-05 | P0 | đạt | máy E: Super+V liệt kê hai đoạn đã chép, chọn đoạn cũ thì dán đúng | Lần bấm đầu tiên chỉ bật lịch sử và có thông báo nói rõ |
| REG-06 | P0 | đạt | máy N: "may tinh" và "máy tính" đều ra Máy tính, "tep" ra Tệp tin; gõ "máy", dừng 3 giây, gõ tiếp " tính" không mất chữ nào; bấm Enter thì máy tính bỏ túi mở | Gõ liền "maytinh" thì không ra gì. S4 |
| REG-10 | P0 | đạt | máy O để yên: tối sau 15 phút, khóa sau 30 phút, mở khóa thì cửa sổ còn nguyên | Màn hình khóa sáng lên lúc 30 phút và 7 phút sau vẫn sáng. S4 |
| REG-13 | P0 | đạt | máy N, tài khoản Hai và Mai: hình nền, theme, biểu tượng, con trỏ, font đúng của CaramOS | – |

**Lỗi thấy trong lượt này.** Không có S1, không có S2. Các lỗi dưới đây có từ trước 1.7.0. Riêng lỗi bộ gõ thì chưa rõ nguyên nhân, nên chưa nói chắc được.

- **S3, một lần đăng nhập không có bộ gõ (máy E, 10:17).** Lần đăng nhập Xfce đầu tiên sau khi cài thêm Cinnamon, khay không có biểu tượng bộ gõ và gõ không ra dấu, vì fcitx5 không chạy. Lúc đó ổ đĩa máy chủ đang quá tải. Mười lần khởi động lại sau đó và khoảng 15 lần đăng nhập khác trong lượt này đều có bộ gõ. Chưa tìm ra nguyên nhân; các bước bật bộ gõ và bản fcitx5 vẫn như 1.6.0.1. Đăng xuất rồi đăng nhập lại là có. Hướng sửa sau 1.7.0: chương trình bật bộ gõ nhìn lại sau 10 giây, chưa thấy fcitx5 thì bật lại và ghi một dòng nhật ký.
- **S3, Cinnamon cài thêm bằng tay không có menu Start.** Xem dòng DEF-02.
- **S3, bấm "Thoát" trong trình cài đặt.** Xem dòng ISO-05.
- **S3, cài bằng "CaramOS (English)" ở Việt Nam** thì trang múi giờ chọn sẵn Bangkok, ai bấm qua luôn sẽ có định dạng số và tiền của Thái Lan.
- **S4:** bấm biểu tượng khay để tắt bộ gõ thì mất chữ đang gõ dở (dùng Ctrl+Shift thì không mất); đang bật bộ gõ mà tìm "term" trong menu Start thì thành "tẻm"; vài mục của desktop Xfce còn tiếng Anh (Trash, Paste, Open in New Window, Arrange Desktop Icons); thẻ đang mở trong Control Center có nền hơi nâu; Docklike không nhận ra cửa sổ "Nguồn Phần mềm" nên không ghim được từ đó.
