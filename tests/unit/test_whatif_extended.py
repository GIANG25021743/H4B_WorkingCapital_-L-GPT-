from __future__ import annotations

import os
import unittest
from datetime import date, timedelta
from unittest import mock

import chat.sme_chatbot as sme_chatbot
import scenarios.whatif as whatif
import scenarios.whatif_changes as whatif_changes
from scenarios.review import build_review_snapshot
from storage.db import DEFAULT_DB_PATH, ensure_ready_db, load_sme_bundle


class ExtendedWhatIfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.env = mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '0', 'SEMANTIC_ROUTER': 'off'})
        cls.env.start()
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.sme_id = 'SME1091'
        cls.base = build_review_snapshot(cls.sme_id, db_path=DEFAULT_DB_PATH)
        assert cls.base is not None

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()

    def test_loan_amount_override_runs_full_post_financing_simulation(self) -> None:
        sim = whatif.simulate_whatif(
            self.sme_id,
            {'so_tien_vay_vnd': 2_000_000_000},
            base_snapshot=self.base,
            db_path=DEFAULT_DB_PATH,
        )
        ct = sim['so_sanh']['chi_tiet_tai_tro']['gia_dinh']
        self.assertIsNotNone(ct)
        self.assertEqual(ct['so_tien_vay_vnd'], 2_000_000_000)
        self.assertGreater(ct['tong_phai_tra_vnd'], 2_000_000_000)
        self.assertIsNotNone(ct['so_du_thap_nhat_sau_vay_vnd'])
        self.assertTrue(len(sim['so_sanh']['giai_thich_tac_dong']) >= 1)

    def test_tenor_disbursement_repayment_and_fee_overrides(self) -> None:
        as_of = date.fromisoformat(self.base['sme_summary']['ngay_danh_gia'])
        disb = (as_of + timedelta(days=5)).isoformat()
        repay = (as_of + timedelta(days=65)).isoformat()
        sim = whatif.simulate_whatif(
            self.sme_id,
            {
                'so_tien_vay_vnd': 1_500_000_000,
                'ngay_giai_ngan': disb,
                'ngay_tra_no': repay,
                'lai_suat_delta_pt': -1.0,
                'phi_khoan_vay_delta_pt': -0.2,
            },
            base_snapshot=self.base,
            db_path=DEFAULT_DB_PATH,
        )
        ct = sim['so_sanh']['chi_tiet_tai_tro']['gia_dinh']
        self.assertEqual(ct['ngay_giai_ngan'], disb)
        self.assertEqual(ct['ngay_dao_han'], repay)
        self.assertEqual(ct['so_ngay_su_dung_von'], 60)

        # Kiểm tra ky_han_vay_ngay độc lập
        sim_tenor = whatif.simulate_whatif(
            self.sme_id,
            {'ky_han_vay_ngay': 45},
            base_snapshot=self.base,
            db_path=DEFAULT_DB_PATH,
        )
        self.assertEqual(sim_tenor['so_sanh']['chi_tiet_tai_tro']['gia_dinh']['so_ngay_su_dung_von'], 45)

    def test_supplier_deferral_shifts_outflows_and_reduces_need(self) -> None:
        sim = whatif.simulate_whatif(
            self.sme_id,
            {'gian_han_ncc_ngay': 14},
            base_snapshot=self.base,
            db_path=DEFAULT_DB_PATH,
        )
        self.assertLessEqual(
            sim['so_sanh']['nhu_cau_von_vnd']['gia_dinh'],
            sim['so_sanh']['nhu_cau_von_vnd']['goc'],
        )
        self.assertTrue(any('Giãn thanh toán nhà cung cấp' in x for x in sim['thay_doi_ap_dung']))

    def test_parse_combined_natural_language_whatif(self) -> None:
        q = 'Nếu vay 2 tỷ trong 60 ngày, lãi suất giảm 1%, phí vay giảm 0.5% và giãn nhà cung cấp 14 ngày thì sao?'
        ov = whatif.parse_whatif_from_text(q)
        self.assertEqual(ov.get('so_tien_vay_vnd'), 2_000_000_000)
        self.assertEqual(ov.get('ky_han_vay_ngay'), 60)
        self.assertEqual(ov.get('lai_suat_delta_pt'), -1.0)
        self.assertEqual(ov.get('phi_khoan_vay_delta_pt'), -0.5)
        self.assertEqual(ov.get('gian_han_ncc_ngay'), 14)

        res = sme_chatbot.answer(q, self.sme_id, self.base, '', db_path=DEFAULT_DB_PATH)
        self.assertEqual(res['nguon'], 'tinh_thu')
        self.assertIn('Chi tiết tài trợ', res['tra_loi'])
        self.assertIn('Dòng tiền sau vay', res['tra_loi'])
        self.assertIn('Nhận định tác động', res['tra_loi'])

    def test_whatif_changes_resolve_new_scenarios(self) -> None:
        case = load_sme_bundle(self.sme_id, db_path=DEFAULT_DB_PATH)['raw_merged_case']
        ov = whatif_changes.resolve_changes(
            [
                {'scenario': 'so_tien_vay_vnd', 'value': 2_000_000_000},
                {'scenario': 'ky_han_vay_ngay', 'value': 90},
                {'scenario': 'gian_han_ncc_ngay', 'value': 14},
            ],
            'Nếu vay 2 tỷ trong 90 ngày và giãn nhà cung cấp 14 ngày',
            case,
        )
        self.assertEqual(ov['so_tien_vay_vnd'], 2_000_000_000)
        self.assertEqual(ov['ky_han_vay_ngay'], 90)
        self.assertEqual(ov['gian_han_ncc_ngay'], 14)


if __name__ == '__main__':
    unittest.main()
