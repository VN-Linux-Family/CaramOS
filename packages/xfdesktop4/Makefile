SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := xfdesktop4
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk

.PHONY: help upload upload-test clean

help:
	@printf '%s\n' 'xfdesktop4: the Xfce desktop, with "New > Folder" and the documents in its right-click menu' '' \
	  '  make orig         Download the pinned upstream tarball from Launchpad (build/*.orig.tar.bz2)' \
	  '  make ubuntu-diff  Show how debian/ differs from Ubuntu $(UBUNTU_VERSION)'"'"'s' \
	  '  make source       Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb          Build the .debs in a container (build/*.deb)' \
	  '  make test         Check that a Vietnamese session has no English words left (needs gettext, dpkg-dev)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean        Remove build/'

ifneq ($(SERIES),noble)
# Resolute has this package itself: its source, with our patch.
include series/$(SERIES)/recipe.mk
include $(TOP)/packages/ubuntu-source.mk
else

# Ubuntu 24.04's source package xfdesktop4 4.18.1-1build3 on Launchpad, pinned by the SHA-256s in its .dsc. debian/ here
# is its debian/ (no patches of its own) plus debian/patches and the changelog entry of this package; `make ubuntu-diff`
# shows the difference. An Ubuntu update of xfdesktop4 (4.18.1-1ubuntu0.x, 4.18.1-1build4) sorts higher than
# 4.18.1-1build3+caramosN and replaces this package; then it has to be made again on top of that update.
UBUNTU_VERSION := 4.18.1-1build3
LP_FILES := https://launchpad.net/ubuntu/+archive/primary/+sourcefiles/$(PACKAGE)/$(UBUNTU_VERSION)
ORIG_SHA256 := ef9268190c25877e22a9ff5aa31cc8ede120239cb0dfca080c174e7eed4ff756
UBUNTU_DEBIAN_SHA256 := 508cfa9473e66fed45873f4391d45a4e8f0d9f6105e15e8fc47990b76cfc4ca7
UBUNTU_DSC_SHA256 := beabdfb25f178ccf2a4dfc11a3f7573c48386b6180e0ac679b68c483837b86f4

VERSION := $(shell dpkg-parsechangelog -S Version)
UPSTREAM_VERSION := $(shell dpkg-parsechangelog -S Version | sed 's/-[^-]*$$//')
BUILD := $(SERIES_BUILD_DIR)
ORIG := $(BUILD)/$(PACKAGE)_$(UPSTREAM_VERSION).orig.tar.bz2
UBUNTU_DEBIAN := $(BUILD)/$(PACKAGE)_$(UBUNTU_VERSION).debian.tar.xz
UBUNTU_DSC := $(BUILD)/$(PACKAGE)_$(UBUNTU_VERSION).dsc
TREE := $(BUILD)/xfdesktop-$(UPSTREAM_VERSION)
UID_GID := $(shell id -u):$(shell id -g)

.PHONY: orig ubuntu-diff tree source deb test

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
	    "/build/xfdesktop-$(UPSTREAM_VERSION)/debian/control" >/dev/null; \
	  cd "/build/xfdesktop-$(UPSTREAM_VERSION)" && dpkg-buildpackage -b -us -uc'
	@ls -1 $(BUILD)/*_$(VERSION)_*.deb

test: tree
	cd '$(TREE)' && dpkg-source --before-build .
	python3 -B tests/test_vietnamese.py '$(TREE)'
	python3 -B tests/test_second_screen.py

endif

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' xfdesktop4 --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' xfdesktop4 --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf $(BUILD)
