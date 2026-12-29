"""Tạo .env cục bộ một lần. Không kết nối hoặc chỉnh sửa dữ liệu."""
from getpass import getpass
from pathlib import Path
from secrets import token_urlsafe
import os
import re


def quoted(value):
    return "'" + value.replace('\\', '\\\\').replace("'", "\\'") + "'"


def main():
    path = Path(__file__).resolve().with_name('.env')
    if path.exists():
        raise SystemExit('Đã có .env. Hãy sửa trực tiếp nếu cần. Không ghi đè.')
    user = input('Tên tài khoản MySQL [root]: ').strip() or 'root'
    password = getpass('Mật khẩu MySQL (có thể để trống): ')
    name = input('Tên database [coffeedb]: ').strip() or 'coffeedb'
    if not re.fullmatch('[A-Za-z0-9_]{1,64}', name):
        raise SystemExit('Tên database không hợp lệ.')
    values = dict(DB_HOST='localhost', DB_PORT='3306', DB_USER=user,
                  DB_PASSWORD=password, DB_NAME=name, SECRET_KEY=token_urlsafe(48))
    for role in ('ADMIN', 'STAFF', 'CASHIER', 'CUSTOMER'):
        values[role + '_PASSWORD'] = token_urlsafe(15)
    for key in ('VNP_TMN_CODE', 'VNP_HASH_SECRET', 'VNP_PUBLIC_URL'):
        values[key] = ''
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        for key, value in values.items():
            out.write(f'{key}={quoted(value)}\n')
    print('Đã tạo .env. Chạy python run.py. Chỉ database mới sử dụng 4 mật khẩu vừa sinh.')


if __name__ == '__main__':
    main()
