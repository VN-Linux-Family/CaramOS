SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

PACKAGE := caramos-ky-so
TOP := $(abspath $(CURDIR)/../..)
GPG_KEY ?= ledungb11@gmail.com
include $(TOP)/packages/series.mk
PY := PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3

# A native package: its source is this folder. The build happens in a copy under build/, so this folder stays clean.
VERSION := $(shell dpkg-parsechangelog -S Version)$(SERIES_SUFFIX)
BUILD := $(SERIES_BUILD_DIR)
TREE := $(BUILD)/$(PACKAGE)-$(VERSION)
UID_GID := $(shell id -u):$(shell id -g)

.PHONY: help test pot certs tree source deb upload upload-test clean

help:
	@printf '%s\n' 'caramos-ky-so: Kiểm tra chữ ký PDF and Ký PDF' '' \
	  '  make test     Python tests (in a noble container: make test-docker)' \
	  '  make pot      Refresh po/caramos-ky-so.pot and merge it into po/vi.po' \
	  '  make certs    Download the roots and CA certificates again (tools/fetch-certs.py, needs the internet)' \
	  '  make source   Build the source package for the PPA (build/*.dsc, build/*_source.changes)' \
	  '  make deb      Build the .deb in a container (build/*.deb)' \
	  '  make upload       Check HEAD, build it, sign it and send it to the main PPA (asks to type the version)' \
	  '  make upload-test  The same to the test PPA, for a try (caram-os-test); goes first' \
	  '  make clean    Remove build/'

test:
	$(PY) -m unittest discover -s tests

test-docker:
	docker run --rm -v '$(CURDIR):/src:ro' -w /src $(BUILD_IMAGE) bash -euo pipefail -c '\
	  export DEBIAN_FRONTEND=noninteractive; \
	  if ! python3 -c "import asn1crypto, oscrypto, tzlocal, qrcode, uritools, PIL" 2>/dev/null; then \
	    apt-get update -qq && apt-get install -y -qq --no-install-recommends python3-asn1crypto python3-cryptography \
	      python3-oscrypto python3-pil python3-qrcode python3-requests python3-tzlocal python3-uritools python3-yaml \
	      fonts-dejavu-core fontconfig >/dev/null; fi; \
	  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests'

pot:
	xgettext --language=Python --from-code=UTF-8 --keyword=_ --keyword=ngettext:1,2 --add-comments=Translators: \
	  --package-name=$(PACKAGE) -o po/$(PACKAGE).pot $$(find usr/lib/python3/dist-packages/caramos_ky_so -name '*.py' | sort)
	msgmerge --update --backup=none po/vi.po po/$(PACKAGE).pot
	msgfmt --check --statistics -o /dev/null po/vi.po

certs:
	python3 -I tools/fetch-certs.py

tree:
	rm -rf '$(TREE)'
	mkdir -p '$(TREE)'
	tar --exclude=__pycache__ -cf - debian po tests tools usr README.md VENDOR.md | tar -C '$(TREE)' -xf -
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
	python3 -I '$(TOP)/tools/release/upload.py' caramos-ky-so --ppa main --key '$(GPG_KEY)'

upload-test:
	python3 -I '$(TOP)/tools/release/upload.py' caramos-ky-so --ppa test --n '$(N)' --key '$(GPG_KEY)'

clean:
	rm -rf $(BUILD)
