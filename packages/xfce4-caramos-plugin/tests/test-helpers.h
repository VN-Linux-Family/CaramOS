/*
 * CaramOS Control Center for the Xfce panel: helpers shared by the unit tests.
 *
 * Copyright (C) 2026 Vietnam Linux Family <developer@vietnamlinuxfamily.net>
 *
 * This program is free software; you can redistribute it and/or modify it under the terms of the GNU General
 * Public License as published by the Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 */

#ifndef TEST_HELPERS_H
#define TEST_HELPERS_H

#include <json-glib/json-glib.h>

#ifndef FIXTURES_DIR
#error "the tests Makefile passes -DFIXTURES_DIR"
#endif

/* The parser of the fixture file NAME (in tests/fixtures); the test fails when it cannot be read. */
static inline JsonParser *
load_json (const char *name)
{
  char *path = g_build_filename (FIXTURES_DIR, name, NULL);
  GError *error = NULL;
  JsonParser *parser = json_parser_new ();

  if (!json_parser_load_from_file (parser, path, &error))
    g_error ("%s: %s", path, error->message);
  g_free (path);
  return parser;
}

#define ROOT(parser) json_node_get_object (json_parser_get_root (parser))

#endif
