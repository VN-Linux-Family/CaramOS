# CaramOS as packages, not migrations: design

Date: 2026-12-19, updated 2026-12-22. Status: owner's answers of 19/12, 20/12 and 21/12 applied (section 8); phases 0 and 1 signed on 21/12 (PRs #256, #263); the test PPA created on 21/12; the phase 2 plan written (`plan-phase-2.md`, `plan-phase-2a.md`). Review rounds 1 (technical claims against the code), 2 (requirement coverage, consistency, real-world cases), 3 (a second pass against the code and against the real 1.5.4 Xfce ISO rootfs) and 4 (20/12: an independent builder check plus a check against the code, `reviews/2026-12-20-duyet-vong-4.md`) are applied, and so is the re-check that followed (20/12: an independent consistency check of the three documents against each other and against the code, section G of the same file). Review round 5 (21/12, `reviews/2026-12-21-duyet-vong-5.md`) and the owner's eight answers to it are applied too. On 22/12 the phase 4a engine plan (`plan-phase-4a-engine.md`) and its review corrected the rollout rules, marked 22/12/2026 below; the choices taken for the owner are at the end of section 8.

**Scope (owner, 20/12):** release 1.7.0 covers Mint 22 (Ubuntu noble) only. Mint 27 (Ubuntu 26.04 "resolute"), the conversion of Mint 27 machines and the 1.x → 2.0 upgrade are CaramOS 2.0's, on the `caramos-2.0` branch (`docs/caramos-2.0/`).

Research behind this document (kept next to it):
- `research/inventory.md`: every CaramOS customisation today, 228 rows, classified.
- `research/distro-research.md`: how Mint, Ubuntu, Pop!_OS, Zorin and elementary do it, with evidence from package contents, source code and local dpkg tests.
- The Mint 27 audit of every migration moved to the `caramos-2.0` branch.

Words used here:
- **Timestamp migrations:** today's `caramos_ota_update/migrations/<timestamp>_*`. The code's own word "legacy" means the older `v1_0_*` ones only.
- **Handover:** the one OTA step that moves an existing 1.x machine onto the packages.
- **H_seed:** the caramos-ota that can run on package-built systems: seeding helper, identity writer, the OTA path for PPA packages (phase 2), then the phase 4a engine (pending outcome, phased rollout...). Built and tried on the test PPA, it first reaches users as caramos-ota 1.7.0. Packages depend on `caramos-ota (>= H_seed)`, written `(>= 1.7.0~)` so that test builds satisfy it too; every build from the branch carries a `~testN` number for that reason (4.8).
- **H_handover:** the later caramos-ota that carries the handover step: the OTA-only release 1.7.0.n (phase 4b).
- **Test PPA:** `ppa:vietnamlinuxfamily/caram-os-test`, created by the owner in phase 0 (owner, 20/12). Every new build goes there first; nothing on it reaches users' machines. Changed the same day (owner decision 20/12): the test PPA is not created yet. Until 1.7.0, test builds of `caramos-desktop` go to the main PPA, which is safe only while no machine has a caramos-desktop package; `make upload-test` refuses once a released caramos-desktop is there. The test PPA is still needed for any test build of caramos-ota and for anything after 1.7.0. Added (owner, 21/12): caramos-ota test builds go only to the test PPA (`make -C packages/caramos-ota upload-test N=<n>`), `make upload` refuses any version with a `~`, and the owner creates the test PPA before phase 2's first caramos-ota test build (section 8). The owner created it on 21/12.

## 1. Why

Today CaramOS changes a Mint system in three ways:
- **ISO-build-only steps:** 6 hooks (about 1,200 lines), an overlay of 317 files (301 shared, 16 Xfce) plus 3 symlinks and `config/packages.txt`.
- **105 caramos-ota migrations.** They run once per machine, and also inside the ISO rootfs at build time (`scripts/ota_bootstrap.sh`).
- **Rebuilt `+caramos` packages on the PPA.**

Consequences:
- **New and old machines drift apart.** A change made in a hook or the overlay never reaches installed machines unless a migration repeats it.
- **Mint updates can undo our changes.** 47 items patch or overwrite files that belong to other packages (Cinnamon JS, Nemo, mintreport, ubiquity, os-release...). Each Mint update can silently undo them. That is why one migration has to re-apply the taskbar patch after every Cinnamon update.
- **Migrations only accumulate.** Knowing what a machine looks like means replaying 105 steps in order.
- **Mint 27 breaks them.** Moving to Mint 27 breaks 1 migration and makes 17 need changes, almost all of them patch-style. The owner also wants CaramOS 2.0 on Mint 27, and a way to bring 1.x machines up to it. That work comes later, on the `caramos-2.0` branch (owner, 20/12); packages make it smaller.

The owner's request (19/12), verbatim:

> tối ưu hoá lại cách làm để dễ dàng phát hành hơn
> PHẢI: chạy bình thường trên máy cũ
> PHẢI: update bình thường không vấn đề gì
> PHẢI: chạy được trên máy mint 22 hoặc 27 để 1 cái ăn luôn chuyển họ sang
> PHẢI: build ISO 1 cách thành công
> PHÂN TÍCH THÊM: xem cần phải pass những cái gì nữa

In English: rework the way changes are made so releasing is easier (M1). Then four more musts:
- existing machines keep running normally;
- updates work normally, without problems;
- the same works on a Mint 22 or Mint 27 machine, so that one install converts it to CaramOS;
- the ISO builds successfully.

Also: analyse what else has to pass.

On 20/12 the owner split the third must: Mint 22 machines are converted in 1.7.0, Mint 27 machines in CaramOS 2.0.

## 2. Goals, non-goals, anti-goals

**Goals**
- **G1. One form for CaramOS's changes: Debian packages.** The same packages build the ISO, update existing machines and convert a plain Mint 22.x machine (22.0–22.2 are first moved to 22.3, see 4.6).
- **G2. Releasing becomes "bump the packages, upload, build the ISO".** No parallel hook and migration copies of the same change.
- **G3. 1.7.0 keeps CaramOS 2.0 possible.** 2.0 on Mint 27 will reuse these packages, built for resolute. So no path or package name is tied to noble, and the code reads the Ubuntu codename through one function.

**Non-goals**
- Mint 27 / resolute, and the 1.x → 2.0 upgrade: CaramOS 2.0, on the `caramos-2.0` branch (owner, 20/12).
- Replacing Mint as the base, or building ISOs from Ubuntu without Mint.
- Changing the App Center's own release channel (GitHub Release + signed `latest.json`).
- Redesigning the look. The Looks / 1.6.0 work keeps its own plan (Q2, section 8).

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
4. **Chosen: the merge of 1 and 2, agreed with the owner on 19/12, narrowed to noble on 20/12.**
   1. Build the packages from one source, for noble.
   2. Prove them on fresh installs and on plain-Mint conversions first.
   3. Release them in 1.7.0, with the ISO built from them, the conversion and a caramos-ota that can phase its own releases.
   4. Hand existing 1.x machines over in one OTA step (1.7.0.n), tested on VMs from every old ISO and rolled out in phases.
   5. Later, 2.0 on Mint 27 builds the same packages for resolute (`caramos-2.0` branch).

## 4. Design

### 4.1 Packages

One source package `caramos-desktop` (Architecture: all) in `packages/caramos-desktop/` builds every package of this table but the last, `caramos-artwork`, which has a source of its own (22/12/2026):

| Binary | Contents |
|---|---|
| `caramos-desktop-cinnamon`, `caramos-desktop-xfce` | Meta packages, no payload. `Depends` only on what CaramOS cannot work without: `mint-meta-<edition>`, `caramos-settings-common`, the edition's settings package, `caramos-branding`, `caramos-ota (>= H_seed)`, fcitx5 + Lotus. Lotus (`fcitx5-lotus`) comes from its own repository, not from the PPA, so whatever installs the meta on a machine without that source adds it first (4.6, 4.7); 1.x machines have it from hook 0150. The apps in today's `packages.txt` are `Recommends`, the way `mint-meta-*` treats Mint's apps, so a user or the App Center removing VLC never removes the meta or makes the settings autoremovable. Installing one is what turns a machine into CaramOS. Whatever installs the meta (the handover step, `caramos-convert`, the ISO build) then marks the settings, branding and caramos-ota packages as manually installed (`apt-mark manual`), so they stay if the meta is ever removed. A maintainer script cannot do this, because apt rewrites its own records when it finishes. **The edition is checked before apt runs,** by whatever installs the meta (`caramos-convert`, the handover step): `/etc/linuxmint/info` must name Cinnamon or Xfce, and the meta must be that edition's. The preinst of every CaramOS package (meta, settings, branding) repeats the check only as a last guard, and only on the first install, never on an upgrade, so that an update never stops half-done; when somebody has deleted that file, the installed `mint-info-cinnamon` or `mint-info-xfce` tells the edition (22/12/2026): by the time apt reaches the meta's preinst, it may already have unpacked and configured other packages of the same transaction, diversions of Cinnamon files included. This way the Cinnamon meta never pulls Cinnamon onto a MATE or Xfce machine. |
| `caramos-settings-common` | System files CaramOS owns on both editions: drop-ins, one `zz_caramos.gschema.override` with per-desktop sections (joined at build time from one fragment per package; 22/12/2026), the profile that makes dconf read the system's keyfiles and the empty folder `/etc/dconf/db/local.d` (on Xfce no package has a keyfile, and without the folder every program would report a missing database), the skeleton of new homes with its mimeapps defaults, `.desktop` shadows, the files of the input method, the per-user step runner and its `Xsession.d` snippet (4.3), the adoption tables. Found by the 2c survey and given to this package on 22/12/2026: the programs that migrations put into `/usr/local`, where a package may not ship files, now in `/usr/libexec/caramos/`; the services CaramOS switches off (4.2, G); Firefox's `policies.json`, merged into whatever is there and never shipped as a file, because caramos-business writes the same one; Mint's `mint-remove-application`, diverted (ticket H-1273); the three Nemo actions both editions have. The shadows go into the folder each session reads first: `/usr/share/cinnamon/applications`, `/usr/share/cinnamon2d/applications` and `/usr/share/xfce4/applications`. The Lotus apt source and key that hook 0150 writes and no package owns today, at the same paths (`/etc/apt/sources.list.d/fcitx5-lotus.list`, `/etc/apt/keyrings/fcitx5-lotus.gpg`), so they are adopted by checksum like other `/etc` files (4.5): a second Lotus source with a different `Signed-By` makes apt refuse every `apt update`. On a converted machine it takes the two files over from `caramos-convert` (`Replaces: caramos-convert`, 4.6). The PPA source `/etc/apt/sources.list.d/caramos-ppa.sources` and the PPA keyring are not here: caramos-ota already ships both (`packages/caramos-ota/debian/install`) and keeps them. It `Depends: caramos-ota (>= H_seed)` itself, not only through the meta, because its postinst calls a caramos-ota helper (4.1.2); so dpkg configures caramos-ota first. |
| `caramos-settings-cinnamon` | Cinnamon defaults: keys in the gschema override and one dconf keyfile for the shortcuts (4.2, C), `settings-override.json` for xlets (22/12/2026: nothing needs a folder `/usr/share/caramos/cinnamon/`). Each Cinnamon session reads its own directories, which `60x11-common_xdg_path` derives from `$DESKTOP_SESSION`: `/etc/xdg/xdg-cinnamon` and `/usr/share/cinnamon` for `cinnamon`, `/etc/xdg/xdg-cinnamon2d` and `/usr/share/cinnamon2d` for `cinnamon2d` ("Software Rendering"). CaramOS's files for these directories go into both pairs. `/etc/xdg/xdg-cinnamon*` stay real directories: migrations already created them on 1.x machines, with autostart overrides inside (the 1.5.4 Cinnamon ISO has `xdg-cinnamon/autostart/`), and dpkg cannot replace a directory with a symlink. The package ships its autostart overrides inside them as conffiles, adopted by checksum like other `/etc` files (4.5). `.desktop` shadows go into `/usr/share/cinnamon/applications/` and `/usr/share/cinnamon2d/applications/`, which do not exist today (checked on the same ISO). CaramOS-owned applets: Cinnamenu and the Task17 spices that hook 0170 downloads today, pinned to a tested commit and vendored. Changed 22/12/2026 (2d plan): that is Cinnamenu, at the path and uuid it has today, Weather and Blur Overview. The dynamic wallpaper extension is not on the new ISO (66 MB to download again with every CaramOS release, and its pictures have no licence note); machines that have it keep it. The three Nemo actions of Task17 are used on both editions and ship in `caramos-settings-common`. The spices' translations go to `/usr/share/locale` under a domain of CaramOS's own: Cinnamon binds the domain named after an applet's uuid to `~/.local/share/locale` for every applet, also for one installed system-wide (`appletManager.js`), so catalogs in `/usr/share/locale` under the uuid alone would leave the Start menu in English. The About window, the keyboard settings and the "Remove '…'" line of an applet's menu, which are Cinnamon's own, look in the home folder only: `/etc/skel` has three links to `/usr/share/locale` for them, the Vietnamese catalogs of Cinnamenu, Weather and Blur Overview. The remaining Cinnamon code patches (4.4). |
| `caramos-settings-xfce` | Xfce defaults under `/usr/share/caramos/xfce/`: xfconf channels, panel, Whisker, Docklike, login entries, Nemo as the file manager (corrected 22/12/2026: CaramOS has no Thunar actions of its own, it only keeps Thunar out of the menu). A new Xsession.d snippet, `62caramos-xfce-defaults`, puts that directory before Mint's in `XDG_CONFIG_DIRS`. Today's defaults directory `/etc/xdg/caramos-xfce` is not reused: it is a real directory on every Xfce machine, written by the overlay and by migrations and owned by no package. dpkg cannot turn a directory into a symlink: it would keep the directory and exit 0, and the symlink would be missing without a word (22/12/2026, 4.2). The handover deletes its files that have a known checksum. Changed 22/12/2026 (2d plan): where `/etc/xdg/caramos-xfce` still exists, it stays ahead of the package directory. After the handover it holds only files whose content is not in the checksum table (4.5): those a person edited. xfconfd takes each value from the first directory that has it, so with the package directory first, a lab administrator's edited file would stay on the disk and silently stop working. The other side of it: a CaramOS file that the table does not know would be kept in the same way and would beat the package for good, so the Xfce ISOs (1.4.0 to 1.5.4) are read into the table before the handover reaches Xfce machines. From 1.6.0 on, caramos-ota ships one file there (`caramos-order.menu`), so the directory exists on every machine, which changes nothing else. `62` puts both directories in order by itself, so `61caramos-xfce` is not shipped any more. Mint's `/etc/xdg/xdg-xfce` stays later in the chain. |
| `caramos-branding` | Plymouth, GRUB name and theme, wallpapers, logos with Mint's adjustments file for them (`/usr/share/linuxmint/adjustments/20-caramos.overwrite`), the greeter's css. Identity: see 4.1.1. From phase 2 it `Depends: caramos-ota (>= H_seed)`, because its postinst runs caramos-ota's identity writer (4.1.1). It also `Depends: caramos-settings-common` (22/12/2026), so that dpkg configures that package first: its postinst seeds the migration ledger only while there is no `/etc/caramos-release` (4.1.2), and the identity writer writes that file. Reproduced: with branding first, a new system never gets a ledger. |
| `caramos-artwork` (own source package `packages/caramos-artwork`, 22/12/2026) | What hooks 0100 and 0170 download from GitHub today and both editions use: the Tela icons, Be Vietnam Pro, Bibata 2.0.6 under a name of its own (`mint-cursor-themes` owns `Bibata-Modern-Classic` with another drawing), and the theme `Cinnamon-Delight`, one copy for both editions. Pictures only, vendored from pinned commits, no script of its own; `caramos-branding` depends on it. A source of its own, because these are more than 46,000 small files: dpkg took about 40 seconds to unpack them on a busy machine with a fast disk, and in `caramos-branding` every release would write them again on every machine. Its version therefore names its content and goes up only when that changes; it is not stamped `~test`, and it is uploaded before `caramos-desktop` when it changed. |

**4.1.1 Identity files.** Checked in the rootfs of the released 1.5.4 Xfce ISO:
- `/etc/os-release` is base-files' symlink to `/usr/lib/os-release`, a plain base-files file.
- `/etc/lsb-release`, `/etc/issue` and `/etc/issue.net` are base-files **conffiles**.
- `/etc/linuxmint/info` is a conffile of `mint-info-<edition>`.
- `GRUB_DISTRIBUTOR` lives in `/etc/default/grub.d/50_linuxmint.cfg`, a conffile of `ubuntu-system-adjustments`.

Hook 0200 and caramos-ota (`version_metadata.py`, at every update) write CaramOS content into all of them; for os-release they write through the symlink into `/usr/lib/os-release`. So on every 1.x machine these packages' files are modified, and the version in them changes with each release, so a static package cannot own their content.

The design:
- **Diversions.** `caramos-branding` diverts `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net` and `/etc/linuxmint/info` (conffiles included, the way config-package-dev displaces files), and each path becomes a symlink to `/etc/caramos/identity/<name>`. Corrected 22/12/2026: the diversions are made when the package is configured, each link is put in place by a rename, and the package ships no file at those paths; dpkg keeps no script of a package that dies in its preinst, so a diversion made there could stay for ever.
- **The targets exist before the links.** The preinst of `caramos-branding` creates `/etc/caramos/identity/*` from the current content of each file; at configure time the links are made, and the postinst then refreshes the targets by running caramos-ota's identity writer (below). No identity path ever points at a missing file, even when the power is cut in the middle of the install. Where a source is missing or empty (an administrator deleted `/etc/issue.net`, somebody deleted `/etc/caramos`), the preinst takes Mint's original beside it, else a line of its own, and goes on: installing the package is what repairs it, so it must not fail there (22/12/2026). Otherwise a fresh install, a conversion or an ISO build would have no OS name until caramos-ota wrote one, and `lsb_release`, `add-apt-repository`, mintupgrade, Driver Manager and the installer all read these files.
- **Content.** caramos-ota's identity writer (H_seed) is the only code that writes the CaramOS content: it knows the release number and Mint's fields (below). It has two modes, chosen by whether `caramos-branding`'s diversions exist (review round 5):
  - **Without the diversions** (a 1.x machine before the handover): it writes as today, through base-files' `/etc/os-release` symlink into `/usr/lib/os-release`, and into the other four files. It never replaces that symlink with a file. caramos-ota 1.7.0 reaches every 1.x machine long before the handover (section 6), so this mode keeps their `os-release`, `lsb-release` and `issue` at the release they run.
  - **With the diversions** (built from packages, converted, handed over): it writes `/etc/caramos/identity/*` atomically (temporary file + rename), never through a symlink.

  The content keeps `ID_LIKE`, `UBUNTU_CODENAME`, and Mint's `CODENAME`/`EDITION`, so mintupgrade and mintsources keep working.
- **`caramos-branding` depends on caramos-ota.** Its postinst runs that writer, so from phase 2 it `Depends: caramos-ota (>= 1.7.0~)`, as `caramos-settings-common` does (4.1.2), and dpkg configures caramos-ota first, also on a Mint machine being converted. The floor comes with H_seed, not earlier: today no caramos-ota meets it, so the package could not be installed. TC-PKG-06 checks it.
- **Originals put back.** After diverting, the postinst puts pristine content back into each diverted original (`*.distrib`). `caramos-branding` carries reference copies for each supported Mint release and uses the one whose md5 equals what dpkg recorded (the package's md5sums, or its Conffiles entry). If none matches, it leaves the file and logs it. Without this, the next upgrade of base-files or mint-info finds a "modified" conffile, and a person running apt by hand gets a question.
- **Mint's fields** (`CODENAME`, `EDITION`, `RELEASE`) come from caramos-ota's own table (zena for noble; 2.0 adds resolute's), as `MINT_BASE_CODENAME` does today. They do not come from the diverted originals. CaramOS machines do not take Mint point upgrades on their own (Update Manager is hidden). When CaramOS moves machines to a new Mint point release, the same caramos-ota release updates the table.
- **mintsystem** 8.6.5 does not write `os-release` or `lsb-release` (checked), so it does not fight the diversions.
- **GRUB.** `caramos-branding` ships `/etc/default/grub.d/60_caramos.cfg` with `GRUB_DISTRIBUTOR="CaramOS"`, which is read after `50_linuxmint.cfg`. It restores `50_linuxmint.cfg` to its pristine content in the same way. The boot menu's theme of migration 20261005190000 (`/boot/grub/themes/caramos`, `60_caramos-theme.cfg`) is the package's too, at the same paths (22/12/2026: no document had an owner for it).
  - On 1.x machines nothing changes at boot: the value stays `CaramOS` (verified on UEFI + Secure Boot on 2026-10-05).
  - On a converted Mint machine, the bootloader id changes from Mint's at the next `grub-install`: `/EFI/caramos` and an NVRAM entry "CaramOS" appear, the same layout tested on fresh installs. QA tests this on converted UEFI machines.
- What the diversions mean for a later 22.3 → 27 upgrade is noted for 2.0 on the `caramos-2.0` branch.

**Other packages' files that CaramOS edits today (owner, 21/12).** Besides the identity files, every 1.x machine has four conffiles of other packages edited by CaramOS, and `/etc/default/grub`, which no package owns but grub writes through ucf ([research/file-owners.md](research/file-owners.md)). The rule:
- **The new ISO never edits them.** CaramOS's settings go into drop-in files (`*.conf.d/`, `/etc/default/grub.d/`) that sort after Mint's.
- **The handover installs the drop-in first, then puts the original back.** The postinst of the package that ships the drop-in does it, so the drop-in is already unpacked. The machine behaves the same, and apt stops asking about these files. The original goes back only when the file's checksum is a known CaramOS version (the tables of 4.5); a file the user edited stays as it is, with a log line. `/etc/default/grub` is the exception: only CaramOS's own line goes back (22/12/2026, last row).
- **The GRUB name stays CaramOS.** `GRUB_DISTRIBUTOR="CaramOS"` was verified on UEFI + Secure Boot (2026-10-05); `60_caramos.cfg` sorts after Mint's `50_linuxmint.cfg`, which is restored as above.

| Path (owner) | What CaramOS changes today | New ISO | Handover of a 1.x machine | Test |
|---|---|---|---|---|
| `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf` (mint-artwork, conffile) | hook 0100: `sed` of the wallpaper path (its theme names are not in the file any more) | nothing, and no drop-in. Corrected 22/12/2026: only lightdm-gtk-greeter reads that folder, and it is on neither edition, nor on Mint's ISOs. Both editions run slick-greeter, which reads one file, `/etc/lightdm/slick-greeter.conf`, and else its schema defaults: CaramOS sets those in `zz_caramos.gschema.override` and does not ship the file, which Mint's Login Window settings write | mint-artwork's original back (reference copy whose md5 equals dpkg's record, as above) | MS-18, ID-05, DEF-10 |
| `/etc/skel/.bashrc`, `/etc/skel/.profile` (bash, conffiles) | hook 0100: `sed` of the word `mint` to `caram` (and `mint@mint`) | nothing: the `sed` changes nothing on these two files (below), so no drop-in | nothing to put back | ID-05 |
| `/etc/systemd/zram-generator.conf` (systemd-zram-generator, conffile) | migration v1_0_3 (`enable_zram_default`): `[zram0]`, `zram-size = ram / 2`, `compression-algorithm = zstd`, `swap-priority = 100`; it also installs systemd-zram-generator | `caramos-settings-common` ships the same values in a drop-in, `/usr/lib/systemd/zram-generator.conf.d/00-caramos.conf` (the generator keeps the folder in `/etc` for the administrator; checked 22/12/2026 that a drop-in beats the main file, and that among drop-ins the last name wins, so with `00-` an administrator's own drop-in counts, with a name from `01-` on) and recommends systemd-zram-generator (not `Depends`, which would give zram back to whoever removed that package on 1.x; 23/12/2026). Because it beats a person's own main file too, the package switches its drop-in off where that file is neither the original nor CaramOS's, or was deleted: a link to `/dev/null` with the same name in `/etc/systemd/zram-generator.conf.d/`, removed with the package. So a person's own zram settings win (22/12/2026) | the drop-in, then the package's original back | MS-18, ID-05 |
| `/etc/default/grub` (no package; grub-pc writes it through ucf) | hook 0200: `sed` of `GRUB_DISTRIBUTOR` to `"CaramOS"`, one line; "Linux Mint" is not in the file | not edited; `GRUB_DISTRIBUTOR` comes from `caramos-branding`'s `60_caramos.cfg` | `60_caramos.cfg`, then Mint's line back in the place of CaramOS's, every other line untouched, on the first install only (22/12/2026). A whole copy would be wrong: the installer sets `GRUB_TIMEOUT=10` on dual-boot machines and keeps boot parameters typed at install time, and a person may have added more. On a machine with one system the file's md5 then equals ucf's record (`/var/lib/ucf/hashfile`) | ID-05, BOOT-05 |

Three more kinds of Mint files that CaramOS edits today are not conffiles (22/12/2026). `mint-artwork.gschema.override` (hook 0100) is no longer edited, `zz_caramos` wins over it. The ring logo `linuxmint-logo-ring-symbolic.svg` (hook 0100) goes through Mint's adjustments and comes back when the package is removed. And v1_0_2 rewrote "Linux Mint" to "CaramOS" in about 125 text files of Mint's own tools, which each Mint update undoes: CaramOS stops doing that, and hides the Welcome Screen from the menu instead; only System Reports keeps CaramOS's logo (4.4).

The skel row: Ubuntu noble's bash (5.2.21-2ubuntu4, checked 21/12 on a noble system) ships `.bashrc` and `.profile` without the word `mint`, so hook 0100's `sed` leaves them byte for byte as dpkg recorded them. ID-05 confirms it on the 1.x VMs (`dpkg --verify bash`); if a Mint build of bash ever carries the word, this row gets a drop-in like the others.

**4.1.2 caramos-ota on package-built systems.** Today caramos-ota refuses to run without `/etc/caramos-release` saying `NAME=CaramOS` and `CHANNEL=stable` (`release.py`). Without a ledger on a version above 1.0.12, it raises "migration ledger is missing on a post-legacy installation" (`ledger.py`). Only migrations create both today.

So when there is neither a ledger nor `/etc/caramos-release` (changed in the phase 2 plan review, round 1: a 1.0.x machine has a release file and no ledger, and caramos-ota's own legacy bootstrap handles it; seeding there would mark migrations it never ran as done and make the handover stop at its first step), the postinst of `caramos-settings-common` (not caramos-ota's, whose configure order relative to the meta is not fixed) calls a caramos-ota helper (present from H_seed) that:
- seeds `migrations.json` with every timestamp migration marked "superseded by package", and records in the ledger that it was seeded. The handover step reads that record to know a system was built from packages (4.5);
- then writes `/etc/caramos-release`. In this order a seed cut between the two writes is finished by running the postinst again (`dpkg --configure -a`): the helper sees its own seeded ledger and writes the missing release file.

`caramos-settings-common` therefore `Depends: caramos-ota (>= H_seed)` (4.1).

**A complete removal forgets it all** (23/12/2026). On a computer that runs on packages, whether it was built from them or handed over from 1.x (4.5), `postrm purge` of caramos-ota deletes `/etc/caramos-release` and the handover's mark `/var/lib/caramos/handover-done` before it deletes the ledger. Without that, CaramOS installed again finds a release file and no ledger, is not seeded and runs every old migration. On a 1.x computer that was not handed over the release file stays, as today.

On package-built images `ota_bootstrap.sh` no longer runs migrations. The gates M4 and M5 include "`caramos-ota --check` succeeds and the Update Center opens".

**Unchanged:**
- `caramos-ota` itself (Update Center, notifier, timers, system updates). It stays its own source package and keeps being the version carrier (`PRODUCT_VERSION` bumped every release). It never depends on `caramos-desktop`.
- The App Center (GitHub Release).
- The rebuilt third-party packages (`+caramosN`) (owner, 21/12): no APT pin for the PPA, as today. The PPA and Ubuntu's archive both have the default priority 500, so a newer Ubuntu version wins, which is usually a security fix. Mint's repository is different: mintsystem installs `/etc/apt/preferences.d/official-package-repositories.pref`, which pins `o=linuxmint,c=upstream` at 700 ([research/distro-research.md](research/distro-research.md), 1.1.1 and 2.5), so a package in that component comes from Mint even when the PPA's version is higher (review round 5). A CI check raises an alert so CaramOS rebuilds on top of the winning version in time. The rule follows Mint's pins. Only Mint's `upstream` is pinned, at 700, so a package there wins even with a lower version: the alert fires as soon as that component carries one of the rebuilt package's binaries. Mint's other components (`main`, `import`, `backport`) are not pinned and sit at 500 like Ubuntu and the PPA, so they win only with a higher version: the alert fires on a version above the base, as for Ubuntu. This section used to say the alert fires as soon as Mint's repository has the package at all, for the whole repository; the rule is narrower because only `upstream` is pinned (phase 2 item 8, 21/12). A version in noble-proposed is printed for information and never alerts, because machines do not take packages from it. The daily alert covers opensc, xfdesktop4 and Veyon (`.github/workflows/rebuild-alerts.yml`, `tools/qa/rebuild_alerts.py`); fcitx5 keeps its own weekly one (`fcitx5-ubuntu.yml`). Checked on 21/12/2026: neither noble nor Mint carries fastfetch, captdriver or xfce4-docklike-plugin, so these three need no alert yet ([research/rebuild-alerts.md](research/rebuild-alerts.md)). `veyon-upstream.yml` and `captdriver-upstream.yml` watch their own upstream projects, not Ubuntu or Mint.

**4.1.3 Delivery.** OTA updates today are caramos-ota upgrades plus the packages in `OWN_APPS` (`own_apps.py`): caramos-business, caramos-ky-so, the Xfce plugin and xfdesktop4. The other packages CaramOS rebuilds on the PPA (fcitx5 +caramos, Veyon, opensc, captdriver, fastfetch...) are left to the migrations that need them and to background system updates (the comment above `OWN_APPS`).

From H_seed, the OTA path upgrades **every installed package whose newer candidate comes from the CaramOS PPA**, instead of the fixed list: the metas and settings packages, today's own apps and the rebuilt third-party packages. As today, it never installs a package that is not there, skips held packages, and a failure never fails the check. What a power cut left unfinished is repaired first (22/12/2026, "CaramOS packages left unfinished" below). So a release of the packages reaches package-built and converted machines through the OTA path, with its rollout (A12), from the first package-built ISO on. Background system updates are not used for this: they can be off, and they run with `--no-remove`. Without this change the rebuilt packages would lose every way to update once migrations stop and system updates leave PPA packages alone (below).

Facts from the code that shape this:
- **caramos-ota updates itself at every daily check** (`self_update_ota_if_needed`) and upgrades the PPA packages in the same check. So the rollout (A12) has to gate both, by version; holding back a caramos-ota version is not otherwise possible.
- **The rollout never locks out caramos-ota's own fixes for long.** If the gate had a bug that always answered "wait", no machine could receive the fix for it. So 100% means no check at all, and an error in the part of the gate that runs on the machine (computing the bucket, reading or writing the gate's state file) lets caramos-ota's self-update through at once (fail open). The other gated updates and the handover wait instead (4.5). An answer from the server that cannot be used is not such an error: it follows the next rule (review round 5). A stop is stronger than a local error (22/12/2026): when the server answers 0%, the self-update waits even if the bucket or the state file is broken. That locks out no fix, because a fix is another release, with an answer of its own.
- **Without a usable answer, a machine waits, but not forever** (my call). Every gated update (caramos-ota's self-update, the PPA packages, the handover) follows the rollout server's answer for that release. For the handover, that release is always the handover release H_handover (4.5), never the release that carries the step (review round 5). "No usable answer" means a network error, an HTTP status other than 200, or a body that cannot be read or does not have the expected form; a half-broken landing (an HTML error page sent with 200, a failed D1 query) is one. Then the machine uses the last answer it got, or waits with `rollout-unreachable` if it never got one. It goes ahead without an answer once 14 days have passed since the first request that got no usable answer after the last usable one (changed 22/12/2026: the 14 days used to start when the machine first saw the release, so any rollout older than that would have opened to every machine on the first day the landing was down). The time a machine is switched off before that first failed request does not count: a school lab that comes back after a long holiday does not jump ahead because its first request fails. caramos-ota's self-update counts these 14 days across releases (22/12/2026): Launchpad keeps only the newest caramos-ota, so if each release started the count again, a machine that cannot reach the site would never update while releases come less than 14 days apart, and a bug in the request itself could never be fixed. The count ends with a usable answer, or when caramos-ota is up to date. The PPA packages of a release go in with a self-update that went ahead this way. The handover counts for its own release only, so it always waits its full 14 days. One exception: a release whose last answer was 0% stays stopped on that machine until it hears another answer for that release, or another release comes (22/12/2026). Treating an unreachable server as "go" would turn a 5% stage into 100% on the day the landing is down; waiting forever would lock out fixes. So at worst, a gate that can never read the server delays caramos-ota's fixes by 14 days.
- **One percentage per CaramOS release** (my call). The percentage belongs to a CaramOS release (`x.y.z.n`) and gates every CaramOS package of that release together, so a settings package at 25% cannot pull, through its `Depends`, a caramos-ota that is at 5%. Launchpad keeps only the newest version of a package, so a machine outside the bucket stays on what it has. A release without a row on `/quan-tri` is at 100% (owner, 21/12): the server answers 100 for it, which is a normal answer, not a missing one. Only handover releases are phased. Where the percentages live: 4.10.
  - **The handover stays phased inside later releases** (review round 5). Every caramos-ota after the handover release carries the handover step, and Launchpad keeps only the newest version. So a hotfix sent while the handover is at 5% reaches every machine, and the handover with it. That is why the handover step checks the row of H_handover, never the row of the release that carries it: the hotfix's own content reaches every machine at 100%, as the owner decided, and the handover inside it stays phased until H_handover's row says 100%. TC-HO-30.
- **Which packages belong to a release** (my call, phase 4a). The version script (4.9) records, in each release's caramos-ota, the version every PPA package has in that release. The OTA path upgrades a PPA package only up to the version that the installed caramos-ota lists. It reads the list after caramos-ota has updated itself, so a release's packages land in the same check as its caramos-ota, and a machine outside the bucket, which keeps its caramos-ota, keeps their old versions too. The percentage thus gates them through the self-update. A package that changes alone (caramos-business, a rebuilt Veyon) ships with a caramos-ota hotfix release `x.y.z.n` that lists it, the way fixes ship today (AGENTS.md). The six packages of `caramos-desktop` take the release number itself (4.9), so the list names them as "with this release": allowed up to the version of the installed caramos-ota package, which fits test builds too (22/12/2026). Before it installs, the OTA path simulates the apt transaction. It refuses one that would bring in caramos-ota, or a PPA package above the list, through `Depends`, and one that would remove a package the list does not name as removable (22/12/2026). The list also names the release it was written for, and a caramos-ota whose list is of another release is not built (23/12/2026). For the packages of `caramos-desktop` the limit is the release number of the installed caramos-ota, whatever the Debian revision.
- **Background system updates bypass the OTA path for some PPA packages.** They protect only caramos-ota, caramos-app-center (`PROTECTED_NAMES` in `system_update_plan.py`) and the NVIDIA driver packages (`PROTECTED_PATTERNS`) today, so they also upgrade the other PPA packages. This is changed to exclude every package whose candidate comes from the CaramOS PPA, so nothing from the PPA bypasses the rollout; the OTA path above takes them all. An Ubuntu or Mint upgrade that would pull a PPA package in through its dependencies waits too (22/12/2026). It waits only for a PPA package that is installed and would change. One that is not on the machine yet does not hold it back and is installed with it: the OTA path never installs a new package, so the wait would never end, not even for an Ubuntu security fix (22/12/2026).
- **CaramOS packages left unfinished** (22/12/2026). The `caramos-desktop` packages depend on each other with `(= version)`, and dpkg unpacks them in one run. A power cut in the middle leaves some new and some old, and the one it was unpacking half-installed (`iHR`), perhaps with one of its files under `/etc` only there under a temporary name (4.5). apt then refuses every install on the machine, caramos-ota's own update included, and `dpkg --configure -a` does not repair it. After a cut between two packages dpkg even calls each of them installed; only `apt-get check` shows the fault (tried with noble's apt and dpkg). Four rules:
  - **Whatever state the other packages are in, those that caramos-ota itself depends on too, caramos-ota can install a newer caramos-ota.** Every other repair can be sent afterwards; that one cannot. When apt refuses, caramos-ota downloads its new version with apt, which checks it against the PPA's signed lists, and installs that one file with dpkg. A broken package that the installed caramos-ota needs too does not stop it (`--force-depends`): the version that is running lives with it. This matters because Ubuntu updates `systemd`, `python3` or `pkexec` often, and a power cut there is more likely than one in CaramOS's own packages. For the same reason caramos-ota's `Depends` stay as they are from 1.7.0 on: a new dependency is the one thing the running version cannot vouch for, and in such a state neither apt nor dpkg brings it along. What a later version needs besides goes into `Recommends`, and caramos-ota works without it. Only its turn in a rollout, a stop, or a hold on caramos-ota itself (`apt-mark hold`) keep it back.
  - **Each check repairs the set, not one package.** It looks at dpkg's states and at `apt-get check`, then runs `apt-get --fix-broken install`, first with the files apt has already downloaded, so it also works without network. A package that dpkg calls half-installed while every dependency is met (one that stands alone, or a fresh install cut short) is installed again with `--reinstall`: when the PPA offers the recorded version, `apt-get install` calls it "already the newest version" and does nothing. The set does not wait for its turn and the landing is not asked, also when the release is stopped: the machine had already begun with it, and the old version is no longer on the PPA.
  - **The repair has limits.** It is simulated first. It removes nothing, does not change caramos-ota or the App Center, goes no further than the list, and brings in from Ubuntu or Mint only what CaramOS's packages depend on. It changes nothing outside the PPA while someone else's package is broken too, and does not run while another program uses apt. When it would take more, nothing is changed, and the log says why.
  - **When the PPA has moved on past the list,** the set goes in together with caramos-ota's next version, all of it named in one command, and then the self-update does not wait for its turn, except at 0%. That is the price of a stop on such a machine: apt refuses everything else as well, security updates included, until the fixed release is there.

  One thing cannot be held: a half-installed package that stands alone (caramos-business) takes the PPA's newer version along with any install, also when that version belongs to a stopped release.

  The App Center, which is on no PPA, is installed again from its signed release, with dpkg, before the set: half-installed, it stops apt for everything too. A package that is unpacked or whose script failed (`iU`, `iF`) is finished by `dpkg --configure -a`; when that keeps failing, it takes a newer listed version like any upgrade, which is how a release repairs its own broken script. TC-OTA-12.
- **New default apps.** Upgrading an installed meta through apt installs the `Recommends` that are new in that version, never ones the user removed. That is how a new default app reaches existing machines. A recommended app that a 1.x machine never had, and that is not new in that version, is not installed by the handover (`--no-install-recommends`, 4.5); the golden-state allowlist names such apps.

**4.1.4 Files that caramos-ota ships today** (`Xsession.d` 85, 90 and 96, `zz_caramos-ota.gschema.override`, `/usr/share/caramos-ota/xfce`, the apt source and keyring of the PPA...) stay in caramos-ota during 1.x and keep working exactly as today, on every machine. Every 1.x machine has caramos-ota: the meta depends on it and it is marked manually installed. So they remain the one copy, and the packages do not duplicate them. They do real work at every login: `96caramos-login-actions` drains the per-user queue and unlocks the keyring after LightDM's automatic login (Zalo, Lark and the browsers keep their sign-in; the lab keyring fix), `96caramos-cinnamon-effects` turns off Cinnamon's animations on machines without a graphics driver, and the 85 scripts give Nemo its "New ▸ Folder" menu and stronger desktop labels and Firefox its touchscreen support (H-1264). The gschema override needs no change: `zz_caramos` sorts after `zz_caramos-ota` and wins. They move, with `Breaks/Replaces`, only in 2.0. During 1.x no file path may be shipped by both caramos-ota and a `caramos-desktop` package; a CI check compares the file lists. The same goes for command names: `caramos-restore-look` is caramos-ota's Xfce "Restore CaramOS Look" (4.3).

### 4.2 Mechanism per kind of change

| Kind (inventory letter) | Mechanism |
|---|---|
| A: new file CaramOS owns | Ship it in a package. Defaults go under `/usr/share/caramos/...`. Where Mint or a tool needs a path in `/etc`, ship a symlink there: dpkg does not treat a symlink as a conffile (the same pattern mint-artwork uses for `/etc/xdg/xdg-xfce`). Real conffiles under `/etc` are kept for drop-ins a person may edit on purpose. A path that may already exist on old machines as a real directory is never shipped as a symlink: dpkg cannot replace a directory with a symlink. It does not fail either (corrected 22/12/2026, tried): it keeps the directory and exits 0, so the symlink would be missing without a word. Use a new path earlier in the search order instead (see `caramos-settings-xfce`). Nothing goes into `/usr/local`, where a package may not ship files (22/12/2026); helper programs go to `/usr/libexec/caramos/`. The greeter's css, which GTK reads only from the home of the greeter's account, is in `/usr/share/caramos/greeter/`, and a `tmpfiles.d` file makes the link there, so dpkg owns nothing in that home (22/12/2026). Every maintainer script uses `$DPKG_ROOT` for its paths, so the fakeroot harness (A6) can run it. |
| B: other packages' files | In order of preference: (1) a shadow in an earlier XDG directory, or a drop-in; (2) Mint adjustments `.overwrite` / `.menu`, for logos, sounds and `.desktop` tweaks (mintsystem re-applies them at boot and on its triggers; its triggers do not cover `/usr/share/icons`, so `caramos-branding`, which ships the logos, adds a trigger interest there and re-runs the adjustments when an icon theme updates). An `.overwrite` file of ours must repeat Mint's destination patterns character by character: Mint's tool lets the last file win only for the same text, and between two texts that match one file the first wins (tried 22/12/2026; until now Mint's logo has replaced CaramOS's `start-here` icon at the first boot of every machine); (3) our own applet instead of patching Mint's; (4) last resort for code: `dpkg-divert` plus a file trigger that re-applies the patch to the `.real` file, falls back to the untouched file if the patch no longer applies, and logs that to the journal. In-place edits outside dpkg's knowledge are not allowed any more. |
| C: system-wide defaults | The gschema override, named `zz_` so it sorts after `mint-artwork.gschema.override` and today's `zz_caramos-ota` (checked). Never `gsettings set` for a default. Today the dconf system database is also used (`/etc/dconf/db/local.d/00-03`, profile `system-db:local`), and its values beat any gschema override. Keys that have a schema move into the override. Keys a gschema override cannot set stay in the system dconf database. These are the custom keybindings at relocatable paths (`custom-keybindings/custom0..2`: the screenshot keys and the clipboard key, checked) and paths without a schema. They are all Cinnamon's, so `caramos-settings-cinnamon` ships them as one new keyfile, `/etc/dconf/db/local.d/01-caramos-shortcuts`: a fresh conffile, nothing to adopt. The name was `50-caramos-*` until 22/12/2026; dconf takes the last file name, so a `50-` file would silently beat a `02-` or `03-` file that an administrator edited. The handover removes the old `00-03` keyfiles that have a known checksum; a user-edited one stays, is logged and keeps winning. The compiled database is rebuilt with `dconf update` only when no graphical session is open, because Cinnamon crashes when it runs inside a session. That happens inside the handover, which runs at start-up (4.5), or through the existing `caramos-ota-dconf-update.service` flag at the next start. A postinst never runs it inside a session. |
| D/E: per-user, existing accounts | The per-user step runner (4.3). |
| F: install/remove packages | Meta package `Depends`. Removals: see 4.6. |
| G: services and timers | Units shipped in packages and enabled when the package is first configured, with `deb-systemd-helper`; they start at the next boot (22/12/2026: `dh_installsystemd`'s snippets look at the running system without `$DPKG_ROOT`). **Units of other packages that CaramOS switches off** (22/12/2026; no document had them, and without this an ISO built from packages would start them again): `cups-browsed`, `kerneloops`, `fwupd-refresh.timer`, and on Xfce `ModemManager`. `caramos-settings-common` switches them off once, at its first configuration on a system that was built from packages (the seeded ledger, 4.1.2), and on again when it is removed. On a handed-over machine it touches none: the migrations did it, and a person may have switched one on since. |
| H: one-time data fixes | A runner step, or a postinst gated by `dpkg --compare-versions "$2" lt X`. |
| I: build-time only | Stays in the ISO build (4.7). |
| J: obsolete | Dropped (28 rows, listed in the inventory). |

### 4.3 Per-user step runner

Today 42 migrations write per-user state: panel layout, applet values, shortcuts, xfconf, the Fcitx profile, launchers, mimeapps. A system default never reaches a user who already has a value. The runner handles that:

- **Steps** live in `/usr/share/caramos/user-steps/NNNN-name`. Each is idempotent and guarded: it changes a value only while that value still equals an old CaramOS default, so a user's own choice wins.
- **The "old CaramOS default" lists are generated, not hand-written.** A script collects every value a timestamp migration or an old ISO set for that key, from the same sources as the adoption tables (4.5).
- **It runs from its own `Xsession.d` snippet,** `97caramos-user-steps` in `caramos-settings-common`, at every login, as the user, before Cinnamon or the Xfce panel starts. `deferred.py` explains why: rebuilding a live panel breaks it. XDG autostart runs too late, so it is not used. It comes after caramos-ota's `96caramos-login-actions`, so this user's queue is always drained first. It cannot live inside 96: that hook acts only after an automatic login or when something is queued, and the runner has to look at every login. The snippet compares, in shell, the highest step number in the steps folder with the user's stamp, a small file, so an up-to-date login does not start Python (A7).
- **It never runs `dconf update` in a session.**
- **It waits while it cannot know who is who** (22/12/2026). When the packages are there but the handover has not finished (no `accounts.json`, no done marker, no seeded ledger), or `accounts.json` cannot be read, an account without a stamp is left alone: no step runs and no stamp is written. Otherwise an old account would be stamped as a new one.
- **Progress** is recorded in `~/.local/state/caramos/user-steps`, owned by the user.
- **Nothing is written into a home folder as root.** Writing in a user's folder as root is unsafe (links planted by the user), and an encrypted home is not even mounted while its owner is logged out. All per-user work runs as the user, at login.
- **Accounts that already exist at the handover:** the handover records their uids in `/var/lib/caramos/accounts.json`, outside every home, with the mode `handover`. At each such account's next login, 96 has already drained that user's queue (`QUEUE_DIR`; `deferred.py` requires those entries to run as the user before the desktop starts). The runner then sets the account's stamp to the baseline step, because everything the timestamp migrations did is already in that account, and runs the steps after it.
- **New accounts:** a uid that is not in that file and has no stamp is stamped at the latest step on its first login, because it already gets the new defaults. This covers fresh installs and accounts made later. One exception: if the home already holds CaramOS state from before the handover (`~/.config/dconf/user` or `~/.local/state/caramos/login-actions.json` dated before the done marker `/var/lib/caramos/handover-done`), the account is treated as existing at the handover. Only the date counts, not the presence: at a new account's first login, caramos-ota's 96 hooks run just before the runner and may create these files themselves (`96caramos-cinnamon-effects` writes dconf on machines without a graphics driver). On a system built from packages or converted, the date of the seeding record (4.1.2) is used instead, and on a converted one such an account gets the conversion mode. Network accounts (SSSD, LDAP) are not in `/etc/passwd`, so the handover cannot list them, but at login their home is there to look at.
- **The stamp** lives in `~/.local/state/caramos/user-steps`, written by the user's own process. Note: `login-actions.json` of `deferred.py` is also inside the home (`~/.local/state/caramos/`), so it cannot tell an unmounted encrypted home apart from a new one; the uid list can.
- **Sessions:** the runner works in X11 sessions of Cinnamon (incl. cinnamon2d) and Xfce, where `Xsession.d` runs. On a machine with both desktops installed, each account runs the steps of the desktop it logs into. Wayland sessions are out of scope for 1.x (CaramOS does not ship one).
- **Conversion mode:** the conversion records the uids that exist on the Mint machine in the same file, with the mode `converted`. At each such account's first login after the conversion, the runner (as the user) does three things:
  1. It copies the account's settings to `~/.local/share/caramos/before-caramos/`: the account's own dconf values (a plain `dconf dump /` also prints the system database's, and loading those back would pin CaramOS's defaults, so the dump runs with a profile that holds only `user-db:user`; 22/12/2026), the xfconf channel files, and the two folders that hold panel items outside dconf and xfconf, `~/.config/cinnamon/spices/` (applet settings, including the apps pinned to the taskbar) and `~/.config/xfce4/panel/` (Whisker and launcher settings).
  2. It applies the look by resetting, for that account, every key and xfconf channel CaramOS sets a default for, and by moving those two folders aside, so the account picks up CaramOS's defaults. Without the move, Cinnamon reuses an applet's old settings file when the applet and its instance number match, and the panel keeps Mint's pinned apps. Documents and app data are not touched.
  3. It stamps the account at the latest step.

  Which conversion an account has been through is decided by an id, never by file times: `accounts.json` carries a random `id`, a finished conversion writes it into the stamp, and the saved copy holds it too. A stamp or a copy with another id (a `/home` kept from an earlier CaramOS) does not count, and an old copy is kept under another name. With times, a clock that runs behind would convert the account again at every login. The conversion writes `accounts.json` before the CaramOS packages are configured, so no account can log in unlisted (22/12/2026).

  `caramos-restore-mint-look`, a command now and later a button in Looks, loads that copy back at the next login, folders included. (The name `caramos-restore-look` is taken: it is caramos-ota's Xfce "Restore CaramOS Look", which does the opposite.)
- **The new look on 1.x machines:** the runner never switches an existing CaramOS account to a new look, whether the ChromeOS-style 1.6.0 layout or any Looks pick. The owner decided on 15/12 that old machines are invited to the new look, not moved. The runner only fixes values, such as a broken panel item or a renamed launcher.
- **Lab enforcement:** CaramOS has no dconf locks today (checked: no `locks/` in the repo). A `caramos-lab-policy` package with locks is a possible later addition, not part of this work.

### 4.4 Cinnamon code patches

The 6 JS/Python changes to `cinnamon-common` (in seven files), and the Nemo and mintreport edits, are the most fragile part, and the part Mint 27 breaks. The ubiquity patches are not in this group: they only matter on the live medium, so they stay image-time steps (4.7).

**What is patched** (corrected 22/12/2026, checked against Mint's files by the 2d plan). `caramos-settings-cinnamon` patches seven files of `cinnamon-common` and Nemo's `change-background.nemo_action`, which only shows in a Cinnamon session. The two files of the lunar calendar are patched together or not at all. There is no patch for the height of the tray's hover: Cinnamon's own tray buttons already fill the panel (the 6.6.4 of the 1.5.4 ISO too, not only from 6.6.9), and what caramos-ota "repaired" there was a change that hook 0170 had made. That hook also limited tray icons to 16 px; the first Cinnamon update has always undone it, and the new ISO does not have it. mintreport is on both editions, so its two patches ship in `caramos-settings-common`. `caramos-settings-xfce` uses the same mechanism for three plugin files of the Xfce panel (`X-XFCE-Internal=true`), and hides gvfs's `goa.monitor`; `caramos-settings-cinnamon` hides `linuxmint.xml`, Mint's wallpaper list.

My call:
- Move what can move into CaramOS-owned applets or configuration.
- Keep the rest as divert + trigger in `caramos-settings-cinnamon`, with one patch file per Cinnamon series. The diverted original (`*.real`) holds Cinnamon's file; the trigger builds the patched file at the original path from it, and uses the untouched copy when the patch does not apply. Corrected after the 2b plan and its review (22/12/2026):
  - The trigger's interest is on the diverted name (`<path>.real`): dpkg does not fire one on a path that is diverted.
  - On a 1.x machine the file is already patched in place, so `*.real` is not Cinnamon's at first. The package takes the known older forms back to the bytes dpkg recorded, and patches those. A form it does not know stays as it is, the feature with it, until Cinnamon's next update or the handover's reinstall (4.5); until then a removal of the package gives back the patched file.
  - Changes that need each other (the two files of the lunar calendar) are applied together or not at all.
  - A package touches only what it diverts itself. Five paths carry a *local* diversion that migrations made; the package takes these over by name. An administrator's own diversion is left alone, with a log line.
  - Diversions, those of the identity files (4.1.1) included, are made when the package is configured, never in a preinst, and undone in the prerm and the postrm; a package never ships a file at a path it diverts. dpkg keeps no script of a package that dies in its preinst, so a diversion made there could stay for ever. The file at the original path is replaced by a rename only, and every file is synced to the disk before it gets its name, so a power cut at any moment leaves it readable. A diverted file that a cut left empty or damaged all the same is never copied over the one in use; the owner's next update brings a good one.
- A check applies every patch to the Cinnamon version in Mint's current repository and reports any patch that no longer applies. Today the patches skip silently. Changed (owner decision 21/12): it runs once a day from `main`'s `.github/workflows/cinnamon-patches.yml`, not in PR CI, and opens an issue when a patch no longer applies (a failed download turns the run red without an issue); the release steps check its latest run before each upload (section 8).
- **Who patches on which machine** (22/12/2026). On a 1.x machine caramos-ota's own trigger (`cinnamon_patches`) keeps making its seven changes to Mint's files. It makes none of them when `caramos-settings-cinnamon` diverts any file those seven changes touch, or when the machine runs on packages (a seeded ledger, 4.1.2, or the handover's done marker, 4.5). The first test covers a handover cut before its marker; the second covers a machine whose `caramos-settings-cinnamon` was removed, which must keep Mint's files (A4). So `caramos-settings-cinnamon` ships all seven changes at once.

Rebuilding Cinnamon as `+caramos` is not chosen. Every Mint point release would undo it unless pinned, and a pinned Cinnamon blocks Mint's own fixes.

### 4.5 Existing machines: handover from migrations to packages

**Before the handover.** Machines below H_handover keep today's path. caramos-ota updates itself, then runs the pending timestamp migrations in order, from any version back to 1.0.x.

**The handover step** is a timestamp migration. It is not marked `"unattended": "anytime"`. So an automatic update runs it at the next start, before the login screen, through the existing boot-update path: someone logged in → `IN_USE` → `leave_for_start`. No desktop is open while packages, dconf and panels change. A manual run from the Update Center runs it at once and asks for a restart.

**Download first.** The boot-update path downloads at start-up today (`BOOT_MINUTES = 15`, the unit waits up to 40 minutes), and `caramos-artwork`, which `caramos-branding` depends on, carries the icons, fonts and the theme (22/12/2026; about 6 MB to download, but more than 46,000 small files to unpack). So the daily check downloads the handover's packages while the machine is in use (`apt-get --download-only`, after the rollout and disk checks below), and the step at start-up installs from the cache only. If something is missing at start-up, the step returns pending with `not-downloaded`, never failed. A slow school network, or no network at start-up (the 1.0.16 lesson), never holds the login screen.

The step:
1. **Stops if already done.** It exits at once when the system was built from packages (its ledger says it was seeded, 4.1.2) or when its own done marker `/var/lib/caramos/handover-done` exists; step 5 writes that marker last. Whether `caramos-settings-common` is installed is not the test: a handover cut off after step 3 has the packages but not steps 4 and 5, and would then never remove the old dconf keyfiles (whose values beat the new defaults) or record the accounts. Steps 3 to 5 are all safe to run again, so an interrupted handover simply runs them again.
2. **Checks the rollout bucket (A12)** against the row of the handover release itself, H_handover: the CaramOS release that first ships the step, recorded as a constant `HANDOVER_RELEASE` in the handover migration when the step is added. It never uses the row of a later release that carries the step (4.1.3, review round 5). A handover that was stopped at 0% is fixed under a new number (22/12/2026): the fixed release sets `HANDOVER_RELEASE` to itself, so it gets its own 5% row and its own 14 days. Raising the old row again would leave out every machine that heard the 0% and can no longer reach the site. It also checks the free disk space (the OTA's existing `DISK` reason) **and the edition** (4.1), before apt runs. Outside the current percentage, or short of space, it returns **pending** with that reason. An edition that does not match fails with a clear log line and touches nothing.
3. **Installs `caramos-desktop-<edition>`** through the OTA's own apt path, with `--no-install-recommends`, so apps the user removed on purpose are not brought back. The settings packages adopt the files that migrations wrote:
   - **Outside `/etc`:** dpkg overwrites unowned files. The content is identical, so the user sees no change.
   - **Under `/etc`, known file:** the preinst renames a file whose checksum is in that file's list of known CaramOS versions to `<file>.caramos-adopt`. The postinst deletes it once the new file is in place. `postrm abort-install/abort-upgrade` renames it back, so an unpack that dpkg itself stops never leaves the file missing. After a power cut the file can be only at `<file>.caramos-adopt`, and `dpkg --configure -a` does not finish such a package: the repair of the whole set does (4.1.3), before the step runs again (22/12/2026).
   - **Under `/etc`, unknown checksum:** the user edited the file. It stays, a log line records it, and the new file goes to `.dpkg-dist`. Next to a dconf keyfile that copy would win, because dconf reads every file in the folder, so there it is moved to `/var/lib/caramos/set-aside/` (22/12/2026).
   - **Where the checksum lists come from:** every timestamp migration and every released ISO (1.0.x, 1.3.x, 1.4.0, 1.5.x, 1.6.x), plus 1.7.0's.
   - **The Lotus source** keeps its path and is adopted the same way (4.1), so the machine never has two Lotus sources.
   - **Other packages' files that CaramOS edited** (the table at the end of 4.1.1, owner 21/12): the drop-in is installed first, then the original goes back.
   - **Files of other packages that are still in an unknown patched form** (4.4): the step reinstalls their packages (`cinnamon-common`, `nemo-data`...), when the installed version is still offered or was downloaded with the rest. Otherwise the owner's next update brings the clean file (22/12/2026).
   - Then it marks the settings, branding and caramos-ota packages manually installed (4.1).
   - **A boot command that fails is not a failed handover** (22/12/2026). `caramos-branding` rebuilds the initrd and, on a converted machine, the boot menu, when it is configured. With a full `/boot` that fails. `update-initramfs` in a maintainer script normally leaves the work to a dpkg trigger, and there the failure would stop apt, and with it the step, on every such machine. So the package runs the commands directly, logs the cause (`/var/log/apt/term.log`, the journal) and stays configured; the old initrd and the old menu stay as they were, and the package's next version tries again. The rebuild after step 4 is treated the same way. The person sees nothing new, and the step counts as applied. A `/boot` with less than 32 MB free makes the step wait with `disk` before that.
4. **Removes leftover CaramOS files that the packages replace and no package owns**, when their checksum is known. These are the overlay's `99_caramos` gschema override, the files of `/etc/xdg/caramos-xfce`, and the old dconf keyfiles `00-03` (4.2, C). Only the paths of a separate list are removed, written and reviewed by hand (`leftovers.txt`); the checksum table alone never allows it, because it also holds files that must stay, such as `/etc/default/grub` (22/12/2026). Then it compiles the schemas and runs `dconf update`; at start-up no session is open. In a manual run with a session open, it leaves the dconf flag for the next start instead.
5. **Records the existing accounts** (4.3), then writes the done marker. It writes nothing in any home folder.

**A new "pending" outcome.** Today the runner has only "applied" and "failed". A failure stops automatic retries: the next automatic try returns `FAILED_BEFORE` (`auto_update.py`), and only a manual Update Center run tries again. The runner also writes the target version as soon as the plan finishes.

The runner gains a third outcome, **pending**:
- the migration is not marked applied;
- the release version is not bumped;
- the automatic update does not count it as a failure or notify the user;
- the next check runs it again;
- the migrations after it in the plan still run: a failure stops the plan, pending does not.

The handover returns pending, always with a reason code, for these cases:
- outside the rollout percentage;
- the rollout server gives no usable answer (4.1.3);
- the package is not yet Published on the PPA (Launchpad has published up to 14 h late, so this is real);
- the packages are not downloaded yet when the step runs at start-up;
- the PPA source is missing or disabled;
- a package that the handover's apt transaction would install or upgrade is held;
- apt is busy;
- overlayroot;
- disk short.

Several of these already exist as reasons why an automatic update waits (`auto_update.REASONS`: `overlayroot`, `disk`, `apt-busy`, `ota-busy`). The new codes are `rollout`, `rollout-unreachable`, `not-published`, `not-downloaded`, `ppa-disabled` and `held`. They are added to `auto_update.REASONS`, and a pending step ends the automatic try as `skipped` with its code: `stats.py` reports a reason only for a skipped try whose code is in that list, and a failed try only as `failed`. The statistics server must know the new codes before any machine sends them (4.10). When it is caramos-ota's self-update that waits, no automatic try runs, because the installed caramos-ota knows of no newer update. The gate keeps that wait in its own file, and `stats.py` reads it after the last automatic try, so a failed try is never hidden (22/12/2026).

When the rollout server gives no usable answer, the step follows the rule of every gated update (4.1.3): it uses the last answer it got for that release, or waits with `rollout-unreachable` if it never got one, and it goes ahead 14 days after the first request that got no usable answer since the last usable one, unless that last answer was 0% (22/12/2026). A machine that can never reach the CaramOS site still updates, and the emergency stop (0%) still reaches every machine that can.

**A step that waits at a start removes the start-up flag** (22/12/2026). That flag counts starts: three pending ones would end in "gave up", and every start would show the update screen. The next daily check decides again whether to leave the step for a start. For that it must first ask the step whether it is ready (rollout, disk, packages downloaded), so that a waiting machine records `rollout` and not `in-use`: phase 4b's work.

A manual "Update now" in the Update Center skips the bucket check (the person asked for it) but not the other checks. An explicit 0% still stops it. At 5% and 25% the button is seldom there (22/12/2026): the gate also holds back the caramos-ota that carries the step, so on a machine outside the percentage the Update Center says CaramOS is up to date. The button shows only where the new caramos-ota has already arrived, through a later hotfix or by hand. A volunteer who wants to go early runs `sudo apt install caramos-ota` first, then presses "Update now" (A14). "Failed" is kept for real errors.

**Migrations written until the handover is at 100%** land in the same PR as their package twin and are marked "superseded by package", so they never run on package-built machines or once the handover is done. From 1.7.0 on this window is real: new installs and converted machines run on packages while upgraded 1.x machines still take migrations (section 6). Those written after the handover step still run where it is pending, because such a machine is still on migrations. The runner honours the mark from caramos-ota 1.7.0 on, not only from the handover release, because package-built machines exist from 1.7.0 (22/12/2026). A migration that must run on every machine says so in the same field.

**What ships the handover.** The OTA-only release 1.7.0.n (H_handover), after 1.7.0 (owner, 20/12); no ISO is needed. Release order:
1. Upload `caramos-desktop` first.
2. Wait until it is Published on the PPA.
3. Only then upload the `caramos-ota` that carries the handover step.

This is the same rule as plugin-before-caramos-ota today. The whole sequence is first run on the test PPA (4.9).

**After the handover:**
- No new timestamp migrations are written.
- A migration covered by a package is marked "superseded by package", and the runner skips it on machines that have the package.
- Every dpkg call keeps `--force-confdef --force-confold`.
- Adoption never depends on answering a prompt.
- An interrupted handover is resumed by the repair of the whole set (4.1.3), and only then does the step re-run `apt-get install` of the meta. Corrected 22/12/2026: `dpkg --configure -a` and the meta's install alone do not finish what a power cut left half-installed; the meta then fails on it (tried with noble's apt and dpkg). It is safe to run again.

### 4.6 Plain Mint machines (conversion)

The conversion is one action, as the owner asked ("1 cái"): download and open one small `caramos-convert` package from the CaramOS site.

How the package does it:
- Its preinst refuses an unsupported release or edition (below) before anything is written: no PPA source, no key, no unit.
- It ships, as its own files, the four files apt needs before it can resolve the meta: the PPA source and keyring (the same bytes as caramos-ota's) and the Lotus source and key (the same bytes as `caramos-settings-common`'s), because `fcitx5-lotus` comes from the Lotus repository, not from the PPA.
- Its preinst moves aside any file already at those four paths and any other source for the Lotus repository that the user added, into `/var/lib/caramos/before-caramos/`. Its postrm puts them back if the install is cut off, or if the package is removed before the conversion is done. So dpkg asks nothing, and the machine never has two Lotus sources (4.1). A Lotus line in `/etc/apt/sources.list` itself makes the preinst refuse, naming the line.
- Its postinst cannot call apt, because dpkg holds the lock while it runs. So it only starts a one-shot systemd unit.
- The unit waits until apt and dpkg are free, checks the release and the edition (4.1) before it calls apt, then runs the conversion: it installs `caramos-desktop-<edition>` for the edition named in `/etc/linuxmint/info` and shows progress and the result to the logged-in user.
- A failure leaves plain Mint plus the PPA and Lotus sources; opening the package again retries.
- caramos-ota and `caramos-settings-common` take the four files over (`Replaces: caramos-convert`), and the conversion then purges `caramos-convert`; the files stay, owned by their new packages.
- **It ends by asking for a restart.** The new dconf keyfiles need `dconf update`, which must not run inside a session (Cinnamon crashes), so the conversion leaves caramos-ota's flag for the next start. The CaramOS look also reaches each existing account only at its next login (4.3).

Supported: every Mint 22.x (all on noble), Cinnamon and Xfce. Anything else is refused with a clear message: older Mint, LMDE, MATE, and Mint 27, which CaramOS 2.0 will support.

Mint 22.0, 22.1 and 22.2 run Cinnamon 6.2 and 6.4, checked in Mint's repositories (wilma 6.2.10, xia and zara 6.4.14, zena 6.6.9), while every CaramOS patch and test targets 22.3's Cinnamon 6.6. So on 22.0–22.2 the conversion first runs Mint's own point upgrade to 22.3: the same steps as Update Manager's "Upgrade to Linux Mint 22.3". Then it converts. This means a large download, and the user is told before confirming (my call). Every CaramOS machine is already on 22.3: CaramOS has been built from Mint 22.3 since the remaster began; 1.0.x only wrote the wrong codename. The packages set the defaults and the identity, and caramos-ota works at once (4.1.2). Accounts that already exist on the Mint machine also get the CaramOS look (owner, Q1: "có đổi chứ, cái chính là đổi mà"). Converting is the user's own choice, so this is not an overwritten choice in the sense of the anti-goals. At each existing account's first login after the conversion, the runner, as that user, first saves the account's Mint settings (its own dconf values, the Xfce channels and the panel-item folders listed in 4.3) to `~/.local/share/caramos/before-caramos/`, and only then applies the look, so the old look can be restored (my call). Root never writes into the homes (4.3).

**Removals (my call):**
- CaramOS never uses `Conflicts` against a package that `mint-meta-<edition>` depends on.
- It never lets the dist-upgrade simulation remove `mint-meta-<edition>`, because mintupgrade stops if it would.
- The ISO removes some Mint apps today: LibreOffice, Thunderbird, HexChat, Hypnotix, Rhythmbox, Drawing. That stays an image-time removal.
- On a converted Mint machine, the apps the user already has stay installed.

**The conversion must:**
- work on a Mint machine with other PPAs, Flatpaks and user customisations;
- refuse cleanly on a release or edition CaramOS does not support, changing nothing (`caramos-convert`'s preinst; the CaramOS packages' own preinst in 4.1 stays the last guard);
- leave mintupgrade, mintsources and Driver Manager working.

### 4.7 ISO build

The ISO build becomes:
1. Extract the Mint ISO.
2. Add a local repository made of the freshly built `.deb` files, and the Lotus source and key (the same files `caramos-settings-common` ships, which then adopts them), and the CaramOS PPA source and key, from caramos-ota's own files: caramos-ota puts them there itself, but only once it is unpacked, too late for the apt run that needs the PPA (23/12/2026). The PPA is used only for packages that are already Published.
3. `apt install caramos-desktop-<edition>` without recommended packages, then by name what CaramOS's own packages recommend: the apps of the meta, and also what the settings packages, caramos-ota and the Xfce plugin name (22/12/2026: with all recommended packages, the ones it depends on would bring the Chinese dictionaries and Qt WebEngine that hook 0150 keeps out; 23/12/2026: every CaramOS package, not only the meta). A few packages of Mint's image are brought up to date by name, ca-certificates and curl among them: hook 0100 did that without saying so, and apt does not upgrade a dependency that is already met (23/12/2026).
4. Copy the live-only files, after the packages so that no package overwrites them (23/12/2026), and run the image-only steps.
5. Repack.

**Image-only steps:**
- boot menus on the medium and the volume label. `.disk/info` stays Mint's: the installer's name comes from the patch in `misc.py`, and GRUB only looks whether the file exists (23/12/2026);
- the live user, set on the boot line; casper needs no option of CaramOS's: hook 0200's `sed` in `casper.conf` changes nothing on 22.3 and goes (23/12/2026);
- squashfs settings (128K blocks);
- `filesystem.manifest-remove`, and a check that no package CaramOS depends on is in it: the installer removes those after copying the image, and would take the CaramOS desktop package with them (23/12/2026);
- the ubiquity patches and installer branding (hooks 0200 §4b and 0250; they only matter on the live medium);
- the Mint app removals listed in 4.6;
- locale, timezone and hostname (the distro-info csv `sed` changes nothing on 22.3 and goes; 22/12/2026);
- `/etc/caramos-app-center/first-run` (22/12/2026): it opens the App Center's picker at an account's first login, and in a package it would reach every handed-over machine;
- precompiled `vi_VN`;
- `casper/filesystem.manifest` and `filesystem.size`, regenerated from the image. Today's remaster ships Mint's manifest unchanged: checked, the 1.5.4 Xfce ISO's manifest has the same package list as Mint 22.3's and still lists Rhythmbox and Thunderbird, which the hook removed;
- caches.

**What happens to today's hooks and overlay:**
- Hooks 0100, 0200, 0250 and 0900 shrink to the steps above.
- Hook 0100's GitHub downloads (Tela, Bibata, Be Vietnam Pro) and hook 0170's theme `Cinnamon-Delight` are vendored into `caramos-artwork` (4.1), because Launchpad builds have no network. `Cinnamon-Delight-Icons` and the old theme `CaramOS-Light` are not on the new ISO; machines in use keep them (22/12/2026).
- Hooks 0150 (Lotus) and 0170 (spices) become package dependencies or vendored files.
- The overlay goes into packages, except files used only on the live medium and the first-run mark above. Its old wallpapers, some without a known source, are no longer shipped, and never deleted from a machine, because an account can still use one (22/12/2026).
- The ISO's package pool must hold everything the installer needs for an offline install.
- AGENTS.md, CONTRIBUTING.md and the Makefile targets (`make overlay`, `customize-only`...) are updated in the same phase.

### 4.8 Versions

- **Noble only, no series suffix,** like today's caramos-ota (`1.5.4.12-0caramos1`). Every 1.7.0 version sorts above every 1.6.x one.
- **The CaramOS release number** `x.y.z.n` keeps its meaning (AGENTS.md). 1.7.0 and the handover release 1.7.0.n follow it.
- **caramos-ota's noble lock stays as it is:** the gate in `release.py` and the `"codename": "noble"` of the manifests.
- **Test builds** carry `~testN` (`1.7.0~test1`), which sorts below the release of the same number, so the release replaces them on test VMs. A dependency floor ends in `~` (`caramos-ota (>= 1.7.0~)`), so test builds satisfy it as well.
- **Every build from the branch is a test build** (review round 5). An ISO, a CI job or a VM build made from `caramos-1.7-packages` stamps `<base>~test<N>-0caramos1` on caramos-ota and `caramos-desktop` in a copy, never committed, as `make upload-test` of both packages does for uploads. `<base>` is the version at the top of `caramos-desktop`'s changelog (`1.7.0` today). `caramos-artwork` is the exception (22/12/2026): its number names its content, has no `~test` and is the same in a test build and in the release (4.1).
  - The ISO uses the same N as the upload it goes with, so a VM installed from it takes the next test build (N+1) and later the release. A build with no upload (a pull request's CI run, a local ISO) uses N=0: `upload-test` refuses N=0, so `~test0` can never be uploaded.
  - CI and piuparts install from a local repository holding the caramos-ota just built under that number, never from a PPA.
  - Why: on the branch, caramos-ota's changelog says 1.5.4.12 (1.6.x after the next merge of `main`), and `1.6.9 < 1.7.0~`, so once the floor is in, no caramos-ota built from the branch meets it: neither the ISO build nor piuparts could install a meta. And `caramos-desktop`'s changelog already says `1.7.0-0caramos1`, which sorts above every `1.7.0~testN`, so a VM installed from an unstamped branch ISO would never take a test build (TC-OTA-05) nor, with the same number, the release.
  - Phase 2 makes `scripts/ota_bootstrap.sh` and the CI jobs stamp the number before it adds the floor (section 6, phase 2 item 3).
- **A rebuild** (`-0caramos2`, nothing changes on the machine) keeps the release number. The CaramOS packages follow caramos-ota by release number, not by the whole Debian version (4.1.3), so rebuilding `caramos-desktop` needs no new caramos-ota. Both changelogs always carry the same release number; `check-release` and CI refuse anything else (23/12/2026).
- **For 2.0 (kept possible, G3):**
  - resolute versions must sort above every noble version of the same package; a higher CaramOS version (2.x) does this by itself;
  - nothing in the packages is tied to noble by name or path;
  - the code reads the Ubuntu codename through one function, so 2.0 changes one place.

  The rest of the two-series scheme (suffixes, per-series payloads, relaxing the noble lock) is on the `caramos-2.0` branch.

### 4.9 Releasing afterwards

1. Change the package source.
2. Bump the version with one script: caramos-ota and `caramos-desktop` take the release number. `check-release` stops here while a picture's source is not confirmed, and so does the tag's ISO build (22/12/2026, TC-PKG-14). From phase 4a the script also records the version of every other PPA package in the release's list (4.1.3).
3. Open a PR. CI runs unit tests, lintian, piuparts and the Launchpad-like build. The patch check runs daily instead (4.4, owner decision 21/12): before each upload, its latest run must be green and its issue closed ([release-process.md](../release-process.md), 1.7.x step 4).
4. Merge.
5. Upload to the test PPA (`ppa:vietnamlinuxfamily/caram-os-test`) as `~testN` builds (4.8), caramos-desktop before caramos-ota, and check on VMs that use it. `caramos-artwork` goes first, with its own number, and only when it changed (22/12/2026).
6. Tag, once the two ISO builds of `main` are green on the commit to tag: `ota-x.y.z.n` for a hotfix, `vx.y.z` for a release with an ISO, whose workflow builds the ISO from the packages (4.7). The ISO comes from a local repository of the freshly built `.deb` files, so it does not wait for the PPA. Same order as [release-process.md](../release-process.md) (1.7.x steps 8 and 9) and TC-REL-04 (review round 5: this list used to end with "build an ISO when needed"). Right after the tag the adoption tables (4.5) are written again with the new release, in a pull request of its own; until it is merged, CI is red for every other one (23/12/2026).
7. Upload to the PPA in the same order. No VM re-check afterwards (owner, 21/12): the same source was checked on VMs from the test PPA in step 5, and from phase 4a any release can be stopped: on `/quan-tri` for machines that run 1.7.0 or later, and by taking caramos-ota off the PPA for all that have not updated yet (4.10). The upload command compares the source with the one tested and refuses when it differs (23/12/2026).
8. Handover releases only: raise the rollout percentage, 5% → 25% → 100% (4.10).

**Before caramos-ota goes to the main PPA** the command asks once more, and it goes only in the hours that the release plan names, so that people are there when machines take it; a fix that must not wait may go at any hour (23/12/2026).

**What the commands do by themselves** (23/12/2026, `plan-phase-4a-release.md`). One command uploads the whole chain: the single packages with a new number, `caramos-artwork` when it changed, `caramos-desktop`, caramos-ota. Single packages go through the test PPA too. A package follows only when a machine could install the one before it: its source is Published, every build succeeded, and the PPA's `Packages` file offers every binary at that version. The source's status alone is not enough: on 22/12 it was `Published` for hours while its only build had not started. Between two uploads no machine loses a package or ends with half a set: `Depends` keep the set together, apt keeps it back when a dependency is not there yet, and the daily check goes only up to the installed release's list.

**1.7.0 itself** reaches every machine in use within about a day. The 0% does not reach these machines, because caramos-ota below 1.7.0 has no gate. What stops it is taking caramos-ota 1.7.0 off the PPA, on the owner's word (4.10): machines that have not updated yet stay on 1.6.x and are well; those that have it need 1.7.0.1. While 1.7.0 is on the PPA a 1.6.x hotfix reaches nobody, so the branch `caramos-1.6` lives only until 1.7.0 has stood there for two days.

**ISOs on R2:** the last two releases and the one the site offers stay, so the site's button never leads to a deleted file, also when 1.7.0 is bad and 1.7.0.1 comes while the button is still on 1.6.x. Going back to the old ISO is only a change of the site's release number, which changes last (23/12/2026).

No migrations to write, no hook + migration duplicates, no manual RELEASE_HISTORY sync beyond the changelog (generated in phase 2, owner decision 21/12).

**The test PPA** (owner, 20/12) exists because the PPA is not a safe place to try things: any caramos-ota on it reaches every machine within a day, and so does a newer build of any package machines already have. On the test PPA the real Launchpad build, the upload order and the `not-published` wait can be tried without reaching anyone. Test VMs add it as a second source; users never do.

### 4.10 Server side (caramos-landing)

A12 and A13 need two changes in the `caramos-landing` repository (Cloudflare Pages + D1):
- **Rollout percentages.** Today there is no endpoint for them. Add one that returns the percentage of each CaramOS release, edited on the admin page `/quan-tri`, next to the notices channel, so an emergency stop takes minutes (my call). caramos-ota keeps the last answer for each release and since when its requests get none (4.1.3).
  - **A release without a row is at 100%** (owner, 21/12), as every release is today. The endpoint answers 100 for it, so the machine gets a normal answer, not "no usable answer" (4.1.3).
  - **Hotfixes (`x.y.z.n`) and other releases get no row** and reach every machine once Published. Only handover releases are phased, 5% → 25% → 100%. This does not cover the handover release itself, although 1.7.0.n has the form `x.y.z.n` (review round 5). A hotfix sent later has no row of its own, and the handover step inside it still follows H_handover's row (4.1.3, 4.5).
  - **The upload command creates the 5% row of a handover release** before it uploads anything, and stops if it cannot. It knows the handover release by `HANDOVER_RELEASE` in the handover migration (4.5): the release it uploads is the handover release when its version equals that constant. This is part of the phase 4a upload command, not an extra hand step, so a handover release never reaches the PPA without its row.
  - **A row at 0% stops any release,** the emergency stop. It does not reach every machine (22/12/2026): caramos-ota versions below 1.7.0 have no gate and take the newest one at once; a machine that already has the stopped caramos-ota keeps it and runs its migrations; a machine that never hears the 0% takes the release once its 14 days without an answer are over, which can be the day the release is published when its count was already running (4.1.3); a person who runs apt or Mint's Update Manager takes everything; and a half-installed package that stands alone takes the PPA's version along (4.1.3). A machine whose CaramOS set is broken, on the other hand, gets nothing else either while it waits for the fixed release. So a release stopped for good is also replaced on the PPA as soon as possible, by a fixed release with a new number. TC-ROL-08's procedure says all this.
  - **The last means: caramos-ota of that release off the PPA** (23/12/2026), only for an S1 fault and only on the owner's word. `apt-get install caramos-ota` then answers "already the newest version", so every machine that has not taken it stays on what it has, whatever its version, also when it never hears the 0%. It is the only stop for 1.7.0 on machines below 1.7.0. The rule stays that a package is never deleted while machines have it, because apt needs the file there to repair a machine that was cut while it unpacked it; here that harms only the few that were cut in those minutes with just this caramos-ota: apt refuses every install on them until the fixed release repairs them (tried with the real apt). The `caramos-desktop` packages stay unless the fault is in them; then they go after caramos-ota. The number is used up; the fixed release has the next one.
  - This is safe because caramos-ota test builds never reach the main PPA: `make upload` refuses a version with a `~` (section 8). Until 1.7.0, `caramos-desktop`'s `~test` builds do go there (owner, 20/12), but no machine has a caramos-desktop package yet, and its release upload command refuses a `~` too (section 6, phase 4a item 3).
  - **How the upload command signs in** (23/12/2026): `POST /api/rollout` with a token of its own, which can do one thing: create a 5% row for a release that has none. It cannot change, raise, stop or delete a row. The contract is in `plan-phase-4a-release.md`, Task 5.
  - **The request** (22/12/2026): `GET /api/rollout?release=<release>`, with nothing about the computer in it. The answer is status 200 and JSON, `{"schema": 1, "release": "1.7.0.2", "percent": 5}`: it repeats the release asked, and `percent` is a whole number from 0 to 100. It is never cached (`Cache-Control: no-store`) and never a redirect; a failed D1 query is a 5xx, not a made-up number. The full contract and a program that checks a landing against it are in `plan-phase-4a-engine.md`.
- **New wait codes.** `/api/active` (`server/active.js`) stores any `wait` code outside its fixed `WAITS` set as `other`. The new codes of 4.5 are added there, and the statistics page shows machines per code.

Both are deployed and checked before the first caramos-ota that uses them leaves the test PPA. Otherwise every machine sees the rollout server as unreachable and holds gated updates for up to 14 days (4.1.3), and the handover states are lost in `other`.

## 5. What has to pass

The owner's five musts, plus what my analysis adds. Every item is a release gate for the phase that introduces it.

| # | Gate | How it is checked |
|---|---|---|
| M1 | Releasing is easier: one path per change, fewer manual steps. | Release checklist before and after. A change lands in one place. A dry run of a fake release with the new script. |
| M2 | Existing machines keep running normally. | VM matrix: clones of fresh installs of 1.0.12, 1.3.3, 1.4.0, 1.5.2, 1.5.4 and 1.6.0, Cinnamon and Xfce, some with user-customised settings. One is a UEFI dual-boot install with Windows. Each takes the handover. Golden-state diff before and after: system files, dconf/xfconf dump, panel screenshot, the boot menu. Only intended differences are allowed. mintupgrade, mintsources and Driver Manager still open and work afterwards. |
| M3 | Updates work normally. | Same matrix through the real OTA path, unattended. On one run, cut the power mid-dpkg. No prompt, no half-configured package, and `caramos-ota` still updates afterwards. A second package release after the handover then lands normally through the OTA path (4.1.3), at its rollout percentage. Before the handover, caramos-ota 1.7.0 on a 1.x machine still runs its migrations as before (phase 4a). |
| M4 | One install converts Mint 22 (Mint 27: CaramOS 2.0, owner 20/12). | Fresh Mint 22.0 and 22.3 VMs; refusal tests on unsupported ones, Mint 27 included. VMs cover Cinnamon and Xfce, one with other PPAs and user changes. After the install, the golden state equals a fresh CaramOS ISO install, including accounts that existed before the conversion, and each of them has its backup of the Mint settings. `caramos-ota --check` succeeds. mintupgrade, mintsources and Driver Manager still open and work. |
| M5 | The ISO builds. | CI ISO build from packages, both editions. Boot test (BIOS, and UEFI with Secure Boot), live session, offline install, first login, `caramos-ota --check`. The golden state equals the previous remaster-built ISO, except intended changes. |
| A1 | Every old version reaches the latest by OTA. | Chains on VMs from 1.0.12 and 1.3.3 (the stuck-machine cases) to the handover version. |
| A2 | A user's own choices survive. | Matrix VMs where the panel, wallpaper and theme were changed, a Looks pick was made (including one that happens to equal an old CaramOS default), and an app was removed, before the handover. Diff after: nothing the user chose is changed or reinstalled. |
| A3 | A Mint update does not undo CaramOS. | After the handover, install Mint's newer cinnamon, mint-artwork, mintsystem and an icon theme (or a simulated version bump). CaramOS defaults, patches and logos are still there. Also: reinstalling base-files and mint-info by hand (`apt install --reinstall`) asks nothing and leaves CaramOS's identity in place, and a Mint point upgrade driven by caramos-ota (simulated) writes Mint's new codename. |
| A4 | Removing or purging CaramOS packages leaves a working Mint. | Removing an app the meta recommends, then `apt autoremove`, removes nothing of CaramOS. piuparts install/purge in a noble chroot, with `--extra-repo` for Mint, the Lotus repository and a local repository holding the caramos-ota just built (4.8, review round 5; plain Ubuntu has no `mint-meta-*`). Diversions are removed. A VM purge test. |
| A5 | The packages build on Launchpad for noble. | The Launchpad-like build script in PR checks (no network, no gi, `HOME=/sbuild-nonexistent`). Then real builds on the test PPA, before the main PPA. Until 1.7.0, `caramos-desktop`'s test builds are `~test` versions on the main PPA instead (owner, 20/12; review round 5). |
| A6 | Maintainer scripts are tested without root. | A `fakeroot dpkg --root` harness in PR checks covering: adoption with a known and an unknown checksum, an interrupted unpack (abort path), the five identity paths when the install of `caramos-branding` is cut at any moment (4.1.1; the links are made at `configure`, 22/12/2026), diversion and trigger, the pristine originals put back, purge. Scripts use `$DPKG_ROOT` (4.2). |
| A7 | Weak machines are not slower. | RAM after login and boot time on the 2 GB Xfce VM and the real test machine, before and after. The runner adds nothing once it is up to date. |
| A8 | Lab machines keep working. | A Veyon teacher/student pair, many accounts on one machine (the runner runs per account), autologin student accounts, and two machines cloned from one image (same `/etc/machine-id`) that must land in different rollout buckets. |
| A9 | App Center, Looks and the help app are unaffected. | Their test suites (App Center via env-run.sh) plus a VM smoke test. |
| A10 | Mint 27 / 2.0 path. | Moved to the `caramos-2.0` branch (owner, 20/12). For 1.7.0 only G3 applies: nothing tied to noble by name or path, one function reads the codename (4.8). |
| A11 | Rollback. | A broken handover can be fixed by the next OTA, because caramos-ota never depends on the new packages. The handover step re-runs safely. |
| A12 | Phased rollout exists before the handover ships. Today every OTA reaches every machine at once (checked: caramos-ota has no rollout code). | caramos-ota puts each machine in a stable bucket 0–99: a hash of `/etc/machine-id` together with the permanent MAC address of the first wired or wireless card (cards inside the computer first: those that are neither on USB nor removable, then a USB card that the kernel marks `fixed` on itself and on every hub above it; then the pluggable ones, in a dock or on USB; among equals the lowest address; the interface's name and its current address, which may be random, are not used: 22/12/2026), never sent anywhere, logged or saved. Labs are often cloned from one image and share a machine-id; the MAC separates them. The same applies to the id `stats.py` sends. It is a hash of `/etc/machine-id` and the day, so it changes every day and the days of one machine cannot be linked; but a cloned lab still counts as one machine per day. The MAC is added to that hash, and the id still changes every day. Each CaramOS release can carry a percentage on the landing (5 → 25 → 100; 4.10). The percentage gates caramos-ota's self-update, the OTA upgrades of PPA packages (4.1.3) and the handover step. A machine outside the percentage gets "pending" (4.5). 100% means no check at all; an error in the machine-side part of the gate never blocks caramos-ota's self-update, and no usable answer from the server holds an update for at most 14 days, unless its last answer was 0% (4.1.3). Tested on VMs by forcing buckets. The first caramos-ota with this gate (1.7.0) cannot be phased itself; section 6 says how that release is made safe. |
| A13 | Handover results are visible without waiting for user reports. | The daily active-machine report (`stats.py`) already has a `wait` field (since 1.5.4.2): while a newer version waits to install, it carries why, as one code of `auto_update.REASONS`, or `failed`. The handover uses it: pending sends its reason code, a failure sends `failed`, and done shows as the new version. So no new field is added, only new codes, which the server learns first (4.10). No file paths, user names or logs leave the machine. The `stats.conf` text that lists what is sent names the new codes. Limits: the report is sent before that day's update, so results show a day late; machines with `STATS=no` are invisible. The rollout pacing allows for both. The new codes change what the report says; the owner approved this (Q3). |
| A14 | Real hardware before the wide rollout. | At the 5% stage, before going wider, the handover runs on the real test machine (`caramos-real`, HD 520, 4 GB) and on a few volunteer machines, including one school lab. They are outside the 5% like most machines, so each gets the new caramos-ota by hand first (`sudo apt install caramos-ota`), then "Update now" (4.5, 22/12/2026). |

**Who approves a golden-state difference** (M2, M4, M5): every phase PR lists each difference between the compared states. A difference a user can see (look, apps, menus, behaviour) needs the owner's OK in the PR before merge. The rest is my call, recorded in the PR.

## 6. Phases

Each phase ends with its gates green and a PR merged into `caramos-1.7-packages`. Nothing reaches users' machines before 1.7.0: test builds go to the test PPA only (4.9), and 1.6.x keeps shipping from `main` the old way. Changed (owner decision 20/12): until 1.7.0, `caramos-desktop` test builds go to the main PPA instead (C2, section 8); no machine has that package, so they still reach no one.

**Keeping up with `main`** (owner, 21/12). `main` is merged into `caramos-1.7-packages` after every release on `main` and before every phase sign-off, by whoever runs the current phase. Each merge adds the new migrations to [research/inventory.md](research/inventory.md) and [research/takeover-paths.txt](research/takeover-paths.txt); a CI check (`tools/qa/tests/test_inventory_migrations.py`, job `qa-tools`) fails when a migration has no inventory row. First done on 21/12 (PR #276, which added that check).

**Release mapping (owner, Q2 on 19/12, release order on 20/12):**
- **1.6.0** ships the old way, as migrations.
- **1.7.0** is the merge of this branch into `main`. It carries:
  - the packages;
  - the ISO built from them, so new installs run on packages;
  - `caramos-convert`;
  - caramos-ota 1.7.0: H_seed with the phase 4a engine.

  Upgraded 1.x machines get caramos-ota 1.7.0 and still run on migrations.
- **1.7.0.n** (H_handover) is an OTA-only release that hands the 1.x machines over, phased by the 1.7.0 engine.

So the phase 2 packages, the adoption tables and the old-default lists must include everything the 1.6.x migrations write.

**What this order costs** (the owner chose it knowing this, 20/12):
- **caramos-ota 1.7.0 reaches every machine at once.** It is the first version with the rollout gate, so it cannot be phased itself. Its engine is therefore run on the whole VM matrix before 1.7.0 (phase 4a), first from the test PPA. Once it is out, every later caramos-ota can be phased and stopped, and the gate never blocks caramos-ota's own fixes (4.1.3).
- **Two ways run side by side between 1.7.0 and the handover at 100%.** New installs and converted machines run on packages, while upgraded 1.x machines take migrations. Every change in that window is made in the package and as a migration marked "superseded by package" (4.5).

**Phase 0: checks (no product change)**
1. In live sessions of both `cinnamon` and `cinnamon2d`, confirm the directories each one reads: `/usr/share/cinnamon` and `/etc/xdg/xdg-cinnamon` for the first, `/usr/share/cinnamon2d` and `/etc/xdg/xdg-cinnamon2d` for the second (what `60x11-common_xdg_path` on the 1.5.4 ISO gives). List what 1.x machines already have in `/etc/xdg/xdg-cinnamon*` (4.1). The Xfce side is already proven by `61caramos-xfce`.
2. Build the golden-state capture and diff tool.
3. Read the field's version spread from the daily-active data, to size A1.
4. For every file the packages will take over, divert or delete, record its owner and conffile status on both editions' ISOs. Done for the identity files on the 1.5.4 Xfce ISO (4.1.1). Every path, on both 1.5.4 ISOs: [research/file-owners.md](research/file-owners.md).
5. The owner creates the test PPA `ppa:vietnamlinuxfamily/caram-os-test` on Launchpad (owner's task, 20/12). Uploads to it are signed with the same key as today. Changed (owner decision 20/12): not created in phase 0; it is needed before the first caramos-ota test build (C2, section 8).

**Phase 1: package skeleton and CI**
1. The `caramos-desktop` source with the binaries in 4.1, at first nearly empty. Until H_seed exists (phase 2), the metas depend on `caramos-ota` without a floor, so the first upload installs on a test VM.
2. The versioning script, lintian, the fakeroot harness, the Launchpad-like build for noble, the patch-applies check. Today's `launchpad-like-build.sh` builds only caramos-ota and has network: it gets a package argument and runs without network.
3. `pr-checks.yml` also runs for pull requests into `caramos-1.7-packages`.
4. The first upload of `caramos-desktop` to the test PPA. Changed (owner decision 20/12): as a `~test` build to the main PPA (C2, section 8).

**Phase 2: fill the packages**
1. Area by area (branding, Xfce, Cinnamon, common), move into packages:
   - kind A, C and G files and the overlay;
   - the vendored downloads;
   - the hook logic that is not image-only.
2. Generate the adoption tables and the old-default lists.
3. caramos-ota H_seed:
   - the seeding helper (4.1.2);
   - the identity writer for `/etc/caramos/identity` (4.1.1);
   - the OTA path for every installed PPA package (4.1.3);
   - every build from the branch stamped `~testN`: `scripts/ota_bootstrap.sh`, the CI jobs and piuparts' local repository (4.8, review round 5);
   - then the floor `caramos-ota (>= 1.7.0~)` in the metas, `caramos-settings-common` and `caramos-branding` (4.1, 4.1.1, 4.8).
4. An ISO built from packages must match the remaster ISO's golden state (M5).
5. Generate the `RELEASE_HISTORY` entry of caramos-ota from the release notes in the changelog, so the 1.7.x release steps lose the hand-written entry (4.9). Added (owner decision 21/12): M1 item 2.
6. caramos-ota test builds reach the test PPA only (owner, 21/12). Done before phase 2: `make upload` refuses a version with a `~` (PR #275, on `main` and on this branch) and `make -C packages/caramos-ota upload-test N=<n>` uploads only to `ppa:vietnamlinuxfamily/caram-os-test` (PR #277); TC-PKG-13 keeps both guards in CI. The owner's step, create the test PPA before the first caramos-ota test build of item 3, was done on 21/12.
7. Other packages' files: drop-ins on the new ISO, the originals put back at the handover (the table at the end of 4.1.1, owner 21/12).
8. A newer-version alert for every rebuilt third-party package that lacks one (4.1.2, owner 21/12): opensc and xfdesktop4 first; check fastfetch, Veyon, captdriver and xfce4-docklike-plugin against noble and Mint.
9. Commit Mint's archive public key, after checking its fingerprint against the one Mint publishes, and make the daily patch check verify Mint's signed `Release` (detached `Release.gpg`; Mint publishes no `InRelease`) with it, then each `Packages.gz` against the hashes in `Release` (owner, 21/12; CIN-01).
10. A daily check of the reference copies of the diverted and put-back originals against Mint's and Ubuntu's current packages (section 7; review round 5; TC-ID-08). The copies live only on the branch until 1.7.0, and GitHub runs a schedule only from `main`, so the workflow goes on `main` with `ref: caramos-1.7-packages` and the branch's copy has no `ref:`, as for CIN-01 ([research/phase-2-notes.md](research/phase-2-notes.md), section 10).

Phase 2 is signed only after `main` has been merged in with caramos-ota 1.6.0 on it (owner, 21/12): TC-PKG-04 needs a real caramos-ota 1.6.x ([research/phase-2-notes.md](research/phase-2-notes.md), section 9).

**Phase 3: conversion**
1. Plain Mint 22.x conversion and the `caramos-convert` package (M4), including Q1's choice.

**Phase 4a: the 1.7.0 release**
1. The engine in caramos-ota:
   - the "pending" runner outcome with reason codes;
   - phased rollout (A12) for the self-update, the OTA package upgrades and the handover: the release's package list, the 14-day bound without a usable answer, and the fail-open for an error in the machine-side part of the gate, in the self-update only (4.1.3);
   - the "superseded by package" mark honoured by the runner (4.5), and the Cinnamon trigger's rule (4.4) (moved here from phase 4b, 22/12/2026);
   - background system updates leaving every CaramOS PPA package to the OTA path (4.1.3);
   - the `wait` codes (A13) and the cloned-lab fix of the stats id.
2. The landing side (4.10), deployed and checked first.
3. Release tooling (owner, 21/12):
   - `caramos-desktop`'s `upload-test` moves to the test PPA (plan 2e, Task 5, because it can start at once). The release gate runs the whole chain there (TC-REL-04), and after 1.7.0 its main-PPA target refuses anyway, because a released caramos-desktop is there ([release-process.md](../release-process.md), 1.7.x step 5);
   - `caramos-desktop` gets its release upload command, which refuses a version with a `~`, like caramos-ota's `make upload` (review round 5);
   - the upload command creates the 5% row of a handover release before it uploads, and stops if it cannot (4.10).
4. The release gate, from the test PPA (`plan-phase-4a-release.md`, Task 10b; the rollout engine's part in `plan-phase-4a-engine.md`, Task 13):
   - caramos-ota 1.7.0 on the 1.x VM matrix, without a handover (M2, M3, A1, A8, REG);
   - the ISO built from packages (M5);
   - the conversion (M4);
   - the real test machine;
   - the way of almost everybody: a released 1.6.x takes 1.7.0 by its own daily check, restarts, and works (23/12/2026).
5. Merge `caramos-1.7-packages` into `main` and release 1.7.0: tag, ISO, PPA. `caramos-convert` goes public only after the owner's OK.

**Phase 4b: the handover (1.7.0.n)**
1. Build the handover:
   - the handover step and the per-user stamping;
   - "superseded by package" marking of the migrations written in that window (the runner honours it from 1.7.0: phase 4a);
   - downloading before a step that runs at start-up, and asking the step whether it is ready before it is left for a start (4.5);
   - the stuck-machine help of section 8 (Q4): self-fix for disk, notices for causes only the user can fix.
2. Full VM matrix (M2, M3, A1, A2, A3, A8).
3. Ship 1.7.0.n as an OTA release at 5%, with the real machines of A14, then 25%, then 100%. My proposal, adjustable by the owner: at least 3 days per stage; move on when no `failed` report is unexplained and the real machines are fine.
4. Stop writing timestamp migrations. Machines that stay pending are handled as decided in section 8 (Q4).

**Later, on the `caramos-2.0` branch:** Mint 27 (resolute) and the 1.x → 2.0 upgrade, with their own design.

## 7. Risks

- **Adoption misses a historical checksum.** The file then stays as the user's and never updates: safe, but stale. Mitigations:
  - the tables come from every timestamp migration and every ISO;
  - the handover logs every unknown file, so the next release can add it;
  - defaults live under `/usr/share` behind symlinks, which keeps the number of real conffiles small.
- **The handover touches every machine.** Mitigations:
  - phased rollout;
  - the pending outcome;
  - the reports;
  - the VM matrix, then real machines first;
  - caramos-ota stays independent of the new packages, so a fix can always be sent.
- **caramos-ota 1.7.0 reaches every machine at once** (the owner's release order, 20/12). It carries the new engine, and it is the first version with the rollout gate, so it cannot be phased. Mitigations:
  - the engine changes nothing in what migrations do; on a 1.x machine it only adds the rollout gate, leaves PPA packages to the OTA path and sends the new report codes (phase 4a checks this with REG and OTA-11);
  - the whole VM matrix runs on caramos-ota 1.7.0 from the test PPA before the release (phase 4a);
  - a broken gate never blocks caramos-ota's own updates, so a broken engine is fixed by the next caramos-ota (4.1.3);
  - taking caramos-ota 1.7.0 off the PPA stops the machines that have not updated yet (4.10, 23/12/2026).
- **Cinnamon patches.** Divert + trigger still needs a patch per Cinnamon version. The daily check (4.4) makes a break visible before release instead of silent on machines.
- **Reference copies of diverted originals.** Putting pristine content back depends on reference copies that match dpkg's recorded hashes. When Mint or Ubuntu changes one of those files, CaramOS needs a new reference copy. A check compares the copies with Mint's and Ubuntu's current packages. It runs once a day, like the Cinnamon patch check, and opens an issue when a copy no longer matches; it is a phase 2 task, with TC-ID-08 (review round 5). Until a new copy ships, the put-back step only logs and leaves that file as it is.
- **Converted UEFI machines get a new boot entry.** "CaramOS" appears at the next `grub-install`. Fresh installs passed this on 2026-10-05, and a 2015 HP firmware once looped on Ubuntu's fallback loader with any distribution. The conversion is tested on UEFI VMs, and the first conversions on real laptops are watched.
- **The scope is large and runs for weeks.** Until the handover is at 100%, 1.x fixes still go out as migrations, and from 1.7.0 also in the packages (section 6). The phases keep every step shippable.

## 8. Owner's decisions (19/12, 20/12 and 21/12)

- **Q1 → yes.** Existing accounts on a converted Mint machine get the CaramOS look (4.3, 4.6), with a backup of their Mint settings.
- **Q2 → the old way for 1.6.0.** The new structure comes in 1.7.0 (section 6). On 20/12 the owner split it further: see C1.
- **Q3 → yes.** The daily report carries the handover state. Round 3 found the existing `wait` field (since 1.5.4.2) already does this job, so the state goes there as new reason codes instead of a new field; the `stats.conf` text names them (A13).
- **Q4 → my proposal, the owner asked for it** ("theo bạn thì sao"); it stands unless the owner objects. Timestamp migrations stop for everyone once the handover (1.7.0.n) is at 100%. Machines that cannot hand over are not left alone and do not keep a 1.x migration channel:
  1. **Fix what the machine can fix itself**, then retry: disk short → clean the apt cache and old kernels as Update Center's cleanup already does; apt busy or Launchpad late → just retry (pending).
  2. **Ask the person when only they can fix it**, with a notice in the Update Center that names the cause and offers one button where possible. PPA source disabled → "Bật lại nguồn cập nhật CaramOS" (admin password). A held package → it explains which one and how to release it. A machine whose PPA was already disabled before these releases never receives the new code, so it is reached through the notices channel it already has: server notices filtered by version, with a link to a guide.
  3. **Until then the machine keeps working** on its last 1.x state, and still gets Ubuntu and Mint updates (security included) through the system updates, which do not need the PPA.
  4. The reports (A13) show how many machines sit in each reason. If a large group stays stuck, the owner decides then whether a special fix is worth it.
- **Mint 27 → later (20/12).** 1.7.0 is noble only. Mint 27 (resolute) and the 1.x → 2.0 upgrade wait on the `caramos-2.0` branch, whose `docs/caramos-2.0/` keeps the audit and the parts of this design that were cut. 1.7.0 only keeps 2.0 possible (G3).
- **C1 → (b) (20/12).** 1.7.0 merges the branch: packages, the ISO built from packages, `caramos-convert`, caramos-ota with the engine. The handover of 1.x machines comes after, in an OTA-only 1.7.0.n, phased. The branch rule stays: everything here reaches `main` in one merge. The owner accepted the costs written in section 6.
- **C2 → yes (20/12).** A test PPA, `ppa:vietnamlinuxfamily/caram-os-test`, created by the owner. Every build goes there and through the VMs before the main PPA (4.9).
  - **Changed (owner decision 20/12):** the test PPA is not created yet. Until 1.7.0, `caramos-desktop` test builds (`~test`) go to the main PPA: no machine has a caramos-desktop package, so apt never pulls one onto a user's machine. `make upload-test` uploads only `caramos-desktop` and refuses once any caramos-desktop without `~test` is on the main PPA. The test PPA is still needed for any test build of caramos-ota (on every machine), for the phase that tries caramos-ota 1.7.0 and the handover, and for anything after 1.7.0.
- **`RELEASE_HISTORY` → phase 2 (21/12).** The caramos-ota `RELEASE_HISTORY` entry is generated in phase 2 (section 6, item 5) instead of written by hand. Why: M1 item 2 asks for a 1.7.x release list shorter than 1.6.x's; today both have 15 steps, and dropping the hand-written entry (1.6.x step 7) brings 1.7.x to 14 ([release-process.md](../release-process.md), "So hai danh sách").
- **Cinnamon patch check daily (21/12).** The patch check of 4.4 (CIN-01) leaves the pull request checks: a Mint mirror outage turned every pull request red. It runs once a day from `main`'s `.github/workflows/cinnamon-patches.yml` (PR #265; removed from `pr-checks.yml` in #266), and a patch that no longer applies opens an issue. Before each upload the release steps check the latest daily run ([release-process.md](../release-process.md), 1.7.x step 4).

Answers to review round 5 (21/12, `reviews/2026-12-21-duyet-vong-5.md`):
- **caramos-ota test builds → the test PPA only (B1).** caramos-ota updates itself on every machine within a day, and a `~test` build sorts above every 1.6.x, so one that reached the main PPA could not be taken back. So:
  - `make upload` of caramos-ota refuses any version with a `~` (PR #275, on `main` and on this branch);
  - `make -C packages/caramos-ota upload-test N=<n>` stamps `<1.7 version>~test<n>-0caramos1` in a copy and uploads only to `ppa:vietnamlinuxfamily/caram-os-test`, written into the command (PR #277);
  - the owner creates the test PPA before phase 2's first caramos-ota test build (section 6, phase 2 item 6; TC-PKG-13); created on 21/12;
  - from phase 4a, `caramos-desktop`'s `upload-test` targets the test PPA as well: after 1.7.0 its main-PPA target refuses (section 6, phase 4a item 3).
- **No VM re-check after the main PPA in 1.7.x (B8).** As 4.9 says: the same source was checked on VMs from the test PPA first, and from phase 4a any release can be stopped on `/quan-tri` and a handover release reaches 5% of machines first. Once `RELEASE_HISTORY` is generated (phase 2), the 1.7.x list has 14 steps against 1.6.x's 15 ([release-process.md](../release-process.md)).
- **Other packages' conffiles and `/etc/default/grub` (B5).** The new ISO puts CaramOS's settings in drop-ins and never edits those files; the handover installs the drop-in first, then puts the original back, so the machine behaves the same and apt stops asking. The GRUB name stays CaramOS. The table at the end of 4.1.1.
- **`main` merged into the branch on a schedule (B9).** After every release on `main` and before every phase sign-off, by whoever runs the phase; first done on 21/12 (PR #276, with a CI check that every migration has an inventory row), then on 23/12 with 1.6.0. Phase 2's sign-off waited for 1.6.0, because TC-PKG-04 needs a real caramos-ota 1.6.x on `main` (section 6).
- **A release without a rollout row is at 100% (B7).** The landing answers 100 for it, so the machine sees a normal answer. Hotfixes (`x.y.z.n`) go straight to 100%; only handover releases go 5% → 25% → 100%, and the upload command creates the 5% row before the upload and stops if it cannot (4.10, 4.1.3). Clarified (review round 5): a later hotfix without a row still carries the handover step, and that step follows the handover release's own row (H_handover, 4.5), so the handover stays phased.
- **No APT pin for the rebuilt packages (B10).** They stay as today: a newer Ubuntu or Mint version wins, and CI alerts so CaramOS rebuilds in time. The missing alerts are a phase 2 item (4.1.2, section 6).
- **The 16 Tela-circle overlay logos are dropped.** They reach no machine today; `caramos-branding` does not ship them, so users see no change ([research/phase-2-notes.md](research/phase-2-notes.md), section 5).
- **Mint's archive key goes into the repository.** The daily patch check then verifies Mint's signed `Release` (detached `Release.gpg`; Mint publishes no `InRelease`), then each `Packages.gz` against the hashes in `Release`; the fingerprint is checked against the one Mint publishes first. A phase 2 task (section 6, phase 2 item 9; CIN-01).

**Choices taken for the owner on 22/12/2026**, under the rule of that day (take the clearly better option, ask once at the end). They stand unless the owner picks another:
- **When the 14 days start** (4.1.3): at the first request without a usable answer after the last usable one, for caramos-ota itself across releases, and a release stopped at 0% stays stopped. The other option: the first time the machine saw the release.
- **Opening the Update Center does not jump the queue** (4.5): its check and its update ask the gate like the daily check. The other option: let a person who opens it have the new caramos-ota at once.
- **The emergency stop does not reach a machine that already has the new caramos-ota** (4.10), neither the 0% nor the deletion from the PPA. The other option: ask again just before the changes install. The handover asks again by itself in any case.
- **The engine is connected to the real landing only after the owner agrees**; until then it is built and tested against a fake server.

## 8a. Former open questions (answered above)

- **Q1.** When a plain Mint machine installs CaramOS, should the accounts that already exist get the CaramOS look (panel, theme, Start menu)? Or only the defaults, so that existing users keep their Mint look and only new accounts get CaramOS's?
- **Q2.** 1.6.0 (the new default look) is planned on today's structure. Build its new defaults directly as packages (this delays 1.6.0 until phase 2)? Or ship 1.6.0 first as migrations and move it over at the handover (now phase 4b)?
- **Q3.** The daily "machine is active" report would gain the handover state (`pending:<reason>` / `done` / `failed:<reason>`), and the text that tells users what is sent changes to match. Is that OK? Without it, problems are only seen when users report them. (Answered: the existing `wait` field carries it, and a failure is a plain `failed`; A13.)
- **Q4.** Some machines may never hand over: PPA disabled by hand, apt holds, very full disks. Before timestamp migrations stop (now phase 4b step 4), should they (a) keep getting 1.x fixes as migrations until 2.0, (b) get a notice asking the user to fix the cause, or (c) be left as they are?
- **C1 (20/12).** Release order: (a) 1.7.0 merges the branch and hands the 1.x machines over in the same release, or (b) 1.7.0 merges the branch and the handover follows in 1.7.0.n?
- **C2 (20/12).** Should test builds go to a separate test PPA before the main PPA?

## 9. Left to the builder

- The exact file layout inside each package.
- The names of the runner steps.
- The golden-state tool's format.
- Which Cinnamon patches can become own applets. Each needs a check of the behaviour it replaces. Settled 22/12/2026 (2d plan): none in 1.7.0. Four of the seven files belong to applets (window list, tray, calendar), and an own applet has another uuid, so it would have to move every account's panel and applet settings; CaramOS Looks also makes its copies from Mint's applets.
- The order of areas inside phase 2.
- Chosen in review round 4 (20/12), changeable while building:
  - the runner's `Xsession.d` snippet name, `97caramos-user-steps` (4.3);
  - the handover's "done" mark, `/var/lib/caramos/handover-done` (4.5);
  - the rollout share as a percentage per CaramOS version, set on `/quan-tri` (4.10);
  - the restore command's name, `caramos-restore-mint-look` (4.3).
