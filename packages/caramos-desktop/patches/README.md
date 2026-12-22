# CaramOS's changes to other packages' files

One patch per file: `<name>/<major.minor of the package>/<file name>.patch`, a diff from the package's own file to
CaramOS's. `<file name>.1x-<id>.patch` is a diff from the same file to an older form that CaramOS 1.x left on machines.
`tests/data/mint-22.3/index.tsv` lists the files and `tests/data/forms-1.x/index.tsv` the older forms.

## Licences

The context lines and the removed lines come from Linux Mint's packages and keep their licence. The added lines are
CaramOS's: 2026 Vietnam Linux Family, GPL-3+. The unchanged files in `tests/data/mint-22.3/<package>/` are Mint's alone.
`debian/copyright` still has one entry for the whole source; it gets what is written here together with the first
package that uses these patches (Task 3 of [the plan](../../../docs/caramos-1.7-packages/plan-phase-2d.md)).

| Mint package | Patches | Licence of Mint's lines |
| --- | --- | --- |
| `cinnamon-common` (source `cinnamon`) | `running-dot`, `wallpaper-collection`, `lunar`, `hidden-password`, `tray-order`, `taskbar-room` | GPL-2+ |
| `nemo-data` (source `nemo`) | `nemo-menu-spaces` | GPL-2+ |
| `mintreport` | `mintreport-look` | GPL-3+ |
| `mint-artwork` | none, only `linuxmint.xml` in the test data | GPL-3+ |

GPL-2+ is version 2 of the GNU General Public License or, at your option, any later version
([text of version 2](https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt)); GPL-3+ is version 3 or any later version
([LICENSE](../../../LICENSE)). All of it comes without any warranty.

Copyright holders, as each package's `/usr/share/doc/<package>/copyright` names them for these files (`Files: *`):

- **`cinnamon-common`**, <https://github.com/linuxmint/cinnamon>: 1989-1991, Free Software Foundation, Inc; 2011,
  Giovanni Campagna; 2008, Intel Corp; 2013-2014, Jonas Kümmerlin; 2009, Marcelo Jorge Vieira (metal); 2008-2011, Red
  Hat, Inc; 1999-2001, Eazel, Inc; 2001, George Lebl; 2000, Helix Code, Inc; 2006-2008, OpenedHand Ltd; 2007-2011, Red
  Hat, Inc; 2002, Sun Microsystems Inc; 1997-2000, The Free Software Foundation.
- **`nemo-data`**, <https://github.com/linuxmint/nemo>: 2009, Alexander Larsson; 2007-2011, Amos Brocco; 2002, Anders
  Carlsson; 2002, Bent Spoon Software; 2003-2005, Christian Persch; 2002, Christophe Fergeau; 2008-2010, Cosimo Cecchi;
  2002, Darin Adler; 1999-2001, Eazel, Inc; 1999-2000 and 2008, Free Software Foundation, Inc; 2004, James Willcox;
  2001, Maciej Stachowiak; 2003-2004, Marco Pesenti Gritti; 2007, Martin Wehner; 2005, Mr Jamie McCracken; 2007, Novell,
  Inc; 2006, Paolo Borelli; 1999-2000 and 2004, Red Hat, Inc; 2002, Sun Microsystems, Inc; 2005, Vincent Untz.
- **`mintreport`**, <https://github.com/linuxmint/mintreport>: 2017, Linux Mint.
- **`mint-artwork`**, <http://packages.linuxmint.com/pool/main/m/mint-artwork/>: 2012-2018, Linux Mint.
