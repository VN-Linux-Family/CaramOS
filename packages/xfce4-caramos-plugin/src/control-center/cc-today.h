/*
 * CaramOS Control Center for the Xfce panel: "Hôm nay", the panel item caramos-today (today-1).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * caramos-looks' docs/xfce-plugin-spec-today.md: the Xfce form of the Cinnamon applet caramos-today@caramos
 * (look/caramos-today/applet.js), where Windows 11 has its weather widget. Tonight's moon, drawn from the lunar day,
 * then two lines: the weekday and date, and the lunar date under it. A click opens the calendar with lunar dates, as
 * the clock's does (cc-clockitem.h). It is a plugin of the Control Center's library (cc-plugin.c), like caramos-clock;
 * CaramOS Looks chooses its plugin id.
 *
 * The parts have the spec's widget names (#caramos-today, #caramos-today-moon, #caramos-today-day,
 * #caramos-today-lunar) for CaramOS Looks' CSS, and caramos-cc-today* classes for style.css. The plugin sets the font
 * sizes and padding, never a colour: CaramOS Looks colours the two lines.
 */

#ifndef CC_TODAY_H
#define CC_TODAY_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

/* The settings of CaramOS Looks, xfconf properties /plugins/plugin-<id>/<name> (cc-settings.h). */
#define CC_TODAY_LUNAR "lunar"     /* bool: the lunar line shows (the moon always does); default TRUE */
#define CC_TODAY_WEEKDAY "weekday" /* string: CC_TODAY_WEEKDAY_WORDS; anything else is the first, "full" */
#define CC_TODAY_MOON "moon"       /* bool: the moon shows (today-2); default TRUE */

typedef enum
{
  CC_TODAY_WEEKDAY_FULL,  /* "Thứ Tư", "Wednesday" */
  CC_TODAY_WEEKDAY_SHORT, /* "T4", "Wed" */
} CcTodayWeekday;

extern const char *const CC_TODAY_WEEKDAY_WORDS[];

/* The two lines for NOW: DAY "Thứ Tư, 16/12" (Vietnamese, LANGUAGE starts with "vi") or "Wednesday, 16 Dec"; LUNAR
 * "8/11 âm lịch", "Mùng 1 tháng Giêng", "Rằm tháng Chạp" or "Lunar month 11, day 8"... WEEKDAY is the setting's word
 * (NULL or unknown: full). LUNAR_DAY (may be NULL) gets the lunar day, 1-30. A day without a lunar date
 * (cc_lunar_date) has "" and 0. Free the strings with g_free. */
void cc_today_texts (GDateTime *now, const char *weekday, const char *language, char **day, char **lunar,
                     int *lunar_day);

/* The moon's phase on LUNAR_DAY: 0 at mùng 1 (new moon), about 0.47 at rằm; (day - 1) / 29.53. */
double cc_today_moon_phase (int lunar_day);

/* Draws the moon of LUNAR_DAY in WIDTH x HEIGHT at CR's origin, as the applet's _drawMoon: a night-blue disc, its
 * lit part warm yellow (on the right while the moon waxes), a 1 px rim of moonlight. */
void cc_today_draw_moon (cairo_t *cr, int width, int height, int lunar_day);

#define CC_TYPE_TODAY (cc_today_get_type ())
G_DECLARE_FINAL_TYPE (CcToday, cc_today, CC, TODAY, GtkButton)

/* The button #caramos-today. It checks the date every minute and as soon as the computer wakes up, and draws again
 * only when the day changed. A click opens the calendar on it, a second click closes it. */
GtkWidget *cc_today_new (void);

/* Follows "lunar", "weekday" and "moon" under PROPERTY_BASE ("/plugins/plugin-<id>"); a property taken away goes back to
 * its default. Once only. */
void cc_today_follow_settings (CcToday *today, const char *property_base);

/* Shows the date of now (a new day is otherwise picked up within a minute). */
void cc_today_update (CcToday *today);

/* The parts, for the tests: the moon, the two lines, and the calendar (NULL until the first click). */
GtkWidget *cc_today_moon (CcToday *today);
GtkWidget *cc_today_day_label (CcToday *today);
GtkWidget *cc_today_lunar_label (CcToday *today);
GtkWidget *cc_today_calendar (CcToday *today);

G_END_DECLS

#endif
