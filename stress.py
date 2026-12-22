"""Stress Testing Engine: 16 kịch bản bất lợi + baseline cho một phương án tài trợ.

Các kịch bản S01–S16 là chính sách phân tích rủi ro của nhóm, KHÔNG phải quy tắc chính thức của Hack4Biz
(đề bài không quy định). Kết quả là giả định minh họa, không phải xác suất. Một kịch bản thất bại không có nghĩa
doanh nghiệp chắc chắn mất khả năng trả nợ. Ngưỡng xếp mức rủi ro nằm trong RISK_POLICY và có thể cấu hình.

Mọi số tiền dùng Decimal/số nguyên VND; hàm mô phỏng dùng lại safety.simulate để cùng một cách tính dòng tiền.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any

from money import loan_cost, to_decimal

POLICY_NOTE = (
    'Kịch bản S01–S16 là chính sách phân tích rủi ro nội bộ, không phải quy tắc chính thức của Hack4Biz. '
    'Kết quả chỉ để RM xem xét, không phải xác suất vỡ nợ.'
)

# Mức rủi ro của một kịch bản (cấu hình được). Áp theo thứ tự CRITICAL > HIGH > MEDIUM > LOW.
RISK_POLICY = {
    'critical_if_repayment_week_balance_below': 0,   # sau khi trả gốc, lãi, phí mà số dư tuần đó âm
    'high_if_negative_weeks_at_least': 1,            # có tuần số dư âm
    'medium_if_below_buffer_weeks_at_least': 1,      # có tuần dưới mức an toàn BTC
}
LEVEL_ORDER = {'LOW': 0, 'MEDIUM': 1, 'HIGH': 2, 'CRITICAL': 3, 'N/A': -1}


@dataclass(frozen=True)
class Scenario:
    code: str
    label: str
    revenue_pct: Decimal = Decimal(0)       # −0,05 = doanh thu (thu kỳ vọng) giảm 5%
    cost_pct: Decimal = Decimal(0)          # +0,10 = chi phí (chi kỳ vọng) tăng 10%
    customer_delay_days: int = 0            # mọi khoản thu có tên dùng để trả nợ về trễ
    disbursement_delay_days: int = 0
    rate_delta_pt: Decimal = Decimal(0)     # điểm phần trăm cộng vào lãi suất năm (1 = +1 điểm)
    historical_delay: bool = False          # dùng độ trễ thanh toán thực tế theo từng khách hàng
    source: str = 'policy_extension'


def _d(x: str) -> Decimal:
    return Decimal(x)


SCENARIOS: tuple[Scenario, ...] = (
    Scenario('S00', 'Baseline (dữ liệu gốc)', source='baseline'),
    Scenario('S01', 'Doanh thu giảm 5%', revenue_pct=_d('-0.05')),
    Scenario('S02', 'Doanh thu giảm 10%', revenue_pct=_d('-0.10')),
    Scenario('S03', 'Doanh thu giảm 20%', revenue_pct=_d('-0.20')),
    Scenario('S04', 'Doanh thu giảm 30%', revenue_pct=_d('-0.30')),
    Scenario('S05', 'Chi phí tăng 5%', cost_pct=_d('0.05')),
    Scenario('S06', 'Chi phí tăng 10%', cost_pct=_d('0.10')),
    Scenario('S07', 'Chi phí tăng 20%', cost_pct=_d('0.20')),
    Scenario('S08', 'Khách hàng trả chậm 7 ngày', customer_delay_days=7),
    Scenario('S09', 'Khách hàng trả chậm 14 ngày', customer_delay_days=14),
    Scenario('S10', 'Khách hàng trả chậm 30 ngày', customer_delay_days=30),
    Scenario('S11', 'Giải ngân chậm 7 ngày', disbursement_delay_days=7),
    Scenario('S12', 'Giải ngân chậm 14 ngày', disbursement_delay_days=14),
    Scenario('S13', 'Lãi suất tăng 1 điểm phần trăm', rate_delta_pt=_d('1')),
    Scenario('S14', 'Lãi suất tăng 2 điểm phần trăm', rate_delta_pt=_d('2')),
    Scenario(
        'S15', 'Bất lợi kết hợp (doanh thu -10%, chi phí +10%, khách trả chậm 14 ngày, giải ngân chậm 7 ngày, lãi +1 điểm)',
        revenue_pct=_d('-0.10'), cost_pct=_d('0.10'), customer_delay_days=14, disbursement_delay_days=7, rate_delta_pt=_d('1'),
    ),
    Scenario('S16', 'Theo lịch sử thanh toán thực tế của từng khách hàng', historical_delay=True),
)
SCENARIO_CODES = tuple(s.code for s in SCENARIOS)


@dataclass
class StressInput:
    weekly: list[dict[str, Any]]
    disbursement: Any                 # date
    repayment: Any                    # date
    amount: int
    base_cost: int
    annual_rate: Any
    fee_pct: Any
    days_use: int
    buffer: int
    receipts: list[tuple[str, Any, int]] = field(default_factory=list)
    historical_delays: dict[str, int] | None = None


def classify(min_balance: int, negative_weeks: int, below_buffer_weeks: int, repay_balance: int | None, policy: dict[str, int] | None = None) -> str:
    p = {**RISK_POLICY, **(policy or {})}
    if repay_balance is not None and repay_balance < p['critical_if_repayment_week_balance_below']:
        return 'CRITICAL'
    if negative_weeks >= p['high_if_negative_weeks_at_least']:
        return 'HIGH'
    if below_buffer_weeks >= p['medium_if_below_buffer_weeks_at_least']:
        return 'MEDIUM'
    return 'LOW'


def _na(sc: Scenario, status: str, note: str) -> dict[str, Any]:
    return {'code': sc.code, 'label': sc.label, 'source': sc.source, 'status': status, 'note': note, 'risk_level': 'N/A'}


def run_scenario(sc: Scenario, si: StressInput, policy: dict[str, int] | None = None) -> dict[str, Any]:
    from safety import simulate  # nạp muộn để tránh vòng import (safety gọi stress)

    if sc.historical_delay and not si.historical_delays:
        return _na(sc, 'INSUFFICIENT_DATA', 'Không đủ lịch sử trả chậm thực tế của khách hàng; chỉ chạy được các kịch bản giả định.')
    wants_delay = bool(sc.customer_delay_days or sc.historical_delay)
    other_shock = bool(sc.revenue_pct or sc.cost_pct or sc.disbursement_delay_days or sc.rate_delta_pt)
    note = ''
    if wants_delay and not si.receipts:
        if not other_shock:
            return _na(sc, 'INSUFFICIENT_DATA', 'Không có khoản thu có tên để dịch chuyển; chưa mô phỏng được thu chậm.')
        note = 'Không có khoản thu có tên: phần khách trả chậm chưa được mô phỏng, các biến động còn lại vẫn chạy.'

    disb = si.disbursement + timedelta(days=sc.disbursement_delay_days)
    if disb > si.repayment:
        return _na(sc, 'NOT_APPLICABLE', 'Giải ngân chậm vượt ngày trả nợ: cần xác định lại lịch, không tự dời ngày trả.')

    cost = si.base_cost
    if sc.rate_delta_pt:
        rate = to_decimal(si.annual_rate, 'lãi suất') + sc.rate_delta_pt / 100
        cost = loan_cost(si.amount, rate, si.days_use, si.fee_pct)[2]

    delays: int | dict[str, int] = 0
    if not si.receipts:
        pass
    elif sc.historical_delay:
        delays = {rid: int(si.historical_delays.get(rid, 0)) for rid, _, _ in si.receipts}  # type: ignore[union-attr]
    elif sc.customer_delay_days:
        delays = {rid: sc.customer_delay_days for rid, _, _ in si.receipts}
    try:
        series = simulate(
            si.weekly, disb, si.repayment, si.amount, cost,
            receipts=si.receipts if delays else (), delay_days=delays,
            inflow_mult=1 + sc.revenue_pct if sc.revenue_pct else None,
            outflow_mult=1 + sc.cost_pct if sc.cost_pct else None,
        )
    except ValueError as exc:
        return _na(sc, 'INSUFFICIENT_DATA', f'Không mô phỏng được: {exc}')

    bal = [x['balance_vnd'] for x in series]
    mn = min(bal)
    neg = [i + 1 for i, v in enumerate(bal) if v < 0]
    below = sum(v < si.buffer for v in bal)
    repay_bal = next((x['balance_vnd'] for x in series if x['principal_vnd']), None)
    return {
        'code': sc.code, 'label': sc.label, 'source': sc.source, 'status': 'OK', 'note': note,
        'min_balance_vnd': mn,
        'shortfall_vnd': max(0, -mn),
        'shortfall_vs_buffer_vnd': max(0, si.buffer - mn),
        'negative_weeks': len(neg),
        'weeks_below_buffer': below,
        'first_liquidity_gap_week': neg[0] if neg else '',
        'repayment_week_balance_vnd': repay_bal if repay_bal is not None else '',
        'repays_on_time': bool(repay_bal is not None and repay_bal >= 0),
        'total_cost_vnd': cost,
        'risk_level': classify(mn, len(neg), below, repay_bal, policy),
    }


def run_matrix(si: StressInput, policy: dict[str, int] | None = None) -> dict[str, Any]:
    """Chạy S00–S16. Trả về dict gọn (không kèm chuỗi 26 tuần) để lưu trong snapshot."""
    rows = [run_scenario(sc, si, policy) for sc in SCENARIOS]
    ran = [r for r in rows if r['status'] == 'OK']
    worst = max(ran, key=lambda r: (LEVEL_ORDER[r['risk_level']], r['shortfall_vnd']), default=None)
    return {
        'policy_note': POLICY_NOTE,
        'scenarios': rows,
        'ran_count': len(ran),
        'not_run_count': len(rows) - len(ran),
        'failed_codes': [r['code'] for r in ran if r['risk_level'] in ('HIGH', 'CRITICAL')],
        'max_risk_level': worst['risk_level'] if worst else 'N/A',
        'worst_scenario': worst['code'] if worst else '',
        'max_shortfall_vnd': max((r['shortfall_vnd'] for r in ran), default=0),
    }


if __name__ == '__main__':
    import json
    import sys

    from safety import evaluate_safe

    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    row, *_ = evaluate_safe(sys.argv[1], sys.argv[2])
    print(json.dumps(row.get('stress_matrix'), ensure_ascii=False, indent=2))
