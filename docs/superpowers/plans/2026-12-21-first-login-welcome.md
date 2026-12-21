# First-login welcome Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** At a new account's first login, one window "Chào mừng đến với CaramOS" shows Driver Check (step 1) and the look chooser (step 2), then closes and the App Center's picker follows (step 3), one window at a time.

**Architecture:** caramos-looks splits its chooser into a reusable page and a thin window. caramos-ota (on the 1.6.0 branch #131) cuts Driver Check's controller out of `MainWindow` into a reusable pane, adds `caramos_ota.welcome` (which steps, the window), and routes `caramos-customize --first-run` to it in the same process, so the existing pid file still makes the App Center and Driver Check wait. Driver Check's autostart waits for the welcome at the first check and stays quiet when the welcome saved its state. The App Center waits without a cap and asks `should_run()` again.

**Tech Stack:** Python 3.12, GTK 4 + libadwaita 1.5 (PyGObject), unittest/pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-first-login-welcome-design.md` (CaramOS main, c6fb6d1).

## Global Constraints

- No new resident process and no new autostart entry. The welcome replaces the chooser and Driver Check's first window.
- Never two CaramOS windows at once at first login.
- The pid file is `$XDG_RUNTIME_DIR/caramos-look-first-run`, and the welcome's command line must contain "customize".
- Window size: `firstrun.chooser_size(screens())`, i.e. 1120 × 620, or 1440 × 780 on screens ≥ 1600 × 1000.
- Words:
  - Title "Chào mừng đến với CaramOS". With step 2 only, today's "CaramOS Looks" chooser is unchanged.
  - Indicator "1 Máy của bạn · 2 Giao diện · 3 Ứng dụng", with 3 only when the App Center follows.
  - Buttons "Quay lại", "Tiếp theo", "Xong".
- caramos-ota strings are English msgids through `_()` plus `po/caramos-ota/vi.po`. Looks strings go through `tr()` plus `en.json`.
- Looks and feel: caramos-looks `docs/design-system.md`. No AI-looking UI.
- Branches:
  - caramos-looks: PR to main.
  - caramos-ota: commits on `tui-bien-in-caramos-ota` (#131 stays a draft).
  - App Center: PR to main, not released.

## Review Focus

1. Slow first login: the App Center (8 s) and Driver Check (12 s) start before GTK is up. The pid file must exist before GTK loads. Test: `test_pid_file_written_before_gtk`.
2. The close button while the quick analysis is not in yet: Driver Check's state must still be saved before exit. Test: `test_close_saves_driver_state_first`.
3. Lab computer (no Looks mark) with the first check due: Driver Check must still wait the 20 s for a welcome that is not up yet. Test: `test_first_check_waits_without_mark`.
4. A driver install running: Tiếp theo and close both wait, as today. Test: `test_next_disabled_while_installing`.
5. The welcome crashes, or another desktop: Driver Check's autostart opens its own window. Test: `test_first_check_opens_window_when_not_saved`.

---

### Task 1: caramos-looks: chooser as a page

**Files:**
- Modify: `look/firstrun.py`
- Test: `tests/test_looks.py`, the first-run section near line 3003

**Interfaces:**
- Produces:
  - `firstrun.ChooserPage(Gtk.Box)`, built as `ChooserPage(on_change: Callable[[], None] | None = None)`. Attributes `busy: bool` and `untouched: bool` (`want == on_screen`). Methods:
    - `finish(done: Callable[[], None]) -> None`: calls `done` at once when not busy. Otherwise it locks the cards, shows "Cửa sổ tự đóng khi đổi xong." and calls `done` after the change.
    - `forget() -> None`: unlinks `FIRST_RUN` and `FIRST_LOOK`, not `OPEN_MARK`.
  - `firstrun.Chooser(app)` is the same window as today, built around `ChooserPage`. It owns `OPEN_MARK` and the bottom bar (Để sau, Xong).

- [ ] Write a failing test `test_chooser_page_is_reusable` that checks the source. `class ChooserPage(Gtk.Box)` exists. `Chooser.__init__` builds a `ChooserPage`. `OPEN_MARK.write_text` appears only in `Chooser`. `ChooserPage.forget` does not touch `OPEN_MARK`.
- [ ] Run it and watch it FAIL.
- [ ] Move the cards, halves, status, `_run`, `_engine`, `_ran`, `_lock` and the closing rule into `ChooserPage`. `Chooser` keeps the size, title, header bar, bottom bar and `close-request`.
- [ ] Run the whole Looks suite: only the known `test_the_option_rows_are_drawn_as_before` may fail.
- [ ] Commit "Lần đăng nhập đầu: trang chọn kiểu dùng lại được", open the PR with a screenshot of the chooser unchanged, and gate-merge.

### Task 2: #131: sync Looks

- [ ] In `packages/caramos-ota`, run `PATH=/home/dungleviet/caramos-dev/venv-looks/bin:$PATH tools/sync-customize.sh <looks sha>`.
- [ ] Commit "[build] Tùy biến theo caramos-looks <sha>" and push.

### Task 3: #131: Driver Check pane

**Files:**
- Modify: `usr/share/caramos-ota/driver-check/caramos_driver_check/ui/window.py`
- Modify: `usr/share/caramos-ota/driver-check/caramos_driver_check/state.py`
- Modify: `usr/share/caramos-ota/driver-check/caramos_driver_check/app.py`
- Test: `tests/test_driver_check_state.py`, `tests/test_driver_check_restart.py` (whichever builds MainWindow), and a new `tests/test_welcome.py`

**Interfaces:**
- Produces:
  - `ui.window.CheckPane(HelpPages, Gtk.Box)`, built as `CheckPane(scanner, *, embedded: bool = False, on_first_analysis: Callable[[Report, Any], None] | None = None)`. It holds everything MainWindow does today except the window's title, size and `close-request`.
    - `busy: bool` and `toast(text)`.
    - Dialogs use `self.get_root()` as parent.
    - Embedded: the results page gets `on_close=None`. `show_help` and the report actions start `caramos-driver-check` instead of showing help pages.
    - `on_first_analysis` is called once, on the main loop, with the quick report and snapshot.
  - `MainWindow` = `Adw.ApplicationWindow` around `CheckPane(scanner)`. Its close-request is refused while `pane.busy`, as today.
  - `state.record(report, snapshot, path: Path | None = None) -> UserState` loads, remembers and saves, the same as `autostart()` does now. `autostart()` uses it.

- [ ] Write failing tests:
  - `test_record_saves_first_check`: after `record`, `load(path).first_check_done is True`.
  - `test_main_window_wraps_pane`: source check that MainWindow builds `CheckPane`.
- [ ] Watch them fail, implement, run `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests` from `packages/caramos-ota` (all OK), commit and push.

### Task 4: #131: Driver Check's autostart at the first check

**Files:**
- Modify: `usr/lib/python3/dist-packages/caramos_ota/look_chooser.py`
- Modify: `driver-check/.../app.py` `autostart()`
- Test: `tests/test_look_chooser.py`, and an autostart test in `tests/test_driver_check_state.py`

**Interfaces:**
- Produces: `look_chooser.wait(..., need_mark: bool = True)`. With `need_mark=False`, it waits up to `START_WAIT` for a welcome that is not up yet even without the mark.

- [ ] Write failing tests:
  - `test_first_check_waits_without_mark`: `need_mark=False`, no mark, no pid file. It sleeps until `START_WAIT`.
  - `test_first_check_quiet_when_welcome_saved`: the state is saved during the wait, so autostart returns 0 without opening a window.
  - `test_first_check_opens_window_when_not_saved`.
- [ ] `autostart()`: when `previous.first_check_done` is false and this is not a hotplug, call `look_chooser.wait(need_mark=False)` before saving. Then reload: saved means return 0. Otherwise continue as today. Remove the #131 "nothing missing" special case.
- [ ] Run the suite, commit and push.

### Task 5: #131: the welcome

**Files:**
- Create: `usr/lib/python3/dist-packages/caramos_ota/welcome.py`
- Modify: `usr/bin/caramos-customize`: when `--first-run` is in argv, `raise SystemExit(welcome.main(sys.argv))` before importing `customize`.
- Modify: `po/caramos-ota/vi.po`
- Test: `tests/test_welcome.py`

**Interfaces:**
- Produces:
  - `welcome.steps(*, driver_due: bool, look_wanted: bool, apps_follow: bool) -> list[str]`, a subset of `["machine", "look", "apps"]` in that order. It returns `[]` when neither machine nor look is due, since apps alone gets no welcome.
  - `welcome.driver_check_due(environ=None) -> bool`: Driver Check is installed (`/usr/share/caramos-ota/driver-check/caramos_driver_check` exists) and `state.load(state.state_path(environ)).first_check_done` is false.
  - `welcome.apps_follow(home: Path, *, flag=Path("/etc/caramos-app-center/first-run"), binary=Path("/usr/bin/caramos-app-center"), uid: int | None = None, cmdline=Path("/proc/cmdline")) -> bool`. It mirrors `caramos_app_center.firstrun.should_run()`: flag, no `~/.config/caramos-app-center/first-run-done`, uid ≥ 1000 (999 when `boot=casper` is in the cmdline), and binary present.
  - `welcome.main(argv) -> int`:
    - No steps: return 0.
    - `["look"]` or `["look", "apps"]`: hand over to Looks' `customize.App().run(argv)`, which is today's chooser.
    - Otherwise: write `OPEN_MARK` (the pid), then load GTK, then run `WelcomeWindow`.
  - `WelcomeWindow(Adw.ApplicationWindow)`:
    - `GLib.set_prgname("caramos-welcome")`, title "Chào mừng đến với CaramOS", size from `firstrun.chooser_size`.
    - Indicator, then a `Gtk.Stack` with the `CheckPane(embedded=True, on_first_analysis=save)` and the `ChooserPage`, then the bottom bar.
    - Tiếp theo is not sensitive until the first analysis is saved, or while `pane.busy`.
    - On the last step, Tiếp theo calls `page.finish(close)`.
    - Close request at any step: save the driver state (running the quick analysis in a thread when it is not in yet), write the App Center marker, call `page.forget()`, and unlink `OPEN_MARK`. Tiếp theo on the last step does not write the App Center marker.

- [ ] Write failing tests in `tests/test_welcome.py`:
  - `test_steps_table`: the spec's six cases.
  - `test_apps_follow_mirrors_app_center`.
  - `test_pid_file_written_before_gtk`: a source check that `OPEN_MARK.write_text` comes before `gi.require_version` in `main`.
  - `test_close_saves_driver_state_first`.
  - `test_close_marks_app_center_done`.
  - `test_next_disabled_while_installing`.
  - `test_welcome_builds_with_real_parts`: under Xvfb, if available, build `WelcomeWindow` with `DemoScanner("ok")` and the synced Looks; skip when there is no display.
- [ ] Watch them fail, implement, add the vi.po entries, run the suite (all OK), commit and push.

### Task 6: App Center: uncapped wait, second `should_run()`

**Files:**
- Modify: `usr/lib/python3/dist-packages/caramos_app_center/firstrun.py`
- Modify: `ui/app.py`
- Test: `tests/test_app_center_logic.py`

- [ ] Write failing tests:
  - `test_wait_has_no_cap_while_open`: the pid file is live past 15 min of fake clock and the wait keeps waiting.
  - `test_should_run_again_after_wait`: `main` calls `firstrun.should_run()` after `wait_for_look_chooser()`.
- [ ] Remove the `LOOK_WAIT` cap while `look_chooser_open()`, keeping `LOOK_START_WAIT`. In `app.py`, return when `should_run()` is false after the wait.
- [ ] Run `make test`, open the PR and gate-merge. No release.

### Task 7: VMs and the owner

- [ ] Build the #131 deb (CI artifact), install it on caram1.5.4n and caramxfce1.5.4c, make a new account, and log in.
- [ ] Check spec acceptance items 1, 3, 4, 5, 6, 8, 9 and 10 at 1280 × 800, 1366 × 768 and 1920 × 1080.
- [ ] Send the screenshots to the owner, and ask with the picker about Xfce GTK 4 top-left placement.
