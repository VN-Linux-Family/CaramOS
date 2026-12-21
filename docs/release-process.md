# Các bước phát hành CaramOS: 1.6.x và 1.7.x

Tài liệu này ghi lại từng bước đưa một thay đổi tới máy người dùng, theo hai cách:

- **1.6.x:** cách đang làm trên `main`. Một thay đổi được viết vào hook dựng ISO, rồi viết lại thành migration của caramos-ota.
- **1.7.x:** cách mới. Các tùy biến nằm trong gói `.deb` dựng từ `packages/caramos-desktop` ([thiết kế](caramos-1.7-packages/design.md), mục 4.8 và 4.9).

Hai danh sách được viết cạnh nhau để so, theo tiêu chí M1 mục 2 trong [qa.md](caramos-1.7-packages/qa.md): danh sách 1.7.x phải ngắn hơn.

**Cả hai danh sách tính cho cùng một việc:** sửa một chỗ cấu hình hay giao diện, rồi đưa nó tới máy người dùng như một bản sửa nóng `x.y.z.n`. Bước nào chỉ có ở bản phát hành `x.y.z` (bản có ISO) thì ghi rõ.

**Cách đếm bước:** mỗi bước là một việc người làm phải làm và kiểm được kết quả. Một bước có thể gồm vài lệnh. Hai bên đếm cùng một kiểu:
- lệnh chạy tay chỉ để thấy lỗi sớm, mà CI cũng chạy lại trên PR, được gộp vào bước test hay bước đóng số, không tính thành bước riêng. Ví dụ: `check-release` và bản dựng giống Launchpad nằm trong bước 6 của 1.6.x, `lp-build` nằm trong bước 2 của 1.7.x;
- "mở PR, check xanh thì merge" là một bước;
- "chờ hai bản dựng ISO của `main` xanh, rồi gắn tag" là một bước;
- "dựng gói nguồn, mở khóa chìa ký, tải lên" là một bước.

Lệnh `make -C ...` chạy từ thư mục gốc của repo.

## Việc chung của hai cách (không tính vào số bước)

Những việc này chỉ làm khi bản phát hành có chúng, và làm giống nhau ở cả hai cách:

- **App Center.** Repo riêng, có version riêng, phát hành bằng `make -C packages/caramos-app-center release VERSION=y` rồi push tag (AGENTS.md, mục App Center). App Center tới mọi máy qua lần kiểm OTA hằng ngày, nên một bản App Center mới cũng đi kèm một số CaramOS `x.y.z.n` và ghi chú như một bản sửa nóng.
- **Các gói khác trên PPA** (plugin Xfce, caramos-business, các gói dựng lại `+caramos`). Gói nào bản caramos-ota mới cần thì phải lên PPA và ở trạng thái Published trước caramos-ota. Từ GĐ4a, lệnh tăng số phiên bản ghi số của các gói này vào danh sách gói của bản phát hành (thiết kế 4.1.3).

## 1.6.x: hook cộng migration

Đây là cách làm thật tới bản 1.5.4.12, và vẫn là cách của 1.6.x trên `main` cho tới khi phát hành 1.7.0. Nguồn: AGENTS.md (CI/CD, cấu hình version), [release-version-tracking.md](release-version-tracking.md), `packages/caramos-ota/Makefile`, `.github/scripts/launchpad-like-build.sh`, `.github/workflows/pr-checks.yml` và `.github/workflows/build.yml`.

### Làm thay đổi

1. **Sửa cho ISO mới.** Sửa hook `config/hooks/live/NNNN-ten.hook.chroot` hoặc file trong overlay `config/includes.chroot/`. Chỉ sửa ở đây thì máy đã cài không bao giờ nhận được thay đổi.

2. **Viết lại thay đổi đó thành migration cho máy đã cài.** Thêm thư mục mới `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota_update/migrations/YYYYMMDDHHMMSS_slug/`, gồm `manifest.json` (schema 2) và `migration.py`, kèm test trong `packages/caramos-ota/tests/`.
   - Lúc dựng ISO, `scripts/ota_bootstrap.sh` cũng chạy mọi migration trong rootfs. Vì vậy hook và migration phải cho ra cùng một kết quả.

3. **Chạy test trên máy mình.**

   ```bash
   make -C packages/caramos-ota validate
   cd packages/caramos-ota && PYTHONPATH=usr/lib/python3/dist-packages python3 -m unittest discover -s tests
   ```

   Không bỏ `PYTHONPATH`: máy dev có thể có sẵn một `caramos_ota` cũ trong `/usr/lib/python3/dist-packages`, và test sẽ nạp nhầm bản đó.

4. **Thử trên VM cài từ bản mới nhất:** `make -C packages/caramos-ota vm-e2e`. Lệnh này đưa VM về snapshot sạch, cài `.deb` vừa dựng, chạy test dòng lệnh rồi lấy log về. Cách dựng VM lần đầu: `packages/caramos-ota/VM_DEV_WORKFLOW.md`.

5. **Mở PR vào `main`, check xanh hết thì merge.** `pr-checks.yml` chạy test và migration của caramos-ota, dựng `.deb` bằng root như lúc dựng ISO, dựng gói nguồn giống Launchpad, chạy test App Center, dựng các gói khác và kiểm cú pháp script dựng ISO.

### Đóng bản phát hành

6. **Đóng số phiên bản và kiểm lại,** trên một nhánh phát hành:

   ```bash
   make -C packages/caramos-ota prepare-release VERSION=x.y.z.n
   make -C packages/caramos-ota check-release VERSION=x.y.z.n
   d=$(mktemp -d) && git archive HEAD packages/caramos-ota | tar -x -C "$d" && .github/scripts/launchpad-like-build.sh "$d"
   ```

   `prepare-release` ghi số mới vào bốn chỗ:
   - `CARAMOS_VERSION` trong `scripts/config.sh`;
   - `PRODUCT_VERSION` trong `caramos_ota/release_metadata.py`;
   - `TOOL_VERSION` trong `caramos_ota/constants.py`;
   - mục `x.y.z.n-0caramos1` ở đầu `packages/caramos-ota/debian/changelog`.

   Mục changelog lệnh này tạo ra chỉ có hai dòng chung chung. Các dòng nói bản này sửa gì thì phải tự viết thêm. Trên nhánh `caramos-1.7-packages`, lệnh này ghi thêm changelog của `caramos-desktop`; 1.6.x không dùng tới gói đó.

   Hai lệnh sau là phần kiểm, chạy trên commit của nhánh phát hành:
   - `check-release` kiểm bốn chỗ trên đã đúng số, và changelog đúng là `x.y.z.n-0caramos1`.
   - `launchpad-like-build.sh` dựng gói nguồn trong container `ubuntu:24.04`, giống máy dựng của Launchpad: không có `python3-gi`, `HOME=/sbuild-nonexistent`, `LANG` và `LC_ALL` là `C.UTF-8`, dựng trong một thư mục sâu. Mỗi điều kiện này đã từng làm hỏng một bản dựng trên PPA. Trên `main`, container của script này vẫn có mạng; bản không có mạng nằm trên nhánh `caramos-1.7-packages` từ ngày 20/12.
   - Job `ota-launchpad` của PR checks chạy đúng bản dựng này trên PR phát hành, và PR phải xanh mới merge được, tức là trước khi gắn tag. Chạy tay chỉ để thấy lỗi sớm hơn. Trước ngày 13/12 chưa có job này, nên có lần lỗi chỉ lộ ra sau khi đã gắn tag (bản 1.5.4.4, ngày 5/12).

7. **Thêm mục `RELEASE_HISTORY` bằng tay.** Mục mới nằm trên cùng của `RELEASE_HISTORY` trong `packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_metadata.py`. Mỗi mục gồm số phiên bản, tiêu đề và các dòng ghi chú, viết cả tiếng Việt lẫn tiếng Anh.
   - Trung tâm cập nhật hiện mỗi mục thành một dòng.
   - `prepare-release` chỉ sửa `PRODUCT_VERSION`, không thêm mục này. Quên mục này thì trong Trung tâm cập nhật, bản đó không có dòng nào của riêng nó.

8. **Mở PR phát hành** (`[build] CaramOS x.y.z.n: ...`), check xanh hết thì merge.

9. **Chờ hai bản dựng ISO của `main` xanh, rồi gắn tag.**

   ```bash
   gh run list -R VN-Linux-Family/CaramOS --workflow build.yml --branch main --event push -L 1 --json headSha,status,conclusion
   ```

   - `headSha` phải đúng là commit sẽ gắn tag, và `conclusion` phải là `success`. Lỗi hạ tầng (Launchpad 503, mirror) thì chạy lại bằng `gh run rerun <id> --failed`; lỗi thật thì sửa bằng PR rồi chờ bản dựng mới của `main`.
   - Bản sửa nóng: `git tag -a ota-x.y.z.n -m "CaramOS x.y.z.n"`, rồi `git push origin ota-x.y.z.n`. Không workflow nào chạy theo tag `ota-*`.
   - Bản có ISO: tag `vx.y.z`. `build.yml` dựng hai ISO (Cinnamon, Xfce) bản release, đưa lên R2 và SourceForge, rồi tạo trang GitHub Release.

10. **Dựng gói nguồn từ một clone sạch của tag, rồi tải lên PPA.**

    ```bash
    make -C packages/caramos-ota source
    make -C packages/caramos-ota gpg-unlock
    make -C packages/caramos-ota upload
    ```

    - `make source` gói nguyên cây làm việc. Chạy trong cây đang làm dở thì file chưa commit cũng lọt vào gói, nên phải dùng clone sạch.
    - `gpg-unlock` hỏi mật khẩu của chìa ký. Có thể lấy mật khẩu từ file mật khẩu, nhưng không bao giờ in nó ra màn hình hay ghi vào log.
    - `upload` ký file `.changes` bằng `debsign`, rồi `dput ppa:vietnamlinuxfamily/caram-os`.

11. **Chờ Launchpad dựng xong và Published.** Thường mất từ một tới vài giờ; có lần hơn 12 giờ vì Launchpad tồn việc. Theo dõi qua API của Launchpad (`getPublishedSources`, `getBuildRecords`) hoặc file `Packages.xz` của PPA.
    - Máy người dùng chỉ nhận bản mới sau bước này.
    - Khi đã Published, caramos-ota tới mọi máy trong vòng một ngày. Không có cách nào cho bản mới tới từ từ, hay dừng lại giữa chừng.

12. **Kiểm lại trên VM bằng bản thật từ PPA.** Trên VM cài từ bản mới nhất, chạy `sudo caramos-ota --upgrade --yes`, cũng là lệnh Trung tâm cập nhật chạy. Lệnh này phải nằm trong một file script copy vào VM (`packages/caramos-ota/tools/vm-dev.sh run <script>`), không gõ thẳng qua ssh. Kiểm máy lên đúng số, migration mới đã chạy, và chính thay đổi đã có trên máy.

### Ghi chú phát hành

13. **(Chỉ bản có ISO) Sửa README.** Đổi số phiên bản và link tải trong `README.md` và `README_EN.md`. Danh sách đủ các file cần xem: [release-version-tracking.md](release-version-tracking.md), mục "Tài liệu chính cần kiểm tra khi release".

14. **Landing** (repo `VN-Linux-Family/caramos-landing`):
    - thêm một mục `releaseNotes` trong `src/content.js`, cả tiếng Việt và tiếng Anh;
    - bản có ISO thì đổi thêm `VERSION` trong `server/release.js` và ảnh xem trước link. Ảnh mới phải có tên mới trong `public/assets/`;
    - bản sửa nóng **không** đổi `server/release.js`: link tải ISO dùng số này;
    - mở PR, merge, rồi `yarn deploy`. Landing không tự deploy khi push.

15. **Ghi chú ở các nơi khác.** Với bản sửa nóng, thêm một dòng vào phần "What's new" trên trang GitHub Release của bản `vx.y.z` đang có (`gh release edit <tag> --notes-file <file>`). Rồi đăng bài thông báo.

### Chỗ tài liệu cũ khác cách làm thật

- **`make release` không phải là cách làm thật.**
  - Tài liệu ghi `make release VERSION=...`: AGENTS.md ghi "`make release VERSION=1.5.2.1` ... và không dựng ISO", còn [release-version-tracking.md](release-version-tracking.md) ghi `cd packages/caramos-ota` rồi `make release VERSION=x.y.z`.
  - Ở thư mục gốc, `make release` đóng số rồi dựng ISO ngay trên máy bằng `sudo ./build.sh --release`, trái với "không dựng ISO".
  - Trong `packages/caramos-ota`, `make release` làm một mạch: đóng số, test, dựng gói, mở khóa chìa ký, tải lên PPA. Nó chạy từ cây làm việc, trước khi có PR phát hành và tag.
  - Cách làm thật tách ra thành các bước 6 tới 10 ở trên. Lý do: commit phát hành phải qua PR có check, hai bản dựng ISO của `main` phải xanh trước khi gắn tag, và gói nguồn phải dựng từ clone sạch.
- **`RELEASE_HISTORY` không có trong tài liệu cũ.** [release-version-tracking.md](release-version-tracking.md) chỉ kể hai việc của `tools/prepare-release.py`: ghi `PRODUCT_VERSION` và ghi mục changelog. Thật ra nó còn ghi `scripts/config.sh` và `constants.py`. Tài liệu đó cũng không nhắc tới bước 7.
- **Bản dựng giống Launchpad ở bước 6 trước đây làm bằng tay:** giải nén `.tar.xz` của gói nguồn ra ngoài repo rồi chạy test với `gi` bị chặn. Từ ngày 13/12, `launchpad-like-build.sh` làm việc đó trong container, và PR checks cũng chạy nó.

## 1.7.x: gói `.deb`

Đây là thiết kế 4.9 viết thành lệnh. Lệnh nào đã có thì ghi ra; bước nào chưa có lệnh thì làm như thiết kế mô tả, kèm giai đoạn (GĐ) sẽ làm ra nó.

Ngày 20/12/2026 (GĐ1) đã có:
- `make -C packages/caramos-ota prepare-release` đóng số cho cả caramos-ota lẫn `caramos-desktop`;
- `make -C packages/caramos-desktop test` và `lp-build`;
- `make -C packages/caramos-desktop upload-test N=<n>`.

Ba điều cần biết trước:
- **Trước 1.7.0 (GĐ1 tới GĐ4a)** chỉ làm bước 1, 2, 5 rồi 6 tới 8, với PR vào nhánh `caramos-1.7-packages`. Không gắn tag, không gì lên PPA chính, và 1.6.x vẫn phát hành từ `main` theo cách cũ.
  - **Bỏ bước 3 và 4.** Merge một commit đã đóng số vào nhánh sẽ đặt số của bản phát hành lên nhánh trước khi phát hành: số đó được ghi vào changelog của caramos-ota và vào `CARAMOS_VERSION` trong `scripts/config.sh`, nên ISO dựng từ nhánh cũng mang số đó.
  - Bản thử không cần đóng số: `packages/caramos-desktop/debian/changelog` đã ở `1.7.0-0caramos1`, nên `upload-test N=<n>` chạy được ngay.
  - Muốn thử cả bước đóng số thì làm trên một nhánh nháp, mở PR để chạy check rồi đóng PR, không bao giờ merge.
- **Từ 1.7.0 tới khi bàn giao đạt 100% (GĐ4b),** máy 1.x vẫn chạy migration. Vì vậy mỗi thay đổi còn phải viết thêm một migration đánh dấu "superseded by package", giống bước 2 của 1.6.x (thiết kế 4.5 và mục 6). Danh sách dưới đây là danh sách sau khi bàn giao xong.
- **Ở GĐ1 các gói chưa mang file mặc định nào.** GĐ2 mới chuyển cấu hình vào gói.

### Làm thay đổi

1. **Sửa nguồn gói, ở một chỗ duy nhất:** `packages/caramos-desktop/`. Thư mục này dựng sáu gói: `caramos-desktop-cinnamon`, `caramos-desktop-xfce`, `caramos-settings-common`, `caramos-settings-cinnamon`, `caramos-settings-xfce` và `caramos-branding`. Không còn hook, overlay hay migration nào phải sửa kèm (M1 mục 1).

2. **Chạy test và dựng giống Launchpad trên máy mình.**

   ```bash
   make -C packages/caramos-desktop test
   make -C packages/caramos-desktop lp-build
   ```

   - `test` dựng các `.deb` vào `dist/`, rồi cài và gỡ chúng trong một fake root, không cần root, kèm kiểm `DPKG_ROOT` trong script của gói.
   - `lp-build` dựng commit HEAD giống Launchpad bằng `.github/scripts/launchpad-like-build.sh`, không có mạng, rồi chạy lintian. Nó dựng HEAD, nên phải commit trước khi chạy. Đây cũng là phần chạy tay để thấy lỗi sớm, như phần kiểm ở bước 6 của 1.6.x; CI chạy lại trên PR.

3. **Đóng số phiên bản bằng một lệnh,** trong cùng nhánh với thay đổi (từ 1.7.0):

   ```bash
   make -C packages/caramos-ota prepare-release VERSION=x.y.z.n
   make -C packages/caramos-ota check-release VERSION=x.y.z.n
   ```

   - Lệnh này ghi bốn chỗ của caramos-ota như bước 6 của 1.6.x, và thêm mục `x.y.z.n-0caramos1` vào `packages/caramos-desktop/debian/changelog`. `check-release` kiểm lại cả hai changelog.
   - Ghi chú của bản phát hành viết vào changelog.
   - **Từ GĐ4a:** lệnh này ghi thêm số phiên bản của mọi gói PPA khác vào danh sách gói của bản đó, nằm trong caramos-ota (thiết kế 4.1.3).

4. **Thêm mục `RELEASE_HISTORY` bằng tay,** như bước 7 của 1.6.x, cho tới khi có phần tự làm việc này.
   - Thiết kế 4.9 nói ở 1.7.x không còn phải chép tay vào `RELEASE_HISTORY` ngoài changelog.
   - Hôm nay `prepare-release` không đụng tới `RELEASE_HISTORY`. Đổi (anh quyết 21/12): phần tự làm này thuộc giai đoạn 2 (thiết kế mục 6).
   - Khi có phần tự làm (ví dụ sinh `RELEASE_HISTORY` từ changelog), bước này bỏ đi.

5. **Mở PR, check xanh hết thì merge.** Từ 1.7.0, PR vào `main`. CI (`pr-checks.yml`) chạy:
   - test của caramos-ota;
   - gói nguồn caramos-ota dựng giống Launchpad (`ota-launchpad`);
   - gói nguồn `caramos-desktop` dựng giống Launchpad, không có mạng, cộng lintian (`desktop-launchpad`);
   - cài và gỡ trong fake root (`desktop-scripts`);
   - test của `tools/qa` (`qa-tools`).

   piuparts, có trong danh sách CI của thiết kế 4.9, sẽ có từ GĐ2 (TC-MS-17).

   Kiểm mọi bản vá Cinnamon với Cinnamon mới nhất của Mint (CIN-01) không còn chạy trên PR (anh quyết 21/12). Nó chạy mỗi ngày vào khoảng 08:23 (GitHub có thể chạy lịch trễ) bằng `cinnamon-patches.yml` trên `main`. Trước mỗi lần tải lên (bước 6 và bước 10):
   - xem lần chạy mới nhất: `gh run list -R VN-Linux-Family/CaramOS --workflow cinnamon-patches.yml -L 1 --json createdAt,conclusion`;
   - lần chạy đó phải là `success` và của hôm nay. Nếu không, bấm Run workflow (`gh workflow run cinnamon-patches.yml -R VN-Linux-Family/CaramOS`) rồi đợi kết quả;
   - còn issue "Bản vá Cinnamon không còn áp được lên Cinnamon mới của Mint" đang mở thì sửa bản vá trước, chưa tải lên.

### Thử trên PPA thử

Anh quyết ngày 20/12: chưa tạo PPA thử. Tới 1.7.0, bản thử của `caramos-desktop` lên PPA chính `ppa:vietnamlinuxfamily/caram-os`. Việc này an toàn vì chưa máy nào có gói `caramos-desktop`, nên apt không kéo bản thử về máy người dùng. Khi một `caramos-desktop` thật (không có `~test`) đã lên PPA chính, tức từ 1.7.0, thì phải có PPA thử. Bản thử của caramos-ota (gói có trên mọi máy) cũng luôn cần PPA thử.

6. **Tải bản thử lên PPA chính,** khi HEAD là commit vừa merge:

   ```bash
   make -C packages/caramos-ota gpg-unlock
   make -C packages/caramos-desktop upload-test N=<n>
   ```

   - `upload-test` lấy HEAD bằng `git archive` và đổi số trong bản sao thành `x.y.z.n~test<n>-0caramos1`. Số thử không bao giờ được commit. Sau đó lệnh dựng gói nguồn, ký, và `dput ppa:vietnamlinuxfamily/caram-os`.
   - Tên PPA ghi cứng trong lệnh, không lấy từ biến. Lệnh từ chối file `.changes` nào không có `~test` hoặc không phải gói nguồn `caramos-desktop`.
   - Trước khi ký, `tools/released-on-ppa.py` hỏi API của Launchpad mọi bản `caramos-desktop` trên PPA chính. Có một bản không có `~test`, hoặc Launchpad không trả lời, thì lệnh từ chối: lúc đó phải có PPA thử.
   - caramos-ota lên PPA thử sau `caramos-desktop`, khi `caramos-desktop` đã Published: `make -C packages/caramos-ota upload-test N=<n>` (anh quyết 21/12). Lệnh đổi số trong bản sao thành `<bản 1.7>~test<n>-0caramos1` và chỉ tải lên `ppa:vietnamlinuxfamily/caram-os-test`, ghi cứng trong lệnh. PPA thử chưa có thì lệnh từ chối trước khi ký: anh tạo PPA đó trước. Script tải lên tự kiểm thứ tự đó là việc của GĐ4a (TC-REL-02).

7. **Chờ Published trên PPA chính.**

   ```bash
   curl -s 'https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os?ws.op=getPublishedSources&source_name=caramos-desktop&exact_match=true'
   ```

   Trạng thái phải là `Published`. Launchpad có thể mất vài giờ.

8. **Kiểm trên VM có PPA thử.**
   - VM cài từ bản mới nhất, thêm PPA thử làm nguồn thứ hai, rồi cài hoặc nâng các gói. Bản thử `caramos-desktop` trên PPA chính thì không cần thêm nguồn: VM đã đọc PPA chính.
   - Lệnh trong VM chạy bằng file script copy vào (`packages/caramos-ota/tools/vm-dev.sh run <script>`), không gõ qua ssh.
   - TC-PKG-08 (qa.md) mong đợi: Launchpad dựng xong, gói Published, cài được trên VM. Tới 1.7.0 đó là bản thử `caramos-desktop` trên PPA chính (anh quyết 20/12).
   - Lần cài đầu, theo [plan-phase-0-1.md](caramos-1.7-packages/plan-phase-0-1.md) (Task 10, Step 7), kiểm thêm: các gói ở bản `~test<n>`, `dpkg --audit` không báo gì, `caramos-ota --check` vẫn chạy được.
   - Và kiểm chính thay đổi ở bước 1 đã có trên VM.

### Phát hành thật (từ 1.7.0)

9. **Chờ hai bản dựng ISO của `main` xanh, rồi gắn tag.** Giống bước 9 của 1.6.x: kiểm bằng `gh run list`, rồi gắn `ota-x.y.z.n` cho bản sửa nóng hoặc `vx.y.z` cho bản có ISO.
   - Thiết kế 4.9 để "dựng ISO khi cần" ở cuối. TC-REL-04 thì gắn tag trước khi tải lên PPA chính, như hôm nay. Thứ tự này được, vì ISO dựng từ các `.deb` vừa build trong một kho cục bộ, không chờ PPA (thiết kế 4.7).
   - Từ GĐ2, ISO được dựng từ gói thay vì từ hook và overlay.

10. **Tải lên PPA chính, cùng thứ tự với PPA thử** (GĐ4a). `caramos-desktop` lên trước, chờ Published, rồi tới caramos-ota.
    - caramos-ota vẫn lên như bước 10 của 1.6.x: `make -C packages/caramos-ota source`, `gpg-unlock`, rồi `upload`, trong clone sạch của tag.
    - `caramos-desktop` hôm nay chưa có lệnh tải bản thật lên PPA chính, chỉ có `upload-test` cho bản thử. Từ GĐ0 tới hết GĐ3 chỉ bản thử `~test` của `caramos-desktop` lên PPA chính (anh quyết 20/12). Lần đầu một bản thật lên PPA chính là bản phát hành 1.7.0 (GĐ4a, TC-REL-04).

11. **Chờ Published trên PPA chính.** Theo dõi như bước 11 của 1.6.x. Khác ở chỗ: từ GĐ4a, Published chưa có nghĩa là mọi máy nhận ngay. Máy chỉ nhận khi nằm trong tỷ lệ phát của bản đó (bước 12).
    - Thiết kế 4.9 không có bước kiểm lại trên VM sau khi đã lên PPA chính, như bước 12 của 1.6.x. Giữ lại bước kiểm đó thì danh sách 1.7.x thêm một bước.

12. **Tăng dần tỷ lệ phát** (GĐ4a).
    - Tỷ lệ của từng bản CaramOS đặt trên trang quản trị `/quan-tri` của landing. Một tỷ lệ áp cho mọi gói CaramOS của bản đó.
    - Đặt về 0% là dừng khẩn.
    - Endpoint trả tỷ lệ và chỗ sửa trên `/quan-tri` làm ở GĐ4a (thiết kế 4.10), cùng phần đọc tỷ lệ trong caramos-ota (thiết kế 4.1.3, A12).
    - Các nấc 5%, 25%, 100%, mỗi nấc ít nhất 3 ngày, là đề xuất của thiết kế (mục 6, GĐ4b) cho lần bàn giao 1.7.0.n, chưa phải luật cho mọi bản phát hành. Nhịp cho các bản khác chưa được chốt.
    - Các bước dừng khẩn sẽ được viết thêm vào tài liệu này ở GĐ4a (TC-ROL-08).

### Ghi chú phát hành

13. **(Chỉ bản có ISO) Sửa README:** như bước 13 của 1.6.x.

14. **Landing:** như bước 14 của 1.6.x.

15. **Ghi chú ở các nơi khác:** như bước 15 của 1.6.x.

## So hai danh sách

| | 1.6.x | 1.7.x |
|---|---|---|
| Số bước hôm nay | **15** | **15** |
| Sửa một thay đổi | hook hay overlay, rồi viết lại thành migration (bước 1, 2) | một chỗ trong `packages/caramos-desktop/` (bước 1) |
| Dựng giống Launchpad | chạy tay để thấy lỗi sớm (trong bước 6), CI chạy lại trên PR phát hành | chạy tay `lp-build` (trong bước 2), CI chạy lại trên PR |
| Đóng số phiên bản | PR phát hành riêng (bước 6, 8) | trong PR của thay đổi (bước 3, 5) |
| `RELEASE_HISTORY` | viết tay (bước 7) | vẫn viết tay, tới khi có phần tự làm ở GĐ2 (bước 4) |
| Thử trước khi tới người dùng | VM với `.deb` dựng ở máy (bước 4) | Launchpad dựng thật trên PPA thử, rồi VM (bước 6 tới 8) |
| Sau khi Published | tới mọi máy trong một ngày, kiểm lại trên VM (bước 11, 12) | tới máy theo tỷ lệ phát, dừng được (bước 11, 12) |

**Hôm nay hai danh sách dài bằng nhau: 15 bước mỗi bên.** 1.7.x bỏ được ba bước của 1.6.x:
- viết lại thay đổi thành migration;
- PR phát hành riêng;
- kiểm lại trên VM sau khi đã lên PPA chính (thiết kế 4.9 không có bước này).

Đổi lại, 1.7.x thêm ba bước giữ an toàn: tải lên PPA thử, chờ PPA thử, và tăng dần tỷ lệ phát.

**Vì vậy M1 mục 2 (danh sách 1.7.x ngắn hơn) hôm nay chưa đạt.**
- Nếu có phần tự làm `RELEASE_HISTORY` từ changelog như thiết kế 4.9 viết, bước 4 của 1.7.x bỏ đi, và 1.7.x còn 14 bước, ngắn hơn 1.6.x một bước. Đổi (anh quyết 21/12): phần này làm ở giai đoạn 2.
- Nếu giữ bước kiểm lại trên VM sau khi lên PPA chính, 1.7.x thêm một bước nữa. Khi đó, dù đã tự làm `RELEASE_HISTORY`, hai danh sách vẫn dài bằng nhau.
- Hai bên đếm theo cùng một cách, ghi ở đầu tài liệu ("Cách đếm bước").
- Từ 1.7.0 tới khi bàn giao đạt 100%, mỗi thay đổi còn phải viết thêm một migration.

Thời gian đo được ở lần chạy thử một bản phát hành giả (M1 mục 4), với bản thử `caramos-desktop` tải lên PPA chính (anh quyết 20/12: chưa tạo PPA thử), ghi ở [qa-runs/phase-1.md](caramos-1.7-packages/qa-runs/phase-1.md) (#262).
