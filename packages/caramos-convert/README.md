# caramos-convert

Gói biến máy đang chạy Linux Mint 22.x thành CaramOS, không cần cài lại máy. Đường cho Linux Mint 27 đã có nhưng còn đóng
(mục "Linux Mint 27"). Người dùng tải một file `.deb` từ trang
CaramOS rồi mở lên, hoặc gõ một dòng lệnh (mục "Một dòng lệnh trên trang"). Thiết kế: mục 4.6 của [design.md](../../docs/caramos-1.7-packages/design.md); kế hoạch và thứ tự
các việc: [plan-phase-3.md](../../docs/caramos-1.7-packages/plan-phase-3.md).

Trong test, gói đi hết đường từ lúc hỏi tới lúc máy là CaramOS, kể cả khi mất điện giữa chừng, và kể cả khi máy phải lên
Linux Mint 22.3 trước. Các lần chuyển máy ảo thật được ghi trong
[phase-3.md](../../docs/caramos-1.7-packages/qa-runs/phase-3.md).

## Máy nào chuyển được

`support/support.sh` trả lời, và chỉ một nơi này trả lời. Lúc dựng gói, file được chép vào `preinst`; chương trình
chuyển đổi đọc chính file đó ở `/usr/lib/caramos-convert/support.sh`, và hỏi luôn ở đó máy đang là Mint bản nào
(`caramos_convert_release`).

| Máy | Mã | Kết quả |
| --- | --- | --- |
| Linux Mint 22, 22.1, 22.2, 22.3, bản Cinnamon hoặc Xfce | `ok` | cài được |
| Đang chuyển dở (có `/var/lib/caramos/converting`) | `ok -` | luôn được làm tiếp, máy là Cinnamon hay Xfce thì xem trong file đó |
| Không phải amd64 | `arch` | từ chối |
| Đã là CaramOS từ gói 1.7, kể cả mới cài một phần | `caramos` | từ chối |
| Có `caramos-ota`: CaramOS 1.x, hoặc Mint đã chạy `install-caramos-ota.sh` | `caramos-ota` | từ chối, chỉ sang Trung tâm cập nhật |
| Không phải Linux Mint | `not-mint` | từ chối |
| LMDE (file thông tin ghi "Cinnamon", nhưng không có bản Ubuntu bên dưới) | `lmde` | từ chối |
| Mint 19, 20, 21 | `mint-old` | từ chối, chỉ cách nâng lên Mint 22 |
| Mint 27 | `mint-27` | từ chối cho tới khi CaramOS 2.0 ra (mục "Linux Mint 27") |
| Bản Mint khác | `mint-new` | từ chối |
| Bản MATE, bản khác | `mate`, `edition` | từ chối |

Gói từ chối trong `preinst`, trước khi giải nén, nên máy còn nguyên như cũ. Lý do được in bằng tiếng Việt và tiếng
Anh. Trình cài gói có cửa sổ thường giấu phần chữ đó, nên người đang ngồi trước máy còn thấy một thông báo.

Những gói mà `caramos-convert` cần đều có sẵn trên ISO của Linux Mint 22.3 (ISO của 22, 22.1 và 22.2 thì chưa xem). Máy
nào thiếu thì apt cài gói thiếu trước, rồi mới tới lượt từ chối, nên gói vừa cài thêm vẫn ở lại. Vì vậy chúng nằm trong
`Pre-Depends`: nằm trong `Depends` thì lúc bị từ chối chúng còn cài dở. `policykit-1` là cho Mint 20, nơi `pkexec` chưa
phải một gói riêng; thiếu tên này thì apt báo lỗi trước khi người dùng thấy lý do của CaramOS.

**Mint từng cài rồi gỡ `caramos-ota` 1.x** vẫn chuyển được. Bản 1.x ghi tên CaramOS vào `/etc/linuxmint/info` và
`/etc/os-release`, gỡ ra cũng không trả lại. Gặp máy như vậy, `support.sh` xem phiên bản của gói `base-files` để biết là
Mint bản nào, và gói `mint-info-…` nào đang có để biết là Cinnamon hay Xfce.

Khi Mint có bản 22.x mới, thêm bản đó vào `caramos_convert_answer` và `caramos_convert_release`, vào câu trả lời
`mint-new` và vào `tests/machines.py`, rồi ra bản mới của gói này.

## Linux Mint 27

Một gói lo cả hai: Mint 22 thành CaramOS 1.7, Mint 27 thành CaramOS 2. Người dùng chỉ tải một file, `support.sh` xem máy
là Mint nào, còn `series.py` ghi những gì khác nhau. Mọi thứ còn lại dùng chung: chạy thử trên bản sao trước, nhật ký, làm
tiếp sau khi mất điện, bản sao lưu Timeshift.

| | Mint 22 | Mint 27 |
| --- | --- | --- |
| Lên bản Mint khác trước | 22, 22.1, 22.2 lên 22.3 | không: chỉ đúng bản 27 (`adrien`) được nhận |
| Nguồn của CaramOS và Lotus | `apt/` (`noble`) | `apt-resolute/` (`resolute`); khóa vẫn lấy ở `apt/` |
| Thứ tự ưu tiên của apt | của máy | của máy, thêm `apt-resolute/*.pref`: Mint 27 ưu tiên kho `upstream` của mình, bản `xfdesktop4` của CaramOS sẽ không vào |
| Gói Xfce được thay | `xfce4-panel`, `xfdesktop4` | thêm `xfce4-settings`, `xfce4-helpers`, `xfce4-taskmanager` |
| Cài thêm như ISO | không | gói tiếng Việt: `language-pack-vi`, `language-pack-gnome-vi`, `hunspell-vi` |
| App Center | không cài | `finish.py` để lại dấu `/var/lib/caramos-ota/app-center-wanted`, lần kiểm tra kế tiếp của `caramos-ota` cài bản đã ký rồi xóa dấu |
| Nhân Linux, driver, ứng dụng của Mint | giữ nguyên | giữ nguyên |

Tài khoản nào đang dùng phiên Wayland thì trang xem trước nói tên (`wayland`) và chỉ cách chọn lại phiên thường: phần đổi
giao diện của CaramOS chỉ chạy trong phiên X11. Điều này không cản việc chuyển.

**Công tắc.** Trong `support/support.sh` có dòng `CARAMOS_CONVERT_MINT_27=closed`. Khi còn `closed`, máy Mint 27 bị từ chối
với mã `mint-27`, y như trước. Biến môi trường cùng tên không có tác dụng. Để thử trên máy của mình, tạo bằng root:

    /etc/caramos-convert.d/caramos-2.0-test     file rỗng: mở cho Mint 27, và không hỏi PPA chính (chưa có gì cho 26.04)
    /etc/caramos-convert.d/test-ppa.sources     PPA thử, kèm khóa ở `Signed-By`
    /etc/caramos-convert.d/test-ppa.pref        nếu cần: ưu tiên của `xfdesktop4` cho PPA thử, vì file có sẵn chỉ nói tới PPA chính

Thư mục và file phải của root, người khác không ghi được (0755 và 0644). Không đúng vậy thì coi như không có, kể cả file
mở cho Mint 27. Máy chuyển xong vẫn cần PPA thử trong
`/etc/apt/sources.list.d` thì mới có bản cập nhật, cho tới khi PPA chính có gói cho 26.04.

Ngày CaramOS 2.0 ra:

1. Đợi PPA chính có **đủ** gói cho `resolute` ở trạng thái Published: `caramos-ota`, các gói `caramos-desktop`,
   `caramos-artwork`, fcitx5, và mọi gói Xfce ở bảng trên. Thiếu gói bắt buộc thì máy người dùng bị từ chối ngay ở trang xem
   trước, chưa đổi gì. Thiếu một gói Xfce dựng lại thì máy vẫn chuyển, nhưng dùng bản của Mint cho tới lần cập nhật sau.
2. Đổi `closed` thành `open`, và sửa `test_closed_for_people` trong `tests/test_mint27.py`.
3. Thêm "27" vào phần mô tả trong `debian/control`, vào bảng ở trên, và một mục mới trong `debian/changelog` với số cao hơn
   mọi số đã phát, kể cả của nhánh 1.x.
4. Dựng file, rồi chuyển thử bằng **chính file đó** một máy Mint 27 Cinnamon, một máy Mint 27 Xfce và một máy Mint 22.3, trên
   máy không có `/etc/caramos-convert.d`: các gói phải về từ PPA chính. Sau lần kiểm tra cập nhật kế tiếp, App Center phải có.
5. Đăng file lên trang, cùng với câu mới dành cho người dùng Mint, theo [release-process.md](../../docs/release-process.md),
   mục `caramos-convert`. File này lấy thẳng bản mới nhất trên PPA, không hỏi tỷ lệ phát.

## Xem trước khi hỏi

Trước khi người dùng đồng ý, máy không đổi gì ngoài thư mục `/var/cache/caramos-convert`:

- `view.py` cho apt đọc các nguồn phần mềm của máy cùng với nguồn của CaramOS và Lotus, nhưng danh sách gói và file tải
  về đều nằm trong thư mục đó. Nó cũng nói file nguồn hay khóa nào của máy phải cất đi vì trùng với file của CaramOS. File
  còn chứa kho khác thì không cất: người dùng được chỉ đúng dòng để tự sửa.
- `offer.py` chọn gói để cài: gói `caramos-desktop-…` và những ứng dụng mà các gói của CaramOS đề nghị. Ứng dụng nào không
  cài được, hoặc sẽ làm mất chương trình khác, thì bỏ qua.
- `checks.py` tìm mọi thứ cản việc chuyển trong một lượt: gói cài dở, gói bị giữ, chương trình sẽ mất, kho không trả lời,
  ổ đĩa thiếu chỗ, pin yếu… Chỉ nói ra, không tự sửa. Riêng danh sách gói đã chiếm khoảng 320 MB, nên chỗ trống được hỏi
  trước tiên: máy sắp đầy ổ thì dừng ở đó, không tải gì về.

Mỗi lần CaramOS ra bản mới, PPA có `caramos-desktop` trước, `caramos-ota` cùng số vài tiếng sau mới có. Trong lúc đó không cài
được: gói mới đòi `caramos-ota` mới, mà kho của Launchpad chỉ giữ một bản của mỗi gói nên cũng không còn bộ cũ để lấy.
`View.not_out_yet()` so các gói với nhau để nhận ra việc này, không dựa vào lời của apt. Chương trình báo `not-out-yet`: máy chưa
đổi gì, lát nữa thử lại. Riêng khi bộ gói cũ đã tải xong thì `View.keep()` giữ danh sách của nó, và việc chuyển đi tiếp với đúng
những gói đã chạy thử.

Những điều dễ sai khi sửa phần này:

- `apt-get --assume-no` **vẫn cài thật** khi lệnh không kéo theo gói nào khác, nên dung lượng được hỏi bằng `--print-uris`.
- Khi mọi gói trong lệnh đã có sẵn, chính `--print-uris` lại ghi vào `/var/lib/apt/extended_states` của máy. Lúc đó
  `with_sizes` không hỏi nữa.
- Sau mỗi `apt-get update`, máy tự chạy thêm vài chương trình ghi ra ngoài thư mục trên: `CONFIG` trong `view.py` tắt đi.
- Chương trình mà người dùng đặt để chạy trước mỗi lần cài thì apt chạy cả khi chỉ xem trước. `LOOK` tắt chúng cho mọi
  lệnh, trừ lệnh cài thật.

## Lên Linux Mint 22.3 trước

Các gói của CaramOS được làm cho Linux Mint 22.3, nên máy đang chạy 22, 22.1 hay 22.2 phải lên 22.3 trước.
`mint_upgrade.py` làm đúng các bước nâng cấp của Mint, theo dữ liệu của chính Mint: gói `mint-upgrade-info` ghi sẵn danh
sách kho mới, gói nào phải thêm, gói nào phải gỡ. Chương trình nâng cấp của Mint thì không gọi thẳng được: nó cần cửa sổ
riêng, cần mạng giữa chừng, và bước nào lỗi thì nó lặng lẽ bỏ qua.

- Kế hoạch được lập trước khi hỏi người dùng, rồi nằm luôn trong nhật ký chuyển đổi. Đừng lập lại giữa chừng: lúc đó máy
  có thể đã tự nhận là 22.3, mà dữ liệu của Mint không có đường đi từ 22.3. Chỉ khi nhật ký hỏng, mà máy
  chưa lên 22.3 hoặc danh sách kho cũ của Mint đã được cất đi, thì mới phải lập kế hoạch mới (`again`), tính từ bản Mint
  ghi trong danh sách cũ đó. Khi đó không ai biết máy lúc đầu ra sao, nên lỗi thì kết quả là `half`, không bao giờ là
  `undone`. Chưa lập được kế hoạch mới thì cũng dừng ở `half`: gói của CaramOS không bao giờ lên máy dưới 22.3, kể cả máy
  đã tự nhận là 22.3 mà các gói khác của Mint còn cũ.
- Mọi gói, của Mint lẫn của CaramOS, đều được tải về trước thay đổi đầu tiên.
- Chỉ gỡ những gói người dùng đã được báo trước: gói trong danh sách `removals` của Mint, và phần cũ của chính những gói
  đang nâng cấp, như `libcscreensaver0` mà Cinnamon 6.6 không cho ở chung. Gói nào một chương trình khác trên máy còn cần
  thì ở lại. Kernel không đổi.
- Gói Mint thêm vào mà làm mất phần mềm khác trên máy, hoặc không cài được, thì bỏ qua và ghi vào nhật ký. Ví dụ máy có
  `tlp` thì không cài thêm `power-profiles-daemon`, vì hai gói này không ở chung được.
- Danh sách kho cũ của Mint được cất vào `/var/lib/caramos/before-caramos/apt-mint/`, và chỉ được trả lại khi chưa gói nào
  thay đổi. Sau đó thì không bao giờ: máy 22.3 mà dùng danh sách kho cũ sẽ hết nhận bản cập nhật, và apt không báo lỗi gì.
- Đang dở giữa hai bản Mint thì kết quả là `half`: nhật ký ở lại để lần sau làm tiếp. Đã lên 22.3 mà không cài được
  CaramOS thì là `upgraded-only`: máy là một máy Linux Mint 22.3 bình thường.

Khi Mint ra bản mới hơn 22.3, `mint-upgrade-info` sẽ dẫn tới bản đó, và máy 22, 22.1, 22.2 dừng ngay ở bước xem trước
(`mint-target`). Muốn chuyển tiếp được thì sửa `CODENAME`, `BEFORE`, `CINNAMON` và `NEEDED` ở đầu file. Còn khi dữ liệu
tải về cũ hơn 22.3 thì là do kho mà máy đang dùng chưa kịp cập nhật (`mint-mirror`): người dùng chọn kho khác là được.

## Cài các gói của CaramOS

Người dùng đồng ý rồi thì máy mới bắt đầu đổi. Mất điện lúc nào cũng được: bật máy lên, gọi lại đúng hàm đó là làm tiếp.

- `journal.py` ghi nhật ký chuyển đổi `/var/lib/caramos/converting`: đang ở bước nào, cài những gói nào, file nào phải
  cất đi. File này có trước thay đổi đầu tiên và chỉ mất khi mọi việc đã xong, nên chương trình khác chỉ cần xem nó có
  tồn tại không là biết máy đang chuyển dở. File hỏng thì vẫn tính là đang chuyển dở.
- `sources.py` cất các file bị trùng vào `/var/lib/caramos/before-caramos/`, và trả về đúng chỗ khi không cài được. Danh
  sách file được lập **một lần duy nhất**, lúc bắt đầu. Đừng lập lại sau khi mất điện: lúc đó file nằm ở chỗ cũ có thể đã
  là file của CaramOS.
- `accounts.py` ghi `/var/lib/caramos/accounts.json`: những tài khoản có từ trước, để lần đăng nhập tới mỗi tài khoản được
  đổi sang giao diện CaramOS. File phải có trước khi cài gói. Tên các tài khoản nằm sẵn trong nhật ký chuyển đổi từ lúc bắt
  đầu: mất điện rồi máy tự làm tiếp khi chưa có mạng thì ổ mạng chưa gắn, mà không tài khoản nào được phép sót.
- `install.py` làm cả bước này: cất file, ghi tài khoản, cài gói. Lỗi thì sửa rồi thử thêm một lần. Vẫn không được mà máy
  chưa có `caramos-ota`, `caramos-branding`, `caramos-settings-…` hay `caramos-desktop-…` nào thì kết quả là `undone`: mọi
  file đã cất được trả về chỗ cũ, giống từng byte. Có một trong các gói đó rồi thì là `half`: giữ nhật ký để lần sau làm
  tiếp. Các gói `caramos-…` khác không tính, vì một máy Mint có thể có sẵn, như App Center, hay `caramos-gtk-trim` còn lại
  sau khi gỡ CaramOS 1.6.
- **Thiếu một ứng dụng đi kèm thì máy vẫn là đã chuyển xong.** Cài cả loạt hai lần không được thì `install.py` gỡ những gói
  đang dở, cài riêng các gói CaramOS bắt buộc phải có, rồi thử từng ứng dụng một. Ứng dụng nào vẫn hỏng (`hw-probe`,
  `fastfetch`…) thì bỏ qua: tên và lý do vào `left_out` của nhật ký chuyển đổi và vào một dòng `… is left out: …` của file
  log, các lần chạy sau không thử lại nữa. Người dùng thấy tên và lệnh để tự cài ở trang cuối và trong
  `CACH-QUAY-LAI.txt`, vì máy tự làm nốt lúc khởi động thì không có trang cuối.
- **Vướng nhất thời thì không bỏ ứng dụng nào.** Chương trình khác đang cài đặt, thiếu file `.deb` đã tải, ổ đĩa đầy: kết
  quả là `half`, ứng dụng vẫn nằm trong `names`, lần sau thử lại. Những câu báo lỗi thuộc loại này nằm ở `PASSING` trong
  `install.py`, chép đúng lời của apt, dpkg và dash. Muốn sửa câu nào thì làm cho lỗi đó xảy ra thật rồi xem chúng nói gì.
  Chỉ tính lời của chính apt, dpkg và của gói bị lỗi. Script của gói mà tự gọi `apt-get` thì lần nào cũng không lấy được
  khóa, vì apt bên ngoài đang giữ: đó là lỗi của gói, không phải vướng nhất thời.
- **Chỉ gỡ gói vào máy trong lần chuyển này.** Trước khi đổi gì, `begin()` ghi hai danh sách vào bộ nhớ đệm riêng: gói đang
  có (`packages-before`) và gói sắp có thêm (`packages-to-come`, dòng cuối là `# end`). Gói bị dở mà không có trong danh
  sách thứ hai, như nhân Linux người dùng tự cài giữa hai lần thử, thì để nguyên và kết quả là `half`. Danh sách hỏng hay
  mất thì không gỡ gì cả.
- `NO_APP` trong `install.py` ghi những gói bắt buộc. Trên bản Xfce có cả `xfce4-docklike-plugin`, `xfce4-caramos-plugin` và
  `caramos-gtk-trim`: chúng chỉ nằm trong `Recommends` vì ngoài PPA không đâu có. Thêm một gói như vậy thì sửa cả ở đây,
  test sẽ nhắc.
- **Bản cập nhật sau không tự cài lại ứng dụng đã bỏ qua.** Khi nâng một gói, apt chỉ cài thêm những gì bản mới đề nghị lần
  đầu, nên đừng hứa điều đó với người dùng.
- **`undone` không có nghĩa là máy chưa đổi gì.** Gói của Ubuntu và của các kho khác đã vào máy trong lần cài đó thì ở lại:
  `dconf-cli`, `fcitx5`, Lotus, `vlc`… Tự gỡ gói đi rủi ro hơn nhiều so với để lại. File log `/var/log/caramos-convert.log`
  có một dòng `these packages came and stay` ghi tên từng gói.
- `locks.py` giữ khóa của `caramos-ota` để trung tâm cập nhật không chen vào giữa chừng, và là chỗ duy nhất gọi `dpkg`
  trực tiếp: `dpkg` không tự chờ khi chương trình khác đang cài, còn apt thì có. Chờ mười phút không được thì bước cài gói
  dừng luôn, không chờ thêm lượt nào: lúc khởi động thì chưa ai đăng nhập được.
- `cut.py` đặt tên cho từng điểm ngay trước một lần ghi. Test cho tiến trình chết ở mọi điểm, chạy lại, rồi so với máy
  không bị cắt. Trên máy thật các điểm này không làm gì. Thêm chỗ ghi mới thì thêm điểm mới.

## Chương trình chuyển đổi

`engine.py` nối các phần trên lại với nhau: xem máy, hỏi, tải, sao lưu bằng Timeshift, cài, kiểm tra. Nó luôn chạy trong
`caramos-convert.service`, không chạy trong terminal, nên đóng terminal hay rớt ssh thì việc cài vẫn đi tiếp. Cửa sổ là
một chương trình khác, chạy bằng tài khoản của người dùng. Hai bên nói chuyện qua một đường ống, mỗi dòng là một JSON
(`dialogue.py`). Cửa sổ bị đóng hay bị treo cũng không cản việc cài.

- Tải xong thì xem lại máy một lần nữa. Khác với lúc người dùng đồng ý thì hỏi lại, không tự cài.
- Từ lúc ghi nhật ký chuyển đổi tới lúc gỡ gói, chương trình giữ khóa của `caramos-ota` và không cho máy tắt, ngủ hay
  ngủ khi gập máy.
- Bị yêu cầu dừng (`stopping.py`): đang hỏi hay đang tải thì dừng ngay. Đang cài thì đợi lệnh `apt` hoặc `dpkg` đó chạy
  xong rồi mới dừng, vì ngắt `dpkg` giữa chừng sẽ làm hỏng mọi lần cài sau.
- Bấm "Thử lại" thì danh sách gói được tải lại trước, thiếu file nào tải thêm file đó. Không có mạng thì cài bằng những
  gì đã có. Tải và cài luôn dùng chung một danh sách tên gói (`install.wanted`), vì lúc cài apt không được tải thêm.

**Chạy thử trước khi làm thật** (`rehearse.py`). Tải xong, chương trình làm trọn việc chuyển trên một bản sao của chính máy
này, rồi mới tới sao lưu Timeshift và chuyển thật. Lần nào cũng vậy, không có tùy chọn nào để bỏ qua. Không đạt thì máy chưa
đổi gì, và người dùng thấy tên gói, tài khoản hoặc file gây lỗi.

- `trial.py` tạo bản sao: một lớp phủ (overlay) lên từng ổ của hệ thống và của thư mục người dùng, chạy tách riêng, không
  mạng, không thấy dịch vụ hay ổ đĩa của máy. `update-grub`, `grub-install`, `grub-probe` và `efibootmgr` trong đó là bản
  giả (`STAND_INS`), mỗi lần được gọi thì ghi một dòng vào log.
- Trong bản sao, các ổ thật chỉ đọc được, và mỗi lệnh chạy với một thư mục gốc không còn đường nào về gốc thật
  (`trial.enter`). **Đừng đổi `slave` thành `private`** trong `trial.APART`: người dùng tháo USB mà bản sao vẫn giữ thì file
  vừa chép có thể chưa ghi xong.
- Ngay trước khi chuyển thật, `engine.py` so `rehearse.state()` với lúc chạy thử bắt đầu. Có ai cài gói, thêm tài khoản hay
  sửa nguồn gói thì chạy thử lại.
- Các bước trong bản sao là các bước của chính `engine.py`, không phải bản viết riêng. Xong phần gói, `login.py` đăng nhập
  thử từng tài khoản mà bản sao với tới được, bằng chính tài khoản đó: đổi sang giao diện CaramOS, rồi trả lại giao diện Mint.
- **Tài khoản không thử được thì phải nói tên trước khi hỏi.** Thư mục riêng nằm trên ổ mạng, hay trên ổ mà bản sao không có,
  là `home-untried`; đang mã hóa hoặc chỉ mở ra khi chủ tài khoản đăng nhập là `home-unseen`. Người dùng đồng ý rồi mới
  chuyển, và lời đồng ý chỉ tính cho đúng những tên đó (`cli.offer_digest`): lúc chuyển mà có thêm tên thì hỏi lại. Không tài
  khoản nào thử được thì là `home-none`, và không bắt đầu.
- **Đừng xem thẳng một ổ mạng** (`drives.py`). Máy chủ mà tắt thì ai xem cũng bị treo trong nhân Linux, không có hạn. Ổ nào
  không phải ổ của chính máy thì để một tiến trình riêng xem, 20 giây không thấy trả lời thì bỏ tiến trình đó. Biết thư mục
  nằm trên ổ nào thì không cần chạm vào ổ: đọc bảng các ổ đang gắn và đi theo từng liên kết trên đường.
- `changes.py` đọc những gì đã bị ghi trong bản sao. Trong thư mục người dùng, chỉ những chỗ mà `convert.places()` và
  `restore.places()` của `caramos-settings-common` khai mới được đổi: thêm một bước ghi vào chỗ mới thì khai thêm ở đó. Trong hệ thống, file không
  thuộc gói nào mà bị mất hay bị ghi đè là không đạt; những file do chương trình tự ghi lại nằm ở bảng
  `WRITTEN_BY_PROGRAMS`.
- Chỉ xóa thư mục của bản sao khi không còn tiến trình nào giữ nó (`trial.clean`): lúc bản sao còn đứng, một đường dẫn trong
  đó có thể dẫn tới file thật. Mất điện giữa chừng thì lần mở sau dọn.
- Chạy thử **không** cho biết dịch vụ có khởi động được không, menu khởi động có đúng không, và màn hình sau khi đăng nhập
  trông ra sao.

**Bước cuối** (`finish.py`) kiểm tra máy đã đúng là CaramOS chưa: đủ gói, dpkg không còn gói nào dở dang, bốn file nguồn và khóa đúng như trong gói, sổ
migration đã được đánh dấu, tên hệ thống đã đổi. Chưa đủ thì nhật ký ở lại để làm tiếp. Đủ rồi thì ghi đường quay về,
xóa nhật ký, gỡ chính gói này, rồi mới báo cho người dùng. **Đừng gọi `dconf update` ở đây:** Cinnamon đang chạy sẽ thoát,
người dùng mất phiên làm việc. Đã có `/var/lib/caramos-ota/dconf-update-pending`, lần khởi động sau sẽ làm.

**Mất điện giữa chừng:** `caramos-convert-resume.service` chạy trước màn hình đăng nhập, chỉ khi còn nhật ký chuyển đổi.
Nó cài nốt bằng những gì đã tải, không cần mạng, rồi khởi động lại máy một lần. Không xong thì vẫn cho đăng nhập. Sau ba
lần không xong thì nó thôi tự làm, người dùng đăng nhập vào sẽ thấy lời nhắc có nút "Thử lại".

Những điều dễ sai khi sửa phần này:

- apt, dpkg và script của các gói chạy với `view.package_environment()`: `LC_ALL=C.UTF-8` để apt và dpkg nói tiếng Anh, vì
  chương trình đọc lời của chúng, và `LANG` lấy từ `/etc/default/locale`. Đừng bỏ `LANG`: `update-grub` lấy ngôn ngữ của menu
  khởi động từ biến đó, và menu ghi lúc chuyển là menu người dùng thấy cho tới lần `update-grub` sau.
- Chữ hiện trên màn hình khởi động (`BOOT_WORDS`) không được có dấu hỏi: Plymouth vẽ những chữ đó thành ô vuông.
- Không có Plymouth thì câu đó chỉ có console. Font console của Mint thiếu phần lớn chữ Việt, nên engine đổi sang `Vietnamese-Fixed16` trước khi in.
- Tin gửi cho cửa sổ không được quá 64 KB, cửa sổ bỏ cả tin dài hơn. "Chi tiết" vì vậy chỉ giữ 40 dòng, mỗi dòng 250 ký tự (`engine.short`).
- Lúc gỡ gói thì các file Python của gói cũng mất. Mọi module phải được `import` ngay ở đầu `engine.py`.
- Lúc đó file của dịch vụ cũng mất theo, nên `postrm` không được gọi `systemctl daemon-reload` khi dịch vụ còn chạy: systemd
  sẽ quay về giới hạn 90 giây mặc định rồi ngắt luôn lệnh `dpkg` đang gỡ gói.
- Từ lúc xóa nhật ký tới lúc gỡ xong gói, mất điện là không ai làm nốt. Việc gì có thể lâu thì làm trước khi xóa nhật ký.
- Trong hai file dịch vụ, `After=` chỉ được có ổ đĩa. Tắt máy lúc `dpkg` đang chạy thì script của gói (`bluez` chẳng hạn) gọi
  systemd nạp lại `dbus`, và lệnh đó đợi mọi dịch vụ đứng sau `sysinit.target`. Dịch vụ của mình mà cũng đứng sau thì hai bên
  đợi nhau 15 phút, rồi `dpkg` bị ngắt giữa chừng. Cần đợi gì trước khi chạy thì đợi trong `ExecStartPre`.
- `boot_guard.py` là bản sao của file cùng tên trong `caramos-ota`, chỉ khác tên dịch vụ. Sửa một bên thì sửa luôn bên kia.
- Kết quả `undone` nghĩa là các file của người dùng đã về chỗ cũ, **không** có nghĩa là máy y như trước: vài gói của Ubuntu
  và của Lotus có thể đã được cài và ở lại. Nhật ký ghi tên các gói đó.

## Cửa sổ và lệnh trong terminal

- `texts.py` giữ mọi câu chữ, tiếng Việt và tiếng Anh viết riêng. Mỗi mã lỗi có một câu; terminal không có nút nên câu ở
  đó bảo chạy lại lệnh thay vì bấm nút.
- `window.py` là cửa sổ, chạy bằng tài khoản của người đang ngồi trước máy. Nó nhận tin và gửi câu trả lời qua một ống,
  mỗi dòng một JSON. Mọi thứ nó cần được nạp trước dòng `ready`, vì lúc chuyển xong thì gói đã bị gỡ mà trang cuối vẫn
  phải hiện ra.
- `person.py` tìm người đang ngồi trước máy, hoặc người tự mở chương trình trong một phiên làm việc từ xa (xrdp), và mở
  cửa sổ trong một scope riêng của systemd, để cửa sổ còn lại khi dịch vụ kết thúc.
- `cli.py` là lệnh `caramos-convert`: hỏi trong terminal, `--check`, `--yes`, `--status`, mục trong menu (`--window`) và
  lời nhắc lúc đăng nhập (`--reminder`). Trả lời đồng ý trong terminal thì việc chuyển vẫn do dịch vụ làm, nên mất kết
  nối ssh không làm hỏng máy.
  Mã thoát: 0 đã chuyển (hay `--check` thấy chuyển được), 3 có điều phải xử lý hoặc máy không chuyển được, 4 chưa xong,
  5 đang chạy ở chỗ khác, 6 CaramOS đang ra bản mới, máy chưa đổi gì, chờ rồi thử lại. Thêm mã thì thêm vào
  `SuccessExitStatus` của cả hai dịch vụ.
- `tests/render_window.py --out THƯ_MỤC` chụp mọi trang của cửa sổ. Sửa chữ hay giao diện thì chụp lại và xem từng ảnh.

## Trong gói có gì

- `apt/`: bản sao nguồn và khóa của PPA CaramOS (từ `caramos-ota`) và của kho Lotus (từ `caramos-settings-common`),
  cài vào `/usr/share/caramos-convert/apt/`. Gói không đặt gì vào `/etc/apt`: mở gói chưa phải là đồng ý chuyển, và
  người chọn "Để sau" không được nhận gói của CaramOS qua Trình quản lý cập nhật. Đổi khóa hay địa chỉ ở hai gói kia
  thì chép lại vào đây; test báo đỏ khi hai bên lệch nhau.
- `src/caramos_convert/`: phần Python, cài vào `/usr/lib/python3/dist-packages/`.
- `src/engine`: lệnh mà hai dịch vụ chạy; `src/window`: cửa sổ; `src/caramos-convert`: lệnh cho terminal.
- `data/caramos-convert-resume.service`: được bật sẵn bằng một liên kết nằm trong gói, nên không có bước `enable`.
- `debian/postinst`: ghi lại ai đã mở gói (root thì không tính là ai), rồi khởi động dịch vụ. Dịch vụ đang chuyển dở thì để yên.
- `debian/prerm`: không cho gỡ gói khi còn file `/var/lib/caramos/converting`, vì không còn gói thì không ai làm nốt
  được. Lúc chuyển xong, chương trình xóa file đó rồi mới gỡ gói.
- `debian/postrm`: gỡ sạch (`purge`) thì xóa phần đã tải. Đường quay về (`/var/lib/caramos/before-caramos/`) và nhật ký
  `/var/log/caramos-convert.log` được giữ lại.

## Dựng và test

- `make test`: dựng gói ngay trên máy rồi chạy test. Test cài và gỡ gói trong một hệ thống giả của
  `packages/caramos-desktop/tests`, nên chỉ chạy được trong bản checkout đầy đủ và không chạy bằng root. Cần
  `debhelper`, `fakeroot`, `strace`, `gpg`, `gpg-agent`, `python3-apt`; test cửa sổ cần thêm `xvfb`, `python3-gi`,
  `gir1.2-gtk-3.0`, `adwaita-icon-theme`, `librsvg2-common` (thiếu `xvfb` thì được bỏ qua, trừ trên GitHub).
  `tests/aptrepo.py` dựng kho phần mềm nhỏ và một máy Mint giả cho apt thật chạy trên đó: địa chỉ kho là địa chỉ thật,
  nhưng apt đọc từ thư mục, không ra mạng. `tests/computer.py` là máy giả nhẹ hơn, có apt và dpkg giả biết hỏng theo ý
  mình, cho những test phải cài hàng chục lần. `tests/engines.py` thêm vào đó một người dùng giả: mỗi khi cửa sổ nhận tin
  gì thì trả lời theo kịch bản của test. `tests/data/mint-upgrade-info/` là dữ liệu thật của Mint, chép nguyên từ gói
  `mint-upgrade-info` 1.3.0. Các file test chạy bốn file một lúc (`tools/run_tests.py` của `caramos-desktop`).
- `tests/test_whole.py` chuyển cả một máy Mint giả thành CaramOS bằng apt, dpkg, `caramos-convert` và các gói
  `caramos-desktop` thật, rồi so với một máy CaramOS được cài thẳng đúng những gói đó. `make test` tự dựng các gói này
  vào `build/desktop-debs`, không đụng tới `dist/` của `caramos-desktop`; đã có sẵn thì đặt `CARAMOS_DESKTOP_DEBS` và
  `CARAMOS_OTA_DEB`. Ở đây chỉ có hai thứ là đồ thay thế
  (`tests/whole.py`):
  - `caramos-ota` có đủ file của gói thật, nhưng script cài đặt thì đơn giản hơn, vì script thật ghi thẳng vào máy đang
    chạy test (`tests/ota_standin.py`);
  - những gì ở quanh chương trình chuyển: systemd, Plymouth, Timeshift và cửa sổ.
- `tests/test_cuts.py` cắt điện giữa lúc chuyển, tắt mạng, bật máy lại, rồi đòi máy phải giống hệt máy không bị cắt điện
  và tài khoản chỉ được chuyển một lần, sau khi mọi thứ xong. Có ba chỗ cắt: trước mỗi lần chương trình ghi gì đó
  (`cut.py`), trước mỗi lệnh trong script của các gói, và ngay lúc dpkg đang đổi tên file. Mỗi lần gọi dpkg được đếm
  riêng: máy 22.1 gọi `dpkg --configure` ba lần, lần nào cũng bị cắt. `make test` chỉ cắt mỗi loại vài chỗ. `make
  test-cuts` cắt gần như mọi chỗ, ở mọi lần gọi dpkg (lúc dpkg giải nén hàng nghìn file thì lấy mẫu); `PART=1/4` chạy
  một phần tư. Một lần cắt chạy quá 15 phút thì test báo đỏ và chỉ ra nó kẹt ở đâu. GitHub chạy đủ bốn phần khi PR sửa
  thứ mà các test này đọc (`.github/workflows/convert-cuts.yml`); sửa riêng tài liệu hay file bản quyền thì không chạy.
  `tests/test_workflow.py` kiểm rằng file nào các test đọc cũng nằm trong danh sách đó. Thêm một chỗ ghi trong code thì
  thêm tên của nó vào `cut.POINTS`; tên nào không được cắt lần nào thì test báo đỏ.
- Test cần tạo bản sao thật thì phải có quyền root và chỉ chạy khi đặt `CARAMOS_CONVERT_TRIAL=1`: `RealTests` trong
  `tests/test_trial.py`, và `tests/test_trial_whole.py` chạy thử trọn vẹn trong một máy Mint nhỏ (`tests/small_mint.py`),
  có một lần bằng chính các gói CaramOS vừa dựng. GitHub chạy phần này sau `make test`; máy của GitHub không gắn ổ được thì
  test báo đỏ chứ không bỏ qua. **Đừng chạy trên máy mình:** lớp phủ sẽ nằm trên chính hệ
  thống đang dùng.
- `make deb`: dựng trong container Ubuntu 24.04 và kiểm tra bằng lintian.

Gói **không bao giờ** đưa lên PPA: máy Linux Mint chưa có PPA của CaramOS nên không ai thấy gói ở đó. Vì vậy Makefile
không có `make source` và `make upload`.

## Một dòng lệnh trên trang

Người dùng terminal gõ một dòng: `curl -fsSL https://caramos.vietnamlinuxfamily.net/install-caramos-mint.sh | sudo bash`.
Script đó là `web/install-caramos-mint.sh`, điền bằng `make web URL=<địa chỉ của file .deb>` từ chính file sẽ phát
(`WEB_DEB=…` nếu file nằm chỗ khác), ra `build/install-caramos-mint.sh`. `web/fill.sh` từ chối file còn `UNRELEASED`,
thiếu giá trị, địa chỉ không phải https hoặc không kết thúc bằng tên file. Bản mẫu chưa điền chỉ in một câu rồi dừng.

Script làm theo thứ tự: kiểm quyền root, amd64 và Linux Mint; tải file `.deb` vào một thư mục riêng mới tạo và tự so
mã SHA-256 ghi trong nó (quá 30 giây không nhận thêm được gì thì dừng và nhắc người dùng kiểm tra mạng); hỏi
`support.sh` lấy từ chính file đó (chưa cài) xem máy chuyển được không, và in câu từ chối của nó; `apt-get update` rồi
cài file, đợi khi Trình cập nhật của Mint đang giữ khóa của apt, và nói lỗi của apt bằng lời thường; cuối cùng mở cửa
sổ cho người đã gõ `sudo` (`SUDO_UID`), hoặc chạy `caramos-convert` ngay trong terminal khi người đó không ngồi trước
màn hình (ssh). Nó không bao giờ tự chuyển, không thêm nguồn phần mềm, không ghi `/etc/caramos-release`, và luôn xóa
thư mục riêng của mình.

Những điều dễ sai khi sửa script:

- Cả file, từ `set -euo pipefail` tới dòng cuối, nằm trong một cặp `{ … }`: file bị cắt ở bất cứ chỗ nào khi tải thì
  không chạy gì. `tests/test_mint_script.py` cắt thử ở từng byte. Đừng để lệnh nào ra ngoài cặp ngoặc đó.
- Script nhận ra lỗi của apt bằng câu tiếng Anh, nên luôn gọi apt với `LC_ALL=C.UTF-8`.
- Máy đang chuyển dở (`/var/lib/caramos/converting`) mà apt không cài được thì script vẫn chạy tiếp với chương trình có sẵn
  trên máy, vì chính chương trình đó sửa được chỗ dở.
- `curl` chỉ nhận https, kể cả sau chuyển hướng. `wget` thì theo cả chuyển hướng sang http: lúc đó chỉ mã SHA-256 giữ an toàn.
- stdin là ống từ `curl`. `main` bỏ nó ngay từ đầu (`exec </dev/null`), câu hỏi đi qua `/dev/tty`.
- postinst đã khởi động dịch vụ cho `SUDO_UID`, nên cửa sổ có thể đang mở: script chỉ gọi `caramos-convert --window`
  khi dịch vụ không chạy, nếu không thì cửa sổ vừa mở bị thay.
- Danh sách bản Mint nào chuyển được chỉ nằm trong `support.sh`, script không có danh sách thứ hai.

## Đưa tới người dùng

Người dùng tải file `caramos-convert_<số phiên bản>_all.deb` từ trang CaramOS, hoặc gõ dòng lệnh ở mục trên. Khi nào được đưa ra, dựng file từ đâu, trang
phải ghi gì và khi nào phải ra bản mới: mục cuối của
[docs/release-process.md](../../docs/release-process.md#caramos-convert-file-deb-cho-máy-linux-mint). Chưa có lời đồng ý
của chủ dự án thì không đưa file này ra ngoài.
