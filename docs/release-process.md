# Phát hành CaramOS 1.7.x

Tài liệu này dành cho người phát hành lần đầu. Mỗi bước có lệnh cần chạy và những điều bạn vẫn phải tự xem. Những gì lệnh tự kiểm thì nó in ra khi từ chối, nên không ghi lại ở đây. Ba lệnh lớn (`upload-test`, `tag-release`, `upload-release`) được giải thích trong [tools/release/README.md](../tools/release/README.md). Mọi lệnh chạy ở thư mục gốc của repo.

Tag, PPA chính, ISO và GitHub Release chỉ làm khi chủ dự án bảo (AGENTS.md). Bản sửa nóng `x.y.z.n` không có ISO và có tag `ota-x.y.z.n`; bản có ISO `x.y.z` có tag `vx.y.z`; bản bàn giao (1.7.0.n, chuyển máy 1.x sang gói) có tỷ lệ phát riêng trên `/quan-tri`. Nếu submodule App Center đã đổi, phát hành App Center trước, từ repo của nó (AGENTS.md, mục App Center).

## Các bước (1.7.x)

1. **Sửa gói.** Cấu hình và giao diện nằm ở `packages/caramos-desktop/`. Icon, font, con trỏ và theme nằm ở `packages/caramos-artwork`. Gói lẻ (fcitx5, Veyon, plugin Xfce...) sửa trong thư mục của nó, mục changelog để `UNRELEASED`. Từ 1.7.0 tới khi bàn giao đạt 100%, mỗi thay đổi còn cần một migration có trường `superseded_by_package` ([MIGRATIONS.md](../packages/caramos-ota/MIGRATIONS.md)), vì máy 1.x vẫn chạy migration.

2. **Chạy test của gói bạn sửa.** caramos-ota: `cd packages/caramos-ota && PYTHONPATH=usr/lib/python3/dist-packages python3 -B -m unittest discover -s tests` (`make test` ở đó chạy trên VM). `caramos-desktop` còn dựng giống Launchpad bằng `lp-build`; lệnh này dựng HEAD, nên commit trước rồi mới chạy.

   ```bash
   make -C packages/caramos-desktop test
   make -C packages/caramos-desktop lp-build
   ```

3. **Đóng số và viết ghi chú,** trong cùng nhánh với thay đổi. Thay đổi tới máy người dùng luôn có số mới, không chỉ tăng đuôi `-0caramosN` (AGENTS.md):

   ```bash
   make -C packages/caramos-ota prepare-release VERSION=x.y.z.n
   # viết khối ghi chú vào mục mới ở đầu packages/caramos-ota/debian/changelog, rồi:
   make -C packages/caramos-ota release-history
   make -C packages/caramos-ota check-release VERSION=x.y.z.n
   ```

   - Khối ghi chú nằm sau các dòng `*` của mục mới. Viết câu tiếng Việt trước, như người Việt nói với nhau; câu tiếng Anh viết riêng cho người đọc tiếng Anh, không dịch từng chữ. Hai phần có cùng số dòng `-`, mỗi dòng không quá cột 79:

     ```
       * Release notes (vi): <tiêu đề>
         - <ghi chú>
       * Release notes (en): <title>
         - <note>
     ```

   - Ghi chú của 1.7.0 nói thêm: lần kiểm hằng ngày vẫn nâng các gói CaramOS dựng lại trên PPA, kể cả khi Tự động cập nhật đang tắt.
   - `prepare-release` dừng vì gói lẻ còn `UNRELEASED`: đổi chữ đó thành `noble`, và tăng số khi PPA đã có số ấy. `check-release` dừng vì hình chưa rõ nguồn: ghi nguồn vào `debian/copyright` của gói, hoặc thay hình.

4. **Mở PR vào `main`, check xanh hết thì merge.**

5. **Đưa cả bộ lên PPA thử.** HEAD phải là commit vừa merge:

   ```bash
   git fetch origin && git switch --detach origin/main
   make -C packages/caramos-ota gpg-unlock
   make upload-test N=<n>
   ```

   - Lệnh chờ tới khi máy cài được cả bộ, có khi vài giờ. Bị ngắt thì chạy lại đúng lệnh đó.
   - `N` lớn hơn mọi số thử đã dùng cho số gốc này. Với 1.7.0 là từ 4 trở lên: PPA chính còn `caramos-desktop 1.7.0~test3`.
   - Lệnh từ chối vì issue "Bản vá Cinnamon không còn áp được..." đang mở: sửa bản vá trước. Chỉ khi đã đọc issue và chắc nó không chạm tới bản này, mới chạy lại với `KNOWN_PATCH_ISSUE=<số issue>`.

6. **Kiểm trên VM có PPA thử.** VM cài từ ISO mới nhất, thêm `ppa:vietnamlinuxfamily/caram-os-test` làm nguồn thứ hai, rồi để lần kiểm hằng ngày mang bản thử về. Lệnh trong VM chạy bằng script copy vào (`packages/caramos-ota/tools/vm-dev.sh run <script>`), không gõ qua ssh. Bạn xem:
   - `apt-cache policy caramos-desktop caramos-ota` ra đúng `~test<n>` của lần này, lấy từ `caram-os-test`, và `dpkg --audit`, `systemctl --failed` không báo gì;
   - chính thay đổi ở bước 1 đã có trên máy.

7. **Gắn tag, rồi đưa bảng adoption vào `main`.** Bản sửa nóng cần ISO (như 1.7.0.1 sau một bản lỗi) thì thêm `ISO=1`. Lệnh hỏi bạn gõ lại số rồi mới gắn tag và push.

   ```bash
   git fetch origin && git switch --detach origin/main
   make tag-release VERSION=x.y.z.n
   git switch -c adoption-x.y.z.n
   python3 -I tools/build/adoption/adoption_tables.py --write
   ```

   - Ngay sau tag, trên nhánh mới từ tag: `--write` (Docker, vài phút), commit các file nó ghi, mở PR vào `main`. Chưa merge PR này thì mọi PR khác vào `main` đều đỏ. Đừng chạy lại check của commit vừa gắn tag.
   - Bản có ISO: bản dựng của tag làm hai ISO, R2, SourceForge và GitHub Release. Bước cuối "Delete the ISOs that R2 no longer needs" đỏ một lần thì không cần làm gì. Đỏ ở hai tag liền nhau thì xem `curl -sI https://caramos.vietnamlinuxfamily.net/tai/cinnamon` trả về gì: có thể landing đã đổi kiểu chuyển hướng.

8. **Đưa cả bộ lên PPA chính,** từ commit của tag, không cần đợi PR bảng adoption:

   ```bash
   git fetch origin --tags && git switch --detach vx.y.z    # hay ota-x.y.z.n
   make -C packages/caramos-ota gpg-unlock
   make upload-release VERSION=x.y.z.n
   ```

   - Lệnh chờ từng nhóm gói như ở bước 5, và hỏi gõ số hai lần: lúc đầu, và trước caramos-ota, gói tới mọi máy. caramos-ota chỉ đi từ thứ Hai tới thứ Năm, 8:00 tới 12:00 giờ Việt Nam. Trước lần hỏi thứ hai, bạn xem ticket, và xem lịch: không phát hành vào ngày trước lễ.
   - `ANY_HOUR=1` bỏ giới hạn giờ (không bỏ câu hỏi), chỉ cho bản sửa không chờ tới sáng được.
   - Một gói lẻ dựng hỏng trên PPA chính: số mới của nó đổi danh sách gói trong caramos-ota, nên cả bản cần số mới (1.7.0 thành 1.7.0.1). `caramos-desktop` hay caramos-ota dựng hỏng: xem "Chỉ dựng lại gói" bên dưới.

9. **(Chỉ bản bàn giao) Tăng tỷ lệ phát 5% → 25% → 100%** trên `/quan-tri`. Dòng 5% do lệnh ở bước 8 tạo trước khi tải lên; lệnh chưa làm được việc này (việc 5 của [kế hoạch](caramos-1.7-packages/plan-phase-4a-release.md)) thì tạo tay trước bước 8. Mỗi nấc ít nhất 3 ngày, và chỉ lên khi trang thống kê không có báo cáo `failed` nào chưa rõ nguyên nhân.

10. **(Chỉ bản có ISO) Sửa README:** số phiên bản và link tải trong `README.md` và `README_EN.md`. Danh sách đủ: [release-version-tracking.md](release-version-tracking.md), mục "Tài liệu chính cần kiểm tra khi release".

11. **Landing** (repo `VN-Linux-Family/caramos-landing`): một mục `releaseNotes` trong `src/content.js`, cả tiếng Việt lẫn tiếng Anh. Bản có ISO: ảnh xem trước link với tên file mới, rồi `VERSION` trong `server/release.js` làm sau cùng, khi `python3 -I tools/release/ppa.py offers main caramos-ota` đã ra số mới. Bản sửa nóng không đổi `VERSION`. Mở PR, merge, rồi `yarn deploy`: landing không tự deploy.

12. **Ghi chú ở nơi khác.** Bản sửa nóng: thêm một dòng vào "What's new" trên trang GitHub Release của bản `vx.y.z` đang có (`gh release edit <tag> --notes-file <file>`). Rồi đăng bài thông báo.

## Chỉ dựng lại gói

Launchpad dựng hỏng `caramos-desktop` hay caramos-ota mà trên máy không đổi gì: giữ số của bản, chỉ dựng lại.

```bash
make -C packages/caramos-ota prepare-rebuild PACKAGE=caramos-desktop REASON='một dòng: vì sao dựng lại'
```

Rồi làm bước 4 tới 8 với cùng số bản; `tag-release` tự đặt tag `ota-<số bản>-2`. Khi bảng adoption của bản đã vào `main`, các bảng đó là một thay đổi của `caramos-desktop`: dựng lại caramos-ota thì dựng lại cả `caramos-desktop`, chạy `prepare-rebuild` một lần cho mỗi gói. Gói khác dựng hỏng thì cần số mới.

## Dừng khẩn

Dùng khi có lỗi S1 ([qa.md](caramos-1.7-packages/qa.md), mục 1): máy không khởi động, không đăng nhập được, mất dữ liệu, hay caramos-ota hỏng. Báo chủ dự án ngay. Mỗi cách dưới đây làm xong trong 5 phút; cách 2 còn cần khoảng 20 phút mới có tác dụng, và máy kiểm tra trong lúc đó vẫn nhận bản lỗi.

**Cách 1: đặt 0%.** Làm cách này trước: máy có caramos-ota từ 1.7.0 trở lên nghe nó ngay ở lần kiểm kế tiếp. Máy dưới 1.7.0 không nghe số này. Khi phần lớn máy còn ở dưới 1.7.0 (lúc 1.7.0 vừa ra, và bản sửa ngay sau một lần gỡ 1.7.0), số 0% gần như không chặn được ai: báo chủ dự án để làm cách 2 ngay. Với 1.7.0 cũng đặt 0%, cho những máy đã hỏi.
1. Mở `https://caramos.vietnamlinuxfamily.net/quan-tri`, đặt số của bản (dạng `1.7.0.2`, không có `-0caramos1`) về 0. Chưa có dòng của bản đó thì tạo dòng mới. Dừng bản bàn giao thì đặt 0 cho **đúng số của bản bàn giao**, kể cả khi đã có bản sửa nóng mới hơn.
2. Mở `https://caramos.vietnamlinuxfamily.net/api/rollout?release=<số>` và thấy 0.

**Cách 2: gỡ caramos-ota khỏi PPA, chỉ khi chủ dự án bảo.** Cách này chặn mọi máy chưa nhận bản đó, ở bản nào cũng vậy, kể cả máy không nghe được số 0%. Đây là cách duy nhất chặn được máy dưới 1.7.0. Người làm đăng nhập Launchpad bằng tài khoản được phép tải lên PPA này:
1. mở `https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/caram-os/+delete-packages`;
2. tìm `caramos-ota`, đánh dấu dòng của bản này và không dòng nào khác, ghi lý do, bấm "Request Deletion";
3. cứ hai phút chạy `python3 -I tools/release/ppa.py offers main caramos-ota` một lần, tới khi nó không còn in số của bản bị gỡ. Theo Launchpad, việc này mất khoảng 20 phút;
4. chỉ khi lỗi nằm ở gói khác của bản: gỡ gói đó theo cách trên, **sau khi** caramos-ota đã hết, vì caramos-ota là gói kéo các gói kia về. `caramos-desktop` trước, rồi tới gói lẻ. Gói không có lỗi thì để nguyên: máy bị ngắt giữa chừng cần file của nó để tự sửa.

| Máy | Tới khi có bản sửa | Sau đó |
|---|---|---|
| chưa nhận bản đó, kể cả máy đã tải về | ở nguyên bản đang có; lần kiểm hằng ngày báo đã mới nhất; không hỏng gì | nhận thẳng bản sửa |
| đã có bản đó | giữ nó, cùng với lỗi; báo mọi người cách xử lý bằng thông báo trên `/quan-tri`, tới được mọi bản | nhận bản sửa ở lần kiểm kế tiếp |
| bị ngắt đúng lúc đang giải nén caramos-ota này | apt từ chối mọi lần cài, kể cả bản vá bảo mật | lần kiểm kế tiếp tự sửa |
| có người tự cài caramos-ota trên máy 1.x | apt không thấy gói nào trên PPA | như mọi khi |

**Sau đó, cả hai cách:** ra bản sửa với số mới càng sớm càng tốt (1.7.0 thành **1.7.0.1**), qua PPA thử như mọi bản, thêm `ANY_HOUR=1` khi không chờ tới sáng được. Bản có ISO mà landing đã trỏ tới: đặt ngay `VERSION` trong `server/release.js` của landing về bản cũ (PR, merge, `yarn deploy`), để nút tải không đưa ISO lỗi tới máy mới cài; ISO cũ vẫn còn trên R2, vì bản dựng của tag giữ ISO mà nút tải đang trỏ tới. Trang GitHub Release đánh dấu pre-release. Số đã gỡ không bao giờ được dùng lại. Không hoàn tác được việc gỡ; gỡ nhầm thì cũng sửa bằng số kế tiếp.

**Những máy mà số 0% không tới được.** Việc gỡ caramos-ota tới được máy 1, 3, 4, 7 và 8.
1. Máy có caramos-ota dưới 1.7.0: không có cổng tỷ lệ, lấy bản mới nhất ngay.
2. Máy đã có caramos-ota bị dừng: giữ nó và chạy migration của nó.
3. Máy không bao giờ nghe được số 0%: lấy bản đó khi hết 14 ngày không có trả lời, có khi đúng hôm bản ra.
4. Người tự chạy apt, hay Trình quản lý cập nhật của Mint.
5. Gói lẻ nằm dở (`caramos-business`): apt kéo luôn bản đang có trên PPA.
6. Máy mà bộ gói CaramOS chỉ sửa được bằng bản sau: không cài được gì khác, kể cả bản vá bảo mật, tới khi có bản sửa.
7. Máy nghe 0% rồi quên (`rollout.json` hỏng hay bị xóa, đĩa đầy đúng hôm đó): lấy bản đó khi trang CaramOS không trả lời; trang trả lời lại thì lệnh dừng lại có tác dụng.
8. Máy có ổ đĩa đứng hơn 160 giây đúng lúc nghe số 0%.

## Khi bản mới có lỗi

| Thấy lỗi lúc | Máy đang có | Làm gì |
|---|---|---|
| Trước khi gắn tag | chưa máy nào | Sửa bằng PR vào `main`, rồi làm lại bước 5 và 6 |
| Sau tag, trước khi caramos-ota lên PPA chính | ISO mới (bản có ISO); máy đang dùng có nhiều nhất là các gói lẻ | Số này đã mất: sửa ở số kế tiếp, kèm `ISO=1` nếu bản có ISO. Landing đã đổi `VERSION` thì đặt lại bản cũ; trang GitHub Release đánh dấu pre-release. Gói đã lên PPA để nguyên; gói lẻ có lỗi S1 của chính nó thì gỡ như caramos-ota |
| caramos-ota đã lên PPA chính, lỗi S1 | máy bật lên từ lúc đó; máy còn lại trong khoảng một ngày | Dừng khẩn (ở trên). `VERSION` của landing về bản cũ ngay, để không ai cài bản lỗi và ISO cũ ở lại R2. Rồi bản sửa số mới: `git revert` đúng thay đổi gây lỗi, không revert commit merge; qua PPA thử, `ANY_HOUR=1`, `ISO=1` nếu bản lỗi có ISO |
| Như trên, lỗi S2 hay nhẹ hơn | như trên | Không gỡ gì: bản sửa số mới, qua PPA thử |

## Việc không bao giờ làm

- **Gỡ một gói khỏi PPA khi máy đang có nó,** trừ khi dừng khẩn như ở trên. Máy bị ngắt giữa lúc giải nén một gói cần file của gói đó trên PPA để tự sửa.
- **Không bao giờ đổi tên hiển thị của PPA trên Launchpad.** Máy ở bản cũ hơn 1.7.0 sẽ báo lỗi mỗi lần `apt-get update` và thôi nhận mọi bản cập nhật, kể cả bản sửa, cho tới khi có người gõ lệnh đồng ý trên từng máy. Lỡ đổi thì đặt lại đúng tên cũ.
- **Thêm gói vào `Depends` của caramos-ota,** hay thêm `Pre-Depends`, `Breaks`, `Conflicts`.

## So với 1.6.x

Danh sách của 1.6.x có 15 bước, của 1.7.x có 14 bước ngày 21/12, nay còn 12, đếm cùng một cách (qa.md, M1 mục 2): mỗi bước là một việc bạn phải làm và kiểm được kết quả; lần chờ nằm trong một lệnh thì thuộc bước của lệnh đó. Không còn: viết lại thay đổi thành migration, PR phát hành riêng, viết tay `RELEASE_HISTORY`, chờ Published (nay nằm trong `upload-test` và `upload-release`), kiểm lại trên VM sau PPA chính. Thêm: PPA thử (bước 5) và tăng tỷ lệ phát (bước 9). Danh sách 1.6.x nằm ở [commit 7c128214](https://github.com/VN-Linux-Family/CaramOS/blob/7c128214/docs/release-process.md); nó hết dùng từ khi caramos-ota 1.7.0 lên PPA, vì từ lúc ấy không phát hành 1.6.x được nữa.
