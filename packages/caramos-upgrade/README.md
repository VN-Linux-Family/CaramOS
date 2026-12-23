# caramos-upgrade

Gói đưa máy đang chạy CaramOS 1.7 (Linux Mint 22.3, Ubuntu 24.04) lên CaramOS 2 (Linux Mint 27, Ubuntu 26.04), không cần
cài lại máy. Gói lên PPA như các gói khác của CaramOS.

**Chưa phát hành, và mới có phần xem trước.** Lệnh dưới đây không đổi gì trên máy. Tải về, chạy thử, nâng thật và cửa sổ
cho người dùng chưa có.

```bash
sudo caramos-upgrade --check             # máy có lên được không, gói nào tới, gói nào đi, điều gì đang cản
sudo caramos-upgrade --check --verbose   # kèm từng lệnh đã chạy
```

Mã thoát: 0 là lên được, 3 là chưa lên được, 5 là máy đang cài phần mềm khác hoặc lệnh này đang chạy ở chỗ khác.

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
8. `caramos-convert` chỉ sửa một file, `view.py`: tách phần đọc kết quả của apt thành hàm `_changes`, và cho
   `_without_ours` nhận thêm cách chọn. Gói đó chạy vẫn như cũ.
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

`checks.py` tìm hết trong một lượt, chỉ nói ra chứ không tự sửa. Mỗi mã có một câu tiếng Việt và một câu tiếng Anh trong
`texts.py`.

| Mã | Khi nào | |
| --- | --- | --- |
| `live` | đang chạy từ USB hay đĩa cài | dừng |
| `file-system` | thư mục hệ thống nằm trên phân vùng không chạy thử được | dừng |
| `cgroup1` | máy khởi động với cgroup v1, systemd của Ubuntu 26.04 không chạy | dừng |
| `veyon-lab` | máy giáo viên hay học sinh của phòng máy Veyon | dừng |
| `dpkg-broken` | có gói cài dở, hoặc danh sách gói bị hỏng | dừng |
| `nvidia470` | driver NVIDIA 470 hoặc cũ hơn, Ubuntu 26.04 không còn | dừng |
| `offline` | không có mạng, hoặc ngày giờ sai | dừng |
| `source` | kho của CaramOS, Lotus, Mint hay Ubuntu chưa có bản mới, hoặc không trả lời | dừng |
| `foreign-pkg` | gói từ kho người dùng tự thêm, mà không kho nào có cho bản mới | dừng |
| `held` | gói bị giữ ở bản cũ | dừng |
| `missing` | kho chưa có gói mà việc nâng không thể thiếu | dừng |
| `removes` | nâng thì mất gói quan trọng của Mint, bộ khởi động GRUB, gói của CaramOS hoặc gói người dùng tự cài từ file | dừng |
| `solver` | apt không tìm được cách nâng | dừng |
| `disk`, `boot` | thiếu chỗ | dừng |
| `foreign-src` | kho người dùng tự thêm chưa có bản mới, khi nâng sẽ được tắt | báo |
| `local-pkg` | gói cài từ file, ở lại bản cũ | báo |
| `encrypted-home` | thư mục riêng đang khóa vì mã hóa | báo |
| `battery`, `metered` | pin yếu, mạng tính tiền theo dung lượng | báo |

Tên và địa chỉ kho của người dùng chỉ hiện trên màn hình, không ghi vào file nào. Mật khẩu trong địa chỉ kho không hiện.

## Kho của bản mới

`sources.py` đổi `noble` thành `resolute` và `zena` thành `adrien`, chỉ ở chỗ ghi tên bản phát hành. `view.py` đưa kết quả
cho apt đọc trong `/var/cache/caramos-upgrade`; `/etc/apt` không đổi, và thư mục đó mất đi khi lệnh chạy xong. Kho của
CaramOS và Lotus lấy từ `apt/`. Máy thử dùng PPA thử thì đặt thêm file `.sources` vào `/etc/caramos-upgrade.d`, thư mục mà
chỉ root ghi được.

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
