# Shipping a derivative's customisations as packages: research for CaramOS

Date: 2026-12-19. Scope: CaramOS today = Linux Mint 22.3 "zena" (Ubuntu 24.04 "noble") remaster; next = Mint 27 "adrien" (Ubuntu 26.04 "resolute").

All downloads are under
a local scratch folder (not kept)
(called `$R` below): `debs/`, `udebs/` = .debs, `x/<series>-<pkg>/` and `ux/<pkg>/` = `dpkg-deb -x` + `-e` extractions,
`git/` = source repos (shallow clones), `src/` = single upstream source files, `policy/` = Debian Policy chapters,
`lpdocs/` = Launchpad manual pages, `mintiso/` = metadata files pulled out of `linuxmint-22.3-cinnamon-64bit.iso`.
Local experiments (my own tiny packages, run with `fakeroot dpkg --root=... --force-not-root --force-script-chrootless`,
nothing downloaded was executed) were run in local scratch folders (not kept).

Evidence tags used below:
- **[pkg]** read in a real binary package's contents (`DEBIAN/*` or payload).
- **[src]** read in the distro's / upstream's source repository.
- **[test]** reproduced locally on this host (Ubuntu noble, dpkg 1.22.6, GLib 2.80).
- **[doc]** taken from documentation only (Policy, man page, Launchpad manual), not reproduced.

---

## 1. How distros structure "look and defaults" packages and meta-packages

### 1.1 Linux Mint

**Meta-packages are dependency-only.** [pkg] `x/zena-mint-meta-*` (source `mint-meta`, version `2025.12.15+mint22.3`; adrien `2026.11.25.1+mint27`):
- `mint-meta-core` Depends: `linuxmint-keyring, mint-info, mint-artwork, mintsystem, ubuntu-system-adjustments, plymouth-theme-ubuntu-text, mintbackup, mintinstall, mintupdate, mintwelcome, mintsources, mintdrivers, mintreport, mintstick, mintsysadm, ubuntu-dbgsym-keyring`.
- `mint-meta-cinnamon` Depends: `mint-meta-core, cinnamon, nemo, … xdg-desktop-portal-xapp`; `Conflicts/Replaces: mint-meta-cinnamon-dvd, mint-meta-gnome, mint-meta-main, mint-meta-x64` (old meta names retired via Conflicts+Replaces).
- `mint-meta-xfce` Depends: `mint-meta-core, thunar, …, xfce4-whiskermenu-plugin, mintdesktop, …`.
- Payload: only `/usr/share/doc`. No maintainer scripts.
- Edition identity is a separate tiny package: `mint-info-cinnamon` / `mint-info-xfce` ([pkg] `Provides: mint-info`, conffiles `/etc/linuxmint/info` and `/etc/lightdm/lightdm.conf.d/70-linuxmint.conf`).

**Look/defaults live in `mint-artwork` (+ `mint-themes`, `mint-x-icons`, `mint-y-icons`).** [pkg] `x/zena-mint-artwork_1.9.3_all/DEBIAN/` (file list from `md5sums`):
- `usr/share/glib-2.0/schemas/mint-artwork.gschema.override` – note the file name has **no `NN_` prefix** (see 4.1: it therefore sorts after every numbered override). Sections: `[x.dm.slick-greeter]`, `[org.gnome.desktop.interface]` (`gtk-theme='Mint-Y-Aqua'`, `icon-theme='Mint-Y-Sand'`), `[org.cinnamon.*]`, `[org.nemo.*]`, `[org.mate.*]`, … – no per-desktop sections.
- `usr/share/cinnamon/applets/menu@cinnamon.org/settings-override.json` – Cinnamon's official per-xlet default override hook (see 4.4).
- `usr/share/cinnamon/styles.d/22_mint-artwork.styles` – Cinnamon "styles" (theme/icon/colour presets shown in Themes).
- `usr/share/mint-artwork/xfce/...` – Xfce defaults (xfconf channel XMLs incl. `xfce4-panel.xml` with the whole panel layout as a *system channel*, panel plugin `.rc` files, Thunar `uca.xml`, `autostart/`). They are activated **the Xubuntu way, not by copying**: the package ships symlinks `/etc/xdg/xdg-xfce -> /usr/share/mint-artwork/xfce` (also `xdg-default`, `xdg-default.desktop`), and the Mint Xfce session is `/usr/share/xsessions/xfce.desktop` (`DesktopNames=XFCE`), so `60x11-common_xdg_path` puts `/etc/xdg/xdg-xfce` first in `XDG_CONFIG_DIRS`. [pkg] full extraction `x/zena-mint-artwork_1.9.3_full/etc/xdg/` (symlinks are not in `md5sums`), and [pkg] in the 22.3 Xfce ISO squashfs (`mintiso-xfce/`, read with `unsquashfs -o <offset>`): `/etc/xdg/xdg-xfce` is listed in `var/lib/dpkg/info/mint-artwork.list`, `/etc/xdg/xfce4/*` are the stock Xfce files, `/etc/skel` has no Xfce config.
- `usr/share/linuxmint/adjustments/15-mint-artwork-cups.overwrite` (copies its PDF over cups' `/usr/share/cups/data/default-testpage.pdf`), `15-mint-artwork-sound.overwrite` (over `/usr/share/sounds/startup.wav`, `shutdown.wav`), `15-mint-logos.overwrite` (over `/usr/share/icons/*/NNxNN/places/{distributor-logo,start-here,gnome-main-menu}.png` of **every** installed icon theme, glob destinations). [pkg, full payload, all md5sums OK]
- conffiles: `/etc/X11/Xsession.d/99mint`, `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf`, `/etc/skel/.gtkrc-2.0`, `/etc/skel/.gtkrc-xfce`, `/etc/skel/.config/caja/desktop-metadata`.
- `postinst configure`: `glib-compile-schemas`, `update-alternatives --install … ldm-theme`, and `touch default_background.jpg` "to force a DE bg refresh on upgrade"; `postinst triggered`: the same touch.
- `Conflicts/Replaces` a list of retired artwork package names (`mint-artwork-cinnamon, mint-artwork-xfce, …`), `Provides: mint-mate-default-settings`.
- `mint-themes` [pkg]: pure theme files, `Conflicts/Replaces: cinnamon-themes, mint-x-theme, mint-y-theme, …`.

**Mint does not need diversions for Cinnamon** because Mint *is* Cinnamon's upstream: Cinnamon's own gschemas carry Mint's defaults, and Mint rebuilds the Cinnamon stack per release ([pkg index] `dists/zena/backport`: `cinnamon 6.6.9+zena`, `cinnamon-screensaver 6.6.3+mint22.3`; `dists/adrien/backport`: `cinnamon 6.8.7+mint27`).

#### 1.1.1 mintsystem's "adjustments" mechanism (read from code)

[pkg] `x/zena-mintsystem_8.6.5_all/usr/lib/linuxmint/mintsystem/mint-adjust.py`, [src] `git/linuxmint_mintsystem` (adrien 8.6.9, same logic plus `OnlyShowIn`/`NotShowIn` insertion).

- Directory: **`/usr/share/linuxmint/adjustments/`** (not `/etc/linuxmint/adjustments`). The `/etc` location was retired: `debian/maintscript` has `rm_conffile /etc/linuxmint/adjustments/15-mintsystem.overwrite 8.3.6~` etc.
- Supported file types (this is the complete list in the code – there is **no `.divert` type**):
  - `*.execute`: every file is run with `os.system()` on every pass (scripts guard themselves, e.g. `20-apt-set-recommends.execute` writes a flag file `/var/lib/linuxmint/mintsystem/set-apt-recommends.flag` and does nothing when it exists).
  - `*.preserve`: list of destination paths that must never be overwritten (read first).
  - `*.overwrite`: lines `source destination` (destination may contain `*` globs); read in sorted order, last mention of a destination wins; applied with `filecmp.cmp` then `cp source destination` when they differ. Example: `15-mintsystem.overwrite` copies `/usr/share/linuxmint/mintsystem/apt/official-package-repositories.pref` over `/etc/apt/preferences.d/official-package-repositories.pref`.
  - `*.menu`: verbs `hide`, `show`, `categories`, `onlyshowin`, `notshowin`, `exec`, `rename` that `sed -i` *other packages'* `.desktop` files. Changes are tracked by mtime in `/var/log/mintsystem.timestamps` so a file is re-edited only after its owning package rewrote it. Example: `15-mintsystem.menu`: `exec /usr/share/applications/steam.desktop sh -c 'STEAM_FRAME_FORCE_CLOSE=1 steam %U'`.
- Global switch: `/etc/linuxmint/mintSystem.conf` `[global] enabled=True`.
- When it runs: (a) `postinst configure`; (b) `postinst triggered` – `DEBIAN/triggers` declares `interest-noawait` on `/usr/share/linuxmint/adjustments`, `/etc/issue`, `/etc/lsb-release`, `/usr/lib/firefox`, `/usr/bin/firefox`, `/usr/share/applications/vino-preferences.desktop`, … so any package that ships or rewrites one of those paths re-runs the adjustments in the same dpkg run; (c) at boot via `mintsystem.service` → `/etc/init.d/mintsystem start`.
- Net effect: Mint edits files owned by other packages **without diversions**, re-applying after every update of the owner (file trigger) and at each boot. dpkg does not know about these edits (`dpkg --verify` reports them), and they are undone in the window between the owner's unpack and the trigger.

### 1.2 Ubuntu (`ubuntu-settings`)

[pkg] `ux/ubuntu-settings_24.04.6` (noble-updates) and `ux/ubuntu-settings_26.04.6` (resolute):
- One `usr/share/glib-2.0/schemas/10_ubuntu-settings.gschema.override`, using **per-desktop sections**: `[org.gnome.shell:ubuntu]`, `[org.gnome.desktop.interface:ubuntu]`, `[...:GNOME-Greeter]`, `[...:Unity]` (keys only apply when `XDG_CURRENT_DESKTOP` contains that name; verified in GLib source and by test, see 4.1).
- Session-specific `.desktop` overrides under `usr/share/ubuntu/applications/` (picked up because the Ubuntu session prepends `/usr/share/ubuntu` to `XDG_DATA_DIRS`).
- No `glib-compile-schemas` call of its own: libglib2.0-0t64 declares `interest-await /usr/share/glib-2.0/schemas` and recompiles in `postinst triggered` [pkg, local `/var/lib/dpkg/info/libglib2.0-0t64:amd64.triggers`].
- Taking over a stray file (quoted from `DEBIAN/postinst`): "Remove the obsolete (unpackaged) netplan config file (if unmodified), or moved it to .dpkg-backup (if modified). This isn't done with dpkg-maintscripts because those require the prior version was owned by the package (and this file is owned by nothing)." It compares `md5sum` with a known value `81c200b0e29eeb56c518a23eb78777ab`.
- Version scheme: `24.04.x` for noble, `26.04.x` for resolute (Launchpad API, published versions: `26.04.6 resolute`, `24.04.6 noble-updates`, `22.04.6 jammy`, …).

Flavours follow the same pattern: [pkg] `ux/xubuntu-default-settings_24.04.4_all`, `ux/ubuntucinnamon-environment_26.04.7_all`:
- Xubuntu puts **all Xfce defaults in its own XDG config dir `/etc/xdg/xdg-xubuntu/`** (xfconf `xfce-perchannel-xml/*.xml`, `xfce4/panel/default.xml`, `whiskermenu/defaults.rc`, menus, Thunar `uca.xml`) plus `/usr/share/xubuntu/applications`. The dirs are activated by `x11-common`'s `/etc/X11/Xsession.d/60x11-common_xdg_path` [pkg, local]: when `DESKTOP_SESSION` is set it prepends `/etc/xdg/xdg-$DESKTOP_SESSION` to `XDG_CONFIG_DIRS` and `/usr/share/$DESKTOP_SESSION` to `XDG_DATA_DIRS`. `usr/share/xsessions/xubuntu.desktop` (`Exec=startxfce4`, `DesktopNames=XFCE`) gives `DESKTOP_SESSION=xubuntu`. Result: no file of xfce4-panel/xfdesktop/thunar is touched, no diversion.
- `20_xubuntu-default-settings.gschema.override` (priority 20 = "derived distribution", per `dh_installgsettings(1)`).
- Run-once per-user work as an XDG autostart: `/etc/xdg/xdg-xubuntu/autostart/xdg-xubuntu-templates.desktop` → `/usr/share/xubuntu/templates/xdg-xubuntu-templates` (Python; keeps state in `~/.config/xubuntu/xdg-xubuntu-templates.cfg`).
- Retired conffiles cleaned with `dpkg-maintscript-helper rm_conffile`/`mv_conffile` (11 entries in preinst/postinst/postrm).
- Ubuntu Cinnamon `ubuntucinnamon-environment` (universe): `.desktop` shadows in `usr/share/cinnamon/applications/` (`mpv.desktop`, `gnome-session-properties.desktop`, …; `/usr/share/cinnamon` is prepended to `XDG_DATA_DIRS` for `DESKTOP_SESSION=cinnamon`), `10_ubuntucinnamon-environment.gschema.override` (`[org.cinnamon] app-menu-icon-name=…`, `[org.cinnamon.theme]`, `[org.nemo.desktop]`, …) and `usr/share/cinnamon/styles.d/00_yaru-cinnamon.styles`. Versions `24.04.3` (noble) / `26.04.7` (resolute).

### 1.3 Pop!_OS

[src] `git/pop-os_default-settings` (branches `master_jammy`, `master` (= noble line, 6.0.0 "Support 24.04"), `master_resolute` (7.0.0 "Support 26.04")) and `git/pop-os_desktop` (branches `master_noble`, `master_resolute`):
- `pop-desktop` (meta, in `pop-os/desktop`) carries the gsettings defaults: `debian/pop-desktop.gsettings-override`, installed with `dh_installgsettings --priority=50` (`debian/rules`), including `:GNOME-Greeter` sections. It also replaces Ubuntu's own metas: `Package: ubuntu-minimal` / `ubuntu-standard` are built from the same source as empty transitional packages, and `pop-container-runtime` has `Breaks/Replaces: ubuntu-minimal (<<2)`.
- `pop-default-settings` (`Essential: yes`, `Priority: required`) carries system files: apt prefs, sysctl, journald, udev, `/etc/pop-os/{os-release,lsb-release,issue,...}`.
- **os-release / issue / lsb-release via diversion + symlink** in `postinst configure`: `dpkg-divert --add --package pop-default-settings --rename --divert "$source.diverted" "$source"` then `ln --relative -s /etc/pop-os/os-release /etc/os-release` (also `/usr/lib/os-release`); `prerm remove` reverses it.
- **Per-user one-time changes via an autostart script with a version counter**: `/etc/xdg/autostart/pop-app-folders.desktop` → `/usr/bin/pop-app-folders`, state in `~/.cache/pop-app-folders` (`CACHE_VERSION`, steps `if [ "$CACHE_VERSION" -lt "6" ]; then … gsettings set …; echo "6" > "$CACHE_PATH"; fi`). The gsettings override in `pop-desktop` says: "These settings are overwritten in pop-os/default-settings usr/bin/pop-app-folders. To not change existing installs, this setting is left here and modified there."
- Per-series: **one branch per Ubuntu series** and a **major version per series** (5.x impish, 6.0.0 noble, 7.0.0 resolute).

### 1.4 Zorin OS

No GitHub repo; packages are on Launchpad `ppa:zorinos/stable` (Launchpad API: `zorin-os-default-settings 18.2.3 noble`, `17.4.3 jammy`, `16.3.7 focal`, `15.6.6 bionic`, `12.4.8 xenial` → **major version per series**). [src] `src/zorin/t/zorin-os-default-settings/debian/` (18.2.3):
- `debian/zorin-os-default-settings.gsettings-override` with `dh_installgsettings --priority=25`; `Conflicts: ubuntu-settings, xubuntu-default-settings`, `Replaces: libgtk-3-0`.
- `preinst`: `dpkg-divert --package zorin-os-default-settings --add --rename --divert /etc/gtk-3.0/settings.ini.real /etc/gtk-3.0/settings.ini` (a libgtk conffile!) and `/usr/lib/firefox/distribution/distribution.ini`; `postrm` removes the diversions on `remove|abort-install|disappear` (the Policy recipe).
- **Per-user upgrade edit inside postinst, version-gated, run as the user**: `if [ -n "$2" ] && dpkg --compare-versions "$2" lt 18.2.2; then update_libreoffice_profiles || true; fi`, where `update_libreoffice_profiles` walks `getent passwd` (uid ≥ 1000), checks the file is a regular file owned by the user, and runs `timeout 60 setpriv --reuid="$uid" --regid="$gid" --init-groups -- sed -i …` on `~/.config/libreoffice/4/user/registrymodifications.xcu` only if the old known string is present.
- Many `/etc/skel` files; changelog: "Handle Zorin OS 17 to 18 upgrades with new registry changes for LibreOffice 26.8".
- Rebuilds of Ubuntu packages live in a separate `ppa:zorinos/patches` (Launchpad API): `base-files 13ubuntu10.5+zorin1`, `casper 1.498+zorin2`, `ubiquity 24.04.5+zorin3`, `gnome-shell 46.0-0ubuntu6~24.04.18+zorin2`, `gsettings-desktop-schemas 46.1-0ubuntu1+zorin1`, `xfdesktop4 4.20.1-1ubuntu1~bpo24.04+zorin1`.

### 1.5 elementary OS

[src] `git/elementary_default-settings` (meson project, version 8.1.1; branch `deb-packaging` holds `debian/`; PPA version `8.1.1+r454+pkg318~ubuntu8.1`):
- `overrides/default-settings.gschema.override.in` with **every section scoped to the session**: `[org.gnome.desktop.interface:Pantheon]`, `[org.gnome.desktop.background:Pantheon]`, … (wallpaper path filled in at build time from meson options).
- `elementary-printer-test-page` diverts `/usr/share/cups/data/default-testpage.pdf` (preinst `dpkg-divert --add --rename`, postrm Policy recipe).
- `postinst`: `update-alternatives --set x-cursor-theme …`, `glib-compile-schemas`; `elementary-default-settings.maintscript`: `rm_conffile /etc/profile.d/gtk-csd.sh 6.0.0~` ….
- `Replaces: libgtk-3-0` (ships `/etc/gtk-*/settings.ini`).
- Flatpak "preinstall" directory + a `flatpak-preinstalld.service`; the postinst deletes the flag `/var/lib/flatpak/.preinstall-finished` *before* `#DEBHELPER#` so newly added default apps get installed on upgrade (comment in `debian/elementary-default-settings.postinst`).

### 1.6 How they change a default for *existing* installs (summary)

| Mechanism | Who | Reaches existing users? |
|---|---|---|
| gschema `.override` | all | Yes, for every key the user never wrote; no for keys already in the user's dconf (tested, 4.1). |
| Per-desktop override sections `[schema:Desktop]` | Ubuntu, elementary, Zorin, Pop | Same as above, only in that session. |
| File triggers re-applying edits to other packages' files | Mint (`mintsystem`) | Yes, system files. |
| Autostart script with per-user version stamp | Pop (`pop-app-folders`), Xubuntu (templates) | Yes, at next login, once per step. |
| postinst editing home dirs as the user, gated by `dpkg --compare-versions "$2"` | Zorin | Yes, at upgrade time. |
| `/etc/skel` | all | **No** (Policy 10.7.5: "no easy … mechanism for ensuring that the appropriate dotfiles are copied into the accounts of existing users"). |
| Cinnamon `settings-override.json` | Mint | Only for xlet keys the user does not have yet (4.4). |
| xfconf system channel XML in an XDG config dir | Xubuntu, Mint | Yes for properties the user never set; **not** for the panel (4.5). |

---

## 2. Changing files owned by another package

### 2.1 Debian Policy (v4.7.4.1, `policy/*.txt`) [doc]
- Two packages may not ship the same file unless one `Replaces` the other (Policy 7.6, `ch-relationships.txt`: "Overwriting files and replacing packages - Replaces"). `Replaces: foo (<< 1.2-3)` is for taking over files permanently; Zorin's and elementary's `Replaces: libgtk-3-0` is this use.
- Conffiles: "The maintainer scripts must not alter a conffile of any package, including the one the scripts belong to." (10.7.4). Shared config: one owner, others use the owner's tool. "Neither alternatives nor diversions are likely to be appropriate in this case; in particular, dpkg does not handle diverted conffiles well."
- A file handled by maintainer scripts "must not be listed as a conffile and must not be part of the package distribution", and the scripts must be idempotent and preserve local changes (10.7.3).
- Diversions (Policy appendix 7, `ap-pkg-diversions.txt`): add in `preinst` with `dpkg-divert --package X --add --rename --divert /path.real /path`; remove in `postrm` when `$1` is `remove`, `abort-install` or `disappear`; also handle `abort-upgrade` if the diversion was added in a given version.
- `/etc/skel` (10.7.5): "No other program should reference the files in /etc/skel" and it does not reach existing users.

### 2.2 dpkg-divert (tested)
[test] `dpkgtest/mk2.sh` + `run2.sh`: package `base` ships `/usr/share/cinn/applet.js`; `caram-patch` diverts it in `preinst` to `applet.js.real`, ships its own `applet.js`, declares `interest-noawait /usr/share/cinn` in `DEBIAN/triggers`. Output:
```
### upgrade base to 2.0
Unpacking base (2.0) over (1.0) ...
Processing triggers for caram-patch (1.0) ...
caram-patch postinst called with: triggered /usr/share/cinn
  triggered by: /usr/share/cinn ; upstream now: upstream applet 2.0
   /usr/share/cinn/applet.js: caram applet (patched)
   /usr/share/cinn/applet.js.real: upstream applet 2.0
### remove caram-patch
   /usr/share/cinn/applet.js: upstream applet 2.0
```
So: the owner's update lands in `.real`, our file stays, the trigger fires in the same dpkg run, and removal restores upstream cleanly. **Danger shown by the same output:** our shipped `applet.js` is still the copy made against upstream 1.0 – a whole-file replacement goes stale when the owner changes.

### 2.3 config-package-dev (Debathena) [pkg]
- Still in the archive: `config-package-dev 5.5` noble/universe, `5.5.2` resolute/universe (Launchpad API). Read from `ux/cpd` (`dh_configpackage(1)`, `config_package.pm`, `displace.sh.in`, `check-files.mk`).
- Operations: **displace** (divert to `FILE.<ext>-orig`, symlink `FILE` → `FILE.<ext>` that you ship), **hide** (divert away, no replacement), **transform** (displace where the replacement is generated *at build time* by running a command on the original: `"/etc/school.conf.debathena sed -e 's/Harvard/MIT/g'"`), `undisplace`/`unhide` to drop one later. Removal undoes everything.
- The transform source is read from **the build machine**: it "will check to make sure that the source file is owned by a Debian package and has not been modified locally" (`dpkg -S`, md5sums). On Launchpad this means `Build-Depends` on the package that owns the file, and the result is frozen to whatever version was in the build chroot – it does not follow later updates of the owner. "There is no 'untransform' operation."
- Symlink approach: if something else replaces the symlink, it prints `*** OMINOUS WARNING ***` rather than fixing it.

### 2.4 Triggers to re-apply after the owner updates
[doc] `deb-triggers(5)`: `interest-noawait <path>` (file trigger; activated when any package ships/removes files under that path), "noawait … should be used when the functionality provided by the trigger is not crucial". [pkg] Mint uses it (1.1.1), libglib uses `interest-await /usr/share/glib-2.0/schemas`. [test] shown in 2.2.
Limitations: the trigger runs after the owner's unpack/configure, so there is a short window with the upstream file; a file trigger does not tell you *which* package changed it.

### 2.5 Rebuilding the other package with a distro suffix
- Mint: `base-files 13ubuntu10mint22.3.0` (zena/upstream), `14ubuntu6mint27.0.2` (adrien), `firefox 162.0.1+linuxmint1`, `ubiquity 24.04.3+mint19` (in the 22.3 ISO manifest), whole Cinnamon stack. Mint pins its own repos: `official-package-repositories.pref`: `Pin: release o=linuxmint,c=upstream` `Pin-Priority: 700` [pkg].
- Zorin `ppa:zorinos/patches`: `+zorinN` appended to the Ubuntu version (list in 1.4).
- [test] Ordering pitfalls (`dpkg --compare-versions`): `13ubuntu10.1 > 13ubuntu10mint22.3.0` (an Ubuntu SRU beats Mint's rebuild unless pinned); `6.6.9+zena+caramos1 > 6.6.9+zena` but `< 6.6.10+zena` (Mint's next Cinnamon point release silently replaces a CaramOS rebuild).

### 2.6 Trade-offs for "a Cinnamon/Cinnamenu JS file patched by CaramOS"

| Option | Survives owner update? | Cost / risk |
|---|---|---|
| Edit in place (today's migrations; Mint's `.menu` style) | No by itself; needs a trigger or boot pass to re-apply | dpkg unaware (`dpkg --verify` flags it); window of upstream code after each update; patch may silently not apply. |
| Divert + ship whole replacement file | File kept, but **stale** vs new upstream (2.2) | Cinnamon JS modules of one version importing each other; a stale `applet.js` against new `utils.js` can break the menu. Needs a `Breaks: cinnamon (>= next)` or tight dependency to stay safe. |
| Divert + **regenerate in `postinst triggered`** (apply a patch/regex to `.real`, write result to the original path; don't ship that path) | Yes, regenerated in the same dpkg run | Must fail safe: if the patch no longer applies, write the untouched `.real` (or keep upstream) and log; Policy-compatible; `dpkg -S` shows the diversion. This is the closest to today's migration logic. |
| config-package-dev transform | No (frozen at build time) | Needs owner in Build-Depends; rebuild for every owner update. |
| Separate xlet with its own UUID (e.g. ship `caramenu@caramos`, set it in the panel default) | Yes – no file of another package is touched | Must keep it working against Cinnamon API changes; existing users need a one-time switch of `enabled-applets` (4.6). |
| Mint's own adjustments: ship `/usr/share/linuxmint/adjustments/NN-caramos.overwrite`/`.menu` (NN > 15) | Yes – mintsystem re-applies on its file triggers and at boot | Mint-native, no diversion; whole-file copy only (same staleness as divert+ship for code), `.menu` only for `.desktop` keys; depends on mintsystem (present in zena 8.6.5 and adrien 8.6.9). Good for logos/sounds/test page/`.desktop` tweaks, not for JS code. |
| Rebuild the owning package (`cinnamon …+caramos1`) | Only until Mint publishes the next version, unless pinned (2.5) | Every Mint Cinnamon update needs a CaramOS rebuild; Launchpad build of a large source. CaramOS already does this for `fcitx5` and a muffin test build. |
| Cinnamon `settings-override.json` | Yes (Cinnamon's own API) | Only changes setting *schemas/defaults*, not code. |

Note: `Cinnamenu@json` on CaramOS is installed by an ISO hook from Cinnamon Spices (`config/hooks/live/0170-cinnamon-task17-spices.hook.chroot`), i.e. no package owns it today. Packaging it under a CaramOS package (own copy, own UUID or same UUID) removes the "other package's file" problem entirely for that applet.

---

## 3. Taking over files a script already wrote

### 3.1 dpkg behaviour (tested)
[test] `dpkgtest/run1.sh`: a fake root already has script-written `/usr/share/demo/a.txt` (non-conffile path), `/etc/demo/b.conf` (different content) and `/etc/demo/c.conf` (identical content), owned by no package. Installing `demo 1.0` with `--force-confdef --force-confold`, then upgrading to 2.0:
```
Configuration file '/etc/demo/b.conf'
 ==> File on system created by you or by a script.
 ==> File also in package provided by package maintainer.
 ==> Keeping old config file as default.
   usr/share/demo/a.txt: pkg-a-v1            <- non-conffile: silently overwritten
   etc/demo/b.conf: script-wrote-b           <- kept
   etc/demo/b.conf.dpkg-dist: pkg-b-v1       <- package version parked
   etc/demo/c.conf: same                     <- identical: silently adopted
 status: /etc/demo/b.conf 6344e059…  (= md5 of the PACKAGE's file, not the one on disk)
### upgrade to 2.0
 ==> Modified (by you or by a script) since installation.
 ==> Package distributor has shipped an updated version.
 ==> Keeping old config file as default.
Installing new version of config file /etc/demo/c.conf ...
```
Conclusions:
1. A non-conffile path (anything outside `/etc` in a normal package) that exists but is unowned is **overwritten silently**. Only files owned by *another package* cause "trying to overwrite …" errors.
2. A conffile that exists with different content is treated as a user-modified file **forever**: with `--force-confold` (which CaramOS's `caramos-ota --system-update` uses, per its changelog) every future version goes to `.dpkg-dist` and the machine never gets the update. Without `--force-conf*`, dpkg prompts (and an unattended run with no terminal cannot answer; [doc] behaviour, not tested here).
3. Identical content is adopted cleanly.
Source confirmation [src] `src/dpkg/configure.c` (guillemj/dpkg main): for a conffile new to the package (`NEWCONFFILEFLAG`) with an existing different file, `useredited = 1; distedited = 1; what = conffoptcells[1][1] | CFOF_IS_NEW` = `CFO_PROMPT_KEEP`; `--force-confdef` then picks keep.

### 3.2 Tools
- `dpkg-maintscript-helper` [doc, `man dpkg-maintscript-helper`, dpkg 1.22.6]: `rm_conffile`, `mv_conffile`, `symlink_to_dir`, `dir_to_symlink`; all need `prior-version` (use `X~` of the version that makes the change). They only work for conffiles **the package owned before** (Ubuntu's own comment in 1.2 says exactly this). `rm_conffile` "can be replaced in most cases by the `remove-on-upgrade` flag in DEBIAN/conffiles (since dpkg 1.20.6)". Unmodified → removed; modified → kept as `.dpkg-bak`.
- `ucf` / `ucfr` [doc, `man ucf`, `/usr/bin/ucf`]: for files under `/etc` that the package does **not** ship as conffiles but installs from `/usr/share/<pkg>/` in `postinst`. It "provides facilities for transitioning a file that had not been provided conffile like protection … the transitioning facility is better than the one offered by dpkg". Key feature for CaramOS: historical checksums (`<newfile>.md5sum` file or `<newfile>.md5sum.d/` dir, or `--sum-file`): code comment "If we have a directory containing historical md5sums of this file in question, we should look and see if the currently installed file matches any of the old md5sums; in which case it can be silently replaced." Otherwise it asks via debconf; `UCF_FORCE_CONFFOLD`/`UCF_FORCE_CONFFNEW` force the answer. `ucfr` records which package owns the file; `ucf --purge` / `ucfr --purge` on purge. Debconf noninteractive answer defaults were not tested here.
- Hand-rolled equivalent (Ubuntu `ubuntu-settings` postinst, 1.2): compare md5 with known values; if it matches, delete it before dpkg installs the conffile (do this in `preinst` so dpkg sees "file absent" and installs the new conffile cleanly); otherwise leave it (dpkg will park the new one as `.dpkg-dist`) or move it aside to `.dpkg-backup`.

### 3.3 Detecting "the user changed it"
- For dpkg-owned files: `dpkg --verify <pkg>` / `debsums`; conffile hashes in `/var/lib/dpkg/status` (`Conffiles:` stanza, see test output).
- For files a CaramOS script wrote: only possible if CaramOS knows every checksum it ever wrote → keep a per-file list of historical md5sums in the source (ucf's `.md5sum.d/`), generated from the migrations' templates and from old ISOs.
- For dconf/gsettings: `gsettings get` vs `gsettings reset`/`dconf read` (empty = never written). A value equal to an old CaramOS default but explicitly written is indistinguishable from a user choice (4.1, test 5).

---

## 4. Per-user settings

### 4.1 gschema `.override` (tested)
[test] `gstest.sh` (own schema, keyfile backend):
```
1. defaults, 10_ and 20_ override: wallpaper='caram20.jpg'          <- higher name wins
2. per-desktop: X-Cinnamon='cinnamon-panel' XFCE='xfce-panel'
3. user set a value, then vendor default changed: 'user-picked.jpg' <- user value wins
4. after reset: 'caram20-v2.jpg'                                     <- new vendor default
5. value explicitly written equal to old default, default changed again: 'caram20-v2.jpg'  <- pinned
```
- Order: `glib-compile-schemas` sorts override file names with `strcmp` (`g_ptr_array_sort_values (overrides, compare_strings)`, [src] `src/glib/glib-compile-schemas.c:2298`); later files win. [test] `gstest2`: with Mint's **unprefixed** `mint-artwork.gschema.override` present, `90_caramos.gschema.override` **loses** ('mint.jpg') and `zz_caramos.gschema.override` wins ('caramzz.jpg'), because digits sort before letters. CaramOS's tree already has both `zz_caramos-ota.gschema.override` (wins) and `config/includes.chroot/usr/share/glib-2.0/schemas/99_caramos.gschema.override` (loses to mint-artwork for any key both set).
- [pkg] Overrides present in the Mint 22.3 Cinnamon image (`mintiso-cinn/`, from the squashfs): `10_cinnamon`, `10_gnome-terminal`, `10_gsettings-desktop-schemas`, `mint-artwork` – so today any CaramOS key that Mint also sets must live in a file sorting after `mint-artwork.gschema.override`.
- Per-desktop sections `[schema:DesktopName]`: [src] `gsettingsschema.c` looks up `XDG_CURRENT_DESKTOP` entries in `desktop_overrides`. Cinnamon sessions run with `X-Cinnamon` (CaramOS's own autostart files already use `OnlyShowIn=X-Cinnamon`), Xfce with `XFCE` (`DesktopNames=XFCE` in `xubuntu.desktop`). Lets one package carry both editions' defaults.
- `dh_installgsettings --priority NN` [doc]: "Higher values than ten can be used by derived distributions (20), blend distributions (50), or site-specific packages (90)." Not enough on Mint because of the unprefixed Mint file – install the file by hand with a `zz_`/name sorting after `mint-artwork`.
- Effect on existing users: the new default reaches every user who never wrote the key. Any migration that ran `gsettings set` with CaramOS's then-default has pinned that key for that user; later override changes will not reach them (test 5).
- Compilation is done by libglib's dpkg trigger; no postinst needed.

### 4.2 dconf system database [doc, `dconf(7)`]
- Profile `/etc/dconf/profile/user` lists `user-db:user` then `system-db:NAME`; keyfiles in `/etc/dconf/db/NAME.d/`, compiled by `dconf update`. "The user's personal database always takes the highest priority, followed by the system databases."
- Locks: `/etc/dconf/db/NAME.d/locks/*` make keys read-only for users (mandatory settings).
- Same interaction with existing user values as overrides (user-db wins) unless locked.
- Differences vs overrides: needs a profile file (CaramOS ships `/etc/dconf/profile/user` and `/etc/dconf/db/local.d/*` from the ISO overlay today), needs `dconf update` after every change (no dpkg trigger for it on noble: only `ibus.postinst` calls `dconf update` among installed packages on this host), and per CaramOS's own finding (memory note "dconf update crashes Cinnamon", verified 2026-10-12 on 1.0.20) **running `dconf update` while a Cinnamon 6.6.4 session is up makes Cinnamon restart**. Gschema overrides avoid that path.
- Use dconf system-db only for locks (school/lab "mandatory" settings), not for defaults.

### 4.3 Existing users: how distros do one-time per-user changes
- XDG autostart + per-user stamp (Pop `pop-app-folders` with `~/.cache/pop-app-folders` version counter; Xubuntu templates with `~/.config/xubuntu/…cfg`). Runs in the user's session with the user's dconf/D-Bus – the right context for `gsettings set` and for live changes (Cinnamon applies `org.cinnamon enabled-applets` changes live).
- postinst as root walking `getent passwd` and dropping privileges (`setpriv --reuid … --init-groups`, `timeout 60`), only for *file* edits in `$HOME` (Zorin). Cannot safely talk to each user's dconf-service from postinst.
- `/etc/skel` only for new users (Policy 10.7.5).
- Mint: no per-user migration mechanism in mintsystem (it only touches system files).

### 4.4 Cinnamon xlet defaults [src] `src/cinnamon/settings.js`, `xlet-settings.xml`
- Put `settings-override.json` next to an applet's `settings-schema.json` (Mint does this for `menu@cinnamon.org`). Keys can be replaced or patched with `"override-props"`.
- On change, the md5 of schema+override changes and `_doUpgrade` runs per user: "If the setting already exists, we want to use the old value. If not we use the default." Every user who ever loaded the applet has a stored `value` for every key (values are written at install time: `props.value = props.default`), so **new defaults reach only new keys / new users**. Changing an existing user's applet value needs a per-user step (edit `~/.config/cinnamon/spices/<uuid>/<id>.json` in the session, or the applet's own migration).
- Panel layout (`org.cinnamon enabled-applets`) is a gsettings key: override reaches users who never customised the panel.

### 4.5 Xfce
- Mint 22.3 Xfce: defaults are xfconf *system channels* in `/usr/share/mint-artwork/xfce/xfce4/xfconf/xfce-perchannel-xml/` reached through the `/etc/xdg/xdg-xfce` symlink (1.1). The panel layout is shipped as a system `xfce4-panel.xml` channel (62 properties), not as `panel/default.xml`.
- xfconf [src] `src/xfconf/be.c`: system channel files from all `XDG_CONFIG_DIRS` become `system_value`; the user file stores only `prop->value` (`write_node` writes the user value); reads fall back to the system value. So channel XML defaults in an XDG dir reach users who never set the property; `locked` attributes give kiosk locks.
- **xfce4-panel caveat** [src] `src/xfce4-panel/migrate-main.c`: when the panel channel has no layout it loads `xfce4/panel/default.xml` from the XDG config dirs and copies every property into the user's channel with `xfconf_channel_set_property` – frozen per user. With Mint's approach (layout as a system channel) properties stay system values until the panel or the user writes them, but the panel writes plugin ids/properties as soon as the user edits anything, so in practice a changed layout does not reach users who touched their panel. Changing an existing user's panel needs a per-user step (CaramOS's own note "Xfce Debian look": panel 4.18 loads Xfce's `default.xml` when `/panels` is missing – consistent with this code).
- Xubuntu's `/etc/xdg/xdg-<session>/` pattern (1.2) puts all of this in a directory no other package owns.

### 4.6 Applied to CaramOS's migrations (97 when this was written; 105 on 21/12)
The migrations in `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/` mix: system files under `/etc` (58 mention `/etc/`), Cinnamon code under `/usr/share/cinnamon/` (14), gsettings/dconf (23), per-user home edits (19), package installs (5). Mapping in the final section.

---

## 5. One source, two Ubuntu series on one Launchpad PPA

- Launchpad rule [doc] (`lpdocs/user_how-to_packaging_ppa-package-upload_.txt`): "Version numbers must be unique … each Ubuntu series must have a distinct package version … or uploads will conflict and be rejected." If the package needs rebuilding per series, "add a suffix of the series version to the version number. So … myapp_1.0-2~ppa1~ubuntu17.04.1 and for Ubuntu 16.04 myapp_1.0-2~ppa1~ubuntu16.04.1. (The exact spelling of the suffix is not very important, but it should be based on the series version rather than the series name, since series names aren't guaranteed to sort lexicographically.)" If the binary is identical for both series, upload once to the older series and **copy binaries** to the newer series instead (same version in both is then allowed).
- Ubuntu's own backports use `~24.04.1` (`autopkgtest 5.55~24.04.1` in noble-updates) [Launchpad API].
- [test] `dpkg --compare-versions`: `1.6.0-0caramos1~24.04.1 < 1.6.0-0caramos1~26.04.1 < 1.6.0-0caramos1`; `1.5.4.9-0caramos1 < 1.6.0-0caramos1~26.04.1`. Codename suffixes happen to work for noble<resolute but not in general (`6.6.9+zena` vs `6.6.9+mint27`: `+zena` is *greater*).
- What the distros do:
  - Ubuntu settings packages: version = series number (`24.04.x` / `26.04.x`) – separate upload per series from the same VCS with a series branch.
  - Pop: one git branch per series (`master_noble`, `master_resolute`), major version per series.
  - Zorin: major version per series (`18.x` noble, `17.x` jammy).
  - Mint: separate version streams per release from one branch (`mintsystem 8.6.5 zena`, `8.6.9 adrien`; changelog distribution field switches from `zena` to `adrien`); meta-packages carry `+mint22.3` / `+mint27`.
  - elementary: recipe-style `8.1.1+r454+pkg318~ubuntu8.1`.
- Per-series differences inside one source (options, all standard debhelper):
  - Build-time detection in `debian/rules`: `DEB_DISTRIBUTION`/`dpkg-parsechangelog -SDistribution` or `lsb_release -cs` in the build chroot (Launchpad builds in a chroot of the target series), then pass `-V'caramos:Series=…'` or `dh_gencontrol -- -Vcaramos:Depends=…` to fill `${caramos:Depends}` substvars in `debian/control`.
  - Per-series payload directories (`series/noble/`, `series/resolute/`) chosen in `override_dh_install`.
  - Runtime detection (read `/etc/os-release` `UBUNTU_CODENAME`) for scripts that must behave differently – keeps one arch:all binary that can be *copied* between series.
- Launchpad constraints relevant here (taken from CaramOS's own `.github/scripts/launchpad-like-build.sh` and AGENTS.md, which mimic the builders: no `gi`, `HOME=/sbuild-nonexistent`, `LC_ALL=C.UTF-8`; general Launchpad builder behaviour, not found in the manual pages fetched, so [doc/experience]): no network access during the build; `Architecture: all` packages are built once (on amd64 for this PPA); each series' build chroot only has that series' archive plus the PPA's own packages as dependencies; the Launchpad manual quoted above warns that Launchpad "may not be able to include all the dependencies of a source created for another distribution".

---

## 6. ISO building from packages, and converting existing installs

### 6.1 What the ISOs are built from
- **Linux Mint 22.3** [pkg, `mintiso/`]: `.disk/mkisofs` contains `-p "live-build 20230502; https://salsa.debian.org/live-team/live-build" -publisher "Linux Mint"`, i.e. Mint builds with Debian live-build; boot is casper (`grub.cfg`: `boot=casper … username=mint hostname=mint`). `casper/filesystem.manifest` (2005 packages) has `mint-meta-cinnamon 2025.12.15+mint22.3`, `mintsystem 8.6.5`, `casper 1.498`, `ubiquity 24.04.3+mint19`. `casper/filesystem.manifest-remove` (removed after install) lists `ubiquity*`, `ubiquity-slideshow-mint`, `mint-live-session`, `casper`-side tools, `gparted`, `boot-repair`, language packs not chosen, `grub-efi-amd64-signed`, `shim-signed`. Mint's ISO builder itself is not public. Installers in the repos: `ubiquity 24.04.3+mint19` (zena/upstream) and `26.04.0+mint20` (adrien/upstream), and `live-installer` (LMDE's installer) is also in both `main` components (zena 2025.03.28, adrien 2026.12.14.1); which one the Mint 27 ISO uses was not checked (no 27 ISO examined).
- **Ubuntu** [src] `git/livecd-rootfs` (Launchpad git, `ubuntu/master`, 27.04.3): flavours are selected by seeds → tasks/metapackages (`add_task install minimal standard ${PROJECT}-desktop`), layered squashfs (`do_layered_desktop_image`); flavour-specific image hooks are tiny – Ubuntu Cinnamon/Xubuntu have only `03-initramfs-enforcement.chroot` (casper/initramfs layering). Everything visual is in packages.
- **Pop!_OS** [src] `git/pop-os_iso` (`config/pop-os/24.04.mk`, `mk/chroot.mk`): debootstrap → `apt install systemd cosmic-term linux-system76 pop-desktop` → `POST_DISTRO_PKGS` → purge `RM_PKGS` (`snapd`, `ubuntu-session`, `unattended-upgrades`, …) → live-only `LIVE_PKGS` (`casper`, `pop-installer-casper`, `distinst`, `gparted`) → package pool for offline install → squashfs + grub. Build-time only: apt sources/keys for the image, kernelstub config, removing a casper script, setting the version for initial-setup, rebuilding initramfs, apt/appstream/fwupd caches, ISO volume label.
- **elementary OS** [src] `git/elementary_os`: 8.x (noble) used live-build (`livebuild` branch: package lists `elementary-desktop elementary-minimal elementary-standard`, live list `elementary-live`, hooks for removing blacklisted seed packages, apparmor, `.disk/info`, and reverting live-build's `os-release` diversion); `main` moved to mkosi images for 9.0 on resolute.

### 6.2 What still has to be done at image time (common to all)
- Bootloader on the medium (GRUB/isolinux config, theme, kernel cmdline `boot=casper`, `.disk/info`, volume label).
- casper/initramfs: live-session user/hostname, `filesystem.manifest(-remove)`, `filesystem.size`, squashfs compression and block size.
- Live-only packages and their removal list (installer, slideshow, live session helpers).
- Installer branding that the installer reads from the medium (Mint's ubiquity takes the product name from `.disk/info`; CaramOS's own debrand hook exists for this).
- Locale generation and caches you want precomputed (CaramOS found `vi_VN` precompiled saves ~60 s on slow PCs).
- Everything else – os-release, Plymouth theme, GRUB distributor, wallpapers, gsettings, xfconf, apps – can be packages. Note `os-release` options: Pop diverts and symlinks (`/etc/pop-os/os-release`), Mint and Zorin rebuild `base-files` (`13ubuntu10mint22.3.0`, `13ubuntu10.5+zorin1`); a rebuilt `base-files` has to be re-done for every Ubuntu SRU of base-files (2.5).

### 6.3 Converting an existing install into the derivative
- Pop: installing `pop-default-settings` *is* the conversion: its `postinst` diverts os-release/issue/lsb-release, rewrites `/etc/apt/sources.list` entries to `apt.pop-os.org`, adds DEB822 sources and runs `apt-manage modify system --default-mirror …`. `pop-desktop` replaces `ubuntu-minimal`/`ubuntu-standard` with its own empty transitional packages so they can be removed.
- Zorin: no published conversion; the settings package `Conflicts: ubuntu-settings, xubuntu-default-settings`.
- Mint: no Ubuntu→Mint conversion. Release-to-release is `mintupgrade` [src] `git/linuxmint_mintupgrade` (2026.12.17.1, `constants_mint.py`: ORIGIN `zena`/`noble` → DESTINATION `adrien`/`resolute`): checks, repoints repos (DEB822 with Signed-By), simulates `dist-upgrade` and refuses if any of `IMPORTANT_PACKAGES` (`mint-meta-cinnamon`, `mintsystem`, `cinnamon`, …) would be removed, then installs per-edition additions (`PACKAGES_ADDITIONS_CINNAMON = ["velocitty"]`, `…_XFCE = ["xfce-polkit"]`), removals, purges new orphans, installs `linux-generic`.
- For CaramOS: (a) a 22.3 machine becomes "package-managed CaramOS" by installing `caramos-desktop-<edition>` from the existing PPA (the meta pulls the settings packages; their postinsts adopt files written by old migrations, see section 3); (b) 22.3→27 goes through `mintupgrade` + a CaramOS step that adds the resolute PPA series and re-installs the CaramOS meta (CaramOS packages must be in `IMPORTANT`-like checks of its own, because mintupgrade purges "new orphans" not in any repository).

---

## 7. Testing

- **piuparts** [pkg] `ux/piuparts` (1.6.0build1, from resolute; **noble has no piuparts**: Launchpad shows `noble Release 1.3 Deleted`). Three tests: install+purge; install from archive then upgrade to the given .debs; and a **distribution upgrade test** when `-d` is given several times ("sets up the chroot with the first distribution named, then upgrades it to each successive one"). Relevant options: `-D ubuntu`, `--extra-repo`, `--testdebs-repo`, `--docker-image`, `--schroot`, `--existing-chroot`, `--install-remove-install`. It debootstraps plain Ubuntu, so for CaramOS it checks the packages' own scripts (adoption, diversions, triggers, purge) but not the Mint layer unless given a Mint-based chroot/docker image.
- **autopkgtest** (noble 5.34 / noble-updates 5.55~24.04.1, resolute 5.55): `debian/tests/control` tests run against the installed package; restrictions such as `needs-root`, `isolation-machine` (VM) for session tests. Ubuntu's infrastructure runs them for archive packages; PPAs do not get them automatically – run with `autopkgtest … -- qemu`/`lxd` in CI.
- **lintian** (noble 2.117.0ubuntu1.6, resolute 2.129.0ubuntu2.2): general policy/packaging checks on the built .deb; already used by Zorin and elementary (both ship `lintian-overrides`). Which specific tags it raises for diversions/maintscripts was not checked here [doc].
- **Upgrade from previous release**: no public Mint tooling found; piuparts multi-`-d` and VM tests are the practical tools. CaramOS's existing VM workflow (fresh install of the latest ISO, snapshot, apply update) is the closest to real; add: (1) a VM restored from each old ISO (1.0.x, 1.3.x, 1.5.x) upgraded to the new packages, (2) the same after a user customised settings, (3) zena→adrien via mintupgrade.
- Cheap local checks that need no root (used in this research): `fakeroot dpkg --root=DIR --admindir=DIR/var/lib/dpkg --force-not-root --force-script-chrootless` with `DPKG_ROOT` respected by `dpkg-divert` – enough to unit-test diversion/trigger/adoption logic of maintainer scripts in CI.

---

## Recommended pattern for CaramOS

### Packages to create (one source package `caramos-desktop`, arch:all, several binaries)
1. `caramos-desktop-cinnamon`, `caramos-desktop-xfce` – metas like `mint-meta-*`: Depends on `mint-meta-<edition>`, `caramos-settings-common`, `caramos-settings-<edition>`, `caramos-ota`, `caramos-app-center`, fcitx5-lotus, fonts, apps from `config/packages.txt`. No payload. Edition identity like `mint-info-*` (`caramos-info-<edition>`, `Provides: caramos-info`).
2. `caramos-settings-common` – system files: `/etc` drop-ins (`apt.conf.d`, `sysctl.d`, `sudoers.d`, `lightdm.conf.d`, `polkit` rules), `/usr/share/glib-2.0/schemas/zz_caramos.gschema.override` (named to sort after `mint-artwork.gschema.override`; per-desktop sections `[…:X-Cinnamon]` / `[…:XFCE]`; merge today's `99_caramos` and `zz_caramos-ota` keys here), mimeapps, os-release handling, the per-user step runner (below).
3. `caramos-settings-cinnamon` – Cinnamon specifics: `styles.d/zz_caramos.styles`, `settings-override.json` files for xlets CaramOS does not own, CaramOS-owned applets/extensions shipped as files (Cinnamenu and the Task17 spices currently installed by hook 0170 → package them; ideally under CaramOS UUIDs so no other package's file is touched).
4. `caramos-settings-xfce` – Xfce defaults in a **CaramOS XDG config dir placed before Mint's**: `/etc/xdg/xdg-xfce` is already taken (a symlink owned by `mint-artwork`, 1.1), so ship `/etc/xdg/caramos-xfce/` (xfconf channel XMLs, panel layout, whiskermenu `defaults.rc`, Thunar `uca.xml`, autostart) plus an `/etc/X11/Xsession.d/61caramos-xdg-path` snippet that prepends it to `XDG_CONFIG_DIRS` when `DESKTOP_SESSION=xfce` (for Cinnamon the session-named dir is free: the 22.3 Cinnamon image has sessions `cinnamon.desktop` and `cinnamon2d.desktop` and no `/etc/xdg/xdg-cinnamon*`, so `/etc/xdg/xdg-cinnamon/` and `/etc/xdg/xdg-cinnamon2d/` (symlink) can be shipped directly, plus `.desktop` shadows in `/usr/share/cinnamon/applications/`, which is first in `XDG_DATA_DIRS` in a `cinnamon` session – exactly what `ubuntucinnamon-environment` does with `usr/share/cinnamon/applications/mpv.desktop` etc.). Mint's directory stays in the chain after it, so only keys CaramOS sets differ. Alternative: a CaramOS session file `caramos-xfce.desktop` (then `60x11-common_xdg_path` adds `/etc/xdg/xdg-caramos-xfce` itself, but Mint's `xdg-xfce` drops out of the chain and LightDM's remembered session of existing users must be switched). Before building it, check in a running CaramOS Xfce and Cinnamon session that `XDG_CONFIG_DIRS` starts with `/etc/xdg/xdg-xfce` / `xdg-cinnamon` (i.e. LightDM goes through `/etc/X11/Xsession` and sets `DESKTOP_SESSION`) – the package contents show the wiring, a live session was not checked here. Mint's adjustments do not touch Xfce files (1.1).
5. `caramos-branding` – Plymouth theme, GRUB distributor, wallpapers, logos, LightDM greeter config (via `/usr/share/lightdm/*.conf.d` or `/etc/lightdm/*.conf.d` drop-ins), `/etc/linuxmint`-independent os-release: prefer **diversion + symlink like Pop** (`dpkg-divert --rename /etc/os-release` and `/usr/lib/os-release` → `/usr/lib/caramos/os-release`) over rebuilding `base-files` (which loses to every Ubuntu SRU of base-files, 2.5) – but keep `ID_LIKE`/`UBUNTU_CODENAME` so Mint tools and `mintupgrade` still work.
6. Overwrites of other packages' non-code files (start-here/distributor logos in every icon theme, login sounds, printer test page, `.desktop` Exec/NoDisplay/Categories): use **Mint's adjustments** from a CaramOS package – `/usr/share/linuxmint/adjustments/20-caramos.overwrite` and `20-caramos.menu` (read after Mint's `15-*`; for `.overwrite` the last mention of a destination wins). Mint already overwrites `distributor-logo`/`start-here` in *every* icon theme (`15-mint-logos.overwrite`), so a CaramOS logo has to be applied the same way or Mint's comes back at the next boot or trigger.
7. `caramos-cinnamon-patches` (only if a real code patch of a Mint-owned file remains) – divert + regenerate in `postinst triggered` (`interest-noawait` on the owner's directory), patch applied to `.real`, fall back to upstream untouched if it does not apply, `Breaks:` nothing, log to the journal. Prefer shipping own xlets over this.
8. Keep `caramos-ota` for the OTA UI/timers; its migration runner shrinks to the per-user runner + legacy-adoption.

### Mechanism per kind of change
| Kind (today's migrations) | Package mechanism |
|---|---|
| New/changed file CaramOS fully owns (`/etc/*.d/caramos-*`, `/usr/share/caramos/*`) | Ship it. Under `/etc` it becomes a conffile: **first adopt** what a migration wrote (next row). |
| File a migration/hook already wrote, now shipped | `preinst install/upgrade`: if md5 ∈ known historical list → `rm`; else leave it (dpkg keeps it, new file as `.dpkg-dist`) and log. For files that must keep tracking CaramOS updates although users may edit them, use `ucf` with a `.md5sum.d/` history instead of a conffile. Never ship as a conffile a path whose script-written copy differs, because `--force-confold` (used by `caramos-ota --system-update`) will freeze it. |
| Default of a gsettings key | `zz_caramos.gschema.override` (+ per-desktop sections). Stop writing defaults with `gsettings set`. Reaches every user who never touched the key. |
| Change for users who already have a value (panel layout, applet values, look switch) | Per-user step runner: XDG autostart `caramos-user-update.desktop` + `~/.local/state/caramos/user-steps` stamp (Pop pattern), steps shipped as files in `/usr/share/caramos/user-steps/NNNN-name`, each idempotent and guarded by "still equals an old CaramOS default". Runs in the session (gsettings live, no `dconf update`). Accounts with no CaramOS state yet (new users, fresh installs) are stamped at the latest step on first run, because they already get the new defaults. |
| Files in `$HOME` that must change at upgrade even without a login | postinst as root with `setpriv` per user + `timeout`, gated by `dpkg --compare-versions "$2" lt X` (Zorin pattern). Use sparingly. |
| Cinnamon xlet defaults | `settings-override.json` for new keys/users; per-user step for existing values. |
| Xfce defaults | XDG config dir channel XMLs; per-user step for the panel (copied per user at first login). |
| Mandatory settings (labs) | dconf `system-db` + `locks/` in a separate `caramos-lab-policy` package; run `dconf update` only when no session is active, or at next boot via a oneshot unit (Cinnamon crash note). |
| Edits to `.desktop` files of other packages (hide/rename/exec) | Ship a same-name `.desktop` in a data dir that comes earlier in `XDG_DATA_DIRS` (Ubuntu's `/usr/share/ubuntu/applications`, Xubuntu's `/usr/share/xubuntu/applications` pattern: `/usr/share/$DESKTOP_SESSION` is prepended by `60x11-common_xdg_path`; on Cinnamon that is `/usr/share/cinnamon/applications/`, as `ubuntucinnamon-environment` uses; on Mint Xfce `/usr/share/xfce/applications/`). Mint's `.menu` sed + file-trigger approach is the fallback for cases a shadow copy cannot cover. |
| Install/remove packages | Meta Depends / `Conflicts`; removals of Mint defaults via the meta's `Conflicts` only if Mint metas allow it, otherwise a one-shot `caramos-ota` task. |

### Versioning across noble/resolute
- Same git branch; `debian/changelog` per series generated at upload time.
- Version `X.Y.Z[.N]-0caramosK~24.04.1` for noble and `…~26.04.1` for resolute when the content differs; if the arch:all binary is identical, upload to noble only and **copy binaries** to resolute in the PPA (Launchpad's recommended path) with plain `X.Y.Z-0caramosK`. The CaramOS release number (`x.y.z.n`, AGENTS.md) maps to the upstream part; `-0caramosK` stays for "rebuild with no change on the machine".
- Series differences: build-time `dpkg-parsechangelog -SDistribution` → substvars (`${caramos:Mint-Depends}`) and per-series payload dirs; runtime checks of `UBUNTU_CODENAME` in scripts.
- Rebuilt third-party packages (fcitx5, muffin, cinnamon if ever) use `<upstream-version>+caramosN` and an APT pin for the PPA (Mint's `Pin-Priority: 700` pattern), with a CI check that alerts when Mint publishes a newer version. (Note, 21/12: the APT pin was not adopted; the owner chose to keep no pin, as today. See design.md 4.1.2.)

### What stays build-time (ISO only)
GRUB/isolinux menus on the medium, `.disk/info`, volume label, casper options, live user, squashfs settings (128K blocks), `filesystem.manifest-remove`, installer branding that ubiquity (or live-installer, if Mint 27's ISO switches) reads from the medium, locale precompile, `apt` caches. The ISO build becomes: extract Mint ISO → `apt install caramos-desktop-<edition>` from the PPA (plus local .debs for unreleased changes) → image-only steps → repack. Hooks 0100/0200/0900 shrink to image-only work; 0150 (fcitx5-lotus) and 0170 (spices) become package dependencies.

### Order of work suggested
1. Build `caramos-settings-*` with adoption logic and a historical-checksum list per file (generate from current migrations + 1.0/1.3/1.5 ISOs).
2. Unit-test maintainer scripts with the `fakeroot dpkg --root` harness in PR checks; piuparts (resolute container, `-D ubuntu`) for install/purge; VM upgrade tests from old ISOs.
3. Ship through the existing PPA to 22.3 machines, migrations marked "superseded by package" (runner skips them when the package is installed).
4. Then the resolute series and the 27 ISO.

### Claims verified vs documentation
- Verified in package contents: Mint 22.3 Cinnamon and Xfce images (squashfs read in place: sessions, `/etc/xdg`, `mint-artwork.list`, schema overrides), Mint metas, mint-artwork control/scripts/file list, mintsystem adjustments code and triggers, mint-info, mint-themes, Mint pin file, Mint 22.3 ISO metadata; ubuntu-settings (noble/resolute), xubuntu-default-settings, ubuntucinnamon-environment, x11-common XDG script, libglib triggers; config-package-dev; piuparts man page.
- Verified in source repos: Pop default-settings/desktop/iso, elementary default-settings/os, Zorin default-settings source package, mintupgrade, livecd-rootfs, Cinnamon settings.js, GLib compile/lookup, xfconf backend, xfce4-panel migrate, dpkg configure.c.
- Verified by local test: unowned-file adoption by dpkg (non-conffile overwrite; conffile kept + `.dpkg-dist` + recorded package hash; identical adopted), diversion + file trigger on owner upgrade and clean removal, gschema override ordering (incl. unprefixed Mint name), per-desktop sections, user value precedence and pinning, version orderings.
- Documentation only: Debian Policy rules, `dconf(7)` profiles/locks, `dpkg-maintscript-helper` and `ucf` behaviour (not run), Launchpad versioning/network/arch:all rules, autopkgtest/lintian use, ucf debconf noninteractive defaults (not checked), the Cinnamon `dconf update` crash (CaramOS's own earlier finding).
