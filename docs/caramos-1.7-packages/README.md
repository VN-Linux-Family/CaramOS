# CaramOS 1.7: chuyển sang gói .deb

Thư mục này chứa toàn bộ tài liệu của việc chuyển CaramOS từ "hook dựng ISO + migration" sang gói .deb. Theo quyết định của anh Dũng ngày 19/12/2026, cách làm mới tới máy người dùng ở bản **1.7.0**. Bản 1.6.0 vẫn làm theo cách cũ trên `main`.

Ngày 20/12/2026 anh quyết thêm:
- **1.7.0 chỉ làm cho Mint 22 (Ubuntu noble).** Mint 27, việc chuyển máy Mint 27 và việc nâng 1.x lên 2.0 để lại cho CaramOS 2.0, làm trên nhánh `caramos-2.0` (thư mục `docs/caramos-2.0/` của nhánh đó).
- **1.7.0 gộp nhánh, bàn giao ra sau.** 1.7.0 gồm các gói, ISO dựng từ gói, `caramos-convert`, và caramos-ota có bộ phát dần. Máy 1.x được bàn giao sang gói ở bản 1.7.0.n, chỉ ra qua OTA và phát dần.
- **Có PPA thử** `ppa:vietnamlinuxfamily/caram-os-test`. Mọi bản dựng lên đó và qua VM trước khi lên PPA chính.
  Cùng ngày anh đổi lại: chưa tạo PPA thử. Tới 1.7.0, bản thử của `caramos-desktop` lên PPA chính, vì chưa máy nào có gói này; `make upload-test` từ chối khi PPA chính đã có một `caramos-desktop` thật. Bản thử của caramos-ota và mọi thứ sau 1.7.0 vẫn cần PPA thử.
  Ngày 21/12 anh đã tạo PPA thử.

Ngày 21/12/2026, sau rà soát vòng 5, anh quyết thêm 8 việc (thiết kế, mục 8). Mấy việc đổi cách làm hằng ngày:
- **Bản thử của caramos-ota chỉ lên PPA thử.** `make upload` từ chối mọi số có `~` (PR #275), còn `make -C packages/caramos-ota upload-test N=<n>` chỉ tải lên `caram-os-test` (PR #277).
- **Merge `main` vào nhánh theo lịch** (mục "Nhánh" dưới đây).
- **Bản không có dòng tỷ lệ trên `/quan-tri` là 100%.** Chỉ bản bàn giao mới phát dần 5% → 25% → 100%.
- **1.7.x không kiểm lại trên VM sau khi lên PPA chính,** như thiết kế 4.9.

## Nhánh

- **Mọi tài liệu và mọi việc của dự án này nằm trên nhánh `caramos-1.7-packages`,** tách khỏi `main`. Nhánh chỉ được gộp vào `main` khi phát hành 1.7.0.
- **Mỗi thay đổi** đi một nhánh con và một PR nhắm vào `caramos-1.7-packages`, không nhắm vào `main`.
- **CI:** `pr-checks.yml` chạy cho PR vào `main` và PR vào `caramos-1.7-packages`, và mỗi lần push lên hai nhánh này (trừ push chỉ sửa file `.md`). PR vào nhánh phải xanh hết mới được merge, như PR vào `main`. Đây là luật làm việc: khác `main`, nhánh này chưa bật branch protection, nên GitHub không tự chặn.
- **Đồng bộ (anh quyết 21/12):** sau mỗi bản phát hành trên `main` và trước mỗi lần ký một giai đoạn, người đang làm giai đoạn đó merge `main` vào nhánh, rồi thêm migration mới vào `research/inventory.md` và `research/takeover-paths.txt`. Check CI `test_inventory_migrations.py` (job `qa-tools`) báo đỏ khi có migration chưa có dòng trong inventory. Lần đầu làm ngày 21/12 (PR #276), lần hai ngày 23/12 với bản 1.6.0, lần ba cùng ngày với bản 1.6.0.1 (không có migration mới). Ký giai đoạn 2 phải chờ lần thứ hai này: TC-PKG-04 cần một caramos-ota 1.6.x thật trên `main`.
- **Migration mới khi merge `main`:** ngay trong PR merge, nâng hai mốc trong `packages/caramos-ota/tests/test_superseded.py`: `SEEDED_UP_TO` lên migration mới nhất của `main`, `WITHOUT_THE_FIELD` thêm đúng số migration mới của `main`. Lý do: migration của `main` không có trường `superseded_by_package` (`packages/caramos-ota/MIGRATIONS.md`). Phát hành 1.7.0 rồi thì không nâng nữa.
- **Bảng nhận dạng file cũ khi merge `main`:** migration mới hoặc bản caramos-ota mới thì chạy `python3 -I tools/build/adoption/adoption_tables.py --write --jobs 2` ngay trong PR merge (cần Docker, mất vài phút) rồi commit các file nó ghi. Có ISO phát hành mới thì đưa mẫu của ISO vào trước, từng bản một: `python3 -I tools/build/adoption/iso_seed.py add --iso <file ISO> --release <số bản> --edition cinnamon` (hoặc `xfce`), rồi mới chạy `--write`. Nếu bảng có dòng mới cho hai chương trình bộ gõ cũ trong `/usr/local`, chép checksum đó vào `35-input-method.preinst` (`packages/caramos-desktop/README.md` ghi chỗ). Check `adoption tables` và `qa-tools` báo đỏ khi quên. Cách làm đầy đủ ở `tools/build/adoption/README.md`.
- **`RELEASE_HISTORY` khi merge `main`:** trên nhánh, `RELEASE_HISTORY` của caramos-ota được sinh từ ghi chú phát hành trong changelog (TC-REL-05, `docs/release-process.md` bước 3 của 1.7.x). Còn `main` vẫn viết tay nó trong `release_metadata.py` tới 1.7.0. Mỗi lần merge `main`, làm thêm mấy việc này ngay trong PR merge:
  - `release_metadata.py` bị xung đột thì giữ bản của nhánh (dòng `from .release_history import RELEASE_HISTORY`), chỉ lấy `PRODUCT_VERSION` của `main`;
  - mỗi mục viết tay mới của `main` thành một khối ghi chú. `--block` đọc một file, nên trước hết lưu `release_metadata.py` của `main` ra file tạm: `tmp=$(mktemp -d)`, rồi `git show origin/main:packages/caramos-ota/usr/lib/python3/dist-packages/caramos_ota/release_metadata.py > "$tmp/release_metadata.py"`. Sau đó in khối của từng bản bằng `python3 -I packages/caramos-ota/tools/release-history.py --block "$tmp/release_metadata.py" <số bản>`. Chép khối đó vào cuối mục changelog của bản ấy. Mục nào `main` đã bỏ thì xóa khối của nó;
  - chạy `make -C packages/caramos-ota release-history` để sinh lại `release_history.py`;
  - chép `RELEASE_HISTORY` của `main` vào bản đóng băng `packages/caramos-ota/tests/data/release_history_hand_written.py`.

  Check `test_main_entries_kept` (`tools/qa/tests/test_release_history_main.py`, job `qa-tools`) báo đỏ PR merge nếu một mục của `main` bị mất hay bị đổi. Nó đọc `main` ở commit nhánh merge lần cuối (`git merge-base`), nên một bản sửa nóng mới ra trên `main` không làm đỏ PR khác của nhánh.
- **`config/` và `scripts/` khi merge `main`:** trên nhánh, ISO lấy CaramOS từ các gói, nên `config/` chỉ còn những file của phiên chạy thử và trình cài đặt. Bản sửa nóng trên `main` vẫn có thể sửa các file đã xóa ở đây:
  - git báo xung đột ở một file đã xóa trong `config/`: đưa phần sửa vào gói đang giữ file đó (tra trong `coverage-2c.tsv` và `coverage-2d.tsv` ở `packages/caramos-desktop/tests/data/`), rồi sửa cả bản chép ở `packages/caramos-ota/tests/data/iso-1x/`, vì test của caramos-ota đọc bản chép này. Hai danh sách ứng dụng `config/packages*.txt` thì sang `10-apps.recommends` của hai gói `caramos-desktop-*` và `packages/caramos-ota/tests/iso_1x.py`;
  - `main` thêm file mới vào `config/`: file chỉ ISO cần thì thêm một dòng vào `tools/build/image-files.tsv`, còn lại thì đưa vào gói. Thiếu cả hai thì `tools/build/tests/test_image_files.py` báo đỏ;
  - `main` thêm dòng vào một hàm đã xóa của `scripts/ota_bootstrap.sh`: viết lại thành một phép kiểm trong `tools/build/iso_image.py`.
- **Bản mới của `main` trong bảng nội dung cũ:** chạy `git fetch origin --tags` trước, commit merge xong thì chạy `python3 -I tools/build/adoption/adoption_tables.py --write` (cần Docker, vài phút) rồi commit kết quả. Danh sách các bản đã phát hành lấy từ lịch sử của `HEAD` và từ tag, nên phải merge trước. Máy chưa có tag của bản mới thì `--write` bỏ sót bản đó, và `--check-inputs` trên cùng máy vẫn báo đúng. Hai nhánh cùng đổi `known-checksums.tsv` nên git báo xung đột: lấy nguyên một bên nào cũng được, commit merge, rồi chạy `--write` và commit. Đừng dừng ở bước lấy một bên: `--check-inputs` không nhận ra dòng bị thiếu, chỉ job `adoption tables` mới thấy. Thiếu bước này thì `--check-inputs` báo `new release`, và nội dung chỉ bản đó mới ghi ra bị coi là phần người dùng tự sửa.
- **CaramOS Looks khi merge `main`** (`packages/caramos-ota/usr/share/caramos-ota/customize/`, bản chép từ repo caramos-looks): lấy bản của `main`, giữ lại phần nhánh sửa thêm. File `SOURCE` trong thư mục đó ghi commit của caramos-looks và từng phần sửa thêm.
- **Bản dựng từ nhánh là bản thử:** mọi bản dựng từ nhánh (ISO, CI, VM) tự đóng số `<gốc>~test<N>-0caramos1` cho caramos-ota và `caramos-desktop` trong một bản sao, bằng [`tools/build/stamp_test_build.py`](../../tools/build/README.md). Changelog trong repo không đổi. Bản dựng không tải lên dùng N=0, và `upload-test` từ chối N=0.
- **Khi gộp 1.7.0 vào `main`:** làm theo Task 11 của `plan-phase-4a-release.md`; `tools/qa/tests/test_ready_for_main.py` (job `qa-tools`) cho biết còn thiếu gì. Phần kiểm workflow chạy ở mọi PR. Phần còn lại chỉ chạy khi changelog của caramos-ota đã tới 1.7.0, nên PR đóng số 1.7.0 đỏ cho tới khi xong hết.
- **`caramos-2.0`:** tách từ nhánh này ngày 20/12, giữ bài khảo sát Mint 27 và các phần thiết kế đã cắt khỏi 1.7.0. Chưa làm gì thêm trên đó cho tới khi xong 1.7.0.

## Tài liệu

| File | Nội dung |
|---|---|
| `design.vi.md` | Bản thiết kế tiếng Việt, để đọc và duyệt. |
| `design.md` | Bản thiết kế tiếng Anh, bản gốc kỹ thuật. Đã qua 5 vòng soát. |
| `qa.md` | Tiêu chí nghiệm thu và bộ test QA: 199 test case, 17 test hồi quy, môi trường test, công cụ test, điều kiện xong từng giai đoạn, bảng truy vết. |
| `plan-phase-0-1.md` | Kế hoạch làm giai đoạn 0 và 1: 12 task, mỗi task một PR vào nhánh này. Viết bằng tiếng Anh cho người làm, có tóm tắt tiếng Việt ở đầu. |
| `plan-phase-2.md` | Kế hoạch tổng của giai đoạn 2: chia làm 5 phần (2a tới 2e), thứ tự, phần nào phủ việc nào của thiết kế và test nào của cổng GĐ2, các việc cần anh quyết. |
| `plan-phase-2a.md` | Kế hoạch đầy đủ của phần 2a (nền móng): caramos-ota cho máy dựng từ gói, số bản thử, CI, `RELEASE_HISTORY` tự tạo, cảnh báo bản mới, bản thử đầu tiên lên PPA thử. |
| `plan-phase-2b.md` | Kế hoạch đầy đủ của phần 2b (bộ máy chung): nhận lại file cũ theo checksum, chặn cài nhầm bản, bản vá Cinnamon tự áp lại, bảng nhận dạng file và mặc định cũ, bộ chạy theo từng tài khoản. 13 việc chia 4 luồng chạy cùng lúc, kèm các giao diện mà 2c và 2d dùng. |
| `plan-phase-2c.md` | Kế hoạch đầy đủ của phần 2c: nội dung của `caramos-branding`, gói mới `caramos-artwork` (icon, font, con trỏ, theme) và `caramos-settings-common`. 14 việc; làm ngay được 2 việc trọn vẹn và phần đầu của 3 việc nữa, 5 việc chạy cùng lúc khi 2b có bảng checksum. Có danh sách chỗ ISO mới khác ISO cũ, và các việc đã chọn thay anh. |
| `plan-phase-2d.md` | Kế hoạch đầy đủ của phần 2d (nội dung gói Cinnamon và gói Xfce): các chỗ sửa trong Cinnamon thành file vá, menu Start đóng sẵn vào gói, mặc định của hai bản. 12 việc, phần lớn chạy cùng lúc theo luồng, kèm bảng đối chiếu từng file và từng mặc định cũ, và danh sách những chỗ ISO mới khác ISO cũ. |
| `plan-phase-2e.md` | Kế hoạch đầy đủ của phần 2e: dựng ISO bằng các gói thay cho cách cũ, so với ISO kiểu cũ, rồi chạy đủ bộ kiểm để ký giai đoạn 2. 16 việc, 7 việc làm ngay được; có bảng file nào ở lại, file nào bỏ, và ước lượng giờ máy ảo. |
| `plan-phase-3.md` | Kế hoạch đầy đủ của giai đoạn 3: gói `caramos-convert` biến máy Linux Mint 22 thành CaramOS, và lệnh trả lại giao diện Mint kèm bộ gõ cũ. 14 việc. |
| `plan-phase-4a-engine.md` | Kế hoạch phần máy móc bên trong caramos-ota của giai đoạn 4a: phát dần và dừng khẩn, kết quả "chờ" của migration, danh sách gói theo từng bản. 15 việc, 12 việc làm song song với 2b tới 2e được; nối vào trang CaramOS thật là việc cuối, chờ anh đồng ý. |
| `plan-phase-4a-release.md` | Kế hoạch phần phát hành của giai đoạn 4a: các lệnh tải lên và gắn tag tự kiểm mọi thứ máy kiểm được, danh sách 12 bước, cách dừng khẩn, đợt kiểm trên máy trước khi phát hành, và thứ tự ngày gộp nhánh và ra 1.7.0, kèm cách quay lại ở từng lúc. 16 việc, 5 việc làm ngay được. |
| `plan-phase-4b.md` | Kế hoạch đầy đủ của giai đoạn 4b: đưa các máy 1.x đang dùng sang gói ở bản 1.7.0.n. 19 việc, 5 việc làm được ngay; có bảng ghi rõ mất điện, mất mạng, đầy ổ, tắt máy cả năm thì máy làm gì, thứ tự chạy thử trên VM, và cách phát 5%, 25%, 100%. |
| `reviews/2026-12-20-duyet-vong-4.md` | Vòng soát 4 (20/12): các chỗ chưa ổn tìm ra, cách sửa, và câu trả lời của anh. Phần G là lần soát lại sau khi sửa. |
| `reviews/2026-12-21-duyet-vong-5.md` | Vòng soát 5 (21/12): rà độc lập cả bộ tài liệu với code, 23 phát hiện. Câu trả lời của anh ghi ở mục 8 của thiết kế. |
| `research/inventory.md` | Kiểm kê 228 mục tùy biến CaramOS hiện có (hook, overlay, migration, gói PPA), xếp theo loại. |
| `research/distro-research.md` | Cách Mint, Ubuntu, Pop!_OS, Zorin và elementary đưa cấu hình vào gói, có bằng chứng từ gói thật và thử dpkg. |
| `research/file-owners.md`, `research/takeover-paths.txt` | Gói nào sở hữu từng file mà các gói mới sẽ nhận lại, và file nào là file cấu hình của gói khác, trên cả hai ISO 1.5.4 (giai đoạn 0, việc 4). |
| `research/phase-0-checks.md` | Kết quả kiểm tra giai đoạn 0: thư mục phiên Cinnamon, chạy thử `qa-golden` trên hai VM 1.5.4, phân bố phiên bản trên máy thật. |
| `research/phase-2-notes.md` | Những việc còn để lại cho giai đoạn 2 từ giai đoạn 0 và 1, mỗi việc kèm nguồn và lý do. |
| `qa-runs/` | Kết quả các lần chạy test. `phase-0.md`: biên bản ký xong giai đoạn 0. `phase-1.md`: chạy thử bấm giờ phát hành và biên bản ký xong giai đoạn 1. `phase-2.md`: các lần chạy của giai đoạn 2, mỗi phần một mục; mục 2a là bản thử caramos-ota đầu tiên trên PPA thử, kiểm trên hai VM, và CI của các task 2a; mục 2b, 2c, 2d là CI của từng phần, kèm test chứng minh từng test case. `phase-3.md`: chuyển máy Linux Mint 22.0 tới 22.3 sang CaramOS, lỗi đã sửa và còn lại, việc phải chạy lại lúc phát hành. |
| `../../packages/caramos-desktop/` | Gói nguồn `caramos-desktop` (6 gói nhị phân) và test của gói, cách dùng trong `README.md` của thư mục đó. |
| `../../packages/caramos-artwork/` | Gói nguồn `caramos-artwork` (icon, font, con trỏ, theme), có số phiên bản riêng, cách dùng trong `README.md` của thư mục đó. |
| `../release-process.md` | Các bước phát hành, cho 1.6.x và cho 1.7.x (task 11). |
| `../../tools/qa/` | Công cụ test: `qa_golden.py` (chụp và so trạng thái máy), `file_owners.py` (gói nào sở hữu file nào trong ISO), `cinnamon_patch_check.py` (kiểm tra mọi chỗ CaramOS sửa trong Cinnamon còn áp được lên Cinnamon mới nhất của Mint). Cách dùng trong `tools/qa/README.md`. |

Hai bài về Mint 27 (`research/mint27-migrations-audit.md`, `research/mint27-kiem-tra.md`) đã chuyển sang nhánh `caramos-2.0`.

## Trạng thái (23/12/2026)

- **Thiết kế:** anh đã duyệt. Đã trả lời 4 câu hỏi ngày 19/12, quyết thêm 3 việc ngày 20/12 và 10 việc ngày 21/12, trong đó 8 việc trả lời rà soát vòng 5 (mục 8 của thiết kế). Đã qua 5 vòng soát; vòng 4 có thêm một lần soát lại sau khi sửa.
- **Lịch sử duyệt:** PR #231 (nhắm vào `main`) đã đóng, không merge, vì tài liệu chuyển sang nhánh này. Vòng soát 4 và lần soát lại sau đó sửa thiết kế và bộ test theo các quyết định ngày 20/12 (`reviews/`, PR #237). Kế hoạch giai đoạn 0 và 1 vào nhánh ở PR #238, kèm một chỗ sửa: phần danh sách gói của PKG-05 làm ở GĐ4a, cho khớp thiết kế 4.1.3.
- **Giai đoạn 0:** đã ký. Biên bản `qa-runs/phase-0.md` (7/7 mục đạt), anh OK và merge PR #256 ngày 21/12.
- **Giai đoạn 1:** đã ký. Biên bản `qa-runs/phase-1.md` (8 mục đạt, 2 mục đạt một phần), anh OK và merge PR #263 ngày 21/12. Anh đồng ý để lại sau hai phần thiếu: PKG-04 (so với bản 1.6.x thật của caramos-ota, khi có 1.6.0; `research/phase-2-notes.md` mục 9) và REL-01 (danh sách bước 1.7.x chưa ngắn hơn 1.6.x, M1 mục 2; phần tự tạo `RELEASE_HISTORY` làm ở giai đoạn 2).
- **PPA thử:** anh đã tạo `ppa:vietnamlinuxfamily/caram-os-test` ngày 21/12. Phần 2a đã xong. Bản thử đầu tiên, số 3 (`1.7.0~test3-0caramos1`), lên ngày 21/12: `caramos-desktop` trên PPA chính, caramos-ota trên PPA thử. Cùng ngày, tôi cài thử và kiểm trên hai VM `caram2a` và `caramxfce2a`, cả hai đều qua. Biên bản ở `qa-runs/phase-2.md`, mục 2a.
- **Phần 2b (bộ máy chung của các gói):** xong ngày 23/12, trừ nửa sau của việc 9 (đọc 30 ISO cũ từ SourceForge). Anh đã đồng ý, việc đọc đang chạy từ chiều 23/12. Trước khi có phần đó, bảng nhận dạng file cũ mới đủ cho máy cài từ ISO 1.5.4 và 1.6.0, và chưa ký được TC-MS-16. Kết quả CI ở `qa-runs/phase-2.md`, mục 2b; phần cần VM làm ở 2e. Cách đưa thêm nội dung vào gói, kèm bốn ví dụ, ở `packages/caramos-desktop/README.md`.
- **Phần 2c (tên hệ thống, logo, icon, theme và cấu hình chung):** xong ngày 23/12, đủ 14 việc. Bảng đối chiếu `packages/caramos-desktop/tests/data/coverage-2c.tsv` có một dòng cho mỗi đường dẫn dùng chung mà 1.x ghi: bản 1.7 còn file đó không, nằm ở gói nào, hay bỏ vì sao. CI so từng dòng với gói đã dựng. Kết quả CI ở `qa-runs/phase-2.md`, mục 2c; phần cần VM làm ở 2e. Còn một việc chờ anh trước ngày phát hành: cho biết nguồn của những hình chưa rõ ai làm (mục 6, cuối `plan-phase-2c.md`).
- **Phần 2d (nội dung gói Cinnamon và gói Xfce):** xong ngày 23/12, đủ 12 việc. Bảng đối chiếu `packages/caramos-desktop/tests/data/coverage-2d.tsv` có một dòng cho mỗi đường dẫn và mỗi mặc định của tài khoản mà 1.x ghi, và CI so từng dòng với gói đã dựng. Kết quả CI ở `qa-runs/phase-2.md`, mục 2d; phần cần VM làm ở 2e.
- **Giai đoạn 2:** đã có kế hoạch. `plan-phase-2.md` chia giai đoạn này thành 5 phần (2a tới 2e) và ghi các việc cần anh quyết; `plan-phase-2a.md` là kế hoạch đầy đủ của phần đầu, `plan-phase-2b.md` của phần 2b, `plan-phase-2c.md` của phần 2c, `plan-phase-2d.md` của phần 2d (22/12), `plan-phase-2e.md` của phần 2e (23/12).
