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
#define CC_POPUP_WIFI_LIST_LIMIT 7
#define CC_POPUP_VPN_LIST_LIMIT 7

#define CC_TYPE_POPUP (cc_popup_get_type ())
G_DECLARE_FINAL_TYPE (CcPopup, cc_popup, CC, POPUP, CcCardPopup)

/* BACKENDS must outlive the popup: destroy the popup first (see cc-backends.h). */
CcPopup *cc_popup_new (CcBackends *backends);

/* The kind of the inline card open now ("" when none): "output", "wifi", "power"... For tests. */
const char *cc_popup_inline_kind (CcPopup *popup);

G_END_DECLS

#endif
