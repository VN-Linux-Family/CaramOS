# CaramOS 1.7 packages, phases 0 and 1: Implementation Plan

> **Note, 21/12 (review round 5):** this plan is done; phases 0 and 1 are signed. Where it says CIN-01 runs in the `qa-tools` job, that was true when written: since 21/12 CIN-01 runs once a day from `.github/workflows/cinnamon-patches.yml` on `main` (owner decision 21/12).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Tóm tắt cho anh.** Kế hoạch này chia giai đoạn 0 và 1 của thiết kế (`design.md`, mục 6) thành 12 task. Mỗi task là một nhánh và một PR vào `caramos-1.7-packages`. Chưa việc nào ở đây tới máy người dùng.

Giai đoạn 0 không đổi gì trên sản phẩm:
- kiểm lại những điều thiết kế còn giả định: biến `XDG_*` của hai phiên Cinnamon, những gì máy 1.x đang có trong `/etc/xdg/xdg-cinnamon*`, số máy theo từng bản, gói nào sở hữu từng file trên hai ISO;
- làm công cụ chụp và so trạng thái máy (`qa-golden`);
- PPA thử: anh quyết 20/12 chưa tạo (changed 20/12, owner). Tới 1.7.0, bản thử của `caramos-desktop` lên PPA chính.

Giai đoạn 1 gồm:
- dựng khung gói `caramos-desktop`: 6 gói gần rỗng, gói meta chưa ghi mức sàn của caramos-ota;
- cho CI chạy với PR vào nhánh;
- dựng gói giống Launchpad mà không có mạng, và chạy lintian;
- bộ test cho script của gói, chạy không cần root;
- bước kiểm mọi bản vá Cinnamon còn áp được lên Cinnamon mới nhất của Mint;
- một script tăng phiên bản cho caramos-ota và `caramos-desktop`;
- lần đầu tải bản thử của `caramos-desktop` lên PPA chính (changed 20/12, owner; trước là PPA thử).

Danh sách gói của từng bản (thiết kế 4.1.3) chưa làm ở đây. Việc này làm ở GĐ4a, cùng phần code đọc danh sách.

**Goal:** Everything phase 2 needs before the first file moves into a package: the facts the design still assumes, the golden-state tool, and a `caramos-desktop` source package that builds like Launchpad, passes lintian, installs in a fake root and is published on the main PPA as a `~test` build (changed 20/12, owner; was: the test PPA), all checked on every PR into the branch.

**Architecture:** Phase 0 is checks plus two small stdlib Python tools in `tools/qa/` (`qa_golden.py`, `file_owners.py`) and one report. Phase 1 adds `packages/caramos-desktop/` (3.0 native, Architecture: all, six binaries with no payload yet), generalises `.github/scripts/launchpad-like-build.sh` to any package and runs its build with no network, adds a `unittest` fake-root harness, a Cinnamon patch check that reuses caramos-ota's own patch functions, extends caramos-ota's `prepare-release.py` into the one version script, and adds a test-PPA upload target (changed 20/12, owner: `make upload-test` sends `~test` builds of `caramos-desktop` to the main PPA). `pr-checks.yml` also runs for PRs into the branch.

**Tech Stack:** debhelper-compat 13, dpkg-source 3.0 (native), lintian (noble), bash, Python 3.12 stdlib (`unittest`, PIL only where noted), Docker, GitHub Actions (`ubuntu-24.04`), Launchpad PPA (`debsign`, `dput`), libvirt VMs driven by the scripts in `/home/dungleviet/caramos-dev`.

**Spec:** `docs/caramos-1.7-packages/design.md` (4.1, 4.4, 4.8, 4.9, 6) and `docs/caramos-1.7-packages/qa.md` (2.6, 2.7, 3.1, 3.2, the tests named below, 6).

## Global Constraints

- Every task: a branch from the latest `caramos-1.7-packages`, one PR into `caramos-1.7-packages` (never `main`), never based on another unmerged branch. Commit prefixes `[build]`, `[config]`, `[docs]`. PR body starts with a Vietnamese summary.
- From Task 5 on, a PR into the branch is merged only when all its checks are green (AGENTS.md, CI/CD).
- Versions: `x.y.z[.n]-0caramos1`, noble only, no series suffix (design 4.8). Test uploads carry `~testN` (`1.7.0~test1-0caramos1`) and are never committed (qa 2.7).
- No floor on caramos-ota yet: until H_seed exists, the metas depend on plain `caramos-ota`. The floor `caramos-ota (>= 1.7.0~)` and PKG-06 come in phase 2 (design 6, phase 1, item 1).
- The version script stamps caramos-ota and `caramos-desktop` only. The per-release list of PPA package versions comes in phase 4a, with the code that reads it (design 4.1.3; the "Từ GĐ4a" part of PKG-05).
- (changed 20/12, owner; was: nothing goes to `ppa:vietnamlinuxfamily/caram-os` in these phases, the only upload target is `ppa:vietnamlinuxfamily/caram-os-test`) The test PPA is not created yet. The only upload is `caramos-desktop` test builds (`~test`), to the main PPA `ppa:vietnamlinuxfamily/caram-os`: no machine has a caramos-desktop package, so apt never pulls one onto a user's machine. `make upload-test` uploads only the source `caramos-desktop` and refuses once any caramos-desktop without `~test` is on the main PPA. The test PPA is still needed for any test build of caramos-ota and for anything after 1.7.0.
- Launchpad-like build: no network, no `python3-gi`, `HOME=/sbuild-nonexistent`, `LANG=C.UTF-8`, `LC_ALL=C.UTF-8`, deep build folder (qa 2.6).
- Maintainer scripts (none yet) take every path through `$DPKG_ROOT`, except arguments of the dpkg tools that read `DPKG_ROOT` themselves (design 4.2, A6).
- `fcitx5-lotus` comes from the Lotus repository (`https://fcitx5-lotus.pages.dev/apt/<codename>`), not from the PPA (design 4.1). The test VMs have that source from hook 0150.
- Steps inside a VM run as scripts copied into it (`vm-dev.sh run` / `vmcheck.sh`), never as commands typed over ssh (qa.md, section 1).
- Shared VMs: `mkdir /tmp/claude-1001/s/994752729997/scratchpad/vm-locks/<vm>.d || exit 1`, write the session name into `owner` inside it, remove the directory when done. Revert or delete only snapshots you made. Test VMs are fresh installs of the latest release (today `caram1.5.4n`, `caramxfce1.5.4`, `caramxfce1.5.4c`).
- `caramos-real` is read-only: listings over ssh, nothing installed or changed without the owner's OK for that time. It takes the same lock (`caramos-real.d`).
- Captured or committed data never holds secrets: no `/etc/shadow`, `/etc/gshadow`, `/etc/machine-id`, ssh host keys, `NetworkManager/system-connections`, GPG passphrases.
- No model identifiers in commits or PRs; commits end with the Co-Authored-By line the session gives.

## Review Focus

1. **PRs into `main` keep their checks** after Task 5 changes the triggers of `pr-checks.yml`: the 1.6.x releases still ship from `main` (Task 5 asserts `main` is still listed).
2. **caramos-ota still builds like Launchpad** after the build script is generalised and loses its network: Task 6 runs the caramos-ota build through the new script too.
3. **A test upload can never reach the real PPA:** `upload-test` has no PPA variable and refuses a version without `~test` (Task 10 test).
4. **The golden tool never copies a secret** off a VM (Task 1 test with every excluded file present).
5. **A Cinnamon file the patches do not recognise turns CI red with the patch's name,** instead of being skipped as on users' machines today (Task 9 test with an unknown file).

---

## Phase 0: checks, no product change

### Task 1: `qa-golden` capture and diff

**Files:**
- Create: `tools/qa/qa_golden.py`
- Create: `tools/qa/tests/test_qa_golden.py`
- Create: `tools/qa/README.md`

**Interfaces:**
- Produces:
  - CLI `python3 tools/qa/qa_golden.py capture NAME --out DIR [--root /] [--users u1,u2]`, run as root in a VM. Without `--users`, every account with uid 1000–59999 and a home directory.
  - CLI `python3 tools/qa/qa_golden.py diff A B [--allow FILE]`: exit 0 when every difference is allowed, 1 otherwise, 2 on a bad allow file.
  - `Runner = Callable[[list[str], str | None], str]` (command, user or None for root → stdout); `capture(name: str, out: Path, root: Path = Path("/"), users: list[str] | None = None, run: Runner = run_command) -> Path`.
  - `Difference(kind: str, key: str, before: str | None, after: str | None)`; `diff(a: Path, b: Path, allow: list[AllowRule]) -> tuple[list[Difference], list[Difference]]` (not allowed, allowed).
  - `AllowRule(pattern: str, reason: str)`; `load_allow(path: Path) -> list[AllowRule]`: one rule per line, `<fnmatch pattern on "kind:key">  # <reason>`; a rule without a reason raises `ValueError`.
  - `image_diff_ratio(a: Path, b: Path) -> float` (needs PIL; fraction of differing pixels).
- Capture layout under `DIR/NAME/`: `packages.txt`, `manual.txt`, `hold.txt`, `diversions.txt`, `files.tsv` (`path<TAB>sha256<TAB>mode<TAB>owner:group`, or `-> target` for a symlink), `identity/<file>`, `services.txt`, `user-units.txt`, `boot.txt`, `meta.json`, and per user `users/<name>/dconf.ini`, `users/<name>/xfconf/<channel>.txt`, `users/<name>/files.tsv`, `users/<name>/stamp.txt`. Screenshots taken from the host go in `shots/*.png`. Difference kinds are the file stems: `packages`, `files`, `dconf:<user>`, and so on. Every list is sorted, so two captures of an unchanged VM are byte-identical except `meta.json`.
- The file sets, commands and exclusions are qa.md 3.1, word for word.

- [ ] **Step 1: Write the failing tests** in `tools/qa/tests/test_qa_golden.py` (`unittest`, a fake root in a temp dir, a fake `Runner` that returns canned output per command):
  - `test_capture_skips_secrets`: the fake root holds `etc/hostname`, `etc/shadow`, `etc/gshadow`, `etc/machine-id`, `etc/ssh/ssh_host_ed25519_key`, `etc/NetworkManager/system-connections/home.nmconnection`. `files.tsv` lists `/etc/hostname` and none of the others.
  - `test_capture_is_stable`: two captures of the same fake root give identical files apart from `meta.json`.
  - `test_diff_changed_added_removed`: `files.tsv` differs by one changed, one added and one removed path → three `Difference`s with kind `files`.
  - `test_allow_rule_needs_reason`: `files:/etc/foo` without `#` → `ValueError`.
  - `test_allow_rule_matches`: rule `dconf:*:/org/cinnamon/desktop/background/*  # wallpaper` moves a matching difference to the allowed list.
  - `test_image_diff_ratio`: two 10x10 images, one pixel different → `0.01` (skip when PIL is missing).
- [ ] **Step 2: Run them and see them fail.** `python3 -m unittest discover -s tools/qa/tests -v` → errors: `qa_golden` cannot be imported.
- [ ] **Step 3: Implement `tools/qa/qa_golden.py`.** Stdlib only, plus a lazy `from PIL import Image` inside `image_diff_ratio`. Per-user commands run through `run(cmd, user)`, which uses `runuser -u <user> -- dbus-run-session -- <cmd>` so `xfconf-query` works for an account that is not logged in.
- [ ] **Step 4: Run the tests.** Same command → all pass.
- [ ] **Step 5: Write `tools/qa/README.md`:** copying the script into a VM (`/home/dungleviet/caramos-dev/pushdeb.sh`), the capture command, copying the result back, the host-side screenshots (`vm154n.sh shot`, `vm154x.sh shot`) at 1366x768 and 1920x1080, the RAM and boot-time measurements (qa.md 3.1: MemTotal − MemAvailable 60 s after login), and the allow-file format.
- [ ] **Step 6: Commit and open the PR.** `git add tools/qa && git commit -m "[build] qa-golden: capture and compare a machine's state (1.7 phase 0)"`.

### Task 2: Phase 0 checks on VMs and field data

**Files:**
- Create: `docs/caramos-1.7-packages/research/phase-0-checks.md`
- Create: `docs/caramos-1.7-packages/qa-runs/golden-trial/allow.txt`

**Interfaces:**
- Consumes: `qa_golden.py capture` and `diff` (Task 1).

- [ ] **Step 1: Take the Cinnamon VM.** `mkdir /tmp/claude-1001/s/994752729997/scratchpad/vm-locks/caram1.5.4n.d || exit 1`, write `owner`, then snapshot `qa-phase0`. If the lock exists, wait.
- [ ] **Step 2: `XDG_*` in a Cinnamon session.** Log in as the VM's test account (`<user>` below) and read the session's environment from its oldest Cinnamon process: `tr '\0' '\n' < /proc/$(pgrep -u <user> -o cinnamon)/environ | grep -E '^(DESKTOP_SESSION|XDG_(DATA|CONFIG)_DIRS)='`. Pass (the first half of DEF-05): `DESKTOP_SESSION=cinnamon`, `XDG_DATA_DIRS` starts with `/usr/share/cinnamon`, and `XDG_CONFIG_DIRS` has `/etc/xdg/xdg-cinnamon` before `/etc/xdg`.
- [ ] **Step 3: The same in cinnamon2d.** Set `XSession=cinnamon2d` in `/var/lib/AccountsService/users/<user>` (and `autologin-session=cinnamon2d` in `/etc/lightdm/lightdm.conf.d/99-qa.conf` when the VM logs in by itself), reboot, read the environment again. Pass: `DESKTOP_SESSION=cinnamon2d`, `XDG_DATA_DIRS` starts with `/usr/share/cinnamon2d`, `XDG_CONFIG_DIRS` has `/etc/xdg/xdg-cinnamon2d` before `/etc/xdg`. Then revert the VM to `qa-phase0`.
- [ ] **Step 4: What 1.x machines have in the session directories** (design 6, phase 0, item 1). On the VM, and read-only on `caramos-real`, list `/etc/xdg/xdg-cinnamon`, `/etc/xdg/xdg-cinnamon2d`, `/usr/share/cinnamon/applications` and `/usr/share/cinnamon2d`: for each one, whether it exists and is a real directory, then every file in it with its sha256 and `dpkg -S` owner (or "none"). Note `/etc/caramos-release` of each machine. Expected from the 1.5.4 Cinnamon ISO: `xdg-cinnamon/autostart/` holds `org.gnome.Evolution-alarm-notify.desktop` and `print-applet.desktop`, owned by no package, and the other three do not exist. `xdg-cinnamon2d/autostart/` comes with migration `20261215210000_lighten_cinnamon_session`, which is on `main` but in no release up to 1.5.4.12. So repeat this step on QA-C-160 once 1.6.0 is out.
- [ ] **Step 5: Trial captures.** On `caram1.5.4n` and on an Xfce 1.5.4 VM (`caramxfce1.5.4c`, locked and snapshotted the same way), or on QA-C-160 and QA-X-160 once 1.6.0 is out: capture `base-1`, capture `base-2` without changing anything, diff → no difference. Then, as the user, `gsettings set org.cinnamon.desktop.interface clock-show-date true` (Xfce: `xfconf-query -c xsettings -p /Net/ThemeName -s Adwaita`), and as root `touch /etc/apt/apt.conf.d/99qa`; capture `changed`; diff `base-1 changed` → exactly those two differences. Write the volatile keys you had to allow into `allow.txt`, each with its reason.
- [ ] **Step 6: Give the VMs back.** Revert each to `qa-phase0`, delete that snapshot, remove the lock directories.
- [ ] **Step 7: Field version spread.** In `/home/dungleviet/Documents/CaramOS/CaramOSLanding` (wrangler is logged in there):
  `npx wrangler d1 execute caramos-dong-hanh --remote --command "SELECT version, edition, COUNT(*) AS machines FROM active_machines WHERE day = (SELECT MAX(day) FROM active_machines WHERE day < (SELECT MAX(day) FROM active_machines)) GROUP BY version, edition ORDER BY machines DESC"`
  (the last complete UTC day; ids change every day, so never sum days).
- [ ] **Step 8: Write `research/phase-0-checks.md`:**
  - the `XDG_*` values of both sessions, pass or fail;
  - the listing of step 4 per machine;
  - the golden trial and its allow list;
  - the version table, with the share of machines on 1.0.x and 1.3.x (the A1 matrix) and on each 1.5.x.

  If a step 2 or 3 check fails, stop and write to the owner: `caramos-settings-cinnamon` (design 4.1) then needs another way to put its directories first. If a machine has files in these directories that step 4 did not expect, list them as adoption candidates for Task 3.
- [ ] **Step 9: Commit and open the PR.** `git add docs/caramos-1.7-packages && git commit -m "[docs] 1.7 phase 0: XDG check, session directories, golden trial, field versions"`.

### Task 3: Owner and conffile status of every file the packages take over

**Files:**
- Create: `tools/qa/file_owners.py`
- Create: `tools/qa/tests/test_file_owners.py`
- Create: `docs/caramos-1.7-packages/research/takeover-paths.txt`
- Create: `docs/caramos-1.7-packages/research/file-owners.md`
- Modify: `docs/caramos-1.7-packages/design.md` and `design.vi.md` (section 6, phase 0, item 4)

**Interfaces:**
- Produces:
  - `tree_listing(squashfs: Path) -> dict[str, str]`: path → `f`, `d` or `l`, from `unsquashfs -lls`.
  - `dpkg_owners(admindir: Path) -> dict[str, list[str]]`, from `info/*.list`.
  - `dpkg_conffiles(admindir: Path) -> set[str]`, from `info/*.conffiles`.
  - `dpkg_diversions(admindir: Path) -> dict[str, tuple[str, str]]`: path → (divert-to, package), from the three-line records of `diversions`.
  - `Row(path: str, kind: str, owners: list[str], conffile: bool, diverted_by: str | None)`; `describe(paths: list[str], listing, owners, conffiles, diversions) -> list[Row]`.
  - CLI `python3 tools/qa/file_owners.py ISO PATHS_FILE` → TSV on stdout. It copies `/casper/filesystem.squashfs` out with `osirrox`, lists it, extracts only `var/lib/dpkg` with `unsquashfs -d`, and needs no root.

- [ ] **Step 1: Write the failing tests** with a fake admindir (`info/base-files.list`, `info/mint-info.conffiles`, a `diversions` file with one record) and a fake listing:
  - `test_owner_and_conffile`: `/etc/issue` owned by `base-files`, conffile → `Row(kind="f", owners=["base-files"], conffile=True)`.
  - `test_unowned_directory`: `/etc/xdg/caramos-xfce` absent from every `.list`, kind `d` → `owners == []`.
  - `test_missing_path`: a path not in the listing → kind `-`.
  - `test_diversion`: a diverted path reports its package.
- [ ] **Step 2: Run them and see them fail.** `python3 -m unittest discover -s tools/qa/tests -v`.
- [ ] **Step 3: Implement `tools/qa/file_owners.py`.**
- [ ] **Step 4: Run the tests** → pass.
- [ ] **Step 5: Build `research/takeover-paths.txt`:** one target path per line with a `# source` comment, from:
  - every file and link under `config/includes.chroot` and `config/includes.chroot.xfce` (the overlay copies them to the same path);
  - every path that the hooks and the migrations of kinds A, B, C and G write (`research/inventory.md`, sections 2 and 3), the Lotus source and key of hook 0150 included;
  - the five identity files of design 4.1.1;
  - the session directories and files found in Task 2, step 4.

  Paths that stay in caramos-ota (inventory section 7) are left out.
- [ ] **Step 6: Run it on both ISOs:** `CaramOS-1.5.4-cinnamon-amd64.iso` and `CaramOS-1.5.4-xfce-amd64.iso` in `/home/dungleviet/Documents/CaramOS/`, working in the scratchpad.
- [ ] **Step 7: Write `research/file-owners.md`:** one table (path, then per ISO: kind, owner, conffile), and counts per class:
  - owned by no package (adopt by checksum or ship as is);
  - owned by a Mint or Ubuntu package (divert or leave);
  - conffiles (`.caramos-adopt`, design 4.5);
  - real directories that must never become symlinks (design 4.2).

  Then point design 6, phase 0, item 4 at this file: in `design.md` replace "The full adoption list and the Cinnamon ISO remain." and in `design.vi.md` replace ", còn danh sách đầy đủ và ISO Cinnamon".
- [ ] **Step 8: Commit and open the PR.** `git commit -m "[docs] 1.7 phase 0: owners of every file the packages take over"`.

### Task 4: Test PPA and phase 0 sign-off (changed 20/12, owner: no test PPA, main PPA check)

**Files:**
- Create: `docs/caramos-1.7-packages/qa-runs/phase-0.md`

- [ ] **Step 1: Nothing to create** (changed 20/12, owner). The owner creates no PPA in phase 0: `caramos-desktop` test builds go to the main PPA until 1.7.0. (Was: the owner creates `caram-os-test`, display name "CaramOS test".)
- [ ] **Step 2: Check the main PPA answers** (changed 20/12, owner). `curl -s -o /dev/null -w '%{http_code}\n' https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os` → `200`.
- [ ] **Step 3: Write `qa-runs/phase-0.md`:** each item of the GĐ0 row of qa.md 6 with its result and a link to its evidence (Tasks 1–3, this check).
- [ ] **Step 4: Commit and open the PR.** The owner's OK in that PR closes phase 0 (qa.md 6, "Người ký xong một giai đoạn").

---

## Phase 1: package skeleton and CI

### Task 5: CI for pull requests into the branch

**Files:**
- Modify: `.github/workflows/pr-checks.yml` (the `on:` block and the header comment)
- Modify: `docs/caramos-1.7-packages/README.md` (the "CI" line under "Nhánh")

- [ ] **Step 1: Change the triggers** to `pull_request: branches: [main, caramos-1.7-packages]` and `push: branches: [main, caramos-1.7-packages]`. Keep `paths-ignore` and `workflow_dispatch`. Say so in the header comment, and in the README's "CI" line.
- [ ] **Step 2: Check it locally.** `python3 -c "import yaml,sys; on=yaml.safe_load(open('.github/workflows/pr-checks.yml'))[True]; assert on['pull_request']['branches']==['main','caramos-1.7-packages'], on; assert on['push']['branches']==['main','caramos-1.7-packages'], on; print('ok')"` → `ok` (PyYAML reads `on:` as `True`).
- [ ] **Step 3: Commit, push, open the PR** (`[build] PR checks also run for pull requests into caramos-1.7-packages`). The PR's own checks must run: `gh api repos/VN-Linux-Family/CaramOS/commits/<head sha>/check-runs --jq '.total_count'` → at least 7, all green. Then merge.

### Task 6: `caramos-desktop` skeleton, built like Launchpad, lintian clean

**Files:**
- Create: `packages/caramos-desktop/debian/{control,changelog,copyright,rules,source/format,source/options}`
- Create: `packages/caramos-desktop/debian/<binary>.lintian-overrides` (only where step 5 needs one)
- Create: `packages/caramos-desktop/Makefile`, `packages/caramos-desktop/README.md`, `packages/caramos-desktop/.gitignore` (`dist/`)
- Modify: `.github/scripts/launchpad-like-build.sh`
- Modify: `.github/workflows/pr-checks.yml` (new job `desktop-launchpad`)

**Interfaces:**
- Produces:
  - Source `caramos-desktop`, version `1.7.0-0caramos1` (distribution `noble`), binaries `caramos-desktop-cinnamon`, `caramos-desktop-xfce`, `caramos-settings-common`, `caramos-settings-cinnamon`, `caramos-settings-xfce`, `caramos-branding`, all `Architecture: all`.
  - `.github/scripts/launchpad-like-build.sh TREE [PACKAGE] [OUT]`: `PACKAGE` defaults to `caramos-ota`; with `OUT`, the built `.deb` files are copied there; with `LINTIAN=1`, lintian runs on the result and fails on any `E:`.
  - `make -C packages/caramos-desktop lp-build` (that script on a `git archive` copy of HEAD, `LINTIAN=1`, output in `packages/caramos-desktop/dist/`, git-ignored and in `debian/source/options` `tar-ignore`).

- [ ] **Step 1: Write `debian/control`.** `Source: caramos-desktop`, `Section: misc`, `Priority: optional`, the maintainer line of caramos-ota, `Standards-Version: 4.6.2`, `Build-Depends: debhelper-compat (= 13)`, `Rules-Requires-Root: no`. Binaries:
  - the two metas (`Section: metapackages`): `Depends: ${misc:Depends}, mint-meta-<edition>, caramos-settings-common (= ${binary:Version}), caramos-settings-<edition> (= ${binary:Version}), caramos-branding (= ${binary:Version}), caramos-ota, fcitx5, fcitx5-lotus`. No `Recommends` yet (phase 2 copies `config/packages*.txt`);
  - `caramos-settings-common`: `Depends: ${misc:Depends}, caramos-ota`;
  - `caramos-settings-cinnamon`, `caramos-settings-xfce`: `Depends: ${misc:Depends}, caramos-settings-common (= ${binary:Version})`;
  - `caramos-branding`: `Depends: ${misc:Depends}`.

  `caramos-ota` has no floor here; see Global Constraints. Equal versions between the packages of one source are my call: they are released and phased together (design 4.1.3), so a mixed set never has to work.
- [ ] **Step 2: The rest of `debian/`.**
  - `changelog`: the one entry above (`  * Package skeleton: phase 1 of docs/caramos-1.7-packages/design.md.`);
  - `copyright`: caramos-ota's DEP-5 form, `Files: *`, GPL-3+;
  - `rules`: `dh $@`;
  - `source/format`: `3.0 (native)`, like caramos-ota.
- [ ] **Step 3: Generalise `launchpad-like-build.sh`.** First `docker build` an image `caramos-lp-noble` from `ubuntu:24.04` with `build-essential debhelper dpkg-dev fakeroot gettext python3 lintian`; only this needs the network. Then run the build in it with `docker run --network none`. Keep every other condition of today's script:
  - no `python3-gi` (checked);
  - `useradd -M -d /sbuild-nonexistent buildd`;
  - `env -i` with `HOME=/sbuild-nonexistent LANG=C.UTF-8 LC_ALL=C.UTF-8`;
  - the deep `/build/<pkg>-Q2xk7a/` folder;
  - `dpkg-source -b` then `-x`, then `dpkg-buildpackage -us -uc -b`.

  Update the usage lines in its header.
- [ ] **Step 4: Build it.** `d=$(mktemp -d) && git archive HEAD packages/caramos-desktop | tar -x -C "$d" && LINTIAN=1 .github/scripts/launchpad-like-build.sh "$d" caramos-desktop "$d/out" && ls "$d/out"` → exactly the six `<binary>_1.7.0-0caramos1_all.deb`.
- [ ] **Step 5: lintian clean.** No `E:`. For each `W:` left, either fix it or add an override with its reason on the line above, in `debian/<binary>.lintian-overrides`. Expected: the settings and branding packages have no payload until phase 2, so `empty-binary-package`, reason "filled in phase 2".
- [ ] **Step 6: caramos-ota still builds like Launchpad.** `d=$(mktemp -d) && git archive HEAD packages/caramos-ota | tar -x -C "$d" && .github/scripts/launchpad-like-build.sh "$d"` → the `caramos-ota_*_all.deb` is built, with no network.
- [ ] **Step 7: CI job `desktop-launchpad`** in `pr-checks.yml`, beside `ota-launchpad`: the step 4 commands, then `test "$(ls "$d/out"/*.deb | wc -l)" = 6`, and upload `out/*.deb` as artifact `caramos-desktop-debs` (7 days).
- [ ] **Step 8: Makefile and README.**
  - Targets: `lp-build` (above), `build` (`dpkg-buildpackage -us -uc -b`), `source` (`dpkg-buildpackage -S -us -uc -d`), `test` (Task 8), `clean`.
  - README: what the package is, the six binaries, the commands, a link to `docs/caramos-1.7-packages/`.
- [ ] **Step 9: Commit and open the PR** (`[build] caramos-desktop: package skeleton, built like Launchpad without network (1.7 phase 1)`); merge when green. Covers PKG-01 and PKG-03.

### Task 7: One version script for caramos-ota and `caramos-desktop` (PKG-04, PKG-05)

**Files:**
- Modify: `packages/caramos-ota/tools/prepare-release.py`
- Modify: `packages/caramos-ota/tests/test_prepare_release.py`
- Create: `packages/caramos-desktop/tests/test_versions.py`

**Interfaces:**
- Produces:
  - `prepare-release.py VERSION [--check]` stamps, as today, `scripts/config.sh`, `release_metadata.py`, `constants.py` and caramos-ota's changelog. It now also stamps `packages/caramos-desktop/debian/changelog`: entry `caramos-desktop (<VERSION>-0caramos1) noble; urgency=medium`, bullet `  * Release CaramOS <VERSION>.`. `--check` covers all five.
  - `update_changelog(source: str, package: str, package_version: str, version: str, timestamp: str, bullets: list[str]) -> str`.
  - Module constant `DESKTOP_CHANGELOG`, patchable in tests like `CHANGELOG`.
- `make -C packages/caramos-ota prepare-release VERSION=x` stays the command (AGENTS.md).
- Not in this task: the per-release package list. It comes in phase 4a with the code that reads it (Global Constraints).

- [ ] **Step 1: Write the failing tests** in `test_prepare_release.py`, in the style of `test_stamps_only_release_metadata_files` (temp tree, `mock.patch.object` on the path constants, `DESKTOP_CHANGELOG` included):
  - `test_stamps_caramos_desktop_changelog`: after `prepare("1.7.0", check=False)`, its first line is `caramos-desktop (1.7.0-0caramos1) noble; urgency=medium`, and `prepare("1.7.0", check=True)` passes.
  - `test_check_names_unstamped_desktop_changelog`: only the desktop changelog left behind → `RuntimeError` naming `packages/caramos-desktop/debian/changelog`.
  - `test_touches_only_version_files`: the set of changed files is exactly the five.
- [ ] **Step 2: Write `packages/caramos-desktop/tests/test_versions.py`** (PKG-04, `dpkg --compare-versions` through `subprocess`):
  - `test_release_order`: `1.6.0-0caramos1 lt 1.7.0~test1-0caramos1`, `1.7.0~test1-0caramos1 lt 1.7.0-0caramos1`, `1.7.0-0caramos1 lt 1.7.0.1-0caramos1`;
  - `test_above_caramos_ota_1_6`: caramos-ota's newest 1.6.x changelog version is `lt` caramos-desktop's changelog version. It exists on the branch once the branch has merged `main` after 1.6.0; the test is skipped while there is none;
  - `test_no_series_suffix`: neither top changelog version matches `~\d\d\.\d\d` or contains `noble`.
- [ ] **Step 3: Run them.** `python3 -m unittest packages/caramos-ota/tests/test_prepare_release.py -v` → the three new tests fail. `python3 -m unittest discover -s packages/caramos-desktop/tests -p 'test_versions.py' -v` → pass already: they guard facts that Task 6's changelog must keep.
- [ ] **Step 4: Implement** the second changelog in `prepare-release.py`. caramos-ota's own bullets stay as they are. Every existing test in `test_prepare_release.py` patches `DESKTOP_CHANGELOG` too.
- [ ] **Step 5: Run both again** → pass. Also run the whole caramos-ota suite as the Launchpad-like build runs it (Task 6, step 6). The caramos-ota source tree has no `packages/caramos-desktop`, so no test may read the real one.
- [ ] **Step 6: Commit and open the PR** (`[build] One release script stamps caramos-ota and caramos-desktop`); merge when green.

### Task 8: Fake-root harness and the `$DPKG_ROOT` lint (MS-19)

**Files:**
- Create: `packages/caramos-desktop/tests/harness.py`
- Create: `packages/caramos-desktop/tests/test_fakeroot_install.py`
- Create: `packages/caramos-desktop/tests/dpkg_root_lint.py`
- Create: `packages/caramos-desktop/tests/test_dpkg_root_lint.py`
- Modify: `packages/caramos-desktop/Makefile` (`test`), `.github/workflows/pr-checks.yml` (job `desktop-scripts`)

**Interfaces:**
- Produces:
  - `class FakeRoot` in `harness.py`:
    - `__init__(self, base: Path)` makes `base/var/lib/dpkg/{status,available}` (empty), `info/`, `updates/`, `triggers/`, `base/var/log/` and `base/tmp/`;
    - `dpkg(self, *args: str, fail_at: str | None = None) -> subprocess.CompletedProcess[str]` runs `fakeroot dpkg --root=<base> --admindir=<base>/var/lib/dpkg --force-not-root --force-script-chrootless --force-depends --log=<base>/var/log/dpkg.log <args>`, with `cwd=<base>` and `TMPDIR=<base>/tmp`, and with `QA_FAIL_AT=<fail_at>` in the environment when given (used by the abort tests of phase 2, qa.md 3.2);
    - `install(self, *debs: Path)`, `purge(self, *packages: str)`, `status(self, package: str) -> str` (`${db:Status-Abbrev}`).
  - `debs() -> list[Path]`: the `.deb` files in `$CARAMOS_DESKTOP_DEBS`; the tests skip when it is unset.
  - `find_unrooted_paths(script: str) -> list[tuple[int, str]]` in `dpkg_root_lint.py` (line number, path): absolute paths under `/etc /usr /var /lib /boot /opt /srv /home /root` that are not written as `$DPKG_ROOT/...` or `${DPKG_ROOT}/...`. It ignores comments, the shebang, and the arguments of `dpkg-divert`, `dpkg-statoverride`, `dpkg-trigger`, `dpkg-maintscript-helper` and `update-alternatives`: they read `DPKG_ROOT` themselves (check each man page's ENVIRONMENT section and drop any that does not).
  - CLI `python3 dpkg_root_lint.py packages/caramos-desktop/debian`: checks every `*.preinst *.postinst *.prerm *.postrm *.config`, prints `file:line: path`, exits 1 on any.

- [ ] **Step 1: Write the failing tests.**
  - `test_dpkg_root_lint.py`:
    - `cp /etc/a /etc/b` → 2 findings;
    - `cp "$DPKG_ROOT/etc/a" "${DPKG_ROOT}/etc/b"` → none;
    - `# see /etc/a` → none;
    - `dpkg-divert --package caramos-branding --rename --divert /usr/lib/os-release.distrib --add /usr/lib/os-release` → none;
    - `test_package_scripts_are_clean`: the CLI on `packages/caramos-desktop/debian` exits 0.
  - `test_fakeroot_install.py`:
    - `test_all_binaries_install`: status `ii` for the six;
    - `test_install_writes_only_inside_root`: run the install under `strace -f -qq -e trace=openat,creat,mkdir,mkdirat,rename,renameat,renameat2,unlink,unlinkat,symlink,symlinkat,link,linkat,chmod,fchmodat`. Every absolute path in a writing call is under the fake root or `/dev/`. A writing call is an `openat` with `O_WRONLY`, `O_RDWR` or `O_CREAT`, or any other listed call;
    - `test_purge_leaves_only_dpkg_records`: after purging the six, `find <root> -type f` lists only files under `var/lib/dpkg` and `var/log`.
- [ ] **Step 2: Run them and see them fail.** `CARAMOS_DESKTOP_DEBS=<out of Task 6 step 4> python3 -m unittest discover -s packages/caramos-desktop/tests -v`.
- [ ] **Step 3: Implement `harness.py` and `dpkg_root_lint.py`.**
- [ ] **Step 4: Run them** → pass.
- [ ] **Step 5: `make test`** builds the six `.deb` files with `dpkg-buildpackage -us -uc -b` into `dist/` and runs the suite with `CARAMOS_DESKTOP_DEBS=dist`.
- [ ] **Step 6: CI job `desktop-scripts`:** install `build-essential debhelper dpkg-dev fakeroot strace`, then `make -C packages/caramos-desktop test`. It runs as the runner user, without sudo, so a write outside the fake root fails as well.
- [ ] **Step 7: Commit and open the PR** (`[build] caramos-desktop: fake-root harness and DPKG_ROOT lint (MS-19)`); merge when green.

### Task 9: Check every Cinnamon patch against Mint's newest Cinnamon (CIN-01)

**Files:**
- Create: `tools/qa/cinnamon_patch_check.py`
- Create: `tools/qa/tests/test_cinnamon_patch_check.py`
- Modify: `.github/workflows/pr-checks.yml` (job `qa-tools`)

**Interfaces:**
- Consumes: the pure patch functions of caramos-ota, imported as `caramos_ota_update.migrations.<id>.migration` with `PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages`, the way `caramos_ota_update/cinnamon_patches.py` imports them.
- Produces:
  - `latest(packages_files: dict[str, str], package: str) -> tuple[str, str]`: (version, `Filename`) of the highest version of `package` across the given `Packages` texts (component → text), compared with `dpkg --compare-versions`.
  - `Change(name: str, package: str, path: str, apply: Callable[[str], str | None])`; `apply` returns the patched text, or `None` when the file is not one the patch knows.
  - `CHANGES: tuple[Change, ...]`, in the order `cinnamon_patches.restore()` runs them; changes to the same file are chained:

    | name | package | path under `/` | call | not known when |
    |---|---|---|---|---|
    | running-dot | cinnamon-common | `usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js` | `20260803120000_apply_three_dock_taskbar._build_app_group_with_running_dot(t)` | returns `None` |
    | tray-hover | cinnamon-common | `usr/share/cinnamon/applets/systray@cinnamon.org/applet.js` | same module, `_build_systray_hover(t)` | returns `None` and `cinnamon_patches.NATIVE_FULL_HEIGHT_TRAY` is not in `t` |
    | wallpaper-collection | cinnamon-common | `usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py` | `20260804223346_change_default_wallpaper._patched_cinnamon_source(t)` | raises `RuntimeError` |
    | lunar-calendar | cinnamon-common | `usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js` | `20261120100200_lunar_calendar.patched("calendar.js", t)` | returns `""` |
    | lunar-applet | cinnamon-common | `usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js` | same, `patched("applet.js", t)` | returns `""` |
    | hidden-password | cinnamon-common | `usr/share/cinnamon/js/misc/inputMethod.js` | `20261123120000_hidden_password_typing.patched(t)` | returns `""` |
    | tray-order | cinnamon-common | `usr/share/cinnamon/applets/systray@cinnamon.org/applet.js` | `20261124180000_tray_icons_keep_their_place.patched(t)` | returns `""` |
    | nemo-menu-spaces | nemo-data | `usr/share/nemo/actions/change-background.nemo_action` | `20261210120000_nemo_menu_spaces.patched(t)` | returns `""` |
    | taskbar-room | cinnamon-common | `usr/share/cinnamon/js/ui/panel.js` | `20261215100000_taskbar_apps_keep_their_room.patched(t)` | returns `""` |

  - `check(roots: dict[str, Path]) -> list[str]`: one line per failure, `<name>: <path>` (missing file or not known).
  - CLI `python3 tools/qa/cinnamon_patch_check.py [--mirror http://packages.linuxmint.com] [--dist zena]`:
    - reads `dists/<dist>/{main,upstream,import,backport}/binary-amd64/Packages.gz` (on 20/12 both packages are in `backport`);
    - downloads the newest `cinnamon-common` and `nemo-data` and unpacks each with `dpkg-deb -x`;
    - prints `<n> changes apply to cinnamon-common <v>, nemo-data <v>` and exits 0, or prints each failure and exits 1.

- [ ] **Step 1: Write the failing tests** (no network):
  - `test_latest_across_components`: `backport` has `cinnamon-common` `6.6.9+zena`, `main` has `6.6.4+zena` → `("6.6.9+zena", <backport Filename>)`.
  - `test_unknown_file_fails_with_name`: a root whose `panel.js` lacks the anchor → `check()` contains `taskbar-room: usr/share/cinnamon/js/ui/panel.js`.
  - `test_missing_file_fails`: a root without `inputMethod.js` → `hidden-password: ...` in the result.
  - `test_native_full_height_tray_is_fine`: a tray file holding `NATIVE_FULL_HEIGHT_TRAY` but none of the hover anchors is not reported under `tray-hover`.
- [ ] **Step 2: Run them and see them fail.** `PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages python3 -m unittest discover -s tools/qa/tests -p 'test_cinnamon*' -v`.
- [ ] **Step 3: Implement `tools/qa/cinnamon_patch_check.py`.**
- [ ] **Step 4: Run the tests** → pass. Then run the CLI against the real mirror. Expected on 20/12: `9 changes apply to cinnamon-common 6.6.9+zena, nemo-data 6.6.3+zena`. A failure here is a real finding: write it into the PR and tell the owner, since users' machines skip that patch silently today.
- [ ] **Step 5: CI job `qa-tools`** in `pr-checks.yml`: install `python3-pil`, run every test in `tools/qa/tests` (those of Tasks 1, 3 and 9) with the `PYTHONPATH` above, then run the CLI. The CLI needs the network, which is fine outside the Launchpad-like build.
- [ ] **Step 6: Commit and open the PR** (`[build] CI checks every Cinnamon patch against Mint's newest Cinnamon (CIN-01)`); merge when green. In phase 2 the patches move into `caramos-settings-cinnamon` as patch files (design 4.4), and this check switches to them.

### Task 10: Upload to the test PPA (PKG-08) (changed 20/12, owner: `caramos-desktop` `~test` builds to the main PPA)

**Files:**
- Modify: `packages/caramos-desktop/Makefile` (target `upload-test`)
- Create: `packages/caramos-desktop/tests/test_upload_test.py`

**Interfaces:**
- Produces: `make -C packages/caramos-desktop upload-test N=<n>`. It:
  - refuses without a positive integer `N`, with `$(error)`, so the check fires under `make -n` too;
  - copies HEAD with `git archive`;
  - in the copy, changes the first changelog line's `<v>-0caramos1` into `<v>~test<N>-0caramos1`;
  - runs `dpkg-buildpackage -S -us -uc -d`;
  - refuses unless the `.changes` version contains `~test`;
  - signs with `debsign -k$(GPG_KEY)`, `GPG_KEY` defaulting to the key in caramos-ota's Makefile;
  - refuses unless the `.changes` `Source:` is `caramos-desktop` (changed 20/12, owner);
  - before signing, runs `python3 -I tools/released-on-ppa.py`, which asks Launchpad's API for every caramos-desktop version on the main PPA, and refuses if one has no `~test` or the query fails (changed 20/12, owner);
  - uploads with `dput ppa:vietnamlinuxfamily/caram-os` (changed 20/12, owner; was `caram-os-test`).

  The PPA name is written in the recipe, not taken from a variable.

- [ ] **Step 1: Write the failing test** `test_upload_test.py`:
  - `make -n upload-test` without `N` exits non-zero;
  - `make -n upload-test N=1` prints a `dput` line whose target is exactly `ppa:vietnamlinuxfamily/caram-os`, and no line names `caram-os-test` (changed 20/12, owner);
  - a `PPA` variable does not change the target;
  - the helper, with a mocked Launchpad answer: nothing published or only `~test` → allowed; `1.7.0-0caramos1` → refused; HTTP error or bad JSON → refused; every page of `next_collection_link` read (changed 20/12, owner).
- [ ] **Step 2: Run it and see it fail.** `python3 -m unittest discover -s packages/caramos-desktop/tests -p 'test_upload_test.py' -v`.
- [ ] **Step 3: Implement the target;** the same command → pass.
- [ ] **Step 4: Commit and open the PR** (`[build] caramos-desktop: upload to the test PPA only`); merge when green.
- [ ] **Step 5: Upload.** Unlock the signing key the way caramos-ota releases do (`make -C packages/caramos-ota gpg-unlock`; an agent gives gpg `--pinentry-mode loopback --passphrase-file ~/.config/caramos-release/gpg-passphrase` and never prints the file). Then run `make -C packages/caramos-desktop upload-test N=1` from a clean checkout of the merged branch.
- [ ] **Step 6: Wait for Launchpad** (changed 20/12, owner: main PPA). `curl -s 'https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os?ws.op=getPublishedSources&source_name=caramos-desktop&exact_match=true'` → status `Published`, and `getPublishedBinaries` with `binary_name=caramos-` lists the six as `Published`. Launchpad can take hours; do other tasks meanwhile.
- [ ] **Step 7: Install on a VM.** Lock `caram1.5.4n` and snapshot `qa-pkg08`. The VM already reads the main PPA (changed 20/12, owner; was: add the test PPA as a second source), so `sudo apt-get update && sudo apt-get install -y caramos-desktop-cinnamon`. Expected: four packages installed at `1.7.0~test1-0caramos1`, `dpkg --audit` empty, `caramos-ota --check` still succeeds. Revert to `qa-pkg08`, delete it, unlock.

### Task 11: The release steps, written and tried (REL-01: M1 items 2–4)

**Files:**
- Create: `docs/release-process.md`
- Create: `docs/caramos-1.7-packages/qa-runs/phase-1.md` (the timing part)

- [ ] **Step 1: Write `docs/release-process.md`.**
  - Section "1.6.x" lists today's steps as they are really done: the hook plus migration for one change, `prepare-release`, the `RELEASE_HISTORY` entry by hand, the source-package test with `gi` blocked and `HOME=/sbuild-nonexistent`, `make upload`, the tag and CI ISO, the landing and the notes (AGENTS.md, `docs/release-version-tracking.md`, `packages/caramos-ota/Makefile`).
  - Section "1.7.x" turns design 4.9 into commands: version script, PR with checks, merge, `upload-test`, VM check, upload, rollout percentage, ISO when needed. The list step of 4.9 is marked "from phase 4a".
  - End with the two step counts.
- [ ] **Step 2: Timed dry run** (M1 item 4), on a scratch branch that is never merged:
  1. Start a clock.
  2. Change one line of `caramos-desktop`: in phase 1 the long description of `caramos-settings-common`, since the packages carry no defaults yet.
  3. Run `make -C packages/caramos-ota prepare-release VERSION=1.7.0`.
  4. Push, open the PR, wait for green checks, then close it instead of merging: a merge would put caramos-ota's 1.7.0 stamp on the branch before the release.
  5. Run `upload-test N=2` from the scratch branch.

  Stop the clock when Launchpad accepts the upload, and time again from Published to the VM check. Pass: under 30 minutes of human time, Launchpad's wait excluded. Repeat in phase 2 with a real default file.
- [ ] **Step 3: Commit and open the PR** (`[docs] Release steps for 1.6.x and 1.7.x, and a timed dry run`); merge when green.

### Task 12: Phase 1 sign-off

- [ ] **Step 1:** Run the GĐ1 row of qa.md 6 and record each result with a link in `docs/caramos-1.7-packages/qa-runs/phase-1.md`:
  - `ms-harness` in CI (job `desktop-scripts`);
  - PKG-01, PKG-03, PKG-04, the GĐ1 part of PKG-05, PKG-08;
  - CIN-01 (job `qa-tools`), MS-19, REL-01;
  - `pr-checks.yml` on PRs into the branch.
- [ ] **Step 2:** Update `docs/caramos-1.7-packages/README.md` (status: phase 1 done, next: phase 2), commit, open the PR. The owner's OK in that PR closes phase 1.
