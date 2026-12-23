#!/bin/sh
export GTK_IM_MODULE=fcitx
export QT_IM_MODULE=fcitx
export XMODIFIERS=@im=fcitx
export INPUT_METHOD=fcitx
export SDL_IM_MODULE=fcitx
# Lotus upstream notes GLFW should keep ibus for compatibility.
export GLFW_IM_MODULE=ibus
# Cinnamon menu/search is Clutter-based; route it through Fcitx as well.
export CLUTTER_IM_MODULE=fcitx
