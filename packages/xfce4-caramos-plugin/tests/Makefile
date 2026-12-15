# Unit tests of the Control Center. Run by `make -C src check` (and by debian/rules on Launchpad: no display, no
# network, HOME=/sbuild-nonexistent). A test that needs a display exits 77 (skipped) without DISPLAY.
#
# To add a C test program: write tests/test-NAME.c and add NAME to C_TESTS. It is linked with every file of
# src/control-center/ except cc-plugin.c, which only holds the panel plugin entry point.
C_TESTS := lunar text copied-files widgets backends-dbus backends-system backends-media backends-hardware plugin \
  plugin-xfconf
# Python tests (they need nothing built).
PY_TESTS := test-css-scope.py

PKG_CONFIG ?= pkg-config
PACKAGES := libxfce4panel-2.0 gtk+-3.0 libxfconf-0 libnm libpulse libpulse-mainloop-glib xrandr x11 json-glib-1.0
SRCDIR := ../src/control-center
LIB_SOURCES := $(filter-out $(SRCDIR)/cc-plugin.c,$(sort $(wildcard $(SRCDIR)/*.c)))

CFLAGS ?= -O2 -g
override CFLAGS += -Wall -Wextra -Wno-unused-parameter -ffp-contract=off -DFIXTURES_DIR='"$(CURDIR)/fixtures"' -DDATA_DIR='"$(abspath ../data)"' -DMULTIARCH='"$(shell $(CC) -print-multiarch)"' -I$(SRCDIR) $(SAN) $(shell $(PKG_CONFIG) --cflags $(PACKAGES))
override LDLIBS += $(shell $(PKG_CONFIG) --libs $(PACKAGES)) -lm

# One build directory per mode, so the normal and the sanitized programs do not overwrite one another.
OUT ?= out

# Tests that need a display run under a virtual one when the build has none (Launchpad); without xvfb-run they skip
# the parts that need it.
XVFB := $(if $(DISPLAY),,$(if $(shell command -v xvfb-run 2>/dev/null),xvfb-run -a))

check: $(C_TESTS:%=$(OUT)/test-%)
	@set -e; \
	for t in $(PY_TESTS); do echo "== $$t"; python3 $$t; done; \
	for t in $(C_TESTS); do \
	  echo "== test-$$t"; \
	  status=0; $(XVFB) $(OUT)/test-$$t || status=$$?; \
	  if [ $$status -eq 77 ]; then echo "SKIP test-$$t"; elif [ $$status -ne 0 ]; then exit $$status; fi; \
	done

check-asan: export LSAN_OPTIONS := suppressions=$(CURDIR)/lsan.supp
check-asan:
	$(MAKE) check OUT=out-asan SAN='-fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=undefined'

$(OUT)/test-%: test-%.c test-helpers.h $(LIB_SOURCES) $(wildcard $(SRCDIR)/*.h)
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ test-$*.c $(LIB_SOURCES) $(LDFLAGS) $(LDLIBS)

# test-plugin-xfconf is test-plugin.c built with CC_TEST_PLUGIN_XFCONF.
$(OUT)/test-plugin-xfconf: test-plugin.c

clean:
	rm -rf out out-asan

.PHONY: check check-asan clean
