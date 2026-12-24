SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-canon-capt-libs
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
# Only for resolute: Ubuntu 24.04 has these libraries itself (README.md). The changelog names resolute and its number has
# no +26.04 ending: there is no build for noble to sort above.
SERIES_DEFAULT := resolute
include $(TOP)/packages/series.mk
ifeq ($(SERIES),noble)
$(error caramos-canon-capt-libs is not built for noble: README.md says why)
endif

VERSION := $(shell dpkg-parsechangelog -S Version)
# Ubuntu 24.04's .deb files, pinned by SHA-256. A security update of one of them in noble-security means a new version
# of this package with the new file (README.md, "Bản vá bảo mật"). The archive keeps a file while it is published;
# Launchpad keeps it for good, more slowly.
NOBLE_DEBS := \
	5cb11d66abf4a57b8347811d0dc7106d88b2b04f7de5cc9f44fdf33186337e65:pool/main/libx/libxml2/libxml2_2.9.14+dfsg-1.3ubuntu3.10_i386.deb \
	5fd821f55802bd0a5063a33c950be853d0f27f43da445dd2eb77ed8d6fb6192d:pool/main/i/icu/libicu74_74.2-1ubuntu3.3_i386.deb
ARCHIVE := http://archive.ubuntu.com/ubuntu
LAUNCHPAD := https://launchpad.net/ubuntu/+archive/primary/+files

BUILD := $(SERIES_BUILD_DIR)
NOBLE := $(BUILD)/noble
TREE := $(BUILD)/$(PACKAGE)-$(VERSION)
DSC := $(PACKAGE)_$(VERSION).dsc
UID_GID := $(shell id -u):$(shell id -g)

.PHONY: help fetch tree source deb test upload upload-test clean

help:
	@printf '%s\n' 'caramos-canon-capt-libs: the libraries of Ubuntu 24.04 that Canon'"'"'s CAPT driver 2.71 needs on CaramOS 2.x' '' \
	  '  make fetch        Download Ubuntu 24.04'"'"'s .deb files and check their SHA-256 (build/resolute/noble/)' \
	  '  make source       Build the source package for the PPA (build/resolute/*.dsc, *_source.changes)' \
	  '  make deb          Build the .deb from it as Launchpad does, with lintian (build/resolute/debs/)' \
	  '  make test CANON=<Canon'"'"'s tarball>  Canon'"'"'s driver with it in Ubuntu 26.04: apt, the monitors, a page' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version (one line)'

fetch:
	mkdir -p $(NOBLE)
	cd $(NOBLE) && for entry in $(NOBLE_DEBS); do path=$${entry#*:}; name=$${path##*/}; \
	  test -f "$$name" || curl -fsSL -o "$$name.part" "$(ARCHIVE)/$$path" \
	    || curl -fsSL -o "$$name.part" "$(LAUNCHPAD)/$$name"; \
	  [ ! -f "$$name.part" ] || mv "$$name.part" "$$name"; \
	  echo "$${entry%%:*}  $$name" | sha256sum -c --quiet; done

# "3.0 (native)": the source package is debian/ and the unchanged .deb files of Ubuntu in noble/.
tree: fetch
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)/noble'
	cp -a debian '$(TREE)/'
	cp $(NOBLE)/*.deb '$(TREE)/noble/'

source: tree
	cd '$(TREE)' && dpkg-buildpackage -S -d -us -uc
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)*

deb:
	test -f '$(BUILD)/$(DSC)' || { echo 'Run: make source' >&2; exit 1; }
	LINTIAN=errors '$(TOP)/.github/scripts/launchpad-like-build.sh' '$(BUILD)/$(DSC)' '$(BUILD)/debs'

# Canon's tarball is never in the repository (its licence): give the one Driver Check downloads (canon_capt.py,
# TARBALL_URL; its SHA-256 is checked).
test:
	test -n '$(CANON)' || { echo 'make test CANON=<linux-capt-drv-v271-uken.tar.gz>' >&2; exit 1; }
	test -f '$(BUILD)/debs/$(PACKAGE)_$(VERSION)_amd64.deb' || { echo 'Run: make deb' >&2; exit 1; }
	docker run --rm --memory 2g -v '$(abspath $(CANON))':/canon.tar.gz:ro -v '$(CURDIR)/$(BUILD)/debs':/debs:ro \
	  -v '$(CURDIR)/tests':/tests:ro -v '$(TOP)/packages/caramos-ota/usr/lib/systemd/system':/units:ro \
	  $(BUILD_IMAGE) bash /tests/canon.sh

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-canon-capt-libs --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-canon-capt-libs --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf build
