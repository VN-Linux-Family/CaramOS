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

# What the conversion of a whole computer installs (tests/whole.py): the packages of this checkout, stamped as
# pr-checks.yml stamps them. Built by caramos-desktop into build/desktop-debs here (its own dist/ stays as it is), unless
# both variables are given (absolute paths).
DESKTOP := $(abspath $(CURDIR)/../caramos-desktop)
DESKTOP_DEBS := $(CURDIR)/$(BUILD)/desktop-debs
WHOLE_DEBS = export CARAMOS_CONVERT_DEB='$(CURDIR)/$(DEB)' PYTHONPATH='$(CURDIR)/src:$(DESKTOP_TESTS)'; \
  if [ -z "$${CARAMOS_DESKTOP_DEBS:-}" ] || [ -z "$${CARAMOS_OTA_DEB:-}" ]; then \
    env -u CARAMOS_OTA_DEB $(MAKE) -C '$(DESKTOP)' test-debs TEST_DEBS_DIR='$(DESKTOP_DEBS)'; \
    export CARAMOS_DESKTOP_DEBS='$(DESKTOP_DEBS)'; \
    CARAMOS_OTA_DEB=$$(printf '%s\n' '$(DESKTOP_DEBS)'/ota/caramos-ota_*_all.deb); export CARAMOS_OTA_DEB; \
  fi
# One test file may run this long before tools/run_tests.py ends it and names it: well below the 20 minutes of the job
# `convert` in pr-checks.yml, which would end it from outside, with a log that names nothing.
TEST_FILE_TIMEOUT ?= 900

# The script of the one line on the website (web/install-caramos-mint.sh, filled): from the very file that is published.
# URL is the address of that file; WEB_DEB the file, by default the one `make deb` built here.
WEB_DEB ?= $(DEB)
URL ?=
WEB_SCRIPT := $(BUILD)/install-caramos-mint.sh

.PHONY: help tree test-deb test test-cuts deb web clean

help:
	@printf '%s\n' 'caramos-convert: turns a Linux Mint 22.x computer into CaramOS' '' \
	  '  make test     Build the .deb on this machine, then run tests/ (needs packages/caramos-desktop beside it)' \
	  '  make test-cuts  Build the same, then cut the power at every point of a whole conversion (PART=1/4: a quarter of them)' \
	  '  make deb      Build the .deb in an Ubuntu 24.04 container and check it with lintian (build/*.deb)' \
	  '  make web URL=https://…/caramos-convert_<version>_all.deb' \
	  '               Fill the script of the website from that .deb (WEB_DEB=…), into $(WEB_SCRIPT)' \
	  '  make clean    Remove build/' '' \
	  'It never goes to the PPA: a Linux Mint computer does not have the PPA yet (README.md).'

tree:
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)'
	cp -a apt apt-resolute data debian src support '$(TREE)/'
	rm '$(TREE)/src/caramos_convert/runner'
	cp -a '$(RUNNER)' '$(TREE)/src/caramos_convert/runner'
	# Python leaves them when a module was tried from here; in the package they would be files of nobody's making.
	find '$(TREE)' -name __pycache__ -prune -exec rm -r {} +

# Not dpkg-buildpackage: at its end it writes a .buildinfo, which nobody needs here and which took 94 of the 103 seconds
# of the job on GitHub. The variable says what it reads from debian/control (Rules-Requires-Root).
test-deb: tree
	cd '$(TREE)' && dpkg-checkbuilddeps && DEB_RULES_REQUIRES_ROOT=no debian/rules binary

# GTK of Ubuntu 26.04 reads each picture inside bwrap, and a window without its pictures ends the program. Where bwrap is
# there but refused, as in a container, the stand-in of the Xfce plugins' tests takes its place (its bwrap says how).
NO_SANDBOX := $(abspath $(CURDIR)/../xfce4-caramos-plugin/tests/no-sandbox)
SANDBOX = if command -v bwrap >/dev/null && ! bwrap --unshare-all --ro-bind / / true 2>/dev/null; then \
    export PATH='$(NO_SANDBOX)'":$$PATH"; \
  fi

test: test-deb
	$(SANDBOX); $(WHOLE_DEBS); python3 -B '$(DESKTOP)/tools/run_tests.py' --file-timeout $(TEST_FILE_TIMEOUT)

# Not run for every pull request: .github/workflows/convert-cuts.yml.
test-cuts: test-deb
	$(WHOLE_DEBS); cd tests && CARAMOS_SWEEPS=all CARAMOS_SWEEPS_PART='$(PART)' python3 -B -m unittest -v test_cuts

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

web:
	web/fill.sh '$(WEB_DEB)' '$(URL)' '$(WEB_SCRIPT)'

clean:
	rm -rf $(BUILD)
