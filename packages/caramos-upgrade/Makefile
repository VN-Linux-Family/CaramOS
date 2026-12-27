SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-upgrade
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
BUILD_IMAGE ?= ubuntu:24.04

# A native package: its source is this folder. The build happens in a copy under build/, so this folder stays clean.
VERSION := $(shell dpkg-parsechangelog -S Version)
BUILD := build
TREE := $(BUILD)/$(PACKAGE)-$(VERSION)
DEB := $(BUILD)/$(PACKAGE)_$(VERSION)_all.deb
UID_GID := $(shell id -u):$(shell id -g)
CONVERT := $(abspath $(CURDIR)/../caramos-convert)
DESKTOP := $(abspath $(CURDIR)/../caramos-desktop)
TEST_FILE_TIMEOUT ?= 600
# More options of run_tests.py: `make test TEST_OPTIONS='--jobs 8 --part 1/2'`.
TEST_OPTIONS ?=

.PHONY: help tree source test-deb test deb check-mint-data upload upload-test clean

help:
	@printf '%s\n' 'caramos-upgrade: takes a CaramOS 1.x computer to CaramOS 2.x' '' \
	  '  make test             Build the .deb on this machine, then run tests/ (needs the two packages beside it)' \
	  '  make deb              Build the .deb in an Ubuntu 24.04 container and check it with lintian (build/*.deb)' \
	  '  make check-mint-data  Compare data/mint-27.json with the mintupgrade that Mint offers today' \
	  '  make source           Build the source package for a PPA, unsigned, as tools/release/upload.py does it' \
	  '  make upload           Check HEAD, build it, sign it and send it to the main PPA, for noble (asks to type the version)' \
	  '  make upload-test      The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean            Remove build/'

# src/caramos_convert is a link to the modules of caramos-convert, which has one more link in it. The package gets files:
# a source tree on Launchpad has nothing beside it.
tree:
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)'
	cp -a apt data debian '$(TREE)/'
	cp -rL --preserve=mode,timestamps src '$(TREE)/src'
	find '$(TREE)' -name __pycache__ -prune -exec rm -r {} +

# Never from this folder itself: the link would go into the source package, and debian/rules refuses it.
source: tree
	cd '$(TREE)' && dpkg-buildpackage -S -us -uc -d

test-deb: tree
	cd '$(TREE)' && dpkg-checkbuilddeps && DEB_RULES_REQUIRES_ROOT=no debian/rules binary

# The tests take the small apt repositories and the made-up computer of caramos-convert's.
test: test-deb
	CARAMOS_UPGRADE_DEB='$(CURDIR)/$(DEB)' PYTHONPATH='$(CURDIR)/src:$(CONVERT)/tests:$(DESKTOP)/tests' \
	  python3 -B '$(DESKTOP)/tools/run_tests.py' --file-timeout $(TEST_FILE_TIMEOUT) $(TEST_OPTIONS)

deb: tree
	docker run --rm --memory 2g -v '$(CURDIR)/$(BUILD):/build' $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /build" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; \
	  apt-get install -y -qq --no-install-recommends build-essential devscripts equivs fakeroot lintian >/dev/null; \
	  cd /tmp && mk-build-deps -i -r -t "apt-get -y -qq --no-install-recommends" \
	    "/build/$(PACKAGE)-$(VERSION)/debian/control" >/dev/null; \
	  cd "/build/$(PACKAGE)-$(VERSION)" && dpkg-buildpackage -b -us -uc; \
	  lintian --allow-root --display-info --fail-on error,warning "/$(DEB)"'
	@ls -l '$(DEB)'

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md). The
# release of a 1.x sends it in its chain of single packages (make upload-release at the top), the first time with 1.7.0.4.
upload:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-upgrade --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-upgrade --ppa test --n '$(N)' --key '$(GPG_KEY)'

check-mint-data:
	python3 -I tools/mint_data.py check

clean:
	rm -rf $(BUILD)
