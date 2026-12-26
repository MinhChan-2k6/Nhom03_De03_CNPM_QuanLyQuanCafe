"""Quản lý quán: UC_09–13 và phân quyền."""
import calendar
from datetime import date
from decimal import Decimal
import re
import secrets

import click
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for
from flask.cli import with_appcontext
from flask_login import current_user
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

from eapp import dao, db, utils
from eapp.dish_images import save_image, discard_image
from eapp.menu import SHOP
from eapp.models import TaiKhoan, NguoiDung

manager = Blueprint("manager", __name__)
TABS = dict(home="Tổng quan", stock="Kho nguyên liệu", receive="Nhập hàng",
            close="Chốt kho", reports="Báo cáo", menu="Danh mục món",
            rules="Quy định", users="Tài khoản")
ACCOUNT_GROUPS = {"KH":"Khách hàng", "PV":"Nhân viên phục vụ",
                  "TN":"Nhân viên thu ngân", "QL":"Quản lý"}


def run(query, **args):
    return db.session.execute(text(query), args)


def rows(query, **args):
    return run(query, **args).mappings().all()


def new_account(name, phone, password, role):
    if dao.phone_taken(phone):
        raise ValueError("Số điện thoại đã có tài khoản. Không thay đổi quyền hoặc mật khẩu.")
    db.session.add(TaiKhoan(nguoi_dung=NguoiDung(ho_ten=name, dien_thoai=phone),
                            ten_dang_nhap=phone, ma_vt=role, hoat_dong=1,
                            mat_khau_bam=generate_password_hash(password)))


@click.command("seed-quan-ly")
@with_appcontext
def seed_manager():
    """Tài khoản minh họa cho máy cục bộ."""
    phone = "0987654324"
    found = dao.accounts_by_phone(phone)
    if len(found) == 1 and found[0].ma_vt == "QL":
        click.echo("Đã có tài khoản quản lý. Giữ nguyên mật khẩu và trạng thái.")
        return
    try:
        new_account("Quản lý", phone, "quanly", "QL")
        db.session.commit()
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Đã tạo tài khoản quản lý 0987654324.")


@manager.before_request
def authorize():
    if not current_user.is_authenticated:
        if request.method == "GET":
            return redirect(url_for("login_view"))
        return jsonify(error="Phiên đã hết hạn. Vui lòng đăng nhập lại."), 401
    if current_user.ma_vt != "QL":
        return jsonify(error="Chỉ dành cho quản lý."), 403
    if request.method == "POST":
        token = session.get("csrf")
        if not token or not secrets.compare_digest(token.encode(),request.form.get("csrf","").encode()):
            return jsonify(error="Phiên không hợp lệ. Vui lòng tải lại trang."), 403


@manager.app_template_filter("qty")
def qty(value, scale=1000):
    return format(Decimal(value)/scale, "f").rstrip("0").rstrip(".") if value % scale else str(int(value//scale))


def day_value(raw):
    try:
        d = date.fromisoformat(raw)
        if d.year < 1000 or d > dao.local_time().date() or d.isoformat() != raw:
            raise ValueError
        return d
    except (ValueError,TypeError):
        raise ValueError("Chọn ngày hợp lệ, không sau hôm nay.") from None


def amount(raw, places, label, positive=False):
    pattern = r"[0-9]{1,18}" + (rf"([.,][0-9]{{1,{places}}})?" if places else "")
    if not re.fullmatch(pattern, raw):
        raise ValueError(f"{label} không hợp lệ.")
    n = int(Decimal(raw.replace(",", ".")) * (10**places))
    if n < int(positive) or n >= 2**63:
        raise ValueError(f"{label} nằm ngoài phạm vi cho phép.")
    return n


def rule():
    return run("""SELECT * FROM quy_dinh_phi WHERE hieu_luc_tu<=:now
                  ORDER BY hieu_luc_tu DESC LIMIT 1""",now=dao.local_time()).mappings().first()


def report(ctx, today):
    mode = request.args.get("mode","month")
    period = request.args.get("period", str(today) if mode=="day" else str(today)[:7])
    if mode not in ("day","month","top"):
        raise ValueError("Chọn loại báo cáo.")
    d = day_value(period if mode=="day" else period+"-01")
    if ctx["tab"] == "home":
        mode, d = "month", today
    start = d.replace(day=1)
    end = d.replace(day=calendar.monthrange(d.year,d.month)[1])
    days = rows("""SELECT ngay,doanh_thu FROM v_doanh_thu_ngay
                   WHERE ngay BETWEEN :a AND :b ORDER BY ngay""",a=start,b=end)
    daily = {r.ngay.day:int(r.doanh_thu) for r in days}
    # Chọn tên đã lưu ở lần bán gần nhất, nhóm theo mã món kể cả khi đổi tên.
    sales = rows("""WITH sold AS (
          SELECT c.ma_mon,c.ten_mon,c.so_luong,
          ROW_NUMBER() OVER(PARTITION BY c.ma_mon ORDER BY h.luc_xu_ly DESC,h.ma_hd DESC) pos
          FROM hoa_don h JOIN ct_hoa_don c USING(ma_hd)
          WHERE h.trang_thai='DA_THU' AND DATE(h.luc_xu_ly) BETWEEN :a AND :b)
          SELECT ma_mon,MAX(CASE WHEN pos=1 THEN ten_mon END) name,SUM(so_luong) n
          FROM sold GROUP BY ma_mon ORDER BY n DESC,ma_mon""",a=start,b=end)
    count = sum(int(r.n) for r in sales)
    top = [dict(name=r.name,n=int(r.n),share=round(100*int(r.n)/count,2)) for r in sales]
    invoices = rows("""SELECT ma_hd,luc_xu_ly,tong_thanh_toan FROM v_hoa_don
                     WHERE trang_thai='DA_THU' AND DATE(luc_xu_ly)=:d ORDER BY luc_xu_ly DESC""",d=d)
    ctx.update(mode=mode,period=period,month=start.strftime("%m/%Y"),days=days,
               daily=[daily.get(i,0) for i in range(1,end.day+1)],top=top,
               revenue=sum(daily.values()),day_total=daily.get(d.day,0),invoices=invoices)


def balances(day, lock=False):
    if lock:
        run("SELECT ma_nl FROM nguyen_lieu ORDER BY ma_nl FOR UPDATE").all()
    data = rows("""WITH prev_day AS (
        SELECT ma_nl,MAX(ngay) prev FROM ton_kho_ngay WHERE ngay<:day GROUP BY ma_nl),
        movements AS (
        SELECT v.ma_nl, SUM(IF(ngay=:day,nhap,0)) incoming,
            SUM(IF(ngay=:day,xuat,0)) outgoing,
            SUM(IF(ngay<:day AND (prev IS NULL OR ngay>prev),nhap-xuat,0)) delta,
            SUM(IF(ngay>:day,nhap-xuat,0)) later
        FROM v_bien_dong v LEFT JOIN prev_day USING(ma_nl) GROUP BY v.ma_nl)
        SELECT n.ma_nl,n.ten_nl,n.don_vi,n.ton_hien_tai-COALESCE(m.later,0) ton_hien_tai,
          COALESCE(m.incoming,0) incoming,COALESCE(m.outgoing,0) outgoing,
          COALESCE(t.ton_cuoi,0)+COALESCE(m.delta,0) opening
        FROM nguyen_lieu n LEFT JOIN movements m USING(ma_nl)
        LEFT JOIN prev_day p USING(ma_nl) LEFT JOIN ton_kho_ngay t
        ON t.ma_nl=n.ma_nl AND t.ngay=p.prev ORDER BY n.ten_nl,n.ma_nl""",day=day)
    result = []
    for r in data:
        closing = r.opening + r.incoming - r.outgoing
        reason = ""
        if closing != r.ton_hien_tai:
            reason = "Chênh lệch tồn kho"
        result.append(dict(r,closing=closing,reason=reason))
    return result


@manager.get("/dashboard")
def dashboard():
    session.setdefault("csrf",secrets.token_hex(24))
    today = dao.local_time().date()
    tab = request.args.get("tab","home")
    if tab not in TABS:
        tab = "home"
    stock = rows("SELECT * FROM nguyen_lieu ORDER BY ten_nl")
    low = [r for r in stock if r.ton_hien_tai < 5000]
    ctx = dict(shop=SHOP,tab=tab,tabs=TABS,today=today,stock=stock,low=low,rule=rule())
    try:
        if tab in ("home","reports"):
            report(ctx,today)
        if tab=="receive":
            tickets = rows("""SELECT p.*,n.ho_ten FROM phieu_nhap p JOIN nguoi_dung n
                              ON n.ma_nd=p.nguoi_lap ORDER BY ma_pn DESC""")
            key = request.args.get("ticket",tickets[0].ma_pn if tickets else 0,type=int)
            ctx.update(tickets=tickets,key=key,lines=rows("""SELECT c.*,n.ten_nl,n.don_vi
              FROM ct_phieu_nhap c JOIN nguyen_lieu n USING(ma_nl) WHERE c.ma_pn=:k ORDER BY stt""",k=key))
        if tab=="close":
            day=day_value(request.args.get("day",str(today)))
            saved=rows("""SELECT t.*,n.ten_nl,n.don_vi,t.ton_dau opening,t.tong_nhap incoming,
                         t.tong_xuat outgoing,t.ton_cuoi closing FROM ton_kho_ngay t
                         JOIN nguyen_lieu n USING(ma_nl) WHERE ngay=:d ORDER BY ten_nl""",d=day)
            data=saved or balances(day)
            ctx.update(day=day,saved=bool(saved),balances=data,
                       can_close=bool(data) and not saved and not any(r["reason"] for r in data))
        if tab=="menu":
            dishes = rows("SELECT * FROM mon ORDER BY dang_ban DESC,ma_mon")
            ctx.update(dishes=dishes,pictures={m.ma_mon:utils.product(m.ma_mon,m.ten_mon,m.don_vi,m.don_gia,m.hinh_anh)["image"] for m in dishes})
            edit=request.args.get("edit",type=int)
            if edit:
                item=next((m for m in dishes if m.ma_mon==edit),None)
                if not item:
                    raise ValueError("Không tìm thấy món.")
                ctx.update(item=item,recipe=rows("SELECT * FROM dinh_muc WHERE ma_mon=:m ORDER BY ma_nl",m=edit))
        if tab=="users":
            selected_role=request.args.get("role","KH")
            if selected_role not in ACCOUNT_GROUPS:
                selected_role="KH"
            counts={r.ma_vt:r.total for r in rows("SELECT ma_vt,COUNT(*) total FROM tai_khoan GROUP BY ma_vt")}
            ctx.update(roles=rows("SELECT * FROM vai_tro ORDER BY ma_vt"),
                account_groups=ACCOUNT_GROUPS, selected_role=selected_role, account_counts=counts,
                users=rows("""SELECT a.ma_tk,a.ma_vt,a.hoat_dong,n.ho_ten,n.dien_thoai
                   FROM tai_khoan a JOIN nguoi_dung n USING(ma_nd)
                   WHERE a.ma_vt=:role ORDER BY a.ma_tk""",role=selected_role))
    except ValueError as exc:
        ctx["problem"]=str(exc)
    return render_template("dashboard.html",**ctx)


def receive(form):
    day=day_value(form.get("day"))
    names, units, amounts = (form.getlist(k) for k in ("material","unit","quantity"))
    if not names or len(names)!=len(units) or len(units)!=len(amounts):
        raise ValueError("Cần ít nhất một dòng nguyên liệu đầy đủ.")
    if run("SELECT 1 FROM ton_kho_ngay WHERE ngay>=:d LIMIT 1 FOR UPDATE",d=day).first():
        raise ValueError("Ngày nhập đã chốt kho. Chọn ngày khác.")
    number=run("INSERT INTO phieu_nhap(nguoi_lap,ngay_nhap) VALUES (:m,:d)",
               m=current_user.ma_nd,d=day).lastrowid
    seen=set()
    for i,(name,unit,raw) in enumerate(zip(names,units,amounts),1):
        name,unit=name.strip(),unit.strip()
        if not 0<len(name)<=160 or not 0<len(unit)<=32:
            raise ValueError(f"Dòng {i}: kiểm tra tên và đơn vị tính.")
        value=amount(raw,3,f"Dòng {i}: số lượng",True)
        matches=rows("SELECT * FROM nguyen_lieu WHERE ten_nl=:n FOR UPDATE",n=name)
        matched=next((r for r in matches if r.don_vi.casefold()==unit.casefold()),None)
        if matches and not matched:
            raise ValueError(f"Dòng {i}: đơn vị của {name} là " + ", ".join(r.don_vi for r in matches))
        mid=matched.ma_nl if matched else run(
            "INSERT INTO nguyen_lieu(ten_nl,don_vi) VALUES (:n,:u)",n=name,u=unit).lastrowid
        if mid in seen:
            raise ValueError(f"Dòng {i}: nguyên liệu trùng, hãy gộp số lượng.")
        seen.add(mid)
        run("""INSERT INTO ct_phieu_nhap(ma_pn,stt,ma_nl,luong_nhap)
               VALUES (:p,:i,:m,:q)""",p=number,i=i,m=mid,q=value)
    return dict(tab="receive",ticket=number)


def close_day(form):
    day=day_value(form.get("day"))
    if run("SELECT 1 FROM ton_kho_ngay WHERE ngay=:d LIMIT 1 FOR UPDATE",d=day).first():
        raise ValueError("Ngày này đã chốt.")
    if day==dao.local_time().date() and run("""SELECT 1 FROM xu_ly_don x
            LEFT JOIN hoa_don h USING(ma_yc)
            WHERE (x.tinh_trang IN ('DESK','READY','PAID') OR
                  (x.tinh_trang='PAYING' AND x.bat_dau+INTERVAL 15 MINUTE>:now))
            AND h.trang_thai='CHO'
            LIMIT 1 FOR UPDATE""",now=dao.local_time()).first():
        raise ValueError("Còn đơn chờ thu ngân, đang thanh toán hoặc cần đối soát.")
    data=balances(day,True)
    if not data or any(r["reason"] for r in data):
        raise ValueError("Không thể chốt. Tải lại bảng đối chiếu để xem dòng cần kiểm tra.")
    if form.getlist("balance") != [signature(r) for r in data]:
        raise ValueError("Kho vừa thay đổi. Tải lại và đối chiếu trước khi chốt.")
    for r in data:
        run("""INSERT INTO ton_kho_ngay(ma_nl,ngay,ton_dau,tong_nhap,tong_xuat)
             VALUES (:n,:d,:a,:b,:c)""",n=r["ma_nl"],d=day,a=r["opening"],b=r["incoming"],c=r["outgoing"])
    return dict(tab="close",day=day)


@manager.app_template_filter("balance_key")
def signature(r):
    return ",".join(str(int(r[k])) for k in ("ma_nl","opening","incoming","outgoing"))


def change_fee(form):
    rate=amount(form.get("rate",""),2,"Phí phục vụ")
    if rate>2147483647:
        raise ValueError("Phí vượt giới hạn lưu trữ.")
    now=dao.local_time()
    old=run("""SELECT * FROM quy_dinh_phi WHERE hieu_luc_tu<=:d
               ORDER BY hieu_luc_tu DESC LIMIT 1 FOR UPDATE""",d=now).mappings().first()
    if not old or old.ma_qd!=form.get("id",type=int):
        raise ValueError("Quy định vừa thay đổi. Vui lòng tải lại.")
    if old.ty_le_bp!=rate:
        if old.hieu_luc_tu==now:
            raise ValueError("Vừa cập nhật phí. Thử lại sau một giây.")
        run("INSERT INTO quy_dinh_phi(ty_le_bp,hieu_luc_tu) VALUES (:r,:d)",r=rate,d=now)
    return dict(tab="rules")


def dish(form,action,image_file=None):
    key=form.get("id",type=int)
    if action!="add":
        item=run("SELECT * FROM mon WHERE ma_mon=:k FOR UPDATE",k=key).mappings().first()
        if not item:
            raise ValueError("Không tìm thấy món.")
        if item.don_gia!=form.get("old",type=int):
            raise ValueError("Đơn giá vừa thay đổi. Tải lại để kiểm tra.")
    if action in ("hide","show"):
        run("UPDATE mon SET dang_ban=:s WHERE ma_mon=:k",s=int(action=="show"),k=key)
        return dict(tab="menu")
    price=amount(form.get("price",""),0,"Đơn giá")
    name,unit=form.get("name","").strip(),form.get("unit","").strip()
    if not 0<len(name)<=160 or not 0<len(unit)<=32:
        raise ValueError("Kiểm tra tên món và đơn vị tính.")
    mids,values=form.getlist("mid"),form.getlist("quantity")
    if not mids or len(mids)!=len(values):
        raise ValueError("Thêm ít nhất một nguyên liệu.")
    recipe={}
    for i,(raw,q) in enumerate(zip(mids,values),1):
        mid=amount(raw,0,f"Dòng {i}: nguyên liệu",True)
        if mid in recipe or not run("SELECT 1 FROM nguyen_lieu WHERE ma_nl=:k",k=mid).first():
            raise ValueError(f"Dòng {i}: nguyên liệu trùng hoặc không tồn tại.")
        recipe[mid]=amount(q,3,f"Dòng {i}: định mức",True)
    if action=="add":
        if not image_file:
            raise ValueError("Vui lòng chọn hình ảnh cho món mới.")
        key=run("INSERT INTO mon(ten_mon,don_vi,don_gia,hinh_anh) VALUES (:n,:u,:p,:image)",
                n=name,u=unit,p=price,image=image_file).lastrowid
    else:
        original=dict(run("SELECT ma_nl,luong_mot_phan FROM dinh_muc WHERE ma_mon=:k FOR UPDATE",k=key).all())
        run("UPDATE mon SET ten_mon=:n,don_vi=:u,don_gia=:p,hinh_anh=COALESCE(:image,hinh_anh) WHERE ma_mon=:k",
            n=name,u=unit,p=price,image=image_file,k=key)
        if recipe==original:
            return dict(tab="menu")
        if original and run("""SELECT 1 FROM ct_hoa_don c JOIN hoa_don h USING(ma_hd)
                     WHERE c.ma_mon=:k AND h.trang_thai='CHO' LIMIT 1 FOR UPDATE""",k=key).first():
            raise ValueError("Còn hóa đơn chờ dùng món này. Xử lý hóa đơn trước khi đổi định mức.")
        run("DELETE FROM dinh_muc WHERE ma_mon=:k",k=key)
    for mid,q in recipe.items():
        run("INSERT INTO dinh_muc(ma_mon,ma_nl,luong_mot_phan) VALUES (:k,:m,:q)",k=key,m=mid,q=q)
    return dict(tab="menu")


def account(form,action):
    if action=="delete-account":
        key=form.get("id",type=int)
        if key==current_user.ma_tk:
            raise ValueError("Không thể xóa tài khoản quản lý đang đăng nhập.")
        existing=run("SELECT ma_vt FROM tai_khoan WHERE ma_tk=:k FOR UPDATE",k=key).mappings().first()
        if not existing:
            raise ValueError("Không tìm thấy tài khoản.")
        # Chỉ xóa quyền đăng nhập; hồ sơ nguoi_dung giữ liên kết với chứng từ cũ.
        run("DELETE FROM tai_khoan WHERE ma_tk=:k",k=key)
        return dict(tab="users",role=existing.ma_vt)
    role=form.get("role")
    if role not in ("KH","PV","TN","QL"):
        raise ValueError("Vai trò không hợp lệ.")
    if action=="create":
        name,phone,password=form.get("name","").strip(),form.get("phone","").strip(),form.get("password","")
        if not 0<len(name)<=150 or not re.fullmatch(r"(?:0|[+]84)[35789][0-9]{8}",phone):
            raise ValueError("Kiểm tra họ tên và số điện thoại.")
        if not 8<=len(password)<=128 or not password.strip():
            raise ValueError("Mật khẩu cần 8–128 ký tự.")
        new_account(name,"0"+phone[-9:],password,role)
    else:
        key=form.get("id",type=int)
        status=form.get("active")
        if key==current_user.ma_tk or status not in ("0","1"):
            raise ValueError("Không thể tự đổi quyền hoặc khóa tài khoản đang dùng.")
        if not run("SELECT 1 FROM tai_khoan WHERE ma_tk=:k FOR UPDATE",k=key).first():
            raise ValueError("Không tìm thấy tài khoản.")
        run("UPDATE tai_khoan SET ma_vt=:r, hoat_dong=:a WHERE ma_tk=:k",k=key,r=role,a=int(status))
    return dict(tab="users",role=role)


@manager.post("/dashboard/<action>")
def save(action):
    form=request.form
    image_file=None
    committed=False
    try:
        if action=="receive":
            dest=receive(form)
        elif action=="close":
            dest=close_day(form)
        elif action=="fee":
            dest=change_fee(form)
        elif action in ("add","edit","hide","show"):
            if action in ("add","edit"):
                image_file=save_image(request.files.get("image"),required=action=="add")
            dest=dish(form,action,image_file)
        elif action in ("create","access","delete-account"):
            dest=account(form,action)
        else:
            return jsonify(error="Thao tác không tồn tại."),404
        db.session.commit()
        committed=True
        return jsonify(url=url_for("manager.dashboard",**dest))
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)),400
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(error="Chưa lưu được. Kiểm tra dữ liệu và trạng thái chốt kho rồi thử lại."),409
    except OSError:
        db.session.rollback()
        current_app.logger.exception("Không lưu được ảnh món.")
        return jsonify(error="Không lưu được hình ảnh. Vui lòng thử lại."),500
    finally:
        if image_file and not committed:
            try:
                discard_image(image_file)
            except OSError:
                current_app.logger.warning("Không dọn được ảnh món chưa lưu.")


@manager.errorhandler(413)
def too_large(exc):
    return jsonify(error="Tệp tải lên quá lớn. Ảnh món phải tối đa 5 MB."),413
