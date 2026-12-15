/*
 * CaramOS Control Center for the Xfce panel: the card popup.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Port of popupbase.py: a card that opens above the panel's right island, as the Cinnamon applets' menus do. The
 * Control Center's popup and the clock's calendar are built on it.
 */

#ifndef CC_POPUPBASE_H
#define CC_POPUPBASE_H

#include <gtk/gtk.h>

G_BEGIN_DECLS

#define CC_TYPE_CARD_POPUP (cc_card_popup_get_type ())
G_DECLARE_DERIVABLE_TYPE (CcCardPopup, cc_card_popup, CC, CARD_POPUP, GtkWindow)

#define CC_POPUP_EDGE 4 /* the right island also stops 4 px before the screen edge */
#define CC_POPUP_GAP 0  /* as on Cinnamon, the card sits on the panel: the island's own margin is the gap */

struct _CcCardPopupClass
{
  GtkWindowClass parent_class;

  /* The card's left edge on the screen, for a card WIDTH pixels wide on the monitor area AREA. The default puts its
   * right edge EDGE px from the area's. */
  int (*left) (CcCardPopup *popup, const GdkRectangle *area, int width);
};

CcCardPopup *cc_card_popup_new (const char *title);

/* The vertical box that fills the window, with the CSS class caramos-cc-card; the caller packs its content. */
GtkWidget *cc_card_popup_card (CcCardPopup *popup);

/* ANCHOR is the panel button's rectangle on the screen (its top is where the card's bottom goes); NULL puts the card
 * above the bottom of the primary monitor. TIME is the event time (unused: GDK grabs with the current time). */
void cc_card_popup_toggle (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time);
void cc_card_popup_show (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time);
void cc_card_popup_hide (CcCardPopup *popup);

int cc_card_popup_left (CcCardPopup *popup, const GdkRectangle *area, int width);

/* Marks the dark look on this window only (the CSS has `.dark .caramos-cc-...` rules); never on the screen. */
void cc_card_popup_set_dark (CcCardPopup *popup, gboolean dark);

G_END_DECLS

#endif
