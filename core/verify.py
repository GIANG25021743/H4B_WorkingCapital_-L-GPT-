"""Independent safety & output invariant verification for a single evaluated SME by sme_id."""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from typing import Any

from core.engine import DEFAULT_DB_PATH, ceil_m, n, round1000
from core.evaluate import run as evaluate_sme
from core.risk_appetite import compute_weights, is_urgent_case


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


ROLES = ('Dòng tiền', 'Khẩu vị', 'Tài trợ', 'Rủi ro')


def build_cross_audit(
    result: dict[str, Any],
    ranking_data: dict[str, Any] | None = None,
    fault_mode: str | None = None,
) -> dict[str, Any]:
    """Chấm chéo độc lập giữa 4 vai trò tác nhân (Dòng tiền, Khẩu vị, Tài trợ, Rủi ro).

    `fault_mode` ∈ {None, 'balance', 'weight'}: chỉ dùng trên bản sao bộ nhớ để kiểm thử cơ chế chặn phát hành.
    """
    if fault_mode not in (None, 'balance', 'weight'):
        raise ValueError(f'Mẫu lỗi thử nghiệm không hợp lệ: {fault_mode}')

    sid = result['sme_id']
    s = result.get('cashflow_forecast', {}).get('summary') or {}
    w = result.get('cashflow_forecast', {}).get('weekly_26') or []
    ra = (ranking_data or result).get('risk_appetite') or compute_weights(False, 0)
    rec = result.get('recommendation_draft') or {}
    fin = (result.get('sme_records') or {}).get('financial_assessment') or {}
    offers = (
        (ranking_data or {}).get('all_offers')
        or (ranking_data or {}).get('ranking')
        or [x for x in result.get('financing_evaluations', []) if x.get('baseline_pass')]
    )
    elig_in = (
        (result.get('eligibility') or {}).get('eligible_products', [])
        + (result.get('eligibility') or {}).get('rejected_in_scope_products', [])
    )

    findings: list[dict[str, Any]] = []

    def add(reviewer: str, target: str, criterion: str, evidence: str, expected: Any, observed: Any, ok: bool) -> None:
        findings.append({
            'reviewer': reviewer,
            'target': target,
            'criterion': criterion,
            'evidence': evidence,
            'expected': str(expected),
            'observed': str(observed),
            'passed': bool(ok),
        })

    # ---------------- 1. Kiểm tra vai trò Dòng tiền ----------------
    if w and len(w) == 26:
        b = n(s, 'tien_kha_dung_dau_ky_vnd')
        mismatches: list[int] = []
        recomp_bals: list[int] = []
        for row in sorted(w, key=lambda x: n(x, 'tuan')):
            b = b + n(row, 'thu_ky_vong_vnd') - n(row, 'chi_ky_vong_vnd')
            recomp_bals.append(b)
            if b != n(row, 'so_du_cuoi_vnd'):
                mismatches.append(n(row, 'tuan'))
        add('Rủi ro', 'Dòng tiền', 'Sai lệch số dư tuần', f'weekly_cashflow_forecast · {sid}', [], mismatches, not mismatches)

        exp_min = min(recomp_bals)
        exp_trough = recomp_bals.index(exp_min) + 1
        obs_min = n(s, 'so_du_thap_nhat_vnd') + (1 if fault_mode == 'balance' else 0)
        obs_trough = n(s, 'tuan_so_du_thap_nhat')
        add(
            'Rủi ro', 'Dòng tiền', 'Đáy và tuần chạm đáy', f'weekly_cashflow_forecast · {sid}',
            (exp_min, exp_trough), (obs_min, obs_trough),
            (exp_min, exp_trough) == (obs_min, obs_trough),
        )

        neg_wks = [i + 1 for i, val in enumerate(recomp_bals) if val < 0]
        exp_neg_tuple = (neg_wks[0] if neg_wks else '', len(neg_wks), max(0, -exp_min))
        obs_neg_tuple = (s.get('tuan_am_dau_tien', ''), n(s, 'so_tuan_am'), n(s, 'tham_hut_thuc_te_vnd'))
        add(
            'Rủi ro', 'Dòng tiền', 'Âm đầu, số tuần âm và thiếu thực', f'weekly_cashflow_forecast · {sid}',
            exp_neg_tuple, obs_neg_tuple, exp_neg_tuple == obs_neg_tuple,
        )

        opex = int(fin.get('chi_phi_van_hanh_thang_vnd') or 0)
        exp_buf = round1000(max(Decimal(opex) * 14 / 30, Decimal(30_000_000)))
        exp_need = ceil_m(exp_buf - exp_min)
        obs_buf_need = (n(s, 'muc_an_toan_btc_vnd'), n(s, 'nhu_cau_von_btc_vnd'))
        add(
            'Rủi ro', 'Dòng tiền', 'Đệm và nhu cầu', 'R22–23 · chi phí tháng',
            (exp_buf, exp_need), obs_buf_need, (exp_buf, exp_need) == obs_buf_need,
        )

        low_wks = [i + 1 for i, val in enumerate(recomp_bals) if val < exp_buf]
        exp_first_low = low_wks[0] if low_wks else ''
        obs_first_low = s.get('tuan_thung_muc_an_toan_dau_tien', '')
    else:
        exp_first_low = s.get('tuan_thung_muc_an_toan_dau_tien', '')
        obs_first_low = exp_first_low

    case_like = {
        'ngay_danh_gia': fin.get('ngay_danh_gia') or '',
        'ngay_chi_trong_yeu': fin.get('ngay_chi_trong_yeu') or '',
        'so_ngay_co_the_tu_xoay': fin.get('so_ngay_co_the_tu_xoay') or 0,
    }
    exp_urgent = is_urgent_case(case_like, s) if s else False
    obs_urgent = bool(ra.get('urgent', False))
    add(
        'Khẩu vị', 'Dòng tiền', 'Khẩn cấp',
        f"Ngày chi {case_like['ngay_chi_trong_yeu'] or 'theo tuần thủng đệm'} · tự xoay {case_like['so_ngay_co_the_tu_xoay']} ngày",
        exp_urgent, obs_urgent, exp_urgent == obs_urgent,
    )
    add(
        'Khẩu vị', 'Dòng tiền', 'Tuần đầu dưới đệm', f'weekly_cashflow_forecast · {sid}',
        exp_first_low, obs_first_low, str(exp_first_low) == str(obs_first_low),
    )

    # ---------------- 2. Kiểm tra vai trò Khẩu vị ----------------
    delta_req = int(ra.get('delta_risk', 0))
    exp_ra = compute_weights(obs_urgent, delta_req)
    exp_w = exp_ra['weights_pp']
    obs_w = dict(ra.get('weights_pp') or exp_w)
    if fault_mode == 'weight':
        obs_w['chi_phi'] = int(obs_w['chi_phi']) + 1

    exp_fixed = (100, exp_w['dap_ung'], exp_w['ky_han'])
    obs_fixed = (sum(int(v) for v in obs_w.values()), int(obs_w['dap_ung']), int(obs_w['ky_han']))
    add('Dòng tiền', 'Khẩu vị', 'Tổng và phần cố định', 'Quy tắc trọng số · Đáp ứng & Kỳ hạn', exp_fixed, obs_fixed, exp_fixed == obs_fixed)

    floor_time = int(exp_ra['san_kip_tien_do_pp'])
    obs_floor_ok = int(obs_w['chi_phi']) >= 8 and int(obs_w['kip_tien_do']) >= floor_time
    add('Dòng tiền', 'Khẩu vị', 'Sàn chi phí và tiến độ', f'Sàn chi phí 8% · tiến độ {floor_time}%', True, obs_floor_ok, obs_floor_ok)

    exp_flex = (exp_w['chi_phi'], exp_w['kip_tien_do'])
    obs_flex = (int(obs_w['chi_phi']), int(obs_w['kip_tien_do']))
    add('Tài trợ', 'Khẩu vị', 'Phần linh hoạt', f'Δ yêu cầu {delta_req:+d}', exp_flex, obs_flex, exp_flex == obs_flex)

    exp_eff = int(exp_ra['delta_risk_effective'])
    obs_eff = int(ra.get('delta_risk_effective', exp_eff))
    add('Tài trợ', 'Khẩu vị', 'Độ dịch chuyển hiệu lực', f'Δ hiệu lực {exp_eff:+d}', exp_eff, obs_eff, exp_eff == obs_eff)

    # ---------------- 3. Kiểm tra vai trò Tài trợ ----------------
    elig_ok = all(n(x, 'phu_hop') == int(all(n(x, f'R{i:02d}_pass') for i in range(1, 11))) for x in elig_in)
    add('Khẩu vị', 'Tài trợ', 'Nhất quán 10 quy tắc Phụ lục A (R01–R10)', f'{len(elig_in)} sản phẩm trong phạm vi', True, elig_ok, elig_ok)

    tier_map = {'A_phu_tu_70': 0, 'B_phu_45_den_70': 1, 'C_phu_duoi_45': 2}
    tiers = [tier_map.get(x.get('nhom_phu', 'A_phu_tu_70'), 0) for x in offers]
    tier_order_ok = tiers == sorted(tiers)
    add('Khẩu vị', 'Tài trợ', 'Thứ tự nhóm mức phủ vốn (A → B → C)', 'recommendation-logic.md', True, tier_order_ok, tier_order_ok)

    w_tuple = (
        obs_w['dap_ung'] / 100.0,
        obs_w['chi_phi'] / 100.0,
        obs_w['kip_tien_do'] / 100.0,
        obs_w['ky_han'] / 100.0,
    )
    if offers:
        for off in offers:
            pid = off['ma_san_pham']
            amt = int(off['so_tien_tai_tro_vnd'])
            days_use = int(off['so_ngay_su_dung_von'])
            max_days = int(off['ky_han_toi_da_ngay'])
            cost_val = int(off['chi_phi_uoc_tinh_vnd'])
            cov_val = float(off['ty_le_dap_ung'])
            cost_sc = max(0.0, min(1.0, (0.10 - cost_val / amt) / 0.10)) if amt else 0.0
            tenor_sc = min(1.0, max_days / days_use) if days_use else 1.0
            timely_sc = 1.0 if int(off['kip_tien_do']) else 0.15
            pen = 25 if days_use > 1.25 * max_days else 0
            recomp_sc = round(max(0.0, 100.0 * sum(wi * xi for wi, xi in zip(w_tuple, (cov_val, cost_sc, timely_sc, tenor_sc))) - pen), 4)
            score_ok = abs(float(off['diem']) - recomp_sc) < 0.005
            add('Rủi ro', 'Tài trợ', 'Điểm theo trọng số đã xác nhận', pid, True, score_ok, score_ok)

            bounds_ok = amt >= 50_000_000 and days_use <= 1.5 * max_days
            add('Rủi ro', 'Tài trợ', 'Ngưỡng tối thiểu 50 triệu & trần 1,5× kỳ hạn', pid, True, bounds_ok, bounds_ok)
    else:
        no_offer_ok = not rec.get('san_pham_de_xuat')
        add('Rủi ro', 'Tài trợ', 'Không đề xuất sản phẩm khi không xếp hạng', sid, True, no_offer_ok, no_offer_ok)

    # ---------------- 4. Kiểm tra vai trò Rủi ro ----------------
    draft_guard_ok = (
        rec.get('trang_thai', '').startswith('DRAFT_')
        and int(rec.get('loan_approved') or 0) == 0
        and int(rec.get('can_rm_xac_minh') or 0) == 1
    )
    add('Tài trợ', 'Rủi ro', 'Rào chắn bản nháp (không tự phê duyệt)', sid, True, draft_guard_ok, draft_guard_ok)

    zero_or_struct_ok = (
        not rec.get('san_pham_de_xuat')
        if (not s or n(s, 'nhu_cau_von_btc_vnd') == 0 or n(s, 'thieu_hut_co_cau') == 1)
        else True
    )
    add('Dòng tiền', 'Rủi ro', 'Chặn vay khi không cần vốn hoặc thiếu hụt cơ cấu', sid, True, zero_or_struct_ok, zero_or_struct_ok)

    for off in offers:
        pid = off['ma_san_pham']
        blockers_set = set(filter(None, str(off.get('safety_blockers') or '').split('|')))
        src_tot = int(off.get('repayment_source_total_vnd') or 0)
        rep_tot = int(off.get('repayment_total_vnd') or (int(off['so_tien_tai_tro_vnd']) + int(off['chi_phi_uoc_tinh_vnd'])))
        src_gate_ok = (src_tot >= rep_tot) or bool(blockers_set & {'NAMED_SOURCE_INSUFFICIENT', 'NAMED_SOURCE_MISSING', 'SCHEDULE_OUTSIDE_HORIZON', 'REPAYMENT_DATE_MISSING'})
        add('Tài trợ', 'Rủi ro', 'Cổng đối soát nguồn trả gốc + lãi + phí', pid, True, src_gate_ok, src_gate_ok)

        post_min = off.get('post_min_balance_vnd')
        buf_val = int(s.get('muc_an_toan_btc_vnd') or 0) if s else 0
        if post_min != '' and post_min is not None:
            buf_gate_ok = (int(post_min) >= buf_val) or ('POST_FINANCING_BELOW_BUFFER' in blockers_set) or ('POST_FINANCING_NEGATIVE' in blockers_set)
        else:
            buf_gate_ok = bool(blockers_set)
        add('Dòng tiền', 'Rủi ro', 'Cổng số dư sau vay so với mức đệm BTC', pid, True, buf_gate_ok, buf_gate_ok)

    scores: list[dict[str, Any]] = []
    for role in ROLES:
        role_rows = [f for f in findings if f['target'] == role]
        p_cnt = sum(1 for f in role_rows if f['passed'])
        tot_cnt = len(role_rows)
        scores.append({
            'role': role,
            'passed': p_cnt,
            'count': tot_cnt,
            'score': round(100.0 * p_cnt / tot_cnt, 1) if tot_cnt else 100.0,
        })

    return {
        'passed': all(f['passed'] for f in findings),
        'scores': scores,
        'findings': findings,
    }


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
