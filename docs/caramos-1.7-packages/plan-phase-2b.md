# CaramOS 1.7 packages, phase 2b (shared machinery): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each in its own worktree.

**Tóm tắt cho anh.** Phần 2a đã xong phần móng. Phần 2b làm bộ máy mà mọi gói CaramOS dùng chung, để phần 2c và 2d chỉ còn việc bỏ nội dung vào. Có 13 việc, mỗi việc một PR vào `caramos-1.7-packages`:

- **Nhận lại file cũ:** trên máy đang dùng, nhiều file trong `/etc` do các bản cập nhật trước ghi ra. File nào còn nguyên như CaramOS từng ghi thì gói thay bằng bản mới. File nào người dùng đã sửa thì giữ nguyên và ghi một dòng log.
- **Chặn cài nhầm bản:** gói của bản Cinnamon không cài được lên máy Xfce hay MATE, và ngược lại.
- **Sửa file của gói khác, như Cinnamon:** bản gốc của Mint được cất riêng. Mint cập nhật Cinnamon thì bản vá tự áp lại; không áp được thì dùng bản gốc, máy vẫn chạy. Gỡ gói CaramOS thì file của Mint về lại như cũ; riêng file còn ở một dạng vá cũ mà gói chưa nhận ra thì phải đợi Mint cập nhật lần sau. Mất điện ở bất kỳ lúc nào, file đó vẫn đọc được.
- **Bảng nhận dạng file cũ:** một công cụ chạy lại mọi bản cập nhật cũ, bắt đầu từ từng ISO đã phát hành, rồi ghi ra danh sách "file này CaramOS từng ghi những nội dung nào" và "cài đặt này từng có những giá trị mặc định nào".
- **Bộ chạy theo từng tài khoản:** lúc đăng nhập, nó chỉ sửa giá trị nào còn là mặc định cũ của CaramOS. Cái gì người dùng tự chọn thì để yên.

Các việc chia làm 4 luồng chạy cùng lúc, sau một việc chuẩn bị ngắn. Không việc nào tới máy người dùng, và không việc nào cần VM. Hai việc cần anh xem ở mục "Cần anh quyết" cuối file; tôi đã chọn sẵn phương án và làm theo, chỉ bước đọc ISO cũ từ SourceForge là chờ anh đồng ý (anh đồng ý chiều 23/12/2026).

**Goal:** the shared maintainer-script and per-user machinery that 2c and 2d call: adoption of old files by checksum, the edition guard, divert + trigger patches, generated checksum and old-default tables, and the per-user step runner.

**Architecture:** one build tool, `packages/caramos-desktop/tools/maintscripts.py`, joins small declarations, one file per area of work (`debian/<binary>.d/`), and inlines shell libraries (`lib/*.sh`) into the maintainer scripts after `dh_installdeb`, because a preinst runs before its own package is unpacked and cannot source a shipped file. A generator in `tools/build/adoption/` replays every released caramos-ota over seeds taken from every released ISO, in Docker, and writes the tables. A Python runner in `caramos-settings-common`, started from `Xsession.d/97caramos-user-steps`, applies per-user steps.

**Tech Stack:** POSIX sh (dash), debhelper-compat 13, dpkg/fakeroot/strace (the harness of phase 1), Python 3.12 stdlib (`unittest`), `patch`, `dconf`/`xfconf` command line tools, Docker (`ubuntu:24.04`) with `unsquashfs`, `xorriso`, `nbdkit`/`nbdfuse`, GitHub Actions.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1 (edition check), 4.1.1 (originals put back), 4.2, 4.3, 4.4, 4.5 (steps 3 and 4), 6 phase 2 item 2, 7, 9; `docs/caramos-1.7-packages/qa.md` 2.6, 3.2, TC-MS-01..06, 08..11, 15, 16, TC-RUN-01, 09, 10, 15 (the parts a unit test can cover); `research/inventory.md`, `research/takeover-paths.txt`, `research/phase-2-notes.md` 1, 2, 5, 12.

## Global Constraints

Copied from the spec and from the phase 2 rules; binding.

- **Nothing reaches users' machines before 1.7.0** (design 6). 2b changes only `caramos-desktop` (installed on no machine), build tools and CI. No upload, no tag, no change on `main`, no VM.
- **Maintainer scripts** take every path through `$DPKG_ROOT` (design 4.2, A6) and never call `apt`, `apt-get` or `apt-mark`, nor contain these words (TC-MS-14). dpkg and debconf ask nothing: "Every dpkg call keeps `--force-confdef --force-confold`. Adoption never depends on answering a prompt" (4.5).
- **Files of other packages** (4.4, 22/12): code of another package changes only through a diversion that this package holds; what it does not hold, it never touches. (Its originals and one known line are put back by Task 3, by checksum.) Diversions are made at `configure` and undone in the prerm and the postrm. A package never ships a file at a path it diverts. A kill at any moment leaves every such file readable.
- **Adoption** (4.5): "the preinst renames a file whose checksum is in that file's list of known CaramOS versions to `<file>.caramos-adopt`. The postinst deletes it once the new file is in place. `postrm abort-install/abort-upgrade` renames it back"; an unknown checksum: "It stays, a log line records it, and the new file goes to `.dpkg-dist`."
- **Patches** (4.4): "divert + trigger in `caramos-settings-cinnamon`, with one patch file per Cinnamon series"; "the trigger builds the patched file at the original path from it, and uses the untouched copy when the patch does not apply." Changes that need each other are applied together or not at all.
- **The runner** (4.3): "It never runs `dconf update` in a session"; "Nothing is written into a home folder as root"; "an up-to-date login does not start Python (A7)"; it "never switches an existing CaramOS account to a new look".
- **caramos-ota** never depends on `caramos-desktop`, and no file path or command name is shipped by both (4.1.2, 4.1.4). 2b edits no file under `packages/caramos-ota/`.
- **Not tied to noble** (G3, TC-PKG-12): no path, package name or new code names the release; no code reads the Ubuntu codename.
- **Builds** like Launchpad: no network, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8` (qa 2.6).
- **Decisions while working** (owner, 22/12): where one option is clearly better, take it, go on, and list it under "Cần anh quyết" as already applied (the options, the one taken, why, what changes if the owner picks another). Anything about security or a third party is built and tested against a mock or local server only; the real connection is a separate later step, after the owner agrees. Never stop the flow to ask.
- **Branches:** one worktree per stream; every task is a branch from the latest `caramos-1.7-packages` and one PR into it, never stacked on an unmerged branch. The controller pushes, opens and merges PRs, when every check is green. PR bodies start with a Vietnamese summary.
- **Commits:** prefix `[build]`, `[config]` or `[docs]`; each ends with `Co-Authored-By: Claude Code <noreply@anthropic.com>`. No session links.
- **Files of other streams are read-only** ("Parallel streams"). A change needed there goes to that stream's owner through the controller.
- **Secrets:** nothing committed holds `/etc/shadow`, `/etc/gshadow`, `/etc/machine-id`, ssh host keys, `NetworkManager/system-connections`, `/etc/veyon/keys` or passphrases. Extracted ISO data is untrusted: a new empty folder per image, read with `python3 -I`.
- **Disk:** the host has about 40 GB free (22/12) and shares it: at most 10 GB of temporary data per task, deleted at the end.
- **Test commands:** `make -C packages/caramos-desktop test` (builds, then all of `tests/`); one file: `cd packages/caramos-desktop && CARAMOS_DESKTOP_DEBS=dist CARAMOS_OTA_DEB=$(ls $PWD/dist/ota/*.deb) python3 -B -m unittest discover -s tests -p 'test_x.py' -v` after one `make test`; generator: `python3 -B -m unittest discover -s tools/build/tests -t tools/build -p 'test_adoption*' -v`. Never `make -C packages/caramos-ota test` (it starts a VM).

## Review Focus

1. **A power cut at any moment of an install, an upgrade or a removal.** Every file of another package that CaramOS replaces stays readable, and installing again (or removing again) ends clean (Task 5 `test_killed_anywhere`, Task 13 `test_killed_anywhere` and `test_damaged_diverted_file`, Task 2 `test_killed_after_preinst`).
2. **A 1.x machine where the path is already changed:** Cinnamon files patched in place by migrations, in older forms too, and `LOCAL` diversions made by migrations. The library never patches twice, never deletes what it does not hold, and gives Mint's own file back on a purge (Task 13 `test_known_1x_form_is_undone_first`, Task 5 `test_local_diversion_taken_over`, `test_foreign_diversion_changes_nothing`).
3. **A step that hangs or fails at every login.** The login goes on, and after three tries the step is given up (Task 10 `test_hanging_step_given_up`).
4. **An old home, or a wrong clock:** a `/home` kept from an earlier install, a machine whose clock says 1970. Whatever class the account gets, no value the user chose changes, and no account is converted twice (Task 10 `test_wrong_clock_changes_no_choice`, `test_converted_once_with_a_wrong_clock`).
5. **A conversion cut in the middle of its first login.** The next login does not overwrite the saved Mint settings with half-reset ones, and a second conversion never relies on the first one's copy (Task 11 `test_second_run_keeps_first_backup`, `test_backup_of_another_conversion`).

## Facts checked on 22/12/2026

| Fact | Value | Used by |
|---|---|---|
| Migrations on the branch | 105: 94 timestamped, 11 `v1_0_*` | Tasks 7, 8 |
| Released ISOs | 32 images of 26 releases (26 Cinnamon from 1.0.1 to 1.5.4, 6 Xfce from 1.4.0), 100.2 GB in all; 1.6.x has none yet | Tasks 6, 9 |
| ISOs on this machine | 1.5.4 Cinnamon and Xfce, and Mint 22.3 Cinnamon and Xfce, in the main checkout's root (read-only) | Tasks 6–8 |
| The other 30 ISOs | only on SourceForge (`https://downloads.sourceforge.net/project/caramos/v<V>/CaramOS-<V>-<edition>-amd64.iso`), 94 GB, 60–900 KB/s from here, HTTP ranges work | Task 9 |
| Bytes really needed | 25 MB read from the local 1.5.4 Cinnamon image for a path list close to Task 6's (128K blocks); 46 MB fetched from 1.0.1 (1M blocks) through `nbdkit curl` in 13 minutes, when the trial was stopped shortly before its end. So an estimate of 1–2 GB for all 30 | Tasks 6, 9 |
| Released caramos-ota versions | 64 on the PPA (1.0.5 to 1.5.4.12); git has every one from 1.0.10 on. 1.0.5–1.0.9 are gone from Launchpad and git | Task 7 |
| `MigrationRunner(context=…).run(current_version=…, target_version=…)` | same signature in every tree from 1.0.10 to today | Task 7 |
| A replay | the 1.5.4 seed + the branch's pending migrations ran in a plain `ubuntu:24.04` container in under 2 s. The reviewer replayed 46 chains over 45 release trees (Cinnamon, from tags): no mixed update path gave a content that "each release" and "straight to the newest" lack | Task 7 |
| File triggers | `interest-noawait <target>` does **not** fire for a diverted file; the diverted name and the folder do | Task 13 |
| `dpkg-divert`, `dpkg-query` in a maintainer script | follow `DPKG_ROOT`/`DPKG_ADMINDIR`, which dpkg sets; also `dpkg-query --control-show <pkg> md5sums` | Tasks 2–5, 13 |
| dpkg killed after a preinst | the package is half-installed and dpkg keeps **none** of its scripts, so a purge then runs no postrm: what the preinst did stays for ever | Task 5 (why no diversion is made in a preinst) |
| `prerm remove` | not called for a package that is unpacked but not configured; `postrm` is | Tasks 5, 13 |
| `patch --batch` alone | reverses an already patched file and exits 0; with `--forward` it exits 1 and changes nothing. It writes its output file even when it fails | Task 13 |
| `dconf update` | reads every file of `local.d`, `*.dpkg-dist` and `*.dpkg-old` included, and the last name wins | Task 2 |
| `dconf dump /` | prints the system database's values too. Only the user's: `DCONF_PROFILE=<file with the line "user-db:user">` | Tasks 7, 10, 11 |
| `LOCAL` diversions left by migrations | 5 paths, all with the suffix `.distrib`: `whiskermenu.desktop`, `docklike.desktop`, `systray.desktop`, `mint-remove-application`, `goa.monitor` | Tasks 5, 13, 2c, 2d |
| The 1.5.4 Cinnamon files under the survey's patches and its three known older forms | all six files that 1.5.4 has patched in place come back to Mint's bytes, checked against dpkg's record; without the older forms the lunar pair and the tray applet wait for the next update | Task 13, 2d |
| `$$` in a subshell | is the script's number, not the subshell's: a kill of `$$` lets the subshell run on | Tasks 1, 13 |
| A file written and renamed without a sync | "can come back from a power cut as an empty file" (caramos-ota's `save_ledger`, on ext4) | Tasks 1, 5, 10, 11, 13 |
| `patch`, `python3`, `dconf-cli`, `libglib2.0-bin` | installed on both 1.5.4 ISOs | Tasks 1, 10, 13 |

The library of S5 was written as a throw-away prototype from this text and run in the fake root with the real files of the 1.5.4 and Mint 22.3 ISOs (review round 1): one 1.x Xfce machine and one 1.x Cinnamon machine through install, owner updates, upgrade, removal and purge, with dpkg, the script and the subshell in it killed before every single `mv`, `cp`, `rm`, `ln`, `patch` and `dpkg-divert` in turn (re-review round 1: 288 kill points on the Xfce machine, 312 on the Cinnamon one, over install, owner update, upgrade, removal and purge; no finding). What it taught is in the text.

## Parallel streams

| Stream | Tasks | Owns (no other stream edits these) | Waits for |
|---|---|---|---|
| **P, preparation** | 1 | `packages/caramos-desktop/{Makefile,README.md,debian/rules,debian/control,debian/*.lintian-overrides,debian/caramos-settings-common.d/10-seed.postinst}`, `tools/maintscripts.py`, `lib/common.sh`, `tests/{harness,fakepkg,dpkg_root_lint,test_harness,test_dpkg_root_lint,test_maintscripts,test_fakeroot_install,test_seed_in_fakeroot,test_package_rules}.py`, `.github/workflows/pr-checks.yml` | nothing |
| **A, files under `/etc`** | 2, 3 | `lib/{adopt,originals}.sh`, `tests/{test_adopt,test_originals}.py` | Task 1 |
| **B, guard, diversions, patches** | 4, 5, 13 | `lib/{edition,divert,patches}.sh`, `tests/{test_edition_guard,test_divert,test_patches}.py`, `tools/build/piuparts-base.sh`, `tools/build/README.md` | Task 1 |
| **C, generator** | 6, 7, 8, 9 | `tools/build/adoption/**`, `tools/build/tests/test_adoption_*.py`, `packages/caramos-desktop/data/**`, `.github/workflows/adoption-tables.yml`, `docs/caramos-1.7-packages/research/takeover-paths.txt` | Tasks 6 and 7: nothing. Task 8: Task 1 merged. Task 9: 2d's Task 12 (every leftovers list), and the owner's OK |
| **D, runner** | 10, 11 | `payload/caramos-settings-common/etc/X11/Xsession.d/97caramos-user-steps`, `payload/caramos-settings-common/usr/lib/caramos/**`, `debian/caramos-settings-common.d/20-user-steps.*`, `tests/test_user_steps*.py` | Task 1 merged for its PR; the Python code can start at once |
| **F, finish** | 12 | `tests/test_machinery.py`, `docs/caramos-1.7-packages/{README.md,plan-phase-2.md,qa-runs/phase-2.md}`, the last pass on `packages/caramos-desktop/README.md` | Tasks 1–8, 10, 11, 13 |

Order: Task 1 and Task 6 start at once. When Task 1 is merged, A, B and D run together with C. Task 12 comes last; it does not wait for Task 9. Inside a stream the tasks run in the order of the table (Task 13 was cut out of Task 5 in review round 1 and keeps its own number, so that no other number moved). No stream reads another stream's code: what they share is fixed in the next section, and Task 1 commits a stub of every shell library (each function with its name and an empty body) and header-only tables, so that every package builds from the first day. The fixes of `tools/qa/` and of two rows of `takeover-paths.txt` (phase-2-notes 4 and 11) are done outside this plan, by another agent, and are merged before Task 7 reads that file; no stream touches `tools/qa/`.

## Shared interfaces (fixed here; 2c and 2d write against them)

Paths without a leading folder are under `packages/caramos-desktop/`. "Target path" means an absolute path on the installed system, written without `$DPKG_ROOT`; the functions add it.

**Changed in review round 1 (22/12/2026).** For whoever wrote against the first text (`484b6c4f`):

| First text | Now |
|---|---|
| `debian/<binary>.patches`, `debian/<binary>.originals`, whole scripts with a `#CARAMOS#` line | one file per area: `debian/<binary>.d/<NN>-<area>.<kind>` (S1). Scripts are fragments; there is no `#CARAMOS#` and no whole `debian/<binary>.postinst` any more |
| `debian/<binary>.install` with `payload/<binary>/* /` | nothing to write: the tool copies `payload/<binary>/` |
| `patches/<name>/<series>.patch`; a name only once | `patches/<name>/<series>/<file name of the target>.patch`; several lines with the same name are one group, all or none; `<file name>.1x-<id>.patch` for older forms on 1.x machines |
| — | new kinds: `hide`, `replace`, `line-back`, `depends`, `recommends`, `triggers`, `lintian-overrides`; a last column `local:.distrib` for paths that a migration diverted; `debian/copyright.d/`; `data/leftovers/` |
| `caramos_divert PATH SUFFIX`, `caramos_undivert`, called from own scripts | internal. Declare `hide` or `replace` instead. **A package never ships a file at a path it diverts;** the identity files are `replace` lines, and their links are made by the postinst, not by the unpack |
| `caramos_put_back PATH OWNER SUFFIX SHA256...`, owner `ucf` | the same call; an owner may be a list, `base-files\|mint-info-xfce`; no `ucf`. `/etc/default/grub` uses `line-back` (`caramos_line_back PATH OLD NEW`) |
| the log line `patch: waiting for <name>, …`, `divert: … by <package>, left alone` | same texts; new lines in S6 |
| the checksum table is read by 4b to delete leftovers | never. Deleting needs a line in `data/leftovers/` (S3) |
| `session.follow_*` for dconf and xfconf only | also `session.old_defaults` and `session.follow_file` (S9) |
| Task 5 held diversions and patches | Task 5: diversions, `hide`, `replace`. Task 13: patches |
| **Re-review, 22/12/2026** | no name of S1 changes. `replace` makes a **relative** link; the own file of a `replace` line keeps its path for good; an owner with alternatives is not allowed in `.patches`; the leftovers lists come as one task (2d's Task 12); S7 and S8 have an `id`; `caramos_settle` is new in S5; three new log lines in S6 |
| **Task 1, 22/12/2026** | nothing renamed or changed. New: `caramos_md5`, `caramos_sha256` and `$caramos_event` in S5, and S10 for whoever writes tests, with one note about triggers |
| **Task 2, 22/12/2026** | nothing renamed or changed. One log line in S6. Next to a file under `/etc/dconf/db/` or `/etc/skel/` no `.dpkg-dist` stays (S5) |
| **Task 5, 22/12/2026** | `caramos_undivert_all PATH SUFFIX OWNER LOCAL OURS...` (S5; the build tool writes the call). Three log lines in S6. Two rules for later versions of a `replace` line, below the table of S1 |
| **Task 12, the libraries, 23/12/2026** | nothing renamed. A later version may drop, split or rename the lines of a `.patches` name: `lib/patched.sh` keeps what is patched, in its order, in `/var/lib/caramos/patches/<binary>` (S5). Every `.replace` line whose own file the package ships has a row in `data/own-files.tsv`; when the line goes, the row stays and the own file ships in that version too, else the build stops (S2). One log line in S6 |
| **Task 12, the rest, 23/12/2026** | nothing renamed. The own file ships as long as its row is in `data/own-files.tsv`, not only one version longer (S1, S2). The manifest of the patches and the record have the md5 of each name's patches: other patches under the same lines go the same way as other lines (S5). On `disappear` the diversions go before the postrm fragments run (S2). One log line in S6. The stamp's `convert` line, from Task 11 (S8). A test's dpkg call that leaves a process running fails (S10) |

**S1. How content gets into a package.** An area is one task's share of a package. Its files are `debian/<binary>.d/<NN>-<area>.<kind>`, `<NN>` two digits, `<area>` `[a-z0-9-]+`; the tool reads them in the byte order of their names, so two tasks never edit the same file. Blank lines and lines that start with `#` are ignored, in every kind but the script fragments.

| To do this | Write this | What happens |
|---|---|---|
| Ship a file | `payload/<binary>/<target path>` | installed as it is, with its mode |
| Take over an old file in `/etc` | nothing more: ship the file at its old path | **every** regular file a package ships under `/etc` is adopted (Task 2): a content CaramOS once wrote is replaced, any other stays, with a log line |
| Patch another package's file | `<area>.patches`: `<name> <target path> <owner> [local:.distrib]`, and `patches/<name>/<series>/<file name>.patch` (`<series>`: major.minor of the owner's version, `6.6`) | the original moves to `<target path>.real` (or keeps the `.distrib` of the old local diversion), the patched file is rebuilt at every update of the owner (Task 13). Lines with the same `<name>` are applied together or not at all, and have one owner; list first the file the others call. `Depends: patch` and the triggers are added by the tool |
| Undo older forms of a patch on 1.x machines | next to the patch: `<file name>.1x-<id>.patch`, a diff from the owner's file to the form found | the file goes back to the owner's bytes, checked against dpkg's record, before it is patched (Task 13). Task 8 writes these diffs for every form it finds |
| Make another package's file disappear | `<area>.hide`: `<target path> <owner> [local:.distrib]` | moved to `<target path>.distrib`, nothing at its place, also after the owner's updates |
| Put an own file in the place of another package's | `<area>.replace`: `<target path> <owner> <path of the own file> [local:.distrib]`; ship the own file at a path of its own | the original moves to `<target path>.distrib` and gets its owner's content back (as with `originals`); the target path becomes a relative link to the own file (os-release(5) asks for one, so that the link also holds when the system is read from outside). If the own file does not exist, nothing changes. **The own file keeps its path in every later version:** dpkg removes the old one at the unpack, and the link would point to nothing until the package is configured |
| Put another package's original back | `<area>.originals`: `<target path> <owner>`, and the reference copies at `/usr/share/caramos/originals/<Mint release>/<target path>` | the postinst does it, so the drop-ins that replace the edit are in place first (Task 3) |
| Take back one line CaramOS wrote in a file that a person or the installer may have edited | `<area>.line-back`: `<target path>TAB<the line now>TAB<the line to write>` | on the first install only, when the file has exactly one such line (Task 3). `/etc/default/grub` |
| Fix a value in existing accounts | `payload/caramos-settings-common/usr/share/caramos/user-steps/<NNNN>-<scope>-<name>.py`, `<scope>` one of `all`, `cinnamon`, `xfce`; the number unique in the whole source | run once per account (Task 10). Every step ships in `caramos-settings-common`, also the Cinnamon and Xfce ones, so that a Cinnamon machine with Xfce added runs both |
| Own script code | `<area>.preinst`, `.postinst`, `.prerm`, `.postrm`: plain sh, `$1` and `$2` as dpkg gives them, no `#!` line | each fragment runs in a subshell of its own, so its variables and an `exit 0` stay inside; a failure fails the script. It may call the functions of S5. It does nothing for an argument it does not know: a package with a patch also gets `triggered` |
| A dependency | `<area>.depends`, `<area>.recommends`: one relation per line | joined into `${caramos:Depends}` and `${caramos:Recommends}`, which every stanza of `debian/control` holds. Only a new binary package or another field needs `debian/control` itself |
| A trigger, a lintian override | `<area>.triggers`, `<area>.lintian-overrides` | added to what debhelper wrote. The tool itself adds the override `package-uses-local-diversion`, with its reason, where a script takes over a local diversion |
| Vendored files | `debian/copyright.d/<NN>-<area>`: DEP-5 stanzas | appended to the `copyright` file of every binary; TC-PKG-07's check reads the built file |
| Tell the handover which old files to delete | `data/leftovers/<NN>-<area>.txt`: `<target path>` and a reason after two spaces and `#` | S3. All lists of 2c and 2d come in one task, 2d's Task 12, right after Task 8, which also runs `adoption_tables.py --write`: every listed path needs a row, and Task 9 must know the list before it reads 30 images. Whoever adds a path later runs `--write` in the same PR |

Example: `<owner>` may name alternatives where the owner depends on the edition: `mint-info-cinnamon|mint-info-xfce`; not in `.patches`, where the owner's version chooses the series. An owner that is not installed is fine: the line takes effect when it comes.

**Later versions of a `replace` line** (from Task 5). A package ships its own file **as long as its row is in `data/own-files.tsv`**, also after the line has gone: dpkg deletes a file that the new version lacks at the unpack, and the link goes only at `configure`, so in between, and as long as that fails, it would lead nowhere; and a computer that was off for weeks skips versions. The row goes, and the file with it, when no computer has a version with the line any more. The build checks it, a row for every such line (Task 12). An own file that a script makes, such as those in `/etc/caramos/identity`, has no row: dpkg never deletes it. A line that **moves from one of our packages to another** needs a new version of the receiving one after the giving one has let go; until then the receiving one logs that the path is already diverted.

**S2. `tools/maintscripts.py`** (Python, run by `debian/rules`; tree of a binary: `debian/<binary>/`):
- `payload BINARY...` in `execute_after_dh_install`: copies `payload/<binary>/`. `compose BINARY...` in `execute_after_dh_installdeb`: scripts, triggers, patch files, overrides, copyright, substvars. Run in the package folder. Exit 0; exit 2 with `<file>:<line>: <reason>` on a malformed line, a missing patch file, a target named twice in one binary, a group with two owners, a `.patches` owner with alternatives, a payload file at a target path, or an own file of `data/own-files.tsv` that this version has to ship and does not.
- `EDITIONS: dict[str, str]`: `caramos-desktop-cinnamon`, `caramos-settings-cinnamon` → `"Cinnamon"`; `caramos-desktop-xfce`, `caramos-settings-xfce` → `"Xfce"`; `caramos-settings-common`, `caramos-branding` → `"Cinnamon Xfce"`.
- `compose(package_dir: Path, binary: str, tree: Path, *, editions: str | None = None) -> dict[str, str]`: script name → text. `install(package_dir, binary, tree, *, editions=None) -> None` writes everything above into the tree.
- What each script runs, in this order:

| Script | `$1` | Runs |
|---|---|---|
| preinst | `install` | `caramos_edition_guard` |
| | `install`, `upgrade` | `caramos_adopt_preinst` per shipped `/etc` file |
| | any | the preinst fragments, then debhelper's part |
| postinst | `configure` | `caramos_adopt_postinst` per file |
| | `configure`, `abort-remove` | `caramos_patched_changed <every target of this version>` and `caramos_diversions_keep <the same>`, then `hide` and `replace` lines, then `caramos_put_back` of the `replace` originals |
| | `configure` | `originals`, `line-back`, the dconf flag (below) |
| | `configure`, `triggered`, `abort-remove`, `abort-deconfigure`, `abort-upgrade` | `caramos_patches_apply` |
| | any | the postinst fragments, then debhelper's part |
| prerm | any | debhelper's part, then the prerm fragments |
| | `remove` | `caramos_patched_withdraw`, `caramos_patches_release <name> <target>...` per name, then `caramos_undivert_all <target> <suffix> <owner> <local or empty> <patched, the own file, or empty>...`: every declared line, the last one first |
| postrm | any | debhelper's part |
| | `remove`, `purge`, `disappear` | the dconf flag, before the fragments: one of them takes it back when nothing is left to compile |
| | `disappear` | what the last row does, before the fragments: they find the paths given back, as on a purge after the removal |
| | any | the postrm fragments |
| | `remove`, `purge`, `disappear`, `abort-install`, `abort-upgrade` | `caramos_adopt_postrm` per file |
| | `remove`, `purge`, `abort-install`; `disappear` above | the temporary file of each `originals` and `line-back` target is deleted; the same three calls as in the prerm (again: dpkg skips the prerm of a package that was never configured, and of one whose files another package has taken, `disappear`) |

- The dconf flag: a package that ships files under `/etc/dconf/db/` writes caramos-ota's `/var/lib/caramos-ota/dconf-update-pending` on `configure`, and in the postrm on `remove`, `purge` and `disappear`, each time only when `/var/lib/caramos-ota` exists: after a purge of caramos-ota the folder is gone. No script ever runs `dconf update`.
- **No diversion is made in a preinst.** dpkg keeps no script of a package that dies there, so a purge would leave the diversion for ever. At `configure` the scripts are on disk, and nothing has to be rolled back when an unpack fails.

**S3. `data/known-checksums.tsv`** (written by stream C, read by the build tool and by Task 3; shipped as `/usr/share/caramos/adoption/known-checksums.tsv`): UTF-8, header lines start with `#`, then one line per known content, sorted by path, then checksum (byte order):
`<target path>TAB<sha256, 64 lower-case hex digits>TAB<sources, comma separated>`. A source is `iso:<release>-<edition>` or `ota:<release>`; readers use the first two columns only. **A symlink's row holds the sha256 of its target text** (`printf %s "$(readlink PATH)" | sha256sum`: no newline, the link is not followed); `/etc/xdg/caramos-xfce/xfce4/panel/default.xml` is one. Whoever compares takes a link's target text and a file's content. Only the handover compares links; adoption takes any link for the user's (Task 2). A content equal to what dpkg records for the owning package is never listed. The build tool adds the checksum of the shipped file itself.
**The table answers one question: did CaramOS write this content? It is never permission to delete.** Files such as `/etc/default/grub` are in it and must stay. What the handover (4b) may delete is a separate list, reviewed by hand: `data/leftovers/*.txt`, joined into `/usr/share/caramos/adoption/leftovers.txt`. 4b deletes a path only when it is in that list, its content is in the table, and no package owns it. It deletes links first, then files, then folders, the deepest first, so that no link is left pointing to nothing if the run is cut. A line that ends in `/` is a folder, removed only when empty. The paths of both editions are listed, because migrations wrote each edition's files on the other one too.

**S4. `data/old-defaults.json`** (written by stream C, read by the runner; shipped as `/usr/share/caramos/adoption/old-defaults.json`): only values that CaramOS set, never Mint's own defaults (Task 7). Keys sorted, lists sorted:
```json
{"schema": 1,
 "dconf": {"/org/cinnamon/panels-height": ["['1:48']"]},
 "xfconf": {"xfce4-panel": {"/panels/panel-1/size": [["int", "40"]]}},
 "spices": {"Cinnamenu@json": {"<key>": ["<value as JSON text>"]}},
 "ini": {".config/xfce4/panel/whiskermenu-1.rc": {"<section, or empty>": {"<key>": ["<value>"]}}},
 "files": {".config/fcitx5/profile": ["<sha256>"]}}
```
dconf values are the text `dconf read` prints. An xfconf array is `["array", [["int", "1"], ["int", "2"]]]`. File names are relative to the home folder.

**S5. Shell functions** (POSIX sh; every path argument is a target path). A fragment may call the first nine; the build tool writes the calls of the others, and refuses a fragment that calls one of them, or a `caramos_*` function that neither `lib/` nor the fragment has.

| Function | File | Meaning |
|---|---|---|
| `caramos_log MESSAGE` | `common.sh` | prints MESSAGE on stdout (apt keeps it in `/var/log/apt/term.log`), and sends it to the journal with `logger -t caramos-packages` when `$DPKG_ROOT` is empty |
| `caramos_real PATH` | `common.sh` | prints the path on disk, `$DPKG_ROOT` included; a symlink is followed inside the root |
| `caramos_copy FROM TO` | `common.sh` | both paths on disk: a copy with mode and owner under `TO.caramos-new`, put in place by `caramos_settle`. An old temporary file is removed first, never written through: after a kill it can be a link |
| `caramos_settle TEMPORARY FINAL` | `common.sh` | both paths on disk: `sync` the temporary file, rename it, `sync` the folder. **Every file the library writes gets its name this way** (copies, patched files, originals put back, a line taken back): without the sync a power cut can bring it back empty |
| `caramos_recorded_md5 OWNER PATH` | `common.sh` | prints the md5 dpkg records for PATH: the Conffiles entry, else the package's `md5sums`; OWNER may be `a\|b`; nothing when there is none |
| `caramos_md5 FILE`, `caramos_sha256 FILE` | `common.sh` | a path on disk: prints the checksum of its content |
| `caramos_fixed FILE` | `common.sh` | a path on disk: did a person make sure that it stays as it is (`chattr +i` or `+a` on it or its folder, or something mounted over it)? |
| `caramos_put_back PATH OWNER SUFFIX SHA256...` | `originals.sh` | Task 3 |
| `caramos_line_back PATH OLD NEW` | `originals.sh` | Task 3 |
| `caramos_edition_guard "EDITION..."` | `edition.sh` | Task 4; exits 1 unless an `EDITION` line of `/etc/linuxmint/info` names one of them, or the package `mint-info-<edition>` of one of them is there in any state but removed. Either one is enough |
| `caramos_adopt_preinst PATH SHA256...`, `caramos_adopt_postinst PATH SHA256`, `caramos_adopt_postrm PATH`, `caramos_adopt_shipped PATH` | `adopt.sh` | Task 2. Next to a file under `/etc/dconf/db/` or `/etc/skel/` no other version stays, because every file there is used, whatever its ending: dconf reads it, `useradd -m` copies it into a new home. What dpkg leaves (`.dpkg-dist`, `.dpkg-old`, `.dpkg-new`) goes to `/var/lib/caramos/set-aside/<path>` |
| `caramos_hide PATH OWNER LOCAL`, `caramos_replace PATH OWNER DESTINATION LOCAL`, `caramos_diversions_keep PATH...`, `caramos_undivert_all PATH SUFFIX OWNER LOCAL OURS...` | `divert.sh` | Task 5. LOCAL is `local` or empty. OURS is what of this package is at PATH: `patched` (`.patches`), the path of the own file (`.replace`), or empty (`.hide`); any other file there is a person's |
| `caramos_patches_apply` | `patches.sh` | Task 13 |
| `caramos_patches_release NAME PATH...` | `patched.sh` | Task 13 and 12. A removal gives the files of a name back, the last one first; when one of them has to stay patched, all of them do |
| `caramos_patched_changed PATH...`, `caramos_patched_withdraw` | `patched.sh` | Task 12. The record `/var/lib/caramos/patches/<binary>` holds the md5 of the rest, then `<name> <patched or upstream> <target> <suffix> <md5 of the name's patches>` for each file, in the order in which they are written; `patched` is recorded before the first file of the name is, `upstream` after the last one is its owner's again. A name whose lines or patches are not those of this version goes back whole, the last one first, before anything new is written. What has to stay waits, and nothing new is written over it. Without the record, or with one that is not whole, the files go back in dpkg's order, as before |

In every case this plan names the functions return 0, except the guard. An unexpected error (a rename that fails on a full or read-only disk) fails the script, so dpkg stops there and `dpkg --configure -a` or the next install finishes it; only `caramos_patches_apply` logs it instead and never stops dpkg.

**In a function that may be called in a condition every step needs its own `|| return`:** behind `||`, `&&`, `if` or `!` sh ignores `set -e` in the whole call, so a failed step goes unseen and the last one's success is reported.

`$caramos_event`, set at the top of every composed script, is the argument dpkg gave it (`configure`, `purge`...). Inside a function `$1` is the function's own, so a library that does something more on one event asks this variable (Task 2: `caramos_adopt_postrm` on `purge`).

**A helper that a library needs for itself gets a name with the library's own word in it** (`caramos_divert_pending`, `caramos_adopt_known`), never a general one. The build tool puts several libraries into one script, where the later of two functions with one name silently replaces the earlier; `test_no_function_defined_twice` turns red once both are merged, although each branch was green alone.

**S6. Log lines** (exact text; `<...>` replaced):
`adopt: took over <path>` · `adopt: kept user file <path>` · `adopt: put back <path>` · `adopt: set aside <path>` · `adopt: cannot read <path>` (the script fails) · `original: cannot read <path>` (the script fails) · `original: put back <path>` · `original: put back one line of <path>` · `original: kept user file <path>` · `original: no copy of <path> matches <md5>, left as it is` · `original: no record of <path>, left as it is` · `divert: <path> is already diverted by <package, or LOCAL>, left alone` · `divert: <own file> is missing, <path> stays as it is` · `divert: took over the local diversion of <path>` · `divert: <diverted file> is damaged, <path> stays as it is` · `divert: <path> cannot be changed, left alone`, also with the diverted name as the path · `divert: replaced <path>, which was not ours` · `divert: kept <path> as <name>` · `divert: <path> stays as it is, and <diverted file> next to it` · `patch: applied <name> (<series>)` · `patch: skipped <name>, using upstream` · `patch: waiting for <name>, <path> was edited before` · `patch: waiting for <name>, <diverted file> is damaged` · `patch: <name> failed, its files stay as they are` · `patch: <name> failed, using upstream` · `patch: <name> stays patched, <path> cannot be changed` · `patch: <name> stays patched, <diverted file> is a folder`.

**S7. `/var/lib/caramos/accounts.json`** (root, 0644; written by the handover in 4b and by the conversion in phase 3, only read in 2b):
```json
{
 "schema": 1,
 "id": "0f2c1d6e-6a0b-4d5e-9a57-0d3c8f3f9b11",
 "system": "handover",
 "recorded_at": "2027-01-10T08:00:00+07:00",
 "baseline": {"cinnamon": 4, "xfce": 4},
 "accounts": {"1000": {"user": "lan", "mode": "handover"}}
}
```
`id` is a new random UUID each time the file is made, on a line of its own as above (`json.dumps(..., indent=1)`), because the login snippet reads it in shell. It says *which* handover or conversion this is; nobody compares times for that. `recorded_at` is for people. The writer syncs the file before it renames it into place. `system` and `mode` are `handover` or `converted`. A missing `baseline` entry counts as 0. An entry whose `user` is not the account's name belongs to an earlier account with that uid and is ignored. The conversion writes the file **before** the CaramOS packages are configured: they seed the ledger, and an account that logs in between would be stamped as new and never converted.

**S8. The stamp**, `${XDG_STATE_HOME:-$HOME/.local/state}/caramos/user-steps`: one line per desktop, `<desktop> <number>[ <failed step> <tries>]`, for example `cinnamon 7` or `xfce 4 5 2`, and `accounts <id>`: the accounts.json this account has been through. `convert <id> <tries>` stands there while a conversion has been started and not finished, and stays after the last of three tries: the account was given up for that id (Task 11). For an account listed as `converted` that line is written only when its conversion is finished. The file is synced before it is renamed into place. The log is `user-steps.log` in the same folder, at most the last 200 lines.

**S9. A step** is a Python file with one function, `def run(session) -> None`. `session` has:
- `desktop`, `home: Path`, `user: str`, `uid: int`, `environ`, `log(message)`, `run(args, timeout=15) -> CompletedProcess`;
- `dconf_read(path) -> str`, `dconf_write(path, value)`, `dconf_reset(path)`;
- `xfconf_read(channel, property) -> list | None` (the form of S4), `xfconf_write(channel, property, type, value)`, `xfconf_reset(channel, property)`;
- `follow_dconf(path, *, look=True) -> bool` and `follow_xfconf(channel, property, *, look=True) -> bool`: resets the account's value, so the package's default applies, only while the value in force is an old CaramOS default (S4);
- `follow_file(relative: str, source: Path | None, *, look=True) -> bool`: replaces the file by `source` (or removes it) only while its content is an old CaramOS default;
- `old_defaults`: the lists themselves, for spices and ini files: `has_dconf(path, value)`, `has_xfconf(channel, property, value)`, `has_spice(uuid, key, value)`, `has_ini(file, section, key, value)`, `has_file(relative, sha256)`.

With `look=True` (the value belongs to the look) the `follow_*` functions change nothing in an account that uses a CaramOS Look (`~/.config/caramos/look/active.json` exists), so a Looks pick that equals an old default stays (TC-RUN-04). They return whether they changed something. A step raises to say "try again at the next login".

**S10. For tests** (`tests/harness.py`, `tests/fakepkg.py`; their functions are in Task 1). In addition to what Task 1 says:
- `harness.KILLED` (137) is the exit status of a dpkg call that `kill_at` or `fail_at="kill"` ended. A sweep over `kill_at` = 1, 2, … ends at the first call that returns something else. A kill reaches every subshell between the script and the command, also a `$( )`, a pipe or a `( )` inside a fragment.
- What a kill does not do: the other side of a pipe lives on, with its next command, and a command that sh does not run by its bare name is not counted (`find -exec`, `sh -c`, `command dpkg-divert`).
- A failure point that nothing in the call has is a `ValueError`: a `fail_at` or `kill_at` that does not exist, or a package of ours that nobody passed through `failpoints` (on an upgrade both versions, its `prerm upgrade` is the old one's). The owner of a patched file may go without; its update fires the trigger of ours.
- **A sweep asserts that at least one call was killed:** scripts that have failure points but run no counted command (a stub, a trigger that did not fire) end by themselves in the first round, just like a sweep that is through.
- **A script may leave nothing running.** `FakeRoot` waits for every process that holds one of the call's descriptors; one that closed them all, as a daemon does, fails the call five seconds later. A call that takes longer than 300 s is ended and fails (`CARAMOS_CALL_LIMIT`, in seconds, for a busy disk).
- On GitHub's runners dpkg has needrestart's hook. The harness takes its known lines out of stderr, but needrestart's own errors can still be there: no test asks for an empty stderr of a dpkg call.
- In `files` of `make_deb` and `composed_deb` a content is text or bytes, `("target",)` is a link, and `("text", 0o755)` a file with that mode instead of 0644.
- **dpkg never processes a trigger of a package with a missing dependency,** whatever `--force-depends` says, and it does not say so: the package stays `it`, and `--configure -a` ends with `triggers looping`. Every package with a patch depends on `patch`, and the real ones on much more. So `FakeRoot.dpkg` records the dependencies of the .debs it is given, as far as neither the root nor the command has them, as provided by a package without files (`caramos-qa-provider`). `FakeRoot.status` of such a name is `un`, not `""`, and the real package can still be installed later, as a new one.

**What 2c and 2d asked for, and where it is** (survey-2c 7.1, survey-2d 8a):

| Need | Answer |
|---|---|
| Ship files, adopt `/etc` files | S1; Task 2 |
| Originals of other packages; `/etc/default/grub` | `originals`, `replace` (its original is put back by itself); `line-back`, one line only, because dual-boot machines and typed boot parameters give contents that no table can know |
| The migrations' local diversions (five paths) | the column `local:.distrib`: the diversion changes hands, no file moves |
| Hide a file (`linuxmint.xml`, `goa.monitor`) | `hide` |
| Both files or neither (the lunar calendar) | lines with one name |
| Triggers that fire | written by the tool, on the diverted name. For a trigger of 2c's own (`/usr/share/icons`): `triggers` |
| Files already patched on 1.x, older forms | `<file name>.1x-<id>.patch`; Task 8 writes the diffs it can (it needs the owner's file of the same version, today Mint 22.3's) |
| How `patch` is called | Task 13; the daily CIN-01 check uses the same options |
| `Depends: patch` | added by the tool wherever there is a `.patches` file |
| One declaration file per area | S1 |
| `debian/control`, `debian/copyright` | `depends`, `recommends`, `copyright.d`; anything else in `debian/control` stays 2c's |
| One `zz_caramos.gschema.override` from fragments | **2c** writes the joining tool and its test and calls it in `debian/rules` after the `payload` step; 2d adds fragment files (split-2c-2d) |
| Checksums for `/etc/lightdm`, `/etc/systemd`, `/etc/firefox`, `/usr/local`, the greeter's css | Task 6 seeds them, `/var/lib/lightdm/.config` included |
| Removal of old files that moved (`/usr/local/*`, `99_caramos`, dconf `00`–`03`, `/etc/xdg/caramos-xfce`, `*.caramos-*-backup`) | 2c and 2d write `data/leftovers/`; **4b** deletes |
| The list of keys CaramOS sets, for the conversion | Task 11 reads it from what the packages ship |
| Units of other packages switched off, `policies.json` merged, tmpfiles for the greeter's css | **2c**, as script fragments |
| caramos-ota's dconf flag when a keyfile changes or goes | written by the tool (S2) |
| caramos-ota's Cinnamon trigger | **4a**, Task 11 of `plan-phase-4a-engine.md`, merged before 2d's patches |
| Cinnamenu 3.2 and 4.0 folders of older ISOs (phase-2-notes 5) | nobody: they stay where they are. Cinnamon loads the newest folder that fits it, and 2d ships that one at the same path |

---

### Task 1: The build tool, test fixtures and stubs (stream P, size M)

**Files:**
- Create: `packages/caramos-desktop/tools/maintscripts.py`, `lib/common.sh`, stubs `lib/{edition,adopt,originals,divert,patches}.sh`
- Create: `data/known-checksums.tsv` (header only), `data/old-defaults.json` (`schema` and five empty objects), `data/leftovers/README`
- Create: `payload/caramos-settings-common/usr/share/caramos/user-steps/user-only.dconf-profile` (one line: `user-db:user`), `debian/copyright.d/README`
- Create: `debian/caramos-settings-common.d/10-seed.postinst` (today's `debian/caramos-settings-common.postinst` as a fragment that acts on `configure` only and does nothing for any other argument, `triggered` included; today's script fails on those; the old file goes), `debian/caramos-settings-xfce.d/10-base.depends` (`xfconf`)
- Create: `tests/fakepkg.py`, `tests/test_maintscripts.py`
- Modify: `debian/rules`, `debian/control`, `debian/caramos-settings-common.lintian-overrides`, `tests/{harness,dpkg_root_lint,test_harness,test_dpkg_root_lint,test_fakeroot_install,test_seed_in_fakeroot,test_package_rules}.py`, `README.md`, `.github/workflows/pr-checks.yml`

**Interfaces:**
- Consumes: S1–S6.
- Produces: `tools/maintscripts.py` as in S2; the functions of `lib/common.sh` (S5) complete, the others as stubs (`name() { :; }`).
- `debian/rules` gains `execute_after_dh_install:` (`payload`) and `execute_after_dh_installdeb:` (`compose`), both for `$(shell dh_listpackages)`. `debian/control`: `Build-Depends: debhelper-compat (= 13), python3:any`; every binary's `Depends` ends in `${caramos:Depends}` and every binary has `Recommends: ${caramos:Recommends}` (the tool always defines both, empty or not); `caramos-settings-common` depends on `python3, dconf-cli`. `caramos-settings-common` loses its `empty-binary-package` override. The tables and the joined leftovers go to `/usr/share/caramos/adoption/` in `caramos-settings-common` (the tool's `payload` step).
- The tool inlines only the library files whose functions a script uses (with what those use), without comment lines and blank lines. It appends to `DEBIAN/triggers`, never replaces it.
- `tests/fakepkg.py`:
  - `make_deb(folder, name, files=None, *, version="1", depends="", **scripts) -> Path`: moved from `test_package_rules.py`, which imports it; regular files under `etc/` become conffiles; `triggers` and `conffiles` are 0644; `md5sums` is written, as debhelper does; every fake gets `/usr/share/doc/<name>/copyright`, because dpkg removes a package whose only files another package also has;
  - `composed_deb(folder, name, files=None, *, version="1", checksums=None, areas=None, patch_files=None, editions="Cinnamon Xfce") -> Path`: a fake package whose scripts come from the real tool and the real `lib/`. `checksums: dict[str, list[str]]` becomes its table; `areas: dict[str, str]` maps `20-x.patches`, `20-x.postinst`... to text; `patch_files: dict[str, str]` maps `<name>/<series>/<file>.patch` to text;
  - `failpoints(deb, folder) -> Path`: the same package with failure points that act only when a variable says so: `QA_FAIL_AT=preinst` (its last command exits 1), `kill` (its last command is `kill -9 "$PPID"`), `postinst` (exits 1 before anything else on `configure`), and one more payload file, `usr/share/caramos-qa/<package>`, for `unpack`; `QA_KILL_AT=<n>`: `mv`, `cp`, `rm`, `ln`, `patch` and each `dpkg-divert --add` or `--remove` count, and before the n-th runs, dpkg, the script **and the process that would run it** are killed: `read -r me _ < /proc/self/stat; kill -9 "$PPID" "$$" "$me"`. The patch code works in a subshell, where `$$` is the parent's number: without the third one the subshell runs on and the test proves nothing. No released script contains a failure point.
- `harness.FakeRoot`: `UNATTENDED = ("--force-confdef", "--force-confold")`; `write(path, content, mode=0o644)` and `read(path)` with target paths; `diversions() -> dict[str, tuple[str, str]]` (path → new name, package); `mint(edition="Cinnamon")` writes Mint 22.3's `/etc/linuxmint/info` with that `EDITION`; `dpkg(..., fail_at="unpack")` first installs a fake package that owns `usr/share/caramos-qa/<package>`, so that dpkg stops in the middle of the unpack with a file conflict, and purges it afterwards; `dpkg(..., kill_at=n)`. The open-file limit of `few_file_descriptors` now holds for untraced calls too: without it one dpkg call takes seconds.
- `dpkg_root_lint.py` treats the arguments of `caramos_*` functions like those of the dpkg tools (they are target paths) and reads the fragments of `debian/*.d/`.
- `pr-checks.yml`: `desktop-scripts` also installs `patch dconf-cli dconf-gsettings-backend libglib2.0-bin dbus xfconf libxfconf-0-3`; `qa-tools` also `squashfs-tools xorriso` (Task 6's tests).

- [ ] **Step 1: Write the failing tests.**
  - `test_maintscripts.py`: `test_two_areas_joined_in_order` (`20-a.patches` and `30-b.patches` → both in the manifest, in that order; an error in the second names `debian/p.d/30-b.patches:1:`); `test_order_of_events` (the table of S2, one check per row, on the text of the four scripts); `test_fragment_runs_in_its_own_shell` (a fragment that sets a variable and calls `exit 0` → the next fragment still runs and does not see it; one that fails → the script fails); `test_seed_fragment_ignores_triggered` (`caramos-settings-common`'s postinst with `triggered` → exit 0, no ledger written); `test_debhelper_part_kept` (a unit file in the payload with `dh_installsystemd` → its snippet is in the postinst after the fragments, in the prerm before them); `test_only_used_libraries_inlined`; `test_no_comment_lines_of_libraries`; `test_every_etc_file_is_adopted` (table `{"/etc/a": [X]}`, shipped `/etc/a` and `/etc/b` → the call for `/etc/a` holds X and the shipped file's sha256, the call for `/etc/b` the shipped one alone); `test_triggers_on_the_diverted_name` (`.real`, and `.distrib` for a `local:.distrib` line), next to a line of `20-a.triggers`; `test_bad_lines_exit_2` (two columns, unknown patch folder, a target in two kinds, a group with two owners, `a|b` in a `.patches` line, a payload file at a `replace` target); `test_depends_joined` (`patch` and `xfconf` in the built `Depends`, once each); `test_copyright_joined`; `test_local_diversion_override_written`.
  - On the real packages: `test_built_scripts_parse` (`sh -n` on every script of the six debs) and `test_built_scripts_are_rooted` (`find_unrooted_paths` finds nothing in them, nor in `lib/*.sh`).
  - `test_harness.py`: `test_failpoints_need_the_variable`, `test_fail_at_preinst`, `test_fail_at_unpack` (exit status not 0, `trying to overwrite` in stderr, the blocker is gone afterwards), `test_fail_at_postinst` (status `iF`), `test_kill` (dpkg ends by SIGKILL, the package is half-installed), `test_kill_at_counts` (a postinst with three `mv`: `kill_at=2` → one file moved); `test_kill_at_reaches_a_subshell` (the same three in `( ... )` → one file moved, not three).
  - `lib/common.sh`, in `test_maintscripts.py`: `test_recorded_md5` (a conffile, a `md5sums` file, `a|b` with only `b` installed, an unknown path → empty); `test_real_follows_symlink_inside_root` (`/etc/linuxmint/info` → `/etc/caramos/identity/info` gives the file under the fake root, not the host's); `test_copy_never_writes_through_a_link` (an old `x.caramos-new` that links to another file → that file is unchanged); `test_synced_before_the_name` (with `sync` and `mv` as recording stand-ins in the PATH: file, rename, folder, in this order, for `caramos_copy`, and no `mv` of a `.caramos-*` file in `lib/*.sh` outside `caramos_settle`).
  - The existing install tests: the six packages go into two fake roots, one per edition, each after `root.mint(<edition>)`; `test_seed_in_fakeroot.py` calls `root.mint()` first. Task 4's guard then changes no test here. `test_package_rules.py`: PKG-07 reads the copyright file inside each deb.
- [ ] **Step 2: Run and see them fail.** `make -C packages/caramos-desktop test` → import errors for `fakepkg` and `maintscripts`.
- [ ] **Step 3: Implement** the tool, the fixtures, the stubs, `debian/*`, the workflow lines. In `README.md`, a section "How content gets into a package" with the table of S1.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass; commit, then `make -C packages/caramos-desktop lp-build` → six debs, lintian clean (a new warning is fixed, or overridden with its reason).
- [ ] **Step 5: Commit.** `[build] caramos-desktop: maintainer scripts composed at build time from one file per area, fixtures and stubs for phase 2b`.

### Task 2: Adoption of old files under `/etc` (stream A, size M; TC-MS-01..06)

**Files:**
- Modify: `lib/adopt.sh`
- Create: `tests/test_adopt.py`

**Interfaces:**
- Consumes: `composed_deb`, `failpoints`, `FakeRoot` (Task 1); `caramos_log`.
- `caramos_adopt_preinst PATH SHA256...`: does nothing when nothing is at PATH, or when dpkg has an md5 for PATH from an installed version of this package: dpkg handles its own conffile. (`newconffile` is no record yet. After a power cut it can stand there for good: then the content that the installed postinst names counts as a listed checksum. When a person deleted such a file, the empty note `/var/lib/caramos/deleted<PATH>` tells the postinst to delete it again, but not under `--force-confmiss`.) With a record of another package, one of ours before the file moved or a removed one, dpkg compares the file with that: it stays where it is, and is logged as kept when it differs. A regular file with a listed checksum: `mv -f` to `PATH.caramos-adopt`, log `adopt: took over`. Any other content, a link included: log `adopt: kept user file`. The tool calls it for **every** `/etc` file a package ships, so a path the table does not know gets its log line too.
- `caramos_adopt_postinst PATH SHA256` (SHA256: the content that the package ships; what dpkg records of it does not count, because a cut can leave `newconffile` there): removes `PATH.caramos-adopt`; if PATH is missing, renames it back instead. The new file gets the old one's owner and mode, without the bits that let others change it, and is synced first. For a PATH under `/etc/dconf/db/` or `/etc/skel/` it then moves `PATH.dpkg-dist`, `PATH.dpkg-old` and `PATH.dpkg-new` to `/var/lib/caramos/set-aside/<PATH>.dpkg-…` (log `adopt: set aside`): dconf reads every file of the folder, so the package's copy next to a file the administrator edited would win over the edit. `useradd -m` copies every file of the skeleton into a new home.
- `caramos_adopt_shipped PATH`: for a fragment, in the postinst at `configure`: prints the SHA256 that `caramos_adopt_postinst` got for PATH, nothing for a path that the package does not ship. `35-input-method` and `40-session` tell with it whether the file at PATH is the package's own, which goes when a person had deleted it on 1.x. While dpkg has no record of such a file, its line stays in their list for the next version, which dpkg would let put the file there again.
- `caramos_adopt_postrm PATH`: on every event it is called for, renames `PATH.caramos-adopt` back when PATH is missing (log `adopt: put back`), else removes it; on `purge` it also removes the set-aside copies of PATH.
- After a killed run dpkg calls the preinst as `upgrade`, not `install`, so the functions do not look at `$1` for that.

- [ ] **Step 1: Write the failing tests** (`composed_deb` fakes in a traced `FakeRoot`, `UNATTENDED` unless said; old content `old`, package content `new`, table `{"/etc/t.conf": [sha256(old)]}`):
  - `test_ms01_unowned_file_outside_etc`: `/usr/share/caramos/x` with the package's content first → status `ii`, `dpkg -S` names the package, same bytes, no `adopt:` line.
  - `test_ms02_known_checksum`: → the file is `new`; no `t.conf.dpkg-dist`, no `t.conf.caramos-adopt`; stdout has `adopt: took over /etc/t.conf` and no `*** t.conf`. The same without `UNATTENDED`, stdin closed: same result.
  - `test_ms03_user_file`: content `mine` → the file stays `mine`, `t.conf.dpkg-dist` is `new`, stdout has exactly one `adopt: kept user file /etc/t.conf`. Upgrade to version 2: still `mine`, no second line.
  - `test_ms03_path_without_history`: the same with an empty table → the same log line.
  - `test_ms04_fail_at_preinst`: exit status not 0, the file is `old`, no `.caramos-adopt`.
  - `test_ms05_fail_at_unpack`: the same, and stdout has `adopt: put back /etc/t.conf`; then `--configure -a` exits 0 and a new install ends `ii` with `new`.
  - `test_ms06_fail_at_postinst`: status `iF`; `--configure -a` → `ii`, `new`, no `.caramos-adopt`.
  - `test_killed_after_preinst` (Review Focus 1): after `fail_at="kill"` the old content is in `.caramos-adopt`; `--configure -a` exits 0; a new install ends `ii` with `new` and no `.caramos-adopt`.
  - `test_removed_before_configure`: `--unpack`, then `--remove` → the file is `old` again.
  - `test_upgrade_that_adds_the_file`: version 1 without `/etc/t.conf`, version 2 with it, `old` on disk → adopted as in MS-02.
  - `test_reinstall_after_remove`: remove (status `rc`), then install version 2 → `new2`, no `adopt:` line.
  - `test_symlink_left_alone`: `/etc/t.conf` → `/etc/other` → `/etc/other` unchanged, no `.caramos-adopt`, the `kept user file` line.
  - `test_dconf_edit_stays_in_force`: a keyfile of the package under `/etc/dconf/db/local.d/` edited by hand, then an upgrade with new content; `dconf compile` over the folder → the edited value; no `.dpkg-dist` in the folder; the new version is under `/var/lib/caramos/set-aside/`; the log line.
  - `test_purge_leaves_nothing`: `leftovers()` is empty.
  - `test_every_taken_over_file_has_history`: every regular file under `/etc` in the six real debs that `research/takeover-paths.txt` lists has a row in `data/known-checksums.tsv` (nothing to check today; it keeps 2c and 2d honest. That the list itself is complete is Task 7's check).
- [ ] **Step 2: Run and see them fail** (`-p 'test_adopt.py'`): MS-02, 03, 05 and the kill case fail with the stub.
- [ ] **Step 3: Implement** `lib/adopt.sh`.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: adopt old /etc files by checksum (TC-MS-01..06)`.

### Task 3: Putting other packages' originals back (stream A, size S; the shared part of TC-MS-18)

2c uses this in `caramos-branding` (identity files, `99_linuxmint.conf`, `50_linuxmint.cfg`, one line of `/etc/default/grub`) and in `caramos-settings-common` (zram), so it is written once here.

**Files:**
- Modify: `lib/originals.sh`
- Create: `tests/test_originals.py`

**Interfaces:**
- `caramos_put_back PATH OWNER SUFFIX SHA256...`; the file on disk is `PATH`, or `PATH` + SUFFIX when SUFFIX is not `-`:
  1. no file: nothing to do. `caramos_recorded_md5 OWNER PATH` empty: log `original: no record of`. A regular file whose md5 equals the record: nothing to do;
  2. SUFFIX `-` and either not a regular file or a checksum that is not listed: log `original: kept user file`. A diverted original (SUFFIX not `-`) needs no listed checksum: nobody reads it (4.1.1);
  3. the first file `/usr/share/caramos/originals/*/PATH` whose md5 is the record replaces it (mode of the old file, `caramos_settle`): log `original: put back`; none: `original: no copy of`.
- Lines of `.originals` give calls with SUFFIX `-` and the checksums of S3; every `.replace` line gives one with `.distrib`.
- `caramos_line_back PATH OLD NEW`: PATH is a regular file with exactly one line equal to OLD → that line becomes NEW, everything else stays byte for byte (`caramos_settle`), log `original: put back one line of`. Otherwise nothing. The tool calls it only when the package is configured for the first time (`$2` empty), so a line a person writes later is theirs.

- [ ] **Step 1: Write the failing tests** (a fake owner package with the conffile `/etc/o.conf` = `mint`; `composed_deb` with the area line `/etc/o.conf owner`, a reference copy `mint` under `originals/22.3/`, one `other` under `originals/22.4/`, and its own drop-in `/etc/o.conf.d/99_zz.conf`):
  - `test_known_content_put_back`: disk holds a listed CaramOS content → afterwards the bytes are `mint` and the md5 equals the owner's Conffiles entry; then the owner's version 2 with a new conffile installs **without** `UNATTENDED`, stdin closed → exit 0 and no question.
  - `test_drop_in_is_there_first`: after `fail_at="postinst"` the drop-in is in place and `/etc/o.conf` still has the CaramOS content; after `--configure -a` it is `mint`.
  - `test_user_content_kept` (exact log line), `test_link_kept` (`/etc/o.conf` is a link → unchanged, the same line), `test_already_original_is_silent`, `test_no_matching_copy_left` (the owner records another md5 → the file is unchanged, the log line has that md5, exit 0).
  - `test_owner_with_alternatives`: the line says `mint-info-cinnamon|mint-info-xfce`, only the second is installed → put back.
  - `test_line_back` on the texts of `/etc/default/grub`: the 1.5.4 file → md5 `2dd326fda84206926add7d39ebbf6c24` (Mint 22.3's, what ucf records); the same with `GRUB_TIMEOUT=10` → `b5a62cb14febe19b7194cbadb196d14e`; with `nomodeset` in `GRUB_CMDLINE_LINUX` → only that one line differs from before; a file without the line, or with it twice → unchanged. The NEW line holds quotes, backquotes and `$`, and comes out byte for byte.
  - `test_line_back_only_once`: the person writes the old line again, version 2 is installed → it stays.
  - `test_reinstall_changes_nothing`: installing the package again leaves the inode as it was.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: put another package's original, or one line of a file, back (shared part of TC-MS-18)`.

### Task 4: Edition guard (stream B, size S; TC-MS-11)

**Files:**
- Modify: `lib/edition.sh`, `tools/build/piuparts-base.sh`, `tools/build/README.md`
- Create: `tests/test_edition_guard.py`

**Interfaces:**
- `caramos_edition_guard "Cinnamon Xfce"` reads `EDITION=` of `$(caramos_real /etc/linuxmint/info)`, with or without quotes. A listed edition in any `EDITION` line is enough, and so is its package `mint-info-cinnamon` or `mint-info-xfce` in any state but `config-files` and `not-installed` (`dpkg-query -W -f '${db:Status-Status}'`; the name is `mint-info-` and the edition in lower case): an Xfce machine with Cinnamon added has a file that says Cinnamon, and only the package still tells (as built, 23/12/2026; before, the package counted only without a value in the file). Neither: exit 1 with, on stderr, `<package>: this package is for Linux Mint <Cinnamon or Xfce>; /etc/linuxmint/info says EDITION="<value>". Nothing was changed.`, or, when the file names nothing, `<package>: this package is for Linux Mint <Cinnamon or Xfce>; /etc/linuxmint/info names no edition, and no mint-info package of it is installed. Nothing was changed.`
- Decision: the guard runs for `install`, not for `upgrade`. On a machine that already has the package, refusing an update would leave dpkg half-done on an unattended machine (anti-goal of design 2). And caramos-ota's identity writer names the first desktop it finds, Cinnamon before Xfce, so an Xfce machine with Cinnamon added says `EDITION="Cinnamon"` after an update.
- `mint-meta-core` depends on the virtual package `mint-info`, which several editions provide, so the piuparts edition bases install `mint-info-<edition>` by name.

- [ ] **Step 1: Write the failing tests:**
  - `test_ms11_mate_refused`, for each of the six real debs alone, after `root.mint("MATE")`: exit status not 0; stderr has `EDITION="MATE"` and the package's name; status `""` or `un`/`in`; `leftovers()` holds only the info file; `diversions()` is empty.
  - `test_other_edition_refused`: `caramos-settings-cinnamon` on `Xfce`, and the reverse. `test_right_edition_installs`: common and branding on both, the edition packages on their own.
  - `test_edition_from_the_installed_package`: `mint-info-xfce` is installed and the file is gone, or has no `EDITION` line → Xfce, common and branding install, Cinnamon is refused; with a file that says `MATE` too.
  - `test_nothing_tells_refused`: no file and no such package, or one removed but not purged → the second message; `test_unquoted_edition` (`EDITION=Cinnamon` is accepted).
  - `test_info_diverted_by_branding`: `/etc/linuxmint/info` is a symlink to `/etc/caramos/identity/info` in the fake root (`Xfce`) → `caramos-settings-xfce` installs.
  - `test_upgrade_never_refused`: installed on `Cinnamon`, `EDITION` changed to `MATE`, version 2 → `ii`.
- [ ] **Step 2: Run and see them fail. Step 3: Implement**, and add `mint-info-${edition}` to the two package lists of `piuparts-base.sh` (install and `dpkg-query -W`), with a line in `tools/build/README.md`. The cache key of `desktop-piuparts.yml` already contains the script's hash, so new bases are built.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass; in the PR, `desktop-piuparts` is green for both editions (it proves the guard on a real Mint base).
- [ ] **Step 5: Commit.** `[build] caramos-desktop: every package refuses the wrong Mint edition (TC-MS-11)`.

### Task 5: Diversions: `hide`, `replace`, and the old local ones (stream B, size M; part of TC-MS-10 and TC-MS-20)

**Files:**
- Modify: `lib/divert.sh`
- Create: `tests/test_divert.py`

**Interfaces:**
- `caramos_divert PATH SUFFIX OWNER LOCAL` (internal; Task 13 uses it too) → 0 when this package diverts PATH to `PATH`+SUFFIX afterwards, else 1:
  1. it does already: nothing to do, unless the diverted file is missing while PATH is a regular file that a package lists: a removal was cut, and PATH is the original again, so it is copied as in 4;
  2. a `LOCAL` diversion to exactly `PATH`+SUFFIX, and LOCAL is `local`: the diversion changes hands, `--local --no-rename --remove`, then `--package <this> --no-rename --add`. No file moves. It logs `divert: took over the local diversion of <path>`, because an administrator's own diversion of one of the declared paths looks the same. Without `local` in the declaration it is an administrator's own (`.distrib` is also dpkg-divert's default name) and is left alone;
  3. any other diversion of PATH, or a local one to another name: log `divert: … left alone`, return 1, change nothing;
  4. none: copy PATH to `PATH`+SUFFIX (`caramos_copy`), then `dpkg-divert --package <this> --divert PATH+SUFFIX --no-rename --add PATH`. PATH keeps its content until the caller renames something over it. A file already at `PATH`+SUFFIX (a cut run) is kept only when its md5 is the owner's record and PATH's is not; otherwise PATH's content wins.
  In 1, 2 and 4, a `PATH.dpkg-new` that waits there (the owner's new conffile, unpacked and not yet configured) moves to `PATH`+SUFFIX`.dpkg-new`, where dpkg then looks for it, and so do the owner's `PATH.dpkg-dist` and `PATH.dpkg-old`; `caramos_undivert` moves them back the same way. Else the owner would keep its old content until its next update, and the file would stay for ever.
- `caramos_undivert PATH`: only a diversion of this package. Rename the diverted file over PATH, `sync` the folder, then `--no-rename --remove`. Exception: PATH is a regular file, and the diverted one is **damaged**: empty while PATH is not, or neither what dpkg recorded nor the same as PATH. Then a power cut took it; PATH stays, the damaged file goes, log `divert: … is damaged`. If there is no diverted file, PATH is removed only when it is a link or no package lists it (`dpkg-query -S` under `LC_ALL=C`, without its `diversion by` lines); else it is the original that a cut run already put back. `caramos_undivert_all PATH SUFFIX OWNER...` takes the declared lines, the last one first, so that a file is never left calling another that has already gone back; they stand in the script itself, because the package's files may be gone. For a target without any diversion it cleans up after a cut run: a file at `PATH`+SUFFIX with the owner's md5, while PATH has not, goes back to PATH; one that equals PATH is deleted; anything else is not ours and stays. The three temporary names (`.caramos-new`, `.caramos-out`, `.caramos-orig`) of PATH and of `PATH`+SUFFIX are deleted by name, never by a pattern: migrations left backups called `*.caramos-*-backup`. Then it undoes every other diversion of this package, read from `dpkg-divert --list` under `LC_ALL=C` (what an older version declared). `caramos_diversions_keep PATH...` does it for every one that is not named: what a newer version no longer declares.
- **As built** (the sweeps and the review, 22/12/2026), where it differs from the text above: a file at `PATH`+SUFFIX with the owner's md5 counts as the original only in a line with `local:.distrib`; elsewhere it is a person's copy. What is not ours and has to give way goes to `.dpkg-old` next to it, with a log line. "Damaged" is asked only for a patched file; when a person's file stands at the path and the diverted one was changed too, both stay. A conffile (`/etc`), a link and a file that no package lists keep both names until the diversion is gone: without the diverted name dpkg would take a conffile for deleted and ask. `caramos_undivert_all` cleans up a path without a diversion only on `remove`. A target that a person fixed (`caramos_fixed`) is left alone. `caramos_divert` returns 2 when a command failed.
- `caramos_hide PATH OWNER LOCAL`: `caramos_divert` to `.distrib`, and only when that returned 0, remove PATH. `caramos_replace PATH OWNER DESTINATION LOCAL`: DESTINATION must exist (else log `divert: … is missing`, nothing changes); `caramos_divert` to `.distrib`; then a relative link to DESTINATION (`realpath -m -s --relative-to`) under a temporary name, renamed over PATH. Both also work when PATH is missing (a deleted `/etc/issue.net`): the diversion is recorded, there is nothing to copy, and after a removal the path is missing again. When the owner then changes that conffile, dpkg asks the same question as without our package, and with `--force-confdef --force-confold` it asks nothing.
- For 2c: the identity files are five `replace` lines with DESTINATION `/etc/caramos/identity/<name>`; its preinst fragment writes those files from the current content, and its postinst fragment runs caramos-ota's writer, which finds the diversions and refreshes them. `mint-remove-application` is a `replace` line with `local:.distrib`.

- [ ] **Step 1: Write the failing tests** (a fake owner with `/usr/share/x/a.conf`, `/usr/bin/tool` and the conffile `/etc/id`):
  - `test_hide`: gone after the install; still gone after the owner's update, whose file is at `.distrib`; back, with the new content, after a removal.
  - `test_hide_missing_file`: the owner is installed but the file is gone (migrations deleted `linuxmint.xml` on 1.x machines) → the diversion is recorded all the same, the owner's update goes to `.distrib`; `--purge` exits 0 before and after that update, and after it the file is there.
  - `test_replace`: the target is a relative link to the own file (`/usr/lib/x` → `../../etc/y`), readable from outside the root; the owner's update asks nothing (no `UNATTENDED`, stdin closed) and changes only `.distrib`; `/etc/id` was edited before the install → `.distrib` has the owner's content (a reference copy ships); after a removal the target is the owner's file, not a link.
  - `test_replace_missing_file`: the owner is installed and its conffile `/etc/id` was deleted → the link and the diversion are there; the owner's update with `UNATTENDED` ends 0 and leaves the link; after a purge there is no `/etc/id`, no diversion, and only `/etc/id.dpkg-dist`, which dpkg leaves without our package too.
  - `test_replace_without_own_file`: the log line, no diversion.
  - `test_ms20_every_moment`: `replace` of five files, `fail_at` `preinst`, `unpack` and `postinst`, on a 1.x-like and on a Mint-like root → each target reads as a file with content every time.
  - `test_local_diversion_taken_over` (Review Focus 2): a `--local --rename` diversion to `.distrib` with an old wrapper at the path, for a `hide` and for a `replace` line → the diversions belong to the package, `.distrib` is byte for byte what it was, one `took over` line per path; after a removal the owner's file is back and no diversion is left. The same without `local:.distrib` in the line → log line, nothing changed.
  - `test_foreign_diversion_changes_nothing`: another fake package diverts the path to `.other` and ships its own file there → log line, both files unchanged, exit 0, also after a removal.
  - `test_stale_diverted_file`: an old `a.conf.distrib` with other content and no diversion → afterwards `.distrib` is what the target was.
  - `test_conffile_that_waits`: the owner's version 2 is `--unpack`ed with a new `/etc/id`, our package is configured first, then `--configure -a` → `.distrib` is the new content, no `.dpkg-new` anywhere, the md5 equals dpkg's record; the same when our package is purged while the conffile waits.
  - `test_removed_before_configure`: version 2 `--unpack`ed over version 1, then `--purge` → no diversion, the owner's files back.
  - `test_line_dropped_in_the_next_version`: undone at the upgrade. `test_owner_not_installed`: installs; the owner installed later goes to `.distrib`.
  - `test_killed_anywhere` (Review Focus 1): one `hide`, one `replace` and one local diversion; for `kill_at` = 1, 2, … until dpkg ends by itself, for an install, an upgrade and a removal: right after the kill the `replace` target reads as a file with content; then `--configure -a` and the same command again end in the right state with no `.caramos-*` file; and, from a copy taken right after the kill, `--purge` leaves no diversion of the package, no `.distrib` and no `.caramos-*` file, and the owner's files at their places (a local diversion that was not taken over yet stays as it was); and after a cut removal or purge, installing again and then purging does the same.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass, with no write outside the fake root.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: hide or replace another package's file, undone on removal, old local diversions taken over`.

### Task 13: Patches that survive updates (stream B, after Task 5, size L; TC-MS-08, 09, 10)

**Files:**
- Modify: `lib/patches.sh`
- Create: `tests/test_patches.py`

**Interfaces:**
- The manifest the build tool installs, `/usr/share/caramos/patches/<binary>/manifest`, one line per target in the order of the areas: `<name>TAB<target path>TAB<owner>TAB<suffix>TAB<local or empty>TAB<md5 of the name's patches>` (the last column since Task 12); the patches next to it as `<name>/<series>/<file name>.patch` and `<file name>.1x-<id>.patch`.
- `caramos_patches_apply`, for each name (a group of one or more targets), in a subshell whose failure is logged and goes no further:
  1. `caramos_divert` each target. **A target this package does not hold afterwards is never touched,** and its group is not patched;
  2. no diverted file (the owner is not installed): remove the target, the group is not patched, no log line;
  3. a diverted file whose md5 is not `caramos_recorded_md5` was edited before the packages came. Try to undo the known forms: each `<file name>.patch` and `<file name>.1x-*.patch` of the group with `-R`; the result counts only when its md5 is the record. If that works for every edited file of the group, the clean files replace the diverted ones, in the **reverse** order of the lines; if not, nothing is written: every target of the group stays what it is, log `patch: waiting for <name>, <path> was edited before`. When the diverted file is damaged (as in Task 5: empty, or neither recorded nor the same as the target), the line says `<diverted file> is damaged` instead: a power cut took it, and copying it over the target would leave a desktop without its panel. The owner's next update brings clean files;
  4. try the owner's own series (major.minor of `${Version}` without epoch), then the older ones, newest first by version (`6.10` after `6.6`): every target of the group is patched into a temporary file with `patch --batch --forward --fuzz=0 --silent --reject-file=- --output=<tmp> <diverted file> <patch>`. The first series in which all of them apply wins: `caramos_settle` them into place in the order of the lines, log `patch: applied <name> (<series>)`;
  5. no series fits: every target is a copy of its diverted file, put into place in the **reverse** order, log `patch: skipped <name>, using upstream`. So at no moment does a file call something the other one lacks.
  Targets keep the mode of the diverted file. `patch` writes its output even when it fails: only an exit status 0 counts, and no `.rej`, `.orig` or `.caramos-*` file stays. A subshell in a `||` list ignores `set -e`; take its status in a statement of its own.
- For 2d: all seven changes of `cinnamon_patches` ship in one PR, after 4a's Task 11. A 1.x machine whose form nobody knows keeps the patched file also after a purge (TC-MS-10, TC-PKG-09), until the owner's next update or 4b's reinstall.

- [ ] **Step 1: Write the failing tests** (a fake `cinnamon-common` `6.6.4+zena` with `/usr/share/cinnamon/js/a.js`, 30 lines, and the pair `b.js`, `c.js`; a `composed_deb` with the patch `big-icons` on `a.js` and the group `clock` on `b.js` and `c.js`, series `6.6`):
  - `test_ms08_owner_update_is_patched_again`: after the install the three files are diverted to `.real` by the package, the targets are patched, `.real` has the recorded md5. Upgrade the owner to `6.6.9+zena`, which adds a line at the top: the targets have the new line and the patch, stdout has `patch: applied big-icons (6.6)`.
  - `test_both_upgraded_in_one_run`, in both orders on the command line (the cause of ticket H-1268) → patched from the new files.
  - `test_ms09_patch_does_not_fit`: the owner's new version changes a context line of `a.js` → `a.js` equals `.real` byte for byte, `patch: skipped big-icons, using upstream`, dpkg exits 0, both packages `ii`; `clock` is still applied.
  - `test_group_all_or_none`: a new version breaks only `b.js` → `b.js` and `c.js` are both the owner's, one log line for `clock`.
  - `test_ms10_remove_and_purge`: no diversion, the targets are the owner's files, no `.real`; after a purge `leftovers()` holds only the owner's files. Repeated for a package removed while a patch was skipped, and for one that was `--unpack`ed over an older version and purged before it was configured.
  - `test_known_1x_form_is_undone_first` (Review Focus 2): `a.js` on disk is the patched file itself, `b.js` an older form with its `.1x-red.patch`, `c.js` today's form → `.real` of all three is the owner's file, the targets are patched, and a purge right away gives the owner's bytes.
  - `test_unknown_form_waits`: one line of `b.js` edited by hand → `b.js` and `c.js` stay byte for byte as they were, `patch: waiting for clock, …/b.js was edited before`; `a.js` is patched. After the owner's next update everything is patched.
  - `test_damaged_diverted_file` (Review Focus 1): after an install, `b.js.real` is emptied, and in a second case cut to 100 bytes; version 2 of the package is installed, and from a copy the package is purged → `b.js` and `c.js` keep their content each time, the log names the damaged file, no `.real` after the purge; the owner's next update heals both.
  - `test_patch_over_local_diversion`: a target with a migration's local diversion to `.distrib` and an old copy at the path, declared `local:.distrib` → the target is patched from `.distrib`, `.distrib` unchanged, the trigger fires at the owner's update.
  - `test_patch_over_foreign_diversion_changes_nothing`: the path is diverted by another package, or locally without the declaration → target, diverted file and `dpkg-divert --list` as before, exit 0.
  - `test_stale_real_file`: an old `a.js.real` with other content and no diversion → ignored, the target is patched from the owner's file.
  - `test_series_by_version`: owner `6.8.0`, series `6.6` and `6.10` present, unchanged context → `(6.6)`; owner `6.10.1` → `(6.10)`.
  - `test_owner_not_installed`; `test_dropped_patch_is_undone`; `test_mode_kept` (0755); `test_fail_at_postinst_then_configure`.
  - `test_killed_anywhere` (Review Focus 1), as in Task 5, for an install over edited files, an owner's update, an update that no longer fits, a removal and a purge: after each kill, and after a straight purge from there, every target has content, and never the patched `c.js` next to a `b.js` without the function it calls.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass, with no write outside the fake root.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: patches on diverted files, applied again by a trigger, by group (TC-MS-08..10)`.

### Task 6: Seeds from released ISOs (stream C, size M)

A seed is the small part of a released image that migrations read or CaramOS wrote. It is what makes the replay possible without 100 GB of ISOs.

**Files:**
- Create: `tools/build/adoption/{__init__.py,iso_seed.py,seed_pack.py,README.md}`, `tools/build/adoption/range/{Dockerfile,extract.sh}`, `tools/build/adoption/iso-seeds.tar.xz`
- Create: `tools/build/tests/test_adoption_seed.py`

**Interfaces:**
- `SEED_DIRS`: `/etc/{dconf,skel,xdg,apt/sources.list.d,apt/keyrings,X11/Xsession.d,default,profile.d,lightdm,firefox,systemd,linuxmint,caramos-app-center}`, `/usr/local/{bin,sbin,libexec,share/applications,share/dbus-1}`, `/usr/share/{glib-2.0/schemas,applications,nemo/actions,cinnamon-background-properties}`, `/usr/share/xfce4/panel/plugins`, `/var/lib/lightdm/.config`, the four patched applets under `/usr/share/cinnamon/applets/`. `BULK`: `/usr/share/{icons,themes,fonts,backgrounds,plymouth,ubiquity-slideshow}`, where dpkg overwrites whatever is there; never extracted, unless a path below them is named by a migration or in `data/leftovers/`. `DENIED`: the paths of "Secrets" above, and `/etc/passwd`, `/etc/group`; an allowed folder never brings them in.
- `seed_paths(trees: list[Path]) -> list[str]`: `SEED_DIRS`; every path of `research/takeover-paths.txt` outside `BULK`; every path of `data/leftovers/`, wherever it lies; `/usr/bin/caramos-theme-apply`; caramos-ota's `migrations.json` and `state.json`; and every absolute file path written as a string literal in the migrations of any released tree (`ast`), so that a migration never skips its work only because the seed lacks a file.
- `extract(image: Path, out: Path, paths: list[str]) -> None`: LBA of `/casper/filesystem.squashfs` from `xorriso -find … -exec report_lba`, then `unsquashfs -no-xattrs -offset <LBA*2048>`, without copying the squashfs.
- `extract_remote(url: str, out: Path, paths: list[str]) -> int`: the same in the container of `range/` (`nbdkit curl` + `nbdfuse`, `--device /dev/fuse --cap-add SYS_ADMIN`); returns the bytes fetched. Only Task 9 calls it with a SourceForge address.
- `Seed` (JSON in the pack's `index.json`, one per `<release>-<edition>`; the two Mint originals are `mint22.3-cinnamon` and `mint22.3-xfce`): `release`, `edition`, `iso_bytes`, `source` (`local` or the URL), `fetched_bytes`, `files: {path: {sha256, mode, owner, recorded_md5}}`, `links: {path: target}`, `dirs` (folders named by a literal that exist in the image; the replay creates them empty), `packages: {name: version}` from the image's dpkg status. A file over 1 MiB, and any `.png`, `.jpg` or `.gresource`, keeps its checksum only. `owner` and `recorded_md5` are dpkg's when a package owns the file.
- `unlisted(caramos: Path, mint: Path) -> list[str]`: the files of a CaramOS image that no package owns and that the Mint image of the same edition does not have, or that differ in size or time from Mint's, minus takeover-paths.txt, minus `tools/build/adoption/ignored-paths.txt` (`<path or folder/>TAB<reason>`). It needs only the two listings (`unsquashfs -lls`) and dpkg's `info/*.list`.
- `seed_pack.py`: `add(pack, seed, tree)`, `load(pack) -> dict[str, Seed]`, `unpack(pack, key, out) -> list[str]` (the files the pack holds only a checksum of; for each it writes a stand-in, the one line `caramos-seed-stand-in <sha256>`, never an empty file: some real files are empty): one `tar.xz` holding `index.json` and `blobs/<sha256>`, written in a fixed order with fixed times, so the same seeds give the same bytes. A seed goes into the pack only when its extraction ended with status 0, and the pack is written under a temporary name, synced and renamed: a cut download never becomes a seed. Measured on both 1.5.4 editions: 1.2 MB; 34 seeds are expected at 3–6 MB. Over 10 MB: stop and trim `SEED_DIRS`.
- CLI: `python3 -I tools/build/adoption/iso_seed.py add --iso FILE --release V --edition E`, `... fetch --release V --edition E [--base-url URL]`, `... unlisted --iso FILE --mint FILE`.

- [ ] **Step 1: Write the failing tests** (a small ISO made in the test with `mksquashfs` and `xorriso`): `test_extract_listed_paths_only`; `test_denied_paths_never_extracted` (`etc/shadow`, `etc/veyon/keys/x` in the image → in neither the tree nor the index); `test_literals_become_seed_paths` (a fake migration with `Path("/usr/share/x/y.conf")` → listed); `test_links_and_dirs_recorded`; `test_recorded_md5` (a fake `md5sums` and Conffiles entry); `test_unlisted_reports_an_unowned_file`; `test_pack_is_reproducible` (two runs, same bytes); `test_pack_deduplicates`; `test_stand_in_names_its_original`. `test_remote_equals_local` serves the ISO from a local HTTP server with `Range` support written in the test and compares both trees; it needs Docker and network for the image, so it runs only with `CARAMOS_RANGE_TEST=1`, and once by hand here.
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: Run** the tests, then add the four local images (CaramOS 1.5.4 and Mint 22.3, both editions, read-only in the main checkout). `unlisted` on both editions: each path goes into `takeover-paths.txt` with its writer, or into `ignored-paths.txt` with a reason; the list goes into the PR. Check `test_remote_equals_local` with the real 1.5.4 Cinnamon ISO behind the local server: the trees are equal, and the bytes fetched are written in the README. `python3 -I` a listing of the pack: no denied path, no user name, no key.
- [ ] **Step 5: Commit.** `[build] Adoption seeds: the small part of a released ISO that migrations touch, with the 1.5.4 and Mint 22.3 images`.

### Task 7: Replay of every release over a seed (stream C, size L)

**Files:**
- Create: `tools/build/adoption/{releases.py,replay.py,replay_inside.py,observe.py,Dockerfile}`, `tools/build/adoption/releases.json`
- Create: `tools/build/tests/test_adoption_replay.py`

**Interfaces:**
- `releases.json`: `[{"version": "1.3.4", "commit": "<sha>"}]` in version order. `releases.py --write` makes it from git: every version of `packages/caramos-ota/debian/changelog` in the history of `HEAD`, at its `ota-*` or `v*` tag when there is one, else the commit that first set the version and, when the migrations differ, also the last commit that kept it. 1.0.5–1.0.9 cannot be had any more; the README says so.
- The image: `ubuntu:24.04` with `python3 dconf-cli dconf-gsettings-backend libglib2.0-bin dbus xfconf libxfconf-0-3 gettext patch`; a replay runs with `--network none`, as root inside the container, on the container's own file system. `apt-get`, `apt`, `apt-mark`, `systemctl`, `loginctl`, `update-grub`, `update-initramfs`, `gtk-update-icon-cache` are stubs that log and exit 0; `/var/lib/dpkg/status` is rewritten from the seed's package list; an account `qa` (uid 1000, home from the seed's `/etc/skel`, `caramos-theme-apply` run once) and the system account `lightdm` exist; for Cinnamon, `~/.config/cinnamon/spices/<uuid>/` files are made from the seed's `settings-schema.json` defaults, as Cinnamon does.
- Two chains per CaramOS seed: **each** (every later release in order, then the branch's tree) and **jump** (the branch's tree at once). At each release its package files are copied by its `debian/install` and its own `MigrationRunner(...).run(current_version=..., target_version=...)` runs. The state is recorded after the seed and after each release. The two Mint seeds are observed once, without a replay.
- **What changed is found, not looked up.** Before and after each release, `changed_paths()` compares every file under `/etc`, `/usr`, `/boot/grub` and `/var/lib/lightdm` (size, time, then checksum). Each changed or new path is one of: in `takeover-paths.txt`; a path of the release's own package (`debian/install`); a file that the seed says a package owns (a **form**, for Task 8); in `ignored-paths.txt` with a reason. Anything else is `unlisted` and fails the run with the path and the migration.
- `observe.py`: `checksum(path) -> str`, the one way a content gets into a state: a link as S3 says; a file that is a stand-in gives the sha256 written in it, which is its original's in the seed's index, also when a migration copied it elsewhere; any other file its own. `system_state() -> dict[path, sha256]` for the paths of `takeover-paths.txt` outside `BULK` and for **every** path of `data/leftovers/`, wherever it lies (folders expanded; without the installer's own files: `locale`, `hostname`, `hosts`, `localtime`, `timezone`, `locale.gen`, `locale.conf`).
- `settings_state() -> Settings(account, system)`, each in the form of S4. `account`: what is stored in `qa`'s own files (dconf with only `user-db:user`, the xfconf channel files, spices, ini-like files, file checksums): written by a migration, the skeleton or `caramos-theme-apply`. `system`: what is in force without the account's values (the keys of CaramOS's gschema overrides and dconf keyfiles through `gsettings get` with each desktop's `XDG_CURRENT_DESKTOP`, the xfconf defaults, the applets' schema defaults).
- `replay.py --seed KEY [--chain each|jump] --out DIR [--jobs N]` → `DIR/<seed>-<chain>.json` with the states and, per migration, `ok`, `failed: <message>` or `skipped: <log line>` (a log line with `missing`, `not installed`, `no readable`).

- [ ] **Step 1: Write the failing tests** (no Docker: `releases.py`, `observe.py` and the inside script against temp roots; one Docker test with a tiny seed and a fake release tree of two migrations, run where Docker exists and required in the workflow of Task 8): `test_releases_from_git` (a temp repository with a tag, an untagged version and a later commit under the same version → the three entries); `test_state_lists_tracked_files_only`; `test_leftover_in_a_bulk_folder_is_read` (a listed picture under `/usr/share/plymouth/themes/` → in the state, with the checksum of the seed's index); `test_stand_in_counts_as_its_original` (unchanged, and copied by a fake migration → the original's sha256; changed by one → its own); `test_link_checksum` (a link and a dangling link → the sha256 of the target text, not of the file behind it); `test_unlisted_path_fails_the_run` (a fake migration writes `/etc/new.conf` → exit 1, the path and the migration's id); `test_ignored_path_needs_a_reason`; `test_account_and_system_apart` (a value in the account's dconf and another in the system database → each in its own part); `test_gvariant_text_kept` (`uint32 5`, `@as []` come out as dconf prints them); `test_xfconf_array_form`; `test_spices_from_schema`; `test_chain_each_and_jump_differ` (a migration changed between two releases gives two contents); `test_failed_migration_reported_not_hidden`; `test_replay_is_deterministic` (two runs, same JSON).
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: Run** both chains for the two 1.5.4 seeds. Every `failed` and `skipped` line is explained in the PR, or the seed paths are extended until it is gone. Every `unlisted` path goes into one of the two lists. Known holes that must show up, which checks the check (phase-2-notes 1, survey-2d): the greeter's `gtk.css` here; the `.mo` files in `/etc/skel` and `/etc/xdg/caramos-xfce/autostart/org.gnome.Evolution-alarm-notify.desktop` in Task 6's `unlisted`.
- [ ] **Step 5: Commit.** `[build] Replay every released caramos-ota over an ISO seed and record what CaramOS wrote`.

### Task 8: The tables and their checks (stream C, size M; TC-MS-16)

**Files:**
- Create: `tools/build/adoption/adoption_tables.py`, `tools/build/adoption/forms/**`, `tools/build/tests/test_adoption_tables.py`, `.github/workflows/adoption-tables.yml`, `packages/caramos-desktop/data/adoption-inputs.json`
- Modify: `packages/caramos-desktop/data/known-checksums.tsv`, `packages/caramos-desktop/data/old-defaults.json`

**Interfaces:**
- `build_tables(observations: list[Path], seeds) -> tuple[str, dict]`: S3 and S4 from the union of all states.
  - S3: a content whose md5 is the owner's `recorded_md5` is left out. A stand-in's own checksum never gets in: `build_tables` refuses a state that holds one, and every picture's row must be in some seed's index or in a release's tree.
  - S4: every `account` value; a `system` value only when it differs from the one the Mint seed of the same edition has for that key. The `spices` files of `qa` are made from the applets' schema defaults (Task 7), so for them an `account` value also counts only when it differs from the Mint seed's schema default or a migration changed it. So Mint's `'Ubuntu Medium 10'` for `titlebar-font`, which CaramOS's override never beat, is not "an old CaramOS default".
- `forms/<target path with / as __>/<first 8 of the sha256>.patch` and `forms/index.tsv` (`<target path>TAB<owner>TAB<sha256>TAB<sources>TAB<file, or "no original here">`): every form of another package's file found by the replay, as a diff from the owner's file, when the pack holds that original. 2d copies the ones its patches need as `<file name>.1x-<id>.patch`.
- `adoption-inputs.json`: `schema`, `seeds_sha256`, `seeds` (release, edition, `iso_bytes`, `source` of each), `releases` (version, commit), `migrations` (id → sha256 over its folder's files, `__pycache__` left out).
- CLI: `--write` (replays every seed and writes all of the above), `--check` (the same into a temporary folder; exit 1 with a diff when a committed file differs), `--check-inputs` (no Docker, seconds: exit 1 naming each migration or release that is new or changed since the tables were written).
- No content from an installed machine ever goes into the tables: a test machine's files hold what a tester typed. `/etc/default/grub`, the one file that would have needed it, is handled by `line-back`.
- `test_adoption_inputs_current` runs `--check-inputs` in the PR check `qa-tools`, so a merge of `main` that brings a migration stays red until the tables are written again. It reads only tags that `HEAD` contains (`git tag --merged HEAD`), so a new release on `main` does not turn other PRs red.
- `test_leftovers_are_safe` (also `qa-tools`): every path of `data/leftovers/` has a row in S3 or ends in `/` (a path without a row is a gap of the generator, to be closed here, never a reason to take the path out of its list); none is `/etc/default/grub`, named in any `debian/*.d/` line, in caramos-ota's `debian/install`, or shipped by a package that both editions install. A path that only `caramos-settings-cinnamon` or only `caramos-settings-xfce` ships is allowed: it is a leftover on the other edition (three login entries of the Cinnamon package are on every 1.x Xfce machine), and on its own edition the package owns it, so 4b leaves it.
- `adoption-tables.yml`: pull requests into and pushes to `caramos-1.7-packages` that touch `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/**`, `packages/caramos-desktop/data/**`, `tools/build/adoption/**`, `docs/caramos-1.7-packages/research/takeover-paths.txt` or the workflow; `fetch-depth: 0`; `--check` with `--jobs 4`.

- [ ] **Step 1: Write the failing tests:** `test_symlink_row` (a state with a link → its row holds the sha256 of its target text; on the committed table, once `default.xml` is listed, its row is that of `../xfconf/xfce-perchannel-xml/xfce4-panel.xml`); `test_format` (header, tabs, order, 64 hex digits, sources); `test_dpkg_original_left_out`; `test_mint_default_left_out` (system value equal to Mint's → absent; the same value written into the account by a migration → present; an applet key at Mint's schema default → absent, changed by a migration → present); `test_form_diff_reverses` (`patch -R` of a written form gives the original's md5); `test_no_stand_in_in_a_table` (a state with the checksum of a stand-in line → `build_tables` raises and names the path; on the committed table: no `.png` or `.jpg` row has the checksum of an empty file, `e3b0c442…`, or of any stand-in of the pack; every one of them is in a seed's index or a release's tree); `test_check_reports_a_missing_checksum` (one row deleted → exit 1 and the path); `test_changed_migration_makes_inputs_stale` (exit 1 and the id); `test_leftover_that_is_shipped_fails` (a file of `caramos-settings-common` → fails; one of `caramos-settings-cinnamon` alone → passes); and on the committed files, TC-MS-16 with values that do not come from the generator:
  - `test_ms16_lotus_source`: `/etc/apt/sources.list.d/fcitx5-lotus.list` has the checksum of the line hook 0150 writes today; after Task 9 also of the line without `arch=amd64`;
  - `test_ms16_overlay_files`: every file of `config/includes.chroot{,.xfce}` at tag `v1.5.4` that `takeover-paths.txt` lists under `/etc` and that no hook or migration changes has its checksum in the table;
  - `test_ms16_migration_values`: `/org/cinnamon/panels-height` has `['1:48']`; `/org/cinnamon/desktop/interface/cursor-theme` has `'Bibata-Modern-Classic'` and `'Bibata-Modern-Classic-CaramOS'`; `/org/cinnamon/desktop/wm/preferences/titlebar-font` has not `'Ubuntu Medium 10'`;
  - `test_ms16_known_forms`: `forms/index.tsv` has the sha256 `a62b1b23…` (calendar.js, 1.5.0–1.5.4.12; since 23/12/2026 marked `checksum only`, `tools/build/adoption/checksum-only.tsv`) and `a0b92d13…` (the tray applet of the 1.5.4 ISO).
- [ ] **Step 2: Run and see them fail. Step 3: Implement**, then `--write` with the 1.5.4 and Mint seeds.
- [ ] **Step 4: Run** `--check` twice → exit 0 both times; `make -C packages/caramos-desktop test` with the new tables → pass; the new workflow is green in the PR, its run time in the PR text.
- [ ] **Step 5: Commit.** `[build] Known-checksum and old-default tables, generated and checked in CI (TC-MS-16)`.

### Task 9: The full ISO run (stream C, size S, mostly waiting; only after the owner's OK)

**Files:** Modify: `tools/build/adoption/{iso-seeds.tar.xz,README.md,forms/**}`, `packages/caramos-desktop/data/*`, `packages/caramos-desktop/patches/**/*.1x-*.patch`.

- [ ] **Step 1: Wait for two things:** the owner's answer to "Cần anh quyết" 1, and 2d's Task 12, which brings every leftovers list of 2c and 2d: a path listed later would mean reading all images again. Until then the tables cover the two 1.5.4 ISOs and every migration; nothing else in 2b, 2c or 2d waits for this task. TC-MS-16 is signed only after it (2e).
- [ ] **Step 2: Fetch** the 30 other seeds, the Xfce images first (1.4.0, 1.5.0, 1.5.1, 1.5.2, 1.5.3.1; the sixth, 1.5.4, is local) (1.0.1, 1.0.10, 1.0.11, 1.0.12, 1.0.16, 1.0.18, 1.0.19, 1.0.20, 1.3.0–1.3.11, 1.4.0, 1.5.0, 1.5.1, 1.5.2, 1.5.3.1; Xfce from 1.4.0), at most 4 at a time. Check each: the total size from `Content-Range` equals the size in the README's table, the volume is `CaramOS`, `/etc/caramos-release` (where the image has one) names the release. As a control, the 1.5.4 Cinnamon seed fetched from SourceForge equals the local one.
- [ ] **Step 3: `adoption_tables.py --write`,** and extend `test_ms16_lotus_source`. The PR says how many rows and forms the older ISOs added, and lists the replays that failed or skipped, with the reason. New patched forms go into the **same PR** as the tables that name them: the diffs of `forms/`, and beside 2d's patches the `<file name>.1x-<id>.patch` that 2d's test asks for each known form; one without the other cannot be green. **4b hands over no Xfce machine before the six Xfce images are in the tables:** the overlay had three contents of `xfce4-panel.xml` in that time, and a CaramOS file the table does not know is kept as if a person had edited it, and then wins over the package for good.
- [ ] **Step 4:** when 1.6.0 (and later 1.7.0) has its ISO, the person who merges `main` runs `iso_seed.py add` or `fetch` and `--write` again; Task 12 puts this into the README's merge checklist.
- [ ] **Step 5: Commit.** `[build] Adoption tables from every released ISO, 1.0.1 to 1.5.4`.

### Task 10: The per-user step runner (stream D, size L; unit parts of TC-RUN-01, 09, 10, 15; TC-MS-15)

**Files:**
- Create, under `payload/caramos-settings-common/`: `etc/X11/Xsession.d/97caramos-user-steps`, `usr/lib/caramos/user-steps` (0755, `#!/usr/bin/python3 -IB`), `usr/lib/caramos/caramos_user_steps/{__init__,accounts,stamp,steps,decide,session,old_defaults,main}.py`; `debian/caramos-settings-common.d/20-user-steps.lintian-overrides` if lintian asks for one
- Create: `tests/test_user_steps.py`, `tests/test_user_steps_snippet.py`

**Interfaces:**
- **The snippet** is sourced by Xsession under `set -e`, so nothing in it may fail or change the shell's arguments. It does nothing when `/usr/lib/caramos/user-steps` is not executable: the snippet is a conffile and outlives a removed package. It sets the desktop from `XDG_CURRENT_DESKTOP:DESKTOP_SESSION` (`*[Cc]innamon*`, `cinnamon2d` included, → `cinnamon`; `*[Xx][Ff][Cc][Ee]*` → `xfce`; anything else: nothing). The system's latest step is the highest number among `/usr/share/caramos/user-steps/[0-9][0-9][0-9][0-9]-{all,<desktop>}-*.py`, found by globbing (builder's choice in 4.3: the folder itself is the system side of the comparison, so no second file can go stale). It reads the stamp with the shell's `read`. It reads the `id` line of `/var/lib/caramos/accounts.json` the same way, up to the first match. When there is no stamp line for the desktop, its number is lower, or the file has an `id` that is not in the stamp's `accounts` line, it runs `timeout 60 /usr/lib/caramos/user-steps "$desktop" </dev/null || true`. It starts no other process when the account is up to date.
- `accounts.py`: `read_accounts(path) -> Accounts | None` (S7; None when there is no file; `AccountsError` when it cannot be read or is malformed); `reference_date(root) -> datetime | None`: the time of `/var/lib/caramos/handover-done`, else `seeded.at` of `/var/lib/caramos-ota/migrations.json`; `system_ready(root) -> bool`: accounts.json, the done marker or a seeded ledger exists.
- `decide.py`: `decide(*, stamp, latest, account, home_older, accounts, ready) -> Decision(action, start, why)`, the first rule that fits:
  1. the uid is listed with this user name and the mode `converted`, and the stamp's `accounts` line does not hold this file's `id` → `convert` (Task 11), whatever else the stamp says: it comes from an earlier CaramOS (a `/home` kept under a new Mint) or from a conversion that was cut. Never a comparison of times: with a clock that runs behind, it would convert the account, and reset its settings, at every login;
  2. a stamp for this desktop → `run` from it;
  3. the system is not ready (packages there, handover not finished), or accounts.json is broken → `wait`: change nothing, write no stamp, one log line. Guessing would restart old accounts at step 0;
  4. the uid is listed with this user name and the mode `handover` → `run` from the baseline;
  5. `~/.config/dconf/user` or `~/.local/state/caramos/login-actions.json` is older than the reference date → as an account listed with the mode `system` of accounts.json (rule 1 or 4), or `handover` with baseline 0 when there is no accounts.json. A wrong clock can put an account here once, never twice: afterwards it has a stamp;
  6. a new account → `stamp` at the latest, no step runs.
- `steps.py`: `find_steps(folder, desktop) -> list[Step(number, scope, name, path)]`, `latest(folder, desktop) -> int` (0 without steps). `main.py`: `main(argv, *, root=Path("/"), environ=None) -> int`: exit 2 on wrong arguments, else always 0; uid 0 does nothing. Steps run in number order. Before a step starts, its number and try count go into the stamp line, so a step killed by the 60-second limit counts as a try. A step that raises stops the run; the next login tries it again; after 3 tries it is given up with a log line and the next one runs. The stamp moves after each finished step, written to a temporary file, synced (file and folder) and renamed: an empty stamp after a power cut would make a converted account look unconverted. Every action but `wait` also writes the `accounts` line, `convert` only when it is finished. The last log line is `user-steps: finished in <n> ms`.
- `session.py`: S9. Commands run with the session's environment, stdin closed, 15 s at most each. `follow_file` writes a temporary file, syncs it and renames it, and never follows a link. `old_defaults.py`: `OldDefaults.load(path)` with the five functions of S9; a missing or broken file makes every answer False.

- [ ] **Step 1: Write the failing tests** (temp roots and homes; `dconf`, `xfconf-query` as fakes in the test's PATH that log their calls):
  - Decisions: `test_new_account_is_stamped` (steps 1, 2 for Cinnamon → stamp `cinnamon 2`, no step ran, log `new account`); `test_new_account_after_96_wrote_dconf` (RUN-01: `dconf/user` newer than the reference date → still new); `test_listed_account_starts_at_baseline`; `test_listed_uid_with_another_name`; `test_old_home_not_listed` (RUN-14's unit part); `test_old_home_on_a_seeded_system` (baseline 0); `test_waits_before_the_handover_is_done` (no stamp file afterwards); `test_broken_accounts_file_waits` (no step, no stamp, one log line; with a stamp there it runs from it); `test_old_stamp_of_a_converted_account` (no `accounts` line, or another `id` → `convert`; this `id` → `run`); `test_converted_once_with_a_wrong_clock` (Review Focus 4: every file dated 1970 and the clock behind `recorded_at`; the first login converts, the second and the third do not, and a setting changed in between stays).
  - Steps: `test_runs_only_newer_steps_in_order`; `test_other_desktop_steps_not_run` (an `xfce` step in a Cinnamon session; each desktop keeps its own stamp line); `test_failed_step_tried_three_times`; `test_hanging_step_given_up` (Review Focus 3: the process killed in the step, three times → the fourth login runs the next step); `test_full_disk_never_fails_the_login` (an unwritable state folder → exit 0); `test_stamp_above_latest` (an older package: nothing runs, the stamp stays); `test_unique_numbers` (the real folder: no number twice, every name fits the pattern).
  - Values: `test_follow_resets_an_old_default`, `test_follow_keeps_a_users_value`, `test_follow_keeps_a_looks_pick` (active.json there → False, nothing written; with `look=False` → reset); `test_follow_file` (a content of the list → replaced, or removed with `None`; one changed byte, or a link → unchanged, False); `test_wrong_clock_changes_no_choice` (Review Focus 4: files dated 1970, a value of the user's own → unchanged after the run); `test_real_dconf` (in `dbus-run-session`, with a system database and a user value: `dconf_read` and `follow_dconf` give what the fakes assume).
  - `test_no_dconf_update` (RUN-09's static part): no module, snippet or step contains `dconf update`, and no fake call was `dconf update`.
  - Snippet, run with `sh -e` on a copy whose folders point into the temp root: `test_up_to_date_login_starts_nothing` (strace-free: the runner is a stub that would leave a file; and the snippet takes under 200 ms, RUN-10); `test_password_login_runs_new_step` (RUN-15: no queue file, no automatic login → the runner is called); `test_new_id_starts_the_runner_once` (the sample of S7; an `id` the stamp lacks → the runner is called; with the line written → not again; no accounts.json → not at all); `test_removed_package` (no `/usr/lib/caramos/user-steps` → nothing runs, no output); `test_numbers_0009_and_0010`; `test_other_session_ignored`; `test_runner_failure_does_not_stop_the_login`; `test_arguments_kept` (`$#` and `$1` unchanged).
  - `test_ms15_order_and_override`: from the real caramos-ota deb and `caramos-settings-common` deb, `97caramos-user-steps` sorts after `96caramos-login-actions` and `96caramos-cinnamon-effects` in byte order; caramos-ota's `Xsession.d` files name no `caramos-settings-*` package and no `/usr/share/caramos/` path; two overrides named `zz_caramos-ota.gschema.override` and `zz_caramos.gschema.override` that set the same key of a test schema, compiled with `glib-compile-schemas`, give the value of `zz_caramos` (`gsettings get`, memory backend).
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass; `make lp-build` → lintian clean.
- [ ] **Step 5: Commit.** `[build] caramos-settings-common: per-user step runner at every login (design 4.3; TC-MS-15)`.

### Task 11: The runner's conversion mode (stream D, size M; tested on VMs in phase 3)

**Files:**
- Create: `payload/caramos-settings-common/usr/lib/caramos/caramos_user_steps/convert.py`, `tests/test_user_steps_convert.py`
- Modify: `main.py` of the runner (the `convert` action)

**Interfaces:**
- `convert(session, accounts_id: str, *, root=Path("/")) -> None`, then `main` stamps both desktops at their latest step and writes `accounts <id>`:
  1. **Save** into `~/.local/share/caramos/before-caramos/`: `dconf.ini` (`dconf dump /` with `DCONF_PROFILE=/usr/share/caramos/user-steps/user-only.dconf-profile`: a plain dump also holds the system's defaults, and loading it back would pin CaramOS's values), `xfconf/` (the account's `xfce-perchannel-xml/*.xml`), `spices/`, `panel/`, `info.json` (`id` of accounts.json, time, package version, desktop). Written into a temporary folder next to it, every file and folder synced, and renamed at the end: part 2 deletes the originals. A `before-caramos/` whose `info.json` has the same `id` is a finished save, and this part is skipped. One with another `id`, or none that can be read, comes from an earlier conversion: it is renamed to `before-caramos.<its id, or old>` (with `.1`, `.2` when that name is taken) and the save is made anew.
  2. **Apply:** reset every dconf path in `default_keys(root) -> DefaultKeys(dconf: list[str], channels: list[str])` and every xfconf channel in it, then remove `~/.config/cinnamon/spices` and `~/.config/xfce4/panel`. `default_keys` reads what the packages ship: the keys of `/usr/share/glib-2.0/schemas/zz_caramos*.gschema.override` (schema path from `gsettings list-schemas --print-paths`), of every keyfile that CaramOS packages ship under `/etc/dconf/db/local.d/` (`dpkg-query -L` of `caramos-settings-common`, `caramos-settings-cinnamon`, `caramos-settings-xfce` and `caramos-branding`; no name pattern: the Cinnamon one is `01-caramos-shortcuts`), and the file names under `/usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/`.
- A failure in part 1 stops before part 2: without the saved copy, nothing of the account changes; the next login tries again.
- `caramos-restore-mint-look`, which loads the copy back, is phase 3's.

- [ ] **Step 1: Write the failing tests:** `test_saves_then_applies` (the order of the calls and files, and the four saved parts); `test_saved_dump_has_only_the_users_values` (real dconf in `dbus-run-session` with a system database); `test_failed_save_changes_nothing`; `test_second_run_keeps_first_backup` (Review Focus 5: killed after half the resets; the second run leaves `before-caramos/` byte for byte and finishes the resets); `test_backup_of_another_conversion` (Review Focus 5: a `before-caramos/` with another `id`, files dated 1970 → it is at `before-caramos.<that id>`, byte for byte, and `before-caramos/` holds the settings of now); `test_save_is_synced_before_anything_is_reset` (`os.fsync` recorded); `test_documents_untouched` (sha256 of `~/Documents` and `~/.mozilla`); `test_both_desktops_stamped`; `test_no_xfconf_on_cinnamon` (no `xfconf-query` → no error); `test_only_shipped_keys_reset` (a key CaramOS sets no default for stays; a key of an administrator's own keyfile stays; a keyfile of any name that a CaramOS package lists counts).
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-settings-common: conversion mode of the step runner, Mint's settings saved first (design 4.3)`.

### Task 12: The machinery together, and the record (stream F, size S)

**Files:**
- Create: `tests/test_machinery.py`
- Modify: `packages/caramos-desktop/README.md`, `docs/caramos-1.7-packages/README.md` (status, documents, merge checklist), `docs/caramos-1.7-packages/plan-phase-2.md` (2b done), `docs/caramos-1.7-packages/qa-runs/phase-2.md` (section "2b")

- [ ] **Step 1: Write the tests** on the six real debs, traced: `test_both_editions_install_and_purge` (after `mint(<edition>)`: all `ii`, then purge → only caramos-ota's files, the seed's two and `/etc/linuxmint/info` are left); `test_real_table_adopts`: a `composed_deb` that ships `/etc/dconf/db/local.d/00-caramos-theme` with the **real** table, over the 1.5.4 seed's own content of that file → taken over, no `.dpkg-dist`; the same with one byte changed → kept; `test_upgrade_to_next_test_build` (the same debs repacked at `~test1`: `ii`, no `adopt:` line, stamps and tables in place). And the walk of review round 1, with fake owners that hold the real files of the packs (`iso-seeds.tar.xz`): `test_walk_1x_xfce` (the three panel plugins and `goa.monitor` with their local diversions, the five identity files, `50_linuxmint.cfg`, `/etc/default/grub`) and `test_walk_1x_cinnamon` (the eight files CaramOS patches, as the 1.5.4 image has them: six already patched in place; `linuxmint.xml` deleted), through install, owner updates without `UNATTENDED`, upgrade, removal and purge → at the end every file is its owner's newest, byte for byte, and no diversion, no `.real`, `.distrib` or `.caramos-*` file is left. The two use small declarations of their own; 2c and 2d repeat them with the real content.
- [ ] **Step 2: Run** `make -C packages/caramos-desktop test` → pass; `desktop-piuparts` green.
- [ ] **Step 3: Docs.** README of the package: S1's table checked against the merged code, one worked example each for a file in `/etc`, a patch, a `replace` line and a step. In the docs README's "Khi merge `main`" list: new migrations need `adoption_tables.py --write` (Docker, minutes), and a new ISO needs its seed first.
- [ ] **Step 4: Record** in `qa-runs/phase-2.md`, section 2b, with the CI runs: TC-MS-01..06, 08..11, 15, 16 (partial until Task 9), and the unit parts of RUN-01, 09, 10, 14, 15; what 2e still runs on VMs; the open points for 4b (below).
- [ ] **Step 5: Commit.** `[docs] 1.7 phase 2b: machinery done, how to add content, QA record`.

---

## What this plan leaves to others

- **2c:** contents, the identity files (five `replace` lines, a preinst fragment that writes `/etc/caramos/identity/*` from the current content, a postinst fragment that runs caramos-ota's writer), the reference copies, the joining of `zz_caramos.gschema.override`, units, `policies.json`, TC-MS-18, 20, 21, its leftovers list.
- **2d:** the patch files and the older forms, TC-MS-07, the switch of CIN-01 to the patch files, its leftovers list. All seven Cinnamon changes in one PR, after 4a's Task 11.
- **4a:** caramos-ota's Cinnamon trigger rule (Task 11 of `plan-phase-4a-engine.md`), and the repair of the whole CaramOS set after a power cut (its Task 15): that is what installs a half-installed package (`iHR`) again on a real machine.
- **4b, the handover:** writing `accounts.json` (S7) with a new `id` and the baseline; no Xfce machine before Task 9 has read the six Xfce images; deleting leftovers by `leftovers.txt` (S3); for a file still in a form nobody knows (`patch: waiting for`), reinstalling its owner when the installed version is still offered or was downloaded with the rest, else leaving it for the owner's next update; choosing the edition on a machine with both desktops, where `/etc/linuxmint/info` may name the wrong one.
- **3, the conversion:** `accounts.json` with `converted` and a new `id`, synced and in place before the CaramOS packages are configured; `caramos-restore-mint-look`; RUN-11 and RUN-12 on VMs.
- **2e:** RUN-01, 09, 10, 15 and the MS gate on the ISO built from packages.

## Cần anh quyết

Cả hai mục đã làm theo phương án tôi khuyên, để không ai phải chờ. Anh chọn khác thì sửa theo cột cuối.

| Việc | Các cách | Đã chọn | Nếu anh chọn khác |
|---|---|---|---|
| **1. Lấy nội dung của 30 ISO cũ.** Máy mình chỉ còn hai ISO 1.5.4; các ISO khác chỉ có trên SourceForge. | **A.** Đọc đúng phần cần trong từng ISO qua mạng, khoảng 1–2 GB. **B.** Tải đủ 30 ISO, 94 GB, trong khi máy còn trống khoảng 40 GB. **C.** Chỉ dùng hai ISO 1.5.4. | **A.** Công cụ viết và thử với máy chủ giả trên máy mình trước. Lần đọc thật từ SourceForge (việc 9) **chờ anh đồng ý**. | **B:** phải tải và xóa từng ISO, mất nhiều ngày. **C:** bỏ việc 9; máy cài từ ISO cũ có thể giữ lại vài file cấu hình cũ, vẫn chạy nhưng không nhận bản mới của các file đó. |
| **2. Để phần trích từ các ISO trong repo**, một file nén khoảng 3–6 MB, không có mật khẩu hay dữ liệu cá nhân. | **A.** Đưa vào repo. **B.** Chỉ giữ trên máy mình. | **A.** Nhờ vậy CI tự kiểm được bảng mỗi khi có migration mới. | **B:** repo nhẹ hơn, nhưng mỗi lần gộp `main` phải có máy này mới làm lại được bảng, và CI chỉ báo bảng đã cũ chứ không tự kiểm được nội dung. |
