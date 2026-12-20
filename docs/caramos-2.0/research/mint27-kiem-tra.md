# Mint 27 "Adrien" và CaramOS: kiểm tra ngày 19/12/2026

Mint 27 ra ngày 18/12/2026, dựa trên Ubuntu 26.04 "resolute", dùng Cinnamon 6.8.7. CaramOS hiện dựa trên Mint 22.3 "Zena" (Ubuntu 24.04 "noble"). Mint 22.x còn được hỗ trợ tới tháng 4/2029.

Cách kiểm tra: đọc mã, chưa chạy thử trên máy thật hay VM. Nguồn đã tải về: danh sách gói của Mint 27 và của resolute, mintupgrade 2026.12.17.1, các gói .deb của Cinnamon 6.8, Xfce 4.20, CopyQ 13 và fcitx5 5.1.19. Bảng chi tiết từng migration nằm trong file `mint27-migrations-audit.md` cùng thư mục (tiếng Anh).

## 1. Máy người dùng đang chạy CaramOS có lên Mint 27 được không?

Không tự lên được. Nếu người dùng tự nâng bằng mintupgrade thì máy mất phần CaramOS.

- **Không có lời mời nâng cấp.** Migration 20261213170000_hide_mint_update ẩn mint-upgrade-info, còn caramos-ota chỉ cập nhật trong noble. Máy người dùng sẽ không thấy lời mời lên Mint 27, và nên giữ nguyên như vậy.
- **Nếu người dùng tự cài mintupgrade rồi chạy:**
  - Bước kiểm tra phiên bản qua được: /etc/linuxmint/info ghi CODENAME=zena và EDITION là Cinnamon hoặc Xfce, đúng thứ mintupgrade đòi.
  - Bị chặn ở bước "Package repositories". PPA vietnamlinuxfamily/caram-os chưa có bản cho resolute (dists/resolute trả về 404), nên người dùng phải tắt PPA. Kho gõ Lotus thì đã có bản resolute.
  - Bị chặn tiếp ở bước "Foreign packages": 20 gói bản +caramos phải hạ về bản gốc của Ubuntu trước khi nâng. Các bản sửa của mình mất hết:
    - fcitx5 +caramos2: bản sửa biểu tượng Lotus và lỗi đổi theme làm đứng máy;
    - Veyon 4.11.7: bị hạ về 4.7.5, sau đó lên 4.9.7 của resolute. Phòng máy mất các bản sửa của 4.11, trong đó có Demo "All screens";
    - opensc +caramos1;
    - xfdesktop4 +caramos1: mất New ▸ Folder;
    - fastfetch.
  - Các gói chỉ có trên PPA được giữ lại nhưng không còn được cập nhật: caramos-ota, xfce4-caramos-plugin, caramos-business, caramos-ky-so, captdriver, caram-os-demo. Lý do: sau khi tắt PPA, mintupgrade coi chúng là gói "mồ côi từ trước" nên không xóa.
  - mintupgrade cài lại mint-meta-cinnamon (hoặc mint-meta-xfce), rồi xóa cinnamon-screensaver, gnome-terminal, file-roller, gnome-system-monitor, baobab, yelp... Một số migration của mình dựa vào các gói này.
  - Sau khi nâng xong, mintsystem đổi tên máy về "Linux Mint 27". File /etc/caramos-release vẫn ghi noble, nên caramos-ota vẫn chạy nhưng PPA đã tắt, OTA coi như chết.
- **Kết luận:** chưa có đường nâng an toàn. Muốn đưa người dùng lên Mint 27 thì cần:
  1. dựng gói cho resolute trên PPA;
  2. ra bản CaramOS dựa trên Mint 27;
  3. làm công cụ nâng cấp riêng của CaramOS: tắt PPA noble, bật PPA resolute, giữ các gói của mình, chạy lại migration.

## 2. Migration của mình có lắp vào Mint 27 được không?

Trong 104 migration:
- 85 chạy được: 33 đã kiểm từ file, 52 suy ra;
- 17 phải sửa;
- 1 hỏng;
- 1 không còn cần trên Mint 27.

Tất cả key gsettings/dconf mà migration dùng vẫn còn trên Mint 27, cùng kiểu dữ liệu.

**Hỏng hoặc phải sửa trước khi làm bản trên Mint 27:**
- **caramos-ota từ chối chạy:** release.py chỉ nhận codename noble, và cả 104 manifest đều ghi noble.
- **Các bản +caramos trên PPA đều dựng cho noble.** Bước kiểm tra trong customize.sh báo qua nhầm với fcitx5 và xfdesktop4, vì bản của Mint 27 có số phiên bản cao hơn.
- **Hook dựng ISO chạy sai thứ tự:** hook 0100 ghi codename noble trước khi hook 0150 đọc nó, nên Lotus bị lấy từ kho noble.
- **Taskbar ba dock:** appGroup.js của Cinnamon 6.8.7 lệch 2 trong 10 điểm neo, nên bản vá bị bỏ qua mà không báo gì. Kéo theo 2 migration khác. Settings-schema.json đè lên grouped-window-list cũng đã cũ.
- **CopyQ 13 bỏ tùy chọn clipboard_tab** mà caramos-clipboard dùng (lịch sử clipboard).
- **Bản vá ô mật khẩu (H-1200):** Cinnamon 6.8 dùng fcitxInputMethod.js cho fcitx5, nên bản vá nằm trong inputMethod.js không còn tác dụng.
- **Xfce power manager 4.20 bỏ blank-on-ac và blank-on-battery:** ảnh hưởng lock_screen_later và file cấu hình đè lên của Xfce.
- **Start Menu search và terminal mặc định vẫn trỏ tới gnome-terminal và gnome-system-monitor.** Mint 27 dùng velocitty.
- **Release metadata ghi zena.** Trên Mint 27 phải là adrien.
- **caramos-business cần cargo-1.85 và rustc-1.85,** mà resolute không có.
- **Bản vá xfdesktop4 không áp được vào 4.20.1.** Bản vá docklike chỉ áp được một phần vào 0.5.1.

**Chưa kiểm được:**
- cách các app chạy trên Python 3.14, GTK 4.22 và Cinnamon 6.8;
- theme Cinnamon-Delight;
- giao diện màn đăng nhập slick-greeter;
- cấu trúc ISO Mint 27 mà script dựng ISO dựa vào. Cái này cần tải ISO về.
