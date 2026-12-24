# CaramOS chuyển sang gói .deb, bỏ dần migration: thiết kế (bản tiếng Việt)

Ngày 19/12/2026, cập nhật 22/12. Đây là bản tiếng Việt của `design.md` (cùng thư mục), viết để anh đọc và duyệt. Hai bản có cùng các quy tắc và quyết định. Bản tiếng Anh ghi chi tiết kỹ thuật đầy đủ hơn, và là bản gốc khi cần độ chính xác từng chi tiết (rà soát vòng 5).

Thiết kế đã qua 5 vòng soát, và mọi lỗi tìm ra đã được sửa vào đây:
- **Vòng 1:** kiểm từng dữ kiện kỹ thuật với code.
- **Vòng 2:** kiểm độ phủ yêu cầu, chỗ mâu thuẫn và các tình huống ngoài đời.
- **Vòng 3:** soát lại bằng model mạnh nhất, đối chiếu thẳng với code và với ổ đĩa thật bên trong ISO 1.5.4.
- **Vòng 4 (20/12):** một agent độc lập đọc thiết kế như người sẽ bắt tay làm, rồi tôi kiểm lại từng điểm với code (`reviews/2026-12-20-duyet-vong-4.md`).
- **Soát lại sau vòng 4 (20/12):** một agent độc lập đối chiếu ba tài liệu với nhau và với code, rồi tôi kiểm lại từng điểm, kể cả trên ISO 1.5.4 Cinnamon (phần G của cùng file).
- **Vòng 5 (21/12):** rà độc lập cả bộ tài liệu, đối chiếu với code trên nhánh và trên `main` (`reviews/2026-12-21-duyet-vong-5.md`). Anh trả lời 8 câu, tôi sửa theo.
- **Ngày 22/12:** lúc viết và soát kế hoạch bộ máy của giai đoạn 4a (`plan-phase-4a-engine.md`), tôi thấy luật phát dần còn vài chỗ sai và sửa lại. Các chỗ sửa ghi 22/12/2026, các chỗ tôi chọn thay anh nằm ở cuối mục 8.

Anh đã trả lời 4 câu hỏi ngày 19/12, quyết thêm 3 việc ngày 20/12 và 10 việc ngày 21/12, trong đó 8 việc là câu trả lời cho rà soát vòng 5 (mục 8). Giai đoạn 0 và 1 đã ký ngày 21/12 (PR #256, #263); việc tiếp theo là kế hoạch giai đoạn 2.

**Phạm vi (anh quyết, 20/12):** bản 1.7.0 chỉ làm cho Mint 22 (Ubuntu noble). Mint 27, việc chuyển máy Mint 27 và việc nâng 1.x lên 2.0 thuộc CaramOS 2.0, làm sau trên nhánh `caramos-2.0` (thư mục `docs/caramos-2.0/`).

**Vài tên gọi dùng trong tài liệu:**
- **H_seed:** bản caramos-ota chạy được trên máy dựng bằng gói. Bản này được dựng và thử trên PPA thử, rồi tới tay người dùng lần đầu ở caramos-ota 1.7.0. Các gói cần nó ghi mức sàn `caramos-ota (>= 1.7.0~)`: có dấu `~` để bản thử trên PPA thử cũng đạt mức sàn này; cũng vì vậy mọi bản dựng từ nhánh đều mang số `~testN` (4.8).
- **H_handover:** bản caramos-ota có bước bàn giao, tức bản chỉ OTA 1.7.0.n (giai đoạn 4b).
- **PPA thử:** `ppa:vietnamlinuxfamily/caram-os-test`, anh tạo ở giai đoạn 0. Mọi bản dựng mới lên đây trước; không bản nào trên đó tới máy người dùng. Đổi cùng ngày (anh quyết 20/12): chưa tạo PPA thử. Tới 1.7.0, bản thử của `caramos-desktop` lên PPA chính; việc này chỉ an toàn khi chưa máy nào có gói caramos-desktop, nên `make upload-test` từ chối khi PPA chính đã có một caramos-desktop thật. Bản thử của caramos-ota và mọi thứ sau 1.7.0 vẫn cần PPA thử. Thêm (anh quyết 21/12): bản thử của caramos-ota chỉ lên PPA thử (`make -C packages/caramos-ota upload-test N=<n>`), `make upload` từ chối mọi số có `~`, và anh tạo PPA thử trước bản thử caramos-ota đầu tiên của giai đoạn 2 (mục 8). Anh đã tạo PPA thử ngày 21/12.

## 1. Vì sao phải đổi

Hiện CaramOS đưa thay đổi lên máy bằng 3 đường:
- **Chỉ có lúc dựng ISO:** 6 hook (khoảng 1.200 dòng), 317 file đè (301 dùng chung, 16 cho Xfce) cùng 3 symlink, và `packages.txt`. Máy đã cài không bao giờ nhận được những thay đổi này, trừ khi viết thêm một migration làm lại đúng việc đó.
- **105 migration:** chạy một lần trên mỗi máy, và chạy cả lúc dựng ISO.
- **Gói vá +caramos trên PPA.**

Hệ quả:
- **Máy mới và máy cũ lệch nhau.**
- **47 chỗ vá hoặc đè lên file của gói khác** (Cinnamon, Nemo, mintreport, tên hệ điều hành...). Mint cập nhật là có thể lặng lẽ mất bản vá.
- **Muốn biết một máy đang ở trạng thái nào** phải đọc 105 migration theo thứ tự.
- **Lên Mint 27:** 1 migration hỏng, 17 migration phải sửa. Việc này để sau, trên nhánh `caramos-2.0` (anh quyết, 20/12). Có gói rồi thì việc đó nhẹ hơn.

## 2. Yêu cầu của anh và mục tiêu

Anh yêu cầu:
- làm lại cách làm để phát hành dễ hơn;
- PHẢI: máy cũ chạy bình thường;
- PHẢI: cập nhật bình thường;
- PHẢI: chạy được trên máy Mint 22 hoặc 27, cài một cái là chuyển luôn sang CaramOS;
- PHẢI: dựng ISO thành công;
- phân tích xem còn phải pass những gì nữa.

Ngày 20/12 anh tách yêu cầu PHẢI thứ ba: máy Mint 22 được chuyển ở 1.7.0, máy Mint 27 ở CaramOS 2.0.

**Mục tiêu:**
- Mọi thay đổi chỉ còn một dạng: gói .deb.
- Cùng một bộ gói dùng để dựng ISO, cập nhật máy cũ và chuyển máy Mint 22.x.
- 1.7.0 không làm khó 2.0. CaramOS 2.0 trên Mint 27 sẽ dùng lại bộ gói này, nên không tên gói hay đường dẫn nào gắn với noble, và code đọc tên nền Ubuntu qua một hàm duy nhất.

**Không làm:**
- Mint 27 và việc nâng 1.x lên 2.0: để cho 2.0, trên nhánh `caramos-2.0`.
- Bỏ nền Mint.
- Đổi kênh phát hành App Center.
- Thiết kế lại giao diện.

**Coi là thất bại nếu:**
- ghi đè lựa chọn của người dùng;
- dpkg hỏi người dùng giữa chừng, hoặc cập nhật bị dở dang;
- có máy cũ (kể cả 1.0.x) không lên được bản mới;
- Mint cập nhật làm mất phần của CaramOS;
- làm hỏng công cụ của Mint (trừ mintupgrade, được khóa có chủ ý từ 1.7.0.1: 4.6);
- gỡ gói xong máy hỏng;
- caramos-ota ngừng chạy.

## 3. Cách làm đã chọn

1. Dựng gói từ một nguồn, cho noble.
2. Thử trên ISO mới và trên máy Mint chuyển sang trước.
3. Phát hành ở 1.7.0, cùng ISO dựng từ gói, công cụ chuyển máy, và một caramos-ota biết phát dần bản của chính nó.
4. Bàn giao máy 1.x bằng một bước OTA ở bản 1.7.0.n, thử trên VM từ mọi ISO cũ, rồi phát dần.
5. Sau này, 2.0 trên Mint 27 dựng lại đúng bộ gói đó cho resolute (nhánh `caramos-2.0`).

## 4. Thiết kế

### 4.1 Các gói

Tất cả nằm trong một gói nguồn `caramos-desktop`, trừ `caramos-artwork` có gói nguồn riêng (22/12/2026).

- **`caramos-desktop-cinnamon` / `-xfce` (gói meta):**
  - Chỉ bắt buộc những thứ CaramOS không thể thiếu: `mint-meta`, các gói cấu hình, gói nhận diện, caramos-ota, fcitx5 và Lotus. Lotus (`fcitx5-lotus`) lấy từ kho riêng của Lotus chứ không từ PPA, nên bên nào cài gói meta trên máy chưa có nguồn đó thì phải thêm nguồn trước (4.6, 4.7). Máy 1.x đã có sẵn nguồn này từ hook 0150.
  - App chỉ ở dạng "khuyên cài", nên gỡ một app không kéo theo gỡ CaramOS.
  - Bên nào cài gói meta (bước bàn giao, `caramos-convert`, bước dựng ISO) thì bên đó đánh dấu các gói cấu hình, nhận diện và caramos-ota là "cài thủ công", để chúng còn lại kể cả khi gói meta bị gỡ. Từ 23/12/2026, mọi gói khác mà gói meta cần cũng được đánh dấu như vậy (Lotus, các phần của Fcitx; trừ `mint-meta-<bản>`): chỉ cần gỡ một ứng dụng có sẵn của Mint là `mint-meta-<bản>` và gói meta mất theo, rồi lần dọn dẹp sau đó sẽ gỡ luôn bộ gõ tiếng Việt. Tên các gói lấy thẳng từ những gì dpkg ghi, không có danh sách chép tay nào. Script của gói không tự làm được việc này, vì apt ghi đè sổ của nó khi chạy xong.
  - **Kiểm bản desktop trước khi gọi apt.** Bên cài gói meta (`caramos-convert`, bước bàn giao) xem `/etc/linuxmint/info` ghi Cinnamon hay Xfce, và chỉ cài gói meta của đúng bản đó. Script preinst của mọi gói CaramOS kiểm lại một lần nữa, nhưng chỉ là lớp chặn cuối, và chỉ ở lần cài đầu, không bao giờ lúc nâng cấp, để một lần cập nhật không dừng giữa chừng; file này bị xóa mất thì gói `mint-info-cinnamon` hay `mint-info-xfce` đang cài cho biết là bản nào (22/12/2026): tới lúc apt chạy preinst của gói meta thì các gói khác trong cùng lượt có thể đã được giải nén và cấu hình xong, kể cả phần chuyển hướng file của Cinnamon. Nhờ kiểm trước, gói meta Cinnamon không bao giờ kéo Cinnamon lên máy MATE hay Xfce.
- **`caramos-settings-common`:**
  - các file cấu hình nhỏ dùng cho cả hai bản, gồm các file của bộ gõ và khung thư mục nhà cho tài khoản mới; hồ sơ (profile) để dconf đọc các file mặc định của hệ thống, kèm thư mục trống `/etc/dconf/db/local.d` (trên Xfce không gói nào có file trong đó; thiếu thư mục này thì chương trình nào cũng báo không tìm thấy cơ sở dữ liệu);
  - một file mặc định gsettings duy nhất, tên `zz_` để thắng file của Mint. Lúc dựng gói, file này được ghép từ các mảnh, mỗi gói một mảnh (22/12/2026);
  - các file `.desktop` thay thế, đặt ở thư mục mà mỗi phiên đọc đầu tiên: `/usr/share/cinnamon/applications`, `/usr/share/cinnamon2d/applications`, `/usr/share/xfce4/applications`;
  - những phần mà bài khảo sát 2c tìm ra là chưa có gói nào nhận, giao cho gói này ngày 22/12/2026: các chương trình migration đặt trong `/usr/local` (gói `.deb` không được đặt file ở đó, nên chuyển sang `/usr/libexec/caramos/`); các dịch vụ CaramOS tắt sẵn (4.2); `policies.json` của Firefox, chỉ ghép thêm vào file đang có chứ không mang nguyên file, vì caramos-business cũng ghi file này; `mint-remove-application` của Mint, được chuyển hướng (ticket H-1273); ba mục chuột phải của Tệp mà cả hai bản cùng có;
  - bộ chạy theo người dùng kèm file `Xsession.d` riêng của nó (4.3), và bảng checksum;
  - nguồn apt và khóa của Lotus, do hook 0150 ghi và hiện chưa gói nào sở hữu. Gói giữ đúng đường dẫn cũ để nhận lại hai file này bằng checksum như các file `/etc` khác. Nếu máy có hai nguồn Lotus với `Signed-By` khác nhau, mọi lần `apt update` đều báo lỗi. Trên máy Mint chuyển sang, hai file này tới cùng chính gói này; `caramos-convert` không đặt gì vào `/etc/apt` (4.6, sửa 23/12/2026).
  - Nguồn PPA (`caramos-ppa.sources`) và keyring PPA không nằm ở đây: hai file này đã thuộc caramos-ota từ trước và vẫn thuộc caramos-ota.
  - Gói này tự khai `Depends: caramos-ota (>= H_seed)`, không chỉ trông vào gói meta, vì script postinst của nó gọi một hàm của caramos-ota (4.1.2). Như vậy dpkg luôn cấu hình caramos-ota trước.
- **`caramos-settings-cinnamon`:**
  - mặc định của Cinnamon: các khóa trong file mặc định gschema, một file dconf cho phím tắt (4.2), và `settings-override.json` cho applet. Sửa 22/12/2026: không cần thư mục `/usr/share/caramos/cinnamon/` nữa;
  - mỗi phiên Cinnamon đọc thư mục riêng của nó: `/etc/xdg/xdg-cinnamon` và `/usr/share/cinnamon` cho phiên thường, `/etc/xdg/xdg-cinnamon2d` và `/usr/share/cinnamon2d` cho phiên "Software Rendering" (cinnamon2d). Gói đặt file vào cả hai;
  - `/etc/xdg/xdg-cinnamon*` vẫn là thư mục thật. Trên máy 1.x, migration đã tạo các thư mục này và ghi file tự khởi động vào `autostart/` (ISO 1.5.4 Cinnamon đã có), mà dpkg không biến được thư mục thành symlink. Gói đặt các file tự khởi động của nó vào bên trong, dưới dạng file cấu hình, và nhận lại file cũ bằng checksum như các file `/etc` khác (4.5);
  - Cinnamenu và các applet Task17, đóng sẵn vào gói. Đổi 22/12/2026 (kế hoạch 2d): gồm Cinnamenu (giữ đúng thư mục và uuid như hôm nay), Thời tiết và Blur Overview. ISO mới không có tiện ích Hình nền động nữa: nó nặng 66 MB, mỗi bản CaramOS mới máy lại phải tải lại, và ảnh đi kèm không ghi giấy phép. Máy nào đang có thì vẫn giữ. Ba mục chuột phải của Nemo dùng ở cả hai bản nên nằm trong `caramos-settings-common`;
  - bản dịch của các applet này đặt ở `/usr/share/locale` với tên riêng của CaramOS. Applet nào Cinnamon cũng tìm bản dịch theo uuid trong `~/.local/share/locale`, kể cả applet cài cho toàn máy (`appletManager.js`). Nếu chỉ chuyển file sang `/usr/share/locale` mà giữ tên uuid thì menu Start sẽ quay về tiếng Anh. Cửa sổ "Giới thiệu", phần phím tắt trong cài đặt bàn phím và dòng "Loại bỏ …" trong menu của applet là của Cinnamon, chỉ tìm trong thư mục nhà. Vì vậy `/etc/skel` có ba link tới `/usr/share/locale`, là bản dịch tiếng Việt của Cinnamenu, Thời tiết và Blur Overview;
  - các bản vá Cinnamon còn lại.
- **`caramos-settings-xfce`:** mặc định Xfce nằm ở `/usr/share/caramos/xfce`. Một file mới `62caramos-xfce-defaults` đưa thư mục này lên trước thư mục của Mint trong đường tìm cấu hình. Gói có panel, Whisker, Docklike, các mục tự khởi động, và chọn Nemo làm trình quản lý file. Sửa 22/12/2026: CaramOS không có hành động Thunar nào của riêng mình, chỉ ẩn Thunar khỏi menu.
  - Không dùng lại `/etc/xdg/caramos-xfce`, vì trên mọi máy Xfce đó là thư mục thật, không gói nào sở hữu. dpkg không biến được thư mục thành symlink: nó giữ nguyên thư mục và coi như cài xong, nên symlink thiếu mà không ai biết (22/12/2026, mục 4.2).
  - Bước bàn giao xóa các file cũ trong đó có checksum đã biết.
  - Đổi 22/12/2026 (kế hoạch 2d): máy nào còn thư mục `/etc/xdg/caramos-xfce` thì thư mục đó vẫn đứng trước thư mục của gói. Sau bàn giao, trong đó chỉ còn những file có nội dung không nằm trong bảng checksum (4.5), tức là file người dùng đã sửa tay. xfconfd lấy từng giá trị ở thư mục đầu tiên có nó, nên nếu thư mục của gói đứng đầu, file mà quản trị phòng máy đã sửa vẫn nằm đó nhưng lặng lẽ mất tác dụng. Mặt trái: file của chính CaramOS mà bảng không biết cũng được giữ lại như vậy, và sẽ đè lên gói mãi. Vì vậy phải đọc các ISO Xfce (1.4.0 tới 1.5.4) vào bảng trước khi bàn giao máy Xfce. Từ 1.6.0, caramos-ota đặt một file vào thư mục này (`caramos-order.menu`), nên máy nào cũng có nó; ngoài ra không có gì khác. File `62` tự xếp đúng thứ tự cả hai thư mục, nên gói không còn kèm `61caramos-xfce`.
- **`caramos-branding`:** Plymouth, tên và giao diện menu GRUB, hình nền, logo kèm file adjustments của Mint cho logo (`/usr/share/linuxmint/adjustments/20-caramos.overwrite`), css của màn đăng nhập, và tên hệ điều hành.
  - Từ giai đoạn 2, gói này `Depends: caramos-ota (>= H_seed)`, vì postinst của nó chạy phần ghi tên hệ điều hành của caramos-ota (4.1.1).
  - Gói cũng `Depends: caramos-settings-common` (22/12/2026), để dpkg cấu hình gói kia trước. Postinst của gói kia chỉ tạo sổ migration khi máy chưa có `/etc/caramos-release` (4.1.2), mà phần ghi tên hệ điều hành lại ghi đúng file đó. Tôi đã thử lại được lỗi này: cấu hình branding trước thì máy mới không bao giờ có sổ.
- **`caramos-artwork`** (gói nguồn riêng `packages/caramos-artwork`, 22/12/2026): những gì hook 0100 và 0170 đang tải từ GitHub và cả hai bản cùng dùng. Gồm bộ icon Tela, font Be Vietnam Pro, con trỏ Bibata 2.0.6 dưới một tên riêng (`mint-cursor-themes` đang sở hữu thư mục `Bibata-Modern-Classic` với nét vẽ khác), và theme `Cinnamon-Delight`, một bản chung cho cả hai bản desktop.
  - Gói chỉ có hình, đóng sẵn từ đúng commit đã ghim, không có script riêng. `caramos-branding` phụ thuộc gói này.
  - Vì sao tách riêng: đây là hơn 46.000 file nhỏ. dpkg giải nén mất khoảng 40 giây trên một máy đang bận có ổ nhanh, và nếu nằm trong `caramos-branding` thì bản CaramOS nào ra, máy nào cũng phải ghi lại hết.
  - Vì vậy số phiên bản của gói đi theo nội dung, chỉ tăng khi nội dung đổi. Gói không đóng số `~test`, và khi có thay đổi thì được tải lên trước `caramos-desktop`.

**4.1.1 Tên hệ điều hành.** Đã kiểm trên ổ đĩa thật bên trong ISO 1.5.4 Xfce:
- `/etc/os-release` là symlink của base-files trỏ tới `/usr/lib/os-release`.
- `/etc/lsb-release`, `/etc/issue`, `/etc/issue.net` là **file cấu hình** của base-files.
- `/etc/linuxmint/info` là file cấu hình của `mint-info-<bản>` (`mint-info-cinnamon` hoặc `mint-info-xfce`).
- `GRUB_DISTRIBUTOR` nằm trong `50_linuxmint.cfg`, file cấu hình của `ubuntu-system-adjustments`, cùng với `GRUB_DISABLE_OS_PROBER=false`.

Hook dựng ISO và caramos-ota ghi nội dung CaramOS thẳng vào tất cả các file này, nên trên mọi máy 1.x, file của các gói đó đều đã bị sửa.

Cách làm mới:
- **Chuyển hướng:** gói nhận diện "chuyển hướng" 5 file (`/usr/lib/os-release`, `lsb-release`, `issue`, `issue.net`, `linuxmint/info`) sang chỗ khác (`*.distrib`), rồi thay mỗi đường dẫn bằng symlink trỏ tới `/etc/caramos/identity/`. Sửa ngày 22/12/2026: việc này làm lúc gói được cấu hình, mỗi symlink được đặt vào chỗ bằng một lần đổi tên, và gói không mang sẵn file nào ở các đường dẫn đó. Lý do: gói nào chết giữa preinst thì dpkg không giữ script của nó, nên chuyển hướng làm ở đó có thể nằm lại mãi.
- **File đích có trước symlink.** Preinst của `caramos-branding` tạo sẵn `/etc/caramos/identity/*` từ nội dung hiện tại của từng file. Lúc cấu hình, gói đặt các symlink, rồi postinst làm mới các file đích bằng phần ghi tên hệ điều hành của caramos-ota (xem dưới). Không đường dẫn nào trỏ vào chỗ trống, kể cả khi mất điện giữa lúc cài. File nguồn mà thiếu hay rỗng (người quản trị xóa `/etc/issue.net`, ai đó xóa cả `/etc/caramos`) thì preinst lấy bản gốc của Mint nằm bên cạnh, không có nữa thì ghi tạm một dòng của mình, rồi cài tiếp: cài lại gói chính là cách sửa máy đó, nên không được lỗi ở đây (22/12/2026). Thiếu bước này thì máy cài mới, máy chuyển sang hay bản dựng ISO sẽ không có tên hệ điều hành cho tới khi caramos-ota ghi, trong khi `lsb_release`, `add-apt-repository`, mintupgrade, Driver Manager và trình cài đặt đều đọc các file này.
- **Nội dung:** chỉ phần ghi tên hệ điều hành của caramos-ota (có từ H_seed) ghi nội dung CaramOS, vì chỉ nó biết số bản và mã bản Mint (xem dưới). Phần này chạy theo hai cách, tùy máy đã có chuyển hướng của `caramos-branding` hay chưa (rà soát vòng 5):
  - **Chưa có chuyển hướng** (máy 1.x trước bàn giao): ghi như hôm nay, xuyên qua symlink `/etc/os-release` của base-files vào `/usr/lib/os-release`, và vào bốn file kia. Không bao giờ thay symlink đó bằng file thường. caramos-ota 1.7.0 tới mọi máy 1.x từ lâu trước khi bàn giao (mục 6), nên nhờ cách này `os-release`, `lsb-release` và `issue` của các máy đó vẫn ghi đúng bản đang chạy.
  - **Đã có chuyển hướng** (máy dựng bằng gói, máy chuyển sang, máy đã bàn giao): ghi vào `/etc/caramos/identity/` bằng file tạm rồi đổi tên, không ghi xuyên qua symlink.
- **`caramos-branding` phụ thuộc caramos-ota.** Postinst của gói gọi phần ghi đó, nên từ giai đoạn 2 gói ghi `Depends: caramos-ota (>= 1.7.0~)`, như `caramos-settings-common` (4.1.2), để dpkg luôn cấu hình caramos-ota trước, kể cả trên máy Mint đang chuyển sang. Mức sàn này chỉ thêm khi đã có H_seed: hôm nay chưa caramos-ota nào đạt, nên thêm sớm thì gói không cài được. TC-PKG-06 kiểm dòng này.
- **Trả lại bản gốc:** sau khi chuyển hướng, gói đặt lại bản gốc nguyên vẹn của Mint vào các file `.distrib`. Gói mang sẵn bản tham chiếu của từng bản Mint, và chọn bản có md5 khớp với md5 mà dpkg đã ghi. Không làm bước này thì lần sau base-files hay mint-info cập nhật, dpkg thấy file "đã bị sửa", và ai chạy apt tay sẽ bị hỏi.
- **mintsystem** 8.6.5 không ghi `os-release` hay `lsb-release` (đã kiểm), nên không đụng tới việc chuyển hướng.
- **Mã bản Mint** (zena cho noble; 2.0 sẽ thêm mã của resolute) lấy từ bảng của caramos-ota, như hôm nay. Máy CaramOS không tự nâng bản nhỏ của Mint (Update Manager bị ẩn). Khi CaramOS đưa máy lên bản nhỏ mới, cùng bản caramos-ota đó cập nhật bảng.
- **GRUB:** thêm `60_caramos.cfg` với `GRUB_DISTRIBUTOR="CaramOS"`, và chuyển hướng `50_linuxmint.cfg` của Mint sang tên `50_linuxmint.cfg.distrib`, tên mà GRUB không đọc, rồi trả nội dung gốc của Mint vào đó. Chỉ được có một file đặt tên (sửa ngày 23/12/2026): `update-grub` đọc thư mục theo thứ tự tên file, còn `grub-install`, chương trình đặt tên cho mục khởi động trong máy và cho thư mục trên phân vùng EFI, thì không. GRUB 2.12 của Ubuntu có lỗi: nó sắp xếp theo địa chỉ trong bộ nhớ chứ không theo tên. Có hai file thì tên nào cũng có thể thắng, và khoảng một nửa số máy UEFI cài mới nhận tên "Ubuntu". Thứ còn lại mà file của Mint đặt, `GRUB_DISABLE_OS_PROBER=false`, cũng nằm trong `60_caramos.cfg`. Ai đã sửa file của Mint thì bản sửa được giữ ở tên mới nhưng không còn tác dụng; ghi chú trong `60_caramos.cfg` nói rõ điều đó, và dặn muốn đặt tên khác thì sửa ngay trong file này. Giao diện menu khởi động của migration 20261005190000 (`/boot/grub/themes/caramos`, `60_caramos-theme.cfg`) cũng thuộc gói này, giữ nguyên đường dẫn (22/12/2026: trước đó chưa tài liệu nào giao cho gói nào). Máy 1.x không đổi gì khi khởi động. Máy Mint chuyển sang sẽ có thêm mục khởi động "CaramOS" (`/EFI/caramos`) ở lần cài GRUB tiếp theo. Bố cục này đã test trên máy cài mới ngày 5/10. Phần chuyển máy có test riêng trên VM UEFI.
- Việc chuyển hướng ảnh hưởng thế nào khi nâng từ 22.3 lên 27 đã được ghi lại cho 2.0, trên nhánh `caramos-2.0`.

**File của gói khác mà CaramOS đang sửa (anh quyết 21/12).** Ngoài các file tên hệ điều hành, trên mọi máy 1.x CaramOS còn sửa bốn file cấu hình của gói khác, và `/etc/default/grub` (không gói nào sở hữu, nhưng grub ghi nó qua ucf) ([research/file-owners.md](research/file-owners.md)). Cách làm:
- **ISO mới không sửa các file này.** Cấu hình của CaramOS nằm trong file thêm vào (`*.conf.d/`, `/etc/default/grub.d/`), xếp sau file của Mint. Chỗ nào thứ tự tên file không quyết định, như `/etc/default/grub.d/`, thì file của Mint được chuyển hướng chứ không bị sửa.
- **Bàn giao máy 1.x thì cài file thêm vào trước, rồi trả bản gốc.** Việc này do postinst của gói mang file thêm vào làm, lúc file đó đã được giải nén. Máy chạy y như cũ, và apt không hỏi về các file này nữa. Chỉ trả bản gốc khi checksum của file là một bản CaramOS đã biết (bảng checksum ở 4.5); file người dùng đã sửa thì giữ nguyên và ghi log. Riêng `/etc/default/grub` thì chỉ trả lại đúng dòng CaramOS đã đổi (22/12/2026, dòng cuối của bảng).
- **Tên GRUB vẫn là CaramOS.** `GRUB_DISTRIBUTOR="CaramOS"` đã kiểm trên UEFI + Secure Boot (5/10). `60_caramos.cfg` là file duy nhất đặt tên này, vì `50_linuxmint.cfg` của Mint đã được chuyển hướng và trả bản gốc như trên. Khi bàn giao, gói chuyển hướng trước rồi mới trả nội dung của Mint, nên không lúc nào `grub-install` thấy tên "Ubuntu", kể cả khi mất điện giữa chừng.

| Đường dẫn (gói sở hữu) | CaramOS đang sửa gì | ISO mới | Bàn giao máy 1.x | Test |
|---|---|---|---|---|
| `/etc/lightdm/lightdm-gtk-greeter.conf.d/99_linuxmint.conf` (mint-artwork, file cấu hình) | hook 0100: `sed` đường dẫn hình nền (các tên theme mà hook tìm không còn trong file) | không làm gì, cũng không có file thêm vào. Sửa ngày 22/12/2026: chỉ lightdm-gtk-greeter đọc thư mục này, mà cả hai bản đều không cài nó, ISO Mint cũng không. Cả hai bản dùng slick-greeter; chương trình này chỉ đọc một file, `/etc/lightdm/slick-greeter.conf`, thiếu khóa nào thì lấy mặc định trong schema. CaramOS đặt các mặc định đó trong `zz_caramos.gschema.override`, và không mang file kia theo, vì phần cài đặt Màn đăng nhập của Mint ghi vào nó | trả bản gốc của mint-artwork (bản tham chiếu có md5 khớp với md5 dpkg đã ghi, như trên) | MS-18, ID-05, DEF-10 |
| `/etc/skel/.bashrc`, `/etc/skel/.profile` (bash, file cấu hình) | hook 0100: `sed` chữ `mint` thành `caram` (và `mint@mint`) | không làm gì: `sed` này không đổi gì trên hai file (xem dưới), nên không cần file thêm vào | không có gì để trả | ID-05 |
| `/etc/systemd/zram-generator.conf` (systemd-zram-generator, file cấu hình) | migration v1_0_3 (`enable_zram_default`): `[zram0]`, `zram-size = ram / 2`, `compression-algorithm = zstd`, `swap-priority = 100`; migration này cũng cài systemd-zram-generator | `caramos-settings-common` đặt các giá trị đó vào một file thêm vào, `/usr/lib/systemd/zram-generator.conf.d/00-caramos.conf` (thư mục cùng tên trong `/etc` là chỗ của người quản trị; đã kiểm ngày 22/12/2026: file thêm vào thắng file chính, và giữa các file thêm vào thì tên xếp sau cùng thắng, nên với tên `00-`, file riêng của người quản trị vẫn có tác dụng, miễn là tên từ `01-` trở đi), và khuyên cài systemd-zram-generator (`Recommends`, không phải `Depends`: ai đã gỡ gói này trên 1.x để tắt zram thì không bị bật lại; 23/12/2026). File thêm vào thắng luôn cả file mà người dùng tự sửa, nên máy nào có file chính không phải bản gốc cũng không phải của CaramOS, hoặc file đó đã bị xóa, thì gói tắt file thêm vào của mình bằng một symlink cùng tên trỏ tới `/dev/null` trong `/etc/systemd/zram-generator.conf.d/`, gỡ gói thì bỏ symlink đó. Nhờ vậy cài đặt zram của người dùng vẫn có tác dụng (22/12/2026) | cài file thêm vào, rồi trả bản gốc của gói | MS-18, ID-05 |
| `/etc/default/grub` (không gói nào; grub-pc ghi qua ucf) | hook 0200: `sed` `GRUB_DISTRIBUTOR` thành `"CaramOS"`, đúng một dòng; trong file không có chữ "Linux Mint" | không sửa; `GRUB_DISTRIBUTOR` lấy từ `60_caramos.cfg` của `caramos-branding` | cài `60_caramos.cfg`, rồi đặt lại dòng của Mint vào chỗ dòng của CaramOS, các dòng khác giữ nguyên, chỉ làm ở lần cài đầu (22/12/2026). Chép đè cả file là sai: trình cài đặt đặt `GRUB_TIMEOUT=10` trên máy cài song song Windows và giữ lại tham số khởi động gõ lúc cài, và người dùng có thể đã thêm tham số khác. Trên máy chỉ có một hệ điều hành, md5 của file sau đó khớp với md5 ucf đã ghi (`/var/lib/ucf/hashfile`) | ID-05, BOOT-05 |

CaramOS còn sửa ba loại file nữa của Mint, không phải file cấu hình (22/12/2026). `mint-artwork.gschema.override` (hook 0100): thôi không sửa, `zz_caramos` thắng nó. Logo tròn `linuxmint-logo-ring-symbolic.svg` (hook 0100): đi qua cơ chế adjustments của Mint, gỡ gói thì trở về hình của Mint. Và khoảng 125 file chữ trong các công cụ của Mint mà bản v1_0_2 đổi "Linux Mint" thành "CaramOS", lần nào Mint cập nhật cũng mất: CaramOS thôi không sửa nữa, thay vào đó ẩn Màn hình chào mừng khỏi menu. Chỉ Báo cáo hệ thống vẫn có logo CaramOS, và tên CaramOS ở dòng hệ điều hành, vì con số đứng ngay sau đó là số bản của CaramOS: "CaramOS 1.7.0", không phải "Linux Mint 1.7.0" (4.4).

Về dòng skel: bash của Ubuntu noble (5.2.21-2ubuntu4, tôi kiểm ngày 21/12 trên một máy noble) có `.bashrc` và `.profile` không chứa chữ `mint`, nên `sed` của hook 0100 để nguyên hai file, đúng từng byte như dpkg đã ghi. ID-05 kiểm lại trên các VM 1.x (`dpkg --verify bash`). Nếu có bản bash nào của Mint chứa chữ đó, dòng này sẽ dùng file thêm vào như các dòng khác.

**4.1.2 caramos-ota trên máy dựng bằng gói.** Hôm nay caramos-ota cần `/etc/caramos-release` và sổ migration, mà hai thứ đó chỉ migration mới tạo ra. Nên khi máy chưa có sổ migration và cũng chưa có `/etc/caramos-release`, script postinst của gói cấu hình chung gọi một hàm của caramos-ota (có từ H_seed) để tạo chúng. (Đổi ở vòng soát 1 của kế hoạch giai đoạn 2: máy 1.0.x có `/etc/caramos-release` mà chưa có sổ, và caramos-ota tự tạo sổ cho máy đó từ chuỗi bản cũ; nếu tạo sổ kiểu "dựng bằng gói" ở đó thì máy bị ghi là đã chạy những migration chưa từng chạy, và bước bàn giao dừng ngay ở bước đầu.) Hàm đó:
- đánh dấu mọi migration là "đã có gói thay", và ghi vào sổ rằng máy được dựng bằng gói. Bước bàn giao đọc dòng này để biết máy không cần bàn giao (4.5);
- rồi mới ghi `/etc/caramos-release`. Theo thứ tự này, nếu bị ngắt giữa hai lần ghi thì chạy lại postinst (`dpkg --configure -a`) là xong: hàm thấy sổ do chính nó tạo và ghi nốt file còn thiếu.

Sổ không đọc được, ví dụ file rỗng sau khi mất điện, vẫn tính là đã có sổ: hàm không ghi gì, chỉ cảnh báo rồi kết thúc bình thường (23/12/2026). Nếu để postinst báo lỗi, gói sẽ cấu hình dở và từ đó lần chạy apt nào trên máy cũng lỗi.

**Gỡ sạch thì quên hết** (23/12/2026). Trên máy chạy bằng gói, dù được dựng bằng gói hay đã bàn giao từ 1.x (4.5), `postrm purge` của caramos-ota xóa `/etc/caramos-release` và dấu bàn giao `/var/lib/caramos/handover-done`, rồi mới xóa sổ migration. Nếu không, lần cài lại sẽ thấy file phiên bản mà không thấy sổ, nên không tạo sổ mới và chạy lại toàn bộ migration cũ. Máy 1.x chưa bàn giao thì giữ cả file phiên bản lẫn sổ migration: những gì migration đã làm vẫn còn trên máy, và nếu chỉ còn file phiên bản thì caramos-ota cài lại sẽ báo lỗi ở mọi lần kiểm sau đó (đã gặp trên một máy 1.6.0 thật).

ISO dựng bằng gói không chạy migration nữa.

**Không đổi:**
- caramos-ota vẫn là gói nguồn riêng (Update Center, thông báo, timer, cập nhật hệ thống), vẫn mang số phiên bản CaramOS (`PRODUCT_VERSION` tăng mỗi bản), và không bao giờ phụ thuộc `caramos-desktop`.
- App Center (GitHub Release).
- Các gói CaramOS dựng lại (`+caramosN`) (anh quyết 21/12): không ghim APT cho PPA, như hôm nay. PPA và kho Ubuntu cùng mức ưu tiên mặc định 500, nên Ubuntu ra bản mới hơn, thường là bản vá bảo mật, thì bản đó thắng. Kho Mint thì khác: mintsystem đặt file `/etc/apt/preferences.d/official-package-repositories.pref`, ghim `o=linuxmint,c=upstream` ở mức 700 ([research/distro-research.md](research/distro-research.md), 1.1.1 và 2.5), nên gói nằm trong phần đó của kho Mint luôn lấy bản của Mint, kể cả khi bản trên PPA số cao hơn (rà soát vòng 5). CI báo để CaramOS dựng lại kịp trên bản thắng. Luật báo đi theo file ghim của Mint. Chỉ phần `upstream` được ghim ở 700, nên gói nằm ở đó thắng dù số bản thấp hơn: CI báo ngay khi phần này có một gói nhị phân của gói dựng lại. Các phần khác của kho Mint (`main`, `import`, `backport`) không được ghim, cùng mức 500 với Ubuntu và PPA, nên chỉ thắng khi số bản cao hơn: CI báo khi có bản mới hơn bản gốc, như với Ubuntu. Trước đây mục này ghi CI báo ngay khi kho Mint có gói, cho cả kho; luật hẹp lại vì ghim chỉ có ở `upstream` (giai đoạn 2, việc 8, 21/12). Bản trong noble-proposed chỉ in ra để biết, không báo, vì máy không lấy từ đó. Cảnh báo chạy mỗi ngày cho opensc, xfdesktop4 và Veyon (`.github/workflows/rebuild-alerts.yml`, `tools/qa/rebuild_alerts.py`). fcitx5 vẫn có cảnh báo riêng mỗi tuần (`fcitx5-ubuntu.yml`). Ngày 21/12/2026 đã kiểm: noble và Mint đều không có fastfetch, captdriver và xfce4-docklike-plugin, nên ba gói này chưa cần cảnh báo ([research/rebuild-alerts.md](research/rebuild-alerts.md)). `veyon-upstream.yml` và `captdriver-upstream.yml` chỉ theo dõi dự án gốc, không so với Ubuntu hay Mint.

**4.1.3 Cách gói tới máy.** Hôm nay đường OTA chỉ nâng caramos-ota và các gói trong danh sách `OWN_APPS`: caramos-business, caramos-ky-so, plugin Xfce, xfdesktop4. Các gói khác CaramOS dựng lại trên PPA (fcitx5 +caramos, Veyon, opensc, captdriver, fastfetch...) được để cho migration và cập nhật hệ thống chạy nền.

Từ H_seed, đường OTA nâng **mọi gói đang cài có bản mới hơn từ PPA CaramOS**, thay cho danh sách cố định đó: gói meta, gói cấu hình, các app của mình và các gói dựng lại. Như hôm nay, nó không cài gói chưa có trên máy, bỏ qua gói đang bị giữ, và lỗi ở bước này không làm hỏng cả lần kiểm. Gói nào bị mất điện làm dở thì được sửa trước (22/12/2026, ý "Gói CaramOS bị cài dở" bên dưới). Phải đổi như vậy vì khi migration đã dừng và cập nhật nền không còn đụng tới gói PPA (xem dưới), các gói dựng lại sẽ không còn đường nào để cập nhật.

Thêm mấy điều phát hiện trong code:
- **caramos-ota tự cập nhật chính nó mỗi ngày,** và nâng các gói PPA trong cùng lần kiểm. Vì vậy cơ chế phát dần phải chặn được cả hai, theo từng phiên bản. Ai đã giữ caramos-ota lại bằng `apt-mark hold` thì nó ở yên, và đó là chờ chứ không phải lỗi (23/12/2026): lần kiểm báo một dòng, các gói PPA khác vẫn lên tới mức mà danh sách của caramos-ota đang cài cho phép, và `--status` ghi lý do chờ (`held`).
- **Gói PPA cũng đợi lúc thuận tiện như bản cập nhật tự động** (23/12/2026). Đang dùng mạng tính tiền theo dung lượng, pin yếu hay ổ gần đầy thì lần kiểm tự chạy để các gói lại cho lần sau, log ghi rõ vì sao. Lần kiểm hay cập nhật do người dùng bấm thì không phải đợi. Riêng việc sửa bộ gói cài dở và việc caramos-ota tự lên bản mới thì không bao giờ đợi kiểu này, vì mọi bản sửa khác đều đi qua hai đường đó.
- **Bản chỉ gồm gói cũng phải theo công tắc "Tự động cập nhật"** (24/12/2026, từ 1.7.0.1). Bản kiểu này không có migration nên lần kiểm hằng ngày tự cài luôn. Công tắc đang bật thì cài xong máy báo như mọi lần tự cập nhật, báo một lần, ghi rõ từ bản nào lên bản nào. Máy vừa cài xong thì lời báo đợi người dùng đóng màn hình chào và màn hình chọn giao diện của CaramOS Looks rồi mới hiện. Công tắc đang tắt thì sáu gói của `caramos-desktop` nằm chờ: Update Center mời cập nhật, bấm Cập nhật thì cài, bấm Để sau thì thôi. Số phiên bản lấy ở `/etc/caramos-release`, do `caramos-branding` ghi; gói dựng lại mà vẫn số cũ thì không chờ, cũng không báo. caramos-ota và các gói nhỏ (Fcitx 5, Veyon, plugin) vẫn tự lên, trừ khi một gói nhỏ kéo theo gói đang chờ. Có ba trường hợp không chờ công tắc: một trong sáu gói đang cài dở hay bộ gói bị hỏng (bước sửa lúc đầu đã thấy), máy chưa bàn giao xong, hoặc quản trị viên tự chạy `caramos-ota --check` trong terminal hay qua CaramOS Doanh nghiệp. Bấm Cập nhật mà các gói desktop không cài được thì báo lỗi. Nếu các gói đó phải chờ (chưa tới lượt, bản đang bị dừng ở 0%, không hỏi được trang CaramOS, hay chưa phải lúc thuận tiện) thì máy báo là đang chờ, kèm lý do. Riêng khi công tắc đang tắt mà bản bị dừng hay không hỏi được trang CaramOS, máy báo là chưa cài gì, và Trung tâm cập nhật sẽ báo khi bản được gửi lại để bạn bấm Cập nhật. Lần kiểm nào và lần bấm Cập nhật đó cũng ghi lại việc chờ này, nên lúc đăng nhập Trung tâm cập nhật không tự mở ra cho bản đó, tới khi bản được gửi lại. Cả hai trường hợp, máy giữ nguyên số phiên bản cũ. Chỉ có một ngoại lệ: `caramos-branding` đã cài xong còn một gói khác trong sáu gói thì chưa. Số phiên bản do chính `caramos-branding` ghi nên vẫn lên, và lần kiểm sau cài nốt phần còn lại mà không chờ gì. Nếu lần kiểm hằng ngày gặp đúng trường hợp này thì máy vẫn báo đã cập nhật, dù còn thiếu một gói.
- **Phát dần không khóa lâu bản sửa của caramos-ota.** Nếu cổng phát dần có lỗi khiến nó luôn trả lời "chờ", thì không máy nào nhận được bản sửa cho chính lỗi đó. Nên 100% nghĩa là không kiểm gì, và lỗi ở phần cổng chạy trên máy (tính nhóm, đọc file trạng thái của cổng) thì vẫn cho caramos-ota tự cập nhật ngay. Các bản cập nhật khác có cổng, và bước bàn giao, thì ngược lại: gặp lỗi là chờ (4.5). Máy chủ vừa trả lời từ 1 đến 99 mà máy chỉ không ghi lại được, như khi ổ đĩa đầy, thì caramos-ota theo đúng câu trả lời đó (23/12/2026); không có câu trả lời thì nó cập nhật ngay. Câu trả lời của máy chủ mà không dùng được thì không tính là lỗi kiểu này: nó theo luật ở ý sau (rà soát vòng 5). Riêng lệnh dừng thì mạnh hơn lỗi trên máy (22/12/2026): máy chủ trả 0% thì caramos-ota vẫn chờ, dù phần tính nhóm hay file trạng thái đang hỏng. Làm vậy không khóa mất bản sửa nào, vì bản sửa là một bản khác, có câu trả lời riêng của nó.
- **Không có câu trả lời dùng được thì chờ, nhưng có hạn** (tôi quyết). Mọi bản cập nhật có cổng (caramos-ota tự cập nhật, gói PPA, bước bàn giao) làm theo câu trả lời của máy chủ phát dần cho bản đó. Với bước bàn giao, "bản đó" luôn là bản bàn giao H_handover (4.5), không bao giờ là bản đang mang bước bàn giao (rà soát vòng 5). "Không có câu trả lời dùng được" gồm: lỗi mạng, mã HTTP khác 200, hay nội dung không đọc được hoặc sai dạng. Trang landing hỏng một nửa (trang lỗi HTML trả kèm mã 200, D1 lỗi) cũng thuộc loại này. Khi đó máy dùng câu trả lời gần nhất đã nhận; chưa từng nhận thì chờ, mã `rollout-unreachable`. Hỏi hụt được 14 ngày rồi thì máy cứ chạy, không đợi câu trả lời nữa. 14 ngày này đếm từ lần hỏi hụt đầu tiên sau câu trả lời dùng được gần nhất (sửa 22/12/2026: trước đây đếm từ lúc máy thấy bản đó lần đầu, nên một đợt phát kéo dài quá 14 ngày sẽ mở ra cho mọi máy đúng hôm trang landing sập). Thời gian tắt máy trước lần hỏi hụt đó không tính: phòng máy nghỉ Tết xong bật lại, lần hỏi đầu có hụt thì cũng chưa tự chạy. Riêng việc caramos-ota tự cập nhật thì đếm liền qua các bản (22/12/2026). Launchpad chỉ giữ caramos-ota mới nhất; nếu mỗi bản mới lại đếm từ đầu thì khi các bản ra cách nhau chưa tới 14 ngày, máy không vào được trang CaramOS sẽ không bao giờ cập nhật, và nếu chính phần hỏi có lỗi thì không bản sửa nào tới được máy. Có câu trả lời dùng được, hay caramos-ota đã là bản mới nhất, thì thôi đếm. caramos-ota đi trước theo cách này thì các gói PPA của bản đó đi cùng. Bước bàn giao chỉ đếm cho bản của nó, nên lúc nào cũng chờ đủ 14 ngày. Chỉ có một ngoại lệ: bản mà máy nghe được là 0% thì dừng trên máy đó, tới khi máy nghe được câu trả lời khác cho chính bản đó, hay có bản khác (22/12/2026). Coi "không liên lạc được" là "cho qua" thì hôm nào trang landing sập, một bản đang phát 5% sẽ thành 100%; còn chờ mãi thì khóa luôn bản sửa. Trường hợp xấu nhất là cổng không bao giờ đọc được máy chủ: khi đó bản sửa của caramos-ota tới chậm 14 ngày.
- **Mỗi bản CaramOS một tỷ lệ** (tôi quyết). Tỷ lệ gắn với một bản CaramOS (`x.y.z.n`) và áp cho mọi gói CaramOS của bản đó cùng lúc. Nhờ vậy, gói cấu hình đang phát 25% không thể kéo theo (qua `Depends`) một caramos-ota mới chỉ phát 5%. Launchpad chỉ giữ bản mới nhất của mỗi gói, nên máy chưa tới lượt giữ nguyên bản đang có. Bản không có dòng trên `/quan-tri` là 100% (anh quyết 21/12): máy chủ trả 100 cho bản đó, tức một câu trả lời bình thường chứ không phải thiếu câu trả lời. Chỉ bản bàn giao mới phát dần. Tỷ lệ đặt ở đâu: xem 4.10.
  - **Bàn giao vẫn phát dần khi nằm trong bản sau** (rà soát vòng 5). Mọi caramos-ota sau bản bàn giao đều mang bước bàn giao, và Launchpad chỉ giữ bản mới nhất. Nên một bản sửa nóng ra lúc bàn giao đang ở 5% sẽ tới mọi máy, kèm luôn bước bàn giao. Vì vậy bước bàn giao kiểm dòng của H_handover, không bao giờ kiểm dòng của bản đang mang nó: phần sửa của bản sửa nóng tới mọi máy ở 100%, như anh quyết, còn bàn giao bên trong vẫn phát dần cho tới khi dòng của H_handover lên 100%. Test: TC-HO-30.
- **Bản phát hành gồm những gói nào** (tôi quyết, giai đoạn 4a). Ở mỗi bản, script tăng phiên bản ghi vào caramos-ota danh sách các gói PPA của bản đó, kèm số phiên bản. Đường OTA chỉ nâng một gói PPA tới đúng số mà caramos-ota đang cài ghi trong danh sách. Danh sách được đọc sau khi caramos-ota tự cập nhật, nên các gói của một bản lên cùng lần kiểm với caramos-ota của bản đó; máy chưa tới lượt giữ caramos-ota cũ thì cũng giữ các gói cũ. Như vậy tỷ lệ chặn được cả các gói, thông qua việc tự cập nhật. Gói nào đổi riêng một mình (caramos-business, Veyon dựng lại) thì ra kèm một bản sửa nóng `x.y.z.n` của caramos-ota có ghi gói đó, như cách ra bản sửa hôm nay. Sáu gói của `caramos-desktop` mang đúng số của bản phát hành (4.9), nên danh sách chỉ ghi chúng "đi cùng bản này": được lên tới số của gói caramos-ota đang cài, và bản thử cũng khớp (22/12/2026). Trước khi cài, đường OTA cho apt chạy thử trước. Nó không cài khi lượt đó kéo theo caramos-ota hay một gói PPA vượt danh sách qua `Depends`, hoặc gỡ một gói mà danh sách không cho gỡ (22/12/2026).
- **Cập nhật hệ thống chạy nền hiện chỉ chừa ra caramos-ota, App Center và các gói driver NVIDIA,** nên vẫn tự nâng các gói PPA khác, đi vòng qua phát dần. Sửa thành: chừa ra mọi gói đến từ PPA CaramOS, để đường OTA ở trên lo hết. Gói Ubuntu hay Mint nào lên bản mới mà phải kéo theo một gói PPA thì cũng chờ (22/12/2026). Chỉ chờ khi gói PPA đó đang có trên máy và sẽ bị đổi. Gói PPA chưa có trên máy thì không bắt gói kia chờ, mà được cài cùng luôn: đường OTA không bao giờ cài thêm gói mới, nên nếu chờ thì chờ mãi, kể cả với bản vá bảo mật của Ubuntu (22/12/2026).
- **Gói CaramOS bị cài dở** (22/12/2026). Các gói của `caramos-desktop` đòi nhau đúng số phiên bản (`= version`), và dpkg giải nén chúng trong một lượt. Mất điện giữa lượt đó thì gói đã mới, gói còn cũ, gói đang giải nén thì nằm dở (`iHR`), có khi một file trong `/etc` của nó chỉ còn dưới tên tạm (4.5). Từ lúc đó apt từ chối cài mọi thứ trên máy, kể cả caramos-ota, mà `dpkg --configure -a` không sửa được. Nếu điện mất đúng lúc vừa xong một gói và chưa sang gói sau thì dpkg còn báo gói nào cũng đã cài xong; chỉ `apt-get check` mới thấy lỗi (đã thử với apt và dpkg của noble). Có bốn luật:
  - **Các gói khác hỏng kiểu gì, kể cả gói mà chính caramos-ota cần, thì caramos-ota vẫn phải tự lên bản mới được.** Mọi cách sửa khác đều có thể gửi sau, riêng đường này mất là hết cách. Khi apt từ chối, caramos-ota nhờ apt tải bản mới của mình về (apt đối chiếu file với danh sách có chữ ký của PPA), rồi cài đúng một file đó bằng dpkg. Gói đang hỏng mà caramos-ota trên máy vốn đã cần thì không cản được (`--force-depends`): bản đang chạy cũng đang phải dùng chính gói hỏng đó. Phải có luật này vì Ubuntu hay cập nhật `systemd`, `python3`, `pkexec`, và mất điện đúng lúc đó dễ gặp hơn là đúng lúc nâng gói CaramOS. Cũng vì vậy mà `Depends` của caramos-ota giữ nguyên từ 1.7.0: gói mới cần thêm là thứ duy nhất bản đang chạy không bảo đảm được, và lúc máy đang hỏng thì cả apt lẫn dpkg đều không kéo nó về. Bản sau cần thêm gì thì để ở `Recommends`, và caramos-ota phải chạy được khi thiếu. Chỉ có ba thứ giữ nó lại: chưa tới lượt, lệnh dừng, và việc có người tự giữ chính caramos-ota ở bản cũ (`apt-mark hold`).
  - **Mỗi lần kiểm sửa cả bộ, không sửa từng gói.** Máy xem trạng thái của dpkg và kết quả `apt-get check`, rồi chạy `apt-get --fix-broken install`, lần đầu dùng ngay các file apt đã tải, nên không có mạng vẫn sửa được. Gói nằm dở mà không thiếu gì (gói đứng riêng một mình, hay lần cài đầu tiên bị ngắt) thì cài lại bằng `--reinstall`: khi PPA vẫn để đúng số phiên bản máy đã ghi, `apt-get install` bảo "đã là bản mới nhất" rồi không làm gì. Việc sửa không chờ lượt, không hỏi trang landing, kể cả khi bản đó đang bị dừng: máy đã bắt đầu cài nó rồi, mà bản cũ thì PPA không còn.
  - **Việc sửa có giới hạn.** Lúc nào cũng cho apt chạy thử trước. Không gỡ gói nào, không đụng tới caramos-ota và App Center, không vượt danh sách, và chỉ lấy từ Ubuntu hay Mint những gì gói CaramOS cần. Máy còn có gói của người khác bị hỏng thì không thay đổi gì ngoài PPA; chương trình khác đang dùng apt thì để lần sau. Nếu muốn sửa mà phải làm quá các mức này thì máy không đổi gì, log ghi rõ vì sao. Riêng lúc bước bàn giao đang làm dở thì được làm rộng hơn một chút: gói nào đang hỏng cũng được lấy thêm thứ nó cần, kể cả gói của người khác, vì còn một gói hỏng là apt còn từ chối mọi thứ. Lúc đó vẫn không gỡ gói nào.
  - **PPA đã lên bản cao hơn danh sách** thì cả bộ vào cùng caramos-ota bản sau, ghi tên đủ trong một lệnh. Lúc đó caramos-ota không phải chờ lượt, trừ khi bản đó đang bị dừng ở 0%. Đây là cái giá của lệnh dừng trên những máy như vậy: tới khi có bản sửa, apt cũng từ chối mọi thứ khác, kể cả bản vá bảo mật.

  Có một trường hợp không giữ được: gói đứng riêng một mình (caramos-business) mà nằm dở thì lần cài nào của apt cũng kéo nó lên bản mới trên PPA, dù bản đó đang bị dừng.

  App Center không nằm trên PPA nào, nên được cài lại từ bản phát hành có chữ ký của nó, bằng dpkg, trước khi sửa bộ gói: App Center mà nằm dở thì apt cũng không cài được gì nữa. Gói đã giải nén mà chưa cấu hình xong, hay có script bị lỗi (`iU`, `iF`), thì `dpkg --configure -a` làm nốt; vẫn lỗi mãi thì gói nhận bản mới hơn có trong danh sách như một lần nâng bình thường. Nhờ vậy, một bản phát hành có script hỏng vẫn được bản sau sửa. Test: TC-OTA-12.
- **App mặc định mới:** nâng gói meta qua apt sẽ cài các app "khuyên cài" mới có trong bản đó, nhưng không cài lại app người dùng đã gỡ. Đó là cách một app mặc định mới tới được máy cũ. Còn app "khuyên cài" mà máy 1.x chưa từng có, và không phải mới ở bản đó, thì bước bàn giao không cài (`--no-install-recommends`, 4.5). Danh sách cho phép của công cụ so trạng thái máy ghi tên các app này.

**4.1.4 Các file caramos-ota đang có** (`Xsession.d` 85, 90 và 96, file mặc định gsettings `zz_caramos-ota`, thư mục `/usr/share/caramos-ota/xfce`, nguồn PPA và keyring...) vẫn nằm trong caramos-ota trong suốt các bản 1.x, và vẫn chạy y như hôm nay trên mọi máy. Máy 1.x nào cũng có caramos-ota (gói meta cần nó, và nó được đánh dấu cài thủ công), nên đây là bản duy nhất, các gói mới không chép lại. Các file này làm việc thật ở mỗi lần đăng nhập:
- `96caramos-login-actions` chạy hàng đợi theo người dùng, và mở khóa keyring khi máy tự đăng nhập (Zalo, Lark, trình duyệt giữ được đăng nhập; đây là bản sửa keyring cho phòng máy);
- `96caramos-cinnamon-effects` tắt hiệu ứng Cinnamon trên máy không có driver đồ họa;
- các script 85: thêm mục chuột phải "Mới" > "Thư mục" cho Nemo, làm chữ dưới biểu tượng desktop dễ đọc hơn, và cho Firefox nhận màn hình cảm ứng (H-1264).

File mặc định gsettings không cần đổi: `zz_caramos` đứng sau `zz_caramos-ota` nên thắng. Các file này chỉ chuyển sang gói mới ở 2.0. Trong 1.x, không đường dẫn file nào được nằm trong cả caramos-ota lẫn gói mới; CI so danh sách file để kiểm. Tên lệnh cũng vậy: `caramos-restore-look` đã là lệnh "Khôi phục giao diện CaramOS" của caramos-ota trên Xfce (4.3).

### 4.2 Mỗi loại thay đổi đi đường nào

- **File của mình:**
  - Đặt trong `/usr/share/caramos/`. Chỗ nào cần đường dẫn trong `/etc` thì đặt symlink.
  - Chỗ nào trên máy cũ đang là **thư mục thật** thì không bao giờ đặt symlink vào đó; dùng đường dẫn mới đứng trước trong thứ tự tìm. dpkg không thay thư mục bằng symlink, mà cũng không báo lỗi (sửa 22/12/2026, đã thử): nó giữ nguyên thư mục và coi như cài xong, nên symlink thiếu mà không ai biết.
  - Không đặt gì vào `/usr/local`, vì gói `.deb` không được đặt file ở đó; chương trình phụ nằm trong `/usr/libexec/caramos/` (22/12/2026).
  - Css của màn đăng nhập thì GTK chỉ đọc trong thư mục nhà của tài khoản chạy màn đó. Gói đặt css ở `/usr/share/caramos/greeter/`, và một file `tmpfiles.d` tạo symlink sang, nên dpkg không sở hữu gì trong thư mục nhà đó (22/12/2026).
  - Mọi script của gói dùng `$DPKG_ROOT` cho đường dẫn, để test được mà không cần root.
- **File của gói khác,** theo thứ tự ưu tiên:
  1. đặt một file thay thế ở thư mục được đọc trước;
  2. dùng cơ chế adjustments của Mint, cho logo, âm thanh, mục menu. mintsystem áp lại các adjustments lúc khởi động và khi trigger của nó chạy. Trigger đó không theo dõi `/usr/share/icons`, nên `caramos-branding`, gói mang logo, thêm trigger ở đó và áp lại khi một theme biểu tượng cập nhật. File `.overwrite` của mình phải chép lại mẫu đường dẫn đích của Mint đúng từng ký tự: công cụ của Mint chỉ cho file sau thắng khi hai dòng có cùng một đích viết y hệt nhau, còn hai mẫu khác nhau cùng trúng một file thì dòng trước thắng (đã thử ngày 22/12/2026). Từ trước tới nay, máy nào cũng bị logo Mint đè lên icon `start-here` của CaramOS ngay lần khởi động đầu;
  3. viết applet riêng;
  4. cuối cùng mới vá code, theo cách dpkg biết và tự áp lại khi Cinnamon cập nhật.

  Không còn sửa thẳng file của gói khác sau lưng dpkg.
- **Giá trị mặc định:**
  - Khóa nào có schema thì vào file mặc định gsettings.
  - Phím tắt tùy chỉnh (`custom0..2`: phím chụp màn hình, phím clipboard) nằm ở những đường dẫn mà file mặc định gsettings **không đặt được** (đã kiểm). Các khóa này ở lại cơ sở dữ liệu dconf hệ thống, đi trong một file mới của `caramos-settings-cinnamon`, `01-caramos-shortcuts` (cả ba phím đều là của Cinnamon). Đổi 22/12/2026: trước đó tên là `50-caramos-*`. dconf lấy file có tên xếp sau cùng, nên file `50-` sẽ lặng lẽ đè lên file `02-` hay `03-` mà quản trị máy đã sửa.
  - Bước bàn giao xóa các file cũ `00–03` có checksum đã biết.
  - `dconf update` chỉ chạy khi không có phiên đăng nhập nào: trong lúc bàn giao (chạy lúc khởi động), hoặc ở lần khởi động sau.
- **Cài đặt riêng của người dùng đã có:** dùng bộ chạy theo người dùng.
- **Cài và gỡ app:** gói meta lo phần cài. Phần gỡ xem mục 4.6.
- **Dịch vụ:** cho vào gói, bật khi gói được cấu hình lần đầu bằng `deb-systemd-helper`, chạy từ lần khởi động sau (22/12/2026: đoạn script mà `dh_installsystemd` tự thêm nhìn vào máy đang chạy, không qua `$DPKG_ROOT`).
  - **Dịch vụ của gói khác mà CaramOS tắt sẵn** (22/12/2026): `cups-browsed`, `kerneloops`, `fwupd-refresh.timer`, và `ModemManager` trên bản Xfce. Trước đây chưa tài liệu nào nhắc tới, mà ISO dựng từ gói không chạy migration, nên thiếu phần này thì chúng chạy lại hết.
  - `caramos-settings-common` tắt chúng một lần, lúc được cấu hình lần đầu trên máy dựng bằng gói (sổ migration có ghi như vậy, 4.1.2), và bật lại khi gói bị gỡ. Trên máy 1.x bàn giao sang thì gói không đụng tới dịch vụ nào: migration đã tắt rồi, và có thể người dùng đã bật lại một cái.
- **Sửa dữ liệu một lần:** một bước của bộ chạy, hoặc script của gói.
- **Việc chỉ lúc dựng ISO:** giữ ở bước dựng ISO.
- **28 mục lỗi thời:** bỏ.

### 4.3 Bộ chạy bước theo người dùng

Hôm nay 42 migration ghi cài đặt theo người dùng: bố cục panel, giá trị applet, phím tắt, xfconf, hồ sơ Fcitx, lối tắt, mimeapps. Giá trị mặc định của hệ thống không tới được người đã có giá trị riêng, nên cần bộ chạy này.

- **Mỗi bước chỉ đổi giá trị còn đúng mặc định cũ của CaramOS.** Danh sách mặc định cũ được sinh tự động.
- **Chạy bằng chính người dùng, lúc đăng nhập, trước khi desktop lên,** từ file riêng `97caramos-user-steps` trong `caramos-settings-common`, ở mọi lần đăng nhập.
  - File này chạy sau `96caramos-login-actions` của caramos-ota, nên hàng đợi của người dùng luôn được chạy xong trước.
  - Không gộp vào 96 được: 96 chỉ làm việc khi máy tự đăng nhập hoặc khi có việc trong hàng đợi, còn bộ chạy phải chạy ở mọi lần đăng nhập.
  - File này chỉ dùng shell để so số lớn nhất trong thư mục các bước với mốc của người dùng, nên khi không có gì mới thì không tốn thời gian đăng nhập.
- **Chưa biết chắc ai là ai thì chờ** (22/12/2026). Máy đã có gói nhưng bàn giao chưa xong (chưa có `accounts.json`, chưa có dấu xong, sổ cũng không phải do gói tạo), hoặc `accounts.json` không đọc được, thì tài khoản chưa có mốc được để yên: không chạy bước nào, không ghi mốc. Nếu không, tài khoản cũ sẽ bị đánh dấu nhầm là tài khoản mới.
- **Root không bao giờ ghi vào thư mục nhà.** Làm vậy không an toàn, và thư mục nhà mã hóa còn chưa được mở khi người đó đăng xuất. Thiết kế cũ có chỗ này sai, vòng 3 đã sửa.
- **Tài khoản đã có lúc bàn giao:** bước bàn giao ghi danh sách uid vào `/var/lib/caramos/accounts.json`, nằm ngoài mọi thư mục nhà. Ở lần đăng nhập sau, 96 đã chạy xong các việc còn chờ trong hàng đợi của người đó. Bộ chạy (bằng chính người dùng) đặt mốc ở "bước nền", vì mọi việc migration đã làm đều đã có trong tài khoản, rồi chạy các bước sau mốc đó. "Bước nền" là bước đứng ngay trước bước đầu tiên mà migration tương ứng chưa chạy trên máy này: migration bị bỏ qua vì bàn giao vừa xong trong cùng lần cập nhật thì chưa sửa tài khoản nào, nên bước của nó vẫn phải chạy (23/12/2026).
- **Tài khoản mới:** không có trong danh sách và chưa có mốc thì được đánh dấu "đã xong hết". Trừ một trường hợp: thư mục nhà đã có dấu vết CaramOS từ trước bàn giao (`~/.config/dconf/user` hoặc `~/.local/state/caramos/login-actions.json` có ngày ghi trước dấu xong `/var/lib/caramos/handover-done`) thì coi là tài khoản đã có lúc bàn giao. Phải xét ngày ghi chứ không chỉ xét file có hay không: ở lần đăng nhập đầu của tài khoản mới, các file 96 của caramos-ota chạy ngay trước bộ chạy và có thể tạo chính các file này (`96caramos-cinnamon-effects` ghi dconf trên máy không có driver đồ họa). Máy dựng bằng gói hay máy chuyển sang thì so với ngày tạo sổ (4.1.2); trên máy chuyển sang, tài khoản như vậy được xử lý theo chế độ chuyển máy. Tài khoản mạng (SSSD, LDAP) không nằm trong `/etc/passwd` nên bước bàn giao không liệt kê được, nhưng lúc họ đăng nhập thì bộ chạy xem được thư mục nhà.
- **Chế độ chuyển máy Mint:** danh sách ghi các tài khoản có sẵn trên máy Mint với chế độ `converted`. Lần đăng nhập đầu sau khi chuyển, bộ chạy làm 3 việc:
  1. lưu bản sao cài đặt vào `~/.local/share/caramos/before-caramos/`: các giá trị dconf của riêng tài khoản (`dconf dump /` chạy thường thì in cả giá trị của hệ thống, nạp lại là ghim luôn mặc định của CaramOS, nên lệnh này chạy với một hồ sơ chỉ có `user-db:user`; 22/12/2026), các file xfconf, và hai thư mục giữ phần tử panel nằm ngoài dconf và xfconf, là `~/.config/cinnamon/spices/` (cài đặt applet, gồm cả app ghim trên thanh tác vụ) và `~/.config/xfce4/panel/` (cài đặt Whisker và các nút mở app), cùng bộ gõ của chính tài khoản đó: `~/.xinputrc`, `~/.config/fcitx5/` và các mục tự chạy của ibus hay Fcitx (23/12/2026);
  2. đặt lại các khóa và kênh mà CaramOS có mặc định, và dời hai thư mục kia sang chỗ khác, để tài khoản mang giao diện CaramOS. Không dời thì Cinnamon dùng lại file cài đặt cũ của applet, và panel vẫn giữ các app ghim của Mint. Tài liệu và dữ liệu app không bị đụng tới;
  3. đánh dấu xong.

  Bộ gõ tiếng Việt cũng đổi (23/12/2026): Fcitx 5 với Lotus thay cho bộ gõ đang dùng như Bamboo hay Unikey, bộ gõ cũ vẫn nằm trong máy. Các dòng trong `~/.profile` của người dùng chỉ được đọc, không bao giờ bị sửa; với tài khoản như vậy, một đoạn chạy lúc đăng nhập đặt lại các giá trị của CaramOS sau khi `~/.profile` đã chạy.

  Ai còn gõ tiếng Trung, tiếng Nhật hay thứ tiếng khác thì giữ bộ gõ của mình, vì Lotus chỉ gõ tiếng Việt (23/12/2026). Người dùng Fcitx 5 có Lotus thay cho Unikey hay Bamboo, các bộ gõ khác còn nguyên. IBus không chạy chung với Fcitx được, nên tài khoản nào đang có bộ gõ tiếng khác trong IBus thì vẫn dùng IBus, và Fcitx không tự chạy ở tài khoản đó. Tài khoản chưa chuyển được, kể cả khi đã thử đủ ba lần, cũng gõ tiếp bằng IBus như trên Mint nếu một file của tài khoản có ghi IBus (`~/.xinputrc`, `~/.profile` hoặc `~/.xprofile`). Tài khoản gõ bằng Lotus khi IBus chỉ có trong danh sách của Cinnamon hay của chính IBus, hoặc khi không ghi được vào thư mục nhà hai mục khởi động dùng để Fcitx không tự chạy.

  Thư mục nhà giữ lại từ một bản CaramOS trước có thể đang dùng một giao diện của CaramOS Looks; từ 1.6.0, tài khoản mới nào cũng có một giao diện như vậy. Thiết lập của tài khoản đó vẫn được cất bản sao, nhưng không bị đặt lại, vì thanh tác vụ, theme và file CSS mà phần mở rộng của Looks nạp đi liền với nhau: đặt lại thì thanh tác vụ về mặc định mà CSS vẫn là của giao diện kia. Sau đó bộ chạy cập nhật tài khoản này như mọi tài khoản CaramOS cũ (23/12/2026).

  Tài khoản đã qua lần chuyển máy nào thì nhận ra bằng một mã, không bao giờ bằng ngày giờ của file: `accounts.json` mang một `id` ngẫu nhiên, chuyển xong thì mã đó được ghi vào mốc, và bản sao đã lưu cũng giữ mã đó. Mốc giữ lại mọi mã đã ghi: hai hệ điều hành dùng chung một thư mục nhà thì mỗi bên chuyển tài khoản một lần, không phải lần nào đổi qua lại cũng chuyển (23/12/2026). Mốc hay bản sao mang mã khác (thư mục nhà giữ lại từ một bản CaramOS trước) thì không tính, bản sao cũ được giữ dưới tên khác. Nếu so ngày giờ, máy có đồng hồ chạy chậm sẽ chuyển lại tài khoản ở mọi lần đăng nhập. Lúc chuyển máy, `accounts.json` được ghi trước khi các gói CaramOS cấu hình xong, để không tài khoản nào kịp đăng nhập khi chưa có tên trong danh sách (22/12/2026). Khi việc chuyển máy chưa xong (còn file `/var/lib/caramos/converting`) thì bộ chạy chờ: chuyển tài khoản lúc mới có một nửa số gói thì nó bị đánh dấu là đã xong. Xong rồi bộ chạy vẫn chờ tới khi máy khởi động lại, vì trước đó các file dconf mới và dịch vụ của Lotus chưa được dùng (23/12/2026).

  Lệnh `caramos-restore-mint-look` (sau này là một nút trong Tùy biến) trả lại giao diện cũ từ bản sao, cả hai thư mục, ở lần đăng nhập sau. Bộ gõ cũ của người đó cũng trở lại, và bộ gõ của CaramOS không tự chạy cho tài khoản đó nữa (23/12/2026). Lotus chỉ ở lại khi hồi dùng Mint tài khoản chưa có bộ gõ, hoặc khi bộ gõ cũ không còn trên máy (Fcitx 4 bị gỡ lúc chuyển vì xung đột với Fcitx 5). Máy Linux Mint Cinnamon nào cũng cài sẵn IBus nhưng chỉ có bố cục bàn phím, nên IBus chỉ được tính là bộ gõ của tài khoản khi một file của tài khoản có ghi IBus, hoặc khi người dùng đã thêm một bộ gõ trong IBus hay trong danh sách của Cinnamon; bản Xfce không có IBus. Nếu lần chuyển tài khoản trước đó còn dở dang thì trả lại xong, lần chuyển ấy cũng được coi là kết thúc, để tài khoản không bị chuyển lại ngay trong lần đăng nhập đó (23/12/2026). Trước khi trả lại, cài đặt đang dùng được cất vào `before-mint-look/`, cạnh bản sao kia. File mà CaramOS Looks đã đặt vào thư mục nhà cũng được dời vào đó, vì bản applet riêng và `gtk.css` của nó sẽ hiện ra trên giao diện Mint. Gói CaramOS vẫn còn trên máy, nên khóa nào CaramOS có đặt mặc định mà người đó chưa từng đổi thì được ghi thẳng giá trị mặc định của Mint cho riêng tài khoản; trên Xfce, file `~/.config/caramos/mint-look` giữ cho phiên của tài khoản đó không đọc thư mục mặc định của CaramOS (23/12/2026). Không dùng tên `caramos-restore-look`, vì tên đó đã là lệnh "Khôi phục giao diện CaramOS" của caramos-ota trên Xfce, làm việc ngược lại.
- **Không bao giờ tự đổi giao diện mới cho máy 1.x.** Máy cũ chỉ được mời. Không bước nào ghi hay đặt lại `enabled-extensions` và những gì nằm trong `~/.config/caramos/look`: từ 1.6.0, tài khoản nào cũng có `caramos-look@caramos` trong danh sách đó. Bảng mặc định cũ được tạo tự động có giá trị này, nhưng đặt lại nó là tắt luôn CaramOS Looks (23/12/2026).

### 4.4 Bản vá Cinnamon

**Vá những gì** (sửa 22/12/2026, đã đối chiếu với file của Mint khi viết kế hoạch 2d). `caramos-settings-cinnamon` vá bảy file của `cinnamon-common` và file `change-background.nemo_action` của Nemo, mục này chỉ hiện trong phiên Cinnamon. Hai file của lịch âm vá cả hai, hoặc không vá file nào. Không có bản vá cho độ cao vùng rê chuột ở khay: nút khay của chính Cinnamon đã cao bằng panel (bản 6.6.4 trên ISO 1.5.4 cũng vậy, không phải từ 6.6.9 mới có), còn chỗ mà caramos-ota "sửa lại" vốn do hook 0170 viết vào. Hook đó còn giới hạn icon khay ở 16 px; lần Cinnamon cập nhật đầu tiên nào cũng xóa mất giới hạn này, và ISO mới không có nó nữa. mintreport có ở cả hai bản, nên hai bản vá của nó nằm trong `caramos-settings-common`. `caramos-settings-xfce` dùng cùng cách này cho ba file plugin của panel Xfce (`X-XFCE-Internal=true`) và ẩn file `goa.monitor` của gvfs; `caramos-settings-cinnamon` ẩn danh sách hình nền `linuxmint.xml` của Mint.

- Cái gì chuyển được thành applet riêng thì chuyển.
- Phần còn lại vá theo kiểu dpkg biết: file gốc của Cinnamon luôn được giữ riêng. Mỗi khi Cinnamon cập nhật, bản vá được dựng lại từ file gốc mới. Bản vá không khớp thì dùng file gốc, không bao giờ để màn hình đen. Sửa lại sau khi viết và rà soát kế hoạch 2b (22/12/2026):
  - Trigger phải theo dõi tên file đã chuyển hướng (`<đường dẫn>.real`): dpkg không kích hoạt trigger đặt trên một đường dẫn đang bị chuyển hướng.
  - Trên máy 1.x, file đã bị vá sẵn tại chỗ, nên lúc đầu `*.real` chưa phải file của Cinnamon. Gói đưa những dạng cũ đã biết về đúng nội dung dpkg ghi, rồi mới vá. Dạng chưa biết thì để nguyên, tính năng vẫn chạy, tới khi Cinnamon cập nhật hoặc bước bàn giao cài lại (4.5); trong lúc đó, gỡ gói thì file trở về vẫn là file đã vá.
  - Những chỗ sửa cần nhau (hai file của lịch âm) thì cùng áp, hoặc không áp cái nào.
  - Gói chỉ đụng tới file do chính nó chuyển hướng. Năm đường dẫn có chuyển hướng *nội bộ máy* do migration tạo ra; gói nhận lại đúng năm chỗ đó theo tên. Chuyển hướng do quản trị máy tự đặt thì để yên, có một dòng log.
  - Mọi chuyển hướng, kể cả của các file tên hệ điều hành (4.1.1), được tạo lúc cấu hình gói, không bao giờ trong preinst, và được gỡ trong prerm và postrm. Gói không bao giờ mang một file nằm ngay tại đường dẫn nó chuyển hướng. Gói bị ngắt trong preinst thì dpkg không giữ lại script nào của gói, nên chuyển hướng tạo ở đó có thể nằm lại mãi. File ở đường dẫn gốc chỉ được thay bằng cách đổi tên, và mọi file đều được ghi hẳn xuống ổ trước khi nhận tên, nên mất điện lúc nào cũng vẫn đọc được file. Nếu bản cất riêng vẫn bị rỗng hay hỏng sau khi mất điện thì không bao giờ chép nó đè lên file đang dùng; lần cập nhật sau của gói chủ sẽ mang bản tốt về.
- Một bước kiểm áp thử mọi bản vá vào Cinnamon mới nhất của Mint, và báo ngay khi không khớp. Đổi (anh quyết 21/12): bước này chạy mỗi ngày bằng `.github/workflows/cinnamon-patches.yml` trên `main`, không chạy trong CI của PR; bản vá không khớp thì mở issue. Trước mỗi lần tải lên, các bước phát hành xem lần chạy mới nhất (mục 8).
- **Máy nào thì ai vá** (22/12/2026). Trên máy 1.x, trigger của caramos-ota (`cinnamon_patches`) vẫn vá bảy chỗ trong file của Mint như hôm nay. Nó không vá chỗ nào nữa khi `caramos-settings-cinnamon` đã chuyển hướng một file bất kỳ trong bảy chỗ đó, hoặc khi máy chạy bằng gói (sổ ghi máy được dựng bằng gói, 4.1.2, hay có dấu bàn giao xong, 4.5). Phải có cả hai: điều kiện đầu lo máy bàn giao dở, chưa kịp ghi dấu xong; điều kiện sau lo máy đã gỡ `caramos-settings-cinnamon`, máy đó phải giữ file của Mint (A4). Vì vậy `caramos-settings-cinnamon` mang cả bảy chỗ vá trong cùng một lần.

### 4.5 Bàn giao máy 1.x

**Trước bàn giao:** máy chạy như hôm nay.

**Bàn giao ra ở bản nào:** bản chỉ OTA 1.7.0.n, sau 1.7.0 (anh quyết, 20/12), không cần ISO.

**Lúc nào chạy:** bước bàn giao không chạy khi có người đang dùng máy. Nếu lúc đó có người đăng nhập, lần cập nhật tự động để dành bước này cho lần khởi động sau, chạy trước màn đăng nhập (đường "cập nhật lúc khởi động" đang có). Chạy tay từ Update Center thì chạy ngay và đề nghị khởi động lại. File khai báo của bước này ghi `caramos-settings-common` là gói thay cho nó, nên máy dựng bằng gói hay đã bàn giao xong không chạy và cũng không được mời chạy bước này (23/12/2026).

**Tải trước.** Đường cập nhật lúc khởi động hôm nay tải gói ngay lúc khởi động (giới hạn 15 phút, dịch vụ được chờ tới 40 phút), mà `caramos-branding` kéo theo `caramos-artwork`, gói chứa theme, icon và font (22/12/2026; tải khoảng 6 MB, nhưng phải giải nén hơn 46.000 file nhỏ). Vì vậy lần kiểm hằng ngày tải sẵn các gói của bước bàn giao trong lúc máy đang dùng (`apt-get --download-only`, sau khi đã kiểm lượt phát dần và dung lượng ổ). Lúc khởi động, bước bàn giao chỉ cài từ chỗ đã tải về. Thiếu gói thì "chờ" với mã `not-downloaded`, không bao giờ tính là lỗi. Mạng trường chậm, hay không có mạng lúc khởi động (bài học của máy 1.0.16), không bao giờ giữ màn đăng nhập. Đường cập nhật lúc khởi động đang có thì chờ mạng, làm mới danh sách apt và tự nâng caramos-ota trước, nên lần khởi động chỉ còn mỗi bước bàn giao đi một đường riêng, không làm các việc đó. Khi gói đã tải đủ, máy dành nhiều nhất 30 giây để hỏi lại lượt phát dần một lần nữa: 10 giây chờ mạng, 20 giây chờ câu trả lời. Không có câu trả lời thì theo câu trả lời gần nhất (23/12/2026).

**Mất điện giữa chừng thì lo gõ tiếng Việt trước** (23/12/2026). Khi `caramos-settings-common` đã giải nén mà chưa cấu hình xong, các file cũ được nhận lại chỉ còn ở tên `<file>.caramos-adopt`, trong đó có file của bộ gõ và `/etc/dconf/profile/user`. Ai đăng nhập lúc đó sẽ không gõ được tiếng Việt. Vì vậy trước khi gọi apt, bước bàn giao ghi file `/var/lib/caramos-ota/handover-begun`. Chừng nào file này còn, lần khởi động nào cũng làm hai việc trước màn đăng nhập, và trước mọi câu hỏi khác (pin, chỗ trống, mạng, lần lỗi trước, số lần đã thử, công tắc tự động cập nhật):
- file nào thiếu ở tên thật thì được chép lại từ bản đang cất. Việc này không cần apt và gần như không tốn thời gian. Sau đó, khi gói cấu hình xong, file của gói thay bản chép, trừ khi có người đã sửa bản chép;
- sửa bộ gói bằng những file apt đã tải. Chỉ phiên chạy thử từ USB, overlayroot, apt đang bận hay pin dưới 10% mới hoãn việc này.

Rồi bước bàn giao chạy nốt một mình, không cần mạng. Các thay đổi khác của bản cập nhật đi đường thường lệ sau đó. Khởi động ba lần mà vẫn chưa xong thì Update Center mời người dùng cập nhật, còn các file bộ gõ vẫn được chép lại ở mỗi lần khởi động.

File đó còn giữ số phiên bản trước lúc bàn giao (23/12/2026). `caramos-branding` ghi số mới vào `/etc/caramos-release` ngay giữa lúc cài, nên khi bàn giao chưa xong, phần đếm máy hằng ngày báo số cũ lấy từ file này, kèm lý do chưa xong. File không cho biết số cũ thì hôm đó không đếm máy này.

**Các bước:**
1. **Đã xong thì thoát.** Bước bàn giao thoát ngay khi máy được dựng bằng gói (sổ ghi máy được tạo bằng gói, 4.1.2), hoặc khi đã có dấu xong `/var/lib/caramos/handover-done`. Bước 5 ghi dấu này sau cùng.
   - Không dựa vào việc máy đã có gói cấu hình chung: bàn giao bị ngắt sau bước 3 thì máy đã có gói nhưng chưa làm bước 4 và 5. Máy đó sẽ không bao giờ xóa các file dconf cũ (giá trị trong đó thắng mặc định mới), cũng không ghi danh sách tài khoản.
   - Bước 3 đến 5 chạy lại được an toàn, nên bàn giao bị ngắt chỉ cần chạy lại.
2. **Kiểm lượt phát dần, dung lượng ổ và bản desktop,** trước khi gọi apt. Lượt phát dần tính theo dòng của chính bản bàn giao, H_handover: bản CaramOS đầu tiên mang bước này, ghi thành hằng số `HANDOVER_RELEASE` trong migration bàn giao lúc thêm bước. Không bao giờ dùng dòng của một bản sau có mang bước này (4.1.3, rà soát vòng 5). Bàn giao đã bị dừng ở 0% thì bản sửa phải mang số bàn giao mới (22/12/2026): bản sửa đặt `HANDOVER_RELEASE` bằng số của chính nó, nên có dòng 5% riêng và 14 ngày riêng. Kéo dòng cũ lên lại thì sẽ bỏ sót những máy đã nghe 0% rồi không vào được trang CaramOS nữa. Máy nào đã cài dở thì làm cho xong, dù dòng đang ở mức nào và dù đã tắt tự động cập nhật: lệnh dừng không được để máy nửa cũ nửa mới (23/12/2026). Chưa tới lượt hoặc thiếu chỗ thì "chờ", kèm lý do. Sai bản desktop thì ghi lỗi rõ ràng vào log và không đụng gì. Cách nhận bản desktop (23/12/2026): `/etc/linuxmint/info` ghi một bản khác Cinnamon và Xfce thì từ chối; nếu máy chỉ có một trong hai gói `mint-info-cinnamon` và `mint-info-xfce` thì theo gói đó, vì máy nào có Cinnamon cũng được caramos-ota ghi tên Cinnamon; còn lại thì theo file.
3. **Cài gói meta, không kéo app "khuyên cài".** Riêng gói meta vẫn có thể kéo app đã gỡ về, vì nó cần `mint-meta-<bản>`. Phần lớn app không nằm trong gói đó (Lịch, VLC): gỡ đi thì `mint-meta-<bản>` vẫn còn, máy nhận đủ các gói và không app nào quay lại. Một số app thì có: `bulky` trên Cinnamon, `mugshot` và mười gói thêm cho thanh tác vụ như `xfce4-verve-plugin` trên Xfce, `mintbackup` và `mintstick` trên cả hai. Gỡ một app như vậy thì `mint-meta-<bản>` cũng bị gỡ theo, và apt sẽ cài lại cả hai (đã thử với danh sách gói của hai ISO 1.5.4). Khi chỉ vì gói meta mà máy phải cài thêm thứ đang không có, hay khi riêng gói meta không cài được, bước này cài các gói cấu hình và gói nhận diện, bỏ gói meta và ghi một dòng vào log (23/12/2026). Có một gói vẫn quay lại: `xfce4-whiskermenu-plugin`, vì `caramos-settings-xfce` cần nó; thanh tác vụ của ai cũng giữ nguyên. Bản Xfce còn cài thêm `caramos-gtk-trim` như trên ISO: máy 1.x chưa từng có gói này nên không phải do ai gỡ, và nó giúp máy 2 GB đỡ tốn RAM. Không gói nào cần nó, nên PPA chưa có hay apt không cài được thì vẫn bàn giao, chỉ thiếu gói này (24/12/2026). Gói nhận lại file mà migration đã ghi:
   - **Ngoài `/etc`:** ghi đè, nội dung giống hệt.
   - **Trong `/etc`, khớp checksum:** đổi tên file cũ rồi mới thay. dpkg dừng giữa chừng thì trả lại file cũ. Mất điện thì file có thể chỉ còn ở `<file>.caramos-adopt`, và `dpkg --configure -a` không làm nốt được gói như vậy: bước sửa cả bộ gói làm việc đó (4.1.3), trước khi bước bàn giao chạy lại (22/12/2026).
   - **Trong `/etc`, người dùng đã sửa:** giữ nguyên, ghi log, bản mới nằm ở `.dpkg-dist`. Riêng file dconf thì bản đó được dời sang `/var/lib/caramos/set-aside/`, vì dconf đọc mọi file trong thư mục, để cạnh nhau thì bản của gói sẽ thắng bản người dùng sửa (22/12/2026). File trong `/etc/skel/` cũng được dời như vậy, vì tài khoản mới chép mọi file có trong thư mục này (23/12/2026).
   - Bảng checksum lấy từ mọi migration và mọi ISO đã phát hành (1.0.x, 1.3.x, 1.4.0, 1.5.x, 1.6.x), cộng ISO 1.7.0.
   - Nguồn Lotus giữ đường dẫn cũ và được nhận lại cùng cách, nên máy không bao giờ có hai nguồn Lotus.
   - File của gói khác mà CaramOS đã sửa (bảng cuối 4.1.1, anh quyết 21/12): cài file thêm vào trước, rồi trả bản gốc.
   - File của gói khác còn ở một dạng vá chưa biết (4.4): bước này cài lại gói chủ (`cinnamon-common`, `nemo-data`...), nếu kho còn đúng phiên bản đang cài hoặc đã tải sẵn cùng các gói khác. Không thì lần cập nhật sau của gói chủ sẽ mang file sạch về (22/12/2026). Gói nào cần cài lại thì tìm ra từ ban ngày, dựa vào bảng nằm trong gói đã tải, vì lúc khởi động có thể không có mạng (23/12/2026).
   - Trong các thư mục icon, con trỏ, font và theme, file nào khác với file của `caramos-artwork` thì được cất vào `/var/lib/caramos/set-aside/` từ ban ngày, trước khi dpkg ghi đè (23/12/2026).
   - **Bàn giao chưa xong thì không lệnh `autoremove` nào được gỡ mất gói của CaramOS** (23/12/2026). apt giải nén `caramos-artwork` đầu tiên và gói meta sau cùng. Nếu chỉ yêu cầu cài gói meta, apt ghi cho các gói còn lại dấu "cài tự động"; khi mất điện giữa chừng hoặc cài bị lỗi, chưa gói nào cần tới chúng nên `autoremove` sẽ gỡ. Vì vậy lệnh cài gọi tên từng gói kèm phiên bản, và apt không bao giờ ghi dấu đó. Cuối bước, máy đánh dấu "cài thủ công" cho các gói cấu hình, branding, gói meta và caramos-ota (phòng khi máy đã có sẵn một gói trong số đó), rồi trả cho `caramos-artwork` dấu "cài tự động" như trên ISO mới, vì `caramos-settings-common` cần gói này. Ngoài ra còn một lớp chặn thứ hai: khi bàn giao chưa xong, lần dọn dẹp hằng tuần của caramos-ota bỏ qua `autoremove`, và mỗi lần khởi động, máy đánh dấu lại những gói đã có. Gói nào sau khi mất điện mới chỉ nằm trong nhật ký riêng của dpkg thì apt chưa đánh dấu được; log ghi rõ tên các gói đó.
   - **Lệnh khởi động bị lỗi thì bàn giao vẫn không tính là lỗi** (22/12/2026). Lúc được cấu hình, `caramos-branding` dựng lại initrd, và trên máy Mint chuyển sang thì ghi lại cả menu khởi động. `/boot` đầy thì các lệnh này lỗi. Bình thường, `update-initramfs` gọi trong script của gói để việc lại cho trigger của dpkg, lỗi ở đó sẽ làm apt dừng, và bước bàn giao trên những máy như vậy cũng lỗi theo. Vì vậy gói chạy thẳng các lệnh, ghi nguyên nhân vào log (`/var/log/apt/term.log` và journal) rồi vẫn cấu hình xong. Initrd và menu cũ còn nguyên, bản sau của gói sẽ thử lại. Lần dựng lại initrd sau bước 4 cũng làm như vậy. Người dùng không thấy gì khác, và bước bàn giao tính là xong. Còn `/boot` trống dưới 32 MB thì bước này đã chờ từ trước với mã `disk`. `/boot` chỉ đọc cũng vậy: hình nền của menu khởi động nằm ở đó nên `caramos-branding` dừng trước khi giải nén, và để tới lúc ấy mới biết thì bàn giao bị tính là lỗi (23/12/2026).
4. **Dọn các file sót của CaramOS mà gói đã thay** (file mặc định `99_caramos` cũ, các file trong `/etc/xdg/caramos-xfce`, các file dconf `00–03`), nếu checksum khớp. Chỉ xóa những đường dẫn có trong một danh sách riêng, viết và soát bằng tay (`leftovers.txt`). Bảng checksum không bao giờ đủ để xóa, vì trong đó có cả những file phải ở lại, như `/etc/default/grub` (22/12/2026). Danh sách đi theo gói ghi cả điều kiện của từng nhóm (`# when:`): file của desktop thứ hai được giữ chừng nào máy chưa có gói cấu hình của desktop đó (23/12/2026). Khi dpkg không trả lời được file nào thuộc gói nào thì lần chạy đó không xóa gì (23/12/2026). Rồi biên dịch schema và chạy `dconf update`.
5. **Ghi danh sách tài khoản đã có, rồi ghi dấu xong.** Không ghi gì vào thư mục nhà. Hết chỗ trống ở bước này thì cũng là "chờ" với mã `disk`: lần kiểm hay lần khởi động sau làm nốt (23/12/2026).

**Kết quả "chờ":**
- Không tính là lỗi, không báo người dùng, phiên bản không tăng, lần kiểm sau thử lại.
- Có sẵn các lý do: `overlayroot`, `disk`, `apt-busy`, `ota-busy`. Thêm mới: `rollout` (chưa tới lượt), `rollout-unreachable` (không có câu trả lời dùng được từ máy chủ), `not-published` (gói chưa lên PPA), `not-downloaded` (lúc khởi động mà gói chưa tải đủ), `ppa-disabled`, `held` (một gói mà lượt apt của bàn giao buộc phải cài hay nâng đang bị giữ. Gói của mình cần gói của Mint và Ubuntu mà không đòi phiên bản nào, nên giữ một gói đang cài, như `fcitx5`, thì không sao. Trường hợp dễ gặp chỉ có một: trên Xfce, `xfce4-whiskermenu-plugin` đã bị gỡ rồi bị giữ; đã thử, 23/12/2026), `boot-fat` (`/boot` có định dạng FAT, dpkg không thay được file nào của `caramos-branding` ở đó; 23/12/2026), và từ 1.7.0.1 `half-installed` (máy còn gói khác cài dở, apt không cài gì cho tới khi sửa xong; 24/12/2026). Chi tiết của `half-installed` gồm ngày bắt đầu và tên các gói mà `dpkg --audit` nêu. Update Center chỉ nói tới phần mềm cài dở khi có tên gói, và hiện nút Nhờ giúp đỡ từ ngày thứ ba, hoặc ngay lập tức nếu cập nhật hệ thống chạy ngầm đang tắt. Các mã mới được thêm vào `auto_update.REASONS`, và bước đang chờ kết thúc lần cập nhật tự động bằng kết quả `skipped` kèm mã đó: `stats.py` chỉ gửi lý do khi lần thử là `skipped` và mã có trong danh sách này, còn lần thử lỗi thì chỉ gửi `failed`. Máy chủ thống kê phải biết các mã mới trước khi có máy gửi lên (4.10). Khi chính caramos-ota đang chờ để tự cập nhật thì không có lần cập nhật tự động nào chạy, vì bản đang cài không biết là có bản mới. Lúc đó cổng ghi lý do vào file của nó, và `stats.py` đọc file này sau khi đã xem lần thử gần nhất, nên một lần thử lỗi không bao giờ bị che mất (22/12/2026).
- Không có câu trả lời dùng được từ máy chủ thì làm theo luật chung của cổng (4.1.3): dùng câu trả lời gần nhất cho bản đó, chưa từng nhận thì chờ với mã `rollout-unreachable`; hỏi hụt đủ 14 ngày thì chạy mà không cần câu trả lời, trừ khi câu trả lời gần nhất là 0% (22/12/2026). Như vậy máy không bao giờ vào được trang CaramOS vẫn cập nhật được, còn lệnh dừng khẩn (0%) vẫn tới mọi máy vào được.
- Bước chờ ở lúc khởi động thì xóa luôn dấu hẹn chạy lúc khởi động (22/12/2026). Dấu này đếm số lần khởi động: chờ ba lần là bị coi như bỏ cuộc, mà lần khởi động nào cũng hiện màn hình cập nhật. Lần kiểm hằng ngày sau đó quyết lại có hẹn nữa hay không. Muốn vậy, nó phải hỏi trước xem bước đã sẵn sàng chưa (lượt phát dần, chỗ trống trên ổ, gói đã tải), để máy đang chờ báo `rollout` chứ không báo `in-use`. Đó là việc của giai đoạn 4b.
- Người dùng tự bấm "Cập nhật ngay" thì bỏ qua lượt phát dần, trừ khi bản đang bị dừng ở 0%. Các bước kiểm khác vẫn giữ nguyên: thiếu chỗ trên ổ, gói bị giữ, PPA bị tắt hay apt đang bận thì vẫn chờ. Ở nấc 5% và 25%, ít máy thấy nút này (22/12/2026): cổng giữ lại cả caramos-ota mang bước bàn giao, nên máy chưa tới lượt mở Update Center ra chỉ thấy báo là đã cập nhật, không có nút nào để bấm. Nút chỉ có trên máy đã nhận caramos-ota mới, nhờ một bản sửa nóng ra sau hay do cài tay. Máy tình nguyện muốn đi trước thì chạy `sudo apt install caramos-ota`, rồi bấm "Cập nhật ngay" (A14).
- Bước bàn giao đang chờ không chặn các migration đứng sau nó: máy chưa bàn giao vẫn đang chạy migration, nên vẫn phải nhận các bản sửa dạng migration. Chỉ lỗi mới dừng cả lượt. Có một loại lỗi cũng không dừng (23/12/2026): bước bàn giao thấy máy này không làm được khi chưa thay đổi gì (khác bản desktop, có gói của bên khác bị hỏng). Các thay đổi khác vẫn cài, bước này không được ghi là đã xong, và mỗi bản phát hành chỉ báo lỗi một lần. Không thì máy đó sẽ không tự nhận được bản sửa nóng nào nữa. Bàn giao đã cài dở thì lần kiểm nào cũng thử lại, dù lần trước có bị ghi là lỗi. Khi nó chưa xong thì các thay đổi đứng sau cũng đợi, kể cả lúc nó chỉ "chờ" chứ không lỗi: file mà các thay đổi đó sửa có thể đã thuộc về gói.

**Thứ tự phát hành:** đưa `caramos-desktop` lên trước. Khi nó đã Published mới đưa caramos-ota có bước bàn giao. Cả chuỗi này chạy thử trên PPA thử trước (4.9).

**Migration viết trong lúc bàn giao chưa xong 100%** đi cùng PR với phần tương ứng trong gói, và được đánh dấu "đã có gói thay", để không bao giờ chạy trên máy dựng bằng gói hay máy đã bàn giao xong. Bộ chạy migration hiểu dấu này ngay từ caramos-ota 1.7.0, không đợi tới bản bàn giao, vì từ 1.7.0 đã có máy dựng bằng gói (22/12/2026). Migration nào phải chạy trên mọi máy thì cũng ghi rõ ở đúng mục đó. Khoảng thời gian này bắt đầu từ 1.7.0: máy cài mới và máy chuyển sang chạy theo gói, còn máy 1.x nâng cấp vẫn chạy migration (mục 6).

**Sau bàn giao:** không viết migration nữa.

**Bàn giao bị ngắt giữa chừng** thì lần sau sửa cả bộ gói trước (4.1.3), rồi mới cài lại gói meta. Sửa 22/12/2026: chỉ chạy `dpkg --configure -a` rồi cài lại gói meta thì không đủ, vì cả hai đều bỏ qua gói bị mất điện lúc giải nén, và gói meta sẽ lỗi vì gói đó (đã thử với apt và dpkg của noble). Chạy lại nhiều lần vẫn an toàn.

### 4.6 Chuyển máy Mint sang CaramOS

- **Một thao tác:** tải gói `caramos-convert` rồi mở nó.
  - Script preinst của gói từ chối ngay bản Mint hay bản desktop không được hỗ trợ (xem dưới), trước khi ghi bất cứ gì: không thêm nguồn PPA, không thêm khóa.
  - **Mở gói chưa phải là đồng ý** (sửa 23/12/2026). Một cửa sổ nói rõ máy sẽ đổi gì, giữ gì, tải bao nhiêu, quay lại thế nào. Chỉ khi người dùng bấm "Bắt đầu" và mọi thứ đã tải đủ thì máy mới bắt đầu đổi.
  - Gói mang sẵn bản sao của bốn file mà apt cần trước khi tìm được gói meta: nguồn và keyring của PPA (giống hệt file của caramos-ota), nguồn và khóa của Lotus (giống hệt file của `caramos-settings-common`), vì `fcitx5-lotus` lấy từ kho của Lotus chứ không từ PPA. Bốn bản sao nằm ở `/usr/share/caramos-convert/apt/` và chỉ dùng trong một chỗ làm việc riêng của apt. Nếu đặt sẵn vào `/etc/apt` thì người chọn "Để sau" vẫn bị Update Manager mời cài các gói CaramOS dựng lại. File thật tới cùng hai gói sở hữu chúng.
  - **Bao giờ cũng chạy thử trước** (anh quyết, 23/12/2026). Tải xong, trước khi tạo bản sao lưu Timeshift và trước khi máy đổi gì, chương trình làm trọn việc chuyển trên một bản sao của chính máy này rồi bỏ bản sao đi: đúng các bước như thật, đúng các gói thật cùng script của chúng, sau đó đổi giao diện từng tài khoản bằng chính tài khoản đó, rồi thử trả lại giao diện Mint. Không có nút, tùy chọn hay biến môi trường nào để bỏ qua.
    - Bản sao là một lớp phủ (overlay) lên các ổ chứa hệ thống và thư mục người dùng, chạy tách riêng: không mạng, không chạm tới dịch vụ, ổ đĩa hay `/run` của máy. Phân vùng nào các gói phải ghi vào (`/`, `/usr`, `/etc`, `/opt`, `/var`, `/boot`) mà không phủ được, chẳng hạn `/boot` nằm trên phân vùng vfat, thì không chạy thử, và cũng không chuyển; máy báo ngay ở phần kiểm trước khi hỏi, nêu rõ thư mục và kiểu phân vùng. Trong đó, `update-grub`, `grub-install`, `grub-probe` và `efibootmgr` chỉ là bản giả. Vì vậy chạy thử không cho biết dịch vụ có khởi động được không, máy có nhận menu khởi động mới không, và màn hình sau khi đăng nhập trông ra sao.
    - Script của các gói chạy bằng quyền root, nên có hai lớp chắn giữ chúng khỏi file thật. Dựng xong bản sao, mọi ổ thật nhìn từ trong đó đều chuyển sang chỉ đọc, dùng kiểu phân vùng nào cũng vậy; chỉ bản sao là ghi được. Mỗi lệnh lại chạy với một thư mục gốc đã bỏ hẳn gốc thật (`pivot_root`), có thiết bị riêng, và không còn quyền gắn ổ, tạo thiết bị, nạp module hay mở file bằng số hiệu. Còn một chỗ hở phải nói thẳng: bản sao dùng chung nhân Linux với máy, nên script nào lợi dụng được lỗ hổng của nhân thì vẫn thoát ra được. Bộ nhớ, bộ xử lý và chỗ trống trên ổ đĩa cũng dùng chung.
    - Máy tháo ổ nào thì bản sao cũng thả ổ đó, còn bản sao gắn hay tháo gì thì máy không bị ảnh hưởng (kiểu `slave`; ghi chú ban đầu viết `private` là sai). Nếu để `private`, bạn tháo USB, màn hình báo rút được rồi, nhưng bản sao vẫn giữ USB và file vừa chép có thể chưa ghi xong. Chỉ ổ rời đang chứa thư mục người dùng, hoặc được gắn bên trong `/home`, `/srv`, `/opt` hay `/var`, là còn bị giữ tới khi chạy thử xong.
    - Chạy thử không đạt khi: có bước chưa xong; dpkg báo lỗi mà trước đó không có; có tài khoản không đổi được, bản cất cài đặt cũ bị thiếu hoặc không trả lại được; có file trong thư mục người dùng bị đổi mà không thuộc những chỗ bộ chạy tự khai cho lúc chuyển và lúc trả lại; hoặc một file hệ thống không của gói nào, kể cả file trong thư mục dùng chung của gia đình, bị mất hay bị ghi đè. Cài gói xong thì soát một lượt, tài khoản cuối cùng đăng nhập xong lại soát hết lần nữa, vì một tài khoản có thể ghi vào chỗ của người khác. Lúc đó máy chưa đổi gì. Cửa sổ nêu tên gói, tài khoản hoặc file gây lỗi, sửa xong thì bấm "Kiểm tra lại". Ứng dụng đi kèm cài không được thì vẫn không tính là lỗi.
    - Đạt thì máy chuyển thật luôn, không hỏi thêm. Giữa hai việc, chương trình vẫn so lại với những gì người dùng đã đồng ý; kho vừa có bản mới hơn thì tải bản đó và chạy thử lại. Ngay trước khi máy bắt đầu đổi, chương trình giữ khóa của dpkg (apt và Update Manager cũng dùng khóa này) rồi mới so: trạng thái dpkg, `/etc/passwd` và các nguồn gói phải còn y như lúc chạy thử bắt đầu. Khóa được giữ tới khi ghi xong file theo dõi. Khác thì chạy thử lại; chạy thử hỏng đúng lúc có chương trình khác đang cài phần mềm thì cũng vậy; năm lần vẫn khác thì dừng và nói rõ lý do. Không bao giờ chuyển thật trên một máy chưa được chạy thử.
    - Trong lúc chạy thử, chương trình luôn xem chỗ trống trên ổ đĩa: còn dưới 500 MiB thì dừng và báo ổ gần hết chỗ.
    - Thư mục người dùng đang mã hóa mà chủ chưa đăng nhập thì không ai đọc được, nên không tính là lỗi, chỉ ghi vào log. Bước xem tài khoản trước khi hỏi (bên dưới) và bước chạy thử dùng chung một cách nhận biết, nên hai bên bỏ qua đúng những thư mục như nhau. Nếu thư mục mã hóa đang mở, những gì chạy thử ghi vào đó chỉ nằm trong bộ nhớ, không bao giờ xuống ổ đĩa.
    - Đang tải hay đang chạy thử thì người dùng dừng lúc nào cũng được. Bản sao nằm ở `/var/cache/caramos-convert/rehearsal` (0700) và mất cùng chương trình; mất điện giữa chừng thì lần mở sau sẽ dọn. Phần kiểm chỗ trống đã tính cả bản sao này.
  - Chạy thử đạt rồi, ngay trước lúc cài, mọi file đang nằm ở một trong bốn đường dẫn đó, bất kể nội dung, và mọi nguồn khác đang bật trỏ tới kho Lotus hay PPA của CaramOS mà người dùng đã tự thêm được cất vào `/var/lib/caramos/before-caramos/`. Nếu việc cài hỏng khi chưa gói nào được giải nén thì các file đó về lại chỗ cũ (riêng danh sách kho của bản Mint cũ thì không, một khi máy đã lên 22.3). Danh sách các file này được lập một lần, trước khi máy bắt đầu đổi, và ghi trong file theo dõi việc chuyển, nên mất điện rồi làm tiếp cũng không cất nhầm file mới. Nhờ vậy dpkg không hỏi gì, không để lại `.dpkg-dist` hay một nguồn đang tắt, và máy không bao giờ có hai nguồn Lotus. File phiên bản hay sổ migration còn sót của một caramos-ota đã gỡ cũng được cất vào đó, vì còn một trong hai file này thì sổ mới không được tạo (4.1.2). Nếu dòng Lotus hay PPA nằm ngay trong `/etc/apt/sources.list`, hoặc trong một file có cả kho khác, thì cửa sổ nêu rõ dòng đó và không cho bắt đầu.
  - Script postinst của gói không gọi được apt (lúc đó dpkg đang giữ khóa), nên nó chỉ bật một tiến trình riêng.
  - Tiến trình đó chờ dpkg rảnh, kiểm bản Mint và bản desktop trước khi gọi apt, rồi cài gói meta của bản ghi trong `/etc/linuxmint/info`. Máy Mint từng có caramos-ota 1.x thì file này đã bị ghi đè, nên xem gói `mint-info-<bản>` đang cài (23/12/2026). Người dùng thấy tiến trình và kết quả.
  - Lỗi khi chưa gói nào được giải nén thì máy vẫn là Mint như cũ (hoặc Mint 22.3, nếu đã qua bước nâng bản); mở lại gói để thử lại. Lỗi hay mất điện sau đó thì lần khởi động sau máy tự làm nốt từ các file đã tải, không cần mạng, rồi tự khởi động lại một lần trước khi vào màn đăng nhập. Ba lần khởi động mà vẫn chưa xong thì máy cho đăng nhập, và người dùng thấy một cửa sổ có nút "Thử lại". Ứng dụng chỉ được đề nghị cài kèm (hw-probe, fastfetch) mà cài không được thì không tính là lỗi (dòng 48 trong danh sách anh quyết, 23/12/2026): các gói của chính CaramOS đã đủ và dpkg không còn gói nào dở dang thì máy đã chuyển xong, trang cuối và file ghi cách quay lại nêu tên ứng dụng đó cùng lệnh để cài sau. Còn nếu chỉ vướng nhất thời (ổ đĩa đầy, thiếu file đã tải, chương trình khác đang cài đặt) thì chưa bỏ ứng dụng nào: máy vẫn tính là chưa chuyển xong, lần thử sau cài tiếp. Chỉ những gói vào máy trong lần chuyển này mới có thể bị gỡ ra. Các bản cập nhật không tự cài lại nó: apt chỉ cài thêm những gì bản mới đề nghị lần đầu (4.1.3). Trong lúc chưa xong (còn file `/var/lib/caramos/converting`) và cho tới khi máy khởi động lại, chưa tài khoản nào bị đổi giao diện (4.3).
  - Từ lúc máy bắt đầu đổi tới khi `caramos-convert` tự gỡ, việc chuyển máy giữ khóa của caramos-ota. Cập nhật hệ thống chạy nền cũng tôn trọng khóa này (23/12/2026): có ai đang giữ thì nó chưa chạy, lát sau thử lại. Nếu không, trên máy đã bật được một lúc, các hẹn giờ của caramos-ota chạy ngay và chen vào cài gói khác.
  - Xong thì `caramos-convert` tự gỡ. Không gói nào cần `Replaces: caramos-convert`.
  - Máy đã bật Timeshift thì được mời tạo một bản sao lưu trước khi đổi; chưa bật thì cửa sổ nói rõ. Cách quay lại ghi trong `/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt`; trang web có cùng nội dung, và trang cuối của cửa sổ lưu giúp một bản vào thư mục của người dùng, vì khôi phục bản sao lưu Timeshift thì file kia mất theo. Bản hướng dẫn chỉ nhắc tới file của chính người dùng: danh sách kho của bản Mint cũ được cất riêng và không bao giờ được đưa về.
  - Máy đang có bộ gõ tiếng Việt khác thì cửa sổ nêu tên bộ gõ đó và nói rõ Lotus sẽ thay nó (4.3).
  - **Mọi tài khoản được xem trước khi hỏi** (anh yêu cầu, 23/12/2026). Máy chỉ đọc, không ghi gì: với từng tài khoản sẽ được chuyển, máy xem trước đúng những điều mà bộ chạy sẽ xem lúc tài khoản đó đăng nhập lần đầu (4.3). Thư mục riêng phải thuộc về tài khoản và ghi được. Những chỗ mà việc chuyển sẽ cất, đặt lại hay xóa phải nằm trong thư mục riêng, tài khoản phải ghi được vào đó, và không chỗ nào bị khóa bằng `chattr`. Ổ đĩa, tính cả hạn mức của tài khoản nếu có, phải còn đủ chỗ cho bản sao cài đặt cũ. Danh sách những chỗ này lấy từ chính mã của bộ chạy, gói `caramos-convert` mang theo, nên hai bên không thể nói khác nhau. Root không mở tệp nào để ghi, không theo liên kết ra ngoài thư mục riêng, không làm đổi thời gian đọc của tệp, và không ghi tên tệp nào ngoài những chỗ đó. Chỉ riêng lệnh mở khóa một thư mục sẽ bị xóa là nêu tên các tệp bị khóa trong đó, tối đa ba tệp; nhiều hơn thì lệnh mở khóa cả thư mục bằng `-R`. Chính chỗ đó là liên kết, ví dụ một tệp cấu hình để ở ổ khác, thì vẫn được, vì bộ chạy chỉ thay liên kết chứ không đi theo nó. Máy coi `~/.config` là thư mục cài đặt của mọi tài khoản; tài khoản nào đặt `XDG_CONFIG_HOME` chỗ khác thì vẫn do bộ chạy kiểm lúc đăng nhập, như trước. Có chỗ vướng thì cửa sổ nêu tên tài khoản và chỗ vướng, chưa cho bắt đầu ("Mở khóa tệp này rồi bấm Kiểm tra lại"): để tới lúc đăng nhập thì bộ chạy chỉ còn cách để tài khoản đó giữ giao diện Mint. Thư mục riêng giờ chưa đọc được (mã hóa mà chủ chưa đăng nhập, hay chỉ được gắn vào khi đăng nhập) thì không chặn: cửa sổ nêu tên các tài khoản đó, và bộ chạy sẽ kiểm chúng ở lần đăng nhập đầu.
  - **Cuối cùng mời khởi động lại.** Các file dconf mới cần `dconf update`, mà lệnh này không được chạy trong phiên đăng nhập (Cinnamon bị sập), nên việc chuyển máy để lại cờ của caramos-ota cho lần khởi động sau. Giao diện CaramOS cũng chỉ tới từng tài khoản ở lần đăng nhập sau (4.3).
- **Hỗ trợ:** mọi Mint 22.x (đều trên noble), Cinnamon và Xfce. Bản khác bị từ chối với thông báo rõ ràng: Mint cũ hơn, LMDE, MATE, và Mint 27 (CaramOS 2.0 sẽ hỗ trợ).
- **Mint 22.0, 22.1, 22.2 chạy Cinnamon 6.2 và 6.4** (đã kiểm kho Mint), còn mọi bản vá và test của CaramOS dựa trên Cinnamon 6.6 của Mint 22.3. Vì vậy với các máy này, `caramos-convert` chạy bước nâng bản nhỏ lên 22.3 của chính Mint trước, rồi mới chuyển. Phải tải nhiều, và người dùng được báo trước khi bấm đồng ý (tôi quyết). Máy CaramOS thì đều đã ở 22.3 từ đầu.
- **Tài khoản đã có được đổi sang giao diện CaramOS,** kèm bản sao giao diện cũ (anh quyết, Q1). Bản sao do bộ chạy lưu, bằng chính người dùng, ở lần đăng nhập đầu; root không ghi vào thư mục nhà (4.3).
- **Không đụng tới `mint-meta`.** Máy Mint chuyển sang giữ nguyên app đang có. Riêng máy 22.0, 22.1, 22.2 mất vài gói mà chính Mint đã thay bằng gói khác khi lên 22.3 (synaptic, gdebi, apturl, `libcscreensaver0`): cửa sổ nêu tên các gói này trước khi người dùng đồng ý, và gói nào chương trình khác còn cần thì ở lại (23/12/2026).
- **Công cụ Mint vẫn chạy,** trừ mintupgrade, bị khóa từ 1.7.0.1 (24/12/2026). Kho của Mint 22.3 đã mời nâng lên Mint 27 bằng công cụ này. Chạy thử trên máy CaramOS thì nó gỡ Lotus, `caramos-desktop-<bản>` và `caramos-ky-so`, tắt PPA CaramOS và làm hỏng nguồn của Lotus. Vì vậy apt không cài nó nữa, còn lệnh `mintupgrade` chỉ hiện lời nhắn, chỉ người dùng sang Trung tâm cập nhật. Máy đã lỡ nâng dở thì vẫn được chạy tiếp cho xong. Bộ nâng cấp lên CaramOS 2.0 sau này vẫn dùng được công cụ gốc ở `/usr/bin/mintupgrade.distrib`.
- **Máy đã lỡ lên Mint 27 bằng công cụ của Mint** (24/12/2026, từ 1.7.0.1): caramos-ota nhận ra nhờ file `os-release` gốc ghi `resolute`, hoặc dấu mà mintupgrade để lại. Trên máy đó nó không cài gói hay migration nào của CaramOS và không ghi lại tên hệ điều hành. Lượt đếm hằng ngày gửi kèm mã `up-byhand`, và Trung tâm cập nhật có một trang nói rõ. Cập nhật của Ubuntu vẫn chạy, chỉ thôi `autoremove`. Máy trở lại bình thường nhờ bản sửa của CaramOS 2.0.

### 4.7 Dựng ISO

1. Giải nén ISO Mint.
2. Thêm kho gói vừa dựng, cùng nguồn và khóa của Lotus (đúng hai file mà `caramos-settings-common` mang, gói sẽ nhận lại chúng) và nguồn, khóa của PPA CaramOS, lấy từ chính caramos-ota (23/12/2026: caramos-ota tự mang hai file này, nhưng lúc nó được cài thì apt đã cần PPA rồi).
3. Cài gói meta, không kèm gói khuyên cài, rồi cài theo tên những gì các gói của CaramOS khuyên cài: app của gói meta, và cả những gói mà gói cấu hình, caramos-ota và plugin Xfce nêu tên (22/12/2026: cài kèm hết thì các gói phụ thuộc kéo theo bộ từ điển tiếng Trung và Qt WebEngine mà hook 0150 đang tránh; 23/12/2026: tính mọi gói của CaramOS, không riêng gói meta). Vài gói có sẵn trong ISO Mint được nâng lên bản mới theo tên, trong đó có ca-certificates và curl: hook 0100 vẫn lặng lẽ làm việc này, còn apt thì không tự nâng một gói phụ thuộc đã có sẵn (23/12/2026).
4. Chép các file chỉ dùng cho phiên live, sau khi cài gói để không gói nào ghi đè lên (23/12/2026), rồi làm các bước chỉ dành cho ISO:
   - menu khởi động, phiên live, squashfs 128K. File `.disk/info` giữ của Mint: tên CaramOS trong trình cài đặt đến từ bản vá `misc.py` (23/12/2026);
   - tài khoản của phiên live đặt ở dòng khởi động. Casper không cần thiết lập nào của CaramOS: lệnh `sed` vào `casper.conf` của hook 0200 không đổi gì trên 22.3 nên bỏ (23/12/2026);
   - kiểm để không gói nào CaramOS cần lại nằm trong danh sách trình cài đặt sẽ gỡ (`filesystem.manifest-remove`); nếu có thì cài xong máy mất luôn gói giao diện CaramOS (23/12/2026);
   - bản vá trình cài đặt;
   - gỡ app Mint;
   - locale, biên dịch sẵn `vi_VN`;
   - `/etc/caramos-app-center/first-run` (22/12/2026): file này làm App Center mở bảng chọn app ở lần đăng nhập đầu, nên cho vào gói thì máy nào bàn giao sang cũng bị mở;
   - **dựng lại danh sách gói của ISO (filesystem.manifest).** Kiểm ISO 1.5.4 cho thấy danh sách này vẫn là của Mint, còn ghi Rhythmbox và Thunderbird dù đã gỡ.
5. Đóng gói lại.

Các phần tải từ GitHub của hook 0100 (Tela, Bibata, Be Vietnam Pro) và theme `Cinnamon-Delight` của hook 0170 được đóng sẵn vào `caramos-artwork` (4.1). `Cinnamon-Delight-Icons` và theme cũ `CaramOS-Light` không có trong ISO mới; máy đang dùng vẫn giữ (22/12/2026). Các hình nền cũ trong overlay, có hình không rõ nguồn, không được đóng vào gói nữa, nhưng không bao giờ bị xóa khỏi máy, vì có tài khoản có thể đang dùng (22/12/2026).

### 4.8 Phiên bản

- **Chỉ noble, không thêm hậu tố,** như caramos-ota hôm nay (`1.5.4.12-0caramos1`). Mọi bản 1.7.0 xếp trên mọi bản 1.6.x.
- **Số phiên bản CaramOS** `x.y.z.n` giữ nguyên ý nghĩa (AGENTS.md). 1.7.0 và bản bàn giao 1.7.0.n theo đúng quy tắc đó.
- **Khóa "chỉ noble" của caramos-ota giữ nguyên.**
- **Bản thử** mang số `~testN` (ví dụ `1.7.0~test1`), xếp dưới bản phát hành cùng số, nên bản phát hành thay được nó trên VM thử. Mức sàn của gói phụ thuộc thì viết có `~` ở cuối (`caramos-ota (>= 1.7.0~)`), để bản thử cũng đạt mức sàn.
- **Mọi bản dựng từ nhánh đều là bản thử** (rà soát vòng 5). ISO, job CI hay bản dựng cho VM từ `caramos-1.7-packages` đều đóng số `<gốc>~test<N>-0caramos1` cho caramos-ota và `caramos-desktop` trong một bản sao, không bao giờ commit, như `make upload-test` của hai gói làm khi tải lên. `<gốc>` là số ở dòng đầu changelog của `caramos-desktop` (hôm nay là `1.7.0`). Riêng `caramos-artwork` thì không (22/12/2026): số của gói này đi theo nội dung, không có `~test`, bản thử và bản phát hành dùng chung một số (4.1).
  - ISO dùng cùng N với lần tải lên đi kèm, nên VM cài từ ISO đó nhận được bản thử sau (N+1), rồi bản phát hành. Bản dựng không đi kèm lần tải lên nào (CI của một PR, ISO dựng tại máy) dùng N=0: `upload-test` từ chối N=0, nên số `~test0` không bao giờ lên được PPA.
  - CI và piuparts cài từ một kho cục bộ chứa caramos-ota vừa dựng với số đó, không bao giờ từ PPA.
  - Vì sao: trên nhánh, changelog của caramos-ota ghi 1.5.4.12 (1.6.x sau lần merge `main` tới), mà `1.6.9 < 1.7.0~`. Khi đã có mức sàn, không caramos-ota nào dựng từ nhánh đạt được, nên cả bước dựng ISO lẫn piuparts đều không cài được gói meta. Còn changelog của `caramos-desktop` đã ghi `1.7.0-0caramos1`, xếp trên mọi `1.7.0~testN`, nên VM cài từ ISO nhánh chưa đóng số sẽ không bao giờ nhận bản thử nào (TC-OTA-05), và cũng không nhận bản phát hành vì trùng số.
  - Giai đoạn 2 cho `scripts/ota_bootstrap.sh` và các job CI đóng số này trước khi thêm mức sàn (mục 6).
- **Để dành cho 2.0:**
  - bản cho resolute phải xếp trên mọi bản noble của cùng gói; số CaramOS 2.x tự lo việc này;
  - không gì trong gói gắn với noble bằng tên hay đường dẫn;
  - code đọc tên nền Ubuntu qua một hàm, để 2.0 chỉ phải sửa một chỗ.

  Phần còn lại của cách dựng cho hai nền nằm ở nhánh `caramos-2.0`.
- **Dựng lại gói** (`-0caramos2`, trên máy không đổi gì) giữ nguyên số bản phát hành. Các gói CaramOS đi theo số bản phát hành của caramos-ota, không theo cả phần đuôi, nên dựng lại `caramos-desktop` thì không cần caramos-ota mới. Hai changelog luôn mang cùng một số bản phát hành; khác nhau thì `check-release` và CI từ chối. Danh sách gói trong caramos-ota ghi rõ nó thuộc bản nào, và caramos-ota mang danh sách của bản khác thì không dựng được (4.1.3, 23/12/2026).

### 4.9 Phát hành sau này

1. Sửa gói.
2. Tăng số phiên bản bằng một script: caramos-ota và `caramos-desktop` lên số của bản phát hành. Còn hình nào chưa rõ nguồn thì `check-release` dừng ở bước này, và bản dựng ISO của tag cũng dừng (22/12/2026, TC-PKG-14). Từ giai đoạn 4a, script ghi thêm số phiên bản của mọi gói PPA khác vào danh sách của bản đó (4.1.3).
3. Mở PR, CI chạy hết. Riêng bước kiểm bản vá Cinnamon chạy mỗi ngày (4.4, anh quyết 21/12): trước mỗi lần tải lên, lần chạy mới nhất phải xanh và không còn issue đang mở ([release-process.md](../release-process.md), bước 5).
4. Merge.
5. Đưa lên PPA thử dưới dạng bản `~testN` (4.8), `caramos-desktop` trước caramos-ota, rồi kiểm trên các VM có dùng PPA thử. `caramos-artwork` lên đầu tiên, giữ số của nó, và chỉ khi gói có thay đổi (22/12/2026).
6. Gắn tag khi hai bản dựng ISO của `main` đã xanh trên đúng commit sẽ gắn: `ota-x.y.z.n` cho bản sửa nóng, `vx.y.z` cho bản có ISO, và workflow của tag này dựng ISO từ gói (4.7). ISO dựng từ kho cục bộ chứa các `.deb` vừa dựng, nên không phải chờ PPA. Thứ tự này giống [release-process.md](../release-process.md) (bước 7 và 8) và TC-REL-04 (rà soát vòng 5: trước đây danh sách này để "dựng ISO khi cần" ở cuối). Gắn tag xong thì ghi lại ngay bảng nhận dạng file cũ (4.5) để có thêm bản vừa gắn, trong một PR riêng; PR đó chưa vào thì CI báo đỏ mọi PR khác (23/12/2026).
7. Đưa lên PPA chính theo đúng thứ tự đó. Không kiểm lại trên VM sau đó (anh quyết 21/12): cùng mã nguồn đã được kiểm trên VM từ PPA thử ở bước 5, và từ giai đoạn 4a bản nào cũng dừng được: trên `/quan-tri` với máy đã có 1.7.0 trở lên, và bằng cách gỡ caramos-ota khỏi PPA với mọi máy chưa cập nhật (4.10). Lệnh tải lên so mã nguồn với bản đã thử, khác thì từ chối (23/12/2026).
8. Chỉ bản bàn giao: tăng dần tỷ lệ phát, 5% → 25% → 100% (4.10).

**Trước khi caramos-ota lên PPA chính,** lệnh hỏi lại một lần nữa, và chỉ cho đi trong những giờ ghi ở kế hoạch phát hành, để lúc máy bắt đầu nhận thì có người theo dõi. Bản sửa gấp thì đi được bất cứ giờ nào (23/12/2026).

**Những việc lệnh tự làm** (23/12/2026, `plan-phase-4a-release.md`). Một lệnh tải cả chuỗi: các gói lẻ có số mới, `caramos-artwork` khi có thay đổi, `caramos-desktop`, rồi caramos-ota. Gói lẻ cũng phải qua PPA thử. Gói sau chỉ lên khi gói trước đã cài được trên máy: gói nguồn Published, mọi bản dựng xong, và file `Packages` của PPA có đủ các gói ở đúng số đó. Chỉ nhìn trạng thái gói nguồn là chưa đủ: ngày 22/12 có gói ghi `Published` nhiều giờ mà bản dựng duy nhất còn chưa bắt đầu. Giữa hai lần tải, không máy nào mất gói hay có nửa bộ gói: `Depends` giữ cả bộ đi cùng nhau, thiếu gói cần có thì apt giữ bản cũ, còn lần kiểm hằng ngày chỉ nâng tới danh sách của bản đang cài.

**Riêng 1.7.0** tới mọi máy đang dùng trong khoảng một ngày. Số 0% không tới được các máy này, vì caramos-ota cũ hơn 1.7.0 không có cổng phát dần. Muốn dừng thì gỡ caramos-ota 1.7.0 khỏi PPA, khi anh đồng ý (4.10): máy chưa cập nhật ở lại 1.6.x và vẫn chạy bình thường, máy đã cập nhật thì cần 1.7.0.1. Khi 1.7.0 còn trên PPA thì bản sửa 1.6.x không tới được máy nào, nên nhánh `caramos-1.6` chỉ giữ tới khi 1.7.0 đã ở đó được hai ngày.

**ISO trên R2:** giữ hai bản phát hành gần nhất và bản mà trang đang cho tải. Nhờ vậy nút tải trên trang không bao giờ dẫn tới file đã xóa, kể cả khi 1.7.0 lỗi và 1.7.0.1 ra lúc nút còn trỏ tới 1.6.x. Muốn quay lại ISO cũ thì chỉ cần đổi số bản trên trang. Số này luôn đổi sau cùng (23/12/2026).

**Vì sao cần PPA thử** (anh quyết, 20/12): PPA chính không phải chỗ để thử. Bản caramos-ota nào lên đó cũng tới mọi máy trong vòng một ngày, và bản mới của bất kỳ gói nào máy đã có cũng vậy. Trên PPA thử thì thử được bản dựng thật của Launchpad, thứ tự đưa gói lên và mã chờ `not-published`, mà không tới máy của ai. Chỉ các VM thử mới thêm PPA thử làm nguồn thứ hai; máy người dùng thì không bao giờ.

### 4.10 Phía máy chủ (caramos-landing)

A12 và A13 cần hai thay đổi trong repo `caramos-landing` (Cloudflare Pages + D1):
- **Tỷ lệ phát dần.** Hôm nay chưa có chỗ nào trả tỷ lệ. Thêm một endpoint trả tỷ lệ của từng bản CaramOS, sửa trên trang quản trị `/quan-tri`, cạnh kênh thông báo, để dừng khẩn chỉ mất vài phút (tôi quyết). caramos-ota giữ câu trả lời gần nhất cho từng bản, và nhớ mình đã hỏi hụt từ lúc nào (4.1.3).
  - **Bản không có dòng là 100%** (anh quyết 21/12), như mọi bản hôm nay. Endpoint trả 100 cho bản đó, nên máy nhận một câu trả lời bình thường, không phải "không có câu trả lời dùng được" (4.1.3).
  - **Bản sửa nóng (`x.y.z.n`) và các bản khác không có dòng,** nên tới mọi máy ngay khi Published. Chỉ bản bàn giao mới phát dần 5% → 25% → 100%. Câu này không áp cho chính bản bàn giao, dù 1.7.0.n cũng có dạng `x.y.z.n` (rà soát vòng 5). Bản sửa nóng ra sau không có dòng riêng, còn bước bàn giao bên trong vẫn theo dòng của H_handover (4.1.3, 4.5).
  - **Lệnh tải lên tạo dòng 5% của bản bàn giao** trước khi tải gì lên, không tạo được thì dừng. Lệnh nhận ra bản bàn giao nhờ `HANDOVER_RELEASE` trong migration bàn giao (4.5): bản đang tải lên là bản bàn giao khi số của nó bằng hằng số đó. Việc này nằm trong lệnh tải lên của giai đoạn 4a, không thêm bước tay, nên bản bàn giao không bao giờ lên PPA mà thiếu dòng của nó.
  - **Đặt dòng 0% là dừng bất kỳ bản nào** (dừng khẩn). Lệnh dừng không tới được mọi máy (22/12/2026): caramos-ota cũ hơn 1.7.0 không có cổng, nên lấy ngay bản mới nhất; máy đã có bản bị dừng thì giữ bản đó và vẫn chạy migration của nó; máy không nghe được số 0% thì sẽ lấy bản đó khi đã hỏi hụt đủ 14 ngày, mà máy nào đang đếm dở thì có khi lấy ngay hôm bản đó ra (4.1.3); máy đã nghe số 0% mà bị mất (file `rollout.json` hỏng hay bị xóa, hoặc hôm đó ổ đĩa đầy) thì vẫn lấy bản đó nếu sau đấy trang CaramOS im lặng, cho tới khi trang trả lời lại (23/12/2026); máy có ổ đĩa đứng mấy phút đúng lúc nghe số 0% thì có thể vẫn cài ngay trong lần kiểm ấy (23/12/2026); ai tự chạy apt hay Trình quản lý cập nhật của Mint thì nhận hết; và gói đứng riêng một mình đang nằm dở thì apt tự kéo lên bản mới trên PPA (4.1.3). Ngược lại, máy có bộ gói CaramOS đang hỏng thì trong lúc chờ bản sửa cũng không cài được gì khác. Vì vậy, bản nào dừng hẳn thì phải có bản sửa, mang số mới, thay nó trên PPA càng sớm càng tốt. Quy trình của TC-ROL-08 ghi đủ các điều này.
  - **Cách cuối cùng: gỡ caramos-ota của bản đó khỏi PPA** (23/12/2026), chỉ khi có lỗi S1 và chỉ khi anh đồng ý. Khi đó `apt-get install caramos-ota` trả lời "already the newest version", nên máy nào chưa nhận thì giữ nguyên bản đang có, dù đang ở số nào và dù không nghe được số 0%. Với 1.7.0, đây là cách duy nhất dừng được các máy dưới 1.7.0. Luật chung vẫn là không xóa gói mà máy đang có, vì apt cần file đó trên PPA để sửa máy bị cắt ngang lúc đang giải nén gói. Ở đây chỉ vài máy bị cắt đúng lúc đang giải nén chính bản caramos-ota này chịu thiệt: apt trên các máy đó từ chối mọi lần cài cho tới khi có bản sửa, rồi bản sửa tự chữa được (đã thử bằng apt thật). Các gói `caramos-desktop` để nguyên, trừ khi lỗi nằm trong chính chúng; khi đó gỡ chúng sau caramos-ota. Số đã gỡ không dùng lại được, bản sửa mang số kế tiếp.
  - Làm vậy an toàn vì bản thử của caramos-ota không bao giờ lên PPA chính: `make upload` từ chối số có `~` (mục 8). Tới 1.7.0, bản thử `~test` của `caramos-desktop` vẫn lên đó (anh quyết 20/12), nhưng chưa máy nào có gói caramos-desktop, và lệnh tải bản thật của nó cũng từ chối số có `~` (mục 6, giai đoạn 4a việc 3).
  - **Lệnh tải lên đăng nhập thế nào** (23/12/2026): `POST /api/rollout` với một mã riêng chỉ làm được một việc là tạo dòng 5% cho bản chưa có dòng. Mã này không sửa, không tăng, không dừng, không xóa được dòng nào. Quy ước nằm ở việc 5 của `plan-phase-4a-release.md`.
  - **Cách hỏi** (22/12/2026): `GET /api/rollout?release=<số bản>`, không kèm gì về máy. Trả lời là mã 200 và JSON `{"schema": 1, "release": "1.7.0.2", "percent": 5}`: nhắc lại đúng số bản được hỏi, `percent` là số nguyên từ 0 tới 100. Không lưu đệm (`Cache-Control: no-store`), không chuyển hướng; truy vấn D1 lỗi thì trả mã 5xx, không trả một con số tự đặt. Quy ước đầy đủ, kèm chương trình kiểm một trang landing theo quy ước đó, nằm trong `plan-phase-4a-engine.md`.
- **Mã chờ mới.** `/api/active` (`server/active.js`) lưu mọi mã `wait` nằm ngoài tập `WAITS` cố định thành `other`. Các mã mới ở 4.5 được thêm vào đó, và trang thống kê hiện số máy theo từng mã.

Cả hai phải deploy và kiểm xong trước khi bản caramos-ota đầu tiên dùng chúng rời PPA thử. Nếu không, mọi máy sẽ coi máy chủ phát dần là không liên lạc được và giữ các bản cập nhật có cổng tới 14 ngày (4.1.3), còn trạng thái bàn giao thì lẫn hết vào `other`.

## 5. Những gì phải pass

**5 điều anh yêu cầu:**
- **M1:** phát hành dễ hơn.
- **M2:** máy cũ chạy bình thường. Kiểm thêm: máy dual-boot; Mint tools vẫn chạy.
- **M3:** cập nhật bình thường. Kiểm thêm: cắt điện giữa chừng; trước bàn giao, caramos-ota 1.7.0 trên máy 1.x vẫn chạy migration như cũ.
- **M4:** cài một cái là Mint 22 thành CaramOS (Mint 27 thuộc 2.0). Kiểm thêm: có bản sao giao diện cũ; caramos-ota chạy được; Mint 27 bị từ chối rõ ràng.
- **M5:** dựng ISO thành công.

**14 điều tôi thêm:**
- **A1:** máy rất cũ lên được.
- **A2:** giữ lựa chọn của người dùng.
- **A3:** Mint cập nhật không xóa CaramOS. Kiểm thêm: cài lại base-files bằng tay không bị hỏi gì.
- **A4:** gỡ an toàn (piuparts trong chroot noble).
- **A5:** Launchpad dựng được cho noble: bản dựng giống Launchpad chạy trong CI, rồi dựng thật trên PPA thử trước PPA chính. Tới 1.7.0, với `caramos-desktop` đó là bản `~test` trên PPA chính (anh quyết 20/12; rà soát vòng 5).
- **A6:** script gói có test không cần root, kể cả bước trả bản gốc, và năm file nhận diện khi việc cài `caramos-branding` bị ngắt ở bất kỳ lúc nào (các symlink được đặt lúc cấu hình gói, 22/12/2026).
- **A7:** máy yếu không chậm hơn.
- **A8:** phòng máy, kể cả máy nhân bản.
- **A9:** app khác không ảnh hưởng.
- **A10:** đường lên Mint 27: chuyển sang nhánh `caramos-2.0`. Ở 1.7.0 chỉ cần giữ mục tiêu "không làm khó 2.0".
- **A11:** sửa được bằng OTA sau.
- **A12 – Phát dần (5% → 25% → 100%):**
  - Chặn việc tự cập nhật của caramos-ota, việc nâng gói PPA qua OTA và bước bàn giao.
  - Tỷ lệ đặt cho từng bản CaramOS, trên trang landing (4.10).
  - 100% nghĩa là không kiểm gì. Lỗi ở phần cổng chạy trên máy thì không chặn caramos-ota tự cập nhật. Không có câu trả lời dùng được từ máy chủ thì một bản cập nhật chờ tối đa 14 ngày, trừ bản mà máy đã nghe là 0% (4.1.3).
  - Máy được chia nhóm theo mã máy cộng địa chỉ MAC cố định của một card mạng: card nằm trong máy trước (card không nằm trên USB và không tháo rời được, rồi tới card USB mà kernel ghi `fixed` ở chính nó và ở mọi hub phía trên), card cắm rời (trên đế cắm hay USB) sau. Hai card ngang nhau thì lấy địa chỉ nhỏ hơn. Không dựa vào tên card, cũng không dùng địa chỉ đang chạy, vì địa chỉ đó có thể là ngẫu nhiên (22/12/2026). Không gửi đi, không ghi vào log hay file nào.
  - Mã máy gửi đi hằng ngày vốn đổi mỗi ngày, nay thêm MAC để máy nhân bản trong phòng lab không bị đếm thành một máy.
  - Chính bản caramos-ota đầu tiên có cổng này (1.7.0) thì không phát dần được. Mục 6 nói cách làm cho bản đó an toàn.
- **A13 – Theo dõi:** dùng luôn trường `wait` đang có trong báo cáo hằng ngày (có từ 1.5.4.2), thêm các mã lý do mới, và máy chủ phải biết các mã đó trước (4.10). Không thêm trường mới.
- **A14:** máy thật trước khi phát rộng. Các máy này thường nằm ngoài nhóm 5%, nên cài tay caramos-ota mới trước (`sudo apt install caramos-ota`), rồi bấm "Cập nhật ngay" (4.5, 22/12/2026).

Chi tiết cách kiểm từng điều nằm trong tài liệu QA (`qa.md`, cùng thư mục).

## 6. Các giai đoạn

Mỗi giai đoạn kết thúc khi các cổng của nó xanh và PR đã merge vào nhánh `caramos-1.7-packages`. Trước 1.7.0 không gì tới máy người dùng: bản dựng thử chỉ lên PPA thử, còn 1.6.x vẫn phát hành từ `main` theo cách cũ. Đổi (anh quyết 20/12): tới 1.7.0, bản thử của `caramos-desktop` lên PPA chính (C2, mục 8); chưa máy nào có gói này nên bản thử vẫn không tới ai.

**Theo kịp `main`** (anh quyết 21/12). Sau mỗi bản phát hành trên `main` và trước mỗi lần ký một giai đoạn, người đang làm giai đoạn đó merge `main` vào `caramos-1.7-packages`. Mỗi lần merge, thêm các migration mới vào [research/inventory.md](research/inventory.md) và [research/takeover-paths.txt](research/takeover-paths.txt); một check CI (`tools/qa/tests/test_inventory_migrations.py`, job `qa-tools`) báo đỏ khi có migration chưa có dòng trong inventory. Lần đầu làm ngày 21/12 (PR #276, cũng là PR thêm check đó).

**Mốc phát hành (anh quyết: Q2 ngày 19/12, thứ tự phát hành ngày 20/12):**
- **1.6.0** vẫn làm theo migration.
- **1.7.0** là lần gộp nhánh này vào `main`, gồm:
  - các gói;
  - ISO dựng từ gói, nên máy cài mới chạy theo gói;
  - `caramos-convert`;
  - caramos-ota 1.7.0: H_seed cộng bộ máy của giai đoạn 4a.

  Máy 1.x nâng cấp nhận caramos-ota 1.7.0 nhưng vẫn chạy migration.
- **1.7.0.n** (H_handover) là bản chỉ OTA, bàn giao máy 1.x, phát dần bằng bộ máy có từ 1.7.0.

Vì vậy gói phải chứa mọi thứ mà migration của 1.6.x đã ghi.

**Cái giá của thứ tự này** (anh đã chấp nhận, 20/12):
- **caramos-ota 1.7.0 tới mọi máy cùng lúc.** Đây là bản đầu tiên có cổng phát dần, nên chính nó không phát dần được. Vì vậy bộ máy của nó phải chạy qua toàn bộ ma trận VM trước 1.7.0 (giai đoạn 4a), từ PPA thử. Từ bản sau trở đi, caramos-ota nào cũng phát dần và dừng được, và cổng không bao giờ chặn bản sửa của chính caramos-ota (4.1.3).
- **Hai cách chạy song song, từ 1.7.0 tới khi bàn giao xong 100%.** Máy cài mới và máy chuyển sang chạy theo gói, máy 1.x nâng cấp vẫn chạy migration. Thay đổi nào trong khoảng này cũng phải làm ở cả gói lẫn migration, và migration được đánh dấu "đã có gói thay" (4.5).

**Giai đoạn 0 – Kiểm tra trước (không đổi gì trên sản phẩm):**
- biến môi trường của cả hai phiên Cinnamon (thường và cinnamon2d), và những gì máy 1.x đang có trong `/etc/xdg/xdg-cinnamon*`;
- công cụ so trạng thái máy;
- số máy theo từng bản;
- kiểm chủ sở hữu và loại file (file cấu hình hay không) của mọi file sẽ nhận lại. Phần tên hệ điều hành đã làm xong trên ISO Xfce; kết quả cho mọi file, trên cả hai ISO 1.5.4, xem ở [research/file-owners.md](research/file-owners.md);
- anh tạo PPA thử `ppa:vietnamlinuxfamily/caram-os-test` trên Launchpad (việc của anh). Bản đưa lên PPA thử ký bằng đúng khóa đang dùng. Đổi (anh quyết 20/12): chưa tạo ở giai đoạn 0; cần có trước bản thử caramos-ota đầu tiên (C2, mục 8).

**Giai đoạn 1 – Khung gói và CI:**
- gói nguồn `caramos-desktop`, lúc đầu gần như trống. Tới khi có H_seed (giai đoạn 2), gói meta chưa ghi mức sàn của caramos-ota, để lần đầu lên PPA cài được trên VM;
- script tăng số phiên bản, lintian, bộ test fakeroot, bản dựng giống Launchpad cho noble (script hiện có chỉ dựng caramos-ota và có mạng; giờ nhận thêm tên gói và chạy không mạng), bước kiểm bản vá;
- `pr-checks.yml` chạy cả cho PR vào nhánh `caramos-1.7-packages`;
- lần đầu đưa `caramos-desktop` lên PPA thử. Đổi (anh quyết 20/12): lên PPA chính dưới dạng bản `~test` (C2, mục 8).

**Giai đoạn 2 – Đổ nội dung vào gói,** kèm caramos-ota H_seed:
- hàm tạo sổ cho máy dựng bằng gói (4.1.2);
- phần ghi tên hệ điều hành vào `/etc/caramos/identity` (4.1.1);
- đường OTA cho mọi gói PPA đang cài (4.1.3);
- mọi bản dựng từ nhánh đóng số `~testN`: `scripts/ota_bootstrap.sh`, các job CI và kho cục bộ của piuparts (4.8, rà soát vòng 5).

Khi đã có H_seed, gói meta, `caramos-settings-common` và `caramos-branding` ghi mức sàn `caramos-ota (>= 1.7.0~)` (4.1.1, 4.8). ISO dựng bằng gói phải khớp trạng thái của ISO remaster (M5).

Thêm (anh quyết 21/12): tự tạo mục `RELEASE_HISTORY` của caramos-ota từ ghi chú phát hành trong changelog, để các bước phát hành 1.7.x bỏ được bước viết tay mục này (4.9, M1 mục 2).

Thêm (anh quyết 21/12, sau rà soát vòng 5):
- bản thử của caramos-ota chỉ lên PPA thử. Phần lệnh đã xong trước giai đoạn 2: `make upload` từ chối số có `~` (PR #275, trên `main` và trên nhánh này), `make -C packages/caramos-ota upload-test N=<n>` chỉ tải lên `ppa:vietnamlinuxfamily/caram-os-test` (PR #277); TC-PKG-13 giữ hai lớp chặn này trong CI. Việc của anh, tạo PPA thử trước bản thử caramos-ota đầu tiên, đã xong ngày 21/12;
- file của gói khác: ISO mới dùng file thêm vào, bàn giao trả bản gốc (bảng cuối 4.1.1);
- thêm cảnh báo bản mới cho các gói dựng lại còn thiếu (4.1.2): opensc và xfdesktop4 trước; kiểm fastfetch, Veyon, captdriver và xfce4-docklike-plugin với noble và Mint;
- đưa khóa công khai của kho Mint vào repo, sau khi so dấu vân tay với dấu Mint công bố. Bước kiểm bản vá hằng ngày dùng khóa này để kiểm chữ ký của file `Release` (chữ ký nằm riêng trong `Release.gpg`; Mint không có `InRelease`), rồi so từng `Packages.gz` với mã băm ghi trong `Release` (CIN-01);
- thêm bước kiểm hằng ngày so bản tham chiếu của các file gốc với gói hiện tại của Mint và Ubuntu (mục 7, rà soát vòng 5, TC-ID-08). Tới 1.7.0 các bản tham chiếu chỉ có trên nhánh, mà GitHub chỉ chạy lịch từ `main`, nên workflow nằm trên `main` với `ref: caramos-1.7-packages`, còn bản trên nhánh không có `ref:`, như CIN-01 ([research/phase-2-notes.md](research/phase-2-notes.md), mục 10).

Giai đoạn 2 chỉ ký sau khi đã merge vào nhánh một `main` có caramos-ota 1.6.0 (anh quyết 21/12): TC-PKG-04 cần một caramos-ota 1.6.x thật ([research/phase-2-notes.md](research/phase-2-notes.md), mục 9).

**Giai đoạn 3 – Chuyển máy Mint 22.x** và gói `caramos-convert` (M4).

**Giai đoạn 4a – Phát hành 1.7.0:**
1. Bộ máy trong caramos-ota:
   - kết quả "chờ" kèm mã lý do;
   - phát dần cho việc tự cập nhật, việc nâng gói PPA qua OTA và bước bàn giao: danh sách gói của từng bản, chờ tối đa 14 ngày khi không có câu trả lời dùng được, và lỗi ở phần cổng chạy trên máy thì vẫn cho caramos-ota tự cập nhật (chỉ việc tự cập nhật);
   - bộ chạy migration hiểu dấu "đã có gói thay" (4.5), và luật cho trigger Cinnamon (4.4) (chuyển từ giai đoạn 4b sang, 22/12/2026);
   - cập nhật hệ thống chạy nền không đụng tới gói PPA CaramOS;
   - mã chờ trong báo cáo, và sửa mã máy cho phòng lab nhân bản.
2. Phía landing (4.10) deploy và kiểm trước.
3. Công cụ phát hành (anh quyết 21/12):
   - `upload-test` của `caramos-desktop` chuyển sang PPA thử (kế hoạch 2e, việc 5, vì làm được ngay). Cổng phát hành chạy cả chuỗi trên đó (TC-REL-04), và sau 1.7.0 lệnh tải lên PPA chính sẽ từ chối, vì PPA chính đã có `caramos-desktop` thật ([release-process.md](../release-process.md), bước 5);
   - `caramos-desktop` có lệnh tải bản thật lên PPA chính, và lệnh này từ chối số có `~`, như `make upload` của caramos-ota (rà soát vòng 5);
   - lệnh tải lên tạo dòng 5% của bản bàn giao trước khi tải, không tạo được thì dừng (4.10).
4. Cổng phát hành, chạy từ PPA thử (`plan-phase-4a-release.md`, Task 10b; phần của bộ phát dần ở `plan-phase-4a-engine.md`, Task 13):
   - caramos-ota 1.7.0 trên ma trận VM 1.x, chưa bàn giao (M2, M3, A1, A8, REG);
   - ISO dựng từ gói (M5);
   - chuyển máy Mint (M4);
   - máy thật để test;
   - con đường của gần như mọi người dùng: máy 1.6.x đã phát hành tự nhận 1.7.0 qua lần kiểm hằng ngày, khởi động lại và chạy bình thường (23/12/2026).
5. Gộp `caramos-1.7-packages` vào `main` và phát hành 1.7.0: tag, ISO, PPA. `caramos-convert` chỉ công bố khi anh đồng ý.

**Giai đoạn 4b – Bàn giao (1.7.0.n):**
1. Làm bước bàn giao, phần đóng dấu theo người dùng, việc đánh dấu "đã có gói thay" cho các migration viết trong thời gian đó (bộ chạy hiểu dấu này từ 1.7.0, giai đoạn 4a), việc tải sẵn gói cho bước chạy lúc khởi động và hỏi trước xem bước đã sẵn sàng chưa (4.5), và phần giúp máy kẹt của Q4.
2. Chạy hết ma trận VM (M2, M3, A1, A2, A3, A8).
3. Phát 1.7.0.n: 5% (kèm các máy thật của A14), rồi 25%, rồi 100%. Tôi đề xuất mỗi nấc ít nhất 3 ngày, anh chỉnh được; chỉ lên nấc khi không có báo cáo `failed` nào chưa rõ nguyên nhân và máy thật vẫn ổn.
4. Ngừng viết migration. Máy còn kẹt được xử lý theo Q4 (mục 8).
5. **Còn mở, phải làm trước bản đầu tiên sau 1.7.0.1 có sửa một file trong `/etc`** (24/12/2026): mất điện giữa lúc cập nhật một file như vậy.
   - Có một khoảnh khắc file mới đã nằm trên máy mà dpkg vẫn ghi mã kiểm của file cũ. Máy mất điện đúng lúc đó thì bản sau nữa tưởng người dùng đã sửa file: nội dung cũ vẫn được dùng, file mới nằm bên cạnh với đuôi `.dpkg-dist`.
   - Bản 1.7.0.1 chưa cần phần sửa này, vì các file đó có trong gói từ 1.7.0. Phần sửa nằm ở preinst của bản đứng sau bản bị ngắt (`caramos_adopt_preinst` trong `packages/caramos-desktop/lib/adopt.sh`).
   - Cách sửa: dpkg ghi một mã kiểm, file trên máy có mã khác, và mã khác đó đúng là mã mà postinst của bản đang cài nêu ra (`caramos_adopt_installed`), thì không ai sửa file cả. Preinst để lại một bản sao `.caramos-adopt` cho postinst biết. Khoảng mười dòng, đã thử tay, còn thiếu test và một lượt duyệt riêng.

**Sau này, trên nhánh `caramos-2.0`:** Mint 27 (resolute) và việc nâng 1.x lên 2.0, với thiết kế riêng.

## 7. Rủi ro

- **Bảng checksum thiếu:** file bị coi là người dùng đã sửa nên giữ nguyên. An toàn nhưng không cập nhật. Có log để bổ sung ở bản sau.
- **Bước bàn giao chạm mọi máy:** có phát dần, "chờ", theo dõi, VM rồi máy thật trước. caramos-ota không phụ thuộc gói mới nên luôn gửi được bản sửa.
- **caramos-ota 1.7.0 tới mọi máy cùng lúc** (thứ tự phát hành anh chọn, 20/12). Cách giảm rủi ro:
  - bộ máy mới không đổi những gì migration làm. Trên máy 1.x, nó chỉ thêm cổng phát dần, để đường OTA lo các gói PPA, và gửi các mã chờ mới (giai đoạn 4a kiểm bằng nhóm test REG và OTA-11);
  - toàn bộ ma trận VM chạy với caramos-ota 1.7.0 từ PPA thử trước khi phát hành;
  - cổng có hỏng cũng không chặn caramos-ota tự cập nhật, nên bộ máy có lỗi thì bản caramos-ota sau sửa được (4.1.3);
  - gỡ caramos-ota 1.7.0 khỏi PPA thì các máy chưa cập nhật dừng lại ở bản cũ (4.10, 23/12/2026).
- **Bản vá Cinnamon:** bước kiểm hằng ngày (4.4) báo trước khi phát.
- **Bản tham chiếu của file gốc:** khi Mint hay Ubuntu đổi các file nhận diện thì cần bản tham chiếu mới. Một bước kiểm so các bản tham chiếu với gói hiện tại của Mint và Ubuntu. Nó chạy mỗi ngày như bước kiểm bản vá Cinnamon, và mở issue khi có bản không còn khớp; đây là việc của giai đoạn 2, test TC-ID-08 (rà soát vòng 5). Chưa có bản tham chiếu mới thì bước trả bản gốc chỉ ghi log và để nguyên file đó.
- **Máy Mint UEFI chuyển sang có thêm mục khởi động "CaramOS".** Máy cài mới đã qua test này. Có một dòng máy HP đời 2015 từng bị lặp khởi động với mọi bản Linux. Vì vậy phần chuyển máy được test trên VM UEFI, và các lần chuyển đầu tiên trên laptop thật sẽ được theo dõi.
- **Việc lớn, nhiều tuần.** Tới khi bàn giao xong 100%, bản sửa cho 1.x vẫn ra dạng migration, và từ 1.7.0 thì làm cả trong gói (mục 6).

## 8. Anh đã quyết (19/12, 20/12 và 21/12)

- **Q1: có đổi giao diện cho tài khoản cũ khi chuyển máy Mint,** kèm bản sao giao diện cũ.
- **Q2: 1.6.0 làm theo cách cũ,** cách mới ra ở 1.7.0. Ngày 20/12 anh tách tiếp, xem C1.
- **Q3: đồng ý theo dõi trạng thái bàn giao.** Vòng 3 phát hiện trường `wait` đang có làm được việc này, nên chỉ thêm mã lý do, không thêm trường.
- **Q4: theo đề xuất của tôi.** Ngừng migration cho mọi máy khi bản bàn giao (1.7.0.n) đã phát 100%. Máy kẹt được giúp theo 4 cách:
  1. **Máy tự sửa được thì tự sửa:** dọn ổ (chỉ kho gói đã tải của apt và các kernel cũ, 23/12/2026), chờ apt hay Launchpad.
  2. **Cần người dùng thì Update Center báo rõ nguyên nhân,** có nút khi làm được (ví dụ "Bật lại nguồn cập nhật CaramOS", cả khi file nguồn đã bị xóa). Mỗi tuần nhắc nhiều nhất một lần, không tự mở cửa sổ (23/12/2026).
     - Máy đã tắt PPA từ trước khi có các bản này thì không nhận được code mới. Các máy này được nhắc qua kênh thông báo đang có sẵn trên máy, chọn theo phiên bản, kèm link hướng dẫn.
  3. **Trong lúc chờ, máy vẫn chạy** và vẫn nhận cập nhật bảo mật Ubuntu/Mint.
  4. **Báo cáo cho biết bao nhiêu máy kẹt và vì sao.** Nhiều thì anh quyết có làm bản sửa riêng không.
- **Mint 27 để sau (20/12).** 1.7.0 chỉ làm cho noble. Mint 27 và việc nâng 1.x lên 2.0 chờ trên nhánh `caramos-2.0`; thư mục `docs/caramos-2.0/` giữ bài khảo sát Mint 27 và các đoạn thiết kế đã cắt ra. 1.7.0 chỉ cần không làm khó 2.0.
- **C1: chọn (b) (20/12).** 1.7.0 gộp nhánh: gói, ISO dựng từ gói, `caramos-convert`, caramos-ota có bộ máy mới. Bàn giao máy 1.x ra sau, ở bản chỉ OTA 1.7.0.n, có phát dần. Giữ luật nhánh: mọi thứ ở đây vào `main` trong một lần gộp. Anh đã chấp nhận cái giá ghi ở mục 6.
- **C2: có PPA thử (20/12).** `ppa:vietnamlinuxfamily/caram-os-test`, anh tạo. Mọi bản dựng lên đó và qua VM trước khi lên PPA chính (4.9).
  - **Đổi (anh quyết 20/12):** chưa tạo PPA thử. Tới 1.7.0, bản thử (`~test`) của `caramos-desktop` lên PPA chính: chưa máy nào có gói caramos-desktop, nên apt không kéo bản thử về máy người dùng. `make upload-test` chỉ tải `caramos-desktop` và từ chối khi PPA chính đã có một caramos-desktop không có `~test`. Vẫn cần PPA thử cho mọi bản thử của caramos-ota (có trên mọi máy), cho giai đoạn thử caramos-ota 1.7.0 và bàn giao, và cho mọi thứ sau 1.7.0.
- **`RELEASE_HISTORY` làm ở giai đoạn 2 (21/12).** Mục `RELEASE_HISTORY` của caramos-ota được tạo tự động ở giai đoạn 2 (mục 6), không viết tay nữa. Vì sao: M1 mục 2 đòi danh sách bước phát hành 1.7.x ngắn hơn 1.6.x; hôm nay mỗi bên 15 bước, và bỏ bước viết tay này (bước 7 của 1.6.x) thì 1.7.x còn 14 ([release-process.md](../release-process.md), mục "So với 1.6.x").
- **Kiểm bản vá Cinnamon mỗi ngày (21/12).** Bước kiểm của 4.4 (CIN-01) không chạy trên PR nữa, vì mỗi lần kho Mint lỗi là mọi PR bị đỏ. Nó chạy mỗi ngày bằng `.github/workflows/cinnamon-patches.yml` trên `main` (PR #265; bỏ khỏi `pr-checks.yml` ở #266); bản vá không khớp thì mở issue. Trước mỗi lần tải lên, các bước phát hành xem lần chạy mới nhất ([release-process.md](../release-process.md), bước 5).

Câu trả lời cho rà soát vòng 5 (21/12, `reviews/2026-12-21-duyet-vong-5.md`):
- **Bản thử caramos-ota chỉ lên PPA thử (B1).** caramos-ota tự cập nhật trên mọi máy trong vòng một ngày, mà bản `~test` lại xếp trên mọi bản 1.6.x, nên một bản thử lỡ lên PPA chính thì không rút lại được. Vì vậy:
  - `make upload` của caramos-ota từ chối mọi số có `~` (PR #275, trên `main` và trên nhánh này);
  - `make -C packages/caramos-ota upload-test N=<n>` đóng số `<bản 1.7>~test<n>-0caramos1` trong một bản sao và chỉ tải lên `ppa:vietnamlinuxfamily/caram-os-test`, tên PPA ghi cứng trong lệnh (PR #277);
  - anh tạo PPA thử trước bản thử caramos-ota đầu tiên của giai đoạn 2 (mục 6; TC-PKG-13); đã tạo ngày 21/12;
  - từ giai đoạn 4a, `upload-test` của `caramos-desktop` cũng tải lên PPA thử: sau 1.7.0, lệnh tải lên PPA chính sẽ từ chối (mục 6, giai đoạn 4a việc 3).
- **1.7.x không kiểm lại trên VM sau khi lên PPA chính (B8),** như thiết kế 4.9: cùng mã nguồn đã được kiểm trên VM từ PPA thử, và từ giai đoạn 4a bản nào cũng dừng được trên `/quan-tri`, còn bản bàn giao chỉ tới 5% số máy trước. Khi `RELEASE_HISTORY` được tự tạo (giai đoạn 2), danh sách 1.7.x có 14 bước, 1.6.x có 15 ([release-process.md](../release-process.md)).
- **File cấu hình của gói khác và `/etc/default/grub` (B5).** ISO mới để cấu hình CaramOS trong file thêm vào và không sửa các file đó. Bàn giao thì cài file thêm vào trước, rồi trả bản gốc, nên máy chạy y như cũ và apt không hỏi nữa. Tên GRUB vẫn là CaramOS. Bảng ở cuối 4.1.1.
- **Merge `main` vào nhánh theo lịch (B9):** sau mỗi bản phát hành trên `main` và trước mỗi lần ký giai đoạn, do người làm giai đoạn đó merge. Lần đầu ngày 21/12 (PR #276, kèm check CI báo khi có migration chưa có dòng trong inventory). Lần hai ngày 23/12, với bản 1.6.0. Ký giai đoạn 2 phải chờ bản này, vì TC-PKG-04 cần một caramos-ota 1.6.x thật trên `main` (mục 6).
- **Bản không có dòng tỷ lệ là 100% (B7).** Landing trả 100 cho bản đó, nên máy nhận câu trả lời bình thường. Bản sửa nóng (`x.y.z.n`) lên thẳng 100%; chỉ bản bàn giao đi 5% → 25% → 100%, và lệnh tải lên tạo dòng 5% trước khi tải, không tạo được thì dừng (4.10, 4.1.3). Nói rõ thêm (rà soát vòng 5): bản sửa nóng ra sau, không có dòng, vẫn mang bước bàn giao, và bước đó theo dòng của chính bản bàn giao (H_handover, 4.5), nên bàn giao vẫn phát dần.
- **Không ghim APT cho các gói dựng lại (B10).** Giữ như hôm nay: Ubuntu hay Mint có bản mới hơn thì bản đó thắng, và CI báo để CaramOS dựng lại kịp. Các cảnh báo còn thiếu là việc của giai đoạn 2 (4.1.2, mục 6).
- **Bỏ 16 logo Tela-circle trong overlay.** Hôm nay chúng không tới máy nào; `caramos-branding` không mang chúng, nên người dùng không thấy gì khác ([research/phase-2-notes.md](research/phase-2-notes.md), mục 5).
- **Đưa khóa công khai của kho Mint vào repo,** để bước kiểm bản vá hằng ngày kiểm được chữ ký của file `Release` (chữ ký nằm trong `Release.gpg`; Mint không có `InRelease`), rồi so từng `Packages.gz` với mã băm ghi trong `Release`. Trước đó so dấu vân tay với dấu Mint công bố. Việc của giai đoạn 2 (mục 6; CIN-01).

**Các chỗ tôi chọn thay anh ngày 22/12/2026,** theo cách làm anh đặt ra hôm đó (phương án nào rõ ràng tốt hơn thì làm luôn, xong hỏi một lần). Anh chọn khác thì sửa:
- **14 ngày đếm từ lúc nào** (4.1.3): từ lần hỏi hụt đầu tiên sau câu trả lời dùng được gần nhất, riêng caramos-ota thì đếm liền qua các bản, và bản bị dừng ở 0% thì dừng hẳn. Cách kia: từ lần đầu máy thấy bản đó.
- **Mở Update Center ra không được đi trước lượt** (4.5): lần kiểm và lần cập nhật ở đó cũng hỏi cổng như lần kiểm hằng ngày. Cách kia: ai mở ra thì nhận caramos-ota mới luôn.
- **Dừng khẩn không tới máy đã có caramos-ota mới** (4.10), dù đặt 0% hay gỡ gói khỏi PPA. Cách kia: máy hỏi lại một lần nữa ngay trước khi cài các thay đổi. Riêng bước bàn giao thì lúc nào cũng tự hỏi lại.
- **Chỉ nối vào trang landing thật khi anh đồng ý.** Trước đó, bộ máy được làm và test với máy chủ giả.

## 9. Để người làm tự quyết

- Cách xếp file trong gói.
- Tên các bước.
- Định dạng công cụ so trạng thái.
- Bản vá nào chuyển được thành applet. Đã chốt 22/12/2026 (kế hoạch 2d): 1.7.0 không chuyển bản nào. Bốn trong bảy file thuộc về các applet (danh sách cửa sổ, khay, lịch). Applet riêng thì có uuid khác, nên phải chuyển cả panel lẫn cài đặt applet của mọi tài khoản; CaramOS Looks cũng đang chép từ applet của Mint.
- Thứ tự các mảng trong giai đoạn 2.
- Đã chọn ở vòng soát 4 (20/12), còn đổi được khi làm:
  - tên file `Xsession.d` của bộ chạy: `97caramos-user-steps` (4.3);
  - dấu xong của bàn giao: `/var/lib/caramos/handover-done` (4.5);
  - tỷ lệ phát dần là phần trăm theo từng bản CaramOS, đặt trên `/quan-tri` (4.10);
  - tên lệnh khôi phục: `caramos-restore-mint-look` (4.3).
