# migration: none
"""Super+Shift+S of an account on Xfce runs caramos-screenshot-area, which also finds the Flameshot from Flathub.

Xfce copies the shortcuts into each account at its first login and runs only this copy, so a new default alone reaches
new accounts only, and the copy needs the new command. A command that the person set stays. On Cinnamon the shortcut is a default of the system's dconf database.
"""

CHANNEL = "xfce4-keyboard-shortcuts"
SHORTCUT = "/commands/custom/<Shift><Super>s"


def run(session):
    session.follow_xfconf(CHANNEL, SHORTCUT, to=("string", "caramos-screenshot-area"), look=False)
