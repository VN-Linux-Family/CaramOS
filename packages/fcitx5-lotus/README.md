# fcitx5-lotus

Bộ gõ Lotus cho CaramOS 2.x (Ubuntu 26.04 "resolute"): đúng mã nguồn và phần đóng gói của Lotus 7.1.2, không vá gì, dựng
lại với số phiên bản `7.1.2-1+26.04.1`.

## Vì sao cần gói này

Lotus có kho riêng cho từng bản Ubuntu, nhưng gói trong hai kho mang cùng một số (`7.1.2-1`). Hai gói đó khác nhau: bản
cho resolute cần fcitx5 5.1.19 và Qt mới hơn. Khi nâng máy từ 1.x lên 2.x, chương trình cài gói so số phiên bản để biết
gói nào mới, nên cần một số cao hơn để chắc chắn máy nhận bản của resolute.

Máy dùng CaramOS 1.x vẫn dùng gói của Lotus như trước. `Makefile` từ chối dựng cho noble.

## Số phiên bản

`<số của Lotus>+26.04.<N>`: cao hơn bản của Lotus cùng số, thấp hơn bản Lotus kế tiếp (`7.1.2-2`, `7.1.3-1`). Vì vậy:

- Lotus ra bản mới trong kho resolute của họ thì máy 2.x nhận bản đó, gói này không chặn.
- **Trước mỗi đợt mở nâng cấp 1.x lên 2.x, số ở đây phải bằng bản mới nhất của Lotus cho noble.** Nếu Lotus cho noble đã
  lên 7.1.3 mà gói này còn 7.1.2 thì máy vừa nâng cấp không coi gói này là mới hơn.

## Lên bản Lotus mới

Sửa `LOTUS_VERSION` và `UPSTREAM_SHA256` trong `Makefile`, sửa `changelog-entry.txt`, rồi:

```bash
make source       # gói nguồn → build/resolute/
make deb          # dựng như Launchpad, chạy test của Lotus và lintian → build/resolute/debs/
make upload-test  # HEAD lên PPA thử (tools/release/README.md)
make upload       # như trên, lên PPA chính, sau khi đã thử
```

Gói chưa đưa lên PPA nào, và chưa ai báo nhóm Lotus về nó. Giấy phép của Lotus: GPL-3+.
