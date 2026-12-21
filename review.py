"""Bản chụp phương án gửi RM duyệt (top 3 gói vay tốt nhất theo bảng xếp hạng của engine)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ranking import build_ranking, check_ranking
from storage.db import DEFAULT_DB_PATH, load_sme_bundle

TOP_N = 3
CREDIT_KEYS = (
    'nhom_no_cic', 'no_qua_han', 'du_no_hien_huu_vnd', 'han_muc_tong_vnd', 'han_muc_chua_dung_vnd',
    'loai_tsbd', 'gia_tri_tsbd_vnd',
)


def build_review_snapshot(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    delta_risk: int = 0,
) -> dict[str, Any] | None:
    """Trả về None nếu hồ sơ chưa đủ để xếp hạng (không gửi RM)."""
    data = build_ranking(sme_id, db_path=db_path, auto_seed=False, delta_risk=delta_risk)
    if data['ket_luan_an_toan'] == 'ho_so_chua_du':
        return None
    full = data['ranking']
    data['loi_nhat_quan'] = check_ranking(data)  # kiểm tra trên toàn bộ bảng xếp hạng trước khi cắt top 3
    data['so_goi_xep_hang'] = len(full)
    data['ranking'] = full[:TOP_N]
    data['ranking_con_lai'] = [
        {k: p[k] for k in ('ma_san_pham', 'hang', 'nhom_phu', 'diem', 'so_tien_tai_tro_vnd')}
        for p in full[TOP_N:]
    ]
    tables = load_sme_bundle(sme_id, db_path=db_path)['tables']
    credit = tables.get('credit_collateral') or {}
    data['ho_so_tin_dung'] = {k: credit.get(k) for k in CREDIT_KEYS}
    data['ten_doanh_nghiep'] = (tables.get('sme_profile') or {}).get('ten_doanh_nghiep', sme_id)
    return data
