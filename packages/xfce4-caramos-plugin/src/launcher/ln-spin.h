/*
 * CaramOS launcher for the Xfce panel: the Start button's turning star fruit (start-spin-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef LN_SPIN_H
#define LN_SPIN_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

/* The turn's length, as the Cinnamon extension's SPIN_MS. */
#define LN_SPIN_MS 300

typedef struct _LnSpin LnSpin;

/* Turns IMAGE (drawn turned: its "draw" signal) when asked; MOTION is CaramOS Looks' motion.json. */
LnSpin *ln_spin_new (GtkWidget *image, const char *motion);
void ln_spin_free (LnSpin *spin);
/* CaramOS Looks' "Khế động" (button-spin): off by default. */
void ln_spin_set_enabled (LnSpin *spin, gboolean enabled);
/* One turn, unless off, already turning or "Chuyển động: Tắt" is picked: whether it started. */
gboolean ln_spin_start (LnSpin *spin);
gboolean ln_spin_running (LnSpin *spin);
/* Draws the icon at ANGLE degrees and SCALE until the next frame of a turn or its end (each frame, and tests). */
void ln_spin_hold (LnSpin *spin, double angle, double scale);

/* The turn at MS ms: the angle in degrees and the scale. */
void ln_spin_at (double ms, double *angle, double *scale);
/* Whether motion.json at PATH says the person picked "Tắt" (choice "off"). */
gboolean ln_spin_motion_off (const char *path);

G_END_DECLS

#endif
