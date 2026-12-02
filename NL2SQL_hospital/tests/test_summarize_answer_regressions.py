from __future__ import annotations

import unittest

import pandas as pd

from online.summarize_answer import _build_answer


class SummarizeAnswerRegressionTests(unittest.TestCase):
    def test_patient_count_answer_is_natural(self) -> None:
        df = pd.DataFrame({"so_benh_nhan": [30]})
        answer = _build_answer(
            df,
            question="Có bao nhiêu bệnh nhân trong hệ thống?",
            spec={"intent": "patient_count", "required_outputs": ["benh_nhan.ma_benh_nhan"]},
        )
        self.assertEqual(answer, "Có tổng cộng 30 bệnh nhân trong hệ thống.")

    def test_patient_debt_zero_answer_is_clear(self) -> None:
        df = pd.DataFrame({"tong_no_vien_phi": [0]})
        answer = _build_answer(
            df,
            question="Tôi còn nợ viện phí không?",
            spec={"intent": "patient_self_debt_status", "required_outputs": ["hoa_don.so_tien_con_lai"]},
        )
        self.assertEqual(answer, "Bạn hiện không còn nợ viện phí.")


if __name__ == "__main__":
    unittest.main()
