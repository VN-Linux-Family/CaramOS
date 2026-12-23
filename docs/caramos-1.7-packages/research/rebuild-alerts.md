# Rebuilt packages that Ubuntu or Mint could replace

Checked on 21/12/2026 for design 4.1.2 and section 6, phase 2 item 8. It says which packages CaramOS rebuilds, what
Ubuntu noble and Mint zena carry of each, which alert rule follows from apt's priorities, and which packages get a row
in `tools/qa/rebuild_alerts.py` (run daily by `.github/workflows/rebuild-alerts.yml`).

## 1. Why a rebuild can be replaced

CaramOS ships its rebuilds from its PPA with no pin of its own, so they have apt's default priority 500. apt takes
the version with the highest priority, and among those the highest version. On a CaramOS machine:

- **Mint's pins.** mintsystem installs `/etc/apt/preferences.d/official-package-repositories.pref`. The copy in the
  1.5.4 ISO is committed byte for byte as `tools/build/official-package-repositories.pref` (its SHA256 is in
  `tools/build/README.md`). It holds one pin: `Package: *`, `Pin: release o=linuxmint,c=upstream`,
  `Pin-Priority: 700`.
- **Mint's archive.** The signed Release of `zena` says `Origin: linuxmint`, `Label: linuxmint`, `Suite: zena`,
  `Codename: zena` (signer `302F0738F465C1535761F965A6616109451BBBF2`, the key in `tools/qa/keys/`). So the pin
  matches the `upstream` component only. `main`, `import` and `backport` stay at 500.
- **Ubuntu's archive.** `noble`, `noble-updates` and `noble-security` are at 500: no pin matches `o=Ubuntu`.
  `noble-backports` and `noble-proposed` carry `NotAutomatic: yes` and `ButAutomaticUpgrades: yes` in their Release
  (InRelease headers read on 21/12/2026), which gives them 100. Mint's default sources list
  (`official-package-repositories.list`) has `noble-backports` and not `noble-proposed`; that file was not re-read
  from the 1.5.4 ISO for this check.

What follows for a package the PPA has at 500:

| Where the other version is | Priority | When it replaces CaramOS's build |
| --- | --- | --- |
| Mint `upstream` | 700 | At any version. Once Mint carries the package there, no newer PPA build is an upgrade, and a new install takes Mint's. apt does not downgrade an installed newer build (700 < 1000), so CaramOS's fix stays only until the next install. |
| Mint `main`, `import`, `backport` | 500 | When its version is higher. |
| Ubuntu `noble`, `-updates`, `-security` | 500 | When its version is higher. |
| Ubuntu `noble-backports` | 100 | Only where someone installs from backports on purpose (`apt install -t noble-backports`); after that, backports' upgrades follow. |
| Ubuntu `noble-proposed` | 100, and not in Mint's sources list | Never on a normal machine. |

## 2. The rule in rebuild_alerts.py

The rule comes from the pins, not from a list written by hand. `pins()` reads the committed `.pref` file; the priority
of each archive is the first pin whose `Package` and `Pin: release` fields match it (the release fields of Mint come
from its signed Release), else 500.

- **Priority above 500** (today only Mint `upstream`): an alert as soon as the component carries one of the row's
  binaries, at any version, even below the base.
- **Everything else** (Ubuntu `noble`, `-updates`, `-security`, `-backports`; Mint `main`, `import`, `backport`): an
  alert on a version above the row's base.
- **noble-proposed**: printed on its own line, "proposed, machines never use it", never an alert (exit 0).

`noble-backports` alerts like the 500 sources, although its 100 replaces a build only after an install from
backports. That keeps the plan's rule and errs on the side of an alert: a backport newer than the base is still a
sign that a rebuild on top of it is due.

This is narrower than the first wording of design 4.1.2, "for a package Mint carries, it fires as soon as Mint's
repository has the package at all". Only `upstream` is pinned; a package in Mint's `main`, `import` or `backport`
competes on version like an Ubuntu one. Design 4.1.2 (both languages) now says so.

A row's base is read from the row's Makefile at each run: `UBUNTU_VERSION` for a rebuild on top of Ubuntu's version
(opensc, xfdesktop4), else the top version of the `debian/changelog` next to it for a package CaramOS builds itself
(Veyon 4.11). A new base therefore needs no change to the rows.

## 3. The probe of 21/12/2026

`python3 -I tools/qa/rebuild_alerts.py --probe` lists every package of `packages/` that CaramOS rebuilds or builds from
upstream. It matches Mint's Packages by binary name and by `Source`, and asks Launchpad's `getPublishedSources` for the
source name in every noble pocket (status Published). Output of the run of 21/12/2026 (exit 0):

```
Mint zena Release signed by 302F0738F465C1535761F965A6616109451BBBF2
opensc (base 0.25.0~rc1-1ubuntu0.2, packages/opensc/Makefile; binaries opensc, opensc-pkcs11)
  Ubuntu noble: 0.25.0~rc1-1build2 (universe)
  Ubuntu noble-updates: 0.25.0~rc1-1ubuntu0.2 (universe)
  Ubuntu noble-security: 0.25.0~rc1-1ubuntu0.2 (universe)
  Mint zena main: -
  Mint zena upstream (pinned at 700): -
  Mint zena import: -
  Mint zena backport: -
xfdesktop4 (base 4.18.1-1build3, packages/xfdesktop4/Makefile; binaries xfdesktop4, xfdesktop4-data)
  Ubuntu noble: 4.18.1-1build3 (universe)
  Mint zena main: -
  Mint zena upstream (pinned at 700): -
  Mint zena import: -
  Mint zena backport: -
fastfetch (base 2.71.0-0caramos1, packages/fastfetch/Makefile; binaries fastfetch)
  Ubuntu noble: no source fastfetch in any pocket
  Mint zena main: -
  Mint zena upstream (pinned at 700): -
  Mint zena import: -
  Mint zena backport: -
veyon (base 4.11.7+repack1-0caramos1, packages/veyon/4.11/Makefile; binaries veyon-master, veyon-service, veyon-configurator, libveyon-core, veyon-plugins)
  Ubuntu noble: 4.7.5+repack1-1ubuntu5 (universe)
  Mint zena main: -
  Mint zena upstream (pinned at 700): -
  Mint zena import: -
  Mint zena backport: -
printer-driver-captdriver (base 0.2.1~git20260813.f2d2da8-0caramos1, packages/printer-driver-captdriver/Makefile; binaries printer-driver-captdriver)
  Ubuntu noble: no source printer-driver-captdriver in any pocket
  Mint zena main: -
  Mint zena upstream (pinned at 700): -
  Mint zena import: -
  Mint zena backport: -
xfce4-docklike-plugin (base 0.4.2-0caramos2, packages/xfce4-docklike-plugin/Makefile; binaries xfce4-docklike-plugin)
  Ubuntu noble: no source xfce4-docklike-plugin in any pocket
  Mint zena main: -
  Mint zena upstream (pinned at 700): -
  Mint zena import: -
  Mint zena backport: -
fcitx5 (base 5.1.7-1build3, packages/fcitx5/Makefile; binaries fcitx5)
  Ubuntu noble: 5.1.7-1build3 (universe)
  Mint zena main: -
  Mint zena upstream (pinned at 700): -
  Mint zena import: -
  Mint zena backport: -
```

Mint's four components held 108 (`main`), 323 (`upstream`), 16 (`import`) and 114 (`backport`) binary packages that
day; `upstream` carries, for example, `firefox 162.0.1+linuxmint1`, so the matching itself was seen to work.

A wider Launchpad query (all series, not exact names) on the same day found `fastfetch` and `xfce4-docklike-plugin`
only in later series (fastfetch from plucky, 2.38.0+dfsg-1ubuntu1; xfce4-docklike-plugin from plucky, 0.4.3-1), and
nothing named like captdriver.

## 4. Rows

| Package | noble | Mint zena | Row |
| --- | --- | --- | --- |
| opensc | 0.25.0~rc1-1build2 (release), 0.25.0~rc1-1ubuntu0.2 (updates, security) | none | Yes, base `UBUNTU_VERSION` of `packages/opensc/Makefile` (0.25.0~rc1-1ubuntu0.2) |
| xfdesktop4 | 4.18.1-1build3 (release) | none | Yes, base `UBUNTU_VERSION` of `packages/xfdesktop4/Makefile` (4.18.1-1build3, the top of its changelog without `+caramos1`) |
| xfce4-panel | 4.18.4-1build2 (release), 4.18.4-1ubuntu0.1 (updates) | none | Yes, added 24/12/2026, base `UBUNTU_VERSION` of `packages/xfce4-panel/Makefile` (4.18.4-1ubuntu0.1) |
| veyon | 4.7.5+repack1-1ubuntu5 (release) | none | Yes: noble carries it, below the 4.11 build machines have. Base: the top of `packages/veyon/4.11/debian/changelog` (4.11.7+repack1-0caramos1), so an Ubuntu 4.7.5 update stays silent and only a version above CaramOS's own build alerts |
| fastfetch | none | none | No row, checked 21/12/2026 |
| printer-driver-captdriver | none | none | No row, checked 21/12/2026 |
| xfce4-docklike-plugin | none | none | No row, checked 21/12/2026 |
| fcitx5 | 5.1.7-1build3 (release) | none | No row here: it keeps its weekly `fcitx5-ubuntu.yml`, against Ubuntu only. Mint carries no fcitx5 today; if it ever does, that workflow would not see it |

`packages/veyon/Makefile` (the old 4.7.5 rebuild) is not a row: no machine is meant to get it any more, and the 4.11
build sorts above every 4.7.5.

A package with no row gets one when `--probe` shows noble or Mint carrying it. Run the probe again when a package is
added to `packages/`.
