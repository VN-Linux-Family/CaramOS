# CaramOS 1.7 packages, phase 4a (release tooling and the 1.7.0 release): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. The streams of "Parallel streams" run at the same time, each in its own worktree.

**Tóm tắt cho anh.** Kế hoạch này gồm ba phần: các lệnh phát hành cho 1.7.x, đợt kiểm trên máy trước khi phát hành, và thứ tự từng bước của ngày ra 1.7.0. Có 16 việc.

- **Người làm chỉ còn ba lệnh:** tải bản thử, gắn tag, tải bản thật. Trước khi tải, lệnh tự kiểm: test đã xanh trên đúng bản mã nguồn đó, mọi hình đã rõ nguồn, số phiên bản cao hơn bản đang có, bản này đã qua PPA thử. Thiếu một điều là dừng. Danh sách bước ngắn từ 14 xuống 12.
- **Các gói lên theo thứ tự cố định,** gói sau chờ gói trước dựng xong hẳn. Trước gói cuối cùng, gói tới mọi máy, lệnh hỏi lại một lần. Máy nào cập nhật đúng lúc mới lên được một nửa thì giữ nguyên bản cũ, không mất gói nào. Việc này được thử bằng bộ cài gói thật.
- **Trước khi phát hành, 1.7.0 được thử đúng con đường của người dùng:** máy 1.6.x đã phát hành tự cập nhật lên bản này, khởi động lại, gõ tiếng Việt, mở các ứng dụng CaramOS.
- **Điều anh cần biết nhất:** 1.7.0 tới mọi máy đang dùng trong khoảng một ngày. Nếu có lỗi nặng thì gỡ nó khỏi kho: máy chưa cập nhật giữ nguyên bản cũ và không hỏng gì, máy đã cập nhật chờ bản sửa 1.7.0.1. Việc gỡ chỉ làm khi anh đồng ý. 1.7.0 cũng chưa chuyển máy cũ sang gói mới; việc đó để bản sau, phát dần từ 5%.
- **Bộ cài mà nút tải đang trỏ tới không bao giờ bị xóa,** kể cả khi 1.7.0 lỗi và phải ra 1.7.0.1. Muốn quay lại bộ cài cũ thì chỉ cần đổi nút tải trên trang.

Làm được ngay: việc 1, 3, 9, 13 và 14. Không việc nào tải lên PPA chính, gắn tag hay nhập vào nhánh chính khi anh chưa đồng ý. Trước ngày phát hành cần anh bốn điều, ghi ở cuối file cùng các chỗ tôi đã chọn thay anh.

**Goal:** One command uploads a CaramOS release to a PPA in the right order and refuses everything a program can see is wrong; the gate of phase 4a runs on machines; and 1.7.0 goes from the branch to `main`, to a tag, to the PPA by a list of steps that says, at each point, how to go back.

**Architecture:** `tools/release/` holds four stdlib programs: `ppa.py` reads what Launchpad really offers, `upload.py` checks, builds, signs and sends one source, `rollout_row.py` creates the 5% row of a handover release, `release.py` tags and runs the whole chain, waiting between packages; a fifth, `r2_keep.py`, says which old ISOs may leave R2. Every package's `make upload` calls `upload.py`; there is no other way to a PPA. What a person used to compare by eye becomes a check of these programs or a test that turns red once the branch carries the number 1.7.0. States between two uploads are tested with the real apt on a local repository, with the harness of engine Task 15.

**"Engine Task N"** is Task N of `plan-phase-4a-engine.md`; "2e Task N" that of `plan-phase-2e.md`; a bare "Task N" is one of this plan. Task 15 stands after Task 4, whose second half it is.

**Tech Stack:** Python 3.12 stdlib (`unittest`, `urllib`), GNU make, git, dpkg-dev, devscripts (`debsign`), `dput`, GitHub Actions.

**Spec:** `docs/caramos-1.7-packages/design.md` 4.1.3 (the list), 4.8, 4.9, 4.10, 6 "Phase 4a" items 3, 4 and 5 (item 2, the landing's side, as a request: Task 14); `docs/caramos-1.7-packages/qa.md` 2.7, TC-PKG-05, 08, 13, 14, TC-ROL-08, 18, TC-REP-07, TC-REL-01, 02, 04, the GĐ4a row of 6 and every case it names; `docs/release-process.md`; `plan-phase-4a-engine.md` ("HTTP contract with the landing", "How the engine behaves when things go wrong", "Later plans, not here"); items R2 and R3 of the independent review of 22/12/2026, taken in as requirements (written out in Tasks 1 and 2).

## Global Constraints

Copied from the spec and the rules of the parallel wave (22/12/2026); binding.

- **Nothing reaches a user's computer before the owner says so.** No release, tag, merge into `main` or upload to the main PPA without a step "Owner's OK". Tasks 1 to 9 and 13 to 15 upload nothing: signing, `dput`, Launchpad, GitHub and the landing are replaced in every test, and no test reaches a real server.
- **Before Task 12 every command with `--ppa main` runs with `--check-only`,** also when it is expected to refuse.
- **Test uploads only to `ppa:vietnamlinuxfamily/caram-os-test`** (2e Task 5 moves `caramos-desktop`'s there). The PPA is written out in the code, never taken from a variable, and `dput` runs with `-c /etc/dput.cf`: a person's own `~/.dput.cf` could send "ppa:" elsewhere.
- **A version with a `~` never goes to the main PPA** (design 4.10, TC-PKG-13). `~test` numbers are never committed.
- **"A release without a row is at 100%"; "Hotfixes and other releases get no row"; "The upload command creates the 5% row of a handover release before it uploads anything, and stops if it cannot"** (4.10). 1.7.0 is not a handover release and gets no row.
- **No VM re-check after the main PPA** (owner, 21/12). The same source was checked from the test PPA.
- **caramos-ota's `Depends` stay as they are from 1.7.0** (engine Task 15), and no `Pre-Depends`, `Breaks` or `Conflicts` is added.
- **A package is never deleted from the PPA while machines have it,** because apt needs the file there to repair a machine that was cut while it unpacked that package. **One exception, the emergency stop:** caramos-ota of a release with an S1 fault, and after it a package of that release that has the fault itself, or a single package of that release that has the fault while caramos-ota was never up; on the owner's word (Task 8, part 3). There the few machines that were cut in those minutes wait for the fixed release, and all others are spared the fault.
- **The PPA's display name on Launchpad is never changed:** apt on every machine asks before it accepts a new one.
- **Keys and tokens** are never printed, logged, committed or put on a command line.
- **Python:** stdlib only, run with `python3 -I`; network answers are untrusted (timeouts, no redirects to another host, size limits, types checked).
- **The repository is public.** An open security fault is not described in a file, a commit or a pull request before its fix is released.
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
5. **A fault shows in the first hours of 1.7.0.** Machines below 1.7.0 have no gate, so only taking caramos-ota off the PPA stops them, and it must not harm those that have it already (Task 7 `test_a_withdrawn_engine`; timed in Task 10).
6. **The 5% row was created, then the upload failed, and somebody set the row to 0% or 100% meanwhile.** The second run must not send a stopped release, nor one that is already open to everybody (Task 5 `test_existing_row`).

## Facts checked on 23/12/2026

| Fact | Used by |
|---|---|
| Launchpad answers without a login: `getPublishedSources` on the archive; `getBuilds` and `changesFileUrl` on one of its entries. The `.changes` file holds the whole text of the newest changelog entry, so a line of the stamped entry can be read back | 3, 4 |
| `dpkg --compare-versions`: `1.7.0-0caramos99` < `1.7.0+` < `1.7.0.1~test1-0caramos1`; `1.7.0~test3-0caramos9` < `1.7.0~test3+` < `1.7.0~test4-0caramos1` and < `1.7.0~test30-0caramos1` | 2 |
| Real `apt-get -s`, a machine with the set at 1.7.0: (a) the PPA has the set at 1.7.0.1 and the old caramos-ota: the whole set moves together; (b) the new set needs a caramos-ota or caramos-artwork that is not there: `upgrade` and `dist-upgrade` both keep the set back, nothing is removed; (c) the PPA has part of the set: the daily check and `upgrade` keep it back. `dist-upgrade` removes what cannot follow when the new `caramos-settings-common` is there without the rest (23/12, Task 7); one build gives all six, so Task 10 looks at whether Launchpad publishes them together | 7, 8 |
| Real `apt-get -s`, a PPA from which caramos-ota 1.7.0 was deleted. At 1.6.0, also with the `.deb` of 1.7.0 already downloaded: "already the newest version", exit 0, and `dist-upgrade` changes nothing; the self-update of 1.6.0 reads that as "already up to date". At 1.7.0, with or without the `caramos-desktop` set: the same, `apt-get check` is content. Unpacked but not configured: apt finishes it. **Cut while 1.7.0 was being unpacked: every `apt-get` call fails ("needs to be reinstalled, but I can't find an archive for it") until 1.7.0.1 is there, which repairs it.** With 1.7.0.1 on the PPA it goes in everywhere | 7, 8, 10, 12 |
| `caramos-ota-check.timer`: 10 to 20 minutes after each start, and at midnight. Of the last 25 uploads of caramos-ota 9 waited 3 hours or more for their build, one 12.9 hours | 6, 8, 12 |
| GitHub's `check-runs`, the workflow runs and the issues of this public repository can be read without a login, 60 requests an hour, 30 entries a page (100 at most) | 4 |
| The adoption tables (`packages/caramos-desktop/data`, shipped) record every released caramos-ota. Tried in a scratch clone with the number 1.7.0: without a tag `adoption_tables.py --check-inputs` exits 0; with `v1.7.0`, and on every commit after it, exit 1 "new release: 1.7.0" until `--write` has run. `qa-tools` asks this on every pull request. With a second tag `ota-1.7.0-2` on a commit whose caramos-ota is still `1.7.0-0caramos1`: exit 2, "tagged twice", and `--write` cannot repair it | 2, 6, 8, 11, 12 |
| `main` runs `PR checks` and `Build CaramOS ISO` on each push that changes more than `.md` files; both report on the pushed commit | 4, 6 |
| `main`'s protection asks for a pull request, with no approval and **no required status check**; merge commits, squash and rebase are all allowed | 11 |
| `main` with 1.6.0 (`aa7465f0`, tag `v1.6.0`) is merged in #366. It gives `xfce4-caramos-plugin` the entry 2.21.0 `UNRELEASED`, whose change (`caramos-launcher` reads `/usr/share/caramos/xfce`) 1.7 needs | 1, 10, 11 |
| Eight folders of single packages are equal to `v1.6.0` there (fastfetch, fcitx5, opensc, printer-driver-captdriver, veyon, xfce4-docklike-plugin, xfdesktop4, caramos-ky-so). Tasks 1 and 15 change their Makefiles, not their sources | 4, 6 |
| `packages/veyon` holds the second source `packages/veyon/4.11` as a subfolder | 4 |
| `main`'s `cinnamon-patches.yml` and `rebuild-alerts.yml` check out `caramos-1.7-packages` by name; the branch's copies do not. `original-copies.yml` exists on the branch only. `desktop-piuparts.yml` and `adoption-tables.yml` run for `caramos-1.7-packages` only, and of the path-filtered workflows only `diversion-sweeps.yml` can be started by hand | 4, 9, 11 |
| The tag's build and `r2-upload.yml` delete every other ISO of the edition from R2. The build's artifacts are kept 7 days; from SourceForge GitHub reads at about 45 KB/s, 18 hours for a 3 GB ISO, and the job stops after 150 minutes. The site's download button (`/tai/<edition>`) is a redirect (302) to the ISO of `VERSION` in the landing's `server/release.js`; it answers a HEAD request the same way and does not count it. The checksum files it links are GitHub's | 12, 13 |
| caramos-ota up to 1.6.0 has no rollout gate and no list: it takes the newest caramos-ota, and the newest version of every installed CaramOS package, at the next daily check | 7, 12 |
| `caramos-branding` needs `caramos-artwork (>= 0.1)` (`debian/caramos-branding.d/50-artwork.depends`) | 7 |

## What this plan fixes in the design

Changed in `design.md`, `design.vi.md` and `qa.md` together with this plan.

- **"Published" means: a machine can install it** (4.9, TC-REL-02): the source is Published, every build succeeded, and `Packages` offers every binary at that version.
- **The CaramOS packages follow the release number, not the whole version** (4.1.3, 4.8; review R3). caramos-ota `1.7.0-0caramos1` takes `caramos-desktop` `1.7.0-0caramos2`.
- **The list names the release it was written for** (4.1.3; review R2), so an old list cannot be built into a new release.
- **Every package goes through the test PPA** (4.9 step 5 named two), and the main upload compares the source with the one tested.
- **How the upload signs in** (4.10, open since phase-2-notes 12): a token that can only create a 5% row.
- **How 1.7.0 is stopped** (4.9, 4.10): the 0% does not reach machines below 1.7.0; taking caramos-ota 1.7.0 off the PPA stops those that have not updated yet, and those that have it need 1.7.0.1. A 1.6.x hotfix reaches nobody while 1.7.0 is on the PPA.
- **TC-REL-04 in two parts** (qa.md 5.18 and 6): the gate asks for the trial on the test PPA; the real release is recorded after it.

## Names, numbers, order

| Order | Source | Number in 1.7.0 | Changes for a machine below 1.7.0 |
|---|---|---|---|
| 0 | App Center | its own; released from its repository first, when the submodule moved | as every App Center release |
| 1 | single packages whose number in the list is not on the main PPA yet: `caramos-business` 0.4.3 (#358), `xfce4-caramos-plugin` (the number at the top of its changelog, 2.21.0 since #366), others that `main` adds | their own | reach machines that have them within a day, before the rest. So each is installed on a released 1.6.x by itself first (Task 10b) |
| 2 | `caramos-artwork` | the number of its content, 0.1 today; only when it is not there yet | none, on no machine |
| 3 | `caramos-desktop` (six binaries) | `1.7.0-0caramos1` | none, on no machine |
| 4 | `caramos-ota` | `1.7.0-0caramos1` | the release itself |

`caramos-business` 0.4.3 goes first because CaramOS's three entries in Firefox wait for it on a company's machine: `caramos-settings-common` adds them by itself when 0.4.3 arrives (#365). Nothing breaks without it, and there is no `Breaks` on older ones. `caramos-gtk-trim` is `UNRELEASED` and has never been on the main PPA: it is in no list and is not uploaded until somebody gives it a number.

## File map

- **New:** `tools/release/{ppa,upload,rollout_row,release,r2_keep}.py`, `tools/release/README.md`, `tools/release/tests/{__init__,test_ppa,test_upload,test_upload_recipes,test_rollout_row,test_release,test_r2_keep}.py`; `tools/qa/tests/test_ready_for_main.py`; `packages/caramos-desktop/tests/test_half_release.py`; `docs/caramos-1.7-packages/{landing-request.md,qa-runs/phase-4a-release.md}`.
- **Changed:** `packages/caramos-ota/{Makefile,tools/ppa-packages.py,tools/prepare-release.py}`, `caramos_ota/{release_packages.py,ppa_packages.json}`, `tools/build/stamp_test_build.py` (Tasks 1, 2), `tools/build/adoption/releases.py` (Task 2), the `upload` targets of all package Makefiles, root `Makefile`, `.github/workflows/{pr-checks,desktop-piuparts,adoption-tables,artwork,build,r2-upload}.yml`, `apt-repair.yml` (from engine Task 15), `docs/caramos-1.7-packages/qa-runs/phase-4a.md` (from engine Task 13), `packages/caramos-ota/tests/fake_landing.py`, `docs/release-process.md`, `docs/release-version-tracking.md`, `AGENTS.md`.
- **Deleted** (Task 15; their cases move to `tools/release/tests/`): `packages/caramos-ota/tools/test-ppa-exists.py`, both `tests/test_upload_test.py`, `packages/caramos-ota/tests/test_upload_refuses_test_versions.py`, and `packages/caramos-desktop/tools/released-on-ppa.py` if 2e Task 5 has not deleted it before; the target `release` of `packages/caramos-ota/Makefile`.

## Parallel streams

| Stream | Tasks, in order | Files only it writes | Waits for |
|---|---|---|---|
| **A, numbers and list** | 1 (M) → 2 (S) | caramos-ota's `tools/`, `release_packages.py`, `ppa_packages.json`, `stamp_test_build.py`, `releases.py`, target `check-release` | 1: nothing. 2: PR #354 merged |
| **B, uploads** | 3 (M) → 4 (M) → 15 (M), 6 (M) → 5 (M) | `tools/release/{ppa,upload,rollout_row,release}.py` and their tests, `upload*` targets, `fake_landing.py` | 3: nothing. 4: Task 1. 15: Task 4 and 2e Task 5 |
| **C, half releases** | 7 (M) | `test_half_release.py`, `apt-repair.yml` | engine Task 15 (#354 with its fix round), Task 2 |
| **D, documents and branch** | 9 (S), 13 (S), 14 (S), then 8 (M) | `docs/`, `AGENTS.md`, workflows, `r2_keep.py`, `test_ready_for_main.py` | 9, 13, 14: nothing. 8: Tasks 4, 6, 15 |
| **E, the release** | 10 → 10b → 11 → 12 | records | the list in each task |

**Can start at once: 1, 3, 9, 13, 14.** 15 and 6 may run at the same time: 15 writes the Makefiles and `build`/`send` in `upload.py`, 6 writes `release.py`. **5 comes last in its stream:** 1.7.0 has no handover, so nothing waits for it but the signature of the gate (TC-ROL-18 is one of its P0) and phase 4b. Who merges second updates the branch.

| Needs | Tasks |
|---|---|
| Nothing but the repository | 1 to 9, 13 to 15 |
| Uploads to the test PPA, by the controller, with the owner's OK; VMs | 10, 10b |
| The owner for each install on `caramos-real` | 10b |
| The landing live (Task 14's request), then engine Task 14 | 10b, 11, 12 |
| Phases 2 and 3 signed, for the row of the conversion | 10b |
| The owner | 11 (merge), 12 (tag, main PPA, landing; the emergency stop) |

---

### Task 1: The list of a release cannot be old (stream A, M; review R2)

**The fault.** A machine upgrades a CaramOS package only up to the version in `ppa_packages.json`. Nothing refreshes the file at a release. Forgotten once, every single package stays where it is on every machine, without an error anywhere.

**Files:**
- Modify: `packages/caramos-ota/tools/{ppa-packages.py,prepare-release.py}`, `caramos_ota/{release_packages.py,ppa_packages.json}`, `packages/caramos-ota/Makefile` (`check-release`), `packages/{fcitx5,opensc,veyon}/Makefile` (`print-version`), `tools/build/stamp_test_build.py`
- Test: `packages/caramos-ota/tests/{test_release_packages,test_prepare_release,test_rollout}.py`, `tools/qa/tests/test_ppa_package_list.py`, `tools/build/tests/`, `packages/caramos-desktop/tests/test_release_pictures.py` (its `check-release` runs get a `Packages` file)
- Modify (they say that every newer PPA package goes in): `packages/README.md` ("`xfdesktop4/`"), `packages/xfdesktop4/README.md`, the Xfce Control Center spec in `docs/superpowers/specs/` (search `own_apps`)

**Interfaces, produces:**
- `ppa_packages.json` gets the key `"release"`: the CaramOS number it was written for (what `prepare-release.py`'s `VERSION_RE` accepts; until the first stamp `"1.6.0"`). `release_packages.KEYS` and `ReleasePackages.release: str` have it; a list without it is refused, like any other wrong key. No machine has a 1.7 engine, so no reader of the old form exists.
- `ppa-packages.py`: `repository_versions(top: Path, sources: Mapping[str, str]) -> dict[str, str]` (`sources`: binary → source, from the index), binary name → newest version of its source, for every `packages/*/debian/changelog` and `packages/*/*/debian/changelog` whose first entry is not `UNRELEASED`; binaries are the `Package:` names of that folder's `control`. Three folders have no `debian/` (`fcitx5`, `opensc`, `veyon`: Ubuntu's source plus patches): this task adds a target `print-version` to them, one line `<source> <version>` from the Makefile's own `PACKAGE` and `VERSION`, and `repository_versions` gives that version to every binary the index has from that source. Two folders with one source (`veyon`, `veyon/4.11`): the higher version. Left out by name, `NOT_ON_THE_PPA = {"caramos-convert"}`: phase 3 gives that package to people as a file, never on the PPA; no list, no chain and no `make upload` for it. Without caramos-ota, `caramos-desktop` and submodules. `--write` and `--check` take `--release X`, required.
- **An `UNRELEASED` entry of a package that machines have stops the release.** `unreleased(top: Path, sources: Mapping[str, str]) -> list[str]`: the folders whose first entry is `UNRELEASED` although the index has their source, that is, a change that was made and would silently stay behind. `--write` and `--check` with `--release`, and so `prepare-release` and `check-release`, end with exit 1 and name them; Task 6's `tag` asks the same function. A source that the main PPA has never had (`caramos-gtk-trim`) is only printed and left out.
  **For everybody who works on such a package between two releases** (in `packages/README.md`): the changelog entry stays `UNRELEASED`; the one who prepares the release gives it its number. A number of its own in a pull request would turn `test_the_list_matches_the_changelogs` red. `fcitx5`, `opensc` and `veyon` have no such mark: there the change goes in with the old `VERSION`, and `tag` stops until the one who prepares the release has raised it (Task 6).
- **A test build carries the list of its own tree:** `raised(packages: dict, versions: Mapping[str, str]) -> dict`, offline: every entry of `repository_versions(top, {})` that is above the listed version, or not listed yet, goes in; nothing goes down; `UNRELEASED` ones stay as they are. `stamp_test_build.py` writes it into the copy together with the number, from the repository it copies (`--repo`) or from the tree itself; a package whose changelog is not there keeps its listed version. So do fcitx5, opensc and veyon, whose binaries only the index names: a new number of theirs reaches a test machine only after `prepare-release` has written the list. In 1.7.0 they do not change. Without this no test machine would take the new single packages, and the gate would test another list than the release's. `release` keeps what git has.
- **Which version is listed:** the repository's when `repository_versions` has the package, else the index's. A repository version **below** the index's ends with exit 1 and both numbers: somebody uploaded something that is not in git.
- `prepare-release.py VERSION` writes the list with the other files, all or nothing; `--packages-file FILE` is passed on for tests. `check-release` runs `ppa-packages.py --check --release VERSION` after the existing checks.

- [ ] **Step 1: Write the failing tests.**
  - `test_release_packages.py`: `test_release_is_required` (refused: no key, `""`, `"1.7.0~test1"`, `"1.7.0-0caramos1"`, a JSON number; accepted: `"1.7.0"`, `"1.7.0.12"`); `test_repository_versions` (a made-up tree: a normal package, one `UNRELEASED`, one two folders deep, one with only a Makefile, two folders with one source, a source with two binaries, caramos-ota, `caramos-convert` and a submodule left out); `test_repository_wins_over_the_index` (repository 0.4.3, index 0.4.2 → 0.4.3; a package that is not on the PPA yet, `caramos-artwork`, is listed); `test_index_ahead_of_the_repository_stops` (exit 1, both numbers in the message, file unchanged); `test_an_unreleased_change_of_a_known_package_stops` (index has the source → exit 1 with the folder's name, file unchanged; index has not → written without it); `test_raised_never_goes_down`.
  - `tools/build/tests/`: `test_a_test_build_has_the_list_of_its_tree` (a stamped copy with a single package one number higher; a tree of caramos-ota alone keeps the list).
  - `test_prepare_release.py`: `test_the_list_is_written_with_the_release` (`release` and a changed version; the other packages' own changelogs untouched, TC-PKG-05); `test_no_index_writes_nothing` (unreadable `--packages-file` → exit 2, all six other files as before); `test_check_refuses_an_old_list` (one version behind; and only `release` behind).
  - `test_rollout.py`, in `test_a_release_is_connected`: when the version needs an address, `release_packages.load().release == rollout.release_of(version)`. This runs in Launchpad's build too, so a caramos-ota with an old list cannot be built.
  - `test_ppa_package_list.py`: `test_the_list_matches_the_changelogs`, offline: when caramos-ota's newest real version is `1.7.0-0caramos1` or later, every entry of `repository_versions(top, {})` is in `packages` at that version, and the version of each folder without `debian/` is that of at least one listed package or below it; before that the test checks only that no listed version is above the repository's.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** In the shipped JSON only `"release": "1.6.0"` is added now. In the three documents: a CaramOS package goes up to the version of the installed release's list, so a new version reaches machines with the next CaramOS release.
- [ ] **Step 4: Run** the two suites' files named above, `make -C packages/caramos-ota validate`. **Step 5: Commit.** `[build] caramos-ota: the package list is written, named and checked with each release`.

### Task 2: A rebuilt CaramOS package reaches machines (stream A, S; after PR #354; review R3)

**The fault.** When Launchpad fails to build `caramos-desktop`, it is rebuilt as `1.7.0-0caramos2` (`docs/release-version-tracking.md`). `listed()` answers with caramos-ota's whole version, `1.7.0-0caramos1`, so no machine ever takes the rebuild. `stamp_test_build.py --auto` stops with exit 2 on such a changelog, which turns the ISO build and CI red.

**Files:** Modify: `caramos_ota/release_packages.py` (`listed`), `tools/build/{stamp_test_build.py,README.md}`, `tools/build/adoption/releases.py`, `packages/caramos-ota/tools/prepare-release.py`, `packages/caramos-ota/Makefile` (`check-release`, new target `prepare-rebuild`); Test: `tests/test_release_packages.py`, `tests/test_ppa_packages.py`, `tests/test_prepare_release.py`, `tools/build/tests/`, `tools/qa/tests/test_ppa_package_list.py`

**Interfaces, produces:**
- `listed(packages, name, engine)` for a package of `with_this_release`: `engine` without its Debian revision, plus `+` (`1.7.0-0caramos1` → `1.7.0+`, `1.7.0~test5-0caramos1` → `1.7.0~test5+`); `None` for an empty engine. It is a limit to compare with, never a version to install. All its callers compare (`own_apps.refusal`, `upgradable_own_apps`; `unfinished.py` of #354 goes through `refusal`): check that this still holds.
- `BASE_RE` accepts `-0caramos[1-9][0-9]*`; a stamped build stays `<base>~test<N>-0caramos1`.
- `prepare-release.py --rebuild PACKAGE --reason TEXT` (`make -C packages/caramos-ota prepare-rebuild PACKAGE=… REASON=…`), PACKAGE `caramos-ota` or `caramos-desktop`: one new entry with the revision one higher and TEXT as its line; for caramos-ota also `TOOL_VERSION`. No other file. `--check` and `check-release` accept any revision, and require **the same release number** in both changelogs, `config.sh`, `release_metadata.py` and the list.
- `releases.py`: of two tags on one version of caramos-ota, the later one an `ota-<x>-<k>`, the earlier one counts: the later one is the rebuild of `caramos-desktop` alone, and no release of caramos-ota. Without this rule the number is "tagged twice", and `qa-tools` stays red on `main` for good.

- [ ] **Step 1: Write the failing tests:** `test_desktop_packages_follow_the_release_number` (replaces `test_desktop_packages_follow_the_engine`; the two examples above; `dpkg` says `1.7.0-0caramos2` ≤ limit, `1.7.0.1-0caramos1` and `1.7.0.1~test1-0caramos1` > limit, `1.7.0~test6-0caramos1` > the limit of `~test5`); in `test_ppa_packages.py` `test_a_rebuild_of_the_set_goes_in` (engine `-0caramos1`, PPA `-0caramos2` → in the same check) and `test_the_next_release_of_the_set_waits`; `test_rebuild_changes_one_changelog`, `test_check_accepts_a_rebuild`, `test_check_refuses_two_release_numbers`; stamping a tree whose desktop changelog says `1.7.0-0caramos2`, with caramos-ota at 1.5.4.12 (stamped `1.7.0~test0-0caramos1`) and at `1.7.0-0caramos1` (nothing stamped, exit 0); in `test_ppa_package_list.py` `test_one_release_number` (from caramos-ota 1.7.0 on, both changelogs have one release number: this runs on every PR); in `tools/build/tests/test_adoption_replay.py` `test_a_rebuild_of_the_set_is_no_release` (`v1.7.0`, then `ota-1.7.0-2` with caramos-ota at `-0caramos1` → one entry, the first commit; with caramos-ota at `-0caramos2` → two).
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** **Step 4: Run** the named files and `tools/build/tests`. **Step 5: Commit.** `[build] caramos-ota: a rebuilt CaramOS package reaches machines of its release`.

### Task 3: What a PPA really offers (stream B, M; can start now)

**Files:** Create: `tools/release/ppa.py`, `tools/release/tests/{__init__,test_ppa}.py`, `tools/release/README.md`; Modify: `.github/workflows/pr-checks.yml` (job `qa-tools`: a step "tools/release tests" with the command of Global Constraints)

**Interfaces, produces** (module `ppa`; siblings import it after putting their own folder first in `sys.path`, because `-I` leaves it out):
- `MAIN = "caram-os"`, `TEST = "caram-os-test"`; `TARGET = {MAIN: "ppa:vietnamlinuxfamily/caram-os", TEST: "ppa:vietnamlinuxfamily/caram-os-test"}`
- `class PpaError(Exception)`: no usable answer. Callers print it and exit 2: no answer never means "not there".
- `Fetch = Callable[[str], bytes]`; `fetch(url) -> bytes`: https, `api.launchpad.net`, `launchpad.net`, `launchpadlibrarian.net` and `ppa.launchpadcontent.net` only, also after a redirect; 30 s, 20 MB, two tries.
- `sources(ppa: str, source: str, get: Fetch = fetch) -> list[Entry]`; `Entry(version, status, link)`, every status, every page.
- `index(ppa: str, get: Fetch = fetch) -> dict[str, tuple[str, str]]`: binary → (version, source), from `dists/noble/main/binary-amd64/Packages.gz`. Reuse `unpack` and `compare_versions` of `ppa-packages.py`, loaded by path; do not write them again.
- `State = Enum("State", "ABSENT WAITING FAILED PUBLISHED")`; `look(ppa, source, version, binaries: frozenset[str], get=fetch) -> tuple[State, str]`, the text says what it waits for. The first rule that fits: no entry of that version → `ABSENT`; the entry is `Superseded`, `Deleted` or `Obsolete` → `FAILED`, "taken off this PPA: this number is used up"; a build "Failed to build", "Failed to upload", "Chroot problem" or "Cancelled build" → `FAILED` with its page; source not `Published`, no build yet, a build in another state than "Successfully built", or `index` lacks one of `binaries`, or has it, or any binary of this source, at another version → `WAITING`; else `PUBLISHED`.
- `tested_commit(ppa, source, version, get=fetch) -> str | None`: the 40 hex digits of the line `* Commit: <sha>` (Launchpad's file indents it) in the `.changes` file of that entry; `None` when there is no such line. Task 4 writes it.

- [ ] **Step 1: Write the failing tests** with recorded answers as dicts: `test_published_source_without_a_binary_waits` (the plugin case of 22/12: source `Published`, build "Needs building", index at 2.0.0); `test_built_but_not_in_the_index_waits`; `test_part_of_the_binaries_waits`; `test_failed_build`; `test_superseded_and_deleted_fail`; `test_absent`; `test_published`; `test_every_page_is_read` and `test_endless_pages` (`PpaError`); `test_no_answer_is_no_state` (500, HTML, cut body, wrong JSON types, another host in a page link or a redirect: each `PpaError`); `test_tested_commit` (there, missing, two of them → `PpaError`).
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement;** `python3 -I tools/release/ppa.py main|test SOURCE VERSION` prints the state (exit 0 `PUBLISHED`, 1 any other state, 2 no answer); `ppa.py offers main|test PACKAGE` prints the version that machines are offered now, from `index`, or "nothing" (exit 0 both; Task 8 watches a deletion with it). **Step 4: Run** the tests, and the program once for `xfce4-caramos-plugin` on `main` (reading only). **Step 5: Commit.** `[build] tools/release: what a PPA really offers, builds and index included`.

### Task 4: Every check before an upload (stream B, M; after Tasks 1, 3)

**Files:** Create: `tools/release/upload.py` (this task: the checks and `--check-only`; Task 15 adds building and sending), `tests/test_upload.py`

**Interfaces, produces:**
```
upload.py FOLDER --ppa main|test [--n N] [--key KEY] [--check-only] [--known-patch-issue NUMBER]
exit 0 sent (or check passed), 1 refused, 2 no answer.  Until Task 15 a call without --check-only ends with exit 1: "not built yet"
```
- `N` is needed for the two stamped packages, `caramos-ota` and `caramos-desktop`, and refused for all others: they go to the test PPA with their own number.
- `Job(folder, source, version, binaries, ppa, n, commit)`; `read_job(top, folder, ppa, n) -> Job`: from `HEAD`, never the working tree; for a stamped test build `version` is `<base>~test<N>-0caramos1`. For a folder without `debian/changelog` (fcitx5, opensc, veyon) source and version come from `make -s -C <folder> print-version` (Task 1), and `binaries` from the index.
- `World`: a dataclass of functions, all replaced in tests: `launchpad: Fetch`, `github(path) -> object` (GET on `https://api.github.com/repos/VN-Linux-Family/CaramOS/…`, no login), `git(*args) -> str`, `run(command, cwd)`, `now()`, `ask(question) -> str | None` (`None` without a terminal). **GitHub's lists:** `per_page=100` and every page. Without a login GitHub allows 60 requests an hour, so each address is asked once per run and the answer kept; only a `send` asks again.
- `confirm(world, facts: str, number: str) -> None`: prints `facts`, asks to type `number` with `world.ask`; anything else, or no terminal, is exit 1. Used by check 11 here, and by Tasks 6 and 15 before anything goes to the main PPA.
- `refusals(job, world) -> list[Refusal]`, `Refusal(check: int, text: str)`: every check of the table; **all** reasons, not only the first. Warnings are printed and refuse nothing.
- `source_changed(world, folder, a, b) -> list[str]`: the files of `packages/<folder>` that differ between two commits and can change what machines get. Left out: `README*.md`, `tests/`, a second package in a subfolder (`packages/veyon` does not count `packages/veyon/4.11`), and a `Makefile` whose `source_lines` are equal. `source_lines(text) -> list[str]`: the assignments, with their continuation lines, of `VERSION`, `PATCHES`, names that begin with `UBUNTU_`, `UPSTREAM_` or `ORIG`, and names that contain `SHA256`; and the rule `source` with the rules it needs in that file (`fetch`, `orig`, `$(ORIG)`…). So a changed upload line needs no new number for fcitx5, and a changed patch list does.

**The checks.** T: test PPA, M: main PPA.

| | Check | T | M |
|---|---|---|---|
| 1 | Version: no `~` for M; for T of a stamped package exactly `~test<N>` of this run, N from 1, no leading zero; the changelog's first entry is not `UNRELEASED` | ✓ | ✓ |
| 2 | The version is higher than every version of this source on that PPA, whatever its status | ✓ | ✓ |
| 3 | `HEAD` is on GitHub: T: on `caramos-1.7-packages` or `main`; M: it is what the release's tag on GitHub points to: `v<release>` or `ota-<release>`, `<release>` from caramos-ota's changelog; for a rebuild `ota-<release>-<k>`, `<k>` the higher Debian revision of the two changelogs when it is 2 or more | ✓ | ✓ |
| 4 | Every name of `REQUIRED` has a check run on `HEAD` that ended with `success`: a run repeated counts once, the last; `cancelled` and `skipped` count as missing. `REQUIRED` for T: the jobs of `pr-checks.yml`. For M also `Build ISO cinnamon (dev)`, `Build ISO xfce (dev)` and the jobs of `PATH_FILTERED` = `desktop-piuparts`, `apt-repair`, `artwork`, `adoption-tables`, `diversion-sweeps`, **on this very commit**, whether or not it touches their paths: red on an earlier commit and not run since is then seen. For T a failed `PATH_FILTERED` job on `HEAD` refuses too. Every other failed check run (a daily alert, the tag's own build with SourceForge in it) is a warning | ✓ | ✓ |
| 5 | `tools/unconfirmed_copyright.py` exits 0 (since 23/12/2026 also with the 33 pictures that the owner accepted until they are replaced, `tools/unconfirmed_accepted.tsv`); run in the exported tree | – | ✓ |
| 6 | `caramos-artwork`: `tools/vendor.py check vendor` exits 0 in the exported tree | ✓ | ✓ |
| 7 | Order, same PPA: `caramos-desktop` needs `caramos-artwork` at the number of this tree `PUBLISHED`; `caramos-ota` needs `caramos-desktop` of the same release number (T: the same `~test<N>`) `PUBLISHED` (TC-REL-02) | ✓ | ✓ |
| 8 | `caramos-desktop` and `caramos-ota`: every package of `ppa_packages.json` (for T: of the list as the stamp writes it, Task 1) is `PUBLISHED` on the main PPA at the listed version; for T, there or on the test PPA, at the listed version or a higher one | ✓ | ✓ |
| 9 | Tested (TC-REL-02): the test PPA has this source `PUBLISHED`: stamped packages as `<release>~test<N>`, the highest N; others at this very version. T is its `tested_commit`. **Stamped packages: the folder is the same at `T` and at `HEAD`, without exception;** the number and the list are committed before the test upload (Task 11 Steps 4, 5), and the stamp of the test build itself is in no commit. Others: `source_changed(T, HEAD)` is empty, because the same number cannot be tested twice | – | ✓ |
| 10 | An unstamped package that is already on the test PPA at this version is not sent again: exit 0 "already there" when `source_changed(tested_commit, HEAD)` is empty, else refused: it needs a new number | ✓ | – |
| 11 | `caramos-desktop`: the newest finished run of `cinnamon-patches.yml` succeeded, is younger than 24 hours and began after `HEAD` was committed; no open issue has the title that workflow writes. The message names the command that starts a run. **The only way round a check:** `--known-patch-issue <number>` prints that issue and asks to type its number, for the day on which a fix has to go out and Mint has just changed a file; the run must still have been made in the last 24 hours, but may be red | ✓ | ✓ |

- Check 9 fails closed: no `Commit:` line (test builds 1 to 3 have none) means "not tested". It compares contents, so another commit id after the merge into `main` is fine; but `T` has to be in this clone, else it refuses and prints `git fetch origin <T>`.
- Check 10 comes before check 2, which would refuse the same number.
- A commit that changes only `.md` files has no check runs, because the workflows skip it, and most commits have none of some path-filtered ones. Check 4's message then has the commands, ready to copy (`gh workflow run <file> --ref <branch>`); the program starts nothing itself.
- **The checks of a tagged commit are not run again.** Its runs were made before the tag and stay green; a new run of `tools/qa tests` or `tables` after the tag is red, because the adoption tables do not have this release yet (facts), and the last run counts. The next release's commit has the tables (Task 12 Step 4).
- **The ISO of the release** is checked elsewhere: the two ISO builds of check 4 are dev builds, and the first step of the tag's build is `unconfirmed_copyright.py` (TC-PKG-14).

- [ ] **Step 1: Write the failing tests.** A `World` where everything is right and, per check, one change that must produce exactly one refusal: `test_all_good` (T and M); `test_a_tilde_never_goes_to_main`; `test_unreleased`; `test_version_not_higher` (equal; lower; higher than the published one but equal to a `Deleted` one); `test_not_the_tag` (no tag; another commit; a rebuild on the old release's tag); `test_red_missing_or_running_check` (a required name missing, with the command in the message; `cancelled`; failed then repeated with success → good); `test_a_red_run_two_commits_ago` (`apt-repair` red on the commit before, no run on `HEAD` → refused for M); `test_an_alert_is_a_warning` (a daily workflow and `Build ISO xfce (release)` red → good, printed); `test_every_page_of_checks`; `test_github_is_asked_once`; `test_unconfirmed_picture`; `test_artwork_changed_without_a_number`; `test_ota_before_desktop` (`ABSENT`, `WAITING`, another N); `test_desktop_before_artwork`; `test_a_listed_package_is_not_there`; `test_not_through_the_test_ppa`; `test_source_differs_from_the_tested_one` (one file of `payload/`; one case each for `constants.py`, `release_metadata.py`, `release_history.py`, `ppa_packages.json` and both changelogs; no `Commit:` line; a single package whose README changed → good); `test_same_number_other_content` (and: unchanged → "already there"); `test_a_changed_recipe_needs_no_number` and `test_a_changed_patch_list_does` (fcitx5's Makefile: the upload line; `PATCHES`' second line; a line inside `source`); `test_veyon_does_not_count_4_11`; `test_patch_check` (red; 25 hours old; older than the commit; issue open; the same with the issue's number typed, with another number, without a terminal); `test_no_answer_is_exit_2` for Launchpad and GitHub; `test_all_reasons_at_once`; `test_required_names_are_in_the_workflows` (reads the job names of `pr-checks.yml`, `build.yml` and the `PATH_FILTERED` files that exist, matrix included; a job without `name:` is called by its key, as `tables`).
  **On this repository:** `test_recipes_of_this_repository`: `source_lines` finds the `source` rule in the Makefile of each package that has one; for each of them, another recipe under `upload` and a new rule `print-version` change nothing in its answer.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement**, `ppa.py`'s interface as Task 3 gives it.
- [ ] **Step 4: Run** the `tools/release` tests; then `upload.py caramos-ky-so --ppa test --check-only` for real (reads only).
- [ ] **Step 5: Commit.** `[build] tools/release: every check before an upload that a program can make`

### Task 15: One upload command for every package (stream B, M; after Task 4 and 2e Task 5)

2e Task 5 sends `caramos-desktop`'s test builds to the test PPA with the recipe of today, because that can start at once. This task replaces the recipes of all packages.

**Files:**
- Modify: `tools/release/upload.py`, `tests/test_upload.py`; `packages/{caramos-ota,caramos-desktop,caramos-artwork,caramos-business,caramos-gtk-trim,caramos-ky-so,fastfetch,fcitx5,opensc,printer-driver-captdriver,veyon,veyon/4.11,xfce4-caramos-plugin,xfce4-docklike-plugin,xfdesktop4}/Makefile`: `upload` and `upload-test` are one line each (below), `TOP` where it is missing; `PPA ?=` and caramos-ota's `release` go; `caramos-artwork` gets a target `source` (`dpkg-buildpackage -S -us -uc -d`)
- Create: `tools/release/tests/test_upload_recipes.py`
- Delete: what the file map names; job `ota` of `pr-checks.yml` no longer names those files

**Interfaces, produces:**
```
upload:       python3 -I '$(TOP)/tools/release/upload.py' <folder> --ppa main --key '$(GPG_KEY)'
upload-test:  python3 -I '$(TOP)/tools/release/upload.py' <folder> --ppa test --n '$(N)' --key '$(GPG_KEY)'
```
- `<folder>` is written out in each Makefile (`caramos-ota`, `veyon/4.11`), not `$(PACKAGE)`.
- **`--ppa main` without `--check-only` always goes through `confirm`** (Task 4), after the checks and before anything is built.
- `mark(tree, folder, sha)`: in the exported copy, for the test PPA only, one line `  * Commit: <sha>` after the last bullet of the newest entry of `debian/changelog`, or at the end of `changelog-entry.txt` where there is no `debian/`. Every test build so says what it was built from. Never committed, never in an upload to the main PPA.
- `build(job, world, work: Path) -> Path` (the signed `.changes`), `send(job, changes, world)`.
- **Build:** `git archive HEAD` of the whole repository into a new folder below `~/.cache/caramos-release/` (Docker cannot see every `/tmp`), stamped there for T with `--n N` (number and list, Task 1) and marked, then `make -C <folder> source` there, then exactly one `*_source.changes` below `packages/`, whose `Source:` and `Version:` are the job's. `debsign -k<key>`, then `dput -c /etc/dput.cf <TARGET[ppa]> <changes>`. The folder is removed at the end, also after a failure. `GPG_TTY` is set when there is a terminal.
- Checks come before the build, and nothing is signed when one refuses.

- [ ] **Step 1: Write the failing tests.** `test_upload.py`: `test_all_good_is_sent` (T and M); `test_the_mark` (three changelog forms; none for M; the repository's own files untouched); `test_main_needs_the_number_typed` (wrong number, no terminal → nothing built).
  `test_upload_recipes.py`, the real `make upload` and `make upload-test` of a copied tree in a new git repository, with stand-ins for `dput`, `debsign`, `gpg` first in `PATH` as the old tests had them (job `qa-tools` does not install `devscripts`): `test_every_upload_goes_through_the_tool` (every `packages/**/Makefile` with a target `upload`: no `dput`, `debsign` or `ppa:` outside `tools/release/`); and the cases of the deleted files that still mean something: `N` missing, `0`, `01`, `x`; `PPA=` on the command line and in the environment ignored; no answer from Launchpad refuses; the `.changes` with another version or source refused before signing; a `~/.dput.cf` with a `[ppa]` stanza ignored; uncommitted changes left out; a real `dpkg-buildpackage -S` of a minimal package.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.**
- [ ] **Step 4: Run** `tools/release` and `tools/build` tests, `test_release_pictures.py` and `make -C packages/caramos-ota validate`; `make -C packages/caramos-ky-so -n upload` prints the one line. **Nothing is uploaded in this task.**
- [ ] **Step 5: Commit.** `[build] tools/release: one upload command for every package`

### Task 5: The 5% row of a handover release (stream B, M; after Task 15; TC-ROL-18)

Last in its stream: 1.7.0 has no handover. It has to be merged before Task 10b is signed, and before phase 4b's first upload. The contract below is part of Task 14's request now.

**Files:** Create: `tools/release/rollout_row.py`, `tests/test_rollout_row.py`; Modify: `tools/release/upload.py`, `packages/caramos-ota/tests/fake_landing.py` (the new request)

**The contract for the landing's author.** `POST /api/rollout`, `Authorization: Bearer <token>`, body `{"schema": 1, "release": "1.7.0.2", "percent": 5}`.
- 201 with the same three fields: created. 409 with `{"schema": 1, "release": …, "percent": <now>}`: there is one, unchanged. 401: wrong token. 400: anything else, also `percent` other than 5. The row appears on `/quan-tri` as made by "lệnh tải lên".
- **The token can do only this:** create a 5% row for a release that has none. It cannot change, raise, stop or delete a row, so a stolen one opens nothing to anybody. The landing keeps it as a secret of its deployment; the person who uploads keeps it in `~/.config/caramos-release/rollout-token`, mode 600.

**Interfaces, produces:** `handover_release(tree: Path) -> str | None`: the string constant `HANDOVER_RELEASE` at the top level of a `migration.py` under `caramos_ota_update/migrations/*/`, read with `ast`, never imported; none → `None`; two files with it, a value that is no release number, or no `migration.py` there at all → `RowError`. (The constant is phase 4b's, design 4.5; 1.7.0 has none.) `ensure_row(release: str, token_file: Path, landing: str = LANDING, *, released: bool = False) -> None` raises `RowError(text)`.
- `upload.py` for M, any folder, when `handover_release(tree)` equals the release in caramos-ota's changelog: `ensure_row` after signing and **before `dput`**, every time. A constant with a `~` (left from the test PPA) stops the upload.
- `ensure_row`: 201 → ask `GET /api/rollout?release=…` until it says 5, at most one minute. 409 with 5 → go on (a second run). 409 with 0 → stop: this release was stopped. 409 with any other number → stop: the release is already open to more than 5%. **A rebuild, and any other package sent once the release is out,** creates no row, because the release had its row before its first upload, and a new one would narrow a release that is open to all: it only asks `GET`, stops at 0, and goes on at any other number, because it must reach those that already follow the release. **Whether the release is out is asked of Launchpad** (changed 23/12/2026, review of this task): caramos-ota of this release was ever on the main PPA, superseded and deleted ones too. When Launchpad does not answer, nothing is sent. The Debian revision being sent does not say it: after a first run that stopped at the row, `-0caramos2` is the first upload, and `GET` answers 100 for a release without a row. Everything else, and a token file that is missing, empty or readable by others → stop. No redirect is followed. `CARAMOS_RELEASE_LANDING` is accepted only for `http://127.0.0.1:<port>`.

- [ ] **Step 1: Write the failing tests** against `FakeLanding`, extended by `POST` (`landing.token`, `landing.created`): `test_error_then_silence_then_created` (TC-ROL-18: twice nothing is sent and the reason is printed; the third time the order of events is row, `dput`); `test_existing_row` (5 → sent; 0, 25, 100 → not); `test_a_rebuild_during_a_rollout` (5, 25, 100, and a row deleted after 100% → sent, and no `POST`; 0 → not); `test_whether_the_release_is_out`, `test_a_rebuild_that_is_the_first_upload_gets_the_row`, `test_launchpad_does_not_answer`; `test_wrong_token`, `test_token_file` (missing, empty, mode 644); `test_the_token_is_never_shown` (not in output, not in an exception, not in the arguments of a process); `test_a_hotfix_after_the_handover_makes_no_row`; `test_a_fixed_handover_has_its_own_row`; `test_1_7_0_makes_no_row` (this repository: `handover_release` is `None`); `test_test_uploads_make_no_row`.
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** **Step 4: Run.** **Step 5: Commit.** `[build] tools/release: a handover release gets its 5% row before anything is uploaded`.

### Task 6: The chain and the tag (stream B, M; after Task 4; its Step 4 after Task 15)

**Files:** Create: `tools/release/release.py`, `tests/test_release.py`; Modify: root `Makefile`, `tools/release/README.md`

**Interfaces, produces** (root `Makefile`, `VERSION`, `N` checked by the program):

| Command | What it does |
|---|---|
| `make upload-test N=<n>` | `release.py upload --ppa test --n N`: the whole chain to the test PPA |
| `make tag-release VERSION=x [ISO=1]` | `release.py tag`: checks, then an annotated tag, pushed. `x.y.z` → `v…`; `x.y.z.n` → `ota-…`, or `v…` with `ISO=1`; a rebuild → `ota-<x>-<k>` (check 3), never an ISO |
| `make upload-release VERSION=x [ANY_HOUR=1]` | `release.py upload --ppa main --version x`: the whole chain to the main PPA; `VERSION` must be the release in the changelog, and `HEAD` the tag's commit (check 3), also when `main` has moved on. It asks twice: at the start, and before caramos-ota |

- `chain(tree, on_ppa) -> list[list[str]]`, groups of folders: the single packages whose version in the repository (`repository_versions` of Task 1, without `caramos-artwork`) is not `PUBLISHED` on the main PPA, together (one that is `UNRELEASED` is left out and printed; for M it has stopped the release before); for M that is also the listed version, which `check-release` has proved; `caramos-artwork` if its number is not on this PPA; `caramos-desktop`; `caramos-ota`.
- `upload`: (1) print the chain with versions; (2) `refusals` of every member that is still to be sent, leaving out check 7 and those entries of check 8 that this chain itself will send: any reason stops before the first byte is sent; for M then `confirm` (Task 4) with what machines get from it, unless only caramos-ota is left; (3) build and sign all, so the passphrase is asked for once, at the start; (4) per group: send what is `ABSENT`, then `look` every 2 minutes until all are `PUBLISHED`; run the full `refusals` before each `send`; **for M the last question** (below) before caramos-ota; (5) print the final table. `ABSENT` for 60 minutes after sending stops with "Launchpad did not take it; it wrote an e-mail". `FAILED` stops with the build's page and the command `prepare-rebuild`. `PpaError` while waiting: tried again, stops after 30 minutes without an answer.
- **The last question.** Everything before caramos-ota is harmless or small; caramos-ota reaches every computer. So before it is sent to the main PPA the chain prints what is out and since when, and "caramos-ota <version> goes to every computer now", and asks to type the number again (`confirm`). Without a terminal it stops there with exit 1; the same command run again goes on. **Hours:** it goes only Monday to Thursday, 08:00 to 12:00 in Vietnam (`HOURS`, one constant), because machines take it 10 to 20 minutes after they start and a build can take half a day: a fault then shows while people are there. Outside these hours the chain stops at the same place and says when it may go on. `ANY_HOUR=1` (`--any-hour`) lifts that, for a fix that must not wait; the question stays. A person looks at the calendar: not on the day before a holiday.
- **Run again:** a member that is `WAITING` or `PUBLISHED` at its version is not built or sent again. Launchpad is the state. Launchpad needs some minutes until it shows an upload, so each `dput` also writes one line (PPA, source, version, time) to `~/.cache/caramos-release/sent`: a member that is `ABSENT` but was sent less than 15 minutes ago is waited for, not sent again. Launchpad would refuse the copy by e-mail anyway.
- `tag`: `HEAD` is GitHub's `main` right now; `check-release VERSION` passes; the ISO checks and every check of M except 3 (the tag does not exist yet), 7 and 8's own chain pass for the whole chain; **no package changed without a new number**: for every package folder, also those without `debian/`, when `source_changed(<last v* or ota-* tag>, HEAD)` (Task 4) is not empty, its version, as `read_job` reads it, is not on the main PPA; `unreleased()` (Task 1) is empty; the submodule's commit is what a tag `v*` of its repository points to, and that release is on GitHub; the tag does not exist; the landing answers `GET /api/rollout?release=<x>` as the contract says. It prints what the tag starts ("two ISOs go public" for `v*`), asks to type the number, then `git tag -a` and `git push origin <tag>`.

- [ ] **Step 1: Write the failing tests** with the `World` of Task 4 and a clock: `test_the_order` (1.7.0's table; artwork already there → left out; nothing single to send); `test_nothing_is_sent_when_one_member_is_refused` (the last one); `test_waits_until_a_machine_could_install_it` (caramos-ota not sent while the index lacks one binary of `caramos-desktop`); `test_a_second_run_goes_on` (cut after each member; cut right after `dput`, Launchpad still `ABSENT`; no version sent twice); `test_a_failed_build_stops`; `test_never_accepted`; `test_wrong_version_typed`; `test_main_asks_at_the_start` (no terminal → nothing built); `test_the_last_question` (another number, no terminal: `caramos-desktop` is out, caramos-ota is not; the second run asks only this question); `test_the_hours` (Thursday 11:59 and 12:01, Friday 09:00, a clock in UTC; `--any-hour` still asks); `test_tag_kinds` (the four of the table); `test_a_rebuild_sends_one_package` (`caramos-desktop` at `-0caramos2`: caramos-ota, already there, is not sent); `test_tag_refuses` (behind `main`; ISO build running; plugin changed without a number; plugin changed and `UNRELEASED`; a patch of fcitx5 changed under the old `VERSION`; caramos-ota rebuilt alone after the release's tables went into `caramos-desktop`; App Center between two releases; tag there; landing answers HTML); `test_tag_needs_the_number_typed`.
  **On this repository, not a made-up one:** `test_what_this_repository_still_lacks`: `check-release`'s list part, `unreleased`, `source_changed` since the newest release tag, and `refusals` of the whole chain run on the real tree, with recorded answers in which every network check is right. The `(check, folder)` pairs they give must be in `OPEN`, a list in the test with a reason for each (today: the plugin's `UNRELEASED` entry; the pictures of check 5; the number that is still 1.6.0), and `OPEN` holds nothing that is no longer true. **From the number 1.7.0 on it depends on the tag** (`v<number>` or `ota-<number>`): a number without a tag is a release being made, and then `OPEN` must be empty and nothing may be found. Once the number is tagged, `main` keeps it until the next one, and an ordinary change of a package is a finding by nature (`UNRELEASED`, or a changed source under a released number): the test prints what it finds and passes; `tag` refuses the same things at the next release. `test_open_by_state` has a case for each: below 1.7.0; 1.7.0 without a tag and one finding → red; 1.7.0 tagged, with the plugin `UNRELEASED` and caramos-ota changed → green, printed; 1.7.0.1 without a tag → red again. `qa-tools` has the whole history and every tag; nothing is fetched (a `--depth=1` would make the clone shallow, and the adoption tests refuse that).
- [ ] **Step 2: Run and see them fail.** **Step 3: Implement.** **Step 4: Run;** `release.py upload --ppa test --n 4 --check-only` and `release.py upload --ppa main --version 1.7.0 --check-only` once for real: the second must refuse, with the same reasons as `OPEN` and the missing tag. **Step 5: Commit.** `[build] tools/release: one command uploads a release in order, one makes its tag`.

### Task 7: Half a release on the PPA harms nobody (stream C, M; after engine Task 15, Task 2)

**Files:** Create: `packages/caramos-desktop/tests/test_half_release.py`; Modify: `.github/workflows/apt-repair.yml` (from engine Task 15: runs this file too; its paths get the file, `debian/control` and `debian/*.d/*.depends` of `caramos-desktop`)

**Interfaces, consumes** (from engine Task 15, `packages/caramos-desktop/tests/apt_root.py`): `Packages.caramos(name, release, revision=, needs=)`, `.empty(name, version, depends)`, `.business(release)`, `Repo.publish(debs)`, `AptRoot.apt_get(…)`, `.states()`, `Engine.check(…)`; `version(release, revision)`. The set is made of the real `.deb` files of `make -C packages/caramos-desktop test-debs`.

**The states.** PPA at release 1; release 2 arrives in the chain's order; after each prefix (nothing, single packages, + artwork, + desktop, + caramos-ota):

| Machine | Daily check | A person: `apt-get upgrade`, `apt-get dist-upgrade` |
|---|---|---|
| A. 1.x: old caramos-ota, `caramos-business`, no `caramos-desktop` package | (its engine takes the newest of what it has; stands for it: one `apt-get install` with all the installed names, as `own_apps` does) single packages early, nothing of the set ever | the same; no `caramos-desktop` or artwork package appears |
| B. built from packages, release 1 | nothing before caramos-ota 2; then everything, in one check | the set moves whole or not at all |
| C. from release 2's ISO, before the PPA has it | nothing, no downgrade | nothing |

After every state: no package removed, `apt-get check` exits 0, the installed set has one version, `dpkg --audit` is silent.

- [ ] **Step 1: Write the tests:** `test_every_prefix_for_the_daily_check` (A, B, C), `test_every_prefix_for_a_person_with_apt` (A, B, C, both commands); `test_a_floor_that_is_not_there_holds_the_set` (the set needs `caramos-ota` or `caramos-artwork` of release 2, not published: kept back, nothing removed); `test_a_rebuilt_set_goes_in` (release 2, revision 2, caramos-ota at revision 1: the daily check takes it; review R3 from end to end); `test_half_the_set_in_the_index` (three of six binaries: kept back); `test_a_withdrawn_engine` (release 2 complete, then caramos-ota 2 out of the index, the `caramos-desktop` packages still there: A and B with caramos-ota 1 stay as they are and exit 0; B with release 2 and C stay as they are, `apt-get check` 0; a machine cut while it unpacked caramos-ota 2, with the file gone, is refused by apt; then release 3 appears and all of them, the cut one too, end on it); `test_a_cut_in_the_middle_then_the_next_check` (B, state "+ desktop", a person's `apt-get upgrade` killed while it unpacks; the next check brings the set to one version).
- [ ] **Step 2: Run them.** They describe what apt does, so most pass at once. Prove each by breaking it: a set without its `=` dependencies turns the second and fifth red, the old `listed()` the fourth. A real failure is fixed in the package's `Depends`, in this PR.
- [ ] **Step 3: A rule in `packages/caramos-desktop/README.md`:** a package that uses something new of caramos-ota or caramos-artwork raises its floor to that number (`caramos-ota (>= 1.7.0.1~)`), because a person with apt gets `caramos-desktop` first.
- [ ] **Step 4: Run** the file alone; its time goes into the PR (goal: below 4 minutes; nothing of it runs in `desktop-scripts`: that job's test pattern leaves it out the way engine Task 15 leaves out its long cases). **Step 5: Commit.** `[build] caramos-desktop: every state between two uploads, with the real apt`.

### Task 8: A shorter release list, and the emergency stop (stream D, M; after Tasks 4, 6, 15)

**Files:** Modify: `docs/release-process.md`, `docs/release-version-tracking.md`, `AGENTS.md` (the version line of "Cấu hình Version", the paragraph on tags, and the list of CI jobs), `packages/caramos-ota/README.md` and `README_EN.md` (the release commands), `packages/README.md`; Test: `packages/caramos-desktop/tests/test_release_pictures.py`

**`docs/release-process.md`, at most 150 lines (293 today), Vietnamese.** The section "caramos-convert" of phase 3's Task 13 comes on top. Its parts:
1. **Các bước (1.7.x), 12:** 1 sửa gói; 2 test và `lp-build`; 3 đóng số và ghi chú (`prepare-release`, khối ghi chú, `check-release`); 4 PR, xanh thì merge; 5 `make upload-test N=…` (chờ luôn tới khi cài được); 6 kiểm trên VM có PPA thử; 7 `make tag-release VERSION=…`, rồi ngay sau đó một PR vào `main` với kết quả của `adoption_tables.py --write` (Docker, vài phút): chưa có PR này thì mọi PR khác đều đỏ, và đừng chạy lại check của commit vừa gắn tag; 8 `make upload-release VERSION=…` (chạy ở đúng commit của tag, không phải đợi PR kia; chờ luôn, hỏi hai lần, gói cuối chỉ đi trong giờ cho phép); 9 (chỉ bản bàn giao) tăng 5% → 25% → 100%; 10 (chỉ bản có ISO) README; 11 landing; 12 ghi chú nơi khác. Each step: the command, and what a person must still judge. A line that only says what a command checks is dropped: the command prints it.
   From 1.7.0 until the handover is at 100%, a change also needs its migration "superseded by package"; one sentence, as now.
2. **Chỉ dựng lại gói** (`prepare-rebuild`, then steps 4 to 8 with the same release: four lines). When the tables of the release are already in `main`, they are a change of `caramos-desktop`: caramos-ota is then rebuilt together with it, `prepare-rebuild` once for each.
3. **Dừng khẩn** (below). 4. **Khi bản mới có lỗi** (the table "Going back" of Task 12, for any release). 5. **Việc không bao giờ làm** (delete a package that machines have, except as part 3 says; rename the PPA; add to caramos-ota's `Depends`).
6. **So với 1.6.x:** 15 steps then, 14 on 21/12, 12 now, counted the same way (M1 item 2), with a link to the last commit that has the 1.6.x list. That list goes: once caramos-ota 1.7.0 is on the PPA, 1.6.x cannot be released any more.

**The emergency stop** (TC-ROL-08), written for somebody who has never done it, each of the two doable in 5 minutes. It is for an S1 fault (qa.md 1): machines that do not start, do not log in, lose data, or have a broken caramos-ota. Tell the owner at once.

*First: 0%. For every release but 1.7.0 itself this comes first, because it works at the next check.* Open `/quan-tri`, set the release to 0% (create the row if there is none), read the address `…/api/rollout?release=<x>` and see 0. A stopped handover stops with **its own** number, also when a hotfix is newer.

*Second: take caramos-ota off the PPA, only on the owner's word.* It stops every machine that has not taken the release yet, whatever its version, also those that never hear the 0%. For 1.7.0 it is the only stop, because nearly all machines are below 1.7.0. Somebody signs in to Launchpad with an account that may upload to this PPA:
   1. open `https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/caram-os/+delete-packages`;
   2. search for `caramos-ota`, tick the line of this release and no other, write the reason, press "Request Deletion";
   3. `python3 -I tools/release/ppa.py offers main caramos-ota` every two minutes until it says "nothing". Launchpad's own answers speak of about 20 minutes; Task 10 replaces this number by the measured one;
   4. only when the fault is in another package of the release: the same for that package, **after** caramos-ota is gone, because caramos-ota is what brings the others: `caramos-desktop`, then a single package. A package without the fault stays: machines that were cut need its file for the repair.

   What a machine then does:

   | Machine | Until the fixed release | Afterwards |
   |---|---|---|
   | has not taken it, also when it has only downloaded it | stays on its version; its daily check says "up to date"; nothing is broken | takes the fixed release directly |
   | has it already | keeps it, with the fault; tell people what to do by a notice (`/quan-tri` reaches every version) | takes the fixed release at its next check |
   | was cut while it unpacked just this caramos-ota | apt refuses every install, security updates included | the next check repairs it |
   | somebody installs caramos-ota by hand on a 1.x machine | apt finds none on the PPA | as always |

*Then, both times:* a fixed release with a new number as soon as possible (1.7.0 → **1.7.0.1**), through the test PPA like any release, with `ANY_HOUR=1` when it must not wait for the morning. The number that was taken off can never be used again. Undoing the deletion is not possible; a wrong deletion is repaired in the same way, by the next number.

Then "Những máy mà số 0% không tới được", one line each, all eight; the deletion reaches the first, the third, the fourth and the last two too:
   - caramos-ota below 1.7.0: no gate, takes the newest at once;
   - a machine that already has the stopped caramos-ota keeps it and runs its migrations;
   - a machine that never hears the 0% takes the release when its 14 days without an answer are over, which can be the day it came out;
   - a person who runs apt or Mint's Update Manager;
   - a single package left half installed (`caramos-business`): apt takes the PPA's version along;
   - a machine whose CaramOS set only the next release can repair gets nothing else either, security updates included, until the fixed release;
   - a machine that heard 0% and lost it (`rollout.json` broken or deleted, disk full that day) takes the release when the site then does not answer; the stop works again when it answers;
   - a machine whose disk stalls for more than 160 seconds while it hears the 0% (ruling in the review of engine Task 4).

- [ ] **Step 1: Change `test_release_pictures.py`** to the new headings (`check-release` in a code block before the step with "gắn tag"), and add there `test_release_list_names_real_commands`: every `make …` command in a code block of `release-process.md` is a target of the Makefile it names. See both fail.
- [ ] **Step 2: Rewrite the documents.** Every place that says `make release` publishes something is corrected (`AGENTS.md`, `release-version-tracking.md`, caramos-ota's READMEs): the root target builds an ISO on this computer, nothing else. The two sentences that 2c Task 14 plans for this file are not needed: checks 5 and 7 make them true.
- [ ] **Step 3: Read it once as a stranger** (TC-REL-01): follow the 12 steps for an invented 1.7.0.1 up to step 4 on a scratch branch, and time finding and reading the stop section. Record both in `qa-runs/phase-4a-release.md`. M1 item 4 (a made-up release up to the test PPA with less than 30 minutes of work) is timed in Task 10.
- [ ] **Step 4: Run** the changed tests. **Step 5: Commit.** `[docs] Phát hành 1.7.x: 12 bước, và cách dừng khẩn`.

### Task 9: The branch is ready for `main` (stream D, S; can start now)

**Files:** Create: `tools/qa/tests/test_ready_for_main.py`; Modify: `.github/workflows/{desktop-piuparts,adoption-tables}.yml` (and `apt-repair.yml` when it is there): `branches: [main, caramos-1.7-packages]` for pull requests and pushes; the same files and `artwork.yml`: `workflow_dispatch:`, so that each can be run on the commit of a release (check 4 of Task 4)

The checklist "Khi gộp 1.7.0 vào `main`" of `docs/caramos-1.7-packages/README.md` becomes tests. They read caramos-ota's changelog: below `1.7.0-0caramos1` only the first runs, the others skip with that reason. The release PR carries the number, so it is red until everything is done.

- [ ] **Step 1: Write the tests:**
  - `test_workflows_of_the_branch_run_for_main`: each workflow that names `caramos-1.7-packages` under `branches:` also names `main` there. (Red today for two files.)
  - `test_path_filtered_workflows_can_be_started`: each workflow whose `push:` has `paths:` has `workflow_dispatch:`. (Red today for three files.)
  - `test_no_workflow_checks_out_the_branch`: no `ref: caramos-1.7-packages`.
  - `test_frozen_copies_are_gone`: the three files the README names for deletion.
  - `test_the_gate_is_recorded`: the table "Cổng GĐ4a" of `qa-runs/phase-4a.md` (Task 10b) has a row for every case of the gate, each "đạt" or "anh đồng ý bỏ qua" (never for a P0), with a link. The cases are read from `qa.md`: every entry `**TC-…**` whose brackets hold `GĐ4a` or `4a`, plus REG-01..17, plus every P0 of GĐ2 and GĐ3, plus TC-REL-01 by name (the gate runs it again, its brackets say `GĐ1`). **Nothing in that list can only be done after the release:** of TC-REL-04 the entry "phần thử" has `GĐ4a`, the entry "phần thật" has "khi phát hành 1.7.0" and is recorded by Task 12. A second assertion holds that: no case of the list is named in the "after the release" list of the test (`TC-REL-04, phần thật`), and the first one is there.
  - `test_the_engine_is_connected`: `rollout.URL` is not empty (engine Task 14).
  - `test_the_ledger_marks_are_fixed`: `SEEDED_UP_TO` in `test_superseded.py` is the newest migration without the field `superseded_by_package`.
- [ ] **Step 2: Run,** see the first fail; add the branches; pass. Prove the others on a copy of the tree stamped 1.7.0: each fails there today with a message that says what to do.
- [ ] **Step 3: README:** the checklist is replaced by "Task 11 of `plan-phase-4a-release.md`; `test_ready_for_main.py` says what is missing". **Step 4: Commit.** `[build] CI: what has to be done before 1.7 goes into main, as tests`.

### Task 10: The whole chain on the test PPA (stream E, M; the controller, two VMs; TC-REL-01, 02, TC-REL-04 "phần thử", TC-PKG-08)

**Before:** Tasks 1 to 4, 6, 7, 8, 9 and 15 merged; 2e's ISO from packages; `caramos-business` 0.4.3 (#358) and #366 merged. **Files:** Modify: `qa-runs/phase-4a-release.md`, `docs/release-process.md` (one measured number)

- [ ] **Step 0: Owner's OK** for the test uploads and deletions of phase 4a, asked once by the controller, for the test PPA only.
- [ ] **Step 1: No unfinished entry.** The entry of `xfce4-caramos-plugin` (2.21.0 since #366) gets its series and date instead of `UNRELEASED`, in a small pull request, and so does any other that `unreleased()` names. From here such a package changes only with a new number.
- [ ] **Step 2:** `make upload-test N=<n>`, the next free N, with a clock: the minutes of a person's work from the first command to the end of the upload, waiting not counted, below 30 (M1 item 4). It is the first run with a real Launchpad: write down each wait. Expected order: `caramos-business` 0.4.3 and other single packages, `caramos-artwork`, `caramos-desktop`, `caramos-ota`.
  A single package has the same number on both PPAs, and its test build has one more changelog line. A test VM that has the test build does not notice the released one; go back to a snapshot before a check that is about the main PPA.
- [ ] **Step 3: Refusals with the real servers,** nothing may arrive: `make upload-test N=<the same>` says that everything is out and sends nothing; `make -C packages/caramos-ota upload-test N=<the same>` refuses; and for the main PPA **only with `--check-only`**, so that a wrong check cannot send anything: `upload.py caramos-ota --ppa main --check-only` (its release has no tag) and `release.py upload --ppa main --version 1.7.0 --check-only`.
- [ ] **Step 4: Cut it** (Ctrl-C) while it waits for `caramos-desktop`, run it again: nothing is sent twice.
- [ ] **Step 5: Half a release on machines.** While caramos-ota N is not there yet, on `caram2a` and `caramxfce2a`, with N−1 installed: the daily check changes nothing; a snapshot, then `apt-get dist-upgrade`: nothing removed, `dpkg --audit` silent. Back to the snapshot.
- [ ] **Step 6: The emergency stop with a clock,** on the test PPA and before anybody needs this N, by the page of Task 8 part 3 word for word (with `caram-os-test` in the address). Machine 1 has caramos-ota N−1, machine 2 has N. Delete caramos-ota N; write down the minutes until `ppa.py offers test caramos-ota` says "nothing" and what the buttons are really called. Then: machine 1's daily check says "up to date" and stays; machine 2 stays at N, `apt-get check` 0. `make upload-test N=<n+1>`: both machines are on N+1 after one check. The measured minutes replace the estimate in `release-process.md`.
- [ ] **Step 7: Commit.** `[docs] 1.7 phase 4a: the upload chain and the emergency stop on the test PPA`.

### Task 10b: The gate of phase 4a on machines (stream E, L; the controller; three pull requests)

**Before:** Task 10; Tasks 5 and 14 done; phases 2 and 3 signed; engine Task 13 recorded; engine Task 14 merged (the landing is live).
**Files:** Modify: `docs/caramos-1.7-packages/qa-runs/phase-4a.md`: a table "Cổng GĐ4a", one row for each case that Task 9's `test_the_gate_is_recorded` lists: case, machine, N, result, link. Each row is filled as it is run.

**Who does what, nothing twice.** *Engine Task 13* is the early run of the rollout engine on `caram2a` and `caramxfce2a`, from four test builds in a signed repository inside the VM, under the test PPA's address: ROL-03, 04, 05, 07, 09 to 14, 16, 17, REP-01, 02, 04, 05, LAB-04, OTA-07, 12, and OTA-05, 06 for the engine's part. Its section in `phase-4a.md` is the result of these cases for the gate too: the row links to it. A case is run again here only when a file that decides it has changed since that build's `Commit:` line: `caramos_ota/{rollout,machine,own_apps,unfinished,stats,cli,release_packages}.py` or `caramos_ota_update/{runner,pending}.py`; the address of engine Task 14 and the `+` limit of Task 2 do not count, because the rows of 10b-1 go through both. One exception: OTA-12, cases 1 and 3, is run once more here on a machine from the package-built ISO, which qa.md asks for. *This task* does everything that needs a released 1.6.x, an ISO built from packages, a converted Mint, the real computer, or the whole system instead of the engine. *Tests that run in CI* (ROL-01, 02, 18, PKG-05 and so on): a link to the green run on the commit of N.

**The machines** are those of qa.md 2.1 and 2.2, made new from the released ISOs, named `qa-…`; no VM of another session. One runs at a time, from a snapshot, under its lock. An old ISO that is not on this computer is downloaded only when the owner has agreed to that (the same question as 2b Task 9), checked against the `SHA256SUMS` of its release. N is an upload of the whole chain with engine Task 14 in it. The site has no row for it, so it answers 100; for 5% and 0%, `fake_landing.py` runs inside the VM as in engine Task 13.

- [ ] **10b-1, computers in use (L).** (a) *Before caramos-ota:* on a released 1.6.x of each edition, only the single packages of N from the test PPA, installed by name, with `caramos-ota-check.timer` masked until (b), because the daily check would bring caramos-ota 10 to 20 minutes after the start (`caramos-business` 0.4.2 → 0.4.3 on Cinnamon with CaramOS Doanh nghiệp set up, the plugin on Xfce): login, panel, sound, Phòng máy, CaramOS Doanh nghiệp. This is what such computers get up to a day before the rest. (b) *The way of almost everybody:* a released 1.6.x with all updates taken and somebody logged in; the test PPA is added; nobody presses anything; the daily check brings N. OTA-01, 02, 03, 11, ROL-15, OTA-10 (with `caramos-business`, which is installed, and the Xfce plugin, which is not on a Cinnamon machine), REP-03, PERF-02 and REG-01..17, both editions. What a customised machine had (qa.md 2.4) is as before.
- [ ] **10b-2, computers from the ISO of N (L).** Both editions from "Run workflow" of `build.yml` with `test_n` = N (2e Task 2). OTA-05, 06, MINT-01..06, LAB-01, 02, APP-02..05, PERF-02, REG-01..17; then N+1 of the chain comes in by the daily check, and REG-01, 02, 13, 15 again.
- [ ] **10b-3, the rest (M).** The conversion with OTA-09; every P0 of phases 2 and 3 again on packages from the test PPA (a case that runs in CI: the link); ROL-06 with a real USB card if there is one, else its CI part and the owner's yes (it is a P1); REP-06, 07 from Task 14's record; PERF-03 and REG-01..17 on `caramos-real`, **with the owner's OK for each install**.
- [ ] **An S1 or S2 fault** is fixed by a pull request and a new N; the cases it touches run again. A P1 that is left out needs the owner's yes in the table. A P0 cannot be left out.
- [ ] **Owner's OK** in the third pull request: the table, and the pictures of what looks different. `[docs] 1.7 phase 4a: the gate, <part>`.

### Task 11: 1.7 goes into `main` (stream E, L; the controller and the owner)

**Before, all of them:** 1.6.0 released, and the last 1.6.x that the owner wants; phases 2 and 3 signed; the gate signed (Task 10b); engine Task 14 merged (the landing is live, TC-REP-07); Task 13 merged; the source of the five wallpapers and the lotus picture known, or the pictures accepted by the owner as on 23/12/2026 (`unconfirmed_copyright.py` exits 0). **Every row of the program's ledger that is marked as security has both its sides:** released on 1.6.x from `main`, and its commit in `caramos-1.7-packages`, because 1.7 has the same file in a package and a merge does not bring the fix there. Before the number of 1.7.0 is stamped the controller names both commits of each in `qa-runs/phase-4a-release.md`.

- [ ] **Step 1: Freeze.** No pull request goes into `main` or into `caramos-1.7-packages` from here to the end of Task 12, except for this release. Open branches of phase 4b wait; they are later based on `main`.
- [ ] **Step 2: `caramos-1.6`,** a branch from the last commit of `main` before 1.7, with one PR into it that adds its name to the triggers of `pr-checks.yml` and `build.yml`. **It is needed until caramos-ota 1.7.0 is on the PPA and has stood there for the two days of Task 12 Step 9.** A 1.6.x hotfix before 1.7.0 is made there and released with the old commands of that branch, and its migration comes into 1.7 before the tag. While 1.7.0 is on the PPA nothing below it reaches a machine; then the branch is closed.
- [ ] **Step 3: The last merge of `main`,** a branch `caramos-1.7-release` from `caramos-1.7-packages`, whose pull request goes into `caramos-1.7-packages`. 1.6.0 is already in (#366); this brings what `main` got since. **What #366 settled stays as it is there; the rest follows the same rules:** workflows: the branch's copy, without `ref:`; `MIGRATIONS.md`: both; the translation catalogs generated again, `main`'s new translations kept; `cli.py` and `runner.py` by hand, both sides' steps kept; `release_metadata.py`: the branch's generated history with `main`'s number; the changelog of a single package: `main`'s released entries unchanged, the branch's own change as an entry above them with the next number.
  Also, as in every merge of `main`: inventory and takeover paths, the marks of `test_superseded.py`. A migration that was written before 1.7.0 and comes in now gets a new id.
- [ ] **Step 4: The number,** in the same pull request (the one time a release number is stamped on this branch): `prepare-release VERSION=1.7.0`; the release notes; `release-history`; `check-release`; after the commit, `adoption_tables.py --write` (the tables name caramos-ota by its number). The notes, Vietnamese first, say among other things: the daily count is now made from the computer's id and a network card's address; the daily check upgrades the packages that CaramOS rebuilds, also with automatic updates off; and the line that 2c Task 12's report gives for them. The files `test_ready_for_main.py` names are deleted. All checks green, then merged into `caramos-1.7-packages`.
- [ ] **Step 5: Tested again.** The chain on the test PPA must come from this commit, because whatever `main` brought is in no earlier test build: `make upload-test N=<next>`. Then **on a released 1.6.x of each edition** (newest ISO, all updates taken, somebody logged in): the test PPA added, the daily check brings this N; restart, login, type Vietnamese in Firefox and LibreOffice, open the Update Center, a second check finds nothing, `systemctl --failed` and `dpkg --audit` are empty; and the change that `main` brought. **Then the same on a machine from the ISO of this N.** Check 9 refuses the release without this upload. When `main` brought more than a hotfix, the cases of the gate that it touches run again.
- [ ] **Step 6: The PR from `caramos-1.7-packages` into `main`.** The review reads what no earlier review saw: `git show --remerge-diff` of the merges, the stamp, the workflows. All checks green; the path-filtered workflows that did not start by themselves are started by hand (Task 9). **The replay is tried before the tag needs it:** in a scratch clone of this commit with a made-up tag `v1.7.0`, `adoption_tables.py --write` ends with exit 0 and `--check-inputs` after it too; nobody has run the replay with a 1.7 caramos-ota as a release before. Its minutes and the size of its diff go into `qa-runs/phase-4a-release.md`; the clone is deleted, nothing of it is committed or pushed.
- [ ] **Step 7: Owner's OK,** by name for this PR. Then **a merge commit, never squash or rebase:** squashing makes one commit of hundreds, and `git blame` and every later merge of an open branch lose their base. `main` has not moved since the last merge into the branch, else back to Step 3.
- [ ] **Step 8: On `main`:** both ISO builds, `PR checks` and the five path-filtered workflows green on the merge commit (check 4 asks for all of them; start what did not run). The test build of Step 5 stays valid: check 9 compares contents, not commit ids; `cinnamon-patches`, `rebuild-alerts` and `original-copies` started by hand once and green (they now read `main`).

### Task 12: Release day (stream E, M; the controller and the owner; TC-REL-04 "phần thật")

Two days, Monday to Wednesday for the first, not before a holiday, so that people are there while machines update.

- [ ] **Step 1: Owner's OK for the release,** in words that name 1.7.0. An OK for Task 11 is not one. In the same answer: who may sign in to Launchpad and take caramos-ota off the PPA on the owner's word, and how the owner is reached on both days.
- [ ] **Step 2:** The App Center's own release, if the submodule moved; `latest.json` offers it.
- [ ] **Step 3:** `make tag-release VERSION=1.7.0`. The tag's build makes both ISOs, R2, SourceForge and the GitHub Release. The site still offers 1.6.0, whose ISO stays on R2 (Task 13). When the landing does not answer as its contract says, `tag` refuses, and the release waits: a machine with 1.7.0 would ask an address that is not there.
- [ ] **Step 4: Right after the tag, the adoption tables:** a pull request into `main` with `python3 -I tools/build/adoption/adoption_tables.py --write` (Docker, minutes). Until it is merged every pull request into `main` is red, also the one of a fix. The upload does not wait for it: Steps 6 and 7 run on the tag's commit (`git switch --detach v1.7.0`). The checks of that commit are not run again (Task 4).
- [ ] **Step 5:** Install one ISO of each edition on a VM, from `https://download.caramos.vietnamlinuxfamily.net/CaramOS-1.7.0-<edition>-amd64.iso`; one `caramos-ota --check`: nothing to do, no error.
- [ ] **Step 6:** `make upload-release VERSION=1.7.0`, on the first day. It sends the single packages, `caramos-artwork` and `caramos-desktop`, waits for each, and stops at the last question.
- [ ] **Step 7: The second day, between 08:00 and 12:00:** look at the tickets (computers in use have the single packages since yesterday), then the same command again: type the number, and **caramos-ota goes to every computer.** This is the last point at which stopping costs nothing. The hours limit when it is sent, not when machines get it: a build that waits half a day arrives at night.
- [ ] **Step 8: The same afternoon** (the next day, when 1.7.0 is not offered by the evening), when `ppa.py offers main caramos-ota` says 1.7.0 and nothing has come up: README, then the landing: `releaseNotes`, the preview picture, and **`VERSION`, the download button, last.** Then the notes elsewhere. The page of `caramos-convert` stays private until the owner agrees.
- [ ] **Step 9: Watch for two days** on the statistics page: machines per version, the codes `failed` and `rollout-unreachable`; and the tickets, every hour from Step 7 to the evening. When 1.7.0 is not offered by then, the watch, and its two days, begin the next morning, before anything else. An S1 fault: the emergency stop (Task 8 part 3), at once.
- [ ] **Step 10: Record** TC-REL-04 "phần thật" in `qa-runs/phase-4a-release.md`: each step, its time, what had to be done that is not in `release-process.md`.
- [ ] **Step 11: Afterwards,** one PR into `main`: the seeds of the two ISOs (`iso_seed.py add` with the files of Step 5, then `--write` again); `caramos-1.7-packages` out of all workflow triggers, `AGENTS.md` and the project's README say that work happens on `main`; `caramos-1.6` and `caramos-1.7-packages` closed; hotfixes are 1.7.0.n from `main`, with the 12 steps. `[docs] 1.7.0: làm việc trên main`.

**Going back:**

| Fault found | What machines have | What to do |
|---|---|---|
| Before the tag | nothing | Fix by a PR into `main`, then Task 11 Step 5 again for the changed source. If it takes days, 1.6.x hotfixes go on from `caramos-1.6`. The merge is not reverted: a reverted merge cannot simply be merged again |
| After the tag, before caramos-ota is on the PPA | new installs from the ISO only; machines in use have at most the single packages | The landing's `VERSION` back to 1.6.x, if it was changed: the old ISO is still on R2. The GitHub Release marked as a pre-release. The number 1.7.0 is used up: the fix is **1.7.0.1**, with `ISO=1`; its tag's build leaves the ISO of 1.6.x alone, because the button leads to it (Task 13). Packages already on the PPA stay: `caramos-desktop` is on no machine in use, and the single ones were tried on a released 1.6.x (Task 10b). A single package with an S1 fault of its own is taken off the PPA like caramos-ota. The PPA then has none of that package: 1.x machines keep theirs, and a new install of it finds nothing until the fix |
| caramos-ota 1.7.0 is on the PPA, an S1 fault | those that were switched on since then; the rest of them within about a day | **The emergency stop** (Task 8 part 3), on the owner's word: caramos-ota 1.7.0 off the PPA. Who does not have it stays on 1.6.x and is well. 0% for 1.7.0 as well, for those that already ask. The landing's `VERSION` back to 1.6.x, before the next tag, so that this ISO stays on R2. Then 1.7.0.1 with the fault taken out (`git revert` of the change, not of the merge), through the test PPA like any release, `ISO=1` (without an ISO of 1.7.0.1 the site cannot offer 1.7 again), `ANY_HOUR=1`: `caramos-desktop` 1.7.0.1, then caramos-ota 1.7.0.1. It reaches both kinds of machine |
| The same, an S2 fault or less | the same | Nothing is taken off: 1.7.0.1, through the test PPA |
| A notice is needed | | The notices channel on `/quan-tri` reaches every machine, older ones too |

### Task 13: The ISO that the site offers stays on R2 (stream D, S; can start now)

**The fault.** The tag's build deletes the old ISO from R2, while the site's button goes to the old one until the landing's `VERSION` changes, up to a day later: for these hours the button leads to a deleted file. When 1.7.0 is bad it is worse: the button stays on 1.6.x until 1.7.0.1 is through. Keeping the two newest is not enough for that day: they are then 1.7.0.1 and the bad 1.7.0. And an old ISO cannot be brought back in time (facts).

**Files:** Create: `tools/release/r2_keep.py`, `tools/release/tests/test_r2_keep.py`; Modify: `.github/workflows/{build,r2-upload}.yml` (the deletion becomes a step of its own, the last one; `r2-upload.yml` gets a checkout of `tools/release`)

- `r2_keep.py EDITION NEW_ISO --offered URL`: file names on stdin, one a line; prints those to delete. Only names `CaramOS-<x.y.z[.n]>-<EDITION>-amd64.iso` count, compared number by number. Kept: `NEW_ISO`, the two highest numbers, and the ISO that the site offers now, the file name in `URL`. Everything else on the bucket is never printed. When `URL` is empty or is not `https://download.caramos.vietnamlinuxfamily.net/` with such a name of this edition, or when `NEW_ISO` or the offered one is not in the list, it prints nothing and exits 1. `EDITION` other than `cinnamon` and `xfce`: exit 2.
- Both workflows upload first, read `URL` from the site (`curl -sI --retry 3 --max-time 20 -o /dev/null -w '%{redirect_url}' https://caramos.vietnamlinuxfamily.net/tai/<edition>`), list, then delete what the program prints. A failure of the program deletes nothing and fails the step. In `build.yml` this step comes after SourceForge and the GitHub Release and has `continue-on-error: true`: it shows red, but a site that does not answer for a minute does not stop a release; what is left over goes with the next one.

- [ ] **Step 1: Write the failing tests:** `test_the_last_two_stay` (1.5.4, 1.6.0, new 1.7.0, offered 1.6.0 → 1.5.4), `test_the_offered_one_stays` (1.6.0 offered, 1.7.0, new 1.7.0.1 → nothing; with 1.5.4 beside them → 1.5.4), `test_no_usable_offer_deletes_nothing` (empty, the site's own page, another host, the other edition, SourceForge, a name that is not in the list: exit 1, nothing printed), `test_1_10_is_above_1_9`, `test_a_hotfix_iso` (1.7.0.1 above 1.7.0), `test_an_old_one_put_back_stays` (1.5.4 as `NEW_ISO` beside 1.6.0 and 1.7.0 → nothing), `test_the_other_edition_and_other_files_stay`, `test_test_isos_are_not_touched` (`CaramOS-1.7.0-test5-…`), `test_new_iso_missing`; `test_no_workflow_deletes_by_itself` (each `aws s3 rm` in the two files reads the program's output). **Step 2: Run, see them fail. Step 3: Implement. Step 4: Run;** `actionlint` on both files.
- [ ] **Step 5: Commit.** `[build] R2 keeps the ISO that the site offers, and those of the last two releases`. The comments at the top of `r2-upload.yml` and in `build.yml` say the new rule; the landing's comment in `server/release.js` goes into Task 14's request.

### Task 14: The request to the landing (stream D, S; can start now)

The landing (`caramos-landing`) is another repository with its own author and session. This task writes down what 1.7.0 needs from it; nothing here changes the landing.

**Files:** Create: `docs/caramos-1.7-packages/landing-request.md`

- [ ] **Step 1: Write it,** complete in itself, in three parts:
  1. *Needed before 1.7.0:* `GET /api/rollout` with the whole contract of `plan-phase-4a-engine.md` ("HTTP contract with the landing", copied); the place on `/quan-tri` to set, change and delete a percentage, with who and when; the six codes in the fixed set of `/api/active`; the statistics page with machines per code (TC-REP-06); the text about the daily count.
  2. *Needed before the first handover release, not for 1.7.0:* `POST /api/rollout`, the contract of Task 5, copied.
  3. *How it is accepted:* a preview with a database of its own; `packages/caramos-ota/tests/landing_contract.py` against it with `--reports --own-database`, then against the live site as engine Task 14 Step 1 says; TC-REP-06 and 07 by hand. And for the release day: the order of Task 12 Step 8, `VERSION` last; `/tai/<edition>` goes on answering HEAD with the redirect to the ISO on R2, because the build reads from it which ISO may not be deleted (Task 13); the comment in `server/release.js` that R2 holds only the newest release is no longer true.
- [ ] **Step 2: Commit.** `[docs] 1.7: what the landing has to have before 1.7.0`. Then the controller gives the file to the landing's session and writes the answer, with a date, into the ledger. **Going live needs the owner's OK,** in that repository.
- [ ] **Step 3: When it is live:** the results of TC-REP-06 and 07 into `qa-runs/phase-4a.md`; then engine Task 14.

**When it is not there yet,** part 1 holds 1.7.0 back and nothing before it: every task up to Task 10 goes on. Engine Task 14 cannot be merged, so 10b waits; `test_a_release_is_connected` refuses to build a caramos-ota 1.7.0 without an address, `test_the_engine_is_connected` keeps the release's pull request red, and `tag-release` asks the site once more. 1.7.0 is not released without it, because the 0% of every later release depends on it. Part 2 missing holds nothing back before phase 4b: there Task 5's command stops the upload.

---

## Notes carried here from the ledgers

| Note | Where |
|---|---|
| Copyright tool first in every upload; `vendor.py check vendor` for the artwork's main upload; artwork before `caramos-desktop` | checks 5, 6, 7 (Task 4) |
| `caramos-business` 0.4.3 before 1.7.0, for its Firefox entries (no `Breaks`, #365); its Timeshift fault | the chain's first group; tried on 1.6.x in Task 10b. The fault is not fixed by this plan; it stays with that package |
| `docs/release-process.md` must say that caramos-ota's `make source` runs the copyright tool | not needed: `upload.py` runs it (Task 8) |
| Never rename the PPA, never delete a package (one exception), frozen `Depends` | Global Constraints, Task 8 parts 3 and 5 |
| A release's seeds and tables (2b Task 9 Step 4) | the tables right after the tag, the seeds afterwards: Task 12 Steps 4 and 11; tried in Task 11 Step 6 |
| Merge of `main`: marks of `test_superseded.py`, new ids for late migrations, the package list | Task 11 Steps 3, 4; Tasks 1, 9 |
| Records of licences that 1.6.0 left incomplete (`debian/copyright` of caramos-ota, `assets/grub/copyright`) | a small pull request of the program, not of this plan; the row stands in the ledger and is closed before Task 11 |
| Security rows of the ledger, both sides | Task 11, "Before" |
| Overlay pictures out of the ISO before the tag | 2e; `unconfirmed_copyright.py` and the gate stop the release without it |
| `ref:` in the workflows of `main`, the PR for `original-copies.yml`, AGENTS.md's CI part | Tasks 8, 9, 11. If that small PR is not merged before, the file arrives with 1.7 |
| No age limit on Mint's index in the daily checks | left as it is: an old index shows as an old version, and check 11 asks for a run of today |
| Seven limits of the stop, and the eighth | Task 8 |
| Engine Task 14 before the number | Tasks 9, 10b, 11 |
| Lintian override `odd-historical-debian-changelog-version` stays | nothing to do: `caramos-desktop`'s file is not touched |

## Cần anh quyết (đã chọn sẵn và làm theo, anh đổi lúc nào cũng được)

1. **1.7.0 tới các máy đang dùng thế nào?** (a) Tới mọi máy trong khoảng một ngày, như các bản trước. Nếu 1.7.0 có lỗi nặng thì gỡ nó khỏi kho: máy chưa cập nhật giữ bản cũ, máy đã cập nhật chờ 1.7.0.1. (b) Ra trước một bản 1.6.x có sẵn phần phát dần, chờ vài tuần cho mọi máy lên, rồi mới ra 1.7.0 từ 5%.
   - Đã chọn (a). 1.7.0 chưa chuyển máy cũ sang gói mới, nên với các máy này nó giống một bản cập nhật thường, và khi cần vẫn dừng được. Bản đáng lo là bản chuyển máy, và bản đó có phát dần.
   - Anh chọn (b): thêm một bản 1.6.x, 1.7.0 ra muộn hơn vài tuần. Đổi lại, nếu có lỗi thì chỉ khoảng 5% số máy gặp.
2. **Khi gấp có được bỏ qua PPA thử không?** (a) Không, mọi bản đều qua đó. (b) Có một công tắc cho lúc gấp.
   - Đã chọn (a). Lúc gấp là lúc dễ sai nhất. Cái giá: một bản sửa phải chờ Launchpad dựng bốn lần nối nhau, và trong 25 lần tải gần đây có 9 lần chờ từ 3 giờ trở lên, lần lâu nhất gần 13 giờ. Trong lúc chờ thì bản lỗi đã được gỡ khỏi kho, nên không có thêm máy nào nhận nó.
   - Anh chọn (b): chỉ còn hai lần chờ, bắt buộc ghi lý do.
3. **Giờ nào thì gói tới mọi máy được lên?** (a) Thứ Hai tới thứ Năm, 8 giờ tới 12 giờ trưa. (b) Giờ khác anh muốn. (c) Lúc nào cũng được.
   - Đã chọn (a), để lúc máy bắt đầu cập nhật thì mình còn thức mà xem. Ngoài giờ đó lệnh dừng lại đợi. Bản sửa gấp thì được đi ngay, chỉ hỏi lại một câu.
   - Anh chọn (b) hay (c): sửa một dòng.
4. **Lệnh tải lên đăng nhập trang quản trị bằng gì để tạo dòng 5%?** (a) Một mã riêng chỉ tạo được dòng 5% cho bản chưa có dòng, không sửa, không tăng, không xóa được gì. (b) Dùng tài khoản quản trị. (c) Anh tự bấm tạo dòng trước mỗi lần.
   - Đã chọn (a). Mã này có lộ ra thì cũng không ai dùng nó để mở bản mới cho mọi máy hay dừng một bản được. Cần anh tạo mã đó một lần, trước bản chuyển máy; 1.7.0 chưa cần.
   - Anh chọn (c): bớt một phần của việc 5, nhưng thêm một bước tay có thể quên.

**Chỉ anh làm được, và 1.7.0 phải chờ:**
- cho biết nguồn của năm hình nền và hình hoa sen ở menu USB (hoặc bảo thay hình khác);
- đồng ý đưa phần mới của trang CaramOS lên thật và cho 1.7.0 nối vào đó;
- đồng ý nhập 1.7 vào nhánh chính;
- đồng ý phát hành, kèm hai điều: ai được đăng nhập Launchpad để gỡ 1.7.0 khi anh bảo, và trong hai ngày đó gọi anh bằng cách nào.

Trước đó, lúc kiểm trên máy thật của anh, tôi xin phép từng lần cài.

**Đã làm, chỉ báo anh biết:** nhánh 1.6 chỉ giữ tới khi 1.7.0 ra được hai ngày, vì sau đó bản 1.6.x không tới máy nào nữa; các gói lẻ (plugin Xfce, CaramOS Doanh nghiệp, fcitx5…) từ nay cũng qua PPA thử, và bản mới của chúng tới máy cùng một bản CaramOS mới; danh sách bước của 1.6.x được bỏ khỏi tài liệu; máy chủ tải giữ bộ cài của hai bản gần nhất và bộ cài mà nút tải đang trỏ tới.

## Coverage

| Spec | Tasks |
|---|---|
| Design 6, 4a item 2: the landing's side | 14 (the request; the code is the landing's), engine Task 14 |
| Design 6, 4a item 3: `upload-test` to the test PPA; the release upload refuses a `~` | 2e Task 5, then 15; 4 |
| — the 5% row before the upload | 5 |
| Design 6, 4a item 4: the gate | 10b, with engine Task 13 |
| Design 6, 4a item 5: merge, tag, ISO, PPA; `caramos-convert` private | 11, 12; the ISOs on R2: 13 |
| Design 4.1.3: the list written by the version script | 1; rebuilt packages 2 |
| Design 4.8: numbers, test builds | 2, 4 |
| Design 4.9: steps 2 to 8 | 1, 4, 6, 8, 15 |
| Design 4.9, 4.10: the upload's side; both stops and their limits | 5; 7, 8, 10 |
| Review R2, R3 | 1; 2, 7 |
| TC-PKG-05 "Từ GĐ4a" | 1 |
| TC-PKG-08, 13 | 4, 15 (CI), 10 (real) |
| TC-PKG-14 | 4 (check 5), 6 (before the tag); the tag's own build: its first step, there since 22/12 |
| TC-ROL-08 | 8, 10 (with a clock) |
| TC-ROL-18 | 5 |
| TC-REP-06, 07 | 14; asked again by `tag-release` (6) |
| TC-REL-01, M1 item 4 | 8, 10 |
| TC-REL-02 | 3, 4 (checks 7, 9), 6, 7, 10 |
| TC-REL-04 "phần thử" | 10, 10b |
| TC-REL-04 "phần thật" | 11, 12 |
| The GĐ4a row of qa.md 6 | 10b (each case), engine Task 13 (the rollout cases); Task 9 refuses the release without the record |
| Not here: the landing's code, TC-REL-03 (4b) | — |
