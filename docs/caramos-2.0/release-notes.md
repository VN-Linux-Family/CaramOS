# Ghi chú phát hành của CaramOS 2.0 (bản nháp)

Những dòng phải có trong ghi chú của 2.0. Khi đóng số, chép vào mục mới ở đầu `packages/caramos-ota/debian/changelog`, theo mẫu ở bước 3 của [release-process.md](../release-process.md).

```
  * Release notes (vi):
    - Bạn hay gõ lệnh? Vài lệnh cũ không còn nữa: lastb, write, mesg, apt-key
      và gdialog. Máy cài mới cũng không có iwconfig, iwlist và pkcon; muốn
      xem Wi-Fi thì dùng iw hoặc nmcli. Script cũ của bạn có gọi mấy lệnh này
      thì nhớ sửa lại.
  * Release notes (en):
    - If you use the command line: a few old commands are gone, namely lastb,
      write, mesg, apt-key and gdialog. A new installation has no iwconfig,
      iwlist or pkcon either; for Wi-Fi, use iw or nmcli. Check any script of
      yours that calls them.
```
