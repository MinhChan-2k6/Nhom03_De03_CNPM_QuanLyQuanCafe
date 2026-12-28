import gettext
import secrets
from decimal import Decimal
import math
import re
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from flask import g, redirect, request, url_for, abort, flash, session
from sqlalchemy.exc import SQLAlchemyError
from flask_admin import Admin, AdminIndexView, BaseView, expose, translations
from flask_admin.contrib.sqla import ModelView
from flask_admin.helpers import get_redirect_target
from flask_admin.contrib.sqla.filters import FilterEqual
from flask_login import current_user
from markupsafe import Markup
from sqlalchemy import extract, func, or_
from sqlalchemy.orm import joinedload
from werkzeug.security import generate_password_hash
from wtforms import DecimalField, PasswordField, SelectField
from wtforms.validators import NumberRange, ValidationError

from eapp import app, db, dao, stock, sandbox, stock_closing
from eapp.models import StockDay, StockAllocation
from eapp.inventory import clean_name, ingredient_key, unit_info
from eapp.models import (Category, Product, Ingredient, StockImport, Setting, Recipe,
                         Receipt, ReceiptDetails, User, UserRoleEnum, ReceiptStatusEnum, ChannelEnum)


ROLE_NAMES = {UserRoleEnum.ADMIN: 'Quản lý', UserRoleEnum.STAFF: 'Phục vụ',
              UserRoleEnum.CASHIER: 'Thu ngân', UserRoleEnum.CUSTOMER: 'Khách hàng'}
STATES = {ReceiptStatusEnum.WAITING: 'Chờ tiếp nhận', ReceiptStatusEnum.PENDING: 'Chờ thanh toán',
          ReceiptStatusEnum.PAID: 'Đã thanh toán', ReceiptStatusEnum.CANCEL: 'Đã hủy'}
CHANNELS = {ChannelEnum.IN_PLACE: 'Tại quán', ChannelEnum.ONLINE: 'Online'}


def choices(names):
    return [(key.name, label) for key, label in names.items()]


# Tận dụng bản dịch đi kèm Flask-Admin, không yêu cầu cài Flask-Babel.
_vi = gettext.translation('admin', localedir=translations.__path__[0], languages=['vi'], fallback=True)
_labels = {'items': 'dòng', 'Create': 'Thêm mới', 'With selected': 'Thao tác', 'Save and Add Another': 'Lưu và thêm mới',
           'Save and Continue Editing': 'Lưu và sửa tiếp', 'Export': 'Xuất file',
           'View Record': 'Xem chi tiết', 'Edit Record': 'Chỉnh sửa', 'Delete Record': 'Xóa',
           'Add Filter': 'Bộ lọc', 'Reset Filters': 'Xóa bộ lọc', 'empty': 'để trống'}


def translate(key, **values):
    text = _labels.get(key) or _vi.gettext(key)
    return text % values if values else text


def translate_count(singular, plural, num, **values):
    if plural == f'{num} items':
        return f'{num} dòng'
    values.setdefault('num', num)
    return _vi.ngettext(singular, plural, num) % values


class AdminAccess:
    def is_accessible(self):
        return current_user.is_authenticated and current_user.user_role == UserRoleEnum.ADMIN

    def inaccessible_callback(self, name, **kwargs):
        return redirect(url_for('login_view'))

    def render(self, template, **kwargs):
        self._template_args['_gettext'] = translate
        self._template_args['_ngettext'] = translate_count
        for group in (kwargs.get('filter_groups') or {}).values():
            for item in group:
                item['operation'] = translate(item['operation'])
                if item['options']:
                    item['options'] = [(k, translate(v) if v in ('Yes', 'No') else v)
                                       for k, v in item['options']]
        return super().render(template, **kwargs)


class MyAdminIndexView(AdminAccess, AdminIndexView):
    @expose('/')
    def index(self):
        now = datetime.now(timezone(timedelta(hours=7)))
        year = request.args.get('year', now.year, type=int)
        month = request.args.get('month', now.month, type=int)
        if not 1 <= month <= 12 or not 1000 <= year <= 9999:
            year, month = now.year, now.month

        daily = [0] * monthrange(year, month)[1]
        for day, amount in dao.revenue_by_day(year, month):
            daily[date.fromisoformat(str(day)).day - 1] = int(amount or 0)
        monthly = dao.revenue_by_month(year)
        paid = Receipt.query.filter(Receipt.status == ReceiptStatusEnum.PAID,
                                    extract('year', Receipt.paid_date) == year,
                                    extract('month', Receipt.paid_date) == month).count()
        products = [(name, int(qty)) for name, qty in dao.top_products(year, month, limit=None)]
        sold = sum(q for _, q in products)
        top = products[:5]
        if len(products) > 5:
            top.append(('Món khác', sum(q for _, q in products[5:])))
        warehouse = inventory()
        threshold = stock.number(dao.get_setting('low_stock_threshold', 5))
        low, empty, blocked, missing = [], [], [], []
        for item in sorted(warehouse.items.values(), key=lambda i: i.name):
            minimum = item.min_quantity if item.min_quantity is not None else threshold
            if not warehouse.free(item.id):
                empty.append(item)
            elif warehouse.free(item.id) < minimum:
                low.append(item)
        for p in Product.query.order_by(Product.name):
            parts = recipes()[p.id]
            if not parts:
                missing.append(p)
            elif not warehouse.capacity(parts):
                blocked.append((p, ', '.join(warehouse.lack(parts))))
        return self.render(self._template, year=year, month=month, daily=daily, monthly=monthly,
                           paid=paid, top=top, sold=sold, low_stock=low, empty_stock=empty,
                           threshold=threshold, blocked=blocked, missing=missing,
                           stock=warehouse, fmt=stock.fmt)


admin = Admin(app=app, name='Quản lý quán cafe',
              index_view=MyAdminIndexView(name='Thống kê', menu_icon_type='fa', menu_icon_value='fa-bar-chart'))


class AdminView(AdminAccess, ModelView):
    form_overrides = {'quantity': DecimalField, 'min_quantity': DecimalField}
    form_widget_args = {'quantity': {'step': 'any', 'min': '0'},
                        'min_quantity': {'step': 'any', 'min': '0'}}
    page_size = 15
    can_set_page_size = True
    page_size_options = (15, 30, 50)
    search_hint = None

    def validate_form(self, form):
        for field in form:
            if isinstance(field, DecimalField) and field.data is not None:
                v = field.data
                if not v.is_finite() or v < 0 or v >= 10**15 or v.normalize().as_tuple().exponent < -9:
                    field.errors = ['Nhập số không âm, tối đa 15 chữ số nguyên và 9 chữ số thập phân.']
                    return False
        return super().validate_form(form)

    def search_placeholder(self):
        return self.search_hint or super().search_placeholder()

    def get_empty_list_message(self):
        return 'Không có dữ liệu phù hợp.'


def amount_with_unit(view, context, model, name):
    return f'{stock.fmt(model.quantity)} {model.ingredient.unit or ""}'


def inventory():
    if 'inventory' not in g:
        g.inventory = stock.Stock()
    return g.inventory


def recipes():
    if 'stock_recipes' not in g:
        g.stock_recipes = stock.recipe_map([pid for pid, in db.session.query(Product.id)])
    return g.stock_recipes


def product_state(view, context, model, name):
    if not model.active:
        return 'Ngừng bán'
    parts = recipes()[model.id]
    if not parts:
        return 'Chưa có công thức'
    count = inventory().capacity(parts)
    return f'Đang bán · {count} phần' if count else 'Hết nguyên liệu'


def stock_state(view, context, model, name):
    if 'qc_threshold' not in g:
        g.qc_threshold = dao.get_setting('low_stock_threshold', 5)
    minimum = g.qc_threshold if model.min_quantity is None else model.min_quantity
    free = inventory().free(model.id)
    if not free:
        return Markup('<span class="qc-tag low">Hết hàng</span>')
    if free < stock.number(minimum):
        return Markup('<span class="qc-tag low">Sắp hết</span>')
    return Markup('<span class="qc-tag paid">Đủ hàng</span>')


class CategoryView(AdminView):
    column_list = ['id', 'name']
    column_labels = {'id': 'Mã', 'name': 'Tên danh mục'}
    column_searchable_list = ['name']
    form_columns = ['name']

    def on_model_delete(self, model):
        if model.products:
            raise ValidationError('Không thể xóa danh mục còn món bên trong!')


class ProductView(AdminView):
    column_list = ['id', 'name', 'price', 'unit', 'active', 'availability', 'category']
    column_formatters = {'availability': product_state}
    column_labels = {'id': 'Mã', 'category.name': 'Danh mục', 'name': 'Tên món',
                     'price': 'Đơn giá (VNĐ)', 'unit': 'Đơn vị',
                     'availability': 'Khả dụng', 'active': 'Cho phép bán', 'category': 'Danh mục', 'image': 'Ảnh (URL)',
                     'description': 'Mô tả'}
    column_searchable_list = ['name']
    column_filters = ['category.name', 'active', 'price', 'name']
    column_editable_list = ['name', 'price', 'active']
    can_export = True
    edit_modal = True
    form_excluded_columns = ['details', 'recipes']
    form_args = {'price': {'validators': [NumberRange(min=0, message='Đơn giá phải >= 0')]}}

    def on_model_delete(self, model):
        if ReceiptDetails.query.filter(ReceiptDetails.product_id == model.id).first():
            raise ValidationError('Không thể xóa món đã có trong hóa đơn, hãy bỏ chọn "Cho phép bán" để ngừng bán!')


def quantity_text(value):
    return f'{value:,.9f}'.rstrip('0').rstrip('.').translate(str.maketrans(',.', '.,'))


def ingredient_display(item):
    return clean_name(item.name)


def ingredient_option(item):
    return f'{ingredient_display(item)} · {item.unit or "chưa có đơn vị"} · #{item.id}'


class IngredientView(AdminView):
    column_list = ['id', 'name', 'unit', 'quantity', 'held', 'free', 'min_quantity', 'stock_state']
    column_formatters = {'held': lambda v, c, m, n: stock.fmt(inventory().held[m.id]),
                         'free': lambda v, c, m, n: stock.fmt(inventory().free(m.id)),
                         'quantity': lambda v, c, m, n: stock.fmt(m.quantity).replace(',', '.'),
                         'min_quantity': lambda v, c, m, n: '' if m.min_quantity is None else stock.fmt(m.min_quantity).replace(',', '.'),
                         'stock_state': stock_state, 'name': lambda v, c, m, n: ingredient_display(m)}
    column_filters = ['quantity', 'unit']
    column_editable_list = ['quantity', 'min_quantity']
    form_args = {'quantity': {'places': None}, 'min_quantity': {'places': None, 'description': 'Để trống để dùng ngưỡng chung trong Quy định.',
                                  'validators': [NumberRange(min=0, message='Mức tối thiểu không được âm.')]}}
    column_labels = {'name': 'Tên nguyên liệu', 'unit': 'Đơn vị', 'quantity': 'Tồn kho',
                     'id': 'Mã', 'held': 'Đang giữ', 'free': 'Khả dụng', 'min_quantity': 'Mức tối thiểu', 'stock_state': 'Trạng thái'}
    column_searchable_list = ['name']
    form_excluded_columns = ['imports', 'recipes']

    def on_model_change(self, form, model, is_created):
        # Khóa trước khi Flask-Admin flush, áp dụng cả sửa nhanh và biểu mẫu.
        with db.session.no_autoflush:
            if not is_created:
                old = db.session.query(Ingredient.quantity, Ingredient.unit).filter_by(
                    id=model.id).with_for_update().one()
                rows = StockAllocation.query.filter_by(ingredient_id=model.id, state='HELD').with_for_update().all()
                held = sum(row.quantity for row in rows)
                if 'quantity' in form:
                    if model.quantity is None or model.quantity < 0 or model.quantity < held:
                        raise ValidationError(f'Tồn phải không âm và không thấp hơn {stock.fmt(held)} đang giữ.')
                    if old.quantity != model.quantity and stock.number(old.quantity) >= 0:
                        stock.record(model, model.quantity, before=stock.number(old.quantity))
                if 'unit' in form and unit_info(old.unit) != unit_info(model.unit) and (
                        rows or StockAllocation.query.filter_by(ingredient_id=model.id).first()
                        or StockDay.query.filter_by(ingredient_id=model.id).first()):
                    raise ValidationError('Không thể đổi đơn vị khi đã giữ hoặc ghi sổ nguyên liệu.')
            elif model.quantity is None:
                model.quantity = Decimal(0)
            if stock.number(model.quantity) < 0 or stock.number(model.min_quantity) < 0:
                raise ValidationError('Tồn và mức tối thiểu phải không âm.')
        # Khi sửa nhanh số tồn, Flask-Admin chỉ gửi một trường.
        if 'name' not in form and 'unit' not in form:
            return
        name = clean_name(model.name)
        unit = (model.unit or '').strip()
        if not name or not unit:
            raise ValidationError('Cần nhập tên và đơn vị nguyên liệu.')
        with db.session.no_autoflush:
            if not is_created:
                original = db.session.query(Ingredient.unit).filter_by(id=model.id).scalar()
                if original and unit_info(original) != unit_info(unit) and (
                        model.quantity or model.min_quantity or model.recipes or model.imports):
                    raise ValidationError('Không thể đổi trực tiếp đơn vị khi đã có tồn kho, định mức hoặc phiếu nhập.')
            key = ingredient_key(name, unit)
            for iid, label, measure in db.session.query(Ingredient.id, Ingredient.name, Ingredient.unit):
                if iid != model.id and ingredient_key(label, measure) == key:
                    raise ValidationError(f'Nguyên liệu đã có trong kho với mã #{iid}. Hãy dùng mã này.')
        model.name, model.unit = name, unit

    def on_model_delete(self, model):
        if (StockDay.query.filter_by(ingredient_id=model.id).first() or
                StockAllocation.query.filter_by(ingredient_id=model.id).first()):
            raise ValidationError('Nguyên liệu đã có trong sổ kho hoặc hóa đơn.')
        if model.imports or model.recipes:
            raise ValidationError('Không thể xóa nguyên liệu đã có phiếu nhập hoặc nằm trong công thức món!')


class RecipeView(AdminView):
    column_list = ['product', 'ingredient', 'quantity']
    column_searchable_list = ['product.name', 'ingredient.name']
    search_hint = 'Tên món, nguyên liệu'
    column_formatters = {'quantity': amount_with_unit,
                         'ingredient': lambda v, c, m, n: ingredient_display(m.ingredient)}
    column_default_sort = 'product_id'
    column_sortable_list = [('product', 'product.name'), ('ingredient', 'ingredient.name'), 'quantity']

    column_labels = {'product': 'Món', 'ingredient': 'Nguyên liệu',
                     'quantity': 'Lượng dùng / phần'}
    form_columns = ['product', 'ingredient', 'quantity']
    form_args = {
        'product': {'get_label': lambda p: f'{p.name} · {p.unit or "phần"} · #{p.id}'},
        'ingredient': {'get_label': ingredient_option},
        'quantity': {'places': None, 'description': 'Nhập theo đơn vị kho cho 1 phần. Ví dụ, 20 g nhập 0.02 nếu kho tính bằng kg.',
                     'validators': [NumberRange(min=Decimal('0.0000001'), message='Lượng dùng phải từ 0.0000001 trở lên.')]},
    }

    @expose('/')
    def index_view(self):
        if request.args.get('view') == 'table':
            return super().index_view()

        search = request.args.get('search', '').strip()[:100]
        category_id = request.args.get('category_id', type=int)
        state = request.args.get('state', '')
        product_id = request.args.get('product_id', type=int)

        # Lọc theo món, không lọc từng dòng công thức. Khi tìm theo nguyên liệu
        # vẫn phải hiển thị đầy đủ các nguyên liệu còn lại của món đó.
        count = (db.session.query(func.count(Recipe.id)).filter(Recipe.product_id == Product.id)
                 .correlate(Product).scalar_subquery())
        query = db.session.query(Product, count.label('line_count'))
        if search:
            query = query.filter(or_(Product.name.contains(search, autoescape=True),
                                     Product.recipes.any(Recipe.ingredient.has(
                                         Ingredient.name.contains(search, autoescape=True)))))
        if category_id:
            query = query.filter(Product.category_id == category_id)
        if state == 'empty':
            query = query.filter(~Product.recipes.any())
        elif state == 'ready':
            query = query.filter(Product.recipes.any())

        products = query.order_by(Product.name, Product.id).all()
        current = next((p for p, _ in products if p.id == product_id), products[0][0] if products else None)
        lines = []
        if current:
            lines = (Recipe.query.options(joinedload(Recipe.ingredient))
                     .filter_by(product_id=current.id).order_by(Recipe.id).all())
        filters = dict(search=search or None, category_id=category_id or None, state=state or None)
        return self.render('admin/recipes.html', products=products, selected=current, lines=lines,
                           categories=Category.query.order_by(Category.name).all(), filters=filters,
                           quantity_text=quantity_text, inventory=inventory(),
                           maximum=inventory().capacity(recipes()[current.id]) if current else 0,
                           ingredient_display=ingredient_display, delete_form=self.delete_form(),
                           return_url=url_for('.index_view', product_id=current.id if current else None,
                                              **filters))

    def get_save_return_url(self, model, is_created=False):
        # Món vừa thêm công thức đầu tiên sẽ không còn trong bộ lọc "Chưa có".
        target = get_redirect_target()
        if target and 'view=table' in target:
            return target
        return url_for('.index_view', product_id=model.product_id)

    def create_form(self, obj=None):
        form = super().create_form(obj)
        pid = request.args.get('product_id', type=int)
        if request.method == 'GET' and pid:
            form.product.data = db.session.get(Product, pid)
        return form

    def on_model_change(self, form, model, is_created):
        with db.session.no_autoflush:
            q = Recipe.query.filter(Recipe.product_id == model.product.id,
                                    Recipe.ingredient_id == model.ingredient.id)
            if model.id:
                q = q.filter(Recipe.id != model.id)
            if q.first():
                raise ValidationError('Nguyên liệu này đã có trong công thức của món, hãy sửa dòng cũ!')


class StockImportView(AdminView):
    column_list = ['id', 'ingredient', 'quantity', 'import_date', 'user']
    column_searchable_list = ['ingredient.name', 'user.name']
    search_hint = 'Nguyên liệu, người nhập'
    column_filters = ['import_date', 'quantity']
    column_formatters = {'quantity': amount_with_unit,
                         'ingredient': lambda v, c, m, n: ingredient_display(m.ingredient),
                         'import_date': lambda v, c, m, n: m.import_date.strftime('%d/%m/%Y')}
    column_labels = {'id': 'Mã phiếu', 'ingredient': 'Nguyên liệu', 'quantity': 'Số lượng',
                     'import_date': 'Ngày nhập', 'user': 'Người nhập'}
    form_columns = ['ingredient', 'quantity', 'import_date']
    form_args = {'ingredient': {'get_label': ingredient_option},
                 'quantity': {'places': None, 'validators': [NumberRange(min=Decimal('0.000001'), message='Số lượng phải lớn hơn 0.')]}}
    column_default_sort = ('import_date', True)

    def create_form(self, obj=None):
        form = super().create_form(obj)
        iid = request.args.get('ingredient_id', type=int)
        if request.method == 'GET' and obj is None:
            form.import_date.data = datetime.now(timezone(timedelta(hours=7))).date()
        if request.method == 'GET' and iid:
            form.ingredient.data = db.session.get(Ingredient, iid)
        return form

    # Phiếu nhập đã ghi thì không sửa/xóa để tồn kho luôn khớp với lịch sử nhập
    can_edit = False
    can_delete = False

    def on_model_change(self, form, model, is_created):
        if is_created:
            model.user_id = current_user.id
            with db.session.no_autoflush:
                item = (Ingredient.query.filter_by(id=model.ingredient.id).populate_existing()
                        .with_for_update().one())
                if not model.import_date or model.import_date > sandbox.now().date():
                    raise ValidationError('Ngày nhập không được ở tương lai.')
                if model.quantity is None or model.quantity <= 0:
                    raise ValidationError('Số lượng phải lớn hơn 0.')
                balance = stock.number(item.quantity) + model.quantity
                if balance < 0:
                    raise ValidationError('Tồn cũ bị âm. Hãy kiểm kê và sửa số tồn trước.')
                stock.record(item, balance, incoming=model.quantity)
                item.quantity = balance


class SettingView(AdminView):
    column_list = ['description', 'value']

    def edit_form(self, obj=None):
        form = super().edit_form(obj)
        if obj:
            form.value.label.text = obj.description or obj.code
        return form

    column_labels = {'code': 'Mã', 'description': 'Quy định', 'value': 'Giá trị'}
    column_editable_list = ['value']
    form_columns = ['value']
    can_create = False
    can_delete = False

    def on_model_change(self, form, model, is_created):
        try:
            v = float(model.value)
        except (TypeError, ValueError):
            raise ValidationError('Giá trị phải là số!')

        if not math.isfinite(v):
            raise ValidationError('Giá trị không hợp lệ!')
        if model.code == 'max_items' and (v < 1 or not v.is_integer()):
            raise ValidationError('Số món tối đa phải là số nguyên dương!')
        if v < 0:
            raise ValidationError('Giá trị không được âm!')
        if model.code == 'service_fee_percent' and v > 100:
            raise ValidationError('Phí phục vụ tối đa 100%!')


def to_role(value):
    if isinstance(value, UserRoleEnum):
        return value
    try:
        return UserRoleEnum[value]
    except (KeyError, TypeError):
        raise ValueError('Vai trò không hợp lệ.') from None


def other_admins(user_id):
    q = User.query.filter(User.user_role == UserRoleEnum.ADMIN)
    if user_id:
        q = q.filter(User.id != user_id)
    return q.count()


class UserView(AdminView):
    column_list = ['id', 'name', 'username', 'user_role']
    column_labels = {'id': 'Mã', 'name': 'Họ tên', 'username': 'Tên đăng nhập', 'user_role': 'Vai trò'}
    column_searchable_list = ['name', 'username']
    column_choices = {'user_role': list(ROLE_NAMES.items())}
    column_filters = [FilterEqual(User.user_role, 'Vai trò', options=choices(ROLE_NAMES))]
    form_columns = ['name', 'username', 'user_role', 'new_password']
    form_extra_fields = {
        'user_role': SelectField('Vai trò', choices=choices(ROLE_NAMES), coerce=to_role,
                                 default=UserRoleEnum.CUSTOMER),
        'new_password': PasswordField('Mật khẩu', description='Khi sửa, để trống nếu không đổi mật khẩu.')
    }

    def on_model_change(self, form, model, is_created):
        pw = form.new_password.data
        if is_created and not pw:
            raise ValidationError('Vui lòng nhập mật khẩu!')

        model.username = (model.username or '').strip()
        if not model.username:
            raise ValidationError('Vui lòng nhập tên đăng nhập!')
        if pw:
            if not pw.strip() or pw != pw.strip() or len(pw) > 128:
                raise ValidationError('Mật khẩu tối đa 128 ký tự và không có khoảng trắng ở hai đầu.')
            model.password = generate_password_hash(pw)

        with db.session.no_autoflush:
            q = User.query.filter(User.username == model.username)
            if model.id:
                q = q.filter(User.id != model.id)
            if q.first():
                raise ValidationError('Tên đăng nhập đã tồn tại!')

            if not is_created and to_role(model.user_role) != UserRoleEnum.ADMIN and not other_admins(model.id):
                raise ValidationError('Phải còn ít nhất một tài khoản Quản lý!')

    def on_model_delete(self, model):
        if model.id == current_user.id:
            raise ValidationError('Không thể tự xóa tài khoản đang đăng nhập!')
        if to_role(model.user_role) == UserRoleEnum.ADMIN and not other_admins(model.id):
            raise ValidationError('Phải còn ít nhất một tài khoản Quản lý!')
        if (Receipt.query.filter((Receipt.user_id == model.id) | (Receipt.cashier_id == model.id)
                                 | (Receipt.customer_id == model.id)).first()
                or StockImport.query.filter(StockImport.user_id == model.id).first()):
            raise ValidationError('Không thể xóa tài khoản đã lập hoặc xử lý hóa đơn, phiếu nhập (giữ lịch sử)!')


def receipt_status(view, context, model, name):
    if model.status is None:
        return '—'
    return Markup('<span class="qc-tag {}">{}</span>').format(model.status.name.lower(), STATES[model.status])


class ReceiptView(AdminView):
    column_list = ['id', 'created_date', 'channel', 'table_no', 'customer_name', 'status', 'total', 'user']
    column_labels = {'id': 'Hóa đơn', 'created_date': 'Ngày lập', 'channel': 'Hình thức', 'table_no': 'Bàn',
                     'customer_name': 'Khách hàng', 'status': 'Trạng thái', 'paid_date': 'Ngày thanh toán',
                     'total': 'Tổng tiền', 'user': 'Phục vụ'}
    column_filters = [FilterEqual(Receipt.status, 'Trạng thái', options=choices(STATES)),
                      FilterEqual(Receipt.channel, 'Hình thức', options=choices(CHANNELS)),
                      'created_date', 'paid_date', 'total']
    column_choices = {'channel': list(CHANNELS.items())}
    column_formatters = {
        'id': lambda v, c, m, n: str(m),
        'status': receipt_status,
        'created_date': lambda v, c, m, n: m.created_date.strftime('%d/%m/%Y %H:%M') if m.created_date else '—',
        'customer_name': lambda v, c, m, n: m.customer_name or 'Khách vãng lai',
        'total': lambda v, c, m, n: app.jinja_env.filters['vnd'](m.total) + ' ₫',
        'table_no': lambda v, c, m, n: m.table_no or '—',
    }
    search_hint = 'Mã HD, tên khách, số bàn'
    column_searchable_list = ['customer_name', 'table_no']
    column_default_sort = ('created_date', True)
    can_view_details = True
    can_create = False
    can_edit = False
    can_delete = False
    details_template = 'admin/receipt_details.html'

    def _apply_search(self, query, count_query, joins, count_joins, search):
        code = re.fullmatch(r'HD([0-9]{1,10})', search.strip(), re.I)
        if code:
            match = Receipt.id == int(code[1])
            if count_query is not None:
                count_query = count_query.filter(match)
            return query.filter(match), count_query, joins, count_joins
        return super()._apply_search(query, count_query, joins, count_joins, search)

    def render(self, template, **kwargs):
        if template == self.details_template:
            from eapp import checkout
            receipt = kwargs['model']
            kwargs.update(payment=checkout.for_orders([receipt]).get(receipt.id),
                          state=STATES.get(receipt.status), channel=CHANNELS.get(receipt.channel))
        return super().render(template, **kwargs)


class ClosingView(AdminAccess, BaseView):
    @expose('/', methods=['GET', 'POST'])
    def index(self):
        token = session.setdefault('closing_csrf', secrets.token_hex(24))
        today = sandbox.now().date()
        writing = request.method == 'POST'
        params = request.form if writing else request.args
        if writing and params.get('csrf') != token:
            abort(403)
        try:
            day = date.fromisoformat(params.get('day', '' if writing else today.isoformat()))
            if day > today:
                abort(400)
        except ValueError:
            abort(400)
        try:
            rows, history = stock_closing.load(day, today, lock=writing)
            bad = [r.item.name for r in rows if r.mismatch]
            if not writing:
                return self.render('admin/closing.html', rows=rows, day=day, today=today,
                                   bad=bad, token=token, fmt=stock.fmt, history=history,
                                   can_close=not bad and any(not r.line.closed_at for r in rows),
                                   threshold=stock.number(dao.get_setting('low_stock_threshold', 5)))
            action = params.get('action', 'close')
            if action == 'adjust':
                entry = stock_closing.adjust(rows, params, current_user)
                message = (f'Đã lưu phiếu #{entry.id} cho {entry.ingredient_name}. '
                           f'Tồn sau đối chiếu là {stock.fmt(entry.counted)} {entry.unit}. '
                           'Hãy kiểm tra các dòng còn lại và xác nhận chốt kho.')
            elif action == 'close':
                if bad:
                    raise ValueError('Chưa thể chốt. Kiểm tra số tồn và chứng từ của ' + ', '.join(bad) + '.')
                if not rows:
                    raise ValueError('Chưa có số liệu để chốt.')
                now = sandbox.now()
                if now.date() != today:
                    raise ValueError('Ngày ghi sổ đã thay đổi. Hãy tải lại trang.')
                for row in rows:
                    row.line.closed_at = row.line.closed_at or now
                    db.session.add(row.line)
                message = 'Đã chốt kho. Tồn thực tế không thay đổi.'
            else:
                abort(400)
            db.session.commit()
            flash(message, 'success')
        except ValueError as exc:
            db.session.rollback()
            if not writing:
                raise
            flash(str(exc), 'warning')
        except SQLAlchemyError:
            db.session.rollback()
            if not writing:
                raise
            app.logger.exception('Lỗi khi ghi sổ kho')
            flash('Chưa xác nhận được kết quả. Hãy kiểm tra lịch sử trước khi thử lại.', 'error')
        return redirect(url_for('.index', day=day))


class StatsView(AdminAccess, BaseView):
    """Giữ đường dẫn cũ cho các liên kết báo cáo đã lưu."""
    def is_visible(self):
        return False

    @expose('/')
    def index(self):
        return redirect(url_for('admin.index', year=request.args.get('year', type=int),
                                month=request.args.get('month', type=int)))


class LogoutView(AdminAccess, BaseView):
    @expose('/')
    def index(self):
        return redirect(url_for('logout_process'))


admin.add_view(CategoryView(Category, db.session, name='Danh mục', menu_icon_type='fa', menu_icon_value='fa-th-large'))
admin.add_view(ProductView(Product, db.session, name='Món', menu_icon_type='fa', menu_icon_value='fa-coffee'))
admin.add_view(RecipeView(Recipe, db.session, name='Công thức món', menu_icon_type='fa', menu_icon_value='fa-list-alt'))
admin.add_view(IngredientView(Ingredient, db.session, name='Nguyên liệu', menu_icon_type='fa', menu_icon_value='fa-cubes'))
admin.add_view(StockImportView(StockImport, db.session, name='Phiếu nhập kho', menu_icon_type='fa', menu_icon_value='fa-download'))
admin.add_view(ClosingView(name='Chốt kho', endpoint='closing', menu_icon_type='fa', menu_icon_value='fa-check'))
admin.add_view(ReceiptView(Receipt, db.session, name='Hóa đơn', menu_icon_type='fa', menu_icon_value='fa-file-text-o'))
admin.add_view(SettingView(Setting, db.session, name='Quy định', menu_icon_type='fa', menu_icon_value='fa-sliders'))
admin.add_view(UserView(User, db.session, name='Tài khoản', menu_icon_type='fa', menu_icon_value='fa-users'))
admin.add_view(StatsView(name='Thống kê'))
admin.add_view(LogoutView(name='Đăng xuất', menu_icon_type='fa', menu_icon_value='fa-sign-out'))
