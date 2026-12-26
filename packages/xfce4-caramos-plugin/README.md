# xfce4-caramos-plugin

Plugin thanh tác vụ Xfce của CaramOS, đóng gói cho PPA. Trên CaramOS Xfce nó gồm các plugin trong thanh tác vụ:

- `caramos-control-center`: Control Center trong đảo phải (giữa khay hệ thống và nút Góp ý & hỗ trợ), như applet
  Control Center của bản Cinnamon. Đồng hồ và lịch âm, nút mạng/âm lượng/pin, bảng điều khiển và ô hiện mức âm lượng
  đều nằm ở đây;
- `caramos-show-desktop`: dải hẹp ở cuối thanh tác vụ để hiện màn hình nền;
- `caramos-launcher`: nút Start của giao diện CaramOS mới, mở bảng ứng dụng nổi giống launcher của bản Cinnamon.
  Các giao diện khác vẫn dùng Whisker;
- `caramos-appname`: tên ứng dụng đang dùng, cho thanh trên của kiểu macOS trong CaramOS Looks;
- `caramos-clock`: đồng hồ của Control Center đứng riêng, đặt ở đâu trên thanh cũng được (đồng hồ giữa thanh của
  CaramOS Looks);
- `caramos-workspaces`: các không gian làm việc dạng chấm, số hay tên, như trên Cinnamon;
- `caramos-feedback`: nút Góp ý & hỗ trợ, mở menu như applet của bản Cinnamon.
- `caramos-hot-corner`: chương trình (không phải plugin) cho "Góc nóng" của CaramOS Looks trên Xfce.

### CSS: mặc định ở FALLBACK, Looks đè ở THEME

CSS của CaramOS Looks trên Xfce nằm trong `gtk.css` của theme nó sinh ra (`caramos-look-a`, `caramos-look-b`), nên chạy
ở mức ưu tiên THEME (200). Ở GTK 3, mức ưu tiên thắng độ cụ thể của selector. Vì vậy, từ bản 2.17.0 (cờ
`css-fallback`), quy tắc cho các mục mới trên thanh là:

- **Vẻ mặc định (màu, nền, cỡ, độ đậm, bo góc) nạp ở FALLBACK (1)**, dưới theme. Mọi luật của Looks đè được, dù
  selector của Looks đơn giản hơn. Gồm: CSS của `caramos-workspaces` (`src/workspaces/ws-bar.c`) và `data/panel.css`
  (ô "Hôm nay", cỡ hình trăng, phông giờ của `caramos-clock` đứng riêng).
- Luật `button` hay `label` của theme cũng thắng FALLBACK. Nên nút nào cần giữ vẻ riêng thì không phải nút `button`
  trong CSS: nút của `caramos-workspaces` là `caramos-ws-button`, nút "Hôm nay" là `caramos-today-button`. Chúng vẫn
  là `GtkButton`, có `:hover`, `:active`, `:checked` như cũ. Nhãn thì vẫn là `label`: theme làm từ Mint-Y (như
  Cinnamon-Delight) có `.xfce4-panel.panel label { font-weight: normal; }`, nên nhãn trên thanh không đậm trừ khi Looks
  đặt `font-weight`.
- Chỉ giữ ở mức cao hơn theme (ứng dụng, 600) những gì theme không được đổi, hay không thể nằm dưới theme:
  - `padding` (và `outline-style`): theme GTK đặt lại nó cho mọi nút (`* { padding: 0; ... }` của Adwaita và các theme
    làm từ nó), luật FALLBACK không thắng được. Muốn to hơn, Looks dùng `min-width`, `min-height` hay `margin`;
  - phông giờ của đồng hồ trong Control Center (CaramOS cổ điển, phải giữ y như cũ). Riêng độ đậm thì theo thuộc tính
    `clock-bold` (từ bản 2.19.0, cờ `cc-clock-bold`): Looks ghi `false` thì không còn luật đậm nào, CSS của Looks quyết
    định;
  - độ đậm của `caramos-appname`, vì là thuộc tính `bold`: Looks ghi `bold` = `false` thì không còn luật nào và CSS
    của Looks đặt độ đậm nào cũng được;
  - `style.css` và `reset.css` của bảng Control Center (cửa sổ riêng), luật bỏ nền của nút trạng thái khi chia viên
    (`status-2`, để nền của theme không lộ quanh các viên), nút Start (`caramos-launcher`, nền và bo tròn), và bảng
    ứng dụng (`launcher.css`, USER + 1, đổi bằng thuộc tính của `launcher-2`).

### Nhẹ cho máy 4 GB không có card đồ họa (đo ở bản 2.19.0)

Máy ảo Xfce 1280x800, 2 GB RAM, không GPU, để yên 5 phút sau khi đăng nhập 1 phút. RSS và PSS tính bằng MB;
"đánh thức" là số lần luồng chính của `xfce4-panel` được đánh thức trong 5 phút (`/proc/<pid>/task/<pid>/status`).

| | CaramOS cổ điển | Giao diện có mọi thứ mới (Launchpad / Cinnamenu) |
| --- | --- | --- |
| `xfce4-panel` RSS / PSS | 48,5 / 14,5 | 55,4 / 20,8 · 57,3 / 22,4 |
| Plugin chạy riêng (wrapper), PSS | Whisker 11,9 · docklike 10,4 · khay 10,4 | docklike 10,6 · khay 10,6 |
| Tổng PSS các tiến trình của thanh | 47,2 | 42,0 · 43,6 |
| CPU trong 5 phút | 60–130 ms | 50–60 ms |
| Đánh thức trong 5 phút | 113–158, như bản 2.18.0 | 62–76 (bản 2.18.0: 133) |

- Không có bộ đếm theo giây nào khi không hiện giây: mọi đồng hồ, Hôm nay và nút trạng thái hẹn giờ theo đầu phút;
  `caramos-workspaces` gom các tín hiệu của libwnck vào một lần cập nhật lúc rảnh.
- Mỗi đầu phút mọi mục cùng dậy một lần. Từ bản 2.19.0 các mục chỉ đặt chữ hay biểu tượng khi nó đổi
  (`cc_label_set_text`, `cc_icon_set`): GTK dàn trang và vẽ lại cả khi chữ y như cũ.
- Bảng ứng dụng giữ lưới của nhóm đang chọn giữa các lần mở. Mở bảng có mọi ứng dụng (Cinnamenu) tốn 79–109 ms tới khung
  hình đầu (bản 2.18.0 dựng lại lưới: 110–218 ms); Launchpad 121 ms lần đầu, 26–52 ms các lần sau.
- Launchpad giữ ảnh nền đã thu theo cỡ màn hình trong một surface của X server để mở lại nhanh: khoảng 4 MB của Xorg ở
  1280x800 (8 MB ở 1920x1080), không tính vào RSS của thanh.

## Bảng ứng dụng (caramos-launcher)

Viết bằng C và GTK 3 (`src/launcher/`, dựng thành `libcaramos-launcher.so`), chạy trong thanh tác vụ như Control
Center. Bảng nổi ở góc dưới bên trái, cách mép màn hình và thanh tác vụ 8 px, rộng 624, cao 656, bo góc 24:

- ô tìm ở trên ("Tìm ứng dụng, cài đặt…"): tìm trên mọi ứng dụng, gõ không dấu vẫn ra ("tep" ra "Tệp"), tìm ngay
  cả khi Lotus còn đang giữ chữ (preedit);
- "Mở gần đây": năm ứng dụng mở nhiều nhất từ bảng này, bằng nhau thì cái mở gần hơn đứng trước
  (`~/.local/state/caramos-launcher/recent`, mỗi dòng là số lần mở rồi tên tệp .desktop). Lần đầu lấy danh sách gần
  đây của Whisker (`recent` của plugin). Hàng này không bao giờ trống: còn chỗ thì thêm Tệp tin, App Center,
  trình duyệt mặc định (không có thì Firefox) và Cài đặt, ứng dụng nào chưa cài thì bỏ qua, không lặp lại;
- mỗi nhóm trong menu (đọc bằng garcon, có cả `~/.config/menus/applications-merged`) là một thư mục, kể cả nhóm chỉ
  có một ứng dụng. Thư mục CaramOS đứng đầu, các thư mục khác theo thứ tự `<Layout>` của menu. Bấm vào thì thư mục
  mở ngay trong bảng, có mũi tên quay lại;
- tên tiếng Việt: khoảng 40 ứng dụng và thư mục của Xfce không có tên tiếng Việt (không có `Name[vi]`), như "Display"
  hay thư mục "Settings". Khi phiên dùng tiếng Việt, bảng lấy tên trong `src/launcher/ln-names.c` ("Màn hình", "Cài
  đặt") kèm vài từ khóa tiếng Việt; gõ tên tiếng Anh vẫn tìm ra. Ứng dụng có `Name[vi]` riêng thì giữ tên của nó, trừ
  khi `Name[vi]` chỉ chép lại tên tiếng Anh.

Phím: mũi tên để chọn, Enter để mở, Tab qua lại giữa ô tìm và lưới, Esc xóa chữ đang tìm, rồi lùi một cấp, rồi đóng.
Super (Alt+F1) mở và đóng bảng.

Cỡ biểu tượng (từ bản 2.25.0, `src/launcher/ln-zoom.c`): giữ Ctrl và lăn chuột thì biểu tượng to ra hay nhỏ lại, mỗi nấc
khoảng một phần mười, từ 24 tới 128 px; trong danh sách và kết quả tìm từ 16 tới 64 px. Ctrl với + và − cũng vậy, Ctrl+0
về cỡ thường. Số cột đổi theo cho vừa. Bảng ứng dụng, Start kiểu Windows và Launchpad dùng chung một mức, giữ trong
`~/.config/caramos/menu-icon-size` (một số nguyên, không có tệp là cỡ thường), nên đổi giao diện vẫn còn. Cinnamon làm
y như vậy (`iconsize.js` của CaramOS Looks) và đọc cùng tệp đó.

Màu theo giao diện sáng/tối của GTK (`data/launcher.css`). Khi xfwm4 bật compositor, nền bảng có độ đặc 0,98, đủ để
chữ trên màn hình nền không lộ qua; không có compositor thì đặc hẳn. Có compositor thì bảng trồi lên và hiện dần khi mở
(200 ms), chìm xuống và mờ dần khi đóng (120 ms), như bản Cinnamon; tắt hiệu ứng của GTK (`gtk-enable-animations`)
thì bảng hiện và tắt ngay.

Menu được đọc trong một luồng riêng lúc thanh tác vụ khởi động và đọc lại khi có ứng dụng cài thêm hoặc gỡ đi. Cửa sổ
dựng sẵn và giữ lại giữa các lần mở; biểu tượng nạp sẵn sau khi đọc menu vài giây.

### Thiết lập theo CaramOS Looks (`launcher-1`)

Từ bản 2.5.0, bảng nhận các thiết lập của CaramOS Looks dưới `/plugins/plugin-<id>/` trong kênh `xfce4-panel`, cùng chỗ
với `button-icon` (đặc tả: `docs/xfce-plugin-spec-launcher.md` của caramos-looks). Thiếu thuộc tính hay giá trị lạ thì
dùng mặc định, tức bảng như bản 2.4.0:

| Thuộc tính | Giá trị | Mặc định |
|---|---|---|
| `view` | `grid` (lưới biểu tượng), `list` (mỗi ứng dụng một dòng, biểu tượng trước tên) | `grid` |
| `columns` | 1–8 | 5 ở `grid`, 1 ở `list` (từ 2.16.0) |
| `icon-size` | 16, 24, 32, 48, 64; 0 (chỉ chữ) khi `list` | 48 ở `grid`, 24 ở `list` |
| `place` | `corner` (mép trái bảng thẳng mép trái nút Start, cách mép màn hình ít nhất 8 px), `center` (giữa phần màn hình ngoài thanh) | `corner` |
| `size` | `small` (0,85 lần), `normal` (624 x 656), `large` (1,2 lần); không bao giờ vượt màn hình trừ thanh và 8 px | `normal` |
| `show-recent` | hàng "Mở gần đây" | `true` |
| `groups` | `folders`, `sidebar` (cột nhóm bên trái), `flat` (mọi ứng dụng theo tên) | `folders` |
| `opacity` | 60–100 (%), nhân vào độ đặc 0,98 của nền khi có compositor | 100 |

- `grid` + `folders`: như cũ, mỗi nhóm là một thư mục. `list` + `folders`: mỗi nhóm là một dòng tiêu đề
  (`caramos-ln-title`), ứng dụng của nhóm chảy theo cột bên dưới. Ô rộng (chiều rộng bảng − 36) / `columns`. Trước
  2.16.0, `list` mà không đặt `columns` thì vẫn chia 5 cột, tên bị cắt; nay là một cột, mỗi dòng rộng hết bảng. Đặt
  `columns` thì vẫn chia đúng số cột đó.
- `sidebar`: cột nhóm (`caramos-ln-sidebar`, mỗi nút `caramos-ln-group`, nút đang chọn có `selected`), "Mở gần đây"
  đứng đầu. Khi tìm, kết quả là một danh sách phẳng như cũ ở bên phải, không nhóm nào được chọn; bấm một nhóm thì thôi
  tìm.
- Bản 2.9.0 sửa lỗi của `sidebar` (`launcher-sidebar-fix`). Trước đó nhóm đã xem rồi mà chọn lại thì trống: một nhóm
  khác, rồi nhóm cũ; và nhóm đầu khi tắt `show-recent`. CaramOS Looks thấy `launcher-sidebar-fix` trong `features` thì
  biết `sidebar` không có lỗi này.
- Bảng ở kiểu `list` có lớp `caramos-ln-list`.
- Đổi thuộc tính thì bảng đang mở đóng ngay và dựng lại; bảng đang đóng thì dựng lại ngay (`src/launcher/ln-follow.c`).
  Đổi `place` hay `opacity` thì không cần dựng lại.

### Kiểu chọn, viền, phông và chữ trên nút Start (`launcher-2`)

Từ bản 2.12.0. `launcher.css` nạp ở mức USER + 1, trên `gtk.css` của tài khoản. Ở GTK 3, mức ưu tiên thắng độ cụ thể
của selector, nên CSS của CaramOS Looks không đè được màu chọn, viền và phông của bảng. Vì vậy các lựa chọn này là thuộc
tính, cùng chỗ với `launcher-1` (mục 7 của `docs/building-blocks-gap.md` trong caramos-looks):

| Thuộc tính | Giá trị | Mặc định |
|---|---|---|
| `select` | `fill` (tô nền, như cũ); `outline`: ô, dòng hay nhóm đang chọn có nền trong suốt và đường 1 px màu `select-color` | `fill` |
| `border` | `hairline` (đường mảnh 1 px của bảng, như cũ); `none` (không đường, vẫn giữ 1 px trong suốt nên bảng không đổi cỡ); `accent` (đường 1 px màu `select-color`) | `hairline` |
| `select-color` | `#rrggbb`; rỗng hay sai dạng: màu chọn của theme GTK (`@theme_selected_bg_color`, màu nhấn) | rỗng |
| `font` | tên họ phông, ví dụ `Noto Sans Mono`; rỗng: phông của hệ thống. Tên có `"`, `\`, `{`, `}`, `;` hay dài từ 64 byte thì bỏ qua | rỗng |
| `button-style` | `icon` (chỉ biểu tượng, như cũ), `text` (chỉ chữ), `icon-text` (biểu tượng rồi chữ) | `icon` |
| `button-title` | chữ trên nút Start, ví dụ "Bắt đầu", "Ứng dụng" | rỗng |
| `button-hidden` (`start-hidden-1`) | `true`: không có nút Start trên thanh, plugin vẫn ở đó nên phím Super (`caramos-launcher`) vẫn mở bảng, đặt theo thanh | `false` |

- Bốn thuộc tính đầu làm thành một bảng CSS riêng (`ln_settings_css` trong `src/launcher/ln-settings.c`), nạp cho
  màn hình ở USER + 2, trên `launcher.css`. Thuộc tính nào ở mặc định thì không có luật nào, nên khi không đặt gì bảng
  giống hệt bản trước. Đường của `outline` vẽ bên trong ô (`box-shadow: inset`), nên ô không đổi cỡ.
- Đổi bốn thuộc tính này thì bảng đang mở đóng lại, không dựng lại các ô.
- `text` và `icon-text` cần `button-title`; tiêu đề rỗng thì nút chỉ có biểu tượng. Chữ là nhãn tên và lớp
  `caramos-launcher-label`, cách hai bên 6 px trong mảng tròn của nút. CaramOS Looks chọn phông và màu cho nó bằng CSS
  (`#caramos-launcher-button .caramos-launcher-label`). Nút có chữ thì rộng theo chữ, cao như cũ.

### Kiểu menu Cinnamon (`launcher-3`)

Từ bản 2.16.0. Kiểu "Menu CaramOS" của CaramOS Looks trên Xfce dùng bảng này với `groups` = `sidebar`, `view` = `grid`,
`columns` = 4, giống Cinnamenu của Cinnamon. Ba thuộc tính mới, cùng chỗ với `launcher-1`. Không đặt thì bảng như cũ:

| Thuộc tính | Giá trị | Mặc định |
|---|---|---|
| `group-icons` | bool: biểu tượng của nhóm (lấy từ tệp `.directory` của nó) đứng trước tên nhóm trong cột nhóm | `false` |
| `start-group` | `recent` (như cũ: cột mở ở "Mở gần đây", lần sau mở ở nhóm chọn lần trước); `all`: thêm "Tất cả ứng dụng" ở đầu cột, mỗi lần mở bảng đều mở ở nhóm này | `recent` |
| `power-buttons` | bool: một hàng Tắt máy, Đăng xuất, Khóa ở dưới cùng bảng | `false` |

- Chỉ có tác dụng với `groups` = `sidebar`, trừ `power-buttons` (có ở mọi kiểu).
- Biểu tượng nhóm 20 px (`caramos-ln-group-icon`, trong `caramos-ln-group-box`). "Tất cả ứng dụng" dùng
  `applications-other`, "Mở gần đây" dùng `document-open-recent`. Theme thiếu biểu tượng nào thì dùng `folder`.
- "Tất cả ứng dụng" là mọi ứng dụng theo tên, kể cả các hộp cài đặt.
- Các nút làm như Whisker: Khóa chạy `xflock4` ngay. Tắt máy (`xfce4-session-logout --halt`) và Đăng xuất
  (`xfce4-session-logout --logout`) hỏi lại ngay trong hàng đó, như Cinnamon hỏi lại trước khi tắt máy: "Tắt máy bây
  giờ?" kèm hai nút Hủy và Tắt máy. Esc hay Hủy thì thôi. Bảng đóng trước khi lệnh chạy.
- CSS: `caramos-ln-power` (hàng, có đường kẻ `caramos-ln-power-line` ở trên), `caramos-ln-power-button`,
  `caramos-ln-power-yes` (nút xác nhận, tô như ô đang chọn), `caramos-ln-power-question`.

### Launchpad (`launchpad-1`)

Từ bản 2.15.0. Kiểu Launchpad của CaramOS Looks trên Cinnamon (`look/launchpad.js`) nay có trên Xfce: bấm nút Start thì
một lưới ứng dụng phủ cả màn hình hiện ra, thay cho bảng nổi (`src/launcher/ln-pad.c`). Thuộc tính cũng nằm dưới plugin
của nút Start:

| Thuộc tính | Giá trị | Mặc định |
|---|---|---|
| `layout` | `panel` (bảng nổi, như cũ), `launchpad` | `panel` |
| `pad-columns` | 5–9 | 7 |
| `pad-rows` | 3–6 | 5 |
| `pad-background` | đường dẫn tuyệt đối tới ảnh nền đã làm mờ và làm tối sẵn (CaramOS Looks ghi, và ghi lại khi đổi hình nền) | rỗng |

`groups` = `flat` thì Launchpad xếp mọi ứng dụng theo tên, trừ các hộp cài đặt: chúng nằm trong Cài đặt hệ thống và
vẫn tìm được, như Launchpad của Cinnamon để các trang cài đặt trong System Settings. Giá trị khác thì các nhóm của menu
là thư mục, nhóm CaramOS đứng đầu, như Cinnamon.

- Nền: ảnh `pad-background`, vẽ đúng như ảnh, phủ kín màn hình. Không có ảnh này thì dùng bản mờ của hình nền xfdesktop
  (`blur/<tên>` trong bộ `caramos-wallpapers`, hay `<tên>-blur.jpg` cạnh ảnh), phủ thêm lớp tối 30–55 % tùy độ sáng như
  `launchpad.js`. Không có cả hai thì nền là màu tối trơn. Plugin không tự làm mờ ảnh.
- Nhẹ cho máy không có card đồ họa: ảnh thu một lần theo cỡ màn hình vào một surface của X server, giữ cho các lần mở
  sau. Khi mở có hiệu ứng hiện dần 150 ms, khi đóng mờ dần 100 ms, bằng độ trong suốt cửa sổ của compositor, không phóng
  to thu nhỏ khung hình nào. Không có compositor hay tắt hiệu ứng thì không có hiệu ứng. Lưới các nhóm dựng sẵn và giữ
  giữa các lần mở. `CARAMOS_LN_TIMING=1` in ra số ms từ lúc bấm tới khung hình đầu.
- Ô tìm kiếm ở giữa phía trên, tìm trong mọi ứng dụng, chọn sẵn kết quả đầu (Enter để mở). Gõ tiếng Việt bằng Lotus
  tìm ngay khi đang gõ.
- Thư mục mở ngay trong lưới, tên thư mục ở trên.
- Trang: chấm ở dưới (bấm được), lăn chuột (mỗi 350 ms một trang), Page Up/Page Down. Mũi tên chọn ứng dụng, sang
  trang khi cần.
- Esc xóa ô tìm, rồi ra khỏi thư mục, rồi đóng. Bấm vào chỗ trống: trong thư mục thì quay ra, ngoài thì đóng.
- Ứng dụng mở từ Launchpad cũng vào "Mở gần đây" của bảng nổi.
- CSS ở `data/launcher.css`, dưới `.caramos-ln-window.caramos-lp`, màu như `style.css` của module launchpad: chữ trắng
  trên nền tối, sáng hay tối đều vậy.

### Start kiểu Windows 11 (`launcher-5`)

Từ bản 2.20.0. `layout = win11`: nút Start mở menu Windows 11 của CaramOS Looks ("Start kiểu Windows 11"), vẽ như
`winstart.js` trên Cinnamon (`src/launcher/ln-winstart.c`), không phải bảng ứng dụng.

| Thuộc tính | Kiểu | Giá trị | Mặc định |
|---|---|---|---|
| `pin-rows` | uint | 1–3: số hàng "Đã ghim", 6 ứng dụng một hàng | `3` |
| `recommended` | uint | 0, 2, 4, 6: số tệp ở "Đề xuất"; 0 thì không có mục này | `6` |
| `pins` | string | mã `.desktop` cách nhau dấu phẩy; mỗi mục có thể kèm mã thay thế sau `\|`, ghim mã đầu tiên có trên máy | ghim của `winstart.js` |

- Thẻ rộng 640 px giữa màn hình, cách thanh 12 px, cao `min(720, cao màn hình − thanh − 24)`, thấp hơn khi bớt hàng
  ghim hay "Đề xuất". Có compositor: bóng, trượt lên 240 ms khi mở, 150 ms khi đóng. Không có: thẻ vuông góc theo
  shape, không hiệu ứng.
- Ô tìm trên cùng. "Đã ghim" (ô 96 x 86, tên xuống hai dòng) với "Tất cả >": mọi ứng dụng theo nhóm. "Đề xuất": tệp
  mở gần đây hai cột, kèm lúc mở, "Thêm >" cho cả danh sách. Gõ để tìm: ứng dụng, gợi ý của App Center, cài đặt, tệp.
- Chân menu: ảnh (`~/.face`) và tên người dùng, menu đổi cài đặt tài khoản (`mugshot`), khoá (`xflock4`), đăng xuất.
  Nút nguồn: ngủ, tắt máy, khởi động lại (`xfce4-session-logout`).
- Esc: đóng menu nhỏ, xoá ô tìm, về trang đầu, rồi đóng. Mũi tên đi qua ô ghim (6 một hàng) và các dòng, Enter mở.
- CSS: cỡ ở `data/winstart.css` (USER + 1, không có màu), màu ở `data/winstart-colors.css` (FALLBACK). CaramOS Looks
  ghi màu của kiểu vào `gtk.css` (`start-menu/win11/xfce.css`).

### "Đã ghim" trong bảng ứng dụng (`launcher-6`)

Từ bản 2.20.0. Có `pins` (cú pháp như trên) thì bảng nổi có mục "Đã ghim": hai hàng ứng dụng ở trên các nhóm, đúng thứ
tự ghim, bỏ qua ứng dụng máy không có. Với `groups = sidebar`, mục này đứng đầu cột nhóm, có đủ ứng dụng ghim, và là mục
mỗi lần mở bảng hiện ra. Không có `pins` thì bảng như trước. Bảng
có mục này cho chuột phải vào ứng dụng (hay phím Menu) để "Bỏ ghim" hoặc "Ghim lên đầu menu"; danh sách của người
dùng nằm ở `~/.config/caramos/menu-pins`, mỗi dòng một mã, dùng chung với bản Cinnamon. Mọi kiểu bảng nổi cao vừa trang
đầu của nó, từ 320 px tới cỡ của `size`; tìm, mở thư mục hay chọn nhóm khác thì cuộn trong đó.

### Chuột phải vào ứng dụng và nút nguồn

Từ bản 2.22.0, giống `launcher.js` của CaramOS Looks trên Cinnamon.

- Chuột phải vào ứng dụng (hay phím Menu): "Ghim lên đầu menu" hoặc "Bỏ ghim" khi bảng có `pins`; "Đưa ra màn hình
  nền" khi ứng dụng chưa có biểu tượng ở đó (`src/launcher/ln-desktop.c`: chép tệp .desktop, cho quyền chạy, ghi dấu
  tin cậy để Xfce không hỏi lại); "Gỡ cài đặt" khi máy có `mint-remove-application`. Menu nằm trọn trong bảng, cách
  mép 8 px.
- Từ bản 2.23.0, Launchpad và Start kiểu Windows 11 cũng có menu này, với "Đưa ra màn hình nền" và "Gỡ cài đặt", như
  `winstart.js` và `launchpad.js`. Thư mục, tệp và gợi ý của App Center thì không có. Bấm chỗ khác hay Esc chỉ đóng
  menu nhỏ. Đang mở menu thì tệp vừa tìm thấy chờ tới khi đóng mới hiện, để không dời ứng dụng dưới menu.
- Nút nguồn ở cuối ô tìm: Ngủ, Khởi động lại, Tắt máy, Đăng xuất. Ba mục sau hỏi lại trước khi làm. Không có nút này
  khi bảng đã có hàng nút nguồn (`power-buttons`) hay dùng khung vuông (`frame = square`).

### Tìm tệp trong thư mục nhà

Từ bản 2.20.0, ô tìm của mọi kiểu (bảng ứng dụng, Launchpad, Start kiểu Windows 11) tìm cả tệp và thư mục trong thư mục
nhà, như `homesearch.js` của CaramOS Looks trên Cinnamon (`src/launcher/ln-files.c`). Ứng dụng vẫn hiện ngay; gõ từ 2
chữ và dừng tay 250 ms thì bảng mới đọc thư mục, bằng lệnh bất đồng bộ của Gio, nên không phím nào phải chờ. Gõ tiếp
hay đóng bảng thì lần đọc cũ dừng. Bỏ qua tệp ẩn, tệp sao lưu, `node_modules`, `__pycache__`, `snap`, `site-packages`
và ổ gắn vào trong thư mục nhà; sâu nhất 6 thư mục, đọc nhiều nhất 4000 thư mục, giữ 200 tệp, hiện 6: tên bắt đầu bằng
chữ gõ đứng trước, rồi tệp sửa gần nhất. Bảng ứng dụng hiện chúng ở mục "Tệp" sau ứng dụng, Launchpad xếp sau ứng dụng,
Start kiểu Windows 11 gộp vào nhóm "Tệp" sau các tệp mở gần đây, mỗi tệp một lần.

### Khế động (`start-spin-1`)

Từ bản 2.20.0, `/plugins/plugin-<id>/button-spin` (bool, mặc định tắt) cho quả khế trên nút Start xoay như "Khế động"
của CaramOS Looks trên Cinnamon:
- Khế xoay khi con trỏ đi vào nút, khi bấm nút và khi bảng ứng dụng mở (kể cả bằng phím Super).
- Mỗi lần xoay một phần năm vòng trong 300 ms. Giữa chừng khế to thêm 8 %.

Plugin tự vẽ khế xoay, không dùng CSS. Vì vậy khế vẫn xoay trên máy không có card đồ họa, nơi "Chuyển động: Tự động"
tắt hiệu ứng của GTK. Chỉ khi người dùng chọn "Chuyển động: Tắt" (`choice` là `off` trong
`~/.config/caramos/look/motion.json`) thì khế đứng yên.

### Bật, tắt

Lệnh `caramos-launcher` (cài vào `/usr/bin`):

```bash
caramos-launcher                 # mở/đóng bảng; không có bảng trên thanh tác vụ thì mở Whisker
caramos-launcher --use launcher  # nút Start thành bảng ứng dụng (giao diện CaramOS)
caramos-launcher --use whisker   # nút Start thành Whisker như cũ
caramos-launcher --status        # in "launcher" hoặc "whisker"
```

`--use` đổi kiểu plugin của nút Start (`/plugins/plugin-N` trong kênh `xfce4-panel`, giữ nguyên số và các thiết lập
như `button-icon`) lúc thanh tác vụ đang tắt, rồi mở lại thanh tác vụ nếu trước đó nó đang chạy. Phím `<Alt>F1`
(`xfce4-keyboard-shortcuts`) được trỏ sang lệnh tương ứng nếu nó đang chạy một trong hai lệnh. Whisker vẫn cài sẵn.

Bản dịch của bảng nằm trong gói này (`po/`, domain `caramos-launcher`), xem `po/README.md`.

## Control Center viết bằng C

Từ bản 2.0.0, Control Center viết bằng C và GTK 3 (`src/control-center/`, dựng thành `libcaramos-control-center.so`),
chạy ngay trong thanh tác vụ (`X-XFCE-Internal=true`): không còn ô XEmbed, không còn tiến trình Python riêng, và
không còn bước "chạy lại sau 3 giây". Thanh tác vụ có lỗi và tắt thì xfce4-session tự mở lại nó.

Mã không được chặn vòng lặp chính của thanh tác vụ: không gọi D-Bus đồng bộ, không `g_spawn_sync`, không vòng lặp
libpulse chặn, không `nm_client_new` (dùng `nm_client_new_async`).

Bản Python trong `caramos-ota` (`packages/caramos-ota/usr/share/caramos-ota/xfce/control-center/`) vẫn còn đó làm
mẫu đối chiếu, nhưng plugin 2.0.0 không chạy nó. Gói này vẫn phụ thuộc `caramos-ota` vì dùng chung:

- bản dịch (`po/caramos-control-center`, domain `caramos-control-center`);
- thiết lập màu nhấn (schema `net.vietnamlinuxfamily.caramos.control-center`);
- chương trình phụ nó chạy (`caramos-volume`, bộ chọn màu nhấn).

Giữ nguyên tên D-Bus `net.vietnamlinuxfamily.caramos.ControlCenter`, giao diện `org.gtk.Actions` với hai action `osd`
(tham số `output` hoặc `input`) và `toggle`.

### Khi dùng một giao diện của CaramOS Looks

Từ bản 2.2.0, Control Center đọc `~/.config/caramos/look/active.json` (`src/control-center/cc-look.c`) và theo dõi tệp
này. Chỉ tính là đang dùng giao diện khi có `/usr/share/caramos-ota/customize/engine.py` và `restore` không phải
`true`. Giao diện CaramOS cổ điển có `restore: true`, nên khi đó mọi thứ giữ như cũ.

- Ô Chế độ tối lấy `variant` của giao diện. Bấm vào thì chạy
  `python3 -I /usr/share/caramos-ota/customize/engine.py variant dark|light` trong phiên riêng, và ô chờ tới khi lệnh
  xong. Control Center không tự ghi theme, icon, theme cửa sổ hay hình nền.
- "Theo chủ đề" của màu nhấn lấy `accent` trong `modules/control-center/<use>/module.json` của giao diện.
- `control-center.use = "quick"` (Cài đặt nhanh của giao diện CaramOS mới): ô bật tắt lên đầu, rồi các thanh trượt, ổ
  USB, ngày và ngày âm ở cuối; bảng cách mép màn hình và thanh tác vụ 8 px.
- `clock.format = "date-lunar"`: đồng hồ hiện "16/12  8/11 âm", ngày âm nhạt hơn; mùng 1 và rằm màu cam (cả trong
  lịch tháng). Giờ chuyển sang đầu nút trạng thái.

Không có trình quản lý cửa sổ ghép hình (compositor) thì cửa sổ của Control Center có class `caramos-cc-solid`, để
style của giao diện tô nền đặc cho bảng. Hình cửa sổ cũng được cắt theo góc bo của bảng, nên không còn góc vuông màu
đen.

### Nút trạng thái theo CaramOS Looks (`status-1`)

Từ bản 2.3.0, nút trạng thái nhận các thiết lập CaramOS Looks ghi vào xfconf, kênh `xfce4-panel`,
`/plugins/plugin-<id>/<tên>` (đặc tả: `docs/xfce-plugin-spec-status.md` của caramos-looks). Mỗi thiết lập là một thuộc
tính GObject của `CcIndicator`, nối bằng `xfconf_g_property_bind` (`src/control-center/cc-status.c`,
`cc-indicator.c`). Nút đổi ngay khi giá trị đổi, không phải chạy lại thanh tác vụ.

- Thiếu thuộc tính, hay giá trị lạ (chữ sai, số ngoài 10–40): dùng mặc định, là nút như bản 2.2.0. Plugin không ghi
  ngược vào xfconf, nên giá trị lạ vẫn nằm nguyên đó.
- Gỡ một thuộc tính (`xfconf-query -r`) thì thiết lập đó về mặc định ngay.
- `show-network`, `show-volume` (bool); `show-bluetooth` (`never`, `on`, `connected`); `show-vpn`, `show-mic`
  (`active`, `never`); `volume-percent` (bool); `battery-percent` (`always`, `low`, `never`, `only`);
  `battery-charging` (`icon`, `green`, `bolt`, `green_bolt`); `battery-low` (`none`, `orange`, `red`);
  `battery-low-at` (uint, ghi `int` cũng được); `notify-count` (`none`, `number`, `pill`, `bell`); `notify-summary`
  (bool).
- `notify-count` mặc định là `none` (không đếm), khác đặc tả (`number`), để máy chưa từng mở CaramOS Looks thấy nút
  y như cũ. CaramOS Looks ghi `number` khi muốn hiện số.
- Plugin chỉ gắn class (`caramos-cc-panel-volume`, `caramos-cc-battery-charging/low/critical`,
  `caramos-cc-notify-count`, `caramos-cc-notify-pill`, `caramos-cc-notify-summary`), không tô màu.
- Số thông báo chưa đọc hỏi `xfce4-notifyd` qua D-Bus (`org.xfce.Notifyd.Log`: `List`, `MarkAllRead` và các tín hiệu
  `RowAdded`...), không đọc thẳng `log.sqlite`. Chỉ hỏi khi `notify-count` khác `none` hoặc `notify-summary` bật.
  `xfce4-notifyd` chỉ ghi nhật ký khi `/notification-log` của kênh `xfce4-notifyd` bật (`/log-level` là `always`).
- Chuông của số thông báo là `notifications-symbolic`, cặp với chuông gạch chéo của "Không làm phiền"
  (`notifications-disabled-symbolic`); theme không có thì dùng tên trong đặc tả,
  `preferences-system-notifications-symbolic`. Khi "Không làm phiền" bật, chuông gạch chéo đứng thay chuông, số vẫn
  hiện sau nó.
- Mở bảng Control Center là đã đọc hết thông báo (`MarkAllRead`), khi nút đang đếm: bảng chưa có danh sách thông báo.
  Cửa sổ nổi (`notify-summary`) là một thẻ nhỏ như bảng, không giữ chuột và bàn phím; bấm vào thì mở bảng.
- Tệp `/usr/share/xfce4-caramos-plugin/features` liệt kê các tính năng (`status-1`, `clock-1`, `launcher-1`, `appname-1`, `clock-2`, `status-2`, `launcher-sidebar-fix`, `cc-tiles`, `today-1`, `launcher-2`, `today-2`, `workspaces-1`, `launchpad-1`, `launcher-3`, `css-fallback`, `appname-2`, `cc-clock-bold`, `cc-date-css`, `start-hidden-1`...), để CaramOS Looks biết bản này
  nhận được gì.

### Nút trạng thái thành nhiều viên (`status-2`)

Từ bản 2.8.0 có thêm thiết lập `chunks` (chữ), cùng chỗ với các thiết lập `status-1`
(`/plugins/plugin-<id>/chunks`). Nó là `right_split` của CaramOS Looks (`docs/building-blocks-gap.md`, mục 3.2).

- `one` (mặc định, thiếu hay chữ lạ cũng vậy): một nút như trước, không thêm class nào.
- `groups`: bốn viên, theo thứ tự `caramos-cc-chunk-time` (giờ, khi nút có giờ), `caramos-cc-chunk-notify` (chuông
  "Không làm phiền", số thông báo, "N thông báo mới"), `caramos-cc-chunk-status` (USB, mạng, VPN, Bluetooth, micro,
  âm lượng), `caramos-cc-chunk-battery` (pin). Viên không có gì để hiện thì ẩn hẳn.
- `each`: mỗi phần một viên: `caramos-cc-chunk-time`, `-quiet`, `-notify`, `-notify-pill`, `-usb`, `-network`, `-vpn`,
  `-bluetooth`, `-mic`, `-volume`, `-battery`.
- Viên nào cũng có class `caramos-cc-chunk`. Viên đang có chuột trỏ vào có thêm `caramos-cc-chunk-hover`: GTK chỉ biết
  chuột ở trên cả nút, nên plugin tự gắn class này.
- Nút có class `caramos-cc-chunks-groups` hay `caramos-cc-chunks-each`, và `data/style.css` bỏ nền, viền, bóng của
  nút (và của hộp trong nút): CaramOS Looks tô từng viên. Plugin không tô viên nào.
- Vẫn là một nút: bấm viên nào cũng mở cùng bảng Control Center, lăn chuột trên viên nào cũng đổi âm lượng. Các
  phần bên trong giữ nguyên widget và class của `status-1` (`caramos-cc-battery-charging`...), nên CSS cũ vẫn đúng.

Cũng từ 2.8.0, `status-time` (chữ, cùng chỗ) quyết định giờ trong nút trạng thái (nhãn `caramos-cc-panel-time`):

- `auto` (mặc định, thiếu hay chữ lạ cũng vậy): như trước. Giờ hiện khi giao diện là kiểu viên ngày (`date-lunar`) và
  trên thanh không có `caramos-clock`.
- `keep`: luôn hiện, kể cả khi có `caramos-clock` và dù giao diện là gì. Đây là cách đồng hồ giữa thanh của Cinnamon:
  giữa thanh là ngày và ngày âm, giờ nằm ở viên trạng thái.
- `hide`: không bao giờ hiện.

### Chọn ô của Control Center (`cc-tiles`)

Từ bản 2.10.0, `/plugins/plugin-<id>/tiles` (mảng chữ, cùng chỗ với các thiết lập `status-1`) quyết định ô nào hiện
trong bảng Control Center. Đây là khối "chọn ô" của CaramOS Looks (`tiles`, `docs/building-blocks-gap.md` mục 8).
Các tên ô dùng chung với bản chép Control Center của Cinnamon.

- Tên ô, theo thứ tự cố định: `wired`, `wifi`, `vpn`, `bluetooth`, `dark`, `night-light`, `power-mode`, `accent`,
  `dnd`, `taskbar`.
- Mảng chỉ lọc ô, không đổi thứ tự. Các ô được chọn xếp hai ô một hàng, từ hàng đầu, không để chỗ trống. Ô lẻ cuối cùng
  vẫn rộng nửa hàng.
- Tên lạ bị bỏ qua.
- Thiếu thuộc tính, hay thuộc tính không phải chữ hay mảng chữ: hiện cả mười ô, như trước.
- Một chữ đứng riêng tính như mảng một phần tử. `xfconf-query` không ghi được mảng rỗng, nên muốn ẩn hết ô thì ghi
  một chữ rỗng (`-t string -s ""`): bảng không còn ô nào, các thanh trượt vẫn ở đó.
- Đổi danh sách thì bảng đổi ngay. Thẻ nhỏ đang mở dưới một hàng ô thì đóng lại, vì hàng có thể đã dời chỗ.

### Kính kiểu macOS (`cc-tahoe`)

Từ bản 2.20.0, khi CaramOS Looks chọn Control Center "Kính kiểu macOS" (`control-center` là `tahoe` trong
`active.json`), bảng xếp như bản chép Tahoe của Cinnamon:

- Mỗi ô có một huy hiệu tròn đứng trước chữ. Bấm huy hiệu thì bật hay tắt ô. Bấm chữ thì mở phần chi tiết; ô không có
  chi tiết thì bấm chữ cũng bật hay tắt. Mũi tên của ô tách đôi ẩn đi.
- Mỗi loại thanh trượt là một khối có tên ở trên ("Âm thanh", "Mic", "Màn hình"). Sau thanh trượt là icon, không có
  số.
- Các nút tròn nằm cuối bảng, ở giữa, không có viên pin.

Bảng có lớp `.caramos-cc-tahoe`. Kính do `gtk.css` của kiểu đó trong CaramOS Looks vẽ. Plugin chỉ xếp chỗ, không tô
màu.

### Đồng hồ theo CaramOS Looks (`clock-1`)

Từ bản 2.4.0, đồng hồ của plugin nhận ba thiết lập, cùng chỗ và cùng cách như nút trạng thái
(`src/control-center/cc-settings.c`; đặc tả: `docs/xfce-plugin-spec-clock.md` của caramos-looks):

- `clock-format` (string): chuỗi của `g_date_time_format`, tối đa 40 ký tự; bỏ ký tự xuống dòng. Rỗng, dài quá hay
  sai: chữ như hôm nay (`cc_time_label`).
- `clock-lunar` (`none`, `short`, `long`): ngày âm ở nhãn riêng sau giờ, lớp `caramos-cc-clock-lunar`, thêm
  `caramos-cc-clock-lunar-mark` vào mùng 1 và rằm. `short` là "8/11 âm", `long` là "mùng 8 tháng 11"; ngôn ngữ khác
  là "8/11" và "day 8 of month 11".
- `clock-seconds` (bool): đồng hồ chạy theo giây, tính theo đầu giây. Nút trạng thái vẫn chỉ đổi mỗi phút.
- Có `clock-format` hoặc `clock-lunar` thì hai thiết lập này làm chữ của đồng hồ, kể cả khi giao diện đang dùng ô ngày
  (`clock.format = "date-lunar"` của bản 2.2.0). Giờ trong nút trạng thái vẫn theo giao diện như cũ.
- Giờ (`caramos-cc-clock-label`) và ngày âm nằm sát nhau. Khi có ngày âm, nút đồng hồ thêm lớp
  `caramos-cc-clock-has-lunar`, để CSS nối hai ô thành một ô (bỏ bo góc ở chỗ nối).
- Đổi `clock-format` thì nút đổi rộng ngay, không giữ bề rộng cũ (máy ảo 1366x768: chữ mặc định của giao diện cũ
  187 px, `%a %-d thg %-m %H:%M` 138–141 px).
- `clock-bold` (bool, mặc định `true`, từ bản 2.19.0, cờ `cc-clock-bold`): giờ đậm như hôm nay, bằng lớp
  `caramos-cc-clock-bold` trên nút đồng hồ và một luật ở mức ứng dụng (`style.css`). `false` thì bỏ lớp đó, độ đậm do
  theme và CSS của CaramOS Looks quyết định (như Cinnamon: giờ không đậm). Xóa thuộc tính thì về đậm. Chỉ đồng hồ
  của Control Center cần thuộc tính này: `caramos-clock` đứng riêng đậm ở FALLBACK, CSS của Looks đổi được.
- Ô ngày của giao diện CaramOS mới (`clock.format = "date-lunar"`, chữ "16/12  8/11 âm"): nhãn có thêm lớp
  `caramos-cc-date` (từ bản 2.20.0, cờ `cc-date-css`). Luật đậm ở mức ứng dụng bỏ qua nhãn này, nên độ đậm của ngày
  chỉ là mặc định ở FALLBACK (`panel.css`, đậm): theme và CSS của CaramOS Looks quyết định, ví dụ
  `#clock-button .caramos-cc-date { font-weight: normal; }` để giống ô ngày của Cinnamon. Phần ngày âm vẫn không đậm
  (markup). `clock-bold` không đổi gì ở ô ngày. Đồng hồ cổ điển không có lớp này, vẫn y như cũ.
- Plugin không tô màu: CaramOS Looks dùng CSS trên `#clock-button label`. Phông của giờ (Be Vietnam Pro, đậm, 10pt)
  của đồng hồ trong Control Center ở mức ứng dụng (`style.css`, CaramOS cổ điển); của `caramos-clock` đứng riêng thì ở
  FALLBACK (`data/panel.css`), Looks đổi được, và Looks phải tự đặt `font-weight: bold` nếu muốn giờ đậm dưới theme
  làm từ Mint-Y.

### Đồng hồ đứng riêng (`caramos-clock`, `clock-2`)

Từ bản 2.7.0. Đây là đồng hồ của Control Center tách thành một plugin riêng (`src/control-center/cc-clockitem.c`),
để CaramOS Looks đặt nó ở giữa thanh thay cho đồng hồ của Xfce (không có ngày âm). Plugin nằm trong thư viện của
Control Center: `caramos-clock.desktop` trỏ tới module `caramos-control-center`, và `cc-plugin.c` dựng đồng hồ khi
tên plugin là `caramos-clock`.

- Nút giống hệt đồng hồ của Control Center: tên `clock-button` trong hộp tên `caramos-clock`, nhãn giờ
  `caramos-cc-clock-label`, nhãn ngày âm `caramos-cc-clock-lunar` (thêm `caramos-cc-clock-lunar-mark` vào mùng 1 và
  rằm), lớp `caramos-cc-clock-has-lunar` khi có ngày âm. Bấm vào mở lịch có ngày âm, nút giữ trạng thái `:checked` khi
  lịch mở. Chuột phải làm như chuột trái, Ctrl+chuột phải mở menu của plugin.
- Thiết lập dưới `/plugins/plugin-<id>/` của chính plugin này: `clock-format`, `clock-lunar`, `clock-seconds`, như
  `clock-1`. Không có thiết lập thì là giờ như đồng hồ mặc định, không phải ô ngày của giao diện CaramOS.
- Khi thanh có một `caramos-clock`, Control Center ẩn đồng hồ của nó và giờ trong nút trạng thái
  (`cc-panelclock.c`); gỡ plugin thì hai thứ đó hiện lại ngay.
- Không đặt `caramos-clock` thì không có gì đổi.
- Nút ở nửa trên màn hình (thanh trên) thì lịch và bảng của Control Center mở xuống dưới nút
  (`cc_card_popup_top`); lịch đang mở thì đồng hồ không có tooltip.

### Hôm nay (`caramos-today`, `today-1`)

Từ bản 2.11.0. Đây là ô "Hôm nay" ở đầu thanh kiểu Windows, theo đặc tả `docs/xfce-plugin-spec-today.md` của
caramos-looks và giống applet `caramos-today@caramos` trên Cinnamon. Như `caramos-clock`, plugin nằm trong thư viện
của Control Center (`caramos-today.desktop`, `src/control-center/cc-today.c`). Plugin không cố định id: CaramOS Looks
tự chọn id khi thêm nó vào thanh.

- Nút `#caramos-today` (lớp `caramos-cc-today`; từ bản 2.17.0 là nút `caramos-today-button` trong CSS, không phải
  `button`) có:
  - hình trăng `#caramos-today-moon`, 22 px (`min-width`, `min-height` trong `data/panel.css`, Looks đổi được), vẽ
    bằng cairo theo ngày âm, màu cố định như applet Cinnamon;
  - cách 9 px là hai dòng: `#caramos-today-day` ("Thứ Tư, 16/12", 9pt) và `#caramos-today-lunar` ("8/11 âm lịch",
    "Mùng 1 tháng Giêng", "Rằm tháng Chạp", 8.5pt).
  - Phiên tiếng Việt viết tiếng Việt, ngôn ngữ khác viết tiếng Anh ("Wednesday, 16 Dec", "Lunar month 11, day 8").
  - Plugin không tô màu chữ: CaramOS Looks đặt màu bằng CSS.
- Trỏ chuột vào thì hiện ngày âm đầy đủ. Bấm vào thì mở lịch có ngày âm neo vào nút, bấm lần nữa thì đóng. Lịch đang mở
  thì nút ở trạng thái `:checked`. Khi trỏ chuột và khi lịch mở, nút có một mảng tròn nhạt như nút Start
  (`data/panel.css`, ở FALLBACK); CaramOS Looks đổi được nền, cỡ chữ, độ đậm và cỡ hình trăng bằng CSS.
- Thiết lập dưới `/plugins/plugin-<id>/` của chính plugin này:

  | Thuộc tính | Kiểu | Giá trị | Mặc định |
  |---|---|---|---|
  | `lunar` | bool | hiện dòng ngày âm (hình trăng luôn còn) | `true` |
  | `weekday` | string | `full` ("Thứ Tư"), `short` ("T4"); giá trị lạ là `full` | `full` |
  | `moon` | bool | hiện hình trăng (`today-2`, từ bản 2.13.0); `false` thì chỉ còn chữ | `true` |

  Đổi thì ô đổi ngay, vẫn là các widget cũ. Gỡ thuộc tính thì về mặc định.
- Ô kiểm ngày mỗi phút và ngay khi máy thức dậy (`PrepareForSleep`), chỉ vẽ lại khi ngày đổi.

## Tên ứng dụng trên thanh trên (`caramos-appname`, `appname-1`)

Từ bản 2.6.0 (đặc tả: `docs/xfce-plugin-spec-appname.md` của caramos-looks). Plugin chạy trong thanh tác vụ, theo dõi
cửa sổ đang dùng bằng `libwnck-3` (`src/appname/an-watch.c`), không hỏi định kỳ:

- Tên lấy từ tệp `.desktop` (`src/appname/an-name.c`): `WM_CLASS` trùng `StartupWMClass`, rồi trùng tên tệp
  (Thunar: `thunar.desktop`) hay phần cuối tên kiểu `org.xfce.mousepad`. Ứng dụng hiện trong menu được ưu tiên hơn
  ứng dụng ẩn (`NoDisplay`). Không tìm được thì dùng tên của wnck, rồi đến `WM_CLASS`. Không dùng tiêu đề cửa sổ.
- Màn hình nền, hay không có cửa sổ nào: "Màn hình nền". Thanh tác vụ, menu của nó (cửa sổ kiểu dock, menu) không đổi
  chữ.
- Cài hay gỡ ứng dụng thì đọc lại các tệp `.desktop` (`GAppInfoMonitor`).
- Tên dài quá 32 ký tự thì cắt bằng "…". Không có chữ khi trỏ chuột.
- Bấm chuột trái mở menu của plugin, như chuột phải.
- Thuộc tính `bold` (bool, mặc định `true`) dưới `/plugins/plugin-<id>/`: chữ đậm, lớp `caramos-appname-bold`. Đổi là
  có tác dụng ngay; xóa thuộc tính thì về chữ đậm.
- Tên widget `caramos-appname`, nhãn bên trong là `label`. Plugin chỉ đặt độ đậm khi `bold` = `true` (mức ứng dụng,
  vì theme làm từ Mint-Y làm mọi nhãn trên thanh thành chữ thường); với `bold` = `false`, màu, phông và độ đậm hoàn
  toàn do CSS của CaramOS Looks quyết định. `data/style.css` không có gì cho plugin này.
- Chữ "Màn hình nền" nằm trong `po/vi.po` của gói này (domain `caramos-launcher`), như chữ của launcher.

### Nút của cửa sổ (`appname-2`)

Từ bản 2.18.0. Cạnh tên có thể có các nút đóng, thu nhỏ, phóng to (hay khôi phục) cho cửa sổ đang dùng
(`src/appname/an-buttons.c`), làm bằng libwnck. CaramOS Looks dùng chúng với `titleless_maximize` của xfwm4 để bỏ thanh
tiêu đề khi cửa sổ phóng to, như macOS và Unity. Thuộc tính cùng chỗ với `bold`:

| Thuộc tính | Giá trị | Mặc định |
|---|---|---|
| `buttons` | `none` (chỉ có tên, như `appname-1`), `close` (nút đóng), `all` (đóng, thu nhỏ, phóng to hay khôi phục) | `none` |
| `buttons-side` | `left`: trước tên, nút đóng đứng đầu, như macOS; `right`: sau tên, nút đóng đứng cuối, như Windows | `left` |
| `buttons-when` | `maximised` (cũng nhận `maximized`): chỉ khi cửa sổ đang phóng to; `always`: với mọi cửa sổ | `maximised` |

- Màn hình nền, không có cửa sổ nào: không có nút. Thanh tác vụ hay menu của nó lấy focus thì các nút vẫn thuộc cửa sổ
  trước đó, như tên.
- Đóng là `wnck_window_close` (ứng dụng vẫn hỏi lưu nếu cần), thu nhỏ `wnck_window_minimize`, phóng to và khôi phục
  `wnck_window_maximize`/`unmaximize`. Nút phóng to đổi biểu tượng khi cửa sổ đã phóng to.
- Biểu tượng của theme: `window-close-symbolic`, `window-minimize-symbolic`, `window-maximize-symbolic`,
  `window-restore-symbolic`, 16 px. Trỏ chuột vào thì có chữ (Đóng, Thu nhỏ, Phóng to, Khôi phục).
- CSS: hộp `caramos-appname-buttons`, mỗi nút `caramos-appname-button.caramos-appname-btn` (là `GtkButton` nhưng không
  phải nút `button` trong CSS, để luật `button` của theme không chạm tới) và `caramos-appname-close`,
  `caramos-appname-min` hay `caramos-appname-max`. Plugin vẽ nút tròn, phẳng, nền mờ khi trỏ chuột, màu chữ của thanh,
  ở FALLBACK (`css-fallback`); riêng `padding` 2 px ở mức ứng dụng. CaramOS Looks tô màu được (đỏ, vàng, xanh của
  macOS) bằng `#caramos-appname .caramos-appname-close` v.v. trong `gtk.css` của theme.
- Không đặt `buttons` thì hộp nút bị ẩn, thanh giống hệt bản trước.

## Không gian làm việc (`caramos-workspaces`, `workspaces-1`)

Từ bản 2.14.0. Pager của Xfce xếp các nút rộng bằng nhau, nên chấm đang dùng không dài hơn được (mục 3.3 của
`docs/building-blocks-gap.md` trong caramos-looks). Mục này vẽ mỗi không gian một nút (`src/workspaces/ws-bar.c`) và
theo dõi các không gian bằng `libwnck-3` (`src/workspaces/ws-watch.c`), không hỏi định kỳ:

- Thuộc tính `style` (string) dưới `/plugins/plugin-<id>/`: `dots` (mặc định: chấm 8 px, chấm đang dùng dài 20 px),
  `numbers` (1, 2, 3... trong viên nhỏ), `names` (tên không gian của xfwm4, dài quá 16 ký tự thì cắt bằng "…"; tên
  trống thì là số). Giá trị lạ là `dots`. Đổi là có tác dụng ngay.
- Bấm một nút thì sang không gian đó; lăn chuột thì sang không gian trước hay sau, không quay vòng. Chuột phải mở menu
  của plugin.
- Chữ khi trỏ chuột là tên không gian; tên trống hay chỉ là số (CaramOS Looks từng đặt "1", "2"... cho pager) thì là
  "Không gian làm việc N".
- Widget cho CSS của CaramOS Looks:
  - `#caramos-workspaces`: cả mục, có lớp `caramos-ws-dots`, `caramos-ws-numbers` hay `caramos-ws-names`;
  - `caramos-ws-button.caramos-ws` (từ bản 2.17.0; trước đó `button.caramos-ws`): mỗi không gian một nút, cao bằng
    thanh; nút đang dùng có `:checked` và lớp
    `caramos-ws-active`; không gian chưa có cửa sổ có lớp `caramos-ws-empty` (cửa sổ ở mọi không gian, màn hình
    nền và thanh tác vụ không tính), để làm mờ (`workspace_empty`);
  - `label.caramos-ws-mark` trong nút: chấm (nhãn trống), hay viên số, viên tên.
- CSS của plugin nằm trong `src/workspaces/ws-bar.c`, chỉ có selector bắt đầu bằng `#caramos-workspaces`. Từ bản 2.17.0
  nó ở FALLBACK (trước đó ở mức ứng dụng, nên `gtk.css` của CaramOS Looks không đè được, ví dụ viên đang dùng luôn màu
  chọn của theme). Nay mọi luật của Looks đè được: màu, cỡ chấm, nền viên, bo góc, cỡ chữ. Riêng `padding` của nút và
  của viên ở mức ứng dụng (xem "CSS: mặc định ở FALLBACK"). Luật `button` của theme không chạm tới nút. Chấm theo màu chữ của thanh
  (`currentColor`, 35 %, chấm đang dùng đậm); viên đang dùng của số và tên theo màu chọn của theme.
- Thanh dọc thì các nút xếp dọc.
- Chữ "Không gian làm việc N" nằm trong `po/vi.po` (domain `caramos-launcher`).

## Dùng

```bash
make deb      # dựng .deb trong container Ubuntu 24.04 (build/*.deb)
make source   # gói nguồn cho PPA
make upload-test  # HEAD lên PPA thử (kiểm tra, dựng, ký, gửi: tools/release/README.md)
make upload       # như trên, lên PPA chính, sau khi đã thử; hỏi gõ lại số phiên bản
```

Thư viện cần để dựng (đã ghi trong `debian/control`): `libgtk-3-dev libxfce4panel-2.0-dev libxfce4util-dev libxfconf-0-dev libnm-dev
libpulse-dev libxrandr-dev libjson-glib-dev libx11-dev libgarcon-1-dev libwnck-3-dev gettext`. Test cần thêm `xvfb xauth dbus dbus-x11 xfconf
python3`.

Chạy test (cần một màn hình; không có `DISPLAY` thì test màn hình tự bỏ qua; test cần pulseaudio cũng bỏ qua nếu
không cài):

```bash
make -C src check        # test đơn vị
make -C src check-asan   # như trên, với ASan/UBSan
```

`debian/rules` chạy `make check` khi dựng gói, kể cả trên Launchpad (không màn hình, không mạng).

Khi dựng ISO bản Xfce, `scripts/packages.sh` cài gói này sau các gói của CaramOS:

- có sẵn `build/*.deb` thì cài bản đó, để dựng thử trước khi đưa gói lên PPA;
- không có thì cài từ PPA.

Vì vậy, khi phát hành bản đầu tiên có Xfce, phải đưa gói lên PPA trước khi gắn tag (cùng lúc với
`xfce4-docklike-plugin`).

## Cấu hình liên quan

- Vị trí trên thanh tác vụ: `xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml` (plugin-5) trong
  `/usr/share/caramos/xfce/`, thư mục mặc định Xfce của gói `caramos-settings-xfce` (trong repo:
  `packages/caramos-desktop/payload/caramos-settings-xfce/usr/share/caramos/xfce/`). Máy cài từ ISO 1.x còn các tệp cũ
  cùng cấu trúc ở `/etc/xdg/caramos-xfce/`.
  `caramos-launcher --use` khởi động lại thanh tác vụ với cả hai thư mục ở đầu `XDG_CONFIG_DIRS`: `/etc/xdg/caramos-xfce`,
  rồi `/usr/share/caramos/xfce`, rồi phần còn lại (mỗi thư mục chỉ khi nó có).
- Hình dáng nút trong đảo phải: `#caramos-cc-indicator` trong
  `packages/caramos-ota/usr/share/caramos-ota/xfce/panel-islands.css`.
- Phím âm lượng chạy `caramos-volume` (đổi âm lượng bằng `wpctl`, rồi nhờ Control Center hiện mức âm lượng):
  `xfce4-keyboard-shortcuts.xml` cùng thư mục với `xfce4-panel.xml`.
- nm-applet vẫn chạy để hỏi mật khẩu Wi-Fi và VPN, nhưng ẩn biểu tượng, vì mạng đã hiện trên nút Control Center:
  `show-applet=false` trong phần `[org.gnome.nm-applet:XFCE]` của `packages/caramos-desktop/gschema/60-xfce.override`,
  gộp vào gschema override của `caramos-settings-common`.

Test: `tests/` của gói này (C), và `packages/caramos-ota/tests/test_xfce_panel_islands.py`.

## Góp ý & hỗ trợ (`caramos-feedback`, `feedback-1`)

Từ bản 2.20.0. Trước đó nút Góp ý & hỗ trợ trên Xfce là một launcher của xfce4-panel (`caramos-help-panel.desktop` của
caramos-ota). Nút launcher không bao giờ hẹp hơn một ô vuông bằng bề dày thanh, nên ở kiểu Windows nó rộng 48 px trong
khi ô của Cinnamon rộng 36 px; bấm vào thì mở thẳng cửa sổ Góp ý, còn Cinnamon mở menu. Chủ dự án (20/12): Xfce phải
giống Cinnamon cả hình lẫn cách dùng.

- Nút: dấu hỏi của theme (`dialog-question-symbolic`), 16 px như các icon của Control Center. Nút rộng bằng icon cộng
  CSS bao quanh (CaramOS Looks đặt theo từng kiểu), không bị ép thành ô vuông. Widget: `#caramos-feedback-<id>`, nút
  `#caramos-feedback-button` (là `button` trong CSS, có `:checked` khi menu đang mở).
- Thuộc tính `icon-size` (uint) dưới `/plugins/plugin-<id>/`: cỡ icon trên thanh, mặc định 16, trong khoảng 8–64.
  CaramOS Looks ghi cỡ icon của Cinnamon cho thanh của từng kiểu (16 hay 18). Đổi là có tác dụng ngay.
- Menu (lớp `caramos-help-popup`): giống applet `caramos-help@caramos` của caramos-ota. Đầu menu là tiêu đề, rồi bốn
  việc: Nhờ giúp đỡ, Báo lỗi, Góp ý (`caramos-help --type os|bug|feedback`), Kiểm tra driver (`caramos-driver-check`).
  Sau đó tới tối đa 5 yêu cầu VNLF đã nhận, lấy từ `~/.local/state/caramos-help/requests.json`; bấm vào thì mở trang
  của yêu cầu. Còn nhiều hơn thì có dòng "Xem tất cả N yêu cầu" (`caramos-help --requests`).
- Chữ lấy từ catalog `caramos-ota`, giống applet. Cách đọc và cách gọi tên các yêu cầu nằm ở `src/feedback/fb-requests.c`
  (đã xong quá 30 ngày thì chỉ cửa sổ mới liệt kê); menu nằm ở `src/feedback/fb-menu.c`.
- Một phút sau khi đăng nhập, rồi cứ 30 phút một lần, nếu có yêu cầu thì plugin chạy `caramos-help --refresh` (mỗi lần
  một tiến trình) để hỏi VNLF, như applet.
- Cỡ menu đo theo bản Cinnamon (21/12, 1280x800): mục cách mép menu 18 px, cao 47 px, dải sáng bo 10 px, icon ở giữa hai dòng chữ; menu bo 12 px (theme CaramOS vẽ menu của Cinnamon như vậy, 24 px trong stylesheet của applet không phải thứ hiện ra),
  cách mục 7 px ở trên và dưới. Theme CaramOS trên Cinnamon vẽ dấu phân cách thành 38 px khoảng trống, không kẻ
  đường, nên plugin cũng vậy. CSS này ở mức ứng dụng, dưới `gtk.css` của CaramOS Looks. Khi có compositor, cửa sổ menu
  dùng visual có kênh alpha để góc bo trong suốt.

## Góc nóng (`caramos-hot-corner`, `hot-corner-1`)

Từ bản 2.20.0. xfwm4 không có góc nóng; Cinnamon có ("Góc nóng" ở trang Cửa sổ của CaramOS Looks). Chương trình
`/usr/bin/caramos-hot-corner` làm việc đó trên Xfce:

    caramos-hot-corner --place top-left|top-right|bottom-left|bottom-right --action desktop|scale|expo
    caramos-hot-corner --stop

- Đưa chuột vào đúng điểm ảnh ở góc đã chọn thì chạy việc đã chọn một lần, như Cinnamon (`action:true:0`: khi trỏ
  vào, không chờ). Chuột phải ra khỏi góc (cách cả hai mép từ 4 px) thì góc mới chạy lại được. Đang giữ nút chuột (kéo
  cửa sổ vào góc) thì không chạy. Logic ở `src/hotcorner/hc-corner.c`, có test.
- `desktop`: ẩn mọi cửa sổ hay hiện lại, như dải Hiện màn hình nền (`_NET_SHOWING_DESKTOP`).
- `scale`, `expo`: mở xfdashboard (gói nên cài kèm, `Recommends`) ở trang cửa sổ, có các không gian làm việc bên cạnh:
  `xfdashboard --toggle --view=builtin.windows`. Không chạy xfdashboard nền (`--daemonize`): nó chỉ chạy khi góc mở
  nó và tự thoát khi đóng.
- Nhẹ: chương trình chờ sự kiện "chuột di chuyển" (XInput 2, raw motion của cả màn hình), không đặt cửa sổ ở góc (không
  chặn cú bấm vào góc), không tự thức dậy khi chuột đứng yên. Mỗi lần chuột di chuyển thì hỏi vị trí chuột một lần.
- Mỗi phiên chỉ một tiến trình: tiến trình mới dừng tiến trình trước (qua `$XDG_RUNTIME_DIR/caramos-hot-corner.pid`).
  CaramOS Looks chạy tiến trình mới khi đổi góc, và ghi `~/.config/autostart/caramos-hot-corner.desktop` cho lần đăng
  nhập sau; tắt góc nóng thì xoá tệp đó và chạy `--stop`.

