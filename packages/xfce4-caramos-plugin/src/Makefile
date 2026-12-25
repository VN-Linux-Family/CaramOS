# Builds the panel plugins. Used by debian/rules (make -C src, make -C src check, make -C src install DESTDIR=...).
PKG_CONFIG ?= pkg-config
PACKAGES := libxfce4panel-2.0 gtk+-3.0 x11
# gmodule is named because GTK 3.24.52 (Ubuntu 26.04) no longer brings it along.
# Everything the Control Center will use; --as-needed (debian/rules) drops what stays unused.
CC_PACKAGES := libxfce4panel-2.0 gtk+-3.0 gmodule-no-export-2.0 libxfconf-0 libnm libpulse libpulse-mainloop-glib xrandr x11 json-glib-1.0
# The launcher (the CaramOS look's Start button) reads the system menu with garcon.
LN_PACKAGES := libxfce4panel-2.0 libxfce4util-1.0 gtk+-3.0 gmodule-no-export-2.0 libxfconf-0 garcon-1 json-glib-1.0
# The app name of the top bar (the macOS look) follows the active window with libwnck.
AN_PACKAGES := libxfce4panel-2.0 gtk+-3.0 gmodule-no-export-2.0 libxfconf-0 libwnck-3.0
# The workspaces as dots (workspaces-1) follow them with libwnck too.
WS_PACKAGES := libxfce4panel-2.0 gtk+-3.0 gmodule-no-export-2.0 libxfconf-0 libwnck-3.0
# Feedback & Help (feedback-1) reads the requests file with json-glib, its icon size with xfconf.
FB_PACKAGES := libxfce4panel-2.0 gtk+-3.0 gmodule-no-export-2.0 libxfconf-0 json-glib-1.0
# The hot corner (hot-corner-1) is a program of its own, no plugin: the pointer, xfdashboard and the desktop.
HC_PACKAGES := glib-2.0 x11 xi
# "Show in folder" opens Files (caramos-show-in-files): a program of its own too, on the session bus.
SF_PACKAGES := gio-unix-2.0
PLUGINS := caramos-control-center caramos-show-desktop caramos-launcher caramos-appname caramos-workspaces \
  caramos-feedback
MULTIARCH ?= $(shell dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || $(CC) -print-multiarch)
PLUGINDIR := /usr/lib/$(MULTIARCH)/xfce4/panel/plugins
DESKTOPDIR := /usr/share/xfce4/panel/plugins
DATADIR := /usr/share/xfce4-caramos-plugin

CC_SOURCES := $(sort $(wildcard control-center/*.c))
CC_OBJECTS := $(CC_SOURCES:.c=.o)
LN_SOURCES := $(sort $(wildcard launcher/*.c))
LN_OBJECTS := $(LN_SOURCES:.c=.o)
# The Vietnamese names of the launcher (ln-names.c), so the top bar says what the Start menu says.
AN_SOURCES := caramos-appname.c $(sort $(wildcard appname/*.c)) launcher/ln-names.c
AN_OBJECTS := $(AN_SOURCES:.c=.o)
WS_SOURCES := caramos-workspaces.c $(sort $(wildcard workspaces/*.c))
WS_OBJECTS := $(WS_SOURCES:.c=.o)
FB_SOURCES := caramos-feedback.c $(sort $(wildcard feedback/*.c))
FB_OBJECTS := $(FB_SOURCES:.c=.o)
HC_SOURCES := caramos-hot-corner.c $(sort $(wildcard hotcorner/*.c))
HC_OBJECTS := $(HC_SOURCES:.c=.o)
# The launcher's words in Vietnamese (domain caramos-launcher, ../po).
LOCALES := vi

CFLAGS ?= -O2 -g
override CFLAGS += -Wall -Wextra -Wno-unused-parameter -ffp-contract=off -fPIC
# -MMD -MP: each object keeps a .d file of the headers it read, so editing a header rebuilds it.
DEPFLAGS := -MMD -MP

all: $(PLUGINS:%=lib%.so) caramos-hot-corner caramos-show-in-files

# The Control Center is every file of control-center/ in one library.
libcaramos-control-center.so: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(CC_PACKAGES))
libcaramos-control-center.so: $(CC_OBJECTS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -shared -o $@ $^ $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(CC_PACKAGES)) -lm

control-center/%.o: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(CC_PACKAGES))
control-center/%.o: control-center/%.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<

libcaramos-launcher.so: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(LN_PACKAGES))
libcaramos-launcher.so: $(LN_OBJECTS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -shared -o $@ $^ $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(LN_PACKAGES)) -lm

launcher/%.o: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(LN_PACKAGES))
launcher/%.o: launcher/%.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<

libcaramos-appname.so: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(AN_PACKAGES))
libcaramos-appname.so: $(AN_OBJECTS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -shared -o $@ $^ $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(AN_PACKAGES))

caramos-appname.o appname/%.o: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(AN_PACKAGES)) -Ilauncher
caramos-appname.o: caramos-appname.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<
appname/%.o: appname/%.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<

libcaramos-workspaces.so: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(WS_PACKAGES))
libcaramos-workspaces.so: $(WS_OBJECTS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -shared -o $@ $^ $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(WS_PACKAGES))

caramos-workspaces.o workspaces/%.o: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(WS_PACKAGES))
caramos-workspaces.o: caramos-workspaces.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<
workspaces/%.o: workspaces/%.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<

libcaramos-feedback.so: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(FB_PACKAGES))
libcaramos-feedback.so: $(FB_OBJECTS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -shared -o $@ $^ $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(FB_PACKAGES))

caramos-feedback.o feedback/%.o: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(FB_PACKAGES)) -Ifeedback
caramos-feedback.o: caramos-feedback.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<
feedback/%.o: feedback/%.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<

caramos-hot-corner: $(HC_OBJECTS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ $^ $(LDFLAGS) $(shell $(PKG_CONFIG) --libs $(HC_PACKAGES))

caramos-hot-corner.o hotcorner/%.o: override CFLAGS += $(shell $(PKG_CONFIG) --cflags $(HC_PACKAGES)) -Ihotcorner
caramos-hot-corner.o: caramos-hot-corner.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<
hotcorner/%.o: hotcorner/%.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(DEPFLAGS) -c -o $@ $<

caramos-show-in-files: caramos-show-in-files.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(shell $(PKG_CONFIG) --cflags $(SF_PACKAGES)) -o $@ $< $(LDFLAGS) \
	  $(shell $(PKG_CONFIG) --libs $(SF_PACKAGES))

libcaramos-show-desktop.so: caramos-show-desktop.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(shell $(PKG_CONFIG) --cflags $(PACKAGES)) -shared -o $@ $< $(LDFLAGS) \
	  $(shell $(PKG_CONFIG) --libs $(PACKAGES))

-include $(CC_OBJECTS:.o=.d) $(LN_OBJECTS:.o=.d) $(AN_OBJECTS:.o=.d) $(WS_OBJECTS:.o=.d) $(FB_OBJECTS:.o=.d) \
  $(HC_OBJECTS:.o=.d)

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
	# The CaramOS clock (clock-2) is a plugin of the Control Center's library: only its .desktop file.
	install -D -m644 caramos-clock.desktop $(DESTDIR)$(DESKTOPDIR)/caramos-clock.desktop
	# "Hôm nay" (today-1) too.
	install -D -m644 caramos-today.desktop $(DESTDIR)$(DESKTOPDIR)/caramos-today.desktop
	install -D -m644 ../data/style.css $(DESTDIR)$(DATADIR)/style.css
	install -D -m644 ../data/reset.css $(DESTDIR)$(DATADIR)/reset.css
	install -D -m644 ../data/panel.css $(DESTDIR)$(DATADIR)/panel.css
	install -D -m644 ../data/tooltips.css $(DESTDIR)$(DATADIR)/tooltips.css
	install -D -m644 ../data/launcher.css $(DESTDIR)$(DATADIR)/launcher.css
	install -D -m644 ../data/winstart.css $(DESTDIR)$(DATADIR)/winstart.css
	install -D -m644 ../data/winstart-colors.css $(DESTDIR)$(DATADIR)/winstart-colors.css
	install -D -m644 ../data/features $(DESTDIR)$(DATADIR)/features
	install -D -m644 ../data/icons/hicolor/scalable/status/caramos-cc-bolt-symbolic.svg \
	  $(DESTDIR)/usr/share/icons/hicolor/scalable/status/caramos-cc-bolt-symbolic.svg
	install -D -m755 caramos-launcher $(DESTDIR)/usr/bin/caramos-launcher
	install -D -m755 caramos-hot-corner $(DESTDIR)/usr/bin/caramos-hot-corner
	install -D -m755 caramos-show-in-files $(DESTDIR)/usr/libexec/caramos/caramos-show-in-files
	for lang in $(LOCALES); do \
	  install -d $(DESTDIR)/usr/share/locale/$$lang/LC_MESSAGES && \
	  msgfmt --check -o $(DESTDIR)/usr/share/locale/$$lang/LC_MESSAGES/caramos-launcher.mo ../po/$$lang.po || exit 1; \
	done

clean:
	rm -f $(PLUGINS:%=lib%.so) $(CC_OBJECTS) $(CC_OBJECTS:.o=.d) $(LN_OBJECTS) $(LN_OBJECTS:.o=.d) \
	  $(AN_OBJECTS) $(AN_OBJECTS:.o=.d) $(WS_OBJECTS) $(WS_OBJECTS:.o=.d) $(FB_OBJECTS) $(FB_OBJECTS:.o=.d) \
	  caramos-hot-corner $(HC_OBJECTS) $(HC_OBJECTS:.o=.d) caramos-show-in-files
	$(MAKE) -C ../tests clean

.PHONY: all check check-asan install clean
