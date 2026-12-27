# caramos-desktop

The CaramOS desktop as Debian packages, from CaramOS 1.7.0 on. Up to 1.6.x its files and settings came from the ISO
overlay (`config/includes.chroot/`), the build hooks (`config/hooks/live/`) and caramos-ota's migrations; these packages
have taken them over, so a machine becomes CaramOS by installing one package and stays CaramOS through ordinary
upgrades. The ISO is built by installing them (`scripts/packages.sh`); `config/` keeps only what the live session and
the installer need. After a change here, `make quick` at the top of the repository builds them again, installs them
into the work tree of the ISO and packs a new ISO.

The design, the plan and the tests are in [docs/caramos-1.7-packages/](../../docs/caramos-1.7-packages/).

The content of phase 2 is complete; "How content gets into a package" below says how to add more. Two tables have a row
for everything of 1.x that the packages take over: `tests/data/coverage-2c.tsv` for the paths of both editions (phase
2c), and `tests/data/coverage-2d.tsv` for the paths and the per-user defaults of Cinnamon and Xfce (phase 2d).
`tests/test_coverage_2c.py` and `tests/test_coverage_2d.py` check each row against the built packages, and each file of
the packages against the rows, so a new file needs a row. `tests/coverage_tables.py` is what both use.

## Packages

CaramOS's desktop is seven packages from two sources. This one, `caramos-desktop` (native, `Architecture: all`), builds
six of them, all with the same version:

| Package | What it is |
| --- | --- |
| `caramos-desktop-cinnamon` | Metapackage that turns Linux Mint Cinnamon into CaramOS Cinnamon. |
| `caramos-desktop-xfce` | Metapackage that turns Linux Mint Xfce into CaramOS Xfce. |
| `caramos-settings-common` | What both editions share: the defaults of a new account, the input method, memory and services, Firefox's policies, the menu, the steps that run once per account. |
| `caramos-settings-cinnamon` | Cinnamon defaults: CaramOS's changes to Cinnamon and Nemo as patch files, the Start menu, Weather and Blur Overview, the session's login entries and shortcuts. |
| `caramos-settings-xfce` | Xfce defaults: panel, Whisker menu, the dock and the tray inside the panel, shortcuts, Nemo as the file manager. |
| `caramos-branding` | The system's name, the boot menu, the login screen, logos and wallpapers. It also chooses the boot screen: `caramos-khe`, whose files are in `packages/caramos-ota`, or this package's still one when that is missing. |

The seventh, [`caramos-artwork`](../caramos-artwork/README.md), has the icons, the fonts, the pointer and the theme, more
than 46,000 small files. It has a source and a version number of its own, so a release of CaramOS writes them again only
when they change; `caramos-branding` depends on it.

The areas both editions share, each with its fragments in `debian/<binary>.d/`:

| Package | Area | What it has |
| --- | --- | --- |
| `caramos-branding` | `10-identity` | `os-release`, `lsb-release`, `issue`, `issue.net` and Mint's `info` as links into `/etc/caramos/identity/`, which caramos-ota writes |
| | `20-boot` | `60_caramos.cfg` for the boot menu, on `resolute` also `70_caramos-kernel.cfg` (an unfinished kernel without an initrd is never the first entry), the boot screen, Mint's own files put back, and Mint's `50_linuxmint.cfg` hidden, because only one file may set the name |
| | `25-windows` (only 2.x, `series/resolute/`) | the menu entry of a Windows with BitLocker ([Windows with BitLocker](#windows-with-bitlocker)) |
| | `30-greeter` | the style of the login screen |
| | `40-pictures` | logos, wallpapers, and `20-caramos.overwrite`, which keeps CaramOS's logo in every icon theme |
| | `50-artwork` | the dependency on `caramos-artwork` |
| `caramos-settings-common` | `10-seed`, `20-user-steps` | the ledger of migrations on a new machine, what runs once per account, and `caramos-restore-mint-look`, which gives an account of a converted computer Linux Mint's look back |
| | `30-defaults` | `gschema/20-common.override`, the dconf profile, `/etc/skel` |
| | `35-input-method` | Fcitx 5 and Lotus: the package source with its key, the login entry, the unit |
| | `40-system` | zram, `earlyoom`, and the units that CaramOS switches off once: three, on Xfce four |
| | `45-firefox` | CaramOS's entries in Firefox's policies, next to those of others |
| | `50-menu` | entries hidden from the menu, the default apps, the actions of Files, the question before "Uninstall" |
| | `60-mintreport` | the patch of Mint's System Reports |
| | `70-mintupgrade` | Mint's upgrade tool to Mint 27 stays shut: a pin for apt, and a message in place of the command |
| `caramos-desktop-cinnamon`, `caramos-desktop-xfce` | `10-apps`, `10-input-method` | the apps of each edition, as `Recommends`, and the input method |

## Xfce's defaults and what an administrator changed

`caramos-settings-xfce` ships Xfce's defaults in `/usr/share/caramos/xfce`. The folder `/etc/xdg/caramos-xfce`, where
CaramOS 1.x wrote them, stays in front of it while it exists. A changed xfconf file wins value by value (a value that the
file does not name comes from the package, also one that a person removed from the file), and so does a login entry in
`autostart/`, key by key: an own entry that should switch a hidden one on needs `Hidden=false`. `whiskermenu-1.rc` is read
whole by Whisker, and the first file in the folder order wins.

The panel is `payload/caramos-settings-xfce/usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml`.
The settings of CaramOS's own plugins in it, such as the clock's `clock-format` under `plugin-5` (the Control Center),
are in [packages/xfce4-caramos-plugin/README.md](../xfce4-caramos-plugin/README.md). These files still have the bytes
of 1.x, and `tests/test_xfce_defaults.py` holds their checksums: a default changed on purpose gets its new checksum
there. A default reaches new accounts, the live session's among them; an account that exists keeps its own copy unless
a per-user step changes it (the table below).

## Windows with BitLocker

BitLocker keeps its key in the TPM, bound to what the TPM measured at the start. A Windows that was locked while the
firmware started it (bound to PCR 7 and 11) asks for its 48 digits as soon as GRUB stands before it. CaramOS 2.x lets the
firmware start such a Windows:

1. `/usr/libexec/caramos/windows-with-bitlocker` finds it at each `update-grub`: UEFI, a drive with BitLocker whose header
   says PCR 7, and an entry for its loader in the firmware's list. In every other case the menu has GRUB's own entry.
2. `/etc/grub.d/30_caramos-windows` writes the entry "Windows". It starts CaramOS's kernel with
   `/boot/grub/caramos-windows` as the first program, before a disk is opened or a password asked.
3. That program sets `BootNext`, which counts for one start, and restarts. When something is missing it says what, in
   Vietnamese and English, and CaramOS starts.

A Windows that was locked while it was started from our menu is bound to PCR 0, 2, 4 and 11: there GRUB's entry asks for
nothing and the firmware's would. After its key was entered Windows binds itself to the way it was just started, without
Secure Boot also to 0, 2, 4 and 11; so where our menu already has the firmware start it, that entry stays. A firmware that
does not follow `BootNext` gets GRUB's entry back. Windows can change the binding while CaramOS is off, so
`caramos-windows-menu.timer` looks once after each start and writes the menu again only when it no longer fits.
`tests/test_windows_bitlocker.py` tests the three programs with files made there; the start itself needs a real Windows.

## One source, two series

This source is built for Ubuntu 24.04 `noble` (CaramOS 1.x, Linux Mint 22.3) and for 26.04 `resolute` (CaramOS 2.x, Mint
27). The newest entry of `debian/changelog` names the series. A file is for both, unless it lies in
`series/<codename>/`: that folder has the shape of this one, and its files are added to the build of its series or take
the place of the file at the same path. The rules, and what `tests/test_series.py` checks, are in
[series/README.md](series/README.md). Every path in the next section can be written below `series/resolute/` as well.

`make test` tests the packages of the series of the machine it runs on, because their dependencies and Linux Mint's files
are that series'. `make test-debs SERIES=resolute` builds the others. A file of Linux Mint 27 that the tests need is in
`tests/data/mint-27/`, one of 22.3 in the folders next to it.

## How content gets into a package

An area is one task's share of a package: input method, boot screen, Cinnamon session. Its files are
`debian/<binary>.d/<NN>-<area>.<kind>`, two digits, then `[a-z0-9-]+`, and `tools/maintscripts.py` reads them in the
byte order of their names, so two people never edit the same file. A line that is blank or starts with `#` is ignored, in
every kind but the script fragments. `debian/rules` runs the tool twice; a wrong line stops the build with
`<file>:<line>: <reason>` and what to write instead. `<owner>` is the package that ships the file (`dpkg -S`).

| To do this | Write this | What happens |
| --- | --- | --- |
| Ship a file | `payload/<binary>/<target path>` | Installed as it is, with its mode. |
| Take over an old file in `/etc` | Nothing more: ship the file at its old path | Every regular file a package ships under `/etc` is adopted: a content CaramOS once wrote (`data/known-checksums.tsv`) is replaced, any other stays, with a log line. A later version may change the file, also where a power cut kept dpkg from recording it (`newconffile`): the preinst reads in the installed version's postinst what that version shipped, so an untouched file gives way, and one that a person edited stays so. Four gaps are left, all for a cut at the same instant. A file that a person deleted afterwards comes back once, with the next version: dpkg's record is the same for a file that was never laid down, and that one has to come. In an *upgrade* that changed the file, dpkg keeps the checksum of the version before instead; the version after that then takes the file for edited and lays its own beside it (`.dpkg-dist`). And after a removal without a purge the installed postinst is gone, so an install of another version keeps the old content. A file without a record that moves from one of these packages to another keeps the old content too, because the preinst asks only the postinst of its own package. |
| Patch another package's file | `<area>.patches`: `<name> <target path> <owner> [local:.distrib]`, and `patches/<name>/<series>/<file name>.patch`, `<series>` the major.minor of the owner's version (`6.6`) | The original moves to `<target path>.real` (or keeps the `.distrib` of an old local diversion), and the patched file is built again at every update of the owner. Lines with the same `<name>` are applied together or not at all and have one owner, without alternatives; list first the file that the others call. `Depends: patch` and the triggers are added by the tool. |
| Undo older forms of a patch on 1.x machines | Next to the patch: `<file name>.1x-<id>.patch`, a diff from the owner's file to the form found; or `<file name>.1x-blocks`, one line `<sha256>  <where it is found>` for each form whose changes are all lines from a `CARAMOS_<WORD>_START` to a `CARAMOS_<WORD>_END`, the checksum being that of those lines | The file goes back to the owner's bytes, checked against dpkg's record, before it is patched. |
| Make another package's file disappear | `<area>.hide`: `<target path> <owner> [while:<path>] [local:.distrib]` | Moved to `<target path>.distrib`, with nothing in its place, also after the owner's updates. A person's own change of it stays, and does not count until the package is removed. With `while:<path>`, a file of the program that does the work instead, only as long as that file is there: when a person removes that program the hidden one is back, also without a new version of ours (the tool adds the trigger). |
| Put an own file in the place of another package's | `<area>.replace`: `<target path> <owner> <path of the own file> [local:.distrib]`; ship the own file at a path of its own, which stays the same in every later version, and add a row for it to `data/own-files.tsv` (the build prints the row when it is missing) | The original moves to `<target path>.distrib` and gets its owner's content back; the target becomes a relative link to the own file. If the own file does not exist, nothing changes. |
| Put another package's original back | `<area>.originals`: `<target path> <owner>`, and reference copies at `/usr/share/caramos/originals/<Mint release>/<target path>` | Done by the postinst, when the drop-ins that replace the edit are in place. The one kind that can name the target of a `.hide` line as well: the original then goes back at the hidden name (`20-boot` of `caramos-branding`). |
| Take back one line CaramOS wrote into a file that a person or the installer may have edited | `<area>.line-back`: `<target path>TAB<the line now>TAB<the line to write>` | Only on the first install, and only when the file has exactly one such line. |
| Fix a value in existing accounts | `payload/caramos-settings-common/usr/share/caramos/user-steps/<NNNN>-<scope>-<name>.py`, `<scope>` one of `all`, `cinnamon`, `xfce`; the number unique in the whole source | Run once per account. Every step ships in `caramos-settings-common`, so that a machine with both desktops runs both. One of its first 20 lines is `# migration: <id>`, the migration of `caramos-ota` that has made the same change in **every** account of a 1.x computer, or `# migration: none` when there is none, when it changed only some accounts, or when its manifest has `desktops` (the other desktop records it as done without running it). The handover to the packages reads it: in the accounts of such a computer the steps run from the first one whose migration did not run there, or that says `none`. A step that lets a value follow a new default leaves an account with the file `~/.config/caramos/mint-look` alone: that account has Linux Mint's look back (`caramos-restore-mint-look`), Mint's defaults are written there as its own values, and some of them equal an old CaramOS default, so `follow_dconf` and the like would bring CaramOS's look back piece by piece. |
| Own script code | `<area>.preinst`, `.postinst`, `.prerm`, `.postrm`: plain sh, `$1` and `$2` as dpkg gives them, no `#!` line | Each fragment runs in a subshell of its own, so its variables and an `exit 0` stay inside; a failed command fails the script. It does nothing for an argument it does not know: a package with a patch or a trigger also gets `triggered`. |
| A dependency | `<area>.depends`, `<area>.recommends`: one relation per line | Joined into `${caramos:Depends}` and `${caramos:Recommends}`, which every stanza of `debian/control` holds. A new `Depends` of `caramos-desktop-<edition>` arrives as automatically installed on the computers that are there already, and goes with the next autoremove after somebody removes a Mint app: the same release of caramos-ota has to mark it as manual. |
| A trigger, a lintian override | `<area>.triggers`, `<area>.lintian-overrides` | Added to what debhelper wrote. |
| A default of a setting with a schema (`gsettings`) | `gschema/<NN>-<name>.override`: `[schema]` or `[schema:DESKTOP]`, then `key=value`; and a row for each key and each desktop where it changes something in `tests/data/effective-defaults/<NN>-<name>.tsv` | `tools/join_schemas.py` joins the fragments into `zz_caramos.gschema.override` of `caramos-settings-common`, which wins over Mint's. What names a file that only `caramos-settings-cinnamon` ships, such as the bar with its Start menu, goes into `gschema-cinnamon/` instead, and that package ships it: Cinnamon can be installed beside CaramOS Xfce without the package. A key that two fragments of a folder set stops the build, and `tests/test_names_exist.py` is red when a theme, picture, font, logo or program that a fragment names does not exist. When a Linux Mint account is converted, each key counts as shipped on every desktop, also one in a `[schema:DESKTOP]` group: the person's own value is saved and reset there too. |
| Vendored files | `debian/copyright.d/<NN>-<area>`: DEP-5 stanzas | Added to the `copyright` file of every binary package. |
| Say which old files may be deleted | `data/leftovers/<NN>-<area>.txt`: `<target path>`, two spaces, `#` and the reason | [data/leftovers/README](data/leftovers/README). |

Four examples, all in the source today:

- **A file in `/etc`.** `payload/caramos-settings-common/etc/dconf/profile/user` is all there is to write. On a computer
  of 1.x the file is there already: with a content that `data/known-checksums.tsv` has for this path it is replaced
  (`adopt: took over /etc/dconf/profile/user`), else it stays (`adopt: kept user file ...`). When CaramOS once wrote a
  content that has no row, `tools/build/adoption/adoption_tables.py --write` adds it; nobody writes rows by hand.
- **A patch.** The order of the icons in Cinnamon's tray: the line
  `tray-order /usr/share/cinnamon/applets/systray@cinnamon.org/applet.js cinnamon-common` in
  `debian/caramos-settings-cinnamon.d/20-code.patches`, and `patches/tray-order/6.6/applet.js.patch`, a unified diff from
  the file of Cinnamon 6.6 to ours. Next to it `applet.js.1x-a0b92d13.patch` leads back from what 1.x left there. For
  Cinnamon 6.8 add `patches/tray-order/6.8/applet.js.patch` and its row in `series/resolute/replaces.tsv`, only when the
  one of 6.6 no longer fits, as `running-dot` has it.
- **A `replace` line.** The Start menu's "Uninstall" asks first:
  `/usr/bin/mint-remove-application mint-common /usr/libexec/caramos/mint-remove-application local:.distrib` in
  `debian/caramos-settings-common.d/50-menu.replace`, the program at
  `payload/caramos-settings-common/usr/libexec/caramos/mint-remove-application`, and its row in `data/own-files.tsv`.
  `local:.distrib`, because a migration of 1.x had diverted the path. Linux Mint's program stays at
  `/usr/bin/mint-remove-application.distrib`, where ours calls it.
- **A step.** `payload/caramos-settings-common/usr/share/caramos/user-steps/0001-cinnamon-wallpaper-collection.py`: the
  line `# migration: none`, and `def run(session)`, which changes one value, and only while it is still Linux Mint's.
  The next step is `0007-...`, and it needs its line in `tools/qa/golden-allow-4b.txt`. `session` is described in S9 of `plan-phase-2b.md`; for a value that CaramOS itself had
  set, `session.follow_dconf(path)` is the whole step.

**The input method's old programs are listed twice.** When `data/known-checksums.tsv` gets a new row for
`/usr/local/bin/caramos-fcitx5-lotus-enable` or `/usr/local/sbin/caramos-fcitx5-lotus-system-enable` (an older ISO was
read), its checksum also goes into `login_known` or `boot_known` in
`debian/caramos-settings-common.d/35-input-method.preinst`. Without it a program that CaramOS wrote counts as one that a
person changed. `tests/test_input_method.py` is red until both have it.

A file that has to be made at build time comes from a build step: an executable `debian/build.d/<NN>-<name>` that
`debian/rules` runs in the package folder, before `dh_install`, in the order of the names. It writes into
`debian/<binary>/`; a step that is not executable, or that fails, fails the build (`debian/build.d/README`).

`debian/rules` has no systemd snippets (an empty `override_dh_installsystemd`): a unit in `payload/` is shipped and nothing
else happens, so the area that ships a unit with an `[Install]` section enables it in its own postinst (and purges it in its
postrm). A test fails when a built package ships such a unit that its postinst does not give to
`deb-systemd-helper`.

`<owner>` may name alternatives where it depends on the edition, `mint-info-cinnamon|mint-info-xfce`, but not in
`.patches`. The owner need not be installed: the line takes effect when it comes. `local:.distrib` marks a path that a
migration of caramos-ota diverted: the diversion changes hands, and no file moves. A package never ships a file at a path
that one of its lines names.

Two rules for a later version of a `.replace` line, and two for every diverted path:

- **Ship the own file for as long as its row stands in `data/own-files.tsv`,** also when the line has gone: write the
  first version without the line in the row's last column. dpkg deletes the files that the new version no longer has when
  it unpacks it, and the scripts take the link away only when it is configured. In between, and for as long as that
  fails, the link would lead nowhere; and a computer that was off for weeks skips versions. The row and the file go
  together, when no computer has a version with the line any more. The build stops when a row or its file is missing.
- **A line that moves to another of our packages needs a new version of the receiving one** after the giving one has let
  go. Until then the receiving one logs `divert: <path> is already diverted by <the old package>, left alone`.
- What a person puts at a hidden path or in the place of our link, or had at `<target path>.distrib`, goes to
  `.dpkg-old` next to it, with the log line `divert: replaced <path>, which was not ours`. When something has that
  name already, both stay: the new one gets the first free `<path>.<n>.dpkg-old`, and the line
  `divert: kept <path> as <name>` says which. dpkg's own kept conffile comes back the same way after the removal.
- No line names a path under `/etc/dconf/db/`: dconf compiles every file of such a folder, whatever its name, so a
  file kept as `.dpkg-old`, `.distrib` or `.real` there would still apply. The tool refuses it.

A fragment may call these functions of `lib/`; the tool writes the calls of all others from the lines above. The tool
copies each file of `lib/` whose functions a script uses into it, because a preinst runs before its package is unpacked.

| Function | Meaning |
| --- | --- |
| `caramos_log MESSAGE` | On the terminal, and in the journal under `caramos-packages`. |
| `caramos_put_back PATH OWNER SUFFIX SHA256...`, `caramos_line_back PATH OLD NEW` | What `.originals` and `.line-back` do. |
| `caramos_recorded_md5 OWNER PATH` | The md5 dpkg records for the file; nothing when there is none. |
| `caramos_adopt_shipped PATH` | In a postinst at `configure`: the sha256 of the file that this package ships there, under `/etc`; nothing when it ships none. Tells the package's file from a person's also after a power cut that kept dpkg from recording it. |
| `caramos_real PATH` | Where the path is on disk, `$DPKG_ROOT` included, a link followed inside the root. |
| `caramos_copy FROM TO`, `caramos_settle TEMPORARY FINAL` | A copy, or a file the fragment wrote, that survives a power cut whole. Paths on disk. |
| `caramos_md5 FILE`, `caramos_sha256 FILE` | The checksum of a file on disk. |
| `caramos_boot_writable EVENT` | Status 1 and a log line with the way out when `/boot` is read-only: a preinst or prerm (`EVENT`: its `$1`) of a package with files there ends then, before dpkg leaves the package broken. |
| `caramos_boot_menu`, `caramos_boot_initrd` | `update-grub` and `update-initramfs -u`, in a way that leaves the old menu or initrd when it fails: status 1 and a log line, for which a script must not fail. Slow: only when the menu or the boot screen changes. |
| `caramos_login_text PATH FILE` | Whether FILE, on disk, holds a person's own text for `/etc/issue` or `/etc/issue.net` (`lib/identity.sh`). |
| `caramos_people` | A line `name:uid:home` for every account of a person whose home is there, for work that runs as the account (`lib/accounts.sh`). |
| `caramos_divert_old FILE` | A free name next to FILE, on disk, for a file set aside: `<file>.dpkg-old`, or the first free `<file>.<n>.dpkg-old`. |

"On disk" means written with `$DPKG_ROOT`; every other path argument is a target path, without it. `$caramos_event` is
dpkg's first argument, for a function: there `$1` is its own.

To walk over a list of target paths, write them without the first `/` and add it in the call:
`for t in etc/issue usr/lib/os-release; do f=$(caramos_real "/$t"); ...`. `tests/dpkg_root_lint.py` reports a system
path that stands in a variable or a list, because there it cannot tell a target path from one of the host.

An installed script says where each part comes from: `# debian/<binary>.d/10-identity.replace:1, 2` stands above the
calls made from those lines, `# lib/<name>.sh` above the functions of a library.

### What a package needs from caramos-ota or caramos-artwork

The floor on caramos-ota is the release of the package itself, `caramos-ota (>= ${source:Upstream-Version}~)` in
`debian/control`, so nobody has to raise it. The PPA gets `caramos-desktop` before caramos-ota, hours apart, and a person
with `apt` would get it first; with the floor the six packages wait for their caramos-ota. A package that uses something
new of `caramos-artwork` raises that floor by hand, to the version that brings it.

**The same floor goes into `caramos-settings-common`**, which all the others need at their own version. With the floor
in `caramos-branding` alone, `apt-get dist-upgrade` takes the new `caramos-settings-common` and removes
`caramos-branding` and the metapackage. `tests/test_half_release.py` (`FloorTests`, in `make test`) is red when
`caramos-settings-common` lacks a floor that another package has.

The test knows the two floors of the table. A floor on another package of the PPA (`fcitx5`, `caramos-business`) in one
package alone has the same effect: `apt-get dist-upgrade` removes the metapackage until that version is there. So it goes
into `caramos-settings-common` as well, or it stays out.

| Floor on | Where it is written |
|---|---|
| caramos-ota | `debian/control`, in every stanza that has it |
| `caramos-artwork` | `debian/caramos-branding.d/50-artwork.depends` and `debian/caramos-settings-common.d/50-artwork.depends` |

### What the scripts do, in this order

| Script | `$1` | Runs |
| --- | --- | --- |
| preinst | `install` | the edition guard (`EDITIONS` in the tool) |
| | `install`, `upgrade` | adoption of each shipped `/etc` file |
| | any | the fragments, then debhelper's part |
| postinst | `configure` | the end of the adoption |
| | `configure`, `abort-remove` | giving back the patched files of each name whose lines or patches this version changed or dropped; undoing diversions that no line names any more; then `.hide` and `.replace` |
| | `triggered` | the `.hide` lines with `while:` |
| | `configure` | `.originals`, `.line-back`, the dconf flag |
| | `configure`, `triggered`, `abort-remove`, `abort-deconfigure`, `abort-upgrade` | `.patches` |
| | any | the fragments, then debhelper's part |
| prerm | any | debhelper's part, then the fragments |
| | `remove` | giving the files of each `.patches` name back together, or keeping them together when one has to stay patched; undoing every diversion, the last line first |
| postrm | any | debhelper's part |
| | `remove`, `purge`, `disappear` | the dconf flag |
| | `disappear` | what the last row does: another package has taken all files of this one, and dpkg ran no prerm |
| | any | the fragments |
| | `remove`, `purge`, `disappear`, `abort-install`, `abort-upgrade` | putting an adopted file back that was not replaced |
| | `remove`, `purge`, `abort-install` | deleting the `.caramos-new` that a kill can leave next to a target of `.originals` or `.line-back`; the diversions once more: dpkg runs no prerm for a package that was never configured |

The dconf flag, for a package with files under `/etc/dconf/db/`, asks caramos-ota's service to run `dconf update` at the
next start. No script runs it: a running Cinnamon crashes under it. The compiled database `/etc/dconf/db/local` belongs to
no package. The package that is purged last deletes it, and the flag with it when nothing is left to compile:
`30-defaults.postrm` of `caramos-settings-common`, or `40-session.postrm` of `caramos-settings-cinnamon`.

## Commands

```sh
make -C packages/caramos-desktop lp-build   # HEAD built like Launchpad (no network) + lintian, .deb files in dist/
make -C packages/caramos-desktop build      # .deb files from this folder (dpkg-buildpackage -us -uc -b)
make -C packages/caramos-desktop test-debs  # .deb files into dist/, caramos-ota's into dist/ota/
make -C packages/caramos-desktop test       # the same, then the tests in tests/
make -C packages/caramos-desktop source     # source package for the PPA (dpkg-buildpackage -S -us -uc -d)
make -C packages/caramos-desktop upload-test N=4  # HEAD as <v>~test4-0caramos1 to the test PPA
make -C packages/caramos-desktop upload     # HEAD to the main PPA; asks to type the version
make -C packages/caramos-desktop clean
```

`lp-build` needs docker and builds the committed HEAD, not uncommitted changes. The PR check `launchpad`
(`.github/workflows/pr-checks.yml`) runs the same build on every pull request.

`source` refuses to run while `dist/` exists (`make clean` first): the source package is built from this folder, and
the .deb files in `dist/` must not end up in it. `lp-build` and `upload-test` build from a `git archive` copy of HEAD,
which has no `dist/`.

`upload-test` and `upload` are those of every package: `tools/release/upload.py` checks, builds, signs and sends HEAD
(`tools/release/README.md`). N must be higher than every test N used on either PPA: the main PPA still has 1.7.0~test3,
which would hide a lower one on a VM that reads both.

`test` installs and purges the six packages in a fake root with `fakeroot dpkg --root`, without root
(`tests/harness.py`), checks under strace that no dpkg call writes outside it and that the purge leaves no file,
symlink or directory behind, and lints the maintainer scripts: every path in them goes through `$DPKG_ROOT`
(`tests/dpkg_root_lint.py`). It needs `build-essential`, `dpkg-dev`, `debhelper`, `fakeroot` and `strace`. Without
strace the traced tests are skipped, except in CI (`CI` set), where they fail. The PR check `desktop-scripts` runs it
on every pull request.

`caramos-settings-common`'s postinst seeds the migration ledger with caramos-ota's `caramos-package-helper`
(design 4.1.2), so the packages depend on caramos-ota, of their own release or newer, and `test` unpacks a caramos-ota `.deb` into
the fake root first (`dpkg-deb -x`: caramos-ota's own maintainer scripts never run there). `test` builds that `.deb`
in the same stamped copy, without its tests, into `dist/ota/`, so it needs caramos-ota's build dependencies too
(`gettext`, `python3`). To use another one, set `CARAMOS_OTA_DEB` to its absolute path, outside `dist/`. The tests
that need it skip when it is unset, except in CI, where they fail.

`tests/fakepkg.py` makes small packages for a test: `make_deb` with scripts as given, `composed_deb` with scripts that
the real tool composed from the real `lib/`, and `failpoints`, a copy of a package that can fail
(`FakeRoot.dpkg(..., fail_at="preinst")`, `"unpack"`, `"postinst"`) or be killed as in a power cut (`fail_at="kill"`,
`kill_at=n`: before the n-th command that changes a file). A call in which no script has the failure point it asks for is
an error, so a forgotten `failpoints` never gives a green test. No released script has a failure point.

`lib/patches.sh` applies a name's patches at `configure` and whenever the owner's files change (a trigger on the
diverted names): the owner's series first, then older ones, newest first; a file that 1.x edited goes back to the owner's
bytes through the name's patches or `.1x-` diffs taken back, or without its marked lines when their checksum is in
`.1x-blocks`, else the name waits (`patch: waiting for <name>, ...`). The files of a name are written in the order of the
lines and given back in the reverse order. Only `patch`'s exit status 0 with some content counts; 1 means "does not fit",
and the owner's files are used (`patch: skipped <name>, using upstream`), as they are when the owner ships one of them as
a link or no longer at all. dpkg always goes on, whatever
happens to a name:

- **Something fails** (a full disk, no `patch`): the owner's files are tried once (`patch: <name> failed, using
  upstream`). When that fails too, or one of them is not as its owner shipped it, the files stay as they are
  (`patch: <name> failed, its files stay as they are`) until the next update of the owner or of ours.
- **A file is not ours to change**: somebody else diverts it, a person froze it (`chattr +i`), or it is a folder. All
  files of a name are asked for before the first is diverted, so nothing changes, and the `divert:` line above says
  which file it is. If the others were patched before, they go back to their owner and follow its updates. Only next to
  a patched file that is frozen they stay patched, all of the same old version, also when our package is removed
  (`patch: <name> stays patched, <path> cannot be changed`). When the person has taken the lock away, or the other
  diversion is gone, nothing happens by itself: the name is tried again when one of our triggers fires, at the next
  update of an owner whose files are still diverted, or at our own next version. A file that was locked while the
  owners' files were in use does not hold the others.
- **A diverted file is damaged**, by a power cut, or somebody deleted it before our package was removed (`patch: waiting
  for <name>, <file> is damaged`): all files of the name keep their content, also when our package is removed, because
  one that goes back alone could leave the others calling what it no longer has. The owner's next update brings clean
  files. With a folder in the place of the diverted file the line is `patch: <name> stays patched, <file> is a folder`.
- **A new version of ours drops or changes the name** (other lines, or other patches: the record in
  `/var/lib/caramos/patches/<package>` has the md5 of a name's patches): its files go back to their owner first, all of
  them, then the new version starts. When one of them is damaged or frozen, the whole name waits as above. It then goes
  back at the owner's next update; but when the new version has no `.patches` line for any file of that owner, dpkg does
  not tell us of the update, and the old patched files stay next to the owner's newer ones until our own next version.

A patched file is ours: what a person changes in it does not last. It is gone, without a log line, when the owner's or
our next update builds the file again, or when our package is removed. An edit made before our package came is kept, and
the name waits.

`tests/test_divert.py` and `tests/test_patches.py` kill dpkg before every command of `lib/divert.sh`,
`lib/patches.sh` and `lib/patched.sh` that changes a file, and let each of them fail, over installs, updates and
removals. `make test` runs a third of these sweeps. `CARAMOS_SWEEPS=all` runs them all, which takes more than half an hour
of processor time; the workflow `diversion-sweeps.yml` does that when the libraries or their tests change, and fails
when one is skipped. `tests/test_identity.py` does the same with the built `caramos-branding` and `caramos-ota`: after
every kill the files with the system's name are read. Three of its sweeps are in `make test`; the others need the
packages first (`make test-debs`).

`tests/test_machinery.py` walks the whole way once. The real packages of each edition are installed and purged, and
installed, upgraded to the next test build (the same packages with a new version number) and purged. A computer of 1.x,
Cinnamon and Xfce, goes through an installation, an update of every owner, an upgrade, a removal and a purge; at the end
every file is its owner's newest. This walk has a small package of its own in the place of ours: its scripts are
composed by the real `tools/maintscripts.py` from the real `lib/`, its patches only add a comment line. The owners are
fake packages with the real files of Mint 22.3, and Docklike's, which Mint does not have, from the 1.5.4 image. What 1.x
left there comes from the 1.5.4 images too (`tools/build/adoption/iso-seeds.tar.xz`), but for two things that the test
makes up: the 1.x copies of the three Xfce plugin files, and the old lunar `calendar.js`, of which the repository has
only the checksum.

A dpkg call of these tests ends after 300 seconds, and so does the test. On a disk that other jobs keep busy an honest
call can take that long, because every file is synced: set `TMPDIR` to a folder in memory, or raise the limit with
`CARAMOS_CALL_LIMIT=<seconds>`. A script that leaves a process running fails its call too.

`tests/test_apt_repair.py` runs caramos-ota's daily check against the real `apt-get` and dpkg on a computer whose power
went off in the middle of an install, without root and without network (`tests/apt_root.py`: apt's requests to any host
but 127.0.0.1 are refused). Which part runs where:

| | Cases |
|---|---|
| `make test`, the PR check `desktop-scripts`, on every pull request | nine states: the set cut in `caramos-settings-common` (the PPA then has the next release) and between two packages (the same release); the meta cut, with a repair that fails; `pkexec` new and its library old; caramos-ota on hold, with the set whole and cut; `caramos-business` cut in its first install; a metered connection; no network. And caramos-ota's frozen `Depends` |
| the workflow `apt-repair.yml`, when caramos-ota's update code, the libraries or these tests change, and by hand (`workflow_dispatch`) before each release | all of them, about 45 states, with `CARAMOS_SWEEPS=all`; it fails when one is skipped |

`tests/test_half_release.py` uses the same system for the hours in which only a part of a release is on the PPA: after
each upload of the chain it updates a 1.x computer, one of each edition built from packages and one from the new ISO,
by the daily check, `apt-get upgrade` and `apt-get dist-upgrade`, and compares every installed package. It runs in
`apt-repair.yml` only; `make test` runs just its check of the floors.

`tests/test_handover_apt.py` hands a computer of CaramOS 1.5.4 or 1.6.0 over from the migrations to these packages, with
the same `apt-get` and dpkg: `tests/handover_root.py` makes the computer out of what the ISO installed. The power goes
at every place of the install and of the step, and one start without a network has to end it; other cases edit files,
hold, remove and divert packages, fill the drive or make `/boot` read-only. `make test` runs one plain handover, the
workflow `handover.yml` all cases, when something changes that they test, and by hand before each release. To run them
here (about half an hour of processor time), use the command below with `test_handover_apt`. `CARAMOS_CUTS=every` cuts
at every command of the packages' scripts and at every fifth file of dpkg as well: about 2,700 places instead of 248.

To run all of the first two here (about nine minutes of processor time):

```sh
make -C packages/caramos-desktop test-debs
cd packages/caramos-desktop/tests
CARAMOS_SWEEPS=all CARAMOS_DESKTOP_DEBS=../dist CARAMOS_OTA_DEB=$(echo ../dist/ota/*.deb) \
  python3 -B -m unittest -v test_apt_repair test_half_release
```

`make test` runs the test files side by side, one process per file (`tools/run_tests.py`: the longest files first, each
file's output printed in one piece when it ends, then the failed files and the totals). `make test TEST_JOBS=1` runs
them one after the other, `TEST_JOBS=<n>` sets how many at once; the default is the smaller of 4 and the number of cores.
`make test TEST_PART=1/2` runs one half of the files and `2/2` the other, as the two PR checks `desktop-scripts` do.
A file that runs longer than `TEST_FILE_TIMEOUT` seconds (default 1500) is ended and named in the log. One file alone: `cd tests && python3 -B -m unittest -v test_divert`, with the variables `make test` sets.

The tests refuse to run as root (`sudo make test`): dpkg runs the maintainer scripts outside a chroot there, so a path
without `$DPKG_ROOT` would change the real system. The scripts get a minimal environment (`PATH`, `LANG`, `LC_ALL`,
`TMPDIR`, `HOME`), and `HOME` is a folder next to the fake root, not inside it, so a write to `$HOME` counts as a write
outside.

dpkg always reads the host's `/etc/dpkg/dpkg.cfg.d/`, even with `--root`, so a host hook such as needrestart's runs
during the fake-root install. The strace check sets apart the processes of those hooks, and only those.
