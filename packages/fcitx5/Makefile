SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := fcitx5
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
BUILD_IMAGE ?= ubuntu:24.04
# Ubuntu 24.04's fcitx5, and this package's version on top of it: higher, so that apt prefers the PPA's. An Ubuntu
# update of fcitx5 (5.1.7-1ubuntu0.x) sorts higher again and replaces it; then this package has to be made again on
# top of that update (UBUNTU_VERSION, VERSION).
UBUNTU_VERSION := 5.1.7-1build3
VERSION := 5.1.7-1build3+caramos2
PATCHES := caramos-tray-icon-without-focus.patch caramos-xsettings-ungrab-at-once.patch
BUILD := build
UID_GID := $(shell id -u):$(shell id -g)

.PHONY: help print-version source deb upload upload-test

help:
	@printf '%s\n' 'fcitx5: Ubuntu 24.04 fcitx5: the tray shows the input method in use (Lotus V at login), no freeze at theme changes' '' \
	  '  make source      Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb         Build the .debs from it in an Ubuntu 24.04 container (build/debs/)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version, for the release'"'"'s package list (one line)'

# One line, `<source> <version>`: caramos-ota's tools/ppa-packages.py lists this version in a release.
print-version:
	@printf '%s %s\n' '$(PACKAGE)' '$(VERSION)'

# Ubuntu's source of UBUNTU_VERSION, the patches added to its debian/patches, a changelog entry for VERSION. Files of an
# earlier run in build/ are overwritten.
source:
	mkdir -p $(BUILD)
	docker run --rm -v '$(CURDIR)':/pkg:ro -v '$(CURDIR)/$(BUILD)':/out $(BUILD_IMAGE) bash -euo pipefail -c '\
	  export DEBIAN_FRONTEND=noninteractive; \
	  sed -i "s/^Types: deb$$/Types: deb deb-src/" /etc/apt/sources.list.d/ubuntu.sources; \
	  apt-get update -qq; apt-get install -y -qq dpkg-dev devscripts >/dev/null; \
	  cd /tmp; apt-get source -qq --download-only $(PACKAGE)=$(UBUNTU_VERSION) >/dev/null 2>&1; \
	  dpkg-source -x $(PACKAGE)_$(UBUNTU_VERSION).dsc src >/dev/null; cd src; \
	  test "$$(dpkg-parsechangelog -S Version)" = "$(UBUNTU_VERSION)"; \
	  test "$$(cat debian/source/format)" = "3.0 (quilt)"; \
	  mkdir -p debian/patches; for p in $(PATCHES); do cp /pkg/$$p debian/patches/; echo $$p >> debian/patches/series; done; \
	  { printf "$(PACKAGE) ($(VERSION)) noble; urgency=medium\n\n"; cat /pkg/changelog-entry.txt; \
	    printf "\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  %s\n\n" "$$(date -R)"; \
	    cat debian/changelog; } > /tmp/changelog; mv /tmp/changelog debian/changelog; \
	  dpkg-buildpackage -S -sa -d -us -uc -nc > /out/source.log 2>&1 || { tail -30 /out/source.log; exit 1; }; \
	  cp ../$(PACKAGE)_$(VERSION).dsc ../$(PACKAGE)_$(VERSION).debian.tar.xz ../$(PACKAGE)_$(VERSION)_source.* \
	     ../$(PACKAGE)_5.1.7.orig.tar.xz* /out/; \
	  chown -R $(UID_GID) /out'
	@ls -1 $(BUILD)

# The binary packages of build/'s source, for a test in a VM (Launchpad builds the PPA's).
deb:
	test -f $(BUILD)/$(PACKAGE)_$(VERSION).dsc
	mkdir -p $(BUILD)/debs
	docker run --rm -v '$(CURDIR)/$(BUILD)':/build $(BUILD_IMAGE) bash -euo pipefail -c '\
	  export DEBIAN_FRONTEND=noninteractive; \
	  sed -i "s/^Types: deb$$/Types: deb deb-src/" /etc/apt/sources.list.d/ubuntu.sources; \
	  apt-get update -qq; apt-get install -y -qq dpkg-dev >/dev/null; \
	  cd /tmp; dpkg-source -x /build/$(PACKAGE)_$(VERSION).dsc src >/dev/null; cd src; \
	  apt-get build-dep -y -qq . >/dev/null 2>&1; \
	  DEB_BUILD_OPTIONS="nocheck parallel=$$(nproc)" dpkg-buildpackage -b -uc -us > /build/deb.log 2>&1 \
	    || { tail -30 /build/deb.log; exit 1; }; \
	  cp ../*.deb /build/debs/; chown -R $(UID_GID) /build'
	@ls -1 $(BUILD)/debs

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' fcitx5 --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' fcitx5 --ppa test --n '$(N)' --key '$(GPG_KEY)'
