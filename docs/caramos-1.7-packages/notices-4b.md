# Giai đoạn 4b: thông báo gửi tới máy, và câu trả lời cho đội hỗ trợ

File này có ba phần:

1. thông báo gửi tới những máy vẫn ở CaramOS 1.x sau khi bản bàn giao đã tới mọi máy;
2. câu trả lời mẫu cho người hỗ trợ, mỗi mã lý do một câu;
3. ghi chú của bản 1.7.0.2, để dán vào changelog lúc đóng số.

Hai phần đầu đều dẫn về trang hướng dẫn: [tiếng Việt](../huong-dan-cap-nhat-1.7.md), [tiếng Anh](../guide-update-1.7.md). Số mục nhắc trong file này là số mục của trang đó.

## 1. Thông báo cho máy chưa nhận được bản mới

**Chưa đăng.** Thông báo này chỉ đăng ở bước 6 của việc 18 trong `plan-phase-4b.md`: bản bàn giao đã ở mức 100% đủ 7 ngày, và anh Dũng đồng ý.

Máy 1.x bị tắt nguồn cập nhật hoặc bị khóa `caramos-ota` không nhận được bản caramos-ota mới, nên không có gì trên máy nói cho người dùng biết. Kênh thông báo thì vẫn tới được, vì máy hỏi thẳng trang CaramOS, không qua PPA.

Điền trên `/quan-tri` (trang "Viết thông báo mới") như sau:

| Ô | Nội dung |
|---|---|
| Mức độ | Thông tin (`info`) |
| Tiêu đề | Máy của bạn chưa nhận được CaramOS mới |
| Nội dung | Có thể nguồn cập nhật của CaramOS đang tắt. Bạn làm theo hướng dẫn, chừng hai phút là xong. |
| Tiêu đề tiếng Anh | This computer is not getting new CaramOS versions |
| Nội dung tiếng Anh | Its CaramOS update source may be turned off. The guide takes about two minutes. |
| Bản | Cả hai bản (`all`) |
| Điều kiện | Mọi máy (`all`) |
| Phiên bản từ | để trống |
| Phiên bản đến | `1.6.99` |
| Địa chỉ | `https://caramos.vietnamlinuxfamily.net/huong-dan/cap-nhat/` (đề xuất, xem bên dưới) |
| Nhãn nút | Xem hướng dẫn |
| Nhãn nút tiếng Anh | Open the guide |
| Bắt đầu, Kết thúc | xem bên dưới |

Khối dưới đây là thông báo đó ở dạng máy nhận được. `tools/qa/tests/test_update_guide.py` đọc khối này bằng chính code của caramos-ota (`notices.parse_notice`), nên sửa câu chữ thì sửa cả bảng lẫn khối. Số `id` do máy chủ đặt khi đăng.

```json
{
  "id": 1,
  "level": "info",
  "title": {
    "vi": "Máy của bạn chưa nhận được CaramOS mới",
    "en": "This computer is not getting new CaramOS versions"
  },
  "body": {
    "vi": "Có thể nguồn cập nhật của CaramOS đang tắt. Bạn làm theo hướng dẫn, chừng hai phút là xong.",
    "en": "Its CaramOS update source may be turned off. The guide takes about two minutes."
  },
  "editions": "all",
  "min_version": "",
  "max_version": "1.6.99",
  "condition": "all",
  "link": {
    "url": "https://caramos.vietnamlinuxfamily.net/huong-dan/cap-nhat/",
    "label": {
      "vi": "Xem hướng dẫn",
      "en": "Open the guide"
    }
  },
  "starts_at": "",
  "ends_at": ""
}
```

Trước khi đăng:

- **Trang hướng dẫn phải mở được trước.** Trang nằm ở repo của landing. Địa chỉ trên là đề xuất. Landing chọn địa chỉ khác thì sửa ở cả bảng và khối JSON. Máy chỉ nhận link `https` thuộc `vietnamlinuxfamily.net`, link khác thì máy bỏ qua cả thông báo.
- **Một link cho cả hai thứ tiếng.** Thông báo chỉ có một địa chỉ, nên đầu trang hướng dẫn phải có nút đổi sang tiếng Anh dễ thấy.
- **Bốn hình** trong `docs/images/huong-dan-cap-nhat-1.7/` đi cùng hai trang.
- **Đặt ngày kết thúc: bốn tuần sau khi đăng.** Khối JSON để trống vì chưa biết ngày đăng. Máy nhớ thông báo đã xem trong thư mục cá nhân. Máy đóng băng ổ hệ thống và USB chạy thử quên mất điều đó khi tắt, nên lần nào bật lên cũng hiện lại. Các bản 1.x đang dùng không sửa được chỗ này.

Ai sẽ thấy thông báo:

- Máy 1.x từ bản có kênh thông báo trở đi (caramos-ota 1.5.2-0caramos7, tháng 11/2026). Máy cũ hơn không thấy.
- Cả máy vừa bật lại sau nhiều ngày nghỉ, dù nguồn vẫn bật và máy sắp tự cập nhật. Trang hướng dẫn vì vậy nói ngay từ đầu là cứ để máy chạy nửa tiếng đã.
- Máy đã lên 1.7.0 trở đi không thấy, kể cả khi thông báo còn hạn.

## 2. Câu trả lời cho đội hỗ trợ

### Tìm mã lý do của máy

Nhờ người dùng mở Terminal, chạy lệnh này rồi gửi lại kết quả:

```
sudo caramos-ota --status
```

Mã nằm trong ngoặc, ở một trong hai dòng:

- `Next version: 1.7.0.2 waits (rollout)`: chính bản caramos-ota mới đang chờ;
- `Last automatic try: … skipped (disk), CaramOS 1.7.0.2`: lần tự cập nhật gần nhất đang chờ.

Ba trường hợp không có mã:

- **`Last automatic try: … failed` là lỗi, không phải chờ.** Đừng dùng các câu dưới đây. Nhờ người dùng bấm **Nhờ giúp đỡ** trong Trung tâm cập nhật để có nhật ký, rồi chuyển cho người làm caramos-ota.
- **Không có dòng nào nhắc tới bản mới.** Máy ở 1.6.0 hay cũ hơn chưa có mã cho nguồn bị tắt hay gói bị khóa. Máy ở 1.7.0 trở lên cũng không báo mã khi `caramos-ota` bị khóa, hoặc khi nguồn tắt từ lúc máy chưa biết có bản mới. Hướng dẫn người dùng xem mục 1, rồi mục 3.
- **Máy đóng băng ổ hệ thống.** Máy không tự tìm bản mới nên thường không có mã, và Trung tâm cập nhật vẫn ghi "CaramOS đã được cập nhật". Hỏi xem có phải phòng máy, khởi động lại là mất hết thay đổi không. Đúng vậy thì dùng câu trả lời của `overlayroot`, đừng chỉ sang mục 1.

Phần sau dấu `>` là để gửi cho người dùng. Câu tiếng Anh dành cho người dùng bản tiếng Anh.

### `rollout`: chưa tới lượt

Bản bàn giao tới 5% số máy trước, rồi 25%, rồi 100%, mỗi nấc ít nhất 3 ngày. Xem `/quan-tri` để biết đang ở mức nào. Nếu mức là 0% thì bản đó đang bị dừng: đừng mời ai nhận sớm.

> Máy bạn không bị lỗi gì cả. Bản CaramOS mới được gửi tới từng nhóm máy một và chưa tới lượt máy bạn. Tới lượt là máy tự cài, bạn cứ dùng bình thường nhé. Nếu bạn muốn nhận sớm, bạn làm theo mục 6 của trang hướng dẫn.
>
> **English.** Nothing is wrong with your computer. The new CaramOS goes out to one group of computers after another, and yours has not had its turn yet. It will install by itself when it does. If you would like it sooner, section 6 of the guide shows how.

### `rollout-unreachable`: chưa hỏi được trang CaramOS

Máy chưa lần nào nhận được câu trả lời của trang CaramOS về bản này. Sau 14 ngày kể từ lần đầu hỏi không được, máy tự cài. Hay gặp ở trường học và công ty có tường lửa. Nhiều máy ở nhiều nơi cùng báo mã này thì khả năng cao là trang CaramOS đang hỏng, báo ngay cho người phát hành.

> Máy bạn chưa hỏi được trang CaramOS xem đã tới lượt mình chưa. Bạn mở thử caramos.vietnamlinuxfamily.net bằng trình duyệt giúp bọn mình. Nếu trang không mở được, bạn nhờ người quản lý mạng cho phép địa chỉ đó. Nếu mở được thì bạn không cần làm gì, mai máy sẽ hỏi lại. Kể cả khi không hỏi được, sau khoảng hai tuần máy cũng tự cài.
>
> **English.** Your computer has not been able to ask the CaramOS site whether its turn has come. Please open caramos.vietnamlinuxfamily.net in a browser. If the page does not load, ask whoever runs your network to allow that address. If it does load, there is nothing to do: the computer asks again tomorrow. Even without an answer it goes ahead after about two weeks.

### `not-published`: bản mới chưa sẵn sàng để tải

Caramos-ota đã tới máy, còn các gói của bản đó thì chưa có đủ trên PPA. Vài giờ đầu sau khi phát hành thì bình thường. Hôm sau vẫn còn, hoặc nhiều máy cùng báo, thì báo cho người phát hành.

> Bản mới vừa ra nên vài phần còn đang được đưa lên máy chủ. Bạn không cần làm gì, máy sẽ thử lại vào ngày mai. Nếu hai ngày nữa vẫn vậy, bạn nhắn lại để bọn mình xem nhé.
>
> **English.** This version has only just come out, and some of its parts are still on their way to the server. There is nothing for you to do; your computer tries again tomorrow. If it still says this in two days, please write to us again.

### `not-downloaded`: chưa tải xong bản mới

Máy chỉ cài khi đã tải đủ, để lúc cài không cần mạng. Hay gặp ở máy chỉ bật một lát mỗi ngày hoặc mạng chậm.

> Máy bạn chưa tải xong bản mới. Lần tới bật máy, bạn để máy chạy và có mạng chừng một tiếng. Phần đã tải không mất, máy sẽ tải tiếp. Tải đủ thì lần khởi động sau máy tự cài.
>
> **English.** Your computer has not finished downloading the new version. Next time, please leave it on and connected for about an hour. It continues from where it stopped, and the update installs the next time the computer starts.

### `ppa-disabled`: nguồn cập nhật đang tắt

Nguồn PPA của CaramOS bị tắt hoặc bị gỡ. Đừng nhờ người dùng thêm PPA bằng nút **Thêm** của Nguồn Phần mềm hay bằng `add-apt-repository`. Hai cách này tạo ra một nguồn thứ hai dùng khóa khác, và khi máy có cả hai thì apt từ chối mọi lần cập nhật (`Conflicting values set for option Signed-By`). Mục 2 có lệnh ghi lại đúng nguồn của CaramOS.

> Nguồn cập nhật của CaramOS đang tắt trên máy bạn, nên máy không nhận được bản mới. Bạn mở Trung tâm cập nhật CaramOS và bấm Bật lại nguồn cập nhật CaramOS là được. Không thấy nút đó thì bạn làm theo mục 1 của trang hướng dẫn, chừng hai phút là xong.
>
> **English.** The CaramOS update source is turned off on your computer, so new versions cannot reach it. Open CaramOS Update Center and click Turn the CaramOS update source on. If you do not see that button, follow section 1 of the guide; it takes about two minutes.

### `held`: có gói bị khóa phiên bản

Một gói mà bản mới cần cài hoặc nâng đang bị `apt-mark hold`. Hay gặp nhất là `xfce4-whiskermenu-plugin` trên bản Xfce. Trung tâm cập nhật nêu tên gói. Chỉ mở khóa đúng gói đó, các gói khác bị khóa không cản bản mới. Đừng nhờ người dùng chạy `apt install` cho gói đang khóa rồi trả lời đồng ý: cách đó bỏ qua khóa mà người dùng không hay biết.

> Một phần mềm trên máy bạn đang bị khóa ở bản cũ, nên bản cập nhật chưa cài được. Trung tâm cập nhật ghi tên phần mềm đó, kèm dòng lệnh để mở khóa. Bạn chép dòng lệnh, dán vào Terminal rồi nhấn Enter. Nếu máy do người khác quản lý thì bạn hỏi người đó trước nhé, có thể họ khóa vì một lý do nào đó. Mục 3 của trang hướng dẫn chỉ từng bước.
>
> **English.** One program on your computer is locked to its old version, and that keeps the update from installing. The Update Center shows its name and the command that unlocks it: copy the command, paste it into a terminal and press Enter. If somebody else manages this computer, please ask them first, as they may have had a reason. Section 3 of the guide goes through it step by step.

### `overlayroot`: ổ hệ thống đang đóng băng

Mọi thay đổi trên máy mất khi khởi động lại, nên máy không tự cập nhật. Thường là phòng máy. Hỏi xem phòng có dùng CaramOS Doanh nghiệp không. Giờ bảo trì ở đó chưa chắc cài được bản CaramOS mới.

> Ổ hệ thống của máy đang được đóng băng, nên cài gì vào thì khởi động lại cũng mất. Muốn lên bản mới, bạn tắt đóng băng, khởi động lại, cập nhật, khởi động lại lần nữa rồi bật lại đóng băng. Bạn làm thử một máy trước nhé. Mục 5 của trang hướng dẫn chỉ từng bước, có cả cách dùng ảnh đĩa khi phòng có nhiều máy giống nhau.
>
> **English.** The system drive of this computer is frozen, so anything you install is gone after a restart. To update, turn freezing off, restart, update, restart once more and turn freezing back on. Please try it on one computer first. Section 5 of the guide has the steps, and a quicker way with a disk image for a room of identical computers.

### `disk`: ổ đĩa sắp đầy

Trung tâm cập nhật nói cần thêm bao nhiêu MB. Nếu cửa sổ nhắc tới `/boot` thì người dùng không tự dọn: xin nhật ký qua nút **Nhờ giúp đỡ** rồi xem cùng họ.

> Ổ đĩa của máy sắp đầy nên bản mới chưa cài được. Bạn xóa bớt file trong thư mục Tải về rồi đổ Thùng rác giúp bọn mình, đủ chỗ là máy tự cài ở lần kiểm tra sau. Nếu Trung tâm cập nhật nhắc tới /boot thì bạn đừng xóa gì ở đó, bạn bấm Nhờ giúp đỡ để bọn mình xem cùng bạn.
>
> **English.** The disk is almost full, so the new version cannot be installed yet. Please clear out your Downloads folder and empty the Trash. Once there is enough room, the update installs after the next check. If the Update Center mentions /boot, do not delete anything there; click Ask for help and we will look at it with you.

### `boot-fat`: phân vùng khởi động có định dạng FAT

Có người gắn phân vùng EFI vào `/boot`. dpkg không thay được file nào ở đó, nên máy không chuyển sang bản mới và cũng chưa đổi gì. Máy vẫn dùng bình thường ở bản đang có. Đừng nhờ người dùng tự sửa phân vùng hay `/etc/fstab`: sai một bước là máy không khởi động được. Xin nhật ký qua nút **Nhờ giúp đỡ** rồi xem cùng họ.

> Phân vùng khởi động (/boot) của máy bạn có định dạng FAT nên bản mới chưa cài được. Máy chưa bị thay đổi gì, bạn cứ dùng bình thường. Bạn đừng xóa hay sửa gì trong /boot nhé, bạn bấm Nhờ giúp đỡ để bọn mình xem cùng bạn.
>
> **English.** The boot partition (/boot) of your computer is formatted as FAT, and the new version cannot be installed there. Nothing on your computer has changed and you can go on using it. Please do not delete or change anything in /boot; click Ask for help and we will look at it with you.

### `half-installed`: máy còn phần mềm khác cài dở

Thường do mất điện giữa lúc cập nhật hệ thống. Khi đó apt không cài thêm được gì, kể cả bản mới của CaramOS (mã này có từ 1.7.0.2). Lần cập nhật hệ thống chạy ngầm sau đó thường tự sửa. Ba ngày vẫn còn, hoặc người dùng đã tắt cập nhật hệ thống chạy ngầm, thì Trung tâm cập nhật hiện nút **Nhờ giúp đỡ**. Không tiện gửi qua nút đó thì nhờ người dùng chạy `sudo apt --fix-broken install`. Dặn họ đọc kỹ danh sách, thấy apt đòi gỡ phần mềm nào thì trả lời không rồi gửi lại cả đoạn chữ đó.

> Trên máy bạn còn một phần mềm cài dở, hay gặp khi máy mất điện giữa lúc cập nhật. Bạn cứ cắm sạc, để máy chạy và có mạng chừng một tiếng, thường máy tự sửa rồi cài bản mới sau. Hai ngày nữa vẫn vậy thì bạn nhắn lại để bọn mình xem cùng nhé.
>
> **English.** One program on your computer is only partly installed, which often happens when the power goes out during an update. Please leave the computer on, plugged in and connected for about an hour: it usually repairs this by itself and installs the new version afterwards. If nothing has changed in two days, write to us again and we will look at it with you.

### `apt-busy`: một chương trình khác đang cài phần mềm

Máy thử lại sau 15 phút, tối đa 4 lần, rồi đợi tới hôm sau. Mã này kéo dài nhiều ngày thì có một chương trình cài đặt bị treo: nhờ người dùng khởi động lại máy, vẫn vậy thì xin nhật ký.

> Lúc máy định cập nhật thì một chương trình khác đang cài phần mềm, chẳng hạn App Center. Máy sẽ tự thử lại. Nếu mai vẫn vậy, bạn khởi động lại máy một lần rồi để máy chạy bình thường nhé.
>
> **English.** Another program, such as the App Center, was installing software when the update wanted to start. Your computer tries again by itself. If it still says this tomorrow, restart the computer once and carry on as usual.

### `ota-busy`: một lượt cập nhật khác đang chạy

Một lượt caramos-ota khác đang chạy, do người dùng mở hoặc do máy tự chạy. Máy cũng thử lại như `apt-busy`.

> Trên máy đang có một lượt cập nhật khác chạy, nên lượt này nhường. Bạn chờ lượt kia xong, đừng tắt máy giữa chừng nhé. Nếu vài tiếng nữa vẫn vậy, bạn khởi động lại máy rồi mở Trung tâm cập nhật CaramOS để kiểm tra lại.
>
> **English.** Another CaramOS update was already running, so this one stepped aside. Let the other one finish and please do not turn the computer off meanwhile. If nothing has changed after a few hours, restart the computer and check again in CaramOS Update Center.

## 3. Ghi chú của bản 1.7.0.2

Bước 3 của [release-process.md](../release-process.md) đặt ghi chú vào mục mới ở đầu `packages/caramos-ota/debian/changelog`. Mục đó chỉ có sau `prepare-release VERSION=1.7.0.2`, nên khối dưới đây chờ sẵn: thay dòng "Run all pending timestamp migrations…" của mục mới bằng cả khối, rồi chạy `release-history` và `check-release`. Người dùng gần như không thấy gì khác ở bản này, và ghi chú nói thẳng như vậy.

Máy 1.x còn đọc thêm mấy câu của chính bước bàn giao, trong `manifest.json` của migration.

```
  * CaramOS 1.7.0.2: a computer that runs 1.x moves to the CaramOS packages
    that 1.7.0 brought: downloaded by the daily check, installed at the next
    start or by a click on Update. It goes out in stages. New migration
    20270105100000_hand_over_to_packages (HANDOVER_RELEASE 1.7.0.2).
  * The move waits, and says why, while the drive is short of room, another
    package is half installed or the PPA is off; the Update Center names the
    room that is missing, also when the drive is full to the end.
  * A drive that was full to the end costs nobody CaramOS's look or Vietnamese
    typing any more: CaramOS Looks makes its applet copies again only with
    room, and an empty profile of Fcitx counts as a missing one.
  * One software source that answers with an error no longer stops a computer
    older than 1.0.18 for good.
  * A style sheet that CaramOS 1.x wrote is not set aside as a person's work.
  * caramos-settings-common: Linux Mint's upgrade tool to Mint 27 stays shut.
  * Release notes (vi): CaramOS đổi cách cập nhật, màn hình vẫn như cũ
    - Bản này gần như không có gì mới để nhìn thấy. Giao diện, bộ gõ và những
      gì bạn đã tự chỉnh vẫn giữ nguyên.
    - Máy dùng CaramOS từ trước 1.7.0 nay chuyển sang cách cập nhật mới, giống
      máy cài mới từ 1.7.0. Máy tải sẵn, rồi thường làm nốt ở lần mở máy sau.
      Lần đó màn hình đăng nhập lên chậm hơn mọi khi, bạn cứ để máy chạy, đừng
      tắt ngang.
    - Các máy chuyển dần theo từng đợt, không cùng một ngày. Máy chưa tới lượt
      vẫn dùng bình thường, bạn không phải làm gì.
    - Máy cài mới từ 1.7.0 đã dùng cách này rồi, nên bản này chỉ sửa vài lỗi
      nhỏ.
    - Ổ đĩa không đủ chỗ để cập nhật thì Trung tâm cập nhật nói rõ cần xóa bớt
      khoảng bao nhiêu MB. Lỡ để ổ đầy hẳn thì giao diện và gõ tiếng Việt cũng
      không còn mất theo.
    - Đổi mật khẩu mà chọn hiện mật khẩu, hay bấm con mắt ở màn hình khóa, thì
      bộ gõ không còn tự bỏ dấu vào mật khẩu. Trước đây có người vì vậy mà
      không đăng nhập được.
    - Mật khẩu của bạn đang có chữ tiếng Việt, như "đương"? Bạn đổi sang mật
      khẩu không dấu trước khi khóa màn hình nhé. Tắt bộ gõ, mở Terminal, gõ
      passwd rồi nhấn Enter. Bật bộ gõ để gõ mật khẩu cũ, xong tắt đi rồi mới
      gõ mật khẩu mới hai lần.
    - Linux Mint có công cụ riêng để lên Mint 27. Chạy công cụ đó trên CaramOS
      thì máy mất bộ gõ Lotus và nhiều phần của CaramOS, nên từ bản này nó bị
      khóa.
  * Release notes (en): A new way to update, the same desktop
    - There is almost nothing new to see. Your desktop, Vietnamese typing and
      everything you changed yourself stay as they are.
    - If you had CaramOS before 1.7.0, your computer now moves to the way of
      updating that new installs of 1.7.0 already use. It downloads what it
      needs and usually finishes at the next start. The login screen takes
      longer that one time: let it run and do not switch the computer off.
    - Computers move in stages, not all on one day. Until yours has its turn it
      works as before, and there is nothing for you to do.
    - A computer installed from 1.7.0 works this way already and only gets a
      few small fixes.
    - When the drive is too full for an update, the Update Center says about
      how many MB to free. A drive that did fill up no longer costs you your
      desktop look or Vietnamese typing.
    - Vietnamese typing no longer changes a password while it is shown, neither
      when you set a new one nor on the lock screen. That could leave people
      unable to log in.
    - Does your password contain Vietnamese letters, such as "đương"? Change
      it before you lock the screen. Turn Vietnamese typing off, open a
      terminal, type passwd and press Enter. Turn typing on for the old
      password, then off again for the new one, which it asks for twice.
    - Linux Mint has its own tool for moving to Mint 27. On CaramOS it would
      remove the Lotus input method and many other parts, so it is now locked.
```

Mục mới của `packages/caramos-desktop/debian/changelog` cũng do `prepare-release` tạo ra. Các dòng cho mục đó:

```
  * Cinnamon: a new password typed in Account details with "Show password"
    ticked is set as typed; Vietnamese typing no longer changes it, which
    could leave a person unable to log in.
  * Cinnamon: the lock screen takes the password as typed also while its eye
    shows it.
  * Cinnamon: an account whose bar still has the height of CaramOS 1.0.12
    gets the height that the islands need.
  * The desktop packages recommend fcitx5-frontend-gtk2 instead of depending
    on it: computers from the oldest ISOs get them at the handover too.
```
