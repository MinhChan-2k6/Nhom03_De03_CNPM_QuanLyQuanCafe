from flask import abort
from flask_admin import Admin, AdminIndexView, expose

from eapp import app


class MyAdminIndexView(AdminIndexView):
    @expose("/")
    def index(self):
        # Chỉ mở trang quản trị sau khi triển khai phân quyền ở P03.
        abort(403)


admin = Admin(app, name="Quản lý quán cafe", index_view=MyAdminIndexView())
