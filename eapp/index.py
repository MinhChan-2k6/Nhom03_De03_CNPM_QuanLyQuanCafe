import re
import secrets

import click
from flask import flash, redirect, url_for, jsonify, render_template, request, session
from flask_login import current_user, login_user, logout_user
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from eapp import admin, app, dao, db, login, models, utils
from eapp.menu import PRODUCTS, SHOP
from eapp.service import service, seed_server

from eapp.cashier import cashier, seed_cashier, seed_stock

from eapp.manager import manager, seed_manager

from eapp.vnpay import payments
from eapp.database import failure_detail
app.register_blueprint(payments)
app.register_blueprint(manager)
app.cli.add_command(seed_manager)
app.register_blueprint(cashier)
app.cli.add_command(seed_cashier)
app.cli.add_command(seed_stock)
app.register_blueprint(service)
app.cli.add_command(seed_server)


@login.user_loader
def load_user(user_id):
    if user_id.isdecimal():
        return dao.active_account(int(user_id))
    return None


@app.cli.command("seed-menu")
def seed_menu():
    """Thêm chín món khi bảng mon đang trống."""
    try:
        click.echo("Đã thêm 9 món." if dao.seed_menu() else "Bảng món đã có dữ liệu. Giữ nguyên.")
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise click.ClickException("Kiểm tra .env và chạy python -m eapp.models trước.") from exc


@app.cli.command("seed-admin")
@click.password_option(prompt="Mật khẩu cho tài khoản admin")
def seed_admin(password):
    """Tạo tài khoản quản lý admin theo yêu cầu; không ghi đè tài khoản cũ."""
    try:
        created = dao.create_admin(password)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise click.ClickException(failure_detail(exc)) from None
    click.echo("Đã tạo tài khoản quản lý admin." if created
               else "Tài khoản quản lý admin đã tồn tại với mật khẩu này.")


@app.route("/")
def index():
    if current_user.is_authenticated and current_user.ma_vt != "KH":
        return account_home()
    session.setdefault("csrf", secrets.token_hex(24))
    return render_template("index.html", shop=SHOP)


def account_home():
    home = {"KH": "customer_menu", "PV": "service.order", "TN": "cashier.desk", "QL": "manager.dashboard"}
    return redirect(url_for(home.get(current_user.ma_vt, "index")))


@app.get("/menu")
def customer_menu():
    if not current_user.is_authenticated:
        return redirect(url_for("login_view"))
    if current_user.ma_vt != "KH":
        return redirect(url_for("index"))
    session.setdefault("csrf", secrets.token_hex(24))
    return render_template("menu.html", shop=SHOP)


PHONE_PATTERN = r"(?:0|[+]84)[35789][0-9]{8}"
PHONE_ERROR = "Nhập số di động Việt Nam, ví dụ 0901234567 hoặc +84901234567."


def submitted_phone():
    value = request.form.get("phone", "").strip()
    if re.fullmatch(PHONE_PATTERN, value):
        return "0" + value[-9:]
    return None


def auth_page(template, errors=None, status=200):
    session.setdefault("csrf", secrets.token_hex(24))
    return render_template(template, shop=SHOP, phone_pattern=PHONE_PATTERN, errors=errors or {}), status


def valid_token():
    expected = session.get("csrf")
    return bool(expected) and secrets.compare_digest(
        expected.encode(), request.form.get("csrf", "").encode())


@app.route("/login", methods=["GET", "POST"])
def login_view():
    if request.args.get("checkout")=="online":
        session["checkout_mode"]="ONLINE"
    if current_user.is_authenticated:
        if current_user.ma_vt=="KH" and session.pop("checkout_mode",None)=="ONLINE":
            return redirect(url_for("customer_menu",checkout="online"))
        return account_home()
    if request.method == "GET":
        return auth_page("login.html")
    if not valid_token():
        return auth_page("login.html", {"form": "Phiên đã hết hạn. Vui lòng thử lại."}, 403)
    password = request.form.get("password", "")
    # Giữ tương thích với form /login cũ gửi trường phone.
    raw = request.form.get("identifier", request.form.get("phone", "")).strip()
    if raw.casefold() == "admin":
        identifier = "admin"
    elif re.fullmatch(PHONE_PATTERN, raw):
        identifier = "0" + raw[-9:]
    else:
        return auth_page("login.html", {"identifier":
            "Nhập số điện thoại Việt Nam hợp lệ hoặc tên đăng nhập admin."}, 400)
    if not password or len(password) > 128:
        return auth_page("login.html", {"form": "Vui lòng nhập mật khẩu."}, 400)
    try:
        account = dao.authenticate(identifier, password)
    except SQLAlchemyError:
        db.session.rollback()
        return auth_page("login.html", {"form": "Chưa thể đăng nhập. Vui lòng thử lại sau."}, 503)
    if not account:
        return auth_page("login.html", {"form": "Thông tin đăng nhập chưa đúng hoặc tài khoản đã bị khóa."}, 401)
    cart = session.get("cart", {})
    owner = session.get("order_owner")
    checkout_mode = session.get("checkout_mode")
    session.clear()
    login_user(account)
    if account.ma_vt == "KH":
        session["cart"] = cart
        if owner:
            session["order_owner"] = owner
    session["csrf"] = secrets.token_hex(24)
    if account.ma_vt=="KH" and checkout_mode=="ONLINE":
        return redirect(url_for("customer_menu",checkout="online"))
    return account_home()


@app.route("/register", methods=["GET", "POST"])
def register_view():
    if current_user.is_authenticated:
        return account_home()
    if request.method == "GET":
        return auth_page("register.html")
    if not valid_token():
        return auth_page("register.html", {"form": "Phiên đã hết hạn. Vui lòng thử lại."}, 403)
    name = request.form.get("name", "").strip()
    phone = submitted_phone()
    password = request.form.get("password", "")
    errors = {}
    if not 1 <= len(name) <= 150:
        errors["name"] = "Nhập họ tên, tối đa 150 ký tự."
    if not phone:
        errors["phone"] = PHONE_ERROR
    if not 8 <= len(password) <= 128 or not password.strip():
        errors["password"] = "Mật khẩu cần từ 8 đến 128 ký tự và không được chỉ gồm khoảng trắng."
    if password != request.form.get("confirm"):
        errors["confirm"] = "Mật khẩu nhập lại chưa khớp."
    if errors:
        return auth_page("register.html", errors, 400)
    try:
        created = dao.register_customer(name, phone, password)
    except SQLAlchemyError:
        db.session.rollback()
        return auth_page("register.html", {"form": "Chưa thể tạo tài khoản. Vui lòng thử lại sau."}, 503)
    if not created:
        return auth_page("register.html", {"phone": "Số điện thoại này đã được đăng ký."}, 409)
    flash("Đăng ký thành công! Bạn có thể đăng nhập ngay.")
    return redirect(url_for("login_view"))


@app.post("/logout")
def logout_view():
    if not valid_token():
        return "Phiên đã hết hạn. Hãy tải lại trang chủ.", 403
    logout_user()
    session.clear()
    return redirect(url_for("index"))


@app.after_request
def private_data(response):
    if request.blueprint in ("cashier","manager") or request.path in ("/", "/order", "/menu", "/login", "/register", "/logout") or request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def error(message, status=400):
    return jsonify(error=message), status


@app.before_request
def validate_api():
    if (request.endpoint in ("get_menu","carts","orders","payments.mine","payments.start","payments.check")
            and current_user.is_authenticated and current_user.ma_vt != "KH"):
        return error("Chỉ khách hàng và khách vãng lai được đặt món.",403)
    if request.path.startswith("/api/") and request.method in ("POST", "PUT", "DELETE"):
        if not session.get("csrf") or request.headers.get("X-CSRF-Token") != session["csrf"]:
            return error("Phiên đã hết hạn. Hãy tải lại trang.", 403)
        if request.method != "DELETE" and not isinstance(request.get_json(silent=True), dict):
            return error("Dữ liệu không hợp lệ.")


@app.errorhandler(SQLAlchemyError)
def database_failure(exc):
    db.session.rollback()
    app.logger.error("%s %s: %s", request.method, request.path, failure_detail(exc))
    if request.path.startswith("/api/"):
        return error("Không truy cập hoặc xử lý được dữ liệu. Giỏ hàng vẫn được giữ.", 503)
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
    if mode=="ONLINE" and not current_user.is_authenticated:
        return jsonify(error="Vui lòng đăng nhập để đặt món online. Giỏ hàng vẫn được giữ.",
                       login_url=url_for("login_view",checkout="online")),401
    if any(int(k) < 0 for k in cart):
        return error("Không thể gửi món từ thực đơn xem thử.", 409)
    items, rate = dao.catalog([int(k) for k in cart])
    if rate is None:
        return error("Chưa có phí phục vụ hiện hành.", 409)
    bill = utils.summary(items, cart, rate)
    if bill["unavailable"] or body.get("total") != bill["total"]:
        return error("Giỏ hàng hoặc giá đã thay đổi. Kiểm tra lại trước khi gửi.", 409)
    customer = current_user.ma_nd if current_user.is_authenticated else None
    owner = session.setdefault("order_owner",secrets.token_hex(24))
    number = dao.save_request(mode, bill["items"], customer, owner)
    session.pop("cart", None)
    return jsonify(id=number, mode=mode, total=bill["total"]), 201


@app.cli.command("check-db")
def check_db():
    """Kiểm tra kết nối MySQL mà không tạo bảng."""
    try:
        with db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise click.ClickException(failure_detail(exc)) from None
    print("Kết nối MySQL thành công.")


if __name__ == "__main__":
    app.run()
