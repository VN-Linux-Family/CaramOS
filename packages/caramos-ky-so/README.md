# caramos-ky-so: Kiểm tra chữ ký PDF và Ký PDF

Hai ứng dụng nhỏ cho chữ ký số Việt Nam trên CaramOS, cài từ App Center (bước **Chữ ký số**, mục **Ký số CaramOS**).

- **Kiểm tra chữ ký PDF** (`caramos-kiem-tra-chu-ky`, chuột phải file PDF > *Kiểm tra chữ ký số*): với mỗi chữ ký,
  cho biết ai ký, nơi cấp chứng thư, thời điểm ký máy người ký ghi, dấu thời gian (giờ và máy chủ), phần đã ký còn
  nguyên vẹn không và sau đó có thêm gì, chữ ký bao toàn bộ file không, chứng thư có dẫn về chứng thư gốc của Việt Nam
  không và còn hiệu lực lúc ký không. Mặc định không gửi gì ra mạng; nút *Kiểm tra thu hồi qua Internet* mới hỏi nơi
  cấp xem chứng thư có bị thu hồi không.
- **Ký PDF** (`caramos-ky-pdf`, chuột phải file PDF > *Ký số bằng USB token*): chọn file, chọn chứng thư trong USB
  token, nhập mã PIN một lần. Chữ ký được thêm theo kiểu cập nhật nối tiếp (chữ ký trước vẫn hợp lệ), có dấu thời gian
  khi máy chủ trả lời, có thể hiện khung chữ ký ở góc dưới bên phải trang, và lưu thành file mới `<tên>-da-ky.pdf`;
  file gốc không bao giờ bị ghi đè.

Gói cũng cài phần mềm đọc thẻ thông minh (pcscd, libccid, OpenSC, opensc-pkcs11, libnss3-tools), thay cho mục
"Hỗ trợ USB token" trước đây. Gói đòi bản OpenSC của CaramOS (`0.25.0~rc1-1ubuntu0.2+caramos1`; trên
resolute là `0.27.0~rc1-1caramos1`, `debian/rules` chọn theo series; công thức ở
`packages/opensc/`): bản OpenSC 0.25 gốc của Ubuntu 24.04 không đọc được token Feitian ePass2003 theo kiểu dữ liệu
riêng của Feitian (ENTERSAFE-ESPK), loại mà phần lớn nhà cung cấp chữ ký số ở Việt Nam phát, và không báo số lần thử
mã PIN của ePass2003. Chi tiết và kết quả giả lập: `reports/Ký số CaramOS - giả lập token USB.md` trong repo CaramOS.

## Nói rõ với người dùng

- Mới thử với token giả lập: SoftHSM2 và một ePass2003 giả lập qua USB/IP (kiểu dữ liệu của OpenSC và kiểu
  ENTERSAFE-ESPK của Feitian), trong máy ảo. **Chưa thử với USB token thật nào.**
- Không nói cơ quan, phần mềm kế toán hay hệ thống quản lý văn bản nào chấp nhận file ký bằng ứng dụng này: chưa ai
  kiểm chứng điều đó.
- Kết quả của *Kiểm tra chữ ký PDF* chỉ để tham khảo: **không thay cho việc xác thực chính thức và không có giá trị
  pháp lý**. Cửa sổ ghi câu này dưới mọi kết quả.
- Các chứng thư gốc đi kèm chỉ dùng để kiểm tra tài liệu (xem dưới).
- Sai mã PIN thì dừng ngay, không thử lại; **lần sai đó token vẫn tính** vào số lần thử, nên không hứa token không
  bao giờ bị khóa.
- Dấu thời gian mặc định của chứng thư không phải của Ban Cơ yếu đến từ một dịch vụ quốc tế (DigiCert, rồi Sectigo).
  NĐ 23/2025 Điều 32 khoản 1: khi cần xác thực thời điểm ký, người nhận kiểm tra dấu thời gian gắn với thông điệp, do
  tổ chức cung cấp dịch vụ tin cậy về dấu thời gian được cấp phép cấp. Bọn mình không khẳng định gì về việc DigiCert
  hay Sectigo có được cấp phép ở Việt Nam hay không. Khi đã dùng dịch vụ quốc tế, cửa sổ Ký PDF nói rõ điều đó và
  gợi ý: nếu nơi nhận cần dấu thời gian của tổ chức được cấp phép ở Việt Nam, nhập địa chỉ máy chủ dấu thời gian của
  nhà cung cấp chữ ký số trong phần Nâng cao. Chứng thư của Ban Cơ yếu vẫn dùng `http://tsa.ca.gov.vn`.

## Cách làm

- **Kiểm tra** dùng pyHanko với các chứng thư gốc đi kèm trong `/usr/share/caramos-ky-so/certs`. Các chứng thư này
  chỉ dùng để kiểm tra tài liệu, **không bao giờ được thêm vào kho tin cậy TLS của hệ thống**, nên không làm trình
  duyệt hay apt tin thêm trang web nào. Thuật toán SHA-1 (chuỗi G1 của Ban Cơ yếu, gốc MIC) vẫn được chấp nhận nhưng
  được báo là thuật toán cũ.
- **Token**: thư viện PKCS#11 là file .so của hãng, có thể treo hoặc làm sập tiến trình. Cửa sổ không tự nạp thư viện
  nào: `probe.py` liệt kê token của từng thư viện trong một tiến trình con có giới hạn thời gian, và `worker.py` ký
  trong một tiến trình con khác. Thư viện được thử theo thứ tự: thư viện chọn trong phần Nâng cao, thư viện của hãng
  (Bit4id cho token Ban Cơ yếu, SafeNet/Thales), thư viện đăng ký với p11-kit (softhsm2 dùng cho thử nghiệm), rồi
  OpenSC. Không bao giờ đoán bằng mẫu `*pkcs11*.so`. Cùng một token thấy qua cả OpenSC và thư viện hãng thì dùng thư
  viện hãng, trừ khi chỉ OpenSC liệt kê được chứng thư.
- **Mã PIN** chỉ gõ trong hộp thoại của ứng dụng, được gửi cho tiến trình ký qua stdin rồi bỏ ngay, không lưu, không
  ghi log, không nằm trên dòng lệnh. Chỉ đăng nhập **một lần** cho cả loạt file: sai mã PIN là dừng ngay, không thử
  lại, và đọc lại cờ của token (`CKF_USER_PIN_COUNT_LOW`, `CKF_USER_PIN_FINAL_TRY`, `CKF_USER_PIN_LOCKED`) để báo còn
  ít lần thử, lần thử cuối, hay đã khóa. Lỗi ở file nào thì dừng ở file đó.
- **Ký**: RSA qua `CKM_SHA256_RSA_PKCS` (nếu token không có thì `CKM_RSA_PKCS` trên DigestInfo), EC qua `CKM_ECDSA`.
  PAdES, SHA-256, chuỗi chứng thư đầy đủ (từ token và các chứng thư đi kèm) nằm trong file.
- **Dấu thời gian**: chứng thư của Ban Cơ yếu dùng máy chủ của Ban Cơ yếu `http://tsa.ca.gov.vn` (Công văn
  689/BCY-CTSBMTT; dấu thời gian dẫn về gốc G2), chứng thư khác dùng máy chủ quốc tế (DigiCert, rồi Sectigo), vì NEAC
  không công bố địa chỉ máy chủ dấu thời gian của các tổ chức được cấp phép. Máy chủ đặt trong phần Nâng cao được thử
  trước. Không máy chủ nào trả lời thì hỏi người dùng có ký không dấu thời gian không. Về dấu thời gian quốc tế và NĐ
  23/2025, xem phần "Nói rõ với người dùng".
- **Kiểm tra dấu thời gian**: dấu thời gian của DigiCert và Sectigo được kiểm tra với gốc của chính hai hãng, để riêng
  trong `certs/tsa-roots/` và chỉ dùng cho dấu thời gian, không bao giờ để tin người ký (người ký chỉ được tin khi dẫn
  về chứng thư gốc của Việt Nam). Một dấu thời gian không kiểm tra được thì giờ của nó được báo là chưa kiểm chứng,
  không được tin hơn đồng hồ máy người ký.
- **Khung chữ ký** là một hình vẽ bằng Pillow với phông Be Vietnam Pro (hoặc DejaVu Sans): chữ chuẩn của PDF không có
  dấu tiếng Việt, và cách nhúng phông của pyHanko cần uharfbuzz mà Ubuntu không đóng gói. Khung nằm theo tọa độ chưa
  xoay của trang (trang xoay 90° thì khung không ở đúng góc dưới bên phải).

## Chứng thư gốc đi kèm

Lấy ngày 2026-12-27 bằng `make certs` (`tools/fetch-certs.py`).

| File | Tên trong cửa sổ | SHA-256 | Nguồn | Nguồn thứ hai |
|---|---|---|---|---|
| `neac-mic-sha1.pem` | Chứng thư gốc quốc gia (MIC, SHA-1) | `CA918D635BB130BEC97639E6AABF7EDBC4EB1310F8058B9419F467AE0230AD8C` | https://rootca.gov.vn/crt/micnrca.crt | Có (CACertUtil của Ban Cơ yếu) |
| `neac-sha256.pem` | Chứng thư gốc quốc gia (SHA-256) | `BAC8BF609AB420A8EE1780D74F4DE5C7F7184959D2A7375B0A75E4C29F0908E7` | https://rootca.gov.vn/crt/vnrca256.p7b | Có (CACertUtil của Ban Cơ yếu) |
| `neac-g3.pem` | Chứng thư gốc quốc gia G3 | `7B3269E7D79AEBBFAE5095F45BBB7074771E690CB7DF02B441062B12F7690ECE` | https://rootca.gov.vn/crt/vnrca-g3.p7b | Chưa có nguồn thứ hai |
| `neac-usbtoken.pem` | Chứng thư gốc quốc gia cho USB token | `41803135F13A6359866E7E6F76DAFD598D496836944A52DD1FAD66B3BF2EE63B` | https://rootca.gov.vn/crt/vnrca-usbtoken.p7b | Chưa có nguồn thứ hai |
| `neac-remote-signing.pem` | Chứng thư gốc quốc gia cho ký số từ xa | `12AFEBA2545F6FC0F31EC130F31BF2D16184A2B5B7CEBCB43CFD1BA35DD4EA46` | https://rootca.gov.vn/crt/vnrca-rs.p7b | Chưa có nguồn thứ hai |
| `neac-mobile-pki.pem` | Chứng thư gốc quốc gia cho SIM ký số | `C75535D65C0FF7480A3D6F393D56DA5F7C92DDCC071F4E9166C3F8D660EF836C` | https://rootca.gov.vn/crt/vnrca-mobilepki.p7b | Chưa có nguồn thứ hai |
| `neac-tsa.pem` | Chứng thư gốc quốc gia cho dấu thời gian | `D343B3C5132F7D1676C3560025AEFEF036FCEEC073C33F18E075B3A21C8F8552` | https://rootca.gov.vn/crt/vnrca-tsa.p7b | Chưa có nguồn thứ hai |
| `neac-ema.pem` | Chứng thư gốc quốc gia EMA | `0D765AEDFE7B12C7D11C7B5737507F24DB22F8AFE24BE140EB5801CB0853A8F9` | https://rootca.gov.vn/crt/vnrca-ema.p7b | Chưa có nguồn thứ hai |
| `vgca-g1.pem` | Ban Cơ yếu Chính phủ (G1) | `F7BC89054CEC7F12730D7B8CD3EB7955B163835087E5EB873EDFB584763B3F90` | https://dichvucong.ca.gov.vn/api/tainguyen/download/bndp344ea56bba2d4bb09ba001ae90339de1 | Có (CACertUtil của Ban Cơ yếu) |
| `vgca-g2.pem` | Ban Cơ yếu Chính phủ (G2) | `F04BA4B459A7C9A1B971AD9B1CB833E695A80C79AEA63B174B66A70EDFE2FDB8` | https://dichvucong.ca.gov.vn/api/tainguyen/download/bndpcaeb9903b59f404facd03035d2c0d8c3 | Có (CACertUtil của Ban Cơ yếu) |

"Nguồn thứ hai": bộ cài chính thức `CACertUtil_20250428.zip` của Ban Cơ yếu
(https://dichvucong.ca.gov.vn/api/tainguyen/download/bndpde72eed47ecd4760bb821f40ab501131) có nhúng sẵn bốn chứng thư
gốc này, cùng SHA-256 (đọc tĩnh các byte, không chạy file .exe). Các gốc mới của NEAC (G3, USB token, ký số từ xa,
SIM ký số, dấu thời gian, EMA) mới có từ 2024–2026 nên chỉ có một nguồn là rootca.gov.vn. Không gốc Việt Nam nào có
trong crt.sh hay danh sách gốc của Microsoft (CCADB), nên không đối chiếu được qua hai nơi đó.

Chứng thư trung gian (chỉ để dựng chuỗi khi không có mạng, không bao giờ được tin riêng):

| File | Số chứng thư | Nguồn |
|---|---|---|
| `neac-public-cas.pem` | 87 | https://rootca.gov.vn/templates/<CA>.html (.p7b links) and https://rootca.gov.vn/crt/vnca-erd.p7b, https://rootca.gov.vn/crt/vnca-lta.p7b |
| `vgca-sub-cas.pem` | 6 | https://dichvucong.ca.gov.vn/api/tainguyen/findbymanhom/CRL (download/<id>) |
| `vgca-cacertutil-cas.pem` | 4 | https://dichvucong.ca.gov.vn/api/tainguyen/download/bndpde72eed47ecd4760bb821f40ab501131 (CACertUtil_20250428/CACertUtil.exe, CA certificates read as bytes) |

Mỗi chứng thư của nhà cung cấp chỉ có hạn vài năm. File PDF ký khi chứng thư còn hạn vẫn được báo là hợp lệ sau khi
chứng thư đó hết hạn, nên chứng thư cũ được giữ lại, không xóa. Khi nhà cung cấp có chứng thư mới thì phải thêm vào gói:
thiếu nó, một file PDF không kèm chứng thư đó sẽ bị báo là không dẫn về chứng thư gốc của Việt Nam. 60 ngày trước khi
chứng thư mới nhất của một dịch vụ hết hạn, `tests/test_ca_certificates.py` in một cảnh báo (GitHub hiện nó ở trang của
lần chạy); cảnh báo không làm test hay bản dựng nào hỏng. Khi đó: chạy `make certs`, xếp chứng thư mới vào dịch vụ của nó
trong `SERVICES` của file test, rồi trả lại các dòng `second_source` của `tsa_roots` trong `sources.json` (viết tay).

## Phát triển

```
make test-docker   # chạy test trong container Ubuntu 24.04 (máy dựng không cần cài thư viện)
make pot           # cập nhật po/caramos-ky-so.pot và po/vi.po
make deb           # dựng .deb trong container
make certs         # tải lại chứng thư gốc và trung gian (cần Internet)
```

Thư viện đóng gói kèm: xem [VENDOR.md](VENDOR.md).

## Gốc chỉ dùng cho dấu thời gian (`certs/tsa-roots/`)

| File | Chứng thư | SHA-256 | Tải từ | Nguồn thứ hai |
| --- | --- | --- | --- | --- |
| digicert-trusted-root-g4.pem | DigiCert Trusted Root G4 | `552F7BDCF1A7AF9E6CE672017F4F12ABF77240C78E761AC203D1D9D20AC89988` | http://cacerts.digicert.com/DigiCertTrustedRootG4.crt | ca-certificates của Ubuntu (danh sách Mozilla), cùng SHA-256 |
| sectigo-time-stamping-root-r46.pem | Sectigo Public Time Stamping Root R46 | `4941B001B8A97E961B7817C9D9E960EC4B056BFC915A8C1AABF6EF6B3AC046A5` | http://crt.sectigo.com/SectigoPublicTimeStampingRootR46.p7c | cùng khóa công khai với chứng thư R46 (do USERTrust ký chéo) mà timestamp.sectigo.com gắn trong dấu thời gian |
| usertrust-rsa.pem | USERTrust RSA Certification Authority | `E793C9B02FD8AA13E21C31228ACCB08119643B749C898964B1746D46C3D4CBD2` | http://crt.sectigo.com/USERTrustRSACertificationAuthority.crt | ca-certificates của Ubuntu (danh sách Mozilla) và crt.usertrust.com, cùng SHA-256 |

Tải ngày 28/11/2026. Hai máy chủ gắn sẵn các chứng thư trung gian trong dấu thời gian (đã xem ngày đó), nên không cần
đóng gói thêm. `make certs` tải lại cả ba.

## Chưa kiểm chứng

- Chưa thử với USB token thật (đã thử bằng token mềm SoftHSM2 trong máy ảo).
- Thư viện Bit4id và SafeNet chỉ được dò theo đường dẫn đã biết; chưa thử với thư viện thật.
- Chưa thử ký số tập trung hay SIM ký số (ứng dụng này chỉ dùng USB token).
- Chưa thử đầu đọc có bàn phím nhập PIN, và trang PDF xoay ngang (`/Rotate`): khung chữ ký đặt theo tọa độ chưa xoay.
- Chưa thử máy chủ dấu thời gian của các nhà cung cấp chữ ký số Việt Nam (NEAC không công bố địa chỉ).

Đã thử (28/11/2026, máy ảo CaramOS 1.5.2 Cinnamon và Xfce): ký bằng token mềm (RSA có dấu thời gian DigiCert, EC
P-256 không dấu thời gian), sai PIN chỉ gọi C_Login một lần, kiểm tra bằng ứng dụng và pdfsig, văn bản thật của Ban Cơ
yếu (7 chữ ký, dẫn về G2, dấu thời gian kiểm tra được), nút *Kiểm tra thu hồi qua Internet* với văn bản đó (nơi cấp
xác nhận chưa thu hồi), lệnh chuột phải trong Nemo ở cả hai bản, cài và gỡ qua App Center.
