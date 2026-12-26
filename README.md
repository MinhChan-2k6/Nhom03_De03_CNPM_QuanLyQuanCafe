# Mơ Café · Trang chủ và API gọi món

Mở thư mục chứa requirements.txt trong PyCharm. Dùng MySQL Server 8.4. Nếu đã có .venv và .env từ P02, giữ nguyên hai tệp/thư mục đó. Xem phần cấu hình phía dưới nếu cài mới.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m eapp.models
.\.venv\Scripts\python.exe -m flask --app eapp.index seed-menu
.\.venv\Scripts\python.exe -m eapp.index
```

Truy cập http://127.0.0.1:5000/. Có thể bỏ bước models nếu đã khởi tạo đúng P02. Lệnh seed-menu là tùy chọn, thêm 9 món vào bảng mon trống. Nếu đã có bất kỳ món nào, lệnh giữ nguyên thực đơn. Không có định mức cho món mẫu, cần bổ sung định mức và chuẩn bị tồn trước bước thu tiền sau này. Khi chưa có dòng nào trong bảng, trang cho thử giỏ nhưng không gửi yêu cầu thật. Cần MySQL để tải dữ liệu.

## Chỉnh thông tin quán

Tên, địa chỉ, giờ và giá mẫu là giả định. Sửa SHOP trong eapp/menu.py và nội dung giới thiệu trong eapp/templates/index.html trước khi dùng thật. Các ảnh WebP minh họa được tạo cho bản mẫu. Font Be Vietnam Pro và Fraunces lưu cục bộ kèm giấy phép. CSS riêng cho trang chủ. Các trang quản trị giữ nguyên.

Bảng mon của P02 chưa có ảnh, mô tả, nhóm món. eapp/utils.py ghép thông tin trong PRODUCTS theo tên. Tên lạ sẽ dùng ô chữ và phân nhóm theo đơn vị. Khi có bảng danh mục và ảnh chính thức, thay nguồn dữ liệu ở dao.catalog và utils.product, giữ các trường JSON dưới đây. Sửa giá bán thật ở MySQL.

## Flask API

Dùng cookie session cùng nguồn. Mở GET / để có thẻ meta csrf. Với POST, PUT và DELETE gửi X-CSRF-Token từ thẻ này. Các body dùng application/json. Trong .env đặt SECRET_KEY ngẫu nhiên ổn định để giữ phiên khi khởi động lại, không chia sẻ khóa.

| Phương thức và đường dẫn | Dữ liệu và kết quả |
|---|---|
| GET /api/menu | items, preview, rate_bp. Mỗi món có id, name, category, description, unit, price, image. Nhóm coffee, tea, snack, other |
| GET /api/carts | items với quantity và amount, count, subtotal, rate_bp, fee, total, unavailable, preview |
| POST /api/carts | {"id":1,"quantity":1} cộng vào giỏ, trả giỏ mới |
| PUT /api/carts/1 | {"quantity":2} đặt số lượng, trả giỏ mới |
| DELETE /api/carts/1 hoặc DELETE /api/carts | Xóa một món hoặc cả giỏ |
| POST /api/orders | {"mode":"TAI_QUAN","total":26250} hoặc ONLINE. Thành công HTTP 201 với id, mode, total |

Lỗi JSON có trường error. Giá theo đồng và phí theo điểm cơ bản. Backend tính lại tổng, từ chối nếu khác số tiền đã xem. 1–10 mã món khác nhau. Giỏ lưu theo phiên, chỉ lưu mã món và số lượng. Yêu cầu và chi tiết ghi vào yeu_cau_goi_mon và ct_yeu_cau trong cùng giao dịch. Hiện khách vãng lai dùng ma_khach NULL, sau này tài khoản đăng nhập cần có ma_nd. Chưa lập hóa đơn, trừ kho, thu tiền hay giao hàng. Không tự gửi lại POST khi mất kết nối vì chưa có khóa chống lặp giữa các yêu cầu đồng thời.

## Cấu hình môi trường P02

Dùng Python và MySQL Server 8.4. Mở thư mục QuanLyCafe chứa requirements.txt trong PyCharm. Kiểm tra MySQL đang chạy và đăng nhập được bằng Workbench.

## 1. Cài thư viện trong PowerShell

Nếu đã có .venv thì bỏ qua dòng đầu. Chỉ tạo .env nếu chưa có.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Mở .env ở gốc dự án. Điền DB_USER, DB_PASSWORD và chỉnh DB_HOST, DB_PORT nếu cần. Giữ mật khẩu trong dấu nháy đơn, nhập @ trực tiếp. Nếu mật khẩu có dấu nháy đơn thì dùng dấu nháy kép bao ngoài. Biến môi trường đã đặt trong PyCharm hoặc Windows được ưu tiên. Không chia sẻ .env.

## 2. Khởi tạo từ PyCharm hoặc PowerShell

Chọn interpreter .venv, chạy eapp/models.py với thư mục gốc dự án trong PYTHONPATH. Hoặc dùng lệnh sau từ thư mục chứa requirements.txt.

```powershell
.\.venv\Scripts\python.exe -m eapp.models
.\.venv\Scripts\python.exe -m flask --app eapp.index check-db
```

Dùng tài khoản có quyền khởi tạo schema, bảng, view, trigger và procedure. Lệnh đầu chạy database/QuanLyCafe_MySQL.sql kể cả khi chưa có database. Nếu thích dùng Workbench, có thể chạy toàn bộ SQL đi kèm thay lệnh đầu. Không dùng db.create_all() riêng vì thiếu các đối tượng ngoài bảng. Refresh Schemas trong Workbench. Windows có thể hiển thị tên dạng chữ thường.

Tên mới là QuanLyCafe. Schema quan_ly_cafe cũ không được đổi tên hay chuyển dữ liệu tự động. Dùng schema mới hoặc cùng cấu trúc. Nếu đã có schema khác cùng tên, hãy sao lưu và đối chiếu trước khi chạy. SQL không xóa bảng, không tự nâng cấp bảng cũ, có tạo lại view. DDL tự commit nên lỗi giữa chừng có thể để lại một phần cấu trúc.

## 3. Kiểm tra và chạy web

```powershell
$env:TEST_MYSQL = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m eapp.index
```

Mở http://127.0.0.1:5000/ để xem trang chủ. Trang quản trị khóa đến P03. Trang chủ không truy vấn DB nên hãy dùng check-db để kiểm tra kết nối.

## Nội dung CSDL

15 bảng, 19 khóa ngoại, 7 view, 20 trigger, 2 thủ tục. Có 4 vai trò KH, PV, TN, QL và phí ban đầu 500 điểm cơ bản (5%). Không có tài khoản đăng nhập hay giao dịch mẫu. Tiền lưu theo đồng, 1000 đơn vị lưu trữ ứng với 1 đơn vị nguyên liệu. Ngày giờ theo giờ Việt Nam.

Dùng sp_nhap_kho và sp_lap_hoa_don trên kết nối riêng vì mỗi thủ tục quản lý giao dịch của nó. Trigger tự cộng kho khi nhập và trừ kho khi thu tiền. Không ghi lại các biến động đó từ Python. SQL gốc chưa chặn tồn âm, cần kiểm tra đủ nguyên liệu khi xây dựng thanh toán.

Lỗi 1045 thường liên quan đến tài khoản hoặc mật khẩu. Lỗi 2003 cần kiểm tra dịch vụ, địa chỉ và cổng. Lỗi 1049 thường do chưa khởi tạo database đúng tên trên máy chủ đang kết nối.
