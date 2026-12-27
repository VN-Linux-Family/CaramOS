"""What the window of caramos-upgrade says, in Vietnamese and in English, each written on its own and the Vietnamese first.
The window (window.py) is that of caramos-convert, which asks this module instead of its own texts. What the look and the
trial run have found is in texts.py, for the window and the terminal alike.

Nothing here needs GTK. The messages are those of messages.py."""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from caramos_convert import texts as convert_texts
from caramos_convert.texts import joined, language, printable, size  # noqa: F401 - the window asks this module for the language

from . import endings, texts
from .finding import LOST_BY, Finding
from .rehearse import NOTES as TRIAL_NOTES

LANGUAGES = convert_texts.LANGUAGES
REFUSALS = tuple(texts.REFUSALS["vi"])
# While one of these runs, nothing on the computer has changed yet.
STOPPABLE = ("fetch", "rehearse", "snapshot", "wait")
LOG = "/var/log/caramos-upgrade.log"
# The bullet of a list in a label.
DOT = "•  "
# More names than these make no sentence.
FEW = 4

Line = convert_texts.Line
# A sentence, a command to copy or "", and what belongs under "Chi tiết" or "".
Said = tuple[str, str, str]

WORDS = {
    "vi": {
        "app": "Lên CaramOS 2",
        "switch-vi": "Tiếng Việt",
        "switch-en": "English",
        "looking": "Đang xem máy này…",
        "busy": "Máy đang cài phần mềm khác, chờ xong rồi làm tiếp.",
        "offer-title": "Lên CaramOS 2",
        "offer-lead": "Bạn không phải cài lại máy. Tài liệu, ảnh, mật khẩu và mọi thứ trong thư mục của bạn vẫn giữ nguyên.",
        "new-bold": "Có gì mới",
        "new-1": "Máy được cập nhật tới tháng 4/2031. CaramOS 1.7 chỉ được tới tháng 4/2029.",
        "new-2": "Nhận nhiều thiết bị đời mới hơn, nhờ nhân Linux mới (phần lõi của hệ thống).",
        "new-3": "{desktop} và các ứng dụng có sẵn đều lên bản mới.",
        "replaced-bold": "Có ứng dụng mới thay:",
        "replaced": " {names}. Tên trong menu vẫn vậy.",
        "leaves-bold": "Sẽ không còn:",
        "leaves": " {names}. Cần lại thì bạn tìm trong App Center.",
        "off-bold": "Kho phần mềm sẽ tắt:",
        "off": " {names}, vì chưa có bản mới. Khi nào kho có thì bạn bật lại trong Nguồn phần mềm.",
        "download-bold": "Dung lượng:",
        "download": " cần tải {download}. Nâng xong, hệ thống chiếm thêm {growth}.",
        "no-growth": " cần tải {download}. Nâng xong, hệ thống không chiếm thêm chỗ.",
        "time-bold": "Thời gian:",
        "time": " tải xong, máy chạy thử trên một bản sao, lúc đó bạn vẫn dùng máy như thường. Thử ổn thì bạn khởi động "
                "lại để máy nâng thật. Lần này mất từ nửa tiếng tới hơn một tiếng và bạn chưa dùng máy được.",
        "way-bold": "Đường quay về:",
        "way-copy": " trước khi nâng, máy cất một bản sao của hệ thống. Trong {days} ngày sau đó, bạn muốn về lại CaramOS 1.7 thì "
                    "về được.",
        "way-timeshift": " trước khi nâng, máy tạo một bản sao lưu bằng Timeshift. Trong {days} ngày sau đó, bạn muốn về lại "
                         "CaramOS 1.7 thì về được.",
        "way-unknown": " trước khi nâng, máy cất một bản sao của hệ thống để có thể về lại CaramOS 1.7. Không cất được thì máy "
                       "dừng lại và không nâng.",
        "other-offer": "Danh sách phần mềm sẽ gỡ vừa khác đi so với lúc nãy. Bạn xem lại rồi hãy bấm Bắt đầu.",
        "other-now": "Máy vừa có thay đổi so với lúc nãy. {what} Bạn xem lại rồi hãy bấm Bắt đầu.",
        "now-removals": "Giờ sẽ gỡ thêm: {names}.",
        "now-off": "Giờ sẽ tắt thêm kho: {names}.",
        "now-moved": "Kho này sẽ đổi sang địa chỉ mới: {names}.",
        "now-way-copy": "Đường quay về giờ là một bản sao do máy tự cất, không phải bản sao lưu bằng Timeshift.",
        "now-way-timeshift": "Đường quay về giờ là một bản sao lưu bằng Timeshift.",
        "more": "{count} gói khác",
        "long-looking": "Máy đời cũ có thể mất khoảng mười phút ở bước này. Máy vẫn đang xem, bạn chờ thêm nhé.",
        "long-rehearse": "Máy đời cũ có thể đứng ở bước này khoảng mười phút rồi mới chạy tiếp. Máy vẫn đang làm.",
        "still": "Hơn một phút rồi máy chưa tải thêm được gì. Bạn xem lại mạng nhé, có mạng là máy tự tải tiếp.",
        "again": "Phần mềm trên máy hoặc trong kho vừa có thay đổi, nên máy phải xem và chạy thử lại từ đầu. Phần đã tải vẫn dùng được.",
        "count": "Đã giải nén {unpacked} và cài xong {ready} trong số {whole} gói.",
        "minutes": "khoảng {minutes} phút",
        "minutes-unknown": "nửa tiếng tới hơn một tiếng",
        "later-note": "Chọn “Để sau” thì máy không đổi gì.",
        "still-same-note": "Máy vẫn chưa đổi gì.",
        "packages": "Các gói sẽ gỡ:",
        "later": "Để sau",
        "start": "Bắt đầu",
        "close": "Đóng",
        "check": "Kiểm tra lại",
        "retry": "Thử lại",
        "copy": "Chép",
        "copied": "Đã chép",
        "problems": "Cần xử lý trước khi nâng",
        "found": "Chạy thử thấy",
        "notes": "Bạn nên biết",
        "details": "Chi tiết",
        "progress-title": "Đang chuẩn bị lên CaramOS 2",
        "progress-close": "Bạn đóng cửa sổ này cũng được, máy vẫn làm tiếp. Xong thì cửa sổ mở lại.",
        "bar": "Đã xong tới đâu",
        "stop": "Dừng lại",
        "stop-asked": "Đang dừng…",
        "restart": "Khởi động lại",
        "restart-upgrade": "Khởi động lại để nâng",
        "restart-later": "Để lát nữa",
        "disarm": "Hủy nâng cấp",
        "armed-title": "Máy đã sẵn sàng lên CaramOS 2",
        "armed": "Chạy thử trên bản sao đã ổn. Bạn lưu tài liệu đang mở, cắm sạc nếu là laptop, rồi khởi động lại. Máy nâng "
                 "trong {time}, bạn đừng tắt máy giữa chừng.",
        "armed-later-title": "Lần khởi động tới, máy sẽ lên CaramOS 2",
        "armed-later": "Tắt máy rồi bật lại thì máy cũng nâng. Lúc đó bạn chưa dùng máy được trong {time}.",
        "upgraded-title": "Máy đã lên CaramOS 2",
        "upgraded": "Tài liệu và mọi thứ trong thư mục của bạn vẫn như cũ.",
        "upgraded-replaced": "{names} giờ là ứng dụng mới, tên trong menu vẫn vậy. Không thấy ở chỗ đã ghim thì bạn ghim lại từ "
                             "menu.",
        "upgraded-off": "Các kho này đang tắt vì chưa có bản mới: {names}. Khi nào kho có thì bạn bật lại trong Nguồn phần mềm.",
        "upgraded-grub": "Máy vẫn khởi động bình thường, nhưng chương trình khởi động ở đầu ổ đĩa chưa ghi lại được nên vẫn là bản "
                         "cũ, và các bản cập nhật sau của nó cũng sẽ không vào được ổ. Bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình "
                         "để được giúp.",
        "upgraded-saved": "Vài file hệ thống đã được thay bằng bản mới: {names}. Bản cũ nằm trong thư mục /var/backups/caramos-1.7, bạn "
                          "từng tự sửa file nào thì mở ở đó để xem lại.",
        "more-files": "{count} file khác",
        "upgraded-way": "Dùng chưa quen, hoặc có gì không chạy? Bạn về lại CaramOS 1.7 được tới hết ngày {date}.",
        "back": "Về lại CaramOS 1.7…",
        "use": "Dùng tiếp",
        "news": "Có gì mới trong bản này",
        "back-ask-title": "Về lại CaramOS 1.7?",
        "back-ask": "Bạn lưu tài liệu đang mở trước đã. Máy khởi động lại rồi đưa hệ thống về như trước khi nâng, "
                    "mất khoảng 10 đến 30 phút. Bạn đừng tắt máy trong lúc đó. Tài liệu (kể cả làm sau khi nâng), "
                    "tài khoản, mật khẩu và Wi-Fi vẫn còn. Ứng dụng, máy in và cài đặt chung của máy mà bạn thêm sau khi nâng thì không còn.",
        "back-go": "Khởi động lại và về 1.7",
        "back-stay": "Ở lại CaramOS 2",
        "back-later": "Để sau",
        "returned-title": "Máy đã về lại CaramOS 1.7",
        "returned": "Tài liệu trong thư mục của bạn vẫn như cũ. Bạn cập nhật máy trước, rồi hãy mở Firefox và Thunderbird, để hai ứng dụng "
                    "này đọc được dấu trang và thư của bạn. Có gì không chạy trên CaramOS 2 thì bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "returned-kept": "Những gì bạn thêm hay đổi lúc dùng CaramOS 2, như máy in, cài đặt chung và dữ liệu của phần mềm, không được "
                         "mang về. Máy cất riêng chúng ở thư mục /var/lib/caramos-upgrade/after-2.0, giữ đến hết ngày {date}. Cần "
                         "lấy lại gì thì bạn nhắn cho bọn mình.",
        "return-failed-title": "Chưa về lại được CaramOS 1.7",
        "return-failed": "Bản sao của hệ thống cũ vẫn còn trên máy. Bạn khởi động lại rồi thử lần nữa. Vẫn vậy thì mở Góp ý & hỗ "
                         "trợ và nhắn cho bọn mình.",
        "rehearsal-title": "Chạy thử chưa ổn, nên máy chưa nâng",
        "rehearsal": "Máy vẫn là CaramOS 1.7, chưa đổi gì.",
        "fetch-title": "Chưa tải xong",
        "refused-title": "Máy này chưa lên CaramOS 2 được",
        "busy-title": "Máy đang bận cài đặt",
        "done-title": "Máy này đã là CaramOS 2",
        "stopped-title": "Đã dừng, máy vẫn là CaramOS 1.7",
        "stopped": "Phần đã tải được giữ lại cho lần sau.",
        "changed": "Phần mềm trên máy vừa thay đổi so với lúc bạn bấm Bắt đầu, nên máy chưa nâng. Bạn bấm Kiểm tra lại để xem lại "
                   "từ đầu.",
        "unbegun-title": "Máy chưa nâng, vẫn là CaramOS 1.7",
        "damaged": "Có file đã tải về bị hỏng nên máy chưa bắt đầu nâng. Bạn bấm Thử lại, máy tự tải lại file đó.",
        "weak": "Pin gần hết mà máy chưa cắm sạc, nên máy chưa bắt đầu nâng. Bạn cắm sạc rồi bấm Thử lại.",
        "interrupted": "Máy mất điện trước khi kịp nâng, nên chưa có gì thay đổi. Bạn bấm Thử lại khi nào sẵn sàng.",
        "other-update": "Máy đang chờ khởi động lại để cài một bản cập nhật khác. Bạn khởi động lại, rồi mở lại Lên CaramOS 2 "
                        "trong Trung tâm cập nhật.",
        "closed-title": "Chưa tới lượt máy này",
        "closed-pupil-title": "Máy học sinh này chưa được ghi tên",
        "closed-pupil": "Máy học sinh chỉ lên CaramOS 2 được khi bọn mình đang nhận máy tình nguyện và máy này đã được ghi tên. "
                        "Bạn mở Terminal, chạy sudo caramos-ota --upgrade-offer on rồi bấm Thử lại. Vẫn vậy thì xem lại mạng, "
                        "hoặc để hôm khác nhé. Máy vẫn là CaramOS 1.7, chưa đổi gì.",
        "closed": "CaramOS 2 được mở dần cho từng máy, hoặc máy chưa vào được trang của CaramOS. Máy vẫn là CaramOS 1.7, chưa đổi "
                  "gì. Bạn xem lại mạng rồi bấm Thử lại, hoặc để hôm khác nhé.",
        "note-kernel": "Máy vẫn đang chạy nhân Linux cũ. Bạn khởi động lại một lần nữa. Vẫn vậy thì mở Góp ý & hỗ trợ và nhắn cho "
                       "bọn mình.",
        "note-waiting": "Còn {number} bản cập nhật hệ thống chưa cài. Máy tự cài dần trong vài ngày tới nếu công tắc Tự cài bản vá "
                        "hệ thống trong Trung tâm cập nhật đang bật.",
        "note-ours": "Có phần mềm của CaramOS chưa lên bản mới nhất. Bạn mở Trung tâm cập nhật để cài nốt.",
        "note-lists": "Máy chưa đọc được kho phần mềm của bản mới. Bạn xem lại mạng, rồi mở Trung tâm cập nhật.",
        "note-session": "Kiểu đăng nhập trước đây của {names} không còn, nên máy chuyển sang kiểu của CaramOS. Bạn không phải làm gì.",
        "disarmed-title": "Đã hủy, máy vẫn là CaramOS 1.7",
        "disarmed": "Khởi động lại thì máy cũng không nâng nữa. Phần đã tải được giữ lại cho lần sau.",
        "snapshot-title": "Chưa cất được bản sao hệ thống",
        "snapshot": "Không có bản sao thì nâng xong không quay về được, nên máy dừng ở đây và chưa đổi gì. Bạn xem ổ đĩa còn chỗ "
                    "không rồi bấm Thử lại.",
        "half-title": "Máy chưa lên xong CaramOS 2",
        "half": "Việc nâng dừng giữa chừng. Bạn khởi động lại, máy sẽ tự làm nốt.",
        "half-stuck": "Máy đã tự làm tiếp mà vẫn chưa nâng xong. Bạn về lại CaramOS 1.7 để có máy dùng ngay, hoặc thử lần nữa. Tài liệu "
                      "trong thư mục của bạn vẫn để nguyên.",
        "half-no-way": "Máy đã tự làm tiếp mà vẫn chưa nâng xong. Bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình, rồi hãy thử lại.",
        "half-blocked": "{names} được cài sau khi việc nâng dừng giữa chừng, nên giờ máy không nâng tiếp được. Bạn gỡ đi rồi thử lại.",
        "lost-files": "Máy còn thiếu vài file để nâng tiếp, mà kho phần mềm không còn những file đó nữa nên thử lại cũng không được. "
                      "Bạn về lại CaramOS 1.7 để có máy dùng ngay, rồi hôm nào muốn thì nâng lại từ đầu. Tài liệu trong thư mục của "
                      "bạn vẫn để nguyên.",
        "lost-files-no-way": "Máy còn thiếu vài file để nâng tiếp, mà kho phần mềm không còn những file đó nữa nên thử lại cũng "
                             "không được. Bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình nhé.",
        "waiting-title": "Đợi một chút nhé",
        "waiting": "Nếu máy hỏi mật khẩu, bạn nhập mật khẩu quản trị.",
        "not-disarmed": "Chưa hủy được. Lần khởi động tới, máy vẫn sẽ nâng lên CaramOS 2.",
        "not-back": "Chưa về được, máy vẫn là CaramOS 2.",
        "not-back-half": "Chưa về được, máy vẫn đang nâng dở.",
        "gone-title": "Chương trình dừng giữa chừng",
        "gone": "Máy vẫn là CaramOS 1.7, chưa đổi gì. Phần đã tải được giữ lại, bạn bấm Thử lại để làm tiếp.",
        "room": "Ổ đĩa không còn đủ chỗ nên máy chưa bắt đầu nâng, và chưa đổi gì.",
        "internal-title": "Chương trình gặp lỗi",
        "internal": "Bạn mở Góp ý & hỗ trợ và gửi file {path} cho bọn mình.",
    },
    "en": {
        "app": "Upgrade to CaramOS 2",
        "switch-vi": "Tiếng Việt",
        "switch-en": "English",
        "looking": "Looking at this computer…",
        "busy": "Other software is being installed. This continues once that is done.",
        "offer-title": "Upgrade to CaramOS 2",
        "offer-lead": "No reinstall. Your documents, pictures, passwords and everything else in your folder stay.",
        "new-bold": "What is new",
        "new-1": "Updates until April 2031. CaramOS 1.7 gets them until April 2029.",
        "new-2": "Support for more recent hardware, from a newer Linux kernel, the core of the system.",
        "new-3": "New versions of {desktop} and of the apps that come with it.",
        "replaced-bold": "New apps replace:",
        "replaced": " {names}. Their names in the menu stay the same.",
        "leaves-bold": "Will be removed:",
        "leaves": " {names}. If you miss one of them, look in App Center.",
        "off-bold": "Repositories to be switched off:",
        "off": " {names}. They have nothing for the new release yet. Turn them on again in Software Sources once they do.",
        "download-bold": "Size:",
        "download": " {download} to download. Afterwards the system takes up {growth} more.",
        "no-growth": " {download} to download. Afterwards the system takes up no more space than now.",
        "time-bold": "Time:",
        "time": " after the download the upgrade is tried out on a copy, and you can keep working. If that goes well, "
                "you restart the computer for the real one. It takes from half an hour to more than an hour, and the "
                "computer cannot be used meanwhile.",
        "way-bold": "The way back:",
        "way-copy": " a copy of the system is put aside before the upgrade. For {days} days you can go back to CaramOS 1.7.",
        "way-timeshift": " a Timeshift snapshot is made before the upgrade. For {days} days you can go back to CaramOS 1.7.",
        "way-unknown": " a copy of the system is put aside before the upgrade, so that you can go back to CaramOS 1.7. If no copy "
                       "can be made, the upgrade stops there.",
        "other-offer": "The list of what will be removed is not the one from before. Please look at it before you press Start.",
        "other-now": "Something on this computer has changed since you last looked. {what} Please look again before you press Start.",
        "now-removals": "These would now be removed too: {names}.",
        "now-off": "These repositories would now be switched off too: {names}.",
        "now-moved": "These repositories would move to a new address: {names}.",
        "now-way-copy": "The way back is now a copy that the computer makes itself, not a Timeshift snapshot.",
        "now-way-timeshift": "The way back is now a Timeshift snapshot.",
        "more": "{count} other packages",
        "long-looking": "This can take about ten minutes on an old computer. It is still working.",
        "long-rehearse": "On an old computer this step can stand still for about ten minutes before it moves on. It is still working.",
        "still": "Nothing has arrived for over a minute. Please check the network. The download continues by itself "
                 "once the network is back.",
        "again": "Software on this computer or in its sources has just changed, so the check and the trial run start over. What was "
                 "downloaded is kept.",
        "count": "{unpacked} of {whole} packages unpacked, {ready} set up.",
        "minutes": "about {minutes} minutes",
        "minutes-unknown": "from half an hour to more than an hour",
        "later-note": "“Later” changes nothing.",
        "still-same-note": "Nothing has been changed.",
        "packages": "Packages to be removed:",
        "later": "Later",
        "start": "Start",
        "close": "Close",
        "check": "Check again",
        "retry": "Try again",
        "copy": "Copy",
        "copied": "Copied",
        "problems": "To fix before the upgrade",
        "found": "The trial run found",
        "notes": "Good to know",
        "details": "Details",
        "progress-title": "Getting ready for CaramOS 2",
        "progress-close": "You can close this window; the work continues, and the window comes back when it is done.",
        "bar": "Progress",
        "stop": "Stop",
        "stop-asked": "Stopping…",
        "restart": "Restart",
        "restart-upgrade": "Restart and upgrade",
        "restart-later": "Not now",
        "disarm": "Cancel the upgrade",
        "armed-title": "This computer is ready for CaramOS 2",
        "armed": "The trial run on a copy went well. Save your open documents, plug in a laptop's charger, then restart. The upgrade takes "
                 "{time}. Please do not switch the computer off meanwhile.",
        "armed-later-title": "CaramOS 2 will be installed at the next startup",
        "armed-later": "That includes switching the computer off and on again. The upgrade takes {time}, and the "
                       "computer cannot be used during that time.",
        "upgraded-title": "This computer runs CaramOS 2",
        "upgraded": "Your documents and everything else in your folder are as they were.",
        "upgraded-replaced": "New apps have replaced {names}, with the same names in the menu. If a pinned one is "
                             "gone, pin it again from the menu.",
        "upgraded-off": "These repositories are switched off, as they have nothing for the new release yet: {names}. Turn them on "
                        "again in Software Sources once they do.",
        "upgraded-grub": "The computer starts as usual, but the startup program at the beginning of the disk could "
                         "not be written again, so it is still the old one, and its later updates will not get there "
                         "either. Open Feedback & Help and write to us, and we will help you.",
        "upgraded-saved": "Some system files were replaced: {names}. The old ones are in /var/backups/caramos-1.7, in case you had changed "
                          "one of them yourself.",
        "more-files": "{count} more",
        "upgraded-way": "Does something not work, or not suit you? You can go back to CaramOS 1.7 until the end of {date}.",
        "back": "Go back to CaramOS 1.7…",
        "use": "Continue",
        "news": "What's new in this version",
        "back-ask-title": "Go back to CaramOS 1.7?",
        "back-ask": "Save your open documents first. The computer restarts and puts the system back as it was before "
                    "the upgrade, in about 10 to 30 minutes. Please leave it on meanwhile. Documents (also the ones made since), "
                    "accounts, passwords and Wi-Fi networks stay. Programs, printers and system settings added since the upgrade are lost.",
        "back-go": "Restart and go back",
        "back-stay": "Stay on CaramOS 2",
        "back-later": "Not now",
        "returned-title": "This computer is back on CaramOS 1.7",
        "returned": "The documents in your folder are as they were. Install the updates before you open Firefox or Thunderbird, so that they "
                    "can read your bookmarks and mail. If something did not work on CaramOS 2, please tell us in Feedback & Help.",
        "returned-kept": "Printers, system settings and the data of programs that changed while you used CaramOS 2 did not come "
                         "back. They are kept apart in /var/lib/caramos-upgrade/after-2.0 until the end of {date}. If you need "
                         "something from there, write to us.",
        "return-failed-title": "Going back to CaramOS 1.7 did not work",
        "return-failed": "The copy of the old system is still here. Restart the computer and try once more. If that does not help, "
                         "open Feedback & Help and write to us.",
        "rehearsal-title": "The trial run did not go well, so nothing was upgraded",
        "rehearsal": "This computer still runs CaramOS 1.7, and nothing has been changed.",
        "fetch-title": "The download is not complete",
        "refused-title": "This computer cannot be upgraded to CaramOS 2 yet",
        "busy-title": "The computer is busy",
        "done-title": "This computer already runs CaramOS 2",
        "stopped-title": "Stopped; this is still CaramOS 1.7",
        "stopped": "What was downloaded is kept for the next time.",
        "changed": "The software on this computer has changed since you pressed Start, so the upgrade did not begin. Press Check again "
                   "to look at it again.",
        "unbegun-title": "The upgrade did not begin; this is still CaramOS 1.7",
        "damaged": "A downloaded file is damaged, so nothing was changed. Press Try again, and it is downloaded again.",
        "weak": "The battery is nearly empty and the charger is not plugged in, so nothing was changed. Plug it in, then press Try "
                "again.",
        "interrupted": "The power went off before anything was changed. Press Try again when you are ready.",
        "closed-title": "Not this computer's turn yet",
        "closed-pupil-title": "This student computer is not on the list",
        "closed-pupil": "A student computer can be upgraded to CaramOS 2 only while we take volunteers, and once it "
                        "is on the list. Open a Terminal, run sudo caramos-ota --upgrade-offer on, then press Try "
                        "again. If nothing changes, check the network or come back another day. This is still CaramOS "
                        "1.7 and nothing has changed.",
        "closed": "CaramOS 2 is opened to a few computers at a time, or the CaramOS site could not be reached. This is still CaramOS "
                  "1.7 and nothing has changed. Check the network and press Try again, or come back another day.",
        "other-update": "Another update is waiting for a restart. Restart the computer, then open Upgrade to CaramOS "
                        "2 from the Update Center again.",
        "note-kernel": "The computer still runs the old Linux kernel. Please restart it once more. If that does not help, open Feedback "
                       "& Help and write to us.",
        "note-waiting": "{number} system updates are not installed yet. They come over the next few days if \"Install system fixes "
                        "automatically\" is on in the Update Center.",
        "note-ours": "Some software of CaramOS is not at its newest version. Open the Update Center to install the rest.",
        "note-lists": "The repositories of the new release could not be read. Check the network, then open the Update Center.",
        "note-session": "The login session that {names} used no longer exists, so the one of CaramOS is used instead. "
                        "There is nothing to do.",
        "disarmed-title": "Cancelled; this is still CaramOS 1.7",
        "disarmed": "Restarting no longer upgrades the computer. What was downloaded is kept for the next time.",
        "snapshot-title": "The copy of the system could not be made",
        "snapshot": "Without it there would be no way back, so the upgrade stopped here and nothing has been changed. See whether the "
                    "disk has room, then press Try again.",
        "half-title": "The upgrade to CaramOS 2 is not finished",
        "half": "It stopped halfway. Restart the computer, and it finishes the rest automatically.",
        "half-stuck": "The computer tried to continue by itself and still could not finish. Go back to CaramOS 1.7 to "
                      "have a working computer right away, or try once more. The documents in your folder stay as "
                      "they are.",
        "half-no-way": "The computer tried to continue by itself and still could not finish. Open Feedback & Help and "
                       "write to us before you try again.",
        "half-blocked": "The upgrade cannot continue because of {names}, installed after it had stopped halfway. "
                        "Remove that software, then try again.",
        "lost-files": "Some files that the upgrade still needs are gone, and the repository no longer has them, so trying again does "
                      "not help. Go back to CaramOS 1.7 to have a working computer right away; you can start the "
                      "upgrade again at any time. Your own files stay as they are.",
        "lost-files-no-way": "Some files that the upgrade still needs are gone, and the repository no longer has them, so trying "
                             "again does not help. Please open Feedback & Help and write to us.",
        "waiting-title": "One moment",
        "waiting": "If you are asked for a password, type an administrator's password.",
        "not-disarmed": "It was not cancelled. The computer will still be upgraded to CaramOS 2 the next time it "
                        "starts.",
        "not-back": "Nothing was done: this is still CaramOS 2.",
        "not-back-half": "Nothing was done: the upgrade is still unfinished.",
        "gone-title": "The program stopped halfway",
        "gone": "This is still CaramOS 1.7, and nothing has been changed. The download is kept: press Try again to "
                "continue.",
        "room": "The disk no longer has enough room, so the upgrade did not begin and nothing has been changed.",
        "internal-title": "The program ran into an error",
        "internal": "Open Feedback & Help and send us the file {path}.",
    },
}

STAGE_WORDS = {
    "vi": {"look": "Đang xem máy này", "fetch": "Đang tải phần mềm của CaramOS 2. Bạn cứ dùng máy như thường",
           "rehearse": "Đang chạy thử trên một bản sao. Bạn cứ dùng máy như thường",
           "snapshot": "Đang cất bản sao của hệ thống để có đường quay về", "arm": "Sắp xong", "finish": "Đang dừng lại",
           "wait": "Máy đang cài phần mềm khác, chờ xong rồi làm tiếp"},
    "en": {"look": "Looking at this computer", "fetch": "Downloading the software of CaramOS 2. You can keep working",
           "rehearse": "Trying the upgrade out on a copy. You can keep working",
           "snapshot": "Putting a copy of the system aside, for the way back", "arm": "Almost done", "finish": "Stopping",
           "wait": "Other software is being installed. This continues once that is done"},
}
# The notes of the first start on the new release -> the end of their key here.
NEW_NOTES = {"kernel": "kernel", "waiting": "waiting", "ours": "ours", "lists": "lists", "ota": "ours", "session": "session"}
DESKTOPS = {"cinnamon": "Cinnamon", "xfce": "Xfce"}


def word(lang: str, key: str, **values: object) -> str:
    return WORDS[lang][key].format(**values)


def stage(lang: str, name: str) -> str:
    return STAGE_WORDS[lang].get(name, name)


def how_long(lang: str, message: Mapping) -> str:
    minutes = int(message.get("minutes") or 0)
    return word(lang, "minutes", minutes=minutes) if minutes else word(lang, "minutes-unknown")


def date(lang: str, moment: float) -> str:
    when = time.localtime(moment)
    return f"{when.tm_mday}/{when.tm_mon}/{when.tm_year}" if lang == "vi" else time.strftime("%Y-%m-%d", when)


# -- the offer ---------------------------------------------------------------------------------------------------------
def offer_problems(lang: str, offer: Mapping) -> tuple[list[Said], list[Said]]:
    """What stops, and what does not. A source that is switched off has its own line in the offer."""
    stopping, notes = [], []
    off = set(offer.get("off") or ())
    for item in offer.get("problems") or ():
        code, detail, stops = str(item.get("code", "")), str(item.get("detail", "")), bool(item.get("stops"))
        if code == "foreign-src" and detail in off:
            continue
        if code == "untried" and not stops:
            stops = True   # it only leaves the rehearsal of a terminal open (finding.py)
        said = texts.problem(lang, code, detail, names=offer.get("names"), window=True)
        (stopping if stops else notes).append(said)
    way = offer.get("way") or {}
    if way.get("kind") == "none" and not any(item.get("code") in ("disk", "no-way", "unmeasured") for item in offer.get("problems") or ()):
        stopping.append(_no_way(lang, way))
    return stopping, notes


def _no_way(lang: str, way: Mapping) -> Said:
    """Why this computer can have no way back, by the codes of wayback.py."""
    return texts.problem(lang, "no-way", f"{way.get('why') or '-'} {int(way.get('needs') or 0)} {int(way.get('free') or 0)}", window=True)


def offer_lines(lang: str, offer: Mapping, *, stops: bool = False) -> list[Line]:
    """The offer, a paragraph each. With something in the way the person needs no time and no way back yet."""
    desktop = DESKTOPS.get(str(offer.get("edition")), "CaramOS")
    lines: list[Line] = [[(word(lang, "new-bold"), True),
                          *((f"\n{DOT}{word(lang, f'new-{number}', desktop=desktop)}", False) for number in (1, 2, 3))]]

    def add(key: str, names: Sequence[str]) -> None:
        if names:
            lines.append([(word(lang, f"{key}-bold"), True), (word(lang, key, names=joined(lang, names)), False)])

    add("replaced", _names(lang, offer.get("replaced")))
    add("leaves", _names(lang, offer.get("leaves")))
    add("off", list(dict.fromkeys(texts.place(str(one)) for one in offer.get("off") or ())))
    download, growth = int(offer.get("download_bytes") or 0), int(offer.get("disk_bytes") or 0)
    # Nobody could work them out when a problem came first.
    if download:
        key = "download" if growth > 0 else "no-growth"
        lines.append([(word(lang, "download-bold"), True),
                      (word(lang, key, download=size(lang, download), growth=size(lang, growth)), False)])
    if stops:
        return lines
    lines.append([(word(lang, "time-bold"), True), (word(lang, "time"), False)])
    way = offer.get("way") or {}
    if way.get("kind") in ("copy", "timeshift", "unknown"):
        lines.append([(word(lang, "way-bold"), True), (word(lang, f"way-{way['kind']}", days=way.get("days", 30)), False)])
    return lines


def different(lang: str, more: Mapping, names: texts.Names | None = None) -> list[str]:
    """What this offer has that the one before had not (Report.beyond), a sentence each. Libraries only count: nobody knows them."""
    lines = []
    if goes := [str(one) for one in more.get("removals") or ()]:
        known = [one for one in goes if (names or {}).get(one) or not one.startswith("lib")]
        lines.append(word(lang, "now-removals", names=_few(lang, [texts.named(lang, one, names) for one in known], len(goes) - len(known), "more")))
    for key in ("off", "moved"):
        if places := list(dict.fromkeys(texts.place(str(one)) for one in more.get(key) or ())):
            lines.append(word(lang, f"now-{key}", names=joined(lang, places)))
    if more.get("way") in ("copy", "timeshift"):
        lines.append(word(lang, f"now-way-{more['way']}"))
    return lines


def _few(lang: str, names: Sequence[str], others: int, key: str) -> str:
    """The first FEW names, and how many more there are."""
    names = list(dict.fromkeys(names))
    others += len(names[FEW:])
    return joined(lang, [*names[:FEW], *([word(lang, key, count=others)] if others else [])])


def other_offer(lang: str, offer: Mapping) -> str:
    """Why the person is asked once more."""
    lines = different(lang, offer.get("different") or {}, offer.get("names"))
    return word(lang, "other-now", what=" ".join(lines)) if lines else word(lang, "other-offer")


def count(lang: str, message: Mapping) -> str:
    """How many packages the trial run has done; empty before the first one."""
    unpacked, ready, whole = message.get("packages") or (0, 0, 0)
    return word(lang, "count", unpacked=unpacked, ready=ready, whole=whole) if whole else ""


def news(lang: str, message: Mapping) -> str:
    """What the bar cannot say: all of it is done once more, nothing comes, and how far the packages are."""
    return "\n".join([*(word(lang, key) for key in ("again", "still") if message.get(key)), *filter(None, [count(lang, message)])])


def offer_details(lang: str, offer: Mapping) -> str:
    """Under "Chi tiết": the packages, for whoever knows them."""
    removes = [str(name) for name in offer.get("removes") or ()]
    return f"{word(lang, 'packages')}\n{', '.join(removes)}" if removes else ""


def _names(lang: str, given: Sequence[Mapping] | None) -> list[str]:
    return list(dict.fromkeys(str(one[lang]) for one in given or ()))


# -- the results -------------------------------------------------------------------------------------------------------
@dataclass
class Result:
    """A page with a result. `icon`: ok, info, warning or error. `actions` are names of buttons (window.ACTIONS), the main one
    first."""

    title: str
    body: str
    icon: str = "info"
    actions: tuple[str, ...] = ("close",)
    found: list[Said] = field(default_factory=list)
    notes: list[Said] = field(default_factory=list)
    details: str = ""


def result(lang: str, message: Mapping) -> Result:
    code, detail = str(message.get("code", "")), str(message.get("detail", ""))
    say = lambda key, **values: word(lang, key, **values)  # noqa: E731
    way = message.get("way") or {}
    way_there = way.get("kind") in ("copy", "timeshift")
    if code == "armed":
        return Result(say("armed-title"), say("armed", time=how_long(lang, message)), "ok", ("restart-upgrade", "restart-later", "disarm"),
                      notes=trial(lang, message)[1])
    if code == "upgraded":
        return Result(say("upgraded-title"), say("upgraded"), "ok", ("use", "back") if way_there else ("use",),
                      notes=_different(lang, message))
    if code == "returned":
        return Result(say("returned-title"), say("returned"), "ok", notes=_kept(lang, message))
    if code == "return-failed":
        return Result(say("return-failed-title"), say("return-failed"), "error", ("restart", "close"), details=detail)
    if code == "disarmed":
        return Result(say("disarmed-title"), say("disarmed"))
    if code == "stopped" and not message.get("changed"):
        return Result(say("stopped-title"), say("stopped"))
    if code in ("stopped", "changed"):
        return Result(say("unbegun-title"), say("changed"), "info", ("check", "close"))
    if code == "gone":
        return Result(say("gone-title"), say("gone"), "warning", ("retry", "close"))
    if code == "room":
        found = [texts.problem(lang, *(("boot", line.partition(" ")[2]) if line.startswith("/boot ") else ("disk", line)), window=True)
                 for line in detail.splitlines()]
        return Result(say("unbegun-title"), say("room"), "warning", ("retry", "close"), found)
    if code in ("damaged", "weak", "interrupted"):
        return Result(say("unbegun-title"), say(code), "warning", ("retry", "close"))
    if code == "other-update":
        return Result(say("unbegun-title"), say(code), "info", ("restart", "close"))
    if code == "closed":
        key = "closed-pupil" if detail == "pupil" else code
        return Result(say(f"{key}-title"), say(key), "info", ("retry", "close"))
    if code == "no-way-back":
        return Result(say("refused-title"), "", "warning", ("check", "close"), [_no_way(lang, {"why": detail, **way})])
    if code == "problems":
        stopping, notes = offer_problems(lang, message)
        return Result(say("refused-title"), "", "warning", ("check", "close"), stopping, notes)
    if code == "dpkg-broken":
        return Result(say("refused-title"), "", "error", ("check", "close"), [texts.problem(lang, code, f"{detail}\n", window=True)])
    if code == "rehearsal":
        found, notes = trial(lang, message)
        return Result(say("rehearsal-title"), say("rehearsal"), "warning", ("retry", "close"), found, notes)
    if code in texts.ENDS[lang]:
        return Result(say("fetch-title"), texts.end(lang, code, window=True), "warning", ("retry", "close"), details=detail)
    if code == "snapshot-failed":
        return Result(say("snapshot-title"), say("snapshot"), "warning", ("retry", "close"), details=detail)
    if code == "lost-files":
        return Result(say("half-title"), say(code if way_there else f"{code}-no-way"), "error", ("back", "close") if way_there else ("close",))
    if code == "half":
        names = [printable(str(name)) for name in message.get("blocked") or ()]
        found = [(say("half-blocked", names=joined(lang, names)), f"sudo dpkg --remove {' '.join(names)}", "")] if names else []
        if message.get("by_itself") is not False:
            return Result(say("half-title"), say("half"), "warning", ("restart", "close"), found, details=detail)
        key, actions = ("half-stuck", ("back", "retry")) if way_there else ("half-no-way", ("retry", "close"))
        return Result(say("half-title"), say(key), "error", actions, found, details=detail)
    if code == "busy":
        return Result(say("busy-title"), texts.word(lang, "busy"), "info", ("retry", "close"))
    if code in REFUSALS:
        return Result(say("done-title" if code == "done" else "refused-title"), texts.REFUSALS[lang][code])
    return Result(say("internal-title"), say("internal", path=LOG), "error", ("retry", "close"), details=detail)


def _kept(lang: str, message: Mapping) -> list[Said]:
    """What the way back put aside (back.KEPT): the note has the time, the folder goes 30 days later (wayback.tidy)."""
    for code, _, rest in (str(note).partition(" ") for note in message.get("notes") or ()):
        if code == "after-2.0" and rest.isdigit():
            return [(word(lang, "returned-kept", date=date(lang, int(rest) + endings.DAYS * 86400)), "", "")]
    return []


def trial(lang: str, message: Mapping) -> tuple[list[Said], list[Said]]:
    """What the trial run has found: what stops, and what the person only has to know."""
    names = message.get("names")
    kinds: dict[str, list[Finding]] = {}
    lost, unseen = [], []
    for one in map(Finding.read, map(str, message.get("lines") or ())):
        if one.code.startswith(LOST_BY):
            lost.append(one)
        elif one.code in ("closed", "away"):
            unseen.append((texts.word(lang, one.code, name=convert_texts.printable(one.account)), "", ""))
        else:
            kinds.setdefault(one.code, []).append(one)
    found, notes = [], []
    for code, items in kinds.items():
        if code not in texts.FOUND[lang]:
            continue
        sentence, words = texts.found(lang, code, items, names=names, window=True)
        (notes if code in TRIAL_NOTES else found).append((sentence, "", "\n".join(words)))
    return found, [*notes, *unseen, *((line, "", "") for line in texts.losses(lang, lost, names))]


def _different(lang: str, message: Mapping) -> list[Said]:
    lines = []
    if names := _names(lang, message.get("replaced")):
        lines.append(word(lang, "upgraded-replaced", names=joined(lang, names)))
    if off := list(dict.fromkeys(texts.place(str(one)) for one in message.get("off") or ())):
        lines.append(word(lang, "upgraded-off", names=joined(lang, off)))
    if message.get("grub_failed"):
        lines.append(word(lang, "upgraded-grub"))
    said = [str(note).partition(" ") for note in message.get("notes") or ()]
    if not message.get("grub_failed") and any(code == "grub-disk" for code, _, _ in said):
        lines.append(word(lang, "upgraded-grub"))
    for code, _, rest in said:
        if code in NEW_NOTES:
            lines.append(word(lang, f"note-{NEW_NOTES[code]}", number=rest, names=joined(lang, rest.split())))
        elif code in texts.FOUND[lang] and code != "saved":
            lines.append(texts.found(lang, code, [Finding.read(f"{code} {rest}")], names=message.get("names"), window=True)[0])
    if saved := [printable(rest) for code, _, rest in said if code == "saved"]:
        lines.append(word(lang, "upgraded-saved", names=_few(lang, saved, 0, "more-files")))
    way = message.get("way") or {}
    if way.get("until"):
        lines.append(word(lang, "upgraded-way", date=date(lang, float(way["until"]))))
    return [(line, "", "") for line in dict.fromkeys(lines)]

