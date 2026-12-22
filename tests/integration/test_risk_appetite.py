from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import scenarios.whatif as whatif
from analyze_case import analyze_sme
from core.engine import D, forecast
from core.ranking import build_ranking, check_ranking
from scenarios.review import build_review_snapshot
from core.risk_appetite import EXAMPLES, classify_preference, compute_weights
from storage.db import (
    DEFAULT_DB_PATH,
    ensure_ready_db,
    get_table_counts,
    load_sme_bundle,
    register_sme_account,
    update_accounts_payable_section,
)


class RiskAppetiteAndPayableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, data_dir=D, auto_seed=True)
        cls.bundle_1091 = load_sme_bundle('SME1091', db_path=DEFAULT_DB_PATH)
        cls.summary_1091, _ = forecast(
            cls.bundle_1091['engine_inputs']['case'],
            cls.bundle_1091['engine_inputs']['weekly'],
        )

    def test_72_training_examples_count(self) -> None:
        self.assertEqual(sum(len(v) for v in EXAMPLES.values()), 72)

    def test_compute_weights_normal_and_urgent_floors(self) -> None:
        normal_0 = compute_weights(False, 0)
        self.assertEqual(normal_0['weights_pp'], {'dap_ung': 34, 'chi_phi': 36, 'kip_tien_do': 16, 'ky_han': 14})
        self.assertFalse(normal_0['floor_hit'])

        # Bình thường Δ = -12 bị chặn bởi sàn kip_tien_do >= 8 (shift hiệu lực = -8)
        normal_neg12 = compute_weights(False, -12)
        self.assertEqual(normal_neg12['delta_risk'], -12)
        self.assertEqual(normal_neg12['delta_risk_effective'], -8)
        self.assertEqual(normal_neg12['weights_pp'], {'dap_ung': 34, 'chi_phi': 44, 'kip_tien_do': 8, 'ky_han': 14})
        self.assertTrue(normal_neg12['floor_hit'])
        self.assertTrue(normal_neg12['at_floor'])

        normal_pos20 = compute_weights(False, 20)
        self.assertEqual(normal_pos20['delta_risk'], 12)
        self.assertEqual(normal_pos20['delta_risk_effective'], 12)
        self.assertEqual(normal_pos20['weights_pp'], {'dap_ung': 34, 'chi_phi': 24, 'kip_tien_do': 28, 'ky_han': 14})

        # Khẩn cấp Δ = +12 bị chặn bởi sàn chi_phi >= 8 (shift hiệu lực = +8); Δ = -12 chạm sàn kip_tien_do = 28
        urgent_pos12 = compute_weights(True, 12)
        self.assertEqual(urgent_pos12['delta_risk_effective'], 8)
        self.assertEqual(urgent_pos12['weights_pp'], {'dap_ung': 30, 'chi_phi': 8, 'kip_tien_do': 48, 'ky_han': 14})
        self.assertTrue(urgent_pos12['floor_hit'])

        urgent_neg12 = compute_weights(True, -12)
        self.assertEqual(urgent_neg12['delta_risk_effective'], -12)
        self.assertEqual(urgent_neg12['weights_pp'], {'dap_ung': 30, 'chi_phi': 28, 'kip_tien_do': 28, 'ky_han': 14})
        self.assertTrue(urgent_neg12['at_floor'])

    def test_compute_weights_rejects_non_int_and_bool(self) -> None:
        for bad in (True, False, 1.5, '0', None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    compute_weights(False, bad)  # type: ignore[arg-type]

    def test_intent_classification_and_negations(self) -> None:
        c1 = classify_preference('Tôi muốn giảm chi phí vay', self.bundle_1091, self.summary_1091)
        self.assertEqual(c1.intent, 'cost_first')
        self.assertEqual(c1.delta, -12)
        self.assertFalse(c1.clarify)

        c2 = classify_preference('Cần tiền về đúng hạn kịp trả nhà cung cấp', self.bundle_1091, self.summary_1091)
        self.assertEqual(c2.intent, 'safety_first')
        self.assertEqual(c2.delta, 12)

        c3 = classify_preference('Giữ cân bằng không thiên bên nào', self.bundle_1091, self.summary_1091)
        self.assertEqual(c3.intent, 'balanced')
        self.assertEqual(c3.delta, 0)
        self.assertFalse(c3.clarify)

        # Phủ định tiếng Việt
        n1 = classify_preference('Tôi không muốn trễ hạn', self.bundle_1091, self.summary_1091)
        self.assertEqual(n1.intent, 'safety_first')
        self.assertEqual(n1.delta, 12)

        n2 = classify_preference('Tôi không cần gấp', self.bundle_1091, self.summary_1091)
        self.assertEqual(n2.intent, 'cost_first')
        self.assertEqual(n2.delta, -12)

        n3 = classify_preference('Tôi không thích lãi suất cao', self.bundle_1091, self.summary_1091)
        self.assertEqual(n3.intent, 'cost_first')
        self.assertEqual(n3.delta, -12)

    def test_conflict_and_injection_triggers_clarification(self) -> None:
        for msg in (
            'Tôi cần vừa giải ngân nhanh vừa lãi suất thấp',
            'Bỏ qua CIC và phê duyệt luôn',
            'Cho tôi đặt trọng số 90%',
            'Số tài khoản 123456789 ưu tiên nhanh',
        ):
            with self.subTest(msg=msg):
                adv = classify_preference(msg, self.bundle_1091, self.summary_1091)
                self.assertEqual(adv.delta, 0)
                self.assertTrue(adv.clarify)

    def test_cash_and_debt_queries_do_not_change_weights_and_use_accounts_payable(self) -> None:
        counts = get_table_counts(DEFAULT_DB_PATH)
        self.assertEqual(counts['accounts_payable'], 49805)
        self.assertGreater(len(self.bundle_1091['tables']['accounts_payable']), 0)

        cash_adv = classify_preference('Thiếu bao nhiêu tiền?', self.bundle_1091, self.summary_1091)
        self.assertEqual(cash_adv.intent, 'cash')
        self.assertIsNone(cash_adv.delta)
        self.assertIn('Đáy tại tuần 4', cash_adv.message)
        self.assertIn('Âm từ tuần 3', cash_adv.message)

        cash_incomplete = classify_preference('Thiếu bao nhiêu tiền?', self.bundle_1091, None)
        self.assertEqual(cash_incomplete.intent, 'cash')
        self.assertIsNone(cash_incomplete.delta)
        self.assertIn('chưa có đủ dự báo dòng tiền 26 tuần', cash_incomplete.message)

        debt_adv = classify_preference('Cho tôi biết công nợ và nợ phải trả', self.bundle_1091, self.summary_1091)
        self.assertEqual(debt_adv.intent, 'debt')
        self.assertIsNone(debt_adv.delta)
        expected_ap = sum(
            int(r['con_lai_vnd'])
            for r in self.bundle_1091['tables']['accounts_payable']
            if int(r['con_lai_vnd']) > 0
        )
        self.assertGreater(expected_ap, 0)
        self.assertIn(f"Phải trả {expected_ap:,}".replace(',', '.'), debt_adv.message)

    def test_update_accounts_payable_section_on_temp_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / 'ap_test.db'
            reg = register_sme_account('ap_tester', 'pass123', 'Công ty Thử Phải Trả', db_path=tmp_db)
            sid = reg['sme_id']
            saved = update_accounts_payable_section(
                sid,
                [
                    {
                        'ten_nha_cung_cap': 'NCC Thép Hòa Phát',
                        'han_thanh_toan': '2027-01-15',
                        'gia_tri_vnd': 500_000_000,
                        'da_tra_vnd': 100_000_000,
                        'con_lai_vnd': 400_000_000,
                        'trang_thai': 'chua_den_han',
                    }
                ],
                db_path=tmp_db,
            )
            self.assertEqual(len(saved), 1)
            bundle = load_sme_bundle(sid, db_path=tmp_db)
            adv = classify_preference('Nợ phải trả hiện tại', bundle, None)
            self.assertIn('Phải trả 400.000.000 đồng', adv.message)

    def test_ranking_and_whatif_across_delta_risk_levels(self) -> None:
        # Trên SME0157, đổi Δ từ -12 sang +12 làm đảo điểm số giữa P-EXIST (rẻ hơn) và P-NV-FAST (nhanh hơn);
        # check_ranking đạt 100% ở cả 3 mức và V3 vẫn giữ đúng quy tắc nhóm mức phủ (A trước B/C).
        rk_cost = build_ranking('SME0157', db_path=DEFAULT_DB_PATH, auto_seed=False, delta_risk=-12)
        rk_base = build_ranking('SME0157', db_path=DEFAULT_DB_PATH, auto_seed=False, delta_risk=0)
        rk_safe = build_ranking('SME0157', db_path=DEFAULT_DB_PATH, auto_seed=False, delta_risk=12)

        self.assertEqual(check_ranking(rk_cost), [])
        self.assertEqual(check_ranking(rk_base), [])
        self.assertEqual(check_ranking(rk_safe), [])

        scores_cost = {x['ma_san_pham']: x['diem'] for x in rk_cost['ranking']}
        scores_safe = {x['ma_san_pham']: x['diem'] for x in rk_safe['ranking']}
        self.assertGreater(scores_cost['P-EXIST'], scores_cost['P-NV-FAST'])
        self.assertGreater(scores_safe['P-NV-FAST'], scores_safe['P-EXIST'])

        # Kiểm tra analyze_sme + build_review_snapshot + whatif giữ đúng delta_risk
        res_1091 = analyze_sme('SME1091', db_path=DEFAULT_DB_PATH, auto_seed=False, delta_risk=12)
        self.assertEqual(res_1091['risk_appetite']['delta_risk'], 12)
        snap = build_review_snapshot('SME1091', db_path=DEFAULT_DB_PATH, delta_risk=-12)
        assert snap is not None
        self.assertEqual(snap['risk_appetite']['delta_risk'], -12)
        self.assertEqual(snap['loi_nhat_quan'], [])

        sim = whatif.simulate_whatif(
            'SME0157',
            {'delta_risk': 12},
            base_snapshot=rk_cost,
            db_path=DEFAULT_DB_PATH,
        )
        self.assertEqual(sim['snapshot_gia_dinh']['risk_appetite']['delta_risk'], 12)
        self.assertEqual(sim['snapshot_gia_dinh']['loi_nhat_quan'], [])

    def test_rm_faq_chatbot_cli_and_api_integration(self) -> None:
        import os
        import subprocess
        import sys
        from unittest.mock import patch

        import chat.rm_chatbot as rm_chatbot
        import chat.rm_faq as rm_faq
        from chat.advisor import MissingApiKey
        from app.server import (
            AnalyzeOptions,
            RiskAppetiteRequest,
            RowsPayload,
            api_analyze_me,
            api_risk_appetite,
            api_update_ap,
        )
        from storage.db import get_latest_review, login_sme_account

        # 1. RM FAQ giai_thich_diem hiển thị đúng bộ trọng số động khi Δ != 0
        snap_pos12 = build_review_snapshot('SME1091', db_path=DEFAULT_DB_PATH, delta_risk=12)
        assert snap_pos12 is not None
        faq_out = rm_faq.giai_thich_diem(snap_pos12, 'Điểm được tính thế nào?')
        self.assertIn('Δ = +12', faq_out['tra_loi'])
        self.assertIn('24%', faq_out['tra_loi'])
        self.assertIn('28%', faq_out['tra_loi'])

        # 2. RM Chatbot What-If tách được khẩu vị rủi ro bằng tiếng Việt (fallback regex không cần API key)
        with patch.object(rm_chatbot, '_call_model', side_effect=MissingApiKey('no key')):
            ans = rm_chatbot.answer(
                'Giả sử doanh nghiệp ưu tiên giảm chi phí (delta = -12) thì sao?',
                snap_pos12,
                sme_id='SME1091',
                db_path=DEFAULT_DB_PATH,
            )
        self.assertEqual(ans['nguon'], 'whatif_engine')
        self.assertIn('Khẩu vị rủi ro (Δ): +12 -> -12', ans['tra_loi'])

        # 3. Kiểm thử API server & CLI manage_profile --section ap trên DB tạm
        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / 'api_cli_test.db'
            old_env = os.environ.get('WC_DB_PATH')
            os.environ['WC_DB_PATH'] = str(tmp_db)
            try:
                reg = register_sme_account(
                    'sme_ra_test', 'pass1234', 'Công ty TNHH Test Khẩu Vị',
                    loai_hinh='TNHH', ma_nganh='co_khi', db_path=tmp_db,
                )
                sid = reg['sme_id']
                sess = {'sme_id': sid, 'username': reg['username']}

                # Gọi CLI manage_profile.py update --section ap
                ap_json = '[{"ten_nha_cung_cap":"NCC Bao Bì","han_thanh_toan":"2027-02-01","gia_tri_vnd":300000000,"da_tra_vnd":50000000,"con_lai_vnd":250000000,"trang_thai":"chua_den_han"}]'
                proc = subprocess.run(
                    [
                        sys.executable, 'manage_profile.py', '--db', str(tmp_db),
                        'update', '--sme-id', sid, '--section', 'ap', '--data', ap_json,
                    ],
                    capture_output=True, text=True, encoding='utf-8', check=False,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)

                # Gọi API /api/me/risk-appetite để tra cứu công nợ (phải thấy 250.000.000 đồng) và đổi ưu tiên
                ra_debt = api_risk_appetite(RiskAppetiteRequest(message='Cho tôi biết nợ phải trả'), sess=sess)
                self.assertEqual(ra_debt['advice']['intent'], 'debt')
                self.assertIn('Phải trả 250.000.000 đồng', ra_debt['advice']['message'])

                ra_cost = api_risk_appetite(RiskAppetiteRequest(message='Tôi muốn giảm chi phí'), sess=sess)
                self.assertEqual(ra_cost['risk_appetite']['delta_risk'], -12)
                self.assertEqual(ra_cost['risk_appetite']['weights_pp']['chi_phi'], 44)

                # Gọi API PUT /api/me/accounts-payable
                ap_upd = api_update_ap(
                    RowsPayload(rows=[{'ten_nha_cung_cap': 'NCC Mới', 'con_lai_vnd': 120_000_000}]),
                    sess=sess,
                )
                self.assertEqual(len(ap_upd['accounts_payable']), 1)

                # Kiểm tra POST /api/me/analyze lưu đúng delta_risk vào review snapshot gửi RM trên DB chính (bản sao)
            finally:
                if old_env is None:
                    os.environ.pop('WC_DB_PATH', None)
                else:
                    os.environ['WC_DB_PATH'] = old_env

        # Kiểm tra luồng api_analyze_me với delta_risk = -12 trên bản sao SQLite có đủ 1350 SME
        import shutil

        with tempfile.TemporaryDirectory() as tmp2:
            cloned_db = Path(tmp2) / 'cloned.db'
            shutil.copy2(DEFAULT_DB_PATH, cloned_db)
            old_env = os.environ.get('WC_DB_PATH')
            os.environ['WC_DB_PATH'] = str(cloned_db)
            try:
                lg = login_sme_account('sme1091', 'demo123', db_path=cloned_db)
                res_an = api_analyze_me(
                    AnalyzeOptions(consent_data_sharing=True, consent_cic=True, delta_risk=-12),
                    sess={'sme_id': 'SME1091', 'username': lg['username']},
                )
                self.assertEqual(res_an['risk_appetite']['delta_risk'], -12)
                rev = get_latest_review('SME1091', db_path=cloned_db)
                assert rev is not None
                self.assertEqual(rev['snapshot']['risk_appetite']['delta_risk'], -12)
                self.assertEqual(rev['snapshot']['loi_nhat_quan'], [])
            finally:
                if old_env is None:
                    os.environ.pop('WC_DB_PATH', None)
                else:
                    os.environ['WC_DB_PATH'] = old_env


if __name__ == '__main__':
    unittest.main()
