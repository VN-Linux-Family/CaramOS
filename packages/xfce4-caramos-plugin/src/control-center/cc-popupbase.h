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

  /* The card's left edge on the screen, for a card WIDTH pixels wide on the monitor AREA (its geometry, as the Python
   * code takes it). The default puts its right edge EDGE px from the area's. */
  int (*left) (CcCardPopup *popup, const GdkRectangle *area, int width);

  /* What cc_card_popup_show, cc_card_popup_hide and a key press do, so that the Control Center's popup and the
   * calendar can do more, as popup.py and calendar_popup.py override show_popup, hide_popup and _on_key. An override
   * chains up to the parent class. The default show keeps ANCHOR, shows the window and places it; the default hide
   * lets go of the pointer and keyboard and hides it; the default key handler closes on Escape and runs the sound
   * keys' command. */
  void (*show_popup) (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time);
  void (*hide_popup) (CcCardPopup *popup);
  gboolean (*key_press) (CcCardPopup *popup, GdkEventKey *event);
};

CcCardPopup *cc_card_popup_new (const char *title);

/* The vertical box that fills the window, with the CSS class caramos-cc-card; the caller packs its content. */
GtkWidget *cc_card_popup_card (CcCardPopup *popup);

/* ANCHOR is the panel button's rectangle on the screen (its top is where the card's bottom goes; for a button in the
 * top half of the screen, its bottom is where the card's top goes); NULL puts the card above the bottom of the primary
 * monitor. TIME is the event time (unused: GDK grabs with the current time). */
void cc_card_popup_toggle (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time);
void cc_card_popup_show (CcCardPopup *popup, const GdkRectangle *anchor, guint32 time);
void cc_card_popup_hide (CcCardPopup *popup);

int cc_card_popup_left (CcCardPopup *popup, const GdkRectangle *area, int width);
/* The card's top on the monitor AREA for a card HEIGHT high: above its anchor, or under it at the top of the screen.
 * A card higher than the room above its anchor keeps its top on the screen and goes over the panel; with an opened part
 * (cc_card_popup_set_part) its top stays where it was without the part, as far as the part fits on the screen. */
int cc_card_popup_top (CcCardPopup *popup, const GdkRectangle *area, int height);

/* The part of a card that opens (cc-popup.c's inline card): while it is in the card it stays on the screen, also when the
 * card is higher than that. */
void cc_card_popup_set_part (CcCardPopup *popup, GtkWidget *part);

/* How high the card may be to stand between its anchor's panel and the screen's other edge. */
int cc_card_popup_room (CcCardPopup *popup);

/* The card's distance from the screen's edge (EDGE) and from the panel (GAP): CC_POPUP_EDGE and CC_POPUP_GAP until
 * set (a look's quick settings leave 8 and 8). An open card moves at once. */
void cc_card_popup_set_margins (CcCardPopup *popup, int edge, int gap);
int cc_card_popup_edge (CcCardPopup *popup);

/* The anchor the popup was last shown at; FALSE (RECT untouched) when it was shown without one. */
gboolean cc_card_popup_get_anchor (CcCardPopup *popup, GdkRectangle *rect);

/* Moves the card to its anchor again (after its content changed size while open). */
void cc_card_popup_place (CcCardPopup *popup);

/* TRUE by default: the shown card takes the pointer and keyboard, and a click outside or Esc closes it. FALSE for a
 * card that only shows something (the notification summary, cc-indicator.h): the rest of the screen keeps working. */
void cc_card_popup_set_grabs (CcCardPopup *popup, gboolean grabs);

/* The window has the class caramos-cc-solid while the screen has no compositor (and follows "composited-changed").
 * Marks the dark look on this window only (the CSS has `.dark .caramos-cc-...` rules); never on the screen. */
void cc_card_popup_set_dark (CcCardPopup *popup, gboolean dark);

G_END_DECLS

#endif
