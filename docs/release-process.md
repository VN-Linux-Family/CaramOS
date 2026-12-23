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
- "dựng gói nguồn, mở khóa chìa ký, tải lên" là một bước;
- chờ Launchpad dựng xong và Published sau lần tải lên cuối của một bước là một bước riêng, vì người làm phải xem trạng thái rồi mới làm tiếp: bước 11 của 1.6.x, bước 6 và 10 của 1.7.x. Lần chờ nằm giữa các lệnh của cùng một bước thì thuộc bước đó: chờ bản dựng ISO rồi gắn tag (bước 9 của 1.6.x, bước 8 của 1.7.x), chờ `caramos-desktop` Published rồi tải caramos-ota (bước 5 và bước 9 của 1.7.x) (rà soát vòng 5);
- bước chỉ làm ở một loại bản (ghi "Chỉ bản có ISO" hay "Chỉ bản bàn giao") vẫn được đếm, ở cả hai bên;
- từ 1.7.0 tới khi bàn giao đạt 100%, mỗi thay đổi còn một bước viết migration đánh dấu "superseded by package" (phần 1.7.x, "Ba điều cần biết trước"), giống bước 2 của 1.6.x. Danh sách 1.7.x dưới đây và các con số ở "So hai danh sách" là của lúc sau bàn giao, khi bước này không còn (rà soát vòng 5).

Lệnh `make -C ...` chạy từ thư mục gốc của repo.

## Việc chung của hai cách (không tính vào số bước)

Những việc này chỉ làm khi bản phát hành có chúng, và làm giống nhau ở cả hai cách:

- **App Center.** Repo riêng, có version riêng, phát hành bằng `make -C packages/caramos-app-center release VERSION=y` rồi push tag (AGENTS.md, mục App Center). App Center tới mọi máy qua lần kiểm OTA hằng ngày, nên một bản App Center mới cũng đi kèm một số CaramOS `x.y.z.n` và ghi chú như một bản sửa nóng.
- **Các gói khác trên PPA** (plugin Xfce, caramos-business, các gói dựng lại `+caramos`). Gói nào bản caramos-ota mới cần thì phải lên PPA và ở trạng thái Published trước caramos-ota. Từ GĐ4a, lệnh tăng số phiên bản ghi số của các gói này vào danh sách gói của bản phát hành (thiết kế 4.1.3).
  - `caramos-artwork` (từ 1.7.0) cũng là một gói như vậy. Gói này chứa bộ icon, font, con trỏ và theme, có nguồn riêng ở `packages/caramos-artwork` và số phiên bản riêng. Chỉ tải nó lên khi nội dung của nó đổi, để mỗi bản CaramOS mới không bắt máy người dùng ghi lại hơn 46.000 file nhỏ. Lần nào có tải lên thì nó phải Published trước `caramos-desktop`, vì `caramos-branding` không cài được khi thiếu nó.
- **`caramos-convert`** (từ 1.7.0) là gói cho máy Linux Mint, phát thành một file trên trang CaramOS, không qua PPA. Cách phát hành riêng của nó nằm ở [mục cuối](#caramos-convert-file-deb-cho-máy-linux-mint).
- **Không bao giờ đổi tên hiển thị của PPA trên Launchpad.** Máy ở bản cũ hơn 1.7.0 sẽ báo lỗi mỗi lần `apt-get update` và thôi nhận mọi bản cập nhật, kể cả bản sửa, cho tới khi có người gõ lệnh đồng ý trên từng máy. Lỡ đổi thì đặt lại đúng tên cũ.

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

   Mục changelog lệnh này tạo ra chỉ có hai dòng chung chung. Các dòng nói bản này sửa gì thì phải tự viết thêm. Trên nhánh `caramos-1.7-packages`, lệnh này ghi thêm changelog của `caramos-desktop` và sinh lại `RELEASE_HISTORY` từ changelog (bước 3 của 1.7.x); 1.6.x không dùng tới hai việc này.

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
  - Trước nhánh 1.7, tài liệu ghi `make release VERSION=...`: AGENTS.md ghi "`make release VERSION=1.5.2.1` ... và không dựng ISO", còn [release-version-tracking.md](release-version-tracking.md) ghi `cd packages/caramos-ota` rồi `make release VERSION=x.y.z`. Nay cả hai ghi `prepare-release`.
  - Ở thư mục gốc, `make release` đóng số rồi dựng ISO ngay trên máy bằng `sudo ./build.sh --release`, trái với "không dựng ISO".
  - `make release` và `make docker-release` từ chối chạy khi còn `CARAMOS_NOCHECK` hay `CARAMOS_ISO_ANY` (hai biến của bản dựng thử), trước khi đóng số. Trước đây chỉ `build.sh --release` từ chối, lúc số đã được ghi vào cây mã nguồn.
  - Trong `packages/caramos-ota` từng có `make release` làm một mạch từ đóng số tới tải lên PPA, chạy từ cây làm việc, trước khi có PR phát hành và tag. Lệnh đó đã bỏ trên nhánh 1.7.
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
- **Trước 1.7.0 (GĐ1 tới GĐ4a)** chỉ làm bước 1, 2, rồi 4 tới 7, với PR vào nhánh `caramos-1.7-packages`. Không gắn tag, không gì lên PPA chính, và 1.6.x vẫn phát hành từ `main` theo cách cũ.
  - **Bỏ bước 3.** Merge một commit đã đóng số vào nhánh sẽ đặt số của bản phát hành lên nhánh trước khi phát hành: số đó được ghi vào changelog của caramos-ota và vào `CARAMOS_VERSION` trong `scripts/config.sh`, nên ISO dựng từ nhánh cũng mang số đó.
  - Bản thử không cần đóng số trên nhánh: `upload-test N=<n>` lấy số gốc `1.7.0` từ `packages/caramos-desktop/debian/changelog` và tự đóng `~test<n>` trong bản sao. Đây là luật chung cho mọi bản dựng từ nhánh (ISO, CI, VM): đóng số `<gốc>~test<N>-0caramos1` cho caramos-ota và `caramos-desktop` trong một bản sao, không bao giờ commit, và ISO dùng cùng N với lần tải lên đi kèm (thiết kế 4.8, rà soát vòng 5). Bản dựng ISO (`scripts/local_debs.sh`, `scripts/ota_bootstrap.sh`) và các job CI làm theo luật này từ GĐ2.
  - Từ GĐ2a, mọi bản dựng từ nhánh tự đóng số bằng một công cụ duy nhất, [`tools/build/stamp_test_build.py`](../tools/build/README.md): hai lệnh `upload-test`, bản dựng ISO (`scripts/ota_bootstrap.sh` cho caramos-ota, `scripts/local_debs.sh` cho `caramos-desktop`), `make -C packages/caramos-desktop test` và các job CI `ota`, `ota-launchpad`, `desktop-launchpad` đều gọi nó. Bản dựng không tải lên dùng N=0 (`1.7.0~test0-0caramos1`); ISO đi cùng một lần tải lên thì đặt `CARAMOS_TEST_N=<n>`; ISO dựng thử trên máy mình thì để trống biến này.
  - Muốn thử cả bước đóng số thì làm trên một nhánh nháp, mở PR để chạy check rồi đóng PR, không bao giờ merge.
- **Từ 1.7.0 tới khi bàn giao đạt 100% (GĐ4b),** máy 1.x vẫn chạy migration. Vì vậy mỗi thay đổi còn phải viết thêm một migration đánh dấu "superseded by package", giống bước 2 của 1.6.x (thiết kế 4.5 và mục 6). Danh sách dưới đây là danh sách sau khi bàn giao xong.
- **Từ GĐ2e, ISO dựng từ chính các gói này** (`scripts/packages.sh`), nên thử một thay đổi trong ISO chỉ cần `make quick`. `config/` chỉ còn tệp của phiên chạy thử và trình cài đặt; mỗi tệp có một dòng lý do trong `tools/build/image-files.tsv`.

### Làm thay đổi

1. **Sửa nguồn gói, ở một chỗ duy nhất:** `packages/caramos-desktop/`. Thư mục này dựng sáu gói: `caramos-desktop-cinnamon`, `caramos-desktop-xfce`, `caramos-settings-common`, `caramos-settings-cinnamon`, `caramos-settings-xfce` và `caramos-branding`. Bộ icon, font, con trỏ và theme nằm riêng ở `packages/caramos-artwork`. Không còn hook, overlay hay migration nào phải sửa kèm (M1 mục 1).

2. **Chạy test và dựng giống Launchpad trên máy mình.**

   ```bash
   make -C packages/caramos-desktop test
   make -C packages/caramos-desktop lp-build
   ```

   - `test` dựng các `.deb` vào `dist/`, rồi cài và gỡ chúng trong một fake root, không cần root, kèm kiểm `DPKG_ROOT` trong script của gói.
   - `lp-build` dựng commit HEAD giống Launchpad bằng `.github/scripts/launchpad-like-build.sh`, không có mạng, rồi chạy lintian. Nó dựng HEAD, nên phải commit trước khi chạy. Đây cũng là phần chạy tay để thấy lỗi sớm, như phần kiểm ở bước 6 của 1.6.x; CI chạy lại trên PR.

3. **Đóng số phiên bản và viết ghi chú phát hành vào changelog,** trong cùng nhánh với thay đổi (từ 1.7.0):

   ```bash
   make -C packages/caramos-ota prepare-release VERSION=x.y.z.n
   # Viết khối ghi chú vào mục x.y.z.n-0caramos1 vừa có trong packages/caramos-ota/debian/changelog, rồi:
   make -C packages/caramos-ota release-history
   make -C packages/caramos-ota check-release VERSION=x.y.z.n
   ```

   - `prepare-release` ghi bốn chỗ của caramos-ota như bước 6 của 1.6.x, và thêm mục `x.y.z.n-0caramos1` vào `packages/caramos-desktop/debian/changelog`. `check-release` kiểm lại cả hai changelog.
   - `check-release` cũng dừng khi còn hình nào chưa rõ nguồn hay giấy phép, và in tên các hình đó. Lệnh này đọc các file `debian/copyright` của repo (`tools/unconfirmed_copyright.py`, TC-PKG-14). Khi đã biết nguồn thì ghi vào file đó, hoặc thay hình khác, rồi chạy lại.
   - Ghi chú của bản phát hành nằm ở cuối mục `x.y.z.n-0caramos1` trong changelog của caramos-ota, sau các dòng `*`. Phần tiếng Việt đứng trước, phần tiếng Anh sau, hai bên cùng số dòng ghi chú:

     ```
       * Release notes (vi): <tiêu đề>
         - <ghi chú>
       * Release notes (en): <title>
         - <note>
     ```

     Câu dài thì xuống dòng ở một dấu cách, không quá cột 79. Dòng tiếp của tiêu đề thụt vào 4 dấu cách, dòng tiếp của ghi chú thụt 6. Không để hai dấu cách liền nhau.
   - `release-history` sinh lại `RELEASE_HISTORY` (file `caramos_ota/release_history.py`) từ các khối này. `prepare-release` cũng sinh lại mỗi lần chạy. Không ai sửa tay `release_metadata.py` nữa: bước 7 của 1.6.x không còn ở đây.
   - `check-release` báo lỗi khi `release_history.py` chưa khớp với changelog. Khối sai dạng thì cả ba lệnh dừng và nói mục nào sai: thiếu phần tiếng Anh, hay hai bên lệch số dòng. Test của caramos-ota cũng kiểm việc này trên PR (TC-REL-05).
   - **Từ GĐ4a:** `prepare-release` ghi thêm số phiên bản của mọi gói PPA khác vào danh sách gói của bản đó, nằm trong caramos-ota (thiết kế 4.1.3).

4. **Mở PR, check xanh hết thì merge.** Từ 1.7.0, PR vào `main`. CI (`pr-checks.yml`) chạy:
   - test của caramos-ota;
   - gói nguồn caramos-ota dựng giống Launchpad (`ota-launchpad`);
   - gói nguồn `caramos-desktop` dựng giống Launchpad, không có mạng, cộng lintian (`desktop-launchpad`);
   - cài và gỡ trong fake root (`desktop-scripts`);
   - test của `tools/qa` (`qa-tools`).

   piuparts, có trong danh sách CI của thiết kế 4.9, sẽ có từ GĐ2 (TC-MS-17).

   Kiểm mọi bản vá Cinnamon với Cinnamon mới nhất của Mint (CIN-01) không còn chạy trên PR (anh quyết 21/12). Nó chạy mỗi ngày vào khoảng 08:23 (GitHub có thể chạy lịch trễ) bằng `cinnamon-patches.yml` trên `main`. Trước mỗi lần tải lên (bước 5 và bước 9):
   - xem lần chạy mới nhất: `gh run list -R VN-Linux-Family/CaramOS --workflow cinnamon-patches.yml -L 1 --json createdAt,conclusion`;
   - lần chạy đó phải là `success`, của hôm nay, và bắt đầu sau khi commit sắp tải lên được merge (`createdAt` là giờ UTC): lần chạy sớm hơn chưa kiểm commit đó. Nếu không, bấm Run workflow (`gh workflow run cinnamon-patches.yml -R VN-Linux-Family/CaramOS`) rồi đợi kết quả;
   - `success` chỉ có nghĩa là đã kiểm xong, lần chạy đó vẫn có thể vừa mở issue mới. Vì vậy luôn xem thêm issue: còn issue "Bản vá Cinnamon không còn áp được lên Cinnamon mới của Mint" đang mở thì sửa bản vá trước, chưa tải lên.

### Thử trên PPA thử

Ngày 20/12 anh quyết, cho `caramos-desktop`: chưa cần PPA thử. Tới 1.7.0, bản thử của gói này lên PPA chính `ppa:vietnamlinuxfamily/caram-os`. Việc này an toàn vì chưa máy nào có gói `caramos-desktop`, nên apt không kéo bản thử về máy người dùng. Ngày 23/12 cách này thôi dùng (đoạn dưới).

Ngày 21/12 anh quyết thêm, cho caramos-ota: gói này có trên mọi máy, nên bản thử của nó chỉ lên PPA thử `ppa:vietnamlinuxfamily/caram-os-test`, và anh đã tạo PPA đó ngày 21/12, trước bản thử caramos-ota đầu tiên của GĐ2. Từ 23/12 (kế hoạch GĐ2e, việc 5), bản thử `caramos-desktop` cũng chỉ lên PPA thử (bước 5).

5. **Tải bản thử lên PPA thử,** khi HEAD là commit vừa merge. `caramos-desktop` lên trước, cùng số N với caramos-ota:

   ```bash
   make -C packages/caramos-ota gpg-unlock
   make -C packages/caramos-desktop upload-test N=<n>
   ```

   - **`<n>` phải lớn hơn mọi số thử đã dùng cho cùng số gốc, trên cả PPA thử lẫn PPA chính.** Với 1.7.0 là từ 4 trở lên: PPA chính còn `caramos-desktop 1.7.0~test3` của ngày 21/12, và VM ở bước 7 đọc cả hai PPA, nên bản thử số nhỏ hơn bị bản cũ đó che mất, còn số 3 thì trùng số mà khác nội dung.
   - Rồi đợi `caramos-desktop` tới được máy và chạy `make -C packages/caramos-ota upload-test N=<n>`, cùng số. Chạy sớm quá thì lệnh từ chối và nói còn đợi gì.
   - Hai lệnh này, và `upload` của mọi gói, đều là `tools/release/upload.py`: kiểm hết rồi mới dựng HEAD trong một bản sao, ký và gửi. Các điều kiện nằm trong [tools/release/README.md](../tools/release/README.md). Lệnh nào từ chối thì in ra mọi lý do.

6. **Chờ Published.** Bản thử nằm trên PPA thử:

   ```bash
   curl -s 'https://api.launchpad.net/1.0/~vietnamlinuxfamily/+archive/ubuntu/caram-os-test?ws.op=getPublishedSources&source_name=caramos-desktop&exact_match=true'
   ```

   Trạng thái phải là `Published`. Launchpad có thể mất vài giờ. Gói khác thì thay `caramos-desktop` bằng tên gói cần xem; gói trên PPA chính thì thay `caram-os-test` bằng `caram-os` trong địa chỉ.

7. **Kiểm trên VM có PPA thử.**
   - VM cài từ bản mới nhất, thêm PPA thử làm nguồn thứ hai, rồi cài hoặc nâng các gói.
   - Lệnh trong VM chạy bằng file script copy vào (`packages/caramos-ota/tools/vm-dev.sh run <script>`), không gõ qua ssh.
   - TC-PKG-08 (qa.md) mong đợi: Launchpad dựng xong, gói Published, cài được trên VM.
   - Lần nào cũng xem `apt-cache policy caramos-desktop caramos-ota` trên VM: bản đang cài phải là `~test<n>` của lần này, lấy từ `caram-os-test`.
   - Lần cài đầu, theo [plan-phase-0-1.md](caramos-1.7-packages/plan-phase-0-1.md) (Task 10, Step 7), kiểm thêm: các gói ở bản `~test<n>`, `dpkg --audit` không báo gì, `caramos-ota --check` vẫn chạy được.
   - Và kiểm chính thay đổi ở bước 1 đã có trên VM.

### Phát hành thật (từ 1.7.0)

8. **Chờ hai bản dựng ISO của `main` xanh, rồi gắn tag.** Giống bước 9 của 1.6.x: kiểm bằng `gh run list`, rồi gắn `ota-x.y.z.n` cho bản sửa nóng hoặc `vx.y.z` cho bản có ISO.
   - Thiết kế 4.9 và TC-REL-04 cũng gắn tag trước khi tải lên PPA chính, như hôm nay (rà soát vòng 5 sửa 4.9 cho khớp; trước đó 4.9 để "dựng ISO khi cần" ở cuối). Thứ tự này được, vì ISO dựng từ các `.deb` vừa build trong một kho cục bộ, không chờ PPA (thiết kế 4.7).
   - Từ GĐ2e, ISO được dựng từ gói thay vì từ hook và overlay: `scripts/local_debs.sh` dựng các gói từ commit của tag, không lấy từ PPA, nên dựng được trước khi tải lên.
   - Bản dựng ISO của tag `v*` cũng chạy phép kiểm nguồn hình như `check-release` ở bước 3, trước mọi việc khác. Ai quên bước 3 thì bản dựng dừng ở đây, chưa có gì được tải lên.

9. **Tải lên PPA chính, cùng thứ tự với PPA thử** (GĐ4a). `caramos-desktop` lên trước, chờ Published, rồi tới caramos-ota.
    - Từ commit của tag, `gpg-unlock` xong thì chạy `make -C packages/<gói> upload` cho từng gói. Lệnh từ chối gói chưa qua PPA thử hoặc đã đổi từ lần thử, gói chưa tới lượt, và mọi số `~test`; đạt hết thì hỏi gõ lại số phiên bản rồi mới dựng.
    - `make source` của cả caramos-ota lẫn `caramos-desktop` chạy lại phép kiểm nguồn hình của bước 3, trừ khi đang đóng gói một bản thử. Bản sửa nóng gắn tag `ota-*` không dựng ISO, nên với nó đây là lần kiểm cuối cùng trước khi tải lên.
    - **Bản bàn giao (từ GĐ4a, anh quyết 21/12):** lệnh tải lên tạo dòng 5% của bản đó trên `/quan-tri` trước khi tải gì lên, không tạo được thì dừng. Việc này nằm trong lệnh, không thêm bước tay. Lệnh nhận ra bản bàn giao nhờ hằng số `HANDOVER_RELEASE` trong migration bàn giao: số của bản đang tải lên bằng số đó (thiết kế 4.5). Bản khác không cần dòng: không có dòng là 100%.
    - Bản sửa nóng ra sau bản bàn giao không có dòng riêng, nhưng bước bàn giao nằm trong nó vẫn theo dòng của bản bàn giao (rà soát vòng 5). Nên tỷ lệ đang đặt cho bản bàn giao vẫn giữ nguyên tác dụng sau mỗi bản sửa nóng.

10. **Chờ Published trên PPA chính.** Theo dõi như bước 11 của 1.6.x. Khác ở chỗ: từ GĐ4a, bản bàn giao Published chưa có nghĩa là mọi máy nhận ngay, vì máy chỉ nhận khi nằm trong tỷ lệ phát (bước 11). Bản sửa nóng và các bản khác không có dòng tỷ lệ, nên tới mọi máy trong vòng một ngày như 1.6.x, nhưng dừng được bằng dòng 0%.
    - Không kiểm lại trên VM sau khi đã lên PPA chính, như bước 12 của 1.6.x (anh quyết 21/12, như thiết kế 4.9). Cùng mã nguồn đã được kiểm trên VM từ PPA thử ở bước 7, và từ GĐ4a bản nào cũng dừng được trên `/quan-tri`.

11. **(Chỉ bản bàn giao) Tăng dần tỷ lệ phát** (GĐ4a).
    - Tỷ lệ của từng bản CaramOS đặt trên trang quản trị `/quan-tri` của landing. Một tỷ lệ áp cho mọi gói CaramOS của bản đó.
    - Bản không có dòng là 100% (anh quyết 21/12): landing trả 100, máy coi đó là câu trả lời bình thường. Bản sửa nóng (`x.y.z.n`) và các bản khác không cần dòng, nên không có bước này. Bản bàn giao 1.7.0.n cũng có dạng `x.y.z.n` nhưng vẫn có dòng; bước bàn giao trong các bản sửa nóng sau nó theo dòng này (rà soát vòng 5).
    - Bản bàn giao đã có dòng 5% từ bước 9. Lên 25% rồi 100%, mỗi nấc ít nhất 3 ngày, khi không có báo cáo `failed` nào chưa rõ nguyên nhân. Nhịp này là đề xuất của thiết kế (mục 6, GĐ4b), anh chỉnh được.
    - Đặt về 0% là dừng khẩn, với bất kỳ bản nào.
    - Endpoint trả tỷ lệ và chỗ sửa trên `/quan-tri` làm ở GĐ4a (thiết kế 4.10), cùng phần đọc tỷ lệ trong caramos-ota (thiết kế 4.1.3, A12).
    - Các bước dừng khẩn sẽ được viết thêm vào tài liệu này ở GĐ4a (TC-ROL-08).

### Ghi chú phát hành

12. **(Chỉ bản có ISO) Sửa README:** như bước 13 của 1.6.x.

13. **Landing:** như bước 14 của 1.6.x.

14. **Ghi chú ở các nơi khác:** như bước 15 của 1.6.x.

## So hai danh sách

| | 1.6.x | 1.7.x |
|---|---|---|
| Số bước hôm nay | **15** | **14** |
| Sửa một thay đổi | hook hay overlay, rồi viết lại thành migration (bước 1, 2) | một chỗ trong `packages/caramos-desktop/` (bước 1) |
| Dựng giống Launchpad | chạy tay để thấy lỗi sớm (trong bước 6), CI chạy lại trên PR phát hành | chạy tay `lp-build` (trong bước 2), CI chạy lại trên PR |
| Đóng số phiên bản | PR phát hành riêng (bước 6, 8) | trong PR của thay đổi (bước 3, 4) |
| `RELEASE_HISTORY` | viết tay (bước 7) | sinh từ changelog (`prepare-release`, bước 3) |
| Thử trước khi tới người dùng | VM với `.deb` dựng ở máy (bước 4) | Launchpad dựng thật trên PPA thử, rồi VM (bước 5 tới 7) |
| Sau khi Published | tới mọi máy trong một ngày, kiểm lại trên VM (bước 11, 12) | bản bàn giao đi 5% → 25% → 100%; bản nào cũng dừng được bằng dòng 0% (bước 10, 11) |

**Hôm nay 1.7.x có 14 bước, 1.6.x có 15.** 1.7.x bỏ được bốn bước của 1.6.x:
- viết lại thay đổi thành migration;
- PR phát hành riêng;
- viết tay mục `RELEASE_HISTORY`. Từ GĐ2a (việc 10), mục này sinh từ ghi chú phát hành trong changelog;
- kiểm lại trên VM sau khi đã lên PPA chính. Anh quyết 21/12 bỏ bước này, như thiết kế 4.9: cùng mã nguồn đã được kiểm trên VM từ PPA thử, từ GĐ4a bản nào cũng dừng được trên `/quan-tri`, và bản bàn giao chỉ tới 5% số máy trước.

Đổi lại, 1.7.x thêm ba bước giữ an toàn: tải lên PPA thử, chờ PPA thử, và tăng dần tỷ lệ phát.

**Vì vậy M1 mục 2 (danh sách 1.7.x ngắn hơn) nay đã đạt: 14 bước so với 15.** Bước viết tay `RELEASE_HISTORY` bỏ được nhờ GĐ2a tự tạo mục này từ changelog (anh quyết 21/12). TC-REL-05 kiểm phần tự tạo đó; REL-01 đếm lại ở cổng GĐ2 và GĐ4a.
- Hai bên đếm theo cùng một cách, ghi ở đầu tài liệu ("Cách đếm bước").
- Con số 14 là của danh sách sau bàn giao. Từ 1.7.0 tới khi bàn giao đạt 100%, mỗi thay đổi còn thêm bước viết migration đánh dấu, nên trong khoảng đó 1.7.x có 15 bước.

Thời gian đo được ở lần chạy thử một bản phát hành giả (M1 mục 4), với bản thử `caramos-desktop` tải lên PPA chính (anh quyết 20/12: chưa tạo PPA thử), ghi ở [qa-runs/phase-1.md](caramos-1.7-packages/qa-runs/phase-1.md) (#262).

## caramos-convert: file `.deb` cho máy Linux Mint

`caramos-convert` biến máy đang chạy Linux Mint 22.x thành CaramOS mà không cần cài lại. Người dùng tải một file từ trang CaramOS rồi mở lên. Gói này **không bao giờ lên PPA**: máy Mint chưa có PPA của CaramOS, nên để ở đó không ai thấy. Gói làm gì trên máy: [README của gói](../packages/caramos-convert/README.md).

**Khi nào được đưa ra.** Phải đủ cả bốn điều, chưa đủ thì không đưa file hay trang nào lên:
- cổng GĐ3 đã đạt và đã ghi lại ([qa.md](caramos-1.7-packages/qa.md), mục 6);
- CaramOS 1.7.0 đã Published trên PPA chính, vì máy Mint tải các gói từ đó;
- chính file sắp phát đã chuyển xong một máy Mint 22.3 Cinnamon, với PPA chính chứ không phải PPA thử;
- chủ dự án đồng ý.

### Dựng file

1. **Đóng số trước khi gắn tag.** Trong PR phát hành, đổi `UNRELEASED` ở đầu `packages/caramos-convert/debian/changelog` thành `noble`. Không công cụ nào nhắc việc này: `prepare-release` và `tag-release` bỏ qua gói, vì nó không lên PPA.

2. **Dựng từ một clone sạch của tag.** `make deb` chép cả thư mục đang làm việc, nên dựng ở chỗ đang sửa dở thì file chưa commit cũng lọt vào gói. Cần Docker, mất vài phút:

   ```bash
   git clone --depth 1 --branch v1.7.0 https://github.com/VN-Linux-Family/CaramOS.git caramos-v1.7.0
   cd caramos-v1.7.0
   make -C packages/caramos-convert deb
   cd packages/caramos-convert/build
   sha256sum caramos-convert_<số phiên bản>_all.deb
   ```

   Chỉ phát đúng một file, `caramos-convert_<số phiên bản>_all.deb`; các file khác trong `build/` thì bỏ. Dựng một lần, thử trên máy Mint bằng file đó, rồi đưa chính file đó lên. Đừng dựng lại sau khi đã thử: công cụ dựng của Ubuntu có thể vừa đổi, và mã SHA-256 không còn khớp.

3. **Đưa file và trang lên,** khi đã đủ bốn điều ở trên. File nằm ở đâu là việc của trang CaramOS (R2, như ISO). Xong thì tải file về lại từ địa chỉ công khai, chạy `sha256sum`, và so với mã ở bước 2 và mã ghi trên trang. Cả ba phải giống nhau.

### Lệnh cho người dùng terminal

Trang ghi đúng ba dòng, để người đọc thấy máy mình sắp làm gì:

```bash
wget <địa chỉ của file>
sha256sum caramos-convert_<số phiên bản>_all.deb
sudo apt install ./caramos-convert_<số phiên bản>_all.deb
```

Không bao giờ viết kiểu `curl … | sudo bash`: người dùng không xem được thứ sắp chạy bằng quyền root, cũng không so được mã SHA-256.

`install-caramos-ota.sh` ở đầu repo **không** dùng cho máy Mint, chỉ dành cho máy CaramOS cũ. Máy Mint đã chạy file đó thì `caramos-convert` từ chối.

### Khi nào phải ra bản mới

- **Mint có bản 22.x mới.** File cũ từ chối bản đó và bảo người dùng xem trang đã có gói mới hơn chưa. README của gói ghi rõ phải sửa những chỗ nào.
- **Khóa hay địa chỉ của PPA CaramOS đổi, hoặc của kho Lotus đổi.** File cũ mang khóa cũ nên không đọc được kho nữa. Gỡ file cũ khỏi trang ngay, đừng chờ bản mới.
- **Sửa lỗi của chính gói.**

CaramOS ra bản mới mà không có gì ở trên thì để nguyên file: nó luôn cài bản CaramOS mới nhất trên PPA.

Bản mới có số riêng trong changelog của gói, dựng từ tag của bản CaramOS chứa nó, và đi lại đủ ba bước trên. Trang chỉ để một file, bản mới thay bản cũ.

### Trang CaramOS phải có gì

Trang tên "Đang dùng Linux Mint?". Trang này làm ở repo landing, không làm ở đây. **Chưa có lời đồng ý của chủ dự án thì không trang nào khác dẫn tới nó.**

- **Máy nào chuyển được:** Linux Mint 22, 22.1, 22.2, 22.3, bản Cinnamon hoặc Xfce. Máy nào không, vì sao, và nên làm gì: theo bảng trong README của gói. Phần này phải đủ, vì khi gói từ chối, thông báo nói lý do chỉ hiện khoảng 5 giây; sau đó người dùng phải tìm trong khay thông báo hoặc bấm "Chi tiết" ở cửa sổ cài gói.
- **Cần tải bao nhiêu, cần trống bao nhiêu:** lấy số đo trên máy thật ở GĐ3. Ghi riêng cho Mint 22, 22.1 và 22.2, vì các máy này phải lên 22.3 trước nên tải nhiều hơn hẳn.
- **File, mã SHA-256 của nó, và ba dòng lệnh ở trên.** Người mở file bằng chuột sẽ gặp Captain, riêng Mint 22 là GDebi. Người cài qua ssh thì gõ thêm `sudo caramos-convert` để được hỏi ngay trong terminal.
- **Nguyên văn hướng dẫn quay lại Linux Mint,** cả tiếng Việt lẫn tiếng Anh. Người có máy không lên màn hình chính, hay đã khôi phục bản sao Timeshift, không còn file nào trên máy để đọc. Đừng chép thẳng `data/cach-quay-lai.txt`, vì đó là bản mẫu, còn các dòng đánh dấu như `@MOVES@`. Lấy chữ bằng lệnh này, chạy trong clone ở bước 2:

  ```bash
  PYTHONPATH=packages/caramos-convert/src python3 -B -c 'from caramos_convert import way_back; print(way_back.text([]), end="")'
  ```

  Chữ này không có bước trả lại kho phần mềm riêng của từng máy. Trang thêm một câu ở cách 3: nếu máy còn file `/var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt` thì làm theo file đó, vì lệnh cho đúng máy của bạn nằm trong đó.

App Center không phải làm gì: máy Mint không có App Center, còn trên CaramOS thì gói bị từ chối. caramos-ota cũng không phải làm thêm gì.
