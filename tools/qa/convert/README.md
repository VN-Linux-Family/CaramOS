# Mint machines for the conversion runs

The tools of plan-phase-3.md Task 10: Linux Mint machines (qa.md 2.3) on which `caramos-convert` is opened the way a
person opens it. Tasks 11 and 12 run on them. Nothing here is product code, and nothing here goes to a person's
computer.

| File | What it does | Where it runs |
| --- | --- | --- |
| `make-vm.sh` | ISOs (pinned sha256), base disks, the `caramconv-*` machines, snapshots; `--dry-run` prints what it would do | host |
| `preseed.cfg` | ubiquity's answers for the unattended install of `make-vm.sh base` | in the live session |
| `guest.sh` | the steps `make-vm.sh` runs inside a machine (mark, seed, drive, package list) | in the machine |
| `seed-person.sh` | qa.md 2.4's "đã chỉnh" for Mint, a PPA, a Flatpak, a second account, documents; `--input-method` | in the machine, root |
| `drive.py` | opens the `.deb` with the machine's own program by AT-SPI and takes pictures; `depends` | in the machine's session; `depends` on the host |
| `serve.py` | the test page, a made-up package `caramconv-late-unit`, the sources for a test machine | host, VM network only (answers to its addresses only) |
| `sums/` | Mint's `sha256sum.txt` and `.gpg` of every release used, as Mint published them | — |

Tests: `python3 -m unittest discover -s tools/qa/tests -t tools/qa -p test_convert_tools.py` (part of the `qa-tools`
job; no machine, no network).

## Rules that hold for every run

- **Only `caramconv-*`.** `make-vm.sh` turns a name into `caramconv-<name>` and refuses anything else
  (`test_only_own_domains`). Never use `virsh` by hand on another domain, not `caram2a`, not another session's VM.
- **One at a time.** `make-vm.sh start`, `reset`, `create` and `base` refuse while another `caramconv-*` runs, or when
  the host has less than 5 GiB of memory available besides (`CARAMCONV_MIN_AVAILABLE_MB`). A host with room for more
  says so with `CARAMCONV_MAX_RUNNING=2`. Take the VM lock of
  `parallel-rules.md` rule 6 before you start one and remove it when you stop it.
- **The disk.** `CARAMCONV_DIR` holds `iso/` and `disks/`. It has no default: the controller names the place before the
  first download. About 30 GB of ISOs pass through it, one at a time, each removed when its base disk is made; the base
  disks stay (13 to 14 GB each), the overlays grow with each run. libvirt (`qemu:///system`) must be able to read the
  folder: `namei -m "$CARAMCONV_DIR/disks"` shows `x` for others on every folder above it.
- **Two runs at once** are kept apart by locks in `CARAMCONV_DIR` (`.lock-…`): one `make-vm.sh` at a time per machine
  and per download, and a machine that one of them works on counts as running, also while it is off between two steps.
  So `start`, `reset`, `create`, `base`, `fetch` and `delete` need `CARAMCONV_DIR`, the same absolute path for everyone.
- **Only this computer's machines.** `REMOTE_HOST` and `vm.local.env` of `vm-dev.sh` do not reach these tools: the
  address is the one that libvirt has for the machine. When it is not on this computer's `virbr…` bridge, or when
  `VIRSH_URI` is another computer's libvirt, they refuse. When you call `vm-dev.sh` by hand, put `REMOTE_HOST=` in front.
- Commands inside a machine go through script files (`make-vm.sh run`, `seed`, `drive`), never through an ssh command
  line (`packages/caramos-ota/VM_DEV_WORKFLOW.md`).
- The machines' test account is `caram` / `caram123`, logged in automatically. It exists only in these machines.

## The ISOs

`make-vm.sh isos` lists them. Each line pins the sha256 of Mint's `sha256sum.txt` for that release, and
`tests/test_convert_tools.py` (`test_every_iso_is_pinned`) checks each pin against the copy in `sums/`, whose signature
it checks with Mint's ISO key (`../keys/linuxmint-iso.gpg`, fingerprint
`27DE B156 44C6 B3CF 3BD7 D291 300F 846B A25B AE09`, as Mint's installation guide publishes it; `../keys/README.md`).

| id | ISO | qa.md 2.3 | install |
| --- | --- | --- | --- |
| `m220c`, `m220x` | Mint 22 Cinnamon, Xfce | QA-M220-C | preseed |
| `m221c`, `m221x` | Mint 22.1 Cinnamon, Xfce | QA-M221-X | preseed |
| `m222c`, `m222x` | Mint 22.2 Cinnamon, Xfce | QA-M222-C | preseed |
| `m223c`, `m223x` | Mint 22.3 Cinnamon, Xfce | QA-M223-C, QA-M223-X, QA-M223-UEFI | preseed |
| `m223mate` | Mint 22.3 MATE | QA-M223-MATE (refused) | preseed |
| `m213c` | Mint 21.3 Cinnamon | QA-M21 (refused) | preseed |
| `m27c` | Mint 27 Cinnamon | QA-M27-C (refused) | live |
| `lmde7` | LMDE 7 | QA-LMDE (refused) | live |

"live": no unattended install is known for LMDE's installer nor for Mint 27's, so those machines run the ISO's live
session. It has the same `/etc/linuxmint/info`, the same program that opens a `.deb` and the same dpkg, which is all a
refusal needs (Task 12 step 1). `make-vm.sh base lmde7` is the whole of it, no `create`: the machine is
`caramconv-base-lmde7`, the commands take `base-lmde7` as its name and use the live account (`mint`). Its snapshot
`clean` holds the running live session, so go back with `reset base-lmde7`, never with `stop` and `start` (libvirt takes
the ISO out after the first start). Keep the ISO until the machine is deleted, then remove `disks/base-lmde7.qcow2` too.

When Mint publishes a new ISO: download its `sha256sum.txt` and `sha256sum.txt.gpg` into `sums/<release>/`, check them
with `gpgv` and `../keys/linuxmint-iso.gpg` in a new empty `GNUPGHOME`, add the line to `ISOS` in `make-vm.sh`.

## First run, in this order

Run from step 1 to 9 on 23/12/2026 for `m223c`, `m223x` and `m220c`, without a hand on the machines, but for the
download by hand in step 8, which nobody has done yet.
`make-vm.sh --dry-run <command>` prints every step of a command without doing it.

1. **The place on the disk.** Ask the controller; then `export CARAMCONV_DIR=/that/folder`. Check: at least 45 GB free
   (`df -h "$CARAMCONV_DIR"`), readable by libvirt (see above), `virsh -c qemu:///system net-info default` says active,
   `virt-install --version` works, the host has an ssh key (`~/.ssh/id_ed25519.pub`).
2. **The ISO.** `tools/qa/convert/make-vm.sh fetch m223c` (3.1 GB; the download is removed when its sha256 differs; another
   mirror: `CARAMCONV_MIRROR=https://…/linuxmint`).
3. **The base disk.** `make-vm.sh base m223c` (16 to 19 minutes on the i9, two at a time). It makes `disks/base-m223c.qcow2` (30 GB, thin) with
   a domain `caramconv-base-m223c`, boots the ISO, types the host's ssh key into the live session (vm-dev.sh
   `bootstrap`: the desktop must be there; keep the VM window closed), installs with `preseed.cfg`, then in the
   installed system again the key, passwordless sudo and the guest agent (`setup`), writes `/etc/caramconv-machine`,
   shuts down, removes the domain and makes the disk read-only. The disk is `base-m223c.qcow2.part` until all of that is
   done, so `create` never takes half an install. If a step fails, look at the screen
   (`virt-viewer -c qemu:///system caramconv-base-m223c`), then `make-vm.sh delete base-m223c` and start again.
   - Nothing tells the host when the desktop is there, so each `bootstrap` (and the snapshot of `create`) waits
     180 seconds after the start; `bootstrap` tries twice. On a slow disk: `CARAMCONV_BOOT_WAIT=300`; on the i9 the
     desktop is there after 30 to 60 seconds and 75 is enough.
   - Mint's first start shows the Welcome window over the desktop. The bootstrap opens a terminal with Ctrl+Alt+T,
     which works above it; if the key does not arrive, close the Welcome window in the viewer and run the step again with
     `REMOTE_HOST= REMOTE_PORT=22 VM_DOMAIN=caramconv-base-m223c REMOTE_USER=caram VM_SUDO_PROMPT=1 packages/caramos-ota/tools/vm-dev.sh bootstrap`.
   - On the first ISO of each release, write down how long it took and the size of the base disk in the report.
4. **The ISO goes.** `make-vm.sh delete-iso m223c`.
5. **The machine.** `make-vm.sh create m223c m223c`: `caramconv-m223c`, an overlay on the base disk, 4 GB, 2 CPUs,
   started, snapshot `clean`. More machines of the same release are more overlays (`create m223c-lotus m223c`), made in
   a few minutes, nearly all of it waiting for the desktop. qa.md 2.3 wants M220-C, M221-X and M222-C fully updated: `make-vm.sh run NAME SCRIPT` with a script that
   holds `sudo -n mintupdate-cli upgrade -y`, restart, then `make-vm.sh snapshot NAME updated`. Keep `clean` as well.
6. **What the machine has.** `make-vm.sh push m223c` (copies this folder and `qa_golden.py` to `~/caramconv`), then
   `make-vm.sh depends m223c`: every `Pre-Depends` of `caramos-convert` (Task 1) that the machine does not have. On the
   first machine of each release; a missing package goes to Task 1's owner. On 23/12/2026 nothing was missing on 22 to
   22.3, Cinnamon and Xfce (22.1 and 22.2: read from the package lists of their ISOs).
7. **The page.** Build Task 1's package (`make -C packages/caramos-convert deb`, `build/*.deb`), then
   `python3 tools/qa/convert/serve.py build "$CARAMCONV_DIR/page" --deb packages/caramos-convert/build/caramos-convert_1.0.0_all.deb --host 192.168.122.1`
   and, in a terminal of its own, `python3 tools/qa/convert/serve.py serve "$CARAMCONV_DIR/page"`. It serves on
   `virbr0`'s address and answers only to addresses of that network. Every machine on this libvirt network can read it,
   also one that is not a `caramconv-*`; other computers cannot.
8. **Open the package.** `make-vm.sh drive m223c open-deb http://192.168.122.1:8471/caramos-convert_1.0.0_all.deb
   --out /home/caram/shots --test-password` (the test account's password is typed only on a machine with
   `/etc/caramconv-machine`).
   drive.py downloads the file into `~/Downloads`, opens it with the machine's program, clicks the install button,
   types the password and takes a picture of each page until the end, never opening "details". Copy the pictures back
   with `make-vm.sh run m223c` and a script that tars them to stdout, as `tools/qa/README.md` does for captures.
   `pages.json` has the pages, how it ended and what dpkg says about the package before and after (`dpkg_before`,
   `dpkg_after`): a refusal and a success both end with `end`. "no window of …" means that AT-SPI does not show the
   program under the name that drive.py knows; the names it shows are in `applications`.
   - **By hand, once per edition:** drive.py fetches the file itself, into `~/Downloads`. A person opens
     `http://192.168.122.1:8471/` in the machine's Firefox, clicks the link and opens the file from Firefox's list; on a
     Vietnamese machine it lands in "Tải về". Do that in the viewer and keep the pictures.
   Mint 22 opens the package with gdebi, 22.1 to 22.3 with Captain (22.1's ISO has Captain already). Both work through
   aptkit: the same password window, the same progress window, the same error window. Captain ends on a page of its
   own, gdebi on its first page with "Reinstall Package".
   - **The refusal as a person sees it** (a machine whose `/etc/linuxmint/info` says MATE; `reset` afterwards). The
     window of Captain and of gdebi says only "Hoạt động gói thất bại. Việc cài đặt hoặc gỡ bỏ một gói phần mềm đã thất
     bại.": the preinst's words are behind "Chi tiết". What a person reads is the preinst's notification, which leaves
     the screen after about five seconds. After the error window is closed, gdebi can be used again; Captain's window
     stays grey, its Close too.
     (Ubuntu's own gdebi in a container opened its terminal by itself and showed them; Mint's does not.)
9. **Back to clean.** `make-vm.sh reset m223c clean` (waits for ssh and sets the clock, because apt refuses repositories
   "from the future"). `~/caramconv` is gone after it: `push` again before `drive` or `seed`. caramos-ota's own
   timers stay on, a conversion has to live with them; `VM_KEEP_OTA_TIMER=0 make-vm.sh reset …` stops them, for a machine
   that has CaramOS already. Or `make-vm.sh stop m223c` when you are done. Remove the VM lock.

## A person's machine (seed-person.sh)

For machines marked "đã chỉnh" (QA-M223-C) and for Task 11 run 8:

1. `make-vm.sh push m223c`, then `make-vm.sh seed m223c` (or `seed m223c --input-method`). It needs the network
   (Cinnamon Spices, the PPAs, Flathub) and refuses on any computer without `/etc/caramconv-machine`.
2. Log in once as `ban2` (and as `gobamboo`, `gounikey` with `--input-method`) at the login screen, password
   `caram123`, then log out: only a session makes the panel and settings files of a used account.
3. In `gounikey`'s session: `make-vm.sh drive m223c --as gounikey fcitx5-add-unikey --out /home/gounikey/shots` adds
   Unikey in Fcitx's own window. When it does not find the buttons there, add Unikey by hand in the viewer: the
   pictures say what it saw.
4. `make-vm.sh snapshot m223c seeded`. `/var/lib/caramconv/user-choices.txt` lists every value set;
   `sha256sum -c /var/lib/caramconv/documents.sha256` checks the documents after a run.

The CaramOS-only items of qa.md 2.4 (lunar calendar, CaramOS's clock plugin, Fcitx's order) have nothing to change on
a plain Mint and are left out. "gỡ VLC" removes VLC when the machine has it and Hypnotix otherwise (Mint 22 has no
VLC); it refuses when that would remove `mint-meta-*`.

## The test PPA and the late unit (Tasks 11 and 12)

- `serve.py build` writes `late-unit.sources` for the made-up repository with `caramconv-late-unit` (its postinst runs
  `systemctl start caramconv-late.service`, a unit ordered after `multi-user.target`; Task 12 step 2).
- With `--ppa-key KEY.asc` it also writes `test.sources`, CaramOS's test PPA with that key inline, which goes to
  `/etc/caramos-convert.d/test.sources` of a test machine (root's, mode 0644): the engine adds it to its private view
  (Task 2). Get the key the way `../keys/README.md` checks keys, in a new empty `GNUPGHOME` below your temporary
  folder: the fingerprint from Launchpad
  (`https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os-test`, field
  `signing_key_fingerprint`), the key from `keyserver.ubuntu.com` by that fingerprint, then
  `gpg --show-keys --with-colons` must give the same fingerprint; `gpg --armor --export` it into `KEY.asc`. Task 10
  needs neither: the first package opened is Task 1's own, which needs nothing from the PPA.

## Cuts, UEFI, removing

- `make-vm.sh destroy NAME` pulls the plug (Task 12 step 2).
- `--uefi` on `base` and `create` makes a machine with UEFI and Secure Boot (QA-M223-UEFI, Task 12 step 4). libvirt
  takes no snapshot with memory of such a machine, so it has no `clean`: `delete` and `create` it again, it is an
  overlay.
- `make-vm.sh delete NAME` removes the domain and its overlay, never a base disk.
