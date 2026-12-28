"""Điểm khởi chạy ứng dụng Quán Cafe."""

from eapp import app
from eapp import index, admin  # Đăng ký các route và giao diện Flask-Admin.


if __name__ == "__main__":
    app.run(debug=False)
