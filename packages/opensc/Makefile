SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := opensc
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk

# Ubuntu 24.04's OpenSC (noble-updates), and this package's version on top of it: higher, so that apt prefers the
# PPA's. An Ubuntu update of opensc (0.25.0~rc1-1ubuntu0.3 or later) sorts higher again and replaces it; then this
# package has to be made again on top of that update (UBUNTU_VERSION, VERSION, the SHA-256 pins) or dropped (README).
UBUNTU_VERSION := 0.25.0~rc1-1ubuntu0.2
VERSION := 0.25.0~rc1-1ubuntu0.2+caramos1
# Ubuntu's source files from the Launchpad librarian, pinned by SHA-256 (the same files `apt-get source` gives).
UBUNTU_FILES := \
	dda99b1c913e1e2716e35f38bee8919f10f0dd31610ae6ec563b567417ce00da:opensc_0.25.0~rc1-1ubuntu0.2.dsc \
	dfbc7379291047f8c218b7d2e12a73f9c8e68a837124bfc8e3bce816d96d406e:opensc_0.25.0~rc1.orig.tar.gz \
	a1c257dfc3e5683aee9211be7356e0b1ecf0c953020ff0e427bd607bffa28492:opensc_0.25.0~rc1-1ubuntu0.2.debian.tar.xz

# Applied in this order after Ubuntu's own patches (README: what each one does and its upstream status).
PATCHES := patches/caramos-0001-epass2003-pin-info-backport-867f25a4.patch \
	patches/caramos-0002-sm-retry-after-6988-ca31e3b1.patch \
	patches/caramos-0003-epass2003-reestablish-sm-64184620.patch \
	patches/caramos-0004-sm-check-open-on-retry-bf9e8190.patch \
	patches/caramos-0005-epass2003-mscp-pkcs15-emulator-pr3835.patch

CHANGELOG_ENTRY := changelog-entry.txt
ifneq ($(SERIES),noble)
include series/$(SERIES)/recipe.mk
endif

.PHONY: help upload upload-test clean

help:
	@printf '%s\n' 'opensc: OpenSC that reads Vietnamese CA tokens (ePass2003 ENTERSAFE-ESPK) and reports PIN tries' '' \
	  '  make fetch       Download Ubuntu'"'"'s $(UBUNTU_VERSION) source from Launchpad and check its SHA-256 (build/ubuntu/)' \
	  '  make source      Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb         Build the .debs from that source package in a container (build/debs/)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version, for the release'"'"'s package list (one line)' \
	  '  make clean       Remove build/'

# In series.mk. caramos-ota's tools/ppa-packages.py looks for this line in a folder without debian/.
print-version:

include $(TOP)/packages/ubuntu-source.mk

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' opensc --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' opensc --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf $(BUILD)
