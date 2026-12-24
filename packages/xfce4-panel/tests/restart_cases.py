#!/usr/bin/python3
"""Is there a taskbar after `xfce4-panel --restart`? Runs in the container of `make test`.

The old panel starts the new one and then ends. The new one ends too when the name org.xfce.Panel still belongs to
the old one, and nobody has a taskbar then until the next login. How long the old process takes to end is chance, a few
milliseconds: about one restart in twenty went wrong on a real desktop. Here strace holds the old process for two
seconds as it ends, so the fault comes every time. Then a row of restarts as people have them.

    restart_cases.py     exit 0: a panel after every restart
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tray_cases import Session, wait
from Xlib import display

HELD = ["strace", "-o", os.devnull, "-e", "trace=exit_group", "-e", "inject=exit_group:delay_enter=2000000"]
ROW = 20


def owner(session):
    """The process id of the panel that has the name on the session bus, or None."""

    asked = subprocess.run(["dbus-send", "--session", "--print-reply=literal", "--dest=org.freedesktop.DBus", "/",
                            "org.freedesktop.DBus.GetConnectionUnixProcessID", "string:org.xfce.Panel"],
                           env=session.env, capture_output=True, text=True)
    return int(asked.stdout.split()[-1]) if asked.returncode == 0 else None


def restart(session):
    """Restart the panel as Control Center does. True: a new one is there once the old one has gone."""

    old = owner(session)
    subprocess.run(["xfce4-panel", "--restart"], env=session.env, check=True, stdout=session.log, stderr=session.log)
    wait("the old panel to end", lambda: not Path(f"/proc/{old}").exists() or
         Path(f"/proc/{old}/stat").read_text().rpartition(")")[2].split()[0] == "Z")
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if owner(session) not in (None, old):
            return True
        time.sleep(0.1)
    return False


def main():
    with tempfile.TemporaryDirectory(prefix="restart-") as folder:
        session = Session(40, {}, Path(folder))
        try:
            session.start("Xvfb", ":40", "-screen", "0", "1000x700x24", "-nolisten", "tcp", stderr=subprocess.DEVNULL)
            wait("the X server", lambda: display.Display(":40"))
            bus = session.start("dbus-daemon", "--session", "--nofork", "--print-address", stdout=subprocess.PIPE)
            session.env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
            session.start("xfwm4", "--compositor=off")
            session.start(*HELD, "xfce4-panel")
            wait("the first panel", lambda: owner(session))
            if not restart(session):
                print("FAIL no panel after a restart, when the old one takes two seconds to end")
                return 1
            print("ok   a panel after a restart, when the old one takes two seconds to end")
            for number in range(1, ROW + 1):
                time.sleep(0.5)
                if not restart(session):
                    print(f"FAIL no panel after restart {number} of {ROW}")
                    return 1
            print(f"ok   a panel after each of {ROW} restarts")
            return 0
        except AssertionError as error:
            session.log.seek(0)
            print(f"FAIL {error}\n{session.log.read()}")
            return 1
        finally:
            subprocess.run(["pkill", "-x", "xfce4-panel"])
            session.stop()


if __name__ == "__main__":
    sys.exit(main())
