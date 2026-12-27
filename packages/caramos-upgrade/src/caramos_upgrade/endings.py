"""What the real upgrade says from the way back on, and how it can end: the texts, and the file that tells a person about
it at the next login (RESULT). The look, the download and the trial run have theirs in texts.py.

    upgraded      this is CaramOS 2 now. `notes` has what the person should still know
    armed         everything is ready, and the next start upgrades
    disarmed      it was called off before that start
    half          the packages are not all there; the next start goes on, or asks (offline.py). `blocked` are the programs that
                  somebody installed after the cut and that are in the way
    changed       somebody changed the computer after the trial run, so nothing began
    damaged       a downloaded file is not whole any more, so nothing began
    weak          the battery is nearly empty and there is no power, so nothing began
    room          a disk has become too full, so nothing began (a line of the detail: folder, bytes needed, bytes free)
    interrupted   the power went before the first package was changed, so nothing began
    other-update  another program's update waits for the next start (its link is the detail)
    closed        the CaramOS site does not offer the upgrade to this computer now, or gave no answer
    no-way-back   there is no room for a way back, or none can be made (the detail says why)
    snapshot-failed   the way back could not be made
    problems      the look before the way back found something that stops (the problems of the report)
    other-offer   more packages or sources would go than the person has agreed to, so they are asked once more
    stopped       the person has stopped it
    busy          another program kept the packages for itself
    internal      an error of this program

RESULT is {"type": "result", "ok", "code", "detail", "notes", "time"}, readable for every account. After an upgrade it has
also `off`, the sources that were switched off, `grub_failed`, and what stages.upgrade() was told to keep. A note:

    grub-disk        GRUB could not be written on the disk of this computer: no later update of GRUB reaches it
    kernel NAME      the computer runs another kernel than the new one
    waiting NUMBER   so many updates wait that are not CaramOS's; the update program shows them
    ours NAMES       these packages of CaramOS wait, and could not be installed right away
    lists            the sources of the new release could not be read
    ota WORDS        `caramos-ota --check` ended with an error
    session NAMES    these accounts had a session that is gone, and get that of CaramOS
    saved PATH       this file of the person's was overwritten or is gone, and lies in aside.FOLDER as it was
    and every line of finish.look() that does not stop (LIGHT)
"""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from pathlib import Path

from caramos_convert.journal import STATE

from . import journal

RESULT = STATE / "upgraded.json"
# Until the way back is forgotten (decision D5).
DAYS = 30

WORDS = {
    "vi": {
        "armed": "Mọi thứ đã sẵn sàng. Bạn khởi động lại thì máy bắt đầu nâng lên CaramOS 2, và lúc đó không dùng máy được.\n"
                 "Bạn hãy lưu lại việc đang làm, và cắm sạc nếu đây là laptop.",
        "restart": "Khởi động lại bây giờ? [c/K] ",
        "take-back": "Bạn chưa muốn nâng nữa thì chạy: sudo caramos-upgrade --disarm",
        "disarmed": "Đã dừng. Máy vẫn như cũ, phần đã tải về được giữ lại cho lần sau.",
        "nothing-armed": "Không có lần nâng cấp nào đang chờ khởi động lại.",
        "too-late": "Máy đang nâng dở nên không bỏ ngang được. Bạn khởi động lại để máy làm tiếp.",
        "start": "Bắt đầu nâng máy lên CaramOS 2? [c/K] ",
        "stage-snapshot": "Đang tạo đường quay về CaramOS 1.7…",
        "stage-arm": "Đang xem lại máy lần cuối…",
        "stage-wait": "Máy đang cài phần mềm khác, chờ xong rồi làm tiếp…",
        "no-back": "Máy không có đường quay về nào.",
        "lost-files": "Máy còn thiếu vài file để nâng tiếp, mà kho phần mềm không còn những file đó nữa nên thử lại cũng không được. "
                      "Bạn về lại CaramOS 1.7 bằng lệnh: sudo caramos-upgrade --go-back",
        "lost-files-no-way": "Máy còn thiếu vài file để nâng tiếp, mà kho phần mềm không còn những file đó nữa nên thử lại cũng "
                             "không được. Bạn nhắn cho bọn mình nhé: https://caramos.vietnamlinuxfamily.net",
        "goes-on": "Máy đã bắt đầu nâng cấp rồi. Bạn khởi động lại để máy làm tiếp.",
    },
    "en": {
        "armed": "Everything is ready. When you restart, the computer starts upgrading to CaramOS 2, and you cannot use it "
                 "meanwhile.\nPlease save your work, and plug in the charger if this is a laptop.",
        "restart": "Restart now? [y/N] ",
        "take-back": "To call it off: sudo caramos-upgrade --disarm",
        "disarmed": "Stopped. The computer is as it was, and the download is kept for the next time.",
        "nothing-armed": "No upgrade is waiting for a restart.",
        "too-late": "The upgrade is under way and cannot be cancelled. Restart the computer, and it continues.",
        "start": "Start upgrading this computer to CaramOS 2? [y/N] ",
        "stage-snapshot": "Making a way back to CaramOS 1.7…",
        "stage-arm": "Looking at the computer one last time…",
        "stage-wait": "Other software is being installed. This continues once that is done…",
        "no-back": "There is no way back on this computer.",
        "lost-files": "Some files that the upgrade still needs are gone, and the repository no longer has them, so trying again "
                      "does not help. To go back to CaramOS 1.7: sudo caramos-upgrade --go-back",
        "lost-files-no-way": "Some files that the upgrade still needs are gone, and the repository no longer has them, so trying "
                             "again does not help. Please write to us: https://caramos.vietnamlinuxfamily.net",
        "goes-on": "The upgrade has begun already. Restart the computer, and it continues.",
    },
}
ENDS = {
    "vi": {
        "upgraded": "Máy đã lên CaramOS 2.",
        "half": "Máy chưa nâng cấp xong. Bạn khởi động lại để máy làm tiếp.",
        "changed": "Máy có thay đổi sau lần chạy thử, nên việc nâng cấp chưa bắt đầu. Bạn hãy chạy thử lại.",
        "damaged": "Có tệp đã tải về bị hỏng, nên việc nâng cấp chưa bắt đầu. Bạn làm lại thì máy tự tải lại tệp đó.",
        "weak": "Pin gần hết mà máy chưa cắm sạc, nên việc nâng cấp chưa bắt đầu. Bạn cắm sạc rồi làm lại nhé.",
        "room": "Ổ đĩa không còn đủ chỗ, nên việc nâng cấp chưa bắt đầu. Bạn dọn bớt rồi làm lại nhé.",
        "interrupted": "Máy mất điện trước khi kịp nâng cấp, nên chưa có gì thay đổi. Bạn có thể làm lại.",
        "other-update": "Máy đang chờ khởi động lại để cài một bản cập nhật khác. Bạn khởi động lại rồi làm tiếp nhé.",
        "closed": "CaramOS 2 được mở dần cho từng máy và chưa tới lượt máy này, hoặc máy chưa vào được trang của CaramOS. "
                  "Bạn xem lại mạng, hoặc để hôm khác thử lại nhé.",
        "no-way-back": "Máy không đủ chỗ để giữ một đường quay về CaramOS 1.7, nên chưa nâng cấp được. Bạn dọn bớt ổ đĩa, "
                       "hoặc bật Timeshift với một ổ khác, rồi làm lại.",
        "snapshot-failed": "Không tạo được đường quay về CaramOS 1.7, nên việc nâng cấp chưa bắt đầu.",
        "other-offer": "Phần mềm sẽ gỡ hoặc kho sẽ tắt đã khác lúc nãy. Bạn xem lại rồi quyết định nhé.",
        "stopped": "Đã dừng theo ý bạn. Máy vẫn như cũ, phần đã tải về được giữ lại.",
        "busy": "Máy đang cài phần mềm khác. Bạn đợi một lát rồi làm lại nhé.",
        "internal": "Chương trình nâng cấp gặp lỗi. Máy vẫn như cũ.",
    },
    "en": {
        "upgraded": "This computer is on CaramOS 2 now.",
        "half": "The upgrade is not finished. Restart the computer, and it continues.",
        "changed": "Something on this computer changed after the trial run, so the upgrade did not begin. Please run the trial again.",
        "damaged": "A downloaded file is damaged, so the upgrade did not begin. Start again, and it will be "
                   "downloaded again.",
        "weak": "The battery is almost empty and the charger is not plugged in, so the upgrade did not begin. Plug it in and "
                "start again.",
        "room": "The disk no longer has enough free space, so the upgrade did not begin. Free some space and start again.",
        "interrupted": "The power went off before the upgrade began, so nothing has changed. You can start again.",
        "other-update": "Another update is waiting for a restart. Restart the computer first, then start again.",
        "closed": "CaramOS 2 is being opened to a few computers at a time and it is not this one's turn yet, or the CaramOS site "
                  "could not be reached. Check the network, or try again another day.",
        "no-way-back": "There is not enough room to keep a way back to CaramOS 1.7, so this computer cannot be upgraded yet. "
                       "Free some space, or set up Timeshift with another drive, then start again.",
        "snapshot-failed": "The way back to CaramOS 1.7 could not be made, so the upgrade did not begin.",
        "other-offer": "What will be removed or switched off is no longer the same as before. Please look at it again.",
        "stopped": "Stopped as you asked. The computer is as it was, and the download is kept.",
        "busy": "Another program is installing software. Please wait a moment and start again.",
        "internal": "The upgrade program ran into an error. The computer is as it was.",
    },
}
# On the screen of the start-up. No letter with a hook above (ả, ể, ở…): Plymouth shows those as boxes.
BOOT = {
    "vi": {
        "looking": "CaramOS đang xem máy trước khi nâng cấp, đừng tắt máy.",
        "working": "Máy đang nâng lên CaramOS 2 ({percent}%), đừng tắt máy.",
        "done": "Xong. Máy sẽ tự tắt rồi bật lại một lần, sau đó vào CaramOS 2.",
        "unchanged": "Máy chưa nâng cấp, vẫn dùng như cũ. Máy sẽ tự tắt rồi bật lại.",
        "again": "Chưa xong. Máy sẽ tự tắt rồi bật lại, sau đó làm tiếp.",
        "ask": "Máy chưa nâng cấp xong. Nhấn 1: làm tiếp. Nhấn 2: quay về CaramOS 1.7.",
        "ask-again": "Máy chưa nâng cấp xong. Nhấn 1: làm tiếp.",
        "ask-back": "Máy chưa nâng cấp xong. Nhấn 2: quay về CaramOS 1.7.",
        "back": "Máy sẽ tự tắt rồi bật lại, sau đó quay về CaramOS 1.7.",
        "issue": "Máy chưa nâng cấp xong lên CaramOS 2. Hãy bật lại máy, rồi chọn làm tiếp hoặc quay về.\n"
                 "Nếu cần giúp: https://caramos.vietnamlinuxfamily.net",
        "issue-files": "Máy chưa nâng cấp xong lên CaramOS 2, vì vài file đã tải bị mất hoặc hỏng.\n"
                       "Bạn đăng nhập, nối mạng rồi chạy: sudo caramos-upgrade --go-on\n"
                       "Nếu cần giúp: https://caramos.vietnamlinuxfamily.net",
    },
    "en": {
        "looking": "CaramOS is checking the computer before the upgrade. Please leave it on.",
        "working": "This computer is being upgraded to CaramOS 2 ({percent}%). Please leave it on.",
        "done": "Done. The computer restarts once more, then CaramOS 2 starts.",
        "unchanged": "The upgrade did not begin and nothing has changed. The computer restarts now.",
        "again": "Not finished yet. The computer restarts, then the upgrade continues.",
        "ask": "The upgrade is not finished. Press 1 to continue. Press 2 to go back to CaramOS 1.7.",
        "ask-again": "The upgrade is not finished. Press 1 to continue.",
        "ask-back": "The upgrade is not finished. Press 2 to go back to CaramOS 1.7.",
        "back": "The computer restarts, then goes back to CaramOS 1.7.",
        "issue": "The upgrade to CaramOS 2 is not finished. Restart the computer, then choose to continue or to go "
                 "back.\nHelp: https://caramos.vietnamlinuxfamily.net",
        "issue-files": "The upgrade to CaramOS 2 is not finished: some of the downloaded files are missing or damaged.\n"
                       "Log in, connect to the network and run: sudo caramos-upgrade --go-on\n"
                       "Help: https://caramos.vietnamlinuxfamily.net",
    },
}


def word(lang: str, key: str) -> str:
    return WORDS[lang][key]


def result(code: str, detail: str = "", notes: Sequence[str] = (), **more: object) -> dict:
    return {"type": "result", "ok": code in ("upgraded", "armed"), "code": code, "detail": detail, "notes": list(notes),
            "time": round(time.time()), **more}


def way(found: object) -> dict:
    """An answer of wayback.exists() for a page: what kind, and until when. Root alone can ask it, so it goes into the result."""
    if found is None:
        return {"kind": "none"}
    return {"kind": found.kind, "days": DAYS, "until": found.made + DAYS * 86400}


def last(root: Path) -> dict:
    """The result that is there now, or nothing."""
    try:
        there = json.loads((root / RESULT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return there if isinstance(there, dict) else {}


def blocked(root: Path) -> list[str]:
    """The programs in the way of an upgrade that was cut (offline._in_the_way)."""
    names = last(root).get("blocked")
    return [name for name in names if isinstance(name, str)] if isinstance(names, list) else []


def keep(root: Path, told: dict) -> None:
    journal.keep(root / RESULT, told, root, "result", mode=0o755, readable=True)
