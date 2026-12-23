/*
 * CaramOS Control Center for the Xfce panel: what the status button shows, as CaramOS Looks sets it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * caramos-looks' docs/xfce-plugin-spec-status.md (status-1). CaramOS Looks writes the settings as xfconf properties of
 * the plugin (/plugins/plugin-<id>/<name> in xfce4-panel's channel); the indicator follows them (cc-indicator.h). A
 * missing property, or one with a value this table does not know, gives the default: the button as it was before
 * the settings existed. Nothing here needs GTK or a display.
 */

#ifndef CC_STATUS_H
#define CC_STATUS_H

#include "cc-text.h"

/* The names of the settings, as properties of the indicator and of the plugin's xfconf base. */
#define CC_STATUS_SHOW_NETWORK "show-network"
#define CC_STATUS_SHOW_VOLUME "show-volume"
#define CC_STATUS_SHOW_BLUETOOTH "show-bluetooth"
#define CC_STATUS_SHOW_VPN "show-vpn"
#define CC_STATUS_SHOW_MIC "show-mic"
#define CC_STATUS_VOLUME_PERCENT "volume-percent"
#define CC_STATUS_BATTERY_PERCENT "battery-percent"
#define CC_STATUS_BATTERY_CHARGING "battery-charging"
#define CC_STATUS_BATTERY_LOW "battery-low"
#define CC_STATUS_BATTERY_LOW_AT "battery-low-at"
#define CC_STATUS_NOTIFY_COUNT "notify-count"
#define CC_STATUS_NOTIFY_SUMMARY "notify-summary"
/* status-2: the button in pills (caramos-looks docs/building-blocks-gap.md 3.2, right_split). */
#define CC_STATUS_CHUNKS "chunks"
/* status-2: the time in the status button (auto: under the date-pill look without a caramos-clock, as before). */
#define CC_STATUS_TIME "status-time"

/* The clock's (caramos-looks' docs/xfce-plugin-spec-clock.md, clock-1; cc-clock.h). */
#define CC_CLOCK_FORMAT "clock-format"
#define CC_CLOCK_LUNAR "clock-lunar"
#define CC_CLOCK_SECONDS "clock-seconds"
/* cc-clock-bold: false drops the bold of the Control Center's own clock (style.css, above the theme), so CaramOS
 * Looks' CSS sets the weight. */
#define CC_CLOCK_BOLD "clock-bold"
/* clock-last: true packs the Control Center's own clock after its status icons ("mạng loa 23:59"), as Cinnamon
 * draws the Windows bar and the top bar of the Dock and of Unity; false (the default) before them, as today. */
#define CC_CLOCK_LAST "clock-last"
#define CC_CLOCK_FORMAT_MAX 40 /* characters */

/* The string settings: their words, the first one the default. NULL-terminated. */
extern const char *const CC_STATUS_BLUETOOTH_WORDS[];        /* never, on, connected */
extern const char *const CC_STATUS_ACTIVE_WORDS[];           /* active, never (show-vpn, show-mic) */
extern const char *const CC_STATUS_BATTERY_PERCENT_WORDS[];  /* always, low, never, only */
extern const char *const CC_STATUS_BATTERY_CHARGING_WORDS[]; /* icon, green, bolt, green_bolt */
extern const char *const CC_STATUS_BATTERY_LOW_WORDS[];      /* none, orange, red */
extern const char *const CC_STATUS_NOTIFY_COUNT_WORDS[];     /* none, number, pill, bell */
extern const char *const CC_STATUS_CHUNKS_WORDS[];           /* one, groups, each */
extern const char *const CC_STATUS_TIME_WORDS[];             /* auto, keep, hide */
extern const char *const CC_CLOCK_LUNAR_WORDS[];             /* none, short, long */

#define CC_STATUS_LOW_AT_MIN 10
#define CC_STATUS_LOW_AT_MAX 40
#define CC_STATUS_LOW_AT_DEFAULT 20

/* The index of VALUE in WORDS, or 0 (the default) when it is not one of them (NULL included). */
guint cc_status_word (const char *const *words, const char *value);

/* battery-low-at: VALUE when it is in 10-40, else 20. */
guint cc_status_low_at (gint64 value);

typedef enum
{
  CC_STATUS_BATTERY_PERCENT_ALWAYS,
  CC_STATUS_BATTERY_PERCENT_LOW,
  CC_STATUS_BATTERY_PERCENT_NEVER,
  CC_STATUS_BATTERY_PERCENT_ONLY,
} CcStatusBatteryPercent;

typedef enum
{
  CC_STATUS_CHARGING_ICON,
  CC_STATUS_CHARGING_GREEN,
  CC_STATUS_CHARGING_BOLT,
  CC_STATUS_CHARGING_GREEN_BOLT,
} CcStatusCharging;

typedef enum
{
  CC_STATUS_LOW_NONE,
  CC_STATUS_LOW_ORANGE,
  CC_STATUS_LOW_RED,
} CcStatusLow;

typedef enum
{
  CC_STATUS_BLUETOOTH_NEVER,
  CC_STATUS_BLUETOOTH_ON,
  CC_STATUS_BLUETOOTH_CONNECTED,
} CcStatusBluetooth;

typedef enum
{
  CC_STATUS_NOTIFY_NONE,
  CC_STATUS_NOTIFY_NUMBER,
  CC_STATUS_NOTIFY_PILL,
  CC_STATUS_NOTIFY_BELL,
} CcStatusNotifyCount;

typedef enum
{
  CC_STATUS_TIME_AUTO,
  CC_STATUS_TIME_KEEP,
  CC_STATUS_TIME_HIDE,
} CcStatusTime;

/* Whether the status button shows the time under status-time MODE: auto, under the date-pill look (DATE_PILL) when no
 * CaramOS clock is on the taskbar (CARAMOS_CLOCK); keep, always; hide, never. */
gboolean cc_status_time_shown (guint mode, gboolean date_pill, gboolean caramos_clock);

typedef enum
{
  CC_STATUS_CHUNKS_ONE,
  CC_STATUS_CHUNKS_GROUPS,
  CC_STATUS_CHUNKS_EACH,
} CcStatusChunks;

typedef enum
{
  CC_CLOCK_LUNAR_NONE,
  CC_CLOCK_LUNAR_SHORT,
  CC_CLOCK_LUNAR_LONG,
} CcClockLunar;

/* What the clock button says under clock-format and clock-lunar, NOW in the language of TIME_LANGUAGE (the dates)
 * and LANGUAGE (the words). *TIME: FORMAT's text, or cc_time_label's when FORMAT is NULL, empty, longer than 40
 * characters or not a format g_date_time_format takes (line breaks are left out of it). *LUNAR: NULL for
 * CC_CLOCK_LUNAR_NONE and for a day without a lunar date (cc_lunar_date), else "8/11 âm" (short) or "mùng 8 tháng 11"
 * (long; "8/11", "day 8 of month 11" in other languages). *MARK: the lunar day is mùng 1 or rằm. Free *TIME and *LUNAR
 * with g_free. */
void cc_clock_texts (GDateTime *now, const char *format, CcClockLunar lunar, const char *language,
                     const char *time_language, char **time, char **lunar_text, gboolean *mark);

/* The clock's format on a taskbar down the side of the screen, no line wider than the bar: each word of FORMAT's time
 * on its own line ("%-I:%M %p": "%-I:%M%n%p"), the day and month under it when FORMAT shows a date ("%a %d/%m  %H:%M":
 * "%H:%M%n%d/%m"), as CaramOS Looks' vertical_clock for Cinnamon. A format without a time stays as it is ("%d/%m"),
 * as does one already in lines. No format (NULL, empty, not a clock-format): "%H:%M%n%d/%m", in place of
 * cc_time_label's one long line. Free with g_free. */
char *cc_clock_vertical_format (const char *format);

/* What the battery part of the button shows. */
typedef struct
{
  gboolean box;      /* the battery part at all (a battery is there) */
  gboolean icon;     /* its icon */
  gboolean label;    /* its percentage */
  gboolean bolt;     /* the small bolt after the percentage */
  char *icon_name;   /* the icon's name: UPower's, without "-charging" when the bolt is drawn */
  gboolean charging; /* class caramos-cc-battery-charging */
  gboolean low;      /* class caramos-cc-battery-low */
  gboolean critical; /* class caramos-cc-battery-critical (then not low) */
} CcBatteryView;

/* The battery part for BATTERY and the settings. Free with cc_battery_view_clear. */
void cc_battery_view (const CcBattery *battery, CcStatusBatteryPercent percent, CcStatusCharging charging,
                      CcStatusLow low, guint low_at, CcBatteryView *view);
void cc_battery_view_clear (CcBatteryView *view);

/* show-bluetooth: whether the Bluetooth icon shows, for the adapter's state (POWERED, ANY_CONNECTED). */
gboolean cc_status_bluetooth_shown (CcStatusBluetooth setting, gboolean powered, gboolean any_connected);

#endif
