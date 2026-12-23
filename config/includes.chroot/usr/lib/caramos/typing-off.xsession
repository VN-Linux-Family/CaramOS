# This file is sourced by Xsession(5), not executed.
# CaramOS: Vietnamese typing starts switched off in an account made on this computer; Ctrl+Shift turns it on. The
# installer (or the live session "CaramOS (English)") put this file here for somebody who does not type Vietnamese:
# typing_off in /usr/lib/caramos/typing-off.sh.
#
# At the first login of an account, before the desktop and Fcitx start, and only while the account still has the config of
# /etc/skel, byte for byte. The mark says that it was done: from then on the choice is the person's, also when they switch
# typing on, which can give the file of /etc/skel again. Xsession runs under set -e, so nothing here may fail; the
# subshell keeps its variables to itself.
if [ -n "${HOME:-}" ] && [ ! -e "$HOME/.local/state/caramos/typing-off" ]; then
  (
    config=.config/fcitx5/config
    if cmp -s "${CARAMOS_ROOT:-}/etc/skel/$config" "$HOME/$config"; then
      sed -i 's/^ActiveByDefault=.*/ActiveByDefault=False/' "$HOME/$config" || exit 0
    fi
    mkdir -p "$HOME/.local/state/caramos" && : > "$HOME/.local/state/caramos/typing-off"
  ) </dev/null >/dev/null 2>&1 || :
fi
