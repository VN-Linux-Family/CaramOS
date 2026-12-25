# qa-golden: capture and compare a machine's state

`qa_golden.py` records what a CaramOS machine looks like (packages, system files, identity, services, boot
entries, every account's settings) and compares two such records. Release 1.7.0 uses it to show that a machine
built from packages ends up like today's (docs/caramos-1.7-packages/qa.md, section 3.1). It runs in test VMs
only, never on users' machines.

Python 3.12, standard library only. Comparing screenshots needs PIL (`python3-pil`); without it, two different
screenshots are reported as different bytes with no pixel ratio. Reading xfconf needs `busctl` (systemd).

## Tests

From the top of the repository, as the `qa-tools` job ("tools/qa tests") of `.github/workflows/pr-checks.yml` runs them.
`cinnamon_patch_check.py` imports caramos-ota's code from the repository; without `PYTHONPATH` the tests fail with an
ImportError, or test the caramos-ota installed on the machine instead.

```bash
PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages \
    python3 -m unittest discover -s tools/qa/tests -t tools/qa -v
```

`tests/test_inventory_migrations.py` is not about a tool: it fails when a caramos-ota migration has no row in section 3
of `docs/caramos-1.7-packages/research/inventory.md` (or a row has no migration), or the count in that section's heading
is wrong, so a merge of `main` that brings a new migration also brings its row.

## 1. Copy the script into the VM

```bash
/home/dungleviet/caramos-dev/pushdeb.sh <domain> "$PWD/tools/qa"
```

This puts the files in `~/deb-push/` of the VM's test user. Give an absolute path: `pushdeb.sh` changes into
`packages/caramos-ota` first. It mirrors the directory with `--delete`, so anything else in `~/deb-push/` goes.

## 2. Capture

```
qa_golden.py capture NAME --out DIR [--root /] [--users u1,u2]
```

Run as root. Without `--users`, every account with uid 1000–59999 and a home directory is captured. Each
account's commands run as that account in a private D-Bus session (`runuser -u <user> -- dbus-run-session --`),
so the account does not need to be logged in. `--root` only changes where files are read from; the commands
(`dpkg-query`, `systemctl`, ...) always describe the running system, so it is meant for tests.

`DIR/NAME/` appears only when the capture is whole. Until then its files are in `DIR/.NAME.partial/`: a capture that
fails removes that folder, and one that was killed leaves it for the next capture of the same name to remove.

Commands in a VM always go through a script file, never through the ssh command line (see
`packages/caramos-ota/VM_DEV_WORKFLOW.md`). Keep a small script outside the repository, for example
`capture.sh`:

```bash
#!/bin/bash
# capture.sh NAME: capture this VM into /var/tmp/qa-golden/NAME and send it to stdout as a tar.gz.
set -euo pipefail
sudo python3 "${HOME}/deb-push/qa_golden.py" capture "$1" --out /var/tmp/qa-golden >&2
sudo tar -C /var/tmp/qa-golden -czf - "$1"
```

Run it from the host and unpack the result there, which also copies it back:

```bash
mkdir -p captures
/home/dungleviet/caramos-dev/vm154n.sh run /path/to/capture.sh before | tar -xzf - -C captures
```

(`vm154x.sh <domain> run ...` for the Xfce VM; both pass `run` to `packages/caramos-ota/tools/vm-dev.sh`.)

What `captures/NAME/` holds:

| File | Content |
| --- | --- |
| `packages.txt` | `dpkg-query -W -f '${Package} ${Version} ${Status}\n'` |
| `manual.txt`, `hold.txt` | `apt-mark showmanual`, `apt-mark showhold` |
| `diversions.txt` | `dpkg-divert --list` |
| `files.tsv` | one line per file, link and folder of the trees below: `path<TAB>content<TAB>mode<TAB>owner:group`. The content is a file's sha256, `-> target` for a symlink, `dir` for a folder, another word for the other types (`fifo`, `socket`) |
| `identity/<path>` | `/etc/os-release`, `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/linuxmint/info`, `/etc/caramos-release`, `/etc/issue`, `/etc/issue.net`, `/etc/default/grub`, `/etc/default/grub.d/*` |
| `services.txt`, `user-units.txt` | `systemctl list-unit-files --state=enabled`, the same with `--global` |
| `boot.txt` | `efibootmgr -v`, `os-prober`, the `menuentry`/`submenu` lines of `/boot/grub/grub.cfg` |
| `users/<name>/dconf.ini` | `dconf dump /`, sections and keys sorted |
| `users/<name>/xfconf/<channel>.txt` | every property of every channel that `xfconf-query -l` names, one `property<TAB>value` line each. A value is its type and the value in JSON (ASCII, `\uXXXX` escapes): `int 32`, `bool true`, `string "Default"`; an array is its items in order, `[int 1, int 100, string "3"]`. The types come from xfconfd's own D-Bus answer (`busctl --user --json=short call org.xfce.Xfconf ... GetAllProperties`), because `xfconf-query` prints none. One `!error ...` line when that call fails; nothing when `/usr/bin/xfconf-query` is absent (Cinnamon); `!channels.txt` with the error when `xfconf-query -l` fails |
| `users/<name>/files.tsv` | `~/.config/mimeapps.list`, `~/.config/autostart/`, `~/.config/fcitx5/profile`, `~/.config/cinnamon/spices/`, `~/.config/xfce4/panel/` |
| `users/<name>/stamp.txt` | `~/.local/state/caramos/user-steps`, or `absent` |
| `meta.json` | name, format, time, root, accounts; `diff` reads only the format |
| `shots/*.png` | screenshots taken from the host (step 3) |

Autostart files are covered by `files.tsv` (`/etc/xdg/autostart`) and each account's `files.tsv`.

Secrets are never read: `/etc/shadow`, `/etc/gshadow` (and their `-` backups), `/etc/machine-id`,
`/etc/ssh/ssh_host_*` and the files of `/etc/NetworkManager/system-connections/` are skipped. A command that fails
leaves one `!error ...` line in its file, so a missing tool (`efibootmgr` on a BIOS VM) shows up instead of stopping
the capture. The line holds the command's whole stderr, joined by ` | ` and cut at 300 characters. The command's own
lines come first, then the lines of the private D-Bus session (`dbus-daemon: ...`, `xfconfd: ...`). The bus messages
of every run that went well (service activated, xfconfd exiting) are left out, unless nothing else is there. The pid
and the time that GLib and dbus-daemon put in front of a message are removed; the message is kept as it is. A file or
a folder that cannot be read has `!error <reason>` as its content in `files.tsv`, under `identity/` and in `stamp.txt`.
In `boot.txt`, the UUIDs of the GRUB menu, which are every machine's own, are `<uuid1>`, `<uuid2>` in the order of the
menu. Every list is sorted, so two captures of an unchanged VM are identical except `meta.json`.

**The trees of `files.tsv`.** They are `SYSTEM_TREES` and `DIGESTED_TREES` in `qa_golden.py`: `/etc`, `/usr/local`, and
the folders and files under `/usr`, `/boot` and `/var/lib/lightdm` where CaramOS writes. They cover every path the 1.7
packages take over: `tests/test_qa_golden.py` captures a root made of
`docs/caramos-1.7-packages/research/takeover-paths.txt` and fails when a path is missing from the capture, so a path
added to that list needs a tree here (and in qa.md 3.1).

- The four icon themes that the ISO build fetches (`Tela-circle`, `-light`, `-dark`, `Cinnamon-Delight-Icons`) hold
  about 55,000 files and links. Each of their folders has one line, `dir <sha256> of <n> entries`, with a digest of the
  name, content, mode and owner of its entries. A change shows as a difference of the folder it is in. The names CaramOS
  writes there (`caramos*`, `start-here*`, `linuxmint-logo-ring-symbolic*`, `fcitx-lotus*`) and `icon-theme.cache`,
  which each machine makes, have a line of their own and are not in the digest.
- In `/usr/share/icons/hicolor`, where every app puts its icons, only the names CaramOS writes are captured.
- Of `/var/lib/lightdm` only the greeter's CSS folder: the rest holds an X cookie.

On the 1.5.4 ISOs, `files.tsv` is about 9,500 lines, 1.1 MB (Cinnamon) and 8,300 lines, 1.0 MB (Xfce).

**Format.** `meta.json` holds the format's number, `CAPTURE_FORMAT` in `qa_golden.py`, now 2 (22/12/2026). It goes up
when the same state is written in another way. `diff` compares only captures of its own format and refuses any other,
also when both sides have the same one: format 1, the captures without a number, hides folders, value types and
unreadable folders on both sides. Capture both sides with the same `qa_golden.py`.

## 3. Screenshots

Take them from the host 30 seconds after login, at 1366x768 and at 1920x1080. `vm154n.sh shot <label>` (or
`vm154x.sh <domain> shot <label>`) only puts the label in the file name: it does not change the screen's size. Set the
mode first, inside the VM, through a script that runs `xrandr` as the logged-in user. Keep it outside the
repository, for example `set-mode.sh`:

```bash
#!/bin/bash
# set-mode.sh WxH: set the screen of this user's graphical session to WxH (e.g. 1920x1080).
set -euo pipefail
mode=$1
pid=$(pgrep -u "$(id -u)" -x 'cinnamon|xfce4-session' | head -n 1)
[ -n "${pid}" ] || { echo "no Cinnamon or Xfce session of $(id -un)" >&2; exit 1; }
# The session's own DISPLAY and XAUTHORITY: this script does not run inside the session.
while IFS= read -r -d '' entry; do
  case "${entry}" in DISPLAY=* | XAUTHORITY=*) export "${entry}" ;; esac
done < "/proc/${pid}/environ"
output=$(xrandr | awk '/ connected/ {print $1; exit}')
if ! xrandr | grep -qE "^ +${mode} "; then
  # The virtual screen does not offer that mode yet: add it from its CVT timings.
  command -v cvt > /dev/null || { echo "no ${mode} mode, and no cvt to make one" >&2; exit 1; }
  timings=$(cvt "${mode%x*}" "${mode#*x}" 60 | sed -n 's/^Modeline "[^"]*" *//p')
  xrandr --newmode "${mode}" ${timings}
  xrandr --addmode "${output}" "${mode}"
fi
xrandr --output "${output}" --mode "${mode}"
xrandr | grep '\*'
```

Then, for each size, from the host:

```bash
/home/dungleviet/caramos-dev/vm154n.sh run /path/to/set-mode.sh 1366x768
sleep 5                                                         # let the panel and the desktop settle
/home/dungleviet/caramos-dev/vm154n.sh shot 1366x768            # Cinnamon VM caram1.5.4n
/home/dungleviet/caramos-dev/vm154x.sh <domain> run /path/to/set-mode.sh 1920x1080
sleep 5
/home/dungleviet/caramos-dev/vm154x.sh <domain> shot 1920x1080  # Xfce VM
```

`run` must run the script as the account that is logged in on screen, which is the test user that `vm154n.sh` uses.
The shots land in `/home/dungleviet/caramos-dev/vm154n/` (or `vm154x/<domain>/`) as `<HHMMSS>-1366x768.png`. Copy
them to `captures/NAME/shots/` as `1366x768.png` and `1920x1080.png`: `diff` pairs screenshots by file name, and
reports a `shot-size` difference when a shot named `<width>x<height>.png` is another size, so a shot taken without
setting the mode does not pass for the other size. A pair counts as different when more than 0.5% of the pixels
differ; look at those pictures yourself. A picture that cannot be decoded (cut short, empty) is a `shots` difference
that says which side is broken and why.

## 4. RAM and boot time

These change from boot to boot, so they are measured and written in the PR or the test report, not captured:

- **RAM:** `MemTotal − MemAvailable` from `/proc/meminfo`, 60 seconds after login, on identical VMs:
  `awk '/^MemTotal/{t=$2} /^MemAvailable/{a=$2} END{print int((t-a)/1024) " MiB"}' /proc/meminfo`
- **Boot time:** `systemd-analyze`, and the moment the desktop appears (for example the monotonic time of the
  session's first `cinnamon` or `xfce4-panel` line in `journalctl -b -o short-monotonic`).

Run these through a script with `vm154n.sh run` too.

## 5. Compare

```
qa_golden.py diff A B [--allow FILE]
```

Exit 0 when every difference is allowed, 1 when one is not, 2 when the allow file is bad, a capture is of another
format than the script's, or one is not a whole capture (no `meta.json`). The first two lines say how many records,
accounts and screenshots each capture holds: a side without any account or screenshot was not compared there. Each
difference has a kind and a key:

| Kind | Key |
| --- | --- |
| `packages` | package name |
| `manual`, `hold` | package name |
| `diversions` | diverted path |
| `files` | absolute path |
| `identity` | absolute path |
| `services`, `user-units` | unit name |
| `boot` | `efibootmgr -v`, `os-prober` or `grub.cfg menuentry` |
| `dconf:<user>` | `/org/cinnamon/desktop/background/picture-uri` |
| `xfconf:<user>` | `/<channel><property>`, e.g. `/xfce4-panel/panels/panel-1/size` or `/xfce4-panel/panels/panel-1/plugin-ids` (an array: a reorder, an added item, a removed one or a changed type is one difference); `/<channel>` when the channel could not be read; `!channels` when the listing failed |
| `files:<user>` | `~/.config/...` |
| `stamp:<user>` | `~/.local/state/caramos/user-steps` |
| `not-captured` | `<kind>:<key>` of something that one side or both could not read (`!error ...`) |
| `shots` | file name |
| `shot-size` | file name `<width>x<height>.png`; the values are each side's real pixel size |

**`not-captured`** is a difference even when both captures failed in the same way: they are equal, but nothing was
compared. A rule for the thing itself does not cover it, it needs a rule of its own that says why this machine cannot
have it, such as `efibootmgr` on a BIOS VM below. On the first capture of a VM, expect no `not-captured` in
`xfconf:<user>`.

**`/org/cinnamon/enabled-applets`** is compared without the position field of each applet: Cinnamon counts the places
of a zone again without gaps (`panel1:right:3:notifications@cinnamon.org:5` becomes `panel1:right:1:...`), which changes
nothing on the panel. A lost or added applet, another order, zone or instance number is still a difference, shown with
both whole values. Do not write a rule for this key: it would allow a panel that lost its applets.

**A folder digest that differs** (`dir <sha256> of <n> entries`) does not say which file changed, and a rule for the
folder allows every change in it. Before writing one, run `diff -r` on that folder from both ISOs, and put the names of
the files that differ into the rule's reason.

**`boot:efibootmgr -v`** always differs between two UEFI machines, because it prints each disk's partition GUID. It is
one record, so the rule that allows it also covers an entry that was renamed, added or lost: read both outputs by eye.

### Allow file

One rule per line: an [fnmatch](https://docs.python.org/3/library/fnmatch.html) pattern on `kind:key`, then
`#` and the reason. A rule without a reason is an error (exit 2). Blank lines and lines that start with `#` are
skipped.

```
# wallpaper chosen in the test
dconf:*:/org/cinnamon/desktop/background/*  # the test picked another wallpaper
files:/etc/hostname  # each VM has its own name
packages:caramos-*  # new package versions
not-captured:boot:efibootmgr -v  # BIOS VMs: no EFI variables to read
```

The allow file is committed with the PR. A difference people can see on screen also needs the owner's OK.

# The three daily checks and the two series

`cinnamon_patch_check.py`, `rebuild_alerts.py` and `original_copies_check.py` look at one Mint each time: `--dist zena`
(Mint 22, on Ubuntu noble; the default) or `--dist adrien` (Mint 27, on resolute). The names come from caramos-ota's
`caramos_ota/series.py`. With `adrien` each reads what the packages for resolute carry: the files of
`packages/caramos-desktop` with those of its `series/resolute/` over them (`tools/series.py` there), and for a rebuilt
package `packages/<name>/series/resolute/recipe.mk`. The workflows run both one after the other into one report.

# cinnamon-patch-check: CaramOS's Cinnamon changes against Mint's newest Cinnamon

`cinnamon_patch_check.py` downloads the newest `cinnamon-common`, `cinnamon-screensaver`, `nemo-data` and `mintreport` of a Mint dist, for
`adrien` also the programs that only Mint 27 has and that we patch (`MINT_27`: `mintsysadm`, `unfold`, ...), unpacks them
and checks four things on their files, so that a change that no longer fits shows up, as an issue from the daily
run, before users' machines lose it (CIN-01, TC-CIN-01). It needs the network.

- **The patch files** of `packages/caramos-desktop/patches/<name>/<series>/<file name>.patch`, which the packages
  `caramos-settings-cinnamon` and, for `mintreport`, `caramos-settings-common` apply after every update of Mint's
  package and leave out when they no longer fit (design 4.4). They are applied exactly as the packages apply them:
  `patch --batch --forward --fuzz=0 --silent --reject-file=- --output=<tmp>` on a temporary copy, only exit status 0
  counting, the series chosen by the owner's version (its own major.minor, then the older series, newest first; newer
  series are never tried), and the files of one name together or not at all. The diffs to older forms,
  `<file name>.1x-<id>.patch`, are not checked here.
  Whose file a patch changes is what the `.patches` line in `packages/caramos-desktop/debian/<binary>.d/` says; a patch
  that no line names is an error. One on a file of a package of Ubuntu's (`NOT_MINTS`: Xfce's) gets a line
  `not checked here: <name>`; one of a package in neither table is an error, so a patch for one more program of Mint
  needs that program in `MINT_27`.
- **What calls the changed code** (`packages/caramos-desktop/patches/callers.tsv`, read by `patch_callers.py`). A patch
  that applies proves only that its lines are there. Cinnamon 6.8 kept `inputMethod.js` and gave Fcitx another class, so
  the patch of the hidden password applied and did nothing. A row names a file, an expression and everything that the
  expression finds there, in the files with the patches in: a second input method in `main.js` is a line of the report.
  A new patch needs a row when its code can become idle without the patch failing. A row can also say which variable of
  Cinnamon's the added lines ask for: `taskbar-room` needs `vertical` on 6.6 and `isVertical` on 6.8.
- **The packages of the series before**, for `adrien`. In the middle of an upgrade Mint 27's files meet our packages of
  noble, and stay with them after a cut or an upgrade without our update source. A patch of theirs that goes in has to do
  its work by the same `callers.tsv`; one that does not go in leaves Mint's file, which is no problem.
- **caramos-ota's functions** (`FUNCTIONS`), for `zena` only, as no 1.x runs on Mint 27: for the eight files that `cinnamon_patches.restore()` still changes on
  1.x machines after a Cinnamon update: each must still apply to Mint's new file, and give the same bytes as the
  patch; where the patch does more since the packages came (`FURTHER`), the same as the diff of the 1.x form next to it.
  The patches that came after 1.x (`PACKAGES_ONLY`: the password boxes of Account details and of the lock screen, in
  1.7.0.2) have no function. The two `mintreport` files have none either: the one-time migrations `v1_0_2` (the name) and `v1_0_4` (the
  logo and its background) made those changes. `FUNCTIONS` is written by hand; a test checks that it covers the files
  and migrations `restore()` covers, in the same order. The table and this comparison are deleted with
  `cinnamon_patches` when the handover has reached every machine (phase 4b); from then on only the patch files are
  checked.

It runs once a day (08:23 in Vietnam) from `.github/workflows/cinnamon-patches.yml` on `main`, which checks out
`caramos-1.7-packages`, and can be started by hand there (Run workflow). A problem opens an issue titled "Bản vá
Cinnamon không còn áp được lên Cinnamon mới của Mint", or comments on the open one when the report is new; a fetch
failure fails the run without an issue. Until owner decision 21/12 it ran on every pull request, where a Mint mirror
outage turned every pull request red. GitHub runs a schedule only from the default branch, so until 1.7.0 the workflow
lives on `main` with `ref: caramos-1.7-packages`. The first merge of `main` into `caramos-1.7-packages` (PR #276,
21/12) deleted that `ref:` in the branch's copy, so the 1.7.0 merge makes the run check `main`
(docs/caramos-1.7-packages/research/phase-2-notes.md, item 10).

```bash
PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages \
    python3 tools/qa/cinnamon_patch_check.py [--mirror http://packages.linuxmint.com] [--dist zena]
```

`python3 -I tools/qa/cinnamon_patch_check.py` works too, from a checkout: it then takes `mint_archive.py` from its own
folder and caramos-ota from that checkout, never the one a CaramOS machine has installed. `patch` must be installed.

It reads only signed data. The dist's `Release` is checked against its detached `Release.gpg` with `gpgv` and Mint's
repository key committed in `keys/linuxmint-archive.gpg` (Mint publishes no `InRelease`; `keys/README.md` gives the
key's fingerprint and how it was checked), each `Packages.gz` against the SHA256 and size in `Release`, and each `.deb`
against the SHA256 in `Packages`. A good run prints `Release signed by <fingerprint>` first, and last
`12 patched files apply to cinnamon-common <v>, cinnamon-screensaver <v>, nemo-data <v>, mintreport <v>; 8 equal
caramos-ota's changes`.

Exit 0 when all of that holds. Exit 1 with one line per problem, and a count at the end:

| Line | Means | What to do |
| --- | --- | --- |
| `<name>: <path>` | the patch does not apply to Mint's new file; every file of the group is named. Machines on the packages use Mint's files, without the change | a patch for the new series, see below |
| `<name>: <path>: <A> is wanted, not <B>` | the patch applies, and what calls its code is not what it was | look whether the change still does its work on that version; then a patch for the new series, or a new row in `callers.tsv` |
| `with noble's packages: <the line above>` | the same on a computer whose packages of ours are still those of 1.x | a patch for the new series in `patches/`, not in `series/` |
| `<name>: caramos-ota's change does not apply: <path>` | 1.x machines lose the change at their next Cinnamon update | fix the migration's function in caramos-ota |
| `<name>: the patch and caramos-ota's change differ: <path>` | both apply, but a machine on the packages and a 1.x machine end up with different files | make the two the same again |

Exit 2 with one `error: ...` line when the packages cannot be fetched or are not the signed ones: a failed or broken
download (a mirror that does not answer, a dropped connection, `IncompleteRead`, a truncated or corrupt gzip stream;
each download is tried twice), a bad or missing signature, or one by a revoked or expired key (`Release: bad signature
(signer <key id>: <gpgv status>)`, `Release: no signature`), or a hash that differs. A bug exits 2 too, with its
traceback, before anything is downloaded when the checkout's patch folder is missing or empty, has a name or
series folder without a patch, a patch whose file name is not its target's, or no patch for a file of `FUNCTIONS`: a
check that looked at nothing never passes. Files are compared as UTF-8 text, so a Mint file that is not UTF-8 is such a
traceback too, not a line of the report. Exit 2 never opens an issue. When Mint changes its repository key, every
run exits 2 naming the new key id until the new key is committed, by the chain in `keys/README.md`.

**A patch for a new Cinnamon series.** When Mint's `cinnamon-common` moves to a new major.minor (say 6.8) and a patch
no longer applies, add `patches/<name>/6.8/<file name>.patch` next to the `6.6` one, made as Task 1 of
`docs/caramos-1.7-packages/plan-phase-2d.md` made it, and its row in `series/resolute/replaces.tsv`: `diff -u` with the labels `a/<path>` and `b/<path>` from Mint's
new file to the changed one (`-U0` where the patch replaces single lines among translations). Keep the old series:
machines that still have 6.6 use it, and a machine with 6.8 tries 6.8 first, then 6.6. Until phase 4b, change
caramos-ota's function in the same PR so that both give the same file; the tests in `tests/test_cinnamon_patch_check.py`
run every patch on Mint 22.3's files in `packages/caramos-desktop/tests/data/mint-22.3`.

# rebuild-alerts: Ubuntu's and Mint's versions of the packages CaramOS rebuilds

`rebuild_alerts.py` says when Ubuntu or Mint has a version of a package CaramOS rebuilds (opensc, xfdesktop4,
xfce4-panel, Veyon; on Mint 27 also xfce4-settings and xfce4-taskmanager) that apt would take instead of CaramOS's build from the PPA (design 4.1.2). The rule follows Mint's pins
(`tools/build/official-package-repositories.pref`): Mint's `upstream`, pinned at 700, alerts as soon as it carries
one of the package's binaries, at any version, unless a pin of ours for it is higher (`caramos-xfdesktop4.pref`, for
Mint 27); Ubuntu's `noble`, `-updates`, `-security`, `-backports` and Mint's
`main`, `import`, `backport` alert on a version above the row's base. `noble-proposed` is printed on its own line,
"proposed, machines never use it", and never alerts. Which packages have a row and why:
`docs/caramos-1.7-packages/research/rebuild-alerts.md`. It needs the network; the tests do not.

For Mint 27 (`--dist adrien`) it also compares the files of Ubuntu 24.04 that `packages/caramos-canon-capt-libs` carries
(`NOBLE_DEBS` in its Makefile) with noble's versions: nobody else brings their security fixes to CaramOS 2.x.

It runs once a day (08:37 in Vietnam) from `.github/workflows/rebuild-alerts.yml` on `main`, which checks out
`caramos-1.7-packages` (the same arrangement as cinnamon-patch-check above), and can be started by hand there (Run
workflow). An alert opens an issue titled "Gói dựng lại có bản mới hơn từ Ubuntu hay Mint", or comments on the open
one when the report is new; a read failure fails the run without an issue. fcitx5 keeps its own weekly
`fcitx5-ubuntu.yml`.

```bash
python3 -I tools/qa/rebuild_alerts.py [--mirror http://packages.linuxmint.com] [--dist zena] [--probe]
```

Ubuntu comes from Launchpad's `getPublishedSources` (no login, user agent `rebuild-alerts/1`). Mint comes only from
its signed index, read by `mint_archive.py`, which cinnamon-patch-check uses too: `Release` against `Release.gpg`
with `gpgv` and `keys/linuxmint-archive.gpg`, each `Packages.gz` against `Release`. Both are parsed in memory. A row's
base is read from its Makefile (for resolute from its `recipe.mk`) at each run: `UBUNTU_VERSION`, or else the top version of the `debian/changelog` next
to it.

Exit 0 when nothing would replace a rebuild, 1 with one line per version that would, 2 with one `error: ...` line
when Launchpad or Mint cannot be read: a failed or broken download (each download is tried twice), a bad or missing
signature, a hash that differs, an answer that is not Launchpad's, or no published source at all for a row. Exit 2
never opens an issue. `--probe` prints what noble's pockets and Mint's four components carry of every package that
CaramOS rebuilds or builds itself; run it when a package is added to `packages/`, and add a row if noble or Mint
carries it.

# original-copies-check: CaramOS's reference copies against Mint's and Ubuntu's files

CaramOS puts the original of eleven files of other packages back (`/etc/issue`, `os-release`, Mint's GRUB file, the zram
settings, ...; design 4.1.1). It takes the reference copy whose md5 is the one dpkg recorded, from
`packages/caramos-desktop/payload/<package>/usr/share/caramos/originals/<release>/<path>`. Without such a copy the
machine only gets a log line and the file stays as it is. `original_copies_check.py` reads those files from the newest
packages of Mint and Ubuntu and names each one that has no copy yet (TC-ID-08). It also looks at four things CaramOS
counts on: `.bashrc` and `.profile` of bash do not hold the word `mint`, GRUB's template has the `GRUB_DISTRIBUTOR` line
that `caramos-branding` writes back, Mint's logo list has the 17 destinations that `20-caramos.overwrite` repeats, and
mint-common has `/usr/bin/mint-remove-application` with `cinnamon-remove-application` as a link to it, so that
"Uninstall" in the Start menu goes through CaramOS's check (`50-menu.replace` of `caramos-settings-common`).
It needs the network; the tests do not.

It runs once a day (08:51 in Vietnam) from `.github/workflows/original-copies.yml` on `main`, which checks out
`caramos-1.7-packages` (the same arrangement as cinnamon-patch-check above), and can be started by hand there (Run
workflow). A file without a copy opens an issue titled "Bản gốc của file Mint hoặc Ubuntu đã đổi, CaramOS cần bản tham
chiếu mới", or comments on the open one when the report is new; a read failure fails the run without an issue.

```bash
python3 -I tools/qa/original_copies_check.py [--add] [--packages DIR] [--dist zena]
```

**A new copy.** `--add` writes each file without a copy to its place, from the packages it has just checked. The folder
is the number in Mint's `os-release` (`22.3`), or the next free one of `22.3.1`, `22.3.2`, ... when that release has an
older copy of the file; `/etc/linuxmint/info`, which differs per edition, goes to `22.3-cinnamon` and `22.3-xfce`. Old
copies stay: a machine that has not taken the update still needs them. Compare the new file with the old one
(`git diff --no-index OLD NEW`) and commit it. When CaramOS moves machines to a new Mint release, which has a codename of
its own, run `--dist <codename> --add`
once; the copies for a series of its own go to `packages/caramos-desktop/series/<codename>/payload/`.

**Signatures.** Mint comes only from its signed index, read by `mint_archive.py` as for the two checks above, and each
`.deb` is checked against the SHA256 in `Packages`. Ubuntu comes through `apt-get update` and `apt-get download`, run in
an empty temporary folder with settings of their own, without root. apt checks `InRelease` against
`/usr/share/keyrings/ubuntu-archive-keyring.gpg` (package `ubuntu-keyring`) and no other key, each `Packages` against
`InRelease`, and each `.deb` against `Packages`. The machine's own lists, sources and pins are never read, so it does
not matter whether it has none or old ones. An Ubuntu package that Mint builds itself one day is read from Mint, as
machines would get it. The packages are never unpacked or run: Python's `tarfile` reads their files in memory.

**Old indexes.** Neither archive writes an expiry date into its indexes, and a mirror that stands still would say
"nothing changed" for ever. So the report starts with the date of each index (`Index: Mint zena, <date>, ...`), and one
that is too old is refused: `noble-updates` and `noble-security` after 30 days, because Ubuntu signs them again almost
every day, and Mint's after 180. Mint signed the indexes of all its supported releases in one run on both runs we could
see: on 18/12/2026, also that of `faye`, which had got nothing new since June, and on 20/06/2026. The days on which its
pool got a new `.deb` are at most 61 apart from 2019 to 22/12/2026 (11/02 to 13/04/2026), and 128 at most when only
zena's own packages count, so the limit holds without that habit too. `noble` itself is from April 2024 and never
changes. The workflow leaves the `Index:` lines out when it asks whether a report is new.

Exit 0 when every file has a copy and the others are as expected. Exit 1 with one line per file that is not,
`<package> <version> <path>: md5 <md5>, no reference copy` or another reason, then the places where `--add` would write.
Exit 2 with one `error: ...` line when a package cannot be fetched or read: a failed or broken download, a bad or missing
signature, a checksum that differs, an index that is too old, a package that is in neither archive. Exit 2 never opens an
issue. `--packages DIR` reads the `.deb` files of a folder instead of the archives.

The table of files is `COPIES`. A CaramOS package that puts back one more file (`debian/*.d/*.originals`, `*.replace`)
needs a copy and a row there; `tests/test_original_copies_check.py` checks both and holds the few files without a row,
each with its reason. The copies are other people's files: `packages/caramos-desktop/debian/copyright.d/20-originals`
names their holders and licences.

# file-owners: who owns each path in an ISO

`file_owners.py` tells, for a list of paths, which Debian package owns each one in an ISO's root file system,
whether it is a conffile and whether it is diverted (docs/caramos-1.7-packages/design.md, section 6, phase 0,
item 4). It runs on the host, without root: it copies `/casper/filesystem.squashfs` out of the ISO with `osirrox`,
lists it with `unsquashfs -lls` and extracts only `var/lib/dpkg`. Needs `xorriso` and `squashfs-tools`.

```bash
python3 -I tools/qa/file_owners.py CaramOS-1.5.4-cinnamon-amd64.iso \
    docs/caramos-1.7-packages/research/takeover-paths.txt [--work DIR] > cinnamon.tsv
```

The paths file holds one absolute path per line; `#` at the start of a line or after a blank starts a comment. The
output is a TSV:
`path kind owners conffile diverted_by`, where kind is `f`, `d`, `l` or `-` (absent), owners are comma-separated
(`-` for none) and `diverted_by` is the diverting package, `local` for `dpkg-divert --local`, or `-`. A path below a
symlinked directory is looked up where the link leads. The image (about 2.5 GB) goes to a temporary directory
that is removed at the end. With `--work DIR` it stays in DIR, with `source.json` naming the ISO (path, size,
time) once both extraction steps have finished; the next run reuses the copy only for that same ISO, and extracts
again for another ISO or after a run that was cut short. Delete DIR when done. When `osirrox` or `unsquashfs` fails,
the error shows the end of its own stderr.

The list of paths the 1.7 packages take over and the results for the 1.5.4 ISOs are in
`docs/caramos-1.7-packages/research/takeover-paths.txt` and `file-owners.md`.

# mint-meta-conflicts: does a package of ours stand against what mint-meta needs

A CaramOS machine keeps `mint-meta-cinnamon` or `mint-meta-xfce` and gets its updates from Mint, so no package of CaramOS
may `Conflicts` with, or `Breaks`, one that these need (TC-CONV-12). `mint_meta_conflicts.py` says so from the package
lists alone: no machine, no root, nothing installed.

```bash
python3 -I tools/qa/mint_meta_conflicts.py OURS... [--available FILE] [--mirror http://packages.linuxmint.com] [--dist zena]
```

OURS are `.deb` files, folders of them or `Packages` files of a repository, such as the test PPA's. By default the
other side is Mint's signed index (`mint_archive.py`), where a package of Ubuntu is a name and no more. With the answer of
`apt-cache dumpavail` on a Mint machine as `--available`, what Ubuntu's packages need is followed too (24/12/2026: 844
packages for Cinnamon, 574 for Xfce). It looks in both directions, and at names that come from `Provides`. Exit 0: nothing
stands against anything; exit 1: one line for each relation that does; exit 2: a list could not be read, or a metapackage
is not in it. The output names every `Conflicts` and `Breaks` of ours, so an answer about nothing can be told apart.
Run it again for each new test upload, and when a package gets a `Conflicts` or a `Breaks`.
