"""Cấu hình chung cho MySQL cục bộ và TiDB trên Render."""
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parent.parent
ON_RENDER = bool(os.getenv('RENDER_SERVICE_ID') or os.getenv('RENDER_EXTERNAL_URL')
                 or os.getenv('RENDER', '').lower() == 'true')
if not ON_RENDER:
    load_dotenv(ROOT / '.env', encoding='utf-8-sig', interpolate=False, override=False)
os.environ['TZ'] = 'Asia/Ho_Chi_Minh'
if hasattr(time, 'tzset'):
    time.tzset()


def required(key):
    value = os.getenv(key)
    if not value or not value.strip():
        where = 'Render → Environment' if ON_RENDER else 'file .env (chạy python setup_local.py nếu chưa có)'
        raise RuntimeError(f'Thiếu {key}. Kiểm tra {where}.')
    return value


app = Flask(__name__)
app.secret_key = required('SECRET_KEY')
if len(app.secret_key.strip()) < 32:
    raise RuntimeError('SECRET_KEY phải có ít nhất 32 ký tự ngẫu nhiên.')

db_name = os.getenv('DB_NAME') or ('cafe_demo' if ON_RENDER else 'coffeedb')
if not re.fullmatch(r'[A-Za-z0-9_]{1,64}', db_name):
    raise RuntimeError('DB_NAME chỉ dùng chữ cái ASCII, số và dấu gạch dưới.')
connection_options = {'connect_timeout': 15}
if ON_RENDER or os.getenv('DB_SSL', '').lower() in ('true', '1', 'yes'):
    connection_options.update(ssl_verify_cert=True, ssl_verify_identity=True)
    if os.getenv('DB_SSL_CA'):
        connection_options['ssl_ca'] = os.environ['DB_SSL_CA']
database_url = URL.create(
    drivername='mysql+pymysql',
    username=required('DB_USER') if ON_RENDER else os.getenv('DB_USER', 'root'),
    password=required('DB_PASSWORD') if ON_RENDER else os.getenv('DB_PASSWORD', ''),
    host=required('DB_HOST') if ON_RENDER else os.getenv('DB_HOST', 'localhost'),
    port=int(os.getenv('DB_PORT') or (4000 if ON_RENDER else 3306)), database=db_name,
    query={'charset': 'utf8mb4'}
)
app.config.update(
    SQLALCHEMY_DATABASE_URI=database_url, SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SQLALCHEMY_ENGINE_OPTIONS=dict(pool_pre_ping=True, pool_recycle=240,
                                   connect_args=connection_options, hide_parameters=True),
    PAGE_SIZE=8, SESSION_COOKIE_SECURE=ON_RENDER, SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_HTTPONLY=True, MAX_CONTENT_LENGTH=4*1024*1024,
)
db = SQLAlchemy(app=app)
login = LoginManager(app=app)
login.login_view = 'login_view'
