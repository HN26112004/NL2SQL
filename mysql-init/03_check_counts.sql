USE `hospital_nl2sql`;
SELECT 'khoa_phong' AS bang, COUNT(*) AS so_ban_ghi FROM `khoa_phong`
UNION ALL
SELECT 'chuyen_khoa' AS bang, COUNT(*) AS so_ban_ghi FROM `chuyen_khoa`
UNION ALL
SELECT 'phong_kham' AS bang, COUNT(*) AS so_ban_ghi FROM `phong_kham`
UNION ALL
SELECT 'bac_si' AS bang, COUNT(*) AS so_ban_ghi FROM `bac_si`
UNION ALL
SELECT 'nhan_vien' AS bang, COUNT(*) AS so_ban_ghi FROM `nhan_vien`
UNION ALL
SELECT 'benh_nhan' AS bang, COUNT(*) AS so_ban_ghi FROM `benh_nhan`
UNION ALL
SELECT 'cong_ty_bao_hiem' AS bang, COUNT(*) AS so_ban_ghi FROM `cong_ty_bao_hiem`
UNION ALL
SELECT 'bao_hiem_benh_nhan' AS bang, COUNT(*) AS so_ban_ghi FROM `bao_hiem_benh_nhan`
UNION ALL
SELECT 'dich_vu_y_te' AS bang, COUNT(*) AS so_ban_ghi FROM `dich_vu_y_te`
UNION ALL
SELECT 'thuoc' AS bang, COUNT(*) AS so_ban_ghi FROM `thuoc`
UNION ALL
SELECT 'lich_hen_kham' AS bang, COUNT(*) AS so_ban_ghi FROM `lich_hen_kham`
UNION ALL
SELECT 'phieu_kham' AS bang, COUNT(*) AS so_ban_ghi FROM `phieu_kham`
UNION ALL
SELECT 'sinh_hieu' AS bang, COUNT(*) AS so_ban_ghi FROM `sinh_hieu`
UNION ALL
SELECT 'danh_muc_benh' AS bang, COUNT(*) AS so_ban_ghi FROM `danh_muc_benh`
UNION ALL
SELECT 'chan_doan' AS bang, COUNT(*) AS so_ban_ghi FROM `chan_doan`
UNION ALL
SELECT 'chi_dinh_dich_vu' AS bang, COUNT(*) AS so_ban_ghi FROM `chi_dinh_dich_vu`
UNION ALL
SELECT 'ket_qua_xet_nghiem' AS bang, COUNT(*) AS so_ban_ghi FROM `ket_qua_xet_nghiem`
UNION ALL
SELECT 'don_thuoc' AS bang, COUNT(*) AS so_ban_ghi FROM `don_thuoc`
UNION ALL
SELECT 'chi_tiet_don_thuoc' AS bang, COUNT(*) AS so_ban_ghi FROM `chi_tiet_don_thuoc`
UNION ALL
SELECT 'hoa_don' AS bang, COUNT(*) AS so_ban_ghi FROM `hoa_don`
UNION ALL
SELECT 'chi_tiet_hoa_don' AS bang, COUNT(*) AS so_ban_ghi FROM `chi_tiet_hoa_don`
UNION ALL
SELECT 'thanh_toan' AS bang, COUNT(*) AS so_ban_ghi FROM `thanh_toan`
ORDER BY bang;
