# CaramOS as packages, not migrations: design

Date: 2026-12-19. Status: draft for the owner's review.

Research behind this document (kept next to it):
- `2026-12-19-packages-research/inventory.md`: every CaramOS customisation today, 217 rows, classified.
- `2026-12-19-packages-research/research.md`: how Mint, Ubuntu, Pop!_OS, Zorin and elementary do it. It cites evidence from package contents, source code and local dpkg tests.
- `2026-12-19-packages-research/mint27-migrations-audit.md`: every migration checked against Linux Mint 27 (Ubuntu 26.04 "resolute").

## 1. Why

CaramOS changes a Mint system in three ways today:
- **ISO-build-only steps:** 6 hooks of about 1,200 lines, a 317-file overlay and `config/packages.txt`.
- **104 caramos-ota migrations:** they run once per machine and also inside the ISO rootfs at build time.
- **Rebuilt `+caramos` packages on the PPA.**

Consequences:
- A change made in a hook or the overlay never reaches installed machines unless a migration repeats it. Fresh installs and updated machines can drift apart.
- 47 items patch or overwrite files that belong to other packages (Cinnamon JS, Nemo, mintreport, ubiquity, os-release...). Each Mint update can silently undo them, which is why one migration has to re-apply the taskbar patch after every Cinnamon update.
- Migrations only accumulate. Knowing what a machine looks like means replaying 104 steps in order.
- Moving to Mint 27 breaks 1 migration and makes 17 need changes, almost all of them patch-style ones. The owner also wants CaramOS 2.0 on Mint 27 and a way to bring 1.x machines up to it.

The owner's request (19/12), verbatim:

> tối ưu hoá lại cách làm để dễ dàng phát hành hơn
> PHẢI: chạy bình thường trên máy cũ
> PHẢI: update bình thường không vấn đề gì
> PHẢI: chạy được trên máy mint 22 hoặc 27 để 1 cái ăn luôn chuyển họ sang
> PHẢI: build ISO 1 cách thành công
> PHÂN TÍCH THÊM: xem cần phải pass những cái gì nữa

In English: rework the way changes are made so releasing is easier; MUST run normally on existing machines; MUST update normally without problems; MUST work on a Mint 22 or Mint 27 machine so that one install converts it to CaramOS; MUST build the ISO successfully; and analyse what else has to pass.

## 2. Goals, non-goals, anti-goals

**Goals**
- G1. One form for CaramOS's changes: Debian packages. The same packages build the ISO, update existing machines and convert a plain Mint 22.3 or 27 machine.
- G2. Releasing becomes "bump the packages, upload, build the ISO". There is no parallel hook and migration copy of the same change.
- G3. A path to CaramOS 2.0 on Mint 27 that reuses the same packages, built for resolute.

**Non-goals**
- Replacing Mint as the base, or building ISOs from Ubuntu without Mint.
- Changing the App Center's own release channel (GitHub Release + signed `latest.json`).
- Redesigning the look. The Looks / 1.6.0 work keeps its own plan; see the open questions.

**Anti-goals** (the work fails if any of these happen, even if everything "works")
- A user's own choice is overwritten: a setting they changed, their panel, their Looks pick.
- dpkg asks a question, or an update stops half-done, on an unattended machine.
- Any machine in the field, back to 1.0.x, can no longer reach the latest version by OTA.
- A Mint or Ubuntu update silently undoes CaramOS, or CaramOS breaks a Mint tool (mintupgrade, mintsources, Driver Manager).
- Removing a CaramOS package leaves a broken system (dangling diversions, missing files).

## 3. Approaches considered

1. **CaramOS 2.0 only:** build the packages for Mint 27 and leave 1.x on migrations. Safest for today's machines, but 1.x keeps the old way until 2029, and two systems have to be maintained.
2. **Move 1.x over gradually, area by area.** One way sooner, but every move is a risky handover on real machines.
3. **Move everything over in one 1.x release.** Highest risk.
4. **Chosen: the merge of 1 and 2, agreed with the owner on 19/12.**
   - Build the packages once from one source, for both series.
   - Prove them on fresh installs and on plain-Mint conversions first.
   - Then hand existing 1.x machines over in one OTA step that is tested on VMs from every old ISO.
   - 2.0 on Mint 27 then comes from the same packages built for resolute.

## 4. Design

### 4.1 Packages

One source package, `caramos-desktop` (Architecture: all), in `packages/caramos-desktop/`. It builds these binary packages:

| Binary | Contents |
|---|---|
| `caramos-desktop-cinnamon`, `caramos-desktop-xfce` | Meta packages, no payload. They depend on `mint-meta-<edition>` and `caramos-settings-common`, plus the edition's settings package, `caramos-branding`, `caramos-ota`, fcitx5 + Lotus and the apps in today's `packages.txt`. Installing one of them is what turns a machine into CaramOS. |
| `caramos-settings-common` | System files CaramOS owns: `/etc/*.d/` drop-ins (apt, sysctl, sudoers, lightdm, polkit, systemd), one `zz_caramos.gschema.override` with per-desktop sections, mimeapps defaults, `.desktop` shadows, Mint adjustments files (`/usr/share/linuxmint/adjustments/20-caramos.*`), the per-user step runner and the adoption tables. |
| `caramos-settings-cinnamon` | Cinnamon defaults: `/etc/xdg/xdg-cinnamon*/`, `settings-override.json` for xlets, `/usr/share/cinnamon/applications/` shadows, CaramOS-owned applets (Cinnamenu and the Task17 spices that hook 0170 downloads today, pinned to a tested commit and packaged), and the Cinnamon code patches that remain (4.4). |
| `caramos-settings-xfce` | Xfce defaults in `/etc/xdg/caramos-xfce/` (xfconf channels, panel, Whisker, Thunar actions), put first in `XDG_CONFIG_DIRS` by an `/etc/X11/Xsession.d/` snippet. Mint's own `/etc/xdg/xdg-xfce` stays later in the chain. |
| `caramos-branding` | Plymouth, GRUB distributor, wallpapers, logos, greeter look. os-release, lsb-release and `/etc/linuxmint/info` through a diversion and symlink (the Pop!_OS pattern), keeping `ID_LIKE`, `UBUNTU_CODENAME` and Mint's `CODENAME`/`EDITION` so mintupgrade and mintsources keep working. |

Unchanged:
- `caramos-ota`: Update Center, notifier, timers, system updates. Its migration runner stays only for old machines (4.5).
- The App Center (GitHub Release).
- The rebuilt third-party packages (`+caramosN`). They get an APT pin for the PPA, and CI raises an alert when Mint or Ubuntu publishes a newer version.

### 4.2 Mechanism per kind of change

| Kind (inventory letter) | Mechanism |
|---|---|
| A: new file CaramOS owns | Ship it in a package. |
| B: other packages' files | In order of preference: (1) a shadow in an earlier XDG directory or a drop-in; (2) Mint adjustments `.overwrite` or `.menu` for logos, sounds and `.desktop` tweaks (mintsystem re-applies them after updates and at boot); (3) our own applet instead of patching Mint's; (4) last resort for code, `dpkg-divert` plus a file trigger that re-applies the patch to the `.real` file and falls back to the untouched file if the patch no longer applies, logging that to the journal. In-place edits outside dpkg's knowledge are not allowed any more. |
| C: system-wide defaults | gschema override (it must sort after `mint-artwork.gschema.override`, hence `zz_`), XDG config directories, `/etc/skel` for files that have no default mechanism. Defaults are never written with `gsettings set`. |
| D/E: per-user, existing accounts | The per-user step runner (4.3). |
| F: install/remove packages | Meta package `Depends`. Removals of Mint defaults go in a step of the runner or, only where Mint's metas allow it, `Conflicts`. |
| G: services and timers | Units shipped in packages, enabled with `dh_installsystemd`. |
| H: one-time data fixes | The runner (system part) or a postinst gated by `dpkg --compare-versions "$2" lt X`. |
| I: build-time only | Stays in the ISO build (4.7). |
| J: obsolete | Dropped. The 28 obsolete rows are listed in the inventory. |

### 4.3 Per-user step runner

Today 42 migrations write per-user state: panel layout, applet values, shortcuts, xfconf, Fcitx profile, launchers, mimeapps. A system default never reaches a user who already has a value. So:

- **The steps:** `/usr/share/caramos/user-steps/NNNN-name`. Each step is idempotent and guarded: it changes a value only while that value still equals an old CaramOS default, so a user's own choice wins.
- **When it runs:**
  - Through an XDG autostart entry in the user's session, so gsettings run live. It never runs `dconf update` in a session: Cinnamon crashes when that happens.
  - It records its progress in `~/.local/state/caramos/user-steps`.
- **New and untouched accounts:** an account with no CaramOS state, such as a new user or a fresh install, is stamped at the latest step on its first run and skips every step, because it already gets the new defaults.
- **Lab machines:** settings that must be enforced go in a separate `caramos-lab-policy` package (dconf system db + locks, `dconf update` only when no session is active, or at boot).

### 4.4 Cinnamon code patches

The 6 JS/Python patches to `cinnamon-common` and the Nemo/mintreport/ubiquity edits are the most fragile part, and the part Mint 27 breaks.

My call:
- Move what can move into CaramOS-owned applets or configuration.
- Keep the rest as divert + trigger in `caramos-settings-cinnamon`, with one patch file per Cinnamon series.
- A CI job applies every patch to the Cinnamon version in Mint's current repository and fails loudly when a patch no longer applies. Today the patches skip silently.

Rebuilding Cinnamon as `+caramos` is not chosen: every Mint point release would undo it unless the package is pinned, and a pinned Cinnamon blocks Mint's own fixes.

### 4.5 Existing machines: handover from migrations to packages

- **Machines below the handover version** keep the current path: caramos-ota updates itself, then runs the pending legacy migrations in order, as it does today, from any version back to 1.0.x.
- **The handover step:**
  - It is the last legacy migration, and it installs `caramos-desktop-<edition>`.
  - The settings packages adopt the files that migrations wrote:
    - Outside `/etc`, dpkg overwrites unowned files. The content is identical, so the user sees no change.
    - Under `/etc`, a preinst deletes a file whose checksum is in that file's list of known CaramOS versions, so the package version lands without a conffile prompt. If the checksum is unknown, the user edited the file: it stays, a log line records it, and the new file goes to `.dpkg-dist`.
    - The checksum lists are generated from every migration and from the 1.0, 1.3 and 1.5 ISOs.
  - It stamps every existing account's runner state at the step matching what the legacy migrations already did.
- **After the handover**, no new timestamp migrations are written. A migration that is now covered by a package is marked "superseded by package", and the runner skips it on machines that have the package.
- **What ships the handover (my call):**
  - An OTA-only `x.y.z.n` release; no ISO is needed for it.
  - `caramos-ota` stays its own source package and never depends on `caramos-desktop`. `caramos-desktop-*` depends on `caramos-ota (>= handover version)`.
  - Release order: `caramos-desktop` is uploaded first and must be Published on the PPA before the `caramos-ota` that carries the handover step is uploaded. This is the same rule as plugin-before-caramos-ota today.
  - If the package is still not installable when the step runs, the step fails without changing anything. The existing deferred-retry path runs it again at the next check.
- **Unattended rules:**
  - Every dpkg call keeps `--force-confdef --force-confold`.
  - Adoption never depends on answering a prompt.
  - An interrupted handover is resumed by the existing `dpkg --configure -a` path, and the handover step can be re-run safely.

### 4.6 Plain Mint machines (conversion)

`add the CaramOS PPA` + `apt install caramos-desktop-<edition>` on Mint 22.3 (noble) or Mint 27 (resolute) is the conversion. The packages set the defaults and identity. Whether the CaramOS look is also applied to accounts that already exist is the owner's decision (open question Q1).

Removals (my call): CaramOS never uses `Conflicts` against a package that `mint-meta-<edition>` depends on, and never lets `mint-meta-<edition>` be removed, because mintupgrade refuses to run without it. The ISO today removes Mint apps (LibreOffice, Thunderbird, HexChat, Hypnotix, Rhythmbox, Drawing). On the ISO this stays an image-time removal. On a converted Mint machine the apps the user already has stay installed.

Requirements for the conversion:
- Works on a Mint machine with other PPAs, Flatpaks and user customisations.
- Does not fail on a Mint edition that CaramOS does not ship (MATE): the meta refuses cleanly.
- Leaves mintupgrade, mintsources and Driver Manager working.

### 4.7 ISO build

The new flow:
1. Extract the Mint ISO.
2. Add the PPA (or local .debs for unreleased changes).
3. Run `apt install caramos-desktop-<edition>`.
4. Run the image-only steps.
5. Repack.

The image-only steps are:
- boot menus on the medium, `.disk/info` and the volume label;
- casper options and the live user;
- squashfs settings (128K blocks);
- `filesystem.manifest-remove`;
- installer branding read from the medium;
- precompiled `vi_VN`;
- caches.

Hooks 0100, 0200, 0250 and 0900 shrink to these steps. 0150 (Lotus) and 0170 (spices) become package dependencies. The overlay goes into packages, except files that only the live medium uses. The ISO must contain every package the installer needs for an offline install.

### 4.8 Versions and series

- One git branch.
- Per-series uploads carry the suffix `~24.04.1` (noble) or `~26.04.1` (resolute), as the Launchpad manual says. Order checked: `1.6.0-0caramos1~24.04.1 < 1.6.0-0caramos1~26.04.1 < 1.6.0-0caramos1`.
- An arch:all package that is identical on both series is uploaded once to noble and its binaries are copied to resolute.
- Series differences are handled in two places: in `debian/rules`, from the changelog distribution, through substvars and per-series payload directories; and at runtime from `UBUNTU_CODENAME`.
- The CaramOS release number `x.y.z.n` keeps its meaning (AGENTS.md).
- `caramos-ota`'s `noble`-only gate becomes "noble or resolute".

### 4.9 Releasing afterwards

1. Change the package source.
2. Bump the version (one script for all CaramOS packages).
3. Open a PR; CI runs unit, lintian, piuparts, Launchpad-like builds for both series and the patch check.
4. Merge.
5. `make upload` for both series.
6. ISO when needed.

No migration writing, no hook and migration duplicates, no manual RELEASE_HISTORY sync beyond the changelog.

## 5. What has to pass

The owner's five musts, plus what my analysis adds. Every item is a release gate for the phase that introduces it.

| # | Gate | How it is checked |
|---|---|---|
| M1 | Releasing is easier: one path per change, fewer manual steps. | Release checklist before and after. A change lands in one place. A dry run of a fake release with the new script. |
| M2 | Existing machines keep running normally. | VM matrix: clones of fresh installs of 1.0.12, 1.3.x, 1.5.2, 1.5.4.x, Cinnamon and Xfce, some with user-customised settings. Each takes the handover. Golden-state diff before and after: system files, dconf/xfconf dump, panel screenshot. Only intended differences are allowed. |
| M3 | Updates work normally. | Same matrix through the real OTA path, unattended, with a power cut injected mid-dpkg on one run. No prompt, no half-configured package, `caramos-ota` still updates afterwards. Then a second package update after the handover lands normally. |
| M4 | One install converts Mint 22.3 and Mint 27. | Fresh Mint 22.3 and 27 VMs, Cinnamon and Xfce, one with other PPAs and user changes. After the install, golden state equals a fresh CaramOS ISO install (minus the documented differences of Q1). mintupgrade, mintsources and Driver Manager still open and work. |
| M5 | The ISO builds. | CI ISO build from packages for both editions. Boot test (BIOS and UEFI+Secure Boot), live session, offline install, first login. Golden state equals the previous remaster-built ISO, except intended changes. |
| A1 | Every old version reaches the latest by OTA. | Chains from 1.0.12 and 1.3.3 (the stuck-machine cases) to the handover version on VMs. |
| A2 | A user's own choices survive. | Matrix VMs with a changed panel, wallpaper, theme and a Looks pick before the handover. Diff after. |
| A3 | A Mint update does not undo CaramOS. | After the handover, install Mint's newer cinnamon, mint-artwork and mintsystem (or a simulated bump). CaramOS defaults, patches and logos are still there. |
| A4 | Removing or purging CaramOS packages leaves a working Mint. | piuparts install/purge (resolute container, `-D ubuntu`). Diversions removed. A VM purge test. |
| A5 | The packages build on Launchpad for both series. | Launchpad-like build script per series in PR checks (no network, no gi, `HOME=/sbuild-nonexistent`). Then real PPA builds. |
| A6 | Maintainer scripts are tested without root. | `fakeroot dpkg --root` harness in PR checks: adoption (known and unknown checksum), diversion and trigger, purge. |
| A7 | Weak machines are not slower. | RAM after login and boot time on the 2 GB Xfce VM and the real test machine, before and after. The runner adds nothing once it is up to date. |
| A8 | Lab machines keep working. | Veyon teacher/student pair, many accounts on one machine (the runner runs per account), autologin student accounts, lab policy. |
| A9 | App Center, Looks and the help app unaffected. | Their test suites (App Center via env-run.sh) plus a VM smoke test. |
| A10 | Mint 27 / 2.0 path. | Resolute builds pass M4 and M5 on Mint 27. Then 1.x → 2.0 (mintupgrade + the CaramOS step) on VMs. This is a later phase with its own design. |
| A11 | Rollback. | A broken handover can be fixed by the next OTA. The handover step re-runs safely. A Timeshift snapshot is suggested before 2.0. |

Who approves a golden-state difference (M2, M4, M5): every phase PR lists each difference between the compared states. A difference a user can see (look, apps, menus, behaviour) needs the owner's OK in the PR before merge. The rest is my call, recorded in the PR.

Mint 27 testability: the Mint 27 ISO, Mint's adrien repository and Ubuntu resolute are all published (checked 19/12). The PPA can enable the resolute series at any time. So phase 5 and the resolute half of CI can be planned concretely.

## 6. Phases

Each phase ends with its gates green and a PR merged.

**Phase 0: checks (no product change)**
1. Confirm in live Cinnamon and Xfce sessions that `XDG_CONFIG_DIRS` and `XDG_DATA_DIRS` start with the session directories the design relies on.
2. Build the golden-state capture and diff tool.
3. Collect the field's version spread from the daily-active data, to size A1.

**Phase 1: package skeleton and CI**
1. The `caramos-desktop` source with the binaries in 4.1, at first nearly empty.
2. Versioning script, lintian, the fakeroot harness, Launchpad-like builds for noble and resolute, the patch-applies check.

**Phase 2: fill the packages**
1. Move kinds A, C, G, I-adjacent files, overlay files and hook logic into packages, area by area: branding, Xfce, Cinnamon, common.
2. Write the adoption tables.
3. An ISO built from packages must match the remaster ISO's golden state (M5).

**Phase 3: conversion**
1. Plain Mint 22.3 conversion (M4 on noble), including Q1's choice.

**Phase 4: handover of 1.x machines**
1. The handover step, the per-user steps for existing accounts, "superseded by package" marking.
2. Full VM matrix (M2, M3, A1, A2, A3, A8).
3. Ship as a normal OTA release.
4. Stop writing timestamp migrations.

**Phase 5: resolute**
1. The 17 Mint 27 fixes from the audit, in the packages.
2. Resolute uploads, conversion on Mint 27 (M4 on resolute), the Mint 27 ISO for CaramOS 2.0.

**Phase 6: 1.x → 2.0 upgrade.** Separate design.

## 7. Risks

- **The Xfce defaults directory.** If LightDM does not set `DESKTOP_SESSION` the way the package contents suggest, the fallback is a CaramOS session file. That has to switch the session LightDM remembers for existing users. Phase 0 checks this first.
- **Adoption misses a historical checksum.** The file then stays as the user's and never updates, which is safe but stale. The tables come from every migration and ISO, and the handover logs every unknown file so the next release can add it.
- **Cinnamon patches.** Divert + trigger still needs a patch per Cinnamon version. The CI check makes breakage visible before release instead of silent on machines.
- **Two series to build and test** roughly doubles CI time for packages. ISO builds stay per edition.
- **The scope is large.** The phases keep every step shippable, and nothing changes on users' machines before phase 4.

## 8. Open questions for the owner

- **Q1.** When a plain Mint machine installs CaramOS, should accounts that already exist get the CaramOS look (panel, theme, Start menu), or only the defaults? With defaults only, existing users keep their Mint look and new accounts get CaramOS.
- **Q2.** 1.6.0 (the new default look) is planned on today's structure. Build its new defaults directly as packages, which delays 1.6.0 until phase 2? Or ship 1.6.0 first as migrations and move it over in phase 4?

## 9. Left to the builder

- Exact file layout inside each package.
- Names of the runner steps.
- The golden-state tool's format.
- Which Cinnamon patches can become own applets (each needs a check of the replaced behaviour).
- The order of areas inside phase 2.
