# The boot menu and the initrd, written again when CaramOS's name, theme or boot screen comes, changes or goes
# (plan-phase-2c.md, Task 6). They take up to a minute on a weak machine, so a fragment calls them only when it must.
#
# Whatever fails here, the machine starts as before: the old menu and the old initrd stay until the new one is whole.
# The two return 1 then, with the reason in the log, and a caller never fails its script for it: a full /boot
# must not leave dpkg half configured. In a fake root ($DPKG_ROOT) the command is only named, on a line the tests read.

# caramos_boot_writable EVENT: 1, with a line in the log, when /boot is mounted read-only, by a person or by the kernel
# after an error on that disk. EVENT is the script's first argument. The package has files there. dpkg cannot clean up
# after an unpack that fails on them, and calls the package broken ("must be reinstalled"). A preinst or prerm that ends
# first leaves this package as it was, whole.
# That is not all: at an upgrade apt goes on with caramos-settings-common, whose new version does not fit the old
# caramos-branding, and then refuses every other call until `apt --fix-broken install` has run with a /boot that can be
# written. A first installation and a removal leave nothing behind, and the same command does it.
caramos_boot_writable() {
    local next
    if [ -d "$DPKG_ROOT/boot" ] && [ ! -w "$DPKG_ROOT/boot" ]; then
        next="the same command again"
        if [ "$1" = upgrade ]; then
            next="sudo apt --fix-broken install, and $next"
        fi
        caramos_log "boot: /boot is read-only, nothing is changed; make it writable (sudo mount -o remount,rw /boot), then run $next"
        return 1
    fi
}

# caramos_boot_menu: write /boot/grub/grub.cfg again. Not while dpkg has a kernel that is not finished, as one for which
# a driver does not build: it has no initrd, and the new menu would start it first. Its own script writes the menu, with
# what CaramOS changed, once it is finished. In the same call of apt dpkg can have such a kernel as triggers-pending: its
# trigger, which builds the drivers and the initrd, runs after this script, and fails only then.
caramos_boot_menu() {
    local menu
    if [ -n "$DPKG_ROOT" ]; then
        caramos_log "boot: would run update-grub"
        return 0
    fi
    if dpkg-query -W -f '${db:Status-Status}\n' 'linux-image-*' 2>/dev/null |
        grep -qE '^(unpacked|half-installed|half-configured|triggers-awaited|triggers-pending)$'; then
        caramos_log "boot: a kernel is not finished; it writes the boot menu when it is"
        return 0
    fi
    menu=$(caramos_real /boot/grub/grub.cfg) || return
    caramos_boot_menu_at "$menu" || return
}

# caramos_boot_menu_at FILE, on disk. update-grub itself writes the finished menu over the old one, so a /boot that is
# full, or a power cut, at that moment leaves half a menu and a machine that stops at GRUB's prompt. Here it writes next
# to it (of two -o the last one counts), and the menu changes with a rename. An update-grub that takes no -o, a
# person's own, has written the menu itself.
caramos_boot_menu_at() {
    local new why
    new=$1.caramos-new
    why=
    rm -f -- "$new" "$new.new" || return
    if ! caramos_boot_run update-grub -o "$new"; then
        rm -f -- "$new" "$new.new" || true
        return 1
    fi
    if [ ! -e "$new" ]; then
        return 0
    fi
    if [ ! -s "$new" ]; then
        why="the new menu is empty"
    elif ! cp --attributes-only --preserve=mode,ownership -T -- "$1" "$new" || ! caramos_settle "$new" "$1"; then
        why="$1 was not replaced"
    fi
    if [ -n "$why" ]; then
        rm -f -- "$new" "$new.new" || true
        caramos_log "boot: update-grub failed: $why"
        return 1
    fi
}

# caramos_boot_initrd: build the initrd of the newest kernel again; the older kernels keep theirs. When initramfs-tools
# builds it later in this dpkg call anyway, because another package has asked for it or it is being updated itself, that
# one is enough: dpkg keeps the trigger until it went well.
caramos_boot_initrd() {
    local status
    status=$(dpkg-query -W -f '${db:Status-Status}' initramfs-tools 2>/dev/null) || status=
    case "$status" in
        triggers-pending | unpacked | half-configured)
            caramos_log "boot: initramfs-tools builds the initrd later in this call"
            return 0
            ;;
    esac
    if [ -n "$DPKG_ROOT" ]; then
        caramos_log "boot: would run update-initramfs -u"
        return 0
    fi
    # /boot of its own that is not mounted: the initrd would go into the folder below it, where no boot loader looks.
    if findmnt --fstab --noheadings "$DPKG_ROOT/boot" >/dev/null 2>&1 && ! mountpoint -q "$DPKG_ROOT/boot"; then
        caramos_log "boot: /boot is not mounted, the initrd stays as it is"
        return 1
    fi
    caramos_boot_run update-initramfs -u || return
}

# caramos_boot_run COMMAND ARGUMENT...: 0 when it did its work, or when this machine does not have it.
# DPKG_MAINTSCRIPT_PACKAGE is empty for it: with a name there update-initramfs leaves the work to a trigger and says it
# went well, and a full /boot would then stop initramfs-tools, and dpkg with it.
caramos_boot_run() {
    local code out
    if ! command -v "$1" >/dev/null 2>&1; then
        return 0
    fi
    code=0
    out=$(DPKG_MAINTSCRIPT_PACKAGE='' "$@" 2>&1 </dev/null) || code=$?
    printf '%s\n' "$out" || true
    # What update-initramfs says, with exit status 0, when /boot is mounted read-only or its settings forbid it.
    case "$code $out" in
        "0 "*"update-initramfs: Not updating "*) code=1 ;;
    esac
    if [ "$code" != 0 ]; then
        caramos_log "boot: $1 failed: $(printf '%s\n' "$out" | grep -v '^$' | tail -n 4 | tr '\n' ' ')"
        return 1
    fi
}
