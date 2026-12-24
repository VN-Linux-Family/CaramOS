# CaramOS 1.7 packages, phase 4a: the caramos-ota engine: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Tóm tắt cho anh.** caramos-ota 1.7.0 là bản cuối cùng tới mọi máy cùng một lúc. Từ bản sau, mình cho 5% số máy cập nhật trước, ổn thì lên 25%, rồi 100%, và dừng được giữa chừng. Muốn vậy, phần máy móc bên trong bản 1.7.0 phải đúng ngay từ đầu. Kế hoạch này làm phần đó, gồm 15 việc:

- Trước khi tự cập nhật, máy hỏi trang CaramOS xem bản mới đang mở cho bao nhiêu phần trăm. Chưa tới lượt thì máy đợi, không báo gì cho người dùng.
- Trang CaramOS không trả lời, hay trả lời sai, thì máy cũng đợi, nhưng không quá 14 ngày, dù trong lúc đó mình ra thêm bao nhiêu bản. Riêng bản mà mình đã dừng thì máy đợi hẳn, tới khi có bản sửa. Còn nếu chính phần hỏi lượt trên máy bị hỏng, caramos-ota vẫn tự cập nhật được, để mình luôn gửi được bản sửa.
- Các gói khác của CaramOS (fcitx5, Veyon, plugin Xfce...) chỉ lên tới đúng số ghi trong bản caramos-ota đang cài. Cập nhật hệ thống chạy nền không còn đụng tới chúng.
- Migration có thêm kết quả "chờ": chưa làm được thì lần kiểm sau làm lại, không tính là lỗi.
- Đang nâng các gói CaramOS mà mất điện thì lần kiểm sau máy tự sửa lại cả bộ, kể cả khi chưa có mạng. Và dù các gói khác đang hỏng kiểu gì, caramos-ota vẫn tự lên bản mới được, để mình luôn gửi được bản sửa.
- Phòng máy nhân bản từ một ổ đĩa: mỗi máy có lượt riêng và được đếm riêng.

Mười hai việc làm được ngay, phần lớn chạy song song theo năm nhóm, không phải đợi các phần 2b tới 2e. Ba việc cuối là chạy thử cả chuỗi, chạy trên VM, và nối vào trang CaramOS thật. Lúc làm, tôi chỉ dùng một máy chủ giả. Nối vào trang thật là việc cuối cùng, chờ anh đồng ý.

Không việc nào tới máy người dùng: mọi thứ nằm trên nhánh `caramos-1.7-packages` tới khi phát hành 1.7.0. Các chỗ tôi đã tự chọn ghi ở mục "Cần anh quyết", anh không phải trả lời ngay.

**Goal:** caramos-ota on `caramos-1.7-packages` can phase, stop and report a CaramOS release (item 1 of phase 4a), and its runner knows "pending" and "superseded by package".

**Architecture:** One new stdlib module, `caramos_ota/rollout.py`, answers one question for one release: go or wait, and why. The self-update asks it before `apt-get install caramos-ota` and lets the update through when the gate itself is broken; the upgrades of the other PPA packages ask it too, and wait when it is broken. Which version of each PPA package belongs to a release is a JSON list inside caramos-ota. The runner gains a third outcome through one exception, `MigrationPending`, carried to the automatic update by exit code 11 and the transaction in `state.json`. Everything is tested against a fake landing server that lives in the package's tests.

**Tech Stack:** Python 3.12 stdlib (`urllib`, `hashlib`, `fcntl`, `unittest`), apt/dpkg command lines, python3-apt (only where `system_update_apt.py` uses it already), libvirt VMs for Task 13.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1.2, 4.1.3, 4.5, 4.8, 4.9, 4.10, section 5 (A8, A12, A13), section 6 "Phase 4a" item 1, 7, 8; `docs/caramos-1.7-packages/qa.md` 2.2, 3.3, 3.4, TC-OTA-05/06/07/10, TC-ROL-01..07, 09..17, TC-REP-01..05, TC-HO-04/05/12/19/30; `research/phase-2-notes.md` 12. The design and qa.md carry this plan's fixes, marked 22/12/2026 ("What this plan fixed in the design" below).

## Global Constraints

Copied from the spec or from the program's rules; binding for every task.

- **Percentage** (4.1.3): "The percentage belongs to a CaramOS release (`x.y.z.n`) and gates every CaramOS package of that release together." "100% means no check at all."
- **Fail open, only here** (4.1.3): "an error in the part of the gate that runs on the machine (computing the bucket, reading or writing the gate's state file) lets caramos-ota's self-update through at once (fail open). The other gated updates and the handover wait instead." Two exceptions: "when the server answers 0%, the self-update waits even if the bucket or the state file is broken"; and since Task 14, when the site has just answered 1 to 99 and only the writing fails, the self-update goes by that answer.
- **No usable answer** (4.1.3): "a network error, an HTTP status other than 200, or a body that cannot be read or does not have the expected form". It is never a reason to let an update through at once.
- **14 days** (4.1.3): a machine goes ahead without an answer "once 14 days have passed since the first request that got no usable answer after the last usable one". caramos-ota's self-update counts them "across releases", so a newer release never starts its count again. Only a release whose last answer was 0% waits longer: "until it hears another answer for that release, or another release comes".
- **The engine starts without its new modules** (review I3): nothing that `caramos_ota/cli.py` loads when it starts may import `rollout`, `release_packages`, `machine` or `unfinished` at module level; type names go under `TYPE_CHECKING`. A broken one of them must never stop the self-update that brings its fix.
- **caramos-ota can always update itself** (4.1.3, review C2 and C3): whatever state the other packages are in, those that caramos-ota itself depends on too, it must be able to install a newer caramos-ota. Every other repair can be sent afterwards; that one cannot. So the way in with dpkg alone uses none of the new modules, caramos-ota's `Depends` are frozen from 1.7.0, and a test cuts the `caramos-desktop` set at each of its five places, with the PPA at the same release and at the next one, against the real apt (Task 15). Only its turn in a rollout, a stop, or a hold on caramos-ota itself (`apt-mark hold`, review I10) keep it back.
- **Never sent** (A12): the bucket, `/etc/machine-id` and the MAC address leave the machine in no request, and are never written to a log or a state file (help requests attach the OTA log).
- **The list** (4.1.3): "The OTA path upgrades a PPA package only up to the version that the installed caramos-ota lists. It reads the list after caramos-ota has updated itself."
- **OTA path** (4.1.3): "it never installs a package that is not there, skips held packages, and a failure never fails the check". What a power cut left unfinished "is repaired first".
- **Pending** (4.5): "the migration is not marked applied; the release version is not bumped; the automatic update does not count it as a failure or notify the user; the next check runs it again; the migrations after it in the plan still run: a failure stops the plan, pending does not."
- **Codes** (4.5): the new ones are exactly `rollout`, `rollout-unreachable`, `not-published`, `not-downloaded`, `ppa-disabled`, `held`. `stats.py` gains no new field (A13).
- **A mock only, no real integration** (owner, 22/12). For security and third parties, build and test against a fake server. Every task but 14 runs against `FakeLanding`; `rollout.URL` stays empty until Task 14, which waits for the owner's agreement. No task sends a report to the real statistics.
- **Owner questions** (owner, 22/12): when one option is clearly better, take it, keep working, and add it to "Cần anh quyết" as already applied: the question, the options, the one taken and why, and what changes if the owner picks another. Never stop for it.
- **caramos-ota** "never depends on `caramos-desktop`" (4.1.2), and 1.x machines keep running migrations as before (OTA-11).
- **Builds like Launchpad** (qa 2.6): new tests run without network (loopback works), without `python3-gi`, with `HOME=/sbuild-nonexistent` and `LC_ALL=C.UTF-8`, from `packages/caramos-ota` alone.
- **Words people see**: Vietnamese written first, English written on its own for English readers, never one translated from the other. The exact copy is in this plan. After a change: refresh `po/caramos-ota/caramos-ota.pot`, merge, translate (`po/README.md`).
- **Branches**: a task is a branch from the latest `caramos-1.7-packages` and one PR into it, never stacked on an unmerged branch; merge only when every check is green. `debian/changelog` is not touched here (its notes are written at the release).
- **Commits**: prefix `[build]` or `[docs]`; end with exactly `Co-Authored-By: Claude Code <noreply@anthropic.com>`. No session links.
- **Unit suite**: `cd packages/caramos-ota && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests` (one file: add `-p 'test_x.py'`). Never `make -C packages/caramos-ota test`: it starts a VM. `make -C packages/caramos-ota validate` checks the manifests.
- **VMs** (qa section 1, `VM_DEV_WORKFLOW.md`): only the VMs a task names, under their lock; steps run as scripts copied into the VM; no web server on the host.

## Review Focus

1. **A school lab comes back after three weeks off, and its first request fails.** It heard "5%" before the holiday, and the release has been stopped since. It must not install it (Task 3 `test_off_for_months_and_the_first_request_fails`).
2. **Yesterday's automatic update failed, and a newer release is at 5%.** The hold must not erase the failure, or the broken update runs again every day with a new error notification (Task 4 `test_a_hold_keeps_the_failed_try`).
3. **The gate module itself cannot be loaded.** caramos-ota must still update itself (Task 4 `test_the_engine_starts_without_its_new_modules`).
4. **A laptop with a random Wi-Fi address, a dock and a USB network adapter.** Its bucket must be the same docked or not (Task 2 `test_a_dock_and_a_random_address_change_nothing`).
5. **A step that stays pending over many starts.** No "Đang cập nhật CaramOS" screen at each start, and no "gave up" after three (Task 8 `test_a_pending_step_at_start_leaves_no_flag`).
6. **A power cut in the middle of upgrading the `caramos-desktop` packages, and the PPA has moved on.** apt refuses everything. The machine must still get the next caramos-ota (Task 15 `test_caramos_ota_updates_whatever_the_rest_is_like`).

## What this plan fixed in the design

The code or a worked example showed the design wrong or silent in twelve places. The fixes went into `design.md`, `design.vi.md` and `qa.md` with this plan, marked 22/12/2026, so executors and the 4a gate read one rule. The last column says what goes back if one is refused. "Review I1", "C2" and the like are the findings of this plan's independent review (22/12/2026).

| # | Design before | Now | Why | To go back |
|---|---|---|---|---|
| D1 (4.1.3, 4.5) | "14 days after it first saw the release, it goes ahead without an answer" | 14 days since the first request without a usable answer after the last usable one | Every rollout older than 14 days would have opened to everyone on the first day the landing was down. Counting from the last answer was not enough either: it counted the time a computer was switched off (review I1) | `unanswered_since` in `decide`, two tests |
| D2 (4.1.3, 4.5, 4.10) | silent | A last answer of 0% never expires for that release, and 0% stops the self-update even when the gate's state file is broken. A stopped handover is fixed under a new `HANDOVER_RELEASE` | A stopped release must not come back by itself. The fix is always another release, with its own row and its own 14 days; for the handover that is true only if the constant moves too (review I2) | rows 3 and 4 of Task 3's table |
| D3 (4.5) | the code reaches `stats.py` through the automatic update's `skipped` try | The self-update's hold is kept in the gate's own file, and `stats.waiting` reads it after the automatic update's | When the self-update is held, the installed caramos-ota knows of no update, so no automatic try runs. Writing the hold over that record would erase a failed try (Review Focus 2) | — |
| D4 (A12) | "the first wired or wireless card" | Cards inside the computer before pluggable ones: first those that are not on USB, then a USB card that the kernel marks `fixed` on itself and on every hub above it, then cards in a dock or a USB adapter. Among equals the lowest permanent address; the kernel's names are not used | `wlp2s0` can become `wlp3s0` after a card is added, and the current Wi-Fi address may be random. A card built in on USB should not lose to an adapter (Task 2) | `permanent_mac` |
| D5 (4.5, 6) | "superseded by package" in 4b | The runner honours it in 1.7.0 (Task 10) | Package-built machines exist from 1.7.0 on, and a hotfix with a migration may come before the handover (phase-2-notes 12) | — |
| D6 (4.1.3) | the list holds "the version every PPA package has in that release" | The six `caramos-desktop` packages are listed as "with this release": allowed up to the version of the caramos-ota package itself. The transaction is simulated first | Both sources take the release number (4.9), and on test builds both carry the same `~testN`, which a committed number could not follow | `with_this_release` in the list |
| D7 (4.5) | silent | A pending step at a start removes the start-up flag | The flag counts tries: three pending starts would end in "gave up", and every start would show the update screen | — |
| D8 (4.1.3) | background updates leave out packages "whose candidate comes from the CaramOS PPA" | They also leave out an Ubuntu upgrade that would pull such a package in | Otherwise a dependency goes around the rollout | Task 7 |
| D9 (4.4) | silent | caramos-ota makes none of its seven Cinnamon changes when `caramos-settings-cinnamon` diverts one of their files, or on a machine that runs on packages | Otherwise it patches Mint's files again on a machine whose user removed CaramOS's package (review I9) | Task 11 |
| D10 (4.1.3, 4.10) | silent; read per release | The self-update counts its 14 days across releases, and the packages of a release follow a self-update that went ahead this way. The handover counts for its own release only | Launchpad keeps only the newest caramos-ota. With releases less than 14 days apart, a count per release never ends: a machine that cannot reach the landing would stop updating, and if 1.7.0 had a bug in the request, no fix could reach anyone (review C1) | `self_update_unanswered_since`, `let_through` |
| D11 (4.1.3, 4.5) | the OTA path skips a package dpkg has not finished; an interrupted handover is resumed by `dpkg --configure -a` and the meta's install | Each check looks for what a cut left with dpkg's states and `apt-get check`, and repairs the whole set with `apt-get --fix-broken install`, within limits; when that needs the next release, the set goes in with caramos-ota | The `caramos-desktop` packages depend on each other's exact version. A cut leaves some new and some old, and apt then refuses every install. Installing the one package again does not work (review C2; tried with noble's apt and dpkg) | Task 15 |
| D12 (4.1.3) | silent | When apt refuses, caramos-ota installs its own next version with dpkg alone, and its `Depends` are frozen from 1.7.0 | Otherwise a state nobody foresaw, or a power cut in an ordinary Ubuntu update of `systemd` or `pkexec`, locks a machine out of every fix (review C2, C3) | `install_alone`, one test |

## HTTP contract with the landing

The landing is another repository. This section is what it must provide; no task here works in it. `tests/landing_contract.py` (Task 3) checks a landing against this section, runs in CI against the fake server, and can be run by the landing's author against a preview.

**`GET /api/rollout?release=<release>`**

| Part | Rule |
|---|---|
| Address | `https://caramos.vietnamlinuxfamily.net/api/rollout` (set in Task 14; `CARAMOS_OTA_ROLLOUT_URL` replaces it on test machines) |
| `release` | `^\d{1,3}(\.\d{1,3}){1,3}(~test\d{1,4})?$`, for example `1.7.0.2` or `1.7.0~test5`. The Debian revision is never sent |
| Request headers | `User-Agent: caramos-ota`, `Accept: application/json`. No cookie, no id, nothing about the computer |
| Answer | Status 200, JSON of at most 4096 bytes: `{"schema": 1, "release": "1.7.0.2", "percent": 5}`. `release` repeats the one asked; `percent` is a whole JSON number from 0 to 100. Other fields are ignored |
| No row for the release | The same answer with `"percent": 100` |
| Bad `release` | Status 400 |
| The database or anything else fails | Status 500 or 503. Never a made-up 100 or 0 |
| Caching | `Cache-Control: no-store`, and no cache at the edge: a change on `/quan-tri` is seen within one minute |
| Redirects | None: caramos-ota does not follow them |
| Speed | Within 3 seconds. caramos-ota gives up after 10 seconds without a byte, 20 in all |

**`POST /api/active`** keeps its fields (`stats.py`). `wait` may now also be `rollout`, `rollout-unreachable`, `not-published`, `not-downloaded`, `ppa-disabled` or `held`, each stored under its own name. The landing answers 204 to an unknown code too and stores it as `other`, so only the statistics page shows that a code is missing (TC-REP-07).

**What the landing must have before Task 14** (a list for its author, checked by TC-REP-07 and TC-ROL-17):
1. the endpoint above, and a place on `/quan-tri` to set, change and delete a release's percentage, 0 to 100, with who changed it and when;
2. the six new codes in the fixed set of `/api/active`, and the statistics page counting machines per code (TC-REP-06);
3. the text on the site about the daily count: the daily number is made from the machine id **and** a network card's address, and still changes every day;
4. a way for the upload command to create a handover release's 5% row. The contract is in `plan-phase-4a-release.md`, Task 5; it is needed before the first handover release, not for 1.7.0. The whole request to the landing is written in Task 14 there.

Checked on 22/12: `/api/rollout` answers 404 with an HTML page today, which the engine reads as "no usable answer".

## How the engine behaves when things go wrong

| Situation | caramos-ota's self-update | Other PPA packages | Tests |
|---|---|---|---|
| No network at all | `apt-get update` fails first and the check stops, as today | as left | existing |
| Landing down, never answered for this release | waits, `rollout-unreachable`, 14 days from the first request that failed, whatever release it was about | follow the self-update; else 14 days from the first request about their release | T3, T12 |
| Landing down, last answer 5% and outside it | waits, `rollout`, 14 days from the first request that failed after that answer | same | T3, T12 |
| Landing down, and a release every few days | the 14 days go on; the newest release goes in when they end | go in with it, in the same check | T3, T12 |
| Landing down, last answer 0% | waits until another release comes, which may go in at once if 14 days without an answer are over | same | T3, T12 |
| The install fails each time | tries again at each check; the count is kept until an install works | tries again at each check | T4 |
| 200 with an HTML page, wrong JSON, `true`, `"5"`, `5.0`, 101, another release's answer, a redirect, a huge or endless body | as "landing down"; never let through, and the log says which | same | T3, T12 |
| Clock set back, or it was ahead when a request first failed | a stored time in the future counts as now, so the wait never grows past 14 days. A clock that jumps ahead can end the wait early, on that machine only | same | T3 |
| Machine off for months | a usable answer is followed; if the first request fails, it keeps to its last answer, and the 14 days start then | same | T3, T12 |
| Lab cloned from one disk | the MAC address gives each machine its own bucket and its own daily id | same | T2, T3 |
| State file broken, bucket cannot be computed, bug in the gate | goes ahead (except at 0%) | waits | T3, T4, T12 |
| 100% | goes ahead without looking at the bucket or the state file | goes ahead | T3, T12 |
| Power cut while the CaramOS packages are upgraded | updates in the same check. If only the next release can repair the set, it does not wait for its turn, except at 0% | the set is repaired up to the list before anything else, without asking the gate, also without network; else it goes in together with caramos-ota's next version | T15, T12 |
| apt refuses every install for another reason (someone else's broken package, also one that caramos-ota itself needs; a package on hold; one that nobody offers) | goes in alone, with dpkg, when its turn comes | nothing is changed; the log says why, and each check tries again | T15 |
| Someone put caramos-ota itself on hold (`apt-mark hold`) | stays at its version; the log says so, and the check ends with today's error | as left | T15 |
| The PPA has a newer package than the list | not concerned | stays, and says so in the log | T6, T12 |

Known limits, not fixed here:
- A stop reaches only machines that already run 1.7.0 or later: older engines have no gate and take the newest caramos-ota at once (the handover step inside it still asks).
- A machine that already has the stopped caramos-ota keeps it, with its migrations.
- A machine that never hears the 0% takes the stopped release once its 14 days without an answer are over. When its count was already running, that can be the day the release is published. So does a machine whose last request failed just before it was switched off for two weeks or more: it cannot tell the two apart.
- Migrations install the PPA's newest version, not the listed one (`context.apt_install`: fastfetch, `xfce4-caramos-plugin`), and so does everything else that calls apt itself: a person's `apt upgrade`, Mint's Update Manager, the App Center.
- On a machine whose CaramOS set is broken and needs the stopped release to be repaired, apt refuses everything until the fixed release is there, security updates included.
- A package that stands alone (`caramos-business`) and was left half-installed takes the PPA's newer version along with any install, also when that version belongs to a stopped release. Nothing can hold it: apt does it by itself.
- A machine that heard the 0% and lost it takes the stopped release when the site then gives no usable answer: at once when the gate's state file (`rollout.json`) was damaged; after 14 days without an answer when the file was deleted; and when the disk was full on the day of the 0%, by what the file still says from before, or at once while the disk is still full and the site is silent. As soon as the site answers again, the 0% holds.
- A 0% that arrives while the disk stalls for more than about 160 seconds is acted on at the next check only: the gate has a time limit (`cli.GATE_SECONDS`), and caramos-ota goes ahead when it is over, as with any gate that hangs. One more thread for this in the self-update's path would cost more than it saves (Task 4's review, 23/12).

TC-ROL-08's emergency procedure says all eight, and its last step is to replace the stopped release on the PPA, with a new number, as soon as possible: there is no safe number of days to wait.

Three more, about waiting and not about a stop (23/12):
- The 14 days can end early on a machine whose clock is wrong: it jumps ahead, or it was behind for one request without an answer and is then right again, because the time stored meanwhile is the old one.
- The PPA packages can wait longer than 14 days on a silent site, up to 27: when caramos-ota went ahead because of an error in the gate, its packages count for themselves, and the next release can start that count again.
- When the state folder is read-only, the check ends before it reaches the gate, as on 1.x: nothing is installed, and nothing is asked. A full one is another matter: the gate asks and cannot write down what it heard. caramos-ota's own update then goes by the answer it just got, and waits when its turn has not come (since Task 14; before, that was rule 6 and it went in before its turn). Without an answer it is still rule 6: caramos-ota goes in at once, unless the last answer in the file is 0%. The packages wait either way, unless the site says 100%, and the check ends with an error, because it cannot save `state.json` either. The reason why such a computer waits cannot be written down, so `--status` and the daily count do not show it.

## Parallel streams

| Order | Stream | Tasks | Files it owns (code under `packages/caramos-ota/usr/lib/python3/dist-packages/`) |
|---|---|---|---|
| first, alone | 0. Names | 1 | the codes, exit code 11, their words. Small: merge it before the streams start |
| in parallel | A. Gate | 2 → 3 → 4 | new `caramos_ota/machine.py`, `caramos_ota/rollout.py`; `caramos_ota/stats.py`, `caramos_ota/cli.py`; new `tests/fake_landing.py`, `tests/landing_contract.py` |
| in parallel | B. Packages | 5 → 6 (6 after 3) → 15 (15 after 4) | new `caramos_ota/release_packages.py`, `caramos_ota/ppa_packages.json`, `packages/caramos-ota/tools/ppa-packages.py`, `caramos_ota/unfinished.py`; `caramos_ota/own_apps.py`, `caramos_ota/apt.py`, `caramos_ota/app_center.py`; `caramos_ota/cli.py` once Task 4 is merged |
| in parallel | C. System updates | 7 | `caramos_ota/system_update_plan.py`, `caramos_ota/system_update_apt.py` |
| in parallel | D. Runner | 8 → 9 → 10 (10 after 11) | `caramos_ota_update/{runner,state,cli,registry,ledger,desktop}.py`, new `caramos_ota_update/pending.py`; `caramos_ota/auto_update.py`; `caramos_ota_notifier/{app,ui,constants}.py` and `po/`; `MIGRATIONS.md` |
| in parallel | E. Cinnamon trigger | 11 | `caramos_ota_update/cinnamon_patches.py`, `caramos_ota_update/seed.py` |
| after A–E | Chain | 12 | new `tests/engine_world.py`, `tests/test_engine_chain.py`; `README.md`, `README_EN.md` |
| after 12 | VM | 13 | `docs/caramos-1.7-packages/qa-runs/phase-4a.md` |
| last | Connect | 14 | one constant in `rollout.py` |

- **Three links between parallel streams.** B's Task 6 calls `rollout.decide` of A's Task 3; B's Task 15 changes `cli.py` after A's Task 4; D's Task 10 calls `seed.runs_on_packages` of E's Task 11. Both interfaces are fixed in this plan, so the callers can be written at once; they are merged after what they call. Everything else is disjoint, `tests/` included: each test file belongs to the stream whose task names it.
- **Task 15** was added last and keeps its number, so that nothing already started changes its own. It comes after 4 and 6, and before 12. Its tests against the real apt are two new files in `packages/caramos-desktop/tests/`, which no other task touches.
- **Merge now:** 1 to 12, and 15. None of them reads what 2b to 2e produce. On test VMs they change this from the day they are merged: PPA packages follow the list, background updates leave them alone, a cloned VM counts by itself. No percentage is asked while `rollout.URL` is empty, so test builds still reach the VMs of 2b to 2e at once.
- **Before 2d:** Task 11 is merged before the first 2d PR that diverts a Cinnamon file, or caramos-ota's trigger could patch the original that the package has just put aside. Until 2d lands, a Cinnamon system built from packages would show Mint's own taskbar; none exists before the ISO of 2e.
- **For whoever uploads test builds in 2b to 2e:** from Task 6 on, upload `caramos-desktop` and caramos-ota with the same N each time. A `caramos-desktop` with a higher N than the installed caramos-ota waits, by the list.
- **Wait:** 13 for two rounds of test uploads by the controller; 14 for the owner and the landing.
- **What `main` changes for 1.6.0.** `git diff 6d9656b8...origin/main` touches no file of this plan (checked 22/12, `1b5565e3`: 49 files, six of them in `packages/caramos-ota`, the Control Center applet, `panel-islands*.css` and three tests). PR #131 (CaramOS Looks, open, part of 1.6.0) does, and it reaches this branch with the 1.6.0 merge. Keep both sides:
  - `runner.py`: `look_sources_changed()` after the plan ran, only when at least one migration ran to its end: not after a run in which every step waited (4b Task 11);
  - `cli.py`: `update_look_sets()` inside `update_own_apps()`;
  - `caramos_ota_notifier/ui.py`: two comments; `po/caramos-ota/*`: refresh again with `po/README.md`'s commands; `MIGRATIONS.md`; `test_migration_runner.py`'s list of ids.
  - New migrations from `main` have no "superseded by package" field: raise `SEEDED_UP_TO` in the merge PR (Task 10).
  - 1.6.0 adds `caramos-gtk-trim` to the PPA: run Task 5's tool in the merge PR. If 1.6.0 also adds it to caramos-ota's `Depends`, the list in `test_depends_are_frozen` (Task 15) follows in the same PR; after 1.7.0 that list does not change.

**Sizes:** S is under about 150 changed lines with tests, M up to 400, L more.

---

### Task 1: The new codes, exit code 11, and their words (S, stream 0)

**Files:**
- Modify: `caramos_ota/constants.py`, `caramos_ota/auto_update.py` (constants only), `caramos_ota/cli.py` (`run_migration_update`, the epilog), `caramos_ota_notifier/auto_update.py`, `caramos_ota_notifier/ui.py` (`waiting_text`), `po/caramos-ota/{caramos-ota.pot,vi.po}`
- Test: `tests/test_auto_update.py`, `tests/test_auto_update_notifier.py`, `tests/test_ota_i18n.py` (only runs)

**Interfaces (produces):**
- `constants.EXIT_PENDING = 11`, with a comment: a step of the update waits, nothing went wrong, the next check tries again.
- `auto_update`: `ROLLOUT = "rollout"`, `ROLLOUT_UNREACHABLE = "rollout-unreachable"`, `NOT_PUBLISHED = "not-published"`, `NOT_DOWNLOADED = "not-downloaded"`, `PPA_DISABLED = "ppa-disabled"`, `HELD = "held"`, all six appended to `REASONS`. `RETRY` is unchanged.
- `cli.run_migration_update`: the runner's exit code 11 prints `Part of this update waits; CaramOS tries again by itself.` and raises `SystemExit(EXIT_PENDING)`; no "Update complete", no `log_error`.
- `caramos_ota_notifier.auto_update.WAITS_ITS_TURN = frozenset({ROLLOUT, ROLLOUT_UNREACHABLE, NOT_PUBLISHED, NOT_DOWNLOADED})`: `login_choice` returns `LOGIN_SILENT` for them, also after `WAITING_NOTICE_DAYS`, and writes nothing. `PPA_DISABLED` and `HELD` need the person, as `DISK` does; no code of 1.7.0 produces them, and 4b words their notices.
- `waiting_text`:

| Code | Tiếng Việt | English |
|---|---|---|
| `rollout` | Bản này được gửi tới từng nhóm máy. Tới lượt thì máy bạn tự cập nhật. | This version goes out to groups of computers in turn. Yours updates by itself when its turn comes. |
| `rollout-unreachable` | Máy chưa hỏi được trang CaramOS xem đã tới lượt mình chưa. Ngày mai máy tự hỏi lại. | Your computer could not ask the CaramOS site whether its turn has come. It asks again tomorrow. |
| `not-published` | Bản này chưa sẵn sàng để tải. Ngày mai máy tự thử lại. | This version is not ready to download yet. Your computer tries again tomorrow. |
| `not-downloaded` | Máy chưa tải xong bản này. Lần kiểm sau máy tải tiếp. | This version is not fully downloaded yet. The next check goes on with it. |
| `ppa-disabled` | Nguồn cập nhật của CaramOS đang bị tắt trên máy này, nên máy không lấy được bản mới. | The CaramOS software source is turned off on this computer, so it cannot get new versions. |
| `held` | Có phần mềm đang bị giữ ở bản cũ (apt-mark hold), nên máy chưa cập nhật được. | Some software is held at its old version (apt-mark hold), so this update cannot install. |

- [ ] **Step 1: Write the failing tests.**
  - `test_auto_update.py`: `test_the_codes_of_design_4_5` (the six are in `REASONS`, spelled exactly, no duplicates); `test_a_waiting_step_is_no_failure` (`cli.subprocess.run` returns 11 → `SystemExit` with code 11, `log_error` not called, "Update complete" not printed).
  - `test_auto_update_notifier.py`: `test_every_reason_is_sorted` now expects the needs-the-person set `{LIVE, OVERLAY, DISK, FAILED_BEFORE, GAVE_UP, PPA_DISABLED, HELD}` for `set(REASONS) - TRIES_AGAIN_BY_ITSELF - WAITS_ITS_TURN`; `test_waiting_its_turn_says_nothing_for_weeks` (for each of `WAITS_ITS_TURN`: `LOGIN_SILENT` now, after 3 days and after 30, and the seen file is not created).
- [ ] **Step 2: Run and see them fail.** `-p 'test_auto_update*.py'`.
- [ ] **Step 3: Implement**, with the copy above; refresh the catalog.
- [ ] **Step 4: Run** the whole unit suite: all pass (`test_every_reason_has_a_sentence`, the i18n tests).
- [ ] **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: the wait codes of 1.7, exit code 11 for an update that waits`.

### Task 2: What tells two cloned computers apart, and the daily id (M, stream A)

**Files:**
- Create: `caramos_ota/machine.py`, `tests/test_machine.py`
- Modify: `caramos_ota/stats.py`, `tests/test_daily_count.py`

**Interfaces (produces):**
- `machine.permanent_mac(net: Path = Path("/sys/class/net"), read: Callable[[str], str] = ethtool_address) -> str`: lower case, `aa:bb:cc:dd:ee:ff`, or `""`. Candidates are the entries of `net` that have a `device` link, `type` 1, a device whose `subsystem` is not `thunderbolt` or `bluetooth` (a cable to another computer, a phone), and a permanent address that is six bytes, not all zero and not all `ff`. The order: cards that are neither on USB nor removable, whatever they are on (PCI, a virtual machine's own bus); then a USB card that the kernel marks `fixed` (sysfs file `removable`) on itself and on every USB hub up to the computer's own port, root hubs left out, because they always say `unknown`; then the pluggable ones; among equals the lowest address as text. A card is pluggable when it or a parent device says `removable` (a Thunderbolt dock's card sits on PCI), or when it is on USB and not `fixed` all the way: a hub also says `fixed` of the card built into the same dock. The `fixed` USB card comes after those not on USB, because firmware can be wrong about a port. Interface names never decide.
- `machine.ethtool_address(name: str) -> str`: `ETHTOOL_GPERMADDR` (`0x20`) through ioctl `SIOCETHTOOL` (`0x8946`); `""` on any `OSError`. Checked on 22/12 on a noble host without root: it answers for wired and Wi-Fi cards. `/sys/class/net/*/address` is not used: NetworkManager may have randomised it.
- `stats.daily()` hashes `f"{machine_id}:{mac}"` where it hashed the machine id: the id becomes sha256 of `<machine-id>:<mac>:<day>:caramos-active`. It gains the keyword `mac: Callable[[], str] | None = None` (default `machine.permanent_mac`, imported inside; an exception gives `""`). `daily_id`, `body` and every field keep their form. A machine with a machine id and no card still counts.
- `stats.SETTINGS_TEXT` becomes:

```
# CaramOS counts the computers in use each day: the daily check sends a number that changes every day (made from this
# computer's id and the address of a network card; neither can be read back from the number alone), the CaramOS
# version, the edition, whether the computer is in a Computer Lab or in CaramOS Business, its role there and a group
# number that also changes every day, and in one word why a newer version is not installed yet: rollout,
# rollout-unreachable, not-published, not-downloaded, ppa-disabled, held, disk, battery, metered, in-use, no-network,
# failed and the like. Nothing else.
# no: this count is not sent. Change it with: sudo caramos-ota --stats on|off
{key}={value}
```

- `stats.refresh_settings_text(path: Path | None = None) -> bool`: when the file is byte for byte one of the three texts earlier versions wrote (`OLD_SETTINGS_TEXTS`, from commits `407f2c74`, `bb6c2801`, `8969bc09`) with its value, write it again with the new text and the same value; a file someone edited stays. `run_from_check` calls it first, also with `STATS=no`, and a failure never stops the check.

- [ ] **Step 1: Write the failing tests.** `test_machine.py` builds a fake `/sys/class/net` in a temp folder:
  - `test_only_real_cards_count` (`lo`, `docker0`, `veth*`, `tun*` without `device` → `""`);
  - `test_a_dock_and_a_random_address_change_nothing` (a built-in Wi-Fi card alone; then with a USB adapter of a lower address; then with a PCI card of a lower address under a `removable` parent; then renamed; then with a random `address` file → the same address each time);
  - `test_a_usb_card_soldered_inside_comes_before_an_adapter` (`fixed`, `removable`, `unknown`); `test_the_card_of_a_usb_dock_is_not_inside`; `test_a_card_on_pci_comes_before_any_usb_card`; `test_a_cable_to_another_computer_is_not_a_card`; `test_a_phone_over_bluetooth_is_not_a_card`;
  - `test_a_usb_card_alone_is_used` and `test_two_cards_give_the_lowest` in any listing order (TC-ROL-06);
  - `test_zero_broadcast_and_short_addresses_are_skipped`; `test_no_card_no_error` (a missing folder, an ioctl that raises → `""`).
  - `test_daily_count.py`: `test_two_clones_send_two_ids` (one machine id, two addresses, same day → different ids; TC-REP-05); `test_what_is_sent` with the new hash; `test_a_card_that_cannot_be_read_still_counts`; `test_no_address_and_no_machine_id_in_the_report` (TC-REP-02); `test_the_settings_text_names_every_new_code`; `test_the_settings_text_names_every_field` (a map from each field of `stats.body` to its words, `SettingsFileTests.FIELD_WORDS`; the fields are read from the code, so one that is sent only at times counts); `test_off_still_turns_it_off` (`set_enabled(False)` writes a file that `read_setting` reads as `False`); `test_an_untouched_settings_file_gets_the_new_words` (each old text, `yes` and `no`; the value kept) and `test_an_edited_settings_file_stays`.
- [ ] **Step 2: Run and see them fail. Step 3: Implement**, and update the module docstring of `stats.py` ("What is sent"). The test helpers pass `mac=lambda: "52:54:00:00:00:01"`, so no test reads the host's cards.
- [ ] **Step 4: Run** the unit suite. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: cloned computers count one by one; the count's text names what it sends`.

### Task 3: The gate, and a fake landing (L, stream A)

**Files:**
- Create: `caramos_ota/rollout.py`, `tests/fake_landing.py`, `tests/landing_contract.py`, `tests/test_rollout.py`, `tests/test_landing_contract.py`, `tests/data/rollout_macs.json`

**Interfaces (consumes):** `machine.permanent_mac` (Task 2), `stats.machine_id`, `auto_update.ROLLOUT`, `ROLLOUT_UNREACHABLE` (Task 1). `rollout.py` may import `machine` and `stats` at the top; nothing that `cli.py` loads at start may import `rollout` (Global Constraints).

**Interfaces (produces):**
- Constants: `URL = ""` (empty: not connected, Task 14), `URL_ENV = "CARAMOS_OTA_ROLLOUT_URL"`, `BUCKET_ENV = "CARAMOS_OTA_ROLLOUT_BUCKET"` (test machines force a bucket with a whole number 0–99; any other value is an error of the gate, which is how TC-ROL-12 is run), `STATE_FILE = STATE_DIR / "rollout.json"`, `WITHOUT_ANSWER_DAYS = 14`, `TIMEOUT_SECONDS = 10`, `TOTAL_SECONDS = 20`, `MAX_BYTES = 4096`, `KEEP_RELEASES = 50`.
- `class GateError(Exception)`: an error of the part that runs on the machine.
- `@dataclass(frozen=True) class Decision: go: bool; reason: str = ""; why: str = ""`. `reason` is a code only when `go` is false; `why` is an English sentence for the log, without the bucket, the machine id or the MAC.
- `release_of(version: str) -> str`: `"1.7.0.2-0caramos1"` → `"1.7.0.2"`, `"1.7.0~test5-0caramos1"` → `"1.7.0~test5"`, a bare release as it is; `GateError` when the contract's pattern does not match.
- `address() -> str`: the variable `URL_ENV`, else `URL`; `""` when not connected.
- `ask(release: str, *, opener=None) -> int | None`: the percentage, or `None` for no usable answer. Never raises. It logs one line per request: `Rollout <release>: <n>%`, or `Rollout <release>: no usable answer (<cause>)`, where the cause is one of `HTTP <status>`, `not JSON`, `not the expected form`, `another release`, `too long`, `no reply`. The request runs in a daemon thread that is waited for `TOTAL_SECONDS`, so a slow name server or an endless body cannot hold the check. The opener refuses redirects (their status is the cause). `type(percent) is int` (JSON `true` is a `bool`). Any exception is `None`, `RecursionError` from nested brackets included.
- `bucket(machine_id: str | None = None, mac: str | None = None) -> int`: `int.from_bytes(sha256(f"caramos-rollout:{machine_id}:{mac}".encode()).digest()[:8], "big") % 100`. `GateError` when both are empty. Never saved: a cloned disk would carry it along.
- `SELF_UPDATE = "self-update"`, `PACKAGES = "packages"`, `HANDOVER = "handover"`: who asks.
- `decide(version: str, *, asker: str, manual: bool = False, answer=ask, bucket=bucket, state_file: Path | None = None, now: int | None = None) -> Decision`. Never raises. `version` is a Debian version or a release. `manual`: this machine does not wait for its turn, only for a stop: the person asked for the update (4b's handover from the Update Center), or a broken CaramOS set needs that release to be repaired (Task 15). It asks `address()` first, and logs `Rollout <release>: goes` or `waits (<reason>)` with its `why` for every outcome; at 100% the `why` says that the computer's group is not looked at.
- `remember_wait(release: str, reason: str, *, state_file: Path | None = None) -> None`, `forget_wait(*, state_file: Path | None = None) -> None`, `waiting(*, state_file: Path | None = None) -> tuple[str, str] | None`: what the self-update waits for, for `stats.py` and `--status`. `up_to_date(*, state_file: Path | None = None) -> None`: caramos-ota is at the newest version; removes `waiting` and `self_update_unanswered_since`. None of them raises.
- State file, mode 0644, written to a temporary file and renamed: `{"schema": 1, "self_update_unanswered_since": 1767776400, "releases": {"1.7.0.2": {"asked": 1767603600, "unanswered_since": 1766394000, "let_through": true}, "1.7.0.3": {"asked": 1767776400, "percent": 5, "unanswered_since": 1767776400}}, "waiting": {"release": "1.7.0.3", "reason": "rollout"}}`; times are seconds since the epoch, every field but `schema` and `releases` may be absent.
  - Per release: `asked` is the last request; `percent` the last usable answer; `unanswered_since` the first request without a usable answer after it, whoever asked; `let_through` is set when the self-update goes ahead with that release by row 8.
  - `self_update_unanswered_since`: the self-update's first request without a usable answer, whatever release it was about. A newer release does not touch it. A usable answer to the self-update removes it, and so does `up_to_date()`. The packages and the handover neither set nor remove it.
  - A usable answer about a release removes its `unanswered_since` and `let_through`.
  - At most `KEEP_RELEASES`, the one asked longest ago dropped first. A missing file is a fresh start. A file that is not this form is renamed to `rollout.json.corrupt` and raises `GateError` once, so the next run starts fresh.

`decide`, first row that matches:

| # | Answer | On the machine | `SELF_UPDATE` | `PACKAGES`, `HANDOVER` |
|---|---|---|---|---|
| 1 | not asked: `address()` is empty | — | go | go |
| 2 | 100 | anything, also a broken state file or bucket | go | go |
| 3 | 0 | anything, also a broken state file | wait, `rollout` | wait, `rollout` |
| 4 | none | last answer was 0 | wait, `rollout` | wait, `rollout` |
| 5 | 1–99 or none | `manual` | go | go |
| 6 | 1–99 or none, or not asked because the version cannot be read | the version, the state file or a stored value cannot be read or written | go, `log_warn`; when the answer is 1–99 and only the writing fails: by the answer, rows 10 to 12, `log_warn` | wait, `rollout-unreachable`, `log_warn` |
| 7 | none | last answer was 100 | go | go |
| 8 | none | 14 days without an answer (below) | go, and `let_through` is set | go |
| 9 | none | never answered | wait, `rollout-unreachable` | same |
| 10 | 1–99, or none with a last answer of 1–99 (use it) | the bucket cannot be computed | go, `log_warn` | wait, `rollout-unreachable`, `log_warn` |
| 11 | as 10 | bucket < percentage | go | go |
| 12 | as 10 | bucket ≥ percentage | wait, `rollout` | wait, `rollout` |

Row 8, "14 days without an answer", depends on who asks:
- `SELF_UPDATE`: 14 days or more since `self_update_unanswered_since`. It runs on across releases, so releases that come faster than every 14 days cannot keep a machine from updating.
- `PACKAGES`: the release has `let_through`, or 14 days or more since its own `unanswered_since`. The packages belong to the release that the self-update has just let through, and they go in with it. Counting them for themselves would leave them behind for good: a package that changes with every release (the six of `caramos-desktop`) is on the PPA at the listed version only until the next release.
- `HANDOVER`: 14 days or more since the release's own `unanswered_since`, always. It asks about one constant release, so its count runs on by itself, and the riskiest step keeps its full wait.

Only row 8 sets `let_through`: when the self-update went ahead because of an error (row 6), the packages wait (TC-ROL-11).

The state is brought up to date before the rows that need it (rows 2 and 3: best effort; a broken file is moved aside and the answer goes into a fresh one, and a failure to write is only logged): a usable answer sets `percent` and removes the two marks; no usable answer sets `unanswered_since` to now unless it is there, and `self_update_unanswered_since` too when the self-update asks. A stored time later than now counts as now and is written back as now. Any other exception inside `decide` is row 6.

**The fake landing** (`tests/fake_landing.py`, stdlib, one file): `FakeLanding(rows: dict[str, int] | None = None, mode: str = "ok")`, a context manager on `127.0.0.1` with a free port; `.url` (base), `.rollout_url`, `.stats_url`, `.rows`, `.mode`, `.requests` (paths and headers), `.reports` (the JSON bodies POSTed to `/api/active`). `MODES`: `ok`, `html` (200, an error page), `error` (500), `not-found`, `missing` (JSON without `percent`), `wrong-type` (`"percent": "5"`), `other-release`, `redirect`, `big` (5 MB), `slow` (a byte every 2 seconds), `silent` (accepts, never answers). As a program for VMs: `python3 -I fake_landing.py --port 8017 --rows FILE --log FILE`; it reads `FILE` (`{"mode": "ok", "rows": {"1.7.0~test5": 5}}`) again at each request and appends each report to the log. It is qa.md's `qa-rollout-sim` and `qa-report-sniff` in one.

**The contract check** (`tests/landing_contract.py`): `problems(base_url: str, row: tuple[str, int], *, reports: bool, own_database: bool = False) -> list[str]`, one line per broken rule of "HTTP contract" (row and no-row answers, a bad release gives 400, no redirect, `no-store`; with `reports`, each new code is accepted). CLI with the same arguments, exit 1 on problems. `--reports` is refused for `caramos.vietnamlinuxfamily.net`: it would add machines to the real count. A preview may write to the same database, so any address but 127.0.0.1 also needs `--own-database`: someone has checked that it has one of its own. It cannot see a missing code, because the landing stores one it does not know as `other` without an error; the tool prints that only the statistics page shows it.

`tests/data/rollout_macs.json`: `{"machine_id": "c4a7a05000004a1e8f0e0123456789ab", "macs": ["52:54:00:4a:00:01", ..., "52:54:00:4a:00:14"], "clones": ["52:54:00:4a:00:01", "52:54:00:4a:00:02"]}`. Invented values. Computed with the formula above: the 20 addresses fall into 18 buckets, the two clones into 1 and 66.

- [ ] **Step 1: Write the failing tests.**
  - The bucket: `test_the_same_machine_keeps_its_bucket` (1,000 calls; TC-ROL-01); `test_golden_buckets` (`:01` → 1, `:02` → 66, `:05` → 95: the formula can never change unnoticed); `test_buckets_are_even` (each bucket 60 to 140, chi-square under 134.64, the 1% bound for 99 degrees; TC-ROL-02; computed: 78 to 125, and 125.8). The 10,000 pairs, in this order: `r = random.Random(20261222)`, then each time `m = "%032x" % r.getrandbits(128)` and `a = ":".join("%02x" % r.getrandbits(8) for _ in range(6))`; `test_twenty_clones_get_fifteen_buckets_or_more` (TC-ROL-03); `test_nothing_to_tell_it_by_is_an_error`; `test_the_forced_bucket` (`"50"` → 50; `"x"`, `"100"`, `"-1"` → `GateError`).
  - The answer: `test_ask_reads_the_percentage`; `test_no_usable_answer` (every mode but `ok`, plus bodies `""`, `"[]"`, `"[" * 4000`, `"\xff"`, `{"percent": true}`, `5.0`, `-1`, `101`, `NaN`, `null`, `"schema": 2` → `None`, and the log line names the cause of each; TC-ROL-16); `test_a_slow_answer_is_given_up` (modes `slow` and `silent`; wherever they run, here and in Task 12, `TIMEOUT_SECONDS` and `TOTAL_SECONDS` are patched to 1); `test_the_request_says_nothing_about_the_computer` (path is `/api/rollout?release=1.7.0.2`; of the headers only host, user-agent `caramos-ota`, accept, accept-encoding and connection); `test_not_connected_goes` (no request, no state file).
  - The decision, one test per row of the table, `subTest` for both columns: `test_row_1` … `test_row_12`, asserting `go`, `reason` and the log line (row 2: `100%` and that the group is not looked at, TC-ROL-12 and 17; rows 6, 9 and 10: the cause). They set `URL_ENV` and give a fake `answer`.
  - Time, bucket 50 throughout: `test_a_landing_down_for_a_day_does_not_open_an_old_rollout` (25% answered yesterday after 30 days of answers, none today → wait, `rollout`); `test_fourteen_days_without_an_answer` (5% on day 0, none from day 1: day 14 → wait, day 15 → go; never answered: 13 days 23 hours after the first request → wait, `rollout-unreachable`, 14 days → go; TC-ROL-14); `test_an_answer_starts_the_count_again` (none for 13 days, then 5%, then none → wait); `test_off_for_months_and_the_first_request_fails` (5% answered 90 days ago, none today → wait, `rollout`; none 14 days later → go; TC-ROL-14 case 3); `test_off_for_months_and_the_landing_answers` (5% now → wait); `test_a_stop_never_expires` (0% answered 60 days ago, none since → wait; another release with no answer goes at once, its count has run since then); `test_a_clock_that_was_ahead` (both times a year in the future, no answer: today → wait and the file says today; 14 days later → go).
  - Across releases (review C1), the landing silent unless said:
    - `test_releases_that_come_faster_than_fourteen_days`: the self-update asks about R1 on day 0, R2 on day 5, R3 on day 10. Day 13 → wait; day 14 → go, with R3; then `up_to_date()`. The same day `PACKAGES` about R3 → go, `HANDOVER` about R3 → wait until day 24. R4 first asked on day 16 → wait, go on day 30.
    - `test_a_series_of_releases_updates_the_machine`: replays a release every 3 days for 60 days, one check a day, bucket 50, `up_to_date()` after each go. The machine takes a release on days 14, 29, 44 and 59, each time the newest one, and its packages the same day. And CaramOS's own 43 releases of 05/10 to 16/12/2026 (their dates in `debian/changelog`, written into the test): the machine updates on 19/10, 05/11, 20/11, 07/12 and 22/12, its packages the same days. Counted per release, it never would.
    - `test_a_usable_answer_starts_the_self_updates_count_again`: R1 unanswered from day 0, 5% on day 10, silence from day 11 → go on day 25, not day 14.
    - `test_only_the_self_update_moves_its_count`: requests of `PACKAGES` and `HANDOVER`, answered or not, leave `self_update_unanswered_since` alone.
    - `test_a_stop_then_a_phased_release_then_silence`: R1 answered 0% on day 0, R2 5% on day 3, silence from day 4 → R2 waits until day 18. And R1 answered 0% on day 0, silence, R2 first seen on day 20 → R2 goes at once, R1 never went.
    - `test_packages_wait_after_an_error`: the self-update goes by row 6 → no `let_through`, `PACKAGES` → wait.
  - The file: `test_a_broken_file_opens_the_self_update_once` (garbage, 5%, bucket 50: `SELF_UPDATE` → go and `rollout.json.corrupt` exists; then `PACKAGES` → wait, `rollout`; TC-ROL-11); `test_a_broken_file_and_silence` (garbage, no answer: `SELF_UPDATE` → go; if that install fails, the next check starts a new count); `test_a_file_that_cannot_be_written`; `test_a_stop_is_written_down_even_after_a_broken_file` (garbage and 0% → wait; no answer the next day → still wait); `test_raising_the_percentage` (5 → 25 for buckets 3, 10, 50; TC-ROL-04); `test_at_most_fifty_releases`; `test_the_wait_is_kept_and_forgotten`; `test_nothing_secret_is_written` (after every kind of decision, neither the file nor the captured log holds the machine id, the address, or the bucket next to the word "bucket"; TC-ROL-05).
  - `test_landing_contract.py`: `test_the_fake_landing_keeps_the_contract` (`problems` is empty) and `test_the_check_sees_a_broken_landing` (each mode but `ok` gives at least one line).
  - The guard against a release without an address: `test_a_release_is_connected` fails when the top entry of `debian/changelog` is `1.7.0-0caramos1` or later (`dpkg --compare-versions`) and `URL` is empty. Test builds (`1.7.0~testN`) sort below and pass. With no address every decision is "go", silently: this test is what keeps a 1.7.0 without a gate from passing CI or building on Launchpad.
- [ ] **Step 2: Run and see them fail. Step 3: Implement** `rollout.py`; its docstring holds the table's rules in words.
- [ ] **Step 4: Run** the unit suite, then the Launchpad-like build (`.github/scripts/launchpad-like-build.sh`, header of the file): the new tests run there, none is skipped.
- [ ] **Step 5: Commit, PR, merge when green.** `[build] caramos-ota rollout gate: percentage per release, 14 days without an answer counted across releases, fake landing for the tests (A12)`.

### Task 4: caramos-ota asks before it updates itself, and reports why it waits (M, stream A)

**Files:**
- Modify: `caramos_ota/cli.py` (`self_update_ota_if_needed`, `do_status`, the help of `--stats`), `caramos_ota/stats.py` (`waiting`, the docstring of `org_id`)
- Test: `tests/test_ota_apt_resilience.py`, `tests/test_daily_count.py`; Create: `tests/test_self_update_gate.py` (not `tests/test_own_apps.py`, which stream B is changing)

**Interfaces (consumes):** `rollout.decide`, `release_of`, `remember_wait`, `forget_wait`, `up_to_date`, `waiting` (Task 3).

**Interfaces (produces):**
- `cli.gate(name: str, *args, default, **kwargs)`: imports `caramos_ota.rollout` inside, calls its function `name`, and returns `default` with a `log_warn` on any exception, `ImportError` and `SyntaxError` too. It is the only way `cli.py` touches that module: for `decide`, `release_of`, `remember_wait`, `forget_wait`, `up_to_date` and `waiting`.
- `cli.self_update_gate(installed: str) -> tuple[str, bool, str]`: `(candidate, go, reason)`.
  - The candidate is known and not above `installed` (`apt.version_ge`): it calls `gate("up_to_date", default=None)` and returns `("", True, "")`. The release that waited was installed by hand, or taken off the PPA.
  - No candidate, or `(none)`: `("", True, "")`, and the state stays as it is. apt could not say, so the count must not start again.
  - Newer: `gate("decide", candidate, asker="self-update", default=None)`; `None`, a gate that could not answer at all, is `(candidate, True, "")`.
- In `self_update_ota_if_needed`, the gate is asked before the block that delays SIGTERM, then:
  - nothing newer: exactly today's command, `["caramos-ota", *repairs]`;
  - go: `forget_wait()`, the machine no longer waits for its turn; then `[f"caramos-ota={candidate}", *repairs]`, so what was decided is what is installed even if another program refreshed APT's lists meanwhile. When the installed version is the candidate, `up_to_date()`, before the restart. After an install that failed the count stays, so the next check goes ahead again instead of starting 14 new days, also with a newer release;
  - wait: caramos-ota is not in the command. `finish_interrupted_dpkg()` runs; `repairs` are installed when there are some (a failure is only logged), else `repair_dpkg()` when `broken_packages()` is not empty (today's install of the engine did that on the way); `update_installed_app_center()` runs; `remember_wait(release, reason)`, the release from `gate("release_of", candidate, default=candidate)`; prints `CaramOS <release> goes out in stages; this computer waits (<reason>).`; returns without restarting the engine, and the check goes on with exit code 0.
- The gate is asked by every run: the timer's check, the Update Center's check, `sudo caramos-ota`. Nothing here passes `manual`.
- `tests/test_own_apps.py` runs the self-update without replacing `candidate_version`. Task 6 adds that replacement; until then the test asks the host's apt, which knows no caramos-ota in CI.
- `stats.waiting(version, path=None, rollout_file=None)`: today's answer first (the last automatic try); when that is `None`, the gate's `waiting()` while its release, cut at `~`, is newer than `version`. `rollout` is imported inside, after today's answer was read, so a broken gate cannot hide it.
- `caramos-ota --status` gains `Next version:         <release> waits (<reason>)` while one waits.
- The help of `--stats` names everything the count sends. Since 1.5.4.1 it has said "the CaramOS version and the edition, nothing else", which is not true. It becomes: "Turn the daily count of CaramOS computers in use on or off (on, the default: the daily check sends a number that changes every day, the CaramOS version, the edition, whether the computer is in a Computer Lab or in CaramOS Business, its role there and a group number that also changes every day, and why a newer version is not installed yet; nothing else)". `FIELD_WORDS` (Task 2) checks it as it checks the settings file.
- The docstring of `stats.org_id` claims a little too much about a business (review of Task 2). Its last sentence becomes: "A business's group is the fingerprint of its admin's key, 64 bits, too many to try: by this number, only someone who knows it (anyone on the company's network can) links the business's days." Words only.

- [ ] **Step 1: Write the failing tests.** `test_self_update_gate.py` patches `cli`'s `installed_version`, `candidate_version` and `install_packages`, and `rollout.decide`:
  - `test_nothing_newer_asks_nobody` (`decide` not called; the command is `["caramos-ota"]`; what an earlier check left is gone);
  - `test_an_unknown_candidate_changes_nothing` (`""` and `"(none)"`: today's command, the state file byte for byte the same);
  - `test_go_installs_exactly_the_version_that_was_decided` (`["caramos-ota=1.7.0.2-0caramos1"]`, then `up_to_date()`, then the re-exec);
  - `test_a_failed_install_keeps_the_count` (no answer for 14 days, the install fails on three checks: each one tries, `self_update_unanswered_since` is unchanged, `waiting()` is `None`; then a newer release: it is tried at once; the install works: the count is gone);
  - `test_wait_installs_nothing_and_the_check_goes_on` (no install, no `execv`, the App Center step ran, `waiting()` gives `("1.7.0.2", "rollout")`, no `SystemExit`);
  - `test_wait_still_repairs` (Lotus unfinished → `["fcitx5-lotus"]`; another package unfinished → `repair_dpkg`);
  - `test_a_gate_that_raises_lets_the_update_through` (each of `decide`, `forget_wait`, `up_to_date` and `release_of` raising in turn → the command is `["caramos-ota=1.7.0.2-0caramos1"]`);
  - `test_the_engine_starts_without_its_new_modules`: a fresh `python3` in which importing `caramos_ota.rollout`, `.release_packages`, `.machine` or `.unfinished` raises `SyntaxError`, one at a time and all together; `import caramos_ota.cli` works, the self-update installs `caramos-ota=1.7.0.2-0caramos1`, `do_status` and `stats.waiting` do not raise. The four names are in the test from the start, also while a module does not exist yet, so Tasks 6 and 15 cannot break the rule unnoticed;
  - `test_the_update_center_and_the_timer_ask_the_same` (`main(["--check"])` and `main(["--upgrade", "--yes"])` both reach the gate with `asker="self-update"`, no `manual`);
  - `test_a_hold_keeps_the_failed_try` (state.json has a failed try of 1.7.0.1; the self-update of 1.7.0.2 is held → `state["auto_update"]` unchanged, `auto_update.skip_reason` still says `failed-before`, `stats.waiting` says `failed`).
  - `test_daily_count.py`: `test_a_version_that_waits_its_turn` (`rollout`, `rollout-unreachable` in the report; nothing once `/etc/caramos-release` has reached the release; `1.7.0~test5` counts as newer than `1.5.4.12`; a broken `rollout.json` → no `wait`); `test_the_help_names_every_field` (each of `FIELD_WORDS` is in the help of `--stats`, line breaks and spaces evened out; a new field without words fails it).
- [ ] **Step 2: Run and see them fail. Step 3: Implement**; the existing self-update tests keep their expectations where nothing is newer, and expect `caramos-ota=<candidate>` where it is.
- [ ] **Step 4: Run** the unit suite. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: the self-update waits for its turn, and a broken gate never stops it`.

### Task 5: The list of PPA packages of a release (M, stream B)

**Files:**
- Create, in `packages/caramos-ota/`: `caramos_ota/ppa_packages.json`, `caramos_ota/release_packages.py` (under `usr/lib/python3/dist-packages/`), `tools/ppa-packages.py`, `tests/test_release_packages.py`
- Create, at the repository root: `tools/qa/tests/test_ppa_package_list.py`

**Interfaces (produces):**
- `ppa_packages.json` (inside the Python package, so `debian/install` needs no new line; keys sorted):
  - `"schema": 1`;
  - `"with_this_release"`: the six binaries of `caramos-desktop`;
  - `"packages"`: name → version, every other package of the main PPA for noble amd64, without `caramos-ota` and `caramos-app-center`;
  - `"may_remove"`: package that an upgrade may remove → the listed package whose upgrade needs it; `{}` today.
- `release_packages.ReleasePackages` (frozen: `with_this_release: frozenset[str]`, `versions: dict[str, str]`, `may_remove: dict[str, str]`), `ReleasePackagesError(ValueError)`, `load(path: Path | None = None) -> ReleasePackages` (`LIST_FILE` read when called), `listed(packages: ReleasePackages, name: str, engine: str) -> str | None`: the newest version allowed here, `engine` (the installed version of the caramos-ota package) for `with_this_release`, `None` for a name that is not listed. `load` refuses a wrong form, an invalid package name or version, a `may_remove` that names `caramos-ota`, a `caramos-desktop-*` or a `mint-meta-*` package, or whose value is not listed.
- `packages/caramos-ota/tools/ppa-packages.py --write | --check [--packages-file FILE] [--set NAME=VERSION ...]`: reads the PPA's `Packages.gz` (or `FILE`, for tests), keeps `may_remove` as it is, writes the list, or compares and exits 1 with one line per difference. `--set` is for a package that is not Published yet. The version script calls it in the release tooling plan (TC-PKG-05's "Từ GĐ4a").

- [ ] **Step 1: Write the failing tests.** `test_release_packages.py`: `test_the_shipped_list_loads` (and holds `fcitx5`, `xfdesktop4`, `caramos-business`, not `caramos-ota`); `test_desktop_packages_follow_the_engine` (`listed(..., "caramos-branding", "1.7.0~test5-0caramos1")` is that version); `test_an_unlisted_package_has_no_version`; `test_bad_lists_are_refused` (one `subTest` per rule above); `test_write_from_a_packages_file`, `test_set_wins`, `test_check_names_each_difference`, `test_write_keeps_may_remove`. `test_ppa_package_list.py` (CI job `qa-tools`, whole repository): `with_this_release` equals the binaries of `packages/caramos-desktop/debian/control`.
- [ ] **Step 2: Run and see them fail. Step 3: Implement**, then write the list from the real PPA (`--write`; on 22/12 it has 27 names besides the seven of `caramos-ota` and `caramos-desktop`).
- [ ] **Step 4: Run** the unit suite and `python3 -B -m unittest discover -s tools/qa/tests -t tools/qa -p 'test_ppa_package_list.py'`. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota lists the PPA package versions of its release (design 4.1.3)`.

### Task 6: PPA packages upgrade by the list, with the gate, and never pull more than it allows (L, stream B)

Merged after Tasks 3 and 5.

**Files:**
- Modify: `caramos_ota/own_apps.py`, `tests/test_own_apps.py`, `tests/test_ppa_packages.py`

**Interfaces (consumes):** `rollout.decide(version, asker="packages")`, `release_packages.load`, `listed`, `apt.install_packages(packages, *, no_remove)`. `cli.py` loads `own_apps` when it starts, so `rollout` and `release_packages` are imported inside the functions that use them, within `update_installed_own_apps`'s own `try`.

**Interfaces (produces):**
- `@dataclass(frozen=True) class Upgrade: name: str; installed: str; offered: str`, `spec` → `"name=offered"`.
- `ppa_package_names(lists_dir: Path | None = None, ...)` reads `APT_LISTS_DIR` when called, not when defined (Task 12 needs it).
- `upgradable_own_apps(..., allowed: Callable[[str], str | None]) -> list[Upgrade]`: as today, and `offered` must not be above `allowed(name)`. Otherwise one log line, `<name> <offered> is on the PPA, but this caramos-ota does not list it: not updated (<installed>)`.
- `@dataclass(frozen=True) class Simulation: ok: bool; installs: dict[str, str]; removes: frozenset[str]`; `simulate(specs: list[str]) -> Simulation`: `apt-get -s install --yes -- <specs>` in English, without `--no-remove` (with it, apt prints no `Remv` line). Checked on 22/12 with noble's apt and the real PPA: `Inst fcitx5 [old] (new CaramOS Packages:24.04/noble [amd64]) []` and `Remv fcitx5 [old]`; exit code 100 for a version that is gone, a conflict, or a held package that would change. The text after the version is the PPA's label, which anyone can edit on Launchpad: read only names and versions, architecture suffix cut.
- `refusal(simulation, asked: set[str], packages: ReleasePackages, engine: str, ppa: dict[str, str]) -> str`: `""` when the transaction may run. It may not when it is not `ok`; when it installs or changes `caramos-ota` or `caramos-app-center`; when it installs a PPA package (`ppa`: name → the PPA's candidate) at that candidate above its listed version, or one that is not listed; when it removes a package that `may_remove` does not name for a package in `asked`.
- `update_installed_own_apps`: find; nothing → return, no request. Then `decide(<installed version of the caramos-ota package>, asker="packages")`: on wait, log `CaramOS packages wait: <reason> (<why>)` and return `[]`. Then the set in one transaction (simulate, refuse or install); if it is refused or fails, each package alone, the same way. The install uses `--no-remove` unless the simulation removes something allowed. The auto marks are put back as today. The version asked about is the package's, not `PRODUCT_VERSION`: a test build's `PRODUCT_VERSION` is the branch's.

- [ ] **Step 1: Write the failing tests** (every command injected):
  - `test_a_package_goes_up_to_the_listed_version_only` (0.4.2 installed, 0.4.3 offered: listed 0.4.2 → not touched and the log says so; listed 0.4.3 → `caramos-business=0.4.3`; TC-ROL-15); `test_an_unlisted_package_stays`; `test_an_older_offer_than_the_list_is_taken`;
  - `test_nothing_to_upgrade_asks_nobody`; `test_the_gate_holds_the_packages` (wait → no simulation, no install); `test_a_broken_gate_holds_the_packages` (`decide` raises, or `rollout` cannot be imported → `[]`, one error line, no exception); `test_the_gate_is_asked_about_the_installed_engine` (`1.7.0~test5-0caramos1`, `asker="packages"`);
  - `test_the_engine_is_never_pulled_in` (a simulation with `Inst caramos-ota` → refused, then each alone; TC-ROL-13); `test_a_dependency_above_the_list_is_refused`; `test_a_new_ubuntu_dependency_is_fine`;
  - `test_a_named_removal_is_allowed` (`may_remove = {"old-plugin": "xfce4-caramos-plugin"}`: with the plugin in the set the install runs without `--no-remove`); `test_an_unnamed_removal_is_refused`; `test_a_named_removal_for_another_package_is_refused`;
  - `test_one_bad_package_does_not_stop_the_others`; `test_simulation_is_read` (the lines above, a `:i386` name, a new package without `[old]`); a broken list → `[]`, one error line; the existing tests on held, unfinished, absent and automatic packages stay green with `Upgrade`; `test_the_self_update_leaves_them_to_the_new_engine` replaces `cli.candidate_version` too.
- [ ] **Step 2: Run and see them fail. Step 3: Implement**; the module docstring replaces "Phase 4a adds the per-release list" by the rules.
- [ ] **Step 4: Run** the unit suite. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: PPA packages follow the release's list and its rollout; named removals`.

### Task 15: After a cut, the CaramOS set is repaired, and caramos-ota can always update (L, stream B)

Merged after Tasks 4 and 6, before Task 12. A power cut or a killed dpkg leaves the package it was unpacking half-installed: `iHR` in `dpkg-query`'s `${db:Status-Abbrev}`, its files a mix of two versions, a configuration file perhaps only there as `<file>.caramos-adopt` (plan-phase-2b, Task 2). The `caramos-desktop` packages depend on each other with `(= version)` and are unpacked in one dpkg run, so a cut also leaves some of them new and some old. apt then refuses every install, caramos-ota's own update included.

**What happens today.** Tried on 22/12 with noble's apt 2.8.3 and dpkg, in a container without network, on small packages with the dependencies of the real ones; an upgrade from 1 to 2, SIGKILL to dpkg in a preinst, or two packages unpacked by hand. "Same" and "next" is the release the PPA offers for the set.

| Cut while unpacking | branding, common, settings, meta afterwards | `apt-get check`, same / next | caramos-ota's own update today, same / next | What repairs the set, same / next |
|---|---|---|---|---|
| `caramos-branding` | 1 `iHR`, 2 `ii`, 2 `ii`, 2 `iU` | exit 0 / 100 | works / fails | `--reinstall` / with caramos-ota's next version |
| `caramos-settings-common` | 1 `ii`, 1 `iHR`, 2 `iU`, 2 `iU` | 100 / 100 | fails / fails | `--fix-broken` / same as above |
| the edition's settings | 1 `ii`, 1 `ii`, 1 `iHR`, 2 `iU` | 100 / 100 | fails / fails | same |
| the meta | 1 `ii`, 1 `ii`, 1 `ii`, 1 `iHR` | 100 / 100, names no package | fails / fails | same |
| between two packages | 2 `ii`, 2 `ii`, 1 `ii`, 1 `ii` | 100 / 100 | fails / fails | same |
| an Ubuntu update of a package that caramos-ota needs (`pkexec`), before its library | the set is whole; `pkexec` is new and `iU`, its library old | 100, names `pkexec` | fails | not CaramOS's to repair: caramos-ota goes in with dpkg alone |

With the rule below, the ten cuts of the set all end in one check with the four packages `ii` at one version and the newer caramos-ota installed. Also seen:
- `dpkg --configure -a` clears dpkg's journal, configures what is `iU` and runs the script of an `iF` package again. It does nothing for `R`. For the cut between two packages `dpkg --audit` prints nothing: only `apt-get check` sees it.
- **A package that stands alone** (`caramos-business`) with `R`: `apt-get install <package>` installs it when the PPA offers another version than the recorded one. When they are the same, which is what a cut fresh install leaves, apt says "already the newest version" and does nothing without `--reinstall`. Any other install takes its newer version along, and nothing can hold it.
- **The App Center** with `R`, which no repository offers: apt refuses everything ("needs to be reinstalled, but I can't find an archive for it"), and the self-update stops before the step that could repair it. That is so on every 1.x machine today. `dpkg --install` of its `.deb` repairs it, also while the set is broken.
- `iF`, a script that fails: exit code 100 on every install though the other packages went in, and `own_apps` skips the package for good, so **a fixed newer version never reaches it**.
- While dependencies are broken, apt adds nothing that the command does not name. `apt-get install caramos-ota=<new>` with a new dependency fails, and `dpkg --install` leaves it `iU`. Hence the frozen `Depends` below.
- caramos-ota depends on `systemd`, `python3`, `kmod`, `pkexec` and others that Ubuntu ties to their libraries with `(= version)` and updates often. While one of them is broken, `dpkg --install` of a new caramos-ota leaves it `iU`; with `--force-depends` it ends `ii`, and the `apt-get --fix-broken install` that later repairs the other package finds nothing wrong with it. The caramos-ota that is running lives with the same broken package.
- dpkg does not respect `apt-mark hold` when it is given the file: the held package goes up.
- `apt-get download caramos-ota=<new>` followed by dpkg worked in every case of the table where apt refuses, and with a foreign broken package, a held package of the set, and a set that nobody offers any more.

**Files:**
- Create: `caramos_ota/unfinished.py`, `tests/test_unfinished.py`, `tests/test_install_alone.py`; `packages/caramos-desktop/tests/apt_root.py`, `packages/caramos-desktop/tests/test_apt_repair.py`
- Modify: `caramos_ota/apt.py` (`run_command`, `install_packages`, two new functions), `caramos_ota/own_apps.py`, `caramos_ota/app_center.py` (`update_app_center`), `caramos_ota/cli.py`; `tests/test_ppa_packages.py`, `tests/test_self_update_gate.py`

**Interfaces (consumes):** `own_apps.ppa_package_names`, `candidate_from_ppa`, `simulate`, `refusal`, `auto_installed`, `mark_auto` (Task 6); `release_packages.load`; `apt.finish_interrupted_dpkg`, `repair_dpkg`, `is_installed`; `auto_update.apt_busy`; `cli.self_update_gate` (Task 4).

**Interfaces (produces): the last way in.** It uses nothing of `unfinished`, so a mistake in the repair can still be corrected by an update.
- `apt.run_command(..., cwd: Path | None = None)`.
- `apt.install_file(deb: Path, name: str, version: str) -> bool`: installs one file with dpkg when apt cannot.
  1. It asks only about the clauses of the file's `Pre-Depends` and `Depends` that the installed version of the same package does not have (`dpkg-query -W -f='${Pre-Depends}, ${Depends}'`, compared as text with the spaces evened out). What the installed version has too does not stop it, whatever the state of that package: the version that is running lives with it. With frozen `Depends` nothing is left to ask for caramos-ota.
  2. A clause that is new must be met by a package that is `ii` (versions with `dpkg --compare-versions`; one alternative of `a | b` is enough; a name that another package only provides counts as missing). If one is missing it does nothing, says which in the log, and returns `False`.
  3. `dpkg --force-depends --install` with `DPKG_NONINTERACTIVE_OPTIONS`; `True` when dpkg says `ii` at `version`.
- `apt.install_alone(name: str, version: str) -> bool`: `apt-get download <name>=<version>` in a new temporary folder, never with `--allow-unauthenticated` (apt checks the file against the PPA's signed lists). It goes on only after exit code 0, and only with the file of the expected name, `<name>_<version>_all.deb` (a `:` in the version is `%3a`): apt leaves a wrong file there as `<file>.FAILED`. Then `install_file`.
- In `self_update_ota_if_needed`, whenever apt's install failed, `is_installed("caramos-ota", candidate)` is false, apt is not busy and `own_apps.held_packages()` does not name caramos-ota: `install_alone("caramos-ota", candidate)`. If it worked: a warning that names the broken packages, then the restart as usual, and the new engine repairs the set by its own list in the same check. If not: today's error. The gate has already said go here; on "wait" no command names caramos-ota. A hold is a choice someone made, for example to freeze a school lab, and dpkg would overrule it: one log line says that caramos-ota is on hold, then today's error.
- **caramos-ota's `Depends` are frozen from 1.7.0**: `test_depends_are_frozen` in `test_apt_repair.py` compares the `Pre-Depends` and `Depends` of the built `.deb` (`CARAMOS_OTA_DEB`) with a list in the test. `debian/control` is not enough: its `${misc:Depends}` stands for what debhelper adds when it builds. What a later version needs besides goes into `Recommends`, and caramos-ota works without it.

**Interfaces (produces): the repair.**
- `apt.install_packages(packages, *, no_remove=False, reinstall=False, downloaded_only=False, fix_broken=False)` and `own_apps.simulate(specs, *, reinstall=False, downloaded_only=False, fix_broken=False)`: they add `--reinstall`, `--no-download`, `--fix-broken` (then `packages` is empty). Without them the commands are those of Tasks 4 and 6. `own_apps.refusal(..., free: frozenset[str] = frozenset())`: names that may go above their listed version; caramos-ota may change only when it is one of them.
- `unfinished.states() -> dict[str, tuple[str, str]]`: package → (abbreviation, recorded version), from one `dpkg-query`, only for packages whose second letter is one of `HUFWt` or whose third is `R`. The recorded version of a half-installed package is the one it had before.
- `unfinished.dependencies() -> tuple[bool, frozenset[str]]`: `apt-get -o Debug::NoLocking=1 check` in English: whether it exits 0, and the packages that its lines ` <name> : ` name. It took 2 s on a computer with 2,620 packages.
- `unfinished.repair(*, downloaded_only: bool) -> tuple[bool, dict[str, str]]`: whether something of CaramOS was broken; and what has to go in together with caramos-ota's next version, name → version. Never raises.
  1. `auto_update.apt_busy()` → `(False, {})`: while another program installs, a package can look half-installed.
  2. `finish_interrupted_dpkg()`: apt refuses everything while dpkg's journal is there.
  3. The App Center with `R`, not with `downloaded_only`: `app_center.update_app_center(reinstall=True)` takes the signed release also when it is not newer than the recorded version, and installs it with `install_file`.
  4. Look: `states()` and `dependencies()`. When neither names caramos-ota or a package of the PPA, stop here with `(False, {})`, or `(True, {})` when the App Center had `R`: a driver that never builds is not tried again at every check. Otherwise `repair_dpkg()` once, and look again.
  5. The dependencies are broken → the set: simulate with `fix_broken=True`, ask `refusal` with no package asked for, then `install_packages([], fix_broken=True, no_remove=True, downloaded_only=...)`.
  6. They are whole, and a package of the PPA still has `R` → that package: simulate `<name>=<offered>` with `reinstall=True`, ask `refusal` with `free={name}`, install with `no_remove=True`, put the auto mark back. Not for a held one, one whose desired state is removal (`rH`), or one that Ubuntu offers in a newer version: a log line.
  7. caramos-ota with `R` is left to the self-update; when the PPA offers another version of it, it is in the result.
- **What `--fix-broken` may do:** install, reinstall and upgrade packages of the PPA up to their listed version; and bring in from Ubuntu or Mint what the simulation lists for them, when `apt-get check` names no broken package but CaramOS's.
- **What it may not do:** remove a package; change caramos-ota or the App Center; go above the list; change anything outside the PPA while a package of someone else is broken too, because that repair is not CaramOS's to decide; run while apt is busy.
- **When the simulation asks for more, or fails:** nothing is changed, and one line says `CaramOS packages are broken (<names>); not repaired now: <why>`. Then:
  - `refusal` has no objection once caramos-ota and every package of the PPA are `free`: the next release can repair it. The result names **every** package of the simulation but caramos-ota, at the version it lists, those of Ubuntu too;
  - anything else (a removal, a package on hold, one that nobody offers, someone else's broken package): not in the result, tried again at each check. caramos-ota does not skip its turn for it, and when its turn comes it goes in by the last way.
- **No gate is asked** up to the listed version, also when the release stands at 0%: the machine had already begun with it, and the old version is no longer on the PPA.
- **Without network** the first call works with the package lists and the `.deb` files that apt already has: after a power cut they are still in `/var/cache/apt/archives` (tried: the cuts inside a package were all repaired this way). When a file is missing nothing changes, and `apt_update` stops the check as today.

**In `cli.py`:**
- `cli.repair_unfinished(*, downloaded_only: bool) -> tuple[bool, dict[str, str]]`: imports `unfinished` inside, holds SIGTERM (`finishing_before_stopping`), and gives `(False, {})` with a `log_warn` on any exception. In `--check` and `--upgrade`, never in a dry run: before `verify_repo()` and `apt_update()` with `downloaded_only=True`; and, only when that call found something, again at the start of the self-update and at the start of `update_own_apps()`, where the new caramos-ota's list counts.
- `cli.self_update_gate(installed, *, repair: bool = False)` passes `manual=repair` to `decide`; `repair` is true when the result names a package. So such a machine does not wait for its turn, but a stop holds it. The price: until the fixed release is there, apt refuses everything else on it too, security updates included.
- On go, the command is `caramos-ota=<candidate>`, Lotus's repairs, and each `<name>=<version>` of the result, with `no_remove=True` when there are any; their auto marks are put back. With nothing newer, the result is not used: apt could not take those packages without caramos-ota. caramos-ota itself with `R` and nothing newer: `reinstall=True`.
- `own_apps.upgradable_own_apps` also takes a package in state `iU` or `iF` when the PPA offers a newer listed version, as an upgrade like any other, gate included: the way a release repairs its own broken script. Which packages went in is read from dpkg, not from apt's exit code, which is 100 as soon as any package on the machine is unconfigured.

- [ ] **Step 1: Write the failing unit tests**, every command injected, with the outputs of the table above.
  - `test_install_alone.py`: `test_the_file_goes_in_with_dpkg` (download, dependencies, `dpkg --install`, `ii` at the version); `test_a_missing_dependency_stops_it_before_dpkg` (a clause the installed version does not have: a name not installed, one that is `iU`, a version too old, an alternative, a name only provided; a clause it has too goes in, whatever the state of that package, with `--force-depends`); `test_apt_refuses_and_caramos_ota_goes_in` (`install_packages` fails → the file → the restart, and the warning); `test_it_needs_no_other_new_module` (`unfinished` raises `SyntaxError` → still goes in); `test_not_while_apt_is_busy`; `test_not_on_wait`; `test_a_hold_on_caramos_ota_is_kept` (no download, no dpkg, the log line, today's error); `test_a_failed_download_is_todays_error` (exit code 100, also with a file there; only `<file>.FAILED`; a file of another name).
  - `test_unfinished.py`: `test_nothing_unfinished_costs_two_commands`; `test_states_are_read` (`iHR`, `hHR`, `rH`, `iU`, `iF`, `iW`, `it`, an `:i386` name; `ii` is left out); `test_apt_get_check_is_read` (names, none, an `:i386` name); `test_all_installed_but_apt_disagrees` (the cut between two packages → `--fix-broken`); `test_a_package_of_someone_else_is_left_alone` (a driver in `iF`: no `dpkg --configure -a`, no apt, `(False, {})`); `test_busy_apt_does_nothing`; `test_the_journal_comes_first`; `test_no_gate_is_asked`; `test_a_cut_fresh_install_needs_reinstall`; `test_what_fix_broken_may_not_do` (one `subTest` per rule above: nothing changed, the log line, `(True, {})`); `test_it_waits_for_the_next_release` (caramos-ota or a package above the list → every name of the simulation, a new Ubuntu dependency among them, not caramos-ota); `test_held_removed_and_ubuntus_are_left_alone`; `test_downloaded_only` (`--no-download` in every apt command, no App Center); `test_a_half_installed_app_center` (its signed release, with dpkg, though its version is the recorded one; before the set); `test_a_repair_that_raises_is_no_error_of_the_check`.
  - `test_self_update_gate.py`: `test_a_broken_set_does_not_wait_its_turn` (5%, bucket 50 → go, every name in the command, the auto marks back; 0% → wait, no command); `test_what_the_next_release_cannot_repair_waits_its_turn`; `test_a_half_installed_engine` (newer offered → go; the same version → `--reinstall`); `test_the_order_of_a_check` (repair without network, `apt_update`, repair, self-update, repair, packages; and only the first when nothing was broken).
  - `test_ppa_packages.py`: `test_a_package_whose_script_fails_takes_the_fixed_version` (`iF`, newer and listed → in the set; the gate says wait → not); `test_what_went_in_is_read_from_dpkg` (exit code 100, dpkg says `ii` at the new version → reported as updated).
- [ ] **Step 2: Run and see them fail. Step 3: Implement.**
- [ ] **Step 4: The real apt.** Every test above fakes apt, which is how the first version of this task got its rule wrong. `test_apt_repair.py` runs `unfinished.repair`, the self-update and `install_alone` against the real `apt-get` and dpkg, without root, in the CI job **`desktop-scripts`** (`make -C packages/caramos-desktop test`): it has `fakeroot` and builds the packages already. Not in caramos-ota's own suite, which runs without `fakeroot` and in every Launchpad build; this takes a few minutes (the prototype needed 9 s a case, most of it to make the state).
  - `apt_root.py` makes the root: a temporary folder with `var/lib/dpkg/{info,updates,triggers}`, an empty `status`, apt's own folders, and an `APT_CONFIG` file: `Dir "<root>"; Dir::Etc::parts "<root>/etc/apt/apt.conf.d"; Dir::Etc::main "/dev/null"; Dir::State::status "<root>/var/lib/dpkg/status"; Dir::Bin::dpkg "<wrapper>"; Debug::NoLocking "1"; APT::Sandbox::User ""; Dpkg::Use-Pty "0"; APT::Architectures { "amd64"; };`. First in `PATH`: `dpkg` (`--root=<root> --force-not-root --force-script-chrootless`) and `dpkg-query` (`--admindir=<root>/var/lib/dpkg`). `apt-get`, `dpkg` and `apt-mark` run under `fakeroot`. The modules' paths point into the root (`apt.DPKG_UPDATES`, `own_apps.APT_LISTS_DIR`, `release_packages.LIST_FILE`), and `auto_update.apt_busy` says no.
  - The packages: the six real `.deb` files and the caramos-ota of `dist/`, taken apart and packed again as releases 1, 2 and 3 (`Version` and `(= version)` changed); in each preinst a first line that kills dpkg (`kill -9 $PPID`) when a file in the root names the package; everything they need from Ubuntu or Mint as empty packages, one of caramos-ota's with a library tied to it by `(= version)`. The PPA is a `file:` repository whose path contains `ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu`, so that `ppa_package_names` finds it. For the test without network it is a server on `127.0.0.1` that is stopped.
  - Two traps: remove `pkgcache.bin` and `srcpkgcache.bin` before every apt call (apt compares whole seconds and trusts a cache of the same second); and with `Debug::NoLocking` apt does not notice dpkg's journal, so assert that the code finished it. Prepare the root once and copy it for each case.
  - `test_the_ten_cuts`: the five places, with the PPA at the same release and at the next, a newer caramos-ota there each time. Before: `apt-get -s install caramos-ota=<new>` fails in nine of the ten (or the state is not the one we mean). After one check: the set `ii` at one version, the new caramos-ota, `apt-get check` exits 0, another package installs, nothing was removed, the adopted file is there and no `*.caramos-adopt`.
  - `test_caramos_ota_updates_whatever_the_rest_is_like` (the constraint): the same ten states with `unfinished.repair` made to raise; and with it, a foreign package apt wants to remove, one of the set on hold, a set that nobody offers any more, the App Center with `R`, and one of caramos-ota's own dependencies unpacked new while its library is still old: each time the new caramos-ota is `ii` after one check. That last one is repaired afterwards with `apt-get --fix-broken install`, and caramos-ota stays `ii`. Then the repair is switched on again, and the ten sets are whole after the next check.
  - `test_the_other_states`: 0% (nothing goes in, the log says why); a set that gained a dependency from Ubuntu, same release and next; caramos-ota cut together with the set; caramos-ota on hold (it stays at its version, with the set whole and with it cut); a stand-alone package, a cut upgrade and a cut fresh install; without network, with the files and without them.
  - `test_depends_are_frozen`.
- [ ] **Step 5: Run** both suites. **Step 6: Commit, PR, merge when green.** `[build] caramos-ota repairs a CaramOS set that a power cut broke, and can always install its next version (design 4.1.3)`.

### Task 7: Background system updates leave CaramOS packages alone (S, stream C)

**Files:**
- Modify: `caramos_ota/system_update_plan.py`, `caramos_ota/system_update_apt.py`
- Test: `tests/test_system_update_plan.py`

**Interfaces (produces):**
- `Pkg` gains a last field `from_caramos_ppa: bool = False`; `CARAMOS_PPA = "caramos-ppa"`; `_blocker` returns it right after `PROTECTED`, for ordinary and kernel packages.
- `system_update_apt.from_caramos_ppa(version) -> bool`: `constants.PPA_PATTERN` is in one of the version's addresses (`Version.uris`), the text the OTA path looks for in `apt-cache policy`. So both paths agree on the main PPA, the test PPA and a school's apt-cacher-ng, which puts its own host in front (changed 22/12 after the review: the first rule compared the site and the origin). A version that Ubuntu also carries counts as the PPA's, like `own_apps.candidate_from_ppa`.
- `build_packages` marks the PPA's packages, and does not put them into the "all together" marking. An upgrade of another package that would change an **installed** one is not clean: `_all_remove_nothing` returns `False`, and the upgrade is skipped as `would-remove`, with `needs <names> from the CaramOS PPA` in the log. A PPA package that is not installed yet never holds an upgrade back (ruling of 22/12: the OTA path installs no new package, so the upgrade, perhaps a security fix, would wait for ever; the price is that such a package can come in outside the rollout).
- One such upgrade must not send every other one to the slow check (a comment in the code measured 8 minutes for 523 packages on a 2 GB machine). When the "all together" marking is spoiled only by PPA packages, the upgrades that pull them are taken out, those with a dependency on a PPA package that no installed version satisfies (`Dependency.installed_target_versions` empty), and the rest is marked together once more. Only when that is not clean either does the one-by-one check run.

- [ ] **Step 1: Write the failing tests**: `test_ppa_packages_are_left_to_the_ota` (both phases: skipped with `caramos-ppa`, an Ubuntu package beside them is installed; TC-ROL-10, TC-OTA-06); `test_both_ppas_and_no_other` (main, test, another Launchpad PPA, Ubuntu, a fake origin without `site`); `test_an_ubuntu_upgrade_that_pulls_a_ppa_package_waits` (an installed one); `test_ppa_packages_do_not_slow_the_check` (one that conflicts does not make `_all_remove_nothing` false); `test_one_puller_does_not_slow_the_others` (400 upgrades, one pulls a PPA package: `_removes` is called for that one at most).
- [ ] **Step 2: Run and see them fail. Step 3: Implement**; the plan's docstring gets the rule under "What never installs here".
- [ ] **Step 4: Run** the unit suite. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: background system updates leave every CaramOS PPA package to the OTA path (design 4.1.3)`.

### Task 8: A migration can say "not yet" (L, stream D)

**Files:**
- Create: `caramos_ota_update/pending.py`, `tests/test_pending_outcome.py`
- Modify: `caramos_ota_update/{runner,state,cli,ledger}.py`, `caramos_ota/auto_update.py` (`install`), `MIGRATIONS.md`
- Test: also `tests/test_boot_update.py`, `tests/test_auto_update.py`

**Interfaces (produces; 4b's handover step uses them):**
- `pending.MigrationPending(reason: str, detail: str = "")`, an `Exception` with `.reason`, `.detail`; `ValueError` when `reason` is not in `auto_update.REASONS`. A timestamp migration raises it from `run()` before it changed anything, or when running again is safe.
- Runner: the step is not recorded in the ledger; the steps after it run; when the plan ends with at least one pending step, `update_release_file` is not called, the transaction is closed by `state.mark_transaction_pending(*, transaction_id: str, pending: list[dict[str, str]])` (status `pending`, `"pending": [{"id", "reason", "detail"}]`, `current_migration` `None`), and `run()` raises `MigrationsPending(MigrationRunnerError)` with `.items`. A failure later in the plan wins; so does the time limit (`EXIT_LATER`). `MigrationPending` from a legacy migration is a failure: the chain of versions cannot skip a step.
- `ledger.load_ledger`, `save_ledger`, `bootstrap_ledger` and `mark_applied` take `path: Path | None = None` and read `MIGRATION_LEDGER_FILE` when called, not when defined (Task 12 needs it); callers are unchanged.
- `caramos_ota_update.cli` returns `EXIT_PENDING`, and prints `Waiting: <id>: <reason>` for each step (no "error" or "failed" in it: the Update Center reads such words as an error).
- `auto_update.pending_reason() -> str`: the reason of the first pending step of the newest transaction in `state.json`, `""` when there is none or it is not in `REASONS`.
- `auto_update.install` on `EXIT_PENDING`: `record(SKIPPED, update, pending_reason())`; no `write_result`, so no notification; `clear_boot_flag()`; returns `EXIT_RETRY` for a reason in `RETRY` in the daily run, `EXIT_OK` otherwise.

- [ ] **Step 1: Write the failing tests.**
  - `test_pending_outcome.py`, a runner over a temp folder of three small timestamp migrations: `test_the_steps_after_it_run` (2nd pending: the ledger has 1 and 3, not 2); `test_the_version_stays`; `test_the_next_run_tries_it_again` (2nd now succeeds → ledger complete, version written, exit 0); `test_a_failure_after_it_wins`; `test_the_time_limit_wins`; `test_a_legacy_step_cannot_wait`; `test_an_unknown_code_is_a_bug` (`MigrationPending("later")` → the migration fails); `test_the_transaction_keeps_the_reason`; `test_exit_code_eleven`.
  - `test_auto_update.py`: `test_three_checks_in_a_row_that_wait` (three `run()` with exit code 11 → `skipped`/`rollout` each time, no result file, no `failed-before`, version unchanged; TC-OTA-07); `test_a_busy_apt_is_tried_in_fifteen_minutes`.
  - `test_boot_update.py`: `test_a_pending_step_at_start_leaves_no_flag` (`boot_run` with exit code 11 → no `BOOT_FLAG`, no `BOOT_GAVE_UP`; four such starts in a row never give `gave-up`).
- [ ] **Step 2: Run and see them fail. Step 3: Implement**; `MIGRATIONS.md` gets a section "Bước chưa làm được: kết quả chờ" (when to raise it, the codes, what happens next).
- [ ] **Step 4: Run** the unit suite. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota runner: a third outcome, pending (design 4.5)`.

### Task 9: The Update Center's page for an update that waits (S, stream D)

**Files:** Modify: `caramos_ota_notifier/{constants,app,ui}.py`, `po/caramos-ota/*`; Test: `tests/test_notifier_controller.py`, `tests/test_notifier_ui_static.py`

**Interfaces:** `constants.PENDING = "pending"`, `UPDATE_PENDING = EXIT_PENDING`; `upgrade_outcome(11)` → `PENDING`; icon `emblem-synchronizing-symbolic`; no Ask for help, no Try again, only Close; the stage line is "Not everything could be installed yet." / "Còn phần chưa cài được."

| | Tiếng Việt | English |
|---|---|---|
| Title | Còn một phần chưa cài được | Part of this update has to wait |
| Text, two lines | Phần còn lại lúc này chưa cài được. / Bấm Chi tiết để xem lý do. | The rest cannot install right now. / Open Details to see why. |

No machine sees this page in 1.7.0. It says nothing about what happens next, because that depends on the reason: a run by hand skips the rollout, so what is left is mostly a full disk, a held package or a source turned off, where the person has to act. 4b words each reason (design section 8, Q4).

- [ ] **Step 1: Write the failing tests**: `test_an_update_that_waits_is_no_failure` (outcome, texts, no help button, no retry); extend `test_exit_codes_tell_a_failure_from_no_password_and_a_busy_updater` with 11.
- [ ] **Step 2: Run and see them fail. Step 3: Implement. Step 4: Run** the unit suite; look at the page at 1366x768 and 1920x1080 with `tools/preview-update-center.py` and attach both pictures to the PR, in Vietnamese and English.
- [ ] **Step 5: Commit, PR, merge when green.** `[build] Update Center: an update that waits is not a failed one`.

### Task 10: "Superseded by package" (M, stream D)

**Files:**
- Modify: `caramos_ota_update/{registry,runner,ledger,desktop}.py`, `MIGRATIONS.md`, `docs/caramos-1.7-packages/README.md` (one line in the merge list)
- Create: `tests/test_superseded.py`

Merged after Task 11.

**Interfaces (consumes):** `seed.runs_on_packages`, `seed.HANDOVER_DONE` (Task 11), `seed.SEED_SOURCE`.

**Interfaces (produces):**
- Manifest field of a timestamp migration, `"superseded_by_package"`: the name of the `caramos-desktop` package that carries the same change, or `null` when the migration must run on every machine (the handover step; a repair no package can do). `MigrationDescriptor.superseded_by: str = ""`; `registry` refuses a value that is neither `null` nor a package name starting with `caramos-`, and the field on a legacy migration.
- The question "does this machine run on packages?" is Task 11's `seed.runs_on_packages`, for both readers of the ledger.
- Runner: on such a machine a migration with `superseded_by` is not run. It is recorded by `mark_applied(ledger, item, source=SEED_SOURCE)` (new keyword), also past the start-up time limit, and logged as `Skipping migration <id>: <package> does it`. Everywhere else it runs as any other, also while the handover is pending (TC-HO-19).
- `desktop.applies_here` (which imports `seed` inside the function: `registry` imports `desktop`) is `False` for it there, so it is no update by itself, the Update Center does not list it, and it does not wait for open desktops.
- A migration whose field is `null` runs on every machine that is there when it ships. A machine built or converted later has it in its seed, marked done like all the others: there is nothing to repair on a new system. `MIGRATIONS.md` says so.
- `tests/test_superseded.py` holds `SEEDED_UP_TO`, the id of the newest migration when this task is merged: every later one must have the field. The merge PR of `main` raises it until 1.7.0 is released (those migrations are in the seed); after that it never moves.

- [ ] **Step 1: Write the failing tests**: `test_a_package_built_machine_skips_it_and_remembers` (record with source `superseded-by-package`; the version is bumped; `run()` of the migration not called); `test_a_handed_over_machine_skips_it` (marker, ledger not seeded); `test_a_1x_machine_runs_it`; `test_it_runs_while_the_handover_waits`; `test_null_runs_everywhere`; `test_a_later_seed_covers_null_ones_too`; `test_it_is_no_update_there` (`applies_here`, `detect_updates` → no row, `changes_open_desktops` → `[]`); `test_the_field_is_checked`; `test_new_migrations_say_whether_a_package_has_them`; `test_unmarked_old_migrations_are_unchanged` (`resolve_plan` for a 1.5.4.12 ledger gives the same list as before).
- [ ] **Step 2: Run and see them fail. Step 3: Implement.** `MIGRATIONS.md`: the last paragraph of "Hệ thống dựng từ gói" is replaced by the rule, and the checklist gets the field. README merge list: raise `SEEDED_UP_TO` in the merge PR.
- [ ] **Step 4: Run** the unit suite and `make -C packages/caramos-ota validate`. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota runner: migrations superseded by a package do not run on package-built machines`.

### Task 11: caramos-ota stops changing Cinnamon where the package does (S, stream E)

`cinnamon_patches` is the second reader of the ledger (phase-2-notes 12): it makes seven changes to Mint's files again after each Cinnamon update. It must stop where `caramos-settings-cinnamon` makes them, and where the user removed that package from a machine that runs on packages. Design 4.4 has the rule. Merged before the first 2d PR that diverts a Cinnamon file, and before Task 10.

**Files:** Modify: `caramos_ota_update/cinnamon_patches.py`, `caramos_ota_update/seed.py`; Create: `tests/test_cinnamon_patches_packages.py`

**Interfaces (consumes):** `identity.diverted_by(root: Path, path: str) -> str | None`, `seed.is_seeded(ledger)` (2a).

**Interfaces (produces):**
- `seed.HANDOVER_DONE = Path("var/lib/caramos/handover-done")` (relative to the root; 4b's handover writes it last). `seed.runs_on_packages(ledger: dict[str, Any] | None = None, root: Path = Path("/")) -> bool`: the ledger was seeded, or the marker exists. Without `ledger` it reads the one under `root`; one that cannot be read counts as not seeded. Having the packages installed is not the test (design 4.5, step 1).
- `cinnamon_patches.SETTINGS_CINNAMON = "caramos-settings-cinnamon"`; `TARGETS: tuple[str, ...]`, the absolute paths of the seven changes, from the migrations' own constants: `appGroup.js` and `applet.js` of `systray@cinnamon.org` (taskbar), `cs_backgrounds.py`, `calendar.js` and `applet.js` of `calendar@cinnamon.org`, `inputMethod.js`, `change-background.nemo_action`, `panel.js`.
- `restore(context, applied=None, root=Path("/"))`: when `diverted_by(root, path)` is that package for **any** path of `TARGETS`, it logs one line and makes no change, also when it is called without a list (migration `20261018120000`). A diversion of any other file does not count: the package hides more than these (`linuxmint.xml`).
- `main(root: Path = Path("/")) -> int`: the ledger, the diversions and the marker are all read under `root` (today it takes none and reads the real ledger). When `runs_on_packages(ledger, root)`, it prints that the packages look after Cinnamon and returns 0 before calling `restore`; otherwise `restore(MigrationContext(), applied_ids(ledger), root)`. The postinst and the trigger call it as before.

- [ ] **Step 1: Write the failing tests.** `test_who_changes_cinnamon`, one `subTest` per machine, counting how many of the seven changes `main(root)` would make (the seven `restore` functions replaced; a fake root with a ledger, a diversions file and the marker):

| Machine | Ledger | Diverted by the package | Marker | Changes |
|---|---|---|---|---|
| 1.x, not handed over | ran | nothing | no | 7 |
| 1.x, the package hides only another file | ran | `linuxmint.xml` | no | 7 |
| Handover cut before its marker | ran | all targets | no | 0 |
| Handed over | ran | all targets | yes | 0 |
| Handed over, one change now an applet of CaramOS's own | ran | all but `appGroup.js` | yes | 0 |
| Handed over, the settings package removed | ran | nothing | yes | 0 |
| Built from packages | seeded | all targets | no | 0 |
| Built from packages, one change now an applet | seeded | all but `appGroup.js` | no | 0 |
| Built from packages, the settings package removed | seeded | nothing | no | 0 |

  Also: `test_a_restore_without_a_list_stops_too` (`restore(context)`, one target diverted → 0); `test_another_packages_diversion_does_not_count`; `test_every_target_is_the_one_a_migration_changes`; `test_runs_on_packages` (seeded, marker, neither, a broken ledger).
- [ ] **Step 2: Run and see them fail. Step 3: Implement.** The module's docstring gets the rule.
- [ ] **Step 4: Run** the unit suite: the tests that call `restore` on a 1.x machine stay as they are. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota makes no Cinnamon change where caramos-settings-cinnamon does (design 4.4)`.

### Task 12: The whole daily check, end to end (L, after 1–11 and 15)

**Files:**
- Create: `tests/engine_world.py`, `tests/test_engine_chain.py`
- Modify: `README.md`, `README_EN.md` (the daily check, the rollout, the list, `rollout.json`, the two test variables)

**Interfaces:** `engine_world.World`, a context manager: a temp root, installed packages, a PPA and an Ubuntu archive as dicts (version, depends), the package list each engine version carries, a clock, a bucket, and a real `FakeLanding` reached over loopback. `World.check()` runs `cli.main(["--check"])` and returns the exit code; `World.publish(package, version, depends=())`; `World.days(n)`. It replaces, and nothing else reaches the host:
- commands: `run_command` of `apt`, `own_apps` and `unfinished` (dpkg, dpkg-deb, dpkg-query, apt-cache, apt-get with `check`, `download` and `--fix-broken`, apt-mark, apt-helper), `apt._apt_get_update` (it calls `subprocess.run` itself), `caramos_ota_update.desktop.installed`, `seed.runs_on_packages`, `auto_update.apt_busy`. The only real process is `dpkg --compare-versions`;
- steps of the check with their own network or files: `cli.verify_repo`, `cli.update_installed_app_center`, `cli.mend_package_scripts`, `cli.zalo_update.resume_in_background`, `cli.require_root`, `cli.acquire_lock`, `cli.init_log`;
- paths, by their module constants: `apt.APT_SOURCES_LIST`, `APT_SOURCES_DIR`, `DPKG_UPDATES`; `own_apps.APT_LISTS_DIR` (Task 6); `release.RELEASE_FILE`; `state.STATE_DIR`, `STATE_FILE`; `ledger.MIGRATION_LEDGER_FILE` (Task 8); `stats.LAST_FILE`, `UPDATE_STATE`, `MACHINE_ID`, `SETTINGS_FILE`, and `stats.place`; `auto_update.PROC_CMDLINE`; `machine.permanent_mac` (a made-up address); `rollout.STATE_FILE`; `release_packages.LIST_FILE` (Task 5);
- the process: `os.geteuid`, `os.execv` (runs `cli.main` again with the new engine's list), `CARAMOS_OTA_DESKTOP`, the clock of `rollout`;
- the network: `CARAMOS_OTA_ROLLOUT_URL` and `CARAMOS_OTA_STATS_URL` point to the fake landing before anything runs, and `socket.socket.connect` raises for every address but 127.0.0.1. Without this the developer's computer would be counted in the real statistics.

- [ ] **Step 1: The world first:** `test_nothing_leaves_this_computer` (a request to any other address raises, and a whole `check()` makes none) and `test_the_world_hides_the_host` (a `check()` with every path of the list above missing on the host gives the same result). Then **the scenarios**, one test each, asserting installed versions, `waiting()`, the exit code and what `FakeLanding` was asked:
  - `test_five_percent_holds_everything_then_hundred_takes_it` (TC-ROL-09, the CI part of TC-OTA-10: a listed and installed package goes, one that is not installed stays away);
  - `test_raising_five_to_twenty_five` (buckets 3, 10, 50; TC-ROL-04); `test_a_stop_holds_and_the_next_release_goes` (TC-ROL-07, also with the landing gone for 60 days after the 0%);
  - `test_a_broken_state_file_updates_the_engine_only` (TC-ROL-11: in one check the engine is new, the package is old); `test_hundred_ignores_a_broken_bucket` (TC-ROL-12); `test_a_dependency_does_not_pull_the_engine` (at 5% neither machine takes anything; at 25% bucket 10 takes both packages in one check, bucket 50 none; TC-ROL-13);
  - `test_the_landing_disappears` (cases 1 and 2 of TC-ROL-14: a check with the landing gone, nothing; 14 days later the engine and then the package in the same check); `test_a_network_that_blocks_only_the_landing` (TC-ROL-14 case 4 and more: the PPA answers, the landing never does, a release of the engine and of a `with_this_release` package every 3 days for 60 days: both go in on days 14, 29, 44 and 59, in the same check); `test_a_package_without_a_release_waits_for_one` (TC-ROL-15); `test_broken_answers` (each mode, a machine with and one without an earlier answer; TC-ROL-16); `test_no_row_is_hundred` (bucket 90; TC-ROL-17);
  - `test_the_first_check_that_brings_1_7` (an engine without a gate installs this one and restarts it with `--check --skip-self-update`: the packages follow the list, no gate is asked for the engine);
  - `test_off_for_three_months` (two releases behind, the landing answers: straight to the newest, one request per release asked about); `test_a_lab_after_the_holidays` (5% heard, 20 days off, the release stopped meanwhile, the first request fails: nothing is installed; the next day it hears 0%; TC-ROL-14 case 3);
  - `test_the_day_its_turn_comes` (5%, then 25%: the wait is gone from `waiting()`, the report of that day still says `rollout`, the next day's says nothing);
  - `test_a_power_cut_in_the_middle` (TC-OTA-12; what the real apt does in these states is Task 15's `test_apt_repair.py`, here it is the order, the gate and the requests). The set of `caramos-desktop` cut at `caramos-settings-common`, and cut between two packages, at 5% and bucket 50: repaired from the downloaded files before the network is asked, and no request for it; the same with the files deleted, repaired after `apt_update`; the PPA one release further **and the downloaded files deleted first** (with them, the first repair succeeds and caramos-ota waits for its turn, as it should): the set and caramos-ota go in, in one check; the same at 0%: nothing goes in, and the log says why;
  - `test_apt_refuses_everything` (a foreign broken package: at 100% caramos-ota goes in with dpkg alone, the check goes on in the new engine; at 5% it waits);
  - `test_not_connected_is_as_before` (`URL` empty: nothing is asked, everything installs).
- [ ] **Step 2: Run.** A scenario that fails is a bug in an earlier task: fix it there, with a unit test, in this PR.
- [ ] **Step 3: Docs.** The two READMEs, in their own words, not one translated from the other.
- [ ] **Step 4: Run** the unit suite and the Launchpad-like build. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota: the daily check tested end to end against a fake landing`.

### Task 13: The engine on two VMs (M, needs VMs and two rounds of uploads by the controller)

An early run, so that the 4a gate does not see the engine for the first time. Its record is also the gate's result for these cases (changed 23/12/2026): `plan-phase-4a-release.md`, Task 10b, says when a case has to run again, and does everything else of the gate.

**Files:** Create: `docs/caramos-1.7-packages/qa-runs/phase-4a.md` (section "Bộ phát dần, chạy sớm"); scripts in `/home/dungleviet/caramos-dev/qa-4a/` (not committed)

- [ ] **Step 1: Two test builds.** The controller uploads N and N+1 of `caramos-desktop` and caramos-ota, both to the test PPA (2e Task 5; changed 23/12/2026), the second when Step 2 is ready, `caramos-desktop` first and Published each time. A higher number is enough: no content has to change.
- [ ] **Step 2: Prepare** `caram2a` and `caramxfce2a` (qa-runs/phase-2.md, 2a) from their snapshot `first-login`, under their locks: test PPA added, caramos-ota at N, `caramos-desktop-<edition>` installed on `caramxfce2a` only. `fake_landing.py` runs inside the VM as a systemd unit on `127.0.0.1:8017`; a drop-in for `caramos-ota-check`, `-auto-update`, `-boot-update` and `-system-update` sets `CARAMOS_OTA_ROLLOUT_URL`, `CARAMOS_OTA_STATS_URL` and `CARAMOS_OTA_ROLLOUT_BUCKET=50`; `STATS=yes` only while the stats variable is set. Start units with `systemctl start`, never the command by hand: the variables live in the units.
- [ ] **Step 3: Run**, a snapshot between cases: TC-ROL-04, 05, 07, 09, 10, 11 (garbage in `rollout.json`), 12 (`CARAMOS_OTA_ROLLOUT_BUCKET=x`, 100%), 13 (`caramxfce2a`: `caramos-settings-common` needs caramos-ota), 14 (cases 1 and 2: the unit stopped, one check, then the clock moved 14 days with time synchronisation off; case 3: 5% heard, the VM off, the clock moved 20 days, the unit stopped, one check; case 4 with N+1 and a third upload if there is one, else in CI only), 16, 17; TC-OTA-12 on `caramxfce2a` (`virsh destroy` while the preinst of `caramos-settings-common` waits, and the cut between two packages; without network, with it, and with the PPA at N+1 after `apt-get clean`); TC-OTA-05, 06, 07 (a test migration dropped into the migrations folder that raises `MigrationPending("rollout")`, three checks); TC-REP-01 (the codes of the gate), 02, 04.
- [ ] **Step 4: Two clones** (also the first check of the card's address on a virtio card). `virt-clone` `caram2a` twice after setting the made-up machine id of `rollout_macs.json`, with the two `clones` addresses and no forced bucket: at 50% one machine updates (bucket 1) and the other waits (66), and the two reports have different ids (TC-ROL-03, TC-REP-05, TC-LAB-04). Delete the clones.
- [ ] **Step 5: Not run here, and why**, written into the record: TC-ROL-15 on a VM (needs a test upload of `caramos-business`), TC-ROL-06 with a real USB card, TC-OTA-10 with a rebuilt `fcitx5`. Task 12 covers them in CI; the gate runs ROL-15 and OTA-10 (`plan-phase-4a-release.md`, Task 10b).
- [ ] **Step 6: Record** results and logs without machine ids, addresses or buckets of real machines; locks removed, VMs back at `first-login`. `[docs] 1.7 phase 4a: the rollout engine on two VMs`.

### Task 14: Connect to the real landing (S, last, waits for the owner)

**Do not start before** the owner has agreed to connect, and the landing has everything in "What the landing must have", deployed (TC-REP-07).

**Files:** Modify: `caramos_ota/rollout.py` (`URL`); Test: `tests/test_rollout.py`

- [ ] **Step 1: Check the landing.** First look which database the preview is bound to: with the real one, its reports would be in the real count. Only when it has one of its own, `landing_contract.py` against it with `--reports --own-database`, else without both; then against the live site without it: no problems. The tool cannot see a code the landing does not know: look at the preview's statistics page for each of the six (TC-REP-07).
- [ ] **Step 2: Failing test.** `test_the_address`: `URL == "https://caramos.vietnamlinuxfamily.net/api/rollout"`.
- [ ] **Step 3: Set it.** From here a branch build asks the real site unless a test machine's variable says otherwise.
- [ ] **Step 4: Run** the unit suite; one real `--check` on a test VM (`STATS=no`): the log says 100%. **Step 5: Commit, PR, merge when green.** `[build] caramos-ota asks the CaramOS site for its rollout percentage`.

Until then `test_a_release_is_connected` (Task 3) keeps a 1.7.0 without an address from being built.

---

## Later plans, not here

- **Release tooling** (4a item 3): `prepare-release` calls `packages/caramos-ota/tools/ppa-packages.py --write` (TC-PKG-05), and `check-release` runs its `--check` and refuses an old list: an old list freezes every PPA package without a sound; `caramos-desktop`'s `upload-test` to the test PPA and its release upload command; the 5% row before a handover upload (TC-ROL-18); order of uploads (TC-REL-02); the emergency stop in `release-process.md` (TC-ROL-08), with the seven limits under "How the engine behaves"; the rule that a package is never deleted from the PPA while machines have it (one exception since 23/12/2026: caramos-ota in an emergency stop), and the one that caramos-ota's `Depends` stay as they are (Task 15).
- **The landing side** (4a item 2), in its own repository.
- **The release gate and 1.7.0 itself** (4a items 4, 5; `plan-phase-4a-release.md`, Tasks 10 to 12): the VM matrix (OTA-01..03, 05..07, 09..12, all P0 of ROL and REP, MINT, LAB, APP, PERF, REG), the ISO, `caramos-real`, TC-REL-04.
- **Phase 4b, the handover (1.7.0.n).** It uses `decide(HANDOVER_RELEASE, asker="handover", manual=not context.unattended)`, `MigrationPending` and `HANDOVER_DONE`. It still has to add:
  - before the automatic update leaves its flag for the next start, a question to the step whether it is ready (rollout, disk, packages downloaded), so that a waiting machine records `rollout` and not `in-use`, and does not show the update screen at its next start;
  - the notices for `ppa-disabled` and `held`, and Task 9's page worded per reason;
  - a handover cut while its packages were unpacked calls `unfinished.repair` before it installs the meta. A first install cut at any place was repaired this way too, with the adopted file in place; `apt-get install` of the meta alone fails (tried);
  - a stopped handover is fixed under a new `HANDOVER_RELEASE`, with its own row (design 4.5);
  - how a volunteer goes early (`sudo apt install caramos-ota`, then "Cập nhật ngay"; A14, TC-HO-12);
  - on test builds the gate asks about `1.7.0.n~testN` and the step about `1.7.0.n`: the fake landing needs a row for both.

## Cần anh quyết (đã chọn sẵn và làm theo, anh đổi lúc nào cũng được)

1. **Trang CaramOS không trả lời thì đếm 14 ngày từ lúc nào?** (a) Từ lần đầu máy hỏi mà không được trả lời; bản đã bị dừng (0%) thì dừng hẳn, tới khi có bản khác. (b) Từ lần đầu máy thấy bản đó, như thiết kế viết trước đây.
   - Đã chọn (a). Theo (b), một đợt phát kéo dài hơn 14 ngày sẽ mở ra cho mọi máy đúng vào hôm trang bị sập. Còn (a) thì không tính những ngày máy tắt, nên phòng máy nghỉ Tết xong bật lại không tự cài nhầm một bản đã bị dừng. Với chính caramos-ota, 14 ngày này đếm liền qua các bản: mình ra bản mới thì máy không đếm lại từ đầu, nếu không thì máy bị chặn đường tới trang CaramOS sẽ không bao giờ cập nhật được. Đổi lại, bản nào bị dừng thì phải có bản sửa thay trên PPA càng sớm càng tốt.
   - Anh chọn (b): sửa vài dòng trong `decide`, hai test, và sửa lại thiết kế.
2. **Người dùng tự mở Trung tâm cập nhật thì có được nhận bản mới sớm, dù chưa tới lượt không?** (a) Không, đợi tới lượt như mọi máy. (b) Có.
   - Đã chọn (a). Mở cửa sổ ra xem chưa phải là muốn thử bản mới, mà lúc phát 5% mình cần đúng 5%.
   - Anh nên biết: với (a), máy chưa tới lượt **không có nút "Cập nhật ngay"** để bấm, kể cả lúc chuyển máy sang gói (1.7.0.n). Bản caramos-ota mới cũng đang bị giữ lại, nên Trung tâm cập nhật báo là máy đã cập nhật. Máy tình nguyện muốn đi trước thì chạy `sudo apt install caramos-ota`, rồi mở lại Trung tâm cập nhật và bấm "Cập nhật ngay".
   - Anh chọn (b): thêm một tham số ở Task 4. Khi đó ai mở Trung tâm cập nhật cũng nhận bản mới, nên con số 5% không còn đúng.
3. **Nút dừng khẩn có cần dừng cả máy đã tải caramos-ota mới về mà chưa cài phần thay đổi không?** (a) Chưa cần ở 1.7.0, ghi rõ giới hạn này trong quy trình dừng khẩn. (b) Có, máy hỏi lại một lần nữa ngay trước khi cài.
   - Đã chọn (a). Máy bật tự động cập nhật thì cài ngay sau khi tải, nên không kịp dừng. Còn chờ là những máy đang thiếu pin hay thiếu mạng (có đủ thì tự cài), và mọi máy đã tắt tự động cập nhật (chỉ cài khi có người bấm). Tôi chưa biết loại sau có bao nhiêu máy. Riêng việc chuyển máy sang gói, là việc đáng lo nhất, thì lúc nào cũng tự hỏi lại trước khi làm.
   - Anh chọn (b): thêm một việc cỡ nhỏ sau Task 8.
4. **caramos-ota có được cần thêm gói mới ở các bản sau không?** (a) Không: từ 1.7.0, danh sách gói bắt buộc (`Depends`) của caramos-ota giữ nguyên. (b) Có, như hôm nay.
   - Đã chọn (a). Khi các gói trên máy đang hỏng dở, apt không tự kéo gói mới về, nên một caramos-ota cần thêm gói sẽ không cài được, đúng lúc máy cần bản sửa nhất. Bản sau cần thêm gì thì để ở mức "nên có" (`Recommends`), và caramos-ota vẫn phải chạy được khi thiếu.
   - Anh chọn (b): bỏ một test, và chấp nhận máy nào đang hỏng gói thì có thể kẹt luôn ở bản cũ.
5. **Nối vào trang CaramOS thật (Task 14).** Việc này chưa làm và sẽ không tự làm. Khi phía trang đã có đủ phần nêu ở "What the landing must have", tôi xin anh một lần.

## Coverage

| Spec | Tasks |
|---|---|
| Design 6, phase 4a item 1: pending outcome with codes | 1, 8, 9 |
| — phased rollout for the self-update, the packages, the handover's question; the list; 14 days; fail open | 3, 4, 5, 6, 12 |
| — background system updates | 7 |
| — `wait` codes, cloned-lab id | 1, 2, 4 |
| "Superseded by package", both readers (phase-2-notes 12, design 4.4) | 10, 11 |
| Named removals (2a Task 5's note) | 5, 6 |
| A CaramOS set left unfinished; caramos-ota can always update itself (4.1.3; review C2); TC-OTA-12 | 15 (CI, real apt), 12 (CI), 13 (VM) |
| 4.10, the machine's side; the landing's side as a contract and a list | 3, 14 |
| TC-ROL-01, 02, 03 (CI part), 05, 06 | 2, 3 |
| TC-ROL-04, 07, 09..17, TC-OTA-10 | 3, 4, 6, 7, 12 (CI), 13 (VM) |
| TC-OTA-05, 06, 07; TC-REP-01..05; TC-LAB-04 | 2, 4, 7, 8 (unit), 13 (VM) |
| TC-PKG-05, the list part | 5; its call in the release tooling plan |
| TC-ROL-08, 18, TC-REP-06, 07, TC-REL-01, 02, 04, OTA-01..03, 09, 11, MINT, APP, PERF, REG | later plans |
