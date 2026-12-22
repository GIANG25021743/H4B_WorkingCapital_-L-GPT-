from __future__ import annotations

import unittest
from unittest.mock import patch

import chat.rm_chatbot as rm_chatbot
import chat.rm_faq as rm_faq
import scenarios.whatif as whatif
from chat.advisor import MissingApiKey
from scenarios.review import build_review_snapshot
from storage.db import DEFAULT_DB_PATH, ensure_ready_db, load_sme_bundle


class WhatIfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.sme_id = 'SME1091'
        cls.base_snapshot = build_review_snapshot(cls.sme_id, db_path=DEFAULT_DB_PATH)
        assert cls.base_snapshot is not None

    def test_simulate_does_not_mutate_db(self) -> None:
        before = load_sme_bundle(self.sme_id, db_path=DEFAULT_DB_PATH)['raw_merged_case'].copy()
        sim = whatif.simulate_whatif(
            self.sme_id,
            {'tien_kha_dung_vnd': 50_000_000_000, 'gia_tri_tsbd_vnd': 10_000_000_000},
            base_snapshot=self.base_snapshot,
            db_path=DEFAULT_DB_PATH,
        )
        after = load_sme_bundle(self.sme_id, db_path=DEFAULT_DB_PATH)['raw_merged_case']
        self.assertEqual(before['tien_kha_dung_vnd'], after['tien_kha_dung_vnd'])
        self.assertEqual(before['gia_tri_tsbd_vnd'], after['gia_tri_tsbd_vnd'])
        self.assertEqual(sim['so_sanh']['nhu_cau_von_vnd']['gia_dinh'], 0)
        self.assertEqual(sim['so_sanh']['ket_luan_an_toan']['gia_dinh'], 'khong_can_von')

    def test_weekly_cashflow_adjustments(self) -> None:
        base_min = self.base_snapshot['cashflow']['so_du_thap_nhat_vnd']
        sim = whatif.simulate_whatif(
            self.sme_id,
            {'weekly_adjustments': {'thu_pct_change': -0.10}},
            base_snapshot=self.base_snapshot,
            db_path=DEFAULT_DB_PATH,
        )
        self.assertLess(sim['so_sanh']['day_dong_tien_vnd']['gia_dinh'], base_min)
        self.assertGreaterEqual(
            sim['so_sanh']['nhu_cau_von_vnd']['gia_dinh'],
            self.base_snapshot['nhu_cau_von_vnd'],
        )

    def test_week_specific_delta(self) -> None:
        base_min = self.base_snapshot['cashflow']['so_du_thap_nhat_vnd']
        trough_wk = int(self.base_snapshot['cashflow']['tuan_so_du_thap_nhat'])
        sim = whatif.simulate_whatif(
            self.sme_id,
            {'weekly_adjustments': {'week_overrides': [{'tuan': trough_wk, 'chi_delta_vnd': 100_000_000}]}},
            base_snapshot=self.base_snapshot,
            db_path=DEFAULT_DB_PATH,
        )
        self.assertEqual(sim['so_sanh']['day_dong_tien_vnd']['gia_dinh'], base_min - 100_000_000)

    def test_invalid_override_rejected(self) -> None:
        with self.assertRaises(ValueError):
            whatif.simulate_whatif(self.sme_id, {'nhom_no_cic': 9}, base_snapshot=self.base_snapshot)
        with self.assertRaises(ValueError):
            whatif.simulate_whatif(self.sme_id, {'doanh_thu_12_thang_vnd': -100}, base_snapshot=self.base_snapshot)

    def test_is_whatif_no_false_positives_on_faqs(self) -> None:
        for faq in rm_faq.FAQS:
            self.assertFalse(
                rm_chatbot.is_whatif_question(faq.goi_y),
                f'FAQ "{faq.goi_y}" không nên bị nhận nhầm là what-if',
            )
        self.assertTrue(rm_chatbot.is_whatif_question('Giả sử doanh nghiệp có thêm TSBĐ bất động sản 3 tỷ thì sao?'))
        self.assertTrue(rm_chatbot.is_whatif_question('Nếu thu giảm 10% thì nhu cầu vốn tăng bao nhiêu?'))
        self.assertTrue(rm_chatbot.is_whatif_question('Thử tính lại nếu tuần 5 giảm chi 200 triệu'))

    def test_chatbot_whatif_fallback_without_api_key(self) -> None:
        with patch.object(rm_chatbot, '_call_model', side_effect=MissingApiKey('no key')):
            res = rm_chatbot.answer(
                'Giả sử tiền khả dụng là 50 tỷ thì nhu cầu vốn còn bao nhiêu?',
                self.base_snapshot,
                sme_id=self.sme_id,
                db_path=DEFAULT_DB_PATH,
            )
        self.assertEqual(res['nguon'], 'whatif_engine')
        self.assertEqual(res['modules'], ['rm-whatif'])
        self.assertEqual(res['whatif']['nhu_cau_von_vnd']['gia_dinh'], 0)
        self.assertIn('giả định', res['tra_loi'].lower())

    def test_chatbot_whatif_with_mocked_ai_allows_new_engine_numbers(self) -> None:
        sim_expected = whatif.simulate_whatif(
            self.sme_id,
            {'weekly_adjustments': {'thu_pct_change': -0.10}},
            base_snapshot=self.base_snapshot,
            db_path=DEFAULT_DB_PATH,
        )
        new_need = sim_expected['so_sanh']['nhu_cau_von_vnd']['gia_dinh']

        calls = [
            {'changes': [{'weekly': 'thu', 'pct': -10}]},  # AI chỉ chép số người dùng nói, code tính -10% -> -0,10
            {
                # AI không tự viết số: dùng chỗ giữ chỗ, hệ thống điền giá trị từ kết quả engine
                'tra_loi': '**Kết quả tính thử giả định:** Nhu cầu vốn mới là {{so_sanh_nhu_cau_von_vnd_gia_dinh}}.',
                'can_xac_minh': ['Đối chiếu doanh thu thực tế.'],
            },
        ]
        with patch.object(rm_chatbot, '_call_model', side_effect=calls):
            res = rm_chatbot.answer(
                'Giả sử dòng thu giảm 10% thì nhu cầu vốn là bao nhiêu?',
                self.base_snapshot,
                sme_id=self.sme_id,
                db_path=DEFAULT_DB_PATH,
            )
        self.assertEqual(res['nguon'], 'whatif_ai')
        self.assertEqual(res['whatif']['nhu_cau_von_vnd']['gia_dinh'], new_need)
        self.assertIn(whatif._vnd(new_need), res['tra_loi'])  # số do hệ thống điền
        self.assertNotIn('{{', res['tra_loi'])

    def test_chatbot_whatif_rejects_hallucinated_number_and_falls_back_to_engine(self) -> None:
        calls = [
            {'changes': [{'field': 'tien_kha_dung_vnd', 'op': 'set', 'value': 5_000_000_000}]},
            {'tra_loi': 'Nhu cầu vốn là 999.888.777 đ', 'can_xac_minh': []},
            {'tra_loi': 'Nhu cầu vốn là 999.888.777 đ', 'can_xac_minh': []},
        ]
        with patch.object(rm_chatbot, '_call_model', side_effect=calls):
            res = rm_chatbot.answer(
                'Giả sử tiền mặt đầu kỳ là 5 tỷ thì sao?',
                self.base_snapshot,
                sme_id=self.sme_id,
                db_path=DEFAULT_DB_PATH,
            )
        # Bị check_answer chặn số bịa -> fallback sang kết quả engine tất định
        self.assertEqual(res['nguon'], 'whatif_engine')
        self.assertNotIn('999.888.777', res['tra_loi'])

    def test_normal_faq_still_works(self) -> None:
        res = rm_chatbot.answer(
            'Doanh nghiệp thiếu vốn bao nhiêu?',
            self.base_snapshot,
            sme_id=self.sme_id,
            db_path=DEFAULT_DB_PATH,
        )
        self.assertEqual(res['nguon'], 'soan_san')
        self.assertEqual(res['faq_id'], 'nhu_cau_von')


if __name__ == '__main__':
    unittest.main()
