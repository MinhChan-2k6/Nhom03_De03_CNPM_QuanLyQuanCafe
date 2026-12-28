"""Chạy từ thư mục chứa run.py bằng python -m database.migrate_adjustments."""
from sqlalchemy import inspect

from database.migrate_stock import backup
from eapp import app, db
from eapp.models import StockAdjustment


def migrate():
    if db.engine.dialect.name != 'mysql':
        raise RuntimeError('Cần MySQL/InnoDB như cấu hình của ứng dụng.')
    with db.engine.begin() as conn:
        engines = dict(conn.exec_driver_sql(
            'SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()'
        ).all())
        required = ['ingredient', 'stock_day', 'stock_allocation']
        if any(engines.get(t) != 'InnoDB' for t in required + ['user']):
            raise RuntimeError('Cần hoàn thành bản đồng bộ kho trước. Kiểm tra các bảng InnoDB '
                               'và chạy python -m database.migrate_stock nếu chưa nâng cấp.')
        table = StockAdjustment.__table__
        if table.name not in engines:
            backup(conn, required)
            table.create(conn, checkfirst=True)
        columns = {c['name'] for c in inspect(conn).get_columns(table.name)}
        if columns != set(table.c.keys()) or engines.get(table.name, 'InnoDB') != 'InnoDB':
            raise RuntimeError('Bảng stock_adjustment chưa đúng cấu trúc. Không tự thay đổi dữ liệu.')
        print('Đã sẵn sàng điều chỉnh tồn kho.')


if __name__ == '__main__':
    with app.app_context():
        migrate()
