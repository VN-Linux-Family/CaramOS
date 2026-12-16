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

/* The string settings: their words, the first one the default. NULL-terminated. */
extern const char *const CC_STATUS_BLUETOOTH_WORDS[];        /* never, on, connected */
extern const char *const CC_STATUS_ACTIVE_WORDS[];           /* active, never (show-vpn, show-mic) */
extern const char *const CC_STATUS_BATTERY_PERCENT_WORDS[];  /* always, low, never, only */
extern const char *const CC_STATUS_BATTERY_CHARGING_WORDS[]; /* icon, green, bolt, green_bolt */
extern const char *const CC_STATUS_BATTERY_LOW_WORDS[];      /* none, orange, red */
extern const char *const CC_STATUS_NOTIFY_COUNT_WORDS[];     /* none, number, pill, bell */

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
