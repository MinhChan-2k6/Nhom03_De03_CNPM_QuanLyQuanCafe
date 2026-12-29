"""Quầy thu ngân, đối soát và cổng thanh toán cho khách."""
from datetime import date, datetime, timedelta
from io import BytesIO
import re
import secrets
import logging

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect, render_template,
                   request, send_file, session)
from flask_login import current_user
from sqlalchemy import inspect, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import CreateTable

from eapp import dao, db, sandbox, stock, vnpay_queue as checks
from eapp.models import PaymentAttempt as Pay, Receipt, ReceiptStatusEnum as State, UserRoleEnum as Role

gateway = Blueprint('gateway', __name__)
ACTIVE = ('READY','PROCESSING')
payment_log = logging.getLogger('eapp.vnpay')
payment_log.setLevel(logging.INFO)
if not payment_log.hasHandlers():
    payment_log.addHandler(logging.StreamHandler())
    payment_log.propagate = False
WATCH = timedelta(minutes=2)


def log_failure(source, ref, exc):
    # Không ghi chuỗi truy vấn, ticket, tham số SQL hay bí mật vào log.
    original = getattr(exc, 'orig', exc)
    args = getattr(original, 'args', ())
    code = args[0] if args and isinstance(args[0], int) else '-'
    payment_log.error('VNPay %s ref=%s error=%s code=%s', source, ref, type(original).__name__, code)


def start_checks(app):
    checks.start(app, apply_result)


def ensure_table():
    if not current_app.extensions.get('payments_ready'):
        # Dùng cùng kết nối với Flask-Login để tránh chờ khóa metadata của bảng user.
        # Chỉ gọi lúc vào quầy, trước mọi ghi dữ liệu nghiệp vụ.
        conn = db.session.connection()
        if not inspect(conn).has_table(Pay.__tablename__):
            db.session.execute(CreateTable(Pay.__table__, if_not_exists=True))
            db.session.commit()
        current_app.extensions['payments_ready'] = True


def for_orders(rows):
    ids = [r.id for r in rows]
    if not ids or not inspect(db.session.connection()).has_table(Pay.__tablename__):
        return {}
    return {p.receipt_id:p for p in Pay.query.filter(Pay.receipt_id.in_(ids),
             Pay.state.in_((*ACTIVE,'PAID'))).order_by(Pay.id)}


def locked(rid):
    r = Receipt.query.filter_by(id=rid).populate_existing().with_for_update().first()
    if not r or r.status != State.PENDING or not r.user_id:
        raise ValueError('Hóa đơn chưa được gửi hoặc đã xử lý. Hãy làm mới danh sách.')
    p = Pay.query.filter(Pay.receipt_id==rid,Pay.state.in_(ACTIVE)).populate_existing().with_for_update().first()
    return r,p


def new_payment(r, method, state):
    p = Pay(receipt_id=r.id,cashier_id=current_user.id, amount=int(r.total), method=method,
            state=state, ref='QC'+secrets.token_hex(12), created=sandbox.now())
    db.session.add(p)
    return p


def notify_stock():
    low = dao.low_stock_ingredient()
    if low:
        flash('Nguyên liệu sắp hết · '+', '.join(i.name for i in low),'warning')


def process(rid, action):
    back = '/cashier?order='+str(rid)
    if not session.get('cash_csrf') or request.form.get('csrf') != session['cash_csrf']:
        abort(403)
    try:
        ensure_table()
        r,p = locked(rid)
        total = int(r.total)
        if total != r.total or total<=0 or request.form.get('total') != str(total):
            raise ValueError('Tổng tiền không hợp lệ hoặc đã thay đổi. Kiểm tra lại hóa đơn.')
        if p and request.form.get('ref') != p.ref:
            raise ValueError('Trạng thái giao dịch đã thay đổi. Kiểm tra lại hóa đơn.')
        if action=='check' and p and p.state=='PROCESSING':
            number=request.form.get('transaction_no','').strip()
            if number and (not re.fullmatch('[0-9]{1,15}',number) or not int(number)):
                raise ValueError('Nhập đúng mã giao dịch VNPay (1–15 chữ số).')
            flash(checks.manual(p,number),'info')
            return redirect(back)
        if action=='withdraw' and p and p.state=='READY':
            stock.release(r)
            p.state='VOID'
            message='Đã đóng liên kết thanh toán.'
        elif p:
            raise ValueError('VNPay đang mở cho hóa đơn này. Không thu thêm tiền.')
        elif action=='pay':
            raw = request.form.get('cash','')
            if not re.fullmatch('[0-9]{1,12}',raw) or int(raw)<total:
                raise ValueError('Tiền khách đưa phải đủ tổng thanh toán.')
            p = new_payment(r,'CASH','PAID')
            p.tendered = int(raw)
            dao.settle_receipt(r, current_user.id, sandbox.now())
            notify_stock()
            message=f'Đã nhận tiền mặt cho {r}.'
            back=f'/receipts/{rid}'
        elif action=='enable':
            code,_,_,_,_ = sandbox.config()
            if not 5000<=total<=9999999999:
                raise ValueError('Số tiền nằm ngoài phạm vi thanh toán VNPay Sandbox.')
            stock.prepare(r)
            p = new_payment(r,'VNPAY','READY')
            p.ticket = secrets.token_urlsafe(32)
            p.terminal = code
            message='Đã mở VNPay. Khách có thể quét mã tại quầy.'
        elif action=='cancel':
            stock.release(r)
            r.status = State.CANCEL
            r.cashier_id = current_user.id
            message=f'Đã hủy {r}.'
            back='/cashier'
        else:
            raise ValueError('Thao tác không còn phù hợp với trạng thái hóa đơn.')
        db.session.commit()
        flash(message,'success')
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc),'warning')
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('Lỗi xử lý hóa đơn thu ngân')
        flash('Chưa xác định được kết quả. Hãy kiểm tra lịch sử trước khi thu lại.','danger')
    return redirect(back)


@gateway.post('/vnpay/status/<int:rid>')
def order_status(rid):
    """Chỉ tra cứu giao dịch sẵn có, không tạo yêu cầu thu tiền."""
    if not current_user.is_authenticated or current_user.user_role not in (Role.CUSTOMER,Role.CASHIER):
        abort(403)
    cashier = current_user.user_role == Role.CASHIER
    key = 'cash_csrf' if cashier else 'order_check_csrf'
    if not session.get(key) or request.form.get('csrf') != session[key]:
        abort(403)
    ref = request.form.get('ref', '')
    if not re.fullmatch(r'QC[a-f0-9]{24}',ref):
        abort(400)
    try:
        if not cashier and not Receipt.query.filter_by(id=rid,customer_id=current_user.id).first():
            abort(404)
        r,p = locked(rid)
        if not cashier and r.customer_id != current_user.id:
            abort(404)
        if not p or p.ref!=ref or p.method!='VNPAY' or p.state!='PROCESSING' or r.total!=p.amount:
            return jsonify(refresh=True),409
        if request.form.get('auto')=='1':
            return jsonify(skipped=True)
        return jsonify(message=checks.manual(p))
    except ValueError:
        db.session.rollback()
        return jsonify(refresh=True),409
    except SQLAlchemyError as exc:
        db.session.rollback()
        log_failure('Status',ref,exc)
        return jsonify(message='Chưa đọc được trạng thái đơn. Vui lòng thử lại sau.'),503


def board():
    ensure_table()
    if 'cash_csrf' not in session:
        session['cash_csrf']=secrets.token_hex(32)
    rows = Receipt.query.filter(Receipt.status==State.PENDING, Receipt.user_id.isnot(None)).order_by(
        Receipt.created_date, Receipt.id).all()
    payments = for_orders(rows)
    info = [[r.id, payments[r.id].state if r.id in payments else 'OPEN'] for r in rows]
    selected = request.args.get('order',type=int)
    r = next((x for x in rows if x.id==selected),None) if selected else (rows[0] if rows else None)
    if request.args.get('poll'):
        paid = bool(selected and r is None and Receipt.query.filter_by(id=selected,status=State.PAID).first())
        return jsonify(queue=info,paid=paid, vnpay=checks.details(payments.get(r.id) if r else None))
    if selected and not r:
        if Receipt.query.filter_by(id=selected,status=State.PAID).first():
            return redirect(f'/receipts/{selected}')
        return redirect('/cashier')
    origin = error = ''
    try:
        origin = sandbox.config()[2]
    except ValueError as exc:
        error = str(exc)
    current=payments.get(r.id) if r else None
    problem = ''
    if r and not current:
        try:
            stock.prepare(r, lock=False)
        except ValueError as exc:
            problem = str(exc)
    return render_template('cashier.html', rows=rows,r=r, payments=payments, queue=info,
                           stock_problem=problem,
                           query_mode=sandbox.value('VNP_SERVER_IP', sandbox.DEFAULT_IP).lower(),
                           diagnostic=checks.details(current),
                           p=current, origin=origin, ipn_url=(origin + sandbox.IPN_PATH if origin else 'Chưa cấu hình URL công khai'), config_error=error)


def history():
    ensure_table()
    keyword = request.args.get('q','').strip()[:80]
    day = request.args.get('day','')
    method = request.args.get('method','')
    rows = Receipt.query.outerjoin(Pay,(Pay.receipt_id==Receipt.id)&(Pay.state=='PAID')).filter(
        Receipt.status==State.PAID)
    if keyword:
        number = keyword.upper().removeprefix('HD').strip()
        match = [Receipt.customer_name.contains(keyword,autoescape=True), Pay.txn==keyword,Pay.ref==keyword]
        if re.fullmatch('[0-9]{1,10}',number):
            match += [Receipt.id==int(number), Receipt.table_no==int(number)]
        rows = rows.filter(or_(*match))
    if day:
        try:
            start=date.fromisoformat(day)
            rows=rows.filter(Receipt.paid_date>=start,Receipt.paid_date<start+timedelta(days=1))
        except (ValueError,OverflowError):
            day=''
    if method in ('CASH','VNPAY'):
        rows=rows.filter(Pay.method==method)
    elif method=='OLD':
        rows=rows.filter(Pay.id.is_(None))
    else:
        method=''
    count=rows.count()
    pages=max(1,(count+11)//12)
    page=min(pages,max(1,request.args.get('page',1,type=int)))
    data=rows.order_by(Receipt.paid_date.desc(), Receipt.id.desc()).offset((page-1)*12).limit(12).all()
    return render_template('cash_history.html',rows=data,payments=for_orders(data),count=count,
                           page=page,pages=pages,filters=dict(q=keyword,day=day,method=method))


def apply_result(data, query=False):
    """Dùng chung cho IPN và QueryDr đã xác thực. Khóa hóa đơn trước, giao dịch sau."""
    ref=data.get('vnp_TxnRef','')
    if not re.fullmatch('QC[a-f0-9]{24}',ref):
        return '01'
    pid=db.session.query(Pay.receipt_id).filter_by(ref=ref).scalar()
    if not pid:
        return '01'
    r=Receipt.query.filter_by(id=pid).populate_existing().with_for_update().first()
    p=Pay.query.filter_by(ref=ref).populate_existing().with_for_update().first()
    if not p or not r or p.method!='VNPAY' or p.terminal!=data.get('vnp_TmnCode'):
        return '01'
    amount=data.get('vnp_Amount','')
    if (not re.fullmatch('[0-9]{1,12}',amount) or int(amount)!=p.amount*100 or r.total!=p.amount
            or data.get('vnp_CurrCode','VND')!='VND'):
        return '04'
    if r.status!=State.PENDING or p.state!='PROCESSING':
        return '02'
    response=data.get('vnp_ResponseCode','')
    status=data.get('vnp_TransactionStatus')
    if response=='00' and status=='00':
        txn=data.get('vnp_TransactionNo','')
        if not re.fullmatch('[0-9]{1,15}',txn) or not int(txn):
            return '99'
        paid_at=sandbox.now()
        if data.get('vnp_PayDate'):
            try:
                paid_at=datetime.strptime(data['vnp_PayDate'],sandbox.FORMAT)
            except ValueError:
                return '99'
        p.txn=txn
        p.state='PAID'
        dao.settle_receipt(r,p.cashier_id,paid_at)
    elif status=='02' and re.fullmatch('[0-9]{2}',response) and (query or response!='00'):
        stock.release(r)
        p.state='FAILED'
    else:
        return '99'
    row=checks.get_locked(ref)
    row.due_at=None
    row.note=None
    if not query:
        row.ipn_code='00'
    db.session.commit()
    return '00'


# Đăng ký đường dẫn chính trước để url_for chọn đúng. Giữ bí danh cho cấu hình cũ.
@gateway.get('/vnpay/ipn', strict_slashes=False)
@gateway.get(sandbox.IPN_PATH, strict_slashes=False)
def ipn():
    ref = '-'
    try:
        data=sandbox.verified(request.args)
        if data and re.fullmatch('QC[a-f0-9]{24}',data.get('vnp_TxnRef','')):
            ref=data['vnp_TxnRef']
        rc=apply_result(data) if data else '97'
    except (ValueError,SQLAlchemyError) as exc:
        db.session.rollback()
        log_failure('IPN apply', ref, exc)
        rc='99'
    if ref != '-' and rc in ('04','99'):
        db.session.rollback()
        try:
            checks.Check.query.filter_by(ref=ref).update({'ipn_code':rc})
            db.session.commit()
        except SQLAlchemyError as exc:
            db.session.rollback()
            log_failure('IPN note',ref,exc)
    payment_log.log(20 if rc in ('00','02') else 30,'VNPay IPN RspCode=%s ref=%s path=%s',rc,ref,request.path)
    messages={'00':'Confirm Success','01':'Order not found','02':'Order already confirmed',
              '04':'Invalid amount','97':'Invalid signature','99':'Retry later'}
    return jsonify(RspCode=rc,Message=messages[rc])


@gateway.get('/vnpay/return')
def returned():
    # Không ghi nhận thanh toán chỉ từ chuyển hướng của trình duyệt.
    ticket=None
    ref='-'
    try:
        data=sandbox.verified(request.args)
        if not data:
            payment_log.warning('VNPay Return rejected: invalid signature or terminal')
            abort(400)
        p=Pay.query.filter_by(ref=data.get('vnp_TxnRef'),method='VNPAY').first()
        if not p or not p.ticket or data.get('vnp_Amount')!=str(p.amount*100) or data.get('vnp_TmnCode')!=p.terminal:
            payment_log.warning('VNPay Return rejected: mismatch ref, amount or terminal')
            abort(400)
        ticket=p.ticket
        ref=p.ref
        payment_log.info('VNPay Return verified ref=%s state=%s', ref, p.state)
        if p.state=='PROCESSING':
            r,active=locked(p.receipt_id)
            if active and active.ref==ref and active.amount==r.total:
                checks.record_return(active,data)
    except (ValueError,SQLAlchemyError) as exc:
        db.session.rollback()
        log_failure('Return', ref, exc)
        if not ticket:
            abort(400)
    return redirect('/vnpay/t/'+ticket)


@gateway.route('/vnpay/t/<ticket>',methods=['GET','POST'])
def visit(ticket):
    if not re.fullmatch('[a-zA-Z0-9_-]{43}',ticket):
        abort(404)
    p=Pay.query.filter_by(ticket=ticket,method='VNPAY').first()
    if not p or not secrets.compare_digest(p.ticket,ticket):
        abort(404)
    if request.method=='POST':
        if not session.get('gateway_csrf') or session['gateway_csrf']!=request.form.get('csrf'):
            abort(403)
        try:
            r,active=locked(p.receipt_id)
            if not active or active.id!=p.id or active.state!='READY' or r.total!=active.amount:
                raise ValueError('Giao dịch đã thay đổi.')
            stock.prepare(r)
            active.started=sandbox.now()
            active.state='PROCESSING'
            link=sandbox.payment_link(active,request.remote_addr)
            checks.schedule(checks.get_locked(active.ref),active.started+timedelta(seconds=90))
            checks.commit()
            return redirect(link,code=303)
        except (SQLAlchemyError,ValueError):
            db.session.rollback()
            return render_template('vnpay_status.html',p=p,problem=True),409
    session.setdefault('gateway_csrf',secrets.token_hex(32))
    track=db.session.get(checks.Check,p.ref) if p.state=='PROCESSING' else None
    anchor=(track.returned_at if track else None) or p.started
    watching=bool(track and track.due_at and anchor and sandbox.now() < anchor+WATCH)
    return render_template('vnpay_status.html',p=p,watching=watching,
                           reported=bool(track and track.return_codes=='00 / 00'))


@gateway.get('/cashier/qr/<int:rid>')
def qr(rid):
    if not current_user.is_authenticated or current_user.user_role!=Role.CASHIER:
        abort(403)
    p=Pay.query.filter_by(receipt_id=rid,state='READY',method='VNPAY').first_or_404()
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        abort(503)
    link=sandbox.config()[2]+'/vnpay/t/'+p.ticket
    out=BytesIO()
    qrcode.make(link,image_factory=qrcode.image.svg.SvgPathImage).save(out)
    out.seek(0)
    return send_file(out,mimetype='image/svg+xml')
