SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := xfce4-panel
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk

.PHONY: help test upload upload-test clean

help:
	@printf '%s\n' 'xfce4-panel: the Xfce panel, with old tray icons (XEmbed) in their place, and always there after a restart' '' \
	  '  make orig         Download the pinned upstream tarball from Launchpad (build/*.orig.tar.bz2)' \
	  '  make ubuntu-diff  Show how debian/ differs from Ubuntu $(UBUNTU_VERSION)'"'"'s' \
	  '  make source       Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb          Build the .debs in a container (build/*.deb)' \
	  '  make test         Old tray icons and restarts on a screen without a graphics card: wrong with Ubuntu'"'"'s build, right with build/*.deb' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean        Remove build/'

ifneq ($(SERIES),noble)
# Resolute has the panel itself: its source, with our patch.
include series/$(SERIES)/recipe.mk
include $(TOP)/packages/ubuntu-source.mk
DEBS := $(BUILD)/debs
else

# Ubuntu 24.04's source package xfce4-panel 4.18.4-1ubuntu0.1 (noble-updates) on Launchpad, pinned by the SHA-256s in its
# .dsc. debian/ here is its debian/ (three patches of Debian's and Ubuntu's) plus two patches and the changelog entries of this
# package; `make ubuntu-diff` shows the difference. An Ubuntu update of xfce4-panel (4.18.4-1ubuntu0.2) sorts higher than
# 4.18.4-1ubuntu0.1+caramosN and replaces this package; then it has to be made again on top of that update.
UBUNTU_VERSION := 4.18.4-1ubuntu0.1
LP_FILES := https://launchpad.net/ubuntu/+archive/primary/+sourcefiles/$(PACKAGE)/$(UBUNTU_VERSION)
ORIG_SHA256 := 32304f82094ea3779741f968dc851032d8790eb78f3aa01676520b96cfacfb54
UBUNTU_DEBIAN_SHA256 := 325207f1c8519b9b0a9cbb700129a8c5d2fcb2d9c7f9518022e08af31e92ee4a
UBUNTU_DSC_SHA256 := a4cdbffea62a865b178364511bbb01068f3d580ec7189ac2fb5685ab6928bac7

VERSION := $(shell dpkg-parsechangelog -S Version)
UPSTREAM_VERSION := $(shell dpkg-parsechangelog -S Version | sed 's/-[^-]*$$//')
BUILD := $(SERIES_BUILD_DIR)
ORIG := $(BUILD)/$(PACKAGE)_$(UPSTREAM_VERSION).orig.tar.bz2
UBUNTU_DEBIAN := $(BUILD)/$(PACKAGE)_$(UBUNTU_VERSION).debian.tar.xz
UBUNTU_DSC := $(BUILD)/$(PACKAGE)_$(UBUNTU_VERSION).dsc
TREE := $(BUILD)/xfce4-panel-$(UPSTREAM_VERSION)
UID_GID := $(shell id -u):$(shell id -g)
DEBS := $(BUILD)

.PHONY: orig ubuntu-diff tree source deb

# fetch(file, sha256)
define fetch
mkdir -p $(BUILD)
curl -fsSL --retry 5 --retry-all-errors --retry-delay 10 -o '$(1).part' '$(LP_FILES)/$(notdir $(1))'
echo '$(2)  $(1).part' | sha256sum -c --quiet
mv '$(1).part' '$(1)'
endef

orig: $(ORIG)

$(ORIG):
	$(call fetch,$@,$(ORIG_SHA256))

$(UBUNTU_DEBIAN):
	$(call fetch,$@,$(UBUNTU_DEBIAN_SHA256))

$(UBUNTU_DSC):
	$(call fetch,$@,$(UBUNTU_DSC_SHA256))

ubuntu-diff: $(UBUNTU_DEBIAN) $(UBUNTU_DSC)
	grep -q ' $(UBUNTU_DEBIAN_SHA256) .* $(notdir $(UBUNTU_DEBIAN))$$' '$(UBUNTU_DSC)'
	grep -q ' $(ORIG_SHA256) .* $(notdir $(ORIG))$$' '$(UBUNTU_DSC)'
	rm -rf '$(BUILD)/ubuntu' && mkdir -p '$(BUILD)/ubuntu'
	tar -xJf '$(UBUNTU_DEBIAN)' -C '$(BUILD)/ubuntu'
	diff -ruN '$(BUILD)/ubuntu/debian' debian || true

tree: $(ORIG)
	rm -rf '$(TREE)'
	tar -xjf '$(ORIG)' -C $(BUILD)
	cp -a debian '$(TREE)/'

source: tree
	cd '$(TREE)' && dpkg-buildpackage -S -sa -d -us -uc
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)*

deb: tree
	docker run --rm -v '$(CURDIR)/$(BUILD):/build' $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /build" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; \
	  apt-get install -y -qq --no-install-recommends build-essential devscripts equivs fakeroot >/dev/null; \
	  cd /tmp && mk-build-deps -i -r -t "apt-get -y -qq --no-install-recommends" \
	    "/build/xfce4-panel-$(UPSTREAM_VERSION)/debian/control" >/dev/null; \
	  cd "/build/xfce4-panel-$(UPSTREAM_VERSION)" && dpkg-buildpackage -b -us -uc'
	@ls -1 $(BUILD)/*_$(VERSION)_*.deb

endif

test:
	printf '%s\n' '$(VERSION)' > '$(DEBS)/version'
	docker run --rm --memory 2g -v '$(CURDIR)/tests:/tests:ro' -v '$(CURDIR)/$(DEBS):/debs:ro' $(BUILD_IMAGE) \
	  /tests/in-container.sh

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' xfce4-panel --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' xfce4-panel --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf $(BUILD)
