/*
 * CaramOS app name for the Xfce panel: tests (appname-1, src/appname/).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The apps are fixtures/appname/applications (XDG_DATA_DIRS). The names need no display. The windows do (Xvfb in
 * `make check`): two GTK windows of other classes, and the window manager's part played by the test, which writes
 * _NET_ACTIVE_WINDOW and the rest on the root window as xfwm4 does; without a display those tests are skipped.
 */

#include <gdk/gdkx.h>
#include <glib/gstdio.h>
#include <gtk/gtk.h>
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <unistd.h>

#include "an-watch.h"

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

static gboolean have_display;

static char *
name_of (AnIndex *index, const char *res_class, const char *res_name, const char *fallback)
{
  static char *last;

  g_free (last);
  last = an_text (index, FALSE, res_class, res_name, fallback);
  return last;
}

/* Firefox by its StartupWMClass (the shown app wins over a hidden one of the same class); Thunar by its file name;
 * Mousepad by the end of its reverse-DNS name; Calculator by its program; an app without a .desktop file by wnck's name, else its class; the
 * desktop and no window: "Desktop". */
static void
test_names (void)
{
  AnIndex *index = an_index_new ();

  g_assert_cmpstr (name_of (index, "Firefox", "Navigator", "Mozilla Firefox"), ==, "Firefox Web Browser");
  g_assert_cmpstr (name_of (index, "firefox", NULL, NULL), ==, "Firefox Web Browser");
  g_assert_cmpstr (name_of (index, "Thunar", "thunar", "Home - File Manager"), ==, "File Manager");
  g_assert_cmpstr (name_of (index, "Mousepad", "mousepad", NULL), ==, "Mousepad");
  g_assert_cmpstr (name_of (index, "Strange", "strange", "Strange Tool"), ==, "Strange Tool");
  g_assert_cmpstr (name_of (index, "Strange", "strange", ""), ==, "Strange");
  g_assert_cmpstr (name_of (index, NULL, NULL, NULL), ==, "Desktop");
  {
    g_autofree char *desktop = an_text (index, TRUE, "Xfdesktop", "xfdesktop", "Desktop");

    g_assert_cmpstr (desktop, ==, "Desktop");
  }
  g_assert_cmpstr (name_of (index, "LongApp", NULL, NULL), ==, "An app with a name of forty characters!!");
  /* GNOME Calculator: WM_CLASS gnome-calculator, file org.gnome.Calculator.desktop, program gnome-calculator. */
  g_assert_cmpstr (name_of (index, "Gnome-calculator", "gnome-calculator", "Calculator"), ==, "Calculator");
  an_index_free (index);
}

/* In Vietnamese the name is the launcher's (ln-names.c) when the file has none of its own. */
static void
test_vietnamese_names (void)
{
  AnIndex *index;

  g_setenv ("LANGUAGE", "vi", TRUE);
  index = an_index_new ();
  g_assert_cmpstr (name_of (index, "Gnome-calculator", "gnome-calculator", "Máy tính bỏ túi"), ==, "Máy tính");
  g_assert_cmpstr (name_of (index, "firefox", "Navigator", NULL), ==, "Firefox Web Browser");
  an_index_free (index);
  g_setenv ("LANGUAGE", "C", TRUE);
}

/* A name of 40 characters: the label stops at 32 with "…". */
static void
test_long_name (void)
{
  GtkWidget *window, *label;
  PangoLayout *layout;

  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }
  window = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  label = gtk_label_new ("An app with a name of forty characters!!");
  gtk_label_set_single_line_mode (GTK_LABEL (label), TRUE);
  gtk_label_set_ellipsize (GTK_LABEL (label), PANGO_ELLIPSIZE_END);
  gtk_label_set_max_width_chars (GTK_LABEL (label), AN_MAX_CHARS);
  gtk_container_add (GTK_CONTAINER (window), label);
  gtk_widget_show_all (window);
  while (gtk_events_pending ())
    gtk_main_iteration ();
  layout = gtk_label_get_layout (GTK_LABEL (label));
  g_assert_true (pango_layout_is_ellipsized (layout));
  gtk_widget_destroy (window);
}

/* ---- the window manager's part ---- */

static void
set_windows (Display *display, Window target, const char *name, Window *windows, int n)
{
  XChangeProperty (display, target, XInternAtom (display, name, False), XA_WINDOW, 32, PropModeReplace,
                   (unsigned char *) windows, n);
}

static void
pretend_wm (Display *display, Window *clients, int n, Window active)
{
  Window root = DefaultRootWindow (display);
  static Window check;
  Atom supported[] = { XInternAtom (display, "_NET_ACTIVE_WINDOW", False),
                       XInternAtom (display, "_NET_CLIENT_LIST", False),
                       XInternAtom (display, "_NET_CLIENT_LIST_STACKING", False),
                       XInternAtom (display, "_NET_WM_WINDOW_TYPE", False) };

  if (check == None)
    {
      check = XCreateSimpleWindow (display, root, -10, -10, 1, 1, 0, 0, 0);
      set_windows (display, check, "_NET_SUPPORTING_WM_CHECK", &check, 1);
      set_windows (display, root, "_NET_SUPPORTING_WM_CHECK", &check, 1);
      XChangeProperty (display, root, XInternAtom (display, "_NET_SUPPORTED", False), XA_ATOM, 32, PropModeReplace,
                       (unsigned char *) supported, G_N_ELEMENTS (supported));
    }
  set_windows (display, root, "_NET_CLIENT_LIST", clients, n);
  set_windows (display, root, "_NET_CLIENT_LIST_STACKING", clients, n);
  set_windows (display, root, "_NET_ACTIVE_WINDOW", &active, 1);
  XSync (display, False);
}

static GtkWidget *
client_new (const char *res_name, const char *res_class, const char *title)
{
  GtkWidget *window = gtk_window_new (GTK_WINDOW_TOPLEVEL);

  G_GNUC_BEGIN_IGNORE_DEPRECATIONS
  gtk_window_set_wmclass (GTK_WINDOW (window), res_name, res_class);
  G_GNUC_END_IGNORE_DEPRECATIONS
  gtk_window_set_title (GTK_WINDOW (window), title);
  gtk_widget_show (window);
  return window;
}

typedef struct
{
  int calls;
  char *text;
} Seen;

static void
on_text (const char *text, gpointer data)
{
  Seen *seen = data;

  seen->calls++;
  g_free (seen->text);
  seen->text = g_strdup (text);
}

/* Runs the main loop until EXPR holds (FALSE after 5 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 5 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      { \
        while (gtk_events_pending ()) \
          gtk_main_iteration (); \
        g_usleep (5000); \
      } \
    (expr); \
  })

/* Two windows of other apps: the name follows the active one, and goes to "Desktop" with none; the window's title
 * changing changes nothing. */
static void
test_follow_active (void)
{
  Display *display;
  GtkWidget *firefox, *thunar;
  Window clients[2];
  WnckHandle *wnck;
  WnckScreen *screen;
  AnWatch *watch;
  Seen seen = { 0, NULL };

  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }
  display = GDK_DISPLAY_XDISPLAY (gdk_display_get_default ());
  firefox = client_new ("Navigator", "firefox", "Trang chủ - Mozilla Firefox");
  thunar = client_new ("thunar", "Thunar", "Thư mục riêng - Thunar");
  while (gtk_events_pending ())
    gtk_main_iteration ();
  clients[0] = GDK_WINDOW_XID (gtk_widget_get_window (firefox));
  clients[1] = GDK_WINDOW_XID (gtk_widget_get_window (thunar));
  pretend_wm (display, clients, 2, clients[0]);

  wnck = wnck_handle_new (WNCK_CLIENT_TYPE_PAGER);
  screen = wnck_handle_get_default_screen (wnck);
  wnck_screen_force_update (screen);
  watch = an_watch_new (screen, on_text, &seen);
  g_assert_true (WAIT (g_strcmp0 (an_watch_get_text (watch), "Firefox Web Browser") == 0));

  pretend_wm (display, clients, 2, clients[1]);
  g_assert_true (WAIT (g_strcmp0 (seen.text, "File Manager") == 0));
  g_assert_cmpstr (an_watch_get_text (watch), ==, "File Manager");

  /* A new title (another folder) is not a new name. */
  {
    int calls = seen.calls;

    gtk_window_set_title (GTK_WINDOW (thunar), "Tải về - Thunar");
    WAIT (FALSE);
    g_assert_cmpint (seen.calls, ==, calls);
  }

  pretend_wm (display, clients, 2, clients[0]);
  g_assert_true (WAIT (g_strcmp0 (seen.text, "Firefox Web Browser") == 0));
  pretend_wm (display, clients, 2, None);
  g_assert_true (WAIT (g_strcmp0 (seen.text, "Desktop") == 0));

  an_watch_free (watch);
  g_object_unref (wnck);
  gtk_widget_destroy (firefox);
  gtk_widget_destroy (thunar);
  g_free (seen.text);
}

int
main (int argc, char **argv)
{
  g_autofree char *home = g_dir_make_tmp ("an-test-XXXXXX", NULL);
  int status;

  g_autofree char *bin = g_build_filename (home, "bin", NULL);
  g_autofree char *program = g_build_filename (bin, "gnome-calculator", NULL);
  g_autofree char *path = g_strconcat (bin, ":", g_getenv ("PATH"), NULL);

  /* GLib leaves out apps whose program is missing: a gnome-calculator that does nothing. */
  g_mkdir (bin, 0700);
  g_assert_no_errno (symlink ("/bin/true", program));
  g_setenv ("PATH", path, TRUE);
  g_setenv ("XDG_DATA_HOME", home, TRUE);
  g_setenv ("XDG_CONFIG_HOME", home, TRUE);
  /* The system's folders after ours: libwnck needs the icon theme's default icon. */
  g_setenv ("XDG_DATA_DIRS", FIXTURES_DIR "/appname:/usr/share", TRUE);
  g_setenv ("LANGUAGE", "C", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  have_display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/appname/names", test_names);
  g_test_add_func ("/appname/vietnamese-names", test_vietnamese_names);
  g_test_add_func ("/appname/long-name", test_long_name);
  g_test_add_func ("/appname/follow-active", test_follow_active);
  status = g_test_run ();
  g_unlink (program);
  g_rmdir (bin);
  g_rmdir (home);
  return status;
}
