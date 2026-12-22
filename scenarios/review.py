"""Bản chụp phương án gửi RM duyệt (giữ Top 3 cho AI/FAQ và đính kèm toàn bộ dữ liệu so sánh, độ nhạy, chấm chéo)."""
from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from analyze_case import analyze_sme
from core.evaluate import evaluate_bundle
from core.money import loan_cost, parse_vnd, ratio
from core.ranking import build_ranking_from_result, check_ranking
from storage.db import DEFAULT_DB_PATH, PURPOSE_LABELS, get_purpose, load_sme_bundle
from core.verify import build_cross_audit

TOP_N = 3
CREDIT_KEYS = (
    'nhom_no_cic', 'no_qua_han', 'ngan_hang_chinh',
    'du_no_hien_huu_vnd', 'han_muc_tong_vnd', 'han_muc_chua_dung_vnd', 'lai_suat_han_muc_hien_huu',
    'loai_tsbd', 'gia_tri_tsbd_vnd', 'cong_no_xac_nhan_vnd',
    'doanh_thu_san_cho_ve_vnd', 'chi_phi_don_hang_vnd', 'chung_tu_xuat_vnd',
    'co_chuong_trinh_chuoi', 'co_bo_chung_tu_xuat',
)


def parse_intervals(raw: str) -> list[list[int]]:
    out: list[list[int]] = []
    for part in str(raw or '').split('|'):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-', 1)
            if a.isdigit() and b.isdigit():
                out.append([int(a), int(b)])
        elif part.isdigit():
            out.append([int(part), int(part)])
    return out


def summarize_position_and_triggers(
    bundle: dict[str, Any],
    summary: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[str], list[list[int]]]:
    """Tổng hợp vị thế công nợ phải thu/phải trả và danh sách điểm cần lưu ý (triggers) cho Bước 1."""
    tables = bundle.get('tables') or {}
    fin = tables.get('financial_assessment') or {}
    cred = tables.get('credit_collateral') or {}
    ar_rows = tables.get('accounts_receivable') or []
    ap_rows = tables.get('accounts_payable') or []
    as_of = str(fin.get('ngay_danh_gia') or '2026-12-03').strip()

    receivable = 0
    overdue_ar = 0
    earliest_open_ar_id = ''
    earliest_open_ar_day = ''
    for r in ar_rows:
        rem = int(r.get('con_lai_vnd') or 0)
        if rem <= 0:
            continue
        receivable += rem
        due = str(r.get('han_thanh_toan') or '').strip()
        st = str(r.get('trang_thai') or '').strip()
        if st == 'qua_han' or (due and due < as_of):
            overdue_ar += rem
        exp_day = str(r.get('ngay_thu_du_kien') or '').strip()
        if exp_day and exp_day >= as_of and (not earliest_open_ar_day or exp_day < earliest_open_ar_day):
            earliest_open_ar_day = exp_day
            earliest_open_ar_id = str(r.get('invoice_id') or '')

    payable = 0
    upcoming_dues: list[str] = []
    all_open_dues: list[str] = []
    for r in ap_rows:
        rem = int(r.get('con_lai_vnd') or 0)
        if rem <= 0:
            continue
        payable += rem
        due = str(r.get('han_thanh_toan') or '').strip()
        if due:
            all_open_dues.append(due)
            if due >= as_of:
                upcoming_dues.append(due)
    next_due = min(upcoming_dues) if upcoming_dues else (min(all_open_dues) if all_open_dues else '')

    position = {
        'receivable': receivable,
        'overdue_ar': overdue_ar,
        'payable': payable,
        'next_due': next_due,
        'earliest_ar_id': earliest_open_ar_id,
        'earliest_ar_day': earliest_open_ar_day,
        'debt': int(cred.get('du_no_hien_huu_vnd') or 0),
        'unused': int(cred.get('han_muc_chua_dung_vnd') or 0),
    }

    triggers: list[str] = []
    intervals: list[list[int]] = []
    if summary:
        intervals = parse_intervals(str(summary.get('cac_dot_am') or ''))
        neg_cnt = int(summary.get('so_tuan_am') or 0)
        trough_wk = summary.get('tuan_so_du_thap_nhat')
        min_bal = int(summary.get('so_du_thap_nhat_vnd') or 0)
        need = int(summary.get('nhu_cau_von_btc_vnd') or 0)
        first_low = summary.get('tuan_thung_muc_an_toan_dau_tien')

        if neg_cnt > 0:
            triggers.append(
                f'Tuần {trough_wk} chạm đáy ({min_bal:,} ₫) khi tổng chi vượt thu kỳ vọng; phát sinh {neg_cnt} tuần âm tiền.'.replace(',', '.')
            )
        elif need > 0 and first_low:
            triggers.append(
                f'Số dư không âm nhưng xuống dưới mức đệm an toàn từ tuần {first_low} (thấp nhất tuần {trough_wk}: {min_bal:,} ₫).'.replace(',', '.')
            )
        if int(summary.get('chua_phuc_hoi_muc_an_toan_cuoi_ky') or 0) == 1 and need > 0:
            triggers.append('Cuối tuần 26 số dư dự báo vẫn chưa phục hồi về mức đệm an toàn.')
        if int(summary.get('thieu_hut_co_cau') or 0) == 1:
            triggers.append(
                'Biên lợi nhuận gộp thấp hơn tỷ lệ chi phí vận hành: dấu hiệu thiếu hụt mang tính cơ cấu, không khuyến nghị vay bù lỗ vận hành.'
            )
        deadline = str(fin.get('ngay_chi_trong_yeu') or '').strip()
        if deadline and need > 0:
            try:
                left = (date.fromisoformat(deadline) - date.fromisoformat(as_of)).days
                bridge = int(fin.get('so_ngay_co_the_tu_xoay') or 0)
                if left <= 7:
                    triggers.append(
                        f'Hạn chi bắt buộc {deadline} chỉ còn {max(0, left)} ngày (tự xoay thêm {bridge} ngày) — cần chú ý tiến độ giải ngân.'
                    )
            except ValueError:
                pass
        if overdue_ar > 0:
            triggers.append(
                f'Đang có {overdue_ar:,} ₫ công nợ phải thu quá hạn chưa thu hồi.'.replace(',', '.')
            )
        if not triggers:
            triggers.append('Dự báo 26 tuần chưa phát sinh cảnh báo thiếu hụt dòng tiền hay thủng mức đệm an toàn.')

    return position, triggers, intervals


def build_decision_view(data: dict[str, Any], position: dict[str, Any]) -> dict[str, Any]:
    """Tạo khối kết luận (title, reason, selected, reference, actions) đồng nhất cho giao diện SME & RM."""
    verdict = data.get('ket_luan_an_toan', '')
    offers = data.get('all_offers') or data.get('ranking') or []
    selected_code = data.get('san_pham_engine_de_xuat') or ''
    ref_code = selected_code or (offers[0]['ma_san_pham'] if offers else '')
    pick = next((o for o in offers if o['ma_san_pham'] == ref_code), None)

    BLOCKER_TEXT = {
        'NAMED_SOURCE_INSUFFICIENT': 'Nguồn thu có mã và ngày đối soát được chưa đủ gốc, lãi và phí.',
        'NAMED_SOURCE_MISSING': 'Chưa có nguồn thu định danh (hóa đơn/đơn hàng) trong kỳ sử dụng vốn.',
        'POST_FINANCING_NEGATIVE': 'Mô phỏng dòng tiền sau vay vẫn còn tuần bị âm.',
        'POST_FINANCING_BELOW_BUFFER': 'Số dư sau khi trả nợ xuống dưới mức đệm an toàn.',
        'LATE_DISBURSEMENT_OR_BRIDGE_UNVERIFIED': 'Thời gian giải ngân dự kiến trễ hơn hạn chi bắt buộc sau khi cộng ngày tự xoay.',
        'FUNDING_GAP_UNVERIFIED': 'Số tiền tài trợ chỉ đáp ứng một phần nhu cầu, cần xác minh nguồn bù phần còn thiếu.',
        'TENOR_EXCEEDED': 'Thời gian sử dụng vốn vượt 1,5 lần kỳ hạn tối đa của sản phẩm.',
        'SCHEDULE_OUTSIDE_HORIZON': 'Ngày hoàn trả nằm ngoài cửa sổ dự báo 26 tuần.',
        'REPAYMENT_DATE_MISSING': 'Chưa xác định được ngày thu nguồn trả nợ.',
        'STRUCTURAL_DEFICIT': 'Doanh nghiệp đang thiếu hụt dòng tiền mang tính cơ cấu.',
    }

    if verdict == 'khong_can_von':
        title = 'Chưa cần vay vốn lưu động'
        reason = 'Dự báo 26 tuần không có tuần âm tiền và số dư luôn đảm bảo mức đệm an toàn.'
    elif verdict == 'khong_nen_vay_thieu_hut_co_cau':
        title = 'Chưa khuyến nghị vay · Thiếu hụt cơ cấu'
        reason = 'Biên lợi nhuận gộp hiện thấp hơn tỷ lệ chi phí vận hành trên doanh thu; vay ngắn hạn không giải quyết được lỗ vận hành.'
    elif selected_code and pick:
        title = f"Đề xuất có điều kiện · {pick['ma_san_pham']} ({pick['nha_cung_cap']})"
        reason = (
            f"Đáp ứng {round(float(pick['ty_le_dap_ung']) * 100, 1)}% nhu cầu vốn có đệm, đạt các kiểm tra cơ sở về tiến độ, "
            'nguồn trả định danh và mức đệm sau vay; cần chuyên viên RM xác minh chứng từ thực tế.'
        )
    elif pick:
        raw_b = [b for b in str(pick.get('safety_blockers') or '').split('|') if b]
        b_desc = ' '.join(BLOCKER_TEXT.get(b, b) for b in raw_b[:2]) or 'Cần chuyên viên đối soát thêm nguồn trả và chứng từ.'
        title = 'Chưa khuyến nghị vay ngay · Cần bổ sung điều kiện'
        reason = f"{pick['ma_san_pham']} · {b_desc}"
    else:
        title = 'Chưa có sản phẩm phù hợp điều kiện hồ sơ'
        reason = 'Các sản phẩm trong phạm vi tư vấn hiện bị chặn bởi điều kiện sàng lọc Phụ lục A (R01–R10).'

    actions: list[str] = []
    if position.get('overdue_ar', 0) > 0:
        actions.append(
            f"Ưu tiên đôn đốc thu hồi {position['overdue_ar']:,} ₫ công nợ phải thu đã quá hạn.".replace(',', '.')
        )
    if position.get('earliest_ar_id'):
        actions.append(
            f"Trao đổi khả năng thu sớm hóa đơn {position['earliest_ar_id']} (dự kiến về {position['earliest_ar_day']}); cần xác nhận chiết khấu thanh toán sớm trước khi đổi dự báo."
        )
    if position.get('next_due'):
        actions.append(
            f"Rà soát khoản phải trả hạn {position['next_due']} và thương lượng giãn hạn thanh toán với nhà cung cấp."
        )
    if verdict == 'khong_nen_vay_thieu_hut_co_cau':
        actions.append('Tái cơ cấu chi phí vận hành và cải thiện biên lợi nhuận gộp trước khi xem xét vay vốn lưu động.')
    else:
        actions.append('Kiểm tra khả năng bổ sung vốn chủ sở hữu hoặc điều chỉnh quy mô/lịch chi các khoản chưa cấp bách.')

    return {
        'selected': selected_code or None,
        'reference': ref_code or None,
        'title': title,
        'reason': reason,
        'actions': actions,
    }


def _compute_sensitivity(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for d in (-12, 0, 12):
        ev = evaluate_bundle(bundle, include_simulations=False, include_weekly_detail=False, delta_risk=d)
        rk = build_ranking_from_result(ev)
        top_codes = [x['ma_san_pham'] for x in (rk.get('ranking') or [])[:3]]
        out.append({'delta': d, 'top': top_codes})
    return out


def build_review_snapshot(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    delta_risk: int = 0,
) -> dict[str, Any] | None:
    """Trả về None nếu hồ sơ chưa đủ để xếp hạng (không gửi RM)."""
    bundle = load_sme_bundle(sme_id, db_path=db_path)
    res = analyze_sme(
        sme_id,
        db_path=db_path,
        auto_seed=False,
        include_simulations=True,
        include_weekly_detail=True,
        save_run=False,
        delta_risk=delta_risk,
    )
    data = build_ranking_from_result(res)
    if data['ket_luan_an_toan'] == 'ho_so_chua_du':
        return None

    full = data['ranking']
    data['loi_nhat_quan'] = check_ranking(data)  # kiểm tra trên toàn bộ bảng xếp hạng trước khi cắt top 3
    data['so_goi_xep_hang'] = len(full)
    data['all_offers'] = full
    data['ranking'] = full[:TOP_N]
    data['ranking_con_lai'] = [
        {k: p[k] for k in ('ma_san_pham', 'hang', 'nhom_phu', 'diem', 'so_tien_tai_tro_vnd')}
        for p in full[TOP_N:]
    ]

    tables = bundle['tables']
    credit = tables.get('credit_collateral') or {}
    prof = tables.get('sme_profile') or {}
    docs = tables.get('credit_file_items') or []
    summary = res['cashflow_forecast']['summary']
    weekly_26 = res['cashflow_forecast'].get('weekly_26') or []
    position, triggers, intervals = summarize_position_and_triggers(bundle, summary)

    purpose_code = get_purpose(sme_id, db_path=db_path)
    data['purpose'] = purpose_code
    data['purpose_label'] = PURPOSE_LABELS.get(purpose_code, '')
    data['ho_so_tin_dung'] = {k: credit.get(k) for k in CREDIT_KEYS}
    data['sme_profile'] = prof
    data['ten_doanh_nghiep'] = prof.get('ten_doanh_nghiep', sme_id)
    data['documents'] = docs
    data['weekly_26'] = weekly_26
    data['position'] = position
    data['triggers'] = triggers
    data['intervals'] = intervals
    data['decision_view'] = build_decision_view(data, position)
    data['sensitivity'] = _compute_sensitivity(bundle)
    data['cross_audit'] = build_cross_audit(res, data)
    return data


def apply_rm_edits(
    snapshot: dict[str, Any],
    edit: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Áp dụng và kiểm tra hợp lệ các chỉnh sửa của RM trước khi duyệt (trên bản sao của snapshot)."""
    if not edit:
        return snapshot, None

    snap = copy.deepcopy(snapshot)
    dv = snap.setdefault('decision_view', build_decision_view(snap, snap.get('position') or {}))
    offers: list[dict[str, Any]] = snap.get('all_offers') or snap.get('ranking') or []
    need = int(snap.get('nhu_cau_von_vnd') or 0)

    base_code = dv.get('selected') or ''
    base_title = str(dv.get('title') or '').strip()
    base_reason = str(dv.get('reason') or '').strip()

    new_title = str(edit.get('title') if edit.get('title') is not None else base_title).strip()
    new_reason = str(edit.get('reason') if edit.get('reason') is not None else base_reason).strip()
    new_code = str(edit.get('code') if edit.get('code') is not None else base_code).strip()
    raw_docs = edit.get('docs') or []
    extra_docs = [str(x).strip() for x in raw_docs if str(x).strip()][:12]
    note = str(edit.get('note') or '').strip()
    why = str(edit.get('why') or '').strip()

    changes: list[str] = []
    major = False
    stale = False

    if new_title and new_title != base_title:
        changes.append(f'Kết luận: “{base_title}” → “{new_title}”')
        dv['title'] = new_title
        major = True
    if new_reason and new_reason != base_reason:
        changes.append('Viết lại lý do kết luận')
        dv['reason'] = new_reason
        major = True

    if new_code != base_code:
        if new_code and not any(o['ma_san_pham'] == new_code for o in offers):
            raise ValueError('Chỉ chọn được sản phẩm đủ điều kiện hồ sơ (Phụ lục A).')
        changes.append(f"Phương án: {base_code or 'không đề xuất'} → {new_code or 'không đề xuất sản phẩm'}")
        dv['selected'] = new_code or None
        dv['reference'] = new_code or dv.get('reference')
        snap['san_pham_rm_chon'] = new_code
        major = True
        stale = True

    target_offer = next((o for o in offers if o['ma_san_pham'] == new_code), None) if new_code else None
    if target_offer and edit.get('amount') not in (None, ''):
        new_amt = parse_vnd(edit['amount'], 'Số tiền đề xuất')  # Decimal, từ chối NaN/Infinity/số âm
        max_amt = int(target_offer['so_tien_tai_tro_vnd'])
        if new_amt != max_amt:
            if not (0 < new_amt <= max_amt):
                raise ValueError(
                    f'Số tiền đề xuất phải lớn hơn 0 và không vượt {max_amt:,} ₫ (mức hệ thống tính theo trần và tỷ lệ ứng).'.replace(',', '.')
                )
            changes.append(f"Số tiền {new_code}: {max_amt:,} ₫ → {new_amt:,} ₫".replace(',', '.'))
            rate = Decimal(str(target_offer['lai_suat_nam']))
            fee_pct = Decimal(str(target_offer.get('phi_pct') or '0'))
            days_use = int(target_offer.get('so_ngay_su_dung_von') or 0)
            total_cost = int((Decimal(new_amt) * (rate * days_use / 365 + fee_pct)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
            interest_vnd = int((Decimal(new_amt) * rate * days_use / 365).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
            fee_vnd = total_cost - interest_vnd
            cov = round(new_amt / need, 6) if need else 0.0

            for collection in (offers, snap.get('ranking') or []):
                for item in collection:
                    if item['ma_san_pham'] == new_code:
                        item['so_tien_tai_tro_goc_vnd'] = max_amt
                        item['so_tien_tai_tro_vnd'] = new_amt
                        item['tien_lai_vnd'] = interest_vnd
                        item['phi_khoan_vay_vnd'] = fee_vnd
                        item['chi_phi_uoc_tinh_vnd'] = total_cost
                        item['ty_le_dap_ung'] = cov
                        item['thieu_von_vnd'] = max(0, need - new_amt)
                        item['repayment_total_vnd'] = new_amt + total_cost
                        item['rm_da_chinh'] = True
            major = True
            stale = True

    # Đảm bảo nếu RM chọn một gói ngoài Top 3 thì gói đó cũng xuất hiện trong danh sách SME xem được
    if target_offer and not any(x['ma_san_pham'] == new_code for x in (snap.get('ranking') or [])):
        snap['ranking'] = [copy.deepcopy(target_offer), *(snap.get('ranking') or [])]

    if extra_docs:
        changes.append(f'Yêu cầu thêm {len(extra_docs)} chứng từ')
    if note:
        changes.append('Thêm ghi chú gửi doanh nghiệp')

    if major and not why:
        raise ValueError('Vui lòng nhập lý do chỉnh sửa nội bộ khi thay đổi kết luận, sản phẩm hoặc số tiền.')

    if not changes:
        return snap, None

    rm_record = {
        'changes': changes,
        'major': major,
        'stale': stale,
        'docs': extra_docs,
        'note': note,
        'why': why,
        'selected_code': dv.get('selected') or '',
    }
    snap['rm_edits'] = rm_record
    return snap, rm_record
