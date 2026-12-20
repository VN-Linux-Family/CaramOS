# qa-golden: capture and compare a machine's state

`qa_golden.py` records what a CaramOS machine looks like (packages, system files, identity, services, boot
entries, every account's settings) and compares two such records. Release 1.7.0 uses it to show that a machine
built from packages ends up like today's (docs/caramos-1.7-packages/qa.md, section 3.1). It runs in test VMs
only, never on users' machines.

Python 3.12, standard library only. Comparing screenshots needs PIL (`python3-pil`); without it, two different
screenshots are reported as different bytes with no pixel ratio.

## Tests

```bash
python3 -m unittest discover -s tools/qa/tests -t tools/qa -v
```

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
| `files.tsv` | `path<TAB>sha256<TAB>mode<TAB>owner:group` (`-> target` instead of the hash for a symlink) for every file in `/etc`, `/usr/share/caramos*`, `/usr/share/glib-2.0/schemas/*.override`, `/usr/share/cinnamon`, `/usr/share/linuxmint/adjustments`, `/usr/share/applications`, `/usr/local/share/applications` |
| `identity/<path>` | `/etc/os-release`, `/usr/lib/os-release`, `/etc/lsb-release`, `/etc/linuxmint/info`, `/etc/caramos-release`, `/etc/issue`, `/etc/issue.net`, `/etc/default/grub`, `/etc/default/grub.d/*` |
| `services.txt`, `user-units.txt` | `systemctl list-unit-files --state=enabled`, the same with `--global` |
| `boot.txt` | `efibootmgr -v`, `os-prober`, the `menuentry`/`submenu` lines of `/boot/grub/grub.cfg` |
| `users/<name>/dconf.ini` | `dconf dump /`, sections and keys sorted |
| `users/<name>/xfconf/<channel>.txt` | `xfconf-query -c <channel> -lv` for every channel, one `property<TAB>value` line each; an array (which `-lv` shows as `<<UNSUPPORTED>>`) is read with `xfconf-query -c <channel> -p <property>` and recorded as a JSON list (ASCII, `\uXXXX` escapes) of its items in order, e.g. `["1", "100", "3"]`, or `!error ...` when that read fails; nothing when `/usr/bin/xfconf-query` is absent (Cinnamon); `!channels.txt` with the error when `xfconf-query -l` fails |
| `users/<name>/files.tsv` | `~/.config/mimeapps.list`, `~/.config/autostart/`, `~/.config/fcitx5/profile`, `~/.config/cinnamon/spices/`, `~/.config/xfce4/panel/` |
| `users/<name>/stamp.txt` | `~/.local/state/caramos/user-steps`, or `absent` |
| `meta.json` | name, time, root, accounts; never compared |
| `shots/*.png` | screenshots taken from the host (step 3) |

Autostart files are covered by `files.tsv` (`/etc/xdg/autostart`) and each account's `files.tsv`.

Secrets are never read: `/etc/shadow`, `/etc/gshadow` (and their `-` backups), `/etc/machine-id`,
`/etc/ssh/ssh_host_*` and `/etc/NetworkManager/system-connections/` are skipped. A command that fails leaves one
`!error ...` line in its file, so a missing tool (`efibootmgr` on a BIOS VM) shows up instead of stopping the
capture. The line holds the command's whole stderr, joined by ` | ` and cut at 300 characters. The command's own
lines come first, then the lines of the private D-Bus session (`dbus-daemon: ...`, `xfconfd: ...`, without pids
and times). The bus messages of every run that went well (service activated, xfconfd exiting) are left out, unless
nothing else is there. Every list is sorted, so two captures of an unchanged VM are identical except `meta.json`.

Captures made before qa-golden read xfconf arrays hold `<<UNSUPPORTED>>` for every array and only the last
stderr line in `!error` lines. Comparing such a capture with a newer one is not supported: capture both sides
with the same `qa_golden.py`.

## 3. Screenshots

Take them from the host 30 seconds after login, at 1366x768 and at 1920x1080:

```bash
/home/dungleviet/caramos-dev/vm154n.sh shot 1366x768            # Cinnamon VM caram1.5.4n
/home/dungleviet/caramos-dev/vm154x.sh <domain> shot 1366x768   # Xfce VM
```

They land in `/home/dungleviet/caramos-dev/vm154n/` (or `vm154x/<domain>/`) as `<HHMMSS>-1366x768.png`. Copy
them to `captures/NAME/shots/` as `1366x768.png` and `1920x1080.png`: `diff` pairs screenshots by file name. A
pair counts as different when more than 0.5% of the pixels differ; look at those pictures yourself.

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

Exit 0 when every difference is allowed, 1 when one is not, 2 when the allow file is bad. Each difference has a
kind and a key:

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
| `xfconf:<user>` | `/<channel><property>`, e.g. `/xfce4-panel/panels/panel-1/size` or `/xfce4-panel/panels/panel-1/plugin-ids` (an array: a reorder, an added or a removed item is one difference); `!channels` when the listing failed |
| `files:<user>` | `~/.config/...` |
| `stamp:<user>` | `~/.local/state/caramos/user-steps` |
| `shots` | file name |

### Allow file

One rule per line: an [fnmatch](https://docs.python.org/3/library/fnmatch.html) pattern on `kind:key`, then
`#` and the reason. A rule without a reason is an error (exit 2). Blank lines and lines that start with `#` are
skipped.

```
# wallpaper chosen in the test
dconf:*:/org/cinnamon/desktop/background/*  # the test picked another wallpaper
files:/etc/hostname  # each VM has its own name
packages:caramos-*  # new package versions
```

The allow file is committed with the PR. A difference people can see on screen also needs the owner's OK.

# file-owners: who owns each path in an ISO

`file_owners.py` tells, for a list of paths, which Debian package owns each one in an ISO's root file system,
whether it is a conffile and whether it is diverted (docs/caramos-1.7-packages/design.md, section 6, phase 0,
item 4). It runs on the host, without root: it copies `/casper/filesystem.squashfs` out of the ISO with `osirrox`,
lists it with `unsquashfs -lls` and extracts only `var/lib/dpkg`. Needs `xorriso` and `squashfs-tools`.

```bash
python3 -I tools/qa/file_owners.py CaramOS-1.5.4-cinnamon-amd64.iso \
    docs/caramos-1.7-packages/research/takeover-paths.txt [--work DIR] > cinnamon.tsv
```

The paths file holds one absolute path per line; `#` starts a comment. The output is a TSV:
`path kind owners conffile diverted_by`, where kind is `f`, `d`, `l` or `-` (absent), owners are comma-separated
(`-` for none) and `diverted_by` is the diverting package, `local` for `dpkg-divert --local`, or `-`. A path below a
symlinked directory is looked up where the link leads. The image (about 2.5 GB) goes to a temporary directory
that is removed at the end. With `--work DIR` it stays in DIR, with `source.json` naming the ISO (path, size,
time) once both extraction steps have finished; the next run reuses the copy only for that same ISO, and extracts
again for another ISO or after a run that was cut short. Delete DIR when done.

The list of paths the 1.7 packages take over and the results for the 1.5.4 ISOs are in
`docs/caramos-1.7-packages/research/takeover-paths.txt` and `file-owners.md`.
