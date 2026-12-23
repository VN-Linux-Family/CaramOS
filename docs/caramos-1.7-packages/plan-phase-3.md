# CaramOS 1.7 packages, phase 3 (a plain Linux Mint 22.x computer becomes CaramOS): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each in its own worktree.

**Tóm tắt cho anh.** Phần này làm gói `caramos-convert`: người đang dùng Linux Mint 22 tải một file về, bấm mở, nhập mật khẩu một lần, máy của họ thành CaramOS. Có 16 việc.

- **Chưa bấm "Bắt đầu" thì máy chưa đổi gì.** Bấm mở file xong, một cửa sổ hiện ra: máy sẽ đổi những gì, giữ lại những gì, phải tải bao nhiêu, lấy lại Mint bằng cách nào.
- **Giữ nguyên** tài liệu, app đang có, kho phần mềm riêng và Flatpak. Giao diện của mọi tài khoản đổi sang CaramOS, cài đặt cũ được cất lại.
- **Mọi tài khoản trên máy được xem trước khi hỏi.** Tệp bị khóa, ổ hết chỗ, thư mục không thuộc về tài khoản: cửa sổ nêu tên tài khoản và chỗ vướng, sửa xong mới cho bắt đầu.
- **Bộ gõ tiếng Việt cũng đổi sang Lotus.** Máy đang dùng Bamboo hay Unikey thì cửa sổ nói rõ trước khi đổi.
- **Kiểm trước, tải đủ, rồi mới cài.** Mất mạng lúc đang tải thì máy vẫn là Mint như cũ. Mất điện lúc đang cài thì lần bật sau máy tự làm nốt, không cần mạng, rồi tự khởi động lại một lần.
- **Chạy thử trước, rồi mới làm thật.** Tải xong, chương trình làm trọn việc chuyển trên một bản sao của chính máy đó. Có gì không ổn thì dừng, nói rõ vướng ở đâu, máy vẫn là Mint như cũ. Ổn hết thì máy tự chuyển thật.
- **Mint 22, 22.1, 22.2** được nâng lên 22.3 trước, theo đúng các bước của Mint, nên phải tải nhiều hơn. Mint MATE, LMDE, Mint 21 và Mint 27 bị từ chối, máy không đổi gì.
- **Quay lại:** có lệnh trả giao diện Mint cho từng tài khoản, bộ gõ cũ cũng trở lại. Muốn cả máy về như cũ thì dùng bản sao lưu Timeshift, chương trình sẽ hỏi để tạo trước khi đổi.

Việc đầu làm được ngay, các việc sau nối tiếp nhau. Hai việc phải chờ phần khác của 1.7 xong, và chạy thử trên máy ảo phải chờ có ISO mới. **Chỉ đưa cho người dùng sau bản 1.7.0 và khi anh đồng ý.** Các chỗ tôi đã chọn thay anh nằm ở "Cần anh quyết" cuối file.

**Goal:** One small package, `caramos-convert`, turns a Mint 22.0 to 22.3 computer (Cinnamon or Xfce) into CaramOS 1.7 after one password and one "yes", survives a cut at any moment, and leaves a way back.

**Architecture:** The package holds a root engine, started by a systemd unit after dpkg is free, and a GTK 3 window that the engine starts as the logged-in person, in a unit of its own, and talks to through a pipe. The engine prepares everything in a private apt view (own sources, lists and cache folder), so `/etc` and apt's own state stay untouched until the person says yes and every file is downloaded. From then on a journal, `/var/lib/caramos/converting`, says how far it is; a boot unit finishes a cut conversion from the cache and restarts the computer once. The accounts are changed by 2b's step runner at their first login after the restart, never by root.

**Tech Stack:** Python 3.12 (stdlib, `python3-gi` with GTK 3, `python3-apt` for one read-only list), POSIX sh for the maintainer scripts, systemd units, debhelper-compat 13; tests with `unittest` and 2b's harness (`FakeRoot`, `fakepkg`).

**Spec:** `design.md` 4.6, and 4.1 to 4.1.3, 4.3, 4.5, 4.8, M4, Q1, phase 3; `qa.md` M4, 2.3, 5.2 (TC-MS-22), 5.6 (TC-RUN-11, 12), 5.8 (TC-OTA-09), 5.11 (CONV), 5.17 (TC-BOOT-04), 6 (row GĐ3); `plan-phase-2b.md` Tasks 10, 11 and "Shared interfaces" (S5 to S10); `DESIGN.md` (words and look of CaramOS's windows).

## Global Constraints

Copied from the spec and from the rules of the parallel wave (22/12/2026); binding.

- **Nothing reaches a user's computer before the owner says so.** No release, tag or upload in any task without a step "owner's OK". `caramos-convert` "goes public only after the owner's OK" (design 6), and after 1.7.0 is Published. Test uploads go only to `ppa:vietnamlinuxfamily/caram-os-test`, with the command that Task 11 names; before that command exists nothing is uploaded.
- "Its preinst refuses an unsupported release or edition before anything is written." Supported: "every Mint 22.x (all on noble), Cinnamon and Xfce. Anything else is refused with a clear message" (4.6). Mint 27: "CaramOS 2.0 will support it".
- **Until the person says yes, nothing outside `/var/cache/caramos-convert`, `/run/caramos-convert`, the log `/var/log/caramos-convert.log` and the package's own files changes** (this plan, below). Every "changes nothing" test and the golden comparison leave out these paths and no others.
- "Root never writes into the homes" (4.3). "A postinst never runs `dconf update` inside a session" (4.2). Maintainer scripts never contain `apt`, `apt-get`, `apt-mark` (TC-MS-14).
- "CaramOS never uses `Conflicts` against a package that `mint-meta-<edition>` depends on." The apps the user has stay installed. Software Sources and Driver Manager keep working (mintupgrade stays shut since 1.7.0.1: design 4.6).
- Every dpkg call keeps `--force-confdef --force-confold`.
- The meta is installed without recommends, then CaramOS's own recommended apps by name (4.7 step 3); the installer of the meta marks the settings packages, `caramos-branding` and `caramos-ota` as manual (4.1).
- `accounts.json` is synced and in place **before** the CaramOS packages are configured (S7). `/var/lib/caramos` is 0755, its files 0644, and `before-caramos/` 0711 with `apt/`, `apt-mint/` and `caramos/` in it, each 0700: a person's source file may hold a password, the page about the way back is for everyone.
- **No secrets, no telemetry of its own.** The engine talks to the package repositories of the machine, CaramOS's PPA and Lotus's repository, and to nothing else. Its log holds no address with a user name or password.
- **Vietnamese first:** texts for people are written in Vietnamese and in English, each on its own, never translated; "bạn"/"mình", no emoji, buttons that say what happens (`DESIGN.md`).
- No path, package name or new code names the Ubuntu release, except the table of Mint releases (the exception TC-PKG-12 allows) and the copied source files, which name the suite.
- **Tests never reach a real server** and never touch the host: local repositories and fake roots only. The repositories are `copy:` sources: apt never copies a package of a `file:` source into its cache, so a test of the download or of a run without the network would test nothing. The job `desktop-scripts` has 20 minutes and is at about 15: this package has its own job, long sweeps go into a path-filtered workflow.
- **VMs:** one at a time, at most 4 GB, only ones made for this plan or `caram2a`/`caramxfce2a`; never a VM of another session. `caramos-real` only with the owner's OK for each run.
- **Branches:** every task is a branch from the latest `caramos-1.7-packages` and one PR into it, never stacked. The controller pushes and merges. PR bodies start with a Vietnamese summary. Commits: prefix `[build]`, `[config]` or `[docs]`, and the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`; no session links.
- **Decisions while working** (owner, 22/12): take the clearly better option, go on, add it to "Cần anh quyết".

## Review Focus

1. **Somebody logs in while the packages are half there**, or right after a power cut. `accounts.json` exists by then, so the runner would convert the account with only a part of the defaults and stamp it as done, for good. The account must wait and be converted once, completely (Task 7 `test_waits_while_converting`; Task 9 `test_login_at_every_cut`).
2. **The person opens the file, reads, and closes the window.** Everything must be as before: no CaramOS source for Update Manager to offer packages from, no service, no change at the next start (Task 2 `test_prepare_changes_nothing`; Task 4b `test_later_leaves_nothing`).
3. **The computer had CaramOS packages, or the old installer script, before.** A left-over `/etc/caramos-release`, or a ledger that stayed when caramos-ota was removed and not purged, makes the seed do nothing. The computer then runs 1.x migrations over the packages, or never updates again and tells nobody (Task 4a `test_leftover_release_file`, `test_leftover_ledger`). And `/etc/linuxmint/info` and os-release go on saying CaramOS 1.x, so only dpkg's status tells which Mint it is (Task 1 `test_mint_that_had_caramos_ota`; Tasks 2 and 5 ask `caramos_convert_release`).
4. **The person's own sources.** The same repository under another file name and another key breaks `apt update` for everything; a dead third-party source must not stop the conversion (Task 2 `test_same_repository_other_key`, `test_dead_foreign_source`; Task 4a `test_sources_back_after_refusal`).
5. **The power goes out in the middle and there is no network at the next start**, on a slow disk. The boot unit has to finish from the cache and must not be stopped by a time limit: unpacking `caramos-artwork` alone takes 7 to 9 minutes at 120 IOPS. Nor may it wait for ever for a unit that waits for this start (Task 4b `test_waiting_systemctl_is_let_go`; Task 9 `test_every_cut_finishes_offline`; Task 12 on a VM).
6. **The person already types Vietnamese with something else.** Somebody with ibus-bamboo or fcitx5-unikey has to type with Lotus after the conversion and with their own input method after the way back, in every kind of program (Tasks 7 and 8; Task 11 run 8).

## What this plan changes in the design

This plan's PR makes these changes in `design.md`, `design.vi.md` and `qa.md`.

| Was | Is | Why |
|---|---|---|
| — (qa.md) | TC-CONV-16, the way back of the whole computer, also of one that came from 22.0 to 22.2; TC-CONV-17, somebody who already has an input method | "What one does to go back" had a test for one account's look only. Nothing looked at the person who types with Bamboo or Unikey |
| `caramos-convert` ships the PPA's and Lotus's sources and keys at their final places in `/etc/apt`; caramos-ota and `caramos-settings-common` take them over with `Replaces: caramos-convert` | It ships copies under `/usr/share/caramos-convert/apt/`, used through a private apt view. The four files arrive in `/etc` with the packages that own them. No `Replaces` anywhere | Opening the file is not yet a yes. With the sources in `/etc`, a person who then chose "later" would get CaramOS's rebuilt packages (xfdesktop4, fcitx5, opensc) from Update Manager. It also removes four files that change owner in the middle of an install |
| The preinst moves other Lotus sources and any file at the four paths aside, the postrm puts them back | The engine does it, after the yes, right before the install: every file already at one of the four paths, whatever it says, and every other enabled source for Lotus or for CaramOS's PPA. It undoes it when the install is refused or fails before anything is unpacked | Same reason; and a second entry for the PPA breaks `apt update` in the same way as one for Lotus |
| A Lotus line in `/etc/apt/sources.list` makes the preinst refuse | The engine refuses before the yes, names the line, and offers to check again | The person has a window that explains it instead of an error inside a package installer. The machine is unchanged in both cases |
| A failure leaves plain Mint plus the two sources | A failure before the first unpack leaves plain Mint. After it, the conversion is finished later, by itself at the next start or with "Thử lại". Once the computer is on 22.3, Mint's list of the older release is never put back | There is no half state that should stay |
| The conversion waits for dpkg only | It holds caramos-ota's lock from the first change to the purge of its own package, and the background system update of caramos-ota respects that lock (4.6) | caramos-ota's timers fire in the middle of the conversion and install packages between two of its steps |
| — | The runner waits while `/var/lib/caramos/converting` exists, and then until the computer was restarted (4.3) | Review Focus 1. The packages are made for a restart: before it, dconf's keyfiles and the Lotus server are not in use |
| — | A conversion that the boot unit finished ends in one automatic restart, before the login; after three starts without success the login comes and the person gets "Thử lại" (4.6) | Nobody is there to press "Khởi động lại" |
| The person's own input method was not mentioned | Lotus takes over at the first login after the restart, and the window says so when it finds another one. The saved copy holds it, and `caramos-restore-mint-look` brings it back (4.3, 4.6) | Review Focus 6 |
| The computer itself was the first place where the packages and the accounts were converted; the simulation of apt ran no maintainer script and looked at no account | The whole conversion runs on a copy that is thrown away first, always, and only when all of it is well does the real one begin, by itself (4.6; TC-CONV-18 to 20; Task 14) | The owner, 23/12/2026: "the core always does a dry run first, whatever window is in front of it". A postinst that fails or an account that cannot be converted was found when the computer had already changed |

## Facts checked on 22 and 23/12/2026

Read in Mint 22.3's Cinnamon ISO, in Mint's repositories, or tried on noble (apt 2.8) with small local repositories.

| Fact | Used by |
|---|---|
| With `Dir::Etc::SourceList=/dev/null` and private `Dir::Etc::SourceParts`, `Dir::State::Lists` and `Dir::Cache`, `apt-get update`, `-s install` and `install --print-uris` work as usual and leave `/var/lib/apt/lists` and `/var/cache/apt` untouched. dpkg's status, `extended_states`, the pins and the holds stay the machine's own | 2, 4a |
| Mint opens a `.deb` with Captain, which installs it through aptkit after one password. The same version again gives a "Reinstall" button | 1, 3, 11 |
| What a preinst prints when it refuses: Captain 1.1.2 (Mint 22.2 and later) shows only "Hoạt động gói thất bại. Việc cài đặt hoặc gỡ bỏ một gói phần mềm đã thất bại." and hides the preinst's words behind a folded "Chi tiết"; gdebi opens its terminal by itself and shows them. Seen with the real programs in a container, on a machine in the first run (Task 10). `caramos-convert`'s own preinst therefore also sends its text as a notification of the desktop (Task 1), which that container did not have | 1, 10, 12 |
| On 22.3's ISO: `python3-gi`, `gir1.2-gtk-3.0`, `python3-apt`, `pkexec`, `libnotify-bin`, `timeshift`. For 22.0 to 22.2 this was not read from the ISOs; Task 10 checks it on the first machine of each. Mint's upgrade data brings `captain` and takes `gdebi` away, so 22.0 and 22.1 probably open the file with gdebi | 1, 3, 10 |
| Mint's point upgrade (`/usr/lib/linuxmint/mintUpdate/rel_upgrade_root.py`): deletes `official-source-repositories.list`, copies the new `official-package-repositories.list` (so a chosen mirror is reset), updates, upgrades only packages whose new version comes from origin `linuxmint` (not component `romeo`, not a source in `blacklist`, not `linux-kernel-generic`), installs `additions`, removes `removals`, runs `update-grub` and `adjust-grub-title` | 5 |
| Its data is in `mint-upgrade-info`. Version 1.2.9 (22.3's ISO) leads to 22.2; 1.3.0, offered on wilma, xia, zara and zena today, has one folder `wilma` (`xia` and `zara` are links to it) with `target_codename = zena`, additions `xapp-ora-thumbnailer power-profiles-daemon mint-backgrounds-wallpapers captain fingwit`, removals `synaptic apturl apturl-common gdebi gdebi-core caribou`, blacklist `linux-kernel bcmwl ubuntu-drivers-common virtualbox` | 5 |
| Timeshift that nobody has set up has an empty `backup_device_uuid` in `/etc/timeshift/timeshift.json` (or only `/etc/timeshift/default.json` exists). Homes are left out of its snapshots by default | 6 |
| `caramos_ota_update/seed.py` seeds only when neither its ledger nor `/etc/caramos-release` exists. A purge of all CaramOS packages leaves `/etc/caramos-release` (until 2e Task 3); a removal without a purge leaves the ledger | 4a |
| When the main process of a oneshot unit ends, systemd ends everything left in its control group. A child started with `systemd-run --scope` stays, with its end of the pipe. While a oneshot unit works it is `activating`, and `systemctl is-active` exits with 3 | 1, 3, 4b |
| `DPkg::Lock::Timeout` works for apt only; `dpkg` stops at once when `/var/lib/dpkg/lock-frontend` is held. With `DPKG_FRONTEND_LOCKED=1` it leaves that lock to its caller | 4a |
| caramos-ota's postinst starts two timers with `OnBootSec` 10 and 20 minutes. On a computer that has been on for longer they fire at once, in the middle of the conversion. The check takes caramos-ota's lock; the system update (`system_update.run`), which installs packages for up to two hours, does not look at it. Only its own timer starts it, never a check or an update that holds the lock | 4a, 4b |
| A configuration file that somebody took away does not come back when its package is installed again, nor when a package that was removed and not purged is installed anew; with `--force-confmiss` it does. `dpkg --verify` names one that is missing or has other bytes than the package's | 4a, 4b |
| dpkg notes the checksum of a configuration file after it has put the file in its place. After a power cut between the two, `newconffile` stands in its status for good, also after `dpkg --configure -a`: `dpkg --verify` names the file although its bytes are right, and a later version of it is not taken over. The same package installed once more ends that (dpkg 1.22.6) | 4a |
| A `daemon-reload` that no longer finds the file of a unit that works gives the unit systemd's own settings: 90 seconds, counted from its start, and `KillMode=control-group`. systemd 255 then ends everything in it at once, also the `dpkg` that is removing its package | 1, 4b |
| While root holds a block lock on `shutdown`, logind asks for an administrator's password before a person may restart (`reboot-ignore-inhibit` is `auth_admin_keep`) | 4b |
| LightDM reads `/etc/profile`, then `~/.profile`, then `Xsession.d`. As soon as one input method variable is set, `70im-config_launch` does nothing and `~/.xinputrc` is not read. So CaramOS's `/etc/profile.d/caramos-fcitx5.sh` switches `~/.xinputrc` off, and a line `GTK_IM_MODULE=ibus` in `~/.profile` beats CaramOS's | 7, 8 |
| `caramos-fcitx5-lotus-enable` stops ibus at every login and never replaces a file that is there. So a person whose `~/.config/fcitx5/profile` names Unikey would never get Lotus | 7 |
| The packages' own edition guard accepts a machine whose info names Cinnamon **or** that has `mint-info-cinnamon`. LMDE 7's info says `EDITION="Cinnamon"`. So only `caramos-convert`'s own check can tell LMDE | 1 |
| caramos-ota 1.x writes its own release, `CODENAME=zena` (`wilma` before 1.0.18), the first desktop it finds and `UBUNTU_CODENAME=noble` into `/etc/linuxmint/info` and os-release, on any Linux. A removal or a purge does not undo it, and an upgrade of `mint-info-<edition>` keeps the changed file (a configuration file). Mint's `base-files` has the release in its version (`13ubuntu10mint22.0.0+wilma`, `…22.1.0+xia`, `…22.2.0`, `…22.3.0`, `14ubuntu6mint27.0.2`, `21.3.0`, `13.8+lmde1`; Mint's pool has no other version for any 22.x), and only one `mint-info-<edition>` can be installed. Tried with the real 1.5.4.12 on a Mint 22.1 Xfce with Cinnamon added | 1, 2, 5 |
| A `GSETTINGS_SCHEMA_DIR` with schemas compiled without CaramOS's override gives Mint's default for a key, on a machine that has the override | 8 |
| `96caramos-cinnamon-effects` writes one dconf value before the runner starts, on computers without a graphics driver, which includes our VMs. An account that never logged in may get a copy with that value there | 7, 11 |
| `accounts.json` with an entry `converted` and a new id makes the runner convert before it asks whether the system is ready (rule 1 of `decide.py`) | 7 |

## Interfaces this plan builds on

| Key | What | From | Used in |
|---|---|---|---|
| **R-RUN** | `/usr/lib/caramos/caramos_user_steps/`: `decide(...)`, `Session`, `write_file`, `read_regular`, `sync_folder`; the snippet `/etc/X11/Xsession.d/97caramos-user-steps` | 2b Task 10, merged (PR #342) | 7, 8 |
| **R-CONV** | `convert(session, accounts_id, *, root, deadline)`, `default_keys(root, *, run) -> DefaultKeys(dconf, channels)`, `_save`; saved parts in `~/.local/share/caramos/before-caramos/`: `dconf.ini`, `xfconf/`, `spices/`, `panel/`, `info.json`; no copy for an account without settings; three tries, then given up | from 2b Task 11 (being written) | 7, 8 |
| **R-IM** | `/etc/profile.d/caramos-fcitx5.sh`, `/usr/libexec/caramos/caramos-fcitx5-lotus-enable`, the login entries `caramos-fcitx5-lotus-enable.desktop` and `org.fcitx.Fcitx5.desktop` in `/etc/xdg/autostart`, the defaults in `/etc/skel`; `tests/test_input_method.py` | from 2c Task 9 (being written) | 7, 8 |
| **R-ACC** | S7, `accounts.json`: `schema` 1, `id` (new UUID) on a line of its own (`json.dumps(…, indent=1)`), `system`/`mode` `converted`, `recorded_at`, `baseline`, `accounts` | 2b, merged | 4a |
| **D-FLAG** | `/var/lib/caramos-ota/dconf-update-pending`, handled before the login of the next start | caramos-ota, merged | 4b |
| **D-SEED** | on a machine without ledger and release file, the postinst of `caramos-settings-common` (`10-seed.postinst`) seeds the ledger and writes `/etc/caramos-release`, and `caramos-branding`'s writes the identity; both call caramos-ota's `caramos-package-helper`. A ledger with a `seeded` record is a seeded one | 2a, merged | 4a, 4b, 9 |
| **D-LOCK** | caramos-ota's own lock: `flock` on `/var/lib/caramos-ota/lock`; every check, update and automatic update leaves while it is held and comes back later. `auto_update.ota_busy()` asks whether somebody holds it. The background system update gets the same from Task 4a | caramos-ota, merged | 4a, 4b |
| **D-GUARD** | `caramos_ota_update/boot_guard.py`: lets go a `systemctl` that waits for the start it is part of | caramos-ota, merged | 4b (a copy) |
| **D-SRC** | the four apt files: `caramos-ppa.sources` and `/usr/share/keyrings/caramos-archive-keyring.gpg` in `packages/caramos-ota`; `/etc/apt/sources.list.d/fcitx5-lotus.list` and `/etc/apt/keyrings/fcitx5-lotus.gpg` in `caramos-settings-common` | first two merged; the Lotus pair from 2c Task 9 | 1, 4a |
| **D-META** | `caramos-desktop-{cinnamon,xfce}`, and `Recommends` built from the `.recommends` files | merged; lists grow in 2c, 2d | 2, 4a |
| **D-XFCE** | `/etc/X11/Xsession.d/62caramos-xfce-defaults` and `/usr/share/caramos/xfce/` | from 2d Task 7 | 8 |
| **T-FAKE** | S10: `FakeRoot`, `fakepkg.make_deb`, `failpoints`, `dpkg(…, kill_at=n)`, `KILLED` (137); a sweep asserts at least one kill | 2b Task 1, merged | 1, 9 |
| **T-VM** | `tools/qa/qa_golden.py capture|diff`; an ISO of 1.7 built from packages to compare with | merged; the ISO from 2e | 10 to 12 |

## File map

`packages/caramos-convert/` (a native source, version `1.0.0`, `Architecture: all`; not part of the `caramos-desktop` source, because it is never installed on a CaramOS machine and never goes to the PPA):

| File | Responsibility | Task |
|---|---|---|
| `Makefile`, `debian/{control,changelog,rules,copyright,source/format}` | `make tree` and `make deb` as in `caramos-gtk-trim`; `make test` is new | 1 |
| `debian/{preinst,postinst,prerm,postrm}` | refuse; start the unit; block a removal in the middle; clean up | 1, 4b |
| `support/support.sh` | the one support check: put into the preinst at build time, installed at `/usr/lib/caramos-convert/support.sh` for the engine | 1 |
| `apt/{caramos-ppa.sources,caramos-archive-keyring.gpg,fcitx5-lotus.list,fcitx5-lotus.gpg}` → `/usr/share/caramos-convert/apt/` | the copies for the private view | 1 |
| `src/caramos_convert/view.py` | the private apt view | 2 |
| `src/caramos_convert/checks.py`, `offer.py` | the checks before the yes; what the window shows | 2 |
| `src/caramos_convert/texts.py`, `window.py`, `cli.py`, `person.py` | texts vi/en; the window; the text form; finding and starting the person's session | 3 |
| `src/caramos_convert/journal.py`, `sources.py`, `accounts.py`, `locks.py`, `install.py`, `cut.py` | the journal; moving files aside; `accounts.json`; the locks; the stage `caramos` with its undo; the named points where a test cuts | 4a |
| `src/caramos_convert/engine.py`, `dialogue.py`, `stopping.py`, `finish.py`, `boot_guard.py` | the order of everything; the engine's end of the pipe; what SIGTERM means; the stage `finish`; the watch at the boot | 4b |
| `src/caramos_convert/mint_upgrade.py` | 22.0 to 22.2 → 22.3 | 5 |
| `src/caramos_convert/rehearse.py`, `trial.py`, `changes.py`, `login.py` | the stage `rehearse` and its verdict; the copy that is thrown away; what was written in it; the login of one account in it | 14 |
| `src/caramos_convert/timeshift.py`, `way_back.py`, `data/cach-quay-lai.txt` | the restore point; the way back in words | 6 |
| `data/{caramos-convert.service,caramos-convert-resume.service,caramos-convert.desktop,caramos-convert-autostart.desktop,com.caramos.convert.policy}` | units, menu entry, reminder after a failure, one polkit action | 1, 3, 4b |

In `packages/caramos-desktop/payload/caramos-settings-common/`: `usr/lib/caramos/caramos_user_steps/{accounts,decide,main,convert,input_method,restore}.py`, `etc/X11/Xsession.d/{69caramos-restore-input-method,97caramos-user-steps,98caramos-input-method}`, `etc/profile.d/caramos-fcitx5.sh`, `usr/libexec/caramos/caramos-fcitx5-lotus-enable`, `usr/bin/caramos-restore-mint-look` (Tasks 7, 8). In `packages/caramos-ota/`: `run()` in `caramos_ota/system_update.py` and its test (Task 4a).

## Parallel streams

| Stream | Tasks, in order | Owns | Waits for |
|---|---|---|---|
| **P, package and engine** | 1, 2, 4a, 4b, 5, 9, 14, 15 | `packages/caramos-convert/` except the files of U and T; the job and the workflow; `caramos_ota/system_update.py` (the plan of 4a's engine changes `system_update_plan.py` and `system_update_apt.py`, not this file) | 1: nothing (Lotus's two files come from hook 0150 until 2c Task 9 is in). 2: Task 1. 4a: Task 2. 4b: Tasks 3, 4a, 6. 5: Task 4b. 9: Tasks 5, 7. 14: Tasks 5, 8 |
| **U, window** | 3 | `texts.py`, `window.py`, `cli.py`, `person.py`, the desktop files and the policy, their tests | Task 1 |
| **T, way back** | 6 | `timeshift.py`, `way_back.py`, `data/cach-quay-lai.txt`, their tests | Task 1 |
| **R, runner** | 7, 8 | the files in `caramos-settings-common` named above, `tests/test_user_steps_{converting,input_method,restore}.py` | 7: 2b Task 11, 2c Task 9. 8: Task 7, 2d Task 7 |
| **V, VMs** | 10, 11, 12 | `tools/qa/convert/`, `qa-runs/phase-3.md` | 10: Task 1. 11, 12: Tasks 1 to 10, 2e's ISO and its gate, packages on the test PPA |
| **G, going public** | 13 | `docs/release-process.md` (one section), `packages/README.md` (one row) | the texts: Task 4b. The publishing: the gate GĐ3, 1.7.0 Published, the owner's OK |

## The order of a conversion

Every task refers to these stages by name.

| Stage | What happens | Cut here |
|---|---|---|
| `look` | support check; private view: sources, `update`, simulation; checks; the offer | nothing changed; the unit is not started again |
| `ask` | the window: "Bắt đầu" or "Để sau" | the same |
| `fetch` | every `.deb` into the private cache | the same; the files are kept and used again |
| `rehearse` | everything from `mint` on, and every account, on a copy that is thrown away (Task 14) | the same; the next start deletes the copy |
| `snapshot` | Timeshift, when wanted | the same |
| `mint` | journal written; Mint's point upgrade (only below 22.3) | the boot unit finishes this stage; then Mint 22.3 with a journal that says "caramos" |
| `caramos` | sources, release file and ledger moved, `accounts.json`, the packages, `apt-mark manual` | the boot unit finishes it |
| `finish` | check of the result, the way back in words, journal removed, own package purged, invitation to restart | the boot unit repeats it, then restarts the computer once. Cut after the journal is gone: the computer is CaramOS, at most our own package is still there |

`look` and `ask` may run in the unit or in a terminal. From `fetch` on, everything runs in `caramos-convert.service` or, after a cut, in `caramos-convert-resume.service`, whoever said yes.

---

## Tasks

### Task 1: The package, and who may convert (stream P, size M; TC-CONV-04, TC-CONV-08)

**Files:**
- Create: `packages/caramos-convert/{Makefile,README.md}`, `debian/{control,changelog,rules,copyright,source/format,preinst,postinst,prerm,postrm}`, `support/support.sh`, `apt/` (four files), `data/caramos-convert.service`, `tests/{test_support,test_package}.py`
- Modify: `.github/workflows/pr-checks.yml` (`caramos-convert` in the matrix of the job `package`, and a new job `convert`: `make -C packages/caramos-convert test`, `timeout-minutes: 15`), `packages/README.md`, `packages/caramos-desktop/tests/test_package_rules.py` (only if its lists of allowed names need the four copies)

**Interfaces:**
- `support.sh` defines `caramos_convert_support ROOT ARCH`: prints one line `<code> <edition or ->` and returns 0 only for `ok`. Reads `ROOT/etc/linuxmint/info`, `ROOT/etc/os-release`, `ROOT/var/lib/dpkg/status`, nothing else. It never sources a file: values are read with `sed`, quotes removed.
- `caramos_convert_release ROOT` prints the release and codename of the Mint, `22.1 xia`. The engine takes them from here, never from the info file.
- **A Mint that had caramos-ota 1.x** (os-release says `ID=caramos`, or the info file's `DESCRIPTION` begins with `CaramOS`, and caramos-ota is not installed): release and base come from the version of `base-files`, the edition from the installed `mint-info-<edition>`; the codes are the same. A `base-files` that is not Mint's is `not-mint`.

| Code, in this order | When |
|---|---|
| `ok` | `ROOT/var/lib/caramos/converting` exists: a conversion that was cut may always go on. Always `ok -`: the edition is in the journal and nowhere else, because in the middle the info file can name the wrong one |
| `arch` | `ARCH` is not `amd64` |
| `caramos` | `caramos-settings-common` or a `caramos-desktop-*` is in dpkg's status in a state other than `not-installed` or `config-files` |
| `caramos-ota` | the same for `caramos-ota` alone: a CaramOS 1.x computer, or a Mint one on which somebody ran `install-caramos-ota.sh` |
| `not-mint` | no `/etc/linuxmint/info` |
| `lmde` | os-release has no `UBUNTU_CODENAME` |
| `mint-old` | `UBUNTU_CODENAME` is `bionic`, `focal` or `jammy` |
| `mint-27` | `RELEASE` begins with `27` or `UBUNTU_CODENAME` is `resolute` |
| `mint-new` | anything but `noble` with one of `22 wilma`, `22.0 wilma`, `22.1 xia`, `22.2 zara`, `22.3 zena` |
| `mate`, `edition` | `EDITION` is MATE; is neither Cinnamon nor Xfce (case ignored) |
| `ok cinnamon`, `ok xfce` | the rest |

- `caramos_convert_refusal CODE` prints the text, Vietnamese and then English, two sentences each at most: what this machine is, what it can do. `mint-27`: "Máy này đang chạy Linux Mint 27. CaramOS 2.0 sẽ hỗ trợ bản này, còn CaramOS 1.7 chỉ chuyển được máy Mint 22." `caramos`: "Máy này đã là CaramOS rồi, không cần chuyển nữa." `caramos-ota`: "Máy này đang nhận bản cập nhật của CaramOS rồi, không cần gói này. Bạn mở Trung tâm cập nhật CaramOS để lên bản mới nhất."
- `debian/control`: `Pre-Depends: python3, python3-gi, gir1.2-gtk-3.0, python3-apt, pkexec | policykit-1, systemd`; nothing that a Mint 22 ISO lacks, so opening the file needs no network. `Pre-Depends`, so that apt configures a missing one before our preinst refuses; `policykit-1` for Mint 20, where apt would stop before our text. No `Conflicts`, no `Replaces`.

**Decisions:**
- **Where tests run:** they use `packages/caramos-desktop/tests/{harness,fakepkg}.py`, which a built source tree does not have. So `override_dh_auto_test` is empty, and every test runs from the checkout with `make test`, which sets the path to that folder.
- **preinst** (`install` and `upgrade`): refuses with the text on stderr and exit 1. An installer with a window may show that only under "details", so the preinst also tries `notify-send` as the person of the active session on seat0 (`loginctl show-seat seat0 -p ActiveSession --value`, `runuser -u … env -i`), at most 3 seconds, any failure ignored, not when `DPKG_ROOT` is set.
- **postinst** `configure`: writes the uid that asked (`PKEXEC_UID`, else `SUDO_UID`, else nothing; 0 is nobody) to `/run/caramos-convert/asked-by`, then `systemctl --no-block restart caramos-convert.service`. A unit that is working is left alone: when `systemctl is-active` prints `active` **or `activating`** (a oneshot unit is `activating` while it works, and `--quiet` alone would call it stopped) and `/run/caramos-convert/status.json` names a stage after `ask`, or the journal exists, it only calls `start`, which does nothing to a running unit. A window that merely asks is replaced by a new one. Never fails because of systemctl. Nothing with `DPKG_ROOT` set or without `/run/systemd/system`.
- **prerm** `remove`: refuses while the journal exists, whatever its stage (`finish` can fail, and then only this package can finish it), with the text "Máy đang chuyển dở sang CaramOS. Bạn mở “Chuyển sang CaramOS” trong menu để làm nốt." It never stops the unit: the engine purges its own package. `rules` therefore has an empty `override_dh_installsystemd`.
- **postrm:** `systemctl daemon-reload`, but not while one of the two units works (`systemctl is-active` prints `activating` or `deactivating`): then it is the unit that removes the package, and the reload would end it together with this `dpkg` after 90 seconds. The computer restarts afterwards anyway. `purge` removes `/var/cache/caramos-convert`. It leaves `/var/lib/caramos/before-caramos/` and the log `/var/log/caramos-convert.log`.
- `caramos-convert.service`: `Type=oneshot`, `ExecStart=/usr/lib/caramos-convert/engine`, `KillMode=mixed`, `TimeoutStartSec=infinity`, `TimeoutStopSec=15min`; not enabled. In this task the engine is a stub that logs the support line and exits 0.

- [ ] **Step 1: Write the failing tests.** `test_support.py`, a table over small roots, each with the real info and os-release text of the release: `test_every_supported_release` (22, 22.1, 22.2, 22.3 × Cinnamon, Xfce → `ok <edition>`), `test_refusals` (21.3 → `mint-old`; 27 → `mint-27`; 22.4 → `mint-new`; LMDE 7, whose info says Cinnamon → `lmde`; MATE → `mate`; MATE with `mint-info-cinnamon` installed → `mate`; Ubuntu → `not-mint`; arm64 → `arch`), `test_caramos_already` (installed, unpacked, half-installed → `caramos`; `caramos-ota` alone → `caramos-ota`; only config files left → `ok`), `test_cut_conversion_may_go_on`, `test_info_file_is_not_executed` (`RELEASE=$(touch x)` → `mint-new`, no file `x`), `test_every_code_has_both_languages`, `test_mint_that_had_caramos_ota` (names written by caramos-ota's own identity writer; every release and edition, removed and purged), `test_edition_after_caramos_ota_is_mints`, `test_refusals_after_caramos_ota`, `test_release`. `test_package.py` with `FakeRoot`: `test_refused_install_leaves_nothing` (tree and dpkg status compared before and after, for every refusal), `test_install_writes_only_own_files` (nothing under `/etc` but what `dpkg -L` lists, and no file under `/etc/apt`), `test_removal_refused_in_the_middle`, `test_working_unit_is_not_restarted` (a stub `systemctl` that prints `activating` and exits with 3; with stage `offer` it is restarted, with `fetch` or a journal it is not), `test_removal_leaves_the_unit_alone` (no `daemon-reload` either), `test_purge_keeps_way_back`, `test_scripts_never_call_apt`, `test_apt_copies_are_the_shipped_ones`: the two PPA files are byte for byte those in `packages/caramos-ota`, the two Lotus files those in `payload/caramos-settings-common/` when they are there, else the source line that hook 0150 writes; the key's fingerprint is `321E097BA44B5A53DB8BA81D55991878A14D5828` in both cases (`gpg --show-keys` with a temporary `GNUPGHOME`).
- [ ] **Step 2: Run** `make -C packages/caramos-convert test` → fails, no `support.sh`.
- [ ] **Step 3: Implement.** The Lotus key is taken from the branch, never downloaded by a build. If 2c Task 9 is not merged yet, take the key file from its branch through the controller; do not fetch it.
- [ ] **Step 4: Run** the tests → pass; `make -C packages/caramos-convert deb` in a container → lintian without errors, the `.deb` under 200 kB.
- [ ] **Step 5: Commit.** `[build] caramos-convert: the package, refuses what CaramOS cannot convert (design 4.6; TC-CONV-04)`.

### Task 2: The private view, the checks and the offer (stream P, size L; TC-CONV-06, 09, 12, 15)

**Files:**
- Create: `src/caramos_convert/{__init__,view,checks,offer}.py`, `tests/{aptrepo,test_view,test_checks,test_offer}.py`

**Interfaces:**
- Consumes: `support.sh`, the four copies (Task 1). `edition` from `caramos_convert_support`, `release` from `caramos_convert_release`: on a Mint that had caramos-ota 1.x the info file names neither.
- Produces:

```python
class View:                       # view.py
    def __init__(self, root: Path = Path("/"), work: Path = Path("/var/cache/caramos-convert")): ...
    def prepare(self, *, release: str) -> list[Aside]              # writes work/sources.list.d, returns what has to move
    def update(self) -> UpdateResult                               # .failed: list[str], one URI each
    def simulate(self, names: list[str], *, purge: bool = False) -> Simulation
    def fetch(self, names: list[str], progress: Callable[[int, int], None]) -> None
    def install_command(self, names: list[str]) -> list[str]       # adds --no-download
@dataclass(frozen=True)
class Aside:      path: Path; kind: str; line: int | None          # kind: "own" (Lotus) | "caramos" (our PPA)
@dataclass(frozen=True)
class Simulation: installs: tuple[str, ...]; upgrades: tuple[str, ...]; removals: tuple[str, ...]; \
                  download_bytes: int; disk_bytes: int; error: str
def run_checks(view: View, edition: str, root: Path = Path("/")) -> list[Problem]   # checks.py
@dataclass(frozen=True)
class Problem:    code: str; detail: str; stops: bool
@dataclass(frozen=True)
class Offer:      edition: str; release: str; upgrade_first: bool; download_bytes: int; disk_bytes: int; \
                  adds: tuple[str, ...]; removes: tuple[str, ...]; skipped: tuple[str, ...]; \
                  input_methods: tuple[str, ...]; problems: tuple[Problem, ...]; timeshift: str     # offer.py
def packages(view: View, edition: str) -> tuple[list[str], list[str]]               # (names, skipped recommends)
```

**Decisions:**
- **The view:** `work/sources.list.d` gets a copy of `/etc/apt/sources.list` (as `00-sources.list`) and of every `.list` and `.sources` file, minus duplicates of CaramOS's PPA and Lotus, plus our two with `Signed-By` pointing at the copies in `/usr/share/caramos-convert/apt/`. Relative things of the machine (keys in `/etc/apt/keyrings`, `auth.conf.d`, proxy, preferences) stay in use. Options on every call: those of "Facts", `Dir::Etc::SourceList=/dev/null`, `DPkg::Lock::Timeout=600`, `Acquire::Retries=3`, `LC_ALL=C.UTF-8`. `/etc/caramos-convert.d/*.sources`, only when owned by root and not writable by others, are added too: this is how a VM gets the test PPA. No option on the command line does this.
- **A duplicate** is an enabled entry whose URI, without scheme and trailing slash, is `fcitx5-lotus.pages.dev/apt…`, or ends in `/vietnamlinuxfamily/caram-os/ubuntu` on `ppa.launchpadcontent.net` or `ppa.launchpad.net`. In a file of its own it has to move; in `/etc/apt/sources.list` itself it is the problem `source-line` with file and line number. A file that also holds other repositories counts as `source-line` too: it is not ours to split.
- **A file at one of our four paths** (`/etc/apt/sources.list.d/{caramos-ppa.sources,fcitx5-lotus.list}`, `/usr/share/keyrings/caramos-archive-keyring.gpg`, `/etc/apt/keyrings/fcitx5-lotus.gpg`) always has to move, whatever it says: with an older key there dpkg would write `.dpkg-dist`, and with a switched-off source the computer would never get an update from that repository. The Lotus pair has the kind `own`, the PPA pair `caramos`; a file in which CaramOS's PPA is switched on is `caramos` under every name, Lotus's included. In the view a switched-off entry anywhere else is no duplicate and stays where it is.
- **What is installed** (`packages`): `caramos-desktop-<edition>`, and by name the `Recommends` of the candidates of the meta, `caramos-settings-common`, `caramos-settings-<edition>`, `caramos-branding` and `caramos-ota`; of `a | b` the installed one, else the first. Always `--no-install-recommends`. A recommended package that is unknown, that makes the simulation fail or that removes something is left out and listed in `skipped`; the test for that adds them one at a time only after the joint simulation failed.
- **Sizes:** of `apt-get install --print-uris`: the sum of the sizes that it lists is what is still to come (`download_bytes`), and its line "After this operation, … disk space will be used" gives `disk_bytes`. `-s` tells neither. Never `--assume-no`: apt asks no question when only the named packages change, and installs them. And no `--print-uris` when the simulation changes nothing: apt then writes the machine's `extended_states`.
- **The person's own hooks:** no program from the machine's apt settings runs before the yes, neither those after an update nor `APT::Install::Pre-Invoke` and `AptCli::Hooks::Install`, which apt starts at every simulation. Only the install itself runs them.
- **Another input method:** `Offer.input_methods` names the Vietnamese ones that dpkg has installed: `ibus-bamboo` → "Bamboo (IBus)", `ibus-unikey` → "Unikey (IBus)", `fcitx5-unikey` → "Unikey (Fcitx 5)", `fcitx5-bamboo` → "Bamboo (Fcitx 5)", `fcitx-unikey` → "Unikey (Fcitx)". No home folder is read for it. Without one of them it is empty, and the window says nothing.
- **The checks,** all of them, so that the person sees everything at once. `stops` means: no "Bắt đầu" button.

| Code | Stops | When, and what `detail` holds |
|---|---|---|
| `live` | yes | `/run/live`, `/cdrom/casper` in use, or an overlay as `/` |
| `dpkg-broken` | yes | a package is half-installed, half-configured, unpacked, awaiting triggers or marked `reinstreq`; `apt-get check` names one that misses a dependency; `/var/lib/dpkg/updates` has a file of an interrupted dpkg; dpkg cannot read its database. Names, in the last case dpkg's own words. Not all that `dpkg --audit` prints: a package without checksums is no problem, and no command would cure it. The text gives `sudo dpkg --configure -a` and `sudo apt --fix-broken install`; we do not run them: it was broken before us |
| `held` | yes | a held package that the simulation would have to change; names, and `sudo apt-mark unhold …` |
| `removes` | yes | the simulation removes anything other than Mint's own list of Task 5; names |
| `no-meta` | yes | `mint-meta-<edition>` is not installed and cannot be installed without a removal; if it can, it is added to the names |
| `source-line` | yes | see above |
| `offline` | yes | no source could be read. Empty, or `clock` when apt says that the sources are from the future: then the text names date and time, not the network |
| `source` | yes | an `update` error of CaramOS's PPA, of Lotus, or of a repository that is Mint's or Ubuntu's |
| `foreign-source` | no | an `update` error of any other source; named, left as it is |
| `disk` | yes | see below |
| `solver` | yes | the simulation fails for another reason; apt's own words |
| `mint-target` | yes | comes from Task 5: Mint's upgrade data leads to a release that CaramOS does not know |
| `mint-mirror` | yes | comes from Task 5: the upgrade data is older than 22.3, because the mirror of this computer is behind |
| `battery` | no | on battery and under 50 % |
| `metered` | no | NetworkManager says metered |
| `busy` | — | apt or dpkg is locked: the window says it waits; never a problem in the list |

- **Disk:** on the file system of `/`, `/var` and `/usr`: download + installed size + 1024 MiB, added up where they share one. On `/boot`: 32 MiB, plus the size of the largest `initrd.img-*`, because the boot splash changes and a new initrd is written beside the old one. The 1024 MiB are asked for before the view writes anything, because it takes 320 MB itself on a real Mint; without them only the checks run that write nothing (`live`, the states of the packages, `battery`, `metered`), and `disk` names the 1024 MiB alone.
- Nothing here asks for `mint-meta` to be touched: `test_mint_meta_stays` runs `dist-upgrade` in the simulation after the names.

- [ ] **Step 1: Write the failing tests.** `aptrepo.py` makes repositories from `fakepkg.make_deb`, read through `copy:` sources, and an apt configuration whose `Dir` is a temp root, so the host's apt is never read. `test_prepare_changes_nothing` (Review Focus 2: every path outside `work` with size, mtime and sha256 before and after `prepare`, `update`, `simulate`, `fetch`), `test_same_repository_other_key` (Review Focus 4: PPA in `.list` form with another `signed-by` under another name; the view updates without the "Signed-By" conflict), `test_lotus_line_in_sources_list_is_named` (file and line), `test_mixed_file_is_named`, `test_disabled_entry_is_no_duplicate` (`#deb`, `Enabled: no`, in a file with another name), `test_disabled_file_at_our_path` (both forms → has to move), `test_old_key_at_our_path` (other bytes, and an armored key), `test_dead_foreign_source` (→ `foreign-source`, the rest goes on), `test_dead_own_source_stops`, `test_extra_sources_only_from_root`, `test_recommends_by_name`, `test_bad_recommend_is_skipped`, `test_removal_stops` (and `test_mint_meta_stays`), `test_held_package_named`, `test_broken_package_named_not_repaired` (dpkg status unchanged), `test_disk_on_one_and_on_three_file_systems`, `test_boot_needs_room_for_initrd`, `test_fetch_resumes` (a second `fetch` with half of the files there asks for the rest only; with the repository deleted afterwards the install still runs), `test_size_is_what_is_still_to_come`, `test_input_methods_named` (each of the five; config files only → not named), `test_no_credentials_in_log` (a source with `user:secret@`).
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-convert test` → pass, under one minute.
- [ ] **Step 5: Commit.** `[build] caramos-convert: private apt view, checks and sizes before anything changes (design 4.6; TC-CONV-06, 09, 12)`.

### Task 3: The window and the text form (stream U, size L; TC-CONV-01, 03, 13)

**Files:**
- Create: `src/caramos_convert/{texts,window,cli,person}.py`, `data/{caramos-convert.desktop,caramos-convert-autostart.desktop,com.caramos.convert.policy}`, `tests/{test_texts,test_window,test_cli,test_person}.py`, `tests/render_window.py`

**Interfaces:**
- **The pipe,** one JSON object per line. Engine → window: `{"type":"wait"}`, `{"type":"looking"}`, `{"type":"offer", …Offer}`, `{"type":"progress","stage":str,"done":int,"total":int}`, `{"type":"ask","code":"snapshot-failed"}`, `{"type":"result","ok":bool,"code":str,"detail":str,"way_back":str}`. Window → engine: `{"type":"ready"}` once its modules and icons are loaded, then `{"answer":"start","snapshot":bool}`, `{"answer":"later"}`, `{"answer":"check"}`, `{"answer":"continue"}`, `{"answer":"stop"}`, `{"answer":"retry"}`. A line that is none of these, or longer than 64 KiB, is ignored and logged. The end of the pipe before `start` is `later`; after it, it means nothing: the engine goes on. For the window the end of the pipe before a result means that the engine was replaced: it closes. After a result it stays as it is.
- `/run/caramos-convert/status.json` (0644, its folder 0755): always the last message of the engine, with a field `stage` in every one, whatever its `type` (`look`, `ask` too): for `--status`, the postinst and a second start. While the window waits for "Thử lại" the stage is `ask`: the postinst leaves a unit alone whose last stage is `fetch` or later, and opening the package again has to try again (4.6). A second start reads it once, says "Máy đang chuyển sang CaramOS. Xong thì màn hình sẽ báo." with the stage in words, and ends; with the stage `look` or `ask` it says "Chương trình này đang mở ở chỗ khác rồi. Bạn làm tiếp ở đó nhé."
- `/run/caramos-convert/answer.json` (0600, root): `{"answer":"start","snapshot":bool,"offer":<sha256 over edition, release, upgrade_first, adds and removes of the offer>}`, the yes that was given in a terminal. The engine reads and deletes it when it starts (Task 4b); the program that wrote it deletes it when `systemctl start` came back and it is still there, so that an old yes never waits for a later start.
- **The menu entry** `caramos-convert.desktop` has the names that the prerm tells people to look for: `Name=Convert to CaramOS`, `Name[vi]=Chuyển sang CaramOS`; a test compares them with `debian/prerm`.
- `person.find(asked_by: int | None) -> Person | None` (`uid, name, environment`): the active session on seat0, `Class=user`, `Type` `x11` or `wayland`; none when `asked_by` is set and is somebody else, so that an install over ssh does not put a window on another person's screen.
- `person.open_window(person) -> subprocess.Popen`: `systemd-run --scope --collect --quiet --unit=caramos-convert-window-<8 random hex digits>.scope runuser -u <name> -- env -i … python3 -I /usr/lib/caramos-convert/window`. The scope is the window's own unit: `caramos-convert.service` ends right after the result, systemd then ends everything left in that service, and the page with "Khởi động lại" has to stay. The environment holds only `DISPLAY WAYLAND_DISPLAY XAUTHORITY XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS XDG_CURRENT_DESKTOP XDG_DATA_DIRS LANG LANGUAGE LC_ALL HOME USER PATH`, taken from `systemctl --user -M <name>@ show-environment`.
- `caramos-convert` (`/usr/bin`, `cli.main(argv) -> int`): without an argument as root in a terminal, the text form of the same dialogue; `--check` (offer and problems, changes nothing), `--yes` (for tests and labs), `--status`, `--window` (menu entry: starts the unit, or behaves as a second start when it is working), `--reminder` (login entry; as the person, without root). As a normal user it calls itself through `pkexec`, except for `--status` and `--reminder`. Exit codes: 0 converted, or `--check` found that it can; 3 a stopping problem or a refused machine; 4 not finished; 5 a conversion is running already.
- **A yes in a terminal:** the program holds the engine's lock while it looks and asks (Task 4b), writes `answer.json`, lets the lock go and runs `systemctl start caramos-convert.service`, which returns when the conversion is over; then it prints the result from `status.json`. All its modules are loaded before that, because the package is gone at the end. It says first: "Mất kết nối cũng không sao, máy vẫn làm tiếp. Xem tới đâu: caramos-convert --status". So a dropped ssh connection ends a program that waits, never an install.
- **`--yes`** is a yes to everything the offer says, Mint's upgrade to 22.3 included. Right after `apt install` the unit that the postinst started may still look or ask: with these two stages in `status.json` it stops the unit (`systemctl stop`) and takes the lock itself; exit 5 is for a conversion that works. It makes a Timeshift copy when Timeshift is set up, unless `--no-snapshot` is given; without Timeshift it goes on, and when the copy fails it stops with exit 4. A stopping problem → exit 3, nothing changed.
- The window's "Khởi động lại" runs `systemctl reboot` as the person.

**All codes, for `texts.py`.** Tasks 2, 4b, 5 and 6 send these and no others; where words are given here they are the Vietnamese text.

| Code | Kind, from | Words |
|---|---|---|
| `arch`, `caramos`, `caramos-ota`, `not-mint`, `lmde`, `mint-old`, `mint-27`, `mint-new`, `mate`, `edition` | refusal, Task 1 | in `support.sh`, once; the engine sends its text in `detail`, `texts.py` does not repeat it |
| `live`, `dpkg-broken`, `held`, `removes`, `no-meta`, `source-line`, `offline`, `source`, `disk`, `solver` | problem that stops, Task 2 | one sentence with the names or numbers of `detail`, and the command to copy where Task 2's table has one |
| `mint-target` | problem that stops, Task 5 | "Mint đã có bản mới hơn 22.3, CaramOS 1.7 chưa chuyển được máy lên bản đó." |
| `mint-mirror` | problem that stops, Task 5 | "Kho phần mềm mà máy đang dùng chưa có Linux Mint 22.3. Bạn mở Nguồn phần mềm, chọn kho khác rồi bấm Kiểm tra lại." |
| `foreign-source`, `battery`, `metered` | problem that does not stop, Task 2 | one sentence |
| `busy` | no problem but the message `{"type":"wait"}`, Task 2 | "Máy đang cài phần mềm khác, chờ xong rồi làm tiếp." |
| `ready`, `off`, `missing` | state of Timeshift, Task 6 | the Timeshift row below; `missing` reads as `off`, without the button |
| `snapshot-failed` | question, Task 6 | "Chưa tạo được bản sao lưu." with "Làm tiếp không cần bản sao lưu" and "Dừng lại" |
| `converted` | result, ok; `left_out` has the recommended apps that could not be installed | "Máy đã là CaramOS", page below; with `left_out` also "Riêng hw-probe và fastfetch chưa cài được, lúc nào cần thì bạn mở terminal và chạy:", and on a line of its own `sudo apt install hw-probe fastfetch` |
| `stopped` | result: the person chose "Dừng lại" | "Máy vẫn là Linux Mint như cũ." |
| `fetch-failed` | result: the network, or the disk while downloading | "Chưa tải đủ, máy vẫn là Linux Mint như cũ. Phần đã tải được giữ lại." |
| `undone` | result: no package of CaramOS came, on a computer that was on 22.3 already, and the person's files are back. Packages of Ubuntu, Mint and the PPA that came meanwhile stay; the log, and so "Chi tiết", names them | "Chưa chuyển được, máy vẫn là Linux Mint. Các tệp của bạn đã trở về chỗ cũ. Vài phần mềm vừa cài thêm có thể vẫn còn trên máy, bạn xem tên ở phần Chi tiết." |
| `half` | result: packages are there, but not all of CaramOS's own, or dpkg is in the middle of one | "Chưa chuyển xong", page below |
| `upgraded-only` | result, Tasks 4a and 5: Mint's upgrade went through, the install of CaramOS did not begin | "Máy đã lên Linux Mint 22.3 nhưng chưa chuyển sang CaramOS." |
| `internal` | result: an error of our own before the first change | "Chương trình gặp lỗi, máy vẫn là Linux Mint như cũ." and the path of the log |

**The words on the offer page** (exact; numbers from the offer; English written separately in `texts.py`):

> **Chuyển máy này sang CaramOS**
> Linux Mint trên máy sẽ thành CaramOS 1.7. Bạn không phải cài lại máy.
>
> **Vẫn giữ nguyên:** tài liệu, ảnh và mọi thứ trong thư mục của bạn; các ứng dụng đang có, kể cả Flatpak; kho phần mềm bạn tự thêm.
> **Sẽ đổi:** giao diện của mọi tài khoản trên máy (thanh tác vụ, menu, hình nền, phím tắt), bộ gõ tiếng Việt, và cách máy nhận bản cập nhật. Cài đặt giao diện cũ được cất lại, sau này lấy ra được.
> **Cần tải** khoảng 850 MB, **cần trống** khoảng 2,9 GB. Xong thì máy cần khởi động lại.

With another input method (`Offer.input_methods`), after "Sẽ đổi": "**Bộ gõ:** máy đang có Bamboo (IBus). Sau khi chuyển, mọi tài khoản gõ tiếng Việt bằng Lotus thay cho nó. Bamboo (IBus) vẫn nằm trong máy, và khi bạn lấy lại giao diện Mint thì bộ gõ cũ cũng trở lại." With several: "Bamboo (IBus) và Unikey (Fcitx 5)". Below 22.3, before "Cần tải": "**Máy sẽ lên Linux Mint 22.3 trước,** đúng các bước nâng cấp của Mint. Máy chủ tải phần mềm trở về mặc định của Mint." and, when some are installed, "Bản nâng cấp này gỡ: synaptic, gdebi." The Timeshift row: a ticked box "Tạo bản sao lưu bằng Timeshift trước khi đổi", or, when nobody has set it up, "Máy chưa bật sao lưu Timeshift. Không có bản sao lưu thì bạn vẫn đưa được cả máy về Linux Mint, kèm giao diện và bộ gõ cũ. Riêng bộ gõ fcitx5 và vài gói khác do CaramOS dựng lại thì vẫn ở trên máy cho tới khi Mint có bản mới hơn." (the words of way 3 of `data/cach-quay-lai.txt`; below 22.3 it adds "Máy cũng ở lại Linux Mint 22.3, không về lại Linux Mint 22.1 được.") with the button "Mở Timeshift". The text form says the same before its question. Last, in small type: "Chọn “Để sau” thì máy không đổi gì. Muốn bỏ hẳn gói này: `sudo apt purge caramos-convert`". Buttons: "Để sau", "Bắt đầu"; with a stopping problem only "Đóng" and "Kiểm tra lại", and each problem as one sentence plus the command to copy.

Result pages: "Máy đã là CaramOS" / "Bạn khởi động lại để bắt đầu dùng. Mỗi tài khoản nhận giao diện mới ở lần đăng nhập đầu tiên sau đó." / "Khởi động lại", "Để lát nữa", "Lưu cách quay lại". "Để lát nữa" shows, before the window closes: "Bạn nhớ khởi động lại trước đã nhé. Chỉ đăng xuất rồi đăng nhập lại thì chưa có giao diện CaramOS." "Lưu cách quay lại" writes the text of `way_back` to `~/Cách quay lại Linux Mint.txt`, as the person, and says where it is: a Timeshift copy that is put back takes `/var/lib/caramos` away and leaves the home. Failure before the install: "Chưa chuyển được, máy vẫn là Linux Mint như cũ", the reason, "Thử lại". Failure in the install: "Chưa chuyển xong", "Máy vẫn dùng được. Bạn bấm Thử lại, hoặc khởi động lại, máy sẽ tự làm nốt.", "Chi tiết" with the last 40 lines of the log, in which a command that did its work has one line.

**Decisions:** GTK 3, the system's theme and accent, no colours or cards of its own (`DESIGN.md`); 640 px wide, fits 768 px high at 125 % text. **The language** is Vietnamese when the first of `LC_ALL`, `LC_MESSAGES`, `LANG` that is set begins with `vi`, else English; a switch "Tiếng Việt / English" at the top changes every text of the window at once. The text form follows the same variables. All modules and icons are loaded before the line `ready`, because the package's files are gone at the end. During the work the window holds a GTK `IDLE` inhibitor, and closing it asks nothing: a line says "Bạn đóng cửa sổ này cũng được, máy vẫn làm tiếp. Xong thì cửa sổ mở lại." Progress is one bar for the whole, with the stage in words. The autostart entry starts `caramos-convert --reminder`, which leaves at once unless the journal exists or `/var/cache/caramos-convert/result.json` holds a result that nobody has seen (a conversion that ended at the boot without becoming CaramOS); with the first it offers "Thử lại", the second it shows once and notes in `~/.local/state/caramos-convert/seen`.

- [ ] **Step 1: Write the failing tests.** `test_texts.py`: every code of the table above has a Vietnamese and an English text, except the refusals; no "vui lòng", no emoji, no unfilled `{`. `test_person.py` (a stub `loginctl`): `test_active_seat_session`, `test_greeter_and_ssh_are_nobody`, `test_other_person_asked`, `test_environment_is_a_short_list` (an `LD_PRELOAD` in the person's environment does not arrive), `test_window_has_a_unit_of_its_own` (the command begins with `systemd-run --scope`; where a user manager runs, a oneshot unit of `systemd-run --user` opens a stand-in for the window and ends, and the stand-in still answers). `test_window.py` under `xvfb-run`: `test_ready_then_start_and_later_lines`, `test_close_before_start_is_later`, `test_close_during_work_sends_nothing`, `test_stopping_problem_has_no_start`, `test_names_are_text_not_markup` (a package name with `<b>`), `test_works_after_files_are_gone` (the module folder deleted after the first message → result page still opens), `test_result_stays_when_the_engine_ends`, `test_end_of_pipe_while_asking_closes`, `test_language_follows_lang_and_switches`, `test_way_back_is_saved` (a file with that name there → a number after it), `test_later_says_restart_first`, `test_input_method_row` (none, one, two). `test_cli.py`: the exit codes; `--check` on a machine that cannot convert; `test_yes_in_a_terminal_starts_the_unit` (a stub `systemctl`; the engine's stages are never called in this process), `test_yes_and_timeshift`, `test_yes_replaces_a_unit_that_only_asks`, `test_second_start_reads_once_and_ends` (both sentences), `test_reminder_leaves_without_a_journal`.
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** → pass. `tests/render_window.py --out DIR` makes the PNGs of every page, vi and en, light and dark, at 1366×768 and 1920×1080; look at each one, and put them in the PR.
- [ ] **Step 5: Commit.** `[build] caramos-convert: the window that asks first, and the text form (design 4.6; TC-CONV-13)`.

### Task 4a: Journal, files moved aside, accounts, install (stream P, size L; TC-CONV-09, 15, TC-MS-22)

The stage `caramos` as functions that can be called again after a cut, with its undo. Who calls them, and when, is Task 4b.

**Files:**
- Create: `src/caramos_convert/{journal,sources,accounts,locks,install,cut}.py`, `tests/{test_journal,test_sources,test_accounts,test_locks,test_install}.py`
- Modify: `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/system_update.py` (`run`), `packages/caramos-ota/tests/test_system_update.py`

**Interfaces:**
- Consumes: `View`, `Aside`, `packages` (Task 2).
- Produces the journal `/var/lib/caramos/converting`, whose **existence** is what Tasks 4b, 7 and 8 and `support.sh` ask for:

```json
{"schema": 1, "id": "<uuid>", "stage": "mint|caramos|finish", "edition": "cinnamon", "names": ["…"], "starts": 0, "upgrade": null,
 "moves": [{"from": "/etc/apt/sources.list.d/lotus.list", "to": "before-caramos/apt/lotus.list", "kind": "own"}],
 "left_out": {}}
```

```python
journal.read(root) -> Journal | None;  journal.write(root, journal) -> None;  journal.remove(root) -> None
sources.plan(root, items: list[tuple[Path, str]]) -> list[Move]            # (path, kind); gives each a free name in its folder
sources.move(root, journal, kinds: set[str]) -> None                       # what the journal lists and is not at its `to` yet
sources.put_back(root, journal, kinds: set[str]) -> None                   # what is at its `to`
accounts.write(root, ident: str) -> None;  accounts.remove(root, ident: str) -> None
locks.ota(root, timeout=600) -> ContextManager;  locks.dpkg(root, args: list[str], timeout=600) -> CompletedProcess;  locks.remove_ota(root) -> None
install.begin(view, names, edition, root, upgrade=None) -> Journal         # the first journal, with the whole list `moves`
install.stage_caramos(view, journal, root, progress) -> str                # "converted" | "undone" | "upgraded-only" | "half"; progress(percent, 100)
install.repair(view, root) -> bool                                         # used by Task 5 too
cut.point(name: str, root: Path) -> None;  cut.POINTS: tuple[str, ...]
```

- `journal.write`: temporary file, `fsync`, rename, `fsync` of the folder. `id` is the id of `accounts.json`; `upgrade` is Task 5's whole plan, or `null` on 22.3.
- **`moves` is made once,** by `begin`, before the first change: what `View.prepare` returned, with an `upgrade` Mint's two lists (Task 5), and, when `caramos-ota` is not installed (nothing, or only config files, in dpkg's status), `/etc/caramos-release` and `/var/lib/caramos-ota/migrations.json`. A repeated stage works from this list and never asks `prepare` again: after a cut the files at our four paths can be the ones that the new packages brought.
- **Right before the first journal `begin` calls `View.sync()`:** the lists, the packages and the sources of the view are what a start after a cut goes on with, and nobody else syncs them. It runs `sync --file-system` for the view's file system only, and for three minutes at most: `os.sync()` waits for every file system, also for a network drive that does not answer. It also leaves two lists in the private cache: the names of the packages that are there (`packages-before`), and those that apt's simulation says will newly come (`packages-to-come`, with `# end` as the last line, so that a list which a cut has damaged is known as one).
- **Kinds, and the folder of each** under `/var/lib/caramos/before-caramos/`: `own`, the person's Lotus source or key → `apt/`; `mint`, Mint's own lists (Task 5) → `apt-mint/`; `caramos`, a source or key of CaramOS's PPA → `caramos/`; `state`, the release file and the ledger → `caramos/`. The way back names the files of `own` and no others: an old Mint list put back would leave a 22.3 computer without updates, and CaramOS's PPA would offer its packages again.
- `cut.point(name, root)` is called before every write of this package's own Python code; `journal.remove`, `accounts.remove` and `locks.remove_ota` leave it to their caller, which has its own name for the moment. It does nothing, except when `CARAMOS_CONVERT_CUT` holds this name (`source-moved:2` for the second time) and the root is not `/`: then the process kills itself with SIGKILL. The names of this task: `journal`, `source-moved`, `accounts`, `before-apt`, `after-apt`, `before-repair`, `before-reinstall`, `marked-manual`, `put-back`; Tasks 4b and 5 add theirs. A name that is not in `POINTS` raises.

**Decisions, `stage_caramos`, in this order:**
1. The journal gets the stage `caramos`.
2. `sources.move` for the kinds `own`, `caramos` and `state`. With a release file or a ledger still there the new ledger is not seeded, and the computer would run 1.x migrations over the packages or refuse every later update. A file whose `to` exists was moved and its old path is left alone; one without its `to` is moved now, also after a cut. To another file system: copied to `<to>.part`, synced, the old one deleted, then renamed, so `to` never exists beside an old file that still waits; a `.part` whose old file is gone is complete and only gets its name.
3. `accounts.json` (S7): every account of `/etc/passwd` with uid 1000 to 59999 and a home folder that exists (one that refuses even root, a file system of the person's own, does), mode `converted`, `system` `converted`, `baseline` `{}`, the journal's `id`. An existing file is replaced only when its `id` is not the journal's. Accounts from a directory service are not in it; rule 5 of the runner takes them by their old home.
4. `apt-get install --no-download --no-install-recommends -y` with the view's options, the names and the four of step 7 (apt marks at once as manual what it gets by name; on a computer that stays `half` an `autoremove` would take them away otherwise), `DEBIAN_FRONTEND=noninteractive`, `NEEDRESTART_SUSPEND=1`, `--force-confdef`, `--force-confold`, `APT::Status-Fd` for the bar. `--no-remove` in every apt call of this stage: the person agreed to an offer without a removal, and those of Mint's own upgrade are over by now.
5. If it fails, `repair`: `dpkg --configure -a`, `apt-get -f install --no-download`, half-installed packages again with `--reinstall`. When all is in order after that and each name of step 4 is installed, only a program of the person failed after the install (`DPkg::Post-Invoke`), which it does each time: go on with step 6. Else step 4 once more. If it fails again, `repair` once more, for the packages of Ubuntu and Mint that came and stay. **Then without the apps that keep it from getting through** (decision 48, 23/12/2026): a package that dpkg has in the middle is removed when it is in `packages-to-come` and not in `packages-before`, and CaramOS can be there without it (with a damaged or missing list nothing is removed); what CaramOS cannot be without is installed alone (the meta, `mint-meta-<edition>`, the four of step 7, `caramos-gtk-trim` and the two panel plugins of the Xfce edition), then each recommended app by itself. An app that fails is removed again, goes from `names` to `left_out` of the journal with the reason, and has one line in the log; no later try begins with it again. **Not when the reason passes** (`PASSING`: dpkg's lock, a file that is not in the cache, a full disk): then the app stays in `names`, the loop ends, and the result is `half`. When everything else is there and dpkg is clean, go on with step 6. Nothing that was on the computer before, or that the person installed between two tries, is ever removed: with such a package in the middle, or one that does not go, it ends as below. If then **no** package that makes a CaramOS is in dpkg's status (`caramos-ota`, `caramos-branding`, `caramos-settings-*`, `caramos-desktop-*`; every other one a Mint can have by itself: the App Center, or `caramos-gtk-trim` of a removed 1.6): undo, i.e. put back the kinds `own`, `caramos` and `state`, remove `accounts.json` and the journal. The kind `mint` is never put back here: a computer that runs 22.3 by now would get no more updates from the old release's list, and nobody would be told. The result is `upgraded-only` when the journal has an `upgrade`, else `undone`. If a CaramOS package is there: keep the journal; result `half`. **`undone` means that the files are back, not that nothing changed:** packages of Ubuntu and of other sources that came with the install stay (dconf-cli, fcitx5, Lotus, vlc), as taking packages away is the greater risk. The log names them in one line.
6. Once more from the cache, with `--reinstall` and `--force-confmiss`: the package of each of our four files that is missing now or has other bytes, and each package of CaramOS with a configuration file for which dpkg's status still says `newconffile`. The first is the case after a caramos-ota that was removed and not purged: dpkg remembers its source file and takes the empty place for the person's wish. The second is what a power cut in the unpacking leaves. A file that a person has changed stays as it is. If that install fails and `repair` does not bring everything in order: `half`.
7. `apt-mark manual caramos-settings-common caramos-settings-<edition> caramos-branding caramos-ota`.

**The locks:**
- `locks.ota` holds `flock` on `/var/lib/caramos-ota/lock` (D-LOCK; the folder 0755 is made when it is missing, and the undo removes both when it made them). Task 4b holds it from the journal's first writing to the purge of our own package. caramos-ota's postinst starts two timers that fire at once on a computer that has been on for 20 minutes; without the lock a check or a system update would take dpkg's lock between two of our calls.
- **The system update respects that lock:** `system_update.run()` asks `auto_update.ota_busy()` after `skip_reason()`; while somebody holds the lock it logs so and returns `EXIT_RETRY`. Its unit then tries again after 15 minutes, up to four times, and after that with the next day's timer. It only asks and does not hold the lock itself, or the Update Center would be shut for two hours. This is caramos-ota's rule for everybody, not only for a conversion; it goes out with 1.7.0, before the first conversion.
- `locks.dpkg` is the only way this package calls bare `dpkg`: it waits up to `timeout` for a lock (`fcntl.lockf`) on `/var/lib/dpkg/lock-frontend` and runs dpkg with `DPKG_FRONTEND_LOCKED=1` while it holds it. apt calls take that lock themselves (`DPkg::Lock::Timeout`), so it is never held around them. A wait of ten minutes that was in vain (`locks.HELD`) ends the stage `caramos`: no repair and no second try wait as long again, because at a start of the computer nobody can log in meanwhile. When somebody takes the lock in the middle of a try, it is two waits at most.

- [ ] **Step 1: Write the failing tests.** `test_journal.py`: `test_synced_before_renamed`, `test_broken_journal_is_stage_caramos` (unreadable → the safe reading: go on with the packages, with a new `begin` that leaves out every path of a package that is already unpacked). `test_sources.py`: `test_moved_and_put_back_byte_for_byte` (mode and owner too), `test_modes_of_the_folders` (0711, the three in it 0700), `test_each_kind_in_its_folder`, `test_name_taken_gets_a_number`, `test_cut_between_journal_and_move` (listed and not moved yet → moved by the next run; on one file system and on two, there with a cut after each of the four steps), `test_moved_only_once` (a new file at the old path after a cut stays). `test_accounts.py`: `test_form_of_s7` (read back with the runner's own `read_accounts`), `test_who_is_listed` (uid 999, 1000, 59999, 60000, a missing home), `test_same_id_is_not_written_again`. `test_locks.py`: `test_dpkg_waits_for_the_lock` (a child holds `lock-frontend` for a second; the stub dpkg sees `DPKG_FRONTEND_LOCKED=1`), `test_ota_lock_keeps_a_check_away` (caramos-ota's own `acquire_lock`, with its paths in the root, ends with `EXIT_LOCK`), `test_system_update_stays_away` (`system_update.run` with the same path → `EXIT_RETRY`, no command run), `test_undo_removes_the_lock_folder`. In caramos-ota's `test_system_update.py`: `test_ota_lock_of_another_run_is_exit_75` (state file untouched; lock let go → the run goes on); `setUp` points `auto_update.LOCK_FILE` into the test's own folder, so no test looks at the host's. `test_install.py` with stub `apt-get`/`dpkg`: `test_order` (journal, files, `accounts.json`, apt), `test_repeat_leaves_the_new_sources` (cut after caramos-ota and `caramos-settings-common` are configured, then the stage again → their four files stay, byte for byte), `test_source_of_a_removed_caramos_ota_comes_back` (real dpkg in a `FakeRoot`: only its config files left), `test_leftover_release_file` and `test_leftover_ledger` (Review Focus 3; a real ledger without `seeded`, `caramos-ota` with only config files, then the real `caramos-package-helper seed` → `seeded` record and release file there), `test_ledger_of_an_installed_caramos_ota_stays`, `test_sources_back_after_refusal` (Review Focus 4), `test_undo_after_the_point_upgrade_keeps_zena` (`upgraded-only`; the list in `/etc` is still Mint 22.3's, the person's own source is back), `test_second_failure_with_packages_keeps_journal`, `test_file_with_other_bytes`, `test_marked_manual`, `test_every_point_is_named`.
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-convert test` → pass; in `packages/caramos-ota`, `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests -p 'test_system_update.py'` → pass.
- [ ] **Step 5: Commit,** two in one PR. `[build] caramos-ota: the system update waits while another run holds the lock (design 4.6)`, then `[build] caramos-convert: the install, with a journal that a power cut cannot lose (design 4.6; TC-CONV-09, TC-MS-22)`.

### Task 4b: The engine, the boot and the end (stream P, size L; TC-CONV-01, 02, 05, 08, 13)

**Files:**
- Create: `src/caramos_convert/{engine,dialogue,stopping,finish,boot_guard}.py`, `data/caramos-convert-resume.service`, `tests/{engines,test_engine,test_finish,test_boot}.py`
- Modify: `debian/rules` (the unit's link), `data/caramos-convert.service`, `src/caramos_convert/cut.py` (names `flag`, `way-back`, `converted-mark`, `journal-removed`, `before-purge`, `before-result`, `before-restart`)

**Interfaces:**
- Consumes: `View`, `run_checks`, `packages`, `Offer` (Task 2); the pipe, `answer.json`, `status.json`, the codes and `person` (Task 3); everything of Task 4a; `timeshift.state`, `timeshift.create` and `way_back.text` (Task 6).
- Produces: `engine.main(argv, *, root) -> int` (`--boot` for the boot unit); `engine.look(root) -> dict`, the offer or the refusal for the text form; `finish.run(journal, root, *, boot: bool, host=None) -> str` (`host`: the window, the lock and the inhibitor of the engine); the mark `/run/caramos-convert/converted`, which Task 7 reads.
- **Two stubs that raise `NotImplementedError`, for Task 5:** `engine.plan_upgrade(view, codename) -> dict`, called in every look on a machine below 22.3, before the offer; its answer goes into the journal as `upgrade`; and `engine.upgrade_mint(view, journal, root, progress) -> str`, the stage `mint`: empty when the machine is on 22.3 and the journal's stage is `caramos`, else the code of the result. Until then a machine below 22.3 gets the result `internal` before anything has changed.

**Read once, at the start:** `/run/caramos-convert/asked-by`; somebody else who opens the package during a conversion replaces it. **Edition and release** come from the journal when there is one, before that from `support.sh`.

**One engine.** Every engine, and `caramos-convert` in a terminal while it looks and asks, holds `flock` on `/run/caramos-convert/lock`. One that does not get it behaves as a second start (Task 3) and exits with 5. The stages from `fetch` on run only in the two units; `engine.main` refuses them anywhere else (`INVOCATION_ID` is not set, and the root is `/`). With an `answer.json` the engine opens no window, looks again by itself and starts when its offer has the same sha256; if not, it starts nothing, and the result is `stopped` with the difference in `detail`.

**From the yes to the first change:** after `fetch` and `snapshot` the engine runs the checks and the simulation once more. If the answer differs from the offer (a package held, a removal, less room), it sends a new offer and changes nothing. Otherwise `install.begin` writes the journal, and from here on every stage takes what it needs from there: the boot unit has no offer. The locks come before this second look, so nothing of caramos-ota gets between it and the journal. An offer that nobody can see any more, because the person has logged out, becomes the result `stopped` with the difference.

**What is downloaded** has the same names as the install, here and after "Thử lại": those of the offer and the four of Task 4a step 7. The install asks for a newer caramos-ota by its name; a download for the desktop package alone would not bring it.

**"Thử lại" with a journal** calls `prepare`, `update`, `fetch` and `View.sync()` before the stage: after a power cut in the first half minute the view's files can be empty, and the stage alone never gets out of that. Without a network it goes on with what is there. Somebody who opens the package again after a cut is not asked again, and needs no window: the yes was given.

**While it works:** a logind inhibitor `shutdown:sleep:handle-lid-switch` (without the last one a closed lid still suspends) and `locks.ota` are held for the stages `mint`, `caramos` and `finish`, the inhibitor until right before the result is sent. After "Thử lại" caramos-ota may be installed and its system update at work, which asks for the lock only when it starts: with the lock in hand the engine sends `wait` for as long as `systemctl is-active caramos-ota-system-update.service` prints `active` (between two tries it prints `activating`, and nothing runs). On SIGTERM the engine lets the running apt call end and then stops.

**The end for the person:** after a result that is ok, or `stopped`, the engine ends; the window lives on in its own unit. When the person has closed the window meanwhile, the engine opens it again for the result, before the package is purged, and waits for its line `ready`, 30 seconds at most. After a failure it stays until the window closes or answers `retry`; so a page for `stopped` has no "Thử lại". A result that nobody could see goes into `/var/cache/caramos-convert/result.json` for the reminder. After "Để sau" it empties the private cache and ends.

**Stage `finish`:** wait until no other program holds dpkg's lock. Check that `caramos-desktop-<edition>` and everything it depends on are `ii`, that the four apt files are there with the bytes of the packages that own them (`dpkg --verify caramos-ota caramos-settings-common` names none of them; not compared with our copies, which can be older than the packages), that the ledger has a `seeded` record and `/etc/caramos-release` exists, that `/etc/os-release` says `ID` as caramos-ota's identity writes it, that dpkg has no package in the middle, whoever it is from, and that `apt-get check` passes. A recommended app in `left_out` is no reason against it (decision 48). If one of them fails, the journal stays and the result is `half`. Then: have a window that is loaded; leave D-FLAG (`touch`, if no postinst did); write the way back (Task 6) with the exact lines for the files in `moves` of the kind `own`; make `/run/caramos-convert/converted`; remove the journal; `locks.dpkg(["--purge", "caramos-convert"])`, whose postrm empties the private cache; let the inhibitor go; send the result with the text in `way_back`; last, `update` of the real lists when there is a network, so that the machine knows its new sources. With `boot` there is no window and no `update`, which a bad network could draw out before the login: right after the inhibitor, restart. A failure after the journal is gone is logged, not shown, and never skips a later step. No `dconf update`, ever.
- **Nobody comes back after a cut between the journal and the purge:** the package would stay for good. So the two things that can take long, dpkg's lock (10 minutes) and a new window (30 seconds), come before the journal goes.
- **"Khởi động lại" works the moment it appears:** with the inhibitor still there logind would ask the person for an administrator's password. A restart at that moment costs nothing: the purge is over, and SIGTERM ends this one `update` at once instead of waiting for it. The lists stay as they were, and caramos-ota's next check renews them. The engine loads all its modules before the purge.

**The boot unit** `caramos-convert-resume.service`: `Type=oneshot`, `ConditionPathExists=/var/lib/caramos/converting`, `After=local-fs.target dbus.service`, `Before=display-manager.service systemd-user-sessions.service caramos-ota-boot-update.service`, no dependency on the network, `TimeoutStartSec=infinity`; it is there through a link that the package ships in `/usr/lib/systemd/system/multi-user.target.wants/`. It counts `starts` up before it works, repeats the stage of the journal from the cache, and says on the boot screen "CaramOS đang hoàn tất việc cài đặt, đừng tắt máy." (no letter with a hook above: Plymouth shows those as boxes).
- **Through:** the packages are made for a restart after the install (dconf's keyfiles, the Lotus server and D-FLAG wait for one), so the engine says "Xong. Máy sẽ tự tắt rồi bật lại một lần, sau đó vào CaramOS." ("khởi" has a hook above) and runs `systemctl --no-block reboot` as its last act. The journal is gone by then, so this happens once.
- **Not through:** it exits, and the login comes. After three starts without success it exits at once at every further start, and the reminder window offers "Thử lại", which sets `starts` to 0 and may use the network. A result that is neither (`upgraded-only`, `undone`) goes into `/var/cache/caramos-convert/result.json` for the reminder, without a restart.
- **It never waits for itself:** a package script that calls `systemctl start` for a unit ordered after `multi-user.target` would wait for this unit, which waits for that script, and nobody could log in. caramos-ota had exactly this fault. `boot_guard.py` is a copy of D-GUARD (caramos-ota may not be there yet) with `UNIT = "caramos-convert-resume.service"`; it runs beside the engine only with `--boot`. A test keeps both files equal except for that line and the docstring.

- [ ] **Step 1: Write the failing tests.** `test_engine.py`: `test_later_leaves_nothing` (Review Focus 2; the cache is empty), `test_nobody_logged_in_changes_nothing`, `test_changed_machine_is_checked_again` (a package held between offer and start → a new offer, no install), `test_second_engine_shows_status` (one lock, two processes → exit 5, journal and view untouched), `test_text_form_survives_its_terminal` (an `answer.json`, the program that wrote it killed → the engine goes on to the end), `test_answer_for_another_offer_starts_nothing`, `test_stages_only_in_a_unit`, `test_sigterm_waits_for_apt`, `test_closed_window_opens_again_for_the_result`, `test_retry_after_a_failure`, `test_stage_is_ask_while_it_waits_for_retry` (then the package's postinst with this `status.json` restarts the unit), `test_asked_by_is_read_once`, `test_ota_lock_is_held_from_journal_to_purge`, `test_retry_waits_for_a_running_system_update` (a stub `systemctl`: `active` waits, `activating` does not). `test_finish.py`: `test_seed_is_checked` (a ledger without `seeded`, or no release file → `half`, journal there), `test_four_files_are_checked` (each one missing, then with other bytes → `half`, the file named in `detail`; packages newer than our copies → ok), `test_no_dconf_update`, `test_way_back_names_own_files_only`, `test_waits_for_the_lock_with_the_journal`, `test_purge_waits_for_the_lock`, `test_order_of_the_end` (`ready`, mark, journal, purge, inhibitor gone, result, `update`; with `boot`: inhibitor gone, restart, no `update`), `test_restart_right_after_the_result` (SIGTERM during `update` ends the engine within a second), `test_failed_purge_still_restarts`. `test_boot.py`: `test_boot_text_has_no_hook_above` (NFD, no U+0309, both sentences), `test_restarts_once_after_success` (a stub `systemctl`; the second start finds no journal), `test_no_restart_without_boot`, `test_fourth_start_lets_the_login_come`, `test_waiting_systemctl_is_let_go` (caramos-ota's own test cases for the guard, with this unit's name), `test_guard_is_the_same_code`.
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** → pass; `systemd-analyze verify` on both units → no output.
- [ ] **Step 5: Commit.** `[build] caramos-convert: the engine, and a cut conversion that finishes itself at the next start (design 4.6; TC-CONV-01, 13)`.

### Task 5: Mint 22.0, 22.1 and 22.2 go to 22.3 first (stream P, size M; TC-CONV-03)

**Files:**
- Create: `src/caramos_convert/mint_upgrade.py`, `src/caramos_convert/support.py` (what the engine asks `support.sh`, for both modules), `tests/test_mint_upgrade.py`, `tests/data/mint-upgrade-info/` (the four text files and `info` of 1.3.0, GPL, named in `debian/copyright`)
- Modify: `view.py` (`prepare(release=…)`, `ahead`, `unpack`, `versions`), `offer.py`, `checks.py` (the plan is made there), `install.py` (`apt`, `take_back`, `begin_again`), `journal.py`, `engine.py` (`mint_upgrade.run` in place of the stubs of Task 4b), `cut.py` (names `before-upgrade`, `after-upgrade`, `after-removals`, `stage-caramos`), `.github/workflows/pr-checks.yml` (`python3-apt` for the tests)

**Interfaces:**
- `plan(view: View, codename: str) -> MintUpgrade` (`codename: str`, `sources: str`, `upgrades, additions, removals, replaced: tuple[str, ...]`, `before: str`), which goes into the journal as `upgrade`: after a cut `/etc/linuxmint/info` may say `zena` already, for which Mint's data has no folder, so a repeated stage never calls `plan` again; `run(upgrade, view, journal, root, progress) -> None`; raises `MintUpgradeError(code)` with one of the codes `mint-target`, `mint-mirror`, `upgraded-only`, `undone`, `half` (Task 3's table).
- `use(view, upgrade | None)` says which computer the view stands for: `View.ahead` (what comes with Mint's upgrade) and `View.allowed_removals`. `checks.look` sets it from the plan, `run` takes it away at its end, and the engine sets it from the journal.
- `fetch(view, names, progress)` downloads for both stages; the engine calls it wherever it downloads.
- `again(view, broken, root)` makes a new plan and a new journal for a computer below 22.3 whose journal cannot be read, when the person tries again with a network. A start of the computer leaves such a one alone (`half`), and so does a new plan that fails: CaramOS's packages must not come on a Mint between two releases, and `install.begin_again` refuses there whatever plan the view has. A stage with such a new plan never ends in `undone`, because nobody knows what the computer was before.

**Decisions:**
- **Our own steps with Mint's data,** not Mint's program: that one needs a window, its own daemon and the network in the middle, and says nothing when a step fails. The steps, their order and the filter are those of "Facts", and the module's docstring names Mint's file and version they were read from.
- The data comes from the newest `mint-upgrade-info` in the view: downloaded there (apt checks the signature), unpacked with `dpkg-deb -x` into a new folder, nothing installed. The folder of the machine's codename must exist and its `info` must say `target_codename = zena`. Without the folder, or with 22, 22.1 or 22.2 as the target, the data is from the time before 22.3 and the mirror of this computer is behind: `mint-mirror`, which stops and asks for another mirror. Any other target is `mint-target`, which stops: Mint has moved on to a release CaramOS does not know. It is `mint-target` too when the `base-files` that Mint's new sources offer is not 22.3's.
- **The plan is made inside the checks** (`checks.look`), so that a full disk, no network or a source that does not answer is said first and in its own words. An old mirror that is gone hinders nobody when Mint's data came from elsewhere: only the new sources count.
- **The view for such a machine** has Mint's new `official-package-repositories.list` in place of the old one. So the offer's simulation is the joint one (upgrades, additions, meta, recommends), and `fetch` gets everything for both stages. What may go, and is in `Offer.removes`: those of `removals` that are installed, not held, and that no other program of the person needs; and `replaced`, older parts of the upgraded packages that cannot stay beside the new ones. Mint's list does not name the latter: `cinnamon-screensaver` 6.6 breaks `libcscreensaver0`, which every 22.0 with Cinnamon has, so without them no such computer could be converted.
- **An addition of Mint's that would take away a program on no list, or that cannot come, is left out** and named in the log: `power-profiles-daemon` conflicts with `tlp` and `laptop-mode-tools`, which people have on laptops. Mint's program would take those away without a word; additions are extras and do not make a 22.3.
- What makes a 22.3 (`base-files`, `mint-info-<edition>`, `cinnamon`) is in the upgrade also when the person holds it. The checks then say `held` before the yes; Mint's program leaves it out without a word.
- The upgrade list comes from `python3-apt` with the same calls as Mint's program, in a child process with the view's configuration, because an apt cache opened once keeps its configuration.
- **One download for both stages, in two questions to apt:** everything together, then Mint's part alone. With CaramOS's packages in the question apt can choose another package for an `a | b` of Mint's than it does without them. What the second look finds newer is fetched before the journal is written.
- **`run`:** journal stage `mint`; `sources.move` for the kind `mint`, that is the old `official-package-repositories.list` and `official-source-repositories.list`, into `before-caramos/apt-mint/`, not deleted; the new list in place. Nothing ever tells the person to put these two back: with the old release's list a 22.3 computer gets no more updates, and apt reports no error. Then upgrade and additions in one apt call from the cache, and once more each of these packages whose configuration file a power cut has left without its checksum (Task 4a, step 6); removals in a second, after the check of the release (one that fails is no reason to stop); `update-grub` and `adjust-grub-title` (a failure is logged). Success is `22.3 zena` from `caramos_convert_release`, and `cinnamon` 6.6 on Cinnamon. The `codename` for `plan` comes from there too: a Mint that had caramos-ota 1.x keeps an info file that says `zena` from the beginning and never `RELEASE=22.3`. Then the stage becomes `caramos`, and the simulation runs once more: a removal or an error now ends with `upgraded-only`: "Máy đã lên Linux Mint 22.3 nhưng chưa chuyển sang CaramOS", journal removed, plain Mint 22.3.
- **A failure in the stage `mint`** is repaired with `install.repair` (Task 4a). If that fails too, the journal stays and the result is `half`, unless no package has changed yet (`before` in the plan stands for the name, version and state of every one): then the kind `mint` goes back, the journal goes, and the machine is what it was (`undone`). This is the only place that puts `mint` back. When every package is 22.3's and `caramos_convert_release` still says something else (somebody has changed `/etc/linuxmint/info`, which an upgrade then keeps), the result is `upgraded-only`: a second try could not do better.

- [ ] **Step 1: Write the failing tests:** `test_data_leads_to_zena` (1.3.0's folder through the `xia` and `zara` links), `test_older_data_stops` (1.2.9's `target_codename = zara` → `mint-mirror`), `test_filter_is_mints` (six packages in two local repositories with `Origin: linuxmint` and `Origin: Ubuntu`; romeo, blacklist and kernel left out), `test_mirror_file_kept_aside`, `test_way_back_never_restores_an_old_release` (a machine from 22.1, whole way with stubs: no line of the text it gets names `apt-mint`, `official-package-repositories.list` or a release before `zena`), `test_removals_only_mints`, `test_fetch_covers_both_stages` (after `fetch` both stages run with the repositories deleted), `test_cut_between_stages_is_plain_22_3`, `test_repeat_uses_the_plan_in_the_journal` (cut after `info` says `zena`), `test_failure_before_any_package_puts_sources_back`, `test_info_must_change` (`/etc/linuxmint/info` still old → error, not success), `test_mint_that_had_caramos_ota` (22.1 with the info file of 1.5.4.12: data of `xia`, success with that file unchanged), `test_kernel_untouched`.
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** → pass.
- [ ] **Step 5: Commit.** `[build] caramos-convert: Mint 22.0 to 22.2 go to 22.3 first, with Mint's own data (design 4.6; TC-CONV-03)`.

### Task 6: A restore point, and the way back in words (stream T, size S; TC-CONV-16)

**Files:**
- Create: `src/caramos_convert/{timeshift,way_back}.py`, `data/cach-quay-lai.txt`, `tests/{test_timeshift,test_way_back}.py`

**Interfaces:**
- `state(root=Path("/")) -> str`: `ready` (a `backup_device_uuid` in `/etc/timeshift/timeshift.json`), `off` (installed, not set up), `missing`.
- `create(log) -> None`: `timeshift --create --comments "Trước khi chuyển sang CaramOS" --tags O --scripted`; `TimeshiftError` with its last line when it exits with another status than 0 or prints no snapshot name.
- `way_back.text(own: list[tuple[str, str]], left_out: Sequence[str] = ()) -> str`: `cach-quay-lai.txt`, Vietnamese, then English, with one line `sudo mv <from> <to>` for each of the person's own files (`own`: where it lies now, where it was), quoted for the shell; without any, that step is left out. With `left_out` a sentence near the beginning names the apps that could not be installed, with the command: a start of the computer that finishes a conversion shows no page. `finish` (Task 4b) writes it to `/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt` (0644, in the folder that is 0711) and hands it to the window.

**Decisions:** we never set Timeshift up: where the copies go is the person's choice. A failed snapshot is the question `snapshot-failed` ("Làm tiếp không cần bản sao lưu" / "Dừng lại"). The text file has three ways, in this order:
1. **Only the look and the input method:** `caramos-restore-mint-look`, log out, log in.
2. **The whole computer:** first (1) in every account, then restore the Timeshift copy named "Trước khi chuyển sang CaramOS".
3. **Without a copy:** first (1) in every account, then `sudo apt purge 'caramos-*'`, the `sudo mv` lines for the person's own source files, `sudo apt update`. With two honest lines: fcitx5 and other packages that CaramOS rebuilt stay until Mint has newer ones; a computer that was on Mint 22, 22.1 or 22.2 stays on 22.3, and its old Mint list must not be put back.

A last part gives the commands for somebody who did (2) before (1), whose home still has CaramOS's settings: `dconf load / < ~/.local/share/caramos/before-caramos/dconf.ini`; copying `spices`, `panel` and `xfconf` back; for the input method `rm -f ~/.config/environment.d/90-fcitx5-lotus.conf ~/.config/caramos/input-method`, then `input-method/xinputrc` back to `~/.xinputrc`, `input-method/fcitx5` to `~/.config/fcitx5` and what is in `input-method/autostart` to `~/.config/autostart`, or removing the first two when the copy has none. That person no longer has the file in `/var/lib/caramos`. So the text begins with the sentence that a copy of it belongs somewhere else before (2) starts; the window saves one into the home (Task 3), and the page on the site has the same text (Task 13).

- [ ] **Step 1: Write the failing tests:** `test_state` (the three, and a broken JSON → `off`), `test_create_command`, `test_failure_is_an_error` (exit 0 without a snapshot counts as failure), `test_text_names_real_commands` (every command in the text exists: ours in the payloads or in the test's list `STILL_TO_COME = {"caramos-restore-mint-look": "Task 8"}`, which Task 8 empties; a name that is in both fails; the others in a fixed list), `test_own_files_line_by_line` (a path with a space; no file → no such step), `test_both_languages_have_the_same_commands`.
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** → pass.
- [ ] **Step 5: Commit.** `[build] caramos-convert: a Timeshift copy before the change, and how to go back (TC-CONV-16)`.

### Task 7: The runner waits, and Lotus takes over (stream R, size M; TC-RUN-11, TC-CONV-11, 17; after 2b Task 11 and 2c Task 9)

**Files** (all under `payload/caramos-settings-common/`, but the tests):
- Modify: `usr/lib/caramos/caramos_user_steps/{accounts,decide,main,convert}.py`, `etc/X11/Xsession.d/97caramos-user-steps`, `etc/profile.d/caramos-fcitx5.sh`, `usr/libexec/caramos/caramos-fcitx5-lotus-enable`, `tests/test_input_method.py` (the expected content of the last two)
- Create: `usr/lib/caramos/caramos_user_steps/input_method.py`, `etc/X11/Xsession.d/98caramos-input-method`, `tests/{test_user_steps_converting,test_user_steps_input_method}.py`

**Interfaces, waiting:**
- `accounts.CONVERTING = (Path("var/lib/caramos/converting"), Path("run/caramos-convert/converted"))`: the journal, and the mark of a conversion that is done since this start (gone after a restart). `decide(…, converting: bool)`, true when one of them exists: a new rule 0, before every other: `Decision(WAIT, 0, "waiting: the conversion is not finished, or the computer was not restarted yet")`.
- In the snippet 97 and in `caramos-fcitx5-lotus-enable`: when one of the two exists, nothing is started and nothing written (no Python, no stamp, no Fcitx default in the home, and ibus is not stopped). `/etc/profile.d/caramos-fcitx5.sh` sets nothing then either, so im-config still starts the person's own input method after "Để lát nữa" and a new login, or after a conversion that is not finished. Before the restart neither dconf's new keyfiles nor the Lotus server are in use, and an account that is converted then is stamped as done for good.

**Interfaces, input method** (`input_method.py`):

```python
def save(session: Session, folder: Path) -> str          # copies into folder/input-method/, returns "ibus" | "fcitx5" | "other" | "none"
def take_over(session: Session, root: Path) -> None      # after the look is applied
def give_back(session: Session, saved: Path, root: Path) -> None     # Task 8
```

- `convert._save` calls `save` before it writes `info.json`, and the word goes into it as `input_method`. `convert` calls `take_over` as its last step. The list of things that count as settings (an account without any gets no copy, 2b Task 11) gets `~/.xinputrc` and `~/.config/fcitx5`.
- **`~/.config/caramos/input-method`**, one word: `caramos` (Lotus took over an account that was converted) or `own` (Task 8 gave the person's own one back). No file: every other account, where nothing changes.

**Decisions:**
- **What is saved** in `before-caramos/input-method/`: `xinputrc`, `fcitx5/` (the whole folder), `autostart/` (login entries of the person whose program is `ibus-daemon`, `ibus` or `fcitx`). A file with the bytes of `/etc/skel` is CaramOS's and is not saved as theirs. The word: what `run_im` names in `~/.xinputrc` (`auto`, `default` and `none` count as no answer); else the last value of `GTK_IM_MODULE=` in `~/.profile` or `~/.xprofile`; else `fcitx5` when its `profile` has an input method that is not `keyboard-*`; else `none`. `fcitx` means `fcitx5` when `~/.config/fcitx5` exists. What is neither ibus nor Fcitx 5 is `other`. `~/.profile` and `~/.xprofile` are only read, never changed.
- **`take_over`,** each step so that it can run again: `~/.xinputrc` becomes `/etc/skel`'s; in a `~/.config/fcitx5/profile` that does not list `lotus`, the entries `unikey` and `bamboo` become one `lotus` (none of them there: it is added) and `DefaultIM=lotus`, every other input method stays (somebody may type Chinese too); a profile that lists `lotus` is not touched; without a profile the login program puts CaramOS's there. The saved login entries go. Last, the word `caramos`.
- **A line in `~/.profile`** (`GTK_IM_MODULE=ibus`) is read after CaramOS's `/etc/profile.d` and would win: programs would look for ibus, which is not running, and nobody could type Vietnamese. So `98caramos-input-method` (after the runner, so that it already works at the login that converts), only for the word `caramos`: read `/etc/profile.d/caramos-fcitx5.sh` again and, when that changed a value, call `dbus-update-activation-environment --systemd` with the seven names it sets (`GTK_IM_MODULE`, `QT_IM_MODULE`, `XMODIFIERS`, `INPUT_METHOD`, `SDL_IM_MODULE`, `GLFW_IM_MODULE`, `CLUTTER_IM_MODULE`). It does nothing when `~/.profile` or `~/.xprofile` is newer than the word's file: the person changed it after the conversion, and that counts.
- **`/etc/profile.d/caramos-fcitx5.sh`** sets nothing while one of the two files of `CONVERTING` exists, when the word is `own`, or when a request of Task 8 waits (`~/.local/state/caramos/restore-mint-look`). Only the shell's own `read` and `[`, no output on stderr (LightDM shows it to the person as an error), and nothing fails under `set -e` or without `HOME`. A 1.x computer gets the new file as any other new version: the old bytes are in `known-checksums.tsv`.

- [ ] **Step 1: Write the failing tests:** `test_user_steps_converting.py`: `test_waits_while_converting` (Review Focus 1: `accounts.json` lists the account, journal there → no stamp, no copy, home unchanged; journal gone, mark in `/run` there → the same; both gone → converted), `test_wait_beats_a_stamp`, `test_snippet_starts_nothing_while_converting` (a runner that writes a file; under `set -e`; both files), `test_login_program_waits_too` (a stub `killall` is not called), `test_own_input_method_until_the_restart` (the profile file sets nothing with either file there, and `70im-config_launch` starts ibus for the person with `run_im ibus`). `test_user_steps_input_method.py`, with the homes of the two people of TC-CONV-17: `test_ibus_person` (`.xinputrc` with `run_im ibus`, `GTK_IM_MODULE=ibus` in `~/.profile`, a login entry `ibus-daemon -drx`; then `/etc/profile`, `~/.profile` and the snippets 70, 97 and 98 in LightDM's order under `sh` → all seven values are those of the profile file, `GLFW_IM_MODULE=ibus` included, which is meant so; `~/.profile` byte for byte the same), `test_fcitx5_unikey_person` (`lotus` in place of `unikey`, `pinyin` stays), `test_lotus_person_keeps_the_profile`, `test_own_files_are_in_the_copy`, `test_skel_files_are_not_theirs`, `test_the_word_in_info`, `test_profile_edited_later_wins`, `test_activation_environment_is_told`, `test_cut_in_take_over_runs_again`, `test_profile_d_is_silent` (no `HOME`, no file, a folder in its place), `test_account_with_only_xinputrc_has_a_copy`. The table of `test_user_steps.py` gets the new argument.
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass; TC-RUN-10's limit still holds (the snippet 97 does two more `[ -e ]`, 98 one `read`).
- [ ] **Step 5: Commit.** `[build] caramos-settings-common: no account is converted before the restart, and Lotus takes over from another input method (design 4.3; TC-RUN-11, TC-CONV-17)`.

### Task 8: `caramos-restore-mint-look` (stream R, size L; TC-RUN-12, TC-CONV-14, 17)

**Files:**
- Create: `payload/caramos-settings-common/usr/bin/caramos-restore-mint-look`, `…/caramos_user_steps/restore.py`, `payload/caramos-settings-common/etc/X11/Xsession.d/69caramos-restore-input-method`, `tests/test_user_steps_restore.py`
- Modify: `…/caramos_user_steps/{main,convert,input_method}.py`, the 97 snippet, `payload/caramos-settings-xfce/etc/X11/Xsession.d/62caramos-xfce-defaults`; `packages/caramos-convert/tests/test_way_back.py` (empty the list `STILL_TO_COME`, when Task 6 is merged)

**Interfaces:**
- The command, as the person, not root: without a saved copy "Tài khoản này không có cài đặt Mint nào được cất lại.", exit 1; else it asks once in the terminal (`--yes` skips it), writes the request `~/.local/state/caramos/restore-mint-look` (three words: the copy's id, a new id of the request, the number of tries) and says "Bạn đăng xuất rồi đăng nhập lại, giao diện Mint và bộ gõ cũ sẽ trở lại." (without "và bộ gõ cũ" when the copy's `input_method` is `none`). `--cancel` removes the request. Nothing else happens in the running session: Cinnamon would write its own values back.
- The snippet starts the runner when the request exists, also when the stamps are up to date; `main` calls `restore(session, saved: Path, *, root, deadline)` before `decide`, and removes the request when it is done. Three tries, counted in the request file, then it is given up with a log line.
- **The input method comes first, in a snippet of its own:** im-config decides in `70im-config_launch` with `~/.xinputrc`, long before the runner. So `69caramos-restore-input-method`, only when the request exists, runs `timeout -k 5 20 /usr/lib/caramos/user-steps restore-input-method`, which makes the copy of point 1 below and calls `input_method.give_back`. `/etc/profile.d/caramos-fcitx5.sh` sets nothing at this login either (Task 7).
- `convert._save` writes only `before-caramos/` today. It becomes `_save(session, ident, root, check_time, *, name="before-caramos")`, and `_move_aside` takes the name too. Its rule "a finished copy with this id is kept as it is" then serves the request as well: the first call of a request saves, the later ones keep.

**Decisions, in `restore`:**
1. The settings of now are saved first, with `_save(…, name="before-mint-look")` and the id of the request, so that a change of mind loses nothing. A CaramOS Look in use (`~/.config/caramos/look/active.json`) goes into that folder.
2. **dconf:** reset the keys of the dump of now, load `dconf.ini` with the profile that holds only the account's database.
3. **Mint's defaults for what the person never changed:** the CaramOS packages are still installed, so such a key would show CaramOS's default. For every key of `default_keys(root).dconf` that has a schema and is not in the saved dump, write Mint's value: `gsettings get` with `GSETTINGS_SCHEMA_DIR` at a temporary folder with all schemas and overrides except `zz_caramos*`, compiled by `/usr/lib/<multiarch>/glib-2.0/glib-compile-schemas` (part of `libglib2.0-0t64`), and `GSETTINGS_BACKEND=memory`. Paths without a schema need nothing: the lists that lead to them are Mint's again.
4. **Xfce:** the saved channel files replace the ones of now, `spices` and `panel` too. The file `~/.config/caramos/mint-look` makes `62caramos-xfce-defaults` leave `XDG_CONFIG_DIRS` as Mint sets it for this account, so the channels fall back to Mint's defaults and not to CaramOS's.
5. **The input method** (`give_back`): `~/.xinputrc`, `~/.config/fcitx5/` and the login entries of the copy replace the ones of now; what the copy does not have goes. `~/.config/environment.d/90-fcitx5-lotus.conf`, which CaramOS's login program wrote, goes when it has the bytes of `/etc/skel`. The word in `~/.config/caramos/input-method` becomes `own`, so `/etc/profile.d` sets nothing and Mint's im-config decides again. So that CaramOS's login program never runs for this account (it stops ibus and writes the defaults again), `~/.config/autostart/caramos-fcitx5-lotus-enable.desktop` gets `Hidden=true`; `org.fcitx.Fcitx5.desktop` there gets the same, unless the copy's `input_method` is `fcitx5`. An entry of the person with one of these names stays as it is. `take_over` (Task 7) removes the two again when the account is converted anew. No package is removed: the person's own input method is still installed.
6. The stamp stays as it is: later steps still run, and they only touch values that are old CaramOS defaults. One exception: when the conversion that made the copy was not finished, the restore writes it down as over, or the same login would convert the account again (23/12/2026).

- [ ] **Step 1: Write the failing tests:** `test_saved_values_come_back` (real dconf in `dbus-run-session`: the dump after equals `dconf.ini` plus the keys of point 3), `test_untouched_key_shows_mints_default` (a schema with a Mint override and `zz_caramos`), `test_present_settings_saved_first`, `test_cut_in_the_middle_runs_again`, `test_no_copy_says_so`, `test_root_is_refused`, `test_xfce_defaults_off_for_this_account_only` (the 62 snippet under `sh`, two homes), `test_not_converted_again_at_the_next_login`, `test_name_differs_from_caramos_restore_look` (TC-PKG-11), `test_ibus_person_gets_ibus_back` and `test_fcitx5_unikey_person_gets_unikey_back` (the homes of Task 7, converted and given back; LightDM's order under `sh` gives the environment of the first day; files byte for byte; the login entries as above), `test_input_method_comes_before_im_config` (at the very login that restores), `test_login_program_does_not_run_again`, `test_second_request_saves_again` (another id; the older copy under another name), `test_cancel_changes_nothing`.
- [ ] **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run** → pass.
- [ ] **Step 5: Commit.** `[build] caramos-restore-mint-look: Mint's look back for one account (design 4.3; TC-RUN-12)`.

### Task 9: The whole way in a fake root, and every cut (stream P, size L; TC-MS-22, TC-CONV-09)

**Files:**
- Create: `packages/caramos-convert/tests/{test_whole,test_cuts}.py`, `.github/workflows/convert-cuts.yml` (paths: `packages/caramos-convert/**`, `packages/caramos-ota/debian/**`, `packages/caramos-desktop/{debian,lib}/**`, `packages/caramos-desktop/payload/caramos-settings-common/usr/lib/caramos/**`, the workflow itself; `timeout-minutes: 60`)
- Modify: `packages/caramos-convert/Makefile` (`test-cuts`)

**Interfaces:** `FakeRoot` with the engine's `root`; the real `caramos-convert` and the real `caramos-desktop` debs of this checkout, stamped as `pr-checks.yml` does; Mint's, fcitx5's and Lotus's packages from `fakepkg`, in a `copy:` repository (`aptrepo.py`, Task 2). **caramos-ota is a stand-in:** the scripts of the real package work on `/` and must never run here (`harness.py`, `extract`). `tests/ota_standin.py` packs the files of the real `.deb`, `caramos-package-helper` and the two PPA files with them, with a postinst that only makes `$DPKG_ROOT/var/lib/caramos-ota` and leaves D-FLAG, and the real postrm's `purge` through `$DPKG_ROOT`. The seed comes from `caramos-settings-common`'s own postinst and the identity from `caramos-branding`'s, both real. Where apt itself cannot install into a root without being root, the wrapper `tests/apt-in-root` takes the order from `apt-get -s` and calls the harness's dpkg; these two are the only stand-ins, and the README says so.
- **Where it is cut:** two sweeps. `kill_at` (T-FAKE) kills at every counted command **inside the maintainer scripts** that `failpoints` prepared. `CARAMOS_CONVERT_CUT` (Task 4a) kills the engine at every name of `cut.POINTS`, that is before each of its own writes: the journal, the files moved aside, `accounts.json`, the gaps between two dpkg calls, the purge of its own package. `kill_at` does not reach any of these.

- [ ] **Step 1: Write the tests.** `test_whole.py`: `test_both_editions` (all `ii`; ledger seeded, os-release CaramOS's, `accounts.json` readable, dconf flag there, `caramos-convert` gone; no `.dpkg-dist`), `test_apt_files_have_one_owner` (TC-MS-22: `dpkg -S` of the four files, also when a file with other bytes was at each of the four paths before; the person's `lotus.list` in `before-caramos/apt/`, not in `sources.list.d`; no Lotus or PPA entry twice), `test_from_22_1_xfce`, `test_other_ppa_untouched` (byte for byte), `test_apps_stay` (LibreOffice stands in for all: installed and manual before and after), `test_second_run_refused` (TC-CONV-08), `test_after_a_purge_it_converts_again`, `test_after_a_removal_it_converts_again` (caramos-ota removed, not purged: the ledger at the end is a seeded one), `test_way_back_after_22_1` (the lines of the text carried out: the person's source back, Mint's list still `zena`, no source of CaramOS's PPA). `test_cuts.py`: `test_every_cut_finishes_offline` (Review Focus 5: both sweeps over the stages `mint`, `caramos` and `finish`; repository deleted; `engine --boot` runs until it is through; the end state equals the uncut one, files and dpkg status; at least one kill in each stage by `kill_at`, and one at every name of `cut.POINTS`; a stub `systemctl` counts exactly one restart; from `before-purge` on, with the journal gone, nothing finishes the rest and nothing has to: converted, `caramos-convert` may still be installed, no restart by us), with a scenario for the names that a smooth way never reaches: an install that fails once (`before-repair`), one that fails for good (`put-back`), a caramos-ota that was only removed (`before-reinstall`), a machine from 22.1 (Task 5's), `test_login_at_every_cut` (Review Focus 1: at each cut the runner is asked for one account; it is never stamped before the journal and the mark in `/run` are gone, and converted once after), `test_cut_before_the_first_unpack_is_mint` (the whole root equal to the start, once the engine has undone it).
- [ ] **Step 2: Run** `make -C packages/caramos-convert test` (without the sweep, under 4 minutes) and `make -C packages/caramos-convert test-cuts` → pass. A fault found here is fixed in this PR, in the file of the task it belongs to, and named in its text.
- [ ] **Step 3: Commit.** `[build] caramos-convert: the whole conversion and a cut at every point, in a fake root (TC-MS-22, TC-CONV-09)`.

### Task 10: Mint machines for the VM runs (stream V, size M; no product code)

**Files:**
- Create: `tools/qa/convert/{README.md,make-vm.sh,drive.py,seed-person.sh,serve.py}`, `tools/qa/tests/test_convert_tools.py`

**Decisions:**
- **ISOs** from Mint's mirrors, each checked against a sha256 pinned in `make-vm.sh`, which was compared with Mint's signed `sha256sum.txt`: 22, 22.1, 22.2 and 22.3 Cinnamon and Xfce as needed, 22.3 MATE, LMDE 7, 21.3, 27. About 30 GB: fetched one at a time and deleted after the base disk is made. Before the first download, ask the controller for the place on the disk.
- **Machines:** `caramconv-<name>`, 4 GB, 2 CPUs, a 30 GB qcow2 on a base disk; made with an unattended install (preseed), then a snapshot `clean`. Only names with this prefix are ever touched by the scripts (`test_only_own_domains`). One runs at a time (`make-vm.sh start` refuses when another of them runs).
- **`seed-person.sh`:** qa.md 2.4's "đã chỉnh" list for Mint, a third-party PPA, a Flatpak, a second account, documents with a sha256 list. With `--input-method`, two more accounts: `gobamboo` (ibus-bamboo, `~/.xinputrc` with `run_im ibus`, `GTK_IM_MODULE=ibus` and its companions in `~/.profile`) and `gounikey` (fcitx5-unikey, set up through its own window).
- **`serve.py`:** the test page on the VM network, so "download and open" is what a person does; the packages come from the test PPA through `/etc/caramos-convert.d/test.sources`. It also serves a small apt repository with one made-up package, `caramconv-late-unit`, whose postinst runs `systemctl start` for a unit ordered after `multi-user.target` (Task 12 step 2).
- **`drive.py`:** opens the `.deb` with the machine's own program (Captain, or gdebi), clicks through by AT-SPI, takes a picture of each page.
- **On the first machine of each release:** compare `dpkg-query -W` with the `Depends` of Task 1. A package that is missing there goes to Task 1's owner before Task 11 starts. On the first machine with Captain and the first with gdebi: a picture of what a person sees when the preinst refuses, without opening "details".

- [ ] **Step 1: Write the test** `test_only_own_domains`, `test_every_iso_is_pinned`, `test_no_real_server_in_serve`. **Step 2: Implement; make** `caramconv-m223c` and convert nothing yet: Captain opens the package of Task 1, the window or the refusal appears.
- [ ] **Step 3: Commit.** `[build] QA: Mint machines for the conversion runs (qa.md 2.3)`.

### Task 11: The supported machines (stream V, size L; VMs; TC-CONV-01 to 03, 05 to 08, 11 to 20, TC-RUN-11, 12, TC-OTA-09)

**Files:** Modify: `docs/caramos-1.7-packages/qa-runs/phase-3.md` (new), `tools/qa/convert/golden-allow.txt`

Needs an ISO of 1.7 from packages as the thing to compare with, and the packages of 1.7.0 on the test PPA. **The upload** is the controller's, with the owner's OK, each step when the one before is Published: `make -C packages/caramos-artwork upload-test`, unless this version is there already; `make -C packages/caramos-desktop upload-test N=<n>`; `make -C packages/caramos-ota upload-test N=<n>`. Where the release plan's `make upload-test N=<n>` at the top of the repository exists, it sends everything in this order. **Not before test builds of `caramos-desktop` and caramos-ota can go to the test PPA:** as long as `caramos-desktop`'s `upload-test` signs for the main PPA, the one of all users, nothing is uploaded and this task waits. `make -n` first shows it: the only target it may print is `ppa:vietnamlinuxfamily/caram-os-test`.

Order, one machine at a time:

| Run | Machine | Cases |
|---|---|---|
| 1 | QA-M223-C, customised, on for more than 20 minutes before the start | CONV-01, 05, 06, 07, 08, 11, 12, 13, 14; RUN-11, 12; OTA-09 (a next test build arrives by OTA). The page with "Khởi động lại" is still there a minute after `caramos-convert.service` ended, and works. On a second copy the button is pressed the moment it appears, by a person who is no administrator: no password is asked, and after the restart no `caramos-convert` is left. During the install `systemd-inhibit --list` names the conversion, and "Tắt máy" and `systemctl suspend` by the person are held back; `systemctl stop caramos-convert.service` in the unpacking of another copy lets dpkg end, and the next start finishes. "Để lát nữa", log out, log in: nothing is converted; after the restart it is. `caramos-convert` is purged although caramos-ota's timers fired. The install has to take longer than 90 seconds, which the test packages alone may not: `systemctl --failed`, `dpkg --audit` and `apt-get check` name nothing afterwards |
| 2 | QA-M223-X, two accounts | CONV-02, 11, 14, 15 (no Lotus before); the real xfconfd reads the restored channels; `xfconf-query -r` |
| 3 | copies of run 1's base | CONV-15: `lotus.list` under another name; a line in `sources.list` |
| 4 | QA-M220-C, QA-M221-X, QA-M222-C | CONV-03; on QA-M221-X also way (3) of CONV-16: Mint's source still says `zena` afterwards, and `apt update` finds newer packages of 22.3 |
| 5 | run 2's machine | an xrdp login and a guest session as the first login after the conversion; an account that never logged in (CONV-11: no copy, or one that holds only what `96caramos-cinnamon-effects` wrote a moment before, because this VM has no graphics driver) |
| 6 | run 1's machine, before and after | CONV-16: look back, then packages purged, own sources back, `apt update` clean; and the Timeshift way, followed from the copy that "Lưu cách quay lại" made in the home. The size of the Timeshift copy: when it holds `/var/cache/caramos-convert`, the disk check counts the download twice (Task 2) |
| 7 | a copy of run 1's base | an account with an encrypted home (ecryptfs) that is logged out during the conversion; an account logged in twice by fast switching |
| 8 | a copy of run 1's base with `seed-person.sh --input-method` | CONV-17: `gobamboo` and `gounikey` type "Tiếng Việt" in a GTK program, a Qt program, Chrome and the terminal, by Telex: before the conversion, after it (Lotus), and after `caramos-restore-mint-look` (their own). The offer page names both input methods. After each login one input method runs, not two. Once also before the restart ("Để lát nữa", log out, log in): both still type with their own |

- [ ] **Step 1:** Runs 1 to 8. For each: `qa_golden.py capture` before and after, the pictures, `/var/log/caramos-convert.log`, minutes and MB for the record. The minutes of the install and the sizes go into the texts of Task 3 if they differ by more than a third.
- [ ] **Step 2:** Compare with a machine from the ISO (M4 item 2); every difference is fixed or gets a line with its reason in `golden-allow.txt`.
- [ ] **Step 3: Record** in `qa-runs/phase-3.md`. A failed case is a bug: fixed in a PR of its own, the case repeated from the snapshot.
- [ ] **Step 4: Commit.** `[docs] 1.7 phase 3: conversion runs on Mint 22.0 to 22.3`.

### Task 12: Refusals, cuts and the boot (stream V, size M; VMs; TC-CONV-04, 09, TC-BOOT-04)

- [ ] **Step 1: Refusals:** MATE 22.3, LMDE 7, 21.3, 27: the package opened with the machine's own installer; the words a person sees without opening "details"; `qa_golden.py diff` empty. If the notification does not appear on one of them, record it; the refusal itself must hold. The programs are those of Task 10's pictures.
- [ ] **Step 2: Cuts,** on QA-M223-C and QA-M221-X, `virsh destroy` of our own domain: during the download; in the unpacking of `caramos-artwork` with the disk limited to 120 IOPS; in a postinst; during `mint`; and the network cable out from the second cut on. After each start: finished without a person, one automatic restart before the login, then the login; the account converted once, and Lotus types at that first login. A picture of the boot screen with each of the two sentences: no box in place of a letter, also without Plymouth. One cut in the purge of `caramos-convert` itself: CaramOS starts, and what is left of the package goes with `sudo dpkg --configure -a` and `sudo apt purge caramos-convert`. One cut more with `caramconv-late-unit` in the cache and added by hand to `names` in the journal: the start does not hang, and the login comes within the time of the install. The network out during the download (CONV-09): clear words, "Thử lại" finishes.
- [ ] **Step 3: Full disk:** under the limit (stops before anything); filled up by another program during the install (journal kept; room made; "Thử lại" finishes).
- [ ] **Step 4: TC-BOOT-04** on QA-M223-UEFI: UEFI, Secure Boot, a second system beside it. Windows 10 needs an image the owner provides; without one, a second EFI entry with Windows's own path stands in, and the case is recorded as partial.
- [ ] **Step 5: `caramos-real` is not converted:** it is CaramOS already. Python's start time at login on that machine is measured with the controller and the owner's OK, read only.
- [ ] **Step 6: Record and commit.** `[docs] 1.7 phase 3: refusals, power cuts and Secure Boot`.

### Task 13: The way to the public (stream G, size S; waits for the owner)

**Files:**
- Modify: `docs/release-process.md` (section "caramos-convert"), `packages/README.md`, `packages/caramos-convert/README.md`

- [ ] **Step 1: Write the section** (can be done after Task 4b): built with `make deb` from the tag's commit; the one file `caramos-convert_<version>_all.deb`, its sha256 on the page; where it lies is the site's job (R2, as the ISOs). For the terminal the page shows three lines that hide nothing: `wget <address>`, `sha256sum caramos-convert_<version>_all.deb`, `sudo apt install ./caramos-convert_<version>_all.deb`. Never `curl … | sudo bash`. A new version when Mint has a new 22.x or the PPA's key changes. It is never sent to a PPA: a Mint computer does not have ours yet, so nobody would see it there. `install-caramos-ota.sh` at the top of the repository gets a line that it is for CaramOS machines only.
- [ ] **Step 2: Named for the others, no work here.** *Site:* a page "Đang dùng Linux Mint?" with who can convert, the sizes, the file with its sum, **the whole text of `data/cach-quay-lai.txt`** (somebody whose desktop does not start, or who put a Timeshift copy back, has no file on the computer to read), and no link to it from anywhere before the owner's OK. *App Center:* nothing; it is not on a Mint machine, and on CaramOS the package is refused. *caramos-ota:* nothing more; its one change is in Task 4a and is part of 1.7.0.
- [ ] **Step 3: Commit.** `[docs] caramos-convert: how it goes public`.
- [ ] **Step 4: Owner's OK.** The gate GĐ3 of qa.md 6 is recorded, 1.7.0 is Published on the PPA, and one last run of Task 11's run 1 used the real PPA. Then the controller asks the owner. **Nothing below happens without a yes.**
- [ ] **Step 5:** The file and the page go up. The file is fetched back from the public address and its sha256 compared.

### Task 14: The rehearsal: the whole conversion on a copy first (stream P, size L; TC-CONV-18, 19, 20)

The owner, 23/12/2026: "the core always does a dry run first, whatever window is in front of it: check all the settings and the data of the present users, all of it as a trial, and only when everything is well begin for real."

**Files:**
- Create: `packages/caramos-convert/src/caramos_convert/{rehearse,trial,changes,login}.py`, `tests/test_{rehearse,trial,trial_whole,changes,login}.py`, `tests/small_mint.py` (a whole rehearsal in a small Mint, with small packages and with the .deb files of this checkout)
- Modify: `engine.py`, `finish.py`, `checks.py`, `cut.py`, `dialogue.py`, `texts.py`, `window.py`, `debian/postinst`; `convert.py` and `input_method.py` of the runner (each gets `places()`); `.github/workflows/pr-checks.yml`

**Interfaces:**
- Produces: `rehearse.run(view, found, *, say) -> dict | None`: None when all is well, else a result with the code `rehearsal` and one line for each thing found. `rehearse.room(view, simulation) -> int`: the bytes that the copy may need. `rehearse.clean(root) -> bool`.
- Consumes: the stages of the engine as they are, with the root of the copy; the runner and `caramos-restore-mint-look` as the packages in the copy bring them; `convert.places(session)`, which names every place that a conversion writes to.

**Decisions:**
- **Nothing leaves it out,** and nothing in the messages, the command line or the environment is read for it (`test_always_before_the_journal`).
- **An overlay, not a copy of the files.** It costs only what is written. `volatile`: no sync, because it is thrown away.
- **The folder is deleted only when no process has a mount in it,** and `rm` never goes into another file system. As long as the copy stands, a path in there could lead to the real files.
- **The places in a home come from the runner,** not from a list here: a step that writes somewhere new and does not say so makes the rehearsal fail.
- **Something was installed meanwhile:** what lies under an overlay may not change, so with another `rehearse.state()` (dpkg's status, `/etc/passwd`, the package sources) neither a good end nor a bad one counts. The engine compares it after a rehearsal that failed and, under the lock, right before `install.begin`. After `ROUNDS` it ends with the result `rehearsal` / `changed`, never with the real run.
- **Propagation `slave`, not `private`** (the brief said `make-rprivate`): with a private copy of its mount an ejected USB stick stays mounted in the namespace, and what was just saved is not on it.
- **The real side is read-only and out of reach:** `mount_setattr` makes every real mount in the namespace read-only once the overlays stand, and `trial.enter` gives each command a `/` by `pivot_root` on a stage that holds only the copy. A failure of either is a `TrialError`. No kind of file system had to be left out: it is asked of the mount, not of the file system.
- **One rule for a closed home:** `homes.closed(root, user, home)` answers for Task 15's look and for the rehearsal.
- **The way back names its places too** (`restore.places(session)`), and homes and system are judged once more after the last login.
- **A button "Dừng lại" at the download and the rehearsal.** Closing the window goes on meaning "go on without me", as before.

- [x] **Step 1: Write the tests:** the ones named in the brief, in the four test files; those that mount are behind `CARAMOS_CONVERT_TRIAL=1` and root, and run in this package's CI job.
- [x] **Step 2: Implement.** `make -C packages/caramos-convert test` → pass.
- [ ] **Step 3: On a VM (with Task 11, runs 1, 2 and 4):** the three cases; minutes and MB of the rehearsal into `qa-runs/phase-3.md`; correct the parts of the bar (`rehearse.COPY_STANDS` and the two beside it, `spans` in the engine) and `rehearse.STATE_BYTES` when they are off by more than a third.
- [ ] **Step 4: Commit.** `[build] caramos-convert: the whole conversion runs on a copy first`.

### Task 15: Every account is looked at before the yes (stream P, size M; TC-CONV-21; added 23/12/2026)

The owner, 23/12/2026: before the conversion begins, all settings and data of the present users are checked. Task 14 rehearses the whole conversion after the download; this is the quick look before the question, so that nobody downloads a gigabyte to learn something that is known at once.

**Files:**
- Create: `packages/caramos-convert/src/caramos_convert/homes.py`, `tests/test_homes.py`; the link `src/caramos_convert/runner` to the runner's package `caramos_user_steps` of `caramos-settings-common`, copied in by `make tree`, so the package carries the runner's own code.
- Modify: `checks.py` (the problems `home` and `home-unseen`), `accounts.py` (`people_at_home`: the list of `_people` with each home), `texts.py`, `window.py` and `cli.py` (a problem that names accounts: its lead, then one line for each account, set in), `Makefile`; in the runner, `convert.py` names its table (`REMOVED`) instead of writing it twice. Tests: `test_texts.py`, `computer.py` (the account is the tester's uid, so its home is its own).

**Interfaces:** `homes.look(root, edition="") -> list[homes.Finding]`, `Finding(user, code, path, inside=(), many=False)` (`inside`/`many`: what is locked below a removed tree, for the command only); the codes are `homes.CODES`, `unseen` the one that does not stop. `checks` turns them into `home` (stops; detail `<user>:<code>:<path>` for each, then `:<locked path>` each or `:*`, `texts.home_detail`) and `home-unseen` (does not stop; the names). Task 14 uses the same list of accounts and the same rule for a home that cannot be read.

**What is asked of each account,** by root and only by reading (`dir_fd`, `O_NOFOLLOW`, `O_NOATIME`; a link on the way is followed by hand while it stays inside the home, a place that is itself a link is judged as the runner judges it: by its folder, not followed): the home belongs to it and is a folder on a writable file system; the places of the runner's table (`REMOVED`, the files of the input method, `xfconf` channels on Xfce, the login entries that start another input method, the folders of the copy) lie inside the home, the account can write in their folders, nothing of them is locked; the file system, and the account's quota, has room for the copy. ecryptfs or fscrypt of somebody who is logged out, and a home that fstab, pam_mount or systemd-homed mounts at the login: `unseen`. A finding names a place of the table, never a file inside it nor a folder that a link leads through; the log has the code and that place only. The command `sudo chattr -i -a` names only what is locked: the place, a folder of the way (without `-R`), or up to three locked files inside a removed tree; with more, `-R` on that tree. The fix round of the review (I1-I3, M1-M7) is in plan-3/task-15-report.md.

- [x] **Step 1: Tests first** (`test_all_well`, `test_locked_file_named`, `test_folder_is_a_link_out`, `test_no_room`, `test_foreign_owner`, `test_encrypted_logged_out_does_not_stop`, `test_reads_only`, `test_same_table_as_the_runner`, `test_two_accounts_one_bad`, `test_texts_both_languages`, `test_no_names_of_other_files_in_the_log`), seen red by undoing each part.
- [x] **Step 2: `homes.py`, the problems, the texts, the window.** Pictures of the window with a stop that names two accounts and a `home-unseen` line, light and dark, 100 % and 200 %.
- [x] **Step 3: Docs and commit.** design 4.6 (both languages), qa.md TC-CONV-21. `[build] caramos-convert: every account is looked at before the yes`.
- [ ] **Step 4 (Task 11/12 lab runs):** TC-CONV-21 on a VM: a file locked with `chattr +i`, an ecryptfs home whose owner is logged out, a disk that is nearly full.

---

## Coverage

| Design and QA | Tasks |
|---|---|
| 4.6 one action, one password | 1, 3, 11 |
| 4.6 refusal before anything is written; TC-CONV-04 | 1, 12 |
| 4.6 sources, one Lotus source; TC-MS-22, TC-CONV-15 | 2, 4a, 9, 11 |
| 4.6 unit, progress, result; TC-CONV-13 | 3, 4b, 11 |
| 4.6 failure, retry, power cut, one restart; TC-CONV-09 | 4a, 4b, 9, 12 |
| 4.3, 4.6 a person's own input method; TC-CONV-17 (new) | 2, 3, 7, 8, 11 |
| 4.6 22.0 to 22.2 first; TC-CONV-03 | 5, 9, 11 |
| 4.6 removals, `mint-meta`; TC-CONV-05, 12 | 2, 9, 11 |
| 4.6 other PPAs, Flatpak, Mint's tools; TC-CONV-06, 07 | 2, 9, 11 |
| 4.6 the rehearsal; TC-CONV-18, 19, 20 (new) | 14, 11 |
| 4.6 restart, no `dconf update`; TC-CONV-01 | 3, 4b, 7, 11 |
| 4.1 manual marks, edition before apt; 4.1.1, 4.1.2 seed and identity | 1, 4a, 4b, 9 |
| 4.1.3 unfinished sets | 4a, 9, 12 |
| 4.3 conversion mode, Q1; TC-RUN-11, TC-CONV-02, 11 | 4a, 7, 11 |
| 4.3 `caramos-restore-mint-look`; TC-RUN-12, TC-CONV-14 | 8, 11 |
| 4.5 disk, `/boot` | 2, 12 |
| 4.7 step 3, recommended apps by name | 2, 4a |
| Way back of the whole machine; TC-CONV-16 (new) | 4b, 5, 6, 9, 11, 13 |
| Second run; TC-CONV-08 | 1, 9, 11 |
| TC-OTA-09 | 11; again in 4a with the phased share |
| Risk "UEFI boot entry", TC-BOOT-04 | 12 |
| M4 items 1 to 6 | 11, 12 |
| Gate GĐ3, going public | 13 |
| 4.6 every account looked at before the yes; TC-CONV-21 (new) | 15, 11/12 lab runs |

**What can be tested where.** Fake root and CI: the support table, the view and the checks, the journal, the order, every cut between two commands and at every write of our own, who owns which file, the runner, the environment that the login scripts give. Only on a VM: Captain and the password, the window in a real session, the boot unit before the login and its restart, the window that outlives its service, caramos-ota's timers, typing with an input method, real apt with real downloads, Cinnamon and xfconfd reading the restored settings, encrypted homes, Secure Boot, the golden comparison.

## What this plan needs from outside

- **Can start at once:** Task 1. After it: 2, 3, 6 and 10 side by side; then 4a, 4b, 5, and 9 when Task 7 is there too.
- **Other plans:** Task 7: 2b Task 11 and 2c Task 9. Task 8: 2d Task 7. Tasks 11, 12: 2e's ISO, and for the upload, that test builds of `caramos-desktop` and caramos-ota can go to the test PPA (Task 11).
- **A VM:** 10, 11, 12. **The owner:** the test uploads for 11 (once, with the controller), a Windows 10 image for 12, the yes in 13. **A release:** 13 (1.7.0 Published). **1.6.0 on `main` and in the branch:** 11 and 12, through 2e.

## Ledger notes for this phase

| Note | Where |
|---|---|
| Only one set of originals, 22.3's | 5 (22.3 first) |
| The edition guard lets LMDE 7 and some MATE machines through | 1 |
| Unpacking `caramos-artwork` takes minutes on a slow disk | 4b (no time limit), 12 |
| `systemd-zram-generator` and others are `Recommends` | 2 (by name) |
| Real xfconfd, `xfconf-query -r`, xrdp and guest sessions | 11, runs 2 and 5 |
| Python's start time on the HD 520 machine | 12 step 5 |
| `/var/lib/caramos` 0755 | 4a, 6 |
| A person's own `/etc/issue` stays as `.dpkg-old` | 11: a line in `golden-allow.txt` |
| The seed of a later conversion has migrations with an empty field | not here: 4a's ledger reader handles it; 9 checks that the seed is made |
| `/etc/caramos-release` stays after a purge | 4a (moved aside); from 2e Task 3 on a purge deletes it, a removal still does not |

## Decisions taken in this plan

- **One window started by root through a pipe, no D-Bus service.** One password, no polkit rule that a program could use, nothing left on the machine.
- **GTK 3.** GTK 4 with libadwaita is not on every Mint 22 ISO; needing it would make the file ask for the network before it can say anything.
- **The window has a systemd scope of its own.** The other answer, an engine that waits for the window, would keep the purge or the service open for as long as somebody leaves the page there.
- **One automatic restart, only after a cut.** With a person in front of the window the computer never restarts by itself.
- **caramos-ota's lock, not drop-ins for its services.** One lock keeps every way into caramos-ota away. The background system update did not look at it, so caramos-ota learns that (Task 4a); a drop-in in `/run` would be gone after a cut and help only the conversion.
- **The list of files that move is made once and lives in the journal.** A stage that looked again after a cut would take the new packages' files for old ones.
- **Lotus takes over by the account's own files and one login snippet,** not by a change in `~/.profile`: that file is the person's, and the way back would have to guess what was in it.
- **A second start shows a sentence, not a second window.** Two windows that follow one engine need polling and can disagree.
- **Two apt calls for 22.0 to 22.2, not one.** A stop between them is a sound Mint 22.3.
- **We repair nothing that was broken before.** The person gets the two commands.
- **No converting back to Mint by a program.** The rebuilt packages and Mint's own upgrade cannot be undone reliably; a Timeshift copy can.
- **Labs:** `sudo caramos-convert --yes` over ssh works machine by machine, and a dropped connection stops nothing; a mass conversion is not part of 1.7.

## Cần anh quyết

Cả sáu mục đã làm theo phương án tôi chọn, không ai phải chờ. Anh chọn khác thì sửa theo cột cuối.

| Việc | Các cách | Đã chọn, vì sao | Nếu anh chọn khác |
|---|---|---|---|
| **1. Lúc nào máy bắt đầu đổi** | **A.** Sau khi bấm "Bắt đầu" trong cửa sổ. **B.** Ngay khi mở file và nhập mật khẩu. | **A.** Thêm một lần bấm, nhưng người ta được đọc trước và có thể đổi ý. | **B:** bỏ trang hỏi, chỉ còn trang tiến trình (việc 3, 4b). |
| **2. Máy chưa bật sao lưu Timeshift** | **A.** Nói rõ là không có đường quay về cả máy, có nút mở Timeshift, vẫn cho làm tiếp. **B.** Bắt buộc có bản sao lưu. **C.** Tự bật giúp. | **A.** Bản sao lưu chiếm nhiều chỗ và phải chọn ổ, nên để chủ máy tự quyết. | **B:** thêm một điều kiện chặn (việc 2). **C:** phải chọn ổ thay người dùng, tôi không khuyên. |
| **3. Máy chủ tải phần mềm khi lên Mint 22.3** | **A.** Về mặc định, như bản nâng cấp của Mint. **B.** Giữ máy chủ người dùng đã chọn. | **A.** Máy chủ tự chọn có thể chưa có bản 22.3. File cũ được cất lại, và cửa sổ có báo trước. | **B:** thử máy chủ cũ trước, không được mới về mặc định (việc 5). |
| **4. App CaramOS khuyên dùng** (chụp màn hình Flameshot, CopyQ...) | **A.** Cài thêm cho máy Mint. **B.** Chỉ cài phần bắt buộc. | **A.** Để máy giống CaramOS cài từ ISO, đúng ý "đổi là đổi". App nào không cài được thì bỏ qua, không dừng cả việc chuyển. | **B:** bớt danh sách ở việc 2, tải nhẹ hơn. |
| **5. Máy đang gõ tiếng Việt bằng bộ gõ khác** (Bamboo, Unikey) | **A.** Đổi sang Lotus, cửa sổ nói rõ trước khi bấm. Lấy lại giao diện Mint thì bộ gõ cũ cũng trở lại. **B.** Giữ bộ gõ đang dùng, không bật Lotus. **C.** Hỏi từng người. | **A.** Đổi sang CaramOS là đổi cả bộ gõ, mọi máy giống nhau thì dễ hỗ trợ. Bộ gõ cũ vẫn nằm trong máy, không bị gỡ. | **B:** tài khoản đã có bộ gõ thì không đụng tới (việc 7), bỏ dòng báo trong cửa sổ. **C:** thêm một câu hỏi ở lần đăng nhập đầu. |
| **6. Đóng cửa sổ lúc đang tải hay đang chạy thử** | **A.** Máy vẫn làm tiếp, xong thì cửa sổ mở lại. Muốn dừng thì có nút "Dừng lại". **B.** Đóng cửa sổ cũng là dừng. | **A.** Lúc đang cài cũng vậy, nên cả quá trình chỉ có một cách hiểu. Ai lỡ tay đóng cửa sổ thì không phải làm lại từ đầu. | **B:** đổi một chỗ trong `dialogue.py`, và sửa câu ghi dưới thanh tiến trình. |
