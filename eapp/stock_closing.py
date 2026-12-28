"""Đối chiếu sổ ngày và lập phiếu kiểm kê. View quản lý transaction."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import hmac
import json
import re

from flask import current_app
from eapp import db, sandbox, stock
from eapp.models import Ingredient, StockAdjustment, StockDay


@dataclass
class ClosingRow:
    item: Ingredient
    line: StockDay
    held: Decimal
    adjustments: list
    current: bool

    @property
    def adjustment(self):
        return sum((a.delta for a in self.adjustments), Decimal(0))

    @property
    def expected(self):
        return self.line.expected + self.adjustment

    @property
    def mismatch(self):
        return self.line.actual < 0 or self.line.actual != self.expected

    @property
    def can_adjust(self):
        return not self.line.closed_at and (self.current or (self.mismatch and self.line.actual >= 0))

    @property
    def version(self):
        # Ràng buộc biểu mẫu với đúng dòng đã xem. Chuẩn hóa Decimal sau khi MySQL đọc lại.
        line = self.line
        values = [stock.fmt(v) for v in (line.opening, line.incoming, line.outgoing,
                                          line.actual, self.held, self.adjustment)]
        data = [line.day.isoformat(), self.item.id, self.item.name, self.item.unit,
                self.current, values, self.adjustments[0].id if self.adjustments else 0]
        return hmac.new(current_app.secret_key.encode('utf-8'), json.dumps(data).encode('utf-8'),
                        hashlib.sha256).hexdigest()


def load(day, today, lock=False):
    # Cùng thứ tự khóa với thanh toán. Đọc lại dưới khóa trước mọi lần ghi.
    current = day == today
    if current:
        inventory = stock.Stock(lock=lock)
        items = inventory.items.values()
    else:
        items = stock.read(Ingredient.query.order_by(Ingredient.id), lock)
    lines = stock.read(StockDay.query.filter_by(day=day).order_by(StockDay.ingredient_id), lock)
    ledger = {line.ingredient_id: line for line in lines}
    history = stock.read(StockAdjustment.query.filter_by(day=day).order_by(StockAdjustment.id.desc()), lock)
    changes = defaultdict(list)
    for entry in history:
        changes[entry.ingredient_id].append(entry)
    rows = []
    for item in items:
        line = ledger.get(item.id)
        if current:
            actual = stock.number(item.quantity)
            if line is None:
                line = StockDay(ingredient_id=item.id, day=day, opening=actual,
                                incoming=0, outgoing=0, actual=actual)
            line.actual = actual
        if line:
            rows.append(ClosingRow(item, line, inventory.held[item.id] if current else Decimal(0),
                                   changes[item.id], current))
    return rows, history


def adjust(rows, form, manager):
    row = next((r for r in rows if str(r.item.id) == form.get('ingredient_id')), None)
    if not row or not row.can_adjust:
        raise ValueError('Dòng kho không còn cho phép điều chỉnh. Hãy tải lại trang.')
    if not hmac.compare_digest(row.version.encode(), form.get('version', '').encode()):
        raise ValueError('Số liệu đã thay đổi. Hãy kiểm kê lại trước khi lưu phiếu.')
    if form.get('confirmed') != 'yes':
        raise ValueError('Cần xác nhận đã kiểm kê và đối chiếu chứng từ.')
    raw = form.get('counted', '').strip()
    if not re.fullmatch(r'[0-9]{1,15}([.,][0-9]{1,9})?', raw):
        raise ValueError('Tồn kiểm kê phải không âm, tối đa 15 chữ số nguyên và 9 chữ số thập phân.')
    counted = Decimal(raw.replace(',', '.'))
    reason = form.get('reason', '').strip()
    if not 1 <= len(reason) <= 300:
        raise ValueError('Cần nhập lý do điều chỉnh từ 1 đến 300 ký tự.')
    line, item = row.line, row.item
    now = sandbox.now()
    if row.current != (line.day == now.date()):
        raise ValueError('Ngày ghi sổ đã thay đổi. Vui lòng tải lại trang.')
    if not row.current and counted != line.actual:
        raise ValueError('Chỉ được đối chiếu theo số thực tế đã lưu của ngày trước.')
    if counted < row.held:
        raise ValueError(f'{item.name} đang giữ {stock.fmt(row.held)} {item.unit or ""} cho hóa đơn. '
                         'Kiểm tra hóa đơn đang chờ trước khi điều chỉnh.')
    if counted == line.actual == row.expected:
        raise ValueError('Số liệu đã khớp. Không cần lập phiếu điều chỉnh.')
    entry = StockAdjustment(day=line.day, ingredient_id=item.id, ingredient_name=item.name,
                            unit=item.unit or '', expected_before=row.expected,
                            actual_before=line.actual, counted=counted, reason=reason,
                            user_id=manager.id, manager=manager.name, created_at=now)
    # Số sổ thay đổi theo counted - expected. Tồn vật lý là số tuyệt đối đã đếm,
    # kể cả khi người quản lý đã sửa số này ở trang Nguyên liệu trước đó.
    if row.current:
        item.quantity = counted
        line.actual = counted
    db.session.add(line)
    db.session.flush()
    db.session.add(entry)
    db.session.flush()
    return entry
