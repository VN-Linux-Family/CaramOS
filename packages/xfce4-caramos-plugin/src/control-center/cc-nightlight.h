/*
 * CaramOS Control Center for the Xfce panel: Night Light.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Warmer screen colours through XRandR gamma ramps. Cinnamon has Night Light in its settings daemon; Xfce has nothing
 * like it. This sets each CRTC's gamma ramp to a warm white (about 4500 K), as Redshift does in its one-shot mode, and
 * restores it when turned off. The choice is kept in the xfconf channel caramos-control-center (/night-light) and
 * applied again at login (the owner calls cc_night_light_apply) and when the screens change (the object does).
 */

#ifndef CC_NIGHTLIGHT_H
#define CC_NIGHTLIGHT_H

#include <glib-object.h>

#define CC_NIGHT_LIGHT_TEMPERATURE 4500

#define CC_TYPE_NIGHT_LIGHT (cc_night_light_get_type ())
G_DECLARE_FINAL_TYPE (CcNightLight, cc_night_light, CC, NIGHT_LIGHT, GObject)

CcNightLight *cc_night_light_new (void);

gboolean cc_night_light_enabled (CcNightLight *self);

/* Keeps the choice and sets the ramps: warm when ENABLED, linear (1, 1, 1) otherwise. */
void cc_night_light_set_enabled (CcNightLight *self, gboolean enabled);

/* At login and when screens change. Off, the ramps are left alone (a colour profile may have set them). */
void cc_night_light_apply (CcNightLight *self);

/* Tests replace the X calls with HOOK, which gets the (red, green, blue) multipliers; NULL puts them back. */
void cc_nightlight_set_gamma_hook (gboolean (*hook) (const double multipliers[3]));

#endif
