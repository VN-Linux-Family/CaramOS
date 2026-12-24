# Phase 0 checks: Cinnamon session directories, golden trial, field versions

Checked on 2026-12-20 (design 6, phase 0, items 1–3; qa.md GĐ0 gate). Machines:

| Machine | What it is | `/etc/caramos-release` |
|---|---|---|
| `caram1.5.4n` | Cinnamon VM, installed from the 1.5.4 Cinnamon ISO, updated by OTA, autologin as `caram` | `VERSION="1.5.4.12"`, `CHANNEL="stable"` |
| `caramxfce1.5.4c` | Xfce VM, installed from the 1.5.4 Xfce ISO, updated by OTA, autologin as `caram` | `VERSION="1.5.4.12"`, `CHANNEL="stable"` |
| `caramos-real` | the real test laptop (HD 520), Cinnamon; read only, over ssh | `VERSION="1.5.4.12"` |

1.6.0 is not out, so QA-C-160 and QA-X-160 do not exist yet; the two 1.5.4 VMs stand in for them, as qa.md GĐ0
allows. Both VMs were snapshotted before the checks and reverted afterwards. Every command in a VM ran as a script
(`vm-dev.sh run`).

## 1. `XDG_*` of the two Cinnamon sessions (first half of TC-DEF-05)

Read from the session's environment, `/proc/<pid>/environ` of the user's oldest process matching `cinnamon`
(`pgrep -u caram -o cinnamon`, which is `cinnamon-session-binary`), and checked again on the `cinnamon` process itself.

**`cinnamon` (the default session), caram1.5.4n: PASS.**

```
cinnamon-session-binary --session cinnamon
DESKTOP_SESSION=cinnamon
XDG_CONFIG_DIRS=/etc/xdg/xdg-cinnamon:/etc/xdg
XDG_DATA_DIRS=/usr/share/cinnamon:/home/caram/.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share:/usr/local/share:/usr/share
```

**`cinnamon2d` ("Cinnamon (Software Rendering)"), caram1.5.4n: PASS.** The session is installed on 1.5.4
(`/usr/share/xsessions/cinnamon2d.desktop`, `/usr/bin/cinnamon2d`, `/usr/bin/cinnamon-session-cinnamon2d`). It was
selected with `XSession=cinnamon2d` in `/var/lib/AccountsService/users/caram` and `autologin-session=cinnamon2d` in
`/etc/lightdm/lightdm.conf.d/99-qa.conf` (`[Seat:*]`; the VM's `autologin-user=caram` is in `/etc/lightdm/lightdm.conf`),
then the VM rebooted and logged in by itself:

```
cinnamon-session-binary --session cinnamon2d      (then /usr/bin/cinnamon2d, then cinnamon)
DESKTOP_SESSION=cinnamon2d
XDG_CONFIG_DIRS=/etc/xdg/xdg-cinnamon2d:/etc/xdg
XDG_DATA_DIRS=/usr/share/cinnamon2d:/home/caram/.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share:/usr/local/share:/usr/share
```

Both values come from `/etc/X11/Xsession.d/60x11-common_xdg_path`, which puts `/etc/xdg/xdg-$DESKTOP_SESSION` and
`/usr/share/$DESKTOP_SESSION` first. So `caramos-settings-cinnamon` (design 4.1) can rely on these directories as
planned. Two things follow from the values:

- **cinnamon2d reads neither `/etc/xdg/xdg-cinnamon` nor `/usr/share/cinnamon`.** Every file has to go into both
  sets of directories, as design 4.1 says.
- `XDG_CURRENT_DESKTOP=X-Cinnamon` in both sessions, so `OnlyShowIn=X-Cinnamon` cannot tell them apart.

For comparison, the Xfce VM's session (not part of the check): `DESKTOP_SESSION=xfce`,
`XDG_CONFIG_DIRS=/etc/xdg/caramos-xfce:/etc/xdg/xdg-xfce:/etc/xdg`, `XDG_DATA_DIRS=/usr/share/xfce4:...:/usr/share`.

## 2. What 1.x machines have in the Cinnamon session directories (design 6, phase 0, item 1)

For each directory: kind, then every entry with its sha256 and `dpkg -S` owner. No diversion touches these paths on
either machine (`dpkg-divert --list`).

**caram1.5.4n (1.5.4.12, VM):**

| Path | Kind | sha256 | Owner |
|---|---|---|---|
| `/etc/xdg/xdg-cinnamon` | real directory | | none |
| `/etc/xdg/xdg-cinnamon/autostart` | real directory | | none |
| `.../autostart/mintupdate.desktop` | file, 345 B | `ee85a0d29321940112772a29fb63a91f632dc43b3f93afe8ffa8df592a5994d0` | none |
| `.../autostart/org.gnome.Evolution-alarm-notify.desktop` | file, 558 B | `0fd587fd07d2c33b93e657a4d0f810bacd019833242008b62cb0f7aa22aaeb6d` | none |
| `.../autostart/print-applet.desktop` | file, 168 B | `fa1847b3523ca2aa3badc5f843767d72164e591303d8622930244d618ed0710c` | none |
| `/etc/xdg/xdg-cinnamon2d` | absent | | |
| `/usr/share/cinnamon/applications` | absent | | |
| `/usr/share/cinnamon2d` | absent | | |

**caramos-real (1.5.4.12, real machine):** the same entries, the same kinds, the same three checksums, all owned
by no package; the other three directories are absent.

The two files the 1.5.4 Cinnamon ISO puts there (`org.gnome.Evolution-alarm-notify.desktop`,
`print-applet.desktop`) are as expected, with the same checksum on both machines.

**`mintupdate.desktop` is not in step 4's expected list, but it is already in
[takeover-paths.txt](takeover-paths.txt) (line 487).** Migration `20261213170000_hide_mint_update` writes it (first
released in `ota-1.5.4.9`): a `Hidden=true` entry that hides the Update Manager tray of the `mintupdate` package. Its
checksum is the migration's `AUTOSTART_ENTRY` byte for byte. The migration has no `desktops` limit and writes the
entry into both `/etc/xdg/caramos-xfce/autostart` and `/etc/xdg/xdg-cinnamon/autostart`, so by its code every 1.x
machine of either edition on 1.5.4.9 or later has this file (seen here on the two Cinnamon machines; the Xfce VM's
`xdg-cinnamon` was not listed).

**Checksums for Task 3's adoption tables.** No path is missing from Task 3's list: takeover-paths.txt already has
`mintupdate.desktop` (line 487), the two ISO files (lines 518–519) and `xdg-cinnamon2d/autostart` (line 521). What
this check adds is the checksum each file has on real 1.x machines (owned by no package; the package that takes the
directory over adopts them by checksum, design 4.5):

| Path | sha256 | Comes from |
|---|---|---|
| `/etc/xdg/xdg-cinnamon/autostart/mintupdate.desktop` | `ee85a0d29321940112772a29fb63a91f632dc43b3f93afe8ffa8df592a5994d0` | migration 20261213170000 (1.5.4.9+) |
| `/etc/xdg/xdg-cinnamon/autostart/org.gnome.Evolution-alarm-notify.desktop` | `0fd587fd07d2c33b93e657a4d0f810bacd019833242008b62cb0f7aa22aaeb6d` | 1.5.4 Cinnamon ISO (migration 20261010120100) |
| `/etc/xdg/xdg-cinnamon/autostart/print-applet.desktop` | `fa1847b3523ca2aa3badc5f843767d72164e591303d8622930244d618ed0710c` | 1.5.4 Cinnamon ISO (migration 20261010120100) |

Task 3 already lists the two ISO files as well; this check only confirms their checksums on both machines.

**Still to do once 1.6.0 is out:** repeat this listing on QA-C-160. Migration `20261215210000_lighten_cinnamon_session`
(on `main`, in no release up to 1.5.4.12) creates `/etc/xdg/xdg-cinnamon2d/autostart/` and writes more autostart
entries into both directories; their checksums go into the adoption tables too.

## 3. Golden trial (design 6, phase 0, item 2)

`tools/qa/qa_golden.py` (copied into each VM with `pushdeb.sh`) ran on caram1.5.4n and caramxfce1.5.4c, one account
(`caram`) each. Times are UTC on 2026-12-20.

| Step | Cinnamon (caram1.5.4n) | Xfce (caramxfce1.5.4c) |
|---|---|---|
| capture `base-1`, then `base-2` with no change | 08:50:21, 08:50:36 | 08:52:05, 08:52:11 |
| `diff base-1 base-2` | **no difference** (exit 0) | **no difference** (exit 0) |
| change as the user | `gsettings set org.cinnamon.desktop.interface clock-show-date false` | `xfconf-query -c xsettings -p /Net/ThemeName -s Adwaita` |
| change as root | `touch /etc/apt/apt.conf.d/99qa` | `touch /etc/apt/apt.conf.d/99qa` |
| capture `changed` | 08:51:21 | 08:52:34 |
| `diff base-1 changed` | 3 differences (below), exit 1 | **exactly the 2 changes**, exit 1 |
| capture `changed-later`, diff with `changed` | 08:57:30: no difference | 08:57:27: no difference |

Cinnamon, `diff base-1 changed`:

```
dconf:caram  /org/cinnamon/desktop/interface/clock-show-date   true -> false
dconf:caram  /org/gnome/desktop/interface/clock-show-date      true -> false
files        /etc/apt/apt.conf.d/99qa                          (absent) -> e3b0c442...b855  0644  root:root
```

Xfce, `diff base-1 changed`:

```
files         /etc/apt/apt.conf.d/99qa     (absent) -> e3b0c442...b855  0644  root:root
xfconf:caram  /xsettings/Net/ThemeName     caramos-look-b -> Adwaita
```

Notes on the trial:

- **The plan's Cinnamon change was a no-op.** On 1.5.4.12 the account already has `clock-show-date=true` in its
  dconf (`/org/cinnamon/...` and `/org/gnome/...`), so `gsettings set ... true` changed nothing and the diff showed only
  the file (capture `changed-true-noop`, kept out of this table). The trial used `false` instead.
- **One user change, two dconf keys.** Within the 3 seconds before the capture, the running Cinnamon session copied
  the new value to `/org/gnome/desktop/interface/clock-show-date`. This is the change itself, not noise, so the allow
  file does not cover it. A test that changes a Cinnamon setting should expect its GNOME twin to follow.
- **Allow list: empty.** No volatile key showed up in either pair of identical captures, so
  [`qa-runs/golden-trial/allow.txt`](../qa-runs/golden-trial/allow.txt) holds only a header saying so. The pairs were
  6–15 seconds and about 5–6 minutes apart with the VM idle; a longer gap, a reboot or an OTA run may still bring volatile
  keys, which the first real comparison adds with their reasons.
- **xfconf arrays are invisible.** `xfconf-query -c <channel> -lv` prints `<<UNSUPPORTED>>` for every array property.
  On the Xfce VM that is 13 properties in 3 channels: `xfce4-panel` (7: `/panels`, `/panels/panel-1/plugin-ids`,
  `/panels/panel-2/plugin-ids`, `/panels/panel-2/background-rgba`, `/plugins/plugin-3/known-items`,
  `/plugins/plugin-3/known-legacy-items`, `/plugins/plugin-6/items`), `xfce4-session` (5, the `Failsafe` client
  commands) and `xfce4-notifyd` (1, `/applications/known_applications`), so the trial captures could not see a
  changed panel layout or plugin order. Fixed in `qa_golden.py` by "[build] qa-golden reads xfconf arrays and keeps
  the reason of a failed command": it reads each array with `xfconf-query -c <channel> -p <property>` and records its
  items in order as a JSON list.
- **No EFI data on these VMs.** Both boot by BIOS, so `boot.txt` holds an `!error efibootmgr exited 2: ...` line (the
  same line in every capture) and only the `grub.cfg` entries are compared. The trial captures kept only the second
  line of efibootmgr's message, `error trace:`. Fixed in `qa_golden.py` by the same commit, "[build] qa-golden reads
  xfconf arrays and keeps the reason of a failed command": the line now holds the whole stderr,
  `EFI variables are not supported on this system. | error trace:`.
- Size of one capture: Cinnamon 1989 packages, 4767 system files, 285 dconf lines; Xfce 2251 packages, 3629 system
  files, 119 dconf lines and 14 xfconf channels. No `/etc/shadow`, `/etc/gshadow`, `/etc/machine-id`, ssh host key or
  `NetworkManager/system-connections` path is in either `files.tsv`.

## 4. Field version spread (design 6, phase 0, item 3)

From the daily-active table of `caramos-dong-hanh`, the last complete UTC day before the query (run on 2026-12-20 at
about 08:55 UTC, so the day is most likely 2026-12-19; the query does not print it). Machine ids change every day, so
this is one day, never a sum of days.

```
npx wrangler d1 execute caramos-dong-hanh --remote --command "SELECT version, edition, COUNT(*) AS machines FROM active_machines WHERE day = (SELECT MAX(day) FROM active_machines WHERE day < (SELECT MAX(day) FROM active_machines)) GROUP BY version, edition ORDER BY machines DESC"
```

| Version | Cinnamon | Xfce | Machines | Share |
|---|---|---|---|---|
| 1.5.4.12 | 202 | 26 | 228 | 85.4% |
| 1.5.4.11 | 3 | | 3 | 1.1% |
| 1.5.4.9 | 1 | | 1 | 0.4% |
| 1.5.4.7 | 6 | | 6 | 2.2% |
| 1.5.4.5 | 1 | | 1 | 0.4% |
| 1.5.4.4 | 1 | | 1 | 0.4% |
| 1.5.4 | 9 | 1 | 10 | 3.7% |
| 1.5.2.7 | 1 | | 1 | 0.4% |
| 1.5.2 | 8 | 1 | 9 | 3.4% |
| 1.4.0 | 1 | | 1 | 0.4% |
| 1.0.12 | 6 | | 6 | 2.2% |
| **Total** | **239** | **28** | **267** | |

By line:

| Line | Machines | Share | Note |
|---|---|---|---|
| 1.0.x | 6 | 2.2% | all on 1.0.12: the A1 chain from QA-C-1012 covers real machines |
| 1.3.x | 0 | 0% | none that day; QA-C-133 stays in the A1 matrix as the other stuck-machine case (qa.md 2.1) |
| 1.4.x | 1 | 0.4% | 1.4.0 |
| 1.5.0, 1.5.1, 1.5.3 (all builds) | 0 | 0% | |
| 1.5.2 (1.5.2, 1.5.2.7) | 10 | 3.7% | |
| 1.5.4 (1.5.4 to 1.5.4.12) | 250 | 93.6% | 228 of them (85.4% of all) on the newest, 1.5.4.12 |
| all 1.5.x | 260 | 97.4% | |

Edition split: Cinnamon 239 (89.5%), Xfce 28 (10.5%).

For A1 this means 7 machines (2.6%) still run a version older than 1.5, and 32 machines (12.0%) run some 1.5.x that
is not the newest; every one of them reaches 1.7.0 through the old migration chain first (design 6, phase 4a).

## Results

- **XDG check: pass** in both sessions; `caramos-settings-cinnamon` keeps the design 4.1 plan (files in both the
  `cinnamon` and the `cinnamon2d` directories).
- **Session directories:** `/etc/xdg/xdg-cinnamon/autostart/` is a real directory with the two ISO files plus
  `mintupdate.desktop` (migration 20261213170000) on both 1.5.4.12 machines; the other three paths are absent. No
  path is missing from Task 3's list; this adds the checksum of `mintupdate.desktop`. Repeat on QA-C-160 after 1.6.0.
- **Golden trial: clean** on both editions with an empty allow list. The xfconf arrays it could not see are read
  since the qa-golden fix above; captures made before it cannot be compared with newer ones
  ([phase-2-notes.md](phase-2-notes.md)).
- **Field:** 267 machines on the day; 97.4% on 1.5.x, 2.2% on 1.0.12, none on 1.3.x.
