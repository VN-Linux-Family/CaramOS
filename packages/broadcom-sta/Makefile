SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := broadcom-sta
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
# Only for resolute: noble has Ubuntu's own 6.30.223.271-23ubuntu1.3, which builds on its kernels (README.md).
SERIES_DEFAULT := resolute
include $(TOP)/packages/series.mk
ifeq ($(SERIES),noble)
$(error broadcom-sta is not built for noble: README.md says why)
endif

# Debian's source (non-free), from Launchpad's copy of Debian, which keeps every version (Debian's pool drops a version
# once a newer one is in testing). Pinned by SHA-256. The name UBUNTU_VERSION is the one tools/qa/rebuild_alerts.py reads:
# the version that a newer one of Ubuntu must beat.
UBUNTU_VERSION := 6.30.223.271-33
# "caramos1" without a +: higher than Debian's -33 and an Ubuntu sync of it (-33build1), lower than an Ubuntu change of it
# (-33ubuntu1, -33ubuntu0.1) and than -34. With "+caramos1" an Ubuntu -33ubuntu1 would never arrive.
VERSION := 6.30.223.271-33caramos1
SOURCE_URL := https://launchpad.net/debian/+archive/primary/+sourcefiles/$(PACKAGE)/$(UBUNTU_VERSION)
DEBIAN_FILES := \
	3dc04b0560451de37f44a92c4e2440750e557e620cc85e54976c7921ed412002:broadcom-sta_6.30.223.271-33.dsc \
	8b539f173ab7092d34307b6306e22c6380df025a7f2483937374492a7aedb2dc:broadcom-sta_6.30.223.271.orig.tar.xz \
	0df0e46d17a6237bc4e1f2aadde127e56ac460d92c633f60972cfb19d24b92b2:broadcom-sta_6.30.223.271-33.debian.tar.xz
# Patches of the packaging (debian/), applied with patch -p1 to the unpacked source before the source package is made.
DEBIAN_PATCHES := patches/0001-modaliases.patch
CHANGELOG_DATE ?= $(shell date -R)

BUILD := $(SERIES_BUILD_DIR)
DEBIAN := $(BUILD)/debian
DSC := $(PACKAGE)_$(VERSION).dsc
NAMES := $(foreach file,$(DEBIAN_FILES),$(lastword $(subst :, ,$(file))))
UID_GID := $(shell id -u):$(shell id -g)
# The kernels of CaramOS 2.x that the module must build for: Mint 27's own and the one of generic-hwe-26.04-edge
# (caramos_ota/series.py). Their headers come from Ubuntu 26.04's archive.
KERNELS ?= 7.0.0-56-generic 7.3.0-23-generic

.PHONY: help fetch source deb test upload upload-test clean

help:
	@printf '%s\n' 'broadcom-sta: Broadcom'"'"'s Wi-Fi driver (wl) for CaramOS 2.x, Debian'"'"'s $(UBUNTU_VERSION) with a Modaliases field' '' \
	  '  make fetch        Download Debian'"'"'s source and check its SHA-256 (build/resolute/debian/)' \
	  '  make source       Build the source package for the PPA (build/resolute/*.dsc, *_source.changes)' \
	  '  make deb          Build the .deb from it as Launchpad does, with lintian (build/resolute/debs/)' \
	  '  make test         Build the module for $(KERNELS) with their real headers, and match the cards' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version (one line)'

fetch:
	mkdir -p $(DEBIAN)
	cd $(DEBIAN) && for file in $(DEBIAN_FILES); do name=$${file#*:}; \
	  test -f "$$name" || { curl -fsSL -o "$$name.part" "$(SOURCE_URL)/$$name" && mv "$$name.part" "$$name"; }; \
	  echo "$${file%%:*}  $$name" | sha256sum -c --quiet; done

# Debian's source with our patches of debian/ and our changelog entry on top. "3.0 (quilt)": Debian's own patches of the
# driver stay in debian/patches and are applied by dpkg-source, as before.
source: fetch
	docker run --rm -v '$(CURDIR)':/pkg:ro -v '$(CURDIR)/$(BUILD)':/out $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /out" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; apt-get install -y -qq --no-install-recommends dpkg-dev devscripts patch xz-utils >/dev/null; \
	  mkdir -p /tmp/area; cd /tmp/area; \
	  cp $(NAMES:%=/out/debian/%) .; \
	  dpkg-source -x $(firstword $(NAMES)) src >/dev/null; cd src; \
	  test "$$(dpkg-parsechangelog -S Version)" = "$(UBUNTU_VERSION)"; \
	  for patch in $(DEBIAN_PATCHES); do patch -p1 --fuzz=0 --no-backup-if-mismatch < /pkg/$$patch; done; \
	  { printf "$(PACKAGE) ($(VERSION)) $(SERIES); urgency=medium\n\n"; cat /pkg/changelog-entry.txt; \
	    printf "\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  %s\n\n" "$(CHANGELOG_DATE)"; \
	    cat debian/changelog; } > /tmp/changelog; mv /tmp/changelog debian/changelog; \
	  dpkg-buildpackage -S -sa -d -us -uc -nc > /out/source.log 2>&1 || { tail -30 /out/source.log; exit 1; }; \
	  cd ..; cp $(PACKAGE)_$(VERSION)* $(PACKAGE)_*.orig.* /out/'
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)*

deb:
	test -f '$(BUILD)/$(DSC)' || { echo 'Run: make source' >&2; exit 1; }
	LINTIAN=errors '$(TOP)/.github/scripts/launchpad-like-build.sh' '$(BUILD)/$(DSC)' '$(BUILD)/debs'

# tests/kernels.sh in Ubuntu 26.04 as root: the .deb, dkms and the headers of each kernel; the module is built for each,
# its aliases and the package's Modaliases field are matched with the four cards, and ubuntu-drivers is asked.
test:
	test -n "$$(ls $(BUILD)/debs/broadcom-sta-dkms_$(VERSION)_*.deb 2>/dev/null)" || { echo 'Run: make deb' >&2; exit 1; }
	docker run --rm --memory 2g -v '$(CURDIR)/$(BUILD)/debs':/debs:ro -v '$(CURDIR)/tests':/tests:ro \
	  -e KERNELS='$(KERNELS)' $(BUILD_IMAGE) bash /tests/kernels.sh

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' broadcom-sta --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' broadcom-sta --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf build
