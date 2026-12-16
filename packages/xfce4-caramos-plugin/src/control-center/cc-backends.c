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
