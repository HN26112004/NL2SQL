from __future__ import annotations

import unittest

from core.query_spec_utils import infer_query_spec
from core.retrieval_utils import build_schema_scope
from core.schema_utils import load_schema_raw
from core.sql_scope_validator import validate_sql_against_scope


class QuerySpecRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = load_schema_raw("artifacts_offline/schema_raw.json")

    def _spec_and_scope(self, question: str):
        spec = infer_query_spec(question, user_context={"role": "admin"})
        scope = build_schema_scope(question, self.schema, query_spec=spec)
        return spec, scope

    def assert_safe_sql_in_scope(self, question: str):
        spec, scope = self._spec_and_scope(question)
        self.assertTrue(spec.safe_sql, f"Câu hỏi không sinh safe_sql: {question}")
        result = validate_sql_against_scope(spec.safe_sql or "", scope)
        self.assertTrue(result.ok)
        return spec

    def test_patient_gender_listing_includes_filter_column(self) -> None:
        spec = self.assert_safe_sql_in_scope("Liệt kê các bệnh nhân nữ")
        self.assertIn("benh_nhan.gioi_tinh", spec.required_outputs)
        self.assertIn("bn.gioi_tinh", spec.safe_sql or "")
        self.assertIn("bn.gioi_tinh = 'Nữ'", spec.safe_sql or "")

    def test_patient_blood_type_listing_includes_blood_type(self) -> None:
        spec = self.assert_safe_sql_in_scope("Liệt kê bệnh nhân có nhóm máu A")
        self.assertIn("benh_nhan.nhom_mau", spec.required_outputs)
        self.assertIn("bn.nhom_mau", spec.safe_sql or "")
        self.assertIn("bn.nhom_mau = 'A'", spec.safe_sql or "")

    def test_patient_location_listing_includes_location_columns(self) -> None:
        spec = self.assert_safe_sql_in_scope("Liệt kê bệnh nhân ở Thành phố Hà Nội")
        self.assertIn("benh_nhan.phuong_xa", spec.required_outputs)
        self.assertIn("benh_nhan.tinh_thanh", spec.required_outputs)
        self.assertIn("bn.tinh_thanh = 'Thành phố Hà Nội'", spec.safe_sql or "")

    def test_count_and_list_prefers_table_profile(self) -> None:
        spec = self.assert_safe_sql_in_scope("Có bao nhiêu bệnh nhân trong hệ thống và liệt kê")
        self.assertEqual(spec.intent, "count_and_list")
        self.assertEqual(spec.answer_style, "table")
        self.assertIn("bn.ma_benh_nhan", spec.safe_sql or "")
        self.assertNotIn("COUNT(*)", spec.safe_sql or "")

    def test_doctor_status_uses_doctor_table_not_account_table(self) -> None:
        spec = self.assert_safe_sql_in_scope("Liệt kê các bác sĩ đang làm việc")
        self.assertEqual(spec.intent, "doctor_status_lookup")
        self.assertIn("FROM bac_si AS bs", spec.safe_sql or "")
        self.assertIn("bs.trang_thai = 'Đang làm việc'", spec.safe_sql or "")
        self.assertNotIn("tai_khoan", spec.safe_sql or "")

    def test_appointment_zalo_listing_has_default_context_columns(self) -> None:
        spec = self.assert_safe_sql_in_scope("Liệt kê các lịch hẹn được đặt qua Zalo")
        for required in [
            "benh_nhan.ho_ten",
            "bac_si.ho_ten",
            "phong_kham.ten_phong_kham",
            "lich_hen_kham.ly_do_kham",
            "lich_hen_kham.kenh_dat_lich",
            "lich_hen_kham.trang_thai",
        ]:
            self.assertIn(required, spec.required_outputs)
        self.assertIn("lhk.kenh_dat_lich = 'Zalo'", spec.safe_sql or "")

    def test_appointment_month_listing_uses_phong_kham_and_date_range(self) -> None:
        spec = self.assert_safe_sql_in_scope("Liệt kê lịch hẹn trong tháng 5/2026 kèm tên bệnh nhân, bác sĩ và phòng khám")
        self.assertIn("phong_kham", spec.hint_tables)
        self.assertIn("pkham.ten_phong_kham", spec.safe_sql or "")
        self.assertIn("lhk.ngay_gio_hen >= '2026-05-01'", spec.safe_sql or "")
        self.assertIn("lhk.ngay_gio_hen < '2026-06-01'", spec.safe_sql or "")

    def test_doctor_exam_count_uses_exam_table_doctor_fk(self) -> None:
        spec = self.assert_safe_sql_in_scope("Mỗi bác sĩ đã khám bao nhiêu phiếu khám?")
        self.assertEqual(spec.intent, "doctor_exam_count")
        self.assertIn("LEFT JOIN phieu_kham AS pk ON bs.ma_bac_si = pk.ma_bac_si", spec.safe_sql or "")
        self.assertIn("COUNT(pk.ma_phieu_kham) AS so_phieu_kham", spec.safe_sql or "")
        self.assertNotIn("chi_dinh_dich_vu", spec.safe_sql or "")

    def test_doctor_self_patient_list_uses_exam_anchor(self) -> None:
        spec = infer_query_spec(
            "Liệt kê bệnh nhân tôi đã khám gần đây",
            user_context={"role": "doctor", "ma_bac_si": "BS001"},
        )
        self.assertEqual(spec.intent, "doctor_self_patients")
        self.assertIn("FROM phieu_kham AS pk", spec.safe_sql or "")
        self.assertIn("JOIN benh_nhan AS bn", spec.safe_sql or "")
        self.assertNotIn("FROM benh_nhan AS bn", spec.safe_sql or "")

    def test_doctor_self_prescriptions_use_prescription_doctor_fk(self) -> None:
        spec = infer_query_spec(
            "Cho tôi xem các đơn thuốc tôi đã kê",
            user_context={"role": "doctor", "ma_bac_si": "BS001"},
        )
        self.assertEqual(spec.intent, "doctor_self_prescriptions")
        self.assertIn("FROM don_thuoc AS dt", spec.safe_sql or "")
        self.assertIn("don_thuoc.ma_bac_si_ke_don", " ".join(spec.required_outputs))
        self.assertNotIn("ctdt.ma_bac_si_ke_don", spec.safe_sql or "")

    def test_patient_self_debt_status_returns_aggregate(self) -> None:
        spec = infer_query_spec(
            "Tôi còn nợ viện phí không?",
            user_context={"role": "patient", "ma_benh_nhan": "BN0001"},
        )
        self.assertEqual(spec.intent, "patient_self_debt_status")
        self.assertIn("COALESCE(SUM(hd.so_tien_con_lai), 0) AS tong_no_vien_phi", spec.safe_sql or "")
        self.assertNotIn("hd.so_tien_con_lai > 0", spec.safe_sql or "")


if __name__ == "__main__":
    unittest.main()
