from datetime import datetime
import math

from eapp import db, app, utils, stock
from eapp.models import User, UserRoleEnum, Category, Product, Setting, Receipt, ReceiptDetails, ReceiptStatusEnum, \
    ChannelEnum, Ingredient
from sqlalchemy import func, extract
import hashlib
import hmac
from werkzeug.security import check_password_hash, generate_password_hash


def password_matches(user,password):
    if len(user.password)==32:  # tương thích tài khoản cũ
        return hmac.compare_digest(user.password,hashlib.md5(password.strip().encode()).hexdigest())
    return check_password_hash(user.password,password)


def authenticated(username,password):
    user = User.query.filter(User.username==username.strip()).first()
    return user if user and password_matches(user,password) else None


def get_user_by_id(id):
    return db.session.get(User, int(id))

def register_customer(name, username, password, confirm, avatar):
    name, username = (name or '').strip(), (username or '').strip()

    if not name  or not username or not password:
        raise ValueError('Vui lòng nhập đầy đủ họ tên, tên đăng nhập và mật khẩu!')
    if len(name)>50 or len(username)>50:
        raise ValueError('Họ tên và tên đăng nhập tối đa 50 ký tự mỗi mục.')
    if len(password)>128 or password!=password.strip():
        raise ValueError('Mật khẩu tối đa 128 ký tự và không có khoảng trắng ở hai đầu.')
    if len(password.strip()) < 6:
        raise ValueError('Mật khẩu phải có ít nhất 6 ký tự!')
    if password != confirm:
        raise ValueError('Mật khẩu xác nhận không khớp!')
    if User.query.filter(User.username == username).first():
        raise ValueError('Tên đăng nhập đã tồn tại!')

    uploaded = None
    try:
        u = User(name=name, username=username,
                 password=generate_password_hash(password),
                 user_role=UserRoleEnum.CUSTOMER)
        if avatar:
            from eapp.customer import save_avatar
            uploaded = save_avatar(avatar)
            u.avatar = '/profile/avatar/' + uploaded.name

        db.session.add(u)
        db.session.commit()
    except Exception:
        db.session.rollback()
        if uploaded:
            uploaded.unlink(missing_ok=True)
        raise

    return u

def load_categories():
    return Category.query.all()

def product_query(kw=None, cate_id=None, page=1, category_names=None):
    query=Product.query.filter(Product.active==True)
    if kw:
        query=query.filter(Product.name.contains(kw.strip()))
    if cate_id:
        query = query.filter(Product.category_id==int(cate_id))
    if category_names:
        query = query.filter(Product.category.has(Category.name.in_(category_names)))
    return query

def load_product(kw=None, cate_id=None, page=1):
    query = product_query(kw, cate_id)

    if kw:
        query = query.filter(Product.name.contains(kw))

    if cate_id:
        query = query.filter(Product.category_id == int(cate_id))

    page_size = app.config['PAGE_SIZE']
    start = (page - 1) * page_size

    return query.order_by('id').slice(start, start + page_size).all()

def count_product(kw=None, cate_id=None):
    return product_query(kw,cate_id).count()

def get_product_by_id(product_id):
    return db.session.get(Product, int(product_id))

def get_setting(code, default=None):
    s=Setting.query.filter(Setting.code==code).first()
    if s is None:
        return default
    try:
        return float(s.value)
    except ValueError:
        return default

def get_max_items():
    return int(get_setting('max_items', 10))

def refresh_cart(cart):
    result={}
    for pid, c in (cart or {}).items():
        p=get_product_by_id(int(pid))
        if p and p.active:
            result[pid]={'id':p.id, 'name':p.name, 'price':p.price, 'quantity':c['quantity']}

    return result

def cal_bill(subtotal):
    percent=get_setting('service_fee_percent', 5)
    fee=int(math.floor(subtotal*percent/100+0.5))

    return {'subtotal': subtotal, 'fee_percent': percent, 'fee': fee, 'total': subtotal + fee}

def created_receipt(cart,channel, status, user=None, customer=None, customer_name=None, table_no=None, expected_total=None):
    if not cart:
        raise ValueError('Hóa đơn chưa có món nào!')

    fresh=refresh_cart(cart)
    if len(fresh)!=len(cart):
        raise ValueError('Có món đã ngừng bán hoặc không còn tồn tại, vui lòng kiểm tra lại hóa đơn!')

    stats=utils.count_cart(fresh)
    max_items=get_max_items()
    if stats['total_quantity']>max_items:
        raise ValueError(f'Mỗi hóa đơn tối đa {max_items} món!')

    stock.check(stock.quantities(fresh), lock=True)
    bill=cal_bill(stats['total_amount'])
    if customer and (fresh != cart or bill['total'] != expected_total):
        raise ValueError('Món hoặc tổng tiền đã thay đổi. Tải lại giỏ để kiểm tra.')
    try:
        r=Receipt(user_id=user.id if user else None,
                  customer_id=customer.id if customer else None,
                  channel=channel, status=status, customer_name=customer_name,
                  table_no=table_no, subtotal=bill['subtotal'],fee_percent=bill['fee_percent'],
                  fee_amount=bill['fee'], total=bill['total'])
        db.session.add(r)
        for c in fresh.values():
            db.session.add(ReceiptDetails(receipt=r, product_id=c['id'], quantity=c['quantity'], unit_price=c['price']))
        if status == ReceiptStatusEnum.PENDING:
            db.session.flush()
            stock.prepare(r)
        db.session.commit()

    except Exception:
        db.session.rollback()
        raise
    return r

def add_customer_order(cart, customer, table_no, total):
    channel = ChannelEnum.IN_PLACE if table_no else ChannelEnum.ONLINE
    return created_receipt(cart, channel, ReceiptStatusEnum.WAITING, customer=customer,
                           customer_name=customer.name, table_no=table_no, expected_total=total)

def latest_customer_receipt(customer_id):
    return Receipt.query.filter(Receipt.customer_id == customer_id).order_by(Receipt.created_date.desc(), Receipt.id.desc()).first()

def load_waiting_receipts():
    return Receipt.query.filter(Receipt.status==ReceiptStatusEnum.WAITING).order_by(Receipt.created_date, Receipt.id).all()

def waiting_ids():
    rows = db.session.query(Receipt.id).filter_by(status=ReceiptStatusEnum.WAITING)
    return [rid for rid, in rows.order_by(Receipt.created_date, Receipt.id)]


def count_waiting():
    return Receipt.query.filter(Receipt.status == ReceiptStatusEnum.WAITING).order_by(Receipt.created_date).count()

def get_receipt(id, for_update=False):
    return db.session.get(Receipt, id, with_for_update=for_update)

def load_pending_receipts():
    return Receipt.query.filter(Receipt.status==ReceiptStatusEnum.PENDING).order_by(Receipt.created_date, Receipt.id).all()

def low_stock_ingredient():
    threshold=get_setting('low_stock_threshold',5)
    return (Ingredient.query.filter(Ingredient.quantity<func.coalesce(Ingredient.min_quantity, threshold))
            .order_by(Ingredient.name).all())



def settle_receipt(r, cashier_id, paid_at):
    """Khóa hóa đơn trước khi gọi. Chỉ xuất theo định mức đã chốt."""
    stock.consume(r)
    r.status = ReceiptStatusEnum.PAID
    r.cashier_id = cashier_id
    r.paid_date = paid_at


def revenue_by_day(year, month):
    day = func.date(Receipt.paid_date)
    return db.session.query(day, func.sum(Receipt.total)).filter(
            Receipt.status == ReceiptStatusEnum.PAID,
            extract('year', Receipt.paid_date) == year,
            extract('month', Receipt.paid_date) == month
        ).group_by(day).order_by(day).all()

def revenue_by_month(year):
    month = extract('month', Receipt.paid_date)
    rows = db.session.query(month, func.sum(Receipt.total))\
        .filter(Receipt.status == ReceiptStatusEnum.PAID, extract('year', Receipt.paid_date) == year)\
        .group_by(month).all()

    result = [0] * 12
    for m, total in rows:
        result[int(m) - 1] = int(total or 0)
    return result

def top_products(year, month, limit=5):
    qty = func.sum(ReceiptDetails.quantity)

    return (db.session.query(Product.name, qty)
            .join(ReceiptDetails, ReceiptDetails.product_id == Product.id)
            .join(Receipt, Receipt.id == ReceiptDetails.receipt_id)
            .filter(Receipt.status == ReceiptStatusEnum.PAID,
                extract('year', Receipt.paid_date) == year,
                extract('month', Receipt.paid_date) == month)
            .group_by(Product.id, Product.name)
            .order_by(qty.desc()).limit(limit).all())
