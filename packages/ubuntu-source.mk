# A package that is Ubuntu's (or Mint's) source with patches of ours: `make source` and `make deb`. The Makefile that
# includes this file has set, after series.mk:
#   PACKAGE, UBUNTU_VERSION, VERSION
#   UBUNTU_FILES     its source files, each as <sha256>:<name>, the .dsc first
#   SOURCE_URL       the folder they are in, when that is not Launchpad's
#   PATCHES          in the order in which they are applied after Ubuntu's own; paths from the package's folder
#   CHANGELOG_ENTRY  the text of our changelog entry
#   LINTIAN_OVERRIDE  if set, a line for debian/$(PACKAGE).lintian-overrides: an error that is in Ubuntu's package too
# Ubuntu's files are pinned by their SHA-256: the same that `apt-get source` gives.

SOURCE_URL ?= https://launchpad.net/ubuntu/+archive/primary/+sourcefiles/$(PACKAGE)/$(UBUNTU_VERSION)
BUILD := $(SERIES_BUILD_DIR)
UBUNTU := $(BUILD)/ubuntu
DSC := $(PACKAGE)_$(VERSION).dsc
UID_GID := $(shell id -u):$(shell id -g)
CHANGELOG_DATE ?= $(shell date -R)
# DEB_BUILD_EXTRA= (empty) runs upstream's tests too; Launchpad runs them anyway.
DEB_BUILD_EXTRA ?= nocheck
NAMES := $(foreach file,$(UBUNTU_FILES),$(lastword $(subst :, ,$(file))))

.PHONY: fetch source deb

fetch:
	mkdir -p $(UBUNTU)
	cd $(UBUNTU) && for file in $(UBUNTU_FILES); do name=$${file#*:}; \
	  test -f "$$name" || { curl -fsSL -o "$$name.part" "$(SOURCE_URL)/$$name" && mv "$$name.part" "$$name"; }; \
	  echo "$${file%%:*}  $$name" | sha256sum -c --quiet; done

# dpkg-source applies the patches of a "3.0 (quilt)" source and stops at one that does not apply. Mint packs its sources
# as "3.0 (native)", which knows no patches: they are applied here. A native source with a - in its number is an error
# for lintian; the form is Mint's, so it is overridden. Files of an earlier run are overwritten.
source: fetch
	docker run --rm -v '$(CURDIR)':/pkg:ro -v '$(CURDIR)/$(BUILD)':/out $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /out" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; apt-get install -y -qq --no-install-recommends dpkg-dev devscripts xz-utils >/dev/null; \
	  mkdir -p /tmp/area; cd /tmp/area; \
	  cp $(NAMES:%=/out/ubuntu/%) .; \
	  dpkg-source -x $(firstword $(NAMES)) src >/dev/null; cd src; \
	  test "$$(dpkg-parsechangelog -S Version)" = "$(UBUNTU_VERSION)"; \
	  format=$$(cat debian/source/format); \
	  for patch in $(PATCHES); do \
	    case "$$format" in \
	      "3.0 (quilt)") mkdir -p debian/patches; cp /pkg/$$patch debian/patches/; \
	        echo $${patch##*/} >> debian/patches/series;; \
	      "3.0 (native)") patch -p1 --fuzz=0 --no-backup-if-mismatch < /pkg/$$patch;; \
	      *) echo "source format $$format: not known here"; exit 1;; esac; done; \
	  [ "$$format" != "3.0 (native)" ] || \
	    echo "$(PACKAGE) source: malformed-debian-changelog-version" >> debian/source/lintian-overrides; \
	  $(if $(LINTIAN_OVERRIDE),echo "$(LINTIAN_OVERRIDE)" >> debian/$(PACKAGE).lintian-overrides;) \
	  { printf "$(PACKAGE) ($(VERSION)) $(SERIES); urgency=medium\n\n"; cat /pkg/$(CHANGELOG_ENTRY); \
	    printf "\n -- Vietnam Linux Family <developer@vietnamlinuxfamily.net>  %s\n\n" "$(CHANGELOG_DATE)"; \
	    cat debian/changelog; } > /tmp/changelog; mv /tmp/changelog debian/changelog; \
	  dpkg-buildpackage -S -sa -d -us -uc -nc > /out/source.log 2>&1 || { tail -30 /out/source.log; exit 1; }; \
	  cd ..; cp $(PACKAGE)_$(VERSION)* /out/; for orig in *.orig.*; do [ ! -e "$$orig" ] || cp "$$orig" /out/; done'
	@ls -1 $(BUILD)

# The binary packages of that source, for a test in a VM (Launchpad builds the PPA's).
deb:
	test -f '$(BUILD)/$(DSC)' || { echo 'Run: make source' >&2; exit 1; }
	rm -rf $(BUILD)/debs; mkdir -p $(BUILD)/debs
	docker run --rm -v '$(CURDIR)/$(BUILD)':/build $(BUILD_IMAGE) bash -euo pipefail -c '\
	  trap "chown -R $(UID_GID) /build" EXIT; \
	  export DEBIAN_FRONTEND=noninteractive; \
	  apt-get update -qq; apt-get install -y -qq --no-install-recommends dpkg-dev >/dev/null; \
	  cd /tmp; dpkg-source -x /build/$(DSC) src >/dev/null; cd src; \
	  apt-get build-dep -y -qq . >/dev/null 2>&1; \
	  DEB_BUILD_OPTIONS="$(DEB_BUILD_EXTRA) parallel=$$(nproc)" dpkg-buildpackage -b -us -uc > /build/deb.log 2>&1 \
	    || { tail -40 /build/deb.log; exit 1; }; \
	  cp ../*.deb /build/debs/; cp ../*.ddeb /build/debs/ 2>/dev/null || true'
	@ls -1 $(BUILD)/debs
