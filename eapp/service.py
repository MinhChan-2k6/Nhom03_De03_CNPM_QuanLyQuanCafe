"""UC_03. Xác nhận món và gửi hóa đơn trong cùng một giao dịch."""
import secrets

import click
from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for
from flask.cli import with_appcontext
from flask_login import current_user
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

from eapp import dao, db, utils
from eapp.menu import SHOP
from eapp.models import XuLyDon
from eapp.models import (NguoiDung, TaiKhoan, YeuCauGoiMon, HoaDon,
                         ChiTietHoaDon, QuyDinhPhi, Mon)

service = Blueprint("service", __name__)


@click.command("seed-phuc-vu")
@with_appcontext
def seed_server():
    """Chỉ dùng cho bản demo cục bộ."""
    phone = "0987654322"
    matches = dao.accounts_by_phone(phone)
    if len(matches) == 1 and matches[0].ma_vt == "PV":
        click.echo("Tài khoản phục vụ đã tồn tại. Giữ nguyên mật khẩu và trạng thái.")
        return
    if dao.phone_taken(phone):
        raise click.ClickException("Số điện thoại đang được sử dụng. Không thay đổi tài khoản cũ.")
    db.session.add(TaiKhoan(nguoi_dung=NguoiDung(ho_ten="Nhân viên phục vụ", dien_thoai=phone),
                            ten_dang_nhap=phone, ma_vt="PV", hoat_dong=1,
                            mat_khau_bam=generate_password_hash("phucvu")))
    db.session.commit()
    click.echo("Đã tạo tài khoản phục vụ 0987654322.")


@service.before_request
def require_server():
    if not current_user.is_authenticated:
        if request.method == "GET":
            return redirect(url_for("login_view"))
        return jsonify(error="Hãy đăng nhập lại."), 401
    if current_user.ma_vt != "PV":
        return jsonify(error="Chỉ dành cho nhân viên phục vụ."), 403


@service.get("/order")
def order():
    session.setdefault("csrf", secrets.token_hex(24))
    queue = db.session.execute(text("""
        SELECT y.ma_yc, y.hinh_thuc, y.luc_tao, n.ho_ten, h.ma_hd, x.tinh_trang, x.han_duyet
        FROM yeu_cau_goi_mon y LEFT JOIN nguoi_dung n ON n.ma_nd=y.ma_khach
        LEFT JOIN hoa_don h ON h.ma_yc=y.ma_yc
        LEFT JOIN xu_ly_don x ON x.ma_yc=y.ma_yc
        WHERE (h.ma_hd IS NULL OR (h.trang_thai='CHO' AND h.luc_gui IS NULL))
        AND (x.ma_yc IS NULL
        OR (x.tinh_trang='WAIT' AND (x.han_duyet IS NULL OR x.han_duyet>:now)))
        ORDER BY (x.han_duyet IS NOT NULL AND h.ma_hd IS NULL) DESC, h.ma_hd IS NOT NULL, y.luc_tao, y.ma_yc
    """), {"now":dao.local_time()}).mappings().all()
    key = request.args.get("yc", type=int)
    chosen = next((r for r in queue if r.ma_yc == key), queue[0] if queue else None)
    menu, rate = dao.catalog()
    lines = []
    if chosen:
        if chosen.ma_hd:
            rate = db.session.scalar(text("SELECT ty_le_bp FROM v_hoa_don WHERE ma_hd=:id"),
                                     {"id": chosen.ma_hd})
            sql = """SELECT c.ma_mon,c.ten_mon,c.don_vi,c.don_gia,c.so_luong,m.hinh_anh FROM ct_hoa_don c
                     JOIN mon m ON m.ma_mon=c.ma_mon WHERE ma_hd=:id ORDER BY stt"""
        else:
            sql = """SELECT ma_mon,ten_mon,don_vi,don_gia,so_luong,hinh_anh FROM ct_yeu_cau
                     JOIN mon USING(ma_mon) WHERE ma_yc=:id ORDER BY stt"""
        for mid, name, unit, price, qty, image_file in db.session.execute(
                text(sql), {"id": chosen.ma_hd or chosen.ma_yc}):
            lines.append(dict(utils.product(mid, name, unit, price, image_file), quantity=qty))
    return render_template("order.html", shop=SHOP, queue=queue, chosen=chosen,
                           menu=menu, lines=lines, rate=rate, now=dao.local_time())


def valid_rows(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
        return False
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            return False
        key, qty = row.get("id"), row.get("quantity")
        if type(key) is not int or not 0 < key < 2**63 or key in seen:
            return False
        if type(qty) is not int or not 0 < qty < 2**31:
            return False
        seen.add(key)
    return True


def deliver(number):
    # v_cho chỉ hiển thị hóa đơn CHO đã có luc_gui.
    try:
        bill = db.session.get(HoaDon, number, with_for_update=True)
        if not bill or bill.trang_thai != "CHO":
            return jsonify(error="Hóa đơn đã được xử lý."), 409
        flow = db.session.get(XuLyDon,bill.ma_yc,with_for_update=True)
        if flow and flow.tinh_trang!="WAIT":
            return jsonify(error="Đơn đã chuyển khỏi hàng chờ phục vụ."),409
        if flow:
            flow.tinh_trang="DESK"
        if not bill.luc_gui:
            bill.luc_gui = max(dao.local_time(), bill.luc_lap)
            db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(error=f"Hóa đơn #{number} đã lưu. Tải lại để kiểm tra và gửi lại nếu cần.",
                       saved=number), 503
    return jsonify(id=number)


@service.post("/api/service/invoices/<int:number>/send")
def resend(number):
    return deliver(number)


@service.post("/api/service/requests/<int:key>/invoice")
def issue(key):
    body = request.get_json()
    rows = body.get("items")
    if not valid_rows(rows):
        return jsonify(error="Chọn 1–10 món khác nhau, mỗi món có số lượng nguyên dương."), 400
    # Khóa yêu cầu trước khi kiểm tra trùng và giữ giá tới khi ghi xong.
    if not db.session.get(YeuCauGoiMon, key, with_for_update=True):
        return jsonify(error="Không tìm thấy yêu cầu."), 404
    flow = db.session.get(XuLyDon,key,with_for_update=True)
    if flow and (flow.tinh_trang!="WAIT" or (flow.han_duyet and dao.local_time()>=flow.han_duyet)):
        return jsonify(error="Đơn đã hết thời gian duyệt hoặc đã được xử lý. Hãy tải lại."),409
    existing = db.session.scalar(select(HoaDon).where(HoaDon.ma_yc == key).with_for_update())
    if existing:
        return jsonify(error=f"Đã có hóa đơn #{existing.ma_hd}. Hãy tải lại danh sách."), 409
    now = dao.local_time().replace(microsecond=0)
    rule = db.session.scalar(select(QuyDinhPhi).where(QuyDinhPhi.hieu_luc_tu <= now)
                             .order_by(QuyDinhPhi.hieu_luc_tu.desc()).limit(1).with_for_update(read=True))
    quantities = {str(r["id"]): r["quantity"] for r in rows}
    products = db.session.scalars(select(Mon).where(Mon.dang_ban == 1,
        Mon.ma_mon.in_([r["id"] for r in rows])).with_for_update(read=True))
    items = [utils.product(m.ma_mon, m.ten_mon, m.don_vi, m.don_gia, m.hinh_anh) for m in products]
    if not rule or len(items) != len(rows):
        return jsonify(error="Có món đã ngừng bán hoặc thiếu quy định phí. Hãy tải lại."), 409
    summary = utils.summary(items, quantities, rule.ty_le_bp)
    if (body.get("total") != summary["total"] or body.get("rate") != rule.ty_le_bp
            or any(a.get(k) != b[k] for a,b in zip(rows,summary["items"]) for k in ("name","unit","price"))):
        return jsonify(error="Tên món, đơn vị, giá hoặc phí đã thay đổi. Hãy tải lại và kiểm tra trước khi lập hóa đơn."), 409
    bill = HoaDon(ma_yc=key, nguoi_lap=current_user.ma_nd, ma_qd=rule.ma_qd, luc_lap=now)
    db.session.add(bill)
    db.session.flush()
    number = bill.ma_hd
    for i, item in enumerate(summary["items"], 1):
        db.session.add(ChiTietHoaDon(ma_hd=number, stt=i, ma_mon=item["id"],
            ten_mon=item["name"], don_vi=item["unit"], don_gia=item["price"],
            so_luong=item["quantity"]))
    if flow and flow.han_duyet:
        if dao.local_time()>=flow.han_duyet:
            db.session.rollback()
            return jsonify(error="Hết 2 phút duyệt đơn. Vui lòng tải lại."),409
        if db.session.scalar(text("SELECT 1 FROM ton_kho_ngay WHERE ngay=:d LIMIT 1 FOR UPDATE"),
                             {"d":now.date()}):
            db.session.rollback()
            return jsonify(error="Kho hôm nay đã chốt. Không thể xác nhận đơn."),409
    # Trigger chỉ cho gửi sau khi đã lưu đủ các dòng hóa đơn.
    db.session.flush()
    bill.luc_gui=max(bill.luc_lap,dao.local_time())
    if flow:
        flow.tinh_trang="DESK"
    db.session.commit()
    return jsonify(id=number)
