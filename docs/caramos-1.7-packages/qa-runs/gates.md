# Bảng nghiệm thu các giai đoạn của CaramOS 1.7.0

**Từ 24/12/2026, 13:45, cổng của GĐ4a đọc ở [phase-4a.md](phase-4a.md#cổng-gđ4a), không đọc ở đây.** Ở đó mọi case của cổng đều có dòng "đạt" kèm biên bản; chỗ chưa xem hết nằm trong mục "Lỗi nhỏ và chỗ chưa xem" của từng biên bản. Trang này là lần đọc lúc 05:30 cùng ngày: những dòng GĐ4a ghi "chưa chạy" hay "đạt một phần" bên dưới đã được làm sau đó.

Đọc lúc 24/12/2026, khoảng 05:30 giờ Việt Nam, ở commit `0ec335a4`. Các dòng CI là của `3a4588e8`, bản mới nhất của nhánh `caramos-1.7-packages` lúc đó, và ở đó CI xanh hết. `0ec335a4` có thêm vài bản sửa chưa vào nhánh chung và chưa qua CI: CaramOS Looks trên máy có hai desktop, giờ tắt màn hình của Xfce, `xfce4-caramos-plugin` 2.21.1, `xfce4-docklike-plugin` 0.4.2-0caramos3 và hook 0250. Merge xong thì phải xem lại các dòng CI. Danh sách case lấy từ [qa.md](../qa.md), mục 6. Bảng này chỉ đọc lại bằng chứng đã có; case nào chạy sau lúc đó thì cột bản dựng ghi rõ. Các dòng GĐ2 cập nhật lúc 11:10 ngày 24/12/2026, theo hai máy cài từ ISO dựng ở `e4613306`.

**Kết luận: chưa giai đoạn nào đủ điều kiện để ký.** Không còn case nào ở mức trượt. Các dòng GĐ2 đã theo hai máy cài từ ISO dựng ở `e4613306` (gói `~test14`), chạy sáng 24/12/2026, biên bản ở [phase-2.md](phase-2.md); ID-06 đã cài lại cạnh Ubuntu và đạt. Mọi giai đoạn còn P0 đạt một phần. GĐ4a đã chạy trên máy cài từ ISO N = 13; còn máy 1.x lên 1.7.0, máy thật và vài P0 chưa chạy lần nào. Bản sửa của các lỗi tìm thấy ở GĐ3 và GĐ4b mà bảng cũ ghi là trượt đã merge (#476, #478, #479).

## Cách đọc

- **Đạt:** biên bản cho thấy đủ mọi ý mà qa.md đòi. Có CI thì ghi tên test, có máy thì ghi biên bản.
- **Đạt một phần:** cột cuối ghi phần còn thiếu. Case đòi máy ảo mà mới có CI thì cũng nằm ở đây.
- **Trượt:** lần chạy gần nhất bị lỗi, và chưa ai thấy bản sửa chạy đúng.
- **Chưa chạy:** không có biên bản nào, hoặc đã thử mà chưa có kết quả dùng được.
- **Chạy lại:** kết quả có trước một lần đổi code liên quan, hoặc mới chạy trên bản thử, nên phải làm lại trên bản cuối.
- **Số của bản bàn giao:** từ 24/12/2026 là 1.7.0.2, còn 1.7.0.1 là bản vá đầu tiên sau 1.7.0. Biên bản có trước đó gọi bản bàn giao, và các bản thử dựng từ nhánh của nó, là 1.7.0.1.

Bằng chứng còn nằm ngoài repo:

- Biên bản máy của GĐ2, tức các dòng "máy C", "máy X" và `vm-cin1`, `vm-xfce1` trong bảng ký của [phase-2.md](phase-2.md). Bảng ở đây dẫn bảng ký đó.
- Nhật ký tải lên PPA thử (REL-02, REL-04) và biên bản của trang CaramOS (REP-06, REP-07).
- Một phần nhật ký thử `caramos-convert`: OTA-09, CONV-05, 06, 14.
- Hai chỗ của nhật ký phòng thử GĐ4b mà [phase-4b.md](phase-4b.md) không ghi: APP-04, và lần cài VLC của APP-02.

Muốn ký giai đoạn nào thì phải đưa biên bản của giai đoạn đó vào `qa-runs/`.

## Tổng số

| Giai đoạn | Số case | Đạt | trong đó phải chạy lại | Đạt một phần | Trượt | Chưa chạy | P0 chưa đủ bằng chứng |
|---|---|---|---|---|---|---|---|
| GĐ2 | 88 | 83 | 1 | 5 | 0 | 0 | 4 trên 78 |
| GĐ3 | 24 | 22 | 10 | 1 | 0 | 1 | 2 trên 18 |
| GĐ4a | 71 | 36 | 20 | 31 | 0 | 4 | 31 trên 61 |
| GĐ4b | 91 | 62 | 62 | 26 | 0 | 3 | 24 trên 79 |

Mỗi case đếm một lần trong mỗi giai đoạn đòi nó, nên một case có thể nằm ở hai bảng. GĐ4a còn đòi chạy lại mọi P0 của GĐ2 và GĐ3 trên bản dựng từ PPA thử. Việc này chưa bắt đầu, vì chưa có biên bản nào cho thấy cả bộ gói đã lên PPA thử, và không tính vào số ở hàng GĐ4a.

## P0 chưa đủ bằng chứng

Thời gian là ước chừng công của một người trên một máy, không phải số đo. "Bản cuối" là bản từ commit sẽ gắn tag, hoặc lần tải lên PPA thử cuối cùng.

### Làm trước

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| ID-08 (GĐ2) | Một PR nhỏ đưa `original-copies.yml` vào `main`, rồi chờ một lần chạy hằng ngày xanh | 15 phút, cộng một ngày chờ | Không |

### GĐ2

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| ISO-05 | Nút "Thoát" ở trang bàn phím của trình cài đặt, lỗi có từ 1.5.2: đã có bản sửa, chờ xem trên máy | 2 giờ | Có |
| REG-02 | Báo cho người dùng khi bản mới chỉ gồm gói: sửa ở 1.7.0.2 | – | – |
| REL-01 | Bấm giờ lần tải lên PPA thử tới | Làm cùng lần tải | Có |

Ngoài ra, một case ghi "đạt, chạy lại": ID-04, vì từ 1.7.0.2 `mintupgrade` bị khóa (24/12). Kết quả "đạt" là của 1.7.0; lần chạy lại thuộc bản bàn giao, không thuộc cổng của 1.7.0.

### GĐ3

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| OTA-09 | Máy vừa chuyển, nhận bản kế tiếp từ PPA thử | 1 giờ | Có |

### GĐ4a

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| REP-03 | Máy ảo: đọc `stats.conf`, so với báo cáo gửi đi | 30 phút | Không |
| REP-07 | Gửi thử từng mã lên trang thật rồi xem trang thống kê. Việc này thêm số vào thống kê thật, nên cần chủ dự án đồng ý | 30 phút | Không |
| REL-01, REL-02, REL-04 (phần thử) | Tải cả bộ lên PPA thử, cắt ngang một lần, thử dừng khẩn | Một ngày, phần lớn là chờ Launchpad | Có |
| OTA-05 và REG-01, 02, 13, 15 sau khi lên N+1, REG-10 (Xfce) trên máy từ ISO | Hai máy ảo cài từ ISO N = 14, cập nhật từ PPA thử | Nửa ngày | Có |
| LAB-01, APP-02, PERF-02, REG-03 (Xfce) | Máy giáo viên có hai màn hình; cài rồi gỡ `flameshot` trong App Center; một máy 2 GB trước và sau khi lên 1.7.0; máy có Wi-Fi và Bluetooth | 3 giờ | Có |
| OTA-01, 02, 03, 11 và REG-01..17 trên máy 1.x | Máy ảo cài từ ISO cũ (1.0.12, 1.3.3, 1.5.2, 1.6.0), cập nhật từ PPA thử | Một ngày | Có |
| REG-01..17 trên máy thật | Máy thật; phải có chủ dự án cho phép từng lần cài | 2 giờ | Có |
| OTA-09 | Như GĐ3 | | Có |

### GĐ4b, trước nấc 5%

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| DEF-03, ID-05, MINT-01 | Bản sao của máy 1.5.4 đã bàn giao: đọc các giá trị, so md5, xem lại các điểm của CIN-02. Phần `dconf update` phải xem trong lúc bàn giao | 2 giờ | Không |
| HO-07a, HO-12, ROL-11 | Bản sao của máy đang chờ, mỗi case một điều kiện | 2 giờ | Không |
| HO-07b (ổ đầy lúc cài lại `cinnamon-common`) | Dựng kho Mint thử còn đúng bản Cinnamon đang cài; hoặc chủ dự án chấp nhận CI | 2 giờ | Không |
| HO-28, HO-32 | Máy Xfce 1.5.4: nâng Lotus sau bàn giao; cắt điện rồi khởi động khi mất mạng; `autoremove` ở ba lúc | 3 giờ | Không |
| HO-17 | Máy 1.5.4 tắt lâu ngày rồi bật lại | 1 giờ | Không |
| HO-31, REG-10 | Máy Xfce 1.6.0 đã bàn giao: đồng hồ ở màn đăng nhập, tài khoản mới, để yên 30 phút | 1 giờ | Không |
| HO-01 | So `wrapper-2.0` và các chuyển hướng giữa máy Xfce 1.6.0 và 1.5.4 đã bàn giao | 30 phút | Không |
| HO-20, 21, 29, OTA-01, 02, 03 | Máy ảo cài từ các ISO cũ (1.0.12, 1.3.3, 1.4.0, 1.5.2), đi hết chuỗi tới bản bàn giao. Làm chung một lượt | Một ngày | Có |
| HO-03 | Đọc log của bản dựng ISO có bước bàn giao | 15 phút | Có |
| BOOT-01, BOOT-05 | Máy ảo UEFI có Windows thật, bắt đầu từ 1.5.4 | 3 giờ | Có |
| PERF-02 | Máy ảo Xfce 2 GB, ba lần trước và ba lần sau bàn giao | 2 giờ | Có |
| REL-02 | Khi tải bản bàn giao lên PPA thử | Làm cùng lần tải | Có |

## P1 chưa đủ bằng chứng

P1 được bỏ qua nếu chủ dự án đồng ý. GĐ3 không còn P1 nào ở đây.

| Case | Giai đoạn | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|---|
| ROL-06 | GĐ4a | Máy thật có USB Wi-Fi; hoặc chấp nhận CI | 30 phút | Không |
| ROL-08 | GĐ4a | Bấm giờ khi thử dừng khẩn trên PPA thử | 15 phút | Có |
| REP-06 | GĐ4a | Làm cùng REP-07 | | Không |
| PERF-03 | GĐ4a | Máy thật, làm cùng REG | 1 giờ | Có |
| HO-08b | GĐ4b | Máy ảo ra được trang CaramOS thật, bấm link trong thông báo | 30 phút | Không |
| BOOT-03 | GĐ4b | Chụp màn hình lúc khởi động và lúc tắt máy đã bàn giao | 15 phút | Không |
| MINT-06 | GĐ4b | Đợi `caramos-ota` có phần đổi nguồn apt của Mint, và sửa H4 | Chưa ước được | Không |
| APP-04, 05 | GĐ4b | Gửi thử một góp ý (cần chủ dự án đồng ý vì tới trang thật); xem danh sách cập nhật và phần dọn dẹp | 30 phút | Không |

P2 còn một: ISO-09 của GĐ2 mới đo bản Xfce, không chặn việc ký.

## Đếm bước phát hành (TC-REL-01)

Đếm lại từ hai tài liệu, chưa tải gì lên. Danh sách 1.6.x lấy ở [commit `7c128214`](https://github.com/VN-Linux-Family/CaramOS/blob/7c128214/docs/release-process.md), danh sách 1.7.x ở [release-process.md](../../release-process.md).

| | 1.6.x | 1.7.x |
|---|---|---|
| Cả danh sách | **15** | **12** |
| Bản sửa nóng thường | 14 (bỏ bước 13) | 10 (bỏ bước 9, 10) |
| Bản có ISO, không bàn giao | 15 | 11 (bỏ bước 9) |

| 1.6.x | 1.7.x |
|---|---|
| 1. Sửa cho ISO mới | 1. Sửa gói |
| 2. Viết lại thay đổi thành migration | không còn khi bàn giao đã đạt 100% |
| 3. Chạy test trên máy mình | 2. Chạy test của gói |
| 4. Thử trên VM | 6. Kiểm trên VM có PPA thử |
| 5. Mở PR vào `main`, merge | 4. Mở PR vào `main`, merge |
| 6. Đóng số phiên bản và kiểm lại | 3. Đóng số và viết ghi chú |
| 7. Thêm mục `RELEASE_HISTORY` bằng tay | không còn: lệnh tạo từ changelog, trong bước 3 |
| 8. Mở PR phát hành | không còn: chung PR ở bước 4 |
| 9. Chờ hai bản dựng ISO xanh, gắn tag | 7. Gắn tag, đưa bảng adoption vào `main` |
| 10. Dựng gói nguồn, tải lên PPA | 8. Đưa cả bộ lên PPA chính |
| 11. Chờ Launchpad dựng xong và Published | không còn: lệnh ở bước 8 tự chờ |
| 12. Kiểm lại trên VM bằng bản từ PPA | không còn |
| không có | 5. Đưa cả bộ lên PPA thử |
| không có | 9. Tăng tỷ lệ phát (chỉ bản bàn giao) |
| 13. Sửa README (chỉ bản có ISO) | 10. Sửa README (chỉ bản có ISO) |
| 14. Landing | 11. Landing |
| 15. Ghi chú ở các nơi khác | 12. Ghi chú ở nơi khác |

**Danh sách 1.7.x ngắn hơn, nên M1 mục 2 đạt.** Hai bước của 1.7.x có thêm việc nằm bên trong:

- Bước 7 gồm cả một PR cho bảng adoption. "Mở PR, check xanh thì merge" ở chỗ khác được đếm là một bước.
- Bước 1 còn đòi viết migration cho tới khi bàn giao đạt 100%, giống bước 2 của 1.6.x.

Tính riêng cả hai việc này thì 1.7.x có 14 bước, vẫn ít hơn 15. REL-01 chưa đạt trọn vì còn mục 4 của M1: bấm giờ công người của lần tải lên PPA thử, phải dưới 30 phút. Lần tập trong [phase-2.md](phase-2.md) ước 15 phút, chưa đo.

## Chỗ biên bản ghi khác nhau

Bảng ký GĐ2 trong [phase-2.md](phase-2.md) viết trước khi có hai máy cài từ ISO `~test14`. Dòng nào ở đó khác với bảng ở đây thì theo bảng ở đây: các dòng GĐ2 đã lấy kết quả của phần "Bản dựng cuối (~test14)" và phần Xfce. Còn ba dòng khác vì lý do riêng:

| Case | Bảng ký ghi | Ở đây | Vì sao |
|---|---|---|---|
| PKG-10 | chờ | đạt | qa.md chỉ đòi CI, và phần máy ảo đã đạt ở 2a. Lần chạy trên máy từ ISO là làm lại cho chắc |
| ISO-09 | đạt | đạt một phần | mới đo bản Xfce |
| PERF-04 | chờ, chưa có số | đạt | [phase-4b-p1.md](phase-4b-p1.md) có số của cả hai bản, Xfce đã đo lại |

Ba chỗ biên bản khác với qa.md, đã sửa trong qa.md ngày 24/12/2026:

- **ID-02:** qa.md từng ghi 5 chuyển hướng. Trên máy có 6, thêm file GRUB của ID-06, và máy đúng.
- **CIN-02:** qa.md từng ghi icon trong khay 18 px, đo được 16 px. CaramOS Looks giữ cỡ 16 px, giống 1.6.0.
- **HO-14:** qa.md từng nói bản đã lỗi không tự thử lại. Trên máy, bàn giao đã bắt đầu dở thì được thử lại ở mỗi lần khởi động, nhiều nhất ba lần, đúng như [design.vi.md](../design.vi.md), mục 4.5.

Các biên bản khác nhau:

- **RUN-08:** [phase-4b.md](phase-4b.md) ghi đổi desktop "không hỏng gì". [phase-4b-p1.md](phase-4b-p1.md) thấy thanh Xfce thiếu nút Start (H1). Lỗi này có từ 1.6.0. Biên bản đó còn ghi "Chưa sửa", nay đã sửa ở `4e779c41` và `4f785953`.
- **REG-10 trên Xfce:** [phase-4b-accounts.md](phase-4b-accounts.md) thấy màn đăng nhập ở phút 31, nhưng không ai xem lúc giữa. GĐ2 đo từng nửa phút thì màn hình tối ở phút 10 và khóa ở phút 25. `72a91f03` sửa chỗ này, và máy cài từ ISO `~test14` tối ở phút 15, khóa ở phút 30, đúng như qa.md.
- **BOOT-03, APP-05:** [phase-4b.md](phase-4b.md) ghi đạt mà không nói đã thấy gì ở phần qa.md đòi, nên ở đây ghi đạt một phần.
- **HO-15:** nhật ký phòng thử từng ghi gói tổng vẫn vào khi đã gỡ `mugshot` hay `mintbackup`. [phase-4b.md](phase-4b.md) đã chữa: gói tổng không vào, đúng như qa.md.

## GĐ2: ISO dựng từ gói

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| PKG-01 | P0 | đạt | job "caramos-ota and caramos-desktop source packages, built like Launchpad + lintian", [run 51427939905](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905) | `3a4588e8` | – |
| PKG-03 | P0 | đạt | job "caramos-ota and caramos-desktop source packages, built like Launchpad + lintian", [run 51427939905](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905) | `3a4588e8` | – |
| PKG-04 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_versions.py` | `3a4588e8` | – |
| PKG-06 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_order_and_apps.py`; piuparts [run 51427940289](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427940289) | `3a4588e8` | – |
| PKG-07 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py`; `test_artwork.py` của caramos-artwork | `3a4588e8` | – |
| PKG-09 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce, [runs/4a-pkg09.md](runs/4a-pkg09.md) | ISO `e4613306`, gói `~test14`; bản sửa `5b745df7` | |
| PKG-10 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py`; [phase-2.md](phase-2.md), "Cổng GĐ2 trên máy cài từ ISO"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `3a4588e8`; máy cài từ ISO `49ec0e42`; `e4613306` | – |
| PKG-11 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py` | `3a4588e8` | – |
| PKG-12 | P1 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py` | `3a4588e8` | – |
| PKG-13 | P0 | đạt | `tools/release/tests/`, job "tools/qa tests" | `3a4588e8` | – |
| PKG-14 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_pictures.py`; `packages/caramos-ota/tests/`: `test_release_pictures.py` | `3a4588e8` | 33 hình được chủ dự án chấp nhận tạm, sẽ thay sau |
| MS-01 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `3a4588e8` | – |
| MS-02 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `3a4588e8` | – |
| MS-03 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `3a4588e8` | – |
| MS-04 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `3a4588e8` | – |
| MS-05 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `3a4588e8` | – |
| MS-06 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `3a4588e8` | – |
| MS-07 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_cinnamon_session.py` | `3a4588e8` | – |
| MS-08 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_divert.py` / `test_patches.py` / `test_cinnamon_real_files.py` / `test_xfce_plugins.py`; "diversion sweeps", [run 51427939935](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939935) | `3a4588e8` | – |
| MS-09 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_divert.py` / `test_patches.py` / `test_cinnamon_real_files.py` / `test_xfce_plugins.py`; "diversion sweeps", [run 51427939935](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939935) | `3a4588e8` | – |
| MS-10 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_divert.py` / `test_patches.py` / `test_cinnamon_real_files.py` / `test_xfce_plugins.py`; "diversion sweeps", [run 51427939935](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939935) | `3a4588e8` | – |
| MS-11 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_edition_guard.py` | `3a4588e8` | – |
| MS-12 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_seed_in_fakeroot.py`; `packages/caramos-ota/tests/`: `test_seed.py` | `3a4588e8` | – |
| MS-13 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_seed_in_fakeroot.py`; `packages/caramos-ota/tests/`: `test_seed.py` | `3a4588e8` | – |
| MS-14 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py` | `3a4588e8` | – |
| MS-15 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_user_steps_snippet.py` | `3a4588e8` | – |
| MS-16 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adoption_tables.py`; [run 51427939949](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939949) | `3a4588e8` | thêm ISO 1.7.0 vào bảng sau khi gắn tag |
| MS-17 | P0 | đạt | piuparts [run 51427940289](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427940289) | `3a4588e8` | – |
| MS-18 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_identity.py` / `test_boot.py` / `test_greeter.py` / `test_system.py` / `test_originals.py` | `3a4588e8` | – |
| MS-19 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_fakeroot_install.py` | `3a4588e8` | – |
| MS-20 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_identity.py` | `3a4588e8` | – |
| MS-21 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_input_method.py` | `3a4588e8` | – |
| DEF-01 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2", hai máy; [phase-2.md](phase-2.md), "So máy cài từ ISO mới…"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| DEF-02 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | máy Xfce tự cài thêm Cinnamon: thanh tác vụ của Cinnamon không có menu Start, có từ 1.6.0 (S3), sửa sau 1.7.0 |
| DEF-05 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | ISO `e4613306`, gói `~test14` | – |
| DEF-06 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14), Xfce" | `49ec0e42`; `e4613306` | – |
| DEF-07 | P1 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce, cả "Sao chép đường dẫn" | `49ec0e42`; `e4613306` | – |
| DEF-08 | P1 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| DEF-09 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2", trước và sau khi khởi động lại; `test_system.py`; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| DEF-10 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| ID-01 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| ID-02 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | máy có 6 chuyển hướng, thêm file GRUB của ID-06 |
| ID-03 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| ID-04 | P0 | đạt, chạy lại | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | lần chạy đó xem Mint Upgrade vẫn chạy. Từ 1.7.0.2 apt không cài được `mintupgrade`, máy đã có thì lệnh chỉ hiện lời nhắn (TC-ID-04 mới), nên phải chạy lại |
| ID-06 | P0 | đạt | [phase-2.md](phase-2.md), "Cài cạnh Ubuntu, và Xfce cạnh Cinnamon" | `~test13` (`3a4588e81`) | – |
| ID-07 | P1 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| ID-08 | P0 | đạt một phần | [phase-2.md](phase-2.md), "So bản gốc mỗi ngày" | chạy tay 23/12 | `original-copies.yml` chưa có trên `main`, nên chưa từng chạy hằng ngày; cần một PR nhỏ |
| CIN-01 | P0 | đạt | chạy hằng ngày trên `main`, [run 51427997479](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427997479) | 24/12/2026 | lúc ký phải có lần chạy không quá một ngày |
| CIN-02 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | ISO `e4613306`, gói `~test14` | – |
| CIN-03 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | ISO `e4613306`, gói `~test14` | – |
| CIN-04 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | ISO `e4613306`, gói `~test14` | – |
| CIN-05 | P1 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; Thời tiết: [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `49ec0e42` | – |
| RUN-01 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| RUN-09 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| RUN-10 | P1 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| RUN-15 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| OTA-05 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| ISO-01 | P0 | đạt | [run 51434560318](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318) | `3a4588e8` | – |
| ISO-02 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| ISO-03 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| ISO-04 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| ISO-05 | P0 | đạt một phần | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | bấm "Thoát" ở trang bàn phím hiện cửa sổ lỗi của trình cài đặt Ubuntu, có từ 1.5.2 (S3); cài bằng tiếng Anh ở Việt Nam ra múi giờ Bangkok. Cả hai đã có bản sửa, chờ xem trên máy |
| ISO-06 | P1 | đạt | bước kiểm ảnh trong [run 51434560318](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318); [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce; [run 51467357987](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467357987) | `3a4588e8`; `e4613306` | – |
| ISO-07 | P1 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2": Cinnamon 2.904.163.613 byte (1.6.0: 2.991.894.528), Xfce 2.857.047.154 byte (1.6.0: 2.877.140.992); [run 51434560318](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51434560318); [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce; [run 51467357987](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51467357987) | `3a4588e8`, nén xz; `e4613306` | cỡ của file nén trên GitHub, gần bằng cỡ ISO |
| ISO-08 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| ISO-09 | P2 | đạt một phần | [phase-2.md](phase-2.md), "Khởi động, phiên chạy thử và trình cài đặt" | `ee464db7` | mới đo bản Xfce |
| APP-01 | P0 | đạt | job "caramos-app-center tests", [run 51427939905](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939905) | `3a4588e8` | – |
| PERF-01 | P0 | đạt | [phase-2.md](phase-2.md), "RAM sau đăng nhập (PERF-01)" | ISO `e4613306`, gói `~test14` | – |
| PERF-04 | P1 | đạt | [phase-4b-p1.md](phase-4b-p1.md) | 1.6.0.1, bản thử `1.7.0.1~test17` và ISO `~test11` | – |
| REL-01 | P0 | đạt một phần | mục "Đếm bước phát hành" ở trên; [phase-4a-release.md](phase-4a-release.md); [phase-2.md](phase-2.md), "Tập một bản sửa nóng theo danh sách 1.7.x" | `3a4588e8` | danh sách đã ngắn hơn; còn bấm giờ lần tải lên PPA thử (dưới 30 phút công người) |
| REL-05 | P0 | đạt | `packages/caramos-ota/tests/`: `test_release_history.py` và các test cùng tên | `3a4588e8` | – |
| REG-01 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | một lần đăng nhập trên máy Xfce không có bộ gõ, lúc ổ đĩa máy chủ quá tải; chưa rõ vì sao (S3), khoảng 25 lần khác đều có |
| REG-02 | P0 | đạt một phần | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | máy cài từ ISO: bản chỉ gồm gói cài im lặng, sửa ở 1.7.0.2; chạy lại 24/12 với bản thử của nhánh bàn giao, lúc đó còn mang số 1.7.0.1: máy cài từ ISO có báo, chính bản đó báo ([runs/4a-10b7.md](runs/4a-10b7.md#reg-02)) |
| REG-03 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | trang Wi-Fi và Bluetooth cần máy có thiết bị, tính ở GĐ4a |
| REG-04 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| REG-05 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| REG-06 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce; Cinnamon trên nội dung cuối: [phase-2.md](phase-2.md#menu-start-và-sáu-giao-diện-xem-lại-trên-nội-dung-cuối) | ISO `e4613306`, gói `~test14` | – |
| REG-07 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14), Xfce" | ISO `e4613306`, gói `~test14` | – |
| REG-08 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| REG-09 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| REG-10 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| REG-11 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| REG-12 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| REG-13 | P0 | đạt | [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" và phần Xfce | ISO `e4613306`, gói `~test14` | – |
| REG-14 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| REG-15 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| REG-16 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | – |
| REG-17 | P0 | đạt | [phase-2.md](phase-2.md), "Bảng ký GĐ2"; [phase-2.md](phase-2.md), "Bản dựng cuối (~test14)" | `49ec0e42`; `e4613306` | chữ dưới biểu tượng đọc được nhưng tương phản yếu trên hình nền Sage Mist, nên nhìn lại trên màn hình thật |

## GĐ3: chuyển máy Linux Mint

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| MS-22 | P0 | đạt | `packages/caramos-convert/tests/`, job "caramos-convert .deb, and in a fake root without root"; quét mọi chỗ ngắt: [run 51427939947](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51427939947) | `3a4588e8` | – |
| RUN-11 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md); `test_user_steps_converting.py` | `~test71` (`504a9733b`) | – |
| RUN-12 | P1 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả" | `~test29` | – |
| OTA-09 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 16:59 | `~test17` lên `~test18` | caramos-ota đã lên bản sau, các gói cấu hình thì chưa vì hai bản thử cùng số phát hành; chưa chạy theo tỷ lệ |
| CONV-01 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; có chạy thử trước: [phase-3-task12a.md](phase-3-task12a.md), CONV-18 | `~test29`; `~test31`, `~test32` | – |
| CONV-02 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; [phase-3-cuts.md](phase-3-cuts.md), Z2 (22.1 Xfce) | `~test29` | chưa so với máy Xfce cài từ ISO |
| CONV-03 | P0 | **đạt** | [phase-3.md](phase-3.md), "Mint 22.0 và 22.1 (Task 13m)" và Task 11b (22.2) | `504a9733b` | 22.0 và 22.2 Cinnamon, 22.1 Xfce; chạy thử qua ngay lần đầu. Chưa có: 22.0 Xfce, 22.1 Cinnamon, 22.2 Xfce |
| CONV-04 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md), lần chạy thứ hai; [phase-3-task12a.md](phase-3-task12a.md), "Máy bị từ chối" | `~test82` (`beabd57f`) | – |
| CONV-05 | P0 | đạt, chạy lại | nhật ký thử `caramos-convert`, 23/12, 16:53 | `~test17` | – |
| CONV-06 | P1 | đạt, chạy lại | nhật ký thử `caramos-convert`, 23/12, 15:52, 16:53, 17:07 | `~test12`, `~test17` | – |
| CONV-07 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md) | `~test71` (`504a9733b`) | trên Xfce chỉ đạt với bản sửa F2 (`xfce4-caramos-plugin` 2.21.1, `xfce4-docklike-plugin` 0.4.2-0caramos3) |
| CONV-08 | P1 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả" | `~test17` | – |
| CONV-09 | P1 | **đạt** | [phase-3-rest.md](phase-3-rest.md), lần chạy thứ hai; [phase-3-cuts.md](phase-3-cuts.md), D và D2, X9 | `~test82` (`beabd57f`) | lần này chạy trên Xfce, chỉ rút mạng; lần cúp điện gần nhất là trên bản dựng của #479 |
| CONV-11 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md); `test_user_steps_convert.py` | `~test71` (`504a9733b`) | – |
| CONV-12 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md) | `~test71` (`504a9733b`) | – |
| CONV-13 | P0 | **đạt** | [phase-3.md](phase-3.md), "Kết quả"; [phase-3-rest.md](phase-3-rest.md) | `~test71` (`504a9733b`) | mới xem trên Cinnamon |
| CONV-14 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; nhật ký thử `caramos-convert`, 23/12, 17:03 | `~test17` | phần app ghim mới có trong nhật ký |
| CONV-15 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả", lần 3 | `~test29` | – |
| CONV-16 | P1 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả" | `~test29` | – |
| CONV-17 | P0 | **đạt** | [runs/4a-10b6.md](runs/4a-10b6.md#tc-conv-17); trước đó [phase-3.md](phase-3.md), lần 8 và Task 11b, [phase-3-rest.md](phase-3-rest.md) | N = 13 (`3a4588e81`); N = 14 cùng bản sửa `c269701e` | lỗi F1 (tài khoản chưa có bộ gõ mất Lotus khi lấy lại giao diện Mint) đã sửa trong `c269701e`; biểu tượng của IBus: F1, F4 trong phase-3-rest |
| CONV-18 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md); [phase-3-task12a.md](phase-3-task12a.md) | `~test71` (`504a9733b`) | – |
| CONV-19 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md), lần chạy thứ hai; [phase-3-task12a.md](phase-3-task12a.md), CONV-19 (1) tới (3); `test_rehearse.py` | `~test82` (`beabd57f`) | cả bốn trường hợp, trên Xfce |
| CONV-20 | P1 | đạt, chạy lại | [phase-3-task12a.md](phase-3-task12a.md), CONV-20; [phase-3-cuts.md](phase-3-cuts.md), C5 | `~test31` | – |
| CONV-21 | P0 | **đạt** | [phase-3-rest.md](phase-3-rest.md), lần chạy thứ hai; [phase-3-task12a.md](phase-3-task12a.md), CONV-21 (a), (b); `test_homes.py` | `~test82` (`beabd57f`) | lần này chạy trên Xfce; chưa thử tài khoản mã hóa đã dùng lâu trên Mint |

**Sau 1.7.0, khi phát hành `caramos-convert`:** BOOT-04 (cài cạnh Windows thật) là điều kiện của lần phát hành đó, không giữ 1.7.0 lại (chủ dự án quyết ngày 24/12/2026, [qa.md](../qa.md)). Đã có: [phase-3-task12a.md](phase-3-task12a.md), "UEFI có Secure Boot và hệ điều hành thứ hai", bản `~test31`, đạt một phần, vì hệ thứ hai mới là bản thế chỗ có đường dẫn của Windows. Còn thiếu: chạy cạnh một Windows thật.

## GĐ4a: phát hành 1.7.0

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| PKG-05 | P1 | đạt | `packages/caramos-ota/tests/`: `test_prepare_release.py` | `3a4588e8` | – |
| OTA-01 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới 1.7.0 |
| OTA-02 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới 1.7.0 |
| OTA-03 | P0 | đạt một phần, chạy lại | [phase-4b.md](phase-4b.md), "Máy" và "Máy 1.5.4"; [phase-4b-p1.md](phase-4b-p1.md), "Máy, gói, kho" | kho phòng thử | máy từ 1.5.2, cả hai bản; dừng ở 1.7.0 rồi kiểm; từ PPA thử thật |
| OTA-05 | P0 | đạt một phần | [phase-4a.md](phase-4a.md), "Cập nhật (OTA)"; [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | `e7585444`; kho phòng thử | theo tỷ lệ phát, trên máy cài từ ISO, từ PPA thử thật |
| OTA-06 | P0 | đạt | [phase-4a.md](phase-4a.md), "Cập nhật (OTA)"; [phase-4b.md](phase-4b.md), "Tắt máy, khởi động lại lúc đang cập nhật hệ thống ngầm"; [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "OTA-06" | `3a4588e8`, ISO N = 13 | – |
| OTA-07 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Cập nhật (OTA)" | `e7585444` | code cổng phát dần đổi sau đó |
| OTA-09 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 16:59 | `~test17` lên `~test18` | như ở GĐ3; phải chạy theo tỷ lệ phát, từ PPA thử |
| OTA-10 | P0 | đạt, chạy lại | [phase-4b-rest.md](phase-4b-rest.md), mục d | bản thử của kho cục bộ | từ PPA thử thật |
| OTA-11 | P0 | đạt một phần | [phase-4b-p1.md](phase-4b-p1.md), "Máy, gói, kho"; [phase-4b.md](phase-4b.md), "Máy" | kho phòng thử | so golden, REG, và từ 1.5.2 |
| OTA-12 | P0 | đạt | [phase-4a.md](phase-4a.md), "TC-OTA-12, mất điện lúc đang nâng"; `test_apt_repair.py`; [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "OTA-12" | `3a4588e8`, ISO N = 13 | – |
| ROL-01 | P0 | đạt | `packages/caramos-ota/tests/`: `test_rollout.py` (`BucketTests`) | `3a4588e8` | – |
| ROL-02 | P0 | đạt | `packages/caramos-ota/tests/`: `test_rollout.py` (`BucketTests`) | `3a4588e8` | – |
| ROL-03 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" và "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-04 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" và "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-05 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" và "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-06 | P1 | đạt một phần | `packages/caramos-ota/tests/`: `test_rollout.py` (`BucketTests`) | `3a4588e8` | chưa có card USB thật |
| ROL-07 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-08 | P1 | đạt một phần | [release-process.md](../../release-process.md#dừng-khẩn); [phase-4a-release.md](phase-4a-release.md) | `3a4588e8` | chưa bấm giờ dừng khẩn trên PPA thử |
| ROL-09 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-10 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)"; câu cuối: `test_system_update_plan.py` | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-11 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-12 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-13 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-14 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-15 | P0 | đạt, chạy lại | [phase-4b-rest.md](phase-4b-rest.md), mục d; `test_engine_chain.py` | bản thử của kho cục bộ | từ PPA thử thật |
| ROL-16 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-17 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-18 | P0 | đạt | `tools/release/tests/test_rollout_row.py` | `3a4588e8` | – |
| REP-01 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" (phần GĐ4a) | `e7585444` | code cổng phát dần đổi sau đó; `failed` do `preinst` thoát lỗi: [runs/4a-10b7.md](runs/4a-10b7.md#rep-01) |
| REP-02 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" | `e7585444` | code cổng phát dần đổi sau đó |
| REP-03 | P0 | **chưa chạy** | không có | – | đọc dòng chữ trong `stats.conf` trên máy, so với báo cáo thật gửi đi |
| REP-04 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" | `e7585444` | code cổng phát dần đổi sau đó |
| REP-05 | P1 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" | `e7585444` | code cổng phát dần đổi sau đó |
| REP-06 | P1 | đạt một phần | biên bản của trang CaramOS, bản xem trước | 23/12/2026 | chưa xem trên trang thật |
| REP-07 | P0 | đạt một phần | biên bản của trang CaramOS; trang thật kiểm 23/12 lúc 21:27 (5, 25, 0, xóa thì 100) | 23/12/2026 | từng mã lý do trên trang thống kê thật; mới thấy ở bản xem trước |
| MINT-01 | P0 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "MINT" | `3a4588e8`, ISO N = 13 | – |
| MINT-02 | P0 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "MINT" | `3a4588e8`, ISO N = 13 | – |
| MINT-03 | P0 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "MINT" | `3a4588e8`, ISO N = 13 | – |
| MINT-04 | P0 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "MINT" | `3a4588e8`, ISO N = 13 | – |
| MINT-05 | P1 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "MINT" | `3a4588e8`, ISO N = 13 | – |
| MINT-06 | P1 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "MINT" | `3a4588e8`, ISO N = 13 | – |
| LAB-01 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "LAB" | `3a4588e8`, ISO N = 13 | Demo "All screens" trên máy giáo viên có hai màn hình |
| LAB-02 | P0 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "LAB" | `3a4588e8`, ISO N = 13 | – |
| LAB-04 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| APP-02 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "APP" | `3a4588e8`, ISO N = 13 | một app mà meta còn khuyên cài (`flameshot`); VLC không còn trong danh sách đó |
| APP-03 | P0 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "APP"; Cinnamon trên nội dung cuối: [phase-2.md](phase-2.md#menu-start-và-sáu-giao-diện-xem-lại-trên-nội-dung-cuối) | `3a4588e8`, ISO N = 13 | – |
| APP-04 | P1 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "APP" | `3a4588e8`, ISO N = 13 | – |
| APP-05 | P1 | đạt | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "APP" | `3a4588e8`, ISO N = 13 | – |
| PERF-02 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "PERF" | `3a4588e8`, ISO N = 13 | cùng một máy 2 GB trước và sau khi lên 1.7.0; mới so máy 1.6.0 với máy cài từ ISO |
| PERF-03 | P1 | **chưa chạy** | không có | – | máy thật |
| REL-01 | P0 | đạt một phần | mục "Đếm bước phát hành" ở trên | `3a4588e8` | bấm giờ lần tải lên PPA thử |
| REL-02 | P0 | đạt một phần | nhật ký tải lên PPA thử, 20:58 tới 21:08; `test_half_release.py` | `c861c4db` | mới thấy lệnh từ chối; chưa có cả chuỗi lên xong |
| REL-04 | P0 | đạt một phần | nhật ký tải lên PPA thử, 21:14 tới 22:14 | `c861c4db` | N=12 dừng giữa chừng; còn cả chuỗi N=13, cắt ngang rồi chạy lại, ISO cùng số, dừng khẩn |
| REG-01 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật; lượt sau khi lên N+1 |
| REG-02 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật; lượt sau khi lên N+1; chạy lại 24/12 với bản thử của nhánh bàn giao, lúc đó còn mang số 1.7.0.1: máy cài từ ISO có báo, chính bản đó báo ([runs/4a-10b7.md](runs/4a-10b7.md#reg-02)) |
| REG-03 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | Xfce: trang Wi-Fi và Bluetooth trên máy có thiết bị; máy 1.x đã lên 1.7.0 và máy thật |
| REG-04 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-05 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-06 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG; Cinnamon trên nội dung cuối: [phase-2.md](phase-2.md#menu-start-và-sáu-giao-diện-xem-lại-trên-nội-dung-cuối) | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-07 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-08 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-09 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-10 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), "REG-10 trên Xfce" | `3a4588e8`, ISO N = 13 | Xfce: ở N = 13 máy khóa ở phút 25, không phải 30; bản sửa `72a91f03` đã đo ở cổng GĐ2, còn phải xem trên ISO N = 14; máy 1.x đã lên 1.7.0 và máy thật |
| REG-11 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-12 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-13 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật; lượt sau khi lên N+1 |
| REG-14 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-15 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật; lượt sau khi lên N+1 |
| REG-16 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |
| REG-17 | P0 | đạt một phần | [runs/4a-10b2-iso.md](runs/4a-10b2-iso.md), bảng REG | `3a4588e8`, ISO N = 13 | máy 1.x đã lên 1.7.0 và máy thật |

## GĐ4b: bàn giao, trước nấc 5%

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| DEF-03 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | biên bản chưa ghi: phím clipboard ở tài khoản mới, giá trị của `zz_caramos.gschema.override` ở tài khoản mới, và `dconf update` không chạy trong phiên lúc bàn giao |
| DEF-04 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| ID-05 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | biên bản chưa ghi: so md5 từng file `.distrib`, `dpkg --verify` của `mint-artwork`, `bash`, `systemd-zram-generator`, và file `99_linuxmint.conf` đã sửa tay |
| RUN-02 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| RUN-04 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| RUN-05 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-06 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-07 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-08 | P1 | đạt, chạy lại | [phase-4b-p1.md](phase-4b-p1.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test17` | thanh Xfce thiếu nút Start trên máy Cinnamon cài thêm Xfce (H1, có từ 1.6.0): đã sửa ở `4e779c41` và `4f785953`, mới thử trong container, chưa xem lại trên máy |
| RUN-13 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-14 | P1 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| HO-01 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động", "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | `wrapper-2.0` và các chuyển hướng của Xfce, trên máy 1.6.0 so với máy 1.5.4: mới có CI (`test_xfce_plugins_in_panel.py`, `test_xfce_plugins.py`) |
| HO-02 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-03 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | kho phòng thử, `~test1` tới `~test17` | log của một bản dựng ISO có bước bàn giao; phần máy cài từ ISO đã đạt |
| HO-04 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-05 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-06 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | làm lại với PPA thật |
| HO-07a | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | tự dọn kernel cũ mới có CI (`test_handover_download.py`); dọn cache apt đã đạt |
| HO-07b | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau"; `test_handover_apt.py` | kho phòng thử, `~test1` tới `~test17` | ổ đầy đúng lúc cài lại `cinnamon-common`: không dựng được trên máy vì kho không còn bản đang cài, mới có CI |
| HO-08 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-08b | P1 | đạt một phần | [phase-4b-rest.md](phase-4b-rest.md), mục c | bản thử của kho cục bộ | trang hướng dẫn thật chưa mở, vì máy thử không ra tới trang CaramOS |
| HO-09 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-10 | P1 | đạt, chạy lại | [phase-4b-p1.md](phase-4b-p1.md) | kho phòng thử, `~test17` | – |
| HO-11 | P1 | đạt, chạy lại | [phase-4b-p1.md](phase-4b-p1.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test17` | – |
| HO-12 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | bấm "Cập nhật" lúc thiếu chỗ hay lúc PPA bị tắt: biên bản chưa ghi |
| HO-13 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-14 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-15 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-16 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-17 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | trên máy 1.5.4 như qa.md đòi; mới xem trên 1.6.0 |
| HO-18 | P1 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-19 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-20 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Máy 1.5.4"; [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | kho phòng thử, `~test1` tới `~test17` | máy từ 1.5.2, cả hai bản; máy 1.6.0 đã bàn giao so với máy cài từ ISO |
| HO-21 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | máy từ 1.0.12, 1.3.3, 1.4.0, 1.5.2 |
| HO-22 | P1 | đạt, chạy lại | [phase-4b-p1.md](phase-4b-p1.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test17` | – |
| HO-23 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | mới xem trên Cinnamon, và khi đó `mintupgrade` còn chạy; từ 1.7.0.2 nó chỉ hiện lời nhắn, lần chạy cuối phải thấy đúng như vậy. Trên Xfce, "Nguồn Phần mềm" từng không mở được từ menu (F2 của [phase-3-rest.md](phase-3-rest.md)), đã sửa, nên mở lại ở lần chạy cuối |
| HO-24 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động"; [phase-4b-rest.md](phase-4b-rest.md), mục e | kho phòng thử, `~test1` tới `~test17` | – |
| HO-25 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-26 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-27 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-28 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau"; [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động" | kho phòng thử, `~test1` tới `~test17` | máy Xfce 1.5.4; Lotus nâng được từ kho của nó sau bàn giao |
| HO-29 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | máy từ 1.5.2 |
| HO-30 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| HO-31 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | đồng hồ ở màn đăng nhập của Xfce; tài khoản mới được hỏi đúng một lần |
| HO-32 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Bàn giao lúc khởi động"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau"; [phase-4b-rest.md](phase-4b-rest.md), mục c | kho phòng thử, `~test1` tới `~test17` | máy Xfce 1.5.4; mất mạng khi còn một thay đổi khác đang chờ; `apt-get -s autoremove` ở ba lúc. Hai lỗi F5, F6 đã sửa và đã thấy hết trên máy |
| OTA-01 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới bản bàn giao |
| OTA-02 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới bản bàn giao |
| OTA-03 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Máy 1.5.4"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | máy từ 1.5.2, cả hai bản |
| OTA-04 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| OTA-06 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Tắt máy, khởi động lại lúc đang cập nhật hệ thống ngầm"; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | bản sửa ở #479 đã thấy trên máy |
| OTA-07 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau"; [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | kho phòng thử, `~test1` tới `~test17` | – |
| ROL-07 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau"; [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | kho phòng thử, `~test1` tới `~test17` | – |
| ROL-11 | P0 | đạt một phần | `test_handover_chain.py`; [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | `3a4588e8`; kho phòng thử, `~test1` tới `~test17` | file trạng thái hỏng khi dòng của bước ở 5% và trang có trả lời: mới có CI; trên máy mới thử với dòng ở 0% |
| REP-01 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | kho phòng thử, `~test1` tới `~test17` | – |
| MINT-01 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | lặp lại các điểm của CIN-02 (mà CIN-03 đòi) sau khi cập nhật Cinnamon: biên bản chưa ghi |
| MINT-02 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| MINT-03 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| MINT-04 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| MINT-05 | P1 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| MINT-06 | P1 | đạt một phần | [phase-4b-p1.md](phase-4b-p1.md) | kho phòng thử, `~test17` | đổi chính nguồn apt của Mint sang bản mới. Lỗi H4: Software Sources không mở được khi `mintsources` của bản mới chưa về |
| LAB-01 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| LAB-02 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| LAB-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| APP-02 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | cài VLC qua App Center mới có trong nhật ký, trên Xfce |
| APP-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | – |
| APP-04 | P1 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 20:21 | bản thử test7 | mới mở cửa sổ, chưa gửi |
| APP-05 | P1 | đạt một phần | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | danh sách cập nhật hệ thống và phần dọn dẹp chưa ghi |
| PERF-02 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Thời gian, dung lượng, RAM" | kho phòng thử, `~test1` tới `~test17` | máy 2 GB, ba lần |
| BOOT-01 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | kho phòng thử, `~test1` tới `~test17` | Windows thật; máy từ 1.5.4 |
| BOOT-02 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | kho phòng thử, `~test1` tới `~test17` | – |
| BOOT-03 | P1 | đạt một phần | [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | kho phòng thử, `~test1` tới `~test17` | biên bản ghi đạt nhưng không nói đã thấy logo lúc khởi động và lúc tắt máy |
| BOOT-05 | P0 | đạt một phần | [phase-4b.md](phase-4b.md), "Máy 1.5.4"; [phase-4b.md](phase-4b.md), "UEFI, Secure Boot, máy cài từ ISO dựng bằng gói" | kho phòng thử, `~test1` tới `~test17` | mục Windows với Windows thật |
| REL-02 | P0 | **chưa chạy** | không có | – | của bản bàn giao; làm khi tải bản đó lên PPA thử |
| REG-01 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | – |
| REG-02 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | Wi-Fi và Bluetooth chỉ xem được trên máy thật |
| REG-04 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-05 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-06 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-07 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| REG-08 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | in tới máy in giả qua mạng; máy in thật chưa thử |
| REG-09 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | – |
| REG-10 | P0 | đạt một phần, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | Cinnamon đạt. Xfce tối sau 10 phút, khóa sau 25 phút: đã sửa ở `72a91f03`, còn đo lại trên máy đã bàn giao |
| REG-11 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | – |
| REG-12 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-13 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-14 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-15 | P0 | đạt, chạy lại | [phase-4b.md](phase-4b.md), "Máy 1.5.4" | kho phòng thử, `~test1` tới `~test17` | – |
| REG-16 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | – |
| REG-17 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md); [phase-4b.md](phase-4b.md), "Khi chưa bàn giao được, khi lỗi và khi có bản sau" | bản thử ~test15 (kho phòng thử) | – |
