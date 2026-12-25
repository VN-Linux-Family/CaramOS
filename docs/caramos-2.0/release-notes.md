# Ghi chú phát hành của CaramOS 2.0 (bản nháp)

Những dòng phải có trong ghi chú của 2.0. Khi đóng số, chép vào mục mới ở đầu `packages/caramos-ota/debian/changelog`, theo mẫu ở bước 3 của [release-process.md](../release-process.md).

```
  * Release notes (vi):
    - Bạn hay gõ lệnh? Vài lệnh cũ không còn nữa. Xem Wi-Fi thì dùng iw hoặc
      nmcli thay cho iwconfig và iwlist. lastb, write, mesg, pkcon, apt-key và
      gdialog cũng đã bỏ. Script cũ của bạn có gọi mấy lệnh này thì nhớ sửa lại.
  * Release notes (en):
    - If you use the command line: a few old commands are gone. For Wi-Fi, iw
      and nmcli replace iwconfig and iwlist. lastb, write, mesg, pkcon, apt-key
      and gdialog are gone too, so check any script of yours that calls them.
```
