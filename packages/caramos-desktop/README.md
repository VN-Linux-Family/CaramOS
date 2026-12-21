# caramos-desktop

The CaramOS desktop as Debian packages, from CaramOS 1.7.0 on. Its files and settings come today from the ISO overlay
(`config/includes.chroot/`), the build hooks (`config/hooks/live/`) and caramos-ota's migrations; these packages take
them over, so a machine becomes CaramOS by installing one package and stays CaramOS through ordinary upgrades.

The design, the plan and the tests are in [docs/caramos-1.7-packages/](../../docs/caramos-1.7-packages/).

This is the skeleton of phase 1: the packages build and pass lintian, and phase 2 fills them.

## Packages

One native source package, `caramos-desktop` (`Architecture: all`), builds six binary packages, all with the same
version:

| Package | What it is |
| --- | --- |
| `caramos-desktop-cinnamon` | Metapackage that turns Linux Mint Cinnamon into CaramOS Cinnamon. |
| `caramos-desktop-xfce` | Metapackage that turns Linux Mint Xfce into CaramOS Xfce. |
| `caramos-settings-common` | System files CaramOS owns on both editions. |
| `caramos-settings-cinnamon` | Cinnamon defaults. |
| `caramos-settings-xfce` | Xfce defaults. |
| `caramos-branding` | Name, boot splash, wallpapers, logos, fonts and themes. |

## Commands

```sh
make -C packages/caramos-desktop lp-build   # HEAD built like Launchpad (no network) + lintian, .deb files in dist/
make -C packages/caramos-desktop build      # .deb files from this folder (dpkg-buildpackage -us -uc -b)
make -C packages/caramos-desktop test       # .deb files into dist/, then the tests in tests/
make -C packages/caramos-desktop source     # source package for the PPA (dpkg-buildpackage -S -us -uc -d)
make -C packages/caramos-desktop upload-test N=1  # HEAD as <v>~test1-0caramos1 to the main PPA (docs/release-process.md)
make -C packages/caramos-desktop clean
```

`lp-build` needs docker and builds the committed HEAD, not uncommitted changes. The PR check `desktop-launchpad`
(`.github/workflows/pr-checks.yml`) runs the same build on every pull request.

`source` refuses to run while `dist/` exists (`make clean` first): the source package is built from this folder, and
the .deb files in `dist/` must not end up in it. `lp-build` and `upload-test` build from a `git archive` copy of HEAD,
which has no `dist/`.

`upload-test` sends test builds of `caramos-desktop` to the main PPA, `ppa:vietnamlinuxfamily/caram-os` (owner
decision 20/12: no test PPA yet). That is safe only until 1.7.0: no machine has a caramos-desktop package, so apt never
pulls a test build onto one. The recipe uploads no source but `caramos-desktop`, and before signing
`tools/released-on-ppa.py` asks Launchpad's API for every caramos-desktop version on the main PPA. Once one without
`~test` is there, or when Launchpad does not answer, the upload is refused: from then on, test builds need the test
PPA, as does any test build of caramos-ota.

`test` installs and purges the six packages in a fake root with `fakeroot dpkg --root`, without root
(`tests/harness.py`), checks under strace that no dpkg call writes outside it and that the purge leaves no file,
symlink or directory behind, and lints the maintainer scripts: every path in them goes through `$DPKG_ROOT`
(`tests/dpkg_root_lint.py`). It needs `build-essential`, `dpkg-dev`, `debhelper`, `fakeroot` and `strace`. Without
strace the traced tests are skipped, except in CI (`CI` set), where they fail. The PR check `desktop-scripts` runs it
on every pull request.

`caramos-settings-common`'s postinst seeds the migration ledger with caramos-ota's `caramos-package-helper`
(design 4.1.2), so the packages depend on `caramos-ota (>= 1.7.0~)`, and `test` unpacks a caramos-ota `.deb` into
the fake root first (`dpkg-deb -x`: caramos-ota's own maintainer scripts never run there). `test` builds that `.deb`
in the same stamped copy, without its tests, into `dist/ota/`, so it needs caramos-ota's build dependencies too
(`gettext`, `python3`). To use another one, set `CARAMOS_OTA_DEB` to its absolute path, outside `dist/`. The tests
that need it skip when it is unset, except in CI, where they fail.

The tests refuse to run as root (`sudo make test`): dpkg runs the maintainer scripts outside a chroot there, so a path
without `$DPKG_ROOT` would change the real system. The scripts get a minimal environment (`PATH`, `LANG`, `LC_ALL`,
`TMPDIR`, `HOME`), and `HOME` is a folder next to the fake root, not inside it, so a write to `$HOME` counts as a write
outside.

dpkg always reads the host's `/etc/dpkg/dpkg.cfg.d/`, even with `--root`, so a host hook such as needrestart's runs
during the fake-root install. The strace check sets apart the processes of those hooks, and only those.
