"""Kiểm tra từng môi trường trong tiến trình riêng, không cần MySQL hoặc VNPay."""
import os
import secrets
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CHECK = """
from run import app
from eapp import ON_RENDER, database_url, connection_options, sandbox
from urllib.parse import urlsplit, parse_qs
from types import SimpleNamespace

assert database_url.password == 'p@ss#:/%+!'
assert database_url.database == ('cafe_demo' if ON_RENDER else 'coffeedb')
assert database_url.port == (4000 if ON_RENDER else 3306)
assert app.config['SESSION_COOKIE_SECURE'] == ON_RENDER
if ON_RENDER:
    assert connection_options['ssl_verify_identity'] and connection_options['ssl_verify_cert']
target = 'https://new-service.onrender.com' if ON_RENDER else 'https://local.example.org'
assert sandbox.config()[2] == target
p = SimpleNamespace(terminal='TEST1234', ref='QC'+'1'*24, amount=21000,
                    receipt_id=1, started=sandbox.now())
url = sandbox.payment_link(p, '127.0.0.1')
args = parse_qs(urlsplit(url).query)
assert args['vnp_Amount'] == ['2100000']
assert args['vnp_ReturnUrl'] == [target+'/vnpay/return']
client = app.test_client()
for route in ('/api/v1/payments/vnpay/ipn', '/vnpay/ipn'):
    assert client.get(route).get_json()['RspCode'] == '97'
for route in ('/', '/login', '/register', '/order/done'):
    assert client.get(route).status_code == 200
"""

class Modes(unittest.TestCase):
    def check_mode(self, cloud):
        env = {k:v for k,v in os.environ.items()
               if not k.startswith(('DB_', 'VNP_', 'RENDER', 'CAFE_', 'FLASK_'))}
        env.update(DB_HOST='localhost', DB_USER='tester', DB_PASSWORD='p@ss#:/%+!',
                   SECRET_KEY=secrets.token_hex(32), VNP_TMN_CODE='TEST1234',
                   VNP_HASH_SECRET=secrets.token_hex(32), VNP_PUBLIC_URL='https://local.example.org/',
                   PYTHON_DOTENV_DISABLED='1', PYTHONOPTIMIZE='0')
        if cloud:
            env['RENDER_EXTERNAL_URL'] = 'https://new-service.onrender.com'
        subprocess.run([sys.executable, '-c', CHECK], cwd=ROOT, env=env, check=True)

    def test_local(self):
        self.check_mode(False)

    def test_render(self):
        self.check_mode(True)
