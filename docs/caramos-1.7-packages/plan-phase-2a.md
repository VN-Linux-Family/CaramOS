# CaramOS 1.7 packages, phase 2a (foundations): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Tóm tắt cho anh.** Đây là phần đầu của giai đoạn 2 (bản đồ cả giai đoạn ở `plan-phase-2.md`). Chưa có file cấu hình nào vào gói ở phần này. Phần này làm cho caramos-ota và các bước dựng sẵn sàng, gồm 12 việc, mỗi việc một PR vào `caramos-1.7-packages`:

- caramos-ota biết chạy trên máy dựng từ gói: tạo sổ migration khi máy chưa có, ghi tên hệ điều hành theo hai cách (máy 1.x như hôm nay, máy có chuyển hướng thì ghi vào `/etc/caramos/identity/`), và lần kiểm hằng ngày nâng mọi gói của PPA CaramOS đã cài;
- mọi bản dựng từ nhánh tự mang số `1.7.0~test<N>-0caramos1`, rồi mới thêm mức sàn `caramos-ota (>= 1.7.0~)`;
- CI kiểm thêm: luật của gói, piuparts, không vòng phụ thuộc;
- `RELEASE_HISTORY` tự tạo từ changelog, nên bước phát hành 1.7.x bớt một bước;
- cảnh báo khi Ubuntu hay Mint có bản mới hơn các gói CaramOS dựng lại (opensc, xfdesktop4 trước);
- khóa của kho Mint, để bước kiểm bản vá Cinnamon hằng ngày kiểm được chữ ký;
- bản thử caramos-ota đầu tiên lên PPA thử (anh đã tạo ngày 21/12), cài thử trên VM.

Không việc nào tới máy người dùng. Không việc nào cần anh làm.

**Goal:** caramos-ota and the build tools are ready for package-built systems (H_seed of design 4.1.2, 4.1.1, 4.1.3), every build from the branch is a test build, the metas, `caramos-settings-common` and `caramos-branding` carry the floor `caramos-ota (>= 1.7.0~)` and still install in CI, and phase 2's other foundations (RELEASE_HISTORY, alerts, Mint key) are in.

**Architecture:** caramos-ota gains three stdlib modules in `caramos_ota_update/` (`seed.py`, `identity.py`) and a rewritten `caramos_ota/own_apps.py`, plus one executable `usr/lib/caramos-ota/caramos-package-helper` that maintainer scripts call. A new `tools/build/` folder holds the branch-build stamping and the local repository writer, used by `scripts/ota_bootstrap.sh`, `pr-checks.yml` and a new path-filtered `desktop-piuparts.yml`. The caramos-desktop fake-root tests extract (never install) the stamped caramos-ota into the fake root, so the seeding helper runs for real there. `RELEASE_HISTORY` becomes a generated module from notes blocks in caramos-ota's changelog. Alerts and the `InRelease` check live in `tools/qa/`.

**Tech Stack:** Python 3.12 stdlib (`unittest`), bash, debhelper-compat 13, dpkg/fakeroot/strace (the phase 1 harness), `dpkg-scanpackages`, piuparts (noble), `gpgv`, GitHub Actions (`ubuntu-24.04`), Launchpad PPAs (`dput`), libvirt VMs (`/home/dungleviet/caramos-dev`, `packages/caramos-ota/VM_DEV_WORKFLOW.md`).

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1.1, 4.1.2, 4.1.3, 4.1.4, 4.4, 4.8, 4.9, section 6 phase 2 items 3, 5, 6, 8, 9, section 8; `docs/caramos-1.7-packages/qa.md` 2.6, 2.7, 3.2, TC-PKG-06, 07, 10, 11, 12, 13, TC-MS-12, 13, 14, 17, 19, TC-ID-03, 07, TC-OTA-05, 11, TC-REL-05, TC-CIN-01; `research/phase-2-notes.md` 2, 3, 6, 7, 11, 12.

## Global Constraints

Copied from the spec; binding.

- **Versions** (design 4.8, qa 2.7): noble only, no series suffix. Test builds carry `~testN` (`1.7.0~test1`), which sorts below the release of the same number. "A dependency floor ends in `~` (`caramos-ota (>= 1.7.0~)`), so test builds satisfy it as well."
- **Every build from the branch is a test build** (design 4.8): "An ISO, a CI job or a VM build made from `caramos-1.7-packages` stamps `<base>~test<N>-0caramos1` on caramos-ota and `caramos-desktop` in a copy, never committed, as `make upload-test` of both packages does for uploads. `<base>` is the version at the top of `caramos-desktop`'s changelog (`1.7.0` today)." "A build with no upload (a pull request's CI run, a local ISO) uses N=0: `upload-test` refuses N=0, so `~test0` can never be uploaded." "CI and piuparts install from a local repository holding the caramos-ota just built under that number, never from a PPA." "Phase 2 makes `scripts/ota_bootstrap.sh` and the CI jobs stamp the number before it adds the floor."
- **PPAs** (design 6 item 6, qa 2.7): caramos-ota test builds go only to `ppa:vietnamlinuxfamily/caram-os-test` (`make -C packages/caramos-ota upload-test N=<n>`), created by the owner on 21/12; `make upload` refuses any version with a `~`. Until 1.7.0, `caramos-desktop` test builds go to the main PPA `ppa:vietnamlinuxfamily/caram-os` (`make -C packages/caramos-desktop upload-test N=<n>`), which "is safe only while no machine has a caramos-desktop package". No test build of a package installed on user machines reaches the main PPA.
- **Upload order** (design 4.5, 4.9): `caramos-desktop` first, wait until Published, then caramos-ota.
- **Nothing reaches users' machines before 1.7.0** (design 6): 1.6.x keeps shipping from `main` the old way. Phase 2 changes no user machine, except through packages nobody has installed (`caramos-desktop` `~test` builds).
- **caramos-ota** "never depends on `caramos-desktop`" (4.1.2); "no file path may be shipped by both caramos-ota and a `caramos-desktop` package", and no command name either (4.1.4).
- **OTA path** (4.1.3): "upgrades every installed package whose newer candidate comes from the CaramOS PPA"; "it never installs a package that is not there, skips held packages and those dpkg has not finished, and a failure never fails the check." The per-release package list is phase 4a.
- **Identity writer** (4.1.1): "Without the diversions ... it writes as today, through base-files' `/etc/os-release` symlink into `/usr/lib/os-release` ... It never replaces that symlink with a file." "With the diversions ... it writes `/etc/caramos/identity/*` atomically (temporary file + rename), never through a symlink." Mint's fields come "from caramos-ota's own table", never from the diverted originals; "the code reads the Ubuntu codename through one function" (G3).
- **Seeding** (4.1.2): when there is no ledger, `caramos-settings-common`'s postinst calls a caramos-ota helper that writes `/etc/caramos-release` and seeds `migrations.json` "with every timestamp migration marked 'superseded by package', and records in the ledger that it was seeded".
- **Maintainer scripts** take every path through `$DPKG_ROOT` (design 4.2, A6) and never call `apt`, `apt-get` or `apt-mark` (TC-MS-14).
- **Builds** like Launchpad: no network, no `python3-gi`, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8` (qa 2.6). New caramos-ota tests run inside that build too (`dh_auto_test`), so they need neither network nor gi.
- **Docs**: the design and qa documents are kept in English (`design.md`) and Vietnamese (`design.vi.md`, `qa.md`, `README.md`, `release-process.md`); a change to one language's document changes the other in the same PR. PR bodies start with a Vietnamese summary.
- **Branches**: every task is a branch from the latest `caramos-1.7-packages` and one PR into it, never stacked on an unmerged branch. Exception, Task 11 only: a second PR into `main` carries the scheduled workflow, because GitHub runs schedules only from `main` (design 6 item 10). Merge only when every check is green, with the gated one-liner (`.../memory/feedback-ci-green-before-merge.md`).
- **Commits**: prefix `[build]`, `[config]` or `[docs]`; end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No session links, no model names elsewhere.
- **VMs** (qa section 1): steps inside a VM run as scripts copied into it (`vm-dev.sh run` / `vmcheck.sh`), never typed over ssh; `mkdir /tmp/claude-1001/s/994752729997/scratchpad/vm-locks/<vm>.d || exit 1`, write the session name into `owner`, remove when done; revert or delete only your own snapshots; test VMs are fresh installs of the latest release. `caramos-real` is not used in 2a.
- **Secrets**: captured or committed data never holds `/etc/shadow`, `/etc/gshadow`, `/etc/machine-id`, ssh host keys, `NetworkManager/system-connections` or GPG passphrases.

**How each task stays away from user machines:** Tasks 1, 7 change tests only. Tasks 2, 8, 9, 10, 11 change build, CI or QA tools that never run on a machine. Tasks 3, 4, 5 change caramos-ota code that reaches machines only in a caramos-ota release, and on this branch that is 1.7.0 (phase 4a); `make upload` refuses `~`, and any upload from the branch is `~test` to the test PPA. Task 6 changes `caramos-desktop`, which no machine has. Task 12 uploads `~test` builds to the PPAs of the rule above and installs them on test VMs only.

## Review Focus

1. **The seed never touches a 1.x machine's history:** with a ledger, or with `/etc/caramos-release` and no ledger (a 1.0.x machine), the helper writes nothing (Task 3 `test_seed_skips_existing_ledger`, `test_seed_skips_existing_release_file`; Task 6 MS-13 in the fake root).
2. **On a 1.x machine the identity writer behaves exactly as today:** same bytes, written through base-files' `/etc/os-release` symlink, which stays a symlink (Task 4 `test_direct_mode_same_as_today`, `test_direct_mode_keeps_os_release_symlink`).
3. **The OTA path only upgrades:** never an absent package, never a held or half-installed one, never caramos-ota or the App Center, only candidates from a CaramOS PPA, and packages apt marked automatic stay automatic (Task 5 tests, one per rule).
4. **A branch build can never pass for a release:** `--auto` stamps only while caramos-ota is below `<base>~`, so it switches itself off once 1.7.0 is prepared, and N=0 builds cannot be uploaded (Task 2 `test_auto_stops_after_release`, `test_upload_test_refuses_n0`).
5. **The generated `RELEASE_HISTORY` is the hand-written one:** the 1.6.x Update Center rows stay identical, for every entry, not only the three of TC-REL-05 (Task 10 `test_generated_equals_hand_written`).

---

### Task 1: Harness and lint ready for real maintainer scripts

The first maintainer script arrives in Task 6; phase-2-notes 2, 3 and the harness lines of 11 list what the phase 1 harness and lint still miss.

**Files:**
- Modify: `packages/caramos-desktop/tests/harness.py`
- Modify: `packages/caramos-desktop/tests/dpkg_root_lint.py`
- Modify: `packages/caramos-desktop/tests/test_harness.py`, `packages/caramos-desktop/tests/test_dpkg_root_lint.py`

**Interfaces:**
- `TRACED` gains `rmdir,truncate,ftruncate,fchownat,chown,lchown`; strace runs with `-y`, so `written_paths` resolves `openat(3</abs/dir>, "x", ...)` and relative names against the descriptor's path and the process's cwd (track `chdir`/`fchdir` per pid).
- `FakeRoot.argv` adds `--path-include=*` after the host configuration (a minimized host image must not drop files from the fake root).
- `FakeRoot.dpkg` failures: when dpkg fails before any write, the assertion message includes dpkg's stderr.
- Fakeroot missing: the traced tests fail in CI (`CI` set) instead of skipping, like `require_strace`.
- Lint: a path inside single quotes after `$DPKG_ROOT` (`'$DPKG_ROOT/etc/x'`) is reported (the shell does not expand it); a dpkg tool name inside a quoted string no longer suppresses the check; `TOP_DIRS` adds `lib64`, `run`, `tmp`.

- [ ] **Step 1: Write the failing tests.**
  - `test_harness.py`, each with a fake package built in the test (`dpkg-deb -b`) whose postinst acts on `<outside>`, a temp dir outside the fake root whose path is written into the script: `test_relative_write_outside_is_seen` (`cd <outside> && : > x` → `outside()` lists `<outside>/x`); `test_dirfd_write_outside_is_seen` (a Python one-liner doing `os.open("x", ..., dir_fd=os.open("<outside>", os.O_RDONLY))`); `test_rmdir_outside_is_seen`; `test_truncate_outside_is_seen` (`truncate -s0 <outside>/f`); `test_chown_outside_is_seen` (`chown $(id -u) <outside>/f`); then `test_path_include_given` (`"--path-include=*" in FakeRoot(...).argv("-i", "x.deb")`) and `test_failure_message_has_stderr` (a deb dpkg rejects before writing → the AssertionError text holds dpkg's stderr).
  - `test_dpkg_root_lint.py`: `test_single_quoted_dpkg_root_is_reported` (`echo x > '$DPKG_ROOT/etc/y'` → reported); `test_tool_name_in_string_does_not_hide` (`echo "run dpkg-divert later"; cp x /etc/y` → `/etc/y` reported); `test_lib64_run_tmp_checked` (`rm /run/x`, `ls /lib64/x`, `: > /tmp/x` → three reports); and the existing passing cases stay passing.
- [ ] **Step 2: Run and see them fail.** `cd packages/caramos-desktop && python3 -B -m unittest discover -s tests -p 'test_harness.py' -v` and `-p 'test_dpkg_root_lint.py'` → the new tests fail.
- [ ] **Step 3: Implement** in `harness.py` and `dpkg_root_lint.py`.
- [ ] **Step 4: Run the whole suite.** `make -C packages/caramos-desktop test` → all pass (the existing install/purge tests too, now under `-y`).
- [ ] **Step 5: Commit, PR, merge when green.** `[build] caramos-desktop tests: harness sees dirfd writes, rmdir, truncate, chown; lint closes three gaps`.

### Task 2: Every build from the branch is a test build

**Files:**
- Create: `tools/build/stamp_test_build.py`, `tools/build/tests/test_stamp_test_build.py`, `tools/build/README.md`
- Modify: `scripts/ota_bootstrap.sh` (`build_caramos_ota_deb`)
- Modify: `packages/caramos-desktop/Makefile` (`test`)
- Modify: `.github/workflows/pr-checks.yml` (jobs `ota`, `ota-launchpad`, `desktop-launchpad`; `qa-tools` also runs `tools/build/tests`)
- Modify: `docs/release-process.md` (one line under 1.7.x: branch builds stamp themselves), `docs/caramos-1.7-packages/README.md` (same line)

**Interfaces:**
- `read_version(changelog: Path) -> str`: the version on the first line.
- `base_version(desktop_changelog: Path) -> str`: from `<base>-0caramos1`; `ValueError` unless the version matches `^\d+(\.\d+)+-0caramos1$` (no `~`).
- `test_version(base: str, n: int) -> str` → `f"{base}~test{n}-0caramos1"`; `ValueError` for `n < 0`.
- `should_stamp(ota_version: str, base: str) -> bool`: `dpkg --compare-versions <ota_version> lt <base>~`.
- `stamp_tree(tree: Path, n: int, *, auto: bool) -> dict[str, str]`: package → new version, for `tree/packages/caramos-ota/debian/changelog` and `tree/packages/caramos-desktop/debian/changelog` (whichever exist; the desktop changelog must exist, it gives the base, and with `auto=True` the caramos-ota changelog must exist too, it decides). Only the version in the first line changes. With `auto=True` and `should_stamp` false, returns `{}` and changes nothing.
- CLI: `python3 -I tools/build/stamp_test_build.py --tree DIR (--n N | --auto)`. `--auto` takes N from `CARAMOS_TEST_N` (default `0`). Prints one line per stamped package, `caramos-ota 1.7.0~test0-0caramos1`, or `not stamped: caramos-ota 1.7.0-0caramos1 is not below 1.7.0~`. Exit 0; exit 2 on a bad N, a missing or bad changelog.
- Decision (recorded in the README): stamping changes only the two changelogs, as `upload-test` does today; `PRODUCT_VERSION`, `TOOL_VERSION` and `scripts/config.sh` keep the branch's numbers. The existing `upload-test` targets stay as they are (TC-PKG-13 pins them).
- Callers:
  - `build_caramos_ota_deb` copies `packages/caramos-ota` (without `dist-testkit`) and `packages/caramos-desktop/debian/changelog` into a temp tree, runs `stamp_test_build.py --tree <tmp> --auto`, builds there with the testkit, and copies the `.deb` into `packages/caramos-ota/dist-testkit/` as before. The working tree's changelog is never written.
  - `packages/caramos-desktop/Makefile` `test`: builds from a stamped copy (`--auto`), so the six debs are `1.7.0~test0-0caramos1`.
  - `pr-checks.yml`: `ota` builds the artifact from a stamped copy; `ota-launchpad` and `desktop-launchpad` stamp the `git archive` tree with `--auto` before `launchpad-like-build.sh` (each archive also takes the other package's `debian/changelog`); `desktop-launchpad` then expects `*_1.7.0~test0-0caramos1_all.deb`.

- [ ] **Step 1: Write the failing tests** (`unittest`, changelogs in temp trees; `dpkg` is on the runner):
  - `test_version_format`: `test_version("1.7.0", 2) == "1.7.0~test2-0caramos1"`; `n=-1` → `ValueError`.
  - `test_base_refuses_tilde`: desktop changelog `1.7.0~test1-0caramos1` → `ValueError`; `garbage` → `ValueError`.
  - `test_stamps_both_first_lines_only`: both changelogs get the version on line 1; every other byte is unchanged.
  - `test_auto_stamps_on_branch`: caramos-ota `1.5.4.12-0caramos1`, desktop `1.7.0-0caramos1` → both `1.7.0~test0-0caramos1`.
  - `test_auto_stops_after_release`: caramos-ota `1.7.0-0caramos1` (and `1.7.0.1-0caramos1`) → `{}`, files unchanged, message `not stamped`.
  - `test_auto_reads_env`: `CARAMOS_TEST_N=3` → `~test3`; `CARAMOS_TEST_N=x` → exit 2.
  - `test_upload_test_refuses_n0`: `make -n -C packages/caramos-ota upload-test N=0` and the same for `caramos-desktop` exit non-zero (guards the N=0 rule end to end).
- [ ] **Step 2: Run and see them fail.** `python3 -B -m unittest discover -s tools/build/tests -t tools/build -v` → import error.
- [ ] **Step 3: Implement** `stamp_test_build.py` and the callers.
- [ ] **Step 4: Run.** The unit tests pass. `make -C packages/caramos-desktop test` → the debs in `dist/` are named `*_1.7.0~test0-0caramos1_all.deb`. `SCRIPT_DIR=$PWD bash -c '. scripts/config.sh; . scripts/utils.sh; . scripts/ota_bootstrap.sh; build_caramos_ota_deb'` (the files `build.sh` sources first) → prints `.../packages/caramos-ota/dist-testkit/caramos-ota_1.7.0~test0-0caramos1_all.deb`. After both, `git status` shows no changelog change. `make -C packages/caramos-ota validate` in a stamped copy → pass (no caramos-ota test depends on the real changelog's number).
- [ ] **Step 5: Commit, PR, merge when green.** `[build] Branch builds stamp 1.7.0~test<N>-0caramos1 on caramos-ota and caramos-desktop (design 4.8)`. In the PR, the `desktop-launchpad` artifact list shows the `~test0` names.

### Task 3: caramos-ota seeds the migration ledger on package-built systems

**Files:**
- Create: `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/seed.py`
- Create: `packages/caramos-ota/usr/lib/caramos-ota/caramos-package-helper` (executable)
- Create: `packages/caramos-ota/tests/test_seed.py`, `packages/caramos-ota/tests/test_package_helper.py`
- Modify: `packages/caramos-ota/debian/install` (add `usr/lib/caramos-ota/caramos-package-helper usr/lib/caramos-ota/`)
- Modify: `packages/caramos-ota/MIGRATIONS.md` (a section "Systems built from packages")

**Interfaces:**
- `SEED_SOURCE = "superseded-by-package"`.
- `seed_ledger(*, root: Path, product_version: str, descriptors: list[MigrationDescriptor], by: str, now: str) -> str`, returning `"seeded"`, `"ledger-exists"` or `"release-file-exists"`:
  - paths: `root / "var/lib/caramos-ota/migrations.json"`, `root / "etc/caramos-release"`;
  - a ledger exists → `"ledger-exists"`, nothing written (TC-MS-13);
  - no ledger but `/etc/caramos-release` exists → `"release-file-exists"`, nothing written. Decision: a 1.0.x machine has a release file and no ledger, and caramos-ota's own `bootstrap_ledger` already handles it; seeding there would mark every migration done on a machine that never ran them. Design 4.1.2 says "when there is no ledger"; this narrows it to systems that never were CaramOS.
  - otherwise writes `/etc/caramos-release` (`caramos_release_content(product_version)`, atomic, 0644), then the ledger with `save_ledger`: `{"schema": 1, "applied_migrations": [{"id": <id>, "applied_at": now, "source": "superseded-by-package"} for every timestamp (non-legacy) migration, in id order], "seeded": {"at": now, "by": by, "version": product_version}}`. The release file is written first, so a cut after it leaves "release file, no ledger", which caramos-ota then reports as today instead of silently seeding later; the helper prints how to recover (`rm` the release file and `dpkg --configure -a`).
- `is_seeded(ledger: dict) -> bool`: `isinstance(ledger.get("seeded"), dict)`. The handover (4.5) reads it in phase 4b; nothing else changes in the runner: migrations added after the seed (main merges) run on a seeded test system until phase 4b marks them "superseded by package" (design 4.5).
- `caramos-package-helper` (`#!/usr/bin/python3 -IB`: isolated, and no `__pycache__` written, so a fake root or a purge finds nothing extra): puts `Path(__file__).resolve().parents[1] / "python3/dist-packages"` first on `sys.path`, so inside a fake root it imports the copy under that root.
  - `caramos-package-helper seed [--root DIR] [--by PACKAGE]`: root defaults to `$DPKG_ROOT` or `/`, `--by` to `caramos-settings-common`; uses `PRODUCT_VERSION` and `discover_migrations()`; prints `seed: seeded <n> migrations at <version>`, `seed: ledger exists, nothing to do` or `seed: /etc/caramos-release exists without a ledger, nothing to do`; exit 0, or 1 with the error on stderr.
  - `caramos-package-helper identity [--root DIR]`: Task 4.
  - It writes nothing but the files above: no log under `/var/log/caramos-ota` (output goes to dpkg's log), no apt.

- [ ] **Step 1: Write the failing tests.**
  - `test_seed.py`: `test_seeds_every_timestamp_migration` (real `discover_migrations()`: every non-legacy id once, `source == "superseded-by-package"`, legacy ids absent, `is_seeded` true, `seeded.by`/`version` as given); `test_writes_release_file` (content == `caramos_release_content("1.7.0~test0")`, mode 0644); `test_seed_skips_existing_ledger` (a 1.6 ledger fixture is byte-identical afterwards, no release file created); `test_seed_skips_existing_release_file`; `test_seeded_ledger_loads` (`load_ledger` accepts it); `test_seeded_plan_is_empty` (`resolve_plan(<version>, applied_ids=applied_ids(ledger), target_version=<version>, descriptors=...)` has no timestamp migration); `test_new_migration_after_seed_is_pending` (a descriptor added after the seed appears in the plan, documenting the 4b behaviour).
  - `test_package_helper.py`: runs the helper with `--root <tmp>` as a subprocess → exit 0, the two files under `<tmp>`; under `strace -f -y -e trace=openat,creat,rename,mkdir,unlink` (skipped when strace cannot run, failed in CI, like the harness) no write lands outside `<tmp>`; a second run prints `ledger exists`; `DPKG_ROOT=<tmp>` without `--root` gives the same.
- [ ] **Step 2: Run and see them fail.** `cd packages/caramos-ota && PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests -p 'test_seed.py' -v` (and `test_package_helper.py`) → import errors.
- [ ] **Step 3: Implement** `seed.py`, the helper, the `debian/install` line, the MIGRATIONS.md section.
- [ ] **Step 4: Run.** The two files pass, then `make -C packages/caramos-ota validate` (the whole caramos-ota suite) → pass; `.github/scripts/launchpad-like-build.sh` on a `git archive` of caramos-ota (stamped, as Task 2's job does) → builds, and `dpkg-deb -c` lists `./usr/lib/caramos-ota/caramos-package-helper` with mode `-rwxr-xr-x`.
- [ ] **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: seed the migration ledger on systems built from packages (H_seed, design 4.1.2)`.

### Task 4: caramos-ota's identity writer, two modes

**Files:**
- Create: `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/identity.py`
- Modify: `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/version_metadata.py`
- Modify: `packages/caramos-ota/usr/lib/caramos-ota/caramos-package-helper` (subcommand `identity`)
- Create: `packages/caramos-ota/tests/test_identity.py`

**Interfaces:**
- Mint table in `version_metadata.py`: `MintBase(name: str, codename: str)` (a frozen dataclass), `MINT_BASES: dict[str, MintBase] = {"noble": MintBase("Linux Mint 22.3", "zena")}`, `ubuntu_codename() -> str` returning `"noble"` (the one place that names the Ubuntu base, G3, TC-PKG-12), `mint_base() -> MintBase` = `MINT_BASES[ubuntu_codename()]`. `MINT_BASE_NAME` and `MINT_BASE_CODENAME` stay as aliases of `mint_base()`'s fields. Every `*_content` function reads Mint's fields and the codename through these, so their output for noble is byte-identical to today.
- `identity.py`:
  - `BRANDING = "caramos-branding"`; `IDENTITY_DIR = Path("etc/caramos/identity")`; `IDENTITY_FILES = {"os-release": "usr/lib/os-release", "lsb-release": "etc/lsb-release", "issue": "etc/issue", "issue.net": "etc/issue.net", "info": "etc/linuxmint/info"}` (identity name → diverted path, relative to the root).
  - `diverted_by(root: Path, path: str) -> str | None`: reads `root/var/lib/dpkg/diversions` (three-line records: path, divert-to, package) directly, so it works in a fake root and needs no dpkg.
  - `identity_mode(root: Path = Path("/")) -> str`: `"diverted"` when `diverted_by(root, "/usr/lib/os-release") == BRANDING`, else `"direct"`.
  - `write_identity(version: str, *, root: Path = Path("/"), mode: str | None = None, edition: str | None = None, dry_run: bool = False) -> list[Path]`: the changed paths.
    - `/etc/caramos-release` is always written atomically (temp file in the same folder + `os.replace`).
    - **direct**: exactly today's `write_version_metadata` behaviour, rooted: `etc/os-release` is written through (it is base-files' symlink to `../usr/lib/os-release`; never replaced), `etc/lsb-release`, `etc/linuxmint/info`, `etc/issue`, `etc/issue.net` written in place. A file whose content is already right is not touched.
    - **diverted**: `etc/caramos/identity/<name>` for the five names, each atomically (temp + `os.replace`, mode 0644); no write ever follows a symlink; the symlinks and `*.distrib` files are never opened.
  - `write_version_metadata(version, *, dry_run=False)` keeps its signature and calls `write_identity(version, dry_run=dry_run)`, so `context.update_release_file` and every caller pick the mode by themselves.
- `caramos-package-helper identity [--root DIR]`: `write_identity(PRODUCT_VERSION, root=...)`, prints `identity: <mode>, <n> files written`. `caramos-branding`'s postinst calls it in 2c.

- [ ] **Step 1: Write the failing tests** (temp roots; a fixture builds a 1.x-like root: `etc/os-release` symlink to `../usr/lib/os-release`, the other files with Mint content):
  - `test_direct_mode_same_as_today`: the bytes written equal `version_metadata_files("1.7.0")` for every path.
  - `test_direct_mode_keeps_os_release_symlink` (OTA-11's unit part): after writing, `etc/os-release` is still a symlink to `../usr/lib/os-release` and `usr/lib/os-release` holds CaramOS content.
  - `test_mode_from_diversions`: a `var/lib/dpkg/diversions` with `/usr/lib/os-release`, `/usr/lib/os-release.distrib`, `caramos-branding` → `"diverted"`; another package → `"direct"`; no file → `"direct"`.
  - `test_diverted_mode_atomic` (ID-03's unit part): identity files exist; after writing, each has a new inode, content is right, `usr/lib/os-release` (a symlink to `/etc/caramos/identity/os-release` in the fixture) is still that symlink, and no temp file is left.
  - `test_diverted_mode_never_reads_distrib` (ID-07's unit part): `usr/lib/os-release.distrib` and `etc/linuxmint/info.distrib` hold poison text (`CODENAME=poison`); with `MINT_BASES` patched to `{"noble": MintBase("Linux Mint 22.4", "zara")}` the written `info` and `lsb-release` say `zara`, and no output contains `poison`.
  - `test_unchanged_files_not_rewritten`: a second run returns `[]` and keeps the inodes.
  - `test_one_codename_function`: in `version_metadata.py`, outside comments, the word `noble` appears exactly twice (the `MINT_BASES` key and `ubuntu_codename`'s return) and `zena` and `22.3` once each (the table), so every content function goes through the table (regex `\bnoble\b` over the source with comments and docstrings stripped by `tokenize`).
- [ ] **Step 2: Run and see them fail.** `cd packages/caramos-ota && PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests -p 'test_identity.py' -v`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `test_identity.py`, then `make -C packages/caramos-ota validate` → every existing version-metadata and release test still passes (the noble output is unchanged).
- [ ] **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: identity writer with a direct and a diverted mode, Mint table behind one function (design 4.1.1)`.

### Task 5: The OTA path upgrades every installed package from the CaramOS PPA

**Files:**
- Modify: `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/own_apps.py`
- Modify: `packages/caramos-ota/tests/test_own_apps*.py` (the existing tests of `upgradable_own_apps`; find them with `grep -l own_apps packages/caramos-ota/tests`)
- Create: `packages/caramos-ota/tests/test_ppa_packages.py`

**Interfaces:**
- `PPA_LIST_GLOB = "*ppa.launchpadcontent.net_vietnamlinuxfamily_caram-os*_Packages*"` under `/var/lib/apt/lists` (the main PPA and, on test VMs, the test PPA; both match `constants.PPA_PATTERN`).
- `EXCLUDED = frozenset({"caramos-ota", "caramos-app-center"})` (self-update and the App Center have their own paths).
- `ppa_package_names(lists_dir: Path = Path("/var/lib/apt/lists"), read: Callable[[Path], str] = read_list) -> set[str]`: the `Package:` names in those lists; `read_list` uses `/usr/lib/apt/apt-helper cat-file`, which reads compressed lists too.
- `candidate_from_ppa(package: str, policy: Callable[[str], str] = apt_policy) -> str | None`: the candidate version when `apt-cache policy <package>` (English environment) shows the candidate's version line followed by a source line containing `PPA_PATTERN`; else `None`.
- `upgradable_own_apps(status=package_status, candidate=candidate_from_ppa, newer=version_gt, held=held_packages, names=ppa_package_names) -> list[str]`: sorted names that are in the PPA lists, not in `EXCLUDED`, installed with status `ii`, have a PPA candidate newer than the installed version, and are not held. A package dpkg has not finished (`iU`, `iF`, `hi`...) is skipped like today.
- `update_installed_own_apps(install=install_packages, find=upgradable_own_apps, is_root=..., auto=auto_installed, mark_auto=mark_auto) -> list[str]`: one `apt-get install` for all of them; before it, `auto = apt-mark showauto` restricted to those names, after it `apt-mark auto <those>` (apt-get install marks its arguments manual; the same pattern as `system_update_apt.py`). Every exception is logged and returns `[]`: a failure never fails the check. The names `update_installed_own_apps` and `upgradable_own_apps` stay, so `cli.update_own_apps` is unchanged.
- `OWN_APPS` is removed; the module docstring says why (design 4.1.3) and that the per-release list comes in phase 4a.

- [ ] **Step 1: Write the failing tests** (`test_ppa_packages.py`, all apt calls injected):
  - `test_names_from_both_ppas`: two list texts (main and test PPA) → union of `Package:` names.
  - `test_candidate_must_come_from_ppa`: a policy output whose candidate line is followed by `archive.ubuntu.com` → `None`; followed by `ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu` → the version; the test PPA path → the version.
  - `test_absent_package_never_installed`: `status` returns `("un", "")` → not listed.
  - `test_unfinished_package_skipped`: `("iU", "1.0")` → not listed.
  - `test_held_package_skipped`.
  - `test_ota_and_app_center_excluded`: both are in the PPA list with newer candidates → not listed.
  - `test_not_newer_skipped`.
  - `test_one_install_and_auto_marks_restored`: two packages, one automatic → `install` called once with both, `mark_auto` called with the automatic one only.
  - `test_failure_never_raises`: `find` raises → `[]`, an error logged.
  - The existing own-apps tests are rewritten to the injected `names` and still cover caramos-business, caramos-ky-so, xfce4-caramos-plugin, xfdesktop4/xfdesktop4-data in one command.
- [ ] **Step 2: Run and see them fail.** `cd packages/caramos-ota && PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests -p 'test_ppa_packages.py' -v`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new and rewritten tests, then `make -C packages/caramos-ota validate` → pass.
- [ ] **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: the daily check upgrades every installed package whose candidate comes from the CaramOS PPA (design 4.1.3)`. TC-OTA-05 runs on a VM in 2e.

### Task 6: `caramos-settings-common` seeds through caramos-ota; the floor goes in

**Files:**
- Create: `packages/caramos-desktop/debian/caramos-settings-common.postinst`
- Modify: `packages/caramos-desktop/debian/control` (floors)
- Modify: `packages/caramos-desktop/tests/harness.py` (`FakeRoot.extract`), `packages/caramos-desktop/tests/test_fakeroot_install.py`
- Create: `packages/caramos-desktop/tests/test_seed_in_fakeroot.py`
- Modify: `packages/caramos-desktop/Makefile` (`test` builds the stamped caramos-ota too), `.github/workflows/pr-checks.yml` (`desktop-scripts` installs caramos-ota's build dependencies)

**Interfaces:**
- `caramos-settings-common.postinst`, on `configure`:
  `"$DPKG_ROOT/usr/lib/caramos-ota/caramos-package-helper" seed --root "${DPKG_ROOT:-/}" --by caramos-settings-common`
  A missing helper fails the postinst (the floor makes that impossible through apt; `dpkg -i` with an old caramos-ota fails loudly, never half-seeds). `#DEBHELPER#` stays.
- `debian/control`: `caramos-desktop-cinnamon`, `caramos-desktop-xfce`, `caramos-settings-common` and `caramos-branding` get `caramos-ota (>= 1.7.0~)` (replacing the plain `caramos-ota` of the metas and of settings-common; branding gains it). caramos-ota's own control is not touched (TC-PKG-10).
- `FakeRoot.extract(*debs: Path)`: `dpkg-deb -x` into the root, no dpkg database entry and no maintainer script (caramos-ota's own postinst is not `$DPKG_ROOT`-safe and must never run in a fake root); `--force-depends` of `argv` covers the missing database entry.
- Env `CARAMOS_OTA_DEB`: the stamped caramos-ota `.deb`. `make test` builds it from a stamped copy (Task 2's tool) with `DEB_BUILD_OPTIONS=nocheck` (its own tests run in the `ota` job) into `dist/ota/`, unless `CARAMOS_OTA_DEB` is already set. Tests that need it skip when it is unset locally and fail when `CI` is set.

- [ ] **Step 1: Write the failing tests.**
  - `test_seed_in_fakeroot.py` (traced `FakeRoot`, caramos-ota extracted first):
    - `test_ms12_seed_on_empty_system` (TC-MS-12): install `caramos-settings-common` → `<root>/var/lib/caramos-ota/migrations.json` and `<root>/etc/caramos-release` exist; every record has `source == "superseded-by-package"`; `seeded.by == "caramos-settings-common"`; `release.parse_key_value_file(<root>/etc/caramos-release)` gives `NAME=CaramOS` and `CHANNEL=stable` (what `detect_caramos` checks); `ledger.bootstrap_ledger(<version>, discover_migrations(), path=<root ledger>, persist=False)` returns the seeded ledger without the "post-legacy" error, and `resolve_plan` has no timestamp migration. Nothing written outside the root (strace).
    - `test_ms13_existing_ledger_unchanged` (TC-MS-13): a ledger fixture shaped like a 1.5.4 machine's (schema 1, real migration ids, `applied_at` dates, `/etc/caramos-release` present) placed first → both byte-identical after install.
    - `test_release_file_without_ledger_unchanged`.
    - `test_helper_missing_fails_configure`: no caramos-ota extracted → postinst fails, package `iF`.
  - `test_fakeroot_install.py`: `test_all_binaries_install` extracts caramos-ota first; `test_purge_leaves_only_dpkg_records` allows the extracted caramos-ota files and the two seed outputs, by name.
  - A static test in `test_fakeroot_install.py`, `test_pkg06_floor` (TC-PKG-06, static part): `dpkg-deb -f <deb> Depends` of the four packages contains `caramos-ota (>= 1.7.0~)`; `dpkg --compare-versions 1.7.0~test1 ge 1.7.0~` and `1.7.0~test0 ge 1.7.0~` succeed; `1.6.9-0caramos1 ge 1.7.0~` fails; no package of `config/packages.txt` or `config/packages-xfce.txt` is in any `Depends` (apps go to `Recommends`, filled in 2c).
- [ ] **Step 2: Run and see them fail.** `make -C packages/caramos-desktop test` → the new tests fail (no postinst, no floor).
- [ ] **Step 3: Implement** the postinst, the control lines, `extract`, the Makefile and CI changes.
- [ ] **Step 4: Run** `make -C packages/caramos-desktop test` → pass, and `make -C packages/caramos-desktop lp-build` on a commit → six debs, lintian clean (a new warning gets an override with its reason, or is fixed).
- [ ] **Step 5: Commit, PR, merge when green.** `[build] caramos-desktop: settings-common seeds through caramos-ota; floor caramos-ota (>= 1.7.0~) (TC-MS-12, MS-13, PKG-06)`.

### Task 7: Package rules checked in CI (PKG-07, PKG-10, PKG-11, PKG-12, MS-14)

**Files:**
- Create: `packages/caramos-desktop/tests/test_package_rules.py`

**Interfaces:**
- Reads the built debs (`CARAMOS_DESKTOP_DEBS`), `CARAMOS_OTA_DEB`, and the source trees.
- PKG-07: no `curl`, `wget`, `git clone` in `packages/caramos-desktop/debian/rules`, `packages/caramos-desktop/Makefile` targets that run in a build (`build`, `lp-build`, `test`), or any script under `packages/caramos-desktop/` used by `debian/rules`; vendored files (from 2c) need a `Files:` stanza in `debian/copyright` (the check walks `debian/copyright` against the payload paths and fails on a payload file under `usr/share/{fonts,icons,themes}` with no stanza).
- PKG-10: caramos-ota's `debian/control` has no `Depends`, `Recommends` or `Suggests` naming `caramos-desktop` or a `caramos-settings-*`/`caramos-branding` package.
- PKG-11: no path in both `dpkg-deb -c` of caramos-ota and of any caramos-desktop deb (directories excluded), `/etc/apt/sources.list.d/caramos-ppa.sources` and the PPA keyring caramos-ota installs (its path read from caramos-ota's `debian/install`) appear only in caramos-ota, no command name (`usr/bin/*`, `usr/sbin/*`) on both sides, `caramos-restore-look` only in caramos-ota, no symlink `etc/xdg/caramos-xfce` in any deb.
- PKG-12: no package name, path or file name containing `noble` or `24.04` in any caramos-desktop deb, except paths under an allowlist kept in the test (`ALLOWED_RELEASE_PATHS`: the per-Mint-release reference copies of 2c, empty today); in `packages/caramos-desktop/` and the new caramos-ota modules (`seed.py`, `identity.py`, `own_apps.py`, the helper), no read of `UBUNTU_CODENAME`, `VERSION_CODENAME` or `lsb_release -c` (only `version_metadata.ubuntu_codename` and `MINT_BASES` name it).
- MS-14: no `apt`, `apt-get`, `apt-mark` word in any `preinst`, `postinst`, `prerm`, `postrm` (as built, from `dpkg-deb -e`) or `*.triggers` file.

- [ ] **Step 1: Write the tests, each with a negative fixture first:** for every rule a small fake tree or fake deb (built with `dpkg-deb -b` in a temp dir) that breaks it, asserting the check reports it (`test_pkg07_catches_curl`, `test_pkg11_catches_shared_path`, `test_pkg11_catches_restore_look`, `test_pkg12_catches_noble_path`, `test_ms14_catches_apt_get`...), then one test per rule on the real debs.
- [ ] **Step 2: Run** `make -C packages/caramos-desktop test` → the negative tests fail until the checks exist; implement; the real-deb tests then pass (if one fails on the real tree, that is a finding: fix the package, not the check).
- [ ] **Step 3: Commit, PR, merge when green.** `[build] caramos-desktop tests: package rules (TC-PKG-07, PKG-10, PKG-11, PKG-12, MS-14)`.

### Task 8: Mint's archive key and a verified `InRelease` (design 6 item 9, CIN-01)

**Files:**
- Create: `tools/qa/keys/linuxmint-archive.gpg`, `tools/qa/keys/README.md`
- Modify: `tools/qa/cinnamon_patch_check.py`, `tools/qa/tests/test_cinnamon_patch_check.py`
- Modify: `.github/workflows/cinnamon-patches.yml` (branch copy: install `gpgv`; no `ref:`)

**Interfaces:**
- `MINT_KEYRING = Path(__file__).parent / "keys/linuxmint-archive.gpg"`.
- `release_hashes(inrelease: bytes, keyring: Path, verify: Callable = gpgv) -> dict[str, tuple[str, int]]`: verifies the clearsigned `InRelease` with `gpgv --keyring <keyring>` (stdlib subprocess), then parses its `SHA256:` field (path → (sha256, size)). A bad or missing signature raises `ReleaseError`.
- `_packages_files` fetches `dists/zena/InRelease` once, then each `<component>/binary-amd64/Packages.gz`, and refuses one whose sha256 or size differs from `InRelease`.
- Exit codes stay 0 / 1 / 2. Decision: a bad signature, a hash mismatch, and the broken-download errors of phase-2-notes 11 (`EOFError`, `zlib.error`, `http.client.HTTPException`) exit **2**: the daily run turns red without an issue, as design 4.4 says for a failed download; never 0 ("every change applies") and never 1 (an issue claiming a patch broke). `_fetch` retries those errors like `OSError`.
- The key: fetch Mint's public key, compare its fingerprint with two independent sources before committing (the `linuxmint-keyring` package inside the 1.5.4 ISO's squashfs, read with `gpg --show-keys`; and the fingerprint Mint publishes on its site or its mirror instructions). `keys/README.md` records the fingerprint, the URLs and dates of both sources, and how to refresh it. If they disagree: stop and report to the owner.

- [ ] **Step 1: Write the failing tests** with a throwaway key made in the test (`gpg --batch --quick-gen-key` in a temp `GNUPGHOME`; skip without gpg-agent, phase-2-notes 6) signing a fake `InRelease`:
  - `test_good_signature_gives_hashes`;
  - `test_bad_signature_exits_2` (signed by another key) and `test_unsigned_exits_2`;
  - `test_hash_mismatch_exits_2` (a `Packages.gz` that differs from `InRelease`);
  - `test_broken_download_exits_2` (`EOFError`, `zlib.error`, `http.client.IncompleteRead` from the fake fetch);
  - `test_retries_broken_download` (first call raises `IncompleteRead`, second succeeds → result normal);
  - `test_committed_key_fingerprint`: `gpg --show-keys --with-colons tools/qa/keys/linuxmint-archive.gpg` gives the fingerprint written in `keys/README.md`.
- [ ] **Step 2: Run and see them fail.** `PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages python3 -m unittest discover -s tools/qa/tests -t tools/qa -p 'test_cinnamon*' -v`.
- [ ] **Step 3: Get and check the key** as above, commit it with the README. **Step 4: Implement**; tests pass; then run the CLI against the real mirror → `9 changes apply to ...` (exit 0) with `InRelease` verified (it prints the key's fingerprint).
- [ ] **Step 5: Commit, PR, merge when green.** `[build] Cinnamon patch check verifies Mint's InRelease with Mint's committed archive key`. `main`'s `cinnamon-patches.yml` already checks out this branch (`ref:`), so the daily run uses the new code from the merge on; its next run is read and linked in the PR after merge.

### Task 9: Local repository, piuparts and the dependency check (TC-MS-17, PKG-06)

**Files:**
- Create: `tools/build/local_repo.py`, `tools/build/tests/test_local_repo.py`
- Create: `tools/build/piuparts-base.sh` (makes the base tarball)
- Create: `.github/workflows/desktop-piuparts.yml`
- Modify: `tools/build/README.md`

**Interfaces:**
- `write_repo(out: Path, debs: list[Path]) -> Path`: copies the debs into `out`, runs `dpkg-scanpackages --multiversion . > Packages`, writes `Release` with `Origin: CaramOS-local`, `Label: CaramOS-local`, `Suite: local`, and `SHA256:` of `Packages`; returns `out`.
- `sources_line(path: Path) -> str` → `f"deb [trusted=yes] file:{path} ./"`.
- `pin_text() -> str` → `"Package: *\nPin: release o=CaramOS-local\nPin-Priority: 1001\n"` (the stamped caramos-ota wins over any PPA version; 2e's ISO build uses the same three helpers).
- `piuparts-base.sh OUT.tgz`: `debootstrap noble` (`http://archive.ubuntu.com/ubuntu`, `main,universe`), then inside the chroot: Mint's source `deb [signed-by=/etc/apt/keyrings/linuxmint-archive.gpg] http://packages.linuxmint.com zena main upstream import backport` with Task 8's key; Lotus's source exactly as hook 0150 writes it, `deb [arch=amd64 signed-by=/etc/apt/keyrings/fcitx5-lotus.gpg] https://fcitx5-lotus.pages.dev/apt/noble noble main`, with the key fetched from `https://fcitx5-lotus.pages.dev/pubkey.gpg` (2c switches this to the key `caramos-settings-common` ships); Mint's `official-package-repositories.pref` pins copied from the 1.5.4 ISO's mintsystem (so Mint's `upstream` wins as on machines).
- `desktop-piuparts.yml`: `on: pull_request` and `push` for `caramos-1.7-packages`, with `paths:` `packages/caramos-desktop/**`, `packages/caramos-ota/**`, `tools/build/**` and the workflow itself, so other PRs get no entry at all (a skipped job would block the merge gate). Steps: build the stamped caramos-ota and the six stamped debs (Task 2), `write_repo`, build or restore (cache key: week number) the base tarball, then for each edition:
  - `apt-get -s install caramos-desktop-<edition>` in the unpacked base tarball (`sudo chroot`, the repo bind-mounted, its `sources_line` and `pin_text` added) → exit 0, the plan lists caramos-ota `1.7.0~test0-0caramos1` from the local repo, and apt reports no "dependency loop" (TC-PKG-06);
  - `piuparts --basetgz=<tgz> --distribution=noble --bindmount=<repo> --extra-repo="<sources_line>" --no-upgrade-test --apt caramos-desktop-<edition>` → pass, and after purge `dpkg-divert --list` in the chroot shows no CaramOS diversion (TC-MS-17).
- Decision: piuparts is its own workflow rather than a job of `pr-checks.yml`, so the few-minute PR checks stay as they are (owner's faster-CI rule) while every package PR still runs it (design 4.9 step 3).

- [ ] **Step 1: Spike** (no commit): on an `ubuntu-24.04` runner via a scratch branch's `workflow_dispatch`, or locally in Docker as the runner user plus `sudo` for piuparts, run the steps above by hand. Confirm the options with `piuparts --help` on noble, and that Mint's `mint-meta-*` postinsts run in the chroot. If a Mint maintainer script cannot run in a plain chroot (it needs a running system), fall back: piuparts tests `caramos-settings-common`, `caramos-settings-<edition>` and `caramos-branding` with `--apt`, and the metas only through `apt-get -s` and a real `apt-get install` in the chroot without piuparts' purge test; write which one applies, and why, in the README.
- [ ] **Step 2: Write the failing tests** `test_local_repo.py`: `test_repo_lists_every_deb` (two fake debs from `dpkg-deb -b` → `Packages` has both, with `Filename: ./<name>`); `test_release_hash` (`Release`'s SHA256 equals `Packages`'s); `test_sources_and_pin` (exact strings above).
- [ ] **Step 3: Run and see them fail** (`python3 -B -m unittest discover -s tools/build/tests -t tools/build -v`), implement, pass.
- [ ] **Step 4: Expected leftovers.** piuparts reports files left after purge: `/etc/caramos-release` (written by caramos-ota's helper, caramos-ota's file, not `caramos-settings-common`'s) is passed with `--ignore=/etc/caramos-release` and a comment; `/var/lib/caramos-ota/` goes with caramos-ota's own purge. Any other leftover is a finding to fix. Whether purging every CaramOS package should remove `/etc/caramos-release` too is part of TC-PKG-09 in 2e.
- [ ] **Step 5: Commit, PR, merge when green.** `[build] piuparts and the dependency check for caramos-desktop, from a local repository with the stamped caramos-ota (TC-MS-17, PKG-06)`. The PR shows the workflow's run time.

### Task 10: `RELEASE_HISTORY` generated from caramos-ota's changelog (design 6 item 5, TC-REL-05)

**Files:**
- Create: `packages/caramos-ota/tools/release-history.py`
- Create: `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_history.py` (generated, committed)
- Create: `packages/caramos-ota/tests/test_release_history.py`, `packages/caramos-ota/tests/data/release_history_hand_written.py` (a frozen copy of today's tuple)
- Modify: `packages/caramos-ota/debian/changelog` (a notes block in every entry that has a `RELEASE_HISTORY` row)
- Modify: `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_metadata.py` (imports the tuple), `packages/caramos-ota/tools/prepare-release.py` (regenerates; `--check` checks), `packages/caramos-ota/Makefile` (`release-history`)
- Modify: `docs/release-process.md` (1.7.x step 4 removed, steps renumbered, the step counts and the "So hai danh sách" table: 14 against 15), `docs/caramos-1.7-packages/README.md` (main-merge checklist line), `docs/caramos-1.7-packages/qa.md` and `design.md`/`design.vi.md` only if a line there still says "by hand" for 1.7.x

**Interfaces:**
- Notes block, inside a changelog entry (after its bullets):
  ```
    * Release notes (vi): <title, wrapped at 79 columns, continuation lines
      indented 4 spaces>
      - <note, wrapped, continuation lines indented 6 spaces>
    * Release notes (en): <title>
      - <note>
  ```
  Wrapped at spaces only (`textwrap` with `break_long_words=False`, `break_on_hyphens=False`), joined back with one space, so any text without double spaces or newlines round-trips. Both languages, same number of notes, or the tool refuses.
- `parse_entries(changelog: str) -> list[ReleaseNotes]`, `ReleaseNotes(version: str, title_vi: str, title_en: str, notes_vi: tuple[str, ...], notes_en: tuple[str, ...])`; the version is the CaramOS number (`1.5.4.12` from `1.5.4.12-0caramos1`; a `~test` version is never a release and is refused).
- `format_block(notes: ReleaseNotes) -> str` (used once to convert today's tuple, and by tests).
- `render_module(entries) -> str`: the source of `release_history.py`, header `# Generated by tools/release-history.py from debian/changelog. Do not edit.`, one `RELEASE_HISTORY` tuple, newest first, same type as today.
- CLI: `python3 -I tools/release-history.py --write` (rewrites the module) / `--check` (exit 1 and a diff when the module is stale, 0 when in sync, 2 on a malformed block). `make -C packages/caramos-ota release-history` runs `--write`. `prepare-release.py` runs `--write` after stamping, and `--check` mode of prepare-release fails on a stale module.
- `release_metadata.py`: `from .release_history import RELEASE_HISTORY`; `PRODUCT_VERSION`, `RELEASE_TITLE_*`, `RELEASE_NOTES_*` unchanged. Notes for a release go into the changelog, as release-process 1.7.x step 3 already says.

- [ ] **Step 1: Write the failing tests:**
  - `test_round_trip`: for every entry of the frozen hand-written tuple, `parse_entries(format_block(entry))` gives it back.
  - `test_generated_equals_hand_written` (TC-REL-05, every entry, the three latest named in the failure message): parsing the real changelog gives exactly the frozen tuple: versions, titles and notes, both languages, in order.
  - `test_module_in_sync`: `release-history.py --check` exits 0 on the committed tree.
  - `test_malformed_block_refused`: a vi block without its en block, or with a different note count → exit 2 with the entry's version.
  - `test_test_version_refused`.
  - `test_prepare_release_regenerates`: in the fixture tree of `test_prepare_release.py`, a new entry with a notes block → the module gains the row.
- [ ] **Step 2: Run and see them fail.** `cd packages/caramos-ota && PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests -p 'test_release_history.py' -v`.
- [ ] **Step 3: Implement the tool, convert** today's 24 entries (checked: each has a changelog entry of its version, and no text holds a double space or a newline) into notes blocks in `debian/changelog` with `format_block` (one-off, by the tool, never by hand), generate the module, switch `release_metadata.py`.
- [ ] **Step 4: Run** the new tests, then `make -C packages/caramos-ota validate` → the manifest and notifier tests (`test_boot_update.py`, `test_notifier_state.py`) pass unchanged; Launchpad-like build of caramos-ota passes (`dpkg-parsechangelog` accepts the blocks).
- [ ] **Step 5: Docs.** release-process.md: step 4 of 1.7.x removed, the steps renumbered, the table row `RELEASE_HISTORY` reads "sinh từ changelog (`prepare-release`)", the counts 14 against 15. README "Nhánh": at each merge of `main`, any new hand-written `RELEASE_HISTORY` entry from `main` is converted with `format_block` into the changelog and the module regenerated, in the merge PR.
- [ ] **Step 6: Commit, PR, merge when green.** `[build] caramos-ota: RELEASE_HISTORY generated from release notes in the changelog (TC-REL-05)`.

### Task 11: Alerts for rebuilt packages that Ubuntu or Mint could replace (design 6 item 8)

**Files:**
- Create: `tools/qa/rebuild_alerts.py`, `tools/qa/tests/test_rebuild_alerts.py`
- Create: `.github/workflows/rebuild-alerts.yml` (branch copy, no `ref:`), and the same file on `main` with `ref: caramos-1.7-packages` (second PR)
- Create: `docs/caramos-1.7-packages/research/rebuild-alerts.md` (the one-time check)

**Interfaces:**
- `Row(source: str, binaries: tuple[str, ...], base: str, rule: str, makefile: str)`; `rule` is `"ubuntu-newer"` (Ubuntu noble, any pocket, publishes a version above `base`; same source of truth as fcitx5's check, Launchpad's `getPublishedSources`) or `"mint-present"` (Mint's zena `upstream` component carries one of `binaries` at any version, because Mint pins it at 700; Mint's `main`, `import` and `backport` count as `"ubuntu-newer"` against `base`). Mint's lists are read through Task 8's verified `InRelease`.
- `ROWS`, first: `opensc` (base `UBUNTU_VERSION` of `packages/opensc/Makefile`, `0.25.0~rc1-1ubuntu0.2`), `xfdesktop4` (binaries `xfdesktop4`, `xfdesktop4-data`; base `4.18.1-1build3`, from `packages/xfdesktop4/debian/changelog`'s top version without `+caramosN`). fcitx5 keeps its own weekly workflow.
- `check(rows, ubuntu=..., mint=...) -> list[str]` (alert lines); CLI `python3 -I tools/qa/rebuild_alerts.py` → exit 0 nothing, 1 alerts printed, 2 Launchpad or Mint unreadable. `--probe` prints, for every package of `packages/` that CaramOS rebuilds (fastfetch, Veyon, captdriver, xfce4-docklike-plugin), what noble's pockets and Mint's four components carry.
- Workflow: daily (`37 1 * * *`), issue title "Gói dựng lại có bản mới hơn từ Ubuntu hay Mint", marker by sha256 of the report as in `fcitx5-ubuntu.yml`, exit 2 → red run, no issue.

- [ ] **Step 1: Write the failing tests** (fake Launchpad JSON, fake Mint Packages texts): `test_ubuntu_newer_alerts`, `test_ubuntu_same_or_older_silent`, `test_mint_upstream_present_alerts_any_version` (even below `base`), `test_mint_main_newer_alerts`, `test_unreadable_exits_2`, `test_base_read_from_makefile`.
- [ ] **Step 2: Run and see them fail**, implement, pass (`... -p 'test_rebuild_alerts.py'`).
- [ ] **Step 3: One-time check.** Run `--probe` against the real archives; write `research/rebuild-alerts.md`: per package, what noble and Mint carry today and whether it gets a row (a package Ubuntu or Mint carries in any version that could win gets one; one neither carries is listed as "no row, checked <date>"). Add the rows the probe calls for to `ROWS` with tests.
- [ ] **Step 4: Commit, PR into the branch, merge when green.** `[build] Daily alert when Ubuntu or Mint has a version of a rebuilt package that would replace CaramOS's (opensc, xfdesktop4)`.
- [ ] **Step 5: PR into `main`** with only `.github/workflows/rebuild-alerts.yml` carrying `ref: caramos-1.7-packages` in its checkout (the pattern of `cinnamon-patches.yml`); PR body says it changes nothing on machines and why it must be on `main`. Merge when green; trigger it once with `gh workflow run rebuild-alerts.yml -R VN-Linux-Family/CaramOS` and link the run.

### Task 12: First test builds on the PPAs, checked on VMs (needs VMs)

**Files:**
- Create: `docs/caramos-1.7-packages/qa-runs/phase-2.md` (section "2a")
- Create: `/home/dungleviet/caramos-dev/qa-2a/vm-check.sh` (copied into the VMs; not committed)

- [ ] **Step 1: The test PPA exists.** `python3 -I packages/caramos-ota/tools/test-ppa-exists.py; echo $?` → `0`.
- [ ] **Step 2: Pick N.** The next number not used by any `caramos-desktop` upload on the main PPA (Launchpad's `getPublishedSources` for `caramos-desktop`, every status; phase 1 used 1 and 2, so expect 3). The same N is used for caramos-ota.
- [ ] **Step 3: Upload `caramos-desktop`.** From a clean checkout of the merged branch: `make -C packages/caramos-ota gpg-unlock`, then `make -C packages/caramos-desktop upload-test N=<n>` → accepted; wait until `getPublishedBinaries` lists the six at `1.7.0~test<n>-0caramos1` as Published (hours possible; do other work meanwhile).
- [ ] **Step 4: Upload caramos-ota** to the test PPA: `make -C packages/caramos-ota upload-test N=<n>` → `dput ppa:vietnamlinuxfamily/caram-os-test`; wait until Published there. Check the main PPA's caramos-ota is still the released one (`getPublishedSources` on `caram-os`: no `~test`).
- [ ] **Step 5: Cinnamon VM.** Lock `caram1.5.4n` (`mkdir .../vm-locks/caram1.5.4n.d || exit 1`, `owner`), snapshot `qa-2a`. Copy and run `vm-check.sh`, which:
  - records sha256 of `/var/lib/caramos-ota/migrations.json` and `/etc/caramos-release`, and `readlink /etc/os-release`;
  - adds the test PPA (`add-apt-repository -y ppa:vietnamlinuxfamily/caram-os-test`), `apt-get update`, `apt-get install -y caramos-desktop-cinnamon`;
  - expects: caramos-ota `1.7.0~test<n>-0caramos1` from the test PPA, the four packages at `1.7.0~test<n>-0caramos1` from the main PPA, the dpkg log line `seed: ledger exists, nothing to do`, the ledger's sha256 unchanged, `/etc/os-release` still `../usr/lib/os-release`, `dpkg --audit` empty, `caramos-ota --check` exit 0;
  - runs a version write (`caramos-package-helper identity`) → `identity: direct`, `/etc/os-release` still the symlink (the VM part of OTA-11's identity rule; OTA-11 itself is phase 4a);
  - removes the four packages (`apt-get remove -y caramos-desktop-cinnamon caramos-settings-common caramos-settings-cinnamon caramos-branding`) and runs `caramos-ota --check` again → exit 0 (TC-PKG-10's VM part).
  Fetch the log, revert to `qa-2a`, delete the snapshot, remove the lock.
- [ ] **Step 6: Xfce VM.** The same on `caramxfce1.5.4c` with `caramos-desktop-xfce` and `caramos-settings-xfce`.
- [ ] **Step 7: Record** in `qa-runs/phase-2.md`, section 2a: the N, the Launchpad links, both VM logs (no secrets), the CI runs of Tasks 1–11 with what each proves (MS-12, MS-13, MS-14, MS-17, PKG-06 static and `apt-get -s`, PKG-07, PKG-10, PKG-11, PKG-12, REL-05, the ID-03/ID-07/OTA-11 unit parts, CIN-01 with `InRelease`), and the first `rebuild-alerts` run. Commit, PR (`[docs] 1.7 phase 2a: first caramos-ota test build on the test PPA, checked on VMs`), merge when green. 2b starts from here.
