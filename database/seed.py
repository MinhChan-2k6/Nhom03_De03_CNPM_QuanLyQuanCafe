"""Khởi tạo cả hai môi trường. Chạy riêng bằng python -m database.seed."""
import os
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError
from werkzeug.security import generate_password_hash

from eapp import app, db, database_url, connection_options, required
from eapp.models import User, UserRoleEnum

ROLES = {'ADMIN': 'Quản lý', 'STAFF': 'Phục vụ', 'CASHIER': 'Thu ngân', 'CUSTOMER': 'Khách hàng'}
CORE = {'user', 'setting', 'category', 'product', 'ingredient', 'recipe',
        'receipt', 'receipt_details', 'stock_import'}


def ensure_database():
    # Tài khoản đã có database chỉ cần quyền trên database đó.
    try:
        with db.engine.connect():
            return
    except OperationalError as exc:
        if exc.orig.args[0] != 1049:
            raise
    server = create_engine(database_url._replace(database=None), connect_args=connection_options)
    try:
        with server.begin() as conn:
            # Tên đã được kiểm tra trong eapp.__init__.
            conn.exec_driver_sql(f'CREATE DATABASE IF NOT EXISTS `{database_url.database}` CHARACTER SET utf8mb4')
    finally:
        server.dispose()


def prepare_database():
    ensure_database()
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    if tables - {'cafe_demo_setup'}:
        if not CORE.issubset(tables):
            raise RuntimeError('Database chưa đủ bảng Quán Cafe. Kiểm tra DB_NAME và bản sao lưu.')
        for table in db.metadata.sorted_tables:
            if table.name not in tables:
                continue
            columns = {c['name']: c['type'] for c in inspector.get_columns(table.name)}
            if set(table.columns.keys()) - columns.keys():
                raise RuntimeError(f'Bảng {table.name} thiếu cột. Kiểm tra phiên bản database.')
            if table.name in ('ingredient', 'recipe', 'stock_import'):
                if str(columns['quantity']).replace(' ', '').upper() != 'DECIMAL(24,9)':
                    raise RuntimeError('Kho cũ cần nâng cấp. Sao lưu rồi chạy python -m database.migrate_stock.')
    # Không chèn dữ liệu nếu đã có tài khoản, thực đơn, lịch sử hay dấu khởi tạo.
    with db.engine.connect() as conn:
        has_data = ('cafe_demo_setup' in tables and
                    conn.exec_driver_sql('SELECT id FROM cafe_demo_setup WHERE id=1').first() is not None)
        if not has_data:
            has_data = any(conn.execute(t.select().with_only_columns(*t.primary_key).limit(1)).first()
                           is not None for t in db.metadata.sorted_tables if t.name in tables)
    if has_data:
        db.create_all()
        print('Giữ nguyên dữ liệu. Đã kiểm tra các bảng cần thiết.')
        return

    passwords = {r: required(r + '_PASSWORD') for r in ROLES}
    if len(set(passwords.values())) != len(ROLES) or any(
        not 12 <= len(v) <= 128 or v != v.strip() for v in passwords.values()
    ):
        raise RuntimeError('Dùng 4 mật khẩu khác nhau, dài 12–128 ký tự, không có khoảng trắng ở hai đầu.')
    with db.engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE IF NOT EXISTS cafe_demo_setup (id INT PRIMARY KEY)')
    db.create_all()
    sql = Path(__file__).with_name('menu.sql').read_text(encoding='utf-8')
    with db.session.begin():
        db.session.execute(text('INSERT INTO cafe_demo_setup (id) VALUES (1)'))
        for statement in sql.split(';'):
            if statement.strip():
                db.session.execute(text(statement.strip()))
        for uid, (role, name) in enumerate(ROLES.items(), 1):
            db.session.add(User(id=uid, name=name, username=role.lower(), user_role=UserRoleEnum[role],
                                password=generate_password_hash(passwords[role])))
        if os.getenv('SEED_DEMO_HISTORY') == '1':
            db.session.flush()
            history = Path(__file__).with_name('demo_history.sql').read_text(encoding='utf-8')
            for statement in history.split(';'):
                if statement.strip():
                    db.session.execute(text(statement.strip()))
    print('Đã khởi tạo thực đơn, kho và bốn tài khoản.')


if __name__ == '__main__':
    with app.app_context():
        prepare_database()
