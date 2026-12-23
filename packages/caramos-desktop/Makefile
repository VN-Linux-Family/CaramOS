SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-desktop
BINARIES := caramos-desktop-cinnamon caramos-desktop-xfce caramos-settings-common caramos-settings-cinnamon \
  caramos-settings-xfce caramos-branding
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
# make test: how many test files run at once (tools/run_tests.py): the smaller of 4 and the cores. TEST_JOBS=1 runs
# them one after the other.
# TEST_FILE_TIMEOUT: seconds one test file may run before the runner ends it and names it (below the job's own limit).
TEST_FILE_TIMEOUT ?= 1500
TEST_JOBS ?= $(shell n=$$(nproc); echo $$((n < 4 ? n : 4)))
# upload-test N=<n>: the number of the test upload, a positive integer without a leading zero. Checked with make's
# own functions, so that `make -n upload-test` refuses a wrong N too.
TEST_N = $(strip $(N))
TEST_N_NO_0_TO_4 = $(subst 4,,$(subst 3,,$(subst 2,,$(subst 1,,$(subst 0,,$(TEST_N))))))
TEST_N_NON_DIGITS = $(subst 9,,$(subst 8,,$(subst 7,,$(subst 6,,$(subst 5,,$(TEST_N_NO_0_TO_4))))))
TEST_N_VALID = $(and $(filter 1,$(words $(TEST_N))),$(if $(filter 0%,$(TEST_N)),,y),$(if $(TEST_N_NON_DIGITS),,y))

.PHONY: help lp-build build test-debs test source upload-test clean

help:
	@printf '%s\n' 'caramos-desktop: the CaramOS desktop packages (docs/caramos-1.7-packages/)' '' \
	  '  make lp-build  Build the committed HEAD like Launchpad (no network), run lintian, .deb files in dist/' \
	  '  make build     Build the .deb files from this folder (../*.deb)' \
	  '  make test-debs Build the .deb files that the tests install into dist/, caramos-ota into dist/ota/' \
	  '  make test      Build the .deb files into dist/, then run tests/ (fake-root install, DPKG_ROOT lint), TEST_JOBS files at once (default min(4, cores))' \
	  '  make source    Build the source package for the PPA (../*.dsc, ../*_source.changes)' \
	  '  make upload-test N=<n>  Sign HEAD as <v>~test<n>-0caramos1 and upload it to the test PPA' \
	  '                         ppa:vietnamlinuxfamily/caram-os-test (caramos-desktop only). It builds the' \
	  '                         last commit: uncommitted changes are left out' \
	  '  make clean     Remove dist/ and the build output'

# The source package of HEAD, as `git archive` gives it, built the way Launchpad's builder does.
lp-build:
	tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && \
	  git -C '$(TOP)' archive HEAD packages/$(PACKAGE) | tar -x -C "$$tree" && \
	  rm -rf dist && \
	  LINTIAN=1 '$(TOP)/.github/scripts/launchpad-like-build.sh' "$$tree" $(PACKAGE) '$(CURDIR)/dist'

build:
	dpkg-buildpackage -us -uc -b

# Every build from the branch is a test build (design 4.8): the .deb files are built in a stamped copy of the
# repository (tools/build/stamp_test_build.py --auto, so <v>~test0-0caramos1 unless CARAMOS_TEST_N says otherwise),
# never in this folder, whose changelog stays as committed. The .deb, .buildinfo and .changes files move to the
# git-ignored dist/, and the copy is removed, even when the build fails.
# caramos-settings-common's postinst runs caramos-ota's caramos-package-helper, so the fake-root tests unpack a
# caramos-ota .deb first (tests/harness.py, FakeRoot.extract): CARAMOS_OTA_DEB, an absolute path outside dist/. Unless
# it is given, caramos-ota is built in the same stamped copy, at the same version, into dist/ota/. Its tests do not run
# here (DEB_BUILD_OPTIONS=nocheck): the PR check `ota` runs them.
OTA_DEB_GIVEN := $(strip $(CARAMOS_OTA_DEB))

test-debs:
	rm -rf dist && mkdir dist
	tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && \
	  python3 -I '$(TOP)/tools/build/stamp_test_build.py' --repo '$(TOP)' --out "$$tree" --package $(PACKAGE) \
	    $(if $(OTA_DEB_GIVEN),,--package caramos-ota) --auto && \
	  cd "$$tree/packages/$(PACKAGE)" && \
	  version=$$(dpkg-parsechangelog -S Version) && \
	  dpkg-buildpackage -us -uc -b && \
	  for f in $(foreach b,$(BINARIES),../$(b)_$${version}_all.deb) ../$(PACKAGE)_$${version}_*.buildinfo \
	    ../$(PACKAGE)_$${version}_*.changes; do if [ -e "$$f" ]; then mv "$$f" '$(CURDIR)/dist/'; fi; done \
	  $(if $(OTA_DEB_GIVEN),,&& cd "$$tree/packages/caramos-ota" && \
	    ota_version=$$(dpkg-parsechangelog -S Version) && \
	    DEB_BUILD_OPTIONS=nocheck dpkg-buildpackage -us -uc -b && \
	    mkdir '$(CURDIR)/dist/ota' && mv "../caramos-ota_$${ota_version}_all.deb" '$(CURDIR)/dist/ota/')

test: test-debs
	ota_deb='$(OTA_DEB_GIVEN)' && \
	  if [ -z "$$ota_deb" ]; then ota_deb=$$(printf '%s\n' '$(CURDIR)'/dist/ota/caramos-ota_*_all.deb); fi && \
	  CARAMOS_DESKTOP_DEBS=dist CARAMOS_OTA_DEB="$$ota_deb" python3 -B tools/run_tests.py --jobs $(TEST_JOBS) --file-timeout $(TEST_FILE_TIMEOUT)

# The source package of this folder: dist/ (the .deb files of `make test` and `make lp-build`) must not end up in it,
# and no tar-ignore pattern can name only this dist/ (an unanchored one drops every folder named dist).
# A release (a version without ~test) is not built while a picture's source is not confirmed (TC-PKG-14). The version
# is read when the recipe is expanded, so `make -n source` shows whether the check runs; a version that cannot be read
# counts as a release.
CHANGELOG_VERSION = $(shell dpkg-parsechangelog -S Version 2>/dev/null)

source:
	$(if $(wildcard dist),$(error dist/ exists: run `make clean` first, so its .deb files stay out of the source package))
	$(if $(findstring ~test,$(CHANGELOG_VERSION)),,python3 -I '$(TOP)/tools/unconfirmed_copyright.py')
	dpkg-buildpackage -S -us -uc -d

# HEAD, as `git archive` gives it, uploaded as <v>~test<N>-0caramos1 to the test PPA, as caramos-ota's test builds
# are (plan-phase-2e.md Task 5; until then they went to the main PPA, owner decision 20/12, when there was no test
# PPA). The version changes only in the copy: test versions are never committed. tools/build/stamp_test_build.py
# stamps it, the one stamping implementation of every branch build (tools/build/README.md), and refuses (exit 2) a
# base that has a ~ or cannot be read. The recipe uploads no source but caramos-desktop (written out, not $(PACKAGE),
# which the command line can change), and the .changes must be of exactly this N. Before signing, caramos-ota's
# tools/test-ppa-exists.py must find the test PPA on Launchpad: a PPA that does not exist, or no answer, refuses. The
# PPA is written out here, not taken from a variable, and dput reads only the system's /etc/dput.cf: a [ppa] stanza in
# the person's own ~/.dput.cf would decide where "ppa:" uploads go. GPG_TTY lets gpg ask for the passphrase in this
# terminal when `make -C packages/caramos-ota gpg-unlock` did not run first.
upload-test: export GPG_TTY ?= $(shell tty -s && tty)
upload-test:
	$(if $(TEST_N_VALID),,$(error Usage: make upload-test N=<n> with <n> a positive integer: version <v>~test<n>-0caramos1))
	tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && \
	  git -C '$(TOP)' archive HEAD packages/$(PACKAGE) | tar -x -C "$$tree" && \
	  python3 -I '$(TOP)/tools/build/stamp_test_build.py' --tree "$$tree" --n '$(TEST_N)' && \
	  cd "$$tree/packages/$(PACKAGE)" && \
	  dpkg-buildpackage -S -us -uc -d && \
	  changes=$$(printf '%s\n' ../$(PACKAGE)_*_source.changes) && \
	  version=$$(sed -n 's/^Version: //p' "$$changes") && \
	  if [[ "$$version" != *'~test$(TEST_N)-0caramos1' ]]; then \
	    echo "Error: $$changes is version $$version, not ~test$(TEST_N)-0caramos1" >&2; exit 1; fi && \
	  source=$$(sed -n 's/^Source: //p' "$$changes") && \
	  if [[ "$$source" != caramos-desktop ]]; then \
	    echo "Error: $$changes is the source $$source, not caramos-desktop" >&2; exit 1; fi && \
	  if python3 -I '$(TOP)/packages/caramos-ota/tools/test-ppa-exists.py'; then ppa=0; else ppa=$$?; fi && \
	  if [[ "$$ppa" == 1 ]]; then \
	    echo 'Error: ppa:vietnamlinuxfamily/caram-os-test does not exist yet: the owner creates it first' >&2; exit 1; fi && \
	  if [[ "$$ppa" != 0 ]]; then \
	    echo 'Error: Launchpad did not answer about ppa:vietnamlinuxfamily/caram-os-test: try again later' >&2; \
	    exit 1; fi && \
	  debsign -k'$(GPG_KEY)' "$$changes" && \
	  dput -c /etc/dput.cf ppa:vietnamlinuxfamily/caram-os-test "$$changes"

clean:
	rm -rf dist
	dh_clean
	rm -f $(foreach b,$(BINARIES),../$(b)_*_all.deb) ../$(PACKAGE)_*.dsc ../$(PACKAGE)_*.tar.* \
	  ../$(PACKAGE)_*.buildinfo ../$(PACKAGE)_*.changes
