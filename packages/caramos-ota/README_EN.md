# CaramOS OTA

> **Package:** `caramos-ota`
>
> **Commands:** `caramos-ota`, `caramos-ota-notifier`, `caramos-ota-update`
>
> **Target OS:** CaramOS 1.x
>
> **PPA:** `ppa:vietnamlinuxfamily/caram-os`
>
> **Model:** schema 2 timestamp migrations + ledger

`caramos-ota` is the official OTA update system for CaramOS. It does not replace APT. It uses APT/PPA as the package transport layer, while CaramOS-specific system changes are coordinated through reviewed migrations.

> **Important:** The current model has no latest-release manifest. New migrations use timestamp IDs. Schema 2 manifests must not contain `release`, `version`, `from_version`, or `to_version`. The runner executes every unapplied timestamp migration in lexical order using the ledger.

---

## 1. Quick summary for contributors

1. `caramos-ota` is the orchestrator: checks OS/repository/state, writes state, and calls the updater.
2. `caramos-ota-notifier` is the desktop UI: reads state and calls `pkexec caramos-ota --upgrade --yes` after user confirmation.
3. `caramos-ota-update` is the migration runner: executes unapplied timestamp migrations in lexical order.
4. The ledger decides which migrations already ran; product version does not select new migrations.
5. Schema 2 manifests only hold UI/log metadata and contain no release/version/from/to fields.
6. Do not select new migrations by product version.
7. Legacy `v1_0_2..v1_0_12` migrations are compatibility-only and frozen.
8. Migrations use APT/PPA for package installation. Do not download `.deb` files manually.
9. The daily check (a systemd timer) brings caramos-ota itself and the other CaramOS packages up to date and prepares
   state; it runs no migration (section 2). After it, `caramos-ota-auto-update.service` installs the update when
   automatic updates are on (the default) and nothing stops it; migrations with `"unattended": "nobody-logged-in"` wait
   until nobody is logged in. What a migration changes on the screen of someone logged in can wait for that person's
   next login (`caramos_ota_update/deferred.py`), so the migration stays `"anytime"`. See `caramos_ota/auto_update.py` and `MIGRATIONS.md`. The same login step gives a user LightDM logs in
   automatically a default keyring without a password (`caramos_ota_update/autologin_keyring.py`), so that Zalo and
   Lark keep their sign-in.
10. Local `make compile`, `make validate`, and `make build` do not require `VERSION`. Only `make prepare-release VERSION=x.y.z` receives the product version.

---

## 2. Architecture

```text
caramos_ota_update/migrations/
  ├── v1_0_2 ... v1_0_12        # legacy compatibility, frozen
  └── YYYYMMDDHHMMSS_slug/      # schema 2 timestamp migration
      ├── manifest.json         # metadata, no release/version/from/to
      └── migration.py          # reviewed system changes

caramos-ota --check             # caramos-ota-check.timer: daily, and 10 to 20 minutes after each start
  ├── verify CaramOS identity
  ├── count this computer among those in use, once a day (caramos_ota/stats.py; off: /etc/caramos-ota/stats.conf STATS=no)
  ├── with the count: is the upgrade to CaramOS 2 open? While it is, look at what would stop it (caramos_ota/upgrade_look.py)
  ├── repair CaramOS packages that a power cut left half-installed (caramos_ota/unfinished.py)
  ├── verify PPA/keyring, apt-get update
  ├── ask the rollout (caramos_ota/rollout.py); on "go", update caramos-ota and continue in the new version
  ├── update the other PPA packages, up to this release's list (caramos_ota/own_apps.py, ppa_packages.json)
  ├── inspect packaged migration metadata
  ├── compare timestamp IDs with ledger
  └── write /var/lib/caramos-ota/state.json

caramos-ota-notifier
  ├── read state.json
  ├── show GTK dialog when unapplied migrations exist
  └── pkexec caramos-ota --upgrade --yes

caramos-ota --upgrade
  └── caramos-ota-update
      ├── load ledger
      ├── sort unapplied timestamp IDs lexically
      ├── run each migration
      ├── record each successful ID in ledger
      └── update state/log
```

### The daily check, step by step

`caramos-ota --check` can always bring its own fix. That one rule explains the order:

1. **Repair.** After a power cut in the middle of an install, apt refuses everything until the half-installed packages
   are whole. The files are usually still in apt's cache, so this works offline too.
2. **Self-update.** caramos-ota updates before it does anything else with packages, and the rest of the check runs in the
   new version. A bug in any other module must not get in the way, so `cli.py` never imports `rollout`,
   `release_packages`, `machine` or `unfinished` at module level. Somebody who holds it (`apt-mark hold caramos-ota`)
   keeps it as it is: the check says so in one line and goes on, without an error.
3. **The other packages,** by the list of the caramos-ota that is now installed. On a metered connection, a low battery or
   a nearly full drive (`auto_update.conditions`) this step waits for the next check, and the log says
   `CaramOS packages wait: metered (…)`. A check or an update that a person started does not wait.

Switching automatic updates off does not stop the check. The switch only decides whether migrations install by
themselves.

### Staged rollout

We can release a CaramOS version to 5% of all computers, watch the reports, then go to 25% and to everyone. The percentage
is set on the CaramOS site's admin page (`/quan-tri`). On the computer's side, a hash of the machine-id and the network
card's address puts it in one of 100 groups, 0 to 99, for good. Cloned lab computers are spread over the groups like
any others, because their cards differ. A group below the percentage takes the release.

The computer asks "what is the percentage of 1.7.0.2?" and nothing more, then decides for itself. Its group is never
sent, logged or saved.

- **100**, which is also the answer for a release that has no percentage of its own: install. No other rule is looked at,
  so nothing broken on the computer can hold the release back.
- **1 to 99:** install if the group is below it, otherwise wait.
- **0:** the emergency stop. The computer remembers it, also when the site is silent afterwards.
- **No answer, or not a valid one:** the last answer for that release still counts. A computer that never had one waits.
  Fourteen days after the first failed request it installs anyway, unless the last answer was 0. Time spent switched off
  before that first failure is not counted.

A computer whose CaramOS packages are broken, and which only the new release can repair, skips the queue. A stop holds it
like any other.

The question comes up twice in a check: for caramos-ota's own update, and for the packages that belong to the installed
release. When the gate itself fails on a computer (no way to work out the group, for example), caramos-ota still updates
itself and the other packages wait. The one exception is a release at 0%, which holds caramos-ota too. On a full disk the
answer cannot be saved: caramos-ota still goes by the answer it just got, or updates at once when the site gave none, and the
other packages wait until there is room, unless the release is at 100%. Why it waits cannot be saved either, so `--status`
does not say it.
A damaged state file spoils a single question: the one about the packages, later in the same check, already has a new file
and is decided as usual.

`rollout.URL` holds the address, on the CaramOS site. If it were empty, nobody would be asked and every release would
install at once, so from 1.7.0 on a test keeps such a caramos-ota from being built.

A rollout only holds back caramos-ota's own path. `apt upgrade` in a terminal and Linux Mint's Update Manager install
whatever the PPA has.

To see why a computer is still on the old version, run `sudo caramos-ota --status` and look for
`Next version: … waits (rollout)`, or search `/var/log/caramos-ota/` for `Rollout <release>:`. The docstring of
`caramos_ota/rollout.py` has every rule in the order it applies.

### The package list of a release

A computer that has to wait still sees the next release's packages, because the PPA only keeps the newest version of
each. `caramos_ota/ppa_packages.json`, shipped inside caramos-ota, says which versions belong to the installed release:

- `release`: the CaramOS version the list was made for;
- `with_this_release`: the packages built from `caramos-desktop`. They follow the release number itself, whichever
  build of it the PPA has;
- `packages`: the version of every other package on the PPA;
- `may_remove`: an old package that may be removed, and the listed package whose update requires it.

The check updates packages that are **already installed**, never beyond the listed version. It leaves out held packages
and those the list does not name, and logs both. All updates go into one apt transaction, which is simulated first; if it
would remove something or pull in a PPA package beyond the list, each package is tried alone and the ones that do not fit
stay as they are.

`make prepare-release` writes the list for each release. Only `may_remove` is filled in by hand (section 7).

### rollout.json

`/var/lib/caramos-ota/rollout.json` is the computer's memory of the rollout:

```json
{
  "schema": 1,
  "self_update_unanswered_since": 1767776400,
  "releases": {
    "1.7.0.2": {"asked": 1767603600, "unanswered_since": 1766394000, "let_through": true},
    "1.7.0.3": {"asked": 1767776400, "percent": 5, "unanswered_since": 1767776400}
  },
  "waiting": {"release": "1.7.0.3", "reason": "rollout"}
}
```

| Key | Meaning |
|---|---|
| `percent` | the last valid answer for that release |
| `asked` | the last time the computer asked about it, answered or not |
| `unanswered_since` | the first request without an answer after the last valid one: the 14 days start here |
| `self_update_unanswered_since` | the same for caramos-ota's own update, counted across releases: with a new release every ten days, a count per release would never reach 14 |
| `let_through` | caramos-ota went ahead because the 14 days were over, so this release's packages follow without a count of their own |
| `waiting` | what the self-update waits for; `--status` and the daily count read it |

Do not delete the file on a user's computer, or the computer forgets a stop it has heard. A file that cannot be read is
renamed to `rollout.json.corrupt`, and the next question starts with an empty one.

### Trying it out

On a test computer, two environment variables decide which computer it plays:

- `CARAMOS_OTA_ROLLOUT_URL`: the address to ask instead of the CaramOS site;
- `CARAMOS_OTA_ROLLOUT_BUCKET`: its group, 0 to 99.

Set `CARAMOS_OTA_STATS_URL` as well. The check also reports to the daily count, and a test computer has no place in the
real numbers. After the count the check asks whether the upgrade to CaramOS 2 is open: `CARAMOS_OTA_OFFER_URL` keeps that
question from the real site too. `tests/fake_landing.py` answers at all three addresses. This puts a VM in group 4 while 1.7.0~test5 is at 5%:

```bash
echo '{"mode": "ok", "rows": {"1.7.0~test5": 5}}' > rows.json
python3 -I fake_landing.py --port 8017 --rows rows.json --log reports.jsonl &
sudo env CARAMOS_OTA_ROLLOUT_URL=http://127.0.0.1:8017/api/rollout \
         CARAMOS_OTA_STATS_URL=http://127.0.0.1:8017/api/active \
         CARAMOS_OTA_OFFER_URL=http://127.0.0.1:8017/api/upgrade-offer \
         CARAMOS_OTA_ROLLOUT_BUCKET=4 caramos-ota --check
```

Most of it needs no VM. `tests/test_engine_chain.py` runs whole checks through the real command line on a made-up
computer (`tests/engine_world.py`), with a model of apt and dpkg and a clock that tests can move: a rollout from 5% to
100%, a stop, a silent site, a school that comes back from the holidays, a power cut. A request to anywhere but the
made-up site fails the test.

---

## 3. Commands

| Command | Responsibility |
|---|---|
| `caramos-ota` | CLI/orchestrator. Checks update state and calls the updater during upgrade. |
| `caramos-ota-notifier` | Desktop notifier. It does not parse migration logic or run APT directly. |
| `caramos-ota-update` | Root-only runner. Executes unapplied migrations using the ledger. |

Common commands:

```bash
sudo caramos-ota --status
sudo caramos-ota --check
sudo caramos-ota --dry-run
sudo caramos-ota --upgrade
sudo caramos-ota --upgrade --yes
sudo caramos-ota --repair
sudo caramos-ota --auto-update off   # or on (the default)
sudo caramos-ota --stats off         # do not count this computer among the CaramOS computers in use (on: the default)
sudo caramos-ota --upgrade-offer on  # be invited to CaramOS 2 among the first (off: the default; ask: is this computer invited?)
sudo caramos-ota-update --dry-run
sudo caramos-ota-update
```

---

## 4. Migration metadata

### 4.1 Layout

```text
usr/lib/python3/dist-packages/caramos_ota_update/migrations/
├── v1_0_2/ ... v1_0_12/      # legacy compatibility, frozen
└── 20260806120000_example/
    ├── manifest.json         # schema 2 metadata
    └── migration.py          # apply logic
```

### 4.2 Schema 2 manifest

```json
{
  "schema": 2,
  "title": "CaramOS update available",
  "summary": "This update applies reviewed system changes.",
  "severity": "normal",
  "release_notes_vi": [
    "Cập nhật cấu hình desktop."
  ],
  "release_notes_en": [
    "Update desktop configuration."
  ]
}
```

Rules:

- Schema 2 manifests do not contain `release`, `version`, `from_version`, or `to_version`.
- Metadata is packaged locally; runtime must not fetch control JSON from the network.
- The manifest must not contain commands, inline shell scripts, package install plans, or direct `.deb` URLs.
- Real logic lives in reviewed Python/shell migration code.
- Do not execute shell/commands from JSON metadata.
- Breaking schema changes require a bridge updater rollout.

### 4.3 Legacy migrations

`v1_0_2..v1_0_12` is the compatibility layer for the old model.

- Do not use `vX_Y_Z` as the template for new migrations.
- Do not add `v1_0_13` or any new legacy-version migration.
- Do not edit legacy migrations unless a required migration-fix exists.
- New migrations must use timestamp IDs and schema 2 manifests.

### 4.4 The move to packages

`20270105100000_hand_over_to_packages` installs the packages of `caramos-desktop` on a CaramOS 1.x computer. From then on
they carry the configuration, and migrations that a package replaces no longer run there.

- `caramos_ota/handover.py` decides whether the computer can move now, and names what it waits for.
- `caramos_ota/handover_download.py` fetches the packages ahead of time, while there is a network.
- `caramos_ota_update/handover_step.py` installs them, removes old files and writes the done marker.

`HANDOVER_RELEASE` names the release whose rollout percentage applies. `MIGRATIONS.md` (in Vietnamese) says when that
number changes.

---

## 5. Migration runner and ledger

The runner must:

- discover timestamp migration directories;
- sort by lexical ID;
- skip IDs already present in the ledger;
- keep dry-run read-only and never write the ledger during dry-run;
- write state/log before and after each migration;
- record an ID in the ledger only after successful completion;
- stop immediately on failure;
- resume from the first unapplied timestamp on the next run.

State file:

```text
/var/lib/caramos-ota/state.json
```

Log files:

```text
/var/log/caramos-ota/YYYY-MM-DD.log
```

Suggested state shape:

```json
{
  "last_check": "2026-08-06T16:00:00+07:00",
  "available_update": {
    "detected_at": "2026-08-06T16:00:00+07:00",
    "pending_migrations": [
      "20260806120000_example"
    ]
  },
  "transaction": {
    "status": "failed",
    "current_migration": "20260806120000_example",
    "log": "/var/log/caramos-ota/2026-08-06.log"
  }
}
```

---

## 6. Local build and test

Local build/validate does not need product version:

```bash
cd packages/caramos-ota
make compile
make validate
make build
```

Inspect package:

```bash
cd packages/caramos-ota
make inspect
```

Required package contents:

```text
/usr/bin/caramos-ota
/usr/bin/caramos-ota-notifier
/usr/bin/caramos-ota-update
/usr/lib/python3/dist-packages/caramos_ota/
/usr/lib/python3/dist-packages/caramos_ota_notifier/
/usr/lib/python3/dist-packages/caramos_ota_update/
/usr/lib/python3/dist-packages/caramos_ota_update/migrations/
```

Quick VM test (one-time VM setup in [VM_DEV_WORKFLOW.md](VM_DEV_WORKFLOW.md), Vietnamese):

```bash
cd packages/caramos-ota
make vm-reset        # revert the VM to its clean snapshot (~20 s)
make ship            # build the .deb, install it in the VM, prepare state
make test            # CLI migration E2E
make test-notifier   # open the Update Center in the VM desktop
make vm-logs         # pull state/logs/journal into dist-testkit/vm-logs/
make vm-shot         # screenshot the VM into dist-testkit/vm-shots/
```

Fast loop while editing Python/applet code, without building a `.deb`: `make vm-reset sync`.
`make vm-e2e` runs `vm-reset → ship → test → vm-logs` in one go.

Expected behavior:

- Non-CaramOS systems fail closed.
- `--check` runs no migration and installs no new CaramOS package. It does update caramos-ota and the CaramOS PPA packages that are already installed.
- `--dry-run` does not mutate the system and does not write the ledger.
- The updater prints timestamp migrations it will run.
- Migration failures fail closed and never guess a target.

---

## 7. OTA release workflow

1. Create a new timestamp migration directory, for example `YYYYMMDDHHMMSS_slug/`.
2. Add a schema 2 `manifest.json` with no `release`, `version`, `from_version`, or `to_version`.
3. Add reviewed migration logic.
4. Run local compile/validate/build without `VERSION`.
5. Test the ledger flow in a VM.
6. The maintainer chooses product version at release time.
7. Stamp the number on the change's own branch, then follow the 12 steps of `docs/release-process.md` (in Vietnamese):

```bash
make -C packages/caramos-ota prepare-release VERSION=x.y.z
make upload-test N=<n>             # at the top of the repository, once the pull request is merged: the test PPA
make tag-release VERSION=x.y.z     # the tag, when the project owner says so
make upload-release VERSION=x.y.z  # from the tag's commit: the main PPA
```

8. Before the tag, check the test build from the test PPA on a VM. Nothing is checked on a VM after the main PPA: the
   same source was checked before.

`make release` at the top of the repository stamps the version into the tree and builds an ISO on this computer; it
uploads nothing. `make upload` in this folder sends caramos-ota alone; a release uses `make upload-release`, which sends
the whole set in order.

Product version only appears in the release command and published artifacts. Do not hardcode product version into schema 2 migrations or local validation.

Three things a release can get wrong:

- **A package uploaded on its own reaches nobody through the daily check.** A new fcitx5 or Veyon on the PPA waits for the
  next caramos-ota, whose list names the new version ([packages/README.md](../README.md), section 9, in Vietnamese).
- **The second name in a `may_remove` entry has to be a listed package that computers already have,** the one whose update
  needs the old package gone. If it names a new dependency, the removal is never allowed and the update waits for good.
- **The PPA's display name on Launchpad must never change.** apt has it on record, and `apt-get update` fails on every
  computer until someone accepts the new name by hand. caramos-ota accepts it by itself from 1.7.0 on. Older versions
  cannot, and they cannot receive a fix either. If it has happened, put the old name back.

---

## 8. Repair and rollback

### Repair

```bash
sudo caramos-ota --repair
```

Runs the two commands below. When something is still not completely installed, it fetches the lists of software and goes
on as `--check` does, for caramos-ota itself too. What stays is named, and the exit code is 5. While another program
installs software it stops with 10: run it again when that one has finished:

```bash
dpkg --configure -a
apt-get --fix-broken install --yes
```

### Rollback

Rollback should not promise too much in v1. Migrations can edit config, install/remove packages, or change state. Prefer:

- clear transaction logs;
- APT/dpkg repair;
- resume from the last successful migration according to the ledger;
- manual support when a migration fails.

If true rollback is required, each migration needs its own tested `rollback(context)`.

---

## 9. Security / safety rules

- Do not execute shell from JSON metadata.
- Avoid `shell=True` unless required.
- Do not download `.deb` files manually from the Internet.
- Do not auto-add PPAs.
- The daily check only touches what is already on the computer: caramos-ota, the App Center, the CaramOS PPA packages, the sets of CaramOS Looks, a Zalo update that was waiting and a half-installed WPS Office. Migrations run by themselves only through `caramos-ota-auto-update.service`, when automatic updates are on.
- Background system updates (`caramos_ota/system_update.py`, `caramos-ota-system-update.timer`, once a day): only with the "Install system fixes automatically" switch on (`SYSTEM_UPDATES` in `/etc/caramos-ota/auto-update.conf`, on by default), on mains power and on a connection that is not metered. Security runs and the rest take turns, at most 150 packages a run. Never: removing packages (`--no-remove`), replacing configuration (`--force-confold`), touching caramos-ota, caramos-app-center, any other package from the CaramOS PPA (the daily check updates those), the NVIDIA driver or held packages. An Ubuntu upgrade that cannot go in unless a held package or an installed CaramOS PPA package changes too waits, and the log names that package. The kernel goes with the prebuilt NVIDIA modules; with `nvidia-dkms` and no modules for the new kernel, the old kernel stays. Other drivers that the computer builds itself (DKMS: VirtualBox, DisplayLink, Realtek Wi-Fi...) are first tried with the new kernel (`caramos_ota/dkms_trial.py`): when one does not build, the kernel waits, the other packages go in, and the Update Center names the driver. A computer that such a kernel has left stuck already (`dpkg` unfinished, `apt` always failing) is freed in the same run (`caramos_ota/old_kernel.py`): the new kernel is finished without that driver, the computer goes on starting the kernel it runs, no driver is removed; once the driver works with the new kernel, the computer moves to it. A start entry that the person chose in GRUB stands. A new version of such a driver's own package is tried with the kernels that are here first, and waits while it does not build. After three months of waiting each user is told once that this kernel gets no security fixes. When Driver Check installs NVIDIA's ready-made modules, a kernel that would come along is tried in the same way; when another driver does not build for it, NVIDIA's is built for the running kernel instead. A driver that Driver Check installs and that does not build is removed again. The kernel also waits while `/boot` has no room for it; without room on the system disk nothing is installed that time. After a kernel, only a restart notice; never an automatic restart.
- Log every migration step.
- Keep migrations rerunnable as much as possible.
- Package installation must go through APT/PPA.
- Write a ledger entry only after the migration succeeded, or when this computer does not need it (`desktops`, `superseded_by_package`).

---

## 10. Contributor checklist

- [ ] `/usr/bin/*` entrypoints are thin wrappers.
- [ ] New migration uses a lexical timestamp ID.
- [ ] Schema 2 manifest has no `release`, `version`, `from_version`, or `to_version`.
- [ ] The manifest has `superseded_by_package`: the `caramos-desktop` package with the same change, or `null` (see `MIGRATIONS.md`).
- [ ] Do not add product-version-based migration selection.
- [ ] Legacy `v1_0_2..v1_0_12` remains untouched unless a required migration-fix exists.
- [ ] Migration supports dry-run or uses a dry-run-aware context.
- [ ] Migration is idempotent or has explicit guards.
- [ ] `make compile` passes.
- [ ] `make validate` passes.
- [ ] `make build` passes.
- [ ] The `.deb` contains CLI, notifier, updater, and migrations.
- [ ] Local VM install passes.
- [ ] `caramos-ota --check` runs no migration, installs no new CaramOS package and takes no package beyond the release's list.
- [ ] `caramos-ota-update --dry-run` does not mutate the system.
- [ ] Migration failure fails closed and never guesses a target.
- [ ] Real release uses `make prepare-release VERSION=x.y.z`, and `make upload-release VERSION=x.y.z` at the top of the repository, from the tag's commit.

---

## 11. Summary

```text
caramos-ota
  = check + state + updater call

caramos-ota-notifier
  = desktop UI

caramos-ota-update
  = timestamp migration runner

schema 2 manifest
  = UI/log metadata, no release/version/from/to

ledger
  = source of truth for applied migrations

PPA/APT
  = package transport
```

To ship a new OTA, add a schema 2 timestamp migration, test local/VM without passing a version, then let the maintainer run `make prepare-release VERSION=x.y.z` for the product release.
