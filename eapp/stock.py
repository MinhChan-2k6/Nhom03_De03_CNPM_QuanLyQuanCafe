"""Kiểm tra, giữ và xuất nguyên liệu. Hàm gọi chịu trách nhiệm commit/rollback."""
from collections import defaultdict
from decimal import Decimal

from eapp import db, sandbox
from eapp.models import (Product, Ingredient, Recipe, ReceiptDetails, ReceiptStatusEnum,
                         StockAllocation, StockDay)


def number(value):
    return Decimal(str(value or 0))


def fmt(value):
    return format(number(value).normalize(), 'f').replace('.', ',')


def read(query, lock):
    # Với MySQL REPEATABLE READ, các lần đọc khi ghi phải thấy bản mới nhất
    # kể cả khi Flask-Login đã tạo snapshot từ đầu request.
    return query.populate_existing().with_for_update().all() if lock else query.all()


def quantities(cart):
    return {int(k): v['quantity'] for k, v in cart.items()}


def recipe_map(ids, lock=False):
    recipes = defaultdict(dict)
    for line in read(Recipe.query.filter(Recipe.product_id.in_(ids)).order_by(Recipe.id), lock):
        parts = recipes[line.product_id]
        parts[line.ingredient_id] = parts.get(line.ingredient_id, 0) + number(line.quantity)
    return recipes


class Stock:
    """Đọc theo lô cho thực đơn. Khi ghi, khóa kho theo mã trước khi đọc phần giữ."""
    def __init__(self, lock=False, receipt_id=None):
        # Kho quán nhỏ. Dùng cùng thứ tự khóa cho các món dùng chung nguyên liệu.
        self.items = {i.id: i for i in read(Ingredient.query.order_by(Ingredient.id), lock)}
        self.held = defaultdict(Decimal)
        self.own = {}
        q = StockAllocation.query
        if receipt_id is None:
            q = q.filter_by(state='HELD')
        else:
            q = q.filter((StockAllocation.state == 'HELD') |
                         (StockAllocation.receipt_id == receipt_id))
        for row in read(q.order_by(StockAllocation.receipt_id, StockAllocation.ingredient_id), lock):
            if row.receipt_id == receipt_id:
                self.own[row.ingredient_id] = row
            elif row.state == 'HELD':
                self.held[row.ingredient_id] += number(row.quantity)

    def free(self, iid):
        return max(Decimal(0), number(self.items[iid].quantity) - self.held[iid])

    def capacity(self, parts):
        if not parts or any(q <= 0 or i not in self.items for i, q in parts.items()):
            return 0
        return min(int(self.free(i) // q) for i, q in parts.items())

    def lack(self, parts):
        return [self.items[i].name for i, q in parts.items() if q <= 0 or self.free(i) < q]

    def require(self, amounts, names=None):
        errors = []
        for iid, needed in amounts.items():
            item = self.items[iid]
            if needed <= 0 or self.free(iid) < needed:
                label = ', '.join(names[iid]) + ' · ' if names else ''
                unit = item.unit or ''
                errors.append(f'{label}{item.name} cần {fmt(needed)} {unit}, '
                              f'còn {fmt(self.free(iid))} {unit} khả dụng.')
        if errors:
            raise ValueError('Không đủ nguyên liệu. ' + ' '.join(errors))


def check(counts, internal=False, lock=False, focus=None, receipt_id=None):
    """Cộng tất cả món trước khi so sánh. Không trả số liệu kho cho khách."""
    if any(type(q) is not int or q <= 0 for q in counts.values()):
        raise ValueError('Số lượng món phải là số nguyên dương.')
    products = {p.id: p for p in read(Product.query.filter(Product.id.in_(counts))
                                      .order_by(Product.id), lock)}
    recipes = recipe_map(counts, lock)
    amounts, names = defaultdict(Decimal), defaultdict(list)
    for pid, count in counts.items():
        p = products.get(pid)
        if not p or not p.active:
            raise ValueError(f'{p.name if p else "Món đã chọn"} đã ngừng bán. Vui lòng đổi hoặc bỏ món.')
        parts = recipes[pid]
        if not parts or min(parts.values()) <= 0:
            if internal:
                raise ValueError(f'{p.name} chưa có công thức hợp lệ. Hãy đổi món hoặc báo quản lý.')
            raise ValueError(f'{p.name} hiện đã hết. Vui lòng chọn món khác.')
        for iid, qty in parts.items():
            amounts[iid] += count * qty
            names[iid].append(p.name)
    stock = Stock(lock, receipt_id)
    if internal:
        stock.require(amounts, names)
    else:
        for pid in sorted(counts, key=lambda k: k != focus):
            p, parts = products[pid], recipes[pid]
            maximum = min(int(max(0, stock.free(i) - (amounts[i] - q * counts[pid])) // q)
                          for i, q in parts.items())
            if maximum < counts[pid]:
                if not stock.capacity(parts):
                    raise ValueError(f'{p.name} hiện đã hết. Vui lòng chọn món khác.')
                if not maximum:
                    raise ValueError(f'Không thể phục vụ thêm {p.name} cùng các món đã chọn. '
                                     'Vui lòng giảm số lượng hoặc đổi món.')
                raise ValueError(f'Với các món đã chọn, {p.name} chỉ có thể phục vụ tối đa '
                                 f'{maximum} {p.unit or "phần"}. Vui lòng điều chỉnh số lượng.')
    return stock, amounts


def warning(counts, internal=False):
    if counts:
        try:
            check(counts, internal=internal)
        except ValueError as exc:
            return str(exc)
    return ''


def prepare(receipt, lock=True):
    """Hóa đơn đã khóa hoặc vừa tạo. Không tính lại công thức của đơn đã giữ."""
    if receipt.status != ReceiptStatusEnum.PENDING:
        raise ValueError('Hóa đơn không còn chờ thanh toán.')
    rid = receipt.id
    existing = read(StockAllocation.query.filter_by(receipt_id=rid), False)
    if existing:
        stock = Stock(lock, rid)
        if not stock.own or any(row.state == 'USED' for row in stock.own.values()):
            raise ValueError('Hóa đơn đã xuất kho hoặc dữ liệu đã thay đổi.')
        amounts = {k: number(row.quantity) for k, row in stock.own.items()}
        stock.require(amounts)
    else:
        lines = read(ReceiptDetails.query.filter_by(receipt_id=rid), lock)
        if not lines:
            raise ValueError('Hóa đơn trống.')
        counts = defaultdict(int)
        for line in lines:
            counts[line.product_id] += line.quantity
        stock, amounts = check(counts, internal=True, lock=lock, receipt_id=rid)
        if stock.own:
            raise ValueError('Kho vừa được cập nhật. Hãy tải lại hóa đơn.')
    if lock:
        for iid, quantity in amounts.items():
            if iid not in stock.own:
                row = StockAllocation(receipt_id=rid, ingredient_id=iid, quantity=quantity)
                db.session.add(row)
                stock.own[iid] = row
            stock.own[iid].state = 'HELD'
    return stock


def release(receipt):
    stock = Stock(True, receipt.id)
    for row in stock.own.values():
        if row.state == 'HELD':
            row.state = 'RELEASED'


def consume(receipt):
    stock = prepare(receipt)
    day = sandbox.now().date()
    for iid, row in stock.own.items():
        item = stock.items[iid]
        balance = number(item.quantity) - number(row.quantity)
        if balance < 0:
            raise ValueError(f'Không đủ {item.name} để xuất kho.')
        record(item, balance, outgoing=row.quantity, day=day)
        item.quantity = balance
        row.state, row.used_on = 'USED', day


def record(item, balance, incoming=0, outgoing=0, day=None, before=None):
    """Ghi trong transaction nhập/xuất. Phát sinh mới làm ngày cần chốt lại."""
    day = day or sandbox.now().date()
    row = StockDay.query.filter_by(day=day, ingredient_id=item.id).with_for_update().first()
    if not row:
        start = number(item.quantity if before is None else before)
        row = StockDay(day=day, ingredient_id=item.id, opening=start,
                       incoming=0, outgoing=0, actual=start)
        db.session.add(row)
    row.incoming += number(incoming)
    row.outgoing += number(outgoing)
    row.actual = number(balance)
    row.closed_at = None
    return row
