import math
from functools import wraps

from flask import render_template, request, redirect, flash, session, jsonify
from flask_login import login_user, logout_user, login_required, current_user

from eapp import app, login, dao, utils
from eapp.models import UserRoleEnum, ChannelEnum, ReceiptStatusEnum


def home_by_role(user):
    if user.user_role == UserRoleEnum.ADMIN:
        return '/admin'
    if user.user_role == UserRoleEnum.CASHIER:
        return '/cashier'
    return '/'

def roles_required(*roles):
    def wrapper(f):
        @wraps(f)
        def decorated(*args,**kwargs):
            if current_user.user_role not in roles:
                if request.path.startswith('/api/'):
                    return jsonify({'err_msg': 'Bạn không có quyền thực hiện chức năng này!'}), 403

                flash('Bạn không có quyền truy cập chức năng này!', 'danger')
                return redirect(home_by_role(current_user))
            return f(*args, **kwargs)
        return login_required(decorated)
    return wrapper

@app.template_filter('vnd')
def vnd_filter(value):
    return '{:,}'.format(int(value or 0)).replace(',', '.')

@app.route('/')
@roles_required(UserRoleEnum.STAFF)
def index():
    kw=request.args.get('kw')
    cate_id=request.args.get('category_id')
    page=int(request.args.get('page',1))

    products=dao.load_product(kw=kw, cate_id=cate_id, page=page)
    pages=math.ceil(dao.count_product(kw=kw, cate_id=cate_id) / app.config['PAGE_SIZE'])

    return render_template('index.html', products=products, pages=pages)

@app.route('/api/carts', methods=['post'])
@roles_required(UserRoleEnum.STAFF)
def add_to_cart():
    cart = session.get('cart') or {}

    product = dao.get_product_by_id(request.json.get('id'))
    if not product or not product.active:
        return jsonify({'err_msg': 'Món không tồn tại hoặc đã ngừng bán!'}), 404

    max_items = dao.get_max_items()
    if utils.count_cart(cart)['total_quantity'] + 1 > max_items:
        return jsonify({'err_msg': f'Mỗi hóa đơn tối đa {max_items} món!'}), 400

    id = str(product.id)
    if id in cart:
        cart[id]['quantity'] += 1
    else:
        cart[id] = {'id': product.id, 'name': product.name, 'price': product.price, 'quantity': 1}

    session['cart'] = cart
    return jsonify(utils.count_cart(cart))

@app.route('/api/carts/<id>', methods=['put'])
@roles_required(UserRoleEnum.STAFF)
def update_cart(id):
    cart = session.get('cart')
    quantity = request.json.get('quantity')
    if not isinstance(quantity, int) or quantity < 1:
        return jsonify({'err_msg': 'Số lượng không hợp lệ!'}), 400
    if cart and id in cart:
        quantity = int(request.json.get('quantity'))
        total = utils.count_cart(cart)['total_quantity'] - cart[id]['quantity'] + quantity

        if total > dao.get_max_items():
            return jsonify({f'Mỗi hóa đơn tối đa {dao.get_max_items()} món!'}), 400

        cart[id]['quantity'] = quantity

    session['cart'] = cart
    return jsonify(utils.count_cart(cart))

@app.route('/api/carts/<id>', methods=['delete'])
@roles_required(UserRoleEnum.STAFF)
def delete_cart(id):
    cart = session.get('cart')

    if cart and id in cart:
        del cart[id]
        session['cart'] = cart

    return jsonify(utils.count_cart(cart))

@app.route('/cart')
@roles_required(UserRoleEnum.STAFF)
def cart_view():
    cart = dao.refresh_cart(session.get('cart'))
    session['cart'] = cart

    bill = dao.cal_bill(utils.count_cart(cart)['total_amount'])
    return render_template('cart.html', bill=bill, max_items=dao.get_max_items())

@app.route('/api/receipts', methods=['post'])
@roles_required(UserRoleEnum.STAFF)
def create_receipt():
    data = request.json
    channel = ChannelEnum.ONLINE if data.get('channel') == 'online' else ChannelEnum.IN_PLACE
    customer_name = (data.get('customer_name') or '').strip()
    table_no = (data.get('table_no') or '').strip()

    if channel == ChannelEnum.IN_PLACE and not table_no:
        return {'status': 400, 'err_msg': 'Vui lòng nhập số bàn!'}
    if channel == ChannelEnum.ONLINE and not customer_name:
        return {'status': 400, 'err_msg': 'Đơn online cần có tên khách hàng!'}

    try:
        r = dao.add_receipt(session.get('cart'), current_user, channel,
                            customer_name=customer_name or None, table_no=table_no or None)
    except ValueError as ex:
        return {'status': 400, 'err_msg': str(ex)}
    except Exception as ex:
        return {'status': 500, 'err_msg': str(ex)}

    session.pop('cart', None)
    flash('Đã lập hóa đơn và gửi cho thu ngân.', 'success')
    return {'status': 200, 'receipt_id': r.id}

@app.route('/online-orders')
@roles_required(UserRoleEnum.STAFF)
def online_orders_view():
    return render_template('online_order.html', receipts=dao.load_waiting_receipts())


@app.route('/online-orders/<int:receipt_id>/<action>', methods=['post'])
@roles_required(UserRoleEnum.STAFF)
def process_online_order(receipt_id, action):
    try:
        if action == 'accept':
            dao.acp_online_order(receipt_id, current_user)
            flash('Đã tiếp nhận đơn và gửi cho thu ngân.', 'success')
        elif action == 'reject':
            dao.reject_online_order(receipt_id, current_user)
            flash('Đã từ chối đơn.', 'warning')
        else:
            flash('Hành động không hợp lệ.', 'danger')
    except ValueError as ex:
        flash(str(ex), 'danger')

    return redirect('/online-orders')

@app.route('/order')
@roles_required(UserRoleEnum.CUSTOMER)
def customer_menu():
    kw = request.args.get('kw')
    cate_id = request.args.get('category_id')
    page = int(request.args.get('page', 1))

    products = dao.load_product(kw=kw, cate_id=cate_id, page=page)
    pages = math.ceil(dao.count_product(kw=kw, cate_id=cate_id) / app.config['PAGE_SIZE'])

    return render_template('customer/menu.html', products=products, pages=pages)

@app.route('/api/order/carts', methods=['post'])
@roles_required(UserRoleEnum.CUSTOMER)
def add_to_order_cart():
    cart = session.get('order_cart') or {}

    product = dao.get_product_by_id(request.json.get('id'))
    if not product or not product.active:
        return jsonify({'err_msg': 'Món không tồn tại hoặc đã ngừng bán!'}), 404

    max_items = dao.get_max_items()
    if utils.count_cart(cart)['total_quantity'] + 1 > max_items:
        return jsonify({'err_msg': f'Mỗi đơn tối đa {max_items} món!'}), 400

    id = str(product.id)
    if id in cart:
        cart[id]['quantity'] += 1
    else:
        cart[id] = {'id': product.id, 'name': product.name, 'price': product.price, 'quantity': 1}

    session['order_cart'] = cart
    return jsonify(utils.count_cart(cart))

@app.route('/api/order/carts/<id>', methods=['put'])
@roles_required(UserRoleEnum.CUSTOMER)
def update_order_cart(id):
    cart = session.get('order_cart')

    if cart and id in cart:
        quantity = request.json.get('quantity')
        if not isinstance(quantity, int) or quantity < 1:
            return jsonify({'err_msg': 'Số lượng không hợp lệ!'}), 400

        max_items = dao.get_max_items()
        total = utils.count_cart(cart)['total_quantity'] - cart[id]['quantity'] + quantity
        if total > max_items:
            return jsonify({'err_msg': f'Mỗi đơn tối đa {max_items} món!'}), 400

        cart[id]['quantity'] = quantity
        session['order_cart'] = cart

    return jsonify(utils.count_cart(cart))

@app.route('/api/order/carts/<id>', methods=['delete'])
@roles_required(UserRoleEnum.CUSTOMER)
def delete_order_cart(id):
    cart = session.get('order_cart')

    if cart and id in cart:
        del cart[id]
        session['order_cart'] = cart

    return jsonify(utils.count_cart(cart))

@app.route('/order/cart')
@roles_required(UserRoleEnum.CUSTOMER)
def customer_cart_view():
    cart = dao.refresh_cart(session.get('order_cart'))
    session['order_cart'] = cart

    bill = dao.cal_bill(utils.count_cart(cart)['total_amount'])
    return render_template('customer/cart.html', bill=bill, max_items=dao.get_max_items())

@app.route('/api/order/submit', methods=['post'])
@roles_required(UserRoleEnum.CUSTOMER)
def submit_order():
    try:
        dao.add_online_order(session.get('order_cart'), current_user)
    except ValueError as ex:
        return {'status': 400, 'err_msg': str(ex)}
    except Exception as ex:
        return {'status': 500, 'err_msg': str(ex)}

    session.pop('order_cart', None)
    return {'status': 200}

@app.route('/order/done')
@roles_required(UserRoleEnum.CUSTOMER)
def customer_done_view():
    r = dao.latest_customer_receipt(current_user.id)
    if not r:
        return redirect('/order')

    return render_template('customer/done.html', r=r)

@app.route('/receipts/<int:receipt_id>')
@login_required
def receipt_view(receipt_id):
    r = dao.get_receipt(receipt_id)
    if not r:
        flash('Hành động không hợp lệ.', 'danger')
        return redirect(home_by_role(current_user))

    # khách chỉ được xem hóa đơn của chính mình
    if current_user.user_role == UserRoleEnum.CUSTOMER and r.customer_id != current_user.id:
        flash('Bạn không có quyền xem hóa đơn này!', 'danger')
        return redirect('/order')

    return render_template('receipt.html', r=r)

@app.route('/cashier')
@roles_required(UserRoleEnum.CASHIER)
def cashier_view():
    return render_template('cashier.html', receipts=dao.load_pending_receipts())

@app.route('/receipts/<int:receipt_id>/<action>', methods=['post'])
@roles_required(UserRoleEnum.CASHIER)
def process_receipt(receipt_id, action):
    try:
        if action == 'pay':
            low, no_recipe = dao.pay_receipt(receipt_id, current_user)
            flash('Đã thanh toán hóa đơn.', 'success')
            if no_recipe:
                flash('Món chưa có công thức nên chưa trừ kho: ' + ', '.join(no_recipe), 'info')
            if low:
                flash('Nguyên liệu sắp hết, báo Quản lý nhập thêm: ' + ', '.join(i.name for i in low), 'warning')
            return redirect(f'/receipts/{receipt_id}')
        elif action == 'cancel':
            dao.cancel_receipt(receipt_id, current_user)
            flash('Đã hủy hóa đơn.', 'warning')
        else:
            flash('Hành động không hợp lệ.', 'danger')
    except ValueError as ex:
        flash(str(ex), 'danger')

    return redirect('/cashier')

@app.route('/login')
def login_view():
    if current_user.is_authenticated:
        return redirect(home_by_role(current_user))
    return render_template('login.html')

@app.route('/login', methods=['post'])
def login_process():
    username = request.form.get('username', '')
    password = request.form.get('password', '')

    u = dao.authenticated(username=username, password=password)
    if not u:
        return render_template('login.html', err_msg='Sai tên đăng nhập hoặc mật khẩu!')

    login_user(user=u)

    next = request.args.get('next')
    if next and next.startswith('/') and not next.startswith('//'):
        return redirect(next)

    return redirect(home_by_role(u))

@app.route('/register')
def register_view():
    if current_user.is_authenticated:
        return redirect(home_by_role(current_user))
    return render_template('register.html')

@app.route('/register', methods=['post'])
def register_process():
    f = request.form

    try:
        dao.register_customer(name=f.get('name'), username=f.get('username'),
                              password=f.get('password', ''), confirm=f.get('confirm', ''),
                              avatar=request.files.get('avatar'))
    except ValueError as ex:
        return render_template('register.html', err_msg=str(ex), form=f)

    flash('Đăng ký thành công, hãy đăng nhập để đặt món.', 'success')
    return redirect('/login')

@app.route('/logout')
def logout_process():
    logout_user()
    session.pop('cart', None)
    session.pop('order_cart', None)
    return redirect('/login')

@login.user_loader
def get_user(user_id):
    return dao.get_user_by_id(user_id)

@app.context_processor
def common_responses():
    is_staff = current_user.is_authenticated and current_user.user_role == UserRoleEnum.STAFF

    return {
        'categories': dao.load_categories(),
        'carts': utils.count_cart(session.get('cart')),
        'order_carts': utils.count_cart(session.get('order_cart')),
        'awaiting_count': dao.count_waiting() if is_staff else 0,
        'home_url': home_by_role(current_user) if current_user.is_authenticated else '/login',
        'UserRoleEnum': UserRoleEnum,
        'ReceiptStatusEnum': ReceiptStatusEnum,
        'ChannelEnum': ChannelEnum
    }