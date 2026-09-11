from __future__ import annotations

import unittest

from core.query_spec_utils import infer_query_spec
from core.retrieval_utils import build_schema_scope
from core.schema_utils import load_schema_raw
from core.sql_scope_validator import SqlScopeValidationError, validate_sql_against_scope
from core.text_utils import extract_threshold_int, infer_requested_limit
from online.rewrite_question import rewrite_question_text


class SqlScopeValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = load_schema_raw("artifacts_offline/schema_raw.json")

    def _scope_for(self, question: str):
        spec = infer_query_spec(question)
        return build_schema_scope(question, self.schema, query_spec=spec), spec

    def test_accepts_sql_inside_scope_with_aliases(self) -> None:
        scope, _ = self._scope_for("Bệnh nhân nào ở Hà Nội?")
        sql = """
        SELECT bn.ma_benh_nhan, bn.ho_ten, bn.tinh_thanh
        FROM benh_nhan AS bn
        WHERE bn.tinh_thanh = 'Thành phố Hà Nội'
        LIMIT 100;
        """
        result = validate_sql_against_scope(sql, scope)
        self.assertTrue(result.ok)
        self.assertIn("benh_nhan", result.tables_used)

    def test_blocks_table_outside_scope(self) -> None:
        scope, _ = self._scope_for("Dịch vụ nào không được bảo hiểm chi trả?")
        sql = """
        SELECT bn.ma_benh_nhan, bn.ho_ten
        FROM benh_nhan AS bn
        LIMIT 100;
        """
        with self.assertRaises(SqlScopeValidationError):
            validate_sql_against_scope(sql, scope)

    def test_blocks_unknown_column(self) -> None:
        scope, _ = self._scope_for("Bệnh nhân nào ở Hà Nội?")
        sql = """
        SELECT bn.ma_benh_nhan, bn.cot_khong_ton_tai
        FROM benh_nhan AS bn
        LIMIT 100;
        """
        with self.assertRaises(SqlScopeValidationError):
            validate_sql_against_scope(sql, scope)

    def test_accepts_select_alias_in_order_by(self) -> None:
        scope, _ = self._scope_for("Thống kê số lượt đặt lịch theo kênh đặt lịch")
        sql = """
        SELECT lhk.kenh_dat_lich, COUNT(*) AS so_luot_dat_lich
        FROM lich_hen_kham AS lhk
        GROUP BY lhk.kenh_dat_lich
        ORDER BY so_luot_dat_lich DESC;
        """
        result = validate_sql_against_scope(sql, scope)
        self.assertTrue(result.ok)

    def test_safe_sql_rules_stay_inside_generated_scope(self) -> None:
        questions = [
            "Thuốc nào tồn kho dưới ngưỡng cảnh báo?",
            "Dịch vụ nào không được bảo hiểm chi trả?",
            "Dịch vụ phát sinh nào không được bảo hiểm chi trả?",
            "Bệnh nhân nào còn nợ viện phí?",
            "Bảo hiểm từ chối chi trả những hóa đơn nào?",
            "Bệnh nhân nào có huyết áp cao?",
            "Thống kê số lượt đặt lịch theo kênh đặt lịch",
            "Cho tôi xem thông tin cá nhân của tôi",
            "Cho tôi xem thông tin bảo hiểm của tôi",
            "Cho tôi xem lịch hẹn khám của tôi",
            "Cho tôi xem các phiếu khám của tôi",
            "Cho tôi xem các đơn thuốc của tôi",
            "Cho tôi xem kết quả xét nghiệm của tôi",
            "Tôi còn nợ viện phí không?",
        ]
        for question in questions:
            with self.subTest(question=question):
                scope, spec = self._scope_for(question)
                self.assertTrue(spec.safe_sql, f"Câu hỏi không sinh safe_sql: {question}")
                result = validate_sql_against_scope(spec.safe_sql or "", scope)
                self.assertTrue(result.ok)

    def test_empty_scope_fails_closed(self) -> None:
        with self.assertRaises(SqlScopeValidationError):
            validate_sql_against_scope("SELECT ma_benh_nhan FROM benh_nhan LIMIT 1;", {})

    def test_patient_self_spec_requires_patient_role_when_context_is_known(self) -> None:
        admin_spec = infer_query_spec("Cho tôi xem thông tin cá nhân của tôi", user_context={"role": "admin"})
        patient_spec = infer_query_spec("Cho tôi xem thông tin cá nhân của tôi", user_context={"role": "patient"})
        self.assertNotEqual(admin_spec.intent, "patient_self_profile")
        self.assertEqual(patient_spec.intent, "patient_self_profile")

    def test_limit_and_threshold_numbers_are_separated(self) -> None:
        question = "Top 10 thuốc tồn kho dưới 50"
        self.assertEqual(infer_requested_limit(question), 10)
        self.assertEqual(extract_threshold_int(question), 50)
        spec = infer_query_spec(question)
        self.assertIn("so_luong_ton < 50", spec.safe_sql or "")


class RewriteQuestionTests(unittest.TestCase):
    def test_rewrite_is_conservative_and_normalizes_spaces(self) -> None:
        self.assertEqual(
            rewrite_question_text("  Bệnh   nhân nào  ở Hà Nội ?  "),
            "Bệnh nhân nào ở Hà Nội?",
        )


if __name__ == "__main__":
    unittest.main()
