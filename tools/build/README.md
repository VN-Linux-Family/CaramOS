# stamp_test_build: every build from the branch is a test build

An ISO, a CI job or a VM build made from `caramos-1.7-packages` stamps `<base>~test<N>-0caramos1` on caramos-ota and
`caramos-desktop` in a copy, never in the working tree and never in a commit (design 4.8,
`docs/caramos-1.7-packages/design.md`). `<base>` is the version of the newest real entry of
`packages/caramos-desktop/debian/changelog` (`1.7.0` today). A build with no upload (a pull request's CI run, a local
ISO) uses N=0, and `make upload-test` of both packages refuses N=0, so `~test0` can never be uploaded.

`stamp_test_build.py` is the one stamping implementation: the two `upload-test` targets, `scripts/ota_bootstrap.sh`
(`build_caramos_ota_deb`), `make -C packages/caramos-desktop test` and the jobs `ota`, `ota-launchpad` and
`desktop-launchpad` of `.github/workflows/pr-checks.yml` all call it. Python 3.12, standard library only; `--auto`
also needs `dpkg` (`dpkg --compare-versions`).

## Use

```bash
# Stamp a tree in place (an archive copy, as upload-test makes it):
python3 -I tools/build/stamp_test_build.py --tree DIR (--n N | --auto)
# Make the stamped tree first, then stamp it:
python3 -I tools/build/stamp_test_build.py --repo DIR --out DIR --package caramos-ota [--package caramos-desktop] (--n N | --auto)
```

- `--n N` stamps `~test<N>` (N a whole number, no leading zero).
- `--auto` takes N from `CARAMOS_TEST_N` (default `0`) and stamps only while caramos-ota's newest real version is below
  `<base>~` (`dpkg --compare-versions`). Once 1.7.0 is released, caramos-ota is `1.7.0-0caramos1` or higher, nothing
  is stamped and the build is the release itself.
- It prints one line per stamped package, `caramos-ota 1.7.0~test0-0caramos1`, or
  `not stamped: caramos-ota 1.7.0-0caramos1 is not below 1.7.0~`. Exit 0; exit 2 on a bad N or a missing or bad
  changelog (a base with a `~`, or no `<v>-0caramos1` entry), and then no file has changed.

`--tree DIR` stamps `DIR/packages/caramos-ota/debian/changelog` and `DIR/packages/caramos-desktop/debian/changelog`,
whichever exist. The desktop changelog must exist, it gives the base; with `--auto` the caramos-ota one must exist too,
it decides.

`--repo DIR --out DIR` makes a tree with the repository's layout at `--out` (an empty or new folder): a real copy of
`packages/<p>` for each `--package` (without `dist/` and `dist-testkit/`), a real copy of the other package's
`debian/changelog` (the folders on its way are real and hold symlinks for their other entries), and a symlink for every
other top-level entry and every other `packages/*` entry. So `config/`, `scripts/`, the App Center submodule and the
other recipes are where caramos-ota's tests look for them, and the build in the copy writes nothing into the
repository. `test_stamped_tree_mirrors_repo` checks the copy against the real checkout in CI (`qa-tools`), so a new
top-level folder cannot be left out.

## Decisions

- **Stamping prepends an entry and changes no existing byte** (review round 1 P1). The new entry is
  `<package> (<base>~test<N>-0caramos1) noble; urgency=medium`, one bullet
  `* Test build from caramos-1.7-packages, not a release.`, and a trailer with the maintainer of the changelog's newest
  entry and the current date. Rewriting the first line instead would rename the newest real entry (1.5.4.12 today,
  with its release notes) and break the generated `RELEASE_HISTORY` and every test that reads the newest real number.
  `read_version` gives the first entry's version, `real_version` the first one without `~test`, and `base_version`
  reads the base from the first entry that is not a test entry, so a stamped tree still gives the right numbers.
- **Stamping changes only the two changelogs,** as `upload-test` did before. `PRODUCT_VERSION`, `TOOL_VERSION` and
  `scripts/config.sh` keep the branch's numbers.
- **lintian:** on the stamped `caramos-desktop` source, lintian reports `odd-historical-debian-changelog-version` for
  the `1.7.0-0caramos1` entry below the `~test` one, and `launchpad-like-build.sh` runs `--fail-on error,warning`.
  Lintian 2.117 (noble) parses the entry below the newest one as a native version, which may not have a revision, so
  every changelog of two or more `x.y.z[.n]-0caramos1` entries raises it: every stamped build, and every release after
  1.7.0 too. `packages/caramos-desktop/debian/source/lintian-overrides` overrides it for good. While the committed
  changelog has one entry (`make lp-build` today), it shows only as `unused-override` at info level, which does not
  fail. Lintian reports nothing on the six binary packages of a stamped build, so their overrides files stay as they
  are.
- **`.git` is a symlink in the stamped tree,** like every other top-level entry, so a git command run inside the tree
  sees the real repository, with this tree as its work tree: nothing that runs there may write with git (nothing does
  today; caramos-ota's only git test makes its own repository).
- **Stamping a stamped tree again prepends a second `~test` entry.** The readers skip `~test` entries, so the numbers
  stay right; such a tree is never linted, where lintian would flag the reused version.

## Tests

From the top of the repository, as the `qa-tools` job of `.github/workflows/pr-checks.yml` runs them. The tests that
need `dpkg` or `dpkg-parsechangelog` (dpkg-dev) skip without them.

```bash
python3 -B -m unittest discover -s tools/build/tests -t tools/build -v
```
