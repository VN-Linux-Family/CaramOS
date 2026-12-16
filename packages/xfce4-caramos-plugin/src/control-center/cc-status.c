/*
 * CaramOS Control Center for the Xfce panel: what the status button shows, as CaramOS Looks sets it.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * See cc-status.h.
 */

#include <string.h>

#include "cc-status.h"

const char *const CC_STATUS_BLUETOOTH_WORDS[] = { "never", "on", "connected", NULL };
const char *const CC_STATUS_ACTIVE_WORDS[] = { "active", "never", NULL };
const char *const CC_STATUS_BATTERY_PERCENT_WORDS[] = { "always", "low", "never", "only", NULL };
const char *const CC_STATUS_BATTERY_CHARGING_WORDS[] = { "icon", "green", "bolt", "green_bolt", NULL };
const char *const CC_STATUS_BATTERY_LOW_WORDS[] = { "none", "orange", "red", NULL };
const char *const CC_STATUS_NOTIFY_COUNT_WORDS[] = { "none", "number", "pill", "bell", NULL };

guint
cc_status_word (const char *const *words, const char *value)
{
  for (guint i = 0; value != NULL && words[i] != NULL; i++)
    if (strcmp (words[i], value) == 0)
      return i;
  return 0;
}

guint
cc_status_low_at (gint64 value)
{
  return value >= CC_STATUS_LOW_AT_MIN && value <= CC_STATUS_LOW_AT_MAX ? (guint) value : CC_STATUS_LOW_AT_DEFAULT;
}

void
cc_battery_view (const CcBattery *battery, CcStatusBatteryPercent percent, CcStatusCharging charging,
                 CcStatusLow low, guint low_at, CcBatteryView *view)
{
  const char *icon = battery->icon != NULL && *battery->icon != '\0' ? battery->icon : "battery-full-symbolic";
  gboolean weak = battery->present && battery->percentage < low_at && !battery->charging;
  gboolean green = charging == CC_STATUS_CHARGING_GREEN || charging == CC_STATUS_CHARGING_GREEN_BOLT;
  gboolean bolt = charging == CC_STATUS_CHARGING_BOLT || charging == CC_STATUS_CHARGING_GREEN_BOLT;

  memset (view, 0, sizeof (*view));
  view->box = battery->present;
  view->icon = percent != CC_STATUS_BATTERY_PERCENT_ONLY;
  switch (percent)
    {
    case CC_STATUS_BATTERY_PERCENT_LOW:
      view->label = battery->percentage < low_at || battery->charging;
      break;
    case CC_STATUS_BATTERY_PERCENT_NEVER:
      view->label = FALSE;
      break;
    default:
      view->label = TRUE;
      break;
    }
  view->bolt = bolt && battery->charging;
  view->charging = green && battery->charging;
  if (view->bolt)
    {
      /* "battery-good-charging-symbolic" -> "battery-good-symbolic": the bolt is the small one after the number. */
      const char *dash = strstr (icon, "-charging");

      if (dash != NULL)
        {
          char *head = g_strndup (icon, dash - icon);

          view->icon_name = g_strconcat (head, dash + strlen ("-charging"), NULL);
          g_free (head);
        }
    }
  if (view->icon_name == NULL)
    view->icon_name = g_strdup (icon);
  if (low == CC_STATUS_LOW_RED && weak && battery->percentage < low_at / 2.0)
    view->critical = TRUE;
  else if (low != CC_STATUS_LOW_NONE && weak)
    view->low = TRUE;
}

void
cc_battery_view_clear (CcBatteryView *view)
{
  g_clear_pointer (&view->icon_name, g_free);
}

gboolean
cc_status_bluetooth_shown (CcStatusBluetooth setting, gboolean powered, gboolean any_connected)
{
  switch (setting)
    {
    case CC_STATUS_BLUETOOTH_ON:
      return powered;
    case CC_STATUS_BLUETOOTH_CONNECTED:
      return powered && any_connected;
    default:
      return FALSE;
    }
}
