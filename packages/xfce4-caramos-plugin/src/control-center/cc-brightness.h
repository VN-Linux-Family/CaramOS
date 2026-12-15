/*
 * CaramOS Control Center for the Xfce panel: screen brightness of a laptop.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Through xfce4-power-manager's backlight helper (the slider of its panel plugin does the same). Reading needs no
 * rights; setting runs the helper with pkexec, which Xfce's polkit rule allows the active session without a
 * password. Desktops have no backlight: the slider stays hidden there. Nothing waits for the helper.
 */

#ifndef CC_BRIGHTNESS_H
#define CC_BRIGHTNESS_H

#include <glib-object.h>

#define CC_BRIGHTNESS_HELPER "/usr/sbin/xfpm-power-backlight-helper"

#define CC_TYPE_BRIGHTNESS (cc_brightness_get_type ())
G_DECLARE_FINAL_TYPE (CcBrightness, cc_brightness, CC, BRIGHTNESS, GObject)

CcBrightness *cc_brightness_new (void);

/* The same with another helper program and another /sys/class/backlight folder. For tests. */
CcBrightness *cc_brightness_new_with_paths (const char *helper, const char *backlight_dir);

/* TRUE once a read has found the maximum level. */
gboolean cc_brightness_available (CcBrightness *self);
int cc_brightness_maximum (CcBrightness *self);
int cc_brightness_level (CcBrightness *self);

/* FRACTION is the level as 0 to 1 of the maximum, or negative when there is no backlight (no helper, no folder in
 * /sys/class/backlight, or a maximum that is not a number). */
typedef void (*CcBrightnessReadFunc) (double fraction, gpointer user_data);

/* Reads the maximum and the level, then calls FUNC from the main loop (never before this returns). It is not called
 * when the object is gone by then. DESTROY (may be NULL) frees USER_DATA exactly once, after FUNC or when FUNC will
 * not be called: so the caller can pass a weak reference to itself and outlive nothing.
 * The backend guarantees only its own lifetime: a caller whose USER_DATA can die first must pass a weak reference
 * (as cc-popup.c does with cc_weak_new) and its GDestroyNotify as DESTROY. */
void cc_brightness_read_async (CcBrightness *self, CcBrightnessReadFunc func, gpointer user_data,
                               GDestroyNotify destroy);

/* Sets the level to FRACTION (never below 5 %, so that the slider stays visible). One helper runs at a time; a value
 * that arrives meanwhile waits, and the latest one wins. Does nothing while not available. */
void cc_brightness_set (CcBrightness *self, double fraction);

#endif
