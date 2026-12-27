#!/bin/sh
# CaramOS: programs type through Fcitx 5, which types Vietnamese with Lotus. Every login reads this file, and that of
# an account converted from Linux Mint reads it again (/etc/X11/Xsession.d/98caramos-input-method).
# Nothing is set while the computer is being converted and until its restart, nor for an account that keeps its own
# input method (~/.config/caramos/input-method says `own`) or that gets Linux Mint's look back at this login.
_caramos_im_word=
if [ -f "${HOME:-}/.config/caramos/input-method" ] && [ -r "${HOME:-}/.config/caramos/input-method" ]; then
  read -r _caramos_im_word <"${HOME:-}/.config/caramos/input-method" || :
fi
# Another input method chosen in Input Method (~/.xinputrc, im-config's): IBus with one of its input methods, or one for
# another language. Its values come from im-config; caramos-fcitx5-lotus-enable, which has the same rule, does not start
# Fcitx then.
_caramos_im_chosen=
if [ -f "${HOME:-}/.xinputrc" ] && [ -r "${HOME:-}/.xinputrc" ]; then
  while read -r _caramos_im_first _caramos_im_second _caramos_im_rest; do
    if [ "$_caramos_im_first" = run_im ]; then _caramos_im_chosen=$_caramos_im_second; fi
  done <"${HOME:-}/.xinputrc"
fi
if [ "$_caramos_im_chosen" = ibus ]; then
  _caramos_im_chosen=
  for _caramos_im_first in unikey bamboo m17n table anthy mozc libpinyin pinyin rime hangul chewing; do
    if [ -e "/usr/share/ibus/component/$_caramos_im_first.xml" ]; then _caramos_im_chosen=ibus; fi
  done
elif [ -n "$_caramos_im_chosen" ]; then
  _caramos_im_first=$_caramos_im_chosen
  if [ "$_caramos_im_first" = uim ]; then _caramos_im_first=uim-xim; fi
  command -v "$_caramos_im_first" >/dev/null 2>&1 || _caramos_im_chosen=
fi
if [ ! -x /usr/bin/im-launch ]; then _caramos_im_chosen=; fi
case $_caramos_im_chosen in
  ibus | uim | hime | gcin | scim | kime | nimf) _caramos_im_word=own ;;
esac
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
unset _caramos_im_word _caramos_im_chosen _caramos_im_first _caramos_im_second _caramos_im_rest
