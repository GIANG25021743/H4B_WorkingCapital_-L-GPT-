"""Mock tra cứu CIC của ngân hàng.

Chỉ dùng để demo: lấy nhóm nợ CIC và tình trạng nợ quá hạn từ dữ liệu mẫu
`data/working_capital_cases.csv` theo sme_id. Tài khoản không có trong dữ liệu
mẫu được gán giá trị mặc định (nhóm 1, không nợ quá hạn).
Thay hàm `lookup_cic` bằng lời gọi API CIC thật khi tích hợp.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

DATA_FILE = Path(__file__).resolve().parent.parent / 'data' / 'working_capital_cases.csv'
DEFAULT_RESULT = {'nhom_no_cic': 1, 'no_qua_han': 0}

_cache: dict[str, dict[str, int]] | None = None


def _load() -> dict[str, dict[str, int]]:
    global _cache
    if _cache is None:
        _cache = {}
        if DATA_FILE.exists():
            with open(DATA_FILE, encoding='utf-8-sig', newline='') as f:
                for row in csv.DictReader(f):
                    try:
                        _cache[row['sme_id'].strip()] = {
                            'nhom_no_cic': int(row['nhom_no_cic']),
                            'no_qua_han': int(row['no_qua_han']),
                        }
                    except (KeyError, ValueError):
                        continue
    return _cache


def lookup_cic(sme_id: str) -> dict[str, Any]:
    """Trả về {'nhom_no_cic', 'no_qua_han', 'nguon'} cho sme_id (mock)."""
    found = _load().get(str(sme_id).strip())
    result = dict(found or DEFAULT_RESULT)
    result['nguon'] = 'mock_du_lieu_mau' if found else 'mock_mac_dinh'
    return result
