CREATE DATABASE IF NOT EXISTS `hospital_nl2sql`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `hospital_nl2sql`;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;
SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS `tai_khoan`;
DROP TABLE IF EXISTS `thanh_toan`;
DROP TABLE IF EXISTS `chi_tiet_hoa_don`;
DROP TABLE IF EXISTS `hoa_don`;
DROP TABLE IF EXISTS `chi_tiet_don_thuoc`;
DROP TABLE IF EXISTS `don_thuoc`;
DROP TABLE IF EXISTS `ket_qua_xet_nghiem`;
DROP TABLE IF EXISTS `chi_dinh_dich_vu`;
DROP TABLE IF EXISTS `chan_doan`;
DROP TABLE IF EXISTS `danh_muc_benh`;
DROP TABLE IF EXISTS `sinh_hieu`;
DROP TABLE IF EXISTS `phieu_kham`;
DROP TABLE IF EXISTS `lich_hen_kham`;
DROP TABLE IF EXISTS `bao_hiem_benh_nhan`;
DROP TABLE IF EXISTS `benh_nhan`;
DROP TABLE IF EXISTS `bac_si`;
DROP TABLE IF EXISTS `nhan_vien`;
DROP TABLE IF EXISTS `phong_kham`;
DROP TABLE IF EXISTS `chuyen_khoa`;
DROP TABLE IF EXISTS `khoa_phong`;
DROP TABLE IF EXISTS `cong_ty_bao_hiem`;
DROP TABLE IF EXISTS `dich_vu_y_te`;
DROP TABLE IF EXISTS `thuoc`;

SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE `khoa_phong` (
  `ma_khoa_phong` VARCHAR(10) PRIMARY KEY,
  `ten_khoa_phong` VARCHAR(150) NOT NULL,
  `loai_khoa_phong` VARCHAR(50) NOT NULL,
  `tang` INT NULL,
  `so_dien_thoai` VARCHAR(20) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang hoạt động',
  `ghi_chu` VARCHAR(255) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Danh mục khoa/phòng trong bệnh viện';

CREATE TABLE `chuyen_khoa` (
  `ma_chuyen_khoa` VARCHAR(10) PRIMARY KEY,
  `ten_chuyen_khoa` VARCHAR(150) NOT NULL,
  `mo_ta` VARCHAR(255) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang hoạt động'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Danh mục chuyên khoa khám chữa bệnh';

CREATE TABLE `phong_kham` (
  `ma_phong_kham` VARCHAR(10) PRIMARY KEY,
  `ten_phong_kham` VARCHAR(150) NOT NULL,
  `ma_khoa_phong` VARCHAR(10) NOT NULL,
  `tang` INT NULL,
  `so_phong` VARCHAR(20) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang hoạt động',
  CONSTRAINT `fk_phong_kham_01` FOREIGN KEY (`ma_khoa_phong`) REFERENCES `khoa_phong`(`ma_khoa_phong`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Phòng khám/không gian khám cụ thể';

CREATE TABLE `bac_si` (
  `ma_bac_si` VARCHAR(10) PRIMARY KEY,
  `ho_ten` VARCHAR(120) NOT NULL,
  `gioi_tinh` VARCHAR(10) NOT NULL,
  `ngay_sinh` DATE NULL,
  `so_dien_thoai` VARCHAR(20) NULL,
  `email` VARCHAR(120) NULL,
  `so_cccd` VARCHAR(20) NULL,
  `ma_chuyen_khoa` VARCHAR(10) NOT NULL,
  `ma_khoa_phong` VARCHAR(10) NOT NULL,
  `hoc_vi` VARCHAR(80) NULL,
  `hoc_ham` VARCHAR(80) NULL,
  `so_nam_kinh_nghiem` INT NOT NULL DEFAULT 0,
  `chung_chi_hanh_nghe` VARCHAR(80) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang làm việc',
  `ghi_chu` VARCHAR(255) NULL,
  UNIQUE KEY `uk_bac_si_so_cccd` (`so_cccd`),
  CONSTRAINT `fk_bac_si_01` FOREIGN KEY (`ma_chuyen_khoa`) REFERENCES `chuyen_khoa`(`ma_chuyen_khoa`),
  CONSTRAINT `fk_bac_si_02` FOREIGN KEY (`ma_khoa_phong`) REFERENCES `khoa_phong`(`ma_khoa_phong`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Thông tin bác sĩ';

CREATE TABLE `nhan_vien` (
  `ma_nhan_vien` VARCHAR(10) PRIMARY KEY,
  `ho_ten` VARCHAR(120) NOT NULL,
  `gioi_tinh` VARCHAR(10) NOT NULL,
  `ngay_sinh` DATE NULL,
  `so_dien_thoai` VARCHAR(20) NULL,
  `email` VARCHAR(120) NULL,
  `so_cccd` VARCHAR(20) NULL,
  `ma_khoa_phong` VARCHAR(10) NOT NULL,
  `chuc_vu` VARCHAR(80) NOT NULL,
  `ngay_vao_lam` DATE NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang làm việc',
  `ghi_chu` VARCHAR(255) NULL,
  UNIQUE KEY `uk_nhan_vien_so_cccd` (`so_cccd`),
  CONSTRAINT `fk_nhan_vien_01` FOREIGN KEY (`ma_khoa_phong`) REFERENCES `khoa_phong`(`ma_khoa_phong`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Nhân viên hành chính, điều dưỡng, thu ngân, xét nghiệm';

CREATE TABLE `benh_nhan` (
  `ma_benh_nhan` VARCHAR(10) PRIMARY KEY,
  `ho_ten` VARCHAR(120) NOT NULL,
  `gioi_tinh` VARCHAR(10) NOT NULL,
  `ngay_sinh` DATE NOT NULL,
  `so_dien_thoai` VARCHAR(20) NULL,
  `email` VARCHAR(120) NULL,
  `so_cccd` VARCHAR(20) NULL,
  `dia_chi_chi_tiet` VARCHAR(180) NOT NULL COMMENT 'Số nhà/ngõ/tổ/thôn; không lặp lại phường xã, tỉnh thành',
  `phuong_xa` VARCHAR(120) NOT NULL,
  `tinh_thanh` VARCHAR(120) NOT NULL,
  `nghe_nghiep` VARCHAR(100) NULL,
  `nhom_mau` VARCHAR(5) NULL,
  `di_ung` VARCHAR(255) NULL,
  `tien_su_benh` VARCHAR(255) NULL,
  `ngay_tao_ho_so` DATETIME NOT NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang theo dõi',
  `ghi_chu` VARCHAR(255) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Bảng trục chính lưu hồ sơ bệnh nhân';


CREATE TABLE `tai_khoan` (
  `ma_tai_khoan` VARCHAR(10) PRIMARY KEY,
  `ten_dang_nhap` VARCHAR(60) NOT NULL,
  `mat_khau` VARCHAR(255) NOT NULL COMMENT 'Mật khẩu lưu dạng hash PBKDF2-SHA256, không lưu mật khẩu thô',
  `ten_hien_thi` VARCHAR(120) NOT NULL COMMENT 'Họ và tên người dùng hiển thị trên hệ thống',
  `vai_tro` VARCHAR(40) NOT NULL,
  `ma_benh_nhan` VARCHAR(10) NULL,
  `ma_bac_si` VARCHAR(10) NULL,
  `ma_nhan_vien` VARCHAR(10) NULL,
  `email` VARCHAR(120) NULL,
  `so_dien_thoai` VARCHAR(20) NULL,
  `ngay_tao` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `lan_dang_nhap_cuoi` DATETIME NULL,
  `nguoi_tao` VARCHAR(120) NULL COMMENT 'Tên hiển thị của tài khoản tạo bản ghi',
  UNIQUE KEY `uk_tai_khoan_ten_dang_nhap` (`ten_dang_nhap`),
  KEY `idx_tai_khoan_vai_tro` (`vai_tro`),
  KEY `idx_tai_khoan_ma_benh_nhan` (`ma_benh_nhan`),
  KEY `idx_tai_khoan_ma_bac_si` (`ma_bac_si`),
  KEY `idx_tai_khoan_ma_nhan_vien` (`ma_nhan_vien`),
  CONSTRAINT `fk_tai_khoan_benh_nhan` FOREIGN KEY (`ma_benh_nhan`) REFERENCES `benh_nhan`(`ma_benh_nhan`),
  CONSTRAINT `fk_tai_khoan_bac_si` FOREIGN KEY (`ma_bac_si`) REFERENCES `bac_si`(`ma_bac_si`),
  CONSTRAINT `fk_tai_khoan_nhan_vien` FOREIGN KEY (`ma_nhan_vien`) REFERENCES `nhan_vien`(`ma_nhan_vien`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Tài khoản đăng nhập hệ thống, liên kết bệnh nhân/bác sĩ/nhân viên theo vai trò';

CREATE TABLE `cong_ty_bao_hiem` (
  `ma_cong_ty_bao_hiem` VARCHAR(10) PRIMARY KEY,
  `ten_cong_ty_bao_hiem` VARCHAR(180) NOT NULL,
  `loai_bao_hiem` VARCHAR(80) NOT NULL,
  `dia_chi_chi_tiet` VARCHAR(180) NULL,
  `phuong_xa` VARCHAR(120) NULL,
  `tinh_thanh` VARCHAR(120) NULL,
  `so_dien_thoai` VARCHAR(20) NULL,
  `email` VARCHAR(120) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang hợp tác'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Đơn vị/công ty bảo hiểm liên kết';

CREATE TABLE `bao_hiem_benh_nhan` (
  `ma_bao_hiem_benh_nhan` VARCHAR(12) PRIMARY KEY,
  `ma_benh_nhan` VARCHAR(10) NOT NULL,
  `ma_cong_ty_bao_hiem` VARCHAR(10) NOT NULL,
  `so_the_bao_hiem` VARCHAR(40) NOT NULL,
  `ngay_bat_dau` DATE NOT NULL,
  `ngay_het_han` DATE NOT NULL,
  `muc_chi_tra_mac_dinh` DECIMAL(5,2) NOT NULL DEFAULT 0.00 COMMENT 'Tỷ lệ phần trăm chi trả mặc định',
  `han_muc_nam` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `so_tien_da_su_dung` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `trang_thai` VARCHAR(30) NOT NULL,
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_bhbn_01` FOREIGN KEY (`ma_benh_nhan`) REFERENCES `benh_nhan`(`ma_benh_nhan`),
  CONSTRAINT `fk_bhbn_02` FOREIGN KEY (`ma_cong_ty_bao_hiem`) REFERENCES `cong_ty_bao_hiem`(`ma_cong_ty_bao_hiem`),
  UNIQUE KEY `uk_bhbn_so_the` (`so_the_bao_hiem`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Thông tin thẻ bảo hiểm của bệnh nhân';

CREATE TABLE `lich_hen_kham` (
  `ma_lich_hen` VARCHAR(12) PRIMARY KEY,
  `ma_benh_nhan` VARCHAR(10) NOT NULL,
  `ma_bac_si` VARCHAR(10) NOT NULL,
  `ma_phong_kham` VARCHAR(10) NOT NULL,
  `ngay_gio_hen` DATETIME NOT NULL,
  `ly_do_kham` VARCHAR(255) NOT NULL,
  `kenh_dat_lich` VARCHAR(50) NOT NULL COMMENT 'Trực tiếp, Điện thoại, Zalo, Website, Ứng dụng',
  `nguoi_dat_lich` VARCHAR(120) NOT NULL,
  `so_dien_thoai_nguoi_dat` VARCHAR(20) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đã khám',
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_lhk_01` FOREIGN KEY (`ma_benh_nhan`) REFERENCES `benh_nhan`(`ma_benh_nhan`),
  CONSTRAINT `fk_lhk_02` FOREIGN KEY (`ma_bac_si`) REFERENCES `bac_si`(`ma_bac_si`),
  CONSTRAINT `fk_lhk_03` FOREIGN KEY (`ma_phong_kham`) REFERENCES `phong_kham`(`ma_phong_kham`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Lịch hẹn khám, tách rõ kênh đặt lịch và người đặt lịch';

CREATE TABLE `phieu_kham` (
  `ma_phieu_kham` VARCHAR(12) PRIMARY KEY,
  `ma_lich_hen` VARCHAR(12) NOT NULL,
  `ma_benh_nhan` VARCHAR(10) NOT NULL,
  `ma_bac_si` VARCHAR(10) NOT NULL,
  `ma_phong_kham` VARCHAR(10) NOT NULL,
  `ngay_gio_kham` DATETIME NOT NULL,
  `trieu_chung` VARCHAR(255) NOT NULL,
  `ket_luan_so_bo` VARCHAR(255) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đã hoàn tất',
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_pk_01` FOREIGN KEY (`ma_lich_hen`) REFERENCES `lich_hen_kham`(`ma_lich_hen`),
  CONSTRAINT `fk_pk_02` FOREIGN KEY (`ma_benh_nhan`) REFERENCES `benh_nhan`(`ma_benh_nhan`),
  CONSTRAINT `fk_pk_03` FOREIGN KEY (`ma_bac_si`) REFERENCES `bac_si`(`ma_bac_si`),
  CONSTRAINT `fk_pk_04` FOREIGN KEY (`ma_phong_kham`) REFERENCES `phong_kham`(`ma_phong_kham`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Phiếu khám phát sinh từ lịch hẹn';

CREATE TABLE `sinh_hieu` (
  `ma_sinh_hieu` VARCHAR(12) PRIMARY KEY,
  `ma_phieu_kham` VARCHAR(12) NOT NULL,
  `nhiet_do` DECIMAL(4,1) NULL,
  `huyet_ap_tam_thu` INT NULL,
  `huyet_ap_tam_truong` INT NULL,
  `mach` INT NULL,
  `nhip_tho` INT NULL,
  `spo2` INT NULL,
  `chieu_cao_cm` DECIMAL(5,1) NULL,
  `can_nang_kg` DECIMAL(5,1) NULL,
  `bmi` DECIMAL(4,1) NULL,
  `thoi_diem_do` DATETIME NOT NULL,
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_sh_01` FOREIGN KEY (`ma_phieu_kham`) REFERENCES `phieu_kham`(`ma_phieu_kham`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Sinh hiệu đo trong lượt khám';

CREATE TABLE `danh_muc_benh` (
  `ma_benh` VARCHAR(12) PRIMARY KEY,
  `ma_icd10` VARCHAR(20) NOT NULL,
  `ten_benh` VARCHAR(180) NOT NULL,
  `nhom_benh` VARCHAR(100) NOT NULL,
  `mo_ta` VARCHAR(255) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang áp dụng',
  UNIQUE KEY `uk_danh_muc_benh_icd10` (`ma_icd10`),
  KEY `idx_danh_muc_benh_nhom` (`nhom_benh`),
  KEY `idx_danh_muc_benh_trang_thai` (`trang_thai`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Danh mục bệnh chuẩn hóa theo mã ICD10 và nhóm bệnh';


CREATE TABLE `chan_doan` (
  `ma_chan_doan` VARCHAR(12) PRIMARY KEY,
  `ma_phieu_kham` VARCHAR(12) NOT NULL,
  `ma_icd10` VARCHAR(20) NULL,
  `ten_chan_doan` VARCHAR(180) NOT NULL,
  `loai_chan_doan` VARCHAR(50) NOT NULL DEFAULT 'Chính',
  `muc_do` VARCHAR(50) NULL,
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_cd_01` FOREIGN KEY (`ma_phieu_kham`) REFERENCES `phieu_kham`(`ma_phieu_kham`),
  CONSTRAINT `fk_cd_02` FOREIGN KEY (`ma_icd10`) REFERENCES `danh_muc_benh`(`ma_icd10`) ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Chẩn đoán của phiếu khám, có thể đối chiếu danh mục bệnh qua ma_icd10';

CREATE TABLE `dich_vu_y_te` (
  `ma_dich_vu` VARCHAR(12) PRIMARY KEY,
  `ten_dich_vu` VARCHAR(180) NOT NULL,
  `nhom_dich_vu` VARCHAR(80) NOT NULL,
  `don_gia` DECIMAL(15,2) NOT NULL,
  `co_bao_hiem` TINYINT(1) NOT NULL DEFAULT 1,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang áp dụng',
  `ghi_chu` VARCHAR(255) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Danh mục dịch vụ y tế';

CREATE TABLE `chi_dinh_dich_vu` (
  `ma_chi_dinh` VARCHAR(12) PRIMARY KEY,
  `ma_phieu_kham` VARCHAR(12) NOT NULL,
  `ma_dich_vu` VARCHAR(12) NOT NULL,
  `ma_bac_si_chi_dinh` VARCHAR(10) NOT NULL,
  `thoi_diem_chi_dinh` DATETIME NOT NULL,
  `so_luong` INT NOT NULL DEFAULT 1,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đã thực hiện',
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_cddv_01` FOREIGN KEY (`ma_phieu_kham`) REFERENCES `phieu_kham`(`ma_phieu_kham`),
  CONSTRAINT `fk_cddv_02` FOREIGN KEY (`ma_dich_vu`) REFERENCES `dich_vu_y_te`(`ma_dich_vu`),
  CONSTRAINT `fk_cddv_03` FOREIGN KEY (`ma_bac_si_chi_dinh`) REFERENCES `bac_si`(`ma_bac_si`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Dịch vụ được bác sĩ chỉ định trong phiếu khám';

CREATE TABLE `ket_qua_xet_nghiem` (
  `ma_ket_qua` VARCHAR(12) PRIMARY KEY,
  `ma_chi_dinh` VARCHAR(12) NOT NULL,
  `ten_chi_so` VARCHAR(120) NOT NULL,
  `gia_tri` VARCHAR(80) NOT NULL,
  `don_vi` VARCHAR(40) NULL,
  `khoang_tham_chieu` VARCHAR(80) NULL,
  `nhan_xet` VARCHAR(255) NULL,
  `thoi_diem_co_ket_qua` DATETIME NOT NULL,
  CONSTRAINT `fk_kqxn_01` FOREIGN KEY (`ma_chi_dinh`) REFERENCES `chi_dinh_dich_vu`(`ma_chi_dinh`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Kết quả xét nghiệm/cận lâm sàng';

CREATE TABLE `thuoc` (
  `ma_thuoc` VARCHAR(12) PRIMARY KEY,
  `ten_thuoc` VARCHAR(180) NOT NULL,
  `hoat_chat` VARCHAR(180) NULL,
  `dang_bao_che` VARCHAR(80) NULL,
  `don_vi_tinh` VARCHAR(40) NOT NULL,
  `don_gia` DECIMAL(15,2) NOT NULL,
  `so_luong_ton` INT NOT NULL DEFAULT 0,
  `nguong_canh_bao_ton` INT NOT NULL DEFAULT 20,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đang dùng',
  `ghi_chu` VARCHAR(255) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Danh mục thuốc và tồn kho';

CREATE TABLE `don_thuoc` (
  `ma_don_thuoc` VARCHAR(12) PRIMARY KEY,
  `ma_phieu_kham` VARCHAR(12) NOT NULL,
  `ma_bac_si_ke_don` VARCHAR(10) NOT NULL,
  `ngay_ke_don` DATETIME NOT NULL,
  `loi_dan` VARCHAR(255) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Đã cấp thuốc',
  CONSTRAINT `fk_dt_01` FOREIGN KEY (`ma_phieu_kham`) REFERENCES `phieu_kham`(`ma_phieu_kham`),
  CONSTRAINT `fk_dt_02` FOREIGN KEY (`ma_bac_si_ke_don`) REFERENCES `bac_si`(`ma_bac_si`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Đơn thuốc của phiếu khám';

CREATE TABLE `chi_tiet_don_thuoc` (
  `ma_chi_tiet_don_thuoc` VARCHAR(14) PRIMARY KEY,
  `ma_don_thuoc` VARCHAR(12) NOT NULL,
  `ma_thuoc` VARCHAR(12) NOT NULL,
  `so_luong` INT NOT NULL,
  `lieu_dung` VARCHAR(120) NOT NULL,
  `cach_dung` VARCHAR(120) NOT NULL,
  `so_ngay_dung` INT NOT NULL,
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_ctdt_01` FOREIGN KEY (`ma_don_thuoc`) REFERENCES `don_thuoc`(`ma_don_thuoc`),
  CONSTRAINT `fk_ctdt_02` FOREIGN KEY (`ma_thuoc`) REFERENCES `thuoc`(`ma_thuoc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Các dòng thuốc trong một đơn thuốc';

CREATE TABLE `hoa_don` (
  `ma_hoa_don` VARCHAR(12) PRIMARY KEY,
  `ma_phieu_kham` VARCHAR(12) NOT NULL,
  `ma_benh_nhan` VARCHAR(10) NOT NULL,
  `ma_bao_hiem_benh_nhan` VARCHAR(12) NULL,
  `ngay_lap_hoa_don` DATETIME NOT NULL,
  `tong_tien_dich_vu` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tong_tien_thuoc` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tong_tien` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tien_bao_hiem_du_kien` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tien_bao_hiem_duyet` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tien_bao_hiem_da_thanh_toan` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tien_bao_hiem_tu_choi` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `ly_do_tu_choi_bao_hiem` VARCHAR(255) NULL,
  `tien_giam_gia` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tien_benh_nhan_phai_tra` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `tien_benh_nhan_da_tra` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `so_tien_con_lai` DECIMAL(15,2) NOT NULL DEFAULT 0,
  `trang_thai_bao_hiem` VARCHAR(40) NOT NULL DEFAULT 'Không có bảo hiểm',
  `trang_thai_thanh_toan` VARCHAR(40) NOT NULL DEFAULT 'Chưa thanh toán',
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_hd_01` FOREIGN KEY (`ma_phieu_kham`) REFERENCES `phieu_kham`(`ma_phieu_kham`),
  CONSTRAINT `fk_hd_02` FOREIGN KEY (`ma_benh_nhan`) REFERENCES `benh_nhan`(`ma_benh_nhan`),
  CONSTRAINT `fk_hd_03` FOREIGN KEY (`ma_bao_hiem_benh_nhan`) REFERENCES `bao_hiem_benh_nhan`(`ma_bao_hiem_benh_nhan`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Hóa đơn viện phí có tách phần bảo hiểm và phần bệnh nhân';

CREATE TABLE `chi_tiet_hoa_don` (
  `ma_chi_tiet_hoa_don` VARCHAR(14) PRIMARY KEY,
  `ma_hoa_don` VARCHAR(12) NOT NULL,
  `loai_muc_phi` VARCHAR(40) NOT NULL COMMENT 'Khám, Dịch vụ, Thuốc',
  `ma_dich_vu` VARCHAR(12) NULL,
  `ma_thuoc` VARCHAR(12) NULL,
  `mo_ta` VARCHAR(180) NOT NULL,
  `so_luong` INT NOT NULL DEFAULT 1,
  `don_gia` DECIMAL(15,2) NOT NULL,
  `thanh_tien` DECIMAL(15,2) NOT NULL,
  `duoc_bao_hiem_chi_tra` TINYINT(1) NOT NULL DEFAULT 0,
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_cthd_01` FOREIGN KEY (`ma_hoa_don`) REFERENCES `hoa_don`(`ma_hoa_don`),
  CONSTRAINT `fk_cthd_02` FOREIGN KEY (`ma_dich_vu`) REFERENCES `dich_vu_y_te`(`ma_dich_vu`),
  CONSTRAINT `fk_cthd_03` FOREIGN KEY (`ma_thuoc`) REFERENCES `thuoc`(`ma_thuoc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Chi tiết hóa đơn theo từng dòng phí';

CREATE TABLE `thanh_toan` (
  `ma_thanh_toan` VARCHAR(12) PRIMARY KEY,
  `ma_hoa_don` VARCHAR(12) NOT NULL,
  `ma_nhan_vien_thu` VARCHAR(10) NULL,
  `ma_bao_hiem_benh_nhan` VARCHAR(12) NULL,
  `ngay_thanh_toan` DATETIME NOT NULL,
  `loai_thanh_toan` VARCHAR(40) NOT NULL COMMENT 'Bệnh nhân, Bảo hiểm',
  `so_tien` DECIMAL(15,2) NOT NULL,
  `phuong_thuc_thanh_toan` VARCHAR(50) NOT NULL,
  `ma_giao_dich` VARCHAR(80) NULL,
  `trang_thai` VARCHAR(30) NOT NULL DEFAULT 'Thành công',
  `ghi_chu` VARCHAR(255) NULL,
  CONSTRAINT `fk_tt_01` FOREIGN KEY (`ma_hoa_don`) REFERENCES `hoa_don`(`ma_hoa_don`),
  CONSTRAINT `fk_tt_02` FOREIGN KEY (`ma_nhan_vien_thu`) REFERENCES `nhan_vien`(`ma_nhan_vien`),
  CONSTRAINT `fk_tt_03` FOREIGN KEY (`ma_bao_hiem_benh_nhan`) REFERENCES `bao_hiem_benh_nhan`(`ma_bao_hiem_benh_nhan`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Giao dịch thanh toán từ bệnh nhân hoặc bảo hiểm';
