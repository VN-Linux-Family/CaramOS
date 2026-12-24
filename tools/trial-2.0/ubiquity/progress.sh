# progress.sh (root, in the live session): is ubiquity at work, how far, what went wrong. No answers of debconf are printed.
if pgrep -f '/usr/lib/ubiquity/bin/ubiquity' >/dev/null; then echo "runs, $(( ($(date +%s) - $(cat /tmp/started 2>/dev/null || date +%s)) / 60 )) min"; else echo "ubiquity is gone"; fi
df -h /target 2>/dev/null | tail -1; ls /target 2>/dev/null | wc -l; tail -5 /tmp/ubiquity.out 2>/dev/null
grep -hE 'Traceback|Error:|error:|failed|warning:|plugininstall.py: Exception|command not found' /var/log/syslog /var/log/installer/debug 2>/dev/null | grep -viE 'pass(word|wd)' | cut -c1-220 | sort | uniq -c | sort -rn | head -${N:-12}
journalctl -t ubiquity -t plugininstall.py -t install.py -t grub-installer -n 6 --no-pager -o cat 2>/dev/null | grep -vi passw | cut -c1-200
