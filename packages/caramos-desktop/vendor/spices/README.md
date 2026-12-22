# Applets and extensions of others that CaramOS ships

The Start menu (`Cinnamenu@json`), Weather (`weather@mockturtl`) and Blur Overview
(`blur-overview@nailfarmer.nailfarmer.com`), from Linux Mint's Cinnamon spices. `tools/spices.py` puts them together
and `debian/build.d/20-spices` runs it while `caramos-settings-cinnamon` is built. Nothing is downloaded.

| Here | What it is |
| --- | --- |
| `sources.json` | for each one: repository, commit, folder, and the git object id of every entry that is kept |
| `upstream/<uuid>/` | those entries as they were published. Never edited: `tests/test_spices.py` compares the ids |
| `files/<uuid>/` | CaramOS's own files, copied over the published ones |
| `patches/<uuid>/NN-<name>.patch` | CaramOS's changes, applied in this order after that |

Left out of `upstream/`: the version folders that Cinnamon 6.6 never loads (Cinnamenu's `4.0`, Weather's `3.0`),
Cinnamenu's own `icon.png`, in its folder and in `5.8`, and the pictures below. Not in the package: `po/` (compiled into
`/usr/share/locale`), `LICENSE` and `licence.txt` (the licences are in `debian/copyright.d/30-spices`).

## Pictures that are missing on purpose

This repository is public, and a file can be added later but never be taken out of its history. So what nobody clearly
allows passing on is not here. Never add these back, also when a newer version is copied in; a test looks for them, by
their paths and by their git object ids.

| Missing in `upstream/` | Why | In its place |
| --- | --- | --- |
| `weather@mockturtl/icons/custom-{up,down,left,right}-arrow-symbolic.svg` | Roundicons', from flaticon.com (`licence.txt` there), whose licence does not allow it | `files/`: `direction-up` of the icon set itself (OFL), turned |
| the eight `weather@mockturtl/arrow-icons/*.svg` | drawn like Roundicons' arrows, although `licence.txt` there names another author and MIT | `files/`: the same arrow, in steps of 45 degrees |
| nine logos in `Cinnamenu@json/icons/` | `5.8/CREDITS` calls seven of them "copyright of their respective owners" and does not name Google's and Startpage's; nobody gives a permission | patch 06: the magnifier of the icon theme, for every engine |
| `Cinnamenu@json/icon.svg` | no note about its licence | nothing: no program uses it |
| `Cinnamenu@json/icons/search.png` | allowed (Adwaita, LGPL-3), but no program uses it after patch 06 | the same magnifier |

The icon set draws its arrows in four sizes, so one of them is turned instead of taking all as they are. Its drawing
board is cut to the arrow, so that it is as large as the ones before. The names of the wind's arrows say where they
point; Weather asks for the side the wind blows to.

## Where the files come from

They were not downloaded. They are the files of the CaramOS 1.5.4 ISO, which hook 0170 had taken from these
repositories, with CaramOS's changes taken out again. A git object id is made from the content, so an entry of
`sources.json` with the id that the commit has is the same as a download.

The exceptions are named in `sources.json` with the reason: the files that are not kept, and Cinnamenu's `po/da.po`,
which is the ISO's revision, not the commit's. A folder with an exception cannot have the commit's id, so it has an id
for every file instead. For Weather's `icons` and `arrow-icons` the test adds the ids of the files that are not kept and
gets the commit's id of the folder, so the other files there are proven too. For Cinnamenu's `5.8` and `po` the ids
say what was taken from the ISO; they can be compared with `git ls-tree -r <commit>:<folder>`. The ids of Blur
Overview's five single files are the ISO's too.

## The Start menu

Patches 01 to 04 and 07 are what caramos-ota's migrations 20261105120100, 20261105120200, 20261111090000,
20261203100000 and 20261216100100 do on a 1.x machine; `tools/qa/tests/test_spice_patches_match_migrations.py` compares
the two.

**`files/Cinnamenu@json/5.8/settings-schema.json` must keep its bytes**, also its spaces. Cinnamon keeps the md5 of
this file in every account's settings of the Start menu. When one byte changes, it rebuilds those settings, and a
number that stands at its lowest or highest value goes back to the default. The file is upstream's with four values
changed, written again by the ISO build's hook 0170.

## Translations

Cinnamon points the gettext domain of every applet's uuid at `~/.local/share/locale` once the applet has started, also
for an applet installed for the whole system. That folder can be empty. So the patch
`translations-from-the-system` of each applet

- gives the running applet a domain of its own (`"domain"` in `sources.json`), whose `.mo` files are links to
  `<uuid>.mo`;
- makes the programs that the applet starts read `<uuid>.mo` from `/usr/share/locale`.

The settings windows look in the home folder first and in `/usr/share/locale` after it, without a change.

Three places in Cinnamon look in the home folder only: the About window, an applet's shortcuts in the keyboard
settings, and the name in "Remove '…'". For them a new home folder gets links to the catalogs in `/usr/share/locale`,
for the languages in `"skel"` of `sources.json`: Vietnamese, for all three. `msgfmt` cannot write through such a link,
so delete it in a home folder that is to have its own copy of one of these applets.

## A newer version

1. `git fetch --depth 1 <repository> <commit>` in a new, empty folder, and copy the kept entries over
   `upstream/<uuid>/`, without the exceptions that are not kept.
2. In `sources.json`: the commit, the ids of `git ls-tree <commit>:<folder>`, and only the exceptions that are left.
   `LEFT_OUT`, `COMMIT_FOLDERS` and `OTHER_REVISION` in `tests/test_spices.py` too. Look at every new picture before
   it is committed: who made it, and who says that it may be passed on.
3. Make each patch fit again, at its own lines: the build stops with the name of a patch that does not fit, or fits only
   at another line.
4. For Cinnamenu, a new `settings-schema.json` means that every account's settings are rebuilt once. Say so in the
   release notes, and look at the numbers that people set to a limit.
5. `make -C packages/caramos-desktop test`.
