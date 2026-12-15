/*
 * CaramOS Control Center for the Xfce panel: battery and power mode.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gio/gio.h>
#include <string.h>

#include "cc-power.h"
#include "cc-weak.h"

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint battery_signals[N_SIGNALS];

/* ---- battery ---- */

/* UPower's enumerations (UpDeviceKind, UpDeviceState): the values on the bus. */
#define UP_KIND_BATTERY 2
#define UP_KIND_UPS 3
#define UP_STATE_CHARGING 1
#define UP_STATE_PENDING_CHARGE 5

#define UPOWER_NAME "org.freedesktop.UPower"
#define UPOWER_DISPLAY_DEVICE "/org/freedesktop/UPower/devices/DisplayDevice"
#define UPOWER_DEVICE_INTERFACE "org.freedesktop.UPower.Device"

struct _CcBatteryBackend
{
  GObject parent;
  CcBattery *battery;
  GDBusProxy *proxy;
  GCancellable *cancellable;
};

G_DEFINE_FINAL_TYPE (CcBatteryBackend, cc_battery_backend, G_TYPE_OBJECT)

/* The cached property NAME, or NULL; the caller unrefs it. */
static GVariant *
cached (GDBusProxy *proxy, const char *name)
{
  return proxy != NULL ? g_dbus_proxy_get_cached_property (proxy, name) : NULL;
}

/* The cached property NAME when it has TYPE, else NULL (a service may send any type); the caller unrefs it. */
static GVariant *
cached_typed (GDBusProxy *proxy, const char *name, const GVariantType *type)
{
  GVariant *value = cached (proxy, name);

  if (value != NULL && !g_variant_is_of_type (value, type))
    g_clear_pointer (&value, g_variant_unref);
  return value;
}

/* TRUE when someone owns the proxy's service name (the answer of get_name_owner is a string to free). */
static gboolean
has_owner (GDBusProxy *proxy)
{
  char *owner = g_dbus_proxy_get_name_owner (proxy);
  gboolean has = owner != NULL;

  g_free (owner);
  return has;
}

static void
refresh_battery (CcBatteryBackend *self)
{
  GVariant *type, *state, *present, *percentage, *to_full, *to_empty, *icon;
  CcBattery *battery = cc_battery_new ();
  gboolean charging;

  if (self->proxy != NULL && has_owner (self->proxy))
    {
      guint kind, device_state;

      type = cached_typed (self->proxy, "Type", G_VARIANT_TYPE_UINT32);
      state = cached_typed (self->proxy, "State", G_VARIANT_TYPE_UINT32);
      present = cached_typed (self->proxy, "IsPresent", G_VARIANT_TYPE_BOOLEAN);
      percentage = cached_typed (self->proxy, "Percentage", G_VARIANT_TYPE_DOUBLE);
      to_full = cached_typed (self->proxy, "TimeToFull", G_VARIANT_TYPE_INT64);
      to_empty = cached_typed (self->proxy, "TimeToEmpty", G_VARIANT_TYPE_INT64);
      icon = cached_typed (self->proxy, "IconName", G_VARIANT_TYPE_STRING);
      kind = type != NULL ? g_variant_get_uint32 (type) : 0;
      device_state = state != NULL ? g_variant_get_uint32 (state) : 0;

      charging = device_state == UP_STATE_CHARGING || device_state == UP_STATE_PENDING_CHARGE;
      battery->present = present != NULL && g_variant_get_boolean (present)
                         && (kind == UP_KIND_BATTERY || kind == UP_KIND_UPS);
      battery->percentage = percentage != NULL ? g_variant_get_double (percentage) : 0.0;
      battery->charging = charging;
      if (charging)
        battery->seconds = to_full != NULL ? g_variant_get_int64 (to_full) : 0;
      else
        battery->seconds = to_empty != NULL ? g_variant_get_int64 (to_empty) : 0;
      if (icon != NULL && g_variant_get_string (icon, NULL)[0] != '\0')
        {
          g_free (battery->icon);
          battery->icon = g_strdup (g_variant_get_string (icon, NULL));
        }
      battery->ups = kind == UP_KIND_UPS;
      g_clear_pointer (&type, g_variant_unref);
      g_clear_pointer (&state, g_variant_unref);
      g_clear_pointer (&present, g_variant_unref);
      g_clear_pointer (&percentage, g_variant_unref);
      g_clear_pointer (&to_full, g_variant_unref);
      g_clear_pointer (&to_empty, g_variant_unref);
      g_clear_pointer (&icon, g_variant_unref);
    }
  cc_battery_free (self->battery);
  self->battery = battery;
  g_signal_emit (self, battery_signals[SIGNAL_CHANGED], 0);
}

static void
on_battery_changed (GDBusProxy *proxy, GVariant *changed, GStrv invalidated, gpointer user_data)
{
  refresh_battery (user_data);
}

static void
on_battery_owner (GObject *proxy, GParamSpec *pspec, gpointer user_data)
{
  refresh_battery (user_data);
}

static void
on_battery_proxy (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;
  GDBusProxy *proxy = g_dbus_proxy_new_for_bus_finish (result, &error);
  CcBatteryBackend *self = cc_weak_take (data);

  if (proxy == NULL)
    {
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_info ("UPower: %s", error->message);
      g_error_free (error);
      g_clear_object (&self);
      return;
    }
  if (self == NULL)
    {
      g_object_unref (proxy);
      return;
    }
  self->proxy = proxy;
  g_signal_connect (proxy, "g-properties-changed", G_CALLBACK (on_battery_changed), self);
  g_signal_connect (proxy, "notify::g-name-owner", G_CALLBACK (on_battery_owner), self);
  refresh_battery (self);
  g_object_unref (self);
}

static void
cc_battery_backend_dispose (GObject *object)
{
  CcBatteryBackend *self = CC_BATTERY_BACKEND (object);

  g_cancellable_cancel (self->cancellable);
  if (self->proxy != NULL)
    g_signal_handlers_disconnect_by_data (self->proxy, self);
  g_clear_object (&self->proxy);
  g_clear_object (&self->cancellable);
  G_OBJECT_CLASS (cc_battery_backend_parent_class)->dispose (object);
}

static void
cc_battery_backend_finalize (GObject *object)
{
  cc_battery_free (CC_BATTERY_BACKEND (object)->battery);
  G_OBJECT_CLASS (cc_battery_backend_parent_class)->finalize (object);
}

static void
cc_battery_backend_class_init (CcBatteryBackendClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_battery_backend_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_battery_backend_finalize;
  battery_signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_battery_backend_init (CcBatteryBackend *self)
{
  self->battery = cc_battery_new ();
  self->cancellable = g_cancellable_new ();
  g_dbus_proxy_new_for_bus (G_BUS_TYPE_SYSTEM, G_DBUS_PROXY_FLAGS_NONE, NULL, UPOWER_NAME, UPOWER_DISPLAY_DEVICE,
                            UPOWER_DEVICE_INTERFACE, self->cancellable, on_battery_proxy, cc_weak_new (self));
}

CcBatteryBackend *
cc_battery_backend_new (void)
{
  return g_object_new (CC_TYPE_BATTERY_BACKEND, NULL);
}

gboolean
cc_battery_backend_available (CcBatteryBackend *self)
{
  return self->proxy != NULL && has_owner (self->proxy);
}

const CcBattery *
cc_battery_backend_battery (CcBatteryBackend *self)
{
  return self->battery;
}

/* ---- power modes ---- */

static const char *const PROFILE_ORDER[] = { "performance", "balanced", "power-saver" };

/* power-profiles-daemon's own name first (UPower's clients know it so), then the one it has had since the start. */
static const struct
{
  const char *name, *path, *interface;
} PROFILE_SERVICES[] = {
  { "org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles",
    "org.freedesktop.UPower.PowerProfiles" },
  { "net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "net.hadess.PowerProfiles" },
};

#define SET_TIMEOUT_MS 10000

static guint profile_signals[N_SIGNALS];

struct _CcProfilesBackend
{
  GObject parent;
  CcProfilesState state;
  GDBusProxy *proxy;
  GCancellable *cancellable;
  guint error_id;
};

G_DEFINE_FINAL_TYPE (CcProfilesBackend, cc_profiles_backend, G_TYPE_OBJECT)

static void
clear_state_strings (CcProfilesState *state)
{
  g_clear_pointer (&state->active, g_free);
  g_clear_pointer (&state->degraded, g_free);
  g_clear_pointer (&state->pending, g_free);
  g_clear_pointer (&state->profiles, g_strfreev);
}

/* A state with no profiles and nothing pending, the strings never NULL. */
static void
reset_state (CcProfilesBackend *self, gboolean available, gboolean loading, gboolean error)
{
  clear_state_strings (&self->state);
  self->state.available = available;
  self->state.loading = loading;
  self->state.error = error;
  self->state.active = g_strdup ("");
  self->state.degraded = g_strdup ("");
  self->state.pending = g_strdup ("");
  self->state.profiles = g_new0 (char *, 1);
}

static void
profiles_changed (CcProfilesBackend *self)
{
  g_signal_emit (self, profile_signals[SIGNAL_CHANGED], 0);
}

static void
refresh_profiles (CcProfilesBackend *self)
{
  GVariant *active, *profiles, *degraded;
  GPtrArray *known;
  gboolean error = self->state.error;

  if (self->proxy == NULL)
    return;
  active = cached (self->proxy, "ActiveProfile");
  profiles = cached (self->proxy, "Profiles");
  degraded = cached (self->proxy, "PerformanceDegraded");
  known = g_ptr_array_new_with_free_func (g_free);
  if (profiles != NULL && g_variant_is_of_type (profiles, G_VARIANT_TYPE ("aa{sv}")))
    {
      GVariantIter it;
      GVariant *entry;
      char *name;

      g_variant_iter_init (&it, profiles);
      while ((entry = g_variant_iter_next_value (&it)) != NULL)
        {
          if (g_variant_lookup (entry, "Profile", "s", &name))
            g_ptr_array_add (known, name);
          g_variant_unref (entry);
        }
    }
  reset_state (self, active != NULL, FALSE, error);
  if (active != NULL && g_variant_is_of_type (active, G_VARIANT_TYPE_STRING))
    {
      g_free (self->state.active);
      self->state.active = g_variant_dup_string (active, NULL);
    }
  if (degraded != NULL && g_variant_is_of_type (degraded, G_VARIANT_TYPE_STRING))
    {
      g_free (self->state.degraded);
      self->state.degraded = g_variant_dup_string (degraded, NULL);
    }
  g_free (self->state.profiles);
  self->state.profiles = g_new0 (char *, G_N_ELEMENTS (PROFILE_ORDER) + 1);
  for (guint i = 0, out = 0; i < G_N_ELEMENTS (PROFILE_ORDER); i++)
    for (guint k = 0; k < known->len; k++)
      if (strcmp (g_ptr_array_index (known, k), PROFILE_ORDER[i]) == 0)
        {
          self->state.profiles[out++] = g_strdup (PROFILE_ORDER[i]);
          break;
        }
  g_ptr_array_free (known, TRUE);
  g_clear_pointer (&active, g_variant_unref);
  g_clear_pointer (&profiles, g_variant_unref);
  g_clear_pointer (&degraded, g_variant_unref);
  profiles_changed (self);
}

static void
on_profiles_changed (GDBusProxy *proxy, GVariant *changed, GStrv invalidated, gpointer user_data)
{
  refresh_profiles (user_data);
}

static void
on_profiles_proxy (GObject *source, GAsyncResult *result, gpointer user_data);

/* What a proxy request for service INDEX hands to its callback. */
typedef struct
{
  GWeakRef weak;
  guint index;
} TryData;

static void
try_service (CcProfilesBackend *self, guint index)
{
  TryData *data;

  if (index >= G_N_ELEMENTS (PROFILE_SERVICES))
    {
      reset_state (self, FALSE, FALSE, FALSE);
      profiles_changed (self);
      return;
    }
  data = g_new0 (TryData, 1);
  g_weak_ref_init (&data->weak, self);
  data->index = index;
  g_dbus_proxy_new_for_bus (G_BUS_TYPE_SYSTEM, G_DBUS_PROXY_FLAGS_NONE, NULL, PROFILE_SERVICES[index].name,
                            PROFILE_SERVICES[index].path, PROFILE_SERVICES[index].interface, self->cancellable,
                            on_profiles_proxy, data);
}

static void
on_profiles_owner (GObject *proxy, GParamSpec *pspec, gpointer user_data)
{
  refresh_profiles (user_data);
}

static void
on_profiles_proxy (GObject *source, GAsyncResult *result, gpointer user_data)
{
  TryData *data = user_data;
  GError *error = NULL;
  GDBusProxy *proxy = g_dbus_proxy_new_for_bus_finish (result, &error);
  CcProfilesBackend *self = g_weak_ref_get (&data->weak);
  guint index = data->index;

  g_weak_ref_clear (&data->weak);
  g_free (data);
  if (proxy == NULL)
    {
      gboolean cancelled = g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED);

      if (!cancelled)
        g_info ("power profiles %s: %s", PROFILE_SERVICES[index].name, error->message);
      g_error_free (error);
      if (self != NULL && !cancelled)
        try_service (self, index + 1);
      g_clear_object (&self);
      return;
    }
  if (self == NULL)
    {
      g_object_unref (proxy);
      return;
    }
  if (!has_owner (proxy))
    {
      g_object_unref (proxy);
      try_service (self, index + 1);
      g_object_unref (self);
      return;
    }
  self->proxy = proxy;
  g_signal_connect (proxy, "g-properties-changed", G_CALLBACK (on_profiles_changed), self);
  /* When the daemon leaves its properties go, and the object is unavailable until it is back. */
  g_signal_connect (proxy, "notify::g-name-owner", G_CALLBACK (on_profiles_owner), self);
  refresh_profiles (self);
  g_object_unref (self);
}

static gboolean
clear_error (gpointer user_data)
{
  CcProfilesBackend *self = user_data;

  self->error_id = 0;
  self->state.error = FALSE;
  profiles_changed (self);
  return G_SOURCE_REMOVE;
}

static void
on_profile_set (GObject *source, GAsyncResult *result, gpointer user_data)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);
  CcProfilesBackend *self = cc_weak_take (user_data);

  if (reply != NULL)
    g_variant_unref (reply);
  if (reply == NULL && g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
    {
      g_error_free (error);
      g_clear_object (&self);
      return;
    }
  if (self == NULL)
    {
      g_clear_error (&error);
      return;
    }
  if (reply != NULL)
    self->state.error = FALSE;
  else
    {
      g_info ("power profile: %s", error->message);
      g_error_free (error);
      self->state.error = TRUE;
      if (self->error_id != 0)
        g_source_remove (self->error_id);
      self->error_id = g_timeout_add_seconds (CC_PROFILES_ERROR_SECONDS, clear_error, self);
    }
  g_free (self->state.pending);
  self->state.pending = g_strdup ("");
  refresh_profiles (self);
  g_object_unref (self);
}

void
cc_profiles_backend_set_profile (CcProfilesBackend *self, const char *profile)
{
  if (self->proxy == NULL || strcmp (profile, self->state.active) == 0)
    return;
  g_free (self->state.pending);
  self->state.pending = g_strdup (profile);
  self->state.error = FALSE;
  if (self->error_id != 0)
    {
      g_source_remove (self->error_id);
      self->error_id = 0;
    }
  profiles_changed (self);
  g_dbus_connection_call (g_dbus_proxy_get_connection (self->proxy), g_dbus_proxy_get_name (self->proxy),
                          g_dbus_proxy_get_object_path (self->proxy), "org.freedesktop.DBus.Properties", "Set",
                          g_variant_new ("(ssv)", g_dbus_proxy_get_interface_name (self->proxy), "ActiveProfile",
                                         g_variant_new_string (profile)),
                          NULL, G_DBUS_CALL_FLAGS_NONE, SET_TIMEOUT_MS, self->cancellable, on_profile_set,
                          cc_weak_new (self));
}

const CcProfilesState *
cc_profiles_backend_state (CcProfilesBackend *self)
{
  return &self->state;
}

static void
cc_profiles_backend_dispose (GObject *object)
{
  CcProfilesBackend *self = CC_PROFILES_BACKEND (object);

  g_cancellable_cancel (self->cancellable);
  if (self->error_id != 0)
    g_source_remove (self->error_id);
  self->error_id = 0;
  if (self->proxy != NULL)
    g_signal_handlers_disconnect_by_data (self->proxy, self);
  g_clear_object (&self->proxy);
  g_clear_object (&self->cancellable);
  G_OBJECT_CLASS (cc_profiles_backend_parent_class)->dispose (object);
}

static void
cc_profiles_backend_finalize (GObject *object)
{
  clear_state_strings (&CC_PROFILES_BACKEND (object)->state);
  G_OBJECT_CLASS (cc_profiles_backend_parent_class)->finalize (object);
}

static void
cc_profiles_backend_class_init (CcProfilesBackendClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_profiles_backend_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_profiles_backend_finalize;
  profile_signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_profiles_backend_init (CcProfilesBackend *self)
{
  reset_state (self, FALSE, TRUE, FALSE);
  self->cancellable = g_cancellable_new ();
  try_service (self, 0);
}

CcProfilesBackend *
cc_profiles_backend_new (void)
{
  return g_object_new (CC_TYPE_PROFILES_BACKEND, NULL);
}
