from __future__ import annotations

import unittest

import pandas as pd

from ui.formatters import dataframe_for_display, friendly_column_name, looks_like_money_column


class FormatterRegressionTests(unittest.TestCase):
    def test_aggregate_aliases_have_vietnamese_labels(self) -> None:
        self.assertEqual(friendly_column_name("so_luot_dat_lich"), "Số lượt đặt lịch")
        self.assertEqual(friendly_column_name("so_phieu_kham"), "Số phiếu khám")
        self.assertEqual(friendly_column_name("so_phiếu_kham"), "Số phiếu khám")
        self.assertEqual(friendly_column_name("ten_benh_nhan"), "Tên bệnh nhân")
        self.assertEqual(friendly_column_name("ten_bac_si"), "Tên bác sĩ")

    def test_phieu_kham_count_is_not_money(self) -> None:
        self.assertFalse(looks_like_money_column("so_phieu_kham"))
        self.assertFalse(looks_like_money_column("so_phiếu_kham"))
        self.assertTrue(looks_like_money_column("tong_tien"))
        self.assertTrue(looks_like_money_column("so_tien_con_lai"))

    def test_dataframe_display_does_not_add_currency_to_exam_count(self) -> None:
        df = pd.DataFrame({"ten_bac_si": ["Nguyễn A"], "so_phiếu_kham": [2]})
        out = dataframe_for_display(df)
        self.assertEqual(out.loc[0, "Số phiếu khám"], 2)
        self.assertNotEqual(str(out.loc[0, "Số phiếu khám"]), "2 đ")


if __name__ == "__main__":
    unittest.main()
