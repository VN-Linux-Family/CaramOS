# xfce4-docklike-plugin

Docklike Taskbar, đóng gói cho PPA của CaramOS. Trên CaramOS Xfce nó là đảo giữa của thanh tác vụ: ứng dụng ghim
và đang chạy, gộp theo ứng dụng, có chấm báo đang chạy, như danh sách cửa sổ ở đảo giữa của bản Cinnamon.

## Vì sao cần gói này

Ubuntu 24.04 không có gói này; nó chỉ có từ Ubuntu 25.04 và Debian 13. Bản 0.4.3 của Debian cần libxfce4windowing
4.19.4, còn Ubuntu 24.04 có 4.19.3. Vì vậy CaramOS dùng bản 0.4.2: bản này dùng libwnck như phần còn lại của Xfce 4.18.

## Nguồn

- **Upstream:** tarball phát hành `xfce4-docklike-plugin-0.4.2.tar.bz2` từ archive.xfce.org. `Makefile` ghim SHA-256
  của tarball.
- **Kiểm chứng nguồn:** mã viết tay trong `src/` của tarball trùng với tag `xfce4-docklike-plugin-0.4.2` trên
  gitlab.xfce.org. Archive của tag đó có SHA-256 mà FreeBSD ports đã ghi (`94229e9a…`, commit `2f999a13`).
- **Đóng gói:** lấy từ gói Debian 0.4.3-1 của Kirill Rekhov, bỏ libxfce4windowing. Giấy phép: GPL-3.

## Bản vá

- `debian/patches/caramos-new-app-icon.patch`: cài một ứng dụng khi thanh tác vụ đang chạy (từ App Center chẳng hạn)
  rồi mở nó, thì nút của nó trên đảo giữa hiện hình xám chứ không phải biểu tượng của ứng dụng, phải khởi động lại
  thanh tác vụ mới đúng. Có hai lý do. Plugin chỉ lập danh sách thư mục ứng dụng một lần lúc khởi động, nên không
  đọc thư mục tạo sau đó, ví dụ thư mục của ứng dụng Flatpak cài riêng cho một người dùng. GTK thì chỉ thấy biểu
  tượng mới khi chính thư mục của bộ biểu tượng thay đổi, nên biểu tượng chép vào một thư mục đã có, ví dụ
  `~/.local/share/icons/hicolor/48x48/apps`, bị coi là không có. Bản vá cho plugin lập lại danh sách thư mục mỗi
  khi ứng dụng thay đổi, và đọc lại bộ biểu tượng khi không thấy biểu tượng của một nút. Upstream (đến tháng
  12/2026) chưa sửa chỗ này.
- `debian/patches/caramos-start-pkexec-apps.patch`: ứng dụng ghim mà tự hỏi mật khẩu quản trị viên (`Exec=pkexec` trong
  tệp `.desktop`, ví dụ "Nguồn Phần mềm") bấm vào thì không mở, cũng không báo gì. Plugin mở ứng dụng qua một tiến
  trình trung gian kết thúc ngay, mà `pkexec` không chạy cho chương trình đã mất tiến trình cha. Bản vá để ứng dụng là
  con của thanh tác vụ, như menu của chính Xfce.

Hai giới hạn đã biết:

- Mục riêng của ứng dụng trong menu chuột phải (như "Cửa sổ mới") vẫn mở theo cách cũ, nên mục nào có `Exec=pkexec` thì
  bấm vào không có gì. Đến tháng 12/2026 chưa thấy ứng dụng nào có mục như vậy.
- Ứng dụng ghim mà chương trình đã bị gỡ hay tệp `.desktop` sai thì bấm vào không mở và không báo gì trên màn hình, chỉ có
  một dòng trong nhật ký.

Sửa phần mở ứng dụng thì thử thêm bằng tay, vì upstream không có test nào: mở một ứng dụng từ thanh tác vụ, gỡ Docklike khỏi
thanh trong lúc ứng dụng còn mở, rồi đóng ứng dụng. Thanh tác vụ phải vẫn chạy, và thêm Docklike lại thì dùng được ngay.

## CaramOS 2.x (resolute)

Ubuntu 26.04 có sẵn docklike 0.5.1, nhưng cả hai lỗi trên vẫn còn. Gói cho resolute vì vậy là gói của Ubuntu
(`0.5.1-2`) cộng hai bản vá đã chuyển sang 0.5.1, trong `series/resolute/`, và `caramos-quit-with-settings-open.patch`:
panel không còn hỏng khi thoát lúc cửa sổ cài đặt của nó đang mở. Dựng bằng `make source SERIES=resolute`, số
`0.5.1-2caramos2`.

## Dùng

```bash
make deb      # dựng .deb trong container Ubuntu 24.04 (build/*.deb)
make source   # gói nguồn cho PPA
make upload-test  # HEAD lên PPA thử (kiểm tra, dựng, ký, gửi: tools/release/README.md)
make upload       # như trên, lên PPA chính, sau khi đã thử; hỏi gõ lại số phiên bản
```

Khi dựng ISO bản Xfce, `scripts/packages.sh` cài gói này sau các gói của CaramOS. Nếu có sẵn
`build/*.deb` thì cài bản đó, để dựng thử trước khi gói lên PPA; nếu không thì cài từ PPA. Vì vậy, khi phát hành bản
đầu tiên có Xfce, phải đưa gói lên PPA trước khi gắn tag.

Cấu hình mặc định (ứng dụng ghim, chấm báo) nằm ở `/usr/share/caramos/xfce/xfce4/panel/docklike.rc` của gói
`caramos-settings-xfce`, trong repo là
`packages/caramos-desktop/payload/caramos-settings-xfce/usr/share/caramos/xfce/xfce4/panel/docklike.rc`. Máy cài từ ISO
1.x còn bản cũ ở `/etc/xdg/caramos-xfce/xfce4/panel/docklike.rc`, và bản đó đứng trước. Hình đảo nằm ở
`packages/caramos-ota/usr/share/caramos-ota/xfce/panel-islands.css`.
