"""Packaged CaramOS product release metadata."""

from __future__ import annotations

PRODUCT_VERSION = "1.6.0.1"

# What each recent version changes besides its migrations: a version that changes CaramOS's own programs, such as a
# hotfix (docs/release-version-tracking.md). Newest first: (version, title_vi, title_en, notes_vi, notes_en).
#
# The Update Center and "Xem có gì mới" show one row for each entry the update brings (newer than the computer's
# version, up to the new one), after the rows of the migrations; an update that only changes the version number
# shows these rows instead of "Thông tin phiên bản". Add an entry with each such version, keep the ones computers
# still update from, and drop older ones. tools/prepare-release.py changes only PRODUCT_VERSION.
RELEASE_HISTORY: tuple[tuple[str, str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "1.6.0.1",
        "Sửa lỗi thanh tác vụ và phím Windows trên bản Xfce",
        "Taskbar and Windows key fixes for the Xfce edition",
        (
            "Bản Xfce: bấm Start xong, các ứng dụng ở giữa thanh tác vụ vẫn sáng và bấm được như thường. Trước đây chúng "
            "mờ đi và không mở được gì.",
            "Bản Xfce: tài khoản mới bấm phím Windows là menu Start mở. Tài khoản đang bị lỗi này thì đăng xuất rồi đăng "
            "nhập lại là hết.",
            "Bản Xfce: thử kiểu Windows, macOS rồi chọn lại CaramOS thì hình nền cũng về lại như cũ.",
            "Bản Xfce: góc nóng đã chọn trong CaramOS Looks vẫn chạy sau khi khởi động lại máy.",
            "Bản Cinnamon: đổi độ bo góc hay viền cửa sổ trong CaramOS Looks thì các cửa sổ đang mở đổi theo ngay.",
            "Bản Cinnamon: menu Start mở nhanh hơn ở lần đầu sau khi đổi giao diện.",
            "Màn hình 4K để cỡ 200 %: ảnh chụp bằng phím PrtSc đúng cỡ màn hình, không còn phần đen.",
            "Ô tìm trong bảng Super+V đã có chữ tiếng Việt.",
        ),
        (
            "Xfce edition: the apps in the middle of the taskbar stay bright and clickable after you press Start. They "
            "used to fade and stop working.",
            "Xfce edition: the Windows key opens the Start menu in new accounts. If yours has this problem, log out and "
            "back in once.",
            "Xfce edition: your wallpaper comes back when you try another look and return to CaramOS.",
            "Xfce edition: a hot corner chosen in CaramOS Looks keeps working after a restart.",
            "Cinnamon edition: open windows follow at once when you change corners or borders in CaramOS Looks.",
            "Cinnamon edition: the Start menu opens faster the first time after a change of look.",
            "4K screens at 200%: PrtSc screenshots match the screen, with no black area.",
            "The search box of the Super+V clipboard list is in Vietnamese on a Vietnamese desktop.",
        ),
    ),
    (
        "1.6.0",
        "CaramOS Looks (beta): đổi giao diện theo ý thích",
        "CaramOS Looks (beta): choose how your desktop looks",
        (
            "CaramOS Looks có sáu giao diện, sáng và tối: CaramOS mới, CaramOS cổ điển, kiểu Windows, macOS, Hyprland "
            "và Unity. Mở CaramOS Looks trong menu Start để chọn, rồi chỉnh thêm thanh tác vụ, biểu tượng, hình nền.",
            "Máy của bạn giữ nguyên giao diện đang dùng. Lần đăng nhập sau có một lời mời dùng thử, không thích thì "
            "bỏ qua.",
            "Giao diện CaramOS mới có menu Start ghim sẵn các ứng dụng hay dùng, phần còn lại xếp theo nhóm. Chuột phải "
            "vào ứng dụng để ghim hoặc bỏ ghim.",
            "CaramOS Looks đang là bản beta. Thấy lỗi hay chỗ chưa ưng, bấm dấu hỏi ở góc phải thanh tác vụ rồi chọn "
            "Góp ý.",
            "Lúc bật máy, logo CaramOS chạy liền một mạch tới khi vào desktop, không còn chớp đen nhiều lần.",
            "Control Center: danh sách Wi-Fi và Bluetooth mở mượt hơn.",
            "Bảng Super+V (những gì đã sao chép) tối hoặc sáng theo giao diện của máy, và không còn để biểu tượng cây kéo "
            "ở khay.",
            "Lịch âm: mùng một và ngày rằm có màu cam ở mọi chỗ.",
            "Các ứng dụng của CaramOS có biểu tượng mới.",
            "Kiểm tra driver: các nút không còn tràn ra ngoài khung khi thu nhỏ cửa sổ.",
        ),
        (
            "CaramOS Looks comes with six desktops in light and dark: the new CaramOS, CaramOS classic, and Windows, "
            "macOS, Hyprland and Unity styles. Open it from the Start menu, pick one, then adjust the taskbar, icons "
            "or wallpaper.",
            "Your computer keeps the look it has. The next login offers the new one once; skip it if you like.",
            "The new CaramOS look's Start menu has everyday apps pinned at the top and the rest in groups. Right-click an "
            "app to pin or unpin it.",
            "CaramOS Looks is in beta. If something is broken or feels wrong, click the question mark at the right end "
            "of the taskbar, then Send feedback.",
            "At start-up the CaramOS logo keeps moving until the desktop is there; the screen no longer goes black "
            "again and again.",
            "Control Center: the Wi-Fi and Bluetooth lists open smoothly.",
            "The Super+V clipboard menu follows the desktop's light or dark, and its scissors icon no longer sits in the "
            "tray.",
            "Lunar calendar: the first and the fifteenth of the month are orange everywhere.",
            "New icons for CaramOS's own apps.",
            "Driver Check: buttons stay inside their card in a small window.",
        ),
    ),
    (
        "1.5.4.12",
        "Bản Xfce nhẹ thêm 31 MB, chuột phải có New ▸ Folder như sách",
        "The Xfce edition uses 31 MB less memory, right-click has New ▸ Folder as in the textbooks",
        (
            "Bản Xfce: Trung tâm điều khiển (âm lượng, mạng, pin, lịch ở đồng hồ) được viết lại và chạy ngay trong "
            "thanh tác vụ. Máy 2 GB bớt khoảng 31 MB RAM, giao diện và cách dùng giữ nguyên. Có hiệu lực từ lần "
            "đăng nhập sau.",
            "Bản Xfce: chuột phải ra màn hình nền có mục New, trong đó Folder đứng đầu, rồi đến các mẫu Word, Excel, "
            "PowerPoint, đúng như sách Tin học. Máy dùng tiếng Việt thấy \"Mới ▸ Thư mục\".",
            "Gỡ \"Fcitx 5\" trong menu Start không còn xoá luôn bộ gõ tiếng Việt.",
            "Menu chỉ còn App Center để cài ứng dụng: Trình quản lý phần mềm của Linux Mint được ẩn khỏi menu.",
            "Con trỏ chờ quay đều, không còn vừa quay vừa giật.",
            "Bản Cinnamon: bấm Trung tâm điều khiển là bảng hiện ra ngay, không còn khựng.",
        ),
        (
            "Xfce edition: the Control Center (volume, network, battery, the clock's calendar) was rewritten and now "
            "runs inside the panel. A 2 GB computer uses about 31 MB less memory, and it looks and works as before. "
            "Takes effect from the next login.",
            "Xfce edition: right-clicking the desktop shows New, with Folder first and then the Word, Excel and "
            "PowerPoint templates, as the Tin học textbooks teach. Vietnamese sessions read \"Mới ▸ Thư mục\".",
            "Removing \"Fcitx 5\" from the Start menu no longer uninstalls the Vietnamese input method.",
            "The menu has one place to install apps, the App Center: Linux Mint's Software Manager is hidden from it.",
            "The busy cursor turns smoothly instead of stuttering.",
            "Cinnamon edition: the Control Center opens at once, without a stutter.",
        ),
    ),
    (
        "1.5.4.11",
        "Âm lịch trở lại trên bản Cinnamon, Trung tâm cập nhật hết báo lỗi oan",
        "The lunar calendar is back on Cinnamon, no more false errors in the Update Center",
        (
            "Trên bản Cinnamon, máy nào cập nhật Cinnamon cùng một lượt với CaramOS (ví dụ bằng Trình quản lý cập "
            "nhật của Mint) thì lịch ở thanh tác vụ mất ngày âm lịch, cùng vài chỉnh sửa khác của CaramOS như dấu "
            "chấm dưới ứng dụng đang mở. Bản này đưa chúng trở lại sau khi bạn đăng nhập lại.",
            "Lúc có chương trình khác đang cài phần mềm, Trung tâm cập nhật chờ chương trình đó xong rồi kiểm tra "
            "tiếp, không báo lỗi và mời nhờ giúp đỡ như trước. Chờ quá 2 phút thì Trung tâm cập nhật nói rõ lý do "
            "và có nút Thử lại.",
            "Bản Cinnamon: mở nhiều ứng dụng thì nhóm ứng dụng ở giữa thanh tác vụ không bị ép nhỏ, các nút không "
            "chồng lên nhau nữa, từ lần đăng nhập sau.",
            "Ở màn hình đăng nhập, nút quay lại cạnh danh sách môi trường làm việc có nền tối, dễ thấy hơn.",
            "Khung nhập của Góp ý & hỗ trợ giữ góc bo tròn. Báo cáo gửi kèm có thêm thông tin về bộ gõ tiếng Việt, "
            "để VNLF tìm ra lỗi gõ nhanh hơn.",
        ),
        (
            "On the Cinnamon edition, a computer that updated Cinnamon in the same run as CaramOS (for example with "
            "Linux Mint's Update Manager) lost the lunar dates in the taskbar calendar, along with a few other "
            "CaramOS changes such as the dot under open apps. This version brings them back after you log in again.",
            "While another program is installing software, the Update Center waits for it to finish and then goes on "
            "checking, instead of reporting an error and offering to ask for help. After 2 minutes it says why and "
            "shows a Try again button.",
            "Cinnamon edition: with many apps open, the app group in the middle of the taskbar is no longer squeezed "
            "and its buttons no longer overlap, from the next login.",
            "On the login screen, the back button beside the session list has a dark background and is easier to "
            "see.",
            "The Feedback & Help message box keeps its rounded corners. Its report adds how Vietnamese typing is set "
            "up, so VNLF can find typing problems faster.",
        ),
    ),
    (
        "1.5.4.10",
        "Bản Xfce nhẹ hơn khoảng 25 MB RAM",
        "The Xfce edition uses about 25 MB less memory",
        (
            "Trên bản Xfce, menu Start, thanh ứng dụng, khay hệ thống và Trung tâm điều khiển giờ chạy chung trong "
            "thanh tác vụ, không còn mỗi thứ một tiến trình riêng. Máy 2 GB đỡ được khoảng 25 MB RAM lúc đăng nhập, "
            "mọi thứ dùng như cũ.",
            "Nếu thanh tác vụ gặp lỗi và tắt, máy tự mở lại nó cùng các mục trên đó trong vài giây.",
            "Thay đổi có hiệu lực từ lần đăng nhập sau. Bản Cinnamon không đổi gì.",
        ),
        (
            "On the Xfce edition, the Start menu, the dock, the tray and the Control Center now run inside the panel "
            "instead of a process each. A 2 GB computer uses about 25 MB less memory at login, and everything works "
            "as before.",
            "If the panel hits an error and closes, it comes back by itself within seconds, with everything on it.",
            "Takes effect from the next login. The Cinnamon edition does not change.",
        ),
    ),
    (
        "1.5.4.9",
        "Máy tự cài bản vá của Ubuntu, Firefox và kernel",
        "The computer installs Ubuntu, Firefox and kernel fixes by itself",
        (
            "Trước đây Trình quản lý cập nhật của Linux Mint giữ lại các bản vá của Ubuntu, nên nhiều máy chưa nhận "
            "được bản vá bảo mật, Firefox mới hay kernel mới. Từ bản này, mỗi ngày một lần CaramOS tự cài các bản "
            "vá đó khi máy đang cắm sạc. Lần đầu máy chỉ cài bản vá bảo mật trước, phần còn lại cài dần trong vài "
            "ngày sau.",
            "Trung tâm cập nhật có thêm công tắc Tự cài bản vá hệ thống, bật sẵn. Tắt đi thì máy không tự cài nữa.",
            "Cài kernel mới xong, máy báo khởi động lại khi tiện và có nút Khởi động lại. Máy không bao giờ tự khởi "
            "động lại.",
            "Trình quản lý cập nhật của Linux Mint không còn chạy nền và không còn trong menu, máy đỡ được khoảng "
            "50 MB RAM.",
        ),
        (
            "Linux Mint's Update Manager used to hold back Ubuntu's fixes, so many computers had not received "
            "security fixes, a new Firefox or a new kernel. From this version CaramOS installs them once a day, while "
            "the computer is plugged in. The first time it installs the security fixes first, the rest over the next "
            "few days.",
            "The Update Center gets an \"Install system fixes automatically\" switch, on by default. Turned off, the "
            "computer stops installing them by itself.",
            "After a new kernel, the computer says to restart when convenient and shows a Restart button. It never "
            "restarts by itself.",
            "Linux Mint's Update Manager no longer runs in the background or shows in the menu, which saves about 50 "
            "MB of memory.",
        ),
    ),
    (
        "1.5.4.8",
        "Thư mục CaramOS trong menu Start, máy chưa có driver card đồ họa chạy nhẹ hơn",
        "A CaramOS folder in the Start menu, lighter without a graphics driver",
        (
            "Menu Start có thêm thư mục CaramOS, gom mọi ứng dụng của CaramOS: Trung tâm cập nhật, App Center, Kiểm "
            "tra driver, Phòng máy, Góp ý & hỗ trợ… Các ứng dụng vẫn nằm ở nhóm cũ như trước.",
            "Trung tâm cập nhật có giao diện mới. Trung tâm cập nhật, Kiểm tra driver và App Center có biểu tượng "
            "riêng. Trên màn hình lớn, cửa sổ phóng to dùng gần hết bề ngang thay vì một cột hẹp ở giữa.",
            "Tự cập nhật xong mà cần khởi động lại thì trang báo xong có nút Khởi động lại. Nút Khởi động lại của Kiểm "
            "tra driver giờ chạy được cả trên bản Xfce.",
            "Máy chưa có driver card đồ họa (CPU phải tự vẽ màn hình, như máy ảo) chạy nhẹ hơn từ lần đăng nhập sau: "
            "bản Cinnamon tắt hiệu ứng động một lần cho mỗi tài khoản, bật lại được trong Cài đặt; ứng dụng GTK 4 "
            "vẽ theo cách nhẹ hơn.",
            "Ứng dụng của CaramOS nhẹ đi khoảng 50 MB mỗi cửa sổ trên máy từ 8 GB RAM trở xuống. Biểu đồ của System "
            "Monitor chỉ còn tốn khoảng một nửa CPU.",
            "App Center lên bản 1.4.0: thêm 64 ứng dụng, phần lớn cài thẳng từ hãng (trợ lý AI, lập trình, nhắn tin "
            "công việc), Nhờ tìm app, sao lưu ứng dụng vào tài khoản VNLF, các trang Lịch sử, Dọn dẹp, Khởi động "
            "cùng máy, và dùng chưa tới một nửa RAM so với trước.",
        ),
        (
            "The Start menu gets a CaramOS folder with every app CaramOS makes: Update Center, App Center, Driver "
            "Check, Computer Lab, Feedback & Help… The apps stay in their old groups too.",
            "The Update Center has a new look. The Update Center, Driver Check and the App Center have icons of their "
            "own. On a large screen a maximized window uses most of the width instead of a narrow middle column.",
            "When an automatic update needs a restart, its done page has a Restart button. Driver Check's Restart "
            "button now works on the Xfce edition too.",
            "Computers without a graphics driver (the CPU draws the screen, as in a virtual machine) run lighter from "
            "the next login: the Cinnamon edition turns animations off once for each account, and they can be turned "
            "back on in Settings; GTK 4 apps draw the lighter way.",
            "CaramOS's own apps use about 50 MB less per window on computers with 8 GB of memory or less. System "
            "Monitor's graphs take about half the CPU they took.",
            "App Center 1.4.0: 64 new apps, most installed straight from their developers (AI assistants, "
            "programming, work chat), Ask for an app, app backups in the VNLF account, the History, Cleanup and "
            "Startup apps pages, and less than half the memory it used.",
        ),
    ),
    (
        "1.5.4.7",
        "Một sửa nhỏ cho bản Xfce",
        "A small fix for the Xfce edition",
        (
            "Hộp thoại Mở tệp, Lưu tệp mở vừa màn hình cao 768 hay 800 điểm ảnh, từ lần đăng nhập sau. Ai đã tự kéo "
            "hộp thoại về cỡ vừa thì giữ nguyên.",
            "Bản Cinnamon không có gì đổi.",
        ),
        (
            "The Open and Save dialogs fit screens 768 or 800 pixels tall, from the next login. Anyone who resized a "
            "dialog to a size that fits keeps it.",
            "The Cinnamon edition is unchanged.",
        ),
    ),
    (
        "1.5.4.6",
        "Firefox cuộn bằng ngón tay, hộp thoại Mở và Lưu tệp nói tiếng Việt",
        "Firefox scrolls with a finger, Open and Save dialogs in Vietnamese",
        (
            "Máy có màn hình cảm ứng: vuốt ngón tay trong Firefox giờ cuộn trang, không còn bôi đen chữ.",
            "Hộp thoại Mở tệp, Lưu tệp của Chrome và các ứng dụng Flatpak giờ hiện tiếng Việt, từ lần đăng nhập sau.",
            "Chữ V của bộ gõ Lotus không còn biến khỏi khay khi giao diện đổi ngay sau lúc đăng nhập. Flameshot thôi "
            "chào bằng tiếng Anh mỗi lần khởi động.",
            "Bản Xfce để giao diện tiếng Anh mà chọn định dạng ngày tiếng Việt thì đồng hồ cũng ghi ngày kiểu Việt.",
        ),
        (
            "On touchscreens, a finger swipe in Firefox scrolls the page instead of selecting text.",
            "The Open and Save dialogs of Chrome and of Flatpak apps speak Vietnamese, from the next login.",
            "The Lotus V no longer leaves the tray when the look changes right after login. Flameshot no longer greets "
            "in English at every start.",
            "On the Xfce edition with an English interface and Vietnamese dates, the clock writes dates the "
            "Vietnamese way too.",
        ),
    ),
    (
        "1.5.4.5",
        "Tạo được VPN OpenConnect từ nút Mở cài đặt VPN",
        "Open VPN settings can set up an OpenConnect VPN",
        (
            "Trên bản Cinnamon, nút \"Mở cài đặt VPN\" trong Control Center giờ mở cửa sổ \"Kết nối mạng\". Bấm dấu +, "
            "chọn Cisco AnyConnect or OpenConnect rồi bấm Create… là điền được thông tin VPN. Trước đây cửa sổ cũ báo "
            "không tải được trình chỉnh sửa kết nối VPN. Nút mới có tác dụng từ lần đăng nhập sau.",
        ),
        (
            "On Cinnamon, the Control Center's \"Open VPN settings\" now opens \"Network Connections\". Press +, pick "
            "Cisco AnyConnect or OpenConnect and Create to fill in the VPN. The window it opened before said it could "
            "not load the VPN connection editor. The new button works from the next login.",
        ),
    ),
    (
        "1.5.4.4",
        "App Center nhớ các ứng dụng bạn đã bỏ chọn",
        "App Center remembers the apps you untick",
        (
            "Trang \"Chọn những ứng dụng bạn cần\" trong App Center không còn tự chọn lại những ứng dụng gợi ý bạn đã "
            "bỏ chọn ở lần trước. Có thêm nút Bỏ chọn tất cả, và liên kết tìm thêm ứng dụng trên "
            "apps.vietnamlinuxfamily.net nằm ngay đầu trang.",
        ),
        (
            "In the App Center, \"Pick the apps you need\" no longer ticks again the suggested apps you unticked the "
            "time before. There is a new Untick all button, and the link to more apps on apps.vietnamlinuxfamily.net "
            "is at the top.",
        ),
    ),
    (
        "1.5.4.3",
        "Cài và gỡ được WPS Office trên máy tiếng Việt",
        "WPS Office installs and removes on Vietnamese computers",
        (
            "Trên máy cài bằng tiếng Việt, cài WPS Office trong App Center trước đây dừng giữa chừng. Từ đó mọi lần "
            "cài ứng dụng hay cập nhật khác đều báo lỗi, và gỡ WPS cũng không được. App Center 0.7.2 đã sửa lỗi này, "
            "còn bản cập nhật này tự cài nốt WPS trên máy đang bị kẹt.",
        ),
        (
            "On computers installed in Vietnamese, installing WPS Office from the App Center used to stop half-way. "
            "After that every other install or update failed, and WPS could not be removed either. App Center 0.7.2 "
            "fixes it, and this update finishes WPS on computers that were stuck.",
        ),
    ),
    (
        "1.5.4.2",
        "Máy còn ở CaramOS 1.0 lên được bản mới ngay khi đang dùng",
        "Computers still on CaramOS 1.0 update while in use",
        (
            "Máy còn ở CaramOS 1.0 trước đây chỉ cài được bản mới lúc bật máy. Nếu lúc đó mạng chưa kịp vào, nhất là "
            "Wi-Fi chỉ kết nối sau khi đăng nhập, máy bỏ qua và cứ đứng ở bản cũ. Từ bản này, máy cài được ngay khi bạn"
            " đang dùng. Thanh tác vụ mới, gõ tiếng Việt ngay và biểu tượng App Center hiện từ lần đăng nhập sau.",
            "Máy nhân viên CaramOS Doanh nghiệp hiện đúng tên máy quản lý mới sau khi chuyển vai trò sang máy khác "
            "(CaramOS Doanh nghiệp 0.4.1).",
            "Khi máy biết có bản mới mà chưa cài được, lần đếm máy hằng ngày gửi kèm lý do, ví dụ lúc bật máy chưa có "
            "mạng, để nhóm phát triển biết mà sửa. Không gửi gì khác. Muốn tắt hẳn việc đếm máy: chạy sudo caramos-ota "
            "--stats off.",
        ),
        (
            "Computers still on CaramOS 1.0 could install a new version only while starting. When the network was not "
            "up yet, above all a Wi-Fi that connects only after login, they skipped it and stayed on their old version."
            " From this version they update while you use them. The new taskbar, Vietnamese typing from the start and "
            "the App Center icon show from the next login.",
            "CaramOS Business employee computers show the new admin's name after the admin role moves to another "
            "computer (CaramOS Business 0.4.1).",
            "When a computer knows of a new version it could not install, the daily count adds why, for example no "
            "network at start-up, so the team can fix it. Nothing else is sent. To turn the count off: run sudo "
            "caramos-ota --stats off.",
        ),
    ),
    (
        "1.5.4.1",
        "Thống kê số máy hằng ngày biết thêm máy dùng ở trường hay ở công ty",
        "The daily count of computers also tells whether they are used in a school or a company",
        (
            "Mỗi ngày một lần, máy vẫn báo cho trang CaramOS rằng máy đang được dùng, kèm phiên bản và bản Cinnamon "
            "hay Xfce. Từ bản này, máy báo thêm nó thuộc Phòng máy (máy giáo viên hay học sinh), thuộc CaramOS "
            "Doanh nghiệp (máy quản lý hay nhân viên), hay không thuộc nhóm nào.",
            "Các máy cùng một phòng máy, hoặc cùng một công ty, gửi kèm một mã nhóm giống nhau để biết mỗi nơi có bao "
            "nhiêu máy. Mã này đổi mỗi ngày và không chứa tên trường, tên công ty hay tên máy. Không gửi gì khác.",
            "Muốn tắt hẳn việc đếm máy: chạy sudo caramos-ota --stats off.",
        ),
        (
            "Once a day the computer still tells the CaramOS site that it is in use, with its version and edition. From "
            "this version it also says whether it is in a Computer Lab (a teacher's or a student's computer), in "
            "CaramOS Business (the admin or an employee), or neither.",
            "The computers of one lab, or of one company, send the same group number, so the count shows how many "
            "computers each place has. The number changes every day and names no school, company or computer. Nothing "
            "else is sent.",
            "To turn the count off: run sudo caramos-ota --stats off.",
        ),
    ),
    (
        "1.5.4",
        "Ứng dụng của CaramOS tự lên bản mới; loa màn hình không còn to hết cỡ lúc bật máy",
        "CaramOS's own apps update themselves; monitor speakers no longer start at full volume",
        (
            "CaramOS Doanh nghiệp, Ký số và plugin thanh tác vụ Xfce giờ tự lên bản mới cùng CaramOS, giống App "
            "Center. Máy chưa cài ứng dụng nào thì không bị cài thêm.",
            "Máy đã cài CaramOS Doanh nghiệp được nâng lên bản 0.4.0 ngay trong lần cập nhật này. Từ bản này, máy "
            "quản lý chuyển được vai trò sang một máy khác qua mạng: vào Sao lưu, bấm Chuyển sang máy khác. Các máy "
            "nhân viên tự theo máy mới, không phải ghép lại. Ứng dụng cũng có biểu tượng mới: chiếc cặp trắng với "
            "trái khế CaramOS.",
            "Loa màn hình (HDMI) và loa USB phát đúng mức trên thanh âm lượng ngay sau khi bật máy, không còn to hết "
            "cỡ cho tới khi chỉnh lại. Có tác dụng từ lần đăng nhập sau.",
        ),
        (
            "CaramOS Business, the digital signature tools and the Xfce taskbar plugin now update with CaramOS, like "
            "the App Center. Nothing is installed on a computer that does not have them.",
            "A computer with CaramOS Business gets version 0.4.0 in this update. From this version, the admin "
            "computer can hand its role to another computer over the network: open Backup, then Hand over to another "
            "machine. Employees' computers follow the new one without pairing again. The app also has a new icon: a "
            "white briefcase with the CaramOS starfruit.",
            "Monitor (HDMI) and USB speakers play at the level the volume slider shows right after a start, instead "
            "of full volume until the slider is moved. It works from the next login.",
        ),
    ),
    (
        "1.5.3.1",
        "Máy cài từ CaramOS 1.0 không còn đứng lâu ở màn hình cập nhật lúc bật máy",
        "Computers installed from CaramOS 1.0 no longer wait at the update screen when they start",
        (
            "Một số máy cài từ CaramOS 1.0.11 trở về trước đứng ở màn hình \"Đang cập nhật CaramOS: xong 0/68 bước\" "
            "gần một tiếng mỗi lần bật máy. Bước cập nhật đầu tiên chờ bộ gõ Lotus, còn Lotus lại chờ máy bật xong. "
            "Ở lần bật máy kế tiếp, máy cập nhật xong trong vài phút rồi vào màn hình đăng nhập như thường.",
            "Từ bản này, nếu một bước cập nhật lúc bật máy phải chờ một phần mềm chỉ chạy sau khi máy bật xong, "
            "CaramOS không chờ nữa mà làm tiếp; phần mềm đó tự chạy khi máy bật xong.",
        ),
        (
            "Some computers installed from CaramOS 1.0.11 or older waited at \"Updating CaramOS: 0 of 68 steps done\" "
            "for almost an hour each time they started. The first step of the update waited for the Lotus input "
            "method, which waited for the start to finish. At the next start the update finishes within minutes and "
            "the login screen comes as usual.",
            "From this version on, when a step of the update at start-up would wait for a program that only runs once "
            "the start is over, CaramOS goes on without waiting; that program starts when the start is over.",
        ),
    ),
    (
        "1.5.2.10",
        "Phòng máy: Veyon Master tự tìm lại máy học sinh khi máy đổi địa chỉ IP",
        "Computer Lab: Veyon Master finds students' computers again when their IP address changes",
        (
            "Khi router cấp cho máy học sinh một địa chỉ IP khác, ví dụ sau khi router khởi động lại hay máy tắt vài "
            "ngày, máy giáo viên tự tìm lại máy đó trong vòng vài phút. Trước đây Veyon Master báo máy đó không kết nối "
            "được, hoặc hiện màn hình của máy khác trong ô của nó.",
            "Sau khi cập nhật, trên máy giáo viên đóng và mở lại Veyon Master một lần. Không cần ghép lại máy nào.",
            "App Center có hai bản Veyon cho Phòng máy: Veyon 4.11 (bản mới) và Veyon 4.7 (bản cũ, như CaramOS 1.4). "
            "Cài bản nào thì máy dùng bản đó; đổi riêng máy giáo viên hay cả phòng đều được.",
            "App Center có thêm chút màu của CaramOS: nút phụ màu xanh nhạt, vạch cam nhỏ trước tiêu đề mỗi mục.",
        ),
        (
            "When the router gives a student's computer another IP address, for example after the router restarted or "
            "the computer was off for some days, the teacher's computer finds it again within a few minutes. Before, "
            "Veyon Master showed that computer as unreachable, or another computer's screen in its tile.",
            "After the update, close Veyon Master on the teacher's computer and open it again once. No computer needs "
            "to be paired again.",
            "The App Center has two Veyon versions for Computer Lab: Veyon 4.11 (new) and Veyon 4.7 (old, as in "
            "CaramOS 1.4). A computer uses the one installed; change only the teacher's computer or the whole room.",
            "The App Center gets a touch of CaramOS colour: light green secondary buttons, a small orange mark before "
            "each section title.",
        ),
    ),
    (
        "1.5.2.9",
        "Kiểm tra driver có giao diện mới, chút xanh và cam của CaramOS",
        "A new look for Driver Check, with a touch of CaramOS green and orange",
        (
            "Kiểm tra driver được làm lại cho giống App Center: phần cứng của máy xếp thành một danh sách gọn, mỗi "
            "dòng ghi rõ Hoạt động, Cần xử lý hay Không hoạt động bằng chữ màu, việc cần làm ở ngay trên.",
            "Kiểm tra driver có biểu tượng mới: con chip có trái khế của CaramOS ở giữa, trong menu và trên thanh tác "
            "vụ.",
            "Kiểm tra driver, Góp ý & hỗ trợ và Update Center có thêm chút màu CaramOS: nút phụ màu xanh nhạt thay cho "
            "nút xám, một vạch cam nhỏ trước tiêu đề mỗi mục.",
            "Biểu tượng mới hiện trong menu ngay sau khi cập nhật; cửa sổ đang mở thì đóng rồi mở lại để thấy giao "
            "diện mới.",
        ),
        (
            "Driver Check is rebuilt to match the App Center: this computer's hardware is one tidy list, each line "
            "saying Works, Needs attention or Not working in colour, with what to do right above it.",
            "Driver Check has a new icon: a chip with the CaramOS starfruit at its heart, in the menu and on the taskbar.",
            "Driver Check, Feedback & Help and the Update Center get a touch of CaramOS colour: light green secondary "
            "buttons instead of grey ones, and a small orange mark before each section title.",
            "The new icon shows in the menu right after the update; close an open window and open it again to see the "
            "new look.",
        ),
    ),
    (
        "1.5.2.8",
        "Tự động cập nhật không còn bật Update Center lên lúc đăng nhập",
        "Automatic updates no longer open the Update Center at login",
        (
            "Khi đã bật Tự động cập nhật, Update Center không còn tự mở lúc đăng nhập chỉ vì có bản cập nhật đang chờ. "
            "Máy tự cài khi có mạng, khi cắm sạc, hay ở lần bật máy sau.",
            "Bản cập nhật chờ quá ba ngày thì có một thông báo nhỏ với nút Cập nhật ngay, mỗi ngày nhiều nhất một lần.",
            "Update Center vẫn tự mở khi cần bạn làm gì đó: lần tự cập nhật trước bị lỗi, ổ đĩa gần đầy, hay ba lần bật "
            "máy vẫn chưa cài xong.",
            "USB chạy thử và máy có ổ hệ thống đóng băng không còn tự mở Update Center.",
        ),
        (
            "With automatic updates on, the Update Center no longer opens at login just because an update waits. The "
            "computer installs it by itself once it has a network, is plugged in, or at the next start.",
            "An update that has waited more than three days gets a small notification with Update now, once a day at "
            "most.",
            "The Update Center still opens when you need to do something: the last automatic update failed, the disk "
            "is almost full, or three starts did not finish the update.",
            "The live USB and computers with a frozen system drive no longer open the Update Center by themselves.",
        ),
    ),
    (
        "1.5.2.7",
        "Phòng máy: chiếu đúng màn hình chính, hỏi lại trước khi tắt máy",
        "Computer Lab: Demo shows the main screen, power actions ask first",
        (
            "Máy giáo viên có thêm máy chiếu hay màn hình thứ hai thì Chiếu màn hình (Demo) mặc định chiếu màn hình "
            "chính, nên máy học sinh thấy đầy màn hình, không còn hai màn hình bị ép vào nửa trên.",
            "Bấm Tắt máy, Khởi động lại hay Đăng xuất cho cả phòng thì Veyon Master hỏi lại trước.",
            "Máy học sinh tìm được máy giáo viên cả khi tường lửa đang bật, và có thể gõ thẳng địa chỉ máy giáo viên. "
            "Trang ghép nối trên máy giáo viên tự mở các cổng cần thiết khi tường lửa bật.",
            "USB chạy thử và máy vừa thêm tài khoản khởi động nhanh hơn: bộ gõ Lotus không còn bắt hệ thống nạp lại "
            "lúc khởi động.",
        ),
        (
            "On a teacher's computer with a projector or a second monitor, Demo shares the main screen by default, so "
            "the students see it full screen instead of both screens squeezed into the top half.",
            "Power down, Reboot and Log off for the whole room ask first in Veyon Master.",
            "A student's computer finds the teacher's even with the firewall on, and can take the teacher's address "
            "typed in. The teacher's pairing page opens the ports it needs when the firewall is on.",
            "The live USB and a computer with a new account start faster: the Lotus input method no longer makes the "
            "system reload at startup.",
        ),
    ),
    (
        "1.5.2.6",
        "Số phần trăm cạnh thanh âm lượng và độ sáng",
        "Percentages beside the volume and brightness sliders",
        (
            "Trung tâm điều khiển hiện số phần trăm cạnh các thanh âm lượng, micrô và độ sáng. Bản Xfce thấy ngay sau "
            "khi cập nhật, bản Cinnamon thấy từ lần đăng nhập sau.",
            "Bản Xfce: thêm đồng hồ của Xfce vào thanh tác vụ rồi gỡ ra thì đồng hồ có lịch âm hiện lại ngay, không "
            "phải chờ đăng nhập lại.",
            "Ứng dụng Máy tính ngăn chữ số của số dài theo hàng nghìn, ví dụ 1.234.567.",
            "App Center có thêm Bộ gõ tiếng Trung (Pinyin) ở bước Tiện ích thường dùng.",
        ),
        (
            "The Control Center shows the percentage beside the volume, microphone and brightness sliders. On Xfce it "
            "shows right after the update, on Cinnamon from the next login.",
            "Xfce edition: after Xfce's own clock is added to the taskbar and taken out again, the clock with the "
            "lunar calendar comes back at once, without logging in again.",
            "The Calculator app groups the digits of long numbers by thousands, such as 1,234,567.",
            "The App Center offers Chinese input (Pinyin) in its Everyday tools step.",
        ),
    ),
    (
        "1.5.2.5",
        "Mỗi bản cập nhật nhỏ có ghi chú riêng",
        "Each small update has its own notes",
        (
            "Trước đây, các bản cập nhật nhỏ như 1.5.2.4 chỉ hiện dòng “Thông tin phiên bản”. Giờ Trung tâm cập nhật "
            "và trang “Xem có gì mới” ghi rõ từng bản thay đổi gì. Máy bỏ qua vài bản rồi mới cập nhật thì thấy ghi "
            "chú của từng bản, như danh sách này.",
        ),
        (
            "Small updates such as 1.5.2.4 used to show only “Version information”. The Update Center and the "
            "“See what's new” page now say what each one changes. A computer that skipped a few updates sees the "
            "notes of each, as in this list.",
        ),
    ),
    (
        "1.5.2.4",
        "Chữ ký số trong App Center: ký và kiểm tra file PDF",
        "Digital signatures in the App Center: sign and check PDF files",
        (
            "App Center có bước Chữ ký số mới. Ký số CaramOS ký file PDF bằng USB token và kiểm tra chữ ký số trong "
            "file PDF; phần ký mới thử bằng token giả lập, chưa thử với token thật. Xem thêm ở "
            "caramos.vietnamlinuxfamily.net/chu-ky-so/.",
        ),
        (
            "The App Center has a new Digital signatures step. CaramOS Digital Signatures signs PDF files with a USB "
            "token and checks the digital signatures in PDF files; signing has been tried with emulated tokens only, "
            "not yet with a real token. More at caramos.vietnamlinuxfamily.net/en/digital-signatures/.",
        ),
    ),
    (
        "1.5.2.3",
        "Máy kiểm tra cập nhật sau mỗi lần mở máy",
        "The computer checks for updates after each start",
        (
            "Máy kiểm tra cập nhật khoảng 15 phút sau mỗi lần mở máy, ngoài lần kiểm tra lúc nửa đêm. Máy văn phòng "
            "hay phòng máy tắt trước nửa đêm giờ nhận bản sửa ngay trong ngày được dùng.",
        ),
        (
            "The computer checks for updates about 15 minutes after each start, besides the check at midnight. Office "
            "and school computers that are off before midnight now get fixes on the day they are used.",
        ),
    ),
    (
        "1.5.2.2",
        "Thanh âm lượng bản Xfce hiện đúng sau khi máy tự cập nhật",
        "The Xfce sound level looks right after an automatic update",
        (
            "Bản Xfce: máy tự cập nhật trong lúc bạn đang dùng thì thanh âm lượng không còn hiện trong một khung cao "
            "cho tới lần đăng nhập sau. Bản cập nhật nào đổi Trung tâm điều khiển thì Trung tâm điều khiển khởi động "
            "lại ngay sau khi cài: đồng hồ và nút của nó tắt đi vài giây rồi hiện lại.",
        ),
        (
            "Xfce edition: when the computer updates itself while you work, the sound level no longer shows in a tall "
            "box until the next login. An update that changes the Control Center starts it again as soon as it is "
            "installed: the clock and its button go away for a few seconds, then come back.",
        ),
    ),
    (
        "1.5.2.1",
        "Máy dùng bản cũ tự lên bản mới; máy Cinnamon không còn thấy mục cập nhật của Xfce",
        "Older computers update themselves; Cinnamon no longer lists an Xfce update",
        (
            "Máy còn ở CaramOS 1.3.3 trở về trước cài bản cập nhật ở lần khởi động sau, trước màn hình đăng nhập, một "
            "lần duy nhất. Máy Cinnamon không còn thấy mục “Thông báo hiện ở góc dưới bên phải”, vốn chỉ dành cho "
            "bản Xfce.",
        ),
        (
            "Computers on CaramOS 1.3.3 or older install the update at the next start, before the login screen, once. "
            "Cinnamon computers no longer list “Notifications at the bottom right”, which is only for the Xfce "
            "edition.",
        ),
    ),
)

# This version's own title and notes (its entry in RELEASE_HISTORY), for the manifest: empty when PRODUCT_VERSION
# has no entry, as after a release with migrations only.
_OWN = next((entry for entry in RELEASE_HISTORY if entry[0] == PRODUCT_VERSION), None)
RELEASE_TITLE_VI = _OWN[1] if _OWN else ""
RELEASE_TITLE_EN = _OWN[2] if _OWN else ""
RELEASE_NOTES_VI: tuple[str, ...] = tuple(_OWN[3]) if _OWN else ()
RELEASE_NOTES_EN: tuple[str, ...] = tuple(_OWN[4]) if _OWN else ()
