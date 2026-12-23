# caramos-artwork

The pictures both editions of CaramOS use, as one Debian package, from CaramOS 1.7.0 on: the Tela circle icons, the font
Be Vietnam Pro, the drawings behind the CaramOS pointer (Bibata Modern Classic 2.0.6) and the theme Cinnamon-Delight.
Up to 1.6.x the ISO build downloaded them (hooks 0100 and 0170, gone since); the ISO now installs this package. It
changes no setting and has no script of its own; `caramos-branding` depends on it.

It has a source package of its own because it is more than 46,000 small files: as part of `caramos-desktop` every
CaramOS release would write all of them again on every machine.

## What is where

| Path | What it is |
| --- | --- |
| `vendor/*.tar.xz` | The four trees with their final paths, as upstream made them |
| `vendor/SOURCES.tsv` | Upstream address, commit or release, licence, sha256, and where the bytes were read from |
| `files/` | CaramOS's own changes, copied over the trees: the six Lotus tray links, the pointer's two theme files, two css files of the theme |
| `debian/content-history` | One line per version: the number and the sum of everything a person gets with it |
| `debian/copyright` | Holders and licences; for Tela, what is not settled about them |

The pointer is called `Bibata-Modern-Classic-CaramOS-base`, because Mint's `mint-cursor-themes` owns
`Bibata-Modern-Classic` with another drawing.

## The version names the content

`0.1`, then the next number whenever something changes that a person gets: a picture, the mode of a file or folder,
the licence text (`debian/copyright`), a field of the package (`debian/control`) or the way it is built (`debian/rules`,
`debian/source/format`). It is not the CaramOS number and never gets `~test`,
so a test build and a release are the same package, and a CaramOS release does not write the pictures again on every
machine. Going back to an earlier content takes a new number too: two versions may have the same sum.

To change something:

1. change `files/`, `debian/copyright`, `debian/control`, `debian/rules`, or a pin in `vendor/SOURCES.tsv` and the tarballs (below);
2. give `debian/changelog` the next number;
3. run `python3 -I tools/vendor.py check vendor` and add the number and the sum it prints at the end of
   `debian/content-history`. The lines that are there stay as they are, because their versions may be on a PPA already:
   `tools/history_check.py` stops a pull request that changes one.
   When a tree is no longer the one of the 1.5.4 ISOs on purpose, its sum changes in `tools/vendor.py` and in
   `tests/test_artwork.py` too.

## Commands

```sh
make -C packages/caramos-artwork test         # the .deb into dist/, then tests/
make -C packages/caramos-artwork lp-build     # HEAD built like Launchpad (no network) + lintian, .deb in dist/
make -C packages/caramos-artwork upload-test  # HEAD to the test PPA (tools/release/README.md)
make -C packages/caramos-artwork upload       # HEAD to the main PPA, with CaramOS 1.7.0, before caramos-desktop
```

`.github/workflows/artwork.yml` runs the build, lintian, the tests and the check of `content-history`, only for changes
in this folder and in the build script.

## Prove the pinned commits

The tarballs were not made from a download. Their bytes were read from the released CaramOS 1.5.4 ISOs, whose build had
downloaded the same commits, and the sums in `tools/vendor.py` were taken from there. For Cinnamon-Delight git's own
objects on the ISO prove the commit. For the other three, somebody with access to github.com and Docker runs once:

```sh
cd packages/caramos-artwork
d=$(mktemp -d)
python3 -I tools/vendor.py fetch "$d"   # the pinned commits and the Bibata release
python3 -I tools/vendor.py build "$d"   # Tela's install.sh in a container without network, then the four tarballs
python3 -I tools/vendor.py check "$d"   # exit 0: the pinned commits give the trees of the ISOs
rm -rf "$d"
```

`check` also says whether each tarball is the one `SOURCES.tsv` names, byte for byte; with another version of `xz` the
content can be equal and the tarball not. When all is equal, say so in the comment on top of `vendor/SOURCES.tsv`.
