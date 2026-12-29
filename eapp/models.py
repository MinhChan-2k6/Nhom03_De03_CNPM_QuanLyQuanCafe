from sqlalchemy.dialects.mysql import MEDIUMBLOB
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
    avatar=Column(String(255), default='')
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
    quantity=Column(db.Numeric(24, 9), default=0)
    min_quantity=Column(db.Numeric(24, 9))

    def __str__(self):
        return self.name

class Recipe(BaseModel):
    __table_args__ = (UniqueConstraint('product_id', 'ingredient_id', name='uq_recipe_product_ingredient'),)
    product_id=Column(Integer, ForeignKey(Product.id), nullable=False)
    ingredient_id=Column(Integer, ForeignKey(Ingredient.id), nullable=False)
    quantity=Column(db.Numeric(24, 9), nullable=False)

    product=relationship('Product', backref=backref('recipes', lazy=True, cascade='all, delete-orphan'))
    ingredient=relationship('Ingredient', backref='recipes')

    def __str__(self):
        return f'{self.product} - {self.ingredient}'

class StockImport(BaseModel):
    ingredient_id = Column(Integer, ForeignKey(Ingredient.id), nullable=False)
    quantity = Column(db.Numeric(24, 9), nullable=False)
    import_date=Column(Date, nullable=False, default=date.today)
    user_id=Column(Integer, ForeignKey(User.id))

    ingredient=relationship('Ingredient', backref='imports')
    user=relationship('User')




class StaffDecision(db.Model):
    """Thông tin bổ sung cho hóa đơn do phục vụ xử lý."""
    receipt_id = Column(Integer, ForeignKey(Receipt.id), primary_key=True)
    reason = Column(String(300))
    draft_id = Column(String(64), unique=True)


class PaymentAttempt(db.Model):
    """Mỗi lần mở thanh toán có tham chiếu riêng, kể cả lần bị hủy."""
    id = Column(Integer, primary_key=True)
    receipt_id = Column(Integer, ForeignKey(Receipt.id), nullable=False, index=True)
    cashier_id = Column(Integer, ForeignKey(User.id), nullable=False)
    method = Column(String(12), nullable=False)
    state = Column(String(12), nullable=False)
    amount = Column(db.BigInteger, nullable=False)
    tendered = Column(db.BigInteger)
    ref = Column(String(32), unique=True, nullable=False)
    ticket = Column(String(64), unique=True)
    terminal = Column(String(8))
    txn = Column(String(20), unique=True)
    created = Column(DateTime, nullable=False)
    started = Column(DateTime)
    checked = Column(DateTime)


class VNPayCheck(db.Model):
    """Dữ liệu đối chiếu, không thay thế trạng thái thanh toán trong PaymentAttempt."""
    __tablename__ = 'vnpay_check'
    ref = Column(String(32), primary_key=True)
    returned_at = Column(DateTime)
    return_codes = Column(String(10))
    transaction_no = Column(String(15))
    query_number = Column(String(15))
    ipn_code = Column(String(2))
    due_at = Column(DateTime, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    note = Column(String(500))


class StockAllocation(db.Model):
    """Định mức đã chốt cho hóa đơn. Giữ cả định mức sau khi nhả để thử lại."""
    receipt_id = Column(Integer, ForeignKey(Receipt.id), primary_key=True)
    ingredient_id = Column(Integer, ForeignKey(Ingredient.id), primary_key=True)
    quantity = Column(db.Numeric(24, 9), nullable=False)
    state = Column(String(10), nullable=False, index=True)  # HELD, RELEASED, USED
    used_on = Column(Date)


class StockDay(db.Model):
    """Sổ kho theo ngày ghi sổ tại quán, tách khỏi lượng tạm giữ."""
    day = Column(Date, primary_key=True)
    ingredient_id = Column(Integer, ForeignKey(Ingredient.id), primary_key=True)
    opening = Column(db.Numeric(24, 9), nullable=False)
    incoming = Column(db.Numeric(24, 9), nullable=False)
    outgoing = Column(db.Numeric(24, 9), nullable=False)
    actual = Column(db.Numeric(24, 9), nullable=False)
    closed_at = Column(DateTime)

    @property
    def expected(self):
        return self.opening + self.incoming - self.outgoing


class StockAdjustment(BaseModel):
    """Phiếu kiểm kê gắn với một nguyên liệu trên sổ ngày. Không sửa phiếu đã ghi."""
    __table_args__ = (
        db.ForeignKeyConstraint(['day', 'ingredient_id'], ['stock_day.day', 'stock_day.ingredient_id']),
        db.Index('ix_stock_adjustment_day_item', 'day', 'ingredient_id'),
        {'mysql_engine': 'InnoDB', 'mysql_charset': 'utf8mb4'},
    )
    day = Column(Date, nullable=False)
    ingredient_id = Column(Integer, nullable=False)
    ingredient_name = Column(String(100), nullable=False)
    unit = Column(String(20), nullable=False)
    expected_before = Column(db.Numeric(26, 9), nullable=False)
    actual_before = Column(db.Numeric(24, 9), nullable=False)
    counted = Column(db.Numeric(24, 9), nullable=False)
    reason = Column(String(300), nullable=False)
    user_id = Column(Integer, ForeignKey(User.id), nullable=False)
    manager = Column(String(50), nullable=False)
    created_at = Column(DateTime, nullable=False)

    @property
    def delta(self):
        return self.counted - self.expected_before


class ProfileImage(db.Model):
    """Ảnh đại diện của bản demo được lưu cùng cơ sở dữ liệu."""
    user_id = Column(Integer, ForeignKey(User.id, ondelete='CASCADE'), primary_key=True)
    data = Column(db.LargeBinary().with_variant(MEDIUMBLOB(), 'mysql'), nullable=False)
