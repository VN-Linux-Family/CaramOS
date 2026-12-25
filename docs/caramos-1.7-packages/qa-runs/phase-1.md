# Kết quả QA giai đoạn 1 (GĐ1)

Ghi lại các lần chạy test của GĐ1 theo [qa.md](../qa.md). Mỗi phần một lần chạy, có ngày, kết quả và chỗ còn thiếu. Phần nghiệm thu GĐ1 (hàng GĐ1 của qa.md mục 6) nằm ở cuối file.

## Chạy thử bấm giờ phát hành (TC-REL-01, M1 mục 4)

Ngày 20/12/2026. Giờ ghi theo UTC, lấy từ file bấm giờ ghi trong lúc chạy và từ log của các lệnh; các file này không nằm trong repo.

### Làm gì

Theo [plan-phase-0-1.md](../plan-phase-0-1.md), Task 11 Step 2, và các bước 1.7.x trong [release-process.md](../../release-process.md):

- Làm trên nhánh nháp `caramos-1.7-dryrun-scratch`, không bao giờ merge. PR mở để chạy check rồi đóng, vì merge sẽ đặt số 1.7.0 của caramos-ota lên nhánh trước khi phát hành.
- Thay đổi: một dòng trong phần mô tả dài của gói `caramos-settings-common` (`packages/caramos-desktop/debian/control`). GĐ1 chưa có file mặc định nào trong gói, nên kế hoạch chọn dòng này.
- `make -C packages/caramos-ota prepare-release VERSION=1.7.0` đóng số vào `scripts/config.sh`, changelog của caramos-ota, `release_metadata.py` và `constants.py`. Changelog của `caramos-desktop` để nguyên vì đã là `1.7.0-0caramos1`.
- `make -C packages/caramos-desktop upload-test N=2` chạy từ nhánh nháp. Phần chặn thấy trên PPA chính chỉ có bản `1.7.0~test1`, nên cho tải. Lệnh ký rồi tải `1.7.0~test2-0caramos1` lên `ppa:vietnamlinuxfamily/caram-os`.

### Bấm giờ

**Đồng hồ thứ nhất: từ lúc bắt đầu sửa tới khi Launchpad nhận gói.**

| Giờ (UTC) | Việc | Mất | Loại |
|---|---|---|---|
| 15:04:15 | Bắt đầu | | |
| 15:04:24 | Sửa xong dòng mô tả (bước 1 của 1.7.x) | 9 giây | tay |
| 15:04:24 | `prepare-release` xong (bước 3) | dưới 1 giây | tay |
| 15:04:42 | Commit, push, mở PR #257 (bước 5) | 18 giây | tay |
| 15:14:51 | Check xanh hết, 10/10 | 10 phút 9 giây | chờ CI |
| 15:15:06 | Đóng PR, không merge | 15 giây | tay |
| 15:15:24 | `upload-test N=2` tải lên xong (bước 6) | 18 giây | tay |
| 15:16:11 | Launchpad nhận gói (Accepted) | 47 giây | chờ Launchpad |

Tổng: **11 phút 56 giây**. Trong đó khoảng 10 phút chờ CI, khoảng 1 phút làm tay.

**Không tính: chờ Launchpad.** Từ Accepted (15:16:11) tới Published (15:30:00): 13 phút 49 giây (bước 7).

**Đồng hồ thứ hai: từ Published tới khi kiểm xong trên VM (bước 8).**

| Giờ (UTC) | Việc | Mất | Loại |
|---|---|---|---|
| 15:30:00 | Published | | |
| 16:20 | Lấy được khóa VM | khoảng 50 phút | chờ VM (VM đang dùng cho việc khác) |
| 16:23:50 | Kiểm xong trên VM | 3 phút 50 giây | tay |

Tổng: 53 phút 50 giây. Khoảng 50 phút trong đó là chờ khóa VM, không phải một bước phát hành.

Để so: bản `1.7.0~test1` (Task 10) tải lên lúc 13:05:57, dựng xong 13:08:07, Published 13:44:37, khoảng 39 phút từ lúc tải lên. Lần này, từ lúc tải lên (15:15:24) tới Published là 14 phút 36 giây.

### Kiểm trên VM

VM cài CaramOS 1.5.4.12 Cinnamon, đã đọc PPA chính nên không phải thêm nguồn. Lệnh chạy bằng file script copy vào VM.

- `apt-get install -y caramos-desktop-cinnamon` cài `caramos-desktop-cinnamon`, `caramos-settings-common`, `caramos-settings-cinnamon` và `caramos-branding`, cả bốn ở bản `1.7.0~test2-0caramos1`.
- `dpkg --audit` không báo gì.
- `caramos-ota --check` trả về 0 trước và sau khi cài.
- Lần chạy đầu, `caramos-ota --check` trả về 5. Nguyên nhân: một lần thử khác trên cùng VM để gói caramos-ota ở trạng thái hold của apt, nên bước tự nâng caramos-ota đã lỗi sẵn lúc 14:48 và 15:48, trước khi cài gói thử. Bỏ hold cho lần kiểm này thì cả hai lần `--check` đều qua. Lỗi này không do gói thử gây ra.
- Xong thì đưa VM về snapshot trước khi thử.

### Kết quả so với tiêu chí

Tiêu chí của kế hoạch: dưới 30 phút công người, không tính thời gian chờ Launchpad.

**Đạt.** Phần làm tay khoảng 5 phút (1 phút ở đồng hồ thứ nhất, 3 phút 50 giây ở đồng hồ thứ hai). Tính cả thời gian chờ CI thì khoảng 16 phút (11 phút 56 giây cộng 3 phút 50 giây). Chỉ không tính chờ Launchpad và chờ khóa VM.

### Chưa phủ

- **Chưa có file mặc định thật.** Thay đổi chỉ là một dòng mô tả gói. Kế hoạch ghi: chạy lại ở GĐ2 với một file mặc định thật, và kiểm thay đổi đó có trên VM. Lần này cũng không kiểm riêng dòng mô tả đã đổi trên VM.
- **Bước 2 và bước 4 của 1.7.x không có trong lần chạy.** Bước 2 là chạy test và `lp-build` trên máy mình; bước 4 là thêm mục `RELEASE_HISTORY` bằng tay. Kế hoạch không đưa hai bước này vào lần chạy thử, nên thời gian của chúng chưa được tính. Lần chạy ở GĐ2 nên tính cả hai.
- **Lệnh gõ liền nhau.** Người làm đã biết sẵn các lệnh. Người làm lần đầu sẽ mất thêm thời gian đọc [release-process.md](../../release-process.md).
- **Bước 6 chạy từ nhánh nháp,** không phải từ commit vừa merge như release-process.md viết, vì PR không được merge.
- **Chờ khóa VM** (khoảng 50 phút) là do VM dùng chung, không thuộc quy trình. Có VM riêng cho việc phát hành thì phần này mất.

### M1 mục 2 (số bước): chưa đạt

Lần chạy này chỉ đo M1 mục 4. M1 mục 2 đòi danh sách 1.7.x ngắn hơn 1.6.x. Theo [release-process.md](../../release-process.md), mục "So hai danh sách", hôm nay hai danh sách dài bằng nhau, 15 bước mỗi bên. 1.7.x chỉ còn 14 bước khi có phần tự sinh `RELEASE_HISTORY` từ changelog, và phần này chưa được giao cho giai đoạn nào. Vì vậy TC-REL-01 (mong đợi đạt M1 mục 2 tới 4) **chưa đạt trọn**: mục 4 đạt, mục 2 chưa.

## Ký xong giai đoạn 1 (GĐ1)

Ngày 20/12/2026. Đối chiếu với hàng GĐ1 của [qa.md](../qa.md), mục 6, từng test case ở mục 5 và `ms-harness` ở mục 3.2.

**Đầu nhánh đã kiểm:** `caramos-1.7-packages` ở `2c9d743` (merge #262). Commit này chỉ khác `65b1afb` (merge #254) ở file này, nên lần chạy CI khi push `65b1afb` lên nhánh là lần chạy của đúng phần code đang ký: [run 50628896944](https://github.com/VN-Linux-Family/CaramOS/actions/runs/50628896944), 10/10 job xanh. Push `2c9d743` không chạy CI vì chỉ sửa file `.md` (`paths-ignore` của `pr-checks.yml`).

Tên job dưới đây là tên trong [pr-checks.yml](../../../.github/workflows/pr-checks.yml). Số PR là PR trong repo CaramOS, đều đã merge vào `caramos-1.7-packages`.

| Mục GĐ1 | Kết quả | Bằng chứng |
|---|---|---|
| `ms-harness` (3.2) chạy trong CI | đạt | [harness.py](../../../packages/caramos-desktop/tests/harness.py) (#245, siết lại ở #253): gốc giả với admindir trống, cài bằng `fakeroot dpkg --root`, `QA_FAIL_AT` tới script của gói, từ chối chạy bằng root. Gói giả để làm chủ file thì dựng bằng `build_deb` trong [test_harness.py](../../../packages/caramos-desktop/tests/test_harness.py). Job `desktop-scripts` ("caramos-desktop packages in a fake root, without root") chạy `make -C packages/caramos-desktop test` không có sudo: 53 test, qua hết, 1 bỏ qua (xem PKG-04). Bộ MS thật (MS-01 trở đi) viết ở GĐ2, khi gói có script. |
| TC-PKG-01 Dựng giống Launchpad trên noble | đạt | [launchpad-like-build.sh](../../../.github/scripts/launchpad-like-build.sh) (#242): dựng trong `ubuntu:24.04` với `docker run --network none`, không gi, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`. Job `desktop-launchpad` ("caramos-desktop source package, built like Launchpad + lintian") đếm đúng 6 file `.deb` (`test ... = 6`). Launchpad cũng dựng được thật hai lần (PKG-08). |
| TC-PKG-03 lintian | đạt | Cùng job `desktop-launchpad`: `lintian --fail-on error,warning` trên gói nguồn và 6 gói nhị phân (#242, `warning` thêm ở #253). Log không có dòng `E:` hay `W:` nào. Override nào cũng có dòng lý do: `empty-binary-package` cho 4 gói còn rỗng tới GĐ2 (`debian/*.lintian-overrides`), `malformed-debian-changelog-version` cho số `-0caramos1` của gói native (`debian/source/lintian-overrides`). |
| TC-PKG-04 Thứ tự phiên bản | **đạt một phần** (trừ cặp với bản 1.6.x thật) | [test_versions.py](../../../packages/caramos-desktop/tests/test_versions.py), chạy trong job `desktop-scripts`: `dpkg --compare-versions` cho `1.6.0-0caramos1` < `1.7.0~test1-0caramos1` < `1.7.0-0caramos1` < `1.7.0.1-0caramos1`, và không changelog nào mang `~24.04` hay `noble` trong số phiên bản. Cặp mà TC đòi, "bản 1.6.x hiện tại của caramos-ota < 1.7.0", chỉ được so với giá trị cố định `1.6.0-0caramos1`. Test so với mục 1.6.x thật trong changelog của caramos-ota (`test_above_caramos_ota_1_6`) **bị bỏ qua**, vì caramos-ota chưa có bản 1.6.x (cả `main` lẫn nhánh này vẫn ở `1.5.4.12-0caramos1`). Test tự chạy khi nhánh merge `main` sau 1.6.0; người làm lần merge đó phải xem test này chạy và qua trong CI ([phase-2-notes.md](../research/phase-2-notes.md) mục 9). |
| TC-PKG-05 Script tăng phiên bản (phần GĐ1) | đạt | `prepare-release` (#243): [test_prepare_release.py](../../../packages/caramos-ota/tests/test_prepare_release.py) đóng `1.7.0` vào changelog của caramos-ota và của `caramos-desktop`, mỗi changelog một mục noble, và kiểm script chỉ sửa đúng các file phiên bản (`test_touches_only_version_files`). Script chỉ biết 5 đường dẫn (`scripts/config.sh`, hai changelog, `release_metadata.py`, `constants.py`), nên caramos-business và các gói dựng lại giữ số của chúng. Job `ota` ("caramos-ota tests + .deb (as root, like the ISO build)"). Lần chạy thử ở đầu file cũng chạy thật `prepare-release VERSION=1.7.0`. Phần "từ GĐ4a" (ghi số các gói PPA vào danh sách gói) chưa làm, đúng kế hoạch. |
| TC-PKG-08 Tải bản thử lên PPA chính | đạt | `make upload-test N=<n>` (#248, đổi sang PPA chính ở #254 theo quyết định của anh ngày 20/12). Theo API công khai của Launchpad (đọc ngày 20/12): `1.7.0~test1-0caramos1` Published 13:44:37 UTC, nay là Superseded; `1.7.0~test2-0caramos1` gói nguồn Published 15:30:00 UTC, cả 6 gói nhị phân Published 16:15:27 UTC. Cài được trên VM CaramOS 1.5.4.12 Cinnamon đọc PPA chính: phần "Kiểm trên VM" ở trên. Lệnh từ chối khi PPA chính đã có `caramos-desktop` không có `~test`: [test_upload_test.py](../../../packages/caramos-desktop/tests/test_upload_test.py) trong job `desktop-scripts`. |
| TC-CIN-01 Áp thử mọi bản vá | đạt | [cinnamon_patch_check.py](../../../tools/qa/cinnamon_patch_check.py) (#247), job `qa-tools` ("tools/qa tests + Cinnamon patches against Mint's newest Cinnamon"). Log của run trên: `9 changes apply to cinnamon-common 6.6.9+zena, nemo-data 6.6.3+zena`. Bản vá không khớp thì script in tên và thoát 1, nên CI đỏ (`test_unknown_file_fails_with_name`). Hôm nay "bản vá" là các thay đổi trong `caramos_ota_update.cinnamon_patches`; GĐ2 chuyển chúng thành file patch trong `caramos-settings-cinnamon` và script đổi theo. Chạy trên resolute đã chuyển sang nhánh `caramos-2.0`. |
| TC-MS-19 `$DPKG_ROOT` | đạt, trên gói khung | [dpkg_root_lint.py](../../../packages/caramos-desktop/tests/dpkg_root_lint.py) và [test_fakeroot_install.py](../../../packages/caramos-desktop/tests/test_fakeroot_install.py) (#245, #253), job `desktop-scripts`: mọi lệnh dpkg của harness chạy dưới `strace`, cài và purge cả 6 gói không ghi gì ra ngoài gốc giả, purge xong không còn file, symlink hay thư mục nào. **Gói khung chưa có script nào trong `debian/`,** nên phần lint chưa có gì thật để đọc. Lint còn sót vài trường hợp, ghi ở [phase-2-notes.md](../research/phase-2-notes.md) mục 3, phải sửa trước khi GĐ2 viết script đầu tiên. |
| TC-REL-01 Danh sách bước phát hành mới | **đạt một phần** | Đã viết [release-process.md](../../release-process.md) (#250, #262) và chạy thử bấm giờ (đầu file này, #262). M1 mục 3 (một script đóng số cho caramos-ota và `caramos-desktop`): đạt ở mức GĐ1 (#243). M1 mục 4 (dưới 30 phút công người): đạt. **M1 mục 2 (danh sách 1.7.x ngắn hơn 1.6.x): chưa đạt**, 15 bước mỗi bên. Thiếu: phần tự sinh `RELEASE_HISTORY` từ changelog, chưa giao cho giai đoạn nào. |
| `pr-checks.yml` chạy cho PR vào `caramos-1.7-packages` | đạt | #241 thêm nhánh vào `pull_request.branches` và `push.branches`. Từ #241, mọi PR đã merge vào nhánh đều có check, xanh hết trước khi merge: #241 (7 check, trước khi có job của caramos-desktop), #242–#244, #246 (8), #245, #248 (9), #247, #250, #253, #254, #262 (10). Đọc bằng `gh api repos/VN-Linux-Family/CaramOS/commits/<sha>/check-runs` trên commit đầu của từng PR. |

**Tổng:** 8 đạt (MS-19 chỉ trên gói khung), 2 đạt một phần (PKG-04, REL-01), 0 chưa đạt.

Ghi thêm ngày 21/12, sau khi ký: TC-CIN-01 không còn chạy trong job `qa-tools` của PR (anh quyết 21/12). Từ đó nó chạy mỗi ngày bằng `cinnamon-patches.yml` trên `main`, bản vá không khớp thì mở issue. Bảng trên giữ nguyên như lúc ký.

Ghi thêm ngày 21/12, sau khi ký: anh đồng ý để PKG-04 và REL-01 lại sau như dưới đây, và merge biên bản này (PR #263) cùng biên bản GĐ0 (PR #256). Phần tự sinh `RELEASE_HISTORY` của REL-01 làm ở GĐ2 (anh quyết 21/12, thiết kế mục 6). Bảng và các đoạn dưới giữ nguyên như lúc ký.

PKG-04 và REL-01 đều là P0, nên GĐ1 chỉ xong trọn khi hai chỗ thiếu được bù. Để ký GĐ1 bây giờ, anh cần đồng ý để lại sau:
- PKG-04: cặp với bản 1.6.x thật chạy được khi có caramos-ota 1.6.x và nhánh merge `main` sau 1.6.0 (phase-2-notes.md mục 9); phải qua trước khi ký GĐ2, vì GĐ2 đòi mọi P0 của PKG.
- REL-01: M1 mục 2. Anh nên chọn giai đoạn làm phần tự sinh `RELEASE_HISTORY` (muộn nhất là GĐ4a, vì M1 phải đạt khi phát hành 1.7.0).

Ghi thêm cho phần chạy thử ở đầu file: giờ "Published 15:30:00" ở đó là giờ của gói nguồn. 6 gói nhị phân Published lúc 16:15:27, trước lần kiểm trên VM (16:23:50). Kết quả M1 mục 4 không đổi, vì thời gian chờ Launchpad không tính.

Ghi thêm ngày 21/12 (rà soát vòng 5): ở dòng TC-REL-01, `release-process.md` được viết ở #250 và sửa ở #254 (sau đó ở #266, #267); #262 chỉ thêm phần chạy thử bấm giờ vào file này. Ở mục "Còn mở", dòng "GĐ0 chưa ký" không còn đúng: biên bản GĐ0 đã merge ở PR #256 ngày 21/12. Bảng giữ nguyên như lúc ký.

Ghi thêm ngày 23/12: **TC-PKG-04 nay đạt trọn.** Nhánh đã merge `main` có caramos-ota 1.6.0, nên `test_above_caramos_ota_1_6` không còn bị bỏ qua: nó đọc `1.6.0-0caramos1` trong changelog thật của caramos-ota và báo `ok`. Lần chạy ghi ở [phase-2.md](phase-2.md). Bảng và dòng tổng ở trên giữ nguyên như lúc ký.

### Còn mở

- Những việc để lại cho GĐ2 từ GĐ0 và GĐ1 (harness, lint `$DPKG_ROOT`, `qa-golden`, các đường dẫn chưa có trong `takeover-paths.txt`) ghi ở [phase-2-notes.md](../research/phase-2-notes.md).
- Cặp 1.6.x thật của PKG-04 và M1 mục 2 của REL-01, như trên.
- GĐ0 chưa ký: biên bản ở PR #256, đang chờ anh OK.

Anh OK trong PR của biên bản này thì GĐ1 xong.
