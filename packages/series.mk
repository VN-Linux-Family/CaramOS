# Which Ubuntu series a package is built for: `make deb` for noble (CaramOS 1.x), `make deb SERIES=resolute` for
# resolute (CaramOS 2.x). Every Makefile of a package that goes to both includes this file. README.md, "Hai series",
# has the rule for the version numbers; tests/test_series.py checks it with dpkg.
#
# A PPA takes a version of a source once, whatever its series, so a build for resolute needs a number of its own: the
# changelog's with SERIES_SUFFIX. It is higher than the changelog's, and lower than the next one. SERIES_BUILD=2 builds
# the same source again for resolute alone.
#
# The table of all names that go with a series is caramos-ota's (caramos_ota/series.py).

# Only `make SERIES=...` (or a Makefile's SERIES_DEFAULT) chooses: a SERIES in the environment belongs to another
# program (veyon-upstream.yml has one that says same or new), and make would take it.
ifeq ($(origin SERIES),environment)
undefine SERIES
endif
SERIES ?= $(or $(SERIES_DEFAULT),noble)
SERIES_BUILD ?= 1

ifeq ($(SERIES),noble)
SERIES_IMAGE := ubuntu:24.04
SERIES_SUFFIX :=
SERIES_BUILD_DIR := build
else ifeq ($(SERIES),resolute)
SERIES_IMAGE := ubuntu:26.04
SERIES_SUFFIX := +26.04.$(SERIES_BUILD)
SERIES_BUILD_DIR := build/resolute
else
$(error SERIES=$(SERIES): this tree is built for noble or resolute)
endif

BUILD_IMAGE ?= $(SERIES_IMAGE)

.DEFAULT_GOAL := help
.PHONY: print-version
# One line, `<source> <version>`: what a release lists (caramos-ota's tools/ppa-packages.py).
print-version:
	@printf '%s %s\n' '$(PACKAGE)' '$(VERSION)'

# $(call stamp-series,TREE): the first line of TREE/debian/changelog names the series and its number. TREE is always a
# copy below build/: the changelog in git says noble. Nothing for noble.
# The expression has a variable of its own because make counts the parentheses inside $(if ...).
STAMP_EXPRESSION = 1s/^([^ ]+) \(([^)]+)\) [^;]+;/\1 (\2$(SERIES_SUFFIX)) $(SERIES);/
stamp-series = $(if $(SERIES_SUFFIX),sed -i -E '$(STAMP_EXPRESSION)' '$(1)/debian/changelog',@:)
