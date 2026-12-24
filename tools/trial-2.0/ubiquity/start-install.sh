# start-install.sh (root, in the live session; m.py sh): DISK= METHOD= are set in front of it, the seed follows as /tmp/install.seed.
# Starts ubiquity --automatic as our menu entry does it: from the live user's desktop, through sudo.
sed -i "s#@DISK@#$DISK#; s#@METHOD@#$METHOD#; s#@PASS@#caram123#" /tmp/install.seed; debconf-set-selections /tmp/install.seed; rm -f /tmp/install.seed
P=$(pgrep -x cinnamon | head -1); U=$(stat -c %U /proc/$P); [ -n "$P" ] || { echo "no desktop yet"; exit 1; }
tr '\0' '\n' < /proc/$P/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_[A-Z_]*|LANG|LANGUAGE|GTK_IM_MODULE|QT_IM_MODULE|XMODIFIERS)=' > /tmp/env
cat > /tmp/run-ubiquity <<E
set -a; $(sed "s/=\(.*\)/='\1'/" /tmp/env); set +a; cd /
exec sudo --preserve-env=DISPLAY,XAUTHORITY,DBUS_SESSION_BUS_ADDRESS,XDG_DATA_DIRS,XDG_RUNTIME_DIR,GTK_THEME,GTK_IM_MODULE,QT_IM_MODULE,XMODIFIERS sh -c 'WEBKIT_DISABLE_COMPOSITING_MODE=1 ubiquity --automatic gtk_ui'
E
setsid runuser -u $U -- bash /tmp/run-ubiquity > /tmp/ubiquity.out 2>&1 < /dev/null &
sleep 2; echo "started as $U"; date +%s > /tmp/started
