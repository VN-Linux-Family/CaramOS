# CaramOS 1.7 packages, phase 2: overview of the sub-plans

> **For agentic workers:** this file is the map of phase 2. Each sub-plan is executed on its own with superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. `plan-phase-2a.md` (done) and `plan-phase-2b.md` are written in full; the others are written when the one before them is done, from what it taught.

**Tóm tắt cho anh.** Giai đoạn 2 là giai đoạn lớn nhất: chuyển hết 105 migration, 6 hook và phần overlay vào các gói, rồi dựng ISO từ gói. Một kế hoạch duy nhất thì quá dài để soát từng việc, nên tôi chia làm 5 phần:

- **2a, nền móng** (đã viết đầy đủ, `plan-phase-2a.md`, 12 việc): caramos-ota biết chạy trên máy dựng từ gói (tạo sổ migration, ghi tên hệ điều hành theo hai cách, nâng mọi gói của PPA CaramOS đã cài); mọi bản dựng từ nhánh mang số `~test`; mức sàn `caramos-ota (>= 1.7.0~)`; piuparts; `RELEASE_HISTORY` tự tạo từ changelog; cảnh báo khi Ubuntu hay Mint có bản mới hơn gói CaramOS dựng lại; khóa của kho Mint; bản thử caramos-ota đầu tiên lên PPA thử.
- **2b, bộ máy chung của script gói** (đã xong 23/12, trừ nửa sau của việc 9, `plan-phase-2b.md`, 13 việc): nhận file cũ theo checksum, chuyển hướng file kèm trigger, chặn cài nhầm bản, sinh bảng checksum và danh sách mặc định cũ, bộ chạy bước theo người dùng. Việc còn lại là đọc 30 ISO cũ từ SourceForge: anh đã đồng ý, việc đọc đang chạy từ chiều 23/12. Kết quả CI ở `qa-runs/phase-2.md`, mục 2b; phần VM để lại cho 2e.
- **2c, nội dung gói branding và gói chung** (đã xong 23/12, `plan-phase-2c.md`, 14 việc): tên hệ điều hành, GRUB, màn đăng nhập, zram, theme, icon, font, hình nền, mặc định chung, nguồn Lotus. Kết quả CI ở `qa-runs/phase-2.md`, mục 2c; phần VM để lại cho 2e.
- **2d, nội dung gói Cinnamon và Xfce** (đã xong 23/12, `plan-phase-2d.md`, 12 việc): bản vá Cinnamon dạng file vá, applet, mặc định từng desktop. Kết quả CI ở `qa-runs/phase-2.md`, mục 2d; phần VM để lại cho 2e.
- **2e, ISO dựng từ gói và ký giai đoạn 2:** script dựng ISO mới, so golden với ISO kiểu cũ, chạy đủ cổng GĐ2 trên VM.

Không việc nào ở giai đoạn 2 tới máy người dùng: bản thử caramos-ota và `caramos-desktop` chỉ lên PPA thử (`caramos-desktop` từ 23/12; trước đó nó lên PPA chính, khi chưa máy nào có gói này), và ISO mới chỉ ra ở 1.7.0. Giai đoạn 2 chỉ ký sau khi merge vào nhánh một `main` có caramos-ota 1.6.0 (anh quyết 21/12).

Các việc cần anh quyết nằm ở cuối từng kế hoạch con (2b, 2c, 2d), kèm phương án tôi đã chọn sẵn để không ai phải chờ. Việc nêu ở đây trước kia không còn: biểu tượng "Trình quản lý phần mềm" của Mint đã không có trên màn hình nền của tài khoản mới từ ISO 1.5.4 (kiểm ngày 22/12).

**Spec:** `docs/caramos-1.7-packages/design.md` (section 4, section 6 "Phase 2", section 8), `docs/caramos-1.7-packages/qa.md` (2.6, 2.7, 3, 5, the GĐ2 row of 6), `research/phase-2-notes.md` (every section), `research/inventory.md`, `research/file-owners.md`, `research/takeover-paths.txt`.

## Why five sub-plans

Phase 2 holds ten design items (section 6) and about a hundred test cases of the GĐ2 gate. One plan would need some fifty tasks, and most of them depend on interfaces that do not exist yet (the adoption library, the divert+trigger library, the per-user runner). A reviewer can only gate a task whose interfaces are fixed. So the split follows the dependencies:

1. **2a** changes caramos-ota and the build/CI so that packages *can* carry content: nothing in the packages yet depends on content. It can be fully specified today from the code.
2. **2b** writes the shared maintainer-script machinery, tested on fake packages in the fake-root harness. Its interfaces are what 2c and 2d call.
3. **2c** and **2d** fill the packages area by area with that machinery (design 6, phase 2, item 1). They can run in parallel once 2b is merged, because they touch different binaries; each task still is its own PR from the latest branch.
4. **2e** switches the ISO build to the packages and runs the gate, which needs everything above.

## Order and dependencies

| Sub-plan | Starts when | Main outputs |
|---|---|---|
| 2a Foundations | now | H_seed in caramos-ota, branch stamping `~testN`, the floor, local repo + piuparts, RELEASE_HISTORY generated, alerts, Mint key, first caramos-ota test build on the test PPA |
| 2b Machinery (done 23/12/2026, but for the 30 older ISOs of Task 9) | 2a Tasks 1, 2 and 6 merged (2a's Task 12 record is needed before 2e, not before 2b) | adoption library, edition guard, divert+trigger library, table + old-default generator, per-user runner |
| 2c Branding + common (done 23/12/2026) | 2b merged | `caramos-branding`, `caramos-artwork` and `caramos-settings-common` content, B5 drop-ins, ID-08 daily check; `tests/test_coverage_2c.py` |
| 2d Cinnamon + Xfce (done 23/12/2026) | 2b merged (in parallel with 2c) | `caramos-settings-cinnamon`, `caramos-settings-xfce` content, patches as patch files; `tests/test_coverage_2d.py` |
| 2e ISO + gate | 2c and 2d merged, 2a Task 12 recorded | ISO built from packages, golden match (M5), GĐ2 gate run, sign-off after the 1.6.0 main merge |

`main` is merged into the branch after every release on `main` and before the sign-off (design 6, "Keeping up with `main`"); each merge adds new migrations to `research/inventory.md` and `research/takeover-paths.txt`, and from 2a Task 10 on also converts any new hand-written `RELEASE_HISTORY` entry into changelog notes (2a Task 10 adds this step to the README's merge checklist).

## Safety rules for every sub-plan

- No phase-2 change reaches a 1.x user machine. The only ways something could: a caramos-ota or a rebuilt package on the main PPA, or a change on `main`.
  - caramos-ota test builds go only to `ppa:vietnamlinuxfamily/caram-os-test` (`make -C packages/caramos-ota upload-test N=<n>`, PR #277; created 21/12); `make upload` refuses any `~` (PR #275); TC-PKG-13 keeps both in CI.
  - `caramos-desktop` test builds go only to `ppa:vietnamlinuxfamily/caram-os-test` too (`make -C packages/caramos-desktop upload-test N=<n>`, `plan-phase-2e.md` Task 5, 23/12), after the same check that the test PPA exists; TC-PKG-08 and TC-PKG-13. Until then they went to the main PPA (owner, 20/12, when there was no test PPA), which was safe because no machine has a caramos-desktop package.
  - No rebuilt third-party package is uploaded in phase 2.
  - PRs go into `caramos-1.7-packages`. The only PRs into `main` are scheduled workflows that change nothing on machines (2a Task 11, 2c's ID-08 workflow), as design 6 item 10 requires for schedules.
- Every build from the branch is a test build (`<base>~test<N>-0caramos1`, never committed, design 4.8); from 2a Task 2 on, the tools do this by themselves.
- Test VMs only; VM rules of qa.md section 1 and `packages/caramos-ota/VM_DEV_WORKFLOW.md` (lock dirs, own snapshots, scripts copied into the VM). `caramos-real` stays read-only.

## Sub-plan outlines

### 2a Foundations (full plan: `plan-phase-2a.md`)

Twelve tasks: harness/lint gaps; branch build stamping; seeding helper; identity writer with two modes; OTA path for every installed PPA package; wiring the helper into `caramos-settings-common` and the floor; package-rules lint (PKG-07, 10, 11, 12, MS-14); Mint archive key and signed `Release` check; local repository, piuparts and the dependency check; RELEASE_HISTORY generated; rebuilt-package alerts; first test builds on the PPAs and a VM check.

### 2b Shared maintainer-script machinery (full plan: `plan-phase-2b.md`, which replaces this outline where they differ)

- **Adoption library** `packages/caramos-desktop/lib/adopt.sh` (sourced by preinst/postinst/postrm): known-checksum rename to `.caramos-adopt`, delete after configure, rename back in `postrm abort-install|abort-upgrade`, unknown checksum → keep, `.dpkg-dist`, log `adopt: kept user file <path>` (design 4.5). Tests MS-01..06 on fake packages in the harness.
- **Edition guard** in every preinst: `/etc/linuxmint/info` `EDITION` must match the package; MS-11.
- **Divert + trigger library** for code patches (design 4.4): `dpkg-divert --rename` to `*.real`, file trigger rebuilds the patched file, falls back to upstream with `patch: skipped <name>, using upstream`; MS-08, MS-09, MS-10 on a fake `cinnamon-common`.
- **Generator** `tools/build/adoption_tables.py`: checksum lists and old-default lists from every timestamp migration and every released ISO (1.0.x, 1.3.x, 1.4.0, 1.5.x, 1.6.x), Cinnamenu 3.2 included (phase-2-notes 5); output committed under `packages/caramos-desktop/data/`; MS-16 re-runs it in CI against the committed tables (ISO part as a manual run with the ISO cache).
- **Per-user runner** `97caramos-user-steps` (shell compare of two stamps, Python only when behind), `/usr/share/caramos/user-steps/`, stamp `~/.local/state/caramos/user-steps`, `/var/lib/caramos/accounts.json` reader; unit tests of the stamp rules for new accounts (the handover and conversion modes are written now but tested in 4b and 3). MS-15 (ordering after 96, `zz_caramos` beats `zz_caramos-ota`).
- The harness gaps that 2a Task 1 does not close (if any) and the `qa-golden` fixes of phase-2-notes 4 and 11 that 2e needs are scheduled here, before content lands.

### 2c Content: branding, artwork and common (full plan: `plan-phase-2c.md`, which replaces this outline where they differ)

- `caramos-branding`: identity diversions with preinst-created targets and pristine put-back by md5 (MS-18, MS-20, ID-01..04, ID-06 in the harness; VM in 2e); postinst runs `caramos-package-helper identity`; `60_caramos.cfg` + restored `50_linuxmint.cfg`; greeter drop-in `99_zz-caramos.conf` + mint-artwork original back; the `/etc/default/grub` put-back (builder decision B-grub below); vendored Tela, Be Vietnam Pro and Bibata (shipped under a CaramOS name, never inside `mint-cursor-themes`' folder, phase-2-notes 5; the 16 dropped Tela logos stay dropped) with licences in `debian/copyright` (PKG-07); wallpapers, Plymouth, logos through Mint adjustments (DEF-08). The reference copies per Mint release, and the daily **ID-08** workflow on `main` with `ref: caramos-1.7-packages` (design 6 item 10).
- `caramos-settings-common`: `zz_caramos.gschema.override`, `/etc/dconf/db/local.d/50-caramos-*`, zram drop-in + `Recommends: systemd-zram-generator` (not `Depends`: a person who removed it to have no zram would get it back) + original back (MS-18 zram case), Lotus source and key adopted (MS-21; piuparts then uses the committed key), mimeapps, `.desktop` shadows (DEF-07), apps as `Recommends` from `config/packages*.txt` (PKG-06), services and timers (kind G), the untracked system paths of phase-2-notes 1 (builder decisions B-greeter and B-skel below), re-run of `tools/qa/file_owners.py` for the final table. A trigger interest on `/usr/share/icons` that re-runs Mint's adjustments when an icon theme updates (design 4.2, B(2)). No postinst ever runs `dconf update` inside a session: the system keyfiles take effect through caramos-ota's existing `caramos-ota-dconf-update.service` flag at the next start (design 4.2, C).

### 2d Content: Cinnamon and Xfce (full plan: `plan-phase-2d.md`, which replaces this outline where they differ)

- `caramos-settings-cinnamon`: `/etc/xdg/xdg-cinnamon*` and `/usr/share/cinnamon*` content with adoption of the real directories (MS-07), the 6 JS/Python patches plus Nemo and mintreport as patch files per Cinnamon series through 2b's library; the daily CIN-01 check switches to those patch files, and the tray-hover drift of phase-2-notes 7 is settled there; CIN-02..04 on VM in 2e; vendored Cinnamenu and Task17 spices (CIN-05); a change to a Mint applet ships as CaramOS's own applet (design 4.2, B(3)); Cinnamon defaults (DEF-01, DEF-02, DEF-05).
- **Requirement for the 2d plan (final review of 2a, I1; rule settled by the 4a plan, 22/12/2026, design 4.4):** caramos-ota's Cinnamon trigger (`cinnamon_patches`) makes none of its seven changes to Mint's files when `caramos-settings-cinnamon` diverts any target of those seven, or when `seed.runs_on_packages()` is true (a seeded ledger, or `/var/lib/caramos/handover-done`). The code is Task 11 of `plan-phase-4a-engine.md`; it is merged before 2d's patches. The first diversion stops all seven, so 2d ships all seven changes in one PR. Its purge test expects Mint's own files, also after caramos-ota's trigger has run.
- `caramos-settings-xfce`: `62caramos-xfce-defaults`, `/usr/share/caramos/xfce` first in `XDG_CONFIG_DIRS` (DEF-06), channels, panel, Whisker, Thunar; never a symlink at `/etc/xdg/caramos-xfce` (PKG-11).

### 2e ISO from packages and the phase-2 gate (outline)

The full plan is `plan-phase-2e.md` (23/12/2026); where the two differ, it holds.

- `scripts/ota_bootstrap.sh` and `scripts/customize.sh`: local repository of the freshly built debs with the stamped caramos-ota (2a Task 9's `local_repo.py`), the Lotus source and key, `apt install caramos-desktop-<edition>`, then the image-only steps (design 4.7). Nothing may write `/etc/caramos-release` or a ledger before `caramos-settings-common` is configured, or the seed (2a Task 3) does nothing and ISO-08 fails; hooks 0100, 0200, 0250, 0900 shrink, 0150 and 0170 go; the overlay goes into packages except live-only files; on package-built images `ota_bootstrap.sh` no longer runs migrations (design 4.1.2); the ISO build marks the settings, branding and caramos-ota packages manually installed (design 4.1, ISO-08); AGENTS.md, CONTRIBUTING.md, Makefile targets updated. `build.yml` gets an optional `test_n` input for a branch ISO that goes with an upload (default 0).
- Gate runs, recorded in `qa-runs/phase-2.md`: ISO-01..09, golden compare (ISO-04, M5) after the `qa-golden` fixes, REG-01..17 on the new ISO, PERF-01 and PERF-04, RUN-01/09/10/15, DEF-01/02/05..08, ID-01..04/06/07, CIN-02..05, PKG-09, OTA-05 (upload N+1 and watch the daily check; any migration merged from `main` since N runs on the package-built VM until the runner honours "superseded by package", so read the diff with that in mind), APP-01, MS-* in CI, PKG-04 `test_above_caramos_ota_1_6` reading ok after the 1.6.0 main merge, REL-01 re-run with the shorter 1.7.x list.
- Sign-off: the owner's OK in the sign-off PR.

## Coverage: design section 6, phase 2

| Item | Where |
|---|---|
| 1. Move kind A, C, G files, overlay, vendored downloads, non-image hook logic, area by area | 2c (branding, common), 2d (Cinnamon, Xfce), 2e (hooks shrink, overlay removed) |
| 2. Adoption tables and old-default lists generated | 2b (generator, MS-16), filled by 2c/2d |
| 3. H_seed: seeding helper, identity writer, OTA path, stamping, then the floor | 2a Tasks 2–6, 9 |
| 4. ISO from packages matches the remaster golden (M5) | 2e |
| 5. RELEASE_HISTORY generated from the changelog | 2a Task 10 |
| 6. caramos-ota test builds to the test PPA only | done before phase 2 (PRs #275, #277); the test PPA exists (21/12); first use in 2a Task 12 |
| 7. Other packages' files: drop-ins + originals put back | 2c (greeter, zram, GRUB, `/etc/default/grub`) |
| 8. Newer-version alerts for rebuilt packages | 2a Task 11 |
| 9. Mint archive key, signed `Release` verified (Mint has no `InRelease`) | 2a Task 8 |
| 10. Daily check of reference copies (ID-08) on `main` with `ref` | 2c |

## Coverage: the GĐ2 gate (qa.md section 6)

| Test cases | Produced by | Run for the gate |
|---|---|---|
| PKG-01, PKG-03 (Launchpad-like build, lintian) | phase 1; every content task keeps them green | 2e (CI links) |
| PKG-04 | phase 1 | 2e, after the 1.6.0 main merge (`test_above_caramos_ota_1_6` reads ok) |
| PKG-06 | 2a Task 6 (static), Task 9 (`apt-get -s` loop check); 2c adds the `Recommends` | 2e |
| PKG-07, PKG-10 (static), PKG-11, PKG-12 | 2a Task 7; grows with 2c/2d | 2e (CI); PKG-10's "`caramos-ota --check` after removing the meta" on VM in 2a Task 12 and 2e |
| PKG-09 | 2c/2d (purge paths in the harness) | 2e (VM) |
| PKG-13 | before phase 2 (PRs #275, #277) | 2e (CI link) |
| MS-01..06, MS-08..11, MS-15, MS-16 | 2b | 2e (CI) |
| MS-07 | 2d | 2e (CI) |
| MS-12, MS-13, MS-14 | 2a Tasks 6, 7 | 2e (CI) |
| MS-17 | 2a Task 9 | 2e (CI) |
| MS-18, MS-20, MS-21 | 2c | 2e (CI) |
| MS-19 | phase 1; 2a Task 1 widens it | 2e (CI) |
| ID-01, ID-02, ID-04, ID-06 | 2c (harness), 2a Task 4 (content) | 2e (VM) |
| ID-03, ID-07 | 2a Task 4 (unit tests) | 2e (VM) |
| ID-08 | 2c | 2e (latest daily run green) |
| CIN-01 | phase 1; 2a Task 8 (signed `Release`); 2d (patch files) | 2e (latest daily run green) |
| CIN-02..04, CIN-05 | 2d | 2e (VM) |
| DEF-01, DEF-02, DEF-05 | 2d | 2e (VM) |
| DEF-06 | 2d | 2e (VM) |
| DEF-07..10, PKG-14 | 2c | 2e (VM; PKG-14 in CI) |
| RUN-01, RUN-09, RUN-10, RUN-15 | 2b (runner, unit tests) | 2e (VM) |
| ISO-01..09 | 2e | 2e |
| OTA-05 | 2a Task 5 (the path) | 2e (VM, upload N+1) |
| PERF-01, PERF-04 | — | 2e (VM) |
| APP-01 | existing App Center CI | 2e (CI link) |
| REG-01..17 on the new ISO | — | 2e (VM) |
| REL-05 | 2a Task 10 | 2e (CI link) |
| REL-01 re-run | 2a Task 10 drops step 4 | 2e (timed run) |

## Cần anh quyết (decisions flagged for the owner)

Nothing here. Each sub-plan lists its own under "Cần anh quyết", as decisions already applied (owner's rule, 22/12), and its user-visible golden differences. The item that stood here is void: both 1.5.4 ISOs already have no `mintinstall.desktop` in `/etc/skel/Desktop` (checked 22/12; migration 20260805111120 removes it), so new accounts lose nothing.

## Builder decisions recorded for 2c (design 9, "left to the builder")

- **B-grub. Pristine `/etc/default/grub` at the handover** (phase-2-notes 12, open point). Settled 22/12/2026 (`plan-phase-2c.md`, Task 6): CaramOS changed one line, so that one line is written back and the rest of the file stays; a whole copy would undo the installer's `GRUB_TIMEOUT` on dual-boot machines and boot parameters a person typed. What follows is the first idea. Put Mint's content back only when the file on disk has a known CaramOS checksum, and only with a copy whose md5 equals ucf's record in `/var/lib/ucf/hashfile`; otherwise leave the file and log it. First step of the 2c task: read the file and the hashfile from the pristine Mint 22.3 ISOs and from installed test VMs (plain Mint and CaramOS), not only from the 1.5.4 ISOs, because the installer can rewrite `/etc/default/grub` at install time; the known-checksum list includes those variants. Test: an MS harness case with a fake `/var/lib/ucf/hashfile` (phase-2-notes 12's proposal).
- **B-greeter. The greeter's `gtk.css`** (`/var/lib/lightdm/.config/gtk-3.0/gtk.css`). Settled 22/12/2026 (`plan-phase-2c.md`, Task 7): nothing on either edition reads a `99_zz-caramos.conf`, and a theme cannot carry all three rules, so the css is in `/usr/share/caramos/greeter/` and `tmpfiles.d` links it there; no dpkg file is in lightdm's home. What follows is the first idea. Prefer the option that keeps dpkg-owned files out of lightdm's home: the rules go into a CaramOS greeter theme selected by `caramos-branding`'s `99_zz-caramos.conf` drop-in. Only if that cannot carry the rules, ship the file at today's path, after checking what lightdm's postrm does with that folder on purge.
- **B-skel. Translations under `/etc/skel/.local/share/locale`.** They move to `/usr/share/locale` together with 2d's vendoring of the spices into `/usr/share/cinnamon`. Corrected 22/12/2026: this said that Cinnamon binds only a home-installed applet's domain to `~/.local/share/locale`; it binds every applet's (`js/ui/appletManager.js`, Cinnamon 6.6), so the vendored applets ask for a domain of CaramOS's own, `caramos-cinnamenu` and `caramos-weather`, which Cinnamon leaves alone (`plan-phase-2d.md`, Task 5). Three places in Cinnamon itself look in the home folder only (the About window, an applet's shortcuts in the keyboard settings, the name in "Remove '…'"). For them `/etc/skel` keeps three links to `/usr/share/locale`, the Vietnamese catalogs of the Start menu, Weather and Blur Overview, instead of 131 files (22/12/2026).

Decisions already made inside 2a (recorded in that plan):
- the seeding helper seeds only when there is neither a ledger nor `/etc/caramos-release` (a 1.0.x machine has a release file and no ledger); it writes the ledger first and resumes a cut seed (design 4.1.2, wording updated in review round 1);
- a seeded test system still runs migrations merged from `main` after its seed, until the runner honours "superseded by package" (design 4.5). That is needed in caramos-ota 1.7.0, i.e. phase 4a, although section 6 lists the marking under 4b: an open point for the 4a plan (phase-2-notes 12);
- the runner is not the only reader of those seeded records: caramos-ota's Cinnamon trigger (`cinnamon_patches`) treats them as applied too. Design 4.4 now says on which machines it stops, and Task 11 of `plan-phase-4a-engine.md` does it, before 2d's patches;
- branch stamping prepends a `~test` entry to the two changelogs and changes nothing else;
- a bad signature on Mint's `Release` (detached `Release.gpg`; Mint publishes no `InRelease`) turns the daily patch check red without an issue, like a failed download;
- piuparts runs as its own path-filtered workflow, on per-edition bases that already hold the Mint desktop;
- the alerts workflow goes to `main` with `ref:`.

## Phase-2 sign-off

Phase 2 is signed when, in `qa-runs/phase-2.md` (written in 2e):
- every test case of the GĐ2 row of qa.md section 6 has a pass with a link (CI run, VM log, screenshot): every P0 of PKG (PKG-13 included), MS (except MS-22), ID (except ID-05), CIN; PKG-12; DEF-01/02/05..10; RUN-01/09/10/15; every ISO; OTA-05; PERF-01; APP-01; REG on the new ISO; REL-05, and REL-01 re-run with the 1.7.x list shorter than the 1.6.x one;
- every P1 of the phase (PKG-12, ID-07, CIN-05, DEF-07, DEF-08, RUN-10, ISO-06, ISO-07, PERF-04) passes or the owner agreed to skip it;
- `main` with caramos-ota 1.6.0 on it has been merged into the branch, and TC-PKG-04's `test_above_caramos_ota_1_6` reads ok against that real 1.6.x (owner, 21/12; phase-2-notes 9);
- the owner gives their OK in the sign-off PR.
