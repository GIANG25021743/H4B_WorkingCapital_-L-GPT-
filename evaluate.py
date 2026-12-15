"""Guarded single-SME financing evaluation and internal RM-only candidate output backed by SQLite via sme_id."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from baseline_evaluate import GROUP
from engine import DEFAULT_DB_PATH, eligibility, forecast, get_sme_bundle, in_scope
from safety import evaluate_safe
from storage.db import save_analysis_run


def evaluate_bundle(
    bundle: dict[str, Any],
    include_simulations: bool = False,
    include_weekly_detail: bool = True,
) -> dict[str, Any]:
    """Evaluate 1 SME's loaded DB bundle through forecast, Appendix A eligibility, and V3 safety gates."""
    inp = bundle['engine_inputs']
    c = inp['case']
    weekly_raw = inp['weekly']
    ar = inp['accounts_receivable']
    orders = inp['sales_orders']
    docs = inp['credit_file_items']
    products = inp['products']
    sid = c['case_id']

    s, w = forecast(c, weekly_raw)

    elig_all: list[dict[str, Any]] = []
    for p in products:
        fails = eligibility(c, p)
        rules = {r for r, _ in fails}
        elig_all.append(
            dict(
                case_id=sid,
                ma_san_pham=p['ma_san_pham'],
                ten_san_pham=p['ten_san_pham'],
                nha_cung_cap=p['nha_cung_cap'],
                pham_vi_tu_van=c['pham_vi_tu_van'],
                trong_pham_vi=int(in_scope(c, p)),
                phu_hop=int(not fails),
                rule_dau_tien=fails[0][0] if fails else '',
                ly_do=fails[0][1] if fails else 'Đạt điều kiện hồ sơ',
                tat_ca_rule='|'.join(sorted(rules)),
                tat_ca_ly_do=' | '.join(msg for _, msg in fails),
                **{f'R{i:02d}_pass': int(f'R{i:02d}' not in rules) for i in range(1, 11)},
            )
        )

    pd = {p['ma_san_pham']: p for p in products}
    options: list[dict[str, Any]] = []
    simulations: list[dict[str, Any]] = []

    for e in elig_all:
        if not e['phu_hop']:
            continue
        row, base, stress, delay = evaluate_safe(c, pd[e['ma_san_pham']], s, w, ar, orders, docs)
        options.append(row)
        if include_simulations:
            for scenario, series in (
                ('base', base),
                ('inflow_minus5_outflow_plus5', stress),
                ('named_receipts_delay14', delay),
            ):
                simulations.extend(
                    dict(case_id=sid, ma_san_pham=row['ma_san_pham'], scenario=scenario, **x)
                    for x in series
                )

    options.sort(
        key=lambda x: (
            -x['diem'],
            x['chi_phi_uoc_tinh_vnd'],
            x['ngay_giai_ngan_gia_dinh'],
            x['ma_san_pham'],
        )
    )

    valid = [x for x in options if x['dat_danh_gia_so_bo']]
    choice = (valid or [None])[0]
    need = s['nhu_cau_von_btc_vnd']

    if not need:
        decision = 'khong_can_von'
        choice = None
    elif s['thieu_hut_co_cau']:
        decision = 'khong_nen_vay_thieu_hut_co_cau'
        choice = None
    elif choice:
        decision = 'phuong_an_co_dieu_kien_rm_xac_minh'
    else:
        decision = 'chua_co_phuong_an_an_toan_du_bang_chung'

    vp = [x for x in valid if x['nha_cung_cap'] == 'VPBank']
    v = vp[0] if vp and choice else None
    vp_compare = next((x for x in options if x['nha_cung_cap'] == 'VPBank'), None)
    vp_elig = [e for e in elig_all if e['nha_cung_cap'] == 'VPBank' and e['trong_pham_vi']]
    vp_block = '; '.join(e['ma_san_pham'] + ': ' + e['ly_do'] for e in vp_elig if not e['phu_hop'])

    action = (
        'Giảm chi phí, cải thiện biên gộp, thu hồi công nợ; không dùng vay để bù lỗ liên tục.'
        if s['thieu_hut_co_cau']
        else (
            'Theo dõi dòng tiền; chưa cần vay.'
            if not need
            else 'Đàm phán giãn hạn nhà cung cấp, thu công nợ sớm, bổ sung vốn chủ hoặc giảm quy mô; xác minh khả năng thực hiện.'
        )
    )

    recommendation_draft = dict(
        case_id=sid,
        pham_vi=c['pham_vi_tu_van'],
        nhu_cau_von_btc_vnd=need,
        quyet_dinh_so_bo=decision,
        so_sp_dat_phu_luc_A=len(options),
        so_sp_dat_danh_gia=len(valid),
        san_pham_de_xuat=choice['ma_san_pham'] if choice else '',
        so_tien_vnd=choice['so_tien_tai_tro_vnd'] if choice else 0,
        phan_nhu_cau_chua_bu_vnd=max(0, need - (choice['so_tien_tai_tro_vnd'] if choice else 0)),
        chi_phi_vnd=choice['chi_phi_uoc_tinh_vnd'] if choice else '',
        nguon_tra_no=choice['nguon_tra_no_tham_chieu'] if choice else '',
        ngay_tra_no=choice['ngay_tra_no_tham_chieu'] if choice else '',
        kip_tien_do=choice['kip_tien_do'] if choice else '',
        phuong_an_vpbank=v['ma_san_pham'] if v else '',
        vpbank_du_dieu_kien='|'.join(e['ma_san_pham'] for e in vp_elig if e['phu_hop']),
        vpbank_ly_do_loai=vp_block,
        phuong_an_phi_tin_dung=action,
        ho_so_chung_con_thieu='|'.join(x['ten_ho_so'] for x in docs if x['trang_thai'] == 'thieu'),
        trang_thai='DRAFT_RM_REVIEW_REQUIRED',
        loan_approved=0,
        customer_visible=0,
        can_rm_xac_minh=1,
        repayment_sources=choice['repayment_sources'] if choice else '',
        repayment_source_total_vnd=choice['repayment_source_total_vnd'] if choice else '',
        post_min_balance_vnd=choice['post_min_balance_vnd'] if choice else '',
        repayment_week_balance_vnd=choice['repayment_week_balance_vnd'] if choice else '',
        stress_risk=choice['stress_risk'] if choice else '',
        product_docs_to_verify=choice['product_docs_to_verify'] if choice else '',
        document_status=choice['document_status'] if choice else 'NOT_APPLICABLE',
        vpbank_safety_blockers='; '.join(
            x['ma_san_pham'] + ': ' + x['safety_blockers']
            for x in options
            if x['nha_cung_cap'] == 'VPBank' and x['safety_blockers']
        ),
        vpbank_cost_vnd=v['chi_phi_uoc_tinh_vnd'] if v else '',
        vpbank_amount_vnd=v['so_tien_tai_tro_vnd'] if v else '',
        top_potential_product=options[0]['ma_san_pham'] if need and options else '',
        top_potential_blockers=options[0]['safety_blockers'] if need and options else '',
        vpbank_comparison_only=vp_compare['ma_san_pham'] if need and vp_compare else '',
        vpbank_comparison_blockers=vp_compare['safety_blockers'] if need and vp_compare else '',
        stress_mitigation_required=choice['stress_risk'] if choice else '',
        vpbank_condition_better=(
            'So sánh chi phí, tốc độ, tài sản và xác minh điều kiện thực tế; không ưu tiên ngân hàng mặc định.'
            if v
            else ''
        ),
    )

    in_scope_elig = [e for e in elig_all if e['trong_pham_vi']]
    tables = bundle['tables']
    result: dict[str, Any] = {
        'sme_id': bundle['sme_id'],
        'case_id': bundle['case_id'],
        'analyzed_at': datetime.now(timezone.utc).isoformat(),
        'sme_records': {
            'sme_profile': tables['sme_profile'],
            'financial_assessment': tables['financial_assessment'],
            'credit_collateral': tables['credit_collateral'],
            'record_counts': {
                'weekly_cashflow_rows': len(tables['weekly_cashflow_forecasts']),
                'accounts_receivable_rows': len(tables['accounts_receivable']),
                'open_receivables_count': sum(
                    1 for r in tables['accounts_receivable'] if int(r['con_lai_vnd']) > 0
                ),
                'sales_orders_rows': len(tables['sales_orders']),
                'credit_file_items_rows': len(tables['credit_file_items']),
            },
            'credit_file_items': tables['credit_file_items'],
        },
        'cashflow_forecast': {
            'summary': s,
            **({'weekly_26': w} if include_weekly_detail else {}),
        },
        'eligibility': {
            'advisory_scope': c['pham_vi_tu_van'],
            'in_scope_total': len(in_scope_elig),
            'eligible_count': sum(1 for e in in_scope_elig if e['phu_hop']),
            'rejected_in_scope_count': sum(1 for e in in_scope_elig if not e['phu_hop']),
            'eligible_products': [e for e in in_scope_elig if e['phu_hop']],
            'rejected_in_scope_products': [e for e in in_scope_elig if not e['phu_hop']],
            'out_of_scope_count': len(elig_all) - len(in_scope_elig),
        },
        'financing_evaluations': options,
        'recommendation_draft': recommendation_draft,
    }
    if include_simulations:
        result['post_financing_simulations'] = simulations
    return result


def run(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    auto_seed: bool = True,
    include_simulations: bool = False,
    include_weekly_detail: bool = True,
    save_run: bool = False,
) -> dict[str, Any]:
    """Fetch 1 SME's records from SQLite by sme_id and run full working capital evaluation."""
    bundle = get_sme_bundle(sme_id=sme_id, db_path=db_path, auto_seed=auto_seed)
    result = evaluate_bundle(
        bundle,
        include_simulations=include_simulations,
        include_weekly_detail=include_weekly_detail,
    )
    if save_run:
        result['run_id'] = save_analysis_run(result, db_path=db_path)
    return result


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(
        description='Đánh giá toàn diện nhu cầu vốn lưu động & phương án tài trợ cho 1 doanh nghiệp qua sme_id trong Database.'
    )
    parser.add_argument('sme_id', help='Mã doanh nghiệp (sme_id) trong kho lưu trữ SQLite.')
    parser.add_argument('--db', default=str(DEFAULT_DB_PATH), help='Đường dẫn file SQLite DB.')
    parser.add_argument('--include-simulations', action='store_true', help='Kèm chi tiết 26 tuần mô phỏng sau vay.')
    parser.add_argument('--summary-only', action='store_true', help='Lược bỏ mảng chi tiết 26 tuần dòng tiền gốc.')
    parser.add_argument('--save-run', action='store_true', help='Lưu kết quả đánh giá vào bảng case_analysis_runs.')
    parser.add_argument('--out', help='Đường dẫn file JSON để ghi kết quả.')
    args = parser.parse_args()

    res = run(
        sme_id=args.sme_id,
        db_path=args.db,
        include_simulations=args.include_simulations,
        include_weekly_detail=not args.summary_only,
        save_run=args.save_run,
    )
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(txt + '\n', encoding='utf-8')
    print(txt)
