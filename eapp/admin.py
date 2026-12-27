import hashlib
from datetime import datetime

from flask import redirect, request
from flask_admin import Admin, AdminIndexView, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from flask_login import logout_user, current_user
from wtforms import PasswordField
from wtforms.validators import NumberRange, ValidationError

from eapp import app, db, dao
from eapp.models import Category, Product, Ingredient, StockImport, Setting, Recipe, Receipt, ReceiptDetails, User, UserRoleEnum


def is_admin():
    return current_user.is_authenticated and current_user.user_role == UserRoleEnum.ADMIN


class MyAdminIndexView(AdminIndexView):
    @expose('/')
    def index(self):
        return self.render('admin/index.html', low_stock=dao.low_stock_ingredient() if is_admin() else [])


admin = Admin(app=app, name='Quản lý quán cafe', index_view=MyAdminIndexView())


class AdminView(ModelView):
    def is_accessible(self) -> bool:
        return is_admin()

    def inaccessible_callback(self, name, **kwargs):
        return redirect('/admin')


class AdminBaseView(BaseView):
    def is_accessible(self) -> bool:
        return is_admin()

    def inaccessible_callback(self, name, **kwargs):
        return redirect('/admin')


class CategoryView(AdminView):
    column_list = ['id', 'name']
    column_labels = {'name': 'Tên danh mục'}

    def on_model_delete(self, model):
        if model.products:
            raise ValidationError('Không thể xóa danh mục còn món bên trong!')


class ProductView(AdminView):
    column_list = ['id', 'name', 'price', 'unit', 'active', 'category']
    column_labels = {'name': 'Tên món', 'price': 'Đơn giá (VNĐ)', 'unit': 'Đơn vị',
                     'active': 'Đang bán', 'category': 'Danh mục', 'image': 'Ảnh (URL)',
                     'description': 'Mô tả'}
    column_searchable_list = ['name']
    column_filters = ['name', 'price']
    column_editable_list = ['name', 'price', 'active']
    can_export = True
    edit_modal = True
    form_excluded_columns = ['details', 'recipes']
    form_args = {'price': {'validators': [NumberRange(min=0, message='Đơn giá phải >= 0')]}}

    def on_model_delete(self, model):
        if ReceiptDetails.query.filter(ReceiptDetails.product_id == model.id).first():
            raise ValidationError('Không thể xóa món đã có trong hóa đơn, hãy bỏ chọn "Đang bán" để ngừng bán!')


class IngredientView(AdminView):
    column_list = ['id', 'name', 'unit', 'quantity', 'min_quantity']
    column_labels = {'name': 'Tên nguyên liệu', 'unit': 'Đơn vị', 'quantity': 'Tồn kho',
                     'min_quantity': 'Mức tối thiểu (trống = dùng ngưỡng chung)'}
    column_searchable_list = ['name']
    column_editable_list = ['quantity', 'min_quantity']
    form_excluded_columns = ['imports', 'recipes']

    def on_model_delete(self, model):
        if model.imports or model.recipes:
            raise ValidationError('Không thể xóa nguyên liệu đã có phiếu nhập hoặc nằm trong công thức món!')


class RecipeView(AdminView):
    column_list = ['product', 'ingredient', 'quantity']
    column_labels = {'product': 'Món', 'ingredient': 'Nguyên liệu',
                     'quantity': 'Lượng dùng cho 1 đơn vị món (theo đơn vị của nguyên liệu)'}
    form_columns = ['product', 'ingredient', 'quantity']
    form_args = {'quantity': {'validators': [NumberRange(min=0.0001, message='Lượng phải > 0')]}}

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
    column_labels = {'ingredient': 'Nguyên liệu', 'quantity': 'Số lượng',
                     'import_date': 'Ngày nhập', 'user': 'Người nhập'}
    form_columns = ['ingredient', 'quantity', 'import_date']
    form_args = {'quantity': {'validators': [NumberRange(min=0.01, message='Số lượng phải > 0')]}}
    column_default_sort = ('import_date', True)
    # Phiếu nhập đã ghi thì không sửa/xóa để tồn kho luôn khớp với lịch sử nhập
    can_edit = False
    can_delete = False

    def on_model_change(self, form, model, is_created):
        if is_created:
            model.user_id = current_user.id
            model.ingredient.quantity = (model.ingredient.quantity or 0) + model.quantity


class SettingView(AdminView):
    column_list = ['code', 'description', 'value']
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

        if v < 0:
            raise ValidationError('Giá trị không được âm!')
        if model.code == 'service_fee_percent' and v > 100:
            raise ValidationError('Phí phục vụ tối đa 100%!')


def to_role(value):
    return value if isinstance(value, UserRoleEnum) else UserRoleEnum[str(value).split('.')[-1]]


def other_admins(user_id):
    q = User.query.filter(User.user_role == UserRoleEnum.ADMIN)
    if user_id:
        q = q.filter(User.id != user_id)
    return q.count()


class UserView(AdminView):
    column_list = ['id', 'name', 'username', 'user_role']
    column_labels = {'name': 'Họ tên', 'username': 'Tên đăng nhập', 'user_role': 'Vai trò'}
    column_searchable_list = ['name', 'username']
    form_columns = ['name', 'username', 'user_role']
    form_extra_fields = {'new_password': PasswordField('Mật khẩu (khi sửa, để trống nếu không đổi)')}

    def on_model_change(self, form, model, is_created):
        pw = form.new_password.data
        if is_created and not pw:
            raise ValidationError('Vui lòng nhập mật khẩu!')

        model.username = (model.username or '').strip()
        if not model.username:
            raise ValidationError('Vui lòng nhập tên đăng nhập!')
        if pw:
            model.password = hashlib.md5(pw.strip().encode('utf-8')).hexdigest()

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


class ReceiptView(AdminView):
    column_list = ['id', 'created_date', 'channel', 'table_no', 'customer_name', 'status', 'total', 'user', 'customer']
    column_labels = {'created_date': 'Ngày lập', 'channel': 'Hình thức', 'table_no': 'Bàn',
                     'customer_name': 'Khách hàng', 'status': 'Trạng thái',
                     'total': 'Tổng thanh toán', 'user': 'Nhân viên', 'customer': 'Tài khoản khách'}
    column_filters = ['created_date', 'total']
    column_default_sort = ('created_date', True)
    can_view_details = True
    can_create = False
    can_edit = False
    can_delete = False


class StatsView(AdminBaseView):
    @expose('/')
    def index(self):
        now = datetime.now()
        year = request.args.get('year', now.year, type=int)
        month = min(max(request.args.get('month', now.month, type=int), 1), 12)

        by_day = dao.revenue_by_day(year, month)
        top = dao.top_products(year, month)

        return self.render('admin/stats.html', year=year, month=month,
                           day_labels=[str(d) for d, _ in by_day],
                           day_values=[int(v or 0) for _, v in by_day],
                           month_values=dao.revenue_by_month(year),
                           top_labels=[n for n, _ in top],
                           top_values=[int(q or 0) for _, q in top],
                           month_total=sum(int(v or 0) for _, v in by_day))


class LogoutView(BaseView):
    def is_accessible(self) -> bool:
        return current_user.is_authenticated

    @expose('/')
    def index(self):
        logout_user()
        return redirect('/admin')


admin.add_view(CategoryView(Category, db.session, name='Danh mục'))
admin.add_view(ProductView(Product, db.session, name='Món'))
admin.add_view(RecipeView(Recipe, db.session, name='Công thức món'))
admin.add_view(IngredientView(Ingredient, db.session, name='Nguyên liệu'))
admin.add_view(StockImportView(StockImport, db.session, name='Phiếu nhập kho'))
admin.add_view(ReceiptView(Receipt, db.session, name='Hóa đơn'))
admin.add_view(SettingView(Setting, db.session, name='Quy định'))
admin.add_view(UserView(User, db.session, name='Tài khoản'))
admin.add_view(StatsView(name='Thống kê'))
admin.add_view(LogoutView(name='Đăng xuất'))
