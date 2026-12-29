"""Điểm vào Flask cho máy cá nhân và worker Gunicorn."""
import os

from eapp import app, checkout, index, admin  # đăng ký route và Flask-Admin
from database.seed import prepare_database

if __name__ == '__main__':
    with app.app_context():
        prepare_database()
    checkout.start_checks(app)
    app.run(debug=False, use_reloader=False)
elif os.getenv('CAFE_RENDER_WORKER') == '1':
    checkout.start_checks(app)
