SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := fcitx5-lotus
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
# Only for resolute: a computer on noble keeps Lotus's own package, from Lotus's archive (README.md says why).
SERIES_DEFAULT := resolute
include $(TOP)/packages/series.mk
ifeq ($(SERIES),noble)
$(error fcitx5-lotus is not built for noble: README.md says why)
endif

# Lotus's release, GitHub's archive of its tag, pinned by its checksum. LOTUS_VERSION is the number of Lotus's own
# packages, the same in its archives for noble and for resolute.
LOTUS_VERSION := 7.1.2-1
VERSION := $(LOTUS_VERSION)$(SERIES_SUFFIX)
UPSTREAM_VERSION := $(firstword $(subst -, ,$(LOTUS_VERSION)))
UPSTREAM_URL := https://github.com/LotusInputMethod/fcitx5-lotus/archive/refs/tags/v$(UPSTREAM_VERSION).tar.gz
UPSTREAM_SHA256 := 2b3b304dcf3bb76ea1955828732c7d6fb0848776bafad675d84143a33428ba6b
CHANGELOG_DATE ?= $(shell date -R)

BUILD := $(SERIES_BUILD_DIR)
TARBALL := $(BUILD)/upstream/$(PACKAGE)-$(UPSTREAM_VERSION).tar.gz
TREE := $(BUILD)/$(PACKAGE)-$(VERSION)

.PHONY: help tree source deb upload upload-test

# `print-version` is in series.mk. The line `SERIES_DEFAULT := resolute` above says that this package is not noble's: caramos-ota's
# tools/ppa-packages.py and tools/release/ read it.
help:
	@printf '%s\n' 'fcitx5-lotus: Lotus for resolute, with a number above that of the build for noble' '' \
	  '  make source      Build the source package for the PPA (build/resolute/*.dsc, *_source.changes)' \
	  '  make deb         Build the .deb from it as Launchpad does, with lintian (build/resolute/debs/)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version (one line)'

$(TARBALL):
	mkdir -p '$(@D)'
	curl -fsSL -o '$@.part' '$(UPSTREAM_URL)'
	echo '$(UPSTREAM_SHA256)  $@.part' | sha256sum -c --quiet
	mv '$@.part' '$@'

# Lotus's own packaging lies in packaging/debian. Its source format is "3.0 (native)": one tarball, no orig. With a -
# in the number that is an error for lintian, and so is g++ among the Build-Depends; all are Lotus's own, so they are
# overridden, like the two of its .deb.
tree: $(TARBALL)
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)'
	tar -xzf '$(TARBALL)' -C '$(TREE)' --strip-components=1
	cp -a '$(TREE)/packaging/debian' '$(TREE)/debian'
	test "$$(dpkg-parsechangelog -l '$(TREE)/debian/changelog' -S Version)" = '$(LOTUS_VERSION)'
	{ printf '$(PACKAGE) ($(VERSION)) $(SERIES); urgency=medium\n\n'; cat changelog-entry.txt; \
	  printf '\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  %s\n\n' '$(CHANGELOG_DATE)'; \
	  cat '$(TREE)/packaging/debian/changelog'; } > '$(TREE)/debian/changelog'
	printf '$(PACKAGE) source: %s\n' malformed-debian-changelog-version \
	  build-depends-on-build-essential-package-without-using-version >> '$(TREE)/debian/source/lintian-overrides'
	printf '$(PACKAGE): %s\n' extended-description-is-empty 'lacks-ldconfig-trigger *liblotus-apphook.so*' \
	  >> '$(TREE)/debian/$(PACKAGE).lintian-overrides'

source: tree
	cd '$(TREE)' && dpkg-buildpackage -S -d -us -uc
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)*

deb: source
	LINTIAN=errors '$(TOP)/.github/scripts/launchpad-like-build.sh' '$(BUILD)/$(PACKAGE)_$(VERSION).dsc' '$(BUILD)/debs'

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' fcitx5-lotus --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' fcitx5-lotus --ppa test --n '$(N)' --key '$(GPG_KEY)'
