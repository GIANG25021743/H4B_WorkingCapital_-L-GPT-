"""Phân tích "làm sao để gói B xếp trên gói A" bằng số liệu của bản chụp xếp hạng, không gọi AI.

Quy tắc xếp hạng (ranking.py): nhóm mức phủ xét trước (A: từ 70%, B: 45% đến dưới 70%, C: dưới 45%), cùng nhóm thì so điểm.
Điểm = tổng 4 phần có trọng số (mức phủ, chi phí, kịp tiến độ, kỳ hạn) trừ phạt kỳ hạn. Mỗi phần đã có sẵn dạng điểm
trong `diem_thanh_phan`, nên chia cho trọng số (điểm phần trăm) ra giá trị gốc 0..1 rồi tính lại ở mức khẩu vị Δ khác.

Mỗi "cách" dưới đây xét riêng một yếu tố, giữ nguyên các yếu tố còn lại. Đây là phép tính trên công thức xếp hạng,
không phải cam kết rằng ngân hàng hoặc sản phẩm sẽ thay đổi điều kiện.
"""
from __future__ import annotations

import math
from typing import Any

from core.risk_appetite import compute_weights

FULL_COVER = 0.70
PART_COVER = 0.45
TIER_ORDER = {'A_phu_tu_70': 0, 'B_phu_45_den_70': 1, 'C_phu_duoi_45': 2}
PARTS = ('dap_ung', 'chi_phi', 'kip_tien_do', 'ky_han')
PART_LABEL = {'dap_ung': 'Mức phủ nhu cầu vốn', 'chi_phi': 'Chi phí', 'kip_tien_do': 'Kịp tiến độ', 'ky_han': 'Kỳ hạn'}
EPS = 0.0001  # phải hơn ít nhất ngần này điểm mới tính là xếp trên


def has_breakdown(row: dict[str, Any]) -> bool:
    tp = row.get('diem_thanh_phan')
    return isinstance(tp, (list, tuple)) and len(tp) == 4 and all(isinstance(x, (int, float)) for x in tp)


def _raw_parts(row: dict[str, Any], weights_pp: dict[str, int]) -> dict[str, float]:
    return {p: row['diem_thanh_phan'][i] / weights_pp[p] for i, p in enumerate(PARTS)}


def _score(raw: dict[str, float], weights: tuple[float, ...], penalty: float) -> float:
    return max(0.0, 100 * sum(w * raw[p] for w, p in zip(weights, PARTS)) - penalty)


def _penalty(row: dict[str, Any]) -> float:
    return float(row.get('phat_ky_han') or 0)


def analyze(a: dict[str, Any], b: dict[str, Any], risk_appetite: dict[str, Any], need_vnd: int) -> dict[str, Any]:
    """So gói b (đang xếp dưới) với gói a (đang xếp trên). Cả hai phải có diem_thanh_phan."""
    w_pp = risk_appetite['weights_pp']
    urgent = bool(risk_appetite.get('urgent'))
    delta_now = int(risk_appetite.get('delta_risk', 0))
    pts_a, pts_b = a['diem_thanh_phan'], b['diem_thanh_phan']
    out: dict[str, Any] = {
        'same_tier': a['nhom_phu'] == b['nhom_phu'],
        'score_gap': round(a['diem'] - b['diem'], 4),
        'part_gaps': {p: round(pts_a[i] - pts_b[i], 4) for i, p in enumerate(PARTS)},
        'levers': [],
        'delta': None,
        'tier': None,
    }
    if TIER_ORDER[b['nhom_phu']] < TIER_ORDER[a['nhom_phu']]:
        out['already_above'] = True
        return out
    out['already_above'] = out['same_tier'] and out['score_gap'] < 0
    raw_b = _raw_parts(b, w_pp)

    if not out['same_tier']:
        # B ở nhóm phủ thấp hơn: điểm không đổi được thứ hạng cho tới khi B vào cùng nhóm với A.
        target = FULL_COVER if a['nhom_phu'] == 'A_phu_tu_70' else PART_COVER
        need_amount = math.ceil(target * need_vnd) if need_vnd else None
        ceiling = b.get('tran_ap_dung_vnd')
        full_est = b['diem'] - pts_b[0] + w_pp['dap_ung']  # giả sử phủ 100%, các yếu tố khác giữ nguyên
        out['tier'] = {
            'target_pct': int(target * 100),
            'need_amount': need_amount,
            'extra': max(0, need_amount - b['so_tien_tai_tro_vnd']) if need_amount else None,
            'ceiling': ceiling,
            'exceeds_ceiling': bool(need_amount and isinstance(ceiling, (int, float)) and need_amount > ceiling),
            'score_if_full_cover': round(full_est, 4),
            'beats_after_full_cover': full_est > a['diem'] + EPS,
        }
        return out

    gap = out['score_gap']
    if gap < 0:
        return out
    for i, p in enumerate(PARTS):
        w = w_pp[p]
        need_raw = (pts_b[i] + gap + EPS) / w
        lever: dict[str, Any] = {'part': p, 'feasible': need_raw <= 1.0 + 1e-9, 'need_raw': need_raw, 'cur_raw': raw_b[p]}
        if pts_a[i] - pts_b[i] <= 0:  # chỉ xét phần mà B đang kém A
            continue
        if p == 'chi_phi':
            cost_needed = b['so_tien_tai_tro_vnd'] * 0.10 * (1 - min(need_raw, 1.0))
            reduce = b['chi_phi_uoc_tinh_vnd'] - cost_needed
            per_pt = b['so_tien_tai_tro_vnd'] * b['so_ngay_su_dung_von'] / 365 / 100  # 1 điểm % lãi suất = bấy nhiêu đồng
            lever.update(cost_now=b['chi_phi_uoc_tinh_vnd'], cost_needed=int(cost_needed), reduce=int(math.ceil(reduce)),
                         rate_pts=math.ceil(reduce / per_pt * 100) / 100 if per_pt else None, rate_now=b.get('lai_suat_nam'))
        elif p == 'dap_ung':
            amt = need_raw * need_vnd if need_vnd else None
            lever.update(amount_needed=int(math.ceil(amt)) if amt else None, amount_now=b['so_tien_tai_tro_vnd'],
                         exceeds_ceiling=bool(amt and isinstance(b.get('tran_ap_dung_vnd'), (int, float)) and amt > b['tran_ap_dung_vnd']))
        elif p == 'kip_tien_do':
            lever['on_time_now'] = bool(b.get('kip_tien_do'))
        elif p == 'ky_han':
            lever.update(days=b['so_ngay_su_dung_von'], max_days=b['ky_han_toi_da_ngay'],
                         days_needed=int(b['ky_han_toi_da_ngay'] / need_raw) if need_raw else None)
        out['levers'].append(lever)

    # Khẩu vị rủi ro Δ: tìm mức gần mức hiện tại nhất làm B vượt A
    raw_a = _raw_parts(a, w_pp)
    wins = []
    for d in range(-12, 13):
        wt = compute_weights(urgent, d)['weights_tuple']
        sa, sb = _score(raw_a, wt, _penalty(a)), _score(raw_b, wt, _penalty(b))
        if sb > sa + EPS:
            wins.append((abs(d - delta_now), d, sb - sa))
    if wins:
        _, d, margin = min(wins)
        out['delta'] = {'value': d, 'margin': round(margin, 4)}
    return out
