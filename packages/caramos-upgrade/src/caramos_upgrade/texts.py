"""Every word that caramos-upgrade shows, in Vietnamese and in English. Each language is written on its own, the
Vietnamese first. The codes are those of support.py and of the look (checks.py); sizes and lists are written as caramos-convert does."""

from __future__ import annotations

import re

from caramos_convert import texts as convert_texts
from caramos_convert.texts import joined, plain_size, size

WORDS = {
    "vi": {
        "title": "Nâng máy này lên CaramOS 2",
        "busy": "Máy đang cài phần mềm khác. Bạn chờ xong rồi thử lại.",
        "open-elsewhere": "Lệnh này đang chạy ở chỗ khác rồi. Bạn chờ bên đó xong nhé.",
        "need-root": "Cần quyền quản trị: thêm sudo vào trước lệnh rồi chạy lại.",
        "again": "chạy lại sudo caramos-upgrade --check",
        "plan": "{upgrades} gói lên bản mới, {installs} gói cài thêm, {removals} gói gỡ đi.",
        "download": "Cần tải {download}. Nâng xong, hệ thống chiếm thêm {growth}.",
        "no-growth": "Cần tải {download}. Nâng xong, hệ thống không chiếm thêm chỗ.",
        "removes": "Các gói sẽ gỡ: {names}.",
        "way-back": "Đường quay về: máy tự cất một bản sao hệ thống trước khi nâng.",
        "way-back-timeshift": "Đường quay về: máy tạo một bản sao lưu bằng Timeshift trước khi nâng.",
        "problems": "Cần xử lý trước khi nâng:",
        "notes": "Bạn nên biết:",
        "details": "Máy báo:",
        "can": "Máy này lên CaramOS 2 được.",
        "cannot": "Máy này chưa lên CaramOS 2 được.",
        "unchanged": "Đây mới là xem thử, máy chưa đổi gì.",
        "stage-look": "Đang xem máy này…",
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
        "not-ready": "Chạy thử chưa ổn, nên máy chưa nâng. Bạn chưa rõ phải làm gì thì mở Góp ý & hỗ trợ, gửi các dòng ở "
                     "trên cho bọn mình.",
        "later": "Phần nâng thật chưa có trong bản này.",
        "losing": "{name} sẽ không còn: {things}.",
        "closed": "{name}: thư mục riêng đang khóa vì được mã hóa, nên chưa xem được. Dữ liệu vẫn để nguyên.",
        "away": "{name}: thư mục riêng nằm trên một ổ mà bản chạy thử không đọc được, nên chưa xem được. Dữ liệu vẫn để "
                "nguyên.",
    },
    "en": {
        "title": "Upgrade this computer to CaramOS 2",
        "busy": "Other software is being installed. Wait for it to finish, then try again.",
        "open-elsewhere": "This command is already running somewhere else. Please let that one finish.",
        "need-root": "This needs an administrator: put sudo before the command and run it again.",
        "again": "run sudo caramos-upgrade --check again",
        "plan": "Packages: {upgrades} upgraded, {installs} new, {removals} removed.",
        "download": "Download: {download}. The system takes {growth} more afterwards.",
        "no-growth": "Download: {download}. The system takes no more room afterwards.",
        "removes": "To be removed: {names}.",
        "way-back": "The way back: a copy of the system is put aside before the upgrade.",
        "way-back-timeshift": "The way back: a Timeshift snapshot is made before the upgrade.",
        "problems": "To fix before the upgrade:",
        "notes": "Good to know:",
        "details": "In the words of the program:",
        "can": "This computer can go to CaramOS 2.",
        "cannot": "This computer cannot go to CaramOS 2 yet.",
        "unchanged": "This was only a look; nothing has been changed.",
        "stage-look": "Looking at this computer…",
        "stage-fetch": "Downloading the software of the new release…",
        "stage-rehearse": "Trying the upgrade out on a copy of this computer. You can go on working…",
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
        "not-ready": "The trial run did not go well, so the upgrade does not start. If you are not sure what to do, open "
                     "Feedback & Help and send us the lines above.",
        "later": "This version cannot do the real upgrade yet.",
        "losing": "{name} will no longer have: {things}.",
        "closed": "{name}: the home folder is encrypted and closed now, so nobody could look at it. The data stays as it is.",
        "away": "{name}: the home folder is on a drive that the trial run cannot read, so nobody could look at it. The data "
                "stays as it is.",
    },
}

# The answers of support.py.
REFUSALS = {
    "vi": {
        "arch": "Hệ điều hành trên máy không phải bản 64 bit cho chip Intel hoặc AMD, mà CaramOS chỉ có bản đó.",
        "not-caramos": "Máy này không chạy CaramOS. Lệnh này chỉ dùng để đưa máy CaramOS 1.x lên CaramOS 2.",
        "done": "Máy này đã là CaramOS 2 rồi, không cần nâng nữa.",
        "byhand": "Công cụ nâng cấp của Linux Mint đã chạy trên máy này, nên phần CaramOS không còn khớp với hệ thống. Bạn "
                  "đừng chạy tiếp công cụ đó. Mở Góp ý & hỗ trợ và nhắn cho bọn mình để được giúp sửa.",
        "converting": "Máy đang chuyển dở từ Linux Mint sang CaramOS. Bạn mở “Chuyển sang CaramOS” trong menu để làm nốt "
                      "trước đã.",
        "handover": "Máy chưa lên đủ CaramOS 1.7. Bạn mở Trung tâm cập nhật, cập nhật cho xong, khởi động lại rồi thử lại.",
        "edition": "Máy không dùng Cinnamon hay Xfce, mà CaramOS 2 chỉ có hai bản đó.",
        "mint-older": "Hệ thống trên máy còn ở bản Linux Mint cũ hơn 22.3 nên chưa lên thẳng được. Bạn mở Góp ý & hỗ trợ và "
                      "nhắn cho bọn mình.",
        "base": "Hệ thống trên máy không phải Linux Mint 22.3 như CaramOS 1.7 vẫn dùng, nên không nâng bằng cách này được.",
    },
    "en": {
        "arch": "The system on this computer is not one for 64-bit Intel or AMD processors, the only kind that CaramOS "
                "comes for.",
        "not-caramos": "This computer does not run CaramOS. The command only takes CaramOS 1.x to CaramOS 2.",
        "done": "This computer already runs CaramOS 2.",
        "byhand": "Linux Mint's own upgrade tool has been at work here, and CaramOS no longer fits the system below it. "
                  "Please do not run that tool again. Open Feedback & Help and write to us, and we will help you repair it.",
        "converting": "The change from Linux Mint to CaramOS is not finished here. Open “Convert to CaramOS” from the menu "
                      "and let it finish first.",
        "handover": "This computer does not have all of CaramOS 1.7 yet. Open the Update Center, install every update, "
                    "restart, then try again.",
        "edition": "CaramOS 2 comes with Cinnamon or Xfce, and this computer has neither.",
        "mint-older": "The Linux Mint below this CaramOS is older than 22.3, so it cannot go straight to CaramOS 2. Open "
                      "Feedback & Help and write to us.",
        "base": "The system below this CaramOS is not the Linux Mint 22.3 of CaramOS 1.7, so it cannot be upgraded this way.",
    },
}

# The problems of checks.py.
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
        "veyon-lab": "Máy này thuộc một phòng máy dùng Veyon. Máy giáo viên và máy học sinh phải lên CaramOS 2 cùng nhau, "
                     "nên bạn đừng nâng riêng từng máy.",
        "epoptes-lab": "Phòng máy này dùng Epoptes, mà CaramOS 2 không còn Epoptes: nâng xong, máy giáo viên không xem được máy "
                       "học sinh nữa. Bạn cho cả phòng chuyển sang Veyon trước, ngay trên CaramOS 1.7. Trên máy giáo viên, mở "
                       "Phòng máy, chọn “Thôi làm máy giáo viên” rồi thiết lập lại với Veyon. Trên từng máy học sinh, mở "
                       "Phòng máy và chọn “Ghép nối lại”. Xong thì cả phòng cùng lên CaramOS 2.",
        "veyon-old": "Máy này đang giữ Veyon 4.7 (bản cũ), mà CaramOS 2 không cài được bản đó. Bạn mở App Center và cài “Veyon "
                     "4.11 (bản mới)”: tên phòng, mã phòng và các máy đã ghép nối vẫn giữ nguyên. Dạy thử vài buổi thấy ổn thì "
                     "{again}.",
        "dkms": "Có driver được cài riêng cho máy này mà CaramOS 2 chưa biết lấy bản mới ở đâu: {names}. Nâng lúc này thì "
                "thiết bị dùng driver đó (như Wi-Fi hay card màn hình) có thể ngừng chạy. Bạn gỡ driver này, hoặc tìm bản "
                "hỗ trợ Linux 7.0, rồi {again}.",
        "home": "Có tài khoản trên máy đang vướng ở thư mục riêng:",
        "encrypted-home": "Thư mục riêng của {names} đang khóa vì được mã hóa. Dữ liệu vẫn để nguyên, còn cài đặt của tài "
                          "khoản sẽ được xem ở lần đăng nhập đầu tiên sau khi nâng.",
        "unseen-home": "Chưa xem được cài đặt của {names}: thư mục riêng lúc này không có trên máy, hoặc tài khoản do máy "
                       "chủ của cơ quan, trường học quản lý. Dữ liệu vẫn để nguyên.",
        "dpkg-broken": "Lần cài phần mềm trước còn dở: {names}. Bạn chạy dòng lệnh dưới đây rồi {again}.",
        "offline": "Máy chưa vào được mạng. Bạn kết nối mạng rồi {again}.",
        "source": "Kho phần mềm {detail} chưa đọc được cho CaramOS 2. Có thể mạng đang chập chờn, hoặc kho chưa có bản "
                  "mới. Lát nữa bạn {again}.",
        "lists": "Máy chưa đọc được danh sách kho phần mềm. Bạn sửa theo lời báo dưới đây rồi {again}.",
        "foreign-src": "Kho {detail} mà bạn tự thêm chưa có gói cho bản mới, hoặc đang không đọc được. Khi nâng, kho này "
                       "sẽ được tắt đi.",
        "old-address": "Địa chỉ kho {detail} có ghi tên bản cũ. Có thể hãng đã mở địa chỉ khác cho Ubuntu 26.04, bạn xem lại "
                       "hướng dẫn trên trang của họ.",
        "mixed": "Kho {detail} trên máy đã trỏ sang bản mới, tức là có người đang nâng dở bằng tay. Bạn mở Góp ý & hỗ trợ và nhắn "
                 "cho bọn mình để được giúp.",
        "behind": "Các gói này không lên được bản cho CaramOS 2: {names}. Thường là do kho chưa có bản mới, hoặc có người "
                  "đã đặt cho máy giữ bản cũ (trong thư mục /etc/apt/preferences.d). Bạn xem lại rồi {again}.",
        "stays": "Các gói này ở lại bản đang có, vì bản trong kho mới thấp hơn, hoặc có người đã đặt cho máy giữ bản cũ: "
                 "{names}.",
        "dropped": "CaramOS 2 không còn các gói này: {names}. Gói bạn đang có vẫn ở lại, nhưng sẽ không được cập nhật nữa.",
        "foreign-pkg": "Các gói lấy từ kho {address} chưa có bản cho CaramOS 2: {names}. Bạn gỡ các gói này, hoặc chờ kho "
                       "ra bản mới rồi {again}.",
        "local-pkg": "Không kho nào có các gói này, thường là gói bạn tự cài từ file: {names}. Khi nâng, các gói này vẫn ở lại "
                     "bản cũ, sau đó có thể phải cài bản mới.",
        "held": "Các gói này đang bị giữ ở bản cũ nên chưa nâng được: {names}. Bạn chạy dòng lệnh dưới đây để bỏ giữ rồi "
                "{again}.",
        "missing": "Kho phần mềm chưa có đủ gói cho CaramOS 2: còn thiếu {names}. Lát nữa bạn {again}.",
        "removes": "Nâng lúc này thì máy mất phần mềm đang dùng: {names}. Không cần nữa thì bạn gỡ đi rồi {again}. Còn cần thì "
                   "bạn chờ phần mềm đó ra bản cho CaramOS 2.",
        "solver": "Chưa tính được cách nâng máy này.",
        "disk": "Ổ chứa {folder} còn trống {free}, mà cần {needed} để tải về, chạy thử và cất bản sao hệ thống. Bạn dọn bớt "
                "rồi {again}.",
        "boot": "Phân vùng /boot còn trống {free}, mà cần {needed} để chứa nhân Linux mới (phần lõi của hệ thống). Bạn gỡ "
                "bớt nhân cũ rồi {again}.",
        "efi": "Phân vùng khởi động /boot/efi còn trống {free}, mà cần {needed}. Trong đó có file khởi động của máy, có khi "
               "của cả Windows, nên bạn đừng tự xóa. Mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "unmeasured": "Chưa đo được hệ thống trên máy chiếm bao nhiêu chỗ, nên chưa biết ổ đĩa có đủ chỗ cất bản sao không. "
                      "Bạn {again}. Vẫn vậy thì mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "battery": "Pin còn {detail}%. Bạn cắm sạc trước khi nâng nhé.",
        "metered": "Máy đang dùng mạng tính tiền theo dung lượng, mà nâng cấp phải tải nhiều.",
        "metered-unknown": "Chưa rõ mạng đang dùng có tính tiền theo dung lượng không, mà nâng cấp phải tải nhiều. Đang "
                           "dùng 4G hay phát Wi-Fi từ điện thoại thì bạn đổi mạng khác trước khi tải.",
    },
    "en": {
        "untried": "We have not finished testing the upgrade of the {names} edition, so this computer has to wait for a later "
                   "version of this tool.",
        "live": "This computer runs from a USB stick or a disc. Start the system on its own drive, then try again.",
        "file-system": "{folder} is on a {kind} partition, where the upgrade cannot be tried out first. Move {folder} to an "
                       "ext4 partition, then {again}.",
        "cgroup1": "This computer is set to start with the old control groups (cgroup v1), which CaramOS 2 does not "
                   "support. Take {detail} out of the settings of GRUB, the program that starts the computer "
                   "(/etc/default/grub), run sudo update-grub, restart, then {again}.",
        "nvidia470": "The NVIDIA card needs the driver {detail}, which CaramOS 2 no longer has. Please stay on CaramOS "
                     "1.7; it gets updates until April 2029.",
        "veyon-lab": "This computer belongs to a lab with Veyon. The computers of the teacher and the students have to go "
                     "to CaramOS 2 together, so please do not upgrade a single one.",
        "epoptes-lab": "This lab uses Epoptes, which CaramOS 2 no longer has: after the upgrade the teacher would not see the "
                       "students' computers any more. Change the whole lab to Veyon first, still on CaramOS 1.7. On the "
                       "teacher's computer open Computer Lab, choose “Stop being the teacher's computer”, then set it up again "
                       "with Veyon. On each student's computer open Computer Lab and choose “Pair again”. After that the whole "
                       "lab goes to CaramOS 2 together.",
        "veyon-old": "This computer keeps Veyon 4.7, the older version, which cannot be installed on CaramOS 2. Open App Center "
                     "and install “Veyon 4.11 (new)”: the room, its code and the paired computers stay as they are. Use it for "
                     "a few lessons, and if it goes well, {again}.",
        "dkms": "These drivers were added to this computer separately, and CaramOS 2 has no new version of them: {names}. "
                "What needs them, such as Wi-Fi or the graphics card, could stop working. Remove them, or get versions that "
                "support Linux 7.0, then {again}.",
        "home": "Some accounts have trouble with their home folder:",
        "encrypted-home": "The home folders of {names} are encrypted and closed now. The data stays as it is; the settings "
                          "are looked at when the owner first logs in after the upgrade.",
        "unseen-home": "Nobody could look at the settings of {names}: the home folder is not on this computer now, or a "
                       "server of an office or a school keeps the account. The data stays as it is.",
        "dpkg-broken": "An earlier install did not finish: {names}. Run the line below, then {again}.",
        "offline": "There is no network. Connect, then {again}.",
        "source": "The repository {detail} cannot be read for CaramOS 2. The network may be unsteady, or the repository "
                  "does not have the new release yet. Later, {again}.",
        "lists": "The list of repositories cannot be read. Repair what apt names below, then {again}.",
        "foreign-src": "The repository {detail}, which you added, has nothing for the new release yet, or does not answer. "
                       "The upgrade switches it off.",
        "old-address": "The address {detail} names the old release. The vendor may have another one for Ubuntu 26.04; please "
                       "look at the instructions on their site.",
        "mixed": "The repository {detail} on this computer is that of the new release already: somebody has begun the upgrade by "
                 "hand. Open Feedback & Help and write to us, and we will help you.",
        "behind": "These packages do not get their version for CaramOS 2: {names}. Either the repository does not have it "
                  "yet, or somebody has told this computer to keep the old one (in the folder /etc/apt/preferences.d). Look "
                  "into that, then {again}.",
        "stays": "These packages stay at the version that is here, because the new repositories have an older one, or "
                 "because somebody has told this computer to keep them: {names}.",
        "dropped": "CaramOS 2 no longer has these packages: {names}. What is installed stays, and gets no more updates.",
        "foreign-pkg": "These packages from {address} do not exist for CaramOS 2 yet: {names}. Remove them, or wait for "
                       "the repository, then {again}.",
        "local-pkg": "No repository has these packages, which were installed from a file: {names}. They are not upgraded, "
                     "and may have to be installed anew.",
        "held": "These packages are held at their old version, which stops the upgrade: {names}. Run the line below to "
                "let them go, then {again}.",
        "missing": "The repositories do not have everything for CaramOS 2 yet. Missing: {names}. Later, {again}.",
        "removes": "Upgrading now would take away software that you use: {names}. If you no longer need it, remove it and "
                   "{again}. If you do, wait until it comes for CaramOS 2.",
        "solver": "No way to upgrade this computer was found.",
        "disk": "The drive of {folder} has {free} free. {needed} is needed for the download, the trial run and the copy of "
                "the system. Make room, then {again}.",
        "boot": "The partition /boot has {free} free, and the new Linux kernel, the core of the system, needs {needed}. "
                "Remove old kernels, then {again}.",
        "efi": "The start partition /boot/efi has {free} free, and {needed} is needed. It has the files that start this "
               "computer, and often those of Windows, so please do not delete anything there. Open Feedback & Help and "
               "write to us.",
        "unmeasured": "The size of the system could not be measured, so nobody knows whether a copy of it fits on the disk. "
                      "Please {again}. If that does not help, open Feedback & Help and write to us.",
        "battery": "The battery is at {detail}%. Please plug in the charger before the upgrade.",
        "metered": "This network is metered, and the upgrade downloads a lot.",
        "metered-unknown": "This computer cannot tell whether you pay for this network by the megabyte, and the upgrade "
                           "downloads a lot. If it is mobile data or the hotspot of a phone, use another network for the "
                           "download.",
    },
}

# How a download can end before all is here (fetch.py).
ENDS = {
    "vi": {
        "fetch-metered": "Máy đang dùng mạng tính tiền theo dung lượng nên chưa tải gì. Bạn đổi sang mạng khác, hoặc thêm "
                         "--even-metered để vẫn tải.",
        "fetch-offline": "Mất mạng giữa lúc tải. Bạn xem lại mạng rồi chạy lại lệnh này, máy tải tiếp phần còn thiếu.",
        "fetch-room": "Ổ đĩa gần đầy nên máy ngừng tải. Bạn dọn bớt rồi chạy lại lệnh này.",
        "fetch-renewed": "Kho phần mềm vừa thay gói mới đúng lúc máy đang tải. Lát nữa bạn chạy lại lệnh này.",
        "fetch-damaged": "Có file tải về bị hỏng, tải lại vẫn hỏng. Bạn thử mạng khác rồi chạy lại lệnh này.",
        "fetch-failed": "Chưa tải được phần mềm của bản mới. Lát nữa bạn chạy lại lệnh này.",
    },
    "en": {
        "fetch-metered": "This network is metered, so nothing was downloaded. Use another network, or add --even-metered to "
                         "download all the same.",
        "fetch-offline": "The network went away during the download. Check it and run this command again: only the rest is "
                         "downloaded.",
        "fetch-room": "The disk is nearly full, so the download stopped. Make room, then run this command again.",
        "fetch-renewed": "A repository got newer packages during the download. Run this command again a little later.",
        "fetch-damaged": "Some files arrived damaged, also at the second try. Use another network, then run this command again.",
        "fetch-failed": "The software of the new release could not be downloaded. Run this command again later.",
    },
}

# What the rehearsal found (rehearse.py). {names} are all the lines of one kind; the words of a program come below it.
FOUND = {
    "vi": {
        "package": "Bản mới của {names} cài không xong.",
        "apt": "Việc cài các gói mới dừng giữa chừng.",
        "dpkg": "Cài xong nhưng còn gói chưa ổn.",
        "depends": "Cài xong nhưng có gói thiếu phần nó cần.",
        "removed": "Nâng xong thì mất {names}, dù lúc xem máy chưa thấy.",
        "missing": "Nâng xong thì thiếu {names}.",
        "unwanted": "Nâng xong vẫn còn {names}, là gói phải gỡ đi.",
        "caramos": "Các gói của CaramOS 2 chưa vào đủ.",
        "typing": "Bộ gõ tiếng Việt chưa lên bản dành cho CaramOS 2, nâng lúc này có thể không gõ được tiếng Việt.",
        "login": "Nâng xong có thể không đăng nhập được.",
        "identity": "Nâng xong, hệ thống vẫn ghi tên bản cũ trong {names}.",
        "source": "Nâng xong, có kho phần mềm không dùng được với bản mới: {names}.",
        "initrd": "Nhân Linux mới (phần lõi của hệ thống) chưa khởi động được.",
        "module": "Driver {names} không chạy được trên CaramOS 2, thiết bị dùng driver này sẽ ngừng chạy.",
        "grub": "Chưa ghi được menu khởi động.",
        "room": "Ổ đĩa gần đầy giữa lúc chạy thử. Bạn dọn bớt rồi chạy lại.",
        "copy": "Chưa tạo được bản sao của máy để chạy thử.",
        "changed": "Phần mềm trên máy cứ thay đổi trong lúc chạy thử. Bạn chờ các việc cài đặt khác xong rồi chạy lại.",
        "system": "Nâng cấp sẽ làm mất file không thuộc phần mềm nào: {names}.",
        "place": "Nâng cấp sẽ động vào thư mục riêng của tài khoản: {names}.",
        "account": "Có tài khoản không giữ được cài đặt:",
        "rewritten": "Nâng cấp sẽ ghi đè các file này, nội dung đang có trong đó sẽ mất: {names}. File nào bạn tự tạo thì "
                     "chuyển sang thư mục khác rồi chạy lại.",
        "kept": "Các file cài đặt này đã khác với bản gốc nên được giữ nguyên: {names}. Bản mới của từng file nằm ngay bên "
                "cạnh.",
    },
    "en": {
        "package": "The new version of {names} does not install.",
        "apt": "The new packages stopped installing halfway.",
        "dpkg": "Everything was installed, and some packages are still not in order.",
        "depends": "Everything was installed, and a package lacks something that it needs.",
        "removed": "The upgrade takes {names} away, which the first look did not say.",
        "missing": "After the upgrade {names} would be missing.",
        "unwanted": "After the upgrade {names} would still be here, and should not be.",
        "caramos": "The packages of CaramOS 2 did not all arrive.",
        "typing": "The Vietnamese input method did not get its version for CaramOS 2, so typing Vietnamese could fail.",
        "login": "After the upgrade nobody might be able to log in.",
        "identity": "After the upgrade the system would still carry the old name in {names}.",
        "source": "After the upgrade these repositories would not work with the new release: {names}.",
        "initrd": "The new Linux kernel, the core of the system, could not start.",
        "module": "The driver {names} does not work with CaramOS 2. The devices that need it would stop working.",
        "grub": "The boot menu could not be written.",
        "room": "The disk was nearly full during the trial run. Make room, then run this again.",
        "copy": "No copy of this computer could be made for the trial run.",
        "changed": "The software here kept changing during the trial run. Wait for other installs to finish, then run this again.",
        "system": "The upgrade would lose files that belong to no package: {names}.",
        "place": "The upgrade would write in somebody's home folder: {names}.",
        "account": "Some accounts would not keep their settings:",
        "rewritten": "The upgrade would overwrite these files, and what is in them now would be lost: {names}. Move those "
                     "that you made yourself to another folder, then run this again.",
        "kept": "These settings files are not the original ones any more, so they stay as they are: {names}. The new "
                "version of each lies beside it.",
    },
}

# The look says it before the download, and the rehearsal after it, in the same words.
for _lang, _found in FOUND.items():
    _found["untried"] = PROBLEMS[_lang]["untried"]

# What an account loses, in one list.
LOSSES = {
    "vi": {"app": "ứng dụng {names}", "program": "chương trình {names}", "look": "giao diện {names}",
           "applet": "tiện ích {names} của Cinnamon", "plugin": "phần {names} trên thanh của Xfce",
           "setting": "{count} cài đặt mà bản mới không dùng nữa", "session": "kiểu đăng nhập {names}"},
    "en": {"app": "the apps {names}", "program": "the programs {names}", "look": "the themes {names}",
           "applet": "the Cinnamon add-ons {names}", "plugin": "the parts {names} of the Xfce panel",
           "setting": "{count} settings that the new release does not use", "session": "the session {names}"},
}

# The same codes when `detail` is another than usual.
VARIANTS = {
    "vi": {
        "clock": "Ngày giờ trên máy đang bị chậm nên chưa đọc được kho phần mềm. Bạn chỉnh lại ngày giờ rồi {again}.",
        "unreadable": "Danh sách phần mềm của máy đang bị lỗi, dpkg không đọc được.",
        "cgroup": "Máy đang chạy theo kiểu cũ của Linux (cgroup v1), CaramOS 2 không chạy được kiểu này. Bạn xem lại các "
                  "tham số khởi động trong GRUB (chương trình khởi động máy) rồi {again}.",
        "efi-missing": "Máy khởi động từ phân vùng /boot/efi, mà lúc này hệ thống không thấy phân vùng đó. Bạn khởi động "
                       "lại rồi {again}. Vẫn vậy thì mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
        "efi-read-only": "Phân vùng khởi động /boot/efi đang chỉ cho đọc, không ghi được. Bạn khởi động lại rồi {again}. "
                         "Vẫn vậy thì phân vùng này có thể đang lỗi, bạn mở Góp ý & hỗ trợ và nhắn cho bọn mình.",
    },
    "en": {
        "clock": "The date and time of this computer are behind, so the repositories cannot be read. Set them right, then "
                 "{again}.",
        "unreadable": "The list of installed software is damaged, and dpkg cannot read it.",
        "cgroup": "This computer runs with the old control groups (cgroup v1), which CaramOS 2 does not support. Have a "
                  "look at the start options in GRUB, the program that starts the computer, then {again}.",
        "efi-missing": "This computer starts from the partition /boot/efi, and the system does not see it now. Restart, "
                       "then {again}. If that does not help, open Feedback & Help and write to us.",
        "efi-read-only": "Nothing can be written on the start partition /boot/efi. Restart, then {again}. If that does not "
                         "help, the partition may be damaged: open Feedback & Help and write to us.",
    },
}

COMMANDS = {
    "dpkg-broken": "sudo dpkg --configure -a && sudo apt --fix-broken install",
    "held": "sudo apt-mark unhold {detail}",
}


def word(lang: str, key: str, **values: object) -> str:
    return WORDS[lang][key].format(**values)


def problem(lang: str, code: str, detail: str) -> tuple[str, str, str]:
    """A sentence, a command to copy or "", and the words of apt or dpkg or ""."""
    if code == "dpkg-broken" and ("\n" in detail or ": " in detail):
        return VARIANTS[lang]["unreadable"], "", detail
    sentence, words = PROBLEMS[lang][code], detail.split()
    if code == "offline" and detail == "clock":
        sentence = VARIANTS[lang]["clock"]
    elif code == "cgroup1" and not detail:
        sentence = VARIANTS[lang]["cgroup"]
    elif code == "efi" and detail in ("missing", "read-only"):
        return VARIANTS[lang][f"efi-{detail}"].format(again=word(lang, "again")), "", ""
    if code == "home":
        # The lines for each account are those of caramos-convert, which says above them what it is about.
        lines, command = convert_texts._home(lang, detail, word(lang, "again"))
        return "\n".join([sentence, *lines.split("\n")[1:]]), command, ""
    values = {"detail": detail, "again": word(lang, "again")}
    if code == "foreign-pkg":
        values |= {"address": words[0], "names": ", ".join(words[1:])}
    elif code == "file-system":
        values |= {"folder": words[0], "kind": words[1]}
    elif code in ("disk", "boot", "efi"):
        needed, free = map(int, words[-2:])
        values |= {"folder": words[0], "needed": plain_size(lang, needed), "free": plain_size(lang, free)}
    elif code in ("encrypted-home", "unseen-home"):
        values["names"] = joined(lang, words)
    elif code == "dkms":
        # card/1.0
        values["names"] = ", ".join(re.sub("/(.+)", r" (\1)", one) for one in words)
    else:
        values["names"] = ", ".join(words)
    return sentence.format(**values), COMMANDS.get(code, "").format(detail=detail), detail if code in ("solver", "lists") else ""


def plan(lang: str, installs: int, upgrades: int, removals: tuple[str, ...], download: int, growth: int,
         timeshift: bool) -> list[str]:
    """What the upgrade would do, a line each. Of the packages that go the libraries are only counted: nobody knows their
    names. A program for the older 32-bit computers (`wine32:i386`) is a program."""
    shown = sorted(name for name in removals if not name.startswith("lib"))
    more = {"download": size(lang, download), "growth": size(lang, growth)}
    lines = [word(lang, "plan", installs=installs, upgrades=upgrades, removals=len(removals)),
             word(lang, "download" if growth > 0 else "no-growth", **more)]
    if shown:
        lines.append(word(lang, "removes", names=", ".join(shown)))
    return [*lines, word(lang, "way-back-timeshift" if timeshift else "way-back")]
