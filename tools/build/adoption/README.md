# adoption: which contents CaramOS itself ever wrote

A 1.x machine holds files that the ISO and the OTA migrations wrote in `/etc`, in `/usr/local` and into other
packages' files. The 1.7 packages may replace one only while its content is still CaramOS's own (design 4.5,
[design.md](../../../docs/caramos-1.7-packages/design.md)). This folder finds every such content: from the **seed** of
each released ISO, on which every released migration is then run again. Nothing here runs on users' machines.

| File | What it is |
|---|---|
| `iso_seed.py` | takes a seed out of an ISO, on disk or on a server; lists what CaramOS put into an image that no list names |
| `fetch_released.py` | the seeds of the older released ISOs, from a server: [The older ISOs](#the-older-isos) |
| `seed_pack.py` | the pack: `add`, `load`, `unpack`. Standard library only, and nothing else of this folder, so that it runs inside the container of the replay |
| `iso-seeds.tar.xz` | the seeds: `index.json` and `blobs/<sha256>` |
| `licences.tsv` | whose content the pack may hold, and under which licence |
| `checksum-only.tsv` | contents that CaramOS wrote and that nothing here keeps a copy of |
| `originals.tsv` | checksums of a package's own file of which nothing here may keep a copy, so that the tables can tell it from a changed one, and a copy of it in an account from CaramOS's own file |
| `holders.tsv` | the copyright and the source of each package whose files the diffs of `forms/` hold lines of |
| `ignored-paths.txt` | files that no package owns and that need no owner, each with the reason |
| `range/` | the container that reads an ISO on a web server through HTTP ranges |
| `http_range.py` | finds a file on a web server and reads parts of it, and checks every answer; the container reads through it. Standard library only |
| `releases.py`, `releases.json` | every released caramos-ota in the history of `HEAD`, with its commit |
| `replay.py`, `replay_inside.py`, `Dockerfile` | the replay: the releases over a seed, in a container |
| `explained-lines.tsv` | what migrations say that they left out, each with the reason why that is right |
| `observe.py` | what a system holds: checksums of the listed files, settings of the accounts and of the system |
| `adoption_tables.py` | the tables S3 and S4 out of the replay of every seed, and the check of the committed ones |
| `forms/` | generated: each CaramOS form of another package's file, as a diff against its original |

Needs Python 3.12, `xorriso`, `unsquashfs` 4.6 (`squashfs-tools`) and `git`; `fetch` and the replay need Docker too.

## Use

```bash
# From a local ISO. Mint's originals are mint22.3-cinnamon and mint22.3-xfce.
python3 -I tools/build/adoption/iso_seed.py add --iso CaramOS-1.5.4-xfce-amd64.iso --release 1.5.4 --edition xfce
python3 -I tools/build/adoption/iso_seed.py add --iso linuxmint-22.3-xfce-64bit.iso --release mint22.3 --edition xfce
# From a server that has <base-url>/v<V>/CaramOS-<V>-<E>-amd64.iso; without --base-url, the project's SourceForge page.
python3 -I tools/build/adoption/iso_seed.py fetch --release V --edition E [--base-url URL]
# Exit 1 and one path per line when an image holds a file that no list names.
python3 -I tools/build/adoption/iso_seed.py unlisted --iso CaramOS-1.5.4-xfce-amd64.iso --mint linuxmint-22.3-xfce-64bit.iso
```

Adding a seed again replaces it. Several `add` and `fetch` may run at the same time: each waits for the others before it
reads the pack, and holds it until the new one is in place. A new release gets its seed as soon as its ISO exists (Task
9 of [plan-phase-2b.md](../../../docs/caramos-1.7-packages/plan-phase-2b.md)). `fetch` without `--base-url` reads from
SourceForge.

`unlisted` compares the image with Mint's of the same edition. Each path it prints goes into
[takeover-paths.txt](../../../docs/caramos-1.7-packages/research/takeover-paths.txt) with what writes it, or into
`ignored-paths.txt` with the reason. A folder in the first list says nothing about the files in it, so that a new file
there still shows up; a folder in the second one covers its content, but where the ISO build downloaded it (`fetched:`),
a file with a CaramOS name in it is reported all the same. Byte code (`__pycache__`) is left out by the tool. The replay
asks `is_ignored(path, ignored, replay=True)`, for which nothing is fetched: whatever a migration changes in such a
folder is reported.

## What a seed holds

`seed_paths()` puts the list together:

- `SEED_DIRS`, whole;
- every path of `takeover-paths.txt`, a folder with all its content;
- every path of `packages/caramos-desktop/data/leftovers/*.txt`, wherever it lies. What the handover may delete needs
  its checksum, a picture's too;
- `SEED_FILES`: `caramos-theme-apply`, caramos-ota's records, and what migrations look for by a path that the next item
  does not find (the replay reported each of them);
- every absolute path that a migration, or a module next to them, writes as a string or joins from strings
  (`SHARE / "x"`). They come from **every version in the history of `HEAD`**, which is more than all releases ever had.
  So a replay does not skip a migration because the seed lacks a file. A folder that is named this way is only noted;
- not below `BULK` (icon themes, wallpapers, Plymouth, fonts, the installer's slides, Mint's own catalogs, the weather
  applet's code and icons), where dpkg overwrites whatever is there. There a path is taken only when a migration or a
  leftovers list names it, and only that path: a folder that is named there is noted, without its content.

In the index a seed (`Seed` in `seed_pack.py`) has `files` (path → `sha256`, `mode`, dpkg's `owner` and
`recorded_md5` when a package put the file there, and `text`, false for what no row can bring in: a large file, a
picture, a program), `links`, `dirs` (folders to create although nothing in them is kept) and `packages` (name →
version). A path is where the file lies: `/usr/lib/x`, also where dpkg says `/lib/x`; a diverted file counts at the name
it was moved to.

**Only a checksum** is kept of files over 1 MiB, of pictures and `.gresource`, and of programs (ELF): migrations ask
whether they are there, and never read them. The same goes for every content without a licence (below). `unpack()`
returns their names and writes a stand-in for each, the one line `caramos-seed-stand-in <sha256>` with the original's
checksum: never an empty file, because some real files are empty. A program that is already there stays, so a container
keeps its own `msgfmt` and `python3`: at a path that `unpack()` returned, a file that is no stand-in is the container's,
and nothing to record.

The same seeds give the same bytes, in whatever order they were added (with the same version of liblzma). A seed goes in
only after its extraction ended without an error and brought every file it asked for; the new pack is written next to
the old one, synced and renamed. What a killed `add` was writing (`.iso-seeds.tar.xz.*`, ignored by git) goes with the
next `add`.

## Whose content the pack holds

The repository is public, so passing a file on needs a licence that allows it. **`add` keeps a content only when
`licences.tsv` names one:** a row for the package that owns the file, or for the path when no package does. Everything
else keeps its checksum only, and `add` prints what had no row; that is how a package that only an older ISO has comes
up. Then read its copyright file, and add a row or leave it. `add` also prints **every file that only a row with a `*`
let in**, those that no other seed has first, marked `new`: nobody may have looked at them, so look at those before the
pack is committed. A row with `-` keeps a content out, also where the same bytes lie at a path that another row allows.
A content that stayed out is not in the pack, so a new row does not bring it back by itself: `add` names the seeds that
lack a content they may have now, and those have to be extracted again. So settle the rows for a set of ISOs before you
delete what was fetched.

**`checksum-only.tsv`** names contents that CaramOS itself wrote and of which the repository keeps only the checksum,
neither in the pack nor in `forms/`: Cinnamon's `calendar.js` with the lunar calendar that CaramOS had before 1.7.0. The
calculation was written anew; the source of the old one was not recorded. `add` leaves these contents out, whatever
`licences.tsv` says. When a seed has one, the replay makes it again out of git's history: `patched()` of the migration, as
the release of that row had it, on the file that dpkg records. It stops when the result has another checksum. So S3 and
the index of the forms have these contents like any other. `test_lunar_forms.py` makes all of them, and sees that the
migration and the package know them.

The contents are configuration, menu entries, settings schemas and scripts of Ubuntu's and Mint's packages under the
licence of each (full notices: `/usr/share/doc/<package>/copyright` of the version in the index), CaramOS's own files
(GPL-3+), Cinnamenu and Blur Overview (GPL-3), the texts of the weather applet (MIT), three Nemo actions (GPL-2) and the
style sheet of Cinnamon-Delight (GPL-3). No picture is in it.

## What never leaves an image

`DENIED`: the account files and their backups, the machine id, `/etc/ssh`, saved networks, Veyon's keys. They are not
filtered out of a result. `unsquashfs` is started in one function, `_unpack()`, with a list of names of files, no folder
and no pattern, and that function stops when one of them is denied. Every run also compares what came out with that
list.

The pack was read again after it was made (`CommittedPackTests` in `tools/build/tests/test_adoption_seed.py`, in every
CI run): no denied path in the index, nothing from `/home` or `/root`, and in no content a private or public ssh key, a
Wi-Fi password, a password hash, or somebody's home folder (three upstream files name an example, such as `/home/joe`).

## Reading an ISO on a server

`http_range.find()` asks for one byte first: it follows the redirects, learns the size and the marks of the file (ETag,
Last-Modified), and refuses a server without range requests, which would send the whole ISO for every read, and one that
names neither mark. A redirect may lead to any host, as mirrors need it, but never from https to http. This happens once:
`extract_remote()` gets what was found and follows no redirect any more.

In the container nbdkit's curl plugin and nbdfuse show the ISO as a file, and the same `extract()` runs on it, as your own
user. Between nbdkit and the server stands `http_range.py`. It reads each part whole before it hands a byte on, and takes
only an answer with status 206, the range that was asked for, that many bytes, and the size and the marks of the file that
was found. **This matters because nothing behind it would notice:** squashfs has no checksum over what it stores
uncompressed, nor with lz4. Two headers that contradict each other are refused too, and so is every encoding but
`chunked`. Any other answer is asked for again every 5 seconds, for 5 minutes, or after the time that a busy server names
with `Retry-After`, up to 4 minutes; an answer has one minute to be complete. When the size or a mark is another one, the server has another file there, and the read ends at once. The
reason is the last thing in the message.

The container gets `/dev/fuse`, `SYS_ADMIN` and no AppArmor profile, because Docker's refuses every mount. It ends by
itself after 90 minutes (`IMAGE_SECONDS`), whatever became of the program that started it.

`CARAMOS_RANGE_TEST=1` runs the tests of this; with `CARAMOS_RANGE_ISO=<file>` they use a real ISO:

```bash
CARAMOS_RANGE_TEST=1 CARAMOS_RANGE_ISO=$PWD/CaramOS-1.5.4-cinnamon-amd64.iso \
    python3 -B -m unittest discover -s tools/build/tests -t tools/build -p 'test_adoption*' -k remote_equals -v
```

Measured on 23/12/2026 with the 1.5.4 Cinnamon ISO and the two of 1.6.0 behind such a server on 127.0.0.1, all three at a
time: the seeds were equal to those read from the files, **37 to 41 MB** each were fetched in about 530 requests, in 19
seconds. From SourceForge, the same day, the 30 older ISOs took 3.4 GB and about three hours with four at a time: about
280 MB for each image of 1.0.x, 37 to 55 MB for each later one.

## The replay

```bash
python3 -I tools/build/adoption/replay.py --out DIR [--seed 1.5.4-xfce] [--chain each|jump] [--jobs 2]
```

A 1.x machine got its files from its ISO and from every update since. `replay.py` does the same to a seed: **`each`**
runs every later release in turn and then the caramos-ota of this checkout, **`jump`** the checkout's at once, as on a
machine that was off for a year. Mint's two originals are only looked at (`look`). `DIR` gets `<seed>-<chain>.json` and
the log of the migrations.

**It runs old code as root, so only in its container** (image `caramos-adoption-replay:<checksum of what is in it>`, so
that two checkouts never run each other's; `docker image prune --all --filter label=caramos-adoption-replay` deletes
those that no container uses, at any time but during a replay): no network, `--rm`, and of the host
nothing but the pack and the releases, read-only. The result comes back on the standard output. The container first
becomes the machine of the seed: its files, dpkg's status with the packages of the image, the account `qa` and the
greeter's `lightdm`. For what would reach outside or does not exist there (`apt-get`, `systemctl`, `update-grub` ...) it
has stubs that log the call. A release is installed by its `debian/install`, then its postinst and its own
`MigrationRunner` run. A migration that fails does not stop the others; the next release tries it again, as on a
machine.

Before every release `qa` logs in once: `caramos-theme-apply` runs at its first login, Cinnamon makes the settings files
of the applets in use, Xfce copies the default shortcuts to the account's own. An account's settings are recorded together
with those of a new account, made at that moment from the skeleton of then.

**What changed is found, not looked up.** After each migration every file of `/etc`, `/usr`, `/boot/grub` and
`/var/lib/lightdm` is compared with before. A changed path is `takeover` (in takeover-paths.txt), `package`
(caramos-ota's own), `form` (another package's file, by the seed's index) or `ignored` (in `ignored-paths.txt`).
Anything else is `unlisted`: it is printed with the migration that wrote it, and the exit status is 1. Such a path goes
into one of the two lists, as with `iso_seed.py unlisted`.

**What was left out is found in the same way.** A migration that misses a file says so in its own words, or not at all.
So every line that a migration prints, or a command in it, goes into the result, and the postinst's too. A line needs no
explanation when it ends with the path of a file that really changed, or names a command that is run. The program adds
lines of its own: `changed nothing`, for a migration that changed no watched file and nothing in the account; `exit N`, for
a command or a postinst that failed; `failed: ...`; and `read a stand-in: <path>`, because what a migration makes of a
content that the pack does not have is not what it does on a machine. **Every other line needs a row with a reason in
`explained-lines.tsv`; without one it is printed as `unexplained`, with the migration, and the exit status is 1.** Then
either the line is right on every such machine, and gets its row, or the seed has a gap: add the path to `SEED_FILES`,
and the seeds again.

A row holds only for what it cites. Its fifth column, when it has one, is a line that the same migration must have said
in the same update (`run: ...` too): a row for `changed nothing` always names the line that says why, so that it stops
covering the migration once that line is gone. Where a migration printed nothing at all and ran no command, that line is
`said nothing`. A row with the reason `done` counts only when the migration changed
something, and when its line names a path, only when that path or a file below it changed.

Exit status: **0**; **1** when a path is `unlisted` or a line `unexplained`; **2** when a tool, the pack or a container did
not work; **130** and **143** when it was stopped (Ctrl+C, `kill`): the containers at work are stopped, the waiting ones
never start, and nothing is left behind but the `.log` files of the replays that had begun.

The result, `{"schema": 1, "seed", "states": [...], "texts": {path: {sha256: text}}}`, has one state for the seed
(`"release": ""`) and one after each release (its version and commit; `"branch"` for the checkout):

| Key | What |
|---|---|
| `system` | path → sha256 of every file and link of takeover-paths.txt outside `BULK`, and of the leftovers lists wherever they lie. A link: of its target text. A stand-in: its original's. Without the installer's own files and the container's own programs |
| `settings` | `account`: what is stored in the accounts' own files. `system`: what is in force without them. Both in the form of `data/old-defaults.json`, each value as a list |
| `migrations` | id → `ok`, `failed: ...`, `skipped: ...` with the lines whose reason is not `done`, `other edition` |
| `lines` | who → line → its reason, `null` without one |
| `changed` | path → `as` (above) and `by`: migration → sha256 after it; `null` when it took the file away, `"stand-in"` when it made it from a stand-in. A content that the next migration of the same update replaced is only here |
| `unlisted` | the paths nobody knows about |

`texts` has the contents of other packages' files that a release changed, to write the diffs from. What was made from a
stand-in is in neither: its checksum would be nobody's. A result lies in a temporary folder and is never committed, so it
may have the text of a content of `checksum-only.tsv`.

What a replay does not see:

- files of the packages that a migration installs or upgrades (`apt-get` is a stub), but for the one case in `BROUGHT`
  (`replay_inside.py`): the migration that adds Show desktop to the Xfce taskbar goes on only when the plugin is there;
- a later Cinnamon under CaramOS's patches: a seed has the version of its ISO;
- what an update leaves for the next login or the next start while an account is in use, and what the migrations of 1.0.x
  change only in an open session;
- what another CaramOS package changed meanwhile, but for the one case in `BESIDE` (`replay_inside.py`): the App Center
  updates itself, and a migration copies the icon of its menu entry;
- a change of the mode or the owner alone, and what the preinst, prerm and postrm of caramos-ota do: they write nothing
  that a list names;
- 1.0.5 to 1.0.9, which are not in the history of `HEAD`. Their commits are on `origin/feature/caramos-ota` (7aad676e,
  06d5e826, d6f188e3, 7fbb39d5, 24ed6e24), and their migrations are those of 1.0.10, but that v1_0_9 restarts Fcitx in
  another way: they write the same. 1.0.5.1 and 1.0.5.2 were published too, and are in no commit. 1.0.13 and 1.0.21 are in
  the list because the changelog has them, but were never published.

The list of the releases, `releases.json`, is written by `adoption_tables.py --write` (below). `releases.py` alone prints
it, and names the tagged releases that the history of `HEAD` does not have: after a release, merge `main` first. The tag
of a rebuild of `caramos-desktop` alone, `ota-<release>-<number>` (`ota-1.7.0-2`), adds nothing to the list; any other
second tag on one version of caramos-ota stops it.

## The tables

```bash
# Bring releases.json up to date from git, replay every seed of the pack (Docker), then write the tables and the forms.
python3 -I tools/build/adoption/adoption_tables.py --write --jobs 2
# The same into a temporary folder; exit 1 with a diff when a committed file differs.
python3 -I tools/build/adoption/adoption_tables.py --check --jobs 2
# No Docker, seconds: exit 1 naming each migration, release or pack that is new or changed since the last --write.
python3 -I tools/build/adoption/adoption_tables.py --check-inputs
```

Exit status: 0; 1 when a file differs, when the inputs changed, or when the replay found a path or a line that nobody
explained (then nothing is written); 2 when something did not work; 130 and 143 when it was stopped. The workflow
`adoption-tables.yml` runs `--check` and the tests of this folder on every pull request that touches caramos-ota (but its
tests), the data of caramos-desktop, this folder or what it reads.

| File | What it holds |
|---|---|
| `packages/caramos-desktop/data/known-checksums.tsv` (S3) | `<path>\t<sha256>\t<sources>`: every content that a released ISO or a released update put at a path of takeover-paths.txt outside `BULK`, or of the leftovers lists. A link: of its target text |
| `packages/caramos-desktop/data/old-defaults.json` (S4) | every setting value that CaramOS set: in the accounts' own files and in force on the system |
| `packages/caramos-desktop/data/adoption-inputs.json` | the checksums of the migrations, the number of caramos-ota, the releases and the pack that the tables were written from |
| `tools/build/adoption/forms/` | `<path, with / as __>/<sha256[:8]>.patch`: a CaramOS form of another package's file as a diff against that package's original, but for those of `checksum-only.tsv`; `index.tsv` lists them, `README.md` says whose files and under which licence (from `holders.tsv` and `licences.tsv`) |
| `tools/build/adoption/releases.json` | the releases in the history of `HEAD`, from git |

What goes into S3:

- the contents of each state of the replay: what the seed held, and what each migration wrote (`changed[...].by`, not
  only the end state: a content that the next migration replaced is a default all the same);
- with its sources, sorted: `iso:<release>-<edition>` for what a seed held, `ota:<release>` for what an update wrote, and
  `ota:<version>+` for what the caramos-ota of the branch writes (its changelog version, not yet released);
- never a package's own original (its md5 in dpkg's list), nor a link that Mint's image has the same, never what a
  migration made from a stand-in, and a picture only when its bytes are in a seed or in a release's tree.

What goes into S4 is what CaramOS set, never what is only Mint's own. Mint's own is every value that one of Mint's two
images has: S4 names no edition, and Mint's Xfce image has no Nemo and no Cinnamon to compare with.

- A system value, when Mint does not have it.
- An account value, when Mint does not have it, or when CaramOS wrote it: then it stays also where it equals Mint's, as
  `button-layout` does. How the generator knows that CaramOS wrote it:
  - `dconf`, `xfconf`: always. A new account of Mint's has none of its own; what is stored there, `caramos-theme-apply`
    or a migration wrote;
  - `spices` and the Xfce channel `xfce4-keyboard-shortcuts`, which Cinnamon and Xfce write themselves at the first
    login: only when a migration changed it (the state before had the key with another value);
  - `files` and `ini`: when a migration wrote it (the state before did not have it), or the build of the ISO did: the
    file is in an overlay at the release's tag, or a hook there names it. So `.bashrc` and Mint's own skeleton files are
    not in S4.
- Never a file of an account that a person's click makes byte for byte, even where an ISO had it: a copy of a package's
  own file, which "Add to desktop" makes of a launcher (the md5 that dpkg records decides, in any seed; CaramOS's own
  packages do not count), and what `MADE_BY_A_CLICK` in `adoption_tables.py` names. For that reason the launchers of
  Chrome, WPS and the Software Manager, which the ISOs of 1.0.x put on the desktop, and CopyQ's entry switched on are not
  in S4.

**What S4 cannot tell.** `session.follow_*()` resets or replaces whatever is listed. A person can have chosen the same.

- **No step may follow these** (`test_adoption_tables.py` fails when one names them, and when a second switch gets both of
  its positions listed):
  - dconf `/org/nemo/desktop/trash-icon-visible`: CaramOS hid the Trash up to 1.5.0 and shows it since, so both `true` and
    `false` are listed, and following it would always reset it. `false` is also what a person has who switched the Trash
    off in Desktop settings;
  - files `.config/autostart/*`: the ISOs had Flameshot switched on, and updates switched it off. Startup Applications
    switches it on again with the bytes of a form that is listed (`f0c60866…`).
- **Look twice before a step follows these:** they are common choices, or a program's own default that it writes back with
  its other settings.
  - dconf: `/org/cinnamon/panels-height` `['1:32']`; `/org/cinnamon/desktop/screensaver/lock-delay` `uint32 300`;
    `/org/cinnamon/desktop/keybindings/custom-list` `['custom0', 'custom1']`, which anybody with two shortcuts has;
    `custom1/command` `'flameshot gui'`; and Cinnamon's own defaults `/org/cinnamon/panels-enabled` `['1:0:bottom']` and
    `/org/cinnamon/panels-autohide` `['1:false']`;
  - xfconf: `/commands/custom/Print` `flameshot gui`; `/plugins/plugin-4` `clock` with `mode` `2`;
  - spices: Cinnamenu's own defaults, `wikipedia-language` `"en"` and `enable-wikipedia-search` `false`.

Nothing in these files comes from an installed machine: only from the seeds of released ISOs and from the released
migrations run over them. A new number of caramos-ota, a new release, a new or changed migration or a new seed makes
`--check-inputs` fail until someone runs `--write` and commits the result; that one command is enough for each of them.
A release therefore needs it twice: after the commit with the number, in the same pull request, and after its tag.

The leftovers lists (`data/leftovers/`, phase 2d Task 12) may name a file only when it has a row in S3 (a folder ends
in `/`), and never the boot settings of the machine, a path named in `debian/*.d/`, a file that caramos-ota ships, or one
that a package of caramos-desktop ships which both editions install (`test_adoption_tables.py`, `LeftoverTests`). A path
in a list without a row is a gap of the generator: give the path its row, never take it out of the list for that reason.

## The seeds in the pack

| Seed | Files | of them owned by a package | with their content | Links | Packages | Source |
|---|---|---|---|---|---|---|
| `1.0.1-cinnamon` | 1,332 | 830 | 1,088 | 139 | 2,103 | SourceForge |
| `1.0.10-cinnamon` | 1,341 | 835 | 1,097 | 140 | 2,105 | SourceForge |
| `1.0.11-cinnamon` | 1,341 | 835 | 1,097 | 140 | 2,105 | SourceForge |
| `1.0.12-cinnamon` | 1,343 | 835 | 1,099 | 141 | 2,105 | SourceForge |
| `1.0.16-cinnamon` | 1,350 | 836 | 1,104 | 141 | 2,105 | SourceForge |
| `1.0.18-cinnamon` | 1,351 | 836 | 1,105 | 138 | 2,104 | SourceForge |
| `1.0.19-cinnamon` | 1,354 | 836 | 1,107 | 138 | 2,104 | SourceForge |
| `1.0.20-cinnamon` | 1,354 | 836 | 1,107 | 138 | 2,104 | SourceForge |
| `1.3.0-cinnamon` | 1,354 | 837 | 1,108 | 134 | 2,052 | SourceForge |
| `1.3.1-cinnamon` | 1,463 | 837 | 1,217 | 134 | 2,052 | SourceForge |
| `1.3.2-cinnamon` | 1,463 | 837 | 1,217 | 134 | 2,052 | SourceForge |
| `1.3.3-cinnamon` | 1,463 | 837 | 1,217 | 134 | 2,052 | SourceForge |
| `1.3.4-cinnamon` | 1,446 | 837 | 1,202 | 133 | 2,052 | SourceForge |
| `1.3.5-cinnamon` | 1,446 | 837 | 1,202 | 133 | 2,052 | SourceForge |
| `1.3.6-cinnamon` | 1,446 | 837 | 1,202 | 133 | 2,052 | SourceForge |
| `1.3.7-cinnamon` | 1,446 | 837 | 1,202 | 133 | 2,052 | SourceForge |
| `1.3.8-cinnamon` | 1,446 | 837 | 1,202 | 133 | 2,052 | SourceForge |
| `1.3.9-cinnamon` | 1,447 | 837 | 1,203 | 133 | 2,053 | SourceForge |
| `1.3.10-cinnamon` | 1,447 | 837 | 1,203 | 133 | 2,053 | SourceForge |
| `1.3.11-cinnamon` | 1,480 | 840 | 1,235 | 135 | 2,054 | SourceForge |
| `1.4.0-cinnamon` | 1,488 | 848 | 1,243 | 136 | 2,054 | SourceForge |
| `1.4.0-xfce` | 1,202 | 852 | 998 | 126 | 2,028 | SourceForge |
| `1.5.0-cinnamon` | 1,494 | 853 | 1,249 | 137 | 2,081 | SourceForge |
| `1.5.0-xfce` | 1,208 | 857 | 1,004 | 127 | 2,057 | SourceForge |
| `1.5.1-cinnamon` | 1,499 | 857 | 1,254 | 137 | 2,082 | SourceForge |
| `1.5.1-xfce` | 1,214 | 862 | 1,010 | 127 | 2,058 | SourceForge |
| `1.5.2-cinnamon` | 1,505 | 862 | 1,260 | 138 | 2,082 | SourceForge |
| `1.5.2-xfce` | 1,220 | 867 | 1,016 | 128 | 2,058 | SourceForge |
| `1.5.3.1-cinnamon` | 1,508 | 864 | 1,263 | 140 | 2,066 | SourceForge |
| `1.5.3.1-xfce` | 1,223 | 869 | 1,019 | 131 | 2,042 | SourceForge |
| `1.5.4-cinnamon` | 1,508 | 864 | 1,263 | 142 | 2,066 | local ISO |
| `1.5.4-xfce` | 1,223 | 869 | 1,019 | 133 | 2,042 | local ISO |
| `1.6.0-cinnamon` | 1,552 | 888 | 1,307 | 144 | 2,066 | local ISO |
| `1.6.0-xfce` | 1,273 | 902 | 1,069 | 136 | 2,045 | local ISO |
| `mint22.3-cinnamon` | 837 | 820 | 772 | 124 | 2,005 | local ISO |
| `mint22.3-xfce` | 821 | 805 | 778 | 121 | 1,965 | local ISO |

2,624,472 bytes for the 36: 34 images of CaramOS, which are all that were released up to 1.6.0, and Mint's two. The first six
made 2.28 million; the 30 older ones added 0.34 million, because the same content is kept once. Over 10 MB in all, stop and
trim `SEED_DIRS` (`test_small_enough_for_git`).

The two of 1.6.0 come from the ISOs of the GitHub Release v1.6.0, with the sha256 of its `SHA256SUMS` files. Nothing had
to be explained in their replays, and no update ever writes the four files of their English live session, which
`data/leftovers/60-live-session.txt` names.

## The older ISOs

The 30 ISOs from before 1.5.4, with the size that the 2b plan's survey recorded on 22/12/2026. They were read from
SourceForge on 23/12/2026 with the owner's agreement, and all are in the pack. The table stays for the next time that they
have to be read, when a list names a path that no seed has: `fetch_released.py` reads this table, and a fetched ISO must
have the size in it. It fetches only what the pack lacks, so take the seeds out of the pack that it shall read again.

One path came into the lists after they were read, `/usr/share/plymouth/themes/caramos/default.png`. The seeds of 1.5.4
and 1.6.0 have it, these 30 do not. No row is missing because of that: in every release it is the same link to
`wallpaper.jpg`, made by the same line of the ISO build.

| Release | Cinnamon, bytes | Xfce, bytes |
|---|---|---|
| 1.0.1 | 3982929920 | — |
| 1.0.10 | 3981750272 | — |
| 1.0.11 | 3981750272 | — |
| 1.0.12 | 3986829312 | — |
| 1.0.16 | 3999641600 | — |
| 1.0.18 | 4011388928 | — |
| 1.0.19 | 4011388928 | — |
| 1.0.20 | 4011388928 | — |
| 1.3.0 | 2846535680 | — |
| 1.3.1 | 2846535680 | — |
| 1.3.2 | 2846535680 | — |
| 1.3.3 | 2846535680 | — |
| 1.3.4 | 2846535680 | — |
| 1.3.5 | 2846535680 | — |
| 1.3.6 | 2846535680 | — |
| 1.3.7 | 2849320960 | — |
| 1.3.8 | 2846535680 | — |
| 1.3.9 | 2846535680 | — |
| 1.3.10 | 2846535680 | — |
| 1.3.11 | 2846535680 | — |
| 1.4.0 | 2849320960 | 2732224512 |
| 1.5.0 | 2854891520 | 2737565696 |
| 1.5.1 | 2854891520 | 2740236288 |
| 1.5.2 | 2854891520 | 2740236288 |
| 1.5.3.1 | 2991894528 | 2874454016 |

At the top of the repository:

```bash
# The control below compares with the pack, so bring its seed up to date first: the lists of paths may have changed.
python3 -I tools/build/adoption/iso_seed.py add --iso CaramOS-1.5.4-cinnamon-amd64.iso --release 1.5.4 --edition cinnamon
# What it will read: 30 addresses with their sizes, 94,358,888,448 bytes in all. Asks no server.
python3 -I tools/build/adoption/fetch_released.py --list --kept ~/iso-seeds-kept \
    --base-url https://downloads.sourceforge.net/project/caramos
# 4 images at a time, parts of each. The same line again goes on where a stopped run was.
python3 -I tools/build/adoption/fetch_released.py --jobs 4 --kept ~/iso-seeds-kept \
    --base-url https://downloads.sourceforge.net/project/caramos
```

What it does:

- **A control first:** the seed of 1.5.4 Cinnamon, read from the server, has to equal the one in the pack. Otherwise it
  stops there.
- The Xfce images, then the others, the older ones first.
- It refuses an image whose size is not the one in the table or whose volume is not `CaramOS` (up to 1.5.2) or
  `CaramOS <release> <Edition>`, before it reads more; and afterwards one whose `/etc/caramos-release` or whose version of
  caramos-ota, by dpkg's records, is of another release. The first releases have no such file; then it says so. 1.0.1 is
  older than caramos-ota too: it is known by its size alone, which no other image has.
- **A copy that was damaged on the server** has the right size and date, and no check of an answer sees it. So the files of
  packages are compared with the checksums that dpkg records in the same image, about 500 of 900; not those that CaramOS
  changes (`takeover-paths.txt`, the leftovers, `REWRITTEN`), and nobody can compare those of no package. An image with
  another difference is named with the files, and does not enter the pack. It stays in the folder of `--kept` to be looked
  at: delete its folder there if the copy is damaged, or add the files to `REWRITTEN` if CaramOS wrote them.
- A read that breaks for longer than the container waits starts again after a minute, four times in all, and all of it
  within 90 minutes. One image that does not come stops no other: it is named with the reason, and the exit status is 1.
- What was read stays in the folder of `--kept`, about 110 MB for each image, so 3.4 GB. It starts only with 150 MB free for
  each image that is not there yet (4.65 GB for all), and a disk that gets full stops the run. All images are read with the
  list of paths of the first run in that folder; paths that came later are printed.
- **One run at a time has the folder;** a second one ends with exit status 2 and asks no server. Ctrl+C, `kill` or a closed
  terminal ends the containers too, during the control as well, before the program ends.

How long: about three hours for all 30, four at a time (23/12/2026).

**With a slow line, use `--jobs 1`.** The 90 minutes are for each image, and an attempt that ends keeps nothing of what it
read. If the line is the limit and not the server, four images share it and may all run out of time; one at a time gets
through:

```bash
python3 -I tools/build/adoption/fetch_released.py --jobs 1 --only 1.0.1-cinnamon --kept ~/iso-seeds-kept \
    --base-url https://downloads.sourceforge.net/project/caramos
```

One image can have three requests at work at once, so four images are about twelve for a mirror. When it answers with 429 or
503, start again with `--jobs 2`.

Afterwards: give each content that `add` names its row in `licences.tsv` (the copyright files of packages that only older
ISOs have), and put the seeds in once more with `--again`, which asks no server. Then `adoption_tables.py --write`,
rows for the lines nobody explained, the `<file name>.1x-<id>.patch` that `tools/qa/tests/test_known_forms.py` asks for,
the numbers of the table above, and only then delete the kept folder.
