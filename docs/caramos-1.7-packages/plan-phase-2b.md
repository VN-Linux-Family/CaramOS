# CaramOS 1.7 packages, phase 2b (shared machinery): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each in its own worktree.

**Tóm tắt cho anh.** Phần 2a đã xong phần móng. Phần 2b làm bộ máy mà mọi gói CaramOS dùng chung, để phần 2c và 2d chỉ còn việc bỏ nội dung vào. Có 12 việc, mỗi việc một PR vào `caramos-1.7-packages`:

- **Nhận lại file cũ:** trên máy đang dùng, nhiều file trong `/etc` do các bản cập nhật trước ghi ra. File nào còn nguyên như CaramOS từng ghi thì gói thay bằng bản mới. File nào người dùng đã sửa thì giữ nguyên và ghi một dòng log.
- **Chặn cài nhầm bản:** gói của bản Cinnamon không cài được lên máy Xfce hay MATE, và ngược lại.
- **Bản vá Cinnamon:** bản gốc của Mint được cất riêng. Mint cập nhật Cinnamon thì bản vá tự áp lại; không áp được thì dùng bản gốc, máy vẫn chạy.
- **Bảng nhận dạng file cũ:** một công cụ chạy lại mọi bản cập nhật cũ, bắt đầu từ từng ISO đã phát hành, rồi ghi ra danh sách "file này CaramOS từng ghi những nội dung nào" và "cài đặt này từng có những giá trị mặc định nào".
- **Bộ chạy theo từng tài khoản:** lúc đăng nhập, nó chỉ sửa giá trị nào còn là mặc định cũ của CaramOS. Cái gì người dùng tự chọn thì để yên.

Các việc chia làm 4 luồng chạy cùng lúc, sau một việc chuẩn bị ngắn. Không việc nào tới máy người dùng, và không việc nào cần VM. Hai việc cần anh xem ở mục "Cần anh quyết" cuối file; tôi đã chọn sẵn phương án và làm theo, chỉ bước đọc ISO cũ từ SourceForge là chờ anh đồng ý.

**Goal:** the shared maintainer-script and per-user machinery that 2c and 2d call: adoption of old files by checksum, the edition guard, divert + trigger patches, generated checksum and old-default tables, and the per-user step runner.

**Architecture:** one build tool, `packages/caramos-desktop/tools/maintscripts.py`, inlines small shell libraries (`lib/*.sh`) and per-package data into the maintainer scripts after `dh_installdeb`, because a preinst runs before its own package is unpacked and cannot source a shipped file. A generator in `tools/build/adoption/` replays every released caramos-ota over seeds taken from every released ISO, in Docker, and writes the tables. A Python runner in `caramos-settings-common`, started from `Xsession.d/97caramos-user-steps`, applies per-user steps.

**Tech Stack:** POSIX sh (dash), debhelper-compat 13, dpkg/fakeroot/strace (the harness of phase 1), Python 3.12 stdlib (`unittest`), `patch`, `dconf`/`xfconf` command line tools, Docker (`ubuntu:24.04`) with `unsquashfs`, `xorriso`, `nbdkit`/`nbdfuse`, GitHub Actions.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1 (edition check), 4.1.1 (originals put back), 4.2, 4.3, 4.4, 4.5 (step 3), 6 phase 2 item 2, 7, 9; `docs/caramos-1.7-packages/qa.md` 2.6, 3.2, TC-MS-01..06, 08..11, 15, 16, TC-RUN-01, 09, 10, 15 (the parts a unit test can cover); `research/inventory.md`, `research/takeover-paths.txt`, `research/phase-2-notes.md` 1, 2, 5, 12.

## Global Constraints

Copied from the spec and from the phase 2 rules; binding.

- **Nothing reaches users' machines before 1.7.0** (design 6). 2b changes only `caramos-desktop` (installed on no machine), build tools and CI. No upload, no tag, no change on `main`, no VM.
- **Maintainer scripts** take every path through `$DPKG_ROOT` (design 4.2, A6) and never call `apt`, `apt-get` or `apt-mark`, nor contain these words (TC-MS-14). dpkg and debconf ask nothing: "Every dpkg call keeps `--force-confdef --force-confold`. Adoption never depends on answering a prompt" (4.5).
- **Adoption** (4.5): "the preinst renames a file whose checksum is in that file's list of known CaramOS versions to `<file>.caramos-adopt`. The postinst deletes it once the new file is in place. `postrm abort-install/abort-upgrade` renames it back"; an unknown checksum: "It stays, a log line records it, and the new file goes to `.dpkg-dist`."
- **Patches** (4.4): "divert + trigger in `caramos-settings-cinnamon`, with one patch file per Cinnamon series"; "the trigger builds the patched file at the original path from it, and uses the untouched copy when the patch does not apply."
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

1. **A power cut between the preinst and the configure step.** The old file is then only at `<file>.caramos-adopt`, and `dpkg --configure -a` does not finish a half-installed package (checked 22/12). Installing the package again must end with the new file and lose nothing (Task 2 `test_killed_after_preinst`).
2. **A 1.x machine where the path is already changed:** Cinnamon files patched in place by migrations (4 of the 5 checked on the 1.5.4 ISO differ from dpkg's record), and `LOCAL` diversions made by migrations. The library never patches twice, never loses the feature and never fails on the old diversion (Task 5 `test_edited_original_served_as_is`, `test_local_diversion_taken_over`).
3. **A step that hangs or fails at every login.** The login goes on, and after three tries the step is given up (Task 10 `test_hanging_step_given_up`).
4. **An old home, or a wrong clock:** a `/home` kept from an earlier install, a machine whose clock says 1970. Whatever class the account gets, no value the user chose changes (Task 10 `test_wrong_clock_changes_no_choice`).
5. **A conversion cut in the middle of its first login.** The next login does not overwrite the saved Mint settings with half-reset ones (Task 11 `test_second_run_keeps_first_backup`).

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
| A replay | the 1.5.4 seed + the branch's pending migrations ran in a plain `ubuntu:24.04` container in under 2 s, with stubs for `apt-get`, `systemctl` and the like | Task 7 |
| File triggers | `interest-noawait <target>` does **not** fire for a diverted file; `interest-noawait <target>.real` does | Task 5 |
| `dpkg-divert`, `dpkg-query` in a maintainer script | follow `DPKG_ROOT`/`DPKG_ADMINDIR`, which dpkg sets; also `dpkg-query --control-show <pkg> md5sums` | Tasks 2–5 |
| `dconf dump /` | prints the system database's values too. Only the user's: `DCONF_PROFILE=<file with the line "user-db:user">` | Tasks 7, 10, 11 |
| `LOCAL` diversions left by migrations | 5 paths, all with the suffix `.distrib`: `whiskermenu.desktop`, `docklike.desktop`, `systray.desktop`, `mint-remove-application`, `goa.monitor` | Task 5, 2d |
| `patch`, `python3`, `dconf-cli`, `libglib2.0-bin` | installed on both 1.5.4 ISOs | Tasks 1, 5, 10 |

## Parallel streams

| Stream | Tasks | Owns (no other stream edits these) | Waits for |
|---|---|---|---|
| **P, preparation** | 1 | `packages/caramos-desktop/{Makefile,README.md,debian/rules,debian/control,debian/*.lintian-overrides,debian/caramos-settings-common.install}`, `tools/maintscripts.py`, `lib/common.sh`, `tests/{harness,fakepkg,dpkg_root_lint,test_harness,test_dpkg_root_lint,test_maintscripts,test_fakeroot_install,test_seed_in_fakeroot,test_package_rules}.py`, `.github/workflows/pr-checks.yml` | nothing |
| **A, files under `/etc`** | 2, 3 | `lib/{adopt,originals}.sh`, `tests/{test_adopt,test_originals}.py` | Task 1 |
| **B, guard and patches** | 4, 5 | `lib/{edition,divert,patches}.sh`, `tests/{test_edition_guard,test_patches}.py`, `tools/build/piuparts-base.sh`, `tools/build/README.md` | Task 1 |
| **C, generator** | 6, 7, 8, 9 | `tools/build/adoption/**`, `tools/build/tests/test_adoption_*.py`, `packages/caramos-desktop/data/**`, `.github/workflows/adoption-tables.yml` | Tasks 6 and 7: nothing. Task 8: Task 1 merged. Task 9: the owner's OK |
| **D, runner** | 10, 11 | `payload/caramos-settings-common/etc/X11/Xsession.d/97caramos-user-steps`, `payload/caramos-settings-common/usr/lib/caramos/**`, `tests/test_user_steps*.py` | Task 1 merged for its PR; the Python code can start at once |
| **F, finish** | 12 | `tests/test_machinery.py`, `docs/caramos-1.7-packages/{README.md,plan-phase-2.md,qa-runs/phase-2.md}`, the last pass on `packages/caramos-desktop/README.md` | Tasks 1–8, 10, 11 |

Order: Task 1 and Task 6 start at once. When Task 1 is merged, A, B and D run together with C. Task 12 comes last; it does not wait for Task 9. Inside a stream the tasks run in order. No stream reads another stream's code: what they share is fixed in the next section, and Task 1 commits a stub of every shell library (each function with its name and an empty body) and header-only tables, so that every package builds from the first day. The qa-golden and file_owners fixes of `research/phase-2-notes.md` 4 and 11 are done outside this plan, by another agent; no stream touches `tools/qa/` or that file.

## Shared interfaces (fixed here; 2c and 2d write against them)

Paths without a leading folder are under `packages/caramos-desktop/`. "Target path" means an absolute path on the installed system, written without `$DPKG_ROOT`; the functions add it.

**S1. How content gets into a package.**

| To do this | Write this | What happens |
|---|---|---|
| Ship a file | `payload/<binary>/<target path>` and, once per binary, the line `payload/<binary>/* /` in `debian/<binary>.install` | installed as it is |
| Take over an old file in `/etc` | nothing more: ship the file at its old path | every regular file under `/etc` that has a row in `data/known-checksums.tsv` is adopted (Task 2) |
| Put another package's original back | `debian/<binary>.originals`: one line `<target path> <owner package>` (`ucf` for `/etc/default/grub`), and the reference copies at `/usr/share/caramos/originals/<Mint release>/<target path>` | the postinst puts it back after the drop-ins are in place (Task 3) |
| Patch another package's file | `debian/<binary>.patches`: one line `<name> <target path> <owner package>`, and `patches/<name>/<series>.patch` (`<series>`: major.minor of the owner's version, `6.6`) | diverted to `<target path>.real`, rebuilt at every update of the owner (Task 5) |
| Fix a value in existing accounts | `payload/caramos-settings-common/usr/share/caramos/user-steps/<NNNN>-<scope>-<name>.py`, `<scope>` one of `all`, `cinnamon`, `xfce`; the number unique in the whole source | run once per account (Task 10). Every step ships in `caramos-settings-common`, also the Cinnamon and Xfce ones, so that a Cinnamon machine with Xfce added runs both |
| Own script code | `debian/<binary>.{preinst,postinst,prerm,postrm}` with a line `#CARAMOS#` before the first use of a `caramos_*` function | the line is replaced by the functions used and the generated calls. A script without the line gets them right after `set -e`; a missing script is created. An own postinst of a package with patches must accept `triggered` |

Blank lines and lines that start with `#` are ignored in `.originals` and `.patches`.

**S2. `tools/maintscripts.py`** (Python, run by `debian/rules` in `execute_after_dh_installdeb` for every binary, tree `debian/<binary>/`):
- `EDITIONS: dict[str, str]`: `caramos-desktop-cinnamon`, `caramos-settings-cinnamon` → `"Cinnamon"`; `caramos-desktop-xfce`, `caramos-settings-xfce` → `"Xfce"`; `caramos-settings-common`, `caramos-branding` → `"Cinnamon Xfce"`.
- `compose(package_dir: Path, binary: str, tree: Path, *, editions: str | None = None) -> dict[str, str]`: script name → text. `install(package_dir, binary, tree, *, editions=None) -> None` writes `tree/DEBIAN/<script>` (0755), `tree/DEBIAN/triggers` (0644) and the patch files with their manifest.
- CLI `python3 -I tools/maintscripts.py BINARY...`, run in the package folder. Exit 0; exit 2 with `<file>:<line>: <reason>` on a malformed declaration (a `<name>` is `[a-z0-9-]+`, a target path starts with `/`), a missing patch file, a repeated name or target.
- The generated calls, in this order: preinst `caramos_edition_guard` (only for `install`), then `caramos_adopt_preinst` per path (`install`, `upgrade`); postinst `caramos_adopt_postinst` per path, `caramos_put_back` per line (`configure`), then `caramos_patches_apply` (`configure`, `triggered`, `abort-remove`, `abort-deconfigure`, `abort-upgrade`); prerm `caramos_patches_remove` (`remove`); postrm `caramos_adopt_postrm` per path (`abort-install`, `abort-upgrade`, `purge`).

**S3. `data/known-checksums.tsv`** (written by stream C, read by the build tool, by Task 3 and by the phase 4b handover; shipped as `/usr/share/caramos/adoption/known-checksums.tsv`): UTF-8, header lines start with `#`, then one line per known content, sorted by path, then checksum (byte order):
`<target path>TAB<sha256, 64 lower-case hex digits>TAB<sources, comma separated>`. A source is `iso:<release>-<edition>` or `ota:<release>`; readers use the first two columns only. A content equal to what dpkg records for the owning package is never listed. The build tool adds the checksum of the shipped file itself.

**S4. `data/old-defaults.json`** (written by stream C, read by the runner; shipped as `/usr/share/caramos/adoption/old-defaults.json`): keys sorted, lists sorted:
```json
{"schema": 1,
 "dconf": {"/org/cinnamon/panels-height": ["['1:48']"]},
 "xfconf": {"xfce4-panel": {"/panels/panel-1/size": [["int", "40"]]}},
 "spices": {"Cinnamenu@json": {"<key>": ["<value as JSON text>"]}},
 "ini": {".config/xfce4/panel/whiskermenu-1.rc": {"<section, or empty>": {"<key>": ["<value>"]}}},
 "files": {".config/fcitx5/profile": ["<sha256>"]}}
```
dconf values are the text `dconf read` prints. An xfconf array is `["array", [["int", "1"], ["int", "2"]]]`. File names are relative to the home folder.

**S5. Shell functions** (POSIX sh; every path argument is a target path):

| Function | File | Meaning |
|---|---|---|
| `caramos_log MESSAGE` | `common.sh` | prints MESSAGE on stdout (apt keeps it in `/var/log/apt/term.log`), and sends it to the journal with `logger -t caramos-packages` when `$DPKG_ROOT` is empty |
| `caramos_real PATH` | `common.sh` | prints the path on disk, `$DPKG_ROOT` included; an absolute symlink is followed inside the root |
| `caramos_recorded_md5 PACKAGE PATH` | `common.sh` | prints the md5 dpkg records: the Conffiles entry, else the package's `md5sums`; for `ucf`, `/var/lib/ucf/hashfile`; nothing when there is none |
| `caramos_edition_guard "EDITION..."` | `edition.sh` | exits 1 when `EDITION` in `/etc/linuxmint/info` is not one of them |
| `caramos_adopt_preinst PATH SHA256...`, `caramos_adopt_postinst PATH`, `caramos_adopt_postrm PATH` | `adopt.sh` | Task 2 |
| `caramos_put_back PATH OWNER SUFFIX SHA256...` | `originals.sh` | Task 3. SUFFIX is `.distrib` when `caramos_divert` moved the original there, else `-` |
| `caramos_divert PATH SUFFIX`, `caramos_undivert PATH SUFFIX` | `divert.sh` | Task 5; 2c's identity files use them with `.distrib` |
| `caramos_patches_apply`, `caramos_patches_remove` | `patches.sh` | Task 5 |

In every case this plan names the functions return 0, except the guard. An unexpected error (a rename that fails on a full or read-only disk) fails the script, so dpkg aborts and the postrm puts the files back; only `caramos_patches_*` log it instead and never stop dpkg.

**S6. Log lines** (exact text; `<...>` replaced):
`adopt: took over <path>` · `adopt: kept user file <path>` · `adopt: put back <path>` · `original: put back <path>` · `original: kept user file <path>` · `original: no copy of <path> matches <md5>, left as it is` · `original: no record of <path>, left as it is` · `divert: <path> is already diverted by <package>, left alone` · `patch: applied <name> (<series>)` · `patch: skipped <name>, using upstream` · `patch: waiting for <name>, <path> was edited before`.

**S7. `/var/lib/caramos/accounts.json`** (root, 0644; written by the handover in 4b and by the conversion in phase 3, only read in 2b):
```json
{"schema": 1, "system": "handover", "recorded_at": "2027-01-10T08:00:00+07:00",
 "baseline": {"cinnamon": 4, "xfce": 4},
 "accounts": {"1000": {"user": "lan", "mode": "handover"}}}
```
`system` and `mode` are `handover` or `converted`. A missing `baseline` entry counts as 0. An entry whose `user` is not the account's name belongs to an earlier account with that uid and is ignored.

**S8. The stamp**, `${XDG_STATE_HOME:-$HOME/.local/state}/caramos/user-steps`: one line per desktop, `<desktop> <number>[ <failed step> <tries>]`, for example `cinnamon 7` or `xfce 4 5 2`. The log is `user-steps.log` in the same folder, at most the last 200 lines.

**S9. A step** is a Python file with one function, `def run(session) -> None`. `session` has:
- `desktop`, `home: Path`, `user: str`, `uid: int`, `environ`, `log(message)`, `run(args, timeout=15) -> CompletedProcess`;
- `dconf_read(path) -> str`, `dconf_write(path, value)`, `dconf_reset(path)`;
- `xfconf_read(channel, property) -> list | None` (the form of S4), `xfconf_write(channel, property, type, value)`, `xfconf_reset(channel, property)`;
- `follow_dconf(path, *, look=True) -> bool` and `follow_xfconf(channel, property, *, look=True) -> bool`: resets the account's value, so the package's default applies, only while the value in force is an old CaramOS default (S4). With `look=True` (the key belongs to the look) they change nothing in an account that uses a CaramOS Look (`~/.config/caramos/look/active.json` exists), so a Looks pick that equals an old default stays (TC-RUN-04). They return whether they changed something.

A step raises to say "try again at the next login".

---

### Task 1: The build tool, test fixtures and stubs (stream P, size M)

**Files:**
- Create: `packages/caramos-desktop/tools/maintscripts.py`, `lib/common.sh`, stubs `lib/{edition,adopt,originals,divert,patches}.sh`
- Create: `data/known-checksums.tsv` (header only), `data/old-defaults.json` (`schema` and five empty objects)
- Create: `payload/caramos-settings-common/usr/share/caramos/user-steps/user-only.dconf-profile` (one line: `user-db:user`), `debian/caramos-settings-common.install`
- Create: `tests/fakepkg.py`, `tests/test_maintscripts.py`
- Modify: `debian/rules`, `debian/control`, `debian/caramos-settings-common.lintian-overrides`, `tests/{harness,dpkg_root_lint,test_harness,test_dpkg_root_lint,test_fakeroot_install,test_seed_in_fakeroot,test_package_rules}.py`, `README.md`, `.github/workflows/pr-checks.yml`

**Interfaces:**
- Consumes: S1–S6.
- Produces: `tools/maintscripts.py` as in S2; the functions of `lib/common.sh` (S5) complete, the others as stubs (`name() { :; }`).
- `debian/rules` gains `execute_after_dh_installdeb:` running the tool for `$(shell dh_listpackages)`. `debian/control`: `Build-Depends: debhelper-compat (= 13), python3:any`; `caramos-settings-common` depends on `python3, dconf-cli`, `caramos-settings-cinnamon` on `patch`, `caramos-settings-xfce` on `xfconf`.
- `debian/caramos-settings-common.install`: `payload/caramos-settings-common/* /`, `data/known-checksums.tsv usr/share/caramos/adoption/`, `data/old-defaults.json usr/share/caramos/adoption/`. The package loses its `empty-binary-package` override.
- The tool inlines only the library files whose functions a script uses (with what those use), without comment lines and blank lines.
- `tests/fakepkg.py`:
  - `make_deb(folder, name, files=None, *, version="1", depends="", **scripts) -> Path`: moved from `test_package_rules.py`, which imports it; regular files under `etc/` become conffiles; `triggers` and `conffiles` are 0644;
  - `composed_deb(folder, name, files=None, *, version="1", checksums=None, originals="", patches="", patch_files=None, editions="Cinnamon Xfce", scripts=None) -> Path`: a fake package whose scripts come from the real tool and the real `lib/`. `checksums: dict[str, list[str]]` becomes its table; `patch_files: dict[str, str]` maps `<name>/<series>.patch` to text;
  - `failpoints(deb, folder) -> Path`: the same package with failure points that act only when `QA_FAIL_AT` says so: `preinst` (its last command exits 1), `kill` (its last command is `kill -9 "$PPID"`), `postinst` (exits 1 before anything else on `configure`), and one more payload file, `usr/share/caramos-qa/<package>`, for `unpack`. No released script contains a failure point.
- `harness.FakeRoot`: `UNATTENDED = ("--force-confdef", "--force-confold")`; `write(path, content, mode=0o644)` and `read(path)` with target paths; `mint(edition="Cinnamon")` writes Mint 22.3's `/etc/linuxmint/info` with that `EDITION`; `dpkg(..., fail_at="unpack")` first installs a fake package that owns `usr/share/caramos-qa/<package>`, so that dpkg stops in the middle of the unpack with a file conflict, and purges it afterwards.
- `dpkg_root_lint.py` treats the arguments of `caramos_*` functions like those of the dpkg tools (they are target paths).
- `pr-checks.yml`: `desktop-scripts` also installs `patch dconf-cli dconf-gsettings-backend libglib2.0-bin dbus xfconf libxfconf-0-3`; `qa-tools` also `squashfs-tools xorriso` (Task 6's tests).

- [ ] **Step 1: Write the failing tests.**
  - `test_maintscripts.py`: `test_token_replaced` (own preinst with `#CARAMOS#` → the calls stand at that place, the token is gone); `test_without_token_goes_after_set_e`; `test_missing_script_created` (`#!/bin/sh`, `set -e`, calls, `exit 0`); `test_order_of_calls` (guard before the first adopt; adopt, put back, patches in the postinst); `test_only_used_libraries_inlined` (a package with only a guard has no `caramos_patches_apply` text); `test_no_comment_lines_of_libraries`; `test_shipped_checksum_added` (table `{"/etc/a": [X]}`, shipped `/etc/a` → the call holds X and the shipped file's sha256; `/etc/b` without a row → no call); `test_trigger_on_the_diverted_name` (`.patches` line for `/usr/share/x/a.js` → `DEBIAN/triggers` holds exactly `interest-noawait /usr/share/x/a.js.real`); `test_bad_declaration_exits_2` (two columns, unknown patch folder, repeated target → exit 2 and `debian/p.patches:1:` in the message).
  - On the real packages: `test_built_scripts_parse` (`sh -n` on every script of the six debs) and `test_built_scripts_are_rooted` (`find_unrooted_paths` finds nothing in them, nor in `lib/*.sh`).
  - `test_harness.py`: `test_failpoints_need_the_variable` (a `failpoints` deb installs without `QA_FAIL_AT`), `test_fail_at_preinst`, `test_fail_at_unpack` (exit status not 0, `trying to overwrite` in stderr, the blocker is gone afterwards), `test_fail_at_postinst` (status `iF`), `test_kill` (dpkg ends by SIGKILL, the package is half-installed).
  - `lib/common.sh`, in `test_maintscripts.py`: `test_recorded_md5` (a conffile, a `md5sums` file, a fake `/var/lib/ucf/hashfile`, an unknown path → empty); `test_real_follows_symlink_inside_root` (`/etc/linuxmint/info` → `/etc/caramos/identity/info` gives the file under the fake root, not the host's).
  - The existing install tests: the six packages go into two fake roots, one per edition, each after `root.mint(<edition>)`; `test_seed_in_fakeroot.py` calls `root.mint()` first. Task 4's guard then changes no test here.
- [ ] **Step 2: Run and see them fail.** `make -C packages/caramos-desktop test` → import errors for `fakepkg` and `maintscripts`.
- [ ] **Step 3: Implement** the tool, the fixtures, the stubs, `debian/*`, the workflow lines. In `README.md`, a section "How content gets into a package" with the table of S1.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass; commit, then `make -C packages/caramos-desktop lp-build` → six debs, lintian clean (a new warning is fixed, or overridden with its reason).
- [ ] **Step 5: Commit.** `[build] caramos-desktop: maintainer scripts composed at build time, fixtures and stubs for phase 2b`.

### Task 2: Adoption of old files under `/etc` (stream A, size M; TC-MS-01..06)

**Files:**
- Modify: `lib/adopt.sh`
- Create: `tests/test_adopt.py`

**Interfaces:**
- Consumes: `composed_deb`, `failpoints`, `FakeRoot` (Task 1); `caramos_log`, `caramos_real`.
- `caramos_adopt_preinst PATH SHA256...`: does nothing when there is no regular file at PATH (a symlink is not one), or when PATH is already in the installed package's `${Conffiles}` (`dpkg-query` on `$DPKG_MAINTSCRIPT_PACKAGE`: dpkg handles its own conffile). A listed checksum: `mv -f` to `PATH.caramos-adopt`, log `adopt: took over`. Any other: log `adopt: kept user file`.
- `caramos_adopt_postinst PATH`: removes `PATH.caramos-adopt`; if PATH is missing, renames it back instead.
- `caramos_adopt_postrm PATH`: on `abort-install` and `abort-upgrade`, renames it back when PATH is missing (log `adopt: put back`), else removes it; on `purge`, removes it.
- After a killed run dpkg calls the preinst as `upgrade`, not `install` (checked 22/12), so the function does not look at `$1`.

- [ ] **Step 1: Write the failing tests** (`composed_deb` fakes in a traced `FakeRoot`, `UNATTENDED` unless said; old content `old`, package content `new`, table `{"/etc/t.conf": [sha256(old)]}`):
  - `test_ms01_unowned_file_outside_etc`: `/usr/share/caramos/x` with the package's content first → status `ii`, `dpkg -S` names the package, same bytes, no `adopt:` line.
  - `test_ms02_known_checksum`: → the file is `new`; no `t.conf.dpkg-dist`, no `t.conf.caramos-adopt`; stdout has `adopt: took over /etc/t.conf` and no `*** t.conf`. The same without `UNATTENDED`, stdin closed: same result.
  - `test_ms03_user_file`: content `mine` → the file stays `mine`, `t.conf.dpkg-dist` is `new`, stdout has exactly one `adopt: kept user file /etc/t.conf`. Upgrade to version 2: still `mine`, no second line.
  - `test_ms04_fail_at_preinst`: exit status not 0, the file is `old`, no `.caramos-adopt`.
  - `test_ms05_fail_at_unpack`: the same, and stdout has `adopt: put back /etc/t.conf`; then `--configure -a` exits 0 and a new install ends `ii` with `new`.
  - `test_ms06_fail_at_postinst`: status `iF`; `--configure -a` → `ii`, `new`, no `.caramos-adopt`.
  - `test_killed_after_preinst` (Review Focus 1): after `fail_at="kill"` the old content is in `.caramos-adopt`; `--configure -a` exits 0; a new install ends `ii` with `new` and no `.caramos-adopt`.
  - `test_upgrade_that_adds_the_file`: version 1 without `/etc/t.conf`, version 2 with it, `old` on disk → adopted as in MS-02.
  - `test_reinstall_after_remove`: remove (status `rc`), then install version 2 → `new2`, no `adopt:` line.
  - `test_symlink_left_alone`: `/etc/t.conf` → `/etc/other` → `/etc/other` unchanged, no `.caramos-adopt`.
  - `test_purge_leaves_nothing`: `leftovers()` is empty.
  - `test_every_taken_over_file_has_history`: every regular file under `/etc` in the six real debs that `research/takeover-paths.txt` lists has a row in `data/known-checksums.tsv` (empty today; it keeps 2c and 2d honest).
- [ ] **Step 2: Run and see them fail** (`-p 'test_adopt.py'`): MS-02, 03, 05 and the kill case fail with the stub.
- [ ] **Step 3: Implement** `lib/adopt.sh`.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: adopt old /etc files by checksum (TC-MS-01..06)`.

### Task 3: Putting other packages' originals back (stream A, size S; the shared part of TC-MS-18)

2c uses this twice, in `caramos-branding` (identity files, `99_linuxmint.conf`, `50_linuxmint.cfg`, `/etc/default/grub`) and in `caramos-settings-common` (zram), so the function is written once here.

**Files:**
- Modify: `lib/originals.sh`
- Create: `tests/test_originals.py`

**Interfaces:**
- `caramos_put_back PATH OWNER SUFFIX SHA256...`; the file on disk is `PATH`, or `PATH` + SUFFIX when SUFFIX is not `-`:
  1. no file: nothing to do. `caramos_recorded_md5 OWNER PATH` empty: log `original: no record of`. Its md5 equals the record: nothing to do;
  2. SUFFIX `-` and the checksum not listed: log `original: kept user file`. A diverted original (SUFFIX not `-`) needs no listed checksum: nobody reads it (4.1.1);
  3. the first file `/usr/share/caramos/originals/*/PATH` whose md5 is the record replaces it (temporary file in the same folder, mode of the old file, `mv`): log `original: put back`; none: `original: no copy of`.
- Lines of `debian/<binary>.originals` give calls with SUFFIX `-` and the checksums of S3. A diverted original is a call in the package's own postinst.

- [ ] **Step 1: Write the failing tests** (a fake owner package with the conffile `/etc/o.conf` = `mint`; `composed_deb` with `originals="/etc/o.conf owner\n"`, a reference copy `mint` under `originals/22.3/`, one `other` under `originals/22.4/`, and its own drop-in `/etc/o.conf.d/99_zz.conf`):
  - `test_known_content_put_back`: disk holds a listed CaramOS content → afterwards the bytes are `mint` and the md5 equals the owner's Conffiles entry; then the owner's version 2 with a new conffile installs **without** `UNATTENDED`, stdin closed → exit 0 and no question.
  - `test_drop_in_is_there_first`: a wrapped `mv` in the test's PATH records that `99_zz.conf` existed when `o.conf` was replaced.
  - `test_user_content_kept` (exact log line), `test_already_original_is_silent`, `test_no_matching_copy_left` (the owner records another md5 → the file is unchanged, the log line has that md5, exit 0).
  - `test_diverted_original`: SUFFIX `.distrib`, content in no list → put back at `/etc/o.conf.distrib`; `/etc/o.conf` untouched.
  - `test_ucf_record`: OWNER `ucf`, `/var/lib/ucf/hashfile` holding `<md5 of mint>  /etc/default/grub` → a known CaramOS `/etc/default/grub` gets `mint` back; an unknown one stays, with its log line.
  - `test_reinstall_changes_nothing`: installing the package again leaves the inode as it was.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: put another package's original back by dpkg's or ucf's md5 (shared part of TC-MS-18)`.

### Task 4: Edition guard (stream B, size S; TC-MS-11)

**Files:**
- Modify: `lib/edition.sh`, `tools/build/piuparts-base.sh`, `tools/build/README.md`
- Create: `tests/test_edition_guard.py`

**Interfaces:**
- `caramos_edition_guard "Cinnamon Xfce"` reads `EDITION=` of `$(caramos_real /etc/linuxmint/info)`, with or without quotes. Not listed: exit 1 with, on stderr, `<package>: this package is for Linux Mint <Cinnamon or Xfce>; /etc/linuxmint/info says EDITION="<value>". Nothing was changed.` No file or no value: the same with `/etc/linuxmint/info names no edition`.
- Decision: the guard runs for `install`, not for `upgrade`. On a machine that already has the package, refusing an update would leave dpkg half-done on an unattended machine (anti-goal of design 2), and the check before the first install has already happened.
- `mint-meta-core` depends on the virtual package `mint-info`, which several editions provide, so the piuparts edition bases install `mint-info-<edition>` by name.

- [ ] **Step 1: Write the failing tests:**
  - `test_ms11_mate_refused`, for each of the six real debs alone, after `root.mint("MATE")`: exit status not 0; stderr has `EDITION="MATE"` and the package's name; status `""` or `un`/`in`; `leftovers()` holds only the info file; `var/lib/dpkg/diversions` has no line with `caramos`.
  - `test_other_edition_refused`: `caramos-settings-cinnamon` on `Xfce`, and the reverse. `test_right_edition_installs`: common and branding on both, the edition packages on their own.
  - `test_no_info_file_refused`; `test_unquoted_edition` (`EDITION=Cinnamon` is accepted).
  - `test_info_diverted_by_branding`: `/etc/linuxmint/info` is a symlink to `/etc/caramos/identity/info` in the fake root (`Xfce`) → `caramos-settings-xfce` installs.
  - `test_upgrade_never_refused`: installed on `Cinnamon`, `EDITION` changed to `MATE`, version 2 → `ii`.
- [ ] **Step 2: Run and see them fail. Step 3: Implement**, and add `mint-info-${edition}` to the two package lists of `piuparts-base.sh` (install and `dpkg-query -W`), with a line in `tools/build/README.md`. The cache key of `desktop-piuparts.yml` already contains the script's hash, so new bases are built.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass; in the PR, `desktop-piuparts` is green for both editions (it proves the guard on a real Mint base).
- [ ] **Step 5: Commit.** `[build] caramos-desktop: every package refuses the wrong Mint edition (TC-MS-11)`.

### Task 5: Diversions and patches that survive updates (stream B, size L; TC-MS-08, 09, 10)

**Files:**
- Modify: `lib/divert.sh`, `lib/patches.sh`
- Create: `tests/test_patches.py`

**Interfaces:**
- `caramos_divert PATH SUFFIX`: `dpkg-divert --package <this package> --divert PATH+SUFFIX --rename --add PATH`, fine to run again. A `LOCAL` diversion of PATH to the same name (what migrations made) is taken over without moving a file (`--local --no-rename --remove`, then `--no-rename --add`). Diverted by another package, or locally to another name: log `divert: … left alone` and change nothing. `caramos_undivert PATH SUFFIX`: `--rename --remove`, only for this package's own diversion. dpkg-divert's output is parsed only under `LC_ALL=C`.
- The manifest the build tool installs, `/usr/share/caramos/patches/<binary>/manifest`: `<name>TAB<target path>TAB<owner>`; the patches next to it as `<name>/<series>.patch`.
- `caramos_patches_apply`, for each manifest line: `caramos_divert TARGET .real`, then build TARGET:
  1. no `TARGET.real` (the owner is not installed): remove TARGET;
  2. md5 of `TARGET.real` differs from `caramos_recorded_md5 OWNER TARGET` (a 1.x machine: a migration edited the file in place): TARGET is a copy of it, log `patch: waiting for …`. The machine keeps what it has; the owner's next update brings a clean original and the trigger patches that;
  3. else try the patch of the owner's own series (major.minor of `${Version}` without epoch), then the older series, newest first, with `patch --batch --forward --fuzz=0 --silent --reject-file=- --output=<tmp> TARGET.real <file>`: the first that applies wins, log `patch: applied <name> (<series>)`; none: a copy of `TARGET.real`, log `patch: skipped <name>, using upstream`.
  TARGET is always a new file with the mode of `TARGET.real`, renamed into place. Afterwards every `.real` diversion of this package whose path is not in the manifest is undone, so a patch dropped by a newer version leaves nothing.
- `caramos_patches_remove`: for each `.real` diversion of this package, remove TARGET, then `caramos_undivert`.
- For 2d: the daily CIN-01 check calls `patch` with the same options. For 2d too (requirement I1 in `plan-phase-2.md`): caramos-ota's `cinnamon_patches.restore` skips a file when `identity.diverted_by(root, <path>)` is `caramos-settings-cinnamon`; that covers seeded and handed-over machines alike.

- [ ] **Step 1: Write the failing tests** (a fake `cinnamon-common` `6.6.4+zena` owning `/usr/share/cinnamon/js/a.js`, 30 lines; a `composed_deb` with one patch `big-icons`, series `6.6`, that changes line 15):
  - `test_ms08_owner_update_is_patched_again`: after the install `dpkg-divert --list` has `diversion of …/a.js to …/a.js.real by <package>`, TARGET holds the patched line, `.real` is the owner's file (md5 equals the record). Upgrade the owner to `6.6.9+zena`, which adds a line at the top: TARGET has the new line and the patched line, stdout has `patch: applied big-icons (6.6)`.
  - `test_ms09_patch_does_not_fit`: the owner's new version changes line 14 → TARGET equals `.real` byte for byte, stdout has `patch: skipped big-icons, using upstream`, dpkg exits 0, both packages `ii`.
  - `test_ms10_remove_and_purge`: after a remove: no diversion of the package, TARGET is the owner's file, no `.real`; after a purge: `leftovers()` holds only the owner's files. Repeated for a package removed while the patch was skipped.
  - `test_edited_original_served_as_is` (Review Focus 2): TARGET edited on disk before the install → TARGET keeps the edited content once, stdout has `patch: waiting for big-icons`; the owner's next update → patched.
  - `test_local_diversion_taken_over` (Review Focus 2): a `--local` diversion of `/usr/bin/tool` to `/usr/bin/tool.distrib` with a wrapper at the path; `caramos_divert /usr/bin/tool .distrib` in an own postinst → the diversion now belongs to the package and both files are unchanged. A diversion by another package → the log line, nothing changed, exit 0.
  - `test_older_series_is_tried`: owner `6.8.0`, only `6.6.patch`, unchanged context → `patch: applied big-icons (6.6)`.
  - `test_owner_not_installed`: installs; TARGET does not exist; installing the owner later gives the patched TARGET.
  - `test_dropped_patch_is_undone`: version 2 of the package without the patch → no diversion, TARGET is the owner's file.
  - `test_mode_kept`: a 0755 owner file gives a 0755 TARGET. `test_fail_at_postinst_then_configure`: `iF`, then `--configure -a` → `ii` and patched.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass, with no write outside the fake root.
- [ ] **Step 5: Commit.** `[build] caramos-desktop: patches on diverted files, applied again by a trigger (TC-MS-08..10)`.

### Task 6: Seeds from released ISOs (stream C, size M)

A seed is the small part of a released image that migrations read or CaramOS wrote. It is what makes the replay possible without 100 GB of ISOs.

**Files:**
- Create: `tools/build/adoption/{__init__.py,iso_seed.py,seed_pack.py,README.md}`, `tools/build/adoption/range/{Dockerfile,extract.sh}`, `tools/build/adoption/iso-seeds.tar.xz`
- Create: `tools/build/tests/test_adoption_seed.py`

**Interfaces:**
- `SEED_DIRS`: `/etc/{dconf,skel,xdg,apt/sources.list.d,apt/keyrings,X11/Xsession.d,default,profile.d,lightdm,firefox,systemd,linuxmint,caramos-app-center}`, `/usr/local/{bin,sbin,libexec,share/applications}`, `/usr/share/{glib-2.0/schemas,applications,nemo/actions,cinnamon-background-properties}`, the four patched applets under `/usr/share/cinnamon/applets/`. `DENIED`: the paths of "Secrets" above, and `/etc/passwd`, `/etc/group`; an allowed folder never brings them in.
- `seed_paths(trees: list[Path]) -> list[str]`: `SEED_DIRS`, `/usr/bin/caramos-theme-apply`, caramos-ota's `migrations.json` and `state.json`, and every absolute file path written as a string literal in the migrations of any released tree (`ast`), so that a migration never skips its work only because the seed lacks a file.
- `extract(image: Path, out: Path, paths: list[str]) -> None`: LBA of `/casper/filesystem.squashfs` from `xorriso -find … -exec report_lba`, then `unsquashfs -no-xattrs -offset <LBA*2048>`, without copying the squashfs.
- `extract_remote(url: str, out: Path, paths: list[str]) -> int`: the same in the container of `range/` (`nbdkit curl` + `nbdfuse`, `--device /dev/fuse --cap-add SYS_ADMIN`); returns the bytes fetched. Only Task 9 calls it with a SourceForge address.
- `Seed` (JSON in the pack's `index.json`, one per `<release>-<edition>`): `release`, `edition`, `iso_bytes`, `source` (`local` or the URL), `fetched_bytes`, `files: {path: {sha256, mode, recorded_md5}}`, `links: {path: target}`, `dirs` (folders named by a literal that exist in the image; the replay creates them empty), `packages: {name: version}` from the image's dpkg status. A file over 1 MiB, and any `.png`, `.jpg` or `.gresource`, keeps its checksum only. `recorded_md5` is dpkg's record when a package owns the file.
- `seed_pack.py`: `add(pack, seed, tree)`, `load(pack) -> dict[str, Seed]`, `unpack(pack, key, out)`: one `tar.xz` holding `index.json` and `blobs/<sha256>`, written in a fixed order with fixed times, so the same seeds give the same bytes. Measured on both 1.5.4 editions: 1.2 MB; 32 seeds are expected at 3–6 MB. Over 10 MB: stop and trim `SEED_DIRS`.
- CLI: `python3 -I tools/build/adoption/iso_seed.py add --iso FILE --release V --edition E` and `... fetch --release V --edition E [--base-url URL]`.

- [ ] **Step 1: Write the failing tests** (a small ISO made in the test with `mksquashfs` and `xorriso`): `test_extract_listed_paths_only`; `test_denied_paths_never_extracted` (`etc/shadow`, `etc/veyon/keys/x` in the image → in neither the tree nor the index); `test_literals_become_seed_paths` (a fake migration with `Path("/usr/share/x/y.conf")` → listed); `test_links_and_dirs_recorded`; `test_recorded_md5` (a fake `md5sums` and Conffiles entry); `test_pack_is_reproducible` (two runs, same bytes); `test_pack_deduplicates`. `test_remote_equals_local` serves the ISO from a local HTTP server with `Range` support written in the test and compares both trees; it needs Docker and network for the image, so it runs only with `CARAMOS_RANGE_TEST=1`, and once by hand here.
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: Run** the tests, then add the two local ISOs (`CaramOS-1.5.4-cinnamon-amd64.iso`, `CaramOS-1.5.4-xfce-amd64.iso`, read-only in the main checkout). Check `test_remote_equals_local` with the real 1.5.4 Cinnamon ISO behind the local server: the trees are equal, and the bytes fetched are written in the README. `python3 -I` a listing of the pack: no denied path, no user name, no key.
- [ ] **Step 5: Commit.** `[build] Adoption seeds: the small part of a released ISO that migrations touch, with the two 1.5.4 images`.

### Task 7: Replay of every release over a seed (stream C, size L)

**Files:**
- Create: `tools/build/adoption/{releases.py,replay.py,replay_inside.py,observe.py,Dockerfile}`, `tools/build/adoption/releases.json`
- Create: `tools/build/tests/test_adoption_replay.py`

**Interfaces:**
- `releases.json`: `[{"version": "1.3.4", "commit": "<sha>"}]` in version order. `releases.py --write` makes it from git: every version of `packages/caramos-ota/debian/changelog` in the history of `HEAD`, at its `ota-*` or `v*` tag when there is one, else the commit that first set the version and, when the migrations differ, also the last commit that kept it. 1.0.5–1.0.9 cannot be had any more; the README says so.
- The image: `ubuntu:24.04` with `python3 dconf-cli dconf-gsettings-backend libglib2.0-bin dbus xfconf libxfconf-0-3 gettext patch`; a replay runs with `--network none`, as root inside the container, on the container's own file system. `apt-get`, `apt`, `apt-mark`, `systemctl`, `loginctl`, `update-grub`, `update-initramfs`, `gtk-update-icon-cache` are stubs that log and exit 0; `/var/lib/dpkg/status` is rewritten from the seed's package list; an account `qa` (uid 1000, home from the seed's `/etc/skel`, `caramos-theme-apply` run once) and the system account `lightdm` exist; for Cinnamon, `~/.config/cinnamon/spices/<uuid>/` files are made from the seed's `settings-schema.json` defaults, as Cinnamon does.
- Two chains per seed: **each** (every later release in order, then the branch's tree) and **jump** (the branch's tree at once). At each release its package files are copied by its `debian/install` and its own `MigrationRunner(...).run(current_version=..., target_version=...)` runs. The state is recorded after the seed and after each release.
- `observe.py`: `system_state(tracked) -> dict[path, sha256]` for the paths of `takeover-paths.txt` under `/etc`, `/usr/local` and `99_caramos.gschema.override` (folders expanded; without the installer's own files: `locale`, `hostname`, `hosts`, `localtime`, `timezone`, `locale.gen`, `locale.conf`); `settings_state() -> dict` in the form of S4: `dconf dump /` of `qa` (it includes the system's defaults, which is wanted here), the keys of CaramOS's gschema overrides through `gsettings get` with each desktop's `XDG_CURRENT_DESKTOP`, the xfconf defaults and the account's channels, spices, ini-like files and file checksums.
- `replay.py --seed KEY [--chain each|jump] --out DIR [--jobs N]` → `DIR/<seed>-<chain>.json` with the states and, per migration, `ok`, `failed: <message>` or `skipped: <log line>` (a log line with `missing`, `not installed`, `no readable`).

- [ ] **Step 1: Write the failing tests** (no Docker: `releases.py`, `observe.py` and the inside script against temp roots; one Docker test with a tiny seed and a fake release tree of two migrations, run where Docker exists and required in the workflow of Task 8): `test_releases_from_git` (a temp repository with a tag, an untagged version and a later commit under the same version → the three entries); `test_state_lists_tracked_files_only`; `test_gvariant_text_kept` (`uint32 5`, `@as []` come out as dconf prints them); `test_xfconf_array_form`; `test_spices_from_schema`; `test_chain_each_and_jump_differ` (a migration changed between two releases gives two contents); `test_failed_migration_reported_not_hidden`; `test_replay_is_deterministic` (two runs, same JSON).
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: Run** both chains for the two 1.5.4 seeds. Every `failed` and `skipped` line is explained in the PR, or the seed paths are extended until it is gone.
- [ ] **Step 5: Commit.** `[build] Replay every released caramos-ota over an ISO seed and record what CaramOS wrote`.

### Task 8: The tables and their checks (stream C, size M; TC-MS-16)

**Files:**
- Create: `tools/build/adoption/adoption_tables.py`, `tools/build/tests/test_adoption_tables.py`, `.github/workflows/adoption-tables.yml`, `packages/caramos-desktop/data/adoption-inputs.json`
- Modify: `packages/caramos-desktop/data/known-checksums.tsv`, `packages/caramos-desktop/data/old-defaults.json`

**Interfaces:**
- `build_tables(observations: list[Path], seeds) -> tuple[str, dict]`: S3 and S4 from the union of all states; a content whose md5 is the owner's `recorded_md5` is left out.
- `adoption-inputs.json`: `schema`, `seeds_sha256`, `seeds` (release, edition, `iso_bytes`, `source` of each), `releases` (version, commit), `migrations` (id → sha256 over its folder's files, `__pycache__` left out).
- CLI: `--write` (replays every seed and writes the three files), `--check` (the same into a temporary folder; exit 1 with a diff when a committed file differs), `--check-inputs` (no Docker, seconds: exit 1 naming each migration or release that is new or changed since the tables were written). `--tree DIR --label NAME` adds one more source folder, for contents read from an installed VM (2c's `/etc/default/grub`, builder decision B-grub).
- `test_adoption_inputs_current` runs `--check-inputs` in the PR check `qa-tools`, so a merge of `main` that brings a migration stays red until the tables are written again. It reads only tags that `HEAD` contains (`git tag --merged HEAD`), so a new release on `main` does not turn other PRs red.
- `adoption-tables.yml`: pull requests into and pushes to `caramos-1.7-packages` that touch `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/**`, `packages/caramos-desktop/data/**`, `tools/build/adoption/**` or the workflow; `fetch-depth: 0`; `--check` with `--jobs 4`.

- [ ] **Step 1: Write the failing tests:** `test_format` (header, tabs, order, 64 hex digits, sources); `test_dpkg_original_left_out`; `test_check_reports_a_missing_checksum` (one row deleted → exit 1 and the path); `test_changed_migration_makes_inputs_stale` (exit 1 and the id); and on the committed files, TC-MS-16 with values that do not come from the generator:
  - `test_ms16_lotus_source`: `/etc/apt/sources.list.d/fcitx5-lotus.list` has the checksum of the line hook 0150 writes today; after Task 9 also of the line without `arch=amd64`;
  - `test_ms16_overlay_files`: every file of `config/includes.chroot{,.xfce}` at tag `v1.5.4` that `takeover-paths.txt` lists under `/etc` and that no hook or migration changes has its checksum in the table;
  - `test_ms16_migration_values`: `/org/cinnamon/panels-height` has `['1:48']`; `/org/cinnamon/desktop/interface/cursor-theme` has `'Bibata-Modern-Classic'` and `'Bibata-Modern-Classic-CaramOS'`.
- [ ] **Step 2: Run and see them fail. Step 3: Implement**, then `--write` with the two 1.5.4 seeds.
- [ ] **Step 4: Run** `--check` twice → exit 0 both times; `make -C packages/caramos-desktop test` with the new tables → pass; the new workflow is green in the PR, its run time in the PR text.
- [ ] **Step 5: Commit.** `[build] Known-checksum and old-default tables, generated and checked in CI (TC-MS-16)`.

### Task 9: The full ISO run (stream C, size S, mostly waiting; only after the owner's OK)

**Files:** Modify: `tools/build/adoption/iso-seeds.tar.xz`, `packages/caramos-desktop/data/*`, `tools/build/adoption/README.md`.

- [ ] **Step 1: Wait for the owner's answer to "Cần anh quyết" 1.** Until then the tables cover the two 1.5.4 ISOs and every migration; nothing else in 2b, 2c or 2d waits for this task. TC-MS-16 is signed only after it (2e).
- [ ] **Step 2: Fetch** the 30 other seeds (1.0.1, 1.0.10, 1.0.11, 1.0.12, 1.0.16, 1.0.18, 1.0.19, 1.0.20, 1.3.0–1.3.11, 1.4.0, 1.5.0, 1.5.1, 1.5.2, 1.5.3.1; Xfce from 1.4.0), at most 4 at a time. Check each: the total size from `Content-Range` equals the size in the README's table, the volume is `CaramOS`, `/etc/caramos-release` (where the image has one) names the release. As a control, the 1.5.4 Cinnamon seed fetched from SourceForge equals the local one.
- [ ] **Step 3: `adoption_tables.py --write`,** and extend `test_ms16_lotus_source`. The PR says how many rows the older ISOs added, and lists the replays that failed or skipped, with the reason. The Cinnamenu 3.2 folder of old images (phase-2-notes 5) is named there.
- [ ] **Step 4:** when 1.6.0 (and later 1.7.0) has its ISO, the person who merges `main` runs `iso_seed.py add` or `fetch` and `--write` again; Task 12 puts this into the README's merge checklist.
- [ ] **Step 5: Commit.** `[build] Adoption tables from every released ISO, 1.0.1 to 1.5.4`.

### Task 10: The per-user step runner (stream D, size L; unit parts of TC-RUN-01, 09, 10, 15; TC-MS-15)

**Files:**
- Create, under `payload/caramos-settings-common/`: `etc/X11/Xsession.d/97caramos-user-steps`, `usr/lib/caramos/user-steps` (0755, `#!/usr/bin/python3 -IB`), `usr/lib/caramos/caramos_user_steps/{__init__,accounts,stamp,steps,decide,session,old_defaults,main}.py`
- Create: `tests/test_user_steps.py`, `tests/test_user_steps_snippet.py`

**Interfaces:**
- **The snippet** is sourced by Xsession under `set -e`, so nothing in it may fail or change the shell's arguments. It sets the desktop from `XDG_CURRENT_DESKTOP:DESKTOP_SESSION` (`*[Cc]innamon*`, `cinnamon2d` included, → `cinnamon`; `*[Xx][Ff][Cc][Ee]*` → `xfce`; anything else: nothing). The system's latest step is the highest number among `/usr/share/caramos/user-steps/[0-9][0-9][0-9][0-9]-{all,<desktop>}-*.py`, found by globbing (builder's choice in 4.3: the folder itself is the system side of the comparison, so no second file can go stale). It reads the stamp with the shell's `read`. When there is no stamp line for the desktop, or its number is lower, it runs `timeout 60 /usr/lib/caramos/user-steps "$desktop" </dev/null || true`. It starts no other process when the account is up to date.
- `accounts.py`: `read_accounts(path) -> Accounts | None` (S7; unreadable or malformed → None and one log line); `reference_date(root) -> datetime | None`: the time of `/var/lib/caramos/handover-done`, else `seeded.at` of `/var/lib/caramos-ota/migrations.json`; `system_ready(root) -> bool`: accounts.json, the done marker or a seeded ledger exists.
- `decide.py`: `decide(*, stamp, latest, account, home_older, accounts, ready) -> Decision(action, start, why)`, the first rule that fits:
  1. a stamp for this desktop → `run` from it;
  2. the system is not ready (packages there, handover not finished) → `wait`: change nothing, write no stamp;
  3. the uid is listed with this user name: mode `handover` → `run` from the baseline; mode `converted` → `convert` (Task 11);
  4. `~/.config/dconf/user` or `~/.local/state/caramos/login-actions.json` is older than the reference date → as rule 3 with the mode `system` of accounts.json, or `handover` with baseline 0 when there is no accounts.json;
  5. a new account → `stamp` at the latest, no step runs.
- `steps.py`: `find_steps(folder, desktop) -> list[Step(number, scope, name, path)]`, `latest(folder, desktop) -> int` (0 without steps). `main.py`: `main(argv, *, root=Path("/"), environ=None) -> int`: exit 2 on wrong arguments, else always 0; uid 0 does nothing. Steps run in number order. Before a step starts, its number and try count go into the stamp line, so a step killed by the 60-second limit counts as a try. A step that raises stops the run; the next login tries it again; after 3 tries it is given up with a log line and the next one runs. The stamp moves after each finished step, written with a temporary file and a rename. The last log line is `user-steps: finished in <n> ms`.
- `session.py`: S9. Commands run with the session's environment, stdin closed, 15 s at most each. `old_defaults.py`: `OldDefaults.load(path)` with `has_dconf(path, value)`, `has_xfconf(channel, property, value)`, `has_spice(uuid, key, value)`, `has_ini(file, section, key, value)`, `has_file(relative, sha256)`; a missing or broken file makes every answer False.

- [ ] **Step 1: Write the failing tests** (temp roots and homes; `dconf`, `xfconf-query` as fakes in the test's PATH that log their calls):
  - Decisions: `test_new_account_is_stamped` (steps 1, 2 for Cinnamon → stamp `cinnamon 2`, no step ran, log `new account`); `test_new_account_after_96_wrote_dconf` (RUN-01: `dconf/user` newer than the reference date → still new); `test_listed_account_starts_at_baseline`; `test_listed_uid_with_another_name`; `test_old_home_not_listed` (RUN-14's unit part); `test_old_home_on_a_seeded_system` (baseline 0); `test_waits_before_the_handover_is_done` (no stamp file afterwards); `test_broken_accounts_file` (as if absent, one log line).
  - Steps: `test_runs_only_newer_steps_in_order`; `test_other_desktop_steps_not_run` (an `xfce` step in a Cinnamon session; each desktop keeps its own stamp line); `test_failed_step_tried_three_times`; `test_hanging_step_given_up` (Review Focus 3: the process killed in the step, three times → the fourth login runs the next step); `test_full_disk_never_fails_the_login` (an unwritable state folder → exit 0); `test_stamp_above_latest` (an older package: nothing runs, the stamp stays); `test_unique_numbers` (the real folder: no number twice, every name fits the pattern).
  - Values: `test_follow_resets_an_old_default`, `test_follow_keeps_a_users_value`, `test_follow_keeps_a_looks_pick` (active.json there → False, nothing written; with `look=False` → reset); `test_wrong_clock_changes_no_choice` (Review Focus 4: files dated 1970, a value of the user's own → unchanged after the run); `test_real_dconf` (in `dbus-run-session`, with a system database and a user value: `dconf_read` and `follow_dconf` give what the fakes assume).
  - `test_no_dconf_update` (RUN-09's static part): no module, snippet or step contains `dconf update`, and no fake call was `dconf update`.
  - Snippet, run with `sh -e` on a copy whose folders point into the temp root: `test_up_to_date_login_starts_nothing` (strace-free: the runner is a stub that would leave a file; and the snippet takes under 200 ms, RUN-10); `test_password_login_runs_new_step` (RUN-15: no queue file, no automatic login → the runner is called); `test_numbers_0009_and_0010`; `test_other_session_ignored`; `test_runner_failure_does_not_stop_the_login`; `test_arguments_kept` (`$#` and `$1` unchanged).
  - `test_ms15_order_and_override`: from the real caramos-ota deb and `caramos-settings-common` deb, `97caramos-user-steps` sorts after `96caramos-login-actions` and `96caramos-cinnamon-effects` in byte order; caramos-ota's `Xsession.d` files name no `caramos-settings-*` package and no `/usr/share/caramos/` path; two overrides named `zz_caramos-ota.gschema.override` and `zz_caramos.gschema.override` that set the same key of a test schema, compiled with `glib-compile-schemas`, give the value of `zz_caramos` (`gsettings get`, memory backend).
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass; `make lp-build` → lintian clean.
- [ ] **Step 5: Commit.** `[build] caramos-settings-common: per-user step runner at every login (design 4.3; TC-MS-15)`.

### Task 11: The runner's conversion mode (stream D, size M; tested on VMs in phase 3)

**Files:**
- Create: `payload/caramos-settings-common/usr/lib/caramos/caramos_user_steps/convert.py`, `tests/test_user_steps_convert.py`
- Modify: `main.py` of the runner (the `convert` action)

**Interfaces:**
- `convert(session, *, root=Path("/")) -> None`, then `main` stamps both desktops at their latest step:
  1. **Save** into `~/.local/share/caramos/before-caramos/`: `dconf.ini` (`dconf dump /` with `DCONF_PROFILE=/usr/share/caramos/user-steps/user-only.dconf-profile`: a plain dump also holds the system's defaults, and loading it back would pin CaramOS's values), `xfconf/` (the account's `xfce-perchannel-xml/*.xml`), `spices/`, `panel/`, `info.json` (time, package version, desktop). Written into a temporary folder next to it and renamed at the end. When `before-caramos/` exists, this part is skipped.
  2. **Apply:** reset every dconf path in `default_keys(root) -> DefaultKeys(dconf: list[str], channels: list[str])` and every xfconf channel in it, then remove `~/.config/cinnamon/spices` and `~/.config/xfce4/panel`. `default_keys` reads what the packages ship: the keys of `/usr/share/glib-2.0/schemas/zz_caramos*.gschema.override` (schema path from `gsettings list-schemas --print-paths`), of `/etc/dconf/db/local.d/50-caramos-*`, and the file names under `/usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/`.
- A failure in part 1 stops before part 2: without the saved copy, nothing of the account changes; the next login tries again.
- `caramos-restore-mint-look`, which loads the copy back, is phase 3's.

- [ ] **Step 1: Write the failing tests:** `test_saves_then_applies` (the order of the calls and files, and the four saved parts); `test_saved_dump_has_only_the_users_values` (real dconf in `dbus-run-session` with a system database); `test_failed_save_changes_nothing`; `test_second_run_keeps_first_backup` (Review Focus 5: killed after half the resets; the second run leaves `before-caramos/` byte for byte and finishes the resets); `test_documents_untouched` (sha256 of `~/Documents` and `~/.mozilla`); `test_both_desktops_stamped`; `test_no_xfconf_on_cinnamon` (no `xfconf-query` → no error); `test_only_shipped_keys_reset` (a key CaramOS sets no default for stays).
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** `make -C packages/caramos-desktop test` → pass.
- [ ] **Step 5: Commit.** `[build] caramos-settings-common: conversion mode of the step runner, Mint's settings saved first (design 4.3)`.

### Task 12: The machinery together, and the record (stream F, size S)

**Files:**
- Create: `tests/test_machinery.py`
- Modify: `packages/caramos-desktop/README.md`, `docs/caramos-1.7-packages/README.md` (status, documents, merge checklist), `docs/caramos-1.7-packages/plan-phase-2.md` (2b done), `docs/caramos-1.7-packages/qa-runs/phase-2.md` (section "2b")

- [ ] **Step 1: Write the tests** on the six real debs, traced: `test_both_editions_install_and_purge` (after `mint(<edition>)`: all `ii`, then purge → only caramos-ota's files, the seed's two and `/etc/linuxmint/info` are left); `test_real_table_adopts`: a `composed_deb` that ships `/etc/dconf/db/local.d/00-caramos-theme` with the **real** table, over the 1.5.4 seed's own content of that file → taken over, no `.dpkg-dist`; the same with one byte changed → kept; `test_upgrade_to_next_test_build` (the same debs repacked at `~test1`: `ii`, no `adopt:` line, stamps and tables in place).
- [ ] **Step 2: Run** `make -C packages/caramos-desktop test` → pass; `desktop-piuparts` green.
- [ ] **Step 3: Docs.** README of the package: S1's table checked against the merged code, one worked example each for a file in `/etc`, a patch and a step. In the docs README's "Khi merge `main`" list: new migrations need `adoption_tables.py --write` (Docker, minutes), and a new ISO needs its seed first.
- [ ] **Step 4: Record** in `qa-runs/phase-2.md`, section 2b, with the CI runs: TC-MS-01..06, 08..11, 15, 16 (partial until Task 9), and the unit parts of RUN-01, 09, 10, 14, 15; what 2e still runs on VMs; the open points for 4b (below).
- [ ] **Step 5: Commit.** `[docs] 1.7 phase 2b: machinery done, how to add content, QA record`.

---

## What this plan leaves to others

- **2c:** contents, the identity diversions (`caramos_divert <path> .distrib` in `caramos-branding`'s own preinst, after `#CARAMOS#`), the reference copies, TC-MS-18, 20, 21, and the installed-VM contents of `/etc/default/grub` (B-grub).
- **2d:** the patch files, TC-MS-07, the five `LOCAL` diversions, caramos-ota's trigger rule of Task 5, the switch of CIN-01 to the patch files.
- **4b, the handover:** writing `accounts.json` (S7) with the baseline; removing leftover files whose content is in the table (S3; design 4.5 step 4); and reinstalling `cinnamon-common`, `nemo-data` and `mintreport` from the packages it downloaded, so that a 1.x machine gets clean originals under the diversions at once instead of at Mint's next Cinnamon update.
- **3, the conversion:** `accounts.json` with `converted`, `caramos-restore-mint-look`, RUN-11 and RUN-12 on VMs.
- **2e:** RUN-01, 09, 10, 15 and the MS gate on the ISO built from packages.

## Cần anh quyết

Cả hai mục đã làm theo phương án tôi khuyên, để không ai phải chờ. Anh chọn khác thì sửa theo cột cuối.

| Việc | Các cách | Đã chọn | Nếu anh chọn khác |
|---|---|---|---|
| **1. Lấy nội dung của 30 ISO cũ.** Máy mình chỉ còn hai ISO 1.5.4; các ISO khác chỉ có trên SourceForge. | **A.** Đọc đúng phần cần trong từng ISO qua mạng, khoảng 1–2 GB. **B.** Tải đủ 30 ISO, 94 GB, trong khi máy còn trống khoảng 40 GB. **C.** Chỉ dùng hai ISO 1.5.4. | **A.** Công cụ viết và thử với máy chủ giả trên máy mình trước. Lần đọc thật từ SourceForge (việc 9) **chờ anh đồng ý**. | **B:** phải tải và xóa từng ISO, mất nhiều ngày. **C:** bỏ việc 9; máy cài từ ISO cũ có thể giữ lại vài file cấu hình cũ, vẫn chạy nhưng không nhận bản mới của các file đó. |
| **2. Để phần trích từ các ISO trong repo**, một file nén khoảng 3–6 MB, không có mật khẩu hay dữ liệu cá nhân. | **A.** Đưa vào repo. **B.** Chỉ giữ trên máy mình. | **A.** Nhờ vậy CI tự kiểm được bảng mỗi khi có migration mới. | **B:** repo nhẹ hơn, nhưng mỗi lần gộp `main` phải có máy này mới làm lại được bảng, và CI chỉ báo bảng đã cũ chứ không tự kiểm được nội dung. |
