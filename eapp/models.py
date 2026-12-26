"""Ánh xạ các bảng MySQL. Chạy python -m eapp.models để khởi tạo."""
from sqlalchemy import (BigInteger, CheckConstraint, Column, Computed, Date,
                        DateTime, ForeignKey, Index, Integer, String, text)
from sqlalchemy.dialects.mysql import ENUM, TINYINT
from sqlalchemy.orm import relationship

from flask_login import UserMixin
from eapp import app, db


OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4",
           "mysql_collate": "utf8mb4_0900_as_ci"}


class VaiTro(db.Model):
    __tablename__ = "vai_tro"
    __table_args__ = (
        Index("uq_ten_vt", "ten_vt", unique=True),
        OPTIONS,
    )

    ma_vt = Column(String(8), primary_key=True)
    ten_vt = Column(String(50), nullable=False)


class NguoiDung(db.Model):
    __tablename__ = "nguoi_dung"
    __table_args__ = (
        CheckConstraint("CHAR_LENGTH(TRIM(ho_ten)) > 0"),
        OPTIONS,
    )

    ma_nd = Column(BigInteger, primary_key=True, autoincrement=True)
    ho_ten = Column(String(150), nullable=False)
    dien_thoai = Column(String(20))


class TaiKhoan(UserMixin, db.Model):
    __tablename__ = "tai_khoan"
    __table_args__ = (
        Index("ix_tk_vt", "ma_vt"),
        Index("uq_ten_dang_nhap", "ten_dang_nhap", unique=True),
        Index("uq_ma_nd", "ma_nd", unique=True),
        CheckConstraint("CHAR_LENGTH(TRIM(ten_dang_nhap)) > 0"),
        CheckConstraint("CHAR_LENGTH(TRIM(mat_khau_bam)) > 0"),
        CheckConstraint("hoat_dong IN (0,1)"),
        OPTIONS,
    )

    ma_tk = Column(BigInteger, primary_key=True, autoincrement=True)
    ma_nd = Column(BigInteger, ForeignKey("nguoi_dung.ma_nd", name="fk_tai_khoan_ma_nd"), nullable=False)
    ma_vt = Column(String(8), ForeignKey("vai_tro.ma_vt", name="fk_tai_khoan_ma_vt"), nullable=False)
    ten_dang_nhap = Column(String(80), nullable=False)
    mat_khau_bam = Column(String(255), nullable=False)
    hoat_dong = Column(TINYINT, nullable=False, server_default=text("1"))

    vai_tro = relationship("VaiTro", foreign_keys=[ma_vt])
    nguoi_dung = relationship("NguoiDung", foreign_keys=[ma_nd])


    def get_id(self):
        return str(self.ma_tk)

    @property
    def is_active(self):
        return bool(self.hoat_dong)


class Mon(db.Model):
    __tablename__ = "mon"
    __table_args__ = (
        CheckConstraint("CHAR_LENGTH(TRIM(ten_mon)) > 0"),
        CheckConstraint("CHAR_LENGTH(TRIM(don_vi)) > 0"),
        CheckConstraint("don_gia >= 0"),
        CheckConstraint("dang_ban IN (0,1)"),
        OPTIONS,
    )

    ma_mon = Column(BigInteger, primary_key=True, autoincrement=True)
    ten_mon = Column(String(160), nullable=False)
    don_vi = Column(String(32), nullable=False)
    don_gia = Column(BigInteger, nullable=False)
    dang_ban = Column(TINYINT, nullable=False, server_default=text("1"))
    hinh_anh = Column(String(80))


class NguyenLieu(db.Model):
    __tablename__ = "nguyen_lieu"
    __table_args__ = (
        Index("uq_ten_nl", "ten_nl", "don_vi", unique=True),
        CheckConstraint("CHAR_LENGTH(TRIM(ten_nl)) > 0"),
        CheckConstraint("CHAR_LENGTH(TRIM(don_vi)) > 0"),
        OPTIONS,
    )

    ma_nl = Column(BigInteger, primary_key=True, autoincrement=True)
    ten_nl = Column(String(160), nullable=False)
    don_vi = Column(String(32), nullable=False)
    ton_hien_tai = Column(BigInteger, nullable=False, server_default=text("0"))


class DinhMuc(db.Model):
    __tablename__ = "dinh_muc"
    __table_args__ = (
        Index("ix_dm_nl", "ma_nl"),
        CheckConstraint("luong_mot_phan > 0"),
        OPTIONS,
    )

    ma_mon = Column(BigInteger, ForeignKey("mon.ma_mon", name="fk_dinh_muc_ma_mon"), primary_key=True)
    ma_nl = Column(BigInteger, ForeignKey("nguyen_lieu.ma_nl", name="fk_dinh_muc_ma_nl"), primary_key=True)
    luong_mot_phan = Column(BigInteger, nullable=False)

    nguyen_lieu = relationship("NguyenLieu", foreign_keys=[ma_nl])
    mon = relationship("Mon", foreign_keys=[ma_mon])


class QuyDinhPhi(db.Model):
    __tablename__ = "quy_dinh_phi"
    __table_args__ = (
        Index("uq_hieu_luc_tu", "hieu_luc_tu", unique=True),
        CheckConstraint("ty_le_bp >= 0"),
        OPTIONS,
    )

    ma_qd = Column(BigInteger, primary_key=True, autoincrement=True)
    ty_le_bp = Column(Integer, nullable=False, server_default=text("500"))
    hieu_luc_tu = Column(DateTime, nullable=False)


class YeuCauGoiMon(db.Model):
    __tablename__ = "yeu_cau_goi_mon"
    __table_args__ = (
        Index("ix_yc_kh", "ma_khach"),
        OPTIONS,
    )

    ma_yc = Column(BigInteger, primary_key=True, autoincrement=True)
    ma_khach = Column(BigInteger, ForeignKey("nguoi_dung.ma_nd", name="fk_yeu_cau_goi_mon_ma_khach"))
    hinh_thuc = Column(ENUM('ONLINE','TAI_QUAN'), nullable=False)
    luc_tao = Column(DateTime, nullable=False)

    khach_hang = relationship("NguoiDung", foreign_keys=[ma_khach])


class ChiTietYeuCau(db.Model):
    __tablename__ = "ct_yeu_cau"
    __table_args__ = (
        Index("ix_yc_mon", "ma_mon"),
        CheckConstraint("stt > 0"),
        CheckConstraint("so_luong > 0"),
        OPTIONS,
    )

    ma_yc = Column(BigInteger, ForeignKey("yeu_cau_goi_mon.ma_yc", name="fk_ct_yeu_cau_ma_yc", ondelete="CASCADE"), primary_key=True)
    stt = Column(Integer, primary_key=True)
    ma_mon = Column(BigInteger, ForeignKey("mon.ma_mon", name="fk_ct_yeu_cau_ma_mon"), nullable=False)
    so_luong = Column(Integer, nullable=False)

    mon = relationship("Mon", foreign_keys=[ma_mon])
    yeu_cau_goi_mon = relationship("YeuCauGoiMon", foreign_keys=[ma_yc])


class HoaDon(db.Model):
    __tablename__ = "hoa_don"
    __table_args__ = (
        Index("ix_hd_cho", "trang_thai", "luc_gui"),
        Index("ix_hd_thu", "trang_thai", "luc_xu_ly"),
        Index("uq_ma_yc", "ma_yc", unique=True),
        CheckConstraint("luc_gui IS NULL OR luc_gui >= luc_lap"),
        CheckConstraint("luc_xu_ly IS NULL OR luc_xu_ly >= luc_lap"),
        CheckConstraint("(trang_thai='CHO' AND nguoi_xu_ly IS NULL AND luc_xu_ly IS NULL) OR (trang_thai IN ('DA_THU','DA_HUY') AND nguoi_xu_ly IS NOT NULL AND luc_xu_ly IS NOT NULL)"),
        CheckConstraint("trang_thai <> 'DA_THU' OR (luc_gui IS NOT NULL AND luc_xu_ly >= luc_gui)"),
        OPTIONS,
    )

    ma_hd = Column(BigInteger, primary_key=True, autoincrement=True)
    ma_yc = Column(BigInteger, ForeignKey("yeu_cau_goi_mon.ma_yc", name="fk_hoa_don_ma_yc"), nullable=False)
    nguoi_lap = Column(BigInteger, ForeignKey("nguoi_dung.ma_nd", name="fk_hoa_don_nguoi_lap"), nullable=False)
    ma_qd = Column(BigInteger, ForeignKey("quy_dinh_phi.ma_qd", name="fk_hoa_don_ma_qd"), nullable=False)
    luc_lap = Column(DateTime, nullable=False)
    luc_gui = Column(DateTime)
    trang_thai = Column(ENUM('CHO','DA_THU','DA_HUY'), nullable=False, server_default=text("'CHO'"))
    nguoi_xu_ly = Column(BigInteger, ForeignKey("nguoi_dung.ma_nd", name="fk_hoa_don_nguoi_xu_ly"))
    luc_xu_ly = Column(DateTime)

    nhan_vien_xu_ly = relationship("NguoiDung", foreign_keys=[nguoi_xu_ly])
    quy_dinh_phi = relationship("QuyDinhPhi", foreign_keys=[ma_qd])
    nhan_vien_lap = relationship("NguoiDung", foreign_keys=[nguoi_lap])
    yeu_cau_goi_mon = relationship("YeuCauGoiMon", foreign_keys=[ma_yc])


class ChiTietHoaDon(db.Model):
    __tablename__ = "ct_hoa_don"
    __table_args__ = (
        Index("ix_hd_mon", "ma_mon"),
        CheckConstraint("stt BETWEEN 1 AND 10"),
        CheckConstraint("CHAR_LENGTH(TRIM(ten_mon)) > 0"),
        CheckConstraint("CHAR_LENGTH(TRIM(don_vi)) > 0"),
        CheckConstraint("don_gia >= 0"),
        CheckConstraint("so_luong > 0"),
        OPTIONS,
    )

    ma_hd = Column(BigInteger, ForeignKey("hoa_don.ma_hd", name="fk_ct_hoa_don_ma_hd"), primary_key=True)
    stt = Column(Integer, primary_key=True)
    ma_mon = Column(BigInteger, ForeignKey("mon.ma_mon", name="fk_ct_hoa_don_ma_mon"), nullable=False)
    ten_mon = Column(String(160), nullable=False)
    don_vi = Column(String(32), nullable=False)
    don_gia = Column(BigInteger, nullable=False)
    so_luong = Column(Integer, nullable=False)

    mon = relationship("Mon", foreign_keys=[ma_mon])
    hoa_don = relationship("HoaDon", foreign_keys=[ma_hd])


class ChiTietXuat(db.Model):
    __tablename__ = "ct_xuat"
    __table_args__ = (
        Index("ix_xuat_nl", "ma_nl", "ma_hd"),
        CheckConstraint("luong_tru > 0"),
        OPTIONS,
    )

    ma_hd = Column(BigInteger, ForeignKey("hoa_don.ma_hd", name="fk_ct_xuat_ma_hd"), primary_key=True)
    ma_nl = Column(BigInteger, ForeignKey("nguyen_lieu.ma_nl", name="fk_ct_xuat_ma_nl"), primary_key=True)
    luong_tru = Column(BigInteger, nullable=False)

    nguyen_lieu = relationship("NguyenLieu", foreign_keys=[ma_nl])
    hoa_don = relationship("HoaDon", foreign_keys=[ma_hd])


class PhieuNhap(db.Model):
    __tablename__ = "phieu_nhap"
    __table_args__ = (
        Index("ix_pn_ngay", "ngay_nhap"),
        OPTIONS,
    )

    ma_pn = Column(BigInteger, primary_key=True, autoincrement=True)
    nguoi_lap = Column(BigInteger, ForeignKey("nguoi_dung.ma_nd", name="fk_phieu_nhap_nguoi_lap"), nullable=False)
    ngay_nhap = Column(Date, nullable=False)

    nhan_vien_lap = relationship("NguoiDung", foreign_keys=[nguoi_lap])


class ChiTietPhieuNhap(db.Model):
    __tablename__ = "ct_phieu_nhap"
    __table_args__ = (
        Index("ix_nhap_nl", "ma_nl", "ma_pn"),
        CheckConstraint("stt > 0"),
        CheckConstraint("luong_nhap > 0"),
        OPTIONS,
    )

    ma_pn = Column(BigInteger, ForeignKey("phieu_nhap.ma_pn", name="fk_ct_phieu_nhap_ma_pn"), primary_key=True)
    stt = Column(Integer, primary_key=True)
    ma_nl = Column(BigInteger, ForeignKey("nguyen_lieu.ma_nl", name="fk_ct_phieu_nhap_ma_nl"), nullable=False)
    luong_nhap = Column(BigInteger, nullable=False)

    nguyen_lieu = relationship("NguyenLieu", foreign_keys=[ma_nl])
    phieu_nhap = relationship("PhieuNhap", foreign_keys=[ma_pn])


class TonKhoNgay(db.Model):
    __tablename__ = "ton_kho_ngay"
    __table_args__ = (
        Index("ix_ton_ngay", "ngay"),
        CheckConstraint("tong_nhap >= 0"),
        CheckConstraint("tong_xuat >= 0"),
        OPTIONS,
    )

    ma_nl = Column(BigInteger, ForeignKey("nguyen_lieu.ma_nl", name="fk_ton_kho_ngay_ma_nl"), primary_key=True)
    ngay = Column(Date, primary_key=True)
    ton_dau = Column(BigInteger, nullable=False)
    tong_nhap = Column(BigInteger, nullable=False)
    tong_xuat = Column(BigInteger, nullable=False)
    ton_cuoi = Column(BigInteger, Computed("ton_dau + tong_nhap - tong_xuat", persisted=True))

    nguyen_lieu = relationship("NguyenLieu", foreign_keys=[ma_nl])

 
class XuLyDon(db.Model):
    __tablename__ = "xu_ly_don"
    __table_args__ = OPTIONS
    ma_yc = Column(BigInteger, ForeignKey("yeu_cau_goi_mon.ma_yc", name="fk_xld_yc"),primary_key=True,autoincrement=False)
    chu_phien = Column(String(64),nullable=False)
    tinh_trang = Column(String(16),nullable=False)
    han_duyet = Column(DateTime)
    tham_chieu = Column(String(40),unique=True)
    ma_gd = Column(String(40),unique=True)
    luc_tra = Column(DateTime)
    da_huy_boi = Column(BigInteger,ForeignKey("nguoi_dung.ma_nd",name="fk_xld_nv"))
    bat_dau = Column(DateTime)
    ip = Column(String(45))


if __name__ == "__main__":
    from eapp.database import initialize
    with app.app_context():
        initialize()
