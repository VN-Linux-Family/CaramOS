# Khi máy chưa nhận được CaramOS mới

*[English](guide-update-1.7.md)*

Bình thường bạn không phải làm gì cả: có bản CaramOS mới là máy tự tải về rồi tự cài. Trang này dành cho những máy cần bạn giúp một tay. Mục nào cũng mở đầu bằng thứ bạn nhìn thấy trên màn hình. Bạn tìm mục giống máy mình rồi làm theo.

## Xem máy đang dùng bản nào

Mở Menu, gõ `Trung tâm cập nhật` rồi mở **Trung tâm cập nhật CaramOS**. Chờ máy kiểm tra xong rồi xem cửa sổ ghi gì:

| Bạn thấy | Bạn làm |
|---|---|
| Có bản mới và nút **Cập nhật** | Bấm **Cập nhật** là xong. |
| **CaramOS đã được cập nhật**, bản 1.7 trở lên | Máy có bản mới rồi. Nếu bạn thắc mắc về những file mình từng tự sửa hay tự xóa, xem mục 7 và mục 8. |
| **CaramOS đã được cập nhật**, nhưng vẫn là bản 1.6 hay cũ hơn | Xem mục 1. Máy trong phòng máy mà cứ khởi động lại là mất hết thay đổi thì xem mục 5. |
| Nguồn cập nhật của CaramOS đang tắt | Bấm **Bật lại nguồn cập nhật CaramOS**. Không có nút đó thì xem mục 1. |
| **Chưa kiểm tra được bản cập nhật** | Xem mục 2. |
| Phiên bản của một phần mềm đang bị khóa | Xem mục 3. |
| Ổ đĩa sắp đầy | Xem mục 4. |
| Ổ hệ thống đang được đóng băng | Xem mục 5. |

Máy vừa bật sau nhiều ngày nghỉ thì bạn cứ dùng bình thường chừng nửa tiếng đã, nhiều khi máy tự nhận bản mới trong lúc đó.

Một phần của bản mới cài ở lần bật máy tiếp theo, trước màn hình đăng nhập. Có máy mất khoảng 10 phút, và chỉ một lần này thôi. Bạn đừng tắt máy trong lúc đó.

## 1. Máy nói đã cập nhật mà vẫn là bản 1.6 hay cũ hơn

**Bạn thấy:** Trung tâm cập nhật ghi **CaramOS đã được cập nhật**, nhưng số bản vẫn là 1.6 hay cũ hơn.

Máy trong phòng máy mà cứ khởi động lại là mất hết thay đổi thì bạn sang thẳng mục 5. Làm theo mục này trên máy đó thì khởi động lại cũng mất.

**Máy đang ở bản 1.5.0 trở về trước:** cửa sổ của những bản này chưa biết đi hỏi bản mới, nên lúc nào cũng nói **CaramOS đã được cập nhật**. Bạn cứ bật máy, nối mạng và dùng bình thường, trong khoảng một ngày máy sẽ tự lên bản mới. Đã vài ngày mà vẫn vậy, hay bạn muốn có ngay, thì chép trọn dòng lệnh này, dán vào Terminal (cách mở ở mục 9) rồi nhấn Enter:

```
sudo apt-get update; sudo apt-get install -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold caramos-ota && sudo caramos-ota --upgrade --yes
```

Máy chạy vài phút. Terminal hiện lại dòng chờ lệnh là xong, bạn khởi động lại máy. Từ lần này, máy tự cập nhật như mọi máy khác.

Với các máy khác, nhiều khả năng nguồn cập nhật của CaramOS đang tắt, nên máy không biết là đã có bản mới. Nếu trong cửa sổ có nút **Bật lại nguồn cập nhật CaramOS** thì bạn chỉ cần bấm nút đó. Máy hỏi mật khẩu quản trị, rồi báo kết quả ngay trong cửa sổ:

| Bạn thấy | Bạn làm |
|---|---|
| **Đã bật lại nguồn cập nhật CaramOS. Máy đang tìm bản mới, bạn cứ đóng cửa sổ này nhé.** | Xong rồi, bạn đóng cửa sổ được. |
| **Đã bật lại nguồn cập nhật CaramOS. Máy sẽ tự tìm bản mới trong lần kiểm tra hằng ngày tới.** | Xong rồi, bạn không cần làm gì thêm. |
| **Chưa có mật khẩu quản trị nên nguồn cập nhật vẫn tắt. Bạn bấm nút để nhập lại nhé.** | Bấm lại nút rồi nhập mật khẩu của một tài khoản quản trị. |
| **Không mở được ô nhập mật khẩu. Bạn đăng xuất rồi đăng nhập lại, sau đó bấm nút này lần nữa.** | Bạn làm theo đúng câu đó. |
| **Máy chưa bật lại được nguồn cập nhật. Bạn bấm Nhờ giúp đỡ để bọn mình hỗ trợ nhé.** | Bấm **Nhờ giúp đỡ**, hoặc tự bật bằng tay theo các bước dưới đây. |
| **Máy chưa bật lại được nguồn cập nhật. Bạn thử lại sau nhé.** | Thử lại sau, hoặc tự bật bằng tay theo các bước dưới đây. |

Không có nút thì bạn bật lại như sau, chừng hai phút là xong:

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
printf 'Types: deb\nURIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu\nSuites: noble\nComponents: main\nSigned-By: /usr/share/keyrings/caramos-archive-keyring.gpg\nEnabled: yes\n' | sudo tee /etc/apt/sources.list.d/caramos-ppa.sources
```

Terminal in ra năm dòng, dòng đầu là `Types: deb`, tức là nguồn đã trở lại. Bạn mở lại Trung tâm cập nhật rồi bấm **Cập nhật**.

Bạn đừng thêm nguồn này bằng nút **Thêm** trong Nguồn Phần mềm. Nút đó tạo ra một nguồn khác với nguồn có sẵn của CaramOS. Sau này nếu máy có cả hai, hai nguồn sẽ xung khắc và máy không cập nhật được gì nữa.

Lỡ bấm **Thêm** rồi thì bạn chạy thêm lệnh này để gỡ nguồn thừa. Nguồn có sẵn của CaramOS vẫn còn nguyên:

```
sudo rm -f /etc/apt/sources.list.d/vietnamlinuxfamily-caram-os-noble.list
```

**CaramOS bị khóa ở bản cũ.** Mạng và nguồn đều ổn thì bạn xem mục 3.

## 3. Có phần mềm bị khóa phiên bản

**Bạn thấy:** Trung tâm cập nhật nói phiên bản của một phần mềm đang bị khóa. Khi chính chương trình cập nhật `caramos-ota` bị khóa, máy chỉ ghi **Chưa kiểm tra được bản cập nhật**, và nếu bạn không mở cửa sổ này thì không thấy gì cả.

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

**Bạn thấy:** Trung tâm cập nhật ghi **CaramOS đã được cập nhật** mà vẫn là bản 1.6 hay cũ hơn, hoặc nói ổ hệ thống đang được đóng băng. Cũng có khi bạn đã cập nhật xong, nhưng khởi động lại thì máy quay về bản cũ.

Đóng băng nghĩa là mỗi lần khởi động lại, máy trở về đúng như lúc bật đóng băng, nên bản mới cài vào cũng mất theo. Máy đóng băng cũng không tự tìm bản mới, vì vậy mới ghi là đã cập nhật. Bạn làm thử trên một máy trước:

1. Tắt đóng băng cho máy đó. Phòng đóng băng bằng cách nào thì bạn tắt theo cách đó. Nếu phòng dùng CaramOS Doanh nghiệp:
   - Bật máy cần cập nhật lên. Trên máy quản lý, mở trang **Máy dùng chung**.
   - Ở ô **Áp dụng cho**, chọn **Một máy…** rồi chọn đúng máy đó. Nếu để nguyên phòng ban hay cả công ty thì cả phòng sẽ hết đóng băng.
   - Chọn **Riêng cho máy …**, tắt **Đóng băng máy** rồi bấm **Lưu và gửi**. Chưa bấm nút này thì máy kia chưa nhận được gì.
   - Chờ chừng một phút.
2. Khởi động lại máy đó.
3. Mở **Trung tâm cập nhật CaramOS**, bấm **Cập nhật**, xong thì khởi động lại lần nữa và chờ tới màn hình đăng nhập.
4. Đăng nhập một lần bằng tài khoản học sinh, để máy làm nốt phần việc của tài khoản đó. Sau đó mở lại Trung tâm cập nhật: máy ghi **CaramOS đã được cập nhật** với bản 1.7 trở lên là được.
5. Bật lại đóng băng. Với CaramOS Doanh nghiệp, bạn vẫn chọn máy đó ở trang **Máy dùng chung**, chọn lại **Dùng thiết lập chung** rồi bấm **Lưu và gửi**. Máy nào từ trước đã có thiết lập riêng thì bạn bật lại **Đóng băng máy** thay vì chọn thiết lập chung. Chờ một hai phút rồi khởi động lại máy.

Dùng thử vài ngày thấy ổn thì bạn làm tiếp các máy còn lại. Với CaramOS Doanh nghiệp, bạn tắt được cả phòng một lượt: bật hết các máy lên, ở ô **Áp dụng cho** chọn nơi đã bật đóng băng cho phòng (thường là phòng ban của phòng máy), tắt **Đóng băng máy** rồi bấm **Lưu và gửi**. Sau đó bạn làm bước 2 đến bước 4 trên từng máy. Xong cả phòng thì bật lại **Đóng băng máy** ở đúng chỗ đó, bấm **Lưu và gửi**, chờ một hai phút rồi khởi động lại các máy.

### Phòng có nhiều máy giống nhau

Chép ổ đĩa của một máy mẫu sang các máy khác sẽ nhanh hơn. Bạn làm bước 1 đến bước 4 trên máy mẫu và để nguyên như vậy, chưa bật lại đóng băng, rồi mới tạo ảnh đĩa. Chép xong thì bạn bật đóng băng trên các máy.

Phòng dùng CaramOS Doanh nghiệp thì trước khi chép cần thêm mấy việc, để máy quản lý nhận ra từng máy:

1. Trên máy quản lý, mở trang **Thêm máy**, bấm **Tạo tệp ghép máy…** rồi chọn đúng phòng ban của phòng máy và đủ số máy. Chép tệp này sang máy mẫu. Có nó thì các máy được chép mới tự ghép với máy quản lý.
2. Trên máy mẫu, mở CaramOS Doanh nghiệp, chọn **Chuẩn bị tạo ảnh đĩa…**, chọn tệp ghép máy rồi bấm **Chuẩn bị**.
3. Bấm **Tắt máy** ngay, và đừng bật lại máy mẫu trước khi chép xong ổ đĩa. Chỉ cần bật lên một lần là nó tự ghép với máy quản lý, rồi mọi máy được chép sẽ dùng chung chỗ của nó.
4. Chép xong thì bật từng máy, trong lúc máy quản lý đang chạy. Máy tự ghép với máy quản lý và nhận lại thiết lập đóng băng của phòng. Bạn khởi động lại thêm một lần là máy đóng băng.

Muốn đọc kỹ hơn, bạn bấm **Xem hướng dẫn** ở trang **Thêm máy** và tìm phần "Phòng máy: nhân ổ đĩa cho nhiều máy".

### Đừng chờ giờ bảo trì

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

Lệnh thứ hai báo không có thư mục đó nghĩa là máy bạn không có gì phải cất. Riêng biểu tượng, con trỏ, font chữ và giao diện, nếu những file đã sửa nén lại vẫn nặng hơn 50 MB thì máy chỉ ghi lại tên từng file trong `artwork.txt`, không cất file nữa. Máy cài từ bản 1.3.3 trở về trước có thể có những file này dù bạn chưa sửa gì, vì hồi đó CaramOS dùng một bản khác của bộ biểu tượng và font chữ.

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
