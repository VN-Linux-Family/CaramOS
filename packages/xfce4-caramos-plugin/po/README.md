# Bản dịch của launcher

Chữ của launcher (`src/launcher/`), của tên ứng dụng trên thanh trên (`src/appname/`) và của không gian làm việc (`src/workspaces/`) viết bằng tiếng Anh trong mã, tiếng Việt nằm ở `vi.po` (domain `caramos-launcher`).
Gói này tự mang bản dịch của launcher, nên plugin mới hơn caramos-ota vẫn không hiện chữ chưa dịch. Control Center vẫn
dùng domain `caramos-control-center` của caramos-ota.

Sau khi sửa chữ trong mã:

```bash
cd packages/xfce4-caramos-plugin
xgettext --language=C --from-code=UTF-8 --keyword=_ --add-comments=Translators: \
  --package-name=caramos-launcher -o po/caramos-launcher.pot src/launcher/*.[ch] src/appname/*.c src/workspaces/*.c
xgettext --language=C --from-code=UTF-8 --keyword --keyword=P_ --join-existing --add-comments=Translators: \
  --package-name=caramos-launcher -o po/caramos-launcher.pot src/control-center/*.c
msgmerge --update --backup=none po/vi.po po/caramos-launcher.pot
msgfmt --check --statistics -o /dev/null po/vi.po
```

`tests/test-launcher.py` kiểm tra template khớp mã và mọi chữ đều đã dịch.
