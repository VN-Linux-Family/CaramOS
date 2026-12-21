/*
 * CaramOS: a hot corner for Xfce (hot-corner-1), as Cinnamon's "Góc nóng" (CaramOS Looks, Cửa sổ). xfwm4 has none.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 *   caramos-hot-corner --place top-left|top-right|bottom-left|bottom-right --action desktop|scale|expo
 *   caramos-hot-corner --stop
 *
 * It waits for the pointer to move (XInput 2 raw motion of the whole screen: no wake-up while the pointer stays
 * still, no window in the corner to take its clicks), asks where the pointer is, and when it comes into the corner's
 * pixel shows the desktop (_NET_SHOWING_DESKTOP, as Super+D) or opens xfdashboard (hc_action_argv), once until the
 * pointer leaves. One runs per session: a new one stops the one before (CaramOS Looks starts a new one when the corner
 * changes, from ~/.config/autostart at login); --stop only stops it.
 */

#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include <glib.h>
#include <glib/gstdio.h>
#include <X11/Xlib.h>
#include <X11/Xatom.h>
#include <X11/extensions/XInput2.h>

#include "hc-corner.h"

#define PROGRAM "caramos-hot-corner"
#define PROGRAM_COMM "caramos-hot-cor"  /* the kernel's name of it: 15 characters */

static gchar *
pid_file (void)
{
  return g_build_filename (g_get_user_runtime_dir (), PROGRAM ".pid", NULL);
}

/* The one running before this one, by its pid file, only if it is this program still. */
static void
stop_other (void)
{
  gchar *file = pid_file ();
  gchar *text = NULL;

  if (g_file_get_contents (file, &text, NULL, NULL))
    {
      gint64 pid = g_ascii_strtoll (text, NULL, 10);
      gchar *comm_file = g_strdup_printf ("/proc/%" G_GINT64_FORMAT "/comm", pid);
      gchar *comm = NULL;

      if (pid > 1 && pid != getpid () && g_file_get_contents (comm_file, &comm, NULL, NULL)
          && g_str_has_prefix (comm, PROGRAM_COMM))
        kill ((pid_t) pid, SIGTERM);
      g_free (comm);
      g_free (comm_file);
    }
  g_free (text);
  g_free (file);
}

static void
write_pid (void)
{
  gchar *file = pid_file ();
  gchar *text = g_strdup_printf ("%d\n", (int) getpid ());

  g_file_set_contents (file, text, -1, NULL);
  g_free (text);
  g_free (file);
}

static gboolean
showing_desktop (Display *display,
                 Window   root)
{
  Atom           type;
  int            format;
  unsigned long  items, after;
  unsigned char *data = NULL;
  gboolean       showing = FALSE;

  if (XGetWindowProperty (display, root, XInternAtom (display, "_NET_SHOWING_DESKTOP", False), 0, 1, False,
                          XA_CARDINAL, &type, &format, &items, &after, &data) == Success
      && data != NULL && type == XA_CARDINAL && format == 32 && items == 1)
    showing = *(long *) data != 0;
  if (data != NULL)
    XFree (data);
  return showing;
}

/* As caramos-show-desktop's strip: every window hidden, or back. */
static void
toggle_desktop (Display *display,
                Window   root)
{
  XEvent event;

  memset (&event, 0, sizeof (event));
  event.xclient.type = ClientMessage;
  event.xclient.window = root;
  event.xclient.message_type = XInternAtom (display, "_NET_SHOWING_DESKTOP", False);
  event.xclient.format = 32;
  event.xclient.data.l[0] = showing_desktop (display, root) ? 0 : 1;
  XSendEvent (display, root, False, SubstructureRedirectMask | SubstructureNotifyMask, &event);
  XFlush (display);
}

static void
run (HcAction  action,
     Display  *display,
     Window    root)
{
  const gchar *const *argv = hc_action_argv (action);
  GError *error = NULL;

  if (argv == NULL)
    {
      toggle_desktop (display, root);
      return;
    }
  if (!g_spawn_async (NULL, (gchar **) argv, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_STDOUT_TO_DEV_NULL, NULL, NULL,
                      NULL, &error))
    {
      g_printerr (PROGRAM ": %s\n", error->message);
      g_error_free (error);
    }
}

static int
usage (void)
{
  g_printerr ("usage: " PROGRAM " --place top-left|top-right|bottom-left|bottom-right --action desktop|scale|expo\n"
              "       " PROGRAM " --stop\n");
  return 2;
}

int
main (int    argc,
      char **argv)
{
  gchar         *place_name = NULL, *action_name = NULL;
  gboolean       stop = FALSE;
  GOptionEntry   entries[] = {
    { "place", 0, 0, G_OPTION_ARG_STRING, &place_name, "The corner", "PLACE" },
    { "action", 0, 0, G_OPTION_ARG_STRING, &action_name, "What it does", "ACTION" },
    { "stop", 0, 0, G_OPTION_ARG_NONE, &stop, "Stop the one running, start none", NULL },
    { NULL }
  };
  GOptionContext *context = g_option_context_new (NULL);
  HcPlace        place;
  HcAction       action;
  HcCorner       corner;
  Display       *display;
  Window         root;
  int            opcode, event_base, error_base, major = 2, minor = 0;
  XIEventMask    mask;
  unsigned char  bits[XIMaskLen (XI_LASTEVENT)] = { 0 };
  XWindowAttributes attributes;
  gint           width, height;

  g_option_context_add_main_entries (context, entries, NULL);
  if (!g_option_context_parse (context, &argc, &argv, NULL))
    return usage ();
  g_option_context_free (context);
  stop_other ();
  if (stop)
    return 0;
  if (!hc_place_parse (place_name, &place) || !hc_action_parse (action_name, &action))
    return usage ();

  display = XOpenDisplay (NULL);
  if (display == NULL)
    {
      g_printerr (PROGRAM ": no display\n");
      return 1;
    }
  if (!XQueryExtension (display, "XInputExtension", &opcode, &event_base, &error_base)
      || XIQueryVersion (display, &major, &minor) != Success)
    {
      g_printerr (PROGRAM ": no XInput 2\n");
      return 1;
    }
  write_pid ();
  root = DefaultRootWindow (display);
  /* Raw motion comes to the root whatever window the pointer is over; the root's size follows a new monitor. */
  XISetMask (bits, XI_RawMotion);
  mask.deviceid = XIAllMasterDevices;
  mask.mask_len = sizeof (bits);
  mask.mask = bits;
  XISelectEvents (display, root, &mask, 1);
  XSelectInput (display, root, StructureNotifyMask);
  XGetWindowAttributes (display, root, &attributes);
  width = attributes.width;
  height = attributes.height;
  hc_corner_init (&corner, place);
  XFlush (display);

  for (;;)
    {
      XEvent event;

      XNextEvent (display, &event);
      if (event.type == ConfigureNotify && event.xconfigure.window == root)
        {
          width = event.xconfigure.width;
          height = event.xconfigure.height;
          continue;
        }
      if (event.type != GenericEvent || event.xcookie.extension != opcode)
        continue;
      if (XGetEventData (display, &event.xcookie))
        {
          if (event.xcookie.evtype == XI_RawMotion)
            {
              Window       child, under;
              int          x, y, wx, wy;
              unsigned int buttons;

              /* Not while a button is down: a window dragged into the corner sets nothing off. */
              if (XQueryPointer (display, root, &under, &child, &x, &y, &wx, &wy, &buttons)
                  && hc_corner_update (&corner, x, y, width, height)
                  && (buttons & (Button1Mask | Button2Mask | Button3Mask)) == 0)
                run (action, display, root);
            }
          XFreeEventData (display, &event.xcookie);
        }
    }
  return 0;
}
