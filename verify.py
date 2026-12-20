"""Independent safety & output invariant verification for a single evaluated SME by sme_id."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from engine import DEFAULT_DB_PATH, n
from evaluate import run as evaluate_sme


def verify_case(result: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    """Independently verify financial and safety invariants on a single SME's evaluation output."""
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool) -> None:
        checks.append({'test': name, 'passed': bool(ok)})

    sid = result['sme_id']
    mode = result.get('analysis_mode', 'FULL_EVALUATION')
    s = result['cashflow_forecast']['summary']
    r = result['recommendation_draft']

    if mode != 'FULL_EVALUATION':
        check('case identity consistent', sid == result['case_id'] == r['case_id'])
        check('incomplete profile never recommends loan', not r.get('san_pham_de_xuat'))
        check(
            'incomplete profile never approves or publishes',
            n(r, 'loan_approved') == 0 and n(r, 'customer_visible') == 0 and n(r, 'can_rm_xac_minh') == 1,
        )
        return all(x['passed'] for x in checks), checks

    w = result['cashflow_forecast'].get('weekly_26')
    elig_in = (
        result['eligibility']['eligible_products']
        + result['eligibility']['rejected_in_scope_products']
    )
    ev = {x['ma_san_pham']: x for x in result['financing_evaluations']}
    r = result['recommendation_draft']

    check('case identity consistent', sid == result['case_id'] == s['case_id'] == r['case_id'])
    if w is not None:
        check('weeks 1..26 complete', len(w) == 26 and [n(x, 'tuan') for x in w] == list(range(1, 27)))
    check(
        'BRD buffer gap formula',
        n(s, 'nhu_cau_von_brd25_vnd') == max(0, n(s, 'muc_an_toan_brd25_vnd') - n(s, 'so_du_thap_nhat_vnd')),
    )
    check('in-scope eligibility flags valid', all(n(x, 'trong_pham_vi') == 1 for x in elig_in))
    check(
        'all ten rule flags consistent',
        all(n(x, 'phu_hop') == int(all(n(x, f'R{i:02d}_pass') for i in range(1, 11))) for x in elig_in),
    )

    elig_map = {x['ma_san_pham']: x for x in elig_in}
    chosen_pid = r['san_pham_de_xuat']
    if chosen_pid:
        sel = ev.get(chosen_pid)
        check(
            'draft uses eligible passing product',
            chosen_pid in elig_map
            and n(elig_map[chosen_pid], 'phu_hop') == 1
            and sel is not None
            and n(sel, 'dat_danh_gia_so_bo') == 1,
        )
        if sel is not None:
            check('selected full funding coverage', n(sel, 'so_tien_tai_tro_vnd') >= n(sel, 'nhu_cau_vnd'))
            check(
                'selected within tenor limit and deadline',
                n(sel, 'so_ngay_su_dung_von') <= 1.5 * n(sel, 'ky_han_toi_da_ngay')
                and sel['ngay_giai_ngan_gia_dinh'] <= sel['ngay_chi_dung_de_tinh']
                and n(sel, 'kip_tien_do') == 1,
            )
            check(
                'selected named sources cover principal plus cost',
                bool(sel['repayment_sources'])
                and n(sel, 'repayment_source_total_vnd') >= n(sel, 'repayment_total_vnd'),
            )
            check(
                'selected simulated balance always at least buffer',
                n(sel, 'post_min_balance_vnd') >= n(s, 'muc_an_toan_btc_vnd')
                and n(sel, 'post_negative_weeks') == 0,
            )
            check(
                'selected product requires document verification',
                bool(sel['product_docs_to_verify'])
                and sel['document_status'] == 'CONDITIONAL_DOCUMENTS_REQUIRED',
            )
            check(
                'stress risk is never hidden',
                n(sel, 'stress_risk') == 0
                or sel['safety_status'] == 'CONDITIONAL_STRESS_MITIGATION_AND_RM_REVIEW',
            )

            sims = result.get('post_financing_simulations')
            if sims is not None:
                base_rows = [
                    x for x in sims if x['ma_san_pham'] == chosen_pid and x['scenario'] == 'base'
                ]
                b = n(s, 'tien_kha_dung_dau_ky_vnd')
                okay = [n(a, 'tuan') for a in base_rows] == list(range(1, 27))
                for a in base_rows:
                    b += (
                        n(a, 'inflow_vnd')
                        - n(a, 'outflow_vnd')
                        + n(a, 'disbursement_vnd')
                        - n(a, 'principal_vnd')
                        - n(a, 'interest_and_fee_vnd')
                    )
                    okay &= b == n(a, 'balance_vnd')
                okay &= (
                    sum(n(a, 'disbursement_vnd') for a in base_rows)
                    == sum(n(a, 'principal_vnd') for a in base_rows)
                    == n(sel, 'so_tien_tai_tro_vnd')
                    and sum(n(a, 'interest_and_fee_vnd') for a in base_rows)
                    == n(sel, 'chi_phi_uoc_tinh_vnd')
                )
                okay &= b == n(s, 'so_du_cuoi_tuan_26_vnd') - n(sel, 'chi_phi_uoc_tinh_vnd')
                check('independent simulation ledger reconciliation', okay)

    check(
        'no zero need or structural case receives draft loan',
        (not chosen_pid)
        if (n(r, 'nhu_cau_von_btc_vnd') == 0 or n(s, 'thieu_hut_co_cau') == 1)
        else True,
    )
    check(
        'draft only, no approval or customer publication',
        r['trang_thai'] == 'DRAFT_RM_REVIEW_REQUIRED'
        and n(r, 'loan_approved') == 0
        and n(r, 'customer_visible') == 0
        and n(r, 'can_rm_xac_minh') == 1,
    )

    return all(x['passed'] for x in checks), checks


def verify(sme_id: str, db_path=DEFAULT_DB_PATH) -> tuple[bool, dict[str, Any]]:
    """Fetch 1 SME from SQLite by sme_id, evaluate it, and run independent invariant checks."""
    res = evaluate_sme(sme_id=sme_id, db_path=db_path, include_simulations=True, include_weekly_detail=True)
    ok, checks = verify_case(res)
    report = {
        'sme_id': res['sme_id'],
        'passed': sum(x['passed'] for x in checks),
        'total': len(checks),
        'all_passed': ok,
        'quyet_dinh_so_bo': res['recommendation_draft']['quyet_dinh_so_bo'],
        'san_pham_de_xuat': res['recommendation_draft']['san_pham_de_xuat'],
        'checks': checks,
    }
    return ok, report


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='Kiểm tra độc lập tính toàn vẹn kết quả đánh giá của 1 doanh nghiệp qua sme_id.')
    parser.add_argument('sme_id', help='Mã doanh nghiệp (sme_id) trong kho lưu trữ SQLite.')
    parser.add_argument('--db', default=str(DEFAULT_DB_PATH), help='Đường dẫn file SQLite DB.')
    args = parser.parse_args()
    ok, rep = verify(args.sme_id, db_path=args.db)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    raise SystemExit(0 if ok else 1)
