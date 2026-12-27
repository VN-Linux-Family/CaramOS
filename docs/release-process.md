# Phát hành CaramOS 1.7.x và 2.x

Tài liệu này dành cho người phát hành lần đầu. Mỗi bước có lệnh cần chạy và những điều bạn vẫn phải tự xem. Những gì lệnh tự kiểm thì nó in ra khi từ chối, nên không ghi lại ở đây. Ba lệnh lớn (`upload-test`, `tag-release`, `upload-release`) được giải thích trong [tools/release/README.md](../tools/release/README.md). Mọi lệnh chạy ở thư mục gốc của repo.

Tag, PPA chính, ISO và GitHub Release chỉ làm khi chủ dự án bảo (AGENTS.md). Bản sửa nóng `x.y.z.n` thường không có ISO và có tag `ota-x.y.z.n`. Nó có ISO riêng và tag `vx.y.z.n` (bước 7, `ISO=1`) trong hai trường hợp: ISO đã ra có lỗi mà bản cập nhật không chữa được, hay nó thay một bản có ISO vừa ra đã lỗi nặng (mục "Khi bản mới có lỗi"). Bản có ISO `x.y.z` có tag `vx.y.z`; bản bàn giao (1.7.0.2, chuyển máy 1.x sang gói) có tỷ lệ phát riêng trên `/quan-tri`. Nếu submodule App Center đã đổi, phát hành App Center trước, từ repo của nó (AGENTS.md, mục App Center). `caramos-convert`, gói cho máy Linux Mint, phát thành một file trên trang CaramOS, không qua PPA: xem [mục riêng](#caramos-convert-file-deb-cho-máy-linux-mint). Số của bản phát hành quyết định nó tới máy nào: 1.x cho Mint 22 (`noble`), 2.x cho Mint 27 (`resolute`). Các bước dưới đây dùng chung cho cả hai, và lệnh tự chọn đúng dòng theo số. Số phiên bản của gói lẻ ở mỗi dòng: [tools/release/README.md, mục "Two series"](../tools/release/README.md#two-series). PPA chính chỉ nhận bản 2.x khi lệnh có thêm `MAIN_TAKES=resolute` (cả `make tag-release` lẫn `make upload-release`): gõ đúng số phiên bản thôi chưa đủ. 2.x phát hành từ nhánh `caramos-2.0` và có vài chỗ làm khác, kể cả khi dừng khẩn: đọc [mục cuối](#caramos-2x-những-chỗ-làm-khác) trước khi bắt đầu.

## Các bước (1.7.x)

1. **Sửa gói.** Cấu hình và giao diện nằm ở `packages/caramos-desktop/`. Icon, font, con trỏ và theme nằm ở `packages/caramos-artwork`. Gói lẻ (fcitx5, Veyon, plugin Xfce...) sửa trong thư mục của nó, mục changelog để `UNRELEASED`. Từ 1.7.0 tới khi bàn giao đạt 100%, mỗi thay đổi còn cần một migration có trường `superseded_by_package` ([MIGRATIONS.md](../packages/caramos-ota/MIGRATIONS.md)), vì máy 1.x vẫn chạy migration. Migration mới còn phải có tên trong ba test của caramos-ota và một dòng trong `inventory.md`, thiếu thì check của PR đỏ: xem "Checklist migration mới" ở cuối trang đó. Khóa `gsettings` mới hay đổi giá trị cần một dòng trong `packages/caramos-desktop/tests/data/effective-defaults/`.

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
   - `prepare-release` dừng vì gói lẻ còn `UNRELEASED`: đổi chữ đó thành `noble`, và tăng số khi PPA đã có số ấy. `check-release` dừng vì hình chưa rõ nguồn: ghi nguồn vào `debian/copyright` của gói, hoặc thay hình (33 hình có tên trong `tools/unconfirmed_accepted.tsv` thì không dừng: chủ dự án đồng ý ngày 23/12/2026, sẽ thay sau; lệnh báo dòng nào trong đó đã thừa thì xóa dòng ấy). `make source` của caramos-ota và caramos-desktop cũng kiểm tra như vậy trước khi dựng gói nguồn của một bản phát hành. `check-release` dừng vì `HANDOVER_RELEASE` (chỉ bản bàn giao): đổi hằng số này trong migration bàn giao thành đúng số của bản đang làm. Để sai số thì mọi máy nhận bản bàn giao cùng lúc, không có nấc 5%. Bản sửa nóng ra sau bản bàn giao thì giữ nguyên số cũ; lệnh vẫn dừng thì chạy `git fetch --tags`.

4. **Viết lại bảng adoption, rồi mở PR vào `main`, check xanh hết thì merge.** Bảng có ghi số của caramos-ota nên số mới là phải viết lại, nếu không PR sẽ đỏ. Muốn biết bảng còn đúng không: `python3 -I tools/build/adoption/adoption_tables.py --check-inputs` (vài giây, không cần Docker). Commit số mới xong thì chạy `python3 -I tools/build/adoption/adoption_tables.py --write` (Docker, khoảng 15 tới 35 phút) và commit các file nó ghi. Gắn tag xong còn viết lại một lần nữa (bước 7).

5. **Đưa cả bộ lên PPA thử.** HEAD phải là commit vừa merge:

   ```bash
   git fetch origin && git switch --detach origin/main
   make -C packages/caramos-ota gpg-unlock
   make upload-test N=<n>
   ```

   - Lệnh chờ tới khi máy cài được cả bộ, có khi vài giờ. Bị ngắt thì chạy lại đúng lệnh đó. Ngày 24/12/2026, sáu gói gửi xong trong hơn 2 phút, dựng xong sau 15 phút, rồi phải đợi hơn 2 giờ nữa Launchpad mới ghi lại kho. Cần bản thử sớm thì thêm `TOGETHER=1`: lệnh gửi mọi gói một lượt rồi chờ một lần, thay vì chờ sau mỗi nhóm. Chỉ PPA thử nhận tùy chọn này. Lệnh tự gửi mọi gói với `urgency=high`, vì Launchpad dựng loại này trước: ngày 23/12/2026 gói `medium` phải chờ 12 tới 19 giờ. Gói `high` cũng có khi phải chờ: ngày 24/12, lượt gửi lúc 03:48 được dựng ngay, lượt gửi lúc 07:30 chờ hơn 3 giờ.
   - `N` lớn hơn mọi số thử đã dùng cho số gốc này. Với 1.7.0 là từ 4 trở lên: PPA chính còn `caramos-desktop 1.7.0~test3`.
   - Lệnh từ chối vì issue "Bản vá Cinnamon không còn áp được..." đang mở: sửa bản vá trước. Chỉ khi đã đọc issue và chắc nó không chạm tới bản này, mới chạy lại với `KNOWN_PATCH_ISSUE=<số issue>`.

6. **Kiểm trên VM có PPA thử.** VM cài từ ISO mới nhất, thêm `ppa:vietnamlinuxfamily/caram-os-test` làm nguồn thứ hai, rồi để lần kiểm hằng ngày mang bản thử về. Lệnh trong VM chạy bằng script copy vào (`packages/caramos-ota/tools/vm-dev.sh run <script>`), không gõ qua ssh. Bạn xem:
   - `apt-cache policy caramos-desktop caramos-ota` ra đúng `~test<n>` của lần này, lấy từ `caram-os-test`, và `dpkg --audit`, `systemctl --failed` không báo gì;
   - chính thay đổi ở bước 1 đã có trên máy.

7. **Gắn tag, rồi đưa bảng adoption vào `main`.** Bản sửa nóng cần ISO (như 1.7.0.1 sau một bản lỗi) thì thêm `ISO=1`. Quyết trước khi gắn tag: đã có `ota-x.y.z.n` thì lệnh không nhận `vx.y.z.n` nữa, muốn có ISO phải ra số mới. Lệnh hỏi bạn gõ lại số rồi mới gắn tag và push.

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
   git fetch origin --tags && git switch --detach vx.y.z    # hay ota-x.y.z.n; bản sửa nóng có ISO: vx.y.z.n
   make -C packages/caramos-ota gpg-unlock
   make upload-release VERSION=x.y.z.n
   ```

   - Lệnh chờ từng nhóm gói như ở bước 5, và hỏi gõ số hai lần: lúc đầu, và trước caramos-ota, gói tới mọi máy. caramos-ota đi được mọi ngày trong tuần, nhưng chỉ từ 8:00 tới 12:00 giờ Việt Nam. Trước lần hỏi thứ hai, bạn xem ticket, và xem lịch: không phát hành vào ngày trước lễ.
   - `ANY_HOUR=1` bỏ giới hạn giờ (không bỏ câu hỏi), chỉ cho bản sửa không chờ tới sáng được.
   - Một gói lẻ dựng hỏng trên PPA chính: số mới của nó đổi danh sách gói trong caramos-ota, nên cả bản cần số mới (1.7.0 thành 1.7.0.1). `caramos-desktop` hay caramos-ota dựng hỏng: xem "Chỉ dựng lại gói" bên dưới.

9. **(Chỉ bản bàn giao) Tăng tỷ lệ phát 5% → 25% → 100%** trên `/quan-tri`. Dòng 5% do lệnh ở bước 8 tạo trước khi tải lên. Mỗi nấc ít nhất 3 ngày, và chỉ lên khi trang thống kê không có báo cáo `failed` nào chưa rõ nguyên nhân. Xem cả `gave-up`: đó là máy đã ba lần khởi động mà không cài xong. Máy tự thử lại mỗi tuần một lần, nên con số này phải giảm dần; nó cứ tăng thì tìm nguyên nhân trước khi lên nấc.

10. **(Chỉ bản có ISO) Sửa README:** số phiên bản và link tải trong `README.md` và `README_EN.md`. Danh sách đủ: [release-version-tracking.md](release-version-tracking.md), mục "Tài liệu chính cần kiểm tra khi release".

11. **Landing** (repo `VN-Linux-Family/caramos-landing`): một mục `releaseNotes` trong `src/content.js`, cả tiếng Việt lẫn tiếng Anh. Bản có ISO: ảnh xem trước link với tên file mới, rồi `VERSION` trong `server/release.js` làm sau cùng, khi `python3 -I tools/release/ppa.py offers main caramos-ota` đã ra số mới. Bản sửa nóng không đổi `VERSION`, trừ bản sửa nóng có ISO (`ISO=1`): bản đó đổi như bản có ISO. Mở PR, merge, rồi `yarn deploy`: landing không tự deploy.

12. **Ghi chú ở nơi khác.** Bản sửa nóng không có ISO: thêm một dòng vào "What's new" trên trang GitHub Release của bản có ISO mới nhất. Bản có ISO, kể cả bản sửa nóng `ISO=1`: trang của tag `v…` mới chỉ có link tải và danh sách PR, nên thêm ghi chú phát hành vào đó. Cả hai đều dùng `gh release edit <tag> --notes-file <file>`; lệnh thay cả trang, nên file phải có cả phần đang có. Rồi đăng bài thông báo.

## Chỉ dựng lại gói

Launchpad dựng hỏng `caramos-desktop` hay caramos-ota mà trên máy không đổi gì: giữ số của bản, chỉ dựng lại.

```bash
make -C packages/caramos-ota prepare-rebuild PACKAGE=caramos-desktop REASON='một dòng: vì sao dựng lại'
```

Rồi làm bước 4 tới 8 với cùng số bản; `tag-release` tự đặt tag `ota-<số bản>-2`. Khi bảng adoption của bản đã vào `main`, các bảng đó là một thay đổi của `caramos-desktop`: dựng lại caramos-ota thì dựng lại cả `caramos-desktop`, chạy `prepare-rebuild` một lần cho mỗi gói. Gói khác dựng hỏng thì cần số mới.

## Dừng khẩn

Dùng khi có lỗi S1 ([qa.md](caramos-1.7-packages/qa.md), mục 1): máy không khởi động, không đăng nhập được, mất dữ liệu, hay caramos-ota hỏng. Báo chủ dự án ngay. Bản 2.x: làm theo [mục riêng của nó](#dừng-khẩn-một-bản-2x). Mỗi cách dưới đây làm xong trong 5 phút. Cách 2 chậm có tác dụng: hai lần đo trên PPA thử (23 và 24/12/2026) mất 87 và 35 phút, và máy kiểm tra trong lúc đó vẫn nhận bản lỗi.

**Cách 1: đặt 0%.** Làm cách này trước: máy có caramos-ota từ 1.7.0 trở lên nghe nó ngay ở lần kiểm kế tiếp. Máy dưới 1.7.0 không nghe số này. Khi phần lớn máy còn ở dưới 1.7.0 (lúc 1.7.0 vừa ra, và bản sửa ngay sau một lần gỡ 1.7.0), số 0% gần như không chặn được ai: báo chủ dự án để làm cách 2 ngay. Với 1.7.0 cũng đặt 0%, cho những máy đã hỏi.
1. Mở `https://caramos.vietnamlinuxfamily.net/quan-tri`, đặt số của bản (dạng `1.7.0.2`, không có `-0caramos1`) về 0. Chưa có dòng của bản đó thì tạo dòng mới. Dừng bản bàn giao thì đặt 0 cho **đúng số của bản bàn giao**, kể cả khi đã có bản sửa nóng mới hơn.
2. Mở `https://caramos.vietnamlinuxfamily.net/api/rollout?release=<số>` và thấy 0.

**Cách 2: gỡ caramos-ota khỏi PPA, chỉ khi chủ dự án bảo.** Cách này chặn mọi máy chưa nhận bản đó, ở bản nào cũng vậy, kể cả máy không nghe được số 0%. Đây là cách duy nhất chặn được máy dưới 1.7.0. Người làm đăng nhập Launchpad bằng tài khoản được phép tải lên PPA này:
1. mở `https://launchpad.net/~vietnamlinuxfamily/+archive/ubuntu/caram-os/+delete-packages`;
2. tìm `caramos-ota`, đánh dấu dòng của bản này và không dòng nào khác, ghi lý do, bấm "Request Deletion";
3. cứ hai phút chạy `python3 -I tools/release/ppa.py offers main caramos-ota` một lần, tới khi nó không còn in số của bản bị gỡ. Launchpad nói khoảng 20 phút, nhưng gói chỉ hết khi nó ghi lại kho: hai lần gỡ đo được mất 35 và 87 phút, còn gói mới hiện ra mất từ 31 phút tới 2 giờ 17 phút sau khi dựng xong;
4. chỉ khi lỗi nằm ở gói khác của bản: gỡ gói đó theo cách trên, **sau khi** caramos-ota đã hết, vì caramos-ota là gói kéo các gói kia về. `caramos-desktop` trước, rồi tới gói lẻ. Gói không có lỗi thì để nguyên: máy bị ngắt giữa chừng cần file của nó để tự sửa.

| Máy | Tới khi có bản sửa | Sau đó |
|---|---|---|
| chưa nhận bản đó, kể cả máy đã tải về | ở nguyên bản đang có; lần kiểm hằng ngày báo đã mới nhất; không hỏng gì | nhận thẳng bản sửa |
| đã có bản đó | giữ nó, cùng với lỗi; báo mọi người cách xử lý bằng thông báo trên `/quan-tri`, tới được mọi bản | nhận bản sửa ở lần kiểm kế tiếp |
| bị ngắt đúng lúc đang giải nén caramos-ota này | apt từ chối mọi lần cài, kể cả bản vá bảo mật | lần kiểm kế tiếp tự sửa |
| có người tự cài caramos-ota trên máy 1.x | apt không thấy gói nào trên PPA | như mọi khi |

**Sau đó, cả hai cách:** ra bản sửa với số mới càng sớm càng tốt (1.7.0 thành **1.7.0.1**), qua PPA thử như mọi bản, thêm `ANY_HOUR=1` khi không chờ tới sáng được. Bản có ISO mà landing đã trỏ tới: đặt ngay `VERSION` trong `server/release.js` của landing về bản cũ (PR, merge, `yarn deploy`), để nút tải không đưa ISO lỗi tới máy mới cài; ISO cũ vẫn còn trên R2, vì bản dựng của tag giữ ISO mà nút tải đang trỏ tới. Trang GitHub Release đánh dấu pre-release. Số đã gỡ không bao giờ được dùng lại. Không hoàn tác được việc gỡ; gỡ nhầm thì cũng sửa bằng số kế tiếp.

**Những máy mà số 0% không tới được.** Việc gỡ caramos-ota tới được máy 1, 3, 4, 7, 8 và 9.
1. Máy có caramos-ota dưới 1.7.0: không có cổng tỷ lệ, lấy bản mới nhất ngay.
2. Máy đã có caramos-ota bị dừng: giữ nó và chạy migration của nó.
3. Máy không bao giờ nghe được số 0%: lấy bản đó khi hết 14 ngày không có trả lời, có khi đúng hôm bản ra.
4. Người tự chạy apt, hay Trình quản lý cập nhật của Mint.
5. Gói lẻ nằm dở (`caramos-business`): apt kéo luôn bản đang có trên PPA.
6. Máy mà bộ gói CaramOS chỉ sửa được bằng bản sau: không cài được gì khác, kể cả bản vá bảo mật, tới khi có bản sửa.
7. Máy nghe 0% rồi quên (`rollout.json` hỏng hay bị xóa, đĩa đầy đúng hôm đó): lấy bản đó khi trang CaramOS không trả lời; trang trả lời lại thì lệnh dừng lại có tác dụng.
8. Máy có ổ đĩa đứng hơn 160 giây đúng lúc nghe số 0%.
9. Máy Linux Mint đang chuyển sang CaramOS bằng `caramos-convert`: file này lấy thẳng bản mới nhất trên PPA và không hỏi tỷ lệ. Gỡ trang, file và script một dòng xuống ngay ([mục riêng](#caramos-convert-file-deb-cho-máy-linux-mint)).

## Khi bản mới có lỗi

| Thấy lỗi lúc | Máy đang có | Làm gì |
|---|---|---|
| Trước khi gắn tag | chưa máy nào | Sửa bằng PR vào `main`, rồi làm lại bước 5 và 6 |
| Sau tag, trước khi caramos-ota lên PPA chính | ISO mới (bản có ISO); máy đang dùng có nhiều nhất là các gói lẻ | Số này đã mất: sửa ở số kế tiếp, kèm `ISO=1` nếu bản có ISO. Số đã mất là bản bàn giao thì đổi `HANDOVER_RELEASE` thành số kế tiếp. Landing đã đổi `VERSION` thì đặt lại bản cũ; trang GitHub Release đánh dấu pre-release. Gói đã lên PPA để nguyên; gói lẻ có lỗi S1 của chính nó thì gỡ như caramos-ota |
| caramos-ota đã lên PPA chính, lỗi S1 | máy bật lên từ lúc đó; máy còn lại trong khoảng một ngày | Dừng khẩn (ở trên). `VERSION` của landing về bản cũ ngay, để không ai cài bản lỗi và ISO cũ ở lại R2. Rồi bản sửa số mới: `git revert` đúng thay đổi gây lỗi, không revert commit merge; qua PPA thử, `ANY_HOUR=1`, `ISO=1` nếu bản lỗi có ISO |
| Như trên, lỗi S2 hay nhẹ hơn | như trên | Không gỡ gì: bản sửa số mới, qua PPA thử |

## Việc không bao giờ làm

- **Gỡ một gói khỏi PPA khi máy đang có nó,** trừ khi dừng khẩn như ở trên. Máy bị ngắt giữa lúc giải nén một gói cần file của gói đó trên PPA để tự sửa.
- **Không bao giờ đổi tên hiển thị của PPA trên Launchpad.** Máy ở bản cũ hơn 1.7.0 sẽ báo lỗi mỗi lần `apt-get update` và thôi nhận mọi bản cập nhật, kể cả bản sửa, cho tới khi có người gõ lệnh đồng ý trên từng máy. Lỡ đổi thì đặt lại đúng tên cũ.
- **Thêm gói vào `Depends` của caramos-ota,** hay thêm `Pre-Depends`, `Breaks`, `Conflicts`.

## So với 1.6.x

Danh sách của 1.6.x có 15 bước, của 1.7.x có 14 bước ngày 21/12, nay còn 12, đếm cùng một cách (qa.md, M1 mục 2): mỗi bước là một việc bạn phải làm và kiểm được kết quả; lần chờ nằm trong một lệnh thì thuộc bước của lệnh đó. Không còn: viết lại thay đổi thành migration, PR phát hành riêng, viết tay `RELEASE_HISTORY`, chờ Published (nay nằm trong `upload-test` và `upload-release`), kiểm lại trên VM sau PPA chính. Thêm: PPA thử (bước 5) và tăng tỷ lệ phát (bước 9). Danh sách 1.6.x nằm ở [commit 7c128214](https://github.com/VN-Linux-Family/CaramOS/blob/7c128214/docs/release-process.md); nó hết dùng từ khi caramos-ota 1.7.0 lên PPA, vì từ lúc ấy không phát hành 1.6.x được nữa.

## caramos-convert: file `.deb` cho máy Linux Mint

`caramos-convert` biến máy đang chạy Linux Mint 22.x thành CaramOS mà không cần cài lại. Người dùng tải một file từ trang CaramOS rồi mở lên. Gói này **không bao giờ lên PPA**: máy Mint chưa có PPA của CaramOS, nên để ở đó không ai thấy. Gói làm gì trên máy: [README của gói](../packages/caramos-convert/README.md).

**Khi nào được đưa ra.** Phải đủ cả năm điều, chưa đủ thì không đưa file hay trang nào lên:
- cổng GĐ3 đã đạt và đã ghi lại ([qa.md](caramos-1.7-packages/qa.md), mục 6), cùng ca TC-BOOT-04 với một Windows thật bên cạnh;
- workflow "caramos-convert, every cut" xanh ở đúng commit sẽ gắn tag: cắt điện ở mọi điểm của lần chuyển máy. Workflow này chỉ tự chạy khi có thay đổi đụng tới gói, nên trước khi phát hành phải tự xem;
- CaramOS 1.7.0 đã Published trên PPA chính, vì máy Mint tải các gói từ đó;
- chính file sắp phát đã chuyển xong một máy Mint 22.3 Cinnamon, với PPA chính chứ không phải PPA thử;
- chủ dự án đồng ý.

### Dựng file

1. **Đóng số rồi merge.** Trong một PR vào `main`, đổi `UNRELEASED` ở đầu `packages/caramos-convert/debian/changelog` thành `noble`. Không công cụ nào nhắc việc này: `prepare-release` và `tag-release` bỏ qua gói, vì nó không lên PPA. Merge xong, đợi "caramos-convert, every cut" và "PR checks" xanh ở đúng commit merge đó. Chưa gắn tag vội: tag chỉ đến ở bước 3, khi file đã thử xong.

   ```bash
   git fetch origin
   gh run list -R VN-Linux-Family/CaramOS --commit <commit merge> --json name,status,conclusion
   ```

2. **Dựng từ một clone sạch của đúng commit đó, rồi thử.** `make deb` chép cả thư mục đang làm việc, nên dựng ở chỗ đang sửa dở thì file chưa commit cũng lọt vào gói. Cần `make`, `dpkg-dev` và Docker, mất vài phút:

   ```bash
   git clone https://github.com/VN-Linux-Family/CaramOS.git caramos-convert-ra-mat
   cd caramos-convert-ra-mat
   git checkout --detach <commit merge>
   make -C packages/caramos-convert deb
   cd packages/caramos-convert/build
   sha256sum caramos-convert_<số phiên bản>_all.deb
   ```

   Chỉ phát đúng một file, `caramos-convert_<số phiên bản>_all.deb`; các file khác trong `build/` thì bỏ. Dựng một lần, thử trên máy Mint bằng file đó, rồi đưa chính file đó lên. Đừng dựng lại sau khi đã thử: công cụ dựng của Ubuntu có thể vừa đổi, và mã SHA-256 không còn khớp.

   Cũng trong clone đó, điền script của dòng lệnh một dòng bằng chính file vừa dựng, với địa chỉ mà file sẽ nằm trên trang:

   ```bash
   make -C packages/caramos-convert web URL='<địa chỉ của file>'
   ```

   Lệnh ghi `packages/caramos-convert/build/install-caramos-mint.sh`: bản mẫu `web/install-caramos-mint.sh` với số phiên bản, địa chỉ và mã SHA-256 của file. Nó từ chối file còn `UNRELEASED`, thiếu giá trị nào, hay địa chỉ không phải `https://` hoặc không kết thúc bằng đúng tên file. Muốn điền từ file nằm chỗ khác thì đặt đường dẫn của nó vào biến `WEB_DEB` của lệnh. Ai chạy bản mẫu chưa điền thì nó chỉ in một câu rồi dừng.

3. **Gắn tag riêng của gói,** khi file đó đã chuyển xong một máy Mint 22.3 và chủ dự án đã đồng ý. Gắn sớm hơn thì một lỗi lộ ra lúc thử làm mất luôn số phiên bản. Tag nằm ở đúng commit đã dựng file:

   ```bash
   git tag -a convert-<số phiên bản> -m 'caramos-convert <số phiên bản>' <commit merge>
   git push origin refs/tags/convert-<số phiên bản>
   ```

   Tag kiểu này không khởi động workflow nào (chỉ `build.yml` chạy theo tag, và chỉ với `v*`), không dựng ISO, và các công cụ đọc tag phát hành (`v…`, `ota-…`) đều bỏ qua nó. Đừng đặt tên là `v…` hay `ota-…`: `v…` dựng và phát ISO ngay.

4. **Đưa file, script và trang lên,** khi đã đủ năm điều ở trên. Chính file `.deb` và script vào thư mục `public/` của repo landing (`public/install-caramos-mint.sh`), bỏ file `.deb` cũ; số phiên bản, địa chỉ và mã vào `convertFile` của `src/convert-content.js`, `folder` là `https://caramos.vietnamlinuxfamily.net`. Lúc dựng trang, script hay file mà khác `convertFile` thì việc dựng dừng, và khi trang còn `'closed'` thì cả hai không được đưa lên. File không nằm trên R2 như ISO: nó nhỏ, và để cùng trang thì lên cùng lúc, gỡ cùng lúc. Địa chỉ ở dòng `wget` phải kết thúc bằng đúng tên file, `/caramos-convert_<số phiên bản>_all.deb`, không có gì đứng sau, kể cả khi địa chỉ đó chuyển hướng sang chỗ khác. `wget` đặt tên file theo địa chỉ được gõ vào: với địa chỉ kiểu `/tai/linux-mint` nó lưu thành `linux-mint`, và hai dòng sau không tìm thấy file. Xong thì chép đúng ba dòng trên trang ra một máy Mint, chạy từng dòng, và so mã với mã ở bước 2 và mã ghi trên trang. Cả ba phải giống nhau. Rồi trên một máy Mint khác, dán dòng lệnh một dòng của trang: cửa sổ "Chuyển sang CaramOS" phải mở ra.

### Lệnh cho người dùng terminal

Trang ghi dòng này trước tiên, là cách nhanh nhất:

```bash
curl -fsSL https://caramos.vietnamlinuxfamily.net/install-caramos-mint.sh | sudo bash
```

Script tải file `.deb`, tự so mã SHA-256 với mã ghi trong chính nó, hỏi `support.sh` của file đó xem máy có chuyển được không, cài file bằng apt rồi mở cửa sổ "Chuyển sang CaramOS" (máy không có màn hình thì hỏi ngay trong terminal). Nó **không bao giờ tự chuyển**: chương trình chuyển đổi luôn xem máy và chạy thử trên một bản sao trước, máy chỉ đổi khi người dùng đồng ý. Script không thêm PPA, không đụng nguồn phần mềm nào, không ghi `/etc/caramos-release`. Chạy lại lần hai thì không hại gì.

Trước đây tài liệu này cấm viết kiểu `curl … | sudo bash`. Chủ dự án đổi ngày 24/12/2026. Vì sao nay đủ an toàn: script tải qua https từ chính trang CaramOS, mã SHA-256 của gói nằm trong script nên máy tự so thay người dùng, không gì trên máy đổi trước khi người dùng đồng ý, và trang có đường dẫn để đọc script trước khi chạy. Phần còn lại vẫn là tin vào trang CaramOS, giống như khi tải file `.deb` về.

Bên dưới, trang vẫn ghi đúng ba dòng cho người muốn tự làm từng bước:

```bash
wget <địa chỉ của file>
sha256sum caramos-convert_<số phiên bản>_all.deb
sudo apt install ./caramos-convert_<số phiên bản>_all.deb
```

Trang phải có một câu giữa dòng hai và dòng ba: chỉ làm tiếp khi mã hiện ra giống hệt mã trên trang. `sha256sum` chỉ in mã, không tự so, nên dán cả ba dòng một lượt là cài luôn mà chưa ai so.

`install-caramos-ota.sh` ở đầu repo **không** dùng cho máy Mint, chỉ dành cho máy CaramOS cũ. Máy Mint đã chạy file đó thì `caramos-convert` từ chối.

### Khi nào phải ra bản mới

- **Mint có bản 22.x mới.** File cũ từ chối bản đó và bảo người dùng xem trang đã có gói mới hơn chưa. Máy 22, 22.1 và 22.2 cũng dừng theo, vì dữ liệu của Mint lúc đó dẫn chúng lên bản mới; file cũ chỉ còn chuyển được máy 22.3. Trang phải ghi rõ điều này ngay hôm đó. README của gói ghi rõ phải sửa những chỗ nào.
- **Khóa hay địa chỉ của PPA CaramOS đổi, hoặc của kho Lotus đổi.** File cũ mang khóa cũ nên không đọc được kho nữa. Gỡ file cũ khỏi trang ngay, đừng chờ bản mới.
- **Sửa lỗi của chính gói.**

CaramOS ra bản mới mà không có gì ở trên thì để nguyên file: nó luôn cài bản CaramOS mới nhất trên PPA.

**Khi một bản CaramOS bị dừng khẩn thì gỡ trang, file này và script một dòng xuống ngay.** Trong repo landing, đặt `CONVERT` trong `src/convert-content.js` về `'closed'` (đứng ở `main` mới nhất: `git switch main && git pull`, vì lệnh dưới đưa lên đúng những gì đang mở), rồi chạy:

```bash
yarn build && npx wrangler pages deploy dist --project-name caramos-landing --branch main
```

Trang đóng thì script và file không được đưa lên. **Phải có `--branch main`:** lệnh deploy có sẵn của repo đó lấy tên nhánh đang đứng, nên chạy từ nhánh sửa thì chỉ ra một bản xem trước, còn trang thật vẫn mở. Rồi mở PR cho thay đổi đó, để lần deploy sau từ `main` không mở trang lại. Xong thì nhìn tận nơi, cả bốn địa chỉ phải trả về 404:

```bash
for name in linux-mint/ en/linux-mint/ install-caramos-mint.sh caramos-convert_<số phiên bản>_all.deb; do
  curl -s -o /dev/null -w "%{http_code} $name\n" "https://caramos.vietnamlinuxfamily.net/$name"
done
```

`caramos-convert` lấy thẳng bản mới nhất trên PPA và không hỏi tỷ lệ phát, nên đặt 0% không chặn được: máy Mint nào chuyển đúng lúc đó sẽ nhận bản lỗi. Đưa trang và file trở lại khi bản sửa đã Published. File mà ai đó đã tải về từ trước thì chỉ dừng được bằng cách gỡ gói khỏi PPA (cách 2 của [Dừng khẩn](#dừng-khẩn)).

Bản mới có số riêng trong changelog của gói, tag `convert-…` riêng, và đi lại đủ bốn bước trên. Trang chỉ để một file, bản mới thay bản cũ. **Mỗi file mới thì điền lại script**: mã SHA-256 trong script cũ không khớp file mới, nên script cũ từ chối cài.

### Trang CaramOS phải có gì

Trang tên "Đang dùng Linux Mint?". Trang này làm ở repo landing, không làm ở đây. **Chưa có lời đồng ý của chủ dự án thì không trang nào khác dẫn tới nó.**

- **Máy nào chuyển được:** Linux Mint 22, 22.1, 22.2, 22.3, bản Cinnamon hoặc Xfce. Máy nào không và vì sao: theo bảng trong README của gói. Người đó nên làm gì: câu chữ hai thứ tiếng có sẵn trong hàm `caramos_convert_refusal` của `packages/caramos-convert/support/support.sh`. Phần này phải đủ, vì khi gói từ chối, thông báo nói lý do chỉ hiện khoảng 5 giây; sau đó người dùng phải tìm trong khay thông báo (mới thấy trên bản Cinnamon) hoặc bấm "Chi tiết" ở cửa sổ cài gói.
- **Cần tải bao nhiêu, cần trống bao nhiêu:** lấy số đo trên máy thật ở GĐ3. Ghi riêng cho Mint 22, 22.1 và 22.2, vì các máy này phải lên 22.3 trước nên tải nhiều hơn hẳn. Kể luôn những gói của Mint mà ba bản đó mất khi lên 22.3 (như `synaptic`, `gdebi`, `apturl`): đó là việc của chính bản nâng cấp Mint, và chương trình cũng báo trước khi hỏi.
- **Dòng lệnh một dòng, kèm đường dẫn đọc script trước khi chạy; rồi file, mã SHA-256 của nó, và ba dòng lệnh ở trên.** Người mở file bằng chuột sẽ gặp Captain, riêng Mint 22 là GDebi. Người cài qua ssh thì gõ thêm `sudo caramos-convert` để được hỏi ngay trong terminal.
- **Nguyên văn hướng dẫn quay lại Linux Mint,** cả tiếng Việt lẫn tiếng Anh. Người có máy không lên màn hình chính, hay đã khôi phục bản sao Timeshift, không còn file nào trên máy để đọc. Đừng chép thẳng `data/cach-quay-lai.txt`, vì đó là bản mẫu, còn các dòng đánh dấu như `@MOVES@`. Lấy chữ bằng lệnh này, chạy trong clone ở bước 2:

  ```bash
  PYTHONPATH=packages/caramos-convert/src python3 -B -c 'from caramos_convert import way_back; print(way_back.text([]), end="")'
  ```

  Chữ này không có bước trả lại kho phần mềm riêng của từng máy. Trang thêm một câu ở cách 3: nếu máy còn file `/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt` thì làm theo file đó, vì lệnh cho đúng máy của bạn nằm trong đó.

App Center không phải làm gì: máy Mint không có App Center, còn trên CaramOS thì gói bị từ chối. caramos-ota cũng không phải làm thêm gì.

## CaramOS 2.x: những chỗ làm khác

| | CaramOS 1.x | CaramOS 2.x |
|---|---|---|
| Linux Mint, Ubuntu | 22.3, `noble` | 27, `resolute` |
| Nhánh để merge và gắn tag | `main` | `caramos-2.0` |
| ISO | GitHub dựng khi có tag `v*` | dựng trên máy của mình trước khi gắn tag |
| Thêm vào `make tag-release` | | `MAIN_TAKES=resolute HOME_ISO=<thư mục có hai ISO>` |
| Thêm vào `make upload-release` | | `MAIN_TAKES=resolute` |

Bảng này chỉ để đọc. Các lệnh và workflow lấy nhánh, series và số Mint từ một chỗ duy nhất, `caramos_ota/series.py`; cần đổi thì đổi ở đó. Số không hợp với nhánh, series hay Linux Mint thì `make tag-release` từ chối. Nếu tag vẫn lên được GitHub bằng cách khác, việc đầu tiên của `build.yml` dừng lại trước khi dựng hay đăng bất cứ thứ gì.

### Các bước

Làm theo 12 bước của 1.7.x ở đầu trang. Những chỗ khác:

- **Bước 4, đóng số.** PR vào `caramos-2.0`. Nhánh này phải nhận `main` trước, bằng merge ([caramos-2.0/README.md](caramos-2.0/README.md)). Với 2.0.0, PR đóng số xóa luôn `packages/caramos-ota/series/resolute/TRIAL`: còn tệp đó thì PPA chính không nhận gói nào của 2.x.
- **Bước 5, PPA thử.** Đứng ở `origin/caramos-2.0` thay cho `origin/main`. Lệnh `make upload-test` giữ nguyên. Lần kiểm bản vá Cinnamon hằng ngày chỉ chạy trên `main`, nên với 2.x phải tự bấm chạy, sau khi merge và trong vòng 24 giờ trước bước 5, rồi lại trước bước 7 và 8. Trước bước 7, mọi check theo đường dẫn cũng phải xanh trên đúng commit: check nào chưa chạy thì lệnh từ chối và in sẵn câu lệnh để chạy nó.

  ```bash
  gh workflow run cinnamon-patches.yml -R VN-Linux-Family/CaramOS --ref caramos-2.0
  ```

- **Bước 7, gắn tag.** Phải có hai ISO trước khi gắn tag, kể cả khi bản đó không đưa ISO cho ai: GitHub chưa dựng ISO 2.x, nên không có bản dựng nào khác để tin. Làm theo mục "ISO dựng trên máy của mình" ngay dưới đây. Sau tag không phải viết lại bảng adoption, vì bảng chỉ ghi các bản 1.x.
- **Bước 8, PPA chính.** Làm bước này trước khi đưa ISO lên mạng, để máy cài từ ISO mới có sẵn gói mà cập nhật; gói dựng hỏng thì cũng chưa có ISO nào mang số đã mất. Lúc này `build.yml` của tag đang đỏ: lệnh chỉ nhắc, không dừng. Từ commit của tag:

  ```bash
  make upload-release VERSION=2.y.z MAIN_TAKES=resolute
  ```

- **Bước 9, tỷ lệ phát.** Không lệnh nào tạo dòng 5% cho 2.x, và bản không có dòng là mở cho mọi máy. 2.0.0 không cần dòng nào, vì lúc đó chỉ máy cài mới và máy dùng thử nhận được. Từ 2.0.1, muốn phát dần thì tự tạo dòng 5% trên `/quan-tri` **trước** bước 8.
- **Bước 11, landing.** 2.x có công tắc riêng, trong `server/two.js`: điền ngày, cỡ và SHA-256 của hai ISO, rồi đổi `CARAMOS_2` thành `'open'`. Bản 2.x sau đó thì đổi số, cỡ và SHA-256 ở cùng chỗ. `VERSION` ở `server/release.js` vẫn là số của bản 1.7 đang phát, không đổi sang 2.x: nhờ vậy `/tai/1.7/cinnamon` và `/tai/1.7/xfce` vẫn đưa ISO 1.7 cho máy không lên được 2.x. Thông báo trên máy 1.x gửi sau cùng, khi đã xem trang đúng.
- **Bản 1.7.x ra sau 2.0.0 không được thành "Latest" trên GitHub.** `build.yml` tự lo việc này. Tag trên một commit chưa có đoạn đó thì sửa bằng tay sau khi bản dựng xong: `gh release edit v2.y.z -R VN-Linux-Family/CaramOS --latest`.
- **Có lỗi trước khi gắn tag.** Sửa bằng PR vào `caramos-2.0`, làm lại bước 5 và 6, rồi dựng lại hai ISO.

### ISO dựng trên máy của mình

ISO cũng có thể dựng trên máy của mình thay cho GitHub. Bản 2.x hiện làm cách này. Bản 1.x thêm `HOME_ISO=` thì cũng được. Tag ghi SHA-256 của hai ISO; từ lúc đó chỉ đúng hai file ấy là bản phát hành.

1. **Dựng cả hai bản, từ một clone sạch ở đúng commit sẽ gắn tag.** Phải là clone, không phải `git worktree`: bản dựng ghi commit vào ISO, và trong Docker nó không đọc được `.git` của một worktree. Biến `CARAMOS_BUILD_PPA` trong lệnh dưới đây cho bản dựng lấy các gói lẻ (fcitx5, Veyon, plugin Xfce...) từ PPA thử, nên bước 5 phải xong trước. PPA chính chỉ nhận gói sau khi có tag, nên lúc này nó chưa có các gói của bản mới; với 2.0.0 nó chưa có gì cho 26.04 và bản dựng sẽ dừng. Biến này chỉ có tác dụng lúc dựng: máy cài từ ISO vẫn cập nhật từ PPA chính.

   ```bash
   git clone --recurse-submodules -b caramos-2.0 https://github.com/VN-Linux-Family/CaramOS.git caramos-iso
   cd caramos-iso && git status --short        # không in gì
   CARAMOS_BUILD_PPA=test MINT_VERSION=27 MINT_EDITION=cinnamon make docker-release VERSION=2.y.z
   CARAMOS_BUILD_PPA=test MINT_VERSION=27 MINT_EDITION=xfce make docker-release VERSION=2.y.z
   ```

2. **Kiểm hai ISO,** từ repo đang đứng ở commit đó (`../caramos-iso` là clone ở trên). Lệnh chỉ đọc. Nó so commit, số phiên bản, bản Mint, các gói và các tệp trong ISO với commit:

   ```bash
   python3 -I tools/release/home_iso.py check ../caramos-iso 2.y.z
   ```

   Clone có tệp khác với commit thì lệnh từ chối và nói có mấy tệp. Khi các tệp đó là cố ý, thêm `--local-changes <số tệp>`, và ở bước sau thêm `HOME_CHANGES=<số tệp>`. ISO nào cũng ghi con số này trong `.disk/caramos-build`.

3. **Gắn tag** (thêm `ISO=1` cho bản sửa nóng có ISO). Lệnh tự kiểm lại hai ISO:

   ```bash
   make tag-release VERSION=2.y.z MAIN_TAKES=resolute HOME_ISO=../caramos-iso
   ```

4. **Đưa hai ISO lên R2,** chỉ khi tag là `v…`. Bản 2.x thì làm sau khi `make upload-release` đã xong. Khóa nằm ngoài repo, trong `~/.config/caramos-r2.env`, quyền 600. Bị ngắt thì chạy lại đúng lệnh đó; file đã có thì lệnh không gửi nữa:

   ```bash
   python3 -I tools/release/home_iso.py r2 ../caramos-iso 2.y.z
   ```

5. **Để GitHub làm phần còn lại.** `build.yml` của tag đỏ vì lúc gắn tag R2 chưa có ISO: đúng như vậy, chưa có gì lên mạng. Chạy lại phần đỏ. Nó lấy ISO từ R2, so SHA-256 với tag, rồi đưa lên SourceForge và tạo trang GitHub Release:

   ```bash
   gh run list -R VN-Linux-Family/CaramOS --workflow build.yml --branch v2.y.z -L 1
   gh run rerun <số của lần chạy> -R VN-Linux-Family/CaramOS --failed
   ```

Trên R2, mỗi ISO có file checksum mang tên của nó, `CaramOS-<số>-<bản>-amd64.iso.sha256`. Hai tên cũ `SHA256SUMS` và `SHA256SUMS-xfce` ở đó chỉ dành cho 1.x, nên bản 2.x không ghi đè. Trang GitHub Release và SourceForge có chỗ riêng cho từng bản và giữ tên cũ.

### Dừng khẩn một bản 2.x

Bản 2.x lên máy theo ba đường: lần kiểm hằng ngày của máy 2.x, ISO, và lời mời nâng cấp trên máy 1.7. Đóng cả ba, theo thứ tự này. Máy 1.7 không nhận lời mời thì không bị gì: PPA để gói của hai dòng ở hai chỗ riêng.

1. **Tắt lời mời nâng cấp.** Mở `https://caramos.vietnamlinuxfamily.net/quan-tri`, mục "Lời mời lên CaramOS 2", bấm "Tắt hết: không ai thấy lời mời". Không có nút đó thì lời mời đang tắt sẵn. Máy hỏi lại ngay trước khi bắt đầu nâng cấp; máy đã bắt đầu thì làm tiếp tới hết. Việc nâng cấp không hỏi tỷ lệ phát, nên số 0% ở bước 2 không thay được bước này. Kiểm lại, phải thấy `"look":false,"volunteers":false,"percent":0`:

   ```bash
   curl -s 'https://caramos.vietnamlinuxfamily.net/api/upgrade-offer?to=2'
   ```

2. **Đặt 0% cho đúng số của bản,** cũng trên `/quan-tri`. Bản 2.x thường chưa có dòng nào, nên phải tạo dòng mới. Không có dòng nghĩa là mở cho mọi máy, vì vậy đừng xóa dòng này khi chưa có bản sửa. Kiểm lại, phải thấy `"percent":0`:

   ```bash
   curl -s 'https://caramos.vietnamlinuxfamily.net/api/rollout?release=2.y.z'
   ```

3. **Đưa nút tải về bản cũ.** Đang có thông báo về 2.x trên máy 1.x thì tắt trước, ở `/quan-tri`. Rồi trong landing, đổi `CARAMOS_2` ở `server/two.js` thành `'stopped'`, PR, merge, `yarn build` và `npx wrangler pages deploy dist --project-name caramos-landing --branch main`. `VERSION` và `KEPT` để nguyên. Nút tải trở về bản 1.7, còn `/tai/1.7` vẫn mở. Kiểm lại, `location` phải là ISO 1.7:

   ```bash
   curl -sI https://caramos.vietnamlinuxfamily.net/tai/cinnamon | grep -i '^location'
   curl -sI https://caramos.vietnamlinuxfamily.net/tai/xfce | grep -i '^location'
   gh release edit v2.y.z -R VN-Linux-Family/CaramOS --prerelease
   ```

4. **Chỉ khi chủ dự án bảo: gỡ caramos-ota khỏi PPA,** theo cách 2 của mục "Dừng khẩn". PPA có cả hai dòng, nên chỉ đánh dấu dòng có Series là **Resolute** và đúng số 2.y.z. Dòng Noble là của mọi máy 1.7. Lệnh để xem gói đã hết chưa có thêm chữ `resolute`; lệnh thứ hai vẫn phải in số của bản 1.7:

   ```bash
   python3 -I tools/release/ppa.py offers main caramos-ota resolute
   python3 -I tools/release/ppa.py offers main caramos-ota noble
   ```

5. **Ra bản sửa từ `caramos-2.0`** với số kế tiếp, 2.0.0 thành 2.0.0.1: `git revert` đúng thay đổi gây lỗi, rồi làm bước 3 tới 8. ISO lỗi thì thêm `ISO=1` cùng `HOME_ISO=` khi gắn tag. Bản sửa lên PPA chính rồi mới đổi `CARAMOS_2` về `'open'` với số và SHA-256 mới, và sau cùng mới mở lời mời.
