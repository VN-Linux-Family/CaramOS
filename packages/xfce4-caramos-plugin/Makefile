SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := xfce4-caramos-plugin
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk

# A native package: its source is this folder. The build happens in a copy under build/, so this folder stays clean.
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
BUILD := $(SERIES_BUILD_DIR)
TREE := $(BUILD)/$(PACKAGE)-$(VERSION)
UID_GID := $(shell id -u):$(shell id -g)

.PHONY: help tree source deb upload upload-test clean

help:
	@printf '%s\n' 'xfce4-caramos-plugin: the CaramOS Control Center button of the CaramOS Xfce taskbar' '' \
	  '  make source   Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb      Build the .deb in a container (build/*.deb)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean    Remove build/'

tree:
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)'
	cp -a debian src data po tests '$(TREE)/'
	$(call stamp-series,$(TREE))

source: tree
	cd '$(TREE)' && dpkg-buildpackage -S -d -us -uc
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)*

deb: tree
	docker run --rm -v '$(CURDIR)/$(BUILD):/build' $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /build" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; \
	  apt-get install -y -qq --no-install-recommends build-essential devscripts equivs fakeroot >/dev/null; \
	  cd /tmp && mk-build-deps -i -r -t "apt-get -y -qq --no-install-recommends" \
	    "/build/$(PACKAGE)-$(VERSION)/debian/control" >/dev/null; \
	  cd "/build/$(PACKAGE)-$(VERSION)" && dpkg-buildpackage -b -us -uc'
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)_*.deb

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' xfce4-caramos-plugin --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' xfce4-caramos-plugin --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf $(BUILD)
