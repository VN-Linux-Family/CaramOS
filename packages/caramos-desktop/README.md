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
make -C packages/caramos-desktop clean
```

`lp-build` needs docker and builds the committed HEAD, not uncommitted changes. The PR check `desktop-launchpad`
(`.github/workflows/pr-checks.yml`) runs the same build on every pull request.

`test` installs and purges the six packages in a fake root with `fakeroot dpkg --root`, without root
(`tests/harness.py`), checks under strace that dpkg writes nothing outside it, and lints the maintainer scripts:
every path in them goes through `$DPKG_ROOT` (`tests/dpkg_root_lint.py`). It needs `debhelper`, `fakeroot` and
`strace`. The PR check `desktop-scripts` runs it on every pull request.

dpkg always reads the host's `/etc/dpkg/dpkg.cfg.d/`, even with `--root`, so a host hook such as needrestart's runs
during the fake-root install. The strace check sets apart the processes of those hooks, and only those.
