# Cổng GĐ4a: TC-ROL-15 trên máy

Ngày 24/12/2026, giờ Việt Nam, 12:47 tới 13:10. Case trong [qa.md](../../qa.md): gói PPA chỉ lên tới số mà caramos-ota đang cài ghi trong danh sách `ppa_packages.json`.

Kết quả: **đạt**. Bản `caramos-business` mới nằm một mình trên kho thì máy không lấy, cả ở lần kiểm hằng ngày lẫn ở cập nhật nền. Khi có bản sửa nóng của caramos-ota ghi bản đó trong danh sách, cùng một lần kiểm đưa caramos-ota lên trước, rồi tới `caramos-business`.

Phần CI của case này là `test_a_package_without_a_release_waits_for_one` trong [test_engine_chain.py](../../../../packages/caramos-ota/tests/test_engine_chain.py). Test đó xanh ở lần chạy PR checks [51509173029](https://github.com/VN-Linux-Family/CaramOS/actions/runs/51509173029) trên `b7754ce0` của `caramos-1.7-packages`. Từ `b7754ce0` tới commit của nhánh này, `test_engine_chain.py`, `own_apps.py` và `release_packages.py` không đổi.

## Máy

- `qa-rol15-c`, Cinnamon, trong phòng thử, dựng từ đĩa gốc `caramos160c`, tức là cài từ ISO 1.6.0 đã phát hành. Đĩa gốc từ ISO của N = 14 (`base-qa-b4-n14c`) không còn trong phòng thử nên dùng đĩa này.
- `STATS=no` và hai timer của caramos-ota bị khóa trước mọi lần kiểm. Nhóm cố định là 50 (`CARAMOS_OTA_ROLLOUT_BUCKET=50`). Báo cáo và câu hỏi tỷ lệ chỉ tới trang giả trong máy (`fake_landing.py` ở 127.0.0.1:8017, `caramos.vietnamlinuxfamily.net` trỏ về 127.0.0.1). Không có báo cáo nào đi ra ngoài.
- Kho thay cho PPA thử: một kho có chữ ký nằm ngay trong máy, cách làm của job 10b-7 (apt hỏi PPA thử thì proxy trả kho này). Không tải gì lên PPA. Bốn trạng thái của kho:
  - `n1`: 1.7.0 (bản dựng của 10b-7 từ `2e70e81b`) và `caramos-business` 0.4.3, đúng bản PPA thử đang có.
  - `n2`: `n1` thêm `caramos-business` 0.4.99, không có caramos-ota mới.
  - `n3`: `n2` thêm `caramos-ota` và các gói `caramos-desktop` bản `1.7.0.1~test95-0caramos1`. Đây là bản sao 1.7.0 của 10b-7, thêm một dòng changelog, còn trong `ppa_packages.json` thì `release` là `1.7.0.1` và `caramos-business` là `0.4.99`. Dựng trong phòng thử bằng `dpkg-buildpackage` (nocheck).
- `caramos-business` 0.4.99 là gói 0.4.3 của PPA thử, chỉ đổi số trong `DEBIAN/control`. Lý do: gói nguồn cần cargo/rustc 1.85, và phòng thử không có sẵn. Với case này chỉ số phiên bản là quan trọng.
- Đề bài định dùng số `0.4.99~test1`, nhưng danh sách không nhận số đó: `release_packages.parse` từ chối mọi bản có `~test` ("caramos-business 0.4.99~test1 is a test build"). Đó là một chốt chặn đúng, nên ở đây dùng `0.4.99`. Số này chỉ có trong máy thử.

Công cụ: `plan-4a-release/rol15` (kit chép từ `10b7`; `build.sh`, `mkppa.sh`, `prep.sh`, `s1.sh`, `s2.sh`, `s2b.sh`, `s3.sh`). Bản ghi đầy đủ: `s1.out`, `s2.out`, `s23.out` ở cùng chỗ.

## Bước 0: lên 1.7.0 và cài caramos-business 0.4.3

Trang giả trả 1.7.0 = 100, kho `n1`. `qa.py check` chạy `caramos-ota-check.service` (85 s):

```
OTA self-update before version: 1.6.0-0caramos1
OTA self-update after version: 1.7.0-0caramos1
Automatic update to 1.7.0 finished
changed packages: 2 caramos-app-center 1.4.4 -> 1.4.5; caramos-ota 1.6.0-0caramos1 -> 1.7.0-0caramos1
```

Sau đó cài `caramos-business` như App Center: `apt-get install -y caramos-business`. apt lấy 0.4.3 từ kho thay PPA thử (main PPA có 0.4.2).

| | trước | sau |
|---|---|---|
| caramos-ota | 1.6.0-0caramos1 | 1.7.0-0caramos1 |
| caramos-business | chưa cài | 0.4.3 |

Snapshot `v170`.

## Bước 1: caramos-business 0.4.99 lên kho, không có caramos-ota mới

Kho `n2`. `apt-cache policy`: `caramos-business` Installed 0.4.3, Candidate 0.4.99; `caramos-ota` Installed và Candidate đều 1.7.0-0caramos1.

1. Cập nhật nền qua unit (`caramos-ota-system-update.service`, 148 s): cài 150 gói an ninh, 231 gói để lần sau, `caramos-business` vẫn 0.4.3.
2. `sudo caramos-ota --system-update` bằng tay: thoát 0, log có `System update skipped: caramos-business (caramos-ppa)`, `caramos-business` vẫn 0.4.3. Snapshot `n2done`.
3. Lần kiểm hằng ngày: ở `s2.sh` lần kiểm này không chạy. Sau khi quay về snapshot, `caramos-ota-check.service` bị che trong lúc máy chạy, như các script của 10b-7 đã biết, nên unit trả về ngay sau 1 s mà không ghi gì. Lỗi nằm ở script thử, không phải ở caramos-ota. Chạy lại ở `s2b.sh`: quay về `n2done`, bỏ che bằng `systemctl unmask --runtime`, rồi kiểm (8 s):

```
OTA self-update before version: 1.7.0-0caramos1
OTA self-update after version: 1.7.0-0caramos1
caramos-business 0.4.99 is on the PPA, but this caramos-ota does not list it: not updated (0.4.3)
Migration update detection complete: 0 pending migration(s); target 1.7.0; available=False
Automatic update: no update is waiting
changed packages: 0
```

4. Cập nhật nền qua unit thêm một lần sau lần kiểm (121 s, 136 gói an ninh): `caramos-business` vẫn 0.4.3.

| | trước | sau bước 1 |
|---|---|---|
| caramos-ota | 1.7.0-0caramos1 | 1.7.0-0caramos1 |
| caramos-business | 0.4.3 | 0.4.3 |

## Bước 2: bản sửa nóng 1.7.0.1~test95 ghi caramos-business 0.4.99, 100%

Trang giả trả 1.7.0.1 = 100 và 1.7.0.1~test95 = 100, kho `n3`. `apt-cache policy caramos-ota`: Candidate 1.7.0.1~test95-0caramos1. Một lần kiểm qua unit (26 s):

```
13:08:29 OTA self-update before version: 1.7.0-0caramos1
         Rollout 1.7.0.1~test95: 100%
         Rollout 1.7.0.1~test95: goes: it is out for every computer (100%), this computer's group is not looked at
13:08:32 Running: apt-get ... install --yes -- caramos-ota=1.7.0.1~test95-0caramos1
13:08:47 OTA self-update after version: 1.7.0.1~test95-0caramos1
         Re-execing caramos-ota after self-update: caramos-ota --check --skip-self-update
13:08:50 Rollout 1.7.0.1~test95: goes: it is out for every computer (100%), ...
         Updating CaramOS packages: caramos-business 0.4.3 → 0.4.99
13:08:51 Running: apt-get ... install --yes --no-remove -o APT::Get::AutomaticRemove=false -- caramos-business=0.4.99
changed packages: 2 caramos-business 0.4.3 -> 0.4.99; caramos-ota 1.7.0-0caramos1 -> 1.7.0.1~test95-0caramos1
requests to the site: /api/rollout?release=1.7.0.1~test95 (hai lần)
rollout.json: {"schema": 1, "releases": {"1.7.0.1~test95": {"asked": ..., "percent": 100}}}
dpkg --audit: empty | apt-get check: fine
```

| | trước | sau bước 2 |
|---|---|---|
| caramos-ota | 1.7.0-0caramos1 | 1.7.0.1~test95-0caramos1 |
| caramos-business | 0.4.3 | 0.4.99 |

Cả hai gói lên trong cùng một lần kiểm, caramos-ota trước, `caramos-business` sau. Không có báo cáo nào: máy để `STATS=no`.

## Dọn

13:10: đã xóa máy `qa-rol15-c`, trả khóa phòng thử (`rol15b`, `rol15c`), xóa bản sao trong `/tmp` và worktree tạm của kit.

## Lỗi nhỏ và chỗ chưa xem, để sau 1.7.0 (anh đồng ý 24/12)

- Máy này không có gói `caramos-desktop` nào: từ 1.6.0 lên 1.7.0 chỉ có caramos-ota và App Center đổi, vì máy không qua bàn giao. Vì vậy chưa xem các gói `caramos-desktop` 1.7.0.1~test95 lên cùng lúc với `caramos-business` trên một máy đã bàn giao. Danh sách xử lý các gói đó theo số release (`with_this_release`), không theo số trong danh sách, nên chuyện đó không đổi kết quả của case này.
- Sau khi tự nâng, lần chạy lại vẫn ghi `Starting caramos-ota 1.7.0-0caramos1`, vì `TOOL_VERSION` trong `constants.py` là số mà `prepare-release` ghi vào, và bản sao ở đây chỉ thêm dòng changelog. Bản phát hành thật ghi đúng số. Đây là chỗ thiếu của bản dựng thử, không phải của caramos-ota. Bản dựng thử từ `stamp_test_build.py` cũng sẽ ghi số cũ như vậy.
- Các lần cập nhật nền bằng unit không ghi dòng nào về `caramos-business`. Chỉ lần chạy bằng tay ghi `System update skipped: caramos-business (caramos-ppa)`. Gói vẫn được giữ đúng ở cả hai cách.
- Trên máy 1.6.0, `apt-cache policy` thấy `caramos-settings-common 1.7.0~test3-0caramos1` trên PPA chính (`caram-os`). Chuyện này đã biết: bản thử số 3 của `caramos-desktop` được đưa lên PPA chính ngày 21/12 ([phase-2.md](../phase-2.md)). Máy không cài gói nào trong số đó.
