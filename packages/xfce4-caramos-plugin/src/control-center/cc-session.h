/*
 * CaramOS Control Center for the Xfce panel: suspend, restart, shut down, log out, switch user.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * With Xfce's session tools. What the computer can do comes from logind (answered through the main loop). Restart,
 * shut down and log out end the session, so the popup asks once more before running them.
 */

#ifndef CC_SESSION_H
#define CC_SESSION_H

#include <gio/gio.h>

typedef struct
{
  gboolean available; /* xfce4-session-logout is installed */
  gboolean can_suspend;
  gboolean can_hibernate;
  gboolean can_restart;
  gboolean can_shutdown;
  gboolean can_logout;
  gboolean can_switch_user;
} CcSessionState;

typedef void (*CcSessionStateCallback) (const CcSessionState *state, gpointer user_data);

/* Reads what logind allows and calls CALLBACK from the main loop (never before this function returns). When logind
 * does not answer, the answers not read keep their defaults (suspend and hibernate no, the rest yes). CALLBACK is not
 * called when CANCELLABLE (may be NULL) is cancelled first. */
void cc_session_read_state_async (GCancellable *cancellable, CcSessionStateCallback callback, gpointer user_data);

/* Runs ACTION: "suspend", "hibernate", "restart", "shutdown", "logout" or "switchUser". FALSE when it is none of
 * them or the program could not be started. */
gboolean cc_session_run (const char *action);

/* TRUE for the actions that end the session: the popup asks before it runs them. */
gboolean cc_session_needs_confirm (const char *action);

#endif
