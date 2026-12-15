/*
 * CaramOS Control Center for the Xfce panel: battery and power mode.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The battery is UPower's display device, and the power mode is power-profiles-daemon's (also tuned-ppd's) API, both on
 * the system bus. Nothing here waits for the bus: the objects start unavailable and fill in from the main loop. A
 * missing service leaves them unavailable. Both emit "changed" when their state changes.
 */

#ifndef CC_POWER_H
#define CC_POWER_H

#include <glib-object.h>

#include "cc-text.h"

/* ---- battery ---- */

#define CC_TYPE_BATTERY_BACKEND (cc_battery_backend_get_type ())
G_DECLARE_FINAL_TYPE (CcBatteryBackend, cc_battery_backend, CC, BATTERY_BACKEND, GObject)

CcBatteryBackend *cc_battery_backend_new (void);

/* TRUE once UPower's display device answered. */
gboolean cc_battery_backend_available (CcBatteryBackend *self);

/* Owned by the object; valid until the next "changed". Never NULL (not present when UPower is missing). */
const CcBattery *cc_battery_backend_battery (CcBatteryBackend *self);

/* ---- power modes ---- */

#define CC_PROFILES_ERROR_SECONDS 4

typedef struct
{
  gboolean available;
  gboolean loading; /* the first answer is not in yet */
  char *active;     /* "" when unknown */
  char **profiles;  /* NULL-terminated, the known ones in the order performance, balanced, power-saver */
  char *degraded;   /* why performance is degraded, "" when it is not */
  char *pending;    /* the profile being set, "" when none */
  gboolean error;   /* setting failed, for CC_PROFILES_ERROR_SECONDS */
} CcProfilesState;

#define CC_TYPE_PROFILES_BACKEND (cc_profiles_backend_get_type ())
G_DECLARE_FINAL_TYPE (CcProfilesBackend, cc_profiles_backend, CC, PROFILES_BACKEND, GObject)

CcProfilesBackend *cc_profiles_backend_new (void);

/* Owned by the object; valid until the next "changed". */
const CcProfilesState *cc_profiles_backend_state (CcProfilesBackend *self);

/* Asks for PROFILE; does nothing when it is the active one or no service answered. */
void cc_profiles_backend_set_profile (CcProfilesBackend *self, const char *profile);

#endif
