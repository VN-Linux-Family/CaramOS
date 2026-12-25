# caramos-upgrade

Gói đưa máy đang chạy CaramOS 1.7 (Linux Mint 22.3, Ubuntu 24.04) lên CaramOS 2 (Linux Mint 27, Ubuntu 26.04), không cần
cài lại máy. Gói lên PPA như các gói khác của CaramOS.

**Chưa phát hành.** Gói đã xem máy, tải về và chạy thử được. Nâng thật, đường quay về và cửa sổ cho người dùng chưa có, nên
không lệnh nào dưới đây đổi gì trên máy.

```bash
sudo caramos-upgrade --check      # máy có lên được không, gói nào tới, gói nào đi, điều gì đang cản
sudo caramos-upgrade --download   # xem như trên, rồi tải đủ phần mềm của bản mới
sudo caramos-upgrade --rehearse   # như trên, rồi chạy thử trọn việc nâng cấp trên một bản sao của máy
sudo caramos-upgrade --report     # đọc lại kết quả lần gần nhất
```

Thêm `--even-metered` để vẫn tải khi mạng tính tiền theo dung lượng, `--verbose` để xem từng lệnh đã chạy.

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
| `veyon-lab` | máy giáo viên hay học sinh của phòng máy Veyon | dừng |
| `epoptes-lab` | máy giáo viên hay học sinh của phòng máy Epoptes, Ubuntu 26.04 không còn: cả phòng chuyển sang Veyon trước | dừng |
| `veyon-old` | máy giữ “Veyon 4.7 (bản cũ)” của App Center, bản này không cài được trên Ubuntu 26.04 | dừng |
| `dpkg-broken` | có gói cài dở, hoặc danh sách gói bị hỏng | dừng |
| `nvidia470` | driver NVIDIA 470 hoặc cũ hơn, Ubuntu 26.04 không còn | dừng |
| `offline` | không có mạng, hoặc ngày giờ sai | dừng |
| `lists` | apt không đọc được danh sách kho, ví dụ có dòng viết sai; kèm lời của apt | dừng |
| `source` | kho của CaramOS, Lotus, Mint hay Ubuntu chưa có bản mới, hoặc không trả lời | dừng |
| `foreign-pkg` | gói từ kho người dùng tự thêm, mà không kho nào có cho bản mới | dừng |
| `held` | gói bị giữ ở bản cũ | dừng |
| `missing` | kho chưa có gói mà việc nâng không thể thiếu | dừng |
| `removes` | nâng thì mất gói quan trọng của Mint, bộ khởi động GRUB, gói của CaramOS, phần mềm người dùng tự cài, hoặc ứng dụng có trong menu | dừng |
| `behind` | gói quan trọng của Mint, gói của CaramOS hoặc bộ gõ không lên được bản mới, ví dụ vì bị ghim; hoặc apt chọn bản của Mint dù bản CaramOS dựng mới hơn | dừng |
| `mixed` | kho Mint hay Ubuntu trên máy đã trỏ sang bản mới, có người đang nâng dở bằng tay | dừng |
| `solver` | apt không tìm được cách nâng | dừng |
| `disk`, `boot` | thiếu chỗ | dừng |
| `efi` | máy khởi động bằng UEFI mà `/boot/efi` không có mặt, chỉ cho đọc, hoặc còn dưới 20 MB trống | dừng |
| `unmeasured` | không đo được hệ thống chiếm bao nhiêu chỗ, nên không biết ổ đĩa có đủ chỗ cho Timeshift không | dừng |
| `dkms` | driver dựng riêng cho máy (DKMS) mà không ai mang tới bản cho nhân mới | dừng |
| `home` | thư mục riêng của một tài khoản không đọc hay ghi được, hoặc thuộc về người khác | dừng |
| `foreign-src` | kho người dùng tự thêm chưa có bản mới, khi nâng sẽ được tắt | báo |
| `old-address` | địa chỉ kho có ghi tên bản cũ, nên không tự đổi được | báo |
| `stays` | gói khác ở lại bản đang có, vì bị ghim hoặc bản trong kho mới thấp hơn | báo |
| `local-pkg` | gói cài từ file, ở lại bản cũ | báo |
| `dropped` | gói của Ubuntu hay Mint mà bản mới không còn, ở lại bản cũ | báo |
| `encrypted-home` | thư mục riêng đang khóa vì mã hóa | báo |
| `unseen-home` | thư mục riêng lúc này không có trên máy, hoặc tài khoản do máy chủ quản lý | báo |
| `battery`, `metered` | pin yếu, mạng tính tiền theo dung lượng | báo |
| `metered-unknown` | không hỏi được mạng có tính tiền hay không; vẫn tải được | báo |

Veyon có trên máy thì được gọi tên khi tính, để apt nâng chứ không gỡ. File ghim “Veyon 4.7 (bản cũ)” của App Center không
được chép vào chỗ xem trước: máy đã dừng vì `veyon-old`, còn những điều khác được tính như khi người dùng đã sang bản mới.

Máy có phần mềm 32-bit (Wine, Steam) thì mỗi thư viện phải cùng số phiên bản ở cả hai loại. Mint 27 tự dựng GTK 3 chỉ cho
64-bit, nên trên máy như vậy, `view.py` chọn bản GTK 3 của Ubuntu, bản có đủ cả hai. Không làm vậy thì cả bộ GTK 3 ở lại bản cũ.

Tên và địa chỉ kho của người dùng hiện trên màn hình, và nằm trong `report.json`, `order.json` ở
`/var/cache/caramos-upgrade`. Chỉ root đọc được hai file đó. Mật khẩu trong địa chỉ kho không hiện.

## Kho của bản mới

`sources.py` đổi `noble` thành `resolute` và `zena` thành `adrien`, chỉ ở chỗ ghi tên bản phát hành. `view.py` đưa kết quả
cho apt đọc trong `/var/cache/caramos-upgrade`; `/etc/apt` không đổi. Chạy `--check` mà chưa tải gì thì thư mục đó mất đi
khi lệnh chạy xong. Kho của
CaramOS và Lotus lấy từ `apt/`. Ở đó còn có `caramos-xfdesktop4.pref`, cùng nội dung với file của `caramos-settings-xfce` 2.0: thiếu nó
thì apt lấy bản `xfdesktop4` của Mint, vì file của gói chỉ có mặt khi việc nâng đã xong. Máy thử dùng PPA thử thì đặt thêm file `.sources` vào `/etc/caramos-upgrade.d`, thư mục mà
chỉ root ghi được.

## Tải về

`fetch.py` tải vào `/var/cache/caramos-upgrade/archives`, không đụng tới danh sách kho, thư mục tải và dấu của apt trên máy.
Gói từ kho nằm ngay trên ổ đĩa của máy cũng được chép vào đó.
Phần đã tải được giữ lại giữa các lần. Mỗi lần chạy, từng file có sẵn được so với danh sách có chữ ký: file sai thì tải lại,
file không còn cần thì xóa.

| Mã | Khi nào |
| --- | --- |
| `fetch-metered` | mạng tính tiền theo dung lượng, mà chưa có `--even-metered` |
| `fetch-offline` | mất mạng, đợi một lúc vẫn chưa có lại |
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
| `source` | còn kho của bản cũ, thiếu kho của CaramOS, hoặc apt của chính máy đó báo lỗi về các kho | dừng |
| `initrd`, `grub` | nhân mới chưa có phần khởi động, hoặc chưa ghi được menu | dừng |
| `module` | driver DKMS không dựng được cho nhân mới | dừng |
| `system` | mất một file không thuộc gói nào | dừng |
| `place` | việc nâng ghi vào thư mục riêng của một tài khoản | dừng |
| `account` | cài đặt của một tài khoản không đọc được, hoặc bị đổi | dừng |
| `room`, `copy`, `changed` | thiếu chỗ, không tạo được bản sao, máy cứ thay đổi trong lúc chạy thử | dừng |
| `rewritten` | việc nâng ghi đè một file mà người dùng đã tạo hoặc đã sửa | dừng |
| `untried` | bản có tên trong `UNTRIED` của `rehearse.py`: chưa có lần chạy thử trọn vẹn nào thành công trên máy cài thật, nên chưa máy nào được báo là lên được. Có rồi thì bỏ tên bản đó đi | dừng |
| `closed` | thư mục riêng đang khóa vì mã hóa | báo |
| `away` | thư mục riêng nằm trên một ổ mà bản sao không đọc được | báo |
| `lost-app`, `lost-program`, `lost-look`, `lost-applet`, `lost-plugin`, `lost-setting`, `lost-session` | thứ một tài khoản đang dùng mà bản mới không còn | báo |
| `kept` | file cài đặt được giữ như người dùng đã sửa | báo |

`stages.py` nối ba phần. Chạy thử ổn thì nó ghi `order.json`. Máy thay đổi trong lúc chạy thử thì chương trình dừng ngay và
xem lại từ đầu, quá ba lần mới báo. Phần nâng thật sau này bắt đầu từ `stages.rehearsed()`: hàm này chỉ trả lời khi gói,
tài khoản, kho và cài đặt apt của máy vẫn đúng như lúc chạy thử, và mọi file đã tải vẫn còn đủ, không sai. `--report` chỉ
so máy, không đọc lại các file đã tải; máy đã khác thì nó nói kết quả này đã cũ.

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
