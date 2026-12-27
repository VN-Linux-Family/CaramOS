# Unit tests of the Control Center and the launcher. Run by `make -C src check` (and by debian/rules on Launchpad: no display, no
# network, HOME=/sbuild-nonexistent). A test that needs a display exits 77 (skipped) without DISPLAY.
#
# To add a C test program: write tests/test-NAME.c and add NAME to C_TESTS. It is linked with every file of
# src/control-center/ except cc-plugin.c, which only holds the panel plugin entry point. A launcher test is
# tests/test-launcher-NAME.c, NAME in LN_TESTS, linked with src/launcher/ except ln-plugin.c. test-appname is linked
# with src/appname/ (the app name of the top bar; its plugin entry point is src/caramos-appname.c), test-workspaces with
# src/workspaces/ (its entry point is src/caramos-workspaces.c), test-feedback with src/feedback/ (its entry point is
# src/caramos-feedback.c), test-hotcorner with src/hotcorner/ (its program is src/caramos-hot-corner.c).
# test-show-in-files runs the built program src/caramos-show-in-files.
C_TESTS := lunar text look status copied-files low-disk widgets tooltips order backends-dbus backends-system backends-media backends-hardware plugin \
  plugin-xfconf
LN_TESTS := model settings window follow pad appcenter winstart files spin zoom
AN_TESTS := appname workspaces feedback hotcorner show-in-files
# Python tests (they need nothing built).
PY_TESTS := test-css-scope.py test-launcher.py test-launcher-dirs.py test-launcher-use.py

PKG_CONFIG ?= pkg-config
PACKAGES := libxfce4panel-2.0 gtk+-3.0 libxfconf-0 libnm libpulse libpulse-mainloop-glib xrandr x11 json-glib-1.0
SRCDIR := ../src/control-center
LIB_SOURCES := $(filter-out $(SRCDIR)/cc-plugin.c,$(sort $(wildcard $(SRCDIR)/*.c)))

CFLAGS ?= -O2 -g
override CFLAGS += -Wall -Wextra -Wno-unused-parameter -ffp-contract=off -DFIXTURES_DIR='"$(CURDIR)/fixtures"' -DDATA_DIR='"$(abspath ../data)"' -DMULTIARCH='"$(shell $(CC) -print-multiarch)"' -I$(SRCDIR) $(SAN) $(shell $(PKG_CONFIG) --cflags $(PACKAGES))
override LDLIBS += $(shell $(PKG_CONFIG) --libs $(PACKAGES)) -lm

LN_PACKAGES := gtk+-3.0 libxfce4util-1.0 garcon-1 libxfconf-0 json-glib-1.0
LN_SRCDIR := ../src/launcher
LN_SOURCES := $(filter-out $(LN_SRCDIR)/ln-plugin.c,$(sort $(wildcard $(LN_SRCDIR)/*.c)))

AN_PACKAGES := gtk+-3.0 libwnck-3.0 x11
AN_SRCDIR := ../src/appname
AN_SOURCES := $(sort $(wildcard $(AN_SRCDIR)/*.c)) $(LN_SRCDIR)/ln-names.c
WS_SRCDIR := ../src/workspaces
WS_SOURCES := $(sort $(wildcard $(WS_SRCDIR)/*.c))
FB_PACKAGES := gtk+-3.0 json-glib-1.0
FB_SRCDIR := ../src/feedback
FB_SOURCES := $(sort $(wildcard $(FB_SRCDIR)/*.c))
HC_SRCDIR := ../src/hotcorner
HC_SOURCES := $(sort $(wildcard $(HC_SRCDIR)/*.c))

# One build directory per mode, so the normal and the sanitized programs do not overwrite one another.
OUT ?= out

# Tests that need a display run under a virtual one when the build has none (Launchpad); without xvfb-run they skip
# the parts that need it.
XVFB := $(if $(DISPLAY),,$(if $(shell command -v xvfb-run 2>/dev/null),xvfb-run -a))

# Where bwrap is there but refused, as in a container, no picture loads (Ubuntu 26.04): no-sandbox/bwrap says why.
SANDBOX := $(if $(shell command -v bwrap),$(if $(shell bwrap --unshare-all --ro-bind / / true 2>/dev/null && echo works),,$(CURDIR)/no-sandbox:))

check: $(C_TESTS:%=$(OUT)/test-%) $(LN_TESTS:%=$(OUT)/test-launcher-%) $(AN_TESTS:%=$(OUT)/test-%)
	@set -e; \
	for t in $(PY_TESTS); do echo "== $$t"; python3 $$t; done; \
	for t in $(C_TESTS) $(LN_TESTS:%=launcher-%) $(AN_TESTS); do \
	  echo "== test-$$t"; \
	  status=0; PATH='$(SANDBOX)'"$$PATH" $(XVFB) $(OUT)/test-$$t || status=$$?; \
	  if [ $$status -eq 77 ]; then echo "SKIP test-$$t"; elif [ $$status -ne 0 ]; then exit $$status; fi; \
	done

check-asan: export LSAN_OPTIONS := suppressions=$(CURDIR)/lsan.supp
check-asan:
	$(MAKE) check OUT=out-asan SAN='-fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=undefined'

$(OUT)/test-%: test-%.c test-helpers.h $(LIB_SOURCES) $(wildcard $(SRCDIR)/*.h)
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ test-$*.c $(LIB_SOURCES) $(LDFLAGS) $(LDLIBS)

# The launcher's own flags: CFLAGS above has the Control Center's include folder and packages, not garcon.
$(OUT)/test-launcher-%: test-launcher-%.c $(LN_SOURCES) $(wildcard $(LN_SRCDIR)/*.h)
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) -O2 -g -Wall -Wextra -Wno-unused-parameter -DFIXTURES_DIR='"$(CURDIR)/fixtures"' \
	  -DDATA_DIR='"$(abspath ../data)"' -DMULTIARCH='"$(shell $(CC) -print-multiarch)"' -I$(LN_SRCDIR) $(SAN) $(shell $(PKG_CONFIG) --cflags $(LN_PACKAGES)) \
	  -o $@ test-launcher-$*.c $(LN_SOURCES) $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(LN_PACKAGES)) -lm

$(OUT)/test-appname: test-appname.c $(AN_SOURCES) $(wildcard $(AN_SRCDIR)/*.h)
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) -O2 -g -Wall -Wextra -Wno-unused-parameter -DFIXTURES_DIR='"$(CURDIR)/fixtures"' \
	  -I$(AN_SRCDIR) -I$(LN_SRCDIR) $(SAN) $(shell $(PKG_CONFIG) --cflags $(AN_PACKAGES)) \
	  -o $@ test-appname.c $(AN_SOURCES) $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(AN_PACKAGES))

$(OUT)/test-workspaces: test-workspaces.c $(WS_SOURCES) $(wildcard $(WS_SRCDIR)/*.h)
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) -O2 -g -Wall -Wextra -Wno-unused-parameter -I$(WS_SRCDIR) $(SAN) $(shell $(PKG_CONFIG) --cflags $(AN_PACKAGES)) \
	  -o $@ test-workspaces.c $(WS_SOURCES) $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(AN_PACKAGES))

$(OUT)/test-feedback: test-feedback.c $(FB_SOURCES) $(wildcard $(FB_SRCDIR)/*.h)
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) -O2 -g -Wall -Wextra -Wno-unused-parameter -I$(FB_SRCDIR) $(SAN) $(shell $(PKG_CONFIG) --cflags $(FB_PACKAGES)) \
	  -o $@ test-feedback.c $(FB_SOURCES) $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(FB_PACKAGES))

# test-plugin-xfconf is test-plugin.c built with CC_TEST_PLUGIN_XFCONF.
$(OUT)/test-plugin-xfconf: test-plugin.c

$(OUT)/test-hotcorner: test-hotcorner.c $(HC_SOURCES) $(wildcard $(HC_SRCDIR)/*.h)
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) -O2 -g -Wall -Wextra -Wno-unused-parameter -I$(HC_SRCDIR) $(SAN) $(shell $(PKG_CONFIG) --cflags glib-2.0) \
	  -o $@ test-hotcorner.c $(HC_SOURCES) $(LDFLAGS) $(shell $(PKG_CONFIG) --libs glib-2.0)

../src/caramos-show-in-files: ../src/caramos-show-in-files.c
	$(MAKE) -C ../src caramos-show-in-files

$(OUT)/test-show-in-files: test-show-in-files.c ../src/caramos-show-in-files
	@mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) -O2 -g -Wall -Wextra -Wno-unused-parameter $(SAN) $(shell $(PKG_CONFIG) --cflags gio-unix-2.0) \
	  -o $@ test-show-in-files.c $(LDFLAGS) $(shell $(PKG_CONFIG) --libs gio-unix-2.0)

clean:
	rm -rf out out-asan

.PHONY: check check-asan clean

