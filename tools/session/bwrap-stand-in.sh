#!/bin/bash
# For the throwaway container of session_check.py only: takes the place of /usr/bin/bwrap and runs the program without a
# sandbox. gdk-pixbuf of Ubuntu 26.04 reads every picture in a bubblewrap sandbox (glycin), which Docker does not allow:
# without this no icon and no wallpaper is drawn.
while [ $# -gt 0 ]; do
  case $1 in
    --setenv) export "$2=$3"; shift 3 ;;
    --unsetenv) unset "$2"; shift 2 ;;
    --chdir) cd "$2" 2>/dev/null; shift 2 ;;
    --ro-bind | --ro-bind-try | --bind | --bind-try | --dev-bind | --dev-bind-try | --symlink | --file | --bind-data | \
      --ro-bind-data | --chmod | --ro-bind-fd | --bind-fd) shift 3 ;;
    --dev | --proc | --tmpfs | --dir | --seccomp | --add-seccomp-fd | --uid | --gid | --hostname | --sync-fd | \
      --info-fd | --block-fd | --remount-ro | --perms | --size | --cap-add | --cap-drop | --lock-file | --args) shift 2 ;;
    --) shift; break ;;
    --*) shift ;;
    *) break ;;
  esac
done
exec "$@"
