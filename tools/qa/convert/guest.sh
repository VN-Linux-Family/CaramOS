#!/bin/bash
# guest.sh: what make-vm.sh runs inside a caramconv-* machine, through vm-dev.sh run (a script file, never a command
# line over ssh). Files that make-vm.sh push copied are in ~/caramconv.
#   guest.sh mark ISO          (make-vm.sh base) writes /etc/caramconv-machine: this is a test machine of ours
#   guest.sh seed [ARGS]       seed-person.sh ARGS as root
#   guest.sh drive [ARGS]      drive.py ARGS, in the desktop session (make-vm.sh runs it with --gui)
#   guest.sh drive --as ACCOUNT [ARGS]
#                              the same in the session of ACCOUNT, which is logged in instead of the ssh account
#   guest.sh packages          every installed package, as "dpkg-query -W" prints it
set -euo pipefail
dir="${HOME}/caramconv"
case "${1:-}" in
  mark)
    [[ "${2:-}" =~ ^[a-z0-9]+$ ]] || { echo "guest.sh mark ISO" >&2; exit 2; }
    printf 'iso=%s\nmade=%s\n' "$2" "$(date -Is)" | sudo -n tee /etc/caramconv-machine >/dev/null
    ;;
  seed)
    shift
    exec sudo -n bash "${dir}/seed-person.sh" "$@"
    ;;
  drive)
    shift
    if [[ "${1:-}" == --as ]]; then
      account="${2:?guest.sh drive --as ACCOUNT}"
      shift 2
      # That account cannot read this one's home: the script and vm-guest/lib.sh go where it can.
      share="${CARAMCONV_SHARE:-/run/caramconv}"
      sudo -n install -d -m 0755 "${share}"
      sudo -n install -m 0644 "${dir}/drive.py" "${HOME}/.caramos-vm/lib.sh" "${share}/"
      # shellcheck disable=SC2016
      exec sudo -n runuser -u "${account}" -- bash -c '
        . "$1/lib.sh"
        session_env
        session_runner
        cd "${HOME}"
        share="$1"
        shift
        exec "${SESSION_RUNNER[@]}" python3 "${share}/drive.py" "$@"' guest-drive "${share}" "$@"
    fi
    exec python3 "${dir}/drive.py" "$@"
    ;;
  packages)
    exec dpkg-query -W -f '${Package}\t${Version}\t${db:Status-Abbrev}\t${Provides}\n'
    ;;
  *)
    echo "usage: guest.sh mark ISO | seed [ARGS] | drive [--as ACCOUNT] [ARGS] | packages" >&2
    exit 2
    ;;
esac
