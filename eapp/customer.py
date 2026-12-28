"""Hỗ trợ thực đơn, lịch sử đơn và thông tin khách hàng."""
import hmac
import os
import secrets
from pathlib import Path

from flask import current_app, request, session
from sqlalchemy import case, or_
from sqlalchemy.orm import selectinload
from werkzeug.security import generate_password_hash

from eapp import dao, db, stock
from eapp.models import Category, Product, Receipt, ReceiptDetails, ReceiptStatusEnum as Status


def session_secret(app):
    configured = os.environ.get('SECRET_KEY')
    if configured:
        return configured
    directory = Path(app.instance_path)
    directory.mkdir(parents=True, exist_ok=True)
    key = directory/'session.key'
    if not key.exists():
        try:
            with key.open('x', encoding='ascii') as out:
                out.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    return key.read_text(encoding='ascii').strip()


def menu_page():
    kw = request.args.get('kw', '').strip()[:100]
    page = max(1, request.args.get('page', 1, type=int))
    size = max(1, current_app.config['PAGE_SIZE'])
    # Hai bộ dữ liệu cũ dùng danh mục ghép "Thức uống" và "Trà và nước ép".
    name, cat = Product.name, Category.name
    bucket = case(
        (cat.in_(['Món ăn','Ăn nhẹ']), 'Món ăn'),
        (cat == 'Bánh', 'Bánh'),
        (cat.in_(['Cafe','Cà phê']), 'Cà phê'),
        (cat.in_(['Trà','Nước trái cây']), cat),
        (cat.in_(['Thức uống','Trà và nước ép']), case(
            (or_(name.startswith('Trà'),name.startswith('Matcha')), 'Trà'),
            (or_(name.startswith('Cafe'), name.startswith('Cà phê'),name.startswith('Bạc xỉu'),
                 name.in_(['Latte','Cappuccino','Espresso'])), 'Cà phê'),
            (or_(name.startswith('Nước'),name.startswith('Sinh tố')), 'Nước trái cây'),
            else_='Thức uống khác')),
        else_=cat)
    base = db.session.query(Product).join(Category).filter(Product.active.is_(True))
    groups = {row[0] for row in base.with_entities(bucket).distinct()}
    order = ['Cà phê','Trà','Nước trái cây','Bánh','Món ăn']
    tabs = [g for g in order if g in groups] + sorted(groups.difference(order))
    group = request.args.get('group','')
    if group not in groups:
        group = ''
    if group:
        base = base.filter(bucket == group)
    if kw:
        base = base.filter(Product.name.contains(kw,autoescape=True))
    count = base.count()
    page = min(page, max(1, (count+size-1)//size))
    items = base.order_by(Product.id).offset((page-1)*size).limit(size).all()
    inventory = stock.Stock()
    recipes = stock.recipe_map([p.id for p in items])
    sold_out = {p.id: ', '.join(inventory.lack(recipes[p.id])) or 'Chưa có công thức'
                for p in items if not inventory.capacity(recipes[p.id])}
    return dict(products=items, kw=kw, group=group, tabs=tabs, count=count, sold_out=sold_out,
                page=page, more=page*size<count)


def orders_for(user_id):
    rows = Receipt.query.filter(Receipt.customer_id == user_id).options(
        selectinload(Receipt.details).joinedload(ReceiptDetails.product)
    ).order_by(Receipt.created_date.desc(),Receipt.id.desc())
    current = rows.filter(Receipt.status.in_([Status.WAITING,Status.PENDING])).all()
    history = rows.filter(Receipt.status.in_([Status.PAID,Status.CANCEL]))
    count = history.count()
    pages = max(1,(count+7)//8)
    page = min(pages,max(1,request.args.get('page',1,type=int)))
    return dict(active=current, history=history.offset((page-1)*8).limit(8).all(),
                history_count=count, page=page, pages=pages)


def change_profile(user):
    token = session.get('profile_token')
    if not token or not hmac.compare_digest(token.encode(),request.form.get('csrf','').encode()):
        raise ValueError('Phiên đã thay đổi. Hãy tải lại trang.')
    action = request.form.get('action')
    uploaded = None
    if action == 'password':
        if not dao.password_matches(user,request.form.get('current','')):
            raise ValueError('Mật khẩu hiện tại không đúng.')
        new = request.form.get('password','')
        if not 6 <= len(new.strip()) <= 128 or new != new.strip():
            raise ValueError('Dùng 6–128 ký tự và không để khoảng trắng ở hai đầu.')
        if new != request.form.get('confirm'):
            raise ValueError('Mật khẩu nhập lại chưa khớp.')
        if dao.password_matches(user,new):
            raise ValueError('Hãy chọn mật khẩu khác mật khẩu hiện tại.')
        user.password = generate_password_hash(new)
        success = 'Đã đổi mật khẩu.'
    elif action == 'info':
        name = request.form.get('name','').strip()
        if not 1 <= len(name) <= 50:
            raise ValueError('Họ tên cần từ 1 đến 50 ký tự.')
        file = request.files.get('avatar')
        if file:
            uploaded = save_avatar(file)
            user.avatar = '/profile/avatar/' + uploaded.name
        user.name = name
        success = 'Đã lưu thông tin cá nhân.'
    else:
        raise ValueError('Thao tác không hợp lệ.')
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        if uploaded:
            uploaded.unlink(missing_ok=True)
        raise
    return success


def save_avatar(file):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise ValueError('Cần cài Pillow để tải ảnh đại diện.')
    from io import BytesIO
    data = file.stream.read(3*1024*1024+1)
    if len(data)>3*1024*1024:
        raise ValueError('Vui lòng chọn ảnh tối đa 3 MB.')
    try:
        with Image.open(BytesIO(data),formats=['JPEG','PNG','WEBP']) as img:
            if img.width*img.height>16000000:
                raise ValueError('Ảnh quá lớn. Hãy chọn ảnh dưới 16 megapixel.')
            thumb = ImageOps.fit(ImageOps.exif_transpose(img).convert('RGB'),(384,384))
    except (OSError,Image.DecompressionBombError,SyntaxError):
        raise ValueError('Ảnh không hợp lệ. Hãy chọn JPG, PNG hoặc WebP.')
    folder = Path(current_app.instance_path)/'avatars'
    folder.mkdir(parents=True,exist_ok=True)
    path = folder/(secrets.token_hex(16)+'.jpg')
    thumb.save(path,format='JPEG',quality=90)
    return path
