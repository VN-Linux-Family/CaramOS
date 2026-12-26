"""What the program would say to the window: every page, for the tests and for the pictures (render_window.py). The names are
those of real menus."""

from __future__ import annotations

from types import SimpleNamespace

from caramos_upgrade import messages
from caramos_upgrade.stages import Report


def called(vi: str, en: str, new: bool = False) -> dict:
    return {"vi": vi, "en": en, "new": new}


NAMES = {"gnome-calendar": called("Lịch", "Calendar", True), "gnome-terminal": called("Terminal", "Terminal", True),
         "file-roller": called("Trình quản lý kho nén", "Archive Manager", True),
         "gnome-system-monitor": called("Trình theo dõi hệ thống", "System Monitor", True),
         "baobab": called("Bộ phân tích sức chứa đĩa", "Disk Usage Analyzer"),
         "gnome-power-manager": called("Thống kê năng lượng", "Power Statistics"),
         "org.gnome.Calendar.desktop": called("Lịch", "Calendar", True),
         "org.gnome.baobab.desktop": called("Bộ phân tích sức chứa đĩa", "Disk Usage Analyzer"), "vlc": called("VLC", "VLC media player")}
REMOVED = ["gnome-calendar", "gnome-terminal", "file-roller", "gnome-system-monitor", "baobab", "gnome-power-manager", "libfoo1",
           "gir1.2-xapp-1.0", "python3-xapp"]
COPY = SimpleNamespace(kind="copy", needs_bytes=9_000_000_000, why="", made=1_800_408_000)
TIMESHIFT = SimpleNamespace(kind="timeshift", needs_bytes=9_000_000_000, why="", made=1_800_408_000)
NO_WAY = SimpleNamespace(kind="none", needs_bytes=9_000_000_000, free_bytes=4_000_000_000, why="no-room")
LOOKED = {"edition": "cinnamon", "installs": 366, "upgrades": 1807, "removals": REMOVED, "download": 2_330_000_000,
          "growth": 1_810_000_000}
NOTES = ["kept /etc/samba/smb.conf", "lost-app lan org.gnome.Calendar.desktop", "lost-app lan org.gnome.baobab.desktop",
         "lost-setting lan /org/x", "closed minh", "saved /etc/hosts.mine"]
REPLACED = [{"vi": "Lịch", "en": "Calendar"}, {"vi": "Terminal", "en": "Terminal"}]


def report(**values: object) -> Report:
    return Report(**{**LOOKED, **values})


OFFER = messages.offer(report(), NAMES, COPY)
PROBLEMS = [["held", "vlc", True], ["disk", "/ 21000000000 6500000000", True],
            ["dkms", "v4l2loopback/0.12.7", True], ["battery", "34", False], ["stays", "vlc", False]]
ARMED = messages.armed(report(numbers={"upgrade": 421}), NAMES, COPY)
# What the end of the upgrade keeps for the login.
TOLD = {"type": "result", "ok": True, "code": "upgraded", "detail": "", "notes": [], "replaced": REPLACED, "grub_failed": False,
        "off": ["https://download.docker.com/linux/ubuntu"]}
UPGRADED = messages.upgraded(TOLD, COPY)
OTHER = {**OFFER, "code": "other-offer", "different": {"removals": ["libfoo1", "vlc"], "off": ["https://download.docker.com/linux/ubuntu"]}}
OFFER_PROBLEMS = messages.offer(report(problems=PROBLEMS), NAMES, COPY)
START = "start"
# name, messages, and the button that is pressed after the first ("start") or after the last message.
PAGES: list[tuple[str, list[dict], str]] = [
    ("looking", [messages.looking()], ""),
    ("wait", [messages.wait()], ""),
    ("offer", [OFFER], ""),
    ("offer-xfce", [messages.offer(report(edition="xfce", removals=["baobab"]), NAMES, TIMESHIFT,
                                   ["https://download.docker.com/linux/ubuntu", "https://ppa.launchpadcontent.net/lan/tools/ubuntu"])], ""),
    ("offer-notes", [messages.offer(report(problems=PROBLEMS[3:]), NAMES, COPY)], ""),
    ("offer-problems", [OFFER_PROBLEMS], ""),
    # The teacher's computer of a lab with Veyon 4.11, which goes one computer at a time.
    ("offer-lab", [messages.offer(report(problems=[["veyon-lab", "", False]]), NAMES, COPY)], ""),
    # A pupil's computer of such a lab, which its administrator takes up.
    ("offer-pupil", [messages.offer(report(problems=[["veyon-pupil", "", False]]), NAMES, COPY)], ""),
    ("offer-no-way", [messages.offer(report(), NAMES, NO_WAY)], ""),
    ("offer-no-timeshift", [messages.offer(report(), NAMES, None)], ""),
    ("fetch", [OFFER, messages.progress("fetch", 812, 2330)], START),
    ("rehearse", [OFFER, messages.progress("rehearse", 41, 100)], START),
    ("rehearse-packages", [OFFER, {**messages.progress("rehearse", 41, 100), "packages": [412, 120, 1741]}], START),
    ("snapshot", [OFFER, messages.progress("snapshot", 63, 100)], START),
    ("wait-in-the-middle", [OFFER, messages.progress("wait", 72, 100)], START),
    ("armed", [ARMED], ""),
    ("armed-notes", [messages.armed(report(numbers={"upgrade": 421}, lines=NOTES), NAMES, COPY)], ""),
    ("armed-later", [ARMED], "restart-later"),
    ("rehearsal", [messages.failed(report(stage="rehearse", lines=["package vlc", "rewritten /etc/mine.conf",
                                                                    "account lan 5 settings are not what they were", *NOTES[:1]]), NAMES)], ""),
    ("fetch-offline", [messages.failed(report(stage="fetch", end=["fetch-offline", ""]), NAMES)], ""),
    ("fetch-failed", [messages.failed(report(stage="fetch", end=["fetch-failed", "E: Failed to fetch"]), NAMES)], ""),
    ("snapshot-failed", [messages.result("snapshot-failed", detail="rsync: No space left on device (28)")], ""),
    ("stopped", [messages.result("stopped")], ""),
    ("stopped-changed", [messages.result("stopped", changed=True)], ""),
    ("disarmed", [messages.result("disarmed")], ""),
    ("busy", [messages.result("busy")], ""),
    ("refused", [messages.result("handover")], ""),
    ("done", [messages.result("done")], ""),
    ("internal", [messages.result("internal", detail="ValueError: x")], ""),
    ("half", [messages.result("half", way={"kind": "copy"})], ""),
    ("half-stuck", [messages.result("half", by_itself=False, way={"kind": "copy"}, detail="dpkg: error processing package vlc")], ""),
    ("half-no-way", [messages.result("half", by_itself=False)], ""),
    ("half-blocked", [messages.result("half", by_itself=False, way={"kind": "copy"}, blocked=["vlc"], detail="apt\nit would take away vlc")], ""),
    ("lost-files", [messages.result("lost-files", way={"kind": "copy"})], ""),
    ("upgraded", [UPGRADED], ""),
    ("upgraded-grub", [{**UPGRADED, "off": [], "grub_failed": True}], ""),
    ("back", [UPGRADED], "back"),
    ("upgraded-notes", [{**UPGRADED, "off": [], "notes": ["kernel 6.8.0-155-generic", "waiting 12", "ota x", "session lan",
                                                        "saved /etc/hosts.mine", "saved /usr/lib/x/y"]}], ""),
    ("other-offer", [OTHER], ""),
    ("other-offer-unknown", [{**OFFER, "code": "other-offer"}], ""),
    *((code, [messages.result(code)], "") for code in ("damaged", "weak", "interrupted", "other-update", "closed", "no-way-back")),
    ("problems", [{**messages.result("problems"), "problems": OFFER_PROBLEMS["problems"], "names": NAMES}], ""),
    ("dpkg-broken", [messages.result("dpkg-broken", detail="dpkg-query: error: parsing file '/var/lib/dpkg/status'")], ""),
    ("gone", [messages.result("gone")], ""),
    ("room", [messages.result("room", detail="/ 9000000000 4000000000\n/boot 400000000 100000000")], ""),
    ("armed-login", [{**messages.result("armed"), "later": True}], ""),
    ("returned", [messages.result("returned", ok=True)], ""),
    ("return-failed", [messages.result("return-failed", detail="rsync error: some files could not be transferred (code 23)")], ""),
]
