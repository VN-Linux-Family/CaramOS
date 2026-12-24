# Kết quả QA giai đoạn 4a (GĐ4a)

Ghi lại các lần chạy test của GĐ4a theo [qa.md](../qa.md). Phần phát hành (đọc danh sách bước, dừng khẩn) nằm ở [phase-4a-release.md](phase-4a-release.md).

## Bộ phát dần, chạy sớm

Ngày 23/12/2026, giờ Việt Nam. Làm theo [plan-phase-4a-engine.md](../plan-phase-4a-engine.md), Task 13: chạy bộ phát dần trên hai máy ảo trước, để cổng GĐ4a không phải là lần đầu.

**Commit: `e7585444`**, đầu nhánh `caramos-1.7-packages` lúc 16:15. Gói thử dựng từ commit này, trừ `caramos-artwork` 0.1 lấy từ một bản dựng trước đó. App Center 1.4.4 là bản phát hành thật.

**Kho gói là một kho cục bộ nằm trong máy ảo, không phải PPA thử.** Không có gì được tải lên Launchpad. Phần nào chỉ PPA thật mới cho thấy thì ghi ở [cuối mục](#còn-phải-làm-lại-lúc-phát-hành).

**Kết quả: mọi case chạy được ở đây đều đạt.** Bộ phát dần không có lỗi nào phải sửa. Lần chạy này làm lộ một lỗi cũ của phần cập nhật tự động, ghi ở [Điều thấy thêm](#điều-thấy-thêm).

### Máy và kho

| | `caram2a` (Cinnamon) | `caramxfce2a` (Xfce) |
|---|---|---|
| Bắt đầu từ | snapshot `first-login` của [phần 2a](phase-2.md): CaramOS 1.5.4 cài từ ISO, caramos-ota 1.5.4.12 | như bên trái |
| Sau bước chuẩn bị | caramos-ota bản thử 901, CaramOS lên 1.6.0 bằng 10 migration của nó | như bên trái, thêm `caramos-desktop-xfce` 901 cùng các gói nó cần |
| Gói PPA thứ hai để đo | `caram-os-demo` | `xfce4-caramos-plugin`, bốn gói `caramos-*`, `caram-os-demo` |

Bốn lượt gói thử, số như bản thử thật (`1.7.0~test<N>-0caramos1`). Dưới đây gọi tắt theo N:

| N | caramos-ota và `caramos-desktop` | `caram-os-demo` | Plugin Xfce trong danh sách của caramos-ota |
|---|---|---|---|
| 901 | có | 1.0.1 | 2.0.0 (đang ở PPA chính) |
| 902 | có | 1.0.2 | 2.21.0 |
| 903 | có | 1.0.3 | 2.21.0 |
| 904 | có | 1.0.4 | 2.21.0 |

- **Kho cục bộ.** Mỗi lượt là một cây kho có chữ ký, khóa tạo riêng cho lần chạy này. Trong máy ảo, apt được chỉ sang một máy chủ nhỏ ở `127.0.0.1` khi hỏi `http://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os-test/ubuntu`, nên caramos-ota thấy đúng địa chỉ của PPA thử. PPA chính vẫn được hỏi thật qua https.
- **`caramos-settings-common` 902 tới 904 được đóng lại** cho TC-OTA-12 và TC-ROL-13. Preinst chờ 60 giây khi có `/run/qa-hold`, một file trong `/etc` thêm một dòng, và `Depends: caramos-ota (>= 1.7.0~test<N>~)`.
- **Trang CaramOS** là `tests/fake_landing.py`, chạy thành một unit ở `127.0.0.1:8017`. Bốn unit của caramos-ota có drop-in trỏ cả hai địa chỉ, hỏi tỷ lệ và đếm máy, về đó, và đặt nhóm 50 nếu case không nói khác. Tên miền thật cũng bị chặn trong `/etc/hosts`, nên không máy thử nào bị đếm trên trang thật.
- **Cách chạy.** Mỗi case bắt đầu từ một snapshot. "Một lần kiểm" là `systemctl start caramos-ota-check.service`, đợi cả lần cập nhật tự động mà nó gọi xong. Case cần hai máy ở hai nhóm (TC-ROL-13, 16) thì chạy hai lượt trên một máy, lượt nào cũng từ snapshot. Hai timer bị mask để không có lần kiểm nào chen vào. Báo cáo của một lần kiểm gửi đi trước khi hỏi tỷ lệ, nên mã chờ của lần này nằm trong báo cáo của lần kiểm sau.
- Script và log đầy đủ ở `~/caramos-dev/qa-4a/` trên máy dev, không vào repo.

### Phát dần (ROL)

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-ROL-03 | hai máy nhân bản của `caram2a` | đạt | Xem [Hai máy nhân bản](#hai-máy-nhân-bản) |
| TC-ROL-04 | Cinnamon | đạt | Nhóm 50 chờ ở 5% và ở 25%. Nhóm 10 chờ ở 5%, tới lượt ngay lần kiểm sau khi lên 25%. Nhóm 3 tới lượt ở 5%, và ở 25% vẫn tới lượt với bản kế tiếp |
| TC-ROL-05 | cả hai | đạt | Trong mọi thứ trang giả nhận được (đường dẫn, header, nội dung) không có nhóm, machine-id, địa chỉ card mạng. File trạng thái và log trên máy cũng không có |
| TC-ROL-07 | Cinnamon | đạt | Từ 5% về 0%: chờ, `the release is stopped (0%)`. Làm hỏng `rollout.json` lúc trang trả 0%: vẫn chờ, log báo file hỏng. Tắt trang, đẩy đồng hồ 20 ngày, kiểm hai lần: `waits (rollout): no usable answer, and by the last one the release is stopped (0%)`. Mở lại trang, đưa 903 lên ở 100%: lên 903 ngay. Máy đã có 902 thì không bị 0% ảnh hưởng |
| TC-ROL-09 | cả hai | đạt | 5%: caramos-ota và mọi gói PPA giữ nguyên, qua hai lần kiểm. 100%: một lần kiểm nâng hết, trên Xfce có cả plugin 2.0.0 lên 2.21.0 |
| TC-ROL-10 | cả hai | đạt, trừ câu cuối của case (xem [Không chạy ở đây](#không-chạy-ở-đây)) | Tỷ lệ 5%, chạy cập nhật nền. Bản Xfce ghi `7 skipped`: sáu gói PPA với lý do `caramos-ppa`, và caramos-ota (`protected`). Bản Cinnamon bỏ qua `caram-os-demo` và caramos-ota. Không gói nào trong số đó đổi số |
| TC-ROL-11 | Cinnamon | đạt | `rollout.json` là rác, tỷ lệ 5%: caramos-ota vẫn tự lên 902 (`[WARN] … looking up its turn failed on this computer (rollout.json is damaged)`), gói PPA kia giữ bản cũ ở cả lần kiểm sau |
| TC-ROL-12 | Cinnamon | đạt | Nhóm đặt là `x`, và một lần nữa với `/etc/machine-id` rỗng: ở 100% cả hai gói vẫn lên, log ghi `this computer's group is not looked at`. Thêm: nhóm `x` ở 5% thì caramos-ota lên, gói kia chờ `rollout-unreachable` |
| TC-ROL-13 | Xfce | đạt | 5%: nhóm 10 và nhóm 50 đều không nâng gì, apt không kéo caramos-ota 902 vào qua `Depends`. 25%: nhóm 10 nâng caramos-ota và cả bộ gói trong một lần kiểm, nhóm 50 giữ nguyên |
| TC-ROL-14 (1) | Cinnamon | đạt | Đã nghe 5%, tắt trang: chờ `rollout`. Sau 13,9 ngày vẫn chờ. Sau 14,1 ngày: `goes: no usable answer for 14 days`, caramos-ota rồi gói PPA lên trong cùng lần kiểm |
| TC-ROL-14 (2) | Cinnamon | đạt | Trang tắt từ đầu: chờ `rollout-unreachable`, sau đó như (1) |
| TC-ROL-14 (3) | Cinnamon | đạt | Đã nghe 5%, tắt máy thật, bật lại với đồng hồ sau 20 ngày và trang tắt: vẫn chờ `rollout`. 14 ngày đếm từ lần kiểm này |
| TC-ROL-14 (4) | Cinnamon | đạt | 902 ra ngày đầu, 903 ra sau 7 ngày: tới 14,1 ngày máy lên thẳng 903 cùng gói PPA của 903, không đếm lại |
| TC-ROL-16 | Cinnamon | đạt | Trang lỗi HTML, mã 500, JSON thiếu tỷ lệ: log ghi từng loại (`not JSON`, `HTTP 500`, `not the expected form`). Chưa từng nghe thì chờ `rollout-unreachable`, đã nghe 5% thì chờ `rollout`. caramos-ota không tự lên lần nào |
| TC-ROL-17 | Cinnamon | đạt, phần trên máy | Bản không có dòng, nhóm 90: log ghi 100%, cả hai gói lên. Phần gọi trang thật thuộc TC-REP-07 |

### Cập nhật (OTA)

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-OTA-05 | Xfce, bộ gói cài từ kho | đạt, phần của bộ phát dần | Log của lần kiểm ghi `Updating CaramOS packages: … caramos-settings-common …901… → …902…`, đúng theo tỷ lệ. Còn phải làm trên máy cài từ ISO dựng bằng gói |
| TC-OTA-06 | cả hai | đạt, phần của bộ phát dần | Trong lúc bản mới còn chờ, cập nhật nền vẫn chạy: hai lần đầu đổi hơn 400 gói Ubuntu và Mint trên mỗi máy. Còn phải làm trên máy cài từ ISO dựng bằng gói |
| TC-OTA-07 | Cinnamon | đạt | Mười migration thật chạy xong, migration thử trả về "chờ" thì chờ. Ba lần kiểm: phiên bản giữ 1.5.4.12, không có `failed-before`, không có thông báo nào trên màn hình đang mở. Đăng nhập lại cũng không hiện trang lỗi. Đối chứng: cho migration đó báo lỗi thì có đúng một thông báo "CaramOS không tự cập nhật được" |
| TC-OTA-12 | Xfce, bộ gói cài từ kho | đạt trên máy này | Xem ngay dưới. qa.md đòi máy cài từ ISO 1.7.0, nên còn phải làm lại trên máy đó |

**TC-OTA-12, mất điện lúc đang nâng** (`virsh destroy`):

| Ngắt ở đâu | Điều kiện của lần kiểm sau đó | Kết quả của đúng một lần kiểm |
|---|---|---|
| Preinst của `caramos-settings-common` 902 đang chờ (`iHR`, ba gói kia `iU`) | (1) không có mạng | Cả bộ `ii` ở 902, cài từ file apt đã tải, không có dòng tải gói nào |
| như trên | (2) có mạng, đã `apt-get clean`, 902 ở 5% | Cả bộ `ii` ở 902. Việc sửa không hỏi tỷ lệ |
| như trên | (3) có mạng, đã `apt-get clean`, kho đã lên 903 ở 5% | Cả bộ và caramos-ota lên 903 trong một lần apt: `this computer does not wait for its turn this time, only for a stop` |
| như trên | (3) với 903 ở 0% | Không gói nào lên 903. Log ghi bốn gói đang dở và vì sao. Trong lúc đó apt không cài được gì khác, như [release-process.md](../../release-process.md) đã báo. Đưa 904 lên ở 5% thì máy lên 904 ngay |
| Giữa hai gói: `branding` và `settings-common` ở 902, hai gói kia ở 901, gói nào cũng `ii` | (2) | Cả bộ `ii` ở 902 |
| như trên | (3) | Cả bộ và caramos-ota lên 903 |
| như trên | (3) với 903 ở 0% | Không gói nào lên 903, log ghi rõ |
| App Center đang cài lại (`iHR`) | caramos-ota 902 ở 100% | App Center được cài lại từ bản phát hành có chữ ký, rồi caramos-ota và cả bộ lên 902 trong cùng lần kiểm |

Ở mọi trường hợp sửa xong: `dpkg --audit` rỗng, `apt-get check` không báo lỗi, đủ 25 file cấu hình trong `/etc` với nội dung mới, không sót file `*.caramos-adopt` hay `*.dpkg-new` nào, và cài một gói khác chạy bình thường.

Thử thêm một chỗ ngắt không có trong case: lúc postinst của chính caramos-ota đang chạy (`iF`). Lần kiểm sau chạy nốt bằng `dpkg --configure -a` rồi đi tiếp theo tỷ lệ.

### Báo cáo (REP)

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-REP-01 | Cinnamon | đạt, phần GĐ4a | `rollout` và `rollout-unreachable` từ cổng thật. `not-published`, `not-downloaded`, `ppa-disabled`, `held` và `failed` từ migration thử của TC-OTA-07. Xong thì không có `wait` và `version` là bản mới. Các mã còn lại (`disk`, `apt-busy`, `overlayroot`, `in-use`) thuộc bước bàn giao, làm ở GĐ4b |
| TC-REP-02 | cả hai | đạt | Mọi báo cáo chỉ có `id`, `version`, `edition`, `setting` và `wait`. Không có tên máy, tên người dùng, địa chỉ trong mạng, đường dẫn hay log |
| TC-REP-04 | cả hai | đạt | `STATS=no`: không có báo cáo nào gửi đi. Máy vẫn hỏi tỷ lệ và vẫn cập nhật đúng lượt |
| TC-REP-05, TC-LAB-04 | hai máy nhân bản | đạt | Xem dưới |

### Hai máy nhân bản

`caram2a` được đặt machine-id bịa của `tests/data/rollout_macs.json`, bỏ nhóm đặt sẵn, rồi nhân bản hai lần bằng `virt-clone` với hai địa chỉ card trong cùng file. Card mạng là virtio.

- Ở 50%, máy thứ nhất (nhóm 1) lên 902, máy thứ hai (nhóm 66) chờ `rollout`.
- Khởi động lại máy thứ hai: ở 66% còn chờ, ở 67% thì lên. Vậy địa chỉ của card virtio được đọc đúng, và nhóm không đổi qua lần khởi động.
- Hai báo cáo có hai mã máy khác nhau dù cùng machine-id.
- Hai bản sao đã xóa.

### Không chạy ở đây

| Case | Vì sao | Ở đâu |
|---|---|---|
| TC-ROL-15 trên VM | cần một bản thử của `caramos-business` | test trong CI (Task 12); cổng GĐ4a chạy trên VM |
| TC-ROL-06 với card USB thật | không có card USB nào cho máy ảo | CI; cổng GĐ4a nếu có card |
| TC-OTA-10 | cần `fcitx5` dựng lại với số mới | CI; cổng GĐ4a |
| TC-ROL-10, câu cuối: gói Ubuntu phải chờ vì cần một gói PPA CaramOS đổi theo | trong danh sách cập nhật hôm nay của hai máy không có gói nào như vậy | CI |

### Điều thấy thêm

Chưa sửa gì ở đây.

- **Một bản cập nhật thường bị lỗi thì cứ hai lần kiểm máy lại tự thử một lần.** Lần kiểm đầu lỗi, trạng thái là `failed`. Lần sau bỏ qua và ghi `skipped`, lý do `failed-before`. Lần sau nữa không còn thấy chữ `failed` nên cài lại, rồi lại lỗi. Thiết kế (4.5) nói lỗi rồi thì chỉ người dùng bấm mới thử lại. Hàm là `failed_before()` trong `auto_update.py`; bản đang phát hành có cùng đoạn này. Bước bàn giao không bị, vì nó có cờ riêng. Cách xem lại: cho một migration thử báo lỗi, chạy ba lần kiểm.
- **Khi caramos-ota đã ở bản mới mà chỉ gói PPA còn chờ, báo cáo không có `wait`.** Gặp khi caramos-ota lên trước lượt: cổng trên máy hỏng (TC-ROL-11), hay máy vừa được sửa sau khi mất điện (TC-OTA-12, trường hợp 3). Đúng như kế hoạch viết, vì `wait` nói caramos-ota chờ gì. Ghi lại để người đọc trang thống kê biết.

### Còn phải làm lại lúc phát hành

Những thứ chỉ PPA thật và trang thật mới cho thấy:

- Nguồn apt đúng như người dùng có: địa chỉ https của Launchpad, khóa của Launchpad, file `.sources` của CaramOS.
- Gói do Launchpad dựng, và `caramos-settings-common` nguyên bản, không đóng lại.
- Khoảng giữa hai lần Published: `caramos-desktop` đã ra mà caramos-ota chưa ra. Ở đây mỗi lượt đổi trọn trong một lúc.
- Trang thật trả tỷ lệ qua https, kể cả cho bản không có dòng (TC-REP-07), và việc đổi tỷ lệ trên `/quan-tri`. Trong commit này địa chỉ hỏi tỷ lệ còn để trống, chỉ biến môi trường của unit bật nó.
- Gỡ một bản khỏi PPA khi dừng khẩn (cách 2 của TC-ROL-08).
- TC-OTA-05, TC-OTA-06 và TC-OTA-12 trên máy cài từ ISO dựng bằng gói. TC-OTA-12 thì đủ trường hợp (1) và (3): chỗ khác nhau giữa hai loại máy là sổ của caramos-ota và danh sách gói, không phải cách sửa.
- TC-ROL-15, TC-OTA-10, và TC-ROL-06 nếu có card USB.

**Khi nào phải chạy lại các case ở trên:** theo Task 10b của [plan-phase-4a-release.md](../plan-phase-4a-release.md), khi một file quyết định case đó đổi sau commit `e7585444`. Tới `81a23ddf`, trong danh sách ấy chỉ `cli.py` và `runner.py` đổi (#446). Cả hai chỗ đổi đều nằm ở đường chạy riêng của bước bàn giao (`--offline`, `only=`), không case nào ở đây đi qua. `auto_update.py`, file quyết định TC-OTA-07, cũng chỉ đổi ở phần của bước bàn giao.

## Cổng GĐ4a

Bản thử N = 13, commit `3a4588e81`. Phần 10b-2: máy cài từ ISO của N (lần dựng [51434560318](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318)), cách làm và chi tiết từng case ở [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md).

Các dòng ghi N = 14 là của máy cài từ ISO của N = 14, commit `e4613306` (lần dựng [51467357987](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467357987)). Biên bản ở [phase-2.md](phase-2.md#bản-dựng-cuối-test14).

Ghi theo Task 10b của [plan-phase-4a-release.md](../plan-phase-4a-release.md), mỗi dòng ghi lúc case chạy xong. N=13 là `1.7.0~test13-0caramos1` trên PPA thử, dựng từ commit `3a4588e8`; số ghi ở mỗi dòng là số máy thật sự có lúc đó (`apt-cache policy`). Phần 10b-1 (máy đang dùng): máy `qa-b1-c` (Cinnamon) và `qa-b1-x` (Xfce) trong phòng thử, cài từ ISO 1.6.0 phát hành rồi tự cập nhật tới bản 1.6.x mới nhất của PPA chính như máy người dùng; đếm máy tắt (`STATS=no`) trước lần kiểm đầu tiên. Log ở [runs/10b-1/](runs/10b-1/), ảnh ở `plan-4a-release/shots-10b/` (controller tải lên).

Bản thử N = 13 trên PPA thử, commit `3a4588e81`. Phần 10b-3: các case chạy trong CI, các case lấy từ bản ghi đã có, máy thật `caramos-real` và máy Mint chuyển sang CaramOS bằng gói của PPA thử. Cách làm và chi tiết từng case ở [runs/4a-10b3.md](runs/4a-10b3.md).

| Ca | Máy | N | Kết quả | Link |
|---|---|---|---|---|
| REG-01 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-01 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-02 | máy cài từ ISO, Cinnamon | 14 | đạt | [thông báo bản mới](runs/4a-10b7.md#reg-02), [mở và kiểm tra](runs/4a-10b2-iso.md#reg) |
| REG-02 | máy cài từ ISO, Xfce | 14 | đạt | [thông báo bản mới](runs/4a-10b7.md#reg-02), [chỗ chưa xem](runs/4a-10b7.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412), [mở và kiểm tra](runs/4a-10b2-iso.md#reg) |
| REG-04 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-04 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-08 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-08 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-11 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-11 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-12 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-12 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-14 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-14 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-15 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-15 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-16 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-06 | máy cài từ ISO, Cinnamon, gói dựng từ `edb3f34c` | 14 | đạt | [chi tiết](phase-2.md#menu-start-và-sáu-giao-diện-xem-lại-trên-nội-dung-cuối); ở N = 13 cũng đạt, [xem ở đây](runs/4a-10b2-iso.md#reg) |
| REG-05 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-05 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-09 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-09 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-13 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-13 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-06 | máy cài từ ISO, Xfce, gói dựng từ `46ea3d33` | 14, cài đè nội dung cuối | đạt | [chi tiết](runs/4a-xfce-final.md#reg-06); lỗi nhỏ để sau 1.7.0 ghi ở cuối trang đó. Ở N = 13: [đạt](runs/4a-10b2-iso.md#reg) |
| OTA-12 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#ota-12) |
| MINT-01 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-02 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-02 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-03 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-03 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-04 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-04 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-05 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-05 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| APP-03 | máy cài từ ISO, Cinnamon, gói dựng từ `edb3f34c` | 14 | đạt | [chi tiết](phase-2.md#menu-start-và-sáu-giao-diện-xem-lại-trên-nội-dung-cuối); ở N = 13 cũng đạt, [xem ở đây](runs/4a-10b2-iso.md#app) |
| APP-03 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#app) |
| REG-10 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| REG-10 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce); ở N = 13 còn khóa sai giờ, [xem ở đây](runs/4a-10b2-iso.md#reg-10-trên-xfce) |
| OTA-06 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#ota-06) |
| OTA-06 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#ota-06) |
| OTA-12 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#ota-12) |
| REG-17 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| MINT-06 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| MINT-06 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#mint) |
| APP-05 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#app) |
| APP-05 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#app) |
| REG-03 | máy cài từ ISO, Xfce | 13, trang Wi-Fi và Bluetooth 14 | đạt | [chi tiết](runs/4a-10b4.md#reg-03-trang-wi-fi-và-bluetooth), [các trang khác](runs/4a-10b2-iso.md#reg) |
| REG-07 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| APP-02 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](runs/4a-10b4.md#app-02-cài-rồi-gỡ-flameshot-trong-app-center) |
| APP-02 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](runs/4a-10b4.md#app-02-trên-xfce) |
| APP-04 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#app) |
| APP-04 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#app) |
| LAB-01 | máy cài từ ISO, Cinnamon, giáo viên hai màn hình | 14 | đạt | [chi tiết](runs/4a-10b4.md#lab-01-demo-với-hai-màn-hình) |
| LAB-01 | máy cài từ ISO, Xfce, học sinh | 14 | đạt | [chi tiết](runs/4a-10b4.md#lab-01-demo-với-hai-màn-hình) |
| LAB-02 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#lab) |
| ISO-01 | máy dựng, Cinnamon và Xfce | 14 | đạt | [lần dựng](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467357987) |
| ISO-02 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| ISO-02 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| ISO-03 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| ISO-03 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| ISO-04 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| ISO-04 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| ISO-08 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| ISO-08 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| PERF-01 | máy cài từ ISO, Cinnamon, 2 GB | 14 | đạt | [số đo](phase-2.md#ram-sau-đăng-nhập-perf-01) |
| PERF-01 | máy cài từ ISO, Xfce, 2 GB | 14 | đạt | [số đo](phase-2.md#ram-sau-đăng-nhập-perf-01) |
| DEF-01 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| DEF-01 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| DEF-02 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| DEF-02 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| DEF-05 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| DEF-06 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| DEF-09 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| DEF-09 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| DEF-10 | máy cài từ ISO, Cinnamon | 14 | đạt | [hình tự chọn còn sau khi cập nhật](runs/4a-10b7.md#def-10), [máy mới](phase-2.md#bản-dựng-cuối-test14) |
| DEF-10 | máy cài từ ISO, Xfce | 14 | đạt | [hình tự chọn còn sau khi cập nhật](runs/4a-10b7.md#def-10) |
| ID-01 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| ID-01 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| ID-02 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| ID-02 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| ID-03 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| ID-04 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| PKG-09 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14), [dịch vụ mức âm lượng](runs/4a-pkg09.md) |
| PKG-09 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce), [dịch vụ mức âm lượng](runs/4a-pkg09.md) |
| PKG-10 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| RUN-01 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| RUN-01 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| RUN-09 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| RUN-09 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| RUN-15 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| RUN-15 | máy cài từ ISO, Xfce | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14-xfce) |
| REL-01 | máy của người phát hành | 13, 14 | đạt | [chi tiết](phase-4a-release.md#rel-01) |
| PKG-05 | CI | 14 | đạt | [lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057638622) |
| PKG-06 | CI | 14 | đạt | [luật gói](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057640080), [cài thử](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276230/job/159047266819) |
| PKG-07 | CI | 14 | đạt | [luật gói](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057640080), [caramos-artwork](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068215) |
| PKG-11 | CI | 14 | đạt | [lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057640080) |
| PKG-13 | CI | 14 | đạt | [lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057639276) |
| PKG-14 | CI | 14 | đạt | [lần chạy](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467276224/job/159057686925) |
| CIN-02 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| CIN-03 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| CIN-04 | máy cài từ ISO, Cinnamon | 14 | đạt | [chi tiết](phase-2.md#bản-dựng-cuối-test14) |
| REL-02 | Launchpad thật | 14, 15 | đạt | [chi tiết](phase-4a-release.md#rel-02) |
| REL-04, phần thử | Launchpad thật, `caram2a`, `caramxfce2a` | 13, 14, 15 | đạt | [chi tiết, có chặng chưa thấy](phase-4a-release.md#rel-04-phần-thử) |
| ROL-08 | `caram2a`, `caramxfce2a` | 14 | đạt | [chi tiết, còn chờ bản kế tiếp](phase-4a-release.md#rol-08) |
| Gói lẻ trước, bước (a) | qa-b1-x (Xfce) | 1.7.0~test13-0caramos1 (chỉ xfce4-caramos-plugin 2.21.0) | đạt | [runs/10b-1](runs/10b-1/README.md): gói lẻ duy nhất trên máy; màn đăng nhập, desktop, Start, chuột phải, Phòng máy, khay, lịch giống trước (dưới 0,03% điểm ảnh khác, là đồng hồ), gõ "tiếng việt" đúng; RAM 692 → 703 MiB |
| Gói lẻ trước, bước (a) | qa-b1-c (Cinnamon, Doanh nghiệp) | caramos-business 0.4.3 | đạt | [runs/10b-1](runs/10b-1/README.md): gói lẻ duy nhất trên máy; Doanh nghiệp vẫn chạy (vai trò quản trị, máy chủ nội bộ); các màn giống trước; gõ "tiếng việt" đúng ở u16 và a13 (lần đầu ảnh hỏng vì phép thử để cửa sổ Doanh nghiệp mở, đã chụp lại) |
| TC-OTA-11 | qa-b1-x (Xfce) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md): engine lên trong một lần kiểm không ai bấm, migration như cũ (0 chờ), không gói caramos-desktop nào, không bàn giao, `/etc/os-release` vẫn là symlink, qa-golden 0 khác biệt ngoài danh sách cho phép ([diff-x-u16-n13.txt](runs/10b-1/diff-x-u16-n13.txt)). Số 1.7.0 xem bằng bản giả một dòng `PRODUCT_VERSION` theo ghi chú controller 10:08 (bản thử không mang số): os-release vẫn symlink, mọi tệp ghi 1.7.0 ([diff-x-n13-num.txt](runs/10b-1/diff-x-n13-num.txt)). Xem lại với N đã đóng số (Task 12 bước 5) |
| TC-OTA-11 | qa-b1-c (Cinnamon) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md): engine lên trong một lần kiểm không ai bấm, caramos-business 0.4.3 giữ nguyên, không gói caramos-desktop nào, os-release vẫn là symlink, không crash, audit 0; qa-golden u16 → n13 0 khác biệt ngoài danh sách cho phép ([diff-c-u16-n13.txt](runs/10b-1/diff-c-u16-n13.txt)). Số 1.7.0 bằng bản giả một dòng, trên máy Cinnamon lên từ 1.5.4 (dòng OTA-03): os-release vẫn symlink và ghi 1.7.0 |
| TC-OTA-03 | qa-b1-x, qa-b1-c (từ 1.6.0) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#ota-03): từ ISO 1.6.0 lên 1.6.0.1 rồi engine N trong một lần kiểm không ai bấm, migration như cũ; số 1.7.0 bằng bản giả một dòng (ghi chú controller 10:08); các màn và REG đã xem giống trước N |
| TC-OTA-03 | qa-b1-c (từ 1.5.4 Cinnamon chưa cập nhật lần nào) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#ota-03): lần kiểm đầu đưa engine 1.5.4 lên N và chạy các migration như cũ, bốn lần cập nhật nền tới hết gói; số 1.7.0 bằng bản giả một dòng: "finalizing release metadata for 1.7.0", os-release vẫn symlink, không gói caramos-desktop, không crash, audit 0; đăng nhập, desktop, Start, Trung tâm cập nhật ("CaramOS đã được cập nhật, 1.7.0"), Phòng máy, lịch, Cài đặt, gõ "tiếng việt" đều đúng (ảnh `qa-b1-c-ota03-*`) |
| TC-OTA-03 | qa-b1-x (từ 1.5.4 Xfce chưa cập nhật lần nào) | 1.7.0~test13-0caramos1, rồi ~test14 | đạt | [runs/10b-1](runs/10b-1/README.md#ota-03): lần kiểm đầu đưa engine 1.5.4 lên N và chạy các migration như cũ, các lần cập nhật nền tới hết gói; engine tự lên ~test14 khi bản đó ra; số 1.7.0 bằng bản giả một dòng: Trung tâm cập nhật báo "CaramOS 1.7.0, bạn đang dùng 1.6.0.1", bật tự cập nhật thì "finalizing release metadata for 1.7.0", os-release vẫn symlink và ghi 1.7.0, không gói caramos-desktop, không bàn giao, không crash, audit 0; đăng nhập, desktop, Start, chuột phải, Phòng máy, khay, lịch, gõ "tiếng việt" đúng (ảnh `qa-b1-x-ota03-*`, `qa-b1-x-now-uc-*`) |
| TC-OTA-01 | (QA-C-1012) | | chưa chạy | [runs/10b-1](runs/10b-1/README.md#còn-mở): phòng thử không thấy ISO 1.0.12, như dòng 1.5.2 của OTA-03 |
| TC-OTA-02 | (QA-C-133) | | chưa chạy | [runs/10b-1](runs/10b-1/README.md#còn-mở): phòng thử không thấy ISO 1.3.3, như OTA-01 |
| TC-OTA-10 | qa-b1-c (caramos-business có, plugin Xfce không có) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#ota-10): trang giả trong máy trả 5%, máy ở nhóm 50: "CaramOS packages wait: rollout", cập nhật nền bỏ qua caramos-business, giữ 0.4.2; trang đổi 100% thì caramos-business 0.4.2 → 0.4.3; plugin Xfce không được cài |
| TC-ROL-15 | qa-rol15-c (Cinnamon, từ ISO 1.6.0, nhóm 50) | 1.7.0-0caramos1 → 1.7.0.1~test95-0caramos1 (dựng cục bộ, kho thay PPA thử trong máy) | đạt | [runs/4a-rol15.md](runs/4a-rol15.md): `caramos-business` 0.4.99 một mình trên kho thì lần kiểm hằng ngày ghi "caramos-business 0.4.99 is on the PPA, but this caramos-ota does not list it: not updated (0.4.3)", cập nhật nền qua unit và `caramos-ota --system-update` bằng tay cũng giữ 0.4.3. Bản sửa nóng ghi 0.4.99 trong danh sách, 100%: cùng một lần kiểm đưa caramos-ota lên 1.7.0.1~test95 rồi `caramos-business` 0.4.3 → 0.4.99. Phần CI: `test_a_package_without_a_release_waits_for_one` trong [test_engine_chain.py](../../../packages/caramos-ota/tests/test_engine_chain.py), xanh ở [51509173029](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51509173029) |
| TC-REP-03 | qa-b1-c, qa-b1-x | 1.7.0~test13-0caramos1, ~test14 | đạt | [runs/10b-1](runs/10b-1/README.md#rep-03): chữ trong `stats.conf` kể id, version, edition, setting, role, org và wait với các mã; máy Doanh nghiệp gửi đúng id, version, edition, setting, role, org; máy ở nhà gửi id, version, edition, setting; không trường nào ngoài chữ đó. Các mã chờ mới (rollout, rollout-unreachable, not-published, not-downloaded, ppa-disabled, held, failed) có trong báo cáo của TC-REP-01, cùng engine; [chỗ còn lại](runs/10b-1/README.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| Máy đã tùy biến (qa.md 2.4) | qa-b1-c (Cinnamon) | 1.7.0~test13-0caramos1 | đạt | [diff-c-cust.txt](runs/10b-1/diff-c-cust.txt): hình nền riêng, theme Mint-Y-Dark-Aqua, font Ubuntu 11, panel cạnh trên, applet Weather, phím tắt riêng, PDF mở bằng Firefox, mục tự khởi động riêng đều giữ nguyên sau N; qa-golden 0 khác biệt ngoài danh sách cho phép. Hai mục của bộ chuẩn không áp được trên máy này (ghim app, tắt âm lịch: script không tìm thấy file cấu hình của applet), VLC vốn không cài |
| REG-01 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Firefox, terminal, ô gõ thử: "tiếng việt" đúng; Writer đúng (LibreOffice cài như khi chọn bộ văn phòng); chữ V ở khay ngay sau đăng nhập |
| REG-02 | qa-b1-x (Xfce 1.x, 1.5.4 → N) | 1.7.0~test14-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#ota-03): tự cập nhật tắt, bản 1.7.0 chờ (số bằng bản giả): Trung tâm cập nhật mở, kiểm, báo "CaramOS 1.7.0, bạn đang dùng 1.6.0.1" với nút "Cập nhật"; sau khi lên: "CaramOS đã được cập nhật, 1.7.0" (ảnh `qa-b1-x-now-uc-new`, `qa-b1-x-now-uc-170`) |
| REG-03 | qa-b1-x (Xfce 1.x, 1.5.4 → N) | 1.7.0~test14-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): bảng ở khay mở; mở từng trang: thiết bị phát (loa), thiết bị thu (micro), mạng dây (địa chỉ, cổng, DNS), VPN, chế độ nguồn, màu nhấn; panel không sập (ảnh `qa-b1-x-now-cc-*`). Wi-Fi và Bluetooth: máy ảo không có thiết bị, ô ghi "Không có thiết bị", "Không khả dụng"; [chỗ còn lại](runs/10b-1/README.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| REG-04 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): PrtSc: ảnh vào clipboard; Super+Shift+S: Flameshot mở |
| REG-05 | qa-b1-x (Xfce 1.x, 1.5.4 → N) | 1.7.0~test14-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Super+V lần đầu báo "Đã bật lịch sử clipboard" và giữ mục đang có; chép thêm ba mục rồi Super+V: đủ "ba bốn năm", "Tiếng Việt thứ hai", "mot hai" (ảnh `qa-b1-x-now-superv3`, `qa-b1-x-now-superv4`). Lần trước ảnh không thấy cửa sổ vì bấm quá sớm |
| REG-06 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Start tìm "tep", "tế", "cài đặt" ra đúng |
| REG-07 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): chuột phải desktop có "Mới ▸" ở 1.6.0.1 và sau N; Thunar có "Tạo thư mục..." |
| REG-08 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): máy in ảo in 2 lệnh, giữ và thả hàng đợi, Hàng đợi in mở |
| REG-09 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): LibreOffice cài như khi chọn bộ văn phòng: docx mở bằng Writer, xlsx bằng Calc |
| REG-10 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): máy tự khóa và đòi mật khẩu; khóa ở khoảng phút 25 chứ không phải 10, như ở 1.6.0.1, [chỗ còn lại](runs/10b-1/README.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| REG-11 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): âm lượng 35% giữ sau khởi động lại |
| REG-12 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Driver Check mở, quét được |
| REG-13 | qa-b1-x (Xfce 1.x, 1.5.4 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): tài khoản mới "moi" (adduser) đăng nhập: hình nền CaramOS (02-indigo-night), icon Tela-circle, con trỏ Bibata-Modern-Classic-CaramOS, font Be Vietnam Pro 10, panel và giao diện CaramOS của Looks, cửa sổ chào lần đầu (ảnh `qa-b1-x-num-newacct-*`); [chỗ còn lại](runs/10b-1/README.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| REG-14 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): thông báo thử (trang thông báo trong máy) hiện |
| REG-15 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): tắt 8 s, bật lại không lỗi, `systemctl --failed` 0 |
| REG-01 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Firefox, terminal, ô gõ thử: "tiếng việt" đúng (trước N, sau bước a, sau N); chữ V ở khay đúng; Writer đang thử |
| REG-04 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): PrtSc: ảnh vào clipboard; Super+Shift+S: Flameshot mở |
| REG-05 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Super+V hiện "Đã bật lịch sử clipboard", như ở 1.6.0.1 |
| REG-06 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Start tìm "tep", "tế", "cài đặt" ra đúng |
| REG-08 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): in thử 2 lệnh, giữ và thả hàng đợi, "Printing completed" |
| REG-10 | qa-b1-c (Cinnamon 1.x, 1.5.4 → N) | 1.7.0~test14-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): khóa trả về mặc định (idle-delay 900 s, lock-delay 600 s), không ai chạm: phút 15 màn hình chờ bật, phút 26 bấm phím thì máy đòi mật khẩu (ảnh `qa-b1-c-now-idle26-key`); khóa ở phút 25 chứ không phải 20 như qa.md ghi, như máy cài từ ISO, [chỗ còn lại](runs/10b-1/README.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| REG-11 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): âm lượng 35% giữ sau khởi động lại |
| REG-12 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): Driver Check mở, quét được |
| REG-13 | qa-b1-c (Cinnamon 1.x, 1.5.4 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): tài khoản mới "moi" (adduser) có mặc định theme Cinnamon-Delight, icon Tela-circle, con trỏ Bibata-Modern-Classic-CaramOS, font Be Vietnam Pro 10, hình nền CaramOS, panel dưới; đăng nhập lần đầu: hình nền, thanh tác vụ và giao diện CaramOS, cửa sổ chào lần đầu (ảnh `qa-b1-c-num-newacct-*`); [chỗ còn lại](runs/10b-1/README.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| REG-14 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): thông báo thử (trang thông báo trong máy) hiện |
| REG-15 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): tắt 6 s, bật lại không lỗi, `systemctl --failed` 0 |
| REG-16 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): llvmpipe: `desktop-effects-workspace` false, `startup-animation` false |
| REG-17 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): chuột phải desktop có "Mới ▸"; chữ trên desktop có viền tối, như ở 1.6.0.1 |
| Tắt máy giữa cập nhật nền của 1.6.x | qa-b1-c (máy đầu) | 1.6.0.1-0caramos2 | lỗi (S1, của bản 1.6.0.1 đã phát hành) | [runs/10b-1](runs/10b-1/README.md#lỗi-cũ-của-16x-thấy-trên-máy-đầu-tiên-s1): máy kẹt không tự lên 1.7.0; `sudo caramos-ota --repair --yes` cứu được; máy đã có 1.7 thì tự sửa |
| TC-APP-01 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-01 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-02 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-03 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-04 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-05 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-06 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-07 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-08 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-09 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-10 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-11 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-12 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-13 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-14 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-15 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-16 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-17 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-18 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-20 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-21 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-MS-22 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-REL-05 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-ROL-18 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-ISO-01 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-ID-08 | máy mạnh, chạy tay lệnh của workflow | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-id-08-chạy-tay) |
| TC-REP-06 | landing chạy cục bộ với D1 riêng | 13 | đạt | [chi tiết](runs/4a-10b3.md#phía-landing) |
| TC-REP-07 | landing cục bộ, rồi trang thật 23/12 21:27 | 13 | đạt | [chi tiết](runs/4a-10b3.md#phía-landing) |
| TC-PERF-03 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-perf-03) |
| REG-01 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-02 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-04 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-05 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-06 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-08 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-09 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-11 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-12 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-13 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-14 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-15 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-16 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-17 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg) |
| REG-10 | caramos-real (1.6.0.1, caramos-ota N) | 13 | đạt | [chi tiết](runs/4a-10b3.md#reg-10) |
| TC-CONV-01 | Mint 22.3 Cinnamon đã chỉnh, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon) |
| TC-CONV-05 | Mint 22.3 Cinnamon đã chỉnh, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon) |
| TC-CONV-07 | Mint 22.3 Cinnamon đã chỉnh, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon) |
| TC-CONV-11 | Mint 22.3 Cinnamon đã chỉnh, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon) |
| TC-CONV-12 | Mint 22.3 Cinnamon đã chỉnh, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon) |
| TC-RUN-11 | Mint 22.3 Cinnamon đã chỉnh, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon) |
| TC-ID-01 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-ID-02 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-ID-03 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-ID-04 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-01 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-05 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-09 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-10 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-RUN-01 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-RUN-09 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-CIN-02 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-CIN-03 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-CIN-04 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-PKG-09 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-PKG-10 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-CONV-14 | Mint 22.3 Cinnamon và Mint 22.3 Xfce đã chỉnh, chuyển bằng PPA thử | 13 | đạt | [Cinnamon](runs/4a-10b3.md#chuyển-máy-mint-cinnamon), [Xfce](runs/4a-10b3.md#chuyển-máy-mint-xfce) |
| TC-ID-01 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-ID-02 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-ID-03 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-01 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-06 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-09 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-DEF-10 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-RUN-01 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-RUN-09 | Mint 22.3 Xfce đã chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [phép kiểm](runs/4a-10b3-checks.txt) |
| TC-ROL-01 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-ROL-02 | CI | 13 | đạt | [CI trên `3a4588e81`](runs/4a-10b3.md#ci-trên-commit-của-n) |
| TC-REL-01 | tay, theo biên bản việc 10 | 13 | đạt | [bản ghi việc 10](runs/4a-10b3.md#bản-ghi-của-việc-10-tc-rel-01-tc-rel-02-tc-rel-04-phần-thử), [phase-4a-release.md](../phase-4a-release.md) |
| TC-REL-02 | tay, theo biên bản việc 10, và CI | 13 | đạt | [bản ghi việc 10](runs/4a-10b3.md#bản-ghi-của-việc-10-tc-rel-01-tc-rel-02-tc-rel-04-phần-thử), [tools/qa tests](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905/job/158913028263) |
| TC-CONV-02 | Mint 22.3 Xfce đã chỉnh, hai tài khoản, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#chuyển-máy-mint-xfce), [log](runs/4a-10b3-x-first.txt) |
| TC-DEF-02 | Mint 22.3 Cinnamon đã chuyển bằng PPA thử, thêm xfce4, hai tài khoản | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-def-02-xfce-bên-cạnh-cinnamon) |
| TC-ISO-02 | ISO Cinnamon và Xfce của N, qemu BIOS, UEFI; UEFI có Secure Boot ở máy cài của TC-ISO-03 | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-iso-02-khởi-động-iso-của-n) |
| TC-ISO-03 | ISO Cinnamon của N, máy UEFI không card mạng, cài tự động | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-iso-03-tc-id-06-cài-không-mạng-máy-uefi) |
| TC-ID-06 | máy UEFI cài từ ISO Cinnamon của N; phần CI trên `3a4588e81` | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-iso-03-tc-id-06-cài-không-mạng-máy-uefi), [CI](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905) |
| TC-CONV-03 | Mint 22.0 Cinnamon, 22.1 Xfce, 22.2 Cinnamon, chuyển bằng PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-conv-03-mint-220-221-và-222), [lệnh](runs/4a-10b3-conv03-checks.txt) |
| TC-CONV-15 | ba máy Mint 22.3: chưa có Lotus (Xfce), có `lotus.list`, có dòng Lotus trong `sources.list`; PPA thử | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-conv-15-ba-máy), [lệnh](runs/4a-10b3-conv15.txt) |
| TC-ISO-05 | ISO Cinnamon của N: phiên chạy thử, trình cài đặt, Thoát, mục "CaramOS (English)" và một lần cài bằng mục đó | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-iso-05-phiên-chạy-thử-và-trình-cài-đặt) |
| PERF-02 | một máy Xfce 2 GB, trước và sau khi lên 1.7.0 | 13 | đạt | [chi tiết](runs/4a-10b4.md#perf-02-cùng-một-máy-trước-và-sau) |
| TC-ROL-03 | hai bản sao của `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [hai máy nhân bản](#hai-máy-nhân-bản), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-04 | `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-05 | `caram2a`, `caramxfce2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-07 | `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-09 | `caram2a`, `caramxfce2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-10 | `caram2a`, `caramxfce2a`; máy cài từ ISO N = 13 | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [OTA-06 trên ISO](runs/4a-10b2-iso.md#ota-06), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-11 | `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-12 | `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-13 | `caramxfce2a`, nhóm 10 và 50 | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-14 | `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-16 | `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ROL-17 | `caram2a`, phần trên máy | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#phát-dần-rol), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-REP-01 | `caram2a`, phần GĐ4a | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#báo-cáo-rep), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-REP-01 | máy cài từ ISO, Cinnamon và Xfce, `failed` do `preinst` thoát lỗi | 14 | đạt | [chi tiết](runs/4a-10b7.md#rep-01), [lỗi nhỏ để sau](runs/4a-10b7.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| TC-REP-02 | `caram2a`, `caramxfce2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#báo-cáo-rep), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-REP-04 | `caram2a`, `caramxfce2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#báo-cáo-rep), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-REP-05 | hai bản sao của `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [hai máy nhân bản](#hai-máy-nhân-bản), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-LAB-04 | hai bản sao của `caram2a` | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [hai máy nhân bản](#hai-máy-nhân-bản), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-OTA-07 | `caram2a`, migration thử trả "chờ" | `e7585444`, code của case không đổi tới 13 và 14 | đạt | [bộ phát dần](#cập-nhật-ota), [vì sao vẫn tính](runs/4a-10b5.md#các-case-của-bộ-phát-dần) |
| TC-ID-06 | UEFI + Secure Boot, cạnh Ubuntu 24.04.5, cài từ ISO | 13 | đạt | [phase-2.md](phase-2.md#cài-cạnh-ubuntu-và-xfce-cạnh-cinnamon-chạy-lại-ngày-2412), [code không đổi tới 14](runs/4a-10b5.md#ba-case-chuyển-máy-và-grub-từ-biên-bản-sẵn-có) |
| TC-CONV-04 | MATE, LMDE 7, Mint 21.3, Mint 27, phiên chạy thử | `~test82` (`beabd57f`): bằng đầu nhánh, 13 và 14 chưa có bản sửa này | đạt | [phase-3-rest.md](phase-3-rest.md#lần-chạy-thứ-hai-24122026-máy-không-chuyển-được-và-lần-chuyển-bị-chặn), [code tới nay](runs/4a-10b5.md#ba-case-chuyển-máy-và-grub-từ-biên-bản-sẵn-có) |
| TC-CONV-19 | Mint 22.3 Xfce, hai tài khoản, bốn trường hợp | `~test82` (`beabd57f`), code của case như 13 và 14 | đạt | [phase-3-rest.md](phase-3-rest.md#lần-chạy-thứ-hai-24122026-máy-không-chuyển-được-và-lần-chuyển-bị-chặn), [code tới nay](runs/4a-10b5.md#ba-case-chuyển-máy-và-grub-từ-biên-bản-sẵn-có) |
| TC-CONV-21 | Mint 22.3 Xfce, tệp khóa, thư mục mã hóa, ổ gần đầy | `~test82` (`beabd57f`), code của case như 13 và 14 | đạt | [phase-3-rest.md](phase-3-rest.md#lần-chạy-thứ-hai-24122026-máy-không-chuyển-được-và-lần-chuyển-bị-chặn), [code tới nay](runs/4a-10b5.md#ba-case-chuyển-máy-và-grub-từ-biên-bản-sẵn-có) |
| TC-RUN-15 | máy cài từ ISO, Cinnamon, đăng nhập bằng mật khẩu | 14 | đạt | [phase-2.md, bản dựng cuối](phase-2.md#bản-dựng-cuối-test14) |
| TC-RUN-15 | máy cài từ ISO, Xfce (máy N), tài khoản Mai gõ mật khẩu | 14 | đạt | [phase-2.md, bản dựng cuối, Xfce](phase-2.md#bản-dựng-cuối-test14-xfce) |
| TC-OTA-09 | Mint 22.3 Cinnamon đã chuyển, từ ~test13 lên qua PPA thử | 14 | đạt | [chi tiết](runs/4a-10b5.md#máy-mint-đã-chuyển-nhận-test14-ota-09-24122026) |
| REG-01 | Mint 22.3 Cinnamon đã chuyển, từ ~test13 lên qua PPA thử | 14 | đạt | [chi tiết](runs/4a-10b5.md#máy-mint-đã-chuyển-nhận-test14-ota-09-24122026) |
| REG-02 | Mint 22.3 Cinnamon đã chuyển, từ ~test13 lên qua PPA thử | 14 | đạt | [chi tiết](runs/4a-10b5.md#máy-mint-đã-chuyển-nhận-test14-ota-09-24122026) |
| REG-13 | Mint 22.3 Cinnamon đã chuyển, từ ~test13 lên qua PPA thử | 14 | đạt | [chi tiết](runs/4a-10b5.md#máy-mint-đã-chuyển-nhận-test14-ota-09-24122026) |
| REG-15 | Mint 22.3 Cinnamon đã chuyển, từ ~test13 lên qua PPA thử | 14 | đạt | [chi tiết](runs/4a-10b5.md#máy-mint-đã-chuyển-nhận-test14-ota-09-24122026) |
| TC-OTA-05 | máy cài từ ISO, Cinnamon, ~test14 lên ~test15, kho giả | 14 | đạt | [phase-2.md](phase-2.md#bản-dựng-cuối-test14), [chi tiết](runs/4a-10b5.md#ota-05-trên-máy-cài-từ-iso) |
| TC-OTA-05 | máy cài từ ISO, Xfce (máy N), lên ~test901, kho giả | 14 | đạt | [phase-2.md](phase-2.md#bản-dựng-cuối-test14-xfce), [chi tiết](runs/4a-10b5.md#ota-05-trên-máy-cài-từ-iso) |
| TC-CONV-17 | Mint 22.3 Cinnamon có bốn tài khoản, chuyển bằng PPA thử | 13; 14 cùng bản sửa `c269701e` | đạt | [chi tiết](runs/4a-10b6.md#tc-conv-17); cần `c269701e` có trong bản phát hành |
| TC-BOOT-04 | — | 13 | chưa chạy: lab không có Windows thật trên máy UEFI | [chi tiết](runs/4a-10b3.md#các-ca-chưa-xong) |
| TC-CONV-13 | Mint 22.3 Cinnamon | 13; phần tài khoản thường và máy bật lâu ở `~test71` | đạt | [chi tiết](runs/4a-10b3.md#tc-conv-13-và-tc-conv-18), [phase-3-rest.md](phase-3-rest.md) |
| TC-CONV-18 | Mint 22.3 Cinnamon; phần USB, `apt` và so danh sách gói trên Mint 22.3 Xfce ở `~test71` | 13 | đạt | [chi tiết](runs/4a-10b3.md#tc-conv-13-và-tc-conv-18), [phase-3-rest.md](phase-3-rest.md) |
| TC-CONV-19, trường hợp 1 (gói lỗi) | CI, chạy thử với mount và namespace thật | bộ chuyển của `b7754ce0` | đạt | [CI](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51509173029/job/159186173791), `test_trial_whole.test_a_package_that_fails`; [chi tiết](runs/4a-10b6.md#tc-conv-19-trường-hợp-1) |
| ROL-06 | máy cài từ ISO, Xfce, chỉ có card mạng cắm USB | 14 | đạt | [chi tiết](runs/4a-10b4.md#rol-06-máy-chỉ-có-card-mạng-cắm-usb) |
| REG-06 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| APP-03 | máy cài từ ISO, Cinnamon | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#app) |
| TC-CONV-01 | Mint 22.3 Cinnamon đã chỉnh, bộ chuyển của `5c1317d6`, gói của PPA thử | 14 | đạt | [chi tiết](runs/4a-10b6.md#lần-chuyển-bằng-bộ-chuyển-của-nhánh-phát-hành) |
| TC-CONV-05 | Mint 22.3 Cinnamon đã chỉnh, bộ chuyển của `5c1317d6`, gói của PPA thử | 14 | đạt | [chi tiết](runs/4a-10b6.md#lần-chuyển-bằng-bộ-chuyển-của-nhánh-phát-hành) |
| TC-CONV-14 | Mint 22.3 Cinnamon đã chỉnh, bộ chuyển của `5c1317d6`, gói của PPA thử | 14 | đạt | [chi tiết](runs/4a-10b6.md#lần-chuyển-bằng-bộ-chuyển-của-nhánh-phát-hành) |
| TC-CONV-21, tệp bị khóa | Mint 22.3 Cinnamon đã chỉnh, bộ chuyển của `5c1317d6`, gói của PPA thử | 14 | đạt | [chi tiết](runs/4a-10b6.md#lần-chuyển-bằng-bộ-chuyển-của-nhánh-phát-hành) |
| APP-03 | máy cài từ ISO, Xfce, gói dựng từ `46ea3d33` | 14, cài đè nội dung cuối | đạt | [chi tiết](runs/4a-xfce-final.md#app-03); chỗ chưa xem ghi ở cuối trang đó. Ở N = 13: [đạt](runs/4a-10b2-iso.md#app) |
| REG-02 | qa-b1-c (Cinnamon 1.x, 1.5.4 → N) | 1.7.0~test14-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): tự cập nhật tắt, một số mới chờ (bản giả 1.7.1 trên máy đã 1.7.0): Trung tâm cập nhật mở, kiểm, báo "CaramOS 1.7.1, bạn đang dùng 1.7.0" với nút "Cập nhật" (ảnh `qa-b1-c-now-uc-new3`); trả số về 1.7.0, không cài gì. Lúc thường: "CaramOS đã được cập nhật, 1.7.0" (ảnh `qa-b1-c-ota03-uc`) |
| REG-09 | qa-b1-c (Cinnamon 1.x, 1.5.4 → N) | 1.7.0~test13-0caramos1 | đạt | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): cài LibreOffice như khi chọn bộ văn phòng: bấm đúp thu.docx mở bằng Writer (ảnh `qa-b1-c-num-office-docx`); xlsx gắn với Calc (`xdg-mime`), ảnh mở xlsx bị hộp khôi phục của lần đóng trước che; [chỗ còn lại](runs/10b-1/README.md#lỗi-nhỏ-và-chỗ-chưa-xem-để-sau-170-anh-đồng-ý-2412) |
| REG-06 | máy cài từ ISO, Xfce | 13 | đạt | [chi tiết](runs/4a-10b2-iso.md#reg) |
| TC-ROL-15 | | | chưa chạy | [test_engine_chain.py](../../../packages/caramos-ota/tests/test_engine_chain.py) có phần CI (Task 12); trên VM cần một bản thử caramos-business mới hơn 0.4.3 và một bản sửa nóng caramos-ota ghi nó, chưa có trên PPA thử |
| REG-02 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): mở, kiểm xong, "CaramOS đã được cập nhật"; thông báo bản mới chưa thấy |
| REG-09 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): máy không có bộ văn phòng; LibreOffice đang thử |
| REG-10 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): bộ công cụ phòng thử tắt khóa; đã trả về mặc định, đang đo |
| TC-CONV-13 | — | 13 | chưa chạy: hết giờ | [chi tiết](runs/4a-10b3.md#các-ca-chưa-xong) |
| TC-CONV-17 | — | 13 | chưa chạy: hết giờ | [chi tiết](runs/4a-10b3.md#các-ca-chưa-xong) |
| TC-CONV-18 | Mint 22.3 Cinnamon | 13 | chưa đạt: golden "sau" chụp sau khi đăng nhập, không so sạch được; phải chạy lại | [chi tiết](runs/4a-10b3.md#các-ca-chưa-xong) |
| TC-REP-03 | qa-b1-c | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#rep-03): nội dung gửi tới trang giả (id, version, edition, setting, role, org) đúng các trường `stats.conf` kể ra, `STATS=no` giữ. Chưa thấy các mã chờ mới: cần một caramos-ota mới hơn N chờ ở 5% (~test14 chưa có trên PPA thử) |
| REG-02 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): mở, kiểm xong, "CaramOS đã được cập nhật"; thông báo bản mới chưa thấy |
| REG-03 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): bảng ở khay mở (âm lượng, mạng, lịch); chưa mở từng trang |
| REG-05 | qa-b1-x (Xfce 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): CopyQ chạy; ảnh sau Super+V không thấy cửa sổ lịch sử, ở 1.6.0.1 cũng vậy |
| REG-13 | qa-b1-c (Cinnamon 1.x, 1.6.0 → N) | 1.7.0~test13-0caramos1 | chưa xong | [runs/10b-1](runs/10b-1/README.md#reg-0117-sau-n): tài khoản mới: ảnh đã chụp trên máy lên từ 1.5.4, đang xem |

Không áp dụng cho loại máy đó: REG-16 trên qa-b1-x (Xfce 1.x, 1.6.0 → N); REG-17 trên qa-b1-x (Xfce 1.x, 1.6.0 → N); REG-03 trên qa-b1-c (Cinnamon 1.x, 1.6.0 → N); REG-07 trên qa-b1-c (Cinnamon 1.x, 1.6.0 → N).
