# One source, two Ubuntu series

CaramOS 1.x is built on Ubuntu 24.04 `noble` (Linux Mint 22.3 "zena"), CaramOS 2.x on 26.04 `resolute` (Mint 27
"adrien"). Both come from this source.

1. **At build time the changelog says the series**: the distribution of its newest entry; for one that is `UNRELEASED`,
   that of the newest entry before it that has one. `tools/series.py` is the only place that reads it, and a name without
   a folder here stops the build.
2. **A file outside this folder is for every series.** `series/<codename>/` has the shape of the package folder and
   adds files to one series' build; at a path that the package folder has too, its file takes the place of that one.
   This holds for `debian/<binary>.d/`, `payload/<binary>/`, `patches/<name>/`, `vendor/spices/patches/<uuid>/` and
   `gschema/` (its fragments join the one gschema override; each needs its table in `tests/data/effective-defaults/`).
   `resolute/po/` has the texts of Mint 27's own programs in Vietnamese; `debian/build.d/60-vietnamese` reads it.
3. **`noble/` stays empty.** What a 1.x computer gets is the files outside, so a fix of 1.x merges without a conflict,
   and nothing done for 2.x can change a 1.x package.
4. **On the computer the version of the other package counts, not the series.** `lib/patches.sh` takes the patch folder
   of the version that is installed (`6.8` for Cinnamon 6.8.7), `lib/originals.sh` the copy with the checksum that dpkg
   recorded. Both work in the middle of an upgrade from 22.3 to 27, when some packages are still the old ones. For that
   a patch for a newer version of a package that both series change goes into `patches/<name>/6.8/`, not in here: it does
   nothing on Cinnamon 6.6, and a computer whose packages of ours are still those of noble keeps CaramOS's change when
   Mint's new Cinnamon comes. `tools/qa/cinnamon_patch_check.py` looks at that case too.
5. **A script or program of ours that must know the series at run time** asks caramos-ota's
   `caramos_ota/series.py`, which reads it from Mint's or CaramOS's own record and also has the table of the names that
   go with a series. Nothing here needs it today.

`<codename>/replaces.tsv` lists the files that do the work of another one, with the checksum of that other one when they
were last compared. `tests/test_series.py` is red when the other one has changed since: then look whether the change (a
fix of a ticket for 1.x, for instance) belongs into this file too, and write the new checksum. It is also red when a row
is missing, for these files:

- a file here at the path of one outside: `<path>TAB<checksum>`;
- a patch here with a name or version of its own, and a patch in `patches/<name>/` for a newer version than another one
  there: `<path>TAB<path of the one it stands for>TAB<checksum>`.
  When 1.x leaves that file as Mint has it, the other one is Mint's own in `tests/data/mint-22.3/` (`driver-notice`), and for a
  program that only Mint 27 has the file itself in `tests/data/mint-27/` (`vietnamese-*`).

The test knows nothing of two kinds. The rows of `data/own-files.tsv` are added to those outside. The copies of Mint's own
files (`usr/share/caramos/originals/27*`) are compared with Mint's packages by `tools/qa/original_copies_check.py`.

`<codename>/po/<gettext domain>/vi.po` holds only texts that have no Vietnamese in the program's own package, also for programs
of which Mint or Xfce has a part. The program's own translation is read first, text by text. `tests/test_vietnamese_words.py`
is red when a text of ours is lost, and names it for `mintsysadm`, where accounts are made (`tests/data/words/`). Words that
Mint has wrong are corrected from `packages/caramos-ota/series/`.

When the last computer has left noble, the files of `resolute/` move out and take their places, and this folder goes.
