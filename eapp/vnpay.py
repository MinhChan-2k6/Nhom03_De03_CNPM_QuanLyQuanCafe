"""VNPAY Sandbox 2.1.0. Chỉ IPN hoặc kết quả QueryDr hợp lệ mới ghi nhận đã trả tiền."""
from datetime import timedelta
import json
import time
import threading
import ipaddress
from http.client import HTTPException
from urllib.error import HTTPError
from flask import current_app
import hashlib
from urllib.request import Request, urlopen
import hmac
import os
import re
import secrets
from urllib.parse import urlencode, urlsplit

from flask import Blueprint, jsonify, render_template, request, session
from flask_login import current_user
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from eapp import db, dao
from eapp.models import XuLyDon, YeuCauGoiMon, HoaDon

payments = Blueprint("payments",__name__)
GATEWAY = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
SANDBOX_GATEWAYS = {
    GATEWAY: "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction",
    "https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html":
        "https://sandbox.vnpaytest.vn/merchant_webapi/api/transaction",
}


def gateway_urls():
    """Pay và QueryDr cùng môi trường; không gửi dữ liệu tới URL tùy ý."""
    payment_url=os.getenv("VNP_PAYMENT_URL",GATEWAY).strip()
    return payment_url,SANDBOX_GATEWAYS.get(payment_url)


def config():
    return tuple(os.getenv(k,"").strip() for k in ("VNP_TMN_CODE","VNP_HASH_SECRET","VNP_PUBLIC_URL"))


def signed(params, secret):
    data = urlencode(sorted(params.items()))
    return hmac.new(secret.encode(),data.encode(),hashlib.sha512).hexdigest()


def customer():
    return current_user.ma_nd if current_user.is_authenticated else None


@payments.get("/api/my-orders")
def mine():
    now=dao.local_time()
    rows=db.session.execute(text("""
        SELECT x.ma_yc,x.tinh_trang,x.han_duyet,x.bat_dau,y.hinh_thuc,h.ma_hd,
               h.trang_thai,h.luc_gui,h.tong_thanh_toan
        FROM xu_ly_don x JOIN yeu_cau_goi_mon y USING(ma_yc)
        LEFT JOIN v_hoa_don h USING(ma_yc)
        WHERE (y.ma_khach=:customer OR (y.ma_khach IS NULL AND x.chu_phien=:owner AND x.chu_phien<>''))
        AND (y.luc_tao>=:recent OR x.tinh_trang IN ('DESK','READY','PAYING')
             OR (x.tinh_trang='PAID' AND (x.luc_tra>=:recent OR h.trang_thai='CHO')))
        ORDER BY x.ma_yc DESC
    """),dict(customer=customer(),owner=session.get("order_owner",""),recent=now-timedelta(days=1))).mappings()
    result=[]
    for r in rows:
        state=r.tinh_trang
        left=max(0,int((r.han_duyet-now).total_seconds())) if r.han_duyet else None
        if r.trang_thai=="DA_THU":
            state="DONE"
        elif r.trang_thai=="DA_HUY":
            state="CANCEL"
        elif state=="READY" and not r.luc_gui:
            state="DESK"  # Hóa đơn từ bản cũ chưa qua thu ngân.
        elif state=="WAIT" and r.luc_gui:
            state="DESK"
        elif state=="WAIT" and left==0:
            state="EXPIRED"
        details=[]
        if state in ("DESK","READY","PAYING","PAID","DONE","CASH"):
            details=[dict(name=name,qty=q,unit=u,price=p) for name,q,u,p in db.session.execute(
                text("SELECT ten_mon,so_luong,don_vi,don_gia FROM ct_hoa_don WHERE ma_hd=:id ORDER BY stt"),
                {"id":r.ma_hd})]
        result.append(dict(id=r.ma_yc,status=state,mode=r.hinh_thuc,left=left,details=details,
                           total=int(r.tong_thanh_toan) if r.ma_hd else None))
    return jsonify(orders=result)


def payable(key):
    return db.session.scalar(text("SELECT tong_thanh_toan FROM v_hoa_don WHERE ma_yc=:k AND trang_thai='CHO'"),{"k":key})


@payments.post("/api/my-orders/<int:key>/pay")
def start(key):
    order=db.session.get(YeuCauGoiMon,key)
    flow=db.session.get(XuLyDon,key,with_for_update=True)
    if not flow or not order or not (
        (order.ma_khach is not None and order.ma_khach==customer()) or
        (order.ma_khach is None and flow.chu_phien and flow.chu_phien==session.get("order_owner"))):
        return jsonify(error="Không tìm thấy đơn của bạn."),404
    if flow.tinh_trang=="PAYING":
        return jsonify(error="Giao dịch đã được mở. Hãy kiểm tra kết quả, không thanh toán lại."),409
    if flow.tinh_trang!="READY":
        return jsonify(error="Thu ngân chưa mở thanh toán hoặc đơn đã xử lý."),409
    if not db.session.scalar(select(HoaDon.luc_gui).where(HoaDon.ma_yc==key).with_for_update()):
        return jsonify(error="Thu ngân chưa mở thanh toán."),409
    total=payable(key)
    if total is None or total!=request.json.get("total") or not 0<total<=9999999999:
        return jsonify(error="Kiểm tra lại số tiền trước khi thanh toán."),409
    code,secret,origin=config()
    gateway,query_url=gateway_urls()
    origin=origin.rstrip("/")
    parts=urlsplit(origin)
    if (not re.fullmatch("[A-Za-z0-9]{8}",code) or not secret or not query_url or parts.scheme!="https"
            or not parts.hostname or parts.path or parts.query or parts.fragment or parts.username):
        return jsonify(error="Quán chưa cấu hình đầy đủ VNPay Sandbox. Vui lòng báo nhân viên."),503
    now=dao.local_time()
    if db.session.scalar(text("SELECT 1 FROM ton_kho_ngay WHERE ngay=:d LIMIT 1 FOR UPDATE"),{"d":now.date()}):
        return jsonify(error="Quán đã chốt kho. Vui lòng liên hệ nhân viên."),409
    missing=db.session.scalar(text("""
        SELECT c.ten_mon FROM hoa_don h JOIN ct_hoa_don c USING(ma_hd)
        WHERE h.ma_yc=:key AND NOT EXISTS(SELECT 1 FROM dinh_muc d WHERE d.ma_mon=c.ma_mon)
        LIMIT 1"""),{"key":key})
    shortage=db.session.scalar(text("""
        SELECT n.ten_nl FROM hoa_don h JOIN ct_hoa_don c USING(ma_hd)
        JOIN dinh_muc d ON d.ma_mon=c.ma_mon JOIN nguyen_lieu n ON n.ma_nl=d.ma_nl
        WHERE h.ma_yc=:key GROUP BY n.ma_nl,n.ten_nl,n.ton_hien_tai
        HAVING SUM(c.so_luong*d.luong_mot_phan)>n.ton_hien_tai LIMIT 1"""),{"key":key})
    if missing or shortage:
        return jsonify(error="Chưa đủ nguyên liệu hoặc định mức. Vui lòng báo nhân viên."),409
    flow.tinh_trang="PAYING"
    flow.bat_dau=now
    flow.tham_chieu="MO"+secrets.token_hex(12)
    flow.ip=request.remote_addr or "127.0.0.1"
    expiry=flow.bat_dau+timedelta(minutes=15)
    params=dict(vnp_Version="2.1.0",vnp_Command="pay",vnp_TmnCode=code,
        vnp_Amount=str(int(total)*100),vnp_CurrCode="VND",vnp_Locale="vn",vnp_OrderType="other",
        vnp_TxnRef=flow.tham_chieu,vnp_OrderInfo=f"Thanh toan Mo Cafe don {key}",
        vnp_IpAddr=flow.ip,vnp_ReturnUrl=origin+"/vnpay/return",
        vnp_CreateDate=flow.bat_dau.strftime("%Y%m%d%H%M%S"),vnp_ExpireDate=expiry.strftime("%Y%m%d%H%M%S"))
    link=gateway+"?"+urlencode(sorted(params.items()))+"&vnp_SecureHash="+signed(params,secret)
    db.session.commit()
    return jsonify(url=link)


def verified():
    code,secret,_=config()
    if not code or not secret or any(len(v)!=1 for _,v in request.args.lists()):
        return None
    params={k:v for k,v in request.args.items() if k.startswith("vnp_")}
    signature=params.pop("vnp_SecureHash","")
    params.pop("vnp_SecureHashType",None)
    if (params.get("vnp_TmnCode")!=code or not re.fullmatch("[0-9a-fA-F]{128}",signature)
        or not hmac.compare_digest(signature.lower(),signed(params,secret))):
        return None
    return params


@payments.get("/vnpay/ipn")
@payments.get("/api/v1/payments/vnpay/ipn")
def ipn():
    def reply(code,msg):
        return jsonify(RspCode=code,Message=msg)
    p=verified()
    if not p:
        return reply("97","Invalid signature")
    return apply_result(p)


def apply_result(p, query=False):
    """Khóa và ghi nhận đúng một lần dù IPN và QueryDr tới đồng thời."""
    def reply(code,msg):
        return jsonify(RspCode=code,Message=msg)
    ref=p.get("vnp_TxnRef","")
    if not re.fullmatch("MO[0-9a-f]{24}",ref):
        return reply("01","Order not found")
    try:
        flow=db.session.scalar(select(XuLyDon).where(XuLyDon.tham_chieu==ref).with_for_update())
        if not flow or flow.tham_chieu!=ref:
            return reply("01","Order not found")
        if flow.tinh_trang!="PAYING":
            return reply("02","Order already confirmed")
        bill=db.session.scalar(select(HoaDon).where(HoaDon.ma_yc==flow.ma_yc).with_for_update())
        if not bill or bill.trang_thai!="CHO":
            return reply("01","Order not found")
        amount=p.get("vnp_Amount","")
        total=payable(flow.ma_yc)
        if (total is None or not re.fullmatch("[0-9]{1,12}",amount) or p.get("vnp_CurrCode","VND")!="VND"
                or int(amount)!=int(total)*100):
            return reply("04","Invalid amount")
        status=p.get("vnp_TransactionStatus")
        response=p.get("vnp_ResponseCode","")
        if status=="00" and response=="00":
            txn=p.get("vnp_TransactionNo","")
            if not re.fullmatch("[0-9]{1,15}",txn) or int(txn)==0:
                return reply("99","Invalid transaction")
            flow.ma_gd=txn
            flow.luc_tra=dao.local_time()
            flow.tinh_trang="PAID"
            if not bill.luc_gui:  # Giao dịch cũ trước nâng cấp
                bill.luc_gui=max(bill.luc_lap,flow.luc_tra)
        elif status=="02" and re.fullmatch("[0-9]{2}",response) and (query or response!="00"):
            flow.tinh_trang="READY" if bill.luc_gui else "DESK"
            flow.bat_dau=None
            flow.tham_chieu=None
        else:
            return reply("99","Awaiting final status")
        db.session.commit()
        return reply("00","Confirm Success")
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.error("VNPAY: không lưu được giao dịch, kiểm tra MySQL và mã giao dịch trùng.")
        return reply("99","Retry later")


INPUT_FIELDS="RequestId Version Command TmnCode TxnRef TransactionDate CreateDate IpAddr OrderInfo".split()
OUTPUT_FIELDS=("ResponseId Command ResponseCode Message TmnCode TxnRef Amount BankCode "
               "PayDate TransactionNo TransactionType TransactionStatus OrderInfo PromotionCode PromotionAmount").split()


def query_signature(data,fields,secret):
    values=[data.get("vnp_"+key) for key in fields]
    message="|".join("" if v is None else str(v) for v in values)
    return hmac.new(secret.encode(),message.encode(),hashlib.sha512).hexdigest()


REASONS={
    "02":"Kiểm tra mã merchant Sandbox.",
    "03":"VNPay từ chối định dạng yêu cầu tra cứu.",
    "91":"VNPay chưa tìm thấy giao dịch. Kiểm tra mã tham chiếu và ngày tạo.",
    "94":"VNPay giới hạn tra cứu lặp. Hãy chờ trước khi kiểm tra lại.",
    "97":"VNPay từ chối chữ ký. Kiểm tra khóa và mã merchant cùng môi trường.",
    "99":"VNPay trả lỗi tra cứu chung (99), chưa xác định kết quả thanh toán. Xem vnp_Message trong log máy chủ.",
    "CONFIG":"Kiểm tra VNP_TMN_CODE, VNP_HASH_SECRET, VNP_PAYMENT_URL, VNP_SERVER_IP trong .env và dữ liệu giao dịch. Khởi động lại ứng dụng sau khi sửa.",
    "NETWORK":"Không kết nối được VNPay. Kiểm tra mạng và chứng chỉ HTTPS.",
    "FORMAT":"Phản hồi VNPay không đúng định dạng.",
    "SIGN":"Không xác minh được chữ ký phản hồi VNPay.",
    "MATCH":"Phản hồi không khớp merchant, loại hoặc mã giao dịch.",
    "AMOUNT":"Số tiền không khớp hóa đơn.",
    "WRITE":"Chưa ghi nhận được giao dịch. Kiểm tra mã giao dịch và CSDL.",
    "WAIT":"VNPay chưa xác nhận kết quả cuối cùng.",
    "BUSY":"Đang có lượt tra cứu cho đơn này."
}


def query_result(ref,started,ip):
    code,secret,_=config()
    _,query_url=gateway_urls()
    if not re.fullmatch("[A-Za-z0-9]{8}",code) or not secret or not query_url or not ref or not started:
        return None,"CONFIG"
    # QueryDr dùng địa chỉ máy chủ, khác với IP trình duyệt lúc khởi tạo pay.
    try:
        server_ip=str(ipaddress.ip_address(os.getenv("VNP_SERVER_IP","127.0.0.1").strip() or "127.0.0.1"))
    except ValueError:
        return None,"CONFIG"
    data=dict(vnp_RequestId=secrets.token_hex(16),vnp_Version="2.1.0",vnp_Command="querydr",
              vnp_TmnCode=code,vnp_TxnRef=ref,vnp_OrderInfo="Tra cuu giao dich "+ref,
              vnp_TransactionDate=started.strftime("%Y%m%d%H%M%S"),
              vnp_CreateDate=dao.local_time().strftime("%Y%m%d%H%M%S"),
              vnp_IpAddr=server_ip)
    data["vnp_SecureHash"]=query_signature(data,INPUT_FIELDS,secret)
    req=Request(query_url,data=json.dumps(data).encode(),headers={
        "Content-Type":"application/json","Accept":"application/json","User-Agent":"MoCafe/2.1"})
    try:
        with urlopen(req,timeout=12) as response:
            result=json.loads(response.read(65536))
    except HTTPError as exc:
        return None,"HTTP_"+str(exc.code)
    except (OSError,HTTPException):
        return None,"NETWORK"
    except ValueError:
        return None,"FORMAT"
    if not isinstance(result,dict):
        return None,"FORMAT"
    response_code=str(result.get("vnp_ResponseCode",""))
    if response_code!="00":
        # Không cập nhật tiền dựa vào mã lỗi trả về từ QueryDr.
        # Giữ mô tả của cổng để phân biệt lỗi 99; không ghi payload/chữ ký/khóa.
        message=str(result.get("vnp_Message", ""))
        message=message.replace(secret, "[redacted]")
        message=" ".join(message.split())[:255]
        current_app.logger.warning(
            "VNPay QueryDr ref=%s date=%s request=%s code=%s vnp_Message=%s",
            ref, data["vnp_TransactionDate"], data["vnp_RequestId"],
            response_code if re.fullmatch("[0-9]{2}",response_code) else "FORMAT", message)
        return None,response_code if re.fullmatch("[0-9]{2}",response_code) else "FORMAT"
    sig=str(result.get("vnp_SecureHash","")).lower()
    if not re.fullmatch("[0-9a-f]{128}",sig) or not hmac.compare_digest(sig,query_signature(result,OUTPUT_FIELDS,secret)):
        return None,"SIGN"
    if (result.get("vnp_Command") not in (None,"","querydr") or result.get("vnp_TmnCode")!=code
            or result.get("vnp_TxnRef")!=ref or str(result.get("vnp_TransactionType"))!="01"):
        return None,"MATCH"
    status=str(result.get("vnp_TransactionStatus",""))
    if status not in ("00","02"):
        return None,"STATUS_"+status if re.fullmatch("[0-9]{2}",status) else "FORMAT"
    return {k:str(v) for k,v in result.items() if v is not None},"OK"


# Gộp các lượt tra cứu đồng thời từ Return, khách và phục vụ trong một tiến trình.
_recent={}
_lock=threading.Lock()


def reconcile(flow):
    if flow.tinh_trang!="PAYING":
        return dict(status=flow.tinh_trang)
    key,ref,started,ip=flow.ma_yc,flow.tham_chieu,flow.bat_dau,flow.ip
    db.session.rollback()
    now=time.monotonic()
    with _lock:
        for old in [k for k,v in _recent.items() if v[0]<=now]:
            _recent.pop(old,None)
        cached=_recent.get(ref)
        if not cached:
            _recent[ref]=(now+20,"BUSY")
    if cached:
        until,reason=cached
    else:
        result,reason=query_result(ref,started,ip)
        if result:
            answer=apply_result(result,query=True).get_json()
            reason={"00":"OK","02":"OK","04":"AMOUNT"}.get(answer["RspCode"],"WRITE")
        until=time.monotonic()+(90 if reason=="94" else 60)
        with _lock:
            _recent[ref]=(until,reason)
        current_app.logger.info("VNPay QueryDr don #%s: %s",key,reason)
    db.session.rollback()
    state=db.session.get(XuLyDon,key).tinh_trang
    if state!="PAYING":
        return dict(status=state)
    return dict(status=state,code=reason,message=REASONS.get(reason,REASONS["WAIT"]),
                retry=max(1,int(until-time.monotonic())+1))


@payments.post("/api/my-orders/<int:key>/check")
def check(key):
    flow=db.session.get(XuLyDon,key)
    order=db.session.get(YeuCauGoiMon,key)
    if not flow or not order or not (
        (order.ma_khach is not None and order.ma_khach==customer()) or
        (order.ma_khach is None and flow.chu_phien and flow.chu_phien==session.get("order_owner"))):
        return jsonify(error="Không tìm thấy đơn của bạn."),404
    return jsonify(reconcile(flow))


@payments.get("/vnpay/return")
def returned():
    # Return URL chỉ kích hoạt truy vấn có chữ ký. Không cấp phiên từ dữ liệu trả về.
    data=verified()
    if not data or not data.get("vnp_TxnRef"):
        return render_template("payment_return.html",state="INVALID"),400
    ref=data["vnp_TxnRef"]
    flow=db.session.scalar(select(XuLyDon).where(XuLyDon.tham_chieu==ref))
    state=reconcile(flow)["status"] if flow and flow.tham_chieu==ref else "UNKNOWN"
    return render_template("payment_return.html",state=state)
