"""Bảng xếp hạng gói vay cho 1 SME, theo docs/recommendation-logic.md.

Điểm số, chi phí, số tiền lấy từ engine (không để AI tính). Module này:
1. Xếp hạng theo luật "Cách chốt quyết định" (nhóm phủ >=70%, rồi 45-70%, rồi dưới 45%).
2. Tự tính lại điểm từ công thức trong tài liệu để phát hiện lệch với engine.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from analyze_case import analyze_sme
from core.baseline_evaluate import GROUP
from core.money import exceeds_multiple
from core.risk_appetite import compute_weights
from storage.db import DEFAULT_DB_PATH

FULL_COVER = 0.70
PART_COVER = 0.45
TIER_ORDER = {'A_phu_tu_70': 0, 'B_phu_45_den_70': 1, 'C_phu_duoi_45': 2}

ROW_KEYS = [
    'ma_san_pham', 'ten_san_pham', 'nha_cung_cap', 'nhom', 'nguon_tai_san', 'yeu_cau_tsbd',
    'so_ngay_giai_ngan', 'ty_le_ung_truoc', 'tran_ap_dung_vnd', 'gia_tri_nguon_vnd',
    'diem', 'diem_thanh_phan', 'phat_ky_han',
    'so_tien_tai_tro_vnd', 'ty_le_dap_ung',
    'lai_suat_nam', 'phi_pct', 'co_so_lai_suat', 'lai_suat_thang_cong_khai',
    'tien_lai_vnd', 'phi_khoan_vay_vnd', 'chi_phi_uoc_tinh_vnd',
    'so_ngay_su_dung_von', 'ky_han_toi_da_ngay',
    'kip_tien_do', 'ngay_giai_ngan_gia_dinh', 'ngay_chi_dung_de_tinh', 'ngay_tra_no_tham_chieu',
    'safety_status', 'safety_blockers', 'stress_risk', 'product_docs_to_verify',
    'repayment_sources', 'repayment_sources_detail', 'repayment_source_total_vnd', 'repayment_total_vnd',
    'post_min_balance_vnd', 'stress_5pct_min_vnd', 'stress_delay14_min_vnd',
    'stress_delay_min_vnd', 'delay_avg_days', 'delay_simulation_status', 'delay_simulation_note',
    'delayed_beyond', 'order_net_benefit_vnd',
    'tenor_extension_note', 'ghi_chu',
]


def _tier(coverage: float) -> str:
    if coverage >= FULL_COVER:
        return 'A_phu_tu_70'
    if coverage >= PART_COVER:
        return 'B_phu_45_den_70'
    return 'C_phu_duoi_45'


def tier_exact(e: dict[str, Any]) -> str:
    """Nhóm phủ vốn tính bằng số nguyên trên số tiền thật, không qua tỷ lệ đã làm tròn (0,699999 không thành 0,70)."""
    need = e.get('nhu_cau_vnd')
    if not need:
        return _tier(e['ty_le_dap_ung'])
    amount = e['so_tien_tai_tro_vnd']
    if amount * 100 >= 70 * need:
        return 'A_phu_tu_70'
    if amount * 100 >= 45 * need:
        return 'B_phu_45_den_70'
    return 'C_phu_duoi_45'


def recompute_score(e: dict[str, Any], delta_risk: int = 0) -> list[float]:
    """Điểm theo công thức trong tài liệu, cho cả 2 chế độ (bình thường / khẩn cấp) tại mức delta_risk."""
    amount = e['so_tien_tai_tro_vnd']
    days, maxdays = e['so_ngay_su_dung_von'], e['ky_han_toi_da_ngay']
    cost_score = max(0, min(1, (0.10 - e['chi_phi_uoc_tinh_vnd'] / amount) / 0.10)) if amount else 0
    tenor_score = min(1, maxdays / days)
    parts = (e['ty_le_dap_ung'], cost_score, 1 if e['kip_tien_do'] else 0.15, tenor_score)
    penalty = 25 if exceeds_multiple(days, maxdays, 5, 4) else 0
    weight_sets = (
        compute_weights(False, delta_risk)['weights_tuple'],
        compute_weights(True, delta_risk)['weights_tuple'],
    )
    return [
        round(max(0, 100 * sum(w * x for w, x in zip(weights, parts)) - penalty), 4)
        for weights in weight_sets
    ]


def system_warnings(ranking: list[dict[str, Any]], structural_deficit: bool) -> list[str]:
    """Rào chắn bắt buộc của analysis_skill/SKILL.md, do code tạo (không phụ thuộc AI)."""
    out = ['Đây là bản dự thảo để chuyên viên (RM) xem xét, chưa phải phê duyệt vay.']
    risky = [x['ma_san_pham'] for x in ranking if x.get('stress_risk')]
    if risky:
        out.append(
            'Cảnh báo rủi ro: dòng tiền có thể bị thiếu hụt nếu doanh thu giảm 5% và chi phí tăng 5%, '
            'hoặc nếu khoản thu dùng để trả nợ về chậm theo lịch sử trả chậm trung bình của khách hàng. '
            'Gói bị ảnh hưởng: ' + ', '.join(risky) + '.'
        )
    insufficient_delay = [x['ma_san_pham'] for x in ranking if x.get('delay_simulation_status') == 'INSUFFICIENT_DATA']
    if insufficient_delay:
        out.append(
            'Không đủ dữ liệu lịch sử trả chậm thực tế của khách hàng để mô phỏng thu chậm cho gói: '
            + ', '.join(insufficient_delay) + '.'
        )
    tenor_ext = [x['ma_san_pham'] for x in ranking if x.get('tenor_extension_note')]
    if tenor_ext:
        out.append(
            'Lưu ý kỳ hạn: thời gian sử dụng vốn vượt kỳ hạn tối đa theo catalog (nhưng không quá 1,5 lần); '
            'RM cần xác minh khả năng gia hạn hoặc quay vòng khoản vay cho gói: '
            + ', '.join(tenor_ext) + '.'
        )
    if structural_deficit:
        out.append(
            'Doanh nghiệp thiếu hụt cơ cấu: không khuyến nghị vay vốn lưu động để bù lỗ vận hành; '
            'cần tái cơ cấu chi phí và cải thiện biên lợi nhuận gộp.'
        )
    return out


def build_ranking_from_result(r: dict[str, Any]) -> dict[str, Any]:
    """Xây dựng bảng xếp hạng từ kết quả evaluate_bundle / analyze_sme (thuần bộ nhớ, không ghi DB)."""
    sme_id = r['sme_id']
    ra = r.get('risk_appetite') or compute_weights(False, 0)
    if r['analysis_mode'] != 'FULL_EVALUATION':
        return {
            'sme_id': sme_id,
            'analysis_mode': r['analysis_mode'],
            'risk_appetite': ra,
            'ket_luan_an_toan': 'ho_so_chua_du',
            'canh_bao_he_thong': system_warnings([], False),
            'quyet_dinh_theo_luat': r['recommendation_draft']['quyet_dinh_so_bo'],
            'ghi_chu': r['recommendation_draft'].get('phuong_an_phi_tin_dung', ''),
            'ranking': [],
            'rejected_baseline': [],
            'rejected_eligibility': r['eligibility']['rejected_in_scope_products'],
        }

    summary = r['cashflow_forecast']['summary']
    options = r['financing_evaluations']  # đã sắp: -diem, chi phí, ngày giải ngân, mã sản phẩm

    ok = [(i, e) for i, e in enumerate(options) if e['baseline_pass']]
    ok.sort(key=lambda t: (TIER_ORDER[tier_exact(t[1])], t[0]))
    need_vnd = summary['nhu_cau_von_btc_vnd']
    ranking = [
        {
            'hang': k + 1,
            'nhom_phu': tier_exact(e),
            'thieu_von_vnd': max(0, need_vnd - e['so_tien_tai_tro_vnd']),
            **{c: e[c] for c in ROW_KEYS},
        }
        for k, (_, e) in enumerate(ok)
    ]
    rejected = [
        {c: e[c] for c in ('ma_san_pham', 'nha_cung_cap', 'diem', 'ly_do_loai_danh_gia')}
        for e in options if not e['baseline_pass']
    ]

    # Cách chốt quyết định (recommendation-logic.md)
    pick = None
    if not summary['nhu_cau_von_btc_vnd']:
        decision = 'khong_can_von'
    else:
        tier_a = [x for x in ranking if x['nhom_phu'] == 'A_phu_tu_70']
        tier_b = [x for x in ranking if x['nhom_phu'] == 'B_phu_45_den_70']
        if tier_a:
            pick = tier_a[0]
            decision = GROUP.get(pick['nhom'], pick['nhom'])
        elif tier_b:
            pick = tier_b[0]
            decision = 'tai_tro_mot_phan_va_von_chu'
        else:
            decision = 'khong_du_dieu_kien_tin_dung'
        if summary['thieu_hut_co_cau']:
            decision, pick = 'khong_nen_vay_thieu_hut_co_cau', None
    if decision == 'khong_can_von':
        ranking = []

    engine_pick = r['recommendation_draft']['san_pham_de_xuat']
    if decision in ('khong_can_von', 'khong_nen_vay_thieu_hut_co_cau'):
        safety_verdict = decision
    elif engine_pick:
        safety_verdict = 'co_phuong_an_an_toan'
    else:
        safety_verdict = 'chua_co_phuong_an_an_toan'
    return {
        'sme_id': sme_id,
        'analysis_mode': r['analysis_mode'],
        'risk_appetite': ra,
        'ket_luan_an_toan': safety_verdict,
        'canh_bao_he_thong': system_warnings(ranking, bool(summary['thieu_hut_co_cau'])),
        'quyet_dinh_engine': r['recommendation_draft']['quyet_dinh_so_bo'],
        'trang_thai': r['recommendation_draft']['trang_thai'],
        'profile_audit': {
            k: r['profile_audit'][k]
            for k in ('completeness_pct', 'missing_critical_items', 'weakness_and_warning_items')
        } | {
            'giay_to': {
                'co_san': (r['profile_audit'].get('section_status', {}).get('credit_file_items') or {}).get('available_count'),
                'thieu': (r['profile_audit'].get('section_status', {}).get('credit_file_items') or {}).get('missing_count'),
            },
        },
        'ho_so_chung_con_thieu': r['recommendation_draft']['ho_so_chung_con_thieu'],
        'nguon_tra_no_engine': r['recommendation_draft'].get('repayment_sources', ''),
        'phuong_an_phi_tin_dung': r['recommendation_draft']['phuong_an_phi_tin_dung'],
        'muc_an_toan_vnd': summary['muc_an_toan_btc_vnd'],
        'nhu_cau_von_vnd': summary['nhu_cau_von_btc_vnd'],
        'thieu_hut_co_cau': bool(summary['thieu_hut_co_cau']),
        'quyet_dinh_theo_luat': decision,
        'san_pham_theo_luat': pick['ma_san_pham'] if pick else '',
        'san_pham_engine_de_xuat': engine_pick,
        'khop_engine': (pick['ma_san_pham'] if pick else '') == engine_pick,
        'sme_summary': r['sme_records']['financial_assessment'],
        'cashflow': summary,
        'ranking': ranking,
        'rejected_baseline': rejected,
        'rejected_eligibility': [
            {k: e[k] for k in ('ma_san_pham', 'ten_san_pham', 'nha_cung_cap', 'rule_dau_tien', 'tat_ca_rule', 'tat_ca_ly_do')}
            for e in r['eligibility']['rejected_in_scope_products']
        ],
    }


def build_ranking(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    auto_seed: bool = True,
    delta_risk: int = 0,
) -> dict[str, Any]:
    r = analyze_sme(
        sme_id,
        db_path=db_path,
        auto_seed=auto_seed,
        include_weekly_detail=False,
        delta_risk=delta_risk,
    )
    return build_ranking_from_result(r)


def check_ranking(data: dict[str, Any]) -> list[str]:
    """Trả về danh sách lỗi lệch luật; rỗng nghĩa là nhất quán."""
    errs: list[str] = []
    ra = data.get('risk_appetite') or {}
    delta_risk = ra.get('delta_risk', 0)
    try:
        expected_ra = compute_weights(bool(ra.get('urgent', False)), delta_risk)
        if ra.get('weights_pp') and ra['weights_pp'] != expected_ra['weights_pp']:
            errs.append(f"Trọng số {ra['weights_pp']} lệch quy tắc sàn {expected_ra['weights_pp']}")
    except ValueError as exc:
        errs.append(str(exc))
        delta_risk = 0
    rk = data['ranking']
    for x in rk:
        if not any(abs(x['diem'] - s) < 0.001 for s in recompute_score(x, delta_risk=delta_risk)):
            errs.append(f"{x['ma_san_pham']}: điểm {x['diem']} lệch công thức {recompute_score(x, delta_risk=delta_risk)}")
        if x['so_tien_tai_tro_vnd'] < 50_000_000:
            errs.append(f"{x['ma_san_pham']}: số tiền dưới 50 triệu vẫn được xếp hạng")
        if exceeds_multiple(x['so_ngay_su_dung_von'], x['ky_han_toi_da_ngay'], 3, 2):
            errs.append(f"{x['ma_san_pham']}: vượt 1,5 lần kỳ hạn vẫn được xếp hạng")
    for tier in TIER_ORDER:
        grp = [x for x in rk if x['nhom_phu'] == tier]
        keys = [(-x['diem'], x['chi_phi_uoc_tinh_vnd'], x['ngay_giai_ngan_gia_dinh'], x['ma_san_pham']) for x in grp]
        if keys != sorted(keys):
            errs.append(f'Nhóm {tier}: sai thứ tự hòa điểm')
    tiers = [TIER_ORDER[x['nhom_phu']] for x in rk]
    if tiers != sorted(tiers):
        errs.append('Thứ tự nhóm phủ vốn sai (phải A rồi B rồi C)')
    if [x['hang'] for x in rk] != list(range(1, len(rk) + 1)):
        errs.append('Số thứ hạng không liên tục')
    return errs


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    out = build_ranking(sys.argv[1])
    out['loi_nhat_quan'] = check_ranking(out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
