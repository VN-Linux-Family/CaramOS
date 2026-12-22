# CaramOS 1.7 packages, phase 4a (release tooling and the 1.7.0 release): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each in its own worktree.

**Tóm tắt cho anh.** Kế hoạch này gồm hai phần: các lệnh phát hành cho 1.7.x, và thứ tự từng bước của ngày ra 1.7.0. Có 12 việc.

- **Người làm chỉ còn ba lệnh:** tải bản thử, gắn tag, tải bản thật. Trước khi tải, lệnh tự kiểm: test đã xanh trên đúng commit đó, mọi hình đã rõ nguồn, số phiên bản cao hơn bản đang có, bản này đã qua PPA thử. Thiếu một điều là dừng. Danh sách bước ngắn từ 14 xuống 12, tài liệu phát hành cũng ngắn đi.
- **Các gói lên theo thứ tự cố định,** gói sau chờ gói trước dựng xong hẳn. Máy nào cập nhật đúng lúc mới lên được một nửa thì giữ nguyên bản cũ, không mất gói nào. Việc này có test chạy bằng apt thật.
- **Sửa hai lỗi mà lần soát độc lập tìm ra.** Một: quên cập nhật danh sách gói thì các gói CaramOS đứng yên trên mọi máy mà không ai biết. Hai: gói dựng lại, chỉ tăng số đuôi, không tới được máy nào.
- **Điều anh cần biết nhất:** 1.7.0 tới mọi máy đang dùng trong khoảng một ngày và **không dừng lại được**, vì nút dừng khẩn chỉ có tác dụng với máy đã lên 1.7.0. Nếu 1.7.0 có lỗi, cách duy nhất là ra ngay 1.7.0.1. Bù lại, 1.7.0 chưa chuyển máy cũ sang gói mới; việc đó để bản sau, phát dần từ 5%.
- **Khi nào quay lại được:** trước lúc caramos-ota lên PPA thì quay lại được hết, kể cả khi ISO mới đã ra.

Làm được ngay: việc 1, 3 và 9. Không việc nào tải lên PPA chính, gắn tag hay gộp vào `main` khi anh chưa đồng ý. Trước ngày phát hành cần anh trả lời hai điều: nguồn gốc năm hình nền và hình hoa sen, và đồng ý nối vào trang CaramOS thật. Các chỗ tôi đã chọn thay anh nằm ở "Cần anh quyết" cuối file.

**Goal:** One command uploads a CaramOS release to a PPA in the right order and refuses everything a program can see is wrong; and 1.7.0 goes from the branch to `main`, to a tag, to the PPA by a list of steps that says, at each point, how to go back.

**Architecture:** `tools/release/` holds four stdlib programs: `ppa.py` reads what Launchpad really offers, `upload.py` checks, builds, signs and sends one source, `rollout_row.py` creates the 5% row of a handover release, `release.py` tags and runs the whole chain, waiting between packages. Every package's `make upload` calls `upload.py`; there is no other way to a PPA. What a person used to compare by eye becomes a check of these programs or a test that turns red once the branch carries the number 1.7.0. States between two uploads are tested with the real apt on a local repository, with the harness of 4a Task 15.

**Tech Stack:** Python 3.12 stdlib (`unittest`, `urllib`), GNU make, git, dpkg-dev, devscripts (`debsign`), `dput`, GitHub Actions.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1.3 (the list), 4.8, 4.9, 4.10, 6 "Phase 4a" items 3 and 5; `docs/caramos-1.7-packages/qa.md` 2.7, TC-PKG-05, 08, 13, 14, TC-ROL-08, 18, TC-REP-07, TC-REL-01, 02, 04, the GĐ4a row of 6; `docs/release-process.md`; `plan-phase-4a-engine.md` ("HTTP contract with the landing", "How the engine behaves when things go wrong", "Later plans, not here"); items R2 and R3 of the independent review of 22/12/2026, taken in as requirements (written out in Tasks 1 and 2).

## Global Constraints

Copied from the spec and the rules of the parallel wave (22/12/2026); binding.

- **Nothing reaches a user's computer before the owner says so.** No release, tag, merge into `main` or upload to the main PPA without a step "Owner's OK". Tasks 1 to 9 upload nothing: signing, `dput`, Launchpad, GitHub and the landing are replaced in every test, and no test reaches a real server.
- **Test uploads only to `ppa:vietnamlinuxfamily/caram-os-test`** (Task 4 moves `caramos-desktop`'s there). The PPA is written out in the code, never taken from a variable, and `dput` runs with `-c /etc/dput.cf`: a person's own `~/.dput.cf` could send "ppa:" elsewhere.
- **A version with a `~` never goes to the main PPA** (design 4.10, TC-PKG-13). `~test` numbers are never committed.
- **"A release without a row is at 100%"; "Hotfixes and other releases get no row"; "The upload command creates the 5% row of a handover release before it uploads anything, and stops if it cannot"** (4.10). 1.7.0 is not a handover release and gets no row.
- **No VM re-check after the main PPA** (owner, 21/12). The same source was checked from the test PPA.
- **caramos-ota's `Depends` stay as they are from 1.7.0** (4a Task 15), and no `Pre-Depends`, `Breaks` or `Conflicts` is added. **A package is never deleted from the PPA while machines have it. The PPA's display name on Launchpad is never changed:** apt on every machine asks before it accepts a new one.
- **Keys and tokens** are never printed, logged, committed or put on a command line.
- **Python:** stdlib only, run with `python3 -I`; network answers are untrusted (timeouts, no redirects to another host, size limits, types checked).
- **CI time:** `desktop-scripts` has 20 minutes and is at about 15. New tests go into `qa-tools` (100 seconds today) or a path-filtered workflow.
- **`docs/release-process.md` gets shorter.** What a program checks is not a line for a person.
- **Decisions while working** (owner, 22/12): where one option is clearly better, take it, go on, and add it to "Cần anh quyết" as already applied. Never stop to ask.
- **Branches:** every task is a branch from the latest `caramos-1.7-packages` and one PR into it, never stacked. The controller pushes, opens and merges, when every check is green. PR bodies start with a Vietnamese summary. **Commits:** prefix `[build]`, `[config]` or `[docs]`; each ends with `Co-Authored-By: Claude Code <noreply@anthropic.com>`; no session links.
- **Test commands:** `python3 -B -m unittest discover -s tools/release/tests -t tools/release -v`; QA tools: `PYTHONPATH=packages/caramos-ota/usr/lib/python3/dist-packages python3 -B -m unittest discover -s tools/qa/tests -t tools/qa -v`; caramos-ota: `cd packages/caramos-ota && PYTHONPATH=usr/lib/python3/dist-packages python3 -B -m unittest discover -s tests -p '<file>'`. Never `make -C packages/caramos-ota test` (it starts a VM).

## Review Focus

1. **Launchpad says "Published" while nothing was built.** On 22/12 `xfce4-caramos-plugin` 2.20.0 was `Published` as a source at 13:57 UTC, and at 17:39 UTC its only build was still "Needs building" and machines were offered 2.0.0. An upload that trusts the source's status sends caramos-ota before the packages its list names (Task 3 `test_published_source_without_a_binary_waits`).
2. **A person runs `apt upgrade`, or Mint's Update Manager, between two uploads.** They must never lose a package or end with half a set (Task 7 `test_every_prefix_for_a_person_with_apt`).
3. **The upload is cut:** the laptop sleeps, the network drops, a build fails after the first package is out. The same command run again goes on where it stopped and sends nothing twice (Task 6 `test_a_second_run_goes_on`).
4. **Something changed between the build tried on VMs and the build sent to everybody,** for example a 1.6.x hotfix that came in with the last merge (Task 4 `test_source_differs_from_the_tested_one`).
5. **The 5% row was created, then the upload failed, and somebody set the row to 0% or 100% meanwhile.** The second run must not send a stopped release, nor one that is already open to everybody (Task 5 `test_existing_row`).

## Facts checked on 23/12/2026

| Fact | Used by |
|---|---|
| Launchpad answers without a login: `getPublishedSources` on the archive; `getBuilds` and `changesFileUrl` on one of its entries. The `.changes` file holds the whole text of the newest changelog entry, so a line of the stamped entry can be read back | 3, 4 |
| `dpkg --compare-versions`: `1.7.0-0caramos99` < `1.7.0+` < `1.7.0.1~test1-0caramos1`; `1.7.0~test3-0caramos9` < `1.7.0~test3+` < `1.7.0~test4-0caramos1` and < `1.7.0~test30-0caramos1` | 2 |
| Real `apt-get -s`, a machine with the set at 1.7.0: (a) the PPA has the set at 1.7.0.1 and the old caramos-ota: the whole set moves together; (b) the new set needs a caramos-ota or caramos-artwork that is not there: `upgrade` and `dist-upgrade` both keep the set back, nothing is removed; (c) the PPA has part of the set: kept back | 7, 8 |
| GitHub's `check-runs`, the workflow runs and the issues of this public repository can be read without a login | 4 |
| `main` runs `PR checks` and `Build CaramOS ISO` on each push that changes more than `.md` files; both report on the pushed commit | 4, 6 |
| `main`'s protection asks for a pull request, with no approval and **no required status check**; merge commits, squash and rebase are all allowed | 11 |
| `git merge-tree` of `main` (`aa7465f0`) and the branch (`1dd85384`): seven files conflict (listed in Task 11) | 11 |
| `main`'s `cinnamon-patches.yml` and `rebuild-alerts.yml` check out `caramos-1.7-packages` by name; the branch's copies do not. `original-copies.yml` exists on the branch only. `desktop-piuparts.yml` and `adoption-tables.yml` run for `caramos-1.7-packages` only | 9, 11 |
| `r2-upload.yml`, run by hand with an older tag, puts that ISO back on R2 and deletes every other ISO of the edition; SourceForge keeps all releases | 12 |
| caramos-ota up to 1.6.0 has no rollout gate and no list: it takes the newest caramos-ota, and the newest version of every installed CaramOS package, at the next daily check | 7, 12 |
| `caramos-branding` needs `caramos-artwork (>= 0.1)` (`debian/caramos-branding.d/50-artwork.depends`) | 7 |
| The branch changed a script of `xfce4-caramos-plugin` (`8f3679df`), while `main` released the plugin as 2.20.0 | 11 |

## What this plan fixes in the design

Changed in `design.md`, `design.vi.md` and `qa.md` together with this plan.

- **"Published" means: a machine can install it** (4.9, TC-REL-02): the source is Published, every build succeeded, and `Packages` offers every binary at that version.
- **The CaramOS packages follow the release number, not the whole version** (4.1.3, 4.8; review R3). caramos-ota `1.7.0-0caramos1` takes `caramos-desktop` `1.7.0-0caramos2`.
- **The list names the release it was written for** (4.1.3; review R2), so an old list cannot be built into a new release.
- **Every package goes through the test PPA** (4.9 step 5 named two), and the main upload compares the source with the one tested.
- **How the upload signs in** (4.10, open since phase-2-notes 12): a token that can only create a 5% row.
- **1.7.0 cannot be stopped on machines below 1.7.0,** and a 1.6.x hotfix is impossible once caramos-ota 1.7.0 is on the PPA (4.9, new paragraph).

## Names, numbers, order

| Order | Source | Number in 1.7.0 | Changes for a machine below 1.7.0 |
|---|---|---|---|
| 0 | App Center | its own; released from its repository first, when the submodule moved | as every App Center release |
| 1 | single packages whose number in the list is not on the main PPA yet: `caramos-business` 0.4.3 (#358), `xfce4-caramos-plugin` 2.20.1 (Task 11), others that `main` adds | their own | reach machines that have them within a day, before the rest. So each must be right on 1.6.x by itself (Task 7) |
| 2 | `caramos-artwork` | the number of its content, 0.1 today; only when it is not there yet | none, on no machine |
| 3 | `caramos-desktop` (six binaries) | `1.7.0-0caramos1` | none, on no machine |
| 4 | `caramos-ota` | `1.7.0-0caramos1` | the release itself |

`caramos-business` 0.4.3 is first because `caramos-settings-common` will break older ones (2c Task 14). `caramos-gtk-trim` is `UNRELEASED` on both branches: it is in no list and is not uploaded until somebody gives it a number.

## File map

- **New:** `tools/release/{ppa,upload,rollout_row,release}.py`, `tools/release/README.md`, `tools/release/tests/{__init__,test_ppa,test_upload,test_upload_recipes,test_rollout_row,test_release}.py`; `tools/qa/tests/test_ready_for_main.py`; `packages/caramos-desktop/tests/test_half_release.py`; `docs/caramos-1.7-packages/qa-runs/phase-4a-release.md`.
- **Changed:** `packages/caramos-ota/{Makefile,tools/ppa-packages.py,tools/prepare-release.py}`, `caramos_ota/{release_packages.py,ppa_packages.json}`, `tools/build/stamp_test_build.py` (Task 2), the `upload` targets of all package Makefiles, root `Makefile`, `.github/workflows/{pr-checks,desktop-piuparts,adoption-tables}.yml`, `apt-repair.yml` (from 4a Task 15), `packages/caramos-ota/tests/fake_landing.py`, `docs/release-process.md`, `docs/release-version-tracking.md`, `AGENTS.md`.
- **Deleted:** `packages/caramos-desktop/tools/released-on-ppa.py`, `packages/caramos-ota/tools/test-ppa-exists.py`, both `tests/test_upload_test.py`, `packages/caramos-ota/tests/test_upload_refuses_test_versions.py` (their cases move, Task 4); the target `release` of `packages/caramos-ota/Makefile`.

## Parallel streams

| Stream | Tasks, in order | Files only it writes | Waits for |
|---|---|---|---|
| **A, numbers and list** | 1 (M) → 2 (S) | caramos-ota's `tools/`, `release_packages.py`, `ppa_packages.json`, `stamp_test_build.py`, target `check-release` | 1: nothing. 2: PR #354 merged |
| **B, uploads** | 3 (M) → 4 (L) → 5 (M), 6 (M) | `tools/release/**`, `upload*` targets, `fake_landing.py` | 3: nothing. 4: Task 1 |
| **C, half releases** | 7 (M) | `test_half_release.py`, `apt-repair.yml` | 4a Task 15 (#354 with its fix round), Task 2 |
| **D, documents and branch** | 9 (S), 8 (M) | `docs/`, `AGENTS.md`, workflow triggers, `test_ready_for_main.py` | 9: nothing. 8: Tasks 4, 5, 6 |
| **E, the release** | 10 → 11 → 12 | records | the list in each task |

5 and 6 may run at the same time: 5 writes `rollout_row.py` and one call in `upload.py`; 6 writes `release.py`. Who merges second rebases.

| Needs | Tasks |
|---|---|
| Nothing but the repository | 1 to 9 |
| Uploads to the test PPA, by the controller, with the owner's OK; two VMs | 10 |
| 1.6.0 released and merged into the branch; phases 2 and 3 and the 4a gate signed; 4a Task 14 | 11 |
| The owner | 11 (merge), 12 (tag, main PPA, landing) |

---

### Task 1: The list of a release cannot be old (stream A, M; review R2)

**The fault.** A machine upgrades a CaramOS package only up to the version in `ppa_packages.json`. Nothing refreshes the file at a release. Forgotten once, every single package stays where it is on every machine, without an error anywhere.

**Files:**
- Modify: `packages/caramos-ota/tools/{ppa-packages.py,prepare-release.py}`, `caramos_ota/{release_packages.py,ppa_packages.json}`, `packages/caramos-ota/Makefile` (`check-release`), `packages/{fcitx5,opensc,veyon}/Makefile` (`print-version`)
- Test: `packages/caramos-ota/tests/{test_release_packages,test_prepare_release,test_rollout}.py`, `tools/qa/tests/test_ppa_package_list.py`, `packages/caramos-desktop/tests/test_release_pictures.py` (its `check-release` runs get a `Packages` file)
- Modify (they say that every newer PPA package goes in): `packages/README.md` ("`xfdesktop4/`"), `packages/xfdesktop4/README.md`, the Xfce Control Center spec in `docs/superpowers/specs/` (search `own_apps`)

**Interfaces, produces:**
- `ppa_packages.json` gets the key `"release"`: the CaramOS number it was written for (what `prepare-release.py`'s `VERSION_RE` accepts; until the first stamp `"1.6.0"`). `release_packages.KEYS` and `ReleasePackages.release: str` have it; a list without it is refused, like any other wrong key. No machine has a 1.7 engine, so no reader of the old form exists.
- `ppa-packages.py`: `repository_versions(top: Path, sources: Mapping[str, str]) -> dict[str, str]` (`sources`: binary → source, from the index), binary name → newest version of its source, for every `packages/*/debian/changelog` and `packages/*/*/debian/changelog` whose first entry is not `UNRELEASED`; binaries are the `Package:` names of that folder's `control`. Three folders have no `debian/` (`fcitx5`, `opensc`, `veyon`: Ubuntu's source plus patches): this task adds a target `print-version` to them, one line `<source> <version>` from the Makefile's own `PACKAGE` and `VERSION`, and `repository_versions` gives that version to every binary the index has from that source. Two folders with one source (`veyon`, `veyon/4.11`): the higher version. Left out by name, `NOT_ON_THE_PPA = {"caramos-convert"}`: phase 3 gives that package to people as a file, never on the PPA; no list, no chain and no `make upload` for it. Without caramos-ota, `caramos-desktop` and submodules. `--write` and `--check` take `--release X`, required.
- **Which version is listed:** the repository's when `repository_versions` has the package, else the index's. A repository version **below** the index's ends with exit 1 and both numbers: somebody uploaded something that is not in git.
- `prepare-release.py VERSION` writes the list with the other files, all or nothing; `--packages-file FILE` is passed on for tests. `check-release` runs `ppa-packages.py --check --release VERSION` after the existing checks.

- [ ] **Step 1: Write the failing tests.**
  - `test_release_packages.py`: `test_release_is_required` (refused: no key, `""`, `"1.7.0~test1"`, `"1.7.0-0caramos1"`, a JSON number; accepted: `"1.7.0"`, `"1.7.0.12"`); `test_repository_versions` (a made-up tree: a normal package, one `UNRELEASED`, one two folders deep, one with only a Makefile, two folders with one source, a source with two binaries, caramos-ota, `caramos-convert` and a submodule left out); `test_repository_wins_over_the_index` (repository 0.4.3, index 0.4.2 → 0.4.3; a package that is not on the PPA yet, `caramos-artwork`, is listed); `test_index_ahead_of_the_repository_stops` (exit 1, both numbers in the message, file unchanged).
  - `test_prepare_release.py`: `test_the_list_is_written_with_the_release` (`release` and a changed version; the other packages' own changelogs untouched, TC-PKG-05); `test_no_index_writes_nothing` (unreadable `--packages-file` → exit 2, all six other files as before); `test_check_refuses_an_old_list` (one version behind; and only `release` behind).
  - `test_rollout.py`, in `test_a_release_is_connected`: when the version needs an address, `release_packages.load().release == rollout.release_of(version)`. This runs in Launchpad's build too, so a caramos-ota with an old list cannot be built.
  - `test_ppa_package_list.py`: `test_the_list_matches_the_changelogs`, offline: when caramos-ota's newest real version is `1.7.0-0caramos1` or later, every entry of `repository_versions(top, {})` is in `packages` at that version, and the version of each folder without `debian/` is that of at least one listed package or below it; before that the test checks only that no listed version is above the repository's.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** In the shipped JSON only `"release": "1.6.0"` is added now. In the three documents: a CaramOS package goes up to the version of the installed release's list, so a new version reaches machines with the next CaramOS release.
- [ ] **Step 4: Run** the two suites' files named above, `make -C packages/caramos-ota validate`. **Step 5: Commit.** `[build] caramos-ota: the package list is written, named and checked with each release`.

### Task 2: A rebuilt CaramOS package reaches machines (stream A, S; after PR #354; review R3)

**The fault.** When Launchpad fails to build `caramos-desktop`, it is rebuilt as `1.7.0-0caramos2` (`docs/release-version-tracking.md`). `listed()` answers with caramos-ota's whole version, `1.7.0-0caramos1`, so no machine ever takes the rebuild. `stamp_test_build.py --auto` stops with exit 2 on such a changelog, which turns the ISO build and CI red.

**Files:** Modify: `caramos_ota/release_packages.py` (`listed`), `tools/build/{stamp_test_build.py,README.md}`, `packages/caramos-ota/tools/prepare-release.py`, `packages/caramos-ota/Makefile` (`check-release`, new target `prepare-rebuild`); Test: `tests/test_release_packages.py`, `tests/test_ppa_packages.py`, `tests/test_prepare_release.py`, `tools/build/tests/`, `tools/qa/tests/test_ppa_package_list.py`

**Interfaces, produces:**
- `listed(packages, name, engine)` for a package of `with_this_release`: `engine` without its Debian revision, plus `+` (`1.7.0-0caramos1` → `1.7.0+`, `1.7.0~test5-0caramos1` → `1.7.0~test5+`); `None` for an empty engine. It is a limit to compare with, never a version to install. All its callers compare (`own_apps.refusal`, `upgradable_own_apps`; `unfinished.py` of #354 goes through `refusal`): check that this still holds.
- `BASE_RE` accepts `-0caramos[1-9][0-9]*`; a stamped build stays `<base>~test<N>-0caramos1`.
- `prepare-release.py --rebuild PACKAGE --reason TEXT` (`make -C packages/caramos-ota prepare-rebuild PACKAGE=… REASON=…`), PACKAGE `caramos-ota` or `caramos-desktop`: one new entry with the revision one higher and TEXT as its line; for caramos-ota also `TOOL_VERSION`. No other file. `--check` and `check-release` accept any revision, and require **the same release number** in both changelogs, `config.sh`, `release_metadata.py` and the list.

- [ ] **Step 1: Write the failing tests:** `test_desktop_packages_follow_the_release_number` (replaces `test_desktop_packages_follow_the_engine`; the two examples above; `dpkg` says `1.7.0-0caramos2` ≤ limit, `1.7.0.1-0caramos1` and `1.7.0.1~test1-0caramos1` > limit, `1.7.0~test6-0caramos1` > the limit of `~test5`); in `test_ppa_packages.py` `test_a_rebuild_of_the_set_goes_in` (engine `-0caramos1`, PPA `-0caramos2` → in the same check) and `test_the_next_release_of_the_set_waits`; `test_rebuild_changes_one_changelog`, `test_check_accepts_a_rebuild`, `test_check_refuses_two_release_numbers`; stamping a tree whose desktop changelog says `1.7.0-0caramos2`, with caramos-ota at 1.5.4.12 (stamped `1.7.0~test0-0caramos1`) and at `1.7.0-0caramos1` (nothing stamped, exit 0); in `test_ppa_package_list.py` `test_one_release_number` (from caramos-ota 1.7.0 on, both changelogs have one release number: this runs on every PR).
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** **Step 4: Run** the named files and `tools/build/tests`. **Step 5: Commit.** `[build] caramos-ota: a rebuilt CaramOS package reaches machines of its release`.

### Task 3: What a PPA really offers (stream B, M; can start now)

**Files:** Create: `tools/release/ppa.py`, `tools/release/tests/{__init__,test_ppa}.py`, `tools/release/README.md`; Modify: `.github/workflows/pr-checks.yml` (job `qa-tools`: a step "tools/release tests" with the command of Global Constraints)

**Interfaces, produces** (module `ppa`; siblings import it after putting their own folder first in `sys.path`, because `-I` leaves it out):
- `MAIN = "caram-os"`, `TEST = "caram-os-test"`; `TARGET = {MAIN: "ppa:vietnamlinuxfamily/caram-os", TEST: "ppa:vietnamlinuxfamily/caram-os-test"}`
- `class PpaError(Exception)`: no usable answer. Callers print it and exit 2: no answer never means "not there".
- `Fetch = Callable[[str], bytes]`; `fetch(url) -> bytes`: https, `api.launchpad.net`, `launchpad.net`, `launchpadlibrarian.net` and `ppa.launchpadcontent.net` only, also after a redirect; 30 s, 20 MB, two tries.
- `sources(ppa: str, source: str, get: Fetch = fetch) -> list[Entry]`; `Entry(version, status, link)`, every status, every page.
- `index(ppa: str, get: Fetch = fetch) -> dict[str, tuple[str, str]]`: binary → (version, source), from `dists/noble/main/binary-amd64/Packages.gz`. Reuse `unpack` and `compare_versions` of `ppa-packages.py`, loaded by path; do not write them again.
- `State = Enum("State", "ABSENT WAITING FAILED PUBLISHED")`; `look(ppa, source, version, binaries: frozenset[str], get=fetch) -> tuple[State, str]`, the text says what it waits for. The first rule that fits: no entry of that version → `ABSENT`; a build "Failed to build", "Failed to upload", "Chroot problem" or "Cancelled build" → `FAILED` with its page; source not `Published`, no build yet, a build in another state than "Successfully built", or `index` lacks one of `binaries`, or has it, or any binary of this source, at another version → `WAITING`; else `PUBLISHED`.
- `tested_commit(ppa, source, version, get=fetch) -> str | None`: the 40 hex digits of the line `* Commit: <sha>` (Launchpad's file indents it) in the `.changes` file of that entry; `None` when there is no such line. Task 4 writes it.

- [ ] **Step 1: Write the failing tests** with recorded answers as dicts: `test_published_source_without_a_binary_waits` (the plugin case of 22/12: source `Published`, build "Needs building", index at 2.0.0); `test_built_but_not_in_the_index_waits`; `test_part_of_the_binaries_waits`; `test_failed_build`; `test_absent`; `test_published`; `test_every_page_is_read` and `test_endless_pages` (`PpaError`); `test_no_answer_is_no_state` (500, HTML, cut body, wrong JSON types, another host in a page link or a redirect: each `PpaError`); `test_tested_commit` (there, missing, two of them → `PpaError`).
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement;** `python3 -I tools/release/ppa.py main|test SOURCE VERSION` prints the state (exit 0 `PUBLISHED`, 1 any other state, 2 no answer). **Step 4: Run** the tests, and the program once for `xfce4-caramos-plugin` on `main` (reading only). **Step 5: Commit.** `[build] tools/release: what a PPA really offers, builds and index included`.

### Task 4: One upload command for every package (stream B, L; after Tasks 1, 3)

**Files:**
- Create: `tools/release/upload.py`, `tests/test_upload.py`, `tests/test_upload_recipes.py`
- Modify: `packages/{caramos-ota,caramos-desktop,caramos-artwork,caramos-business,caramos-gtk-trim,caramos-ky-so,fastfetch,fcitx5,opensc,printer-driver-captdriver,veyon,veyon/4.11,xfce4-caramos-plugin,xfce4-docklike-plugin,xfdesktop4}/Makefile`: `upload` and `upload-test` are one line each (below), `TOP` where it is missing; `PPA ?=` and caramos-ota's `release` go; `caramos-artwork` gets a target `source` (`dpkg-buildpackage -S -us -uc -d`)
- Delete: what the file map names

**Interfaces, produces:**
```
upload.py FOLDER --ppa main|test [--n N] [--key KEY] [--check-only]      exit 0 sent (or check passed), 1 refused, 2 no answer
upload:       python3 -I '$(TOP)/tools/release/upload.py' <folder> --ppa main --key '$(GPG_KEY)'
upload-test:  python3 -I '$(TOP)/tools/release/upload.py' <folder> --ppa test --n '$(N)' --key '$(GPG_KEY)'
```
- `<folder>` is written out in each Makefile (`caramos-ota`, `veyon/4.11`), not `$(PACKAGE)`. `N` is needed for the two stamped packages, `caramos-ota` and `caramos-desktop`, and refused for all others: they go to the test PPA with their own number.
- `Job(folder, source, version, binaries, ppa, n, commit)`; `read_job(top, folder, ppa, n) -> Job`: from `HEAD`, never the working tree; for a stamped test build `version` is `<base>~test<N>-0caramos1`. For a folder without `debian/changelog` (fcitx5, opensc, veyon) source and version come from `make -s -C <folder> print-version` (Task 1), and `binaries` from the index.
- `mark(tree, folder, sha)`: in the exported copy, for the test PPA only, one line `  * Commit: <sha>` after the last bullet of the newest entry of `debian/changelog`, or at the end of `changelog-entry.txt` where there is no `debian/`. Every test build so says what it was built from. Never committed, never in an upload to the main PPA.
- `World`: a dataclass of functions, all replaced in tests: `launchpad: Fetch`, `github(path) -> object` (GET on `https://api.github.com/repos/VN-Linux-Family/CaramOS/…`, no login), `git(*args) -> str`, `run(command, cwd)`, `now()`.
- `refusals(job, world) -> list[str]`: every check of the table; **all** reasons, not only the first. `build(job, world, work: Path) -> Path` (the signed `.changes`), `send(job, changes, world)`.

**The checks.** T: test PPA, M: main PPA.

| | Check | T | M |
|---|---|---|---|
| 1 | Version: no `~` for M; for T of a stamped package exactly `~test<N>` of this run, N from 1, no leading zero; the changelog's first entry is not `UNRELEASED` | ✓ | ✓ |
| 2 | The version is higher than every version of this source on that PPA, whatever its status | ✓ | ✓ |
| 3 | `HEAD` is on GitHub: T: on `caramos-1.7-packages` or `main`; M: it is what the release's tag on GitHub points to: `v<release>` or `ota-<release>`, `<release>` from caramos-ota's changelog; for a rebuild `ota-<release>-<k>`, `<k>` the higher Debian revision of the two changelogs when it is 2 or more | ✓ | ✓ |
| 4 | Every name of `REQUIRED` has a check run on `HEAD` that ended with `success` (a run repeated counts once, the last), and no other check run of `HEAD` failed. `REQUIRED` = the jobs of `pr-checks.yml`; for M also `Build ISO cinnamon (dev)` and `Build ISO xfce (dev)` | ✓ | ✓ |
| 5 | `tools/unconfirmed_copyright.py` exits 0; run in the exported tree | – | ✓ |
| 6 | `caramos-artwork`: `tools/vendor.py check vendor` exits 0 in the exported tree | ✓ | ✓ |
| 7 | Order, same PPA: `caramos-desktop` needs `caramos-artwork` at the number of this tree `PUBLISHED`; `caramos-ota` needs `caramos-desktop` of the same release number (T: the same `~test<N>`) `PUBLISHED` (TC-REL-02) | ✓ | ✓ |
| 8 | `caramos-desktop` and `caramos-ota`: every package of `ppa_packages.json` is `PUBLISHED` on the main PPA at the listed version; for T, there or on the test PPA, at the listed version or a higher one (before the number 1.7.0 the list is older than the packages) | ✓ | ✓ |
| 9 | Tested (TC-REL-02): the test PPA has this source `PUBLISHED`: stamped packages as `<release>~test<N>`, the highest N; others at this very version. T is its `tested_commit`. `git diff --name-only T HEAD -- packages/<folder>` is empty, except for the files the stamp writes: `debian/changelog` of the two stamped packages, `constants.py`, `release_metadata.py`, `release_history.py`, `ppa_packages.json` | – | ✓ |
| 10 | An unstamped package that is already on the test PPA at this version is not sent again: exit 0 "already there" when its folder is unchanged since its `tested_commit`, else refused: it needs a new number | ✓ | – |
| 11 | `caramos-desktop`: the newest finished run of `cinnamon-patches.yml` succeeded, is younger than 24 hours and began after `HEAD` was committed; no open issue has the title that workflow writes. The message names the command that starts a run | ✓ | ✓ |

- Check 9 fails closed: no `Commit:` line (test builds 1 to 3 have none) means "not tested". A commit that this clone does not have is a refusal that says `git fetch`.
- **Build:** `git archive HEAD` of the whole repository into a new folder below `~/.cache/caramos-release/` (Docker cannot see every `/tmp`), stamped there for T with `--n N` and marked, then `make -C <folder> source` there, then exactly one `*_source.changes` below `packages/`, whose `Source:` and `Version:` are the job's. `debsign -k<key>`, then `dput -c /etc/dput.cf <TARGET[ppa]> <changes>`. The folder is removed at the end, also after a failure. `GPG_TTY` is set when there is a terminal.
- Check 10 comes before check 2, which would refuse the same number.
- A commit that changes only `.md` files has no check runs, because the workflows skip it. Check 4's message then names the two commands that start them (`gh workflow run pr-checks.yml --ref <branch>`, and `build.yml` for M); the program starts nothing itself.
- Checks come before the build, and nothing is signed when one refuses.

- [ ] **Step 1: Write the failing tests.** `test_upload.py`, a `World` where everything is right and, per check, one change that must produce exactly one refusal: `test_all_good_is_sent` (T and M); `test_a_tilde_never_goes_to_main`; `test_unreleased`; `test_version_not_higher` (equal; lower; higher than the published one but equal to a `Deleted` one); `test_not_the_tag` (no tag; another commit; a rebuild on the old release's tag); `test_red_missing_or_running_check` (a required name missing, with the command in the message; failed then repeated with success → good); `test_unconfirmed_picture`; `test_artwork_changed_without_a_number`; `test_ota_before_desktop` (`ABSENT`, `WAITING`, another N); `test_desktop_before_artwork`; `test_a_listed_package_is_not_there`; `test_not_through_the_test_ppa`; `test_source_differs_from_the_tested_one` (one file of `payload/`; only stamped files → good; no `Commit:` line); `test_same_number_other_content` (and: unchanged → "already there", nothing sent); `test_the_mark` (three changelog forms; none for M; the repository's own files untouched); `test_patch_check` (red; 25 hours old; older than the commit; issue open); `test_no_answer_is_exit_2` for Launchpad and GitHub; `test_all_reasons_at_once`; `test_required_names_are_in_the_workflows` (reads the job names of `pr-checks.yml` and `build.yml`, matrix included).
  `test_upload_recipes.py`, the real `make upload` and `make upload-test` of a copied tree in a new git repository, with stand-ins first in `PATH` as the old tests had them: `test_every_upload_goes_through_the_tool` (every `packages/**/Makefile` with a target `upload`: no `dput`, `debsign` or `ppa:` outside `tools/release/`); and the cases of the three deleted files that still mean something: `N` missing, `0`, `01`, `x`; `PPA=` on the command line and in the environment ignored; the `.changes` with another version or source refused before signing; a `~/.dput.cf` with a `[ppa]` stanza ignored; uncommitted changes left out; a real `dpkg-buildpackage -S` of a minimal package.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement**, `ppa.py`'s interface as Task 3 gives it.
- [ ] **Step 4: Run** `tools/release` and `tools/build` tests, `test_release_pictures.py` and `make -C packages/caramos-ota validate`; then `upload.py caramos-ky-so --ppa test --check-only` for real (reads only).
- [ ] **Step 5: Commit.** `[build] tools/release: one upload command, with every check a program can make`.

### Task 5: The 5% row of a handover release (stream B, M; after Task 4; TC-ROL-18)

**Files:** Create: `tools/release/rollout_row.py`, `tests/test_rollout_row.py`; Modify: `tools/release/upload.py`, `packages/caramos-ota/tests/fake_landing.py` (the new request), `plan-phase-4a-engine.md` ("What the landing must have", item 4: points here)

**The contract for the landing's author.** `POST /api/rollout`, `Authorization: Bearer <token>`, body `{"schema": 1, "release": "1.7.0.2", "percent": 5}`.
- 201 with the same three fields: created. 409 with `{"schema": 1, "release": …, "percent": <now>}`: there is one, unchanged. 401: wrong token. 400: anything else, also `percent` other than 5. The row appears on `/quan-tri` as made by "lệnh tải lên".
- **The token can do only this:** create a 5% row for a release that has none. It cannot change, raise, stop or delete a row, so a stolen one opens nothing to anybody. The landing keeps it as a secret of its deployment; the person who uploads keeps it in `~/.config/caramos-release/rollout-token`, mode 600.

**Interfaces, produces:** `handover_release(tree: Path) -> str | None`: the string constant `HANDOVER_RELEASE` at the top level of a `migration.py` under `caramos_ota_update/migrations/*/`, read with `ast`, never imported; none → `None`; two files with it, or a value that is no release number → `RowError`. (The constant is phase 4b's, design 4.5; 1.7.0 has none.) `ensure_row(release: str, token_file: Path, landing: str = LANDING) -> None` raises `RowError(text)`.
- `upload.py` for M, any folder, when `handover_release(tree)` equals the release in caramos-ota's changelog: `ensure_row` after signing and **before `dput`**, every time.
- `ensure_row`: 201 → ask `GET /api/rollout?release=…` until it says 5, at most one minute. 409 with 5 → go on (a second run). 409 with 0 → stop: this release was stopped. 409 with any other number → stop: the release is already open to more than 5%. Everything else, and a token file that is missing, empty or readable by others → stop. No redirect is followed. `CARAMOS_RELEASE_LANDING` is accepted only for `http://127.0.0.1:<port>`.

- [ ] **Step 1: Write the failing tests** against `FakeLanding`, extended by `POST` (`landing.token`, `landing.created`): `test_error_then_silence_then_created` (TC-ROL-18: twice nothing is sent and the reason is printed; the third time the order of events is row, `dput`); `test_existing_row` (5 → sent; 0, 25, 100 → not); `test_wrong_token`, `test_token_file` (missing, empty, mode 644); `test_the_token_is_never_shown` (not in output, not in an exception, not in the arguments of a process); `test_a_hotfix_after_the_handover_makes_no_row`; `test_a_fixed_handover_has_its_own_row`; `test_1_7_0_makes_no_row` (this repository: `handover_release` is `None`); `test_test_uploads_make_no_row`.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** **Step 4: Run.** **Step 5: Commit.** `[build] tools/release: a handover release gets its 5% row before anything is uploaded`.

### Task 6: The chain and the tag (stream B, M; after Task 4)

**Files:** Create: `tools/release/release.py`, `tests/test_release.py`; Modify: root `Makefile`, `tools/release/README.md`

**Interfaces, produces** (root `Makefile`, `VERSION`, `N` checked by the program):

| Command | What it does |
|---|---|
| `make upload-test N=<n>` | `release.py upload --ppa test --n N`: the whole chain to the test PPA |
| `make tag-release VERSION=x [ISO=1]` | `release.py tag`: checks, then an annotated tag, pushed. `x.y.z` → `v…`; `x.y.z.n` → `ota-…`, or `v…` with `ISO=1`; a rebuild → `ota-<x>-<k>` (check 3), never an ISO |
| `make upload-release VERSION=x` | `release.py upload --ppa main --version x`: the whole chain to the main PPA; `VERSION` must be the release in the changelog |

- `chain(tree, on_ppa) -> list[list[str]]`, groups of folders: the single packages whose version in the repository (`repository_versions` of Task 1, without `caramos-artwork`) is not `PUBLISHED` on the main PPA, together; for M that is also the listed version, which `check-release` has proved; `caramos-artwork` if its number is not on this PPA; `caramos-desktop`; `caramos-ota`.
- `upload`: (1) print the chain with versions; (2) `refusals` of every member, leaving out check 7 and those entries of check 8 that this chain itself will send: any reason stops before the first byte is sent; (3) build and sign all, so the passphrase is asked for once, at the start; (4) per group: send what is `ABSENT`, then `look` every 2 minutes until all are `PUBLISHED`; run the full `refusals` before each `send`; (5) print the final table. `ABSENT` for 60 minutes after sending stops with "Launchpad did not take it; it wrote an e-mail". `FAILED` stops with the build's page and the command `prepare-rebuild`. `PpaError` while waiting: tried again, stops after 30 minutes without an answer.
- **Run again:** a member that is `WAITING` or `PUBLISHED` at its version is not built or sent again. No file remembers anything; Launchpad is the state.
- `tag`: `HEAD` is GitHub's `main` right now; `check-release VERSION` passes; the ISO checks and every check of M except 3 (the tag does not exist yet), 7 and 8's own chain pass for the whole chain; **no package changed without a new number**: for each folder with a changelog, when `git diff --name-only <last v* or ota-* tag> HEAD -- packages/<folder>`, without `README.md` and `tests/`, is not empty, its first version is not on the main PPA (an `UNRELEASED` one is printed and left out); the submodule's commit is what a tag `v*` of its repository points to, and that release is on GitHub; the tag does not exist; the landing answers `GET /api/rollout?release=<x>` as the contract says. It prints what the tag starts ("two ISOs go public" for `v*`), asks to type the number, then `git tag -a` and `git push origin <tag>`.

- [ ] **Step 1: Write the failing tests** with the `World` of Task 4 and a clock: `test_the_order` (1.7.0's table; artwork already there → left out; nothing single to send); `test_nothing_is_sent_when_one_member_is_refused` (the last one); `test_waits_until_a_machine_could_install_it` (caramos-ota not sent while the index lacks one binary of `caramos-desktop`); `test_a_second_run_goes_on` (cut after each member; no version sent twice); `test_a_failed_build_stops`; `test_never_accepted`; `test_wrong_version_typed`; `test_tag_kinds` (the four of the table); `test_a_rebuild_sends_one_package` (`caramos-desktop` at `-0caramos2`: caramos-ota, already there, is not sent); `test_tag_refuses` (behind `main`; ISO build running; plugin changed without a number; App Center between two releases; tag there; landing answers HTML); `test_tag_needs_the_number_typed`.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** **Step 4: Run;** `release.py upload --ppa test --n 4 --check-only` once for real. **Step 5: Commit.** `[build] tools/release: one command uploads a release in order, one makes its tag`.

### Task 7: Half a release on the PPA harms nobody (stream C, M; after 4a Task 15, Task 2)

**Files:** Create: `packages/caramos-desktop/tests/test_half_release.py`; Modify: `.github/workflows/apt-repair.yml` (from 4a Task 15: runs this file too; its paths get the file, `debian/control` and `debian/*.d/*.depends` of `caramos-desktop`)

**Interfaces, consumes** (from 4a Task 15, `packages/caramos-desktop/tests/apt_root.py`): `Packages.caramos(name, release, revision=, needs=)`, `.empty(name, version, depends)`, `.business(release)`, `Repo.publish(debs)`, `AptRoot.apt_get(…)`, `.states()`, `Engine.check(…)`; `version(release, revision)`. The set is made of the real `.deb` files of `make -C packages/caramos-desktop debs`.

**The states.** PPA at release 1; release 2 arrives in the chain's order; after each prefix (nothing, single packages, + artwork, + desktop, + caramos-ota):

| Machine | Daily check | A person: `apt-get upgrade`, `apt-get dist-upgrade` |
|---|---|---|
| A. 1.x: old caramos-ota, `caramos-business`, no `caramos-desktop` package | (its engine takes the newest of what it has; stands for it: `apt-get install` of the installed names) single packages early, nothing of the set ever | the same; no `caramos-desktop` or artwork package appears |
| B. built from packages, release 1 | nothing before caramos-ota 2; then everything, in one check | the set moves whole or not at all |
| C. from release 2's ISO, before the PPA has it | nothing, no downgrade | nothing |

After every state: no package removed, `apt-get check` exits 0, the installed set has one version, `dpkg --audit` is silent.

- [ ] **Step 1: Write the tests:** `test_every_prefix_for_the_daily_check` (A, B, C), `test_every_prefix_for_a_person_with_apt` (A, B, C, both commands); `test_a_floor_that_is_not_there_holds_the_set` (the set needs `caramos-ota` or `caramos-artwork` of release 2, not published: kept back, nothing removed); `test_a_rebuilt_set_goes_in` (release 2, revision 2, caramos-ota at revision 1: the daily check takes it; review R3 from end to end); `test_half_the_set_in_the_index` (three of six binaries: kept back); `test_a_cut_in_the_middle_then_the_next_check` (B, state "+ desktop", a person's `apt-get upgrade` killed while it unpacks; the next check brings the set to one version).
- [ ] **Step 2: Run them.** They describe what apt does, so most pass at once. Prove each by breaking it: a set without its `=` dependencies turns the second and fifth red, the old `listed()` the fourth. A real failure is fixed in the package's `Depends`, in this PR.
- [ ] **Step 3: A rule in `packages/caramos-desktop/README.md`:** a package that uses something new of caramos-ota or caramos-artwork raises its floor to that number (`caramos-ota (>= 1.7.0.1~)`), because a person with apt gets `caramos-desktop` first.
- [ ] **Step 4: Run** the file alone; its time goes into the PR (goal: below 4 minutes; nothing of it runs in `desktop-scripts`: that job's test pattern leaves it out the way 4a Task 15 leaves out its long cases). **Step 5: Commit.** `[build] caramos-desktop: every state between two uploads, with the real apt`.

### Task 8: A shorter release list, and the emergency stop (stream D, M; after Tasks 4, 5, 6)

**Files:** Modify: `docs/release-process.md`, `docs/release-version-tracking.md`, `AGENTS.md` (the version line of "Cấu hình Version", the paragraph on tags, and the list of CI jobs), `packages/caramos-ota/README.md` and `README_EN.md` (the release commands), `packages/README.md`; Test: `packages/caramos-desktop/tests/test_release_pictures.py`

**`docs/release-process.md`, at most 150 lines (293 today), Vietnamese.** The section "caramos-convert" of phase 3's Task 13 comes on top. Its parts:
1. **Các bước (1.7.x), 12:** 1 sửa gói; 2 test và `lp-build`; 3 đóng số và ghi chú (`prepare-release`, khối ghi chú, `check-release`); 4 PR, xanh thì merge; 5 `make upload-test N=…` (chờ luôn tới khi cài được); 6 kiểm trên VM có PPA thử; 7 `make tag-release VERSION=…`; 8 `make upload-release VERSION=…` (chờ luôn); 9 (chỉ bản bàn giao) tăng 5% → 25% → 100%; 10 (chỉ bản có ISO) README; 11 landing; 12 ghi chú nơi khác. Each step: the command, and what a person must still judge. A line that only says what a command checks is dropped: the command prints it.
   From 1.7.0 until the handover is at 100%, a change also needs its migration "superseded by package"; one sentence, as now.
2. **Chỉ dựng lại gói** (`prepare-rebuild`, then steps 4 to 8 with the same release: three lines).
3. **Dừng khẩn** (below). 4. **Khi bản mới có lỗi** (the table "Going back" of Task 12, for any release). 5. **Việc không bao giờ làm** (delete a package that machines have, rename the PPA, add to caramos-ota's `Depends`).
6. **So với 1.6.x:** 15 steps then, 14 on 21/12, 12 now, counted the same way (M1 item 2), with a link to the last commit that has the 1.6.x list. That list goes: once caramos-ota 1.7.0 is on the PPA, 1.6.x cannot be released any more.

**The emergency stop** (TC-ROL-08), written for somebody who has never done it, doable in 5 minutes: open `/quan-tri`, set the release to 0% (create the row if there is none), read the address `…/api/rollout?release=<x>` and see 0; a stopped handover stops with **its own** number, also when a hotfix is newer; tell the owner; then a fixed release with a new number as soon as possible, on both PPAs. Then "Những máy lệnh dừng không tới được", one line each, all eight:
   - caramos-ota below 1.7.0: no gate, takes the newest at once;
   - a machine that already has the stopped caramos-ota keeps it and runs its migrations;
   - a machine that never hears the 0% takes the release when its 14 days without an answer are over, which can be the day it came out;
   - a person who runs apt or Mint's Update Manager;
   - a single package left half installed (`caramos-business`): apt takes the PPA's version along;
   - a machine whose CaramOS set only the next release can repair gets nothing else either, security updates included, until the fixed release;
   - a machine that heard 0% and lost it (`rollout.json` broken or deleted, disk full that day) takes the release when the site then does not answer; the stop works again when it answers;
   - a machine whose disk stalls for more than 160 seconds while it hears the 0% (ruling in the review of 4a Task 4).

- [ ] **Step 1: Change `test_release_pictures.py`** to the new headings (`check-release` in a code block before the step with "gắn tag"), and add there `test_release_list_names_real_commands`: every `make …` command in a code block of `release-process.md` is a target of the Makefile it names. See both fail.
- [ ] **Step 2: Rewrite the documents.** Every place that says `make release` publishes something is corrected (`AGENTS.md`, `release-version-tracking.md`, caramos-ota's READMEs): the root target builds an ISO on this computer, nothing else. The two sentences that 2c Task 14 plans for this file are not needed any more: checks 5 and 7 make them true. The controller tells that task.
- [ ] **Step 3: Read it once as a stranger** (TC-REL-01): follow the 12 steps for an invented 1.7.0.1 up to step 4 on a scratch branch, and time finding and reading the stop section. Record both in `qa-runs/phase-4a-release.md`.
- [ ] **Step 4: Run** the changed tests. **Step 5: Commit.** `[docs] Phát hành 1.7.x: 12 bước, và cách dừng khẩn`.

### Task 9: The branch is ready for `main` (stream D, S; can start now)

**Files:** Create: `tools/qa/tests/test_ready_for_main.py`; Modify: `.github/workflows/{desktop-piuparts,adoption-tables}.yml` (and `apt-repair.yml` when it is there): `branches: [main, caramos-1.7-packages]` for pull requests and pushes

The checklist "Khi gộp 1.7.0 vào `main`" of `docs/caramos-1.7-packages/README.md` becomes tests. They read caramos-ota's changelog: below `1.7.0-0caramos1` only the first runs, the others skip with that reason. The release PR carries the number, so it is red until everything is done.

- [ ] **Step 1: Write the tests:**
  - `test_workflows_of_the_branch_run_for_main`: each workflow that names `caramos-1.7-packages` under `branches:` also names `main` there. (Red today for two files.)
  - `test_no_workflow_checks_out_the_branch`: no `ref: caramos-1.7-packages`.
  - `test_frozen_copies_are_gone`: the three files the README names for deletion.
  - `test_the_gate_is_recorded`: `qa-runs/phase-4a.md` has a table with a row for every test case of the GĐ4a gate, each "đạt" or "anh đồng ý bỏ qua", with a link. The cases are read from `qa.md`: every heading `**TC-…**` whose brackets hold `GĐ4a` or `4a`, plus REG-01..17, plus every P0 of GĐ2 and GĐ3.
  - `test_the_engine_is_connected`: `rollout.URL` is not empty (4a Task 14).
  - `test_the_ledger_marks_are_fixed`: `SEEDED_UP_TO` in `test_superseded.py` is the newest migration without the field `superseded_by_package`.
- [ ] **Step 2: Run,** see the first fail; add the branches; pass. Prove the others on a copy of the tree stamped 1.7.0: each fails there today with a message that says what to do.
- [ ] **Step 3: README:** the checklist is replaced by "Task 11 of `plan-phase-4a-release.md`; `test_ready_for_main.py` says what is missing". **Step 4: Commit.** `[build] CI: what has to be done before 1.7 goes into main, as tests`.

### Task 10: The whole chain on the test PPA (stream E, M; the controller, two VMs; TC-REL-04 first half, TC-PKG-08)

**Before:** Tasks 1 to 7 merged; 2e's ISO from packages. **Files:** Modify: `qa-runs/phase-4a-release.md`

- [ ] **Step 0: Owner's OK** for the test uploads of phase 4a, asked once by the controller, for the test PPA only.
- [ ] **Step 1:** `make upload-test N=<n>`, the next free N. It is the first run with a real Launchpad: write down each wait. Expected order: `caramos-business` 0.4.3 and other single packages, `caramos-artwork`, `caramos-desktop`, `caramos-ota`.
  A single package has the same number on both PPAs, and its test build has one more changelog line. A test VM that has the test build does not notice the released one; go back to a snapshot before a check that is about the main PPA.
- [ ] **Step 2: Refusals with the real servers,** nothing may arrive: the same N again; `make -C packages/caramos-ota upload` (a `~`-free number whose release has no tag); `upload-release VERSION=1.7.0` before the tag exists.
- [ ] **Step 3: Cut it** (Ctrl-C) while it waits for `caramos-desktop`, run it again: nothing is sent twice.
- [ ] **Step 4: Half a release on machines.** While caramos-ota N is not there yet, on `caram2a` and `caramxfce2a`, with N−1 installed: the daily check changes nothing; a snapshot, then `apt-get dist-upgrade`: nothing removed, `dpkg --audit` silent. Back to the snapshot.
- [ ] **Step 5:** ISOs of both editions with the same N (2e's `test_n`), for the 4a gate. The gate itself (design 6, phase 4a, item 4) is not in this plan; its record is `qa-runs/phase-4a.md`.
- [ ] **Step 6: Commit.** `[docs] 1.7 phase 4a: the upload chain on the test PPA`.

### Task 11: 1.7 goes into `main` (stream E, L; the controller and the owner)

**Before, all of them:** 1.6.0 released, and the last 1.6.x that the owner wants; phases 2 and 3 signed; the 4a gate signed in `qa-runs/phase-4a.md`; 4a Task 14 merged (the landing is live, TC-REP-07); the source of the five wallpapers and the lotus picture known (`unconfirmed_copyright.py` exits 0); open 1.x security fixes released on `main` first.

- [ ] **Step 1: Freeze.** No pull request goes into `main` or into `caramos-1.7-packages` from here to the end of Task 12, except for this release. Open branches of phase 4b wait; they are later based on `main`.
- [ ] **Step 2: `caramos-1.6`,** a branch from the last commit of `main` before 1.7, with one PR into it that adds its name to the triggers of `pr-checks.yml` and `build.yml`. **It is needed only until caramos-ota 1.7.0 is on the PPA.** A 1.6.x hotfix in that time is made there and released with the old commands of that branch, and its migration comes into 1.7 before the tag. Afterwards nothing below 1.7.0 can reach a machine, and the branch is closed.
- [ ] **Step 3: The last merge of `main`,** a branch `caramos-1.7-release` from `caramos-1.7-packages`, whose pull request goes into `caramos-1.7-packages`. Seven files conflicted on 23/12; what an earlier merge has settled stays settled:

  | File | Take |
  |---|---|
  | `.github/workflows/rebuild-alerts.yml` | the branch's |
  | `packages/caramos-ota/MIGRATIONS.md` | both |
  | `po/caramos-ota/caramos-ota.pot`, `vi.po` | generated again; `main`'s new translations kept |
  | `caramos_ota/cli.py` | by hand; `look_sources_changed()` stands before the `if waiting:` block of `runner.run` |
  | `caramos_ota/release_metadata.py` | as `docs/caramos-1.7-packages/README.md` says |
  | `packages/xfce4-caramos-plugin/debian/changelog` | `main`'s, and a new entry **2.20.1** for the branch's own change (`8f3679df`) |

  Also, as in every merge of `main`: inventory and takeover paths, the marks of `test_superseded.py`. A migration that was written before 1.7.0 and comes in now gets a new id.
- [ ] **Step 4: The number,** in the same pull request (the one time a release number is stamped on this branch): `prepare-release VERSION=1.7.0`; the release notes; `release-history`; `check-release`. The notes, Vietnamese first, say among other things: the daily count is now made from the computer's id and a network card's address; with automatic updates off and system fixes on, packages CaramOS rebuilds wait for a check by hand; and the line that 2c Task 12's report gives for them. The files `test_ready_for_main.py` names are deleted. All checks green, then merged into `caramos-1.7-packages`.
- [ ] **Step 5: Tested again.** The chain on the test PPA must come from this commit, because whatever `main` brought is in no earlier test build: `make upload-test N=<next>`, and on both VMs: install, daily check, login, the change that `main` brought. Check 9 refuses the release without this. When the change is more than a hotfix, the gate says which of its cases run again.
- [ ] **Step 6: The PR from `caramos-1.7-packages` into `main`.** The review reads what no earlier review saw: `git show --remerge-diff` of the merges, the stamp, the workflows. All checks green, the path-filtered ones included (Task 9), and `apt-repair.yml` run by hand.
- [ ] **Step 7: Owner's OK,** by name for this PR. Then **a merge commit, never squash or rebase:** squashing makes one commit of hundreds, and `git blame` and every later merge of an open branch lose their base. `main` has not moved since the last merge into the branch, else back to Step 3.
- [ ] **Step 8: On `main`:** both ISO builds and `PR checks` green on the merge commit; `cinnamon-patches`, `rebuild-alerts` and `original-copies` started by hand once and green (they now read `main`).

### Task 12: Release day (stream E, M; the controller and the owner; TC-REL-04)

Early in the day and early in the week, so that people are there while machines update.

- [ ] **Step 1: Owner's OK for the release,** in words that name 1.7.0. An OK for Task 11 is not one.
- [ ] **Step 2:** The App Center's own release, if the submodule moved; `latest.json` offers it.
- [ ] **Step 3:** `make tag-release VERSION=1.7.0`. The tag's build makes both ISOs, R2, SourceForge and the GitHub Release.
- [ ] **Step 4:** Install one ISO of each edition from the public address on a VM; one `caramos-ota --check`: nothing to do, no error.
- [ ] **Step 5:** `make upload-release VERSION=1.7.0`. Last point to stop: before it sends caramos-ota it waits for `caramos-desktop`; after Ctrl-C there, machines in use have at most the single packages.
- [ ] **Step 6:** README and landing (`releaseNotes`, `VERSION`, the preview picture), then the notes elsewhere. The page of `caramos-convert` stays private until the owner agrees.
- [ ] **Step 7: Watch for two days** on the statistics page: machines per version, the codes `failed` and `rollout-unreachable`; and the tickets.
- [ ] **Step 8: Afterwards,** one PR into `main`: `caramos-1.7-packages` out of all workflow triggers, `AGENTS.md` and the project's README say that work happens on `main`; `caramos-1.6` and `caramos-1.7-packages` closed; hotfixes are 1.7.0.n from `main`, with the 12 steps. `[docs] 1.7.0: làm việc trên main`.

**Going back:**

| Fault found | What machines have | What to do |
|---|---|---|
| Before the tag | nothing | Fix by a PR into `main`, then Task 11 Step 5 again for the changed source. If it takes days, 1.6.x hotfixes go on from `caramos-1.6`. The merge is not reverted: a reverted merge cannot simply be merged again |
| After the tag, before caramos-ota is on the PPA | new installs from the ISO only | `r2-upload.yml` with the last 1.6 tag puts the old ISO back; the landing's `VERSION` back; the GitHub Release marked as a pre-release. The number 1.7.0 is used up: the fix is **1.7.0.1**, with `ISO=1`. Packages already on the PPA stay: they are on no machine in use, and the single ones were tested on 1.6.x |
| caramos-ota 1.7.0 is on the PPA | every machine within about a day | **There is no way back and no stop** for machines below 1.7.0: they have no gate. 0% for 1.7.0 anyway, for those on 1.7.0's own path. Then 1.7.0.1 with the fault taken out (`git revert` of the change, not of the merge), through the test PPA like any release. Do not delete 1.7.0 from the PPA: machines have it, and Launchpad does not offer 1.6.x again by itself |
| A notice is needed | | The notices channel on `/quan-tri` reaches every machine, older ones too |

---

## Notes carried here from the ledgers

| Note | Where |
|---|---|
| Copyright tool first in every upload; `vendor.py check vendor` for the artwork's main upload; artwork before `caramos-desktop` | checks 5, 6, 7 (Task 4) |
| `caramos-business` 0.4.3 before or with 1.7.0; its Timeshift fault | the chain's first group. The fault is not fixed by this plan; it stays with that package |
| `docs/release-process.md` must say that caramos-ota's `make source` runs the copyright tool | not needed: `upload.py` runs it (Task 8) |
| Never rename the PPA, never delete a package, frozen `Depends` | Global Constraints, Task 8 part 5 |
| Merge of `main`: marks of `test_superseded.py`, new ids for late migrations, `look_sources_changed()`, the package list | Task 11 Steps 3, 4; Tasks 1, 9 |
| Overlay pictures out of the ISO before the tag | 2e; `unconfirmed_copyright.py` and the gate stop the release without it |
| `ref:` in the workflows of `main`, the PR for `original-copies.yml`, AGENTS.md's CI part | Tasks 8, 9, 11. If that small PR is not merged before, the file arrives with 1.7 |
| No age limit on Mint's index in the daily checks | left as it is: an old index shows as an old version, and check 11 asks for a run of today |
| Seven limits of the stop, and the eighth | Task 8 |
| 4a Task 14 before the number | Tasks 9, 11 |
| Lintian override `odd-historical-debian-changelog-version` stays | nothing to do: `caramos-desktop`'s file is not touched |

## Cần anh quyết (đã chọn sẵn và làm theo, anh đổi lúc nào cũng được)

1. **1.7.0 tới các máy đang dùng thế nào?** (a) Tới mọi máy trong khoảng một ngày, như các bản trước. (b) Ra trước một bản 1.6.x có sẵn phần phát dần, chờ vài tuần cho mọi máy lên, rồi mới ra 1.7.0 từ 5%.
   - Đã chọn (a). 1.7.0 chưa chuyển máy cũ sang gói mới, nên với các máy này nó giống một bản cập nhật thường. Bản đáng lo là bản chuyển máy, và bản đó có phát dần.
   - Anh chọn (b): thêm một bản 1.6.x, 1.7.0 ra muộn hơn vài tuần. Đổi lại, 1.7.0 dừng khẩn được.
2. **Khi gấp có được bỏ qua PPA thử không?** (a) Không, mọi bản đều qua đó. (b) Có một công tắc cho lúc gấp.
   - Đã chọn (a). Lúc gấp là lúc dễ sai nhất. Cái giá là phải chờ Launchpad dựng thêm một lần, có hôm mất vài giờ.
   - Anh chọn (b): thêm một tham số, bắt buộc ghi lý do.
3. **Lệnh tải lên đăng nhập trang quản trị bằng gì để tạo dòng 5%?** (a) Một mã riêng chỉ tạo được dòng 5% cho bản chưa có dòng, không sửa, không tăng, không xóa được gì. (b) Dùng tài khoản quản trị. (c) Anh tự bấm tạo dòng trước mỗi lần.
   - Đã chọn (a). Mã này có lộ ra thì cũng không ai dùng nó để mở bản mới cho mọi máy hay dừng một bản được. Cần anh tạo mã đó một lần, trước bản chuyển máy; 1.7.0 chưa cần.
   - Anh chọn (c): bớt một phần của việc 5, nhưng thêm một bước tay có thể quên.
4. **Sau khi 1.7.0 ra có giữ 1.6.x không?** (a) Chỉ giữ nhánh 1.6 tới lúc caramos-ota 1.7.0 lên PPA. (b) Giữ lâu dài.
   - Đã chọn (a). Khi 1.7.0 đã ở trên PPA thì mọi máy lấy số cao nhất, bản 1.6.x mới không tới được máy nào.
5. **Các gói lẻ (plugin Xfce, bản doanh nghiệp, fcitx5…) có phải qua PPA thử không?** (a) Có, cùng một lệnh, cùng các bước kiểm. (b) Không, như hôm nay.
   - Đã chọn (a). Hôm nay các gói này lên thẳng PPA chính mà không lệnh nào kiểm gì. Lưu ý từ 1.7.0: gói lẻ mới chỉ tới máy cùng một bản CaramOS mới.
6. **Danh sách bước của 1.6.x trong tài liệu phát hành** được bỏ, chỉ để lại đường dẫn tới bản cũ, vì không còn dùng tới.

**Chỉ anh làm được, và 1.7.0 phải chờ:** cho biết nguồn của năm hình nền và hình hoa sen ở menu USB (hoặc bảo thay hình khác); đồng ý nối vào trang CaramOS thật; đồng ý gộp vào `main`; đồng ý phát hành.

**Chưa có ai lập kế hoạch:** đợt kiểm trên máy ảo và máy thật trước khi phát hành (thiết kế mục 6, giai đoạn 4a, việc 4). Việc 11 phải chờ kết quả đợt đó.

## Coverage

| Spec | Tasks |
|---|---|
| Design 6, 4a item 3: `upload-test` to the test PPA; the release upload refuses a `~` | 4 |
| — the 5% row before the upload | 5 |
| Design 6, 4a item 5: merge, tag, ISO, PPA; `caramos-convert` private | 11, 12 |
| Design 4.1.3: the list written by the version script | 1; rebuilt packages 2 |
| Design 4.8: numbers, test builds | 2, 4 |
| Design 4.9: steps 2 to 8 | 1, 4, 6, 8 |
| Design 4.10: the upload's side; limits of the stop | 5, 8 |
| Review R2, R3 | 1; 2, 7 |
| TC-PKG-05 "Từ GĐ4a" | 1 |
| TC-PKG-08, 13 | 4 (CI), 10 (real) |
| TC-PKG-14 | 4 (check 5), 6 (before the tag) |
| TC-ROL-08 | 8 |
| TC-ROL-18 | 5 |
| TC-REP-07 | the landing's author; asked again by `tag-release` (6) and before Task 11 |
| TC-REL-01 | 8 |
| TC-REL-02 | 3, 4 (checks 7, 9), 6, 10 |
| TC-REL-04 | 10, 11, 12 |
| The GĐ4a row of qa.md 6 | recorded by the gate; Task 9 refuses the release without the record |
| Not here: the landing's code (4a item 2), the gate (item 4), TC-REL-03 (4b), TC-REP-06 (the landing) | — |
