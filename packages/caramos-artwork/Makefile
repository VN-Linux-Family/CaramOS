SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-artwork
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com

.PHONY: help lp-build test upload-test clean

help:
	@printf '%s\n' 'caramos-artwork: icons, font, pointer and theme of CaramOS (docs/caramos-1.7-packages/)' '' \
	  '  make test         Build the .deb of this folder into dist/, then run tests/' \
	  '                    (CARAMOS_ARTWORK_DEB=<file.deb> tests that one instead)' \
	  '  make lp-build     Build the committed HEAD like Launchpad (no network), run lintian, .deb in dist/' \
	  '  make upload-test  Sign HEAD and upload it to the test PPA, never the main one' \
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

# HEAD with its own number: a version already there is refused by Launchpad, so changed content needs the next one,
# which vendor.py check asks for. The main PPA gets the package with CaramOS 1.7.0, before caramos-desktop. The PPA is
# written out, not taken from a variable, and dput reads only the system's /etc/dput.cf: a [ppa] stanza in the person's
# own ~/.dput.cf would decide where "ppa:" uploads go.
upload-test: export GPG_TTY ?= $(shell tty -s && tty)
upload-test:
	tree=$$(mktemp -d) && trap 'rm -rf "$$tree"' EXIT && \
	  git -C '$(TOP)' archive HEAD packages/$(PACKAGE) | tar -x -C "$$tree" && \
	  cd "$$tree/packages/$(PACKAGE)" && \
	  python3 -I -B tools/vendor.py check vendor && \
	  dpkg-buildpackage -S -us -uc -d && \
	  changes=$$(printf '%s\n' ../$(PACKAGE)_*_source.changes) && \
	  debsign -k'$(GPG_KEY)' "$$changes" && \
	  dput -c /etc/dput.cf ppa:vietnamlinuxfamily/caram-os-test "$$changes"

clean:
	rm -rf dist
