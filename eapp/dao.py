from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from eapp import db
from eapp.models import Mon, QuyDinhPhi, YeuCauGoiMon, ChiTietYeuCau
from eapp.menu import PRODUCTS
from eapp.utils import product


def local_time():
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None)


def catalog(lock_ids=None):
    query = select(Mon).where(Mon.dang_ban == 1).order_by(Mon.ma_mon)
    if lock_ids:
        query = query.where(Mon.ma_mon.in_(lock_ids)).with_for_update()
    rows = db.session.scalars(query).all()
    rate = db.session.scalar(select(QuyDinhPhi.ty_le_bp)
                             .where(QuyDinhPhi.hieu_luc_tu <= local_time())
                             .order_by(QuyDinhPhi.hieu_luc_tu.desc()).limit(1))
    return [product(m.ma_mon, m.ten_mon, m.don_vi, m.don_gia) for m in rows], rate


def seed_menu():
    if db.session.scalar(select(Mon.ma_mon).limit(1)) is not None:
        return False
    for name, unit, price, *_ in PRODUCTS:
        db.session.add(Mon(ten_mon=name, don_vi=unit, don_gia=price))
    db.session.commit()
    return True


def save_request(mode, lines, customer=None):
    order = YeuCauGoiMon(hinh_thuc=mode, luc_tao=local_time(), ma_khach=customer)
    db.session.add(order)
    db.session.flush()
    number = order.ma_yc
    for i, line in enumerate(lines, 1):
        db.session.add(ChiTietYeuCau(ma_yc=number, stt=i, ma_mon=line["id"],
                                     so_luong=line["quantity"]))
    db.session.commit()
    return number
