# Kết quả QA giai đoạn 4b (bàn giao máy 1.x sang gói): tài khoản và ứng dụng

Đêm 24/12/2026, giờ Việt Nam. Phần tài khoản và ứng dụng của việc 16 trong [plan-phase-4b.md](../plan-phase-4b.md), theo [qa.md](../qa.md). Phần bàn giao nằm ở [phase-4b.md](phase-4b.md).

**Đây là diễn tập, kho apt trong phòng thử**, giống [phase-4b.md](phase-4b.md): chưa có gói nào lên PPA, máy ảo tải gói từ một kho riêng có chữ ký đứng ở địa chỉ của PPA. Bản mang bước bàn giao là 1.7.0.1, bản sau nó (1.7.0.2) đổi một mặc định và có thêm một bước theo người dùng.

## Máy

| Tên | Cài từ | Máy ảo |
|---|---|---|
| C-160 | ISO CaramOS 1.6.0 Cinnamon đã phát hành | 4 GB, 2 CPU, màn hình 1280x800, không có driver đồ họa |
| X-160 | ISO CaramOS 1.6.0 Xfce đã phát hành | như trên |

Cả hai tự lên 1.6.0.1, rồi 1.7.0, rồi bàn giao sang gói, chỉ bằng lần kiểm hằng ngày của chính máy. Trước bàn giao, mỗi máy có các tài khoản: chưa chỉnh gì, dùng giao diện macOS, đã đổi theme, icon, font, hình nền và chỗ đặt thanh, có thư mục nhà mã hóa (ecryptfs), và một tài khoản chưa đăng nhập lần nào. X-160 có thêm 30 tài khoản học sinh đã đăng nhập một lần. Sau bàn giao, mỗi máy tạo thêm một tài khoản mới.

## Bước chạy theo từng tài khoản

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-RUN-02 | C-160, X-160 | đạt | Mọi tài khoản cũ nằm trong `accounts.json`, mốc của mỗi người ghi là máy đã bàn giao. dconf và xfconf trước và sau giống nhau từng dòng, ảnh màn hình giống nhau. Bước trên Cinnamon mất 20 tới 180 ms |
| TC-RUN-03 | C-160, X-160 | đạt | Lên bản sau: người còn giữ mặc định cũ nhận mặc định mới, người đã chọn Papirus giữ nguyên Papirus. Mỗi bước chạy một lần. Đăng nhập thêm khi chưa có bản mới thì không gì đổi |
| TC-RUN-05 | C-160, X-160 | đạt | Việc đang chờ lần đăng nhập kế tiếp còn nguyên qua bàn giao, và chạy trước bước theo người dùng. Cả hai xong trước khi Cinnamon hay thanh Xfce khởi động |
| TC-RUN-06 | C-160, X-160 | đạt | Thư mục nhà mã hóa còn khóa lúc bàn giao. Mở bằng mật khẩu ở màn đăng nhập: vẫn được tính là tài khoản cũ, mọi thiết lập giữ nguyên |
| TC-RUN-07 | C-160, X-160 | đạt | Tài khoản chưa đăng nhập lần nào được tính là tài khoản cũ, tài khoản tạo sau bàn giao là tài khoản mới. Tài khoản đã chỉnh giữ mọi thiết lập |
| TC-RUN-13 | C-160, X-160 | đạt | Không file nào trong `/home` do root tạo hay sửa |
| TC-RUN-04, 14 | C-160, X-160 | đạt | Người đang dùng một giao diện thì bước mới để yên. Tài khoản cũ bị thiếu trong danh sách vẫn được nhận ra là cũ |
| TC-LAB-03 | X-160 | đạt | 30 học sinh và 6 tài khoản khác: 52,7 giây từ kernel tới màn đăng nhập, phần đánh dấu xong trong cùng một giây. Sau đó đăng nhập lần lượt cả 30: mỗi tài khoản có mốc riêng của mình, không crash |

## Ứng dụng và thao tác hằng ngày, trên máy đã bàn giao

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-APP-03 | C-160, X-160 | đạt | Đổi qua sáu giao diện, đăng nhập lại sau mỗi lần: giao diện, thanh, app đã ghim giữ nguyên, menu Start mở được, không crash. Trên Cinnamon thấy Dock của giao diện macOS bị khuất: xem lỗi 1 |
| TC-REG-01 | C-160, X-160 | đạt | Gõ Telex "tiếng việt có dấu" trong Terminal, Firefox và LibreOffice Writer, đọc lại đúng từng chữ. Khay hiện "V" ngay sau khi đăng nhập |
| TC-REG-03 | X-160 | đạt | Trung tâm điều khiển mở được mạng dây, VPN, chế độ nguồn, màu nhấn, loa, micro, Nguồn, sáng tối, CaramOS Looks, Cài đặt và lịch. Máy ảo không có Wi-Fi và Bluetooth. Màn hình thấp thì phần trên bị khuất: xem lỗi 2 |
| TC-REG-07 | X-160 | đạt | Chuột phải trên desktop, "Mới" > "Thư mục", gõ tên, thư mục hiện trên desktop |
| TC-REG-08 | C-160, X-160 | đạt | In qua mạng tới một máy in giả: bản in tới nơi, hàng đợi trống. "Hàng đợi in" mở được, thấy bản in đang giữ và in tiếp khi thả ra |
| TC-REG-09 | C-160, X-160 | đạt | Chưa có bộ văn phòng: hiện cửa sổ "Máy chưa có ứng dụng mở được tệp này" với nút mở App Center. Có LibreOffice: file .docx mở bằng Writer, .xlsx mở bằng Calc, đúng nội dung |
| TC-REG-10 | C-160, X-160 | Cinnamon đạt, Xfce phải đo lại | Tài khoản không chỉnh gì, để yên. Cinnamon: đồng hồ hiện sau 15 phút, tới phút 26 thì phải gõ mật khẩu. Xfce: tới phút 31 thì hiện màn đăng nhập với tên người dùng, nhưng không ai xem lúc giữa. Đo từng nửa phút ở giai đoạn 2 thì màn hình tối sau 10 phút và khóa sau 25 phút, sớm hơn 5 phút; đã sửa ở 72a91f031. Gõ mật khẩu là về đúng phiên cũ, cửa sổ còn nguyên |
| TC-REG-11 | C-160, X-160 | đạt | 35% và 80%, khởi động lại sau mỗi lần: đúng mức đã đặt, không tắt tiếng |
| TC-REG-16 | C-160 | đạt | Hiệu ứng chuyển vùng làm việc và hiệu ứng lúc khởi động đã tắt |
| TC-REG-17 | C-160 | đạt | "Mới" > "Thư mục" có trên desktop và trong Nemo. Chữ dưới icon có viền tối, đọc được trên hình nền trắng |

## Phòng máy

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-LAB-01 | giáo viên C-160, học sinh X-160 | đạt | Dựng phòng bằng công cụ Phòng máy trước bàn giao, rồi bàn giao cả hai máy: phòng, chìa và Veyon 4.11.7 còn nguyên. Giáo viên thấy màn hình học sinh kèm tên, khóa và mở khóa được. Demo chiếu cả màn hình của giáo viên; khi giáo viên có hai màn hình thì mặc định chiếu màn hình 1, chọn "All screens" thì học sinh thấy cả hai |
| TC-LAB-02 | X-160 | đạt | Học sinh tự đăng nhập trước và sau bàn giao. Một chương trình lưu mật khẩu như Chrome vẫn lưu và đọc lại được ngay, không có câu hỏi keyring |

## Lỗi tìm thấy

1. **Cinnamon: Dock của giao diện macOS bị khuất một phần dưới mép màn hình** (1.6.0 đã có, không phải do bàn giao; đã sửa trong PR #479, có test). Ai đang dùng giao diện một thanh mà chọn macOS thì một phần ba dưới của Dock nằm ngoài màn hình, thanh trên cao hơn thiết kế, Dock không tự ẩn, và đăng nhập lại vẫn vậy. Mọi thứ vẫn bấm được. Nguyên nhân: giao diện bật thanh thứ hai trước khi ghi chiều cao của nó, Cinnamon lấy 40 px rồi ghi đè lên chiều cao của giao diện. Giờ chiều cao được ghi trước. Đã xem lại trên C-160 với một tài khoản cũ và một tài khoản mới: Dock nằm trọn trong màn hình, cả sau lần đăng nhập kế tiếp. Repo caramos-looks cần cùng chỗ sửa. Người đã chọn macOS từ trước không phải làm gì: ở lần đăng nhập đầu sau khi cập nhật, chiều cao đúng của giao diện được đặt lại một lần. Đã thử trên một máy ảo 1.6.0; chiều cao tự chỉnh bằng tay thì giữ nguyên.
2. **Xfce: Trung tâm điều khiển tràn lên quá mép trên của màn hình thấp** (1.6.0 đã có; đã sửa trong PR #479, có test). Trên màn hình 1280x800, mở "Nguồn" hay "Mạng dây" thì tiêu đề, nút đóng và các nút trên cùng không thấy được. Giờ mép trên luôn nằm trong màn hình. Đã xem lại trên X-160 với màn chính, "Mạng dây", loa, micro và "Nguồn". Màn hình 1366x768 mới chỉ có unit test. Phần vừa mở luôn nằm trên màn hình, kể cả khi nó ở cuối bảng (có test). Khi mở "Nguồn", thanh micro và ngày tháng nằm dưới mép dưới; và "Tạm ngưng" nằm đúng chỗ nút nguồn vừa bấm, nên bấm đúp thì máy ngủ.

## Điều nhận thấy, không phải lỗi của bàn giao

- Xfce tắt màn hình sau 10 phút, không phải 15 phút như CaramOS đặt: `dpms-on-ac-sleep` mặc định của Xfce là 10, đến trước `blank-on-ac`. 1.6.0 cũng vậy. Đã sửa ở 72a91f031: tối sau 15 phút, khóa sau 30 phút, đo trên máy cài từ ISO. Ai chỉ tự đặt riêng mục tắt màn hình ngắn hơn 15 phút thì mục đó không có tác dụng cho tới khi kéo lại thanh trượt (hiếm).
- Từ migration 20261125130000, giờ khóa của REG-10 là 15+10 phút trên Cinnamon và 15+15 phút trên Xfce. Lần chạy này kiểm theo số đó; qa.md đã được sửa theo.
- Lần đăng nhập đầu, Cinnamon viết lại file thiết lập của danh sách cửa sổ với cùng giá trị.
- Một lần trong cả đêm, `ibus-extension-gtk3` để lại một core dump đúng lúc một tài khoản Cinnamon đăng nhập. Màn hình không có gì lạ, gõ tiếng Việt không qua IBus. Chưa tìm nguyên nhân.
- Trên desktop Xfce, thùng rác tên là "Trash". 1.6.0 cũng vậy.

## Còn phải làm lại

- Màn hình 1366x768 cho lỗi 2, trên máy thật.
- Wi-Fi và Bluetooth trong Trung tâm điều khiển, máy in thật, loa thật: chỉ máy thật cho thấy.
- Demo "All screens" với màn hình thứ hai thật (máy chiếu). Lần này hai màn hình là một màn hình được RandR chia đôi.
- Phòng máy với nhiều máy học sinh cùng lúc (TC-LAB-05).
