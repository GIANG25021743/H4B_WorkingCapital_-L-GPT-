"""Tính tiền bằng Decimal: không dùng float cho số tiền, lãi, phí, tỷ lệ phần trăm và so sánh kỳ hạn.

Làm tròn tiền VND: ROUND_HALF_UP (khớp quy tắc làm tròn của safety.py / baseline_evaluate.py).
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ZERO = Decimal(0)


def to_decimal(value: Any, field: str = 'giá trị') -> Decimal:
    """Chuyển số/chuỗi sang Decimal. NaN, Infinity và chuỗi sai định dạng bị từ chối (không tự đổi thành 0)."""
    if isinstance(value, bool):
        raise ValueError(f'{field}: không hợp lệ')
    if isinstance(value, float):
        value = repr(value)  # tránh sai số nhị phân của float khi nhận số từ JSON
    try:
        d = Decimal(str(value).strip().replace(',', '.') if isinstance(value, str) else value)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f'{field}: không phải số hợp lệ ({value!r})') from exc
    if not d.is_finite():
        raise ValueError(f'{field}: không được là NaN hoặc Infinity')
    return d


def vnd(value: Any, field: str = 'số tiền') -> int:
    """Làm tròn về đồng nguyên bằng ROUND_HALF_UP."""
    return int(to_decimal(value, field).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def parse_vnd(value: Any, field: str = 'số tiền') -> int:
    """Số tiền VND nhập từ người dùng: phải hữu hạn và không âm."""
    amount = vnd(value, field)
    if amount < 0:
        raise ValueError(f'{field}: không được âm')
    return amount


def apply_pct(amount: Any, pct: Any) -> int:
    """amount × (1 + pct) với pct là tỷ lệ (−0.05 = giảm 5%). Làm tròn ROUND_HALF_UP, không âm."""
    return max(0, vnd(to_decimal(amount) * (1 + to_decimal(pct))))


def loan_cost(amount: Any, annual_rate: Any, days: int, fee_pct: Any) -> tuple[int, int, int]:
    """(lãi, phí, tổng chi phí) = amount×rate×days/365 và amount×fee_pct; tổng làm tròn một lần để khớp engine."""
    a, r, f = to_decimal(amount), to_decimal(annual_rate), to_decimal(fee_pct)
    if a < 0 or r < 0 or f < 0 or days < 0:
        raise ValueError('Số tiền, lãi suất, phí và số ngày không được âm')
    total = vnd(a * (r * days / 365 + f))
    interest = vnd(a * r * days / 365)
    return interest, total - interest, total


def exceeds_multiple(days: int, max_days: int, num: int, den: int = 1) -> bool:
    """days > max_days × num/den bằng số nguyên (ví dụ 1,5 lần = 3/2; 1,25 lần = 5/4)."""
    return days * den > max_days * num


def ratio(numerator: Any, denominator: Any, places: int = 6) -> Decimal:
    d = to_decimal(denominator)
    if d == 0:
        return ZERO
    return (to_decimal(numerator) / d).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
