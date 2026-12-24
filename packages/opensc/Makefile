SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := opensc
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
BUILD_IMAGE ?= ubuntu:24.04

# Ubuntu 24.04's OpenSC (noble-updates), and this package's version on top of it: higher, so that apt prefers the
# PPA's. An Ubuntu update of opensc (0.25.0~rc1-1ubuntu0.3 or later) sorts higher again and replaces it; then this
# package has to be made again on top of that update (UBUNTU_VERSION, VERSION, the SHA-256 pins) or dropped (README).
UBUNTU_VERSION := 0.25.0~rc1-1ubuntu0.2
VERSION := 0.25.0~rc1-1ubuntu0.2+caramos1
ORIG := $(PACKAGE)_0.25.0~rc1.orig.tar.gz
UBUNTU_DSC := $(PACKAGE)_$(UBUNTU_VERSION).dsc
UBUNTU_DEBIAN := $(PACKAGE)_$(UBUNTU_VERSION).debian.tar.xz
# Ubuntu's source files from the Launchpad librarian, pinned by SHA-256 (the same files `apt-get source` gives).
LIBRARIAN := https://launchpad.net/ubuntu/+archive/primary/+sourcefiles/$(PACKAGE)/$(UBUNTU_VERSION)
SHA256_DSC := dda99b1c913e1e2716e35f38bee8919f10f0dd31610ae6ec563b567417ce00da
SHA256_ORIG := dfbc7379291047f8c218b7d2e12a73f9c8e68a837124bfc8e3bce816d96d406e
SHA256_DEBIAN := a1c257dfc3e5683aee9211be7356e0b1ecf0c953020ff0e427bd607bffa28492

# Applied in this order after Ubuntu's own patches (README: what each one does and its upstream status).
PATCHES := caramos-0001-epass2003-pin-info-backport-867f25a4.patch \
	caramos-0002-sm-retry-after-6988-ca31e3b1.patch \
	caramos-0003-epass2003-reestablish-sm-64184620.patch \
	caramos-0004-sm-check-open-on-retry-bf9e8190.patch \
	caramos-0005-epass2003-mscp-pkcs15-emulator-pr3835.patch

BUILD := build
UBUNTU := $(BUILD)/ubuntu
UID_GID := $(shell id -u):$(shell id -g)
# DEB_BUILD_EXTRA= (empty) runs upstream's tests too; Launchpad runs them anyway.
DEB_BUILD_EXTRA ?= nocheck

.PHONY: help print-version fetch source deb upload upload-test clean

help:
	@printf '%s\n' 'opensc: Ubuntu 24.04 OpenSC that reads Vietnamese CA tokens (ePass2003 ENTERSAFE-ESPK) and reports PIN tries' '' \
	  '  make fetch       Download Ubuntu'"'"'s $(UBUNTU_VERSION) source from Launchpad and check its SHA-256 (build/ubuntu/)' \
	  '  make source      Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb         Build the .debs from that source package in an Ubuntu 24.04 container (build/debs/)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version, for the release'"'"'s package list (one line)' \
	  '  make clean       Remove build/'

# One line, `<source> <version>`: caramos-ota's tools/ppa-packages.py lists this version in a release.
print-version:
	@printf '%s %s\n' '$(PACKAGE)' '$(VERSION)'

fetch:
	mkdir -p $(UBUNTU)
	for file in $(UBUNTU_DSC) $(ORIG) $(UBUNTU_DEBIAN); do \
	  test -f "$(UBUNTU)/$$file" || { curl -fsSL -o "$(UBUNTU)/$$file.part" "$(LIBRARIAN)/$$file" \
	    && mv "$(UBUNTU)/$$file.part" "$(UBUNTU)/$$file"; }; \
	done
	cd $(UBUNTU) && printf '%s  %s\n' $(SHA256_DSC) $(UBUNTU_DSC) $(SHA256_ORIG) $(ORIG) \
	  $(SHA256_DEBIAN) $(UBUNTU_DEBIAN) | sha256sum -c --quiet
	@echo "Ubuntu $(UBUNTU_VERSION) source verified"

# Ubuntu's source with the patches added to its debian/patches and a changelog entry for VERSION. dpkg-source -b
# applies every patch of the series and fails on any that does not apply. Files of an earlier run are overwritten.
source: fetch
	docker run --rm -v '$(CURDIR)':/pkg:ro -v '$(CURDIR)/$(BUILD)':/out $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /out" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; apt-get install -y -qq --no-install-recommends dpkg-dev devscripts xz-utils >/dev/null; \
	  mkdir -p /tmp/area; cp /out/ubuntu/* /tmp/area/; cd /tmp/area; \
	  dpkg-source -x $(UBUNTU_DSC) src >/dev/null; cd src; \
	  test "$$(dpkg-parsechangelog -S Version)" = "$(UBUNTU_VERSION)"; \
	  test "$$(cat debian/source/format)" = "3.0 (quilt)"; \
	  for patch in $(PATCHES); do cp /pkg/patches/$$patch debian/patches/; echo $$patch >> debian/patches/series; done; \
	  { printf "$(PACKAGE) ($(VERSION)) noble; urgency=medium\n\n"; cat /pkg/changelog-entry.txt; \
	    printf "\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  %s\n\n" "$$(date -R)"; \
	    cat debian/changelog; } > /tmp/changelog; mv /tmp/changelog debian/changelog; \
	  dpkg-buildpackage -S -sa -d -us -uc -nc > /out/source.log 2>&1 || { tail -30 /out/source.log; exit 1; }; \
	  cp ../$(PACKAGE)_$(VERSION).dsc ../$(PACKAGE)_$(VERSION).debian.tar.xz ../$(PACKAGE)_$(VERSION)_source.* \
	     ../$(ORIG) /out/'
	grep -E '^dpkg-source: info: applying caramos-' $(BUILD)/source.log
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)*

# The binary packages of build/'s source package, for a test in a VM (Launchpad builds the PPA's).
deb:
	test -f $(BUILD)/$(PACKAGE)_$(VERSION).dsc || { echo 'Run: make source' >&2; exit 1; }
	rm -rf $(BUILD)/debs; mkdir -p $(BUILD)/debs
	docker run --rm -v '$(CURDIR)/$(BUILD)':/build $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /build" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; apt-get install -y -qq --no-install-recommends dpkg-dev >/dev/null; \
	  cd /tmp; dpkg-source -x /build/$(PACKAGE)_$(VERSION).dsc src >/dev/null; cd src; \
	  apt-get build-dep -y -qq . >/dev/null 2>&1; \
	  DEB_BUILD_OPTIONS="$(DEB_BUILD_EXTRA) parallel=$$(nproc)" dpkg-buildpackage -b -us -uc > /build/deb.log 2>&1 \
	    || { tail -40 /build/deb.log; exit 1; }; \
	  cp ../*.deb /build/debs/; cp ../*.ddeb /build/debs/ 2>/dev/null || true'
	@ls -1 $(BUILD)/debs

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' opensc --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' opensc --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf $(BUILD)
