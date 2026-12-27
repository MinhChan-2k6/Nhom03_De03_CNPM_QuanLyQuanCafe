from datetime import datetime, date

from flask_login import UserMixin
from sqlalchemy import Column, Integer, String, ForeignKey, Enum, Boolean, DateTime, Float, Text, UniqueConstraint, Date
from sqlalchemy.orm import relationship, backref

from eapp import db
from enum import Enum as RoleEnum

class BaseModel(db.Model):
    __abstract__=True
    id = Column(Integer, primary_key=True, autoincrement=True)

class UserRoleEnum(RoleEnum):
    ADMIN=1
    STAFF=2
    CASHIER=3
    CUSTOMER=4

class ChannelEnum(RoleEnum):
    IN_PLACE=1
    ONLINE=2

class ReceiptStatusEnum(RoleEnum):
    PENDING=1
    PAID=2
    CANCEL=3
    WAITING=4

class User(BaseModel, UserMixin):
    name=Column(String(50), nullable=False)
    username=Column(String(50), nullable=False, unique=True)
    password=Column(String(255), nullable=False)
    avatar=Column(String(255), default='https://res.cloudinary.com/um5qpwps/image/upload/v1798369631/242838034_390112625938135_8988910442175547742_n.jpgS')
    user_role=Column(Enum(UserRoleEnum), default=UserRoleEnum.CUSTOMER)

    def __str__(self):
        return self.name

class Category(BaseModel):
    name=Column(String(50), nullable=False, unique=True)
    products=relationship('Product', backref='category', lazy=True)

    def __str__(self):
        return self.name

class Product(BaseModel):
    name=Column(String(100), nullable=False)
    unit=Column(String(20), default="ly")
    price=Column(Integer, default=0)
    image = Column(String(255))
    active=Column(Boolean, default=True)
    category_id=Column(Integer, ForeignKey(Category.id), nullable=False)
    details=relationship('ReceiptDetails', backref='product', lazy=True)

    def __str__(self):
        return self.name

class Setting(BaseModel):
    code=Column(String(50), nullable=False, unique=True)
    value=Column(String(50), nullable=False)
    description=Column(String(200))

class Receipt(BaseModel):
    created_date=Column(DateTime, default=datetime.now)
    channel=Column(Enum(ChannelEnum), default=ChannelEnum.IN_PLACE)
    status=Column(Enum(ReceiptStatusEnum), default=ReceiptStatusEnum.PENDING)
    customer_name=Column(String(100))
    table_no=Column(Integer, default=0)
    subtotal=Column(Integer, default=0)
    fee_percent=Column(Float, default=0)
    fee_amount=Column(Integer, default=0)
    total=Column(Float, default=0)
    paid_date=Column(DateTime)
    user_id=Column(Integer, ForeignKey(User.id))
    cashier_id=Column(Integer, ForeignKey(User.id))
    customer_id=Column(Integer, ForeignKey(User.id))

    user = relationship('User', foreign_keys=[user_id])
    cashier = relationship('User', foreign_keys=[cashier_id])
    customer = relationship('User', foreign_keys=[customer_id])
    details=relationship('ReceiptDetails', backref='receipt', lazy=True)

    def __str__(self):
        return f'HD{self.id:05d}'

class ReceiptDetails(BaseModel):
    receipt_id=Column(Integer, ForeignKey(Receipt.id), nullable=False)
    product_id=Column(Integer, ForeignKey(Product.id), nullable=False)
    quantity = Column(Integer, default=1)
    unit_price = Column(Integer, default=0)

    @property
    def amount(self):
        return self.quantity*self.unit_price

class Ingredient(BaseModel):
    name=Column(String(100), nullable=False, unique=False)
    unit=Column(String(20), unique=False)
    quantity=Column(Float,default=0)
    min_quantity=Column(Float)

    def __str__(self):
        return self.name

class Recipe(BaseModel):
    __table_args__ = (UniqueConstraint('product_id', 'ingredient_id', name='uq_recipe_product_ingredient'),)
    product_id=Column(Integer, ForeignKey(Product.id), nullable=False)
    ingredient_id=Column(Integer, ForeignKey(Ingredient.id), nullable=False)
    quantity=Column(Float, nullable=False)

    product=relationship('Product', backref=backref('recipes', lazy=True, cascade='all, delete-orphan'))
    ingredient=relationship('Ingredient', backref='recipes')

    def __str__(self):
        return f'{self.product} - {self.ingredient}'

class StockImport(BaseModel):
    ingredient_id = Column(Integer, ForeignKey(Ingredient.id), nullable=False)
    quantity = Column(Float, nullable=False)
    import_date=Column(Date, nullable=False, default=date.today)
    user_id=Column(Integer, ForeignKey(User.id))

    ingredient=relationship('Ingredient', backref='imports')
    user=relationship('User')


