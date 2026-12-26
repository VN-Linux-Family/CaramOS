/*
 * CaramOS: a line of a question before the session ends, shown when a program has something unsaved.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * xfce4-session 4.20 keeps what programs tell it with gtk_application_inhibit() (Xed: unsaved text), and its own
 * dialog does not log out, restart or shut down then. xfce4-session-logout with --logout, --reboot or --halt, which
 * the questions of CaramOS run, does so all the same and the text is lost. 4.18 does not know the call: no line.
 */

#pragma once

#include <gtk/gtk.h>

#define CARAMOS_INHIBITS_LOGOUT 1u /* GTK_APPLICATION_INHIBIT_LOGOUT, as the session manager counts */

static void
caramos_unsaved_work_answer (GObject *bus, GAsyncResult *result, gpointer line)
{
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (bus), result, NULL);
  gboolean unsaved = FALSE;

  if (reply == NULL) /* no Xfce session, 4.18, or the question is gone (cancelled: LINE is no more) */
    return;
  g_variant_get (reply, "(b)", &unsaved);
  g_variant_unref (reply);
  if (unsaved)
    gtk_widget_show (line);
}

static void
caramos_unsaved_work_gone (GtkWidget *line, gpointer gone)
{
  g_cancellable_cancel (gone);
  g_object_unref (gone);
}

/* LINE, not shown yet, shows itself when the session manager says that a program has something unsaved. */
static void
caramos_unsaved_work_watch (GtkWidget *line)
{
  GDBusConnection *bus = g_bus_get_sync (G_BUS_TYPE_SESSION, NULL, NULL);
  GCancellable *gone;

  gtk_widget_set_no_show_all (line, TRUE);
  if (bus == NULL)
    return;
  gone = g_cancellable_new ();
  g_signal_connect (line, "destroy", G_CALLBACK (caramos_unsaved_work_gone), gone);
  g_dbus_connection_call (bus, "org.xfce.SessionManager", "/org/xfce/SessionManager", "org.xfce.Session.Manager",
                          "IsInhibited", g_variant_new ("(u)", CARAMOS_INHIBITS_LOGOUT), G_VARIANT_TYPE ("(b)"),
                          G_DBUS_CALL_FLAGS_NO_AUTO_START, 3000, gone, caramos_unsaved_work_answer, line);
  g_object_unref (bus);
}
