# typing_off ROOT: sessions of the system under ROOT start with plain typing, not Vietnamese (Fcitx: ActiveByDefault).
# For new accounts (/etc/skel) and the accounts already there, which nobody has used yet. Sourced by live-english and by
# the installer's 60caramos_language.
typing_off() {
    for config in "$1"/etc/skel/.config/fcitx5/config "$1"/home/*/.config/fcitx5/config; do
        [ -f "$config" ] || continue
        sed -i 's/^ActiveByDefault=.*/ActiveByDefault=False/' "$config"
    done
}
