/*
 * CaramOS workspaces for the Xfce panel: tests (workspaces-1, src/workspaces/).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The rules need no display. The buttons and the workspaces do (Xvfb in `make check`): the window manager's part is
 * played by the test, which writes _NET_NUMBER_OF_DESKTOPS and the rest on the root window as xfwm4 does, and reads
 * the switch the item asks for; without a display those tests are skipped.
 */

#include <gdk/gdkx.h>
#include <gtk/gtk.h>
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <string.h>

#include "ws-bar.h"
#include "ws-watch.h"

static gboolean have_display;

static void
test_rules (void)
{
  char *s;

  g_assert_cmpint (ws_style_parse (NULL), ==, WS_STYLE_DOTS);
  g_assert_cmpint (ws_style_parse ("dots"), ==, WS_STYLE_DOTS);
  g_assert_cmpint (ws_style_parse ("numbers"), ==, WS_STYLE_NUMBERS);
  g_assert_cmpint (ws_style_parse ("names"), ==, WS_STYLE_NAMES);
  g_assert_cmpint (ws_style_parse ("Numbers"), ==, WS_STYLE_DOTS);
  g_assert_cmpint (ws_style_parse (""), ==, WS_STYLE_DOTS);
  g_assert_cmpstr (ws_style_class (WS_STYLE_DOTS), ==, "caramos-ws-dots");
  g_assert_cmpstr (ws_style_class (WS_STYLE_NUMBERS), ==, "caramos-ws-numbers");
  g_assert_cmpstr (ws_style_class (WS_STYLE_NAMES), ==, "caramos-ws-names");

  s = ws_label (WS_STYLE_DOTS, 0, "Thư từ");
  g_assert_cmpstr (s, ==, "");
  g_free (s);
  s = ws_label (WS_STYLE_NUMBERS, 2, "Thư từ");
  g_assert_cmpstr (s, ==, "3");
  g_free (s);
  s = ws_label (WS_STYLE_NAMES, 2, " Thư từ ");
  g_assert_cmpstr (s, ==, "Thư từ");
  g_free (s);
  s = ws_label (WS_STYLE_NAMES, 3, "  ");
  g_assert_cmpstr (s, ==, "4");
  g_free (s);
  s = ws_label (WS_STYLE_NAMES, 0, NULL);
  g_assert_cmpstr (s, ==, "1");
  g_free (s);

  s = ws_tooltip (0, "Thư từ");
  g_assert_cmpstr (s, ==, "Thư từ");
  g_free (s);
  /* CaramOS Looks named them "1", "2"... for Xfce's pager: a number alone says nothing. */
  s = ws_tooltip (1, "2");
  g_assert_cmpstr (s, ==, "Workspace 2");
  g_free (s);
  s = ws_tooltip (3, "");
  g_assert_cmpstr (s, ==, "Workspace 4");
  g_free (s);
  s = ws_tooltip (0, NULL);
  g_assert_cmpstr (s, ==, "Workspace 1");
  g_free (s);

  g_assert_cmpint (ws_step (0, 4, 1), ==, 1);
  g_assert_cmpint (ws_step (1, 4, -1), ==, 0);
  g_assert_cmpint (ws_step (0, 4, -1), ==, -1); /* no wrapping */
  g_assert_cmpint (ws_step (3, 4, 1), ==, -1);
  g_assert_cmpint (ws_step (-1, 4, 1), ==, 0);
  g_assert_cmpint (ws_step (-1, 4, -1), ==, 3);
  g_assert_cmpint (ws_step (0, 0, 1), ==, -1);
  g_assert_cmpint (ws_step (0, 1, 1), ==, -1);
  g_assert_cmpint (ws_step (1, 4, 0), ==, -1);
}

static void
spin (void)
{
  while (gtk_events_pending ())
    gtk_main_iteration ();
}

/* Runs the main loop until EXPR holds (FALSE after 5 s). */
#define WAIT(expr) \
  ({ \
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
    while (!(expr) && g_get_monotonic_time () < end_) \
      { \
        spin (); \
        g_usleep (5000); \
      } \
    (expr); \
  })

static int activated = -1;

static void
on_activate (guint index, guint32 time, gpointer data)
{
  activated = (int) index;
}

static gboolean
has_class (GtkWidget *widget, const char *name)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (widget), name);
}

static const char *
mark_text (WsBar *bar, guint index)
{
  return gtk_label_get_text (GTK_LABEL (gtk_bin_get_child (GTK_BIN (ws_bar_button (bar, index)))));
}

/* A theme, as CaramOS Looks' gtk.css: its button rules must not reach the item, its rules for the item win over the
 * item's own CSS (ws_bar_style_load, at the fallback priority). */
static const char THEME_CSS[] =
  "button { padding: 20px; background-color: #0000ff; min-width: 60px; }"
  "#caramos-workspaces.caramos-ws-numbers .caramos-ws:checked .caramos-ws-mark { background-color: #ff0000; }"
  "#caramos-workspaces.caramos-ws-dots .caramos-ws:checked .caramos-ws-mark { min-width: 30px; }";

/* Four workspaces, the second in use, the third with windows: one button each, the one in use :checked and wider
 * (dots), the empty ones marked; numbers and names; fewer workspaces; a click and the wheel. */
static void
test_bar (void)
{
  WsItem items[] = { { "1", FALSE, TRUE }, { "2", TRUE, TRUE }, { "Thư từ", FALSE, FALSE }, { "", FALSE, TRUE } };
  GtkWidget *window, *widget;
  GtkCssProvider *provider;
  WsBar *bar;
  GtkAllocation used, other;

  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }
  ws_bar_style_load (gdk_screen_get_default ());
  window = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  bar = ws_bar_new (on_activate, NULL);
  widget = ws_bar_widget (bar);
  g_assert_cmpstr (gtk_widget_get_name (widget), ==, "caramos-workspaces");
  g_assert_true (has_class (widget, "caramos-ws-dots"));
  gtk_container_add (GTK_CONTAINER (window), widget);
  ws_bar_set_items (bar, items, G_N_ELEMENTS (items));
  gtk_widget_show_all (window);
  spin ();

  for (guint i = 0; i < 4; i++)
    {
      GtkWidget *button = ws_bar_button (bar, i);

      g_assert_nonnull (button);
      g_assert_true (has_class (button, "caramos-ws"));
      g_assert_true (has_class (gtk_bin_get_child (GTK_BIN (button)), "caramos-ws-mark"));
      g_assert_cmpstr (mark_text (bar, i), ==, "");
      g_assert_cmpint (!!(gtk_widget_get_state_flags (button) & GTK_STATE_FLAG_CHECKED), ==, i == 1);
      g_assert_cmpint (has_class (button, "caramos-ws-active"), ==, i == 1);
      g_assert_cmpint (has_class (button, "caramos-ws-empty"), ==, i != 2);
    }
  g_assert_null (ws_bar_button (bar, 4));
  {
    g_autofree char *tooltip = gtk_widget_get_tooltip_text (ws_bar_button (bar, 2));

    g_assert_cmpstr (tooltip, ==, "Thư từ");
  }
  g_assert_cmpstr (atk_object_get_name (gtk_widget_get_accessible (ws_bar_button (bar, 0))), ==, "Workspace 1");
  gtk_widget_get_allocation (ws_bar_button (bar, 1), &used);
  gtk_widget_get_allocation (ws_bar_button (bar, 0), &other);
  g_assert_cmpint (other.width, ==, 14);
  g_assert_cmpint (used.width, ==, 26);
  g_assert_cmpstr (gtk_widget_path_iter_get_object_name (gtk_widget_get_path (ws_bar_button (bar, 0)), -1), ==,
                   "caramos-ws-button");

  /* Under a theme: the theme's button rules change nothing, its rule for the dot in use wins. */
  provider = gtk_css_provider_new ();
  gtk_css_provider_load_from_data (provider, THEME_CSS, -1, NULL);
  gtk_style_context_add_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (provider),
                                             GTK_STYLE_PROVIDER_PRIORITY_THEME);
  g_assert_true (WAIT (gtk_widget_get_allocated_width (ws_bar_button (bar, 1)) == 36));
  g_assert_cmpint (gtk_widget_get_allocated_width (ws_bar_button (bar, 0)), ==, 14);

  ws_bar_set_style (bar, WS_STYLE_NUMBERS);
  g_assert_true (has_class (widget, "caramos-ws-numbers"));
  g_assert_false (has_class (widget, "caramos-ws-dots"));
  g_assert_cmpstr (mark_text (bar, 0), ==, "1");
  g_assert_cmpstr (mark_text (bar, 3), ==, "4");
  {
    GdkRGBA *pill = NULL;

    GtkWidget *mark = gtk_bin_get_child (GTK_BIN (ws_bar_button (bar, 1)));

    gtk_style_context_get (gtk_widget_get_style_context (mark), gtk_widget_get_state_flags (mark), "background-color",
                           &pill, NULL);
    g_assert_cmpfloat (pill->red, ==, 1);
    g_assert_cmpfloat (pill->blue, ==, 0);
    gdk_rgba_free (pill);
  }
  ws_bar_set_style (bar, WS_STYLE_NAMES);
  g_assert_cmpstr (mark_text (bar, 2), ==, "Thư từ");
  g_assert_cmpstr (mark_text (bar, 3), ==, "4");

  /* The active one moves; then two workspaces only. */
  items[1].active = FALSE;
  items[3].active = TRUE;
  ws_bar_set_items (bar, items, 4);
  g_assert_false (gtk_widget_get_state_flags (ws_bar_button (bar, 1)) & GTK_STATE_FLAG_CHECKED);
  g_assert_true (gtk_widget_get_state_flags (ws_bar_button (bar, 3)) & GTK_STATE_FLAG_CHECKED);
  ws_bar_set_items (bar, items, 2);
  g_assert_nonnull (ws_bar_button (bar, 1));
  g_assert_null (ws_bar_button (bar, 2));
  g_assert_cmpstr (mark_text (bar, 1), ==, "2");

  /* No workspace in use among the two: the wheel goes to the first or the last. */
  ws_bar_scroll (bar, 1, GDK_CURRENT_TIME);
  g_assert_cmpint (activated, ==, 0);
  items[0].active = TRUE;
  ws_bar_set_items (bar, items, 2);
  activated = -1;
  ws_bar_scroll (bar, -1, GDK_CURRENT_TIME);
  g_assert_cmpint (activated, ==, -1);
  ws_bar_scroll (bar, 1, GDK_CURRENT_TIME);
  g_assert_cmpint (activated, ==, 1);
  activated = -1;
  gtk_button_clicked (GTK_BUTTON (ws_bar_button (bar, 1)));
  g_assert_cmpint (activated, ==, 1);
  /* A real wheel event on the item. */
  {
    GdkEvent *event = gdk_event_new (GDK_SCROLL);

    event->scroll.window = g_object_ref (gtk_widget_get_window (widget));
    event->scroll.direction = GDK_SCROLL_DOWN;
    gdk_event_set_device (event, gdk_seat_get_pointer (gdk_display_get_default_seat (gdk_display_get_default ())));
    activated = -1;
    gtk_widget_event (widget, event);
    gdk_event_free (event);
    g_assert_cmpint (activated, ==, 1);
  }

  ws_bar_free (bar);
  gtk_widget_destroy (window);
  gtk_style_context_remove_provider_for_screen (gdk_screen_get_default (), GTK_STYLE_PROVIDER (provider));
  g_object_unref (provider);
}

/* ---- the window manager's part ---- */

static Atom
atom (Display *display, const char *name)
{
  return XInternAtom (display, name, False);
}

static void
set_cardinal (Display *display, Window window, const char *name, long value)
{
  XChangeProperty (display, window, atom (display, name), XA_CARDINAL, 32, PropModeReplace, (unsigned char *) &value, 1);
}

static void
pretend_wm (Display *display, Window *clients, int n, int desktops, int current, const char *names, int names_len)
{
  Window root = DefaultRootWindow (display);
  static Window check;
  Atom supported[] = { atom (display, "_NET_ACTIVE_WINDOW"), atom (display, "_NET_CLIENT_LIST"),
                       atom (display, "_NET_CLIENT_LIST_STACKING"), atom (display, "_NET_WM_WINDOW_TYPE"),
                       atom (display, "_NET_NUMBER_OF_DESKTOPS"), atom (display, "_NET_CURRENT_DESKTOP"),
                       atom (display, "_NET_DESKTOP_NAMES"), atom (display, "_NET_WM_DESKTOP") };

  if (check == None)
    {
      check = XCreateSimpleWindow (display, root, -10, -10, 1, 1, 0, 0, 0);
      XChangeProperty (display, check, atom (display, "_NET_SUPPORTING_WM_CHECK"), XA_WINDOW, 32, PropModeReplace,
                       (unsigned char *) &check, 1);
      XChangeProperty (display, root, atom (display, "_NET_SUPPORTING_WM_CHECK"), XA_WINDOW, 32, PropModeReplace,
                       (unsigned char *) &check, 1);
      XChangeProperty (display, root, atom (display, "_NET_SUPPORTED"), XA_ATOM, 32, PropModeReplace,
                       (unsigned char *) supported, G_N_ELEMENTS (supported));
    }
  XChangeProperty (display, root, atom (display, "_NET_CLIENT_LIST"), XA_WINDOW, 32, PropModeReplace,
                   (unsigned char *) clients, n);
  XChangeProperty (display, root, atom (display, "_NET_CLIENT_LIST_STACKING"), XA_WINDOW, 32, PropModeReplace,
                   (unsigned char *) clients, n);
  set_cardinal (display, root, "_NET_NUMBER_OF_DESKTOPS", desktops);
  set_cardinal (display, root, "_NET_CURRENT_DESKTOP", current);
  XChangeProperty (display, root, atom (display, "_NET_DESKTOP_NAMES"), atom (display, "UTF8_STRING"), 8,
                   PropModeReplace, (const unsigned char *) names, names_len);
  XSync (display, False);
}

static long asked = -1;

/* What wnck_workspace_activate asks the window manager: a _NET_CURRENT_DESKTOP message to the root window. */
static GdkFilterReturn
on_x_event (GdkXEvent *xevent, GdkEvent *event, gpointer data)
{
  XEvent *x = xevent;

  if (x->type == ClientMessage
      && x->xclient.message_type == atom (GDK_DISPLAY_XDISPLAY (gdk_display_get_default ()), "_NET_CURRENT_DESKTOP"))
    asked = x->xclient.data.l[0];
  return GDK_FILTER_CONTINUE;
}

static int calls;

static void
on_changed (gpointer data)
{
  calls++;
}

static gboolean
items_are (WsWatch *watch, int active, const char *empty)
{
  guint n;
  WsItem *items = ws_watch_items (watch, &n);
  gboolean same = n == strlen (empty);

  for (guint i = 0; same && i < n; i++)
    same = items[i].active == ((int) i == active) && items[i].empty == (empty[i] == 'e');
  ws_items_free (items, n);
  return same;
}

/* Three workspaces named by the window manager, a window on the second: which is in use, which are empty, the names;
 * the window manager switching, the window moving, a window on every workspace; and a click asking for a switch. */
static void
test_watch (void)
{
  static const char names[] = "Một\0Hai\0Thư từ";
  Display *display;
  GtkWidget *client, *sticky;
  Window clients[2];
  WnckHandle *wnck;
  WnckScreen *screen;
  WsWatch *watch;
  WsItem *items;
  guint n;

  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }
  display = GDK_DISPLAY_XDISPLAY (gdk_display_get_default ());
  client = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  sticky = gtk_window_new (GTK_WINDOW_TOPLEVEL);
  gtk_widget_show (client);
  gtk_widget_show (sticky);
  spin ();
  clients[0] = GDK_WINDOW_XID (gtk_widget_get_window (client));
  clients[1] = GDK_WINDOW_XID (gtk_widget_get_window (sticky));
  set_cardinal (display, clients[0], "_NET_WM_DESKTOP", 1);
  set_cardinal (display, clients[1], "_NET_WM_DESKTOP", 0xFFFFFFFF);
  pretend_wm (display, clients, 2, 3, 0, names, sizeof names);

  wnck = wnck_handle_new (WNCK_CLIENT_TYPE_PAGER);
  screen = wnck_handle_get_default_screen (wnck);
  watch = ws_watch_new (screen, on_changed, NULL);
  wnck_screen_force_update (screen);
  g_assert_true (WAIT (items_are (watch, 0, "ewe")));
  items = ws_watch_items (watch, &n);
  g_assert_cmpuint (n, ==, 3);
  g_assert_cmpstr (items[0].name, ==, "Một");
  g_assert_cmpstr (items[2].name, ==, "Thư từ");
  ws_items_free (items, n);

  calls = 0;
  set_cardinal (display, DefaultRootWindow (display), "_NET_CURRENT_DESKTOP", 2);
  XSync (display, False);
  g_assert_true (WAIT (items_are (watch, 2, "ewe") && calls > 0));

  calls = 0;
  set_cardinal (display, clients[0], "_NET_WM_DESKTOP", 2);
  XSync (display, False);
  g_assert_true (WAIT (items_are (watch, 2, "eew") && calls > 0));

  /* A fourth workspace. */
  calls = 0;
  set_cardinal (display, DefaultRootWindow (display), "_NET_NUMBER_OF_DESKTOPS", 4);
  XSync (display, False);
  g_assert_true (WAIT (items_are (watch, 2, "eewe") && calls > 0));

  /* A click on the first: the item asks, the window manager switches. */
  gdk_window_set_events (gdk_get_default_root_window (),
                         gdk_window_get_events (gdk_get_default_root_window ()) | GDK_SUBSTRUCTURE_MASK);
  gdk_window_add_filter (NULL, on_x_event, NULL);
  ws_watch_activate (watch, 0, GDK_CURRENT_TIME);
  g_assert_true (WAIT (asked == 0));
  /* The one in use: nothing to ask. */
  asked = -1;
  ws_watch_activate (watch, 2, GDK_CURRENT_TIME);
  ws_watch_activate (watch, 9, GDK_CURRENT_TIME);
  WAIT (FALSE);
  g_assert_cmpint (asked, ==, -1);
  gdk_window_remove_filter (NULL, on_x_event, NULL);

  ws_watch_free (watch);
  g_object_unref (wnck);
  gtk_widget_destroy (client);
  gtk_widget_destroy (sticky);
}

int
main (int argc, char **argv)
{
  g_setenv ("LANGUAGE", "C", TRUE);
  g_setenv ("NO_AT_BRIDGE", "1", TRUE);
  have_display = g_getenv ("DISPLAY") != NULL && gtk_init_check (&argc, &argv);
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/workspaces/rules", test_rules);
  g_test_add_func ("/workspaces/bar", test_bar);
  g_test_add_func ("/workspaces/watch", test_watch);
  return g_test_run ();
}
