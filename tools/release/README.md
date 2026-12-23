# tools/release: uploads and releases

The programs that send CaramOS packages to a PPA and release them (`docs/caramos-1.7-packages/plan-phase-4a-release.md`).
Python 3.12, standard library only, run with `python3 -I`. No test reaches a server: Launchpad, GitHub, signing and
`dput` are replaced by recorded answers and fakes.

```bash
python3 -B -m unittest discover -s tools/release/tests -t tools/release -v
```

The job `tools/qa tests` of `.github/workflows/pr-checks.yml` runs them on every pull request.

## ppa.py: what a PPA really offers

```bash
python3 -I tools/release/ppa.py main|test SOURCE VERSION   # the state; exit 0 PUBLISHED, 1 another state, 2 no answer
python3 -I tools/release/ppa.py offers main|test PACKAGE   # the version machines are offered now, or "nothing"; exit 0, 2 no answer
```

`main` is `ppa:vietnamlinuxfamily/caram-os`, `test` is `ppa:vietnamlinuxfamily/caram-os-test`.

A source that Launchpad shows as "Published" is not yet on any computer: on 22/12/2026 `xfce4-caramos-plugin` 2.20.0
was Published at 13:57 UTC, its only build was still "Needs building" hours later, and machines were offered 2.0.0.
So `ppa.py` reads three things: the source's entries (every status, every page), the builds of the entry, and the
PPA's `dists/noble/main/binary-amd64/Packages.gz`. The first rule that fits gives the state:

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
- `tested_commit(ppa, source, version)`: the 40 hex digits of the line `* Commit: <sha>` in the `.changes` file of
  that upload, `None` without such a line, `PpaError` for two of them.
- `fetch(url)`: the only way to the network: https, Launchpad's four hosts only (also after a redirect), 30 seconds,
  20 MB, two tries.

`unpack` and `compare_versions` come from `packages/caramos-ota/tools/ppa-packages.py`, loaded by path.

## r2_keep.py: which old ISOs may leave R2

```bash
python3 -I tools/release/r2_keep.py cinnamon|xfce NEW_ISO --offered URL < names-on-r2   # prints those to delete; exit 1 refused, 2 called wrongly
```

R2 keeps the ISO just uploaded, those of the two highest releases, and the one that the site's download button leads
to (`URL`, the address that `https://caramos.vietnamlinuxfamily.net/tai/<edition>` redirects to). The last step of
`build.yml` (a release tag) and of `r2-upload.yml` (by hand) deletes what is printed. When the site gives no such
address, or one of the two ISOs is not on R2, nothing is deleted and the step is red. After a release tag there is
nothing to do then: the release is complete, and the next one deletes what is left over.
