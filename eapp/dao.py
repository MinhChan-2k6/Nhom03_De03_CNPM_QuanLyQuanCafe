from datetime import datetime, timezone, timedelta
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import generate_password_hash, check_password_hash
from eapp.models import NguoiDung, TaiKhoan
from eapp import db
from eapp.models import Mon, QuyDinhPhi, YeuCauGoiMon, ChiTietYeuCau
from eapp.menu import PRODUCTS
from eapp.utils import product


def local_time():
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None, microsecond=0)


def catalog(lock_ids=None):
    query = select(Mon).where(Mon.dang_ban == 1).order_by(Mon.ma_mon)
    if lock_ids:
        query = query.where(Mon.ma_mon.in_(lock_ids)).with_for_update()
    rows = db.session.scalars(query).all()
    rate = db.session.scalar(select(QuyDinhPhi.ty_le_bp)
                             .where(QuyDinhPhi.hieu_luc_tu <= local_time())
                             .order_by(QuyDinhPhi.hieu_luc_tu.desc()).limit(1))
    return [product(m.ma_mon, m.ten_mon, m.don_vi, m.don_gia, m.hinh_anh) for m in rows], rate


def seed_menu():
    if db.session.scalar(select(Mon.ma_mon).limit(1)) is not None:
        return False
    for name, unit, price, *_ in PRODUCTS:
        db.session.add(Mon(ten_mon=name, don_vi=unit, don_gia=price))
    db.session.commit()
    return True


def save_request(mode, lines, customer, owner):
    order = YeuCauGoiMon(hinh_thuc=mode, luc_tao=local_time(), ma_khach=customer)
    db.session.add(order)
    db.session.flush()
    number = order.ma_yc
    from eapp.models import XuLyDon
    deadline = order.luc_tao + timedelta(seconds=120) if mode=="TAI_QUAN" else None
    db.session.add(XuLyDon(ma_yc=number,chu_phien=owner,tinh_trang="WAIT",han_duyet=deadline))
    for i, line in enumerate(lines, 1):
        db.session.add(ChiTietYeuCau(ma_yc=number, stt=i, ma_mon=line["id"],
                                     so_luong=line["quantity"]))
    db.session.commit()
    return number


def accounts_by_phone(phone):
    # Hỗ trợ cả hồ sơ cũ lưu số theo dạng +84.
    numbers = (phone, "+84" + phone[1:])
    return db.session.scalars(select(TaiKhoan).join(TaiKhoan.nguoi_dung)
                              .where(NguoiDung.dien_thoai.in_(numbers)).limit(2)).all()


def phone_taken(phone):
    return bool(accounts_by_phone(phone)) or db.session.scalar(
        select(TaiKhoan.ma_tk).where(TaiKhoan.ten_dang_nhap == phone)) is not None


def active_account(account_id):
    account = db.session.get(TaiKhoan, account_id)
    return account if account and account.is_active else None


def authenticate(identifier, password):
    if identifier == "admin":
        # Tài khoản tên admin chỉ được đăng nhập khi vẫn có vai trò quản lý.
        account = db.session.scalar(select(TaiKhoan).where(
            TaiKhoan.ten_dang_nhap == "admin", TaiKhoan.ma_vt == "QL"))
    else:
        matches = accounts_by_phone(identifier)
        if len(matches) != 1:
            return None
        account = matches[0]
    if account and account.is_active and check_password_hash(account.mat_khau_bam, password):
        return account
    return None


def create_admin(password):
    """Tạo quản lý bằng CLI cục bộ, không tự tạo hoặc ghi đè tài khoản."""
    if not 1 <= len(password) <= 128 or not password.strip():
        raise ValueError("Mật khẩu không hợp lệ.")
    existing = db.session.scalar(select(TaiKhoan).where(
        TaiKhoan.ten_dang_nhap == "admin"))
    if existing:
        if (existing.ma_vt == "QL" and existing.is_active
                and check_password_hash(existing.mat_khau_bam, password)):
            return False
        raise ValueError("Tên admin đã tồn tại. Không tự đổi vai trò, mật khẩu hoặc trạng thái.")
    try:
        db.session.add(TaiKhoan(
            nguoi_dung=NguoiDung(ho_ten="Quản lý (admin)"),
            ten_dang_nhap="admin", mat_khau_bam=generate_password_hash(password),
            ma_vt="QL", hoat_dong=1))
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValueError("Không tạo được admin. Kiểm tra trùng tên hoặc vai trò QL.") from exc
    except SQLAlchemyError:
        db.session.rollback()
        raise
    return True


def register_customer(name, phone, password):
    """Lưu hồ sơ và tài khoản trong cùng giao dịch. Trả False nếu trùng số điện thoại."""
    if phone_taken(phone):
        return False
    customer = NguoiDung(ho_ten=name, dien_thoai=phone)
    account = TaiKhoan(nguoi_dung=customer, ten_dang_nhap=phone,
                       mat_khau_bam=generate_password_hash(password),
                       ma_vt="KH", hoat_dong=1)
    try:
        db.session.add(account)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if phone_taken(phone):
            return False
        raise
    except SQLAlchemyError:
        db.session.rollback()
        raise
    return True
