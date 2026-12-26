-- QUẢN LÝ QUÁN CÀ PHÊ | MySQL Server 8.4 / MySQL Workbench
-- Mở file trong kết nối MySQL, bỏ chọn văn bản, chạy toàn bộ bằng Ctrl+Shift+Enter.
-- Dành cho schema mới. Không xóa dữ liệu. Chạy lại không thay cấu trúc bảng cũ.
-- Không dùng để nâng cấp một schema khác có trùng tên. DDL tự commit.
-- Tiền: đồng. Phí: 500 điểm cơ bản = 5%. Lượng kho: 1000 = 1 đơn vị.
-- Ngày giờ lưu theo giờ Việt Nam. Không tạo tài khoản hay giao dịch mẫu.
SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS QuanLyCafe CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_ci;
USE QuanLyCafe;

-- 1. Bảng, khóa chính, khóa ngoại, ràng buộc và chỉ mục

CREATE TABLE IF NOT EXISTS vai_tro (
    ma_vt VARCHAR(8) NOT NULL,
    ten_vt VARCHAR(50) NOT NULL,
    PRIMARY KEY (ma_vt),
    UNIQUE KEY uq_ten_vt (ten_vt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS nguoi_dung (
    ma_nd BIGINT NOT NULL AUTO_INCREMENT,
    ho_ten VARCHAR(150) NOT NULL,
    dien_thoai VARCHAR(20) NULL,
    PRIMARY KEY (ma_nd),
    CHECK (CHAR_LENGTH(TRIM(ho_ten)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS tai_khoan (
    ma_tk BIGINT NOT NULL AUTO_INCREMENT,
    ma_nd BIGINT NOT NULL,
    ma_vt VARCHAR(8) NOT NULL,
    ten_dang_nhap VARCHAR(80) NOT NULL,
    mat_khau_bam VARCHAR(255) NOT NULL,
    hoat_dong TINYINT NOT NULL DEFAULT 1,
    PRIMARY KEY (ma_tk),
    KEY ix_tk_vt (ma_vt),
    UNIQUE KEY uq_ten_dang_nhap (ten_dang_nhap),
    UNIQUE KEY uq_ma_nd (ma_nd),
    CONSTRAINT fk_tai_khoan_ma_vt FOREIGN KEY (ma_vt) REFERENCES vai_tro (ma_vt),
    CONSTRAINT fk_tai_khoan_ma_nd FOREIGN KEY (ma_nd) REFERENCES nguoi_dung (ma_nd),
    CHECK (CHAR_LENGTH(TRIM(ten_dang_nhap)) > 0),
    CHECK (CHAR_LENGTH(TRIM(mat_khau_bam)) > 0),
    CHECK (hoat_dong IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS mon (
    ma_mon BIGINT NOT NULL AUTO_INCREMENT,
    ten_mon VARCHAR(160) NOT NULL,
    don_vi VARCHAR(32) NOT NULL,
    don_gia BIGINT NOT NULL,
    dang_ban TINYINT NOT NULL DEFAULT 1,
    hinh_anh VARCHAR(80) NULL,
    PRIMARY KEY (ma_mon),
    CHECK (CHAR_LENGTH(TRIM(ten_mon)) > 0),
    CHECK (CHAR_LENGTH(TRIM(don_vi)) > 0),
    CHECK (don_gia >= 0),
    CHECK (dang_ban IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS nguyen_lieu (
    ma_nl BIGINT NOT NULL AUTO_INCREMENT,
    ten_nl VARCHAR(160) NOT NULL,
    don_vi VARCHAR(32) NOT NULL,
    ton_hien_tai BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (ma_nl),
    UNIQUE KEY uq_ten_nl (ten_nl, don_vi),
    CHECK (CHAR_LENGTH(TRIM(ten_nl)) > 0),
    CHECK (CHAR_LENGTH(TRIM(don_vi)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS dinh_muc (
    ma_mon BIGINT NOT NULL,
    ma_nl BIGINT NOT NULL,
    luong_mot_phan BIGINT NOT NULL,
    PRIMARY KEY (ma_mon, ma_nl),
    KEY ix_dm_nl (ma_nl),
    CONSTRAINT fk_dinh_muc_ma_nl FOREIGN KEY (ma_nl) REFERENCES nguyen_lieu (ma_nl),
    CONSTRAINT fk_dinh_muc_ma_mon FOREIGN KEY (ma_mon) REFERENCES mon (ma_mon),
    CHECK (luong_mot_phan > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS quy_dinh_phi (
    ma_qd BIGINT NOT NULL AUTO_INCREMENT,
    ty_le_bp INT NOT NULL DEFAULT 500,
    hieu_luc_tu DATETIME NOT NULL,
    PRIMARY KEY (ma_qd),
    UNIQUE KEY uq_hieu_luc_tu (hieu_luc_tu),
    CHECK (ty_le_bp >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS yeu_cau_goi_mon (
    ma_yc BIGINT NOT NULL AUTO_INCREMENT,
    ma_khach BIGINT NULL,
    hinh_thuc ENUM('ONLINE','TAI_QUAN') NOT NULL,
    luc_tao DATETIME NOT NULL,
    PRIMARY KEY (ma_yc),
    KEY ix_yc_kh (ma_khach),
    CONSTRAINT fk_yeu_cau_goi_mon_ma_khach FOREIGN KEY (ma_khach) REFERENCES nguoi_dung (ma_nd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS ct_yeu_cau (
    ma_yc BIGINT NOT NULL,
    stt INT NOT NULL,
    ma_mon BIGINT NOT NULL,
    so_luong INT NOT NULL,
    PRIMARY KEY (ma_yc, stt),
    KEY ix_yc_mon (ma_mon),
    CONSTRAINT fk_ct_yeu_cau_ma_mon FOREIGN KEY (ma_mon) REFERENCES mon (ma_mon),
    CONSTRAINT fk_ct_yeu_cau_ma_yc FOREIGN KEY (ma_yc) REFERENCES yeu_cau_goi_mon (ma_yc) ON DELETE CASCADE,
    CHECK (stt > 0),
    CHECK (so_luong > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS hoa_don (
    ma_hd BIGINT NOT NULL AUTO_INCREMENT,
    ma_yc BIGINT NOT NULL,
    nguoi_lap BIGINT NOT NULL,
    ma_qd BIGINT NOT NULL,
    luc_lap DATETIME NOT NULL,
    luc_gui DATETIME NULL,
    trang_thai ENUM('CHO','DA_THU','DA_HUY') NOT NULL DEFAULT 'CHO',
    nguoi_xu_ly BIGINT NULL,
    luc_xu_ly DATETIME NULL,
    PRIMARY KEY (ma_hd),
    KEY ix_hd_cho (trang_thai, luc_gui),
    KEY ix_hd_thu (trang_thai, luc_xu_ly),
    UNIQUE KEY uq_ma_yc (ma_yc),
    CONSTRAINT fk_hoa_don_nguoi_xu_ly FOREIGN KEY (nguoi_xu_ly) REFERENCES nguoi_dung (ma_nd),
    CONSTRAINT fk_hoa_don_ma_qd FOREIGN KEY (ma_qd) REFERENCES quy_dinh_phi (ma_qd),
    CONSTRAINT fk_hoa_don_nguoi_lap FOREIGN KEY (nguoi_lap) REFERENCES nguoi_dung (ma_nd),
    CONSTRAINT fk_hoa_don_ma_yc FOREIGN KEY (ma_yc) REFERENCES yeu_cau_goi_mon (ma_yc),
    CHECK (luc_gui IS NULL OR luc_gui >= luc_lap),
    CHECK (luc_xu_ly IS NULL OR luc_xu_ly >= luc_lap),
    CHECK ((trang_thai='CHO' AND nguoi_xu_ly IS NULL AND luc_xu_ly IS NULL) OR (trang_thai IN ('DA_THU','DA_HUY') AND nguoi_xu_ly IS NOT NULL AND luc_xu_ly IS NOT NULL)),
    CHECK (trang_thai <> 'DA_THU' OR (luc_gui IS NOT NULL AND luc_xu_ly >= luc_gui))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS ct_hoa_don (
    ma_hd BIGINT NOT NULL,
    stt INT NOT NULL,
    ma_mon BIGINT NOT NULL,
    ten_mon VARCHAR(160) NOT NULL,
    don_vi VARCHAR(32) NOT NULL,
    don_gia BIGINT NOT NULL,
    so_luong INT NOT NULL,
    PRIMARY KEY (ma_hd, stt),
    KEY ix_hd_mon (ma_mon),
    CONSTRAINT fk_ct_hoa_don_ma_mon FOREIGN KEY (ma_mon) REFERENCES mon (ma_mon),
    CONSTRAINT fk_ct_hoa_don_ma_hd FOREIGN KEY (ma_hd) REFERENCES hoa_don (ma_hd),
    CHECK (stt BETWEEN 1 AND 10),
    CHECK (CHAR_LENGTH(TRIM(ten_mon)) > 0),
    CHECK (CHAR_LENGTH(TRIM(don_vi)) > 0),
    CHECK (don_gia >= 0),
    CHECK (so_luong > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS ct_xuat (
    ma_hd BIGINT NOT NULL,
    ma_nl BIGINT NOT NULL,
    luong_tru BIGINT NOT NULL,
    PRIMARY KEY (ma_hd, ma_nl),
    KEY ix_xuat_nl (ma_nl, ma_hd),
    CONSTRAINT fk_ct_xuat_ma_nl FOREIGN KEY (ma_nl) REFERENCES nguyen_lieu (ma_nl),
    CONSTRAINT fk_ct_xuat_ma_hd FOREIGN KEY (ma_hd) REFERENCES hoa_don (ma_hd),
    CHECK (luong_tru > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS phieu_nhap (
    ma_pn BIGINT NOT NULL AUTO_INCREMENT,
    nguoi_lap BIGINT NOT NULL,
    ngay_nhap DATE NOT NULL,
    PRIMARY KEY (ma_pn),
    KEY ix_pn_ngay (ngay_nhap),
    CONSTRAINT fk_phieu_nhap_nguoi_lap FOREIGN KEY (nguoi_lap) REFERENCES nguoi_dung (ma_nd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS ct_phieu_nhap (
    ma_pn BIGINT NOT NULL,
    stt INT NOT NULL,
    ma_nl BIGINT NOT NULL,
    luong_nhap BIGINT NOT NULL,
    PRIMARY KEY (ma_pn, stt),
    KEY ix_nhap_nl (ma_nl, ma_pn),
    CONSTRAINT fk_ct_phieu_nhap_ma_nl FOREIGN KEY (ma_nl) REFERENCES nguyen_lieu (ma_nl),
    CONSTRAINT fk_ct_phieu_nhap_ma_pn FOREIGN KEY (ma_pn) REFERENCES phieu_nhap (ma_pn),
    CHECK (stt > 0),
    CHECK (luong_nhap > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS ton_kho_ngay (
    ma_nl BIGINT NOT NULL,
    ngay DATE NOT NULL,
    ton_dau BIGINT NOT NULL,
    tong_nhap BIGINT NOT NULL,
    tong_xuat BIGINT NOT NULL,
    ton_cuoi BIGINT GENERATED ALWAYS AS (ton_dau + tong_nhap - tong_xuat) STORED,
    PRIMARY KEY (ma_nl, ngay),
    KEY ix_ton_ngay (ngay),
    CONSTRAINT fk_ton_kho_ngay_ma_nl FOREIGN KEY (ma_nl) REFERENCES nguyen_lieu (ma_nl),
    CHECK (tong_nhap >= 0),
    CHECK (tong_xuat >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

CREATE TABLE IF NOT EXISTS xu_ly_don (
    ma_yc BIGINT NOT NULL PRIMARY KEY,
    chu_phien VARCHAR(64) NOT NULL,
    tinh_trang VARCHAR(16) NOT NULL,
    han_duyet DATETIME NULL,
    tham_chieu VARCHAR(40) NULL UNIQUE,
    ma_gd VARCHAR(40) NULL UNIQUE,
    luc_tra DATETIME NULL,
    da_huy_boi BIGINT NULL,
    bat_dau DATETIME NULL,
    ip VARCHAR(45) NULL,
    CONSTRAINT fk_xld_yc FOREIGN KEY (ma_yc) REFERENCES yeu_cau_goi_mon(ma_yc),
    CONSTRAINT fk_xld_nv FOREIGN KEY (da_huy_boi) REFERENCES nguoi_dung(ma_nd)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_ci;

-- 2. Dữ liệu khởi tạo. Giữ nguyên phiên bản phí nếu đã có.
INSERT INTO vai_tro (ma_vt,ten_vt) VALUES
 ('KH','Khách hàng'),('PV','Nhân viên phục vụ'),('TN','Thu ngân'),('QL','Quản lý')
 ON DUPLICATE KEY UPDATE ma_vt = vai_tro.ma_vt;
INSERT INTO quy_dinh_phi (ty_le_bp,hieu_luc_tu)
 SELECT 500,'1970-01-01 00:00:00' WHERE NOT EXISTS (SELECT 1 FROM quy_dinh_phi);

-- 3. Các khung nhìn. Ngày thu tiền là ngày ghi nhận doanh thu.
CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_bien_dong AS
 SELECT p.ngay_nhap ngay,c.ma_nl,c.luong_nhap nhap,0 xuat FROM phieu_nhap p JOIN ct_phieu_nhap c USING(ma_pn)
 UNION ALL SELECT date(h.luc_xu_ly),x.ma_nl,0,x.luong_tru FROM ct_xuat x JOIN hoa_don h USING(ma_hd);

CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_canh_bao AS SELECT t.ngay,n.ma_nl,n.ten_nl,t.ton_cuoi,n.don_vi
 FROM ton_kho_ngay t JOIN nguyen_lieu n USING(ma_nl) WHERE t.ton_cuoi<5000;

CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_hoa_don AS
 WITH s AS (SELECT ma_hd,sum(so_luong*don_gia) tien_mon FROM ct_hoa_don GROUP BY ma_hd),
 f AS (SELECT h.*,s.tien_mon,q.ty_le_bp,ROUND(s.tien_mon*q.ty_le_bp/10000,0) tien_phi
 FROM hoa_don h JOIN s USING(ma_hd) JOIN quy_dinh_phi q USING(ma_qd))
 SELECT f.*,tien_mon+tien_phi tong_thanh_toan FROM f;

CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_cho AS SELECT * FROM v_hoa_don WHERE trang_thai='CHO' AND luc_gui IS NOT NULL;

CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_doanh_thu_ngay AS SELECT date(luc_xu_ly) ngay,sum(tong_thanh_toan) doanh_thu
 FROM v_hoa_don WHERE trang_thai='DA_THU' GROUP BY 1;

CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_doanh_thu_thang AS SELECT substr(ngay,1,7) thang,sum(doanh_thu) doanh_thu FROM v_doanh_thu_ngay GROUP BY 1;

CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_ban_chay AS
 WITH s AS (SELECT substr(h.luc_xu_ly,1,7) thang,c.ma_mon,sum(c.so_luong) sl FROM hoa_don h
 JOIN ct_hoa_don c USING(ma_hd) WHERE h.trang_thai='DA_THU' GROUP BY 1,2),
 r AS (SELECT *,max(sl) OVER(PARTITION BY thang) top_sl,sum(sl) OVER(PARTITION BY thang) tong FROM s)
 SELECT thang,ma_mon,sl,round(100.0*sl/tong,2) ty_le_phan_tram FROM r WHERE sl=top_sl;

-- 4. Bảo vệ dữ liệu đã lưu. Không cập nhật hoặc xóa chứng từ trực tiếp.
DELIMITER $$
CREATE TRIGGER IF NOT EXISTS cam_DELETE_hoa_don BEFORE DELETE ON hoa_don
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_UPDATE_ct_hoa_don BEFORE UPDATE ON ct_hoa_don
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_DELETE_ct_hoa_don BEFORE DELETE ON ct_hoa_don
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_UPDATE_phieu_nhap BEFORE UPDATE ON phieu_nhap
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_DELETE_phieu_nhap BEFORE DELETE ON phieu_nhap
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_UPDATE_ct_phieu_nhap BEFORE UPDATE ON ct_phieu_nhap
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_DELETE_ct_phieu_nhap BEFORE DELETE ON ct_phieu_nhap
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_UPDATE_ct_xuat BEFORE UPDATE ON ct_xuat
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_DELETE_ct_xuat BEFORE DELETE ON ct_xuat
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_UPDATE_ton_kho_ngay BEFORE UPDATE ON ton_kho_ngay
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_DELETE_ton_kho_ngay BEFORE DELETE ON ton_kho_ngay
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_UPDATE_quy_dinh_phi BEFORE UPDATE ON quy_dinh_phi
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$
CREATE TRIGGER IF NOT EXISTS cam_DELETE_quy_dinh_phi BEFORE DELETE ON quy_dinh_phi
FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Không được sửa hoặc xóa dữ liệu đã ghi nhận'$$

CREATE TRIGGER IF NOT EXISTS lap_hd BEFORE INSERT ON hoa_don
FOR EACH ROW
BEGIN
 IF NEW.trang_thai<>'CHO' OR NEW.luc_gui IS NOT NULL
    OR NEW.luc_lap < (SELECT luc_tao FROM yeu_cau_goi_mon WHERE ma_yc=NEW.ma_yc)
    OR NOT (NEW.ma_qd <=> (SELECT ma_qd FROM quy_dinh_phi WHERE hieu_luc_tu<=NEW.luc_lap ORDER BY hieu_luc_tu DESC LIMIT 1))
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Kiểm tra yêu cầu, thời điểm lập hoặc phiên bản phí'; END IF;
END$$

CREATE TRIGGER IF NOT EXISTS kiem_tra_dong_hd BEFORE INSERT ON ct_hoa_don
FOR EACH ROW
BEGIN
 IF NOT EXISTS(SELECT 1 FROM hoa_don WHERE ma_hd=NEW.ma_hd AND luc_gui IS NULL AND trang_thai='CHO')
 OR NOT EXISTS(SELECT 1 FROM mon WHERE ma_mon=NEW.ma_mon AND dang_ban=1
 AND don_gia=NEW.don_gia AND ten_mon=NEW.ten_mon AND don_vi=NEW.don_vi)
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hóa đơn đã gửi hoặc thông tin món không hợp lệ'; END IF;
END$$

CREATE TRIGGER IF NOT EXISTS khoa_hd BEFORE UPDATE ON hoa_don
FOR EACH ROW
BEGIN
 IF OLD.trang_thai<>'CHO' OR NEW.ma_hd<>OLD.ma_hd OR NEW.ma_yc<>OLD.ma_yc
 OR NEW.nguoi_lap<>OLD.nguoi_lap OR NEW.ma_qd<>OLD.ma_qd OR NEW.luc_lap<>OLD.luc_lap
 OR (OLD.luc_gui IS NOT NULL AND NOT (NEW.luc_gui <=> OLD.luc_gui))
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hóa đơn đã xử lý hoặc thay đổi thông tin gốc'; END IF;
 IF NOT EXISTS(SELECT 1 FROM ct_hoa_don WHERE ma_hd=NEW.ma_hd)
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hóa đơn trống'; END IF;
END$$

CREATE TRIGGER IF NOT EXISTS nhap_kho AFTER INSERT ON ct_phieu_nhap
FOR EACH ROW
BEGIN
 DECLARE v_ngay DATE;
 SELECT ngay_nhap INTO v_ngay FROM phieu_nhap WHERE ma_pn=NEW.ma_pn;
 UPDATE nguyen_lieu SET ton_hien_tai=ton_hien_tai+NEW.luong_nhap WHERE ma_nl=NEW.ma_nl;
 IF EXISTS(SELECT 1 FROM ton_kho_ngay WHERE ma_nl=NEW.ma_nl AND ngay>=v_ngay FOR SHARE)
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Ngày nhập đã chốt kho'; END IF;
END$$

CREATE TRIGGER IF NOT EXISTS thu_tien AFTER UPDATE ON hoa_don
FOR EACH ROW
BEGIN
 IF NEW.trang_thai='DA_THU' THEN
  IF EXISTS(SELECT 1 FROM ct_hoa_don c WHERE c.ma_hd=NEW.ma_hd AND
   NOT EXISTS(SELECT 1 FROM dinh_muc d WHERE d.ma_mon=c.ma_mon))
  THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Món chưa có định mức'; END IF;
  INSERT INTO ct_xuat(ma_hd,ma_nl,luong_tru)
    SELECT NEW.ma_hd,d.ma_nl,SUM(c.so_luong*d.luong_mot_phan)
    FROM ct_hoa_don c JOIN dinh_muc d ON c.ma_mon=d.ma_mon
    WHERE c.ma_hd=NEW.ma_hd GROUP BY d.ma_nl ORDER BY d.ma_nl;
 END IF;
END$$

CREATE TRIGGER IF NOT EXISTS xuat_kho AFTER INSERT ON ct_xuat
FOR EACH ROW
BEGIN
 DECLARE v_ngay DATE;
 SELECT DATE(luc_xu_ly) INTO v_ngay FROM hoa_don WHERE ma_hd=NEW.ma_hd AND trang_thai='DA_THU';
 IF v_ngay IS NULL OR NOT (NEW.luong_tru <=> (SELECT SUM(c.so_luong*d.luong_mot_phan)
 FROM ct_hoa_don c JOIN dinh_muc d ON d.ma_mon=c.ma_mon WHERE c.ma_hd=NEW.ma_hd AND d.ma_nl=NEW.ma_nl))
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Xuất kho không hợp lệ'; END IF;
 UPDATE nguyen_lieu SET ton_hien_tai=ton_hien_tai-NEW.luong_tru WHERE ma_nl=NEW.ma_nl;
 IF EXISTS(SELECT 1 FROM ton_kho_ngay WHERE ma_nl=NEW.ma_nl AND ngay>=v_ngay FOR SHARE)
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Ngày xuất đã chốt kho'; END IF;
END$$

DROP TRIGGER IF EXISTS chot_kho$$
CREATE TRIGGER chot_kho BEFORE INSERT ON ton_kho_ngay
FOR EACH ROW
BEGIN
 DECLARE v_ton BIGINT;
 DECLARE v_prev DATE;
 DECLARE v_start DECIMAL(30,0);
 DECLARE v_after DECIMAL(30,0);
 SELECT ton_hien_tai INTO v_ton FROM nguyen_lieu WHERE ma_nl=NEW.ma_nl FOR UPDATE;
 SELECT MAX(ngay) INTO v_prev FROM ton_kho_ngay WHERE ma_nl=NEW.ma_nl AND ngay<NEW.ngay;
 SET v_start=COALESCE((SELECT ton_cuoi FROM ton_kho_ngay WHERE ma_nl=NEW.ma_nl AND ngay=v_prev),0)
 + COALESCE((SELECT SUM(nhap-xuat) FROM v_bien_dong WHERE ma_nl=NEW.ma_nl
   AND (v_prev IS NULL OR ngay>v_prev) AND ngay<NEW.ngay),0);
 SELECT COALESCE(SUM(nhap-xuat),0) INTO v_after FROM v_bien_dong
   WHERE ma_nl=NEW.ma_nl AND ngay>NEW.ngay;
 IF NEW.ngay>DATE(UTC_TIMESTAMP()+INTERVAL 7 HOUR)
 OR NEW.ton_dau<>v_start
 OR NEW.tong_nhap<>(SELECT COALESCE(SUM(nhap),0) FROM v_bien_dong WHERE ma_nl=NEW.ma_nl AND ngay=NEW.ngay)
 OR NEW.tong_xuat<>(SELECT COALESCE(SUM(xuat),0) FROM v_bien_dong WHERE ma_nl=NEW.ma_nl AND ngay=NEW.ngay)
 OR NEW.ton_dau+NEW.tong_nhap-NEW.tong_xuat<>v_ton-v_after
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Số liệu chốt kho không khớp hoặc ngày không hợp lệ'; END IF;
END$$

-- 5. Dùng CALL thay vì INSERT trực tiếp vào đầu và dòng chứng từ.
-- Mỗi thủ tục sở hữu giao dịch riêng. Không gọi trong giao dịch đang mở.
-- Chỉ cấp EXECUTE cho chức năng lập chứng từ, không cấp DML trực tiếp cho ứng dụng.
CREATE PROCEDURE IF NOT EXISTS sp_nhap_kho(IN p_ql BIGINT, IN p_ngay DATE, IN p_dong JSON)
BEGIN
 DECLARE v_pn BIGINT;
 DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
 START TRANSACTION;
 IF p_dong IS NULL OR JSON_TYPE(p_dong)<>'ARRAY' OR JSON_LENGTH(p_dong)=0
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Phiếu nhập phải có ít nhất một dòng'; END IF;
 INSERT INTO phieu_nhap(nguoi_lap,ngay_nhap) VALUES(p_ql,p_ngay);
 SET v_pn=LAST_INSERT_ID();
 INSERT INTO ct_phieu_nhap(ma_pn,stt,ma_nl,luong_nhap)
 SELECT v_pn,j.i,j.nl,j.sl FROM JSON_TABLE(p_dong,'$[*]' COLUMNS(
  i FOR ORDINALITY, nl BIGINT PATH '$.ma_nl' ERROR ON EMPTY ERROR ON ERROR,
  sl BIGINT PATH '$.luong_nhap' ERROR ON EMPTY ERROR ON ERROR)) AS j;
 COMMIT;
 SELECT v_pn AS ma_pn;
END$$

CREATE PROCEDURE IF NOT EXISTS sp_lap_hoa_don(IN p_yc BIGINT, IN p_nv BIGINT, IN p_luc DATETIME, IN p_dong JSON)
BEGIN
 DECLARE v_hd BIGINT;
 DECLARE v_qd BIGINT;
 DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
 START TRANSACTION;
 IF p_dong IS NULL OR JSON_TYPE(p_dong)<>'ARRAY' OR JSON_LENGTH(p_dong) NOT BETWEEN 1 AND 10
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Hóa đơn cần 1 đến 10 dòng'; END IF;
 SELECT ma_qd INTO v_qd FROM quy_dinh_phi WHERE hieu_luc_tu<=p_luc ORDER BY hieu_luc_tu DESC LIMIT 1 FOR SHARE;
 INSERT INTO hoa_don(ma_yc,nguoi_lap,ma_qd,luc_lap) VALUES(p_yc,p_nv,v_qd,p_luc);
 SET v_hd=LAST_INSERT_ID();
 INSERT INTO ct_hoa_don(ma_hd,stt,ma_mon,ten_mon,don_vi,don_gia,so_luong)
 SELECT v_hd,j.i,m.ma_mon,m.ten_mon,m.don_vi,m.don_gia,j.sl
 FROM JSON_TABLE(p_dong,'$[*]' COLUMNS(
  i FOR ORDINALITY, mon_id BIGINT PATH '$.ma_mon' ERROR ON EMPTY ERROR ON ERROR,
  sl INT PATH '$.so_luong' ERROR ON EMPTY ERROR ON ERROR)) AS j
 JOIN mon m ON m.ma_mon=j.mon_id WHERE m.dang_ban=1;
 IF ROW_COUNT()<>JSON_LENGTH(p_dong)
 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Có món không tồn tại hoặc ngừng bán'; END IF;
 COMMIT;
 SELECT v_hd AS ma_hd;
END$$
DELIMITER ;

-- Ví dụ dành cho backend, chỉ dùng khi các mã tương ứng đã tồn tại.
-- CALL sp_nhap_kho(3,'2026-01-01','[{"ma_nl":1,"luong_nhap":5100}]');
-- CALL sp_lap_hoa_don(1,1,'2026-01-01 09:01:00','[{"ma_mon":1,"so_luong":2}]');
-- Khi gửi thành công, cập nhật luc_gui. Khi thu tiền, cập nhật trạng thái,
-- nguoi_xu_ly và luc_xu_ly cùng một lệnh. Không tự trừ kho lần nữa.

-- 6. Kết quả mong đợi trên schema mới: 16 bảng, 21 khóa ngoại, 7 view.
SELECT DATABASE() AS ten_csdl,
 (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE') AS so_bang,
 (SELECT COUNT(*) FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE()) AS so_khoa_ngoai,
 (SELECT COUNT(*) FROM information_schema.views WHERE table_schema=DATABASE()) AS so_view,
 (SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema=DATABASE()) AS so_trigger,
 (SELECT COUNT(*) FROM information_schema.routines WHERE routine_schema=DATABASE() AND routine_type='PROCEDURE') AS so_thu_tuc;
