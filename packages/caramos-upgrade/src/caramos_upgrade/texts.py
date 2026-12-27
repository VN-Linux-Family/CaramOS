"""Every word that caramos-upgrade shows, in Vietnamese and in English. Each language is written on its own, the
Vietnamese first. The codes are those of support.py and of the look (checks.py); sizes and lists are written as caramos-convert does."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from caramos_convert import texts as convert_texts
from caramos_convert.texts import joined, plain_size, printable, size

from .finding import LOST_BY, Finding

WORDS = {
    "vi": {
        "title": "Nâng máy này lên CaramOS 2",
        "busy": "Máy đang cài phần mềm khác. Bạn chờ xong rồi thử lại.",
        "open-elsewhere": "Lệnh này đang chạy ở chỗ khác rồi. Bạn chờ bên đó xong nhé.",
        "need-root": "Cần quyền quản trị: thêm sudo vào trước lệnh rồi chạy lại.",
        "pupil": "Máy học sinh chỉ lên CaramOS 2 được khi bọn mình đang nhận máy tình nguyện và máy này đã được ghi tên bằng "
                 "lệnh sudo caramos-ota --upgrade-offer on. Bạn chạy lệnh đó rồi thử lại. Vẫn vậy thì xem lại mạng, hoặc để "
                 "hôm khác nhé.",
        "again": "chạy lại sudo caramos-upgrade --check",
        "again-window": "bấm Kiểm tra lại",
        "once-more": "chạy lại sudo caramos-upgrade --rehearse",
        "once-more-window": "bấm Thử lại",
        "help": "Bạn mở Góp ý & hỗ trợ và gửi các dòng chi tiết cho bọn mình.",
        "help-names": "Bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "plan": "{upgrades} gói lên bản mới, {installs} gói cài thêm, {removals} gói gỡ đi.",
        "download": "Cần tải {download}. Nâng xong, hệ thống chiếm thêm {growth}.",
        "no-growth": "Cần tải {download}. Nâng xong, hệ thống không chiếm thêm chỗ.",
        "removes": "Các gói sẽ gỡ: {names}.",
        "line-of": "{file}, dòng {number}",
        "way-back": "Đường quay về: máy tự cất một bản sao hệ thống trước khi nâng.",
        "way-back-timeshift": "Đường quay về: máy tạo một bản sao lưu bằng Timeshift trước khi nâng.",
        "problems": "Cần xử lý trước khi nâng:",
        "notes": "Bạn nên biết:",
        "more-saved": "và {count} file khác",
        "details": "Máy báo:",
        "can": "Máy này lên CaramOS 2 được.",
        "cannot": "Máy này chưa lên CaramOS 2 được.",
        "unchanged": "Đây mới là xem thử, máy chưa đổi gì.",
        "stage-look": "Đang xem máy này… Máy đời cũ có thể mất khoảng mười phút.",
        "stage-fetch": "Đang tải phần mềm của bản mới…",
        "stage-rehearse": "Đang chạy thử việc nâng cấp trên một bản sao của máy. Bạn cứ dùng máy như thường…",
        "stopped": "Đã dừng. Máy chưa đổi gì, phần đã tải được giữ lại cho lần sau.",
        "no-report": "Máy này chưa chạy thử lần nào. Bạn chạy sudo caramos-upgrade --rehearse.",
        "when": "Lúc {time}",
        "downloaded": "Đã tải đủ phần mềm của bản mới.",
        "not-downloaded": "Chưa tải đủ, nên máy chưa chạy thử được.",
        "kept": "Máy chưa đổi gì. Phần đã tải được giữ lại cho lần sau.",
        "tried": "Đã chạy thử trọn việc nâng cấp trên một bản sao của máy: mất {minutes} phút, dùng tạm {written} trên ổ đĩa. "
                 "Nâng thật sẽ lâu hơn, vì máy phải ghi chắc từng file xuống ổ đĩa.",
        "found": "Chạy thử thấy có chỗ chưa ổn:",
        "accounts": "Từng tài khoản:",
        "ready": "Chạy thử ổn. Máy này sẵn sàng lên CaramOS 2. Còn một bước chưa thử được là ghi lại chương trình khởi động "
                 "(GRUB), vì bản sao không có ổ đĩa thật.",
        "outdated": "Từ lần chạy thử đó, phần mềm hoặc tài khoản trên máy đã đổi, nên kết quả trên không còn đúng nữa. Bạn "
                    "chạy lại sudo caramos-upgrade --rehearse.",
        "not-ready": "Chạy thử chưa ổn, nên máy chưa nâng.",
        "later": "Để nâng thật: sudo caramos-upgrade --upgrade",
        "losing": "{name} sẽ không còn: {things}.",
        "losing-then": "Bạn không phải làm gì trước khi nâng. Nâng xong còn cần thứ nào thì tìm lại trong App Center.",
        "followed": "{names} có ứng dụng mới thay, tên trong menu vẫn vậy. Nâng xong không thấy ở chỗ đã ghim thì bạn ghim "
                    "lại từ menu.",
        "other-settings": "{name}: {count} cài đặt sẽ khác đi.",
        "no-settings": "{name}: chưa đọc được cài đặt ({why}).",
        "system": "hệ thống",
        "even-metered": "Muốn tải luôn bằng mạng này thì thêm --even-metered vào lệnh.",
        "closed": "{name}: thư mục riêng đang khóa vì được mã hóa, nên chưa xem được. Dữ liệu vẫn để nguyên.",
        "away": "{name}: thư mục riêng nằm trên một ổ mà bản chạy thử không đọc được, nên chưa xem được. Dữ liệu vẫn để "
                "nguyên.",
    },
    "en": {
        "title": "Upgrade this computer to CaramOS 2",
        "busy": "Other software is being installed. Wait for it to finish, then try again.",
        "open-elsewhere": "This command is already running somewhere else. Please let that one finish.",
        "need-root": "This needs an administrator: put sudo before the command and run it again.",
        "pupil": "A student computer can be upgraded to CaramOS 2 only while we take volunteers, and once it is on "
                 "the list: sudo caramos-ota --upgrade-offer on. Run that, then try again. If nothing changes, check "
                 "the network or try another day.",
        "again": "run sudo caramos-upgrade --check again",
        "again-window": "press Check again",
        "once-more": "run sudo caramos-upgrade --rehearse again",
        "once-more-window": "press Try again",
        "help": "Open Feedback & Help and send us the details.",
        "help-names": "Open Feedback & Help and write to us.",
        "plan": "Packages: {upgrades} upgraded, {installs} new, {removals} removed.",
        "download": "Download: {download}. Afterwards the system takes up {growth} more.",
        "no-growth": "Download: {download}. Afterwards the system takes up no more space than now.",
        "removes": "To be removed: {names}.",
        "line-of": "{file}, line {number}",
        "way-back": "The way back: a copy of the system is put aside before the upgrade.",
        "way-back-timeshift": "The way back: a Timeshift snapshot is made before the upgrade.",
        "problems": "To fix before the upgrade:",
        "notes": "Good to know:",
        "more-saved": "and {count} more",
        "details": "The program's own message:",
        "can": "This computer can be upgraded to CaramOS 2.",
        "cannot": "This computer cannot be upgraded to CaramOS 2 yet.",
        "unchanged": "This was only a check; nothing has been changed.",
        "stage-look": "Looking at this computer… This can take about ten minutes on an old one.",
        "stage-fetch": "Downloading the software of the new release…",
        "stage-rehearse": "Trying the upgrade out on a copy of this computer. You can keep working…",
        "stopped": "Stopped. Nothing has been changed, and what was downloaded is kept for the next time.",
        "no-report": "The upgrade has not been tried out here yet. Run sudo caramos-upgrade --rehearse.",
        "when": "On {time}",
        "downloaded": "All the software of the new release is here.",
        "not-downloaded": "The download is not complete, so nothing could be tried out yet.",
        "kept": "Nothing has been changed. What was downloaded is kept for the next time.",
        "tried": "The whole upgrade was tried out on a copy of this computer. It took {minutes} min and {written} of disk space "
                 "for that time. The real upgrade takes longer, because every file has to be safe on the disk first.",
        "found": "The trial run found this:",
        "accounts": "For each account:",
        "ready": "The trial run went well, and this computer is ready for CaramOS 2. One step could not be tried: writing "
                 "GRUB, the program that starts the computer. A copy has no real drive to write it to.",
        "outdated": "The software or the accounts here have changed since then, so this result no longer counts. Run sudo "
                    "caramos-upgrade --rehearse again.",
        "not-ready": "The trial run did not go well, so the upgrade does not start.",
        "later": "To upgrade for real: sudo caramos-upgrade --upgrade",
        "losing": "{name} will no longer have: {things}.",
        "losing-then": "There is nothing to do before the upgrade. Whatever you still need afterwards can be found in App "
                       "Center.",
        "followed": "New apps with the same names in the menu replace {names}. If a pinned one is gone after the "
                    "upgrade, pin it again from the menu.",
        "other-settings": "{name}: {count} settings would be different.",
        "no-settings": "{name}: the settings could not be read ({why}).",
        "system": "the system",
        "even-metered": "To download over this one all the same, add --even-metered to the command.",
        "closed": "{name}: the home folder is encrypted and locked right now, so it could not be checked. The data "
                  "stays as it is.",
        "away": "{name}: the home folder is on a drive that the trial run cannot read, so it could not be checked. "
                "The data stays as it is.",
    },
}

# The answers of support.py.
REFUSALS = {
    "vi": {
        "arch": "Hệ điều hành trên máy không phải bản 64 bit cho chip Intel hoặc AMD, mà CaramOS chỉ có bản đó. Bạn dùng tiếp "
                "bản đang có trên máy.",
        "not-caramos": "Máy này không chạy CaramOS. Lệnh này chỉ dùng để đưa máy CaramOS 1.x lên CaramOS 2.",
        "done": "Máy này đã là CaramOS 2 rồi. Bạn không cần làm gì thêm.",
        "byhand": "Công cụ nâng cấp của Linux Mint đã chạy trên máy này, nên phần CaramOS không còn khớp với hệ thống. Bạn "
                  "đừng chạy tiếp công cụ đó. Mở Góp ý & hỗ trợ và nhắn cho bọn mình để được giúp sửa.",
        "converting": "Máy đang chuyển dở từ Linux Mint sang CaramOS. Bạn mở “Chuyển sang CaramOS” trong menu để làm nốt "
                      "trước đã.",
        "handover": "Máy chưa lên đủ CaramOS 1.7. Bạn mở Trung tâm cập nhật, cập nhật cho xong, khởi động lại rồi thử lại.",
        "edition": "Máy không dùng Cinnamon hay Xfce, mà CaramOS 2 chỉ có hai bản đó. Bạn cài lại Cinnamon hoặc Xfce của CaramOS "
                   "trước, hoặc dùng tiếp bản đang có.",
        "mint-older": "Hệ thống trên máy còn ở bản Linux Mint cũ hơn 22.3 nên chưa lên thẳng được. Bạn mở Góp ý & hỗ trợ và "
                      "nhắn cho bọn mình.",
        "base": "Hệ thống trên máy không phải Linux Mint 22.3 như CaramOS 1.7 vẫn dùng, nên không nâng bằng cách này được. "
                "Bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
    },
    "en": {
        "arch": "CaramOS is made only for 64-bit Intel and AMD processors, and the system on this computer is not. "
                "Please keep using the system that is here.",
        "not-caramos": "This computer does not run CaramOS. The command only takes CaramOS 1.x to CaramOS 2.",
        "done": "This computer already runs CaramOS 2. There is nothing left to do.",
        "byhand": "Linux Mint's own upgrade tool has been used here, and CaramOS no longer matches the system "
                  "underneath it. Please do not run that tool again. Open Feedback & Help and write to us, and we "
                  "will help you repair it.",
        "converting": "The change from Linux Mint to CaramOS is not finished here. Open “Convert to CaramOS” from the menu "
                      "and let it finish first.",
        "handover": "This computer does not have all of CaramOS 1.7 yet. Open the Update Center, install every update, "
                    "restart, then try again.",
        "edition": "CaramOS 2 comes with Cinnamon or Xfce, and this computer has neither. Install one of the two from CaramOS "
                   "first, or stay on what is here.",
        "mint-older": "The Linux Mint underneath this CaramOS is older than 22.3, so it cannot go straight to CaramOS "
                      "2. Open Feedback & Help and write to us.",
        "base": "The system underneath this CaramOS is not the Linux Mint 22.3 of CaramOS 1.7, so it cannot be "
                "upgraded this way. Open Feedback & Help and write to us.",
    },
}

# The problems of checks.py. Each has a sentence that says what it is, and one that says what to do.
PROBLEMS = {
    "vi": {
        "untried": "Bọn mình chưa thử xong việc nâng cấp cho CaramOS bản {names}, nên máy dùng bản này chưa nâng được. Bạn chờ "
                   "bản sau của công cụ này nhé.",
        "live": "Máy đang chạy từ USB hay đĩa cài. Bạn khởi động vào hệ thống đã cài trên ổ cứng rồi thử lại.",
        "file-system": "Thư mục {folder} nằm trên phân vùng {kind}, máy không chạy thử việc nâng cấp trên đó được. Bạn "
                       "chuyển {folder} sang phân vùng ext4 rồi {again}.",
        "cgroup1": "Máy đang được đặt để khởi động theo kiểu cũ của Linux (cgroup v1), CaramOS 2 không chạy được kiểu này. "
                   "Bạn bỏ {detail} trong cài đặt của GRUB (chương trình khởi động máy, file /etc/default/grub), chạy sudo "
                   "update-grub, khởi động lại rồi {again}.",
        "nvidia470": "Card NVIDIA của máy cần driver {detail}, mà CaramOS 2 không còn driver này. Bạn cứ dùng tiếp "
                     "CaramOS 1.7, bản này còn được cập nhật tới tháng 4/2029.",
        "veyon-lab": "Đây là máy giáo viên của một phòng máy dùng Veyon. Máy CaramOS 2 và máy CaramOS 1.7 dùng chung một phòng "
                     "được, nên máy này lên rồi thì cả phòng vẫn dạy học như thường. Máy học sinh có thể lên sau từng máy một, "
                     "hoặc ở lại CaramOS 1.7. Mọi máy trong phòng cần có Veyon 4.11: trên từng máy, bạn mở App Center, tìm "
                     "Veyon, máy nào đang cài “Veyon 4.7 (bản cũ)” thì cài “Veyon 4.11 (bản mới)”. Tên phòng, mã phòng và các "
                     "máy đã ghép nối vẫn giữ nguyên. Bạn nên nâng ngoài giờ học, vì trong lúc nâng máy không dùng được.",
        "veyon-pupil": "Đây là máy học sinh của một phòng máy dùng Veyon. Máy CaramOS 2 và máy CaramOS 1.7 dùng chung một phòng "
                       "được, nên phòng máy lên từng máy một, máy nào chưa lên vẫn học như thường. Thầy cô hoặc người trông phòng "
                       "máy nâng máy này bằng mật khẩu quản trị, vào lúc không có giờ học, vì trong lúc nâng máy không dùng được. "
                       "Mọi máy trong phòng cần có Veyon 4.11 trước: máy nào đang cài “Veyon 4.7 (bản cũ)” thì vào App Center "
                       "cài “Veyon 4.11 (bản mới)”.",
        "epoptes-lab": "Phòng máy này dùng Epoptes, mà CaramOS 2 không còn Epoptes: nâng xong, máy giáo viên không xem được máy "
                       "học sinh nữa. Bạn cho cả phòng chuyển sang Veyon trước, ngay trên CaramOS 1.7. Trên máy giáo viên, mở "
                       "Phòng máy, chọn “Thôi làm máy giáo viên” rồi thiết lập lại với Veyon. Trên từng máy học sinh, mở "
                       "Phòng máy và chọn “Ghép nối lại”. Xong thì phòng máy lên CaramOS 2 được từng máy một, máy "
                       "nào chưa lên vẫn học chung phòng.",
        "veyon-old": "Máy này đang giữ Veyon 4.7 (bản cũ), mà CaramOS 2 không cài được bản đó. Bạn mở App Center và cài “Veyon "
                     "4.11 (bản mới)”: tên phòng, mã phòng và các máy đã ghép nối vẫn giữ nguyên. Dạy thử vài buổi thấy ổn thì "
                     "{again}.",
        "dkms": "Có driver được cài riêng cho máy này mà CaramOS 2 chưa biết lấy bản mới ở đâu: {names}. Nâng lúc này thì "
                "thiết bị dùng driver đó (như Wi-Fi hay card màn hình) có thể ngừng chạy. Bạn gỡ driver này, hoặc cài bản "
                "dành cho Ubuntu 26.04, rồi {again}.",
        "dkms-kernel": "Những thứ này chưa chạy được với nhân Linux mới của CaramOS 2: {names}. Nếu bạn đang cần tới, như "
                       "driver Wi-Fi, driver màn hình hay máy ảo VirtualBox, thì bạn cứ dùng tiếp CaramOS 1.7, bản này còn "
                       "được cập nhật tới tháng 4/2029. "
                       "Không dùng tới nữa thì bạn chạy dòng lệnh dưới đây để gỡ, rồi {again}.",
        "home": "Có tài khoản trên máy đang vướng ở thư mục riêng:",
        "encrypted-home": "Thư mục riêng của {names} đang khóa vì được mã hóa, nên chưa xem được cài đặt trong đó. Dữ liệu vẫn "
                          "để nguyên. Muốn xem trước cho chắc thì người đó đăng nhập, rồi bạn {again}.",
        "unseen-home": "Chưa xem được cài đặt của {names}: thư mục riêng lúc này không có trên máy, hoặc tài khoản do máy "
                       "chủ của cơ quan, trường học quản lý. Dữ liệu vẫn để nguyên. Thư mục đó nằm trên ổ cắm ngoài thì bạn "
                       "cắm ổ vào rồi {again}.",
        "dpkg-broken": "Lần cài phần mềm trước còn dở: {names}. Bạn chạy dòng lệnh dưới đây rồi {again}.",
        "offline": "Máy chưa vào được mạng. Bạn kết nối mạng rồi {again}.",
        "source": "Kho phần mềm {place} chưa đọc được cho CaramOS 2. Có thể mạng đang chập chờn, hoặc kho chưa có bản "
                  "mới. Lát nữa bạn {again}.",
        "lists": "Máy chưa đọc được danh sách kho phần mềm. Bạn sửa theo lời báo dưới đây rồi {again}.",
        "foreign-src": "Kho {place} mà bạn tự thêm chưa có gói cho bản mới, hoặc đang không đọc được. Khi nâng, máy sẽ tắt "
                       "kho này. Khi nào kho có bản mới thì bạn bật lại trong Nguồn phần mềm.",
        "old-address": "Địa chỉ kho {place} có ghi tên bản cũ. Bạn xem trên trang web của kho đó có địa chỉ nào cho Ubuntu "
                       "26.04 không.",
        "new-address": "Kho {place} để bản mới ở địa chỉ khác. Khi nâng, máy tự đổi sang địa chỉ đó, bạn không phải làm gì.",
        "mixed": "Kho {place} trên máy đã trỏ sang bản mới, tức là có người đang nâng dở bằng tay. Bạn mở Góp ý & hỗ trợ và nhắn "
                 "cho bọn mình để được giúp.",
        "behind": "Phần mềm này không lên được bản cho CaramOS 2: {names}. Thường là do kho chưa có bản mới, hoặc có người "
                  "đã đặt cho máy giữ bản cũ (trong thư mục /etc/apt/preferences.d). Bạn xem lại rồi {again}.",
        "stays": "Phần mềm này ở lại bản đang có, vì bản trong kho mới thấp hơn, hoặc có người đã đặt cho máy giữ bản cũ: "
                 "{names}. Bạn không phải làm gì trước khi nâng. Nâng xong mà không mở được thì bạn cài lại.",
        "dropped": "CaramOS 2 không còn phần mềm này: {names}. Bản đang có vẫn ở lại máy nhưng không được cập nhật nữa. Không "
                   "dùng tới thì bạn nên gỡ đi.",
        "mysql": "Nâng xong, MySQL trên máy là bản 8.4. Bản này đổi dữ liệu sang kiểu mới, MySQL 8.0 không đọc lại được. Bạn chạy "
                 "dòng lệnh dưới đây trước khi nâng, để cất riêng một bản dữ liệu vào thư mục của bạn. Tài khoản MySQL còn đăng nhập "
                 "kiểu cũ (mysql_native_password, hay gặp ở trang web PHP lâu năm) sẽ không vào được nữa, nên bạn đổi kiểu đăng nhập "
                 "cho các tài khoản đó trước.",
        "mysql-setting": "MySQL 8.4 không còn những cài đặt dưới đây. Chỉ cần sót một dòng là MySQL không khởi động được, và "
                         "máy không nâng xong:\n{lines}\nBạn mở file bằng quyền quản trị, thêm dấu # vào đầu dòng, lưu lại rồi {again}.",
        "mariadb": "Nâng xong, MariaDB trên máy là bản 11.8. Bản này đổi dữ liệu sang kiểu mới, MariaDB 10.11 không đọc lại được. Bạn "
                   "chạy dòng lệnh dưới đây trước khi nâng, để cất riêng một bản dữ liệu vào thư mục của bạn.",
        "mariadb-setting": "MariaDB 11.8 không còn nhận những cài đặt dưới đây. Chỉ cần sót một dòng là sau khi nâng, MariaDB không "
                           "khởi động được:\n{lines}\nBạn mở file bằng quyền quản trị, thêm dấu # vào đầu dòng, lưu lại rồi {again}.",
        "postgresql": "Dữ liệu PostgreSQL {version} trên máy (cụm {cluster}) vẫn nằm yên và vẫn dùng được sau khi nâng, nhưng PostgreSQL "
                      "{version} không được cập nhật nữa. Bạn đừng gỡ nó khi chưa chuyển dữ liệu. Nâng xong, bạn chạy dòng lệnh dưới đây "
                      "để chuyển dữ liệu sang PostgreSQL 18.",
        "foreign-pkg": "Phần mềm lấy từ kho {place} chưa có bản cho CaramOS 2: {names}. Bạn gỡ đi, hoặc chờ kho ra bản mới "
                       "rồi {again}.",
        "local-pkg": "Phần mềm này được cài từ file riêng, không kho nào có: {names}. Nâng xong, bản đang có vẫn ở lại máy. Nếu "
                     "không mở được nữa thì bạn cài lại từ App Center, hoặc tải bản dành cho Ubuntu 26.04 trên trang của phần "
                     "mềm đó.",
        "held": "Phần mềm này đang bị giữ ở bản cũ nên chưa nâng được: {names}. Bạn chạy dòng lệnh dưới đây để bỏ giữ rồi "
                "{again}.",
        "missing": "Kho phần mềm chưa có đủ các phần của CaramOS 2: còn thiếu {names}. Lát nữa bạn {again}.",
        "removes": "Nâng lúc này thì máy mất phần mềm đang dùng: {names}. Không cần nữa thì bạn gỡ đi rồi {again}. Còn cần thì "
                   "bạn chờ phần mềm đó ra bản cho CaramOS 2.",
        "solver": "Chưa tính được cách nâng máy này. Bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình để được giúp.",
        "disk": "Ổ chứa {folder} còn trống {free}, mà cần {needed} để tải về, chạy thử và cất bản sao hệ thống. Bạn dọn bớt "
                "rồi {again}.",
        "boot": "Phân vùng /boot còn trống {free}, mà cần {needed} để chứa nhân Linux mới (phần lõi của hệ thống). Bạn gỡ "
                "bớt nhân cũ rồi {again}.",
        "efi": "Phân vùng khởi động /boot/efi còn trống {free}, mà cần {needed}. Trong đó có file khởi động của máy, có khi "
               "của cả Windows, nên bạn đừng tự xóa. Mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "unmeasured": "Chưa đo được hệ thống trên máy chiếm bao nhiêu chỗ, nên chưa biết ổ đĩa có đủ chỗ cất bản sao không. "
                      "Bạn {again}. Vẫn vậy thì mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "no-way": "Máy chưa có chỗ cất bản sao hệ thống, nên nâng xong sẽ không quay về được. Bạn dọn bớt ổ đĩa, hoặc bật "
                  "Timeshift, rồi {again}.",
        "battery": "Pin còn {detail}%. Bạn cắm sạc trước khi nâng nhé.",
        "metered": "Máy đang dùng mạng tính tiền theo dung lượng, mà nâng cấp phải tải nhiều. Bạn nên đổi sang mạng khác trước "
                   "khi tải.",
        "metered-unknown": "Chưa rõ mạng đang dùng có tính tiền theo dung lượng không, mà nâng cấp phải tải nhiều. Đang "
                           "dùng 4G hay phát Wi-Fi từ điện thoại thì bạn đổi mạng khác trước khi tải.",
    },
    "en": {
        "untried": "We have not finished testing the upgrade of the {names} edition. This computer has to wait for a later "
                   "version of this tool.",
        "live": "This computer runs from a USB stick or a disc. Start the system on its own drive, then try again.",
        "file-system": "{folder} is on a {kind} partition, where the upgrade cannot be tried out first. Move {folder} to an "
                       "ext4 partition, then {again}.",
        "cgroup1": "This computer is set to start with the old control groups (cgroup v1), which CaramOS 2 does not "
                   "support. Take {detail} out of the settings of GRUB, the program that starts the computer "
                   "(/etc/default/grub), run sudo update-grub, restart, then {again}.",
        "nvidia470": "The NVIDIA card needs the driver {detail}, which CaramOS 2 no longer has. Please stay on CaramOS "
                     "1.7; it gets updates until April 2029.",
        "veyon-lab": "This is the teacher's computer of a lab with Veyon. Computers on CaramOS 2 and on CaramOS 1.7 work "
                     "together in one room, so lessons continue as before once this one is upgraded. The students' "
                     "computers can follow one by one, or stay on CaramOS 1.7. Every computer of the room needs Veyon "
                     "4.11: on each one, open App Center and look for Veyon; where the older Veyon 4.7 is installed, "
                     "install “Veyon 4.11 (new)”. The room, its code and the paired computers stay as they are. It is "
                     "best to upgrade outside lessons, since the computer cannot be used while it upgrades.",
        "veyon-pupil": "This is a student computer of a lab with Veyon. Computers on CaramOS 2 and on CaramOS 1.7 work together "
                       "in one room, so the lab goes one computer at a time and the others keep working. The teacher, or whoever "
                       "looks after the lab, upgrades this one with the administrator password, outside lessons, since the "
                       "computer cannot be used while it upgrades. Every computer of the room needs Veyon 4.11 first: where the "
                       "older Veyon 4.7 is installed, install “Veyon 4.11 (new)” from App Center.",
        "epoptes-lab": "This lab uses Epoptes, which CaramOS 2 no longer has: after the upgrade the teacher would not see the "
                       "students' computers any more. Change the whole lab to Veyon first, still on CaramOS 1.7. On the "
                       "teacher's computer open Computer Lab, choose “Stop being the teacher's computer”, then set it up again "
                       "with Veyon. On each student's computer open Computer Lab and choose “Pair again”. After that the "
                       "lab can go to CaramOS 2 one computer at a time, and those still on CaramOS 1.7 keep working with it.",
        "veyon-old": "This computer keeps Veyon 4.7, the older version, which cannot be installed on CaramOS 2. Open App Center "
                     "and install “Veyon 4.11 (new)”: the room, its code and the paired computers stay as they are. Use it for "
                     "a few lessons, and if it goes well, {again}.",
        "dkms": "These drivers were added to this computer separately, and CaramOS 2 has no new version of them: {names}. "
                "What needs them, such as Wi-Fi or the graphics card, could stop working. Remove them, or install the "
                "versions for Ubuntu 26.04, then {again}.",
        "dkms-kernel": "These do not work with the new Linux kernel of CaramOS 2 yet: {names}. If your Wi-Fi, your screen or "
                       "your VirtualBox machines need them, please stay on CaramOS 1.7; it gets updates until April 2029. If "
                       "nothing needs them any more, remove them with the command below, then {again}.",
        "home": "Some accounts have trouble with their home folder:",
        "encrypted-home": "The home folders of {names} are encrypted and locked right now, so the settings in "
                          "them could not be checked. The data stays as it is. To have them looked at first, let the "
                          "owner log in, then {again}.",
        "unseen-home": "The settings of {names} could not be checked: the home folder is not on this computer now, or "
                       "a server of an office or a school keeps the account. The data stays as it is. If the folder "
                       "is on an external drive, plug it in, then {again}.",
        "dpkg-broken": "An earlier install did not finish: {names}. Run the line below, then {again}.",
        "offline": "There is no network. Connect, then {again}.",
        "source": "The repository {place} cannot be read for CaramOS 2. The network may be unsteady, or the repository "
                  "does not have the new release yet. Later, {again}.",
        "lists": "The list of repositories cannot be read. Repair what apt names below, then {again}.",
        "foreign-src": "The repository {place}, which you added, has nothing for the new release yet, or does not answer. "
                       "The upgrade switches it off. Turn it on again in Software Sources once it is ready.",
        "old-address": "The address of the repository {place} names the old release. Please look on its website for an address "
                       "for Ubuntu 26.04.",
        "new-address": "The repository {place} keeps the new release at another address. The upgrade changes the address for you.",
        "mixed": "The repository {place} on this computer already points to the new release: somebody has begun the "
                 "upgrade by hand. Open Feedback & Help and write to us, and we will help you.",
        "behind": "This software would not be updated to its version for CaramOS 2: {names}. Either the repository "
                  "does not have it yet, or somebody has told this computer to keep the old one (in the folder "
                  "/etc/apt/preferences.d). Look into that, then {again}.",
        "stays": "This software stays at the version that is here, because the new repositories have an older one, or "
                 "because somebody has told this computer to keep it: {names}. There is nothing to do before the upgrade. "
                 "What does not open afterwards has to be installed again.",
        "dropped": "CaramOS 2 no longer has this software: {names}. It stays on the computer and gets no more updates. If you do "
                   "not use it, please remove it.",
        "mysql": "The upgrade brings MySQL 8.4, which rewrites your databases in a form that MySQL 8.0 cannot read. Save a copy in "
                 "your own folder first, with the line below. MySQL accounts that still log in the old way (mysql_native_password, "
                 "common with older PHP sites) will be locked out, so change those before you upgrade.",
        "mysql-setting": "MySQL 8.4 no longer has the settings below. It does not start while one of them is there, and the "
                         "upgrade would not finish:\n{lines}\nOpen the file as administrator, put a # at the start of the line, save it, then {again}.",
        "mariadb": "The upgrade brings MariaDB 11.8, which rewrites your databases in a form that MariaDB 10.11 cannot read. Save a "
                   "copy in your own folder first, with the line below.",
        "mariadb-setting": "MariaDB 11.8 no longer accepts the settings below. After the upgrade it would not start while one of them "
                           "is there:\n{lines}\nOpen the file as administrator, put a # at the start of the line, save it, then {again}.",
        "postgresql": "Your databases in PostgreSQL {version} (cluster {cluster}) stay as they are and keep working "
                      "after the upgrade, but PostgreSQL {version} gets no more updates. Keep it until the data is "
                      "moved: after the upgrade, the line below moves it to PostgreSQL 18.",
        "foreign-pkg": "This software from {place} does not exist for CaramOS 2 yet: {names}. Remove it, or wait for "
                       "the repository, then {again}.",
        "local-pkg": "This software came as a single file, and no repository has it: {names}. The version that is here stays "
                     "after the upgrade. If it no longer opens, install it again from App Center, or get the version for "
                     "Ubuntu 26.04 from its website.",
        "held": "This software is held at its old version, which stops the upgrade: {names}. Run the line below to "
                "let it go, then {again}.",
        "missing": "The repositories do not have everything for CaramOS 2 yet. Missing: {names}. Later, {again}.",
        "removes": "Upgrading now would remove software that you use: {names}. If you no longer need it, remove it and "
                   "{again}. If you do, wait until it comes for CaramOS 2.",
        "solver": "No way to upgrade this computer was found. Open Feedback & Help and write to us, and we will help you.",
        "disk": "The drive of {folder} has {free} free. {needed} is needed for the download, the trial run and the copy of "
                "the system. Make room, then {again}.",
        "boot": "The partition /boot has {free} free, and the new Linux kernel, the core of the system, needs {needed}. "
                "Remove old kernels, then {again}.",
        "efi": "The start partition /boot/efi has {free} free, and {needed} is needed. It has the files that start this "
               "computer, and often those of Windows, so please do not delete anything there. Open Feedback & Help and "
               "write to us.",
        "unmeasured": "The size of the system could not be measured, so it is not known whether a copy of it fits on "
                      "the disk. Please {again}. If that does not help, open Feedback & Help and write to us.",
        "no-way": "There is no room for a copy of the system, so there would be no way back. Make room on the disk, or set up "
                  "Timeshift, then {again}.",
        "battery": "The battery is at {detail}%. Please plug in the charger before the upgrade.",
        "metered": "This network is metered, and the upgrade downloads a lot. Please use another network for the download.",
        "metered-unknown": "This computer cannot tell whether you pay for this network by the megabyte, and the upgrade "
                           "downloads a lot. If it is mobile data or the hotspot of a phone, use another network for the "
                           "download.",
    },
}

# How a download can end before all is here (fetch.py).
ENDS = {
    "vi": {
        "fetch-metered": "Máy đang dùng mạng tính tiền theo dung lượng nên chưa tải gì. Bạn đổi sang mạng khác rồi {again}.",
        "fetch-offline": "Mất mạng giữa lúc tải. Bạn xem lại mạng rồi {again}, máy tải tiếp phần còn thiếu.",
        "fetch-room": "Ổ đĩa gần đầy nên máy ngừng tải. Bạn dọn bớt rồi {again}.",
        "fetch-renewed": "Kho phần mềm vừa thay gói mới đúng lúc máy đang tải. Lát nữa bạn {again}.",
        "fetch-damaged": "Có file tải về bị hỏng, tải lại vẫn hỏng. Bạn thử mạng khác rồi {again}.",
        "fetch-failed": "Chưa tải được phần mềm của bản mới. Lát nữa bạn {again}.",
    },
    "en": {
        "fetch-metered": "This network is metered, so nothing was downloaded. Use another network, then {again}.",
        "fetch-offline": "The network went away during the download. Check it, then {again}: only the rest is downloaded.",
        "fetch-room": "The disk is nearly full, so the download stopped. Make room, then {again}.",
        "fetch-renewed": "A repository got newer packages during the download. A little later, {again}.",
        "fetch-damaged": "Some files arrived damaged, even at the second try. Use another network, then {again}.",
        "fetch-failed": "The software of the new release could not be downloaded. Later, {again}.",
    },
}

# What the rehearsal found (rehearse.py), and the checks after the upgrade. {names} are all the lines of one kind; {help} is a
# sentence. Paths and the words of a program come below (found()).
FOUND = {
    "vi": {
        "package": "Có phần mềm không cài được bản mới: {names}. {help}",
        "apt": "Việc cài phần mềm của bản mới dừng giữa chừng. {help}",
        "clash": "Chưa nâng được máy vì phần mềm {names}. Bạn gỡ phần mềm này ra rồi {again}, nâng xong thì cài lại trên CaramOS 2. File và "
                 "cài đặt riêng của bạn vẫn còn nguyên.",
        "dpkg": "Cài xong nhưng còn phần mềm chưa ổn. {help}",
        "depends": "Cài xong nhưng có phần mềm thiếu phần nó cần. {help}",
        "removed": "Nâng xong thì mất {names}, dù lúc xem máy chưa thấy. Còn cần phần mềm này thì bạn chưa nên nâng. {help}",
        "missing": "Nâng xong thì thiếu {names}. {help}",
        "unwanted": "Nâng xong vẫn còn {names}, là phần mềm đáng lẽ phải gỡ. {help}",
        "caramos": "Phần mềm của CaramOS 2 chưa vào đủ. {help}",
        "typing": "Bộ gõ tiếng Việt chưa lên bản dành cho CaramOS 2, nâng lúc này có thể không gõ được tiếng Việt. {help}",
        "login": "Nâng xong có thể không đăng nhập được. {help}",
        "identity": "Nâng xong, hệ thống vẫn ghi tên bản cũ. {help}",
        "setting": "Nâng xong thì ngôn ngữ, múi giờ, bàn phím hoặc tên máy không còn như bạn đã chọn. {help}",
        "source": "Nâng xong, có kho phần mềm không dùng được với bản mới: {names}. {help}",
        "initrd": "Nhân Linux mới (phần lõi của hệ thống) chưa khởi động được. {help}",
        "module": "Driver {names} không chạy được trên CaramOS 2, thiết bị dùng driver này sẽ ngừng chạy. Bạn gỡ driver này, "
                  "hoặc cài bản dành cho Ubuntu 26.04, rồi {again}.",
        "picture": "Nâng xong thì máy có thể không lên hình: nhân Linux mới không có driver cho card màn hình đang dùng {names}. Bạn "
                   "cứ dùng tiếp CaramOS 1.7, bản này còn được cập nhật tới tháng 4/2029. {help}",
        "network": "Nâng xong thì máy có thể mất mạng: nhân Linux mới không có driver cho card Wi-Fi hay card mạng đang dùng "
                   "{names}. Bạn cứ dùng tiếp CaramOS 1.7, bản này còn được cập nhật tới tháng 4/2029. {help}",
        "grub": "Chưa ghi được menu khởi động. {help}",
        "room": "Ổ đĩa gần đầy giữa lúc chạy thử. Bạn dọn bớt rồi {again}.",
        "copy": "Chưa tạo được bản sao của máy để chạy thử. Bạn khởi động lại máy rồi {again}.",
        "changed": "Phần mềm trên máy cứ thay đổi trong lúc chạy thử. Bạn chờ các việc cài đặt khác xong rồi {again}.",
        "system": "Nâng cấp sẽ làm mất vài file trên máy mà không phần mềm nào giữ. File nào bạn cần thì chép sang thư mục "
                  "riêng của bạn trước. {help}",
        "place": "Nâng cấp sẽ động vào thư mục riêng của tài khoản, việc này không được phép xảy ra. {help}",
        "account": "Có tài khoản không giữ được cài đặt. {help}",
        "data": "Bản nâng cấp sẽ đụng tới dữ liệu của {names} trên máy này mà chưa chắc giữ được nguyên vẹn. Bạn đừng chuyển hay xóa "
                "file nào của {names}, vì phần mềm này đang dùng chúng. Bạn cứ dùng tiếp CaramOS 1.7, bản này còn được cập nhật "
                "tới tháng 4/2029. {help}",
        "rewritten": "Nâng cấp sẽ ghi đè vài file trên máy, nội dung đang có trong đó sẽ mất. File nào bạn tự tạo thì chuyển "
                     "sang thư mục khác rồi {again}.",
        "kept": "Vài file cài đặt của hệ thống đã được sửa trên máy này, nên máy giữ nguyên bản đang có. Bạn không phải làm "
                "gì. Phần nào chạy lạ sau khi nâng thì so với bản mới nằm ngay cạnh, tên có đuôi .dpkg-dist hoặc .ucf-dist.",
        "saved": "Vài file hệ thống trên máy này sẽ được thay bằng bản mới. Bạn không phải làm gì: trước khi nâng, máy cất bản đang có "
                 "vào thư mục /var/backups/caramos-1.7. File nào bạn từng tự sửa thì nâng xong mở ở đó để xem lại.",
    },
    "en": {
        "package": "The new version of some software does not install: {names}. {help}",
        "apt": "The new software stopped installing halfway. {help}",
        "clash": "{names} cannot be upgraded to CaramOS 2 together with the system. Remove it, {again}, and install "
                 "it once more on CaramOS 2. Your own files and settings stay.",
        "dpkg": "Everything was installed, and some software is still not in order. {help}",
        "depends": "Everything was installed, and some software lacks something that it needs. {help}",
        "removed": "The upgrade removes {names}, which the first check did not show. If you need this software, do "
                   "not upgrade yet. {help}",
        "missing": "After the upgrade {names} would be missing. {help}",
        "unwanted": "After the upgrade {names} would still be here, and should not be. {help}",
        "caramos": "The software of CaramOS 2 did not all arrive. {help}",
        "typing": "The Vietnamese input method did not get its version for CaramOS 2, so typing Vietnamese could fail. {help}",
        "login": "After the upgrade, it might not be possible to log in. {help}",
        "identity": "After the upgrade the system would still carry its old name. {help}",
        "setting": "After the upgrade the language, the time zone, the keyboard or the name of this computer would not be what you chose. {help}",
        "source": "After the upgrade these repositories would not work with the new release: {names}. {help}",
        "initrd": "The new Linux kernel, the core of the system, could not start. {help}",
        "module": "The driver {names} does not work with CaramOS 2. The devices that need it would stop working. Remove it, or "
                  "install the version for Ubuntu 26.04, then {again}.",
        "picture": "The computer might start without a picture: the new Linux kernel has no driver for the graphics card that "
                   "runs with {names} today. Please stay on CaramOS 1.7; it gets updates until April 2029. {help}",
        "network": "The computer might lose its network: the new Linux kernel has no driver for the Wi-Fi or network card that "
                   "runs with {names} today. Please stay on CaramOS 1.7; it gets updates until April 2029. {help}",
        "grub": "The boot menu could not be written. {help}",
        "room": "The disk was nearly full during the trial run. Make room, then {again}.",
        "copy": "No copy of this computer could be made for the trial run. Restart the computer, then {again}.",
        "changed": "The software here kept changing during the trial run. Wait for other installs to finish, then {again}.",
        "system": "The upgrade would lose some files on this computer that belong to no software. Copy those that you "
                  "need to your own folder first. {help}",
        "place": "The upgrade would write in somebody's home folder, which must never happen. {help}",
        "account": "Some accounts would not keep their settings. {help}",
        "data": "The upgrade would change data of {names} on this computer, and may not keep all of it. Do not move or delete any file "
                "of {names}: the program is using them. Keep using CaramOS 1.7, which gets updates until April 2029. {help}",
        "rewritten": "The upgrade would overwrite some files here, and what is in them now would be lost. Move those that you "
                     "made yourself to another folder, then {again}.",
        "kept": "Some settings files of the system were changed on this computer, so they stay as they are. There is nothing to "
                "do. If something behaves oddly after the upgrade, compare them with the new versions beside them, whose names "
                "end in .dpkg-dist or .ucf-dist.",
        "saved": "Some system files on this computer will be replaced. There is nothing to do: the ones of today are put into "
                 "/var/backups/caramos-1.7 before the upgrade. If you changed one of them yourself, look there afterwards.",
    },
}

# The look says it before the download, and the rehearsal after it, in the same words.
for _lang, _found in FOUND.items():
    _found["untried"] = PROBLEMS[_lang]["untried"]

# The names in these are for the sentence.
NAMED = ("package", "clash", "removed", "missing", "unwanted", "source", "module", "picture", "network", "untried", "data")
# These have nothing below their sentence.
ALONE = ("room", "changed")

# What an account loses, in one list.
LOSSES = {
    "vi": {"app": "ứng dụng {names}", "program": "chương trình {names}", "look": "giao diện {names}",
           "applet": "tiện ích {names} của Cinnamon", "plugin": "phần {names} trên thanh của Xfce",
           "setting": "{count} cài đặt mà bản mới không dùng nữa", "session": "kiểu đăng nhập {names}"},
    "en": {"app": "{names}", "program": "{names}", "look": "the look {names}",
           "applet": "{names} of Cinnamon", "plugin": "{names} of the Xfce panel",
           "setting": "settings that the new release does not use ({count})", "session": "the session {names}"},
}

# The same codes when `detail` is another than usual.
VARIANTS = {
    "vi": {
        "clock": "Ngày giờ trên máy đang bị chậm nên chưa đọc được kho phần mềm. Bạn chỉnh lại ngày giờ rồi {again}.",
        "unreadable": "Danh sách phần mềm của máy đang bị lỗi, dpkg không đọc được. {help}",
        "cgroup": "Máy đang chạy theo kiểu cũ của Linux (cgroup v1), CaramOS 2 không chạy được kiểu này. Bạn xem lại các "
                  "tham số khởi động trong GRUB (chương trình khởi động máy) rồi {again}.",
        "no-way-drive": "Một phần của hệ thống nằm trên ổ đĩa mà lúc khởi động máy không tự mở được, nên chưa cất được bản sao để "
                        "quay về. {help}",
        "efi-missing": "Máy khởi động từ phân vùng /boot/efi, mà lúc này hệ thống không thấy phân vùng đó. Bạn khởi động "
                       "lại rồi {again}. Vẫn vậy thì mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "efi-read-only": "Phân vùng khởi động /boot/efi đang chỉ cho đọc, không ghi được. Bạn khởi động lại rồi {again}. "
                         "Vẫn vậy thì phân vùng này có thể đang lỗi, bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
    },
    "en": {
        "clock": "The date and time of this computer are behind, so the repositories cannot be read. Set them right, then "
                 "{again}.",
        "unreadable": "The list of installed software is damaged, and dpkg cannot read it. {help}",
        "cgroup": "This computer runs with the old control groups (cgroup v1), which CaramOS 2 does not support. Have a "
                  "look at the start options in GRUB, the program that starts the computer, then {again}.",
        "no-way-drive": "A part of the system is on a drive that cannot be opened at startup, so no copy for the way "
                        "back can be made. {help}",
        "efi-missing": "This computer starts from the partition /boot/efi, and the system does not see it now. Restart, "
                       "then {again}. If that does not help, open Feedback & Help and write to us.",
        "efi-read-only": "Nothing can be written to the start partition /boot/efi. Restart, then {again}. If that "
                         "does not help, the partition may be damaged: open Feedback & Help and write to us.",
    },
}

COMMANDS = {
    "dpkg-broken": "sudo dpkg --configure -a && sudo apt --fix-broken install",
    "held": "sudo apt-mark unhold {detail}",
    "dkms-kernel": "sudo apt remove {detail}",
    "mysql": "sudo mysqldump --all-databases --routines --events --single-transaction > ~/mysql.sql",
    "mariadb": "sudo mariadb-dump --all-databases --routines --events --single-transaction > ~/mariadb.sql",
    "postgresql": "sudo pg_upgradecluster {detail}",
}
# Drivers that no menu shows, as people speak of them.
BROADCOM = {"vi": "driver Wi-Fi Broadcom ({name})", "en": "Broadcom's Wi-Fi driver ({name})"}
DRIVERS = {"broadcom-sta-dkms": BROADCOM, "bcmwl-kernel-source": BROADCOM}
# What rehearse.py says of an account whose settings are others afterwards. Everything else is a program's own words.
OTHER_SETTINGS = re.compile(r"(\d+) settings are not what they were")
PPA = re.compile(r"ppa\.launchpad(?:content)?\.net")

# word -> {"vi": .., "en": .., "new": ..}, as names.known() gives them.
Names = Mapping[str, Mapping]


def word(lang: str, key: str, **values: object) -> str:
    return WORDS[lang][key].format(**values)


def named(lang: str, one: str, names: Names | None) -> str:
    """The name that the person knows, or the word itself when the menu has none."""
    return str(names[one][lang]) if names and one in names else printable(one)


def place(address: str) -> str:
    """A repository as people speak of it: `download.docker.com`, `PPA somebody/something`."""
    parts = urlsplit(address.split(" ")[0])
    folders = parts.path.strip("/").split("/")
    if not parts.hostname:
        return printable(address)
    if PPA.fullmatch(parts.hostname) and len(folders) >= 2:
        return printable(f"PPA {folders[0]}/{folders[1]}")
    return printable(parts.hostname)


def _to_do(lang: str, key: str, window: bool) -> dict[str, str]:
    """What a sentence asks for: a button in the window, a command in a terminal."""
    return {"again": word(lang, f"{key}-window" if window else key), "help": word(lang, "help")}


def problem(lang: str, code: str, detail: str, *, names: Names | None = None, window: bool = False) -> tuple[str, str, str]:
    """A sentence, a command to copy or "", and the words of apt or dpkg or ""."""
    to_do = _to_do(lang, "again", window)
    if code == "dpkg-broken" and ("\n" in detail or ": " in detail):
        return VARIANTS[lang]["unreadable"].format(**to_do), "", detail
    sentence, words = PROBLEMS[lang][code], detail.split()
    if code == "offline" and detail == "clock":
        sentence = VARIANTS[lang]["clock"]
    elif code == "cgroup1" and not detail:
        sentence = VARIANTS[lang]["cgroup"]
    elif code == "efi" and detail in ("missing", "read-only"):
        return VARIANTS[lang][f"efi-{detail}"].format(**to_do), "", ""
    if code == "no-way":
        # The answer of wayback.choose(): why, the bytes needed, the bytes free.
        why, needed, free = words or ("", "0", "0")
        if why == "drive":
            return VARIANTS[lang]["no-way-drive"].format(**to_do), "", ""
        if why == "unmeasured" or int(needed) and int(free):
            return problem(lang, *(("unmeasured", "") if why == "unmeasured" else ("disk", f"/ {needed} {free}")), window=window)
        return sentence.format(**to_do), "", ""
    if code == "home":
        # The lines for each account are those of caramos-convert, which says above them what it is about.
        lines, command = convert_texts._home(lang, detail, to_do["again"])
        return "\n".join([sentence, *lines.split("\n")[1:]]), command, ""
    values = {"detail": detail, "place": place(detail), **to_do}
    if code == "foreign-pkg":
        values |= {"place": place(words[0]), "names": ", ".join(named(lang, one, names) for one in words[1:])}
    elif code == "file-system":
        values |= {"folder": words[0], "kind": words[1]}
    elif code in ("disk", "boot", "efi"):
        needed, free = map(int, words[-2:])
        values |= {"folder": word(lang, "system") if words[0] == "/" else words[0], "needed": plain_size(lang, needed), "free": plain_size(lang, free)}
    elif code in ("encrypted-home", "unseen-home"):
        values["names"] = joined(lang, words)
    elif code == "dkms-kernel":
        values["names"] = ", ".join(DRIVERS[one][lang].format(name=one) if one in DRIVERS else named(lang, one, names) for one in words)
    elif code == "postgresql":
        values |= {"version": words[0], "cluster": words[1]}
    elif code in ("mysql-setting", "mariadb-setting"):
        lines = re.findall(r"(?m)^(.+):(\d+) (\S+)$", detail)
        values["lines"] = "\n".join(f"• {word(lang, 'line-of', file=printable(file), number=number)}: {one}" for file, number, one in lines)
    elif code == "dkms":
        # card/1.0
        values["names"] = ", ".join(re.sub("/(.+)", r" (\1)", one) for one in words)
    else:
        values["names"] = ", ".join(named(lang, one, names) for one in words)
    return sentence.format(**values), COMMANDS.get(code, "").format(detail=detail), detail if code in ("solver", "lists") else ""


def end(lang: str, code: str, *, window: bool = False) -> str:
    """How a download ended. `metered` has one more way out, which only a terminal has."""
    sentence = ENDS[lang][code].format(**_to_do(lang, "once-more", window))
    return sentence if window or code != "fetch-metered" else f"{sentence} {word(lang, 'even-metered')}"


# So many of the files that are put aside stand in the list. There can be hundreds (aside.MOST_FILES), and all are in the folder.
MOST_SAVED = 20


def found(lang: str, code: str, items: Sequence[Finding], *, names: Names | None = None, window: bool = False) -> tuple[str, list[str]]:
    """All findings of one kind: what they mean and what to do, and the lines that belong below it."""
    words = [one.words for one in items if one.words]
    as_place = place if code == "source" else (lambda one: named(lang, one, names))
    to_do = _to_do(lang, "once-more", window)
    if code in NAMED or not words:   # nothing stands below the sentence
        to_do["help"] = word(lang, "help-names")
    sentence = FOUND[lang][code].format(names=", ".join(map(as_place, words)), **to_do)
    if code == "account":
        return sentence, [_kept_badly(lang, one) for one in items]
    if code == "place":
        return sentence, [f"{printable(one.account)}: {one.words}" for one in items]
    if code == "saved" and len(words) > MOST_SAVED:
        words = [*words[:MOST_SAVED], word(lang, "more-saved", count=len(words) - MOST_SAVED)]
    return sentence, [] if code in (*NAMED, *ALONE) else words


def _kept_badly(lang: str, one: Finding) -> str:
    match = OTHER_SETTINGS.fullmatch(one.words)
    return word(lang, "other-settings", name=printable(one.account), count=match[1]) if match else word(
        lang, "no-settings", name=printable(one.account), why=printable(one.words))


def losses(lang: str, items: Sequence[Finding], names: Names | None = None) -> list[str]:
    """What the accounts will not find any more: a sentence for each, one for the apps that only change their program, and
    what to do about the rest."""
    accounts: dict[str, dict[str, list[str]]] = {}
    follow: list[str] = []
    for one in items:
        kind = one.code.removeprefix(LOST_BY)
        if kind == "app" and names and names.get(one.words, {}).get("new"):
            follow.append(named(lang, one.words, names))
        else:
            accounts.setdefault(one.account, {}).setdefault(kind, []).append(named(lang, one.words, names))
    lines = []
    for name, lost in accounts.items():
        things = [LOSSES[lang][kind].format(names=joined(lang, lost[kind]), count=len(lost[kind])) for kind in LOSSES[lang] if kind in lost]
        lines.append(word(lang, "losing", name=printable(name), things="; ".join(things)))
    if follow:
        lines.append(word(lang, "followed", names=joined(lang, list(dict.fromkeys(follow)))))
    return [*lines, word(lang, "losing-then")] if accounts else lines


def plan(lang: str, installs: int, upgrades: int, removals: tuple[str, ...], download: int, growth: int,
         timeshift: bool, names: Names | None = None) -> list[str]:
    """What the upgrade would do, a line each. Of the packages that go the libraries are only counted: nobody knows their
    names. A program for the older 32-bit computers (`wine32:i386`) is a program."""
    shown = [named(lang, name, names) for name in sorted(removals) if not name.startswith("lib")]
    more = {"download": size(lang, download), "growth": size(lang, growth)}
    lines = [word(lang, "plan", installs=installs, upgrades=upgrades, removals=len(removals)),
             word(lang, "download" if growth > 0 else "no-growth", **more)]
    if shown:
        lines.append(word(lang, "removes", names=", ".join(dict.fromkeys(shown))))
    return [*lines, word(lang, "way-back-timeshift" if timeshift else "way-back")]
