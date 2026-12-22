"""Pure 26-week post-financing cashflow simulator shared by safety and stress modules."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from core.engine import day, n


def money(x) -> int:
    return int(Decimal(x).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def simulate(w, disb, repay, amount, cost, shock=False, receipts=(), delay_days=0, inflow_mult=None, outflow_mult=None):
    """Week-end balances; fee+interest at maturity, bullet principal. No receipt added to baseline.
    Delay stress moves only receipts that can be mapped to available weekly inflow.
    delay_days may be an int or a mapping {receipt_id: delay_days}.
    inflow_mult/outflow_mult (Decimal) nhân thu/chi mỗi tuần; shock=True tương đương (0,95; 1,05).
    """
    if shock and inflow_mult is None and outflow_mult is None:
        inflow_mult, outflow_mult = Decimal('.95'), Decimal('1.05')
    if not w or len(w) != 26 or [n(x, 'tuan') for x in w] != list(range(1, 27)):
        raise ValueError('Invalid simulation weeks')
    if amount < 0 or cost < 0 or repay < disb:
        raise ValueError('Invalid financing schedule')
    start = day(w[0]['ngay_bat_dau'])
    end = day(w[-1]['ngay_ket_thuc'])
    if not start <= disb <= repay <= end:
        raise ValueError('Schedule outside forecast horizon')
    b = n(w[0], 'so_du_dau_vnd')
    out = []
    shifts = Counter()
    if delay_days:
        for rid, d, v in receipts:
            dd = delay_days.get(rid, 0) if isinstance(delay_days, dict) else delay_days
            if not dd:
                continue
            k = (d - start).days // 7
            j = (d + timedelta(days=dd) - start).days // 7
            if not 0 <= k < 26:
                raise ValueError('Receipt outside horizon')
            shifts[k] -= v
            shifts[j] += v
        if any(n(r, 'thu_ky_vong_vnd') + shifts[i] < 0 for i, r in enumerate(w)):
            raise ValueError('Receipt cannot be mapped to forecast')
    for i, r in enumerate(w):
        a = day(r['ngay_bat_dau'])
        z = day(r['ngay_ket_thuc'])
        inflow = n(r, 'thu_ky_vong_vnd') + shifts[i]
        outflow = n(r, 'chi_ky_vong_vnd')
        if inflow_mult is not None:
            inflow = money(Decimal(inflow) * Decimal(inflow_mult))
        if outflow_mult is not None:
            outflow = money(Decimal(outflow) * Decimal(outflow_mult))
        draw = amount if a <= disb <= z else 0
        principal = amount if a <= repay <= z else 0
        fee = cost if principal else 0
        b += inflow - outflow + draw - principal - fee
        out.append(dict(
            tuan=i + 1,
            inflow_vnd=inflow,
            outflow_vnd=outflow,
            disbursement_vnd=draw,
            principal_vnd=principal,
            interest_and_fee_vnd=fee,
            balance_vnd=b,
        ))
    return out
