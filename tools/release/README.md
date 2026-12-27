# tools/release: uploads and releases

The programs that send CaramOS packages to a PPA and release them (`docs/caramos-1.7-packages/plan-phase-4a-release.md`).
Python 3.12, standard library only, run with `python3 -I`. No test reaches a server: Launchpad, GitHub, signing and
`dput` are replaced by recorded answers and fakes.

```bash
python3 -B -m unittest discover -s tools/release/tests -t tools/release -v
```

The job `tools/qa tests` of `.github/workflows/pr-checks.yml` runs them on every pull request.

## A release, three commands

At the top of the repository; `release.py` checks the variables. Everything is done from the last commit, never from
the working tree; a line names what is not committed. `python3 -I tools/release/release.py upload --ppa main --version X
--check-only` (or `--ppa test --n N --check-only`) shows the chain and every reason against it, and sends nothing.

| Command | What it does |
|---|---|
| `make upload-test N=<n> [TOGETHER=1]` | the whole chain to the test PPA, caramos-ota and caramos-desktop as `<x>~test<n>` |
| `make tag-release VERSION=x [ISO=1] [MAIN_TAKES=resolute] [HOME_ISO=<folder> [HOME_CHANGES=<n>]]` | checks, asks, then tags the newest commit of the release's branch (`main` for 1.x, `caramos-2.0` for 2.x) and pushes the tag: `v1.7.0`; `ota-1.7.0.1`, or `v1.7.0.1` with `ISO=1`; `ota-1.7.0-2` for a rebuild |
| `make upload-release VERSION=x [ANY_HOUR=1] [MAIN_TAKES=resolute]` | the whole chain to the main PPA, from the tag's commit (`git switch --detach v1.7.0`) |

**The chain:** single packages whose number is not on the main PPA yet, all together; `caramos-artwork`, when its number
is not on this PPA; `caramos-desktop`; `caramos-ota`. A group is sent only when a computer could install the one before
it (`PUBLISHED` below, and five minutes more, because apt may be served an older index for 270 seconds). Every check
is made for all packages before the first is built, and again before each is sent. Everything is built and signed at
the start. `TOGETHER=1`, on the test PPA only, sends all groups in that order without a wait between them and then waits
once for all: Launchpad's publisher may take two hours for each group. The order protects computers in use, and only
machines of ours install from the test PPA; the main PPA refuses the option.

**Two questions on the main PPA,** each answered by typing the number: at the start, and before `caramos-ota`, which goes
to every computer. That one goes on any day, but only from 8:00 to 12:00 in Vietnam; `ANY_HOUR=1` lifts the hours for
a fix that must not wait, never the question. The hours limit when it is sent: a build that waits half a day arrives at
night. A person looks at the calendar: not on the day before a holiday.

**It stopped, or was stopped (Ctrl-C):** the same command again. Launchpad is the state, and what is there or on its way
is not sent twice. `~/.cache/caramos-release/sent` has a line for every upload, because Launchpad shows one only some
minutes later.

| It ends with | Because |
|---|---|
| a failed build | the text has its page and what comes next: `prepare-rebuild` for caramos-desktop and caramos-ota, a new number for the others, the next `N` on the test PPA |
| "Launchpad did not take it" | an hour after `dput` nothing is there; Launchpad wrote an e-mail to the owner of the key |
| "no builder has taken it" | 24 hours in the queue; builds have begun 20 hours after the upload. Nothing is wrong with the package |
| "waits for a package" | one hour in "Dependency wait" |
| "does not offer every binary" | eight hours after the build a binary is still missing from the index; publishing took more than two in December 2026 |
| "from other content" | the test PPA has this `N` from another commit: take the next `N` |
| no answer (exit 2) | Launchpad was silent for 30 minutes, or it or GitHub did not answer at the start |

A trial says with "warning" what it leaves out: a package that has changed while its number is on the PPA already. It
needs a new number, and `tag-release` refuses it.

**A rebuild** (`make -C packages/caramos-ota prepare-rebuild`) reaches computers without a new number, so it may differ
from its release's tag only in `debian/changelog`; caramos-ota also in `TOOL_VERSION`; caramos-desktop also in the three
files that `tools/build/adoption/adoption_tables.py --write` makes in its `data/` (check 12). These adoption tables of
the release come into `main` right after the tag, and every commit without them is red: start a rebuild from a `main`
that has them. They are a change of caramos-desktop, so from then on caramos-ota is built again together with it,
`prepare-rebuild` once for each. Anything else that came into the folder needs a release of its own.

`tag-release` also refuses when a package was changed under a number that the main PPA has had or that the last release's
tag has (its ISOs are public hours before the PPA has the packages), when a package that computers have is
`UNRELEASED`, when the App Center's commit is no release of its repository, and when the landing does not answer
`GET /api/rollout?release=x` as agreed. What 1.7.0 still lacks stands in `OPEN` in `tests/test_release.py`; the pull
request that settles one takes it out there.

## ISOs that were built on our own machine

An ISO can also be built on our own machine. Today GitHub builds those of 1.x, and the two of 2.x are built at home: the
field `iso_on_github` of `caramos_ota/series.py` says which, and nothing else does. Every tag of a series that GitHub does
not build needs `HOME_ISO=<folder>`, also an `ota-` tag: the two ISOs stand in for the green ISO builds that a release of
1.x needs on its commit. The steps for a person are in the last section of `docs/release-process.md`.

- **`scripts/repack.sh` writes `.disk/caramos-build`** into every ISO: the commit, how many files of the clone were not that
  commit's, the number, the Linux Mint and the edition. Without `.git`, or when the clone changed between the packages and
  the ISO, it says `unknown`, and no release takes that ISO.
- **`home_iso.py check FOLDER VERSION [--local-changes N]`** compares both ISOs with HEAD: this record, the versions of our
  packages in the image, and its files of caramos-ota and `config/includes.chroot`. It changes nothing.
- **`make tag-release … HOME_ISO=FOLDER`** makes the same comparison and writes names and SHA-256 into the message of the
  tag (`home_pair.py`). From then on these two files are the release, and no others.
- **`home_iso.py r2 FOLDER VERSION`** sends to R2 what the tag on GitHub names, each with `<iso>.sha256`. The keys are in a
  file outside the repository that only its owner can read. Start it again as often as needed.
- **`build.yml` does the rest** with GitHub's keys. For such a tag it builds nothing: it takes the ISO from R2, compares it
  with the tag, and makes SourceForge and the release page. It is red until R2 has the ISOs; then
  `gh run rerun <run> --failed`.

**`iso_gate.py` is the first job of `build.yml`,** and nothing is built or published before it has said yes. It refuses a tag
whose number is not the tree's, does not fit the Linux Mint, or is not on the branch of its series, and a tag of 2.x that
names no pair of ISOs.

## Two series

CaramOS 1.x is Ubuntu 24.04 (noble), 2.x is Ubuntu 26.04 (resolute); `caramos_ota/series.py` has the names that go with
each, its Linux Mint, its branch and who builds its ISOs. One repository makes the packages of both, and each PPA has a suite for each. Launchpad takes a version of a source
once, whatever the series, and a computer that is upgraded from 1.x has to get the build for 2.x. So:

- **`caramos-ota` and `caramos-desktop`** carry the number of the release, which says the series: `1.7.0.1-0caramos1` goes to
  noble only, `2.0.0-0caramos1` to resolute only. `prepare-release` writes the changelog entries and the package list for
  it, and `upload.py` refuses the other one (check 1). A 2.x number is higher than every 1.x one, also than those of a
  hotfix of 1.x that comes later. 1.x is released from `main` and 2.x from `caramos-2.0`, because a changelog has one
  newest entry; `release.py` and `upload.py` refuse the other branch.
- **Every other package** has one version in git, which is noble's. The build for resolute has `+26.04.1` at the end:
  higher than the same number on noble, lower than the next one. `make SERIES=resolute` makes it (`packages/series.mk`).
  A second build for resolute alone is `+26.04.2`.
- **A package that is Ubuntu's own with our patch** has a version made of that series' own, `caramos1` right after
  Ubuntu's number: a security update of Ubuntu (`ubuntu0.1`) stays higher and reaches the computers. `+caramos1` would hide
  it. When its source for resolute is another one, `series/resolute/` in its folder has it, with a `changelog-entry.txt`.
- **A package that is made for one series only** (`fcitx5-lotus`, for resolute) says so in its changelog, or with
  `SERIES_DEFAULT := resolute` in its Makefile when it has no `debian/` in git. The other series' chain and list pass over it.

From the lowest to the highest:

- `0.1.4` < `0.1.4+26.04.1` < `0.1.4+26.04.2` < `0.1.5` < `0.1.5+26.04.1`
- `4.11.7+repack1-0caramos1` < `4.11.7+repack1-0caramos1+26.04.1` < `4.11.7+repack1-0caramos2`
- `1.7.0-0caramos1` < `1.7.0-0caramos2` < `1.7.0.1-0caramos1` < `1.7.9-0caramos1` < `2.0.0~test1-0caramos1` < `2.0.0-0caramos1`
- `1.7.0~test3-0caramos1` < `1.7.0~test3-0caramos1+26.04.1` < `1.7.0~test4-0caramos1` < `1.7.0-0caramos1`
- `5.1.7-1build3+caramos2` < `5.1.19-1` < `5.1.19-1caramos1` < `5.1.19-1ubuntu0.1` < `5.1.19-1+caramos1`
- `7.1.2-1` < `7.1.2-1+26.04.1` < `7.1.3-1`

Not `~26.04.1`: `0.1.4~26.04.1` < `0.1.4`, so a computer that comes from 1.x would keep noble's build.

`upload.py <folder> --series resolute` and `make upload-test N=<n> SERIES=resolute` are for the computers of resolute; without
it the changelog says the series. A test build of a tree that is still at 1.x gets the suffix too, `1.7.0~test3-0caramos1+26.04.1`;
the main PPA has no such option for the whole chain. Checks 2, 7, 8 and 9 look at that series only, but for a number that the
other one has had. Check 2 also warns, and refuses nothing, when noble's number of a package is above resolute's on that PPA: a
computer that goes from 1.x to 2.x would keep noble's build, so a new number goes to both series. A package whose Makefile
does not include `packages/series.mk` is not built for resolute. The chain and the package list say "left out" for every
package that goes to the other series only. Before the first package of a series, a PPA has no index for it (HTTP 404):
`prepare-release` then makes the list of the repository alone, and stops for every changelog of the series that is still
`UNRELEASED`. `BINARIES` in `ppa-packages.py` names what fcitx5, opensc, Lotus, Broadcom and evdi make until an index does;
a test compares it with the list in git.

**What a wrong command cannot do.** Launchpad keeps the suites apart: a package for resolute never reaches a computer of
1.x. And `upload.py` refuses, before anything is built and again before `dput`:

- a `.changes` for noble when resolute is asked for, and the other way round; a package that is made for the other series;
- noble's packages from the branch `caramos-2.0`: they have changes that no release of 1.x has (check 3). For resolute the
  test PPA takes that branch, `caramos-1.7-packages` and `main`;
- anything for resolute on the main PPA without a word of its own: `MAIN_TAKES=resolute` after `make tag-release` and
  `make upload-release`, or `--main-takes resolute` (check 1). Typing the version is not enough;
- a package that waits for the owner: `WAITING` in `ppa-packages.py`, now `broadcom-sta` for its licence. The chain and the
  lists go on without it. When the owner has said yes, delete the line.

`make -C packages/<folder> upload-test SERIES=resolute` sends resolute's build too; `upload.py` reads what make was told.

## series_list.py: what a series gets from us

```bash
python3 -I tools/release/series_list.py [--series resolute] [--image xfce=filesystem.manifest] [--sizes build.log]
```

Every source package of ours for that series, in the order of the chain: version, folder, the images that hold it, what has
to be there before it, the size. It comes from `packages/`, so a new package is in it by itself. With `--image` it exits 1
when that image has a package of ours that the list lacks: its computers would never get an update of it.
`iso_image.py check-root` asks the same of every ISO that is built.

## ppa.py: what a PPA really offers

```bash
python3 -I tools/release/ppa.py main|test SOURCE VERSION [SERIES]   # the state; exit 0 PUBLISHED, 1 another state, 2 no answer
python3 -I tools/release/ppa.py offers main|test PACKAGE [SERIES]   # the version machines are offered now, or "nothing"; exit 0, 2 no answer
```

`main` is `ppa:vietnamlinuxfamily/caram-os`, `test` is `ppa:vietnamlinuxfamily/caram-os-test`.

A source that Launchpad shows as "Published" is not yet on any computer: on 22/12/2026 `xfce4-caramos-plugin` 2.20.0
was Published at 13:57 UTC, its only build was still "Needs building" hours later, and machines were offered 2.0.0.
So `ppa.py` reads three things: the source's entries (every status, every page), the builds of the entry, and the
PPA's `dists/<suite>/main/binary-amd64/Packages.gz` (noble's unless SERIES is given). The first rule that fits gives the state:

| State | When |
|---|---|
| `ABSENT` | no entry of that version |
| `FAILED` | the entry is `Superseded`, `Deleted` or `Obsolete`: taken off the PPA, the number is used up; or a build "Failed to build", "Failed to upload", "Chroot problem" or "Cancelled build" (the line names its page) |
| `WAITING` | the source is not `Published` yet, it has no build yet, a build is in any other state than "Successfully built", or the index lacks a binary, offers it at another version, or offers any binary of this source at another version |
| `PUBLISHED` | a machine can install it |

When a version has several entries (Launchpad supersedes the old record when it publishes the same version again), a
`Published` one counts first, then a `Pending` one. The command line knows no binary names: it asks for at least one
binary of the source at that version. `look()` in a program takes the names a machine must get.

No answer (no connection, an HTTP error after two tries, HTML, a cut or malformed answer, a page link or a redirect
away from Launchpad, more than 50 pages) is exit 2 and `PpaError` in a program: never a state, so a program never
reads "no answer" as "not there".

In a program, after putting `tools/release` first in `sys.path` (`-I` leaves it out):

- `sources(ppa, source)`: every `Entry(version, status, link)`.
- `index(ppa)`: binary → (version, source), amd64 and `all`.
- `look(ppa, source, version, binaries)`: `(State, text)`; the text says what it waits for.
- `published_at(ppa, source, version)`: when Launchpad published it, or `None`.
- `tested_commit(ppa, source, version)`: the 40 hex digits of the line `* Commit: <sha>` in the `.changes` file of
  that upload, `None` without such a line, `PpaError` for two of them.
- `fetch(url)`: the only way to the network: https, Launchpad's four hosts only (also after a redirect), 30 seconds,
  20 MB, two tries.

`unpack` and `compare_versions` come from `packages/caramos-ota/tools/ppa-packages.py`, loaded by path.

## upload.py: one package to a PPA

Every package folder has the same two commands, and no other program of the repository runs `dput`:

```bash
make -C packages/caramos-ota gpg-unlock                 # once: gpg-agent then keeps the passphrase for debsign
make -C packages/<folder> upload-test [N=<n>]           # to the test PPA; N for caramos-ota and caramos-desktop only
make -C packages/<folder> upload                        # to the main PPA; asks to type the version
python3 -I tools/release/upload.py <folder> --ppa main|test [--n N] --check-only    # the checks, nothing is sent
```

Exit 0: sent, or already on the test PPA with the same content; 1: refused, with every reason, or a step failed; 2: no
answer from Launchpad or GitHub; 130: Ctrl-C or a closed terminal. The checks are listed at the top of the file. What they ask for:

- **What is sent is the commit HEAD,** already merged on GitHub with green checks, never the working tree. A warning
  names what is not committed in that folder. The checks do run from the working tree, so nothing is sent while
  `tools/release`, `packages/caramos-ota/tools` or caramos-ota's `release_packages.py`, which they load, differ from HEAD.
- **The test PPA first.** `upload` refuses a package that is not on the test PPA, or whose source has changed since.
- **An order:** `caramos-artwork`, `caramos-desktop`, then `caramos-ota`, each only when computers can install the one
  before it (`PUBLISHED` above).
- **A number is used once.** A package whose content changed needs a new one, also on the test PPA. Only `caramos-ota` and
  `caramos-desktop` get a test number, `<x>~test<N>-0caramos1`, in the copy that is built. An entry marked `UNRELEASED`
  is never sent.

When every check has passed, and on the main PPA the version is typed, the repository at HEAD is exported to a new folder
below `~/.cache/caramos-release/`. There `make source` runs, the one `*_source.changes` is compared with the source and
version that were checked and gets `Urgency: high` (Launchpad begins such a build at once, the others waited 12 to 19
hours in December 2026; the changelog keeps its own word), `debsign` signs it, Launchpad is asked once more whether the
number is still free, and `dput -c /etc/dput.cf` sends it. The folder is removed at the end, also after a failure or when the terminal is closed.
`make source` gets only a few variables of the environment, so `PPA=`, `VERSION=` or `N=` on the
command line cannot change a build.

**Not twice:** Launchpad shows an upload only some minutes later. So `upload.py` and `release.py` hold one lock,
`~/.cache/caramos-release/lock`: only one of them sends at a time on a computer. Each writes the upload into `sent` beside
it before `dput` starts, and `upload.py` refuses a number that has a line there less than 15 minutes old. The line goes
away when `dput` fails. It stays after Ctrl-C, because then nobody knows whether the upload arrived: look with `ppa.py`,
and run the command again after those 15 minutes when nothing is there.

A build for the test PPA has one line more in its changelog, `* Commit: <sha>`. It is never committed. It is how `upload`
finds out later what was tested, so a package that was sent to the test PPA in another way does not pass.

In a program: `build(job, world, work, *, key)` gives the signed `.changes` and leaves its files in `work`;
`send(job, changes, world)` raises `Refused` when `dput` fails.

## rollout_row.py: the 5% row of a handover release

A handover release (its number is `HANDOVER_RELEASE` in caramos-ota's handover migration) goes to 5% of the computers
first. Before each `dput` of it to the main PPA, from `upload` and from `make upload-release` alike, the command makes its
5% row on the site, or finds it there at 5%. It stops, and sends nothing, when the row says 0% (stopped: the fix needs a
new number), more than 5%, or when the site cannot be asked. Other releases, hotfixes after a handover too, get no row;
1.7.0 has none.

A release with the handover's step has to say its own number in `HANDOVER_RELEASE`: with another one it would go to every
computer at once, without a row. `make check-release` and every `dput` to the main PPA refuse it, also when a `~test<N>` of
a trial is left. A hotfix after the handover keeps the number of the handover, and passes when the tag `ota-<number>` or
`v<number>` in this repository shows that this release shipped the step (`git fetch --tags`). The check alone:
`python3 -I tools/release/rollout_row.py --check VERSION`.

Once the release is out, no row is made: a rebuild or a single package must not narrow a release that is open to all. The
command then only asks the site, and stops at 0%. Out means that caramos-ota of this release was ever on the main PPA,
superseded and deleted ones too. Launchpad is asked before each `dput`; when it does not answer, nothing is sent. The
revision does not say it: a `-0caramos2` whose `-0caramos1` never went gets its row like a first upload.

The token is in `~/.config/caramos-release/rollout-token`, mode 600, from the landing's deployment (`ROLLOUT_TOKEN`). It can
only make a 5% row for a release that has none. Tests use caramos-ota's `tests/fake_landing.py` on 127.0.0.1
(`CARAMOS_RELEASE_LANDING=http://127.0.0.1:<port>`, nothing else is accepted).

## r2_keep.py: which old ISOs may leave R2

```bash
python3 -I tools/release/r2_keep.py cinnamon|xfce NEW_ISO --offered URL < names-on-r2   # prints those to delete; exit 1 refused, 2 called wrongly
```

R2 keeps the ISO just uploaded, those of the two highest releases, the highest release of every major line (the last
1.x stays after 2.0.1 and 2.0.2: computers that cannot go up are installed from it, and the way back from CaramOS 2 by
a USB stick needs it), and the one that the site's download button leads to (`URL`, the address that
`https://caramos.vietnamlinuxfamily.net/tai/<edition>` redirects to). Trial ISOs (`CaramOS-2.0.0-test2-…`) never count
and are never deleted: they leave R2 by hand. The last step of
`build.yml` (a release tag) and of `r2-upload.yml` (by hand) deletes what is printed. When the site gives no such
address, or one of the two ISOs is not on R2, nothing is deleted and the step is red. After a release tag there is
nothing to do then: the release is complete, and the next one deletes what is left over.
