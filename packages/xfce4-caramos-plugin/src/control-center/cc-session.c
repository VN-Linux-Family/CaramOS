/*
 * CaramOS Control Center for the Xfce panel: suspend, restart, shut down, log out, switch user.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <string.h>

#include "cc-session.h"
#include "cc-text.h"
#include "cc-util.h"

static const struct
{
  const char *action;
  const char *argv[3];
} ACTIONS[] = {
  { "suspend", { "xfce4-session-logout", "--suspend", NULL } },
  { "hibernate", { "xfce4-session-logout", "--hibernate", NULL } },
  { "restart", { "xfce4-session-logout", "--reboot", NULL } },
  { "shutdown", { "xfce4-session-logout", "--halt", NULL } },
  { "logout", { "xfce4-session-logout", "--logout", NULL } },
  { "switchUser", { "dm-tool", "switch-to-greeter", NULL } },
};

/* Actions that end the session: the popup asks before running them. */
static const char *const CONFIRM[] = { "restart", "shutdown", "logout" };

#define LOGIND_TIMEOUT_MS 2000

/* The logind questions, in the order they are asked. The answers that are not read keep the defaults. */
static const char *const QUESTIONS[] = { "CanSuspend", "CanHibernate", "CanReboot", "CanPowerOff" };

typedef struct
{
  CcSessionState state;
  CcSessionStateCallback callback;
  gpointer user_data;
  GCancellable *cancellable;
  GDBusConnection *bus;
  guint next; /* the index in QUESTIONS */
} Read;

static void
read_free (Read *read)
{
  g_clear_object (&read->cancellable);
  g_clear_object (&read->bus);
  g_free (read);
}

static void
read_finish (Read *read)
{
  if (!g_cancellable_is_cancelled (read->cancellable))
    read->callback (&read->state, read->user_data);
  read_free (read);
}

static void
ask_next (Read *read);

static void
on_answer (GObject *source, GAsyncResult *result, gpointer data)
{
  Read *read = data;
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);
  const char *answer = NULL;
  gboolean can;

  if (reply == NULL)
    {
      /* Python: the first failure ends the questions (logind absent, or slow). */
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_info ("logind: %s", error->message);
      g_error_free (error);
      read_finish (read);
      return;
    }
  g_variant_get (reply, "(&s)", &answer);
  can = cc_logind_can (answer);
  switch (read->next)
    {
    case 0:
      read->state.can_suspend = can;
      break;
    case 1:
      read->state.can_hibernate = can;
      break;
    case 2:
      read->state.can_restart = can;
      break;
    default:
      read->state.can_shutdown = can;
      break;
    }
  g_variant_unref (reply);
  read->next++;
  ask_next (read);
}

static void
ask_next (Read *read)
{
  if (read->next >= G_N_ELEMENTS (QUESTIONS))
    {
      read_finish (read);
      return;
    }
  g_dbus_connection_call (read->bus, "org.freedesktop.login1", "/org/freedesktop/login1",
                          "org.freedesktop.login1.Manager", QUESTIONS[read->next], NULL, G_VARIANT_TYPE ("(s)"),
                          G_DBUS_CALL_FLAGS_NONE, LOGIND_TIMEOUT_MS, read->cancellable, on_answer, read);
}

static void
on_bus (GObject *source, GAsyncResult *result, gpointer data)
{
  Read *read = data;
  GError *error = NULL;

  read->bus = g_bus_get_finish (result, &error);
  if (read->bus == NULL)
    {
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_info ("logind: %s", error->message);
      g_error_free (error);
      read_finish (read);
      return;
    }
  ask_next (read);
}

void
cc_session_read_state_async (GCancellable *cancellable, CcSessionStateCallback callback, gpointer user_data)
{
  Read *read = g_new0 (Read, 1);

  read->state.available = cc_command_exists ("xfce4-session-logout");
  read->state.can_switch_user = cc_command_exists ("dm-tool");
  read->state.can_restart = TRUE;
  read->state.can_shutdown = TRUE;
  read->state.can_logout = TRUE;
  read->callback = callback;
  read->user_data = user_data;
  read->cancellable = cancellable != NULL ? g_object_ref (cancellable) : g_cancellable_new ();
  g_bus_get (G_BUS_TYPE_SYSTEM, read->cancellable, on_bus, read);
}

gboolean
cc_session_run (const char *action)
{
  if (action == NULL)
    return FALSE;
  for (guint i = 0; i < G_N_ELEMENTS (ACTIONS); i++)
    if (strcmp (ACTIONS[i].action, action) == 0)
      return cc_spawn (ACTIONS[i].argv);
  return FALSE;
}

gboolean
cc_session_needs_confirm (const char *action)
{
  if (action == NULL)
    return FALSE;
  for (guint i = 0; i < G_N_ELEMENTS (CONFIRM); i++)
    if (strcmp (CONFIRM[i], action) == 0)
      return TRUE;
  return FALSE;
}
