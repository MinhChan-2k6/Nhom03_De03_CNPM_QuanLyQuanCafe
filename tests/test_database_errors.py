import unittest
from unittest.mock import patch

import pymysql
from sqlalchemy.exc import OperationalError, ProgrammingError

from eapp.index import app
from eapp.database import failure_detail


class DatabaseErrorsTest(unittest.TestCase):
    def test_access_denied_diagnostic_omits_sql_and_parameters(self):
        exc=OperationalError("private SQL", {"password":"private-password"},
                             pymysql.err.OperationalError(1045,"private server detail"))
        detail=failure_detail(exc)
        self.assertIn("1045",detail)
        self.assertIn("DB_PASSWORD",detail)
        self.assertNotIn("private",detail)

    def test_schema_error_preserves_cart_and_logs_cause(self):
        exc=ProgrammingError("private SQL", {},pymysql.err.ProgrammingError(1146,"missing table"))
        with app.test_client() as client:
            with client.session_transaction() as session:
                session["cart"]={"1":2}
            with patch("eapp.dao.catalog",side_effect=exc), self.assertLogs(app.logger,level="ERROR") as logs:
                response=client.get("/api/carts")
            self.assertEqual(response.status_code,503)
            self.assertIn("Giỏ hàng vẫn được giữ",response.json["error"])
            self.assertIn("1146",logs.output[0])
            self.assertNotIn("private SQL",logs.output[0])
            with client.session_transaction() as session:
                self.assertEqual(session["cart"],{"1":2})
