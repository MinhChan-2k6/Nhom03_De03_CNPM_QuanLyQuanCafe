import secrets
from flask import abort, Response, send_from_directory
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import RequestEntityTooLarge
from functools import wraps

from flask import render_template, request, redirect, flash, session, jsonify, url_for
from flask_login import login_user, logout_user, login_required, current_user

from eapp import app, login, dao, utils, db, customer, staff, checkout, stock
from eapp.models import UserRoleEnum, ChannelEnum, ReceiptStatusEnum


app.register_blueprint(checkout.gateway)
login.login_message = 'Vui lòng đăng nhập để tiếp tục.'


def home_by_role(user):
    if user.user_role == UserRoleEnum.ADMIN:
        return '/admin'
    if user.user_role == UserRoleEnum.CASHIER:
        return '/cashier'
    if user.user_role == UserRoleEnum.CUSTOMER:
        return '/order'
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

def customer_or_guest(view):
    """Cho phép xem và sửa giỏ trước khi đăng nhập."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user.is_authenticated and current_user.user_role != UserRoleEnum.CUSTOMER:
            if request.path.startswith('/api/'):
                return jsonify(err_msg='Chỉ khách hàng được đặt món.'), 403
            return redirect(home_by_role(current_user))
        return view(*args, **kwargs)
    return wrapped


@app.template_filter('vnd')
def vnd_filter(value):
    return '{:,}'.format(int(value or 0)).replace(',', '.')

@app.route('/')
def index():
    # Giữ URL thực đơn của phục vụ và không tải dữ liệu nội bộ cho khách.
    if not current_user.is_authenticated or current_user.user_role == UserRoleEnum.CUSTOMER:
        return render_template('home.html')
    if current_user.user_role != UserRoleEnum.STAFF:
        return redirect(home_by_role(current_user))

    context = customer.menu_page()
    template = 'customer/items.html' if request.args.get('partial') == '1' else 'index.html'
    return render_template(template, **context)


def staff_action(fn):
    @wraps(fn)
    @roles_required(UserRoleEnum.STAFF)
    def execute(*args, **kwargs):
        if not session.get('staff_csrf') or request.headers.get('X-Staff-Token') != session['staff_csrf']:
            return jsonify(err_msg='Phiên đã thay đổi. Vui lòng tải lại trang.'), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(err_msg='Dữ liệu không hợp lệ.'), 400
        try:
            return fn(data, *args, **kwargs)
        except ValueError as exc:
            db.session.rollback()
            return jsonify(err_msg=str(exc)), 400
        except SQLAlchemyError:
            db.session.rollback()
            app.logger.exception('Không lưu được đơn phục vụ')
            return jsonify(err_msg='Không lưu được thay đổi. Hãy tải lại để kiểm tra đơn.'), 409
    return execute


@app.post('/api/carts')
@staff_action
def add_to_cart(data):
    pid = data.get('id')
    if type(pid) is not int or not 1 <= pid <= 2147483647:
        raise ValueError('Món không hợp lệ.')
    p = dao.get_product_by_id(pid)
    if not p or not p.active:
        raise ValueError('Món đã ngừng bán.')
    cart = dict(session.get('cart', {}))
    if utils.count_cart(cart)['total_quantity'] >= dao.get_max_items():
        raise ValueError(f'Mỗi hóa đơn tối đa {dao.get_max_items()} món.')
    qty = cart.get(str(pid), {}).get('quantity', 0)
    cart[str(pid)] = dict(id=pid, name=p.name, price=p.price, quantity=qty+1)
    stock.check(stock.quantities(cart), internal=True)
    session['cart'] = cart
    session.setdefault('draft_id', secrets.token_hex(24))
    return jsonify(utils.count_cart(cart))


@app.put('/api/carts')
@staff_action
def save_staff_draft(data):
    staff.check_draft(data)
    cart, _ = staff.validate_lines(data, allow_empty=True)
    return validate_edit(cart, stock.quantities(session.get('cart', {})), save=True)


def validate_edit(cart, previous, save=False):
    counts = stock.quantities(cart)
    problem = stock.warning(counts, internal=True)
    # Cho giảm dần/xóa từng dòng khi đơn cũ thiếu nhiều nguyên liệu cùng lúc.
    if problem and any(q > previous.get(pid, 0) for pid, q in counts.items()):
        raise ValueError(problem)
    if save:
        session['cart'] = cart
    return jsonify(**utils.count_cart(cart), problem=problem)


@app.post('/api/staff/preview/<int:rid>')
@staff_action
def preview_edit(data, rid):
    r = dao.get_receipt(rid)
    if not r or r.status != ReceiptStatusEnum.WAITING:
        raise ValueError('Đơn không còn chờ tiếp nhận.')
    cart, _ = staff.validate_lines(data, r, allow_empty=True)
    return validate_edit(cart, {line.product_id: line.quantity for line in r.details})


@app.get('/cart')
@roles_required(UserRoleEnum.STAFF)
def cart_view():
    old = session.get('cart', {})
    cart = dao.refresh_cart(old)
    if old != cart:
        flash('Thực đơn đã thay đổi. Hãy kiểm tra lại món và giá.', 'warning')
    session['cart'] = cart
    return render_template('cart.html', editor=staff.editor())


@app.post('/api/staff/customer')
@staff_action
def verify_customer(data):
    session.pop('verified_customer', None)
    account = staff.identify(staff.lookup(data.get('username')))
    session['verified_customer'] = account
    return jsonify(name=account['name'], username=account['username'])


@app.post('/api/receipts')
@staff_action
def create_receipt(data):
    staff.ensure_decisions()
    r = staff.create_order(data)
    flash(f'Đã lập đơn {r} · Bàn {r.table_no} và gửi cho thu ngân.', 'success')
    return jsonify(status=200, receipt_id=r.id, redirect='/cart')


@app.get('/online-orders')
@roles_required(UserRoleEnum.STAFF)
def online_orders_view():
    if request.args.get('check'):
        return jsonify(ids=dao.waiting_ids())
    receipts = dao.load_waiting_receipts()
    selected = request.args.get('order', type=int)
    current = next((r for r in receipts if r.id == selected), None)
    if selected and not current:
        flash('Đơn đã được xử lý hoặc không còn chờ tiếp nhận.', 'warning')
    if not current and receipts:
        current = receipts[0]
    return render_template('online_order.html', receipts=receipts, r=current,
                           editor=staff.editor(current) if current else None, reasons=staff.REASONS)


@app.post('/online-orders/<int:receipt_id>/<action>')
@staff_action
def process_online_order(data, receipt_id, action):
    staff.ensure_decisions()
    r = staff.decide(receipt_id, action, data)
    if action == 'accept':
        flash(f'Đã tiếp nhận {r} và gửi cho thu ngân.', 'success')
    else:
        flash(f'Đã từ chối {r}. Khách có thể xem lý do trong lịch sử đơn.', 'warning')
    return jsonify(status=200, redirect='/online-orders')


@app.route('/order')
@customer_or_guest
def customer_menu():
    context = customer.menu_page()
    template = 'customer/items.html' if request.args.get('partial') == '1' else 'customer/menu.html'
    return render_template(template, **context)


@app.route('/api/order/carts', methods=['post'])
@customer_or_guest
def add_to_order_cart():
    cart = {k: dict(v) for k, v in session.get('order_cart', {}).items()}

    body = request.get_json(silent=True)
    mid = body.get('id') if isinstance(body, dict) else None
    if type(mid) is not int or not 0 < mid < 2**31:
        return jsonify(err_msg='Mã món không hợp lệ.'), 400
    product = dao.get_product_by_id(mid)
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

    try:
        stock.check(stock.quantities(cart), focus=mid)
    except ValueError as exc:
        return jsonify(err_msg=str(exc)), 400
    session['order_cart'] = cart
    return jsonify(utils.count_cart(cart))

@app.route('/api/order/carts/<id>', methods=['put'])
@customer_or_guest
def update_order_cart(id):
    cart = session.get('order_cart')

    if cart and id in cart:
        body = request.get_json(silent=True)
        quantity = body.get('quantity') if isinstance(body, dict) else None
        if type(quantity) is not int or quantity < 1:
            return jsonify({'err_msg': 'Số lượng không hợp lệ!'}), 400

        max_items = dao.get_max_items()
        total = utils.count_cart(cart)['total_quantity'] - cart[id]['quantity'] + quantity
        if total > max_items and quantity >= cart[id]['quantity']:
            return jsonify({'err_msg': f'Mỗi đơn tối đa {max_items} món!'}), 400

        counts = stock.quantities(cart)
        counts[int(id)] = quantity
        if quantity >= cart[id]['quantity']:
            try:
                stock.check(counts, focus=int(id))
            except ValueError as exc:
                return jsonify(err_msg=str(exc)), 400
        cart[id]['quantity'] = quantity
        session['order_cart'] = cart

    return jsonify(utils.count_cart(cart))

@app.route('/api/order/carts/<id>', methods=['delete'])
@customer_or_guest
def delete_order_cart(id):
    cart = session.get('order_cart')

    if cart and id in cart:
        del cart[id]
        session['order_cart'] = cart

    return jsonify(utils.count_cart(cart))

@app.route('/order/cart')
@customer_or_guest
def customer_cart_view():
    old = session.get('order_cart') or {}
    cart = dao.refresh_cart(old)
    for key in old.keys() - cart.keys():
        cart[key] = old[key]
    if old != cart:
        flash('Thông tin món đã thay đổi. Vui lòng kiểm tra giỏ trước khi gửi.', 'warning')
    session['order_cart'] = cart

    bill = dao.cal_bill(utils.count_cart(cart)['total_amount'])
    counts = stock.quantities(cart)
    problem = stock.warning(counts)
    limit = dao.get_max_items()
    if sum(counts.values()) > limit:
        problem = f'Mỗi đơn tối đa {limit} món. Vui lòng giảm số lượng.'
    return render_template('customer/cart.html', bill=bill, max_items=limit, problem=problem)

@app.route('/api/order/submit', methods=['post'])
@roles_required(UserRoleEnum.CUSTOMER)
def submit_order():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(err_msg='Yêu cầu gọi món không hợp lệ.'), 400
    channel = body.get('channel', 'online')
    table = None
    if channel not in ('online','in_place'):
        return jsonify(err_msg='Hình thức đặt món không hợp lệ.'), 400
    if channel == 'in_place':
        table = body.get('table_no')
        if type(table) is not int or not 0 < table < 2**31:
            return jsonify(err_msg='Vui lòng nhập số bàn hợp lệ.'), 400
    try:
        dao.add_customer_order(session.get('order_cart'), current_user, table, body.get('total'))
    except ValueError as ex:
        db.session.rollback()
        return {'status': 400, 'err_msg': str(ex)}, 400
    except SQLAlchemyError:
        db.session.rollback()
        return {'status': 500, 'err_msg': 'Chưa lưu được đơn. Vui lòng kiểm tra lại.'}, 500

    session.pop('order_cart', None)
    return {'status': 200}

@app.route('/order/done')
@customer_or_guest
def customer_done_view():
    if not current_user.is_authenticated:
        return render_template('customer/done.html')
    session.setdefault('order_check_csrf',secrets.token_hex(32))
    ctx = customer.orders_for(current_user.id)
    ctx['payments'] = checkout.for_orders(ctx['active']+ctx['history'])
    ctx['rejections'] = staff.rejection_reasons(ctx['history'])
    if request.args.get('partial') == '1':
        return render_template('customer/orders.html',**ctx)
    return render_template('customer/done.html', **ctx)


def limit_upload():
    # Flask 3.1 hỗ trợ giới hạn theo từng yêu cầu. save_avatar vẫn giới hạn ảnh ở 3 MB.
    if getattr(request.__class__.max_content_length, 'fset', None):
        request.max_content_length = 4*1024*1024


@app.route('/profile',methods=['GET','POST'])
@roles_required(UserRoleEnum.CUSTOMER)
def profile():
    session.setdefault('profile_token', secrets.token_hex(32))
    if request.method == 'POST':
        limit_upload()
        try:
            message = customer.change_profile(current_user)
        except ValueError as exc:
            return render_template('customer/profile.html',error=str(exc)),400
        except RequestEntityTooLarge:
            return render_template('customer/profile.html',error='Ảnh vượt quá 3 MB.'),413
        except (SQLAlchemyError,OSError):
            db.session.rollback()
            return render_template('customer/profile.html',error='Không lưu được thay đổi. Vui lòng thử lại.'),503
        flash(message,'success')
        return redirect(url_for('profile'))
    return render_template('customer/profile.html')


@app.get('/profile/avatar/<filename>')
@roles_required(UserRoleEnum.CUSTOMER)
def avatar_file(filename):
    if current_user.avatar != '/profile/avatar/' + filename:
        abort(404)
    from eapp.models import ProfileImage
    image = db.session.get(ProfileImage, current_user.id)
    if image is None:
        # Tài khoản local cũ có thể còn ảnh trong thư mục instance.
        from eapp import ON_RENDER
        if not ON_RENDER and filename.endswith('.jpg'):
            return send_from_directory(app.instance_path + '/avatars', filename)
        abort(404)
    return Response(image.data, mimetype='image/jpeg')


@app.after_request
def private_customer_pages(response):
    if request.path.startswith(('/cashier','/vnpay','/order','/profile','/receipts','/cart','/online-orders','/api/')) or request.path=='/':
        response.headers['Cache-Control']='private, no-store'
    if request.path.startswith(('/vnpay','/cashier')):
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['X-Frame-Options']='DENY'
    return response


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

    if current_user.user_role == UserRoleEnum.CASHIER and r.status == ReceiptStatusEnum.PAID:
        return render_template('cash_print.html', r=r, p=checkout.for_orders([r]).get(r.id))
    return render_template('receipt.html', r=r)

@app.route('/cashier')
@roles_required(UserRoleEnum.CASHIER)
def cashier_view():
    return checkout.board()


@app.get('/cashier/history')
@roles_required(UserRoleEnum.CASHIER)
def cashier_history():
    return checkout.history()


@app.post('/receipts/<int:receipt_id>/<action>')
@roles_required(UserRoleEnum.CASHIER)
def process_receipt(receipt_id, action):
    return checkout.process(receipt_id, action)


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

    if current_user.is_authenticated:
        return redirect(home_by_role(current_user))
    login_user(user=u)
    if u.user_role == UserRoleEnum.CUSTOMER:
        target = request.args.get('next')
        if target in ('/order/cart', '/order/done', '/profile'):
            return redirect(target)
        if session.get('order_cart'):
            return redirect('/order/cart')
    else:
        session.pop('order_cart', None)

    return redirect(home_by_role(u))

@app.route('/register')
def register_view():
    if current_user.is_authenticated:
        return redirect(home_by_role(current_user))
    return render_template('register.html')

@app.route('/register', methods=['post'])
def register_process():
    limit_upload()
    try:
        f = request.form
    except RequestEntityTooLarge:
        return render_template('register.html', err_msg='Ảnh vượt quá 3 MB.'),413

    try:
        dao.register_customer(name=f.get('name'), username=f.get('username'),
                              password=f.get('password', ''), confirm=f.get('confirm', ''),
                              avatar=request.files.get('avatar'))
    except ValueError as ex:
        return render_template('register.html', err_msg=str(ex), form=f)
    except (SQLAlchemyError, OSError):
        db.session.rollback()
        return render_template('register.html', err_msg='Không tạo được tài khoản. Vui lòng thử lại.',form=f),503

    flash('Đăng ký thành công, hãy đăng nhập để đặt món.', 'success')
    return redirect(url_for('login_view', next=request.args.get('next')))

@app.route('/logout')
def logout_process():
    logout_user()
    session.pop('cart', None)
    session.pop('order_cart', None)
    session.pop('profile_token',None)
    for key in ('staff_csrf', 'draft_id', 'verified_customer','cash_csrf','gateway_csrf'):
        session.pop(key, None)
    return redirect('/login')

@login.user_loader
def get_user(user_id):
    return dao.get_user_by_id(user_id)

@app.context_processor
def common_responses():
    is_staff = current_user.is_authenticated and current_user.user_role == UserRoleEnum.STAFF

    if is_staff and 'staff_csrf' not in session:
        session['staff_csrf'] = secrets.token_hex(32)
    return {
        'carts': utils.count_cart(session.get('cart')),
        'order_carts': utils.count_cart(session.get('order_cart')),
        'awaiting_count': dao.count_waiting() if is_staff else 0,
        'home_url': home_by_role(current_user) if current_user.is_authenticated else '/login',
        'UserRoleEnum': UserRoleEnum,
        'ReceiptStatusEnum': ReceiptStatusEnum,
        'ChannelEnum': ChannelEnum
    }