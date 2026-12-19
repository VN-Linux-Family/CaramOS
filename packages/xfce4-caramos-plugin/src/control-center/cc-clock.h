/*
 * CaramOS Control Center for the Xfce panel: the taskbar's clock.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of clock.py. Xfce's clock plugin opens GTK's calendar, which cannot show lunar dates, so the clock is this one
 * (ticket H-1178): a click opens the calendar with lunar dates (cc-calendar.h), and its tooltip has today's lunar
 * date. The button has the name of Xfce's clock (clock-button), so caramos-ota's panel-islands.css draws it the same
 * piece of the right island. It is hidden while a panel holds Xfce's clock (CcPanelClock).
 */

#ifndef CC_CLOCK_H
#define CC_CLOCK_H

#include <gtk/gtk.h>

#include "cc-look.h"
#include "cc-panelclock.h"

G_BEGIN_DECLS

#define CC_TYPE_CLOCK (cc_clock_get_type ())
G_DECLARE_FINAL_TYPE (CcClock, cc_clock, CC, CLOCK, GtkButton)

typedef void (*CcClockClicked) (CcClock *clock, guint32 time, gpointer user_data);
typedef void (*CcClockTicked) (CcClock *clock, gpointer user_data);

/* ON_CLICK is called on each button release (TIME is the event's). The clock keeps a reference to PANEL_CLOCK and
 * LOOK (NULL: none; without PANEL_CLOCK it always shows, as the CaramOS clock of cc-clockitem.h does): under a look whose clock is "date-lunar" it shows the date pill (cc_look_date_pill_markup) in
 * place of the time; its tooltip stays the same. */
GtkWidget *cc_clock_new (CcPanelClock *panel_clock, CcLook *look, CcClockClicked on_click, gpointer user_data);

/* Follows the clock settings CaramOS Looks writes for the plugin (clock-format, clock-lunar, clock-seconds;
 * cc-status.h, cc-settings.h): PROPERTY_BASE is "/plugins/plugin-<id>". clock-format or clock-lunar make the text
 * (also in place of the look's date pill: the time in the status button still follows the look); a property taken
 * away goes back to its default. Once only. */
void cc_clock_follow_settings (CcClock *clock, const char *property_base);

/* ON_TICK is called after each update (every minute, after waking up, when the look changes). */
void cc_clock_set_tick_handler (CcClock *clock, CcClockTicked on_tick, gpointer user_data);

/* Sets the text and tooltip for now (done by itself every minute and after the computer wakes up). */
void cc_clock_update (CcClock *clock);

/* The panel's orientation (xfce_panel_plugin_get_mode: vertical or deskbar is GTK_ORIENTATION_VERTICAL). On a
 * taskbar down the side of the screen ("Thanh dọc Unity") the clock is the time over the date
 * (cc_clock_vertical_format), the date pill's lunar date under the date, and the lunar date of clock-lunar under the
 * time: one line was wider than the bar. The class caramos-cc-vertical is on the button meanwhile. */
void cc_clock_set_orientation (CcClock *clock, GtkOrientation orientation);

/* While the calendar is open the clock keeps its round patch (#clock-button:checked in panel-islands.css) and has no
 * tooltip. */
void cc_clock_set_open (CcClock *clock, gboolean open);

/* The button's rectangle on the screen; FALSE while it has no window. */
gboolean cc_clock_anchor (CcClock *clock, GdkRectangle *rect);

G_END_DECLS

#endif
