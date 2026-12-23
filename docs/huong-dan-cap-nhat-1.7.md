# Khi máy chưa nhận được CaramOS mới

*[English](guide-update-1.7.md)*

Bình thường bạn không phải làm gì cả: có bản CaramOS mới là máy tự tải về rồi tự cài. Trang này dành cho những máy cần bạn giúp một tay. Mục nào cũng mở đầu bằng thứ bạn nhìn thấy trên màn hình. Bạn tìm mục giống máy mình rồi làm theo.

## Xem máy đang dùng bản nào

Mở Menu, gõ `Trung tâm cập nhật` rồi mở **Trung tâm cập nhật CaramOS**. Chờ máy kiểm tra xong rồi xem cửa sổ ghi gì:

| Bạn thấy | Bạn làm |
|---|---|
| Có bản mới và nút **Cập nhật** | Bấm **Cập nhật** là xong. |
| **CaramOS đã được cập nhật**, bản 1.7 trở lên | Máy có bản mới rồi. Nếu bạn thắc mắc về những file mình từng tự sửa hay tự xóa, xem mục 7 và mục 8. |
| **CaramOS đã được cập nhật**, nhưng vẫn là bản 1.6 hay cũ hơn | Xem mục 1. |
| **Chưa kiểm tra được bản cập nhật** | Xem mục 2. |
| Phiên bản của một phần mềm đang bị khóa | Xem mục 3. |
| Ổ đĩa sắp đầy | Xem mục 4. |
| Ổ hệ thống đang được đóng băng | Xem mục 5. |

Máy vừa bật sau nhiều ngày nghỉ thì bạn cứ dùng bình thường chừng nửa tiếng đã, nhiều khi máy tự nhận bản mới trong lúc đó.

Một phần của bản mới cài ở lần bật máy tiếp theo, trước màn hình đăng nhập. Có máy mất khoảng 10 phút, và chỉ một lần này thôi. Bạn đừng tắt máy trong lúc đó.

## 1. Máy nói đã cập nhật mà vẫn là bản 1.6 hay cũ hơn

**Bạn thấy:** Trung tâm cập nhật ghi **CaramOS đã được cập nhật**, nhưng số bản vẫn là 1.6 hay cũ hơn.

Nhiều khả năng nguồn cập nhật của CaramOS đang tắt, nên máy không biết là đã có bản mới. Nếu trong cửa sổ có nút **Bật lại nguồn cập nhật CaramOS** thì bạn chỉ cần bấm nút đó. Không có nút thì bạn bật lại như sau, chừng hai phút là xong:

1. Mở Menu, gõ `Nguồn Phần mềm` rồi mở chương trình đó. Máy hỏi mật khẩu thì bạn nhập mật khẩu vẫn dùng để đăng nhập.
2. Bấm **PPA** ở cột bên trái.
3. Tìm dòng `vietnamlinuxfamily/caram-os` rồi đánh dấu vào ô ở cột **Cho phép**.

   ![Cửa sổ Nguồn Phần mềm, trang PPA. Ô Cho phép ở dòng vietnamlinuxfamily/caram-os đang trống.](images/huong-dan-cap-nhat-1.7/nguon-phan-mem-dang-tat.png)

4. Góc dưới bên phải hiện ra nút màu xanh **Bấm vào đây để cập nhật bộ đệm APT**. Bấm nút đó, chờ đến khi nút biến mất rồi đóng cửa sổ.

   ![Cũng cửa sổ đó, ô Cho phép đã được đánh dấu và nút màu xanh hiện ở góc dưới bên phải.](images/huong-dan-cap-nhat-1.7/nguon-phan-mem-da-bat.png)

5. Mở lại **Trung tâm cập nhật CaramOS** rồi bấm **Cập nhật**.

Trên nhiều máy, ô này trông như đang trống dù nguồn vẫn bật. Bạn cứ đánh dấu, máy không bị ảnh hưởng gì. Còn nếu ô đã có dấu sẵn thì nguồn đang bật rồi, bạn xem mục 3.

Không thấy dòng `vietnamlinuxfamily/caram-os` nghĩa là nguồn đã bị gỡ khỏi máy. Bạn làm theo phần "Nguồn cập nhật bị gỡ" ở mục 2.

Làm xong mà máy vẫn nói như cũ thì có thể chưa tới lượt máy bạn, vì bản mới được gửi tới từng nhóm máy một. Bạn chờ vài ngày, hoặc xem mục 6 nếu muốn nhận sớm.

## 2. Máy chưa kiểm tra được bản cập nhật

**Bạn thấy:** Trung tâm cập nhật ghi **Chưa kiểm tra được bản cập nhật**.

Bạn xem lần lượt ba chỗ sau.

**Mạng.** Mở thử một trang web. Nếu không vào được, bạn kết nối lại mạng rồi bấm **Thử lại**.

**Nguồn cập nhật bị gỡ.** Mở **Nguồn Phần mềm** và bấm **PPA** như ở mục 1. Có dòng `vietnamlinuxfamily/caram-os` thì bạn sang phần tiếp theo. Không có dòng đó thì bạn đóng cửa sổ này lại, chép trọn dòng lệnh dưới đây, dán vào Terminal (cách mở ở mục 9) rồi nhấn Enter:

```
printf 'Types: deb\nURIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu\nSuites: noble\nComponents: main\nSigned-By: /usr/share/keyrings/caramos-archive-keyring.gpg\n' | sudo tee /etc/apt/sources.list.d/caramos-ppa.sources
```

Terminal in ra năm dòng, dòng đầu là `Types: deb`, tức là nguồn đã trở lại. Bạn mở lại Trung tâm cập nhật rồi bấm **Cập nhật**.

Bạn đừng thêm nguồn này bằng nút **Thêm** trong Nguồn Phần mềm. Nút đó tạo ra một nguồn khác với nguồn có sẵn của CaramOS. Sau này nếu máy có cả hai, hai nguồn sẽ xung khắc và máy không cập nhật được gì nữa.

**CaramOS bị khóa ở bản cũ.** Mạng và nguồn đều ổn thì bạn xem mục 3.

## 3. Có phần mềm bị khóa phiên bản

**Bạn thấy:** Trung tâm cập nhật nói phiên bản của một phần mềm đang bị khóa. Cũng có máy không nói gì, chỉ là mãi không có bản mới. Đó là khi chính chương trình cập nhật `caramos-ota` bị khóa.

Khóa phiên bản là việc có người từng làm bằng lệnh `apt-mark hold`. Nếu máy do người khác quản lý, bạn hỏi người đó trước khi mở khóa.

1. Mở Terminal (cách mở ở mục 9), chạy lệnh này để xem những gì đang bị khóa:

   ```
   apt-mark showhold
   ```

   Không hiện gì nghĩa là không có gì bị khóa.

2. Nếu trong danh sách có `caramos-ota`, bạn mở khóa:

   ```
   sudo apt-mark unhold caramos-ota
   ```

   Tên nào được Trung tâm cập nhật nhắc tới thì bạn mở khóa y như vậy, chỉ thay `caramos-ota` bằng tên đó. Những tên khác bạn cứ để khóa, CaramOS vẫn lên bản mới được.

3. Mở lại **Trung tâm cập nhật CaramOS** rồi bấm **Cập nhật**.

Từ bản 1.7, CaramOS gồm nhiều gói có tên bắt đầu bằng `caramos-`. Bạn khóa gói nào thì gói đó đứng yên ở bản cũ cho tới khi bạn mở khóa.

## 4. Ổ đĩa sắp đầy

**Bạn thấy:** Trung tâm cập nhật nói ổ đĩa sắp đầy, nên bản cập nhật chưa cài được.

Bạn dọn thư mục **Tải về** trước rồi đổ **Thùng rác**, vì file còn trong Thùng rác thì vẫn chiếm chỗ. Muốn biết thư mục nào nặng nhất, bạn mở Menu, gõ `Bộ phân tích đĩa`.

Dọn xong, bạn bấm **Cập nhật**. Bạn không bấm cũng được: mỗi ngày máy kiểm tra một lần, đủ chỗ là tự cài.

Nếu cửa sổ nhắc tới `/boot` thì đó là một phần riêng của ổ đĩa, dành cho việc khởi động. Bạn đừng tự xóa gì trong đó, vì xóa nhầm một file là máy không khởi động được. Bạn bấm **Nhờ giúp đỡ** để bọn mình xem cùng bạn.

## 5. Phòng máy đóng băng ổ hệ thống

**Bạn thấy:** Trung tâm cập nhật nói ổ hệ thống đang được đóng băng nên máy không tự cập nhật. Hoặc bạn đã cập nhật xong, nhưng khởi động lại thì máy quay về bản cũ.

Đóng băng nghĩa là mỗi lần khởi động lại, máy trở về đúng như lúc bật đóng băng, nên bản mới cài vào cũng mất theo. Bạn làm thử trên một máy trước:

1. Tắt đóng băng. Nếu phòng dùng CaramOS Doanh nghiệp, bạn mở máy quản lý, vào **Máy dùng chung** rồi tắt **Đóng băng máy**. Nếu phòng đóng băng bằng cách khác, bạn tắt theo đúng cách đã bật.
2. Khởi động lại máy đó.
3. Mở **Trung tâm cập nhật CaramOS**, bấm **Cập nhật**, xong thì khởi động lại lần nữa và chờ tới màn hình đăng nhập.
4. Mở lại Trung tâm cập nhật. Máy ghi **CaramOS đã được cập nhật** với bản 1.7 trở lên là được.
5. Bật lại đóng băng rồi khởi động lại.

Dùng thử vài ngày thấy ổn thì bạn làm tiếp các máy còn lại.

Phòng có nhiều máy giống nhau thì tạo ảnh đĩa mới sẽ nhanh hơn: bạn cập nhật một máy mẫu theo các bước trên, tạo ảnh đĩa từ máy đó rồi chép sang các máy khác. Nếu dùng CaramOS Doanh nghiệp, bạn mở chương trình đó trên máy mẫu và chọn **Chuẩn bị tạo ảnh đĩa…** trước khi tạo ảnh.

**Giờ bảo trì** của CaramOS Doanh nghiệp lo các bản vá bảo mật và ứng dụng, chưa chắc cài được bản CaramOS mới. Lần này bạn tắt đóng băng để cập nhật thì chắc hơn.

## 6. Bạn muốn nhận bản mới sớm

**Bạn thấy:** bọn mình đã báo có CaramOS mới, mà Trung tâm cập nhật trên máy bạn vẫn ghi **CaramOS đã được cập nhật**.

Bản mới tới một ít máy trước, chạy ổn mới tới tất cả. Nếu máy bạn chưa tới lượt mà bạn muốn dùng thử giúp bọn mình thì làm thế này:

1. Chép những file quan trọng ra chỗ khác. Máy xách tay thì cắm sạc.
2. Mở Terminal (cách mở ở mục 9) rồi chạy lần lượt hai lệnh:

   ```
   sudo apt update
   sudo apt install caramos-ota
   ```

3. Mở **Trung tâm cập nhật CaramOS** rồi bấm **Cập nhật**. Máy mời khởi động lại thì bạn khởi động lại luôn.
4. Dùng vài hôm rồi kể cho bọn mình nghe trong **Góp ý & hỗ trợ**. Máy chạy ổn bạn cũng kể nhé, bọn mình cần biết cả điều đó.

Có lúc bọn mình phải dừng một bản vì phát hiện lỗi. Khi đó máy chưa cài dù bạn đã bấm **Cập nhật**, và sẽ tự cài khi bản sửa ra.

## 7. Những thứ bạn từng tự sửa trong hệ thống

**Bạn thấy:** máy đã lên CaramOS 1.7, trong thư mục `/etc` có thêm file tên kết thúc bằng `.dpkg-dist`. Hoặc biểu tượng, con trỏ chuột, font chữ bạn từng tự thay trong thư mục hệ thống đã về như của CaramOS.

Ảnh, tài liệu và các ứng dụng bạn cài vẫn còn nguyên. Mục này chỉ nói về file hệ thống, dành cho ai từng tự sửa. Máy vẫn giữ những gì bạn đã sửa, mỗi loại một cách:

| Bạn từng sửa | Máy đang dùng | Bản kia nằm ở đâu |
|---|---|---|
| File cấu hình trong `/etc` | Bản của bạn | Bản của CaramOS nằm ngay bên cạnh, tên có thêm `.dpkg-dist` |
| File trong `/etc/dconf/db` và `/etc/skel` | Bản của bạn | Bản của CaramOS nằm trong `/var/lib/caramos/set-aside` |
| Biểu tượng, con trỏ chuột, font chữ, giao diện trong `/usr/share` | Bản của CaramOS | Bản của bạn nằm trong `/var/lib/caramos/set-aside/artwork.tar.xz` |

Bạn không phải làm gì với những file này. Muốn xem máy mình có những file nào, bạn mở Terminal (cách mở ở mục 9) rồi chạy hai lệnh:

```
sudo find /etc -name '*.dpkg-dist'
sudo ls -R /var/lib/caramos/set-aside
```

Lệnh thứ hai báo không có thư mục đó nghĩa là máy bạn không có gì phải cất. Riêng biểu tượng, con trỏ, font chữ và giao diện, nếu những file đã sửa nặng hơn 50 MB thì máy chỉ ghi lại tên từng file trong `artwork.txt`, không cất file nữa. Máy cài từ bản 1.3.3 trở về trước có thể có những file này dù bạn chưa sửa gì, vì hồi đó CaramOS dùng một bản khác của bộ biểu tượng và font chữ.

## 8. File bạn đã xóa trong `/etc` lại xuất hiện

**Bạn thấy:** một file bạn từng xóa trong `/etc` quay lại sau khi máy lên CaramOS 1.7. Chẳng hạn bạn đã xóa một chương trình tự chạy trong `/etc/xdg/autostart`, giờ chương trình đó lại chạy mỗi khi đăng nhập.

Chuyện này chỉ xảy ra một lần, vì đây là lần đầu CaramOS cài file đó bằng gói. Bạn xóa lần nữa, các bản sau sẽ không đưa file về.

File của bộ gõ tiếng Việt thì khác: bạn đã xóa thì bản mới cũng không đưa về.

## 9. Cách dùng Terminal

Terminal là cửa sổ để gõ lệnh cho máy.

- Nhấn **Ctrl+Alt+T** để mở.
- Chép lệnh ở trang này, bấm vào cửa sổ Terminal, nhấn **Ctrl+Shift+V** để dán rồi nhấn **Enter**.
- Lệnh bắt đầu bằng `sudo` sẽ hỏi mật khẩu đăng nhập của bạn. Lúc gõ mật khẩu, màn hình không hiện gì cả. Bạn cứ gõ hết rồi nhấn **Enter**.
- Máy hỏi `Bạn có muốn tiếp tục không? [C/k]` thì bạn nhấn **Enter** để đồng ý.

## 10. Làm rồi mà vẫn chưa được

Nếu Trung tâm cập nhật có nút **Nhờ giúp đỡ**, bạn bấm nút đó. Nhật ký cập nhật được gửi kèm, nên bọn mình biết máy vướng ở đâu. Không có nút thì bạn mở **Góp ý & hỗ trợ** trong Menu và kể cho bọn mình: máy đang dùng bản nào, Trung tâm cập nhật ghi gì, bạn đã làm tới bước nào. Bọn mình trả lời ngay trong đó.
