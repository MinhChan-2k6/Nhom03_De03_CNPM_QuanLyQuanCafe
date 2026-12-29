"""Điểm khởi chạy trên Render (Linux)."""
import os
from eapp import app
from database.seed import prepare_database, ROLES

if __name__ == '__main__':
    with app.app_context():
        prepare_database()
    os.environ['CAFE_RENDER_WORKER']='1'
    for role in ROLES:
        os.environ.pop(role + '_PASSWORD', None)
    os.execvp('gunicorn', ['gunicorn', '--bind', '0.0.0.0:' + os.getenv('PORT', '10000'),
                           '--workers', '1', '--threads', '4', '--timeout', '90',
                           # Không lưu ticket hoặc tham số Return/IPN trong access log.
                           '--access-logformat', '%(t)s %(m)s %(s)s %(L)s',
                           '--no-control-socket', 'run:app'])
