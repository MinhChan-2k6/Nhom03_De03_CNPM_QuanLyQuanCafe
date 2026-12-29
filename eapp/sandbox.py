"""Cổng VNPAY Sandbox 2.1.0. Mọi ngày giờ của cổng là GMT+7."""
from datetime import datetime, timezone, timedelta
from http.client import HTTPException, HTTPSConnection
import hashlib
import hmac
import ipaddress
import json
import os
from eapp import ON_RENDER
import re
import secrets
import socket
import ssl
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

TEST = 'https://sandbox.vnpaytest.vn/paymentv2/vpcpay.html'
CLASSIC = 'https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'
QUERY = 'https://sandbox.vnpaytest.vn/merchant_webapi/api/transaction'
CLASSIC_QUERY = 'https://sandbox.vnpayment.vn/merchant_webapi/api/transaction'
QUERY_ENDPOINTS = (QUERY, CLASSIC_QUERY)
# Endpoint nhận thông báo của Quán Cafe. Địa chỉ gửi IPN do VNPay quản lý.
IPN_PATH = '/api/v1/payments/vnpay/ipn'
DEFAULT_IP = 'auto' if ON_RENDER else '127.0.0.1'
FORMAT = '%Y%m%d%H%M%S'
INPUT = 'RequestId Version Command TmnCode TxnRef TransactionDate CreateDate IpAddr OrderInfo'.split()
OUTPUT = ('ResponseId Command ResponseCode Message TmnCode TxnRef Amount BankCode PayDate '
          'TransactionNo TransactionType TransactionStatus OrderInfo PromotionCode PromotionAmount').split()


def now():
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None, microsecond=0)


def value(key, default=''):
    return (os.getenv(key) or '').strip() or default


def credentials():
    code = value('VNP_TMN_CODE')
    secret = value('VNP_HASH_SECRET')
    if not re.fullmatch('[A-Za-z0-9]{8}', code) or not secret:
        raise ValueError('Cần cấu hình VNP_TMN_CODE và VNP_HASH_SECRET trong cấu hình môi trường.')
    return code,secret


def config():
    code,secret=credentials()
    # Dùng địa chỉ do Render cấp. Không tin tiêu đề Host từ request.
    origin = (value('RENDER_EXTERNAL_URL') if ON_RENDER else '') or value('VNP_PUBLIC_URL')
    origin = origin.rstrip('/')
    pay = value('VNP_PAYMENT_URL', TEST)
    api = value('VNP_QUERY_URL', QUERY)
    if not re.fullmatch(r'https://[a-zA-Z0-9.-]+(:[0-9]{1,5})?', origin) or not urlsplit(origin).hostname:
        raise ValueError('VNP_PUBLIC_URL phải là địa chỉ HTTPS công khai của Quán Cafe.')
    if pay not in (TEST, CLASSIC) or api not in QUERY_ENDPOINTS:
        raise ValueError('Kiểm tra lại địa chỉ VNPAY Sandbox trong cấu hình môi trường.')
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


def server_ip():
    """Chỉ dùng cho QueryDr, không lấy địa chỉ máy của khách để thay cho máy chủ."""
    setting = value('VNP_SERVER_IP', DEFAULT_IP)
    if setting.lower() == 'auto':
        # Chỉ truy vấn IP khi quản trị viên bật auto. Không gửi nội dung giao dịch,
        # cookie, thông tin merchant hay chữ ký, không cho phép chuyển hướng.
        try:
            req = Request('https://api.ipify.org', headers={'Accept': 'text/plain'})
            with build_opener(NoRedirect()).open(req, timeout=3) as res:
                address = ipaddress.IPv4Address(res.read(64).decode('ascii').strip())
            if not address.is_global or address.is_multicast:
                raise ValueError()
            return str(address)
        except (OSError, HTTPException, ValueError) as exc:
            raise ValueError('Chưa lấy được IPv4 công khai từ ipify. QueryDr chưa gửi. '
                             'Thử lại hoặc đặt VNP_SERVER_IP theo IP đầu ra của máy chủ.') from exc
    try:
        address = ipaddress.ip_address(setting)
    except ValueError as exc:
        raise ValueError('VNP_SERVER_IP cần một địa chỉ IP hoặc giá trị auto.') from exc
    return str(address)


class RetryQuery(ValueError):
    """Lỗi đường truyền, chưa có kết quả từ API."""


def post_query(endpoint, data):
    """Một lần POST HTTPS tới đúng cổng Sandbox. Không theo redirect, không gửi lại lệnh pay."""
    if endpoint not in QUERY_ENDPOINTS or data.get('vnp_Command') != 'querydr':
        raise ValueError('Yêu cầu tra cứu không hợp lệ.')
    target = urlsplit(endpoint)
    conn = HTTPSConnection(target.hostname, timeout=5, context=ssl.create_default_context())
    stage = 'kết nối TCP/TLS'
    try:
        conn.connect()
        conn.sock.settimeout(7)
        stage = 'gửi yêu cầu'
        conn.request('POST', target.path, json.dumps(data).encode(), {
            'Content-Type':'application/json','Accept':'application/json','User-Agent':'QuanCafe/1.0'})
        stage = 'chờ phản hồi HTTP'
        res = conn.getresponse()
        if res.status != 200:
            error = RetryQuery if res.status in (301,302,307,308,502,503,504) else ValueError
            raise error(f'API tra cứu trả HTTP {res.status}.')
        stage = 'đọc phản hồi HTTP'
        raw = res.read(65537)
        if len(raw)>65536:
            raise ValueError('Phản hồi tra cứu quá lớn.')
        try:
            return json.loads(raw)
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError('Phản hồi tra cứu không phải JSON hợp lệ.') from exc
    except socket.gaierror as exc:
        raise RetryQuery('Không phân giải được tên miền VNPay (DNS).') from exc
    except ssl.SSLError as exc:
        raise ValueError('Không xác minh được kết nối TLS tới VNPay.') from exc
    except TimeoutError as exc:
        raise RetryQuery(f'Hết thời gian khi {stage}.') from exc
    except (OSError, HTTPException) as exc:
        raise RetryQuery(f'Lỗi khi {stage} ({type(exc).__name__}).') from exc
    finally:
        conn.close()


def query(ref, started, terminal, transaction_no='', alternate=False):
    code, secret = credentials()
    endpoint=value('VNP_QUERY_URL', QUERY)
    if endpoint not in QUERY_ENDPOINTS:
        raise ValueError('VNP_QUERY_URL không phải API tra cứu Sandbox.')
    if code != terminal:
        raise ValueError('Mã website khác với lúc mở giao dịch.')
    if not started:
        raise ValueError('Thiếu thời điểm tạo giao dịch ban đầu.')
    ip = server_ip()
    params = dict(vnp_Version='2.1.0', vnp_Command='querydr',
                vnp_TmnCode=code, vnp_TxnRef=ref, vnp_TransactionDate=started.strftime(FORMAT),
                vnp_IpAddr=ip, vnp_OrderInfo='Tra cuu '+ref)
    if transaction_no:
        if not re.fullmatch('[0-9]{1,15}',transaction_no) or not int(transaction_no):
            raise ValueError('Mã giao dịch VNPay phải có 1–15 chữ số và khác 0.')
        # Trường bổ sung của QueryDr 2.1.0, không nằm trong chuỗi checksum yêu cầu.
        params['vnp_TransactionNo']=transaction_no
    if alternate:
        endpoint = CLASSIC_QUERY if endpoint == QUERY else QUERY
    data = dict(params, vnp_RequestId=secrets.token_hex(16), vnp_CreateDate=now().strftime(FORMAT))
    data['vnp_SecureHash'] = digest(data,INPUT,secret)
    trace = f"{urlsplit(endpoint).hostname} · RequestId {data['vnp_RequestId']}"
    try:
        result = post_query(endpoint,data)
    except RetryQuery as exc:
        raise RetryQuery(f'{exc} · {trace}') from exc
    except ValueError as exc:
        raise ValueError(f'{exc} · {trace}') from exc
    if not isinstance(result,dict) or any(type(v) not in (str,int,type(None)) for v in result.values()):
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
        raise ValueError(message+' · '+trace)
    sig = str(result.get('vnp_SecureHash','')).lower()
    if (not re.fullmatch('[0-9a-f]{128}',sig) or not hmac.compare_digest(sig,digest(result,OUTPUT,secret))
            or result.get('vnp_Command')!='querydr' or result.get('vnp_TmnCode')!=code
            or result.get('vnp_TxnRef')!=ref or result.get('vnp_TransactionType')!='01'
            or (transaction_no and str(result.get('vnp_TransactionNo'))!=transaction_no)):
        raise ValueError('Chưa xác minh được phản hồi tra cứu VNPay. · '+trace)
    return {k:str(v) for k,v in result.items() if v is not None}
