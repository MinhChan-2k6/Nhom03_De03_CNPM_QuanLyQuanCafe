"""Khởi tạo bằng script MySQL gốc, kể cả view, trigger và thủ tục."""
from pathlib import Path

import pymysql
from eapp import db

SCRIPT = Path(__file__).resolve().parents[1] / "database" / "QuanLyCafe_MySQL.sql"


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
                        if tuple(result[1:]) != (15, 19, 7, 20, 2):
                            raise SystemExit("Số đối tượng khác mẫu. Kiểm tra schema hiện có.")
    except pymysql.MySQLError as exc:
        code = exc.args[0]
        message = {
            1045: "Kiểm tra DB_USER và DB_PASSWORD trong .env.",
            2003: "Kiểm tra dịch vụ MySQL, DB_HOST và DB_PORT.",
        }.get(code, str(exc.args[-1]))
        raise SystemExit(f"Lỗi MySQL {code} khi {step}: {message}") from None
    print("Khởi tạo QuanLyCafe thành công.")
