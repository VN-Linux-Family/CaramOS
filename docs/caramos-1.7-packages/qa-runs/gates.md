# Bảng nghiệm thu các giai đoạn của CaramOS 1.7.0

Đọc lúc 23/12/2026, khoảng 23:20, ở commit `e25c0f46` của nhánh `caramos-1.7-packages`. Danh sách case lấy từ [qa.md](../qa.md), mục 6. Bảng này chỉ đọc lại bằng chứng đã có, không chạy thêm case nào trên máy.

**Kết luận: chưa giai đoạn nào đủ điều kiện để ký.** GĐ2, GĐ3 và GĐ4b còn case P0 trượt. Bản sửa của phần lớn các case trượt đã viết xong nhưng chưa merge.

## Cách đọc

- **Đạt:** bằng chứng cho thấy đủ các ý chính mà qa.md đòi. Có CI thì ghi tên test, có máy thì ghi biên bản.
- **Đạt một phần:** cột cuối ghi phần còn thiếu. Case đòi máy ảo mà mới có CI thì cũng nằm ở đây.
- **Trượt:** lần chạy gần nhất trên code đang có ở nhánh chung bị lỗi, hoặc lỗi đã sửa mà chưa chạy lại.
- **Chưa chạy:** không có biên bản nào.
- **Chạy lại:** kết quả có trước một lần đổi code liên quan, hoặc mới chạy trên bản thử, nên phải làm lại trên bản cuối.
- Nhật ký phòng thử GĐ4b, nhật ký thử `caramos-convert`, nhật ký tải lên PPA thử và biên bản của trang CaramOS chưa có trong repo. Bảng dẫn chúng theo giờ ghi trong nhật ký. Muốn ký giai đoạn nào thì phải đưa biên bản của giai đoạn đó vào `qa-runs/`.

## Tổng số

| Giai đoạn | Số case | Đạt | trong đó phải chạy lại | Đạt một phần | Trượt | Chưa chạy | P0 chưa đủ bằng chứng |
|---|---|---|---|---|---|---|---|
| GĐ2 | 88 | 41 | 5 | 26 | 2 | 19 | 40 trên 78 |
| GĐ3 | 25 | 12 | 10 | 12 | 1 | 0 | 12 trên 19 |
| GĐ4a | 71 | 24 | 20 | 13 | 0 | 34 | 39 trên 61 |
| GĐ4b | 91 | 57 | 57 | 23 | 1 | 10 | 27 trên 79 |

Mỗi case đếm một lần trong mỗi giai đoạn đòi nó, nên một case có thể nằm ở hai bảng. GĐ4a còn đòi chạy lại mọi P0 của GĐ2 và GĐ3 trên bản dựng từ PPA thử. Việc này chưa bắt đầu, vì cả bộ gói chưa lên PPA thử lần nào, và không tính vào số ở hàng GĐ4a.

## P0 chưa đủ bằng chứng

Thời gian là ước chừng công của một người trên một máy, không phải số đo. "Bản cuối" là bản từ commit sẽ gắn tag, hoặc lần tải lên PPA thử cuối cùng.

### Làm trước: đã trượt

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| HO-32 (GĐ4b) | Merge #476, chạy lại trường hợp ổ đầy, cộng hai phần còn thiếu, trên máy ảo | 2 giờ | Không, chỉ cần có #476 |
| PKG-09 (GĐ2) | Merge #476. Riêng màn hình đen trên Cinnamon (F7): sửa, hoặc chủ dự án đồng ý và sửa dòng trong qa.md | 1 giờ, chưa kể sửa F7 | Không |
| ID-06 (GĐ2) | Cài cạnh Ubuntu trên máy ảo UEFI từ ISO mới | 1 giờ | Không |

OTA-06 và ID-08 không trượt hẳn nhưng cũng cần sửa trước:

- **OTA-06:** khởi động lại lúc máy đang cập nhật nền thì dpkg bị ngắt giữa chừng, và các gói CaramOS không lên được nữa. Lỗi có từ 1.6.0. Merge bản sửa rồi chạy lại, khoảng 1 giờ.
- **ID-08:** `original-copies.yml` chưa có trên `main` nên chưa chạy hằng ngày. Một PR nhỏ vào `main` là đủ.

### GĐ2

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| REG-01..17, ISO-08, ID-01..04, CIN-02..04, DEF-02, 05, 06, 09, 10, RUN-01, 09, 15, ISO-05 | Một lượt trên hai máy ảo cài từ ISO mới (Cinnamon, Xfce). Kịch bản đã viết xong, đang chờ địa chỉ của phòng thử. Riêng REG-10 phải để máy yên 25 và 30 phút | Nửa ngày | Không. Bản cuối chỉ lặp lại phần có code đổi |
| PERF-01 | Máy ảo 2 GB, ba lần mỗi ISO | 2 giờ | Có |
| OTA-05 | Máy ảo cài từ ISO, nhận bản kế tiếp từ PPA thử | 1 giờ | Có |
| REL-01 | Bấm giờ lần tải lên PPA thử tới | Làm cùng lần tải | Có |

### GĐ3

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| CONV-07, CONV-12, RUN-11 | Một máy ảo Mint 22.3 chuyển một lần, cài thêm mintupgrade, kiểm cả ba | 2 giờ | Không |
| CONV-13, CONV-11, CONV-17 | Một máy ảo nữa: tài khoản không có quyền quản trị, bộ gõ tiếng Trung, trả lại giao diện Mint | 2 giờ | Không |
| CONV-04 | Mở gói trên phiên chạy thử của LMDE, Mint 21 và Mint 27, không cần cài | 1 giờ | Không |
| CONV-18, 19, 21 | Máy ảo Xfce hai tài khoản và Mint 22.0, sau khi merge bản sửa | 3 giờ | Sau khi merge |
| OTA-09 | Máy vừa chuyển, nhận bản kế tiếp từ PPA thử | 1 giờ | Có |
| BOOT-04 | Máy ảo UEFI có Windows thật | 2 giờ | Có |

### GĐ4a

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| REP-03 | Máy ảo: đọc `stats.conf`, so với báo cáo gửi đi | 30 phút | Không |
| REP-07 | Gửi thử từng mã lên trang thật rồi xem trang thống kê. Việc này thêm số vào thống kê thật, nên cần chủ dự án đồng ý | 30 phút | Không |
| REL-02, REL-04 (phần thử), REL-01 | Tải cả bộ lên PPA thử, cắt ngang một lần, thử dừng khẩn | Một ngày, phần lớn là chờ Launchpad | Có |
| MINT-01..04, LAB-01, 02, APP-02, 03, PERF-02, OTA-05, 06, 12, REG-01..17 trên máy từ ISO | Hai máy ảo cài từ ISO cùng số với bản trên PPA thử; LAB cần hai máy | Một ngày | Có |
| OTA-01, 02, 03, 11 và REG-01..17 trên máy 1.x | Máy ảo cài từ ISO cũ (1.0.12, 1.3.3, 1.5.2, 1.6.0), cập nhật từ PPA thử | Một ngày | Có |
| REG-01..17 trên máy thật | Máy thật; phải có chủ dự án cho phép từng lần cài | 2 giờ | Có |
| OTA-09 | Như GĐ3 | | Có |

### GĐ4b, trước nấc 5%

| Case | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|
| HO-31 | Một máy ảo 1.6.0 nhiều tài khoản, bàn giao một lần | 1 giờ | Không |
| HO-05, HO-14 | Máy ảo, chặn trang CaramOS, đẩy đồng hồ 14 ngày và giữ đồng hồ đó qua lần khởi động | 1 giờ | Không |
| HO-07b, 26, 28, 30, ROL-07, REP-01, HO-19 | Các bản sao của một máy ảo 1.5.4, mỗi case một điều kiện | 4 giờ | Không |
| HO-15 | Trước hết đối chiếu dòng 22:41 của nhật ký với qa.md, rồi thử lại từng app một | 1 giờ | Không |
| HO-23 | Một máy Cinnamon và một máy Xfce đã bàn giao | 1 giờ | Không |
| HO-17, 20, 21, 29, OTA-01, 02, 03 | Máy ảo cài từ các ISO cũ, đi hết chuỗi tới bản bàn giao. Làm chung một lượt | Một ngày | Có |
| HO-03 | Đọc log của bản dựng ISO có bước bàn giao | 15 phút | Có |
| ROL-11 | Máy ảo, bản thử có cổng bàn giao bị hỏng | 1 giờ | Có |
| BOOT-01, PERF-02 | Máy ảo UEFI có Windows thật; máy ảo 2 GB, ba lần | 3 giờ | Có |
| REL-02 | Khi tải bản bàn giao lên PPA thử | Làm cùng lần tải | Có |

## P1 chưa đủ bằng chứng

P1 được bỏ qua nếu chủ dự án đồng ý.

| Case | Giai đoạn | Cách rẻ nhất | Mất | Cần bản cuối? |
|---|---|---|---|---|
| CONV-09 (trượt) | GĐ3 | Merge bản sửa, rút mạng lúc đang tải một lần nữa | 30 phút | Sau khi merge |
| ID-07, CIN-05, DEF-07, DEF-08, RUN-10, PERF-04 | GĐ2 | Làm cùng lượt máy ảo của GĐ2 | 2 giờ | Không |
| ROL-06 | GĐ4a | Máy thật có USB Wi-Fi; hoặc chấp nhận CI | 30 phút | Không |
| ROL-08 | GĐ4a | Bấm giờ khi thử dừng khẩn trên PPA thử | 15 phút | Có |
| REP-06 | GĐ4a | Làm cùng REP-07 | | Không |
| MINT-05, 06, APP-04, 05 | GĐ4a | Làm cùng lượt máy từ ISO 1.7.0 | 2 giờ | Có |
| PERF-03 | GĐ4a | Máy thật, làm cùng REG | 1 giờ | Có |
| HO-10, 11, 22, RUN-08, MINT-06, APP-04, 05 | GĐ4b | Bản sao của các máy ảo đã bàn giao hoặc đang chờ | 4 giờ | Không |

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

Tính riêng cả hai việc này thì 1.7.x có 14 bước, vẫn ít hơn 15. REL-01 chưa đạt trọn vì còn mục 4 của M1: bấm giờ công người của lần tải lên PPA thử, phải dưới 30 phút.

## Chỗ biên bản ghi khác nội dung

Bảng dưới đây theo nội dung từng dòng, không theo nhãn. Các dòng sau của nhật ký phòng thử GĐ4b có nhãn không khớp:

- 20:01 ghi HO-19 và ROL-11, nội dung là HO-14. Dòng 22:41 cũng ghi HO-19 và ROL-11 cho cùng loại thử đó.
- 19:44 ghi HO-07a, nội dung là phần đầu của HO-07b. HO-07a thật nằm ở 22:45.
- 22:45 ghi HO-08b, nội dung là phần thêm của HO-08.
- 19:37 ghi HO-26, mới là phần thứ ba của case.
- 18:58, 20:21 và 22:37 ghi REG-01..15, nhưng không cho thấy REG-03, 07, 09, 10, 11 và phần in thử của REG-08.
- 22:41 ghi gói tổng vẫn được cài khi đã gỡ mugshot và mintbackup. qa.md (HO-15) mong đợi ngược lại.

## GĐ2: ISO dựng từ gói

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| PKG-01 | P0 | đạt | job "caramos-ota and caramos-desktop source packages, built like Launchpad + lintian", [run 51376068348](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068348) | `e25c0f46` | – |
| PKG-03 | P0 | đạt | job "caramos-ota and caramos-desktop source packages, built like Launchpad + lintian", [run 51376068348](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068348) | `e25c0f46` | – |
| PKG-04 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_versions.py` | `e25c0f46` | – |
| PKG-06 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_order_and_apps.py`; piuparts [run 51376068245](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068245) | `e25c0f46` | – |
| PKG-07 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py`; `test_artwork.py` của caramos-artwork | `e25c0f46` | – |
| PKG-09 | P0 | **trượt**, chạy lại | phase-4b-rest.md (PR #476), mục b, F2, F3, F7 | bản thử `~test931` | Xfce: thanh tác vụ hỏng sau khi gỡ rồi cài lại, bản sửa ở #476 (chưa merge) đã qua năm thứ tự. Cinnamon: tài khoản dùng giao diện mới đăng nhập vào màn hình đen sau khi purge (F7), chưa sửa. Chưa thử trên máy cài từ ISO |
| PKG-10 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py`; [phase-2.md](phase-2.md), "Kiểm trên VM" | `e25c0f46` | – |
| PKG-11 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py` | `e25c0f46` | – |
| PKG-12 | P1 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py` | `e25c0f46` | – |
| PKG-13 | P0 | đạt | `tools/release/tests/`, job "tools/qa tests" | `e25c0f46` | – |
| PKG-14 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_pictures.py`; `packages/caramos-ota/tests/`: `test_release_pictures.py` | `e25c0f46` | 33 hình được chủ dự án chấp nhận tạm, sẽ thay sau |
| MS-01 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `e25c0f46` | – |
| MS-02 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `e25c0f46` | – |
| MS-03 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `e25c0f46` | – |
| MS-04 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `e25c0f46` | – |
| MS-05 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `e25c0f46` | – |
| MS-06 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adopt.py` | `e25c0f46` | – |
| MS-07 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_cinnamon_session.py` | `e25c0f46` | – |
| MS-08 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_divert.py` / `test_patches.py` / `test_cinnamon_real_files.py` / `test_xfce_plugins.py` | `e25c0f46` | lượt quét "diversion sweeps" đang chạy trên `e25c0f46` |
| MS-09 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_divert.py` / `test_patches.py` / `test_cinnamon_real_files.py` / `test_xfce_plugins.py` | `e25c0f46` | lượt quét "diversion sweeps" đang chạy trên `e25c0f46` |
| MS-10 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_divert.py` / `test_patches.py` / `test_cinnamon_real_files.py` / `test_xfce_plugins.py` | `e25c0f46` | lượt quét "diversion sweeps" đang chạy trên `e25c0f46` |
| MS-11 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_edition_guard.py` | `e25c0f46` | – |
| MS-12 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_seed_in_fakeroot.py`; `packages/caramos-ota/tests/`: `test_seed.py` | `e25c0f46` | – |
| MS-13 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_seed_in_fakeroot.py`; `packages/caramos-ota/tests/`: `test_seed.py` | `e25c0f46` | – |
| MS-14 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_package_rules.py` | `e25c0f46` | – |
| MS-15 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_user_steps_snippet.py` | `e25c0f46` | – |
| MS-16 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_adoption_tables.py`; [run 51376068287](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068287) | `e25c0f46` | thêm ISO 1.7.0 vào bảng sau khi gắn tag |
| MS-17 | P0 | đạt | piuparts [run 51376068245](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068245) | `e25c0f46` | – |
| MS-18 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_identity.py` / `test_boot.py` / `test_greeter.py` / `test_system.py` / `test_originals.py` | `e25c0f46` | – |
| MS-19 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_fakeroot_install.py` | `e25c0f46` | – |
| MS-20 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_identity.py` | `e25c0f46` | – |
| MS-21 | P0 | đạt | `packages/caramos-desktop/tests/`: `test_input_method.py` | `e25c0f46` | – |
| DEF-01 | P0 | đạt, chạy lại | [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `f836d1c9` / `d1ce33e9` | – |
| DEF-02 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_defaults.py` | `e25c0f46` | mới có CI, chưa chạy trên máy |
| DEF-05 | P0 | đạt một phần | [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `f836d1c9` | phiên cinnamon2d mới thấy là vào được |
| DEF-06 | P0 | đạt một phần | [phase-2.md](phase-2.md), 2d và 2e | `d1ce33e9` | file notifyd người dùng đã sửa: chưa thử |
| DEF-07 | P1 | đạt một phần | `packages/caramos-desktop/tests/`: `test_menu.py` / `test_pictures.py`; [phase-2.md](phase-2.md), 2c và 2d | `e25c0f46` | mới có CI, cộng biểu tượng trên thanh tác vụ |
| DEF-08 | P1 | đạt một phần | `packages/caramos-desktop/tests/`: `test_menu.py` / `test_pictures.py`; [phase-2.md](phase-2.md), 2c và 2d | `e25c0f46` | mới có CI, cộng biểu tượng trên thanh tác vụ |
| DEF-09 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_system.py` | `e25c0f46` | phần trên máy chưa đối chiếu |
| DEF-10 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 23:13 | bản thử test11 | mới thấy trên máy 1.6.0 đã cập nhật; chưa thử hình nền riêng trên máy từ ISO |
| ID-01 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_identity.py`; [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `e25c0f46` | phần trên máy đã chụp file nhưng chưa ai đối chiếu từng dòng với qa.md |
| ID-02 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_identity.py`; [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `e25c0f46` | phần trên máy đã chụp file nhưng chưa ai đối chiếu từng dòng với qa.md |
| ID-03 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_identity.py`; [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `e25c0f46` | phần trên máy đã chụp file nhưng chưa ai đối chiếu từng dòng với qa.md |
| ID-04 | P0 | **chưa chạy** | không có | – | mintupgrade trên máy cài từ ISO |
| ID-06 | P0 | **trượt**, chạy lại | [phase-2.md](phase-2.md), "Khởi động, phiên chạy thử và trình cài đặt"; sửa ở #462, `test_boot_name.py` xanh | trượt ở `63398470` | cài lại cạnh Ubuntu, UEFI, từ ISO có bản sửa |
| ID-07 | P1 | đạt một phần | `packages/caramos-ota/tests/`: `test_identity.py` | `e25c0f46` | mới có CI, chưa xem trên máy |
| ID-08 | P0 | đạt một phần | [phase-2.md](phase-2.md), "So bản gốc mỗi ngày" | chạy tay 23/12 | `original-copies.yml` chưa có trên `main`, nên chưa từng chạy hằng ngày |
| CIN-01 | P0 | đạt | chạy hằng ngày trên `main`, [run 51275274279](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51275274279) | 23/12/2026 | – |
| CIN-02 | P0 | đạt một phần | [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `63398470` | chưa đo cỡ chữ và khoảng cách, mới nhìn bằng mắt |
| CIN-03 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_patches.py`; nhật ký phòng thử GĐ4b, dòng 20:59 | `e25c0f46` | trên máy cài từ ISO mới; tới giờ mới thấy trên máy 1.5.4 đã bàn giao |
| CIN-04 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_patches.py` | `e25c0f46` | mới có CI, chưa chạy trên máy |
| CIN-05 | P1 | đạt một phần | [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `63398470` | chưa bấm qua từng applet |
| RUN-01 | P0 | đạt một phần | [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `f836d1c9` / `d1ce33e9` | phần trên máy chưa đối chiếu đủ |
| RUN-09 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_user_steps.py` / `test_user_steps_snippet.py` | `e25c0f46` | mới có CI, chưa chạy trên máy |
| RUN-10 | P1 | đạt một phần | `packages/caramos-desktop/tests/`: `test_user_steps_snippet.py` | `e25c0f46` | chưa có số đo mili giây trên máy |
| RUN-15 | P0 | đạt một phần | `packages/caramos-desktop/tests/`: `test_user_steps.py` / `test_user_steps_snippet.py` | `e25c0f46` | mới có CI, chưa chạy trên máy |
| OTA-05 | P0 | đạt một phần | [phase-4a.md](phase-4a.md), "Cập nhật (OTA)"; nhật ký phòng thử GĐ4b, dòng 21:22, 21:30, 22:16 | `e7585444`; bản thử test10 | từ PPA thử thật, trên máy cài từ ISO |
| ISO-01 | P0 | đạt | [run 51376068263](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068263) | `e25c0f46` | – |
| ISO-02 | P0 | đạt, chạy lại | [phase-2.md](phase-2.md), "Khởi động, phiên chạy thử và trình cài đặt" | `63398470` (Cinnamon), `ee464db7` (Xfce) | – |
| ISO-03 | P0 | đạt, chạy lại | [phase-2.md](phase-2.md), "Khởi động, phiên chạy thử và trình cài đặt" | `63398470` (Cinnamon), `ee464db7` (Xfce) | – |
| ISO-04 | P0 | đạt, chạy lại | [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `f836d1c9` / `d1ce33e9` | kế hoạch đòi làm lại trên commit cuối |
| ISO-05 | P0 | đạt một phần, chạy lại | [phase-2.md](phase-2.md), "Khởi động, phiên chạy thử và trình cài đặt" | `63398470`; ô tên người dùng: `49ec0e42` | bộ gõ bật trong cài đặt Fcitx còn bật ở lần đăng nhập sau: chưa thấy trên máy |
| ISO-06 | P1 | đạt | bước kiểm ảnh trong [run 51376068263](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51376068263) | `e25c0f46` | – |
| ISO-07 | P1 | đạt, chạy lại | [run 51277221691](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51277221691): Cinnamon 2.904.241.049 byte (1.6.0: 2.991.894.528), Xfce 2.857.124.744 byte (1.6.0: 2.877.140.992) | `081aba7f`, nén xz | đo lại trên ISO cuối |
| ISO-08 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 21:22 và 22:16 | bản thử test10 | mới thấy "không có bước nào chạy"; chưa kiểm sổ migration và `apt-mark showmanual` |
| ISO-09 | P2 | đạt một phần | [phase-2.md](phase-2.md), "Khởi động, phiên chạy thử và trình cài đặt" | `ee464db7` | mới đo bản Xfce |
| APP-01 | P0 | đạt | job "caramos-app-center tests", [run 51361943208](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51361943208) | `bcec6c39` | job đang chờ trên `e25c0f46` |
| PERF-01 | P0 | đạt một phần | [phase-2.md](phase-2.md), "So máy cài từ ISO mới…" | `f836d1c9` / `d1ce33e9` | mới đo một lần, máy 4 GB (899→897 và 695→675 MiB); case đòi máy 2 GB, ba lần |
| PERF-04 | P1 | **chưa chạy** | không có | – | đo lần đăng nhập đầu của tài khoản mới |
| REL-01 | P0 | đạt một phần | mục "Đếm bước phát hành" ở trên; [phase-4a-release.md](phase-4a-release.md) | `e25c0f46` | danh sách đã ngắn hơn; còn bấm giờ lần tải lên PPA thử (dưới 30 phút công người) |
| REL-05 | P0 | đạt | `packages/caramos-ota/tests/`: `test_release_history.py` và các test cùng tên | `e25c0f46` | – |
| REG-01 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-02 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-03 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-04 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-05 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-06 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-07 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-08 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-09 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-10 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-11 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-12 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-13 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-14 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-15 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-16 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |
| REG-17 | P0 | **chưa chạy** | không có | – | chưa chạy trên máy cài từ ISO mới |

## GĐ3: chuyển máy Linux Mint

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| MS-22 | P0 | đạt | `packages/caramos-convert/tests/`, job "caramos-convert .deb, and in a fake root without root" | `e25c0f46` | quét mọi chỗ ngắt: xanh ở `3199b3d6`, đang chạy trên `e25c0f46` |
| RUN-11 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 16:53, 17:06; `test_user_steps_converting.py` | `~test17` | tài liệu còn nguyên, đã thấy trên máy; đồng hồ chạy chậm và thư mục nhà đã chuyển một lần trước đó mới có CI |
| RUN-12 | P1 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả" | `~test29` | – |
| OTA-09 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 16:59 | `~test17` lên `~test18` | caramos-ota đã lên bản sau, các gói cấu hình thì chưa vì hai bản thử cùng số phát hành; chưa chạy theo tỷ lệ |
| CONV-01 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; nhật ký thử `caramos-convert`, 23/12, 21:30 tới 22:58 | `~test29`; có chạy thử trước: `~test31` tới `~test39` | – |
| CONV-02 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; nhật ký thử `caramos-convert`, 23/12, 15:45 tới 17:06, 21:30 | `~test29`; có chạy thử trước: bản thử của nhánh | chưa so với máy Xfce cài từ ISO |
| CONV-03 | P0 | **đạt** | [phase-3.md](phase-3.md), "Mint 22.0 và 22.1 (Task 13m)" và Task 11b (22.2) | `504a9733b` | 22.0 và 22.2 Cinnamon, 22.1 Xfce; chạy thử qua ngay lần đầu. Chưa có: 22.0 Xfce, 22.1 Cinnamon, 22.2 Xfce |
| CONV-04 | P0 | đạt một phần | [phase-3.md](phase-3.md), "Kết quả"; `test_support.py`, `test_package.py` | `~test29` | mới từ chối đúng trên MATE; LMDE, Mint 21, Mint 27 mới có CI |
| CONV-05 | P0 | đạt, chạy lại | nhật ký thử `caramos-convert`, 23/12, 16:53 | `~test17` | – |
| CONV-06 | P1 | đạt, chạy lại | nhật ký thử `caramos-convert`, 23/12, 15:52, 16:53, 17:07 | `~test12`, `~test17` | – |
| CONV-07 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 16:53 | `~test17` | Software Sources và Driver Manager còn trên máy nhưng chưa mở; mintupgrade chưa cài nên chưa kiểm |
| CONV-08 | P1 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; nhật ký thử `caramos-convert`, 23/12, 16:58 | `~test17` | – |
| CONV-09 | P1 | **trượt**, chạy lại | nhật ký thử `caramos-convert`, lỗi X9 và lượt D, 22:46 | nhánh chung sau #464 | rút mạng lúc tải thì cửa sổ đứng mãi ở "Đang tải phần mềm". Có bản sửa thì qua; bản sửa chưa merge |
| CONV-11 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 15:52, 19:23; `test_user_steps_convert.py` | `~test12`, `~test23` | đã thấy đủ các phần của bản sao, và tài khoản chưa đăng nhập thì không có bản sao; chưa xem chủ sở hữu và thứ tự ghi trên máy |
| CONV-12 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 16:53, 17:28 | `~test17` | `dist-upgrade` không gỡ gì, đã thấy trên máy; còn script đọc `Depends` của `mint-meta` để kiểm `Conflicts` |
| CONV-13 | P0 | đạt một phần | [phase-3.md](phase-3.md), "Kết quả" | `~test29` | tài khoản không có quyền quản trị bấm "Khởi động lại"; máy đã bật hơn 20 phút |
| CONV-14 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; nhật ký thử `caramos-convert`, 23/12, 17:03 | `~test17` | – |
| CONV-15 | P0 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả"; nhật ký thử `caramos-convert`, 23/12, 18:31, 18:42 | `~test23` | – |
| CONV-16 | P1 | đạt, chạy lại | [phase-3.md](phase-3.md), "Kết quả" | `~test29` | – |
| CONV-17 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 21:30 tới 22:36 | bản thử của nhánh | bộ gõ tiếng Trung (ibus-libpinyin); Bamboo, Unikey và máy không có bộ gõ đã qua |
| CONV-18 | P0 | đạt một phần, chạy lại | nhật ký thử `caramos-convert`, 23/12, lượt Z | `~test39` | Xfce hai tài khoản, Mint 22.0, từ USB, có người dùng apt ở giữa; phép đếm phần hệ thống đúng khi có bản sửa X3 |
| CONV-19 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 22:53 và 23:09 | `~test31` | gói cài lỗi và thư mục liên kết ra ngoài: đã qua trên máy; các trường hợp còn lại mới có CI |
| CONV-20 | P1 | đạt, chạy lại | nhật ký thử `caramos-convert`, 23/12 | `~test31`, `~test37` | – |
| CONV-21 | P0 | đạt một phần | `test_homes.py`; nhật ký thử `caramos-convert`, 23:09 | `e25c0f46` | mới thấy một loại lỗi trên máy |
| BOOT-04 | P0 | đạt một phần, chạy lại | nhật ký thử `caramos-convert`, 23/12, 22:53 tới 23:06 | `~test31` | hệ thứ hai chỉ là bản thay thế có đường dẫn của Windows |

## GĐ4a: phát hành 1.7.0

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| PKG-05 | P1 | đạt | `packages/caramos-ota/tests/`: `test_prepare_release.py` | `e25c0f46` | – |
| OTA-01 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới 1.7.0 |
| OTA-02 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới 1.7.0 |
| OTA-03 | P0 | đạt một phần, chạy lại | nhật ký phòng thử GĐ4b, dòng 16:20, 16:27, 19:43, 21:07 | bản thử test1 tới test9 | máy từ 1.5.2, cả hai bản; từ PPA thử thật |
| OTA-05 | P0 | đạt một phần | [phase-4a.md](phase-4a.md), "Cập nhật (OTA)"; nhật ký phòng thử GĐ4b, dòng 21:22, 22:16 | `e7585444`; bản thử test10 | theo tỷ lệ, trên máy cài từ ISO, từ PPA thử thật |
| OTA-06 | P0 | đạt một phần, chạy lại | [phase-4a.md](phase-4a.md), "Cập nhật (OTA)"; nhật ký phòng thử GĐ4b, dòng 22:40, 23:09 | `e7585444`; bản thử test11 | khởi động lại lúc đang cập nhật nền thì dpkg bị ngắt; bản sửa chưa merge. Chưa chạy trên máy cài từ ISO |
| OTA-07 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Cập nhật (OTA)" | `e7585444` | code cổng phát dần đổi sau đó |
| OTA-09 | P0 | đạt một phần | nhật ký thử `caramos-convert`, 23/12, 16:59 | `~test17` lên `~test18` | như ở GĐ3; phải chạy theo tỷ lệ phát, từ PPA thử |
| OTA-10 | P0 | đạt, chạy lại | phase-4b-rest.md (PR #476), mục d | bản thử của kho cục bộ | ghi chép chưa merge |
| OTA-11 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 16:27 | bản thử test1 | so golden, REG, và từ 1.5.2 |
| OTA-12 | P0 | đạt một phần, chạy lại | [phase-4a.md](phase-4a.md), "TC-OTA-12, mất điện lúc đang nâng"; `test_apt_repair.py` | `e7585444` | trường hợp 1 và 3 trên máy cài từ ISO |
| ROL-01 | P0 | đạt | `packages/caramos-ota/tests/`: `test_rollout.py` (`BucketTests`) | `e25c0f46` | – |
| ROL-02 | P0 | đạt | `packages/caramos-ota/tests/`: `test_rollout.py` (`BucketTests`) | `e25c0f46` | – |
| ROL-03 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" và "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-04 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" và "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-05 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" và "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-06 | P1 | đạt một phần | `packages/caramos-ota/tests/`: `test_rollout.py` (`BucketTests`) | `e25c0f46` | chưa có card USB thật |
| ROL-07 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-08 | P1 | đạt một phần | [release-process.md](../../release-process.md#dừng-khẩn); [phase-4a-release.md](phase-4a-release.md) | `e25c0f46` | chưa bấm giờ dừng khẩn trên PPA thử |
| ROL-09 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-10 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)"; câu cuối: `test_system_update_plan.py` | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-11 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-12 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-13 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-14 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-15 | P0 | đạt, chạy lại | phase-4b-rest.md (PR #476), mục d; `test_engine_chain.py` | bản thử của kho cục bộ | ghi chép chưa merge |
| ROL-16 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-17 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | code cổng phát dần đổi sau đó |
| ROL-18 | P0 | đạt | `tools/release/tests/test_rollout_row.py` | `e25c0f46` | – |
| REP-01 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" (phần GĐ4a) | `e7585444` | code cổng phát dần đổi sau đó |
| REP-02 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" | `e7585444` | code cổng phát dần đổi sau đó |
| REP-03 | P0 | **chưa chạy** | không có | – | đọc dòng chữ trong `stats.conf` trên máy, so với báo cáo thật gửi đi |
| REP-04 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" | `e7585444` | code cổng phát dần đổi sau đó |
| REP-05 | P1 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Báo cáo (REP)" | `e7585444` | code cổng phát dần đổi sau đó |
| REP-06 | P1 | đạt một phần | biên bản của trang CaramOS, bản xem trước | 23/12/2026 | chưa xem trên trang thật |
| REP-07 | P0 | đạt một phần | biên bản của trang CaramOS; trang thật kiểm 23/12 lúc 21:27 (5, 25, 0, xóa thì 100) | 23/12/2026 | từng mã lý do trên trang thống kê thật; mới thấy ở bản xem trước |
| MINT-01 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| MINT-02 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| MINT-03 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| MINT-04 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| MINT-05 | P1 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| MINT-06 | P1 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| LAB-01 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| LAB-02 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| LAB-04 | P0 | đạt, chạy lại | [phase-4a.md](phase-4a.md), "Hai máy nhân bản" | `e7585444` | code cổng phát dần đổi sau đó |
| APP-02 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| APP-03 | P0 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| APP-04 | P1 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| APP-05 | P1 | **chưa chạy** | không có | – | trên máy cài từ ISO 1.7.0 |
| PERF-02 | P0 | **chưa chạy** | không có | – | máy 2 GB, trước và sau khi lên caramos-ota 1.7.0, và máy cài từ ISO |
| PERF-03 | P1 | **chưa chạy** | không có | – | máy thật |
| REL-01 | P0 | đạt một phần | mục "Đếm bước phát hành" ở trên | `e25c0f46` | bấm giờ lần tải lên PPA thử |
| REL-02 | P0 | đạt một phần | nhật ký tải lên PPA thử, 20:58 tới 21:08; `test_half_release.py` | `c861c4db` | mới thấy lệnh từ chối; chưa có cả chuỗi lên xong |
| REL-04 | P0 | đạt một phần | nhật ký tải lên PPA thử, 21:14 tới 22:14 | `c861c4db` | N=12 dừng giữa chừng; còn cả chuỗi N=13, cắt ngang rồi chạy lại, ISO cùng số, dừng khẩn |
| REG-01 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-02 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-03 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-04 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-05 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-06 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-07 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-08 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-09 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-10 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-11 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-12 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-13 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-14 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-15 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-16 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |
| REG-17 | P0 | **chưa chạy** | không có | – | cả ba loại máy: từ ISO 1.7.0, 1.x đã lên 1.7.0, và máy thật |

## GĐ4b: bàn giao, trước nấc 5%

| Case | Mức | Kết quả | Bằng chứng | Bản dựng, commit | Còn thiếu |
|---|---|---|---|---|---|
| DEF-03 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:52, 20:55, 22:35 | bản thử test9, test11 | nhật ký chưa ghi: phím tắt clipboard, giá trị của zz_caramos.gschema.override ở tài khoản mới, và dconf update chỉ chạy ngoài phiên |
| DEF-04 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:00, 21:37 | bản thử test6, test10 | – |
| ID-05 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:54, 22:35 | bản thử test9, test11 | – |
| RUN-02 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-04 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 22:33, 23:13 | bản thử test11 | – |
| RUN-05 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-06 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-07 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-08 | P1 | **chưa chạy** | không có | – | cả case |
| RUN-13 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| RUN-14 | P1 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| HO-01 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 16:30, 19:59, 21:12, 21:51, 22:38, 22:53 | bản thử test1, test5, test7, test9, test10, test11 | – |
| HO-02 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 18:03, 18:05, 18:43, 18:54 | bản thử test4, test5 | – |
| HO-03 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 21:22, 22:16 | bản thử test10 | log của một bản dựng ISO có bước bàn giao |
| HO-04 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:20, 22:41 | bản thử test6, test11 | – |
| HO-05 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 22:45 | bản thử test11 | lần khởi động sau 14 ngày: cổng đã mở, chưa thấy bàn giao chạy |
| HO-06 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 22:45 | bản thử test11 | – |
| HO-07a | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 22:45 | bản thử test11 | – |
| HO-07b | P0 | đạt một phần, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:44, 20:19 | bản thử test6, test7 | `/boot` chỉ đọc; ổ đầy lúc cài lại cinnamon-common |
| HO-08 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:52, 22:45 | bản thử test6, test11 | – |
| HO-08b | P1 | đạt, chạy lại | phase-4b-rest.md (PR #476), mục c | bản thử của kho cục bộ | trang hướng dẫn chưa mở được vì máy thử không ra tới trang CaramOS |
| HO-09 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:34, 22:45 | bản thử test6, test11 | – |
| HO-10 | P1 | **chưa chạy** | không có | – | cả case |
| HO-11 | P1 | **chưa chạy** | không có | – | cả case |
| HO-12 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:12, 21:37 | bản thử test6, test10 | – |
| HO-13 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 16:38 tới 17:12 | bản thử test1 tới test4 | – |
| HO-14 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 20:01, 22:41 | bản thử test6, test11 | máy đã nghe 0% rồi bị chặn đường tới trang CaramOS, 14 ngày sau nhận bản sửa |
| HO-15 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 20:52, 22:35, 22:41; `test_handover_apt.py` | bản thử test9, test11 | bulky trên Cinnamon. Dòng 22:41 ghi gỡ mugshot, mintbackup mà gói tổng vẫn vào, còn qa.md nói máy không có gói tổng: phải xem lại bên nào đúng |
| HO-16 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:52, 22:35 | bản thử test9, test11 | – |
| HO-17 | P0 | **chưa chạy** | không có | – | cả case |
| HO-18 | P1 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:52, 22:35 | bản thử test9, test11 | – |
| HO-19 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 20:07, 22:41 | bản thử test6, test11 | trên máy đã bàn giao: migration không chạy, bước theo tài khoản chạy ở lần đăng nhập sau |
| HO-20 | P0 | đạt một phần, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:59, 21:12, 21:28, 21:51, 22:18, 22:53 | bản thử test7, test9, test10, test11 | máy từ 1.5.2, cả hai bản |
| HO-21 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 16:36, 22:53 | bản thử test1, test11 | máy từ 1.0.12, 1.3.3, 1.4.0, 1.5.2 |
| HO-22 | P1 | **chưa chạy** | không có | – | cả case |
| HO-23 | P0 | **chưa chạy** | không có | – | cả case |
| HO-24 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 16:29, 16:30, 19:12 | bản thử test1, test6 | – |
| HO-25 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 18:43, 18:54 | bản thử test5 | – |
| HO-26 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 19:37, 22:41 | bản thử test6, test11 | máy có cả hai desktop; bản sao ghi MATE |
| HO-27 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 17:55 | bản thử test4 | – |
| HO-28 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 18:43, 18:54 | bản thử test5 | trên máy 1.5.4 như qa.md đòi; mới xem trên 1.6.0 |
| HO-29 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 18:54 | bản thử test5 | máy từ 1.5.2 |
| HO-30 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 20:07, 22:41 | bản thử test6, test11 | máy thứ hai ở nhóm 3, bàn giao ngay cùng bản sửa nóng |
| HO-31 | P0 | đạt một phần, chạy lại | nhật ký phòng thử GĐ4b, dòng 22:33, 23:13 | bản thử test11 | giao diện đặt chung cho mọi tài khoản; tài khoản mới được hỏi đúng một lần; đồng hồ ở màn đăng nhập |
| HO-32 | P0 | **trượt**, chạy lại | nhật ký phòng thử GĐ4b, dòng 17:19 tới 18:13; phase-4b-rest.md (PR #476), mục c, F5, F6 | bản thử test1 tới test5 | ổ đầy cả với root: bàn giao bị chặn mãi. Bản sửa ở #476, chưa chạy lại trên máy. Còn: tắt tự động cập nhật sau khi cắt điện; `autoremove` ở ba lúc |
| OTA-01 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới bản bàn giao |
| OTA-02 | P0 | **chưa chạy** | không có | – | chuỗi từ 1.0.12 và 1.3.3 tới bản bàn giao |
| OTA-03 | P0 | đạt một phần, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:28, 21:27, 22:38, 22:53 | bản thử test8, test10, test11 | máy từ 1.5.2, cả hai bản |
| OTA-04 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 21:30, 22:16 | bản thử test10 | – |
| OTA-06 | P0 | đạt một phần, chạy lại | nhật ký phòng thử GĐ4b, dòng 22:40, 23:09 | bản thử test11 | khởi động lại lúc đang cập nhật nền thì dpkg bị ngắt (có cả ở 1.6.0). Bản sửa chưa merge; mới thấy phần tự chữa |
| OTA-07 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 19:20 | bản thử test6 | – |
| ROL-07 | P0 | đạt một phần | [phase-4a.md](phase-4a.md), "Phát dần (ROL)" | `e7585444` | 0% khi bước bàn giao chưa bắt đầu |
| ROL-11 | P0 | đạt một phần | `packages/caramos-ota/tests/`: `test_handover_chain.py` | `e25c0f46` | phần bàn giao mới có CI; dòng 20:01 và 22:41 của nhật ký ghi mã này nhưng nội dung là HO-14 |
| REP-01 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 17:51, 19:20, 19:34, 19:44, 19:52 | bản thử test4, test6 | `apt-busy`, `overlayroot`, `not-downloaded`, `boot-fat`; `in-use` chưa thấy trong báo cáo |
| MINT-01 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:59, 22:35 | bản thử test9, test11 | – |
| MINT-02 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:59, 22:35 | bản thử test9, test11 | – |
| MINT-03 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:59, 22:35 | bản thử test9, test11 | – |
| MINT-04 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:59, 22:35 | bản thử test9, test11 | – |
| MINT-05 | P1 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:59, 22:35 | bản thử test9, test11 | – |
| MINT-06 | P1 | **chưa chạy** | không có | – | cả case |
| LAB-01 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| LAB-02 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| LAB-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| APP-02 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 18:58, 20:21, 22:37 | bản thử test5, test7, test10 | cài VLC qua App Center mới làm trên Xfce |
| APP-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| APP-04 | P1 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 20:21 | bản thử test7 | mới mở cửa sổ, chưa gửi |
| APP-05 | P1 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 19:12, 20:21, 21:37, 22:37 | bản thử test6, test7, test10 | danh sách cập nhật hệ thống và dọn dẹp chưa ghi |
| PERF-02 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 18:18, 21:12, 22:38, 22:53 | bản thử test5, test9, test11 | máy 2 GB, ba lần; mới đo một lần trên máy 4 GB |
| BOOT-01 | P0 | đạt một phần | nhật ký phòng thử GĐ4b, dòng 22:38 | bản thử test11 | hệ thứ hai chỉ là bản thay thế có đường dẫn của Windows |
| BOOT-02 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 22:38 | bản thử test11 | – |
| BOOT-03 | P1 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 22:38 | bản thử test11 | – |
| BOOT-05 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:54, 22:35, 22:38 | bản thử test9, test11 | – |
| REL-02 | P0 | **chưa chạy** | không có | – | của bản bàn giao; làm khi tải bản đó lên PPA thử |
| REG-01 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| REG-02 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:21, 20:34 (Cinnamon); 18:58, 20:32, 22:37 (Xfce) | bản thử test5, test7, test9, test10 | – |
| REG-03 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | Wi-Fi và Bluetooth chỉ xem được trên máy thật |
| REG-04 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:21, 20:34 (Cinnamon); 18:58, 20:32, 22:37 (Xfce) | bản thử test5, test7, test9, test10 | – |
| REG-05 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:21, 20:34 (Cinnamon); 18:58, 20:32, 22:37 (Xfce) | bản thử test5, test7, test9, test10 | – |
| REG-06 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:21, 20:34 (Cinnamon); 18:58, 20:32, 22:37 (Xfce) | bản thử test5, test7, test9, test10 | – |
| REG-07 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| REG-08 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | in tới máy in giả qua mạng; máy in thật chưa thử |
| REG-09 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| REG-10 | P0 | đạt một phần, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | Cinnamon đạt; Xfce tối sau 10 phút, khóa sau 25 phút, đã sửa ở 72a91f031, đo lại trên máy đã bàn giao |
| REG-11 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| REG-12 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:21, 20:34 (Cinnamon); 18:58, 20:32, 22:37 (Xfce) | bản thử test5, test7, test9, test10 | – |
| REG-13 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:55, 22:35 | bản thử test9, test11 | – |
| REG-14 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:21, 20:34 (Cinnamon); 18:58, 20:32, 22:37 (Xfce) | bản thử test5, test7, test9, test10 | – |
| REG-15 | P0 | đạt, chạy lại | nhật ký phòng thử GĐ4b, dòng 20:21, 20:34 (Cinnamon); 18:58, 20:32, 22:37 (Xfce) | bản thử test5, test7, test9, test10 | – |
| REG-16 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
| REG-17 | P0 | đạt, chạy lại | [phase-4b-accounts.md](phase-4b-accounts.md) | bản thử ~test15 (kho phòng thử) | – |
