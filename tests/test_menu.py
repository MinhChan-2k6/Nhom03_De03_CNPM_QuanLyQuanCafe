import unittest
from unittest.mock import patch

from eapp.index import app
from eapp.models import TaiKhoan


class MenuTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as s:
            self.headers = {"X-CSRF-Token": s["csrf"]}
        self.items = [dict(id=i, price=25000) for i in range(1, 12)]
        mock = patch("eapp.dao.catalog", return_value=(self.items, 500))
        mock.start()
        self.addCleanup(mock.stop)

    def add(self, key, qty=1):
        return self.client.post("/api/carts", json=dict(id=key, quantity=qty, price=1),
                                headers=self.headers)

    def test_cart(self):
        self.assertEqual(self.add(1).json["total"], 26250)
        self.assertEqual(self.add(1).json["count"], 2)
        self.assertEqual(self.client.put("/api/carts/1", json=dict(quantity=3),
                                         headers=self.headers).json["total"], 78750)
        self.assertEqual(self.client.delete("/api/carts/1", headers=self.headers).json["count"], 0)

    def test_invalid(self):
        self.assertEqual(self.client.post("/api/carts", json=dict(id=1)).status_code, 403)
        for qty in (0, -1, 3.5, True, "3"):
            self.assertEqual(self.add(1, qty).status_code, 400)
        self.assertEqual(self.add(18).status_code, 409)

    def test_limit(self):
        for key in range(1, 11):
            self.assertEqual(self.add(key).status_code, 200)
        self.assertEqual(self.add(11).status_code, 400)
        self.assertEqual(self.add(1).json["count"], 11)

    @patch("eapp.dao.save_request", return_value=39)
    def test_send(self, save):
        self.add(1)
        data = dict(mode="TAI_QUAN", total=0)
        post = lambda: self.client.post("/api/orders", json=data, headers=self.headers)
        self.assertEqual(post().status_code, 409)
        data["total"] = 26250
        self.assertEqual(post().status_code, 201)
        self.assertEqual(post().status_code, 400)
        save.assert_called_once()

    @patch("eapp.dao.save_request")
    def test_guest_online_requires_login_and_keeps_cart(self, save):
        self.add(1)
        response=self.client.post("/api/orders",json=dict(mode="ONLINE",total=26250),headers=self.headers)
        self.assertEqual(response.status_code,401)
        self.assertEqual(response.json["login_url"],"/login?checkout=online")
        save.assert_not_called()
        with self.client.session_transaction() as session:
            self.assertEqual(session["cart"],{"1":1})

    @patch("eapp.dao.save_request",return_value=40)
    def test_customer_online_after_login_keeps_cart_and_owner(self, save):
        self.add(1)
        with self.client.session_transaction() as session:
            session["order_owner"]="guest-owner"
        self.client.get("/login?checkout=online")
        account=TaiKhoan(ma_tk=8,ma_nd=12,ma_vt="KH",hoat_dong=1)
        with patch("eapp.dao.authenticate",return_value=account):
            response=self.client.post("/login",data=dict(phone="0901234567",password="password",csrf=self.headers["X-CSRF-Token"]))
        self.assertEqual(response.location,"/menu?checkout=online")
        with self.client.session_transaction() as session:
            self.assertEqual(session["cart"],{"1":1})
            self.assertEqual(session["order_owner"],"guest-owner")
            headers={"X-CSRF-Token":session["csrf"]}
        with patch("eapp.dao.active_account",return_value=account):
            response=self.client.post("/api/orders",json=dict(mode="ONLINE",total=26250),headers=headers)
        self.assertEqual(response.status_code,201)
        self.assertEqual(save.call_args.args[0],"ONLINE")
        self.assertEqual(save.call_args.args[2:],(12,"guest-owner"))

    @patch("eapp.dao.save_request")
    def test_employee_cannot_place_online_order(self, save):
        self.add(1)
        with self.client.session_transaction() as session:
            session["_user_id"]="9"
            session["_fresh"]=True
        account=TaiKhoan(ma_tk=9,ma_nd=13,ma_vt="PV",hoat_dong=1)
        with patch("eapp.dao.active_account",return_value=account):
            response=self.client.post("/api/orders",json=dict(mode="ONLINE",total=26250),headers=self.headers)
        self.assertEqual(response.status_code,403)
        save.assert_not_called()
