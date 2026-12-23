# Kết quả QA giai đoạn 4b (bàn giao máy 1.x sang gói): diễn tập

Ngày 23/12/2026, giờ Việt Nam. Theo [plan-phase-4b.md](../plan-phase-4b.md), việc 15 và 16, và [qa.md](../qa.md).

**Diễn tập xong lúc 04:25 ngày 24/12/2026, trừ các hàng và ca ghi "chưa chạy" hay "không chạy" ở dưới.** Các ca về tài khoản, app và phòng máy (TC-RUN-02, 05, 06, 07, 13, TC-REG-07, 10, TC-LAB) nằm trong bản ghi khác.

**Đây là diễn tập, kho apt trong phòng thử.** Chưa có gói nào lên PPA. Bản mang bước bàn giao được dựng từ một nhánh thử không push, gộp các nhánh của giai đoạn 4b, với `HANDOVER_RELEASE` là 1.7.0.1. Máy ảo tải gói từ một kho apt riêng của phòng thử, có chữ ký, đứng ở đúng địa chỉ của PPA; file nguồn và chìa của PPA trên máy giữ nguyên. Một trang giả trả tỷ lệ phát, nhận báo cáo hằng ngày và phát thông báo. Phần phải chạy lại với gói thật nằm ở [cuối file](#còn-phải-làm-lại-lúc-phát-hành).

## Máy

| Tên | Cài từ | Máy ảo |
|---|---|---|
| C-160 | ISO CaramOS 1.6.0 Cinnamon đã phát hành | 4 GB, 2 CPU, BIOS, cài bằng tiếng Việt, tự đăng nhập |
| X-160 | ISO CaramOS 1.6.0 Xfce đã phát hành | như trên |
| EN-160 | ISO CaramOS 1.6.0 Cinnamon đã phát hành, mục khởi động "CaramOS (English)" | như trên, cài bằng tiếng Anh |
| C-154 | ISO CaramOS 1.5.4 Cinnamon đã phát hành | như trên |
| X-154 | ISO CaramOS 1.5.4 Xfce đã phát hành | như trên |
| UEFI-160 | ISO CaramOS 1.6.0 Cinnamon đã phát hành | UEFI, Secure Boot bật, cạnh một file EFI đứng thay Windows |
| ISO-C, ISO-X | ISO CaramOS 1.7.0 dựng từ gói (Cinnamon, Xfce), của giai đoạn 2 | BIOS, như trên |

Máy đi đúng đường của máy thật, chỉ bằng lần kiểm hằng ngày: bản trên ISO, tự lên 1.6.0.1, tự lên 1.7.0 (chưa có bước bàn giao), rồi 1.7.0.1. TC-OTA-03 đi thẳng từ bản trên ISO. Mỗi máy có hai tài khoản, tài khoản thứ hai chưa đăng nhập lần nào trước bàn giao.

## Kết quả theo hàng của việc 16

| Hàng | Máy | Kết quả |
|---|---|---|
| 6 | C-160, X-160, và EN-160 cài bằng tiếng Anh | đạt |
| 1 | C-154, chưa chỉnh rồi đã chỉnh | đạt, cả cắt điện ở sáu thời điểm, pin yếu, ổ đầy |
| 5 | X-154, chưa chỉnh rồi đã chỉnh | đạt; cắt điện, pin yếu, ổ đầy chỉ chạy trên X-160 |
| 9 | UEFI-160 | đạt; Windows thật và ISO 1.5.4 còn mở |
| 12 | ISO-C, ISO-X | đạt |
| 2 | C-154 | đạt |
| 3 | | bản ghi khác (30 tài khoản, eCryptfs, nhiều tài khoản) |
| 4 | C-160 (hai desktop), C-154 (MATE) | đạt |
| 10 | | chưa chạy (máy 2 GB) |
| 11 | | bản ghi khác (phòng máy) |
| 7, 8 | 1.5.2, 1.0.12, 1.3.3, 1.4.0 | **không chạy lần này**: cần ISO cũ trên SourceForge, mà lần này không tải gì từ đó |

## Bàn giao lúc khởi động (việc 15)

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-HO-24 | C-160, X-160 | đạt | Có người đang đăng nhập: caramos-ota tự lên 1.7.0.1, bước bàn giao chờ `in-use`, 5 gói (7,8 MB trên Cinnamon, 6,9 MB trên Xfce) nằm sẵn trên ổ, chưa chạm vào hệ thống |
| TC-HO-01 | C-160, X-160, C-154 | đạt | Đủ 6 gói với đúng đánh dấu, có `handover-done` và `accounts.json`, `dpkg --audit` rỗng, không unit nào lỗi; màn hình, menu Start, menu chuột phải giống trước |
| TC-HO-21 | C-160, X-160, C-154 | đạt | Không dòng `adopt: kept user file` nào |
| TC-HO-02 | C-160, X-160 | đạt | Ép chạy lại: thoát sau 214 ms và 338 ms, không gọi apt hay dpkg. Cắt điện sau khi cài rồi đặt tỷ lệ về 0%: lần khởi động sau vẫn làm nốt |
| TC-HO-13 | C-160, X-160 | đạt ở cả 6 thời điểm | Cắt điện (không ghi đệm) trước lúc giải nén, khi `caramos-artwork` đang giải nén, khi postinst của `caramos-settings-common` đang chạy, sau khi cài mà chưa dọn, giữa `update-initramfs`, giữa lúc ghi dấu xong. Lần khởi động kế tiếp tự làm nốt, gõ "tiếng việt" được ngay lần đăng nhập đầu, golden giống lần không bị cắt |
| TC-HO-32 | C-160, X-160 | đạt | Sau cú cắt điện: pin 30%, ổ đầy, mất gói đã tải và mất mạng, tắt tự động cập nhật. Pin 5%: lần khởi động đó chỉ trả lại các file của bộ gõ (2 tới 5 giây), gõ tiếng Việt được, có điện thì lần sau làm nốt |
| TC-HO-27 | C-160, X-160 | đạt | Xóa gói đã tải, tắt mạng: không có màn cập nhật, vào màn đăng nhập sau 8,5 giây; hôm sau tải lại rồi bàn giao xong |
| TC-HO-25, 28 | C-160, X-160 | đạt | Override cũ `99_caramos` không còn; một nguồn Lotus, thuộc `caramos-settings-common`, `apt update` sạch |

## Máy 1.5.4 (hàng 1 và 5)

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-HO-20, 01 | C-154 chưa chỉnh, giữ giao diện cũ ("Để sau") | đạt | 56,6 giây tới màn đăng nhập (trước đó 5,3 giây). Desktop, menu Start, menu chuột phải giống hệt. Golden với danh sách 2c, 2d và [golden-allow-4b.txt](../../../tools/qa/golden-allow-4b.txt): 0 dòng lạ. RAM 60 giây sau khi đăng nhập: 785 MB trước, 790 MB sau |
| TC-OTA-03 | C-154, chưa từng cập nhật | đạt | Lần kiểm đầu tiên đưa thẳng caramos-ota 1.5.4 lên bản có bước bàn giao. Lần khởi động sau chạy 31 migration rồi bàn giao luôn, 74,7 giây tới màn đăng nhập. Hệ thống sau đó giống hệt máy đi qua 1.6.0.1 và 1.7.0 |
| TC-HO-15, 16, 18, TC-DEF-03 | C-154 đã chỉnh | đạt | Giao diện của Mint, hình nền riêng, thanh ở trên, applet thêm, phím tắt, mục tự khởi động: ảnh trước và sau giống nhau. File sửa trong `/etc` giữ nguyên, có `.dpkg-dist`, journal có `adopt: kept user file`. PPA khác và Flatpak không đổi. Không gói nào bị kéo về thêm |
| TC-ID-05, TC-BOOT-05 (BIOS) | C-154 đã chỉnh | đạt | `dpkg --verify` không nêu file nhận diện nào. Cài lại `base-files`, `mint-info-cinnamon`, `mint-artwork`, `systemd-zram-generator` thì tên CaramOS vẫn còn. `update-grub` ghi CaramOS |
| TC-HO-20, 01 | X-154 chưa chỉnh ("Để sau") | đạt | 38,7 giây tới màn đăng nhập (trước đó 3,1 giây, sau đó 4,8 giây). Desktop, menu Start, menu chuột phải giống hệt. Golden: 0 dòng lạ trong 648 khác biệt. RAM 643 MB trước, 637 MB sau |
| TC-OTA-03 | X-154, chưa từng cập nhật | đạt | Từ 1.5.4 lên thẳng bản có bước bàn giao ở lần kiểm đầu tiên, một lần khởi động làm hết |
| TC-HO-15, 16, 18, TC-DEF-03, TC-ID-05, TC-BOOT-05 (BIOS) | X-154 đã chỉnh | đạt | Thanh ở trên, hình nền và icon của Mint, đồng hồ, bộ gõ thêm bàn phím Mỹ, đã gỡ VLC: ảnh trước và sau giống nhau, VLC không quay lại. File sửa trong `/etc`, PPA khác và Flatpak giữ nguyên. File `zram` đã sửa vẫn là file có hiệu lực |
| TC-MINT-01 tới 05 | X-154 đã chỉnh | đạt | `xfce4-session`, `nemo` và năm gói của Mint số cao hơn: không câu hỏi, không crash, desktop như cũ |
| TC-MINT-01 tới 05 | C-154 đã chỉnh | đạt | Cinnamon mới của Mint cùng `mint-artwork`, `mintsystem`, `mint-y-icons`, `base-files` số cao hơn: không câu hỏi nào của dpkg, không crash, tên, logo và desktop như cũ |
| TC-REG-01 (Firefox), 02, 04, 05, 06, 08 (chỉ mở hàng đợi), 12, 13, 14, 15, TC-APP-02, 05 | C-154, X-154, X-160 | đạt; TC-REG-03, 07, 09, 10, 11, 16, 17, in thử và TC-APP-03 (đổi qua lại) ghi riêng ở dưới | Mở từng app có ảnh, menu Start, chụp màn hình, lịch sử clipboard, gõ tiếng Việt trong Firefox và ô nhập; gỡ được mọi app mà gói tổng chỉ gợi ý |

## UEFI, Secure Boot, máy cài từ ISO dựng bằng gói (hàng 9 và 12)

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-HO-01, TC-BOOT-01, 02, 03, 05 | UEFI-160 | đạt (Windows thật còn mở) | 53,1 giây tới màn đăng nhập. Secure Boot vẫn bật và máy vẫn lên sau bàn giao, sau `update-grub` và sau khi cài lại GRUB có chữ ký. Mục EFI, thứ tự và các file EFI không đổi, không có mục mới. Menu GRUB có CaramOS và Windows. `/etc/default/grub` trở về dòng của Mint, 10 giây chờ do chủ máy đặt vẫn còn |
| TC-HO-03, TC-OTA-04, 07 | ISO-C, ISO-X | đạt | Máy từ ISO dựng bằng gói gặp bản có bước bàn giao: không có bước nào, sáu gói lên 1.7.0.1 ngay trong phiên, không màn cập nhật nào ở lần khởi động sau. Bản kế tiếp (1.7.0.2, đổi một mặc định) cũng tới đủ |
| TC-HO-20, phía còn lại | C-154 với ISO-C, X-154 với ISO-X | đạt | Hệ thống của máy đã bàn giao và máy cài mới cùng phiên bản giống nhau, trừ: bản cập nhật Ubuntu (ISO mới hơn), gói tiếng Việt do bộ cài mang tới, slide của bộ cài, giao diện mà tài khoản đang giữ, một thư mục `.git` trong theme Cinnamon-Delight còn trên máy 1.x, và `caramos-gtk-trim` chỉ có trên ISO Xfce |

## Khi chưa bàn giao được, khi lỗi và khi có bản sau (hàng 2 và 5)

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| TC-HO-04, TC-OTA-07 | X-160 | đạt | Chưa tới lượt (dòng của bước ở 1%): ba lần kiểm đều ghi `rollout`, máy giữ nguyên, báo cáo gửi `"wait": "rollout"`, Update Center không mời cập nhật |
| TC-HO-12, TC-DEF-04 | X-160 | đạt | Chưa tới lượt, tự cài caramos-ota bằng tay, bấm "Cập nhật" trong Update Center lúc desktop đang mở: xong 89 giây sau khi nhập mật khẩu, không app nào bị khởi động lại, `dconf update` để tới lần khởi động sau |
| TC-HO-12, TC-DEF-04 | C-154 | đạt | Như trên với Cinnamon: 108 giây, không app nào khởi động lại hay sập, gõ tiếng Việt trước và sau đều đúng |
| TC-HO-07b, phần đầu | X-160 | đạt | Ổ đầy vì file của người dùng: dọn cache apt trước, còn thiếu 778 MB thì chờ `disk`. Update Center nói cần xóa bao nhiêu và xóa ở đâu. Ba lần khởi động sau vẫn bình thường (3,3 tới 3,7 giây). Có chỗ trống thì lần kiểm sau làm tiếp |
| TC-HO-07b, `/boot` riêng gần đầy | X-160 | đạt | Còn 40 MB trong `/boot`: bàn giao xong (41,2 giây), initrd mới không tạo được thì máy khởi động bằng initrd cũ, log có ghi |
| TC-HO-08a | X-160 | đạt | Nguồn PPA bị tắt: chờ `ppa-disabled`. Nút "Bật lại nguồn cập nhật CaramOS" hỏi mật khẩu rồi bật đúng một nguồn, lần kiểm sau làm tiếp |
| TC-HO-09 | X-160 | đạt | Gói bị gỡ và bị giữ (`apt-mark hold`): chờ `held`, Update Center nêu tên gói và đưa lệnh `unhold` có nút chép |
| TC-HO-14 | X-160 | đạt | Một gói cố ý lỗi trong preinst: lần khởi động đó bỏ cuộc sau 39 giây, vẫn vào được màn đăng nhập, gõ tiếng Việt được, Update Center mở một lần và có "Nhờ giúp đỡ". Bản sửa mang số mới tới được máy dù gói đang dở và dòng cũ ở 0%, lần khởi động sau xong trong 20,6 giây, `dpkg --audit` rỗng |
| TC-HO-26, phần ba (`EDITION` sai) | X-160 | đạt | `/etc/linuxmint/info` ghi Cinnamon trên máy Xfce: vẫn bàn giao theo Xfce |
| TC-HO-30 | X-160 | đạt | Bản sửa nóng ra lúc bước đang ở 1%: caramos-ota lên bản mới, migration của nó chạy, bước bàn giao vẫn chờ dòng của chính nó. Mở lên 100% thì bàn giao xong, migration kia không chạy lại |
| TC-HO-04, 15, 26 (phần ba), 30 | X-154 | đạt | Như X-160. App của Mint đã gỡ từ trước không quay lại. Gỡ `gnome-calendar` thì gói tổng `caramos-desktop-xfce` vẫn vào; gỡ `mugshot` hay `mintbackup` thì gói tổng không vào, các gói cấu hình và tên hệ thống vẫn vào đủ, đúng như qa.md (bản ghi trước viết nhầm là gói tổng vẫn vào cả ba lần) |
| TC-HO-09, 14 | X-154 | đạt | Gói bị giữ: Update Center nêu tên gói và lệnh. Gói lỗi: hai lần khởi động đầu bỏ cuộc sau 27 và 25 giây, vẫn vào được màn đăng nhập; bản 1.7.0.3 đưa máy tới đích |
| `/boot` riêng, chỉ đọc được | X-154 | đạt | Lần kiểm ghi "/boot is read-only", khởi động như thường (4,1 giây). Ghi lại được thì bàn giao xong trong 50,4 giây |
| TC-HO-04, 06 | C-154 | đạt | Chưa tới lượt: chờ `rollout`. Gói chưa có trên kho: chờ `not-published`, có rồi thì làm |
| TC-HO-05 | C-154 | đạt | Trang không trả lời: chờ `rollout-unreachable`, có báo cáo. 15 ngày sau trang vẫn không trả lời: lần kiểm tải gói, lần khởi động sau bàn giao xong (55 giây tới màn đăng nhập) |
| TC-HO-22 | C-160 | đạt | Đang chờ lượt: cập nhật hệ thống ngầm vẫn chạy, 150 gói vào trong 5 phút. Nguồn PPA bị tắt (chờ `ppa-disabled`): vẫn chạy như vậy. Không gói CaramOS nào bị đụng |
| TC-HO-29 | C-160 | đạt | Hai thư mục `xdg-cinnamon`, `xdg-cinnamon2d` vẫn là thư mục; trước bàn giao mười file trong đó không thuộc gói nào, sau bàn giao cả mười thuộc `caramos-settings-cinnamon` |
| TC-HO-07a, TC-HO-08 (phần thêm: file nguồn bị xóa), 09b | C-154 | đạt | Cache apt làm đầy ổ: lần kiểm tự dọn rồi đi tiếp. File nguồn bị xóa: nút trong Update Center hỏi mật khẩu rồi ghi lại. `fcitx5` bị giữ vẫn bị giữ sau bàn giao |
| dpkg đang bận | C-154, C-160 | đạt | Lần kiểm ghi "APT or dpkg is busy" và hẹn 15 phút. Hết bận thì đúng 15 phút sau systemd tự gọi lại, máy chuẩn bị tiếp, và lần khởi động sau bàn giao xong (56 giây) |
| TC-HO-11, máy có `overlayroot` | C-154 | đạt | Chờ `overlayroot` và báo cáo đúng lý do, không gì được cài vào lớp tạm |
| TC-ROL-07, dòng của bước ở 0% | C-154 | đạt | Chờ `rollout` ("the release is stopped"). Trang không trả lời suốt 20 ngày, hay file tỷ lệ trên máy bị hỏng, máy cũng không tự đi |
| File tỷ lệ trên máy hỏng rồi có bản sau | C-154 | đạt | File hỏng được để riêng ra, bản kế tiếp vào như thường |
| TC-HO-26, máy ghi `EDITION="MATE"` | C-154 | đạt | Từ chối trước khi tải gì, máy giữ nguyên, Update Center nói "Chưa cập nhật được" và có "Nhờ giúp đỡ" |
| TC-HO-15, app của Mint đã gỡ | C-154 | đạt | Gỡ `gnome-calendar`: gói tổng vẫn vào. Gỡ `bulky` hay `mintbackup`: gói tổng không vào, các gói cấu hình và tên hệ thống vào đủ. Cả ba lần app đã gỡ không quay lại |
| TC-HO-07b, `/boot` riêng gần đầy | C-154 | đạt | Còn 40 MB: bàn giao xong (41 giây tới màn đăng nhập), không tạo được initrd mới thì giữ initrd cũ và ghi log, lần khởi động sau vẫn bình thường |
| `/boot` riêng, chỉ đọc được | C-154 | đạt | Chờ `disk`, Update Center nói phân vùng khởi động đang bị khóa ghi và có "Nhờ giúp đỡ". Ghi lại được thì bàn giao xong ở lần khởi động sau (57 giây) |
| `/boot` riêng, định dạng FAT | C-154 | đạt | Chờ `boot-fat`, Update Center nói rõ lý do, máy giữ nguyên, khởi động như thường (3,3 giây) |
| TC-HO-14 | C-154 | đạt | Gói lỗi trong preinst: hai lần khởi động bỏ cuộc sau 55 và 21 giây, vẫn vào màn đăng nhập và gõ được, báo cáo gửi `failed`. Bản 1.7.0.3 tới thì lần kiểm tự sửa gói dở, lần khởi động sau xong trong 14 giây, `dpkg --audit` rỗng (báo cáo giữa chừng thiếu lý do: lỗi 6) |
| TC-HO-14, phần cuối: máy đã nghe 0% rồi không còn tới được trang CaramOS | C-154 | đạt | Bản sửa 1.7.0.3 vẫn vào sau thời hạn 14 ngày rồi bàn giao xong, `dpkg --audit` rỗng. Trong phòng thử mất hai lần 14 ngày vì bản thử có hai tên (`1.7.0.3~test17` và `1.7.0.3`); bản thật chỉ có một tên nên hai thời hạn chạy cùng lúc |
| TC-HO-30, máy đã tới lượt | C-154 (nhóm 92, dòng của bước ở 93%) | đạt | Bản sửa nóng 1.7.0.2 và bước bàn giao của 1.7.0.1 vào cùng một lần khởi động (41,0 giây), dấu xong ghi 1.7.0.1 |
| File của Cinnamon bị sửa tay (`calendar@cinnamon.org/applet.js`) | C-154 | đạt | Bản Cinnamon đang cài không còn trên kho nên không cài lại được: log ghi rõ, lần cập nhật Cinnamon sau mang file sạch tới, bàn giao vẫn xong. Trường hợp ổ đầy đúng lúc cài lại `cinnamon-common` vì vậy không dựng được |
| TC-HO-17 | C-160, X-160 | đạt | Máy 1.6.0 tắt 60 ngày (Cinnamon) và 366 ngày (Xfce): bật lại thì lần kiểm đầu tiên chuẩn bị xong, lần khởi động sau bàn giao (41,1 và 34,0 giây tới màn đăng nhập), không unit nào lỗi, desktop như cũ, gõ "tiếng việt" được |
| TC-HO-01, 20, 21, TC-OTA-03, cài bằng tiếng Anh | EN-160 | đạt | 51,9 giây tới màn đăng nhập. Desktop, menu Start, menu chuột phải, Update Center, App Center, "Feedback & Help", "Driver Check" đều là tiếng Anh, trước và sau giống nhau. Gõ mặc định vẫn là tiếng Anh: mặc định riêng của bộ gõ trên máy tiếng Anh được giữ, bản của gói để sang bên. Tài khoản tạo sau bàn giao: cửa sổ lần đầu cũng tiếng Anh. Golden: 741 khác biệt, 0 dòng lạ |
| TC-HO-13 | C-154 | đạt ở cả 6 thời điểm | Như trên 1.6.0. Lần khởi động sau tự làm nốt (8,7 tới 39,5 giây tới màn đăng nhập, một lần 112,9 giây lúc máy chủ phòng thử bận), `dpkg --audit` rỗng, gõ "tiếng việt" được ngay lần đăng nhập đầu |
| TC-HO-32: pin 5%, tắt tự động cập nhật, mất gói đã tải và mất mạng; TC-HO-27 | C-154 | đạt | Như trên 1.6.0. Pin 5%: 8,5 giây tới màn đăng nhập, gõ được, có điện thì lần khởi động sau làm nốt |
| TC-REP-01 | C-154, C-160, X-160 | đạt | Trang giả nhận đủ các lý do trong `wait`: `rollout`, `rollout-unreachable`, `not-published`, `not-downloaded`, `ppa-disabled`, `held`, `disk`, `boot-fat`, `apt-busy`, `overlayroot`, `in-use`, `failed`. Xong thì không có `wait` và `version` là bản mới. Không có trường nào khác |
| TC-HO-23 | C-160 | đạt | Nguồn phần mềm và Quản lý trình điều khiển mở như trước bàn giao. `mintupgrade` (lên Mint 27) đi qua kiểm APT, bản sao lưu, gói bị giữ, rồi tới bước kiểm kho; ở đó nó báo PPA của CaramOS chưa hỗ trợ bản nền mới và có nút "Fix" (chưa bấm). Đúng thực tế: PPA mới có gói cho noble |
| TC-HO-32, thêm: cắt điện giữa chừng rồi ổ đầy tới byte cuối, cả 5% ext4 để dành cho root | C-154 | đạt phần tự lành | Không vào được desktop chừng nào root không còn ghi được byte nào: Xorg không tạo được file khóa trong `/tmp`. File của người dùng không lấn được vào phần để dành đó, nên máy thật khó tới mức này. Có chỗ trống lại thì ngay lần khởi động đó bàn giao xong (44,3 giây), `dpkg --audit` rỗng, gõ được. Đối chứng, ổ đầy như vậy mà không có bàn giao dở: máy đã bàn giao và máy đang tới lượt (chờ `disk`) đều vào desktop, vì journald còn dọn được vài MB |
| TC-HO-26, TC-RUN-08, máy Cinnamon cài thêm Xfce | C-160 | đạt | Chỉ `caramos-desktop-cinnamon` được cài, không có gói của bản Xfce. Tài khoản dùng Cinnamon chạy bước của Cinnamon, tài khoản dùng Xfce chạy bước của Xfce; đổi sang Cinnamon rồi về Xfce không hỏng gì |
| TC-HO-31, một giao diện chung cho mọi tài khoản | C-160 | đạt | Ba tài khoản giữ nguyên giao diện chung (kiểu Windows, sáng), tài khoản đã chỉnh cỡ icon trên thanh tác vụ vẫn giữ cỡ đó. Tài khoản tạo sau bàn giao cũng nhận giao diện chung |
| TC-HO-28, TC-HO-25 | C-154 | đạt | Một nguồn Lotus, thuộc `caramos-settings-common`; `apt update` không lỗi |
| TC-HO-31, TC-RUN-04 | C-160, X-160 | đạt | Ba tài khoản, ba tình trạng của cửa sổ chọn giao diện: menu và giao diện của từng người như cũ. Trên Xfce, màn đăng nhập giữ lời chào và hình của chủ máy |
| Tài khoản tạo sau bàn giao | X-160 | đạt | Giao diện CaramOS và cửa sổ lần đầu hiện đúng |
| TC-OTA-04, TC-HO-19, TC-RUN-03 | C-160, X-160 | đạt | Bản 1.7.0.2 sau bàn giao: chưa tới lượt thì chờ, tới lượt thì vào ngay trong ngày. Migration đã có gói thay không chạy. Ba tài khoản đăng nhập lần lượt: ai còn để giá trị cũ thì nhận mặc định mới, tài khoản đã tự chọn thì giữ nguyên; icon riêng (Papirus) còn nguyên; bước theo người dùng chạy đúng một lần cho mỗi người |
| TC-OTA-06 | C-160, X-160 | đạt | Cập nhật hệ thống ngầm trên máy đã bàn giao: 150 gói vào trong 4 tới 5 phút, không gói CaramOS nào bị đụng, `dpkg --audit` rỗng |
| TC-APP-03, đổi qua lại sáu giao diện | C-160 | đạt | Windows tối, macOS sáng, Unity tối, Hyprland tối, CaramOS cổ điển, CaramOS tối: thiết lập và hình trước và sau khi đăng nhập lại giống nhau, không lần nào Cinnamon sập. Cửa sổ CaramOS Looks mở đúng giao diện đang dùng |
| TC-REG-01 (Terminal), 08, 11 | C-160, X-160 | đạt | Gõ "tiếng việt" trong Terminal; hai bản in thử tới được máy in ảo, cửa sổ hàng đợi in mở được; âm lượng 35% còn nguyên sau khi khởi động lại |
| TC-REG-01 (Writer), 09 | C-160, X-160 | đạt | Chưa có bộ văn phòng: mở tệp Word thì hiện lời mời cài trong App Center. Cài LibreOffice rồi thì Word và Excel mở bằng Writer và Calc, gõ "tiếng việt" trong Writer đúng |
| TC-REG-03 | X-160 | đạt | Control Center mở, đủ các ô, thanh âm lượng và lịch âm |
| TC-REG-16 | C-160 | đạt | Máy ảo không có card đồ họa: hiệu ứng cửa sổ và hiệu ứng lúc vào desktop đều tắt |
| TC-REG-17 | C-160 | đạt | Chuột phải trên desktop và trong Nemo có "Mới"; chữ dưới biểu tượng có bóng tối, đọc được trên nền gần như trắng |

## Tắt máy, khởi động lại lúc đang cập nhật hệ thống ngầm (TC-OTA-06, đêm 23 rạng 24/12)

Bấm khởi động lại hoặc tắt máy khi đã có 20 gói bắt đầu cài và `network-manager` còn ở phía sau.

| Case | Máy | Kết quả | Thấy gì |
|---|---|---|---|
| Unit cũ, làm đối chứng | C-154 | lỗi như dự đoán | Đứng ở `network-manager`; sau khi cắt điện: `dpkg --audit` nêu 169 gói |
| Chỉ sửa chỗ thứ nhất | C-160 khởi động lại, X-160 tắt máy | **lỗi** | `network-manager` vào được rồi đứng ở `bluez`. C-160 để hết 15 phút: systemd giết dpkg, 86 gói cài dở |
| Sửa cả hai chỗ, khởi động lại | C-154 | đạt | Máy lên lại sau 225 giây, không bị giết, `dpkg --audit` rỗng, gõ "tiếng việt" được |
| Sửa cả hai chỗ, tắt máy | X-160 | đạt | Máy tự tắt sau 202 giây, đủ 150 gói, `dpkg --audit` rỗng, lần sau vào màn đăng nhập trong 4,3 giây |
| Sửa cả hai chỗ, khởi động lại đúng lúc tới lượt bàn giao | C-160 | đạt | Lần cập nhật tự xong rồi máy mới khởi động lại, bàn giao chạy ngay ở lần khởi động đó và xong, `dpkg --audit` rỗng, không unit nào lỗi, gõ "tiếng việt" được |
| Bản đã duyệt của chỗ sửa (`/boot` chỉ để xếp thứ tự), khởi động lại và tắt máy | C-154, X-160 | đạt | Lên lại sau 192 giây, tự tắt sau 168 giây, đủ 150 gói, `dpkg --audit` rỗng, gõ "tiếng việt" được |
| Bản đã duyệt, khởi động lại đúng lúc tới lượt bàn giao | C-160 | đạt | Lên lại sau 211 giây, bàn giao xong ngay ở lần khởi động đó, `dpkg --audit` rỗng, gõ "tiếng việt" được |
| Máy không có mạng | X-160 đã bàn giao | đạt | Lần cập nhật tự kết thúc sau 36 giây; tắt máy giữa chừng thì xong trong 7 giây |
| Máy đã hỏng vì lỗi này | C-160 (164 gói), C-160 (86 gói), X-160 (82 gói) | đạt | Vẫn vào desktop và gõ được. Lần kiểm hằng ngày đưa caramos-ota mới vào, lần cập nhật hệ thống ngay sau đó sửa hết, `dpkg --audit` rỗng |
| Cắt điện 60 giây sau khi bắt đầu cập nhật, đúng lúc tới lượt bàn giao | C-160 | **lỗi** (lỗi 5 ở dưới) | Vẫn vào màn đăng nhập sau 57 giây và gõ được, nhưng dpkg còn 10 gói dở và bước bàn giao tự coi là đã thất bại cho cả bản này |
| Như trên, với bản đã sửa | C-160 | đạt | Lần khởi động sau (52 giây) bước bàn giao chờ, gõ "tiếng việt" được. Lần kiểm kế tiếp báo lỗi một lần, lần cập nhật hệ thống ngay sau đó tự sửa gói dở, lần kiểm sau nữa chuẩn bị lại và lần khởi động sau thì bàn giao xong, `dpkg --audit` rỗng |

## Thời gian, dung lượng, RAM

| | Cinnamon | Xfce |
|---|---|---|
| Tải về cho bàn giao | 7,8 MB | 6,9 MB |
| Lần khởi động có bàn giao, từ kernel tới màn đăng nhập (SSD), máy 1.6.0 | 58,5 và 60,9 giây | 40,6, 43,0 và 43,2 giây |
| Như trên, máy 1.5.4 | 56,6 và 60,1 giây | 38,7 giây |
| Như trên, máy 1.6.0 UEFI có Secure Boot | 53,1 giây | |
| Lần khởi động thường trước đó, và ngay sau đó | 4,7 và 4,9 giây | 3,6 và 5,4 giây |
| RAM 60 giây sau khi đăng nhập, trước và sau, máy 1.6.0 | 848 và 842 MB | 678 và 644 MB |
| Như trên, máy 1.5.4 | 787 và 803 MB | 643 và 637 MB |

Số đo lúc máy chủ phòng thử rảnh. Khi bảy máy ảo dùng chung một ổ đĩa đang đầy tải, cùng lần khởi động đó mất 75 tới 115 giây, nên ổ chậm là thứ kéo dài bàn giao.

## Lỗi tìm thấy

1. **Khởi động lại hay tắt máy lúc đang cập nhật hệ thống ngầm thì treo 15 phút và hỏng dpkg** (có từ 1.5.4.9, không phải do bàn giao; đã sửa trên nhánh này, có test, đã thấy trên máy). Máy đứng ở logo 15 phút rồi systemd giết dpkg, để lại tới 164 gói cài dở, và từ đó không bản cập nhật nào vào được nữa. Có hai chỗ đợi lẫn nhau, sửa chỗ thứ nhất mới lộ ra chỗ thứ hai:
   - unit cập nhật đợi `network-online.target`, còn gói `network-manager` lại đòi dừng một phần của mạng. Giờ unit chỉ đợi mạng lúc bắt đầu;
   - `bluez`, `network-manager`, `avahi-daemon` và vài gói nữa nạp lại `dbus`, mà lúc tắt máy lệnh đó phải đợi `sysinit.target`, còn `sysinit.target` đợi chính unit cập nhật và timer của nó. Giờ cả unit lẫn timer không còn thứ tự mặc định của systemd.

   Thêm vào đó, lần cập nhật hệ thống sau tự sửa các gói cài dở, nên máy đã hỏng cũng tự lành. Phải vào ngay 1.7.0.
2. **Menu Start mất nền kính mờ sau bàn giao** (đã sửa trên nhánh này, có test). Mọi tài khoản dùng giao diện có menu Start của CaramOS thấy một tấm nền đặc cho tới khi chọn lại giao diện, vì hình nền do gói mang tới có ngày mới hơn bản ảnh mờ đã lưu. Giờ bản ảnh mờ được làm lại ở lần đăng nhập đầu sau khi hình nền đổi, kể cả với tài khoản đã bấm "Xong" ở cửa sổ đầu tiên của 1.6.0 (lần sửa đầu bỏ sót nhóm này, chạy lại hàng 6 mới thấy). Đã xem lại trên C-160 và X-160: menu trước và sau giống nhau. Repo caramos-looks cần cùng chỗ sửa.
3. **Thông báo sau bàn giao xin đăng nhập lại dù người dùng vừa đăng nhập** (đã sửa, có test).
4. **Máy chưa chỉnh gì vẫn để lại `artwork.tar.xz`** (12 KB, không ai thấy; đã sửa, có test). 100 icon chỉ khác cách viết đường dẫn của liên kết, và một file CSS thiếu dòng mà migration cũ thêm vào.
5. **Mất điện giữa lần cập nhật hệ thống ngầm thì máy không bao giờ tự bàn giao trong bản đó nữa** (đã sửa trên nhánh này, có test). Lần khởi động sau, dpkg không làm nốt được vì một gói của Ubuntu còn dở, apt khi đó từ chối mọi việc, và bước bàn giao ghi đó là lỗi của chính nó. Giờ bước chờ, lần cập nhật hệ thống sau sửa gói dở, rồi máy được hỏi lại. Cần có trong bản mang bước bàn giao.
6. **Báo cáo hằng ngày thiếu lý do khi bàn giao còn phần cuối** (nhỏ; đã sửa trên nhánh này, có test). Khi lần kiểm đã tự sửa các gói của một lần bàn giao lỗi, máy báo số bản mới như đã xong, trong khi phần dọn cuối còn chờ lần khởi động sau. Giờ báo cáo giữ lý do chờ hay `failed` cho tới khi xong hẳn.

## Điều nhận thấy, không phải lỗi

- Menu khởi động còn ghi số phiên bản trước ("CaramOS 1.7.0" trên máy đã lên 1.7.0.1) cho tới lần `update-grub` kế tiếp. Máy 1.x cũng trễ như vậy.
- Lần bàn giao chạy `update-initramfs` hai lần.
- Lần kiểm hằng ngày, lần tự động cập nhật và lần cập nhật lúc khởi động cũng có thể làm máy đứng ở logo khi tắt như lỗi 1, nếu đúng lúc đó dpkg đang làm nốt gói của Ubuntu còn dở sau một lần mất điện. Đã đo bằng lệnh giả: cả ba đều đứng. Cập nhật CaramOS thường thì không gặp, vì không gói CaramOS nào nạp lại `dbus`. Nên sửa ở 1.7.0.1 hoặc sau.
- Khi dpkg đang bận, log nêu gói cần sửa là "?" thay vì tên gói.

## Còn phải làm lại lúc phát hành

- Hàng 6 (1.6.0, cả hai bản) và hàng 1, 5 (1.5.4): bàn giao một lần với gói từ PPA thật, vì kho của phòng thử đứng thay PPA và chữ ký của nó là chìa riêng của phòng thử.
- Kiểm tỷ lệ phát, dừng ở 0% và báo cáo hằng ngày với trang CaramOS thật.
- TC-HO-06 với PPA thật: gói tới nơi trong khi caramos-ota đã có trên kho.
- Hàng 7 (1.5.2) và 8 (1.0.12, 1.3.3, 1.4.0): cần ISO cũ.
- Hàng 9 với Windows thật cạnh CaramOS, và với ISO 1.5.4.
- Phần chỉ máy thật cho thấy: Wi-Fi, NVIDIA, loa, máy có ổ cứng quay (A14, `caramos-real`).
