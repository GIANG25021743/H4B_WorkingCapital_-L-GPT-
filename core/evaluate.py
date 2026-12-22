"""Guarded single-SME financing evaluation & profile completeness diagnostics backed by SQLite via sme_id."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.baseline_evaluate import GROUP
from core.engine import (
    AGRI,
    DEFAULT_DB_PATH,
    HARD,
    day,
    eligibility,
    forecast,
    get_sme_bundle,
    in_scope,
    validate_case,
)
from core.risk_appetite import compute_weights, is_urgent_case
from core.safety import evaluate_safe
from storage.db import save_analysis_run


def _is_missing(val: Any) -> bool:
    return val is None or (isinstance(val, str) and val.strip() == '')


def audit_profile_completeness(bundle: dict[str, Any]) -> dict[str, Any]:
    """Audit all 7 stored SME sections to detect missing required fields and profile quality weaknesses."""
    t = bundle['tables']
    raw = bundle.get('raw_merged_case') or {}
    prof = t['sme_profile']
    fin = t['financial_assessment']
    cred = t['credit_collateral']
    weekly = t['weekly_cashflow_forecasts']
    ar = t['accounts_receivable']
    orders = t['sales_orders']
    docs = t['credit_file_items']

    missing_critical: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    section_status: dict[str, dict[str, Any]] = {}

    # 1. Basic & Legal Profile (sme_profiles)
    prof_req = {
        'ten_doanh_nghiep': 'Tên doanh nghiệp',
        'loai_hinh': 'Loại hình doanh nghiệp (TNHH, CP, Hộ kinh doanh...)',
        'ma_nganh': 'Mã ngành kinh doanh',
        'so_nam_hoat_dong': 'Số năm hoạt động',
        'so_thang_hoat_dong': 'Số tháng hoạt động',
        'co_hoa_don_dien_tu': 'Tình trạng sử dụng hóa đơn điện tử (0/1)',
    }
    prof_missing = [label for k, label in prof_req.items() if _is_missing(prof.get(k))]
    for k, label in prof_req.items():
        if _is_missing(prof.get(k)):
            missing_critical.append(
                {
                    'section': 'sme_profiles',
                    'field': k,
                    'label': label,
                    'impact': 'Không thể kiểm tra phân khúc khách hàng, ngành nghề và thâm niên hoạt động (R01, R03, R05, R06).',
                }
            )
    if _is_missing(prof.get('ma_so_thue_gia_lap')) or _is_missing(prof.get('tinh_thanh')):
        warnings.append(
            {
                'section': 'sme_profiles',
                'code': 'MISSING_BASIC_METADATA',
                'message': 'Chưa bổ sung đầy đủ Mã số thuế hoặc Tỉnh/Thành hoạt động trong hồ sơ pháp lý cơ bản.',
            }
        )
    section_status['sme_profiles'] = {
        'title': 'Hồ sơ pháp lý cơ bản',
        'ready': len(prof_missing) == 0,
        'missing_fields': prof_missing,
    }

    # 2. Financial Assessment (sme_financial_assessments)
    fin_req = {
        'ngay_danh_gia': 'Ngày chốt đánh giá (YYYY-MM-DD)',
        'pham_vi_tu_van': 'Phạm vi tư vấn (thi_truong hoặc chi_vpbank)',
        'doanh_thu_12_thang_vnd': 'Doanh thu 12 tháng gần nhất (VND)',
        'loi_nhuan_gop_pct': 'Biên lợi nhuận gộp (dạng thập phân, ví dụ 0.22)',
        'chi_phi_van_hanh_tren_doanh_thu': 'Tỷ lệ chi phí vận hành / doanh thu',
        'chi_phi_van_hanh_thang_vnd': 'Chi phí vận hành hàng tháng (VND)',
        'tien_kha_dung_vnd': 'Tiền mặt / số dư khả dụng đầu kỳ (VND)',
        'so_ngay_co_the_tu_xoay': 'Số ngày có thể tự xoay xở thanh khoản',
    }
    fin_missing = [label for k, label in fin_req.items() if not fin or _is_missing(fin.get(k))]
    for k, label in fin_req.items():
        if not fin or _is_missing(fin.get(k)):
            missing_critical.append(
                {
                    'section': 'sme_financial_assessments',
                    'field': k,
                    'label': label,
                    'impact': 'Không thể tính đệm an toàn BTC, kiểm tra doanh thu tối thiểu (R04) và đánh giá thiếu hụt cơ cấu.',
                }
            )
    if fin and not fin_missing and _is_missing(fin.get('ngay_chi_trong_yeu')):
        warnings.append(
            {
                'section': 'sme_financial_assessments',
                'code': 'MISSING_CRITICAL_PAYMENT_DATE',
                'message': 'Chưa khai báo Ngày chi trọng yếu (ngay_chi_trong_yeu); hệ thống sẽ tạm lấy đầu tuần thủng đệm an toàn đầu tiên.',
            }
        )
    section_status['sme_financial_assessments'] = {
        'title': 'Chỉ số tài chính & Thanh khoản',
        'ready': len(fin_missing) == 0,
        'missing_fields': fin_missing,
    }

    # 3. Credit & Collateral (sme_credit_collateral)
    cred_req = {
        # nhom_no_cic, no_qua_han: ngân hàng tra cứu CIC sau khi doanh nghiệp đồng ý (không nhập tay)
        'ngan_hang_chinh': 'Ngân hàng giao dịch chính',
        'han_muc_chua_dung_vnd': 'Hạn mức tín dụng hiện hữu chưa dùng (VND)',
        'lai_suat_han_muc_hien_huu': 'Lãi suất hạn mức hiện hữu (0 nếu không có)',
        'loai_tsbd': 'Loại tài sản bảo đảm (khong, bat_dong_san, may_moc, hang_ton...)',
        'gia_tri_tsbd_vnd': 'Giá trị tài sản bảo đảm (VND, bằng 0 nếu không có)',
        'cong_no_xac_nhan_vnd': 'Tổng công nợ phải thu đã xác nhận (VND)',
        'doanh_thu_san_cho_ve_vnd': 'Doanh thu sàn TMĐT chờ về (VND)',
        'chi_phi_don_hang_vnd': 'Chi phí thực hiện đơn hàng mới (VND)',
        'chung_tu_xuat_vnd': 'Giá trị bộ chứng từ xuất khẩu (VND)',
        'co_chuong_trinh_chuoi': 'Tham gia chương trình tài trợ chuỗi SCF (0/1)',
        'co_bo_chung_tu_xuat': 'Có bộ chứng từ xuất khẩu hợp lệ (0/1)',
    }
    cred_missing = [label for k, label in cred_req.items() if not cred or _is_missing(cred.get(k))]
    for k, label in cred_req.items():
        if not cred or _is_missing(cred.get(k)):
            missing_critical.append(
                {
                    'section': 'sme_credit_collateral',
                    'field': k,
                    'label': label,
                    'impact': 'Không thể kiểm tra lịch sử tín dụng CIC, tài sản bảo đảm và nguồn ứng trước (R02, R06-R10).',
                }
            )
    if (
        cred
        and not _is_missing(cred.get('loai_tsbd'))
        and not _is_missing(cred.get('gia_tri_tsbd_vnd'))
        and ((str(cred['loai_tsbd']) == 'khong') != (int(cred['gia_tri_tsbd_vnd']) == 0))
    ):
        missing_critical.append(
            {
                'section': 'sme_credit_collateral',
                'field': 'loai_tsbd/gia_tri_tsbd_vnd',
                'label': 'Mâu thuẫn loại và giá trị tài sản bảo đảm',
                'impact': 'Loại TSBĐ "khong" phải có giá trị bằng 0; có TSBĐ thì giá trị phải > 0.',
            }
        )
    section_status['sme_credit_collateral'] = {
        'title': 'Tín dụng, CIC & Tài sản bảo đảm',
        'ready': len(cred_missing) == 0,
        'missing_fields': cred_missing,
    }

    # Check if engine validate_case passes for eligibility screening
    can_run_eligibility = False
    case_validation_error = ''
    if not (prof_missing or fin_missing or cred_missing):
        try:
            case_for_check = dict(bundle['engine_inputs']['case'])
            # CIC do ngân hàng tra cứu sau khi doanh nghiệp đồng ý; chưa có thì dùng giá trị tạm để kiểm tra các trường còn lại.
            if _is_missing(case_for_check.get('nhom_no_cic')):
                case_for_check['nhom_no_cic'] = '1'
            if _is_missing(case_for_check.get('no_qua_han')):
                case_for_check['no_qua_han'] = '0'
            validate_case(case_for_check)
            can_run_eligibility = True
        except Exception as exc:
            case_validation_error = str(exc)
            missing_critical.append(
                {
                    'section': 'case_validation',
                    'field': 'case',
                    'label': f'Dữ liệu hồ sơ chưa hợp lệ ({case_validation_error})',
                    'impact': 'Cần chỉnh lại giá trị sai định dạng trước khi lọc sản phẩm.',
                }
            )

    # 4. Weekly 26-week cashflow forecast
    weeks_present = sorted({int(r['tuan']) for r in weekly})
    weekly_ok = False
    weekly_error = ''
    if len(weekly) != 26 or weeks_present != list(range(1, 27)):
        missing_weeks = [w for w in range(1, 27) if w not in set(weeks_present)]
        weekly_error = f'Mới có {len(weeks_present)}/26 tuần (thiếu {len(missing_weeks)} tuần).'
        missing_critical.append(
            {
                'section': 'weekly_cashflow_forecasts',
                'field': 'tuan_1_26',
                'label': f'Dự báo dòng tiền 26 tuần ({weekly_error})',
                'impact': 'Chưa thể tính đáy dòng tiền, nhu cầu vốn BTC và mô phỏng dòng tiền trả nợ sau vay.',
            }
        )
    elif can_run_eligibility:
        try:
            forecast(bundle['engine_inputs']['case'], bundle['engine_inputs']['weekly'])
            weekly_ok = True
        except Exception as exc:
            weekly_error = str(exc)
            missing_critical.append(
                {
                    'section': 'weekly_cashflow_forecasts',
                    'field': 'ngay_bat_dau/thu_chi',
                    'label': f'Dữ liệu dòng tiền 26 tuần chưa khớp ngày đánh giá ({weekly_error})',
                    'impact': 'Chu kỳ tuần phải khớp 7 ngày liên tiếp kể từ Ngày đánh giá (ngay_danh_gia).',
                }
            )
    section_status['weekly_cashflow_forecasts'] = {
        'title': 'Dự báo dòng tiền 26 tuần',
        'ready': len(weeks_present) == 26 and not weekly_error,
        'weeks_recorded': len(weeks_present),
        'issue': weekly_error,
    }

    # 5 & 6. Supporting Receivables & Sales Orders consistency checks
    open_ar = [r for r in ar if int(r.get('con_lai_vnd') or 0) > 0]
    confirmed_ar_sum = sum(
        int(r['con_lai_vnd'])
        for r in open_ar
        if int(r.get('xac_nhan_cong_no') or 0) == 1 and r.get('phan_loai_khach') != 'san_tmdt'
    )
    active_orders = [r for r in orders if r.get('trang_thai') == 'da_ky_chua_giao']

    if cred and int(cred.get('cong_no_xac_nhan_vnd') or 0) > 0 and confirmed_ar_sum == 0:
        warnings.append(
            {
                'section': 'accounts_receivable',
                'code': 'MISSING_CONFIRMED_AR_DETAIL',
                'message': 'Có khai báo Công nợ xác nhận > 0 nhưng bảng Công nợ phải thu (accounts_receivable) chưa có hóa đơn xác nhận còn phải thu để đối soát nguồn trả nợ.',
            }
        )
    if cred and int(cred.get('chi_phi_don_hang_vnd') or 0) > 0 and not active_orders:
        warnings.append(
            {
                'section': 'sales_orders',
                'code': 'MISSING_SALES_ORDER_DETAIL',
                'message': 'Có khai báo Chi phí thực hiện đơn hàng > 0 nhưng chưa cập nhật hợp đồng/đơn hàng trong bảng sales_orders.',
            }
        )
    if (
        (prof.get('ma_nganh') == 'nong_san' or (cred and cred.get('loai_tsbd') in AGRI))
        and (not fin or _is_missing(fin.get('ngay_thu_vu_du_kien')))
    ):
        warnings.append(
            {
                'section': 'sme_financial_assessments',
                'code': 'MISSING_HARVEST_DATE',
                'message': 'Doanh nghiệp nông nghiệp / TSBĐ nông sản nhưng chưa khai báo Ngày thu vụ dự kiến (ngay_thu_vu_du_kien), làm mất khả năng xét vay thời vụ nông nghiệp.',
            }
        )
    if len(open_ar) == 0 and len(active_orders) == 0 and (not fin or _is_missing(fin.get('ngay_thu_vu_du_kien'))):
        warnings.append(
            {
                'section': 'accounts_receivable',
                'code': 'NO_NAMED_REPAYMENT_EVIDENCE',
                'message': 'Chưa cập nhật hóa đơn phải thu còn hiệu lực hoặc đơn hàng đã ký chưa giao; nếu doanh nghiệp có nhu cầu vay sẽ bị đánh giá thiếu bằng chứng nguồn thu trả nợ định danh.',
            }
        )

    section_status['accounts_receivable'] = {
        'title': 'Công nợ phải thu chi tiết',
        'total_invoices': len(ar),
        'open_invoices': len(open_ar),
    }
    section_status['sales_orders'] = {
        'title': 'Đơn hàng / Hợp đồng bán',
        'total_orders': len(orders),
        'active_orders': len(active_orders),
    }

    # 7. Credit File Legal/Financial Documents
    missing_docs = [d['ten_ho_so'] for d in docs if d.get('trang_thai') == 'thieu']
    available_docs = [d['ten_ho_so'] for d in docs if d.get('trang_thai') == 'co_san']
    if not docs:
        warnings.append(
            {
                'section': 'credit_file_items',
                'code': 'NO_DOCUMENT_CHECKLIST',
                'message': 'Chưa cập nhật trạng thái 5 giấy tờ pháp lý/tài chính cơ bản.',
            }
        )
    elif missing_docs:
        warnings.append(
            {
                'section': 'credit_file_items',
                'code': 'MISSING_LEGAL_FINANCIAL_DOCS',
                'message': f'Hồ sơ giấy tờ chưa hoàn chỉnh, còn thiếu {len(missing_docs)}/{len(docs)} tài liệu: {", ".join(missing_docs)}.',
            }
        )
    section_status['credit_file_items'] = {
        'title': 'Hồ sơ pháp lý & tài chính',
        'available_count': len(available_docs),
        'missing_count': len(missing_docs),
        'missing_documents': missing_docs,
    }

    # Overall completeness percentage (weighted across key evaluation pillars)
    score = 0
    if section_status['sme_profiles']['ready']:
        score += 20
    elif prof.get('ten_doanh_nghiep'):
        score += 8
    if section_status['sme_financial_assessments']['ready']:
        score += 25
    if section_status['sme_credit_collateral']['ready']:
        score += 20
    if section_status['weekly_cashflow_forecasts']['ready']:
        score += 25
    elif len(weeks_present) > 0:
        score += int(15 * min(len(weeks_present), 26) / 26)
    if docs:
        score += int(10 * len(available_docs) / max(len(docs), 5))

    can_run_full = can_run_eligibility and weekly_ok
    if not can_run_eligibility:
        quality = 'CHUA_DU_THONG_TIN_CO_BAN'
    elif not can_run_full:
        quality = 'DU_LOC_SAN_PHAM_THIEU_DONG_TIEN_26_TUAN'
    elif warnings:
        quality = 'DU_PHAN_TICH_NHUNG_HO_SO_CON_THIEU_SOT'
    else:
        quality = 'HO_SO_DAY_DU_TOT'

    return {
        'completeness_pct': min(100, score),
        'profile_quality': quality,
        'can_run_eligibility': can_run_eligibility,
        'can_run_full_cashflow_analysis': can_run_full,
        'section_status': section_status,
        'missing_critical_items': missing_critical,
        'weakness_and_warning_items': warnings,
    }


def _build_elig_rows(c: dict[str, str], products: list[dict[str, str]]) -> list[dict[str, Any]]:
    sid = c['case_id']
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
    return elig_all


def evaluate_bundle(
    bundle: dict[str, Any],
    include_simulations: bool = False,
    include_weekly_detail: bool = True,
    delta_risk: int = 0,
) -> dict[str, Any]:
    """Evaluate 1 SME's stored DB bundle, gracefully diagnosing incomplete or weak profiles."""
    preview_appetite = compute_weights(False, delta_risk)
    audit = audit_profile_completeness(bundle)
    inp = bundle['engine_inputs']
    c = inp['case']
    weekly_raw = inp['weekly']
    ar = inp['accounts_receivable']
    orders = inp['sales_orders']
    docs = inp['credit_file_items']
    products = inp['products']
    sid = bundle['case_id']
    tables = bundle['tables']

    sme_records_payload = {
        'sme_profile': tables['sme_profile'],
        'financial_assessment': tables['financial_assessment'],
        'credit_collateral': tables['credit_collateral'],
        'record_counts': {
            'weekly_cashflow_rows': len(tables['weekly_cashflow_forecasts']),
            'accounts_receivable_rows': len(tables['accounts_receivable']),
            'open_receivables_count': sum(
                1 for r in tables['accounts_receivable'] if int(r.get('con_lai_vnd') or 0) > 0
            ),
            'accounts_payable_rows': len(tables.get('accounts_payable') or []),
            'sales_orders_rows': len(tables['sales_orders']),
            'credit_file_items_rows': len(tables['credit_file_items']),
        },
        'credit_file_items': tables['credit_file_items'],
    }

    missing_docs_str = '|'.join(x['ten_ho_so'] for x in docs if x.get('trang_thai') == 'thieu')

    # Mode 3: Profile missing critical legal/financial/credit inputs -> Diagnostic report
    if not audit['can_run_eligibility']:
        missing_summary = '; '.join(item['label'] for item in audit['missing_critical_items'][:8])
        return {
            'sme_id': bundle['sme_id'],
            'case_id': sid,
            'analyzed_at': datetime.now(timezone.utc).isoformat(),
            'analysis_mode': 'INCOMPLETE_PROFILE',
            'risk_appetite': preview_appetite,
            'profile_audit': audit,
            'sme_records': sme_records_payload,
            'cashflow_forecast': {'summary': None},
            'eligibility': {
                'advisory_scope': c.get('pham_vi_tu_van') or '',
                'in_scope_total': 0,
                'eligible_count': 0,
                'rejected_in_scope_count': 0,
                'eligible_products': [],
                'rejected_in_scope_products': [],
                'out_of_scope_count': 0,
            },
            'financing_evaluations': [],
            'recommendation_draft': {
                'case_id': sid,
                'pham_vi': c.get('pham_vi_tu_van') or '',
                'nhu_cau_von_btc_vnd': 0,
                'quyet_dinh_so_bo': 'chua_du_thong_tin_ho_so_can_cap_nhat',
                'so_sp_dat_phu_luc_A': 0,
                'so_sp_dat_danh_gia': 0,
                'san_pham_de_xuat': '',
                'so_tien_vnd': 0,
                'phan_nhu_cau_chua_bu_vnd': 0,
                'chi_phi_vnd': '',
                'nguon_tra_no': '',
                'ngay_tra_no': '',
                'kip_tien_do': '',
                'phuong_an_vpbank': '',
                'vpbank_du_dieu_kien': '',
                'vpbank_ly_do_loai': '',
                'phuong_an_phi_tin_dung': f'Hồ sơ mới hoặc chưa cập nhật đủ thông tin bắt buộc ({missing_summary}). Vui lòng bổ sung trên App trước khi chấm điểm phương án vay.',
                'ho_so_chung_con_thieu': missing_docs_str,
                'trang_thai': 'DRAFT_INCOMPLETE_PROFILE',
                'loan_approved': 0,
                'customer_visible': 0,
                'can_rm_xac_minh': 1,
            },
        }

    elig_all = _build_elig_rows(c, products)
    in_scope_elig = [e for e in elig_all if e['trong_pham_vi']]

    # Mode 2: Profile + Financial + Credit valid, so R01-R10 eligibility runs, but 26-week cashflow is missing/invalid
    if not audit['can_run_full_cashflow_analysis']:
        vp_elig = [e for e in elig_all if e['nha_cung_cap'] == 'VPBank' and e['trong_pham_vi']]
        vp_block = '; '.join(e['ma_san_pham'] + ': ' + e['ly_do'] for e in vp_elig if not e['phu_hop'])
        return {
            'sme_id': bundle['sme_id'],
            'case_id': sid,
            'analyzed_at': datetime.now(timezone.utc).isoformat(),
            'analysis_mode': 'PRELIMINARY_ELIGIBILITY_ONLY',
            'risk_appetite': preview_appetite,
            'profile_audit': audit,
            'sme_records': sme_records_payload,
            'cashflow_forecast': {'summary': None},
            'eligibility': {
                'advisory_scope': c['pham_vi_tu_van'],
                'in_scope_total': len(in_scope_elig),
                'eligible_count': sum(1 for e in in_scope_elig if e['phu_hop']),
                'rejected_in_scope_count': sum(1 for e in in_scope_elig if not e['phu_hop']),
                'eligible_products': [e for e in in_scope_elig if e['phu_hop']],
                'rejected_in_scope_products': [e for e in in_scope_elig if not e['phu_hop']],
                'out_of_scope_count': len(elig_all) - len(in_scope_elig),
            },
            'financing_evaluations': [],
            'recommendation_draft': {
                'case_id': sid,
                'pham_vi': c['pham_vi_tu_van'],
                'nhu_cau_von_btc_vnd': 0,
                'quyet_dinh_so_bo': 'ho_so_thieu_du_bao_dong_tien_26_tuan',
                'so_sp_dat_phu_luc_A': sum(1 for e in in_scope_elig if e['phu_hop']),
                'so_sp_dat_danh_gia': 0,
                'san_pham_de_xuat': '',
                'so_tien_vnd': 0,
                'phan_nhu_cau_chua_bu_vnd': 0,
                'chi_phi_vnd': '',
                'nguon_tra_no': '',
                'ngay_tra_no': '',
                'kip_tien_do': '',
                'phuong_an_vpbank': '',
                'vpbank_du_dieu_kien': '|'.join(e['ma_san_pham'] for e in vp_elig if e['phu_hop']),
                'vpbank_ly_do_loai': vp_block,
                'phuong_an_phi_tin_dung': 'Đã lọc sơ bộ điều kiện sản phẩm (R01-R10), nhưng doanh nghiệp chưa cập nhật đủ Dự báo dòng tiền 26 tuần nên chưa thể tính nhu cầu vốn lưu động và mô phỏng khả năng trả nợ.',
                'ho_so_chung_con_thieu': missing_docs_str,
                'trang_thai': 'DRAFT_INCOMPLETE_CASHFLOW',
                'loan_approved': 0,
                'customer_visible': 0,
                'can_rm_xac_minh': 1,
            },
        }

    # Mode 1: Full deterministic V3 evaluation (100% parity with engine + safety gates)
    s, w = forecast(c, weekly_raw)
    need = s['nhu_cau_von_btc_vnd']
    urgent = is_urgent_case(c, s)
    risk_appetite = compute_weights(urgent, delta_risk)
    pd = {p['ma_san_pham']: p for p in products}
    options: list[dict[str, Any]] = []
    simulations: list[dict[str, Any]] = []

    if need > 0:
        for e in elig_all:
            if not e['phu_hop']:
                continue
            row, base, stress, delay = evaluate_safe(
                c, pd[e['ma_san_pham']], s, w, ar, orders, docs, delta_risk=delta_risk
            )
            options.append(row)
            if include_simulations:
                for scenario, series in (
                    ('base', base),
                    ('inflow_minus5_outflow_plus5', stress),
                    ('named_receipts_customer_delay', delay),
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
        so_sp_dat_phu_luc_A=sum(1 for e in in_scope_elig if e['phu_hop']),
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
        ho_so_chung_con_thieu=missing_docs_str,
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

    result: dict[str, Any] = {
        'sme_id': bundle['sme_id'],
        'case_id': bundle['case_id'],
        'analyzed_at': datetime.now(timezone.utc).isoformat(),
        'analysis_mode': 'FULL_EVALUATION',
        'risk_appetite': risk_appetite,
        'profile_audit': audit,
        'sme_records': sme_records_payload,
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
    delta_risk: int = 0,
) -> dict[str, Any]:
    """Fetch 1 SME's stored records from SQLite by sme_id and run working capital evaluation + diagnostics."""
    bundle = get_sme_bundle(sme_id=sme_id, db_path=db_path, auto_seed=auto_seed)
    result = evaluate_bundle(
        bundle,
        include_simulations=include_simulations,
        include_weekly_detail=include_weekly_detail,
        delta_risk=delta_risk,
    )
    if save_run:
        result['run_id'] = save_analysis_run(result, db_path=db_path)
    return result


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(
        description='Đánh giá nhu cầu vốn lưu động, phương án tài trợ & chẩn đoán độ hoàn thiện hồ sơ qua sme_id trong Database.'
    )
    parser.add_argument('sme_id', help='Mã doanh nghiệp (sme_id) đã lưu trong kho lưu trữ SQLite.')
    parser.add_argument('--db', default=str(DEFAULT_DB_PATH), help='Đường dẫn file SQLite DB.')
    parser.add_argument('--include-simulations', action='store_true', help='Kèm chi tiết 26 tuần mô phỏng sau vay.')
    parser.add_argument('--summary-only', action='store_true', help='Lược bỏ mảng chi tiết 26 tuần dòng tiền gốc.')
    parser.add_argument('--save-run', action='store_true', help='Lưu kết quả đánh giá vào bảng case_analysis_runs.')
    parser.add_argument('--delta-risk', type=int, default=0, help='Độ dịch chuyển khẩu vị rủi ro Δ ∈ [-12, +12].')
    parser.add_argument('--out', help='Đường dẫn file JSON để ghi kết quả.')
    args = parser.parse_args()

    res = run(
        sme_id=args.sme_id,
        db_path=args.db,
        include_simulations=args.include_simulations,
        include_weekly_detail=not args.summary_only,
        save_run=args.save_run,
        delta_risk=args.delta_risk,
    )
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(txt + '\n', encoding='utf-8')
    print(txt)
