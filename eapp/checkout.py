"""Quầy thu ngân, đối soát và cổng thanh toán cho khách."""
from datetime import date, datetime, timedelta
from io import BytesIO
import re
from collections import OrderedDict
from threading import Lock
import secrets

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect, render_template,
                   request, send_file, session)
from flask_login import current_user
from sqlalchemy import inspect, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import CreateTable

from eapp import dao, db, sandbox, stock
from eapp.models import PaymentAttempt as Pay, Receipt, ReceiptStatusEnum as State, UserRoleEnum as Role

gateway = Blueprint('gateway', __name__)
ACTIVE = ('READY','PROCESSING')


# Chỉ dùng làm gợi ý cho quầy. Không dùng bộ nhớ tạm làm căn cứ ghi nhận tiền.
_hints = OrderedDict()
_hint_lock = Lock()


def hints(ref, **changes):
    with _hint_lock:
        info = dict(_hints.get(ref, {}))
        if changes:
            info.update(changes)
            _hints[ref] = info
            _hints.move_to_end(ref)
            if len(_hints) > 256:
                _hints.popitem(last=False)
        return info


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
            # Trang quầy có thể đã mở trước lúc nhận Return URL.
            number = number or hints(p.ref).get('number','')
            message = reconcile(p,number)
            if message=='PAID':
                return redirect(f'/receipts/{rid}')
            flash(message,'warning')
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
        return jsonify(queue=info,paid=paid)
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
                           diagnostic=hints(current.ref) if current else {},
                           p=current, origin=origin, config_error=error)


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
    db.session.commit()
    return '00'


def reconcile(p, transaction_no=''):
    if p.checked and sandbox.now()-p.checked < timedelta(seconds=30):
        return 'Chờ 30 giây giữa hai lần tra cứu. Không thu thêm tiền.'
    ref,started,code=p.ref,p.started,p.terminal
    p.checked=sandbox.now()
    db.session.commit()  # nhả khóa trước khi gọi API
    try:
        result=sandbox.query(ref,started,code,transaction_no)
        rc=apply_result(result,query=True)
        error=f'Chưa xác minh được giao dịch ({rc}).'
    except ValueError as exc:
        error=str(exc)
    finally:
        db.session.rollback()
    # IPN có thể đã tới trong khi chờ mạng, kể cả khi QueryDr trả mã 99.
    final=Pay.query.filter_by(ref=ref).first()
    if final and final.state=='PAID':
        return 'PAID'
    if final and final.state=='FAILED':
        return 'VNPay xác nhận giao dịch thất bại. Có thể chọn lại phương thức.'
    hints(ref,error=error)
    current_app.logger.warning('VNPay QueryDr ref=%s %s',ref,error)
    return 'Chưa thể xác nhận thanh toán. Xem chi tiết bên dưới và không thu thêm tiền.'


# URL đã đăng ký cho merchant hiện tại. Hai URL cùng xác minh trực tiếp,
# không chuyển hướng và không dùng dữ liệu từ trang Return để ghi nhận tiền.
@gateway.get('/api/v1/payments/vnpay/ipn')
@gateway.get('/vnpay/ipn')
def ipn():
    data=None
    try:
        data=sandbox.verified(request.args)
        rc=apply_result(data) if data else '97'
    except (ValueError,SQLAlchemyError):
        db.session.rollback()
        rc='99'
    if data and re.fullmatch('QC[a-f0-9]{24}',data.get('vnp_TxnRef','')):
        hints(data['vnp_TxnRef'],ipn=rc)
    current_app.logger.log(20 if rc in ('00','02') else 30,'VNPay IPN RspCode=%s',rc)
    messages={'00':'Confirm Success','01':'Order not found','02':'Order already confirmed',
              '04':'Invalid amount','97':'Invalid signature','99':'Retry later'}
    return jsonify(RspCode=rc,Message=messages[rc])


@gateway.get('/vnpay/return')
def returned():
    # Không ghi nhận thanh toán chỉ từ chuyển hướng của trình duyệt.
    ticket=None
    try:
        data=sandbox.verified(request.args)
        if not data:
            abort(400)
        p=Pay.query.filter_by(ref=data.get('vnp_TxnRef'),method='VNPAY').first()
        if not p or not p.ticket or data.get('vnp_Amount')!=str(p.amount*100) or data.get('vnp_TmnCode')!=p.terminal:
            abort(400)
        ticket=p.ticket
        if p.state=='PROCESSING':
            number=data.get('vnp_TransactionNo','')
            if not re.fullmatch('[0-9]{1,15}',number) or not int(number):
                number=''
            hints(p.ref,number=number,returned=True)
            r,active=locked(p.receipt_id)
            if active and active.ref==p.ref:
                reconcile(active,number)
    except (ValueError,SQLAlchemyError):
        db.session.rollback()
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
            db.session.commit()
            return redirect(link,code=303)
        except (SQLAlchemyError,ValueError):
            db.session.rollback()
            return render_template('vnpay_status.html',p=p,problem=True),409
    session.setdefault('gateway_csrf',secrets.token_hex(32))
    return render_template('vnpay_status.html',p=p)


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
