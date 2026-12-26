import secrets

import click
from flask import jsonify, render_template, request, session
from flask_login import current_user
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from eapp import admin, app, dao, db, login, models, utils
from eapp.menu import PRODUCTS, SHOP


@login.user_loader
def load_user(user_id):
    # P03 sẽ lấy tài khoản từ DAO.
    return None


@app.cli.command("seed-menu")
def seed_menu():
    """Thêm chín món khi bảng mon đang trống."""
    try:
        click.echo("Đã thêm 9 món." if dao.seed_menu() else "Bảng món đã có dữ liệu. Giữ nguyên.")
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise click.ClickException("Kiểm tra .env và chạy python -m eapp.models trước.") from exc


@app.route("/")
def index():
    session.setdefault("csrf", secrets.token_hex(24))
    return render_template("index.html", shop=SHOP)


@app.get("/login")
def login_view():
    return render_template("login.html", shop=SHOP)


@app.get("/register")
def register_view():
    return render_template("register.html", shop=SHOP)


@app.after_request
def private_data(response):
    if request.path == "/" or request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def error(message, status=400):
    return jsonify(error=message), status


@app.before_request
def validate_api():
    if request.path.startswith("/api/") and request.method in ("POST", "PUT", "DELETE"):
        if not session.get("csrf") or request.headers.get("X-CSRF-Token") != session["csrf"]:
            return error("Phiên đã hết hạn. Hãy tải lại trang.", 403)
        if request.method != "DELETE" and not isinstance(request.get_json(silent=True), dict):
            return error("Dữ liệu không hợp lệ.")


@app.errorhandler(SQLAlchemyError)
def database_failure(exc):
    db.session.rollback()
    if request.path.startswith("/api/"):
        return error("Không kết nối được cơ sở dữ liệu. Giỏ hàng vẫn được giữ.", 503)
    return "Không thể truy cập dữ liệu.", 503


def menu_data():
    items, rate = dao.catalog()
    # Không biến thực đơn đã ngừng bán thành thực đơn mẫu.
    preview = not items and db.session.query(models.Mon.ma_mon).first() is None
    if preview:
        items = [utils.product(-i, *p[:3]) for i, p in enumerate(PRODUCTS, 1)]
    return items, rate, preview


@app.get("/api/menu")
def get_menu():
    items, rate, preview = menu_data()
    return jsonify(items=items, preview=preview, rate_bp=rate)


@app.route("/api/carts", methods=["GET", "POST", "DELETE"])
@app.route("/api/carts/<int(signed=True):key>", methods=["PUT", "DELETE"])
def carts(key=None):
    items, rate, preview = menu_data()
    if rate is None:
        return error("Chưa có quy định phí phục vụ hiện hành.", 409)
    cart = session.get("cart", {}).copy()
    if request.method == "DELETE":
        if key is None:
            cart.clear()
        else:
            cart.pop(str(key), None)
    elif request.method in ("POST", "PUT"):
        body = request.get_json()
        if request.method == "POST":
            key = body.get("id")
        elif str(key) not in cart:
            return error("Món không còn trong giỏ.", 404)
        if type(key) is not int or not any(m["id"] == key for m in items):
            return error("Món hiện không còn bán. Hãy tải lại thực đơn.", 409)
        value = body.get("quantity", 1 if request.method == "POST" else None)
        if type(value) is not int or value < 1:
            return error("Số lượng phải là số nguyên dương.")
        if request.method == "POST":
            value += cart.get(str(key), 0)
        if value > 2147483647:
            return error("Số lượng vượt giới hạn lưu trữ.")
        cart[str(key)] = value
        if len(cart) > 10:
            return error("Mỗi yêu cầu chỉ gồm tối đa 10 món khác nhau.")
    if request.method != "GET":
        session["cart"] = cart
    return jsonify(**utils.summary(items, cart, rate), preview=preview)


@app.post("/api/orders")
def orders():
    body = request.get_json()
    mode = body.get("mode")
    cart = session.get("cart", {})
    if mode not in ("ONLINE", "TAI_QUAN") or not 1 <= len(cart) <= 10:
        return error("Hãy chọn hình thức và 1–10 món.")
    if any(int(k) < 0 for k in cart):
        return error("Không thể gửi món từ thực đơn xem thử.", 409)
    items, rate = dao.catalog([int(k) for k in cart])
    if rate is None:
        return error("Chưa có phí phục vụ hiện hành.", 409)
    bill = utils.summary(items, cart, rate)
    if bill["unavailable"] or body.get("total") != bill["total"]:
        return error("Giỏ hàng hoặc giá đã thay đổi. Kiểm tra lại trước khi gửi.", 409)
    customer = current_user.ma_nd if current_user.is_authenticated else None
    number = dao.save_request(mode, bill["items"], customer)
    session.pop("cart", None)
    return jsonify(id=number, mode=mode, total=bill["total"]), 201


@app.cli.command("check-db")
def check_db():
    """Kiểm tra kết nối MySQL mà không tạo bảng."""
    try:
        with db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise SystemExit("Không kết nối được MySQL. Kiểm tra dịch vụ và biến DB_*.")
    print("Kết nối MySQL thành công.")


if __name__ == "__main__":
    app.run()
