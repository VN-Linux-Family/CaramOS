# xfce4-panel

Thanh tác vụ của bản Xfce (xfce4-panel 4.18.4 của Ubuntu 24.04), đóng gói lại cho PPA của CaramOS để **biểu tượng khay
kiểu cũ (XEmbed)** hiện ra: chương trình chạy bằng Wine như LINE, IBus, và các ứng dụng đời cũ; và để **thanh tác vụ
không biến mất khi khởi động lại**.

CaramOS 2.x (Mint 27) dùng xfce4-panel 4.20.7 của Ubuntu 26.04 với một bản vá, `series/resolute/patches/caramos-restart-keeps-a-panel.patch`:
Xfce đã tự sửa biểu tượng khay từ 4.20.4, còn lỗi khởi động lại thì `panel/main.c` vẫn y nguyên. Trên máy thử Mint 27, bản của
Ubuntu mất thanh tác vụ một lần trong 30 lần khởi động lại.

## Vì sao cần gói này

Khay của Xfce tự vẽ các biểu tượng kiểu cũ có nền trong suốt. Bản 4.18 lấy vị trí của biểu tượng tính từ mép cửa sổ,
rồi vẽ ở vị trí đó tính từ mép khay. Hai mép này trùng nhau khi khay chạy trong tiến trình riêng, như Ubuntu và Mint làm.
CaramOS cho khay chạy ngay trong thanh tác vụ để bớt khoảng 10 MB bộ nhớ (`systray-in-panel` trong
`packages/caramos-desktop/debian/caramos-settings-xfce.d/20-plugins.patches`, có từ 1.5.4.10), nên biểu tượng bị vẽ lệch
ra ngoài khay: khay vẫn chừa chỗ mà không thấy gì. Lỗi có ở mọi cạnh màn hình, khi khay có hai hàng, khi phóng 200 % và
khi bấm nút mở các biểu tượng ẩn. Biểu tượng kiểu mới (StatusNotifier) và biểu tượng kiểu cũ không có nền trong suốt
không bị.

Còn khi khởi động lại (`xfce4-panel --restart`, như trang Thanh tác vụ của Trung tâm điều khiển vẫn làm), thanh tác vụ cũ mở
thanh mới rồi mới kết thúc. Thanh mới lên nhanh hơn một chút thì thấy tên `org.xfce.Panel` còn của thanh cũ, tưởng mình là
thanh thứ hai và tự thoát; thanh cũ cũng thoát, và máy không còn thanh tác vụ cho tới lần đăng nhập sau. Khoảng 20 lần khởi
động lại thì gặp một lần.

## Nguồn

- **Gói gốc:** gói nguồn `xfce4-panel` 4.18.4-1ubuntu0.1 của Ubuntu 24.04 (noble-updates) trên Launchpad. `Makefile`
  ghim SHA-256 của `.dsc`, `.orig.tar.bz2` và `.debian.tar.xz`.
- **`debian/`:** đúng `debian/` của Ubuntu (ba bản vá của Debian và Ubuntu giữ nguyên), thêm hai bản vá và mục
  changelog của chúng. Riêng `debian/copyright` được viết lại theo dạng máy đọc được, vì `tools/unconfirmed_copyright.py` dừng mọi
  lần phát hành khi có gói không ở dạng đó. `make ubuntu-diff` cho xem khác biệt.
- Giấy phép: GPL-2+ và LGPL-2.1+ (như xfce4-panel, xem `debian/copyright`).

## Bản vá

`debian/patches/caramos-tray-icons-in-their-place.patch` (`plugins/systray/systray.c`) là bản sửa của chính Xfce:
[3d21aa95](https://gitlab.xfce.org/xfce/xfce4-panel/-/commit/3d21aa95105c71bbf037f990c9579392e7398b51), có trong Xfce từ
xfce4-panel 4.20.4 ([lỗi #909](https://gitlab.xfce.org/xfce/xfce4-panel/-/issues/909)). Nhánh 4.18 của Xfce không nhận
bản sửa này.

`debian/patches/caramos-restart-keeps-a-panel.patch` (`panel/main.c`) là của CaramOS: thanh cũ trả lại tên rồi mới mở thanh
mới. Chưa gửi cho Xfce.

## Dùng

```bash
make deb          # dựng .deb trong container Ubuntu 24.04 (build/*.deb)
make test         # biểu tượng và khởi động lại, trên màn hình ảo: sai với bản của Ubuntu, đúng với build/*.deb (cần Docker)
make source       # gói nguồn cho PPA
make upload-test  # HEAD lên PPA thử (kiểm tra, dựng, ký, gửi: tools/release/README.md)
make upload       # như trên, lên PPA chính, sau khi đã thử; hỏi gõ lại số phiên bản
make ubuntu-diff  # so debian/ với của Ubuntu

# Cho Ubuntu 26.04 (CaramOS 2.x): gói nguồn trước, rồi .deb trong build/resolute/debs/
make source SERIES=resolute && make deb SERIES=resolute && make test SERIES=resolute
```

`make test` mở thanh tác vụ thật trên một màn hình ảo (Xvfb), cho ba biểu tượng một màu vào khay rồi tìm màu đó trên màn
hình: mỗi màu phải phủ đúng chỗ của biểu tượng và không có ở đâu khác. Có 12 trường hợp: bốn cạnh màn hình, hai hàng,
phóng 200 %, có và không có nền trong suốt, biểu tượng ẩn và nút mở chúng. Rồi nó khởi động lại thanh tác vụ:
một lần với thanh cũ bị giữ lại hai giây lúc thoát (bản của Ubuntu lần nào cũng mất thanh tác vụ), rồi 20 lần liền như
bình thường. Pull request sửa gói này thì GitHub chạy test đó (`xfce4-panel tests`).

## Tới máy người dùng

Cách đi giống `xfdesktop4` ([README](../xfdesktop4/README.md)): ISO bản Xfce cài `xfce4-panel` và `libxfce4panel-2.0-4`
của gói này và dừng dựng nếu ảnh vẫn có bản của Ubuntu. Máy đã cài nhận cả hai trong một lần `apt-get`, ở lần kiểm tra
cập nhật hằng ngày của caramos-ota, lên đúng số trong danh sách gói của bản CaramOS đang cài. Hai gói `-dev` và
`gir1.2-` chỉ dành cho người lập trình, ISO không cài.

Thanh tác vụ đang chạy không tự khởi động lại khi gói được cập nhật: người dùng không thấy gì, và biểu tượng hiện ra từ
lần đăng nhập sau.

## Khi Ubuntu ra bản mới, và khi nào bỏ gói

Phiên bản `4.18.4-1ubuntu0.1+caramosN` cao hơn bản của Ubuntu nên APT chọn bản trên PPA. Bản cập nhật sau của Ubuntu
(4.18.4-1ubuntu0.2 chẳng hạn, thường là bản vá bảo mật) lại cao hơn và thay gói này: máy có ngay bản vá đó, nhưng biểu
tượng kiểu cũ lại mất cho tới khi gói được dựng lại. Mỗi ngày `.github/workflows/rebuild-alerts.yml` xem Ubuntu và Mint
có bản như thế chưa và mở issue. Khi đó: đổi `UBUNTU_VERSION` và các SHA-256 trong `Makefile`, chép `debian/` mới của
Ubuntu (trừ `copyright`), thêm lại hai bản vá và mục changelog, rồi `make deb test`.

Bản cho Ubuntu 26.04 là `4.20.7-1caramosN`, không có dấu `+`, để bản vá bảo mật của Ubuntu (4.20.7-1ubuntu0.1) thắng nó; khi đó
đổi `UBUNTU_VERSION` và các SHA-256 trong `series/resolute/recipe.mk` rồi dựng lại.

Bỏ gói khi Xfce tự sửa lỗi khởi động lại. `make test` báo đỏ khi bản của Ubuntu không còn lỗi này.
