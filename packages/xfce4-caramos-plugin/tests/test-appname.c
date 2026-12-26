/*
 * CaramOS app name for the Xfce panel: tests (appname-1 and appname-2, src/appname/).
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

#include "an-buttons.h"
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
  int window_calls;
  WnckWindow *window;
  gboolean maximised;
} Seen;

static void
on_window (WnckWindow *window, gpointer data)
{
  Seen *seen = data;

  seen->window_calls++;
  seen->window = window;
  seen->maximised = window != NULL && wnck_window_is_maximized (window);
}

/* The window manager maximises WINDOW (both ways), or no more. */
static void
set_maximised (Display *display, Window window, gboolean on)
{
  Atom state[] = { XInternAtom (display, "_NET_WM_STATE_MAXIMIZED_VERT", False),
                   XInternAtom (display, "_NET_WM_STATE_MAXIMIZED_HORZ", False) };

  XChangeProperty (display, window, XInternAtom (display, "_NET_WM_STATE", False), XA_ATOM, 32, PropModeReplace,
                   (unsigned char *) state, on ? 2 : 0);
  XSync (display, False);
}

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
    gint64 end_ = g_get_monotonic_time () + 30 * G_USEC_PER_SEC; \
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
  Seen seen = { 0 };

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
  an_watch_on_window (watch, on_window, &seen);
  g_assert_true (WAIT (g_strcmp0 (an_watch_get_text (watch), "Firefox Web Browser") == 0));
  g_assert_nonnull (an_watch_get_window (watch));
  g_assert_cmpuint (wnck_window_get_xid (an_watch_get_window (watch)), ==, clients[0]);

  pretend_wm (display, clients, 2, clients[1]);
  g_assert_true (WAIT (g_strcmp0 (seen.text, "File Manager") == 0));
  g_assert_cmpstr (an_watch_get_text (watch), ==, "File Manager");
  /* appname-2: the window, then its state, for the buttons. */
  g_assert_nonnull (seen.window);
  g_assert_cmpuint (wnck_window_get_xid (seen.window), ==, clients[1]);
  g_assert_false (seen.maximised);
  set_maximised (display, clients[1], TRUE);
  g_assert_true (WAIT (seen.maximised));
  set_maximised (display, clients[1], FALSE);
  g_assert_true (WAIT (!seen.maximised));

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
  g_assert_null (seen.window);
  g_assert_null (an_watch_get_window (watch));

  an_watch_free (watch);
  g_object_unref (wnck);
  gtk_widget_destroy (firefox);
  gtk_widget_destroy (thunar);
  g_free (seen.text);
}

/* ---- appname-2: the window's buttons ---- */

static gboolean
has_class (GtkWidget *widget, const char *name)
{
  return gtk_style_context_has_class (gtk_widget_get_style_context (widget), name);
}

/* The buttons shown, left to right: c (close), n (minimise), x (maximise), r (restore). */
static char *
shown (AnButtons *buttons)
{
  g_autoptr (GList) children = gtk_container_get_children (GTK_CONTAINER (an_buttons_widget (buttons)));
  GString *out = g_string_new (NULL);

  if (!gtk_widget_get_visible (an_buttons_widget (buttons)))
    return g_string_free (out, FALSE);
  for (GList *l = children; l != NULL; l = l->next)
    {
      const char *icon = NULL;

      if (!gtk_widget_get_visible (l->data))
        continue;
      g_assert_true (has_class (l->data, "caramos-appname-btn"));
      /* A GtkButton, but not a button node: the theme's button rules must not reach it (css-fallback). */
      g_assert_true (GTK_IS_BUTTON (l->data));
      g_assert_cmpstr (gtk_widget_path_iter_get_object_name (gtk_widget_get_path (l->data), -1), ==,
                       "caramos-appname-button");
      gtk_image_get_icon_name (GTK_IMAGE (gtk_bin_get_child (GTK_BIN (l->data))), &icon, NULL);
      if (has_class (l->data, "caramos-appname-close"))
        {
          g_assert_cmpstr (icon, ==, "window-close-symbolic");
          g_string_append_c (out, 'c');
        }
      else if (has_class (l->data, "caramos-appname-min"))
        {
          g_assert_cmpstr (icon, ==, "window-minimize-symbolic");
          g_string_append_c (out, 'n');
        }
      else
        {
          g_assert_true (has_class (l->data, "caramos-appname-max"));
          g_string_append_c (out, g_str_equal (icon, "window-restore-symbolic") ? 'r' : 'x');
        }
    }
  return g_string_free (out, FALSE);
}

static void
on_action (AnAction action, gpointer data)
{
  *(int *) data = (int) action;
}

#define SHOWN(buttons, expect) \
  G_STMT_START \
  { \
    g_autofree char *now_ = shown (buttons); \
    g_assert_cmpstr (now_, ==, expect); \
  } \
  G_STMT_END

/* buttons, buttons-side, buttons-when: none by default; all on a maximised window, close first on the left and last
 * on the right; maximised only, or always; a click says what to do. */
static void
test_buttons (void)
{
  AnButtons *buttons;
  int action = -1;

  g_assert_cmpint (an_buttons_kind_parse (NULL), ==, AN_BUTTONS_NONE);
  g_assert_cmpint (an_buttons_kind_parse ("all"), ==, AN_BUTTONS_ALL);
  g_assert_cmpint (an_buttons_kind_parse ("close"), ==, AN_BUTTONS_CLOSE);
  g_assert_cmpint (an_buttons_kind_parse ("All"), ==, AN_BUTTONS_NONE);
  g_assert_cmpint (an_buttons_side_parse ("right"), ==, AN_SIDE_RIGHT);
  g_assert_cmpint (an_buttons_side_parse ("top"), ==, AN_SIDE_LEFT);
  g_assert_cmpint (an_buttons_when_parse ("always"), ==, AN_WHEN_ALWAYS);
  g_assert_cmpint (an_buttons_when_parse ("maximized"), ==, AN_WHEN_MAXIMISED);
  g_assert_cmpint (an_buttons_when_parse (""), ==, AN_WHEN_MAXIMISED);
  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }

  buttons = an_buttons_new (on_action, &action);
  g_assert_true (has_class (an_buttons_widget (buttons), "caramos-appname-buttons"));
  /* The default: nothing, whatever the window. */
  an_buttons_set_window (buttons, TRUE, TRUE);
  SHOWN (buttons, "");
  g_assert_null (an_buttons_get_button (buttons, AN_ACTION_CLOSE));

  an_buttons_set_settings (buttons, AN_BUTTONS_ALL, AN_SIDE_LEFT, AN_WHEN_MAXIMISED);
  SHOWN (buttons, "cnr");
  gtk_button_clicked (GTK_BUTTON (an_buttons_get_button (buttons, AN_ACTION_MAXIMISE)));
  g_assert_cmpint (action, ==, AN_ACTION_UNMAXIMISE);
  gtk_button_clicked (GTK_BUTTON (an_buttons_get_button (buttons, AN_ACTION_CLOSE)));
  g_assert_cmpint (action, ==, AN_ACTION_CLOSE);
  gtk_button_clicked (GTK_BUTTON (an_buttons_get_button (buttons, AN_ACTION_MINIMISE)));
  g_assert_cmpint (action, ==, AN_ACTION_MINIMISE);
  {
    g_autofree char *tooltip = gtk_widget_get_tooltip_text (an_buttons_get_button (buttons, AN_ACTION_MAXIMISE));

    g_assert_cmpstr (tooltip, ==, "Restore");
  }

  /* Not maximised: nothing (its own title bar has the buttons); always: there, and maximise maximises. */
  an_buttons_set_window (buttons, TRUE, FALSE);
  SHOWN (buttons, "");
  an_buttons_set_settings (buttons, AN_BUTTONS_ALL, AN_SIDE_RIGHT, AN_WHEN_ALWAYS);
  SHOWN (buttons, "nxc");
  gtk_button_clicked (GTK_BUTTON (an_buttons_get_button (buttons, AN_ACTION_MAXIMISE)));
  g_assert_cmpint (action, ==, AN_ACTION_MAXIMISE);
  /* The desktop: nothing to act on. */
  an_buttons_set_window (buttons, FALSE, TRUE);
  SHOWN (buttons, "");

  an_buttons_set_settings (buttons, AN_BUTTONS_CLOSE, AN_SIDE_LEFT, AN_WHEN_MAXIMISED);
  an_buttons_set_window (buttons, TRUE, TRUE);
  SHOWN (buttons, "c");
  g_assert_null (an_buttons_get_button (buttons, AN_ACTION_MINIMISE));
  an_buttons_set_settings (buttons, AN_BUTTONS_NONE, AN_SIDE_LEFT, AN_WHEN_MAXIMISED);
  SHOWN (buttons, "");
  an_buttons_free (buttons);
}

/* The name lights when pointed at, as Cinnamon's applet: the plugin's window gets the crossings and the name's box
 * (#caramos-appname, the patch CaramOS Looks draws) takes :hover; moving onto the buttons inside keeps it. */
static GdkEvent *
crossing (GdkEventType type, GdkNotifyType detail)
{
  GdkEvent *event = gdk_event_new (type);

  event->crossing.detail = detail;
  event->crossing.mode = GDK_CROSSING_NORMAL;
  return event;
}

static void
test_patch_hover (void)
{
  GtkWidget *events, *patch;
  GdkEvent *event;
  gboolean handled = FALSE;

  if (!have_display)
    {
      g_test_skip ("no display");
      return;
    }
  events = gtk_event_box_new ();
  patch = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 0);
  gtk_container_add (GTK_CONTAINER (events), patch);
  g_object_ref_sink (events);
  an_patch_follow_pointer (events, patch);
  g_assert_true ((gtk_widget_get_events (events) & (GDK_ENTER_NOTIFY_MASK | GDK_LEAVE_NOTIFY_MASK))
                 == (GDK_ENTER_NOTIFY_MASK | GDK_LEAVE_NOTIFY_MASK));
  g_assert_false (gtk_widget_get_state_flags (patch) & GTK_STATE_FLAG_PRELIGHT);

  event = crossing (GDK_ENTER_NOTIFY, GDK_NOTIFY_NONLINEAR);
  g_signal_emit_by_name (events, "enter-notify-event", event, &handled);
  gdk_event_free (event);
  g_assert_true (gtk_widget_get_state_flags (patch) & GTK_STATE_FLAG_PRELIGHT);
  g_assert_false (handled);

  event = crossing (GDK_LEAVE_NOTIFY, GDK_NOTIFY_INFERIOR);
  g_signal_emit_by_name (events, "leave-notify-event", event, &handled);
  gdk_event_free (event);
  g_assert_true (gtk_widget_get_state_flags (patch) & GTK_STATE_FLAG_PRELIGHT);

  event = crossing (GDK_LEAVE_NOTIFY, GDK_NOTIFY_NONLINEAR);
  g_signal_emit_by_name (events, "leave-notify-event", event, &handled);
  gdk_event_free (event);
  g_assert_false (gtk_widget_get_state_flags (patch) & GTK_STATE_FLAG_PRELIGHT);
  g_object_unref (events);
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
  g_test_add_func ("/appname/buttons", test_buttons);
  g_test_add_func ("/appname/patch-hover", test_patch_hover);
  status = g_test_run ();
  g_unlink (program);
  g_rmdir (bin);
  g_rmdir (home);
  return status;
}
