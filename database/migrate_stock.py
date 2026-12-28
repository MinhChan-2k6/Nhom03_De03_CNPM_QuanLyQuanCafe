"""Chạy tại thư mục có run.py khi quán đã dừng nhận đơn: python -m database.migrate_stock."""
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path

from sqlalchemy import inspect, text

from eapp import app, db, stock
from eapp.models import StockAllocation, StockDay, Receipt, ReceiptStatusEnum

COLUMNS = {'ingredient': ['quantity', 'min_quantity'], 'recipe': ['quantity'],
           'stock_import': ['quantity']}


def backup(conn, tables):
    folder = Path(__file__).resolve().parent / 'backup'
    folder.mkdir(exist_ok=True)
    path = folder / datetime.now().strftime('stock_%Y%m%d_%H%M%S_%f.json')
    data = {}
    for name in tables:
        data[name] = {
            'ddl': conn.exec_driver_sql(f'SHOW CREATE TABLE `{name}`').one()[1],
            'rows': [dict(row) for row in conn.exec_driver_sql(f'SELECT * FROM `{name}`').mappings()]
        }
    with path.open('x', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, default=str, indent=2)
    if json.loads(path.read_text(encoding='utf-8')).keys() != data.keys():
        raise RuntimeError('Không xác minh được bản sao.')
    print('Đã sao lưu các bảng kho:', path)
    return data


def convert(conn, table, fields, rows):
    # ALTER FLOAT trực tiếp làm 0.03 thành 0.029999999 trên MySQL.
    # Dùng giá trị dạng chữ do PyMySQL đọc, kiểm tra cột tạm rồi đổi trong một ALTER.
    cols = {c['name']: c for c in inspect(conn).get_columns(table)}
    changes, checks = [], []
    for field in fields:
        col = cols[field]
        if str(col['type']).replace(' ', '').upper() == 'DECIMAL(24,9)':
            continue
        if type(col['type']).__name__ not in ('FLOAT', 'DOUBLE'):
            raise RuntimeError(f'Kiểu cột chưa hỗ trợ: {table}.{field}')
        tmp = 'qc_new_' + field
        if tmp not in cols:
            conn.exec_driver_sql(f'ALTER TABLE `{table}` ADD `{tmp}` DECIMAL(24,9) NULL AFTER `{field}`')
        values = [{'id': r['id'], 'value': None if r[field] is None else Decimal(str(r[field]))}
                  for r in rows]
        if values:
            conn.execute(text(f'UPDATE `{table}` SET `{tmp}`=:value WHERE id=:id'), values)
        saved = dict(conn.exec_driver_sql(f'SELECT id, `{tmp}` FROM `{table}`').all())
        if saved != {r['id']: r['value'] for r in values}:
            raise RuntimeError(f'Dừng vì số liệu {table}.{field} không khớp. Cột cũ còn nguyên.')
        suffix = 'NULL' if col['nullable'] else 'NOT NULL'
        if table == 'ingredient' and field == 'quantity':
            suffix += ' DEFAULT 0'
        changes.extend([f'DROP COLUMN `{field}`',
                        f'CHANGE COLUMN `{tmp}` `{field}` DECIMAL(24,9) {suffix}'])
        checks.append(field)
    if changes:
        conn.commit()
        conn.exec_driver_sql(f'ALTER TABLE `{table}` ' + ', '.join(changes))
        print('Đã chuyển sang DECIMAL:', table, ', '.join(checks))


def migrate():
    if db.engine.dialect.name != 'mysql':
        raise RuntimeError('Migration dành cho MySQL/InnoDB.')
    with db.engine.connect() as conn:
        tables = dict(conn.exec_driver_sql(
            'SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()').all())
        for name in (*COLUMNS, 'receipt', 'receipt_details', 'product', 'setting', 'user', 'category'):
            if tables.get(name) != 'InnoDB':
                raise RuntimeError(f'Cần kiểm tra bảng {name} và InnoDB trước khi nâng cấp.')
        if 'payment_attempt' in tables:
            active = conn.exec_driver_sql(
                "SELECT receipt_id FROM payment_attempt WHERE state IN ('READY','PROCESSING')").all()
            for rid, in active:
                if 'stock_allocation' not in tables or not conn.execute(text(
                        "SELECT 1 FROM stock_allocation WHERE receipt_id=:rid AND state='HELD'"),
                        {'rid': rid}).first():
                    raise RuntimeError(f'HĐ {rid} còn VNPay cũ. Đóng liên kết chưa dùng hoặc đối soát '
                                       'giao dịch đang xử lý trên bản cũ trước khi nâng cấp.')
        data = backup(conn, [n for n in (*COLUMNS, 'stock_allocation', 'stock_day') if n in tables])
        for name, fields in COLUMNS.items():
            for row in data[name]['rows']:
                for field in fields:
                    value = stock.number(row[field])
                    if abs(value) >= 10**15 or value.normalize().as_tuple().exponent < -9:
                        raise RuntimeError(f'Cần kiểm tra độ chính xác {name} #{row["id"]} trước khi đổi.')
            if name == 'ingredient':
                for row in data[name]['rows']:
                    if stock.number(row['quantity']) < 0:
                        print('Cần kiểm kê số tồn âm cũ, không tự sửa:', row['name'])
        for name, fields in COLUMNS.items():
            convert(conn, name, fields, data[name]['rows'])
        for model in (StockAllocation, StockDay):
            model.__table__.create(conn, checkfirst=True)
        conn.commit()
    # Không suy đoán lịch sử xuất kho. Chỉ giữ các hóa đơn cũ còn chờ thu ngân.
    try:
        pending = Receipt.query.filter(Receipt.status == ReceiptStatusEnum.PENDING,
                                        Receipt.user_id.isnot(None)).order_by(Receipt.id).with_for_update()
        for receipt in pending.all():
            if StockAllocation.query.filter_by(receipt_id=receipt.id).first():
                continue
            try:
                stock.prepare(receipt)
                db.session.flush()
                print('Đã giữ nguyên liệu cho', receipt)
            except ValueError as exc:
                print(receipt, 'chưa giữ, cần kiểm tra tại quầy:', exc)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    print('Hoàn tất cập nhật kho.')


if __name__ == '__main__':
    with app.app_context():
        migrate()
