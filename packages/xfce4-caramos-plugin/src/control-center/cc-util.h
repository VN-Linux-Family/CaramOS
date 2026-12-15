/*
 * CaramOS Control Center for the Xfce panel: small helpers.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * Starting programs and notifications without blocking the panel's main loop.
 */

#ifndef CC_UTIL_H
#define CC_UTIL_H

#include <glib.h>

/* TRUE when NAME is a program on PATH, or an executable file when NAME starts with a slash. */
gboolean cc_command_exists (const char *name);

/* The first line of TEXT that is not blank, trimmed; "" when there is none. Free with g_free. */
char *cc_first_line (const char *text);

/* Starts a program and forgets it (its own session, so closing the popup or the panel does not stop it). It does not
 * wait; FALSE only when it could not be started. ARGV is NULL-terminated and searched on PATH. */
gboolean cc_spawn (const char *const *argv);

/* Tests replace the real spawn with HOOK, which gets the same ARGV and whose answer cc_spawn returns; NULL puts the
 * real one back. */
void cc_spawn_set_hook (gboolean (*hook) (const char *const *argv));

/* Runs a command (with no standard input) and calls CALLBACK in the main loop when it ends, also when it could not be
 * started (then SUCCEEDED is FALSE and ERR says why): never before this function returns. OUT and ERR are its output
 * (never NULL). */
typedef void (*CcRunCallback) (gboolean succeeded, const char *out, const char *err, gpointer user_data);
void cc_run_async (const char *const *argv, CcRunCallback callback, gpointer user_data);

/* A desktop notification (org.freedesktop.Notifications), sent without waiting for an answer. */
void cc_notify (const char *app_name, const char *summary, const char *body, const char *icon, gboolean transient);

#endif
