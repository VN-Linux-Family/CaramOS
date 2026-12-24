SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := evdi
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
# Only for resolute: noble's evdi builds on noble's kernels (README.md).
SERIES_DEFAULT := resolute
include $(TOP)/packages/series.mk
ifeq ($(SERIES),noble)
$(error evdi is not built for noble: README.md says why)
endif

# Debian's 1.15.1, unchanged: Ubuntu 26.04's 1.14.15+dfsg-0ubuntu1 does not build for Linux 7.3, this one does. Debian's
# packaging and Ubuntu's differ only in the maintainer field and the changelog. Pinned by SHA-256, from Launchpad's copy
# of Debian, which keeps every version. UBUNTU_VERSION is the name ubuntu-source.mk and tools/qa/rebuild_alerts.py read.
UBUNTU_VERSION := 1.15.1+dfsg-1
# "caramos1" without a +: higher than Debian's and than an Ubuntu sync (-1build1), lower than an Ubuntu change of it
# (-1ubuntu1) and than -2.
VERSION := 1.15.1+dfsg-1caramos1
SOURCE_URL := https://launchpad.net/debian/+archive/primary/+sourcefiles/$(PACKAGE)/$(UBUNTU_VERSION)
UBUNTU_FILES := \
	aa4ebfda0f71255f5b31a4dab73536207769ec0969f547a79d5c2610487ee4b8:evdi_1.15.1+dfsg-1.dsc \
	71f3086de759f3b94d19008985062f5797750d387626b96ee5a9ecb67f108edc:evdi_1.15.1+dfsg.orig.tar.xz \
	48384868c6676711baa6a4a240002ebb31a59b4de7d4f9c8fdcaaac1ffb0bc1e:evdi_1.15.1+dfsg-1.debian.tar.xz
PATCHES :=
CHANGELOG_ENTRY := changelog-entry.txt
KERNELS ?= 7.0.0-56-generic 7.3.0-23-generic

.PHONY: help test upload upload-test clean

help:
	@printf '%s\n' 'evdi: the DisplayLink kernel module for CaramOS 2.x, Debian'"'"'s $(UBUNTU_VERSION) built again' '' \
	  '  make fetch        Download Debian'"'"'s source and check its SHA-256 (build/resolute/ubuntu/)' \
	  '  make source       Build the source package for the PPA (build/resolute/*.dsc, *_source.changes)' \
	  '  make deb          Build the .debs from it in a container (build/resolute/debs/)' \
	  '  make test         Build the module for $(KERNELS) with their real headers' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version (one line)'

include $(TOP)/packages/ubuntu-source.mk

# The module for each kernel of CaramOS 2.x, with Ubuntu 26.04's real headers (tests/kernels.sh).
test:
	test -n "$$(ls $(BUILD)/debs/evdi-dkms_$(VERSION)_all.deb 2>/dev/null)" || { echo 'Run: make deb' >&2; exit 1; }
	docker run --rm --memory 2g -v '$(CURDIR)/$(BUILD)/debs':/debs:ro -v '$(CURDIR)/tests':/tests:ro \
	  -e KERNELS='$(KERNELS)' $(BUILD_IMAGE) bash /tests/kernels.sh

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' evdi --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' evdi --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf build
