"""Cổng VNPAY Sandbox 2.1.0. Mọi ngày giờ của cổng là GMT+7."""
from datetime import datetime, timezone, timedelta
from http.client import HTTPException
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from urllib.error import HTTPError

try:
    from dotenv import dotenv_values
except ImportError:
    dotenv_values = None

ROOT = Path(__file__).resolve().parents[1]
ENV = dotenv_values(ROOT / '.env', encoding='utf-8-sig', interpolate=False) if dotenv_values else {}
TEST = 'https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html'
CLASSIC = 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'
QUERY = 'https://sandbox.vnpayment.vn/merchant_webapi/api/transaction'
FORMAT = '%Y%m%d%H%M%S'
INPUT = 'RequestId Version Command TmnCode TxnRef TransactionDate CreateDate IpAddr OrderInfo'.split()
OUTPUT = ('ResponseId Command ResponseCode Message TmnCode TxnRef Amount BankCode PayDate '
          'TransactionNo TransactionType TransactionStatus OrderInfo PromotionCode PromotionAmount').split()


def now():
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None, microsecond=0)


def value(key, default=''):
    return (os.getenv(key) or ENV.get(key) or default).strip()


def credentials():
    code = value('VNP_TMN_CODE')
    secret = value('VNP_HASH_SECRET')
    if not re.fullmatch('[A-Za-z0-9]{8}', code) or not secret:
        if not dotenv_values:
            raise ValueError('Cần cài python-dotenv để đọc tệp .env.')
        raise ValueError('Cần cấu hình VNP_TMN_CODE và VNP_HASH_SECRET trong .env.')
    return code,secret


def config():
    code,secret=credentials()
    origin = value('VNP_PUBLIC_URL').rstrip('/')
    pay = value('VNP_PAYMENT_URL', TEST)
    api = value('VNP_QUERY_URL', QUERY)
    if not re.fullmatch(r'https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?', origin) or not urlsplit(origin).hostname:
        raise ValueError('VNP_PUBLIC_URL phải là địa chỉ HTTPS công khai của Quán Cafe.')
    if pay not in (TEST, CLASSIC) or api not in (QUERY, QUERY.replace('vnpayment','vnpaytest')):
        raise ValueError('Kiểm tra lại địa chỉ VNPAY Sandbox trong .env.')
    return code, secret, origin, pay, api


def signature(raw, key):
    return hmac.new(key.encode(), raw.encode(), hashlib.sha512).hexdigest()


def digest(data, fields, secret):
    parts = (data.get('vnp_'+f) for f in fields)
    return signature('|'.join('' if v is None else str(v) for v in parts), secret)


def payment_link(payment, ip):
    code, secret, origin, gateway, _ = config()
    if payment.terminal != code:
        raise ValueError('Mã website đã thay đổi. Hãy mở lại VNPay từ quầy.')
    args = dict(vnp_Version='2.1.0', vnp_Command='pay', vnp_TmnCode=code,
                vnp_Amount=str(payment.amount*100), vnp_CurrCode='VND',
                vnp_TxnRef=payment.ref, vnp_OrderInfo=f'Thanh toan Quan Cafe HD{payment.receipt_id}',
                vnp_OrderType='other', vnp_Locale='vn', vnp_ReturnUrl=origin+'/vnpay/return',
                vnp_IpAddr=str(ipaddress.ip_address(ip or '127.0.0.1')),
                vnp_CreateDate=payment.started.strftime(FORMAT),
                vnp_ExpireDate=(payment.started+timedelta(minutes=15)).strftime(FORMAT))
    query = urlencode(sorted(args.items()))
    return gateway+'?'+query+'&vnp_SecureHash='+signature(query,secret)


def verified(args):
    code, secret = credentials()
    if any(len(vals)!=1 for _,vals in args.lists()):
        return None
    params = {k:v for k,v in args.items() if k.startswith('vnp_')}
    sig = params.pop('vnp_SecureHash','').lower()
    params.pop('vnp_SecureHashType',None)
    if (params.get('vnp_TmnCode') != code or not re.fullmatch('[a-f0-9]{128}',sig)
            or not hmac.compare_digest(sig, signature(urlencode(sorted(params.items())),secret))):
        return None
    return params


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # urllib mặc định đổi POST thành GET với 301/302.
        return None


def post_query(endpoint, data):
    body = json.dumps(data).encode()
    opener = build_opener(NoRedirect())
    for attempt in range(2):
        req = Request(endpoint, data=body, headers={
            'Content-Type':'application/json','Accept':'application/json','User-Agent':'QuanCafe/1.0'})
        try:
            with opener.open(req,timeout=8) as response:
                return json.loads(response.read(65536))
        except HTTPError as exc:
            target = urljoin(endpoint, exc.headers.get('Location',''))
            exc.close()
            if (not attempt and exc.code in (301,302,307,308) and target!=endpoint
                    and target in (QUERY, QUERY.replace('vnpayment','vnpaytest'))):
                endpoint=target
                continue
            raise ValueError(f'Lỗi kết nối API tra cứu VNPay (HTTP {exc.code}).') from exc
        except (OSError, HTTPException, ValueError) as exc:
            raise ValueError('Chưa nhận được kết quả tra cứu từ VNPay.') from exc


def query(ref, started, terminal, transaction_no=''):
    code, secret = credentials()
    endpoint=value('VNP_QUERY_URL', QUERY)
    if endpoint not in (QUERY, QUERY.replace('vnpayment','vnpaytest')):
        raise ValueError('VNP_QUERY_URL không phải API tra cứu Sandbox.')
    if code != terminal:
        raise ValueError('Mã website khác với lúc mở giao dịch.')
    if not started:
        raise ValueError('Thiếu thời điểm tạo giao dịch ban đầu.')
    try:
        ip=str(ipaddress.ip_address(value('VNP_SERVER_IP','127.0.0.1')))
    except ValueError as exc:
        raise ValueError('VNP_SERVER_IP phải là địa chỉ IP của máy chủ gọi API.') from exc
    data = dict(vnp_RequestId=secrets.token_hex(16), vnp_Version='2.1.0', vnp_Command='querydr',
                vnp_TmnCode=code, vnp_TxnRef=ref, vnp_TransactionDate=started.strftime(FORMAT),
                vnp_CreateDate=now().strftime(FORMAT), vnp_IpAddr=ip, vnp_OrderInfo='Tra cuu '+ref)
    if transaction_no:
        if not re.fullmatch('[0-9]{1,15}',transaction_no) or not int(transaction_no):
            raise ValueError('Mã giao dịch VNPay phải có 1–15 chữ số và khác 0.')
        # Trường bổ sung của QueryDr 2.1.0, không nằm trong chuỗi checksum yêu cầu.
        data['vnp_TransactionNo']=transaction_no
    data['vnp_SecureHash'] = digest(data,INPUT,secret)
    result = post_query(endpoint,data)
    if not isinstance(result,dict):
        raise ValueError('Phản hồi VNPay không hợp lệ.')
    rc = str(result.get('vnp_ResponseCode',''))
    if rc != '00':
        rc = rc if re.fullmatch('[0-9]{2}',rc) else 'không rõ'
        # Thông báo lỗi chỉ dùng để chẩn đoán, không cho phép thay đổi trạng thái.
        detail = str(result.get('vnp_Message') or '').replace(secret,'[ẩn]')
        detail = re.sub(r'[0-9]{12,}|[a-zA-Z0-9_-]{32,}', '[ẩn]', detail)
        detail = re.sub(r'[^\w .,():/-]', ' ', detail).strip()[:140]
        message = f'VNPay từ chối tra cứu (mã {rc}).'
        if detail:
            message += ' Phản hồi của cổng · '+detail
        raise ValueError(message+' · RequestId '+data['vnp_RequestId'])
    sig = str(result.get('vnp_SecureHash','')).lower()
    if (not re.fullmatch('[0-9a-f]{128}',sig) or not hmac.compare_digest(sig,digest(result,OUTPUT,secret))
            or result.get('vnp_Command') not in (None,'','querydr') or result.get('vnp_TmnCode')!=code
            or result.get('vnp_TxnRef')!=ref or result.get('vnp_TransactionType')!='01'
            or (transaction_no and str(result.get('vnp_TransactionNo'))!=transaction_no)):
        raise ValueError('Chưa xác minh được phản hồi tra cứu VNPay.')
    return {k:str(v) for k,v in result.items() if v is not None}
