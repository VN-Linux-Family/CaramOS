# Open items for phase 2, carried from phases 0 and 1

Written on 2026-12-20, after the final review of phases 0 and 1 (`caramos-1.7-packages`, 6a1b595..b35ef67) and the
fixes that followed it. Each item says where it comes from and why phase 2 has to look at it. None of them blocks
phase 1; each one can make phase 2 pass a check it should fail, or fail one it should pass.

## 1. System paths that migrations write but takeover-paths.txt does not list

Design 6 requires the packages to include everything the 1.6.x migrations write. Task 3 built
[takeover-paths.txt](takeover-paths.txt) from the migrations of kinds A, B, C and G, and left out the rows whose kinds
are only D, E or H (inventory section 3). Some of those rows write system paths, not only home folders:

| Path | Written by | Kind in the inventory |
|---|---|---|
| `/var/lib/lightdm/.config/gtk-3.0/gtk.css` (and its folders `.config`, `.config/gtk-3.0`) | migrations 20261210190000_login_names_readable, 20261213200100_login_list_readable, 20261215100100_login_back_button_visible (all through `install()` of the first) | E |
| `/etc/skel/.local/share/locale/<language>/LC_MESSAGES/<uuid>.mo` (folder `/etc/skel/.local/share/locale`) | migration 20261016220000_translate_cinnamon_spices (fetched spices); migration 20261117100100_nemo_actions_in_menu (Nemo actions, through the same helper) | E+H; the second row is listed for its other paths, not for these |
| `/etc/skel/Desktop/mintinstall.desktop` | migration v1_0_8 (Software Manager on the desktop) | D+E; `/etc/skel/Desktop` is listed, the file is not, and its comment does not name v1_0_8 |

They are **not yet in takeover-paths.txt, and [file-owners.md](file-owners.md) was not regenerated**: the two files
stay as Task 3 made them, consistent with each other. Phase 2 has to add these paths and re-run Task 3's table
(`tools/qa/file_owners.py` on both 1.5.4 ISOs, commands in file-owners.md), then decide for each:

- the greeter CSS is a file in a system account's home folder: ship it in `caramos-settings-common` (with the
  `.caramos-adopt` handling of design 4.5, since 1.x machines already have it), or move the rules to a place GTK
  reads for the greeter without a home folder;
- the `.mo` files in `/etc/skel` only reach new accounts, and each spice or action is fetched at build time today;
  phase 2 either ships them in `/etc/skel` as today or puts the compiled files somewhere every account reads, then
  drops the per-user copies;
- `mintinstall.desktop` on the desktop of new accounts: ship it, or drop it if the Software Manager stays hidden
  (migration 20261215140000).

To find more of the same kind: every string literal of every migration, compared with takeover-paths.txt without
counting a listed parent folder as cover (Task 3's scan), restricted this time to the D-, E- and H-only rows.

**qa-golden:** `/var/lib/lightdm/.config/gtk-3.0` is now one of the system trees that `qa_golden.py capture` hashes
(`SYSTEM_TREES`, test `test_capture_records_greeter_css`, `tools/qa/README.md`), so a package-built machine that loses
the greeter CSS shows up in the comparison. Only that folder is captured: the rest of `/var/lib/lightdm` holds the
greeter's X cookie (`.Xauthority`), which is a credential and changes at every boot. The `/etc/skel` files above are
already captured, as part of `/etc`.

## 2. The fake-root harness (packages/caramos-desktop/tests/harness.py)

Source: Task 8 report and reviews; final review I1 and I2. After the final fixes the harness refuses root, gives the
scripts a minimal environment and a HOME outside the fake root, and checks every dpkg call under strace
(`FakeRoot(traced=True)`), install and purge alike; the purge test lists symlinks and directories. What it still
does not see:

- **Relative and dirfd writes.** `written_paths` keeps only absolute paths. A script that `cd`s and writes `x`, or a
  call on a directory descriptor (`openat(3, "x", ...)`), is not seen. `strace -y` prints the path behind each
  descriptor and would close this.
- **`rmdir`, `truncate` and `fchownat` are not traced**, so a script that removes a host folder, empties a host file
  or changes its owner passes. Add them to `TRACED`.
- **pid reuse.** `hook_processes` follows pids through `clone`/`fork`; a pid the kernel reuses during one dpkg call
  could carry the "host hook" mark to an unrelated process. Unlikely in a short call, but possible.
- **A host `path-exclude` still applies.** dpkg reads the host's `/etc/dpkg/dpkg.cfg.d/` whatever `--root` says. On
  a minimized image (Ubuntu's `excludes` file drops `/usr/share/doc`, man pages, locales) the fake root would miss
  those files. If phase 2 runs the harness on such an image and checks unpacked files, add `--path-include=*` to
  `FakeRoot.argv`: options on the command line come after the configuration files.
- **Host hooks still run** during fake-root dpkg calls (needrestart's status-logger on GitHub's runners). Their
  writes are only set apart from the packages' writes, not prevented.

## 3. The `$DPKG_ROOT` lint (packages/caramos-desktop/tests/dpkg_root_lint.py)

Source: Task 8 report and review. False negatives to fix before phase 2 writes the first real maintainer scripts:

- a single-quoted `'$DPKG_ROOT/...'` passes, although the shell does not expand it there;
- a dpkg tool name inside a string (`echo "run dpkg-divert later"; cp x /etc/y`) suppresses the check for the rest of
  that command;
- `/lib64`, `/run` and `/tmp` are not among the checked prefixes.

## 4. qa-golden (tools/qa/qa_golden.py)

Source: Task 1, Task 1b and Task 2 reports.

- **Item types of xfconf arrays are lost.** An array is recorded as a JSON list of its items as text, so `["1"]`
  as an int and as a string read the same. A type change in a panel array would not show.
- **A command's own GLib warnings keep their pid and time.** The `!error` lines drop the pid and time only from the
  private D-Bus session's lines (`dbus-daemon`, `xfconfd`). A failing command that prints `(process:1234): GLib-...`
  itself gives a different line in every capture.
- **Captures made before Task 1b cannot be compared with newer ones**: they hold `<<UNSUPPORTED>>` for every xfconf
  array and only the last stderr line in `!error` lines (the golden trial of [phase-0-checks.md](phase-0-checks.md)).
  Capture both sides of a phase 2 comparison with the same `qa_golden.py`.

## 5. File owners (Task 3, file-owners.md)

- **Bibata-Modern-Classic is owned by `mint-cursor-themes`** on both ISOs (hook 0100-c unpacks the fetched Bibata
  over it), so `caramos-branding` must not ship files in that folder: dpkg would stop on the file conflict. The
  fetched cursor goes under another name, or Mint's is kept.
- **16 Tela-circle overlay logos are absent from both ISOs**: the overlay is copied before the hooks run, and hook
  0100-c installs Tela afterwards, so machines show Tela's own icons for these names. Phase 2 decides whether
  `caramos-branding` ships them (which would change what users see) or drops them.
- **Two overlay logos are owned by caramos-ota** (listed in file-owners.md): they stay in caramos-ota (design 4.1.4)
  or move with a `Replaces`/`Breaks` pair.
- **The Cinnamenu 3.2 folder on old machines.** Migration 20260803120000 patches `Cinnamenu@json/3.2/applet.js`,
  absent on the 1.5.4 ISOs (they have 4.0 and 5.8) but present on machines installed from older ISOs. The adoption
  tables of design 4.5 need it.
- **The `:amd64` qualifier in owner names.** `file_owners.py` takes owners from the names of `info/*.list`, which
  carry `:amd64` for a `Multi-Arch: same` package (`libfoo:amd64.list`). Strip it before comparing with package
  names.

## 6. The Launchpad-like build (.github/scripts/launchpad-like-build.sh)

Source: Task 6 report.

- **A caramos-ota test fails when gpg is installed in the build environment without gpg-agent** (`gpg
  --quick-gen-key` cannot run). That is why lintian has its own image. If phase 2 adds a build dependency that pulls
  in gpg, the caramos-ota build breaks the same way; the test should skip without gpg-agent instead.
- **CI images are rebuilt on every run, local ones are cached.** `docker build` reuses a local `caramos-lp-noble`
  that may be days old, so a local build can pass with packages that CI no longer gets. Rebuild with `docker build
  --no-cache` (or remove the images) before trusting a local result that CI contradicts.

## 7. Cinnamon patch check (tools/qa/cinnamon_patch_check.py)

Source: Task 9 report and review.

- **`Packages.gz` comes over plain http and `InRelease` is not checked.** The text is only parsed and each .deb is
  checked against the SHA256 in it, but a tampered `Packages.gz` could name another file. Checking `InRelease`
  needs Mint's archive key in the repository, which is a decision for the owner.
- **tray-hover can drift from `restore()`** when a tray has both Cinnamon's native full-height line and the anchors
  the hover patch looks for. The check then applies the hover patch (it falls back to the native line only when the
  patch does not apply), while `restore_taskbar()` skips the patch as soon as the native line is there and the
  CaramOS marker is not. Both agree on 6.6.9; a future Cinnamon with both could make the check test a change that
  machines no longer make.

Since the final fixes, a test checks that `CHANGES` names the migrations `restore()` runs, in its order, and each
download is tried twice. In phase 2 the patches move into `caramos-settings-cinnamon` as patch files (design 4.4) and
the check switches to them.

## 8. Release steps (docs/release-process.md)

Source: Task 11 report and review.

- **1.6.x, step 6:** the Launchpad-like build by hand runs on `git archive HEAD`, before step 7's `RELEASE_HISTORY`
  edit is committed, so it builds a tree without that edit. Commit step 7 first, or build after it.
- **1.7.x, step 10** bundles the ordered uploads and the wait for Launchpad into one step. The step count in the doc
  depends on the GĐ4a script that does this; until then it is several manual actions.
- **Automating `RELEASE_HISTORY` is phase 2's** (owner decision 2026-12-21; design section 6, phase 2 item 5): the
  entry is generated from the changelog, so 1.7.x step 4 goes and the 1.7.x list drops to 14 steps against 1.6.x's 15
  (M1 item 2, REL-01 of [phase-1.md](../qa-runs/phase-1.md)).
- The other design gaps of Task 11 (no caramos-ota test-PPA upload, ISO last vs TC-REL-04, no VM check after the
  main PPA upload) still wait for the owner's decision.

## 9. Version order against a real caramos-ota 1.6.x (TC-PKG-04)

Source: Task 12 (phase 1 sign-off) and its review. TC-PKG-04 asks that the current caramos-ota 1.6.x sorts below
1.7.0. Today [test_versions.py](../../../packages/caramos-desktop/tests/test_versions.py) checks that pair only
against the fixed value `1.6.0-0caramos1`; `test_above_caramos_ota_1_6`, which reads the newest 1.6.x entry of
caramos-ota's real changelog, is skipped because caramos-ota has no 1.6.x yet (`main` and this branch are at
`1.5.4.12-0caramos1` on 2026-12-20). So PKG-04 is signed "đạt một phần" in
[qa-runs/phase-1.md](../qa-runs/phase-1.md).

**Who:** whoever opens the first PR that merges `main` into `caramos-1.7-packages` after caramos-ota 1.6.0 is on
`main`. In that PR's `desktop-scripts` log, `test_above_caramos_ota_1_6` must read `ok`, not `skipped`; record the
run in `qa-runs/` and change PKG-04 to "đạt". This must be done before phase 2 is signed: phase 2 requires every P0
of PKG.


## 10. The daily Cinnamon check must stop checking out this branch (CIN-01)

Source: the move of CIN-01 to a daily run (owner decision 2026-12-21) and its review. `cinnamon-patch-check` runs
once a day from `.github/workflows/cinnamon-patches.yml` on `main`, which checks out `caramos-1.7-packages`
(`ref:`), because the check's code lives only here until 1.7.0. Once `main` has been merged into this branch the
file is the same on both sides, so the 1.7.0 merge diff will never show the `ref:` line. Left in place, the daily
run keeps testing this branch: green while `main`'s patches drift if the branch is kept, red every day if it is
deleted.

**Who:** whoever opens the first PR that merges `main` into `caramos-1.7-packages` after `cinnamon-patches.yml` is
on `main` (the same PR as item 9 if it comes first). In that PR, delete the `ref: caramos-1.7-packages` line (and
its `with:` and comment) from the branch's own copy of `cinnamon-patches.yml`. Only `main`'s copy is scheduled, so
this changes nothing until 1.7.0; the 1.7.0 merge into `main` then carries the removal by itself. After 1.7.0, check
that the next daily run's checkout step shows `main`.
