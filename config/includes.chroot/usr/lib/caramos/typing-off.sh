# typing_off ROOT: sessions of the system under ROOT start with plain typing, not Vietnamese (Fcitx: ActiveByDefault).
# Sourced by live-english and by the installer's 60caramos_language.
#
# /etc/skel/.config/fcitx5/config is a file of the package caramos-settings-common, and stays as the package has it:
# after a change here, every later version of that file would ask the person a question. So the accounts that are there,
# which nobody has used yet, are changed in their own homes, and typing-off.xsession does the same for an account made
# later, at its first login.
typing_off() {
    for config in "$1"/home/*/.config/fcitx5/config; do
        [ -f "$config" ] || continue
        sed -i 's/^ActiveByDefault=.*/ActiveByDefault=False/' "$config"
    done
    install -m 644 "${CARAMOS_LIB:-/usr/lib/caramos}/typing-off.xsession" "$1/etc/X11/Xsession.d/95caramos-typing-off"
}
