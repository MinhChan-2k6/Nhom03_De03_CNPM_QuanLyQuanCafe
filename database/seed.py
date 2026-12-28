from eapp import app, db
from eapp.models import User, UserRoleEnum, Category, Product, Setting

with app.app_context():
    db.create_all()

    import hashlib

    if User.query.first():
        print('Đã có dữ liệu, bỏ qua.')
        raise SystemExit

    pw = hashlib.md5('123456'.encode('utf-8')).hexdigest()
    db.session.add_all([
        User(name='Quản lý', username='admin', password=pw, user_role=UserRoleEnum.ADMIN),
        User(name='Nhân viên A', username='staff', password=pw, user_role=UserRoleEnum.STAFF),
        User(name='Thu ngân B', username='cashier', password=pw, user_role=UserRoleEnum.CASHIER),
        User(name='Khách A', username='customer', password=pw, user_role=UserRoleEnum.CUSTOMER),
        Setting(code='service_fee_percent', value='5', description='Phí phục vụ (%)'),
        Setting(code='max_items', value='10', description='Số món tối đa mỗi hóa đơn'),
        Setting(code='low_stock_threshold', value='5', description='Ngưỡng cảnh báo tồn kho'),
    ])

    drink, cake = Category(name='Thức uống'), Category(name='Bánh')
    db.session.add_all([drink, cake])
    db.session.commit()                  # commit để drink, cake có id

    db.session.add_all([
        Product(name='Cafe sữa đá', price=25000, unit='ly', category_id=drink.id),
        Product(name='Cafe đen đá', price=20000, unit='ly', category_id=drink.id),
        Product(name='Bánh ngọt', price=30000, unit='cái', category_id=cake.id),
    ])
    db.session.commit()