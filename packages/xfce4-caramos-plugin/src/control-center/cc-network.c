/*
 * CaramOS Control Center for the Xfce panel: wired network, Wi-Fi and VPN.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#include <NetworkManager.h>
#include <string.h>

#include "cc-i18n.h"
#include "cc-network.h"
#include "cc-util.h"
#include "cc-weak.h"

enum
{
  SIGNAL_CHANGED,
  N_SIGNALS
};

/* ---- network ---- */

struct _CcNetworkBackend
{
  GObject parent;
  CcNetworkState *state;
  NMClient *client;
  GCancellable *cancellable;
  GPtrArray *watched; /* the devices whose signals are connected (references) */
  GHashTable *new_networks; /* the UUIDs of the profiles made in this session that never had a connection */
  guint change_id;
  guint scan_id;
};

G_DEFINE_FINAL_TYPE (CcNetworkBackend, cc_network_backend, G_TYPE_OBJECT)

static guint network_signals[N_SIGNALS];

static void refresh (CcNetworkBackend *self);

/* ---- a new network is up ---- */

/* CaramOS Xfce tells nm-applet to be silent when a connection comes up (60-xfce.override), because it said so at every
 * login. The first connection to a new network is told here. Not when nm-applet tells it itself, nor for a person who
 * chose "Don't show this message again" there: then the key has a value of their own. */
static gboolean
ours_to_tell (void)
{
  GSettingsSchemaSource *source = g_settings_schema_source_get_default ();
  GSettingsSchema *schema = source != NULL ? g_settings_schema_source_lookup (source, "org.gnome.nm-applet", TRUE) : NULL;
  GSettings *settings;
  GVariant *own;
  gboolean ours;

  if (schema == NULL)
    return FALSE;
  ours = g_settings_schema_has_key (schema, "disable-connected-notifications");
  if (ours)
    {
      settings = g_settings_new_full (schema, NULL, NULL);
      own = g_settings_get_user_value (settings, "disable-connected-notifications");
      ours = own == NULL && g_settings_get_boolean (settings, "disable-connected-notifications");
      g_clear_pointer (&own, g_variant_unref);
      g_object_unref (settings);
    }
  g_settings_schema_unref (schema);
  return ours;
}

static void
tell_connected (NMActiveConnection *active)
{
  const char *id = nm_active_connection_get_id (active), *type = nm_active_connection_get_connection_type (active);
  gboolean wifi = g_strcmp0 (type, NM_SETTING_WIRELESS_SETTING_NAME) == 0;
  char *summary;

  if (!ours_to_tell ())
    return;
  if (wifi)
    summary = g_strdup_printf (P_ ("Connected to Wi-Fi “%s”"), id != NULL ? id : "");
  else if (g_strcmp0 (type, NM_SETTING_WIRED_SETTING_NAME) == 0)
    summary = g_strdup (P_ ("Connected to the wired network"));
  else
    summary = g_strdup_printf (P_ ("Connected to “%s”"), id != NULL ? id : "");
  cc_notify (_("CaramOS Control Center"), summary, "", wifi ? "network-wireless" : "network-wired", TRUE);
  g_free (summary);
}

/* NetworkManager keeps the time of a profile's last connection, also over a restart: 0 is one that never had any. */
static void
on_connection_added (NMClient *client, NMRemoteConnection *remote, gpointer user_data)
{
  CcNetworkBackend *self = user_data;
  NMSettingConnection *setting = nm_connection_get_setting_connection (NM_CONNECTION (remote));
  NMSettingWireless *wifi = nm_connection_get_setting_wireless (NM_CONNECTION (remote));

  if (setting == NULL || nm_setting_connection_get_timestamp (setting) != 0
      || nm_setting_connection_get_uuid (setting) == NULL
      || (wifi != NULL && g_strcmp0 (nm_setting_wireless_get_mode (wifi), NM_SETTING_WIRELESS_MODE_AP) == 0))
    return;
  g_hash_table_add (self->new_networks, g_strdup (nm_setting_connection_get_uuid (setting)));
}

static void
tell_new_networks (CcNetworkBackend *self, GPtrArray *devices)
{
  for (guint i = 0; i < devices->len && g_hash_table_size (self->new_networks) > 0; i++)
    {
      NMDevice *device = g_ptr_array_index (devices, i);
      NMActiveConnection *active = nm_device_get_active_connection (device);
      const char *uuid = active != NULL ? nm_active_connection_get_uuid (active) : NULL;

      if (uuid != NULL && nm_device_get_state (device) == NM_DEVICE_STATE_ACTIVATED
          && g_hash_table_remove (self->new_networks, uuid))
        tell_connected (active);
    }
}

static void
set_state (CcNetworkBackend *self, CcNetworkState *state)
{
  cc_network_state_free (self->state);
  self->state = state;
}

static gboolean
changed_now (gpointer user_data)
{
  CcNetworkBackend *self = user_data;

  self->change_id = 0;
  refresh (self);
  return G_SOURCE_REMOVE;
}

/* NetworkManager's changes come in bursts (a connection going up changes the device, the connection and the
 * connectivity): one refresh after the delay. Every signal connected here has one argument after the instance. */
static void
on_change (gpointer instance, gpointer argument, gpointer user_data)
{
  CcNetworkBackend *self = user_data;

  if (self->change_id == 0)
    self->change_id = g_timeout_add (CC_NETWORK_CHANGE_DELAY_MS, changed_now, self);
}

static void
on_device_state (NMDevice *device, guint new_state, guint old_state, guint reason, gpointer user_data)
{
  on_change (device, NULL, user_data);
}

static void
unwatch_devices (CcNetworkBackend *self)
{
  for (guint i = 0; i < self->watched->len; i++)
    g_signal_handlers_disconnect_by_data (g_ptr_array_index (self->watched, i), self);
  g_ptr_array_set_size (self->watched, 0);
}

static void
watch_devices (CcNetworkBackend *self, GPtrArray *devices)
{
  static const char *const wifi_signals[] = { "access-point-added", "access-point-removed",
                                              "notify::active-access-point", "notify::last-scan" };

  unwatch_devices (self);
  for (guint i = 0; i < devices->len; i++)
    {
      NMDevice *device = g_ptr_array_index (devices, i);

      g_ptr_array_add (self->watched, g_object_ref (device));
      g_signal_connect (device, "state-changed", G_CALLBACK (on_device_state), self);
      if (NM_IS_DEVICE_WIFI (device))
        for (guint j = 0; j < G_N_ELEMENTS (wifi_signals); j++)
          g_signal_connect (device, wifi_signals[j], G_CALLBACK (on_change), self);
    }
}

/* The managed devices, in NetworkManager's order (not owned). */
static GPtrArray *
managed_devices (NMClient *client)
{
  const GPtrArray *all = nm_client_get_devices (client);
  GPtrArray *devices = g_ptr_array_new ();

  for (guint i = 0; all != NULL && i < all->len; i++)
    if (nm_device_get_managed (g_ptr_array_index (all, i)))
      g_ptr_array_add (devices, g_ptr_array_index (all, i));
  return devices;
}

static NMDevice *
first_wifi (GPtrArray *devices)
{
  for (guint i = 0; i < devices->len; i++)
    if (NM_IS_DEVICE_WIFI (g_ptr_array_index (devices, i)))
      return g_ptr_array_index (devices, i);
  return NULL;
}

static CcWiredDevice *
wired_device (NMDevice *device)
{
  CcWiredDevice *wired = cc_wired_device_new ();
  NMActiveConnection *active = nm_device_get_active_connection (device);
  NMIPConfig *ip4 = nm_device_get_ip4_config (device);

  g_free (wired->iface);
  wired->iface = g_strdup (nm_device_get_iface (device) != NULL ? nm_device_get_iface (device) : "");
  wired->state = nm_device_get_state (device);
  if (active != NULL && nm_active_connection_get_id (active) != NULL)
    {
      g_free (wired->connection);
      wired->connection = g_strdup (nm_active_connection_get_id (active));
    }
  wired->carrier = nm_device_ethernet_get_carrier (NM_DEVICE_ETHERNET (device));
  wired->speed = nm_device_ethernet_get_speed (NM_DEVICE_ETHERNET (device));
  if (ip4 != NULL)
    {
      GPtrArray *addresses = nm_ip_config_get_addresses (ip4);
      const char *const *dns = nm_ip_config_get_nameservers (ip4);

      if (addresses != NULL && addresses->len > 0)
        {
          NMIPAddress *address = g_ptr_array_index (addresses, 0);

          g_free (wired->address);
          wired->address = g_strdup_printf ("%s/%u", nm_ip_address_get_address (address),
                                            nm_ip_address_get_prefix (address));
        }
      if (nm_ip_config_get_gateway (ip4) != NULL)
        {
          g_free (wired->gateway);
          wired->gateway = g_strdup (nm_ip_config_get_gateway (ip4));
        }
      if (dns != NULL)
        {
          g_strfreev (wired->dns);
          wired->dns = g_strdupv ((char **) dns);
        }
    }
  return wired;
}

/* (secure, enterprise) of an access point. */
static void
ap_security (NMAccessPoint *ap, gboolean *secure, gboolean *enterprise)
{
  guint wpa = nm_access_point_get_wpa_flags (ap), rsn = nm_access_point_get_rsn_flags (ap);

  *enterprise = ((wpa | rsn) & NM_802_11_AP_SEC_KEY_MGMT_802_1X) != 0;
  *secure = *enterprise || rsn != 0 || wpa != 0 || (nm_access_point_get_flags (ap) & NM_802_11_AP_FLAGS_PRIVACY) != 0;
}

static char *
ssid_text (NMAccessPoint *ap)
{
  GBytes *ssid = nm_access_point_get_ssid (ap);
  gsize size;
  const guint8 *data;
  char *text;

  if (ssid == NULL)
    return g_strdup ("");
  data = g_bytes_get_data (ssid, &size);
  text = nm_utils_ssid_to_utf8 (data, size);
  return text != NULL ? text : g_strdup ("");
}

static gint
compare_networks (gconstpointer a, gconstpointer b)
{
  const CcWifiNetwork *x = *(CcWifiNetwork *const *) a, *y = *(CcWifiNetwork *const *) b;
  char *x_ssid, *y_ssid;
  int result;

  if (x->active != y->active)
    return x->active ? -1 : 1;
  if (x->saved != y->saved)
    return x->saved ? -1 : 1;
  if (x->strength != y->strength)
    return y->strength - x->strength;
  x_ssid = g_utf8_strdown (x->ssid, -1);
  y_ssid = g_utf8_strdown (y->ssid, -1);
  result = strcmp (x_ssid, y_ssid);
  g_free (x_ssid);
  g_free (y_ssid);
  return result;
}

/* The networks in reach: access points of one name and one kind of security are one network, shown with its best
 * access point (the active one, else the strongest) and its saved profiles. Active, then saved, then the strongest. */
static GPtrArray *
wifi_networks (NMClient *client, NMDevice *device)
{
  NMAccessPoint *active_ap = nm_device_wifi_get_active_access_point (NM_DEVICE_WIFI (device));
  const GPtrArray *aps = nm_device_wifi_get_access_points (NM_DEVICE_WIFI (device));
  const GPtrArray *connections = nm_client_get_connections (client);
  GPtrArray *networks = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_wifi_network_free);

  for (guint i = 0; aps != NULL && i < aps->len; i++)
    {
      NMAccessPoint *ap = g_ptr_array_index (aps, i);
      char *ssid = ssid_text (ap);
      gboolean secure, enterprise;
      CcWifiNetwork *network = NULL;
      int strength;

      if (ssid[0] == '\0')
        {
          g_free (ssid);
          continue;
        }
      ap_security (ap, &secure, &enterprise);
      for (guint j = 0; j < networks->len && network == NULL; j++)
        {
          CcWifiNetwork *other = g_ptr_array_index (networks, j);

          if (other->secure == secure && strcmp (other->ssid, ssid) == 0)
            network = other;
        }
      if (network == NULL)
        {
          network = cc_wifi_network_new ();
          g_free (network->ssid);
          network->ssid = g_strdup (ssid);
          network->secure = secure;
          network->enterprise = enterprise;
          g_ptr_array_add (networks, network);
        }
      if (ap == active_ap)
        network->active = TRUE;
      strength = nm_access_point_get_strength (ap);
      if (network->best_ap == NULL || ap == active_ap || (strength > network->strength && !network->active))
        {
          g_set_object (&network->best_ap, G_OBJECT (ap));
          network->strength = strength;
        }
      for (guint j = 0; connections != NULL && j < connections->len; j++)
        {
          NMConnection *connection = g_ptr_array_index (connections, j);

          if (!g_ptr_array_find (network->connections, connection, NULL)
              && nm_access_point_connection_valid (ap, connection))
            g_ptr_array_add (network->connections, g_object_ref (connection));
        }
      g_free (ssid);
    }
  for (guint i = 0; i < networks->len; i++)
    {
      CcWifiNetwork *network = g_ptr_array_index (networks, i);

      network->saved = network->connections->len > 0;
    }
  /* Stable, as Python's sort. */
  g_ptr_array_sort (networks, compare_networks);
  return networks;
}

static void
refresh (CcNetworkBackend *self)
{
  NMClient *client = self->client;
  CcNetworkState *state = cc_network_state_new ();
  GPtrArray *devices;
  NMActiveConnection *primary;
  NMDevice *wifi;

  if (client == NULL || !nm_client_get_nm_running (client))
    {
      unwatch_devices (self);
      set_state (self, state);
      g_signal_emit (self, network_signals[SIGNAL_CHANGED], 0);
      return;
    }
  devices = managed_devices (client);
  watch_devices (self, devices);
  primary = nm_client_get_primary_connection (client);
  if (primary != NULL && nm_active_connection_get_state (primary) == NM_ACTIVE_CONNECTION_STATE_ACTIVATED)
    {
      const char *kind = nm_active_connection_get_connection_type (primary);
      const GPtrArray *primary_devices = nm_active_connection_get_devices (primary);

      g_free (state->primary_type);
      state->primary_type = g_strdup (g_strcmp0 (kind, NM_SETTING_WIRED_SETTING_NAME) == 0      ? "ethernet"
                                      : g_strcmp0 (kind, NM_SETTING_WIRELESS_SETTING_NAME) == 0 ? "wifi"
                                      : kind != NULL                                            ? kind
                                                                                                : "");
      if (primary_devices != NULL && primary_devices->len > 0)
        {
          const char *iface = nm_device_get_iface (g_ptr_array_index (primary_devices, 0));

          g_free (state->primary_iface);
          state->primary_iface = g_strdup (iface != NULL ? iface : "");
        }
    }
  wifi = first_wifi (devices);
  state->available = TRUE;
  state->connectivity = nm_client_get_connectivity (client);
  for (guint i = 0; i < devices->len; i++)
    if (NM_IS_DEVICE_ETHERNET (g_ptr_array_index (devices, i)))
      g_ptr_array_add (state->wired, wired_device (g_ptr_array_index (devices, i)));
  state->wifi_available = wifi != NULL;
  state->wifi_hardware_enabled = nm_client_wireless_hardware_get_enabled (client);
  state->wifi_enabled = nm_client_wireless_get_enabled (client);
  /* Scanning is ours: it lasts from the request until CC_NETWORK_SCAN_SECONDS after NetworkManager took it. */
  state->wifi_scanning = self->state->wifi_scanning;
  if (wifi != NULL)
    {
      g_ptr_array_unref (state->wifi_networks);
      state->wifi_networks = wifi_networks (client, wifi);
    }
  tell_new_networks (self, devices);
  g_ptr_array_unref (devices);
  set_state (self, state);
  g_signal_emit (self, network_signals[SIGNAL_CHANGED], 0);
}

static void
on_client (GObject *source, GAsyncResult *result, gpointer data)
{
  static const char *const client_signals[] = {
    "notify::state", "notify::connectivity", "notify::wireless-enabled", "notify::wireless-hardware-enabled",
    "notify::primary-connection", "device-added", "device-removed", "active-connection-added",
    "active-connection-removed", "connection-added", "connection-removed", "notify::nm-running",
  };
  GError *error = NULL;
  NMClient *client = nm_client_new_finish (result, &error);
  CcNetworkBackend *self = cc_weak_take (data);

  if (client == NULL)
    {
      /* As in the Python: no client, no state, nothing to tell. */
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_info ("NetworkManager: %s", error->message);
      g_error_free (error);
      g_clear_object (&self);
      return;
    }
  if (self == NULL)
    {
      g_object_unref (client);
      return;
    }
  self->client = client;
  g_signal_connect (client, "connection-added", G_CALLBACK (on_connection_added), self);
  for (guint i = 0; i < G_N_ELEMENTS (client_signals); i++)
    g_signal_connect (client, client_signals[i], G_CALLBACK (on_change), self);
  refresh (self);
  g_object_unref (self);
}

static void
cc_network_backend_dispose (GObject *object)
{
  CcNetworkBackend *self = CC_NETWORK_BACKEND (object);

  g_cancellable_cancel (self->cancellable);
  g_clear_object (&self->cancellable);
  if (self->watched != NULL)
    unwatch_devices (self);
  if (self->client != NULL)
    g_signal_handlers_disconnect_by_data (self->client, self);
  g_clear_object (&self->client);
  if (self->change_id != 0)
    g_source_remove (self->change_id);
  self->change_id = 0;
  if (self->scan_id != 0)
    g_source_remove (self->scan_id);
  self->scan_id = 0;
  G_OBJECT_CLASS (cc_network_backend_parent_class)->dispose (object);
}

static void
cc_network_backend_finalize (GObject *object)
{
  CcNetworkBackend *self = CC_NETWORK_BACKEND (object);

  g_ptr_array_unref (self->watched);
  g_hash_table_unref (self->new_networks);
  cc_network_state_free (self->state);
  G_OBJECT_CLASS (cc_network_backend_parent_class)->finalize (object);
}

static void
cc_network_backend_class_init (CcNetworkBackendClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_network_backend_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_network_backend_finalize;
  network_signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL,
                                                  NULL, NULL, G_TYPE_NONE, 0);
}

static void
cc_network_backend_init (CcNetworkBackend *self)
{
  self->state = cc_network_state_new ();
  self->watched = g_ptr_array_new_with_free_func (g_object_unref);
  self->new_networks = g_hash_table_new_full (g_str_hash, g_str_equal, g_free, NULL);
  self->cancellable = g_cancellable_new ();
  /* Never nm_client_new: it waits for NetworkManager's answers in the panel's main loop. */
  nm_client_new_async (self->cancellable, on_client, cc_weak_new (self));
}

CcNetworkBackend *
cc_network_backend_new (void)
{
  return g_object_new (CC_TYPE_NETWORK_BACKEND, NULL);
}

const CcNetworkState *
cc_network_backend_state (CcNetworkBackend *self)
{
  return self->state;
}

/* ---- network actions ---- */

gboolean
cc_network_backend_set_wifi_enabled (CcNetworkBackend *self, gboolean enabled)
{
  /* Also FALSE while NetworkManager is not running (the Python sent the write anyway, to fail there). */
  if (self->client == NULL || !self->state->available || !self->state->wifi_hardware_enabled)
    return FALSE;
  /* The WirelessEnabled property, written without waiting: the state follows from NetworkManager's change. */
  nm_client_dbus_set_property (self->client, NM_DBUS_PATH, NM_DBUS_INTERFACE, "WirelessEnabled",
                               g_variant_new_boolean (enabled), -1, NULL, NULL, NULL);
  return TRUE;
}

static NMDevice *
wifi_device (CcNetworkBackend *self)
{
  GPtrArray *devices;
  NMDevice *device;

  if (self->client == NULL)
    return NULL;
  devices = managed_devices (self->client);
  device = first_wifi (devices);
  g_ptr_array_unref (devices);
  return device;
}

static gboolean
scan_over (gpointer user_data)
{
  CcNetworkBackend *self = user_data;

  self->scan_id = 0;
  self->state->wifi_scanning = FALSE;
  refresh (self);
  return G_SOURCE_REMOVE;
}

static void
on_scan (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;
  CcNetworkBackend *self;

  /* A refused scan (NetworkManager scanned a moment ago) changes nothing here. */
  nm_device_wifi_request_scan_finish (NM_DEVICE_WIFI (source), result, &error);
  g_clear_error (&error);
  self = cc_weak_take (data);
  if (self == NULL)
    return;
  if (self->scan_id == 0 && !g_cancellable_is_cancelled (self->cancellable))
    self->scan_id = g_timeout_add_seconds (CC_NETWORK_SCAN_SECONDS, scan_over, self);
  g_object_unref (self);
}

gboolean
cc_network_backend_request_scan (CcNetworkBackend *self)
{
  NMDevice *device = wifi_device (self);

  if (device == NULL || !self->state->wifi_enabled)
    return FALSE;
  self->state->wifi_scanning = TRUE;
  g_signal_emit (self, network_signals[SIGNAL_CHANGED], 0);
  nm_device_wifi_request_scan_async (NM_DEVICE_WIFI (device), self->cancellable, on_scan, cc_weak_new (self));
  return TRUE;
}

/* The end of a join or a leave: whatever NetworkManager said, the state is read again. */
static void
activation_done (gpointer data, GError *error)
{
  CcNetworkBackend *self = cc_weak_take (data);

  if (error != NULL)
    {
      if (!g_error_matches (error, G_IO_ERROR, G_IO_ERROR_CANCELLED))
        g_info ("NetworkManager: %s", error->message);
      g_error_free (error);
    }
  if (self != NULL && !g_cancellable_is_cancelled (self->cancellable))
    refresh (self);
  g_clear_object (&self);
}

static void
on_deactivated (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;

  nm_client_deactivate_connection_finish (NM_CLIENT (source), result, &error);
  activation_done (data, error);
}

static void
on_activated (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;
  NMActiveConnection *active = nm_client_activate_connection_finish (NM_CLIENT (source), result, &error);

  g_clear_object (&active);
  activation_done (data, error);
}

static void
on_added (GObject *source, GAsyncResult *result, gpointer data)
{
  GError *error = NULL;
  NMActiveConnection *active = nm_client_add_and_activate_connection_finish (NM_CLIENT (source), result, &error);

  g_clear_object (&active);
  activation_done (data, error);
}

gboolean
cc_network_backend_activate_wifi (CcNetworkBackend *self, const CcWifiNetwork *network)
{
  NMDevice *device = wifi_device (self);
  const char *ap_path;

  if (device == NULL || network->best_ap == NULL)
    return FALSE;
  if (network->active)
    {
      NMActiveConnection *active = nm_device_get_active_connection (device);

      if (active == NULL)
        return FALSE;
      nm_client_deactivate_connection_async (self->client, active, self->cancellable, on_deactivated,
                                             cc_weak_new (self));
      return TRUE;
    }
  ap_path = nm_object_get_path (NM_OBJECT (network->best_ap));
  if (network->connections->len > 0)
    nm_client_activate_connection_async (self->client, g_ptr_array_index (network->connections, 0), device, ap_path,
                                         self->cancellable, on_activated, cc_weak_new (self));
  else
    nm_client_add_and_activate_connection_async (self->client, NULL, device, ap_path, self->cancellable, on_added,
                                                 cc_weak_new (self));
  return TRUE;
}

/* ---- VPN ---- */

struct _CcVpnBackend
{
  GObject parent;
  gboolean available;
  gboolean loaded;
  char *error;
  GPtrArray *profiles;
  gboolean busy;
  gboolean active_ok; /* the first read of a refresh: the active profiles */
  char *active_out;
  guint retry_id;
};

G_DEFINE_FINAL_TYPE (CcVpnBackend, cc_vpn_backend, G_TYPE_OBJECT)

static guint vpn_signals[N_SIGNALS];

/* The Python's `nmcli -t --escape yes -f UUID,NAME,TYPE connection show`, word for word. */
#define NMCLI_SHOW "nmcli", "-t", "--escape", "yes", "-f", "UUID,NAME,TYPE", "connection", "show"

static void
set_error (CcVpnBackend *self, const char *error)
{
  g_free (self->error);
  self->error = g_strdup (error);
}

static void
got_saved (gboolean succeeded, const char *out, const char *err, gpointer data)
{
  CcVpnBackend *self = cc_weak_take (data);

  if (self == NULL)
    return;
  self->busy = FALSE;
  self->loaded = TRUE;
  self->available = self->active_ok && succeeded;
  set_error (self, self->available ? "" : _("Could not read the VPN status"));
  g_ptr_array_unref (self->profiles);
  self->profiles = self->available ? cc_parse_vpn_profiles (out, self->active_out)
                                   : g_ptr_array_new_with_free_func ((GDestroyNotify) cc_vpn_profile_free);
  g_clear_pointer (&self->active_out, g_free);
  g_signal_emit (self, vpn_signals[SIGNAL_CHANGED], 0);
  g_object_unref (self);
}

static void
got_active (gboolean succeeded, const char *out, const char *err, gpointer data)
{
  static const char *const argv[] = { NMCLI_SHOW, NULL };
  CcVpnBackend *self = cc_weak_take (data);

  if (self == NULL)
    return;
  self->active_ok = succeeded;
  g_free (self->active_out);
  self->active_out = g_strdup (out);
  cc_run_async (argv, got_saved, cc_weak_new (self));
  g_object_unref (self);
}

void
cc_vpn_backend_refresh (CcVpnBackend *self)
{
  static const char *const argv[] = { NMCLI_SHOW, "--active", NULL };

  if (self->busy)
    return;
  self->busy = TRUE;
  cc_run_async (argv, got_active, cc_weak_new (self));
}

static gboolean
retry_now (gpointer user_data)
{
  CcVpnBackend *self = user_data;

  self->retry_id = 0;
  cc_vpn_backend_refresh (self);
  return G_SOURCE_REMOVE;
}

static void
on_set_active (gboolean succeeded, const char *out, const char *err, gpointer data)
{
  CcVpnBackend *self = cc_weak_take (data);
  char *message;

  if (self == NULL)
    return;
  message = g_strstrip (g_strdup (err));
  set_error (self, succeeded ? "" : message[0] != '\0' ? message : _("Could not change the VPN connection"));
  g_free (message);
  /* NetworkManager may take a moment to show the new state: read now and once more a second later. */
  if (self->retry_id == 0)
    self->retry_id = g_timeout_add_seconds (1, retry_now, self);
  cc_vpn_backend_refresh (self);
  g_object_unref (self);
}

void
cc_vpn_backend_set_active (CcVpnBackend *self, const CcVpnProfile *profile, gboolean active)
{
  const char *argv[] = { "nmcli", "connection", active ? "up" : "down", "uuid", profile->uuid, NULL };

  cc_run_async (argv, on_set_active, cc_weak_new (self));
}

static void
cc_vpn_backend_dispose (GObject *object)
{
  CcVpnBackend *self = CC_VPN_BACKEND (object);

  if (self->retry_id != 0)
    g_source_remove (self->retry_id);
  self->retry_id = 0;
  G_OBJECT_CLASS (cc_vpn_backend_parent_class)->dispose (object);
}

static void
cc_vpn_backend_finalize (GObject *object)
{
  CcVpnBackend *self = CC_VPN_BACKEND (object);

  g_free (self->error);
  g_free (self->active_out);
  g_ptr_array_unref (self->profiles);
  G_OBJECT_CLASS (cc_vpn_backend_parent_class)->finalize (object);
}

static void
cc_vpn_backend_class_init (CcVpnBackendClass *klass)
{
  G_OBJECT_CLASS (klass)->dispose = cc_vpn_backend_dispose;
  G_OBJECT_CLASS (klass)->finalize = cc_vpn_backend_finalize;
  vpn_signals[SIGNAL_CHANGED] = g_signal_new ("changed", G_TYPE_FROM_CLASS (klass), G_SIGNAL_RUN_FIRST, 0, NULL, NULL,
                                              NULL, G_TYPE_NONE, 0);
}

static void
cc_vpn_backend_init (CcVpnBackend *self)
{
  self->available = TRUE;
  self->error = g_strdup ("");
  self->profiles = g_ptr_array_new_with_free_func ((GDestroyNotify) cc_vpn_profile_free);
}

CcVpnBackend *
cc_vpn_backend_new (void)
{
  return g_object_new (CC_TYPE_VPN_BACKEND, NULL);
}

GPtrArray *
cc_vpn_backend_profiles (CcVpnBackend *self)
{
  return self->profiles;
}

gboolean
cc_vpn_backend_loaded (CcVpnBackend *self)
{
  return self->loaded;
}

gboolean
cc_vpn_backend_available (CcVpnBackend *self)
{
  return self->available;
}

const char *
cc_vpn_backend_error (CcVpnBackend *self)
{
  return self->error;
}
