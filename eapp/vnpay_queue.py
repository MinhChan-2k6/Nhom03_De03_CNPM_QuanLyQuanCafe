"""Tra cứu QueryDr trong ứng dụng. Lịch lưu ở cơ sở dữ liệu, không cần Redis hay cron."""
from datetime import timedelta
import logging
from threading import Event, Thread

from sqlalchemy.exc import SQLAlchemyError

from eapp import db, sandbox
from eapp.models import PaymentAttempt as Pay, Receipt, ReceiptStatusEnum as State, VNPayCheck as Check


log = logging.getLogger('eapp.vnpay')
_wake = Event()
GAP = timedelta(seconds=30)
LEASE = timedelta(seconds=90)
MAX_TRIES = 2


def get_locked(ref):
    """Gọi sau khi đã khóa hóa đơn và lần thanh toán, luôn theo cùng thứ tự."""
    row = Check.query.filter_by(ref=ref).populate_existing().with_for_update().first()
    if not row:
        row = Check(ref=ref, attempts=0)
        db.session.add(row)
    return row


def schedule(row, when, number=None):
    row.due_at = when
    row.attempts = 0
    row.query_number = number or None
    row.note = 'Đã lên lịch tra cứu trên máy chủ. Không thu thêm tiền.'


def commit():
    db.session.commit()
    _wake.set()


def manual(p, number=''):
    row = get_locked(p.ref)
    now = sandbox.now()
    if p.checked and p.checked+GAP > now:
        return 'Đã yêu cầu kiểm tra gần đây. Vui lòng đợi 30 giây.'
    if row.due_at and row.due_at <= now + timedelta(seconds=5):
        return 'Đã có yêu cầu kiểm tra đang chờ.'
    if row.transaction_no and number and row.transaction_no != number:
        return 'Mã giao dịch khác với mã VNPay trả về. Hãy kiểm tra lại.'
    schedule(row, now, number)
    commit()
    return 'Máy chủ đang kiểm tra giao dịch. Bạn có thể đóng trang này.'


def record_return(p, data):
    row = get_locked(p.ref)
    if row.returned_at:
        return  # Tải lại Return không tạo thêm lần tra cứu.
    now = sandbox.now()
    number = data.get('vnp_TransactionNo','')
    if number.isascii() and number.isdecimal() and len(number)<=15 and int(number):
        row.transaction_no = number
    codes = [data.get(k,'') for k in ('vnp_ResponseCode','vnp_TransactionStatus')]
    row.return_codes = ' / '.join(c if c.isascii() and c.isdecimal() and len(c)==2 else '?' for c in codes)
    row.returned_at = now
    # Cho IPN thời gian ghi sổ. Return chỉ lưu dấu vết, không chốt hóa đơn.
    when = now + timedelta(seconds=5)
    if p.checked:
        when = max(when, p.checked + GAP)
    schedule(row, when)
    commit()


def details(p):
    if not p or p.state!='PROCESSING':
        return {}
    row = db.session.get(Check,p.ref)
    return dict(ref=p.ref, returned=bool(row and row.returned_at),
                codes=(row.return_codes if row else '') or '',
                number=(row.transaction_no if row else '') or '',
                ipn=(row.ipn_code if row else '') or '',
                error=(row.note if row else '') or '',
                checked=p.checked.strftime('%H:%M:%S · %d/%m/%Y') if p.checked else '',
                scheduled=bool(row and row.due_at))


def _recover():
    # Chỉ tạo lịch cho đơn cũ chưa có bản ghi. Deploy lại không đặt lại giới hạn.
    ids = (db.session.query(Pay.receipt_id,Pay.ref)
           .outerjoin(Check,Check.ref==Pay.ref)
           .filter(Pay.state=='PROCESSING', Pay.method=='VNPAY', Pay.started.isnot(None),
                   Check.ref.is_(None)).order_by(Pay.id.desc()).all())
    db.session.rollback()
    for rid,ref in ids:
        r,p = _lock_pair(rid,ref)
        if _active(r,p) and not db.session.get(Check,ref):
            when = sandbox.now()+timedelta(seconds=5)
            if p.checked:
                when=max(when,p.checked+GAP)
            schedule(get_locked(ref),max(when,p.started+timedelta(seconds=90)))
        db.session.commit()


def _lock_pair(rid,ref):
    r=Receipt.query.filter_by(id=rid).populate_existing().with_for_update().first()
    p=Pay.query.filter_by(ref=ref,receipt_id=rid).populate_existing().with_for_update().first()
    return r,p


def _active(r,p):
    return bool(r and p and r.status==State.PENDING and p.state=='PROCESSING'
                and p.method=='VNPAY' and p.started and p.amount==r.total and r.user_id)


def _claim(rid,ref):
    r,p = _lock_pair(rid,ref)
    row = get_locked(ref)
    now = sandbox.now()
    if not row.due_at or row.due_at>now:
        db.session.rollback()
        return None
    if not _active(r,p) or row.attempts>=MAX_TRIES:
        row.due_at = None
        row.note = 'Đã dừng tra cứu tự động. Kiểm tra IPN trên cổng VNPay.'
        db.session.commit()
        return None
    row.attempts += 1
    row.due_at = now + LEASE  # Có thể lấy lại khi worker bị khởi động lại.
    row.note = 'Đang tra cứu trực tiếp với VNPay…'
    p.checked = now
    job = (p.started,p.terminal,row.transaction_no or row.query_number or '',row.attempts,now)
    db.session.commit()  # Không giữ khóa hoặc kết nối TiDB khi chờ mạng.
    return job


def run_one(rid,ref,apply_result):
    job = _claim(rid,ref)
    if not job:
        return
    started,terminal,number,attempt,checked = job
    retry = False
    try:
        result = sandbox.query(ref,started,terminal,number,alternate=(attempt==2))
        rc = apply_result(result, query=True)
        log.info('VNPay QueryDr ref=%s attempt=%s apply=%s',ref,attempt,rc)
        if rc in ('00','02'):
            return
        retry = rc=='99'
        message = f'QueryDr chưa xác minh được. Mã xử lý tại quán {rc}.'
    except sandbox.RetryQuery as exc:
        message = str(exc)
        retry = True
    except ValueError as exc:
        message = str(exc)
    except SQLAlchemyError as exc:
        message = 'Chưa ghi được kết quả. Kiểm tra nhật ký máy chủ.'
        log.error('VNPay QueryDr DB ref=%s error=%s',ref,type(exc).__name__)
    finally:
        db.session.rollback()
    log.warning('VNPay QueryDr ref=%s attempt=%s %s',ref,attempt,message)
    r,p = _lock_pair(rid,ref)
    row = get_locked(ref)
    # IPN, Return hoặc yêu cầu mới có thể đã đến trong lúc gọi mạng.
    if not _active(r,p) or p.checked!=checked or row.attempts!=attempt:
        db.session.rollback()
        return
    row.due_at = None
    if retry and attempt<MAX_TRIES:
        row.due_at = sandbox.now()+GAP
        message += ' Máy chủ sẽ thử lại một lần sau 30 giây.'
    else:
        message += ' Chưa xác nhận thanh toán. Đối chiếu IPN với VNPay.'
    row.note = message[:500]
    db.session.commit()


def _run(app,apply_result,recover):
    while True:
        _wake.clear()
        wait=30
        try:
            with app.app_context():
                if recover:
                    _recover()
                    recover=False
                head=(db.session.query(Pay.receipt_id,Check.ref,Check.due_at)
                      .join(Check,Check.ref==Pay.ref).filter(Check.due_at.isnot(None))
                      .order_by(Check.due_at,Check.ref).first())
                if head:
                    rid,ref,due=head
                    db.session.rollback()
                    wait=min(wait,max(0,(due-sandbox.now()).total_seconds()))
                    if wait==0:
                        run_one(rid,ref,apply_result)
        except Exception as exc:
            log.error('VNPay worker error=%s',type(exc).__name__)
            wait=10
        _wake.wait(wait)


def start(app,apply_result):
    if app.extensions.get('cafe_checks'):
        return
    with app.app_context():
        # Hoàn tất khôi phục trước khi gunicorn nhận callback cho các giao dịch cũ.
        Check.__table__.create(bind=db.engine, checkfirst=True)
        try:
            _recover()
            retry=False
        except SQLAlchemyError as exc:
            db.session.rollback()
            log.error('VNPay recovery error=%s',type(exc).__name__)
            retry=True
    thread=Thread(target=_run,args=(app,apply_result,retry),name='vnpay-query',daemon=True)
    app.extensions['cafe_checks']=thread
    thread.start()
