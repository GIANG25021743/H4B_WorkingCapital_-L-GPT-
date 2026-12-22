import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from analyze_case import analyze_sme
from core.baseline_evaluate import evaluate as baseline_eval, evaluate_sme_baseline
from core.engine import D, O, eligibility, forecast, read, run_engine_for_sme
from core.evaluate import run as evaluate_run
from core.safety import evaluate_safe
from storage.db import (
    get_analysis_runs,
    get_table_counts,
    load_sme_bundle,
    login_sme_account,
    logout_session,
    register_sme_account,
    seed_from_csv,
    update_accounts_receivable_section,
    update_credit_collateral_section,
    update_credit_files_section,
    update_financial_assessment_section,
    update_sme_profile_section,
    update_weekly_cashflow_section,
    upsert_sme_bundle,
    verify_session,
)
from core.verify import verify, verify_case


class SingleCaseDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls._tmpdir.name) / 'test_working_capital.db'
        cls.counts = seed_from_csv(cls.db_path, data_dir=D, reset=True)

        cls.batch_summaries = {
            r['case_id']: r for r in read(O / 'du_doan_nhu_cau_von_1350_cases.csv')
        }
        cls.batch_recommendations = {
            r['case_id']: r for r in read(O / 'recommendations_draft.csv')
        }
        cls.batch_elig_in_scope = {}
        for r in read(O / 'eligibility_in_scope.csv'):
            cls.batch_elig_in_scope.setdefault(r['case_id'], {})[r['ma_san_pham']] = r
        cls.batch_evaluations = {}
        for r in read(O / 'financing_evaluations_draft.csv'):
            cls.batch_evaluations.setdefault(r['case_id'], []).append(r)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def test_schema_and_seeded_table_counts(self):
        self.assertEqual(self.counts['sme_profiles'], 1350)
        self.assertEqual(self.counts['sme_financial_assessments'], 1350)
        self.assertEqual(self.counts['sme_credit_collateral'], 1350)
        self.assertEqual(self.counts['weekly_cashflow_forecasts'], 1350 * 26)
        self.assertEqual(self.counts['financing_products'], 25)
        self.assertEqual(self.counts['credit_file_items'], 6750)
        self.assertGreater(self.counts['accounts_receivable'], 70000)
        self.assertGreater(self.counts['sales_orders'], 100)
        self.assertEqual(self.counts['case_analysis_runs'], 0)

    def test_parity_with_batch_outputs_for_key_cases(self):
        sample_cases = ('SME0001', 'SME0007', 'SME0009', 'SME0010', 'SME1091', 'SME1350')
        for sid in sample_cases:
            with self.subTest(sme_id=sid):
                res = analyze_sme(
                    sid,
                    db_path=self.db_path,
                    auto_seed=False,
                    include_simulations=True,
                )
                expected_sum = self.batch_summaries[sid]
                actual_sum = res['cashflow_forecast']['summary']
                for k, v in expected_sum.items():
                    self.assertEqual(str(actual_sum[k]), v, f'{sid} summary mismatch on {k}')

                expected_rec = self.batch_recommendations[sid]
                actual_rec = res['recommendation_draft']
                is_zero_need = actual_sum['nhu_cau_von_btc_vnd'] == 0
                for k, v in expected_rec.items():
                    # Khi nhu cầu = 0, không chấm sản phẩm vay theo recommendation-logic.md nên không sinh safety_blockers giả.
                    if is_zero_need and k == 'vpbank_safety_blockers':
                        self.assertEqual(actual_rec[k], '')
                        continue
                    self.assertEqual(str(actual_rec[k]), v, f'{sid} recommendation mismatch on {k}')

                expected_elig = self.batch_elig_in_scope[sid]
                actual_elig_list = (
                    res['eligibility']['eligible_products']
                    + res['eligibility']['rejected_in_scope_products']
                )
                self.assertEqual(len(actual_elig_list), len(expected_elig))
                for item in actual_elig_list:
                    exp_item = expected_elig[item['ma_san_pham']]
                    for k, v in exp_item.items():
                        self.assertEqual(str(item[k]), v, f'{sid}/{item["ma_san_pham"]} elig mismatch on {k}')

                actual_evals = res['financing_evaluations']
                if is_zero_need:
                    self.assertEqual(actual_evals, [])
                    self.assertEqual(res.get('post_financing_simulations', []), [])
                    self.assertEqual(evaluate_sme_baseline(sid, db_path=self.db_path), [])
                    continue

                expected_evals = self.batch_evaluations.get(sid, [])
                self.assertEqual(len(actual_evals), len(expected_evals))
                for act_ev, exp_ev in zip(actual_evals, expected_evals):
                    for k, v in exp_ev.items():
                        # Batch CSV snapshot used fixed 14-day delay; current logic uses customer historical average or marks insufficient data.
                        if k == 'stress_delay14_min_vnd':
                            continue
                        if k == 'phi_pct':
                            self.assertEqual(Decimal(str(act_ev[k])), Decimal(v), f'{sid}/{exp_ev["ma_san_pham"]} eval mismatch on {k}')
                            continue
                        self.assertEqual(str(act_ev[k]), v, f'{sid}/{exp_ev["ma_san_pham"]} eval mismatch on {k}')

    def test_upsert_custom_single_sme_and_save_run(self):
        base_bundle = load_sme_bundle('SME1091', db_path=self.db_path)
        t = base_bundle['tables']
        new_id = 'SME9999'

        profile = dict(t['sme_profile'], sme_id=new_id, ten_doanh_nghiep='Công ty TNHH Thử nghiệm Đơn lẻ')
        assess = dict(t['financial_assessment'], case_id=new_id, sme_id=new_id)
        credit = dict(t['credit_collateral'], case_id=new_id, sme_id=new_id)
        weekly = [dict(r, sme_id=new_id) for r in t['weekly_cashflow_forecasts']]
        ar = [
            dict(r, sme_id=new_id, invoice_id=r['invoice_id'].replace('SME1091', new_id))
            for r in t['accounts_receivable']
        ]
        orders = [
            dict(r, sme_id=new_id, order_id=r['order_id'].replace('SME1091', new_id))
            for r in t['sales_orders']
        ]
        docs = [dict(r, sme_id=new_id) for r in t['credit_file_items']]

        saved_id = upsert_sme_bundle(
            {
                'sme_profile': profile,
                'financial_assessment': assess,
                'credit_collateral': credit,
                'weekly_cashflow': weekly,
                'accounts_receivable': ar,
                'sales_orders': orders,
                'credit_file_items': docs,
            },
            db_path=self.db_path,
        )
        self.assertEqual(saved_id, new_id)

        result = analyze_sme(new_id, db_path=self.db_path, auto_seed=False, save_run=True)
        self.assertEqual(result['sme_id'], new_id)
        self.assertEqual(result['recommendation_draft']['san_pham_de_xuat'], 'P-VPB-FACT')
        self.assertIn('run_id', result)

        runs = get_analysis_runs(new_id, db_path=self.db_path)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]['san_pham_de_xuat'], 'P-VPB-FACT')

    def test_db_constraints_reject_invalid_records(self):
        base_bundle = load_sme_bundle('SME0009', db_path=self.db_path)['tables']
        bad_credit = dict(
            base_bundle['credit_collateral'],
            case_id='SME9998',
            sme_id='SME9998',
            loai_tsbd='khong',
            gia_tri_tsbd_vnd=500000000,
        )
        with self.assertRaises(sqlite3.IntegrityError):
            upsert_sme_bundle(
                {
                    'sme_profile': dict(base_bundle['sme_profile'], sme_id='SME9998'),
                    'financial_assessment': dict(
                        base_bundle['financial_assessment'], case_id='SME9998', sme_id='SME9998'
                    ),
                    'credit_collateral': bad_credit,
                },
                db_path=self.db_path,
            )

    def test_direct_logic_calls_by_sme_id(self):
        s, w = forecast('SME1091', db_path=self.db_path)
        self.assertEqual(s['nhu_cau_von_btc_vnd'], 4035000000)
        self.assertEqual(len(w), 26)

        self.assertEqual(eligibility('SME1091', 'P-VPB-FACT', db_path=self.db_path), [])
        fails_hkd = eligibility('SME1091', 'P-VPB-HKD', db_path=self.db_path)
        self.assertTrue(any(r == 'R01' for r, _ in fails_hkd))

        eng = run_engine_for_sme('SME1091', db_path=self.db_path, auto_seed=False)
        self.assertEqual(eng['sme_id'], 'SME1091')
        self.assertEqual(len(eng['eligibility']), 25)

        b_single = baseline_eval('SME1091', 'P-VPB-FACT', db_path=self.db_path)
        self.assertEqual(b_single['so_tien_tai_tro_vnd'], 4035000000)
        b_all = evaluate_sme_baseline('SME1091', db_path=self.db_path)
        self.assertEqual(len(b_all), 4)

        safe_row, base, stress, delay = evaluate_safe('SME1091', 'P-VPB-FACT', db_path=self.db_path)
        self.assertEqual(safe_row['dat_danh_gia_so_bo'], 1)
        self.assertEqual(len(base), 26)
        self.assertEqual(len(stress), 26)
        self.assertEqual(len(delay), 26)

        ev_res = evaluate_run('SME1091', db_path=self.db_path, auto_seed=False, include_simulations=True)
        ok, checks = verify_case(ev_res)
        self.assertTrue(ok, f'Verification failed: {checks}')

        for sid in ('SME0001', 'SME0007', 'SME0009', 'SME0010', 'SME1091', 'SME1350'):
            v_ok, rep = verify(sid, db_path=self.db_path)
            self.assertTrue(v_ok, f'{sid} verify() failed: {rep}')

    def test_new_account_empty_profile_progressive_onboarding(self):
        reg = register_sme_account(
            username='minhphat_sme',
            password='secret123',
            ten_doanh_nghiep='Công ty TNHH Minh Phát Mới',
            db_path=self.db_path,
        )
        new_sid = reg['sme_id']
        sess = verify_session(reg['session_token'], db_path=self.db_path)
        self.assertEqual(sess['sme_id'], new_sid)

        # Stage 1: Newly created account has only basic business name -> INCOMPLETE_PROFILE diagnostic
        res_stage1 = analyze_sme(new_sid, db_path=self.db_path, auto_seed=False)
        self.assertEqual(res_stage1['analysis_mode'], 'INCOMPLETE_PROFILE')
        self.assertEqual(
            res_stage1['recommendation_draft']['quyet_dinh_so_bo'],
            'chua_du_thong_tin_ho_so_can_cap_nhat',
        )
        self.assertGreater(len(res_stage1['profile_audit']['missing_critical_items']), 5)
        ok1, _ = verify_case(res_stage1)
        self.assertTrue(ok1)

        # Stage 2: Fill Legal Profile + Financial + Credit, but no 26-week cashflow yet -> PRELIMINARY_ELIGIBILITY_ONLY
        update_sme_profile_section(
            new_sid,
            {
                'loai_hinh': 'TNHH',
                'ma_nganh': 'co_khi',
                'so_nam_hoat_dong': 5,
                'so_thang_hoat_dong': 60,
                'co_hoa_don_dien_tu': 1,
            },
            db_path=self.db_path,
        )
        update_financial_assessment_section(
            new_sid,
            {
                'ngay_danh_gia': '2026-12-03',
                'pham_vi_tu_van': 'chi_vpbank',
                'doanh_thu_12_thang_vnd': 50_000_000_000,
                'loi_nhuan_gop_pct': '0.2500',
                'chi_phi_van_hanh_tren_doanh_thu': '0.1800',
                'chi_phi_van_hanh_thang_vnd': 750_000_000,
                'tien_kha_dung_vnd': 600_000_000,
                'so_ngay_co_the_tu_xoay': 7,
                'ngay_chi_trong_yeu': '2026-12-20',
            },
            db_path=self.db_path,
        )
        update_credit_collateral_section(
            new_sid,
            {
                'nhom_no_cic': 1,
                'no_qua_han': 0,
                'ngan_hang_chinh': 'VPBank',
                'han_muc_chua_dung_vnd': 0,
                'lai_suat_han_muc_hien_huu': '0',
                'loai_tsbd': 'khong',
                'gia_tri_tsbd_vnd': 0,
                'cong_no_xac_nhan_vnd': 3_000_000_000,
                'doanh_thu_san_cho_ve_vnd': 0,
                'chi_phi_don_hang_vnd': 0,
                'chung_tu_xuat_vnd': 0,
                'co_chuong_trinh_chuoi': 0,
                'co_bo_chung_tu_xuat': 0,
            },
            db_path=self.db_path,
        )
        res_stage2 = analyze_sme(new_sid, db_path=self.db_path, auto_seed=False)
        self.assertEqual(res_stage2['analysis_mode'], 'PRELIMINARY_ELIGIBILITY_ONLY')
        self.assertGreater(res_stage2['eligibility']['eligible_count'], 0)

        # Stage 3: Add 26-week cashflow + confirmed AR invoice + mark legal docs -> FULL_EVALUATION
        weekly_26 = [
            {
                'tuan': wk,
                'thu_ky_vong_vnd': 900_000_000 if wk != 10 else 3_900_000_000,
                'chi_ky_vong_vnd': 2_200_000_000 if wk in (2, 3) else 750_000_000,
            }
            for wk in range(1, 27)
        ]
        update_weekly_cashflow_section(new_sid, weekly_26, db_path=self.db_path)
        update_accounts_receivable_section(
            new_sid,
            [
                {
                    'invoice_id': f'AR-{new_sid}-0001',
                    'ten_khach_hang': 'Khách hàng Chuỗi Lớn',
                    'phan_loai_khach': 'doanh_nghiep',
                    'ngay_thu_du_kien': '2027-02-08',
                    'gia_tri_vnd': 3_000_000_000,
                    'con_lai_vnd': 3_000_000_000,
                    'trang_thai': 'chua_den_han',
                    'xac_nhan_cong_no': 1,
                    'bo_chung_tu_xuat': 0,
                }
            ],
            db_path=self.db_path,
        )
        update_credit_files_section(
            new_sid,
            [{'ma_ho_so': code, 'trang_thai': 'co_san'} for code in ('dk_kd', 'uy_quyen_cic', 'to_khai_thue', 'sao_ke', 'bctc')],
            db_path=self.db_path,
        )
        res_stage3 = analyze_sme(new_sid, db_path=self.db_path, auto_seed=False, include_simulations=True)
        self.assertEqual(res_stage3['analysis_mode'], 'FULL_EVALUATION')
        self.assertEqual(res_stage3['profile_audit']['completeness_pct'], 100)
        ok3, checks3 = verify_case(res_stage3)
        self.assertTrue(ok3, f'Stage 3 verification failed: {checks3}')

        # Verify demo account login & logout
        demo_login = login_sme_account('sme1091', 'demo123', db_path=self.db_path)
        self.assertEqual(demo_login['sme_id'], 'SME1091')
        logout_session(session_token=demo_login['session_token'], db_path=self.db_path)
        with self.assertRaises(PermissionError):
            verify_session(demo_login['session_token'], db_path=self.db_path)

    def test_missing_sme_raises_key_error(self):
        with self.assertRaises(KeyError):
            analyze_sme('SME_DOES_NOT_EXIST', db_path=self.db_path, auto_seed=False)


if __name__ == '__main__':
    unittest.main()
