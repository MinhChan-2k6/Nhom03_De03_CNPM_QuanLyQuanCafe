"""UC_04–08. Hóa đơn và xuất kho dùng chung một giao dịch MySQL."""
import secrets
import click
from flask import (Blueprint, flash, redirect, render_template, request, session,
                   url_for)
from flask.cli import with_appcontext
from flask_login import current_user
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

from eapp import dao, db, utils
from eapp.menu import SHOP, PRODUCTS
from eapp.models import NguoiDung, TaiKhoan, Mon

cashier = Blueprint("cashier", __name__)
STATES = {"CHO": "Chờ thanh toán", "DA_THU": "Đã thanh toán", "DA_HUY": "Đã hủy"}


@click.command("seed-thu-ngan")
@with_appcontext
def seed_cashier():
    """Tạo tài khoản demo cục bộ, không đổi quyền tài khoản cũ."""
    phone = "0987654323"
    matches = dao.accounts_by_phone(phone)
    if len(matches) == 1 and matches[0].ma_vt == "TN":
        click.echo("Tài khoản thu ngân đã có. Giữ nguyên mật khẩu và trạng thái.")
        return
    if dao.phone_taken(phone):
        raise click.ClickException("Số này đang được sử dụng. Không thay đổi tài khoản cũ.")
    db.session.add(TaiKhoan(nguoi_dung=NguoiDung(ho_ten="Nhân viên thu ngân", dien_thoai=phone),
                            ten_dang_nhap=phone, ma_vt="TN", hoat_dong=1,
                            mat_khau_bam=generate_password_hash("thungan")))
    db.session.commit()
    click.echo("Đã tạo tài khoản thu ngân 0987654323.")


def sql(statement, **params):
    return db.session.execute(text(statement), params)


@click.command("seed-kho-mau")
@with_appcontext
def seed_stock():
    """Chỉ dùng cho kho trống với thực đơn mẫu. Đơn vị lưu bằng 1/1000."""
    if sql("SELECT 1 FROM nguyen_lieu LIMIT 1").first():
        click.echo("Kho đã có dữ liệu. Không thêm hoặc thay đổi nguyên liệu.")
        return
    menu = sql("SELECT ma_mon,ten_mon,don_vi FROM mon ORDER BY ma_mon").all()
    empty = not menu
    if empty:
        # Cùng giao dịch với phiếu nhập, tránh tạo thực đơn dở dang khi lỗi.
        for name, unit, price, *_ in PRODUCTS:
            db.session.add(Mon(ten_mon=name, don_vi=unit, don_gia=price, dang_ban=1))
        db.session.flush()
        menu = sql("SELECT ma_mon,ten_mon,don_vi FROM mon ORDER BY ma_mon").all()
    recipes = {
        "Cà phê sữa đá": {"Cà phê bột": 20, "Sữa đặc": 30},
        "Cà phê đen đá": {"Cà phê bột": 20},
        "Bạc xỉu": {"Cà phê bột": 10, "Sữa đặc": 25, "Sữa tươi": 100},
        "Matcha latte": {"Bột matcha": 5, "Sữa tươi": 150},
        "Trà đào cam sả": {"Trà": 5, "Đào": 40, "Cam": 30, "Sả": 5},
        "Trà vải bạc hà": {"Trà": 5, "Vải": 40, "Bạc hà": 3},
        "Bánh sừng bò": {"Bánh sừng bò": 1000},
        "Tiramisu": {"Tiramisu": 1000},
        "Bánh chuối óc chó": {"Bánh chuối óc chó": 1000}
    }
    units = {"Sữa tươi": "lít", "Bánh sừng bò": "cái", "Tiramisu": "phần",
             "Bánh chuối óc chó": "lát"}
    manager = sql("INSERT INTO nguoi_dung(ho_ten) VALUES ('Quản lý kho mẫu')").lastrowid
    ticket = sql("INSERT INTO phieu_nhap(nguoi_lap,ngay_nhap) VALUES (:m,:d)",
                 m=manager, d=dao.local_time().date()).lastrowid
    ingredients = {}
    def match_key(name):
        return " ".join(utils.normalized(name).split()).replace("ca phe", "cafe")

    known = {match_key(name): recipe for name, recipe in recipes.items()}
    custom = []
    for mid, name, sale_unit in menu:
        recipe = known.get(match_key(name))
        if recipe is None:
            # Chỉ để demo: một phần thành phẩm cho mỗi đơn vị bán.
            label = f"Mẫu #{mid} · {name}"[:160]
            units[label] = "phần"
            recipe = {label: 1000}
            custom.append(f"#{mid} {name} ({sale_unit})")
        for material, quantity in recipe.items():
            if material not in ingredients:
                unit = units.get(material, "kg")
                nid = sql("INSERT INTO nguyen_lieu(ten_nl,don_vi) VALUES (:n,:u)",
                          n=material, u=unit).lastrowid
                ingredients[material] = nid
                sql("""INSERT INTO ct_phieu_nhap(ma_pn,stt,ma_nl,luong_nhap)
                       VALUES (:t,:i,:n,:q)""", t=ticket, i=len(ingredients), n=nid,
                    q=10000 if unit in ("kg", "lít") else 50000)
            sql("INSERT INTO dinh_muc(ma_mon,ma_nl,luong_mot_phan) VALUES (:m,:n,:q)",
                m=mid, n=ingredients[material], q=quantity)
    db.session.commit()
    if empty:
        click.echo(f"Thực đơn trống, đã thêm {len(menu)} món mẫu.")
    click.echo(f"Đã tạo định mức cho {len(menu)} món và một phiếu nhập kho mẫu.")
    if custom:
        click.echo("Món ngoài mẫu dùng 1 phần thành phẩm cho mỗi đơn vị bán:")
        for item in custom:
            click.echo("  " + item)


@cashier.before_request
def guard():
    if not current_user.is_authenticated:
        return redirect(url_for("login_view"))
    if current_user.ma_vt != "TN":
        return "Chỉ nhân viên thu ngân được truy cập.", 403
    if request.method == "POST":
        token = session.get("csrf")
        if not token or not secrets.compare_digest(token.encode(), request.form.get("csrf","").encode()):
            return "Phiên đã hết hạn. Vui lòng tải lại trang thu ngân.", 403


@cashier.app_template_filter("vnd")
def vnd(value):
    return f"{int(value):,}".replace(",", ".") + " ₫"


@cashier.get("/cashier")
def desk():
    session.setdefault("csrf", secrets.token_hex(24))
    state = request.args.get("state", "CHO")
    if state not in STATES:
        state = "CHO"
    order = "h.luc_gui, h.ma_hd" if state == "CHO" else "h.luc_xu_ly DESC, h.ma_hd DESC"
    bills = sql("""
        SELECT h.*, x.ma_gd, x.tham_chieu,
               CASE WHEN x.tinh_trang='WAIT' AND h.luc_gui IS NOT NULL THEN 'DESK'
                    WHEN x.tinh_trang='READY' AND h.luc_gui IS NULL THEN 'DESK'
                    ELSE x.tinh_trang END AS phase, y.hinh_thuc, n.ho_ten, p.ho_ten AS phuc_vu, t.ho_ten AS thu_ngan
        FROM v_hoa_don h JOIN yeu_cau_goi_mon y USING(ma_yc)
        LEFT JOIN xu_ly_don x ON x.ma_yc=h.ma_yc
        LEFT JOIN nguoi_dung n ON n.ma_nd=y.ma_khach
        JOIN nguoi_dung p ON p.ma_nd=h.nguoi_lap
        LEFT JOIN nguoi_dung t ON t.ma_nd=h.nguoi_xu_ly
        WHERE h.trang_thai=:s AND (h.luc_gui IS NOT NULL
             OR (h.trang_thai='CHO' AND x.tinh_trang IN ('READY','PAYING'))) ORDER BY """ + order, s=state).mappings().all()
    key = request.args.get("id", type=int)
    bill = next((b for b in bills if b.ma_hd == key), None) if "id" in request.args else (bills[0] if bills else None)
    if "id" in request.args and not bill:
        flash("Không tìm thấy hóa đơn trong danh sách này. Hãy kiểm tra lại.", "error")
    lines = []
    if bill:
        for row in sql("SELECT c.*,m.hinh_anh FROM ct_hoa_don c JOIN mon m ON m.ma_mon=c.ma_mon WHERE ma_hd=:id ORDER BY stt",id=bill.ma_hd).mappings():
            product = utils.product(row.ma_mon,row.ten_mon,row.don_vi,row.don_gia,row.hinh_anh)
            lines.append(dict(row, image=product["image"]))
    return render_template("cashier.html", shop=SHOP, states=STATES, state=state,
                           bills=bills, bill=bill, lines=lines)


@cashier.post("/cashier/<int:number>/<action>")
def process(number, action):
    if action not in ("pay","cancel","open","check") or number >= 2**63:
        return "Thao tác không hợp lệ.", 400
    if action=="check":
        from eapp.vnpay import reconcile
        from eapp.models import XuLyDon
        key=sql("SELECT ma_yc FROM hoa_don WHERE ma_hd=:n AND trang_thai='CHO'",n=number).scalar()
        flow=db.session.get(XuLyDon,key) if key else None
        if flow and flow.tinh_trang=="PAYING":
            result=reconcile(flow)
            if result["status"]=="PAYING":
                flash("Chưa có xác nhận VNPay · "+result["code"]+". Không thu thêm tiền.", "error")
        return redirect(url_for("cashier.desk", id=number), code=303)
    target = "DA_THU" if action == "pay" else "DA_HUY"
    try:
        key=sql("SELECT ma_yc FROM hoa_don WHERE ma_hd=:n",n=number).scalar()
        if not key:
            raise ValueError("Không tìm thấy hóa đơn.")
        # Khóa theo cùng thứ tự với API tạo giao dịch và IPN.
        flow=sql("SELECT tinh_trang,ma_gd FROM xu_ly_don WHERE ma_yc=:k FOR UPDATE",k=key).first()
        bill=sql("SELECT trang_thai,luc_gui,luc_lap FROM hoa_don WHERE ma_hd=:n FOR UPDATE",n=number).first()
        if not bill or bill.trang_thai!="CHO":
            raise ValueError("Hóa đơn đã được xử lý.")
        phase=flow.tinh_trang if flow else None
        legacy=not bill.luc_gui and phase=="READY"
        if not bill.luc_gui and not legacy:
            raise ValueError("Hóa đơn chưa được gửi hoặc đang giao dịch.")
        total=sql("SELECT tong_thanh_toan FROM v_hoa_don WHERE ma_hd=:n",n=number).scalar()
        if total is None or request.form.get("total",type=int)!=total:
            raise ValueError("Vui lòng kiểm tra lại tổng tiền.")
        sent=bill.luc_gui or max(bill.luc_lap,dao.local_time())
        if legacy:
            phase="DESK"
            sql("UPDATE hoa_don SET luc_gui=:d WHERE ma_hd=:n",d=sent,n=number)
        if phase=="WAIT" and bill.luc_gui:  # Đơn online từ bản cũ
            phase="DESK"
        if action=="open":
            if phase!="DESK" or flow.ma_gd:
                raise ValueError("Hóa đơn không còn chờ mở thanh toán.")
            if sql("SELECT 1 FROM ton_kho_ngay WHERE ngay=:d LIMIT 1 FOR UPDATE",d=dao.local_time().date()).first():
                raise ValueError("Kho hôm nay đã chốt.")
            sql("UPDATE xu_ly_don SET tinh_trang='READY' WHERE ma_yc=:k",k=key)
            db.session.commit()
            flash(f"Đã mở thanh toán VNPay cho hóa đơn #{number}.", "success")
            return redirect(url_for("cashier.desk", id=number), code=303)
        if action=="cancel":
            if phase not in (None,"WAIT","DESK","READY") or (flow and flow.ma_gd):
                raise ValueError("Không thể hủy giao dịch đang xử lý hoặc đã trả tiền.")
            if flow:
                sql("UPDATE xu_ly_don SET tinh_trang='CANCEL',da_huy_boi=:u WHERE ma_yc=:k",u=current_user.ma_nd,k=key)
        elif phase is not None and not (phase=="PAID" and flow.ma_gd):
            raise ValueError("VNPay chưa xác nhận thanh toán.")
        # Trigger thu_tien và xuat_kho cùng chạy trong giao dịch này.
        sql("""UPDATE hoa_don SET trang_thai=:s, nguoi_xu_ly=:u, luc_xu_ly=:d
               WHERE ma_hd=:n AND trang_thai='CHO'""", s=target, u=current_user.ma_nd,
            d=max(dao.local_time(),sent), n=number)
        if action == "pay":
            shortage = sql("""SELECT n.ten_nl FROM ct_xuat x JOIN nguyen_lieu n USING(ma_nl)
                              WHERE x.ma_hd=:n AND n.ton_hien_tai<0 FOR UPDATE""",n=number).scalars().all()
            if shortage:
                raise ValueError("Không đủ nguyên liệu: " + ", ".join(shortage) + ". Hóa đơn vẫn chờ thanh toán.")
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    except SQLAlchemyError as exc:
        db.session.rollback()
        msg = "Chưa xác nhận được kết quả. Kiểm tra trạng thái hóa đơn trước khi thử lại."
        if "chưa có định mức" in str(exc).lower():
            msg = "Món chưa có định mức nguyên liệu. Hãy bổ sung định mức trước khi thanh toán."
        elif "chốt kho" in str(exc).lower():
            msg = "Ngày xuất đã chốt kho. Vui lòng liên hệ quản lý."
        flash(msg, "error")
    else:
        flash(f"Hóa đơn #{number} · {STATES[target]}.", "success")
        return redirect(url_for("cashier.desk", state=target, id=number), code=303)
    return redirect(url_for("cashier.desk", id=number), code=303)
