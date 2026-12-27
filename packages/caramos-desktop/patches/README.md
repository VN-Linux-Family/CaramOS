# CaramOS's changes to other packages' files

One patch per file: `<name>/<major.minor of the package>/<file name>.patch`, a diff from the package's own file to
CaramOS's. `<file name>.1x-<id>.patch` is a diff from the same file to an older form that CaramOS 1.x left on machines.
`<file name>.1x-blocks` is for older forms of which nobody needs the text: it lists the SHA-256 of the lines that CaramOS
had marked in the file, and the rest of the file is the package's own (`lib/patches.sh`, `caramos_patches_unblock`).
`callers.tsv` says what has to call the changed code: a patch can apply and do nothing (`tools/qa/README.md`). The folders
`6.8` are for Mint 27's Cinnamon and are in the packages of both series (`series/README.md`, 4); when the patch of 6.6
changes, `tests/test_series.py` asks for the one of 6.8. A patch that only Mint 27 has is in `series/resolute/patches/`. `tests/data/mint-22.3/index.tsv`, `tests/data/mint-27/index.tsv` and,
for the Xfce edition of 22.3, `tests/data/noble-xfce/index.tsv` list the files, and `tests/data/forms-1.x/index.tsv` the
older forms.

## Licences

The context lines and the removed lines come from the packages and keep their licence. The added lines are CaramOS's:
2026 Vietnam Linux Family, GPL-3+. The unchanged files in `tests/data/mint-22.3/<package>/`,
`tests/data/mint-27/<package>/` and `tests/data/noble-xfce/<package>/` are the packages' alone.
[`debian/copyright.d/60-cinnamon-code`](../debian/copyright.d/60-cinnamon-code) and
[`60-xfce-plugins`](../debian/copyright.d/60-xfce-plugins), and for the packages of resolute
[`70-mint-27`](../series/resolute/debian/copyright.d/70-mint-27) and
[`71-words`](../series/resolute/debian/copyright.d/71-words), say the same in every package's copyright file; change
them and this file together.

| Package | Patches | Licence of its lines |
| --- | --- | --- |
| `cinnamon-common`, `cinnamon` (source `cinnamon`) | `running-dot`, `wallpaper-collection`, `lunar`, `hidden-password`, `tray-order`, `taskbar-room`, `shown-password`; for Mint 27 alone `hidden-password-fcitx`, `driver-notice`, `modal-dialogs`, `notices`, `lock-screen-words`, `vietnamese-screenshot` | GPL-2+ |
| `cinnamon-screensaver` | `lock-screen-password` | GPL-2+ |
| `nemo-data` (source `nemo`) | `nemo-menu-spaces` | GPL-2+ |
| `mintreport` | `mintreport-look` | GPL-3+ |
| `clockenstein-calendar`, `clockenstein-clocks`, `clockenstein-daemon` (source `clockenstein`) | for Mint 27 alone `vietnamese-calendar`, `vietnamese-clocks`, `clocks-alarm-name` | GPL-3 |
| `unfold`, `velocitty`, `superlight`, `xepub` | for Mint 27 alone `vietnamese-<package>` | GPL-3+ |
| `captain` | for Mint 27 alone `captain-buttons` | GPL-2+ |
| `mintsysadm` | for Mint 27 alone `mintsysadm-menu`, `account-password` | GPL-3+ |
| `mint-artwork` | none, only `linuxmint.xml` in the test data | GPL-3+ |
| `xfce4-whiskermenu-plugin` | `whiskermenu-in-panel` | GPL-2+ |
| `xfce4-docklike-plugin` | `docklike-in-panel` | GPL-3 |
| `xfce4-panel` | `systray-in-panel` | GPL-2+ |
| `gvfs-backends` (source `gvfs`) | none, only `goa.monitor` in the test data | LGPL-2+ |

GPL-2+ is version 2 of the GNU General Public License or, at your option, any later version
([text of version 2](https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt)); GPL-3 is version 3 alone, and GPL-3+
version 3 or any later version ([LICENSE](../../../LICENSE)); LGPL-2+ is version 2 of the GNU Library General Public
License or any later version ([text of version 2](https://www.gnu.org/licenses/old-licenses/lgpl-2.0.txt)). All of it
comes without any warranty.

Copyright holders, as each package's `/usr/share/doc/<package>/copyright` names them for these files (`Files: *`):

- **`cinnamon-common`**, <https://github.com/linuxmint/cinnamon>: 1989-1991, Free Software Foundation, Inc; 2011,
  Giovanni Campagna; 2008, Intel Corp; 2013-2014, Jonas Kümmerlin; 2009, Marcelo Jorge Vieira (metal); 2008-2011, Red
  Hat, Inc; 1999-2001, Eazel, Inc; 2001, George Lebl; 2000, Helix Code, Inc; 2006-2008, OpenedHand Ltd; 2007-2011, Red
  Hat, Inc; 2002, Sun Microsystems Inc; 1997-2000, The Free Software Foundation.
- **`cinnamon-screensaver`**, <https://github.com/linuxmint/cinnamon-screensaver>: 1989-1991, Free Software Foundation,
  Inc; 1991-2004, Jamie Zawinski; 2002, Sun Microsystems; 2003, Bill Nottingham; 2004-2006, William Jon McCann; 2006, Ray
  Strode; 2016, Michael Webster.
- **`nemo-data`**, <https://github.com/linuxmint/nemo>: 2009, Alexander Larsson; 2007-2011, Amos Brocco; 2002, Anders
  Carlsson; 2002, Bent Spoon Software; 2003-2005, Christian Persch; 2002, Christophe Fergeau; 2008-2010, Cosimo Cecchi;
  2002, Darin Adler; 1999-2001, Eazel, Inc; 1999-2000 and 2008, Free Software Foundation, Inc; 2004, James Willcox;
  2001, Maciej Stachowiak; 2003-2004, Marco Pesenti Gritti; 2007, Martin Wehner; 2005, Mr Jamie McCracken; 2007, Novell,
  Inc; 2006, Paolo Borelli; 1999-2000 and 2004, Red Hat, Inc; 2002, Sun Microsystems, Inc; 2005, Vincent Untz.
- **`mintreport`**, <https://github.com/linuxmint/mintreport>: 2017, Linux Mint.
- **`clockenstein-calendar`**, **`clockenstein-clocks`**, **`clockenstein-daemon`**,
  <https://github.com/xapp-project/clockenstein>: 2026, Clockenstein contributors; **`unfold`**, <https://github.com/xapp-project/unfold>: 2026, Unfold; **`velocitty`**,
  <https://github.com/xapp-project/velocitty>: 2026, Velocitty; **`superlight`**, <https://github.com/xapp-project/superlight>:
  2026, Superlight; **`xepub`**, <https://github.com/xapp-project/xepub>: 2026, Xepub.
- **`mint-artwork`**, <http://packages.linuxmint.com/pool/main/m/mint-artwork/>: 2012-2018, Linux Mint.
- **`xfce4-whiskermenu-plugin`**, <https://gitlab.xfce.org/panel-plugins/xfce4-whiskermenu-plugin>: 2013, Graeme Gott.
- **`xfce4-docklike-plugin`**, <https://gitlab.xfce.org/panel-plugins/xfce4-docklike-plugin>: 2019-2023, Nicolas Szabo;
  2020-2023, David Keogh; 2003-2023, The Xfce development team.
- **`xfce4-panel`**, <https://gitlab.xfce.org/xfce/xfce4-panel>, whose copyright file has no `Files: *`; the
  holders of `plugins/systray/systray.c` are 2005-2007, Jasper Huijsmans; 2007-2010, Nick Schermer; those of
  `sn-*.c` beside it 2012-2013, Andrzej Radecki; 2017, Viktor Odintsev.
- **`gvfs-backends`**, <https://gitlab.gnome.org/GNOME/gvfs>: 2002-2003, CodeFactory AB; 2001-2004 and 2006-2007, Red
  Hat, Inc; 2007, David Zeuthen.
