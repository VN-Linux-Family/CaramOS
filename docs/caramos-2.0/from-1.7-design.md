# Mint 27 / CaramOS 2.0 parts taken out of the 1.7 documents

On 20/12/2026 the owner moved everything about Mint 27 (Ubuntu 26.04 "resolute"), the conversion of Mint 27 machines and the 1.x → 2.0 upgrade out of release 1.7.0, to this `caramos-2.0` branch. Release 1.7.0 covers Mint 22 (noble) only.

Below are those parts, copied word for word from `docs/caramos-1.7-packages/` at commit 464f649 (the last version before the split), so they survive when the 1.7 documents drop them. The section numbers are those of that version. Read them as input for the 2.0 design, not as decisions: much of 1.7.0 will have changed by the time 2.0 starts.

## From design.md

### Goal G3 (`design.md`, line 51 at 464f649)

- **G3. A path to CaramOS 2.0 on Mint 27** that reuses the same packages, built for resolute.

### Chosen approach (both series, 2.0 from the same packages) (`design.md`, lines 72–76 at 464f649)

4. **Chosen: the merge of 1 and 2, agreed with the owner on 19/12.**
   1. Build the packages once, from one source, for both series.
   2. Prove them on fresh installs and on plain-Mint conversions first.
   3. Hand existing 1.x machines over in one OTA step, tested on VMs from every old ISO and rolled out in phases.
   4. 2.0 on Mint 27 then comes from the same packages built for resolute.

### 4.1.1 Mint's fields per series (`design.md`, line 104 at 464f649)

- **Mint's fields** (`CODENAME`, `EDITION`, `RELEASE`) come from caramos-ota's own table per series (zena for noble, adrien for resolute), as `MINT_BASE_CODENAME` does today. They do not come from the diverted originals. CaramOS machines do not take Mint point upgrades on their own (Update Manager is hidden). When CaramOS moves machines to a new Mint point release, the same caramos-ota release updates the table.

### 4.1.1 Note for phase 6 (`design.md`, line 109 at 464f649)

- **For phase 6:** during a 22.3 → 27 upgrade, `mint-info-<edition>`'s new file lands in `.distrib`, so the 1.x → 2.0 step must regenerate the identity right after the dist-upgrade.

### 4.6 Supported releases (`design.md`, line 247 at 464f649)

Supported: every Mint 22.x (all on noble) and Mint 27 (resolute). Anything else (older Mint, LMDE, MATE) is refused with a clear message.

### 4.8 Versions and series (`design.md`, lines 291–307 at 464f649)

### 4.8 Versions and series

**Branches and suffixes**
- One git branch.
- Per-series uploads carry the suffix `~24.04.1` (noble) or `~26.04.1` (resolute), as the Launchpad manual says. Checked: `1.6.0-0caramos1~24.04.1 < 1.6.0-0caramos1~26.04.1 < 1.6.0-0caramos1`.
- A suffixed version sorts below the same version without a suffix: `1.5.4.11-0caramos2~24.04.1 < 1.5.4.11-0caramos2`. So the first suffixed upload of an existing package needs a version bump.
- An arch:all package that is identical on both series is uploaded once to noble, and its binaries are copied to resolute.

**Per-series differences** are handled:
- in `debian/rules`, from the changelog distribution, through substvars and per-series payload directories;
- at runtime, from `UBUNTU_CODENAME`.

**Unchanged rule:** the CaramOS release number `x.y.z.n` keeps its meaning (AGENTS.md).

**caramos-ota's noble lock is in two places.** Both become "noble or resolute":
- the gate in `release.py`;
- the `"codename": "noble"` in all 104 manifests, which `manifest.py` enforces.

### 4.9 Releasing afterwards (both series) (`design.md`, lines 309–319 at 464f649)

### 4.9 Releasing afterwards

1. Change the package source.
2. Bump the version (one script for all CaramOS packages).
3. Open a PR. CI runs unit tests, lintian, piuparts, Launchpad-like builds for both series and the patch check.
4. Merge.
5. Upload both series, caramos-desktop before caramos-ota.
6. Raise the rollout percentage step by step.
7. Build an ISO when needed.

No migrations to write, no hook + migration duplicates, no manual RELEASE_HISTORY sync beyond the changelog.

### Gates A4, A5 (resolute parts) (`design.md`, lines 335–336 at 464f649)

| A4 | Removing or purging CaramOS packages leaves a working Mint. | Removing an app the meta recommends, then `apt autoremove`, removes nothing of CaramOS. piuparts install/purge in noble and resolute chroots (piuparts runs from a resolute container), with `--extra-repo` for Mint and the PPA (plain Ubuntu has no `mint-meta-*`). Diversions are removed. A VM purge test. |
| A5 | The packages build on Launchpad for both series. | A Launchpad-like build script per series in PR checks (no network, no gi, `HOME=/sbuild-nonexistent`). Then real PPA builds. |

### Gate A10 (`design.md`, line 341 at 464f649)

| A10 | Mint 27 / 2.0 path. | Resolute builds pass M4 and M5 on Mint 27. Then 1.x → 2.0 (mintupgrade + the CaramOS step) on VMs. This is a later phase with its own design. |

### Mint 27 testability (`design.md`, line 349 at 464f649)

**Mint 27 testability:** the Mint 27 ISO, Mint's adrien repository and Ubuntu resolute are all published (checked 19/12), and the PPA can enable the resolute series at any time. So phase 5 and the resolute half of CI can be planned concretely.

### Phase 1 step 2, phase 2 step 3 (resolute parts) (`design.md`, lines 363–373 at 464f649)

**Phase 1: package skeleton and CI**
1. The `caramos-desktop` source with the binaries in 4.1, at first nearly empty.
2. The versioning script, lintian, the fakeroot harness, Launchpad-like builds for noble and resolute, the patch-applies check.

**Phase 2: fill the packages**
1. Area by area (branding, Xfce, Cinnamon, common), move into packages:
   - kind A, C and G files and the overlay;
   - the vendored downloads;
   - the hook logic that is not image-only.
2. Generate the adoption tables and the old-default lists.
3. caramos-ota H_seed: the seeding helper (4.1.2), the codename lock relaxed to noble or resolute (4.8), the `OWN_APPS` entries (4.1.3), the no-op guards on its own copies (4.1.4).

### Phases 5 and 6 (`design.md`, lines 393–397 at 464f649)

**Phase 5: resolute**
1. The 17 Mint 27 fixes from the audit, in the packages.
2. Resolute uploads, conversion on Mint 27 (M4 on resolute), and the Mint 27 ISO for CaramOS 2.0.

**Phase 6: 1.x → 2.0 upgrade.** Separate design.

### Risk: two series (`design.md`, line 412 at 464f649)

- **Two series to build and test** roughly doubles CI time for packages. ISO builds stay one per edition.

## From qa.md

### Mint 27 VMs (`qa.md`, lines 110–111 at 464f649)

| QA-M27-C | Mint 27 Cinnamon | sạch |
| QA-M27-X | Mint 27 Xfce | đã chỉnh |

### CI for resolute (`qa.md`, lines 150–156 at 464f649)

### 2.6 Môi trường CI

- **Chạy script gói không cần root:** `fakeroot dpkg --root=<dir> --admindir=<dir>/var/lib/dpkg --force-not-root --force-script-chrootless` (mục 3.2).
- **piuparts** trong container resolute, với chroot noble và resolute, thêm `--extra-repo` của Mint (zena/adrien) và PPA.
- **Dựng giống Launchpad cho từng nền** (`launchpad-like-build.sh`): không mạng, không gi, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`.
- **lintian** của noble và resolute.
- **Dựng ISO** trong Docker (quy trình hiện có, không cần sudo).

### M5 item 1 (`qa.md`, line 242 at 464f649)

1. CI dựng được ISO Cinnamon và Xfce từ gói, cho noble (và resolute ở GĐ5), không lỗi.

### A4 item 2, A5 (`qa.md`, lines 255–259 at 464f649)

**A4 – Gỡ an toàn**
1. Gỡ một app được "khuyên cài" rồi chạy `apt autoremove`: không gỡ mất gói CaramOS nào.
2. Gỡ hẳn các gói CaramOS: piuparts qua trên noble và resolute. Không còn diversion nào. Máy khởi động và đăng nhập được như Mint thường.

**A5 – Launchpad dựng được.** Cả hai nền dựng giống Launchpad trong CI thành công. Lần tải lên PPA thật dựng thành công cả hai nền.

### A10 (`qa.md`, line 272 at 464f649)

**A10 – Đường lên Mint 27.** Ở GĐ5: M4 và M5 qua trên resolute.

### PKG-02, PKG-04, PKG-05 (`qa.md`, lines 293–301 at 464f649)

- **TC-PKG-02** (P0 · CI · GĐ1) Như PKG-01, cho resolute.
- **TC-PKG-03** (P0 · CI · GĐ1) lintian.
  - Mong đợi: không có lỗi (E:). Cảnh báo (W:) nào còn lại thì có override kèm lý do trong `debian/*.lintian-overrides`.
- **TC-PKG-04** (P0 · CI · GĐ1) Thứ tự phiên bản.
  - Bước: `dpkg --compare-versions` cho các cặp: bản noble mới < bản resolute cùng số < bản không hậu tố; bản 1.6.x hiện tại < bản noble đầu tiên của 1.7.0.
  - Mong đợi: đúng hết.
- **TC-PKG-05** (P1 · CI · GĐ1) Script tăng phiên bản.
  - Bước: chạy script với `1.7.0`.
  - Mong đợi: mọi gói CaramOS cùng lên phiên bản mới, changelog có mục cho noble (`~24.04.1`) và resolute (`~26.04.1`), không sửa file nào ngoài changelog và file phiên bản.

### PKG-08 (`qa.md`, line 314 at 464f649)

- **TC-PKG-08** (P1 · tay · GĐ2) Tải lên PPA thật cho cả hai nền. Gói arch:all giống nhau được chép từ noble sang resolute. Mong đợi: cả hai Published.

### MS-17 (`qa.md`, lines 360–362 at 464f649)

- **TC-MS-17** (P0 · CI · GĐ2) piuparts.
  - Bước: install/purge trên chroot noble và resolute, có `--extra-repo` của Mint và PPA.
  - Mong đợi: qua. Sau purge không còn diversion.

### CIN-01 (`qa.md`, lines 424–426 at 464f649)

- **TC-CIN-01** (P0 · CI · GĐ1) Áp thử mọi bản vá.
  - Bước: tải gói `cinnamon` mới nhất từ kho Mint (zena, và adrien ở GĐ5), áp mọi bản vá.
  - Mong đợi: mọi bản vá khớp. Bản nào không khớp thì CI đỏ, kèm tên bản vá.

### OTA-08 (`qa.md`, lines 566–567 at 464f649)

- **TC-OTA-08** (P1 · VM · GĐ5) Nới khóa codename.
  - Mong đợi: caramos-ota chạy trên Mint 27 đã chuyển. Manifest có cả noble và resolute.

### CONV-10 (`qa.md`, line 635 at 464f649)

- **TC-CONV-10** (P0 · VM · GĐ5) Mint 27 Cinnamon và Xfce. Mong đợi: như CONV-01 và CONV-02.

### Phase exit row GĐ5 (`qa.md`, line 733 at 464f649)

| GĐ5 | CONV-10, OTA-08, ISO-01..08 cho resolute, CIN-01 với kho adrien, PKG-02 và PKG-08 trên PPA thật | Đủ M4 và M5 trên resolute. |

### Traceability A5, A10 (`qa.md`, lines 752–757 at 464f649)

| A5 | PKG-01, PKG-02, PKG-08 |
| A6 | MS-01..19 |
| A7 | PERF-01..04, RUN-10 |
| A8 | LAB-01..05, ROL-03, REP-05 |
| A9 | APP-01..05 |
| A10 | CONV-10, OTA-08, ISO-01..08 và CIN-01 chạy trên resolute (GĐ5) |
