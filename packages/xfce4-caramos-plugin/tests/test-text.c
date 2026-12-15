/*
 * CaramOS Control Center for the Xfce panel: tests of the text and choice functions and of the small helpers.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * The expected values are tests/fixtures/text.json, which tests/tools/make-fixtures.py writes from the Python
 * Control Center (the reference). The tests run in the C locale, where gettext returns the msgids.
 */

#include <glib.h>
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "cc-text.h"
#include "cc-util.h"
#include "test-helpers.h"

static JsonParser *fixture;

/* The rows of the fixture table NAME. */
static JsonArray *
table (const char *name)
{
  return json_object_get_array_member (ROOT (fixture), name);
}

#define EACH_ROW(name, row)                                                                                           \
  for (guint row##_i = 0, row##_n = json_array_get_length (table (name)); row##_i < row##_n; row##_i++)                \
    for (JsonObject *row = json_array_get_object_element (table (name), row##_i); row != NULL; row = NULL)

#define STR(row, member) json_object_get_string_member (row, member)
#define NUM(row, member) json_object_get_double_member (row, member)
#define INT(row, member) ((int) json_object_get_int_member (row, member))
#define BOOL(row, member) json_object_get_boolean_member (row, member)

/* Fails with the input in the message, so a row of a table is easy to find. */
static void
check_text (const char *what, const char *input, const char *got, const char *want)
{
  if (g_strcmp0 (got, want) != 0)
    g_error ("%s (%s): got \"%s\", want \"%s\"", what, input, got != NULL ? got : "(null)", want != NULL ? want : "(null)");
}

static void
check_free (const char *what, const char *input, char *got, const char *want)
{
  check_text (what, input, got, want);
  g_free (got);
}

static char *
describe (const char *format, ...) G_GNUC_PRINTF (1, 2);

static char *
describe (const char *format, ...)
{
  va_list args;
  char *text;

  va_start (args, format);
  text = g_strdup_vprintf (format, args);
  va_end (args);
  return text;
}

/* ---- audio ---- */

static void
test_volume_icon (void)
{
  EACH_ROW ("volume_icon", row)
    {
      char *input = describe ("%g muted %d mic %d", NUM (row, "volume"), BOOL (row, "muted"), BOOL (row, "microphone"));

      check_text ("volume_icon", input, cc_volume_icon (NUM (row, "volume"), BOOL (row, "muted"), BOOL (row, "microphone")),
                  STR (row, "result"));
      g_free (input);
    }
}

static void
test_percent_text (void)
{
  EACH_ROW ("percent_text", row)
    {
      char *input = describe ("%g", NUM (row, "fraction"));

      check_free ("percent_text", input, cc_percent_text (NUM (row, "fraction")), STR (row, "result"));
      g_free (input);
    }
}

/* ---- network ---- */

static void
test_device_and_connectivity_text (void)
{
  EACH_ROW ("device_state_text", row)
    {
      char *input = describe ("%d", INT (row, "state"));

      check_text ("device_state_text", input, cc_device_state_text (INT (row, "state")), STR (row, "result"));
      g_free (input);
    }
  EACH_ROW ("connectivity_text", row)
    {
      char *input = describe ("%d", INT (row, "connectivity"));

      check_text ("connectivity_text", input, cc_connectivity_text (INT (row, "connectivity")), STR (row, "result"));
      g_free (input);
    }
}

static void
test_wifi_signal_icon (void)
{
  EACH_ROW ("wifi_signal_icon", row)
    {
      char *input = describe ("%d secure %d", INT (row, "strength"), BOOL (row, "secure"));

      check_text ("wifi_signal_icon", input, cc_wifi_signal_icon (INT (row, "strength"), BOOL (row, "secure")),
                  STR (row, "result"));
      g_free (input);
    }
}

static void
test_network_text (void)
{
  EACH_ROW ("network_text", row)
    {
      CcNetworkState *state = cc_network_state_new ();
      JsonArray *networks = json_object_get_array_member (row, "wifi");

      g_free (state->primary_type);
      state->primary_type = g_strdup (STR (row, "primary_type"));
      state->connectivity = INT (row, "connectivity");
      for (guint i = 0; i < json_array_get_length (networks); i++)
        {
          JsonObject *entry = json_array_get_object_element (networks, i);
          CcWifiNetwork *network = cc_wifi_network_new ();

          g_free (network->ssid);
          network->ssid = g_strdup (STR (entry, "ssid"));
          network->active = BOOL (entry, "active");
          g_ptr_array_add (state->wifi_networks, network);
        }
      check_free ("network_text", STR (row, "name"), cc_network_text (state), STR (row, "result"));
      cc_network_state_free (state);
    }
}

static void
test_network_defaults (void)
{
  CcNetworkState *state = cc_network_state_new ();
  CcWiredDevice *wired = cc_wired_device_new ();
  CcWifiNetwork *wifi = cc_wifi_network_new ();

  g_assert_false (state->available);
  g_assert_true (state->wifi_hardware_enabled);
  g_assert_false (state->wifi_enabled);
  g_assert_cmpstr (state->primary_type, ==, "");
  g_assert_cmpuint (state->wired->len, ==, 0);
  g_assert_cmpuint (state->wifi_networks->len, ==, 0);
  g_assert_cmpuint (g_strv_length (wired->dns), ==, 0);
  g_assert_cmpstr (wired->connection, ==, "");
  g_assert_null (wifi->best_ap);
  g_assert_cmpuint (wifi->connections->len, ==, 0);
  /* Owned objects go with the struct (the leak checker of the ASan run would show a missing unref). */
  wifi->best_ap = g_object_new (G_TYPE_OBJECT, NULL);
  g_ptr_array_add (wifi->connections, g_object_new (G_TYPE_OBJECT, NULL));
  cc_wifi_network_free (wifi);
  cc_wired_device_free (wired);
  cc_network_state_free (state);
  cc_wifi_network_free (NULL);
}

static void
test_split_nmcli (void)
{
  EACH_ROW ("split_nmcli", row)
    {
      JsonArray *want = json_object_get_array_member (row, "result");
      char **got = cc_split_nmcli (STR (row, "line"));

      g_assert_cmpuint (g_strv_length (got), ==, json_array_get_length (want));
      for (guint i = 0; i < g_strv_length (got); i++)
        check_text ("split_nmcli", STR (row, "line"), got[i], json_array_get_string_element (want, i));
      g_strfreev (got);
    }
}

static void
test_parse_vpn_profiles (void)
{
  EACH_ROW ("parse_vpn_profiles", row)
    {
      JsonArray *want = json_object_get_array_member (row, "result");
      GPtrArray *got = cc_parse_vpn_profiles (STR (row, "saved"), STR (row, "active"));

      g_assert_cmpuint (got->len, ==, json_array_get_length (want));
      for (guint i = 0; i < got->len; i++)
        {
          CcVpnProfile *profile = g_ptr_array_index (got, i);
          JsonArray *expected = json_array_get_array_element (want, i);

          check_text ("vpn uuid", STR (row, "saved"), profile->uuid, json_array_get_string_element (expected, 0));
          check_text ("vpn name", STR (row, "saved"), profile->name, json_array_get_string_element (expected, 1));
          check_text ("vpn kind", STR (row, "saved"), profile->kind, json_array_get_string_element (expected, 2));
          g_assert_cmpint (profile->active, ==, json_array_get_boolean_element (expected, 3));
        }
      g_ptr_array_unref (got);
    }
}

/* ---- power ---- */

static void
test_profile_label (void)
{
  EACH_ROW ("profile_label", row)
    check_text ("profile_label", STR (row, "profile"), cc_profile_label (STR (row, "profile")), STR (row, "result"));
}

static void
test_estimate_and_battery_text (void)
{
  EACH_ROW ("estimate_text", row)
    {
      char *input = describe ("%d", INT (row, "seconds"));

      check_free ("estimate_text", input, cc_estimate_text (json_object_get_int_member (row, "seconds")),
                  STR (row, "result"));
      g_free (input);
    }
  EACH_ROW ("battery_text", row)
    {
      CcBattery *battery = cc_battery_new ();
      char *input = describe ("%g %d", NUM (row, "percentage"), INT (row, "seconds"));

      battery->present = TRUE;
      battery->percentage = NUM (row, "percentage");
      battery->seconds = json_object_get_int_member (row, "seconds");
      check_free ("battery_text", input, cc_battery_text (battery), STR (row, "result"));
      cc_battery_free (battery);
      g_free (input);
    }
}

static void
test_battery_defaults (void)
{
  CcBattery *battery = cc_battery_new ();

  g_assert_false (battery->present);
  g_assert_cmpstr (battery->icon, ==, "battery-full-symbolic");
  cc_battery_free (battery);
}

/* ---- appearance, night light, event sounds ---- */

static void
test_mix (void)
{
  EACH_ROW ("mix", row)
    {
      char *input = describe ("%s %s %g", STR (row, "color"), STR (row, "other"), NUM (row, "amount"));

      check_free ("mix", input, cc_mix (STR (row, "color"), STR (row, "other"), NUM (row, "amount")), STR (row, "result"));
      g_free (input);
    }
  g_assert_null (cc_mix ("red", "#000000", 0.5));
  g_assert_null (cc_mix ("#12345", "#000000", 0.5));
  g_assert_null (cc_mix ("#12345g", "#000000", 0.5));
}

static void
test_theme_colours (void)
{
  EACH_ROW ("trough_for_theme", row)
    check_text ("trough_for_theme", STR (row, "theme"), cc_trough_for_theme (STR (row, "theme")), STR (row, "result"));
  EACH_ROW ("accent_for_theme", row)
    check_text ("accent_for_theme", STR (row, "theme"), cc_accent_for_theme (STR (row, "theme")), STR (row, "result"));
}

static void
test_white_point (void)
{
  EACH_ROW ("white_point", row)
    {
      JsonArray *want = json_object_get_array_member (row, "result");
      double got[3];

      cc_white_point (INT (row, "kelvin"), got);
      for (int i = 0; i < 3; i++)
        {
          /* pow() and log() may differ in the last bits between libm versions. */
          if (fabs (got[i] - json_array_get_double_element (want, i)) > 1e-12)
            g_error ("white_point %d channel %d: got %.17g, want %.17g", INT (row, "kelvin"), i, got[i],
                     json_array_get_double_element (want, i));
        }
    }
}

static void
test_modules_for (void)
{
  EACH_ROW ("modules_for", row)
    {
      char *input = describe ("\"%s\" %d", STR (row, "modules"), BOOL (row, "sounds"));

      check_free ("modules_for", input, cc_modules_for (STR (row, "modules"), BOOL (row, "sounds")), STR (row, "result"));
      g_free (input);
    }
}

/* ---- taskbar and the panel's clock ---- */

static CcPanelLayout *
layout_from_json (JsonObject *row)
{
  CcPanelLayout *layout = cc_panel_layout_new ();
  JsonArray *panels = json_object_get_array_member (row, "panels");
  JsonObject *ids = json_object_get_object_member (row, "plugin_ids");
  JsonObject *names = json_object_get_object_member (row, "names");
  GList *keys, *key;

  for (guint i = 0; i < json_array_get_length (panels); i++)
    {
      int panel = (int) json_array_get_int_element (panels, i);

      g_array_append_val (layout->panels, panel);
    }
  keys = json_object_get_members (ids);
  for (key = keys; key != NULL; key = key->next)
    {
      JsonArray *list = json_object_get_array_member (ids, key->data);
      GArray *array = g_array_new (FALSE, FALSE, sizeof (int));

      for (guint i = 0; i < json_array_get_length (list); i++)
        {
          int plugin = (int) json_array_get_int_element (list, i);

          g_array_append_val (array, plugin);
        }
      g_hash_table_insert (layout->plugin_ids, GINT_TO_POINTER (atoi (key->data)), array);
    }
  g_list_free (keys);
  keys = json_object_get_members (names);
  for (key = keys; key != NULL; key = key->next)
    g_hash_table_insert (layout->names, GINT_TO_POINTER (atoi (key->data)),
                         g_strdup (json_object_get_string_member (names, key->data)));
  g_list_free (keys);
  return layout;
}

static void
test_panel_layouts (void)
{
  EACH_ROW ("panel_layouts", row)
    {
      CcPanelLayout *layout = layout_from_json (row);
      JsonObject *plans = json_object_get_object_member (row, "plans");
      GList *wanted_list = json_object_get_members (plans);

      check_text ("alignment", STR (row, "name"), cc_taskbar_alignment (layout),
                  json_object_get_null_member (row, "alignment") ? NULL : STR (row, "alignment"));
      g_assert_cmpint (cc_xfce_clock_shown (layout), ==, BOOL (row, "xfce_clock_shown"));
      for (GList *w = wanted_list; w != NULL; w = w->next)
        {
          JsonNode *node = json_object_get_member (plans, w->data);
          GPtrArray *got = cc_taskbar_plan (layout, w->data);

          if (JSON_NODE_HOLDS_NULL (node))
            {
              if (got != NULL)
                g_error ("plan %s, %s: got a plan, want none", STR (row, "name"), (char *) w->data);
              continue;
            }
          if (got == NULL)
            g_error ("plan %s, %s: got none", STR (row, "name"), (char *) w->data);
          JsonArray *want = json_node_get_array (node);

          g_assert_cmpuint (got->len, ==, json_array_get_length (want));
          for (guint i = 0; i < got->len; i++)
            {
              CcPanelValue *value = g_ptr_array_index (got, i);
              JsonArray *pair = json_array_get_array_element (want, i);
              JsonArray *ints = json_array_get_array_element (pair, 1);

              check_text ("plan property", STR (row, "name"), value->property, json_array_get_string_element (pair, 0));
              g_assert_cmpuint (value->ints->len, ==, json_array_get_length (ints));
              for (guint k = 0; k < value->ints->len; k++)
                g_assert_cmpint (g_array_index (value->ints, int, k), ==, json_array_get_int_element (ints, k));
            }
          g_ptr_array_unref (got);
        }
      g_list_free (wanted_list);
      cc_panel_layout_free (layout);
    }
}

/* ---- drives, DDC, Bluetooth, session ---- */

static void
test_drive_name (void)
{
  EACH_ROW ("drive_name", row)
    {
      JsonArray *volumes = json_object_get_array_member (row, "volumes");
      char **names = g_new0 (char *, json_array_get_length (volumes) + 1);

      for (guint i = 0; i < json_array_get_length (volumes); i++)
        names[i] = g_strdup (json_array_get_string_element (volumes, i));
      check_free ("drive_name", STR (row, "label"), cc_drive_name (STR (row, "label"), names), STR (row, "result"));
      g_strfreev (names);
    }
  check_free ("drive_name", "no list", cc_drive_name (NULL, NULL), "");
}

static void
test_ddc_displays (void)
{
  EACH_ROW ("ddc_displays", row)
    {
      JsonArray *want = json_object_get_array_member (row, "result");
      GPtrArray *got = cc_ddc_displays (STR (row, "output"));

      g_assert_cmpuint (got->len, ==, json_array_get_length (want));
      for (guint i = 0; i < got->len; i++)
        {
          CcDdcDisplay *display = g_ptr_array_index (got, i);
          JsonObject *expected = json_array_get_object_element (want, i);

          g_assert_cmpint (display->bus, ==, INT (expected, "bus"));
          check_text ("ddc name", STR (row, "output"), display->name, STR (expected, "name"));
          g_assert_cmpfloat (display->fraction, ==, NUM (expected, "fraction"));
          g_assert_cmpint (display->max, ==, INT (expected, "max"));
        }
      g_ptr_array_unref (got);
    }
}

static void
test_bluetooth_visible (void)
{
  EACH_ROW ("bluetooth_visible", row)
    {
      JsonArray *devices = json_object_get_array_member (row, "devices");
      JsonArray *want = json_object_get_array_member (row, "result");
      GPtrArray *all = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_bluetooth_device_free);
      GPtrArray *got;

      for (guint i = 0; i < json_array_get_length (devices); i++)
        {
          JsonObject *entry = json_array_get_object_element (devices, i);
          CcBluetoothDevice *device = cc_bluetooth_device_new ();

          g_free (device->path);
          g_free (device->name);
          device->path = g_strdup (STR (entry, "path"));
          device->name = g_strdup (STR (entry, "name"));
          device->connected = BOOL (entry, "connected");
          device->paired = BOOL (entry, "paired");
          device->battery = json_object_get_null_member (entry, "battery") ? -1 : INT (entry, "battery");
          g_ptr_array_add (all, device);
        }
      got = cc_bluetooth_visible (all, BOOL (row, "discovering"));
      g_assert_cmpuint (got->len, ==, json_array_get_length (want));
      for (guint i = 0; i < got->len; i++)
        check_text ("bluetooth_visible", "device", ((CcBluetoothDevice *) g_ptr_array_index (got, i))->path,
                    json_array_get_string_element (want, i));
      g_ptr_array_unref (got);
      g_ptr_array_unref (all);
    }
}

static void
test_logind_can (void)
{
  EACH_ROW ("logind_can", row)
    g_assert_cmpint (cc_logind_can (STR (row, "answer")), ==, BOOL (row, "result"));
  g_assert_false (cc_logind_can (NULL));
}

/* ---- clock ---- */

static void
test_clock (void)
{
  EACH_ROW ("clock", row)
    {
      JsonArray *at = json_object_get_array_member (row, "instant");
      GDateTime *now = g_date_time_new_utc (json_array_get_int_element (at, 0), json_array_get_int_element (at, 1),
                                            json_array_get_int_element (at, 2), json_array_get_int_element (at, 3),
                                            json_array_get_int_element (at, 4), json_array_get_int_element (at, 5));
      char *input = describe ("%d-%d-%d %d:%d %s", (int) json_array_get_int_element (at, 0),
                              (int) json_array_get_int_element (at, 1), (int) json_array_get_int_element (at, 2),
                              (int) json_array_get_int_element (at, 3), (int) json_array_get_int_element (at, 4),
                              STR (row, "language"));

      check_free ("time_label", input, cc_time_label (now, STR (row, "language")), STR (row, "time_label"));
      check_free ("long_date", input, cc_long_date (now, STR (row, "language")), STR (row, "long_date"));
      g_free (input);
      g_date_time_unref (now);
    }
}

/* ---- util ---- */

static const char *hooked_command;
static int hook_calls;

static gboolean
spawn_hook (const char *const *argv)
{
  hook_calls++;
  g_free ((char *) hooked_command);
  hooked_command = g_strjoinv (" ", (char **) argv);
  return strcmp (argv[0], "refused") != 0;
}

static void
test_spawn_hook (void)
{
  const char *const open_settings[] = { "xfce4-settings-manager", "--page", "x", NULL };
  const char *const refused[] = { "refused", NULL };

  cc_spawn_set_hook (spawn_hook);
  g_assert_true (cc_spawn (open_settings));
  g_assert_cmpint (hook_calls, ==, 1);
  g_assert_cmpstr (hooked_command, ==, "xfce4-settings-manager --page x");
  g_assert_false (cc_spawn (refused));
  g_assert_cmpint (hook_calls, ==, 2);
  cc_spawn_set_hook (NULL);
  g_free ((char *) hooked_command);
  hooked_command = NULL;
}

static void
test_first_line (void)
{
  const char *inputs[] = { "", "   \n\t\n", "one", "\n\n  two  \nthree", "a\r\nb", "\r\n  x\r\n", NULL };
  const char *wanted[] = { "", "", "one", "two", "a", "x" };

  for (int i = 0; inputs[i] != NULL; i++)
    check_free ("first_line", inputs[i], cc_first_line (inputs[i]), wanted[i]);
  check_free ("first_line", "NULL", cc_first_line (NULL), "");
}

static void
test_command_exists (void)
{
  g_assert_true (cc_command_exists ("sh"));
  g_assert_true (cc_command_exists ("/bin/sh"));
  g_assert_false (cc_command_exists ("caramos-no-such-program-xyz"));
  g_assert_false (cc_command_exists ("/nonexistent/caramos-no-such-program"));
  g_assert_false (cc_command_exists ("/tmp"));
  g_assert_false (cc_command_exists (""));
  g_assert_false (cc_command_exists (NULL));
}

static int run_calls;
static gboolean run_ok = TRUE;
static char *run_out, *run_err;

static void
run_done (gboolean ok, const char *out, const char *err, gpointer user_data)
{
  run_calls++;
  run_ok = ok;
  g_free (run_out);
  g_free (run_err);
  run_out = g_strdup (out);
  run_err = g_strdup (err);
  g_main_loop_quit (user_data);
}

static void
test_run_async_failed_start (void)
{
  const char *const missing[] = { "/nonexistent/caramos-no-such-program", NULL };
  GMainLoop *loop = g_main_loop_new (NULL, FALSE);

  run_calls = 0;
  cc_run_async (missing, run_done, loop);
  g_assert_cmpint (run_calls, ==, 0); /* not before cc_run_async returns */
  g_main_loop_run (loop);
  g_assert_cmpint (run_calls, ==, 1);
  g_assert_false (run_ok);
  g_assert_cmpstr (run_out, ==, "");
  g_assert_cmpuint (strlen (run_err), >, 0);
  g_main_loop_unref (loop);
}

static void
test_run_async_output_and_no_stdin (void)
{
  /* `cat` ends at once only when its standard input is closed; it must not wait for the test's own. */
  const char *const cat[] = { "sh", "-c", "cat; echo done; echo oops >&2", NULL };
  const char *const fails[] = { "sh", "-c", "exit 3", NULL };
  GMainLoop *loop = g_main_loop_new (NULL, FALSE);

  run_calls = 0;
  cc_run_async (cat, run_done, loop);
  g_main_loop_run (loop);
  g_assert_true (run_ok);
  g_assert_cmpstr (run_out, ==, "done\n");
  g_assert_cmpstr (run_err, ==, "oops\n");
  cc_run_async (fails, run_done, loop);
  g_main_loop_run (loop);
  g_assert_false (run_ok);
  g_assert_cmpint (run_calls, ==, 2);
  g_main_loop_unref (loop);
  g_clear_pointer (&run_out, g_free);
  g_clear_pointer (&run_err, g_free);
}

int
main (int argc, char **argv)
{
  int status;

  g_test_init (&argc, &argv, NULL);
  fixture = load_json ("text.json");
  g_test_add_func ("/text/volume-icon", test_volume_icon);
  g_test_add_func ("/text/percent", test_percent_text);
  g_test_add_func ("/text/device-and-connectivity", test_device_and_connectivity_text);
  g_test_add_func ("/text/wifi-signal-icon", test_wifi_signal_icon);
  g_test_add_func ("/text/network-text", test_network_text);
  g_test_add_func ("/text/network-defaults", test_network_defaults);
  g_test_add_func ("/text/split-nmcli", test_split_nmcli);
  g_test_add_func ("/text/vpn-profiles", test_parse_vpn_profiles);
  g_test_add_func ("/text/profile-label", test_profile_label);
  g_test_add_func ("/text/estimate-and-battery", test_estimate_and_battery_text);
  g_test_add_func ("/text/battery-defaults", test_battery_defaults);
  g_test_add_func ("/text/mix", test_mix);
  g_test_add_func ("/text/theme-colours", test_theme_colours);
  g_test_add_func ("/text/white-point", test_white_point);
  g_test_add_func ("/text/modules-for", test_modules_for);
  g_test_add_func ("/text/panel-layouts", test_panel_layouts);
  g_test_add_func ("/text/drive-name", test_drive_name);
  g_test_add_func ("/text/ddc-displays", test_ddc_displays);
  g_test_add_func ("/text/bluetooth-visible", test_bluetooth_visible);
  g_test_add_func ("/text/logind-can", test_logind_can);
  g_test_add_func ("/text/clock", test_clock);
  g_test_add_func ("/util/spawn-hook", test_spawn_hook);
  g_test_add_func ("/util/first-line", test_first_line);
  g_test_add_func ("/util/command-exists", test_command_exists);
  g_test_add_func ("/util/run-async-failed-start", test_run_async_failed_start);
  g_test_add_func ("/util/run-async-output-no-stdin", test_run_async_output_and_no_stdin);
  status = g_test_run ();
  g_object_unref (fixture);
  return status;
}
