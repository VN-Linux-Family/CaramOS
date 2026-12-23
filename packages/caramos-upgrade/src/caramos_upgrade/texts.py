"""Every word that caramos-upgrade shows, in Vietnamese and in English. Each language is written on its own, the
Vietnamese first. The codes are those of support.py and checks.py; sizes and lists are written as caramos-convert does."""

from __future__ import annotations

from caramos_convert import texts as shared
from caramos_convert.texts import joined, plain_size, size

WORDS = {
    "vi": {
        "title": "Nâng máy này lên CaramOS 2",
        "looking": "Đang xem máy này, có thể mất vài phút…",
        "busy": "Máy đang cài phần mềm khác. Bạn chờ xong rồi thử lại.",
        "open-elsewhere": "Lệnh này đang chạy ở chỗ khác rồi. Bạn chờ bên đó xong nhé.",
        "need-root": "Cần quyền quản trị: chạy lại bằng sudo caramos-upgrade --check.",
        "again": "chạy lại sudo caramos-upgrade --check",
        "plan": "{upgrades} gói lên bản mới, {installs} gói cài thêm, {removals} gói gỡ đi.",
        "download": "Cần tải {download}. Nâng xong, hệ thống chiếm thêm {growth}.",
        "no-growth": "Cần tải {download}. Nâng xong, hệ thống không chiếm thêm chỗ.",
        "removes": "Các gói sẽ gỡ: {names}.",
        "way-back": "Đường quay về: máy tự cất một bản sao hệ thống trước khi nâng.",
        "way-back-timeshift": "Đường quay về: máy tạo một bản sao lưu bằng Timeshift trước khi nâng.",
        "problems": "Cần xử lý trước khi nâng:",
        "notes": "Bạn nên biết:",
        "details": "Lời báo của apt:",
        "can": "Máy này lên CaramOS 2 được.",
        "cannot": "Máy này chưa lên CaramOS 2 được.",
        "unchanged": "Đây mới là xem thử, máy chưa đổi gì.",
    },
    "en": {
        "title": "Upgrade this computer to CaramOS 2",
        "looking": "Looking at this computer. This can take a few minutes…",
        "busy": "Other software is being installed. Wait for it to finish, then try again.",
        "open-elsewhere": "This command is already running somewhere else. Please let that one finish.",
        "need-root": "This needs an administrator: run sudo caramos-upgrade --check.",
        "again": "run sudo caramos-upgrade --check again",
        "plan": "Packages: {upgrades} upgraded, {installs} new, {removals} removed.",
        "download": "Download: {download}. The system takes {growth} more afterwards.",
        "no-growth": "Download: {download}. The system takes no more room afterwards.",
        "removes": "To be removed: {names}.",
        "way-back": "The way back: a copy of the system is put aside before the upgrade.",
        "way-back-timeshift": "The way back: a Timeshift snapshot is made before the upgrade.",
        "problems": "To fix before the upgrade:",
        "notes": "Good to know:",
        "details": "In apt's own words:",
        "can": "This computer can go to CaramOS 2.",
        "cannot": "This computer cannot go to CaramOS 2 yet.",
        "unchanged": "This was only a look; nothing has been changed.",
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
        "live": "Máy đang chạy từ USB hay đĩa cài. Bạn khởi động vào hệ thống đã cài trên ổ cứng rồi thử lại.",
        "file-system": "Thư mục {folder} nằm trên phân vùng {kind}, máy không chạy thử việc nâng cấp trên đó được. Bạn "
                       "chuyển {folder} sang phân vùng ext4 rồi {again}.",
        "cgroup1": "Máy đang được đặt để khởi động theo kiểu cũ của Linux (cgroup v1), CaramOS 2 không chạy được kiểu này. "
                   "Bạn bỏ {detail} trong cài đặt của GRUB, khởi động lại rồi {again}.",
        "nvidia470": "Card NVIDIA của máy cần driver {detail}, mà CaramOS 2 không còn driver này. Bạn cứ dùng tiếp "
                     "CaramOS 1.7, bản này còn được cập nhật tới tháng 4/2029.",
        "veyon-lab": "Máy này thuộc một phòng máy dùng Veyon. Máy giáo viên và máy học sinh phải lên CaramOS 2 cùng nhau, "
                     "nên bạn đừng nâng riêng từng máy.",
        "dkms": "Có driver được cài riêng cho máy này mà CaramOS 2 chưa biết lấy ở đâu cho nhân Linux mới: {names}. Nâng lúc này "
                "thì thiết bị dùng driver đó (như Wi-Fi hay card màn hình) có thể ngừng chạy. Bạn gỡ driver này, hoặc tìm bản hỗ "
                "trợ Linux 7.0, rồi {again}.",
        "home": "Có tài khoản trên máy đang vướng ở thư mục riêng:",
        "encrypted-home": "Thư mục riêng của {names} đang khóa vì được mã hóa. Dữ liệu vẫn để nguyên, còn cài đặt của tài "
                          "khoản sẽ được xem ở lần đăng nhập đầu tiên sau khi nâng.",
        "dpkg-broken": "Lần cài phần mềm trước còn dở: {names}. Bạn chạy dòng lệnh dưới đây rồi {again}.",
        "offline": "Máy chưa vào được mạng. Bạn kết nối mạng rồi {again}.",
        "source": "Kho phần mềm {detail} chưa đọc được cho CaramOS 2. Có thể mạng đang chập chờn, hoặc kho chưa có bản "
                  "mới. Lát nữa bạn {again}.",
        "foreign-src": "Kho {detail} mà bạn tự thêm chưa có gói cho bản mới, hoặc đang không đọc được. Khi nâng, kho này "
                       "sẽ được tắt đi.",
        "foreign-pkg": "Các gói lấy từ kho {address} chưa có bản cho CaramOS 2: {names}. Bạn gỡ các gói này, hoặc chờ kho "
                       "ra bản mới rồi {again}.",
        "local-pkg": "Không kho nào có các gói này, thường là gói bạn tự cài từ file: {names}. Khi nâng, các gói này vẫn ở lại "
                     "bản cũ, sau đó có thể phải cài bản mới.",
        "held": "Các gói này đang bị giữ ở bản cũ nên chưa nâng được: {names}. Bạn chạy dòng lệnh dưới đây để bỏ giữ rồi "
                "{again}.",
        "missing": "Kho phần mềm chưa có đủ gói cho CaramOS 2: còn thiếu {names}. Lát nữa bạn {again}.",
        "removes": "Nâng lúc này thì máy mất phần mềm đang dùng: {names}. Nên máy chưa nâng.",
        "solver": "Chưa tính được cách nâng máy này.",
        "disk": "Ổ chứa {folder} còn trống {free}, mà cần {needed} để tải về, chạy thử và cất bản sao hệ thống. Bạn dọn bớt "
                "rồi {again}.",
        "boot": "Phân vùng /boot còn trống {free}, mà cần {needed} cho nhân Linux mới. Bạn gỡ bớt nhân cũ rồi {again}.",
        "battery": "Pin còn {detail}%. Bạn cắm sạc trước khi nâng nhé.",
        "metered": "Máy đang dùng mạng tính tiền theo dung lượng, mà nâng cấp phải tải nhiều.",
    },
    "en": {
        "live": "This computer runs from a USB stick or a disc. Start the system on its own drive, then try again.",
        "file-system": "{folder} is on a {kind} partition, where the upgrade cannot be tried out first. Move {folder} to an "
                       "ext4 partition, then {again}.",
        "cgroup1": "This computer is set to start with the old control groups (cgroup v1), which CaramOS 2 does not "
                   "support. Take {detail} out of the settings of GRUB, restart, then {again}.",
        "nvidia470": "The NVIDIA card needs the driver {detail}, which CaramOS 2 no longer has. Please stay on CaramOS "
                     "1.7; it gets updates until April 2029.",
        "veyon-lab": "This computer belongs to a lab with Veyon. The computers of the teacher and the students have to go "
                     "to CaramOS 2 together, so please do not upgrade a single one.",
        "dkms": "These kernel modules were built for this computer, and nothing brings them for the new Linux kernel: {names}. "
                "What needs them, such as Wi-Fi or the graphics card, could stop working. Remove them, or get versions that "
                "support Linux 7.0, then {again}.",
        "home": "Some accounts have trouble with their home folder:",
        "encrypted-home": "The home folders of {names} are encrypted and closed now. The data stays as it is; the settings "
                          "are looked at when the owner first logs in after the upgrade.",
        "dpkg-broken": "An earlier install did not finish: {names}. Run the line below, then {again}.",
        "offline": "There is no network. Connect, then {again}.",
        "source": "The repository {detail} cannot be read for CaramOS 2. The network may be unsteady, or the repository "
                  "does not have the new release yet. Later, {again}.",
        "foreign-src": "The repository {detail}, which you added, has nothing for the new release yet, or does not answer. "
                       "The upgrade switches it off.",
        "foreign-pkg": "These packages from {address} do not exist for CaramOS 2 yet: {names}. Remove them, or wait for "
                       "the repository, then {again}.",
        "local-pkg": "No repository has these packages, which were installed from a file: {names}. They are not upgraded, "
                     "and may have to be installed anew.",
        "held": "These packages are held at their old version, which stops the upgrade: {names}. Run the line below to "
                "let them go, then {again}.",
        "missing": "The repositories do not have everything for CaramOS 2 yet. Missing: {names}. Later, {again}.",
        "removes": "Upgrading now would take away software that you use: {names}. So it does not start.",
        "solver": "No way to upgrade this computer was found.",
        "disk": "The drive of {folder} has {free} free. {needed} is needed for the download, the trial run and the copy of "
                "the system. Make room, then {again}.",
        "boot": "The partition /boot has {free} free, and the new Linux kernel needs {needed}. Remove old kernels, then "
                "{again}.",
        "battery": "The battery is at {detail}%. Please plug in the charger before the upgrade.",
        "metered": "This network is metered, and the upgrade downloads a lot.",
    },
}

# The same codes when `detail` is another than usual.
VARIANTS = {
    "vi": {
        "clock": "Ngày giờ trên máy đang bị chậm nên chưa đọc được kho phần mềm. Bạn chỉnh lại ngày giờ rồi {again}.",
        "unreadable": "Danh sách phần mềm của máy đang bị lỗi, dpkg không đọc được.",
        "cgroup": "Máy đang chạy theo kiểu cũ của Linux (cgroup v1), CaramOS 2 không chạy được kiểu này. Bạn xem lại các tham "
                  "số khởi động trong GRUB rồi {again}.",
    },
    "en": {
        "clock": "The date and time of this computer are behind, so the repositories cannot be read. Set them right, then "
                 "{again}.",
        "unreadable": "The list of installed software is damaged, and dpkg cannot read it.",
        "cgroup": "This computer runs with the old control groups (cgroup v1), which CaramOS 2 does not support. Have a look "
                  "at the kernel's parameters in GRUB, then {again}.",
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
    if code == "home":
        # The lines for each account are those of caramos-convert, which says above them what it is about.
        lines, command = shared._home(lang, detail, word(lang, "again"))
        return "\n".join([sentence, *lines.split("\n")[1:]]), command, ""
    values = {"detail": detail, "again": word(lang, "again")}
    if code == "foreign-pkg":
        values |= {"address": words[0], "names": ", ".join(words[1:])}
    elif code == "file-system":
        values |= {"folder": words[0], "kind": words[1]}
    elif code in ("disk", "boot"):
        needed, free = map(int, words[-2:])
        values |= {"folder": words[0], "needed": plain_size(lang, needed), "free": plain_size(lang, free)}
    elif code == "encrypted-home":
        values["names"] = joined(lang, words)
    else:
        values["names"] = ", ".join(words)
    return sentence.format(**values), COMMANDS.get(code, "").format(detail=detail), detail if code == "solver" else ""


def plan(lang: str, installs: int, upgrades: int, removals: tuple[str, ...], download: int, growth: int,
         timeshift: bool) -> list[str]:
    """What the upgrade would do, a line each. Of the packages that go the libraries are only counted: nobody knows their
    names."""
    shown = sorted(name for name in removals if not name.startswith("lib") and ":" not in name)
    more = {"download": size(lang, download), "growth": size(lang, growth)}
    lines = [word(lang, "plan", installs=installs, upgrades=upgrades, removals=len(removals)),
             word(lang, "download" if growth > 0 else "no-growth", **more)]
    if shown:
        lines.append(word(lang, "removes", names=", ".join(shown)))
    return [*lines, word(lang, "way-back-timeshift" if timeshift else "way-back")]
