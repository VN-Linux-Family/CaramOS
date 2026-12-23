#!/bin/sh
# CaramOS: programs type through Fcitx 5, which types Vietnamese with Lotus. Every login reads this file, and that of
# an account converted from Linux Mint reads it again (/etc/X11/Xsession.d/98caramos-input-method).
# Nothing is set while the computer is being converted and until its restart, nor for an account that keeps its own
# input method (~/.config/caramos/input-method says `own`) or that gets Linux Mint's look back at this login.
_caramos_im_word=
if [ -f "${HOME:-}/.config/caramos/input-method" ] && [ -r "${HOME:-}/.config/caramos/input-method" ]; then
  read -r _caramos_im_word <"${HOME:-}/.config/caramos/input-method" || :
fi
if [ ! -e /var/lib/caramos/converting ] && [ ! -e /run/caramos-convert/converted ] \
    && [ "$_caramos_im_word" != own ] && [ ! -e "${HOME:-}/.local/state/caramos/restore-mint-look" ]; then
  export GTK_IM_MODULE=fcitx
  export QT_IM_MODULE=fcitx
  export XMODIFIERS=@im=fcitx
  export INPUT_METHOD=fcitx
  export SDL_IM_MODULE=fcitx
  # Lotus upstream notes GLFW should keep ibus for compatibility.
  export GLFW_IM_MODULE=ibus
  # Cinnamon menu/search is Clutter-based; route it through Fcitx as well.
  export CLUTTER_IM_MODULE=fcitx
  # Not exported: it tells 98caramos-input-method, which the same shell reads, whose values these are.
  _caramos_im_set=1
fi
unset _caramos_im_word
