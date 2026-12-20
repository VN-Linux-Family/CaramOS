SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-desktop
BINARIES := caramos-desktop-cinnamon caramos-desktop-xfce caramos-settings-common caramos-settings-cinnamon \
  caramos-settings-xfce caramos-branding
TOP := $(abspath $(CURDIR)/../..)

.PHONY: help lp-build build source clean

help:
	@printf '%s\n' 'caramos-desktop: the CaramOS desktop packages (docs/caramos-1.7-packages/)' '' \
	  '  make lp-build  Build the committed HEAD like Launchpad (no network), run lintian, .deb files in dist/' \
	  '  make build     Build the .deb files from this folder (../*.deb)' \
	  '  make source    Build the source package for the PPA (../*.dsc, ../*_source.changes)' \
	  '  make clean     Remove dist/ and the build output'

# The source package of HEAD, as `git archive` gives it, built the way Launchpad's builder does.
lp-build:
	tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && \
	  git -C '$(TOP)' archive HEAD packages/$(PACKAGE) | tar -x -C "$$tree" && \
	  rm -rf dist && \
	  LINTIAN=1 '$(TOP)/.github/scripts/launchpad-like-build.sh' "$$tree" $(PACKAGE) '$(CURDIR)/dist'

build:
	dpkg-buildpackage -us -uc -b

source:
	dpkg-buildpackage -S -us -uc -d

clean:
	rm -rf dist
	dh_clean
	rm -f $(foreach b,$(BINARIES),../$(b)_*_all.deb) ../$(PACKAGE)_*.dsc ../$(PACKAGE)_*.tar.* \
	  ../$(PACKAGE)_*.buildinfo ../$(PACKAGE)_*.changes
