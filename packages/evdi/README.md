# evdi

Module nhân `evdi` (màn hình cắm qua USB DisplayLink) cho CaramOS 2.x (Ubuntu 26.04 "resolute"): đúng bản
`1.15.1+dfsg-1` của Debian, không vá gì, dựng lại với số `1.15.1+dfsg-1caramos1`.

## Vì sao cần gói này

Bản `1.14.15+dfsg-0ubuntu1` của Ubuntu 26.04 không dựng được cho nhân 7.3 mà CaramOS 2.x dùng. Bản 1.15.1 của Debian dựng
được cho cả 7.0 và 7.3 (`make test`). Phần đóng gói của Debian và của Ubuntu chỉ khác dòng người duy trì và changelog,
nên đây là dựng lại thuần, không có bản vá (`PATCHES` trống, công thức chung `packages/ubuntu-source.mk`).

`evdi` chỉ là phần mở mã. Màn hình DisplayLink còn cần chương trình DisplayLink Manager của Synaptics, không mở mã, không
có trong Ubuntu, người dùng tự cài từ trang của Synaptics. Gói này chỉ giữ cho phần của Ubuntu không vỡ khi lên nhân 7.3.

Máy CaramOS 1.x dùng bản của Ubuntu 24.04 như trước. `Makefile` từ chối dựng cho noble.

## Số phiên bản

`1.15.1+dfsg-1caramos1`: cao hơn bản của Debian và bản Ubuntu dựng lại không đổi (`-1build1`), thấp hơn bản Ubuntu sửa
(`-1ubuntu1`) và bản Debian kế tiếp (`-2`). Lý do như `packages/broadcom-sta/README.md`. Ubuntu có bản mới hơn thì
`tools/qa/rebuild_alerts.py` mở issue; khi đó gói này bỏ đi được nếu bản của Ubuntu dựng được cho nhân của CaramOS.

## Giấy phép

Module: GPL-2. Thư viện `libevdi`: LGPL-2.1. Phần còn lại: Expat (MIT). Cả ba cho phép phát hành lại, kể cả trên PPA;
GPL và LGPL đòi mã nguồn đi kèm, và gói nguồn trên PPA là mã nguồn đó.

## Dựng và thử

```bash
make source       # gói nguồn → build/resolute/
make deb          # các .deb → build/resolute/debs/
make test         # Ubuntu 26.04 + header thật của 7.0.0-56 và 7.3.0-23: DKMS dựng module cho từng nhân
LINTIAN=errors ../../.github/scripts/launchpad-like-build.sh build/resolute/evdi_*.dsc   # như Launchpad
```
