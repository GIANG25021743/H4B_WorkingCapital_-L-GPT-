"""Mô phỏng giả định (What-If) tất định cho RM — chạy hoàn toàn trong bộ nhớ, KHÔNG ghi đè SQLite.

Cho phép RM thử thay đổi các chỉ tiêu hồ sơ (tài sản bảo đảm, doanh thu, CIC, nợ quá hạn,
tiền khả dụng, chi phí vận hành, biên lợi nhuận gộp, công nợ, đơn hàng, dòng tiền 26 tuần...)
và gọi lại toàn bộ quy tắc tính toán của engine V3 (dòng tiền 26 tuần, R01–R10, safety gates,
xếp hạng top 3) để so sánh với phương án gốc.
"""
from __future__ import annotations

import copy
import re
from datetime import date
from pathlib import Path
from typing import Any

from core.evaluate import evaluate_bundle
from core.money import apply_pct, to_decimal, vnd
from core.ranking import build_ranking_from_result, check_ranking
from scenarios.review import CREDIT_KEYS, TOP_N
from storage.db import DEFAULT_DB_PATH, load_sme_bundle

# Bảng ánh xạ trường được phép giả định -> (tên bảng trong bundle['tables'], kiểu chuẩn hóa, nhãn tiếng Việt)
FIELD_SPECS: dict[str, tuple[str, str, str]] = {
    # sme_profile
    'so_nam_hoat_dong': ('sme_profile', 'float_nonneg', 'Số năm hoạt động'),
    'so_thang_hoat_dong': ('sme_profile', 'int_nonneg', 'Số tháng hoạt động'),
    'co_hoa_don_dien_tu': ('sme_profile', 'bool01', 'Sử dụng hóa đơn điện tử'),
    # financial_assessment
    'pham_vi_tu_van': ('financial_assessment', 'scope', 'Phạm vi tư vấn'),
    'doanh_thu_12_thang_vnd': ('financial_assessment', 'int_nonneg', 'Doanh thu 12 tháng'),
    'loi_nhuan_gop_pct': ('financial_assessment', 'ratio', 'Biên lợi nhuận gộp'),
    'chi_phi_van_hanh_tren_doanh_thu': ('financial_assessment', 'ratio_nonneg', 'Tỷ lệ chi phí vận hành / doanh thu'),
    'chi_phi_van_hanh_thang_vnd': ('financial_assessment', 'int_nonneg', 'Chi phí vận hành tháng'),
    'tien_kha_dung_vnd': ('financial_assessment', 'int_any', 'Tiền khả dụng đầu kỳ'),
    'so_ngay_co_the_tu_xoay': ('financial_assessment', 'int_nonneg', 'Số ngày có thể tự xoay'),
    'ngay_chi_trong_yeu': ('financial_assessment', 'iso_date', 'Ngày chi trọng yếu'),
    # credit_collateral
    'nhom_no_cic': ('credit_collateral', 'cic', 'Nhóm nợ CIC'),
    'no_qua_han': ('credit_collateral', 'bool01', 'Nợ quá hạn'),
    'ngan_hang_chinh': ('credit_collateral', 'str', 'Ngân hàng giao dịch chính'),
    'du_no_hien_huu_vnd': ('credit_collateral', 'int_nonneg', 'Dư nợ hiện hữu'),
    'han_muc_tong_vnd': ('credit_collateral', 'int_nonneg', 'Tổng hạn mức'),
    'han_muc_chua_dung_vnd': ('credit_collateral', 'int_nonneg', 'Hạn mức chưa dùng'),
    'lai_suat_han_muc_hien_huu': ('credit_collateral', 'ratio_nonneg', 'Lãi suất hạn mức hiện hữu'),
    'loai_tsbd': ('credit_collateral', 'collateral_type', 'Loại tài sản bảo đảm'),
    'gia_tri_tsbd_vnd': ('credit_collateral', 'int_nonneg', 'Giá trị tài sản bảo đảm'),
    'cong_no_xac_nhan_vnd': ('credit_collateral', 'int_nonneg', 'Công nợ phải thu đã xác nhận'),
    'doanh_thu_san_cho_ve_vnd': ('credit_collateral', 'int_nonneg', 'Doanh thu sàn TMĐT chờ về'),
    'chi_phi_don_hang_vnd': ('credit_collateral', 'int_nonneg', 'Chi phí thực hiện đơn hàng'),
    'chung_tu_xuat_vnd': ('credit_collateral', 'int_nonneg', 'Giá trị bộ chứng từ xuất khẩu'),
    'co_chuong_trinh_chuoi': ('credit_collateral', 'bool01', 'Chương trình tài trợ chuỗi SCF'),
    'co_bo_chung_tu_xuat': ('credit_collateral', 'bool01', 'Bộ chứng từ xuất khẩu'),
}

VALID_COLLATERAL = {
    'khong', 'bat_dong_san', 'may_moc', 'so_tiet_kiem',
    'hang_ton', 'dat_nong_nghiep', 'kho_nong_san',
}
VALID_SCOPE = {'thi_truong', 'chi_vpbank'}


def _vnd(n: Any) -> str:
    try:
        return f'{int(n):,}'.replace(',', '.') + ' đ'
    except (TypeError, ValueError):
        return '—'


def _to_engine_str(val: Any) -> str:
    if val is None:
        return ''
    if isinstance(val, bool):
        return '1' if val else '0'
    return str(val)


def _coerce_field(field: str, raw: Any, kind: str) -> Any:
    if kind == 'int_nonneg':
        v = int(round(float(raw)))
        if v < 0:
            raise ValueError(f'{field} không được âm ({raw})')
        return v
    if kind == 'int_any':
        return int(round(float(raw)))
    if kind == 'float_nonneg':
        v = float(raw)
        if v < 0:
            raise ValueError(f'{field} không được âm ({raw})')
        return round(v, 4)
    if kind == 'bool01':
        if isinstance(raw, bool):
            return 1 if raw else 0
        v = int(raw)
        if v not in (0, 1):
            raise ValueError(f'{field} phải là 0 hoặc 1 ({raw})')
        return v
    if kind == 'cic':
        v = int(raw)
        if v not in range(1, 6):
            raise ValueError(f'nhom_no_cic phải từ 1 đến 5 ({raw})')
        return v
    if kind in ('ratio', 'ratio_nonneg'):
        v = float(raw)
        # Nếu người dùng nhập kiểu phần trăm (ví dụ 25 thay vì 0.25) cho tỷ lệ > 1
        if abs(v) > 1.0:
            v = v / 100.0
        if kind == 'ratio_nonneg' and v < 0:
            raise ValueError(f'{field} không được âm ({raw})')
        return round(v, 6)
    if kind == 'scope':
        s = str(raw).strip()
        if s not in VALID_SCOPE:
            raise ValueError(f'pham_vi_tu_van không hợp lệ: {raw}')
        return s
    if kind == 'collateral_type':
        s = str(raw).strip()
        if s not in VALID_COLLATERAL:
            raise ValueError(f'loai_tsbd không hợp lệ: {raw}')
        return s
    if kind == 'iso_date':
        s = str(raw).strip()
        if s:
            date.fromisoformat(s)
        return s
    return str(raw).strip()


def _set_case_field(sim_bundle: dict[str, Any], field: str, value: Any) -> None:
    table_name = FIELD_SPECS[field][0]
    if sim_bundle['tables'].get(table_name) is not None:
        sim_bundle['tables'][table_name][field] = value
    sim_bundle['raw_merged_case'][field] = value
    sim_bundle['engine_inputs']['case'][field] = _to_engine_str(value)


def apply_overrides(bundle: dict[str, Any], overrides: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Áp dụng các thay đổi giả định lên bản sao in-memory của bundle. Trả về (sim_bundle, danh_sách_mô_tả)."""
    sim = copy.deepcopy(bundle)
    applied: list[str] = []

    raw_fields = {k: v for k, v in overrides.items() if k in FIELD_SPECS and v is not None}

    # Chuẩn hóa giá trị
    coerced: dict[str, Any] = {}
    for k, v in raw_fields.items():
        _, kind, _ = FIELD_SPECS[k]
        coerced[k] = _coerce_field(k, v, kind)

    # Tự đồng bộ các cặp phụ thuộc để không vấp lỗi validate_case
    cur_case = sim['engine_inputs']['case']
    if 'gia_tri_tsbd_vnd' in coerced and 'loai_tsbd' not in coerced:
        if coerced['gia_tri_tsbd_vnd'] > 0 and cur_case.get('loai_tsbd') == 'khong':
            coerced['loai_tsbd'] = 'bat_dong_san'
        elif coerced['gia_tri_tsbd_vnd'] == 0:
            coerced['loai_tsbd'] = 'khong'
    if 'loai_tsbd' in coerced and 'gia_tri_tsbd_vnd' not in coerced:
        if coerced['loai_tsbd'] == 'khong':
            coerced['gia_tri_tsbd_vnd'] = 0

    if 'so_nam_hoat_dong' in coerced and 'so_thang_hoat_dong' not in coerced:
        coerced['so_thang_hoat_dong'] = int(round(float(coerced['so_nam_hoat_dong']) * 12))
    elif 'so_thang_hoat_dong' in coerced and 'so_nam_hoat_dong' not in coerced:
        coerced['so_nam_hoat_dong'] = round(int(coerced['so_thang_hoat_dong']) / 12, 2)

    for k, val in coerced.items():
        _, kind, label = FIELD_SPECS[k]
        old_val = sim['raw_merged_case'].get(k)
        _set_case_field(sim, k, val)
        if k.endswith('_vnd'):
            applied.append(f'{label}: {_vnd(old_val)} -> {_vnd(val)}')
        elif kind in ('ratio', 'ratio_nonneg'):
            old_pct = f'{float(old_val) * 100:.1f}%' if old_val not in (None, '') else '—'
            applied.append(f'{label}: {old_pct} -> {val * 100:.1f}%')
        else:
            applied.append(f'{label}: {old_val} -> {val}')

    # Điều chỉnh dòng tiền 26 tuần (nếu có)
    wa = overrides.get('weekly_adjustments')
    if isinstance(wa, dict):
        weekly_tbl = sim['tables'].get('weekly_cashflow_forecasts') or []
        weekly_eng = sim['engine_inputs'].get('weekly') or []
        target_weeks = set(int(w) for w in wa['weeks']) if wa.get('weeks') else set(range(1, 27))

        thu_pct = wa.get('thu_pct_change')
        chi_pct = wa.get('chi_pct_change')
        if thu_pct is not None:
            pct = float(thu_pct)
            if abs(pct) > 1.0:
                pct = pct / 100.0
            for idx, r in enumerate(weekly_eng):
                wk = int(r['tuan'])
                if wk in target_weeks:
                    new_v = apply_pct(r['thu_ky_vong_vnd'], to_decimal(thu_pct) / 100 if abs(to_decimal(thu_pct)) > 1 else to_decimal(thu_pct))
                    r['thu_ky_vong_vnd'] = str(new_v)
                    if idx < len(weekly_tbl):
                        weekly_tbl[idx]['thu_ky_vong_vnd'] = new_v
            scope_txt = f'tuần {sorted(target_weeks)}' if wa.get('weeks') else 'cả 26 tuần'
            applied.append(f'Thu kỳ vọng ({scope_txt}): {pct * 100:+.1f}%')

        if chi_pct is not None:
            pct = float(chi_pct)
            if abs(pct) > 1.0:
                pct = pct / 100.0
            for idx, r in enumerate(weekly_eng):
                wk = int(r['tuan'])
                if wk in target_weeks:
                    new_v = apply_pct(r['chi_ky_vong_vnd'], to_decimal(chi_pct) / 100 if abs(to_decimal(chi_pct)) > 1 else to_decimal(chi_pct))
                    r['chi_ky_vong_vnd'] = str(new_v)
                    if idx < len(weekly_tbl):
                        weekly_tbl[idx]['chi_ky_vong_vnd'] = new_v
            scope_txt = f'tuần {sorted(target_weeks)}' if wa.get('weeks') else 'cả 26 tuần'
            applied.append(f'Chi kỳ vọng ({scope_txt}): {pct * 100:+.1f}%')

        for item in wa.get('week_overrides') or []:
            wk = int(item['tuan'])
            if wk not in range(1, 27):
                raise ValueError(f'Số tuần không hợp lệ: {wk}')
            for idx, r in enumerate(weekly_eng):
                if int(r['tuan']) != wk:
                    continue
                if item.get('thu_ky_vong_vnd') is not None:
                    old_v = int(r['thu_ky_vong_vnd'])
                    new_v = max(0, int(round(float(item['thu_ky_vong_vnd']))))
                    r['thu_ky_vong_vnd'] = str(new_v)
                    if idx < len(weekly_tbl):
                        weekly_tbl[idx]['thu_ky_vong_vnd'] = new_v
                    applied.append(f'Thu tuần {wk}: {_vnd(old_v)} -> {_vnd(new_v)}')
                elif item.get('thu_delta_vnd') is not None:
                    old_v = int(r['thu_ky_vong_vnd'])
                    delta = int(round(float(item['thu_delta_vnd'])))
                    new_v = max(0, old_v + delta)
                    r['thu_ky_vong_vnd'] = str(new_v)
                    if idx < len(weekly_tbl):
                        weekly_tbl[idx]['thu_ky_vong_vnd'] = new_v
                    delta_txt = format(delta, '+,').replace(',', '.')
                    applied.append(f'Thu tuần {wk}: {_vnd(old_v)} -> {_vnd(new_v)} ({delta_txt} đ)')

                if item.get('chi_ky_vong_vnd') is not None:
                    old_v = int(r['chi_ky_vong_vnd'])
                    new_v = max(0, int(round(float(item['chi_ky_vong_vnd']))))
                    r['chi_ky_vong_vnd'] = str(new_v)
                    if idx < len(weekly_tbl):
                        weekly_tbl[idx]['chi_ky_vong_vnd'] = new_v
                    applied.append(f'Chi tuần {wk}: {_vnd(old_v)} -> {_vnd(new_v)}')
                elif item.get('chi_delta_vnd') is not None:
                    old_v = int(r['chi_ky_vong_vnd'])
                    delta = int(round(float(item['chi_delta_vnd'])))
                    new_v = max(0, old_v + delta)
                    r['chi_ky_vong_vnd'] = str(new_v)
                    if idx < len(weekly_tbl):
                        weekly_tbl[idx]['chi_ky_vong_vnd'] = new_v
                    delta_txt = format(delta, '+,').replace(',', '.')
                    applied.append(f'Chi tuần {wk}: {_vnd(old_v)} -> {_vnd(new_v)} ({delta_txt} đ)')

    # Kịch bản không thuộc hồ sơ: lãi suất đổi x điểm %, mọi khoản thu trả nợ về trễ N ngày (engine đọc qua khóa whatif_*)
    case_eng = sim['engine_inputs']['case']
    if overrides.get('so_tien_vay_vnd') is not None:
        amt = int(round(float(overrides['so_tien_vay_vnd'])))
        if isinstance(overrides['so_tien_vay_vnd'], bool) or amt <= 0 or amt > 1_000_000_000_000:
            raise ValueError(f'so_tien_vay_vnd phải lớn hơn 0 và hợp lệ: {overrides["so_tien_vay_vnd"]}')
        case_eng['whatif_so_tien_vay_vnd'] = str(amt)
        applied.append(f'Số tiền vay giả định: {_vnd(amt)}')
    if overrides.get('ky_han_vay_ngay') is not None:
        kd = overrides['ky_han_vay_ngay']
        if isinstance(kd, bool) or not isinstance(kd, (int, float)) or int(kd) != kd or not 7 <= int(kd) <= 365:
            raise ValueError(f'ky_han_vay_ngay phải là số ngày nguyên trong [7, 365]: {kd}')
        case_eng['whatif_ky_han_vay_ngay'] = str(int(kd))
        applied.append(f'Kỳ hạn vay giả định: {int(kd)} ngày')
    if overrides.get('ngay_giai_ngan'):
        ng = str(overrides['ngay_giai_ngan']).strip()
        date.fromisoformat(ng)
        case_eng['whatif_ngay_giai_ngan'] = ng
        applied.append(f'Ngày giải ngân giả định: {ng}')
    if overrides.get('ngay_tra_no'):
        nt = str(overrides['ngay_tra_no']).strip()
        date.fromisoformat(nt)
        case_eng['whatif_ngay_tra_no'] = nt
        applied.append(f'Ngày trả nợ giả định: {nt}')
    if overrides.get('phi_khoan_vay_delta_pt') is not None:
        dp = overrides['phi_khoan_vay_delta_pt']
        if isinstance(dp, bool) or not isinstance(dp, (int, float)) or not -10 <= dp <= 10 or dp == 0:
            raise ValueError(f'phi_khoan_vay_delta_pt phải khác 0 trong [-10, +10] điểm phần trăm: {dp}')
        case_eng['whatif_phi_delta_pt'] = str(dp)
        applied.append(f'Phí khoản vay: {dp:+g} điểm phần trăm (không thấp hơn 0%)')
    if overrides.get('gian_han_ncc_ngay') is not None:
        gd = overrides['gian_han_ncc_ngay']
        if isinstance(gd, bool) or not isinstance(gd, (int, float)) or int(gd) != gd or not 1 <= int(gd) <= 180:
            raise ValueError(f'gian_han_ncc_ngay phải là số ngày nguyên trong [1, 180]: {gd}')
        shift_w = max(1, int(round(int(gd) / 7)))
        weekly_tbl = sim['tables'].get('weekly_cashflow_forecasts') or []
        weekly_eng = sim['engine_inputs'].get('weekly') or []
        orig_out = [int(r['chi_ky_vong_vnd']) for r in weekly_eng]
        new_out = [0] * len(orig_out)
        for idx, val in enumerate(orig_out):
            dst = idx + shift_w
            if dst < len(new_out):
                new_out[dst] += val
        for idx, val in enumerate(new_out):
            weekly_eng[idx]['chi_ky_vong_vnd'] = str(val)
            if idx < len(weekly_tbl):
                weekly_tbl[idx]['chi_ky_vong_vnd'] = val
        applied.append(f'Giãn thanh toán nhà cung cấp: dời chi {int(gd)} ngày (~{shift_w} tuần)')
    if overrides.get('lai_suat_delta_pt') is not None:
        d = overrides['lai_suat_delta_pt']
        if isinstance(d, bool) or not isinstance(d, (int, float)) or not -20 <= d <= 20 or d == 0:
            raise ValueError(f'lai_suat_delta_pt phải là số khác 0 trong [-20, +20] điểm phần trăm: {d}')
        case_eng['whatif_lai_suat_delta_pt'] = str(d)
        applied.append(f'Lãi suất vay (mọi gói): {d:+g} điểm phần trăm (không thấp hơn 0%)')
    if overrides.get('tra_cham_ngay') is not None:
        d = overrides['tra_cham_ngay']
        if isinstance(d, bool) or not isinstance(d, (int, float)) or int(d) != d or not 1 <= d <= 180:
            raise ValueError(f'tra_cham_ngay phải là số ngày nguyên trong [1, 180]: {d}')
        case_eng['whatif_tra_cham_ngay'] = str(int(d))
        applied.append(f'Khách trả chậm: mọi khoản thu dùng trả nợ về trễ {int(d)} ngày')

    if not applied:
        raise ValueError('Chưa có tham số thay đổi giả định hợp lệ nào được áp dụng.')
    return sim, applied


def _compact_top(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = (
        'hang', 'ma_san_pham', 'nha_cung_cap', 'nhom_phu', 'diem',
        'so_tien_tai_tro_vnd', 'ty_le_dap_ung', 'tien_lai_vnd', 'phi_khoan_vay_vnd', 'chi_phi_uoc_tinh_vnd',
        'repayment_total_vnd', 'ngay_giai_ngan_gia_dinh', 'ngay_tra_no_tham_chieu', 'so_ngay_su_dung_von',
        'post_min_balance_vnd', 'stress_5pct_min_vnd', 'stress_delay14_min_vnd',
        'safety_status', 'safety_blockers', 'stress_risk',
        'lai_suat_nam', 'stress_delay_min_vnd', 'delay_simulation_status', 'delayed_beyond',
    )
    return [{k: r.get(k) for k in keys} for r in (rows or [])[:TOP_N]]


def _offer_summary(row: dict[str, Any] | None, buf: int) -> dict[str, Any] | None:
    if not row:
        return None
    post_min = row.get('post_min_balance_vnd')
    post_min_i = int(post_min) if post_min not in (None, '') else None
    blockers = [b for b in str(row.get('safety_blockers') or '').split('|') if b]
    return {
        'ma_san_pham': row.get('ma_san_pham'),
        'so_tien_vay_vnd': int(row.get('so_tien_tai_tro_vnd') or 0),
        'tien_lai_vnd': int(row.get('tien_lai_vnd') or 0),
        'phi_khoan_vay_vnd': int(row.get('phi_khoan_vay_vnd') or 0),
        'chi_phi_uoc_tinh_vnd': int(row.get('chi_phi_uoc_tinh_vnd') or 0),
        'tong_phai_tra_vnd': int(row.get('repayment_total_vnd') or 0),
        'ngay_giai_ngan': row.get('ngay_giai_ngan_gia_dinh'),
        'ngay_dao_han': row.get('ngay_tra_no_tham_chieu'),
        'so_ngay_su_dung_von': int(row.get('so_ngay_su_dung_von') or 0),
        'so_du_thap_nhat_sau_vay_vnd': post_min_i,
        'giu_duoc_muc_an_toan': (post_min_i >= buf) if post_min_i is not None else False,
        'tra_no_dung_han': not any(b in blockers for b in ('POST_FINANCING_NEGATIVE', 'NAMED_SOURCE_INSUFFICIENT', 'SCHEDULE_OUTSIDE_HORIZON')),
        'vuot_han_muc_san_pham': 'EXCEEDS_PRODUCT_LIMIT' in blockers,
        'stress_5pct_min_vnd': row.get('stress_5pct_min_vnd'),
        'stress_delay14_min_vnd': row.get('stress_delay14_min_vnd'),
        'stress_risk': bool(row.get('stress_risk')),
        'safety_blockers': blockers,
    }


def _explain_impact(so_sanh: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    need = so_sanh['nhu_cau_von_vnd']
    if need['chenh_lech'] < 0:
        notes.append(f"Nhu cầu vốn giảm {_vnd(abs(need['chenh_lech']))} giúp giảm áp lực vay và chi phí tài chính.")
    elif need['chenh_lech'] > 0:
        notes.append(f"Nhu cầu vốn tăng thêm {_vnd(need['chenh_lech'])}, đòi hỏi hạn mức/tài sản bảo đảm cao hơn hoặc nguồn vốn đối ứng.")

    ct = so_sanh.get('chi_tiet_tai_tro') or {}
    sim_o = ct.get('gia_dinh')
    goc_o = ct.get('goc')
    if sim_o:
        if sim_o['vuot_han_muc_san_pham']:
            notes.append(f"Rủi ro hạn mức: số tiền vay giả định vượt trần/tỷ lệ ứng tối đa của gói {sim_o['ma_san_pham']}.")
        if not sim_o['giu_duoc_muc_an_toan'] and sim_o['so_du_thap_nhat_sau_vay_vnd'] is not None:
            notes.append(
                f"Rủi ro thanh khoản: số dư thấp nhất sau vay ({_vnd(sim_o['so_du_thap_nhat_sau_vay_vnd'])}) xuống dưới mức đệm an toàn."
            )
        elif sim_o['giu_duoc_muc_an_toan']:
            notes.append(
                f"Khả năng trả nợ khả thi trên kịch bản cơ sở: số dư sau vay vẫn giữ trên mức an toàn ({_vnd(sim_o['so_du_thap_nhat_sau_vay_vnd'])})."
            )
        if sim_o['stress_risk']:
            notes.append('Cảnh báo stress test: phương án vẫn có rủi ro thiếu hụt nếu thu giảm 5%/chi tăng 5% hoặc thu chậm 14 ngày.')
        if goc_o and sim_o['chi_phi_uoc_tinh_vnd'] != goc_o['chi_phi_uoc_tinh_vnd']:
            diff_c = sim_o['chi_phi_uoc_tinh_vnd'] - goc_o['chi_phi_uoc_tinh_vnd']
            notes.append(f"Chi phí vay thay đổi {diff_c:+,} đ (tổng phải trả {_vnd(sim_o['tong_phai_tra_vnd'])}).".replace(',', '.'))
    return notes


def simulate_whatif(
    sme_id: str,
    overrides: dict[str, Any],
    base_snapshot: dict[str, Any] | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Chạy mô phỏng giả định in-memory bằng engine tất định và so sánh với bản gốc."""
    bundle = load_sme_bundle(sme_id, db_path=db_path)

    # Nếu bản gốc đã có CIC từ lúc tra cứu mà DB chưa kịp lưu, đồng bộ từ base_snapshot
    if base_snapshot and base_snapshot.get('ho_so_tin_dung'):
        cred = base_snapshot['ho_so_tin_dung']
        for ck in ('nhom_no_cic', 'no_qua_han'):
            if bundle['raw_merged_case'].get(ck) in (None, '') and cred.get(ck) not in (None, ''):
                _set_case_field(bundle, ck, cred[ck])

    base_delta = int(((base_snapshot or {}).get('risk_appetite') or {}).get('delta_risk', 0))
    sim_delta = base_delta
    has_delta_override = 'delta_risk' in overrides and overrides['delta_risk'] is not None
    if has_delta_override:
        raw_d = overrides['delta_risk']
        if isinstance(raw_d, bool):
            raise ValueError('delta_risk phải là số nguyên trong [-12, +12]')
        sim_delta = int(raw_d)
        if not -12 <= sim_delta <= 12:
            raise ValueError(f'delta_risk ngoài miền [-12, +12]: {sim_delta}')

    other_overrides = {k: v for k, v in overrides.items() if k != 'delta_risk'}
    if other_overrides:
        sim_bundle, applied_changes = apply_overrides(bundle, other_overrides)
    elif has_delta_override:
        sim_bundle = copy.deepcopy(bundle)
        applied_changes = []
    else:
        raise ValueError('Chưa có tham số thay đổi giả định hợp lệ nào được áp dụng.')

    if has_delta_override:
        applied_changes.append(f'Khẩu vị rủi ro (Δ): {base_delta:+d} -> {sim_delta:+d}')

    sim_eval = evaluate_bundle(
        sim_bundle,
        include_simulations=False,
        include_weekly_detail=False,
        delta_risk=sim_delta,
    )
    sim_snap = build_ranking_from_result(sim_eval)

    if sim_snap['ket_luan_an_toan'] == 'ho_so_chua_du':
        raise ValueError('Dữ liệu giả định khiến hồ sơ không đủ điều kiện chạy mô hình 26 tuần.')

    full = sim_snap['ranking']
    sim_snap['loi_nhat_quan'] = check_ranking(sim_snap)
    sim_snap['so_goi_xep_hang'] = len(full)
    sim_snap['ranking'] = full[:TOP_N]
    sim_snap['ranking_con_lai'] = [
        {k: p[k] for k in ('ma_san_pham', 'hang', 'nhom_phu', 'diem', 'so_tien_tai_tro_vnd')}
        for p in full[TOP_N:]
    ]
    sim_credit = sim_bundle['tables'].get('credit_collateral') or {}
    sim_snap['ho_so_tin_dung'] = {k: sim_credit.get(k) for k in CREDIT_KEYS}
    sim_snap['ten_doanh_nghiep'] = (sim_bundle['tables'].get('sme_profile') or {}).get('ten_doanh_nghiep', sme_id)

    # Nếu không truyền base_snapshot thì tính bản gốc ngay tại chỗ
    if base_snapshot is None:
        base_eval = evaluate_bundle(bundle, include_simulations=False, include_weekly_detail=False)
        base_snapshot = build_ranking_from_result(base_eval)
        base_snapshot['ranking'] = (base_snapshot.get('ranking') or [])[:TOP_N]

    base_cf = base_snapshot.get('cashflow') or {}
    sim_cf = sim_snap.get('cashflow') or {}
    base_rej = {r['ma_san_pham'] for r in (base_snapshot.get('rejected_eligibility') or [])}
    sim_rej = {r['ma_san_pham'] for r in (sim_snap.get('rejected_eligibility') or [])}
    base_need = int(base_snapshot.get('nhu_cau_von_vnd') or 0)
    sim_need = int(sim_snap.get('nhu_cau_von_vnd') or 0)

    base_top_row = (base_snapshot.get('ranking') or [None])[0]
    sim_top_row = (sim_snap.get('ranking') or [None])[0]
    base_buf = int(base_snapshot.get('muc_an_toan_vnd') or 0)
    sim_buf = int(sim_snap.get('muc_an_toan_vnd') or 0)

    so_sanh = {
        'thay_doi_ap_dung': applied_changes,
        'ket_luan_an_toan': {
            'goc': base_snapshot.get('ket_luan_an_toan'),
            'gia_dinh': sim_snap.get('ket_luan_an_toan'),
        },
        'nhu_cau_von_vnd': {
            'goc': base_need,
            'gia_dinh': sim_need,
            'chenh_lech': sim_need - base_need,
        },
        'muc_an_toan_vnd': {
            'goc': base_buf,
            'gia_dinh': sim_buf,
        },
        'day_dong_tien_vnd': {
            'goc': base_cf.get('so_du_thap_nhat_vnd'),
            'tuan_goc': base_cf.get('tuan_so_du_thap_nhat'),
            'gia_dinh': sim_cf.get('so_du_thap_nhat_vnd'),
            'tuan_gia_dinh': sim_cf.get('tuan_so_du_thap_nhat'),
        },
        'thieu_hut_co_cau': {
            'goc': bool(base_snapshot.get('thieu_hut_co_cau')),
            'gia_dinh': bool(sim_snap.get('thieu_hut_co_cau')),
        },
        'so_goi_xep_hang': {
            'goc': base_snapshot.get('so_goi_xep_hang', len(base_snapshot.get('ranking') or [])),
            'gia_dinh': sim_snap['so_goi_xep_hang'],
        },
        'top_3_goc': _compact_top(base_snapshot.get('ranking') or []),
        'top_3_gia_dinh': _compact_top(sim_snap.get('ranking') or []),
        'chi_tiet_tai_tro': {
            'goc': _offer_summary(base_top_row, base_buf),
            'gia_dinh': _offer_summary(sim_top_row, sim_buf),
        },
        'goi_moi_dat_dieu_kien': sorted(base_rej - sim_rej),
        'goi_bi_loai_them': sorted(sim_rej - base_rej),
    }
    so_sanh['giai_thich_tac_dong'] = _explain_impact(so_sanh)

    return {
        'thay_doi_ap_dung': applied_changes,
        'so_sanh': so_sanh,
        'snapshot_gia_dinh': sim_snap,
    }


# ---------------------------------------------------------------- Bộ tách tham số tất định (fallback khi không có AI key)

def _parse_vnd(text: str) -> int | None:
    """Chuyển chuỗi tiền Việt ('3 tỷ', '500 triệu', '1,5 tỷ', '200tr', '2.000.000.000') sang VND."""
    s = text.lower().strip()
    m = re.search(r'(\d+(?:[.,]\d+)?)\s*(tỷ|ty|tỉ|triệu|trieu|tr|nghìn|nghin|ngàn|k)\b', s)
    if m:
        num = to_decimal(m.group(1).replace(',', '.'))  # Decimal: 1,1 tỷ = đúng 1.100.000.000
        unit = m.group(2)
        if unit in ('tỷ', 'ty', 'tỉ'):
            return vnd(num * 1_000_000_000)
        if unit in ('triệu', 'trieu', 'tr'):
            return vnd(num * 1_000_000)
        return vnd(num * 1_000)
    m2 = re.search(r'(\d{1,3}(?:[.,]\d{3})+|\d{7,})', s)
    if m2:
        return int(re.sub(r'[.,]', '', m2.group(1)))
    return None


_WORD_NUM = {'một': 1, 'hai': 2, 'ba': 3, 'bốn': 4, 'tư': 4, 'năm': 5, 'sáu': 6, 'bảy': 7, 'tám': 8, 'chín': 9, 'mười': 10}


def _parse_delay_days(q: str) -> int | None:
    """"Khách trả chậm 30 ngày / 2 tuần / một tháng / nửa tháng" -> số ngày (1 đến 180), None nếu không nêu."""
    m = re.search(
        r'(?:chậm|trễ|muộn|dời|lùi|hoãn)[^.,;?\n]{0,25}?'
        r'(?:(nửa|\d{1,3}|' + '|'.join(_WORD_NUM) + r')\s*(ngày|tuần|tháng))',
        q,
    )
    if not m:
        return None
    raw, unit = m.group(1), m.group(2)
    if raw == 'nửa':
        n = 0.5
    else:
        n = float(raw) if raw.isdigit() else float(_WORD_NUM[raw])
    days = int(round(n * {'ngày': 1, 'tuần': 7, 'tháng': 30}[unit]))
    return days if 1 <= days <= 180 else None


def parse_whatif_from_text(question: str) -> dict[str, Any]:
    """Tách các giả định phổ biến bằng regex (dùng làm fallback khi chưa cấu hình GEMINI_API_KEY)."""
    q = question.lower()
    ov: dict[str, Any] = {}
    wa: dict[str, Any] = {}

    # 1. CIC & nợ quá hạn
    m = re.search(r'cic\s*(?:nhóm|nhom|về|ve|là|la|=)?\s*([1-5])\b', q)
    if m:
        ov['nhom_no_cic'] = int(m.group(1))
    if re.search(r'(không|khong|hết|het|xóa|xoa|sạch|sach)\s*(?:còn\s*)?nợ quá hạn', q):
        ov['no_qua_han'] = 0
    elif re.search(r'(có|phát sinh|bị)\s*nợ quá hạn', q):
        ov['no_qua_han'] = 1

    # 2. Tài sản bảo đảm
    m = re.search(r'(?:tài sản bảo đảm|tsbđ|tsbd|bất động sản|bđs)[^.,;?\n]{0,40}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr|đ|vnd)?)', q)
    if m:
        amt = _parse_vnd(m.group(1))
        if amt is not None:
            ov['gia_tri_tsbd_vnd'] = amt
            if re.search(r'bất động sản|bđs', q):
                ov['loai_tsbd'] = 'bat_dong_san'
            elif re.search(r'sổ tiết kiệm|tiền gửi', q):
                ov['loai_tsbd'] = 'so_tiet_kiem'
            elif re.search(r'máy móc', q):
                ov['loai_tsbd'] = 'may_moc'
            elif re.search(r'hàng tồn', q):
                ov['loai_tsbd'] = 'hang_ton'
            elif re.search(r'đất nông nghiệp', q):
                ov['loai_tsbd'] = 'dat_nong_nghiep'
    elif re.search(r'(?:không có|bỏ|xóa)\s*(?:tài sản bảo đảm|tsbđ|tsbd)', q):
        ov['loai_tsbd'] = 'khong'
        ov['gia_tri_tsbd_vnd'] = 0

    # 3. Doanh thu 12 tháng
    m = re.search(r'doanh thu(?:\s*12\s*tháng)?[^.,;?\n]{0,30}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))', q)
    if m:
        amt = _parse_vnd(m.group(1))
        if amt is not None:
            ov['doanh_thu_12_thang_vnd'] = amt

    # 4. Tiền khả dụng / tiền mặt đầu kỳ
    m = re.search(r'(?:tiền khả dụng|tiền mặt|số dư đầu kỳ)[^.,;?\n]{0,30}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))', q)
    if m:
        amt = _parse_vnd(m.group(1))
        if amt is not None:
            ov['tien_kha_dung_vnd'] = amt

    # 5. Chi phí vận hành tháng
    m = re.search(r'(?:chi phí vận hành|opex)(?:\s*tháng)?[^.,;?\n]{0,30}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))', q)
    if m:
        amt = _parse_vnd(m.group(1))
        if amt is not None:
            ov['chi_phi_van_hanh_thang_vnd'] = amt

    # 6. Biên lợi nhuận gộp (%)
    m = re.search(r'biên lợi nhuận gộp[^.,;?\n]{0,25}?(\d+(?:[.,]\d+)?)\s*%', q)
    if m:
        ov['loi_nhuan_gop_pct'] = float(m.group(1).replace(',', '.')) / 100.0

    # 7. Công nợ xác nhận / chi phí đơn hàng / hạn mức chưa dùng
    for pat, key in (
        (r'công nợ(?: phải thu)?(?: xác nhận)?[^.,;?\n]{0,30}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))', 'cong_no_xac_nhan_vnd'),
        (r'hạn mức chưa dùng[^.,;?\n]{0,30}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))', 'han_muc_chua_dung_vnd'),
        (r'chi phí đơn hàng[^.,;?\n]{0,30}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))', 'chi_phi_don_hang_vnd'),
    ):
        m = re.search(pat, q)
        if m:
            amt = _parse_vnd(m.group(1))
            if amt is not None:
                ov[key] = amt

    # 8. Điều chỉnh thu/chi theo % trên 26 tuần
    m = re.search(r'(?:dòng\s*)?thu[^.,;?\n]{0,25}?(tăng|giảm)\s*(\d+(?:[.,]\d+)?)\s*%', q)
    if m:
        sign = 1.0 if m.group(1) == 'tăng' else -1.0
        wa['thu_pct_change'] = sign * float(m.group(2).replace(',', '.')) / 100.0
    m = re.search(r'(?:dòng\s*)?chi(?:\s*kỳ vọng|\s*hàng tuần|\s*các tuần|\s*tất cả)?[^.,;?\n]{0,25}?(tăng|giảm)\s*(\d+(?:[.,]\d+)?)\s*%', q)
    if m:
        sign = 1.0 if m.group(1) == 'tăng' else -1.0
        wa['chi_pct_change'] = sign * float(m.group(2).replace(',', '.')) / 100.0

    # 9. Điều chỉnh thu/chi một tuần cụ thể (ví dụ "tuần 5 giảm chi 200 triệu" / "giảm chi tuần 5 đi 200 triệu")
    week_ovs: list[dict[str, Any]] = []
    for m in re.finditer(
        r'(?:tuần\s*(\d{1,2})[^.,;?\n]{0,25}?(tăng|giảm|thêm|bớt)\s*(thu|chi)|'
        r'(tăng|giảm|thêm|bớt)\s*(thu|chi)[^.,;?\n]{0,20}?tuần\s*(\d{1,2}))'
        r'[^.,;?\n]{0,20}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))',
        q,
    ):
        wk = int(m.group(1) or m.group(6))
        verb = m.group(2) or m.group(4)
        kind = m.group(3) or m.group(5)
        amt = _parse_vnd(m.group(7))
        if amt is not None and 1 <= wk <= 26:
            delta = amt if verb in ('tăng', 'thêm') else -amt
            week_ovs.append({'tuan': wk, f'{kind}_delta_vnd': delta})
    # 9b. Thứ tự "tuần N thu/chi thêm/giảm X" (ví dụ "tuần 4 thu thêm 3 tỷ", "tuần 6 chi giảm 200 triệu")
    seen = {(o['tuan'], k) for o in week_ovs for k in ('thu', 'chi') if f'{k}_delta_vnd' in o}
    for m in re.finditer(
        r'tuần\s*(\d{1,2})[^.,;?\n]{0,15}?\b(thu|chi)\s*(?:được\s*|thêm\s*|tăng\s*|giảm\s*|bớt\s*)*'
        r'(thêm|tăng|giảm|bớt|mất)\s*(?:đi\s*)?[^.,;?\n]{0,10}?(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr))',
        q,
    ):
        wk, kind, verb = int(m.group(1)), m.group(2), m.group(3)
        amt = _parse_vnd(m.group(4))
        if amt is not None and 1 <= wk <= 26 and (wk, kind) not in seen:
            seen.add((wk, kind))
            week_ovs.append({'tuan': wk, f'{kind}_delta_vnd': amt if verb in ('thêm', 'tăng') else -amt})
    if week_ovs:
        wa['week_overrides'] = week_ovs

    # 9c. Khách trả chậm N ngày / lãi suất / phí / giãn nhà cung cấp / tham số khoản vay
    days = _parse_delay_days(q)
    if days is not None:
        if re.search(r'nhà cung cấp|ncc|phải trả', q):
            ov['gian_han_ncc_ngay'] = days
        else:
            ov['tra_cham_ngay'] = days
    m_ncc = re.search(r'(?:giãn|dời|lùi|hoãn)[^.,;?\n]{0,25}?(?:nhà cung cấp|ncc|thanh toán đầu ra|phải trả)[^.,;?\n]{0,20}?(\d{1,3})\s*(ngày|tuần|tháng)', q)
    if m_ncc:
        ncc_days = int(m_ncc.group(1)) * {'ngày': 1, 'tuần': 7, 'tháng': 30}[m_ncc.group(2)]
        if 1 <= ncc_days <= 180:
            ov['gian_han_ncc_ngay'] = ncc_days

    m = (
        re.search(r'lãi suất[^.,;?\n]{0,25}?(tăng|giảm)\s*(?:thêm\s*|đi\s*)?(\d+(?:[.,]\d+)?)\s*(?:%|điểm|đpt|pt)', q)
        or re.search(r'(tăng|giảm)\s*lãi suất[^.,;?\n]{0,20}?(\d+(?:[.,]\d+)?)\s*(?:%|điểm|đpt|pt)', q)
    )
    if m:
        pts = float(m.group(2).replace(',', '.'))
        if 0 < pts <= 20:
            ov['lai_suat_delta_pt'] = pts if m.group(1) == 'tăng' else -pts

    m_fee = re.search(r'phí(?:\s*khoản)?\s*vay[^.,;?\n]{0,25}?(tăng|giảm)\s*(?:thêm\s*|đi\s*)?(\d+(?:[.,]\d+)?)\s*(?:%|điểm|đpt|pt)', q)
    if m_fee:
        pts = float(m_fee.group(2).replace(',', '.'))
        if 0 < pts <= 10:
            ov['phi_khoan_vay_delta_pt'] = pts if m_fee.group(1) == 'tăng' else -pts

    m_loan = re.search(r'(?:nếu|giả sử|thử)?[^.,;?\n]{0,20}?\bvay\s*(?:khoảng|tầm|số tiền)?\s*(\d[\d.,]*\s*(?:tỷ|ty|tỉ|triệu|trieu|tr)\b)', q)
    if m_loan:
        amt = _parse_vnd(m_loan.group(1))
        if amt and 0 < amt <= 1_000_000_000_000:
            ov['so_tien_vay_vnd'] = amt

    m_tenor = re.search(r'(?:kỳ hạn|trong thời gian|thời hạn|vay[^.,;?\n]{0,25}?trong)\s*(\d{1,3})\s*(ngày|tuần|tháng)', q)
    if m_tenor:
        kd = int(m_tenor.group(1)) * {'ngày': 1, 'tuần': 7, 'tháng': 30}[m_tenor.group(2)]
        if 7 <= kd <= 365:
            ov['ky_han_vay_ngay'] = kd

    for pat, key in (
        (r'giải ngân[^.,;?\n]{0,15}?(?:ngày\s*)?(\d{1,2})\s*[/\-]\s*(\d{1,2})\s*[/\-]\s*(\d{4})', 'ngay_giai_ngan'),
        (r'(?:trả nợ|đáo hạn)[^.,;?\n]{0,15}?(?:ngày\s*)?(\d{1,2})\s*[/\-]\s*(\d{1,2})\s*[/\-]\s*(\d{4})', 'ngay_tra_no'),
    ):
        md = re.search(pat, q)
        if md:
            try:
                ov[key] = date(int(md.group(3)), int(md.group(2)), int(md.group(1))).isoformat()
            except ValueError:
                pass

    # 10. Điều chỉnh khẩu vị rủi ro Δ ∈ [-12, +12]
    m_delta = re.search(r'(?:delta|δ|Δ)\s*(?:=|là|la|bằng|bang|về|ve)?\s*([+-]?\d{1,2})\b', question, re.I)
    if m_delta:
        ov['delta_risk'] = max(-12, min(12, int(m_delta.group(1))))
    elif re.search(r'ưu tiên\s*(?:giảm\s*)?(?:chi phí|lãi suất thấp|lãi thấp|vay rẻ)', q):
        ov['delta_risk'] = -12
    elif re.search(r'ưu tiên\s*(?:tốc độ|giải ngân nhanh|đúng hạn|kịp tiến độ|an toàn)', q):
        ov['delta_risk'] = 12
    elif re.search(r'(?:khẩu vị|trọng số)\s*(?:cân bằng|mặc định)', q):
        ov['delta_risk'] = 0

    if wa:
        ov['weekly_adjustments'] = wa
    return ov


def format_whatif_deterministic(sim_out: dict[str, Any]) -> dict[str, Any]:
    """Định dạng kết quả tính thử giả định thành câu trả lời tiếng Việt tất định (không cần AI)."""
    import chat.rm_faq as rm_faq

    ss = sim_out['so_sanh']
    lines = ['**Kết quả tính thử giả định** *(chỉ mô phỏng, không làm thay đổi hồ sơ gốc của doanh nghiệp)*:']
    lines.append('- **Giả định áp dụng:** ' + '; '.join(ss['thay_doi_ap_dung']) + '.')

    v_goc = rm_faq.VERDICT_TEXT.get(ss['ket_luan_an_toan']['goc'], str(ss['ket_luan_an_toan']['goc']))
    v_sim = rm_faq.VERDICT_TEXT.get(ss['ket_luan_an_toan']['gia_dinh'], str(ss['ket_luan_an_toan']['gia_dinh']))
    lines.append(f'- **Kết luận an toàn:** {v_goc} → **{v_sim}**.')

    need = ss['nhu_cau_von_vnd']
    diff = need['chenh_lech']
    diff_txt = f' ({diff:+,} đ)'.replace(',', '.') if diff else ' (không đổi)'
    lines.append(f"- **Nhu cầu vốn:** {_vnd(need['goc'])} → **{_vnd(need['gia_dinh'])}**{diff_txt}.")

    day = ss['day_dong_tien_vnd']
    lines.append(
        f"- **Đáy dòng tiền:** {_vnd(day['goc'])} (tuần {day['tuan_goc']}) → "
        f"**{_vnd(day['gia_dinh'])}** (tuần {day['tuan_gia_dinh']}); "
        f"mức an toàn: {_vnd(ss['muc_an_toan_vnd']['gia_dinh'])}."
    )

    top_sim = ss['top_3_gia_dinh']
    if top_sim:
        top_txt = '; '.join(
            f"#{p['hang']} {p['ma_san_pham']} ({_vnd(p['so_tien_tai_tro_vnd'])}, phủ {rm_faq.pct(p['ty_le_dap_ung'])}, điểm {p['diem']})"
            for p in top_sim
        )
        lines.append(f'- **Top phương án giả định ({ss["so_goi_xep_hang"]["gia_dinh"]} gói hợp lệ):** {top_txt}.')
    else:
        lines.append('- **Top phương án giả định:** không có gói nào được xếp hạng.')

    if top_sim:
        goc = {p['ma_san_pham']: p for p in ss['top_3_goc']}.get(top_sim[0]['ma_san_pham'])
        t = top_sim[0]
        sim_detail = (ss.get('chi_tiet_tai_tro') or {}).get('gia_dinh')
        if sim_detail:
            lines.append(
                f"- **Chi tiết tài trợ ({sim_detail['ma_san_pham']}):** Gốc **{_vnd(sim_detail['so_tien_vay_vnd'])}**, "
                f"lãi {_vnd(sim_detail['tien_lai_vnd'])}, phí {_vnd(sim_detail['phi_khoan_vay_vnd'])} → "
                f"tổng trả **{_vnd(sim_detail['tong_phai_tra_vnd'])}** "
                f"(giải ngân {sim_detail['ngay_giai_ngan']}, đáo hạn {sim_detail['ngay_dao_han']}, {sim_detail['so_ngay_su_dung_von']} ngày)."
            )
            if sim_detail['so_du_thap_nhat_sau_vay_vnd'] is not None:
                buf_ok = 'giữ được mức an toàn' if sim_detail['giu_duoc_muc_an_toan'] else 'KHÔNG giữ được mức an toàn'
                repay_ok = 'đủ khả năng trả nợ đúng hạn' if sim_detail['tra_no_dung_han'] else 'có rủi ro chưa trả đủ nợ đúng hạn'
                lines.append(
                    f"- **Dòng tiền sau vay:** số dư thấp nhất **{_vnd(sim_detail['so_du_thap_nhat_sau_vay_vnd'])}** "
                    f"({buf_ok}, {repay_ok})."
                )
        if goc and any(k in ' '.join(ss['thay_doi_ap_dung']) for k in ('Lãi suất vay', 'Khách trả chậm')):
            parts = [f"chi phí vay ước tính {_vnd(goc['chi_phi_uoc_tinh_vnd'])} → **{_vnd(t['chi_phi_uoc_tinh_vnd'])}**"]
            if t.get('stress_delay_min_vnd') not in (None, ''):
                old = goc.get('stress_delay_min_vnd')
                parts.append(
                    f"số dư thấp nhất khi thu trễ {_vnd(old) if old not in (None, '') else 'chưa đủ dữ liệu'} → **{_vnd(t['stress_delay_min_vnd'])}**"
                )
            elif t.get('delay_simulation_status') == 'INSUFFICIENT_DATA':
                parts.append('chưa đủ dữ liệu nguồn thu để mô phỏng thu trễ')
            lines.append(f"- **Gói #{t['hang']} {t['ma_san_pham']}:** " + '; '.join(parts) + '.')
            if t.get('delayed_beyond'):
                lines.append('- **Lưu ý:** có khoản thu bị đẩy ra ngoài khung 26 tuần, số dư thấp nhất chưa phản ánh phần này.')

    for exp in ss.get('giai_thich_tac_dong') or []:
        lines.append(f'- **Nhận định tác động:** {exp}')

    if ss['goi_moi_dat_dieu_kien']:
        lines.append('- **Gói mới đạt điều kiện (trước đó bị loại):** ' + ', '.join(ss['goi_moi_dat_dieu_kien']) + '.')
    if ss['goi_bi_loai_them']:
        lines.append('- **Gói bị loại thêm so với hồ sơ gốc:** ' + ', '.join(ss['goi_bi_loai_them']) + '.')

    return {
        'tra_loi': '\n'.join(lines),
        'can_xac_minh': [
            'Đây là kết quả tính thử giả định; nếu muốn áp dụng thực tế, RM cần yêu cầu doanh nghiệp cập nhật hồ sơ và bổ sung chứng từ tương ứng.'
        ],
    }
