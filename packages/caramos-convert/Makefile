SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-convert
BUILD_IMAGE ?= ubuntu:24.04

# A native package: its source is this folder. The build happens in a copy under build/, so this folder stays clean.
VERSION := $(shell dpkg-parsechangelog -S Version)
BUILD := build
TREE := $(BUILD)/$(PACKAGE)-$(VERSION)
DEB := $(BUILD)/$(PACKAGE)_$(VERSION)_all.deb
UID_GID := $(shell id -u):$(shell id -g)
# The conversion of an account, as caramos-settings-common installs it: homes.py looks at its places before the yes.
# In this folder it is a link (src/caramos_convert/runner), in the package a copy.
RUNNER := $(abspath $(CURDIR)/../caramos-desktop/payload/caramos-settings-common/usr/lib/caramos/caramos_user_steps)
# The fake root and the fake packages (harness.py, fakepkg.py), which a built source tree does not have.
DESKTOP_TESTS := $(abspath $(CURDIR)/../caramos-desktop/tests)

.PHONY: help tree test-deb test deb clean

help:
	@printf '%s\n' 'caramos-convert: turns a Linux Mint 22.x computer into CaramOS' '' \
	  '  make test     Build the .deb on this machine, then run tests/ (needs packages/caramos-desktop beside it)' \
	  '  make deb      Build the .deb in an Ubuntu 24.04 container and check it with lintian (build/*.deb)' \
	  '  make clean    Remove build/' '' \
	  'It never goes to the PPA: a Linux Mint computer does not have the PPA yet (README.md).'

tree:
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)'
	cp -a apt data debian src support '$(TREE)/'
	rm '$(TREE)/src/caramos_convert/runner'
	cp -a '$(RUNNER)' '$(TREE)/src/caramos_convert/runner'
	# Python leaves them when a module was tried from here; in the package they would be files of nobody's making.
	find '$(TREE)' -name __pycache__ -prune -exec rm -r {} +

# Not dpkg-buildpackage: at its end it writes a .buildinfo, which nobody needs here and which took 94 of the 103 seconds
# of the job on GitHub. The variable says what it reads from debian/control (Rules-Requires-Root).
test-deb: tree
	cd '$(TREE)' && dpkg-checkbuilddeps && DEB_RULES_REQUIRES_ROOT=no debian/rules binary

test: test-deb
	CARAMOS_CONVERT_DEB='$(CURDIR)/$(DEB)' PYTHONPATH='$(CURDIR)/src:$(DESKTOP_TESTS)' python3 -B -m unittest discover -s tests -v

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

clean:
	rm -rf $(BUILD)
