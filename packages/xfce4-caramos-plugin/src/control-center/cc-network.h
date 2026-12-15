/*
 * CaramOS Control Center for the Xfce panel: wired network, Wi-Fi and VPN.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * NetworkManager through libnm, as the Cinnamon applet does. A protected Wi-Fi network that was never used is joined
 * directly, and NetworkManager asks for its password through nm-applet's dialog (nm-applet keeps running on CaramOS
 * Xfce for exactly this; only its tray icon is hidden). The VPN profiles are read and switched with nmcli, as the
 * Python Control Center did. Each object emits "changed" when its state changes (NetworkManager's changes are gathered
 * for CC_NETWORK_CHANGE_DELAY_MS).
 */

#ifndef CC_NETWORK_H
#define CC_NETWORK_H

#include <glib-object.h>

#include "cc-text.h"

#define CC_NETWORK_CHANGE_DELAY_MS 150
#define CC_NETWORK_SCAN_SECONDS 4 /* the scanning look stays this long after NetworkManager took the request */

#define CC_TYPE_NETWORK_BACKEND (cc_network_backend_get_type ())
G_DECLARE_FINAL_TYPE (CcNetworkBackend, cc_network_backend, CC, NETWORK_BACKEND, GObject)

CcNetworkBackend *cc_network_backend_new (void);

/* Owned by the object; valid until the next "changed". */
const CcNetworkState *cc_network_backend_state (CcNetworkBackend *self);

/* Turns Wi-Fi on or off; FALSE when NetworkManager is not there or the radio is off by its switch. */
gboolean cc_network_backend_set_wifi_enabled (CcNetworkBackend *self, gboolean enabled);

/* Asks the Wi-Fi device to look for networks; FALSE when there is none or Wi-Fi is off. */
gboolean cc_network_backend_request_scan (CcNetworkBackend *self);

/* Joins NETWORK (with its saved profile first, else with a new one whose password NetworkManager asks for), or leaves
 * it when it is the active one. FALSE when nothing was started. */
gboolean cc_network_backend_activate_wifi (CcNetworkBackend *self, const CcWifiNetwork *network);

#define CC_TYPE_VPN_BACKEND (cc_vpn_backend_get_type ())
G_DECLARE_FINAL_TYPE (CcVpnBackend, cc_vpn_backend, CC, VPN_BACKEND, GObject)

CcVpnBackend *cc_vpn_backend_new (void);

/* Reads the profiles with nmcli ("changed" follows); nothing while a read runs. */
void cc_vpn_backend_refresh (CcVpnBackend *self);

/* The VPN and WireGuard profiles (CcVpnProfile), owned by the object; valid until the next "changed". */
GPtrArray *cc_vpn_backend_profiles (CcVpnBackend *self);

/* FALSE before the first read ended. */
gboolean cc_vpn_backend_loaded (CcVpnBackend *self);

/* FALSE when the last read failed. */
gboolean cc_vpn_backend_available (CcVpnBackend *self);

/* What went wrong last (translated), "" when nothing did. */
const char *cc_vpn_backend_error (CcVpnBackend *self);

/* Connects or disconnects PROFILE, then reads the profiles again. */
void cc_vpn_backend_set_active (CcVpnBackend *self, const CcVpnProfile *profile, gboolean active);

#endif
