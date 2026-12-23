/*
 * CaramOS Control Center for the Xfce panel: the services, made once.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of popup.py's Backends: one object for each service, shared by the clock, the indicator, the popup, the
 * calendar and the OSD. Making them never blocks (each one defers its slow part to the main loop). The widgets that
 * use them must be destroyed before cc_backends_free, in the same main loop turn: a backend's asynchronous answers
 * are dropped once it is gone, but not once a widget is.
 */

#ifndef CC_BACKENDS_H
#define CC_BACKENDS_H

#include <gtk/gtk.h>

#include "cc-appearance.h"
#include "cc-audio.h"
#include "cc-bluetooth.h"
#include "cc-brightness.h"
#include "cc-ddc.h"
#include "cc-drives.h"
#include "cc-look.h"
#include "cc-network.h"
#include "cc-nightlight.h"
#include "cc-notifications.h"
#include "cc-notifylog.h"
#include "cc-panelclock.h"
#include "cc-power.h"
#include "cc-session.h"
#include "cc-taskbar.h"

typedef struct
{
  CcAudioBackend *audio;
  CcNetworkBackend *network;
  CcVpnBackend *vpn;
  CcBluetoothBackend *bluetooth;
  CcBatteryBackend *battery;
  CcProfilesBackend *profiles;
  CcAppearance *appearance;
  CcLook *look; /* the look of CaramOS Looks in use; the appearance holds it too */
  CcNightLight *night_light;
  CcNotifications *notifications;
  CcNotifyLog *notify_log; /* idle until a look shows the unread count (cc-indicator.h) */
  CcTaskbar *taskbar;
  CcPanelClock *panel_clock;
  CcBrightness *brightness;
  CcDdc *ddc;
  CcDrivesBackend *drives;
  /* What logind allows: the defaults of cc_session_read_state_async until its answer is in (milliseconds after the
   * start, long before anyone opens the power menu, which reads it when it opens). */
  CcSessionState session_state;
  GCancellable *session_cancellable;
  GdkScreen *screen; /* heard for a new size: the look's strip follows it (cc-backends.c) */
  guint screen_timeout;
} CcBackends;

CcBackends *cc_backends_new (void);
void cc_backends_free (CcBackends *backends);

#endif
