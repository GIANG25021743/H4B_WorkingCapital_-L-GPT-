from __future__ import annotations

import unittest

import chat.number_guard as ng

DATA = {
    'cashflow': {'nhu_cau_von_btc_vnd': 4_035_000_000, 'tuan_so_du_thap_nhat': 4, 'so_du_thap_nhat_vnd': -3_157_704_000, 'ngay_chi_trong_yeu': '2026-12-19'},
    'ranking': [
        {'ma_san_pham': 'P-VPB-FACT', 'chi_phi_uoc_tinh_vnd': 116_097_452, 'ty_le_dap_ung': 1.0, 'lai_suat_nam': '0.1370'},
        {'ma_san_pham': 'P-VPB-LIMIT', 'chi_phi_uoc_tinh_vnd': 2_882_890, 'ty_le_dap_ung': 0.033274, 'lai_suat_nam': '0.1045'},
    ],
    'ket_luan_an_toan': 'co_phuong_an_an_toan',
}
SLOTS = ng.build_slots(DATA)


def render(text: str, user: set[str] | None = None):
    return ng.render(text, SLOTS, user)


class NumberGuardTests(unittest.TestCase):
    def test_slots_flatten_numbers_dates_and_numeric_strings(self) -> None:
        self.assertIn('cashflow_nhu_cau_von_btc_vnd', SLOTS)
        self.assertIn('ranking_2_chi_phi_uoc_tinh_vnd', SLOTS)  # danh sách đánh số từ 1
        self.assertEqual(SLOTS['cashflow_ngay_chi_trong_yeu'], '2026-12-19')
        self.assertEqual(str(SLOTS['ranking_1_lai_suat_nam']), '0.1370')  # chuỗi số được hiểu là số
        self.assertNotIn('ranking_1_ma_san_pham', SLOTS)  # chuỗi thường không phải giá trị tính được

    def test_value_and_default_formats(self) -> None:
        out, errs, _ = render('Cần {{cashflow_nhu_cau_von_btc_vnd}}, đáy tuần {{cashflow_tuan_so_du_thap_nhat}}, hạn {{cashflow_ngay_chi_trong_yeu}}.')
        self.assertEqual(errs, [])
        self.assertEqual(out, 'Cần 4.035.000.000 đ, đáy tuần 4, hạn 19/12/2026.')

    def test_money_default_format_for_suffixed_names_and_formulas(self) -> None:
        slots = ng.build_slots({'so_sanh': {'nhu_cau_von_vnd': {'goc': 1_000_000, 'gia_dinh': 3_500_000, 'chenh_lech': 2_500_000}}, 'tuan': 5})
        out, errs, _ = ng.render('{{so_sanh_nhu_cau_von_vnd_gia_dinh}}; {{so_sanh_nhu_cau_von_vnd_gia_dinh - so_sanh_nhu_cau_von_vnd_goc}}; tuần {{tuan}}', slots)
        self.assertEqual(errs, [])
        self.assertEqual(out, '3.500.000 đ; 2.500.000 đ; tuần 5')

    def test_percent_formats(self) -> None:
        out, errs, _ = render('{{ranking_2_ty_le_dap_ung | pct}} và {{ranking_1_lai_suat_nam | pct2}}')
        self.assertEqual(errs, [])
        self.assertEqual(out, '3% và 13,70%')

    def test_formula_uses_exact_decimal_arithmetic(self) -> None:
        out, errs, computed = render('{{ranking_1_chi_phi_uoc_tinh_vnd - ranking_2_chi_phi_uoc_tinh_vnd}}')
        self.assertEqual(errs, [])
        self.assertEqual(out, '113.214.562 đ')
        self.assertIn(113_214_562, computed)

    def test_formula_ratio(self) -> None:
        out, errs, _ = render('{{ranking_2_chi_phi_uoc_tinh_vnd / ranking_1_chi_phi_uoc_tinh_vnd | pct2}}')
        self.assertEqual(errs, [])
        self.assertEqual(out, '2,48%')

    def test_unsafe_or_invalid_expressions_are_rejected(self) -> None:
        for bad in (
            '{{cashflow_nhu_cau_von_btc_vnd % cashflow_tuan_so_du_thap_nhat}}',
            '{{cashflow_nhu_cau_von_btc_vnd // cashflow_tuan_so_du_thap_nhat}}',
            '{{unknown_slot}}',
            '{{cashflow_nhu_cau_von_btc_vnd * 2}}',  # hằng số tự do không được dùng
            '{{cashflow_nhu_cau_von_btc_vnd ** cashflow_tuan_so_du_thap_nhat}}',
            '{{__import__("os").getcwd()}}',
            '{{cashflow_nhu_cau_von_btc_vnd.real}}',
            '{{cashflow_nhu_cau_von_btc_vnd / (cashflow_tuan_so_du_thap_nhat - cashflow_tuan_so_du_thap_nhat)}}',
            '{{cashflow_nhu_cau_von_btc_vnd | euro}}',
            '{{cashflow_ngay_chi_trong_yeu | vnd}}',
            '{{cashflow_nhu_cau_von_btc_vnd | ngay}}',
            '{{cashflow_ngay_chi_trong_yeu + cashflow_tuan_so_du_thap_nhat}}',
        ):
            _, errs, _ = render(bad)
            self.assertTrue(errs, bad)

    def test_literal_numbers_written_by_ai_are_rejected(self) -> None:
        for bad in ('Đáy ở tuần 9.', 'Lãi suất 8,5%.', 'Vay 45 ngày.', 'Cần 5.200.000.000 đ.', 'Nhu cầu 4035000000.'):
            _, errs, _ = render(bad)
            self.assertTrue(errs, bad)

    def test_spelled_out_amounts_are_rejected(self) -> None:
        for bad in ('Cần khoảng bốn tỷ đồng.', 'Chi phí khoảng ba phần trăm.', 'Thiếu hai trăm triệu.'):
            _, errs, _ = render(bad)
            self.assertTrue(errs, bad)

    def test_allowed_literals(self) -> None:
        for ok in ('Gói P-VPB-FACT đứng đầu.', 'Dự báo 26 tuần cho thấy đáy.', 'Gói #1 phủ đủ, gói thứ 2 phủ ít hơn.', 'Top 3 gói được xếp hạng.'):
            _, errs, _ = render(ok)
            self.assertEqual(errs, [], ok)

    def test_numbers_the_user_said_may_be_repeated(self) -> None:
        user = ng.allowed_literals('Nếu mình vay 2 tỷ trong 45 ngày', 'Số tiền muốn vay: 3.000.000.000 đ')
        _, errs, _ = render('Khoản 2 tỷ trong 45 ngày hay 3.000.000.000 đ đều chưa được mô phỏng.', user)
        self.assertEqual(errs, [])
        _, errs, _ = render('Khoản 7 tỷ thì sao.', user)
        self.assertTrue(errs)

    def test_placeholder_content_is_not_mistaken_for_literal_digits(self) -> None:
        _, errs, _ = render('Gói {{ranking_1_chi_phi_uoc_tinh_vnd}} và {{ranking_2_chi_phi_uoc_tinh_vnd}}.')
        self.assertEqual(errs, [])


if __name__ == '__main__':
    unittest.main()
