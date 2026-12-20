SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-desktop
BINARIES := caramos-desktop-cinnamon caramos-desktop-xfce caramos-settings-common caramos-settings-cinnamon \
  caramos-settings-xfce caramos-branding
TOP := $(abspath $(CURDIR)/../..)

.PHONY: help lp-build build test source clean

help:
	@printf '%s\n' 'caramos-desktop: the CaramOS desktop packages (docs/caramos-1.7-packages/)' '' \
	  '  make lp-build  Build the committed HEAD like Launchpad (no network), run lintian, .deb files in dist/' \
	  '  make build     Build the .deb files from this folder (../*.deb)' \
	  '  make test      Build the .deb files into dist/, then run tests/ (fake-root install, DPKG_ROOT lint)' \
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

# dpkg-buildpackage writes the .deb, .buildinfo and .changes files to ..: they move to dist/, and dh's leftovers in
# debian/ are removed, even when the build fails, so the tests leave nothing but the git-ignored dist/.
test:
	rm -rf dist && mkdir dist
	version=$$(dpkg-parsechangelog -S Version) && \
	  collect() { \
	    dh_clean; \
	    for f in $(foreach b,$(BINARIES),../$(b)_$${version}_all.deb) ../$(PACKAGE)_$${version}_*.buildinfo \
	      ../$(PACKAGE)_$${version}_*.changes; do if [ -e "$$f" ]; then mv "$$f" dist/; fi; done; \
	  } && \
	  trap collect EXIT && \
	  dpkg-buildpackage -us -uc -b
	CARAMOS_DESKTOP_DEBS=dist python3 -B -m unittest discover -s tests -v

source:
	dpkg-buildpackage -S -us -uc -d

clean:
	rm -rf dist
	dh_clean
	rm -f $(foreach b,$(BINARIES),../$(b)_*_all.deb) ../$(PACKAGE)_*.dsc ../$(PACKAGE)_*.tar.* \
	  ../$(PACKAGE)_*.buildinfo ../$(PACKAGE)_*.changes
