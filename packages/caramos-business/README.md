# caramos-business (CaramOS Doanh nghiệp)

Gói cho công ty dùng CaramOS. Một **máy quản lý** quản lý các **máy nhân viên** trong mạng nội bộ: hình nền, Desktop và Tài liệu trên máy chủ, ổ dùng chung, trình duyệt (trang chủ, dấu trang, chặn trang web theo giờ, tìm kiếm an toàn), máy in, Wi-Fi, ứng dụng bắt buộc và bị cấm, lịch bật/tắt máy, USB lưu trữ, khóa màn hình, tường lửa, máy dùng chung (phiên khách, đóng băng với giờ bảo trì), bản lưu hệ thống bằng Timeshift, theo cả công ty, từng phòng ban hoặc từng máy. Có danh sách máy với tình trạng, thao tác tức thì (khóa máy, tin nhắn, khởi động lại, tắt máy, cập nhật), phiếu hỗ trợ và hỗ trợ từ xa khi nhân viên đồng ý, tài sản với lịch sử và biên bản bàn giao, báo cáo bản quyền phần mềm, báo cáo an toàn, nhật ký và sao lưu. Từ bản 0.4, vai máy quản lý chuyển được sang máy khác qua mạng, các máy nhân viên không phải ghép lại.

Máy nhân viên ghép bằng mã 6 số (kiểm tra bằng SPAKE2, mã không đi qua mạng), hoặc bằng tệp ghép máy cho nhiều máy, kể cả các bản sao ổ đĩa của phòng máy khi khởi động lần đầu; người quản trị có thể duyệt từng máy.

**Mọi tính năng đều tắt sẵn**: máy nhân viên chỉ thay đổi khi người quản trị bật một tính năng. Không bao giờ xóa tệp của nhân viên, không theo dõi lén: không chụp màn hình, không ghi phím, không lưu lịch sử web, không định vị.

Người dùng cài gói từ App Center, mục "Doanh nghiệp". Gói nằm trên PPA của CaramOS và hiện miễn phí. Hướng dẫn cho người quản trị: `HUONG-DAN.md` (cài cùng gói, ở `/usr/share/doc/caramos-business/`).

## Cách chạy

| Phần | Ngôn ngữ | Chạy ở đâu |
|---|---|---|
| Cửa sổ `caramos-business` | Python, GTK 4 / libadwaita | cả hai vai |
| `caramos-business --prompt …`, `--help-request` | Python, GTK 4 | máy nhân viên: tin nhắn, đếm ngược, hỏi đồng ý, thanh báo hỗ trợ từ xa, thông báo, nhờ IT hỗ trợ |
| `caramos-business-helper` (qua pkexec) | Python | việc cần quyền root: chọn vai, ghép máy (mã, tệp), duyệt máy, tệp ghép máy, lưu thiết lập, gửi thao tác, phiếu hỗ trợ, tài sản, bản quyền, sao lưu, khôi phục, chuyển và nhận vai máy quản lý, hỗ trợ từ xa, chuẩn bị ảnh đĩa |
| `caramos-business-server.service` | Python | máy quản lý: trả lời máy nhân viên trong mạng LAN (ghép máy SPAKE2, tệp ghép máy, thiết lập, phiếu hỗ trợ), giữ kết nối chờ thao tác, gửi Wake-on-LAN (cả giờ bảo trì); khi chuyển vai: gửi bản sao có mã hóa cho máy mới rồi tự xóa chìa khóa |
| `caramos-business-enroll.service` | Python (helper) | bản sao ổ đĩa của phòng máy: tự ghép khi khởi động lần đầu; tắt sẵn, `prepare-image` mới bật |
| `caramos-business-agent.service` | Rust (`agent/`) | máy nhân viên: lấy thiết lập đã ký, áp dụng, báo về máy quản lý |
| `caramos-business-agent session` (autostart; trong phiên đã mở lúc ghép máy thì dịch vụ khởi động nó) | Rust | máy nhân viên, trong phiên của từng người: thông báo của công ty trước, rồi hình nền, thư mục |

Hai bên nói chuyện theo `PROTOCOL.md` (phần 2 là bản 0.2, phần 3 là bản 0.3, phần 4 là bản 0.4: chuyển vai máy quản lý):
- Máy quản lý ký thiết lập và thao tác bằng khóa Ed25519; máy nhân viên ghi nhớ khóa đó lúc ghép máy (mã 6 số qua SPAKE2 với `python3-spake2`, hoặc tệp ghép máy).
- Mỗi máy nhân viên có khóa X25519 riêng: mọi yêu cầu có mã HMAC (từ 0.3 cả `GET /policy` và `/files`), mật khẩu Wi-Fi và khóa hỗ trợ từ xa được mã hóa riêng cho từng máy.
- `tests/protocol-examples/` (và `v2/`, `v3/`) là dữ liệu mẫu dùng chung cho test Python và test Rust; `v3/make_v3.py` tạo lại dữ liệu của bản 0.3.
- Mẫu biên bản bàn giao `usr/share/caramos-business/templates/bien-ban-ban-giao-tai-san.docx` do `tools/make-handover-template.py` tạo ra (byte giống hệt mỗi lần chạy); test so tệp đã commit với tệp công cụ tạo.

Cài gói xong, dịch vụ chưa chạy. Chỉ khi chọn vai trong cửa sổ thì helper mới bật dịch vụ của vai đó.

## Làm việc

```bash
make test          # test Python (cần python3-spake2; test xuất Excel cần python3-openpyxl)
agent/build.sh     # dựng và test phần Rust trong container Ubuntu 24.04 (rustc-1.85, cargo-1.85)
make pot           # sau khi đổi chữ trong giao diện: cập nhật po/, rồi dịch po/vi.po
make deb           # dựng .deb trong container
make source        # gói nguồn cho PPA
make upload-test   # HEAD lên PPA thử (kiểm tra, dựng, ký, gửi: tools/release/README.md)
make upload        # như trên, lên PPA chính, sau khi đã thử; hỏi gõ lại số phiên bản
```

## Các crate Rust trong `agent/vendor`

Launchpad dựng gói không có mạng, nên mọi crate của Rust nằm sẵn trong `agent/vendor`, đúng như `cargo vendor` ghi ra. Không sửa tay tệp nào ở đó: lần lấy lại sau sẽ mất.

**Khi nào xem lại:** mỗi lần phát hành gói này, và ngay khi có cảnh báo bảo mật chạm tới một crate mà agent dùng. **Ai xem:** người phát hành gói, theo các bước dưới đây, trước `make upload-test`.

1. Hỏi danh sách cảnh báo của RustSec (cần mạng, khoảng 5 phút vì phải dựng `cargo-audit`; 0.22.1 là bản mới nhất chạy được với Rust 1.85):

   ```bash
   agent/build.sh shell
   # trong container:
   export CARGO_HOME=/tmp/cargo   # ngoài agent/, nếu không cargo chỉ tìm trong agent/vendor
   cargo-1.85 install --locked --root /tmp cargo-audit@0.22.1
   /tmp/bin/cargo-audit audit --file /src/agent/Cargo.lock
   ```

2. Đọc từng cảnh báo: phần có lỗi có được dựng vào agent không, agent có gọi tới không. Không thì ghi lý do vào bảng dưới. Có thì nâng crate đó ngay, không đợi lần phát hành sau.
3. Nâng một crate: làm theo mục "Dependencies" của `agent/README.md`. `agent/build.sh vendor` lấy các crate của `Cargo.lock` về `agent/vendor`, và dừng khi `Cargo.lock` không khớp với `Cargo.toml` hay với crates.io. Rồi chạy `agent/build.sh` để dựng và test.
4. Kiểm lần cuối: commit, chạy lại `agent/build.sh vendor`, `git status` phải sạch.

Cảnh báo đã xem và không chạm tới agent:

| Cảnh báo | Crate | Vì sao không sao | Xem ngày |
|---|---|---|---|
| RUSTSEC-2026-0620 | curve25519-dalek 4.1.3 | chỉ phần AVX-512, phần này chỉ có khi dựng bằng Rust nightly; Launchpad dựng bằng Rust 1.85 bản ổn định | 24/12/2026 |
| RUSTSEC-2026-0649, RUSTSEC-2026-0650 | serde_json 1.0.140 | chỉ khi bật tính năng `raw_value`; agent không bật | 24/12/2026 |
| RUSTSEC-2026-0659 | serde_json 1.0.140 | chỉ khi đọc JSON vào bảng có khóa kiểu `bool`; agent không có bảng nào như vậy | 24/12/2026 |
| RUSTSEC-2026-0592 | url 2.5.8 | chỉ hàm `Url::origin()`; agent và ureq không gọi | 24/12/2026 |
