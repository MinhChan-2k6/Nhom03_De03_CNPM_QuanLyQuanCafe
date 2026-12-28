"""Quy tắc đối chiếu nguyên liệu dùng chung cho quản trị và chuyển dữ liệu."""
from decimal import Decimal
import re
import unicodedata


def clean_name(value):
    text = ' '.join(unicodedata.normalize('NFC', value or '').split())
    return re.sub(r'(?:\s*\(\s*mẫu\s*\))+$', '', text, flags=re.I).strip()


def unit_info(value):
    """Trả về đơn vị đích và hệ số để nhân với lượng gốc."""
    unit = ' '.join(unicodedata.normalize('NFC', value or '').split()).casefold()
    if unit in ('g', 'gr', 'gam', 'gram'):
        return 'kg', Decimal('0.001')
    if unit in ('kg', 'ký', 'kilogram'):
        return 'kg', Decimal(1)
    if unit in ('ml', 'mililit', 'mililít', 'milliliter'):
        return 'lít', Decimal('0.001')
    if unit in ('l', 'lit', 'lít', 'liter', 'litre'):
        return 'lít', Decimal(1)
    return unit, Decimal(1)


def ingredient_key(name, unit):
    """Các tên gọi của cùng nguyên liệu trong thực đơn cũ."""
    label = clean_name(name).casefold()
    target, _ = unit_info(unit)
    if target == 'kg' and label in ('cà phê', 'cafe', 'cà phê hạt', 'cafe hạt', 'café hạt', 'café'):
        return 'cà phê hạt'
    if target == 'lít' and label == 'sữa':
        return 'sữa tươi'
    return label
