# BOOT-04, BOOT-01 và BOOT-05 cạnh Windows thật

Ngày 24/12/2026, giờ Việt Nam. Các lần chạy trước chỉ có một tệp thế chỗ ở đường dẫn của Windows. Lần này máy có Windows 11 thật.

## Máy và cách làm

- Máy ảo trong phòng thử: UEFI, Secure Boot bật với khóa của Microsoft, TPM 2.0 (swtpm), 4 GB RAM, đĩa SATA 64 GB.
- Windows 11 Enterprise Evaluation 25H2 (26200.6584, bản dùng thử 90 ngày) tải thẳng từ máy chủ của Microsoft, sha256 `a61adeab…`.
  Cài không người bấm, không mạng, một tài khoản tại máy. Không tìm thấy bảng sha256 của Microsoft để so; kích thước đúng như máy chủ báo.
  Xong bài thử thì ISO, máy và đĩa bị xóa.
- Mỗi lần vào Windows, một script trong máy ghi lại giờ, múi giờ, Secure Boot rồi tự tắt máy sau một phút. Nhờ vậy biết chắc Windows đã vào tới màn hình làm việc.
- Đồng hồ: máy không hỏi được máy chủ giờ nào, đồng hồ phần cứng chạy theo giờ địa phương như Windows để lại. Giờ của máy so với giờ của phòng thử.
- Kho gói là kho giả của phòng thử, số `1.7.0~test191` và `1.7.0.1~test191`, dựng từ `b06faab2`.

## BOOT-04: Mint 22.3 cạnh Windows, chuyển sang CaramOS (đạt trên bản thử)

Trình cài đặt của Mint thu nhỏ phân vùng Windows và cài Mint vào chỗ trống ("Cài Linux Mint bên cạnh Windows Boot Manager").
Trước khi chuyển, menu có Linux Mint và Windows, vào được cả hai. Chuyển bằng cửa sổ của caramos-convert 1.0.0 (cùng mã với `51ff0348`), hết khoảng 70 giây, không lỗi.

| Mong đợi | Thấy |
|---|---|
| Secure Boot vẫn bật | bật ở mọi lần khởi động, cả bên Windows |
| Menu có CaramOS và Windows, vào được cả hai | "CaramOS 1.7.0.1 Cinnamon", "Windows Boot Manager (on /dev/sda1)"; vào được cả hai, trước và sau khi cài lại GRUB |
| Cài lại `grub-efi-amd64-signed`, `shim-signed` thì có `/EFI/caramos` và mục "CaramOS" | có `/EFI/caramos` (shim, grub, mm) và Boot0001 "CaramOS", đứng đầu thứ tự khởi động. Ngay sau khi chuyển, trước lần cài lại này, máy vẫn khởi động bằng mục cũ "Ubuntu" |
| Phần của Windows không bị đụng | `/EFI/Microsoft` có 145 tệp, sha256 từng tệp giống hệt trước và sau lần chuyển, trước và sau lần cài lại GRUB. Mục "Windows Boot Manager" giữ nguyên và vẫn vào thẳng Windows được. Chỉ chính Windows sửa ba tệp của nó khi khởi động: `BCD`, `BCD.LOG`, `BOOTSTAT.DAT` |
| Mục cũ của Mint không làm hỏng gì | mục "Ubuntu" và `/EFI/ubuntu` còn đó, đứng sau "CaramOS" |
| Xóa mục "CaramOS" thì máy vẫn khởi động | khởi động bằng mục "Ubuntu", ra đúng menu CaramOS và vào CaramOS |

## BOOT-01: CaramOS 1.6.0 cạnh Windows, rồi bàn giao cho gói (đạt trên bản thử)

Máy bắt đầu từ ISO 1.6.0, vì ISO 1.5.4 không còn trên máy chủ tải về. Trình cài đặt cài CaramOS cạnh Windows. Máy tự lên 1.6.0.1, rồi 1.7.0
bằng lần kiểm hằng ngày, sau đó bàn giao ở 1.7.0.1: lần kiểm hằng ngày tải gói, bàn giao chạy trong lần khởi động lại kế tiếp (22 giây trước màn hình đăng nhập).
Sau bàn giao: `dpkg --audit` rỗng, không unit nào lỗi, `handover-done` ghi 1.7.0.1.

| Lúc | Mục EFI, thư mục EFI | Menu GRUB | Vào Windows | Vào CaramOS |
|---|---|---|---|---|
| 1.6.0, chưa cập nhật | "CaramOS" đứng đầu, "Windows Boot Manager"; `/EFI/caramos`, `/EFI/Microsoft` | CaramOS 1.6.0, Windows | được | được |
| 1.7.0, ngay trước bàn giao | không đổi | CaramOS 1.7.0, Windows | không thử riêng | được |
| Sau bàn giao | không đổi: không mục mới, không mục đổi tên | CaramOS, Windows | được | được, cả sau khi Windows chạy xen giữa |
| Sau `update-grub` và khởi động lại | không đổi | CaramOS 1.7.0.1, Windows | được | được, cả sau khi Windows chạy xen giữa |
| Sau khi cài lại `grub-efi-amd64-signed`, `shim-signed` | không đổi | như trên | được | được |

Secure Boot bật ở mọi lần. 145 tệp trong `/EFI/Microsoft` giống hệt trước và sau bàn giao, trước và sau `update-grub`; chỉ chính Windows sửa `BCD`, `BCD.LOG`, `BOOTSTAT.DAT`.
Riêng ở lần khởi động thực hiện bàn giao, menu còn ghi "CaramOS 1.7.0"; từ lần sau là "CaramOS 1.7.0.1". Nhiều khả năng do `adjust-grub-title` có sẵn của Linux Mint sửa tên lúc máy chạy.

## BOOT-05, phần máy cạnh Windows (đạt trên bản thử)

- `/etc/default/grub` có lại dòng `GRUB_DISTRIBUTOR` gốc của Mint. Đó là dòng duy nhất đổi; `GRUB_TIMEOUT=10`, `GRUB_TIMEOUT_STYLE=hidden` và các dòng khác giữ nguyên.
- Có `/etc/default/grub.d/60_caramos.cfg`; menu ghi CaramOS sau `update-grub`.
- Sau `update-grub` và khởi động lại vẫn vào được Windows; `efibootmgr` không có mục mới hay mục đổi tên.
- Phần máy BIOS (QA-C-154) đã có trong [phase-4b.md](../phase-4b.md), không chạy lại ở đây.

## Đồng hồ (đạt)

Windows ghi giờ địa phương vào đồng hồ phần cứng. Trình cài đặt của Mint và của CaramOS thấy Windows thì tự đặt máy đọc đồng hồ theo giờ địa phương
(`/etc/adjtime` ghi `LOCAL`). Chuyển từ Mint và bàn giao đều không đụng vào dòng đó.

- Máy chuyển từ Mint: 6 lần đo, trước và sau khi chuyển, 4 lần trong đó ngay sau khi Windows chạy: lệch tối đa 1 giây.
- Máy bàn giao: 10 lần đo, từ 1.6.0 tới sau bàn giao, 4 lần ngay sau khi Windows chạy: lệch tối đa 2 giây, tính cả độ trễ của phép đo.
- Giờ bên Windows cũng đúng ở mọi lần sau khi đồng hồ phần cứng đã đúng.
- Ngay sau khi cài, đồng hồ phần cứng còn giữ giờ UTC do phiên chạy thử ghi, nên Windows không mạng chậm 7 giờ. Mint 22.3 nguyên bản cũng vậy, không phải do việc chuyển hay bàn giao.

## Lỗi và điều cần biết

| Mức | Điều thấy |
|---|---|
| Nhẹ, chỉ là câu chữ | Sau khi chuyển từ Mint, dòng hướng dẫn trong menu GRUB thành tiếng Anh ("The highlighted entry will be executed automatically…"), trước đó là tiếng Việt. caramos-convert chạy apt không có `LANG` (`view.environment()`), mà GRUB lấy ngôn ngữ của menu từ biến đó. Đã thử lại: `update-grub` không có `LANG` thì menu mất dòng `set lang`, có `LANG=vi_VN` thì có. Lần `update-grub` sau có `LANG` thì tự hết. Máy bàn giao không bị. Gợi ý sửa: `caramos_boot_menu` trong `packages/caramos-desktop/lib/boot.sh` đọc `LANG` từ `/etc/default/locale` khi gọi `update-grub`. |
| Không phải lỗi | Máy khởi động lại khi mới vào màn hình làm việc chưa tới khoảng 90 giây thì menu lần sau đếm 30 giây thay vì 10. Đó là thiết kế của `caramos-boot-success`; đã thấy dấu `recordfail` tự mất sau 91 giây. Người dùng hai hệ điều hành dễ gặp hơn người khác. |

## Chưa thử

- Windows bật "khởi động nhanh" (ngủ đông khi tắt máy): firmware có Secure Boot của máy ảo không hỗ trợ ngủ đông.
- Ổ Windows mã hóa BitLocker: ổ của máy thử không mã hóa.
- Máy QA-C-DUAL đúng như qa.md: Windows 10 và ISO 1.5.4. Ở đây là Windows 11 và ISO 1.6.0.
- Máy thật.
