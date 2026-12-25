#!/bin/sh
# Sáng hay tối: "Tự động" (autodark.py). The account's timer runs this every 5 minutes, and the session at login. It
# only compares the clock with the time of the next switch: Python starts only when a switch is due.
next=$(cat "$HOME/.config/caramos/look/auto-dark.next" 2>/dev/null) || exit 0
case $next in '' | *[!0-9]*) exit 0 ;; esac
[ "$(date +%s)" -ge "$next" ] || exit 0
# No desktop yet (the timer before the session has started): the session's own check at login switches.
[ -n "$DISPLAY$WAYLAND_DISPLAY" ] || exit 0
# An Xfce beside CaramOS Cinnamon, without CaramOS's own bars: the engine changes nothing there (engine.xfce_beside()).
# The switch stays due for the account's next Cinnamon session, and Python does not start for it every 5 minutes.
case ":$XDG_CURRENT_DESKTOP:" in
*:XFCE:*)
    [ -e /etc/xdg/caramos-xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml ] ||
        [ -e /usr/share/caramos/xfce/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml ] || exit 0
    ;;
esac
engine="$(dirname "$0")/engine.py"
# From the timer: the switch restarts nemo-desktop (or Xfce's panel); in a scope of its own they outlive this
# oneshot service, which systemd would end with everything it started.
if [ -n "$INVOCATION_ID" ] && command -v systemd-run >/dev/null 2>&1; then
    exec systemd-run --user --scope --collect --quiet python3 -I "$engine" auto-dark
fi
exec python3 -I "$engine" auto-dark
