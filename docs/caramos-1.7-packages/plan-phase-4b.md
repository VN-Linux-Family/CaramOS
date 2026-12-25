# CaramOS 1.7 packages, phase 4b: the handover of the 1.x computers: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Tóm tắt cho anh.** Đây là bước đưa các máy CaramOS đang dùng sang cách làm mới, ở bản 1.7.0.2, sau khi 1.7.0 và bản vá đầu tiên (1.7.0.1) đã ra. Trước đây mỗi thay đổi là một đoạn lệnh sửa thẳng vào máy. Từ bước này, mọi thứ của CaramOS nằm trong các gói cài đặt như phần mềm khác.

- Máy tải sẵn các gói trong lúc bạn làm việc, rồi cài ở lần bật máy sau, trước màn đăng nhập. Lúc cài không cần mạng. Máy ổ cứng thường có thể mất khoảng 10 phút, và chỉ một lần.
- Hình nền, giao diện, phím tắt, file cấu hình mà người dùng đã tự sửa thì giữ nguyên. App đã gỡ không quay lại, trừ menu Start của bản Xfce vì giao diện CaramOS cần nó.
- Mất điện giữa chừng thì lần bật máy sau làm tiếp. Dù lúc đó pin yếu hay không có mạng, máy vẫn vào được màn đăng nhập và vẫn gõ được tiếng Việt.
- Hết chỗ trống, chưa tới lượt thì máy đợi và vẫn dùng bình thường.
- Giao diện chọn trong CaramOS Looks ở 1.6.0 giữ nguyên.
- Chỉ ba trường hợp cần người dùng giúp: ổ đầy, nguồn cập nhật CaramOS bị tắt, có gói bị khóa phiên bản. Trung tâm cập nhật nói rõ phải làm gì. Hiếm hơn là phân vùng khởi động bị đầy hay bị khóa ghi: máy đợi và mời bấm "Nhờ hỗ trợ".
- Phát cho 5% số máy trước, rồi 25%, rồi 100%, mỗi nấc ít nhất 3 ngày, dừng được giữa chừng. Hiện 5% chỉ là khoảng 13 máy, trong đó chừng một máy Xfce, nên các máy tình nguyện rất quan trọng.

Kế hoạch có 19 việc. Năm việc làm được ngay. Việc đưa bước này vào bản phát hành phải đợi 1.7.0 ra trước, và không việc nào tới máy người dùng khi anh chưa đồng ý. Những chỗ tôi đã chọn sẵn nằm ở mục "Cần anh quyết" cuối bài.

**Goal:** A CaramOS 1.x computer, from 1.0.12 on, moves to the `caramos-desktop` packages by itself, once, before a login screen, without losing a choice its person made, and is never without a desktop, without Vietnamese typing or without a way to get the next fix.

**Architecture:** One timestamp migration carries the step; its code lives in library modules that are tested without it. At every start, before anything else, a handover that was cut gets its set-aside files back and is repaired. In the daytime the automatic update asks `caramos_ota.handover.prepare()` whether the step can go (rollout, source, versions, holds, room) and downloads. Only a prepared step is left for a start. At that start a new path without network installs from apt's cache. `caramos_ota_update.handover_step.run()` then installs, removes the old files by a reviewed list, records the accounts, and writes the done marker last. Every wait is a `MigrationPending` with a code that 1.7.0 already knows.

**Tech Stack:** Python 3.12 stdlib, apt/dpkg command lines, GTK 3 (the Update Center), systemd, polkit; tests with `unittest`, the fake landing and the apt root of phase 4a; libvirt VMs.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.3, 4.5, 4.1.3, 4.9, 4.10, section 5 (M2, M3, A1, A2, A3, A7, A8, A11 to A14), section 6 phase 4b, section 8 (Q4); `docs/caramos-1.7-packages/qa.md` TC-HO-01..32, TC-DEF-03/04, TC-ID-05, TC-RUN-02..08/13/14, the handover parts of ROL, REP, OTA, MINT, LAB, APP, BOOT, PERF, REG and REL, the gate rows of section 6; `plan-phase-4a-engine.md` "Later plans"; "What each task gives the handover" in `plan-phase-2c.md` and `plan-phase-2d.md`.

## Global Constraints

Copied from the spec or from the program's rules; binding for every task.

- **Nothing reaches a user's computer before the owner says so.** No release, tag, upload to the main PPA, rollout row or public notice without a step that says "owner's OK". Test uploads go to `ppa:vietnamlinuxfamily/caram-os-test` only.
- **The migration does not exist before 1.7.0 is released** (Task 14). 1.7.0 reaches every computer at once, so a step merged earlier would hand everybody over. Task 1's `test_no_handover_before_its_release` holds this.
- **Never in a home folder** (4.5): "It writes nothing in any home folder." The step may read `~/.config/autostart` of an account, without following a link, and nothing else there.
- **Never `dconf update` with a session open** (4.3, 4.5): Cinnamon 6.6 dies of it. With a session, or when logind cannot tell, the flag `/var/lib/caramos-ota/dconf-update-pending` stays for the next start.
- **Its own row** (4.5): the step asks for `HANDOVER_RELEASE`, never for the release that carries it. A stopped handover is fixed under a new `HANDOVER_RELEASE`.
- **Done is written last** (4.5): `/var/lib/caramos/handover-done`. "Whether `caramos-settings-common` is installed is not the test."
- **Pending** (4.5, 4a Task 8): a wait raises `MigrationPending(reason, detail)` with a code of `auto_update.REASONS`. No new code: the server learned them in 4a. `detail` never leaves the computer.
- **`failed` is for real errors.** An error found before anything has changed (`MigrationRefused`, Task 11) leaves the other changes of the plan alone and is told once per release. Once the handover has begun, an error or a wait ends the plan at the step. A handover that has begun is tried again at the next check and the next start, whatever was recorded, with one exception: after three starts that did not end it, a start does Task 4's part only (Task 5).
- **Typing first:** at no login screen after a cut may a file of the input method, or any other file that the adoption set aside, be missing under its own name (Task 4). Nothing holds this: not the battery, the room, the network, the switch for automatic updates or the number of tries.
- **CaramOS Looks** (1.6.0): no step, list or default of this plan writes, resets or follows `enabled-extensions`, `~/.config/caramos/look` or `/etc/caramos/look`.
- **apt** always with `--no-install-recommends`, `--no-remove`, `APT_NONINTERACTIVE_OPTIONS` (`--force-confdef --force-confold`) and exact versions. "Adoption never depends on answering a prompt."
- **Deleting** (4.5, S3): a path goes only when it is in `leftovers.txt`, its content (a link: its target text) is in `known-checksums.tsv`, and no package owns it. The checksum table alone never allows it.
- **The engine starts without its new modules** (4a): nothing `caramos_ota/cli.py` loads at start imports `handover` at module level. A broken one must not stop the self-update that brings its fix.
- **caramos-ota never depends on `caramos-desktop`, and its `Depends` stay as they are** (4.1.2, 4a Task 15).
- **As long as 1.x computers may come back,** every later `caramos-desktop` keeps `known-checksums.tsv`, `old-defaults.json`, `leftovers.txt` and the 1.x patch forms, and caramos-ota keeps the whole chain of migrations. A computer that was off for a year hands over with the newest version of everything.
- **Words people see:** Vietnamese written first; the English is written for English readers, neither translated from the other. After a change refresh `po/caramos-ota/caramos-ota.pot` (`po/README.md`). A line of `BOOT_TEXTS` has no letter with the hook above (ả, ể, ở…): Plymouth's font lacks it.
- **Tests never reach a real server:** `CARAMOS_OTA_ROLLOUT_URL` and `CARAMOS_OTA_STATS_URL` point to `fake_landing.py`, `STATS=yes` only while the second is set.
- **CI time:** the job `desktop-scripts` has 20 minutes and is at about 15. Tests with the real apt go into the path-filtered workflow of Task 13.
- **Downloads** are checked against a pinned hash. Files of others only with a licence that allows passing them on.
- **Unit suite:** `cd packages/caramos-ota && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests` (one file: `-p 'test_x.py'`). Never `make -C packages/caramos-ota test`: it starts a VM. New unit tests run without network, without `python3-gi`, with `HOME=/sbuild-nonexistent LC_ALL=C.UTF-8`.
- **Branches:** one branch from the newest `caramos-1.7-packages` (after 1.7.0: `main`) and one PR for each task, never stacked, merged only when every check is green. `debian/changelog` is written at the release only.
- **Commits:** prefix as given, ending with exactly `Co-Authored-By: Claude Code <noreply@anthropic.com>`. No session links, no model names.
- **VMs:** only `caram2a`, `caramxfce2a` and VMs this plan creates (`caram4b-*`), under their lock, **one at a time with 4 GB** (the teacher and the student of TC-LAB-01 have 2 GB each). Records hold no machine id, address, key or saved network.
- **Owner questions:** take the clearly better option, go on, add it to "Cần anh quyết".

## Review Focus

1. **Someone removed Mint's bulk renamer or the backup tool months ago.** Mint's metapackage went with it. The handover must bring neither back. Someone who removed the calendar still has the metapackage and gets the whole set (Task 1 `test_what_a_person_removed_stays_removed`).
2. **The power goes while icons are being unpacked, and in the morning the laptop is on battery, without a network, with a hotfix waiting too.** Vietnamese typing is there at the login screen, and the handover finishes from the files the computer has (Task 4 `test_typing_is_there_whatever_holds_the_step`, Task 13 `test_a_cut_at_every_place_ends_in_one_start_without_network`).
3. **A computer outside the 5% whose hotfix has arrived.** No "Đang cập nhật" at each start, no window at each login, and the hotfix still installs (Task 3 `test_a_step_that_waits_does_not_hold_the_others`).
4. **A teacher works on the computer at the moment the step wants to begin.** Nothing is installed under an open desktop by itself (Task 11 `test_nothing_installs_under_an_open_desktop`).
5. **A two-desktop computer.** The desktop whose package is not installed keeps every file it lives on (Task 6 `test_the_other_desktop_keeps_its_files`).
6. **An old window of the Update Center, open since before the self-update, runs the new engine.** "Part of it waits" must not read as "Could not update" (Task 10 `test_an_old_engine_hears_no_failure`).

## What this plan fixes in the design

Checked against the code of 23/12/2026 and, where marked "tried", with the real apt of noble (2.8) in a private root. `design.md`, `design.vi.md` and `qa.md` say the same, marked 23/12/2026.

| # | Before | Now | Why | To go back |
|---|---|---|---|---|
| H1 (4.5; TC-HO-09, QA-HOLD) | a held `fcitx5` makes the handover wait | only a held package that the transaction has to bring in or change does; QA-HOLD is an Xfce computer where `xfce4-whiskermenu-plugin` was removed and then locked | Tried on the package lists of both 1.5.4 ISOs: with every installed package held, the handover still goes, because our packages ask for Mint's and Ubuntu's without a version. `caramos-settings-xfce` needs the Start menu's plugin (2d Task 10). When it is gone and locked, apt stops and only says "you have held broken packages": Task 1 finds the name. On Cinnamon no likely lock stops the handover: only `dconf-cli`, removed and then locked, would, and it is named the same way | — |
| H2 (4.5; S3) | `leftovers.txt` is the lists joined | the joined file also carries the condition of each block, as a line `# when: <word>` | `maintscripts.py` drops every comment, and with them "only when Cinnamon is not installed". Read without them, the lists take a second desktop's files away | Task 6 |
| H3 (4.3; S7) | the baseline is the newest step at the handover | the baseline is the last step before the first one whose migration did not run here | A migration that comes after the handover in the same plan is skipped as "superseded". Its step must then run in every account; with the newest number as baseline it never would | `baseline()` |
| H4 (4.5 step 3) | `caramos-desktop-<edition>` is always installed | when the metapackage alone would bring in packages that are not on the computer, or cannot be installed at all, the four real packages go in without it | Tried. The common case: the removed app is not one that Mint's metapackage names (the calendar, VLC, LibreOffice). Then the metapackage is still there, everything goes in and nothing comes back. The other case: `bulky` (Cinnamon), `mugshot` or one of the ten panel plugins that `mint-meta-xfce` names, such as `xfce4-verve-plugin` (Xfce), `mintbackup` or `mintstick` (both) took `mint-meta-<edition>` with it, and apt would bring both back; A2 and TC-HO-15 forbid that. In both cases the person sees the same: their desktop as before, and the app stays away. The one exception is the plugin of H1: `caramos-settings-xfce` cannot do without it, so it is installed again, but no panel changes | `choose_set()`; the row in "Cần anh quyết" |
| H5 (4.5 "The handover step"; MIGRATIONS.md) | the handover is the example of a migration with `"superseded_by_package": null` | its manifest names `caramos-settings-common` | On a computer built from packages or handed over it is then neither run nor listed (`desktop.applies_here`), so the Update Center never offers it there. The step checks again by itself | one manifest field |
| H6 (4.5) | "the step at start-up installs from the cache only" through the existing path | a start with only the handover left takes a path of its own, without network | `boot_run()` waits up to 30 s for a network and gives up without one, and `--upgrade` refreshes apt and updates caramos-ota first. TC-HO-24 and 27 cannot pass on it | Task 5 |
| H7 (4.5 step 2; 4.1) | the edition is the `EDITION` line | another edition named there is refused; else a single installed `mint-info-cinnamon` or `-xfce` decides; else the line | caramos-ota's identity writer names Cinnamon first, so an Xfce computer with Cinnamon added says `EDITION="Cinnamon"` | `edition()` |
| H8 (4.5) | silent: when the stop reaches a prepared computer | at the start the step waits at most 10 s for a network and asks its row again (at most 20 s, `rollout.TOTAL_SECONDS`): at most 30 s together; without an answer the last one counts | 5% to 0% between the daily check and the next start is the very case the stop is for | 10 lines in Task 5 |
| H9 (4.5) | `ppa-disabled` comes from the step | also when the source file is gone: `--check` ends in `verify_repo()` before any step could say so, and then records it | A source switched off is still found by `verify_repo()` (it looks for the text only); a deleted one is not | Task 9 |
| H10 (4.5 step 3) | packages of files in an unknown patched form are reinstalled "when offered or downloaded" | which ones is found in the daytime, from the table inside the downloaded .deb, and they are downloaded with the rest | At the start there is no network | Task 2 |
| H11 (4.5) | silent | files of the icon, pointer, font and theme folders that differ from `caramos-artwork`'s are packed into `/var/lib/caramos/set-aside/artwork.tar.xz` in the daytime | dpkg overwrites files outside `/etc` without a word; somebody may have edited an icon there | Task 2 |
| H12 (8, Q4) | "clean the apt cache and old kernels as Update Center's cleanup already does" | `apt-get clean`, then only the kernels `autoremove` names | The existing cleanup is a whole `autoremove`. To make room for our packages, only what nobody can miss | `make_room()` |
| H13 (4.5) | silent | a computer where the installation has begun finishes it, whatever the row says | A stop at 0% must not leave a computer between two worlds. "Begun" is a file written before apt starts, because a cut inside `caramos-artwork` leaves no trace in our other packages | `begun()` |
| H14 (4.5) | silent: automatic updates switched off | a handover that has begun is finished at the next start whatever the switch says, and a cut in a manual run too; a step that waits for its turn opens no window there | `_waiting_update()` drops the start-up flag when the switch is off, and `login_choice()` opens the Update Center at every login then: at 5% it would invite exactly the computers that are to wait | Tasks 3, 4, 5, 8 |
| H15 (4.5) | "An interrupted handover is resumed by the repair of the whole set", inside the update | at every start while a handover is unfinished, the files that the adoption set aside get a copy under their own names first; then the repair runs, with the files apt has, before the login screen | Between the unpack and the configuration of `caramos-settings-common` five files of the input method and dconf exist only as `<file>.caramos-adopt`. The way to the repair goes past the battery, the room, the network, the last failure and the count of tries: each of them would leave a login without Vietnamese typing | Task 4 |
| H16 (4.5) | an error stops the plan, a wait never does | an error found before anything changed lets the other changes install, and is told once per release. Once the handover has begun, a wait too holds the changes after it until the marker is there | A computer that cannot be handed over (MATE, a broken foreign package) would get no hotfix by itself any more. After the start of the install the packages may own the files that a later migration writes, and without the marker nothing marks it as superseded | `MigrationRefused` and `ends_plan` in Task 11 |
| H17 (4.3; TC-HO-31) | silent about CaramOS Looks | a chosen look, the marks in the home and `enabled-extensions` are starting states with a test case of their own | 1.6.0 brought them after the design was written. `old-defaults.json` holds `['caramos-look@caramos']` as an old default: a step that "corrects" it would switch Looks off | Task 7's test |
| H18 (4.5) | the step waits with `disk` when `/boot` has under 32 MB free | it waits with `disk` when `/boot` is read-only too, and asks before anything changes | The boot menu's theme lies in `/boot`, so `caramos-branding` stops there in its `preinst` (2c Task 6). Without the question that is a failed handover, with automatic tries over | `boot_read_only()` in Task 1 |

## When things go wrong

What each step does, and what the person sees. "Next check" is the daily check, 10 to 20 minutes after a start and then daily.

| Event | In the daytime (prepare, download) | At the start (install) | Between install and done marker | The person sees |
|---|---|---|---|---|
| **Power cut** | apt's partial file is taken up by the next check | next start: the set-aside files are back first, then the repair from apt's files, then the step alone; all without network, on battery and with other changes in the plan too | next start or check repeats install (nothing to do), reinstalls and marks, leftovers, accounts, marker; each is safe to repeat | the update screen once more. After three starts without an end the Update Center offers the update; the set-aside files still come back at every start |
| **No network** | the check fails and runs again an hour later; nothing changes | not needed; the row is asked for up to 30 s, else the last answer counts | not needed | nothing |
| **Files gone from apt's cache** | downloaded again | `not-downloaded` before any screen; the start-up flag goes | the packages are in; nothing is needed | nothing |
| **Full disk** | cleans apt's cache and old kernels, tries again; else `disk` with the missing MB | checked again before apt: `disk` | `disk` again: accounts and marker are written at the next check or start with room | the Update Center names the drive and the MB; a notification at most once a week |
| **`/boot` under 32 MiB free** | `disk` | `disk` | initrd rebuild fails: logged, the old initrd stays, the step goes on | as above; after it, nothing |
| **`/boot` read-only** (set by a person, or by the kernel after an error on the drive) | `disk`, nothing is downloaded | `disk`, before the handover begins; begun: `disk` before apt | logged, as in the row above | the Update Center says that `/boot` is read-only and offers "Nhờ hỗ trợ" |
| **Held package that must come in or change** | `held` with its name; a hold on anything else is respected and does not matter | same | does not matter | the name and the one command |
| **Broken dpkg** | the check repairs CaramOS's own set first (4a Task 15). A foreign broken package that makes apt refuse: `failed`, once per release; the other changes install | repaired from the cache, or `failed` | same | the failure page with its log and "Nhờ hỗ trợ" |
| **apt busy** | `apt-busy`, again in 15 minutes, at most 4 times | waits 60 s, then the next start | — | nothing |
| **Automatic updates switched off** | asks, downloads nothing; the Update Center offers the step when it is its turn | only what a manual run left unfinished | finished at the next start (H14) | the offer at login, as for every update; nothing while it waits for its turn |
| **Open session** | downloads; installs at the next start | cannot happen: before `systemd-user-sessions` | `dconf update` waits for the next start | a manual "Cập nhật ngay" installs at once and asks for a restart |
| **Second desktop** | the edition of H7 | one settings package; the other desktop's files stay, both keep working | the conditions of `# when:` | nothing |
| **Locked lab (overlayroot), live USB** | `overlayroot`/`live`: nothing is downloaded or written | same | — | nothing. In the hour the administrator unfreezes it: "Cập nhật ngay", then freeze again (Task 17's guide) |
| **Administrator's own edits** | — | under `/etc` the edited file stays and the new one lies next to it (`.dpkg-dist`; dconf keyfiles in `set-aside`); a unit they switched off stays off; what they deleted of the input method stays deleted (2c Task 9), any other deleted file may come back once | an edited leftover stays and is logged | nothing; the log says `adopt: kept user file <path>` |
| **Off for a year** | the newest caramos-ota first, then today's row and packages. Old migrations and the handover may take two or three starts | migrations first; the step after them only when its files fit, else `not-downloaded` and the next check | — | the update screen at two or three starts |
| **Rollout says wait, 0%, no answer** | `rollout` / `rollout-unreachable`; the other changes install without it | a 0% heard in the 30 s stops it | finished all the same (H13) | nothing |
| **Not published yet, or the PPA already has a newer release than this caramos-ota** | `not-published`; the self-update brings the newer one in its turn | the files are there | — | nothing |
| **MATE, LMDE, another base** | `failed` before apt, one line in the log; the other changes install | the same | — | the failure page, once per release |
| **Metapackage cannot be installed, the four packages can** (Lotus removed with its source, a pin on a package of Mint) | the four go in without it (H4); apt's sentence is in the log | same | — | nothing. The daily report counts it as every finished handover; there is no new code |
| **Low battery** | `battery`, as today | not begun: waits, as today. Begun: the repair and the step hold only under 10%, the set-aside files are back in any case | — | nothing |

What stays a limit, for `release-process.md` (Task 18): a stop does not undo a finished handover (a fix does); a handover that has begun and does not reach its marker, by an error or a wait, also holds the changes that come after it in the plan, until it ends well; a computer without the metapackage does not receive a package that CaramOS adds later through it; the packages installed by hand with apt go around the row.

## Where a computer comes from

1.6.0 was released on 23/12/2026 (`aa7465f0`) and is on the branch since PR #366. These starting states are not in the design's older examples:

| Starting state | What is different | Task, test case |
|---|---|---|
| Updated to 1.6.0 from an older version | nothing unknown: every file content is in `known-checksums.tsv` | 13; TC-HO-20, 21, 28, 29 |
| The same, installed from a 1.5.x ISO: the boot screen | the ISO chose the still one with `--set`, and `caramos-branding` leaves a choice alone, so the package does not bring the moving one. Migration `20261210100000_boot_screen_khe` of 1.6.0 does; it is older than the step and runs before it. Where it has not run, the still one stays: not a fault of the handover. "Khế tĩnh" chosen in Looks stays | 16 rows 7 and 9; TC-HO-20, BOOT-03 |
| Installed from a 1.6.0 ISO | until **2b Task 9** has read the two released ISOs, some contents are unknown and would stay as a person's: `caramos-theme.desktop`, the App Center's file in `/etc/skel/Desktop`; on Xfce also `01-caramos-task17-panel`, `/etc/skel`'s `flameshot.desktop`, `xfwm4.xml`, `xfce4-keyboard-shortcuts.xml` | 14 waits for it; TC-HO-01, 21 |
| The same: four files of the ISO's English live session (`/usr/lib/caramos/{live-english,typing-off.sh}`, `caramos-live-english.service` and its link) | they do nothing on an installed computer, and no package owns them: they are leftovers | 6; TC-HO-20 |
| Installed from the 1.6.0 Xfce ISO | a third state of the panel: Whisker, the tray and `goa.monitor` are diverted, Docklike is not. 1.5.4 has no diversion, a computer updated to 1.5.4.10 or later has all four | 13 `test_three_states_of_the_panel`; TC-HO-01 |
| An account with a look chosen in CaramOS Looks | `~/.config/caramos/look/active.json`, copies of applets in the home. Looks makes the copies again at the next login, because the update runner sets `/var/lib/caramos-ota/look-sources-changed` after a plan in which a migration really ran. On Xfce Looks reads `/etc/xdg/caramos-xfce`, which the handover empties: **2d Task 11** first | 7, 11, 12; TC-HO-31, RUN-04 |
| An account that kept the old look | the marks `first-run` and `invited` stay as they are: nobody is asked twice. An account made after the handover gets `first-run` from caramos-ota's `/etc/skel` | TC-HO-31 |
| `enabled-extensions` holds `caramos-look@caramos` in every account | see H17 | 7; TC-HO-31 |
| One look for every account (`/etc/caramos/look/system.json`), or a clock or message that Looks put on the Xfce login screen (`slick-greeter.conf`) | the first is on no list. The second is a file with a person's content: it stays, and the login screen with it | 6; TC-HO-31 |

## File map

| File | Responsibility | Task |
|---|---|---|
| `packages/caramos-ota/…/caramos_ota/handover.py` | what the computer needs and whether it may go: edition, source, set, versions, holds, room; whether it has begun | 1 |
| `…/caramos_ota/handover_download.py` | fetching, unknown patched forms, artwork set aside, the state file, `prepare()` | 2 |
| `…/caramos_ota/unfinished.py`, `caramos-ota-boot-update.service`, `packages/caramos-desktop/lib/adopt.sh` | set-aside files back and the repair, at every start | 4 |
| `…/caramos_ota/auto_update.py`, `cli.py` | asking before a start is promised; the start without network; the exit codes | 3, 4, 5, 10 |
| `…/caramos_ota_update/leftovers.py`, `accounts_file.py` | old files; accounts and marker, each alone | 6, 7 |
| `…/caramos_ota_update/handover_step.py`, `pending.py`, `runner.py` | the steps in order; an error that changed nothing | 11 |
| `…/caramos_ota_update/migrations/<id>_hand_over_to_packages/` | `HANDOVER_RELEASE`, the manifest, one call | 14 |
| `…/caramos_ota_notifier/{ui,auto_update}.py` | what the person sees | 8 |
| `…/caramos_ota/ppa_source.py`, `usr/share/caramos-ota/source/` | the one button, and its program with administrator rights | 9 |
| `packages/caramos-desktop/data/leftovers/*.txt`, `tools/maintscripts.py` | the conditions, kept in the shipped file | 6 |
| `packages/caramos-ota/tests/test_handover_chain.py` | the whole way with a fake server and fake commands | 12 |
| `packages/caramos-desktop/tests/test_handover_apt.py`, `.github/workflows/handover.yml` | the step against the real apt and dpkg | 13 |
| `/home/dungleviet/caramos-dev/qa-4b/` (not committed), `qa-runs/phase-4b.md` | VM scripts; records | 15, 16, 18 |

`…` is `packages/caramos-ota/usr/lib/python3/dist-packages`; tests of caramos-ota are in `packages/caramos-ota/tests/`.

## Parallel streams

| Stream | Tasks | Can start |
|---|---|---|
| A, the questions and the start | 1 → 2 → 3 → 5; 1 → 4 → 5 | 1 when **4a Task 15** (PR #354) is merged; it changes the same functions. 4 beside 2 and 3 |
| B, the old files and the accounts | 6, 7 | **now** (both, side by side) |
| C, what people see | 8, 9, 10 | 8 and 9 **now** (9 merges after 8: both touch `ui.py`); 10 when PR #354 is merged |
| D, the step | 11 → 12, 13 | 11 after 2, 4, 6, 7; 12 after 5, 10, 11; 13 after 5 and 11, not after 12 |
| E, words outside the computer | 17 | **now** |
| F, the release | 14 → 15 → 16 → 18 → 19 | 14 when 1.7.0 is released and 12 and 13 are merged |

What F waits for besides: **2b Task 9** (the checksum table: the two released 1.6.0 ISOs, and the six older Xfce ISOs, which wait for the owner's answer to row 5 of the program's list) and **2d Task 11** (CaramOS Looks reads the packages' Xfce folder): without either no Xfce computer may hand over, and without the 1.6.0 ISOs no computer installed from them. **2b Tasks 11, 12**, **2c Tasks 6, 9, 14**, **2d Tasks 4, 6 to 8, 10**: the packages have to be whole. **4a Task 14 and the landing**: `rollout.URL` empty means every release goes, so an unconnected handover would reach everybody. `plan-phase-4a-release.md`: the upload commands and the 5% row.

A run of Tasks 15 and 16 on test uploads may start before 1.7.0 with Task 14's folder in a local branch that is never pushed.

---

### Task 1: What a computer needs, and whether it may (L, stream A)

**Files:** Create `caramos_ota/handover.py`, `tests/test_handover.py`. Modify `caramos_ota/own_apps.py` (`simulate`, `Simulation`), `caramos_ota/ppa_packages.json` only if `caramos-artwork` is missing there when the task starts (2c Task 14 adds it).

**Interfaces**
- Consumes: from 4a Task 15 `own_apps.simulate(specs, *, reinstall, downloaded_only, fix_broken)`, `own_apps.refusal(simulation, asked, packages, engine, ppa, free=frozenset())`; `own_apps.ppa_candidates`, `held_packages`, `installed_engine`, `version_gt`; `release_packages.load`, `listed`; `rollout.decide(version, *, asker, manual)`, `rollout.HANDOVER`; `diskspace.Needs`, `shortages`, `BOOT_MARGIN`; `seed.runs_on_packages(ledger=None, root=Path("/"))`.
- Produces, all in `handover.py`:
  - `STEP = "_hand_over_to_packages"` (the end of the migration's id); `step_in(plan) -> MigrationDescriptor | None`; `release_of_step(step) -> str`: `HANDOVER_RELEASE` read from the step's `migration.py` with `ast`, never by running it; `HandoverError` when it is no string that `rollout.RELEASE` matches.
  - `class HandoverError(Exception)`: a real error, in words for the log. In this module nothing has changed yet when it is raised. `@dataclass(frozen=True) class Wait: reason: str; detail: str = ""`.
  - `edition(root=Path("/")) -> str`: `"cinnamon"` or `"xfce"`; `HandoverError` else.
  - `source_state(root=Path("/")) -> str`: `"on"`, `"off"` or `"missing"`. The address is compared as a whole, up to the next `/`, space or end: `constants.PPA_PATTERN` is also the beginning of the test PPA's address (`caram-os-test`).
  - `BEGUN = STATE_DIR / "handover-begun"` (0644, JSON with `schema` 1). `begin(release, *, asked, reinstall, without_meta) -> None` writes it: temporary file, `fsync`, rename, `fsync` of the folder. `begun_record() -> dict | None`; `finished() -> None` deletes it, after the done marker.
  - `begun(root=Path("/")) -> bool`: False when the done marker is there or `seed.runs_on_packages()`. Else True when `BEGUN` is there, or a package of `with_this_release` is installed or unfinished, or `caramos-artwork` is unfinished (somebody started the install with apt by hand).
  - `@dataclass(frozen=True) class Set: edition: str; asked: tuple[str, ...]` (`name=version`); `installs: Mapping[str, str]; without_meta: bool`.
  - `choose_set(release: str, edition: str) -> Set | Wait` (raises `HandoverError`).
  - `room(installs, *, archives=auto_update.APT_ARCHIVES) -> list[Shortage]`; in `diskspace.py`: `detail(shortages) -> str`, `"<mount> <MiB still needed>"` of the first one, rounded up. **Three details are read by other tasks** (3, 8): this one with `disk`; `/boot read-only`, also with `disk`; and the names of the packages, sorted, one space between, with `held`. What `installs` holds is only what is still missing, so after a cut only that is counted.
  - `boot_read_only(root=Path("/")) -> bool`: `/boot` is there and `os.access(…, os.W_OK)` says no, which holds for root on a read-only mount (tried). `check` asks it before `room` and answers `Wait("disk", "/boot read-only")`.
  - `check(step, *, manual: bool) -> Set | Wait`: everything above in order, for Tasks 2 and 11. `HandoverError` is raised, never returned.
- `own_apps.simulate` gains `options: tuple[str, ...] = ()`, put before `--`, and `Simulation` gains `words: str = ""`: apt's sentence when it refused, which today goes to the log only.

- [ ] **Step 1: Failing tests** (`test_handover.py`; commands faked as in `test_own_apps.py`; the answers of apt are real ones, from the package lists of both 1.5.4 ISOs, in `/home/dungleviet/caramos-dev/caramos-1.7/plan-4b/apt-runs/`; copy the `Inst` lines and errors into the test as fixtures):
  - `test_no_handover_before_its_release`: the real registry has no id ending in `STEP` while `release_metadata.PRODUCT_VERSION` is `1.7.0` or older; Task 14 replaces it.
  - `test_edition`: info `Cinnamon` with both `mint-info-*` → cinnamon; info `Cinnamon` with only `mint-info-xfce` → xfce; info `MATE` with `mint-info-cinnamon` → `HandoverError` naming MATE; no info and only `mint-info-xfce` → xfce; neither → `HandoverError`; `UBUNTU_CODENAME` other than `noble` → `HandoverError`. The spellings `caramos_edition_guard` accepts (BOM, CRLF, quotes, case) give the same answer.
  - `test_source_state`: `Enabled: no`, `Enabled: false`, a commented `#deb` line and a source renamed to `*.sources.disabled` → off; no file with `PPA_PATTERN` → missing; `caram-os-test` alone → missing; one enabled among several → on.
  - `test_versions`: candidate of the meta below `HANDOVER_RELEASE`, above `listed(…, engine)`, or none → `Wait("not-published")` whose detail names the package; `caramos-artwork` missing → the same; `1.7.0.2~test3-0caramos1` counts as release `1.7.0.2`.
  - `test_what_a_person_removed_stays_removed`, from the files of `apt-runs/`: `bulky` removed (Cinnamon) → the simulation with the meta installs `mint-meta-cinnamon` and `bulky`, the one without it neither: `without_meta` is True, `asked` is common, cinnamon, branding and `caramos-artwork`, and the log names `bulky`. The same for `mintbackup` (`mint-meta-core` goes with it) and for `mugshot` (Xfce). `gnome-calendar` removed → the meta goes in, nothing else does. Only `mint-meta-*` new, and everything there → the meta goes in.
  - `test_the_meta_cannot_go_in`: the simulation with the meta fails, the one without it works → `without_meta` is True and apt's sentence is in the log, also when a held package is the reason. Both fail without a hold → `HandoverError` with apt's sentence.
  - `test_a_hold_that_matters`: `xfce4-whiskermenu-plugin` not installed and held (`apt-mark showhold` names it all the same) → both simulations fail → `Wait("held", "xfce4-whiskermenu-plugin")`; not installed and not held → a `Set` that brings it in; `fcitx5` held at an older version, and `linux-generic` held → a `Set`; two made-up packages that matter → both names, sorted, separated by one space; the same with a third held package that apt has no candidate for → the same two names.
  - `test_a_transaction_that_removes_is_refused`: `HandoverError` with `refusal()`'s words.
  - `test_no_recommends`: every `apt-get` call of this module has `--no-install-recommends`.
  - `test_room`: Installed-Size and Size summed from `apt-cache show` of exactly these versions; `/boot` on its own drive with 40 MiB free passes, 20 MiB does not (`shortages` with an initramfs of 0, so `/boot` needs `BOOT_MARGIN` only); the wait's detail is `diskspace.detail`'s, for example `/ 740`.
  - `test_a_read_only_boot_waits`: `/boot` read-only with room enough → `Wait("disk", "/boot read-only")`, and no error; no `/boot` at all → a `Set`.
  - `test_the_row_of_its_own_release`: engine 1.7.0.4, step 1.7.0.2 → `decide("1.7.0.2", asker="handover", manual=…)`, and never another release.
  - `test_begun`: only `BEGUN` there; only `caramos-artwork` half-installed; one package of the set unpacked: each → True, and `check` does not call `decide` (H13). `caramos-artwork` installed and nothing else → False. The done marker → False whatever else is there. `BEGUN` that cannot be read → True, and `begun_record()` is None.
  - `test_order`: with everything wrong at once the answer is, one after the other as each is repaired: edition, source, row, versions, hold, `/boot` read-only, room.
- [ ] **Step 2: Run** `-p 'test_handover.py'` → the module is missing.
- [ ] **Step 3: Write it.** `choose_set` runs two simulations (with the meta: `caramos-desktop-<ed>=<v>`; without: common, `<ed>`, branding). Both work: packages that only the first installs, that are not on the computer and are not `mint-meta-*`, decide `without_meta`. Only the second works: `without_meta`. The second fails and packages are held: again with every held package named whose candidate is another version than the installed one, one that is not installed included, and `--allow-change-held-packages` (a held package without a candidate is left out: naming it makes the whole simulation fail); when that works, drop them one at a time and keep those without which it fails: they are the detail of `held`. Else `HandoverError`. apt's `--ignore-hold` is no use: it needs the same flag and names nothing (tried).
- [ ] **Step 4: Run** the file, then the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: what a computer needs for the handover, and why it waits`

### Task 2: Everything on the disk before the start (L, stream A, after 1)

**Files:** Create `caramos_ota/handover_download.py`, `tests/test_handover_download.py`.

**Interfaces**
- Consumes: Task 1.
- Produces:
  - `@dataclass(frozen=True) class Readiness: ready: bool; reason: str = ""; detail: str = ""; error: str = ""`.
  - `prepare(step, *, manual: bool = False) -> Readiness`: Task 1's `check`; on `disk` once `make_room()` and again (not for a read-only `/boot`, where nothing can be deleted); then the download, the unknown forms, the artwork; writes the state file last. Never raises: a `HandoverError` and an unexpected error are `Readiness(False, error=…)`.
  - `ready_files(step) -> Prepared | None`: what the state file says, when every file is still in apt's archive folder with its size and the PPA's candidates in apt's lists are still those versions. Needs no network and no lock.
  - `@dataclass(frozen=True) class Prepared: release: str; edition: str; asked: tuple[str, ...]; reinstall: tuple[str, ...]; files: tuple[tuple[str, int], ...]; without_meta: bool`.
  - `STATE = STATE_DIR / "handover.json"` (0644, schema 1, `Prepared` plus `at`); `forget() -> None` deletes the listed files and the state file, called after the done marker.
  - `make_room() -> None`.

- [ ] **Step 1: Failing tests:**
  - `test_download_comes_after_the_questions`: with each `Wait` of Task 1 nothing is fetched and no state file is written.
  - `test_download_command`: `apt-get install --download-only --yes --no-install-recommends …` with exactly `Set.asked`; a second command with `--reinstall` for the unknown forms. A failed fetch → `not-downloaded`; `lock_held(output)` → `apt-busy`.
  - `test_the_files_come_from_print_uris`: names and sizes are those of `apt-get --print-uris` of the same request, an epoch's `%3a` included; a size that differs afterwards → `not-downloaded`.
  - `test_ready_files`: all there → `Prepared`; one deleted, one shorter, a broken or older-release state file, or a newer candidate in the lists → None.
  - `test_make_room_removes_kernels_only`: from an `autoremove` simulation with `linux-image-6.14.0-29-generic` and `gimp`, the command removes the kernel only; when removing it would remove anything else, nothing; the running kernel never. `apt-get clean` runs first, and the kernels only when that was not enough.
  - `test_unknown_patched_forms`: `dpkg --verify cinnamon-common nemo-data mintreport` names `applet.js`; its sha256 is in the `known-checksums.tsv` read out of the downloaded `caramos-settings-common` .deb → no reinstall; it is not → `cinnamon-common=<installed version>`, when that version is still offered; not offered → log only. A file the package does not patch does not count.
  - `test_edited_artwork_is_kept`: a `.svg` in `/usr/share/icons/Tela-circle` whose md5 is not the one in the .deb's `md5sums` is in `set-aside/artwork.tar.xz` with its full path; equal ones are not; a file some package owns is not; no difference → no archive; the archive is written once per version of `caramos-artwork`, and only while it stays under 50 MiB: above, only the list of names (`artwork.txt`).
  - `test_apt_cleaned_up_meanwhile`: Mint's apt settings (`90mintsystem`) delete downloaded files after 7 days or above 500 MB. The next `prepare` downloads again and logs `the downloaded packages are gone from apt's folder, downloading again`: no error and no failure.
  - `test_already_prepared_does_nothing_again`: the same set still in place → no second download, no second look at 46,000 files.
- [ ] **Step 2: Run, fail. Step 3: Write it.** The .deb is read with `dpkg-deb --fsys-tarfile` through `tarfile`, one member, never unpacked to disk; `md5sums` with `dpkg-deb --ctrl-tarfile`. It runs in `caramos-ota-auto-update.service`, which has no sandbox and the lowest disk priority; never in `caramos-ota-check.service`.
- [ ] **Step 4: Run** → pass. **Step 5: Commit.** `[build] caramos-ota: the handover's packages are downloaded before the start that installs them`

### Task 3: Ask the step before promising a start (M, stream A, after 2)

**Files:** Modify `caramos_ota/auto_update.py` (`run`, `record`, `changes_open_desktops`), `caramos_ota_notifier/auto_update.py` (`WAITS_ITS_TURN` moves), tests `test_auto_update.py`, `test_boot_update.py`.

**Interfaces**
- Consumes: `handover.step_in`, `handover_download.prepare`, `Readiness`; imported inside the call.
- Produces: `record(outcome, update, reason="", detail="")`: `state["auto_update"]["detail"]`, for the Update Center only; `without(plan, step)`: the plan without that migration.

The flow of `run()`, when `step_in(plan)` finds the step:

| `skip_reason` says | `prepare` | What happens |
|---|---|---|
| `live`, `overlayroot`, `metered`, `battery`, `ota-busy`, `apt-busy`, `failed-before` | not asked | as today |
| `disk` | asked: when it is the computer's turn it makes room | then `skip_reason` once more; `disk` is recorded with `diskspace.detail` |
| nothing, or `in-use` | ready | as today: installs now, or is left for the next start |
| nothing, `in-use`, or still `disk` | waits | `skip_reason` is asked again for `without(plan, step)`. Other changes there: they install or wait for a start as today; the step is part of that run and says its reason again itself. No other change: `record(SKIPPED, update, …)` with the reason and detail of `prepare` (a computer that waits for its turn is not told about its disk), any start-up flag goes, nothing else runs |
| nothing, or `in-use` | `error` | Other changes in `without(plan, step)`: they install or wait for a start as today, and the step says its error itself in that run (Task 11's `MigrationRefused`: the changes before and after it run, the run ends as failed). No other change: `record(FAILED, …)` and `write_result` with the error as output; no start is used up for it. `prepare` is asked again at each check, and the person is told once per release: the network or a mirror may have failed for a moment only. The computer stops trying by itself only when the step itself failed in an update, once in a release |

`failed-before` is the answer for the same update only. When only the step is left, it is the answer when the step itself failed in this release (`state["auto_update"]["step_failed"]`: the newest transaction stopped at it), and never for a failure of another change, of apt or of the network. The next release starts anew: its other changes install, and the step says its error once more. `skip_reason` gives `failed-before` no more when `handover.begun()`: what has begun is tried again at every check. While `begun()`, the last two rows treat the plan as one without other changes: nothing else runs, because what comes after the step waits for its end (Task 11). The failure page of such a handover comes once per release too: `write_result` is left out when the last result is a failure of the handover (`result["handover"]`) in the same release; only a failure of the step itself is told after a passing one, because its page has another log. On a computer that runs on packages already (`superseded_here(step)`) the step is not asked, and the update runs as one without it.

With automatic updates off `run()` installs nothing, as today. When only the step is left it asks `handover.check(step, manual=False)` first, without a download, and records a wait of the four codes in `WAITS_ITS_TURN` with `record(SKIPPED, …)`; any other answer records nothing. That set is in `caramos_ota_notifier/auto_update.py` today; it moves to `caramos_ota/auto_update.py`, and the notifier imports it under the same name, so that the engine never imports the notifier.

- [ ] **Step 1: Failing tests:** one per row, and:
  - `test_an_error_does_not_hold_the_others`: plan = an old migration, the step (error), a hotfix after it → `run_upgrade` is called for that release; the same update at the next check → `failed-before`, nothing runs; the next release with another hotfix → it is called again.
  - `test_begun_is_not_held_by_a_failure`: the last try is `failed`, `begun()` → it runs again; two failures of one release give one result file.
  - `test_begun_holds_the_others`: `begun()`, a hotfix after the step, `prepare` waits or has an error: `run_upgrade` is not called, and the step's own reason or error is recorded.
  - `test_automatic_updates_off`: a step outside its turn → `rollout` is recorded and nothing is fetched; one whose turn has come → nothing is recorded.
  - `test_a_step_that_waits_does_not_hold_the_others`: plan = the step (waits, `rollout`) and an `anytime` migration, someone logged in: the migration installs now, no flag, the recorded reason is `rollout`.
  - `test_only_the_step_left_and_waiting`: `run_upgrade` is not called; three checks in a row leave no flag and no `gave-up`.
  - `test_ready_and_someone_logged_in`: the flag is written, reason `in-use` (TC-HO-24).
  - `test_old_migrations_and_a_waiting_step`: a pre-1.3.4 migration in the plan: the flag is left for it.
  - `test_without_the_module`: `handover` cannot be imported: today's flow, with one line in the log.
  - `test_a_plan_without_the_step_asks_nothing`; `test_the_detail_is_not_reported`: `stats` sends the code only.
- [ ] **Step 2: Run, fail. Step 3: Write it. Step 4: Run** the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: a computer is left for a start only when the handover can go`

### Task 4: Typing first: files back and the repair at every start (M, stream A, after 1)

**Files:** Modify `caramos_ota/unfinished.py`, `caramos_ota/auto_update.py` (`boot_run`), `lib/systemd/system/caramos-ota-boot-update.service`, `packages/caramos-desktop/lib/adopt.sh` (`caramos_adopt_postinst`); tests `test_unfinished.py`, `test_boot_update.py`, `packages/caramos-desktop/tests/test_adopt.py`.

What a cut leaves: while `caramos-settings-common` is unpacked and not configured, the old files that its adoption took over exist only as `<file>.caramos-adopt`. Among them are `/etc/profile.d/caramos-fcitx5.sh`, the Fcitx and Lotus login entries in `/etc/xdg/autostart`, `/etc/dconf/profile/user` and the Lotus source. The unpack of `caramos-artwork` can lie inside this window: seven minutes on a slow drive. Whoever logs in then has no Vietnamese typing and none of CaramOS's defaults. The diversions and patches leave no such hole: their libraries keep a whole file at the path at every moment.

**Interfaces**
- Consumes: `handover.begun`, `handover.BEGUN` (Task 1), imported inside the call; when that module cannot be loaded, the presence of the file `BEGUN` is the answer. From 4a Task 15 `cli.repair_unfinished(*, downloaded_only: bool) -> tuple[bool, dict[str, str]]`.
- Produces:
  - `unfinished.put_back(root=Path("/")) -> list[str]`: for each `*.caramos-adopt` below `/etc` whose `<file>` is not there (no file and no link), a **copy** under that name with content, mode and owner: temporary name, `fsync`, rename. The `.caramos-adopt` stays: it tells the package that the file is CaramOS's old one. A path that fails is logged and the others go on. No apt and no dpkg, so it needs no lock and takes milliseconds.
  - `unfinished.repair()` calls it at its end, whatever happened, unless `apt_busy()`: a repair that stops half-way in the daytime leaves nothing aside either, but while another program installs, a missing file can be the middle of its work, and a copy would make that program's dpkg ask about a file nobody edited. The next repair looks again.
  - `auto_update.first_repair() -> None`, the first thing `boot_run()` does. In a live session or under `overlayroot`: nothing. Else `put_back()`; then, when `begun()`, the packages of the set are not all configured and the battery is not under `REPAIR_BATTERY = 10` %: the message of Task 5's key `handover`, `wait_for_apt()`, `cli.repair_unfinished(downloaded_only=True)` and `put_back()` once more. At a start no `put_back()` asks whether apt is busy: the login screen comes next. It asks nothing else: not the setting, the flag, the count of tries, the room, the network or the last failure. It never raises.
  - `auto_update.keep_handover_packages()` (23/12/2026, vm-cin1 finding 1): `apt-mark manual` for the packages of step 6 of Task 11 that are on the disk, and for `caramos-artwork` as long as `caramos-settings-common`, which needs it, is not installed. It is the second guard: the install names every package of the set, so apt writes no automatic mark for them (step 6 of Task 11), and this one is for a handover that an older caramos-ota began. `first_repair()` calls it last while a handover has begun: after the repair, which puts apt's automatic marks back, and also where it does not repair (battery, apt busy, a repair left out by its note, nothing unfinished), but not while a repair that did not end in its time still runs. `system_update.cleanup()` calls it instead of `apt-get autoremove`, which it leaves out until the handover has ended. After a cut dpkg's last changes are in its journal (`/var/lib/dpkg/updates`), which apt does not read: `apt-mark manual` says "can not be marked as it is not installed" and exits 0. So `own_apps.mark_manual()` asks `apt-mark showmanual` afterwards and returns the names that have the mark, and the log names the others. `apt-mark showauto` is no answer here: it leaves such a package out too, although the automatic mark is written.
- `caramos_adopt_postinst`, before anything else it does: when `<file>` and `<file>.caramos-adopt` have the same content and `<file>.dpkg-dist` is there, the package's file takes the place: `mv -f -T <file>.dpkg-dist <file>`. dpkg took the copy for a person's file and kept it. Tried with dpkg of noble: without this rule the old file stays for ever; with it the new file is in place and dpkg records it as unchanged; a copy that a person has edited since stays, with the `.dpkg-dist` next to it. It holds for every apt run that configures the package, not only ours.
- The unit starts when either file is there: `ConditionPathExists=|/var/lib/caramos-ota/boot-update-pending` and `ConditionPathExists=|/var/lib/caramos-ota/handover-begun`. `ConditionKernelCommandLine` keeps its form without `|`. `boot_run()` without a flag goes on when `begun()`; with the done marker there it calls `handover.finished()` and ends.

- [ ] **Step 1: Failing tests.** Each looks at the files that a login would find, not only at the calls. Fake root with the five files above at `.caramos-adopt` only:
  - `test_typing_is_there_whatever_holds_the_step`: one run each with the battery at 30% and at 5%; no room on `/`; another migration in the plan and no network; the last try recorded as failed; three starts used up; automatic updates off; apt busy; apt's files gone; a repair that raises, and one that ends in an error: after `boot_run()` all five files are there with their old content and mode.
  - `test_the_repair_runs_first`: in each of these cases except the battery at 5% and apt busy, `repair_unfinished` was called before `skip_reason`, `wait_for_network` and the flag's count.
  - `test_live_and_overlay_write_nothing`; `test_nothing_unfinished_is_silent`: no message, no `apt-get`.
  - `test_put_back`: an existing `<file>` is not touched, a link neither; a folder that is a link out of the root is not followed; cut before the rename → the next call ends well.
  - `test_another_program_installs_in_the_daytime`: `repair()` with apt busy copies nothing; free again, it copies; `first_repair()` copies in both cases.
  - `test_the_unit_starts_for_either_file`: both conditions with `|`, the kernel condition without.
  - in `test_adopt.py`, with the real dpkg in a fake root: `test_a_copy_that_was_put_back_gives_way` (unpacked, and half-installed then reinstalled; the new file, no `.dpkg-dist`, no `.caramos-adopt`, `dpkg --verify` is silent), `test_a_copy_that_a_person_edited_stays`, and both for a file of `/etc/dconf/db` (`.dpkg-dist` goes to `set-aside` only in the second).
- [ ] **Step 2: Run, fail. Step 3: Write it. Step 4: Run** the unit suite and `python3 -B -m unittest discover -s packages/caramos-desktop/tests -p 'test_adopt.py'` → pass. **Step 5: Commit.** `[build] caramos-ota: after a power cut the input method is there at the next login, whatever else has to wait`

### Task 5: A start that needs no network (M, stream A, after 3 and 4)

**Files:** Modify `caramos_ota/auto_update.py` (`_waiting_update`, `skip_reason`, `boot_run`, `install`, `run_upgrade`, `BOOT_TEXTS`), `caramos_ota/cli.py` (option `--offline`), `caramos_ota_update/cli.py` and `runner.py` (option `--only`), tests `test_boot_update.py`, `test_ota_apt_resilience.py`, `test_pending_outcome.py`.

**Interfaces**
- Consumes: `handover_download.ready_files`, `handover.begun`, `first_repair` and `REPAIR_BATTERY` (Task 4); from 4a Task 15 `cli.repair_unfinished`.
- Produces:
  - `caramos-ota-update --only <migration id>`: runs that one migration of the plan. The version of CaramOS rises only when nothing else of the plan is left.
  - `caramos-ota --upgrade --yes --unattended --offline`: **the step alone, without network**: `repair_unfinished(downloaded_only=True)`, then `caramos-ota-update --only <the step>`; no `verify_repo`, no `apt_update`, no self-update, no `finish_outside_packages`, `update_own_apps` or `zalo_update`. `--offline` without `--unattended`, or without the step in the plan, is refused.
  - `run_upgrade(…, offline: bool = False)`, `install(…, offline: bool = False, limit: float | None = None)`. The step (Task 11) knows a start by `runner.DEADLINE_ENV`, which `install(at_start=True)` sets already; there is no second variable.
  - `skip_reason(…, begun: bool = False)`: with it only `live`, `overlayroot`, a running apt or caramos-ota and a battery under `REPAIR_BATTERY` count at a start; in the daytime everything counts as today except `failed-before` (Task 3).

`_waiting_update()` goes on though automatic updates are off when `handover.begun()`, for the step alone: half a handover is finished whoever started it (H14).

`boot_run()` after `first_repair()`, with the step in the plan:

| State | What happens |
|---|---|
| begun | The step alone and first: `skip_reason(at_start=True, begun=True)`, the count of tries, the message, `install(…, offline=True)`; no wait for a network. Then, only when the done marker is there, the other changes of the plan, when there are any and automatic updates are on, take today's path in the same start. After three tries without an end: `gave-up`, and the later starts do Task 4's part only; the daily check goes on trying, and the Update Center offers it |
| not begun, only the step is left | (1) `skip_reason(at_start=True)`, `metered` ignored; (2) no `ready_files` → `record(SKIPPED, …, NOT_DOWNLOADED)`, the flag goes, **no message on the screen**; (3) the message, the count of tries; (4) `wait_for_network(10)`, its answer ignored: it gives the step a chance to hear a 0% (its request takes at most `rollout.TOTAL_SECONDS`, 20 s); (5) `install(…, at_start=True, offline=True)` |
| not begun, other changes too | today's path; the step at its end installs from the cache all the same |

**One time limit for the whole start:** `boot_run()` sets it, `BOOT_MINUTES` from now, before `first_repair()`, and hands it to every `install(…, limit=)` as `runner.DEADLINE_ENV`. When the repair has used it up, the step and the other changes are left for the next start (`time-limit`). So a start takes at most the 15 minutes and the one thing that was running then, and the unit's 40 minutes stay enough.

**The count of tries** goes up once in a start, for the step and the other changes together. `give_up_at_start()` deletes the flag while `handover-begun` still starts the unit, so `boot_run()` reads `BOOT_GAVE_UP` too: with this update's key there it does Task 4's part only. While `begun()`, nothing deletes the flag but the end of the handover or `gave-up`: a start whose step fails or waits after the message (a full disk, a held package, a read-only `/boot`: the step's own checks) has counted its try, and the daily check keeps the count when the step waits, its preparation fails or a part of the update waits (`_step_waits()`, `_step_failed()`, `install()`'s `EXIT_PENDING`). Waits found before the message (battery, apt busy, `time-limit`) do not count. A step that waits at every start therefore reaches `gave-up` too; the daily check and 'Cập nhật ngay' go on with it, and when a later run ends the step, the flag goes with it. A new release has another key and starts from 0.

- [ ] **Step 1: Failing tests:**
  - `test_missing_files_do_not_hold_the_login_screen` (TC-HO-27): `nm-online`, Plymouth and `run_upgrade` are never called; the reason is `not-downloaded`; the flag is gone.
  - `test_a_prepared_start_works_without_network` (TC-HO-24): `wait_for_network` says no, and the update runs with `--offline`.
  - `test_begun_goes_first_and_alone`: begun, a hotfix in the plan, no network: the step ran to its end, then the hotfix is recorded as `no-network`, and the version has not risen. With a network both ran.
  - `test_begun_is_held_by_little`: battery at 30%, no room, a failure recorded → it runs; battery at 5%, apt busy → it waits, with that reason.
  - `test_not_begun_on_battery_waits`; `test_a_metered_connection_does_not_matter_offline`; `test_three_tries_then_only_the_repair`: three starts cut off, and three that failed; the fourth and the fifth call `first_repair` and nothing else, though the flag is gone; with a new release the step is tried again.
  - `test_begun_and_waiting_holds_the_others`: the step ends in `disk`: the hotfix has not started.
  - `test_one_limit_for_the_start`: the repair takes 9 minutes: both installs get the same limit, 6 minutes away; it takes 16: neither begins, the reason is `time-limit`.
  - `test_offline_reaches_nothing`: `cli.main` with `--offline`: every function named above raises when called, and none is; `repair_unfinished` is called once with `downloaded_only=True`.
  - `test_only_leaves_the_version`: `--only` with another migration left, and with none.
  - `test_other_changes_take_the_old_path`; `test_begun_and_switched_off_is_finished` (the step runs, a hotfix in the plan does not); `test_switched_off_and_not_begun_drops_the_flag`.
  - `test_boot_texts_have_no_hook`: no letter of `BOOT_TEXTS["vi"]` contains U+0309 after NFD.
  - `test_the_unit_waits_long_enough`: `TimeoutStartSec` of `caramos-ota-boot-update.service` is at least `BOOT_MINUTES` + 20 minutes, the limit of the whole start and the longest single step (measured: `caramos-artwork` takes 415 s to unpack at 120 IOPS, 517 s over the same files).
- [ ] **Step 2: Run, fail. Step 3: Write it.** New key `handover` in `BOOT_TEXTS`, shown with `once` below it instead of the count of steps: vi `Đang cập nhật CaramOS. Có máy mất 10 phút. Đừng tắt máy.` (checked: no hook above; "ổ cứng" would have one), en `Updating CaramOS. On some computers this takes 10 minutes. Do not turn it off.` Task 4 needs this key: whoever is first adds it.
- [ ] **Step 4: Run** the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: a prepared handover installs at a start without network`

### Task 6: The old files go, by a list with its conditions (L, stream B, now)

**Files:** Modify `packages/caramos-desktop/data/leftovers/*.txt`, its `README`, `tools/maintscripts.py` (`_leftovers`), `tests/test_maintscripts.py`, `tools/build/tests/test_adoption_leftovers.py`. Create `caramos_ota_update/leftovers.py`, `tests/test_leftovers.py`.

**Interfaces**
- Produces, in the lists and in the shipped `/usr/share/caramos/adoption/leftovers.txt`: a line `# when: <word>` holds for every path after it until the next one. Every list starts with one; `_leftovers` keeps these lines, writes `# list: <NN>-<area>` before each list, and refuses an unknown word or a path before the first one. The words:

| Word | Deleted when | Lists |
|---|---|---|
| `always` | `caramos-settings-common` and `caramos-branding` are configured | 20-boot, 20-cinnamon-code, 30-defaults, 30-greeter, 40-system, the unit of 35, 50-menu without its two programs, 60-live-session (below) |
| `cinnamon` | `caramos-settings-cinnamon` is configured, or Cinnamon is not installed | 30-cinnamon-spices: its catalogs are in that package now, and a computer that got the Xfce packages would lose the Start menu's translations; 40-cinnamon-session, first part |
| `no-cinnamon` | Cinnamon is not installed | 40-cinnamon-session, its three `/etc/xdg/xdg-cinnamon/autostart` lines |
| `xfce` | `caramos-settings-xfce` is configured, or Xfce is not installed | 40-xfce-defaults |
| `unnamed` | last of all, when nothing names the path any more | the two programs of 35, the two of 50 |

"Installed" is dpkg's word, `${db:Status-Status}` = `installed`: Cinnamon is the package `cinnamon`, Xfce the package `xfce4-session`. "Configured" is the same state of the settings package.

**The files of the 1.6.0 ISO's English live session:** a new list `60-live-session.txt` (`always`) names `/usr/lib/caramos/live-english`, `/usr/lib/caramos/typing-off.sh`, `/usr/lib/systemd/system/caramos-live-english.service` and its link in `/etc/systemd/system/multi-user.target.wants/`; not the folder `/usr/lib/caramos`, which is `caramos-settings-common`'s too. The README asks for a row of every path in `known-checksums.tsv`, and 2b Task 9 brings those rows with the released 1.6.0 ISOs. Whichever of the two is merged second adds the list, with the figures of the tests.

- `leftovers.remove(root=Path("/"), *, log) -> Result`; `@dataclass class Result: removed: list[str]; kept: list[tuple[str, str]]` (path, why). It never raises for one path: that path is kept with the reason. It raises `LeftoversError(Exception)`, defined here, when dpkg cannot say who owns the files, before anything is deleted.
- `leftovers.after(result, *, context) -> None`: `glib-compile-schemas /usr/share/glib-2.0/schemas`, `systemctl daemon-reload`, `update-initramfs -u` when a path of `20-boot` went; a failure is one log line and nothing more (4.5: "A boot command that fails is not a failed handover").

- [ ] **Step 1: Failing tests** (fake root; `dpkg-query` faked):
  - `test_the_three_conditions`: listed, known, unowned → gone; each one missing → kept, with its reason; `/etc/default/grub` in the table and not in the list → kept.
  - `test_dpkg_cannot_answer_deletes_nothing`: `dpkg-query -S` ends with 2, dies of a signal, prints nothing at all, or is silent about one asked path → `LeftoversError`, and every file is there.
  - `test_the_answers_of_the_real_dpkg`, lines copied from dpkg 1.22.6: a folder asked with a slash at its end is answered without it → owned; `diversion by <package> from: <path>` and `local diversion from: <path>` alone → answered, no owner; the path behind `to:` → kept.
  - `test_the_other_desktop_keeps_its_files`: both desktops with `caramos-settings-cinnamon` → every path of 40-xfce-defaults is there; with `caramos-settings-xfce` → every path of 40-cinnamon-session and of 30-cinnamon-spices; one desktop → the other's are gone. `cinnamon` removed with its settings left (`config-files`) counts as not installed.
  - `test_an_edited_login_screen_stays`: `slick-greeter.conf` with the clock that CaramOS Looks writes into it → kept, with its reason.
  - `test_links_first_and_as_text`: `default.xml` goes before `xfce4-panel.xml` and only when that one will go too: with an edited `xfce4-panel.xml` both stay; a link with another target stays.
  - `test_folders_last_and_only_empty`: deepest first; a folder with one file of the administrator stays.
  - `test_programs_that_are_still_named`: `caramos-blueman-applet` stays while a file in `/etc/xdg`, in `/etc/systemd/system` or in an account's `~/.config/autostart` contains its path; an autostart folder that cannot be read (encrypted home) → stays; a link there is not followed; else it goes.
  - `test_cut_anywhere`: stop after each deletion, run again → the same end.
  - `test_a_path_that_became_a_folder_or_a_device_stays`; `test_outside_the_root_stays`: a parent folder that is a link out of the root.
  - in `test_maintscripts.py`: `test_the_conditions_are_shipped`, `test_a_list_without_a_condition_is_refused`; in `test_adoption_leftovers.py`: the number of paths per word is 184, 192, 3, 27 and 4 (410 lines, 414 with the four of 60-live-session; correct the figures here if a list has changed since 23/12/2026).
- [ ] **Step 2: Run** `-p 'test_leftovers.py'`, `make -C packages/caramos-desktop test`, `python3 -B -m unittest discover -s tools/build/tests -t tools/build -p 'test_adoption_leftovers.py'` → fail. **Step 3: Write it.** All owners are asked in one `dpkg-query -S` call with `LC_ALL=C`, before the first deletion. It ends with 1 as soon as one path has no owner, which is normal here, so the answer counts only when the exit code is 0 or 1 **and** every asked path is named: as `<package>: <path>`, in a line `no path found matching pattern <path>`, or in a diversion line. Paths are compared without a slash at the end: 102 listed folders have one, and dpkg answers without it. A diversion line (`diversion by … from:`, `local diversion from:`) names no owner; a path behind `to:` holds another package's file and is kept. The hash is taken from an open file descriptor (`O_NOFOLLOW`) of a regular file.
- [ ] **Step 4: Run** → pass. **Step 5: Commit.** `[build] caramos-ota: the handover removes the old files by the reviewed list and its conditions`

### Task 7: Who was here before (M, stream B, now)

**Files:** Create `caramos_ota_update/accounts_file.py`, `tests/test_accounts_file.py`. Modify `packages/caramos-desktop/README.md` (the line of a step), `packages/caramos-desktop/tests/test_user_steps.py`.

**Interfaces**
- Produces: `accounts() -> dict[int, str]`: `/etc/passwd` between `UID_MIN` and `UID_MAX` of `/etc/login.defs` (1000 and 60000 without it), never `getent`: a slow directory server must not hold a start; such accounts are recognised by their home (4.3). `baseline(steps: Path, ledger) -> dict[str, int]`. `write(root, *, ledger, now) -> None`: S7's JSON (`json.dumps(…, indent=1)`), `system` and every `mode` `"handover"`, a new `uuid4`, 0644, `/var/lib/caramos` 0755, temporary file, `fsync`, rename, `fsync` of the folder. `write_done(root, *, release, now)`: `/var/lib/caramos/handover-done`, JSON with `schema` 1, `release`, `at`, written the same way.
- A user step whose change a migration also makes has the line `# migration: <id>` among its first 20 lines. `test_every_step_names_its_migration_or_none`: `# migration: none` else.

`baseline` for a desktop: go up the steps of that desktop and `all` in number order; stop before the first one that names no migration, or whose migration is not in the ledger as really run (`source` other than `superseded-by-package`). No steps → 0.

- [ ] **Step 1: Failing tests:** `test_the_format_is_the_runners`: the runner's own `caramos_user_steps.accounts.read_accounts` reads the file, and the shell of `97caramos-user-steps` finds its `id`; `test_baseline_stops_at_a_skipped_migration` (H3): steps 1, 2, 3, migration of 2 superseded → 1; `test_baseline_per_desktop`; `test_a_second_run_writes_a_new_file` while there is no marker; `test_thirty_accounts`; `test_system_accounts_and_nobody_are_not_listed`; `test_the_modes`: a normal user can read both files, with `umask 077` too; `test_a_link_is_not_written_through`; `test_no_step_touches_looks` (H17): no file of `payload/caramos-settings-common/usr/share/caramos/user-steps/` contains `enabled-extensions`, `.config/caramos/look` or `/etc/caramos/look`, though `old-defaults.json` lists a value for the first; `test_decide_with_this_file`: through `caramos_user_steps.decide.decide`, a listed account runs from the baseline, a new one is stamped, one of a directory server with an older home runs from the baseline.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4: Run** both suites → pass. **Step 5: Commit.** `[build] caramos-ota: the accounts that were there before the handover, and how far they are`

### Task 8: What the person reads when an update waits for them (M, stream C, now)

**Files:** Modify `caramos_ota_notifier/ui.py` (`waiting_text`, `failure_texts`), `caramos_ota_notifier/auto_update.py` (`login_choice`, `waiting_notice_texts`), `caramos_ota/cli.py` (`run_migration_update`), `po/`; tests `test_auto_update_notifier.py`, `test_notifier_ui_static.py`.

**Interfaces**
- Consumes: `state["auto_update"]["detail"]` (Task 3); until Task 3 is merged it is absent and reads as `""`.
- Produces: `waiting_text(reason, detail="")`; the place on the page where Task 9 puts its button.

The texts. Vietnamese is the original:

| Reason | Vietnamese | English | Button |
|---|---|---|---|
| `disk` | `Ổ đĩa sắp đầy nên bản cập nhật chưa cài được. Bạn xóa bớt khoảng {mb} MB là được, chẳng hạn trong thư mục Tải về và Thùng rác. Lần kiểm tra sau máy sẽ tự cài.` | `This update needs about {mb} MB more free space. Try emptying the Trash and your Downloads folder; the update then installs by itself after the next check.` | — |
| `disk` on `/boot` | `Phân vùng khởi động (/boot) còn quá ít chỗ nên bản cập nhật chưa cài được. Bạn bấm Nhờ hỗ trợ để bọn mình giúp nhé.` | `The boot partition (/boot) is too full for this update. Click Ask for help and we will sort it out with you.` | the existing one |
| `disk`, detail `/boot read-only` | `Phân vùng khởi động (/boot) đang bị khóa ghi nên bản cập nhật chưa cài được. Bạn bấm Nhờ hỗ trợ để bọn mình giúp nhé.` | `The boot partition (/boot) is read-only, so this update cannot be installed. Click Ask for help and we will sort it out with you.` | the existing one |
| `ppa-disabled` | `Nguồn cập nhật của CaramOS đang tắt trên máy này, nên máy không nhận được bản mới.` | `The CaramOS update source is turned off on this computer, so new versions cannot arrive.` | Task 9's |
| `held` | `Phiên bản của {packages} đang bị khóa trên máy này, nên bản cập nhật chưa cài được. Muốn mở khóa, bạn mở Terminal rồi chạy lệnh dưới đây.` then `sudo apt-mark unhold {packages}`, selectable | `{packages} is locked to its current version on this computer, which keeps the update from installing. To unlock it, run this in a terminal:` | `Chép lệnh` / `Copy the command` |

With empty `detail` the first sentence of 4a stays. `run_migration_update` prints `Part of this update waits: <reason>.` instead of "CaramOS tries again by itself". The failure page of `EXIT_PENDING` shows the text of the reason from the newest transaction (`auto_update.pending_reason()`, and its `detail`).

`login_choice`: `disk`, `ppa-disabled` and `held` give a notification at the first login after the wait began and then at most one every 7 days, no window. Today they open the Update Center at every login, for somebody who may have locked a version on purpose. With automatic updates off, `waiting_reason` answers for the codes of `WAITS_ITS_TURN` too, and `login_choice` is silent for them (H14); every other update still opens the window there.

The likely lock (H1) is `xfce4-whiskermenu-plugin` on Xfce. The person then reads: `Phiên bản của xfce4-whiskermenu-plugin đang bị khóa trên máy này, nên bản cập nhật chưa cài được. Muốn mở khóa, bạn mở Terminal rồi chạy lệnh dưới đây.` and `sudo apt-mark unhold xfce4-whiskermenu-plugin`. The sentence is also right for a package that is locked and not installed.

- [ ] **Step 1: Failing tests:** `test_every_reason_has_a_sentence` with details; `test_a_hold_names_the_package_and_the_command`, with that package and with two; `test_disk_says_how_much`; `test_a_read_only_boot_is_not_called_full`; `test_a_notice_a_week`; `test_switched_off_and_waiting_its_turn_is_silent`; `test_packages_from_detail_are_names`: a detail that is no list of `PACKAGE_NAME` matches gives the general sentence, never a command.
- [ ] **Step 2: Run, fail. Step 3: Write.**
- [ ] **Step 4: Run** the unit suite; render the five pages in Vietnamese and English, light and dark, at 1366x768 and 1920x1080 for the PR. **Step 5: Commit.** `[build] caramos-ota: the Update Center says what to do when an update waits for the person`

### Task 9: The button that turns the update source on (M, stream C, now; merged after 8)

A program that runs with administrator rights, in a pull request of its own, with a security review of its own.

**Files:** Create `usr/share/caramos-ota/source/{caramos-enable-source-helper,caramos-ppa.sources}`, `caramos_ota/ppa_source.py`, `tests/test_ppa_source.py`. Modify `caramos_ota/cli.py` (`main`, before `verify_repo`), `caramos_ota_notifier/ui.py` (the button), the polkit policy, `debian/install`, `debian/rules`, `po/`; test `test_notifier_packaging.py`.

**Interfaces**
- Produces: `ppa_source.enable(root=Path("/")) -> str` (`"enabled"`, `"written"`, `"nothing"`); action `net.vietnamlinuxfamily.caramos-ota.enable-source` (`auth_admin`, active sessions only); on the page of `ppa-disabled` the button `Bật lại nguồn cập nhật CaramOS` / `Turn the CaramOS update source on`.

- [ ] **Step 1: Failing tests:** `test_enable`: `Enabled: no` → `yes`, only in the stanza of the CaramOS PPA, whose address is compared as a whole, up to the next `/`, space or end: the test PPA's address (`caram-os-test`) begins with it (Task 1's `source_state` has the same rule; neither task waits for the other); `#deb` → `deb`; a file renamed `.disabled` or none at all → the shipped file is written; other sources, the test PPA and a second stanza in the same file stay byte for byte; a link at that path is replaced, not followed. `test_a_missing_source_is_recorded` (H9): `--check` without a source file and with an update waiting records `ppa-disabled`, then ends with `EXIT_REPO` as today. `test_the_helper_takes_nothing`: with any argument it ends with an error and changes nothing; it reads no environment variable of the caller.
- [ ] **Step 2: Run, fail. Step 3: Write.** The helper is `#!/usr/bin/python3 -I`, takes no argument, enables the source and starts `caramos-ota-check.service` without waiting. `/usr/share/caramos-ota/source/caramos-ppa.sources` is a copy of `etc/apt/sources.list.d/caramos-ppa.sources` made by `debian/rules`; a test compares them.
- [ ] **Step 4: Run** the unit suite; one picture of the page with the button for the PR. **Step 5: Commit.** `[build] caramos-ota: one button turns the CaramOS update source on again`

### Task 10: A part that waits is not a failure anywhere (S, stream C, after 4a Task 15)

**Files:** Modify `caramos_ota/cli.py` (`main`, `self_update_ota_if_needed`, `run_migration_update`), `caramos_ota/auto_update.py` (`install`), `caramos_ota_notifier/auto_update.py`; tests `test_pending_outcome.py`, `test_auto_update.py`.

**Interfaces** — Produces: environment `CARAMOS_OTA_PARENT=<version>`, set by the engine before `os.execv`; a result (`auto-update.json`) may hold `"waiting": true`.

- [ ] **Step 1: Failing tests:**
  - `test_an_old_engine_hears_no_failure`: with `--skip-self-update` and no `CARAMOS_OTA_PARENT`, `EXIT_PENDING` becomes `EXIT_LOCK` (7) with `--unattended`: every engine since 1.5.0 reads it as "another run is busy" and tries again; without it `EXIT_OK`: an old window has no page for 11 and would say "Could not update". With the variable: 11.
  - `test_finished_steps_leave_the_offer`: after a run that ends with 11, `state["available_update"]` lists only what is left, detected again from the state on disk.
  - `test_a_restart_is_told_though_a_part_waits`: the reboot marker is new after a run that ended with 11 → a result with outcome `done`, `waiting: true`, `restart: true`; without a new marker no result. The notification then says `CaramOS đã cài một phần bản cập nhật. Bạn khởi động lại máy để dùng nhé.` / `Part of the CaramOS update is installed. Restart the computer to use it.`
  - `test_an_earlier_failure_is_settled`: a failed try, then a manual run that ends with 11 → the failure page does not open at the next login.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4: Run** → pass. **Step 5: Commit.** `[build] caramos-ota: an update that waits in part is told as what it is`

### Task 11: The step (L, stream D, after 2, 4, 6, 7)

**Files:** Create `caramos_ota_update/handover_step.py`, `tests/test_handover_step.py`. Modify `caramos_ota_update/pending.py`, `caramos_ota_update/runner.py` (`_run_plan`, `run`), `tests/test_pending_outcome.py`, `packages/caramos-ota/MIGRATIONS.md` (one paragraph).

**Interfaces**
- Consumes: Tasks 1, 2, 4, 6, 7; from 4a Task 15 `unfinished.repair(*, downloaded_only) -> tuple[bool, dict[str, str]]` and `apt.install_packages(packages, *, no_remove, reinstall, downloaded_only, fix_broken, options) -> bool`.
- Produces:
  - `run(context, release: str) -> None`. Raises `MigrationPending`, `MigrationRefused`, `HandoverError`, or returns.
  - `pending.MigrationRefused(Exception)`: this computer cannot do the change, and nothing has been changed. The runner does not record the migration as done and goes on with the ones after it, as after `MigrationPending`; at the end the transaction is marked as failed with the text of the first refusal, and the run ends as failed (also when another step waits). The version stays. The step turns every `HandoverError` of 1 to 5 below into it, unless `begun()`: something has changed then, and a `HandoverError` stops the plan as every error does, and so does Task 6's `LeftoversError`.
  - `MigrationPending.ends_plan = False`: the step sets it to True on each wait that it raises while `begun()`. `_run_plan` then records the wait and runs nothing after it: the packages may own by now what a later migration writes, and without the marker `superseded_here` says no.
  - **The mark for CaramOS Looks.** `run()` calls `look_sources_changed()` only when at least one migration of the plan really ran to its end, also when a later one failed or the time limit came. One that waits, is refused, is superseded or is meant for the other edition did not run. Without this rule everybody with a look would get the whole rebuild (up to 30 seconds) at the login after each try. The step calls it itself, too, once for each handover: see 6.

The order:
1. `seed.runs_on_packages()` → log, return. No apt, no network.
2. `overlay_root()` or `live_session()` → pending. Nothing is written before this.
3. `handover.edition()`; then, when `begun()`, `unfinished.repair(downloaded_only=at_start)`. `at_start` is "`runner.DEADLINE_ENV` is set", with other changes in the same plan too: a start never downloads the handover.
4. When common, `<edition>` and branding are installed ("ii") at one version, and `caramos-desktop-<edition>` is too or `begun_record()` says `without_meta` → on with the reinstalls and marks of 6: a cut can lie between any two of them. Else at a start: `ready_files()`, and when it is None and `begun()`, the packages that `begun_record()` names, as far as apt has them; neither → `not-downloaded`; then `rollout.decide(…)` unless `begun()`; then `simulate` and `refusal` from the cache, and a transaction with a package that is not in `Prepared.files` → `not-downloaded` (an old computer's migrations of the same start changed what is needed). Else `prepare(step, manual=not context.unattended)`: its wait is raised, its error is a `HandoverError`.
5. Unattended, not at a start, and `desktop_sessions()` is not an empty list → `MigrationPending("in-use")`. Then, at a start and after `begun()` too, `handover.boot_read_only()` → `MigrationPending("disk", "/boot read-only")`. These are the last looks before anything changes.
6. `handover.begin(release, asked=…, reinstall=…, without_meta=…)`, unless a record of the same release is there: from here a cut, in a manual run too, is finished before the next login screen (Task 4). Then `install_packages(asked, no_remove=True, downloaded_only=at_start, options=("--no-install-recommends",))`. `asked` is `handover.set_names()`, every package of the set with its version, `caramos-artwork` too (23/12/2026, the review of vm-cin1's findings): asked for the metapackage alone, apt writes an automatic mark for the others, and after a cut or a failed `preinst` any `autoremove` takes them. The record of an older caramos-ota names fewer; what the step reads from a record is only whether the metapackage is left out, the names come from `set_names()`. False → `put_back()` (in the daytime not while `apt_busy()`, Task 4), then `apt_busy()` → `apt-busy`; else `repair` once and look again; still not whole → `HandoverError` that names the packages. **The reinstalls** of H10 (a failure that leaves everything installed is one log line; dpkg is asked again afterwards, because a failed one leaves `caramos-settings-cinnamon` waiting for its trigger and a killed one leaves its package half-installed: `dpkg --configure -a`, then a wait or an error, never the marker), then **the marks**: `apt-mark manual` for `caramos-settings-common`, `caramos-settings-<edition>`, `caramos-branding`, `caramos-ota` and, when it is installed, `caramos-desktop-<edition>`, and then `apt-mark auto caramos-artwork`, the mark that it has on the ISO (2e, Task 9; a failure is one log line, because a manual mark harms nothing). Before the marks dpkg's journal is taken in (`dpkg --configure -a`), when a dpkg that was killed after its last package left one: apt marks nothing that is only in there. The reinstalls and the marks are safe to repeat and are never jumped over: on a computer whose handover an older caramos-ota began, the next `autoremove` could take the packages away without the marks. **The mark for Looks:** once the packages are whole, `look_sources_changed()` when `look-sources-changed` is missing or older than `BEGUN`. The packages have changed what the looks copy, and a wait in 7 to 9 must not leave the copies old until the marker is there; a second try finds the mark newer and leaves it.
7. `leftovers.remove`, `leftovers.after`. A `LOCAL` diversion of a CaramOS path that is left is logged.
8. `desktop_sessions() == []` → `dconf update`, and on success the flag goes; else the flag stays or is written.
9. `accounts_file.write`, `write_done`, `handover_download.forget`, `handover.finished`. A full drive (`ENOSPC`, `EDQUOT`) here or in 8 → `MigrationPending("disk", "<mount> 50")`: nothing is broken, and the next check or start goes on from 4. In a manual run with a session: `/run/reboot-required` and `caramos-desktop` in `/run/reboot-required.pkgs`, so the existing page asks for a restart.

- [ ] **Step 1: Failing tests** (`context` real, every command recorded):
  - `test_the_order`: the list of calls of a whole run is exactly the order above, the marker last.
  - `test_done_and_seeded_do_nothing` (TC-HO-02, 03): no command at all; `test_packages_there_but_no_marker`: no install, no row asked; the reinstalls, the marks and 7 to 9 run.
  - `test_a_cut_before_the_metapackage`: common, cinnamon and branding configured, the meta not, `BEGUN` there: one run installs it. The same with `without_meta` in the record: the meta is not asked for. In both `apt-mark manual` ran with the packages that are there, and `apt-mark auto` with `caramos-artwork`.
  - `test_each_wait`: a table of all codes of 4.5, each from its cause; before a wait nothing has been written outside `handover.json` and the row's own state.
  - `test_nothing_installs_under_an_open_desktop`: with a session unattended → `in-use`; logind silent → `in-use`; manual → installs, `dconf update` is not run, the flag is there, a restart is asked for.
  - `test_a_start_downloads_nothing`: with `DEADLINE_ENV` set, `prepare`, `apt-get update` and every `apt-get install` without `--no-download` raise when called, also when other migrations ran before the step.
  - `test_begun_is_written_first`: `BEGUN` is on the disk when `apt-get install` starts, in a manual run and at a start, and is gone after the marker; a cut between the two leaves the marker, and the next start removes `BEGUN` without a command of apt.
  - `test_a_refusal_leaves_the_others`: plan = a migration, the step (MATE), a hotfix: both others are in the ledger, the step is not, the run ended as failed and the version stayed. The same error after 6 has begun, and an error of 1 to 5 in a later run while `begun()`: the hotfix has not run, and nothing says that nothing was changed.
  - `test_a_wait_after_the_beginning_ends_the_plan`: `disk` at the marker, and `apt-busy` in 6: the migration after the step has not run and is not in the ledger, and the run ends as one that waits. The same wait before `begin()`: it has run.
  - `test_the_look_mark_needs_a_change` (in `test_pending_outcome.py`): a plan with one migration that waits, with one that is refused, with one superseded, with one for the other edition → `look-sources-changed` is untouched; one that ran and one that waits, one that ran and one that failed → touched.
  - `test_a_read_only_boot_changes_nothing`: at a start and in a manual run → `disk` with `/boot read-only`, no `BEGUN`, no `apt-get install`, nothing recorded as failed; while `begun()` the same, and `BEGUN` stays.
  - `test_an_install_that_fails`: repaired → goes on; not repaired → `HandoverError`, no leftovers removed, no marker, and no file of the input method is missing under its own name.
  - `test_a_full_boot_partition_is_not_a_failure`: `update-initramfs` fails → the marker is written.
  - `test_a_disk_that_fills_at_the_marker`: `ENOSPC` in `accounts_file.write` → `disk`, no marker, nothing recorded as failed, and `look-sources-changed` is newer than before; a second try that ends the same way leaves it alone. Then, with room, through `auto_update.run()` and, in a second case, `auto_update.boot_run()`: it ends well by itself. The same two ways after a `HandoverError` in 8.
  - `test_nothing_written_in_homes`: with a home on a read-only fake mount the run is the same (TC-RUN-13).
  - `test_dry_run_changes_nothing`.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4: Run** the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: the handover from migrations to packages`

### Task 12: The whole way, with a fake server and fake commands (M, stream D, after 5, 10, 11)

**Files:** Create `packages/caramos-ota/tests/test_handover_chain.py`.

**Interfaces** — Consumes: `engine_world.World` (from 4a Task 12: `check()`, `publish()`, `days(n)`), `fake_landing.FakeLanding`. Produces: `World.start(network=True, battery=100)`: one run of `boot_run()`.

The step is a migration folder that the tests write into a temporary registry; the real registry stays without it.

- [ ] **Step 1: The scenarios:** `test_a_whole_handover` (check, start, done, the report of the next day has the new version and no `wait`: TC-HO-01); `test_outside_the_five_percent` (TC-HO-04; 14 checks, 14 starts: no screen, no notice, and `look-sources-changed` as before); `test_a_hotfix_in_between` (TC-HO-30: buckets 50 and 3); `test_a_stop_reaches_a_prepared_computer` (0% between check and start); `test_a_stop_after_the_install_has_begun` (H13); `test_the_fixed_release_after_a_stop` (TC-HO-14, all three expectations); `test_no_answer_for_fourteen_days` (TC-HO-05; a second release in between does not count for the handover's own release); `test_the_gate_is_broken` (TC-ROL-11: the step waits, caramos-ota updates); `test_superseded_after_it_in_the_plan` (TC-HO-19, and the baseline of H3); `test_a_year_away` (from the plan of 1.0.12: old migrations, then the step, at most three starts); `test_not_published_then_published` (TC-HO-06); `test_a_volunteer` (TC-HO-12: the new caramos-ota by hand, then the manual update at 5%; at 0% it still waits); `test_a_computer_that_cannot` (H16: MATE, three releases with a hotfix each: every hotfix is in, one failure page for each release); `test_the_look_mark_is_set` (after the step `look-sources-changed` is newer than before, so CaramOS Looks makes its copies again).
- [ ] **Step 2: Run** the unit suite. A fault is fixed in the task that owns the code, with a unit test there, in this PR. **Step 3: Commit.** `[build] caramos-ota: the handover from the check to the marker, against a fake server`

### Task 13: The step against the real apt and dpkg (L, stream D, after 5 and 11; not after 12)

**Files:** Create `packages/caramos-desktop/tests/test_handover_apt.py`, `.github/workflows/handover.yml` (`timeout-minutes: 60`; paths: the modules of this plan, `caramos_ota/unfinished.py`, `caramos_ota/apt.py`, `caramos_ota/own_apps.py`, `caramos_ota_update/apt.py`, `caramos_ota_update/runner.py`, `data/leftovers/**`, `lib/**`, `tools/maintscripts.py`, `apt_root.py`: a change of any of them can break the repair).

**Interfaces** — Consumes: `apt_root.AptRoot`, `Packages`, `Repo` (from 4a Task 15), the files of a 1.5.4 computer from `tools/build/adoption/iso-seeds.tar.xz` (`seed_pack.load`). The step's folder is written into a temporary registry, as in Task 12.

- [ ] **Step 1: Failing tests,** with CaramOS's real packages, small stand-ins for Mint's, and a repository on 127.0.0.1, because `--no-download` does not work with `file:`:
  - `test_a_1_5_4_computer` (both editions; every file of `/etc` is there afterwards, no `adopt: kept user file`: TC-HO-21, TC-HO-25); `test_an_edited_file` (TC-HO-16).
  - `test_a_cut_at_every_place_ends_in_one_start_without_network`: dpkg killed before the unpack, in each package's unpack, `caramos-artwork`'s included, in each `postinst`, between the last of the three packages and the metapackage, and the step killed between 6's install and its marks, in 7, and between `accounts.json` and the marker; at a start and in a manual run with automatic updates off. The repository then stops: one start ends in the same tree as a run without a cut, `dpkg --audit` is empty, and `apt-mark showauto` names none of the packages of 6 (TC-HO-13).
  - `test_a_cut_and_a_bad_morning` (TC-HO-32): the cut in `caramos-artwork`'s unpack with `caramos-settings-common` unpacked, then a start under each of: battery at 30%, battery at 5%, no room, another migration in the plan and no network, a failure recorded before, three starts used up, apt's files deleted. After each start the five files of Task 4 are there under their own names; when the obstacle has gone, the next check or start ends in the tree of a run without a cut, without a `.dpkg-dist`.
  - `test_a_hold` (H1: `xfce4-whiskermenu-plugin` as a stand-in that is gone and held; `fcitx5` held at an older version); `test_removed_apps` (H4, a stand-in for `bulky` and one for the calendar).
  - `test_three_states_of_the_panel`: no diversion, all four of the migration, and the 1.6.0 ISO's (Whisker, the tray and `goa.monitor`, not Docklike) → the same files and the same `dpkg-divert --list` at the end.
  - `test_two_desktops` (TC-HO-26); `test_a_folder_that_was_there` (`/etc/xdg/xdg-cinnamon/autostart`, TC-HO-29); `test_the_lotus_source` (TC-HO-28: one source, owned).
- [ ] **Step 2: Run.** `python3 -B -m unittest discover -s packages/caramos-desktop/tests -p 'test_handover_apt.py' -v` and the unit suite. A fault is fixed in the task that owns the code, with a unit test there, in this PR. `make test` in `desktop-scripts` runs one case, `test_a_1_5_4_computer` for Cinnamon; the others need `CARAMOS_SWEEPS=all`, as the sweeps of `test_patches.py` do, and the new workflow sets it and fails when one was skipped.
- [ ] **Step 3: Commit.** `[build] the handover against the real apt and dpkg, and a cut at every place`

### Task 14: The migration, with its number (S, stream F; after 1.7.0 is released and Tasks 12 and 13 are merged)

**Files:** Create `caramos_ota_update/migrations/<YYYYMMDDHHMMSS>_hand_over_to_packages/{manifest.json,migration.py}`. Modify `packages/caramos-ota/MIGRATIONS.md` (the example of `null`, H5), `packages/caramos-ota/README.md`, `README_EN.md`, `tests/test_handover.py`.

**Interfaces** — Produces: `HANDOVER_RELEASE = "1.7.0.2"` (24/12/2026; 1.7.0.1 is the first patch), a plain string at the top of `migration.py`, read by Task 1's `release_of_step` and by the upload command of the release tooling (TC-ROL-18). The id is newer than every other migration.

`migration.py` has `DESCRIPTION`, `HANDOVER_RELEASE` and `run(context)`, which calls `handover_step.run(context, HANDOVER_RELEASE)`. Manifest: `"unattended"` absent (it waits for nobody to be logged in), `"superseded_by_package": "caramos-settings-common"` (H5), `"size": "Khoảng 10 MB"`, `"size_en": "About 10 MB"` (put the measured size), `"title": "CaramOS chuyển sang dạng gói"`, `"summary": "Giao diện và các cài đặt CaramOS giữ như bạn đang dùng. Từ nay các bản cập nhật sẽ gọn hơn."`, `"title_en": "CaramOS moves to packages"`, `"summary_en": "Your desktop and settings stay as they are. Future updates will be smaller."`.

- [ ] **Step 1: Failing tests:** `test_the_number`: `HANDOVER_RELEASE` has four parts and is not above `PRODUCT_VERSION`; it replaces `test_no_handover_before_its_release`. `test_it_is_never_offered_on_packages` (seeded, and handed over: `applies_here` is False). `test_a_release_with_the_step_is_connected`: with a step in the registry and `rollout.URL` empty the build fails.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4:** `make -C packages/caramos-ota validate`, the unit suite, `.github/scripts/launchpad-like-build.sh caramos-ota` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-ota: 1.x computers move to the packages`. **Merged only with the owner's OK**: from the merge on, the next release of `main` hands computers over.

A handover that was stopped at 0%: the fix changes the code **and** sets `HANDOVER_RELEASE` to its own number, in one PR. A hotfix for something else never touches the constant.

### Task 15: First run on two VMs (M, needs VMs and one round of test uploads; after 14)

**Files:** Create `docs/caramos-1.7-packages/qa-runs/phase-4b.md`; scripts in `/home/dungleviet/caramos-dev/qa-4b/` (not committed).

An early look, so that the matrix does not start with a surprise. One VM at a time.

- [ ] **Step 1:** The controller uploads a round to the test PPA, in the order of the release: caramos-artwork, caramos-desktop, both Published, then caramos-ota (the number `1.7.0.<n>~test<N>`). `fake_landing.py` runs in the VM as in 4a Task 13 and has **two rows**: `1.7.0.<n>~test<N>` for the self-update and `1.7.0.<n>` for the step.
- [ ] **Step 2:** `qa-4b/new-vm.sh <name> <iso>` makes `caram4b-c154` and `caram4b-x154` (4 GB, 2 cores, BIOS) from the 1.5.4 ISOs, updated to the newest 1.x; snapshot `qa-base`; `qa-golden capture before`.
- [ ] **Step 3: Run on each:** TC-HO-24, 01, 02 (both parts), 25, 27, 13 (`virsh destroy` at five moments), 32, TC-DEF-04. Measure and write down: the time from the kernel to the login screen of the handover's start and of the one after it, on the SSD and with the disk limited to 120 IOPS (`virsh blkdeviotune`); the size of the download. Task 5's text and Task 14's size are corrected if they are wrong.
- [ ] **Step 4:** `qa-golden diff before after` for both: every line is explained by 2c's or 2d's list, or is a fault. The lists are joined as in 2e's Task 11 for the edition, with `golden-in-use-2c.txt` and `golden-in-use-2d.txt` and 2e's list for caramos-ota's slides (vm-cin1, 23/12/2026). A rule looks at the key and not at its values, so the fifteen `dconf:` rules under "9." in `golden-allow-2d.txt` would also hide the loss of a value that a person had set. Read through the allowed lines of these keys, and wherever the value "before" is not the one of the old keyfile, read the account's value with `dconf read` afterwards: it has to be the same. **Step 5: Record and commit.** `[docs] 1.7 phase 4b: the first handovers on two VMs`

### Task 16: The matrix (L, stream F, after 15)

**Files:** Modify `qa-runs/phase-4b.md`; `tools/qa/golden-allow-4b.txt` (new; one rule per intended difference, with its source).

Every case of the gate row "GĐ4b trước 5%" of qa.md section 6. **One VM of 4 GB runs at a time**, so the runs are ordered by base image; a snapshot, not a new install, separates two cases. Images are deleted when their row is recorded; the qcow2 files share their base.

| Order | VM | Cases, in this order |
|---|---|---|
| 1 | QA-C-154, and its `qa-iso` image, never updated | HO-20 before it is customised; then customised: HO-15, 16, 09 (its second part), 10, 07a, 07b with `/boot` apart (almost full, and read-only), 08, 22, 18, 28, 23, 12; DEF-03, 04; ID-05; RUN-02..05; APP-02..05; MINT-01..06; REG; OTA-03 from `qa-iso` |
| 2 | QA-C-154, copies | HO-04, 05, 30, 14, 19, 06, 11; ROL-07, 11; REP-01 (one report per code) |
| 3 | QA-C-154, more accounts | QA-MULTI: RUN-07, 13; QA-ECRYPT: RUN-06; RUN-14; QA-LAB30: LAB-03 |
| 4 | QA-BOTH, and the MATE copy | HO-26; RUN-08; both desktops logged in to before and after |
| 5 | QA-X-154, and its `qa-iso` image | HO-20 before it is customised; then customised: HO-01, 09 (QA-HOLD), 15, 16, 26 (its Xfce computer with `EDITION="Cinnamon"`), 28, 25, 32; OTA-03 from `qa-iso`; RUN-02..04; APP-02, 03; REG |
| 6 | QA-C-160, QA-X-160, installed from the released 1.6.0 ISOs | HO-01, 20, 21, 31; OTA-03; HO-29 on C; RUN-04 with a Looks pick |
| 7 | QA-C-152, QA-X-152 | HO-20, 21; HO-29 on C; OTA-03 from `qa-iso` (never updated: 19 real computers are like that) |
| 8 | QA-C-1012, QA-C-133, QA-C-140 | OTA-01, 02; HO-17 (60 days, and once a year with a newer release on the test PPA), 21. 1.3.3 and older took Tela and the font from their upstream's newest state: many files differ, `artwork.tar.xz` or `artwork.txt` must say so |
| 9 | QA-C-DUAL (UEFI, Secure Boot) | HO-01; BOOT-01..03, 05 |
| 10 | QA-X-2G | HO-01; PERF-02 before and after |
| 11 | teacher and student, 2 GB each | LAB-01, 02 |
| 12 | an ISO built from packages | HO-03; HO-20's other side; OTA-04, 06, 07 after a handover |

- [ ] **Step 1:** Write `qa-4b/run-row.sh <row>` (starts one VM, runs copied scripts, captures, shuts down). It refuses to start while another VM of this plan runs.
- [ ] **Step 2:** Old ISOs from SourceForge, each checked against the sha256 that 2b Task 9 pinned. Rows 1 to 7 before 8 to 12: they are 97% of the computers in use.
- [ ] **Step 3:** Known differences, not faults: the Start menu's settings are rebuilt once on images up to 1.3.3; Nemo's side pane changes on images up to 1.3.11 for accounts that never touched it; tray icons of 18 px, window counts and the magnifier of 2d's list.
- [ ] **Step 4:** After a fix the row that found the fault runs again from its snapshot, and rows 1 and 5 whole. **Step 5:** Record: case, VM, result, evidence. A difference a person can see goes to the owner with a picture. `[docs] 1.7 phase 4b: the handover on every supported starting point`

### Task 17: What people read when the computer cannot tell them (S, stream E, now)

**Files:** Create `docs/huong-dan-cap-nhat-1.7.md` (Vietnamese) and `docs/guide-update-1.7.md` (English); `docs/caramos-1.7-packages/notices-4b.md`.

- [ ] **Step 1: The guide,** for the site's help pages (another repository puts it there): the update source is off, with pictures of Software Sources (TC-HO-08b); a locked version, that of `caramos-ota` itself included: such a computer gets nothing new and says nothing; a full drive; a lab with frozen drives (unfreeze, "Cập nhật ngay", restart, freeze; or a new image); going early as a volunteer (`sudo apt install caramos-ota`, then "Cập nhật ngay"); what was kept and where (`/var/lib/caramos/set-aside`, `.dpkg-dist`); a file deleted under `/etc` (the input method's stay away, another one can come back once: delete it again). Each section starts with what the person sees.
- [ ] **Step 2: The server notice** (existing channel, `notices.py`): condition `all`, `max_version` `1.6.99`, level `info`, title `Máy của bạn chưa nhận được CaramOS mới`, body `Có thể nguồn cập nhật của CaramOS đang tắt. Bạn làm theo hướng dẫn, chừng hai phút là xong.`, link label `Xem hướng dẫn`; English `This computer is not getting new CaramOS versions` / `Its CaramOS update source may be turned off. The guide takes about two minutes.` / `Open the guide`. A test parses it with `notices.parse_notice`. **Published only in Task 18, with the owner's OK.**
- [ ] **Step 3:** Answers for the support team, one paragraph for each code of 4.5. **Step 4: Commit.** `[docs] CaramOS 1.7: the guide for computers that need a hand with the update`

### Task 18: 5%, 25%, 100% (stream F, after 16; every step of it needs the owner's OK)

**Files:** Modify `docs/release-process.md` (the handover's section), `qa-runs/phase-4b.md`.

- [ ] **Step 1: Before.** The gate row "GĐ4b trước 5%" is complete. On the live site the six codes are known (TC-REP-07) and a row can be created. The newest builds of `main` are green at the commit to be tagged.
- [ ] **Step 2: Owner's OK to release.** Order (TC-REL-02), each Published before the next: `caramos-artwork` when it changed, `caramos-desktop`, then `caramos-ota`; its upload command makes the 5% row first and stops when it cannot (TC-ROL-18). Between two uploads nothing happens anywhere: no 1.x computer has a `caramos-desktop` package, and computers built from packages take only what their caramos-ota lists.
- [ ] **Step 3: A14, in the first days at 5%.** `caramos-real` (the owner runs it or allows it each time), one Cinnamon and one Xfce volunteer, a 2 to 4 GB computer, one school lab with a teacher and three students (TC-LAB-05). Each: `sudo apt install caramos-ota`, "Cập nhật ngay" or the next start. PERF-03, and a word from each person the day after.
- [ ] **Step 4: Each stage, at least 3 days** (TC-REL-03). Once a day into the record, from `/thong-ke`: computers at `1.7.0.2` or newer, `failed`, and each `wait` code; reports are a day late, and ids change daily, so days are compared, never added. **Go on when:** no S1 or S2 is open; every `failed` is explained; at least 10 computers have done it at 5% and at least one of them has Xfce (the volunteer counts); at 25% at least 40 (a report does not say which version a computer came from: old ones are proved by row 8 of the matrix); `held`, `ppa-disabled` and `disk` together are under 5% of the reports; the volunteers are fine. 5% is about 13 computers a day, so ten may never come: **after 7 days without a failure** and with fewer, the record with its numbers goes to the owner, who decides whether 25% starts. The owner sets the row to 25, then to 100.
- [ ] **Step 5: Stop** when a computer does not start, cannot log in, loses a setting or cannot type Vietnamese: the row to 0 on `/quan-tri` first, then look. What it does not reach is in "When things go wrong". Then the fix under a new `HANDOVER_RELEASE`, from Task 14's last paragraph, through rows 1 and 5 of the matrix and the row that shows the fault.
- [ ] **Step 6: At 100% for 7 days,** with the owner's OK, the notice of Task 17, with an end date four weeks after the day it goes out (`notices-4b.md`): frozen labs would show it at every start for ever. **Step 7: Commit.** `[docs] release process: how a handover goes out, is watched and is stopped`

### Task 19: The end of the migrations (S, stream F, after 100%)

**Files:** Modify `packages/caramos-ota/MIGRATIONS.md`, `AGENTS.md`, `CONTRIBUTING.md`, `docs/release-process.md`, `tests/test_superseded.py`; `tools/qa/cinnamon_patch_check.py` (the `FUNCTIONS` comparison with the old migrations goes; the check of the patches stays).

- [ ] **Step 1:** `test_no_migration_after_the_handover`: a timestamp migration newer than the handover's needs its id in a short list in the test, with the reason. **Step 2:** The three guides say where a change goes now: the package, and a user step for existing accounts. The chain up to the handover, the adoption tables and the 1.x patch forms stay (Global Constraints).
- [ ] **Step 3:** The numbers of computers per `wait` code 30 days after 100% go to the owner (Q4 point 4). **Step 4: Commit.** `[docs] CaramOS changes ship in packages; no new migrations`

---

## Notes for 4b from the other plans, and where they went

| Note | Here |
|---|---|
| Ask the step before leaving it for a start; the screen at each start (4a) | 3, 5 |
| Repair before the meta after a cut; `--no-download` needs HTTP in tests (4a Task 15) | 4, 11, 13 |
| Two rows on test builds (4a) | 15 |
| Engines up to 1.6 and exit code 11; a restart nobody is told of; finished steps still offered; an old failure page (4a reviews) | 10 |
| Words per reason, weekly instead of at every login (4a Task 9) | 8 |
| Unpack time of `caramos-artwork` (2c Task 2) | 5, 15 |
| A read-only `/boot` stops `caramos-branding` before the unpack; the two boot screens of a 1.5.x computer (2c Task 6) | 1, 8, 11, 16 row 1; "Where a computer comes from" |
| The mark for CaramOS Looks only after a migration that ran (merge of 1.6.0) | 11, 12 |
| Edited icons are overwritten; ISOs before 1.5.4 have other Tela files (2c) | 2, 16 |
| `patch: waiting for` files (2b Task 13, 2d) | 2, 11 |
| The two extra rules and the conditions of the lists (2d Task 12) | 6 |
| Two-desktop computers and the edition (2b Task 4) | 1, 6 |
| `caramos-business` before 0.4.3 | nothing to do: `caramos-settings-common` waits for it with a trigger (PR #365) and does not hold the handover |
| A service somebody switched off: the packages leave it alone (2c Task 10) | nothing to do; 16 row 1 looks |
| A deleted `/etc` file comes back once (2d Task 7). Not the input method's: its login entries, environment and `/etc/skel` files stay deleted, and Lotus's source comes back only where Lotus is installed (2c Task 9) | not changed for the others: dpkg cannot tell "deleted" from "never had"; in the guide of 17 |
| Mint's edited `mint-artwork.gschema.override` and texts | not reinstalled: `zz_caramos` wins and Mint's next update brings them |
| zram is only recommended now | not brought back by `--no-install-recommends`; 16 row 1 compares `zramctl` |
| Files of the English live session on computers installed from the 1.6.0 ISO; contents that only that ISO has (merge of 1.6.0) | 6, 16; the contents by 2b Task 9 |
| A third state of the Xfce panel (2d Task 8) | 13, 16 row 6 |
| `enabled-extensions` and the marks of Looks (merge of 1.6.0) | 7, 16 row 6 |
| The wallpaper lists: when a person removes our packages later, a computer from the 1.5.4 ISO has neither the old list nor the new (2d Task 3) | not changed: the pictures stay, and removing the packages is not a way back to 1.x |
| "Superseded" compares times: a step that failed and now only waits no longer shows its failure (4a) | right for this step: it says why it waits (8) |
| "Superseded" does not look at the version of the package: with a held package the change comes only with the package (4a) | after the handover a hold on our packages is the person's choice; in the guide of 17 |
| A second version of a package must be able to give a patch name back (2b Task 12, I3) | before the first `caramos-desktop` after 1.7.0, so before Task 14; owned by 2b, checked in Task 14's PR |

## Cần anh quyết

Ba mục đầu đã làm theo phương án tôi khuyên, để không ai phải chờ. Anh chọn khác thì sửa theo cột cuối. Hai mục sau phải có câu trả lời của anh thì mới đi tiếp được.

| Việc | Các cách | Đã chọn, vì sao | Nếu anh chọn khác |
|---|---|---|---|
| **1. Người dùng đã gỡ một app có sẵn của Mint.** Gỡ Lịch, VLC hay LibreOffice thì không vướng gì: máy nhận đủ mọi thứ, app không quay lại. Câu hỏi chỉ dành cho vài app mà gỡ ra là gói tổng của Mint cũng đi theo: app đổi tên nhiều file cùng lúc (bản Cinnamon), app sửa thông tin cá nhân (bản Xfce), app sao lưu và app ghi USB (cả hai bản). | **A.** App đó vẫn không quay lại. Người dùng không thấy gì khác. **B.** App đó tự quay lại sau bản cập nhật. | **A.** Gỡ app là lựa chọn của người dùng. Đổi lại, sau này CaramOS thêm một gói hoàn toàn mới thì riêng các máy này không tự nhận. | **B:** bớt vài dòng ở việc 1, và bỏ yêu cầu "app đã gỡ không quay lại" cho các app này. |
| **2. Ba trường hợp cần người dùng giúp** (ổ đầy, nguồn cập nhật bị tắt, gói bị khóa phiên bản) thì nhắc thế nào? | **A.** Một thông báo nhỏ, nhiều nhất mỗi tuần một lần. **B.** Mở Trung tâm cập nhật mỗi lần đăng nhập, như hiện nay. | **A.** Có người cố ý khóa phiên bản, ngày nào cũng mở cửa sổ thì phiền. | **B:** bỏ một phần của việc 8. |
| **3. Khi nào thì nới từ 5% lên 25%, rồi 100%?** | **A.** Đủ 3 ngày **và** đủ số máy đã chuyển xong (10 rồi 40), có ít nhất một máy Xfce. Sau 7 ngày không lỗi mà vẫn chưa đủ máy thì tôi đưa số liệu để anh quyết. **B.** Chỉ cần đủ 3 ngày. | **A.** Theo số đếm ngày 19/12, cả nước có 267 máy mỗi ngày. 5% là khoảng 13 máy, Xfce chừng một máy, nên 3 ngày có khi chưa nói lên điều gì. | **B:** sửa một dòng ở việc 18. |
| **4. Máy tình nguyện.** Cần một máy Cinnamon, một máy Xfce, một máy yếu 2–4 GB và một phòng máy, cộng máy của anh. | Anh hoặc đội hỗ trợ mời. | Chưa mời ai. Bài hướng dẫn cho người tình nguyện nằm ở việc 17. | Không có máy Xfce tình nguyện thì nấc 5% gần như chưa thử Xfce. |
| **5. Phát hành.** Đưa bước chuyển vào nhánh chính, tải lên PPA, mở 5%, 25%, 100%, và đăng thông báo cho máy tắt nguồn cập nhật. | Từng lần một, tôi hỏi anh. | Chưa làm việc nào. | — |

Hai chỗ tôi tự chọn vì chỉ có một cách hợp lý, ghi lại để anh biết. Bấm dừng khẩn lúc máy đang cài dở thì máy đó vẫn cài cho xong, vì nửa cũ nửa mới còn khó sửa hơn. Phân vùng khởi động quá đầy thì máy tự xóa bớt nhân hệ thống cũ; vẫn không đủ thì mời người dùng bấm "Nhờ hỗ trợ", không bảo họ tự xóa. Phân vùng đó bị khóa ghi thì cũng mời như vậy, và máy chưa thay đổi gì.

## Coverage

| Spec | Tasks |
|---|---|
| Design 4.5: download first; the start without network | 2, 3, 5 |
| — files back and the repair at every start | 4, 13 |
| — step 1 (done, seeded) | 11, 14 |
| — step 2 (row, disk, edition) | 1, 5 |
| — step 3 (install, adoption, reinstall, manual marks) | 1, 2, 11, 13 |
| — step 4 (leftovers, schemas, dconf) | 6, 11 |
| — step 5 (accounts, marker), 4.3 | 7, 11 |
| — pending and its codes; an error that changed nothing; manual run; superseded | 1, 3, 8, 10, 11, 12 |
| — order of release; 4.9, 4.10 | 15, 18 |
| — after the handover | 19 |
| Section 8, Q4, points 1 to 4 | 2; 8, 9, 17; 11 and 16 (HO-22); 18, 19 |
| A1, HO-17, OTA-01, 02 | 12, 16 |
| A2, HO-15, 16, 31, RUN-02..08, 13, 14 | 1, 7, 11, 16 |
| A3, MINT-01..06, ID-05 | 16 |
| A7, HO-27, PERF-02, 03 | 5, 15, 16, 18 |
| A8, LAB-01..03, 05 | 16, 18 |
| A11, HO-14, HO-13, HO-02, HO-32 | 4, 11 to 13, 15, 16 |
| A12, HO-04, 05, 30, ROL-07, 11 | 1, 12, 16 |
| A13, REP-01 | 3, 16, 18 |
| A14, REL-02, 03 | 18 |
| HO-01, 24, 25 | 5, 6, 13, 15 |
| HO-03, 19, 26, 29 | 11 to 14, 16 |
| HO-06..11 | 1, 2, 8, 9, 12, 13, 16 |
| HO-08b | 17, 18 |
| HO-12, DEF-04 | 11, 12, 15, 16 |
| HO-18, 20..23, 28, OTA-03, 04, 06, 07, DEF-03, BOOT-01..03, 05, APP-02..05, REG | 16 |

**Needs a VM:** 15, 16. **Needs a release or test uploads:** 14 (1.7.0 is out), 15 and 16 (test PPA), 18. **Needs 2b Task 9:** 60-live-session of 6, 14, 16 rows 5 to 7 and 10, and every Xfce computer in 18. **Needs the owner:** the merge of 14, all of 18, step 3 of 19.
