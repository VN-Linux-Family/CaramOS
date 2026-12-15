/*
 * CaramOS Control Center for the Xfce panel: small helpers.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gio/gio.h>
#include <string.h>
#include <unistd.h>

#include "cc-util.h"

gboolean
cc_command_exists (const char *name)
{
  char *found;
  gboolean exists;

  if (name == NULL || *name == '\0')
    return FALSE;
  if (*name == '/')
    return g_file_test (name, G_FILE_TEST_IS_EXECUTABLE) && !g_file_test (name, G_FILE_TEST_IS_DIR);
  found = g_find_program_in_path (name);
  exists = found != NULL;
  g_free (found);
  return exists;
}

char *
cc_first_line (const char *text)
{
  const char *start = text;

  if (text == NULL)
    return g_strdup ("");
  for (const char *p = text;; p++)
    {
      if (*p == '\0' || *p == '\n' || *p == '\r' || *p == '\v' || *p == '\f')
        {
          char *line = g_strstrip (g_strndup (start, p - start));

          if (*line != '\0')
            return line;
          g_free (line);
          if (*p == '\0')
            return g_strdup ("");
          start = p + 1;
        }
    }
}

static gboolean (*spawn_hook) (const char *const *argv);

void
cc_spawn_set_hook (gboolean (*hook) (const char *const *argv))
{
  spawn_hook = hook;
}

/* Runs in the child before exec: its own session, so the program outlives the popup and the panel. */
static void
new_session (gpointer unused)
{
  setsid ();
}

gboolean
cc_spawn (const char *const *argv)
{
  GError *error = NULL;
  gboolean started;

  if (spawn_hook != NULL)
    return spawn_hook (argv);
  /* No G_SPAWN_DO_NOT_REAP_CHILD: GLib reaps the child, so none stays a zombie. Standard input is /dev/null by
   * default. */
  started = g_spawn_async (NULL, (char **) argv, NULL,
                           G_SPAWN_SEARCH_PATH | G_SPAWN_STDOUT_TO_DEV_NULL | G_SPAWN_STDERR_TO_DEV_NULL, new_session,
                           NULL, NULL, &error);
  if (!started)
    {
      g_warning ("could not start %s: %s", argv[0], error->message);
      g_error_free (error);
    }
  return started;
}

typedef struct
{
  CcRunCallback callback;
  gpointer user_data;
} RunData;

static void
run_finished (GObject *source, GAsyncResult *result, gpointer user_data)
{
  RunData *data = user_data;
  GSubprocess *process = G_SUBPROCESS (source);
  char *out = NULL, *err = NULL;
  GError *error = NULL;

  if (g_subprocess_communicate_utf8_finish (process, result, &out, &err, &error))
    data->callback (g_subprocess_get_successful (process), out != NULL ? out : "", err != NULL ? err : "",
                    data->user_data);
  else
    {
      data->callback (FALSE, "", error->message, data->user_data);
      g_error_free (error);
    }
  g_free (out);
  g_free (err);
  g_object_unref (process);
  g_free (data);
}

/* A start that failed still reports from the main loop, never before cc_run_async returns, so a caller that marks
 * itself busy after the call is not told it is done too early. */
typedef struct
{
  CcRunCallback callback;
  gpointer user_data;
  char *message;
} FailedRun;

static gboolean
run_failed (gpointer user_data)
{
  FailedRun *failed = user_data;

  failed->callback (FALSE, "", failed->message, failed->user_data);
  g_free (failed->message);
  g_free (failed);
  return G_SOURCE_REMOVE;
}

void
cc_run_async (const char *const *argv, CcRunCallback callback, gpointer user_data)
{
  GError *error = NULL;
  /* STDIN_PIPE: the child gets a pipe that communicate closes at once, not the panel's own standard input. */
  GSubprocess *process = g_subprocess_newv (argv, G_SUBPROCESS_FLAGS_STDIN_PIPE | G_SUBPROCESS_FLAGS_STDOUT_PIPE
                                                      | G_SUBPROCESS_FLAGS_STDERR_PIPE, &error);
  RunData *data;

  if (process == NULL)
    {
      FailedRun *failed = g_new0 (FailedRun, 1);

      failed->callback = callback;
      failed->user_data = user_data;
      failed->message = g_strdup (error->message);
      g_error_free (error);
      g_idle_add (run_failed, failed);
      return;
    }
  data = g_new0 (RunData, 1);
  data->callback = callback;
  data->user_data = user_data;
  g_subprocess_communicate_utf8_async (process, NULL, NULL, run_finished, data);
}

static void
notify_sent (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);

  if (reply != NULL)
    g_variant_unref (reply);
  else
    {
      g_debug ("notification: %s", error->message);
      g_error_free (error);
    }
}

/* USER_DATA is the call's parameters, which this function owns. */
static void
notify_bus (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GVariant *parameters = user_data;
  GError *error = NULL;
  GDBusConnection *bus = g_bus_get_finish (result, &error);

  if (bus != NULL)
    {
      g_dbus_connection_call (bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                              "org.freedesktop.Notifications", "Notify", parameters, NULL, G_DBUS_CALL_FLAGS_NONE, -1,
                              NULL, notify_sent, NULL);
      g_object_unref (bus);
    }
  else
    {
      g_warning ("notification: %s", error->message);
      g_error_free (error);
    }
  g_variant_unref (parameters);
}

void
cc_notify (const char *app_name, const char *summary, const char *body, const char *icon, gboolean transient)
{
  GVariantBuilder hints;
  const char *no_actions[] = { NULL };
  GVariant *parameters;

  g_variant_builder_init (&hints, G_VARIANT_TYPE ("a{sv}"));
  if (transient)
    g_variant_builder_add (&hints, "{sv}", "transient", g_variant_new_boolean (TRUE));
  parameters = g_variant_ref_sink (g_variant_new ("(susss^asa{sv}i)", app_name, 0u, icon, summary, body, no_actions,
                                                  &hints, -1));
  /* The bus is fetched without blocking; the call then goes out and nobody waits for its answer. */
  g_bus_get (G_BUS_TYPE_SESSION, NULL, notify_bus, parameters);
}
