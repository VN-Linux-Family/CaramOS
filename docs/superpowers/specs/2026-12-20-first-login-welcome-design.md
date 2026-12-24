# First login: Driver Check and the look in one window, then the App Center

Status: approved by the owner on 20/12/2026. They confirmed the flow ("driver check và looks chung cửa sổ xong
nhấn tiếp theo thì mở appcenter") and asked for this document to be handed to the CaramOs session ("viết thiết kế
xong giao qua phiên kia làm nha").
Ships with: CaramOS 1.6.0, together with #131 (CaramOS Looks in caramos-ota, branch `tui-bien-in-caramos-ota`,
read at fabc245) and the App Center release that goes with 1.6.0.

## Tóm tắt (tiếng Việt)

Lần đăng nhập đầu của một tài khoản mới đang bật 3 cửa sổ: chọn giao diện (Looks), chọn ứng dụng (App Center) và
Driver Check. Từ 1.6.0, hai cửa sổ đầu gộp thành một cửa sổ "Chào mừng đến với CaramOS" có hai bước: ① Máy của bạn
(Driver Check) và ② Giao diện (Looks). Bấm Tiếp theo ở bước ② thì cửa sổ đóng và App Center mở trang chọn app (bước
③). Không bao giờ có hai cửa sổ cùng lúc. Bước nào không cần thì không hiện; không bước nào cần thì không có cửa sổ.
Đóng cửa sổ giữa chừng là bỏ qua phần còn lại, cả ba app vẫn ở menu. Các lần đăng nhập sau giữ như cũ.

## Intent

At a new account's first login, on an installed computer and at every start of the live USB, three CaramOS windows
open within seconds of each other. The owner (20/12): "vừa mở máy là mở app center, driver check, looks nữa là 3 thứ
như vậy rất dở". What they want: Driver Check first, "Tiếp theo" on the same screen to choose the look, then "Tiếp
theo" goes to the App Center to choose apps.

The order matters. Windows and macOS looks download icon sets, themes and wallpapers, and the App Center installs from
the internet, so a missing Wi-Fi driver blocks both. Driver Check comes first so that problem is the first thing seen.

## How it works today (1.6.0 branch)

| Autostart entry | Delay | Shows when | Waits |
|---|---|---|---|
| `caramos-customize-first-run.desktop` → `caramos-customize --first-run` (Looks, `firstrun.Chooser`) | 2 s | `engine.first_run_wanted()`: the mark `~/.config/caramos/look/first-run` (from `/etc/skel`, or "invite" from migration `20261216100000_invite_to_new_look`), no look for every account (`system.json`), no look in use | nothing; writes its pid to `$XDG_RUNTIME_DIR/caramos-look-first-run` |
| `caramos-app-center-first-run.desktop` → `caramos-app-center --first-run` | 8 s | `caramos_app_center.firstrun.should_run()`: `/etc/caramos-app-center/first-run` (ISO overlay), no `~/.config/caramos-app-center/first-run-done`, uid ≥ 1000 (999 on the live USB) | `wait_for_look_chooser()`: while the pid file names a process whose command line has "customize", at most 15 min; at most 20 s for a mark with no chooser up yet |
| `caramos-driver-check.desktop` → `caramos-driver-check --autostart` | 12 s | the first check (`state.json` without `first_check_done`), also when everything works; later logins only for news | nothing missing: `caramos_ota.look_chooser.wait()` first; something missing: at once |

So a new account sees the chooser, then the App Center's picker and Driver Check together once it closes. A missing
driver puts Driver Check over the chooser at once. `97caramos-look-first-login` (Xsession) already puts CaramOS's look
on before the desktop starts, so the chooser opens with that look picked.

## Goals

1. At first login, one CaramOS window at a time, in the order: Máy của bạn → Giao diện → the App Center's picker.
2. Steps 1 and 2 in one window (the welcome) with Quay lại / Tiếp theo and a step indicator.
3. Step 3 is the App Center's own window, opening right after the welcome closes.
4. A step shows only when it has something to do. Nothing to do: no window.
5. The same on Cinnamon and Xfce, on an installed computer and on the live USB.

## Non-goals

- Later logins do not change: Driver Check still tells news, Looks and the App Center as today.
- The App Center's picker is not put inside the welcome. Its code updates on its own from GitHub Releases, so a page
  borrowed from it would break when the two versions differ. The owner accepted two windows in a row (20/12).
- Driver Check and CaramOS Looks as apps (menu, Control Center tile, right-click) do not change.
- Xfce opening GTK 4 windows in the top-left corner (xfwm4 smart placement) is not solved here. It is an open
  question to the owner (`placement_ratio`); the welcome is the first window a new Xfce user sees, so it is worth
  asking again.

## Anti-goals (failure even if it works)

- Two CaramOS windows at once at first login, in any case: missing driver, slow login, live USB, lab computer.
- A first login slower or heavier than today. No new resident process, no new autostart entry. One window replaces
  the chooser and Driver Check's first window.
- A missing network driver no longer being the first thing a new user sees.
- A step that cannot be left. Tiếp theo always works, except while a driver installs (Driver Check refuses to close
  then today too).

## The flow

```
┌ Chào mừng đến với CaramOS ─────────────────────────────────┐
│   ① Máy của bạn ─── ② Giao diện ─── ③ Ứng dụng             │
│                                                            │
│   (Driver Check's scan, then its results:                  │
│    Wi-Fi  Chạy tốt · Card màn hình  Thiếu driver  [Cài])   │
│                                                            │
│                                             [Tiếp theo]    │
└────────────────────────────────────────────────────────────┘
                         │ Tiếp theo
┌ Chào mừng đến với CaramOS ─────────────────────────────────┐
│   ✓ Máy của bạn ─── ② Giao diện ─── ③ Ứng dụng             │
│              Bạn quen dùng máy nào?                        │
│   [CaramOS] [CaramOS cổ điển] [Windows] [macOS]            │
│                    [Sáng | Tối]                            │
│                                 [Quay lại]  [Tiếp theo]    │
└────────────────────────────────────────────────────────────┘
                         │ Tiếp theo: the welcome closes
              App Center: its first-run picker, as today
```

## Which steps show

- **Step 1, Máy của bạn:** Driver Check is installed and its first check is due (`state.json`, from
  `state.state_path()`, has no `first_check_done`).
- **Step 2, Giao diện:** `engine.first_run_wanted()`, unchanged (it also covers the update's invitation).
- **Step 3, Ứng dụng:** the App Center's picker will follow: `/usr/bin/caramos-app-center` exists and the test of
  `caramos_app_center.firstrun.should_run()` holds (flag, marker, uid). The welcome repeats that test on the files,
  whose paths are the contract; it never starts the App Center. Step 3 only changes the indicator and the label of the
  last button.
- Neither step 1 nor step 2: `--first-run` exits at once, as it does today when there is nothing to ask.
- The welcome writes the pid file as soon as it knows it will show something, before GTK loads, so the App Center
  (8 s) and Driver Check (12 s) find it even on a slow first login. On a lab computer with a look for every account
  the Looks mark is already gone, so the pid file is their only sign.
- One step only: no indicator. Step 2 only: the window is today's chooser, with its title, the invitation's "CaramOS
  có giao diện mới" and its Để sau / Xong.

| Case | Steps |
|---|---|
| New account, installed from the ISO | 1, 2, then the App Center |
| Live USB | 1, 2, then the App Center |
| Account from before 1.6.0, invited by the update | 2 only (today's chooser) |
| New account on a lab computer with a look for every account | 1, then the App Center |
| New account, App Center first run not enabled or already done | 1, 2, button Xong |
| Nothing due | no window |

## Where the code goes (my call)

- **The welcome: caramos-ota (this repo).** It runs inside `caramos-customize --first-run`: `/usr/bin/caramos-customize`
  hands `--first-run` to it in the same process. The command line still has "customize" and the pid stays in
  `$XDG_RUNTIME_DIR/caramos-look-first-run`, so the App Center and Driver Check wait for the welcome as they wait for
  the chooser now. Both parts are in the caramos-ota package at run time (Looks synced to
  `usr/share/caramos-ota/customize` by `tools/sync-customize.sh`, Driver Check in `usr/share/caramos-ota/driver-check`),
  so the caramos-ota tests can run the welcome with the real parts. The module name and place are the builder's.
- **CaramOS Looks (caramos-looks PR, then sync):** `firstrun.Chooser` splits into a page widget (cards, Sáng/Tối,
  status line, the apply and download work, the "close when the change is done" rule) and a thin window around it.
  The page tells its owner whether it is busy and can be asked to finish and then call back. The thin window keeps
  Looks' own tests and screenshots working.
- **Driver Check (caramos-ota):** the controller in `ui/window.py` `MainWindow` (scan → results → install → done, the
  network watch, `busy`) moves into a widget that both `MainWindow` and the welcome use. In the welcome, the results
  page has no close button (Tiếp theo is the way on), and help and report actions open the Driver Check app
  (`caramos-driver-check`) instead of help pages inside the welcome.

## Step 1: Máy của bạn

- The same scan and pages as Driver Check's first window, also when everything works (state.py: "people trying
  CaramOS want to see that their hardware does").
- When the first analysis is in, it saves Driver Check's state the way `autostart()` does before opening its window
  (`user_state.remember`), so the autostart stays quiet. Tiếp theo waits for that save (the quick analysis, without
  the driver proposals, takes a second or two).
- Tiếp theo always works, except while a driver installs. A driver that needs a restart: the done page's Khởi động
  lại. After the restart the remaining steps come back (the Looks mark and the App Center marker are still there);
  step 1 does not.

## Step 2: Giao diện

- Today's chooser, same behaviour: a card applies at once, a download shows its progress, offline gives the partial
  look with its message.
- Tiếp theo while a look is still being applied: the window stays with "Cửa sổ tự đóng khi đổi xong" and closes when
  it is done (today's closing rule), so the App Center never opens while the desktop is changing.
- Quay lại goes to step 1 when nothing is being applied.

## Step 3: the App Center

- The welcome closes and removes its pid file. The App Center's autostart, waiting since 8 s, opens the picker. No
  new link between the two programs.
- App Center change, in the release that goes with 1.6.0:
  - no 15-minute cap while the pid file names a live caramos-customize (a driver install plus a look download can
    take longer); keep the 20 s wait for a welcome that is not up yet;
  - run `should_run()` again after waiting, because the welcome's close button marks the picker as done.
- An older App Center still gives up after 15 minutes and may open over a welcome left open longer, and it opens the
  picker even after the welcome's close button. Accepted.

## Closing the welcome

- The window's close button, at any step, ends the welcome. The Looks mark goes (as today). Driver Check's state is
  always saved before the window goes: if the first analysis is not in yet, the welcome finishes the quick one first,
  so Driver Check's autostart does not open its own window right after. The App Center's marker `~/.config/caramos-app-center/first-run-done` is written,
  the same file its Để sau writes, so nothing follows. All three stay in the menu.
- While a driver installs or a look is applied, the close button behaves as in today's windows (wait, or close when
  done).

## Driver Check's autostart at the first check

Replace the #131 rule (nothing missing: wait for the chooser; something missing: at once) with: when the first check
is due, wait for the welcome (same pid file and 20 s start wait), then read the state again. Saved by the welcome:
stay quiet. Not saved (no welcome, it crashed, another desktop): open its own window as today. The 20 s start wait
applies whenever the first check is due, not only while the Looks mark is there (a lab computer has none). Later
logins unchanged.

## Window and words

- One size for both steps: `firstrun.chooser_size()` (1120 × 620; 1440 × 780 on screens of at least 1600 × 1000).
- Title "Chào mừng đến với CaramOS"; with step 2 only, today's "CaramOS Looks".
- Indicator "1 Máy của bạn · 2 Giao diện · 3 Ứng dụng" (3 only when the App Center follows). The current step is
  marked, finished ones get a check mark, nothing in it is clickable.
- Bottom bar: Quay lại (step 2), Tiếp theo (main button). On the last step of the welcome: Tiếp theo when the App
  Center follows, else Xong.
- New strings through `tr()` and `en.json` (Looks) or `_()` (Driver Check), so English sessions work.
- Looks and feel: caramos-looks `docs/design-system.md` and `docs/acceptance.md`, and the owner's rules (no
  AI-looking UI, Vietnamese written first, a touch of CaramOS green and orange).
- The window's class comes from the program name `caramos-customize`, so the taskbar would show CaramOS Looks' icon
  and name. The builder decides how the welcome shows as itself.

## Acceptance

1. New account, Cinnamon and Xfce, installed: step 1, step 2, then the App Center, one window at a time.
   Screenshots at 1280 × 800, 1366 × 768 and 1920 × 1080.
2. Live USB of a 1.6.0 ISO: the same.
3. A missing driver (Driver Check's demo or VM recipes): step 1 shows it first, installing from step 1 works,
   Tiếp theo waits while it installs.
4. Account invited by the 1.6.0 update: today's chooser only.
5. Lab computer with a look for every account: step 1, then the App Center.
6. Close at step 1: nothing else opens at that login or the next (except Driver Check news).
7. Restart after a driver install in step 1: the next login shows step 2, then the App Center.
8. Nothing due: no window.
9. Driver Check's autostart never opens its own window after the welcome showed step 1, and still opens it when the
   welcome is missing.
10. Memory after the first login not above today's (MemTotal − MemAvailable, same VM, same moment).
11. Tests: the step table above; Driver Check's autostart (wait, quiet, fallback); the close button's markers; one
    test that builds the welcome with the real Driver Check and Looks modules in the caramos-ota tests; App Center
    tests for the uncapped wait and the second `should_run()`.

## Approaches considered

1. **Chosen:** steps 1 and 2 in one window, then the App Center's own window.
2. All three in one window with the App Center's picker inside: the App Center updates separately from GitHub, so the
   borrowed page breaks when versions differ, and it costs much more. The owner chose two windows in a row.
3. Three windows passing on to each other with Tiếp theo buttons: still three windows; the owner asked for the same
   screen.
4. Only reorder the waits: still three separate windows, no flow.

## Order of work (my call)

1. caramos-looks PR: the chooser as a page plus its thin window; then the sync into #131.
2. caramos-ota, in #131 itself: the welcome, Driver Check's widget and its autostart rule, `--first-run` in
   `/usr/bin/caramos-customize`. It needs CaramOS Looks in caramos-ota, which only #131 has, and PRs are never
   stacked on another PR.
3. App Center PR (uncapped wait, second `should_run()`), released with 1.6.0; CaramOS moves the submodule at 1.6.0.
4. Both editions in the VMs, screenshots at the three sizes, then the owner.

## Left to the builder

Module and file names, how the Driver Check widget is cut out of `MainWindow`, the indicator's exact look within the
design system, the welcome's taskbar identity, keyboard behaviour (Enter for Tiếp theo), and whether a step needs its
own Bỏ qua (default: no, Tiếp theo already skips).
