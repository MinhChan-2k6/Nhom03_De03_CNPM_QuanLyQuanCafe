import unittest
from eapp.index import app


class AppTest(unittest.TestCase):
    def test_home(self):
        with app.test_client() as client:
            response = client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Quản lý quán cafe", response.get_data(as_text=True))

    def test_static(self):
        with app.test_client().get("/static/js/main.js") as response:
            self.assertEqual(response.status_code, 200)

    def test_admin_closed(self):
        self.assertEqual(app.test_client().get("/admin/").status_code, 403)
