# Quán Cafe · Nhóm 03 · Đề tài 03

Phạm Ngọc Bình - Phạm Minh Chấn

Cùng một thư mục eapp phục vụ khách hàng, phục vụ, thu ngân và quản lý bằng Flask-Admin. Hai môi trường có cùng giao diện và nghiệp vụ. Dữ liệu chỉ giống nhau khi hai ứng dụng đọc cùng database. Dự án không sao chép dữ liệu giữa MySQL và TiDB.

## 1. Chạy trên Windows với MySQL

Cài Python 3.12 và khởi động MySQL 8. Mở PowerShell ngay tại thư mục có run.py. Nếu dùng lại database cũ, sao lưu trước và xem mục 4.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_local.py
.\.venv\Scripts\python.exe run.py
~~~

- setup_local.py hỏi tài khoản MySQL, mật khẩu và tên database. Mặc định dùng localhost, 3306 và coffeedb. Ký tự mật khẩu không hiện khi gõ. Có thể sửa DB_HOST và DB_PORT trong .env sau khi tạo.
- File .env được tạo cạnh run.py. Nếu đã có file này, chương trình giữ nguyên. Hãy bổ sung các biến còn thiếu theo .env.example. Đặt mật khẩu gốc trong dấu nháy đơn, không mã hóa URL. Script tự xử lý ký tự đặc biệt.
- Ứng dụng tự tạo database nếu được cấp quyền, tạo bảng còn thiếu và nạp dữ liệu lần đầu. Không cần nhập SQL thủ công. Nếu tài khoản không được tạo database, tạo database trống có tên tương ứng và cấp quyền trên database đó trước.
- Truy cập [Quán Cafe](http://127.0.0.1:5000). Các lần sau chỉ cần chạy run.py. Trong PyCharm, chọn interpreter .venv/Scripts/python.exe, script run.py và Working directory là thư mục chứa run.py.
- Tài khoản quản lý ở /admin/. Nếu không dùng VNPay, vẫn có thể gọi món và thu tiền mặt.

## 2. Đăng nhập

| Vai trò | Tên đăng nhập khi tạo mới | Biến chứa mật khẩu ban đầu |
|---|---|---|
| Quản lý | admin | ADMIN_PASSWORD |
| Phục vụ | staff | STAFF_PASSWORD |
| Thu ngân | cashier | CASHIER_PASSWORD |
| Khách hàng | customer | CUSTOMER_PASSWORD |

Trên máy cá nhân, xem giá trị do setup_local.py sinh trong .env. Trên Render, tự đặt trong Environment. Bốn mật khẩu khởi tạo phải khác nhau và dài 12–128 ký tự. Với database đang dùng, giữ tài khoản và mật khẩu hiện có. Sửa biến khởi tạo không đổi mật khẩu trong database.

Dữ liệu mới gồm 4 danh mục, 21 món, 10 nguyên liệu và 38 dòng công thức. Khoai tây chiên tạm tắt vì chưa có định lượng. Quản lý có thể nhập nguyên liệu, tạo công thức rồi bật bán.

Nếu cần dữ liệu biểu đồ khi trình bày, thêm SEED_DEMO_HISTORY=1 vào .env hoặc Environment **trước lần chạy đầu trên database trống**. Tùy chọn này nạp 240 hóa đơn đã thanh toán và 1 đơn chờ của bản chính. Đây là lịch sử minh họa, không tính lại tồn kho ban đầu. Mặc định để tắt. Không chạy riêng các lệnh INSERT trong menu.sql hay demo_history.sql lên database đang dùng.

## 3. Render và TiDB

Đưa nội dung bên trong thư mục dự án lên GitHub để start.py, requirements.txt và eapp nằm cùng cấp ở gốc repository. Không đưa .env, .venv, database/backup hoặc instance lên Git. Nếu cập nhật repository cũ, thay toàn bộ thư mục mã nguồn bằng bản này để tránh lẫn init_demo.py và menu.sql cũ. Giữ nguyên các biến môi trường hợp lệ đang dùng trên Render.

| Trường Render | Giá trị |
|---|---|
| Runtime | Python 3 |
| Root Directory | Để trống khi start.py ở gốc |
| Build Command | pip install -r requirements.txt |
| Start Command | python start.py |
| Health Check Path | / |

Thiết lập Environment trên Render theo bảng sau. Không kèm dấu nháy khi nhập trực tiếp từng giá trị.

| Biến | Giá trị |
|---|---|
| DB_HOST | Host trong TiDB Cloud → Connect, không kèm giao thức và cổng |
| DB_PORT | 4000 hoặc cổng TiDB cấp |
| DB_USER | Tên đăng nhập đầy đủ của TiDB, gồm tiền tố nếu có |
| DB_PASSWORD | Mật khẩu TiDB gốc |
| DB_NAME | cafe_demo để tiếp tục dùng database Deploy cũ |
| SECRET_KEY | Khóa riêng cố định, ít nhất 32 ký tự ngẫu nhiên. Có thể dùng Generate |
| ADMIN_PASSWORD, STAFF_PASSWORD, CASHIER_PASSWORD, CUSTOMER_PASSWORD | Nhập từng biến khi tạo database mới |
| VNP_TMN_CODE, VNP_HASH_SECRET | Cặp thông tin cùng merchant VNPay Sandbox nếu dùng VNPay |

Ứng dụng nhận biết Render qua RENDER_SERVICE_ID, RENDER_EXTERNAL_URL hoặc RENDER=true. Trên Render, ứng dụng dùng TLS có xác thực chứng chỉ và hostname, cookie HTTPS, Gunicorn và luồng đối soát. Nếu cần chỉ định CA riêng, đặt DB_SSL_CA bằng đường dẫn tệp CA. Đảm bảo TiDB cho phép kết nối từ dịch vụ. Local mặc định dùng HTTP và MySQL tại máy, có thể bật DB_SSL=true nếu máy chủ yêu cầu xác thực TLS.

Chỉ chạy một dịch vụ chính cho mỗi database thanh toán. Khi chuyển dịch vụ, kiểm tra giao dịch chưa chốt trước khi thay cặp khóa hoặc tắt dịch vụ cũ. Không dùng chung database cho hai merchant hoạt động song song.

## 4. Nâng cấp dự án cũ

1. Dừng nhận đơn, đối chiếu giao dịch đang xử lý và sao lưu database. Với MySQL cũ, giữ thư mục instance/avatars bên cạnh run.py nếu cần đọc ảnh cũ. Ảnh tải mới được lưu trong bảng profile_image.
2. Chọn đúng DB_NAME và chạy như mục 1 hoặc 3. Bảng thiếu như vnpay_check và profile_image được tạo tự động. Dữ liệu và giá của quán đã có sẽ không bị ghi đè bằng dữ liệu khởi tạo.
3. Chỉ khi MySQL cũ báo kho cần nâng cấp từ FLOAT, dừng ứng dụng và dùng các lệnh sau tại thư mục gốc. Công cụ sao lưu riêng các bảng kho trong database/backup. Nếu báo giao dịch chưa đối soát hoặc dữ liệu không tương thích, xử lý cảnh báo trước khi tiếp tục.

~~~powershell
.\.venv\Scripts\python.exe -m database.migrate_stock
.\.venv\Scripts\python.exe -m database.migrate_adjustments
.\.venv\Scripts\python.exe run.py
~~~

database/coffeedb.sql là bản cấu trúc MySQL dành cho database mới, phục vụ xem trong Workbench hoặc khởi tạo thủ công. Nếu dùng SQL này, chạy run.py để tạo tài khoản và nạp thực đơn. Có thể tái xuất cấu trúc với python -m database.export_schema. Không nhập lại SQL trên database cũ.

## 5. VNPay Sandbox

- Render ưu tiên RENDER_EXTERNAL_URL do nền tảng cấp. VNP_PUBLIC_URL chỉ dùng khi thiếu biến này hoặc chạy local với một URL HTTPS công khai. Không dùng địa chỉ localhost làm IPN công khai.
- Tại VNPay, cấu hình IPN cho đúng mã website bằng địa chỉ HTTPS thực tế của dịch vụ cộng /api/v1/payments/vnpay/ipn. Ứng dụng cũng hỗ trợ đường dẫn cũ /vnpay/ipn. Chỉ cần đăng ký một địa chỉ.
- Ứng dụng ghép /vnpay/return vào URL gốc khi lập yêu cầu. Thay biến môi trường không tự sửa địa chỉ IPN bên VNPay.
- VNP_PAYMENT_URL và VNP_QUERY_URL là tùy chọn. Xem giá trị mặc định trong .env.example. Hỗ trợ hai miền Sandbox vnpaytest.vn và vnpayment.vn. Khi lỗi kết nối có thể thử lại qua miền còn lại. VNP_SERVER_IP mặc định trên Render là auto, dùng ipify để lấy IPv4 công khai cho QueryDr. Có thể đặt IP đầu ra cụ thể.
- Phục vụ tiếp nhận hoặc từ chối đơn. Thu ngân chọn tiền mặt hoặc mở VNPay. Sau khi thu ngân mở VNPay, khách dùng Đơn của tôi hoặc mã QR. Phản hồi Return chỉ dùng đối chiếu. Hóa đơn chỉ chốt VNPay khi IPN hoặc QueryDr được xác minh thành công. Không thu lại khi trạng thái còn chờ.
- Lịch tra cứu lưu trong database và được xử lý khi máy chủ chạy. Nếu Render tạm ngủ thì việc đối soát có thể chậm. Khi đổi tên miền, kiểm tra IPN trên tài khoản VNPay. Lỗi đường truyền và timeout từ cổng cần kiểm tra trên dịch vụ đang triển khai.

## 6. Kiểm tra

Chạy python -m unittest tests.test_config bằng Python trong môi trường ảo để kiểm tra cấu hình hai chế độ, trang công khai và IPN thiếu chữ ký. Bài kiểm tra này không cần kết nối database hay VNPay.

Để tự kiểm tra sau khi triển khai, mở các trình duyệt hoặc hồ sơ riêng theo vai trò. Thử thêm món khi chưa đăng nhập, đăng nhập khách, gửi đơn, đăng nhập phục vụ tiếp nhận, thu ngân thu tiền, in hóa đơn và xem doanh thu, tồn kho trong trang quản lý. Với VNPay, thử một đơn mới sau khi xác nhận IPN đúng tên miền.
