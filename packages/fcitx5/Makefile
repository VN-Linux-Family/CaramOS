SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := fcitx5
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk
# Ubuntu 24.04's fcitx5, and this package's version on top of it: higher, so that apt prefers the PPA's. An Ubuntu
# update of fcitx5 (5.1.7-1ubuntu0.x) sorts higher again and replaces it; then this package has to be made again on
# top of that update (UBUNTU_VERSION, VERSION).
UBUNTU_VERSION := 5.1.7-1build3
VERSION := 5.1.7-1build3+caramos2
# Ubuntu's source files, pinned by SHA-256 (the same files `apt-get source` gives).
UBUNTU_FILES := \
	dd57ecefe10bf56f8773eb266bb2f6407d3caf7c8949d3eb294e4b68cbf3433b:fcitx5_5.1.7-1build3.dsc \
	8a67003d0370dbeaef1c6a171044c6c8da0c24006bfd1c15b7c44ba488f0d3f2:fcitx5_5.1.7.orig.tar.xz \
	4d0efb9968e095692aebc6cc6c561701ceb08d760def432127bcfb5c5afbeac0:fcitx5_5.1.7.orig.tar.xz.asc \
	80e0a50e5f5a39d083b76ddc72277f90ab2f060a54e8a323f9a4915fdf7ad866:fcitx5_5.1.7-1build3.debian.tar.xz
PATCHES := caramos-tray-icon-without-focus.patch caramos-xsettings-ungrab-at-once.patch
CHANGELOG_ENTRY := changelog-entry.txt
ifneq ($(SERIES),noble)
include series/$(SERIES)/recipe.mk
endif

.PHONY: help upload upload-test

help:
	@printf '%s\n' 'fcitx5: Ubuntu'"'"'s fcitx5: the tray shows the input method in use (Lotus V at login), no freeze at theme changes' '' \
	  '  make source      Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb         Build the .debs from it in a container (build/debs/)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make print-version  The source and its version, for the release'"'"'s package list (one line)'

# In series.mk. caramos-ota's tools/ppa-packages.py looks for this line in a folder without debian/.
print-version:

include $(TOP)/packages/ubuntu-source.mk

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' fcitx5 --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' fcitx5 --ppa test --n '$(N)' --key '$(GPG_KEY)'
