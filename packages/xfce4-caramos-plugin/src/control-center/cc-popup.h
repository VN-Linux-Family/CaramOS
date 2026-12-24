/*
 * CaramOS Control Center for the Xfce panel: the Control Center's popup.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of popup.py, section by section and widget for widget (style.css targets the tree and its classes): the
 * layout and behaviour of the Cinnamon applet's menu. A header with the battery, screenshot, settings, lock and the
 * power menu; USB drives; sliders for the volume, the microphone, the laptop's and the monitors' brightness; tiles two
 * per row; and the inline card each tile's arrow opens under its row.
 */

#ifndef CC_POPUP_H
#define CC_POPUP_H

#include "cc-backends.h"
#include "cc-popupbase.h"

G_BEGIN_DECLS

#define CC_POPUP_CARD_WIDTH 362 /* the Cinnamon applet's card, border included */
#define CC_POPUP_TAHOE_WIDTH 400 /* "Kính kiểu macOS": its 384 px column and 8 px either side (tahoe.css) */
#define CC_POPUP_WIFI_LIST_LIMIT 7
#define CC_POPUP_VPN_LIST_LIMIT 7

#define CC_TYPE_POPUP (cc_popup_get_type ())
G_DECLARE_FINAL_TYPE (CcPopup, cc_popup, CC, POPUP, CcCardPopup)

/* BACKENDS must outlive the popup: destroy the popup first (see cc-backends.h). */
CcPopup *cc_popup_new (CcBackends *backends);

/* The kind of the inline card open now ("" when none): "output", "wifi", "power"... For tests. */
const char *cc_popup_inline_kind (CcPopup *popup);

/* The tiles' ids (cc-tiles), in their fixed order: wired, wifi, vpn, bluetooth, dark, night-light, power-mode, accent,
 * dnd, taskbar. NULL-terminated. */
extern const char *const CC_POPUP_TILE_IDS[];

/* The xfconf property of cc-tiles under the plugin's property base: a string array of tile ids. */
#define CC_POPUP_TILES "tiles"

/* Shows only the tiles of IDS (unknown ids left out), in the fixed order, two to a row with no gap; NULL shows them
 * all, as before cc-tiles; an empty list hides the tiles, not the sliders. */
void cc_popup_set_tiles (CcPopup *popup, const char *const *ids);

/* Follows PROPERTY_BASE/tiles of xfce4-panel's channel (a string array; a single string counts as a list of one; missing
 * or of another type: every tile). Once only; nothing happens without xfconfd. */
void cc_popup_follow_settings (CcPopup *popup, const char *property_base);

/* The tile of ID (CC_POPUP_TILE_IDS), NULL for another id. For tests. */
GtkWidget *cc_popup_tile (CcPopup *popup, const char *id);

G_END_DECLS

#endif
