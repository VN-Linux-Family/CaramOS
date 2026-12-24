#!/usr/bin/env bash
# make-vm.sh: the Linux Mint machines of the conversion runs (qa.md 2.3, plan-phase-3.md Tasks 10 to 12).
#
# Every machine is a libvirt domain named caramconv-<name>, and this script never names any other domain: not
# caram2a, not another session's VM, not a domain of the host. One of them runs at a time, more only with CARAMCONV_MAX_RUNNING. README.md beside this file
# gives the order of a first run. --dry-run prints what would be done and does nothing, not even a query.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../../.." && pwd)"

PREFIX="caramconv-"
VIRSH_URI="${VIRSH_URI:-qemu:///system}"
MIRROR="${CARAMCONV_MIRROR:-https://mirrors.edge.kernel.org/linuxmint}"
VM_DEV="${CARAMCONV_VM_DEV:-${REPO_DIR}/packages/caramos-ota/tools/vm-dev.sh}"
MEMINFO="${CARAMCONV_MEMINFO:-/proc/meminfo}"
# What a machine gets (plan-phase-3.md Task 10): 4 GB, 2 CPUs, a 30 GB disk.
VM_MEMORY_MB=4096
VM_CPUS=2
VM_DISK_GB=30
# A machine is started only when the host has this much memory available besides (MiB). The host is short of memory.
MIN_AVAILABLE_MB="${CARAMCONV_MIN_AVAILABLE_MB:-5120}"
# How many caramconv-* may run at once. 1 is for a computer that somebody works on; a host with room for more says so.
MAX_RUNNING="${CARAMCONV_MAX_RUNNING:-1}"
# The account that the unattended install makes (preseed.cfg) and the live session's own account.
USER_NAME=caram
USER_PASSWORD=caram123
LIVE_USER=mint
# Seconds a machine gets to reach its desktop before vm-dev.sh bootstrap types into it: nothing tells the host when
# the desktop is there, and keys that come earlier are lost.
BOOT_WAIT="${CARAMCONV_BOOT_WAIT:-180}"
DRY_RUN="${CARAMCONV_DRY_RUN:-0}"

# The ISOs, each pinned to the sha256 in Mint's sha256sum.txt for its release. Those files, with their signatures by
# Mint's ISO key (fingerprint 27DE B156 44C6 B3CF 3BD7 D291 300F 846B A25B AE09, keys/linuxmint-iso.gpg), are in
# sums/<folder>/; tests/test_convert_tools.py checks every line below against them.
# id | release | edition | folder below the mirror | file | sha256 | how the machine is installed
# "preseed": ubiquity's automatic install. "live": no unattended install is known for that installer (LMDE's
# live-installer, Mint 27's); the machine runs the live session from the ISO, which has the same info file, the same
# package opener and the same dpkg, which is all a refusal (Task 12 step 1) needs.
ISOS="
m220c|22|cinnamon|stable/22|linuxmint-22-cinnamon-64bit.iso|7a04b54830004e945c1eda6ed6ec8c57ff4b249de4b331bd021a849694f29b8f|preseed
m220x|22|xfce|stable/22|linuxmint-22-xfce-64bit.iso|55e917b99206187564029476f421b98f5a8a0b6e54c49ff6a4cb39dcfeb4bd80|preseed
m221c|22.1|cinnamon|stable/22.1|linuxmint-22.1-cinnamon-64bit.iso|ccf482436df954c0ad6d41123a49fde79352ca71f7a684a97d5e0a0c39d7f39f|preseed
m221x|22.1|xfce|stable/22.1|linuxmint-22.1-xfce-64bit.iso|6451496af35e6855ffe1454f061993ea9cb884d2b4bc8bf17e7d5925ae2ae86d|preseed
m222c|22.2|cinnamon|stable/22.2|linuxmint-22.2-cinnamon-64bit.iso|759c9b5a2ad26eb9844b24f7da1696c705ff5fe07924a749f385f435176c2306|preseed
m222x|22.2|xfce|stable/22.2|linuxmint-22.2-xfce-64bit.iso|dea13e523dca28e3aa48d90167a6368c63e1b3251492115417fdbf648551558f|preseed
m223c|22.3|cinnamon|stable/22.3|linuxmint-22.3-cinnamon-64bit.iso|a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4|preseed
m223x|22.3|xfce|stable/22.3|linuxmint-22.3-xfce-64bit.iso|45a835b5dddaf40e84d776549e0b19b3fbd49673b6cc6434ebddbfcd217df776|preseed
m223mate|22.3|mate|stable/22.3|linuxmint-22.3-mate-64bit.iso|7609294da613b75eea89bb918292125e9f06418a368136fb190466e15bf8c373|preseed
m213c|21.3|cinnamon|stable/21.3|linuxmint-21.3-cinnamon-64bit.iso|5aa24abbc616807ab754a6a3b586f24460b0c213b6cacb0bf8b9a80b65013ecc|preseed
m27c|27|cinnamon|stable/27|linuxmint-27-cinnamon-64bit.iso|ec7a7bf20016d2fcc571f3ab677a153086d190c2a956fd15d85e822f48aabbec|live
lmde7|lmde7|cinnamon|debian|lmde-7-cinnamon-64bit.iso|520b9de3e06871d69292f0e82a5979b62088ad83fdf4dce1d19100118a7033e4|live
"

usage() {
  cat <<EOF
Usage: make-vm.sh [--dry-run] <command> [args]

The Linux Mint machines for the conversion runs. Domains are always ${PREFIX}<name>; one runs at a time,
more only with CARAMCONV_MAX_RUNNING=2 on a host with the memory for it.
CARAMCONV_DIR is the folder for ISOs and disks; the controller names it before the first download.

Machines:
  isos                        The pinned ISOs: id, release, edition, mirror folder, file, sha256, install method
  fetch ISO                   Download one ISO into \$CARAMCONV_DIR/iso and check its sha256 (removed when it differs)
  base ISO [--uefi]           Install the ISO onto \$CARAMCONV_DIR/disks/base-ISO.qcow2 (preseed), then keep only the disk
  delete-iso ISO              Remove the downloaded ISO (after its base disk is made)
  create NAME ISO [--uefi]    ${PREFIX}NAME: a ${VM_DISK_GB} GB overlay on base-ISO, ${VM_MEMORY_MB} MB, ${VM_CPUS} CPUs; started, snapshot "clean"
  list                        The ${PREFIX}* domains and their state
  start NAME | stop NAME      Start (refused while \$CARAMCONV_MAX_RUNNING others run, 1 by itself) / shut down
  destroy NAME                Pull the plug (Task 12's cuts)
  snapshot NAME SNAP          Snapshot with memory
  reset NAME [SNAP]           Back to a snapshot, running             [default: clean]
                              VM_KEEP_OTA_TIMER=0: caramos-ota's timers are stopped in it
  delete NAME                 Remove the domain and its overlay (never a base disk)

In a machine (through packages/caramos-ota/tools/vm-dev.sh, as script files):
  push NAME                   Copy tools/qa/convert and qa_golden.py to ~/caramconv in the machine
  run NAME [--gui] SCRIPT [ARGS]
  seed NAME [--input-method]  seed-person.sh as root (qa.md 2.4)
  drive NAME [--as ACCOUNT] ARGS...
                              drive.py ARGS in the desktop session (--as: of the account that is logged in)
  depends NAME                The packages of caramos-convert's Pre-Depends that the machine does not have
  shot NAME FILE.png          A picture of the screen
  ip NAME
EOF
}

die() {
  echo "make-vm.sh: $*" >&2
  exit 1
}

# Runs a command that changes something; with --dry-run it is only printed. The lock (file descriptor 9) stays with this
# script: a libvirtd that virsh starts, or anything else that stays, must not keep it.
act() {
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@" 9>&-
  fi
}

virsh_() {
  LC_ALL=C virsh -c "${VIRSH_URI}" "$@" 9>&-
}

# Letters a to z, digits and -, at most 40; [a-z] means other letters as well in most languages, so not in the caller's.
plain_name() {
  local LC_ALL=C
  [[ "$1" =~ ^[a-z0-9][a-z0-9-]{0,39}$ ]]
}

# One make-vm.sh at a time works on a machine, or downloads an ISO. Kept until this script ends.
take_lock() {
  [[ "${DRY_RUN}" == 1 ]] && return 0
  exec 9>"${CARAMCONV_DIR}/.lock-$1"
  # Not at once: busy_domains of another one looks at the lock for a moment.
  flock -w 3 9 || die "another make-vm.sh works on $1; wait until it has finished"
}

# Machines that a make-vm.sh works on, this one's own included: between its steps such a machine may be off, or not
# there yet, and still has its turn. Everyone takes the lock first and looks afterwards, so two never miss each other.
busy_domains() {
  local file
  for file in "${CARAMCONV_DIR}/.lock-${PREFIX}"*; do
    [[ -e "${file}" ]] || continue
    flock -ns "${file}" true 9>&- || printf '%s\n' "${file##*/.lock-}"
  done
}

# The domain of a machine. A name with the prefix already is taken as it is; anything that is not a plain name is
# refused, so no argument can make this script name a domain that is not ours.
domain_of() {
  local name="${1:-}"
  name="${name#"${PREFIX}"}"
  plain_name "${name}" || die "not a machine name: '${1:-}' (letters, digits and -, at most 40)"
  printf '%s%s\n' "${PREFIX}" "${name}"
}

iso_row() {
  local id="${1:-}" line
  while IFS= read -r line; do
    [[ -n "${line}" ]] || continue
    if [[ "${line%%|*}" == "${id}" ]]; then
      printf '%s\n' "${line}"
      return 0
    fi
  done <<<"${ISOS}"
  die "unknown ISO '${id}'. Known: $(iso_ids | xargs)"
}

iso_ids() {
  local line
  while IFS= read -r line; do
    [[ -n "${line}" ]] && printf '%s\n' "${line%%|*}"
  done <<<"${ISOS}"
  return 0
}

# Fields of an ISO row: id release edition folder file sha256 method
iso_field() {
  local row
  row="$(iso_row "$1")"
  local -a f
  IFS='|' read -r -a f <<<"${row}"
  case "$2" in
    release) printf '%s\n' "${f[1]}" ;;
    edition) printf '%s\n' "${f[2]}" ;;
    folder) printf '%s\n' "${f[3]}" ;;
    file) printf '%s\n' "${f[4]}" ;;
    sha256) printf '%s\n' "${f[5]}" ;;
    method) printf '%s\n' "${f[6]}" ;;
  esac
}

need_dir() {
  [[ -n "${CARAMCONV_DIR:-}" ]] || die "CARAMCONV_DIR is not set. Ask the controller for the place on the disk (about 30 GB of ISOs pass through it, one at a time, and the base disks stay), then: export CARAMCONV_DIR=/that/folder"
  # qemu looks for the base of an overlay from the overlay's folder, not from here.
  [[ "${CARAMCONV_DIR}" == /* ]] || die "CARAMCONV_DIR is not an absolute path: ${CARAMCONV_DIR}"
  [[ "${DRY_RUN}" == 1 || -d "${CARAMCONV_DIR}" ]] || die "CARAMCONV_DIR does not exist: ${CARAMCONV_DIR}"
}

iso_path() {
  printf '%s/iso/%s\n' "${CARAMCONV_DIR}" "$(iso_field "$1" file)"
}

base_path() {
  local suffix=""
  [[ "${2:-}" == uefi ]] && suffix="-uefi"
  printf '%s/disks/base-%s%s.qcow2\n' "${CARAMCONV_DIR}" "$1" "${suffix}"
}

overlay_path() {
  printf '%s/disks/%s.qcow2\n' "${CARAMCONV_DIR}" "$1"
}

# No answer from virsh is not "no such machine".
domain_exists() {
  [[ "${DRY_RUN}" == 1 ]] && return 1
  local all
  all="$(virsh_ list --all --name)" || die "virsh does not say which machines there are (${VIRSH_URI})"
  grep -qxF -- "$1" <<<"${all}"
}

# Running and paused ones: a paused machine still holds its memory. And those that another make-vm.sh works on.
active_domains() {
  [[ "${DRY_RUN}" == 1 ]] && return 0
  virsh_ list --name || return 1
  busy_domains
}

state_of() {
  [[ "${DRY_RUN}" == 1 ]] && { echo "shut off"; return 0; }
  virsh_ domstate "$1" 2>/dev/null || true
}

# The account of a machine: the live session's own on the machines that run one, the installed one otherwise.
user_of() {
  local id="${1#"${PREFIX}base-"}" line
  while IFS= read -r line; do
    if [[ "${line%%|*}" == "${id%-uefi}" && "${line##*|}" == live && "$1" == "${PREFIX}base-"* ]]; then
      printf '%s\n' "${LIVE_USER}"
      return 0
    fi
  done <<<"${ISOS}"
  printf '%s\n' "${USER_NAME}"
}

# vm-dev.sh does the work inside a machine (keys typed into it, ubiquity, script files over ssh); it is always told
# which domain, and the domain is always ours.
vm_dev() {
  local domain="$1" user="$2"
  shift 2
  case "$1" in
    setup | run | install-to-disk) on_this_computer "${domain}" "${user}" ;;
  esac
  vm_settings "${domain}" "${user}"
  act env "${SETTINGS[@]}" "${VM_DEV}" "$@"
}

# What vm-dev.sh and vm-common.sh are told, into SETTINGS. They also take REMOTE_HOST and more from the environment and
# from vm.local.env, which is for real computers; a value given here, an empty one too, wins over both. An empty
# REMOTE_HOST means "the address that libvirt has for VM_DOMAIN", and the host key is filed under the machine's name.
vm_settings() {
  local name
  SETTINGS=(REMOTE_HOST= REMOTE_PORT=22 VM_DOMAIN="$1" REMOTE_USER="$2" REMOTE_PASSWORD="${USER_PASSWORD}"
    VIRSH_URI="${VIRSH_URI}" VM_GUEST_DIR=.caramos-vm VM_SUDO_PROMPT=0)
  # These may be set in the environment, never in the file.
  for name in BASE VM_KNOWN_HOSTS VM_SSH_PUBKEY VM_TERMINAL_WAIT VM_INSTALL_MINUTES; do
    SETTINGS+=("${name}=${!name:-}")
  done
}

# Before anything is copied to a machine or run in it: its address is one that this computer reaches on libvirt's own
# bridge, not through a router or another network card.
on_this_computer() {
  [[ "${DRY_RUN}" == 1 ]] && return 0
  local ip route
  ip="$(vm_common "$1" "$2" vm_ip)" || die "$1 has no address yet: is it running? make-vm.sh list"
  route="$(LC_ALL=C ip -4 -o route get "${ip}" 2>/dev/null)" || route=""
  [[ "${route}" =~ ^"${ip} dev "virbr[0-9]+" " ]] ||
    die "$1: ${ip} is not on this computer's VM network (${route:-no route}); nothing was sent there"
}

# The host's key typed into the desktop of a machine that was just started; once more when the first try came too early
# (the typed line may run twice).
bootstrap() {
  local domain="$1" user="$2" sudo_prompt="$3" try
  for try in 1 2; do
    act sleep "${BOOT_WAIT}"
    vm_settings "${domain}" "${user}"
    if act env "${SETTINGS[@]}" VM_SUDO_PROMPT="${sudo_prompt}" "${VM_DEV}" bootstrap; then
      return 0
    fi
    echo "make-vm.sh: try ${try}: no ssh to ${domain} yet" >&2
  done
  die "${domain}: the ssh key did not arrive. Look: virt-viewer -c ${VIRSH_URI} ${domain} (README.md, First run, step 3)"
}

# Calls one function of vm-common.sh (vm_ip, vm_push, vm_run, vm_wait_ssh) for our domain.
vm_common() {
  local domain="$1" user="$2"
  shift 2
  case "$1" in
    vm_push | vm_run) on_this_computer "${domain}" "${user}" ;;
  esac
  vm_settings "${domain}" "${user}"
  act env "${SETTINGS[@]}" \
    bash -c 'source "$1/vm-common.sh" && shift && "$@"' vm-common "$(dirname "${VM_DEV}")" "$@"
}

wait_off() {
  local domain="$1" deadline=$((SECONDS + 600))
  [[ "${DRY_RUN}" == 1 ]] && { printf '+ wait until %q is shut off\n' "${domain}"; return 0; }
  while ((SECONDS < deadline)); do
    [[ "$(state_of "${domain}")" == "shut off" ]] && return 0
    sleep 5
  done
  die "${domain} did not stop within 10 minutes"
}

# Not for a machine that runs already: it has its memory.
check_memory() {
  [[ "${DRY_RUN}" == 1 ]] && return 0
  local kb running
  running="$(virsh_ list --name)" || die "virsh does not say which machines run (${VIRSH_URI})"
  grep -qxF -- "$1" <<<"${running}" && return 0
  kb="$(awk '$1 == "MemAvailable:" {print $2}' "${MEMINFO}")"
  [[ -n "${kb}" ]] || die "cannot read MemAvailable from ${MEMINFO}"
  ((kb / 1024 >= MIN_AVAILABLE_MB)) ||
    die "only $((kb / 1024)) MiB of memory available; a machine needs ${VM_MEMORY_MB} MiB and the host keeps the rest (CARAMCONV_MIN_AVAILABLE_MB=${MIN_AVAILABLE_MB})"
}

# One of ours at a time (or MAX_RUNNING): refused while that many other caramconv-* run. Other people's domains are not
# looked at by name.
check_alone() {
  local domain="$1" other active
  local -a running=()
  [[ "${MAX_RUNNING}" =~ ^[1-9]$ ]] || die "CARAMCONV_MAX_RUNNING is not a number from 1 to 9: ${MAX_RUNNING}"
  active="$(active_domains)" || die "virsh does not say which machines run (${VIRSH_URI})"
  while IFS= read -r other; do
    [[ "${other}" == "${PREFIX}"* && "${other}" != "${domain}" ]] && running+=("${other}")
  done < <(sort -u <<<"${active}")  # one that runs and is worked on is named twice
  ((${#running[@]} < MAX_RUNNING)) ||
    die "${running[*]} is running; ${MAX_RUNNING} at a time. Stop it first: make-vm.sh stop ${running[0]#"${PREFIX}"}"
  return 0
}

firmware_args() {
  if [[ "${1:-}" == uefi ]]; then
    printf '%s\n' --boot "firmware=efi,firmware.feature0.name=secure-boot,firmware.feature0.enabled=yes,firmware.feature1.name=enrolled-keys,firmware.feature1.enabled=yes"
  fi
}

cmd_isos() {
  local line
  while IFS= read -r line; do
    [[ -n "${line}" ]] && printf '%s\n' "${line//|/$'\t'}"
  done <<<"${ISOS}"
  return 0
}

cmd_fetch() {
  local id="${1:-}"
  [[ -n "${id}" ]] || die "usage: make-vm.sh fetch ISO"
  iso_row "${id}" >/dev/null
  need_dir
  local file url target sum
  file="$(iso_field "${id}" file)"
  url="${MIRROR}/$(iso_field "${id}" folder)/${file}"
  target="$(iso_path "${id}")"
  sum="$(iso_field "${id}" sha256)"
  take_lock "iso-${id}"
  act mkdir -p "${CARAMCONV_DIR}/iso"
  act curl -fL --retry 3 -C - -o "${target}.part" "${url}"
  if [[ "${DRY_RUN}" == 1 ]]; then
    printf '+ test "$(sha256sum < %q)" = %q\n' "${target}.part" "${sum}  -"
    act mv "${target}.part" "${target}"
    return 0
  fi
  local got
  got="$(sha256sum <"${target}.part" | cut -d' ' -f1)"
  if [[ "${got}" != "${sum}" ]]; then
    rm -f -- "${target}.part"
    die "${file}: sha256 ${got}, pinned ${sum}. The download was removed; try another mirror (CARAMCONV_MIRROR)."
  fi
  mv -- "${target}.part" "${target}"
  echo "[OK] ${target} (sha256 ${sum})"
}

cmd_delete_iso() {
  local id="${1:-}"
  [[ -n "${id}" ]] || die "usage: make-vm.sh delete-iso ISO"
  iso_row "${id}" >/dev/null
  need_dir
  act rm -f -- "$(iso_path "${id}")"
}

# A preseed for this machine, from preseed.cfg beside this script (hostname mint-<id>).
write_preseed() {
  local id="$1" out="$2"
  sed "s/@HOSTNAME@/mint-${id}/" "${SCRIPT_DIR}/preseed.cfg" >"${out}"
}

cmd_base() {
  local id="${1:-}" firmware=""
  [[ -n "${id}" ]] || die "usage: make-vm.sh base ISO [--uefi]"
  [[ "${2:-}" == --uefi ]] && firmware=uefi
  iso_row "${id}" >/dev/null
  need_dir
  local domain="${PREFIX}base-${id}" disk target iso method
  [[ "${firmware}" == uefi ]] && domain="${domain}-uefi"
  target="$(base_path "${id}" "${firmware}")"
  iso="$(iso_path "${id}")"
  method="$(iso_field "${id}" method)"
  [[ "${DRY_RUN}" == 1 || -f "${iso}" ]] || die "no ISO at ${iso}: make-vm.sh fetch ${id}"
  # Its name says "finished" to create; until then it has another one.
  disk="${target}.part"
  [[ "${method}" == live ]] && disk="${target}"
  take_lock "${domain}"
  [[ "${DRY_RUN}" == 1 || ! -e "${target}" ]] || die "${target} exists already; a base disk is made once"
  domain_exists "${domain}" && die "${domain} exists (a base install that did not finish?): make-vm.sh delete ${domain#"${PREFIX}"}"
  check_memory "${domain}"
  check_alone "${domain}"
  local -a fw
  mapfile -t fw < <(firmware_args "${firmware}")
  act mkdir -p "${CARAMCONV_DIR}/disks"
  # What an install that was cut left behind; it may be libvirt's, and only its folder ours.
  act rm -f -- "${target}.part"
  act qemu-img create -f qcow2 "${disk}" "${VM_DISK_GB}G"
  act virt-install --connect "${VIRSH_URI}" --name "${domain}" --memory "${VM_MEMORY_MB}" --vcpus "${VM_CPUS}" \
    --cpu host-passthrough --os-variant ubuntu24.04 "${fw[@]}" \
    --disk "path=${disk},format=qcow2,bus=virtio" --cdrom "${iso}" --boot hd,cdrom \
    --network network=default,model=virtio --graphics spice \
    --channel unix,target.type=virtio,target.name=org.qemu.guest_agent.0 --noautoconsole
  if [[ "${method}" == live ]]; then
    # No unattended install for this installer: the machine is its live session, with the empty disk attached.
    bootstrap "${domain}" "${LIVE_USER}" 0
    vm_dev "${domain}" "${LIVE_USER}" setup
    vm_dev "${domain}" "${LIVE_USER}" run "${SCRIPT_DIR}/guest.sh" mark "${id}"
    if [[ "${firmware}" != uefi ]]; then
      act virsh -c "${VIRSH_URI}" snapshot-create-as "${domain}" clean --description "live session of ${id}" --atomic
    fi
    echo "[OK] ${domain} runs ${id}'s live session. Keep the ISO: the machine reads its programs from it."
    return 0
  fi
  local stage
  if [[ "${DRY_RUN}" == 1 ]]; then
    stage="<temporary folder>"
  else
    stage="$(mktemp -d)"
  fi
  act write_preseed "${id}" "${stage}/preseed.cfg"
  # In the live session: the host's key typed in, ssh, then ubiquity with the preseed; it powers off at the end.
  bootstrap "${domain}" "${LIVE_USER}" 0
  vm_dev "${domain}" "${LIVE_USER}" setup
  vm_dev "${domain}" "${LIVE_USER}" install-to-disk "${stage}/preseed.cfg"
  # The installed system: key, passwordless sudo, guest agent, and the mark that seed-person.sh looks for.
  bootstrap "${domain}" "${USER_NAME}" 1
  vm_dev "${domain}" "${USER_NAME}" setup
  vm_dev "${domain}" "${USER_NAME}" run "${SCRIPT_DIR}/guest.sh" mark "${id}"
  vm_dev "${domain}" "${USER_NAME}" down
  wait_off "${domain}"
  act virsh -c "${VIRSH_URI}" undefine "${domain}" --nvram
  # The base disk is never written again: every machine is an overlay on it.
  act chmod a-w "${disk}" || echo "make-vm.sh: ${target} stays writable (libvirt kept it as its own)" >&2
  act mv -- "${disk}" "${target}"
  [[ "${DRY_RUN}" == 1 ]] || rm -rf -- "${stage}"
  echo "[OK] base disk ${target}. The ISO is no longer needed: make-vm.sh delete-iso ${id}"
}

cmd_create() {
  local name="${1:-}" id="${2:-}" firmware=""
  [[ -n "${name}" && -n "${id}" ]] || die "usage: make-vm.sh create NAME ISO [--uefi]"
  [[ "${3:-}" == --uefi ]] && firmware=uefi
  local domain
  domain="$(domain_of "${name}")"
  iso_row "${id}" >/dev/null
  need_dir
  [[ "$(iso_field "${id}" method)" != live ]] ||
    die "${id} runs live and has no base disk to make a machine from: make-vm.sh base ${id} is its machine, base-${id}"
  take_lock "${domain}"
  local base overlay
  base="$(base_path "${id}" "${firmware}")"
  overlay="$(overlay_path "${domain}")"
  [[ "${DRY_RUN}" == 1 || -f "${base}" ]] || die "no base disk ${base}: make-vm.sh base ${id}${firmware:+ --uefi}"
  [[ "${DRY_RUN}" == 1 || ! -e "${overlay}" ]] || die "${overlay} exists: make-vm.sh delete ${name}"
  domain_exists "${domain}" && die "${domain} exists already"
  check_memory "${domain}"
  check_alone "${domain}"
  local -a fw
  mapfile -t fw < <(firmware_args "${firmware}")
  act qemu-img create -f qcow2 -F qcow2 -b "${base}" "${overlay}" "${VM_DISK_GB}G"
  act virt-install --connect "${VIRSH_URI}" --name "${domain}" --memory "${VM_MEMORY_MB}" --vcpus "${VM_CPUS}" \
    --cpu host-passthrough --os-variant ubuntu24.04 "${fw[@]}" \
    --disk "path=${overlay},format=qcow2,bus=virtio" --import \
    --network network=default,model=virtio --graphics spice \
    --channel unix,target.type=virtio,target.name=org.qemu.guest_agent.0 --noautoconsole
  # A machine of this name that existed before had another ssh host key.
  vm_dev "${domain}" "${USER_NAME}" forget-host-key
  if [[ "${firmware}" == uefi ]]; then
    # libvirt takes no snapshot with memory of a domain with UEFI variables; such a machine is made anew instead.
    echo "[OK] ${domain} (UEFI, no snapshot: make-vm.sh delete ${name} && make-vm.sh create ${name} ${id} --uefi)"
    return 0
  fi
  vm_common "${domain}" "${USER_NAME}" vm_wait_ssh 600 || die "${domain} did not answer on ssh within 10 minutes"
  # ssh answers before the desktop is there; the snapshot is of a machine somebody sits at.
  act sleep "${BOOT_WAIT}"
  act virsh -c "${VIRSH_URI}" snapshot-create-as "${domain}" clean --description "fresh ${id} from base-${id}" --atomic
  echo "[OK] ${domain} with snapshot clean"
}

cmd_list() {
  [[ "${DRY_RUN}" == 1 ]] && { act virsh -c "${VIRSH_URI}" list --all --name; return 0; }
  local d
  while IFS= read -r d; do
    [[ "${d}" == "${PREFIX}"* ]] && printf '%s\t%s\n' "${d}" "$(state_of "${d}")"
  done < <(virsh_ list --all --name)
  return 0
}

cmd_start() {
  local domain
  domain="$(domain_of "${1:-}")"
  [[ "$(state_of "${domain}")" == running ]] && { echo "${domain} runs already"; return 0; }
  need_dir
  take_lock "${domain}"
  check_memory "${domain}"
  check_alone "${domain}"
  act virsh -c "${VIRSH_URI}" start "${domain}"
}

cmd_stop() {
  local domain
  domain="$(domain_of "${1:-}")"
  act virsh -c "${VIRSH_URI}" shutdown "${domain}"
}

cmd_destroy() {
  local domain
  domain="$(domain_of "${1:-}")"
  act virsh -c "${VIRSH_URI}" destroy "${domain}"
}

cmd_snapshot() {
  local domain snap="${2:-}"
  domain="$(domain_of "${1:-}")"
  plain_name "${snap}" || die "usage: make-vm.sh snapshot NAME SNAP (a plain name)"
  act virsh -c "${VIRSH_URI}" snapshot-create-as "${domain}" "${snap}" --atomic
}

cmd_reset() {
  local domain snap="${2:-clean}"
  domain="$(domain_of "${1:-}")"
  plain_name "${snap}" || die "not a snapshot name: ${snap}"
  need_dir
  take_lock "${domain}"
  check_memory "${domain}"
  check_alone "${domain}"
  act virsh -c "${VIRSH_URI}" snapshot-revert "${domain}" --snapshotname "${snap}" --running
  # The machine wakes up at the time of the snapshot, and apt refuses repositories "from the future": the host's time.
  # The 1 leaves caramos-ota's timers alone, which a conversion has to live with; VM_KEEP_OTA_TIMER=0 stops them, for a
  # machine that has CaramOS already.
  local user
  user="$(user_of "${domain}")"
  vm_common "${domain}" "${user}" vm_wait_ssh 300 || die "${domain} is back at ${snap} but did not answer on ssh within 5 minutes; its clock is still the snapshot's"
  vm_common "${domain}" "${user}" vm_run after-revert.sh "$(date -u +%s)" "${VM_KEEP_OTA_TIMER:-1}" || die "${domain} is back at ${snap}, but its clock could not be set"
}

cmd_delete() {
  local domain
  domain="$(domain_of "${1:-}")"
  need_dir
  take_lock "${domain}"
  # A create that failed early leaves a disk without a domain.
  if [[ "${DRY_RUN}" == 1 ]] || domain_exists "${domain}"; then
    [[ "$(state_of "${domain}")" == "shut off" ]] || act virsh -c "${VIRSH_URI}" destroy "${domain}"
    act virsh -c "${VIRSH_URI}" undefine "${domain}" --snapshots-metadata --nvram
  fi
  # Only the overlay of this machine; base-*.qcow2 are never removed here.
  act rm -f -- "$(overlay_path "${domain}")"
}

cmd_push() {
  local domain stage
  domain="$(domain_of "${1:-}")"
  if [[ "${DRY_RUN}" == 1 ]]; then
    stage="<temporary folder>"
  else
    # Refused before the folder is made, or it would stay.
    on_this_computer "${domain}" "$(user_of "${domain}")"
    stage="$(mktemp -d)"
    cp -- "${SCRIPT_DIR}"/*.sh "${SCRIPT_DIR}"/*.py "${SCRIPT_DIR}/../qa_golden.py" "${stage}/"
  fi
  vm_common "${domain}" "$(user_of "${domain}")" vm_push "${stage}" caramconv --delete
  [[ "${DRY_RUN}" == 1 ]] || rm -rf -- "${stage}"
}

cmd_run() {
  local domain
  domain="$(domain_of "${1:-}")"
  shift
  (($# > 0)) || die "usage: make-vm.sh run NAME [--gui] SCRIPT [ARGS]"
  vm_dev "${domain}" "$(user_of "${domain}")" run "$@"
}

cmd_seed() {
  local domain
  domain="$(domain_of "${1:-}")"
  shift
  vm_dev "${domain}" "${USER_NAME}" run "${SCRIPT_DIR}/guest.sh" seed "$@"
}

cmd_drive() {
  local domain
  domain="$(domain_of "${1:-}")"
  shift
  if [[ "${1:-}" == --as ]]; then
    [[ "${2:-}" =~ ^[a-z][a-z0-9]*$ ]] || die "usage: make-vm.sh drive NAME --as ACCOUNT ARGS..."
    # Not --gui: that would look for the session of the account that ssh uses, which is not the one logged in.
    vm_dev "${domain}" "$(user_of "${domain}")" run "${SCRIPT_DIR}/guest.sh" drive "$@"
    return 0
  fi
  vm_dev "${domain}" "$(user_of "${domain}")" run --gui "${SCRIPT_DIR}/guest.sh" drive "$@"
}

cmd_depends() {
  local domain
  domain="$(domain_of "${1:-}")"
  local listing
  if [[ "${DRY_RUN}" == 1 ]]; then
    vm_dev "${domain}" "$(user_of "${domain}")" run "${SCRIPT_DIR}/guest.sh" packages
    return 0
  fi
  listing="$(mktemp)"
  vm_dev "${domain}" "$(user_of "${domain}")" run "${SCRIPT_DIR}/guest.sh" packages >"${listing}"
  local rc=0
  python3 -I "${SCRIPT_DIR}/drive.py" depends "${REPO_DIR}/packages/caramos-convert/debian/control" "${listing}" || rc=$?
  rm -f -- "${listing}"
  return "${rc}"
}

cmd_shot() {
  local domain
  domain="$(domain_of "${1:-}")"
  [[ -n "${2:-}" ]] || die "usage: make-vm.sh shot NAME FILE.png"
  vm_dev "${domain}" "${USER_NAME}" shot "$2"
}

cmd_ip() {
  local domain
  domain="$(domain_of "${1:-}")"
  vm_dev "${domain}" "${USER_NAME}" ip
}

main() {
  if [[ "${1:-}" == --dry-run ]]; then
    DRY_RUN=1
    shift
  fi
  # A libvirt of another computer would be qemu+ssh://user@host/system.
  [[ "${VIRSH_URI}" =~ ^(qemu|test):///[A-Za-z]+$ ]] || die "VIRSH_URI is not this computer's libvirt: ${VIRSH_URI}"
  local command="${1:-help}"
  shift || true
  case "${command}" in
    isos) cmd_isos ;;
    fetch) cmd_fetch "$@" ;;
    base) cmd_base "$@" ;;
    delete-iso) cmd_delete_iso "$@" ;;
    create) cmd_create "$@" ;;
    list) cmd_list ;;
    start) cmd_start "$@" ;;
    stop) cmd_stop "$@" ;;
    destroy) cmd_destroy "$@" ;;
    snapshot) cmd_snapshot "$@" ;;
    reset) cmd_reset "$@" ;;
    delete) cmd_delete "$@" ;;
    push) cmd_push "$@" ;;
    run) cmd_run "$@" ;;
    seed) cmd_seed "$@" ;;
    drive) cmd_drive "$@" ;;
    depends) cmd_depends "$@" ;;
    shot) cmd_shot "$@" ;;
    ip) cmd_ip "$@" ;;
    help | -h | --help) usage ;;
    *) usage >&2; exit 2 ;;
  esac
}

main "$@"
