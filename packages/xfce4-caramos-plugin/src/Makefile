# Builds the panel plugins. Used by debian/rules (make -C src, make -C src check, make -C src install DESTDIR=...).
PKG_CONFIG ?= pkg-config
PACKAGES := libxfce4panel-2.0 gtk+-3.0 x11
# Everything the Control Center will use; --as-needed (debian/rules) drops what stays unused.
CC_PACKAGES := libxfce4panel-2.0 gtk+-3.0 libxfconf-0 libnm libpulse libpulse-mainloop-glib xrandr x11 json-glib-1.0
PLUGINS := caramos-control-center caramos-show-desktop
MULTIARCH ?= $(shell dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || $(CC) -print-multiarch)
PLUGINDIR := /usr/lib/$(MULTIARCH)/xfce4/panel/plugins
DESKTOPDIR := /usr/share/xfce4/panel/plugins
DATADIR := /usr/share/xfce4-caramos-plugin

CC_SOURCES := $(sort $(wildcard control-center/*.c))
CC_OBJECTS := $(CC_SOURCES:.c=.o)

CFLAGS ?= -O2 -g
override CFLAGS += -Wall -Wextra -Wno-unused-parameter -ffp-contract=off -fPIC
# -MMD -MP: each object keeps a .d file of the headers it read, so editing a header rebuilds it.
DEPFLAGS := -MMD -MP

all: $(PLUGINS:%=lib%.so)

# The Control Center is every file of control-center/ in one library.
libcaramos-control-center.so: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(CC_PACKAGES))
libcaramos-control-center.so: $(CC_OBJECTS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -shared -o $@ $^ $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(CC_PACKAGES)) -lm

control-center/%.o: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(CC_PACKAGES))
control-center/%.o: control-center/%.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<

libcaramos-show-desktop.so: caramos-show-desktop.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(shell $(PKG_CONFIG) --cflags $(PACKAGES)) -shared -o $@ $< $(LDFLAGS) \
	  $(shell $(PKG_CONFIG) --libs $(PACKAGES))

-include $(CC_OBJECTS:.o=.d)

# The unit tests live in ../tests (see the variables at the top of ../tests/Makefile).
check:
	$(MAKE) -C ../tests check

# The same tests, rebuilt with AddressSanitizer and UBSan.
check-asan:
	$(MAKE) -C ../tests check-asan

install: all
	for plugin in $(PLUGINS); do \
	  install -D -m644 lib$$plugin.so $(DESTDIR)$(PLUGINDIR)/lib$$plugin.so && \
	  install -D -m644 $$plugin.desktop $(DESTDIR)$(DESKTOPDIR)/$$plugin.desktop || exit 1; \
	done
	install -D -m644 ../data/style.css $(DESTDIR)$(DATADIR)/style.css
	install -D -m644 ../data/reset.css $(DESTDIR)$(DATADIR)/reset.css

clean:
	rm -f $(PLUGINS:%=lib%.so) $(CC_OBJECTS) $(CC_OBJECTS:.o=.d)
	$(MAKE) -C ../tests clean

.PHONY: all check check-asan install clean
