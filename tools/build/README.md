# stamp_test_build: every build from the branch is a test build

An ISO, a CI job or a VM build made from `caramos-1.7-packages` stamps `<base>~test<N>-0caramos1` on caramos-ota and
`caramos-desktop` in a copy, never in the working tree and never in a commit (design 4.8,
`docs/caramos-1.7-packages/design.md`). `<base>` is the release number of the newest real entry of
`packages/caramos-desktop/debian/changelog` (`1.7.0` today), whatever its revision: a rebuild (`1.7.0-0caramos2`) has
the same base, and a stamped build is always `-0caramos1`. A build with no upload (a pull request's CI run, a local
ISO) uses N=0, and `tools/release/upload.py` refuses N=0, so `~test0` can never be uploaded.

`stamp_test_build.py` is the one stamping implementation: `tools/release/upload.py`, `scripts/ota_bootstrap.sh`
(`build_caramos_ota_deb`), `scripts/local_debs.sh` (`build_local_debs`), `make -C packages/caramos-desktop test` and the
jobs `ota` and `launchpad` of `.github/workflows/pr-checks.yml` all call it. Python 3.12,
standard library only; `--auto` also needs `dpkg` (`dpkg --compare-versions`).

## Use

```bash
# Stamp a tree in place (an archive copy, as upload.py makes it):
python3 -I tools/build/stamp_test_build.py --tree DIR (--n N | --auto) [--series resolute]
# Make the stamped tree first, then stamp it:
python3 -I tools/build/stamp_test_build.py --repo DIR --out DIR --package caramos-ota [--package caramos-desktop] (--n N | --auto)
```

- `--n N` stamps `~test<N>` (N a whole number, no leading zero).
- `--auto` takes N from `CARAMOS_TEST_N` (default `0`) and stamps only while caramos-ota's newest real version is below
  `<base>~` (`dpkg --compare-versions`). Once 1.7.0 is released, caramos-ota is `1.7.0-0caramos1` or higher, nothing
  is stamped and the build is the release itself.
- `--series` is the Ubuntu series the packages are built for; without it `$UBUNTU_SERIES`, which `scripts/config.sh` sets
  from `MINT_VERSION`, and without that the series of the changelog. The entry names it and the version ends in what
  caramos-ota's `series.py` has for it (`1.7.0~test0-0caramos1+26.04.1` for resolute, nothing for noble). For another
  series than the changelog's, `--auto` always stamps.
- It prints one line per stamped package, `caramos-ota 1.7.0~test0-0caramos1`, or
  `not stamped: caramos-ota 1.7.0-0caramos1 is not below 1.7.0~`. Exit 0; exit 2 on a bad N or a missing or bad
  changelog (a base with a `~`, or no `<v>-0caramos<R>` entry), and then no file has changed.

`--tree DIR` stamps `DIR/packages/caramos-ota/debian/changelog` and `DIR/packages/caramos-desktop/debian/changelog`,
whichever exist. The desktop changelog must exist, it gives the base; with `--auto` the caramos-ota one must exist too,
it decides.

`--repo DIR --out DIR` makes a tree with the repository's layout at `--out` (an empty or new folder): a real copy of
`packages/<p>` for each `--package` (without `dist/` and `dist-testkit/`), a real copy of the other package's
`debian/changelog` (the folders on its way are real and hold symlinks for their other entries), and a symlink for every
other top-level entry and every other `packages/*` entry. So `config/`, `scripts/`, the App Center submodule and the
other recipes are where caramos-ota's tests look for them, and the build in the copy writes nothing into the
repository. `test_stamped_tree_mirrors_repo` checks the copy against the real checkout in CI (`qa-tools`), so a new
top-level folder cannot be left out.

## Decisions

- **Stamping prepends an entry and changes no existing byte** (review round 1 P1). The new entry is
  `<package> (<base>~test<N>-0caramos1) noble; urgency=medium`, one bullet
  `* Test build from caramos-1.7-packages, not a release.`, and a trailer with the maintainer of the changelog's newest
  entry and the current date. Rewriting the first line instead would rename the newest real entry (1.5.4.12 today,
  with its release notes) and break the generated `RELEASE_HISTORY` and every test that reads the newest real number.
  `read_version` gives the first entry's version, `real_version` the first one without `~test`, and `base_version`
  reads the base from the first entry that is not a test entry, so a stamped tree still gives the right numbers.
- **Stamping changes only the two changelogs** and the package list. `PRODUCT_VERSION`, `TOOL_VERSION` and
  `scripts/config.sh` keep the branch's numbers.
- **lintian:** on the stamped `caramos-desktop` source, lintian reports `odd-historical-debian-changelog-version` for
  the `1.7.0-0caramos1` entry below the `~test` one, and `launchpad-like-build.sh` runs `--fail-on error,warning`.
  Lintian 2.117 (noble) parses the entry below the newest one as a native version, which may not have a revision, so
  every changelog of two or more `x.y.z[.n]-0caramos1` entries raises it: every stamped build, and every release after
  1.7.0 too. `packages/caramos-desktop/debian/source/lintian-overrides` overrides it for good. While the committed
  changelog has one entry (`make lp-build` today), it shows only as `unused-override` at info level, which does not
  fail. Lintian reports nothing on the six binary packages of a stamped build, so their overrides files stay as they
  are.
- **`.git` is a symlink in the stamped tree,** like every other top-level entry, so a git command run inside the tree
  sees the real repository, with this tree as its work tree: nothing that runs there may write with git (nothing does
  today; caramos-ota's only git test makes its own repository).
- **Stamping a stamped tree again prepends a second `~test` entry.** The readers skip `~test` entries, so the numbers
  stay right; such a tree is never linted, where lintian would flag the reused version.

## Tests

From the top of the repository, as the `qa-tools` job of `.github/workflows/pr-checks.yml` runs them. The tests that
need `dpkg` or `dpkg-parsechangelog` (dpkg-dev) skip without them.

```bash
python3 -B -m unittest discover -s tools/build/tests -t tools/build -v
```

# piuparts and the dependency check of caramos-desktop (TC-MS-17, TC-PKG-06)

`.github/workflows/desktop-piuparts.yml` installs and purges each edition's metapackage with piuparts and resolves its
whole dependency set with `apt-get -s install`, from a local repository of the packages the run builds. It runs for
pull requests into, and pushes to, `caramos-1.7-packages` that change `packages/caramos-desktop/**`,
`packages/caramos-ota/**`, `tools/build/**` or the workflow itself, or what the run reads besides: Mint's key
(`tools/qa/keys/**`) and what its build steps call (`.github/actions/artwork-deb`,
`.github/scripts/launchpad-like-build.sh`, `scripts/{config,utils,ota_bootstrap,local_debs}.sh`). Other pull requests get
no entry at all, because a skipped job would block the merge gate. Its one job, `caramos-desktop dependencies and
piuparts install/purge (Cinnamon, Xfce)`, is an extra required check on the package pull requests. It is its own
workflow, not a job of `pr-checks.yml`, so the few-minute PR checks stay as they are (design 4.9 step 3).

The steps:

1. The `.deb` of caramos-artwork, from the Actions cache or built (`.github/actions/artwork-deb`).
2. `build_local_debs cinnamon <repository> --without-app-center` (below) makes the local repository: caramos-ota and the
   six caramos-desktop packages, stamped `<base>~test0-0caramos1`, and that caramos-artwork. With `CARAMOS_NOCHECK=1`:
   caramos-ota's tests, lintian and the builds as on Launchpad are the jobs of `pr-checks.yml`.
3. The bases, from the cache or built by `piuparts-base.sh` (below).
4. TC-PKG-06, in the unpacked plain base (`sudo chroot`, the repository bind-mounted at its own path, its
   `sources_line` and `pin_text` added): `apt-get -s install caramos-desktop-<edition>` exits 0, its plan installs the
   caramos-ota of this run from `CaramOS-local`, and apt prints no message about a loop or a cycle (the `Inst` and
   `Conf` lines are left out of that search: `libpulse-mainloop-glib0` is no loop) and no `E:` or `W:` line.
5. TC-MS-17, piuparts in each edition base (below). After the purge, `dpkg-divert --list` must show no CaramOS
   diversion: piuparts fails on any diversion the purge left, and `post_purge_caramos_diversions` prints the list and
   names a CaramOS one.

## build_local_debs: the packages of an ISO

`scripts/local_debs.sh`, which any builder can run: a workstation, Docker, GitHub; without root.

```bash
. scripts/config.sh; . scripts/utils.sh; . scripts/ota_bootstrap.sh; . scripts/local_debs.sh
build_local_debs <cinnamon|xfce> OUT [--without-app-center]
```

`OUT` (new or empty) becomes a repository of `local_repo.py write` with caramos-ota, the six of `caramos-desktop`,
caramos-artwork, the App Center and, for `xfce`, the `.deb` files that lie in `build/` of `xfce4-caramos-plugin`,
`caramos-gtk-trim`, `xfce4-docklike-plugin`, `xfce4-panel`, `xfdesktop4` and (Mint 27 alone) `xfce4-settings` and `xfce4-taskmanager`. Nothing below `packages/` changes but two folders that git ignores,
`caramos-ota/dist-testkit/` and `caramos-artwork/dist/`. When a build fails there is no `OUT` (an
`OUT` that existed stays, empty). After `sudo` both folders belong to the person who owns the package's folder, and a
folder that cannot be written stops the build: the `.deb` of an earlier build has the same name.

- **caramos-artwork** takes 5 to 20 minutes, so its `.deb` stays in `packages/caramos-artwork/dist/` with
  `inputs.sha256`, the hash of what it was built from: type, mode, path, link target and content of `debian/` (less
  `content-history`), `files/` and `vendor/*.tar.xz`. The next build takes it again while that hash is the same.
  `CARAMOS_ARTWORK_DEB` names a `.deb` to use instead, relative to the top of the repository (Docker sees nothing else);
  another package, another version than the changelog's or a cut-off file stops the build. A cut-off `.deb` in `dist/` is
  built again.
- **The four packages of the Xfce edition** need many `-dev` packages and are not built here: `make -C packages/<name> deb` does it in a
  container. A released one comes from the PPA when there is no `.deb`. One whose changelog says `UNRELEASED` is not on the
  PPA, so without a `.deb` of that version the build stops. A `.deb` of another version is left out with a warning: the
  pin of the local repository would put an old one before the PPA's. One that goes in is named with its version and the
  date of the file: the version stays the same while the sources change, so compare the date.
- **`CARAMOS_NOCHECK=1`** builds everything with `DEB_BUILD_OPTIONS=nocheck`. caramos-desktop is always built that way.
  `build.sh --release` refuses it, and `CARAMOS_ISO_ANY` too.
- `make build` and `make docker-build` pass the same five variables into `build.sh`: `MINT_EDITION`, `CARAMOS_TEST_N`,
  `CARAMOS_ARTWORK_DEB`, `CARAMOS_NOCHECK`, `CARAMOS_ISO_ANY`. `sudo` and Docker drop every other one; the lists are in
  `Makefile` (`SUDO`) and `docker-compose.yml`, and `tests/test_local_debs.py` holds them equal.

## local_repo.py

```bash
python3 -I tools/build/local_repo.py write OUT DEB...   # copy into OUT (new or empty), index; prints OUT
python3 -I tools/build/local_repo.py sources PATH       # deb [trusted=yes] file:PATH ./
python3 -I tools/build/local_repo.py pin                # Package: * / Pin: release o=CaramOS-local / Pin-Priority: 1001
```

`write_repo(out, debs)` copies the files, runs `dpkg-scanpackages --multiversion . > Packages` and writes a `Release`
with `Origin: CaramOS-local`, `Label: CaramOS-local`, `Suite: local`, a `Date` (apt warns "Invalid 'Date' entry"
without one) and the SHA256 of `Packages`. The pin makes the stamped caramos-ota (`1.7.0~test0`) win over any newer
caramos-ota of a PPA. The ISO build of phase 2e uses the same three helpers. `write` refuses an `OUT` that holds
files, so an old `.deb` can never slip into the index.

## piuparts-base.sh

```bash
sudo tools/build/piuparts-base.sh OUT.tgz            # the plain base
sudo tools/build/piuparts-base.sh OUT.tgz cinnamon   # or xfce: an edition base
sudo SERIES=resolute tools/build/piuparts-base.sh OUT.tgz   # the same for Mint 27
```

A `debootstrap --variant=minbase` noble chroot from `http://archive.ubuntu.com/ubuntu` (`main,universe`; minbase as
piuparts makes its own bases), then `ca-certificates`, then what a Mint 22.3 machine reads on top of Ubuntu, each
source in its own file under `/etc/apt/sources.list.d/`, because piuparts rewrites `/etc/apt/sources.list` from its
own `--mirror` (review round 2 P27):

- `linuxmint.list`: `deb [signed-by=/etc/apt/keyrings/linuxmint-archive.gpg] http://packages.linuxmint.com zena main
  upstream import backport`, with Mint's archive key from `tools/qa/keys/linuxmint-archive.gpg`
  (`302F0738F465C1535761F965A6616109451BBBF2`). Mint serves `Release` and `Release.gpg`, no `InRelease`; apt reads
  that.
- `fcitx5-lotus.list` and its key `/etc/apt/keyrings/fcitx5-lotus.gpg`: the two files `caramos-settings-common` ships
  (`packages/caramos-desktop/payload/caramos-settings-common/etc/apt/`), `deb [arch=amd64
  signed-by=/etc/apt/keyrings/fcitx5-lotus.gpg] https://fcitx5-lotus.pages.dev/apt/noble noble main`, key
  `321E097BA44B5A53DB8BA81D55991878A14D5828` (the script prints it). Nothing is fetched from Lotus's site: when Lotus
  begins to sign with another key, the next base fails at `apt-get update`, as `apt update` does on machines, and the
  package needs the new key.
- `/etc/apt/preferences.d/official-package-repositories.pref`: Mint's pin of `upstream` (priority 700), so Mint's
  `upstream` wins as on machines. The file is `tools/build/official-package-repositories.pref`, copied byte for byte
  from the CaramOS 1.5.4 Cinnamon ISO (`/etc/apt/preferences.d/official-package-repositories.pref` of
  `casper/filesystem.squashfs`, taken with `xorriso -osirrox on ... -extract` and `unsquashfs`, no mount), SHA256
  `c8195401a07de9cee79722b0126b4fa5f28c96be9659dffbd03224aacf776e58`. No package owns it: Mint's Software Sources
  (`mintsources` 2.3.8 on that ISO) writes it, not `mintsystem`, so it cannot be taken from a package. It is
  committed because the runner has no ISO; it changes only when Mint changes its pins.

`apt-get update --error-on=any` then reads every source, so a key or a source that fails stops the base, not piuparts.
With an edition, `mint-meta-<edition>`, `mint-info-<edition>`, `fcitx5` and `fcitx5-lotus` are installed in the chroot
too, without recommends as piuparts installs (review round 1 P5): piuparts then installs and purges only the CaramOS
packages and caramos-ota, Mint's and Ubuntu's own leftovers never show up as CaramOS failures, and whether Mint's
maintainer scripts run in a chroot is settled once, here. They do: on 21/12/2026 both edition bases built with every
package configured and no `policy-rc.d` or diversion. The messages they print in a chroot (`Running in chroot, ignoring
request.`, `invoke-rc.d: initscript dbus, action "reload" failed.`, `Could not create NMClient object`) do not fail
them, so no fallback applies. Should one ever fail, the edition base gets that package with its script skipped (a
`policy-rc.d`, or a diversion of the failing helper, written down here with the reason), never a CaramOS package.
`mint-info-<edition>` is named because `mint-meta-core` depends only on the virtual `mint-info`, which every edition's
`mint-info-*` provides, so apt could pick another edition's; every CaramOS package's preinst refuses a machine that is
neither that edition by `/etc/linuxmint/info` nor has its `mint-info-<edition>` (`lib/edition.sh`, TC-MS-11).

The bases hold the release pocket of noble only (`noble`, not `noble-updates` or `noble-security`), as piuparts'
`--mirror` does: Ubuntu's packages there are older than on machines (`fcitx5 5.1.7-1build3`, `libc6
2.39-0ubuntu8`).

## piuparts

piuparts left Ubuntu in noble: removed on 15/01/2024 ("Debian: #1061749, ftbfs", Python 3.12), it is back only from
oracular on, and the package of the newer series needs `libjs-sphinxdoc (>= 8.2)`, which noble does not have. The
workflow runs Debian 13's piuparts (1.6.0) in a privileged `debian:trixie` container, against the noble chroot of the
edition base; `--bindmount` puts the local repository at the same path in the chroot.

The command the workflow runs, from the top of the checkout. `<bases>` is the folder of the edition bases, `<repo>`
the local repository and `<logs>` a folder for the logs, all absolute paths:

```bash
docker build --quiet --tag caramos-piuparts - <<'EOF'
FROM debian:trixie
RUN export DEBIAN_FRONTEND=noninteractive \
 && apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends piuparts >/dev/null \
 && rm -rf /var/lib/apt/lists/*
EOF
sources=$(python3 -I tools/build/local_repo.py sources <repo>)
mkdir -p <logs>
docker run --rm --privileged \
  -v "<bases>:<bases>" -v "<repo>:<repo>" -v "<logs>:<logs>" -v "${PWD}:${PWD}:ro" -w "${PWD}" \
  caramos-piuparts piuparts \
  --basetgz=<bases>/<edition>.tgz \
  --distribution=noble \
  --mirror "http://archive.ubuntu.com/ubuntu main universe" \
  --bindmount=<repo> \
  --extra-repo="${sources}" \
  --no-upgrade-test \
  --scriptsdir="${PWD}/tools/build/piuparts-scripts" \
  --ignore=/var/log/caramos-ota/ \
  --ignore-regex='/var/log/caramos-ota/.*' \
  --ignore=/var/log/mintsystem.log \
  --warn-on-debsums-errors \
  --log-file=<logs>/<edition>.log \
  --apt caramos-desktop-<edition>
```

The workflow mounts all of `${RUNNER_TEMP}`, which holds the bases, the repository and the logs, with one `-v`.

- `/etc/caramos-release` is not ignored: caramos-ota's helper writes it when `caramos-settings-common` seeds, and
  caramos-ota's `postrm purge` takes it again, with `/var/lib/caramos-ota/`, on a computer that runs on packages
  (TC-PKG-09).
- `--ignore=/var/log/caramos-ota/` and `--ignore-regex='/var/log/caramos-ota/.*'` (piuparts matches the folder by its
  exact name with the trailing `/`, and a pattern against the whole path, so the logs in it need the second):
  caramos-ota's `debian/postrm` keeps its logs on purge on purpose, for support (TC-PKG-09).
- `--ignore=/var/log/mintsystem.log`: Mint's own log, no package's file. Mint's `mint-adjust.py` writes it anew at every
  run, and `caramos-branding`'s trigger on `/usr/share/icons` runs that program; piuparts sees it only when the size
  changes.
- caramos-ota's `debian/prerm` removes the `__pycache__` folders Python writes next to its modules when root runs them
  without `-B`, under dist-packages and under `/usr/share/caramos-ota`: piuparts found them left after purge. They come
  from caramos-ota's own `postinst` (`python3 -I -m caramos_ota_update.cinnamon_patches`, `caramos_ota.opengl_apps`,
  `caramos_ota.control_center_restart`) and from root services; services and polkit helpers run Driver Check and the
  lab from `/usr/share/caramos-ota`. `caramos-package-helper`, which `caramos-settings-common`'s postinst runs, starts
  with `python3 -IB` and writes none.
- `--warn-on-debsums-errors`: the edition bases already hold files that Mint changed after dpkg installed them (Xfce:
  five `.desktop` files of thunar, xfce4-settings and others; Cinnamon: `mate-color-select.desktop` and two
  freedesktop sounds), and piuparts' debsums check reads the whole chroot, so it fails on every run. The scripts
  `pre_test_caramos_modified_files`, `post_install_caramos_modified_files` and `post_purge_caramos_modified_files` fail
  instead on any file that `dpkg --verify` reports after install or after purge and did not before the test.
- `post_setup_caramos_sources` checks that the base's Mint and Lotus sources survive piuparts' setup:
  `apt-cache policy mint-meta-core fcitx5-lotus` in piuparts' chroot must still list `packages.linuxmint.com` and
  `fcitx5-lotus.pages.dev`.
- `*_caramos_boot`: `caramos-branding`'s boot commands outside a fake root, with stand-ins for `update-grub` and
  `update-initramfs` that `post_setup_caramos_boot` puts in their place, before piuparts takes its picture of the chroot.
  `post_install_` makes each fail once, as on a full `/boot`, and leaves both failing, so that piuparts' own removal and
  purge run that way; `post_remove_` and `post_purge_` check that no package is half done.
- `pre_test_caramos_lotus_source` and `post_purge_caramos_lotus_source`: the base has Lotus's source and key before the
  test begins, and `caramos-settings-common` owns both once it is installed, so its purge takes them away. The second
  script fails when a purge leaves one of them or a file next to it, then puts the base's copies back: piuparts compares
  the chroot with the base after the `post_purge` scripts, and would report the two as files that disappeared. Whether a
  purge should leave a machine without Lotus's updates is TC-PKG-09 (phase 2e).
- No pin in piuparts' chroot: no source but the local repository has a caramos package there.

## Cache

The three bases are cached by ISO week (`date -u +%G-W%V`) and by the hash of `piuparts-base.sh`, the `.pref` file,
Mint's key and the two Lotus files of `caramos-settings-common`, so a new week, or a change to what the bases hold,
builds new ones. Only a push to `caramos-1.7-packages` saves them (`actions/cache/save`): a pull request's cache would
be its own, and pull requests read the branch's. A pull request in a week the branch has not run yet builds the bases
itself.

Sizes measured on 21/12/2026 (Docker, `ubuntu:24.04`):

| Base | `.tgz` | Unpacked |
| --- | --- | --- |
| plain | 37.7 MB | 86 MB |
| cinnamon | 598.6 MB | 1725 MB |
| xfce | 527.6 MB | 1536 MB |
| together | 1.16 GB | |

GitHub keeps 10 GB of Actions cache per repository and drops the least recently used beyond that. On 21/12/2026 the
repository held 6.05 GB (the two Mint ISOs of `build.yml`, 2.84 GiB and 2.79 GiB), so one week of bases brings it to
about 7.2 GB; last week's bases are then the least recently used and go first. Since phase 2e the key of a Mint ISO
ends in the first 12 characters of its SHA-256 (`MINT_ISO_SHA256` in `scripts/config.sh`). `build.yml` still takes the
two copies `main` saved under the old keys, and saves none while it finds one: two pairs of ISOs do not fit in 10 GB.

The caramos-artwork `.deb` (6 MB) comes from the composite action `.github/actions/artwork-deb`, for
`desktop-piuparts.yml` and `build.yml`: from the cache when a `.deb` of exactly the same inputs is there, else built. Its
output `dir` is a folder with that one `.deb`.

## same_deb.py: are two builds of a package the same

The proof for a change of the source tree that no computer may notice: build the package before and after it, with the
same changelog, and compare.

```bash
python3 -I tools/build/same_deb.py OLD.deb NEW.deb [--allow PATH]... [--added PATH]...
python3 -I tools/build/same_deb.py --union OLD.deb NEW1.deb NEW2.deb ... [--allow PATH]... [--added PATH]...
```

- **Compared:** each path with its type, mode, owner, link target and the sha256 of its content; the control fields;
  `conffiles`, `triggers` and every other control file, the maintainer scripts among them. Not compared: times, the
  compression, and `md5sums`, which repeats the files.
- `--allow PATH` excuses the content of exactly that file, for example one whose comment names a moved file. When the
  file is gone, or has another type, mode, owner or link target, that is still a difference.
- `--added PATH` excuses a path that only the new packages have. Nothing excuses a path that is gone.
- A slip of the pen is seen: a path for `--allow` that no package has, or one for `--added` that is not new, is an error.
  `Installed-Size` may differ when one of them excuses something: `dpkg-deb` counts it from the files.
- `--union` is for a package that was split: the files, `conffiles` and `triggers` of the new packages count together. A
  file in two of them is a difference; a folder may be in several, with the same mode and owner. The fields and the
  scripts of each package are printed for the reader and do not count. The documents of a new package
  (`usr/share/doc/<package>`) are new files like any other: name each path, folders too, with `--added`.
- One line for each difference. Exit 0 the same, 1 different, 2 a package that cannot be read or a bad argument.
- For Python: `compare(old, new, allow, added)` takes lists of paths on both sides and returns those lines.

When nothing at all may differ, `sha256sum` of both files says it already.

## iso_image.py: read an image, compare two ISOs

One tool for everything that is looked at in an image before a VM is started (design 4.7; TC-ISO-04, 06, 08). Python
3.12, standard library only, nothing unpacked. No root either, but for `check-root` on an image that root unpacked: a few
of its folders (`etc/ssl/private`, `etc/polkit-1/rules.d`) are closed to everybody else. Exit 0 all well, 1 a check
failed (one line `FAIL <check>: <what>` each), 2 a bad argument, a bad rule file, or an ISO or a file that cannot be read.

```bash
python3 -I tools/build/iso_image.py recommended ROOT                  # what ours recommend and the image lacks
python3 -I tools/build/iso_image.py manual ROOT --edition cinnamon    # what has to be marked as installed by hand
python3 -I tools/build/iso_image.py removes ROOT --manifest-remove FILE   # FILE less what our packages ask for
python3 -I tools/build/iso_image.py manifest ROOT > filesystem.manifest
python3 -I tools/build/iso_image.py check-root ROOT --edition cinnamon --version 1.7.0 --manifest-remove FILE
python3 -I tools/build/iso_image.py check-medium build/custom ROOT --edition cinnamon
python3 -I tools/build/iso_image.py lost NEW.manifest --edition xfce [--manifest-remove FILE]   # what 1.x computers keep, 2.x lacks, no row explains
python3 -I tools/build/iso_image.py changes OLD.manifest NEW.manifest --edition xfce [--rules]
python3 -I tools/build/iso_image.py files OLD.iso NEW.iso --edition cinnamon
```

ROOT is an unpacked image (`build/custom`), or any folder that has the files a command reads (`recommended`,
`manual` and `manifest` only need `var/lib/dpkg/status`). **Ours** is every package called `caramos-*` and `xfce4-caramos-plugin`,
so a new line in any `.recommends` file needs no change here. `manifest` writes what `dpkg-query -W` would, in the
order dpkg gives (by name, `:<arch>` only for `Multi-Arch: same`); `casper/filesystem.manifest` of Mint's ISO is Mint's
and says nothing about the packages that the build added (up to 1.6.x, the hooks and migrations).

- **`check-root`** takes the versions that an image must have from `image-versions.tsv`, the rows of the series that the
  image's `etc/os-release` names. A new build of a package that every image needs is one new number there.
- **`lost`**, which `check-root` also runs on every image of a series after `noble`: each package that a computer installed
  from the last 1.x image keeps (`last-1.x.tsv`: its manifest less its manifest-remove) and that a computer installed from
  the new one lacks (its packages less its own manifest-remove; for the list of an installed computer, no
  `--manifest-remove`) needs a row in `dropped-packages.tsv`, `<both|cinnamon|xfce> TAB <package or pattern> TAB <where it
  went, or why nobody misses it>`. Without one it fails. A program that people used and that has nothing in its place gets
  no row: it goes into `packages/caramos-desktop/series/resolute/debian/caramos-desktop-<edition>.d/`. On 24/12/2026 the first
  preview of 2.0 lacked `neofetch`, `baobab`, `mugshot` and the icons of three choices in CaramOS Looks, and nothing said so.
  On 24/12/2026 the installed 2.0 Xfce also lacked `fdisk`: the image had it and the installer removed it, which the check
  of the image alone did not see. After a new 1.x image: `iso_image.py last-1x CINNAMON.manifest XFCE.manifest
  CINNAMON.manifest-remove XFCE.manifest-remove`, below the lines at the top of the file. The patterns of
  `dropped-packages.tsv` (`lib*[0-9]` and the like) let every library go unseen, on purpose, as Ubuntu renames them with
  each release: a library that nothing depends on and that people still need (a codec, `libvpl2`) needs a look of its own.
- **An image of Mint 27** has no reference yet: `expected-packages.tsv` and `expected-files.tsv` compare two ISOs of
  CaramOS on Mint 22.3. `changes` and `files` need lists of their own for 2.x (`--expected`), made from the first image of
  2.0 that a person has accepted.
- **`changes`** compares two manifests (a name is taken without its `:<arch>` when only one architecture of it is in the
  manifest, as the rows and `qa_golden.py` name packages) with `expected-packages.tsv`: `<both|cinnamon|xfce> TAB <+|-|<> TAB <package>
  TAB <reason>`. `+` must be new in the second ISO, `-` must be lost; a name that comes or goes without a row fails,
  and so does a row that is not true. A **lower** version in the second ISO fails with both versions, unless a `<` row
  accepts it with its reason. A higher one is printed as `newer <package> <old> <new>`, no fault, because two ISOs are
  not built on the same day; `--rules` prints those as `packages:<package>  # <reason>` for `qa_golden.py diff --allow`
  (FAIL lines go to stderr then).
- **`files`** compares two whole ISOs, 90 to 120 seconds and 0.6 GB of Python for two ISOs of 2.9 GB (the same again for the
  two `unsquashfs` processes, one at a time). On the medium it takes the place and size of every file from
  `xorriso -find / -type f -exec report_lba` and reads the content from the ISO file at that place: presence, size,
  sha256, the volume label and the El Torito lines (block numbers left out). `casper/filesystem.{squashfs,manifest,size}`,
  `casper/initrd.lz`, `md5sum.txt` and `isolinux/{isolinux.bin,boot.cat}` are for `check-medium` (which also checks that
  every hash of `md5sum.txt` is right and every other file of the medium has one: casper reads them at every start) and the image's
  comparison. In the image it reads `unsquashfs -no-xattrs -o <place> -pf - ISO` as a stream (a line for every path,
  then the data after the line `#` that follows `# START OF DATA`) and compares presence, type, mode, owner, link
  target, size and sha256. Left out: everything under `var/cache`, `var/log`, `var/lib/apt`, `var/lib/dpkg`, `tmp`,
  `run` and any `__pycache__`. Of the files a program generates (`GENERATED` in the tool, each with its reason) only
  presence, type, mode and owner count. Extended attributes are not read: unsquashfs 4.6.1 stops on them.
  - *Explained by dpkg* (counted in the last line by kind, `+`, `-` and `content`; `--show-explained` prints each path
    first with its package): only what the file lists (`var/lib/dpkg/info/*.list`, of installed packages, merged `/usr`
    and `diversions` read) of the two images allow.
    - A **new** path: its package is only in the second image, or has another version there (or is `caramos-ota` or
      `caramos-app-center`, which move on between two builds), and no list of the **first** image names the path.
    - A **lost** path: the same for the first image's lists, and no list of the **second** image names it (dpkg would
      say the file should be there), and the package is not one of ours that the second image still has.
    - **Other content** of a path that both images' lists give to such a package.
    - Mode, owner, type and link of a path are never explained. A package that dpkg left unfinished
      (`triggers-awaited`, `half-configured`...) explains nothing, and an image without dpkg status, lists or diversions
      is exit 2.
  - *Missing:* every path that a package of the **second** image lists and the image lacks (unless it is diverted or
    below a left-out folder) is a difference of kind `missing`: a file of a new package that no ISO has shows in no
    other difference. A path that the first ISO had and a list still names gives two lines, `-` and `missing`, and
    needs two rows. Each needs a row like the others (two rows exist: `apparmor`'s
    `etc/apparmor.d/disable` and `libc6`'s `lib64.usr-is-merged`, which Mint's own image lacks too).
  - *Also compared on the medium:* folders and links (with their target), what a USB stick starts from: the MBR
    code (the first 432 bytes, pseudo path `mbr-code`), xorriso's summary with number, status and type of each MBR
    partition (`system-area`; not its options and `cyl-align-*`, which follow from the size of the ISO alone, so a row for
    them would hide a lost MBR) and the EFI partition (type 0xef, its content: `efi-partition`). A build that leaves out the MBR
    or the partition gives a stick that does not start. Device numbers of `C` and `B` nodes count as `content`.
    An empty generated file (`etc/ld.so.cache`, ...) against a non-empty one is a `content` difference.
  - Everything else needs a row of `expected-files.tsv`: `<both|cinnamon|xfce> TAB <medium|image> TAB
    <+|-|type|mode|owner|link|content|missing> TAB <path, ** at the end for a folder> TAB <reason>`. A line without a row
    fails, and so does a row that matches nothing. The label, the volume descriptor and the boot lines are the paths
    `volume-label`, `volume-info` and `el-torito` of the medium.
  - *The number of the version* differs between any two releases in four records: `boot/grub/grub.cfg`,
    `isolinux/live.cfg`, `volume-label` and the image's `etc/caramos-release`. `files` compares them with each ISO's own
    `VERSION` of `etc/caramos-release` replaced by `@VERSION@`, so the number alone is no difference, and a lost title of
    the boot menu ("CaramOS (English)"), a disc named "Linux Mint …" or another `NAME` still fails. They have no row: a
    row matches by path alone and would allow any content. An ISO without `VERSION` in that file keeps all four.
  - *The rows of 1.7.0* are the differences from the reference ISO of 1.6.0's sources, in groups with a comment line: what
    a person sees, then the lines of 2c's and 2d's lists of differences (`golden-allow-*.txt`, "(2c, line 10)" names the
    line), the slides, caramos-ota's state and what is made anew in each build. When the reference is another release, the
    rows that then match nothing go.
  - *Real run, 23/12/2026,* before those rows: the released 1.6.0 Cinnamon ISO against the reference built from the same
    sources: 9 lines on Cinnamon, 10 on Xfce, all build stamps (`etc/caramos-customized`, `etc/mdadm/mdadm.conf`, the
    ownership backup of caramos-ota named by its time, `migrations.json`, `state.json`, the command-not-found index and
    the `tIME` chunk of two PNGs of the installer's slides).

## Times

In Docker on a workstation, 21/12/2026, two runs: caramos-ota build and tests 2 min 5 s, the six caramos-desktop
packages 16 s, the three bases built at once 12 min 6 s and 15 min 53 s (the first run: plain 3 min 42 s, xfce 13 min
8 s, cinnamon 15 min 53 s), the dependency check 41 s and 1 min 3 s, piuparts 3 to 5 min per edition. The runner's
times are in the pull request's run. With caramos-artwork (2c Task 3), on GitHub's runner, 22/12/2026, run 51059042456
with the bases from the cache: 7 min in all, of which caramos-ota 2 min 15 s, the six caramos-desktop packages 22 s,
the caramos-artwork `.deb` 17 s, the dependency check 12 s and piuparts 2 min 45 s for both editions. A change to
`piuparts-base.sh` builds the bases anew in that run (on the workstation 12 to 16 minutes, above).
