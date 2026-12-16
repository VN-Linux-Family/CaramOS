#!/usr/bin/env python3
"""A stand-in for CaramOS Looks' engine.py in the Control Center's tests: `variant dark|light` writes the variant into
the active.json next to $CARAMOS_TEST_LOOK_RECORD and the arguments into that file."""

import json
import os
import sys

record = os.environ["CARAMOS_TEST_LOOK_RECORD"]
with open(record, "w", encoding="utf-8") as out:
    out.write(" ".join(sys.argv[1:]))
active = os.path.join(os.path.dirname(record), "active.json")
with open(active, encoding="utf-8") as stream:
    look = json.load(stream)
look["variant"] = sys.argv[2]
with open(active + ".new", "w", encoding="utf-8") as stream:
    json.dump(look, stream)
os.replace(active + ".new", active)
