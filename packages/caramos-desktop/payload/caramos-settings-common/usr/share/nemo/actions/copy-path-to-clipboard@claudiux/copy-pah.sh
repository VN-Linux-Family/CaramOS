#!/usr/bin/env bash
# copy-path.sh, by claudiux (Cinnamon Spices, GPL-2). CaramOS: every file name whole, one or several files.
# Files gives the paths of the selected files (%F), then their addresses (%U). Each file is one line, in the order
# Files gives them: its path, or for a file without one its address, decoded for reading.

paths=("${@:1:$# / 2}")
addresses=("${@:$# / 2 + 1}")
text=
for i in "${!paths[@]}"; do
    fp=${paths[i]}
    if [[ -z $fp ]]; then
        fp=${addresses[i]//\\/\\\\}
        printf -v fp '%b' "${fp//%/\\x}"
    fi
    (( i )) && text+=$'\n'
    text+=$fp
done

# Copy to clipboard (use wl-copy if on Wayland, xclip if on X11)
if command -v wl-copy &> /dev/null && [ "$XDG_SESSION_TYPE" == "wayland" ]; then
    printf '%s' "$text" | wl-copy
else
    printf '%s' "$text" | xclip -selection clipboard
fi
