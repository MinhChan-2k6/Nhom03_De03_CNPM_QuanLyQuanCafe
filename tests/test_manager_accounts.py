"""Kiểm tra quản lý bằng dữ liệu SQLite riêng; không xóa dữ liệu trên MySQL."""
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, text

from eapp.index import app
from eapp.models import TaiKhoan, NguoiDung


class ManagerAccountsTest(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine("sqlite://")
        self.connection=self.engine.connect()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.connection.close)
        for statement in [
            "PRAGMA foreign_keys=ON",
            "CREATE TABLE nguoi_dung (ma_nd INTEGER PRIMARY KEY,ho_ten TEXT,dien_thoai TEXT)",
            "CREATE TABLE tai_khoan (ma_tk INTEGER PRIMARY KEY,ma_nd INTEGER REFERENCES nguoi_dung(ma_nd),ma_vt TEXT,hoat_dong INTEGER)",
            "CREATE TABLE yeu_cau_goi_mon (ma_yc INTEGER PRIMARY KEY,ma_khach INTEGER REFERENCES nguoi_dung(ma_nd))",
            "CREATE TABLE hoa_don (ma_hd INTEGER PRIMARY KEY,nguoi_lap INTEGER REFERENCES nguoi_dung(ma_nd))",
            "CREATE TABLE vai_tro (ma_vt TEXT,ten_vt TEXT)",
            "CREATE TABLE nguyen_lieu (ten_nl TEXT,ton_hien_tai INTEGER)",
            "CREATE TABLE mon (ma_mon INTEGER PRIMARY KEY,ten_mon TEXT,don_vi TEXT,don_gia INTEGER,dang_ban INTEGER DEFAULT 1,hinh_anh TEXT)",
            "INSERT INTO nguoi_dung VALUES (1,'Manager Test','0901234501'),(2,'Customer Test','0901234502'),(3,'Server Test','0901234503'),(4,'Cashier Test','0901234504')",
            "INSERT INTO tai_khoan VALUES (1,1,'QL',1),(2,2,'KH',1),(3,3,'PV',1),(4,4,'TN',1)",
            "INSERT INTO yeu_cau_goi_mon VALUES (1,2)",
            "INSERT INTO hoa_don VALUES (1,3)",
            "INSERT INTO vai_tro VALUES ('KH','Khách hàng'),('PV','Phục vụ'),('TN','Thu ngân'),('QL','Quản lý')",
            "INSERT INTO mon VALUES (1,'Cà phê test','Ly',25000,1,NULL)",
        ]:
            self.connection.execute(text(statement))
        self.manager=TaiKhoan(ma_tk=1,ma_nd=1,ma_vt="QL",hoat_dong=1,
                             nguoi_dung=NguoiDung(ho_ten="Manager Test"))
        self.client=app.test_client()
        with self.client.session_transaction() as session:
            session.update(_user_id="1",_fresh=True,csrf="manager-token")
        patches=[patch("eapp.dao.active_account",return_value=self.manager),
                 patch("eapp.manager.run",side_effect=self.run_sql),
                 patch("eapp.manager.rule",return_value=None),
                 patch("eapp.manager.db.session.commit"),patch("eapp.manager.db.session.rollback")]
        for mocked in patches:
            mocked.start()
            self.addCleanup(mocked.stop)

    def run_sql(self,query,**args):
        return self.connection.execute(text(query.replace(" FOR UPDATE","")),args)

    def test_each_category_shows_only_its_accounts(self):
        names={"KH":"Customer Test","PV":"Server Test","TN":"Cashier Test","QL":"Manager Test"}
        for role,name in names.items():
            response=self.client.get("/dashboard?tab=users&role="+role)
            self.assertEqual(response.status_code,200)
            html=response.get_data(as_text=True)
            self.assertIn(name,html)
            for other,other_name in names.items():
                if other!=role and other!="QL":
                    self.assertNotIn(other_name,html)
            self.assertEqual(html.count('class="list-row"'),1)

    def test_delete_keeps_customer_orders_and_staff_invoices(self):
        for account_id in (2,3):
            response=self.client.post("/dashboard/delete-account",data=dict(id=account_id,csrf="manager-token"))
            self.assertEqual(response.status_code,200)
            self.assertIsNone(self.run_sql("SELECT 1 FROM tai_khoan WHERE ma_tk=:id",id=account_id).first())
            self.assertIsNotNone(self.run_sql("SELECT 1 FROM nguoi_dung WHERE ma_nd=:id",id=account_id).first())
        self.assertEqual(self.run_sql("SELECT ma_khach FROM yeu_cau_goi_mon").scalar(),2)
        self.assertEqual(self.run_sql("SELECT nguoi_lap FROM hoa_don").scalar(),3)
        self.assertEqual(self.client.post("/dashboard/delete-account",data=dict(id=2,csrf="manager-token")).status_code,400)

    def test_self_delete_and_invalid_csrf_are_rejected(self):
        self.assertEqual(self.client.post("/dashboard/delete-account",data=dict(id=1,csrf="manager-token")).status_code,400)
        self.assertEqual(self.client.post("/dashboard/delete-account",data=dict(id=2,csrf="wrong")).status_code,403)
        self.assertEqual(self.run_sql("SELECT COUNT(*) FROM tai_khoan").scalar(),4)

    def test_non_manager_cannot_delete(self):
        self.manager.ma_vt="PV"
        self.assertEqual(self.client.post("/dashboard/delete-account",data=dict(id=2,csrf="manager-token")).status_code,403)
        self.assertEqual(self.run_sql("SELECT COUNT(*) FROM tai_khoan").scalar(),4)

    def test_rules_no_longer_edit_prices_and_menu_keeps_prices(self):
        rules=self.client.get("/dashboard?tab=rules").get_data(as_text=True)
        self.assertIn("Phí phục vụ",rules)
        self.assertNotIn("Đơn giá món",rules)
        self.assertNotIn("/dashboard/price",rules)
        menu=self.client.get("/dashboard?tab=menu").get_data(as_text=True)
        self.assertIn("Cà phê test",menu)
        self.assertIn("25.000",menu)
        response=self.client.post("/dashboard/price",data=dict(id=1,old=25000,price=1,csrf="manager-token"))
        self.assertEqual(response.status_code,404)
        self.assertEqual(self.run_sql("SELECT don_gia FROM mon").scalar(),25000)
