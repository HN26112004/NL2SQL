USE `hospital_nl2sql`;
SET NAMES utf8mb4;

SELECT 'benh_nhan_without_phieu_kham' AS check_name, COUNT(*) AS so_luong
FROM benh_nhan bn
LEFT JOIN phieu_kham pk ON pk.ma_benh_nhan = bn.ma_benh_nhan
WHERE pk.ma_phieu_kham IS NULL;

SELECT 'benh_nhan_without_hoa_don' AS check_name, COUNT(*) AS so_luong
FROM benh_nhan bn
LEFT JOIN hoa_don hd ON hd.ma_benh_nhan = bn.ma_benh_nhan
WHERE hd.ma_hoa_don IS NULL;

SELECT tinh_thanh, COUNT(*) AS so_benh_nhan
FROM benh_nhan
GROUP BY tinh_thanh
ORDER BY so_benh_nhan DESC, tinh_thanh;

SELECT bn.ma_benh_nhan, bn.ho_ten, bn.tinh_thanh, bn.phuong_xa,
       hd.ma_hoa_don, hd.tong_tien, hd.tien_bao_hiem_duyet,
       hd.tien_benh_nhan_phai_tra, hd.tien_benh_nhan_da_tra,
       hd.so_tien_con_lai, hd.trang_thai_bao_hiem, hd.trang_thai_thanh_toan
FROM benh_nhan bn
JOIN hoa_don hd ON hd.ma_benh_nhan = bn.ma_benh_nhan
ORDER BY bn.ma_benh_nhan
LIMIT 30;


SELECT 'chan_doan_without_danh_muc_benh' AS check_name, COUNT(*) AS so_luong
FROM chan_doan cd
LEFT JOIN danh_muc_benh dmb ON dmb.ma_icd10 = cd.ma_icd10
WHERE cd.ma_icd10 IS NOT NULL AND dmb.ma_benh IS NULL;

SELECT dmb.nhom_benh, COUNT(DISTINCT pk.ma_benh_nhan) AS so_benh_nhan
FROM danh_muc_benh dmb
JOIN chan_doan cd ON cd.ma_icd10 = dmb.ma_icd10
JOIN phieu_kham pk ON pk.ma_phieu_kham = cd.ma_phieu_kham
GROUP BY dmb.nhom_benh
ORDER BY so_benh_nhan DESC, dmb.nhom_benh;
