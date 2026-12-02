from __future__ import annotations

import unittest

from core.access_control import AccessControlError, enforce_sql_access, filter_schema_by_permissions
from core.auth_utils import public_user_context


class AccessControlTests(unittest.TestCase):
    def test_public_user_context_removes_password_hash(self):
        user = public_user_context({
            "ten_dang_nhap": "BN0001",
            "ten_hien_thi": "Nguyễn Văn Bình",
            "vai_tro": "patient",
            "ma_benh_nhan": "BN0001",
            "mat_khau": "hashed",
        })
        self.assertEqual(user["role"], "patient")
        self.assertEqual(user["ma_benh_nhan"], "BN0001")
        self.assertEqual(user["username"], "BN0001")
        self.assertNotIn("mat_khau", user)
        self.assertNotIn("password_hash", user)

    def test_patient_sql_gets_row_filter(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        sql, result = enforce_sql_access("SELECT ma_benh_nhan, ho_ten FROM benh_nhan LIMIT 100;", user)
        self.assertTrue(result.ok)
        self.assertIn("ma_benh_nhan", sql)
        self.assertIn("BN0001", sql)
        self.assertTrue(result.applied_filters)

    def test_patient_detail_table_requires_anchor(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        with self.assertRaises(AccessControlError):
            enforce_sql_access("SELECT ma_sinh_hieu, bmi FROM sinh_hieu LIMIT 100;", user)

    def test_cashier_cannot_query_diagnosis_table(self):
        user = {"username": "NV004", "role": "cashier", "ma_nhan_vien": "NV004"}
        with self.assertRaises(AccessControlError):
            enforce_sql_access("SELECT ma_chan_doan, ten_chan_doan FROM chan_doan LIMIT 100;", user)

    def test_schema_filtered_by_role(self):
        schema = {"benh_nhan": {}, "hoa_don": {}, "chan_doan": {}}
        user = {"username": "NV004", "role": "cashier"}
        filtered = filter_schema_by_permissions(schema, user)
        self.assertIn("benh_nhan", filtered)
        self.assertIn("hoa_don", filtered)
        self.assertNotIn("chan_doan", filtered)

    def test_patient_filter_wraps_existing_or_where_before_order_limit(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        raw_sql = """
        SELECT hd.ma_hoa_don, hd.tien_bao_hiem_tu_choi
        FROM hoa_don hd
        WHERE hd.tien_bao_hiem_tu_choi > 0
           OR hd.ly_do_tu_choi_bao_hiem IS NOT NULL
        ORDER BY hd.ngay_lap_hoa_don DESC
        LIMIT 100;
        """
        sql, result = enforce_sql_access(raw_sql, user)
        self.assertTrue(result.ok)
        self.assertIn("WHERE (`hd`.`ma_benh_nhan` = 'BN0001') AND (hd.tien_bao_hiem_tu_choi > 0", sql)
        self.assertIn("ORDER BY hd.ngay_lap_hoa_don DESC", sql)
        self.assertIn("LIMIT 100", sql)
        self.assertNotIn("LIMIT 100 WHERE", sql)

    def test_patient_filter_is_not_duplicated(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        raw_sql = "SELECT ma_benh_nhan, ho_ten FROM benh_nhan WHERE `benh_nhan`.`ma_benh_nhan` = 'BN0001' LIMIT 10;"
        sql, result = enforce_sql_access(raw_sql, user)
        self.assertTrue(result.ok)
        self.assertEqual(sql.count("BN0001"), 1)

    def test_patient_allows_valid_join_path_to_prescription_detail(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        raw_sql = """
        SELECT dt.ma_don_thuoc, t.ten_thuoc, ctdt.so_luong
        FROM don_thuoc AS dt
        JOIN phieu_kham AS pk ON dt.ma_phieu_kham = pk.ma_phieu_kham
        JOIN chi_tiet_don_thuoc AS ctdt ON ctdt.ma_don_thuoc = dt.ma_don_thuoc
        JOIN thuoc AS t ON ctdt.ma_thuoc = t.ma_thuoc
        ORDER BY dt.ngay_ke_don DESC
        LIMIT 20;
        """
        sql, result = enforce_sql_access(raw_sql, user)
        self.assertTrue(result.ok)
        self.assertIn("`pk`.`ma_benh_nhan` = 'BN0001'", sql)

    def test_patient_blocks_join_on_true_leak(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        raw_sql = """
        SELECT ctdt.ma_chi_tiet_don_thuoc
        FROM chi_tiet_don_thuoc AS ctdt
        JOIN phieu_kham AS pk ON 1=1
        LIMIT 20;
        """
        with self.assertRaises(AccessControlError):
            enforce_sql_access(raw_sql, user)

    def test_patient_blocks_disconnected_detail_table(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        raw_sql = """
        SELECT ctdt.ma_chi_tiet_don_thuoc
        FROM chi_tiet_don_thuoc AS ctdt
        JOIN thuoc AS t ON ctdt.ma_thuoc = t.ma_thuoc
        JOIN phieu_kham AS pk ON pk.ma_benh_nhan = 'BN0001'
        LIMIT 20;
        """
        with self.assertRaises(AccessControlError):
            enforce_sql_access(raw_sql, user)

    def test_row_scoped_role_blocks_subquery(self):
        user = {"username": "BN0001", "role": "patient", "ma_benh_nhan": "BN0001"}
        raw_sql = """
        SELECT (SELECT COUNT(*) FROM chi_tiet_don_thuoc) AS so_dong
        FROM phieu_kham AS pk
        LIMIT 1;
        """
        with self.assertRaises(AccessControlError):
            enforce_sql_access(raw_sql, user)

    def test_admin_cannot_select_password_hash_via_nl2sql(self):
        user = {"username": "admin", "role": "admin"}
        with self.assertRaises(AccessControlError):
            enforce_sql_access("SELECT ten_dang_nhap, mat_khau FROM tai_khoan LIMIT 20;", user)


if __name__ == "__main__":
    unittest.main()
