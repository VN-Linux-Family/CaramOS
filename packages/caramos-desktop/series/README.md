# One source, two Ubuntu series

CaramOS 1.x is built on Ubuntu 24.04 `noble` (Linux Mint 22.3 "zena"), CaramOS 2.x on 26.04 `resolute` (Mint 27
"adrien"). Both come from this source.

1. **At build time the changelog says the series**: the distribution of its newest entry. `tools/series.py` is the only
   place that reads it, and a name without a folder here stops the build.
2. **A file outside this folder is for every series.** `series/<codename>/` has the shape of the package folder and
   adds files to one series' build; at a path that the package folder has too, its file takes the place of that one.
   This holds for `debian/<binary>.d/`, `payload/<binary>/`, `patches/<name>/` and `vendor/spices/patches/<uuid>/`.
3. **`noble/` stays empty.** What a 1.x computer gets is the files outside, so a fix of 1.x merges without a conflict,
   and nothing done for 2.x can change a 1.x package.
4. **On the computer the version of the other package counts, not the series.** `lib/patches.sh` takes the patch folder
   of the version that is installed (`6.8` for Cinnamon 6.8.7), `lib/originals.sh` the copy with the checksum that dpkg
   recorded. Both work in the middle of an upgrade from 22.3 to 27, when some packages are still the old ones.
5. **A script or program of ours that must know the series at run time** asks caramos-ota's
   `caramos_ota/series.py`, which reads it from Mint's or CaramOS's own record and also has the table of the names that
   go with a series. Nothing here needs it today.

`<codename>/replaces.tsv` lists every file that takes another one's place, with the checksum of that other one.
`tests/test_series.py` is red when the file outside has changed since: then look whether the change belongs into the
series' file too, and write the new checksum.

When the last computer has left noble, the files of `resolute/` move out and take their places, and this folder goes.
