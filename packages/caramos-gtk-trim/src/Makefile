# Builds the GTK 3 module. Used by debian/rules (make -C src, make -C src check, make -C src install DESTDIR=...).
PKG_CONFIG ?= pkg-config
MULTIARCH ?= $(shell dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || $(CC) -print-multiarch)
MODULEDIR := /usr/lib/$(MULTIARCH)/gtk-3.0/modules
CFLAGS ?= -O2 -g
override CFLAGS += -Wall -Wextra -Wno-unused-parameter -fPIC
GTK_CFLAGS := $(shell $(PKG_CONFIG) --cflags gtk+-3.0)
GTK_LIBS := $(shell $(PKG_CONFIG) --libs gtk+-3.0)

all: libcaramos-trim.so

libcaramos-trim.so: caramos-trim.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(GTK_CFLAGS) -shared -o $@ $< $(LDFLAGS) $(GTK_LIBS)

trim-test: trim-test.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(GTK_CFLAGS) -o $@ $< $(LDFLAGS) $(GTK_LIBS)

# GTK loads the module from modules/ under GTK_PATH; the test needs a display (Xvfb), and says SKIP without one.
check: libcaramos-trim.so trim-test
	rm -rf gtkpath && mkdir -p gtkpath/modules && cp libcaramos-trim.so gtkpath/modules/
	if command -v xvfb-run >/dev/null; then \
	  GTK_PATH=$(CURDIR)/gtkpath GTK_MODULES=caramos-trim xvfb-run -a ./trim-test; \
	else echo "SKIP trim-test: no xvfb-run"; fi

install: all
	install -D -m644 libcaramos-trim.so $(DESTDIR)$(MODULEDIR)/libcaramos-trim.so
	install -D -m644 ../data/91caramos-trim $(DESTDIR)/etc/X11/Xsession.d/91caramos-trim

clean:
	rm -rf libcaramos-trim.so trim-test gtkpath

.PHONY: all check install clean
