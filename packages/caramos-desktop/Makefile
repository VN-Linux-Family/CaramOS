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
# TEST_DEBS_DIR: where `make test-debs` puts the .deb files; emptied first. caramos-convert's `make test` gives its own.
TEST_DEBS_DIR ?= $(CURDIR)/dist
# TEST_PART: K/N runs only part K of N of the test files, for N runners side by side (pr-checks.yml: 1/2 and 2/2).
TEST_PART ?= 1/1
# SERIES: the Ubuntu series that `make test` and `make test-debs` build for: this machine's, because the tests use its
# dpkg, patch and apt (tools/series.py). The other targets build what the changelog says.
SERIES ?= $(shell python3 -I tools/series.py here)
TEST_JOBS ?= $(shell n=$$(nproc); echo $$((n < 4 ? n : 4)))

.PHONY: help lp-build build test-debs test source upload upload-test clean

help:
	@printf '%s\n' 'caramos-desktop: the CaramOS desktop packages (docs/caramos-1.7-packages/)' '' \
	  '  make lp-build  Build the committed HEAD like Launchpad (no network), run lintian, .deb files in dist/' \
	  '  make build     Build the .deb files from this folder (../*.deb)' \
	  '  make test-debs Build the .deb files that the tests install into dist/ (TEST_DEBS_DIR), caramos-ota into dist/ota/' \
	  '  make test      Build the .deb files into dist/, then run tests/ (fake-root install, DPKG_ROOT lint), TEST_JOBS files at once (default min(4, cores)); TEST_PART=1/2 runs one half of the files' \
	  '  make source    Build the source package for the PPA (../*.dsc, ../*_source.changes)' \
	  '  make upload    Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test N=<n>  The same as <v>~test<n>-0caramos1 to the test PPA (caram-os-test), before' \
	  '                 caramos-ota with the same N. Uncommitted changes are left out' \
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
	$(if $(filter /%,$(TEST_DEBS_DIR)),,$(error TEST_DEBS_DIR must be an absolute path))
	rm -rf '$(TEST_DEBS_DIR)' && mkdir -p '$(TEST_DEBS_DIR)'
	tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && \
	  python3 -I '$(TOP)/tools/build/stamp_test_build.py' --repo '$(TOP)' --out "$$tree" --package $(PACKAGE) \
	    $(if $(OTA_DEB_GIVEN),,--package caramos-ota) --auto --series '$(SERIES)' && \
	  cd "$$tree/packages/$(PACKAGE)" && \
	  version=$$(dpkg-parsechangelog -S Version) && \
	  dpkg-buildpackage -us -uc -b && \
	  for f in $(foreach b,$(BINARIES),../$(b)_$${version}_all.deb) ../$(PACKAGE)_$${version}_*.buildinfo \
	    ../$(PACKAGE)_$${version}_*.changes; do if [ -e "$$f" ]; then mv "$$f" '$(TEST_DEBS_DIR)/'; fi; done \
	  $(if $(OTA_DEB_GIVEN),,&& cd "$$tree/packages/caramos-ota" && \
	    ota_version=$$(dpkg-parsechangelog -S Version) && \
	    DEB_BUILD_OPTIONS=nocheck dpkg-buildpackage -us -uc -b && \
	    mkdir '$(TEST_DEBS_DIR)/ota' && mv "../caramos-ota_$${ota_version}_all.deb" '$(TEST_DEBS_DIR)/ota/')

test: test-debs
	ota_deb='$(OTA_DEB_GIVEN)' && \
	  if [ -z "$$ota_deb" ]; then ota_deb=$$(printf '%s\n' '$(CURDIR)'/dist/ota/caramos-ota_*_all.deb); fi && \
	  CARAMOS_SERIES='$(SERIES)' CARAMOS_DESKTOP_DEBS=dist CARAMOS_OTA_DEB="$$ota_deb" python3 -B tools/run_tests.py --jobs $(TEST_JOBS) --file-timeout $(TEST_FILE_TIMEOUT) --part $(TEST_PART)

# The source package of this folder: dist/ (the .deb files of `make test` and `make lp-build`) must not end up in it,
# and no tar-ignore pattern can name only this dist/ (an unanchored one drops every folder named dist).
# A release (a version without ~test) is not built while a picture's source is neither confirmed nor accepted
# (TC-PKG-14, tools/unconfirmed_accepted.tsv). The version is read when the recipe is expanded, so
# `make -n source` shows whether the check runs; a version that cannot be read counts as a release.
CHANGELOG_VERSION = $(shell dpkg-parsechangelog -S Version 2>/dev/null)

source:
	$(if $(wildcard dist),$(error dist/ exists: run `make clean` first, so its .deb files stay out of the source package))
	$(if $(findstring ~test,$(CHANGELOG_VERSION)),,python3 -I '$(TOP)/tools/unconfirmed_copyright.py')
	dpkg-buildpackage -S -us -uc -d

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-desktop --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-desktop --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf dist
	dh_clean
	rm -f $(foreach b,$(BINARIES),../$(b)_*_all.deb) ../$(PACKAGE)_*.dsc ../$(PACKAGE)_*.tar.* \
	  ../$(PACKAGE)_*.buildinfo ../$(PACKAGE)_*.changes
