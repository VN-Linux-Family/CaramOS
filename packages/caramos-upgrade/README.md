# caramos-upgrade

Gói đưa máy đang chạy CaramOS 1.7 (Linux Mint 22.3, Ubuntu 24.04) lên CaramOS 2 (Linux Mint 27, Ubuntu 26.04), không cần
cài lại máy. Gói lên PPA như các gói khác của CaramOS.

**Chưa phát hành.** Gói đã xem máy, tải về, chạy thử, cất đường quay về CaramOS 1.7 rồi nâng thật được, bằng cửa sổ hay
bằng lệnh.

```bash
sudo caramos-upgrade --check      # máy có lên được không, gói nào tới, gói nào đi, điều gì đang cản
sudo caramos-upgrade --download   # xem như trên, rồi tải đủ phần mềm của bản mới
sudo caramos-upgrade --rehearse   # như trên, rồi chạy thử trọn việc nâng cấp trên một bản sao của máy
sudo caramos-upgrade --report     # đọc lại kết quả lần gần nhất
sudo caramos-upgrade --upgrade    # như trên, hỏi, tạo đường quay về, rồi nâng thật ở lần khởi động sau
sudo caramos-upgrade --disarm     # chưa khởi động lại mà đổi ý: bỏ, máy vẫn như cũ
sudo caramos-upgrade --go-on      # đang nâng dở: khởi động lại để làm nốt
sudo caramos-upgrade --go-back    # đang ở CaramOS 2: khởi động lại và quay về CaramOS 1.7
```

Người dùng không cần gõ lệnh nào ở trên. Ba lệnh dưới đây chạy bằng tài khoản thường, cần quyền thì tự hỏi mật khẩu:

| Lệnh | Ai gọi |
| --- | --- |
| `--window` | Trung tâm cập nhật của CaramOS 1.7; mở lại khi cửa sổ đã đóng thì thấy tiếp chỗ đang làm |
| `--way-back` | dòng "Quay về CaramOS 1.7" trong Trung tâm cập nhật của CaramOS 2; hỏi trước, không có gì xảy ra khi chưa bấm |
| `--reminder` | mỗi lần đăng nhập (`/etc/xdg/autostart`); chỉ hiện khi việc nâng còn dở hay vừa có kết quả mà tài khoản này chưa xem |

Thêm `--yes` để không hỏi gì (vẫn tự khởi động lại bằng tay), `--even-metered` để vẫn tải khi mạng tính tiền theo dung lượng, `--verbose` để xem từng lệnh đã chạy.

| Mã thoát | Nghĩa |
| --- | --- |
| 0 | ổn |
| 3 | máy chưa lên được, hoặc chưa có kết quả nào để đọc |
| 4 | chưa tải đủ |
| 5 | máy đang cài phần mềm khác, hoặc lệnh này đang chạy ở chỗ khác |
| 6 | chạy thử thấy chỗ chưa ổn |
| 130 | người dùng dừng giữa chừng |

## Dùng chung với caramos-convert

1. Phần lớn việc của gói này `caramos-convert` đã làm: cho apt xem trước, chạy thử, nhật ký, một nút dừng, làm tiếp sau
   khi mất điện.
2. Vì vậy các module đó được **dùng chung, không chép**: `src/caramos_convert` là một liên kết sang thư mục của
   `caramos-convert`, nên trong git chỉ có một bản.
3. Lúc dựng gói, `make tree` thay liên kết bằng file thật, vì trên Launchpad không có gói nào nằm bên cạnh.
4. Trên máy, các module nằm riêng trong `/usr/lib/caramos-upgrade`, nên hai gói cài chung một máy được mà không trùng file.
5. Đây là một gói nguồn riêng, không phải gói `.deb` thứ hai của `caramos-convert`: gói kia không bao giờ lên PPA, còn gói
   này thì có, mà một gói nguồn tải lên là lên hết.
6. Không tách ra một thư viện thứ ba: lúc này nó sẽ phải sửa mọi file của `caramos-convert`, ngay trước bản 1.7.0.
7. Cần khác đi ở đâu thì viết ở `caramos_upgrade`: lớp `UpgradeView` kế thừa `View`, `checks.py` gọi lại từng phép kiểm.
8. Trong `caramos-convert`, bốn file `view.py`, `rehearse.py`, `trial.py` và `checks.py` được mở ra cho gói này dùng: vài
   hàm nhận thêm tên thư mục hay chương trình, và `checks.metered()` nói được cả "không biết". Cách chạy của gói đó chỉ
   khác ba điểm, đều có lợi cho nó: apt không gọi hook của máy khi xem trước; trong bản sao, `grub-multi-install` được
   thay bằng bản giả như các chương trình GRUB khác; và chỗ trống phải có tính cả gói 32-bit.
9. Vài hàm dùng chung còn tên có dấu `_` ở đầu. Bản 1.7.0 ra rồi thì đổi tên chúng.
10. Sửa một module của `caramos-convert` thì chạy test của cả hai gói. PR nào cũng chạy cả hai.

## Cửa sổ và câu chữ

| File | Việc |
| --- | --- |
| `window.py` | cửa sổ: lớp con của cửa sổ `caramos-convert` (GTK 3), chỉ khác các trang và nút |
| `pages.py` | chữ của từng trang, không cần GTK |
| `messages.py` | chương trình gửi gì cho cửa sổ; `stages.py` và `cli.py` gọi các hàm ở đây |
| `texts.py` | mỗi điều tìm thấy có một câu nói là gì và một câu nói phải làm gì, dùng chung cho cửa sổ và dòng lệnh |
| `names.py` | tên ứng dụng như trong menu, thay cho tên gói; đọc trước khi nâng |
| `calendars.py` | có ai trên máy có lịch hẹn không. Lịch mới của Mint 27 không đọc chỗ của lịch cũ, nên máy có lịch hẹn thì giữ lịch cũ và không cài lịch mới |

- Tiếng Việt viết trước, tiếng Anh viết riêng.
- Trang nào cũng dùng được chỉ bằng bàn phím, và bắt đầu ở tiêu đề chứ không ở một nút.
- Xem hình mọi trang: `python3 tests/render_window.py --out THU_MUC` (cần Xvfb, `PYTHONPATH` như trong `Makefile`).

`only_one.py` giữ cho cả máy chỉ có một việc nâng cấp một lúc. `reminder.py` nhớ tài khoản nào đã xem kết quả nào.
Chương trình phía sau chết giữa chừng thì cửa sổ nói ra, chứ không đứng im. Máy học sinh của phòng máy không bao giờ được
mời; người trông phòng máy nâng nó bằng tay (mục "Phòng máy" dưới đây). Trang đóng trên máy học sinh thì cửa sổ và
`--upgrade` nói cách ghi tên máy, thay cho "chưa tới lượt".

## Phòng máy

Máy CaramOS 2 và máy CaramOS 1.7 dùng chung một phòng Veyon 4.11 được cả hai chiều (đã thử từng cặp máy giáo viên và máy học sinh trên máy ảo, tháng 12/2026), nên phòng máy lên từng máy
một. Trước hết mọi máy trong phòng cần “Veyon 4.11 (bản mới)” của App Center; máy còn giữ “Veyon 4.7 (bản cũ)” dừng ở
`veyon-old`. Phòng còn dùng Epoptes thì chuyển sang Veyon trước, ngay trên 1.7 (`epoptes-lab`).

Máy giáo viên được mời trong Trung tâm cập nhật như máy khác, nhưng chỉ khi trang của CaramOS đang nhận máy tình nguyện và
máy đã được ghi tên: tỉ lệ phần trăm không bao giờ mời máy trong phòng máy. Máy học sinh không bao giờ được mời, không có dòng
nào trong Trung tâm cập nhật, và không tự làm gì. Người trông phòng máy nâng từng máy học sinh, ngoài giờ học, bằng mật khẩu
quản trị của máy đó, trong Terminal:

```bash
sudo caramos-ota --upgrade-offer on   # ghi tên máy này vào danh sách tình nguyện
sudo caramos-ota --get-upgrade        # cài caramos-upgrade, như nút trong Trung tâm cập nhật
caramos-upgrade --window              # cửa sổ nâng cấp, hỏi mật khẩu quản trị; hay sudo caramos-upgrade --upgrade ngay trong Terminal
```

Bước hai chỉ cần ở máy chưa có caramos-upgrade. Tài khoản của học sinh không tự làm được: cả ba lệnh đều đòi mật khẩu quản
trị (`caramos-ota` chỉ chạy bằng root, cửa sổ hỏi qua polkit `auth_admin_keep`). Phòng máy không có cách chạy một lệnh quản trị
trên mọi máy cùng lúc: chương trình Phòng máy của CaramOS không làm việc đó, còn “Mở chương trình” của Veyon Master chạy lệnh
bằng tài khoản đang đăng nhập ở máy học sinh, nên `sudo` vẫn hỏi mật khẩu trên từng màn hình.

Ngay sau lần xem mới, trước khi tải và chạy thử, máy so với điều người dùng đã đồng ý (`Report.beyond`): gói sẽ bị gỡ, kho sẽ
tắt, kho sẽ đổi địa chỉ và cách quay về. Có thêm điều gì thì cửa sổ hỏi lại (`other-offer`) và nói rõ thêm những gì. Bớt đi thì
không hỏi, vì người dùng đã đồng ý với nhiều hơn thế.

Trang của CaramOS mở việc nâng cho từng máy và đóng lại được bất cứ lúc nào. `stages.is_open` hỏi bằng
`caramos-ota --upgrade-offer ask` (có từ bản 1.x có lời mời lên CaramOS 2) ba lần: trước khi xem máy, trước khi cất đường quay về và ngay trước
khi đặt lệnh nâng. Trang đóng, hay không có câu trả lời, thì máy dừng ở mã `closed` và vẫn như cũ. `--check`, `--download` và
`--rehearse` không hỏi, vì chúng không đổi gì trên máy.

## Máy nào lên được

`support.py` trả lời, theo các gói đang có trên máy chứ không theo tên hệ thống: người dùng và công cụ của Mint đổi được
tên đó.

| Máy | Mã | Kết quả |
| --- | --- | --- |
| CaramOS 1.7 từ các gói, bản Cinnamon hoặc Xfce, nền Mint 22.3, amd64 | | lên được |
| Không phải amd64 | `arch` | từ chối |
| Không có gói nào của CaramOS | `not-caramos` | từ chối |
| Đã là CaramOS 2 | `done` | từ chối |
| Công cụ `mintupgrade` của Mint đã chạy | `byhand` | từ chối, mời nhắn cho CaramOS |
| Đang chuyển dở từ Linux Mint | `converting` | làm nốt việc đó trước |
| CaramOS 1.x chưa sang các gói, hay đang sang dở | `handover` | cập nhật cho xong trước |
| Không có Cinnamon lẫn Xfce của CaramOS | `edition` | từ chối |
| Nền Mint 22, 22.1, 22.2 | `mint-older` | từ chối |
| Nền khác | `base` | từ chối |

## Những phép kiểm

`checks.py` tìm hết trong một lượt, chỉ nói ra chứ không tự sửa. Từng phép kiểm nằm trong `packages.py` (gói và kho),
`computer.py` (máy, driver, thư mục riêng) và `room.py` (chỗ trống). Mỗi mã có một câu tiếng Việt và một câu tiếng Anh
trong `texts.py`.

| Mã | Khi nào | |
| --- | --- | --- |
| `untried` | bản Cinnamon hay Xfce này chưa thử nâng xong lần nào. `--check` trả lời là chưa lên được; `--rehearse` vẫn chạy, vì chỉ có cách đó mới thử được | báo |
| `live` | đang chạy từ USB hay đĩa cài | dừng |
| `file-system` | thư mục hệ thống nằm trên phân vùng không chạy thử được | dừng |
| `cgroup1` | máy khởi động với cgroup v1, systemd của Ubuntu 26.04 không chạy | dừng |
| `veyon-lab` | máy giáo viên của phòng máy Veyon: phòng lên từng máy một được, vì máy 2.0 và máy 1.7 dùng chung một phòng; mọi máy cần Veyon 4.11 trước | báo |
| `veyon-pupil` | máy học sinh của phòng máy Veyon: người trông phòng nâng từng máy bằng mật khẩu quản trị (mục "Phòng máy") | báo |
| `epoptes-lab` | máy giáo viên hay học sinh của phòng máy Epoptes, Ubuntu 26.04 không còn: cả phòng chuyển sang Veyon trước, rồi lên từng máy | dừng |
| `veyon-old` | máy giữ “Veyon 4.7 (bản cũ)” của App Center, bản này không cài được trên Ubuntu 26.04 | dừng |
| `dpkg-broken` | có gói cài dở, hoặc danh sách gói bị hỏng | dừng |
| `nvidia470` | driver NVIDIA 470 hoặc cũ hơn, Ubuntu 26.04 không còn | dừng |
| `offline` | không có mạng, hoặc ngày giờ sai | dừng |
| `lists` | apt không đọc được danh sách kho, ví dụ có dòng viết sai; kèm lời của apt | dừng |
| `source` | kho của CaramOS, Lotus, Mint hay Ubuntu chưa có bản mới, hoặc không trả lời | dừng |
| `foreign-pkg` | gói từ kho người dùng tự thêm, mà không kho nào có cho bản mới; không tính gói đã nhập vào một gói khác của cùng kho (WineHQ) | dừng |
| `held` | gói bị giữ ở bản cũ; gói chỉ có trong kho người dùng tự thêm thì không dừng mà vào `stays`, trừ khi apt không tìm được cách nâng | dừng |
| `missing` | kho chưa có gói mà việc nâng không thể thiếu | dừng |
| `removes` | nâng thì mất gói quan trọng của Mint, bộ khởi động GRUB, gói của CaramOS, phần mềm người dùng tự cài, hoặc ứng dụng có trong menu | dừng |
| `behind` | gói quan trọng của Mint, gói của CaramOS hoặc bộ gõ không lên được bản mới, ví dụ vì bị ghim; hoặc apt chọn bản của Mint dù bản CaramOS dựng mới hơn | dừng |
| `mixed` | kho Mint hay Ubuntu trên máy đã trỏ sang bản mới, có người đang nâng dở bằng tay | dừng |
| `solver` | apt không tìm được cách nâng | dừng |
| `disk`, `boot` | thiếu chỗ | dừng |
| `efi` | máy khởi động bằng UEFI mà `/boot/efi` không có mặt, chỉ cho đọc, hoặc còn dưới 20 MB trống | dừng |
| `unmeasured` | không đo được hệ thống chiếm bao nhiêu chỗ, nên không biết ổ đĩa có đủ chỗ cho Timeshift không | dừng |
| `dkms` | driver dựng riêng cho máy (DKMS) mà không ai mang tới bản cho nhân mới, hay VirtualBox của Oracle cài từ file | dừng |
| `dkms-kernel` | gói driver có trong 26.04 mà không dựng được cho nhân của CaramOS 2 (bảng `TOO_OLD` của `dkms.py`: `broadcom-sta-dkms`, `virtualbox-dkms`, `evdi-dkms`, `virtualbox-7.1` của Oracle) | dừng |
| `mysql-setting` | cài đặt mà MySQL 8.4 không còn (danh sách ở `mysql.py`): còn một dòng thì máy chủ không khởi động được, gói cài lỗi giữa chừng | dừng |
| `mariadb-setting` | cài đặt hay giá trị mà MariaDB 11.8 không nhận nữa (danh sách ở `mysql.py`): còn một dòng thì nâng xong máy chủ không khởi động được | dừng |
| `home` | thư mục riêng của một tài khoản không đọc hay ghi được, hoặc thuộc về người khác | dừng |
| `foreign-src` | kho người dùng tự thêm chưa có bản mới, khi nâng sẽ được tắt | báo |
| `old-address` | địa chỉ kho có ghi tên bản cũ, nên không tự đổi được | báo |
| `stays` | gói khác ở lại bản đang có, vì bị ghim hoặc bản trong kho mới thấp hơn | báo |
| `local-pkg` | gói cài từ file, ở lại bản cũ | báo |
| `dropped` | gói của Ubuntu hay Mint mà bản mới không còn, ở lại bản cũ | báo |
| `mysql`, `mariadb` | máy có máy chủ dữ liệu mà bản mới đổi dữ liệu sang kiểu bản cũ không đọc lại được | báo |
| `postgresql` | PostgreSQL bản cũ có dữ liệu: ở lại máy, chạy tiếp, không được cập nhật nữa; chủ máy tự chuyển dữ liệu sau khi nâng | báo |
| `encrypted-home` | thư mục riêng đang khóa vì mã hóa | báo |
| `unseen-home` | thư mục riêng lúc này không có trên máy, hoặc tài khoản do máy chủ quản lý | báo |
| `battery`, `metered` | pin yếu, mạng tính tiền theo dung lượng | báo |
| `metered-unknown` | không hỏi được mạng có tính tiền hay không; vẫn tải được | báo |

Veyon có trên máy thì được gọi tên khi tính, để apt nâng chứ không gỡ. File ghim “Veyon 4.7 (bản cũ)” của App Center không
được chép vào chỗ xem trước: máy đã dừng vì `veyon-old`, còn những điều khác được tính như khi người dùng đã sang bản mới.

Máy lên cùng một nhân với ISO của CaramOS 2: `kernel.py` ghi tên danh sách nhân đó ở một chỗ duy nhất
(`generic-hwe-26.04-edge`, tức Linux 7.3), và driver NVIDIA dựng sẵn, phép kiểm DKMS đều theo nó. Danh sách nhân cũ của máy
được gỡ, để máy không tải thêm Linux 7.0 mà không bao giờ dùng. Bản nhân đang chạy thì ở lại. Khi `generic-hwe-26.04` đã có
7.3 thì đổi tên ở đó và ở `caramos_ota/series.py`; `tests/test_kernel.py` báo khi hai nơi khác nhau.

Máy có phần mềm 32-bit (Wine, Steam) thì mỗi thư viện phải cùng số phiên bản ở cả hai loại. Mint 27 tự dựng GTK 3 chỉ cho
64-bit, nên trên máy như vậy, `view.py` chọn bản GTK 3 của Ubuntu, bản có đủ cả hai. Không làm vậy thì cả bộ GTK 3 ở lại bản cũ.

Driver có tên khác trong 26.04 nằm ở một bảng (`SUCCESSORS` của `drivers.py`): `bcmwl-kernel-source` thành
`broadcom-sta-dkms`. Máy dùng máy in Canon CAPT được thêm `caramos-canon-capt-libs`, thay cho hai thư viện 32-bit cũ.

Tên và địa chỉ kho của người dùng hiện trên màn hình, và nằm trong `report.json`, `order.json` ở
`/var/cache/caramos-upgrade`. Chỉ root đọc được hai file đó. Mật khẩu trong địa chỉ kho không hiện.

## Kho của bản mới

`sources.py` đổi `noble` thành `resolute` và `zena` thành `adrien`, chỉ ở chỗ ghi tên bản phát hành. `view.py` đưa kết quả
cho apt đọc trong `/var/cache/caramos-upgrade`; `/etc/apt` không đổi. Chạy `--check` mà chưa tải gì thì thư mục đó mất đi
khi lệnh chạy xong. Kho của
CaramOS và Lotus lấy từ `apt/`. Ở đó còn có `caramos-xfdesktop4.pref`, cùng nội dung với file của `caramos-settings-xfce` 2.0: thiếu nó
thì apt lấy bản `xfdesktop4` của Mint, vì file của gói chỉ có mặt khi việc nâng đã xong. Máy thử dùng PPA thử thì đặt thêm file `.sources` vào `/etc/caramos-upgrade.d`, thư mục mà
chỉ root ghi được.

Ba nơi phát hành để mỗi bản Ubuntu ở một địa chỉ riêng: pgAdmin 4, MEGA, OneDrive. Địa chỉ cũ và mới nằm trong một bảng duy nhất
(`MOVED` của `sources.py`). Địa chỉ mới chỉ được dùng khi nó trả lời lúc xem máy; không trả lời thì kho đó tắt và được báo như
mọi kho khác. Thêm một dòng vào bảng thì phải mở thử địa chỉ mới trước.

Gói bị gỡ luôn được giữ lại cài đặt (không `purge`), kể cả khi apt của máy được đặt khác: script của Dropbox lỗi khi bị gỡ sạch trên 26.04.

## Tải về

`fetch.py` tải vào `/var/cache/caramos-upgrade/archives`, không đụng tới danh sách kho, thư mục tải và dấu của apt trên máy.
Gói từ kho nằm ngay trên ổ đĩa của máy cũng được chép vào đó.
Phần đã tải được giữ lại giữa các lần, nhưng 30 ngày không dùng tới (không xem, tải hay chạy thử lại) thì `way-back --tidy`
bỏ đi; việc nâng đã đặt hay đang chạy thì không bao giờ. Mỗi lần chạy, từng file có sẵn được so với danh sách có chữ ký: file sai thì tải lại,
file không còn cần thì xóa.

| Mã | Khi nào |
| --- | --- |
| `fetch-metered` | mạng tính tiền theo dung lượng, mà chưa có `--even-metered` |
| `fetch-offline` | mất mạng, đợi hơn một tiếng vẫn chưa có lại (sau một phút không tải được gì, cửa sổ đã nói là đang đợi mạng) |
| `fetch-room` | ổ đĩa gần đầy |
| `fetch-renewed` | kho vừa đổi gói; chương trình tự xem lại từ đầu, quá ba lần mới báo |
| `fetch-damaged` | file tải về sai, tải lại vẫn sai |
| `fetch-failed` | lỗi khác, kèm lời của apt |

## Chạy thử

`rehearse.py` tạo một bản sao của máy bằng overlay, không có mạng, rồi làm trong đó đúng những việc mà máy thật sẽ làm:

1. `account.py` đọc cài đặt của từng tài khoản.
2. `steps.py` nâng các gói, đổi kho sang bản mới, tạo initrd và menu khởi động. Gói lỗi thì sửa rồi thử lại, tối đa ba lần.
   Trước đó, nếu GRUB còn nhớ tên một ổ đĩa không còn trên máy (đã thay ổ, hoặc máy được nhân bản) thì tên đó được quên đi;
   để nguyên thì gói GRUB cài lỗi, vì không có ai ngồi trả lời câu hỏi của nó. Ổ nào còn trên máy thì tên vẫn được giữ.
   Ổ đĩa có đó mà GRUB không ghi được (không có khoảng trống trước phân vùng đầu) thì lần thử sau bỏ qua việc ghi: bộ khởi
   động đang có trên ổ ở lại. `apt -f install` chỉ được gọi khi nó không gỡ thêm gói nào ngoài những gói đã báo trước.
3. `finish.py` kiểm bản sao như kiểm một máy vừa nâng xong.
4. `account.py` đọc lại từng tài khoản và so với lúc đầu.
5. Bản sao bị xóa. Mất điện giữa chừng thì lần khởi động sau xóa nốt.

Bản sao không có ổ đĩa thật nên việc ghi bộ khởi động chỉ được ghi lại chứ không làm, và câu "máy lên được" có nói rõ
điều đó. Dịch vụ, màn hình đăng nhập và phiên làm việc cũng không chạy trong đó.

`account.py` đọc dconf của mọi tài khoản, và trên Xfce đọc thêm các file kênh của xfconf: theme, icon, con trỏ, plugin
của panel.

| Mã | Khi nào | |
| --- | --- | --- |
| `package`, `apt` | có gói cài không xong | dừng |
| `dpkg`, `depends` | cài xong mà dpkg hay apt vẫn thấy lỗi | dừng |
| `removed` | mất gói mà lúc xem máy không báo | dừng |
| `missing`, `unwanted` | thiếu gói phải có, hoặc còn gói Mint gỡ | dừng |
| `caramos` | chưa đủ gói của CaramOS 2 | dừng |
| `typing` | Lotus vẫn là bản dựng cho Ubuntu 24.04; hai bản cùng số nên phải so cả phần phụ thuộc | dừng |
| `login` | thiếu chương trình đăng nhập hoặc phiên của giao diện | dừng |
| `identity` | file tên hệ thống còn ghi bản cũ | dừng |
| `setting` | ngôn ngữ, múi giờ, bàn phím hay tên máy khác với trước khi nâng | dừng |
| `source` | còn kho của bản cũ, thiếu kho của CaramOS, hoặc apt của chính máy đó báo lỗi về các kho | dừng |
| `initrd`, `grub` | nhân mới chưa có phần khởi động, hoặc chưa ghi được menu | dừng |
| `module` | driver DKMS không dựng được cho nhân mới | dừng |
| `picture`, `network` | nhân mới không có driver cho card màn hình, card Wi-Fi hay card mạng đang chạy; hoặc module và thư viện của NVIDIA khác phiên bản (`devices.py`) | dừng |
| `system` | mất một file không thuộc gói nào mà không cất riêng được (xem `saved`) | dừng |
| `place` | việc nâng ghi vào thư mục riêng của một tài khoản | dừng |
| `account` | cài đặt của một tài khoản không đọc được, hoặc bị đổi | dừng |
| `room`, `copy`, `changed` | thiếu chỗ, không tạo được bản sao, máy cứ thay đổi trong lúc chạy thử | dừng |
| `data` | việc nâng làm mất hay ghi đè dữ liệu của một phần mềm (file trong `/var/lib/<tên>`, hay của tài khoản riêng của phần mềm), hoặc một cơ sở dữ liệu MySQL hay MariaDB không còn sau khi thử. Dữ liệu mà chính MySQL hay MariaDB chuyển sang bản mới thì không tính | dừng |
| `rewritten` | việc nâng ghi đè một file không thuộc gói nào mà không cất riêng được | dừng |
| `untried` | bản có tên trong `UNTRIED` của `rehearse.py`: chưa có lần chạy thử trọn vẹn nào thành công trên máy cài thật, nên chưa máy nào được báo là lên được. Có rồi thì bỏ tên bản đó đi | dừng |
| `closed` | thư mục riêng đang khóa vì mã hóa | báo |
| `away` | thư mục riêng nằm trên một ổ mà bản sao không đọc được | báo |
| `lost-app`, `lost-program`, `lost-look`, `lost-applet`, `lost-plugin`, `lost-setting`, `lost-session` | thứ một tài khoản đang dùng mà bản mới không còn | báo |
| `kept` | file cài đặt được giữ như người dùng đã sửa | báo |
| `saved` | file không thuộc gói nào sẽ bị ghi đè hoặc mất, cả khi một gói mới có file ở đúng chỗ đó. Bản cũ được cất vào `/var/backups/caramos-1.7` trước khi nâng (`aside.py`) | báo |

File nằm trong `/usr` (trừ `/usr/local`) mà script của một gói có nhắc tên thì do chính script đó tạo ra: không dừng, cũng không
báo. Không cất riêng được khi file nằm ngoài các thư mục của hệ thống (như `/srv`), khi có hơn 1000 file, hoặc khi tổng cộng hơn
100 MiB.

`stages.run()` nối ba phần. Chạy thử ổn thì nó ghi `order.json`. Máy thay đổi trong lúc chạy thử thì chương trình dừng ngay
và xem lại từ đầu, quá ba lần mới báo. `stages.rehearsed()` chỉ trả lời khi gói, tài khoản, kho và cài đặt apt của máy vẫn
đúng như lúc chạy thử, và mọi file đã tải vẫn còn đủ, không sai. `--report` chỉ so máy, không đọc lại các file đã tải; máy
đã khác thì nó nói kết quả này đã cũ.

## Nâng thật

Từ đây tới lúc khởi động lại, máy vẫn chưa đổi gì. `stages.upgrade()` làm lần lượt:

1. Xem lại máy từ đầu. Có điều gì cản, hoặc kho đã khác lúc chạy thử, thì dừng hay chạy thử lại.
2. Tạo đường quay về (`wayback.py`). Không tạo được thì dừng.
3. Giữ khóa của apt, so máy và các file đã tải thêm một lần, rồi ghi nhật ký `/var/lib/caramos/upgrading` và liên kết
   `/system-update` (`arm.py`). Nhật ký có trước, liên kết có sau; bỏ thì làm ngược lại. Mất điện ở giữa thì lần khởi động
   sau tự bỏ nốt.

Lần khởi động sau, systemd thấy `/system-update` nên vào `system-update.target`: không mạng, không màn hình đăng nhập.

| Dịch vụ | Chạy khi | Làm gì |
| --- | --- | --- |
| `caramos-upgrade-offline.service` | có `/system-update` của gói này | nâng, rồi khởi động lại |
| `caramos-upgrade-resume.service` | có nhật ký | làm tiếp lần dở, xem lần khởi động đầu tiên của CaramOS 2; màn hình đăng nhập phải chờ |
| `caramos-upgrade-finish.timer` | có `/var/lib/caramos/after-upgrade` | phần cần mạng, thử lại mỗi nửa tiếng |
| `caramos-upgrade.service` | người dùng mở cửa sổ | `engine.py`, tới lúc khởi động lại |

Hai dịch vụ đầu chạy `at-start`, một script sh. Nó không viết bằng Python vì chính Python cũng được thay trong lúc nâng: mất
điện đúng lúc đó thì `python3` có thể không chạy được, khi ấy script tìm bản Python khác trên máy, hoặc để dpkg và apt sửa từ
các file đã tải. Script xóa `/system-update` trước mọi việc khác, nên máy không bao giờ vào `system-update.target` mãi.

`offline.py` làm theo nhật ký:

- **Trước gói đầu tiên**: pin còn dưới 20% mà không cắm sạc, máy đã đổi, một file tải về bị hỏng, hoặc ổ đĩa không còn đủ
  chỗ thì bỏ, ghi kết quả, khởi động lại vào CaramOS 1.7.
- **Trong lúc nâng**: không dịch vụ nào được khởi động (`policy-rc.d`), giữ khóa của caramos-ota, màn hình ghi số phần trăm.
- **Sau khi mất điện**: `dpkg --configure -a` và `apt -f install` trước, rồi làm tiếp. Từ lúc đó apt chỉ thấy các file đã tải (kho
  `here/` trong thư mục tạm của gói, `view.only_the_files()`, làm trước khi đổi gói đầu tiên) và nhận trọn danh sách của lần xem đầu: gói nào
  vào, gói nào ra. Để apt tự tính lại từ máy đang dở với cả kho của bản mới thì nó đòi gói chưa ai tải, mà lúc đó chưa có mạng.
- **File đã tải bị mất**: màn hình khởi động không mời "làm tiếp" nữa, chỉ còn đường quay về. Sau khi đăng nhập, "Thử lại" tải bù rồi
  mới khởi động lại (`cli.go_on`).
- **Script của gói không đợi ghi xuống đĩa** như dpkg. File chúng ghi trong nửa phút trước lúc mất điện có thể toàn số 0, mà dpkg vẫn ghi là
  gói đã cài xong. Vì vậy `again.py` chạy lại script của các gói vừa xong trong phút cuối trước đó,
  đúng như dpkg chạy. Không dùng `dpkg-reconfigure`: nó hỏi lại câu hỏi của gói, và với `locales` thì xóa mất `LANG` của máy.
- **Ba lần khởi động mà chưa xong**: hỏi trên màn hình khởi động, phím 1 làm tiếp, phím 2 quay về. Không ai bấm trong hai
  phút thì vào màn hình đăng nhập, kèm mấy dòng giải thích ở tty. Vì vậy máy không bao giờ khởi động lại mãi.

`after.py` xem lần khởi động đầu tiên của CaramOS 2 bằng `finish.look()`. Chỗ nặng (`STOPS` trong `offline.py`) thì làm lại
các gói; chỗ nhẹ thì ghi vào kết quả. Ổn thì xóa nhật ký. Khi có mạng, nó xóa các file đã tải, chạy `apt-get update`, cài bản
mới hơn của gói CaramOS nếu không kéo theo gì khác, đếm các gói khác đang chờ, và chạy `caramos-ota --check`.

Kết quả nằm ở `/var/lib/caramos/upgraded.json`, mọi tài khoản đọc được. Mã, câu chữ và các ghi chú ở `endings.py`. Tin nhắn
giữa chương trình và cửa sổ ở đầu `engine.py`. Nhật ký chi tiết: `/var/log/caramos-upgrade.log`.

Gói không gỡ được khi đang nâng dở. Đang chờ khởi động lại mà gỡ thì việc nâng được bỏ trước.

## Đường quay về

Trước khi nâng thật, `wayback.py` cất lại hệ thống đang chạy để trong 30 ngày máy quay về CaramOS 1.7 được. Không cất được thì
không nâng.

| Hàm | Việc |
| --- | --- |
| `choose(computer)` | máy này dùng cách nào, cần bao nhiêu chỗ, vì sao |
| `make(way, tell)` | cất; lỗi thì `WayBackFailed` và không để lại gì. Tự giữ khóa của `caramos-ota` và của dpkg |
| `exists(root)` | bản đã cất, hoặc `None` |
| `restore_at_next_start(root)` | lần khởi động sau sẽ quay về |
| `forget(root)` | bỏ bản đã cất, trả lại chỗ trống |

Có ba cách, lấy cách đầu tiên dùng được:

1. **Timeshift**, khi người dùng đã cài đặt nó và ổ còn chỗ. Timeshift không cất quyền riêng của chương trình (capability, như của `ping`), nên
   `way.json` ghi lại để lúc về đặt lại.
2. **Bản sao của chính mình** trong `/var/lib/caramos-upgrade/before-2.0`; trên btrfs là một bản chụp. Ổ riêng của `/boot`, `/usr`,
   `/var` và phân vùng UEFI cũng được cất.
3. **Không có**, kèm lý do. Máy không được nâng.

Bản sao được chép hai lượt. Lượt đầu lâu, máy vẫn dùng bình thường; lượt sau ngắn, lấy những gì vừa đổi, và máy chủ cơ sở dữ liệu
đứng yên trong lúc đó. Sau đó `rsync` so lại từng tên, cỡ, ngày, quyền, và chương trình đọc lại 400 file để so nội dung.
File một chương trình đang ghi đúng lúc ấy có thể là bản cũ hoặc bản mới, như khi mất điện. `way.json` được ghi sau cùng, rồi thư mục mới
nhận tên thật: thiếu một trong hai thì không có đường quay về. Mất điện giữa chừng thì lần sau chép tiếp phần còn thiếu.

Hai điều chỉ thấy được trên máy thật, đừng bỏ đi khi sửa:

- **Cỡ và ngày của file không nói lên điều gì.** Mất điện để lại những file đúng cỡ, đúng ngày mà bên trong toàn số 0 (2308 file ở lần thử
  đầu), và hai bản phát hành có những file cùng cỡ cùng ngày mà nội dung khác nhau. Vì vậy lúc quay về mọi file được ghi lại từ đầu, và
  lần cất sau một lần bị cắt so nội dung từng file.
- **`mkinitramfs` lặng lẽ bỏ qua script nằm ở nơi không được chạy chương trình,** như `/run`. `make()` mở initrd vừa tạo ra xem script có trong
  danh sách chạy không.

### Cái gì về như cũ, cái gì giữ như bây giờ

`system.py` là nơi duy nhất ghi quy tắc này. `room.py` đo chỗ trống theo đúng quy tắc đó.

| | |
| --- | --- |
| Về như trước khi nâng | `/usr`, `/etc`, `/var`, `/boot`, phần khởi động, máy in, ứng dụng đã cài, file của gói trong `/opt` và `/usr/local` |
| Giữ như bây giờ | `/home`, `/root`, `/srv`, thư mục lạ ở gốc, thứ người dùng tự đặt vào `/opt` và `/usr/local`, `/var/opt`, `/var/local`, nhật ký `/var/log`, thư, crontab, `/var/www`, thiết bị Bluetooth, vân tay |
| Giữ như bây giờ, dù nằm giữa thư mục của hệ thống | thư mục riêng của tài khoản ở bất cứ đâu, nơi thật của `/home` khi nó là liên kết hay `bind` (như `/var/home`), thư mục lạ ngay trong `/var` và `/usr`. `back.py` tìm lại một lần nữa lúc quay về, vì có thứ chỉ có sau khi nâng |
| Giữ như bây giờ, lấy từ `/etc` hiện tại | tài khoản, mật khẩu, nhóm, mạng Wi-Fi và VPN, các ổ đĩa khác trong `fstab` và `crypttab`. Ổ mà bản cũ chưa mở bao giờ được thêm `nofail`, để ổ hỏng không chặn máy khởi động |
| Không cất, không đụng tới | Docker, Podman, LXD, máy ảo của libvirt, Flatpak, snap, file swap, các file tải về |

`/etc` lúc đang dùng CaramOS 2 và dữ liệu trong `/var/lib` lúc đó (cơ sở dữ liệu, dịch vụ có sẵn hay cài thêm sau khi nâng) được để vào
`/var/lib/caramos-upgrade/after-2.0`, cũng 30 ngày, kèm `DOC-TRUOC.txt`. Ổ không đủ chỗ cho cả dữ liệu cũ lẫn mới thì máy không quay về, và nói
vì sao: không ai mất dữ liệu mà không biết.

### Quay về chạy ở đâu

Không chạy trong hệ thống đang bị thay: mất điện lúc `/usr` mới xong một nửa thì systemd không lên nổi nữa. Vì vậy
`/boot/caramos-before` có một nhân và một initrd riêng, và menu khởi động có mục "Quay về CaramOS 1.7"
(`/etc/grub.d/42_caramos_before`). Initrd chạy `data/way-back.sh`, nó mở các ổ đĩa rồi chạy `back.py` bằng Python và rsync của chính bản sao.

- File `/boot/caramos-before/go` làm mục đó tự được chọn, cho tới khi quay về xong. Mất điện lúc nào thì lần bật sau làm tiếp lúc ấy.
- Khi file đầu tiên sắp bị thay, `go` có thêm chữ `restoring`. Trước lúc đó, có lỗi gì thì máy vẫn nguyên và khởi động lại vào CaramOS 2. Sau lúc
  đó thì lần khởi động nào cũng vào đây cho tới khi xong, kể cả khi thiếu một ổ đĩa: máy đang dở, không được nói là "chưa có gì thay đổi".
- CaramOS 2 không lên thì chọn mục đó trong menu. Máy hỏi lại, gõ `co` rồi Enter. Sau một lần khởi động hỏng, GRUB tự hiện menu 30 giây.
  Máy BIOS dùng btrfs, hoặc LVM mà `/boot` không có ổ riêng, thì GRUB không ghi lại được lần hỏng đó, nên khi còn đường quay về, menu hiện 5 giây
  mỗi lần bật máy.
- Ổ đĩa có mã hóa: initrd hỏi mật khẩu bằng tiếng Anh, nên có thêm một câu tiếng Việt ở trên, kèm phông chữ của nó.
- Menu cũng không lên thì khởi động từ USB CaramOS hay Linux Mint, mở ổ đĩa của máy trong trình quản lý file, rồi chép và dán lệnh này vào cửa sổ
  dòng lệnh. Nếu gõ tay thì tắt tiếng Việt trước (bấm chữ V trên thanh panel), không thì `var` thành `vả`:

  ```bash
  sudo sh /media/*/*/var/lib/caramos-upgrade/quay-ve.sh
  ```

- UEFI: chỉ các thư mục của bộ khởi động mình được đưa về, không đụng tới của Windows. Secure Boot đã nâng mức tối thiểu trong lúc dùng
  CaramOS 2 thì bộ khởi động mới ở lại, vì máy không nhận bộ cũ nữa. Không đọc được mức đó thì cũng vậy.
  Tệp nào của bộ mới bị mất thì lấy tệp của bộ cũ bù vào.
- BIOS: `grub-install` của bản cũ ghi lại phần đầu ổ đĩa. Không ghi được thì phần của bản mới ở lại, nó vẫn đọc được menu cũ.

### Cho Trung tâm cập nhật

`/usr/lib/caramos-upgrade/way-back` nhận đúng một trong năm lệnh. Tài khoản thường gọi được `--state`:

| Lệnh | Việc |
| --- | --- |
| `--state` | JSON: `kind`, `days_left`, `bytes`, `armed`, và ba câu `title`, `question`, `until` theo ngôn ngữ của máy |
| `--go-back` | lần khởi động sau quay về; nơi gọi tự khởi động lại máy |
| `--restart` | như `--go-back`, rồi khởi động lại máy; cửa sổ gọi lệnh này sau khi hỏi mật khẩu |
| `--forget` | bỏ bản đã cất |
| `--tidy` | việc hằng ngày của `caramos-upgrade-tidy.timer`: quá 30 ngày thì bỏ (hai lần xem liền nhau đều thấy quá hạn, phòng khi đồng hồ sai; đã bấm quay về thì không bỏ), bản cất dở thì bỏ sau 3 ngày; phần đã tải thì bỏ khi máy đã quay về, hay khi 30 ngày không dùng tới, trừ lúc việc nâng đã đặt hay đang chạy |

Mã thoát: 0 xong, 3 không có đường quay về, 5 việc nâng cấp đang chạy. Gỡ hẳn gói (`purge`) thì mất cả bản đã cất, nên bước `finish` không
được làm việc đó khi còn trong 30 ngày.

## Dữ liệu của Mint

`data/mint-27.json` ghi những gói mà công cụ nâng cấp của Mint thêm, gỡ và giữ, cùng số phiên bản của công cụ đó. Bảng do
`tools/mint_data.py` đọc từ gói `mintupgrade` mà không chạy dòng nào trong đó.

```bash
make check-mint-data                       # so với gói Mint đang phát, khác thì báo lỗi
python3 -I tools/mint_data.py write        # đọc lại; xem kỹ phần đổi rồi hẵng commit
```

Workflow `mint-upgrade-data.yml` so mỗi ngày một lần. Nó cũng báo khi Mint sửa các bước nâng cấp (`checks.py` của họ): lúc
đó phải đọc xem bước nào đổi, rồi mới ghi lại bảng.

## Test

```bash
make test    # dựng .deb rồi chạy tests/; cần caramos-convert và caramos-desktop bên cạnh
make deb     # dựng trong container Ubuntu 24.04 và kiểm bằng lintian
```

Test chạy apt và dpkg thật với những kho nhỏ tự dựng, trên một máy giả nằm trong một thư mục. Test với gói thật của Mint
chỉ chạy khi có biến `CARAMOS_MINTUPGRADE_DEB`.
