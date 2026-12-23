/*
 * CaramOS Control Center for the Xfce panel: the services, made once.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-backends.h.
 */

#include "cc-backends.h"
#include "cc-util.h"

static void
got_session_state (const CcSessionState *state, gpointer user_data)
{
  CcBackends *backends = user_data;

  backends->session_state = *state;
}

/* A look's bar with a strip has a picture as wide as the screen was when the look was put on: CaramOS Looks makes it
 * again at the screen's width now. A second after the last change: the monitors come one after the other. */
static gboolean
strip_to_screen (gpointer user_data)
{
  CcBackends *backends = user_data;
  g_auto (GStrv) argv = cc_look_strip_width_argv (backends->look);

  backends->screen_timeout = 0;
  if (argv != NULL)
    g_spawn_async (NULL, argv, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_STDOUT_TO_DEV_NULL | G_SPAWN_STDERR_TO_DEV_NULL,
                   NULL, NULL, NULL, NULL);
  return G_SOURCE_REMOVE;
}

static void
on_monitors_changed (GdkScreen *screen, gpointer user_data)
{
  CcBackends *backends = user_data;

  if (backends->screen_timeout != 0)
    g_source_remove (backends->screen_timeout);
  backends->screen_timeout = g_timeout_add_seconds (1, strip_to_screen, backends);
}

CcBackends *
cc_backends_new (void)
{
  CcBackends *backends = g_new0 (CcBackends, 1);

  backends->audio = cc_audio_backend_new ();
  backends->network = cc_network_backend_new ();
  backends->vpn = cc_vpn_backend_new ();
  backends->bluetooth = cc_bluetooth_backend_new ();
  backends->battery = cc_battery_backend_new ();
  backends->profiles = cc_profiles_backend_new ();
  backends->look = cc_look_new ();
  backends->appearance = cc_appearance_new ();
  cc_appearance_set_look (backends->appearance, backends->look);
  backends->night_light = cc_night_light_new ();
  backends->notifications = cc_notifications_new ();
  backends->notify_log = cc_notify_log_new ();
  backends->taskbar = cc_taskbar_new ();
  backends->panel_clock = cc_panel_clock_new ();
  backends->brightness = cc_brightness_new ();
  backends->ddc = cc_ddc_new ();
  backends->drives = cc_drives_backend_new ();
  /* The same defaults as cc_session_read_state_async starts from, until logind has answered. */
  backends->session_state.available = cc_command_exists ("xfce4-session-logout");
  backends->session_state.can_switch_user = cc_command_exists ("dm-tool");
  backends->session_state.can_restart = TRUE;
  backends->session_state.can_shutdown = TRUE;
  backends->session_state.can_logout = TRUE;
  backends->session_cancellable = g_cancellable_new ();
  cc_session_read_state_async (backends->session_cancellable, got_session_state, backends);
  if (gdk_screen_get_default () != NULL)
    {
      backends->screen = g_object_ref (gdk_screen_get_default ());
      g_signal_connect (backends->screen, "monitors-changed", G_CALLBACK (on_monitors_changed), backends);
    }
  return backends;
}

void
cc_backends_free (CcBackends *backends)
{
  if (backends == NULL)
    return;
  /* The answer of logind must not reach the freed structure. */
  g_cancellable_cancel (backends->session_cancellable);
  g_clear_object (&backends->session_cancellable);
  if (backends->screen != NULL)
    g_signal_handlers_disconnect_by_data (backends->screen, backends);
  g_clear_object (&backends->screen);
  g_clear_handle_id (&backends->screen_timeout, g_source_remove);
  g_clear_object (&backends->audio);
  g_clear_object (&backends->network);
  g_clear_object (&backends->vpn);
  g_clear_object (&backends->bluetooth);
  g_clear_object (&backends->battery);
  g_clear_object (&backends->profiles);
  g_clear_object (&backends->appearance);
  g_clear_object (&backends->look);
  g_clear_object (&backends->night_light);
  g_clear_object (&backends->notifications);
  g_clear_object (&backends->notify_log);
  g_clear_object (&backends->taskbar);
  g_clear_object (&backends->panel_clock);
  g_clear_object (&backends->brightness);
  g_clear_object (&backends->ddc);
  g_clear_object (&backends->drives);
  g_free (backends);
}
