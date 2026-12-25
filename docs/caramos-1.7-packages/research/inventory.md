# CaramOS customisation inventory (read-only audit, repo main a02920b, 2026-12-19)

Updated for main `621ac04` on 21/12 (the first merge of main into caramos-1.7-packages since a02920b): a row for the
new migration 20261220120000_lunar_mark_orange (section 3; kind B +J, it turns the red lunar mark of an already
patched calendar.js orange), the 20261120100200_lunar_calendar row (it now writes CaramOS orange), a row for the new
own package caramos-gtk-trim (section 6), and the counts and lists those rows change (217 -> 219 rows). The other
caramos-ota changes main brought (Control Center applet, Xfce CSS, caramos-super-key, Makefile `upload`) change files
already covered by the rows of sections 7-9 and no path in takeover-paths.txt.

Updated for main `aa7465f0` (CaramOS 1.6.0, tag v1.6.0) on 23/12: rows for its five new migrations (section 3), for
the overlay files of the "CaramOS (English)" live session and its installer (section 4), for CaramOS Looks and for the
boot animation, which caramos-ota ships (section 7), and for the Looks code outside migrations (section 8); the rows of
20261018120000 and the other panel migrations keep their text, but since 1.6.0 those migrations leave an account alone
that chose a look of its own (`caramos_ota_update/look.py`); the counts and lists those rows change (219 -> 228 rows).

Updated for main `cdba1d4f` (CaramOS 1.6.0.1, tag ota-1.6.0.1) on 23/12: no new migration and no new file in `config/`,
so the counts stay (228 rows) and takeover-paths.txt too. caramos-ota ships one new session snippet,
86caramos-clipboard-words, and the Vietnamese words of CopyQ's own list that it names
(`/usr/share/caramos-ota/copyq/translations`, section 7). Everything else that main brought is in files of rows that are
here already.

Updated for phase 4b: a row for the handover's migration, 20270105100000_hand_over_to_packages (section 3), and the
counts that it changes (228 -> 229 rows).

Scope: everything that makes a CaramOS system differ from Linux Mint 22.3 (noble). 229 rows: 6 build-script rows, 25 hook rows (6 hooks), 111 migrations (100 timestamped + 11 v1_0_*), 20 overlay groups (312 files in includes.chroot + 16 in includes.chroot.xfce), 7 package-list rows, 13 PPA/own packages, 21 caramos-ota payload groups, 19 caramos-ota runtime-code rows, 7 maintainer-script/trigger rows. The App Center (submodule) is one row, insides not inventoried.

## Legend

Edition: Cinnamon, Xfce, or both (manifest "desktops"; a migration without it applies to both).

Kind: A new system file we own; B edits or replaces a file owned by another package; C system-wide default (gschema override, /etc/dconf db, /etc/xdg, /etc/skel); D per-user setting stored in users' dconf/xfconf/~/.config, written for existing users; E per-user files in home; F installs, removes, holds, pins packages; G services, timers, autostart; H one-time data fix or cleanup; I build-time only; J obsolete (flag, see below). The first letter is the main kind; "+" lists the others. "+J" is appended when the item is obsolete for a fresh system: J1 = a later item produces the same end state (or the end state is now in a package/hook), J2 = no longer needed.

Basis column (about the kind and what-it-changes columns): V = I read the item's code or docstring and scanned its paths and commands (hooks, scripts, package lists, maintainer scripts and the payload lists were read directly; migrations: full docstring plus a scan of paths, apt/systemd/gsettings/xfconf calls, not every line); I = inferred from title and scan only (3 migrations: ddcutil, carlito, pst-utils installers). The noble vs resolute column is always taken from mint27-migrations-audit.md ("(v)" = verified there against Mint 27 files, "(i)" = inferred there); I did not redo it. "CHG" = needs change on resolute, "BRK" = breaks.

"/etc conffile?" = would dpkg treat the file as a conffile if a package shipped it (any shipped file under /etc is, via debhelper). Today most of these are ISO files or migration output, not dpkg-tracked at all. "User may have changed" = overwriting on an existing machine could lose a user's choice.

Caveats: (1) /etc/skel and system defaults (C) only reach new accounts; existing accounts need the matching D/E step. (2) Many migrations write the same ISO files again and again (local.d 00/01, 99 override, caramos-xfce xml): the final content is the sum of the chain, not any single file. (3) Package ownership of a few B targets (/etc/linuxmint/info, slick-greeter.conf, whiskermenu-1.rc, firefox policies.json) is inferred, not checked with dpkg -S (no Mint system available). (4) The overlay count in the brief (301) matches includes.chroot; the Xfce overlay adds 16.

## Summary

### Counts per kind (229 rows)

| kind | primary kind | listed under kind (any) | of those items flagged J |
|---|---|---|---|
| A | 44 | 53 | 7 |
| B | 49 | 67 | 4 |
| C | 34 | 53 | 1 |
| D | 14 | 33 | 2 |
| E | 10 | 22 | 3 |
| F | 36 | 43 | 4 |
| G | 23 | 40 | 2 |
| H | 5 | 17 | 5 |
| I | 12 | 19 | 0 |
| J | 2 | 3 | 2 |
| total rows | 229 | - | 30 |

Reading: "primary kind" counts each row once under its first kind; "any" counts a row under every kind it carries. Rows flagged J keep their functional primary kind in the first column; the J column says how many of them are obsolete.

### B: items touching other packages' files, by mechanism

1. In-place text patch (Python replace or sed, anchor-checked; an unrecognised file is silently left alone; re-applied by postinst and 6 dpkg triggers; build asserts cover only Cinnamenu):
   - cinnamon-common: grouped-window-list appGroup.js (20260803120000), systray applet.js (hook 0170, 20260803120000, 20261124180000), cs_backgrounds.py (20260804223346), calendar@ calendar.js/applet.js (20261120100200; 20261220120000 turns the red lunar mark of an earlier run orange in calendar.js), js/misc/inputMethod.js (20261123120000), js/ui/panel.js (20261215100000);
   - nemo-data change-background.nemo_action (20261210120000); mintreport app.py/ui (v1_0_4); /usr/share/linuxmint branding (v1_0_2);
   - ubiquity misc.py, gtkwidgets.py, ubi-partman.py and debconf templates (hooks 0200, 0250); casper.conf; /etc/default/grub and 50_linuxmint.cfg; plymouth theme texts; distro-info csv; nemo.desktop; mint-artwork gschema override and lightdm 99_linuxmint.conf (hook 0100); /etc/skel dotfiles; wps-office postinst/prerm in /var/lib/dpkg/info (package_scripts.py); policies.json of Firefox (merge).
2. Whole-file overwrite: cinnamon grouped-window-list settings-schema.json (stale, BRK on 27); /etc/xdg/autostart/org.fcitx.Fcitx5.desktop (fcitx5 package file); os-release, lsb-release, issue, linuxmint/info, /etc/default/locale (written through symlinks); ubiquity.desktop, mintubiquity.png, linuxmint-logo-ring-symbolic icon, ubiquity-slideshow; /etc/dconf/profile/user; default.plymouth symlink plus update-alternatives (hook 0900 and 20261210100000); /etc/systemd/zram-generator.conf.
3. dpkg-divert --local --rename: /usr/bin/mint-remove-application (mint-common, wrapper installed; 20261215120000); Xfce panel plugin whiskermenu/docklike/systray .desktop (20261214100000); gvfs goa.monitor (20261119100200).
4. Shadow copy at a path read first, package file untouched: /usr/local/share/applications (mintupdate.desktop, mintinstall.desktop, three fcitx5 entries, thunar.desktop on Xfce); /usr/local/share/dbus-1/services/org.flameshot.Flameshot.service; same-named autostart files in /etc/xdg/xdg-cinnamon/autostart and /etc/xdg/caramos-xfce/autostart (evolution-alarm-notify, print applet, mintreport, blueman, flameshot); XDG_CONFIG_DIRS gets /etc/xdg/caramos-xfce first (Xsession.d/61).
5. G_RESOURCE_OVERLAYS (Xsession.d/85 x2): replacement menu XML and CSS for libnemo-extension, regenerated from the installed library after each Nemo update.
6. Later-sorting gschema override: zz_caramos-ota.gschema.override wins over mint-artwork's; 99_caramos and 60_caramos-ota default over upstream schemas.
7. systemd: copy/override of fcitx5-lotus-server@.service in /etc/systemd/system; earlyoom drop-in; grub-common.service.d drop-in.
8. Package state: tlp/tlp-rdw removed (20260808090000); fcitx5 marked manual (apt-mark, 20261215120000); fcitx5, veyon, opensc, xfdesktop4, docklike, fastfetch replaced by higher +caramos versions; flatpak --system override (opengl_apps.py).

### D/E: per-user state that would still need a run-once step on existing machines

Applies to rows of kind D or E (44 migration rows, listed in the table below this summary). Groups: (a) Cinnamon panel layout, pins, applets: enabled-applets, grouped-window-list pins, Control Center, Feedback & Help, show-desktop strip, Print Queue (20260715, 20260803, 20260805, 20261012180000, 20261124100000, 20261205100100); (b) shortcuts in each user's dconf/xfconf: Flameshot, Print Screen, Super+V, Super+L, Super+D/E, Ctrl+Print; (c) Xfce per-user xfconf: lunar clock, Whisker rc, notifyd, xfwm4 vblank and placement, trash, lock; (d) Cinnamon gsettings: trash icon, cursor theme, lock delay, desktop effects (cinnamon_effects.py), default wallpaper; (e) Fcitx profile order (20261105120000); (f) home files: Desktop launchers (App Center, nemo.desktop Name[vi]), ~/.config/mimeapps.list, ~/.config/autostart (Flameshot Hidden, CopyQ), ~/.local/share/locale spice translations, login keyring; (g) CaramOS Looks (1.6.0): its Cinnamon extension on (20261211160000) and the one invitation to the new look (20261216100000) (autologin_keyring.py), daily wallpaper source, FileChooser window-size reset (Xfce). All of these existing-account steps are guarded so that a value the user chose stays. Package defaults (C) never reach existing accounts' stored values.

### I: build-time only

Hooks 0100 (removals, package-data-downloads, hostname/timezone, ubiquity launcher), 0200 (ubiquity get_release, casper.conf, GRUB/plymouth texts), 0250 (ubiquity patches), 0900 (Plymouth theme + initramfs); scripts extract.sh, repack.sh, boot_config.sh, overlay.sh, customize.sh, ota_bootstrap.sh; overlay: ubiquity target-config hooks, ubiquity.desktop, slideshow, mintubiquity.png, the English live session; migration v1_0_6 (slideshow). Full list in the I rows below.

### J: obsolete for a fresh system

30 rows flagged (list below): ownership and forced-locale fixes, the red-to-orange fix of the lunar calendar, the invitation to the new look, unused-icon-colour cleanup, Zalo AppImage steps (App Center installs Zalo), the Veyon 4.11.5/.6 steps and fcitx5 tray step (collapse into one package version), Lotus unit steps before 20261130120100, v1_0_5/7/8/10/11/12/2 (superseded or no-op), the greeter CSS steps before 20261215100100, the Lotus amd64 and caramos-theme autostart fixes (now in hook/overlay), neofetch, config/package-lists and config/archives (dead live-build leftovers: no script reads them), caram-os-demo, zalo_update.py, and the preinst/postrm mimeapps transition once no machine is below 1.5.1.

### Resolute-specific findings carried from the audit

Items marked BRK/CHG are the ones that differ on Mint 27 (resolute): os-release codename plumbing (G1, G3 in the audit), every +caramos PPA build (G2), appGroup.js and inputMethod.js patches, CopyQ 13, xfce4-power-manager keys, gnome-terminal default in 99 override, stale grouped-window-list schema, nemo-fileroller and caramos-business build-deps.

## 3. caramos-ota migrations (111)

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| 20260715090258_install_control_center | Cinnamon | Control Center applet (shipped by the package) replaces network/sound/power/systray/notifications/calendar applets in the panel; blueman plugin-list; edits local.d panel file | D+C | re-laid by 20260803120000, v1_0_7 | no (ISO dconf file, would be conffile if packaged) | yes (panel layout) | OK(i) | V |
| 20260803120000_apply_three_dock_taskbar | Cinnamon | Three-dock taskbar: local.d 00/01/90 panel keys + each user's enabled-applets; patches grouped-window-list appGroup.js (32 px icons, running dot) and systray applet.js (cinnamon-common); patches Cinnamenu 3.2 applet.js and Cinnamon-Delight css (our own fetched files) | B+D+C | re-applied by 20261018120000 and cinnamon_patches.py; extended by 20261120100100, 20261215100000 | no | yes (panel) | CHG: 2 of 10 appGroup anchors fail on 6.8.7 | V |
| 20260804223346_change_default_wallpaper | Cinnamon | Installs /usr/share/backgrounds/caramos + caramos.xml in cinnamon-background-properties, moves the Mint collection xml aside (backup in /var/lib/caramos-ota/backups), patches cs_backgrounds.py (cinnamon-common), forces default.png; users on the default follow | B+A+D | cs_backgrounds patch re-applied by cinnamon_patches.py | no | yes (chosen wallpaper; code spares it) | OK(v) | V |
| 20260805111120_update_taskbar_pins_cleanup_desktop | Cinnamon | Taskbar pins (chrome, WPS, zalo, mintinstall...) in local.d + each user's grouped-window-list; deletes stock Desktop launchers in /etc/skel/Desktop and users' Desktop | D+E+H+C | pins touched again by v1_0_8, 20261215140000 | skel file: yes (/etc/skel/Desktop) | yes | OK(i) | V |
| 20260808090000_restore_power_profiles_daemon | both | apt replace tlp, tlp-rdw with power-profiles-daemon, enable service | F+G | - | no | maybe (someone chose TLP) | OK(v) | V |
| 20261003210000_fix_system_file_ownership | both | chown root:root every item under /etc and /usr owned by uid 1000-60000 (old overlay copied build uid) | H +J | J on any ISO built after the rsync --chown fix | no | no | OK(i) | V |
| 20261004120000_fix_mint_base_codename | both | Writes VERSION_CODENAME/DISTRIB_CODENAME/CODENAME=zena into os-release, lsb-release, linuxmint/info | B | supersedes v1_0_5 values; same writer (version_metadata.py) runs at every OTA update | /etc/lsb-release and linuxmint/info: yes; os-release is a symlink to /usr/lib | no | CHG: must be adrien (G1) | V |
| 20261005110000_update_zalo_appimage | both | Downloads Zalo AppImage to /usr/local/bin + zalo.desktop (background unit) | A+H +J | 20261018120100, then App Center installs Zalo | no | yes (user may remove) | OK(i) | V |
| 20261005190000_install_grub_theme | both | GRUB theme /boot/grub/themes/caramos + /etc/default/grub.d/60_caramos-theme.cfg, update-grub | A+C | - | yes (grub.d file) | rare | OK(i) | V |
| 20261006090000_fix_forced_locale | both | Removes forced LC_ALL from /etc/default/locale and /etc/locale.conf | B+H +J | J: hook 0100 no longer writes LC_ALL | yes (/etc/default/locale) | yes (user picked language) | OK(i) | V |
| 20261006090100_fix_lotus_boot_deadlock | both | Rewrites caramos-fcitx5-lotus-system-enable.service, a copy/override of fcitx5-lotus-server@.service in /etc/systemd/system, helper /usr/local/sbin/... | G+B +J | 20261130120100; v1_0_12 is the older form | yes (/etc/systemd/system) | no | OK(i) | V |
| 20261009120000_add_app_center_launcher | both | App Center launcher on /etc/skel/Desktop and every user's Desktop | E+A | icon: 20261218100000 | skel file: yes | yes (user can delete) | OK(i) | V |
| 20261010120000_remove_unused_icon_colours | both | Deletes ~14 unused Tela-circle colours (no dpkg owner; keeps ones named in dconf) | H +J | J: hook 0100 installs standard colour only | no | a user may have picked one (code checks) | OK(i) | V |
| 20261010120100_lighten_desktop_session | both | Xsession.d GDK_VISUALS primer, fcitx5 classicui.conf, earlyoom drop-in, autostart overrides in /etc/xdg/xdg-cinnamon/autostart (evolution-alarm-notify wrapper, print applet), flameshot autostart Hidden in each user's ~/.config/autostart | G+B+E | continued by 20261119100200 (Xfce), 20261215210000, 20261215220000 | yes (/etc files) | yes (startup apps) | OK(i) | V |
| 20261012120000_add_driver_check | both | apt install hw-probe (Driver Check files come with the package) | F | - | no | no | OK(i) | V |
| 20261012180000_add_help_applet | Cinnamon | Feedback & Help applet (package-shipped) in panel: local.d + each user's enabled-applets | D+C | - | no | yes (panel) | OK(i) | V |
| 20261014120000_stop_copyq_autostart | both | Overrides CopyQ autostart (skel + users' ~/.config/autostart) | G+E+B | complemented by 20261120100000 (starts on first Super+V) | skel: yes | yes | OK(i) | V |
| 20261016220000_translate_cinnamon_spices | Cinnamon | Compiles .mo of fetched spices into each user's ~/.local/share/locale and /etc/skel | E+H | - | skel: yes | no | OK(v) | V |
| 20261018120000_restore_taskbar_after_cinnamon_update | Cinnamon | Re-runs three-dock patches after Cinnamon updates (the cinnamon_patches mechanism) | B | part of the cinnamon_patches design | no | no | CHG (inherits appGroup failure) | V |
| 20261018120100_update_zalo_native_calls | both | Pins Zalo 26.10.11 (background download) | A+H +J | J: App Center installs Zalo | no | yes | OK(i) | V |
| 20261022120000_start_fcitx_at_login | both | Fcitx5 autostart each login, helper /usr/local/bin/caramos-fcitx5-lotus-enable, skel fcitx5 defaults | G+C+E | profile logic superseded by 20261105120000 | yes (/etc/xdg/autostart, skel) | yes (fcitx profile) | OK(i) | V |
| 20261105120000_keep_lotus_settings | both | Helper copies defaults only when missing; profile order (keyboard first) in skel and each user's ~/.config/fcitx5/profile if still CaramOS default | D+E+C | supersedes v1_0_9 profile and helper | skel: yes | yes | OK(i) | V |
| 20261105120100_search_menu_while_composing | Cinnamon | Patches fetched Cinnamenu applet.js (search while composing) | A | build asserts marker | no | no | OK(i) | V |
| 20261105120200_start_menu_file_search_without_freeze | Cinnamon | Patches fetched Cinnamenu applet.js (file search) | A | build asserts marker | no | no | OK(i) | V |
| 20261111090000_start_menu_ctrl_scroll_icon_size | Cinnamon | Patches fetched Cinnamenu appsview.js (Ctrl+wheel) | A | build asserts marker | no | no | OK(i) | V |
| 20261112100000_screenshot_shortcuts | Cinnamon | Super+Shift+S -> Flameshot: local.d 02, custom-list in 99 override, each user's custom keybinding via gsettings | C+D | PrtSc part by 20261124100200 | local.d: no | yes (shortcuts) | OK(v) | V |
| 20261117100000_lotus_source_amd64_only | both | Adds arch=amd64 to the Lotus apt source | A+H +J | J: hook 0150 writes it with arch=amd64 | yes (sources.list.d) | no | OK(i) | V |
| 20261117100100_nemo_actions_in_menu | both | Builds the 3 Nemo actions from .nemo_action.in (fetched spices), installs xclip | F+A | 20261123120100 patches one | no | no | OK(i) | V |
| 20261117100200_daily_wallpaper | both | Starts the package's daily-wallpaper user timer in open sessions | G | - | no | no | OK(i) | V |
| 20261118090000_files_new_menu | both | Runs caramos-nemo-menu: copies of libnemo-extension menu XML in /var/lib/caramos-ota, loaded by G_RESOURCE_OVERLAYS (Xsession.d 85) | B | regenerated by postinst and the libnemo trigger | Xsession.d: yes | no | OK(v) | V |
| 20261118090100_xfce_wallpapers | Xfce | Xfce wallpapers default (xfce4-desktop xfconf default in /etc/xdg/caramos-xfce) | C | - | yes (/etc/xdg) | yes | OK(i) | V |
| 20261119100000_open_office_documents | both | Removes .zip/.tar -> Nemo from skel mimeapps and users' ~/.config/mimeapps.list | D+E+H | - | skel: yes | yes | OK(i): archive handler list lacks the 27 tool | V |
| 20261119100200_lighten_xfce_session | Xfce | Autostart overrides in /etc/xdg/caramos-xfce/autostart, blueman wrapper, disables ModemManager and fwupd-refresh.timer, dpkg-divert gvfs goa.monitor, xfwm4 vblank_mode default + each user's xfwm4 xfconf | G+B+D+C | wrapper updated by 20261215220000 | yes | yes | OK(v) | V |
| 20261120100000_clipboard_history | both | Installs CopyQ if missing; Super+V keybinding: local.d 03 + custom-list (Cinnamon), xfconf commands + defaults (Xfce), each user via gsettings/xfconf-query | F+C+D | - | yes | yes (a key a user set stays) | BRK (CopyQ 13 options) | V |
| 20261120100100_taskbar_alignment | Cinnamon | Edits Cinnamon-Delight cinnamon.css (our fetched theme) for island alignment | A | - | no | no | CHG | V |
| 20261120100200_lunar_calendar | Cinnamon | Patches calendar@cinnamon.org calendar.js/applet.js (cinnamon-common): lunar dates, mùng 1 and rằm in CaramOS orange #e8930c (red #d1493f before main 621ac04) | B | cinnamon_patches.py; the red of earlier runs turned orange by 20261220120000 | no | no | OK(v) | V |
| 20261120100300_external_monitor_brightness | both | apt install ddcutil (module-load + udev from package) | F | packages.txt also lists ddcutil | no | no | OK(v) | I |
| 20261120100400_xfce_lunar_clock | Xfce | Lunar clock in default xfce4-panel xml + each user's own panel via xfconf | C+D | - | yes | yes | OK(i) | V |
| 20261120100500_xfce_round_menus | Xfce | Whisker whiskermenu-1.rc defaults + each user's rc | C+D | - | yes | yes | OK(i) | V |
| 20261120100600_round_menus | both | Round-menu css import in Cinnamon-Delight (fetched theme) | A | - | no | no | OK(i) | V |
| 20261120100700_windows_shortcuts | both | Super+L/Ctrl+Alt+L/Ctrl+Alt+Del: keys in 99 override (Cinnamon) and Xfce defaults + each user's xfconf | C+D | - | yes (Xfce xml) | yes | OK(v) | V |
| 20261122100000_carlito_font | both | apt install fonts-crosextra-carlito | F | packages.txt also lists it | no | no | OK(v) | I |
| 20261122100100_administrative_templates | both | Starts caramos-templates user service (package ships ND30 templates; copies into each ~/Templates once) | G+E | - | no | yes (user files; never replaced) | OK(i) | V |
| 20261122100200_windows_migration_tools | both | apt install pst-utils | F | packages.txt also lists it | no | no | OK(v) | I |
| 20261123100000_automatic_updates | both | Reloads user managers, starts auto-update notify path unit | G | - | no | no | OK(i) | V |
| 20261123120000_hidden_password_typing | Cinnamon | Patches js/misc/inputMethod.js (cinnamon-common) | B | cinnamon_patches.py | no | no | CHG: dead code, 6.8 uses fcitxInputMethod.js | V |
| 20261123120100_desktop_shortcuts_anywhere | both | Patches fetched create-desktop-shortcut action | A | - | no | no | OK(i) | V |
| 20261124100000_show_desktop_button | both | Cinnamon: cornerbar applet in local.d + users' panel; Xfce: installs/upgrades xfce4-caramos-plugin, panel xml + each user's xfconf | F+C+D | - | yes | yes | OK(v) | V |
| 20261124100100_xfce_super_d_super_e | Xfce | Super+D / Super+E in each user's xfce4-keyboard-shortcuts | D | - | no | yes | OK(i) | V |
| 20261124100200_print_screen_to_clipboard | both | PrtSc -> caramos-print-screen: local.d/override + each user's binding | C+D | supersedes PrtSc part of 20261112100000 | yes | yes | OK(i) | V |
| 20261124100300_xfce_event_sounds | Xfce | Installs libcanberra modules/sound theme if missing; xsettings default (off) | F+C | - | yes | yes | OK(v) | V |
| 20261124120000_desktop_icon_labels | Cinnamon | Runs caramos-nemo-menu: nemo CSS copy via G_RESOURCE_OVERLAYS | B | - | Xsession.d: yes | no | OK(v) | V |
| 20261124130000_install_fastfetch | both | apt install fastfetch from PPA (CaramOS logo build) | F | - | no | no | CHG: archive has fastfetch without logo | V |
| 20261124140000_show_trash_on_desktop | both | Trash icon on desktop: 99 override key + each user's gsettings; Xfce xfce4-desktop default + users | C+D | - | yes | yes | OK(v) | V |
| 20261124170000_tray_icons_follow_theme | both | Links Lotus tray icons into Tela-circle-light/dark (fetched themes), refreshes icon cache | A | - | no | no | OK(i) | V |
| 20261124180000_tray_icons_keep_their_place | Cinnamon | Patches systray applet.js (cinnamon-common) | B | cinnamon_patches.py | no | no | OK(v) | V |
| 20261125090000_fcitx5_tray_shows_input_method | Cinnamon | apt only_upgrade fcitx5 packages to PPA +caramos2 | F +J | 20261209200000 same packages | no | no | CHG: noble 5.1.7 build lower than 5.1.19 | V |
| 20261125120000_computer_lab_stays_connected | both | Lab: Veyon keep-alive, caramos-lab session autostart, keys in /etc/veyon/keys, state in /var/lib/caramos-ota/lab | G+D+H | - | no | no | OK(i) | V |
| 20261125120100_veyon_lock_and_demo_show | both | apt only_upgrade Veyon to PPA +caramos | F +J | 20261126120000, 20261205100000, 20261212120000 | no | no | CHG | V |
| 20261125130000_lock_screen_later | both | Lock delay: 99 override keys, Xfce power-manager xml + light-locker default, each user's settings | C+D | - | yes | yes | CHG: xfce4-power-manager 4.20 dropped blank-on-ac | V |
| 20261125130100_autologin_keyring | both | Creates an auto-opened login keyring at LightDM autologin (Xsession.d/96caramos-login-actions) | E+G | - | Xsession.d: yes | no | OK(v) | V |
| 20261125130200_online_accounts_sign_in | both | Firefox policies.json: auto-launch Google/Microsoft OAuth links | B | C if policies.json is ours | yes (/etc/firefox/policies) | no | OK(v) | V |
| 20261125130300_apps_site_install_links | both | Firefox policies.json: caramos-app:// from apps.vietnamlinuxfamily.net | B | - | yes | no | OK(i) | V |
| 20261126120000_computer_lab_veyon_4_11 | both | apt only_upgrade Veyon 4.11.5 | F +J | 20261205100000 | no | no | CHG | V |
| 20261126200100_xfce_notifications_bottom_right | Xfce | xfce4-notifyd default + each user's xfconf | C+D | - | yes | yes | OK(v) | V |
| 20261130120000_computer_lab_demo_main_screen | both | Veyon only_upgrade + lab state flag | F+H | - | no | no | CHG | V |
| 20261130120100_lotus_server_without_reload | both | Rewrites the Lotus server unit override and helper (no systemd reload) | G+B | supersedes 20261006090100 | yes | no | OK(i) | V |
| 20261203100000_start_menu_search | Cinnamon | Adds caramosSearch.js keyword table to fetched Cinnamenu | A | - | no | no | CHG: removed app ids | V |
| 20261203110000_xfce_panel_first_start | Xfce | Panel default.xml + panel xml in /etc/xdg/caramos-xfce | C | - | yes | no | OK(v) | V |
| 20261205100000_computer_lab_veyon_4_11_6 | both | Veyon 4.11.6 from PPA | F +J | 20261212120000 | no | no | CHG | V |
| 20261205100100_print_queue | both | Print Queue app; Cinnamon: printer applet in local.d + each user's enabled-applets | D+C | - | no | yes | OK(i) | V |
| 20261205100200_xfce_timed_screenshot | Xfce | Ctrl+Print in each user's xfconf | D | - | no | yes | OK(i) | V |
| 20261209200000_fcitx5_no_freeze_at_theme_change | Cinnamon | only_upgrade fcitx5 PPA build | F | - | no | no | CHG | V |
| 20261210100000_boot_screen_khe | both | Where default.plymouth is hook 0900's still theme `caramos`: update-alternatives adds caramos-ota's theme caramos-khe (/usr/share/plymouth/themes/caramos-khe, the khế's petals light up in turn) at priority 100 and sets it, then update-initramfs -u; another boot screen is left alone. The ISO build runs it too, after hook 0900 | B | moves on from hook 0900-plymouth; the theme `caramos` stays | no | yes (another boot screen stays) | not in the audit (after 2026-12-19) | V |
| 20261210120000_nemo_menu_spaces | Cinnamon | Patches nemo-data change-background.nemo_action (Vietnamese name) | B | cinnamon_patches.py | no | no | OK(v) | V |
| 20261210180000_vietnamese_dates_and_files_icon | both | Adds Name[vi] to /etc/skel/Desktop/nemo.desktop and users' Desktop copy | E+C | - | skel: yes | no | OK(i) | V |
| 20261210190000_login_names_readable | both | gtk.css of the lightdm greeter account | E +J | extended by 20261213200100, 20261215100100 (same file) | no | no | OK(i): widget tree not diffed | V |
| 20261210200000_whisker_favourites_fallback | Xfce | /etc/xdg/xfce4/panel/whiskermenu-1.rc favourites fallback | C | - | yes | no | OK(v) | V |
| 20261211140000_xfce_file_dialogs_fit | Xfce | Resets each user's too-tall FileChooser window-size via gsettings (default is in package override) | D | - | no | yes (only tall sizes reset) | OK(v) | V |
| 20261211160000_look_extension_for_everyone | Cinnamon | Adds caramos-look@caramos (CaramOS Looks' extension, shipped by caramos-ota; it turns the khế of the Start button on hover) at the end of org.cinnamon enabled-extensions of each account; an account that is logged in gets it at its next login | D | a new account gets it from CaramOS Looks at its first login | no | yes (an extension the user turned on stays) | not in the audit (after 2026-12-19) | V |
| 20261212120000_computer_lab_veyon_4_11_7 | both | Veyon 4.11.7 from PPA | F | latest of the Veyon chain | no | no | CHG | V |
| 20261212160000_theme_setup_first_login_only | Cinnamon | Fixes AutostartCondition in /etc/xdg/autostart/caramos-theme.desktop (ISO file) | H +J | J: overlay file fixed | yes | no | OK(v) | V |
| 20261213170000_hide_mint_update | both | NoDisplay copy of mintupdate.desktop in /usr/local/share/applications; autostart overrides in xdg-cinnamon / caramos-xfce | B+G | - | yes (/etc) | no | OK(v) | V |
| 20261213200000_xfce_windows_open_centred | Xfce | xfwm4 placement default + each user's xfconf | C+D | - | yes | yes | OK(v) | V |
| 20261213200100_login_list_readable | both | greeter gtk.css: all names readable | E +J | rewrites same file as 20261210190000 | no | no | OK(i) | V |
| 20261214100000_xfce_plugins_in_panel | Xfce | dpkg-divert whiskermenu/docklike/systray .desktop, install X-XFCE-Internal=true copies | B | - | no | no | OK(v) | V |
| 20261215100000_taskbar_apps_keep_their_room | Cinnamon | Patches js/ui/panel.js (cinnamon-common) | B | cinnamon_patches.py | no | no | OK(v) | V |
| 20261215100100_login_back_button_visible | both | greeter gtk.css: back button | E | extends 20261213200100 | no | no | OK(i) | V |
| 20261215120000_start_menu_keeps_typing | both | dpkg-divert /usr/bin/mint-remove-application + wrapper; apt-mark manual fcitx5; hidden copies of fcitx5 .desktop in /usr/local/share/applications | B+F | - | no | no | OK(v) | V |
| 20261215130000_smooth_busy_cursor | both | cursor-theme -> Bibata-Modern-Classic-CaramOS: 99 override, local.d 00, slick-greeter.conf, Xfce xsettings, each user's gsettings/xfconf | C+D | - | yes | yes | OK(i) | V |
| 20261215140000_hide_software_manager | both | NoDisplay copy of mintinstall.desktop in /usr/local/share/applications | B | - | no | no | OK(v) | V |
| 20261215150000_cinnamon_no_firmware_refresh | Cinnamon | Disables fwupd-refresh.timer | G | - | no | maybe | OK(i) | V |
| 20261215210000_lighten_cinnamon_session | Cinnamon | Autostart overrides (xdg-cinnamon[2d]) for mintreport, blueman wrapper, flameshot Hidden in users' autostart | G+B+E | continues 20261010120100 | yes | yes | OK(v) | V |
| 20261215220000_bluetooth_waits_flameshot_dbus | both | Updates blueman wrapper; copy of org.flameshot.Flameshot.service in /usr/local/share/dbus-1/services | B | - | no | no | OK(i) | V |
| 20261216100000_invite_to_new_look | both | Leaves ~/.config/caramos/look/first-run ("invite") and the stamp `invited` in each account still on CaramOS's old look: at the next login CaramOS Looks shows the new look once and changes nothing by itself; not where /etc/caramos/look/system.json sets one look for all accounts | E +J | J2 for a fresh system: new accounts get first-run from caramos-ota's /etc/skel | no | yes (accounts with a look of their own are not asked) | not in the audit (after 2026-12-19) | V |
| 20261216100100_start_menu_caramos_first | Cinnamon | Patches fetched Cinnamenu 5.8 applet.js (the CaramOS group sorts first) and categoriesview.js (a saved order that differs only in the groups CaramOS moved counts as the default) | A | build asserts marker (scripts/ota_bootstrap.sh) | no | no (an order the user changed stays) | not in the audit (after 2026-12-19) | V |
| 20261216100200_whisker_caramos_first | Xfce | Adds sort-categories=false to /etc/xdg/caramos-xfce/xfce4/panel/whiskermenu-1.rc: Whisker keeps the order of caramos-order.menu (caramos-ota), the CaramOS group first | C | the overlay file has the line since 1.6.0 | yes | yes (the user's own choice, in xfconf, wins) | not in the audit (after 2026-12-19) | V |
| 20261218100000_app_center_desktop_icon | both | Icon line in App Center Desktop launcher (skel + users) | E | extends 20261009120000 | skel: yes | yes | OK(i) | V |
| 20261220120000_lunar_mark_orange | Cinnamon | In a calendar@cinnamon.org calendar.js (cinnamon-common) that 20261120100200 already patched, replaces the red lunar mark ' color: #d1493f;' with CaramOS orange ' color: #e8930c;' in place (atomic rename); a calendar without the red string is left alone | B +J | J2 for a fresh system: 20261120100200 writes orange itself; needed only where it ran before main 621ac04 | no | no | not in the audit (after 2026-12-19) | V |
| 20270105100000_hand_over_to_packages | both | The handover of phase 4b: when the CaramOS site says that it is this computer's turn, installs caramos-desktop-cinnamon or -xfce with all that it recommends, and the packages take over the files that 1.x wrote (`handover_step.py`). It writes no file of its own | F | the packages themselves | no | no | not in the audit (after 2026-12-19) | V |
| v1_0_10 | Cinnamon | Panel icon sizes: local.d keys + gsettings; caramos-theme-apply | C+D +J | J: panel keys superseded by 20260803120000 / hook 0170 | no | yes | OK(v) | V |
| v1_0_11 | both | No system change (OTA live-user detection code only) | J | J | no | no | OK(i) | V |
| v1_0_12 | both | Lotus system-enable service in /etc/systemd/system + helper, out of login | G +J | 20261006090100 then 20261130120100 | yes | no | OK(i) | V |
| v1_0_2 | both | sed Linux Mint -> CaramOS under /usr/share/linuxmint, mintwelcome .mo, mintWelcome autostart | B +J | J on 22.3 already a no-op (autostart name differs) | no | no | OK(i) | V |
| v1_0_3 | both | zram: /etc/systemd/zram-generator.conf zram-size = ram / 2 + systemd-zram-generator install | F+C | - | yes | rare | OK(v) | V |
| v1_0_4 | both | Patch of mintreport app.py/mintreport.ui (banner logo and colour) | B | - | no | no | not needed on 27 | V |
| v1_0_5 | both | Release metadata incl. Mint technical codename | B +J | superseded by 20261004120000 values | yes | no | CHG | V |
| v1_0_6 | both | Copies CaramOS slideshow over /usr/share/ubiquity-slideshow, locale | I+B | - | no | no | OK(i) | V |
| v1_0_7 | Cinnamon | Panel applet layout: local.d + enabled-applets | D+C +J | J: re-laid by 20260803120000 | no | yes | OK(i) | V |
| v1_0_8 | Cinnamon | Pins Software Manager on panel and Desktop | D+E +J | J: 20260805111120 and 20261215140000 (hides it) | skel: yes | yes | OK(i) | V |
| v1_0_9 | both | Fcitx5 Lotus defaults: skel profile/config, environment.d, /etc/profile.d/caramos-fcitx5.sh, helper, autostart state-sync, per-user | C+D+G | profile 20261105120000; helper 20261022120000 | yes | yes | OK(i) | V |

## 2. ISO build hooks, per distinct action

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| 0100-a removals | both | apt remove/purge libreoffice*, thunderbird, hexchat, drawing, hypnotix, rhythmbox, autoremove; preseed mscorefonts EULA | F+I | - | no | n/a (ISO only; existing machines keep them) | OK(v): names still exist | V |
| 0100-b package-data-downloads | both | Moves /usr/share/package-data-downloads/* to .disabled (files owned by various packages) | B+I | - | no | no | OK(i) | V |
| 0100-c fetched assets | both | Downloads pinned Tela-circle icons (install.sh standard), Bibata 2.0.6 cursors, Be Vietnam Pro font from GitHub into /usr/share/{icons,fonts}: no dpkg owner | A | cursor extended by Bibata-Modern-Classic-CaramOS (caramos-ota) | no | no | OK(i): independent of distro | V |
| 0100-d locale and timezone | both | locale-gen vi_VN; /etc/default/locale (Cinnamon vi_VN; Xfce en_US + LC_PAPER/LC_MEASUREMENT vi_VN); timezone Asia/Ho_Chi_Minh; hostname caram; /etc/hosts sed | C+B+I | installer later sets hostname/timezone; 0200 sets hostname caramos | /etc/default/locale yes | yes (language, timezone) | OK(i) | V |
| 0100-e identity files | both | Writes /etc/os-release, /usr/lib/os-release, /etc/lsb-release, /etc/linuxmint/info, /etc/issue(.net); sed of distro-info csv | B | rewritten by 0200 (wilma) and by OTA version_metadata.py (zena) | issue, lsb-release, linuxmint/info yes | no | CHG: UBUNTU_CODENAME=noble, zena (G1, G3) | V |
| 0100-f installer branding | both | Overwrites ubiquity.desktop, mintubiquity.png, linuxmint-logo-ring-symbolic.svg | I+B | - | no | no | OK(i) | V |
| 0100-g mint-artwork override | both | sed in place of mint-artwork.gschema.override (theme names, wallpaper path, logo name) and lightdm-gtk-greeter 99_linuxmint.conf | B | superseded in effect by zz_caramos-ota.gschema.override for fonts | 99_linuxmint.conf yes | no | OK(v): strings still present in 27 | V |
| 0100-h dconf system db | both | /etc/dconf/profile/user and local.d/00-caramos-theme (theme, icons, cursor, font, pinned apps); dconf update | C | extended by many migrations | no | yes | OK(v) | V |
| 0100-i small edits | both | Appends StartupWMClass=Nemo to nemo.desktop; sed mint->caram in /etc/skel and /root dotfiles; removes /etc/skel/.config/dconf/user; glib-compile-schemas; writes /etc/caramos-customized | B+I | - | skel yes | no | OK(i) | V |
| 0150-a Lotus repository | both | Removes fcitx5 and fcitx5-unikey; adds fcitx5-lotus.pages.dev apt source (codename read from os-release) + key in /etc/apt/keyrings | F+A | - | sources file yes | no | CHG: reads UBUNTU_CODENAME=noble (G3); resolute repo exists | V |
| 0150-b packages | both | apt install fcitx5 fcitx5-lotus fcitx5-config-qt frontends gtk2/3/4 qt5/6 im-config (no recommends) | F | replaced later by PPA fcitx5 build (migrations 20261125090000, 20261209200000) | no | no | OK(v): names exist; +caramos patches not | V |
| 0150-c environment | both | /etc/profile.d/caramos-fcitx5.sh; skel environment.d/90-fcitx5-lotus.conf, .xinputrc, fcitx5 profile and lotus.conf | C+A | profile order fixed by 20261105120000 | profile.d yes; skel yes | yes (fcitx settings) | OK(i) | V |
| 0150-d autostart and helper | both | Overwrites /etc/xdg/autostart/org.fcitx.Fcitx5.desktop (package file of fcitx5); moves ibus autostart to /etc/xdg/autostart-disabled; /usr/local/bin/caramos-fcitx5-lotus-enable + autostart | B+G | helper semantics changed by 20261105120000; hidden by copy in 20261215120000 | yes (/etc/xdg/autostart) | rare | OK(i) | V |
| 0170-a themes | both | Clones Cinnamon-Delight and Cinnamon-Delight-Icons at pinned commits to /usr/share/{themes,icons}; Xfce: appends @import panel-islands.css to Delight gtk.css | A | CSS patched by migrations 20260803120000, 20261120100100, 20261120100600 | no | no | OK(i): not run on 6.8 | V |
| 0170-b spices | Cinnamon | Cinnamenu@json, weather@mockturtl, 3 extensions (not enabled), copy-path/desktop-shortcut/kdeconnect Nemo actions from pinned cinnamon-spices commits; Xfce keeps only the actions; Cinnamenu schema defaults and icon forced to CaramOS | A | patched by Cinnamenu migrations | no | no | OK(i) | V |
| 0170-c panel dconf | Cinnamon | /etc/dconf/db/local.d/01-caramos-task17-panel (enabled-applets, sizes, pinned apps); dconf update | C | re-laid by 20260803120000 etc | no | yes (panel) | OK(v) keys exist | V |
| 0170-d systray sed | Cinnamon | python replace in systray@cinnamon.org applet.js (icon size cap, FILL->CENTER) | B | later patches by 20260803120000, 20261124180000; cinnamon_patches | no | no | OK(v) | V |
| 0170-e git transient | both | Installs git, purges it again at the end | F | - | no | no | OK(i) | V |
| 0200-a identity | both | Rewrites os-release (VERSION_CODENAME=wilma, UBUNTU_CODENAME=noble, CARAMOS_BASE), lsb-release, linuxmint/info, hostname caramos, /etc/issue; sed /etc/hosts | B+I | OTA rewrites codename; contradicts 0100 (caram vs wilma) | yes | no | CHG: MINT_VERSION 22.3, noble | V |
| 0200-b installer | both | Appends get_release()/get_release_name() to ubiquity misc.py (AST-checked), edits ubiquity debconf templates, ubiquity.desktop; usermod -c mint | I+B | - | no | no | OK(v) misc.py patch still valid in ubiquity 26.04 | V |
| 0200-c casper | both | sed /etc/casper.conf, /etc/live.conf (HOST, USERNAME) | I+B | - | no | no | OK(i) | V |
| 0200-d neofetch | both | /etc/profile.d/caramos-fetch.sh; wrapper /usr/local/bin/neofetch when neofetch exists | A +J | J: fastfetch replaced neofetch (migration 20261124130000) | profile.d yes | no | not needed on 27 (neofetch absent) | V |
| 0200-e grub and plymouth text | both | sed Linux Mint->CaramOS in /etc/default/grub, 50_linuxmint.cfg GRUB_DISTRIBUTOR, plymouth .plymouth/.script | B+I | - | /etc/default/grub yes | no | OK(i) | V |
| 0250-ubiquity | both | Three Python patches of ubiquity misc.py, gtkwidgets.py, ubi-partman.py (sound.target crash, alongside-resize labels) | I+B | - | no | no | OK(v): anchors found once in 26.04 | V |
| 0900-plymouth | both | Builds /usr/share/plymouth/themes/caramos, replaces default.plymouth symlink + update-alternatives, update-initramfs -u -k all | I+A+B | - | no | no | OK(i): initramfs tool on 27 unchecked | V |

## 1. Build scripts and config lists

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| scripts/extract.sh, repack.sh, boot_config.sh | both | Mount ISO, unsquashfs, patch isolinux/GRUB menus, splash, Plymouth boot line; mksquashfs, copy initrd to casper/initrd.lz, md5sum, xorriso | I | - | no | n/a | not checked on a 27 ISO | V |
| scripts/customize.sh apt step | both | chroot apt: dpkg --configure -a, Acquire::Retries file (removed later), sed /etc/apt/sources.list to the BizFly VN mirror, apt install packages.txt (+packages-<edition>.txt) | F+I+B | - | sources.list yes | n/a | OK(i) | V |
| scripts/overlay.sh | both | rsync config/includes.chroot (then .xfce) as root:root go-w, writing through symlinked targets; dconf compile; glib-compile-schemas | I | - | no | n/a | OK(i) | V |
| scripts/customize.sh asserts | both | Build-time asserts: zram conf, plymouth theme, hw-probe, fastfetch, divert of mint-remove-application, fcitx5 version >= +caramos2, xfdesktop4 >= +caramos1 | I | - | no | n/a | CHG: false passes with Mint/Ubuntu versions (G2) | V |
| scripts/ota_bootstrap.sh | both | Builds caramos-ota and App Center debs, installs them in the chroot, runs ALL migrations from 1.0.1, verifies Cinnamenu markers; Xfce: installs docklike, xfce4-caramos-plugin, xfdesktop4 from local build or PPA | I+F | - | no | n/a | CHG (G2) | V |
| config/package-lists/, config/archives/ (key, pin o=linuxmint 700) | both | Live-build leftovers; no script reads them (grep); the list names sddm, libreoffice, tlp, which the ISO removes | J | J (dead) | no | n/a | n/a | V |

## 4. Overlay config/includes.chroot (312 files) and includes.chroot.xfce (16 files), grouped by folder

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| includes.chroot/etc identity (os-release, lsb-release, issue, issue.net, hostname, timezone, default/locale, linuxmint/info) 8 files | both | Static identity text; written through symlinks (os-release, default/locale) | B | rewritten by OTA version_metadata.py and hook 0200 | yes (all in /etc) | yes (locale, hostname, timezone) | CHG: noble/zena codenames | V |
| includes.chroot/etc/dconf (profile/user + local.d 00-03) 5 files | both | System dconf db: theme, panel, screenshot keys, clipboard key | C | local.d files edited by ~20 migrations | yes if packaged | yes (panel, keys) | OK(v): keys exist | V |
| includes.chroot/etc/lightdm/slick-greeter.conf 1 | both | Greeter background, theme, logo | C | - | yes | no | OK(v) | V |
| includes.chroot/etc/profile.d/caramos-fcitx5.sh 1 | both | IM environment variables | C | same as hook 0150 | yes | no | OK(i) | V |
| includes.chroot/etc/skel (fcitx5, environment.d, .xinputrc, mimeapps.list, Desktop/nemo.desktop, flameshot autostart, sound@ spice json, mintwelcome norun.flag, empty .themes/.icons/.config/cinnamon) 12 | both | New-account defaults in /etc/skel | C+E | several edited by migrations (Lotus order, mimeapps, nemo name) | yes | yes in the copy: only new accounts get it | OK(v) sound json keys identical | V |
| includes.chroot/etc/xdg/autostart (org.fcitx.Fcitx5.desktop, caramos-theme.desktop) 2 | both | Fcitx autostart (overwrites fcitx5 package file); first-login theme applier | B+G | caramos-theme fixed by 20261212160000 | yes | rare | OK(i) | V |
| includes.chroot/etc/caramos-app-center/first-run 1 | both | Marker: App Center picker at first login | G | - | yes | no | OK(i) | V |
| includes.chroot/usr/bin/caramos-theme-apply 1 | both | First-login theme script | A | patched by 20261124140000, 20261215130000, v1_0_10 | no | no | OK(v) keys exist | V |
| includes.chroot/usr/lib/ubiquity/target-config/50caramos_root_label + usr/share/applications/ubiquity.desktop + pixmaps mintubiquity.png + usr/share/ubiquity-slideshow (22) 25 | both | Installer hook (root label), installer launcher, slideshow | I | duplicated by v1_0_6 and hook 0100 | no | no | OK(i) | V |
| includes.chroot/usr/lib/caramos (live-english, typing-off.sh) + usr/lib/systemd/system/caramos-live-english.service and its link in etc/systemd/system/multi-user.target.wants + usr/lib/ubiquity/target-config/60caramos_language + usr/share/ubiquity-slideshow/slides (en/ 5, l10n/vi/README) 11 | both | The boot entry "CaramOS (English)" of the USB: English session with Vietnamese typing off, the installed system in the chosen language, English installer slides (the slides index.html picks them by locale). They write /etc/default/locale and /etc/skel/.config/fcitx5/config, on the live system and on the system being installed only | I | - | no | no | not in the audit (after 2026-12-19) | V |
| includes.chroot/usr/share/backgrounds/caramos 80 | both | Wallpapers + Plymouth animation frames | A | collection also reinstalled by 20260804223346 | no | no | OK(i) | V |
| includes.chroot/usr/share/caramos 3 | both | ASCII logos for neofetch | A+J | J (neofetch gone; fastfetch has own) | no | no | n/a | V |
| includes.chroot/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json 1 | Cinnamon | Overwrites cinnamon-common file (pinned-apps default) | B | - | no | no | BRK: stale vs 6.8.7 (verified) | V |
| includes.chroot/usr/share/glib-2.0/schemas/99_caramos.gschema.override 1 | both | System-wide gsettings defaults (21 schemas: cinnamon, nemo, gnome interface, slick-greeter, light-locker, blueman...); edited by migrations | C | zz_caramos-ota overrides after Mint's | no (not in /etc) | yes (all are defaults) | CHG: terminal exec gnome-terminal | V |
| includes.chroot/usr/share/icons (hicolor + Tela-circle logo/start-here icons) 113 + pixmaps (caramos-*, start-here) 8 | both | CaramOS logo icons; overwrites linuxmint-logo-ring-symbolic and Tela start-here names | A+B | - | no | no | OK(i) | V |
| includes.chroot/usr/share/themes/CaramOS-Light 39 | both | Cinnamon theme CaramOS-Light | A | - | no | yes (user theme choice) | OK(i): not run on 6.8 | V |
| includes.chroot.xfce/etc/xdg/caramos-xfce (xfconf xml x6, panel docklike.rc, whiskermenu-1.rc, helpers.rc, xfce-mimeapps.list, autostart/Fcitx) 12 | Xfce | Xfce system defaults placed before Mint's via XDG_CONFIG_DIRS | C | edited by many Xfce migrations | yes | yes (account copies at first login) | OK(v)/CHG: power-manager | V |
| includes.chroot.xfce/etc/X11/Xsession.d/61caramos-xfce 1 | Xfce | Puts /etc/xdg/caramos-xfce first in XDG_CONFIG_DIRS | G | - | yes | no | OK(i): depends on Xsession.d 60x11-common_xdg_path | V |
| includes.chroot.xfce/etc/xdg/xfce4/panel/whiskermenu-1.rc + etc/dconf 03-caramos-xfce-nm-applet 2 | Xfce | Whisker rc default; nm-applet without icon | C | 20261210200000 | yes | rare | OK(v) | V |
| includes.chroot.xfce/usr/local/share/applications/thunar.desktop + usr/share/xfce4/helpers/nemo.desktop 2 | Xfce | Hides Thunar (shadow copy), Nemo as Xfce helper | B+A | - | no | no | OK(i) | V |

## 5. config/packages.txt and packages-xfce.txt

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| packages.txt: flameshot | both | Screenshot tool; Super+Shift+S and PrtSc call it; autostart disabled by migrations | F | - | no | yes (user may remove) | OK(v): 13.3.0 in resolute | V |
| packages.txt: copyq | both | Clipboard history for Super+V | F | also installed by migration 20261120100000 if missing | no | yes | BRK: CopyQ 13 breaks caramos-clipboard | V |
| packages.txt: ddcutil | both | External monitor brightness | F | also migration 20261120100300 | no | yes | OK(v) 2.2.5 | V |
| packages.txt: fonts-crosextra-carlito | both | Calibri-metric font | F | also migration 20261122100000 | no | yes | OK(v) | V |
| packages.txt: pst-utils | both | readpst for Windows migration | F | also migration 20261122100200 | no | yes | OK(v) | V |
| packages-xfce.txt: nemo, nemo-fileroller, cinnamon-l10n | Xfce | Nemo as file manager on Xfce | F | - | no | yes | CHG: nemo-fileroller removed by Mint 27 (pulls file-roller back) | V |
| packages-xfce.txt: xcape | Xfce | Super key alone opens menu | F | - | no | yes | OK(v) | V |

## 6. PPA and own packages

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| fcitx5 5.1.7-1build3+caramos2 (+ libfcitx5*, fcitx5-data, -modules) | both | Ubuntu source rebuilt with two patches: tray icon without focus, XSETTINGS ungrab flush (no 25 s freeze) | B+F | 2 patches also in packages/fcitx5; migrations 20261125090000, 20261209200000 only_upgrade | binary package files | n/a | CHG: resolute has 5.1.19; patches still apply (audit) | V |
| veyon 4.11.x +caramos (service, master...) | both | Upstream 4.11.x with 3 CaramOS patches (lock widget after raise, restart crashed server, restart after session close); replaces Ubuntu 4.7.5 | B+F | migration chain 4.11.5/.6/.7 | - | n/a | CHG: resolute has 4.9.7; PPA 4.11 noble build must be rebuilt | V |
| opensc (0.25 +caramos) | both | 5 patches for ePass2003 tokens (PIN info, secure messaging) | B+F | - | - | n/a | CHG: resolute 0.27, patches need rebasing | V |
| xfdesktop4 4.18.1-1build3+caramos1 (+data) | Xfce | Right-click New submenu (Create Folder/Document) | B+F | - | - | n/a | CHG: patch fails 4/4 hunks on 4.20.1 | V |
| xfce4-docklike-plugin 0.4.2-0caramos2 | Xfce | Docklike taskbar plugin with new-app-icon patch (noble has no package) | B+F | - | - | n/a | CHG: resolute ships 0.5.1; patch partly fails | V |
| xfce4-caramos-plugin | Xfce | Panel plugins: Control Center, clock, launcher, app name, Show desktop strip | A | - | - | n/a | CHG: rebuild for libxfce4panel 4.20 | V |
| caramos-gtk-trim 1.0.0 | both | GTK 3 module (gtk-3.0/modules/libcaramos-trim.so) that every GTK 3 program of the session loads through GTK_MODULES set in /etc/X11/Xsession.d/91caramos-trim; calls malloc_trim(0) 30 s after start and 5 s after a theme, icon, cursor or font change. On main 621ac04 its changelog is UNRELEASED and no package list or Depends names it yet | A+C | - | Xsession.d yes | no | not in the audit (after 2026-12-19) | V |
| fastfetch 2.71.0-0caramos1 | both | fastfetch with CaramOS logo/config (/etc/xdg/fastfetch/config.jsonc), absent in noble | A | - | config in /etc: yes | n/a | CHG: resolute archive has fastfetch without logo | V |
| caramos-ota | both | The OTA package (see sections 6-7) | A | - | several | n/a | CHG (G1) | V |
| caramos-business | both | Company LAN management: Rust agent, systemd units, polkit, session autostart | A+G | - | /etc/xdg/autostart yes | n/a | CHG: Build-Depends cargo-1.85 missing | V |
| caramos-ky-so | both | Digital-signature check/sign tools (needs opensc patches) | A | - | no | n/a | OK(i) | V |
| printer-driver-captdriver 0.2.1~git20260813 | both | Canon CAPT driver (absent in Debian/Ubuntu); postinst runs setup-printers | A+G | - | no | n/a | OK(i): new upload for resolute | V |
| caram-os-demo 1.0.1 | both | Demo package for PPA tests | A +J | J (demo) | no | n/a | n/a | V |

## 7. Files shipped by caramos-ota (payload)

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| caramos-ota: Python modules and bins (caramos_ota, _update, _notifier, _audit, caramos_daily_wallpaper; /usr/bin/caramos-*) | both | Update Center, updater, notifier, audit, daily wallpaper | A | - | no | no | CHG: release.py refuses non-noble | V |
| caramos-ota: systemd system units (check, auto-update, boot-update, system-update timers; canon-capt; dconf-update; boot-success; lab-veyon-check) | both | Daily check, auto and boot updates, background system updates | A+G | - | no | no | OK(i) | V |
| caramos-ota: grub-common.service.d/caramos-boot-success.conf | both | Drop-in extending the grub-common unit (GRUB menu after a failed boot) | B+G | - | no | no | OK(i) | V |
| caramos-ota: systemd user units (driver-check-hotplug, auto-update-notify path, reboot-notice path, notices timer, daily-wallpaper timer, templates timer, sound-level) | both | Per-session helpers; enabled for every user | G | - | no | no | OK(i) | V |
| caramos-ota: etc/X11/Xsession.d (85 nemo-menu, 85 nemo-desktop-labels, 85 firefox-touch, 86 clipboard-icon, 86 clipboard-words, 90 gtk4-renderer, 96 cinnamon-effects, 96 login-actions) | both | Session environment and login actions | C+G | - | yes (/etc) | no | OK(i) | V |
| caramos-ota: etc/xdg/autostart (notifier, driver-check, lab-session, xfce-super-key, xfce-trusted-launchers) | both | Autostart entries | G | - | yes | no | OK(i) | V |
| caramos-ota: etc/xdg/flameshot/flameshot.ini | both | System default: no startup message | C | - | yes | yes (user ini wins) | OK(i) | V |
| caramos-ota: etc/xdg/menus/applications-merged/caramos.menu + desktop-directories/caramos.directory | both | CaramOS folder in both menus | A+C | - | yes | no | OK(i) | V |
| caramos-ota: etc/apt/sources.list.d/caramos-ppa.sources + usr/share/keyrings/caramos-archive-keyring.gpg | both | PPA source, Suites: noble | A | - | yes | rare | CHG: Suites noble (G2) | V |
| caramos-ota: etc/logrotate.d/caramos-ota | both | Log rotation | A | - | yes | no | OK(i) | V |
| caramos-ota: usr/share/glib-2.0/schemas/60_caramos-ota.gschema.override | both | Defaults: report poll 60 s, thumbnails always, XFCE terminal, update welcome off, calculator thousands, XFCE file dialog size, system-monitor graphs | C | - | no | yes (defaults only) | OK(i); system-monitor key moot on 27 | V |
| caramos-ota: zz_caramos-ota.gschema.override + control-center gschema.xml | both | Fonts after Mint's override; accent colour schema | C+A | - | no | yes | OK(v) | V |
| caramos-ota: usr/share/applications/{x-cinnamon,xfce}-mimeapps.list + caramos-*.desktop | both | Default apps per desktop; menu entries | C+A | replaced /etc/xdg/mimeapps.list conffile (1.4.0/1.5.0) | no | yes (user's mimeapps wins) | OK(i) | V |
| caramos-ota: usr/share/themes/Cinnamon-Delight-Dark, usr/share/icons/Bibata-Modern-Classic-CaramOS, hicolor icons, usr/share/cinnamon/styles.d/30_caramos.styles | both | Dark theme variant, busy cursor theme, app icons, Cinnamon style list | A | - | no | yes (theme choice) | OK(i) | V |
| caramos-ota: applets to /usr/share/cinnamon/applets (control-center, help, printers) | Cinnamon | Three CaramOS applets (files into a dir owned by cinnamon-common) | A | - | no | no | OK(i): not loaded on 6.8 | V |
| caramos-ota: udev (71 caramos-capt-printers, 72 canon-capt), modules-load.d caramos-ddc.conf, cups usb quirks, polkit action | both | Hardware and privilege glue | A | - | no | no | OK(i) | V |
| caramos-ota: usr/share/nemo/actions/caramos-unicode.nemo_action | both | Unicode converter action | A | - | no | no | OK(i) | V |
| caramos-ota: usr/share/caramos-ota/* (helpers, templates, xfce control center, css, slideshow, keys, daily-wallpaper photos.json) | both | Support files | A | - | no | no | OK(i) | V |
| caramos-ota: CaramOS Looks (usr/bin/caramos-customize, usr/share/caramos-ota/{customize,look-system,desktop-directories,copyq}, extension caramos-look@caramos, applet caramos-appname@caramos, themes caramos-light and caramos-dark, icons caramos-windows-cursors, Xsession.d 86caramos-clipboard-icon, 97caramos-look-first-login, 97caramos-look-refresh, autostart caramos-customize-first-run and caramos-look-login, etc/skel/.config/caramos/look/first-run, etc/xdg/caramos-xfce/menus/applications-merged/caramos-order.menu, mime type, Nemo action, polkit actions) | both | The look chooser, its engine, and what a first login needs | A+C+G | - | yes (/etc) | yes (the look is the user's choice) | not in the audit (after 2026-12-19) | V |
| caramos-ota: boot animation (plymouth theme caramos-khe, usr/lib/caramos-ota/boot-cover*, boot-cover.z, lightdm.conf.d/60-caramos-boot-cover.conf) + casper-md5check.service.d/caramos-live-only.conf | both | The petals light up from the boot screen to the desktop; the check of the live USB does not run on the installed system | A+C+G | - | no | no | not in the audit (after 2026-12-19) | V |
| App Center (submodule, caramos-app-center) | both | Listed only; installed from GitHub release by caramos_ota/app_center.py and bundled into the ISO | F | - | - | - | - | V |

## 8. caramos-ota code outside migrations that changes the system

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| caramos_ota_update/cinnamon_patches.py (+ debian triggers) | Cinnamon | Re-applies patches of cinnamon-common (appGroup.js, systray applet.js, cs_backgrounds.py, calendar.js/applet.js, inputMethod.js, panel.js) and nemo-data change-background.nemo_action; run by postinst configure and the 6 interest-noawait triggers; only for migrations in the ledger | B | - | no | no | CHG: running-dot patch and password patch fail on 6.8.7 | V |
| caramos-nemo-menu (postinst + libnemo-extension trigger) | both | Regenerates Nemo menu XML and nemo CSS copies in /var/lib/caramos-ota/nemo-menu; Xsession.d files point G_RESOURCE_OVERLAYS at them; --remove on prerm | B | - | no | no | OK(v) | V |
| caramos_ota/system_update*.py (+ system-update.timer) | both | Daily apt-get of waiting upgrades: security phase then the rest, no removals, skips battery; SYSTEM_UPDATES in /etc/caramos-ota/auto-update.conf | F+G | - | conf file is runtime, not shipped | yes (switch) | OK(i): not run on apt 3.2 | V |
| caramos_ota/auto_update.py (+ auto-update.service, boot-update.service) | both | Installs CaramOS updates (this package, migrations) unattended with --force-confold; defers per-user changes to next login (deferred.py) | F+G | - | no | yes (switch) | OK(i) | V |
| caramos_ota/app_center.py | both | Daily: downloads App Center .deb from GitHub, verifies gpgv signature + sha256, installs/upgrades | F | - | no | no | OK(i) | V |
| caramos_ota/own_apps.py | both | Upgrades installed caramos-business, caramos-ky-so, xfce4-caramos-plugin, xfdesktop4(-data) from PPA; respects apt hold | F | - | no | no | OK(i) | V |
| caramos_ota/package_scripts.py | both | Patches the postinst/prerm of other packages (WPS Office) in /var/lib/dpkg/info so they survive Vietnamese folder names | B+H | - | no | no | OK(i) | V |
| caramos_ota_update/deferred.py + caramos-ota-dconf-update.service + Xsession.d 96 login-actions | both | Queues what must not change under a running session: dconf update at next boot, per-user steps at next login | G+D | - | no | no | OK(i) | V |
| caramos_ota_update/autologin_keyring.py | both | Creates/opens a login keyring in ~/.local/share/keyrings at LightDM autologin | E+G | - | no | no | OK(v) | V |
| caramos_ota_update/firefox_policies.py | both | Merges AutoLaunchProtocolsFromOrigins into /etc/firefox/policies/policies.json (shared with caramos-business) | B | - | yes (/etc) | no | OK(v) | V |
| caramos_ota_update/zalo_update.py | both | Background download of pinned Zalo AppImage | A+H +J | J (App Center installs Zalo) | no | no | OK(i) | V |
| caramos_ota/cinnamon_effects.py + Xsession.d/96caramos-cinnamon-effects | Cinnamon | Once per account: turns Cinnamon animations off when there is no GPU driver (gsettings in the user's dconf) | D | - | no | yes (Settings can re-enable) | OK(v) keys exist | V |
| caramos_ota/gtk_renderer.py, gl_off.py + Xsession.d/90caramos-gtk4-renderer | both | GSK_RENDERER=cairo for the session without a GPU; GDK_DEBUG=gl-disable in CaramOS apps | C | - | Xsession.d yes | no | OK(i) | V |
| caramos_ota/opengl_apps.py (postinst) | both | flatpak override --system --unset-env=GSK_RENDERER for video players (files in /var/lib/flatpak/overrides) | C+B | - | no | rare | OK(i) | V |
| caramos_ota_update/version_metadata.py, context.update_release_file, release.py | both | Writes /etc/caramos-release and codename lines in os-release, lsb-release, linuxmint/info at each update | B | - | yes | no | CHG: noble/zena hard-coded (G1) | V |
| caramos_ota/stats.py, notices.py | both | Daily anonymous ping to CaramOS site; fetch of team notices every 4 h (user timer) | G | - | no | no | OK(i) | V |
| caramos_daily_wallpaper | both | Each day downloads a photo; folder in Backgrounds (user's dconf source) | D+E | - | no | yes | OK(i) | V |
| control_center_restart.py (postinst) + session_restart.py | both | Restarts Xfce Control Center when its files changed; reboot helpers | G | - | no | no | OK(i) | V |
| caramos_ota/{look_chooser,look_sets,welcome}.py, caramos_ota_update/look.py + /var/lib/caramos-ota/look-sources-changed (postinst, triggers, runner.py) | both | Opens the look chooser and the welcome window; the daily check downloads newer look sets into /usr/share/{icons,themes}/caramos-* and /usr/share/caramos/look (only on computers with one look for all accounts); migrations leave accounts with a look of their own alone; the mark makes each account's look again at its next login | A+E+G | - | no | yes | not in the audit (after 2026-12-19) | V |

## 9. debian maintainer scripts and triggers of caramos-ota

| item | ed | what it changes | kind | superseded / obsolete | /etc conffile? | user may have changed | noble vs resolute (audit) | basis |
|---|---|---|---|---|---|---|---|---|
| debian/postinst configure | both | Creates /var/lib,/var/log dirs; enable + start check and system-update timers (--no-block); runs caramos-nemo-menu; cinnamon_patches; opengl_apps; deletes old /etc/xdg/mimeapps.list.dpkg-remove/.dpkg-new by md5; control_center_restart | G+B+H | - | no | no | OK(i) | V |
| debian/postinst triggered | both | cinnamon_patches + caramos-nemo-menu after cinnamon-common/nemo changes | B | - | no | no | OK(v) trigger paths exist in 6.8 | V |
| debian/triggers (6 interest-noawait: cinnamon applets grouped-window-list, systray, calendar, cinnamon-settings/modules, js/misc, js/ui; libnemo-extension.so.1; change-background.nemo_action) | both | Watches files of other packages | B | - | no | no | OK(v) | V |
| debian/preinst | both | Moves unchanged /etc/xdg/mimeapps.list (old conffile) aside; saves md5sums for control_center_restart | H +J | J once no machine is below 1.5.1 (conffile transition H-1207) | no | no | n/a | V |
| debian/postrm | both | Purge removes /var/lib/caramos-ota; daemon-reload; restores mimeapps on abort | H +J | J for the abort path of preinst | no | no | n/a | V |
| debian/prerm | both | Disables check timer; caramos-nemo-menu --remove | G+B | - | no | no | n/a | V |
| debian/rules override_dh_installsystemd | both | Enables all units but never starts/stops them on upgrade (self-update from inside the check) | G | - | no | no | n/a | V |

### D/E rows (per-user state) in the migrations: 44

20260715090258_install_control_center; 20260803120000_apply_three_dock_taskbar; 20260804223346_change_default_wallpaper; 20260805111120_update_taskbar_pins_cleanup_desktop; 20261009120000_add_app_center_launcher; 20261010120100_lighten_desktop_session; 20261012180000_add_help_applet; 20261014120000_stop_copyq_autostart; 20261016220000_translate_cinnamon_spices; 20261022120000_start_fcitx_at_login; 20261105120000_keep_lotus_settings; 20261112100000_screenshot_shortcuts; 20261119100000_open_office_documents; 20261119100200_lighten_xfce_session; 20261120100000_clipboard_history; 20261120100400_xfce_lunar_clock; 20261120100500_xfce_round_menus; 20261120100700_windows_shortcuts; 20261122100100_administrative_templates; 20261124100000_show_desktop_button; 20261124100100_xfce_super_d_super_e; 20261124100200_print_screen_to_clipboard; 20261124140000_show_trash_on_desktop; 20261125120000_computer_lab_stays_connected; 20261125130000_lock_screen_later; 20261125130100_autologin_keyring; 20261126200100_xfce_notifications_bottom_right; 20261205100100_print_queue; 20261205100200_xfce_timed_screenshot; 20261210180000_vietnamese_dates_and_files_icon; 20261210190000_login_names_readable; 20261211140000_xfce_file_dialogs_fit; 20261211160000_look_extension_for_everyone; 20261213200000_xfce_windows_open_centred; 20261213200100_login_list_readable; 20261215100100_login_back_button_visible; 20261215130000_smooth_busy_cursor; 20261215210000_lighten_cinnamon_session; 20261216100000_invite_to_new_look; 20261218100000_app_center_desktop_icon; v1_0_10; v1_0_7; v1_0_8; v1_0_9

### I rows (build-time only): 19

v1_0_6; 0100-a removals; 0100-b package-data-downloads; 0100-d locale and timezone; 0100-f installer branding; 0100-i small edits; 0200-a identity; 0200-b installer; 0200-c casper; 0200-e grub and plymouth text; 0250-ubiquity; 0900-plymouth; scripts/extract.sh, repack.sh, boot_config.sh; scripts/customize.sh apt step; scripts/overlay.sh; scripts/customize.sh asserts; scripts/ota_bootstrap.sh; includes.chroot/usr/lib/ubiquity/target-config/50caramos_root_label + usr/share/applications/ubiquity.desktop + pixmaps mintubiquity.png + usr/share/ubiquity-slideshow (22) 25; includes.chroot/usr/lib/caramos + caramos-live-english.service + target-config/60caramos_language + slides/en and l10n 11

### J rows (obsolete for a fresh system): 30

- 20261003210000_fix_system_file_ownership: J on any ISO built after the rsync --chown fix
- 20261005110000_update_zalo_appimage: 20261018120100, then App Center installs Zalo
- 20261006090000_fix_forced_locale: J: hook 0100 no longer writes LC_ALL
- 20261006090100_fix_lotus_boot_deadlock: 20261130120100; v1_0_12 is the older form
- 20261010120000_remove_unused_icon_colours: J: hook 0100 installs standard colour only
- 20261018120100_update_zalo_native_calls: J: App Center installs Zalo
- 20261117100000_lotus_source_amd64_only: J: hook 0150 writes it with arch=amd64
- 20261125090000_fcitx5_tray_shows_input_method: 20261209200000 same packages
- 20261125120100_veyon_lock_and_demo_show: 20261126120000, 20261205100000, 20261212120000
- 20261126120000_computer_lab_veyon_4_11: 20261205100000
- 20261205100000_computer_lab_veyon_4_11_6: 20261212120000
- 20261210190000_login_names_readable: extended by 20261213200100, 20261215100100 (same file)
- 20261212160000_theme_setup_first_login_only: J: overlay file fixed
- 20261213200100_login_list_readable: rewrites same file as 20261210190000
- 20261216100000_invite_to_new_look: J2: new accounts get the first-run mark from /etc/skel
- 20261220120000_lunar_mark_orange: J2: 20261120100200 writes orange itself since main 621ac04
- v1_0_10: J: panel keys superseded by 20260803120000 / hook 0170
- v1_0_11: J
- v1_0_12: 20261006090100 then 20261130120100
- v1_0_2: J on 22.3 already a no-op (autostart name differs)
- v1_0_5: superseded by 20261004120000 values
- v1_0_7: J: re-laid by 20260803120000
- v1_0_8: J: 20260805111120 and 20261215140000 (hides it)
- 0200-d neofetch: J: fastfetch replaced neofetch (migration 20261124130000)
- config/package-lists/, config/archives/ (key, pin o=linuxmint 700): J (dead)
- includes.chroot/usr/share/caramos 3: J (neofetch gone; fastfetch has own)
- caram-os-demo 1.0.1: J (demo)
- caramos_ota_update/zalo_update.py: J (App Center installs Zalo)
- debian/preinst: J once no machine is below 1.5.1 (conffile transition H-1207)
- debian/postrm: J for the abort path of preinst

### Rows with kind B (touch another package's files): 67 (mechanisms are summarised at the top)

20260803120000_apply_three_dock_taskbar; 20260804223346_change_default_wallpaper; 20261004120000_fix_mint_base_codename; 20261006090000_fix_forced_locale; 20261006090100_fix_lotus_boot_deadlock; 20261010120100_lighten_desktop_session; 20261014120000_stop_copyq_autostart; 20261018120000_restore_taskbar_after_cinnamon_update; 20261118090000_files_new_menu; 20261119100200_lighten_xfce_session; 20261120100200_lunar_calendar; 20261123120000_hidden_password_typing; 20261124120000_desktop_icon_labels; 20261124180000_tray_icons_keep_their_place; 20261125130200_online_accounts_sign_in; 20261125130300_apps_site_install_links; 20261130120100_lotus_server_without_reload; 20261210100000_boot_screen_khe; 20261210120000_nemo_menu_spaces; 20261213170000_hide_mint_update; 20261214100000_xfce_plugins_in_panel; 20261215100000_taskbar_apps_keep_their_room; 20261215120000_start_menu_keeps_typing; 20261215140000_hide_software_manager; 20261215210000_lighten_cinnamon_session; 20261215220000_bluetooth_waits_flameshot_dbus; 20261220120000_lunar_mark_orange; v1_0_2; v1_0_4; v1_0_5; v1_0_6; 0100-b package-data-downloads; 0100-d locale and timezone; 0100-e identity files; 0100-f installer branding; 0100-g mint-artwork override; 0100-i small edits; 0150-d autostart and helper; 0170-d systray sed; 0200-a identity; 0200-b installer; 0200-c casper; 0200-e grub and plymouth text; 0250-ubiquity; 0900-plymouth; scripts/customize.sh apt step; includes.chroot/etc identity (os-release, lsb-release, issue, issue.net, hostname, timezone, default/locale, linuxmint/info) 8 files; includes.chroot/etc/xdg/autostart (org.fcitx.Fcitx5.desktop, caramos-theme.desktop) 2; includes.chroot/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json 1; includes.chroot/usr/share/icons (hicolor + Tela-circle logo/start-here icons) 113 + pixmaps (caramos-*, start-here) 8; includes.chroot.xfce/usr/local/share/applications/thunar.desktop + usr/share/xfce4/helpers/nemo.desktop 2; fcitx5 5.1.7-1build3+caramos2 (+ libfcitx5*, fcitx5-data, -modules); veyon 4.11.x +caramos (service, master...); opensc (0.25 +caramos); xfdesktop4 4.18.1-1build3+caramos1 (+data); xfce4-docklike-plugin 0.4.2-0caramos2; caramos-ota: grub-common.service.d/caramos-boot-success.conf; caramos_ota_update/cinnamon_patches.py (+ debian triggers); caramos-nemo-menu (postinst + libnemo-extension trigger); caramos_ota/package_scripts.py; caramos_ota_update/firefox_policies.py; caramos_ota/opengl_apps.py (postinst); caramos_ota_update/version_metadata.py, context.update_release_file, release.py; debian/postinst configure; debian/postinst triggered; debian/triggers (6 interest-noawait: cinnamon applets grouped-window-list, systray, calendar, cinnamon-settings/modules, js/misc, js/ui; libnemo-extension.so.1; change-background.nemo_action); debian/prerm
