/*
 * CaramOS Control Center for the Xfce panel: Bluetooth.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <gio/gio.h>
#include <string.h>

#include "cc-bluetooth.h"
#include "cc-weak.h"

#define BLUEZ "org.bluez"
#define ADAPTER "org.bluez.Adapter1"
#define DEVICE "org.bluez.Device1"
#define BATTERY "org.bluez.Battery1"
#define CALL_TIMEOUT_MS 30000

struct _CcBluetoothBackend
{
  GObject parent;
  CcBluetoothState state;
  GDBusObjectManager *manager;
  GCancellable *cancellable;
  guint watch_id;
  guint change_id;
  char *adapter_path;
};

G_DEFINE_FINAL_TYPE (CcBluetoothBackend, cc_bluetooth_backend, G_TYPE_OBJECT)

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};
static guint signals[N_SIGNALS];

static void
state_clear (CcBluetoothState *state)
{
  g_clear_pointer (&state->devices, g_ptr_array_unref);
}

/* No adapter, no devices. */
static void
state_reset (CcBluetoothBackend *self)
{
  state_clear (&self->state);
  self->state.available = FALSE;
  self->state.powered = FALSE;
  self->state.discovering = FALSE;
  self->state.devices = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_bluetooth_device_free);
  g_clear_pointer (&self->adapter_path, g_free);
}

static void
changed (CcBluetoothBackend *self)
{
  g_signal_emit (self, signals[SIGNAL_CHANGED], 0);
}

static GVariant *
prop (GDBusProxy *proxy, const char *name)
{
  return proxy != NULL ? g_dbus_proxy_get_cached_property (proxy, name) : NULL;
}

static gboolean
bool_prop (GDBusProxy *proxy, const char *name)
{
  GVariant *value = prop (proxy, name);
  gboolean result = value != NULL && g_variant_is_of_type (value, G_VARIANT_TYPE_BOOLEAN)
                    && g_variant_get_boolean (value);

  g_clear_pointer (&value, g_variant_unref);
  return result;
}

/* The string property NAME, "" when it is not there. */
static char *
string_prop (GDBusProxy *proxy, const char *name)
{
  GVariant *value = prop (proxy, name);
  char *result = value != NULL && g_variant_is_of_type (value, G_VARIANT_TYPE_STRING)
                     ? g_variant_dup_string (value, NULL)
                     : g_strdup ("");

  g_clear_pointer (&value, g_variant_unref);
  return result;
}

static gint
compare_paths (gconstpointer a, gconstpointer b)
{
  return strcmp (g_dbus_object_get_object_path (*(GDBusObject *const *) a),
                 g_dbus_object_get_object_path (*(GDBusObject *const *) b));
}

static CcBluetoothDevice *
copy_device (const CcBluetoothDevice *from)
{
  CcBluetoothDevice *device = cc_bluetooth_device_new ();

  g_free (device->path);
  g_free (device->name);
  device->path = g_strdup (from->path);
  device->name = g_strdup (from->name);
  device->connected = from->connected;
  device->paired = from->paired;
  device->battery = from->battery;
  return device;
}

static void
refresh (CcBluetoothBackend *self)
{
  GList *objects;
  GPtrArray *sorted, *devices, *shown;
  GDBusProxy *adapter = NULL;

  if (self->manager == NULL)
    return;
  /* The first adapter by path (BlueZ names them hci0, hci1, ...): the order of the manager's list is not fixed. */
  objects = g_dbus_object_manager_get_objects (self->manager);
  sorted = g_ptr_array_new ();
  for (GList *l = objects; l != NULL; l = l->next)
    g_ptr_array_add (sorted, l->data);
  g_ptr_array_sort (sorted, compare_paths);
  devices = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_bluetooth_device_free);
  for (guint i = 0; i < sorted->len; i++)
    {
      GDBusObject *object = g_ptr_array_index (sorted, i);
      GDBusInterface *adapter_iface = g_dbus_object_get_interface (object, ADAPTER);
      GDBusInterface *device_iface = g_dbus_object_get_interface (object, DEVICE);

      if (adapter_iface != NULL && adapter == NULL)
        adapter = g_object_ref (G_DBUS_PROXY (adapter_iface));
      if (adapter_iface != NULL)
        g_object_unref (adapter_iface);
      if (device_iface != NULL)
        {
          GDBusProxy *proxy = G_DBUS_PROXY (device_iface);
          char *name = string_prop (proxy, "Alias");
          GDBusInterface *battery_iface;

          if (name[0] == '\0')
            {
              g_free (name);
              name = string_prop (proxy, "Name");
            }
          if (name[0] != '\0')
            {
              CcBluetoothDevice *device = cc_bluetooth_device_new ();

              g_free (device->path);
              g_free (device->name);
              device->path = g_strdup (g_dbus_object_get_object_path (object));
              device->name = name;
              name = NULL;
              device->connected = bool_prop (proxy, "Connected");
              device->paired = bool_prop (proxy, "Paired");
              battery_iface = g_dbus_object_get_interface (object, BATTERY);
              if (battery_iface != NULL)
                {
                  GVariant *percentage = prop (G_DBUS_PROXY (battery_iface), "Percentage");

                  if (percentage != NULL && g_variant_is_of_type (percentage, G_VARIANT_TYPE_BYTE))
                    device->battery = g_variant_get_byte (percentage);
                  g_clear_pointer (&percentage, g_variant_unref);
                  g_object_unref (battery_iface);
                }
              g_ptr_array_add (devices, device);
            }
          g_free (name);
          g_object_unref (device_iface);
        }
    }
  state_clear (&self->state);
  g_free (self->adapter_path);
  self->adapter_path = adapter != NULL ? g_strdup (g_dbus_proxy_get_object_path (adapter)) : NULL;
  self->state.available = adapter != NULL;
  self->state.powered = bool_prop (adapter, "Powered");
  self->state.discovering = bool_prop (adapter, "Discovering");
  /* The visible ones, as copies: the state owns what it shows. */
  shown = cc_bluetooth_visible (devices, self->state.discovering);
  self->state.devices = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_bluetooth_device_free);
  for (guint i = 0; i < shown->len; i++)
    g_ptr_array_add (self->state.devices, copy_device (g_ptr_array_index (shown, i)));
  g_ptr_array_unref (shown);
  g_ptr_array_unref (devices);
  g_ptr_array_free (sorted, TRUE);
  g_list_free_full (objects, g_object_unref);
  g_clear_object (&adapter);
  changed (self);
}

static gboolean
changed_now (gpointer user_data)
{
  CcBluetoothBackend *self = user_data;

  self->change_id = 0;
  refresh (self);
  return G_SOURCE_REMOVE;
}

/* Changes come in bursts (a device appears with all its interfaces): one refresh after the delay. */
static void
on_change (gpointer instance, gpointer a, gpointer b, gpointer user_data)
{
  CcBluetoothBackend *self = user_data;

  if (self->change_id == 0)
    self->change_id = g_timeout_add (CC_BLUETOOTH_CHANGE_DELAY_MS, changed_now, self);
}

/* The manager's five signals have one, two or three arguments after the instance; this takes the first two and the
 * user data would be misplaced for fewer, so each shape gets its own function. */
static void
on_object_signal (GDBusObjectManager *manager, GDBusObject *object, gpointer user_data)
{
  on_change (manager, object, NULL, user_data);
}

static void
on_interface_signal (GDBusObjectManager *manager, GDBusObject *object, GDBusInterface *iface, gpointer user_data)
{
  on_change (manager, object, iface, user_data);
}

static void
on_properties_signal (GDBusObjectManagerClient *manager, GDBusObjectProxy *object, GDBusProxy *iface,
                      GVariant *props, GStrv invalidated, gpointer user_data)
{
  on_change (manager, object, iface, user_data);
}

static void
drop_manager (CcBluetoothBackend *self)
{
  if (self->manager != NULL)
    g_signal_handlers_disconnect_by_data (self->manager, self);
  g_clear_object (&self->manager);
  if (self->change_id != 0)
    g_source_remove (self->change_id);
  self->change_id = 0;
}

static void
on_manager (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;
  GDBusObjectManager *manager = G_DBUS_OBJECT_MANAGER (g_dbus_object_manager_client_new_for_bus_finish (result, &error));
  CcBluetoothBackend *self = cc_weak_take (data);

  if (manager == NULL)
    {
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_info ("BlueZ: %s", error->message);
      g_error_free (error);
      g_clear_object (&self);
      return;
    }
  if (self == NULL)
    {
      g_object_unref (manager);
      return;
    }
  drop_manager (self);
  self->manager = manager;
  g_signal_connect (manager, "object-added", G_CALLBACK (on_object_signal), self);
  g_signal_connect (manager, "object-removed", G_CALLBACK (on_object_signal), self);
  g_signal_connect (manager, "interface-added", G_CALLBACK (on_interface_signal), self);
  g_signal_connect (manager, "interface-removed", G_CALLBACK (on_interface_signal), self);
  g_signal_connect (manager, "interface-proxy-properties-changed", G_CALLBACK (on_properties_signal), self);
  refresh (self);
  g_object_unref (self);
}

static void
on_appeared (GDBusConnection *connection, const char *name, const char *owner, gpointer user_data)
{
  CcBluetoothBackend *self = user_data;

  g_dbus_object_manager_client_new_for_bus (G_BUS_TYPE_SYSTEM, G_DBUS_OBJECT_MANAGER_CLIENT_FLAGS_NONE, BLUEZ, "/",
                                            NULL, NULL, NULL, self->cancellable, on_manager, cc_weak_new (self));
}

static void
on_vanished (GDBusConnection *connection, const char *name, gpointer user_data)
{
  CcBluetoothBackend *self = user_data;

  drop_manager (self);
  state_reset (self);
  changed (self);
}

static void
cc_bluetooth_backend_dispose (GObject *object)
{
  CcBluetoothBackend *self = CC_BLUETOOTH_BACKEND (object);

  g_cancellable_cancel (self->cancellable);
  if (self->watch_id != 0)
    g_bus_unwatch_name (self->watch_id);
  self->watch_id = 0;
  drop_manager (self);
  g_clear_object (&self->cancellable);
  G_OBJECT_CLASS (cc_bluetooth_backend_parent_class)->dispose (object);
}

static void
cc_bluetooth_backend_finalize (GObject *object)
{
  CcBluetoothBackend *self = CC_BLUETOOTH_BACKEND (object);

  state_clear (&self->state);
  g_free (self->adapter_path);
  G_OBJECT_CLASS (cc_bluetooth_backend_parent_class)->finalize (object);
}

static void
cc_bluetooth_backend_class_init (CcBluetoothBackendClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_bluetooth_backend_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_bluetooth_backend_finalize;
  signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                          NULL, G_TYPE_NONE, 0);
}

static void
cc_bluetooth_backend_init (CcBluetoothBackend *self)
{
  state_reset (self);
  self->cancellable = g_cancellable_new ();
  self->watch_id = g_bus_watch_name (G_BUS_TYPE_SYSTEM, BLUEZ, G_BUS_NAME_WATCHER_FLAGS_NONE, on_appeared,
                                     on_vanished, self, NULL);
}

CcBluetoothBackend *
cc_bluetooth_backend_new (void)
{
  return g_object_new (CC_TYPE_BLUETOOTH_BACKEND, NULL);
}

const CcBluetoothState *
cc_bluetooth_backend_state (CcBluetoothBackend *self)
{
  return &self->state;
}

/* ---- actions ---- */

static void
on_call_done (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;
  GVariant *reply = g_dbus_connection_call_finish (G_DBUS_CONNECTION (source), result, &error);
  CcBluetoothBackend *self = cc_weak_take (data);

  if (reply != NULL)
    g_variant_unref (reply);
  if (error != NULL)
    {
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_info ("BlueZ: %s", error->message);
      g_error_free (error);
    }
  /* A cancelled call means the object is going: nothing to refresh. */
  if (self != NULL && !g_cancellable_is_cancelled (self->cancellable))
    refresh (self);
  g_clear_object (&self);
}

/* The manager has the connection to the system bus: nothing here asks for the bus again. FALSE when it is not there. */
static gboolean
call (CcBluetoothBackend *self, const char *path, const char *interface, const char *method, GVariant *parameters)
{
  GDBusConnection *connection;

  if (self->manager == NULL)
    {
      if (parameters != NULL)
        g_variant_unref (g_variant_ref_sink (parameters));
      return FALSE;
    }
  connection = g_dbus_object_manager_client_get_connection (G_DBUS_OBJECT_MANAGER_CLIENT (self->manager));
  g_dbus_connection_call (connection, BLUEZ, path, interface, method, parameters, NULL, G_DBUS_CALL_FLAGS_NONE,
                          CALL_TIMEOUT_MS, self->cancellable, on_call_done, cc_weak_new (self));
  return TRUE;
}

gboolean
cc_bluetooth_backend_set_powered (CcBluetoothBackend *self, gboolean powered)
{
  if (self->adapter_path == NULL)
    return FALSE;
  return call (self, self->adapter_path, "org.freedesktop.DBus.Properties", "Set",
               g_variant_new ("(ssv)", ADAPTER, "Powered", g_variant_new_boolean (powered)));
}

void
cc_bluetooth_backend_set_discovering (CcBluetoothBackend *self, gboolean discovering)
{
  if (self->adapter_path != NULL)
    call (self, self->adapter_path, ADAPTER, discovering ? "StartDiscovery" : "StopDiscovery", NULL);
}

void
cc_bluetooth_backend_toggle_device (CcBluetoothBackend *self, const CcBluetoothDevice *device)
{
  call (self, device->path, DEVICE, device->connected ? "Disconnect" : "Connect", NULL);
}
