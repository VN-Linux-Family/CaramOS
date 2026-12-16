/*
 * CaramOS Control Center for the Xfce panel: tests of the status settings of CaramOS Looks (cc-status.h).
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * caramos-looks' docs/xfce-plugin-spec-status.md, section 5: the battery part for 100 %, 15 % (low), 8 % (under half
 * the low level), 50 % charging and no battery, under each setting; and unknown values give the defaults. No display.
 */

#include <string.h>

#include "cc-status.h"

static CcBattery
battery (gboolean present, double percentage, gboolean charging, const char *icon)
{
  CcBattery b = { 0 };

  b.present = present;
  b.percentage = percentage;
  b.charging = charging;
  b.icon = (char *) icon;
  return b;
}

typedef struct
{
  gboolean box, icon, label, bolt, charging, low, critical;
  const char *icon_name;
} Expected;

static void
check (const CcBattery *b, const char *percent, const char *charging, const char *low, gint64 low_at,
       const Expected *expected)
{
  CcBatteryView view;

  cc_battery_view (b, cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, percent),
                   cc_status_word (CC_STATUS_BATTERY_CHARGING_WORDS, charging),
                   cc_status_word (CC_STATUS_BATTERY_LOW_WORDS, low), cc_status_low_at (low_at), &view);
  g_assert_cmpint (view.box, ==, expected->box);
  g_assert_cmpint (view.icon, ==, expected->icon);
  g_assert_cmpint (view.label, ==, expected->label);
  g_assert_cmpint (view.bolt, ==, expected->bolt);
  g_assert_cmpint (view.charging, ==, expected->charging);
  g_assert_cmpint (view.low, ==, expected->low);
  g_assert_cmpint (view.critical, ==, expected->critical);
  g_assert_cmpstr (view.icon_name, ==, expected->icon_name);
  cc_battery_view_clear (&view);
  g_assert_null (view.icon_name);
}

/* No setting at all (NULL: the property is missing): the button as before status-1, whatever the battery. */
static void
test_defaults (void)
{
  CcBattery full = battery (TRUE, 100, FALSE, "battery-full-symbolic");
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");
  CcBattery empty = battery (TRUE, 8, FALSE, "battery-caution-symbolic");
  CcBattery charging = battery (TRUE, 50, TRUE, "battery-good-charging-symbolic");
  CcBattery none = battery (FALSE, 0, FALSE, "battery-missing-symbolic");

  check (&full, NULL, NULL, NULL, 0, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  check (&low, NULL, NULL, NULL, 0, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&empty, NULL, NULL, NULL, 0,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-caution-symbolic" });
  check (&charging, NULL, NULL, NULL, 0,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-good-charging-symbolic" });
  check (&none, NULL, NULL, NULL, 0,
         &(Expected){ FALSE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-missing-symbolic" });
}

/* The look the spec's VM test uses: battery-low = red, battery-charging = green_bolt. */
static void
test_red_green_bolt (void)
{
  CcBattery full = battery (TRUE, 100, FALSE, "battery-full-symbolic");
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");
  CcBattery empty = battery (TRUE, 8, FALSE, "battery-caution-symbolic");
  CcBattery charging = battery (TRUE, 50, TRUE, "battery-good-charging-symbolic");
  CcBattery charging_low = battery (TRUE, 5, TRUE, "battery-caution-charging-symbolic");
  CcBattery none = battery (FALSE, 0, FALSE, NULL);

  check (&full, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  check (&low, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, "battery-low-symbolic" });
  check (&empty, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, TRUE, "battery-caution-symbolic" });
  /* Charging: green and the small bolt; the icon without its own bolt. */
  check (&charging, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, TRUE, TRUE, FALSE, FALSE, "battery-good-symbolic" });
  /* Charging is never low. */
  check (&charging_low, "always", "green_bolt", "red", 20,
         &(Expected){ TRUE, TRUE, TRUE, TRUE, TRUE, FALSE, FALSE, "battery-caution-symbolic" });
  check (&none, "always", "green_bolt", "red", 20,
         &(Expected){ FALSE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
}

static void
test_each_setting (void)
{
  CcBattery full = battery (TRUE, 100, FALSE, "battery-full-symbolic");
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");
  CcBattery empty = battery (TRUE, 8, FALSE, "battery-caution-symbolic");
  CcBattery charging = battery (TRUE, 50, TRUE, "battery-good-charging-symbolic");

  /* battery-percent = low: the number only when low or charging. */
  check (&full, "low", NULL, NULL, 20, &(Expected){ TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  check (&low, "low", NULL, NULL, 20, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&charging, "low", NULL, NULL, 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-good-charging-symbolic" });
  /* never: the icon alone; only: the number alone. */
  check (&low, "never", NULL, NULL, 20, &(Expected){ TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&full, "only", NULL, NULL, 20, &(Expected){ TRUE, FALSE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  /* green: the class, the icon keeps its bolt; bolt: the small bolt, no class. */
  check (&charging, NULL, "green", NULL, 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, TRUE, FALSE, FALSE, "battery-good-charging-symbolic" });
  check (&charging, NULL, "bolt", NULL, 20,
         &(Expected){ TRUE, TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, "battery-good-symbolic" });
  check (&full, NULL, "bolt", NULL, 20, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-full-symbolic" });
  /* orange: low, never critical. */
  check (&empty, NULL, NULL, "orange", 20,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, "battery-caution-symbolic" });
  /* battery-low-at moves the levels: 15 % is not low under 10, 8 % is low but not critical. */
  check (&low, NULL, NULL, "red", 10, &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
  check (&empty, NULL, NULL, "red", 10,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, TRUE, FALSE, "battery-caution-symbolic" });
  check (&low, NULL, NULL, "red", 40,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, TRUE, "battery-low-symbolic" });
}

/* Unknown words and numbers out of range: the defaults, as if the property were missing. */
static void
test_unknown_values (void)
{
  CcBattery low = battery (TRUE, 15, FALSE, "battery-low-symbolic");

  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, "sometimes"), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, "ALWAYS"), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, ""), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BATTERY_PERCENT_WORDS, "only"), ==, CC_STATUS_BATTERY_PERCENT_ONLY);
  g_assert_cmpuint (cc_status_word (CC_STATUS_BLUETOOTH_WORDS, "always"), ==, CC_STATUS_BLUETOOTH_NEVER);
  g_assert_cmpuint (cc_status_word (CC_STATUS_ACTIVE_WORDS, "never"), ==, 1);
  g_assert_cmpuint (cc_status_word (CC_STATUS_ACTIVE_WORDS, "on"), ==, 0);
  g_assert_cmpuint (cc_status_word (CC_STATUS_NOTIFY_COUNT_WORDS, "pills"), ==, CC_STATUS_NOTIFY_NONE);
  g_assert_cmpuint (cc_status_word (CC_STATUS_NOTIFY_COUNT_WORDS, "bell"), ==, CC_STATUS_NOTIFY_BELL);
  g_assert_cmpuint (cc_status_low_at (9), ==, 20);
  g_assert_cmpuint (cc_status_low_at (41), ==, 20);
  g_assert_cmpuint (cc_status_low_at (-15), ==, 20);
  g_assert_cmpuint (cc_status_low_at (10), ==, 10);
  g_assert_cmpuint (cc_status_low_at (40), ==, 40);
  check (&low, "sometimes", "rainbow", "purple", 99,
         &(Expected){ TRUE, TRUE, TRUE, FALSE, FALSE, FALSE, FALSE, "battery-low-symbolic" });
}

static void
test_bluetooth (void)
{
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_NEVER, TRUE, TRUE));
  g_assert_true (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_ON, TRUE, FALSE));
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_ON, FALSE, FALSE));
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_CONNECTED, TRUE, FALSE));
  g_assert_true (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_CONNECTED, TRUE, TRUE));
  g_assert_false (cc_status_bluetooth_shown (CC_STATUS_BLUETOOTH_CONNECTED, FALSE, TRUE));
}

int
main (int argc, char **argv)
{
  g_test_init (&argc, &argv, NULL);
  g_test_add_func ("/status/defaults", test_defaults);
  g_test_add_func ("/status/red-green-bolt", test_red_green_bolt);
  g_test_add_func ("/status/each-setting", test_each_setting);
  g_test_add_func ("/status/unknown-values", test_unknown_values);
  g_test_add_func ("/status/bluetooth", test_bluetooth);
  return g_test_run ();
}
