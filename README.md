# Mơ Café · Nâng cấp từ Nhom03_De03_CNPM_QuanLyQuanCafe(3)

## Cập nhật trên Windows

1. Dừng Flask. Sao lưu CSDL QuanLyCafe và thư mục dự án trước khi nâng cấp.
2. Chép nội dung ZIP vào thư mục có requirements.txt. Giữ .env, .venv, .git và thư mục eapp/static/uploads của máy. Nếu còn KiemTraVNPay.bat và tests/test_vnpay.py từ lần kiểm thử trước, xóa đúng hai tệp đó. Không cần nạp lại dữ liệu mẫu.
3. Bật MySQL 8.4. Cài các thư viện đã cập nhật và chạy lệnh bên dưới từ PowerShell. Bước này thêm bảng xu_ly_don, bổ sung cột mon.hinh_anh nếu chưa có, tạo lại trigger chot_kho và cập nhật các view. Không xóa bảng cũ. Script dành cho cấu trúc CSDL của dự án này. Tài khoản MySQL cần quyền tạo bảng, view, trigger và thủ tục.
4. Bổ sung cấu hình VNPay trong .env. Chạy lại Flask và tải mới trình duyệt bằng Ctrl+F5.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m eapp.models
.\.venv\Scripts\python.exe -m eapp.index
```

## Cài mới

Cài Python 3.12 và MySQL Server 8.4. Mở PowerShell tại thư mục dự án và chạy các lệnh dưới đây.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Điền DB_HOST, DB_PORT, DB_USER và DB_PASSWORD trong .env rồi chạy `python -m eapp.models` bằng Python trong .venv. Các lệnh Flask `seed-quan-ly`, `seed-phuc-vu`, `seed-thu-ngan` dùng để tạo tài khoản demo cục bộ nếu cần; `seed-kho-mau` chỉ dùng cho bản thử với kho trống (chạy với `python -m flask --app eapp.index`). Lệnh này nạp 9 món nếu chưa có thực đơn, dùng định mức minh họa và một phiếu nhập. Trước khi thử thanh toán, kiểm tra nguyên liệu và định mức từng món.

| Vai trò | Trang | Số mẫu | Mật khẩu mẫu |
|---|---|---|---|
| Khách hàng | /menu | Tự đăng ký | Tự đặt |
| Phục vụ | /order | 0987654322 | phucvu |
| Thu ngân | /cashier | 0987654323 | thungan |
| Quản lý | /dashboard | 0987654324 | quanly |

Chỉ sử dụng tài khoản mẫu trong môi trường thử riêng. Trước khi mở đường dẫn công khai, tạo tài khoản riêng và khóa các tài khoản có mật khẩu mẫu. Không công khai .env hoặc bật chế độ debug.

## VNPay Sandbox

Đăng ký thông tin merchant thử nghiệm tại https://sandbox.vnpayment.vn/devreg/ và xem hướng dẫn tại https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html. Thêm các biến sau vào .env, thay giá trị minh họa bằng thông tin của bạn. Không gửi khóa bí mật trong chat.

```dotenv
VNP_TMN_CODE=MA_8_KY_TU
VNP_HASH_SECRET='KHOA_BI_MAT_SANDBOX'
VNP_PAYMENT_URL=https://sandbox.vnpayment.vn/paymentv2/vpcpay.html
VNP_PUBLIC_URL=https://ten-mien-cua-ban
SECRET_KEY='CHUOI_NGAU_NHIEN_CO_DINH'
```

Tạo SECRET_KEY riêng một lần bằng lệnh Python bên dưới. Nếu đã có thì giữ nguyên.

```powershell
py -c "import secrets; print(secrets.token_hex(32))"
```

- VNP_PUBLIC_URL là địa chỉ HTTPS gốc của ứng dụng, không gồm đường dẫn. Khi chạy ở cổng 5000, có thể dùng ngrok http 5000 để nhận URL. Chỉ mở trong môi trường thử được kiểm soát.
- Khai báo IPN trên merchant Sandbox là https://ten-mien-cua-ban/vnpay/ipn (GET). Nếu tài khoản không có mục cập nhật IPN, liên hệ VNPay để cấu hình. URL quay lại là https://ten-mien-cua-ban/vnpay/return. Đổi tên miền thì cập nhật cả .env lẫn IPN và khởi động lại.
- Nếu merchant dùng cổng `sandbox.vnpaytest.vn`, đặt `VNP_PAYMENT_URL=https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html`. Pay và QueryDr sẽ dùng cùng cổng. Khi dùng lại merchant từ CloudDataStorage, ứng dụng cũng nhận IPN tại `/api/v1/payments/vnpay/ipn` với cùng cơ chế kiểm tra; ngrok phải chuyển tiếp vào ứng dụng café.
- Khách mở trang từ chính tên miền HTTPS đó để giữ cookie khi quay về. Dùng hồ sơ trình duyệt khác nhau cho khách, phục vụ và thu ngân. Không đăng nhập các vai trò khác nhau trong các tab chung cookie.
- Máy chủ ký yêu cầu theo phiên bản 2.1.0. Return URL kích hoạt QueryDr để kiểm tra kết quả. Chỉ IPN hoặc phản hồi QueryDr hợp lệ mới xác nhận tiền sau khi đối chiếu chữ ký, mã merchant, tham chiếu và số tiền.

### Chẩn đoán kết nối và giao dịch chờ

Chạy từ thư mục dự án chứa `.env`:

```powershell
.\.venv\Scripts\python.exe -m flask --app eapp.index check-db
```

- MySQL 1045: kiểm tra `DB_USER`, `DB_PASSWORD` trong `.env`. Tệp trống hoặc mất cấu hình khiến ứng dụng dùng tài khoản root không có mật khẩu. Ngrok không sửa được lỗi đăng nhập MySQL.
- MySQL 1054/1146: thiếu cột/bảng/view; kiểm tra phiên bản schema trước khi nâng cấp. Không xóa CSDL để thử sửa kết nối.
- VNPay `CONFIG`: bổ sung `VNP_TMN_CODE` và `VNP_HASH_SECRET` đúng merchant Sandbox. `VNP_PUBLIC_URL` phải khớp tên miền ngrok đang chạy; khai báo riêng URL `/vnpay/ipn` với VNPay. `VNP_SERVER_IP` là IP máy chủ gọi QueryDr, mặc định `127.0.0.1` khi thử cục bộ.
- VNPay `99`: lỗi chung của API tra cứu, không phải kết luận giao dịch thất bại. Xem dòng `VNPay QueryDr ... vnp_Message=...` ở console/log máy chủ để biết mô tả từ VNPay. Log không ghi khóa bí mật hay chữ ký. Đơn vẫn chờ xác minh; không thu thêm tiền hoặc sửa trạng thái bằng SQL.
- Khởi động lại Flask sau khi sửa `.env`. Giữ `SECRET_KEY` cố định để bảo toàn phiên và giỏ hàng qua các lần khởi động.

Đặc tả QueryDr: https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr%26refund.html

## Luồng kiểm tra

1. Khách tại quán gửi đơn, theo dõi trong giỏ. Nếu phục vụ không duyệt trong 120 giây, đơn tự hết hạn. Khách vãng lai cần giữ phiên trình duyệt.
2. Phục vụ chọn đơn, kiểm tra món và nhấn Xác nhận thanh toán hoặc Hủy đơn. Nếu tên, đơn vị, đơn giá hay phí thay đổi khi đang mở màn hình, tải lại và kiểm tra trước khi xác nhận.
3. Sau duyệt, giỏ hiện số tiền cuối cùng và nút VNPay. Trước khi mở cổng, phục vụ vẫn có thể hủy. Khi đã khởi tạo giao dịch, hệ thống không cho hủy hoặc tạo giao dịch thứ hai. Liên kết VNPay có thời hạn 15 phút riêng với thời hạn duyệt.
4. IPN thành công chuyển đơn tới thu ngân. Thu ngân kiểm tra mã giao dịch, bấm Xác nhận đối soát để ghi doanh thu, trừ kho và in. Không thu tiền lần hai. Thời điểm ghi doanh thu là lúc đối soát. Nếu thiếu kho khi đối soát, bổ sung nguyên liệu và đối soát lại.
5. Nếu VNPay gửi IPN thất bại dứt điểm với trạng thái 02, khách có thể thử lại hoặc báo phục vụ hủy. Nếu không nhận IPN, kiểm tra kết nối, tên miền và lịch sử giao dịch Sandbox, đề nghị gửi lại IPN. Không tự coi giao dịch hết thời gian là thất bại. Không tự chuyển trạng thái trong SQL.
6. Đặt tại quán cho phép khách vãng lai. Đặt Online yêu cầu đăng nhập tài khoản khách hàng; giỏ hàng được giữ qua bước đăng nhập. Online hiện giữ quy trình gửi thu ngân và trả tại quầy, chưa bổ sung giao hàng. Đơn cũ trước khi nâng cấp chưa có bản ghi theo dõi vẫn xử lý theo luồng cũ.
7. Chốt kho có thể bỏ qua ngày hoặc chốt bù ngày cũ. Đối chiếu lấy tồn hiện tại trừ biến động sau ngày chọn. Việc chốt bù không cộng trừ kho lần nữa và không mở lại các ngày đã chốt để nhập sửa chứng từ.

## Quản lý

Trong **Quản lý → Tài khoản**, các danh mục Khách hàng, Nhân viên phục vụ, Nhân viên thu ngân và Quản lý hiển thị riêng. Xóa tài khoản sẽ thu hồi quyền đăng nhập và giữ hồ sơ liên kết với lịch sử đơn hàng/hóa đơn. Không thể xóa tài khoản quản lý đang đăng nhập. **Quy định** chỉ chỉnh phí phục vụ; đơn giá được chỉnh tại **Danh mục món**. Thêm món yêu cầu ảnh JPG, PNG hoặc WebP tối đa 5 MB; khi sửa món có thể giữ ảnh hiện tại. Ảnh tải lên được lưu trong eapp/static/uploads/dishes và tên tệp được lưu trong mon.hinh_anh. Hãy sao lưu cả thư mục ảnh cùng CSDL.

## Kiểm thử

Chạy .\.venv\Scripts\python.exe -m unittest discover -s tests. Đặt biến TEST_MYSQL=1 để kiểm tra cấu trúc trên CSDL đã nâng cấp. Không dùng giao dịch thật để thử Sandbox.
