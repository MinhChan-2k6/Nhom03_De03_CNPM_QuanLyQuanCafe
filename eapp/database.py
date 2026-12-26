"""Khởi tạo bằng script MySQL gốc, kể cả view, trigger và thủ tục."""
from pathlib import Path

import pymysql
from sqlalchemy import inspect, text
from eapp import db

SCRIPT = Path(__file__).resolve().parents[1] / "database" / "QuanLyCafe_MySQL.sql"


def failure_detail(exc):
    """Chẩn đoán cục bộ, không đưa SQL, tham số hay mật khẩu vào log."""
    original = getattr(exc, "orig", exc)
    code = original.args[0] if original.args and isinstance(original.args[0], int) else None
    hint = {
        1045: "MySQL từ chối đăng nhập. Kiểm tra DB_USER và DB_PASSWORD trong .env.",
        1049: "Chưa có CSDL QuanLyCafe. Kiểm tra cấu hình và bước khởi tạo CSDL.",
        1054: "Cấu trúc CSDL thiếu cột. Kiểm tra phiên bản schema của dự án.",
        1146: "Cấu trúc CSDL thiếu bảng hoặc view. Kiểm tra phiên bản schema.",
        2003: "Không tới được MySQL. Kiểm tra dịch vụ, DB_HOST và DB_PORT.",
        2006: "MySQL đã đóng kết nối. Kiểm tra dịch vụ MySQL.",
        2013: "Mất kết nối trong khi truy vấn MySQL.",
    }.get(code, "Không xử lý được truy vấn. Kiểm tra cấu trúc và ràng buộc dữ liệu.")
    return f"MySQL {code if code is not None else type(original).__name__}: {hint}"


def statements():
    """Đọc tệp đi kèm có DELIMITER riêng cho trigger và procedure."""
    delimiter = ";"
    lines = []
    for line in SCRIPT.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("--"):
            continue
        if line.startswith("DELIMITER "):
            delimiter = line.split()[1]
            continue
        lines.append(line)
        if line.endswith(delimiter):
            yield "\n".join(lines)[:-len(delimiter)]
            lines.clear()
    if lines:
        raise ValueError("Câu SQL cuối tệp chưa hoàn tất.")


def upgrade_dish_images():
    """Nâng cấp bổ sung, không thay đổi món và chứng từ đang có."""
    if "hinh_anh" not in {column["name"] for column in inspect(db.engine).get_columns("mon")}:
        db.session.execute(text("ALTER TABLE mon ADD COLUMN hinh_anh VARCHAR(80) NULL"))
        db.session.commit()


def initialize():
    url = db.engine.url
    step = "kết nối MySQL"
    try:
        # Chưa chọn database vì lần chạy đầu có thể chưa có QuanLyCafe.
        with pymysql.connect(host=url.host, port=url.port, user=url.username,
                             password=url.password, charset="utf8mb4",
                             autocommit=True, connect_timeout=8) as conn:
            with conn.cursor() as cursor:
                for number, sql in enumerate(statements(), 1):
                    step = f"câu {number} ({sql.splitlines()[0][:65]})"
                    cursor.execute(sql)
                    if cursor.description:
                        result = cursor.fetchone()
                        print(dict(zip([d[0] for d in cursor.description], result)))
                        if tuple(result[1:]) != (16, 21, 7, 20, 2):
                            raise SystemExit("Số đối tượng khác mẫu. Kiểm tra schema hiện có.")
    except pymysql.MySQLError as exc:
        code = exc.args[0]
        message = {
            1045: "Kiểm tra DB_USER và DB_PASSWORD trong .env.",
            2003: "Kiểm tra dịch vụ MySQL, DB_HOST và DB_PORT.",
        }.get(code, str(exc.args[-1]))
        raise SystemExit(f"Lỗi MySQL {code} khi {step}: {message}") from None
    upgrade_dish_images()
    print("Khởi tạo QuanLyCafe thành công.")
