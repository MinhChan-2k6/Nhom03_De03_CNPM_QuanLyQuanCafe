"""Kiểm tra chỉ đọc trên MySQL sau khi chạy models.py."""
import os
import unittest

from sqlalchemy import inspect, text
from sqlalchemy.orm import configure_mappers
from eapp import app, db, models


@unittest.skipUnless(os.getenv("TEST_MYSQL") == "1", "Cần TEST_MYSQL=1")
class SchemaTest(unittest.TestCase):
    def test_schema(self):
        configure_mappers()
        with app.app_context():
            inspector = inspect(db.engine)
            tables = db.metadata.tables
            self.assertEqual(set(tables), set(inspector.get_table_names()))
            for name, table in tables.items():
                self.assertEqual(inspector.get_table_options(name)["mysql_collate"], "utf8mb4_0900_as_ci")
                columns = inspector.get_columns(name)
                self.assertEqual([c["name"] for c in columns], list(table.columns.keys()))
                for c in columns:
                    model = table.c[c["name"]]
                    self.assertEqual(model.nullable, c["nullable"], model)
                    self.assertEqual(str(model.type.compile(db.engine.dialect)),
                                     str(c["type"].compile(db.engine.dialect)).removesuffix(" COLLATE utf8mb4_0900_as_ci"), model)
                self.assertEqual(list(table.primary_key.columns.keys()),
                                 inspector.get_pk_constraint(name)["constrained_columns"])
                self.assertEqual({k.name for k in table.foreign_keys},
                                 {k["name"] for k in inspector.get_foreign_keys(name)})
                db.session.execute(table.select().limit(1)).all()
            roles = db.session.scalars(text("SELECT ma_vt FROM vai_tro")).all()
            self.assertTrue({"KH", "PV", "TN", "QL"}.issubset(roles))
