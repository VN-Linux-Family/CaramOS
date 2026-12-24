#!/bin/bash
# For the throwaway container of session_check.py only: comes before /usr/bin/systemd-cat in PATH and runs the program
# with its output where it was. The login scripts of Mint 27 start the session through systemd-cat, which starts nothing
# where no journal runs.
while [ $# -gt 0 ]; do
  case $1 in
    -t | -p | --identifier | --priority | --stderr-priority | --level-prefix) shift 2 ;;
    --) shift; break ;;
    -*) shift ;;
    *) break ;;
  esac
done
[ $# -gt 0 ] || exec cat
exec "$@"
