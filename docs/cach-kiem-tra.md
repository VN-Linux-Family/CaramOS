# Kiểm tra sao cho đủ mà không phí

Quy tắc chung cho mọi bản CaramOS, cả 1.x lẫn 2.0, từ ngày 25/12/2026.

## Vì sao có trang này

Nếu mỗi lỗi tìm thấy lại kéo theo một vòng riêng (sửa, đọc lại, cài lại máy ảo, thử lại từ đầu), và trong lúc thử lại
gặp thêm một lỗi nhỏ thì thêm một vòng nữa, một bản cập nhật sẽ mãi không ra được. Tốn máy, tốn công, còn người dùng
thì vẫn chờ. Kỹ là tốt, nhưng công sức phải đặt đúng chỗ.

## Cách làm: gom, sửa hết, rà một lần

1. **Gom.** Rà toàn bộ một lượt và chỉ ghi lỗi ra, chưa sửa. Đủ 20 đến 30 lỗi, hoặc đã rà hết, thì dừng.
2. **Xếp hạng.** Mỗi lỗi một dòng: người dùng thấy gì, nặng hay nhẹ, nằm ở đâu trong mã.
3. **Sửa hết một lượt.** Chia theo khu vực (trình cài đặt, cập nhật, màn hình nền, ứng dụng, phòng máy). Ai nhận
   khu nào thì sửa mọi lỗi của khu đó. Sửa xong lỗi nào thì chạy test của lỗi đó, chưa dựng ISO, chưa cài lại máy.
4. **Ghép lại, dựng đúng một cặp ISO.**
5. **Rà lại toàn bộ đúng một lần** trên cặp ISO đó.
6. Vòng rà cuối thấy gì: lỗi chặn người dùng thì sửa ngay và chỉ thử lại đúng chỗ vừa sửa. Lỗi nhỏ thì ghi vào đợt
   sau, rồi phát hành.

## Lỗi nào thử tới đâu

| Lỗi | Ví dụ | Thử tới đâu |
| --- | --- | --- |
| **Chặn người dùng** (S1 trong qa.md) | mất dữ liệu, không vào được máy, không cài được, không cập nhật được, không gõ được tiếng Việt | Test riêng, test của gói, thử trên cả Cinnamon và Xfce, thử cả cách thoát ra cho máy đã dính |
| **Khó chịu** | nút bấm không ăn, một tính năng hỏng nhưng còn cách khác | Test riêng, test của gói, nhìn một lần trên một máy |
| **Nhỏ** | sai chữ, lệch hình, thiếu biểu tượng | Test riêng nếu viết được, nhìn một lần. Sửa chữ thì đọc lại là đủ |

Đọc lại mã: mỗi lỗi sửa xong cần một người khác đọc lại **một** lần, và đọc cả đợt cùng lúc. Chỉ đọc lần hai khi lần
một thấy lỗi chặn người dùng, và chỉ đọc phần vừa sửa.

## Vòng rà toàn bộ gồm những gì

Chạy **một lần cho mỗi bản phát hành**, trên đúng tệp sẽ phát hành:

- cài mới, cả hai bản Cinnamon và Xfce;
- cập nhật từ bản liền trước và từ một bản cũ;
- tắt điện giữa chừng một lần lúc cài gói;
- đi qua những việc ai cũng làm: đăng nhập, gõ tiếng Việt, mở web, mở tệp, in, đổi giao diện, tắt máy;
- xem lại từng lỗi vừa sửa trong đợt.

## Những điều không làm nữa

- Không sửa một lỗi rồi thử lại tất cả.
- Không thử lại phần không đụng tới. Đã đạt ở bản trước mà mã không đổi thì tính là đạt.
- Không dựng ISO cho từng lỗi. Lỗi nằm trong gói thì cài thẳng gói đó vào máy đang có.
- Không cài lại máy ảo khi quay về ảnh chụp cũ là đủ (trừ vòng rà cuối: luôn cài từ ISO mới nhất).
- Không đi tìm trường hợp hiếm cho một lỗi nhỏ.
- Không để máy "chạy thêm một đêm cho chắc" khi vòng rà đã đạt.
- Không thêm việc vào một bản đã chốt danh sách. Chỉ lỗi chặn người dùng mới được chen vào.
- Không chạy cùng một bộ test ở hai nơi. GitHub chạy cả bộ cho mỗi PR rồi, ở máy chỉ chạy phần liên quan.

## Giữ mức dùng máy

- Mỗi việc một máy ảo. Cần cả hai bản thì hai máy, xong là xóa.
- Một lỗi nhỏ sửa quá một giờ chưa xong thì ghi lại chỗ đang vướng, chuyển sang đợt sau.
- Một vòng thử thứ ba cho cùng một lỗi là dấu hiệu hỏng ở cách làm: dừng, đem ra bàn với cả nhóm.
- Mô tả PR ghi rõ đã thử gì, trên mấy máy và mấy vòng.

## Khi nào thì phát hành

Phát hành khi vòng rà toàn bộ đạt và không còn lỗi chặn người dùng nào đã biết. Lỗi nhỏ còn lại
ghi vào ghi chú hoặc đợt sau, không giữ bản phát hành lại.
