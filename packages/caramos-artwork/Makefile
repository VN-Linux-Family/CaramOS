SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-artwork
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)

.PHONY: help lp-build test source upload upload-test clean

help:
	@printf '%s\n' 'caramos-artwork: icons, font, pointer and theme of CaramOS (docs/caramos-1.7-packages/)' '' \
	  '  make test         Build the .deb of this folder into dist/, then run tests/' \
	  '                    (CARAMOS_ARTWORK_DEB=<file.deb> tests that one instead)' \
	  '  make lp-build     Build the committed HEAD like Launchpad (no network), run lintian, .deb in dist/' \
	  '  make source       Build the source package for the PPA (../*.dsc, ../*_source.changes; another series: dist/)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean        Remove dist/'

# The source package of HEAD, as `git archive` gives it, built the way Launchpad's builder does.
lp-build:
	tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && \
	  git -C '$(TOP)' archive HEAD packages/$(PACKAGE) | tar -x -C "$$tree" && \
	  rm -rf dist && \
	  LINTIAN=1 '$(TOP)/.github/scripts/launchpad-like-build.sh' "$$tree" $(PACKAGE) '$(CURDIR)/dist'

# Built in a copy: the package is 46,000 small files, and nothing of the build stays in this folder but the .deb.
# Not stamped ~test like caramos-desktop: the version names the content (README.md).
DEB_GIVEN := $(strip $(CARAMOS_ARTWORK_DEB))

test:
	$(if $(DEB_GIVEN),,rm -rf dist && mkdir dist && \
	  tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && mkdir "$$tree/$(PACKAGE)" && \
	  tar -c --exclude=./dist . | tar -x -C "$$tree/$(PACKAGE)" && \
	  (cd "$$tree/$(PACKAGE)" && dpkg-buildpackage -us -uc -b) && mv "$$tree"/*.deb dist/)
	deb='$(DEB_GIVEN)' && if [ -z "$$deb" ]; then deb=$$(printf '%s\n' '$(CURDIR)'/dist/$(PACKAGE)_*_all.deb); fi && \
	  CARAMOS_ARTWORK_DEB="$$deb" python3 -B -m unittest discover -s tests -v

# dist/ is not part of the package: the copy that upload.py builds in has none.
source:
	$(if $(wildcard dist),$(error dist/ exists: run `make clean` first, so its .deb file stays out of the source package))
ifeq ($(SERIES),noble)
	dpkg-buildpackage -S -us -uc -d
else
	mkdir -p 'dist/$(SERIES)/$(PACKAGE)'
	tar -c --exclude=./dist . | tar -x -C 'dist/$(SERIES)/$(PACKAGE)'
	$(call stamp-series,dist/$(SERIES)/$(PACKAGE))
	cd 'dist/$(SERIES)/$(PACKAGE)' && dpkg-buildpackage -S -us -uc -d
endif

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
# With its own number, on the test PPA too: changed content needs the next one, which vendor.py check asks for.
upload:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-artwork --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-artwork --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf dist
