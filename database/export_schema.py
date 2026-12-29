"""Xuất lại SQL cấu trúc MySQL từ models, không truy vấn dữ liệu."""
from pathlib import Path

from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateIndex, CreateTable

from eapp import db, models


def export():
    dialect = mysql.dialect()
    lines = ['-- Chỉ dùng cho MySQL mới. Chạy python run.py sau đó để nạp thực đơn và tài khoản.',
             'CREATE DATABASE IF NOT EXISTS `coffeedb` CHARACTER SET utf8mb4;',
             'USE `coffeedb`;', 'SET NAMES utf8mb4;']
    for table in db.metadata.sorted_tables:
        sql = str(CreateTable(table).compile(dialect=dialect)).strip()
        if 'ENGINE=' not in sql:
            sql += ' ENGINE=InnoDB DEFAULT CHARSET=utf8mb4'
        lines.append(sql + ';')
        for index in sorted(table.indexes, key=lambda x: x.name):
            lines.append(str(CreateIndex(index).compile(dialect=dialect)).strip() + ';')
    Path(__file__).with_name('coffeedb.sql').write_text('\n\n'.join(lines)+'\n',encoding='utf-8')


if __name__ == '__main__':
    export()
