# The people of the computer, for a script that has work to do in their homes. Root reads and writes nothing in a home:
# the work runs as the account (setsid, timeout, runuser), away from the terminal of dpkg, and may follow its own links.

# caramos_people: print name:uid:home of every account of a person (uid 1000 to 59999, with a shell) whose home is
# there. One that is not mounted, or encrypted while its owner is logged out, is passed over. The home comes last: it
# may hold anything but a colon. Fails when the accounts cannot be read.
caramos_people() {
    local accounts home name shell uid
    accounts=$(getent passwd) || return
    [ -n "$accounts" ] || return
    printf '%s\n' "$accounts" | while IFS=: read -r name _ uid _ _ home shell; do
        case $uid in
            '' | *[!0-9]*) continue ;;
        esac
        if [ "$uid" -lt 1000 ] || [ "$uid" -ge 60000 ]; then
            continue
        fi
        case $shell in
            */nologin | */false) continue ;;
        esac
        case $home in
            /?*) ;;
            *) continue ;;
        esac
        if [ -d "$DPKG_ROOT$home" ]; then
            printf '%s\n' "$name:$uid:$home"
        fi
    done
}
