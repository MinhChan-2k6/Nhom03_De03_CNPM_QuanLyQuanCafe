from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
import cloudinary
app = Flask(__name__)
app.secret_key = '1234567890'
app.config["SQLALCHEMY_DATABASE_URI"]="mysql+pymysql://root:root@localhost/coffeedb?charset=utf8mb4"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"]=True
app.config['PAGE_SIZE']=8

db = SQLAlchemy(app=app)
login = LoginManager(app=app)
login.login_view = 'login_view'

cloudinary.config(cloud_name='um5qpwps', api_key='368595518358599', api_secret='jL7ip7cZHBiw9-SLWVUvAMfCxi4')