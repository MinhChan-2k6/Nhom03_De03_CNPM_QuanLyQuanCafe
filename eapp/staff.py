"""Lập đơn tại bàn và xử lý đơn chờ của khách hàng."""
import math
import secrets

from flask import current_app, session
from flask_login import current_user
from sqlalchemy import inspect, or_
from sqlalchemy.schema import CreateTable

from eapp import db, dao, utils, stock
from eapp.models import (Product, User, UserRoleEnum, Receipt, ReceiptDetails, StaffDecision, Setting,
                         ReceiptStatusEnum as State, ChannelEnum)

REASONS = ['Món đã hết', 'Không đủ nguyên liệu', 'Khách yêu cầu hủy',
           'Khách đặt trùng đơn', 'Quán tạm ngưng phục vụ']


def ensure_decisions():
    # Bổ sung bảng độc lập cho CSDL cũ. Không sửa bảng hay dữ liệu có sẵn.
    if current_app.extensions.get('staff_decisions_ready'):
        return
    table = StaffDecision.__table__
    with db.engine.begin() as conn:
        if not inspect(conn).has_table(table.name):
            conn.execute(CreateTable(table, if_not_exists=True))
    current_app.extensions['staff_decisions_ready'] = True


def rejection_reasons(history):
    ids = [r.id for r in history if r.status == State.CANCEL]
    if not ids or not inspect(db.session.connection()).has_table(StaffDecision.__tablename__):
        return {}
    return {d.receipt_id: d.reason for d in StaffDecision.query.filter(
        StaffDecision.receipt_id.in_(ids), StaffDecision.reason.isnot(None))}


def lookup(username, lock=False):
    if not isinstance(username, str) or not 1 <= len(username.strip()) <= 50:
        raise ValueError('Nhập tên đăng nhập của khách hàng.')
    query = User.query.filter_by(username=username.strip(), user_role=UserRoleEnum.CUSTOMER)
    customer = (query.with_for_update() if lock else query).first()
    if not customer:
        raise ValueError('Không tìm thấy tài khoản khách hàng. Hãy kiểm tra tên đăng nhập.')
    return customer


def identify(user):
    return dict(id=user.id, name=user.name, username=user.username)


def product_info(p):
    return dict(id=p.id, name=p.name, price=p.price, unit=p.unit, active=p.active)


def catalog(receipt=None):
    original = {d.product_id: d.unit_price for d in receipt.details} if receipt else {}
    query = Product.query.filter(or_(Product.active.is_(True), Product.id.in_(original)))
    products = query.order_by(Product.name).all()
    recipes = stock.recipe_map([p.id for p in products])
    inventory = stock.Stock()
    return [dict(product_info(p), price=original.get(p.id, p.price),
                 maximum=inventory.capacity(recipes[p.id]),
                 missing=inventory.lack(recipes[p.id]) if recipes[p.id] else ['Chưa có công thức'])
            for p in products]


def editor(receipt=None):
    if receipt:
        items = [dict(id=d.product_id, quantity=d.quantity) for d in receipt.details]
        fee = receipt.fee_percent
    else:
        items = [dict(id=c['id'], quantity=c['quantity']) for c in session.get('cart', {}).values()]
        fee = dao.get_setting('service_fee_percent', 5)
        session.setdefault('draft_id', secrets.token_hex(24))
    problem = stock.warning({i['id']: i['quantity'] for i in items}, internal=True)
    return dict(items=items, menu=catalog(receipt), limit=dao.get_max_items(), fee=fee, problem=problem,
                receipt=receipt.id if receipt else None, draft=None if receipt else session['draft_id'])


def validate_lines(data, receipt=None, allow_empty=False):
    lines = data.get('items')
    if not isinstance(lines, list) or (not lines and not allow_empty):
        raise ValueError('Vui lòng thêm món trước khi gửi.')
    # Khóa và kiểm tra lại quy định, giá và trạng thái món ngay khi ghi hóa đơn.
    settings = Setting.query.filter(Setting.code.in_(['max_items', 'service_fee_percent'])).order_by(
        Setting.id).with_for_update().populate_existing().all()
    values = {s.code: float(s.value) for s in settings}
    limit = int(values.get('max_items', 10))
    fee = receipt.fee_percent if receipt else values.get('service_fee_percent', 5)
    if data.get('fee') != fee:
        raise ValueError('Phí phục vụ đã thay đổi. Hãy tải lại và kiểm tra đơn.')
    quantities = {}
    for c in lines:
        if (not isinstance(c, dict) or type(c.get('id')) is not int or not 1 <= c['id'] <= 2147483647
                or type(c.get('quantity')) is not int or c['quantity'] <= 0 or c['id'] in quantities):
            raise ValueError('Món hoặc số lượng không hợp lệ.')
        quantities[c['id']] = c['quantity']
    if sum(quantities.values()) > limit:
        raise ValueError(f'Mỗi hóa đơn tối đa {limit} món.')
    products = Product.query.filter(Product.id.in_(quantities)).order_by(Product.id).with_for_update().populate_existing()
    by_id = {p.id: p for p in products}
    original = {d.product_id: d.unit_price for d in receipt.details} if receipt else {}
    cart = {}
    for c in lines:
        p = by_id.get(c['id'])
        if not p or not p.active:
            raise ValueError('Có món đã ngừng bán. Hãy tải lại để đổi hoặc xóa món.')
        # Giữ giá đã báo khách cho món trong đơn gốc. Món mới lấy giá hiện tại.
        price = original.get(p.id, p.price)
        if (c.get('name'), c.get('price'), c.get('unit')) != (p.name, price, p.unit):
            raise ValueError('Thông tin món đã thay đổi. Hãy tải lại và kiểm tra đơn.')
        cart[str(p.id)] = dict(id=p.id, name=p.name, quantity=c['quantity'], price=price)
    subtotal = utils.count_cart(cart)['total_amount']
    charge = math.floor(subtotal * fee / 100 + 0.5)
    if data.get('total') != subtotal + charge:
        raise ValueError('Tổng tiền đã thay đổi. Hãy kiểm tra lại đơn.')
    return cart, dict(subtotal=subtotal, fee_percent=fee, fee_amount=charge, total=subtotal+charge)


def check_draft(data):
    if not session.get('draft_id') or data.get('draft') != session['draft_id']:
        raise ValueError('Đơn nháp đã thay đổi. Hãy tải lại trang.')


def write_lines(r, cart, bill):
    for key, value in bill.items():
        setattr(r, key, value)
    for item in cart.values():
        db.session.add(ReceiptDetails(receipt=r, product_id=item['id'],
                                      quantity=item['quantity'], unit_price=item['price']))


def create_order(data):
    check_draft(data)
    table = data.get('table')
    if type(table) is not int or not 1 <= table <= 2147483647:
        raise ValueError('Vui lòng nhập số bàn là số nguyên dương.')
    customer = None
    if data.get('mode') == 'account':
        customer = lookup(data.get('username'), lock=True)
        if session.get('verified_customer') != identify(customer):
            raise ValueError('Hãy xác minh lại tài khoản khách hàng.')
    elif data.get('mode') != 'guest':
        raise ValueError('Chọn loại khách hàng.')
    cart, bill = validate_lines(data)
    if cart != session.get('cart'):
        raise ValueError('Đơn nháp đã thay đổi. Hãy tải lại và kiểm tra món.')
    r = Receipt(channel=ChannelEnum.IN_PLACE, status=State.PENDING, table_no=table,
                user_id=current_user.id, customer=customer,
                customer_name=customer.name if customer else 'Khách vãng lai')
    db.session.add(r)
    write_lines(r, cart, bill)
    db.session.flush()
    stock.prepare(r)
    db.session.add(StaffDecision(receipt_id=r.id, draft_id=session['draft_id']))
    db.session.commit()
    for key in ('cart', 'draft_id', 'verified_customer'):
        session.pop(key, None)
    return r


def decide(receipt_id, action, data):
    r = dao.get_receipt(receipt_id, for_update=True)
    if not r or r.status != State.WAITING:
        raise ValueError('Đơn không còn chờ tiếp nhận. Vui lòng làm mới danh sách.')
    if action == 'reject':
        reason = data.get('reason')
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 300:
            raise ValueError('Chọn hoặc nhập lý do từ chối từ 1 đến 300 ký tự.')
        db.session.add(StaffDecision(receipt_id=r.id, reason=reason.strip()))
        r.status = State.CANCEL
    elif action == 'accept':
        cart, bill = validate_lines(data, r)
        for line in list(r.details):
            db.session.delete(line)
        db.session.flush()
        write_lines(r, cart, bill)
        r.status = State.PENDING
        db.session.flush()
        stock.prepare(r)
    else:
        raise ValueError('Thao tác không hợp lệ.')
    r.user_id = current_user.id
    db.session.commit()
    return r
