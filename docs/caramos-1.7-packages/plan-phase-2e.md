# CaramOS 1.7 packages, phase 2e (the ISO built from packages, and the gate of phase 2): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each task in its own worktree.

**Tóm tắt cho anh.** Phần 2e làm hai việc: dựng ISO bằng chính các gói đã viết ở 2c và 2d, rồi chạy đủ bộ kiểm để ký xong giai đoạn 2. Có 16 việc.

- **Cách dựng mới:** lấy ISO Mint, cài gói CaramOS vào, làm nốt vài bước chỉ ISO mới cần (trình cài đặt, menu USB, múi giờ), rồi đóng lại. Gần 300 file cũ trong `config/` không còn dùng. Một bài kiểm giữ danh sách phần ở lại, để không file nào sót hay lọt thêm.
- **So với cách cũ:** dựng một lần ISO mẫu theo cách cũ, từ bản đã có CaramOS 1.6.0. Máy so từng file của hai ISO trước, vài phút là xong, rồi mới cài cả hai để so lúc đang chạy. Khác biệt nào mắt thường thấy được thì tôi gửi anh kèm ảnh chụp.
- **Làm được ngay:** việc 1, 2, 3, 4, 5, 7 và 9; việc 6 nối sau việc 2. Việc đổi cách dựng (số 8) phải chờ 2c và 2d xong. Phần kiểm trên máy ảo mất khoảng 28 giờ máy chạy, mỗi lúc chỉ mở một máy.
- **Các lỗi gặp khi rà, đều đã có việc sửa:** gỡ sạch rồi cài lại thì máy chạy lại toàn bộ bản sửa cũ; ISO Mint tải về chưa bao giờ được đối chiếu mã; hình nền của trình cài đặt chưa rõ nguồn mà bước chặn bản phát hành không thấy; cài bằng tiếng Anh thì về sau bản cập nhật bộ gõ không vào được máy đó.
- **Không việc nào tới máy người dùng.** Bản thử chỉ lên PPA thử, và chỉ sau khi anh đồng ý.
- **Cần anh:** cho biết nguồn hình nền trình cài đặt, xem danh sách khác biệt, và OK trong PR ký giai đoạn 2.

**Goal:** Both ISOs are built by installing the packages of 2c and 2d on Linux Mint's image, equal an ISO built the old way except for the differences on record, and phase 2 is signed on tests run on them.

**Architecture:** `build.sh` keeps its modes. `step_customize` becomes: build the `.deb` files (`scripts/local_debs.sh`), install them from a local repository inside the image (`scripts/packages.sh`), copy the few live-only files, run four short hooks, check the result. One tool, `tools/build/iso_image.py`, works without root: on an unpacked image it names the recommended packages, writes the live medium's manifest and holds every check, so CI can test the checks themselves; on two finished ISOs it compares every file.

**Tech Stack:** bash, apt/dpkg in a chroot, Python 3.12 stdlib (`unittest`), squashfs-tools, xorriso, GitHub Actions, Docker (`ubuntu:24.04`), libvirt/QEMU with OVMF, `tools/qa/qa_golden.py`.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1, 4.1.2, 4.7, 4.8, 4.9, 5 (M5), 6 phase 2 items 1 and 4; `qa.md` 5.12 (TC-ISO), 6 (row GĐ2) and the cases in "Coverage"; `plan-phase-2.md` (outline 2e, sign-off); `plan-phase-2c.md` and `plan-phase-2d.md` ("Golden differences", "What this plan leaves to others"); `qa-runs/phase-2.md` ("Để lại cho 2e").

## Global Constraints

Copied from the spec and the rules of the parallel wave; binding for every task.

- **Nothing reaches a user's computer before the owner says so.** No release and no tag in this plan. An upload only in a step that says "owner's OK", and only to `ppa:vietnamlinuxfamily/caram-os-test`.
- **One branch and one pull request for each task,** from the latest `caramos-1.7-packages`, never stacked on an unmerged branch. The controller pushes, opens and merges when every check is green. PR bodies start with a Vietnamese summary; a change somebody can see has pictures.
- **Order in the image:** nothing writes `/etc/caramos-release` or `/var/lib/caramos-ota/migrations.json` before `caramos-settings-common` is configured, or the seed of 4.1.2 does nothing. "On package-built images `ota_bootstrap.sh` no longer runs migrations."
- **Every build from the branch is a test build:** `<base>~test<N>-0caramos1`, N from `CARAMOS_TEST_N`, 0 without an upload (4.8). `caramos-artwork` is never stamped.
- **`caramos-desktop` and caramos-ota are uploaded with the same N,** `caramos-desktop` first (4a, Task 6).
- **A test never reaches a real server.** Machines installed for tests have `STATS=no` from the preseed and do not count as users.
- **Downloads are checked against a pinned hash.** Files of other people only with a licence that allows passing them on. Extracted data is untrusted: a new empty folder per source, `python3 -I`.
- **The job `desktop-scripts` on GitHub has 20 minutes and is at about 15.** Long sweeps go into path-filtered workflows.
- **VMs:** only ones this program made: `caram2a` and `caramxfce2a` (2a) stay for 4a's Task 13; this plan makes `caram2e` and `caramxfce2e`. One VM at a time, at most 4 GB, under its lock folder. Commands go in as copied scripts. `caramos-real` is not used.
- **Nothing secret** in notes, commits or pictures: no shadow files, machine ids, ssh keys, saved networks.
- **Decisions while working:** take the clearly better option, go on, list it under "Cần anh quyết" as applied.
- **Commits:** prefix `[build]`, `[config]`, `[assets]` or `[docs]`; the last line is the co-author line that the task's brief gives; no session links, no model names.
- **Disk:** one work tree plus one ISO is about 20 GB, the kept ISOs 12 GB, a VM up to 40 GB; the workstation had 107 GB free on 23/12/2026. One ISO build or one VM at a time, never both. Check `df` first, delete your own folders by their full path afterwards.
- **Test commands:** `python3 -B -m unittest discover -s tools/build/tests -t tools/build -v`; `cd packages/caramos-ota && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests`; `make -C packages/caramos-desktop test`; `bash -n` on each changed script.

## Review Focus

1. **The installer removes packages after copying the image.** `filesystem.manifest-remove` names 127 packages. If one of ours ever depended on one of them, the installed computer would lose the CaramOS desktop package silently while the live session looked right. It removes some GRUB packages by its own code besides (Task 1 `test_nothing_we_need_is_removed_by_the_installer`).
2. **A package that apt did not bring, or brought too old.** Recommended packages are not installed by themselves, and one that Mint's image already has is not upgraded by itself; a new `Recommends`, a PPA that still has an old plugin, or root certificates of 2024 must stop the build or the comparison with their name (Task 1 `test_missing_recommended_is_named`, `test_old_version_is_named`, `test_lower_version_than_the_reference_fails`; Task 6 `test_unreleased_plugin_without_deb_stops`).
3. **CaramOS removed completely and installed again.** Today `/etc/caramos-release` survives the purge and its ledger does not, so the new installation is never seeded and runs every old migration (Task 3 `test_purge_then_install_seeds_again`). A computer that was handed over from 1.x has the same fault and another mark (`test_purge_after_a_handover_seeds_again`).
4. **`make quick` after a change in a package.** The version stays `~test0`, so apt sees nothing to do and a contributor would test the old content. And a run that was cut must not leave a tree that looks finished (Task 8 `test_customize_always_reinstalls`, `test_marker_goes_first`).
5. **`main` brings a new file for the overlay or a new line for a hook,** as 1.6.0 did. It must not slip into the ISO without a package, nor be lost in the merge (Task 8 `test_every_config_file_has_a_reason` and its lines in the README's merge list).

## Facts checked on 23/12/2026

Read in the branch at `d9184585`, which has CaramOS 1.6.0 since PR #366, in the two Mint 22.3 and the two CaramOS 1.5.4 ISOs, or run on a scratch copy.

| Fact | Used by |
|---|---|
| sha256 of Mint's ISOs, computed here and equal to Mint's `sha256sum.txt`: cinnamon `a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4`, xfce `45a835b5dddaf40e84d776549e0b19b3fbd49673b6cc6434ebddbfcd217df776`. `resolve_iso` (`scripts/utils.sh`) checks nothing today, `wget -c` even continues a foreign partial file | 2 |
| The CaramOS PPA source and its key belong to caramos-ota (`debian/install:103`). They are on the image only after caramos-ota is unpacked, too late for the apt run that needs the PPA | 8 |
| All 2005 (Cinnamon) and 1965 (Xfce) packages of Mint's image are marked manual; `mint-meta-core`, `-cinnamon` and `-xfce` depend on none of the removed apps | 8 |
| Walking `Depends` from Mint's packages, our metas and their recommended names over the 1.5.4 package data reaches all but 15 packages of each ISO (14 MB). One is wanted: `copyq-plugins`, without which the clipboard history shows no pictures. smartmontools, hwinfo and Nemo's helpers do come, as dependencies | 1 |
| No package left on a 1.5.4 installation depends on a name of `filesystem.manifest-remove` | 1 |
| `casper/filesystem.manifest` has one `<package>[:<arch>]<TAB><version>` a line, as `dpkg-query -W -f '${binary:Package}\t${Version}\n'` prints. CaramOS ships Mint's file unchanged. `thunderbird-locale-*` stay on the image and are in the remove list, so checks compare whole names | 1 |
| `/etc/apt/sources.list` on Mint holds only a comment: the `sed` to the BizFly mirror changes nothing. `/etc/casper.conf` is byte-equal on Mint's and CaramOS's ISO: hook 0200's `sed` changes nothing; the live user comes from the boot line | 8 |
| `build.sh`'s check for `make quick` asks for `/etc/xdg/autostart/plank.desktop`, which no build makes, so on Cinnamon every `make quick` customises from the start | 8 |
| With the overlay shrunk, 36 tests of caramos-ota in 18 files break, and 33 more **skip without a word** ("the source package has no config/"). Counted before 1.6.0, which adds three such files | 4 |
| `caramos-package-helper seed` prints "/etc/caramos-release exists without a ledger, nothing to do"; caramos-ota's `postrm purge` deletes the ledger only. `seed.runs_on_packages` is true for a seeded ledger and for `/var/lib/caramos/handover-done`; no script deletes that mark | 3 |
| `slides/screenshots/bg.png`, the background of the installer's slides (first committed 26/06/2026), has no source on record, and `tools/unconfirmed_copyright.py` does not read that folder. Four other pictures of the slides are used by no page | 9 |
| Hook 0100's `apt-get install … wget curl ca-certificates xz-utils …` installs nothing new: it **upgrades** what Mint's image has. On 1.5.4 ca-certificates is 20261130 instead of 20240203, curl 8.5.0-2ubuntu10.16 instead of 10.6, wget and xz-utils newer too; migration 20260808090000 does the same for power-profiles-daemon. A dependency that is already met is not upgraded | 1, 8 |
| `docker-compose.yml` passes three variables into the container and `sudo` drops the rest, so `MINT_EDITION=xfce make docker-build` builds Cinnamon today. A name without a value under `environment:` is passed on when the host has it (tried) | 6 |
| Ubiquity removes GRUB, shim and mokutil packages by its own code too (`plugininstall.py`, `remove_extras`), unless they were recorded as installed on purpose | 1 |
| `unsquashfs -no-xattrs -o <offset in the ISO> -pf - <iso>` gives every path, mode, owner, link and the content of an image as one stream, without root and without unpacking: 530,736 entries and 6.3 GB in 130 s with four threads, about 600 MB of memory in a first try. The data starts after the line `#` that follows `# START OF DATA`. With extended attributes unsquashfs 4.6.1 stops with a buffer overflow | 1 |
| `xfce4-caramos-plugin` recommends `xfdashboard` (the hot corner on Xfce) since 1.6.0, `caramos-settings-common` recommends `earlyoom` and `systemd-zram-generator` since PR #361 | 1, 8 |
| ISOs of 1.6.0 (22/12/2026): Cinnamon 2,991,894,528 bytes, which is by chance also the size of 1.5.4's, Xfce 2,877,140,992. An installation from the 1.5.4 ISOs took 975 s and 892 s; a VM with its first login takes 34 and 28 minutes | 11–14 |

## What this plan fixes in the design

Changed in `design.md`, `design.vi.md` and `qa.md` together with this plan.

- **4.7, step 2:** the CaramOS PPA source and key go in before apt too, from caramos-ota's own files.
- **4.7, step 3:** what is installed by name is what every CaramOS package recommends, not only the metapackage; and the packages that hook 0100 upgraded are upgraded by name.
- **4.1.2:** purging caramos-ota on a computer that runs on packages takes `/etc/caramos-release` and the handover's mark.
- **4.7, image-only steps:** `.disk/info` stays Mint's. The installer's name comes from the patch in `misc.py`, GRUB only looks whether the file exists. Casper needs no option of ours; the live user is on the boot line.
- **4.7:** live-only files are copied after the packages, so no package can overwrite them.
- **TC-PKG-09:** `/etc/caramos-release` goes with a purge on a computer that runs on packages: built from them, or handed over.
- **TC-ISO-04:** the two ISOs are compared file by file first; the comparison on machines is for what only a running system shows.
- **TC-ISO-05:** typing Vietnamese is tried on the live desktop too, and the entry "CaramOS (English)".
- **TC-ISO-06:** whole package names; nothing our packages need is in `filesystem.manifest-remove`.
- **TC-ISO-08:** the version expected is `PRODUCT_VERSION` of the commit, not a fixed number.
- **TC-PKG-14:** the installer's background is the seventh picture without a source.

## What stays in `config/`, what goes

`config/includes.chroot/` and four hooks keep their names and shrink. The reason is the merges of `main`: a change there to a file deleted here is a conflict the person merging sees; a new file is caught by a list. The list is `tools/build/image-files.tsv` (`<path under config/><TAB><reason>`, `**` at the end for a folder), held complete in both directions by Task 8. The four hooks and `copyright` (Task 9) have a row too.

**Files that stay** (all of them live medium or installer; "What this plan leaves to 2e" of 2c):

| Path under `config/includes.chroot/` | Reason |
|---|---|
| `etc/caramos-app-center/first-run` | opens the App Center's picker at the first login; in a package it would reach every handed-over machine |
| `etc/hostname` | content becomes `caramos`, what hook 0200 leaves today; the installer writes the person's name |
| `etc/localtime`, `etc/timezone` | Vietnam's time in the live session |
| `usr/lib/ubiquity/target-config/50caramos_root_label` | names the system partition |
| `usr/lib/ubiquity/target-config/60caramos_language` | an installation in another language than Vietnamese: the language files, typing starts switched off; deletes itself from the new system |
| `usr/lib/caramos/{live-english,typing-off.sh}`, `usr/lib/systemd/system/caramos-live-english.service` and its link in `etc/systemd/system/multi-user.target.wants/` | the live session "CaramOS (English)"; Task 8 adds `usr/lib/caramos/typing-off.xsession` |
| `usr/share/applications/ubiquity.desktop` | already byte-equal to what hook 0100 writes |
| `usr/share/icons/hicolor/*/apps/mintubiquity.png` (9), `usr/share/pixmaps/mintubiquity.png` | the installer's window icon |
| `usr/share/ubiquity-slideshow/**` | the slides, less the four unused pictures (Task 9); with 1.6.0's `slides/en/*`, `index.html`, `community.html`, and `slides/l10n/vi/README`: without that folder Ubiquity does not ask for `vi`, and a Vietnamese installation shows English slides |

**Everything else goes,** 290 of the 343 files, and has an owner already: the rest of `includes.chroot/` (2c's and 2d's coverage tables name the package for each path), all of `includes.chroot.xfce/` (2d Task 7, 2c), `archives/` and `package-lists/` (nothing reads them), `packages.txt` and `packages-xfce.txt` (`10-apps.recommends` of the metas). Of `backgrounds/caramos/` not one file stays, so the seven old pictures, StockCake's among them, are off the ISO in the same change.

**Hooks, step by step:**

| Hook | Stays | Goes, and who has it now |
|---|---|---|
| 0100 | `locale.gen` line, `locale-gen`, the check for `vi_VN.utf8`; `/etc/default/locale` per edition; icon cache of `hicolor` | downloads of Tela, Bibata, Be Vietnam Pro (`caramos-artwork`); the `apt-get install` line (its upgrades → `scripts/packages.sh`); the `/etc/hosts` line (the file is empty on Mint's image; casper and the installer write it); os-release, lsb-release, linuxmint/info, issue (`caramos-branding`); distro-info `sed` (changes nothing); app removal (→ `scripts/packages.sh`); launcher heredoc (overlay); mint-artwork and greeter `sed`, dconf files, `nemo.desktop`, `caramos-theme-apply` (2c, 2d); `.bashrc` `sed` (no such text in Mint's files: check it once more); `/etc/caramos-customized` |
| 0150 | nothing, file deleted | input method and Lotus source (metas, 2c Task 9) |
| 0170 | nothing, file deleted | spices, theme, panel (2d, `caramos-artwork`) |
| 0200 | the "Install CaramOS" text on the desktop entries, §4b (installer's name, both debconf templates), with the real `CARAMOS_VERSION` instead of 1.0.1 | identity, casper `sed`, neofetch wrapper and `caramos-fetch.sh` (dropped, golden difference 3 of 2c), issue, GRUB, Plymouth text |
| 0250 | all three patches; an unknown source now **stops the build** instead of a warning | — |
| 0900 | `update-initramfs -u -k all`, then `lsinitramfs` must name `caramos-khe.plymouth`; both fatal | the theme's files and its registration (2c Task 6) |

**Scripts:** `scripts/overlay.sh` keeps its name and its copying through symlinks, and loses the dconf and schema part and the edition folder. `scripts/ota_bootstrap.sh` keeps only `build_caramos_ota_deb` and `build_caramos_app_center_deb` (two workflows source it). `install_caramos_ota_and_run_migrations`, `packaged_caramos_product_version`, `verify_start_menu_fixes`, `install_xfce_panel_plugins`, `step_ota_bootstrap` and `CARAMOS_MIGRATION_BASE_VERSION` go. 1.6.0's checks there have an owner: the plugin's version is in Task 1's `versions`, Cinnamenu's patches in 2d's `test_spice_patches_match_migrations`, and `customize.sh`'s check for the boot screen `caramos-khe` in Task 1's `paths`. `boot_config.sh` with the English entry stays as it is.

## File map

| File | Task |
|---|---|
| `tools/build/iso_image.py`, `tools/build/{expected-packages,expected-files}.tsv`, `tools/build/tests/test_iso_image.py` (new), `caramos-desktop`'s two `10-apps.recommends`, `.github/workflows/pr-checks.yml` | 1 |
| `scripts/{config,utils,repack}.sh`, `.github/workflows/{build,iso-branch,desktop-piuparts}.yml`, `.github/actions/artwork-deb/action.yml` (new) | 2 |
| `packages/caramos-ota/debian/postrm`, `packages/caramos-desktop/{debian/caramos-settings-common.d/40-system.postrm,tests/test_purge_and_seed.py}`, `.github/workflows/desktop-piuparts.yml` (one option) | 3 |
| `packages/caramos-ota/tests/**`, `packages/caramos-ota/tests/data/iso-1x/**` (new), three tests outside it | 4 |
| `packages/caramos-desktop/{Makefile,README.md,tests/test_upload_test.py}` | 5 |
| `scripts/local_debs.sh`, `tools/build/tests/test_local_debs.py` (new), `Dockerfile`, `docker-compose.yml`, `Makefile` | 6 |
| `scripts/{packages.sh (new),customize,ota_bootstrap,overlay,repack,extract}.sh`, `build.sh`, `config/**`, `tools/build/{image-files.tsv,tests/test_image_files.py}`, `packages/caramos-desktop/tests/test_typing_off.py` (new), `docs/caramos-1.7-packages/README.md` | 8 |
| `config/copyright` (new), `tools/unconfirmed_copyright.py`, `assets/grub/{make-background.py,copyright}` | 9 |
| `AGENTS.md`, `CONTRIBUTING*.md`, `README*.md`, `Makefile`, `docs/release-process.md` | 10 |
| `docs/caramos-1.7-packages/{golden-allow-2e.txt (new),qa-runs/phase-2.md}` | 7, 11–16 |

## Parallel streams

| Stream | Tasks in order | Waits for |
|---|---|---|
| **T, tools** | 1, then 6 | 6: Task 2, which edits `scripts/utils.sh` and `desktop-piuparts.yml` first |
| **I, build inputs** | 2 and 7, side by side | nothing |
| **O, caramos-ota** | 3, 4 | nothing (two PRs, side by side) |
| **U, uploads** | 5 | nothing |
| **P, pictures** | 9 | nothing |
| **S, the switch** | 8, then 10 | Tasks 1, 2, 4, 6, 7; from 2c: Tasks 5, 6 (with `caramos-khe` at priority 310), 9, 14; from 2d: Tasks 4, 6, 7, 8, 10, 11 |
| **V, on VMs** | 11, 12, 13, 14, 15, one after the other | 8; 15 also 3 and 5 |
| **Z, sign-off** | 16 | everything, 2b Task 9 (the older ISOs) for TC-MS-16, the owner |

Tasks 1, 2, 3, 4, 5, 7 and 9 can start at once. Tasks 1 and 4 meet in `packages/caramos-desktop/tests/test_order_and_apps.py` (Task 1 adds a name to `EXTRA_APPS`, Task 4 changes the two lines above it that read `config/`): whoever merges second updates their branch. Merged already, of what this plan needs: 2c Tasks 7, 8, 10 and 12, 2d Task 3, and CaramOS 1.6.0 (PR #366).

---

### Task 1: One tool that reads the image (stream T, L; the checks of TC-ISO-06, 08, the file comparison of TC-ISO-04; can start now)

**Files:**
- Create: `tools/build/iso_image.py`, `tools/build/expected-packages.tsv`, `tools/build/expected-files.tsv`, `tools/build/tests/test_iso_image.py`
- Modify: `packages/caramos-desktop/debian/caramos-desktop-{cinnamon,xfce}.d/10-apps.recommends` (add `copyq-plugins`), `packages/caramos-desktop/tests/test_order_and_apps.py:36` (`EXTRA_APPS`), `.github/workflows/pr-checks.yml` (job `qa-tools`: two packages), `tools/build/README.md`

**Interfaces:**
- Consumes: `var/lib/dpkg/status`, `var/lib/apt/extended_states` of an unpacked image; `.recommends` fragments through the built packages; for `files` two finished ISOs, `xorriso` and `unsquashfs`.
- Produces, standard library only, no root, exit 0 / 1 (a check failed, one line `FAIL <check>: <what>` each) / 2 (bad argument):
  - `installed(root: Path) -> dict[str, dict[str, str]]`: fields of packages whose `Status` ends in ` installed`, by name.
  - `recommended(root: Path) -> list[str]`: the first alternative of every `Recommends` of each installed package of ours, sorted, without the recommendations of which any alternative is installed. **Ours** is every package whose name starts with `caramos-`, and `xfce4-caramos-plugin`. So the image gets the apps of the metapackage, `earlyoom` and `systemd-zram-generator` of `caramos-settings-common`, what caramos-ota recommends, and `xfdashboard` of the Xfce plugin, and a new line in any `.recommends` file needs no change here. Command `recommended ROOT`, one name a line. A package that comes this way can recommend something itself, so Task 8 asks again until nothing is printed.
  - `manifest(root: Path) -> str`: command `manifest ROOT`, the format of the facts table, sorted by name; `:<arch>` only for packages with `Multi-Arch: same`.
  - `check_root(root: Path, edition: str, version: str, manifest_remove: Path) -> list[str]`: command `check-root ROOT --edition E --version V --manifest-remove FILE`.
  - `check_medium(medium: Path, root: Path, edition: str, kernel_block: int = 131072) -> list[str]`: command `check-medium DIR ROOT --edition E`; DIR is `build/custom`.
  - `package_changes(old: str, new: str, edition: str, expected: Path) -> list[str]`: command `changes OLD NEW --edition E`, two manifests; every name added or lost must have a row in `expected-packages.tsv`, and every row of that edition must be true. A package with a **lower** version in NEW (`dpkg --compare-versions`) fails too, with both versions; one with a higher version is printed as `newer <package> <old> <new>` and is no fault, because the two ISOs are not built on the same day. With `--rules` it prints each `newer` line as a rule for `qa_golden.py` instead (Task 11).
  - `file_changes(old_iso: Path, new_iso: Path, edition: str, expected: Path) -> list[str]`: command `files OLD.iso NEW.iso --edition E`, below.

`expected-packages.tsv`: `<both|cinnamon|xfce><TAB><+|-><TAB><package><TAB><reason>`. First content: `+` both: `caramos-artwork`, `caramos-branding`, `caramos-settings-common`; `+` per edition: `caramos-desktop-<edition>`, `caramos-settings-<edition>`. `-` both, "only recommended by a dependency": `grim` (screenshots on Wayland), `kwayland-data`, `kwayland-integration`, `qtwayland5`, `libkf5waylandclient5`, `libqt5waylandcompositor5`, `libqt5quick5`, `libqt5qmlmodels5` (Qt on Wayland), `libkf5config-bin`, `qtspeech5-speechd-plugin` (reading aloud in Qt 5 apps), `read-edid`, `libx86-1` (i2c-tools), `cabextract`, `libmspack0t64` (hook 0100 unpacked with it).

What `check_root` checks; each is one name in the output:

| Check | Passes when |
|---|---|
| `packages` | the metas, both settings packages, branding, artwork, caramos-ota, caramos-app-center are installed; `recommended()` is empty; no package of the image is half-configured |
| `versions` | `fcitx5-modules` ≥ `5.1.7-1build3+caramos2`; `fastfetch` holds `caramos` in its version; on Xfce `xfdesktop4`, `xfdesktop4-data` ≥ `4.18.1-1build3+caramos1`, `xfce4-caramos-plugin` ≥ the version on the first line of `packages/xfce4-caramos-plugin/debian/changelog`, `xfce4-docklike-plugin` there |
| `removed` | none of `rhythmbox`, `thunderbird`, `hexchat`, `drawing`, `hypnotix`, nor a name starting with `libreoffice`, is installed (whole names: `thunderbird-locale-vi` is none of them) |
| `installer` | `ubiquity` is installed and in FILE; the packages reached from ours through `Depends`/`Pre-Depends` (first installed alternative, `Provides` counted) have no name in common with FILE, nor with what Ubiquity removes by its own code: `UBIQUITY_REMOVES` = `grub`, `grub-efi`, `grub-efi-amd64`, `grub-efi-amd64-signed`, `shim-signed`, `mokutil`, `lilo` (`plugininstall.py`, `remove_extras`) |
| `seed` | the ledger has a `seeded` object whose `by` is `caramos-settings-common`; `/etc/caramos-release` has `VERSION="V"`; `/var/lib/caramos-ota/dconf-update-pending` is not there |
| `manual` | `extended_states` marks none of `caramos-desktop-E`, `caramos-settings-E`, `caramos-settings-common`, `caramos-branding`, `caramos-ota`, `fcitx5` as automatic |
| `paths` | there: `etc/dconf/db/local`, `usr/lib/locale/locale-archive` or `usr/lib/locale/vi_VN.utf8`, `etc/caramos-app-center/first-run`, `etc/apt/sources.list.d/{caramos-ppa.sources,fcitx5-lotus.list}`, `usr/share/plymouth/themes/caramos/caramos.plymouth`, `usr/share/plymouth/themes/default.plymouth` leading, inside ROOT, to `…/caramos-khe/caramos-khe.plymouth`, on Xfce `usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml`, on Cinnamon the `settings-schema.json` of `Cinnamenu@json`. Not there: `etc/caramos-customized`, `etc/xdg/caramos-xfce` with more than caramos-ota's order of the menu, `etc/apt/apt.conf.d/99caramos-build-retries`, a file under `etc/apt` or `var/lib/apt/lists` that names `caramos-local`, a `*.dpkg-new`, `*.dpkg-dist` or `*.caramos-adopt` under `etc` |
| `names` | `misc.py` of Ubiquity ends in our `get_release` with `version='V'` |

`check_medium`: the superblock of `casper/filesystem.squashfs` has block size 131072 (bytes 12–15, little endian); `casper/filesystem.manifest` equals `manifest(root)`; `filesystem.size` is a whole number without a newline within 1% of the summed block sizes of the files under ROOT, each inode once; `filesystem.manifest-remove` names `ubiquity`; `casper/initrd.lz` is byte for byte the newest `boot/initrd.img-*` of ROOT; `md5sum.txt` has a line for each of these files.

**`files`, the comparison of two whole ISOs.** It finds a file that no package brings, a lost one, and a wrong mode or owner, before any VM is started. No root, nothing unpacked, about two minutes for each ISO.

- *Medium:* `xorriso -indev <iso> -find / -type f -exec report_lba` gives place and size of every file; its content is read from the ISO at that place. Compared: presence, size, sha256; also the volume label and the El Torito lines (`-pvd_info`, `-report_el_torito plain`, without the block numbers). Left out, because `check-medium` or the image's comparison has them: `casper/filesystem.{squashfs,manifest,size}`, `casper/initrd.lz`, `md5sum.txt`, `isolinux/{isolinux.bin,boot.cat}`.
- *Image:* `unsquashfs -no-xattrs -o <place of the squashfs> -pf - <iso>`, read as a stream: a line for every path (type, mode, owner, group, link target, size, place in the data), then the data, which starts after the line `#` that follows `# START OF DATA`. Two paths can name the same place. Compared: presence, type, mode, owner, group, link target, size, sha256. Extended attributes are not: unsquashfs 4.6.1 stops on them.
- *Left out:* what is below `var/cache`, `var/log`, `var/lib/apt`, `var/lib/dpkg`, `tmp`, `run`, and `__pycache__`. Of files a program generates, only presence, mode and owner count: `boot/initrd.img-*`, `etc/ld.so.cache`, `etc/dconf/db/local`, `usr/lib/locale/locale-archive`, `icon-theme.cache`, `gschemas.compiled`, `mimeinfo.cache`; a fixed list in the tool, each with its reason.
- *Explained by dpkg,* so only counted, one line at the end: a path that the file lists of dpkg (`var/lib/dpkg/info/*.list`, through `diversions`, `/bin`, `/sbin` and `/lib*` read as `/usr/…`) give to a package which only one of the images has; and other content of a path that both give to the same package, when its version differs or it is `caramos-ota` or `caramos-app-center`, which move on between the two builds. Mode and owner of such a path still count.
- *Everything else* needs a row in `expected-files.tsv`: `<both|cinnamon|xfce><TAB><medium|image><TAB><+|-|type|mode|owner|link|content><TAB><path, ** at the end for a folder><TAB><reason>`. A line without a row fails, and so does a row that matches nothing. This task commits the file with its header only; Task 8 fills it.

- [ ] **Step 1: Write the failing tests** on a small made-up root (a status file of about ten packages, written by the test):
  - `test_recommended_first_alternative_not_installed`: `Recommends: a | b, c (>= 1), d` with `c` installed → `["a", "d"]`; with `b` installed → `["d"]`. `test_recommended_reads_all_of_ours`: `caramos-settings-common`, `caramos-ota` and `xfce4-caramos-plugin` count, `xfdesktop4` does not.
  - `test_missing_recommended_is_named`, `test_old_version_is_named` (`xfce4-caramos-plugin` one below the changelog), `test_half_configured_is_named`: exit 1 and the package's name in the line.
  - `test_nothing_we_need_is_removed_by_the_installer`: meta → `x` → `python3-debconf`, FILE has `python3-debconf` → `FAIL installer` with the chain `caramos-desktop-xfce > x > python3-debconf`; `x` with an installed second alternative outside FILE passes; `x` → `shim-signed`, which FILE does not name, fails.
  - `test_thunderbird_locale_is_not_thunderbird`, `test_manifest_format` (a `Multi-Arch: same` package gets `:amd64`), `test_seed_by_migrations_fails` (a ledger without `seeded`), `test_left_over_build_source_fails`.
  - `test_medium_block_size`: a header with 1 MiB blocks fails; `test_changes_both_ways`: an unexpected loss and an expected change that did not happen each fail. `test_lower_version_than_the_reference_fails` (`ca-certificates` 20240203 against 20261130 → its name and both versions), `test_newer_is_no_fault` (and its `--rules` line).
  - `files`, on two small ISOs the test makes with `mksquashfs` and `xorriso`: `test_files_equal`, and one difference each: `test_extra_file_is_named`, `test_lost_file`, `test_mode_owner_link_content` (four cases), `test_medium_file_and_label`; `test_package_files_are_explained` (a new package's file; a newer version's content; the same with another mode fails), `test_a_diverted_path`, `test_a_row_that_matches_nothing_fails`, `test_hashes_are_right` (the sha256 of a known file, of an empty one and of two paths with one content: the first line of the data is easily read wrong). Skipped where the two programs are missing; the job `qa-tools` installs `squashfs-tools` and `xorriso`.
  - `test_committed_expectations`: every row of the two lists has its fields and a reason; no name or path is in one twice for an edition.
  - in `test_order_and_apps.py`: `copyq-plugins` is recommended by both metas.
- [ ] **Step 2: Run** `python3 -B -m unittest discover -s tools/build/tests -t tools/build -p 'test_iso_image.py' -v` → import error. **Step 3: Implement.** Paths of a root are read without following a link out of it (`os.path.realpath` must stay below ROOT). **Step 4: Run** → OK; the whole `tools/build` suite and `make -C packages/caramos-desktop test` → OK. Then once by hand, `files` with Mint's 22.3 ISO and CaramOS 1.5.4 of the same edition: it ends within five minutes, under 1 GB of memory, and one line of each kind is checked with `unsquashfs -lls` and `-cat`.
- [ ] **Step 5: Commit.** `[build] 1.7: iso_image.py checks an image, writes its manifest and compares two ISOs file by file (TC-ISO-04, 06, 08)`

### Task 2: What goes into an ISO build, and its name (stream I, M; TC-ISO-01; can start now)

**Files:**
- Modify: `scripts/config.sh`, `scripts/utils.sh` (`resolve_iso`, `print_header`), `scripts/repack.sh`, `.github/workflows/build.yml`, `.github/workflows/desktop-piuparts.yml` (its five artwork steps become one)
- Create: `.github/actions/artwork-deb/action.yml`, `.github/workflows/iso-branch.yml`, `tools/build/tests/test_mint_iso.py`

**Interfaces:**
- Produces: `MINT_ISO_SHA256` in `config.sh`, by edition; `resolve_iso` stops on a file whose hash differs.
- Produces: the composite action `./.github/actions/artwork-deb`, output `dir` = a folder with exactly one `caramos-artwork_<version>_all.deb`, from the cache or built, with today's key `caramos-artwork-deb-<sha>` and the comparison of `inputs.txt`.
- Produces: `build.yml` with `workflow_call` and `workflow_dispatch`, inputs `test_n` (string, default `0`) and `compression` (`lz4` default, `xz` adds `--release`); environment `CARAMOS_ARTWORK_DEB` for `build.sh`. Triggers on `main`, `develop` and tags stay as they are. **A push has no inputs and gets no defaults either:** they are empty there. So the file reads them only as `${{ inputs.test_n || '0' }}` and `${{ inputs.compression || 'lz4' }}`; the first must match `^(0|[1-9][0-9]*)$` and is exported as `CARAMOS_TEST_N`. A release tag builds with `--release` whatever the input says, as today.
- Produces: `name_output_iso` in `repack.sh`: sets `OUTPUT_ISO` from the version of caramos-ota **in the image** (`dpkg-query --admindir=<image>/var/lib/dpkg -W -f '${Version}' caramos-ota`). With `~test<N>` in it: `CaramOS-<CARAMOS_VERSION>-test<N>-<edition>-amd64.iso`, so a test ISO is never taken for the released one of the same number; without: today's name. `step_repack_iso` calls it first, so `make iso-only` and `make repack` name it right too. `print_header` no longer prints the name, which is not known there. The volume label stays; `CaramOS-*.iso` in `build.yml` still matches.
- What our packages recommend is no input of this workflow: Task 8 asks Task 1's `recommended` for the names during the build and installs them, so neither `build.yml` nor `packages.txt` gets `earlyoom`, `systemd-zram-generator` or `xfdashboard`.
- `SQUASHFS_OPTS` in `config.sh` becomes `-b 128K -noappend`: dev builds say the block size too, instead of relying on the default.

- [ ] **Step 1: Write the failing tests** (`test_mint_iso.py`, bash through `subprocess`): with `config.sh` and `utils.sh` sourced and a small file as the ISO: `test_wrong_iso_stops` (exit not 0, both hashes in the message, the file still there), `test_right_iso_passes` (with `MINT_ISO_SHA256` set to the file's hash after sourcing), `test_both_editions_have_a_hash` (the two values of the facts table). `test_test_iso_has_its_own_name`: a small dpkg status file with `1.7.0~test0-0caramos1`, `…~test12-…` and `1.7.0-0caramos1`. `test_inputs_have_a_fallback`: every `inputs.test_n` and `inputs.compression` in `build.yml` is followed by `||`.
- [ ] **Step 2: Run** them → fail. **Step 3: Implement.** The check runs after each of the three ways to find the file (argument, present, downloaded). A download that is complete but wrong is deleted before the next try, so `wget -c` does not continue it; a file the person gave is never deleted. `CARAMOS_ISO_ANY=1` skips the check with a warning, for somebody trying another Mint.
- [ ] **Step 4: The workflows.** `build.yml`: add `python3 dpkg-dev fakeroot patch` to the tools; the action before the build; the first 12 characters of `MINT_ISO_SHA256` at the end of the cache key of Mint's ISO, or a wrong file in the cache would stop every build until somebody deletes it by hand; `timeout-minutes: 60` for the job. The step "Build the Xfce panel plugin" is there since 1.6.0 and stays. `iso-branch.yml`: on push to `caramos-1.7-packages` with paths `build.sh`, `scripts/**`, `config/**`, `assets/grub/**`, `tools/build/**`, `.github/workflows/{build,iso-branch}.yml`; one job `uses: ./.github/workflows/build.yml`, `permissions: contents: write` (what the called file asks for), no `secrets:`. A path filter in `build.yml` itself would also filter `main`, where every commit to be tagged needs its own green build (AGENTS.md).
- [ ] **Step 5: Run** the `tools/build` suite; `actionlint` on the three workflows. On the PR `desktop-piuparts` must be green with the action. After the merge the controller starts "Run workflow" on the branch with `test_n` 0 and `compression` `lz4`: two green ISOs named `…-test0-…`, still built the old way.
- [ ] **Step 6: Commit.** `[build] 1.7: Mint's ISO is checked against its hash; the ISO workflow takes a test number, a test ISO says so in its name`

### Task 3: A complete removal forgets the seed too (stream O, S; TC-PKG-09; can start now)

**Files:** Modify: `packages/caramos-ota/debian/postrm`, `packages/caramos-desktop/debian/caramos-settings-common.d/40-system.postrm` (a comment), `.github/workflows/desktop-piuparts.yml` (one `--ignore` goes); Create: `packages/caramos-desktop/tests/test_purge_and_seed.py`

`postrm purge` deletes the ledger today and leaves `/etc/caramos-release`, and `seed` refuses a computer that has the one without the other. So CaramOS installed again after a purge would run every old migration over the packages' files.

- **Before** `/var/lib/caramos-ota` goes: when the computer **runs on packages**, delete `$DPKG_ROOT/etc/caramos-release`, then `$DPKG_ROOT/var/lib/caramos/handover-done`, then the folder `var/lib/caramos` when it is empty. It runs on packages when `var/lib/caramos-ota/migrations.json` is a regular file with a `seeded` record (`grep -q '"seeded": {'`, the form `save_ledger` writes), **or** when `var/lib/caramos/handover-done` exists: the two marks of `seed.runs_on_packages`. The second one alone is every computer that came from 1.x and was handed over (4b). No Python: at purge caramos-ota's own files are gone. The `rm -rf` of the ledger's folder takes `$DPKG_ROOT` too.
- In this order a purge that was cut is finished by the next one: the ledger, which says "seeded", goes last.
- **Only this script deletes `handover-done`.** `caramos-settings-common` leaves it alone in its own removal and purge, whichever package is purged first; a comment there says so. `var/lib/caramos/accounts.json` (4b) stays: it says which accounts are older than the packages, and that is still true after a new installation.
- On a 1.x computer that was not handed over (a ledger that migrations wrote, no mark) the release file stays, as today: reinstalling caramos-ota there must still find the version.
- `/var/log/caramos-ota` stays on purpose, for support. That answers finding 5 of `qa-runs/phase-2.md`.

- [ ] **Step 1: Write the failing tests** (`FakeRoot` and `ota_deb()` of `tests/harness.py`). caramos-ota is only unpacked into the fake root, so the test runs `packages/caramos-ota/debian/postrm purge` itself, with `DPKG_ROOT` set and an empty `systemctl` first in `PATH`:
  - `test_purge_then_install_seeds_again`: install the Xfce set, purge all, run the postrm, install again → `/etc/caramos-release` and a ledger with `seeded.by` are there, all timestamp migrations "superseded by package".
  - `test_purge_after_a_handover_seeds_again`: the same with a ledger **without** `seeded` and only `handover-done`, with the postrm before and after the purge of the other packages → seeded again, the mark gone.
  - `test_purge_keeps_a_1x_release_file`: a ledger without `seeded` and no mark → the file stays, byte for byte. `test_remove_alone_keeps_all_three`. `test_a_cut_purge_is_finished`: with the release file already gone, a second run removes the rest.
- [ ] **Step 2: Run** `make -C packages/caramos-desktop test` → the first two fail. **Step 3: Implement**, with the comment in `packages/caramos-desktop/debian/caramos-settings-common.d/40-system.postrm`. **Step 4: Run** → OK; caramos-ota's suite and `desktop-piuparts` green; its `--ignore=/etc/caramos-release` goes.
- [ ] **Step 5: Commit.** `[build] caramos-ota: a purge takes the version file of a computer that runs on packages, so a new installation is seeded again (TC-PKG-09)`

### Task 4: No test needs the old overlay (stream O, M; can start now)

Migrations keep running on 1.x computers after 1.7.0, so their tests keep their meaning: "the migration ends where the last 1.x ISO started". They get their own copy of that ISO's files. Without it 33 tests would skip and nobody would notice.

**Files:**
- Create: `packages/caramos-ota/tests/data/iso-1x/{common,xfce}/…` (the overlay files the tests read, same relative paths), `packages/caramos-ota/tests/iso_1x.py`
- Modify: the test files of the table; `packages/caramos-desktop/tests/{test_fakeroot_install.py:43-44,test_order_and_apps.py:24}`; `tools/build/tests/test_adoption_tables.py:551`

**Interfaces:** Produces `iso_1x.COMMON: Path`, `iso_1x.XFCE: Path`, `iso_1x.packages(edition: str) -> list[str]` (the content of the two package lists, as constants). The copy is made from the branch as it is, with CaramOS 1.6.0's overlay. A later merge of `main` that changes one of these files in the overlay changes the copy too (Task 8 writes that into the README's merge list).

| Test files | Change |
|---|---|
| Read overlay files as data: `test_{calculator_thousands,clipboard_history,copyq_autostart_migration,keep_lotus_settings_migration,lighten_cinnamon_session,lighten_session_migration,lighten_xfce_session,lock_screen_later,migration_desktops,mint_update_welcome_page,nemo_new_menu,open_document,print_queue,print_screen,screenshot_shortcuts_migration,show_desktop,show_trash_on_desktop,smooth_busy_cursor,system_monitor_graphs,taskbar_desktop_defaults_static,taskbar_restore_migration,theme_setup_first_login_only,timed_screenshot,vietnamese_dates,whisker_caramos_first,whisker_favourites_fallback,windows_shortcuts,xfce_control_center,xfce_event_sounds,xfce_lunar_clock,xfce_panel_islands,xfce_power_button,xfce_restore_look,xfce_round_menus,xfce_super_d_super_e,xfce_terminal,xfce_windows_open_centred,zz_override,help_applet}.py` | the path comes from `iso_1x`; the `skipUnless(config/ exists)` goes |
| Read a package list: `test_{ddc_brightness,windows_transfer,clipboard_history,copyq_autostart_migration}.py` | `iso_1x.packages()` |
| Assert the text of hook 0100, 0150, 0170 or 0200 (or that a hook does not exist): `test_{fastfetch,forced_locale_migration,help_applet,keep_lotus_settings_migration,lotus_source_migration,nemo_actions_migration,print_queue,show_desktop,smooth_busy_cursor,start_menu_keeps_typing,taskbar_desktop_defaults_static,taskbar_restore_migration,xfce_panel_islands}.py` | the assertion goes, the rest of the test stays; packages hold it now (2c and 2d coverage tests). `test_forced_locale_migration` and `test_xfce_language` keep theirs on hook 0100: the locale part stays |
| Assert the text of `customize.sh` or `ota_bootstrap.sh`: `test_{app_center_integration,fastfetch,hide_software_manager,print_queue,show_desktop,start_menu_caramos_first,start_menu_keeps_typing,xfce_desktop_menu_words,xfce_panel_islands}.py` | the assertion goes. What it guarded is in Task 1's `versions`, `paths` and `packages`, or in 2c's TC-DEF-07 tests; for `start_menu_caramos_first` in 2d's `test_spice_patches_match_migrations` |
| Asks only that an overlay file exists: `test_customize_packaging.py:500` (`caramos-theme-apply`) | the two lines go: the login script it guards runs that program only when it is there, and 2d's defaults hold its values |
| Live-only files: `test_app_center_integration.py:29`, `test_iso_root_label.py`, `test_start_menu_caramos_folder.py` | stay on `config/`; the skip of the last becomes: skip only when `packages/caramos-ota` is alone in its tree |

- [ ] **Step 1: See today's state.** In a scratch copy of the tree delete from `config/` what "What stays" lists as going, run caramos-ota's suite with `-v`, and keep the list of failing and newly skipped tests (69 before 1.6.0 came in; the table is by file, the list decides).
- [ ] **Step 2: Add** `test_iso_1x.py`: `test_no_test_reads_the_old_overlay` (no file of `tests/` names a path under `config/includes.chroot.xfce`, `config/packages`, hook 0150 or 0170, nor one under `config/includes.chroot/` outside the "stays" table) → fails. **Step 3: Change** the tests, one row of the table at a time. **Step 4: Run** the suite in the tree and in the scratch copy: the same number of tests, no failure, no new skip against a run on the branch before the change. `ota-launchpad` now runs the tests it used to skip for want of `config/`.
- [ ] **Step 5: The three outside caramos-ota.** The two of `caramos-desktop` get the names as constants in the test (`APPS`, `XFCE_APPS`); `test_ms16_lotus_source` reads the hook with `git show v1.5.4:config/hooks/live/0150-fcitx5-lotus.hook.chroot`, as `test_ms16_overlay_files` next to it does with the overlay.
- [ ] **Step 6: Commit.** `[build] caramos-ota: the tests carry the last 1.x ISO's files, none reads the overlay or skips without it`

### Task 5: Test builds of `caramos-desktop` go to the test PPA (stream U, S; TC-PKG-08, 13; can start now)

The recipe sends them to the main PPA (owner, 20/12, when there was no test PPA). Since 21/12 there is one, and TC-OTA-05 needs both packages side by side. Plans 3, 4a (release) and 4b count on this task; 4a (release) puts one upload command for all packages in its place later.

**Files:** Modify: `packages/caramos-desktop/Makefile:79-112`, `packages/caramos-desktop/README.md:140`, `packages/caramos-desktop/tests/test_upload_test.py`, `docs/caramos-1.7-packages/{plan-phase-2.md,qa.md}` (the sentences that name the main PPA)

- The `dput` line names `ppa:vietnamlinuxfamily/caram-os-test`, written out, with `-c /etc/dput.cf`; before it `packages/caramos-ota/tools/test-ppa-exists.py`, as caramos-ota's recipe does. `tools/released-on-ppa.py` and its call go: a test PPA has no released package to protect. Everything else (N valid, `.changes` of exactly this N and this source) stays.

- [ ] **Step 1: Failing tests:** `test_goes_to_the_test_ppa_only` (a `dput` stub records its arguments; `PPA=` in the environment and on the command line change nothing), `test_no_answer_from_launchpad_refuses`. **Step 2: Run** → fail. **Step 3: Change. Step 4: Run** `make -C packages/caramos-desktop test` → OK; `make -C packages/caramos-desktop -n upload-test N=1` prints the test PPA and no other `dput`. **Nothing is uploaded in this task.**
- [ ] **Step 5: Commit.** `[build] caramos-desktop: upload-test sends test builds to the test PPA only`

### Task 6: The `.deb` files of an image, on any builder (stream T, M; after Task 2)

**Files:**
- Create: `scripts/local_debs.sh`, `tools/build/tests/test_local_debs.py`
- Modify: `Dockerfile`, `docker-compose.yml`, `Makefile` (its `sudo` calls), `scripts/utils.sh` (`install_deps`), `.github/workflows/desktop-piuparts.yml` (the seven files come from here, artwork from Task 2's action), `.gitignore` (`packages/caramos-artwork/dist/`)

**Interfaces:**
- Consumes: `build_caramos_ota_deb`, `build_caramos_app_center_deb` (`scripts/ota_bootstrap.sh`), `tools/build/{stamp_test_build,local_repo}.py`, `CARAMOS_ARTWORK_DEB` (Task 2, optional).
- Produces: `build_local_debs <edition> <out> [--without-app-center]`: `<out>` (new or empty) becomes a repository of `local_repo.py write` with caramos-ota, the six of `caramos-desktop`, `caramos-artwork`, `caramos-app-center`, and on Xfce every package of `packages/{xfce4-caramos-plugin,xfce4-docklike-plugin,xfdesktop4}/build/*.deb` that is there. `desktop-piuparts` calls it once, with `cinnamon` and `--without-app-center` (nothing there installs it); that repository serves both its bases. Without the option a missing submodule stops the build. With `CARAMOS_NOCHECK=1` all builds get `DEB_BUILD_OPTIONS=nocheck`.
- `local_debs.sh` sets `SCRIPT_DIR` to the top of its own repository when nobody has: the functions it calls read it, and only `build.sh` sets it today.
- Produces: **the same build inside and outside Docker.** `Makefile` gets `SUDO := sudo --preserve-env=MINT_EDITION,CARAMOS_TEST_N,CARAMOS_ARTWORK_DEB,CARAMOS_NOCHECK,CARAMOS_ISO_ANY`, used by every target that runs `build.sh`, those in the container too; `docker-compose.yml` names the same five under `environment:` without a value, which passes on what the host has set. `CARAMOS_ARTWORK_DEB` is a path below the repository, or the container does not have the file.

How each is built:
- `caramos-desktop`: one stamped copy (`stamp_test_build.py --repo … --out … --package caramos-desktop --auto`), then `dpkg-buildpackage -us -uc -b` with `nocheck`; its tests are the PR checks' job.
- `caramos-artwork`: `CARAMOS_ARTWORK_DEB` when given (its name and version must equal the changelog's, else stop); else `packages/caramos-artwork/dist/`, when `inputs.sha256` there equals the hash of the inputs (`debian/` without `content-history`, `files/`, `vendor/*.tar.xz`: mode, path, content or link target, sorted); else built in a copy (5 to 20 minutes, said on the screen) and kept there. No git: inside Docker a worktree's `.git` points outside `/app`.
- `xfce4-caramos-plugin` needs some twenty `-dev` packages, so it is not built here. When its changelog says `UNRELEASED` and `build/` has no `.deb` of that version, stop with: `make -C packages/xfce4-caramos-plugin deb`. When it is released, the PPA has it, and Task 1's `versions` check catches a PPA that is behind.
- `Dockerfile` gains `build-essential debhelper dpkg-dev fakeroot gettext patch strace python3-pil`; `install_deps` installs the same names and looks for `dpkg-scanpackages`, `patch`, `strace` too.

- [ ] **Step 1: Write the failing tests** (bash through `subprocess`, with stub `packages/*/` trees and stub build commands on `PATH`): `test_repository_holds_the_edition` (Cinnamon has no Xfce plugin), `test_app_center_left_out_only_when_asked`, `test_unreleased_plugin_without_deb_stops` (the message has the command), `test_wrong_artwork_deb_is_refused`, `test_artwork_is_reused_until_an_input_changes` (content, mode and link target each), `test_working_tree_stays_clean` (no file under `packages/` changes but `dist*`), `test_finds_its_own_root` (called without `SCRIPT_DIR`, from another folder), `test_docker_and_sudo_pass_the_same_variables` (the two lists are equal, and no recipe calls `sudo ./build.sh` without them).
- [ ] **Step 2: Run** → fail. **Step 3: Implement. Step 4: Run** the suite. In Docker, after `git submodule update --init packages/caramos-app-center` and `docker compose build builder` (this task changes the image): `docker compose run --rm builder bash -c '. scripts/config.sh; . scripts/utils.sh; . scripts/ota_bootstrap.sh; . scripts/local_debs.sh; CARAMOS_NOCHECK=1 build_local_debs cinnamon /tmp/r && ls /tmp/r'` → 9 `.deb` files, `Packages`, `Release`. `MINT_EDITION=xfce docker compose run --rm builder sudo --preserve-env=MINT_EDITION bash -c 'echo $MINT_EDITION'` → `xfce`. `desktop-piuparts` green.
- [ ] **Step 5: Commit.** `[build] 1.7: build_local_debs makes the packages of an ISO and their local repository`

### Task 7: The reference ISOs, built the old way (stream I, S; TC-ISO-04; the controller; can start now)

Built **once**, from the branch as PR #366 left it: CaramOS 1.6.0 with overlay, hooks and migrations. What moves on until Task 8 (newer packages from Ubuntu, Mint and the PPA, pull requests in caramos-ota) is told apart by the comparisons themselves: a newer version is no fault, an older one is (Task 1), and Task 11 turns the newer ones into rules.

**Files:** Modify: `docs/caramos-1.7-packages/qa-runs/phase-2.md` (new section "2e", in Vietnamese)

- [ ] **Step 1: The branch `caramos-1.7-iso-reference`,** from `d9184585` (the merge of PR #366), with one commit that changes `build.yml` only: the build step always runs `./build.sh --release` (TC-ISO-07 compares sizes, and only `xz` compares with a release), and a step after it prints the sha256 of Mint's ISO, which must be the value of the facts table. Nobody else commits to it; it is deleted in Task 16.
- [ ] **Step 2: Build both editions** with "Run workflow" on that branch.
- [ ] **Step 3: Keep them** outside the repository, in `/home/dungleviet/caramos-dev/caramos-1.7/iso/reference/`, with `SHA256SUMS` checked after the download. The workflow keeps its copy only 7 days.
- [ ] **Step 4: The released 1.6.0 ISOs as a second reference,** in `…/iso/1.6.0/`, 6 GB: from `https://download.caramos.vietnamlinuxfamily.net/CaramOS-1.6.0-<edition>-amd64.iso`, not from the landing page's `/tai/`, which counts downloads; checked against `SHA256SUMS` and `SHA256SUMS-xfce` of the GitHub release (`5f21afd0…50a6`, `1dd675df…4e90`). They say what people really have: `iso_image.py files` (once Task 1 is merged) between them and the first reference shows whether the branch's old way still gives 1.6.0, and their sizes are the ones TC-ISO-07 is about. 2b's Task 9 reads the same two files.
- [ ] **Step 5: Record** commit, run, sizes and sha256 of all four; take each ISO's `casper/filesystem.size` and, from its squashfs, `var/lib/dpkg/status`, and write its real manifest with `iso_image.py manifest` (once Task 1 is merged: CaramOS ships Mint's manifest unchanged until Task 8).
- [ ] **Step 6: Commit.** `[docs] CaramOS 1.7: the reference ISOs of phase 2e`

### Task 8: The switch (stream S, L; TC-ISO-01, 04, 06, 07; M5)

One pull request: with the overlay and the packages both in one build, CaramOS's logos and `caramos-branding`'s links would meet at the same paths.

**Waits for:** see "Parallel streams". Two parts that work on the old build too are done before: the ISO's name and block size (Task 2), Docker and the variables (Task 6). Before starting, run `make -C packages/caramos-desktop test`: 2c's `test_every_path_has_one_row` and 2d's `test_nothing_unexplained` must be green, or an overlay file still has no owner.

**Files:**
- Create: `scripts/packages.sh`, `tools/build/image-files.tsv`, `tools/build/tests/test_image_files.py`, `config/includes.chroot/usr/lib/caramos/typing-off.xsession`, `packages/caramos-desktop/tests/test_typing_off.py`
- Modify: `build.sh` (sources, `validate_customized_rootfs`, `quick`), `scripts/{customize,ota_bootstrap,overlay,repack,extract,config,utils}.sh`, the four hooks, `config/includes.chroot/usr/lib/caramos/typing-off.sh`, `tools/build/expected-files.tsv`, `docs/caramos-1.7-packages/README.md` (merge list), `.github/workflows/pr-checks.yml:224` (nothing if the loop still matches), `packages/caramos-ota/tests/test_xfce_panel_islands.py`, `packages/caramos-ota/tools/{khe-frames,build-busy-cursor}.py`, `packages/caramos-desktop/tests/` of 2d's overlay comparisons
- Delete: everything "What goes" lists

**Interfaces:**
- Consumes: Task 1's commands, Task 2's `name_output_iso`, Task 6's `build_local_debs`; from 2c Task 9 `payload/caramos-settings-common/etc/apt/{sources.list.d/fcitx5-lotus.list,keyrings/fcitx5-lotus.gpg}`; from 2c Task 6 `/etc/default/grub.d/60_caramos.cfg` and the Plymouth alternatives `caramos` (300) and `caramos-khe` (310, caramos-ota's theme); from 2d Task 7 `/usr/share/caramos/xfce`; from 2d Task 10 `Recommends: xfce4-docklike-plugin, xfce4-caramos-plugin` of `caramos-settings-xfce`; from 2d Task 11 `xfdashboard` in the Xfce metapackage's `10-apps.recommends` (it would also come through the plugin, below).
- Produces: `step_install_packages`, `step_image_finish`; `build/edition`, written by `step_extract`; the marker `build/customized`, empty, which means: every step of `step_customize` ended well on this tree. `build.sh`'s clean modes and `step_extract` remove it.

**One path for every build.** `step_customize` always runs all of its steps, on a fresh tree and on one that was customised before; `make build`, `make customize-only` and `make quick` differ only in what comes before and after. In this order; a failing command stops the build:

1. **Remove the marker**, before anything else. Stop when `build/edition` is not `MINT_EDITION`: "this work tree is the Cinnamon edition; run `make clean-work` first". `mount_chroot` (it also gives the image a `resolv.conf`, which step 13 of the last run took away); `cleanup_chroot_package_state` without its `package-data-downloads` lines (Mint 22.3 has no such file), and with `dpkg --configure -a` that may take its time and may fail the build.
2. `build_local_debs "$MINT_EDITION" build/debs`, a new folder each time.
3. **Sources in the image:** the repository copied to `/tmp/caramos-local`, its line in `/etc/apt/sources.list.d/zz-caramos-local.list`, its pin in `/etc/apt/preferences.d/zz-caramos-local.pref`; `caramos-ppa.sources` and `/usr/share/keyrings/caramos-archive-keyring.gpg` from `packages/caramos-ota/`; the two Lotus files from the payload; all 0644 root. Same bytes as the packages', so dpkg takes them over without a question. Then `apt-get update --error-on=any`.
4. **Mint's apps out:** of `libreoffice*`, `thunderbird`, `hexchat`, `drawing`, `hypnotix`, `rhythmbox`, those `dpkg-query` lists as installed: `apt-get purge -y`, then `apt-get autoremove -y`. Without today's `|| true`.
5. **Our packages:** `apt-get install -y --no-install-recommends --reinstall --allow-downgrades` for `caramos-desktop-$MINT_EDITION`, `caramos-settings-$MINT_EDITION`, `caramos-settings-common`, `caramos-branding`, `caramos-artwork`, `caramos-ota`, `caramos-app-center`, all from the local repository. `--reinstall` because the version stays `~test0` whatever changed in a package.
6. **Newer than Mint's image:** `apt-get install -y --only-upgrade` for `ca-certificates curl wget xz-utils liblzma5 file unzip fontconfig power-profiles-daemon` (24/12/2026: also `firefox`, and after it `firefox-locale-vi` by name). Hook 0100 and a migration did this without saying so, and without it a new computer has root certificates of 2024 and curl without its security fixes until its first system update. The list stands in `packages.sh` with this reason. A name that is missing in it is found by `iso_image.py changes` (Step 6 below), which fails on every version lower than the reference's.
7. **What our packages recommend:** on Xfce first `xfdesktop4 xfdesktop4-data`, by name and with every local `.deb` of the three Xfce folders; then the names of `iso_image.py recommended`, `apt-get install -y --no-install-recommends <names>`, and again until it prints nothing. More than three rounds stop the build.
8. `apt-mark manual` for the six names of Task 1's check `manual` and `caramos-app-center`; `apt-mark auto caramos-artwork`, which only step 5 named.
9. `step_overlay`, then the hooks, with `CARAMOS_VERSION` as it is.
10. `step_image_finish`: `dconf compile /etc/dconf/db/local /etc/dconf/db/local.d` (it needs no bus; `dconf update` would talk to the builder's), `rm -f /var/lib/caramos-ota/dconf-update-pending`; `gtk-update-icon-cache -f /usr/share/icons/hicolor`. Schemas and fonts are done by dpkg's triggers.
11. The build's sources, pin, `/tmp/caramos-local` and `/var/lib/apt/lists/*caramos-local*` out.
12. `iso_image.py check-root build/squashfs … --version <PRODUCT_VERSION> --manifest-remove build/custom/casper/filesystem.manifest-remove`.
13. The clean-up of today, unchanged (it also removes `/etc/resolv.conf`; the installed system makes it again, as now), and `umount_chroot`. Then the marker.

Every `apt-get` and `dpkg` call in the image goes through one function, `chroot_apt`: `DEBIAN_FRONTEND=noninteractive`, today's lock timeout, standard input closed. A question from debconf then takes its default, and one from dpkg about a configuration file stops the build instead of waiting for ever: in this build it is always a fault. No `--force-conf*`.

Elsewhere:
- **`repack.sh`:** `step_repack_squashfs` stops without the marker and names `make customize-only`. After mksquashfs, `iso_image.py manifest` into `casper/filesystem.manifest`; before xorriso, `check-medium`.
- **`make quick`:** the boot configuration, `step_customize` with `CARAMOS_NOCHECK=1`, repack. Minutes instead of seconds, and always the content of the packages. `validate_customized_rootfs` goes. Who changed only a file of the live medium takes `make overlay`, then `make repack`.
- **`make overlay`:** copies the live-only files, nothing else.
- **Hooks 0100, 0200:** both patches and heredocs that stay are moved, not rewritten: compare with `git diff --color-moved`.
- **README, "Khi merge `main`":** three lines, in Vietnamese, for the hotfixes that still come from `main`: a conflict on a deleted file of `config/` means that the change goes into the package that has the file now (2c's and 2d's coverage tables) and into Task 4's copy; a new file there needs a row in `image-files.tsv` or a package; a new line in a deleted function of `ota_bootstrap.sh` becomes a check in `iso_image.py`.

**Typing switched off for somebody who does not type Vietnamese.** 1.6.0's `typing-off.sh` changes `/etc/skel/.config/fcitx5/config`, on the live session and, through `60caramos_language`, on a computer installed in English. From 2c Task 9 on this is a conffile of `caramos-settings-common`: its next change would ask a question or leave a `.dpkg-dist` on every such computer. So `typing_off ROOT` writes only where no package owns the file, and the two scripts that call it stay as they are:
- the accounts that are there: `ROOT/home/*/.config/fcitx5/config`, as today;
- the accounts made later: `typing-off.xsession` is copied to `ROOT/etc/X11/Xsession.d/95caramos-typing-off`. At an account's first login, before the desktop and Fcitx start, it sets `ActiveByDefault=False` when `~/.config/fcitx5/config` is still byte for byte the one in `/etc/skel`, then writes the mark `~/.local/state/caramos/typing-off` and never acts again for this account, also when the file was the person's own. It is sourced under `set -e`: nothing in it may fail.

The file is only on computers installed that way and in that live session. No package changes.

- [ ] **Step 1: Write the failing tests** (`test_image_files.py`, no root):
  - `test_every_config_file_has_a_reason`: each file of `git ls-files config` matches exactly one row of `image-files.tsv`, each row matches a file, each has a reason; `config/includes.chroot.xfce` does not exist.
  - `test_hooks_only_do_image_work`: the hooks are exactly 0100, 0200, 0250, 0900; none contains `wget`, `curl`, `apt-get install`, `os-release`, `lsb-release`, `linuxmint/info`, `caramos-release`, `migrations.json`, `|| true` after `update-initramfs`.
  - `test_order_of_the_build`: in `step_customize` the packages come before the overlay, the overlay before the hooks, the check before the marker; no script calls `caramos-ota-update`.
  - `test_every_apt_call_is_chroot_apt`: no other `apt-get` or `dpkg --configure` in `packages.sh`, `customize.sh` and the hooks.
  - `test_sources_are_the_packages_own_bytes`: the four files of step 3 equal those in the built .debs.
  - `test_unknown_ubiquity_source_stops`: hook 0250's Python on a changed `misc.py`, `gtkwidgets.py`, `ubi-partman.py` in a temporary folder → exit 1 each; on Mint 22.3's three files (committed as test data under `tools/build/tests/data/ubiquity-22.3/`, GPL-2+, with the package's copyright file) → patched, and a second run changes nothing.
  - `test_customize_always_reinstalls`: with stubs for `chroot`, `mount` and the builds, which write down their calls, on a tree with and without the marker: the same calls, `mount_chroot` before the first `apt-get`, `--reinstall` with the names of our packages. `test_marker_goes_first`: a stub that fails at each step in turn leaves no marker, and `step_repack_squashfs` then stops. `test_another_editions_tree_stops`. `test_recommended_until_nothing_is_left`: a stub that names one package more each time stops after three rounds.
  - `test_typing_off.py`, with the harness of `caramos-desktop`: `test_no_question_after_an_english_installation`: `caramos-settings-common` installed, `60caramos_language` run on the fake root (`CARAMOS_TARGET`, `CARAMOS_CMDLINE`, `CARAMOS_LIB`) with `LANG=en_US.UTF-8`, then the package upgraded with another `config` → the new content, no `.dpkg-dist`; the account that was there has typing off. `test_a_later_account_starts_with_typing_off` (the login script on a home made from `/etc/skel`); `test_it_acts_once` (switched on by the person, next login → stays on); `test_a_persons_own_file_stays`; `test_vietnamese_installation_has_no_such_file`.
- [ ] **Step 2: Run** `python3 -B -m unittest discover -s tools/build/tests -t tools/build -p 'test_image_files.py' -v` → fail. **Step 3: Implement**, deletions last.
- [ ] **Step 4: Point the last readers at the packages.** `test_xfce_panel_islands.py` reads `packages/caramos-desktop/payload/caramos-settings-xfce/usr/share/caramos/xfce/`: caramos-ota's css must fit the panel that new machines get (skipped on Launchpad, which has no neighbour). `khe-frames.py`, which draws the frames of `caramos-khe`, takes its logo by default from the overlay's `backgrounds/caramos/animation-0001.png`: it now reads `packages/caramos-desktop/payload/caramos-branding/usr/share/plymouth/themes/caramos/animation-0001.png` (2c Task 6), the same bytes (sha256 `71007dfb…`); `khe-frames.py --check` ends as before. The comment in `build-busy-cursor.py:15` names `caramos-artwork` instead of hook 0100. 2d's `test_theme_script_is_covered`, `test_shortcuts_equal_the_overlay` and `test_equal_to_the_overlay` skip by design now: delete them.
- [ ] **Step 5: Run** all suites of "Test commands". `git grep -nE 'includes\.chroot\.xfce|config/packages|caramos-customized|0150-fcitx5|0170-cinnamon|CARAMOS_MIGRATION_BASE'` lists only documentation (Task 10), migrations' comments, `data/known-checksums.tsv`, the adoption tool's reads of old tags, and Task 1's check. Code can also put such a path together from pieces, so a second look: `git grep -n 'includes\.chroot' -- '*.py' '*.sh' '*.yml' Makefile`, and every path in it that is code, not a comment, still exists or is read from an old tag.
- [ ] **Step 6: Build and compare.** In Docker on the workstation, one edition at a time (`MINT_EDITION=xfce` needs the plugin's `.deb`): `iso_image.py` prints no `FAIL`. Against Task 7's reference, for each edition: `changes <reference manifest> <new manifest>` and `files <reference>.iso <new>.iso` → no line without a row. A real difference gets a row with its reason in `expected-packages.tsv` or `expected-files.tsv`, or an owner in 2c's or 2d's packages; it is never waved through, and no row is wider than what it explains. Expected here: the places that moved to `/usr/share/caramos` and `/usr/libexec/caramos`, the overlay's old pictures, `/etc/caramos-customized`, the unused slide pictures, 2c's and 2d's "Golden differences".
  Then what no stub shows, once, on one edition: `make quick` after a changed line in a package → the new line is in the ISO; `make quick` stopped with Ctrl+C in step 5 → `make repack` refuses, and the next `make quick` ends well or says what to do.
- [ ] **Step 7: Boot it once,** before the PR: `qemu-system-x86_64 -m 2048 -enable-kvm -cdrom <iso>` to the live desktop, both editions, a screenshot each for the PR.
- [ ] **Step 8: In CI,** "Run workflow" on the task's branch, `compression` `xz`: green, sizes at most 3% above those of the released 1.6.0, 3,081,651,363 and 2,963,455,221 bytes (TC-ISO-07). Note the minutes per edition (today about 10).
- [ ] **Step 9: Commit.** `[build] CaramOS 1.7: the ISO is built from the packages; overlay and hooks keep only what the live medium needs (TC-ISO-01, 06, 07)`

### Task 9: Every picture on the ISO has a source or stops a release (stream P, S; TC-PKG-14; can start now)

**Files:** Create: `config/copyright`; Modify: `tools/unconfirmed_copyright.py:94`, its tests in `packages/caramos-desktop/tests/test_pictures.py:63-83`, `assets/grub/make-background.py:20`, `assets/grub/copyright`; Delete: `slides/icons-app/{animation-0036,splash,wps}.png`, `slides/screenshots/splash.png`

- `config/copyright` (DEP-5): one stanza per picture of `ubiquity-slideshow/`, with a source found in `git log`, in the file itself or on the project's own page. `screenshots/bg.png`: `Copyright: unconfirmed`, `License: unconfirmed`, first committed 2026-06-26 in `35d3a2b8`. The logos of Facebook, Zalo, GitHub, Google Chrome and ONLYOFFICE are marks of their owners, shown to name the app: say so in a `Comment`; a file whose licence cannot be found is `unconfirmed` too, not guessed. 1.6.0's English slides use the same pictures. `assets/grub/copyright` gets a stanza for 1.6.0's `loading.png`, which `packages/caramos-ota/tools/khe-frames.py` draws from CaramOS's own logo.
- `unconfirmed_copyright.py` reads it like `assets/grub/copyright`, and so does `default_copyright()` in `test_pictures.py`, which repeats the tool's list of files. `make-background.py` takes the lotus picture as its argument; its help and `assets/grub/copyright` give `git show v1.5.4:config/includes.chroot/usr/share/backgrounds/caramos/elegant-lotus-drawing-stockcake.jpg`, since the overlay's copy goes in Task 8.

- [ ] **Step 1: Failing tests:** `test_slideshow_pictures_have_a_stanza` (every picture under `config/` and every one in `assets/grub/`, none twice; a picture without one fails), `test_no_unused_slide_picture` (each is named in a slide's html or css), and the expected list in `test_pictures.py` with `config/copyright: screenshots/bg.png`. **Step 2: Run** → fail. **Step 3: Write** the file, delete the four. **Step 4: Run** → OK; `python3 -I tools/unconfirmed_copyright.py` exits 1 and names `bg.png`; branch builds are not stopped.
- [ ] **Step 5: Commit.** `[assets] The pictures of the installer's slides have their sources written down; an unknown one stops a release (TC-PKG-14)`

### Task 10: What a contributor reads (stream S, M; after 8)

**Files:** Modify: `AGENTS.md`, `CONTRIBUTING.md`, `CONTRIBUTING_EN.md`, `README.md`, `README_EN.md`, `Makefile` (texts of `overlay`, `quick`, `customize-only`, `help`), `scripts/utils.sh` (`print_dev_help`), `docs/release-process.md`, `packages/caramos-artwork/README.md:5`, `packages/caramos-desktop/README.md:4`, `packages/fastfetch/README.md:33`, `packages/xfce4-docklike-plugin/README.md:43`, `packages/xfce4-caramos-plugin/README.md:574,583`, `tools/build/{README.md,piuparts-base.sh}` (comment on line 40)

The Vietnamese and the English files are each written for their reader, not translated from one another. They say:

| Someone wants to | Goes to |
|---|---|
| change a default, theme, panel or system file | `packages/caramos-desktop/` (its README, "How content gets into a package"), then `make quick` |
| add an app to the ISO | `10-apps.recommends` of the edition's metapackage |
| change icons, fonts, the theme | `packages/caramos-artwork/` |
| change the installer or the live session | `config/includes.chroot/` or a hook, with a row in `tools/build/image-files.tsv` |
| reach computers in use, until the handover is at 100% | a migration as well (`docs/release-process.md`) |

- [ ] **Step 1: Write** them; the flow drawings and the folder trees follow the new build. Say what `make quick` rebuilds and that it takes minutes, that `make overlay` and `make repack` are the short way for a file of the live medium, that `MINT_EDITION=xfce` needs `make -C packages/xfce4-caramos-plugin deb` first (on the host: it uses Docker), and that `CARAMOS_TEST_N` stays unset.
- [ ] **Step 2: Check:** `git grep -nE 'config/packages|includes\.chroot\.xfce|chạy.*migration.*rootfs|caramos-customized' -- '*.md' Makefile scripts` finds only history (`docs/caramos-1.7-packages/`, old reports) and the 1.6.x list of `release-process.md`. `make help` runs. One person or agent who has not seen this plan follows AGENTS.md to change the clock format on the Xfce panel and gets it into a work tree; what they stumble over is fixed.
- [ ] **Step 3: Commit.** `[docs] How CaramOS is built from packages: AGENTS, CONTRIBUTING, README, make help`

---

## The gate on virtual machines: Tasks 11 to 15

**The ISO.** Before Task 11, and again after each pull request in a package that comes out of Tasks 11 to 15, the controller starts "Run workflow" on the head of the branch with `compression` `xz`: nearly all of the ISO comes from the packages now, a change in a package starts no ISO build by itself, and piuparts knows neither the overlay nor the installer. On each such ISO `changes` and `files` are run against the reference before a machine is made from it.

**Common to all five.** Results go into section 2e of `docs/caramos-1.7-packages/qa-runs/phase-2.md`, one line per case: ISO (commit, run, sha256), what was done, what was seen, picture or log. Pictures go on the branch the project uses for PR screenshots, not into this one. A failure is fixed in the package or script that causes it, with a test, in a PR of its own; the case is then run again on a new ISO. Scripts stay in `/home/dungleviet/caramos-dev/qa-2e/` (not committed), made from `qa-2a/`.

**Machines:** `caram2e` 4096 MB, 4 CPUs; `caramxfce2e` 2048 MB, 2 CPUs; 40 GB qcow2, BIOS, no graphics driver (llvmpipe). Same preseeds as 2a (Vietnamese on Cinnamon, English on Xfce, `STATS=no`), so both ISOs give the same name, account and disk. Snapshot `first-login` after the first login has settled for five minutes.

**Hours,** one machine at a time (creation measured in 2a, the rest estimated from it):

| Task | VM hours | |
|---|---|---|
| 11 Golden | 5 | four machines at 34 or 28 minutes, four captures with pictures, one repeat |
| 12 Boot and installer | 5 | nine short boots, two offline and one UEFI installation, timing |
| 13 Cinnamon | 7 | with one installation from "CaramOS (English)" |
| 14 Xfce | 5 | three measured starts on each ISO |
| 15 Update and removal | 4 | plus waiting for Launchpad, with the VM off |
| 16 Again after fixes | 2 | |
| **Sum** | **28** | three to four days beside other work |

### Task 11: The golden comparison (stream V, L; TC-ISO-04, M5)

The files of both ISOs are compared already (Task 8, and "The ISO" above). This task is for what only a running system shows: what the installer and the first login do, the settings of an account, services, boot entries, and how it looks.

**Files:** Create: `docs/caramos-1.7-packages/golden-allow-2e.txt`

**Order,** with Task 7's reference (each machine is made, captured and shut down before the next): reference Cinnamon, new Cinnamon, reference Xfce, new Xfce. `caram2e` is one name used twice; the reference's captures are saved first, its disk is then deleted with `virsh undefine caram2e --snapshots-metadata --storage vda`.

- [ ] **Step 1: On each machine:** `qa_golden.py capture <reference|new>-<edition>` as root from a copied script; screenshots at 1366x768 and 1920x1080 thirty seconds after login (`tools/qa/README.md`, 3); the same on a second account, made and logged in once.
- [ ] **Step 2: Join the lists.** The tool takes one file, so: `cat golden-allow-2c.txt golden-allow-2d.txt golden-allow-2e.txt` for both, with `golden-allow-2c-cinnamon.txt` for Cinnamon only, and with `golden-allow-2c-xfce.txt` and `golden-allow-2d-xfce.txt` for Xfce only (23/12/2026: what only the Xfce image loses, for example Cinnamon's login entries, is a fault on Cinnamon, and its rules must not be read there; the same the other way round), and behind them the output of `iso_image.py changes … --rules`: one rule for each package that is newer because the new ISO was built later. That part is made for this pair of ISOs and not committed. A difference that comes from a pull request in caramos-ota after the reference gets a rule in 2e's file with that number. 2e's own rules, each with a reason: the packages of `expected-packages.tsv` (kind `packages`, and `manual` where it follows); `fcitx5*` and `libfcitx5*` on Xfce, now the CaramOS build; what is a new machine's own (creation times in a state file, for example); `/usr/share/package-data-downloads.disabled`, an empty folder; the four unused slide pictures; and caramos-ota's copy of the slides in `/usr/share/caramos-ota/slideshow` (92440efd: `apps.html`, `community.html`, `link/slideshow.css`, the five logos of other companies and the four unused pictures; vm-cin1 saw them on a computer in use, 23/12/2026). `golden-in-use-2c.txt` and `golden-in-use-2d.txt` are never joined here: they are for a computer in use (`plan-phase-4b.md`, Task 15), and on the two ISOs their records are the same.
- [ ] **Step 3: Compare** each edition: exit 0. Every line left over is one of: a fault (fix it), an invisible intended difference (a rule in 2e's file with its reason), a visible one (the owner's list below). A rule never has a pattern wider than what it explains. `not-captured` lines only for `efibootmgr` on a BIOS machine.
- [ ] **Step 4: The owner's list,** in Vietnamese in the PR, with a picture of before and after for each: the bold lines of 2c (1–6, 9 and 14) and 2d (1–7), and what Step 3 found. They were decided with their plans; here the owner sees them on a real screen. Pictures that differ by more than 0.5% are looked at by eye. The records of the bold lines stand at the end of `golden-allow-2c.txt` and `golden-allow-2d.txt`. On Xfce, open the window for the wallpaper and look at which pictures it shows (2c, line 6: seven older ones are gone from the folder). The wallpaper, the theme and the icons are looked at on every picture: the rules of 2d allow their keys in dconf, so a wrong one shows there only.
- [ ] **Step 5: Look at two things the plans left open:** the taskbar shows Files' own icon for an open Nemo window (2c: if not, a seventh entry in its Task 12 folders); Weather's and the Start menu's magnifier on the light and the dark theme (TC-CIN-05).
- [ ] **Step 6: Commit.** `[docs] CaramOS 1.7: the ISO built from packages equals the old one but for the differences on record (TC-ISO-04)`

### Task 12: Boot, live session, installer (stream V, M; TC-ISO-02, 03, 05, 09, TC-ID-06)

- [ ] **Step 1: TC-ISO-02.** Both editions in QEMU with 2 GB: BIOS; UEFI (`OVMF_CODE_4M.fd`); UEFI with Secure Boot (`OVMF_CODE_4M.ms.fd` and a copy of `OVMF_VARS_4M.ms.fd`, machine `q35,smm=on`; `mokutil --sb-state` says enabled). Pass: USB menu with CaramOS's name, the still logo and then the moving one, live desktop, in Vietnamese time. Also "compatibility mode" once, and "OEM install" starts as it does on the reference; its text stays as it is (owner, 15/12).
- [ ] **Step 2: TC-ISO-05,** each edition by hand on the live desktop: every page says CaramOS and never Linux Mint, with the real version; the slides run, in the language chosen on the first page; Vietnamese typing works in the name field; "Thoát" leaves without a crash window; "Cài CaramOS bên cạnh" with too little room explains it (hook 0250). Before the installer, on the live desktop: in Firefox and in the text editor, "Tiếng Việt" can be typed, and Ctrl+Shift switches it off and on.
- [ ] **Step 3: TC-ISO-03.** A machine without a network card, each edition: installs, restarts, first login shows CaramOS's desktop, the App Center's picker opens. `dpkg -l 'caramos-*'` equals the image's list, and `ubiquity` is gone.
- [ ] **Step 4: UEFI installation** of Cinnamon with Secure Boot, on a disk that already has another system's EFI folder (an Ubuntu one is enough): TC-ID-06 (`60_caramos.cfg`; Mint's file with the md5 dpkg records, as `50_linuxmint.cfg.distrib` and under no other name; `efibootmgr` has one entry "CaramOS"; after `update-grub` and `apt-get install --reinstall grub-efi-amd64-signed` no new entry); the menu lists both systems; the boot screen and the login screen by eye, at start and at shutdown.
- [ ] **Step 5: TC-ISO-09.** Live start on 2 GB, 2 CPUs, both ISOs of Xfce, three times each, from power-on to the panel's first line in the journal, host load under 4: median at most 5 s slower.
- [ ] **Step 6: Commit** the record. `[docs] CaramOS 1.7: boot, live session and installer of the new ISO`

### Task 13: The Cinnamon edition (stream V, L)

On `caram2e` from the new ISO, snapshot between groups.

- [ ] **Step 1: The fresh machine.** TC-ISO-08 (`caramos-ota --check` succeeds; the ledger is seeded, every timestamp migration "superseded by package", none ran in `/var/log/caramos-ota/`; `/etc/caramos-release` has the commit's `PRODUCT_VERSION`; `apt-mark showmanual` has the five of 4.1; the Update Center opens) and with it TC-MS-12's part for a machine. The boot screen is `caramos-khe`, at start and at shutdown. The four units `cups-browsed`, `kerneloops`, `fwupd-refresh.timer` off and `ModemManager` on after the first start, `earlyoom` and Lotus on (TC-DEF-09). TC-ID-01, 02 (exactly five diversions of `caramos-branding`), 03, 04, 07.
- [ ] **Step 2: Defaults and accounts.** TC-DEF-01, 05 (also in "Cinnamon (Software Rendering)": it starts, with its three new login entries, and Lotus starts once), 07 (`debsums` clean; no hidden entry comes back in the pinned favourites), 08 after a restart, 10 (greeter with readable account names; another background from Mint's settings stays after `apt-get install --reinstall caramos-branding`). TC-RUN-01, 09 (`auditctl` on `/usr/bin/dconf`), 10 (five runs of `97caramos-user-steps` under 200 ms, no Python in `strace -f`).
- [ ] **Step 3: CaramOS Looks,** which 1.6.0 brought and which no old test case has: the first login shows the welcome window and the question about the usual computer; one look is chosen, then "CaramOS cổ điển", then the default again; each time panel, Start menu (the CaramOS group first) and wallpaper are right, and after the next login still. `enabled-extensions` has `caramos-look@caramos` for a new account.
- [ ] **Step 4: An installation in English,** from the boot entry "CaramOS (English)": the live desktop is in English and starts with plain typing, Ctrl+Shift brings Vietnamese; the slides are the English ones; the installed system is in English with typing off. A second account, made there: typing off at its first login; switched on, it stays on at the next. `dpkg -V caramos-settings-common` names no file, `60caramos_language` is gone, and `/etc/skel/.config/fcitx5/config` is the package's.
- [ ] **Step 5: Cinnamon's patches.** TC-CIN-02 through `org.Cinnamon.Eval`: 32 px pinned icons, the running dot, tray order, 18 px tray icons, window counts and badges, the lunar calendar; TC-CIN-05.
- [ ] **Step 6: TC-DEF-02** on a clone with `xfce4` installed beside Cinnamon (QA-BOTH): neither session shows the other's defaults.
- [ ] **Step 7: REG-01, 02, 04–06, 08–17** as in qa.md. REG-01 also with LibreOffice installed from the App Center. REG-14 only against the local fake landing.
- [ ] **Step 8: Commit** the record. `[docs] CaramOS 1.7: the gate on the Cinnamon edition`

### Task 14: The Xfce edition (stream V, M)

On `caramxfce2e` from the new ISO.

- [ ] **Step 1:** TC-ISO-08; TC-DEF-09 with `ModemManager` off too; TC-ID-01, 02, 03, 07.
- [ ] **Step 2:** TC-DEF-01 (no dconf warning from `gsettings get`), 06 (`XDG_CONFIG_DIRS`; panel, Whisker, Docklike; folders open in Nemo; no Thunar in the menu), 07, 08, 10; TC-RUN-01, 09, 10; a locked session shows CaramOS's wallpaper; `earlyoom` runs and `zramctl` lists a device. CaramOS Looks as in Task 13 Step 3, and its hot corner opens xfdashboard.
- [ ] **Step 3: TC-PERF-01.** Reference and new ISO on identical machines, `MemTotal − MemAvailable` 60 seconds after login, three starts each, alternating: median at most 5 MiB more. TC-PERF-04, both editions: a new account's first login, from the greeter closing to the panel, three accounts each: at most 1 s more. Host load under 4, written down with the numbers.
- [ ] **Step 4:** REG-01 to 15 as they apply to Xfce (REG-03, 07 here only; 16, 17 not).
- [ ] **Step 5: Commit** the record. `[docs] CaramOS 1.7: the gate on the Xfce edition`

### Task 15: Updates, broken updates, removal (stream V, M; TC-OTA-05, TC-RUN-15, TC-CIN-03, 04, TC-PKG-09, 10)

**Waits for:** Tasks 3 and 5; **owner's OK** for the test uploads of Step 1. If 4a's Task 13 comes first, its two test builds and its fake landing serve here, and its record of TC-OTA-05 is linked instead of repeated.

- [ ] **Step 1: Two test builds** (the controller, owner's OK). An ISO of number N ("Run workflow", `test_n` N), then N+1 of `caramos-desktop` and caramos-ota on the test PPA, `caramos-desktop` first, both Published. N+1 carries one extra user step for TC-RUN-15. `upload-test` packs `HEAD`, so the step is one commit on a local branch that is never pushed and is deleted after the upload. From 4a's engine Task 6 on, both packages of an upload have the same N. Before the machine updates, `apt-get -s install` on it with the test PPA added must find every package that N+1 needs. One that is missing there and on the main PPA (`caramos-artwork` or `xfce4-caramos-plugin` with a new number: they are never stamped) goes to the test PPA with its own number, under the same OK, before `caramos-desktop`.
- [ ] **Step 2: TC-OTA-05** on both editions, installed from the ISO of number N, with the test PPA added as a second source: `systemctl start caramos-ota-check.service`; the log names the upgrade, `dpkg -l` shows N+1 of every package, artwork unchanged, no question, no `.dpkg-dist`. Migrations that `main` brought after the seed may run, until 4a's engine Task 10 makes the runner honour "superseded by package": read the difference with that in mind.
- [ ] **Step 3: TC-RUN-15,** by password login: the new step runs once before the desktop, and not again.
- [ ] **Step 4: Each package alone,** without the full set: `dpkg -i` of N+1 for common, branding and the edition's settings, one at a time and in reverse order; the machine starts and `dpkg --audit` is empty after `apt-get -f install`.
- [ ] **Step 5: TC-CIN-03, 04** on Cinnamon: a rebuilt `cinnamon` with a higher number, then one with a changed `applet.js` that no patch fits. Both come from a local repository.
- [ ] **Step 6: TC-PKG-10:** remove the meta, `caramos-ota --check` still works. **TC-PKG-09:** purge every CaramOS package, on both editions; expect what qa.md lists (the purge after a handover is Task 3's test, and 4b's on a machine), `/etc/caramos-release` gone, `/var/log/caramos-ota` there; restart and log in as plain Mint. Install the meta again: seeded, TC-ISO-08's points hold.
- [ ] **Step 7: Commit** the record. `[docs] CaramOS 1.7: updates and removal on machines from the new ISO`

---

### Task 16: Phase 2 is signed (stream Z, M; waits for everything and for the owner)

**Files:** Modify: `docs/caramos-1.7-packages/{qa-runs/phase-2.md,README.md,plan-phase-2.md}`

- [ ] **Step 1: Freeze a commit.** Run both ISOs on it with `xz`. Of Tasks 11–15, run again what the commits since touched, and always TC-ISO-04 and 08.
- [ ] **Step 2: CI links** on that commit: TC-PKG-01, 03, 04 (`test_above_caramos_ota_1_6` reads `ok` since 1.6.0 is in), 06, 07, 10–14; TC-MS-01 to 21 (TC-MS-16 with the older ISOs of 2b Task 9); TC-DEF-09's CI part; TC-APP-01 (job `app-center`); TC-REL-05. The newest daily runs of TC-CIN-01, TC-ID-08 and the rebuild alerts are green.
- [ ] **Step 3: TC-REL-01 again:** follow the 1.7.x list of `docs/release-process.md` with a clock on a made-up hotfix, up to the upload, which is not done. It must have fewer steps than the 1.6.x list.
- [ ] **Step 4: Put right in the record** the number of negative cases of TC-PKG-12 (12, not 13) in section 2a.
- [ ] **Step 5: The sign-off table** in section 2e: every case of the GĐ2 row of qa.md section 6 with result and link; P1 cases that did not pass (PKG-12, ID-07, CIN-05, DEF-07, DEF-08, RUN-10, ISO-06, ISO-07, PERF-04) each with a question for the owner. ISO-09 is P2: recorded, blocks nothing.
- [ ] **Step 6: PR** with the table, the owner's list of Task 11 and its pictures. **Owner's OK in that PR** signs phase 2; the controller does not merge it before.
- [ ] **Step 7: Afterwards** delete `caram2e` and `caramxfce2e` (`virsh undefine <vm> --snapshots-metadata --storage vda`), the branch `caramos-1.7-iso-reference`, the reference ISOs. The two ISOs of 1.6.0 stay while 2b or 4b needs them. `caram2a` and `caramxfce2a` only when 4a's Task 13 is done with them.
- [ ] **Step 8: Commit.** `[docs] CaramOS 1.7: phase 2 is ready to sign`

---

## Coverage: design

| Design | Task |
|---|---|
| 4.7 step 1 extract | 2 (hash), 8 (`build/edition`) |
| 4.7 step 2 local repository, Lotus source and key, the PPA's | 6, 8 |
| 4.7 step 3 install, recommended packages and upgrades by name | 1, 8 |
| 4.7 steps 4, 5; boot menus, volume label, 128K, manifest, size, caches, locale, time zone, hostname, app removal, first-run, Ubiquity | 1, 2 (128K), 8, 12 |
| 4.7 hooks and overlay, wallpapers without a source | 8, 9 |
| 4.7 package pool for an offline installation | 12 (TC-ISO-03) |
| 4.7 AGENTS, CONTRIBUTING, Makefile | 10 |
| 4.1, 4.1.2 marks, seed, no migrations on the image, purge | 1, 3, 8, 13, 14 |
| 4.8 stamping, same N, `test_n` | 2, 6, 15 |
| 5 M5 | 1, 8, 11–14 |
| 6 phase 2 item 1 (hooks, overlay), item 4 | 8, 11 |

## Coverage: the GĐ2 gate

| Cases | Task |
|---|---|
| ISO-01, 06, 07 | 1, 2, 8 (CI) |
| ISO-02, 03, 05, 09; ID-06 | 12 (05 in English: 13) |
| ISO-04 | 1, 7, 8 (files), 11 (machines) |
| ISO-08; MS-12 on a machine; DEF-09; ID-01, 02, 03, 07; DEF-01, 07, 08, 10; RUN-01, 09, 10 | 13, 14 |
| ID-04; DEF-02, 05; CIN-02, 05 | 13 (CIN-05 also 11) |
| DEF-06; PERF-01, 04 | 14 |
| CIN-03, 04; OTA-05; RUN-15; PKG-09, 10 | 15 (PKG-09 also 3) |
| REG-01 to 17 | 13, 14 |
| PKG-04 | 16 |
| PKG-08, 13 (test PPA) | 5, 16 |
| PKG-14 | 9, 16 |
| PKG-01, 03, 06, 07, 11, 12; MS-01 to 21; CIN-01; ID-08; APP-01; REL-01, 05 | 16 (links; REL-01 by hand) |

## Which tasks need what

| | Tasks |
|---|---|
| A VM | 11, 12, 13, 14, 15; 16 for repeats. Task 8 boots the ISO once in QEMU |
| Root or a privileged container | 8 (a full build) |
| GitHub's "Run workflow", by the controller | 2 (after the merge), 7, 8, 11, 15, 16 |
| The owner | 9 (source of one picture, before the release), 11 (sees the list), 15 (OK for the test uploads), 16 (signs) |
| An upload | 15 only, to the test PPA |
| A release or a tag | none |

## Decisions taken in this plan

- **One reference, built once, from the commit that brought 1.6.0.** Building it again whenever the branch moves would make each difference one of the switch, at the price of two builds and a new comparison each time. Instead the tools know a newer package from an older one.
- **`make quick` runs the whole of the package step.** A shorter way of its own had three faults on paper already: no name server, an old marker on a broken tree, old content under the same version.
- **The test ISO has `-test<N>` in its name.** It carries the number of a released version, and a copy on a USB stick must not be taken for that release.
- **Typing off in English is a login script the installer puts there,** not a change of a package's file and not a new option in a package that every computer has. 1.6.0's files for the English live session stay on an installed computer, as with 1.6.0: they do nothing without the word on the boot line.
- **The overlay folder and the hook names stay.** Moving the few files to a new place would look cleaner; then `main`'s next change to a deleted file, or a new one, would come in without a conflict and without effect.
- **Unknown installer code stops the build.** Today hook 0250 prints a warning that nobody reads, and the ISO goes out with a known crash.
- **`caramos-artwork` and `caramos-desktop` are built without their tests inside the ISO build.** The PR checks ran them on the same commit. caramos-ota keeps its tests there, as today: that run as root has found faults the others did not.
- **No ISO for every push.** `iso-branch.yml` runs when the build's own files change; a change in a package is caught by `desktop-piuparts`. "Run workflow" is there for the rest, and is asked for before Task 11 and after each package change that Tasks 11 to 15 bring.
- **`/etc/resolv.conf` stays missing on the image,** as on every CaramOS ISO. The network on 1.x machines works that way, and the golden comparison keeps one variable less.
- **The Xfce edition gets the CaramOS build of fcitx5** too. The PPA is now known when it is installed; both patches are harmless there.

## What this plan leaves to others

- **4a (release):** the upload to the main PPA, the order of uploads (TC-REL-02), the list of PPA packages (TC-PKG-05), the ISO built from the test PPA in the rehearsal (TC-REL-04), CaramOS Doanh nghiệp 0.4.3 on the PPA before 1.7.0 (`Breaks`).
- **4b:** everything on 1.x machines: they never see the image this plan builds. A purge after a handover is covered by Task 3; 4b only writes the mark. For 4b and 2b Task 9: a computer installed in English from the 1.6.0 ISO has `ActiveByDefault=False` in `/etc/skel/.config/fcitx5/config`, a content the tables should know, and 1.6.0's English live files, which do no harm.
- **A small pull request in caramos-ota, before 1.7.0 (4a release):** stanzas in its `debian/copyright` for 1.6.0's themes that are made from vinceliuice's. The boot menu's pictures are Task 9.
- **2.0:** the same build on resolute. No script here names the Ubuntu release.

## Cần anh quyết

Hai mục dưới đây đã làm theo phương án tôi khuyên, để không ai phải chờ. Riêng mục 1 cần câu trả lời của anh trước ngày phát hành 1.7.0.

| Việc | Các cách | Đã chọn, vì sao | Nếu anh chọn khác |
|---|---|---|---|
| 1. Hình nền của trình cài đặt (nền tối, hoa nét vàng ở góc) chưa rõ lấy từ đâu | a) giữ hình, chặn phát hành tới khi biết nguồn; b) bỏ hình, dùng nền trơn; c) vẽ hình mới | **a.** Giống sáu hình đã hỏi anh trước đây. Trình cài đặt chưa đổi gì, và không bản nào lỡ phát hành kèm hình chưa rõ nguồn | b: bỏ một dòng trong file giao diện, xong ngay. c: thay file hình |
| 2. Mười bốn gói phụ không còn trên ISO, chủ yếu cho màn hình Wayland mà CaramOS không dùng | a) bỏ; b) cài lại đủ như cũ | **a.** Không tính năng nào mất, ISO nhẹ đi chừng 14 MB. Gói giúp lịch sử sao chép hiện được hình thì vẫn cài | b: thêm tên các gói vào danh sách cài |
