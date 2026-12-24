# forms: older forms of other packages' files

Written by `../adoption_tables.py --write`, never by hand. Each `<target path with / as __>/<first 8 digits of the sha256>.patch`
is a diff from the file that dpkg records for its package to a form of it that CaramOS 1.x wrote on machines
(an ISO or a migration; `index.tsv` has its sources). `patch -R` on that form gives the package's file back.
2d copies the ones its patches need as `<file name>.1x-<id>.patch`.

**Whose files they are.** Each diff holds lines of the package's own file, which the pack of seeds keeps under the
licence that `../licences.tsv` names for that package. The copyright below is that of `../holders.tsv`, taken from the
package's own copyright file. A diff is written only where the pack holds that file; for every other form `index.tsv`
says `no original here`. It says `checksum only` where nothing in this repository keeps the text of a form
(`../checksum-only.tsv`).

| Package | Copyright | Licence | Source | Files |
|---|---|---|---|---|
| base-files | 1995-2011 Software in the Public Interest (written by Ian Murdock and Bruce Perens); changed by Ubuntu and Linux Mint | GPL-2+ | source package base-files of Linux Mint (packages.linuxmint.com) | `/etc/issue`, `/etc/issue.net`, `/etc/lsb-release`, `/usr/lib/os-release` |
| cinnamon-common | 1989-2000 Free Software Foundation, Inc.; 1999-2001 Eazel, Inc.; 2000 Helix Code, Inc.; 2001 George Lebl; 2002 Sun Microsystems Inc.; 2006-2008 OpenedHand Ltd; 2007-2011 Red Hat, Inc.; 2008 Intel Corp; 2009 Marcelo Jorge Vieira (metal); 2011 Giovanni Campagna; 2013-2014 Jonas Kümmerlin | GPL-2+ | https://github.com/linuxmint/cinnamon | `/usr/share/cinnamon/applets/calendar@cinnamon.org/applet.js`, `/usr/share/cinnamon/applets/calendar@cinnamon.org/calendar.js`, `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/appGroup.js`, `/usr/share/cinnamon/applets/grouped-window-list@cinnamon.org/settings-schema.json`, `/usr/share/cinnamon/applets/systray@cinnamon.org/applet.js`, `/usr/share/cinnamon/cinnamon-settings/modules/cs_backgrounds.py`, `/usr/share/cinnamon/js/misc/inputMethod.js`, `/usr/share/cinnamon/js/ui/panel.js` |
| mint-artwork | 2012-2018 Linux Mint | GPL-3+ | source package mint-artwork of Linux Mint (packages.linuxmint.com) | `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf`, `/usr/share/glib-2.0/schemas/mint-artwork.gschema.override` |
| mint-common | 2009-2014 Clement Lefebvre | GPL-2+ | source package mint-common of Linux Mint (packages.linuxmint.com) | `/usr/bin/mint-remove-application` |
| mint-info-cinnamon | no holder named; packaged by Clement Lefebvre | GPL-2+ | source package mint-info of Linux Mint (packages.linuxmint.com) | `/etc/linuxmint/info` |
| mint-info-xfce | no holder named; packaged by Clement Lefebvre | GPL-2+ | source package mint-info of Linux Mint (packages.linuxmint.com) | `/etc/linuxmint/info` |
| mintchat | 2024 Clement Lefebvre | GPL-3+ | source package mintchat of Linux Mint (packages.linuxmint.com) | `/usr/share/linuxmint/mintchat/mintchat.ui` |
| mintdrivers | 2013-2014 Clement Lefebvre | GPL-2+ | source package mintdrivers of Linux Mint (packages.linuxmint.com) | `/usr/lib/linuxmint/mintdrivers/mintdrivers.py`, `/usr/share/linuxmint/mintdrivers/main.ui` |
| mintreport | 2017 Linux Mint | GPL-3+ | https://github.com/linuxmint/mintreport | `/usr/lib/linuxmint/mintreport/app.py`, `/usr/share/linuxmint/mintreport/mintreport.ui`, `/usr/share/linuxmint/mintreport/reports/060_timeshift-no-setup/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/070_new-release/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/071_new_major_release/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/080_release-eol/MintReportInfo.py`, `/usr/share/linuxmint/mintreport/reports/100_usrmerge-not-done/MintReportInfo.py` |
| mintsources | 2013-2014 Clement Lefebvre | GPL-3+ | https://github.com/linuxmint/mintsources | `/usr/lib/linuxmint/mintSources/mintSources.py` |
| mintupdate | 2007-2015 Clement Lefebvre | GPL-3+ | https://github.com/linuxmint/mintupdate | `/usr/lib/linuxmint/mintUpdate/mintUpdate.py`, `/usr/lib/linuxmint/mintUpdate/rel_upgrade.py`, `/usr/share/linuxmint/mintupdate/main.ui` |
| mintwelcome | 2009-2014 Clement Lefebvre | GPL-3+ | https://github.com/linuxmint/mintwelcome | `/usr/lib/linuxmint/mintwelcome/mintwelcome.py`, `/usr/share/linuxmint/mintwelcome/mintwelcome.ui` |
| nemo | 1999-2008 Free Software Foundation, Inc.; 1999-2001 Eazel, Inc.; 1999-2004 Red Hat, Inc.; 2001 Maciej Stachowiak; 2002 Anders Carlsson, Bent Spoon Software, Christophe Fergeau, Darin Adler, Sun Microsystems, Inc.; 2003-2004 Marco Pesenti Gritti; 2003-2005 Christian Persch; 2004 James Willcox; 2005 Mr Jamie McCracken, Vincent Untz; 2006 Paolo Borelli; 2007 Martin Wehner, Novell, Inc.; 2007-2011 Amos Brocco; 2008-2010 Cosimo Cecchi; 2009 Alexander Larsson | GPL-2+ | https://github.com/linuxmint/nemo | `/usr/share/applications/nemo.desktop` |
| nemo-data | as nemo, whose source it is built from | GPL-2+ | https://github.com/linuxmint/nemo | `/usr/share/nemo/actions/change-background.nemo_action` |
| ubiquity-frontend-gtk | 2005 Javier Carranza; 2005-2010 Canonical Ltd.; 2007 Mario Limonciello | GPL-2+ | source package ubiquity of Linux Mint (packages.linuxmint.com) | `/usr/share/applications/ubiquity.desktop` |
| ubuntu-system-adjustments | no holder named; packaged by Clement Lefebvre | GPL-2+ | source package ubuntu-system-adjustments of Linux Mint (packages.linuxmint.com) | `/etc/default/grub.d/50_linuxmint.cfg` |
| xfce4-docklike-plugin | 2019-2023 Nicolas Szabo; 2020-2023 David Keogh; 2003-2023 The Xfce development team | GPL-3 | https://gitlab.xfce.org/panel-plugins/xfce4-docklike-plugin | `/usr/share/xfce4/panel/plugins/docklike.desktop` |
| xfce4-panel | 2005-2007 Jasper Huijsmans; 2007-2011 Nick Schermer; for the systray also 2002 Anders Carlsson, 2003-2004 Benedikt Meurer and Olivier Fourdan, 2003-2006 Vincent Untz | GPL-2+, LGPL-2.1+ | https://www.xfce.org/ | `/usr/share/xfce4/panel/plugins/systray.desktop` |
| xfce4-whiskermenu-plugin | 2013 Graeme Gott | GPL-2+ | https://archive.xfce.org/src/panel-plugins/xfce4-whiskermenu-plugin/ | `/usr/share/xfce4/panel/plugins/whiskermenu.desktop` |
