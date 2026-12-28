from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from sqlalchemy.engine import URL
import cloudinary

app = Flask(__name__)
app.secret_key = '1234567890'

app.config["SQLALCHEMY_DATABASE_URI"] = URL.create(
    drivername="mysql+pymysql",
    username="root",
    password="Minhchan123@",
    host="localhost",
    port=3306,
    database="coffeedb",
    query={"charset": "utf8mb4"}
)

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = True
app.config["PAGE_SIZE"] = 8

db = SQLAlchemy(app=app)

login = LoginManager(app=app)
login.login_view = 'login_view'

# Giữ nguyên phần cấu hình Cloudinary của bạn bên dưới