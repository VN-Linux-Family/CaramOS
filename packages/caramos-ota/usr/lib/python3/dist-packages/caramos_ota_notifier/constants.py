"""Desktop notifier constants."""

from caramos_ota.constants import EXIT_APT_BUSY, EXIT_LOCK, EXIT_PENDING, STATE_FILE

OTA_COMMAND = "/usr/bin/caramos-ota"
PKEXEC_COMMAND = "pkexec"
# GTK takes two clicks within 0.4 s for a double click: the password window comes after that.
DOUBLE_CLICK_SECONDS = 0.5
UPGRADE_TIMEOUT_SECONDS = 600
# The Update Center, opened by hand, runs the daily check first (pkexec, no password: polkit action
# net.vietnamlinuxfamily.caramos-ota.check). Up to 1.5.0 it only read the updater already installed, so a computer whose
# daily check kept failing was told it was up to date (CaramOS 1.3.3 computers, 2026-11).
CHECK_HELPER = "/usr/share/caramos-ota/check/caramos-ota-check-helper"
# After this long the window says that the computer is still installing, and goes on waiting for the end: a slow
# connection or the packages of a new release take longer (up to 1.7.0 it said the check had failed).
CHECK_TIMEOUT_SECONDS = 300

# How an update run ended (app.run_upgrade_stream).
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"   # pkexec: the password window was closed, or the account may not update the system
BUSY = "busy"             # another caramos-ota run holds the lock: another Update Center window, the daily check
# Another program holds APT's lock: Mint's Update Manager, the App Center, the system updates (ticket H-1272).
APT_BUSY = "apt-busy"
# The update ran, and part of it has to wait (a step whose turn has not come, a held package, a source turned off):
# caramos-ota ended with EXIT_PENDING. Nothing went wrong, so no failure page, no help button.
PENDING = "pending"
OPENED = "opened"         # the program of the upgrade came, and its window opened with the same password (upgrade_offer.get)
CHECKED = "checked"       # a check for new versions worked (app.run_check)
OFFLINE = "offline"       # a check could not reach the CaramOS update server
DISK_FULL = "disk-full"   # a check found no room on the drive for what it had to write
PKEXEC_REFUSED = (126, 127)
# pkexec found no password window to ask with: no polkit agent in this session (a desktop restarted from outside
# the session, a session whose agent died). Up to 1.5.4.12 the Update Center then said the account may not update.
NO_AGENT = "no-agent"
NO_AGENT_MARKERS = ("authentication agent",)
OTA_BUSY = EXIT_LOCK
APT_LOCKED = EXIT_APT_BUSY
UPDATE_PENDING = EXIT_PENDING
