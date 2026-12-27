# CaramOS 1.7 packages, phase 2d (Cinnamon and Xfce content): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each in its own worktree.

**Tóm tắt cho anh.** Phần 2d bỏ nội dung vào hai gói theo bản: `caramos-settings-cinnamon` và `caramos-settings-xfce`. Nó gồm những gì tài khoản mới nhìn thấy: taskbar, menu Start, phím tắt, khay, và các chỗ CaramOS sửa trong code của Cinnamon. Có 12 việc, mỗi việc một PR vào `caramos-1.7-packages`:

- **Các chỗ sửa trong Cinnamon** thành 8 file vá: chấm dưới app đang chạy, lịch âm, thứ tự icon khay, ô mật khẩu... Mint cập nhật Cinnamon thì gói tự vá lại, không vá được thì chạy bản gốc của Mint. Tôi thử với đúng file của Mint và với đúng các file đang nằm trên máy 1.x, vì ở đó file đã bị sửa sẵn, có khi theo kiểu cũ.
- **Menu Start (Cinnamenu)** và hai tiện ích nhẹ nằm sẵn trong gói, không còn tải từ GitHub lúc dựng ISO. Kết quả tìm trên web trong menu Start hiện hình kính lúp thay cho logo Google: kho mã của mình công khai, còn các logo đó thì không ai cho phép phát hành lại.
- **Mặc định của Cinnamon và Xfce** chuyển vào gói. Tài khoản đang dùng giữ nguyên những gì người dùng đã chọn. Riêng máy cài từ ISO 1.5.4 mà Cinnamon chưa cập nhật lần nào sẽ thấy hai chỗ khác sau khi chuyển sang gói: icon khay to hơn một chút (18 px thay vì 16 px), và icon app trên taskbar có thêm số cửa sổ và dấu báo thông báo. Các máy đã cập nhật Cinnamon thì có sẵn hai thứ này rồi. Máy cài từ ISO 1.3.3 trở về trước còn nhận menu Start bản mới hơn: không còn mục tìm trên Wikipedia, và ai đã tắt icon nhóm trong menu thì phải tắt lại một lần.
- **File Xfce mà quản trị phòng máy đã tự sửa vẫn có tác dụng** sau khi máy chuyển sang gói. Theo thiết kế cũ, file đó sẽ lặng lẽ mất tác dụng; tôi đã sửa thiết kế.
- **Một bảng đối chiếu có test:** mọi file và mọi mặc định cũ của phần này đều có chỗ đến, CI báo ngay nếu thiếu.

Làm được ngay: việc 1, 9 và phần lớn việc 5; việc 2 sau việc 1. Việc 12, danh sách file cũ được phép dọn của cả 2c và 2d, làm ngay sau việc 8 của 2b. Các việc còn lại chạy song song thành 4 luồng khi các việc chúng cần ở 2b và 2c đã xong (bảng "Parallel streams"). Không việc nào tới máy người dùng. ISO mới sẽ khác ISO cũ vài chỗ anh nhìn thấy được, liệt kê ở mục "Golden differences". Các chỗ tôi đã chọn thay anh nằm ở "Cần anh quyết" cuối file, anh không phải trả lời ngay.

**Goal:** `caramos-settings-cinnamon` and `caramos-settings-xfce` hold everything the Cinnamon and Xfce halves of today's overlay, hook 0170 and migrations put on a machine, for new accounts, on a system built from packages and on a 1.x machine that gets them.

**Architecture:** Content sits in `payload/<binary>/` and in small declaration files per area; 2b's build tool turns those into maintainer scripts. Changes to Mint's code are patch files applied by 2b's divert-and-trigger library, tested against Mint 22.3's real files and against the changed files found on 1.x machines. Cinnamenu, Weather and Blur Overview are kept as unmodified upstream folders plus patches, joined at build time. Defaults with a schema go into fragments of 2c's `zz_caramos.gschema.override`. A coverage table, checked in CI, accounts for every path and every per-user default.

**Tech Stack:** unified diffs and GNU patch, POSIX sh (debhelper-compat 13), Python 3.12 stdlib (`unittest`), JSON (`settings-override.json`), gschema overrides, dconf keyfiles, xfconf XML, gettext; 2b's harness (`FakeRoot`, `fakepkg`).

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1 (rows `caramos-settings-cinnamon`, `caramos-settings-xfce`), 4.2, 4.3, 4.4, 4.5, 6 phase 2 item 1, 7; `docs/caramos-1.7-packages/qa.md` 5.1, 5.2 (TC-MS-07..10), 5.3 (TC-DEF-01, 02, 05, 06), 5.5 (TC-CIN-01..05); `plan-phase-2.md` (outline 2d, coverage tables); `plan-phase-2b.md` ("Shared interfaces"); `plan-phase-4a-engine.md` Task 11; `research/inventory.md`, `research/takeover-paths.txt`, `research/phase-2-notes.md` 1, 5, 7.

## Global Constraints

Copied from the spec and from the rules of the parallel wave (22/12/2026); binding.

- **Nothing reaches users' machines before 1.7.0** (design 6). 2d changes `caramos-desktop` (installed on no machine), test and QA tools, and one script of `xfce4-caramos-plugin` that ships with 1.7.0. "No rebuilt third-party package is uploaded in phase 2." No upload, no tag, no change on `main`, no VM.
- **The seven changes caramos-ota makes to Mint's files ship in one PR** (Task 3), merged after Task 11 of the 4a plan: caramos-ota stops making all of them as soon as `caramos-settings-cinnamon` diverts one (design 4.4).
- **Patches** (4.4): "divert + trigger in `caramos-settings-cinnamon`, with one patch file per Cinnamon series"; "uses the untouched copy when the patch does not apply". "In-place edits outside dpkg's knowledge are not allowed any more" (4.2, B).
- **A user's choice wins** (4.2, 4.3, anti-goals of design 2): no task changes a value of an existing account; "the runner never switches an existing CaramOS account to a new look". 2d ships no user step: everything the timestamp migrations did is already in those accounts (4.3). One rule of Cinnamon's own limits this: when the settings file of an applet changes by a single byte, Cinnamon rebuilds the account's copy, and a number that stands exactly at its lowest or highest value goes back to the default. So the Start menu's file keeps the bytes that machines have (Task 5); for the window list and the sound menu it cannot be avoided, and the plan names the values (Task 6).
- **"Never `gsettings set` for a default"** (4.2, C). Keys with a schema go into the override; only relocatable paths stay in the system dconf database. "A postinst never runs `dconf update` inside a session."
- **`/etc/xdg/caramos-xfce` is never shipped,** as a symlink or as files (TC-PKG-11), and stays ahead of the package's folder where it exists (design 4.1, changed 22/12).
- **No file path or command name is shipped by both caramos-ota and a `caramos-desktop` package** (4.1.4). caramos-ota's Xfce files under `/usr/share/caramos-ota/xfce` stay there; the panel's plugin ids 1, 2, 3, 5, 6, 15, its 48 px and its background style are the interface of `panel-islands.css`.
- **Maintainer scripts** take every path through `$DPKG_ROOT` and never contain `apt`, `apt-get`, `apt-mark` (TC-MS-14). No path, package name or new code names the Ubuntu release (TC-PKG-12).
- **Builds** like Launchpad: no network, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8` (qa 2.6). Vendored code has its licence in `debian/copyright.d/`, which 2b's tool joins (TC-PKG-07).
- **Downloaded and extracted data is untrusted:** a new empty folder per source, never an interpreter started inside it, `python3 -I` to read it. Nothing secret in commits.
- **Decisions while working** (owner, 22/12): where one option is clearly better, take it, go on, and add it to "Cần anh quyết" as already applied. Never stop to ask.
- **Branches:** one worktree per stream; every task is a branch from the latest `caramos-1.7-packages` and one PR into it, never stacked on an unmerged branch. The controller pushes, opens and merges, when every check is green. PR bodies start with a Vietnamese summary. **Commits:** prefix `[build]`, `[config]` or `[docs]`; each ends with `Co-Authored-By: Claude Code <noreply@anthropic.com>`; no session links.
- **Files of other streams, of 2b, 2c and 4a are read-only.** A change needed there goes to their owner through the controller.
- **Disk:** at most 10 GB of temporary data per task, deleted at the end.
- **Test commands:** `make -C packages/caramos-desktop test` (builds, then all of `tests/`); one file as `plan-phase-2b.md` gives it; QA tools: `PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages python3 -B -m unittest discover -s tools/qa/tests -t tools/qa -v`. Never `make -C packages/caramos-ota test` (it starts a VM).

## Review Focus

1. **A 1.x Cinnamon machine whose files are already changed**, some in an older form (the lunar mark still red, the tray icons capped at 16 px), some perhaps in a form nobody has seen. A known form becomes Mint's file and then today's patch; an unknown one keeps working as it is until Mint's next update; the calendar is never half patched (Task 3 `test_1x_files_undone_then_patched`, `test_unknown_form_waits`, `test_calendar_both_or_neither`).
2. **A 1.x Xfce machine with the migrations' own diversions.** Whisker, the dock and the tray must be there at every moment (Task 8 `test_local_diversions_taken_over`, `test_plugin_files_never_missing`).
3. **A lab administrator edited a default by hand:** an Xfce file under `/etc/xdg/caramos-xfce`, for example the pinned apps for every new account, or the shortcuts in `/etc/dconf/db/local.d/02-…`. The edited file must keep winning. Everything that file does not hold still follows the package (Task 7 `test_edited_file_keeps_winning`, Task 6 `test_edited_1x_keyfile_still_wins`).
4. **An account with its own applet settings.** The Start menu's settings must not be touched at all, for example category icons switched off with size 0 (Task 5 `test_start_menu_settings_file_is_todays`). The window list and the sound menu are rebuilt by Cinnamon once: pinned apps and shortcuts survive (Task 6 `test_existing_accounts_keep_their_values`).
5. **A Vietnamese account whose home has no translations.** The Start menu must say "Tất cả ứng dụng", its "Find files…" window and Weather's windows must be Vietnamese too, and an English account must not get Vietnamese. Three places in Cinnamon itself look in the home folder only; a new home has three links for them (Task 5 `test_no_program_looks_in_the_home`, `test_start_menu_speaks_vietnamese`, `test_new_vietnamese_homes_have_three_links`; on a VM in 2e, TC-CIN-05).

## Facts checked on 22/12/2026

Read in Mint 22.3's ISO and the two CaramOS 1.5.4 ISOs, or run in a container for this plan or its survey.

| Fact | Used by |
|---|---|
| The eight targets of Task 3 are byte-identical in Mint's 6.6.4 (ISO) and 6.6.9 (current), so one patch set, series `6.6`, serves both. Each pristine file has the md5 that dpkg records | 1, 2, 3 |
| `patch --batch --forward --fuzz=0 --silent --reject-file=- --output=<tmp>` with every patch below gives exactly the bytes of caramos-ota's functions; run on an already patched file it exits 1. With `-R`, the patches and the older forms of Task 1 give Mint's bytes back | 1, 2, 3 |
| Cinnamon reads `settings-override.json` next to a system applet's `settings-schema.json` (`js/ui/settings.js`, `_loadTemplate`); Mint uses the same file for its own menu applet. The md5 of both files, taken over their bytes, is kept in the account's settings (`__md5__`). When it differs, `_doUpgrade` rebuilds them and keeps each value that passes `_checkSanity`; a `spinbutton` or `scale` passes only strictly between `min` and `max` | 5, 6 |
| The 1.5.4 ISO's Start menu settings file is upstream's 5.7 file with four values changed, written again by hook 0170 (`json.dumps(indent=4, ensure_ascii=False)` and a newline): sha256 `f005719f497b…`, md5 `ae1f90da36a1…`. Upstream's file has not changed since 30/10/2026 and the hook's writer never did, so every ISO from 1.3.4 on has these bytes. ISOs up to 1.3.3 have Cinnamenu 5.4.14 or older | 5 |
| Cinnamon binds the gettext domain of **every** applet's uuid to `~/.local/share/locale` after the applet starts (`js/ui/appletManager.js:617`). Settings windows also look in `/usr/share/locale`. Three programs of the applets bind their uuid to the home folder themselves: Cinnamenu's `search.py` (the window behind "Find files…"), Weather's `AlertsWindow.py` and `LogSaver.py`. Three places in Cinnamon look in the home folder and nowhere else: the About window (`/usr/bin/xlet-about-dialog`), an applet's shortcuts in the keyboard settings (`KeybindingTable.py`), and the name in "Remove '…'" (`js/ui/applet.js`) | 5 |
| `adduser` 3.137ubuntu1 and `useradd -m` of noble copy a symlink in `/etc/skel` as a symlink. In homes made that way the lines of these three places find the Vietnamese texts through a link to `/usr/share/locale` (tried in a container with Mint's own lines) | 5 |
| Cinnamenu's folder `5.8` at commit `6162ff71`, changed by the functions of migrations 20261105120100, 20261105120200, 20261111090000 and 20261203100000, equals the 1.5.4 ISO's byte for byte | 5 |
| xfconfd merges a channel's files from all of `XDG_CONFIG_DIRS`, value by value, the first folder winning. `dconf update` follows a symlinked keyfile, sees a change of its target, and also reads `*.dpkg-dist` files in the folder. The last file name wins: over an edited `02-caramos-screenshot-keys`, a new `50-…` wins and a new `01-caramos-shortcuts` loses (tried with the ISO's files) | 6, 7 |
| What `caramos-theme-apply` writes is today's default already, except `titlebar-font`, `trash-icon-visible` and `volumes-visible` | 6 |
| `change-background.nemo_action` has `Conditions=desktop;dbus org.Cinnamon;`: it never shows on Xfce, so it belongs to the Cinnamon package | 3 |

## Interfaces this plan builds on

Each is used only through its key, so a changed name is corrected here and in the tasks of the last column. "2b S1" is section S1 of `plan-phase-2b.md`, at `c8dd1c5e` (22/12/2026). "2c" is `plan-phase-2c.md` at `ec3153ac` with the changes of its own review round 1.

| Key | What | From | Used in |
|---|---|---|---|
| **B-FILE** | `payload/<binary>/<target path>` is installed as it is; no `.install` file | 2b S1, Task 1 | 3–8 |
| **B-ADOPT** | every file shipped under `/etc` is adopted: a content in `data/known-checksums.tsv` is replaced, any other stays with a log line. For keyfiles under `/etc/dconf/db/` the tool also leaves caramos-ota's dconf flag and keeps `.dpkg-dist` copies out of the folder | 2b S1, S2, S3, Tasks 2, 8 | 6, 7 |
| **B-AREA** | one file per area and kind, `debian/<binary>.d/<NN>-<area>.<kind>`; 2d's areas are `20-code`, `30-spices`, `40-session` (Cinnamon), `20-plugins`, `40-defaults` (Xfce), `60-mintreport` (common). Kinds used here: `patches`, `hide`, `originals`, `depends`, `recommends`, `lintian-overrides` | 2b S1 | 3–8, 10 |
| **B-PATCH** | a `.patches` line `<name> <target path> <owner> [local:.distrib]`; patch files `patches/<name>/<series>/<file name>.patch`; next to them `<file name>.1x-<id>.patch`, diffs from the owner's file to older forms, undone first when dpkg's md5 confirms the result; lines with one name are applied together or not at all, the file that others call first. The owner's file is at `<target>.real`, or `<target>.distrib` for a `local:.distrib` line. The tool adds the triggers and `Depends: patch` | 2b S1, S5, Task 13 | 1, 3, 4, 8 |
| **B-HIDE** | a `.hide` line `<target path> <owner> [local:.distrib]`: at `<target>.distrib`, nothing in its place, undone at removal | 2b S1, Task 5 | 3, 8 |
| **B-ORIG** | an `.originals` line `<target path> <owner>` and a reference copy under `/usr/share/caramos/originals/22.3/`: the owner's file comes back when the content on disk is one CaramOS wrote | 2b S1, Task 3 | 3 |
| **B-LOG** | `patch: applied <name> (<series>)`, `patch: skipped <name>, using upstream`, `patch: waiting for <name>, <path> was edited before`, `patch: <name> failed, using upstream`, and at a removal `patch: <name> stays patched, <path> cannot be changed`; `divert: <path> is already diverted by …, left alone`, `adopt: …` | 2b S6 | 3, 6, 8 |
| **B-PATCHCMD** | the `patch` options above, and the series order: the owner's own (major.minor), then older ones, newest first, compared as versions | 2b Task 13 | 1, 2 |
| **B-FAKE** | `fakepkg.make_deb`, `composed_deb`, `failpoints`; `FakeRoot.mint/write/read/diversions`, `dpkg(..., kill_at=n)`; `UNATTENDED` | 2b Task 1 | 3–8, 10 |
| **B-LEFT** | `data/leftovers/<NN>-<area>.txt`, one path and its reason per line: what 4b may delete when the content is in `data/known-checksums.tsv` and no package owns the file; a line that ends in `/` is a folder, removed when empty. A line acts only when the package that takes the file's place is installed and configured; on a computer with both desktops the files of the desktop without its settings package stay (review of 2d's Task 12). `test_leftovers_are_safe` wants a row for each path; `adoption_tables.py --write` makes the rows. The generator reads a listed path wherever it lies, also in the folders it skips otherwise (`BULK`: wallpapers, Plymouth, icons); where the seed keeps only a checksum, as for pictures, the row is that checksum, unless the replay changed the file. For a link the row is the sha256 of its target text | 2b S1, S3, Tasks 6, 7, 8 | 12 |
| **B-COPY** | `debian/copyright.d/<NN>-<area>`, stanzas joined into each package's copyright file | 2b S1 | 3, 5 |
| **C-SCHEMA** | fragments `gschema/50-cinnamon.override` and `gschema/60-xfce.override`, joined by 2c's tool into `zz_caramos.gschema.override` of `caramos-settings-common`; one table per fragment, `tests/data/effective-defaults/{50-cinnamon,60-xfce}.tsv`, with a row for each key and each desktop where it changes something (`<X-Cinnamon or XFCE>TAB<schema>TAB<key>TAB<value>`) | 2c Task 8 | 6, 7 |
| **C-BUILD** | an executable `debian/build.d/<NN>-<name>`, run in name order before `dh_install`; `Build-Depends: gettext, patch` | 2c Task 1 | 5 |
| **C-WRAP** | the Bluetooth and calendar-reminder wrappers, `/usr/libexec/caramos/caramos-blueman-applet` and `/usr/libexec/caramos/caramos-evolution-alarm-notify` | 2c, `caramos-settings-common` | 6, 7 |
| **C-SHADOW** | the six hidden menu entries in `/usr/share/cinnamon/applications`, `/usr/share/cinnamon2d/applications` and `/usr/share/xfce4/applications` | 2c, `caramos-settings-common` | 6 (TC-DEF-05) |
| **C-ART** | wallpapers at `/usr/share/backgrounds/caramos/0[1-5]-*.jpg` and `…/CaramOS/`; theme `Cinnamon-Delight`, whose `cinnamon.css` styles `.caramos-running-dot`; icon `caramos` | 2c, `caramos-branding`, `caramos-artwork` | 3, 4, 7 |
| **A-RULE** | `cinnamon_patches.TARGETS` and the rule that caramos-ota makes no change where the package diverts one | 4a Task 11, merged (PR #311) | 3 |

## Parallel streams

| Stream | Tasks | Owns (no other stream edits these) | Waits for |
|---|---|---|---|
| **K, code patches** | 1, 2, 3, 4 | `patches/{running-dot,wallpaper-collection,lunar,hidden-password,tray-order,taskbar-room,nemo-menu-spaces,mintreport-look}/`, `debian/caramos-settings-cinnamon.d/20-code.*`, `debian/caramos-settings-common.d/60-mintreport.*`, `debian/copyright.d/60-cinnamon-code`, `debian/caramos-settings-cinnamon.lintian-overrides`, `payload/caramos-settings-cinnamon/usr/share/{cinnamon-background-properties,caramos/originals}/`, `tests/data/mint-22.3/`, `tests/data/forms-1.x/`, `tests/{realfiles,test_patch_files,test_cinnamon_real_files,test_mintreport_look}.py`, `tools/qa/cinnamon_patch_check.py`, `tools/qa/tests/{test_cinnamon_patch_check,test_patches_match_functions,test_known_forms}.py`, the section "cinnamon-patch-check" of `tools/qa/README.md`, `.gitattributes` | 1: nothing. 2: Task 1. 3: Task 1; 2b Tasks 1, 3, 5, 8, 13. 4: Task 3 |
| **S, spices** | 5 | `vendor/spices/`, `tools/spices.py`, `debian/build.d/20-spices`, `debian/caramos-settings-cinnamon.d/30-spices.*`, `debian/copyright.d/30-spices`, `tests/test_spices.py`, `tools/qa/tests/test_spice_patches_match_migrations.py` | nothing for the work; 2c Task 1 for the PR |
| **N, Cinnamon session** | 6 | `payload/caramos-settings-cinnamon/{etc,usr/share/cinnamon/applets/*@cinnamon.org}/`, `debian/caramos-settings-cinnamon.d/40-session.*`, `gschema/50-cinnamon.override`, `tests/data/effective-defaults/50-cinnamon.tsv`, `tests/test_cinnamon_session.py`, `tests/data/session-1.x/` | 2b Tasks 1, 2 and 8; 2c Task 8 |
| **X, Xfce** | 7, 8, 9 | `payload/caramos-settings-xfce/`, `debian/caramos-settings-xfce.d/{20-plugins,40-defaults}.*`, `debian/caramos-settings-xfce.lintian-overrides`, `patches/{whiskermenu,docklike,systray}-in-panel/`, `gschema/60-xfce.override`, `tests/data/effective-defaults/60-xfce.tsv`, `tests/{test_xfce_defaults,test_xfce_plugins}.py`, `tests/data/noble-xfce/`, `packages/xfce4-caramos-plugin/src/caramos-launcher`, `packages/xfce4-caramos-plugin/tests/test-launcher-dirs.py` | 7: 2b Tasks 1, 2, 8; 2c Task 8. 8: 2b Tasks 1, 5, 13. 9: nothing |
| **L, leftovers** | 12 | `data/leftovers/*.txt`, `tools/build/tests/test_adoption_leftovers.py`, and `data/{known-checksums.tsv,adoption-inputs.json}` and `tools/build/adoption/{iso-seeds.tar.xz,forms/**}` for this one PR (2b's stream C owns them otherwise) | 2b Task 8. 2b's Task 9 starts after it |
| **Z, finish** | 10, 11 | `tests/data/coverage-2d.tsv`, `tests/test_coverage_2d.py`, `docs/caramos-1.7-packages/{README.md,plan-phase-2.md,qa-runs/phase-2.md,golden-allow-2d.txt}`, one description in `debian/control` | 10: Tasks 1–9, 12 and 2c merged (2c's last task, 14, needs 12 too). 11: `main` with 1.6.0 merged into the branch |

Paths without a leading folder are under `packages/caramos-desktop/`.

- **Start now:** 1, 9, and the work of 5; then 2 (PR #308 is merged).
- **When 2b's Task 8 is merged:** 12, one small PR. After it no other 2d or 2c task touches `data/`, so nobody has to write the generated tables again. 2b's Task 9 waits for it: with all lists in place the 30 older ISOs are read once.
- **When 2b's Tasks 1, 2, 3, 5, 8 and 13 and 2c's Tasks 1 and 8 are merged:** K (3, 4), N (6), X (7, 8) and S's PR, at once. 8 needs nothing of 2c; 4a's Task 11, which 3 needs, is merged.
- Inside a stream the tasks run in order, except 9, which is free.
- Areas have files of their own, the tables of expected defaults too, so two streams never edit the same file. `debian/control` and `debian/rules` are 2c's; only Task 10 changes one description there, through the controller.

---

### Task 1: The patch files, and the real files to test them on (stream K, M)

**Files:**
- Create: `patches/<name>/<series>/<file name>.patch` (`6.6` for cinnamon-common and nemo-data, `1.6` for mintreport), and next to four of them the older forms, `<file name>.1x-<sha8>.patch`
- Create: `tests/data/mint-22.3/<package>/<path>` (Mint's files, unchanged) and `tests/data/mint-22.3/index.tsv` (path, package, version, dpkg's md5, patch name, sha256 after the patch)
- Create: `tests/data/forms-1.x/index.tsv` (path, sha256, where it is found, the diff in `patches/`)
- Create: `tests/realfiles.py`, `tests/test_patch_files.py`, `tools/qa/tests/test_patches_match_functions.py`
- Modify: `.gitattributes` (`packages/caramos-desktop/{patches,tests/data,vendor}/** -text -whitespace`: one patch has a context line of eight spaces that a whitespace fix would break)

**The patches.** Generated, not written: `diff -u` with the labels `a/<path>` and `b/<path>` between Mint's file and the output of the named caramos-ota function; the last three with `-U0`. The checksums decide, whatever tool makes them.

| Name | Target (package) | Function (`migrations/…`) | Mint's file → patched, sha256 | Patch file, sha256 |
|---|---|---|---|---|
| `running-dot` | `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js` (cinnamon-common) | `20260803120000._build_app_group_with_running_dot` | `707ea08a…` → `618c871b61d2…` (since 24/12/2026 the icon's size without the scale; until then `413b18bfcd6f…`) | `123dc343d564…` |
| `wallpaper-collection` | `/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py` (cinnamon-common) | `20260804223346._patched_cinnamon_source` | `da48ffa6…` → `556020217a19…` | `9a1b52100928…` |
| `lunar` (1) | `/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js` (cinnamon-common) | `20261120100200.patched` | `e7f77d90…` → `35e8fbac8b9a…` (until 23/12/2026 `0364260d…`) | `05f1738bdd98…` |
| `lunar` (2) | `/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js` (cinnamon-common) | same, and since 24/12/2026 the UPower client made with `Client.new()` | `1b2bff23…` → `bdab9cc05b42…` (until then `b5942de451e7…`) | `6974f16d47c8…` |
| `hidden-password` | `/usr/share/cinnamon/js/misc/inputMethod.js` (cinnamon-common) | `20261123120000.patched` | `4b830bca…` → `04875ca0aa40…` | `4a980855c531…` |
| `tray-order` | `/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js` (cinnamon-common) | `20261124180000.patched` | `35978e3b…` → `093dcc0e…` | `0512eaeaeb33…` |
| `taskbar-room` | `/usr/share/cinnamon/js/ui/panel.js` (cinnamon-common) | `20261215100000.patched` | `4e916ffa30d0…` → `2c2d49ddf5ee…` | `83a0a8f0bb2d…` |
| `nemo-menu-spaces` | `/usr/share/nemo/actions/change-background.nemo_action` (nemo-data) | `20261210120000.patched` | `cfcd631e8190…` → `92e949c6790e…` | `7b362f1375d3…` (`-U0`) |
| `mintreport-look` (1) | `/usr/share/linuxmint/mintreport/mintreport.ui` (mintreport) | `v1_0_4`: `linuxmint-logo-filled-ring` → `caramos` | `30eda331…` → `0fd2dfac5192…` | `762525c66ad6…` (`-U0`) |
| `mintreport-look` (2) | `/usr/lib/linuxmint/mintreport/app.py` (mintreport) | `v1_0_4`: `#86be43` → `shade(@theme_bg_color, 0.96)`; `v1_0_2`: `distribution = "Linux Mint"` → `"CaramOS"`, the name beside the version only (added 23/12/2026) | `dd775e7d…` → `95e8881b5b98…` | `72d985367c78…` (`-U0`) |

`-U0` is chosen where one line is replaced among translations or markup: with three lines of context, any new translation next to it would stop the patch; without context, `patch` finds the line itself (checked, neighbours changed and a line added above). The order in the group `lunar` is `calendar.js`, then `applet.js`, which calls it.

There is **no `tray-hover` patch**: on Mint's file caramos-ota's hover change is empty (phase-2-notes 7, settled in design 4.4).

**Mint's files** come from `linuxmint-22.3-cinnamon-64bit.iso` in the main checkout (read-only): `xorriso … report_lba` on `/casper/filesystem.squashfs`, then `unsquashfs -no-xattrs -offset <LBA*2048>` for the listed paths; or the packages through `tools/qa/mint_archive.py`. About 420 KB in all; also the two `settings-schema.json` of Task 6 and `linuxmint.xml` (`3c23e68bb2be…`).

**The 1.x forms** other than Mint's file and today's patched one. Each is a diff from Mint's file (`diff -u`, the same labels); `patch -R` with B-PATCHCMD's options must give Mint's bytes (checked for all four against dpkg's md5):

| Diff | sha256 of the form | Where |
|---|---|---|
| `tray-order/6.6/applet.js.1x-a0b92d13.patch` | `a0b92d130507…` | every 1.5.4 machine until its first Cinnamon update: the order patch, hook 0170's cap of 16 px and its centred icon |
| none, see below | `a62b1b2387e8…` | `calendar.js`, 1.5.0 to 1.5.4.12: the lunar mark red |
| none, see below | `93872e2ac614…` | `calendar.js` after migration 20261220120000: orange, the comment still says red |
| none, see below | `0364260d50c9…` | `calendar.js` of 1.6.0 |
| `mintreport-look/1.6/app.py.1x-d0557a7f.patch` | `d0557a7f…` | 1.5.4: the colour and v1_0_2's "CaramOS" for "Linux Mint" in two places |

**The older calendars have no diff** (23/12/2026). The lunar calendar was written anew from the astronomy, because the source of the old calculation was not recorded, and no file of the tree holds the old one any more. `lunar/6.6/calendar.js.1x-blocks` lists the sha256 of the marked lines (`CARAMOS_LUNAR_START` to `END`) of each older form: when they match, the package takes the lines out, and the rest must be Mint's bytes, as after `patch -R`. `tools/build/tests/test_lunar_forms.py` makes the three forms out of git's history and checks that; the tests of the package use a calendar with made-up lines.

A fifth changed file is no patch target: the window list's `settings-schema.json`, `2c0ca9ce7556…`, a whole-file copy from the overlay (Task 3 puts Mint's back).

The first two and the last are read from the 1.5.4 Cinnamon ISO; the third is `run()` of 20261220120000 on the second. 2b's Task 8 writes every form that its replay finds into `tools/build/adoption/forms/`. Task 3 copies in the ones that are missing here, and its test `test_every_known_form_has_a_diff` turns red whenever a later run finds a new one: 2b's Task 9 reads the 30 older ISOs after Task 12, before or after Task 3. A form found there goes into the same PR as the table that names it.

**Interfaces:**
- `tests/realfiles.py`: `PRISTINE: list[MintFile(path, package, version, md5, patch, patched_sha256, file: Path)]`, `FORMS: list[Form(path, sha256, where, diff: Path)]`, `form_bytes(form) -> bytes` (applies the diff to Mint's file and checks the sha256), `apply_patch(patch: Path, content: bytes, *, reverse=False) -> bytes | None` (B-PATCHCMD in a temp folder).
- Nothing in `debian/` changes: no package diverts anything yet.

- [ ] **Step 1: Write the failing tests.**
  - `test_patch_files.py`: `test_data_is_mints` (each file's md5 equals the one in `index.tsv`, copied from dpkg's `md5sums`); `test_each_patch_gives_the_known_result` (sha256); `test_a_patched_file_is_refused` (exit 1, nothing reversed); `test_one_target_per_file` (one `---`/`+++` pair, the labels equal the index path, no target in two patch files); `test_python_targets_still_parse` (`ast.parse` of `cs_backgrounds.py` and `app.py`); `test_lines_that_looks_reads` (CaramOS Looks asserts them: patched `appGroup.js` has `this.iconSize = this.state.isHorizontal ? 32` and `this.actor.height = 40 * global.ui_scale;`, patched `calendar.js` has `// CARAMOS_LUNAR_START`); `test_forms_are_reproduced` (each form's sha256) and `test_forms_go_back` (reversed, each gives the md5 that dpkg records; so does each patched file with its own patch).
  - `test_patches_match_functions.py` (in `qa-tools`, which has both packages): for the eight files of cinnamon-common and nemo-data, the function's output equals the patch's, byte for byte; `test_every_restored_file_has_a_patch`: the files that `cinnamon_patches.restore()` changes, collected as `test_cinnamon_patch_check.py` collects its migrations, are exactly the eight targets.
- [ ] **Step 2: Run and see them fail. Step 3: Create** the data, the patches and `realfiles.py`. **Step 4: Run** both test sets → pass.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: CaramOS's changes to Cinnamon, Nemo and mintreport as patch files, with Mint's files and the 1.x forms as test data`.

**For 4b:** nothing to delete. The forms go back to Mint's bytes when the packages are configured (Task 3).

### Task 2: The daily check reads the patch files (stream K, M; TC-CIN-01)

**Files:** Modify: `tools/qa/cinnamon_patch_check.py`, `tools/qa/tests/test_cinnamon_patch_check.py`, `tools/qa/README.md`. The workflow on `main` calls the same command on `ref: caramos-1.7-packages`, so it needs no change.

**Interfaces:**
- `PATCHES = <repo>/packages/caramos-desktop/patches`; `load_patches(folder: Path) -> list[Patch(name, path, files: dict[str, Path])]` (series → file; `.1x-` files are left out): the target path is read from the patch's own `---` line. `PACKAGES = ("cinnamon-common", "nemo-data", "mintreport")`; a patch whose target is in none of them (the Xfce plugins: Ubuntu's packages) prints `not checked here: <name>`.
- `pick(files, version) -> Path | None`: the series rule of B-PATCHCMD; `apply(patch, text) -> str | None`: B-PATCHCMD, on temporary files.
- `FUNCTIONS: dict[str, Callable[[str], str | None]]`, target path → caramos-ota's function, for the eight files that 1.x machines still get from `cinnamon_patches`. It replaces `CHANGES`; `tray-hover` goes. The table and the comparison are deleted when the handover is at 100% (4b).
- `check(roots) -> list[str]`, one line each: `<name>: <path>` (the patch does not apply; both files of a group are named), `<name>: caramos-ota's change does not apply: <path>` (1.x machines would lose it), `<name>: the patch and caramos-ota's change differ: <path>`.
- Last line of a good run: `10 patched files apply to cinnamon-common <v>, nemo-data <v>, mintreport <v>; 8 equal caramos-ota's changes`. Exit codes, signature checks and downloads stay as they are; so does the issue the workflow opens.

- [ ] **Step 1: Write the failing tests** (roots built from `tests/data/mint-22.3`): `test_all_apply_to_mints_files`; `test_a_changed_line_is_reported` (one context line of `panel.js` changed → `taskbar-room: usr/share/cinnamon/js/ui/panel.js`, exit 1); `test_a_group_is_reported_together` (`calendar.js` changed → both lines); `test_only_the_function_fails`; `test_different_bytes_are_reported` (a patch file with one more word); `test_newer_series_wins_and_older_is_tried` (`6.6`, `6.8`, `6.10`; version `6.10.1` → `6.10`; `7.0` → `6.10`); `test_xfce_patches_are_named_not_checked`; `test_functions_cover_restore` (the present test of `CHANGES`, on `FUNCTIONS`). The signature, download and crash tests stay unchanged and pass.
- [ ] **Step 2: Run and see them fail. Step 3: Implement.** README, only the section "cinnamon-patch-check" (2c's Task 13 adds one of its own): what is compared, when `FUNCTIONS` goes, how to add a patch for a new Cinnamon series.
- [ ] **Step 4: Run** the QA tests, then the real check once: `PYTHONPATH=… python3 tools/qa/cinnamon_patch_check.py` → exit 0 with the line above; its output goes in the PR.
- [ ] **Step 5: Commit.** `[build] Daily Cinnamon check: applies the packages' patch files and compares them with caramos-ota's functions (TC-CIN-01)`.

### Task 3: The Cinnamon package patches Mint's files (stream K, L; TC-MS-08, 09, 10 on the real files)

**Files:**
- Create: `debian/caramos-settings-cinnamon.d/20-code.{patches,hide,originals}`
- Create: `payload/caramos-settings-cinnamon/usr/share/cinnamon-background-properties/caramos.xml`, `payload/caramos-settings-cinnamon/usr/share/caramos/originals/22.3/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json`
- Create: `debian/copyright.d/60-cinnamon-code`: the shipped patches and the reference copy hold text of Cinnamon and Nemo (GPL-2+) and of mintreport (GPL-3+), copyright as their packages say; the same stanzas name `tests/data/mint-22.3/`
- Create: `tests/test_cinnamon_real_files.py`, `tools/qa/tests/test_known_forms.py`
- Modify: `debian/caramos-settings-cinnamon.lintian-overrides` (without `empty-binary-package`: the package has content now); `patches/**/*.1x-*.patch`, `tests/data/forms-1.x/index.tsv` (Step 3)

**Contents:**
- `20-code.patches`: the seven targets of cinnamon-common and the one of nemo-data from Task 1's table, all in this file; `lunar` on two lines, `calendar.js` first. No `local:` column: migrations changed these files in place.
- `20-code.hide`: `/usr/share/cinnamon-background-properties/linuxmint.xml mint-artwork`, so that System Settings > Backgrounds does not list Mint's own collection first (today a migration deletes the file, and every mint-artwork update brings it back).
- `20-code.originals`: the window list's `settings-schema.json`, owner `cinnamon-common`. The overlay replaced it by an old whole-file copy; Mint's comes back (md5 as dpkg records it, sha256 `e0c5ffaff208…`), and CaramOS's pins move to Task 6's `settings-override.json`. This copy is not part of 2c's daily comparison of reference copies: only a machine whose Cinnamon was never updated since the ISO still has the overlay's file, so the copy of 22.3 is the only one ever needed, and a daily row would raise an alarm at the first Cinnamon that changes the file.
- `caramos.xml`: the 1,638 bytes of the 1.5.4 ISO, sha256 `11c8080f5387…` (= `_build_collection_xml()` of 20260804223346). It names the five wallpapers of C-ART.

**What the package finds on a machine** (the fake root's states; built with `make_deb` from Task 1's data as `cinnamon-common` 6.6.4+zena, `nemo-data` 6.6.3+zena, `mint-artwork` 1.9.3, then overwritten on disk):

| State | Files on disk |
|---|---|
| `new` | Mint's |
| `iso-1.5.4` | today's patches: window list, backgrounds page, `applet.js` of the calendar, `inputMethod.js`; older forms: tray `a0b92d13`, `calendar.js` `a62b1b23` (since 23/12/2026 one with made-up lunar lines); `settings-schema.json` `2c0ca9ce`; Mint's: `panel.js`, Nemo action; `linuxmint.xml` missing |
| `ota-1.5.4.12` | the same with `panel.js` and the Nemo action patched |
| `main` (until 23/12/2026) | the same with `calendar.js` `93872e2a` |
| `updated` | all eight exactly as today's patches leave them, `settings-schema.json` Mint's (a 1.x machine after a Cinnamon update) |
| `unknown` | `iso-1.5.4` with one line of `calendar.js` changed by hand |

- [ ] **Step 1: Write the failing tests** (the real `caramos-settings-cinnamon` .deb with its CaramOS dependencies, traced fake root, `UNATTENDED`):
  - `test_new_system_patched`: `new` → the eight sha256 of Task 1; `diversions()` has exactly these eight (`.real`) and `linuxmint.xml` (`.distrib`) by `caramos-settings-cinnamon`; every diverted file has dpkg's md5; stdout has `patch: applied` for each of the seven names.
  - `test_owner_update_is_patched_again` (MS-08): then `cinnamon-common` 6.6.9+zena, each file with one line added at its top, and `nemo-data` 6.6.4 → the added line is there and the patch too.
  - `test_1x_files_undone_then_patched` (MS-08, Review Focus 1), a `subTest` for `iso-1.5.4`, `ota-1.5.4.12`, `main`, `updated`: right after the install all eight targets have Task 1's sha256, every `.real` has dpkg's md5, `settings-schema.json` is Mint's, no `waiting` line. The same for a machine on `cinnamon-common` 6.6.9+zena.
  - `test_unknown_form_waits` (Review Focus 1): state `unknown` → both calendar files byte for byte as before, `patch: waiting for lunar, …` once, the other six patched; after the next `cinnamon-common` with Mint's files all eight are patched.
  - `test_both_upgraded_in_one_run`: `cinnamon-common` and `caramos-settings-cinnamon` in one dpkg call, both orders → patched from the new files (ticket H-1268's cause).
  - `test_patch_does_not_fit` (MS-09), a `subTest` per patch: the owner's update changes a line the patch removes or uses as context → that target equals its diverted file, stdout has `patch: skipped <name>, using upstream`, the others are patched, dpkg exits 0 and both packages are `ii`.
  - `test_calendar_both_or_neither` (Review Focus 1): only `calendar.js` changed upstream → both calendar files are Mint's.
  - `test_remove_and_purge` (MS-10), in `new` and in each 1.x state but `unknown`: every file has dpkg's md5 again, no `.real`, no diversion, `leftovers()` holds only the owners' files and what the state had put there. In `unknown`: the calendar files are those from before the install.
  - `test_linuxmint_xml_hidden`: absent after the install in every state, also where it was missing before; still absent after `mint-artwork` 1.9.4; back after a removal in `new`.
  - `test_same_targets_as_caramos_ota` (A-RULE): the targets of `20-code.patches` are exactly `cinnamon_patches.TARGETS`, read from the caramos-ota .deb unpacked in the fake root. With the package installed and the seven restore functions of that module replaced by ones that record a call: `restore(context, None, root)` calls none of them and logs `caramos-settings-cinnamon makes the CaramOS changes to Cinnamon (…)`; after the package is removed it calls all seven. (`root` is only where that function reads the diversions; its changes always go to the real `/usr`, so the test must not let it run them.)
  - `test_wallpaper_list`: sha256 of `caramos.xml`; its five `<filename>` are `/usr/share/backgrounds/caramos/0[1-5]-…-2k.jpg`.
  - `tools/qa/tests/test_known_forms.py` (`qa-tools`), `test_every_known_form_has_a_diff`: for each row of `tools/build/adoption/forms/index.tsv` whose target is in a `debian/*.d/*.patches` line without `local:`, the sha256 is that of today's patched file, or `patches/<name>/<series>/<file name>.1x-<sha8>.patch` exists. A row marked `no original here` fails too, with the text "the owner's file of that version is missing". `test_a_missing_form_is_named`: a made-up row → the message names the target, the first 8 digits and the releases that have it.
- [ ] **Step 2: Run and see them fail. Step 3: Add** the declarations and files. Then copy each form of 2b's `forms/` that the last test names to its place under `patches/`, with its row in `index.tsv`: 2b's diffs are already "from the owner's file to the form". No own maintainer script.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` and the `tools/qa` tests → pass; `make -C packages/caramos-desktop lp-build` → lintian clean; in the PR, `desktop-piuparts` is green (a real cinnamon-common is diverted and restored there).
- [ ] **Step 5: Commit.** `[build] caramos-settings-cinnamon: CaramOS's changes to Cinnamon and Nemo as patches on diverted files (TC-MS-08..10)`.

**For 4b:** the two backups of migration 20260803120000 are in Task 12's list. A machine whose log has `patch: waiting for` keeps its file until Mint's next Cinnamon update, or until 4b installs `cinnamon-common` or `nemo-data` again.

**While Cinnamon is being updated** the running files stay those of the old version until the triggers run at the end of apt's work; on 1.x the new ones came with the unpack. Inside 6.6 this is harmless, all eight files are the same in 6.6.4 and 6.6.9. When CaramOS moves to a new Cinnamon series, a power cut in that window would leave an old `panel.js` beside new code: the plan of that move has to test it (TC-CIN-03).

### Task 4: System Reports keeps CaramOS's logo on both editions (stream K, S)

Not named in the split of 2c and 2d: `mintreport` is on both editions, so neither edition package can carry it, and design 4.4 keeps these two edits. The other texts of Mint's tools ("Linux Mint" → "CaramOS", v1_0_2) are not patched any more (2c's decision), but for one line of `app.py` (23/12/2026): the first page writes the name beside `RELEASE` of `/etc/linuxmint/info`, which is CaramOS's version, so Mint's name there would say "Linux Mint 1.7.0", a release that does not exist.

**Files:** Create: `debian/caramos-settings-common.d/60-mintreport.patches` (two lines, one group: `mintreport-look`), `tests/test_mintreport_look.py`.

- [ ] **Step 1: Write the failing tests** (`caramos-settings-common`'s real .deb on both editions, a fake `mintreport` 1.6.0 from Task 1's data): `test_logo_and_colour`: both sha256 of Task 1; `test_operating_system_is_caramos`: the statements of the installed `app.py` say `CaramOS 1.7.0 - <edition> 64-bit`; `test_1x_other_text_edits_go`: `app.py` in form `d0557a7f` → Mint's file with the two lines of the patch, v1_0_2's other text is Mint's again; `test_trigger_changes_only_the_two_files`: `mintreport` 1.6.1 → patched again, and the seed fragment of `caramos-settings-common` does nothing on `triggered` (the ledger is byte for byte the same, exit 0).
- [ ] **Step 2: Run and see them fail. Step 3: Add** the declaration. **Step 4: Run** the package's tests. **Step 5: Commit.** `[build] caramos-settings-common: CaramOS's logo in System Reports, kept through Mint's updates`.

### Task 5: The Start menu and two extras, vendored (stream S, L; TC-CIN-05, B-skel)

**Files:**
- Create: `vendor/spices/{README.md,sources.json}`, `debian/copyright.d/30-spices`, `debian/caramos-settings-cinnamon.d/30-spices.depends` (`python3`: five of the scripts are Python, and lintian reports an error without it, tried), `vendor/spices/upstream/<uuid>/…`, `vendor/spices/patches/<uuid>/NN-<name>.patch`, `vendor/spices/files/<uuid>/…`
- Create: `tools/spices.py`, `tests/test_spices.py`, `tools/qa/tests/test_spice_patches_match_migrations.py`
- Create: `debian/caramos-settings-cinnamon.d/30-spices.lintian-overrides` (`package-contains-file-in-etc-skel`, for the three links)
- Modify: `tests/test_package_rules.py` (PKG-12 does not read `vendor/spices/upstream/`: `emoji.js` has the word "noble", and drawings of Weather's icons the number 24.04), `debian/source/lintian-overrides` (`source-is-missing` for Weather's `weather-applet.js`, webpack's output)
- Create: `debian/build.d/20-spices` (C-BUILD, executable: `python3 -I tools/spices.py build debian/caramos-settings-cinnamon`). It writes straight into the package's tree, because nothing copies a folder like `debian/spices` into a package. `debian/rules` gets no line: a second `execute_before_dh_install:` there would replace 2c's, and nothing would join the schema fragments any more

**What is vendored,** unmodified, from the commits hook 0170 pins, with the exceptions below:

| uuid, kind | Commit, folder | git tree ids of what is kept | Left out |
|---|---|---|---|
| `Cinnamenu@json`, applet, 5.7 | `linuxmint/cinnamon-spices-applets@6162ff7144a5eac5dfb35fd9e135650bdb558e9e`, `Cinnamenu@json/files/Cinnamenu@json` | `5.8` `650b525ccfe8b13c8af4aa99c1f040789ccfb29f`, `po` `0f3507adb9c8…`, `metadata.json` `c91318c625e2…` | `4.0` (Cinnamon 6.6 loads the highest version folder up to its own), `icon.png`, `icon.svg` and `icons` (below) |
| `weather@mockturtl`, applet, 3.6.10 | same repository and commit | `3.8` `8230280569c0…`, `icons` `1de92175bd95…` (without four files, below), `arrow-icons` `049d3909517e…` (without eight files, below), `po` `997defecef6d…`, `metadata.json` `03d63168e910…`, `icon.png` `d4b211a077c5…` | `3.0` |
| `blur-overview@nailfarmer.nailfarmer.com`, extension, 2.0.0 | `linuxmint/cinnamon-spices-extensions@656fce5e317d0eaa1943b6e0abdbbb39b35038d6` | `6.0` `d49fb475c9cd…`, `po` `822207dce542…`, and its five other files | nothing |

**Exceptions** (22/12/2026). The files were not downloaded: they are the 1.5.4 ISO's, with CaramOS's changes taken out, and an entry whose git id is the table's is the same as a download. An entry with an exception cannot have the id above. `sources.json` has the git id of every single file for it instead, and names each exception with its reason:
- Cinnamenu's `5.8/icon.png` is not kept: CaramOS's logo takes its place in the package, and the ISO has only the logo.
- Cinnamenu's `po/da.po` is the ISO's, another revision than the commit's (`bfa79a55…`), the Danish catalog that machines have today.
- **Files that nobody clearly allows passing on are in no file and no commit of this repository.** It is public, and a file can be added later but never be taken out of its history. These are:
  - Weather's `icons/custom-{up,down,left,right}-arrow-symbolic.svg`, by Roundicons on flaticon.com, as `icons/licence.txt` says; their licence does not allow it.
  - Weather's eight `arrow-icons/*.svg`, the wind's arrows. Their `licence.txt` names Attila Greguss and MIT, but they are drawn like Roundicons' arrows: the same drawing board, layer name and groups.
  - Cinnamenu's nine logos of search engines, `icons/{ask,bing_icon,brave,duckgo_icon,ecosia,google_icon,qwant,startpage,yahoo_icon}.png`. `5.8/CREDITS` calls seven of them "copyright of their respective owners" and does not name Google's and Startpage's.
  - Cinnamenu's `icon.svg`, with no note about its licence. No program uses it.
- Cinnamenu's `icons/search.png` (Adwaita's, LGPL-3) could stay, but no program uses it after patch 06. So nothing of `icons` is left.
- The test knows the git ids of these 23 files: together with the ids of Weather's twelve, the files next to them give the commit's ids of its two folders, so those are proven, and none of the 23 can come back unnoticed. Weather's `icon.png` and Blur Overview's `icon.png` have no note of their own and stay, under the licence of the whole applet. Weather's `uv-index-symbolic.svg` is the outline of Tabler Icons' `uv-index` (MIT; compared with the npm package `@tabler/icons` 3.61.0) and stays, with its author's name.

The five other files of Blur Overview have the ids of the ISO's files.

Not vendored: `cinnamon-dynamic-wallpaper@TobiZog` (decision 1), `Watermark@germanfr` (it is not in the pinned commit and was on no image).

**CaramOS's patches,** applied in this order:

| Patch | From | Result, sha256 |
|---|---|---|
| Cinnamenu `01-search-while-composing` | `patched()` of 20261105120100 on `5.8/applet.js`, `5.8/display.js` | below, after 04 |
| `02-file-search-without-freeze` | 20261105120200 on `applet.js` | below, after 04 |
| `03-ctrl-scroll-icon-size` | 20261111090000 on `appsview.js` | below, after 04 |
| `04-start-menu-search` | 20261203100000 on `applet.js`, `utils.js`; its `caramosSearch.js` goes to `files/` unchanged (`86b9eb979d00…`) | after 01–04, equal to the 1.5.4 ISO: `applet.js` `1b046eb9b84b…`, `appsview.js` `2605be1369f4…`, `display.js` `d7e0882d78e3…`, `utils.js` `5e3a81448c9a…` |
| `05-translations-from-the-system` | `utils.js`: `Gettext.bindtextdomain('caramos-cinnamenu', '/usr/share/locale')` and `Gettext.dgettext('caramos-cinnamenu', str)`; `search.py`: `gettext.install("Cinnamenu@json", "/usr/share/locale")` (a process of its own, so the uuid's domain works) | these three lines, nothing else |
| `06-web-search-without-logos` | `applet.js`: the picture beside a web search result and beside its suggestions is `edit-find-symbolic` of the icon theme (`Gio.ThemedIcon`), which takes the colour of the text, so it is seen on a light and on a dark menu. A patch, not nine pictures under the old names in `files/`: it also covers an engine that a newer Cinnamenu adds, and when upstream changes the lines, the build stops with the patch's name instead of showing an empty place | these two lines, nothing else |
| Weather `01-translations-from-the-system` | `3.8/weather-applet.js` (`a4f69cf4d1ba…` before): the same two calls in `_()` and `main()`, domain `caramos-weather`; `3.8/AlertsWindow.py` and `3.8/LogSaver.py`: `gettext.install("weather@mockturtl", "/usr/share/locale")` | these four lines, nothing else |

`files/`, copied over the upstream files before the patches: Cinnamenu's `5.8/settings-schema.json`, **the bytes of the 1.5.4 ISO** (`f005719f497b…`: upstream's file with four values changed, `menu-icon-custom` default `true`, `menu-icon` default and `default_icon` `/usr/share/pixmaps/caramos-logo.png`, `menu-label` default `""`, written as hook 0170 writes it). One other byte, even an indentation, would make Cinnamon rebuild the Start menu's settings of every account. Then Cinnamenu's `icon.png` and `icon-symbolic.png`, in the applet's folder and in `5.8`, are `packages/caramos-ota/usr/share/pixmaps/caramos-logo.png` (`881260054c28…`); in the place of Weather's four missing `custom-{up,down,left,right}-arrow-symbolic.svg` and of its eight arrows of the wind is `direction-up` of the icon set itself (OFL), in steps of 45 degrees: the set draws its own arrows in four sizes. The drawing board is cut to the arrow, so that all twelve are as long as the ones before. The names of the wind's arrows say where they point; Weather asks for the side the wind blows to.

**Interfaces:**
- `sources.json`: `[{"uuid", "kind", "repository", "commit", "folder", "keep": {"<entry>": "<git object id>" | {"<file>": "<git object id>"}}, "exceptions": {"<path>": "<reason>"}, "domain": "caramos-cinnamenu" | null, "skel": ["vi"] | [], "licence"}]`.
- `spices.build(source: Path, out: Path) -> None` / `python3 -I tools/spices.py build OUT`: copies `upstream` and `files`, applies the patches (in the copied tree, `patch -p1 --batch --forward --fuzz=0`, because one patch can change several files; any failure exits 1 with the patch's name, and so does a patch that fits only at another line: the sources are fixed, so a shift means that somebody changed one), compiles each `po/<lang>.po` with `msgfmt -c` to `OUT/usr/share/locale/<lang>/LC_MESSAGES/<uuid>.mo`, makes `<domain>.mo` a relative symlink to it, and leaves `po/`, `LICENSE` and `licence.txt` out of OUT. Modes are kept: the applets start `search.py`, `searchHistory.py`, `getFavicons.py`, `rar.sh`, `AlertsWindow.py` and `LogSaver.py` by path (0755). Same input, same bytes.
- **New homes, Vietnamese only:** `OUT/etc/skel/.local/share/locale/vi/LC_MESSAGES/{Cinnamenu@json,weather@mockturtl,blur-overview@nailfarmer.nailfarmer.com}.mo`, absolute links to `/usr/share/locale/vi/LC_MESSAGES/<uuid>.mo` (`"skel"` in `sources.json`). They serve the three places of Cinnamon that look in the home folder only; more patches to Mint's code for them would cost more than they give. A link always shows the text of the installed package. It is no conffile and 2b's tool adopts nothing at its path: on a 1.x machine dpkg puts the link where the migration's file was, without a question, whatever that file held. One limit: `msgfmt` cannot write through such a link, so System Settings cannot install a copy of one of the three into such a home until the link is deleted. For an applet that is installed for the whole system it offers neither an installation nor an update, so its buttons do not lead there.
- The settings windows read `<uuid>.mo`, the running applets `<domain>.mo`. Paths and uuids stay: every account's `enabled-applets`, `scripts/ota_bootstrap.sh` and CaramOS Looks name `/usr/share/cinnamon/applets/Cinnamenu@json`.
- `debian/copyright.d/30-spices`: stanzas for the files as shipped: Cinnamenu GPL-3 (fredcw, jaszhix), Weather MIT (Attila Greguss, mockturtl) with weather-icons under OFL-1.1 (Lukas Bischoff, Erik Flowers), Blur Overview GPL-3 (nailfarmer, klangman), and what is inside them of others. What could not be confirmed says so.

- [ ] **Step 1: Write the failing tests.**
  - `test_spices.py`: `test_upstream_is_the_pinned_commit` (git object ids of `upstream/` computed with `git hash-object` and `git mktree` equal `sources.json`, file by file for the entries with an exception; nothing else is missing or added; needs no network); `test_the_exceptions`; `test_what_is_next_to_a_left_out_file_is_the_commits`; `test_no_left_out_file_is_in_the_repository`, `…_in_the_package`; `test_web_search_has_the_magnifier_of_the_icon_theme`; `test_a_patch_that_fits_at_another_line_only`; `test_start_menu_is_what_machines_run` (the five sha256 after patch 04); `test_start_menu_settings_file_is_todays` (Review Focus 4: sha256 `f005719f497b…`; against upstream's, as JSON, only the four values differ; the hook's writer on upstream's file gives the same bytes); `test_start_menu_speaks_vietnamese` (Review Focus 5: from the built tree, domain `caramos-cinnamenu`: `vi` gives "Tất cả ứng dụng" for "All applications", `en` gives the English text; `search.py`'s catalog, opened as that line opens it with an empty `HOME`, gives "Dừng" for "Stop"); `test_new_vietnamese_homes_have_three_links` (Review Focus 5: absolute, to catalogs of the package, and nothing else below `etc/`); `test_no_program_looks_in_the_home` (Review Focus 5: no program of the built tree holds `.local/share/locale` or `get_user_data_dir() + '/locale'`); `test_programs_stay_executable` (the six above, in the .deb); `test_every_catalog_is_built` (42, 38 and 16 languages, no msgfmt warning lost); `test_no_unused_version_folder` (no `4.0`, no `3.0`); `test_arrows_are_the_icon_sets_own`; `test_every_shipped_file_has_a_licence` (each path of the built tree matches a `Files:` pattern of `30-spices`); `test_build_is_reproducible`.
  - `test_spice_patches_match_migrations.py` (`qa-tools`): the four migrations' `patched()` chained on `upstream/Cinnamenu@json/5.8` give the bytes of patches 01–04; `caramosSearch.js` equals the migration's. It goes when 1.x machines no longer run these migrations.
  - On the real .deb: `test_shipped_paths` (under `/etc/skel/.local` only the three links; the three folders; `Cinnamenu@json.mo` and `caramos-cinnamenu.mo` for `vi`); `test_old_copy_is_replaced`: a fake root with the 1.5.4 folder's file names and other content, and the migration's catalogs as files in `/etc/skel`, then the install → the package's bytes, the three links in the place of the files, status `ii`.
- [ ] **Step 2: Run and see them fail. Step 3: Vendor** (from the 1.5.4 ISO, with the changes of hook 0170 and the migrations taken out), write the patches and the tool.
- [ ] **Step 4: Run** the tests; `make -C packages/caramos-desktop lp-build` → lintian clean, no network used; the .deb grows by about 0.9 MB.
- [ ] **Step 5: Commit.** `[build] caramos-settings-cinnamon: Cinnamenu, Weather and Blur Overview vendored at the pinned commits, translations in /usr/share/locale (TC-CIN-05, B-skel)`.

**Machines installed from an ISO up to 1.3.3** (before 30/10/2026) have Cinnamenu 5.4.14 or older, and this package brings 5.7, with another settings file. There Cinnamon rebuilds the Start menu's settings once, as at every new version of an applet: values are kept, except a number exactly at its limit (hover delay 0, an icon size of 0 or at the maximum) and the two Wikipedia settings that 5.7 no longer has. People see it as a newer Start menu: no Wikipedia search (it was off by default), earlier results listed under a calculation, and category icons that somebody switched off with size 0 back once. To avoid that too, a user step would have to rewrite the account's file before Cinnamon starts; it is not in this plan (see "Decisions").

**For 4b:** the catalogs of these three uuids in `/etc/skel` are in Task 12's list, except the three Vietnamese ones that are links of this package now. **Not listed:** those three, `extensions/cinnamon-dynamic-wallpaper@TobiZog` and its catalogs, which a person may have switched on, and the old `Cinnamenu@json/{3.2,4.0,po}`, `weather@mockturtl/{3.0,po}` (Cinnamon never loads them, and 2b leaves them where they are).

### Task 6: The Cinnamon session's defaults (stream N, M; TC-MS-07, TC-DEF-01, 02, 05)

**Files (under `payload/caramos-settings-cinnamon/` unless said):**

| Target | Content |
|---|---|
| `/etc/xdg/xdg-cinnamon/autostart/` and `/etc/xdg/xdg-cinnamon2d/autostart/`, the same five files in both | below |
| `/etc/skel/.config/autostart/mintreport.desktop` | `switched_off()` of 20261215210000 on mintreport's entry, 5,389 bytes, `acfeba10bdb5…`. Per account on purpose: a system copy breaks the switch in Startup Applications (that migration's docstring) |
| `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-override.json` | `{"pinned-apps": {"default": ["firefox.desktop", "nemo.desktop", "caramos-app-center.desktop", "cinnamon-settings.desktop"], "override-props": true}}` |
| `/usr/share/cinnamon/applets/sound@cinnamon.org/settings-override.json` | `{"keyOpen": {"default": "::", "override-props": true}}`: frees Super+Shift+S for the screenshot |
| `/etc/dconf/db/local.d/01-caramos-shortcuts`, a conffile | the groups `custom0` (Flameshot, `flameshot gui`, `['<Super><Shift>s']`), `custom1` (`caramos-print-screen`, `['Print']`) and `custom2` (`caramos-clipboard`, `['<Super>v']`) of the overlay's `02-…` and `03-caramos-clipboard-key`, comments brought up to date. dconf takes the last file name, so this one sorts before `02-`: a `02-…` or `03-…` that an administrator edited and 4b leaves, or a keyfile of their own such as `10-lab`, still wins. B-ADOPT leaves the dconf flag and keeps later edits of this file in force |
| `gschema/50-cinnamon.override` (C-SCHEMA) | below |

The five login entries. `Hidden=true` ones are byte-identical to 1.x; the two that name a wrapper get C-WRAP's path in `Exec` and in the comment:

| File | 1.x content, sha256 (all rows of B-ADOPT's table) | From |
|---|---|---|
| `org.gnome.Evolution-alarm-notify.desktop` | `0fd587fd07d2…`, 558 B | `alarm_notify_override()` of 20261010120100, new path |
| `blueman.desktop` | `6d75a1289926…`, 2,762 B | `blueman_override()` of 20261215210000, new path |
| `print-applet.desktop` | `fa1847b3523c…`, 168 B | unchanged |
| `mintupdate.desktop` | `ee85a0d29321…`, 345 B | unchanged (20261213170000) |
| `cinnamon-killer-daemon.desktop` | `af473877779b…`, 490 B | unchanged (`KILLER_ENTRY`) |

The functions run on the packages' own entries in `/etc/xdg/autostart` of the 1.5.4 Cinnamon ISO give exactly these checksums; the shipped copies are static.

`gschema/50-cinnamon.override` (everything else that sets a look, fonts, logos and wallpaper is 2c's):
```ini
[org.cinnamon]
enabled-applets=['panel1:left:0:Cinnamenu@json:0', 'panel1:center:0:grouped-window-list@cinnamon.org:1', 'panel1:right:0:systray@cinnamon.org:2', 'panel1:right:1:caramos-printers@caramos:10', 'panel1:right:2:notifications@cinnamon.org:5', 'panel1:right:3:calendar@cinnamon.org:7', 'panel1:right:4:caramos-control-center@caramos:0', 'panel1:right:5:caramos-help@caramos:8', 'panel1:right:6:cornerbar@cinnamon.org:9']
next-applet-id=11
panels-height=['1:48']
panel-scale-text-icons=false
panel-zone-icon-sizes='[{"panelId": 1, "left": 32, "center": 32, "right": 18}]'
panel-zone-symbolic-icon-sizes='[{"panelId": 1, "left": 20, "center": 20, "right": 16}]'
favorite-apps=@as []

[org.cinnamon.desktop.interface]
clock-show-date=true

[org.cinnamon.desktop.keybindings]
custom-list=['custom0', 'custom1', 'custom2']
looking-glass-keybinding=@as []

[org.cinnamon.desktop.keybindings.media-keys]
area-screenshot=@as []
area-screenshot-clip=@as []
screenshot=@as []
screenshot-clip=@as []
window-screenshot=@as []
window-screenshot-clip=@as []
screensaver=['<Control><Alt>l', '<Super>l', 'XF86ScreenSaver']

[org.cinnamon.desktop.screensaver]
lock-delay=uint32 600

[org.cinnamon.desktop.wm.preferences]
titlebar-font='Be Vietnam Pro Bold 10'

[org.cinnamon.settings-daemon.plugins.power]
lid-close-ac-action='nothing'
sleep-inactive-battery-timeout=900

[org.nemo.desktop]
trash-icon-visible=true
volumes-visible=false
```
`enabled-applets` is hook 0170's text of today. Machines on 1.5.4.12 have the same applets, instance ids and order with other position numbers (0, 1, 3, 5, 6, 7, 8). `titlebar-font` and the two Nemo keys are what `caramos-theme-apply` sets today and no default does, so that script and `/etc/xdg/autostart/caramos-theme.desktop` are not shipped; CaramOS Looks calls the script only when it exists.

**Not shipped, on purpose:** `/etc/skel/.config/autostart/flameshot.desktop` (Flameshot's package has no login entry, so the file only switches itself off), `/etc/skel/.config/cinnamon/`, the `[org/cinnamon/applets/grouped-window-list]` keys of the old dconf files (no schema, no reader).

- [ ] **Step 1: Write the failing tests** (`test_cinnamon_session.py`):
  - `test_ms07_existing_folders`, a `subTest` for 1.5.4 (2 files), 1.5.4.12 (3) and after 20261215210000 (5 and 2), 1.x bytes from `tests/data/session-1.x/`: `ii`; both folders are folders; ten files with the package's bytes, `dpkg -S` names the package; no `.dpkg-dist`; no symlink of the package at a path that was a folder; `${Conffiles}` lists no symlink. The same with an edited `blueman.desktop` → it stays, `adopt: kept user file` once.
  - `test_same_entries_in_both_sessions`; `test_commands_exist` (each `Exec` of a visible entry is a file of `caramos-settings-common`, C-WRAP).
  - `test_pins_and_badges`: Cinnamon's merge rule (`_loadTemplate`, written out in the test) on Mint's `settings-schema.json` → the four pins; every other key equals Mint's, among them `enable-window-count-badges` and `enable-notification-badges` `true`; no `number-display`.
  - `test_existing_accounts_keep_their_values` (Review Focus 4): `_doUpgrade` with `_checkSanity`, both written out in the test, on an account's file with its own pins, `keyOpen` `<Super>m` and a thumbnail size → all kept; the same on a file made from the overlay's old schema. `test_values_at_the_limit`: the only values that go back are those Cinnamon itself refuses, and they are exactly these: window list `hover-peek-opacity` at 0 (→ 100; 100 is the default) and `show-apps-order-timeout` at 100 or 10000 (→ 2500), sound `truncatetext` at 5 or 512 (→ 30). A Cinnamon update that changes one of these two files does the same today.
  - `test_edited_1x_keyfile_still_wins` (Review Focus 3): `dconf compile` over the 1.5.4 ISO's `02-caramos-screenshot-keys` with another command for `custom0` and the package's file → the edited command; `custom1` and `custom2` as shipped; the same with an own `10-lab`.
  - `test_sound_menu_has_no_shortcut` (`::`).
  - `test_theme_script_is_covered`: each `gsettings set` of `config/includes.chroot/usr/bin/caramos-theme-apply` is a value of the joined override or of this list of defaults Mint already has: `computer-icon-visible`, `home-icon-visible`, `network-icon-visible` `false`, `button-layout` `':minimize,maximize,close'`.
  - `test_shortcuts_equal_the_overlay` (the three groups, key by key), `test_dconf_flag`: after the install and after a purge caramos-ota's flag exists, and no script runs `dconf update`.
  - `effective-defaults/50-cinnamon.tsv`, read by 2c's `test_defaults.py`: 23 rows for `X-Cinnamon`, all keys of the fragment (TC-DEF-01), and 14 for `XFCE`, the keys whose schemas Xfce has too: `clock-show-date`, `custom-list`, `looking-glass-keybinding`, seven media keys, `lock-delay`, `titlebar-font`, `trash-icon-visible`, `volumes-visible` (counted on Mint 22.3's schemas). The first eleven are what 1.5.4 Xfce has today. All 14 are read only by Cinnamon and by nemo-desktop, which do not run in an Xfce session, so TC-DEF-02 holds; no `:X-Cinnamon` sections for them.
  - The two tests that read the overlay (`test_theme_script_is_covered`, `test_shortcuts_equal_the_overlay`) are skipped once 2e has deleted it.
- [ ] **Step 2: Run and see them fail. Step 3: Add** the files, and `40-session.lintian-overrides`: `package-contains-file-in-etc-skel` for `etc/skel/.config/`, its `autostart/` and the file (per account on purpose, above). **Step 4: Run** `make -C packages/caramos-desktop test` → pass; lintian clean.
- [ ] **Step 5: Commit.** `[config] caramos-settings-cinnamon: login entries, pinned apps, panel, shortcuts and the other session defaults (TC-MS-07)`.

**For 4b:** the old paths are in Task 12's list. The stray `settings-schema.json` of the window list on Xfce machines stays: nothing reads it there. An edited `blueman.desktop` or calendar entry is kept with its `Exec` in `/usr/local/libexec`; Task 12 has the rule that keeps the old wrapper for it.

### Task 7: The Xfce defaults (stream X, M; TC-DEF-06)

**Files (under `payload/caramos-settings-xfce/`):**

| Target | Source | sha256 |
|---|---|---|
| `/usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/{xfce4-desktop,xfce4-keyboard-shortcuts,xfce4-panel,xfce4-power-manager,xfwm4,xsettings}.xml` | the overlay, `config/includes.chroot.xfce/etc/xdg/caramos-xfce/…` | `c49b5521a043…`, `de86cbf20d7a…`, `6b6705b4602c…`, `c587b9829d14…`, `cf5c51d4f592…`, `ca3b74f96b98…` |
| `…/xfce4-notifyd.xml` | the constant of 20261126200100 (= 1.5.4 ISO); it is not in the overlay | `b361c775fd8e…` |
| `/usr/share/caramos/xfce/xfce4/panel/{docklike.rc,whiskermenu-1.rc}`, `…/xfce4/helpers.rc`, `…/xfce-mimeapps.list` | the overlay | `b8660d5d4697…`, `a1a37069441851…`, `5c4b570770f4…`, `aee10ebf969b…` |
| `/usr/share/caramos/xfce/xfce4/panel/default.xml` | relative symlink `../xfconf/xfce-perchannel-xml/xfce4-panel.xml` | — |
| `/usr/share/caramos/xfce/autostart/org.fcitx.Fcitx5.desktop` | the overlay | `7471252d168b…` |
| `…/autostart/{mintreport,print-applet,xiccd}.desktop` | `hidden()` of 20261119100200 on the packages' entries of the 1.5.4 Xfce ISO | `14343710d392…`, `9f7bb7e16961…`, `c0299212ba33…` |
| `…/autostart/mintupdate.desktop` | 20261213170000 | `ee85a0d29321…` |
| `…/autostart/{blueman,org.gnome.Evolution-alarm-notify}.desktop` | `blueman_override()` of 20261119100200 (1.x form `a4681aa0dd4a…`), `alarm_notify_override()` of 20261010120100 (`0fd587fd07d2…`), with C-WRAP's paths | new |
| `/etc/X11/Xsession.d/62caramos-xfce-defaults` | below | new |
| `/etc/xdg/xfce4/panel/whiskermenu-1.rc` | the overlay; a conffile at its old path, for a panel started without the session's folders (20261210200000) | `6536cc47a2c2…` |
| `/usr/share/xfce4/helpers/nemo.desktop` | the overlay | `f8b50eeb8db9…` |
| `/usr/share/xfce4/applications/thunar.desktop` | the overlay's `/usr/local/share/applications/thunar.desktop`; `/usr/share/xfce4` is first in an Xfce session's `XDG_DATA_DIRS` | `1a4f70dd3f82…` |
| `gschema/60-xfce.override` (C-SCHEMA) | `[org.gnome.nm-applet:XFCE]`, `show-applet=false` (replaces the dconf file `03-caramos-xfce-nm-applet`, whose value beat every user of that schema on both desktops) | — |

While the overlay exists, the files taken from it stay byte-identical to it, stale comments included; 2e deletes the overlay and may then edit the comments. CaramOS has no Thunar settings of its own: Thunar's come from Mint.

```sh
# This file is sourced by Xsession(5), not executed.
# CaramOS Xfce: CaramOS's defaults (/usr/share/caramos/xfce: panel, menu, theme, shortcuts, Nemo as the file manager)
# come before Linux Mint's, which 60x11-common_xdg_path put first. /etc/xdg/caramos-xfce, where they were up to 1.6,
# stays ahead when it is still there: it holds what the administrator of this computer changed.
case "$DESKTOP_SESSION" in
  xfce|xubuntu|default)
    if [ -d /usr/share/caramos/xfce ]; then
      XDG_CONFIG_DIRS="${XDG_CONFIG_DIRS#/etc/xdg/caramos-xfce:}"  # 61caramos-xfce of an older system
      XDG_CONFIG_DIRS="/usr/share/caramos/xfce:${XDG_CONFIG_DIRS:-/etc/xdg}"
      if [ -d /etc/xdg/caramos-xfce ]; then
        XDG_CONFIG_DIRS="/etc/xdg/caramos-xfce:$XDG_CONFIG_DIRS"
      fi
      export XDG_CONFIG_DIRS
    fi
    ;;
esac
```

- [ ] **Step 1: Write the failing tests** (`test_xfce_defaults.py`):
  - `test_order_of_folders`: `sh -e` sources copies of the ISO's `60x11-common_xdg_path` (`1df2f67a9322…`), optionally the old `61caramos-xfce`, and `62`, with paths moved into a temp root. No old folder → `/usr/share/caramos/xfce:/etc/xdg/xdg-xfce:/etc/xdg`; old folder, with and without `61` → `/etc/xdg/caramos-xfce:/usr/share/caramos/xfce:/etc/xdg/xdg-xfce:/etc/xdg`; a Cinnamon session → unchanged; package removed but not purged (the conffile stays, the folder is gone) → unchanged; `$#` and `$1` of the caller kept.
  - `test_equal_to_the_overlay`: every file of `config/includes.chroot.xfce/etc/xdg/caramos-xfce` byte for byte, the symlink's target too (skipped once 2e has deleted the overlay); `test_the_rest_by_checksum`: the table's other sha256, and for the two wrapper entries the 1.x bytes with only the path replaced.
  - `test_edited_file_keeps_winning` (Review Focus 3; `xfconf` in `dbus-run-session`, as 2b's runner tests), before and after an upgrade of the package. The usual case: an old folder with the whole `xfwm4.xml` of 1.5.4, one value edited → every value that file holds comes from it, the edited one included; the other channels come from the package. The small case: a file with one property → that one wins, the rest of the channel comes from the package. So an edited file keeps all its values, also those the administrator did not touch and that CaramOS changes later; that is what keeping a file means.
  - `test_whisker_fallback_adopted`: the 1.5.4.12 file at `/etc/xdg/xfce4/panel/whiskermenu-1.rc` → owned by the package, no `.dpkg-dist`; an edited one stays.
  - `test_no_old_folder_shipped`: no .deb has a path under `/etc/xdg/caramos-xfce`; `test_panel_contract`: plugin ids 1, 2, 3, 5, 6, 15, size 48 (caramos-ota's `test_xfce_panel_islands.py` keeps checking its CSS against the overlay until 2e points it here).
  - `test_network_icon_hidden_on_xfce_only`: one row in `effective-defaults/60-xfce.tsv`, `XFCE` `org.gnome.nm-applet` `show-applet` `false`; none for `X-Cinnamon`, where 2c's test then demands Mint's `true` (TC-DEF-02).
- [ ] **Step 2: Run and see them fail. Step 3: Add** the files. **Step 4: Run** the package's tests → pass; lintian clean.
- [ ] **Step 5: Commit.** `[config] caramos-settings-xfce: Xfce's defaults in /usr/share/caramos/xfce, an administrator's old folder stays ahead (TC-DEF-06)`.

**For 4b:** the old paths are in Task 12's list; caramos-ota's `caramos-order.menu` stays, and keeps its folder. Two contents that no ISO has and the replay must give: `xfce4-keyboard-shortcuts.xml` `375c47c78285…`, `xfwm4.xml` `637b80b852b9…` (1.5.4.12: the overlay's settings with another comment). **Before the handover reaches Xfce machines, 2b's Task 9 must have read the six Xfce ISOs** (1.4.0 to 1.5.4): with the old folder first, a CaramOS file whose content the table does not know is kept as if a person had edited it, and then beats the package for good. The overlay had three contents of `xfce4-panel.xml` in that time and two of `xfce4-power-manager.xml`.

### Task 8: Panel plugins inside the panel, and no Online Accounts monitor (stream X, M; TC-MS-08, 10)

Migration 20261214100000 saves about 25 MB on a 2 GB machine by running Whisker, Docklike and the tray inside the panel; 20261119100200 moves gvfs's `goa.monitor` aside. Both use diversions of the kind `local`, which clash with a package's own.

**Files:** Create: `patches/whiskermenu-in-panel/2.8/whiskermenu.desktop.patch`, `patches/docklike-in-panel/0.4/docklike.desktop.patch`, `patches/systray-in-panel/4.18/systray.desktop.patch`, `debian/caramos-settings-xfce.d/20-plugins.{patches,hide}`, `tests/data/noble-xfce/` (the four files from the 1.5.4 Xfce ISO: the three plugin files and `goa.monitor.distrib`), `tests/test_xfce_plugins.py`. Modify: `debian/caramos-settings-xfce.lintian-overrides` (without `empty-binary-package`; whichever of 7 and 8 merges first does it).

`20-plugins.patches`: `/usr/share/xfce4/panel/plugins/{whiskermenu,docklike,systray}.desktop`, owners `xfce4-whiskermenu-plugin`, `xfce4-docklike-plugin`, `xfce4-panel`, each with `local:.distrib`. `20-plugins.hide`: `/usr/share/gvfs/remote-volume-monitors/goa.monitor gvfs-backends local:.distrib`. With `local:.distrib` the owner's file is at `.distrib` on every machine, new ones too; the panel and gvfs read only `*.desktop` and `*.monitor`. The patches (`-U0`) set `X-XFCE-Internal=true` and add no comment line:

| Patch | Package's file, md5 | Patched, sha256 | The migration's copy, sha256 |
|---|---|---|---|
| `whiskermenu-in-panel` | `7954cab1b374…` | `19e4d7733c34…` | `0133cbae799a…` |
| `docklike-in-panel` | `308c9cf665e9…` | `bdcf3c429910…` | `776621e3f9db…` |
| `systray-in-panel` | `56328ed36f7f…` | `22fa0f64c27d…` | `81728eff311a…` |

Docklike is CaramOS's own rebuild, so its package could say `true` itself. It is patched like the others because phase 2 uploads no rebuilt package and 1.x machines have the local diversion anyway. When its package says `true` one day, the patch no longer applies, the package's file is used, and that is right too.

- [ ] **Step 1: Write the failing tests** (the real .deb on `mint("Xfce")`; fake owners from the data):
  - `test_new_system`: three patched sha256, `goa.monitor` absent, four diversions by `caramos-settings-xfce`.
  - `test_local_diversions_taken_over` (Review Focus 2), states `iso-1.5.4` (only `goa.monitor` diverted) and `ota-1.5.4.12` (all four, the migration's copies in place): the four diversions belong to the package, no `LOCAL` one is left, each `.distrib` is byte for byte what it was and has dpkg's md5, the three files have the patched sha256.
  - `test_plugin_files_never_missing` (Review Focus 2): `fail_at` `preinst`, `unpack` and `postinst`, and `kill_at` 1, 2, … until dpkg ends by itself, from `ota-1.5.4.12`: at each point the three files have a `[Xfce Panel]` group; after `--configure -a` or a new install, as above.
  - `test_somebody_elses_diversion`: a local diversion to `.mine`, or one by another package → the file is untouched, one log line, `ii`.
  - `test_owner_updates`: `xfce4-panel` with one more translation → still `true`, the translation is there; `xfce4-whiskermenu-plugin` 2.20 → patched by the `2.8` file; an owner whose file already says `true` → its file is used.
  - `test_remove_and_purge`: the packages' own files and `goa.monitor` are back, no diversion of any kind.
- [ ] **Step 2: Run and see them fail. Step 3: Add** the declarations and patches. **Step 4: Run** the package's tests; `desktop-piuparts` green for Xfce.
- [ ] **Step 5: Commit.** `[build] caramos-settings-xfce: Whisker, Docklike and the tray inside the panel, the migrations' diversions taken over (TC-MS-08, 10)`.

**For 4b:** nothing to delete; the package has the diversions. Machines below 1.5.4.10 have none for the three plugins and are the `iso-1.5.4` state.

### Task 9: caramos-launcher finds the new folder (stream X, S; can start now)

`caramos-launcher --use` restarts the panel with CaramOS's defaults, and names only `/etc/xdg/caramos-xfce`. On the new ISO that folder may not exist; a panel started without the defaults makes Whisker save an empty favourites list for good (20261210200000).

**Files:** Modify: `packages/xfce4-caramos-plugin/src/caramos-launcher` (`start_panel`), `packages/xfce4-caramos-plugin/README.md` (two paths), `packages/xfce4-docklike-plugin/README.md` (one path). Create: `packages/xfce4-caramos-plugin/tests/test-launcher-dirs.py`, run where `test-launcher.py` is run.

- `start_panel`: take both folders out of the list, wherever they stand, then put `/usr/share/caramos/xfce` in front, and `/etc/xdg/caramos-xfce` in front of that, each only when it exists. So the order is always that of Task 7's snippet, also in a session that began before the package came.
- No version bump: the changelog's `UNRELEASED` entry gets a line, and the 1.7.0 release (4a) numbers it. Until then 2e puts the locally built .deb on the ISO (`scripts/ota_bootstrap.sh` takes `packages/xfce4-caramos-plugin/build/*.deb` already).

- [ ] **Step 1: Write the failing test:** the function, taken from the script with both paths moved to a temp folder and a stub `xfce4-panel` that writes its `XDG_CONFIG_DIRS` to a file: only the new folder → it is first; both → old, new, rest; both already listed → unchanged; only the old one listed, both there → old, new, rest; neither there → the rest unchanged.
- [ ] **Step 2: Run and see it fail. Step 3: Implement. Step 4: Run** the plugin's test target. **Step 5: Commit.** `[build] caramos-launcher: the panel starts with CaramOS's defaults from /usr/share/caramos/xfce too`.

### Task 10: Nothing forgotten: the coverage test and the record (stream Z, M)

**Files:**
- Create: `tests/data/coverage-2d.tsv` (the two blocks of "Coverage" below), `tests/test_coverage_2d.py`, `docs/caramos-1.7-packages/{golden-allow-2d.txt,golden-allow-2d-xfce.txt}`
- Create: `debian/caramos-settings-xfce.d/40-defaults.{depends,recommends}`
- Modify: `debian/control` (one description), `README.md` (package), `docs/caramos-1.7-packages/{README.md,plan-phase-2.md,qa-runs/phase-2.md}`

**Contents:**
- `caramos-settings-xfce`: `Depends: xfce4-whiskermenu-plugin`; `Recommends: xfce4-docklike-plugin, xfce4-caramos-plugin` (they are only on the CaramOS PPA, so a `Depends` would break the dependency check of CI; 2e installs them by name, as `install_xfce_panel_plugins` does today). Its description in `debian/control` loses "file manager actions".
- `golden-allow-2d.txt`: one rule per record of the invisible lines of "Golden differences", in the format of `tools/qa/README.md` (`<pattern on kind:key>  # <reason>`); 2e joins it with 2c's. `golden-allow-2d-xfce.txt` (23/12/2026): the rules that are true for the Xfce image alone; 2e joins it for Xfce only.
- `takeover-paths.txt` lacks `/etc/skel/.local/share/locale` today; 2b's Task 6 adds it, and the `+` of the table goes then. *Done:* the list has it, the row has no `+` (Task 10).

- [ ] **Step 1: Write the failing tests** (`test_coverage_2d.py`, on the real .debs):
  - `test_every_path_has_one_row`: each path of `takeover-paths.txt` that matches `AREA` (below) matches exactly one row; each row matches at least one path or is marked `+` (a path the list lacked).
  - `test_every_per_user_migration_has_a_row`: the migrations of `inventory.md` with kind D or E, 42 today (44 with 1.6.0's two of Task 11), are exactly those of the second block.
  - `test_rows_are_true`: `ship` and `moved`: the target is in the named .deb; `patch`: it is in that package's installed manifest; `hide`: the built postinst calls `caramos_hide` with it; `override`: the joined override has the key; `dconf`; `applet`: the `settings-override.json` has the key; `drop`: no CaramOS .deb has the path; `2c`: `caramos-settings-common`, `caramos-branding` or `caramos-artwork` ships it.
  - `test_nothing_unexplained`: every file of the two .debs is the target of a row, below one, or in this list: `usr/share/doc`, `usr/share/lintian`, `usr/share/caramos/{patches,originals}`, `usr/share/locale/*/LC_MESSAGES/` with a name of Task 5's `sources.json`, `etc/skel/.local/share/locale/vi/LC_MESSAGES/` with one that has `"skel": ["vi"]` there, `usr/share/cinnamon/applets/*@cinnamon.org/settings-override.json`.
  - `test_replaced_paths_are_leftovers`: every row `moved`, `drop`, `override`, `dconf` or `applet` whose old path exists on a 1.5.4 ISO is in Task 12's lists, or a package ships that path, or the row says why it stays.
  - From the review (23/12/2026): `test_every_path_of_1_5_4_has_a_row`, because `takeover-paths.txt` names some folders only; `test_folder_rows_name_every_file`: each old file below a folder of a `/**` row is in the package too, or in the test's list with its reason; `test_golden_rules_hide_no_file_that_stays` and the samples of `test_golden_allow_file_is_valid`: no rule of the golden lists is wide enough to hide a loss.
- [ ] **Step 2: Run and see them fail. Step 3: Add** the table and the lines. A row that turns out false is corrected here and in the plan, with the reason in the PR.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test`, `make lp-build`, `desktop-piuparts` for both editions.
- [ ] **Step 5: Record** in `qa-runs/phase-2.md`, section "2d": TC-MS-07..10 (CI links), TC-CIN-01 (the first daily run on the patch files), the CI parts of TC-DEF-01, 02, 06 and TC-CIN-05; and for 2e, the VM parts: TC-DEF-01, 02, 05, 06, TC-CIN-02..05, that `cinnamon2d` starts with the three entries that are new for it, the tray at 18 px and the badges. README status, `plan-phase-2.md` (2d done).
- [ ] **Step 6: Commit.** `[build] caramos-desktop: every Cinnamon and Xfce path and default accounted for, checked in CI`.

### Task 11: What 1.6.0 adds (stream Z, M; blocked until `main` with 1.6.0 is merged into the branch)

Read in PR #131 (`7cb5e4ec`), which is still open; check every line against the merged code first.

- Cinnamenu: patch `07` from migration 20261216100100 (`applet.js`, `categoriesview.js`), with its line in `test_spice_patches_match_migrations.py`.
- Whisker: `sort-categories=false` in `whiskermenu-1.rc` (20261216100200). caramos-ota ships `/etc/xdg/caramos-xfce/menus/applications-merged/caramos-order.menu` itself; the old folder is in `XDG_CONFIG_DIRS` whenever it exists, so no copy is needed.
- CaramOS Looks reads the old folder in `customize/xfce.py` (`CARAMOS_XDG`, `panel_env()`, `DOCKLIKE_DEFAULTS`): the package's folder too, in Task 7's order. `customize/` is a copy: the change goes to the `caramos-looks` repository first, then the copy is synced.
- Looks makes its applet copies again when `/var/lib/caramos-ota/look-sources-changed` exists. Nothing sets it when the package updates Cinnamenu: caramos-ota's `debian/triggers` gets `interest-noawait /usr/share/cinnamon/applets/Cinnamenu@json`.
- The coverage table and `test_every_per_user_migration_has_a_row` get the new migrations.

- [ ] **Step 1:** a failing test per line, in the test file that owns it. **Steps 2–4:** see it fail, change, pass; `make -C packages/caramos-desktop test`, caramos-ota's unit suite, `qa-tools`. **Step 5: Commit** per package.

### Task 12: What the handover may delete, for 2c and 2d together (stream L, S; right after 2b's Task 8, before its Task 9)

2b's `test_leftovers_are_safe` runs on every PR and wants a row in `known-checksums.tsv` for each listed path, and the generator only looks at the lists that exist when it runs. With one list per content task, every one of those PRs would have to write the same generated tables again. The contents are all known now, so they go in once, before the content does, with the tables in the same PR. 2b's Task 9 comes after it, because the generator takes a picture's checksum from an ISO only when a list names the picture; the other way round, the 30 older ISOs would be read twice.

The six lists of 2c are from `plan-phase-2c.md`, compared with its coverage table on 22/12/2026. No task of 2c writes a list; its Task 14 (`test_old_paths_are_listed`) compares them with its table again, and a difference is corrected here.

**Files:** Create: the ten lists below in `data/leftovers/`, `tools/build/tests/test_adoption_leftovers.py`. Modify, only by the tool: `data/known-checksums.tsv`, `data/adoption-inputs.json`, and `tools/build/adoption/{iso-seeds.tar.xz,forms/**}` when it changes them.

One path per line, as B-LEFT says; `{a,b}` and ranges are written out in the files. Every folder that only these files made is listed too, with a `/` at the end, deepest first. The lists hold 308 files and links, and each has a known writer: 300 are on a CaramOS 1.5.4 ISO, all 144 pictures and links of `20-boot.txt` among them, and migrations made after 1.5.4 write the other eight (checked 22/12/2026; with the link `default.png` of the Plymouth folder since 23/12/2026). **So a path without a row is a gap in the generator, never a reason to take the path out of its list.**

| List | Paths |
|---|---|
| `20-boot.txt` (2c Task 6) | `/usr/share/plymouth/themes/caramos/`: `animation-0002.png` to `animation-0036.png`, `throbber-0002.png` to `throbber-0030.png`, `caramos-dark.png`, `caramos-light.png`, `caramos-wallpaper.png`, `plymouth-logo.png`, `splash.png`, `wallpaper2.png`, `watermark.png`, and the link `default.png`. `/usr/share/backgrounds/caramos/`: `animation-0001.png` to `animation-0036.png`, `throbber-0001.png` to `throbber-0030.png`, `bullet.png`, `entry.png`, `lock.png`, `plymouth-logo.png`, `splash.png`, `watermark.png` |
| `30-greeter.txt` (2c Task 7) | `/etc/lightdm/slick-greeter.conf` |
| `30-defaults.txt` (2c Task 8) | `/usr/share/glib-2.0/schemas/99_caramos.gschema.override`, `/etc/dconf/db/local.d/00-caramos-theme` |
| `35-input-method.txt` (2c Task 9) | `/usr/local/bin/caramos-fcitx5-lotus-enable`, `/usr/local/sbin/caramos-fcitx5-lotus-system-enable`, `/etc/systemd/system/caramos-fcitx5-lotus-system-enable.service` |
| `40-system.txt` (2c Task 10) | `/etc/systemd/system/earlyoom.service.d/caramos.conf` |
| `50-menu.txt` (2c Task 12) | `/usr/local/libexec/{caramos-blueman-applet,caramos-evolution-alarm-notify}`; `/usr/local/share/applications/{mintupdate,mintinstall,org.fcitx.Fcitx5,org.fcitx.fcitx5-migrator,kbd-layout-viewer5}.desktop`; `/usr/local/share/dbus-1/services/org.flameshot.Flameshot.service`; the 21 `/etc/skel/.local/share/locale/<lang>/LC_MESSAGES/create-desktop-shortcut@anaximeno.mo` |
| `20-cinnamon-code.txt` (Task 3) | `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js.caramos-running-dot-backup`, `/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js.caramos-hover-backup` |
| `30-cinnamon-spices.txt` (Task 5) | the 41, 37 and 15 catalogs of `Cinnamenu@json`, `weather@mockturtl` and `blur-overview@nailfarmer.nailfarmer.com` in `/etc/skel/.local/share/locale/<lang>/LC_MESSAGES/` (without `vi`), and the folders up to `/etc/skel/.local/share/locale/` |
| `40-cinnamon-session.txt` (Task 6) | `/etc/dconf/db/local.d/{01-caramos-task17-panel,02-caramos-screenshot-keys,03-caramos-clipboard-key}`; `/etc/xdg/autostart/caramos-theme.desktop`; `/usr/bin/caramos-theme-apply`; `/etc/skel/.config/autostart/flameshot.desktop`; `/etc/skel/.config/cinnamon/{.gitkeep,spices/sound@cinnamon.org/sound@cinnamon.org.json}`; for Xfce machines, which got them from migrations without an edition limit, `/etc/xdg/xdg-cinnamon/autostart/{org.gnome.Evolution-alarm-notify,print-applet,mintupdate}.desktop` |
| `40-xfce-defaults.txt` (Task 7) | under `/etc/xdg/caramos-xfce/` the 19 files and links of Task 7's table at their old place; `/etc/X11/Xsession.d/61caramos-xfce`; `/etc/dconf/db/local.d/03-caramos-xfce-nm-applet`; `/usr/local/share/applications/thunar.desktop`. Cinnamon machines have one of them, `autostart/mintupdate.desktop` |

**Not listed, and why:** `/etc/dconf/db/local.d/90-caramos-three-dock-taskbar` (on no image, no migration writes it, so it can have no row); the link `default.png` in `backgrounds/caramos`, which the package ships (the dangling one in the Plymouth folder is listed since 23/12/2026, vm-cin1 finding 5); the old pictures in `backgrounds/caramos` that an account may use (2c Task 4); Cinnamenu's and Weather's old version folders (Task 5); `/etc/skel/.local/share/locale/vi/LC_MESSAGES/{Cinnamenu@json,weather@mockturtl,blur-overview@nailfarmer.nailfarmer.com}.mo`, where `caramos-settings-cinnamon` ships three links (Task 5); the dynamic wallpaper extension with its 14 catalogs in `/etc/skel/.local/share/locale`, which a new account on such a machine still needs, so those folders stay; `/usr/local/bin/neofetch` and `/etc/caramos-customized` (2c Task 12).

- [ ] **Step 1: Write the lists** and run `python3 -B -m unittest discover -s tools/build/tests -t tools/build -p 'test_adoption*' -v` → `test_leftovers_are_safe` fails and names the paths without a row, among them the two backups and the pictures. Add `test_adoption_leftovers.py` (`qa-tools`), on the committed table, with values that do not come from the generator: `test_boot_pictures_have_their_checksum`: `animation-0002.png` has the row `71007dfb8990e8e710122f4e0f78ab7b3f4bcc9a1231805fe317b4b78b5f2e14` in both folders, `/usr/share/plymouth/themes/caramos` and `/usr/share/backgrounds/caramos` (the file of both 1.5.4 ISOs, 19,051 B), and no `.png` of the table has the checksum of an empty file, `e3b0c44298fc…`: in a replay an empty file stands for a picture. `test_a_link_is_known_by_its_target`: `/etc/xdg/caramos-xfce/xfce4/panel/default.xml` has the row `47ec48b0c8a048493b1a6b543a161651570b83e9fdc98a51b141a55e2bd2c360`, the sha256 of the text `../xfconf/xfce-perchannel-xml/xfce4-panel.xml`. → Both fail.
- [ ] **Step 2: Add the four local images again,** because a seed takes a picture's checksum only when a list names it. The tool is of 2b's Task 6; the ISOs are in the root of the main checkout (`$ISOS`), to be read only:
  ```bash
  add() { python3 -I tools/build/adoption/iso_seed.py add --iso "$ISOS/$1" --release "$2" --edition "$3"; }
  add CaramOS-1.5.4-cinnamon-amd64.iso 1.5.4 cinnamon
  add CaramOS-1.5.4-xfce-amd64.iso 1.5.4 xfce
  add linuxmint-22.3-cinnamon-64bit.iso mint22.3 cinnamon
  add linuxmint-22.3-xfce-64bit.iso mint22.3 xfce
  ```
  Then run `adoption_tables.py --write` (Docker, minutes) → every path has its row. When one has none, the gap goes to 2b's stream C, through the controller, with the path's name and the ISO or migration that writes it. The path stays in its list and this PR waits for the fix.
- [ ] **Step 3: Run** the same tests and `adoption_tables.py --check` → pass; `make -C packages/caramos-desktop test` → pass.
- [ ] **Step 4: Commit.** `[build] caramos-desktop: every old CaramOS path the handover may delete, 2c's and 2d's, with their known contents`.

**For 4b, two rules more than B-LEFT's.** A link is compared by its target text, never by the file it points to, and is deleted before its target, but only together with it. There is one, `/etc/xdg/caramos-xfce/xfce4/panel/default.xml`; when it stays without its target, it dangles, and its folder never becomes empty; when it goes and an edited `xfce4-panel.xml` stays, the panel takes CaramOS's layout instead of the administrator's. And `/usr/local/libexec/caramos-blueman-applet` and `…/caramos-evolution-alarm-notify` go last, only when no file under `/etc/xdg` and no login entry of an account (`~/.config/autostart`) names them. A login entry that somebody edited is kept with its old `Exec`, and without the wrapper Bluetooth's icon or the reminders would no longer start there.

---

## Coverage

Two blocks, tab-separated, copied by Task 10 into `tests/data/coverage-2d.tsv`; a test compares the two copies. Nothing tests the third column of the second block, it is for people: a change of a default there needs somebody's look. `**` stands for everything below a folder; `{a,b}` for either. `+` marks a path that `takeover-paths.txt` lacks today.

`AREA` = `^/etc/(X11/Xsession\.d/61|dconf/db/local\.d/(01|02|03|90)|skel/\.(config/(autostart|cinnamon)|local/share/locale)|xdg/(autostart/caramos-theme|caramos-xfce|xdg-cinnamon|xfce4))|^/usr/(bin/caramos-theme-apply|lib/linuxmint/mintreport|local/share/applications/thunar|share/(cinnamon|gnome-background-properties|gvfs|linuxmint/mintreport|nemo/actions/change-background|xfce4))`

```tsv
# path	how	target or key in 1.7	task
/etc/X11/Xsession.d/61caramos-xfce	moved	/etc/X11/Xsession.d/62caramos-xfce-defaults	7
/etc/dconf/db/local.d/01-caramos-task17-panel	override	org.cinnamon enabled-applets	6
/etc/dconf/db/local.d/02-caramos-screenshot-keys	dconf	/etc/dconf/db/local.d/01-caramos-shortcuts	6
/etc/dconf/db/local.d/03-caramos-clipboard-key	dconf	/etc/dconf/db/local.d/01-caramos-shortcuts	6
/etc/dconf/db/local.d/03-caramos-xfce-nm-applet	override	org.gnome.nm-applet:XFCE show-applet	7
/etc/dconf/db/local.d/90-caramos-three-dock-taskbar	drop	only ever deleted, on no image	6
/etc/skel/.config/autostart/copyq.desktop	drop	gone since 1.3.0	6
/etc/skel/.config/autostart/flameshot.desktop	drop	only switched itself off	6
/etc/skel/.config/autostart/mintreport.desktop	ship	/etc/skel/.config/autostart/mintreport.desktop	6
/etc/skel/.config/cinnamon/.gitkeep	drop	empty	6
/etc/skel/.config/cinnamon/spices/sound@cinnamon.org/sound@cinnamon.org.json	applet	sound@cinnamon.org keyOpen	6
/etc/skel/.local/share/locale/**	moved	/usr/share/locale/vi/LC_MESSAGES/caramos-cinnamenu.mo	5
/etc/xdg/autostart/caramos-theme.desktop	drop	the override has its values	6
/usr/bin/caramos-theme-apply	drop	the override has its values	6
# But caramos-ota's menus/applications-merged/caramos-order.menu, the order of the Whisker menu's groups: it stays there.
/etc/xdg/caramos-xfce/**	moved	/usr/share/caramos/xfce	7
/etc/xdg/xdg-cinnamon/**	ship	/etc/xdg/xdg-cinnamon/autostart	6
/etc/xdg/xdg-cinnamon2d/**	ship	/etc/xdg/xdg-cinnamon2d/autostart	6
/etc/xdg/xfce4/panel/whiskermenu-1.rc	ship	/etc/xdg/xfce4/panel/whiskermenu-1.rc	7
/usr/lib/libreoffice/program/ooenv	ship	same path	6+
/usr/lib/linuxmint/mintreport/app.py	patch	/usr/lib/linuxmint/mintreport/app.py	4
/usr/share/linuxmint/mintreport/mintreport.ui	patch	/usr/share/linuxmint/mintreport/mintreport.ui	4
/usr/local/share/applications/thunar.desktop	moved	/usr/share/xfce4/applications/thunar.desktop	7
/usr/share/cinnamon-background-properties/caramos.xml	ship	/usr/share/cinnamon-background-properties/caramos.xml	3
/usr/share/cinnamon-background-properties/linuxmint.xml	hide	/usr/share/cinnamon-background-properties/linuxmint.xml	3
/usr/share/{cinnamon,gnome}-background-properties/linuxmint-wallpapers.xml	drop	Mint's own, unchanged on both ISOs	3
# But not the files that 6.6 has no use for: the folders for older versions, po, the search engines' logos, icon.svg.
/usr/share/cinnamon/applets/Cinnamenu@json/**	ship	/usr/share/cinnamon/applets/Cinnamenu@json	5
/usr/share/cinnamon/applets/weather@mockturtl/**	ship	/usr/share/cinnamon/applets/weather@mockturtl	5
/usr/share/cinnamon/extensions/blur-overview@nailfarmer.nailfarmer.com/**	ship	/usr/share/cinnamon/extensions/blur-overview@nailfarmer.nailfarmer.com	5
/usr/share/cinnamon/extensions/{cinnamon-dynamic-wallpaper@TobiZog,Watermark@germanfr}/**	drop	decision 1; the second was on no image	5
/usr/share/cinnamon/applets/calendar@cinnamon.org/{applet,calendar}.js	patch	same path	3
/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js	patch	same path	3
/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json	applet	grouped-window-list@cinnamon.org pinned-apps	6
/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js	patch	same path	3
/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js.caramos-running-dot-backup	drop	in leftovers/20-cinnamon-code.txt	3
/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js.caramos-hover-backup	drop	in leftovers/20-cinnamon-code.txt	3
/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py	patch	same path	3
/usr/share/cinnamon/js/{misc/inputMethod,ui/panel}.js	patch	same path	3
# On Xfce, where the entry never shows, the .originals line of caramos-settings-xfce (Task 7) gives Mint's file back
# after caramos-ota's postinst (1.5.4.11 and later) changed it there too.
/usr/share/nemo/actions/change-background.nemo_action	patch	same path	3
/usr/share/cinnamon/applications	2c	/usr/share/cinnamon/applications	2c
/usr/share/cinnamon2d/**	2c	/usr/share/cinnamon2d/applications	2c
/usr/share/glib-2.0/schemas/zz_caramos_cinnamon.gschema.override	ship	/usr/share/glib-2.0/schemas/zz_caramos_cinnamon.gschema.override	6+
/usr/share/gvfs/remote-volume-monitors/goa.monitor	hide	/usr/share/gvfs/remote-volume-monitors/goa.monitor	8
/usr/share/gvfs/remote-volume-monitors/goa.monitor.distrib	hide	/usr/share/gvfs/remote-volume-monitors/goa.monitor	8
/usr/share/xfce4/applications/xfce-settings-manager.desktop	ship	same path	7+
/usr/share/xfce4/helpers/nemo.desktop	ship	/usr/share/xfce4/helpers/nemo.desktop	7
/usr/share/xfce4/panel/plugins/{whiskermenu,docklike,systray}.desktop	patch	same path	8
/usr/share/xfce4/panel/plugins/{whiskermenu,docklike,systray}.desktop.distrib	patch	/usr/share/xfce4/panel/plugins/{whiskermenu,docklike,systray}.desktop	8
```

```tsv
# migration	what it writes for a user	where a new account gets it in 1.7	task
20260715090258	Control Center on the panel	override org.cinnamon enabled-applets	6
20260803120000	three islands: applets, height, icon sizes	override org.cinnamon enabled-applets, panels-height, panel-zone-icon-sizes, panel-zone-symbolic-icon-sizes	6
20260804223346	wallpaper	override org.cinnamon.desktop.background picture-uri	2c
20260805111120	pinned apps; no stock launchers on the desktop	applet grouped-window-list@cinnamon.org pinned-apps; skel without them	6, 2c
20261009120000	App Center launcher on the desktop	skel	2c
20261010120100	Flameshot not at login	no entry in a new home	6
20261012180000	Feedback & Help on the panel	override org.cinnamon enabled-applets	6
20261014120000	CopyQ not at login	no entry in a new home	6
20261016220000	translations of the spices	/usr/share/locale; the Nemo action's	5, 2c
20261022120000	Fcitx profile	skel	2c
20261105120000	Lotus settings	skel	2c
20261112100000	Super+Shift+S; Cinnamon's own screenshot keys off	dconf custom0; override media-keys, custom-list	6
20261119100000	archives do not open in Nemo	skel mimeapps.list	2c
20261119100200	xfwm4 without OpenGL	xfwm4.xml /general/vblank_mode xpresent	7
20261120100000	Super+V	dconf custom2; xfce4-keyboard-shortcuts.xml <Super>v	6, 7
20261120100400	no Xfce clock, the Control Center has it	xfce4-panel.xml plugin-ids	7
20261120100500	round menu	whiskermenu-1.rc menu-opacity=99	7
20261120100700	Super+L, Ctrl+Alt+L, Ctrl+Alt+Del	override media-keys screensaver, looking-glass-keybinding; xfce4-keyboard-shortcuts.xml	6, 7
20261122100100	document templates	caramos-ota's user service	stays
20261124100000	Show desktop at the edge	override org.cinnamon enabled-applets (cornerbar); xfce4-panel.xml plugin-15	6, 7
20261124100100	Super+D, Super+E	xfce4-keyboard-shortcuts.xml <Super>d, <Super>e	7
20261124100200	Print Screen to the clipboard	dconf custom1; xfce4-keyboard-shortcuts.xml Print	6, 7
20261124140000	Trash on the desktop, no drives	override org.nemo.desktop trash-icon-visible, volumes-visible; xfce4-desktop.xml show-trash	6, 7
20261125120000	computer lab	caramos-ota	stays
20261125130000	screen locks later	override org.cinnamon.desktop.screensaver lock-delay; xfce4-power-manager.xml blank-on-ac, blank-on-battery; light-locker	6, 7, 2c
20261125130100	keyring at automatic login	caramos-ota's 96caramos-login-actions	stays
20261126200100	notifications bottom right	xfce4-notifyd.xml notify-location	7
20261205100100	Print Queue on the panel	override org.cinnamon enabled-applets (caramos-printers)	6
20261205100200	Ctrl+Print after 5 seconds	xfce4-keyboard-shortcuts.xml <Primary>Print	7
20261210180000	Files icon in Vietnamese	skel Desktop/nemo.desktop	2c
20261210190000	login screen	greeter css	2c
20261211140000	file dialogs fit the screen	caramos-ota's override, :XFCE section	stays
20261211160000	CaramOS Looks' extension on	caramos-ota: CaramOS Looks at the first login	stays
20261213200000	windows open in the middle	xfwm4.xml placement_ratio 100, placement_mode center	7
20261213200100	login screen	greeter css	2c
20261215100100	login screen	greeter css	2c
20261215130000	busy cursor	override cursor-theme; xsettings.xml CursorThemeName	2c, 7
20261215210000	System Reports, Flameshot, killer daemon not at login; Bluetooth only with an adapter	skel mintreport.desktop; login entries of both sessions	6
20261216100000	invitation to the new look	caramos-ota: /etc/skel/.config/caramos/look/first-run	stays
20261218100000	App Center icon	skel	2c
v1_0_10	panel icon sizes	override panel-zone-icon-sizes	6
v1_0_7	panel layout	override enabled-applets	6
v1_0_8	Software Manager pinned	dropped: undone by 20260805111120 and 20261215140000	6
v1_0_9	input method	skel, profile.d	2c
```

**How a reviewer checks this without reading it line by line.** Before Task 10 exists, from the top of the repository:

```bash
python3 -I - <<'EOF'
import re
base = "docs/caramos-1.7-packages/"
plan = open(base + "plan-phase-2d.md", encoding="utf-8").read()
area = re.search(r"`AREA` = `(.+?)`\n", plan).group(1)
paths, users = [[l.split("\t") for l in b.splitlines() if l and l[0] != "#"] for b in re.findall(r"```tsv\n(.*?)```", plan, re.S)]
def rx(p):
    p = re.escape(p).replace(r"\{", "(").replace(r"\}", ")").replace(",", "|")
    return re.compile(re.sub(r"/\\\*\\\*$", "(/.*)?", p) + "$")
rows = [(rx(r[0]), r[0]) for r in paths]
take = [l.split("  #")[0].strip() for l in open(base + "research/takeover-paths.txt", encoding="utf-8") if l.startswith("/")]
take = [p for p in take if re.search(area, p)]
for p in take:
    hits = [name for r, name in rows if r.match(p)]
    if len(hits) != 1: print("path:", p, hits)
unused = [name for r, name in rows if not any(r.match(p) for p in take)]
inv = open(base + "research/inventory.md", encoding="utf-8").read()
want = {m[1].split("_")[0] if m[1][0] == "2" else m[1] for m in re.finditer(r"^\| (2026\d+_\w+|v1_0_\d+) \|[^|]*\|[^|]*\| (?=[^|]*\b[DE]\b)([A-Z+]+)", inv, re.M) if set("DE") & set(m[2])}
have = [r[0] for r in users]
print(len(take), "paths,", len(want), "migrations; rows without a listed path:", unused)
print("missing:", sorted(want - set(have)), "extra:", sorted(set(have) - want), "twice:", sorted({h for h in have if have.count(h) > 1}))
EOF
```

It prints no `path:` line, `89 paths, 42 migrations`, `missing: [] extra: [] twice: []`, and one row without a listed path, the one marked `+` (run on 22/12/2026, after PR #308 added a path to the list). On 23/12/2026, with 1.6.0 merged and Task 11's rows in (Task 10): `99 paths, 44 migrations; rows without a listed path: []`, and again no `path:` line and three empty lists. From Task 10 on, `test_coverage_2d.py` does the same in CI and compares the table with the built packages in both directions.

## What each task gives the handover (4b)

| | From | What 4b does |
|---|---|---|
| Known checksums | 2b's generator, `data/known-checksums.tsv`; the checksums of Tasks 1, 6 and 7 are the check that the table is complete | nothing by itself |
| Leftovers to delete | Task 12: ten lists in `data/leftovers/`, 2c's and 2d's, both editions' paths, because migrations wrote each edition's files on the other | deletes a listed path when its content is in the table and no package owns it, then the empty folders; the link and the two wrappers under Task 12's two extra rules; `40-cinnamon-session.txt` and `40-xfce-defaults.txt` only under the condition at their head (both desktops on one computer); Xfce machines only after 2b's Task 9 has read the six Xfce ISOs (Task 7), and never before Task 11: CaramOS Looks reads `/etc/xdg/caramos-xfce` by its literal path |
| What changes on the screen | on every Cinnamon machine: a magnifier instead of the search engine's logo in the Start menu (Task 5). On a machine still in the 1.5.4 state: tray icons 18 px instead of 16, window counts and notification marks on the taskbar, also in existing accounts (decisions 3 and 4). On a machine installed from an ISO up to 1.3.3: Cinnamenu 5.7 instead of 5.4.14 or older, so another version of the Start menu, without the Wikipedia search and with a history in the calculator; category icons switched off with size 0 come back once (Task 5) | all of these are allowed differences of the before/after comparison (M2), each only on its kind of machine |
| Local diversions | none left: Task 8 takes over the four of Xfce when the package is configured (`mint-remove-application` is 2c's) | checks that no `LOCAL` CaramOS diversion is left |
| Files of Mint's packages | known 1.x forms go back to Mint's bytes and are patched (Tasks 3, 4) | only where the log has `patch: waiting for`: installs `cinnamon-common`, `nemo-data` or `mintreport` again, when that version is still offered; else the file waits for Mint's next update |
| Defaults of existing accounts | nothing to do: accounts keep their values, with the limit of Cinnamon's own rule (Tasks 5 and 6). An account that never had its own `enabled-applets` sees the same applets in the same order from the override | stamps the baseline (design 4.3) |
| Conversion (phase 3) | the keys to reset are those of the joined override, `01-caramos-shortcuts` and the channel files of Task 7, all read from the packages (2b Task 11, whose `default_keys` still looks for `50-caramos-*`) | — |

## Golden differences

What differs on the new ISO from an ISO built from `main` the old way (TC-ISO-04). **Bold** lines can be seen by a person and go to the owner with 2e's list; the others are for `golden-allow-2d.txt`, and those that are true for the Xfce image alone for `golden-allow-2d-xfce.txt` (23/12/2026: a rule meant for Xfce would hide a loss on Cinnamon).

1. **Cinnamon: tray icons 18 px instead of 16.** Machines in use have 18 px since their first Cinnamon update; one that never had an update changes at the handover.
2. **Cinnamon: the taskbar shows the number of windows and a mark for notifications on an app's icon,** and the window list's settings have Mint's full set of options. The same as on machines in use after a Cinnamon update; on one that never had an update, existing accounts get them at the handover.
3. **Cinnamon: "Cinnamon Dynamic Wallpaper" is no longer in the list of extensions.** It was never switched on.
4. **Cinnamon: Startup Applications no longer lists a switched-off Flameshot.**
5. **"Cinnamon (Software Rendering)" session:** no Update Manager icon and no print-queue icon in the tray, and the calendar reminder waits for a first event, as in the normal session.
6. **Weather, for whoever adds it:** its texts and its two windows in the account's language on every account, and other arrows, as large as before: the wind's have a narrower head, and the ones on its buttons are arrows instead of angles.
7. **Start menu: beside the web search result, and beside its suggestions, is a magnifier in the text colour** and no longer Google's logo, or the logo of the engine that somebody chose. The search is the same. Baidu, Yandex, AOL and an address of one's own had a black magnifier before, hard to see on the dark theme.
8. A new home has three links in `~/.local/share/locale` instead of 131 files (2.4 MB). They are the Vietnamese catalogs, so a new account in another language sees three things in English that it had in its language: the About window of the Start menu, of Weather and of Blur Overview, the names of the shortcuts of the first two in the keyboard settings, and Weather's name in "Remove '…'". The menu and all windows of the applets are in its language. It has no `~/.config/cinnamon/spices/sound@cinnamon.org`, no `~/.config/autostart/flameshot.desktop` and no `~/.config/caramos-theme-applied`; its dconf does not hold copies of the theme and wallpaper defaults, so a later CaramOS default reaches it.
9. `/etc/dconf/db/local.d/00`–`03`, `/usr/bin/caramos-theme-apply` and `/etc/xdg/autostart/caramos-theme.desktop` are gone, `local.d/01-caramos-shortcuts` is there; the values come from the gschema override. The keys under `/org/cinnamon/applets/grouped-window-list` are gone; nothing read them.
10. `/etc/xdg/caramos-xfce` and `61caramos-xfce` → `/usr/share/caramos/xfce` and `62caramos-xfce-defaults`; `thunar.desktop` moves to `/usr/share/xfce4/applications`. The folder `/etc/xdg/caramos-xfce` stays on both editions, with caramos-ota's order of the Whisker menu's groups. The Xfce image no longer has Cinnamon's login entries and a stray Cinnamon file. On Cinnamon two login entries change in one line: Bluetooth's and the calendar reminder's start 2c's wrappers in `/usr/libexec/caramos`.
11. `dpkg-divert --list`: nine more entries on Cinnamon, four on Xfce that were `LOCAL`, two for mintreport; `*.real` and `*.distrib` files next to them; `cinnamon-common`, `nemo-data` and `xfce4-panel` files are no longer "modified" for `dpkg --verify`. New under `/usr/share/caramos`: `patches`, `originals` and Task 6's user step. `calendar.js` has other lunar lines than the 1.6.0 image (`0364260d…` → `35e8fbac…`), counted anew from the astronomy: the same days until 6 May 2054. Docklike's file says "inside the panel" again, which the 1.6.0 image had lost and computers in use have.
12. Cinnamenu without its `4.0` and `po` folders, its `icon.svg` and the logos (7), Weather without `3.0` and `po`, Blur Overview without `po` and its `LICENSE` (in the package's copyright file now); two old backup files next to Mint's applets gone. Two files of Cinnamenu look for their texts in `/usr/share/locale`, and Blur Overview's `icon.png` carries the time of the build, with the same picture.

## Decisions taken in this plan

- **The patches stay patches; none becomes an applet of CaramOS's own in 1.7.0** (design 9). An own applet has another uuid: every account's panel and applet settings would have to move, and Looks makes its copies from Mint's applets. `panel.js`, `inputMethod.js` and `cs_backgrounds.py` are not applets at all.
- **No user step for the Start menu of machines from ISOs up to 1.3.3** (Task 5). Those get a newer Cinnamenu with the package, and Cinnamon rebuilds the settings once. A step could rewrite each account's file before Cinnamon starts and keep even the values at a limit; it would be code for a handful of values on the oldest machines, in the one place where a mistake reaches every account.
- **No daily check of the reference copy of `settings-schema.json`** (Task 3): only the ISO's version ever needs it.
- **The daily check covers Mint's packages only.** The three plugin files of Xfce belong to Ubuntu's noble and CaramOS; their patches replace one line each, and a miss costs memory, not a feature.
- **Series folders:** when CaramOS moves to a new Cinnamon, `patches/<name>/<new series>/` is added; the old folder stays for machines that have not updated.

## What this plan leaves to others

- **2b:** the interfaces of the table above; the rows of `data/known-checksums.tsv` for Tasks 3, 6 and 7; `default_keys` of its Task 11 reading `01-caramos-shortcuts` (every keyfile our packages ship under `/etc/dconf/db/local.d/`, not the pattern `50-caramos-*`); in its Tasks 7 and 8, the rows of listed pictures and of links, as B-LEFT says; in its Task 9, "new forms that 2d's patches need" go into the same PR as the table, because `test_every_known_form_has_a_diff` is red without them.
- **2c:** the schema tool and the common keys, the wrappers, the hidden menu entries in three folders, the three Nemo actions with their catalogs, the wallpapers and the theme with both `.caramos-running-dot` and the panel islands, `ModemManager` off on Xfce. In its text: the folder of `20-spices` (`debian/caramos-settings-cinnamon`), the keyfile's name, `payload/caramos-settings-cinnamon/…/originals/` as Task 3's, and its lists in Task 12 instead of in its own tasks.
- **2e:** deleting the overlay and hook 0170, pointing caramos-ota's and `build.sh`'s checks of `/etc/xdg/caramos-xfce` and `01-caramos-task17-panel` (`build.sh:112`, `scripts/customize.sh`) at the new paths, installing the locally built `xfce4-caramos-plugin`, the VM parts of TC-DEF-01/02/05/06 and TC-CIN-02..05.
- **4b:** the table above.

## Cần anh quyết

Cả bốn mục đã làm theo phương án tôi khuyên, để không ai phải chờ. Anh chọn khác thì sửa theo cột cuối.

| Việc | Các cách | Đã chọn, vì sao | Nếu anh chọn khác |
|---|---|---|---|
| **1. Tiện ích "Hình nền động" của Cinnamon** (cài sẵn, chưa bật). Nặng 66 MB lúc tải, 12 bộ ảnh không ghi nguồn hay giấy phép. | **A.** Bỏ khỏi ISO mới, giữ Thời tiết và Blur Overview. **B.** Bỏ cả ba. **C.** Giữ cả ba, tách Hình nền động ra gói riêng. | **A.** Nằm trong gói thì mỗi bản CaramOS mới, máy nào cũng tải lại 66 MB. CaramOS đã có ảnh nền đổi theo ngày. Máy đang có thì vẫn giữ, ai cần thì cài lại từ Cài đặt hệ thống. | **B:** bớt hai dòng ở việc 5. **C:** thêm một gói và phải hỏi rõ giấy phép ảnh. |
| **2. Phòng máy Xfce đã sửa tay file mặc định** trong `/etc/xdg/caramos-xfce`. | **A.** Bản đã sửa vẫn có tác dụng. **B.** Dùng mặc định của gói, chỉ ghi vào log. **C.** Như B, thêm thông báo trong Trung tâm cập nhật. | **A.** Người quản trị đã cố ý sửa thì không nên mất. Cả file đó được giữ nguyên, nên các giá trị khác trong cùng file cũng đứng yên ở bản cũ. Muốn không nhầm file của CaramOS thành file đã sửa, phải đọc sáu ISO Xfce cũ trước khi chuyển máy Xfce sang gói (việc 9 của kế hoạch 2b, đang chờ anh đồng ý). Thiết kế 4.1 và TC-DEF-06 đã sửa theo. | **B, C:** đổi hai dòng trong file `62caramos-xfce-defaults`; C thêm một thông báo ở caramos-ota. |
| **3. Cỡ icon khay của Cinnamon.** Máy mới cài từ ISO 1.5.4 vẽ 16 px, sau lần Cinnamon cập nhật đầu tiên thành 18 px. | **A.** 18 px. **B.** 16 px. | **A.** Giống máy đã cập nhật, và bớt một chỗ phải vá. Máy đang dùng mà Cinnamon chưa cập nhật lần nào cũng sẽ thấy icon khay to lên khi chuyển sang gói. | **B:** thêm giới hạn 16 px vào bản vá `tray-order`. |
| **4. Số cửa sổ và dấu báo thông báo trên icon ở taskbar Cinnamon.** Tài khoản tạo ngay sau khi cài 1.5.4 không có, sau khi Cinnamon cập nhật thì có. | **A.** Có. **B.** Không. | **A.** Theo Mint và giống máy đã cập nhật. Máy đang dùng mà Cinnamon chưa cập nhật lần nào thì mọi tài khoản sẽ có thêm hai thứ này khi chuyển sang gói; ai không thích thì tắt được trong cài đặt của danh sách cửa sổ. | **B:** thêm hai giá trị vào `settings-override.json` của danh sách cửa sổ. |
