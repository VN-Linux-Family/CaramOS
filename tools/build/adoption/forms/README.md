# forms: older forms of other packages' files

Written by `../adoption_tables.py --write`, never by hand. Each `<target path with / as __>/<first 8 digits of the sha256>.patch`
is a diff from the file that dpkg records for its package to a form of it that CaramOS 1.x wrote on machines
(an ISO or a migration; `index.tsv` has its sources). `patch -R` on that form gives the package's file back.
2d copies the ones its patches need as `<file name>.1x-<id>.patch`.

**Whose files they are.** Each diff holds lines of the package's own file, which the pack of seeds keeps under the
licence that `../licences.tsv` names for that package (full notices: `/usr/share/doc/<package>/copyright`). A diff is
written only where the pack holds that file; for every other form `index.tsv` says `no original here`.

| Package | Licence | Files |
|---|---|---|
| base-files | GPL-2+ | `/etc/issue`, `/etc/issue.net`, `/etc/lsb-release`, `/usr/lib/os-release` |
| cinnamon-common | GPL-2+ | `/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js`, `/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js`, `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js`, `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json`, `/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js`, `/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py`, `/usr/share/cinnamon/js/misc/inputMethod.js`, `/usr/share/cinnamon/js/ui/panel.js` |
| mint-artwork | GPL-3+ | `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf`, `/usr/share/glib-2.0/schemas/mint-artwork.gschema.override` |
| mint-common | GPL-2+ | `/usr/bin/mint-remove-application` |
| mint-info-cinnamon | GPL-2+ | `/etc/linuxmint/info` |
| mint-info-xfce | GPL-2+ | `/etc/linuxmint/info` |
| mintchat | GPL-3+ | `/usr/share/linuxmint/mintchat/mintchat.ui` |
| mintdrivers | GPL-2+ | `/usr/lib/linuxmint/mintdrivers/mintdrivers.py`, `/usr/share/linuxmint/mintdrivers/main.ui` |
| mintreport | GPL-3+ | `/usr/lib/linuxmint/mintreport/app.py`, `/usr/share/linuxmint/mintreport/mintreport.ui`, `/usr/share/linuxmint/mintreport/reports/060_timeshift-no-setup/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/070_new-release/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/071_new_major_release/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/080_release-eol/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/100_usrmerge-not-done/MintReportInfo.py` |
| mintsources | GPL-3+ | `/usr/lib/linuxmint/mintSources/mintSources.py` |
| mintupdate | GPL-3+ | `/usr/lib/linuxmint/mintUpdate/mintUpdate.py`, `/usr/lib/linuxmint/mintUpdate/rel_upgrade.py`, `/usr/share/linuxmint/mintupdate/main.ui` |
| mintwelcome | GPL-3+ | `/usr/lib/linuxmint/mintwelcome/mintwelcome.py`, `/usr/share/linuxmint/mintwelcome/mintwelcome.ui` |
| nemo | GPL-2+ | `/usr/share/applications/nemo.desktop` |
| nemo-data | GPL-2+ | `/usr/share/nemo/actions/change-background.nemo_action` |
| ubiquity-frontend-gtk | GPL-2+ | `/usr/share/applications/ubiquity.desktop` |
| ubuntu-system-adjustments | GPL-2+ | `/etc/default/grub.d/50_linuxmint.cfg` |
| xfce4-docklike-plugin | GPL-3 | `/usr/share/xfce4/panel/plugins/docklike.desktop` |
| xfce4-panel | GPL-2+, LGPL-2.1+ | `/usr/share/xfce4/panel/plugins/systray.desktop` |
| xfce4-whiskermenu-plugin | GPL-2+ | `/usr/share/xfce4/panel/plugins/whiskermenu.desktop` |
