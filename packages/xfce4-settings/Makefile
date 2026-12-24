SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := xfce4-settings
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
# Only for resolute (Linux Mint 27, CaramOS 2.x): a computer on noble has xfce4-settings 4.18, which has neither fault.
SERIES_DEFAULT := resolute
include $(TOP)/packages/series.mk
ifeq ($(SERIES),noble)
$(error xfce4-settings is not built for noble: README.md says why)
endif

# Ubuntu 26.04's source package xfce4-settings 4.20.1-1ubuntu2 (resolute) on Launchpad, pinned by the SHA-256s in its
# .dsc. debian/ here is its debian/ (two patches of Debian's and Ubuntu's) plus our patches and the changelog entry of
# this package; `make ubuntu-diff` shows the difference. The changelog says resolute and has a number of its own, so
# nothing is stamped (series.mk). An Ubuntu update of xfce4-settings (4.20.1-1ubuntu3) sorts higher than
# 4.20.1-1ubuntu2+caramosN and replaces this package; then it has to be made again on top of that update.
UBUNTU_VERSION := 4.20.1-1ubuntu2
LP_FILES := https://launchpad.net/ubuntu/+archive/primary/+sourcefiles/$(PACKAGE)/$(UBUNTU_VERSION)
ORIG_SHA256 := fd0d602853ea75d94024e5baae2d2bf5ca8f8aa4dad7bfd5d08f9ff8afee77b2
UBUNTU_DEBIAN_SHA256 := ed7b16b9fb0692baf850bcf03c484486840d9c40901b3b1b8b508b2d5c893248

VERSION := $(shell dpkg-parsechangelog -S Version)
UPSTREAM_VERSION := $(shell dpkg-parsechangelog -S Version | sed 's/-[^-]*$$//')
BUILD := $(SERIES_BUILD_DIR)
ORIG := $(BUILD)/$(PACKAGE)_$(UPSTREAM_VERSION).orig.tar.bz2
UBUNTU_DEBIAN := $(BUILD)/$(PACKAGE)_$(UBUNTU_VERSION).debian.tar.xz
TREE := $(BUILD)/$(PACKAGE)-$(UPSTREAM_VERSION)
UID_GID := $(shell id -u):$(shell id -g)

.PHONY: help orig ubuntu-diff tree source deb test upload upload-test clean

help:
	@printf '%s\n' 'xfce4-settings: Xfce'"'"'s settings for CaramOS 2.x: a display scale that Vietnamese can type, and screenshots that stay' '' \
	  '  make orig         Download the pinned upstream tarball from Launchpad ($(BUILD)/*.orig.tar.bz2)' \
	  '  make ubuntu-diff  Show how debian/ differs from Ubuntu $(UBUNTU_VERSION)'"'"'s' \
	  '  make source       Build the source package ($(BUILD)/*.dsc, *_source.changes)' \
	  '  make deb          Build the .debs in an Ubuntu 26.04 container ($(BUILD)/*.deb)' \
	  '  make test         The scale field and the kept pictures: wrong with Ubuntu'"'"'s build, right with ours' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean        Remove build/'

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

ubuntu-diff: $(UBUNTU_DEBIAN)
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
	docker run --rm --memory 2g -v '$(CURDIR)/$(BUILD):/build' $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /build" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; \
	  apt-get install -y -qq --no-install-recommends build-essential devscripts equivs fakeroot >/dev/null; \
	  cd /tmp && mk-build-deps -i -r -t "apt-get -y -qq --no-install-recommends" \
	    "/build/$(PACKAGE)-$(UPSTREAM_VERSION)/debian/control" >/dev/null; \
	  cd "/build/$(PACKAGE)-$(UPSTREAM_VERSION)" && dpkg-buildpackage -b -us -uc'
	@ls -1 $(BUILD)/*_$(VERSION)_*.deb

test:
	printf '%s\n' '$(VERSION)' > '$(BUILD)/version'
	docker run --rm --memory 2g -v '$(CURDIR)/tests:/tests:ro' -v '$(CURDIR)/$(BUILD):/debs:ro' $(BUILD_IMAGE) \
	  /tests/in-container.sh

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' xfce4-settings --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' xfce4-settings --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf build
