# CaramOS 1.7 packages, phase 2c (branding, artwork, common settings): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each task in its own worktree.

**Tóm tắt cho anh.** Phần 2b làm bộ máy. Phần 2c bỏ vào đó những gì hai bản Cinnamon và Xfce dùng chung, gồm 14 việc, mỗi việc một PR vào `caramos-1.7-packages`:

- **Bộ icon, theme, font và con trỏ chuột** thành một gói riêng, `caramos-artwork`. Gói này có hơn 46.000 file nhỏ. Tách ra thì máy chỉ phải tải và ghi lại khi icon hay theme thật sự đổi, không phải mỗi bản CaramOS.
- **Tên hệ điều hành, menu khởi động, màn hình khởi động, màn đăng nhập, logo và hình nền** nằm trong `caramos-branding`. Các file của Mint mà trước đây mình sửa thẳng được trả về bản gốc, nên apt không hỏi nữa.
- **Cài đặt chung** nằm trong `caramos-settings-common`: bộ gõ Lotus, giao diện mặc định, zram, các dịch vụ tắt sẵn, menu, menu chuột phải của Tệp, chính sách Firefox.
- **Một bước kiểm chạy mỗi ngày:** Mint hay Ubuntu đổi file nào mà mình đang giữ bản gốc để trả lại thì bước này mở issue.

Làm được ngay, không phải chờ 2b: việc 2 và 13, cùng phần viết và thử tại máy của việc 4, 8 và 11. Năm việc 6, 7, 9, 10 và 12 phải chờ 2b sinh xong bảng checksum (việc 8 của 2b), rồi chạy cùng lúc được. Không việc nào tới máy người dùng, không việc nào cần VM hay cần anh làm gì. Những chỗ ISO mới sẽ khác ISO cũ nằm ở mục "Golden differences". Những gì tôi đã chọn thay anh nằm ở "Cần anh quyết". Trong đó chỉ có nguồn của sáu hình (năm hình nền và hình hoa sen của menu khởi động từ USB) là anh phải cho biết, trước ngày phát hành 1.7.0.

**Goal:** `caramos-branding`, the new `caramos-artwork` and `caramos-settings-common` carry everything both editions share today through the overlay, the hooks and the migrations, with the originals of Mint's files put back, and a test proves that no path was forgotten.

**Architecture:** Content sits in `payload/<binary>/` and in small declaration files, one set per area; 2b's build tool turns those into maintainer scripts. Where another package's file must differ, CaramOS uses a drop-in, Mint's own adjustments mechanism, or a `replace` diversion, never an edit in place. Icons, fonts, pointer and theme are a second source package, `packages/caramos-artwork`, vendored as tarballs made from pinned upstream commits.

**Tech Stack:** POSIX sh, debhelper-compat 13, Python 3.12 stdlib (`unittest`), `glib-compile-schemas`, `systemd-tmpfiles`, `deb-systemd-helper`, 2b's fake-root harness, piuparts, GitHub Actions, Docker (`ubuntu:24.04`) for the vendoring tool.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1 (rows `caramos-settings-common`, `caramos-branding`, `caramos-artwork`), 4.1.1, 4.1.2, 4.2, 4.5 (what the handover needs), 4.7, 6 phase 2 items 1, 7, 10, and 7; `docs/caramos-1.7-packages/qa.md` TC-PKG-03, 06, 07, 09, 11, 14, TC-MS-18, 20, 21, TC-DEF-01, 02, 07..10, TC-ID-01..04, 06, 08; `plan-phase-2.md` (outline 2c); `plan-phase-2b.md` ("Shared interfaces"); `plan-phase-2d.md` Task 12 (the lists of old files); `research/inventory.md`, `research/takeover-paths.txt`, `research/phase-2-notes.md` 1, 2, 5, 10, 12.

## Global Constraints

Copied from the spec and from the rules of the parallel wave (22/12/2026); binding.

- **Nothing reaches users' machines before 1.7.0** (design 6). 2c changes `caramos-desktop` and `caramos-artwork` (installed on no machine), build and QA tools, CI, two small files of caramos-ota that ship with 1.7.0, and the target `check-release` of its Makefile. No upload, no tag, no change on `main`, no VM. "No rebuilt third-party package is uploaded in phase 2."
- **"In-place edits outside dpkg's knowledge are not allowed any more"** (4.2, B). In order of preference: a drop-in or an earlier XDG folder; Mint's adjustments; an own applet; a diversion.
- **Other packages' files** (4.1.1): "The new ISO never edits them"; "The handover installs the drop-in first, then puts the original back"; "a file the user edited stays as it is, with a log line".
- **"Never `gsettings set` for a default"** (4.2, C). Keys with a schema go into `zz_caramos.gschema.override`. "A postinst never runs it [`dconf update`] inside a session."
- **Identity** (4.1.1): the diversions are `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net` and `/etc/linuxmint/info`; "caramos-ota's identity writer (H_seed) is the only code that writes the CaramOS content". "No identity path ever points at a missing file."
- **`caramos-settings-common` is configured before `caramos-branding`** (4.1, 22/12): the seed of 4.1.2 does nothing once `/etc/caramos-release` exists, and branding's postinst writes that file.
- **No package ships a file in `/usr/local`** (Debian policy; lintian errors `file-in-usr-local`, `dir-in-usr-local`). Programs that are not commands go to `/usr/libexec/caramos/`.
- **caramos-ota** never depends on `caramos-desktop`, and "no file path may be shipped by both" (4.1.2, 4.1.4). Not in a package at all: `/etc/caramos-app-center/first-run`, which would open the App Center's picker on every handed-over machine.
- **Maintainer scripts** take every path through `$DPKG_ROOT` and never contain `apt`, `apt-get`, `apt-mark` (TC-MS-14). No path, package name or new code names the Ubuntu release (TC-PKG-12).
- **Builds** like Launchpad: no network, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8` (qa 2.6). Vendored files have their licence in `debian/copyright` (TC-PKG-07).
- **Downloaded and extracted data is untrusted:** a new empty folder per source, never an interpreter started inside it, `python3 -I` to read it. Nothing secret in commits. Nobody contacts an upstream author before the owner says so.
- **Decisions while working** (owner, 22/12): where one option is clearly better, take it, go on, and add it to "Cần anh quyết" as already applied. Never stop to ask.
- **Branches:** one worktree per task; every task is a branch from the latest `caramos-1.7-packages` and one PR into it, never stacked on an unmerged branch. The controller pushes, opens and merges, when every check is green. PR bodies start with a Vietnamese summary. **Commits:** prefix `[build]`, `[config]`, `[assets]` or `[docs]`; each ends with `Co-Authored-By: Claude Code <noreply@anthropic.com>`; no session links.
- **Files of other tasks, of 2b, 2d and 4a are read-only.** A change needed there goes to their owner through the controller.
- **Disk:** at most 10 GB of temporary data per task, deleted at the end.
- **Test commands:** `make -C packages/caramos-desktop test` (builds, then all of `tests/`); one file as `plan-phase-2b.md` gives it; `make -C packages/caramos-artwork test`; QA tools: `PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages python3 -B -m unittest discover -s tools/qa/tests -t tools/qa -v`; caramos-ota: `cd packages/caramos-ota && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests`. Never `make -C packages/caramos-ota test` (it starts a VM).

## Review Focus

1. **Which package dpkg configures first.** Branding before common leaves a new system without a migration ledger, for good (reproduced with the real helper). Both names on the command line, in both orders, must end with a seeded ledger (Task 5 `test_configure_order_seeds_the_ledger`).
2. **A 1.x machine where the person changed something CaramOS had set:** boot parameters typed into `/etc/default/grub` on a dual-boot laptop, zram switched off, a printer service switched on again, an own `gtk.css` for the login screen. All of it must survive the first install of the packages **and still have its effect**: a file that stays but no longer counts is a fault that no checksum shows (Task 6 `test_only_our_grub_line_changes`, Task 10 `test_own_zram_settings_win` and `test_1x_units_are_not_touched`, Task 9 `test_unit_switched_off_on_1x_stays_off`, Task 7 `test_own_css_stays`).
3. **A company machine whose Firefox policies come from CaramOS Doanh nghiệp.** No dpkg question, and its bookmarks and home page stay when the package is installed, updated and removed (Task 11 `test_company_policies_survive`).
4. **Everything removed again, and installed again after that.** Mint's logo, its services, its boot menu, its login screen and its uninstall program must be back, and the machine still knows its own name (Tasks 4, 5, 6, 7, 9, 10, 11, 12: one `test_removed…` each; `desktop-piuparts`). dpkg gives `configure` the old version number after a removal, so nothing here asks "is this the first install?" through `$2`; a state file under `/var/lib/caramos/` that the removal takes away decides (Task 6 `test_boot_commands`, Task 10 `test_removed_then_installed_again`, Task 11 the same).
5. **An icon theme update between two starts.** It brings Mint's logo back into the menus until the next boot unless our trigger runs (Task 4 `post_install_caramos_logo`, in piuparts with Mint's real tool).

## Facts checked on 22/12/2026

Read in Mint 22.3's two ISOs and the two CaramOS 1.5.4 ISOs, or run in a container or in the fake root, for this plan or its survey. The four ISOs are in the main checkout's root, read-only. Single files come out without root: `unsquashfs -no-xattrs -o $((L*2048)) -d OUT <iso> <path>...`, with `L` = 8486 for Mint's and 8210 for CaramOS's (`xorriso -indev <iso> -find /casper/filesystem.squashfs -exec report_lba` prints it). Where a task says "the 1.5.4 ISO's", it means that file.

| Fact | Used by |
|---|---|
| lintian 2.117 reports **errors** for every file and folder under `/etc/skel` (`package-contains-file-in-etc-skel`) and for the Lotus source (`package-installs-apt-sources`). Both are wanted (design 4.1), so they get overrides with a reason; with the overrides of Tasks 9 and 12 a trial `caramos-settings-common` had no other error or warning | 9, 12 |
| debhelper 13.14's snippets for a unit name `/run/systemd/system` without `$DPKG_ROOT` and call `systemctl` on the machine that runs the tests. `deb-systemd-helper` follows `$DPKG_ROOT`: `enable`, `disable`, `purge` give the right links in the traced fake root | 1, 9, 10 |
| `deb-systemd-helper disable` switches off another package's unit, and it stays off when that package is installed again; a later `systemctl enable` by a person stays too. `purge` then `enable` gives back exactly the first links; `enable` alone does not | 10 |
| A drop-in in `/usr/lib/systemd/zram-generator.conf.d/` beats `/etc/systemd/zram-generator.conf`, the owner's and a person's alike (the generator run on a small root): with a file that switches zram off there is swap again, and `swap-priority = 5` becomes 100. A link of the same name to `/dev/null` in `/etc/systemd/zram-generator.conf.d/` takes it out: no swap, and 512 MB with priority 5. Among drop-ins the last name wins, whatever the folder: a person's `10-local.conf` in `/etc` loses to our file when that is called `50-caramos.conf` (half the RAM) and wins over `00-caramos.conf` (its own 512 MB) | 10 |
| `/etc/dconf/profile/user` with `system-db:local` and no `/etc/dconf/db/local.d`: `dconf update` makes no database, and every program that reads a setting prints `dconf-WARNING … unable to open file '/etc/dconf/db/local'` and looks for the file again at each read. With an empty folder `local.d`, `dconf update` writes a valid database of 61 bytes and the warning is gone | 8 |
| `deb-systemd-helper update-state` for a unit without a state file writes the state and makes no link; `was-enabled` then says no. Without any state it says yes | 9 |
| `dpkg --compare-versions "" lt-nl X` is false: `-nl` counts an empty version as the newest | 6, 11 |
| Debian's `00_header` takes `GRUB_THEME` only when the file exists, so `update-grub` after a removal writes a menu without a theme, although the conffile that names it stays until the purge (read) | 6 |
| Inside a maintainer script `update-initramfs -u` only sets a dpkg trigger and returns 0. The work comes later, in `initramfs-tools`' own postinst. With a full `/boot` that package ends half-configured and dpkg exits 1, although ours is configured (run with noble's `initramfs-tools`). Called as `DPKG_MAINTSCRIPT_PACKAGE='' update-initramfs -u`, as that postinst does itself, it works at once and its result comes back. When it fails, the old initrd stays as it was, byte for byte (run) | 6 |
| `plymouth-theme-spinner` is on both Mint 22.3 ISOs and both 1.5.4 ISOs, so depending on it brings no other package that builds an initrd | 6 |
| `systemd-tmpfiles --root` makes the greeter's link in a fake root; the owner is right when `etc/passwd` there has `lightdm` | 7 |
| slick-greeter reads no drop-in folder. lightdm-gtk-greeter, which reads `lightdm-gtk-greeter.conf.d/`, is on neither edition, nor on Mint's ISOs. One of the three css rules does nothing from a theme: slick-greeter sets that colour at a higher priority | 7 |
| CaramOS changed exactly one line of `/etc/default/grub`; the installer changes others (`GRUB_TIMEOUT=10` on dual-boot machines, typed boot parameters) | 6 |
| The common schema fragment of Task 8, compiled over each edition's schemas with caramos-ota's overrides, changes exactly 25 keys on Cinnamon and 19 on Mint's Xfce image (20 once Nemo is there), and none of the other 2,941 and 2,098 | 8 |
| `mint-adjust.py` runs at every boot and on mintsystem's triggers. For one literal destination text the last file in name order gives the source; among different texts that match the same file, the first one wins. So `20-caramos.overwrite` must repeat Mint's destinations character by character | 4 |
| `/usr/share/icons/Tela-circle-light/symbolic` is a link to `../Tela-circle/symbolic`, so the three "light" Lotus icons sit in `Tela-circle` | 2 |
| A trial `caramos-artwork`: 46,456 files and links, a 6.0 MB `.deb`, 5 minutes to build and more than 10 for lintian on a busy machine, no error and no warning. dpkg needs 39 to 45 seconds to unpack it on a busy machine with an NVMe disk, no less with `--force-unsafe-io`. `dh_strip_nondeterminism` rewrote PNG files of the theme; every other byte equalled the ISO's | 2 |
| The menu picture of installed systems (`/boot/grub/themes/caramos/background.png`) is CaramOS's logo on grey. Only the USB menu's (`assets/grub/background.png`, in no package) is made from the StockCake lotus | 4, 6 |
| `caramos-desktop-shortcut` of caramos-ota runs `action.py` of the Nemo action, so its Python files must be shipped; the message it shows is looked up in `~/.local/share/locale` only | 12 |

## Interfaces this plan builds on

Each is used only through its key, so a changed name is corrected here and in the tasks of the last column. "2b S1" is section S1 of `plan-phase-2b.md` at `f161ef02`, merged; "2d" is `plan-phase-2d.md` at `ed423506`, merged (both 22/12/2026).

| Key | What | From | Used in |
|---|---|---|---|
| **B-FILE** | `payload/<binary>/<target path>` is installed as it is, with its mode; nothing else to write | 2b S1, Task 1 | 4–13 |
| **B-AREA** | an area's files are `debian/<binary>.d/<NN>-<area>.<kind>`: `depends`, `recommends`, `triggers`, `lintian-overrides`, `originals`, `line-back`, `replace`, and the script fragments `preinst`, `postinst`, `prerm`, `postrm` (`$1`, `$2` as dpkg gives them, each fragment in a subshell, in name order) | 2b S1, S2 | 1, 3–12 |
| **B-ADOPT** | every regular file shipped under `/etc` is taken over: a content CaramOS once wrote is replaced, any other stays with `adopt: kept user file <path>` | 2b S1, Task 2 | 6, 8, 9, 12 |
| **B-ORIG** | a line `<target path> <owner>` in `.originals`; reference copies at `/usr/share/caramos/originals/<Mint release>/<target path>` | 2b S1, Task 3 | 6, 7, 10, 13 |
| **B-LINE** | a line `<target path>TAB<line now>TAB<line to write>` in `.line-back`: on the first install, when the file has exactly one such line | 2b S1, Task 3 | 6 |
| **B-REPL** | a line `<target path> <owner> <own file> [local:.distrib]` in `.replace`: at `configure` the original moves to `<target path>.distrib` with its owner's content, and the target becomes a relative link to the own file, whose path never changes in a later version; without the own file nothing changes; undone on removal; the target reads as a file with content at every moment; `local:` takes over a migration's own diversion | 2b S1, S5, Task 5 | 5, 12 |
| **B-FUNC** | `caramos_log`, `caramos_real`, `caramos_copy`, `caramos_settle TEMPORARY FINAL` (sync, rename, sync the folder: every file a fragment writes gets its name this way), `caramos_recorded_md5 OWNER PATH`, `caramos_put_back PATH OWNER SUFFIX SHA256...`, called from a fragment | 2b S5 | 4–7, 9, 10 |
| **B-FAKE** | `fakepkg.make_deb`, `failpoints`; `FakeRoot.mint/write/read/install/purge/diversions/leftovers`, `fail_at`, `kill_at`; `UNATTENDED` | 2b Task 1 | 1, 4–12 |
| **B-COPY** | DEP-5 stanzas in `debian/copyright.d/<NN>-<area>` | 2b S1 | 4, 9, 12, 13 |
| **B-TABLE** | the filled `data/known-checksums.tsv`. Until 2b's Task 8 it has only its header, and then `originals` puts nothing back, no old content is taken over, and `test_every_taken_over_file_has_history` fails for each `/etc` file of `takeover-paths.txt` that a package ships | 2b S3, Task 8 | 6–10, 12 |
| **D-LEFT** | the lists of old files the handover may delete, `data/leftovers/*.txt`, all ten in one task, with the generated table in the same PR. No task here writes one | 2d Task 12 | 14 |
| **B-SEED** | `10-seed.postinst` of `caramos-settings-common` runs before that package's other fragments and accepts `triggered` | 2b Task 1 | 10 |
| **B-LINT** | `dpkg_root_lint.find_unrooted_paths` on every built script | 2b Task 1 | 1 |
| **OTA-ID** | `caramos-package-helper identity --root DIR`; `identity.identity_mode` says `diverted` once `caramos-branding` diverts `/usr/lib/os-release` | 2a Tasks 3, 4 | 5 |

**What 2d and 2e may rely on, fixed here:**
- the wrappers `/usr/libexec/caramos/caramos-blueman-applet` and `/usr/libexec/caramos/caramos-evolution-alarm-notify`;
- schema fragments in the folder `gschema/`: `20-common.override` (this plan), `50-cinnamon.override` and `60-xfce.override` (2d's Tasks 6 and 7), joined into `/usr/share/glib-2.0/schemas/zz_caramos.gschema.override` of `caramos-settings-common`; the expected values in one table per fragment, `tests/data/effective-defaults/{20-common,50-cinnamon,60-xfce}.tsv`, so 2d's two tasks edit no common file;
- build steps: executable files `debian/build.d/<NN>-<name>`, run in name order from `execute_before_dh_install`, in the package folder. **That target has one owner, Task 1:** make keeps only the last of two recipes for one target and merely warns, so no other task writes it. A step writes straight into the tree of the package it is for, `debian/<binary>/`: nothing copies any other folder into a package. 2d's Task 5 adds `20-spices` (`python3 -I tools/spices.py build debian/caramos-settings-cinnamon`). `Build-Depends` has `gettext, patch` from Task 1 on;
- the hidden menu entries in `/usr/share/{cinnamon,cinnamon2d,xfce4}/applications/`;
- wallpapers `/usr/share/backgrounds/caramos/0[1-5]-*-2k.jpg`, with links of the same names in `/usr/share/backgrounds/CaramOS/`; the theme `Cinnamon-Delight` with `.caramos-running-dot` and the import of `panel-islands.css`; the icons `caramos`, `caramos-logo`, `caramos-logo-symbolic`;
- in `caramos-settings-common`, the area names `15-*` and `60-*` upwards are free for 2d's `mintreport` patches; the trigger and `Depends: patch` come from 2b's tool.

**dconf.** 2c has no dconf key: every common key has a schema. The one keyfile is 2d's `01-caramos-shortcuts`, in the Cinnamon package. 2c ships what makes dconf read the folder, on both editions, because a lab may have keyfiles of its own there: the profile `/etc/dconf/profile/user`, and the folder `/etc/dconf/db/local.d` itself, empty. Without the folder the Xfce edition would have a profile that names a database nobody makes (Task 8).

## Parallel streams

| Stream | Task | Size | Owns (no other task edits these) | Waits for |
|---|---|---|---|---|
| **K, order** | **1** Order, apps, build steps | S | `debian/control`, `debian/rules`, `debian/build.d/README`, `debian/caramos-desktop-{cinnamon,xfce}.d/10-*`, `tests/test_order_and_apps.py`, `tests/test_package_rules.py` (PKG-07's list of build scripts) | 2b Task 1 (it edits the same files) |
| **A, artwork** | **2** The package | L | `packages/caramos-artwork/**`, `.github/workflows/artwork.yml` | nothing |
| | **3** Wired in | S | `debian/caramos-branding.d/50-artwork.depends`, `.github/workflows/desktop-piuparts.yml`, `packages/caramos-ota/usr/share/icons/Bibata-Modern-Classic-CaramOS/{index.theme,README.md}`, `packages/caramos-ota/tests/test_smooth_busy_cursor.py` | Tasks 1, 2 |
| **B, branding** | **4** Logos and wallpapers | M | `payload/caramos-branding/usr/share/{icons,pixmaps,backgrounds,linuxmint}/`, `debian/caramos-branding.d/40-pictures.*`, `debian/copyright.d/40-pictures`, `assets/grub/copyright`, `tools/unconfirmed_copyright.py`, `Makefile`, `packages/caramos-ota/Makefile` (`check-release`), `.github/workflows/build.yml` (one step), two scripts in `tools/build/piuparts-scripts/`, `tests/{test_pictures,test_release_pictures}.py`, `tests/data/15-mint-logos.overwrite` | its PR: 2b Tasks 1, 3; Task 13 |
| | **5** Name of the system | M | `debian/caramos-branding.d/10-identity.*`, `tests/test_identity.py` | 2b Tasks 3, 5; Tasks 1, 13 |
| | **6** Boot menu and boot screen | M | `payload/caramos-branding/{boot,etc/default,usr/share/plymouth}/`, `debian/caramos-branding.d/20-boot.*`, `tests/test_boot.py`, `tools/build/piuparts-scripts/{post_setup,post_install,post_remove,post_purge}_caramos_boot` | 2b Tasks 2, 3, 8; Task 13 |
| | **7** Login screen | S | `payload/caramos-branding/usr/{share/caramos/greeter,lib/tmpfiles.d}/`, `debian/caramos-branding.d/30-greeter.*`, `tests/test_greeter.py` | 2b Tasks 3, 8; Task 13 |
| **S, common settings** | **8** Defaults | M | `gschema/20-common.override`, `tools/join_schemas.py`, `debian/build.d/30-defaults`, `payload/caramos-settings-common/etc/dconf/`, `debian/caramos-settings-common.d/30-defaults.*`, `tests/test_defaults.py`, `tests/data/schemas-22.3.tar.xz`, `tests/data/effective-defaults/20-common.tsv` | its PR: 2b Tasks 2, 8; Task 1 |
| | **9** Input method | M | `payload/caramos-settings-common/{etc/apt,etc/profile.d,etc/xdg}/`, the Fcitx files of `etc/skel`, the Lotus unit and its two programs, `debian/caramos-settings-common.d/35-input-method.*`, `debian/copyright.d/35-input-method`, `tests/test_input_method.py`, `tools/build/piuparts-base.sh` | 2b Tasks 2, 4, 8; Tasks 1, 3 |
| | **10** Memory and services | M | `payload/caramos-settings-common/usr/lib/systemd/{zram-generator.conf.d,system/earlyoom.service.d}/`, `debian/caramos-settings-common.d/40-system.*`, `tests/test_system.py`, `.github/workflows/pr-checks.yml` (one package name) | 2b Tasks 3, 8; Task 13 |
| | **11** Firefox | S | `payload/caramos-settings-common/usr/{share/caramos/firefox/,libexec/caramos/firefox-policies}`, `debian/caramos-settings-common.d/45-firefox.*`, `tests/test_firefox.py` | its PR: 2b Task 1 |
| | **12** Menu, Files and new homes | M | the rest of `payload/caramos-settings-common/`, `po/create-desktop-shortcut@anaximeno/`, `debian/build.d/50-menu`, `debian/caramos-settings-common.d/50-menu.*`, `debian/copyright.d/50-menu`, `tests/test_menu.py`, `.github/workflows/pr-checks.yml` (one line), caramos-ota's `caramos-desktop-shortcut` and its test | 2b Tasks 2, 5, 8; Task 1 |
| **C, daily check** | **13** Reference copies | M | `payload/*/usr/share/caramos/originals/`, `debian/copyright.d/20-originals`, `tools/qa/original_copies_check.py` and its test, `tools/qa/README.md` (one section), `.github/workflows/original-copies.yml` | nothing |
| **F, finish** | **14** Nothing forgotten | M | `tests/{test_coverage_2c.py,data/coverage-2c.tsv,data/forms-2c.tsv}`, `tests/coverage_tables.py`, `docs/caramos-1.7-packages/{README.md,plan-phase-2.md,qa-runs/phase-2.md,golden-allow-2c.txt,golden-allow-2c-cinnamon.txt,golden-allow-2c-xfce.txt,research/file-owners.md}`, `docs/release-process.md`, `README.md` | Tasks 1–13; 2d Task 12 |

Paths without a leading folder are under `packages/caramos-desktop/`; `assets/`, `docs/`, `packages/`, `tools/build/`, `tools/qa/` and `.github/` are the repository's. No task here writes `data/leftovers/`: 2d's Task 12 holds the six lists of 2c with its own (D-LEFT).

- **Start now:** 2 and 13, whole. 4, 8 and 11 as files, tools and tests on one's own machine; their PRs follow when the tasks of the last column are merged.
- **When 2b's Task 1 is merged:** 1, and the PR of 11. After 1: 3 (it also needs 2). When 2b's Task 3 is merged too: the PR of 4.
- **When 2b's Tasks 3 and 5 and our 1 and 13 are merged:** 5, the only one of the second wave that needs no table: the old texts of the identity files are read from dpkg's record, not from ours.
- **When 2b's Task 8 is merged** (B-TABLE), with the others of the last column: 6, 7, 9, 10 and 12, five at once, and the PR of 8. Before that their PRs would be red. They can be written earlier. Areas share no file, so none of them waits for another; only 9 and 3 both touch the piuparts base, hence their order, and 10 and 12 change one line each, far apart, in `pr-checks.yml`.
- **Last:** 14, after 2d's Task 12, before 2d's Task 10.
- **2d waits for** Task 1 (its Task 5's build step) and Task 8 (its Tasks 6 and 7). The wrappers' paths are fixed above, so it does not wait for Task 12.

---

### Task 1: Order, apps and build steps (stream K, S; TC-PKG-06)

Everything several areas would otherwise edit in turn, in one small PR.

**Files:**
- Modify: `debian/control`, `debian/rules`, `tests/test_package_rules.py`
- Create: `debian/build.d/README`, `debian/caramos-desktop-{cinnamon,xfce}.d/{10-apps.recommends,10-input-method.depends}`, `tests/test_order_and_apps.py`

**Contents:**
- `debian/control`: `caramos-branding` gets `caramos-settings-common (= ${binary:Version})` in `Depends` (common never depends on branding). `Build-Depends` gains `gettext, patch` (Task 12's catalogs, 2d's vendored applets). Description of `caramos-branding`: "The CaramOS identity: name, logos, wallpapers, boot menu, boot splash and the look of the login screen."
- `debian/rules`:
```make
# An area that has to make files does it in an executable debian/build.d/<NN>-<name>, run here in the package folder.
# The only recipe for this target: with a second one, make would run that one instead and only print a warning.
execute_before_dh_install:
	set -e; for step in debian/build.d/[0-9][0-9]-*; do [ ! -x "$$step" ] || "$$step"; done

# No snippets: dh_installsystemd's look at the running machine's /run and call its systemctl, also in a fake root.
# The unit of caramos-settings-common is enabled by its own fragment (35-input-method) and starts at the next boot.
override_dh_installsystemd:
```
- `10-input-method.depends`, both editions: `fcitx5-frontend-gtk2`, `fcitx5-frontend-gtk3`, `fcitx5-frontend-gtk4`, `fcitx5-frontend-qt5`, `fcitx5-frontend-qt6`, `fcitx5-config-qt`, `im-config` (hook 0150's list; it names them one by one because `fcitx5-frontend-all` would bring the Chinese dictionaries).
- `10-apps.recommends`, both: `flameshot`, `copyq`, `ddcutil`, `fonts-crosextra-carlito`, `pst-utils` (`config/packages.txt`), `hw-probe` (20261012120000), `xclip` (20261117100100), `fastfetch` (20261124130000, on the CaramOS PPA only). Xfce also: `nemo`, `nemo-fileroller`, `cinnamon-l10n`, `xcape` (`config/packages-xfce.txt`).

- [ ] **Step 1: Write the failing tests** (`test_order_and_apps.py`, on the built debs):
  - `test_common_is_configured_first`: `--unpack` of the two, then `--configure caramos-branding caramos-settings-common` → in `var/log/dpkg.log` the line `configure caramos-settings-common` comes before `configure caramos-branding`; the same with both names swapped.
  - `test_common_does_not_depend_on_branding`: neither `Depends` nor `Recommends` of `caramos-settings-common` names `caramos-branding` or a meta.
  - `test_branding_depends_on_what_it_uses`: the built package depends on `caramos-settings-common` at its own version, `caramos-ota (>= 1.7.0~)` and `caramos-artwork (>= 0.1)`.
  - `test_apps_are_recommended`: every package of `config/packages.txt` is in the `Recommends` of both metas, every one of `config/packages-xfce.txt` in Xfce's only; none in a `Depends` (`FloorTests` keeps that half).
  - `test_frontends_are_required`: the seven names above in both metas' `Depends`.
  - `test_no_systemctl_in_scripts`: no built script contains `systemctl` or `/run/systemd` (B-LINT finds the second one too).
  - `test_one_recipe_per_target`: no target stands twice in `debian/rules`, and `make -n -f debian/rules execute_before_dh_install` prints no `overriding recipe`.
  - `test_package_rules.py`: PKG-07 also scans every file of `debian/build.d/`; `test_pkg07_catches_curl_in_a_build_step`.
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` and `lp-build` → pass, lintian clean; in the PR `desktop-piuparts` still resolves both metas without a loop.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: common before branding, the apps as Recommends, a place for build steps (TC-PKG-06)`.

### Task 2: caramos-artwork: icons, fonts, pointer and theme as their own package (stream A, L; can start now)

**Files:** everything under `packages/caramos-artwork/`:
- `debian/{control,changelog,copyright,rules,source/format,content-history}`, `Makefile`, `README.md`, `.gitignore`
- `vendor/{tela-circle,bibata,be-vietnam-pro,cinnamon-delight}.tar.xz` (trees with their final paths, `usr/share/…`, as upstream made them), `vendor/SOURCES.tsv`; `files/usr/share/…`, CaramOS's own changes on top: the six Lotus links, the pointer's two theme files, the theme's two css files
- `tools/{vendor.py,tree_sum.py}`, `tests/test_artwork.py`, `tests/test_vendor.py`
- Create: `.github/workflows/artwork.yml`

**The package.** Source and binary `caramos-artwork`, `Architecture: all`, `3.0 (native)`, no maintainer script of its own (debhelper's icon cache snippet is enough), no edition guard: it is pictures only and changes nothing by being there. **Its version is its content:** `0.1` first, the next number whenever a shipped byte changes, never the CaramOS number and never `~test`, so a CaramOS release does not rewrite 46,000 files. `debian/content-history` has one line per version, `<version> <sum>`, the sum of everything the package ships, the six Lotus links included (`tree_sum.py --all`, below).

| Asset | Upstream | Licence, for `debian/copyright` | Shipped as | `tree_sum` |
|---|---|---|---|---|
| Tela circle icons | `vinceliuice/Tela-circle-icon-theme@ee3cf47bcb05c3d99a0860b54254d2ff3d1d2c69`, `./install.sh standard` | GPL-3; see below | `/usr/share/icons/Tela-circle` (27,424 entries) | `543f0ebc23d25628c4593c9c8d7fe975ad11d84fdfa8b06e4445c35c0d53c952` |
| | | | `…/Tela-circle-light` (7,217) | `b50ca9e6a3474dd1a7ebb3ff00576fe4aaedc8cd0ce83e874e627a3126cd711c` |
| | | | `…/Tela-circle-dark` (11,211) | `aff442088f1f881fb7e369ed0871382d82c34e90a5df714928d8490de9545fe7` |
| Bibata Modern Classic 2.0.6 | `ful1e5/Bibata_Cursor` release `v2.0.6`, `Bibata-Modern-Classic.tar.xz`, sha256 `4cfe5256…` | GPL-3, Kaiz Khatri | `/usr/share/icons/Bibata-Modern-Classic-CaramOS-base/cursors` (145) | `f96edeb291c711e08d9ffa79263eb6cf9f01dbed6a71167c210f9cc4f11d27aa` |
| Be Vietnam Pro | `bettergui/BeVietnamPro@804e62d81abbbcdcce5686069c69b41b8c245192`, all `*.ttf` | OFL-1.1 (`OFL.txt`, `AUTHOR.txt` there) | `/usr/share/fonts/truetype/be-vietnam-pro` (20) | `d75a62233fb87a8621f50f0a8f417348444600473dd24b23f6ad4f02c89954a7` |
| Cinnamon Delight | `DrMcC0y/Cinnamon-Delight@85f5d21e53662213f2dc83d1a86672883ae50aa5` + CaramOS's blocks in two css files | GPL-3 (its `README.md`) | `/usr/share/themes/Cinnamon-Delight` (431) | `d5c9901665611bdfb412e05a4aafcffd6888e02496c00cbd8bd274009dc93e83` |

The sums were taken from the 1.5.4 ISOs, so equal sums mean "what machines have today". `tree_sum.py ROOT FOLDER`: one line per file (`f <sha256> <path>`) and per link (`l <target, resolved in text to an absolute path> <path>`) below FOLDER, paths relative to ROOT, sorted by the bytes of the path, joined by newlines with one at the end; the sha256 of that. Links are compared resolved because debhelper rewrites them. Two things are left out: `icon-theme.cache` (made on the machine), and, only for the comparison with the ISOs in this table, `fcitx-lotus*` in the Tela folders. `--all` keeps the second in, so a changed Lotus link asks for a new version like any other change.

- **Lotus tray icons** (20261124170000), six links `symbolic/status/fcitx-lotus-*`, checked on their own: in `Tela-circle/symbolic/status/`: `fcitx-lotus-default.svg`, `fcitx-lotus-off-default.svg`, `fcitx-lotus-emoji-default.svg` → `/usr/share/icons/hicolor/scalable/status/<same name>-black.svg` (without the first `.svg`); in `Tela-circle-dark/symbolic/status/`: the three `…-default-black.svg` → `/usr/share/icons/hicolor/scalable/status/…-default.svg`. The targets come with `fcitx5-lotus`.
- **Pointer:** `mint-cursor-themes` owns `Bibata-Modern-Classic` with another drawing, so ours has its own name. `index.theme`: `[Icon Theme]`, `Name=Bibata-Modern-Classic-CaramOS-base`, `Comment=Bibata Modern Classic 2.0.6, the drawings behind CaramOS's pointer`, `Inherits=hicolor`; `cursor.theme`: `[Icon Theme]`, `Name=…-base`, `Inherits=Bibata-Modern-Classic-CaramOS-base`.
- **Theme, one copy for both editions:** `gtk-3.0/gtk.css` is the 1.5.4 **Xfce** ISO's (`2ad3ad31c6091914…`: Cinnamon's plus the import of `panel-islands.css`, whose rules name only the Xfce panel's widgets); `cinnamon/cinnamon.css` is the 1.5.4 **Cinnamon** ISO's (`1d07381c9eb9bc69…`: with the dock block and `.caramos-running-dot`). Both marker comments stay (`CARAMOS_20260803120000_PANEL_DOCKS_START`, and the round-menus import): pending migrations look for them and then change nothing. Not shipped: `.git`, `.gitignore`, `README.md`, `cinnamon.css.caramos-dock-shell-backup`.
- **Not shipped at all** (owner's choice applied): `Cinnamon-Delight-Icons`, `CaramOS-Light`, the 16 CaramOS logos of the old overlay's `Tela-circle` folder.
- **Tela's licence** in `debian/copyright`: `License: GPL-3`, with a comment that says it plainly: the repository carried the GPL-3 text (`COPYING`, later `COPYING.md`) until upstream deleted the file on 2023-07-30; the commit used here is later; `AUTHORS` names Tela (GPL-3), Numix Circle, Papirus and Paper as sources; nobody has asked the author yet.
- **`tools/vendor.py`**: `fetch DIR` (git by commit, the Bibata tarball by its sha256; network), `build DIR` (makes the four tarballs: Tela's `install.sh` runs in `docker run --network none ubuntu:24.04` with `gtk-update-icon-cache`, `DESKTOP_SESSION` unset, as a plain container, since it looks at both), `check DIR` (the tarballs with `files/` on top give the table's sums). Tar options: `--sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner`, `xz -9e`. Only this tool runs upstream code; the package build only unpacks.
- **`debian/rules`:** unpack the four tarballs into `debian/caramos-artwork/`, then `cp -a files/. debian/caramos-artwork/`; `override_dh_strip_nondeterminism:` empty, because it rewrites the theme's PNG files.
- **`Makefile`:** `lp-build` (as `caramos-desktop`'s, `LINTIAN=1`), `test`, `upload-test`: HEAD to `ppa:vietnamlinuxfamily/caram-os-test`, written out, never the main PPA. The upload to the main PPA comes with 1.7.0 (4a), before `caramos-desktop`.
- **`artwork.yml`:** pull requests into and pushes to `caramos-1.7-packages` that touch `packages/caramos-artwork/**` or the workflow; the Launchpad-like build, lintian, the tests. A workflow of its own: build and lintian take minutes that other pull requests must not pay.

- [ ] **Step 1: Write the failing tests.** `test_artwork.py`, on the built .deb unpacked with `dpkg-deb -x`: `test_trees_are_the_isos` (the six sums); `test_lotus_icons` (six links, resolved targets); `test_pointer_has_its_own_name` (no path below `usr/share/icons/Bibata-Modern-Classic/`, the two theme files); `test_theme_is_one_copy_for_both` (the two sha256, both markers, no `.git*`, `README.md`, `*backup*`); `test_dropped_sets_stay_out`; `test_no_cache_shipped`; `test_version_names_the_content` (the first version of `debian/changelog` has a line in `content-history` whose sum is the built tree's; no version twice; with one Lotus link changed the sum differs); `test_licences` (each tarball of `SOURCES.tsv` has a `Files:` stanza; Tela's comment holds `2023-07-30`). `test_vendor.py`: `test_tree_sum` on a small tree with a relative and an absolute link to the same target → equal sums; `test_same_input_same_tarball`; `test_wrong_download_refused`.
- [ ] **Step 2: Run and see them fail** (`make -C packages/caramos-artwork test`).
- [ ] **Step 3: Implement**, run `vendor.py fetch` and `build` once, commit the tarballs (about 5 MB).
- [ ] **Step 4: Run** `make -C packages/caramos-artwork test lp-build` → pass, no lintian error or warning; the PR says how long the build and lintian take, and how long `dpkg --unpack` takes at the speed of a hard disk (`docker run --device-write-iops <disk>:120 --device-read-iops <disk>:120`, the page cache dropped before): 4b needs that number, its unit at start-up waits 40 minutes for everything.
- [ ] **Step 5: Commit.** `[assets] caramos-artwork: Tela, Be Vietnam Pro, Bibata 2.0.6 and Cinnamon Delight, vendored from pinned commits (TC-PKG-07)`.

**For 1.x machines:** same paths, same bytes, so dpkg takes the files over and nothing changes on screen (where a folder already stands in the place of one of the package's links, dpkg keeps the folder and says nothing; the 1.x folders have the same links, so it does not happen here); only the pointer moves to its own folder. The old `Bibata-Modern-Classic` files stay until `mint-cursor-themes` updates.

### Task 3: The artwork package in the dependency chain (stream A, S)

**Files:** as in "Parallel streams".

- `50-artwork.depends`: `caramos-artwork (>= 0.1)`.
- `index.theme` of `Bibata-Modern-Classic-CaramOS`: `Inherits=Bibata-Modern-Classic-CaramOS-base,Bibata-Modern-Classic`. On a machine without the package Xcursor goes on to the second name, so 1.x machines keep what they have.
- `desktop-piuparts.yml`: build `caramos-artwork` (its .deb kept in `actions/cache` under `hashFiles('packages/caramos-artwork/**')`), add it to the local repository, add the folder to `paths:`; `--ignore=/etc/apt/sources.list.d/fcitx5-lotus.list` and `--ignore=/etc/apt/keyrings/fcitx5-lotus.gpg`, because the base has the two files before the test and a purge of `caramos-settings-common` takes them away (Task 9).

- [ ] **Step 1: Write the failing test:** `test_smooth_busy_cursor.py` expects the new `Inherits` line, first `…-base`, then Mint's.
- [ ] **Step 2: Run and see it fail** (caramos-ota's unit suite). **Step 3: Change** the files.
- [ ] **Step 4: Run** the suite → pass; in the PR, `desktop-piuparts` installs `caramos-artwork` from the local repository in both editions; write its new run time into `tools/build/README.md`'s table through the controller (2b owns that file).
- [ ] **Step 5: Commit.** `[build] caramos-branding depends on caramos-artwork; CaramOS's pointer takes its drawings from it`.

### Task 4: Logos and wallpapers (stream B, M; TC-DEF-08, TC-PKG-14; can start now)

**Files:** as in "Parallel streams".

**Contents (under `payload/caramos-branding/usr/share/`):**
- `icons/hicolor/<size>/{apps,places}/{caramos-logo,caramos-logo-symbolic,linuxmint-logo-ring-symbolic,start-here}.png` for 16, 22, 24, 32, 48, 64, 96, 128, 256 and 512, and the four `.svg` in `scalable/{apps,places}`, from `config/includes.chroot/`, with three exceptions: `512x512/apps/caramos-logo.png` is caramos-ota's; `scalable/apps/linuxmint-logo-ring-symbolic.svg` belongs to mint-artwork (below); no `mintubiquity.png` (2e). Below 512 the overlay's `caramos-logo*.png` are all the 512 px picture (`881260054c28…`): ship that size's `start-here.png` under both names instead, the same drawing at the right size (40 lintian warnings less).
- `pixmaps/{caramos,caramos-lockup,caramos-logo-full,caramos-logo-symbolic,linuxmint-logo-ring-symbolic,start-here}.png` from the overlay.
- `linuxmint/adjustments/20-caramos.overwrite`: the 17 lines of Mint's `15-mint-logos.overwrite` with the destinations unchanged and the sources replaced: `…/logos/<n>.png` → `/usr/share/icons/hicolor/<n>x<n>/apps/start-here.png`, `…/logos/scalable.svg` → `/usr/share/icons/hicolor/scalable/apps/start-here.svg`; then `/usr/share/icons/hicolor/scalable/apps/caramos-logo-symbolic.svg /usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg`. The sources are in `apps/`, which no line overwrites.
- `backgrounds/caramos/0[1-5]-*`: `01-paper-dawn-2k.jpg` `624ea954a428…`, `02-indigo-night-2k.jpg` `bd2fab5b8342…`, `03-sage-mist-2k.jpg` `4786c0e22c71…`, `04-terracotta-cutout-2k.jpg` `766acdca6df3…`, `05-glass-aurora-2k.jpg` `e7f0c75e9842…` (payload of 20260804223346), and `default.png` → `03-sage-mist-2k.jpg`. `backgrounds/CaramOS/<the same five names>` → `../caramos/<name>` (Xfce's Desktop settings show the pictures of that folder).
- `40-pictures.triggers`: `interest-noawait /usr/share/icons`. Fragment `postinst`: on `triggered`, when `$DPKG_ROOT` is empty and `/usr/lib/linuxmint/mintsystem/mint-adjust.py` is there, run it (`|| true`). mintsystem's own trigger already covers our file in `adjustments/`. Fragment `prerm`: on `remove`, `caramos_put_back` of the ring svg, owner `mint-artwork`, known content `223c465b0b9deff4604a57024d215ebdebc1174e3b04bd3418d4b38caf3b65dd` (Task 13 ships Mint's copy).
- **Whose pictures.** `debian/copyright.d/40-pictures`: logos and pixmaps are CaramOS's, GPL-3+. The five wallpapers: `License: unconfirmed`, and under it in the same stanza, indented, the licence text lintian asks for (without it: `missing-license-paragraph-in-dep5-copyright`): what git knows (first committed on 2026-08-06 by mrd9999 in `fd7139f7`, no source or licence written down, no metadata in the files). The USB menu's `assets/grub/background.png`, drawn from the StockCake lotus, is in no package, so it gets a DEP-5 file of its own, `assets/grub/copyright`, with the same licence word; the build copies its files by name, so this one does not reach the ISO.
- **The stop.** `tools/unconfirmed_copyright.py [FILE...]`; without arguments it reads, from the top of the repository, `packages/caramos-desktop/debian/copyright` and `copyright.d/*`, `assets/grub/copyright`, and `packages/caramos-artwork/debian/copyright` once Task 2 has brought it. One line per path, also when a `Files:` field names several: `<copyright file>: <path>: source not confirmed`. Exit 1 when there is a line (six today), 0 when there is none, 2 when a file is missing, cannot be read, or has a `Files:` stanza without `License:`. A release is public in two ways, the ISO and the PPA, and the tag that builds the ISO comes first, so it runs in four places:

| Where | When | What it stops |
|---|---|---|
| `check-release` of `packages/caramos-ota/Makefile`, its first command | step 3 of 1.7.x in `docs/release-process.md`, before the pull request; also `make release` and `make docker-release` | the release, on the desk of the person who makes it |
| `.github/workflows/build.yml`, a step before "Build CaramOS ISO", `if: startsWith(github.ref, 'refs/tags/v')` | step 8, the tag | the ISO, R2, SourceForge and the GitHub Release, for somebody who left step 3 out |
| `make source` of `caramos-desktop`, unless the version has `~test` | step 9 | the source package |
| the commands that upload `caramos-desktop` and `caramos-artwork` to the main PPA (4a writes them; "What this plan leaves to others") | step 9 | the upload |

  Test builds go on: `make test`, `lp-build`, `upload-test`, pull requests and the ISO of a branch do not run it. The branch's own `check-release` stops from this task on, which is right: nothing is released from it.
- `tools/build/piuparts-scripts/post_install_caramos_logo` (new): in the edition base, which has no Yaru (it is on the ISOs only through their own package list): a theme of the script's own gets Mint's `/usr/share/mint-artwork/logos/48.png` as `48x48/places/start-here.png`, then `dpkg-trigger --by-package=mint-artwork /usr/share/icons`, `dpkg --triggers-only -a` → it equals `/usr/share/icons/hicolor/48x48/apps/start-here.png`, and the theme is deleted. Where Yaru is installed its icon is checked too. `post_install_caramos_modified_files` leaves out exactly the ring svg, with the reason.

- [ ] **Step 1: Write the failing tests** (`test_pictures.py`): on the payload folder: `test_icons_have_the_size_of_their_folder` (width and height from the PNG header); `test_destinations_are_mints` (the second words of the first 17 lines equal those of `tests/data/15-mint-logos.overwrite`, character by character and in the same order; every first word is a file of the payload in a folder no destination matches); `test_file_sorts_after_mints`; `test_wallpapers` (sha256; six links, targets exist). On the .deb: `test_nothing_from_the_live_medium` (no `mintubiquity*`, `animation-*`, `.gitkeep`, none of the seven old pictures); `test_removed_gives_mints_logo_back` (a fake `mint-artwork` with the ring svg, overwritten by ours, then a removal → the recorded md5); `test_unconfirmed_is_reported` (exit 1, one line for each of six paths; exit 0 on a copy with a licence; exit 2 for a missing file and for a stanza without `License:`).
  - `test_release_pictures.py`, **following the release steps cannot pass it:** in the 1.7.x part of `docs/release-process.md`, the code block with `check-release` comes before the step with "gắn tag"; in a temporary copy of the repository (`git archive HEAD`), `make -C packages/caramos-ota check-release VERSION=9.9.9` stops and names all six, before it looks at any version. With `check-release` left out: `make -C packages/caramos-desktop source` stops there, with `9.9.9-0caramos1` on top of the changelog. `test_tag_build_is_stopped`: in `build.yml` the step with the tool is there, its condition is the tag's, it has no `continue-on-error` and stands before the build and every upload. With the six entries given a licence, both go on; with a version that has `~test`, `make -n source` does not run the tool. These tests write the entries into their own copies, so they stay as they are on the day the sources are confirmed.
- [ ] **Step 2: Run and see them fail. Step 3: Add** the files, the tool, the fragments.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test`, `lp-build` → pass, lintian clean; `desktop-piuparts` green in both editions (it runs Mint's real `mint-adjust.py`).
- [ ] **Step 5: Commit.** `[assets] caramos-branding: logos through Mint's adjustments, five wallpapers for both editions, no release with a picture whose source is not confirmed (TC-DEF-08, TC-PKG-14)`.

**For 1.x machines.** Old files to delete: none here; the boot pictures in `backgrounds/caramos` belong to Task 6. **Never delete** the seven old pictures (`wallpaper.jpg`, `wallpaper2.png`, `default.jpg`, `caramos-wallpaper.png`, `caramos-dark.png`, `caramos-light.png`, `elegant-lotus-drawing-stockcake.jpg`): an account may use one. The Xfce edition's five real files in `backgrounds/CaramOS` become links at the unpack.

### Task 5: The name of the system (stream B, M; TC-MS-18, TC-MS-20, TC-ID-01..04)

**Files:** `debian/caramos-branding.d/10-identity.{replace,preinst,postinst,postrm}`, `tests/test_identity.py`; from the review also `payload/caramos-branding/usr/lib/tmpfiles.d/caramos-branding.conf` (Mint's text comes back at the end of the links when `/etc` is restored alone) and `…/etc/apparmor.d/abstractions/base.d/caramos-branding` (confined programs may read the linked files).

- `10-identity.replace` (B-REPL): `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net` with owner `base-files`, `/etc/linuxmint/info` with owner `mint-info-cinnamon|mint-info-xfce`; own files `/etc/caramos/identity/{os-release,lsb-release,issue,issue.net,info}`. The fifth name is `info` (`identity.IDENTITY_FILES`).
- `preinst`, on `install` and `upgrade`: for each of the five that is missing **or empty** in `/etc/caramos/identity/`, write it there (a temporary file, then `caramos_settle`; 0644) from the first of these that is a readable regular file with content, links followed inside the root: the target; `<target>.distrib`, Mint's original, when the package was here before; else one line of its own, `NAME="CaramOS"` for `os-release`, `DISTRIB_ID=CaramOS` for `lsb-release`, `CaramOS` for `issue` and `issue.net`, `RELEASE="CaramOS"` for `info`. So the links always have something to point at. A source that is missing, empty, a dangling link or unreadable is passed over with a log line and never stops the script: an administrator deletes `/etc/issue.net`, somebody deletes `/etc/caramos`, and in both cases installing the package is what repairs it. The stand-in text is in force only from the link to the next lines of the same postinst, where caramos-ota's writer replaces all five.
- `postinst`, on `configure`, after 2b's part has made the links: `"$DPKG_ROOT/usr/lib/caramos-ota/caramos-package-helper" identity --root "${DPKG_ROOT:-/}"`; missing helper: the message and exit status of `10-seed` (caramos-ota below the floor).
- `postrm`: on `abort-install` and `purge`, remove `/etc/caramos/identity` and `/etc/caramos` when empty. Not on `remove`: a package removed before it was configured still has its links at that moment.

- [ ] **Step 1: Write the failing tests** (traced roots with the real caramos-ota unpacked, a fake `base-files` 1 and 2 with the four files and `etc/os-release` → `../usr/lib/os-release`, a fake `mint-info-<edition>`, an empty `usr/bin/cinnamon` or `usr/bin/xfce4-session`; "1.x" roots have the five files overwritten with caramos-ota's direct writer):
  - `test_ms18_originals`, on Mint and 1.x roots of both editions: each `.distrib` has dpkg's recorded md5; each path is a relative link that leads to `/etc/caramos/identity/<name>` inside the root; `etc/os-release` is still base-files' link; the texts equal `identity.identity_contents(PRODUCT_VERSION, edition)`.
  - `test_ms18_update_asks_nothing`: `base-files` 2 without `UNATTENDED`, stdin closed → exit 0, the new text in `.distrib`, CaramOS's text at the path. `test_ms18_unknown_release`: an owner that records another md5 → the file stays, `original: no copy of …`, exit 0.
  - `test_ms20_every_moment`: `fail_at` `preinst`, `unpack`, `postinst` and every `kill_at` of an install and of an upgrade, on a Mint and a 1.x root → each of the five paths reads as a file with content, and no link among them dangles; then a new install → CaramOS's text.
  - `test_missing_identity_file`: a `subTest` for each of the five deleted, and for each of them empty, before the first install, on both roots → exit 0, all five read as CaramOS's text; after the removal the path is as it was or its owner's, and there is no diversion. For `/etc/linuxmint/info` 2b's guard then takes the edition from the installed `mint-info-<edition>`. The same with the package already there → repaired.
  - `test_identity_folder_deleted`: the package is installed and `/etc/caramos` deleted, so the five links dangle → installing the same version again repairs it, and so does the next version; exit 0 both times, and CaramOS's text at all five paths.
  - `test_configure_order_seeds_the_ledger` (Review Focus 1): both real debs unpacked, `--configure` with the two names in both orders → `migrations.json` with `"seeded"`, `/etc/caramos-release` there. The same with the `Depends` on common cut out of a repacked branding .deb and branding named first → no ledger: the test sees what it guards against.
  - `test_id03_new_file_not_a_write_through`: running the helper again with another version changes the inode of `/etc/caramos/identity/issue` and leaves the link and `.distrib` alone.
  - `test_removed_and_purged` (Review Focus 4): Mint's five files at their paths, no diversion, nothing of `/etc/caramos` after the purge; caramos-ota's writer then works in its direct mode.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass; `desktop-piuparts` green (real base-files and mint-info).
- [ ] **Step 5: Commit.** `[build] caramos-branding: CaramOS's name on diverted files, Mint's originals put back (TC-MS-18, TC-MS-20)`.

**For 1.x machines:** nothing to delete. After the handover `dpkg --verify base-files mint-info-<edition>` is clean (TC-ID-05).

### Task 6: Boot menu and boot screen (stream B, M; TC-ID-06, TC-MS-18)

**Files (under `payload/caramos-branding/`):**

| Target | Content | sha256 |
|---|---|---|
| `/etc/default/grub.d/60_caramos.cfg` | below | new |
| `/etc/default/grub.d/60_caramos-theme.cfg` | `DEFAULTS_CONTENT` of 20261005190000, unchanged | `8d127e81ed4f0275…` |
| `/boot/grub/themes/caramos/{theme.txt,background.png}` | payload of 20261005190000 | `a0961bb3919a1e8a…`, `589b59b5cecfdf99…` |
| `/usr/share/plymouth/themes/caramos/caramos.plymouth` | the 1.5.4 ISO's (hook 0900) | `686316b648ba9e8e…` |
| `…/{animation-0001,throbber-0001}.png` | the overlay's `watermark.png`; all 66 frames of today are this picture | `71007dfb8990e8e7…` |
| `…/{bullet,entry,lock}.png` | the overlay's, one 8 × 8 picture | `a54ddc4b657b5217…` |

```sh
GRUB_DISTRIBUTOR="CaramOS"
GRUB_DISABLE_OS_PROBER=false
```
- **Changed 23/12/2026:** `20-boot.hide` keeps Mint's `50_linuxmint.cfg` at `50_linuxmint.cfg.distrib`, where GRUB does not read it, and `60_caramos.cfg` has Mint's other setting too. Until then both files set the name, and `grub-install`, which does not read them in the order of their names, took "Ubuntu" on about half of all computers (found by Task 12 of phase 2e). The package's file has the full comments.
- **Not covered by the state file below:** it knows the six pictures only. Whoever changes `60_caramos.cfg`, `60_caramos-theme.cfg` or the menu's theme in a later version adds that file to the check, with `update-grub` behind it; otherwise the change waits for the next kernel.
- `20-boot.originals`: `/etc/default/grub.d/50_linuxmint.cfg ubuntu-system-adjustments`. `20-boot.line-back`, one line: `/etc/default/grub`, `GRUB_DISTRIBUTOR="CaramOS"`, and Mint's ``GRUB_DISTRIBUTOR=`( . /etc/os-release; echo ${NAME:-Ubuntu} ) 2>/dev/null || echo Ubuntu` ``. Only that line: a dual-boot machine's `GRUB_TIMEOUT=10` and a person's `nomodeset` stay.
- `20-boot.depends`: `plymouth-theme-spinner` (it owns the `two-step` module and brings the label module).
- `postinst`, on `configure`, and on `abort-remove`, when dpkg gives up a removal whose `prerm` has already taken the boot screen out: `update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth /usr/share/plymouth/themes/caramos/caramos.plymouth 300`, without `--set`, so a person's own choice stays. Then the two slow commands, only when the boot screen's files are not the ones this machine's initrd was built with. No version number decides that: the state file `/var/lib/caramos/boot-files` holds the checksums, and the removal takes it away. The six files are named one by one, because a 1.x machine has old pictures and a dangling link in the same folder.
```sh
theme="$DPKG_ROOT/usr/share/plymouth/themes/caramos"
state="$DPKG_ROOT/var/lib/caramos/boot-files"
grub_cfg="$DPKG_ROOT/boot/grub/grub.cfg"
# 0 when the command did its work. In a fake root it is only named, on a line the tests read.
on_this_system() {
    if [ -n "$DPKG_ROOT" ]; then caramos_log "boot: would run $*"; return 0; fi
    # With this variable set, update-initramfs leaves the work to a trigger and says it went well. A full /boot would
    # then stop initramfs-tools, and dpkg with it.
    code=0
    out=$(DPKG_MAINTSCRIPT_PACKAGE='' "$@" 2>&1) || code=$?
    printf '%s\n' "$out"
    [ "$code" = 0 ] ||
        caramos_log "boot: $1 failed: $(printf '%s\n' "$out" | grep -v '^$' | tail -n 4 | tr '\n' ' ')"
    return "$code"
}
now=$(cd "$theme" && sha256sum caramos.plymouth animation-0001.png throbber-0001.png bullet.png entry.png lock.png)
if [ "$(cat "$state" 2>/dev/null)" != "$now" ]; then
    ok=yes
    if [ -f "$grub_cfg" ] && ! grep -q 'themes/caramos/theme\.txt' "$grub_cfg"; then
        on_this_system update-grub || ok=no
    fi
    on_this_system update-initramfs -u || ok=no
    if [ "$ok" = yes ]; then
        mkdir -p "${state%/*}"
        printf '%s\n' "$now" > "$state.caramos-new" && caramos_settle "$state.caramos-new" "$state"
    fi
fi
```
  So the initrd is built again at the first install (a converted Mint machine shows CaramOS's boot screen at its next start, not at its next kernel), after a removal, and when a picture changes, and in no other release. `update-grub` runs on a converted machine; on 1.x `grub.cfg` names the theme already, and in the ISO build there is no `grub.cfg`.
- **When a boot command fails, for example because `/boot` is full.** The package is configured all the same, dpkg and apt end with 0, and only the state file is not written, so the next version of the package tries both commands again (`sudo apt install --reinstall caramos-branding` does it at once; no daily check looks at it).
  - *The person sees nothing new.* The old initrd and the old `grub.cfg` stay as they were, so the machine starts as before: a 1.x machine with the same picture as always, a converted one with Mint's boot screen, or Mint's name in the menu, until the next version or the next kernel.
  - *caramos-ota reports the update as applied*, and the handover too. **A failed boot command never makes either count as failed**, because a failure stops the automatic retries (design 4.5). The cause is in `/var/log/apt/term.log` and in the journal under `caramos-packages`, for example `boot: update-initramfs failed: gzip: stdout: No space left on device … failed for /boot/initrd.img-… with 1.`
  - A `/boot` with less than 32 MB free does not come this far: caramos-ota's check of the free space makes the update wait with `disk` before any package, and Update Center says how much to free. An initrd needs more than that, so the case in between is real.
- `prerm`, on `remove`: `update-alternatives --remove`. `postrm` has conditions of its own, because now `grub.cfg` does name a theme that dpkg has just deleted. On `remove`: delete the state file (and `/var/lib/caramos` when empty); `update-grub` when `grub.cfg` exists and names the theme (the conffile that asks for the theme is still there, but Debian's `00_header` passes over a theme file that does not exist); always `update-initramfs -u`. On `purge`: `update-grub` when `grub.cfg` exists, because only now the conffile with the name is gone. The same `on_this_system`, each call with `|| true`: a full `/boot` must not stop a removal. Nothing tries again after a removal; the machine keeps the old picture until its next kernel, and the log has said why.
- The still theme keeps its path: Looks' "Khế tĩnh" of 1.6.0 names it. 1.6.0 also brings `caramos-khe` in caramos-ota and makes it the default through a migration, which does not run on a package-built system: "What this plan leaves to others".

- [ ] **Step 1: Write the failing tests** (`test_boot.py`; a fake `ubuntu-system-adjustments` that owns Mint's `50_linuxmint.cfg` and registers `mint-logo` at 200):
  - `test_id06_name_and_original`: from the 1.5.4 content `dfe11a6d2e7c…` → md5 `3dacba813a3683e93835ec737e72ba05`; sourcing the folder in name order in `sh` gives `GRUB_DISTRIBUTOR` `CaramOS`; `GRUB_DISABLE_OS_PROBER` `false`.
  - `test_only_our_grub_line_changes` (Review Focus 2): the 1.5.4 file → md5 `2dd326fda84206926add7d39ebbf6c24`; with `GRUB_TIMEOUT=10` → `b5a62cb14febe19b7194cbadb196d14e`; with `GRUB_CMDLINE_LINUX="nomodeset"` → one line differs; with the person's own `GRUB_DISTRIBUTOR="Lan"` → unchanged.
  - `test_menu_theme_kept_as_it_is` (no `.dpkg-dist`, no question, over the 1.5.4 file and over an edited one).
  - `test_boot_screen_is_registered`: on Mint and 1.x roots; the 1.x root's `manual` choice and a `manual` choice of `mint-logo` both stay; auto mode gives `caramos`.
  - `test_theme_is_complete`: every file `caramos.plymouth` needs is in its `ImageDir`, six files in all, under 45 KB, and the fragment's `sha256sum` names exactly these six.
  - `test_boot_commands`, by the `boot: would run` lines: a Mint root whose `grub.cfg` names no theme → `update-grub` and `update-initramfs -u`; a 1.x root whose `grub.cfg` names the theme → only the second; no `grub.cfg` → only the second; the next version with the same pictures → none; with one picture changed → only the second; `remove` → both; `purge` → `update-grub`; installed again after a `remove` → as at the first install.
  - `test_abort_remove`: a repacked .deb whose `prerm` exits 1 at its end, `--remove` → dpkg gives up, the package is `ii`, `caramos` is the default boot screen again, no command.
  - **The commands for real, and failing (piuparts, both editions).** `post_setup_caramos_boot` puts a `/boot/grub/grub.cfg` without a theme, and stand-ins in the place of `update-grub` and `update-initramfs`. It has to be `post_setup_`: piuparts takes its picture of the chroot before the `pre_test_` scripts run, and would count the files as left behind. Each stand-in writes its name, its arguments and `DPKG_MAINTSCRIPT_PACKAGE` to `/tmp/caramos-boot-calls`, and, while `/tmp/caramos-boot-fails` names it, prints `No space left on device` on stderr and exits 1.
    - `post_install_caramos_boot`: both were called, with the variable empty; the state file is there. Then for each of the two commands: the state file deleted, that command made to fail, `DPKG_MAINTSCRIPT_PACKAGE=caramos-branding /var/lib/dpkg/info/caramos-branding.postinst configure <version>` run → exit 0, a `boot: … failed` line with `No space left on device`, **no state file**; run again without the failure → both commands called, the state file there. At the end it writes the theme's line into `grub.cfg`, as the real command would, and makes both fail.
    - So piuparts' own removal and purge run with a full `/boot`: `post_remove_caramos_boot` and `post_purge_caramos_boot` see the calls, `dpkg --audit` prints nothing, no package is half-configured; the last one puts the first `grub.cfg` back.
  - `test_removed`: Mint's boot screen is the default again; `leftovers()` holds only the fakes', `etc/alternatives` and `var/log/alternatives.log` (dpkg's own).
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** the tests, `lp-build`; `desktop-piuparts` green.
- [ ] **Step 5: Commit.** `[build] caramos-branding: boot menu and boot screen from the package, GRUB's own files back as Mint wrote them (TC-ID-06)`.

**For 1.x machines.** Old files: `20-boot.txt` in 2d's Task 12: the frames and pictures this package no longer ships, in the Plymouth folder (3.6 MB that every initrd carries; the dangling link `default.png` there goes too since 23/12/2026, vm-cin1 finding 5) and in `/usr/share/backgrounds/caramos/` (`animation-*`, `throbber-*`, `bullet.png`, `entry.png`, `lock.png`, `plymouth-logo.png`, `splash.png`, `watermark.png`). 4b runs `update-initramfs -u` after deleting them.

### Task 7: The login screen (stream B, S; TC-DEF-10, TC-MS-18)

**Files:** `payload/caramos-branding/usr/share/caramos/greeter/gtk.css` (`CSS` of 20261215100100, `0f4b79f2f7a2965d…`, with one rule changed: below), `…/usr/lib/tmpfiles.d/caramos-greeter.conf`, `debian/caramos-branding.d/30-greeter.{originals,postinst,postrm}`, `tests/test_greeter.py`.

```
# CaramOS: the login screen's own style. GTK reads it from the home of the account the login screen runs as; the rules
# do not work from a theme. A file of one's own at that path stays.
d /var/lib/lightdm/.config 0700 lightdm lightdm -
d /var/lib/lightdm/.config/gtk-3.0 0700 lightdm lightdm -
L /var/lib/lightdm/.config/gtk-3.0/gtk.css - - - - /usr/share/caramos/greeter/gtk.css
```
- `30-greeter.originals`: `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf mint-artwork`. No drop-in next to it: nothing on either edition reads that folder.
- `postinst`, on `configure`: a regular file at the css path whose sha256 is one of `7dd80a51fb0afa3e192f1a54be9bd81e8cc44f4b2a14048df58ab84bdd00dafe`, `775b85c1285e30002ed77456887a8cdb928e1795cf598c34c67f45e55bf49571`, `0f4b79f2f7a2965da770451af2ede0d8961231af32e4289b40fe3bf4eec6627d` (the migrations' three forms) is removed; debhelper's `systemd-tmpfiles` snippet, which comes after the fragments, then makes the link.
- `postrm`, on `remove`: remove the css path when it is our link, then the two folders when empty.
- **The names of the other accounts** (changed after the review of this task: the dark names of 1.x cannot be read on a dark wallpaper such as `02-indigo-night`). They keep slick-greeter's white and get a dark box as wide as the selected one's, black at 0.8. slick-greeter draws each row, name and box together, with 80, 60, 40 and 20 % of its strength, the further it is from the selected one, and no css changes that; 0.8 is the lowest strength of the box with which no row reads worse on a light wallpaper than in 1.x. The migrations keep their css, so a machine of 1.x gets the box with the packages: its file is one of the three forms and becomes the link.
- The theme, icons, pointer, picture and font of the login screen are schema defaults (Task 8). `/etc/lightdm/slick-greeter.conf` is not shipped: Mint's Login Window settings write it, and CaramOS Looks will.

- [ ] **Step 1: Write the failing tests:** `test_link_on_a_new_system` (with a `lightdm` line in the root's `etc/passwd`: folders 0700, the link); `test_old_forms_become_the_link` (a `subTest` per sha256); `test_own_css_stays` (Review Focus 2: other content, and somebody's own link); `test_ms18_mints_greeter_file_back` (from hook 0100's content `4f62beea187b…` → md5 `5de0a42c43a298d15e8805f3b85d4d73`; an edited one stays with its log line); `test_css_is_the_last_forms_with_a_box_for_every_name` (every other rule is the constant's); `test_names_stand_out_on_a_light_and_on_a_dark_wallpaper` (the contrast of each row, from the colours in the css); `test_removed`.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** the tests, `lp-build`.
- [ ] **Step 5: Commit.** `[build] caramos-branding: the login screen's style through tmpfiles.d (TC-DEF-10)`.

**For 1.x machines.** Old file: `30-greeter.txt` in 2d's Task 12, `/etc/lightdm/slick-greeter.conf` (CaramOS's contents `394fed127401…`, `66446d42fdc3…`; any other is a person's and wins). The migrations that write the css leave a link alone, so both ways can live side by side.

### Task 8: Defaults for new accounts (stream S, M; common part of TC-DEF-01, 02; can start now)

**Files:** `gschema/20-common.override`, `tools/join_schemas.py`, `debian/build.d/30-defaults`, `payload/caramos-settings-common/etc/dconf/profile/user` (`51eec44d50e4f6ec…`), `debian/caramos-settings-common.d/30-defaults.{postinst,postrm}`, `tests/test_defaults.py`, `tests/data/schemas-22.3.tar.xz`, `tests/data/effective-defaults/20-common.tsv`.

`99_caramos.gschema.override` cannot simply be renamed: Mint's `mint-artwork.gschema.override` sorts after it and beats 21 of its values today, so a renamed copy would switch them on (Mint's panel layout at 32 px, other fonts). The fragment holds the values that are in force today:
```ini
[apps.light-locker]
lock-after-screensaver=uint32 900

[org.blueman.general]
plugin-list=['!ShowConnected', '!StatusIcon']

[org.cinnamon]
app-menu-icon-name='caramos-logo-symbolic'
system-icon='caramos-logo-symbolic'

[org.cinnamon.desktop.background]
picture-uri='file:///usr/share/backgrounds/caramos/default.png'

[org.cinnamon.desktop.interface]
cursor-theme='Bibata-Modern-Classic-CaramOS'
font-name='Be Vietnam Pro 10'
gtk-theme='Cinnamon-Delight'
icon-theme='Tela-circle-light'

[org.cinnamon.desktop.wm.preferences]
theme='Cinnamon-Delight'

[org.cinnamon.theme]
name='Cinnamon-Delight'

[org.gnome.desktop.background]
picture-uri='file:///usr/share/backgrounds/caramos/default.png'

[org.gnome.desktop.interface]
cursor-theme='Bibata-Modern-Classic-CaramOS'
font-name='Be Vietnam Pro 10'
gtk-theme='Cinnamon-Delight'
icon-theme='Tela-circle-light'

[org.gnome.desktop.wm.preferences]
theme='Cinnamon-Delight'

[org.mate.background]
picture-filename='/usr/share/backgrounds/caramos/default.png'

[org.mate.interface]
gtk-theme='Cinnamon-Delight'
icon-theme='Tela-circle-light'

[org.nemo.window-state]
side-pane-view='tree'

[x.dm.slick-greeter]
background='/usr/share/backgrounds/caramos/default.png'
cursor-theme-name='Bibata-Modern-Classic-CaramOS'
draw-user-backgrounds=false
icon-theme-name='Tela-circle-light'
theme-name='Cinnamon-Delight'
```
The panel, shortcuts, lock and power keys are 2d's (`50-cinnamon.override`, `60-xfce.override`). caramos-ota keeps its two overrides.

- `join_schemas.py FOLDER OUT`: writes the fragments in name order into one file, each after a comment line with its name. Exit 2 with `<file>:<line>: <reason>` for a key outside a group, a line that is neither `[schema]`, `[schema:DESKTOP]`, `key=value`, a comment nor empty, and a key of one group set twice, in one fragment or in two. `30-defaults` calls it with `gschema` and `debian/caramos-settings-common/usr/share/glib-2.0/schemas/zz_caramos.gschema.override`, and makes the empty folder `debian/caramos-settings-common/etc/dconf/db/local.d` (git keeps no empty folder, so it cannot be in `payload/`). glib's own trigger compiles the schemas on the machine.
- `schemas-22.3.tar.xz` (about 160 KB): folders `both/`, `cinnamon/`, `xfce/` with every `*.xml` and `*.override` of `/usr/share/glib-2.0/schemas` of the two pristine Mint 22.3 ISOs, plus `org.nemo.gschema.xml` in `xfce/` (CaramOS adds Nemo there); made with `unsquashfs` and Task 2's tar options.
- `effective-defaults/20-common.tsv`: `<X-Cinnamon or XFCE>TAB<schema>TAB<key>TAB<value as gsettings prints it>`, 25 rows for `X-Cinnamon` and 20 for `XFCE`. One table per fragment, with the fragment's name; the tests read them all. The values are read from today's system, not from the fragment: `gsettings` on the 1.5.4.12 state, and `/etc/lightdm/slick-greeter.conf` for the login screen.
- `postinst`, on `configure`: when `/etc/dconf/db/local` does not exist and `/var/lib/caramos-ota` does, write caramos-ota's flag `/var/lib/caramos-ota/dconf-update-pending`. The profile names that database, and on the Xfce edition no package ships a keyfile, so 2b's tool, which sets the flag for keyfiles, would not. caramos-ota makes the database at the next start, before anyone can log in; 2e runs `dconf update` in the image. No script of ours runs it.
- `postrm`, on `purge`: remove the compiled `/etc/dconf/db/local` when `local.d` holds no file any more.

- [ ] **Step 1: Write the failing tests** (`test_defaults.py`; `GSETTINGS_BACKEND=memory`, `GSETTINGS_SCHEMA_DIR`, no other schema folder):
  - `test_values_in_force` (TC-DEF-01): each edition's schemas + caramos-ota's two overrides + the joined file → every row of the tables. `test_nothing_else_changes` (TC-DEF-02): the full `gsettings list-recursively` with and without the joined file differs in the tables' keys only.
  - `test_names_exist.py` (added after the review of this task): each theme, icon set, pointer, wallpaper, logo, font and program that a fragment of `gschema/` names exists in CaramOS's packages, in Mint's list or in a short list with the package that brings it. It reads the fragments of 2d too.
  - `test_every_key_has_a_row_and_a_schema`: each key of each fragment has a row in the table of the same name, and a schema on at least one edition; so 2d's fragments cannot come without their rows.
  - `test_file_name_sorts_last` (after `mint-artwork`, `zz_caramos-ota`); `test_join_refuses` (a `subTest` per refusal, with the message); `test_joined_file_is_in_common_only`.
  - `test_profile_adopted`: the 1.5.4 file → no `.dpkg-dist`; `dconf` with that profile reads a keyfile of `local.d`.
  - `test_no_warning_without_a_keyfile`: `caramos-settings-common` alone, as on Xfce → the folder is there and empty, the flag is set; `dconf update <root>/etc/dconf/db` makes `local`; `gsettings get` with the profile (its `system-db:local` written as `file-db:<root>/etc/dconf/db/local`) prints nothing on stderr. Without the folder the same command prints `dconf-WARNING`: the test sees what it guards against. `test_flag_only_when_needed`: with a database there → no flag.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test`, `lp-build`.
- [ ] **Step 5: Commit.** `[config] caramos-settings-common: one gschema override from fragments, with the values in force today (TC-DEF-01, 02)`.

**For 1.x machines.** Old files: `30-defaults.txt` in 2d's Task 12, `/usr/share/glib-2.0/schemas/99_caramos.gschema.override` and `/etc/dconf/db/local.d/00-caramos-theme` (its values beat every override until it goes).

### Task 9: The input method (stream S, M; TC-MS-21)

**Files (under `payload/caramos-settings-common/`):**

| Target | Content | sha256 |
|---|---|---|
| `/etc/apt/sources.list.d/fcitx5-lotus.list` | the 1.5.4 ISO's (hook 0150) | `4b95681019c827b0…` |
| `/etc/apt/keyrings/fcitx5-lotus.gpg` | the 1.5.4 ISO's; key `321E097BA44B5A53DB8BA81D55991878A14D5828` | `5920b30200a770e9…` |
| `/etc/profile.d/caramos-fcitx5.sh` | `configure_fcitx5.py` of v1_0_9, not the overlay's | `4533f8bf6b8bf0d3…` |
| `/etc/skel/.config/environment.d/90-fcitx5-lotus.conf` | v1_0_9 | `4575fe69f8f7efe1…` |
| `/etc/skel/.config/fcitx5/config`, `…/conf/lotus.conf`, `…/profile` | v1_0_9, v1_0_9, 20261105120000 | `dfef1ddbb74ff9f7…`, `fc0153998e087a1a…`, `e1f8848e8310e4b9…` |
| `/etc/skel/.xinputrc` | overlay | `29b905231d020c86…` |
| `/etc/xdg/autostart/org.fcitx.Fcitx5.desktop` | hook 0150, not the overlay's | `ed4e0cdf14610690…` |
| `/etc/xdg/autostart/caramos-fcitx5-lotus-enable.desktop` | 1.x content `43ea2a562e915557…` with `Exec=/usr/libexec/caramos/caramos-fcitx5-lotus-enable` | `29090da4e05d95b7…` |
| `/etc/xdg/fcitx5/conf/classicui.conf` | 20261010120100 | `0b8e5cb4528cec5b…` |
| `/usr/libexec/caramos/caramos-fcitx5-lotus-enable` (0755) | 20261105120000 | `563dbebe9ab88328…` |
| `/usr/libexec/caramos/caramos-fcitx5-lotus-system-enable` (0755) | 20261130120100 | `0040760568ca57e9…` |
| `/usr/lib/systemd/system/caramos-fcitx5-lotus-system-enable.service` | 20261006090100 with the new `ExecStart` | `9d6af25d89ccbc11…` |

- `35-input-method.postinst`, on `configure`: when `/etc/systemd/system/multi-user.target.wants/<unit>` is a link to `/etc/systemd/system/<unit>` (1.x), point it at `/usr/lib/systemd/system/<unit>`. When the 1.x unit file `/etc/systemd/system/<unit>` is there and that link is not, somebody has switched the unit off: only `deb-systemd-helper update-state <unit>`, after which it stays off at every later version too. Otherwise debhelper's own rule, written out: `deb-systemd-helper --quiet was-enabled <unit>` → `enable`, else `update-state`. Nothing is started: a start during the boot update has hung machines before (fixed in 1.5.3.1), and every way that installs this package ends in a restart. `postrm`, on `purge`: `deb-systemd-helper purge <unit>`.
- `35-input-method.lintian-overrides`, each with a comment: `package-installs-apt-sources [etc/apt/sources.list.d/fcitx5-lotus.list]` (Lotus is in its own repository; design 4.1), `package-contains-file-in-etc-skel [etc/skel/*]` for its folders and files (new accounts start with a working input method), `script-not-executable [etc/profile.d/caramos-fcitx5.sh]` (sourced; the bytes stay those of 1.x).
- `copyright.d/35-input-method`: the key file is Lotus's.
- `tools/build/piuparts-base.sh` takes the committed key instead of downloading it, and still prints its fingerprint.

- [ ] **Step 1: Write the failing tests** (`test_input_method.py`):
  - `test_ms21_one_lotus_source`: the hook's two files on the root first → both owned by the package, no `.dpkg-dist`; `apt-get -o Dir=<root> … indextargets` exits 0 without `Signed-By`; with a second source line for the same address and another key it fails with `Conflicting values set for option Signed-By`: the test sees the fault.
  - `test_contents_are_the_migrations`: each row equals the constant in caramos-ota (`qa-tools` style import with `PYTHONPATH`), with only the two paths replaced.
  - `test_unit_enabled_on_a_new_system`, `test_1x_unit_link_moves` (the old unit still there, then deleted → the link points at an existing file), `test_unit_switched_off_by_a_person_stays_off` (upgrade), `test_unit_switched_off_on_1x_stays_off` (the old unit file there, no link → no link after the first install, nor after the next version, nor when the old unit file is gone), `test_programs_exist` (every `Exec` and `ExecStart` is a 0755 file of the package), `test_removed` (no link, no state file).
- [ ] **Step 2: Run and see them fail. Step 3: Add** the files. **Step 4: Run** the tests, `lp-build`; `desktop-piuparts` green with the committed key.
- [ ] **Step 5: Commit.** `[config] caramos-settings-common: Fcitx and Lotus from the package, one Lotus source (TC-MS-21)`.

**For 1.x machines.** Old files: `35-input-method.txt` in 2d's Task 12, the two programs in `/usr/local/{bin,sbin}` and `/etc/systemd/system/caramos-fcitx5-lotus-system-enable.service` (it stands in front of the package's until it goes). A login entry or unit somebody edited is kept and still names the old program: "What each task gives the handover".

### Task 10: Memory and services (stream S, M; TC-DEF-09, TC-MS-18)

**Files:** `payload/caramos-settings-common/usr/lib/systemd/zram-generator.conf.d/00-caramos.conf` (a comment, then `_ZRAM_CONFIG` of v1_0_3, `26a91d3eff236064…` without the comment), `…/usr/lib/systemd/system/earlyoom.service.d/caramos.conf` (20261010120100, `558251221d48c61f…`), `debian/caramos-settings-common.d/40-system.{recommends,originals,postinst,postrm}`, `tests/test_system.py`, `.github/workflows/pr-checks.yml` (`systemd-zram-generator` in the packages of the job `desktop-scripts`: its generator is run below).

- `40-system.recommends`: `systemd-zram-generator` and `earlyoom`, which would otherwise come only through caramos-ota's `Recommends`. Not `Depends`: somebody who removed `systemd-zram-generator` on 1.x to have no zram would get it back. Computers in use have it already, and 2e installs what the `.recommends` files name; the scripts are right without it. `40-system.originals`: `/etc/systemd/zram-generator.conf systemd-zram-generator`. The drop-in is in `/usr/lib` because the generator's man page keeps `/etc` for the administrator, and it is called `00-` because the last name wins: a drop-in of the administrator's counts when its name sorts after ours, from `01-` on (`00-admin.conf` does not), and the comment in our file says so.
- **A person's own zram settings win, in the main file too.** Any drop-in beats the main file, so without more that file would stay with its log line and count for nothing: zram switched off would be on again. `postinst`, on `configure`, after 2b's part has put known contents back: when `caramos_recorded_md5` gives a md5 for `/etc/systemd/zram-generator.conf`, and the file is gone or has neither that md5 nor the sha256 of v1_0_3's text (`26a91d3eff236064…`), and nothing is at `/etc/systemd/zram-generator.conf.d/00-caramos.conf`, put a link to `/dev/null` there. That is systemd's own way to take a drop-in out; whoever wants CaramOS's values back restores the package's file and deletes the link. Log line: `zram: <path> has settings of its own, CaramOS's are left out`. The check runs at every `configure`, so a file somebody edits later gets its effect at the next CaramOS version. `postrm`, on `remove`: remove that link when it leads to `/dev/null`, and the folder when empty.
- **Services CaramOS switches off:** `cups-browsed.service`, `kerneloops.service` (20261010120100), `fwupd-refresh.timer` (20261119100200, 20261215150000), and on Xfce `ModemManager.service` (20261119100200). An image built from packages runs no migration, so without this all four start again. `postinst`, on `configure`, when the ledger is a seeded one (`"seeded"` in `/var/lib/caramos-ota/migrations.json`; B-SEED ran before) and the state file `/var/lib/caramos/units-switched-off` has no last line `# done`: for each unit whose file is in `/usr/lib/systemd/system` (its links are in `/etc/systemd/system/*.wants`) and that is in the state file already or that `deb-systemd-helper --quiet was-enabled` says is on: first its name into the state file, then `deb-systemd-helper disable` and `update-state` (an owner that is unpacked but not configured has no record of its unit yet, and its own postinst would switch the unit on after ours); after the last one the line `# done`. When the last line is `# removing`, a removal was cut: only the units in the list go off again. The name comes first, so a kill between the two never leaves a unit off that no removal switches on again. The state file decides, not `$2`, which holds the old version when the package comes back after a removal. The edition is `EDITION` in `$(caramos_real /etc/linuxmint/info)`. On a handed-over 1.x machine nothing happens: the migrations did it, and a person may have switched one on again.
- `postrm`, on `remove`: first, when the state file ends with `# done`, it is written anew (beside it and renamed): the names of the units that are off, and `# removing` instead of `# done`. A unit that is on was switched on by a person; it only gets its record back (`enable`) and leaves the list. Then for each name `deb-systemd-helper purge` and `enable`, no `enable` for a unit whose package is gone or that is masked in `/etc`; what fails gives a log line and does not stop the removal. Then remove the file, and `/var/lib/caramos` when empty. **The rule:** until the list is gone the removal is not done, and an install brings back what was there before it: the units off as on a new system, or as the person set them. Once it is gone, an install is a first one.

- [ ] **Step 1: Write the failing tests** (`test_system.py`; fake owners that ship the four units and enable them as debhelper does):
  - `test_off_on_a_new_system`, both editions (ModemManager stays on for Cinnamon, off with its D-Bus alias on Xfce); `test_1x_units_are_not_touched` (Review Focus 2: a ledger that is not seeded, `cups-browsed` on → still on); `test_switched_on_again_stays_on` (after the install the unit is enabled by hand → on after an upgrade); `test_owner_update_keeps_it_off`; `test_owner_configured_after_us` (off too: this is what `update-state` is for); `test_missing_unit_is_fine`; `test_removed` (the first links are back, no file left); `test_removed_then_installed_again` (off again, and after another removal on again); `test_killed_while_switching_off` (every `kill_at` of the first install, then `--purge` → all four units have their first links; or then `--configure -a` → all off); `test_killed_while_removed_then_installed` (every `kill_at` of the removal, then the install, for a system as new, one whose install was cut, and one with a person's choices); `test_removed_with_a_masked_unit` (no error message); `test_removal_says_what_failed`.
  - `test_ms18_zram`: v1_0_3's file → md5 `17ba994a9438397a60ce41f5655dc061`, the drop-in there first (`fail_at="postinst"`), the owner's next version asks nothing.
  - `test_own_zram_settings_win`, by the values in force: `zram-generator` run with `ZRAM_GENERATOR_ROOT=<root>` (it reads `proc/{meminfo,cpuinfo,cmdline}` there too, which the test writes). CaramOS's file and Mint's → swap of half the RAM, priority 100, no link; a file with only a comment, and the file deleted → no swap unit; `zram-size = 512` with `swap-priority = 5` → 512 MB, priority 5, the link and both log lines; Mint's file with the person's own `10-local.conf` in `/etc/systemd/zram-generator.conf.d/` that says the same → 512 MB, priority 5, no link; the next version → the same; an administrator who removed the link and put Mint's file back → CaramOS's values. After the removal neither link nor folder is left.
  - `test_generator_removed`: without `systemd-zram-generator`, removed or purged, no message and no link; the link goes with our package also when the program went first.
  - `test_earlyoom_command`: one empty `ExecStart=`, then today's.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** the tests, `lp-build`; `desktop-piuparts` green (real cups-browsed and the rest, on again after the purge).
- [ ] **Step 5: Commit.** `[build] caramos-settings-common: zram, earlyoom and the services CaramOS switches off (TC-DEF-09, TC-MS-18)`.

**For 1.x machines.** Old files: `40-system.txt` in 2d's Task 12, `/etc/systemd/system/earlyoom.service.d/caramos.conf` and its folder.

### Task 11: Firefox's policies (stream S, S; can start now)

caramos-business writes the same file (`agent/src/sections/browser.rs`), so it can be neither a conffile nor a diversion: three entries are merged into whatever is there.

**Files:** `payload/caramos-settings-common/usr/share/caramos/firefox/policies.json` (the 1.5.4 ISO's file, `feb4ce310979a827…`: Google's and Microsoft's sign-in for Online Accounts, `caramos-app` for the apps site), `payload/caramos-settings-common/usr/libexec/caramos/firefox-policies` (0755, `#!/usr/bin/python3 -IB`), `debian/caramos-settings-common.d/45-firefox.{postinst,prerm,triggers}`, `tests/test_firefox.py`.

- `firefox-policies merge|remove --root DIR`, on `DIR/etc/firefox/policies/policies.json`:
  - `merge`: the rule of caramos-ota's `firefox_policies.merged()`: every other key, entry and origin stays; without the file it starts from `DIR/usr/lib/firefox/distribution/policies.json`, else from `{}`. Written with a temporary file and a rename, 0644, two spaces, a newline at the end, only when something changes.
  - `remove`: takes our origins out, an entry without origins goes, an empty policy goes, a file without a policy goes, then the empty folders. Everything else stays.
  - Not a regular file, or not a JSON object: `firefox: <path> is not a policies file, left as it is`, exit 3, nothing written.
- **The state file** `/var/lib/caramos/firefox-policies` lists the merged pairs, one `<protocol> <origin>` line each. `merge` adds only the shipped pairs that are not in it, takes out the listed ones the shipped file no longer has, then writes it; `remove` deletes it first. So an entry an administrator takes out stays out, also when a later version brings another one. (Changed in review: a sha256 of the shipped file brought every entry back as soon as one changed.)
- `postinst`, on `configure` and `abort-remove`: `merge`. `prerm`, on `remove`: `remove`. Exit 3, and exit 4 (a full or read-only disk), leave no list, so the next configure tries again and the package goes on; any other exit status fails the script.
- **The agent of caramos-business before 0.4.3** writes the file back every five minutes without what others have added since it started, and what is taken out stays out. So while caramos-business is installed in an older version, `postinst` merges nothing, leaves no list and says `firefox: CaramOS's entries wait for caramos-business 0.4.3`; `interest-noawait` on the agent's program runs it again when 0.4.3 is there (its own postinst starts the new agent) or the package is gone. When both come in one call and ours is configured first, `postinst` asks for its own trigger, which dpkg handles at the end of the call. **Not `Breaks: caramos-business (<< 0.4.3~)`:** tried with the real apt, `install`, `full-upgrade` and `--fix-broken install` remove caramos-business when no 0.4.3 is offered, and `upgrade` or a hold keeps CaramOS's packages back for ever. A `Breaks` would not even be enough: dpkg could configure ours while the old agent still runs.
- **One thing that comes back once:** an entry an administrator took out on a 1.x machine before the handover is there again after the first install, because nothing on the disk tells that machine from one that never had the entry. Taken out again, it stays out.

- [ ] **Step 1: Write the failing tests:** `test_new_machine_gets_todays_file` (sha256 `feb4ce310979a827…`); `test_same_rule_as_caramos_ota` (both functions on the same ten documents); `test_company_policies_survive` (Review Focus 3: a file with `Homepage`, `ManagedBookmarks`, `DNSOverHTTPS` as `browser.rs` writes it → install, upgrade, removal keep them byte for byte apart from our entries, and dpkg asks nothing with stdin closed); `test_entry_taken_out_stays_out` (the next version with the same file); `test_changed_entries_are_merged` (the next version with one entry more); `test_broken_file_left` (dpkg ends 0, no state file; the file repaired by hand, then the next version → our entries are there and the administrator's too), `test_link_left`; `test_removed_leaves_no_folder`; `test_removed_then_installed_again` (the entries are back); `OldAgentTests` (0.4.2 and 0.4.3 of a fake caramos-business: both in one call in either order, one after the other, ours first, the agent removed, and that no package of the source names caramos-business in a relation that makes apt remove it).
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** the tests, `lp-build`.
- [ ] **Step 5: Commit.** `[config] caramos-settings-common: Firefox opens CaramOS's links without asking, merged into the machine's policies`.

**For 1.x machines:** nothing to delete; the merge finds its entries and changes nothing.

### Task 12: The menu, Files and new homes (stream S, M; TC-DEF-07)

**Files (under `payload/caramos-settings-common/` unless said):**

| Target | Content | sha256 |
|---|---|---|
| `/usr/share/{cinnamon,cinnamon2d,xfce4}/applications/{mintupdate,mintinstall,mintwelcome,org.fcitx.Fcitx5,org.fcitx.fcitx5-migrator,kbd-layout-viewer5}.desktop` | below; three equal copies | new |
| `/usr/libexec/caramos/mint-remove-application` (0755) | below, through `50-menu.replace` | new |
| `/usr/libexec/caramos/caramos-blueman-applet` (0755) | `BLUEMAN_WRAPPER_SCRIPT` of 20261215220000 (waits 10 seconds) | `2a7cc26355790542…` |
| `/usr/libexec/caramos/caramos-evolution-alarm-notify` (0755) | 20261010120100 | `7a5cfa1fac0b510b…` |
| `/usr/share/nemo/actions/{copy-path-to-clipboard@claudiux,create-desktop-shortcut@anaximeno,send-with-kdeconnect@rcalixte}.nemo_action` | the 1.5.4 ISO's (with translations), Copy path's with one line changed | `592217e7676fa176…` (1.x: `3ac703f9a5d93f4c…`), `c4498c79565795ce…`, `0208e525d7dddf20…` |
| the three folders of the same names, without `.nemo_action` | the 1.5.4 ISO's folders without `po/`, `*.nemo_action.in` and the second `*.nemo_action`; `aui.py`, `helpers.py`, `text.py` 0644; `text.py` binds its domain to `/usr/share/locale`; Copy path's `copy-pah.sh` gives every file name whole, one or several files | as the ISO's, `text.py` and `copy-pah.sh` new |
| `/etc/skel/Desktop/nemo.desktop` (0755) | overlay | `62e0c1e2f8605c36…` |
| `/etc/skel/Desktop/caramos-app-center.desktop` (0755) | the App Center's own entry, from the submodule at the commit the branch pins (its icon changed after 1.5.4) | read then |
| `/etc/skel/.config/mimeapps.list` | the overlay's (`5e5798b64963c073…`), with the names corrected: below | new |
| `/etc/skel/.linuxmint/mintwelcome/norun.flag` | overlay | empty |
| `/etc/X11/Xsession.d/60caramos-prime-gtk-visuals` | 20261010120100 | `1cedbf6b8185b1d5…` |

- **Hidden entries.** Each file: `[Desktop Entry]`, `Type=Application`, the package's own `Name`, `Name[vi]`, `Exec`, `Icon`, `Categories`, one comment line saying which entry it hides and why, `NoDisplay=true`. Programs keep starting by name and keep their icon in the taskbar. `mintwelcome` is new (owner's choice applied): the Welcome Screen is where "Linux Mint" is named most, and CaramOS no longer edits Mint's texts. The three folders are the ones each session reads first; `/usr/local/share` is no longer used.
- **The default apps of a new account** (changed after the review of this task). Three of the five programs in the overlay's list exist on neither ISO: `celluloid.desktop` and `xed.desktop` are `io.github.celluloid_player.Celluloid.desktop` and `org.x.editor.desktop`, and Chrome is not there at all. GLib skips such names, so the only effect was that installing Chrome made it the browser of every new account, which nobody had chosen. The list now has the real names and `firefox.desktop`. The list of 1.x is a known content and is replaced in `/etc/skel`; one that a person or a school wrote stays, and so does the list in every home.
- **Uninstall in the Start menu.** `50-menu.replace`: `/usr/bin/mint-remove-application mint-common /usr/libexec/caramos/mint-remove-application local:.distrib`:
```sh
#!/bin/sh
# CaramOS: the Start menu's "Uninstall" first asks caramos-ota's check, which refuses to remove the Vietnamese input
# method or anything else the App Center locks (ticket H-1273), and then runs Linux Mint's program. Mint's program is
# at /usr/bin/mint-remove-application.distrib (a diversion of caramos-settings-common).
if [ -x /usr/share/caramos-ota/remove-application/caramos-remove-application ]; then
    exec /usr/share/caramos-ota/remove-application/caramos-remove-application "$@"
fi
exec /usr/bin/mint-remove-application.distrib "$@"
```
- **Translations of "Create a desktop shortcut".** The 21 catalogs move from `/etc/skel/.local/share/locale` to `/usr/share/locale/<lang>/LC_MESSAGES/create-desktop-shortcut@anaximeno.mo`: `po/create-desktop-shortcut@anaximeno/*.po` (from the same upstream commit, `linuxmint/cinnamon-spices-actions@aabb3f4337ad63078b080368e747f476a2c30399`), compiled by `debian/build.d/50-menu` with `msgfmt -c`. caramos-ota's `caramos-desktop-shortcut` looks in the home folder first, then in `/usr/share/locale`.
- `50-menu.lintian-overrides`: `package-contains-file-in-etc-skel` for its folders and files, `executable-not-elf-or-script [etc/skel/Desktop/*]` (Files starts a launcher on the Desktop only when it is executable). `copyright.d/50-menu`: the actions, GPL-2 (`COPYING` of their repository), authors claudiux, anaximeno, rcalixte; `nemo.desktop`, from Nemo, GPL-2+.
- `pr-checks.yml`, job `desktop-scripts`: `submodules: true` at its checkout, for the App Center's entry.
- Nothing of the rows marked `drop`, `keep` or `nothing` for this task in "Coverage" is shipped, and no script touches those paths.

- [ ] **Step 1: Write the failing tests** (`test_menu.py`):
  - `test_same_six_in_three_folders`; `test_hidden_entries_still_start` (`Exec`, `Icon` equal the packages' entries, kept as text in the test; `NoDisplay=true`; a `Name[vi]` wherever the package has one).
  - `test_uninstall_goes_through_the_check`: with a fake `mint-common` and a fake check → the link, the arguments arrive; without the check → Mint's program runs. `test_1x_local_diversion_taken_over`: after migration 20261215120000's state → owned by the package, `.distrib` untouched. `test_removed`: Mint's program, no diversion.
  - `test_wrappers` (sha256, 0755, `sh -n`); `test_no_usr_local`: no .deb of the source has a path below `usr/local`.
  - `test_actions_work_without_the_home`: `text.py` imported with an empty `HOME` and `LANGUAGE=vi` against the built `/usr/share/locale` → the Vietnamese title; every file an `Exec=` or `Conditions=` names is in the package or in caramos-ota.
  - `test_desktop_launcher_is_the_app_centers`: equal to `packages/caramos-app-center/usr/share/applications/caramos-app-center.desktop`; fails in CI when the submodule is missing. When the App Center changes its entry, this test asks for the new copy.
  - `test_new_home`: the skeleton of the .deb holds exactly the files of Tasks 9 and 12. `test_default_apps_with_chrome_installed`: what `gio mime` answers with that list when Firefox and Chrome are both there. `test_default_apps_of_1x_are_replaced`. `test_names_exist.py`: every program that the list and the hidden entries name is on both editions (`tests/data/applications-22.3.tsv`, read from Mint's two ISOs).
  - caramos-ota: `test_desktop_shortcuts_anywhere.py` gets one case with the catalog only in the system folder.
- [ ] **Step 2: Run and see them fail. Step 3: Add** the files. **Step 4: Run** both packages' tests, `lp-build`; `desktop-piuparts` green (real mint-common).
- [ ] **Step 5: Commit.** `[config] caramos-settings-common: hidden menu entries, uninstall check, Files' actions, new homes (TC-DEF-07)`.

**For 1.x machines.** Old files: `50-menu.txt` in 2d's Task 12: the two wrappers in `/usr/local/libexec`, the five `/usr/local/share/applications/*.desktop` of today, Flameshot's D-Bus service file, the 21 catalogs in `/etc/skel/.local/share/locale`. The two wrappers go only when nothing names them any more ("What each task gives the handover"). The five entries were copied from the package version of their day, so some machines hold a content the table lacks; such a copy stays and goes on hiding its entry, which does no harm. **Kept on machines in use:** `/usr/local/bin/neofetch`, `/etc/profile.d/caramos-fetch.sh`, `/usr/share/caramos/ascii-logo*`. `/etc/caramos-customized` holds a time, so no table can know it; it stays too.

### Task 13: Reference copies and their daily check (stream C, M; TC-ID-08; can start now)

**Files:**
- Create: the copies below, `debian/copyright.d/20-originals`, `tools/qa/original_copies_check.py`, `tools/qa/tests/test_original_copies_check.py`, `.github/workflows/original-copies.yml`
- Modify: `tools/qa/README.md` (section "original-copies-check")

| Copy, under `payload/<binary>/usr/share/caramos/originals/` | Owner on Mint 22.3 | md5 = dpkg's record | sha256 |
|---|---|---|---|
| branding `22.3/usr/lib/os-release` | base-files `13ubuntu10mint22.3.0` (Mint) | `0ab138c64d9e5d93f43615119d57559f` | `0882805ea1c7fa89…` |
| `22.3/etc/lsb-release` | base-files | `6795754f830988750bc60e4ba469859c` | `566a5b7668661acb…` |
| `22.3/etc/issue` | base-files | `3b3b5440080a9436c0f20bd7b7ff0391` | `b5f18e39baadd2ec…` |
| `22.3/etc/issue.net` | base-files | `d6139ad123509431195875e7fd50aefc` | `774350bb1a3b443e…` |
| `22.3-cinnamon/etc/linuxmint/info` | mint-info-cinnamon `2025.11.11` | `7013981e4b125e48bd6eeca659c5fdbe` | `b63131237e835179…` |
| `22.3-xfce/etc/linuxmint/info` | mint-info-xfce `2025.11.11` | `c5e3b9602412202edfce696d93130026` | `e0d998526a2f3efe…` |
| `22.3/etc/default/grub.d/50_linuxmint.cfg` | ubuntu-system-adjustments `2025.12.16-zena` | `3dacba813a3683e93835ec737e72ba05` | `91d54e3c7d9cfb73…` |
| `22.3/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf` | mint-artwork `1.9.3` | `5de0a42c43a298d15e8805f3b85d4d73` | `6a4a4ef5679b20a5…` |
| `22.3/usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg` | mint-artwork | `8d97a104ffd97e342e6644af8156f9c9` | read then |
| common `22.3/etc/systemd/zram-generator.conf` | systemd-zram-generator `1.1.2-3` (Ubuntu) | `17ba994a9438397a60ce41f5655dc061` | `9e7db953169fa802…` |

They are read from the two pristine Mint 22.3 ISOs (zram's from the Ubuntu package). One set is enough today: machines on 22.0 to 22.2 go to 22.3 before the conversion (4.6).

- **The check:** `original_copies_check.py [--packages DIR]`. Mint's packages through `mint_archive.dist()` (signed `Release`, then the .deb's sha256 from `Packages`); Ubuntu's (`systemd-zram-generator`, `bash`, `grub2-common`) with `apt-get download` in a temporary folder, so apt checks the signatures; `--packages DIR` reads .debs from a folder instead (tests). For each row: the file of the newest package, read from the .deb with `dpkg-deb --fsys-tarfile` and Python's `tarfile`, never unpacked, must have the md5 of a copy under `originals/*/<path>`. Three more rows without a copy: `/etc/skel/.bashrc` and `.profile` of `bash` hold no word `mint` (4.1.1, the skel row); `/usr/share/grub/default/grub` of `grub2-common` still has the `GRUB_DISTRIBUTOR` line that Task 6 writes back; `/usr/share/linuxmint/adjustments/15-mint-logos.overwrite` of `mint-artwork` has the 17 destinations of Task 4's file.
- Exit 0; exit 1 with one line per mismatch, `<package> <version> <path>: md5 <md5>, no reference copy` (or the row's own reason); exit 2 when a package could not be fetched or read, so the run is red without an issue.
- **The workflow:** a copy of `cinnamon-patches.yml`, daily at another minute, issue title "Bản gốc của file Mint hoặc Ubuntu đã đổi, CaramOS cần bản tham chiếu mới", the same marker so that an unchanged report adds nothing. The branch's file has no `ref:`; the controller opens a second PR into `main` with the same file and `ref: caramos-1.7-packages` (phase-2-notes 10).

- [ ] **Step 1: Write the failing tests** (fake .debs in a temp folder): `test_every_copy_matches`; `test_changed_file_is_reported` (exit 1, the exact line); `test_new_release_folder_is_enough` (a second folder `22.4/` with the new content → exit 0); `test_word_mint_in_skel_is_reported`, `test_other_grub_line_is_reported`, `test_new_logo_destination_is_reported`; `test_missing_package_is_red_not_an_issue` (exit 2); `test_copies_have_the_recorded_md5` (the table above, on the committed files); `test_every_put_back_has_a_copy`: each target of `debian/*.d/*.originals` and `*.replace` that a CaramOS package puts back has a copy here, `mint-remove-application` excepted (never edited, only diverted).
- [ ] **Step 2: Run and see them fail** (`tools/qa` suite). **Step 3: Add** the copies and the tool. **Step 4: Run** the suite, then the check itself against today's archives → exit 0, its output in the PR.
- [ ] **Step 5: Commit.** `[build] Reference copies of the files CaramOS gives back, compared every day with Mint's and Ubuntu's packages (TC-ID-08)`.

### Task 14: Nothing forgotten (stream F, M)

**Files:** as in "Parallel streams".

- `coverage-2c.tsv`: the table of "Coverage" below. `forms-2c.tsv`: `<path>TAB<sha256>TAB<where>` for every 1.x content of a path that 2c ships, puts back or lists as a leftover, on the 1.5.4 ISOs, 1.5.4.12 and the branch, both editions (the sums named in Tasks 5 to 12). A content that is Mint's or Ubuntu's own, the same as in the package that has the file, is not one of them.
- `coverage_tables.py` (23/12/2026): what this test and 2d's `test_coverage_2d.py` both need, in one place: reading the tables, the lists of leftovers and the known contents, the built packages, and the check of a golden list.
- `golden-allow-2c.txt`: one rule per record of the invisible lines of "Golden differences", in the format of `tools/qa/README.md`; 2e joins it with 2d's. `golden-allow-2c-cinnamon.txt` and `golden-allow-2c-xfce.txt` (23/12/2026): the rules that are true for the image of one edition alone; 2e joins each for that edition only. The records of the bold lines stand at the end of `golden-allow-2c.txt`, as comments.
- `docs/release-process.md`: `caramos-artwork` joins "Các gói khác trên PPA": uploaded only when it changed, Published before `caramos-desktop`; the count of steps stays. In the 1.7.x list, step 3 says that `check-release` also stops for a picture whose source is not confirmed, and step 8 that the tag's build does the same; no step is added.
- `research/file-owners.md`: `tools/qa/file_owners.py` run again for the final list. `plan-phase-2.md`: 2c done. `README.md` of the package: seven packages from two sources, the areas of 2c.

- [ ] **Step 1: Write the failing tests** (`test_coverage_2c.py`, on the six real debs; rows of `caramos-artwork` are checked on the file lists of its tarballs and of `files/`, because building it takes minutes):
  - `test_every_path_has_one_row`: each path of `takeover-paths.txt` outside 2d's area matches exactly one row; each row matches a path or is marked `+`; its task is 1 to 14 or `2e`.
  - `test_rows_are_true`. "Ships it" means a **file or a link** at that path or below it in the list of a .deb; a bare folder does not count (dpkg lists `/usr/share/plymouth/themes` and `/usr/share/linuxmint` too, which are `drop` and `nothing` here). `ship`: a CaramOS .deb ships it; `moved`: the target is, and the old path is in none; `replace`, `put-back`, `line-back`: the area file of some CaramOS package has the line; `override`: the joined override has the schema; `alternative`, `service`, `merge`: the fragment names the target; `drop`, `keep`, `2e`, `nothing`: no CaramOS .deb ships it, where another row does not say `ship` for something below it; `ota`: caramos-ota's does.
  - `test_nothing_unexplained`: every file of the three debs of 2c is the target of a row, below one, or in this list: `usr/share/doc`, `usr/share/lintian`, `usr/share/caramos/{originals,adoption,user-steps,patches}`, `usr/lib/caramos`, `Xsession.d/97caramos-user-steps`.
  - `test_known_contents_are_in_the_table`: each row of `forms-2c.tsv` is in `data/known-checksums.tsv` or is the shipped content. A miss is a gap of the generator: it goes to 2b's stream C through the controller.
  - The golden lists (23/12/2026): every rule has a reason, names a record that `qa_golden.py` can write, is in one of 2c's and 2d's five lists only, and hides neither a record of a bold line nor a file that the packages, `caramos-artwork` with them, ship with the content of 1.x.
  - `test_old_paths_are_listed` (reads D-LEFT, writes nothing): the old path of every `moved`, `override` and `drop` row that a 1.5.4 ISO has as a file of its own is in one of the lists of `data/leftovers/`, or the row is in a short list in the test with its reason; no path of a `keep` row is in any list. Of the `2e` rows, the four files of the English live session are in `60-live-session.txt` all the same, and the test names them one by one: the new ISO has them, a computer that was installed from 1.6.0's does not need them. A difference goes to 2d's list through the controller.
- [ ] **Step 2: Run and see them fail. Step 3: Add** the tables. A row that turns out false is corrected here and in the plan, with the reason in the PR.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test lp-build`, `make -C packages/caramos-artwork test`, `desktop-piuparts`.
- [ ] **Step 5: Record** in `qa-runs/phase-2.md`, section "2c": TC-PKG-06, 07, 11, 14, TC-MS-18, 20, 21, TC-ID-08 with their CI runs, the CI parts of TC-DEF-01, 02, 07..10 and TC-ID-01..03, 06; and for 2e the VM parts ("What this plan leaves to others").
- [ ] **Step 6: Commit.** `[build] caramos-desktop: coverage of every shared path, 1.x contents, records of phase 2c`.

---

## Coverage

Every path of `research/takeover-paths.txt` outside 2d's area, and the paths that list lacks, whose task ends in `+` (most of them are files that only 1.7 has). Tab-separated; `tests/data/coverage-2c.tsv` has the same rows, and a test compares the two. `{a,b}` stands for either, `*` for anything within one folder level, `/**` at the end for a folder and everything below. The third field is the target (paths, a schema, a key, a unit or a package); what comes after a comma and a space is a note. **how:** `ship` at the same path, `moved` to the target, `replace`, `put-back` and `line-back` as in "Interfaces", `override` the schemas in the joined override, `alternative`, `service`, `merge`, `ota` caramos-ota ships it, `2e` stays a step of the ISO build, `keep` not on the new ISO but left on machines in use, `drop` nobody needs it, `nothing` no package touches it. Task 14 corrected rows that the built packages or the 1.5.4 ISOs did not bear out (23/12/2026); its pull request has the reasons.

```tsv
# path	how	target in 1.7, or why not	task
/etc/os-release	nothing	base-files' own link to /usr/lib/os-release	5
/usr/lib/os-release	replace	/etc/caramos/identity/os-release	5
/etc/{lsb-release,issue,issue.net}	replace	/etc/caramos/identity/{lsb-release,issue,issue.net}	5
/etc/linuxmint/info	replace	/etc/caramos/identity/info	5
/etc/caramos-release	nothing	no package ships it: caramos-ota's writer makes it on the machine, called by caramos-branding's postinst	5+
/etc/default/grub	line-back	GRUB_DISTRIBUTOR	6
/etc/default/grub.d/50_linuxmint.cfg	put-back	ubuntu-system-adjustments, hidden at 50_linuxmint.cfg.distrib	6
/etc/default/grub.d/60_caramos-theme.cfg	ship	same path	6
/etc/default/grub.d/60_caramos.cfg	ship	same path, new in 1.7: the name in the boot menu, and Mint's setting for os-prober	6+
/boot/grub/themes/caramos/**	ship	same path	6
/usr/share/plymouth/themes	drop	hook 0200 changed one word of mint-logo.plymouth's description	6
/usr/share/plymouth/themes/mint-logo/mint-logo.plymouth	drop	the same word	6+
/usr/share/plymouth/themes/caramos/**	ship	same path, six files; the rest is deleted	6
/usr/share/plymouth/themes/caramos-khe/**	ota	same path, new in 1.6.0	6+
/usr/share/plymouth/themes/default.plymouth	alternative	/usr/share/plymouth/themes/caramos/caramos.plymouth, priority 300	6
/etc/alternatives/default.plymouth	alternative	/usr/share/plymouth/themes/caramos/caramos.plymouth, priority 300	6
/usr/share/backgrounds/caramos/{animation-*,throbber-*,bullet.png,entry.png,lock.png,plymouth-logo.png,splash.png,watermark.png}	moved	/usr/share/plymouth/themes/caramos/{animation-0001,throbber-0001,bullet,entry,lock}.png, five of them	6
/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf	put-back	mint-artwork	7
/var/lib/lightdm/.config/gtk-3.0/gtk.css	moved	/usr/share/caramos/greeter/gtk.css, linked by tmpfiles.d	7
/usr/lib/tmpfiles.d/caramos-greeter.conf	ship	same path, new in 1.7: makes the link of the line above	7+
/etc/lightdm/slick-greeter.conf	override	x.dm.slick-greeter, but for its font: that is in caramos-ota's zz_caramos-ota.gschema.override	8
/usr/share/backgrounds/caramos	ship	same path, the five wallpapers and default.png	4
/usr/share/backgrounds/caramos/0[1-5]-*	ship	same path	4
/usr/share/backgrounds/caramos/default.png	ship	same path, a link to 03-sage-mist-2k.jpg on both editions	4
/usr/share/backgrounds/caramos/{caramos-dark.png,caramos-light.png,caramos-wallpaper.png,default.jpg,elegant-lotus-drawing-stockcake.jpg,wallpaper.jpg,wallpaper2.png}	keep	not on the new ISO; machines in use keep them	4
/usr/share/backgrounds/CaramOS/**	ship	same path, five links into ../caramos	4
/usr/share/icons/hicolor/*/{apps,places}/{caramos-logo,caramos-logo-symbolic,linuxmint-logo-ring-symbolic,start-here}.{png,svg}	ship	same path, but for two that come another way	4
/usr/share/icons/hicolor/*/apps/mintubiquity.png	2e	live medium only	2e
/usr/share/linuxmint/adjustments/20-caramos.overwrite	ship	same path, new in 1.7: CaramOS's logo over Mint's in every icon theme	4+
/etc/apparmor.d/abstractions/base.d/caramos-branding	ship	same path, new in 1.7: programs may read the linked identity files	5+
/usr/lib/tmpfiles.d/caramos-branding.conf	ship	same path, new in 1.7: Mint's text at the end of the links when /etc comes back alone	5+
/usr/share/pixmaps/{caramos-lockup,caramos-logo-full,caramos-logo-symbolic,caramos,linuxmint-logo-ring-symbolic,start-here}.png	ship	same path	4
/usr/share/pixmaps/caramos-logo.png	ota	same path	4
/usr/share/pixmaps/mintubiquity.png	2e	live medium only	2e
/usr/share/icons/Tela-circle/{scalable,symbolic}/{apps,places}/*	drop	owner, 21/12: they never reached a machine	2
/usr/share/icons/{Tela-circle,Tela-circle-light,Tela-circle-dark}	ship	same path, caramos-artwork	2
/usr/share/icons/{Tela-circle-light,Tela-circle-dark}/symbolic/status/fcitx-lotus-*	ship	same path, caramos-artwork; the light ones land in Tela-circle, where the folder link leads	2
/usr/share/icons/Bibata-Modern-Classic	moved	/usr/share/icons/Bibata-Modern-Classic-CaramOS-base, caramos-artwork	2, 3
/usr/share/icons/Cinnamon-Delight-Icons	keep	not on the new ISO; machines in use keep it	2
/usr/share/fonts/truetype/be-vietnam-pro	ship	same path, caramos-artwork	2
/usr/share/themes/Cinnamon-Delight	ship	same path, caramos-artwork	2
/usr/share/themes/Cinnamon-Delight/{gtk-3.0/gtk.css,cinnamon/cinnamon.css}	ship	same path, caramos-artwork: one copy for both editions	2
/usr/share/themes/CaramOS-Light/**	keep	not on the new ISO; machines in use keep it	2
/usr/share/glib-2.0/schemas/99_caramos.gschema.override	override	{apps.light-locker,org.blueman.general,org.cinnamon,org.cinnamon.desktop.background,org.cinnamon.desktop.interface,org.cinnamon.desktop.wm.preferences,org.cinnamon.theme,org.gnome.desktop.background,org.gnome.desktop.interface,org.gnome.desktop.wm.preferences,org.mate.background,org.mate.interface,org.nemo.window-state,x.dm.slick-greeter}, what else it set is 2d's or was never in force	8
/usr/share/glib-2.0/schemas/mint-artwork.gschema.override	nothing	no longer edited; zz_caramos wins	8
/etc/dconf/db/local.d/00-caramos-theme	override	{org.cinnamon,org.cinnamon.theme,org.cinnamon.desktop.interface,org.cinnamon.desktop.wm.preferences,org.gnome.desktop.interface,org.gnome.desktop.wm.preferences}, its values are the schemas' defaults now	8
/usr/share/glib-2.0/schemas/zz_caramos.gschema.override	ship	same path, new in 1.7: joined from the fragments in gschema/	8+
/etc/dconf/profile/user	ship	same path	8
/etc/apt/{keyrings/fcitx5-lotus.gpg,sources.list.d/fcitx5-lotus.list}	ship	same path	9
/etc/X11/Xsession.d/98caramos-input-method	ship	same path, new in 1.7: the input method of an account converted from Linux Mint	9+
/etc/profile.d/caramos-fcitx5.sh	ship	same path	9
/etc/skel/.config/environment.d/90-fcitx5-lotus.conf	ship	same path	9
/etc/skel/.config/fcitx5/{config,profile,conf/lotus.conf}	ship	same path	9
/etc/skel/.xinputrc	ship	same path	9
/etc/xdg/autostart/{org.fcitx.Fcitx5,caramos-fcitx5-lotus-enable}.desktop	ship	same path	9
/etc/xdg/fcitx5/conf/classicui.conf	ship	same path	9
/usr/local/bin/caramos-fcitx5-lotus-enable	moved	/usr/libexec/caramos/caramos-fcitx5-lotus-enable	9
/usr/local/sbin/caramos-fcitx5-lotus-system-enable	moved	/usr/libexec/caramos/caramos-fcitx5-lotus-system-enable	9
/etc/systemd/system/{caramos-fcitx5-lotus-system-enable.service,multi-user.target.wants/caramos-fcitx5-lotus-system-enable.service}	moved	/usr/lib/systemd/system/caramos-fcitx5-lotus-system-enable.service	9
/etc/systemd/system/fcitx5-lotus-server@.service	drop	nothing ever wrote it	9
/etc/xdg/autostart/{ibus,ibus-daemon,caramos-fcitx5-state-sync}.desktop	drop	on no image	9
/etc/xdg/autostart-disabled/**	drop	on no image	9
/usr/local/bin/{caramos-fcitx5-debug,caramos-fcitx5-state-sync,caramos-fcitx5-switch}	drop	v1_0_9 only deletes them	9
/etc/systemd/zram-generator.conf	put-back	systemd-zram-generator	10
/usr/lib/systemd/zram-generator.conf.d/00-caramos.conf	ship	same path, new in 1.7: CaramOS's values of the line above	10+
/etc/systemd/system/earlyoom.service.d/caramos.conf	moved	/usr/lib/systemd/system/earlyoom.service.d/caramos.conf	10
/etc/systemd/system/*.wants	service	{cups-browsed.service,kerneloops.service,fwupd-refresh.timer,ModemManager.service}, the last on Xfce	10+
/etc/firefox/policies/policies.json	merge	/usr/share/caramos/firefox/policies.json, three entries	11
/usr/libexec/caramos/firefox-policies	ship	same path, new in 1.7: merges and takes back the entries	11+
/usr/share/caramos/firefox/policies.json	ship	same path, new in 1.7: the entries	11+
/usr/bin/mint-remove-application{,.distrib}	replace	/usr/libexec/caramos/mint-remove-application	12
/usr/local/share/applications/{mintupdate,mintinstall,org.fcitx.Fcitx5,org.fcitx.fcitx5-migrator,kbd-layout-viewer5}.desktop	moved	/usr/share/{cinnamon,cinnamon2d,xfce4}/applications/{mintupdate,mintinstall,org.fcitx.Fcitx5,org.fcitx.fcitx5-migrator,kbd-layout-viewer5}.desktop	12
/usr/share/{cinnamon,cinnamon2d}/applications/**	ship	same path, six hidden entries; from 2.0 also Input method, found by more words	12
/usr/share/cinnamon2d	ship	same path, the folder of the line above	12
/usr/share/xfce4/applications/mintwelcome.desktop	ship	same path, new in 1.7: the sixth hidden entry on Xfce	12+
/usr/share/xfce4/applications/mintlocale-im.desktop	ship	same path, new in 2.0: Input method found by the words people know (unikey, ibus), on Cinnamon by the row above	12+
/usr/local/libexec/{caramos-blueman-applet,caramos-evolution-alarm-notify}	moved	/usr/libexec/caramos/{caramos-blueman-applet,caramos-evolution-alarm-notify}	12
/usr/local/share/dbus-1/services/org.flameshot.Flameshot.service	drop	no other place for it; about 2 MiB while Flameshot runs	12
/usr/share/nemo/actions/{copy-path-to-clipboard@claudiux,create-desktop-shortcut@anaximeno,send-with-kdeconnect@rcalixte}/**	ship	same path, without their sources of translations	12
/usr/share/nemo/actions/{copy-path-to-clipboard@claudiux,create-desktop-shortcut@anaximeno,send-with-kdeconnect@rcalixte}.nemo_action	ship	same path	12
/usr/share/locale/*/LC_MESSAGES/create-desktop-shortcut@anaximeno.mo	ship	same path, new in 1.7: every new home had them	12+
/usr/share/applications/nemo.desktop	drop	Cinnamon and Xfce match the window by its name	12
/etc/skel/Desktop	ship	same path, two launchers	12
/etc/skel/Desktop/{nemo,caramos-app-center}.desktop	ship	same path	12
/etc/skel/Desktop/{google-chrome,mintinstall,wps-office-prometheus,zalo}.desktop	drop	on no 1.5.4 ISO any more	12
/etc/skel/.config/mimeapps.list	ship	same path	12
/etc/skel/.linuxmint/mintwelcome/norun.flag	ship	same path	12
/etc/X11/Xsession.d/60caramos-prime-gtk-visuals	ship	same path	12
/etc/X11/Xsession.d/69caramos-restore-input-method	ship	same path, new in 1.7: before im-config, for an account that asked for Linux Mint's look	12+
/etc/X11/Xsession.d/55caramos-desktop-session	ship	same path, new in 1.7: the desktop of a session without its name (xrdp)	12+
/usr/bin/caramos-restore-mint-look	ship	same path, new in 1.7: Linux Mint's look back for an account that was converted	12+
/usr/bin/mintupgrade	replace	/usr/libexec/caramos/mintupgrade, new in 1.7: Linux Mint's upgrade tool only says why not to use it	12+
/usr/bin/caramos-screenshot-area	ship	same path, new in 1.7: Super+Shift+S, also with the Flameshot from Flathub	12+
/etc/apt/preferences.d/caramos-mintupgrade	ship	same path, new in 1.7: apt does not install that tool	12+
/etc/skel/{.icons,.themes}/.gitkeep	drop	empty	12
/etc/skel/.config/dconf/user	drop	the hook only deletes it	12
/etc/skel/{.bashrc,.profile}	nothing	never changed	12
/usr/share/linuxmint	nothing	Mint's texts stay Mint's; 2d patches mintreport's logo and the name in its system row	12
/usr/share/linuxmint/locale/*/LC_MESSAGES/mintwelcome.mo	nothing	Mint's texts stay Mint's	12+
/usr/share/linuxmint/{mintchat,mintdrivers,mintsources,mintupdate,mintwelcome}/**	nothing	Mint's texts stay Mint's	12+
/usr/lib/linuxmint	nothing	Mint's texts stay Mint's	12
/usr/lib/linuxmint/{mintdrivers,mintSources,mintUpdate,mintwelcome,mintreport}/*.py	nothing	Mint's texts stay Mint's, but for 2d's two lines in mintreport's app.py	12+
/etc/xdg/autostart/mintWelcome.desktop	drop	no such file on Mint 22.3	12
/etc/profile.d/caramos-fetch.sh	keep	not on the new ISO; machines in use keep it	12
/usr/local/bin/neofetch	keep	not on the new ISO; machines in use keep it	12
/usr/share/caramos	ship	same path, CaramOS's own files; neofetch's logo is not one of them any more	12
/usr/share/caramos/{ascii-logo-color.ansi,ascii-logo.txt}	keep	neofetch's logo, on machines in use	12
/usr/local/bin/Zalo.AppImage	drop	the App Center installs Zalo	12
/usr/share/applications/zalo.desktop	drop	the App Center installs Zalo	12
/usr/share/distro-info/{ubuntu,debian}.csv	drop	the sed changes nothing on 22.3	12
/etc/caramos-customized	drop	a build stamp nobody reads	12
/usr/share/{backgrounds/caramos,caramos,pixmaps}/.gitkeep	drop	empty	4
/etc/veyon/keys	nothing	no package touches it: caramos-ota's Phòng máy makes the keys on the machine	12
/etc/caramos-app-center/**	2e	in a package it would open the app picker on every handed-over machine	2e
/etc/{hostname,hosts,localtime,timezone,locale.gen,locale.conf}	2e	live image and installer	2e
/etc/default/locale	2e	live image and installer	2e
/usr/lib/caramos	2e	the folder of the two files below; caramos-settings-common has the runner of the user steps there	2e
/usr/lib/caramos/{live-english,typing-off.sh}	2e	the live session in English; the handover deletes what a 1.6.0 ISO left on the computer	2e
/{usr/lib/systemd/system,etc/systemd/system/multi-user.target.wants}/caramos-live-english.service	2e	the live session in English; the handover deletes what a 1.6.0 ISO left on the computer	2e
/usr/lib/ubiquity/target-config/{50caramos_root_label,60caramos_language}	2e	installer	2e
/usr/share/applications/ubiquity.desktop	2e	installer	2e
/usr/share/ubiquity-slideshow/**	2e	installer	2e
/usr/share/{package-data-downloads,package-data-downloads.disabled}	2e	empty on Mint 22.3	2e
```

**How a reviewer checks this without reading it line by line,** from the top of the repository, before Task 14 exists:

```bash
python3 -I - <<'EOF'
import re
base = "docs/caramos-1.7-packages/"
plan = open(base + "plan-phase-2c.md", encoding="utf-8").read()
rows = [l.split("\t") for l in re.search(r"```tsv\n(.*?)```", plan, re.S)[1].splitlines() if l[0] != "#"]
new = {r[0] for r in rows if r[3].endswith("+")}  # paths that the list lacks
rows = [r[:3] + [r[3].rstrip("+")] for r in rows]
# 2d's area (plan-phase-2d.md, AREA); three paths of it are in both tables, because 2c ships what is in them.
area = re.compile(r"^/etc/(X11/Xsession\.d/61|dconf/db/local\.d/(01|02|03|90)|skel/\.(config/(autostart|cinnamon)|local/share/locale)|xdg/(autostart/caramos-theme|caramos-xfce|xdg-cinnamon|xfce4))|^/usr/(bin/caramos-theme-apply|lib/linuxmint/mintreport|local/share/applications/thunar|share/(cinnamon|gnome-background-properties|gvfs|linuxmint/mintreport|nemo/actions/change-background|xfce4))")
both = {"/usr/share/cinnamon/applications", "/usr/share/cinnamon2d", "/usr/share/cinnamon2d/applications"}
def spread(p):  # a{b,c}d -> abd, acd
    m = re.search(r"\{([^{}]*,[^{}]*)\}", p)
    return [q for o in m[1].split(",") for q in spread(p[:m.start()] + o + p[m.end():])] if m else [p]
def rx(p):
    deep = p.endswith("/**")
    p = "|".join(re.escape(q).replace(r"\*", "[^/]*").replace(r"\[1\-5\]", "[1-5]") for q in spread(p[:-3] if deep else p))
    return re.compile("(?:" + p + ")" + ("(/.*)?" if deep else "") + "$")
rules = [(rx(r[0]), r) for r in rows]
take = [l.split("  #")[0].strip() for l in open(base + "research/takeover-paths.txt", encoding="utf-8") if l[0] == "/"]
mine = [p for p in take if p in both or not area.search(p)]
for p in mine:
    hits = [r[0] for x, r in rules if x.match(p)]
    if len(hits) != 1: print("path:", p, hits)
unused = {r[0] for x, r in rules if not any(x.match(p) for p in mine)}
print(len(take), "paths,", len(mine), "of 2c,", len(rows), "rows; without a listed path and not marked +, or the other way round:", sorted(unused ^ new))
text = dict(re.findall(r"^### Task (\d+):(.*?)(?=^### Task |^## )", plan, re.S | re.M))
text = {n: t + " ".join(q for s in re.findall(r"`([^`\n]*\{[^`\n]*)`", t) for q in spread(s)) for n, t in text.items()}
def named(r):  # the section of the row's task has the path or its target, by the last two names or a long last one
    wanted = []
    for p in spread(r[0]) + (spread(r[2].split(", ")[0].split(" ")[0]) if r[2][0] == "/" else []):
        last = re.sub(r"(/\*\*|/\*)$", "", p).strip("/").split("/")
        wanted += ["/".join(last[-2:])] + [n for n in last[-1:] if re.search("[.@-]", n) and "*" not in n and len(n) > 9]
    return any(w in text[t] for t in r[3].split(", ") for w in wanted)
bad = [r[0] for r in rows if len(r) < 4 or r[3] != "2e" and not all(t in text for t in r[3].split(", "))]
print("rows without a task of this plan:", bad)
print("rows whose task does not name them:", [(r[0], r[3]) for r in rows if r[0] not in bad and r[3] != "2e"
      and r[1] not in ("drop", "keep", "nothing", "ota") and not named(r)])
EOF
```

It prints no `path:` line and three empty lists, whatever the length of `takeover-paths.txt`: it reads the file, and no number is expected. The counts in its first line are for the reader (23/12/2026, with 1.6.0's paths and Task 14's corrections: 515 paths, 419 of 2c, 115 rows). The last list is what notices a wrong task number: with each of the 67 rows that ask for work moved to each other task in turn, it reports 837 of the 870 moves; the rest are tasks that do speak of the same path. The other paths are in `plan-phase-2d.md`, whose own check counts the three shared ones too. From Task 14 on, `test_coverage_2c.py` does the same in CI and compares the table with the built packages in both directions.

## What each task gives the handover (4b)

| | From | What 4b does |
|---|---|---|
| Known contents | 2b's `data/known-checksums.tsv`; `forms-2c.tsv` (Task 14) is the check that it is complete for 2c's paths | adopts and deletes by it |
| Old paths to delete | `data/leftovers/{20-boot,30-greeter,30-defaults,35-input-method,40-system,50-menu}.txt`, written by 2d's Task 12 | deletes by checksum, each file only when the package that takes its place is installed and configured, then the empty folders; then `glib-compile-schemas`, `dconf update` and `systemctl daemon-reload`, and `update-initramfs -u` because of the boot pictures |
| Old programs that a kept file still names | `/usr/local/libexec/caramos-blueman-applet`, `/usr/local/libexec/caramos-evolution-alarm-notify`, `/usr/local/bin/caramos-fcitx5-lotus-enable`, `/usr/local/sbin/caramos-fcitx5-lotus-system-enable` | after the other files: deletes each only when no file under `/etc/xdg` or `/etc/systemd/system`, and no login entry of an account (`~/.config/autostart`), names it any more. An entry somebody edited is kept with its old `Exec`; without the program, Vietnamese typing, the Bluetooth icon or the reminders would not start there |
| A boot command that fails | Task 6: `caramos-branding` is configured all the same and tries again at its next version | treats its own `update-initramfs -u` in the same way: a failure is logged with its cause, the step goes on and counts as applied, neither failed nor pending |
| Time | `caramos-artwork`: 19,643 files and 26,811 links, 39 to 45 seconds on a busy machine with an NVMe disk; Task 2 measures it at a hard disk's speed | counts it in the 40 minutes its unit at start-up may take, and in what the screen says meanwhile |
| Never delete | the `keep` rows of the coverage table: old wallpapers, `Cinnamon-Delight-Icons`, `CaramOS-Light`, neofetch's wrapper and logo | leaves them |
| Left behind on purpose | `/usr/share/themes/Cinnamon-Delight/{.git,.gitignore,README.md}` and `cinnamon/cinnamon.css.caramos-dock-shell-backup` (about 0.5 MB), `Cinnamon-Delight-Icons/.git` (3.4 MB): their contents are in no table | nothing |
| Files of Mint still in their edited form | `mint-artwork.gschema.override` (`zz_caramos` wins over it either way), and the texts of v1_0_2 in mintwelcome, mintdrivers, mintsources, mintupdate, mintreport's reports | may reinstall `mint-artwork` with the packages 2b and 2d name; the texts come back as Mint writes them at Mint's next update |
| Services | nothing: the migrations' state stays (Task 10) | — |
| A 1.x machine's pointer, icons, theme | same bytes at the same paths (Task 2) | — |

## Golden differences

What differs on the new ISO from an ISO built from `main` the old way (TC-ISO-04). **Bold** lines can be seen by a person and go to the owner with 2e's list; the others are for `golden-allow-2c.txt`, and those that are true for the image of one edition alone for `golden-allow-2c-cinnamon.txt` or `golden-allow-2c-xfce.txt`. Task 14 compared the 1.6.0 ISOs with Mint's files and the built packages, record by record (23/12/2026), and corrected lines 6, 7, 11, 12, 14 and added 17 by what it found.

1. **CaramOS's logo stays CaramOS's.** Today `mint-adjust.py` puts Mint's logo over CaramOS's `start-here` icon at the first boot of every machine; now the CaramOS logo stays, in every icon theme.
2. **Mint's own tools say "Linux Mint" again** in Driver Manager, Software Sources and Update Manager (System Reports says "CaramOS 1.7.0" in its operating system line, 2d's Task 4), and **"Màn hình chào mừng" is no longer in the menu.**
3. **`neofetch` shows no CaramOS logo any more.** `fastfetch` does.
4. **The lists of themes:** no `CaramOS-Light`, no icon set `Cinnamon-Delight-Icons`; the list of pointers has one more name, `Bibata-Modern-Classic-CaramOS-base`, and `Bibata-Modern-Classic` is Mint's drawing.
5. **Startup Applications** no longer lists a switched-off Flameshot (with 2d). A Flameshot that stays open after a copy uses about 2 MiB more.
6. The boot screen's folder has 6 files instead of 78, every initrd is about 3.6 MB smaller; `/usr/share/backgrounds/caramos` has the five wallpapers and `default.png`, and both editions have the same layout. **The seven older wallpapers are no longer in that folder** (`caramos-dark.png`, `caramos-light.png`, `caramos-wallpaper.png`, `default.jpg`, `elegant-lotus-drawing-stockcake.jpg`, `wallpaper.jpg`, `wallpaper2.png`). Xfce's window for the wallpaper shows the pictures of the folder that the wallpaper is in, so it shows fewer; machines in use keep the files.
7. `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net`, `/etc/linuxmint/info` are links into `/etc/caramos/identity/`, with Mint's files next to them as `*.distrib`. Their content is the same. AppArmor's `abstractions/base.d/caramos-branding` is new: it lets confined programs read the folder behind the links.
8. Mint's files are Mint's again: `/etc/default/grub`, `50_linuxmint.cfg`, `99_linuxmint.conf`, `zram-generator.conf`, `mint-artwork.gschema.override`, `nemo.desktop`, `mint-logo.plymouth`. New next to them: `60_caramos.cfg`, `zram-generator.conf.d/00-caramos.conf`.
9. `/etc/lightdm/slick-greeter.conf`, `99_caramos.gschema.override` and dconf `00-caramos-theme` are gone; the same values come from `zz_caramos.gschema.override`, but for the login screen's font: `Be Vietnam Pro 11` comes from caramos-ota's `zz_caramos-ota.gschema.override`, as it does today for whoever has no `slick-greeter.conf`. The login screen's css is a link. **On the login screen the names of the other accounts are white in a dark box**, where they were dark without one (Task 7).
10. Nothing of CaramOS in `/usr/local`: programs in `/usr/libexec/caramos`, hidden menu entries in the sessions' folders, the Lotus unit and earlyoom's drop-in in `/usr/lib/systemd/system`. `mint-remove-application` is diverted by a package, not `LOCAL`.
11. **`Tela-circle/symbolic/status`:** the Lotus typing icons come from `caramos-artwork`; their links are written relative now, with the same targets. In 14 folders of `Tela-circle` and `Tela-circle-dark`, 94 links of `actions`, `apps`, `categories`, `devices` and `mimetypes` lose a `./` at the beginning, with the same targets. The icon caches are made when the package is installed.
12. The 1.5.4 ISOs carry `.git` folders inside `Cinnamon-Delight` (452 KB) and `Cinnamon-Delight-Icons` (3.4 MB), a backup of `cinnamon.css` and a `README.md`; the package has none of them (the 1.6.0 ISOs have no `.git` folders either). `Cinnamon-Delight` is one copy for both editions: Cinnamon's `gtk.css` gains one import, Xfce's `cinnamon.css` the dock block, neither of which that edition uses.
13. CaramOS's logo in sizes below 512 px is drawn at its size, not scaled down from the 512 px file.
14. New homes have no empty `.config/cinnamon`, `.icons`, `.themes`; the translations of "Create a desktop shortcut" are in `/usr/share/locale`; of the three actions of Files, the `po` folders, the `.nemo_action.in` files and the second copies of the `.nemo_action` files are gone (nothing reads them); of "Create a desktop shortcut", `text.py` looks for the translations in the new place, and `aui.py` and `helpers.py` are no longer executable; the App Center's launcher has its own icon. The list of default apps names Firefox, Celluloid and the text editor as they are called; **installing Chrome no longer makes it the browser of every new account**; **"Copy path" gives every file name whole, one or several files, one line each** (Task 12).
15. `/var/lib/caramos/` has three small state files (`boot-files`, `firefox-policies`, `units-switched-off`). On Xfce the system's dconf database is there and empty.
16. `/etc/caramos-customized` is gone. `dpkg -S` names a CaramOS package for the Lotus source, the fonts, the icons and the theme.
17. New, for machines in use and for the packages' own work: `/etc/X11/Xsession.d/97caramos-user-steps` with its runner, `/etc/X11/Xsession.d/98caramos-input-method` (phase 3, Task 7: the input method of an account converted from Linux Mint), `/etc/X11/Xsession.d/69caramos-restore-input-method` and `/usr/bin/caramos-restore-mint-look` (phase 3, Task 8: Linux Mint's look back for such an account), `/etc/X11/Xsession.d/55caramos-desktop-session` (phase 3, Task 11b: the desktop of a session that xrdp starts without its name), the folders `adoption`, `firefox` and `user-steps` in `/usr/share/caramos`, `20-caramos.overwrite` of Mint's logo program, and in each home the state file of the user steps.

Seen on a real computer that came from 1.5.4.12 (22/12/2026), and no part of this comparison: `dpkg --verify` has one new line, `missing /usr/share/cinnamon-background-properties/linuxmint.xml.distrib`. CaramOS 1.x deleted that file of Mint there, and now it is missing under the name that the diversion of `caramos-settings-cinnamon` gives it. Nobody misses it: it lists Mint's wallpapers, and the package hides that list. A new ISO has the file.

The services switched off, the menu's contents and every other default setting are those of an ISO built from `main` today; a difference there is a fault.

## Decisions taken in this plan

- **The pictures of the old overlay are not deleted anywhere**, only no longer shipped; the 66 boot frames are.
- **No `99_zz-caramos.conf`** for lightdm-gtk-greeter, which design 4.1.1 asked for: nothing on either edition reads that folder, so a drop-in there would only look like a setting (design and TC-MS-18 changed).
- **`20-caramos.overwrite` and the trigger on `/usr/share/icons` are branding's**, next to the logos they are about, not common's.
- **No preset file for the services:** Debian's `deb-systemd-helper` does not read presets, and the image's own packages have already enabled the units.
- **State files decide what a script does once, not `$2`.** dpkg gives `configure` an empty version only the very first time; after a removal it gives the old one, and then a version test skips what the removal has undone. `lt-nl`, which an earlier text used, is wrong even for the first time.
- **A person's settings count, not only their file.** Where CaramOS adds a drop-in next to a file of another package, the test looks at the values in force (zram, Task 10). The name in the boot menu is the one exception, on purpose: `60_caramos.cfg` sets it whatever the files before it say. A name in `/etc/default/grub` never counted, because Mint's `50_linuxmint.cfg` comes after it; a name somebody wrote into that file of Mint's stays there and stops counting (the file is hidden from GRUB since 23/12/2026). A condition ("only when the name is still Ubuntu") would keep it, but then the first change of that word by Mint would rename the boot entry and the EFI folder of every machine. The comment in our file says that an own name goes into our file itself, not into a second one.
- **The dconf profile stays common** although only the Cinnamon package ships a keyfile: labs may have their own in `local.d`, on Xfce too.
- **`caramos-artwork` is not stamped `~test`.** Its number names its content, so a VM installed from a branch ISO and the release have the same package. 4.8's rule keeps covering caramos-ota and `caramos-desktop`.
- **`nemo.desktop` is not shadowed for `StartupWMClass=Nemo`:** Cinnamon's window list and Docklike find Files by its window name. 2e looks at it on a VM; if the icon is missing there, a seventh entry in Task 12's folders brings it back.

## What this plan leaves to others

- **2b:** the interfaces of the table; the contents of `forms-2c.tsv` in `known-checksums.tsv`.
- **2d:** the leftovers lists of 2c, in its Task 12; `50-cinnamon.override`, `60-xfce.override` with a table each in `tests/data/effective-defaults/`; the mintreport patches in `caramos-settings-common.d`; `/etc/skel/.config/autostart/mintreport.desktop`; the reference copy of the window list's settings file, with no row in Task 13's daily check.
- **2e:** builds and installs `caramos-artwork` first; installs without `Recommends` (the frontends would bring the Chinese dictionaries), then every package that a `.recommends` file of the metas or of `caramos-settings-common` names (the apps, `earlyoom`, `systemd-zram-generator`), `caramos-app-center` from its .deb, and compares the package list with today's ISO (hw-probe, for one, brings smartmontools); marks `fcitx5` as installed by hand (20261215120000); keeps `/etc/caramos-app-center/first-run`, `mintubiquity*`, the slideshow, locale and time zone as image steps; runs `dconf update` and the icon caches once in the image; deletes the overlay, the hooks' parts and `config/{package-lists,archives}`, which no script reads; moves the checks of `scripts/customize.sh:95-98` to the new paths. On VMs: TC-DEF-01, 02, 07..10, TC-ID-01..04, 06, TC-PKG-09, the boot screen and the login screen by eye, on a UEFI and a dual-boot install too (their `/etc/default/grub` is only computed so far).
- **At the merge of 1.6.0** (whoever merges `main`): caramos-ota's `caramos-khe` becomes the default boot screen through a migration, which a package-built system does not run. `20-boot.postinst` then registers `/usr/share/plymouth/themes/caramos-khe/caramos-khe.plymouth` at 310 when it exists, `prerm` removes it, and the state file `boot-files` covers that folder too. Looks writes `slick-greeter.conf`: nothing to do, the file wins over the schema.
- **4a:** `caramos-artwork` in the per-release list of PPA packages; its upload to the main PPA before `caramos-desktop`; `tools/unconfirmed_copyright.py` as the first thing the upload commands of both packages run; the confirmed sources of the six pictures before the release.
- **4b:** the table above.

## Cần anh quyết

Sáu mục đầu đã làm theo phương án tôi khuyên, để không ai phải chờ. Anh chọn khác thì sửa theo cột cuối. Riêng mục 6 phải có câu trả lời của anh trước ngày phát hành 1.7.0, vì bước dựng bản phát hành sẽ tự dừng khi còn hình chưa rõ nguồn.

| Việc | Các cách | Đã chọn, vì sao | Nếu anh chọn khác |
|---|---|---|---|
| **1. Icon, theme, font và con trỏ để ở gói nào?** Có hơn 46.000 file nhỏ, tải khoảng 6 MB. | **A.** Gói riêng `caramos-artwork`, có số phiên bản riêng. **B.** Để chung trong `caramos-branding`. | **A.** Để chung thì bản CaramOS nào ra máy cũng phải ghi lại hết các file đó: thử trên máy mình mất khoảng 40 giây, máy phòng lab dùng ổ cứng thường có thể lâu hơn nhiều. | **B:** chép nội dung việc 2 vào `caramos-branding`, bỏ việc 3. |
| **2. Giấy phép bộ icon Tela.** Tác giả để GPL-3, rồi ngày 30/7/2023 xóa file giấy phép khỏi kho. Bản mình đang dùng có sau ngày đó. | **A.** Giữ bản đang dùng, ghi GPL-3 kèm đúng câu chuyện này. **B.** Lùi về bản cuối còn file giấy phép, mất vài icon mới. **C.** Đổi bộ icon khác. | **A.** Máy đang dùng không đổi gì. Chưa ai nhắn tác giả; anh đồng ý thì tôi soạn sẵn một tin hỏi để anh gửi. | **B, C:** đổi một dòng nguồn ở việc 2 rồi dựng lại; C thì giao diện đổi, phải xem lại cả hai bản. |
| **3. Chữ "Linux Mint" trong công cụ của Mint** (Trình quản lý driver, Nguồn phần mềm, Báo cáo hệ thống…). Từ bản 1.0.2 mình sửa thẳng khoảng 125 file, Mint cập nhật công cụ nào thì chữ của công cụ đó lại trở về như cũ. | **A.** Thôi sửa, và ẩn "Màn hình chào mừng" khỏi menu. **B.** Thôi sửa, để nguyên màn hình đó. **C.** Vá lại sau mỗi lần Mint cập nhật. | **A.** Thiết kế mới không cho sửa file của gói khác, và màn hình chào là nơi nhắc "Linux Mint" nhiều nhất. | **B:** bỏ một mục ở việc 12. **C:** thêm bản vá cho 16 file mã và giao diện cùng 109 file bản dịch, phải theo dõi mãi. |
| **4. Con trỏ chuột.** CaramOS dùng Bibata 2.0.6; bản Bibata của Mint vẽ hơi khác và thiếu cỡ 16, 20. | **A.** Giữ con trỏ hiện tại dưới tên riêng của CaramOS. **B.** Dùng bản của Mint. | **A.** Con trỏ không đổi. Danh sách con trỏ có thêm một tên. | **B:** bỏ một phần của việc 2, nhẹ hơn khoảng 1,6 MB. |
| **5. Bộ icon Cinnamon-Delight-Icons và theme CaramOS-Light**, có sẵn nhưng CaramOS không dùng làm mặc định. | **A.** Bỏ khỏi ISO mới, máy đang dùng vẫn giữ. **B.** Giữ cả hai. | **A.** Hơn 9.000 file mà hầu như không ai chọn. | **B:** thêm hai bộ vào việc 2. |
| **6. Nguồn của sáu hình:** năm hình nền (Paper Dawn, Indigo Night, Sage Mist, Terracotta Cutout, Glass Aurora) và hình hoa sen lấy từ StockCake trong menu khởi động từ USB. Git chỉ cho biết anh đưa năm hình nền vào ngày 6/8/2026, không ghi ai vẽ hay giấy phép gì. **Thêm ngày 23/12:** hai thứ nữa cũng chưa ghi ai làm và giấy phép gì, nên cũng chặn bản phát hành: hình nền của các slide trong trình cài đặt (`bg.png`), và tám hình quả khế của nút Start trong Tùy biến, có từ 1.6.0. Hình nền slide và ba trong tám hình quả khế có dấu cho biết được tạo bằng AI của Google. | **A.** Anh cho biết nguồn, tôi ghi vào file giấy phép. **B.** Thay bằng hình CaramOS tự làm. | Tạm ghi "chưa xác nhận" và vẫn dùng. Bản thử dựng được. Bản phát hành thì không: lệnh kiểm trước khi gắn tag dừng lại, và nếu ai bỏ qua lệnh đó thì bản dựng ISO của tag cũng dừng, trước khi tải lên đâu cả. | **B:** thay năm file ở việc 4, và hình nền menu USB trong `assets/grub/`. |
| **7. `neofetch` hết logo CaramOS.** Hôm nay một script riêng trong `/usr/local/bin` vẽ logo; gói `.deb` không được đặt file ở đó. | **A.** Bỏ script; `fastfetch` vẫn có logo CaramOS. **B.** Thay `neofetch` của Ubuntu bằng script của mình, theo cách đã làm với nút Gỡ cài đặt. | **A.** `neofetch` đã ngừng phát triển, và CaramOS cài sẵn `fastfetch`. Máy đang dùng vẫn giữ script cũ. | **B:** thêm một dòng `replace` và ba file ở việc 12. |
