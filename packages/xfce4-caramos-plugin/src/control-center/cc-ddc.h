/*
 * CaramOS Control Center for the Xfce panel: brightness of external monitors.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Through DDC/CI (ticket H-1183) with caramos-ddc, which the Cinnamon applet uses too: a slider for each monitor that
 * answers, under the laptop's; none when no monitor does. Nothing waits for the helper.
 */

#ifndef CC_DDC_H
#define CC_DDC_H

#include <glib-object.h>

#include "cc-text.h"

#define CC_DDC_HELPER "/usr/share/caramos-ota/control-center/caramos-ddc"

#define CC_TYPE_DDC (cc_ddc_get_type ())
G_DECLARE_FINAL_TYPE (CcDdc, cc_ddc, CC, DDC, GObject)

CcDdc *cc_ddc_new (void);

/* The same with another helper program. For tests. */
CcDdc *cc_ddc_new_with_helper (const char *helper);

/* TRUE when the helper is installed. */
gboolean cc_ddc_available (CcDdc *self);

/* TRUE while a write for the monitor on BUS runs or waits. */
gboolean cc_ddc_busy (CcDdc *self, int bus);

/* DISPLAYS is a GPtrArray of CcDdcDisplay (see cc_ddc_displays), valid during the call. */
typedef void (*CcDdcReadFunc) (GPtrArray *displays, gpointer user_data);

/* Finding the monitors can take seconds the first time. FUNC is called from the main loop when the helper ends (with
 * no monitors when it failed). Nothing happens, and FUNC is not called, while a listing runs or when the helper is
 * not installed, or when the object is gone by then. DESTROY (may be NULL) frees USER_DATA exactly once, after FUNC or
 * when FUNC will not be called (at once when nothing is started).
 * The backend guarantees only its own lifetime: a caller whose USER_DATA can die first must pass a weak reference
 * (as cc-popup.c does with cc_weak_new) and its GDestroyNotify as DESTROY. */
void cc_ddc_read_async (CcDdc *self, CcDdcReadFunc func, gpointer user_data, GDestroyNotify destroy);

/* DDC is slow: one write at a time for each monitor, and the last value wins. */
void cc_ddc_set (CcDdc *self, const CcDdcDisplay *display, double fraction);

#endif
