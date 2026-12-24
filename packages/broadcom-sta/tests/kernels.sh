#!/bin/bash
# The Broadcom driver on CaramOS 2.x, in a container of Ubuntu 26.04 as root (`make test`):
#  1. broadcom-sta-dkms from /debs installs beside dkms and the real headers of each kernel of $KERNELS, and DKMS builds
#     the module wl for each one;
#  2. the module's own aliases, and the Modaliases field of the package as apt sees it, match the four cards that
#     Ubuntu 26.04 has no other driver for (BCM4352, 4360, 43142, 43228), and do not match BCM43602 (brcmfmac);
#  3. UbuntuDrivers, which Driver Check asks (system_device_drivers), offers broadcom-sta-dkms for a BCM4360 of a
#     made-up /sys (its sys_path argument).
# Prints what Secure Boot would need: who signed the module (DKMS's own key, the MOK).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
: "${KERNELS:?the kernels, as in uname -r}"

step() { printf '\n== %s\n' "$*"; }

step "apt: dkms, the headers of ${KERNELS}, ubuntu-drivers"
apt-get update -qq
headers=()
for kernel in ${KERNELS}; do headers+=("linux-headers-${kernel}"); done
apt-get install -y -qq --no-install-recommends dkms build-essential kmod apt-utils ubuntu-drivers-common \
  "${headers[@]}" >/dev/null

step "a local archive with the package, as the PPA would be"
mkdir -p /srv/repo
cp /debs/*.deb /srv/repo/
(cd /srv/repo && apt-ftparchive packages . > Packages)
echo 'deb [trusted=yes] file:/srv/repo ./' > /etc/apt/sources.list.d/local.list
apt-get update -qq
apt-cache policy broadcom-sta-dkms | sed -n 1,4p
apt-get install -y -qq --no-install-recommends broadcom-sta-dkms >/dev/null
version=$(dpkg-query -W -f '${Version}' broadcom-sta-dkms)
module_version=${version%-*}
echo "installed broadcom-sta-dkms ${version}"

status=0
for kernel in ${KERNELS}; do
  step "dkms build for ${kernel}"
  if dkms install "broadcom-sta/${module_version}" -k "${kernel}" > "/tmp/dkms-${kernel}.log" 2>&1; then
    ko=$(find "/lib/modules/${kernel}/updates" -name 'wl.ko*' | head -1)
    echo "built: ${ko}"
    modinfo -F vermagic "${ko}"
    echo "signer: $(modinfo -F signer "${ko}" || true)"
    modinfo -F alias "${ko}" > "/tmp/aliases-${kernel}"
    echo "aliases: $(tr '\n' ' ' < "/tmp/aliases-${kernel}")"
  else
    echo "FAILED for ${kernel}:"; tail -30 "/var/lib/dkms/broadcom-sta/${module_version}/build/make.log" 2>/dev/null \
      || tail -30 "/tmp/dkms-${kernel}.log"
    status=1
  fi
done
dkms status

step "the cards against the module's aliases and the package's Modaliases"
apt-cache show broadcom-sta-dkms | sed -n 's/^Modaliases: //p' > /tmp/modaliases
test -s /tmp/modaliases || { echo "the package has no Modaliases field"; exit 1; }
python3 - /tmp/modaliases /tmp/aliases-* <<'EOF'
import fnmatch, re, sys
field = open(sys.argv[1]).read().strip()
patterns = [p.strip() for p in re.fullmatch(r"wl\((.*)\)", field).group(1).split(",")]
module = sorted({line.strip() for name in sys.argv[2:] for line in open(name) if line.strip()})
# The modalias the kernel shows in /sys for each card (vendor 14e4, network controller "other", 0280).
cards = {"BCM4352": "43B1", "BCM4360": "43A0", "BCM43142": "4365", "BCM43228": "4359", "BCM43602 (brcmfmac)": "43BA"}
bad = 0
for name, device in cards.items():
    alias = f"pci:v000014E4d0000{device}sv0000106Bsd00000117bc02sc80i00"
    # ubuntu-drivers compares without regard to case (its patterns are written either way).
    in_field = any(fnmatch.fnmatchcase(alias.lower(), p.lower()) for p in patterns)
    in_module = any(fnmatch.fnmatchcase(alias.lower(), p.lower()) for p in module)
    wanted = "brcmfmac" not in name
    print(f"{name:22} {alias}  Modaliases: {'yes' if in_field else 'no '}  module: {'yes' if in_module else 'no'}")
    if in_field != wanted or (wanted and not in_module):
        bad = 1
sys.exit(bad)
EOF

step "UbuntuDrivers, as Driver Check asks it, with a made-up BCM4360 (sys_path)"
sys=/tmp/fakesys/devices/pci0000:00/0000:00:1c.0/0000:02:00.0
mkdir -p "${sys}"
printf 'pci:v000014E4d000043A0sv0000106Bsd00000117bc02sc80i00\n' > "${sys}/modalias"
printf '0x14e4\n' > "${sys}/vendor"; printf '0x43a0\n' > "${sys}/device"; printf '0x028000\n' > "${sys}/class"
# With the whole archive in the lists, UbuntuDrivers reads every record (minutes in a container). The match is the
# same with the lists of the local archive alone.
mkdir -p /root/lists-aside
mv /etc/apt/sources.list.d/ubuntu.sources /root/lists-aside/
apt-get update -qq 2>/dev/null
timeout 600 python3 - <<'PY' | tee /tmp/ubuntu-drivers.txt || status=1
import apt_pkg
from UbuntuDrivers import detect
apt_pkg.init()
cache = apt_pkg.Cache(None)
for path, info in detect.system_device_drivers(cache, sys_path="/tmp/fakesys").items():
    print(path.split("/")[-1], info.get("modalias"), sorted(info.get("drivers", {})))
PY
grep -q "'broadcom-sta-dkms'" /tmp/ubuntu-drivers.txt || { echo "UbuntuDrivers does not offer it"; status=1; }

step "Secure Boot: what dkms signs with"
grep -hE '^(mok_signing_key|mok_certificate|sign_file)' /etc/dkms/framework.conf /etc/dkms/framework.conf.d/* 2>/dev/null || true
ls -l /var/lib/dkms/mok.* /var/lib/shim-signed/mok/ 2>/dev/null || true
exit "${status}"
