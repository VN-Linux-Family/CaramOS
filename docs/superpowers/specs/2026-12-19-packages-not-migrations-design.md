# CaramOS as packages, not migrations: design

Date: 2026-12-19. Status: owner's answers of 19/12 applied (section 8); ready for the phase 0+1 plan. Review rounds 1 (technical claims against the code) and 2 (requirement coverage, consistency, real-world cases) are applied.

Research behind this document (kept next to it):
- `2026-12-19-packages-research/inventory.md`: every CaramOS customisation today, 217 rows, classified.
- `2026-12-19-packages-research/research.md`: how Mint, Ubuntu, Pop!_OS, Zorin and elementary do it, with evidence from package contents, source code and local dpkg tests.
- `2026-12-19-packages-research/mint27-migrations-audit.md`: every migration checked against Linux Mint 27 (Ubuntu 26.04 "resolute").

Words used here:
- **Timestamp migrations:** today's `caramos_ota_update/migrations/<timestamp>_*`. The code's own word "legacy" means the older `v1_0_*` ones only.
- **Handover:** the one OTA step that moves an existing 1.x machine onto the packages.
- **H_seed:** the caramos-ota release (phase 2) that can run on package-built systems: codename lock relaxed, seeding hook, pending outcome. Packages depend on `caramos-ota (>= H_seed)`.
- **H_handover:** the later caramos-ota release (phase 4) that carries the handover step.

## 1. Why

Today CaramOS changes a Mint system in three ways:
- **ISO-build-only steps:** 6 hooks (about 1,200 lines), a 320-file overlay (303 shared, 17 Xfce) and `config/packages.txt`.
- **104 caramos-ota migrations.** They run once per machine, and also inside the ISO rootfs at build time (`scripts/ota_bootstrap.sh`).
- **Rebuilt `+caramos` packages on the PPA.**

Consequences:
- **New and old machines drift apart.** A change made in a hook or the overlay never reaches installed machines unless a migration repeats it.
- **Mint updates can undo our changes.** 47 items patch or overwrite files that belong to other packages (Cinnamon JS, Nemo, mintreport, ubiquity, os-release...). Each Mint update can silently undo them. That is why one migration has to re-apply the taskbar patch after every Cinnamon update.
- **Migrations only accumulate.** Knowing what a machine looks like means replaying 104 steps in order.
- **Mint 27 breaks them.** Moving to Mint 27 breaks 1 migration and makes 17 need changes, almost all of them patch-style. The owner also wants CaramOS 2.0 on Mint 27, and a way to bring 1.x machines up to it.

The owner's request (19/12), verbatim:

> tối ưu hoá lại cách làm để dễ dàng phát hành hơn
> PHẢI: chạy bình thường trên máy cũ
> PHẢI: update bình thường không vấn đề gì
> PHẢI: chạy được trên máy mint 22 hoặc 27 để 1 cái ăn luôn chuyển họ sang
> PHẢI: build ISO 1 cách thành công
> PHÂN TÍCH THÊM: xem cần phải pass những cái gì nữa

In English: rework the way changes are made so releasing is easier. Then four musts:
- existing machines keep running normally;
- updates work normally, without problems;
- the same works on a Mint 22 or Mint 27 machine, so that one install converts it to CaramOS;
- the ISO builds successfully.

Also: analyse what else has to pass.

## 2. Goals, non-goals, anti-goals

**Goals**
- **G1. One form for CaramOS's changes: Debian packages.** The same packages build the ISO, update existing machines and convert a plain Mint 22.3 or 27 machine.
- **G2. Releasing becomes "bump the packages, upload, build the ISO".** No parallel hook and migration copies of the same change.
- **G3. A path to CaramOS 2.0 on Mint 27** that reuses the same packages, built for resolute.

**Non-goals**
- Replacing Mint as the base, or building ISOs from Ubuntu without Mint.
- Changing the App Center's own release channel (GitHub Release + signed `latest.json`).
- Redesigning the look. The Looks / 1.6.0 work keeps its own plan (see the open questions).

**Anti-goals** (the work fails if any of these happen, even if everything "works")
- A user's own choice is overwritten: a setting they changed, their panel, their Looks pick.
- dpkg asks a question on an unattended machine, or an update stops half-done.
- Any machine in the field, back to 1.0.x, can no longer reach the latest version by OTA.
- A Mint or Ubuntu update silently undoes CaramOS.
- CaramOS breaks a Mint tool: mintupgrade, mintsources, Driver Manager.
- Removing a CaramOS package leaves a broken system (dangling diversions, missing files).
- caramos-ota stops working on any machine. It is the only way to send a fix afterwards.

## 3. Approaches considered

1. **CaramOS 2.0 only:** build packages for Mint 27, leave 1.x on migrations. Safest for today's machines, but 1.x keeps the old way until 2029, and there are two systems to maintain.
2. **Move 1.x over gradually, area by area.** One way sooner, but every move is a risky handover on real machines.
3. **Move everything in one 1.x release.** Highest risk.
4. **Chosen: the merge of 1 and 2, agreed with the owner on 19/12.**
   1. Build the packages once, from one source, for both series.
   2. Prove them on fresh installs and on plain-Mint conversions first.
   3. Hand existing 1.x machines over in one OTA step, tested on VMs from every old ISO and rolled out in phases.
   4. 2.0 on Mint 27 then comes from the same packages built for resolute.

## 4. Design

### 4.1 Packages

One source package `caramos-desktop` (Architecture: all) in `packages/caramos-desktop/` builds:

| Binary | Contents |
|---|---|
| `caramos-desktop-cinnamon`, `caramos-desktop-xfce` | Meta packages, no payload. `Depends` only on what CaramOS cannot work without: `mint-meta-<edition>`, `caramos-settings-common`, the edition's settings package, `caramos-branding`, `caramos-ota (>= H_seed)`, fcitx5 + Lotus. The apps in today's `packages.txt` are `Recommends`, the way `mint-meta-*` treats Mint's apps, so a user or the App Center removing VLC never removes the meta or makes the settings autoremovable. Installing one is what turns a machine into CaramOS. The settings, branding and caramos-ota packages are marked manually installed (`apt-mark manual`), so they stay even if the meta is removed. A preinst refuses cleanly when `/etc/linuxmint/info` names an edition that is not the meta's own. This way the Cinnamon meta never pulls Cinnamon onto a MATE or Xfce machine. |
| `caramos-settings-common` | System files CaramOS owns: `/etc/*.d/` drop-ins (apt, sysctl, sudoers, lightdm, polkit, systemd), one `zz_caramos.gschema.override` with per-desktop sections, mimeapps defaults, `.desktop` shadows, Mint adjustments files (`/usr/share/linuxmint/adjustments/20-caramos.*`), the per-user step runner, the adoption tables. |
| `caramos-settings-cinnamon` | Cinnamon defaults: `/etc/xdg/xdg-cinnamon*` as symlinks into `/usr/share/caramos/cinnamon/`, `settings-override.json` for xlets, shadows in `/usr/share/cinnamon/applications/`. CaramOS-owned applets: Cinnamenu and the Task17 spices that hook 0170 downloads today, pinned to a tested commit and vendored. The remaining Cinnamon code patches (4.4). |
| `caramos-settings-xfce` | Xfce defaults under `/usr/share/caramos/xfce/`: xfconf channels, panel, Whisker, Thunar actions. They are reached through the existing `61caramos-xfce` Xsession.d snippet, which already puts CaramOS's Xfce directory first in `XDG_CONFIG_DIRS` (`customize.sh` asserts it today). Mint's own `/etc/xdg/xdg-xfce` stays later in the chain. |
| `caramos-branding` | Plymouth, GRUB distributor, wallpapers, logos, the greeter look. Vendored fonts and themes that hook 0100 downloads from GitHub today: Tela, Bibata, Be Vietnam Pro. Identity: see 4.1.1. |

**4.1.1 Identity files.** At every update, caramos-ota writes the CaramOS version into `os-release`, `lsb-release`, `/etc/linuxmint/info`, `/etc/issue` and `/etc/issue.net` (`version_metadata.py`). A static package therefore cannot own their content. Split of ownership:
- `caramos-branding` owns only the diversions of the distribution's files, plus symlinks to `/etc/caramos/identity/<name>`.
- caramos-ota owns the content. It writes it atomically to that path (temporary file + rename), never through a symlink.
- The content keeps `ID_LIKE`, `UBUNTU_CODENAME`, and Mint's `CODENAME`/`EDITION`, so mintupgrade and mintsources keep working.
- mintsystem 8.6.5 does not write `os-release` or `lsb-release` (checked), so it does not fight the diversion.
- Mint's own fields come from the diverted originals (`*.distrib`). A Mint point release (22.3 → 22.4) updates those, so caramos-ota reads Mint's `CODENAME`/`RELEASE` from them at every write, and a file trigger on them regenerates the identity files at once.
- `GRUB_DISTRIBUTOR` keeps today's value `CaramOS` (verified on UEFI + Secure Boot on 2026-10-05). Branding ships it as a `/etc/default/grub.d/` drop-in with the same value, so the EFI directory and boot entry do not change.

**4.1.2 caramos-ota on package-built systems.** Today caramos-ota refuses to run without `/etc/caramos-release` saying `NAME=CaramOS` and `CHANNEL=stable` (`release.py`). Without a ledger on a version above 1.0.12, it raises "migration ledger is missing on a post-legacy installation" (`ledger.py`). Only migrations create both today.

So when there is no ledger, the postinst of `caramos-settings-common` (not caramos-ota's, whose configure order relative to the meta is not fixed) calls a caramos-ota helper (present from H_seed) that:
- writes `/etc/caramos-release`;
- seeds `migrations.json` with every timestamp migration marked "superseded by package".

The gates M4 and M5 include "`caramos-ota --check` succeeds and the Update Center opens".

**Unchanged:**
- `caramos-ota` itself (Update Center, notifier, timers, system updates). It stays its own source package and keeps being the version carrier (`PRODUCT_VERSION` bumped every release). It never depends on `caramos-desktop`.
- The App Center (GitHub Release).
- The rebuilt third-party packages (`+caramosN`). They get an APT pin for the PPA, and CI raises an alert when Mint or Ubuntu publishes a newer version.

**4.1.3 Delivery after the handover.** OTA updates today are caramos-ota upgrades plus the packages in `OWN_APPS` (`own_apps.py`). The metas and settings packages are added to `OWN_APPS` in H_seed (phase 2), so a release of the packages reaches package-built and converted machines through the OTA path, with its rollout (A12), from the first package-built ISO on. Background system updates are not used for this: they can be off, and they run with `--no-remove`.

**4.1.4 Files that caramos-ota ships today** (`Xsession.d` 85 and 96, `zz_caramos-ota.gschema.override`, `/usr/share/caramos-ota/xfce`...) do not move out of caramos-ota during 1.x. Machines that stay pending (outside the bucket, PPA disabled, apt hold, overlayroot, disk full) still need them. caramos-ota keeps them and makes each one a no-op when `caramos-settings-common` is installed. They move, with `Breaks/Replaces`, only in 2.0.

### 4.2 Mechanism per kind of change

| Kind (inventory letter) | Mechanism |
|---|---|
| A: new file CaramOS owns | Ship it in a package. Defaults go under `/usr/share/caramos/...`. Where Mint or a tool needs a path in `/etc`, ship a symlink there: dpkg does not treat a symlink as a conffile (the same pattern mint-artwork uses for `/etc/xdg/xdg-xfce`). Real conffiles under `/etc` are kept for drop-ins a person may edit on purpose. |
| B: other packages' files | In order of preference: (1) a shadow in an earlier XDG directory, or a drop-in; (2) Mint adjustments `.overwrite` / `.menu`, for logos, sounds and `.desktop` tweaks (mintsystem re-applies them at boot and on its triggers; its triggers do not cover `/usr/share/icons`, so `caramos-settings-common` adds a trigger interest there and re-runs the adjustments when an icon theme updates); (3) our own applet instead of patching Mint's; (4) last resort for code: `dpkg-divert` plus a file trigger that re-applies the patch to the `.real` file, falls back to the untouched file if the patch no longer applies, and logs that to the journal. In-place edits outside dpkg's knowledge are not allowed any more. |
| C: system-wide defaults | The gschema override, named `zz_` so it sorts after `mint-artwork.gschema.override` and today's `zz_caramos-ota` (checked). Never `gsettings set` for a default. Today the dconf system database is also used (`/etc/dconf/db/local.d/00-03`, profile `system-db:local`), and its values beat any gschema override. So its keys move into the override, and the handover removes the CaramOS keyfiles: a known checksum is removed, a user-edited file stays and is logged. `dconf update` then runs through the existing `caramos-ota-dconf-update.service` at the next start, never inside a session (Cinnamon crashes then). |
| D/E: per-user, existing accounts | The per-user step runner (4.3). |
| F: install/remove packages | Meta package `Depends`. Removals: see 4.6. |
| G: services and timers | Units shipped in packages, enabled with `dh_installsystemd`. |
| H: one-time data fixes | A runner step, or a postinst gated by `dpkg --compare-versions "$2" lt X`. |
| I: build-time only | Stays in the ISO build (4.7). |
| J: obsolete | Dropped (28 rows, listed in the inventory). |

### 4.3 Per-user step runner

Today 42 migrations write per-user state: panel layout, applet values, shortcuts, xfconf, the Fcitx profile, launchers, mimeapps. A system default never reaches a user who already has a value. The runner handles that:

- **Steps** live in `/usr/share/caramos/user-steps/NNNN-name`. Each is idempotent and guarded: it changes a value only while that value still equals an old CaramOS default, so a user's own choice wins.
- **The "old CaramOS default" lists are generated, not hand-written.** A script collects every value a timestamp migration or an old ISO set for that key, from the same sources as the adoption tables (4.5).
- **It runs from today's login-actions hook** (`96caramos-login-actions` in `Xsession.d`), which runs before Cinnamon or the Xfce panel starts. `deferred.py` explains why: rebuilding a live panel breaks it. XDG autostart runs too late, so it is not used.
- **It never runs `dconf update` in a session.**
- **Progress** is recorded in `~/.local/state/caramos/user-steps`, owned by the user.
- **New accounts:** an account with no CaramOS state (new users, fresh installs) is stamped at the latest step on its first run, because it already gets the new defaults.
- **Accounts that already exist** are only stamped at the handover (4.5), at the step that matches what their timestamp migrations already did, with the stamp file chowned to the user. The handover runs as root and never drains the per-user queue (`QUEUE_DIR`): `deferred.py` requires those entries to run as the user before the desktop starts. The runner drains that queue first at the user's next login, then runs its steps.
- **Which accounts count as existing:** any account with CaramOS state, i.e. dconf/xfconf values or `login-actions.json` from `deferred.py`. Encrypted homes that are not mounted during the handover have `login-actions.json` outside the home folder, so they are not mistaken for new accounts.
- **Sessions:** the runner works in X11 sessions of Cinnamon (incl. cinnamon2d) and Xfce, where `Xsession.d` runs. On a machine with both desktops installed, each account runs the steps of the desktop it logs into. Wayland sessions are out of scope for 1.x (CaramOS does not ship one).
- **Conversion mode:** on a converted Mint machine, the runner's first run in each existing account applies the full CaramOS look once (after the backup in 4.6), then stamps the account at the latest step.
- **The new look on 1.x machines:** the runner never switches an existing CaramOS account to a new look, whether the ChromeOS-style 1.6.0 layout or any Looks pick. The owner decided on 15/12 that old machines are invited to the new look, not moved. The runner only fixes values, such as a broken panel item or a renamed launcher.
- **Lab enforcement:** CaramOS has no dconf locks today (checked: no `locks/` in the repo). A `caramos-lab-policy` package with locks is a possible later addition, not part of this work.

### 4.4 Cinnamon code patches

The 6 JS/Python patches to `cinnamon-common`, and the Nemo and mintreport edits, are the most fragile part, and the part Mint 27 breaks. The ubiquity patches are not in this group: they only matter on the live medium, so they stay image-time steps (4.7).

My call:
- Move what can move into CaramOS-owned applets or configuration.
- Keep the rest as divert + trigger in `caramos-settings-cinnamon`, with one patch file per Cinnamon series.
- A CI job applies every patch to the Cinnamon version in Mint's current repository, and fails loudly when a patch no longer applies. Today the patches skip silently.

Rebuilding Cinnamon as `+caramos` is not chosen. Every Mint point release would undo it unless pinned, and a pinned Cinnamon blocks Mint's own fixes.

### 4.5 Existing machines: handover from migrations to packages

**Before the handover.** Machines below H_handover keep today's path. caramos-ota updates itself, then runs the pending timestamp migrations in order, from any version back to 1.0.x.

**The handover step** is the last timestamp migration. It:
1. **Stops if already done.** It exits at once if `caramos-settings-common` is installed (not the meta, which a user may have removed). This makes it a no-op on ISOs built from packages, where `ota_bootstrap.sh` would otherwise run it inside the build.
2. **Checks the rollout bucket (A12)** and the free disk space (the OTA's existing `DISK` reason). Outside the current percentage, or short of space, it returns **pending** with that reason.
3. **Installs `caramos-desktop-<edition>`** through the OTA's own apt path, with `--no-install-recommends`, so apps the user removed on purpose are not brought back. The settings packages adopt the files that migrations wrote:
   - **Outside `/etc`:** dpkg overwrites unowned files. The content is identical, so the user sees no change.
   - **Under `/etc`, known file:** the preinst renames a file whose checksum is in that file's list of known CaramOS versions to `<file>.caramos-adopt`. The postinst deletes it once the new file is in place. `postrm abort-install/abort-upgrade` renames it back, so an interrupted unpack never leaves the file missing.
   - **Under `/etc`, unknown checksum:** the user edited the file. It stays, a log line records it, and the new file goes to `.dpkg-dist`.
   - **Where the checksum lists come from:** every timestamp migration and the 1.0, 1.3 and 1.5 ISOs.
4. **Removes the CaramOS dconf keyfiles** (4.2, C) and schedules `dconf update` for the next start.
5. **Stamps** the per-user state of every existing account (4.3).

**A new "pending" outcome.** Today the runner has only "applied" and "failed". A failure stops automatic retries: the next automatic try returns `FAILED_BEFORE` (`auto_update.py`), and only a manual Update Center run tries again. The runner also writes the target version as soon as the plan finishes.

The runner gains a third outcome, **pending**:
- the migration is not marked applied;
- the release version is not bumped;
- the automatic update does not count it as a failure or notify the user;
- the next check runs it again.

The handover returns pending, always with a reason code, for: outside the rollout percentage, rollout server unreachable (fails closed), package not yet Published on the PPA, PPA source missing or disabled, apt hold on a needed package, apt busy, overlayroot, disk short. A manual "Update now" in the Update Center skips the bucket check (the person asked for it) but not the others. Launchpad has published up to 14 h late, so the second case is real. "Failed" is kept for real errors.

**Migrations written during phases 2–4** land in the same PR as their package twin and are marked "superseded by package", so they never run on package-built machines.

**What ships the handover.** An OTA-only `x.y.z.n` release (H_handover); no ISO is needed. Release order:
1. Upload `caramos-desktop` first.
2. Wait until it is Published on the PPA.
3. Only then upload the `caramos-ota` that carries the handover step.

This is the same rule as plugin-before-caramos-ota today.

**After the handover:**
- No new timestamp migrations are written.
- A migration covered by a package is marked "superseded by package", and the runner skips it on machines that have the package.
- Every dpkg call keeps `--force-confdef --force-confold`.
- Adoption never depends on answering a prompt.
- An interrupted handover is resumed by the existing `dpkg --configure -a` repair. Then the step re-runs `apt-get install` of the meta. It is safe to run again.

### 4.6 Plain Mint machines (conversion)

The conversion is one action, as the owner asked ("1 cái"): download and open one small `caramos-convert` package from the CaramOS site. It adds the PPA and its key, then installs `caramos-desktop-<edition>` for the running edition. Supported: every Mint 22.x (all on noble) and Mint 27 (resolute). Anything else (older Mint, LMDE, MATE) is refused with a clear message. The packages set the defaults and the identity, and caramos-ota works at once (4.1.2). Accounts that already exist on the Mint machine also get the CaramOS look (owner, Q1: "có đổi chứ, cái chính là đổi mà"). Converting is the user's own choice, so this is not an overwritten choice in the sense of the anti-goals. Before switching, the conversion saves each account's Mint settings (`dconf dump /` and the Xfce channels) to `~/.local/share/caramos/before-caramos/`, so the old look can be restored (my call).

**Removals (my call):**
- CaramOS never uses `Conflicts` against a package that `mint-meta-<edition>` depends on.
- It never lets the dist-upgrade simulation remove `mint-meta-<edition>`, because mintupgrade stops if it would.
- The ISO removes some Mint apps today: LibreOffice, Thunderbird, HexChat, Hypnotix, Rhythmbox, Drawing. That stays an image-time removal.
- On a converted Mint machine, the apps the user already has stay installed.

**The conversion must:**
- work on a Mint machine with other PPAs, Flatpaks and user customisations;
- refuse cleanly on an edition CaramOS does not ship (the preinst in 4.1);
- leave mintupgrade, mintsources and Driver Manager working.

### 4.7 ISO build

The ISO build becomes:
1. Extract the Mint ISO.
2. Add a local repository made of the freshly built `.deb` files. The PPA is used only for packages that are already Published.
3. `apt install caramos-desktop-<edition>`.
4. Run the image-only steps.
5. Repack.

**Image-only steps:**
- boot menus on the medium, `.disk/info` and the volume label;
- casper options and the live user;
- squashfs settings (128K blocks);
- `filesystem.manifest-remove`;
- the ubiquity patches and installer branding (hooks 0200 §4b and 0250; they only matter on the live medium);
- the Mint app removals listed in 4.6;
- locale, timezone and hostname, and the distro-info csv `sed`;
- precompiled `vi_VN`;
- caches.

**What happens to today's hooks and overlay:**
- Hooks 0100, 0200, 0250 and 0900 shrink to the steps above.
- Hook 0100's GitHub downloads (Tela, Bibata, Be Vietnam Pro) are vendored into `caramos-branding`, because Launchpad builds have no network.
- Hooks 0150 (Lotus) and 0170 (spices) become package dependencies or vendored files.
- The overlay goes into packages, except files used only on the live medium.
- The ISO's package pool must hold everything the installer needs for an offline install.
- AGENTS.md, CONTRIBUTING.md and the Makefile targets (`make overlay`, `customize-only`...) are updated in the same phase.

### 4.8 Versions and series

**Branches and suffixes**
- One git branch.
- Per-series uploads carry the suffix `~24.04.1` (noble) or `~26.04.1` (resolute), as the Launchpad manual says. Checked: `1.6.0-0caramos1~24.04.1 < 1.6.0-0caramos1~26.04.1 < 1.6.0-0caramos1`.
- A suffixed version sorts below the same version without a suffix: `1.5.4.11-0caramos2~24.04.1 < 1.5.4.11-0caramos2`. So the first suffixed upload of an existing package needs a version bump.
- An arch:all package that is identical on both series is uploaded once to noble, and its binaries are copied to resolute.

**Per-series differences** are handled:
- in `debian/rules`, from the changelog distribution, through substvars and per-series payload directories;
- at runtime, from `UBUNTU_CODENAME`.

**Unchanged rule:** the CaramOS release number `x.y.z.n` keeps its meaning (AGENTS.md).

**caramos-ota's noble lock is in two places.** Both become "noble or resolute":
- the gate in `release.py`;
- the `"codename": "noble"` in all 104 manifests, which `manifest.py` enforces.

### 4.9 Releasing afterwards

1. Change the package source.
2. Bump the version (one script for all CaramOS packages).
3. Open a PR. CI runs unit tests, lintian, piuparts, Launchpad-like builds for both series and the patch check.
4. Merge.
5. Upload both series, caramos-desktop before caramos-ota.
6. Raise the rollout percentage step by step.
7. Build an ISO when needed.

No migrations to write, no hook + migration duplicates, no manual RELEASE_HISTORY sync beyond the changelog.

## 5. What has to pass

The owner's five musts, plus what my analysis adds. Every item is a release gate for the phase that introduces it.

| # | Gate | How it is checked |
|---|---|---|
| M1 | Releasing is easier: one path per change, fewer manual steps. | Release checklist before and after. A change lands in one place. A dry run of a fake release with the new script. |
| M2 | Existing machines keep running normally. | VM matrix: clones of fresh installs of 1.0.12, 1.3.x, 1.5.2 and 1.5.4.x, Cinnamon and Xfce, some with user-customised settings. One is a UEFI dual-boot install with Windows. Each takes the handover. Golden-state diff before and after: system files, dconf/xfconf dump, panel screenshot, the boot menu. Only intended differences are allowed. mintupgrade, mintsources and Driver Manager still open and work afterwards. |
| M3 | Updates work normally. | Same matrix through the real OTA path, unattended. On one run, cut the power mid-dpkg. No prompt, no half-configured package, and `caramos-ota` still updates afterwards. A second package release after the handover then lands normally through `OWN_APPS`. |
| M4 | One install converts Mint 22 and Mint 27. | Fresh Mint 22.0, 22.3 and 27 VMs; a refusal test on an unsupported one. VMs cover Cinnamon and Xfce, one with other PPAs and user changes. After the install, the golden state equals a fresh CaramOS ISO install, including accounts that existed before the conversion, and each of them has its backup of the Mint settings. `caramos-ota --check` succeeds. mintupgrade, mintsources and Driver Manager still open and work. |
| M5 | The ISO builds. | CI ISO build from packages, both editions. Boot test (BIOS, and UEFI with Secure Boot), live session, offline install, first login, `caramos-ota --check`. The golden state equals the previous remaster-built ISO, except intended changes. |
| A1 | Every old version reaches the latest by OTA. | Chains on VMs from 1.0.12 and 1.3.3 (the stuck-machine cases) to the handover version. |
| A2 | A user's own choices survive. | Matrix VMs where the panel, wallpaper and theme were changed, a Looks pick was made (including one that happens to equal an old CaramOS default), and an app was removed, before the handover. Diff after: nothing the user chose is changed or reinstalled. |
| A3 | A Mint update does not undo CaramOS. | After the handover, install Mint's newer cinnamon, mint-artwork, mintsystem and an icon theme (or a simulated version bump). CaramOS defaults, patches and logos are still there. Also a Mint point-release upgrade (22.x → 22.y via Mint's Update Manager path) keeps CaramOS's identity and Mint's new codename. |
| A4 | Removing or purging CaramOS packages leaves a working Mint. | Removing an app the meta recommends, then `apt autoremove`, removes nothing of CaramOS. piuparts install/purge in noble and resolute chroots (piuparts runs from a resolute container), with `--extra-repo` for Mint and the PPA (plain Ubuntu has no `mint-meta-*`). Diversions are removed. A VM purge test. |
| A5 | The packages build on Launchpad for both series. | A Launchpad-like build script per series in PR checks (no network, no gi, `HOME=/sbuild-nonexistent`). Then real PPA builds. |
| A6 | Maintainer scripts are tested without root. | A `fakeroot dpkg --root` harness in PR checks covering: adoption with a known and an unknown checksum, an interrupted unpack (abort path), diversion and trigger, purge. |
| A7 | Weak machines are not slower. | RAM after login and boot time on the 2 GB Xfce VM and the real test machine, before and after. The runner adds nothing once it is up to date. |
| A8 | Lab machines keep working. | A Veyon teacher/student pair, many accounts on one machine (the runner runs per account), autologin student accounts, and two machines cloned from one image (same `/etc/machine-id`) that must land in different rollout buckets. |
| A9 | App Center, Looks and the help app are unaffected. | Their test suites (App Center via env-run.sh) plus a VM smoke test. |
| A10 | Mint 27 / 2.0 path. | Resolute builds pass M4 and M5 on Mint 27. Then 1.x → 2.0 (mintupgrade + the CaramOS step) on VMs. This is a later phase with its own design. |
| A11 | Rollback. | A broken handover can be fixed by the next OTA, because caramos-ota never depends on the new packages. The handover step re-runs safely. A Timeshift snapshot is suggested before 2.0. |
| A12 | Phased rollout exists before the handover ships. Today every OTA reaches every machine at once (checked: caramos-ota has no rollout code). | caramos-ota puts each machine in a stable bucket 0–99: a hash of `/etc/machine-id` together with the permanent MAC address of the first wired or wireless card, never sent anywhere. Labs are often cloned from one image and share a machine-id; the MAC separates them. The same fix applies to the id `stats.py` sends, which today counts a cloned lab as one machine. A release can carry a server-side percentage (5 → 25 → 100). A machine outside the percentage gets "pending" (4.5). Tested on VMs by forcing buckets. |
| A13 | Handover results are visible without waiting for user reports. | The daily active-machine report (`stats.py`) gains one field, the handover state: `pending:<reason code>` / `done` / `failed:<short reason code>`. No file paths, user names or logs leave the machine. The `stats.conf` text that says what is sent changes to match. Limits: the report is sent before that day's update, so results show a day late; machines with `STATS=no` are invisible. The rollout pacing allows for both. Adding this field changes what CaramOS promises to send, so it needs the owner's OK (Q3). |
| A14 | Real hardware before the wide rollout. | At the 5% stage, before going wider, the handover runs on the real test machine (`caramos-real`, HD 520, 4 GB) and on a few volunteer machines, including one school lab. |

**Who approves a golden-state difference** (M2, M4, M5): every phase PR lists each difference between the compared states. A difference a user can see (look, apps, menus, behaviour) needs the owner's OK in the PR before merge. The rest is my call, recorded in the PR.

**Mint 27 testability:** the Mint 27 ISO, Mint's adrien repository and Ubuntu resolute are all published (checked 19/12), and the PPA can enable the resolute series at any time. So phase 5 and the resolute half of CI can be planned concretely.

## 6. Phases

Each phase ends with its gates green and a PR merged. Nothing changes on users' machines before phase 4, except the ordinary releases in phase 4 step 1.

**Release mapping (owner, Q2):** 1.6.0 ships the old way, as migrations. The new structure ships to users in **1.7.0**, which is the handover release (H_handover). So phase 2 packages, the adoption tables and the old-default lists must include everything 1.6.0's migrations write.

**Phase 0: checks (no product change)**
1. In live sessions, confirm that on Cinnamon `XDG_DATA_DIRS` starts with `/usr/share/cinnamon`, and that `XDG_CONFIG_DIRS` picks up `/etc/xdg/xdg-cinnamon`. The Xfce side is already proven by `61caramos-xfce`.
2. Build the golden-state capture and diff tool.
3. Read the field's version spread from the daily-active data, to size A1.

**Phase 1: package skeleton and CI**
1. The `caramos-desktop` source with the binaries in 4.1, at first nearly empty.
2. The versioning script, lintian, the fakeroot harness, Launchpad-like builds for noble and resolute, the patch-applies check.

**Phase 2: fill the packages**
1. Area by area (branding, Xfce, Cinnamon, common), move into packages:
   - kind A, C and G files and the overlay;
   - the vendored downloads;
   - the hook logic that is not image-only.
2. Generate the adoption tables and the old-default lists.
3. caramos-ota H_seed: the seeding helper (4.1.2), the codename lock relaxed to noble or resolute (4.8), the `OWN_APPS` entries (4.1.3), the no-op guards on its own copies (4.1.4).
4. An ISO built from packages must match the remaster ISO's golden state (M5).

**Phase 3: conversion**
1. Plain Mint 22.x conversion and the `caramos-convert` package (M4 on noble), including Q1's choice.

**Phase 4: handover of 1.x machines**
1. Ship these in ordinary releases first, so they are already on machines:
   - the "pending" runner outcome with reason codes;
   - phased rollout (A12);
   - handover reporting (A13).
2. Build the handover:
   - the handover step and the per-user stamping;
   - "superseded by package" marking.
3. Full VM matrix (M2, M3, A1, A2, A3, A8), then real machines (A14).
4. Ship as an OTA release at 5%, then 25%, then 100%. My proposal, adjustable by the owner: at least 3 days per stage; move on when no `failed:` report is unexplained and the real machines (A14) are fine.
5. Stop writing timestamp migrations, after the owner has decided what happens to machines that stay pending for good (Q4).

**Phase 5: resolute**
1. The 17 Mint 27 fixes from the audit, in the packages.
2. Resolute uploads, conversion on Mint 27 (M4 on resolute), and the Mint 27 ISO for CaramOS 2.0.

**Phase 6: 1.x → 2.0 upgrade.** Separate design.

## 7. Risks

- **Adoption misses a historical checksum.** The file then stays as the user's and never updates: safe, but stale. Mitigations:
  - the tables come from every timestamp migration and every ISO;
  - the handover logs every unknown file, so the next release can add it;
  - defaults live under `/usr/share` behind symlinks, which keeps the number of real conffiles small.
- **The handover touches every machine at once.** Mitigations:
  - phased rollout;
  - the pending outcome;
  - the reports;
  - the VM matrix, then real machines first;
  - caramos-ota stays independent of the new packages, so a fix can always be sent.
- **Cinnamon patches.** Divert + trigger still needs a patch per Cinnamon version. The CI check makes a break visible before release instead of silent on machines.
- **Two series to build and test** roughly doubles CI time for packages. ISO builds stay one per edition.
- **The scope is large and runs for weeks.** During that time 1.x fixes still go out as migrations. The phases keep every step shippable.

## 8. Owner's decisions (19/12)

- **Q1 → yes.** Existing accounts on a converted Mint machine get the CaramOS look (4.3, 4.6), with a backup of their Mint settings.
- **Q2 → the old way for 1.6.0.** The new structure comes in 1.7.0 (section 6).
- **Q3 → yes.** The daily report gains the handover state, and the `stats.conf` text changes to match (A13).
- **Q4 → my proposal, the owner asked for it** ("theo bạn thì sao"); it stands unless the owner objects. Timestamp migrations stop for everyone with 1.7.0. Machines that cannot hand over are not left alone and do not keep a 1.x migration channel:
  1. **Fix what the machine can fix itself**, then retry: disk short → clean the apt cache and old kernels as Update Center's cleanup already does; apt busy or Launchpad late → just retry (pending).
  2. **Ask the person when only they can fix it**, with a notice in the Update Center that names the cause and offers one button where possible: PPA source disabled → "Bật lại nguồn cập nhật CaramOS" (admin password); a held package → explains which one and how to release it.
  3. **Until then the machine keeps working** on its last 1.x state, and still gets Ubuntu and Mint updates (security included) through the system updates, which do not need the PPA.
  4. The reports (A13) show how many machines sit in each reason. If a large group stays stuck, the owner decides then whether a special fix is worth it.

## 8a. Former open questions (answered above)

- **Q1.** When a plain Mint machine installs CaramOS, should the accounts that already exist get the CaramOS look (panel, theme, Start menu)? Or only the defaults, so that existing users keep their Mint look and only new accounts get CaramOS's?
- **Q2.** 1.6.0 (the new default look) is planned on today's structure. Build its new defaults directly as packages (this delays 1.6.0 until phase 2)? Or ship 1.6.0 first as migrations and move it over in phase 4?

- **Q3.** The daily "machine is active" report would gain the handover state (`pending:<reason>` / `done` / `failed:<reason>`), and the text that tells users what is sent changes to match. Is that OK? Without it, problems are only seen when users report them.
- **Q4.** Some machines may never hand over: PPA disabled by hand, apt holds, very full disks. Before timestamp migrations stop (phase 4 step 5), should they (a) keep getting 1.x fixes as migrations until 2.0, (b) get a notice asking the user to fix the cause, or (c) be left as they are?

## 9. Left to the builder

- The exact file layout inside each package.
- The names of the runner steps.
- The golden-state tool's format.
- Which Cinnamon patches can become own applets. Each needs a check of the behaviour it replaces.
- The order of areas inside phase 2.
