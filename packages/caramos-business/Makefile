SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-business
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk
PY := PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3

# A native package: its source is this folder. The build happens in a copy under build/, so this folder stays clean.
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
BUILD := $(SERIES_BUILD_DIR)
TREE := $(BUILD)/$(PACKAGE)-$(VERSION)
UID_GID := $(shell id -u):$(shell id -g)

.PHONY: help test pot tree source deb upload upload-test clean

help:
	@printf '%s\n' 'caramos-business: CaramOS Doanh nghiệp' '' \
	  '  make test     Python tests (the agent: agent/build.sh, in a container)' \
	  '  make pot      Refresh po/caramos-business.pot and merge it into po/vi.po' \
	  '  make source   Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb      Build the .deb in a container (build/*.deb)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean    Remove build/'

test:
	$(PY) -m unittest discover -s tests

pot:
	xgettext --language=Python --from-code=UTF-8 --keyword=_ --keyword=ngettext:1,2 --add-comments=Translators: \
	  --package-name=$(PACKAGE) -o po/$(PACKAGE).pot $$(find usr/lib/python3/dist-packages/caramos_business -name '*.py' | sort)
	msgmerge --update --backup=none po/vi.po po/$(PACKAGE).pot
	msgfmt --check --statistics -o /dev/null po/vi.po

tree:
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)'
	tar --exclude=agent/target --exclude=__pycache__ -cf - debian agent etc lib po tests tools usr PROTOCOL.md README.md HUONG-DAN.md \
	  | tar -C '$(TREE)' -xf -
	$(call stamp-series,$(TREE))

source: tree
	cd '$(TREE)' && dpkg-buildpackage -S -d -us -uc
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)*

deb: tree
	docker run --rm -v '$(CURDIR)/$(BUILD):/build' $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /build" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; \
	  apt-get install -y -qq --no-install-recommends build-essential devscripts equivs fakeroot >/dev/null; \
	  cd /tmp && mk-build-deps -i -r -t "apt-get -y -qq --no-install-recommends" \
	    "/build/$(PACKAGE)-$(VERSION)/debian/control" >/dev/null; \
	  cd "/build/$(PACKAGE)-$(VERSION)" && dpkg-buildpackage -b -us -uc'
	@ls -1 $(BUILD)/$(PACKAGE)_$(VERSION)_*.deb

# HEAD, never the working tree: tools/release/upload.py checks, builds, signs and sends (tools/release/README.md).
upload:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-business --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-business --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf $(BUILD)
