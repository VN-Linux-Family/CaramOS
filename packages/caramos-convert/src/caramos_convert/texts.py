"""Every word that the window and the text form show, in Vietnamese and in English (design 4.6; plan-phase-3.md, Task 3).

The two languages are written each on its own, never translated from one another. A line of the offer is a list of runs
`(text, bold)`: the window escapes each run for Pango, so a package name is always text and never markup.

The codes are those of the plan's table: the refusals (Task 1) bring their words in `detail`, from support.sh; the
problems (Task 2), the question (Task 6) and the results (Tasks 4a, 4b, 5) have theirs here.
"""

from __future__ import annotations

import re
import shlex
import unicodedata
from collections.abc import Mapping, Sequence
from urllib.parse import quote, unquote

from . import series

LANGUAGES = ("vi", "en")
LOG = "/var/log/caramos-convert.log"
PURGE = "sudo apt purge caramos-convert"
INSTALL = "sudo apt install"
STATUS_COMMAND = "caramos-convert --status"

# support.sh says these, once, in Vietnamese and then English on the next line.
REFUSALS = ("arch", "caramos", "caramos-ota", "not-mint", "lmde", "mint-old", "mint-27", "mint-new", "mate", "edition")
STOPPING = ("live", "dpkg-broken", "held", "removes", "no-meta", "source-line", "offline", "source", "disk", "solver",
            "not-out-yet", "mint-target", "mint-mirror", "file-system", "home", "home-none")
NOT_STOPPING = ("foreign-source", "battery", "metered", "home-unseen", "home-untried", "wayland")
# The problems whose detail names the accounts that the rehearsal cannot try.
UNTRIED = ("home-unseen", "home-untried")
TIMESHIFT = ("ready", "off", "missing")
# Nothing is wrong with the computer, and there is nothing to do but wait. The others ask the person for something.
WAIT = "not-out-yet"
QUESTIONS = ("snapshot-failed",)
RESULTS = ("converted", "stopped", "fetch-failed", "undone", "half", "upgraded-only", "internal", "rehearsal")
STAGES = ("look", "ask", "fetch", "rehearse", "snapshot", "mint", "caramos", "finish")
# The person can stop in these: nothing of the computer has changed.
STOPPABLE = ("fetch", "rehearse")

# The disk is full: so say apt, dpkg and most programs in the words of the system, and a script's own `echo` in those of
# dash.
FULL = re.compile(r"No space left on device|: I/O error$|You don't have enough free space in ")
# The name of a package as dpkg writes it, with an architecture or without.
PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]*(:[a-z0-9-]+)?")

Run = tuple[str, bool]
Line = list[Run]


def language(env: Mapping[str, str]) -> str:
    """Vietnamese when the first of LC_ALL, LC_MESSAGES and LANG that is set begins with `vi`, else English."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = env.get(name, "")
        if value:
            return "vi" if value.startswith("vi") else "en"
    return "en"


# Words that do not depend on a code. Keys are the same in both languages (test_texts).
WORDS: dict[str, dict[str, str]] = {
    "vi": {
        "app": "Chuyển sang CaramOS",
        "switch-vi": "Tiếng Việt",
        "switch-en": "English",
        "looking": "Đang xem máy này…",
        "busy": "Máy đang cài phần mềm khác, chờ xong rồi làm tiếp.",
        "offer-title": "Chuyển máy này sang CaramOS",
        "offer-lead": "Linux Mint trên máy sẽ thành {name}. Bạn không phải cài lại máy.",
        "keeps-bold": "Vẫn giữ nguyên:",
        "keeps": " tài liệu, ảnh và mọi thứ trong thư mục của bạn; các ứng dụng đang có, kể cả Flatpak; "
                 "kho phần mềm bạn tự thêm.",
        "changes-bold": "Sẽ đổi:",
        "changes": " giao diện của mọi tài khoản trên máy (thanh tác vụ, menu, hình nền, phím tắt), bộ gõ tiếng Việt, "
                   "và cách máy nhận bản cập nhật. Cài đặt giao diện cũ được cất lại, sau này lấy ra được.",
        "trial-bold": "Chạy thử trước:",
        "trial": " tải xong, máy làm thử cả việc chuyển trên một bản sao, với {who}. Ổn thì máy tự chuyển "
                 "thật, không hỏi lại. Chưa ổn thì máy dừng ở đó và vẫn là Linux Mint như cũ.",
        "trial-all": "mọi tài khoản",
        "trial-some": "mọi tài khoản, trừ những tài khoản có tên ở mục “Bạn nên biết”",
        "im-bold": "Bộ gõ:",
        # Not "every account": one that also types another language keeps its own input method (Task 7).
        "im": " máy đang có {names}. Sau khi chuyển, các tài khoản gõ tiếng Việt bằng Lotus thay cho {it}. Tài khoản "
              "nào còn gõ tiếng khác, như tiếng Trung, thì vẫn giữ bộ gõ cũ. {names} vẫn nằm trong máy, và khi bạn "
              "lấy lại giao diện Mint thì bộ gõ cũ cũng trở lại.",
        "im-one": "nó",
        "im-many": "chúng",
        "and": " và ",
        "upgrade-bold": "Máy sẽ lên Linux Mint 22.3 trước,",
        "upgrade": " đúng các bước nâng cấp của Mint. Máy chủ tải phần mềm trở về mặc định của Mint.",
        "upgrade-removes": "Bản nâng cấp này gỡ: {names}.",
        "download-bold": "Cần tải",
        "download": " {download}, ",
        "space-bold": "cần trống",
        "space": " {space}. Xong thì máy cần khởi động lại.",
        "about": "khoảng {size}",
        "under-1mb": "dưới 1 MB",
        "snapshot": "Tạo bản sao lưu bằng Timeshift trước khi đổi",
        # Way 3 of data/cach-quay-lai.txt (Task 6): what comes back without a copy, and what does not.
        "no-timeshift": "Máy chưa bật sao lưu Timeshift. Không có bản sao lưu thì bạn vẫn đưa được cả máy về Linux "
                        "Mint, kèm giao diện và bộ gõ cũ. Riêng bộ gõ fcitx5 và vài gói khác do CaramOS dựng lại thì "
                        "vẫn ở trên máy cho tới khi Mint có bản mới hơn.",
        "no-timeshift-upgrade": "Máy cũng ở lại Linux Mint 22.3, không về lại Linux Mint {release} được.",
        "open-timeshift": "Mở Timeshift",
        "later-note": "Chọn “Để sau” thì máy không đổi gì. Muốn bỏ hẳn gói này: {command}",
        "later-note-terminal": "Trả lời k thì máy không đổi gì. Muốn bỏ hẳn gói này: {command}",
        "still-same-note": "Máy vẫn chưa đổi gì. Muốn bỏ hẳn gói này: {command}",
        "later": "Để sau",
        "start": "Bắt đầu",
        "close": "Đóng",
        "check": "Kiểm tra lại",
        "copy": "Chép",
        "copied": "Đã chép",
        "problems": "Cần xử lý trước khi chuyển",
        "wait": "Chưa chuyển được lúc này",
        "notes": "Bạn nên biết",
        "details": "Chi tiết",
        "progress-title": "Đang chuyển sang CaramOS",
        "progress-close": "Bạn đóng cửa sổ này cũng được, máy vẫn làm tiếp. Xong thì cửa sổ mở lại.",
        "ask-title": "Chưa tạo được bản sao lưu.",
        "ask-body": "Timeshift báo lỗi khi sao lưu. Bạn có thể làm tiếp mà không có bản sao lưu, hoặc dừng lại: "
                    "máy vẫn là Linux Mint như cũ.",
        "continue": "Làm tiếp không cần bản sao lưu",
        "stop": "Dừng lại",
        "converted-body": "Bạn lưu việc đang làm rồi khởi động lại để bắt đầu dùng. Mỗi tài khoản nhận giao diện mới "
                          "ở lần đăng nhập đầu tiên sau đó.",
        # Not "the next update brings them": apt installs only what a new version recommends for the first time.
        "left-out": "Riêng {names} chưa cài được, lúc nào cần thì bạn mở terminal và chạy:",
        "restart": "Khởi động lại",
        "restart-later": "Để lát nữa",
        "save-way-back": "Lưu cách quay lại",
        "later-restart-first": "Bạn nhớ khởi động lại trước đã nhé. Chỉ đăng xuất rồi đăng nhập lại thì chưa có "
                               "giao diện CaramOS.",
        "way-back-file": "Cách quay lại Linux Mint",
        "way-back-saved": "Đã lưu vào {path}. Nếu sau này bạn khôi phục bản sao lưu Timeshift, bản trong "
                          "/var/lib/caramos sẽ mất, còn bản này vẫn ở trong thư mục của bạn.",
        "way-back-failed": "Chưa lưu được: {reason}",
        "not-converted": "Chưa chuyển được, máy vẫn là Linux Mint như cũ.",
        "half-body": "Máy vẫn dùng được. Bạn bấm Thử lại, hoặc khởi động lại, máy sẽ tự làm nốt.",
        "half-body-terminal": "Máy vẫn dùng được. Bạn chạy lại sudo caramos-convert, hoặc khởi động lại, máy sẽ tự "
                              "làm nốt.",
        "half-stuck": "Máy vẫn dùng được, nhưng khởi động lại mấy lần rồi vẫn chưa làm nốt được. Bạn nối mạng, xem ổ đĩa "
                      "còn chỗ không, rồi bấm Thử lại.",
        "half-stuck-terminal": "Máy vẫn dùng được, nhưng khởi động lại mấy lần rồi vẫn chưa làm nốt được. Bạn nối mạng, "
                               "xem ổ đĩa còn chỗ không, rồi chạy lại sudo caramos-convert.",
        "full": "Ổ đĩa hết chỗ giữa chừng nên việc chuyển phải dừng lại. Bạn xóa bớt tệp không cần, đổ thùng rác, rồi "
                "bấm Thử lại.",
        "full-terminal": "Ổ đĩa hết chỗ giữa chừng nên việc chuyển phải dừng lại. Bạn xóa bớt tệp không cần, đổ thùng rác, rồi "
                         "chạy lại sudo caramos-convert.",
        "full-half": "Máy vẫn dùng được.",
        "full-by-itself": "Có chỗ rồi thì khởi động lại, máy cũng tự làm nốt.",
        "retry": "Thử lại",
        "log-at": "Nhật ký nằm ở {path}.",
        # The text form and the second start.
        "working": "Máy đang chuyển sang CaramOS. Xong thì màn hình sẽ báo.",
        "open-elsewhere": "Chương trình này đang mở ở chỗ khác rồi. Bạn làm tiếp ở đó nhé.",
        "again": "bấm Kiểm tra lại",
        "again-terminal": "chạy lại sudo caramos-convert",
        "again-open": "mở lại Chuyển sang CaramOS trong menu",
        "goes-on": "Lần chuyển trước còn dở, giờ máy làm nốt.",
        "terminal-go-on": "Mất kết nối cũng không sao, máy vẫn làm tiếp. Xem tới đâu: {command}\n"
                          "Khi nào máy không còn lệnh này nữa là đã chuyển xong, bạn khởi động lại máy nhé.",
        "login-note": "Máy đã chuyển xong sang CaramOS. Bạn khởi động lại máy để bắt đầu dùng: sudo reboot",
        "ask-snapshot": "Tạo bản sao lưu bằng Timeshift trước khi đổi? [C/k] ",
        "ask-start": "Bắt đầu chuyển máy sang CaramOS? [c/K] ",
        "ask-continue": "Làm tiếp không cần bản sao lưu? [c/K] ",
        "said-later": "Máy không đổi gì.",
        "no-start": "Máy chưa chuyển được. Xử lý những điều trên rồi chạy lại sudo caramos-convert.",
        "no-start-wait": "Bạn không phải sửa gì trên máy. Lúc thử lại, bạn chạy sudo caramos-convert.",
        "can-convert": "Máy này chuyển sang CaramOS được.",
        "nothing-yet": "Máy chưa bắt đầu chuyển sang CaramOS.",
        "progress-line": "{stage}: {percent}%",
        "new-offer": "Máy vừa thay đổi so với lúc hỏi, nên chưa bắt đầu. Bạn chạy lại sudo caramos-convert để xem lại.",
        "new-offer-window": "Máy vừa thay đổi so với lúc bạn đồng ý, nên chưa bắt đầu. Những gì khác đi nằm trong phần "
                            "Chi tiết.",
        "change-can-try": "Tài khoản {name} không còn nằm trong số chưa chạy thử trước được.",
        "change-add": "Giờ cần cài thêm {name}.",
        "change-drop": "Giờ không cần cài {name} nữa.",
        "need-root": "Cần quyền quản trị: chạy lại bằng sudo caramos-convert.",
        "answer-again": "Bạn gõ c (có) hoặc k (không) rồi nhấn Enter.",
    },
    "en": {
        "app": "Convert to CaramOS",
        "switch-vi": "Tiếng Việt",
        "switch-en": "English",
        "looking": "Looking at this computer…",
        "busy": "Other software is being installed. This continues once that is done.",
        "offer-title": "Turn this computer into CaramOS",
        "offer-lead": "The Linux Mint on this computer becomes {name}, without a reinstall.",
        "keeps-bold": "Stays as it is:",
        "keeps": " your documents, photos and everything else in your home folder; the apps you have, Flatpaks "
                 "too; software sources you added yourself.",
        "changes-bold": "Changes:",
        "changes": " the look of every account here (taskbar, menu, wallpaper, keyboard shortcuts), Vietnamese typing, "
                   "and the way updates arrive. The old look settings are put aside, so you can bring them back.",
        "trial-bold": "A trial run comes first:",
        "trial": " once everything is downloaded, the whole change is tried on a copy, for {who}. If all is "
                 "well, the real one starts automatically. If not, it ends there and you keep Linux Mint as it is.",
        "trial-all": "every account",
        "trial-some": "every account except those named under “Good to know”",
        "im-bold": "Typing:",
        "im": " this computer has {names}. After the change, Vietnamese is typed with Lotus instead. An account that "
              "also types another language, such as Chinese, keeps the input method it has. Nothing of {names} is "
              "removed, and the old way of typing comes back if you restore the Mint look.",
        "im-one": "",
        "im-many": "",
        "and": " and ",
        "upgrade-bold": "First this computer moves up to Linux Mint 22.3,",
        "upgrade": " with the steps of Mint's own upgrade. Software downloads go back to Mint's default server.",
        "upgrade-removes": "The upgrade removes {names}.",
        "download-bold": "Download:",
        "download": " {download}. ",
        "space-bold": "Free space needed:",
        "space": " {space}. A restart finishes it.",
        "about": "about {size}",
        "under-1mb": "under 1 MB",
        "snapshot": "Make a Timeshift backup first",
        "no-timeshift": "Timeshift backups are not set up here. Without a snapshot you can still take the whole "
                        "computer back to Linux Mint, with its old look and input method. Only fcitx5 and a few other "
                        "packages that CaramOS rebuilt stay installed until Mint publishes newer versions.",
        "no-timeshift-upgrade": "The computer also stays on Linux Mint 22.3 and cannot return to {release}.",
        "open-timeshift": "Open Timeshift",
        "later-note": "“Later” changes nothing. To remove this package for good: {command}",
        "later-note-terminal": "Answer n to leave the computer as it is. To remove this package for good: {command}",
        "still-same-note": "Nothing has changed so far. To remove this package for good: {command}",
        "later": "Later",
        "start": "Start",
        "close": "Close",
        "check": "Check again",
        "copy": "Copy",
        "copied": "Copied",
        "problems": "To fix before the change",
        "wait": "Not possible right now",
        "notes": "Good to know",
        "details": "Details",
        "progress-title": "Converting to CaramOS",
        "progress-close": "You can close this window; the work continues, and the window comes back when it is done.",
        "ask-title": "The backup could not be made.",
        "ask-body": "Timeshift reported an error. You can continue without a backup, or stop here and keep Linux Mint "
                    "as it is.",
        "continue": "Continue without a backup",
        "stop": "Stop",
        "converted-body": "Save your work, then restart to start using it. Each account gets the new look the first time "
                          "it logs in after that.",
        "left-out": "Everything is in place except {names}. To add what is missing later, open a terminal and run:",
        "restart": "Restart",
        "restart-later": "Not now",
        "save-way-back": "Save how to go back",
        "later-restart-first": "Please restart first. Logging out and in again is not enough for the CaramOS look.",
        "way-back-file": "Going back to Linux Mint",
        "way-back-saved": "Saved as {path}. If you ever restore the Timeshift backup, the copy in /var/lib/caramos "
                          "goes away, and this one stays in your home folder.",
        "way-back-failed": "Could not save it: {reason}",
        "not-converted": "Nothing was converted; this is still the same Linux Mint.",
        "half-body": "The computer still works. Press Try again, or restart, and it finishes on its own.",
        "half-body-terminal": "The computer still works. Run sudo caramos-convert again, or restart, and it finishes "
                              "on its own.",
        "half-stuck": "The computer still works, but several restarts could not finish the job. Connect to the "
                      "internet, check that the disk has room, then press Try again.",
        "half-stuck-terminal": "The computer still works, but several restarts could not finish the job. Connect to "
                               "the internet, check that the disk has room, then run sudo caramos-convert again.",
        "full": "The disk filled up, so the work had to stop. Delete files you do not need, empty the Trash, then "
                "press Try again.",
        "full-terminal": "The disk filled up, so the work had to stop. Delete files you do not need, empty the Trash, "
                         "then run sudo caramos-convert again.",
        "full-half": "The computer still works.",
        "full-by-itself": "Once there is room, a restart finishes the job too.",
        "retry": "Try again",
        "log-at": "The log is in {path}.",
        "working": "This computer is being converted to CaramOS. The screen tells you when it is done.",
        "open-elsewhere": "This program is already open somewhere else. Please carry on there.",
        "again": "press Check again",
        "again-terminal": "run sudo caramos-convert again",
        "again-open": "open Convert to CaramOS from the menu again",
        "goes-on": "An earlier conversion was not finished. It continues now.",
        "terminal-go-on": "If the connection drops, the conversion continues. To see how far it has got: {command}\n"
                          "Once that command is gone, the computer has been converted: restart it.",
        "login-note": "This computer has been converted to CaramOS. Restart it to start using it: sudo reboot",
        "ask-snapshot": "Make a Timeshift backup before the change? [Y/n] ",
        "ask-start": "Convert this computer to CaramOS now? [y/N] ",
        "ask-continue": "Continue without a backup? [y/N] ",
        "said-later": "Nothing was changed.",
        "no-start": "This computer cannot be converted yet. Fix the points above, then run sudo caramos-convert again.",
        "no-start-wait": "There is nothing to fix on this computer. To try again, run sudo caramos-convert.",
        "can-convert": "This computer can be converted to CaramOS.",
        "nothing-yet": "No conversion to CaramOS has started on this computer.",
        "progress-line": "{stage}: {percent}%",
        "new-offer": "The computer changed since the question, so nothing started. Run sudo caramos-convert again to "
                     "see the new offer.",
        "new-offer-window": "Something on this computer changed after you said yes, so the conversion did not start. "
                            "Details shows what is different.",
        "change-can-try": "The account {name} is no longer among those that cannot be tried first.",
        "change-add": "{name} would now be installed as well.",
        "change-drop": "{name} is no longer needed.",
        "need-root": "This needs an administrator: run sudo caramos-convert.",
        "answer-again": "Please type y (yes) or n (no), then press Enter.",
    },
}

STAGE_WORDS = {
    "vi": {
        "look": "Đang xem máy này",
        "ask": "Đang chờ bạn trả lời",
        "fetch": "Đang tải phần mềm",
        "rehearse": "Đang chạy thử trên một bản sao, máy của bạn chưa bị đổi gì",
        "snapshot": "Đang tạo bản sao lưu Timeshift",
        "mint": "Đang nâng cấp lên Linux Mint 22.3",
        "caramos": "Đang cài CaramOS",
        "finish": "Đang hoàn tất",
    },
    "en": {
        "look": "Looking at this computer",
        "ask": "Waiting for an answer",
        "fetch": "Downloading",
        "rehearse": "Trying everything on a copy first; your computer is still unchanged",
        "snapshot": "Making the Timeshift backup",
        "mint": "Upgrading to Linux Mint 22.3",
        "caramos": "Installing CaramOS",
        "finish": "Finishing",
    },
}

# The problems: one sentence each, with what `detail` holds (Task 2's report). `{names}` is the names joined for a
# sentence, `{detail}` the detail as it is. Where a command helps, it is in COMMANDS.
PROBLEMS = {
    "vi": {
        "live": "Máy đang chạy từ USB hay đĩa cài. Bạn cài Linux Mint vào máy rồi mới chuyển được.",
        "dpkg-broken": "Lần cài phần mềm trước còn dở: {names}. Bạn chạy dòng lệnh dưới đây rồi {again}.",
        "held": "Mấy phần mềm này đang bị giữ ở bản hiện tại, nên chưa đổi được: {names}.",
        "removes": "Chuyển sang CaramOS lúc này sẽ phải gỡ phần mềm đang có trên máy ({names}), nên chưa chuyển.",
        "no-meta": "Máy thiếu bộ phần mềm gốc của Linux Mint ({names}), mà cài lại thì phải gỡ phần mềm khác.",
        "source-line": "Dòng {line} của {file} thêm kho của CaramOS hay của Lotus. Bạn xóa dòng đó, hoặc thêm dấu # ở "
                       "đầu dòng, rồi {again}.",
        "offline": "Máy chưa vào được mạng nên chưa tải được gì. Bạn kết nối mạng rồi {again}.",
        "source": "Chưa đọc được kho phần mềm {detail}. Có thể máy chủ đang bận, mạng đang chập chờn, "
                  "hoặc giờ trên máy bị sai. Bạn đợi vài phút rồi {again}.",
        "disk": "Ổ chứa {folder} chỉ còn trống {free}, mà cần ít nhất {needed}. Bạn dọn bớt rồi {again}.",
        "solver": "Chưa tính được cách cài CaramOS lên máy này. Lời báo của apt nằm trong phần Chi tiết.",
        "not-out-yet": "CaramOS đang ra bản mới, máy chưa bị thay đổi gì. Bạn thử lại sau khoảng một giờ, có lúc phải đợi vài "
                       "tiếng. Sang hôm sau vẫn chưa được thì bạn nhắn cho CaramOS ở trang caramos.vietnamlinuxfamily.net.",
        "mint-target": "Mint đã có bản mới hơn 22.3, CaramOS 1.7 chưa chuyển được máy lên bản đó.",
        "mint-mirror": "Kho phần mềm mà máy đang dùng chưa có Linux Mint 22.3. Bạn mở Nguồn phần mềm, chọn kho khác rồi "
                       "{again}.",
        "file-system": "Thư mục {folder} đang nằm trên phân vùng {kind}, CaramOS chưa chuyển được máy như vậy. Máy vẫn "
                       "nguyên như cũ, chưa có gì bị đổi. Bạn chuyển {folder} sang phân vùng ext4 rồi {again}.",
        "foreign-source": "Kho {detail} mà bạn tự thêm đang không đọc được. Kho này vẫn để nguyên, việc chuyển "
                          "không cần đến nó.",
        "battery": "Pin còn {detail}%. Bạn cắm sạc trước khi bắt đầu thì hơn.",
        "metered": "Máy đang dùng mạng tính tiền theo dung lượng, mà việc chuyển phải tải khá nhiều.",
        "wayland": "Tài khoản {names} đang dùng phiên Wayland. Ở phiên này CaramOS chưa đổi được giao diện và bộ gõ. "
                   "Chuyển xong, ở màn hình đăng nhập, bạn chọn phiên không có chữ Wayland rồi hãy đăng nhập.",
        # Task 15: the lead; a line for each account follows (HOME).
        "home": "Có tài khoản trên máy chưa chuyển được:",
        "home-unseen": "Chưa xem được thư mục riêng của {names}, vì thư mục được mã hóa hoặc chỉ mở ra khi chủ tài "
                       "khoản đăng nhập, nên máy không chạy thử trước cho các tài khoản này được. Bạn đồng ý thì máy vẫn "
                       "chuyển, và kiểm các tài khoản này ở lần đăng nhập đầu tiên sau đó. Nếu khi ấy có gì vướng, "
                       "CaramOS để nguyên cài đặt của tài khoản.",
        "home-untried": "Thư mục riêng của {names} nằm trên ổ mạng, hoặc trên một ổ chưa gắn hay bản chạy thử không "
                        "dùng được, nên máy không chạy thử trước cho các tài khoản này được. Bạn đồng ý thì máy "
                        "vẫn chuyển, và kiểm các tài khoản này ở lần đăng nhập đầu tiên sau đó. Nếu khi ấy có gì "
                        "vướng, CaramOS để nguyên cài đặt của tài khoản.",
        # The reasons and the way out follow (NOBODY).
        "home-none": "Máy chưa chuyển được, vì không có tài khoản nào chạy thử trước được. CaramOS chỉ chuyển khi đã thử "
                     "ổn với ít nhất một tài khoản.",
    },
    "en": {
        "live": "This computer runs from a USB stick or a disc. Install Linux Mint first, then convert it.",
        "dpkg-broken": "An earlier install did not finish: {names}. Run the line below, then {again}.",
        "held": "These packages are held at their version, so they cannot change: {names}.",
        "removes": "Converting now would remove software you have: {names}. So it does not start.",
        "no-meta": "Linux Mint's base set ({names}) is missing, and putting it back would remove other software.",
        "source-line": "Line {line} of {file} adds CaramOS's or Lotus's repository. Delete that line, or put a # in "
                       "front of it, then {again}.",
        "offline": "There is no network, so nothing can be downloaded. Connect, then {again}.",
        "source": "The repository {detail} could not be read. Its server may be busy, the network "
                  "unsteady, or the clock of this computer wrong. Wait a few minutes, then {again}.",
        "disk": "The drive of {folder} has {free} free, and at least {needed} is needed. Make room, then "
                "{again}.",
        "solver": "apt found no way to install CaramOS here. Its own words are under Details.",
        "not-out-yet": "A new version of CaramOS is on its way out, and nothing on this computer has changed. Try again in "
                       "about an hour; now and then it takes a few hours. If it still does not work tomorrow, write to "
                       "CaramOS through caramos.vietnamlinuxfamily.net.",
        "mint-target": "Mint has a release newer than 22.3, and CaramOS 1.7 cannot take a computer there yet.",
        "mint-mirror": "The mirror this computer downloads from does not have Linux Mint 22.3 yet. Choose another mirror "
                       "in Software Sources, then {again}.",
        "file-system": "{folder} is on a {kind} partition, and CaramOS cannot convert such a computer. Nothing has been "
                       "changed. Move {folder} to an ext4 partition, then {again}.",
        "foreign-source": "The repository {detail}, which you added, cannot be read. It is left as it is; the "
                          "conversion does not need it.",
        "battery": "The battery is at {detail}%. Please plug in the charger before you start.",
        "metered": "This network is metered, and the conversion downloads quite a lot.",
        "wayland": "These accounts log in to a Wayland session: {names}. CaramOS cannot set up its look and Vietnamese "
                   "typing there yet. After the conversion, pick the session without “Wayland” in its name on the login "
                   "screen before logging in.",
        "home": "Some accounts on this computer cannot be converted yet:",
        "home-unseen": "These accounts cannot be tried first: {names}. Their home folders are encrypted, or mounted only "
                       "while their owner is logged in. If you say yes, the computer is converted all the same, and they "
                       "are checked at their first login after that. If something is in the way then, their settings stay "
                       "as they are.",
        "home-untried": "These accounts cannot be tried first: {names}. Their home folders are on a network drive, or on "
                        "a drive that is not mounted or that the trial copy cannot use. If you say yes, the computer "
                        "is converted all the same, and they are checked at their first login after that. If something "
                        "is in the way then, their settings stay as they are.",
        "home-none": "This computer cannot be converted yet, because none of its accounts can be tried first. CaramOS only "
                     "goes ahead once the trial went well for at least one account.",
    },
}

# UNTRIED with one account: these take the place of the sentences for several.
ONE_ACCOUNT = {
    "vi": {code: PROBLEMS["vi"][code].replace("các tài khoản này", "tài khoản này") for code in UNTRIED},
    "en": {
        "home-unseen": "The account {names} cannot be tried first. Its home folder is encrypted, or mounted only while "
                       "its owner is logged in. If you say yes, the computer is converted all the same, and the account "
                       "is checked at its first login after that. If something is in the way then, its settings stay as "
                       "they are.",
        "home-untried": "The account {names} cannot be tried first. Its home folder is on a network drive, or on a drive "
                        "that is not mounted or that the trial copy cannot use. If you say yes, the computer is "
                        "converted all the same, and the account is checked at its first login after that. If something "
                        "is in the way then, its settings stay as they are.",
    },
}

# What follows `home-none`: why, for the accounts of each kind, and what to do. An account that only has to be opened is
# the easier way out; else COMMANDS has the line that makes a new one.
NOBODY = {
    "vi": {
        "closed": "Thư mục riêng của {names} được mã hóa hoặc chỉ mở ra khi chủ tài khoản đăng nhập.",
        "drive": "Thư mục riêng của {names} nằm trên ổ mạng, hoặc trên một ổ mà bản chạy thử không dùng được.",
        "log-in": "Bạn nhờ {names} đăng nhập vào máy, cứ để nguyên phiên đó rồi {again}.",
        "add": "Bạn tạo thêm một tài khoản có thư mục riêng ngay trên ổ của máy này bằng dòng lệnh dưới đây rồi {again}. "
               "Chuyển xong thì xóa tài khoản đó đi cũng được.",
        "or": " hoặc ",
    },
    "en": {
        "closed": "Encrypted, or mounted only while the owner is logged in: the home folder of {names}.",
        "drive": "On a network drive, or on another drive that the trial copy cannot use: the home folder of {names}.",
        "log-in": "Have {names} log in, leave that session open, then {again}.",
        "add": "Add an account with its home folder on this computer's own disk, with the line below, then {again}. You can "
               "delete that account after the conversion.",
        "or": " or ",
    },
}

# What homes.py found in an account, one line each under the lead of `home`. `{path}` ends with / for a folder.
HOME = {
    "vi": {
        "foreign-owner": "{user}: thư mục riêng {path} lại thuộc về tài khoản khác. Bạn trả thư mục lại cho {user} "
                         "rồi {again}.",
        "not-a-folder": "{user}: {path} không phải là thư mục. Bạn sửa lại rồi {again}.",
        "read-only": "{user}: thư mục riêng {path} nằm trên ổ chỉ đọc. Bạn gắn lại ổ cho ghi được rồi {again}.",
        "link-out": "{user}: {path} là liên kết trỏ ra ngoài thư mục riêng của tài khoản. Bạn chép phần đó vào hẳn "
                    "trong thư mục riêng, thay cho liên kết, rồi {again}.",
        "locked": "{user}: tệp {path} đang bị khóa. Mở khóa tệp này rồi {again}.",
        "locked-folder": "{user}: thư mục {path} đang bị khóa. Mở khóa thư mục này rồi {again}.",
        "locked-inside": "{user}: trong thư mục {path} có tệp đang bị khóa. Mở khóa các tệp đó rồi {again}.",
        "not-writable": "{user}: tài khoản không ghi được vào thư mục {path}. Bạn trả quyền ghi cho tài khoản rồi "
                        "{again}.",
        "not-a-real-folder": "{user}: {path} phải là thư mục thật, không phải liên kết hay tệp. Bạn đổi lại rồi "
                             "{again}.",
        "no-room": "{user}: ổ chứa thư mục riêng không còn đủ chỗ để cất cài đặt cũ. Bạn dọn bớt rồi {again}.",
        "quota": "{user}: tài khoản đã dùng gần hết phần dung lượng được cấp, không đủ chỗ cất cài đặt cũ. Bạn dọn "
                 "bớt hoặc nới hạn mức rồi {again}.",
        "unreadable": "{user}: không đọc được {path}. Bạn xem lại ổ đĩa rồi {again}.",
    },
    "en": {
        "foreign-owner": "{user}: the home folder {path} belongs to another account. Give it back to {user}, then "
                         "{again}.",
        "not-a-folder": "{user}: {path} is not a folder. Set it right, then {again}.",
        "read-only": "{user}: the home folder {path} is on a drive mounted read-only. Mount it writable, then {again}.",
        "link-out": "{user}: {path} is a link to a place outside the home folder. Move what it points to into the "
                    "home folder in place of the link, then {again}.",
        "locked": "{user}: the file {path} is locked against changes. Unlock it, then {again}.",
        "locked-folder": "{user}: the folder {path} is locked against changes. Unlock it, then {again}.",
        "locked-inside": "{user}: some files in the folder {path} are locked against changes. Unlock them, then "
                         "{again}.",
        "not-writable": "{user}: the account cannot write in {path}. Give it write access, then {again}.",
        "not-a-real-folder": "{user}: {path} has to be a real folder, not a link or a file. Change that, then {again}.",
        "no-room": "{user}: the drive of the home folder has no room left to keep the old settings. Make room, then "
                   "{again}.",
        "quota": "{user}: the account has used up almost all of its disk quota, so its old settings cannot be kept. "
                 "Make room or raise the quota, then {again}.",
        "unreadable": "{user}: {path} cannot be read. Check the drive, then {again}.",
    },
}

# The same codes when `detail` says something else than usual.
CLOCK, UNNAMED, UNREADABLE = "offline-clock", "dpkg-broken-unnamed", "dpkg-broken-unreadable"
VARIANTS = {
    "vi": {
        CLOCK: "Ngày giờ trên máy đang bị chậm nên chưa đọc được kho phần mềm. Bạn chỉnh lại ngày giờ rồi {again}.",
        UNNAMED: "Lần cài phần mềm trước còn dở. Bạn chạy dòng lệnh dưới đây rồi {again}.",
        UNREADABLE: "Danh sách phần mềm của máy đang bị lỗi, dpkg không đọc được. Lời báo của dpkg nằm trong phần Chi "
                    "tiết.",
    },
    "en": {
        CLOCK: "The date and time of this computer are behind, so the software repositories cannot be read. Set them "
               "right, then {again}.",
        UNNAMED: "An earlier install did not finish. Run the line below, then {again}.",
        UNREADABLE: "The list of installed software is damaged and dpkg cannot read it. Its own words are under Details.",
    },
}

COMMANDS = {
    "dpkg-broken": "sudo dpkg --configure -a && sudo apt --fix-broken install",
    "held": "sudo apt-mark unhold {detail}",
    "home-none": "sudo adduser --home /srv/chay-thu chay-thu",
}
# The characters of a path or a name that stay as they are in the detail of `home`.
HOME_SAFE = "/~._-+@,"


# In the detail of `home`: what is locked in a tree is too much to be named (homes.FEW); the command unlocks the tree.
MANY = "*"


def _quote(text: str) -> str:
    return quote(text, safe=HOME_SAFE, errors="surrogateescape")


def home_detail(findings: Sequence[tuple]) -> str:
    """The detail of `home`: `<user>:<code>:<path>` for each (user, code, path[, inside, many]) of homes.Finding, one
    space between them, so that the engine's difference of two offers (one line for each problem) holds it. What is
    locked inside a tree follows as `:<path>` for each, or `:*` for many. Every part is quoted (`%20`, `%3A`)."""
    entries = []
    for user, code, path, *rest in findings:
        inside, many = (tuple(rest[0]) if rest else ()), (bool(rest[1]) if len(rest) > 1 else False)
        parts = [_quote(user), code, _quote(path or ""), *(MANY,) * many, *(_quote(item) for item in inside)]
        entries.append(":".join(parts))
    return " ".join(entries)


def _home_entries(detail: str) -> list[tuple[str, str, str, tuple[str, ...], bool]]:
    found = []
    for entry in detail.split():
        user, code, path, *rest = [*entry.split(":"), "", ""][:3] if entry.count(":") < 2 else entry.split(":")
        many = MANY in rest
        inside = tuple(unquote(item, errors="surrogateescape") for item in rest if item and item != MANY)
        found.append((unquote(user, errors="surrogateescape"), code, unquote(path, errors="surrogateescape"), inside,
                      many))
    return found


def home_entries(detail: str) -> list[tuple[str, str, str]]:
    """(user, code, path) of each entry of home_detail; the path is empty for the home as a whole."""
    return [entry[:3] for entry in _home_entries(detail)]


def printable(text: str) -> str:
    """A path or a name that an account chose, made safe for one line of the log or the window: a line break, an
    escape, a mark that turns the writing around, or a byte that is no UTF-8 is written as `\\n`, `\\x1b`, `\\u202e`,
    `\\xff`. Nothing of it can make a line of its own."""
    return "".join(char if char.isprintable() else _escaped(char) for char in text)


def _escaped(char: str) -> str:
    if char in "\n\t\r":
        return {"\n": "\\n", "\t": "\\t", "\r": "\\r"}[char]
    if "\udc80" <= char <= "\udcff":
        return f"\\x{ord(char) - 0xdc00:02x}"
    if ord(char) < 0x100:
        return f"\\x{ord(char):02x}"
    return f"\\u{ord(char):04x}" if ord(char) < 0x10000 else f"\\U{ord(char):08x}"


def _shell(path: str) -> str:
    """A path as one word of bash, on one line: $'...' with escapes when it holds something that is not printable."""
    if path.isprintable():
        return shlex.quote(path)
    return "$'" + "".join("\\" + char if char in "\\'" else char if char.isprintable() else _escaped(char)
                          for char in path) + "'"


def untried(offer: Mapping) -> list[str]:
    """The accounts that the offer says cannot be tried."""
    return [name for item in offer.get("problems") or () if item.get("code") in UNTRIED
            for name in str(item.get("detail", "")).split()]


def _nobody(lang: str, detail: str, again: str) -> tuple[str, str]:
    """No account can be tried: why, and what helps."""
    words, names = NOBODY[lang], {"closed": [], "drive": []}
    for entry in detail.split():
        kind, _, name = entry.partition(":")
        names.get(kind, names["drive"]).append(name)
    said = [PROBLEMS[lang]["home-none"]]
    said += [words[kind].format(names=joined(lang, some)) for kind, some in names.items() if some]
    if names["closed"]:
        return " ".join([*said, words["log-in"].format(names=words["or"].join(names["closed"]), again=again)]), ""
    return " ".join([*said, words["add"].format(again=again)]), COMMANDS["home-none"]


def _home(lang: str, detail: str, again: str) -> tuple[str, str]:
    """The lead, a line for each finding, the findings of one account together, and the command that unlocks what is
    locked: never more than the look named. -R only for a tree with more locks in it than homes.FEW; a folder that is
    locked itself is unlocked without -R, also when it is the home."""
    lines, plain, trees = [PROBLEMS[lang]["home"]], [], []
    entries = _home_entries(detail)
    order: dict[str, int] = {}
    for entry in entries:
        order.setdefault(entry[0], len(order))
    for user, code, path, inside, many in sorted(entries, key=lambda entry: order[entry[0]]):
        key = "locked-folder" if code == "locked" and path.endswith("/") else code
        if code == "locked" and (inside or many) and [path.rstrip("/")] != [item.rstrip("/") for item in inside]:
            key = "locked-inside"
        shown_user, shown_path = printable(user), printable(path)
        if key not in HOME[lang]:
            lines.append(f"{shown_user}: {printable(code)} {shown_path}".rstrip())
            continue
        lines.append(HOME[lang][key].format(user=shown_user, path=shown_path, again=again))
        if code == "locked" and path:
            if many:
                trees.append(path.rstrip("/") or "/")
            else:
                plain += [item.rstrip("/") or "/" for item in inside or (path,)]
    commands = [f"sudo chattr {flags}-i -a " + " ".join(_shell(item) for item in dict.fromkeys(paths))
                for flags, paths in (("", plain), ("-R ", trees)) if paths]
    return "\n".join(lines), " && ".join(commands)

RESULT_WORDS = {
    "vi": {
        "converted": ("Máy đã là CaramOS", ""),
        "stopped": ("Máy vẫn là Linux Mint như cũ.", ""),
        "fetch-failed": ("Chưa tải đủ, máy vẫn là Linux Mint như cũ.", "Phần đã tải được giữ lại."),
        "undone": ("Chưa chuyển được, máy vẫn là Linux Mint.",
                   "Các nguồn phần mềm của bạn đã trở về chỗ cũ. Vài phần mềm vừa cài thêm có thể vẫn còn trên máy, "
                   "bạn xem tên ở phần Chi tiết."),
        "half": ("Chưa chuyển xong", ""),
        "upgraded-only": ("Máy đã lên Linux Mint 22.3 nhưng chưa chuyển sang CaramOS.", ""),
        "internal": ("Chương trình gặp lỗi, máy vẫn là Linux Mint như cũ.", ""),
        "rehearsal": ("Chạy thử chưa ổn, máy vẫn là Linux Mint như cũ.", ""),
    },
    "en": {
        "converted": ("This computer is CaramOS now", ""),
        "stopped": ("Nothing changed; this is still the same Linux Mint.", ""),
        "fetch-failed": ("The download did not finish; this is still the same Linux Mint.",
                         "What was downloaded is kept."),
        "undone": ("The computer was not converted; it is still Linux Mint.",
                   "Your software sources are back where they were. Some of the software that was just installed may "
                   "still be here; Details has the names."),
        "half": ("The conversion is not finished", ""),
        "upgraded-only": ("This computer is on Linux Mint 22.3 now, but not on CaramOS yet.", ""),
        "internal": ("The program ran into an error; this is still the same Linux Mint.", ""),
        "rehearsal": ("The trial run found a problem; this is still the same Linux Mint.", ""),
    },
}

# What a rehearsal has found (rehearse.py): the first word of a line, then a name, then a path or the program's own words,
# which are under "Chi tiết".
REHEARSAL = {
    "vi": {
        "package": "Phần mềm {name} cài không xong.",
        "account": "Tài khoản {name} chưa đổi được giao diện và bộ gõ.",
        "way-back": "Tài khoản {name} đổi được, nhưng chưa trả lại được giao diện Mint.",
        "untried": "Lúc này máy không xem được thư mục riêng của {name} nên không chạy thử cho tài khoản này được.",
        "place": "Việc chuyển sẽ động vào {rest} của tài khoản {name}.",
        "system": "Việc chuyển sẽ làm mất hoặc đổi {name}, một tệp không thuộc phần mềm nào.",
        "copy": "Máy chưa tạo được bản sao để chạy thử.",
        "room": "Ổ đĩa gần hết chỗ giữa lúc chạy thử.",
        "changed": "Phần mềm hoặc tài khoản trên máy cứ thay đổi trong lúc chạy thử. Bạn chờ các việc cài đặt khác xong đã.",
        "step": "Việc cài CaramOS dừng giữa chừng.",
        "more": "Còn {count} điều nữa nằm trong phần Chi tiết.",
        "then": "Xử lý xong, bạn {again}.",
    },
    "en": {
        "package": "The package {name} does not install.",
        "account": "The account {name} cannot get the new look and input method.",
        "way-back": "The account {name} can be converted, but not brought back to the Mint look.",
        "untried": "The account {name} could not be tried: its home folder cannot be looked into now.",
        "place": "The conversion would touch {rest}, which belongs to the account {name}.",
        "system": "The conversion would lose or change {name}, a file that no package owns.",
        "copy": "The copy for the trial run could not be made.",
        "room": "The disk was nearly full during the trial run.",
        "changed": "Software or accounts on this computer kept changing during the trial run. Let other installations finish first.",
        "step": "The installation of CaramOS stopped halfway.",
        "more": "Details has {count} more.",
        "then": "Once that is settled, {again}.",
    },
}
# So many of them have a place on the page.
FINDINGS = 3


# The answers to a question in a terminal, whatever the language of the computer (I3 of the review).
YES = ("có", "co", "c", "y", "yes", "ok")
NO = ("không", "khong", "k", "n", "no")


def answer(text: str) -> bool | None:
    """True for a yes, False for a no, None for anything else, the empty answer included (it takes the default)."""
    text = unicodedata.normalize("NFC", text.strip().lower())
    if text in YES:
        return True
    if text in NO:
        return False
    return None


def word(lang: str, key: str, **values: str) -> str:
    return WORDS[lang][key].format(**values) if values else WORDS[lang][key]


def stage(lang: str, name: str) -> str:
    """The stage in words; an unknown one as it is."""
    return STAGE_WORDS[lang].get(name, name)


def size(lang: str, count: int) -> str:
    """Bytes as people read them: `khoảng 850 MB`, `khoảng 2,9 GB` (apt counts in units of 1000)."""
    if count < 1_000_000:
        return word(lang, "under-1mb")
    if count < 1_000_000_000:
        megabytes = round(count / 1_000_000)
        if megabytes >= 100:
            megabytes = round(megabytes, -1)
        number = f"{megabytes} MB"
    else:
        gigabytes = f"{count / 1_000_000_000:.1f}"
        number = (gigabytes.replace(".", ",") if lang == "vi" else gigabytes) + " GB"
    return word(lang, "about", size=number)


def plain_size(lang: str, count: int) -> str:
    """Bytes without "about": `2,9 GB`."""
    if count < 1_000_000_000:
        return f"{max(1, round(count / 1_000_000))} MB"
    gigabytes = f"{count / 1_000_000_000:.1f}"
    return (gigabytes.replace(".", ",") if lang == "vi" else gigabytes) + " GB"


def joined(lang: str, names: Sequence[str]) -> str:
    """`a`, `a và b`, `a, b và c`."""
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + word(lang, "and") + names[-1]


def _variant(code: str, detail: str) -> str:
    """The key of VARIANTS that fits better than the code, or an empty string (Task 2's report)."""
    if code == "offline" and detail == "clock":
        return CLOCK
    if code == "dpkg-broken":
        if detail == "dpkg":
            return UNNAMED
        if not all(PACKAGE.fullmatch(name) for name in detail.split()):
            return UNREADABLE
    return ""


def problem(lang: str, code: str, detail: str, *, terminal: bool = False, again: str = "") -> tuple[str, str]:
    """(sentence, command to copy or "") of one problem; an unknown code gives its detail. `terminal`: nobody can press
    a button there. `again`: the key of what to do instead of pressing "Kiểm tra lại", on a page without it."""
    if code not in PROBLEMS[lang]:
        return (detail or code, "")
    if code == "home":
        return _home(lang, detail, word(lang, again or ("again-terminal" if terminal else "again")))
    if code == "home-none":
        return _nobody(lang, detail, word(lang, again or ("again-terminal" if terminal else "again")))
    if code in UNTRIED:
        names = detail.split()
        return ((ONE_ACCOUNT if len(names) == 1 else PROBLEMS)[lang][code].format(names=joined(lang, names)), "")
    if code == "wayland":
        return PROBLEMS[lang][code].format(names=joined(lang, detail.split())), ""
    variant = _variant(code, detail)
    sentence = VARIANTS[lang][variant] if variant else PROBLEMS[lang][code]
    names = ", ".join(detail.split())
    values = {"names": names, "detail": detail, "file": detail, "line": "", "folder": "", "free": "", "needed": "", "kind": "",
              "again": word(lang, again or ("again-terminal" if terminal else "again"))}
    if code == "source-line":
        file, _, line = detail.rpartition(":")
        values.update(file=file or detail, line=line)
    elif code == "disk":
        parts = detail.split()
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            values.update(folder=parts[0], needed=plain_size(lang, int(parts[1])), free=plain_size(lang, int(parts[2])))
        else:
            values.update(folder=detail)
    elif code == "file-system":
        folder, _, kind = detail.partition(" ")
        values.update(folder=folder, kind=kind)
    command = "" if variant == UNREADABLE else COMMANDS.get(code, "").format(detail=detail)
    return (sentence.format(**values), command)


def problem_details(code: str, detail: str) -> str:
    """What goes under "Chi tiết" of a problem: the words of apt or dpkg."""
    return detail if code in ("solver", WAIT) or _variant(code, detail) == UNREADABLE else ""


def refusal(lang: str, detail: str) -> str:
    """The words of support.sh for this language: its first line is Vietnamese, the second English."""
    lines = [line for line in detail.splitlines() if line.strip()]
    if len(lines) >= 2:
        return lines[0] if lang == "vi" else lines[1]
    return detail.strip()


def result(lang: str, code: str, detail: str = "", *, by_itself: bool = True, terminal: bool = False,
           changed: bool = False) -> tuple[str, str]:
    """(title, body) of a result page. A refusal shows support.sh's words; `internal` the place of the log. `by_itself`:
    a start of the computer still tries to finish a conversion that is `half`. `changed`: a `stopped` of the engine
    because the offer is no more the one that somebody said yes to; its detail is the difference (changes())."""
    if code in REFUSALS:
        return (word(lang, "not-converted"), refusal(lang, detail))
    if code in PROBLEMS[lang]:
        return (word(lang, "not-converted"), problem(lang, code, detail, terminal=terminal)[0])
    title, body = RESULT_WORDS[lang].get(code, (word(lang, "not-converted"), ""))
    if code == "half":
        body = word(lang, ("half-body" if by_itself else "half-stuck") + ("-terminal" if terminal else ""))
    elif code == "converted":
        body = word(lang, "converted-body")
    elif code == "internal":
        body = word(lang, "log-at", path=LOG)
    elif code == "rehearsal":
        body = rehearsal(lang, detail, terminal=terminal)
    elif code == "stopped" and changed:
        body = word(lang, "new-offer" if terminal else "new-offer-window")
    if code in ("half", "undone", "upgraded-only", "fetch-failed") and any(map(FULL.search, detail.splitlines())):
        if code == "half":
            body = word(lang, "full-half") + (" " + word(lang, "full-by-itself") if by_itself else "")
        body = f"{word(lang, 'full-terminal' if terminal else 'full')} {body}".strip()
    return (title, body)


def rehearsal(lang: str, detail: str, *, terminal: bool = False) -> str:
    """What the rehearsal has found, in sentences: each once, and the first few."""
    found = []
    for line in detail.splitlines():
        kind, _, rest = line.partition(" ")
        name, _, more = rest.partition(" ")
        form = REHEARSAL[lang].get(kind) if kind not in ("more", "then") else None
        # A path may have a space in it, and is all that such a line has.
        found.append(form.format(name=rest if kind == "system" else name, rest=more) if form else line)
    found = list(dict.fromkeys(found))
    said = found[:FINDINGS]
    if len(found) > FINDINGS:
        said.append(REHEARSAL[lang]["more"].format(count=len(found) - FINDINGS))
    said.append(REHEARSAL[lang]["then"].format(again=word(lang, "again-terminal" if terminal else "again")))
    return " ".join(said)


def left_out(lang: str, message: Mapping) -> tuple[str, str]:
    """The sentence of a `converted` about the recommended apps that could not be installed, and the command that belongs
    below it. Two empty strings when there are none."""
    names = [str(name) for name in message.get("left_out") or ()]
    return (word(lang, "left-out", names=joined(lang, names)), " ".join([INSTALL, *names])) if names else ("", "")


def changes(lang: str, detail: str, *, terminal: bool = False) -> list[str]:
    """The difference of a changed offer in sentences. The engine (Task 4b, `_difference`) writes one line for each:
    `<problem>` or `<problem>: <detail>` for a problem that stops now, `can-try: <name>` for an account that is no
    longer among the untried ones (its drive is back, its owner logged in, or the account is gone), `+ <name>` and `- <name>` for the packages, and
    `removes: <name>`, which reads as the problem `removes`. A line of another kind stays as it is."""
    lines = []
    for line in detail.splitlines():
        line = line.strip()
        code, sep, rest = line.partition(": ")
        if line in PROBLEMS[lang]:
            code, rest = line, ""
        if code in PROBLEMS[lang] and (sep or not rest):
            # A result page has no "Kiểm tra lại".
            sentence, command = problem(lang, code, rest, terminal=terminal, again="" if terminal else "again-open")
            lines += [sentence] + ([f"    {command}"] if command else [])
        elif code == "can-try":
            lines.append(word(lang, "change-can-try", name=rest))
        elif line.startswith("+ "):
            lines.append(word(lang, "change-add", name=line[2:]))
        elif line.startswith("- "):
            lines.append(word(lang, "change-drop", name=line[2:]))
        elif line:
            lines.append(line)
    return lines


def result_details(code: str, detail: str, *, lang: str = "en", changed: bool = False, terminal: bool = False) -> str:
    """What goes under "Chi tiết": the detail of a result that does not show it as its reason, last 40 lines; the
    difference of a changed offer in words."""
    if code == "stopped" and changed:
        return "\n".join(changes(lang, detail, terminal=terminal))
    if code in STOPPING:
        return problem_details(code, detail)
    if code in REFUSALS or code in NOT_STOPPING or not detail.strip():
        return ""
    if code == "rehearsal":  # `room` and `changed` have no more than their sentence
        return "\n".join(line for line in detail.splitlines() if line not in REHEARSAL[lang])
    return "\n".join(detail.splitlines()[-40:])


def offer_lines(lang: str, offer: Mapping) -> list[Line]:
    """The paragraphs of the offer page between the lead and the Timeshift row."""
    lines: list[Line] = [
        [(word(lang, "keeps-bold"), True), (word(lang, "keeps"), False)],
        [(word(lang, "changes-bold"), True), (word(lang, "changes"), False)],
    ]
    methods = [str(name) for name in offer.get("input_methods") or ()]
    if methods:
        names = joined(lang, methods)
        it = word(lang, "im-many" if len(methods) > 1 else "im-one")
        lines.append([(word(lang, "im-bold"), True), (word(lang, "im", names=names, it=it), False)])
    if offer.get("upgrade_first"):
        lines.append([(word(lang, "upgrade-bold"), True), (word(lang, "upgrade"), False)])
        removes = [str(name) for name in offer.get("removes") or ()]
        if removes:
            lines.append([(word(lang, "upgrade-removes", names=", ".join(removes)), False)])
    download, space = int(offer.get("download_bytes") or 0), int(offer.get("disk_bytes") or 0)
    # Both are 0 when a problem came before anybody could work them out.
    if download or space or not stops(offer):
        lines.append([
            (word(lang, "download-bold"), True),
            (word(lang, "download", download=size(lang, download)), False),
            (word(lang, "space-bold"), True),
            (word(lang, "space", space=size(lang, space)), False),
        ])
    if not stops(offer):
        who = word(lang, "trial-some" if untried(offer) else "trial-all")
        lines.append([(word(lang, "trial-bold"), True), (word(lang, "trial", who=who), False)])
    return lines


def offer_problems(lang: str, offer: Mapping, *, terminal: bool = False) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    """(stopping, not stopping) problems of an offer: (sentence, command, details) each."""
    stopping, notes = [], []
    for item in offer.get("problems") or ():
        code, detail = str(item.get("code", "")), str(item.get("detail", ""))
        sentence, command = problem(lang, code, detail, terminal=terminal)
        (stopping if item.get("stops") else notes).append((sentence, command, problem_details(code, detail)))
    return stopping, notes


def no_timeshift(lang: str, offer: Mapping) -> str:
    """The Timeshift row without a copy: what comes back without one, and that a computer below 22.3 stays on 22.3."""
    text = word(lang, "no-timeshift")
    if offer.get("upgrade_first"):
        text += " " + word(lang, "no-timeshift-upgrade", release=str(offer.get("release") or ""))
    return text


def lead(lang: str, offer: Mapping) -> str:
    """What the computer becomes: a Mint 22 and a Mint 27 do not get the same CaramOS."""
    return word(lang, "offer-lead", name=series.of(str(offer.get("release") or "")).name)


def stops(offer: Mapping) -> bool:
    return any(item.get("stops") for item in offer.get("problems") or ())


def only_waits(offer: Mapping) -> bool:
    """Whether a release that is halfway out is all that stops this offer."""
    stopping = {item.get("code") for item in offer.get("problems") or () if item.get("stops")}
    return stopping == {WAIT}


def flat(line: Line) -> str:
    return "".join(text for text, _ in line)
