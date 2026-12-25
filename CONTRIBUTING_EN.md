# Contributing Guide — CaramOS

Thank you for your interest in CaramOS! This guide explains how CaramOS is put together, where a change belongs,
and how to build and test it.

> [Tiếng Việt](CONTRIBUTING.md) · [README](README_EN.md)

---

## Table of Contents

- [CaramOS is a set of packages](#caramos-is-a-set-of-packages)
- [Where a change goes](#where-a-change-goes)
- [Project structure](#project-structure)
- [Building the ISO](#building-the-iso)
- [Changing a package and trying it](#changing-a-package-and-trying-it)
- [Computers still on 1.x, and migrations](#computers-still-on-1x-and-migrations)
- [Contribution workflow](#contribution-workflow)
- [Code standards](#code-standards)
- [Bug reports and feature requests](#bug-reports-and-feature-requests)

---

## CaramOS is a set of packages

Since 1.7.0, everything CaramOS adds to Linux Mint ships in Debian packages: the defaults of new accounts, the panel,
the input method, the system's name, the boot screen, wallpapers, icons, fonts and the theme. A Linux Mint 22
computer with `caramos-desktop-cinnamon` or `caramos-desktop-xfce` installed is CaramOS (`caramos-convert` does that
for users). A new version of a package reaches computers in use through the Update Center the same way it reaches
the next ISO, so a change is made once, in the package.

The ISO is still a remaster of Linux Mint's ISO. Its customisation step is now an install of those packages:

```text
Linux Mint ISO (SHA-256 checked)
  → unpack the root filesystem
  → build CaramOS's .deb packages into a local apt repository
  → in a chroot: remove the Mint apps CaramOS does not ship, install caramos-desktop-<edition> and everything it recommends
  → copy the files only the ISO needs (config/includes.chroot/), run the 4 hooks
  → check the image (tools/build/iso_image.py check-root); stop on any failure
  → squashfs + xorriso → CaramOS ISO
```

The packages:

| Package | Source folder | What it holds |
|---|---|---|
| `caramos-desktop-cinnamon`, `caramos-desktop-xfce` | `packages/caramos-desktop/` | Metapackages: pull in the packages below and recommend the apps that come with the ISO |
| `caramos-settings-common` | `packages/caramos-desktop/` | What both editions share: account defaults, input method, services, Firefox, the menu |
| `caramos-settings-cinnamon`, `caramos-settings-xfce` | `packages/caramos-desktop/` | Each desktop's own defaults: panel, Start menu, shortcuts |
| `caramos-branding` | `packages/caramos-desktop/` | System name, boot menu, login screen, logos, wallpapers; which boot screen is used |
| `caramos-artwork` | `packages/caramos-artwork/` | Tela icons, Be Vietnam Pro, the pointer, the theme; versioned on its own |
| `caramos-ota` | `packages/caramos-ota/` | Update Center, Control Center, Driver Check, Feedback & Help, the boot screen in use (`caramos-khe`), and the migrations for 1.x computers |
| `xfce4-caramos-plugin` | `packages/xfce4-caramos-plugin/` | CaramOS's Xfce panel plugins |

The App Center has its own repository,
[VN-Linux-Family/CaramOS-app-center](https://github.com/VN-Linux-Family/CaramOS-app-center), mounted at
`packages/caramos-app-center` as a git submodule. It has its own version and ships through signed GitHub Releases,
not the PPA: pushing a `vX.Y.Z` tag is enough, and CaramOS computers install it during their daily check. Suggested
apps are added in that repository; they need no CaramOS release.

The landing page lives in [VN-Linux-Family/caramos-landing](https://github.com/VN-Linux-Family/caramos-landing).

---

## Where a change goes

| You want to | Change | Then run |
|---|---|---|
| change a default, the theme, the panel or a system file | `packages/caramos-desktop/`; its README, "How content gets into a package", says where each kind of file goes | `make -C packages/caramos-desktop test`, then `make quick` |
| add a default app, on the next ISO and also on [computers in use](#adding-a-default-app) | the edition metapackage's `10-apps.recommends`, in `packages/caramos-desktop/debian/caramos-desktop-cinnamon.d/` or `caramos-desktop-xfce.d/` | `make quick` |
| change icons, fonts, the theme or the pointer | `packages/caramos-artwork/` | `make quick` |
| change the installer or the live session | `config/includes.chroot/` or a hook in `config/hooks/live/`, with a row in `tools/build/image-files.tsv` that says why | `make overlay && make repack`; `make quick` the first time, and for a hook |
| reach computers still on 1.x, from 1.7.0 until the handover is at 100% | a migration as well ([below](#computers-still-on-1x-and-migrations)) | caramos-ota's tests |

Each package has a README; read it before changing the package. `tools/build/tests/test_image_files.py` fails when
`config/` holds a file without a reason in `image-files.tsv`: anything an installed computer needs as well belongs in
a package. To run that test:

```bash
python3 -B -m unittest discover -s tools/build/tests -t tools/build -p test_image_files.py
```

### Adding a default app

A new line in `10-apps.recommends` changes more than the ISO. Computers that run on the packages install the app too,
when they get the CaramOS release that has the line, so add only what nearly everybody needs. If somebody removes the
app, later releases leave it off. Computers on 1.x differ: the handover to the packages installs none of the apps on
the list, and afterwards they get only the lines added later.

---

## Project structure

```text
CaramOS/
├── build.sh                         # ISO build entry point
├── Makefile                         # make build/release/quick/docker-build...
├── scripts/                         # ISO build steps
│   ├── config.sh                    # Version, Mint ISO and its SHA-256, mirror
│   ├── extract.sh                   # Mount the ISO + unsquashfs
│   ├── customize.sh                 # Packages → overlay → hooks → image check
│   ├── local_debs.sh                # Build the .deb packages into a local apt repository
│   ├── ota_bootstrap.sh             # Build the caramos-ota and App Center .debs
│   ├── packages.sh                  # Install the packages into the image
│   ├── overlay.sh                   # Copy config/includes.chroot into the image
│   ├── repack.sh                    # mksquashfs + xorriso
│   ├── boot_config.sh               # The USB stick's boot menu
│   └── utils.sh                     # Logging, build tools, ISO download and check
├── config/                          # Only what the ISO needs and an installed system does not
│   ├── includes.chroot/             # Files of the live session and the installer
│   ├── hooks/live/                  # 4 hooks: languages, installer name, Ubiquity fixes, initramfs
│   └── copyright                    # Sources and licences of the installer's pictures
├── packages/
│   ├── caramos-desktop/             # The six CaramOS packages, one version
│   ├── caramos-artwork/             # Icons, fonts, pointer, theme
│   ├── caramos-ota/                 # Update Center and tools; migrations for 1.x computers
│   ├── xfce4-caramos-plugin/        # Xfce panel plugins
│   ├── caramos-app-center/          # App Center (git submodule: VN-Linux-Family/CaramOS-app-center)
│   └── ...                          # Other packages CaramOS rebuilds (fcitx5, xfdesktop4, xfce4-panel, xfce4-settings, xfce4-taskmanager, fastfetch...)
├── tools/build/                     # Image checks, local repository, test-build stamping, image-files.tsv
├── docs/                            # Release docs; docs/caramos-1.7-packages/ is the design of 1.7
├── assets/                          # Logo, banner, screenshots
└── .github/workflows/               # CI and releases
```

More detail:

- [packages/caramos-desktop/README.md](packages/caramos-desktop/README.md): the packages, how content gets into them, their tests
- [packages/caramos-ota/README_EN.md](packages/caramos-ota/README_EN.md): the Update Center and OTA
- [tools/build/README.md](tools/build/README.md): the tools the ISO build uses
- [docs/release-process.md](docs/release-process.md): release steps (Vietnamese)

---

## Building the ISO

### On your own machine

You need Ubuntu 24.04, Linux Mint 22 or a similar Debian system, `sudo`, and about 20 GB free for the work tree
and the ISO.

Clone with the App Center submodule (or run `git submodule update --init` in an existing clone):

```bash
git clone --recurse-submodules https://github.com/VN-Linux-Family/CaramOS.git
```

`build.sh` installs the tools it needs (squashfs-tools, xorriso, debhelper and so on) when they are missing.

A development build, compressed with `lz4` for speed:

```bash
make build
```

From a Mint ISO you already have. Its SHA-256 must match `scripts/config.sh`, or the build stops:

```bash
make build ISO=linuxmint-22.3-cinnamon-64bit.iso
```

The Xfce edition:

```bash
make -C packages/xfce4-caramos-plugin deb    # on the host; it uses Docker
make -C packages/caramos-gtk-trim deb        # only while this package is not on the PPA
make -C packages/xfce4-panel deb             # only while this package is not on the PPA
MINT_EDITION=xfce make build
```

An Xfce package that is on the PPA comes from there. One that is being worked on (`UNRELEASED` in its changelog)
needs a ready-made `.deb` in its `build/` folder; without it the build stops and prints the command to run.

Leave `CARAMOS_TEST_N` unset. Every build from the branch stamps caramos-ota and `caramos-desktop` as test build
`~test0` by itself; another number is only for an ISO that goes with an upload to the test PPA.

`make release VERSION=x.y.z` stamps a release version and builds an `xz`-compressed ISO. That is the release
manager's job ([docs/release-process.md](docs/release-process.md)).

### In Docker

Use Docker on any other system:

```bash
make docker-build
MINT_EDITION=xfce make docker-build
```

`make -C packages/xfce4-caramos-plugin deb` still runs on the host, not in the container.

---

## Changing a package and trying it

`make build` starts from scratch and deletes `build/` at the end. To change things and try them again and again,
keep a work tree:

| You changed | Run |
|---|---|
| a package (`packages/caramos-desktop`, `caramos-artwork`, `caramos-ota`...) | `make quick` |
| a file under `config/includes.chroot/` | `make quick` the first time; while its `build/` is there, `make overlay && make repack` |
| a hook | `make quick` |
| the USB boot menu | `make quick` the first time; while its `build/` is there, `make boot-only && make iso-only` |
| the version | `make -C packages/caramos-ota prepare-release VERSION=x.y.z`, step 3 of [docs/release-process.md](docs/release-process.md) |

`make quick` builds every package again, reinstalls them into the existing work tree, copies the overlay, runs the
hooks, checks the image and packs the ISO. It usually takes a few minutes. The first run takes longer: Mint's ISO is
unpacked, and `caramos-artwork` needs 5 to 20 minutes to build. Its `.deb` is kept in
`packages/caramos-artwork/dist/` until its sources change. `make quick` skips the packages' own tests, so run them
before you open a pull request.

`make overlay` only copies what is in `config/includes.chroot/`. After a change in a package it changes nothing in
the ISO. It deletes nothing either: after removing or renaming a file there, run `make clean-work` and then
`make quick`, or the ISO keeps the old file.

When a build is cut short (Ctrl+C, a power cut), `make repack` refuses to pack the half-done work tree. Run
`make quick` again; if the build asks for `make clean-work`, do that. The cache of Mint's ISO is kept.

The tests of `caramos-desktop` install and purge the six packages in a fake root, without root:

```bash
make -C packages/caramos-desktop test
```

They need `build-essential`, `dpkg-dev`, `debhelper`, `fakeroot` and `strace`. The whole suite is long (20 to 40
minutes on a slow machine) and every pull request runs it on GitHub. While you work, run the test file that covers
your change, as the package's README describes.

Debug inside the chroot:

```bash
make shell
```

---

## Computers still on 1.x, and migrations

Computers installed from a 1.x ISO do not run on the packages yet. Release 1.7.0.n hands them over, rolled out to
5%, then 25%, then 100% of them. Between 1.7.0 and a handover at 100%, those computers still get their changes
through caramos-ota's migrations.

In that window, a change that must reach 1.x computers too is made twice, in one pull request:

1. in the package, as in [Where a change goes](#where-a-change-goes);
2. as a migration doing the same thing, with `superseded_by_package` in its `manifest.json` naming the package that
   has the change. Computers on packages skip it.

How to write and test a migration, and what its manifest holds:
[packages/caramos-ota/MIGRATIONS.md](packages/caramos-ota/MIGRATIONS.md). How a change reaches users:
[docs/release-process.md](docs/release-process.md), the 1.7.x part. Once the handover is complete, no new migrations
are written.

Rules for migrations:

- A migration can run twice without harm, or guards against running again.
- Nothing is downloaded or run from the internet inside a migration.
- No `.deb` is fetched by hand; use apt and the configured PPA.
- No user name such as `caram` or `mint` is hardcoded; find the real desktop user.
- Each action is logged with `context.log(...)`.
- `dry-run` changes nothing.
- Commands in a user's session (`systemctl --user`, `gsettings`, `fcitx5`) have short timeouts and a fallback.

Testing caramos-ota:

```bash
cd packages/caramos-ota
make compile
make validate
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests
```

caramos-ota's `make test` runs the migrations on a virtual machine
([packages/caramos-ota/VM_DEV_WORKFLOW.md](packages/caramos-ota/VM_DEV_WORKFLOW.md)), not on your own system.

---

## Contribution workflow

1. Fork the repository.
2. Create a branch from `main`, or from the branch a reviewer names.
3. Keep each change small and focused.
4. Test it as its kind requires.
5. Commit with a prefixed message.
6. Open a pull request that says:
   - what changed;
   - why;
   - how you tested it;
   - whether 1.x computers need a migration.

A pull request is merged only when all its checks are green.

### Contribution roles

| Role | Work |
|---|---|
| Tester | Try ISOs and updates on real hardware or VMs, report issues with logs and screenshots |
| Developer | Packages, ISO build scripts, bug fixes |
| Designer | Wallpapers, icons, banners, branding |
| Writer | README, user guides, changelog |

When a version number changes, follow the checklist in
[docs/release-version-tracking.md](docs/release-version-tracking.md).

---

## Code standards

### Commit messages

Short prefixes that are easy to scan:

```text
[build] ISO build scripts, Docker, CI, packages
[config] ISO files under config/, system configuration
[assets] logo, wallpaper, screenshot
[docs] README, guide, changelog
[ota] caramos-ota, migration, Update Center
[release] version stamp, tag, release metadata
```

### Bash

- Use `set -e` or check every command. `set -e` is off inside a function called in an `if` or before `||`; there each
  command needs its own `|| return`.
- Log what each block does.
- Do not download or run uncontrolled scripts.
- Scripts in `scripts/` should have `--help` when they can run on their own.

### Package scripts

- System paths in a package's maintainer scripts go through `$DPKG_ROOT`; the tests of `caramos-desktop` check it.
- Maintainer scripts are `sh`, not `bash`; lintian runs on every pull request.

### Python

- Prefer the standard library; add a dependency only when needed.
- Do not hardcode user names or home paths.
- Check that a file exists before changing or removing it.

---

## Bug reports and feature requests

Open an issue at <https://github.com/VN-Linux-Family/CaramOS/issues>.

A bug report should include:

- the CaramOS version;
- which ISO it was installed from, or whether it was updated through the Update Center;
- steps to reproduce;
- what you expected;
- relevant logs, especially `/var/log/caramos-ota/` for update problems;
- screenshots or a video for anything visual.

A feature request should include:

- a short description;
- why it is needed;
- whether it is for new ISOs only or for computers in use as well.

---

<p align="center">
  <strong>CaramOS</strong> — Sweet & Simple Linux<br>
  <a href="https://github.com/VN-Linux-Family/CaramOS">github.com/VN-Linux-Family/CaramOS</a>
</p>
