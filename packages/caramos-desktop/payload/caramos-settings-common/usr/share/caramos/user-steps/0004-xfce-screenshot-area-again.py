# migration: none
"""Super+Shift+S comes back to an account on Xfce that lost it.

The first form of step 0003 took the old command away and put none in its place. Such an account has the line below in its
log. One that has no command there without this line has lost nothing: the person took it away.
"""

from caramos_user_steps.stamp import LOG_NAME, read_regular, state_folder

CHANNEL = "xfce4-keyboard-shortcuts"
SHORTCUT = "/commands/custom/<Shift><Super>s"
LOST = f"follow: reset xfconf {CHANNEL} {SHORTCUT}".encode()
# Xfce writes it beside its copy of the shortcuts. Without a copy it makes a whole one at this login, and would not when
# this one shortcut were there already.
COPIED = "/commands/custom/override"


def run(session):
    if session.xfconf_read(CHANNEL, SHORTCUT) is not None or session.xfconf_read(CHANNEL, COPIED) is None:
        return
    try:
        lost = LOST in read_regular(state_folder(session.home, session.environ) / LOG_NAME, 16 * 1024 * 1024, follow=False)
    except OSError:
        return
    if lost:
        session.xfconf_write(CHANNEL, SHORTCUT, "string", "caramos-screenshot-area")
        session.log("Super+Shift+S works again")
