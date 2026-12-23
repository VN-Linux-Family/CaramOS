# Owners of every file the 1.7 packages take over (phase 0, item 4)

Checked on 2026-12-20, and again with thirteen more paths on 2026-12-22 and with thirteen on 2026-12-23 (those of
CaramOS 1.6.0, which these images do not have yet but for one), in the root file systems of the two released
1.5.4 ISOs, `CaramOS-1.5.4-cinnamon-amd64.iso` and `CaramOS-1.5.4-xfce-amd64.iso`. The paths are those of
[takeover-paths.txt](takeover-paths.txt) (515 paths; its header says where they come from and what is left out). For
each path and ISO:

- **kind**: `f` file, `d` directory, `l` symlink, `-` absent from the image;
- **owner**: the packages whose `/var/lib/dpkg/info/*.list` names the path (— for none), and the diversion if
  there is one (`local` is a `dpkg-divert --local`);
- **conffile**: `yes` when a package's `info/*.conffiles` lists it.

Made with [`tools/qa/file_owners.py`](../../../tools/qa/file_owners.py), no root needed:

```bash
python3 -I tools/qa/file_owners.py CaramOS-1.5.4-cinnamon-amd64.iso docs/caramos-1.7-packages/research/takeover-paths.txt
python3 -I tools/qa/file_owners.py CaramOS-1.5.4-xfce-amd64.iso docs/caramos-1.7-packages/research/takeover-paths.txt
```

Run once more at the end of phase 2c, on 2026-12-23, over the same 515 paths: no row differs, so this is the final
table. What 1.x writes beyond this list, on these images, is only inside files of Mint: `mint-logo.plymouth` and the
texts of Mint's tools (`/usr/{lib,share}/linuxmint/mint*`, 109 translations among them). No CaramOS package ships any
of them; the rows of `packages/caramos-desktop/tests/data/coverage-2c.tsv` whose task ends in `+` say what happens to
each.

A path below a symlinked directory is looked up where the link leads (`Tela-circle-light/symbolic` is a link to
`../Tela-circle/symbolic`), so its kind is that of the file there. dpkg's `/lib` and `/usr/lib` spellings both count.

This is what an ISO install starts with. A 1.x machine installed from an older ISO and brought up to date by the
migrations has the same files plus those of migrations released after 1.5.4 (marked "unreleased" or absent below);
the adoption tables of design 4.5 still need the checksums of every old ISO and migration.

## Counts per class

| Class | Cinnamon | Xfce | What phase 2 does with it |
|---|---|---|---|
| Paths listed | 515 | 515 | |
| Absent from the image | 108 | 105 | nothing to adopt on these images: the other edition's files; files of later migrations; the English live session that 1.6.0 brought; paths design 4.1 adds; files a hook or a migration removes or moves away where it finds them (`/etc/xdg/autostart/ibus*.desktop`; `/etc/xdg/autostart-disabled/` is made only when there is one to move, and these images had none); files only other machines have: older installs (`Cinnamenu@json/3.2/applet.js`, the `/usr/local/bin/caramos-fcitx5-*` that v1_0_9 removes) or a set-up lab (`/etc/veyon/keys`); what the build lost (the 16 Tela-circle logos, `Watermark@germanfr`) |
| **Owned by no package** (present) | 365 | 373 | adopt by checksum or ship as is (design 4.5, step 3) |
| — of them regular files under `/etc` | 43 | 62 | become conffiles once a package ships them: `.caramos-adopt` (design 4.5) |
| **Owned by a Mint or Ubuntu package** | 40 | 35 | divert or leave (design 4.2, B); listed below |
| Owned by caramos-ota | 2 | 2 | leave in caramos-ota (design 4.1.4); listed below |
| **Conffiles of another package** | 9 | 9 | divert and put the pristine copy back, or leave (design 4.1.1, 4.5); listed below |
| **Real directories** | 38 | 41 | must never become symlinks (design 4.2); listed below |
| — of them owned by no package | 34 | 37 | |
| Symlinks | 13 | 14 | dpkg does not treat a symlink as a conffile |
| Diverted | 0 | 1 | `goa.monitor` (local diversion by migration 20261119100200) |

## What this shows

- **The identity files match design 4.1.1 on both ISOs.** `/etc/os-release` is base-files' symlink to
  `/usr/lib/os-release`; `/etc/lsb-release`, `/etc/issue` and `/etc/issue.net` are base-files conffiles;
  `/etc/linuxmint/info` is a conffile of `mint-info-cinnamon` on the Cinnamon ISO and of `mint-info-xfce` on the
  Xfce one; `/etc/default/grub.d/50_linuxmint.cfg` is a conffile of `ubuntu-system-adjustments`.
- **Only four other conffiles are touched:** `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf`
  (`mint-artwork`, sed by hook 0100-g), `/etc/skel/.bashrc` and `/etc/skel/.profile` (`bash`, sed by hook 0100-i)
  and `/etc/systemd/zram-generator.conf` (`systemd-zram-generator`, migration v1_0_3). Every other `/etc` path is
  owned by no package, `/etc/default/grub` included: grub-pc writes it through ucf (`/var/lib/ucf/registry`), and
  no `.list` names it.
- **Inventory caveat 3 resolved:** `/etc/lightdm/slick-greeter.conf` and `/etc/firefox/policies/policies.json`
  are owned by no package (slick-greeter ships `/usr/share/lightdm/lightdm.conf.d/90-slick-greeter.conf`), and so
  is `/etc/xdg/autostart/org.fcitx.Fcitx5.desktop` (fcitx5 ships only `/usr/share/applications/...`), so all three
  are adopted, not diverted. `/etc/linuxmint/info` is a mint-info conffile (above). The Xfce
  `whiskermenu-1.rc` that migration 20261210200000 writes in `/etc/xdg/xfce4/panel/` is absent on 1.5.4.
- **Mint and Ubuntu files that hooks and migrations edit in place** (to divert or leave): the cinnamon-common
  files that `cinnamon_patches.py` patches (Cinnamon ISO), `nemo.desktop`, `change-background.nemo_action`,
  `mint-artwork.gschema.override`, the Plymouth theme folder, the distro-info CSVs, mintreport's `app.py` and
  `mintreport.ui`, `mint-remove-application`, the Xfce plugin `.desktop` files and the two Mint folders that
  migration v1_0_2 rewrites with sed (`/usr/share/linuxmint`, `/usr/lib/linuxmint`).
- **`/usr/share/icons/Bibata-Modern-Classic` belongs to `mint-cursor-themes`** (148 entries). Hook 0100-c unpacks
  the fetched Bibata 2.0.6 over it. `caramos-branding` cannot ship files there without a file conflict with
  `mint-cursor-themes`: Mint's own Bibata is either kept, or the fetched one goes under another name.
- **Two overlay files are caramos-ota's:** `/usr/share/pixmaps/caramos-logo.png` and
  `/usr/share/icons/hicolor/512x512/apps/caramos-logo.png`. During 1.x they stay in caramos-ota only (design
  4.1.4), so the packages leave them out.
- **The overlay's 16 Tela-circle logo icons are absent on both ISOs** (`/usr/share/icons/Tela-circle/{scalable,
  symbolic}/{apps,places}/{caramos-logo,caramos-logo-symbolic,linuxmint-logo-ring-symbolic,start-here}.svg`):
  the overlay is copied before the hooks run, and hook 0100-c installs Tela afterwards. Today's machines show
  Tela's own icons for these names.
- **Real directories** (design 4.2): `/etc/xdg/caramos-xfce` and its five subfolders (Xfce), `/etc/xdg/xdg-cinnamon`
  and `/etc/xdg/xdg-cinnamon/autostart` (both editions: migration 20261010120100 runs on Xfce too),
  `/etc/skel/Desktop`, the fetched themes, icons and fonts, the spices and Nemo actions, `/usr/share/caramos`,
  `/usr/share/backgrounds/caramos`, `/usr/share/plymouth/themes/caramos`, `/boot/grub/themes/caramos`. None may be
  shipped as a symlink. `/etc/xdg/xdg-cinnamon2d`, `/usr/share/cinnamon/applications` and `/usr/share/cinnamon2d`
  are absent on both ISOs, so the packages can create them.
- **Other facts for phase 2:** on the Cinnamon ISO, `cinnamon-background-properties/linuxmint.xml` is moved aside
  by migration 20260804223346 while dpkg still lists it (owned by `mint-artwork`); on the Xfce ISO `goa.monitor`
  is diverted to `goa.monitor.distrib` (local). Cinnamenu has two version folders, `4.0` and `5.8`;
  `caramosSearch.js` of migration 20261203100000 is only in `5.8`, and the `3.2` folder that migration
  20260803120000 patches is absent. The spice `Watermark@germanfr` is absent: hook 0170
  did not find it at the pinned commit.

## The small classes

Each path with its owners and the ISOs where the class applies.

### Owned by a Mint or Ubuntu package

- `/etc/os-release`: base-files (Cinnamon and Xfce)
- `/usr/lib/os-release`: base-files (Cinnamon and Xfce)
- `/etc/lsb-release`: base-files (Cinnamon and Xfce)
- `/etc/issue`: base-files (Cinnamon and Xfce)
- `/etc/issue.net`: base-files (Cinnamon and Xfce)
- `/etc/linuxmint/info`: mint-info-cinnamon (Cinnamon), mint-info-xfce (Xfce)
- `/usr/share/applications/ubiquity.desktop`: ubiquity-frontend-gtk (Cinnamon and Xfce)
- `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json`: cinnamon-common (Cinnamon)
- `/usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg`: mint-artwork (Cinnamon and Xfce)
- `/usr/share/ubiquity-slideshow/slides/index.html`: ubiquity-slideshow-mint (Cinnamon and Xfce)
- `/usr/share/ubiquity-slideshow/slides/updates.html`: ubiquity-slideshow-mint (Cinnamon and Xfce)
- `/usr/share/ubiquity-slideshow/slides/welcome.html`: ubiquity-slideshow-mint (Cinnamon and Xfce)
- `/usr/share/ubiquity-slideshow/slideshow.conf`: ubiquity-slideshow-mint (Cinnamon and Xfce)
- `/usr/share/icons/Bibata-Modern-Classic`: mint-cursor-themes (Cinnamon and Xfce)
- `/usr/share/distro-info/ubuntu.csv`: distro-info-data (Cinnamon and Xfce)
- `/usr/share/distro-info/debian.csv`: distro-info-data (Cinnamon and Xfce)
- `/usr/share/glib-2.0/schemas/mint-artwork.gschema.override`: mint-artwork (Cinnamon and Xfce)
- `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf`: mint-artwork (Cinnamon and Xfce)
- `/usr/share/applications/nemo.desktop`: nemo (Cinnamon and Xfce)
- `/etc/skel/.bashrc`: bash (Cinnamon and Xfce)
- `/etc/skel/.profile`: bash (Cinnamon and Xfce)
- `/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js`: cinnamon-common (Cinnamon)
- `/etc/default/grub.d/50_linuxmint.cfg`: ubuntu-system-adjustments (Cinnamon and Xfce)
- `/usr/share/plymouth/themes`: plymouth, plymouth-theme-spinner, plymouth-theme-ubuntu-text, ubuntu-system-adjustments (Cinnamon and Xfce)
- `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js`: cinnamon-common (Cinnamon)
- `/usr/share/cinnamon-background-properties/linuxmint.xml`: mint-artwork (Xfce)
- `/usr/share/cinnamon-background-properties/linuxmint-wallpapers.xml`: mint-backgrounds-wallpapers (Cinnamon and Xfce)
- `/usr/share/gnome-background-properties/linuxmint-wallpapers.xml`: mint-backgrounds-wallpapers (Cinnamon and Xfce)
- `/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py`: cinnamon-common (Cinnamon)
- `/usr/share/gvfs/remote-volume-monitors/goa.monitor`: gvfs-backends (Cinnamon)
- `/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js`: cinnamon-common (Cinnamon)
- `/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js`: cinnamon-common (Cinnamon)
- `/usr/share/cinnamon/js/misc/inputMethod.js`: cinnamon-common (Cinnamon)
- `/usr/share/nemo/actions/change-background.nemo_action`: nemo-data (Cinnamon and Xfce)
- `/usr/share/xfce4/panel/plugins/whiskermenu.desktop`: xfce4-whiskermenu-plugin (Xfce)
- `/usr/share/xfce4/panel/plugins/docklike.desktop`: xfce4-docklike-plugin (Xfce)
- `/usr/share/xfce4/panel/plugins/systray.desktop`: xfce4-panel (Xfce)
- `/usr/share/cinnamon/js/ui/panel.js`: cinnamon-common (Cinnamon)
- `/usr/bin/mint-remove-application`: mint-common (Cinnamon and Xfce)
- `/usr/share/linuxmint`: mint-artwork, mint-common, mint-translations, mintbackup, mintchat, mintdrivers, mintinstall, mintlocale, mintmenu, mintreport, mintsystem, mintupdate, mintwelcome, ubuntu-system-adjustments (Cinnamon), mint-artwork, mint-common, mint-translations, mintbackup, mintchat, mintdesktop, mintdrivers, mintinstall, mintlocale, mintreport, mintsystem, mintupdate, mintwelcome, ubuntu-system-adjustments (Xfce)
- `/usr/lib/linuxmint`: mint-common, mintbackup, mintdrivers, mintinstall, mintlocale, mintmenu, mintreport, mintsources, mintsysadm, mintsystem, mintupdate, mintwelcome (Cinnamon), mint-common, mintbackup, mintdesktop, mintdrivers, mintinstall, mintlocale, mintreport, mintsources, mintsysadm, mintsystem, mintupdate, mintwelcome (Xfce)
- `/etc/systemd/zram-generator.conf`: systemd-zram-generator (Cinnamon and Xfce)
- `/usr/lib/linuxmint/mintreport/app.py`: mintreport (Cinnamon and Xfce)
- `/usr/share/linuxmint/mintreport/mintreport.ui`: mintreport (Cinnamon and Xfce)

### Conffiles of another package

- `/etc/lsb-release`: base-files (Cinnamon and Xfce)
- `/etc/issue`: base-files (Cinnamon and Xfce)
- `/etc/issue.net`: base-files (Cinnamon and Xfce)
- `/etc/linuxmint/info`: mint-info-cinnamon (Cinnamon), mint-info-xfce (Xfce)
- `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf`: mint-artwork (Cinnamon and Xfce)
- `/etc/skel/.bashrc`: bash (Cinnamon and Xfce)
- `/etc/skel/.profile`: bash (Cinnamon and Xfce)
- `/etc/default/grub.d/50_linuxmint.cfg`: ubuntu-system-adjustments (Cinnamon and Xfce)
- `/etc/systemd/zram-generator.conf`: systemd-zram-generator (Cinnamon and Xfce)

### Real directories

- `/etc/caramos-app-center`: no package (Cinnamon and Xfce)
- `/usr/share/backgrounds/caramos`: no package (Cinnamon and Xfce)
- `/usr/share/caramos`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/common-assets`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/menu`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/panel`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/light-assets`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/menu`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/misc`: no package (Cinnamon and Xfce)
- `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/switch`: no package (Cinnamon and Xfce)
- `/etc/xdg/caramos-xfce`: no package (Xfce)
- `/etc/xdg/caramos-xfce/autostart`: no package (Xfce)
- `/etc/xdg/caramos-xfce/xfce4`: no package (Xfce)
- `/etc/xdg/caramos-xfce/xfce4/panel`: no package (Xfce)
- `/etc/xdg/caramos-xfce/xfce4/xfconf`: no package (Xfce)
- `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml`: no package (Xfce)
- `/usr/share/package-data-downloads.disabled`: no package (Cinnamon and Xfce)
- `/usr/share/icons/Tela-circle`: no package (Cinnamon and Xfce)
- `/usr/share/icons/Tela-circle-light`: no package (Cinnamon and Xfce)
- `/usr/share/icons/Tela-circle-dark`: no package (Cinnamon and Xfce)
- `/usr/share/icons/Bibata-Modern-Classic`: mint-cursor-themes (Cinnamon and Xfce)
- `/usr/share/fonts/truetype/be-vietnam-pro`: no package (Cinnamon and Xfce)
- `/usr/share/themes/Cinnamon-Delight`: no package (Cinnamon and Xfce)
- `/usr/share/icons/Cinnamon-Delight-Icons`: no package (Cinnamon and Xfce)
- `/usr/share/cinnamon/applets/Cinnamenu@json`: no package (Cinnamon)
- `/usr/share/cinnamon/applets/weather@mockturtl`: no package (Cinnamon)
- `/usr/share/cinnamon/extensions/blur-overview@nailfarmer.nailfarmer.com`: no package (Cinnamon)
- `/usr/share/cinnamon/extensions/cinnamon-dynamic-wallpaper@TobiZog`: no package (Cinnamon)
- `/usr/share/nemo/actions/copy-path-to-clipboard@claudiux`: no package (Cinnamon and Xfce)
- `/usr/share/nemo/actions/create-desktop-shortcut@anaximeno`: no package (Cinnamon and Xfce)
- `/usr/share/nemo/actions/send-with-kdeconnect@rcalixte`: no package (Cinnamon and Xfce)
- `/usr/share/plymouth/themes`: plymouth, plymouth-theme-spinner, plymouth-theme-ubuntu-text, ubuntu-system-adjustments (Cinnamon and Xfce)
- `/usr/share/plymouth/themes/caramos`: no package (Cinnamon and Xfce)
- `/etc/skel/Desktop`: no package (Cinnamon and Xfce)
- `/etc/skel/.local/share/locale`: no package (Cinnamon and Xfce)
- `/boot/grub/themes/caramos`: no package (Cinnamon and Xfce)
- `/usr/share/backgrounds/CaramOS`: no package (Xfce)
- `/usr/share/linuxmint`: mint-artwork, mint-common, mint-translations, mintbackup, mintchat, mintdrivers, mintinstall, mintlocale, mintmenu, mintreport, mintsystem, mintupdate, mintwelcome, ubuntu-system-adjustments (Cinnamon), mint-artwork, mint-common, mint-translations, mintbackup, mintchat, mintdesktop, mintdrivers, mintinstall, mintlocale, mintreport, mintsystem, mintupdate, mintwelcome, ubuntu-system-adjustments (Xfce)
- `/usr/lib/linuxmint`: mint-common, mintbackup, mintdrivers, mintinstall, mintlocale, mintmenu, mintreport, mintsources, mintsysadm, mintsystem, mintupdate, mintwelcome (Cinnamon), mint-common, mintbackup, mintdesktop, mintdrivers, mintinstall, mintlocale, mintreport, mintsources, mintsysadm, mintsystem, mintupdate, mintwelcome (Xfce)
- `/etc/xdg/xdg-cinnamon`: no package (Cinnamon and Xfce)
- `/etc/xdg/xdg-cinnamon/autostart`: no package (Cinnamon and Xfce)

### Owned by caramos-ota

- `/usr/share/icons/hicolor/512x512/apps/caramos-logo.png`: caramos-ota (Cinnamon and Xfce)
- `/usr/share/pixmaps/caramos-logo.png`: caramos-ota (Cinnamon and Xfce)

### Listed by dpkg but absent from the image

- `/usr/share/cinnamon-background-properties/linuxmint.xml`: mint-artwork (Cinnamon)
- `/usr/share/gvfs/remote-volume-monitors/goa.monitor`: gvfs-backends (Xfce)

## Every path

| Path | Cinnamon: kind | owner | conffile | Xfce: kind | owner | conffile |
|---|---|---|---|---|---|---|
| `/etc/os-release` | l | base-files |  | l | base-files |  |
| `/usr/lib/os-release` | f | base-files |  | f | base-files |  |
| `/etc/lsb-release` | f | base-files | yes | f | base-files | yes |
| `/etc/issue` | f | base-files | yes | f | base-files | yes |
| `/etc/issue.net` | f | base-files | yes | f | base-files | yes |
| `/etc/linuxmint/info` | f | mint-info-cinnamon | yes | f | mint-info-xfce | yes |
| `/etc/caramos-app-center` | d | — |  | d | — |  |
| `/etc/caramos-app-center/first-run` | f | — |  | f | — |  |
| `/etc/dconf/db/local.d/00-caramos-theme` | f | — |  | f | — |  |
| `/etc/dconf/db/local.d/01-caramos-task17-panel` | f | — |  | f | — |  |
| `/etc/dconf/db/local.d/02-caramos-screenshot-keys` | f | — |  | f | — |  |
| `/etc/dconf/db/local.d/03-caramos-clipboard-key` | f | — |  | f | — |  |
| `/etc/dconf/profile/user` | f | — |  | f | — |  |
| `/etc/default/locale` | l | — |  | l | — |  |
| `/etc/hostname` | f | — |  | f | — |  |
| `/etc/lightdm/slick-greeter.conf` | f | — |  | f | — |  |
| `/etc/localtime` | l | — |  | l | — |  |
| `/etc/profile.d/caramos-fcitx5.sh` | f | — |  | f | — |  |
| `/etc/skel/.config/autostart/flameshot.desktop` | f | — |  | f | — |  |
| `/etc/skel/.config/cinnamon/.gitkeep` | f | — |  | f | — |  |
| `/etc/skel/.config/cinnamon/spices/sound@cinnamon.org/sound@cinnamon.org.json` | f | — |  | f | — |  |
| `/etc/skel/.config/environment.d/90-fcitx5-lotus.conf` | f | — |  | f | — |  |
| `/etc/skel/.config/fcitx5/conf/lotus.conf` | f | — |  | f | — |  |
| `/etc/skel/.config/fcitx5/profile` | f | — |  | f | — |  |
| `/etc/skel/.config/mimeapps.list` | f | — |  | f | — |  |
| `/etc/skel/.icons/.gitkeep` | f | — |  | f | — |  |
| `/etc/skel/.linuxmint/mintwelcome/norun.flag` | f | — |  | f | — |  |
| `/etc/skel/.themes/.gitkeep` | f | — |  | f | — |  |
| `/etc/skel/.xinputrc` | f | — |  | f | — |  |
| `/etc/skel/Desktop/nemo.desktop` | f | — |  | f | — |  |
| `/etc/systemd/system/multi-user.target.wants/caramos-live-english.service` | - |  |  | - |  |  |
| `/etc/timezone` | f | — |  | f | — |  |
| `/etc/xdg/autostart/caramos-theme.desktop` | f | — |  | f | — |  |
| `/etc/xdg/autostart/org.fcitx.Fcitx5.desktop` | f | — |  | f | — |  |
| `/usr/bin/caramos-theme-apply` | f | — |  | f | — |  |
| `/usr/lib/caramos` | - |  |  | - |  |  |
| `/usr/lib/caramos/live-english` | - |  |  | - |  |  |
| `/usr/lib/caramos/typing-off.sh` | - |  |  | - |  |  |
| `/usr/lib/systemd/system/caramos-live-english.service` | - |  |  | - |  |  |
| `/usr/lib/ubiquity/target-config/50caramos_root_label` | f | — |  | f | — |  |
| `/usr/lib/ubiquity/target-config/60caramos_language` | - |  |  | - |  |  |
| `/usr/share/applications/ubiquity.desktop` | f | ubiquity-frontend-gtk |  | f | ubiquity-frontend-gtk |  |
| `/usr/share/backgrounds/caramos` | d | — |  | d | — |  |
| `/usr/share/backgrounds/caramos/.gitkeep` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0001.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0002.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0003.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0004.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0005.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0006.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0007.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0008.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0009.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0010.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0011.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0012.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0013.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0014.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0015.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0016.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0017.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0018.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0019.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0020.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0021.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0022.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0023.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0024.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0025.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0026.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0027.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0028.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0029.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0030.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0031.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0032.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0033.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0034.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0035.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/animation-0036.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/bullet.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/caramos-dark.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/caramos-light.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/caramos-wallpaper.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/default.jpg` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/default.png` | l | — |  | l | — |  |
| `/usr/share/backgrounds/caramos/elegant-lotus-drawing-stockcake.jpg` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/entry.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/lock.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/plymouth-logo.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/splash.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0001.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0002.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0003.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0004.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0005.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0006.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0007.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0008.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0009.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0010.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0011.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0012.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0013.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0014.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0015.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0016.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0017.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0018.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0019.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0020.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0021.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0022.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0023.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0024.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0025.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0026.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0027.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0028.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0029.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/throbber-0030.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/wallpaper.jpg` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/wallpaper2.png` | f | — |  | f | — |  |
| `/usr/share/backgrounds/caramos/watermark.png` | f | — |  | f | — |  |
| `/usr/share/caramos` | d | — |  | d | — |  |
| `/usr/share/caramos/.gitkeep` | f | — |  | f | — |  |
| `/usr/share/caramos/ascii-logo-color.ansi` | f | — |  | f | — |  |
| `/usr/share/caramos/ascii-logo.txt` | f | — |  | f | — |  |
| `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json` | f | cinnamon-common |  | f | — |  |
| `/usr/share/glib-2.0/schemas/99_caramos.gschema.override` | f | — |  | f | — |  |
| `/usr/share/icons/Tela-circle/scalable/apps/caramos-logo-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/scalable/apps/caramos-logo.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/scalable/apps/linuxmint-logo-ring-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/scalable/apps/start-here.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/scalable/places/caramos-logo-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/scalable/places/caramos-logo.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/scalable/places/linuxmint-logo-ring-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/scalable/places/start-here.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/apps/caramos-logo-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/apps/caramos-logo.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/apps/linuxmint-logo-ring-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/apps/start-here.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/places/caramos-logo-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/places/caramos-logo.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/places/linuxmint-logo-ring-symbolic.svg` | - |  |  | - |  |  |
| `/usr/share/icons/Tela-circle/symbolic/places/start-here.svg` | - |  |  | - |  |  |
| `/usr/share/icons/hicolor/128x128/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/128x128/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/16x16/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/22x22/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/24x24/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/256x256/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/32x32/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/48x48/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/apps/caramos-logo.png` | f | caramos-ota |  | f | caramos-ota |  |
| `/usr/share/icons/hicolor/512x512/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/512x512/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/apps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/64x64/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/apps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/apps/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/apps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/apps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/places/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/places/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/places/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/96x96/places/start-here.png` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/scalable/apps/caramos-logo-symbolic.svg` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/scalable/apps/caramos-logo.svg` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/scalable/apps/linuxmint-logo-ring-symbolic.svg` | f | mint-artwork |  | f | mint-artwork |  |
| `/usr/share/icons/hicolor/scalable/apps/start-here.svg` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/scalable/places/caramos-logo-symbolic.svg` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/scalable/places/caramos-logo.svg` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/scalable/places/linuxmint-logo-ring-symbolic.svg` | f | — |  | f | — |  |
| `/usr/share/icons/hicolor/scalable/places/start-here.svg` | f | — |  | f | — |  |
| `/usr/share/pixmaps/.gitkeep` | f | — |  | f | — |  |
| `/usr/share/pixmaps/caramos-lockup.png` | f | — |  | f | — |  |
| `/usr/share/pixmaps/caramos-logo-full.png` | f | — |  | f | — |  |
| `/usr/share/pixmaps/caramos-logo-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/pixmaps/caramos-logo.png` | f | caramos-ota |  | f | caramos-ota |  |
| `/usr/share/pixmaps/caramos.png` | f | — |  | f | — |  |
| `/usr/share/pixmaps/linuxmint-logo-ring-symbolic.png` | f | — |  | f | — |  |
| `/usr/share/pixmaps/mintubiquity.png` | f | — |  | f | — |  |
| `/usr/share/pixmaps/start-here.png` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/cinnamon.css` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/menu` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/menu/menu-separator.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/add-workspace-active.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/add-workspace-hover.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/add-workspace.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/bg.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/calendar-arrow-left-hover.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/calendar-arrow-left.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/calendar-arrow-right-hover.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/calendar-arrow-right.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/close-active.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/close-hover.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/close.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/corner-ripple.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/desklet-header.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/desklet.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/osd.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/overview-hover.png` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/overview.png` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/misc/trash-icon.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/panel` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/panel/activities-active.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/panel/activities.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/panel/window-list-active-bottom.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/common-assets/panel/window-list-active-top.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox/checkbox-checked-focused.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox/checkbox-checked.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox/checkbox-unchecked-focused.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox/checkbox-unchecked.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox/radio-checked.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/checkbox/radio-unchecked.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/menu` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/menu/menu-hover.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/menu/menu.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/menu/submenu.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/misc` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/misc/button-box.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/misc/message.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/misc/modal.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/switch` | d | — |  | d | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/switch/switch-off.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/light-assets/switch/switch-on.svg` | f | — |  | f | — |  |
| `/usr/share/themes/CaramOS-Light/cinnamon/thumbnail.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/apps.html` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/community.html` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/en/apps.html` | - |  |  | - |  |  |
| `/usr/share/ubiquity-slideshow/slides/en/community.html` | - |  |  | - |  |  |
| `/usr/share/ubiquity-slideshow/slides/en/updates.html` | - |  |  | - |  |  |
| `/usr/share/ubiquity-slideshow/slides/en/welcome.html` | - |  |  | - |  |  |
| `/usr/share/ubiquity-slideshow/slides/en/windows_apps.html` | - |  |  | - |  |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/Facebook_Logo_(2019).png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/Icon_of_Zalo.svg.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/animation-0036.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/fcitx-lotus-README.svg` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/github.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/google-chrome-web-browser-logo-computer-icons-chrome.jpg` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/onlyoffice.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/splash.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/icons-app/wps.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/index.html` | f | ubiquity-slideshow-mint |  | f | ubiquity-slideshow-mint |  |
| `/usr/share/ubiquity-slideshow/slides/l10n/vi/README` | - |  |  | - |  |  |
| `/usr/share/ubiquity-slideshow/slides/link/slideshow.css` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/screenshots/bg.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/screenshots/caramos-logo.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/screenshots/splash.png` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/updates.html` | f | ubiquity-slideshow-mint |  | f | ubiquity-slideshow-mint |  |
| `/usr/share/ubiquity-slideshow/slides/vietnamese.html` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slides/welcome.html` | f | ubiquity-slideshow-mint |  | f | ubiquity-slideshow-mint |  |
| `/usr/share/ubiquity-slideshow/slides/windows_apps.html` | f | — |  | f | — |  |
| `/usr/share/ubiquity-slideshow/slideshow.conf` | f | ubiquity-slideshow-mint |  | f | ubiquity-slideshow-mint |  |
| `/etc/X11/Xsession.d/61caramos-xfce` | - |  |  | f | — |  |
| `/etc/dconf/db/local.d/03-caramos-xfce-nm-applet` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce` | - |  |  | d | — |  |
| `/etc/xdg/caramos-xfce/autostart` | - |  |  | d | — |  |
| `/etc/xdg/caramos-xfce/autostart/org.fcitx.Fcitx5.desktop` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce-mimeapps.list` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4` | - |  |  | d | — |  |
| `/etc/xdg/caramos-xfce/xfce4/helpers.rc` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/panel` | - |  |  | d | — |  |
| `/etc/xdg/caramos-xfce/xfce4/panel/default.xml` | - |  |  | l | — |  |
| `/etc/xdg/caramos-xfce/xfce4/panel/docklike.rc` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf` | - |  |  | d | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml` | - |  |  | d | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-keyboard-shortcuts.xml` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-power-manager.xml` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml` | - |  |  | f | — |  |
| `/etc/xdg/xfce4/panel/whiskermenu-1.rc` | - |  |  | - |  |  |
| `/usr/local/share/applications/thunar.desktop` | - |  |  | f | — |  |
| `/usr/share/xfce4/helpers/nemo.desktop` | - |  |  | f | — |  |
| `/usr/share/package-data-downloads` | - |  |  | - |  |  |
| `/usr/share/package-data-downloads.disabled` | d | — |  | d | — |  |
| `/usr/share/icons/Tela-circle` | d | — |  | d | — |  |
| `/usr/share/icons/Tela-circle-light` | d | — |  | d | — |  |
| `/usr/share/icons/Tela-circle-dark` | d | — |  | d | — |  |
| `/usr/share/icons/Bibata-Modern-Classic` | d | mint-cursor-themes |  | d | mint-cursor-themes |  |
| `/usr/share/fonts/truetype/be-vietnam-pro` | d | — |  | d | — |  |
| `/etc/locale.gen` | f | — |  | f | — |  |
| `/etc/locale.conf` | f | — |  | f | — |  |
| `/etc/hosts` | f | — |  | f | — |  |
| `/usr/share/distro-info/ubuntu.csv` | f | distro-info-data |  | f | distro-info-data |  |
| `/usr/share/distro-info/debian.csv` | f | distro-info-data |  | f | distro-info-data |  |
| `/usr/share/glib-2.0/schemas/mint-artwork.gschema.override` | f | mint-artwork |  | f | mint-artwork |  |
| `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf` | f | mint-artwork | yes | f | mint-artwork | yes |
| `/usr/share/applications/nemo.desktop` | f | nemo |  | f | nemo |  |
| `/etc/skel/.bashrc` | f | bash | yes | f | bash | yes |
| `/etc/skel/.profile` | f | bash | yes | f | bash | yes |
| `/etc/skel/.config/dconf/user` | - |  |  | - |  |  |
| `/etc/caramos-customized` | f | — |  | f | — |  |
| `/etc/apt/keyrings/fcitx5-lotus.gpg` | f | — |  | f | — |  |
| `/etc/apt/sources.list.d/fcitx5-lotus.list` | f | — |  | f | — |  |
| `/etc/skel/.config/fcitx5/config` | f | — |  | f | — |  |
| `/etc/xdg/autostart/ibus.desktop` | - |  |  | - |  |  |
| `/etc/xdg/autostart/ibus-daemon.desktop` | - |  |  | - |  |  |
| `/etc/xdg/autostart-disabled` | - |  |  | - |  |  |
| `/etc/xdg/autostart-disabled/ibus.desktop` | - |  |  | - |  |  |
| `/etc/xdg/autostart-disabled/ibus-daemon.desktop` | - |  |  | - |  |  |
| `/usr/local/bin/caramos-fcitx5-lotus-enable` | f | — |  | f | — |  |
| `/etc/xdg/autostart/caramos-fcitx5-lotus-enable.desktop` | f | — |  | f | — |  |
| `/usr/share/themes/Cinnamon-Delight` | d | — |  | d | — |  |
| `/usr/share/themes/Cinnamon-Delight/gtk-3.0/gtk.css` | f | — |  | f | — |  |
| `/usr/share/themes/Cinnamon-Delight/cinnamon/cinnamon.css` | f | — |  | f | — |  |
| `/usr/share/icons/Cinnamon-Delight-Icons` | d | — |  | d | — |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json` | d | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/icon.png` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/icon-symbolic.png` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/icon.png` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/icon-symbolic.png` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/4.0/settings-schema.json` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/settings-schema.json` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/3.2/applet.js` | - |  |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/applet.js` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/appsview.js` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/categoriesview.js` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/display.js` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/utils.js` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/Cinnamenu@json/5.8/caramosSearch.js` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/weather@mockturtl` | d | — |  | - |  |  |
| `/usr/share/cinnamon/extensions/blur-overview@nailfarmer.nailfarmer.com` | d | — |  | - |  |  |
| `/usr/share/cinnamon/extensions/cinnamon-dynamic-wallpaper@TobiZog` | d | — |  | - |  |  |
| `/usr/share/cinnamon/extensions/Watermark@germanfr` | - |  |  | - |  |  |
| `/usr/share/nemo/actions/copy-path-to-clipboard@claudiux` | d | — |  | d | — |  |
| `/usr/share/nemo/actions/copy-path-to-clipboard@claudiux.nemo_action` | f | — |  | f | — |  |
| `/usr/share/nemo/actions/create-desktop-shortcut@anaximeno` | d | — |  | d | — |  |
| `/usr/share/nemo/actions/create-desktop-shortcut@anaximeno.nemo_action` | f | — |  | f | — |  |
| `/usr/share/nemo/actions/send-with-kdeconnect@rcalixte` | d | — |  | d | — |  |
| `/usr/share/nemo/actions/send-with-kdeconnect@rcalixte.nemo_action` | f | — |  | f | — |  |
| `/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js` | f | cinnamon-common |  | - |  |  |
| `/etc/default/grub` | f | — |  | f | — |  |
| `/etc/default/grub.d/50_linuxmint.cfg` | f | ubuntu-system-adjustments | yes | f | ubuntu-system-adjustments | yes |
| `/usr/share/plymouth/themes` | d | plymouth, plymouth-theme-spinner, plymouth-theme-ubuntu-text, ubuntu-system-adjustments |  | d | plymouth, plymouth-theme-spinner, plymouth-theme-ubuntu-text, ubuntu-system-adjustments |  |
| `/etc/profile.d/caramos-fetch.sh` | f | — |  | f | — |  |
| `/usr/local/bin/neofetch` | f | — |  | f | — |  |
| `/usr/share/plymouth/themes/caramos` | d | — |  | d | — |  |
| `/usr/share/plymouth/themes/caramos/caramos.plymouth` | f | — |  | f | — |  |
| `/usr/share/plymouth/themes/default.plymouth` | l | — |  | l | — |  |
| `/etc/alternatives/default.plymouth` | l | — |  | l | — |  |
| `/etc/dconf/db/local.d/90-caramos-three-dock-taskbar` | - |  |  | - |  |  |
| `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js` | f | cinnamon-common |  | - |  |  |
| `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js.caramos-running-dot-backup` | f | — |  | - |  |  |
| `/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js.caramos-hover-backup` | f | — |  | - |  |  |
| `/usr/share/backgrounds/caramos/01-paper-dawn-2k.jpg` | f | — |  | - |  |  |
| `/usr/share/backgrounds/caramos/02-indigo-night-2k.jpg` | f | — |  | - |  |  |
| `/usr/share/backgrounds/caramos/03-sage-mist-2k.jpg` | f | — |  | - |  |  |
| `/usr/share/backgrounds/caramos/04-terracotta-cutout-2k.jpg` | f | — |  | - |  |  |
| `/usr/share/backgrounds/caramos/05-glass-aurora-2k.jpg` | f | — |  | - |  |  |
| `/usr/share/cinnamon-background-properties/caramos.xml` | f | — |  | - |  |  |
| `/usr/share/cinnamon-background-properties/linuxmint.xml` | - | mint-artwork |  | f | mint-artwork |  |
| `/usr/share/cinnamon-background-properties/linuxmint-wallpapers.xml` | f | mint-backgrounds-wallpapers |  | f | mint-backgrounds-wallpapers |  |
| `/usr/share/gnome-background-properties/linuxmint-wallpapers.xml` | f | mint-backgrounds-wallpapers |  | f | mint-backgrounds-wallpapers |  |
| `/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py` | f | cinnamon-common |  | - |  |  |
| `/etc/skel/Desktop` | d | — |  | d | — |  |
| `/usr/local/bin/Zalo.AppImage` | - |  |  | - |  |  |
| `/usr/share/applications/zalo.desktop` | - |  |  | - |  |  |
| `/boot/grub/themes/caramos` | d | — |  | d | — |  |
| `/etc/default/grub.d/60_caramos-theme.cfg` | f | — |  | f | — |  |
| `/etc/systemd/system/caramos-fcitx5-lotus-system-enable.service` | f | — |  | f | — |  |
| `/etc/systemd/system/multi-user.target.wants/caramos-fcitx5-lotus-system-enable.service` | l | — |  | l | — |  |
| `/etc/systemd/system/fcitx5-lotus-server@.service` | - |  |  | - |  |  |
| `/usr/local/sbin/caramos-fcitx5-lotus-system-enable` | f | — |  | f | — |  |
| `/etc/skel/Desktop/caramos-app-center.desktop` | f | — |  | f | — |  |
| `/etc/skel/Desktop/mintinstall.desktop` | - |  |  | - |  |  |
| `/etc/X11/Xsession.d/60caramos-prime-gtk-visuals` | f | — |  | f | — |  |
| `/etc/xdg/fcitx5/conf/classicui.conf` | f | — |  | f | — |  |
| `/etc/systemd/system/earlyoom.service.d/caramos.conf` | f | — |  | f | — |  |
| `/usr/local/libexec/caramos-evolution-alarm-notify` | f | — |  | f | — |  |
| `/etc/skel/.config/autostart/copyq.desktop` | - |  |  | - |  |  |
| `/etc/skel/.local/share/locale` | d | — |  | d | — |  |
| `/usr/share/backgrounds/CaramOS` | - |  |  | d | — |  |
| `/etc/xdg/caramos-xfce/autostart/blueman.desktop` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/autostart/mintreport.desktop` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/autostart/print-applet.desktop` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/autostart/xiccd.desktop` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/autostart/org.gnome.Evolution-alarm-notify.desktop` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/autostart/mintupdate.desktop` | - |  |  | - |  |  |
| `/usr/local/libexec/caramos-blueman-applet` | - |  |  | f | — |  |
| `/usr/share/gvfs/remote-volume-monitors/goa.monitor` | f | gvfs-backends |  | - | gvfs-backends (diverted: local) |  |
| `/usr/share/gvfs/remote-volume-monitors/goa.monitor.distrib` | - |  |  | f | — |  |
| `/etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-notifyd.xml` | - |  |  | f | — |  |
| `/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js` | f | cinnamon-common |  | - |  |  |
| `/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js` | f | cinnamon-common |  | - |  |  |
| `/usr/share/cinnamon/js/misc/inputMethod.js` | f | cinnamon-common |  | - |  |  |
| `/usr/share/icons/Tela-circle-light/symbolic/status/fcitx-lotus-default.svg` | l | — |  | l | — |  |
| `/usr/share/icons/Tela-circle-light/symbolic/status/fcitx-lotus-off-default.svg` | l | — |  | l | — |  |
| `/usr/share/icons/Tela-circle-light/symbolic/status/fcitx-lotus-emoji-default.svg` | l | — |  | l | — |  |
| `/usr/share/icons/Tela-circle-dark/symbolic/status/fcitx-lotus-default-black.svg` | l | — |  | l | — |  |
| `/usr/share/icons/Tela-circle-dark/symbolic/status/fcitx-lotus-off-default-black.svg` | l | — |  | l | — |  |
| `/usr/share/icons/Tela-circle-dark/symbolic/status/fcitx-lotus-emoji-default-black.svg` | l | — |  | l | — |  |
| `/etc/veyon/keys` | - |  |  | - |  |  |
| `/etc/firefox/policies/policies.json` | f | — |  | f | — |  |
| `/var/lib/lightdm/.config/gtk-3.0/gtk.css` | - |  |  | - |  |  |
| `/usr/share/nemo/actions/change-background.nemo_action` | f | nemo-data |  | f | nemo-data |  |
| `/etc/xdg/xdg-cinnamon/autostart/mintupdate.desktop` | - |  |  | - |  |  |
| `/usr/local/share/applications/mintupdate.desktop` | - |  |  | - |  |  |
| `/usr/share/xfce4/panel/plugins/whiskermenu.desktop` | - |  |  | f | xfce4-whiskermenu-plugin |  |
| `/usr/share/xfce4/panel/plugins/whiskermenu.desktop.distrib` | - |  |  | - |  |  |
| `/usr/share/xfce4/panel/plugins/docklike.desktop` | - |  |  | f | xfce4-docklike-plugin |  |
| `/usr/share/xfce4/panel/plugins/docklike.desktop.distrib` | - |  |  | - |  |  |
| `/usr/share/xfce4/panel/plugins/systray.desktop` | - |  |  | f | xfce4-panel |  |
| `/usr/share/xfce4/panel/plugins/systray.desktop.distrib` | - |  |  | - |  |  |
| `/usr/share/cinnamon/js/ui/panel.js` | f | cinnamon-common |  | - |  |  |
| `/usr/bin/mint-remove-application` | f | mint-common |  | f | mint-common |  |
| `/usr/bin/mint-remove-application.distrib` | - |  |  | - |  |  |
| `/usr/local/share/applications/org.fcitx.Fcitx5.desktop` | - |  |  | - |  |  |
| `/usr/local/share/applications/org.fcitx.fcitx5-migrator.desktop` | - |  |  | - |  |  |
| `/usr/local/share/applications/kbd-layout-viewer5.desktop` | - |  |  | - |  |  |
| `/usr/local/share/applications/mintinstall.desktop` | - |  |  | - |  |  |
| `/etc/xdg/xdg-cinnamon/autostart/blueman.desktop` | - |  |  | - |  |  |
| `/etc/xdg/xdg-cinnamon/autostart/cinnamon-killer-daemon.desktop` | - |  |  | - |  |  |
| `/etc/xdg/xdg-cinnamon2d/autostart/blueman.desktop` | - |  |  | - |  |  |
| `/etc/xdg/xdg-cinnamon2d/autostart/cinnamon-killer-daemon.desktop` | - |  |  | - |  |  |
| `/etc/skel/.config/autostart/mintreport.desktop` | - |  |  | - |  |  |
| `/usr/local/share/dbus-1/services/org.flameshot.Flameshot.service` | - |  |  | - |  |  |
| `/usr/share/linuxmint` | d | mint-artwork, mint-common, mint-translations, mintbackup, mintchat, mintdrivers, mintinstall, mintlocale, mintmenu, mintreport, mintsystem, mintupdate, mintwelcome, ubuntu-system-adjustments |  | d | mint-artwork, mint-common, mint-translations, mintbackup, mintchat, mintdesktop, mintdrivers, mintinstall, mintlocale, mintreport, mintsystem, mintupdate, mintwelcome, ubuntu-system-adjustments |  |
| `/usr/lib/linuxmint` | d | mint-common, mintbackup, mintdrivers, mintinstall, mintlocale, mintmenu, mintreport, mintsources, mintsysadm, mintsystem, mintupdate, mintwelcome |  | d | mint-common, mintbackup, mintdesktop, mintdrivers, mintinstall, mintlocale, mintreport, mintsources, mintsysadm, mintsystem, mintupdate, mintwelcome |  |
| `/etc/xdg/autostart/mintWelcome.desktop` | - |  |  | - |  |  |
| `/etc/systemd/zram-generator.conf` | f | systemd-zram-generator | yes | f | systemd-zram-generator | yes |
| `/usr/lib/linuxmint/mintreport/app.py` | f | mintreport |  | f | mintreport |  |
| `/usr/share/linuxmint/mintreport/mintreport.ui` | f | mintreport |  | f | mintreport |  |
| `/etc/xdg/autostart/caramos-fcitx5-state-sync.desktop` | - |  |  | - |  |  |
| `/usr/local/bin/caramos-fcitx5-debug` | - |  |  | - |  |  |
| `/usr/local/bin/caramos-fcitx5-state-sync` | - |  |  | - |  |  |
| `/usr/local/bin/caramos-fcitx5-switch` | - |  |  | - |  |  |
| `/etc/xdg/xdg-cinnamon` | d | — |  | d | — |  |
| `/etc/xdg/xdg-cinnamon/autostart` | d | — |  | d | — |  |
| `/etc/xdg/xdg-cinnamon/autostart/org.gnome.Evolution-alarm-notify.desktop` | f | — |  | f | — |  |
| `/etc/xdg/xdg-cinnamon/autostart/print-applet.desktop` | f | — |  | f | — |  |
| `/etc/xdg/xdg-cinnamon2d` | - |  |  | - |  |  |
| `/etc/xdg/xdg-cinnamon2d/autostart` | - |  |  | - |  |  |
| `/usr/share/cinnamon/applications` | - |  |  | - |  |  |
| `/usr/share/cinnamon2d` | - |  |  | - |  |  |
| `/usr/share/cinnamon2d/applications` | - |  |  | - |  |  |
