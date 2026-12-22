# CaramOS 1.7 packages, phase 4b: the handover of the 1.x computers: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Tóm tắt cho anh.** Đây là bước đưa các máy CaramOS đang dùng sang cách làm mới, ở bản 1.7.0.n, sau khi 1.7.0 đã ra. Trước đây mỗi thay đổi là một đoạn lệnh sửa thẳng vào máy. Từ bước này, mọi thứ của CaramOS nằm trong các gói cài đặt như phần mềm khác.

- Máy tải sẵn các gói trong lúc bạn làm việc, rồi cài ở lần bật máy sau, trước màn đăng nhập. Lúc cài không cần mạng. Máy ổ cứng thường có thể mất khoảng 10 phút, và chỉ một lần.
- Hình nền, giao diện, phím tắt, file cấu hình mà người dùng đã tự sửa thì giữ nguyên. App đã gỡ không bị cài lại.
- Mất điện giữa chừng thì lần bật máy sau làm tiếp. Hết chỗ trống, mất mạng, chưa tới lượt thì máy đợi và vẫn dùng bình thường.
- Chỉ ba trường hợp cần người dùng giúp: ổ đầy, nguồn cập nhật CaramOS bị tắt, có gói bị khóa phiên bản. Trung tâm cập nhật nói rõ phải làm gì.
- Phát cho 5% số máy trước, rồi 25%, rồi 100%, mỗi nấc ít nhất 3 ngày, dừng được giữa chừng. Hiện 5% chỉ là khoảng 13 máy, trong đó chừng một máy Xfce, nên các máy tình nguyện rất quan trọng.

Kế hoạch có 16 việc. Năm việc làm được ngay. Việc đưa bước này vào bản phát hành phải đợi 1.7.0 ra trước, và không việc nào tới máy người dùng khi anh chưa đồng ý. Những chỗ tôi đã chọn sẵn nằm ở mục "Cần anh quyết" cuối bài.

**Goal:** A CaramOS 1.x computer, from 1.0.12 on, moves to the `caramos-desktop` packages by itself, once, before a login screen, without losing a choice its person made, and is never without a desktop, without Vietnamese typing or without a way to get the next fix.

**Architecture:** One timestamp migration carries the step; its code lives in library modules that are tested without it. In the daytime the automatic update asks `caramos_ota.handover.prepare()` whether the step can go (rollout, source, versions, holds, room) and downloads. Only a prepared step is left for a start. At that start a new path without network installs from apt's cache. `caramos_ota_update.handover_step.run()` then installs, removes the old files by a reviewed list, records the accounts, and writes the done marker last. Every wait is a `MigrationPending` with a code that 1.7.0 already knows.

**Tech Stack:** Python 3.12 stdlib, apt/dpkg command lines, GTK 3 (the Update Center), systemd, polkit; tests with `unittest`, the fake landing and the apt root of phase 4a; libvirt VMs.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.3, 4.5, 4.1.3, 4.9, 4.10, section 5 (M2, M3, A1, A2, A3, A7, A8, A11 to A14), section 6 phase 4b, section 8 (Q4); `docs/caramos-1.7-packages/qa.md` TC-HO-01..30, TC-DEF-03/04, TC-ID-05, TC-RUN-02..08/13/14, the handover parts of ROL, REP, OTA, MINT, LAB, APP, BOOT, PERF, REG and REL, the gate rows of section 6; `plan-phase-4a-engine.md` "Later plans"; "What each task gives the handover" in `plan-phase-2c.md` and `plan-phase-2d.md`.

## Global Constraints

Copied from the spec or from the program's rules; binding for every task.

- **Nothing reaches a user's computer before the owner says so.** No release, tag, upload to the main PPA, rollout row or public notice without a step that says "owner's OK". Test uploads go to `ppa:vietnamlinuxfamily/caram-os-test` only.
- **The migration does not exist before 1.7.0 is released** (Task 11). 1.7.0 reaches every computer at once, so a step merged earlier would hand everybody over. Task 1's `test_no_handover_before_its_release` holds this.
- **Never in a home folder** (4.5): "It writes nothing in any home folder." The step may read `~/.config/autostart` of an account, without following a link, and nothing else there.
- **Never `dconf update` with a session open** (4.3, 4.5): Cinnamon 6.6 dies of it. With a session, or when logind cannot tell, the flag `/var/lib/caramos-ota/dconf-update-pending` stays for the next start.
- **Its own row** (4.5): the step asks for `HANDOVER_RELEASE`, never for the release that carries it. A stopped handover is fixed under a new `HANDOVER_RELEASE`.
- **Done is written last** (4.5): `/var/lib/caramos/handover-done`. "Whether `caramos-settings-common` is installed is not the test."
- **Pending** (4.5, 4a Task 8): a wait raises `MigrationPending(reason, detail)` with a code of `auto_update.REASONS`. No new code: the server learned them in 4a. `detail` never leaves the computer.
- **`failed` is for real errors.** It stops the plan and is not tried again by itself for the same update.
- **apt** always with `--no-install-recommends`, `--no-remove`, `APT_NONINTERACTIVE_OPTIONS` (`--force-confdef --force-confold`) and exact versions. "Adoption never depends on answering a prompt."
- **Deleting** (4.5, S3): a path goes only when it is in `leftovers.txt`, its content (a link: its target text) is in `known-checksums.tsv`, and no package owns it. The checksum table alone never allows it.
- **The engine starts without its new modules** (4a): nothing `caramos_ota/cli.py` loads at start imports `handover` at module level. A broken one must not stop the self-update that brings its fix.
- **caramos-ota never depends on `caramos-desktop`, and its `Depends` stay as they are** (4.1.2, 4a Task 15).
- **As long as 1.x computers may come back,** every later `caramos-desktop` keeps `known-checksums.tsv`, `old-defaults.json`, `leftovers.txt` and the 1.x patch forms, and caramos-ota keeps the whole chain of migrations. A computer that was off for a year hands over with the newest version of everything.
- **Words people see:** Vietnamese written first; the English is written for English readers, neither translated from the other. After a change refresh `po/caramos-ota/caramos-ota.pot` (`po/README.md`). A line of `BOOT_TEXTS` has no letter with the hook above (ả, ể, ở…): Plymouth's font lacks it.
- **Tests never reach a real server:** `CARAMOS_OTA_ROLLOUT_URL` and `CARAMOS_OTA_STATS_URL` point to `fake_landing.py`, `STATS=yes` only while the second is set.
- **CI time:** the job `desktop-scripts` has 20 minutes and is at about 15. Tests with the real apt go into the path-filtered workflow of Task 10.
- **Downloads** are checked against a pinned hash. Files of others only with a licence that allows passing them on.
- **Unit suite:** `cd packages/caramos-ota && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests` (one file: `-p 'test_x.py'`). Never `make -C packages/caramos-ota test`: it starts a VM. New unit tests run without network, without `python3-gi`, with `HOME=/sbuild-nonexistent LC_ALL=C.UTF-8`.
- **Branches:** one branch from the newest `caramos-1.7-packages` (after 1.7.0: `main`) and one PR for each task, never stacked, merged only when every check is green. `debian/changelog` is written at the release only.
- **Commits:** prefix as given, ending with exactly `Co-Authored-By: Claude Code <noreply@anthropic.com>`. No session links, no model names.
- **VMs:** only `caram2a`, `caramxfce2a` and VMs this plan creates (`caram4b-*`), under their lock, **one at a time with 4 GB** (the teacher and the student of TC-LAB-01 have 2 GB each). Records hold no machine id, address, key or saved network.
- **Owner questions:** take the clearly better option, go on, add it to "Cần anh quyết".

## Review Focus

1. **Someone removed Thunderbird or the calendar months ago.** Mint's metapackage went with it. The handover must not bring either back (Task 1 `test_what_a_person_removed_stays_removed`).
2. **The power goes while icons are being unpacked, and the network is still down in the morning.** The computer finishes from the files it has, before the login screen (Task 10 `test_a_cut_at_every_place_ends_in_one_start_without_network`).
3. **A computer outside the 5% whose hotfix has arrived.** No "Đang cập nhật" at each start, no window at each login, and the hotfix still installs (Task 3 `test_a_step_that_waits_does_not_hold_the_others`).
4. **A teacher works on the computer at the moment the step wants to begin.** Nothing is installed under an open desktop by itself (Task 9 `test_nothing_installs_under_an_open_desktop`).
5. **A two-desktop computer.** The desktop whose package is not installed keeps every file it lives on (Task 5 `test_the_other_desktop_keeps_its_files`).
6. **An old window of the Update Center, open since before the self-update, runs the new engine.** "Part of it waits" must not read as "Could not update" (Task 8 `test_an_old_engine_hears_no_failure`).

## What this plan fixes in the design

Checked against the code of 23/12/2026 and, where marked "tried", with the real apt of noble (2.8) in a private root. The fixes go into `design.md`, `design.vi.md` and `qa.md` in a commit of their own, marked 23/12/2026.

| # | Before | Now | Why | To go back |
|---|---|---|---|---|
| H1 (4.5; TC-HO-09, QA-HOLD) | a held `fcitx5` makes the handover wait | only a held package that the transaction has to change does; QA-HOLD holds `caramos-business` 0.4.2 | Tried: the metas ask for `fcitx5` without a version, so a held one, even an older one, is not touched and the handover may go. `caramos-business` below 0.4.3 has to change (`Breaks`, 2c Task 14), and apt then only says "you have held broken packages", without a name: Task 1 finds it | — |
| H2 (4.5; S3) | `leftovers.txt` is the lists joined | the joined file also carries the condition of each block, as a line `# when: <word>` | `maintscripts.py` drops every comment, and with them "only when Cinnamon is not installed". Read without them, the lists take a second desktop's files away | Task 5 |
| H3 (4.3; S7) | the baseline is the newest step at the handover | the baseline is the last step before the first one whose migration did not run here | A migration that comes after the handover in the same plan is skipped as "superseded". Its step must then run in every account; with the newest number as baseline it never would | `baseline()` |
| H4 (4.5 step 3) | `caramos-desktop-<edition>` is always installed | when the metapackage alone would bring in packages that are not on the computer, the four real packages go in without it | Tried: apt brings a removed app back together with `mint-meta-<edition>`, which it needs. A2 and TC-HO-15 forbid that | `choose_set()`; the row in "Cần anh quyết" |
| H5 (4.5; MIGRATIONS.md) | the handover is the example of a migration with `"superseded_by_package": null` | its manifest names `caramos-settings-common` | On a computer built from packages or handed over it is then neither run nor listed (`desktop.applies_here`), so the Update Center never offers it there. The step checks again by itself | one manifest field |
| H6 (4.5) | "the step at start-up installs from the cache only" through the existing path | a start with only the handover left takes a path of its own, without network | `boot_run()` waits up to 30 s for a network and gives up without one, and `--upgrade` refreshes apt and updates caramos-ota first. TC-HO-24 and 27 cannot pass on it | Task 4 |
| H7 (4.5 step 2; 4.1) | the edition is the `EDITION` line | another edition named there is refused; else a single installed `mint-info-cinnamon` or `-xfce` decides; else the line | caramos-ota's identity writer names Cinnamon first, so an Xfce computer with Cinnamon added says `EDITION="Cinnamon"` | `edition()` |
| H8 (4.5) | silent: when the stop reaches a prepared computer | at the start the step waits at most 10 s for a network and asks its row again; without an answer the last one counts | 5% to 0% between the daily check and the next start is the very case the stop is for | 10 lines in Task 4 |
| H9 (4.5) | `ppa-disabled` comes from the step | also when the source file is gone: `--check` ends in `verify_repo()` before any step could say so, and then records it | A source switched off is still found by `verify_repo()` (it looks for the text only); a deleted one is not | Task 7 |
| H10 (4.5 step 3) | packages of files in an unknown patched form are reinstalled "when offered or downloaded" | which ones is found in the daytime, from the table inside the downloaded .deb, and they are downloaded with the rest | At the start there is no network | Task 2 |
| H11 (4.5) | silent | files of the icon, pointer, font and theme folders that differ from `caramos-artwork`'s are packed into `/var/lib/caramos/set-aside/artwork.tar.xz` in the daytime | dpkg overwrites files outside `/etc` without a word; somebody may have edited an icon there | Task 2 |
| H12 (8, Q4) | "clean the apt cache and old kernels as Update Center's cleanup already does" | `apt-get clean`, then only the kernels `autoremove` names | The existing cleanup is a whole `autoremove`. To make room for our packages, only what nobody can miss | `make_room()` |
| H13 (4.5) | silent | a computer where the installation has begun finishes it, whatever the row says | A stop at 0% must not leave a computer between two worlds | `begun()` |
| H14 (4.5) | silent: automatic updates switched off | a handover that has begun is finished at the next start whatever the switch says, and a cut in a manual run too; a step that waits for its turn opens no window there | `_waiting_update()` drops the start-up flag when the switch is off, and `login_choice()` opens the Update Center at every login then: at 5% it would invite exactly the computers that are to wait | Tasks 3, 4, 7, 9 |

## When things go wrong

What each step does, and what the person sees. "Next check" is the daily check, 10 to 20 minutes after a start and then daily.

| Event | In the daytime (prepare, download) | At the start (install) | Between install and done marker | The person sees |
|---|---|---|---|---|
| **Power cut** | apt's partial file is taken up by the next check | next start: `repair_unfinished(downloaded_only=True)`, then the step from the top; no network needed | next start or check repeats install (nothing to do), leftovers, accounts, marker; each is safe to repeat | the update screen once more; after three starts without an end the Update Center offers it |
| **No network** | the check fails and runs again an hour later; nothing changes | not needed; the row is asked for up to 10 s, else the last answer counts | not needed | nothing |
| **Files gone from apt's cache** | downloaded again | `not-downloaded` before any screen; the start-up flag goes | the packages are in; nothing is needed | nothing |
| **Full disk** | cleans apt's cache and old kernels, tries again; else `disk` with the missing MB | checked again before apt: `disk` | a file that cannot be written fails the step; the next check repeats | the Update Center names the drive and the MB; a notification at most once a week |
| **`/boot` under 32 MiB free** | `disk` | `disk` | initrd rebuild fails: logged, the old initrd stays, the step goes on | as above; after it, nothing |
| **Held package that must change** | `held` with its name; a hold on anything else is respected and does not matter | same | does not matter | the name and the one command |
| **Broken dpkg** | the check repairs CaramOS's own set first (4a Task 15). A foreign broken package that makes apt refuse: `failed`, once per release | repaired from the cache, or `failed` | same | the failure page with its log and "Nhờ hỗ trợ" |
| **apt busy** | `apt-busy`, again in 15 minutes, at most 4 times | waits 60 s, then the next start | — | nothing |
| **Automatic updates switched off** | asks, downloads nothing; the Update Center offers the step when it is its turn | only what a manual run left unfinished | finished at the next start (H14) | the offer at login, as for every update; nothing while it waits for its turn |
| **Open session** | downloads; installs at the next start | cannot happen: before `systemd-user-sessions` | `dconf update` waits for the next start | a manual "Cập nhật ngay" installs at once and asks for a restart |
| **Second desktop** | the edition of H7 | one settings package; the other desktop's files stay, both keep working | the conditions of `# when:` | nothing |
| **Locked lab (overlayroot), live USB** | `overlayroot`/`live`: nothing is downloaded or written | same | — | nothing. In the hour the administrator unfreezes it: "Cập nhật ngay", then freeze again (Task 14's guide) |
| **Administrator's own edits** | — | under `/etc` the edited file stays and the new one lies next to it (`.dpkg-dist`; dconf keyfiles in `set-aside`); a unit they switched off stays off; a login entry they deleted from `/etc/xdg` comes back once | an edited leftover stays and is logged | nothing; the log says `adopt: kept user file <path>` |
| **Off for a year** | the newest caramos-ota first, then today's row and packages. Old migrations and the handover may take two or three starts | migrations first; the step after them only when its files fit, else `not-downloaded` and the next check | — | the update screen at two or three starts |
| **Rollout says wait, 0%, no answer** | `rollout` / `rollout-unreachable`; the other changes install without it | a 0% heard in the 10 s stops it | finished all the same (H13) | nothing |
| **Not published yet, or the PPA already has a newer release than this caramos-ota** | `not-published`; the self-update brings the newer one in its turn | the files are there | — | nothing |
| **MATE, LMDE, another base** | `failed` before apt, one line in the log | — | — | the failure page |

What stays a limit, for `release-process.md` (Task 15): a stop does not undo a finished handover (a fix does); a failed step also holds the changes that come after it in the plan, until the next release; the packages installed by hand with apt go around the row.

## File map

| File | Responsibility | Task |
|---|---|---|
| `packages/caramos-ota/…/caramos_ota/handover.py` | what the computer needs and whether it may go: edition, source, set, versions, holds, room, the state file | 1, 2 |
| `…/caramos_ota/handover_download.py` | fetching, unknown patched forms, artwork set aside, `prepare()` | 2 |
| `…/caramos_ota/auto_update.py`, `cli.py` | asking before a start is promised; the start without network; the exit codes | 3, 4, 8 |
| `…/caramos_ota_update/leftovers.py`, `accounts_file.py` | step 4 and step 5, each alone | 5, 6 |
| `…/caramos_ota_update/handover_step.py` | the five steps in order | 9 |
| `…/caramos_ota_update/migrations/<id>_hand_over_to_packages/` | `HANDOVER_RELEASE`, the manifest, one call | 11 |
| `…/caramos_ota_notifier/{ui,auto_update}.py`, `usr/share/caramos-ota/source/` | what the person sees and the one button | 7 |
| `packages/caramos-desktop/data/leftovers/*.txt`, `tools/maintscripts.py` | the conditions, kept in the shipped file | 5 |
| `packages/caramos-desktop/tests/test_handover_apt.py`, `.github/workflows/handover.yml` | the step against the real apt and dpkg | 10 |
| `/home/dungleviet/caramos-dev/qa-4b/` (not committed), `qa-runs/phase-4b.md` | VM scripts; records | 12, 13, 15 |

`…` is `packages/caramos-ota/usr/lib/python3/dist-packages`; tests of caramos-ota are in `packages/caramos-ota/tests/`.

## Parallel streams

| Stream | Tasks | Can start |
|---|---|---|
| A, the questions and the start | 1 → 2 → 3 → 4 | 1 when **4a Task 15** (PR #354) is merged; it changes the same functions |
| B, the old files and the accounts | 5, 6 | **now** (both, side by side) |
| C, what people see | 7, 8 | **now** (8 touches `cli.py`; merge after #354) |
| D, the step | 9 → 10 | 9 after 2, 5, 6; 10 after 4, 8 and 9 |
| E, words outside the computer | 14 | **now** |
| F, the release | 11 → 12 → 13 → 15 → 16 | 11 when 1.7.0 is released and 10 is merged |

What F waits for besides: **2b Task 9** (the six Xfce ISOs read into the checksum table, waits for the owner's answer to row 5) and **2d Task 11** (CaramOS Looks reads the packages' Xfce folder; waits for 1.6.0 on the branch): without either no Xfce computer may hand over. **2b Task 11**, **2c Tasks 6, 9, 14**, **2d Tasks 4, 6 to 8, 10**: the packages have to be whole. **4a Task 14 and the landing**: `rollout.URL` empty means every release goes, so an unconnected handover would reach everybody. **caramos-business 0.4.3** on the PPA. `plan-phase-4a-release.md` (being written): the upload commands and the 5% row.

A run of Tasks 12 and 13 on test uploads may start before 1.7.0 with Task 11's folder in a local branch that is never pushed.

---

### Task 1: What a computer needs, and whether it may (L, stream A)

**Files:** Create `caramos_ota/handover.py`, `tests/test_handover.py`. Modify `caramos_ota/own_apps.py` (`simulate`), `caramos_ota/ppa_packages.json` only if `caramos-artwork` is missing there when the task starts (2c Task 14 adds it).

**Interfaces**
- Consumes: from 4a Task 15 `own_apps.simulate(specs, *, reinstall, downloaded_only, fix_broken)`, `own_apps.refusal(simulation, asked, packages, engine, ppa, free=frozenset())`; `own_apps.ppa_candidates`, `held_packages`, `installed_engine`, `version_gt`; `release_packages.load`, `listed`; `rollout.decide(version, *, asker, manual)`, `rollout.HANDOVER`; `diskspace.Needs`, `shortages`, `BOOT_MARGIN`; `seed.runs_on_packages(ledger=None, root=Path("/"))`.
- Produces, all in `handover.py`:
  - `STEP = "_hand_over_to_packages"` (the end of the migration's id); `step_in(plan) -> MigrationDescriptor | None`; `release_of_step(step) -> str`: `HANDOVER_RELEASE` read from the step's `migration.py` with `ast`, never by running it; `HandoverError` when it is no string that `rollout.RELEASE` matches.
  - `class HandoverError(Exception)`: a real error, in words for the log. `@dataclass(frozen=True) class Wait: reason: str; detail: str = ""`.
  - `edition(root=Path("/")) -> str`: `"cinnamon"` or `"xfce"`; `HandoverError` else.
  - `source_state(root=Path("/")) -> str`: `"on"`, `"off"` or `"missing"`.
  - `begun(root=Path("/")) -> bool`: a package of `with_this_release` is installed or unfinished, and `seed.runs_on_packages()` is False.
  - `@dataclass(frozen=True) class Set: edition: str; asked: tuple[str, ...]` (`name=version`); `installs: Mapping[str, str]; without_meta: bool`.
  - `choose_set(release: str, edition: str) -> Set | Wait` (raises `HandoverError`).
  - `room(installs, *, archives=auto_update.APT_ARCHIVES) -> list[Shortage]`; in `diskspace.py`: `detail(shortages) -> str`, `"<mount> <MiB still needed>"` of the first one, rounded up. **Two details are read by other tasks** (3, 7): this one with `disk`, and the names of the packages, sorted, one space between, with `held`.
  - `check(step, *, manual: bool) -> Set | Wait`: everything above in order, for Tasks 2 and 9.
- `own_apps.simulate` gains `options: tuple[str, ...] = ()`, put before `--`.

- [ ] **Step 1: Failing tests** (`test_handover.py`; commands faked as in `test_own_apps.py`; the texts of apt come from the runs of 23/12/2026 and are kept as fixtures):
  - `test_no_handover_before_its_release`: the real registry has no id ending in `STEP` while `release_metadata.PRODUCT_VERSION` is `1.7.0` or older; Task 11 replaces it.
  - `test_edition`: info `Cinnamon` with both `mint-info-*` → cinnamon; info `Cinnamon` with only `mint-info-xfce` → xfce; info `MATE` with `mint-info-cinnamon` → `HandoverError` naming MATE; no info and only `mint-info-xfce` → xfce; neither → `HandoverError`; `UBUNTU_CODENAME` other than `noble` → `HandoverError`. The spellings `caramos_edition_guard` accepts (BOM, CRLF, quotes, case) give the same answer.
  - `test_source_state`: `Enabled: no`, `Enabled: false`, a commented `#deb` line and a source renamed to `*.sources.disabled` → off; no file with `PPA_PATTERN` → missing; `caram-os-test` alone → missing; one enabled among several → on.
  - `test_versions`: candidate of the meta below `HANDOVER_RELEASE`, above `listed(…, engine)`, or none → `Wait("not-published")` whose detail names the package; `caramos-artwork` missing → the same; `1.7.0.2~test3-0caramos1` counts as release `1.7.0.2`.
  - `test_what_a_person_removed_stays_removed`: the simulation with the meta installs `mint-meta-cinnamon` and `gnome-calendar`, the one without it neither: `without_meta` is True, `asked` is common, cinnamon and branding, and the log names `gnome-calendar`. Only `mint-meta-*` new → the meta goes in. Everything there → the meta goes in.
  - `test_a_hold_that_matters`: `caramos-business` 0.4.2 held → `Wait("held", "caramos-business")`; `fcitx5` held at an older version, and `linux-generic` held → a `Set`; two that matter → both names, sorted, separated by one space.
  - `test_a_transaction_that_removes_is_refused`: `HandoverError` with `refusal()`'s words.
  - `test_no_recommends`: every `apt-get` call of this module has `--no-install-recommends`.
  - `test_room`: Installed-Size and Size summed from `apt-cache show` of exactly these versions; `/boot` on its own drive with 40 MiB free passes, 20 MiB does not (`shortages` with an initramfs of 0, so `/boot` needs `BOOT_MARGIN` only); the wait's detail is `diskspace.detail`'s, for example `/ 740`.
  - `test_the_row_of_its_own_release`: engine 1.7.0.4, step 1.7.0.2 → `decide("1.7.0.2", asker="handover", manual=…)`, and never another release.
  - `test_begun_asks_no_row`: one package of the set unpacked → `check` does not call `decide` (H13).
  - `test_order`: with everything wrong at once the answer is, one after the other as each is repaired: edition, source, row, versions, hold, room.
- [ ] **Step 2: Run** `-p 'test_handover.py'` → the module is missing.
- [ ] **Step 3: Write it.** `choose_set` runs two simulations (with the meta: `caramos-desktop-<ed>=<v>`; without: common, `<ed>`, branding). Packages that only the first installs, that are not on the computer and are not `mint-meta-*`, decide `without_meta`. A failed simulation with held packages: again with every held package that has a newer candidate named and `--allow-change-held-packages`; when that works, drop them one at a time and keep those without which it fails; else `HandoverError("apt-get cannot do it")`. apt's `--ignore-hold` is no use: it needs the same flag and names nothing (tried).
- [ ] **Step 4: Run** the file, then the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: what a computer needs for the handover, and why it waits`

### Task 2: Everything on the disk before the start (L, stream A, after 1)

**Files:** Create `caramos_ota/handover_download.py`, `tests/test_handover_download.py`.

**Interfaces**
- Consumes: Task 1.
- Produces:
  - `@dataclass(frozen=True) class Readiness: ready: bool; reason: str = ""; detail: str = ""; error: str = ""`.
  - `prepare(step, *, manual: bool = False) -> Readiness`: Task 1's `check`; on `disk` once `make_room()` and again; then the download, the unknown forms, the artwork; writes the state file last. Never raises: an unexpected error is `Readiness(False, error=…)`.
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
  - `test_already_prepared_does_nothing_again`: the same set still in place → no second download, no second look at 46,000 files.
- [ ] **Step 2: Run, fail. Step 3: Write it.** The .deb is read with `dpkg-deb --fsys-tarfile` through `tarfile`, one member, never unpacked to disk; `md5sums` with `dpkg-deb --ctrl-tarfile`. It runs in `caramos-ota-auto-update.service`, which has no sandbox and the lowest disk priority; never in `caramos-ota-check.service`.
- [ ] **Step 4: Run** → pass. **Step 5: Commit.** `[build] caramos-ota: the handover's packages are downloaded before the start that installs them`

### Task 3: Ask the step before promising a start (M, stream A, after 2)

**Files:** Modify `caramos_ota/auto_update.py` (`run`, `record`, `changes_open_desktops`), tests `test_auto_update.py`, `test_boot_update.py`.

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
| nothing, or `in-use` | `error` | `record(FAILED, …)` and `write_result` with the error as output, as for a failed update; no start is used up for it |

With automatic updates off `run()` installs nothing, as today. When only the step is left it asks `handover.check(step, manual=False)` first, without a download, and records a wait of the four codes in `WAITS_ITS_TURN` with `record(SKIPPED, …)`; any other answer records nothing.

- [ ] **Step 1: Failing tests:** one per row, and:
  - `test_automatic_updates_off`: a step outside its turn → `rollout` is recorded and nothing is fetched; one whose turn has come → nothing is recorded.
  - `test_a_step_that_waits_does_not_hold_the_others`: plan = the step (waits, `rollout`) and an `anytime` migration, someone logged in: the migration installs now, no flag, the recorded reason is `rollout`.
  - `test_only_the_step_left_and_waiting`: `run_upgrade` is not called; three checks in a row leave no flag and no `gave-up`.
  - `test_ready_and_someone_logged_in`: the flag is written, reason `in-use` (TC-HO-24).
  - `test_old_migrations_and_a_waiting_step`: a pre-1.3.4 migration in the plan: the flag is left for it.
  - `test_without_the_module`: `handover` cannot be imported: today's flow, with one line in the log.
  - `test_a_plan_without_the_step_asks_nothing`; `test_the_detail_is_not_reported`: `stats` sends the code only.
- [ ] **Step 2: Run, fail. Step 3: Write it. Step 4: Run** the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: a computer is left for a start only when the handover can go`

### Task 4: A start that needs no network (M, stream A, after 3)

**Files:** Modify `caramos_ota/auto_update.py` (`boot_run`, `install`, `run_upgrade`, `BOOT_TEXTS`), `caramos_ota/cli.py` (option `--offline`), tests `test_boot_update.py`, `test_ota_apt_resilience.py`.

**Interfaces**
- Consumes: `handover_download.ready_files`; from 4a Task 15 `cli.repair_unfinished(*, downloaded_only: bool) -> tuple[bool, dict[str, str]]`.
- Produces: `caramos-ota --upgrade --yes --unattended --offline`: `repair_unfinished(downloaded_only=True)`, then the update plan; no `verify_repo`, no `apt_update`, no self-update, no `finish_outside_packages`, `update_own_apps` or `zalo_update`. `--offline` without `--unattended` is refused by the parser. `run_upgrade(…, offline: bool = False)`. The migration (Task 9) knows a start by `runner.DEADLINE_ENV`, which `install(at_start=True)` sets already; there is no second variable.

`_waiting_update(at_start=True)` goes on though automatic updates are off when `handover.begun()`: half a handover is finished whoever started it (H14).

`boot_run()` with only the step left (`without(plan, step)` has nothing that applies here): (1) `skip_reason(at_start=True)`, `metered` ignored; (2) neither `ready_files` nor `handover.begun()` → `record(SKIPPED, …, NOT_DOWNLOADED)`, the flag goes, **no message on the screen**; (3) the message, the count of tries; (4) `wait_for_network(10)`, its answer ignored: it gives the step a chance to hear a 0%; (5) `install(…, at_start=True, offline=True)`. A plan with anything else takes today's path, and the step at its end installs from the cache all the same.

- [ ] **Step 1: Failing tests:**
  - `test_missing_files_do_not_hold_the_login_screen` (TC-HO-27): `nm-online`, Plymouth and `run_upgrade` are never called; the reason is `not-downloaded`; the flag is gone.
  - `test_a_prepared_start_works_without_network` (TC-HO-24): `wait_for_network` says no, and the update runs with `--offline`.
  - `test_a_begun_handover_goes_on_without_its_files`; `test_a_metered_connection_does_not_matter_offline`; `test_on_battery_it_still_waits`.
  - `test_offline_reaches_nothing`: `cli.main` with `--offline`: every function named above raises when called, and none is; `repair_unfinished` is called once with `downloaded_only=True`.
  - `test_other_changes_take_the_old_path`; `test_begun_and_switched_off_is_finished`; `test_switched_off_and_not_begun_drops_the_flag`.
  - `test_boot_texts_have_no_hook`: no letter of `BOOT_TEXTS["vi"]` contains U+0309 after NFD.
  - `test_the_unit_waits_long_enough`: `TimeoutStartSec` of `caramos-ota-boot-update.service` is at least `BOOT_MINUTES` + 20 minutes (measured: `caramos-artwork` takes 415 s to unpack at 120 IOPS, 517 s over the same files).
- [ ] **Step 2: Run, fail. Step 3: Write it.** New key `handover` in `BOOT_TEXTS`, shown with `once` below it instead of the count of steps: vi `Đang cập nhật CaramOS. Có máy mất 10 phút. Đừng tắt máy.` (checked: no hook above; "ổ cứng" would have one), en `Updating CaramOS. On some computers this takes 10 minutes. Do not turn it off.`
- [ ] **Step 4: Run** the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: a prepared handover installs at a start without network`

### Task 5: The old files go, by a list with its conditions (L, stream B, now)

**Files:** Modify `packages/caramos-desktop/data/leftovers/*.txt`, its `README`, `tools/maintscripts.py` (`_leftovers`), `tests/test_maintscripts.py`, `tools/build/tests/test_adoption_leftovers.py`. Create `caramos_ota_update/leftovers.py`, `tests/test_leftovers.py`.

**Interfaces**
- Produces, in the lists and in the shipped `/usr/share/caramos/adoption/leftovers.txt`: a line `# when: <word>` holds for every path after it until the next one. Every list starts with one; `_leftovers` keeps these lines, writes `# list: <NN>-<area>` before each list, and refuses an unknown word or a path before the first one. The words:

| Word | Deleted when | Lists |
|---|---|---|
| `always` | the packages are configured | 20-boot, 20-cinnamon-code, 30-cinnamon-spices, 30-defaults, 30-greeter, 40-system, the unit of 35, 50-menu without its two programs |
| `cinnamon` | `caramos-settings-cinnamon` is configured, or Cinnamon is not installed | 40-cinnamon-session, first part |
| `no-cinnamon` | Cinnamon is not installed | 40-cinnamon-session, its three `/etc/xdg/xdg-cinnamon/autostart` lines |
| `xfce` | `caramos-settings-xfce` is configured, or Xfce is not installed | 40-xfce-defaults |
| `unnamed` | last of all, when nothing names the path any more | the two programs of 35, the two of 50 |

- `leftovers.remove(root=Path("/"), *, log) -> Result`; `@dataclass class Result: removed: list[str]; kept: list[tuple[str, str]]` (path, why). It never raises for one path: that path is kept with the reason.
- `leftovers.after(result, *, context) -> None`: `glib-compile-schemas /usr/share/glib-2.0/schemas`, `systemctl daemon-reload`, `update-initramfs -u` when a path of `20-boot` went; a failure is one log line and nothing more (4.5: "A boot command that fails is not a failed handover").

- [ ] **Step 1: Failing tests** (fake root; `dpkg-query` faked):
  - `test_the_three_conditions`: listed, known, unowned → gone; each one missing → kept, with its reason; `/etc/default/grub` in the table and not in the list → kept.
  - `test_the_other_desktop_keeps_its_files`: both desktops with `caramos-settings-cinnamon` → every path of 40-xfce-defaults is there; with `caramos-settings-xfce` → every path of 40-cinnamon-session; one desktop → the other's are gone.
  - `test_links_first_and_as_text`: `default.xml` goes before `xfce4-panel.xml` and only when that one will go too: with an edited `xfce4-panel.xml` both stay; a link with another target stays.
  - `test_folders_last_and_only_empty`: deepest first; a folder with one file of the administrator stays.
  - `test_programs_that_are_still_named`: `caramos-blueman-applet` stays while a file in `/etc/xdg`, in `/etc/systemd/system` or in an account's `~/.config/autostart` contains its path; an autostart folder that cannot be read (encrypted home) → stays; a link there is not followed; else it goes.
  - `test_cut_anywhere`: stop after each deletion, run again → the same end.
  - `test_a_path_that_became_a_folder_or_a_device_stays`; `test_outside_the_root_stays`: a parent folder that is a link out of the root.
  - in `test_maintscripts.py`: `test_the_conditions_are_shipped`, `test_a_list_without_a_condition_is_refused`; in `test_adoption_leftovers.py`: the number of paths per word is 364, 11, 3, 27 and 4 (409 lines; correct the figures here if a list has changed since 23/12/2026).
- [ ] **Step 2: Run** `-p 'test_leftovers.py'`, `make -C packages/caramos-desktop test`, `python3 -B -m unittest discover -s tools/build/tests -t tools/build -p 'test_adoption_leftovers.py'` → fail. **Step 3: Write it.** All owners are asked in one `dpkg-query -S` call; the hash is taken from an open file descriptor (`O_NOFOLLOW`) of a regular file.
- [ ] **Step 4: Run** → pass. **Step 5: Commit.** `[build] caramos-ota: the handover removes the old files by the reviewed list and its conditions`

### Task 6: Who was here before (M, stream B, now)

**Files:** Create `caramos_ota_update/accounts_file.py`, `tests/test_accounts_file.py`. Modify `packages/caramos-desktop/README.md` (the line of a step), `packages/caramos-desktop/tests/test_user_steps.py`.

**Interfaces**
- Produces: `accounts() -> dict[int, str]`: `/etc/passwd` between `UID_MIN` and `UID_MAX` of `/etc/login.defs` (1000 and 60000 without it), never `getent`: a slow directory server must not hold a start; such accounts are recognised by their home (4.3). `baseline(steps: Path, ledger) -> dict[str, int]`. `write(root, *, ledger, now) -> None`: S7's JSON (`json.dumps(…, indent=1)`), `system` and every `mode` `"handover"`, a new `uuid4`, 0644, `/var/lib/caramos` 0755, temporary file, `fsync`, rename, `fsync` of the folder. `write_done(root, *, release, now)`: `/var/lib/caramos/handover-done`, JSON with `schema` 1, `release`, `at`, written the same way.
- A user step whose change a migration also makes has the line `# migration: <id>` among its first 20 lines. `test_every_step_names_its_migration_or_none`: `# migration: none` else.

`baseline` for a desktop: go up the steps of that desktop and `all` in number order; stop before the first one that names no migration, or whose migration is not in the ledger as really run (`source` other than `superseded-by-package`). No steps → 0.

- [ ] **Step 1: Failing tests:** `test_the_format_is_the_runners`: the runner's own `caramos_user_steps.accounts.read_accounts` reads the file, and the shell of `97caramos-user-steps` finds its `id`; `test_baseline_stops_at_a_skipped_migration` (H3): steps 1, 2, 3, migration of 2 superseded → 1; `test_baseline_per_desktop`; `test_a_second_run_writes_a_new_file` while there is no marker; `test_thirty_accounts`; `test_system_accounts_and_nobody_are_not_listed`; `test_the_modes`: a normal user can read both files, with `umask 077` too; `test_a_link_is_not_written_through`; `test_decide_with_this_file`: through `caramos_user_steps.decide.decide`, a listed account runs from the baseline, a new one is stamped, one of a directory server with an older home runs from the baseline.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4: Run** both suites → pass. **Step 5: Commit.** `[build] caramos-ota: the accounts that were there before the handover, and how far they are`

### Task 7: The three cases a person has to solve (L, stream C, now)

**Files:** Modify `caramos_ota_notifier/ui.py` (`waiting_text`, `failure_texts`), `caramos_ota_notifier/auto_update.py` (`login_choice`, `waiting_notice_texts`), `caramos_ota/cli.py` (`main`, before `verify_repo`; `run_migration_update`), the polkit policy, `debian/install`, `debian/rules`, `po/`; tests `test_auto_update_notifier.py`, `test_notifier_ui_static.py`, `test_notifier_packaging.py`. Create `usr/share/caramos-ota/source/{caramos-enable-source-helper,caramos-ppa.sources}`, `caramos_ota/ppa_source.py`, `tests/test_ppa_source.py`.

**Interfaces**
- Consumes: `state["auto_update"]["detail"]` (Task 3); until Task 3 is merged it is absent and reads as `""`.
- Produces: `waiting_text(reason, detail="")`; `ppa_source.enable(root=Path("/")) -> str` (`"enabled"`, `"written"`, `"nothing"`); action `net.vietnamlinuxfamily.caramos-ota.enable-source` (`auth_admin`, active sessions only).

The texts. Vietnamese is the original:

| Reason | Vietnamese | English | Button |
|---|---|---|---|
| `disk` | `Ổ đĩa sắp đầy nên bản cập nhật chưa cài được. Bạn xóa bớt khoảng {mb} MB là được, chẳng hạn trong thư mục Tải về và Thùng rác. Lần kiểm tra sau máy sẽ tự cài.` | `This update needs about {mb} MB more free space. Try emptying the Trash and your Downloads folder; the update then installs by itself after the next check.` | — |
| `disk` on `/boot` | `Phân vùng khởi động (/boot) còn quá ít chỗ nên bản cập nhật chưa cài được. Bạn bấm Nhờ hỗ trợ để bọn mình giúp nhé.` | `The boot partition (/boot) is too full for this update. Click Ask for help and we will sort it out with you.` | the existing one |
| `ppa-disabled` | `Nguồn cập nhật của CaramOS đang tắt trên máy này, nên máy không nhận được bản mới.` | `The CaramOS update source is turned off on this computer, so new versions cannot arrive.` | `Bật lại nguồn cập nhật CaramOS` / `Turn the CaramOS update source on` |
| `held` | `Phiên bản của {packages} đang bị khóa trên máy này, nên bản cập nhật chưa cài được. Muốn mở khóa, bạn mở Terminal rồi chạy lệnh dưới đây.` then `sudo apt-mark unhold {packages}`, selectable | `{packages} is locked to its current version on this computer, which keeps the update from installing. To unlock it, run this in a terminal:` | `Chép lệnh` / `Copy the command` |

With empty `detail` the first sentence of 4a stays. `run_migration_update` prints `Part of this update waits: <reason>.` instead of "CaramOS tries again by itself". The failure page of `EXIT_PENDING` shows the text of the reason from the newest transaction (`auto_update.pending_reason()`, and its `detail`).

`login_choice`: `disk`, `ppa-disabled` and `held` give a notification at the first login after the wait began and then at most one every 7 days, no window. Today they open the Update Center at every login, for somebody who may have locked a version on purpose. With automatic updates off, `waiting_reason` answers for the codes of `WAITS_ITS_TURN` too, and `login_choice` is silent for them (H14); every other update still opens the window there.

- [ ] **Step 1: Failing tests:** `test_every_reason_has_a_sentence` with details; `test_a_hold_names_the_package_and_the_command`; `test_disk_says_how_much`; `test_a_notice_a_week`; `test_switched_off_and_waiting_its_turn_is_silent`; `test_packages_from_detail_are_names`: a detail that is no list of `PACKAGE_NAME` matches gives the general sentence, never a command. For the source: `test_enable`: `Enabled: no` → `yes`, only in the stanza of the CaramOS PPA; `#deb` → `deb`; a file renamed `.disabled` or none at all → the shipped file is written; other sources, the test PPA and a second stanza in the same file stay byte for byte; a link at that path is replaced, not followed; `test_a_missing_source_is_recorded` (H9): `--check` without a source file and with an update waiting records `ppa-disabled`, then ends with `EXIT_REPO` as today.
- [ ] **Step 2: Run, fail. Step 3: Write.** The helper is `#!/usr/bin/python3 -I`, takes no argument, enables the source and starts `caramos-ota-check.service` without waiting. `/usr/share/caramos-ota/source/caramos-ppa.sources` is a copy of `etc/apt/sources.list.d/caramos-ppa.sources` made by `debian/rules`; a test compares them.
- [ ] **Step 4: Run** the unit suite; render the four pages in Vietnamese and English, light and dark, at 1366x768 and 1920x1080 for the PR. **Step 5: Commit.** `[build] caramos-ota: the Update Center says what to do when an update waits for the person`

### Task 8: A part that waits is not a failure anywhere (S, stream C, after 4a Task 15)

**Files:** Modify `caramos_ota/cli.py` (`main`, `self_update_ota_if_needed`, `run_migration_update`), `caramos_ota/auto_update.py` (`install`), `caramos_ota_notifier/auto_update.py`; tests `test_pending_outcome.py`, `test_auto_update.py`.

**Interfaces** — Produces: environment `CARAMOS_OTA_PARENT=<version>`, set by the engine before `os.execv`; a result (`auto-update.json`) may hold `"waiting": true`.

- [ ] **Step 1: Failing tests:**
  - `test_an_old_engine_hears_no_failure`: with `--skip-self-update` and no `CARAMOS_OTA_PARENT`, `EXIT_PENDING` becomes `EXIT_LOCK` (7) with `--unattended`: every engine since 1.5.0 reads it as "another run is busy" and tries again; without it `EXIT_OK`: an old window has no page for 11 and would say "Could not update". With the variable: 11.
  - `test_finished_steps_leave_the_offer`: after a run that ends with 11, `state["available_update"]` lists only what is left, detected again from the state on disk.
  - `test_a_restart_is_told_though_a_part_waits`: the reboot marker is new after a run that ended with 11 → a result with outcome `done`, `waiting: true`, `restart: true`; without a new marker no result. The notification then says `CaramOS đã cài một phần bản cập nhật. Bạn khởi động lại máy để dùng nhé.` / `Part of the CaramOS update is installed. Restart the computer to use it.`
  - `test_an_earlier_failure_is_settled`: a failed try, then a manual run that ends with 11 → the failure page does not open at the next login.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4: Run** → pass. **Step 5: Commit.** `[build] caramos-ota: an update that waits in part is told as what it is`

### Task 9: The step (L, stream D, after 2, 5, 6)

**Files:** Create `caramos_ota_update/handover_step.py`, `tests/test_handover_step.py`.

**Interfaces**
- Consumes: Tasks 1, 2, 5, 6; from 4a Task 15 `unfinished.repair(*, downloaded_only) -> tuple[bool, dict[str, str]]` and `apt.install_packages(packages, *, no_remove, reinstall, downloaded_only, fix_broken, options) -> bool`.
- Produces: `run(context, release: str) -> None`. Raises `MigrationPending`, `HandoverError`, or returns.

The order:
1. `seed.runs_on_packages()` → log, return. No apt, no network.
2. `overlay_root()` or `live_session()` → pending. Nothing is written before this.
3. `handover.edition()`; then, when `begun()`, `unfinished.repair(downloaded_only=at_start)`. `at_start` is "`runner.DEADLINE_ENV` is set", with other changes in the same plan too: a start never downloads the handover.
4. When common, `<edition>` and branding are installed ("ii") at one version → 7. At a start: `ready_files()`, else `not-downloaded`; then `rollout.decide(…)` unless `begun()`; then `simulate` and `refusal` from the cache, and a transaction with a package that is not in `Prepared.files` → `not-downloaded` (an old computer's migrations of the same start changed what is needed). Else `prepare(step, manual=not context.unattended)`: its wait is raised, its error is a `HandoverError`.
5. Unattended, not at a start, and `desktop_sessions()` is not an empty list → `MigrationPending("in-use")`. This is the last look before anything changes.
6. The start-up flag is written (`auto_update.write_boot_flag(state["available_update"], 0)`, unless one for this update is there), so that a cut in a manual run is finished before the next login screen too; a start with nothing left removes it. Then `install_packages(asked, no_remove=True, downloaded_only=at_start, options=("--no-install-recommends",))`. False → `apt_busy()` → `apt-busy`; else `repair` once and look again; still not whole → `HandoverError` that names the packages. Then the reinstalls of H10 (a failure is one log line), then `apt-mark manual` for `caramos-settings-common`, `caramos-settings-<edition>`, `caramos-branding` and `caramos-ota`.
7. `leftovers.remove`, `leftovers.after`. A `LOCAL` diversion of a CaramOS path that is left is logged.
8. `desktop_sessions() == []` → `dconf update`, and on success the flag goes; else the flag stays or is written.
9. `accounts_file.write`, `write_done`, `handover_download.forget`. In a manual run with a session: `/run/reboot-required` and `caramos-desktop` in `/run/reboot-required.pkgs`, so the existing page asks for a restart.

- [ ] **Step 1: Failing tests** (`context` real, every command recorded):
  - `test_the_order`: the list of calls of a whole run is exactly the order above, the marker last.
  - `test_done_and_seeded_do_nothing` (TC-HO-02, 03): no command at all; `test_packages_there_but_no_marker`: no install, no row asked, steps 7 to 9 run.
  - `test_each_wait`: a table of all codes of 4.5, each from its cause; before a wait nothing has been written outside `handover.json` and the row's own state.
  - `test_nothing_installs_under_an_open_desktop`: with a session unattended → `in-use`; logind silent → `in-use`; manual → installs, `dconf update` is not run, the flag is there, a restart is asked for.
  - `test_a_start_downloads_nothing`: with `DEADLINE_ENV` set, `prepare`, `apt-get update` and every `apt-get install` without `--no-download` raise when called, also when other migrations ran before the step.
  - `test_a_manual_run_leaves_a_flag_first`: the flag is on the disk when `apt-get install` starts, and keeps its count at a start.
  - `test_an_install_that_fails`: repaired → goes on; not repaired → `HandoverError`, no leftovers removed, no marker.
  - `test_a_full_boot_partition_is_not_a_failure`: `update-initramfs` fails → the marker is written.
  - `test_a_disk_that_fills_at_the_marker`: `ENOSPC` in `accounts_file.write` → an error, no marker; the next run ends well.
  - `test_nothing_written_in_homes`: with a home on a read-only fake mount the run is the same (TC-RUN-13).
  - `test_dry_run_changes_nothing`.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4: Run** the unit suite → pass. **Step 5: Commit.** `[build] caramos-ota: the handover from migrations to packages`

### Task 10: The whole way, with the real apt and dpkg (L, stream D, after 4, 8, 9)

**Files:** Create `packages/caramos-ota/tests/test_handover_chain.py`, `packages/caramos-desktop/tests/test_handover_apt.py`, `.github/workflows/handover.yml` (paths: the modules of this plan, `data/leftovers/**`, `lib/**`, `tools/maintscripts.py`, `apt_root.py`; `timeout-minutes: 60`).

**Interfaces** — Consumes: `engine_world.World` (from 4a Task 12: `check()`, `publish()`, `days(n)`), `fake_landing.FakeLanding`, `apt_root.AptRoot`, `Packages`, `Repo` (from 4a Task 15), the files of a 1.5.4 computer from `tools/build/adoption/iso-seeds.tar.xz` (`seed_pack.load`). Produces: `World.start(network=True)`: one run of `boot_run()`.

The step is a migration folder that the tests write into a temporary registry; the real registry stays without it.

- [ ] **Step 1: Scenarios with the fake world:** `test_a_whole_handover` (check, start, done, the report of the next day has the new version and no `wait`: TC-HO-01); `test_outside_the_five_percent` (TC-HO-04; 14 checks, 14 starts: no screen, no notice); `test_a_hotfix_in_between` (TC-HO-30: buckets 50 and 3); `test_a_stop_reaches_a_prepared_computer` (0% between check and start); `test_a_stop_after_the_install_has_begun` (H13); `test_the_fixed_release_after_a_stop` (TC-HO-14, all three expectations); `test_no_answer_for_fourteen_days` (TC-HO-05; a second release in between does not count for the handover's own release); `test_the_gate_is_broken` (TC-ROL-11: the step waits, caramos-ota updates); `test_superseded_after_it_in_the_plan` (TC-HO-19, and the baseline of H3); `test_a_year_away` (from the plan of 1.0.12: old migrations, then the step, at most three starts); `test_not_published_then_published` (TC-HO-06); `test_a_volunteer` (TC-HO-12: the new caramos-ota by hand, then the manual update at 5%; at 0% it still waits).
- [ ] **Step 2: The real apt** (`test_handover_apt.py`; CaramOS's six real packages, small stand-ins for Mint's; a repository on 127.0.0.1, because `--no-download` does not work with `file:`): `test_a_1_5_4_computer` (both editions; every file of `/etc` is there afterwards, no `adopt: kept user file`: TC-HO-21, TC-HO-25); `test_an_edited_file` (TC-HO-16); `test_a_cut_at_every_place_ends_in_one_start_without_network`: dpkg killed before the unpack, in each package's unpack, in each `postinst`, and the step killed after 6, in 7 and between `accounts.json` and the marker, at a start and in a manual run with automatic updates off; the repository then stops: one start ends in the same tree as a run without a cut, `dpkg --audit` empty (TC-HO-13); `test_a_hold` (H1, both kinds); `test_removed_apps` (H4); `test_two_desktops` (TC-HO-26); `test_a_folder_that_was_there` (`/etc/xdg/xdg-cinnamon/autostart`, TC-HO-29); `test_the_lotus_source` (TC-HO-28: one source, owned).
- [ ] **Step 3: Run.** `python3 -B -m unittest discover -s packages/caramos-desktop/tests -p 'test_handover_apt.py' -v` and the unit suite. A fault is fixed in the task that owns the code, with a unit test there, in this PR. `make test` in `desktop-scripts` runs one case, `test_a_1_5_4_computer` for Cinnamon; the others need `CARAMOS_SWEEPS=all`, as the sweeps of `test_patches.py` do, and the new workflow sets it and fails when one was skipped.
- [ ] **Step 4: Commit.** `[build] the handover end to end: a fake landing, the real apt, and a cut at every place`

### Task 11: The migration, with its number (S, stream F; after 1.7.0 is released and Task 10 is merged)

**Files:** Create `caramos_ota_update/migrations/<YYYYMMDDHHMMSS>_hand_over_to_packages/{manifest.json,migration.py}`. Modify `packages/caramos-ota/MIGRATIONS.md` (the example of `null`, H5), `packages/caramos-ota/README.md`, `README_EN.md`, `tests/test_handover.py`.

**Interfaces** — Produces: `HANDOVER_RELEASE = "1.7.0.<n>"`, a plain string at the top of `migration.py`, read by Task 1's `release_of_step` and by the upload command of the release tooling (TC-ROL-18). The id is newer than every other migration.

`migration.py` has `DESCRIPTION`, `HANDOVER_RELEASE` and `run(context)`, which calls `handover_step.run(context, HANDOVER_RELEASE)`. Manifest: `"unattended"` absent (it waits for nobody to be logged in), `"superseded_by_package": "caramos-settings-common"`, `"size": "Khoảng 10 MB"`, `"size_en": "About 10 MB"` (put the measured size), `"title": "CaramOS chuyển sang dạng gói"`, `"summary": "Giao diện và các cài đặt CaramOS giữ như bạn đang dùng. Từ nay các bản cập nhật sẽ gọn hơn."`, `"title_en": "CaramOS moves to packages"`, `"summary_en": "Your desktop and settings stay as they are. Future updates will be smaller."`.

- [ ] **Step 1: Failing tests:** `test_the_number`: `HANDOVER_RELEASE` has four parts and is not above `PRODUCT_VERSION`; it replaces `test_no_handover_before_its_release`. `test_it_is_never_offered_on_packages` (seeded, and handed over: `applies_here` is False). `test_a_release_with_the_step_is_connected`: with a step in the registry and `rollout.URL` empty the build fails.
- [ ] **Step 2: Run, fail. Step 3: Write. Step 4:** `make -C packages/caramos-ota validate`, the unit suite, `.github/scripts/launchpad-like-build.sh caramos-ota` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-ota: 1.x computers move to the packages`. **Merged only with the owner's OK**: from the merge on, the next release of `main` hands computers over.

A handover that was stopped at 0%: the fix changes the code **and** sets `HANDOVER_RELEASE` to its own number, in one PR. A hotfix for something else never touches the constant.

### Task 12: First run on two VMs (M, needs VMs and one round of test uploads; after 11)

**Files:** Create `docs/caramos-1.7-packages/qa-runs/phase-4b.md`; scripts in `/home/dungleviet/caramos-dev/qa-4b/` (not committed).

An early look, so that the matrix does not start with a surprise. One VM at a time.

- [ ] **Step 1:** The controller uploads a round to the test PPA, in the order of the release: caramos-artwork, caramos-desktop, both Published, then caramos-ota (the number `1.7.0.<n>~test<N>`). `fake_landing.py` runs in the VM as in 4a Task 13 and has **two rows**: `1.7.0.<n>~test<N>` for the self-update and `1.7.0.<n>` for the step.
- [ ] **Step 2:** `qa-4b/new-vm.sh <name> <iso>` makes `caram4b-c154` and `caram4b-x154` (4 GB, 2 cores, BIOS) from the 1.5.4 ISOs, updated to the newest 1.x; snapshot `qa-base`; `qa-golden capture before`.
- [ ] **Step 3: Run on each:** TC-HO-24, 01, 02 (both parts), 25, 27, 13 (`virsh destroy` at five moments), TC-DEF-04. Measure and write down: the time from the kernel to the login screen of the handover's start and of the one after it, on the SSD and with the disk limited to 120 IOPS (`virsh blkdeviotune`); the size of the download. Task 4's text and Task 11's size are corrected if they are wrong.
- [ ] **Step 4:** `qa-golden diff before after` for both: every line is explained by 2c's or 2d's list, or is a fault. **Step 5: Record and commit.** `[docs] 1.7 phase 4b: the first handovers on two VMs`

### Task 13: The matrix (L, stream F, after 12)

**Files:** Modify `qa-runs/phase-4b.md`; `tools/qa/golden-allow-4b.txt` (new; one rule per intended difference, with its source).

Every case of the gate row "GĐ4b trước 5%" of qa.md section 6. **One VM of 4 GB runs at a time**, so the runs are ordered by base image; a snapshot, not a new install, separates two cases. Images are deleted when their row is recorded; the qcow2 files share their base.

| Order | VM | Cases, in this order |
|---|---|---|
| 1 | QA-C-154 (customised) | HO-15, 16, 09, 10, 07a, 07b with `/boot` apart, 08, 22, 18, 28, 23, 12; DEF-03, 04; ID-05; RUN-02..05; APP-02..05; MINT-01..06; REG |
| 2 | QA-C-154, copies | HO-04, 05, 30, 14, 19, 06, 11; ROL-07, 11; REP-01 (one report per code) |
| 3 | QA-C-154, more accounts | QA-MULTI: RUN-07, 13; QA-ECRYPT: RUN-06; RUN-14; QA-LAB30: LAB-03 |
| 4 | QA-BOTH, and the MATE copy | HO-26; RUN-08; both desktops logged in to before and after |
| 5 | QA-X-154 (customised) | HO-01, 15, 16, 28, 25; RUN-02..04; APP-02, 03; REG |
| 6 | QA-C-160, QA-X-160 | HO-01, 21; HO-29 on C; RUN-04 with a Looks pick |
| 7 | QA-C-152, QA-X-152 | HO-20, 21; HO-29 on C; from `qa-iso` too (never updated: 19 real computers are like that) |
| 8 | QA-C-1012, QA-C-133, QA-C-140 | OTA-01, 02; HO-17 (60 days, and once a year with a newer release on the test PPA), 21. 1.3.3 and older took Tela and the font from their upstream's newest state: many files differ, `artwork.tar.xz` or `artwork.txt` must say so |
| 9 | QA-C-DUAL (UEFI, Secure Boot) | HO-01; BOOT-01..03, 05 |
| 10 | QA-X-2G | HO-01; PERF-02 before and after |
| 11 | teacher and student, 2 GB each | LAB-01, 02 |
| 12 | an ISO built from packages | HO-03; HO-20's other side; OTA-04, 06, 07 after a handover |

- [ ] **Step 1:** Write `qa-4b/run-row.sh <row>` (starts one VM, runs copied scripts, captures, shuts down). It refuses to start while another VM of this plan runs.
- [ ] **Step 2:** Old ISOs from SourceForge, each checked against the sha256 that 2b Task 9 pinned. Rows 1 to 7 before 8 to 12: they are 97% of the computers in use.
- [ ] **Step 3:** Known differences, not faults: the Start menu's settings are rebuilt once on images up to 1.3.3; Nemo's side pane changes on images up to 1.3.11 for accounts that never touched it; tray icons of 18 px, window counts and the magnifier of 2d's list; the extension "Cinnamon Dynamic Wallpaper" stays as it is.
- [ ] **Step 4:** After a fix the row that found the fault runs again from its snapshot, and rows 1 and 5 whole. **Step 5:** Record: case, VM, result, evidence. A difference a person can see goes to the owner with a picture. `[docs] 1.7 phase 4b: the handover on every supported starting point`

### Task 14: What people read when the computer cannot tell them (S, stream E, now)

**Files:** Create `docs/huong-dan-cap-nhat-1.7.md` (Vietnamese) and `docs/guide-update-1.7.md` (English); `docs/caramos-1.7-packages/notices-4b.md`.

- [ ] **Step 1: The guide,** for the site's help pages (another repository puts it there): the update source is off, with pictures of Software Sources (TC-HO-08b); a locked version; a full drive; a lab with frozen drives (unfreeze, "Cập nhật ngay", restart, freeze; or a new image); going early as a volunteer (`sudo apt install caramos-ota`, then "Cập nhật ngay"); what was kept and where (`/var/lib/caramos/set-aside`, `.dpkg-dist`). Each section starts with what the person sees.
- [ ] **Step 2: The server notice** (existing channel, `notices.py`): condition `all`, `max_version` `1.6.99`, level `info`, title `Máy của bạn chưa nhận được CaramOS mới`, body `Có thể nguồn cập nhật của CaramOS đang tắt. Bạn làm theo hướng dẫn, chừng hai phút là xong.`, link label `Xem hướng dẫn`; English `This computer is not getting new CaramOS versions` / `Its CaramOS update source may be turned off. The guide takes about two minutes.` / `Open the guide`. A test parses it with `notices.parse_notice`. **Published only in Task 15, with the owner's OK.**
- [ ] **Step 3:** Answers for the support team, one paragraph for each code of 4.5. **Step 4: Commit.** `[docs] CaramOS 1.7: the guide for computers that need a hand with the update`

### Task 15: 5%, 25%, 100% (stream F, after 13; every step of it needs the owner's OK)

**Files:** Modify `docs/release-process.md` (the handover's section), `qa-runs/phase-4b.md`.

- [ ] **Step 1: Before.** The gate row "GĐ4b trước 5%" is complete. On the live site the six codes are known (TC-REP-07) and a row can be created. `caramos-business` 0.4.3 has been Published for at least a week. The newest builds of `main` are green at the commit to be tagged.
- [ ] **Step 2: Owner's OK to release.** Order (TC-REL-02), each Published before the next: `caramos-artwork` when it changed, `caramos-desktop`, then `caramos-ota`; its upload command makes the 5% row first and stops when it cannot (TC-ROL-18). Between two uploads nothing happens anywhere: no 1.x computer has a `caramos-desktop` package, and computers built from packages take only what their caramos-ota lists.
- [ ] **Step 3: A14, in the first days at 5%.** `caramos-real` (the owner runs it or allows it each time), one Cinnamon and one Xfce volunteer, a 2 to 4 GB computer, one school lab with a teacher and three students (TC-LAB-05). Each: `sudo apt install caramos-ota`, "Cập nhật ngay" or the next start. PERF-03, and a word from each person the day after.
- [ ] **Step 4: Each stage, at least 3 days** (TC-REL-03). Once a day into the record, from `/thong-ke`: computers at `1.7.0.n` or newer, `failed`, and each `wait` code; reports are a day late, and ids change daily, so days are compared, never added. **Go on when:** no S1 or S2 is open; every `failed` is explained; at least 10 computers have done it at 5% and at least one of them has Xfce (the volunteer counts); at 25% at least 40 (a report does not say which version a computer came from: old ones are proved by row 8 of the matrix); `held`, `ppa-disabled` and `disk` together are under 5% of the reports; the volunteers are fine. The owner sets the row to 25, then to 100.
- [ ] **Step 5: Stop** when a computer does not start, cannot log in, loses a setting or cannot type Vietnamese: the row to 0 on `/quan-tri` first, then look. What it does not reach is in "When things go wrong". Then the fix under a new `HANDOVER_RELEASE`, from Task 11's last paragraph, through rows 1 and 5 of the matrix and the row that shows the fault.
- [ ] **Step 6: At 100% for 7 days,** with the owner's OK, the notice of Task 14. **Step 7: Commit.** `[docs] release process: how a handover goes out, is watched and is stopped`

### Task 16: The end of the migrations (S, stream F, after 100%)

**Files:** Modify `packages/caramos-ota/MIGRATIONS.md`, `AGENTS.md`, `CONTRIBUTING.md`, `docs/release-process.md`, `tests/test_superseded.py`; `tools/qa/cinnamon_patch_check.py` (the `FUNCTIONS` comparison with the old migrations goes; the check of the patches stays).

- [ ] **Step 1:** `test_no_migration_after_the_handover`: a timestamp migration newer than the handover's needs its id in a short list in the test, with the reason. **Step 2:** The three guides say where a change goes now: the package, and a user step for existing accounts. The chain up to the handover, the adoption tables and the 1.x patch forms stay (Global Constraints).
- [ ] **Step 3:** The numbers of computers per `wait` code 30 days after 100% go to the owner (Q4 point 4). **Step 4: Commit.** `[docs] CaramOS changes ship in packages; no new migrations`

---

## Notes for 4b from the other plans, and where they went

| Note | Here |
|---|---|
| Ask the step before leaving it for a start; the screen at each start (4a) | 3, 4 |
| Repair before the meta after a cut; `--no-download` needs HTTP in tests (4a Task 15) | 4, 9, 10 |
| Two rows on test builds (4a) | 12 |
| Engines up to 1.6 and exit code 11; a restart nobody is told of; finished steps still offered; an old failure page (4a reviews) | 8 |
| Words per reason, weekly instead of at every login (4a Task 9) | 7 |
| Unpack time of `caramos-artwork` (2c Task 2) | 4, 12 |
| Edited icons are overwritten; ISOs before 1.5.4 have other Tela files (2c) | 2, 13 |
| `patch: waiting for` files (2b Task 13, 2d) | 2, 9 |
| The two extra rules and the conditions of the lists (2d Task 12) | 5 |
| Two-desktop computers and the edition (2b Task 4) | 1, 5 |
| `caramos-business` 0.4.3 first | 1, 15 |
| A service somebody switched off: the packages leave it alone (2c Task 10) | nothing to do; 13 row 1 looks |
| A deleted `/etc` file comes back once (2c Task 9, 2d Task 7) | not changed: dpkg cannot tell "deleted" from "never had"; in the guide of 14 |
| Mint's edited `mint-artwork.gschema.override` and texts | not reinstalled: `zz_caramos` wins and Mint's next update brings them |
| zram is only recommended now | not brought back by `--no-install-recommends`; 13 row 1 compares `zramctl` |
| "Cinnamon Dynamic Wallpaper" on computers in use | the handover neither removes nor changes it (2d decision 1) |
| A second version of a package must be able to give a patch name back (2b Task 12, I3) | before the first `caramos-desktop` after 1.7.0, so before Task 11; owned by 2b, checked in Task 11's PR |

## Cần anh quyết

Các mục dưới đây đã làm theo phương án tôi khuyên, để không ai phải chờ. Anh chọn khác thì sửa theo cột cuối. Hai mục cuối phải có câu trả lời của anh thì mới đi tiếp được.

| Việc | Các cách | Đã chọn, vì sao | Nếu anh chọn khác |
|---|---|---|---|
| **1. Người dùng đã gỡ một app có sẵn của Mint** (Thunderbird, Lịch…). | **A.** App đó không quay lại; máy nhận đủ các gói CaramOS, chỉ thiếu gói tổng. **B.** Cài đủ như máy mới, app đã gỡ quay lại. | **A.** Gỡ app là lựa chọn của người dùng. Đổi lại, sau này CaramOS thêm một gói mới qua gói tổng thì máy đó không tự nhận. | **B:** bớt vài dòng ở việc 1, và phải bỏ yêu cầu "app đã gỡ không quay lại". |
| **2. Ba trường hợp cần người dùng giúp** (ổ đầy, nguồn cập nhật bị tắt, gói bị khóa phiên bản) thì nhắc thế nào? | **A.** Một thông báo nhỏ, nhiều nhất mỗi tuần một lần. **B.** Mở Trung tâm cập nhật mỗi lần đăng nhập, như hiện nay. | **A.** Có người cố ý khóa phiên bản, ngày nào cũng mở cửa sổ thì phiền. | **B:** bỏ một phần của việc 7. |
| **3. Dừng khẩn lúc máy đang cài dở.** | **A.** Máy đã cài dở thì làm cho xong. **B.** Dừng luôn tại chỗ. | **A.** Dừng ở giữa thì máy nửa cũ nửa mới, khó sửa hơn cả hai. | **B:** bỏ một điều kiện ở việc 1, thêm test cho máy nửa cũ nửa mới. |
| **4. Khi nào thì nới từ 5% lên 25%, rồi 100%?** | **A.** Đủ 3 ngày **và** đủ số máy đã chuyển xong (10 rồi 40), có ít nhất một máy Xfce. **B.** Chỉ cần đủ 3 ngày. | **A.** Theo số đếm ngày 19/12, cả nước có 267 máy mỗi ngày. 5% là khoảng 13 máy, Xfce chừng một máy, nên 3 ngày có khi chưa nói lên điều gì. | **B:** sửa một dòng ở việc 15. |
| **5. Phân vùng khởi động (/boot) quá đầy** thì nói gì với người dùng? | **A.** Mời bấm "Nhờ hỗ trợ". **B.** Hướng dẫn người dùng tự xóa kernel cũ. | **A.** Máy đã tự xóa kernel cũ trước rồi. Xóa nhầm tiếp thì có thể không khởi động được. | **B:** thêm một mục trong bài hướng dẫn. |
| **6. Máy tình nguyện.** Cần một máy Cinnamon, một máy Xfce, một máy yếu 2–4 GB và một phòng máy, cộng máy của anh. | Anh hoặc đội hỗ trợ mời. | Chưa mời ai. Bài hướng dẫn cho người tình nguyện đã có ở việc 14. | Không có máy Xfce tình nguyện thì nấc 5% gần như chưa thử Xfce. |
| **7. Phát hành.** Đưa bước chuyển vào nhánh chính, tải lên PPA, mở 5%, 25%, 100%, và đăng thông báo cho máy tắt nguồn cập nhật. | Từng lần một, tôi hỏi anh. | Chưa làm việc nào. | — |

## Coverage

| Spec | Tasks |
|---|---|
| Design 4.5: download first; the start without network | 2, 3, 4 |
| — step 1 (done, seeded) | 9, 11 |
| — step 2 (row, disk, edition) | 1, 4 |
| — step 3 (install, adoption, reinstall, manual marks) | 1, 2, 9, 10 |
| — step 4 (leftovers, schemas, dconf) | 5, 9 |
| — step 5 (accounts, marker), 4.3 | 6, 9 |
| — pending and its codes; manual run; superseded | 1, 7, 8, 9, 10 |
| — order of release; 4.9, 4.10 | 12, 15 |
| — after the handover | 16 |
| Section 8, Q4, points 1 to 4 | 2; 7, 14; 9 and 13 (HO-22); 15, 16 |
| A1, HO-17, OTA-01, 02 | 10, 13 |
| A2, HO-15, 16, RUN-02..08, 13, 14 | 1, 6, 9, 13 |
| A3, MINT-01..06, ID-05 | 13 |
| A7, HO-27, PERF-02, 03 | 4, 12, 13, 15 |
| A8, LAB-01..03, 05 | 13, 15 |
| A11, HO-14, HO-13, HO-02 | 9, 10, 12, 13 |
| A12, HO-04, 05, 30, ROL-07, 11 | 1, 10, 13 |
| A13, REP-01 | 3, 13, 15 |
| A14, REL-02, 03 | 15 |
| HO-01, 24, 25 | 4, 5, 10, 12 |
| HO-03, 19, 26, 29 | 9 to 11, 13 |
| HO-06..11 | 1, 2, 7, 10, 13 |
| HO-08b | 14, 15 |
| HO-12, DEF-04 | 9, 10, 12, 13 |
| HO-18, 20..23, 28, DEF-03, BOOT-01..03, 05, APP-02..05, REG | 13 |

**Needs a VM:** 12, 13. **Needs a release or test uploads:** 11 (1.7.0 is out), 12 and 13 (test PPA), 15. **Needs 1.6.0 on the branch:** 13 rows 5 and 6, and every Xfce computer in 15. **Needs the owner:** the merge of 11, all of 15, step 3 of 16.
