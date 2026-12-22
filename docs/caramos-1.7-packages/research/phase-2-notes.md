# Open items for phase 2, carried from phases 0 and 1

Written on 2026-12-20, after the final review of phases 0 and 1 (`caramos-1.7-packages`, 6a1b595..b35ef67) and the
fixes that followed it. Each item says where it comes from and why phase 2 has to look at it. None of them blocks
phase 1; each one can make phase 2 pass a check it should fail, or fail one it should pass.

Section 12 was added on 2026-12-21, after review round 5 and the owner's answers to it.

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

**22/12 (2b, Task 6):** `/etc/skel/.local/share/locale` is in takeover-paths.txt and in file-owners.md now, with five
more paths that `tools/build/adoption/iso_seed.py unlisted` found on the 1.5.4 ISOs: two backups that migration
20260803120000 leaves next to the Cinnamon files it patches, `goa.monitor.distrib`, and the two icons in Cinnamenu's
`5.8` folder that hook 0170-b replaces by the logo. The other two paths of the table are on neither image, so they come
with the replay of 2b's Task 7.

**22/12 (2b, Task 7):** both are listed now. The replay of the 1.5.4 images reports the greeter's `gtk.css`, and that of a
1.0.1 machine `mintinstall.desktop`, which migration 20260805111120 takes away again. It also found four files that
`dpkg-divert` makes: `whiskermenu.desktop.distrib`, `docklike.desktop.distrib`, `systray.desktop.distrib` and
`mint-remove-application.distrib`. So 502 paths; none of the six is on the 1.5.4 images.

**23/12 (merge of 1.6.0):** 515 paths. The thirteen new ones are the files of the "CaramOS (English)" live session and its
installer (overlay; they stay in the ISO's overlay, 2e Task 8) and Cinnamenu's `5.8/categoriesview.js`, which migration
20261216100100 patches. That one left `tools/build/adoption/ignored-paths.txt`.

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
  **Done 21/12 (2a, 118deab4, PR #285):** strace runs with `-y`, and `written_paths` follows each process's working
  directory.
- **`rmdir`, `truncate` and `fchownat` are not traced**, so a script that removes a host folder, empties a host file
  or changes its owner passes. Add them to `TRACED`.
  **Done 21/12 (2a, 118deab4, PR #285):** all three, and the calls like them, are in `TRACED`.
- **pid reuse.** `hook_processes` follows pids through `clone`/`fork`; a pid the kernel reuses during one dpkg call
  could carry the "host hook" mark to an unrelated process. Unlikely in a short call, but possible.
- **A host `path-exclude` still applies.** dpkg reads the host's `/etc/dpkg/dpkg.cfg.d/` whatever `--root` says. On
  a minimized image (Ubuntu's `excludes` file drops `/usr/share/doc`, man pages, locales) the fake root would miss
  those files. If phase 2 runs the harness on such an image and checks unpacked files, add `--path-include=*` to
  `FakeRoot.argv`: options on the command line come after the configuration files.
  **Done 21/12 (2a, 118deab4, PR #285):** `--path-include=*` is in `FakeRoot.argv`.
- **Host hooks still run** during fake-root dpkg calls (needrestart's status-logger on GitHub's runners). Their
  writes are only set apart from the packages' writes, not prevented.

## 3. The `$DPKG_ROOT` lint (packages/caramos-desktop/tests/dpkg_root_lint.py)

Source: Task 8 report and review. False negatives to fix before phase 2 writes the first real maintainer scripts:

- a single-quoted `'$DPKG_ROOT/...'` passes, although the shell does not expand it there;
- a dpkg tool name inside a string (`echo "run dpkg-divert later"; cp x /etc/y`) suppresses the check for the rest of
  that command;
- `/lib64`, `/run` and `/tmp` are not among the checked prefixes.

**Done 21/12 (2a, 118deab4, PR #285):** all three, with tests in `test_dpkg_root_lint.py`.

## 4. qa-golden (tools/qa/qa_golden.py)

Source: Task 1, Task 1b and Task 2 reports.

- **Item types of xfconf arrays are lost.** An array is recorded as a JSON list of its items as text, so `["1"]`
  as an int and as a string read the same. A type change in a panel array would not show.
  **Done 22/12 (2b tool fixes):** every xfconf value is recorded with its type (`[int 1, string "3"]`, `uint 32`), read
  from xfconfd through `busctl`.
- **A command's own GLib warnings keep their pid and time.** The `!error` lines drop the pid and time only from the
  private D-Bus session's lines (`dbus-daemon`, `xfconfd`). A failing command that prints `(process:1234): GLib-...`
  itself gives a different line in every capture.
  **Done 22/12 (2b tool fixes):** the pid and time that GLib puts in front of a line are removed for every program; the
  message stays as it is.
- **Captures made before Task 1b cannot be compared with newer ones**: they hold `<<UNSUPPORTED>>` for every xfconf
  array and only the last stderr line in `!error` lines (the golden trial of [phase-0-checks.md](phase-0-checks.md)).
  Capture both sides of a phase 2 comparison with the same `qa_golden.py`.
  **Done 22/12 (2b tool fixes):** a capture holds its format in `meta.json` (now 2; without a number, 1), and `diff`
  compares only captures of its own format.
- **Found by the review of the 2b tool fixes (22/12), and closed there:** the same `!error` on both sides read as "no
  difference" (now a `not-captured` difference with a rule of its own); folders' modes and owners, and empty folders,
  were not captured; 341 of the 489 takeover paths lay outside the captured trees (the trees cover them all now, and a
  test keeps it so); an unreadable user stamp read as `absent`; the GRUB menu held each machine's own UUIDs.

## 5. File owners (Task 3, file-owners.md)

- **Bibata-Modern-Classic is owned by `mint-cursor-themes`** on both ISOs (hook 0100-c unpacks the fetched Bibata
  over it), so `caramos-branding` must not ship files in that folder: dpkg would stop on the file conflict. The
  fetched cursor goes under another name, or Mint's is kept.
- **16 Tela-circle overlay logos are absent from both ISOs**: the overlay is copied before the hooks run, and hook
  0100-c installs Tela afterwards, so machines show Tela's own icons for these names. Decided (owner, 21/12): dropped.
  `caramos-branding` does not ship them, so users see no change; phase 2 removes them from the overlay with the rest
  of it.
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

- **`Packages.gz` comes over plain http and its `Release` is not checked.** The text is only parsed and each .deb is
  checked against the SHA256 in it, but a tampered `Packages.gz` could name another file. Decided (owner, 21/12):
  Mint's archive public key goes into the repository, and the check verifies Mint's signed `Release` (detached
  `Release.gpg`; Mint publishes no `InRelease`) with it, then each `Packages.gz` against the hashes in `Release`.
  Phase 2 task: compare the key's fingerprint with the one Mint publishes before
  committing it. A bad signature must never read as "every change applies"; whether it fails the run or opens the
  issue is phase 2's choice. TC-CIN-01 says so.
  **Done 21/12 (2a, PR #296):** the signed `Release` is checked with the committed key; a bad signature exits 2, which
  fails the run and opens no issue.
- **tray-hover can drift from `restore()`** when a tray has both Cinnamon's native full-height line and the anchors
  the hover patch looks for. The check then applies the hover patch (it falls back to the native line only when the
  patch does not apply), while `restore_taskbar()` skips the patch as soon as the native line is there and the
  CaramOS marker is not. Both agree on 6.6.9; a future Cinnamon with both could make the check test a change that
  machines no longer make.
  **Settled 22/12/2026** (design 4.4, `plan-phase-2d.md`, Tasks 1 and 2): there is no hover patch. The anchors are not
  Cinnamon's text, hook 0170 wrote them, and on Mint's file the change is empty. The check drops it with the switch to
  the patch files.

Since the final fixes, a test checks that `CHANGES` names the migrations `restore()` runs, in its order, and each
download is tried twice. In phase 2 the patches move into `caramos-settings-cinnamon` as patch files (design 4.4) and
the check switches to them.

## 8. Release steps (docs/release-process.md)

Source: Task 11 report and review.

- **1.6.x, step 6:** the Launchpad-like build by hand runs on `git archive HEAD`, before step 7's `RELEASE_HISTORY`
  edit is committed, so it builds a tree without that edit. Commit step 7 first, or build after it.
- **1.7.x, step 10** bundles the ordered uploads and the wait for Launchpad into one step. Settled in review round 5:
  "Cách đếm bước" now says a wait between the commands of one step belongs to that step, on both lists, so the count
  does not depend on the GĐ4a script; that script only turns the step into one command.
- **Automating `RELEASE_HISTORY` is phase 2's** (owner decision 2026-12-21; design section 6, phase 2 item 5): the
  entry is generated from the changelog, so 1.7.x step 4 goes and the 1.7.x list drops to 14 steps against 1.6.x's 15
  (M1 item 2, REL-01 of [phase-1.md](../qa-runs/phase-1.md)).
  **Done 21/12 (2a, PR #301):** `RELEASE_HISTORY` is generated from the release notes in the changelog; the step is
  gone.
- No caramos-ota test-PPA upload: done 21/12 (this PR), `make -C packages/caramos-ota upload-test N=<n>` uploads
  only to `ppa:vietnamlinuxfamily/caram-os-test`. The owner still has to create that PPA; until then the command
  refuses before signing.
- The other design gaps of Task 11, settled on 21/12: no VM check after the main PPA upload (owner decision, design
  section 8), and design 4.9 now tags before the main PPA upload, as release-process.md and TC-REL-04 do (review
  round 5).

## 9. Version order against a real caramos-ota 1.6.x (TC-PKG-04)

Source: Task 12 (phase 1 sign-off) and its review. TC-PKG-04 asks that the current caramos-ota 1.6.x sorts below
1.7.0. Today [test_versions.py](../../../packages/caramos-desktop/tests/test_versions.py) checks that pair only
against the fixed value `1.6.0-0caramos1`; `test_above_caramos_ota_1_6`, which reads the newest 1.6.x entry of
caramos-ota's real changelog, is skipped because caramos-ota has no 1.6.x yet (`main` and this branch are at
`1.5.4.12-0caramos1` on 2026-12-20). So PKG-04 is signed "đạt một phần" in
[qa-runs/phase-1.md](../qa-runs/phase-1.md).

**Who:** whoever opens the first PR that merges `main` into `caramos-1.7-packages` after caramos-ota 1.6.0 is on
`main`: under the merge schedule of 21/12 (section 12), the person running phase 2, in the merge that follows the
1.6.0 release. In that PR's `desktop-scripts` log, `test_above_caramos_ota_1_6` must read `ok`, not `skipped`; record the
run in `qa-runs/` and change PKG-04 to "đạt". This must be done before phase 2 is signed: phase 2 requires every P0
of PKG.

**Done 23/12 (merge of 1.6.0, `main` `aa7465f0`):** caramos-ota's changelog has `1.6.0-0caramos1` now, and
`test_above_caramos_ota_1_6` ran and read `ok` in the full suite on the development computer. The run is in
[qa-runs/phase-2.md](../qa-runs/phase-2.md). Open: the link to the `desktop-scripts` log of the merge PR, which exists
only once that PR is open.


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

**Done 21/12 (this PR):** the first merge of `main` into this branch (main `621ac04`) removed `ref:
caramos-1.7-packages`, its comment and the empty `with:` from the branch's copy of `cinnamon-patches.yml`. `main`'s
copy still checks out this branch until 1.7.0; after 1.7.0, check that the next daily run's checkout step shows `main`.

**The same for `rebuild-alerts.yml` (23/12, merge of 1.6.0):** `main` has its own copy of this workflow now, with `ref:
caramos-1.7-packages`, because the report's code lives only here. Git met two new files with one name; the merge kept the
branch's copy, which has no `ref:`. Only `main`'s copy is scheduled until 1.7.0, and the 1.7.0 merge carries the removal.
After 1.7.0, look at the checkout step of its next daily run too.

## 11. Small items left from phases 0–1 (deferred minors)

Source: the minor findings of the task reviews of phases 0 and 1 that were left for later (gathered 2026-12-21). None
changes a phase 0 or 1 result. Items fixed since, or already in the sections above, are not repeated. Each line ends
with the task or review it comes from.

**qa-golden (tools/qa/qa_golden.py)**
- A corrupt or truncated PNG stops `diff` with a traceback: only `ImportError` (no PIL) is caught around
  `image_diff_ratio` (Task 1).
  **Done 22/12 (2b tool fixes):** a picture PIL cannot decode is a `shots` difference that says which side is broken
  and why.
- A capture that crashes leaves `out/<name>` behind, and the next `capture` with that name refuses ("already holds a
  capture") until the folder is removed by hand (Task 1).
  **Done 22/12 (2b tool fixes):** a capture is written to `out/.<name>.partial` and renamed when whole; a failed one
  removes it, a killed one leaves it for the next to remove.
- `os.walk` runs without `onerror`, so a folder it cannot read is left out of the capture without a trace (Task 1).
  **Done 22/12 (2b tool fixes):** it has a line `!error <reason>`; the folders of the wildcard paths too, which
  `Path.glob` skipped silently.
- A failed `xfconf-query -c <channel> -lv` is recorded under the key `/<channel>!error …` with an empty value, not as
  an `!error` value (Task 1).
  **Done 22/12 (2b tool fixes):** the value `!error ...` under the key `/<channel>`.
- A scalar property whose value is literally `<<UNSUPPORTED>>` is read as an array and recorded as `!error` (Task 1b).
  **Done 22/12 (2b tool fixes):** recorded as the string it is; the type tells an array from a string.
- `!error` text: when only benign bus lines are left, the fallback keeps the requester's pid; the GLib time pattern is
  not anchored (Task 1b).
  **Done 22/12 (2b tool fixes):** both.
- Not covered by tests: the `runuser … dbus-run-session` argv for a named user, the `systemctl` output normalisation,
  the `shadow-`/`gshadow-` backups, and that the order of the input does not matter (Task 1).
  **Done 22/12 (2b tool fixes):** a test for each.

**File owners (tools/qa/file_owners.py, file-owners.md, takeover-paths.txt)**
- osirrox and unsquashfs stderr is discarded, so a failed extraction does not say why (Task 3).
  **Done 22/12 (2b tool fixes):** the error shows the last lines of the tool's stderr.
- A `#` inside a path of the paths file starts a comment (Task 3).
  **Done 22/12 (2b tool fixes):** only at the start of a line or after a blank.
- Not covered by tests: `_remove` on read-only entries, a remove-on-upgrade diversion, a truncated diversion record
  (Task 3).
  **Done 22/12 (2b tool fixes):** a test for each (the flag `remove-on-upgrade` is a conffile's, not a diversion's).
  They showed two bugs, fixed: `_remove` crashed on a folder with no permissions, and a truncated diversions file lost
  its last record silently; it is refused now, as dpkg does.
- [takeover-paths.txt](takeover-paths.txt): some rows marked `# overlay (Xfce)` name only the overlay, not the
  migrations that also write those files (Task 3).
  **Done 22/12 (2b tool fixes):** every row was compared with the migrations' code. 40 rows lacked a migration that
  writes the file (9 Xfce rows, 22 of the installer's slideshow, 9 others such as the gschema override and
  `caramos-theme-apply`). One path was missing, `org.gnome.Evolution-alarm-notify.desktop` in
  `/etc/xdg/caramos-xfce/autostart` (migration 20261119100200): the only unowned file of the two 1.5.4 ISOs that lies
  below a folder whose files are listed one by one.
- [file-owners.md](file-owners.md), row "Absent from the image": its explanation (the other edition, later
  migrations, paths design 4.1 adds) does not cover rows such as `/etc/xdg/autostart-disabled/` and
  `/etc/xdg/autostart/ibus*.desktop` (Task 3).
  **Done 22/12 (2b tool fixes):** the explanation covers every row of that class.

**Fake-root harness (packages/caramos-desktop/tests/harness.py)**
- When fakeroot is missing, the traced tests are skipped instead of failing; `FakeRootInstallTests` still fails, so
  CI still goes red (final review re-check).
  **Done 21/12 (2a, 118deab4, PR #285):** they fail in CI (`FakerootAvailabilityTests`).
- When dpkg fails before any write, the "trace is not working" assertion hides dpkg's own stderr (final review
  re-check).
  **Done 21/12 (2a, 118deab4, PR #285):** the message ends with dpkg's stdout and stderr.

**Launchpad-like build and CI (.github/, AGENTS.md)**
- The `desktop-launchpad` step of `pr-checks.yml` is one `&&` chain, so its log does not show which command failed
  (Task 6).
  **Done 21/12 (2a, 35b5d5ff, PR #287):** one command per line.
- A build cut short can leave root-owned files from the container behind (Task 6).
  **Done 22/12 (2b tool fixes):** the caller makes the output folders, so the script's own cleanup can empty them
  (reproduced and checked with docker).
- AGENTS.md's CI section does not name this branch's jobs (`desktop-launchpad`, `desktop-scripts`, `qa-tools`) or
  that `pr-checks.yml` also runs for pull requests into `caramos-1.7-packages` (Task 6).
  **Open (22/12):** AGENTS.md holds the instructions agents work by, so its text is changed only with the owner's word;
  the 2b tool-fix report proposes the lines.

**Release tools (prepare-release, make upload-test, released-on-ppa.py)**
- `prepare-release`: an unexpected changelog header names the package, not the file; no test for a wrong
  `caramos-desktop` header or a missing `caramos-desktop` changelog; no byte-for-byte test of the caramos-ota entry
  (Task 7).
  **Done 22/12 (2b tool fixes):** the message names the file, and the three tests exist.
- `make upload-test`: the help does not say that uncommitted changes are left out (it builds `git archive HEAD`); the
  guard checks `~test`, not `~test<N>`; no `GPG_TTY`, so signing relies on `gpg-unlock` first; a `[ppa]` stanza in
  `~/.dput.cf` could redirect the upload, as for caramos-ota (Task 10).
  **Done 22/12 (2b tool fixes):** the help says so (both packages); the guard wants exactly `~test<N>-0caramos1`;
  GPG_TTY is set; `dput -c /etc/dput.cf` in both `upload-test` targets, so the person's own file is not read.
- `released-on-ppa.py` does not catch `http.client.HTTPException` (`IncompleteRead`): it still fails closed, with a
  traceback and exit 1 (Task 10b review).
  **Done 22/12 (2b tool fixes):** exit 2, like any other failed query.

**Cinnamon patch check (tools/qa/cinnamon_patch_check.py, cinnamon-patches.yml on main)**
- `EOFError`, `zlib.error` and `http.client.HTTPException` (`IncompleteRead`) from a broken download exit 1, like a
  change that does not apply, instead of 2; the daily run then opens the "does not apply" issue with a traceback
  instead of failing. `_fetch` retries only `OSError` (Task 9, final review re-check, CIN daily review).
  **Done 21/12 (2a, 64dbae15, PR #296):** `BROKEN_DOWNLOAD` in `mint_archive.py` is retried once, then exits 2.
- A symlinked parent folder inside an extracted .deb is not refused; only the file itself is checked (Task 9).
  **Done 22/12 (2b tool fixes):** any symlink on the way is refused.
- Tests: `test_latest_across_components` cannot catch a string compare instead of a dpkg version compare; no test
  that a change that applies prints no line (Task 9).
  **Done 22/12 (2b tool fixes):** 6.6.10 against 6.6.4, and whole runs of `main()` on packages built in the test.
- [release-process.md](../../release-process.md), 1.7.x step 4: a `success` run can still have opened a new issue
  (the next line, "issue đang mở", covers it), and "của hôm nay" does not say the run must come after the commit
  being uploaded (CIN daily review).
  **Done 22/12 (2b tool fixes):** the step says both.
- `cinnamon-patches.yml`: small shell and checkout nits (a `| head` that can end its writer with SIGPIPE,
  `persist-credentials` left at its default) (CIN daily review).
  **Open (22/12):** the daily run uses `main`'s copy, so the change is a PR into `main`, not into this branch.

## 12. Review round 5 (21/12): what phase 2 has to do

Source: `reviews/2026-12-21-duyet-vong-5.md` and the owner's answers of 21/12 (design section 8).

**Other packages' conffiles and `/etc/default/grub` (B5, owner decision).** Design 4.1.1 has the table. For phase 2:
- `caramos-branding` ships a lightdm-gtk-greeter drop-in, `99_zz-caramos.conf`, which sorts after `99_linuxmint.conf`
  (`99_caramos.conf` would sort before it).
- `caramos-branding` also ships `/etc/default/grub.d/60_caramos.cfg`, which sorts after `50_linuxmint.cfg`.
- `caramos-settings-common` ships a `zram-generator.conf.d/` drop-in with migration v1_0_3's values and recommends
  systemd-zram-generator (a `Depends` would bring it back to a person who removed it to have no zram). The postinst of
  each puts the original back when the file's checksum is a known CaramOS version (adoption tables of design 4.5); a
  user's edit stays and is logged.
- `/etc/skel/.bashrc` and `.profile`: hook 0100's `sed` of `mint` changes nothing on noble's bash 5.2.21-2ubuntu4
  (checked 21/12 on a noble system: no word `mint`, md5 equal to dpkg's record), so no drop-in. ID-05 confirms on the
  1.x VMs; a mismatch there means a drop-in after all.
- **Open point:** where the pristine `/etc/default/grub` comes from. grub-pc's postinst builds it from
  `/usr/share/grub/default/grub` through ucf; whether that template, or a reference copy per Mint release, gives
  exactly the md5 ucf recorded in `/var/lib/ucf/hashfile` on 1.x machines is not checked. Check it on the 1.5.4 ISOs
  before writing the postinst; until then the rule is only "md5 equals ucf's record" (ID-05).
- Re-run Task 3's table (`tools/qa/file_owners.py`) after the change, and extend ID-05, MS-18 and BOOT-05.
- Proposal for the phase 2 plan: ID-05 and BOOT-05 test the ucf path of `/etc/default/grub` only on VMs, in phase 4b.
  Add an MS harness case in phase 2 with a fake `/var/lib/ucf/hashfile`: a known CaramOS `/etc/default/grub` gets
  Mint's content back and its md5 then equals the hashfile's; an unknown one stays, with a log line.

**Merging `main` (B9, owner decision).** After every release on `main` and before every phase sign-off, by whoever
runs the phase; first done on 21/12 (PR #276, main `621ac04`), which also added `tools/qa/tests/test_inventory_migrations.py`.
Each merge also adds the new migrations to `takeover-paths.txt`, which no check covers yet. Phase 2's sign-off waits
for 1.6.0 (section 9).

**Newer-version alerts for the rebuilt packages (B10, owner decision: no APT pin).** Have one: fcitx5
(`fcitx5-ubuntu.yml`, against Ubuntu noble). Watch their own upstream only: Veyon (`veyon-upstream.yml`), captdriver
(`captdriver-upstream.yml`). None: opensc (`0.25.0~rc1-1ubuntu0.2` + CaramOS patches) and xfdesktop4
(`4.18.1-1build3+caramos1`), both rebuilt on an Ubuntu version, so an Ubuntu update replaces them without a word.
Not checked: whether noble or Mint carries fastfetch, Veyon, captdriver or xfce4-docklike-plugin at a version above
the PPA's. Phase 2 adds the missing alerts, like `fcitx5-ubuntu.yml`. The criterion depends on the source (review round
5): Ubuntu's archive and the PPA are both at priority 500, so for an Ubuntu package the alert is "a newer version";
Mint's `official-package-repositories.pref` pins `o=linuxmint,c=upstream` at 700, so for that component the alert is
"Mint's repository has the package at all", whatever its version (distro-research.md 1.1.1, 2.5).
**Done 21/12 (2a, PR #302; the schedule on `main`, PR #303):** `tools/qa/rebuild_alerts.py`; which packages have a
row is in [rebuild-alerts.md](rebuild-alerts.md).

**caramos-ota test builds (B1, owner decision).** Done before phase 2 (PRs #275, #277; section 8). The owner
created `ppa:vietnamlinuxfamily/caram-os-test` on 21/12, and TC-PKG-13 names the two CI tests that guard it.

**Numbers of builds from the branch (B2, review round 5).** Design 4.8 and qa.md 2.7: every build from the branch
(ISO, CI, VM) stamps `<base>~test<N>-0caramos1` on caramos-ota and `caramos-desktop` in a copy, never committed;
the ISO uses the same N as its upload; CI and piuparts install from a local repository with the caramos-ota just
built. Phase 2 task, before the floor `caramos-ota (>= 1.7.0~)` goes in: `scripts/ota_bootstrap.sh` and the CI jobs
(`desktop-scripts`, piuparts of TC-MS-17, the ISO build) stamp the number. A build with no
upload (a pull request's CI run, a local ISO) uses N=0, `~test0` (settled, review round 5, controller): `upload-test`
refuses N=0, so such a number can never be uploaded, and it sorts below every uploaded test build.
**Done 21/12 (2a, PR #287):** `tools/build/stamp_test_build.py`, used by every build from the branch.

**caramos-branding and the identity writer (B4, review round 5).** Design 4.1.1: the writer has two modes (no
diversions: write through the symlink as today, never replace it; diversions: `/etc/caramos/identity/*` by temporary
file + rename), and `caramos-branding`'s postinst runs it, so the package gets `Depends: caramos-ota (>= 1.7.0~)`
with H_seed (TC-PKG-06). TC-OTA-11 now also expects `os-release`, `lsb-release` and `issue` at 1.7.0 and
`/etc/os-release` still a symlink.

**Rollout answers (B3, review round 5; phase 4a).** Design 4.1.3: a network error, an HTTP status other than 200, or
a body that cannot be read or has the wrong form is "no usable answer" (the wait rule); only an error in the
machine-side part of the gate lets caramos-ota's self-update through. TC-ROL-11 and TC-ROL-16.

**Rollout rows (B7, owner decision; phase 4a).** Design 4.10: a release without a row is at 100%; the upload
command creates the 5% row of a handover release before it uploads and stops if it cannot (TC-ROL-17, TC-ROL-18).
**Open point:** how the upload command signs in to `/quan-tri` to create the row (today `/quan-tri` is a page for a
person with a credentials file), and where that credential lives on the release machine. Decide it with the landing
side of phase 4a (design 4.10); it must never be committed.
The command knows the handover release by the constant `HANDOVER_RELEASE` in the handover migration, and the
handover step always checks that release's row, also inside a later hotfix that has no row (design 4.1.3, 4.5;
TC-HO-30; review round 5).

**"Superseded by package" in caramos-ota 1.7.0** (phase 2 plan review, round 1). Design 4.5
says migrations written until the handover is at 100% are marked "superseded by package" and never run on
package-built machines, "from 1.7.0 on"; section 6 lists the marking under phase 4b. 1.7.0 ships package-built
machines (new ISO, conversions), so a caramos-ota hotfix between 1.7.0 and 1.7.0.n that carries a 1.x migration would
run it there unless the runner of caramos-ota 1.7.0 already honours the marking.
**Settled 22/12/2026** (4a plan, Task 10): it does. On a machine that runs on packages (`seed.runs_on_packages`), the
runner records a migration whose manifest names a package in `superseded_by_package` and does not run it
(`packages/caramos-ota/MIGRATIONS.md`). Migrations merged from `main` before 1.7.0 do not have the field, so a test
system of phase 2 still runs those that came after its seed; 2e's OTA-05 run reads its diff with that in mind.
The runner is not the only reader of the seeded records (final review of 2a, I1): caramos-ota's Cinnamon trigger,
`cinnamon_patches`, counted every `superseded-by-package` record as applied and made its seven changes to Mint's files
again. **Settled 22/12/2026** (design 4.4; 4a plan, Task 11, PR #311): it does not look at the `source` of a record. It
makes none of the seven when `caramos-settings-cinnamon` diverts any of their files (`cinnamon_patches.TARGETS`), or when
the machine runs on packages (`seed.runs_on_packages`: a seeded ledger, or the handover's done marker). The first
diversion stops all seven, so 2d ships them in one pull request (`plan-phase-2d.md`, Task 3).
