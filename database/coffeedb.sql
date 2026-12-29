-- Chỉ dùng cho MySQL mới. Chạy python run.py sau đó để nạp thực đơn và tài khoản.

CREATE DATABASE IF NOT EXISTS `coffeedb` CHARACTER SET utf8mb4;

USE `coffeedb`;

SET NAMES utf8mb4;

CREATE TABLE category (
	name VARCHAR(50) NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE ingredient (
	name VARCHAR(100) NOT NULL, 
	unit VARCHAR(20), 
	quantity NUMERIC(24, 9), 
	min_quantity NUMERIC(24, 9), 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE setting (
	code VARCHAR(50) NOT NULL, 
	value VARCHAR(50) NOT NULL, 
	description VARCHAR(200), 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE user (
	name VARCHAR(50) NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	password VARCHAR(255) NOT NULL, 
	avatar VARCHAR(255), 
	user_role ENUM('ADMIN','STAFF','CASHIER','CUSTOMER'), 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	UNIQUE (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE vnpay_check (
	ref VARCHAR(32) NOT NULL, 
	returned_at DATETIME, 
	return_codes VARCHAR(10), 
	transaction_no VARCHAR(15), 
	query_number VARCHAR(15), 
	ipn_code VARCHAR(2), 
	due_at DATETIME, 
	attempts INTEGER NOT NULL, 
	note VARCHAR(500), 
	PRIMARY KEY (ref)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_vnpay_check_due_at ON vnpay_check (due_at);

CREATE TABLE product (
	name VARCHAR(100) NOT NULL, 
	unit VARCHAR(20), 
	price INTEGER, 
	image VARCHAR(255), 
	active BOOL, 
	category_id INTEGER NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(category_id) REFERENCES category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE profile_image (
	user_id INTEGER NOT NULL, 
	data MEDIUMBLOB NOT NULL, 
	PRIMARY KEY (user_id), 
	FOREIGN KEY(user_id) REFERENCES user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE receipt (
	created_date DATETIME, 
	channel ENUM('IN_PLACE','ONLINE'), 
	status ENUM('PENDING','PAID','CANCEL','WAITING'), 
	customer_name VARCHAR(100), 
	table_no INTEGER, 
	subtotal INTEGER, 
	fee_percent FLOAT, 
	fee_amount INTEGER, 
	total FLOAT, 
	paid_date DATETIME, 
	user_id INTEGER, 
	cashier_id INTEGER, 
	customer_id INTEGER, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES user (id), 
	FOREIGN KEY(cashier_id) REFERENCES user (id), 
	FOREIGN KEY(customer_id) REFERENCES user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE stock_day (
	day DATE NOT NULL, 
	ingredient_id INTEGER NOT NULL, 
	opening NUMERIC(24, 9) NOT NULL, 
	incoming NUMERIC(24, 9) NOT NULL, 
	outgoing NUMERIC(24, 9) NOT NULL, 
	actual NUMERIC(24, 9) NOT NULL, 
	closed_at DATETIME, 
	PRIMARY KEY (day, ingredient_id), 
	FOREIGN KEY(ingredient_id) REFERENCES ingredient (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE stock_import (
	ingredient_id INTEGER NOT NULL, 
	quantity NUMERIC(24, 9) NOT NULL, 
	import_date DATE NOT NULL, 
	user_id INTEGER, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ingredient_id) REFERENCES ingredient (id), 
	FOREIGN KEY(user_id) REFERENCES user (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE payment_attempt (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	receipt_id INTEGER NOT NULL, 
	cashier_id INTEGER NOT NULL, 
	method VARCHAR(12) NOT NULL, 
	state VARCHAR(12) NOT NULL, 
	amount BIGINT NOT NULL, 
	tendered BIGINT, 
	ref VARCHAR(32) NOT NULL, 
	ticket VARCHAR(64), 
	terminal VARCHAR(8), 
	txn VARCHAR(20), 
	created DATETIME NOT NULL, 
	started DATETIME, 
	checked DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(receipt_id) REFERENCES receipt (id), 
	FOREIGN KEY(cashier_id) REFERENCES user (id), 
	UNIQUE (ref), 
	UNIQUE (ticket), 
	UNIQUE (txn)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_payment_attempt_receipt_id ON payment_attempt (receipt_id);

CREATE TABLE receipt_details (
	receipt_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	quantity INTEGER, 
	unit_price INTEGER, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(receipt_id) REFERENCES receipt (id), 
	FOREIGN KEY(product_id) REFERENCES product (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE recipe (
	product_id INTEGER NOT NULL, 
	ingredient_id INTEGER NOT NULL, 
	quantity NUMERIC(24, 9) NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_recipe_product_ingredient UNIQUE (product_id, ingredient_id), 
	FOREIGN KEY(product_id) REFERENCES product (id), 
	FOREIGN KEY(ingredient_id) REFERENCES ingredient (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE staff_decision (
	receipt_id INTEGER NOT NULL, 
	reason VARCHAR(300), 
	draft_id VARCHAR(64), 
	PRIMARY KEY (receipt_id), 
	FOREIGN KEY(receipt_id) REFERENCES receipt (id), 
	UNIQUE (draft_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE stock_adjustment (
	day DATE NOT NULL, 
	ingredient_id INTEGER NOT NULL, 
	ingredient_name VARCHAR(100) NOT NULL, 
	unit VARCHAR(20) NOT NULL, 
	expected_before NUMERIC(26, 9) NOT NULL, 
	actual_before NUMERIC(24, 9) NOT NULL, 
	counted NUMERIC(24, 9) NOT NULL, 
	reason VARCHAR(300) NOT NULL, 
	user_id INTEGER NOT NULL, 
	manager VARCHAR(50) NOT NULL, 
	created_at DATETIME NOT NULL, 
	id INTEGER NOT NULL AUTO_INCREMENT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(day, ingredient_id) REFERENCES stock_day (day, ingredient_id), 
	FOREIGN KEY(user_id) REFERENCES user (id)
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE INDEX ix_stock_adjustment_day_item ON stock_adjustment (day, ingredient_id);

CREATE TABLE stock_allocation (
	receipt_id INTEGER NOT NULL, 
	ingredient_id INTEGER NOT NULL, 
	quantity NUMERIC(24, 9) NOT NULL, 
	state VARCHAR(10) NOT NULL, 
	used_on DATE, 
	PRIMARY KEY (receipt_id, ingredient_id), 
	FOREIGN KEY(receipt_id) REFERENCES receipt (id), 
	FOREIGN KEY(ingredient_id) REFERENCES ingredient (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_stock_allocation_state ON stock_allocation (state);
