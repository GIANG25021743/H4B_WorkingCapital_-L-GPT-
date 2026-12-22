"""Cơ chế phát hiện tín hiệu nghiệp vụ và đặt câu hỏi chủ động cho SME Agent.

Chuyển các phát hiện từ Engine (dòng tiền âm kéo dài, rủi ro trả nợ, công nợ quá hạn/chậm,
vượt hạn mức, sắp thủng mức an toàn, thiếu chứng từ, chênh lệch nhu cầu) thành câu hỏi
xác minh có ưu tiên, tránh hỏi lại thông tin hệ thống đã có.
"""
from __future__ import annotations

from datetime import date
import re
from typing import Any

import chat.rm_faq as rm_faq

COLLATERAL_LABELS = {
    'bat_dong_san': 'bất động sản',
    'may_moc': 'máy móc thiết bị',
    'so_tiet_kiem': 'sổ tiết kiệm',
    'hang_ton': 'hàng tồn kho',
    'dat_nong_nghiep': 'đất nông nghiệp',
    'kho_nong_san': 'kho nông sản',
}

CLARIFICATION_TAGS = {
    'xac_minh_co_cau': 'Nguyên nhân dòng tiền âm',
    'nguyen_nhan_chenh_lech': 'Nguyên nhân chênh lệch',
    'xac_minh_doi_tac': 'Xác minh đối tác',
    'bo_sung_tsbd_nguon_von': 'Bổ sung TSBĐ/vốn',
    'bo_sung_chung_tu': 'Kế hoạch bổ sung chứng từ',
    'xac_nhan_thoi_diem': 'Xác nhận thời điểm cần vốn',
}

PROACTIVE_PENDING_STATES = set(CLARIFICATION_TAGS) | {'mo_phong_rui_ro'}


def _iso_to_vn(s: str) -> str:
    try:
        d = date.fromisoformat(str(s))
        return f'{d.day:02d}/{d.month:02d}/{d.year}'
    except ValueError:
        return str(s)


def _views_map(views: dict[str, str] | list[dict[str, Any]] | None) -> dict[str, str]:
    if not views:
        return {}
    if isinstance(views, dict):
        return {str(k): str(v) for k, v in views.items() if v is not None}
    out: dict[str, str] = {}
    for item in views:
        k = item.get('kind')
        if k:
            out[str(k)] = str(item.get('value') or item.get('gia_tri') or '')
    return out


def _missing_docs_list(snapshot: dict[str, Any]) -> list[str]:
    docs: list[str] = []
    seen: set[str] = set()
    for item in (snapshot.get('ho_so_chung_con_thieu') or '').split('|'):
        t = item.strip()
        if t and t not in seen:
            seen.add(t)
            docs.append(t)
    for row in snapshot.get('documents') or []:
        if row.get('trang_thai') == 'thieu':
            name = str(row.get('ten_ho_so') or row.get('ma_ho_so') or '').strip()
            if name and name not in seen:
                seen.add(name)
                docs.append(name)
    ranking = snapshot.get('ranking') or []
    if ranking:
        raw_pdocs = str(ranking[0].get('product_docs_to_verify') or '')
        for item in raw_pdocs.split('|'):
            t = item.strip()
            if t and t not in seen:
                seen.add(t)
                docs.append(t)
    return docs


def _parse_delay_days(raw: Any) -> int:
    if raw is None or raw == '':
        return 0
    if isinstance(raw, (int, float)):
        return int(raw)
    s = str(raw).strip()
    if s.isdigit():
        return int(s)
    matches = [int(x) for x in re.findall(r':(\d+)d\b', s)]
    return max(matches) if matches else 0


def _has_tag(note: str, pending_key: str) -> bool:
    tag = CLARIFICATION_TAGS.get(pending_key, '')
    return bool(tag and f'[{tag}]:' in note)


def detect_signals(
    snapshot: dict[str, Any] | None,
    views: dict[str, str] | list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Phát hiện và xếp hạng ưu tiên các tín hiệu nghiệp vụ từ kết quả Engine và quan điểm đã lưu."""
    if not snapshot or not (snapshot.get('cashflow') or {}):
        return []

    cf = snapshot.get('cashflow') or {}
    pos = snapshot.get('position') or {}
    cred = snapshot.get('ho_so_tin_dung') or {}
    fin = snapshot.get('sme_summary') or {}
    ranking = snapshot.get('ranking') or []
    vmap = _views_map(views)
    note = vmap.get('ghi_chu', '')

    need = int(cf.get('nhu_cau_von_btc_vnd') or 0)
    so_tuan_am = int(cf.get('so_tuan_am') or 0)
    thieu_hut_co_cau = int(cf.get('thieu_hut_co_cau') or 0)
    chua_phuc_hoi = int(cf.get('chua_phuc_hoi_muc_an_toan_cuoi_ky') or 0)
    first_low = cf.get('tuan_thung_muc_an_toan_dau_tien')

    signals: list[dict[str, Any]] = []

    # 1. Dòng tiền âm kéo dài / thiếu hụt cơ cấu (ảnh hưởng lớn nhất tới quyết định có nên vay hay không)
    if (thieu_hut_co_cau == 1 or so_tuan_am >= 2 or (chua_phuc_hoi == 1 and need > 0)) and not _has_tag(note, 'xac_minh_co_cau'):
        if thieu_hut_co_cau == 1:
            finding = (
                f'Hồ sơ có dấu hiệu **thiếu hụt mang tính cơ cấu** (biên lợi nhuận gộp thấp hơn tỷ lệ chi phí vận hành) '
                f'với {so_tuan_am} tuần âm tiền.'
            )
        else:
            dots = f" (các đợt âm: {cf['cac_dot_am']})" if cf.get('cac_dot_am') else ''
            finding = (
                f"Dòng tiền dự báo **âm kéo dài {so_tuan_am} tuần**{dots}, "
                f"đáy thấp nhất {rm_faq.vnd(cf.get('so_du_thap_nhat_vnd') or 0)} vào tuần {cf.get('tuan_so_du_thap_nhat')}."
            )
        signals.append({
            'id': 'structural_prolonged_negative',
            'priority': 1,
            'label': 'Dòng tiền âm kéo dài',
            'finding': finding,
            'question': (
                'Để tư vấn đúng hướng, nguyên nhân chính gây thiếu hụt kéo dài là do chi phí vận hành/giá vốn cao, '
                'doanh thu sụt giảm tạm thời, hay do khách hàng chậm thanh toán?'
            ),
            'pending': 'xac_minh_co_cau',
            'chips': ['Do chi phí/giá vốn cao', 'Do khách hàng chậm trả', 'Do doanh thu giảm tạm thời'],
        })

    # 2. Nhu cầu khách hàng khác kết quả tính toán
    wish_raw = vmap.get('so_tien_mong_muon', '')
    wish_amt = int(wish_raw) if wish_raw.isdigit() else None
    mismatch_flag = vmap.get('xac_nhan_nhu_cau') == 'khong_khop'
    large_diff = wish_amt is not None and need > 0 and abs(wish_amt - need) >= max(50_000_000, int(need * 0.10))
    if need > 0 and (mismatch_flag or large_diff) and not _has_tag(note, 'nguyen_nhan_chenh_lech'):
        if wish_amt is not None:
            finding = f'Nhu cầu bạn nêu (**{rm_faq.vnd(wish_amt)}**) đang chênh lệch so với mức hệ thống tính từ dòng tiền (**{rm_faq.vnd(need)}**).'
        else:
            finding = f'Bạn cho biết nhu cầu thực tế chưa khớp với mức **{rm_faq.vnd(need)}** hệ thống tính.'
        signals.append({
            'id': 'need_mismatch',
            'priority': 2,
            'label': 'Nhu cầu khác kết quả tính toán',
            'finding': finding,
            'question': 'Nguyên nhân chính của sự chênh lệch này là gì (ví dụ: có đơn hàng mới chưa nhập, khoản chi phát sinh thêm, hay muốn giữ dự phòng tiền mặt)?',
            'pending': 'nguyen_nhan_chenh_lech',
            'chips': ['Có đơn hàng mới chưa nhập', 'Có khoản chi phát sinh thêm', 'Muốn dự phòng thêm tiền mặt'],
        })

    # 3. Phương án có rủi ro trả nợ
    risky_rows = [r for r in ranking if r.get('stress_risk')]
    top_row = ranking[0] if ranking else None
    top_blockers = str(top_row.get('safety_blockers') or '') if top_row else ''
    has_repay_blocker = any(
        b in top_blockers for b in ('POST_FINANCING_NEGATIVE', 'POST_FINANCING_BELOW_BUFFER', 'NAMED_SOURCE_INSUFFICIENT')
    )
    if need > 0 and (risky_rows or snapshot.get('ket_luan_an_toan') == 'chua_co_phuong_an_an_toan' or has_repay_blocker):
        target = risky_rows[0] if risky_rows else top_row
        if target:
            finding = (
                f"Phương án **{target['ma_san_pham']}** có rủi ro trả nợ khi biến động: "
                f"số dư tối thiểu sau vay khi thu giảm 5%/chi tăng 5% là **{rm_faq.vnd(target.get('stress_5pct_min_vnd') or 0)}**"
            )
            if target.get('stress_delay14_min_vnd') is not None:
                finding += f", và khi nguồn thu về chậm 14 ngày là **{rm_faq.vnd(target['stress_delay14_min_vnd'])}**."
            else:
                finding += '.'
        else:
            finding = 'Chưa có phương án nào vượt qua đầy đủ các kiểm tra an toàn trả nợ sau vay.'
        signals.append({
            'id': 'repayment_risk',
            'priority': 3,
            'label': 'Phương án có rủi ro trả nợ',
            'finding': finding,
            'question': 'Bạn có muốn mình chạy thử mô phỏng ngay (ví dụ: thu giảm 5%, giảm chi 10%, hoặc thu sớm công nợ) để xem phương án an toàn hơn không?',
            'pending': 'mo_phong_rui_ro',
            'chips': ['Nếu thu giảm 5% thì sao?', 'Nếu giảm chi 10% thì sao?', 'Nếu thu tăng 10% thì sao?'],
        })

    # 4. Nhu cầu vốn vượt hạn mức
    unused_limit = int(cred.get('han_muc_chua_dung_vnd') or 0)
    total_limit = int(cred.get('han_muc_tong_vnd') or 0)
    top_gap = int(top_row.get('thieu_von_vnd') or 0) if top_row else 0
    exceeds_bank_limit = (unused_limit > 0 and need > unused_limit) or (total_limit > 0 and need > total_limit)
    exceeds_offer = top_gap > 0 or 'FUNDING_GAP_UNVERIFIED' in top_blockers
    if need > 0 and (exceeds_bank_limit or exceeds_offer) and not _has_tag(note, 'bo_sung_tsbd_nguon_von'):
        col_type = str(cred.get('loai_tsbd') or '')
        col_val = int(cred.get('gia_tri_tsbd_vnd') or 0)
        if exceeds_bank_limit and unused_limit > 0:
            finding = f'Nhu cầu vốn **{rm_faq.vnd(need)}** đang vượt hạn mức tín dụng chưa dùng hiện có (**{rm_faq.vnd(unused_limit)}**).'
        else:
            finding = f'Gói xếp hạng cao nhất hiện mới đáp ứng tối đa **{rm_faq.vnd(top_row["so_tien_tai_tro_vnd"])}** (còn thiếu **{rm_faq.vnd(top_gap)}**).'
        if col_type and col_type != 'khong' and col_val > 0:
            col_name = COLLATERAL_LABELS.get(col_type, col_type)
            question = (
                f'Hệ thống đã ghi nhận tài sản bảo đảm hiện có ({col_name}, trị giá **{rm_faq.vnd(col_val)}**). '
                'Doanh nghiệp có thể bổ sung thêm tài sản bảo đảm hoặc nguồn vốn tự có/đối ứng cho phần vượt hạn mức không?'
            )
        elif vmap.get('san_sang_the_chap') == 'co':
            question = 'Bạn đã xác nhận sẵn sàng thế chấp. Doanh nghiệp dự kiến dùng tài sản bảo đảm giá trị khoảng bao nhiêu hoặc có nguồn vốn tự có nào bổ sung phần vượt hạn mức không?'
        else:
            question = 'Doanh nghiệp có tài sản bảo đảm hoặc nguồn vốn tự có nào để bổ sung cho phần nhu cầu vượt hạn mức không?'
        signals.append({
            'id': 'need_exceeds_limit',
            'priority': 4,
            'label': 'Nhu cầu vốn vượt hạn mức',
            'finding': finding,
            'question': question,
            'pending': 'bo_sung_tsbd_nguon_von',
            'chips': ['Có thể bổ sung tài sản bảo đảm', 'Có thể góp thêm vốn tự có', 'Chỉ vay trong hạn mức hiện có'],
        })

    # 5. Khoản phải thu có nguy cơ về chậm
    overdue_ar = int(pos.get('overdue_ar') or 0)
    delay_days = _parse_delay_days(top_row.get('delay_avg_days')) if top_row else 0
    if (overdue_ar > 0 or (delay_days > 0 and any(r.get('stress_risk') for r in ranking))) and not _has_tag(note, 'xac_minh_doi_tac'):
        if overdue_ar > 0:
            extra = ''
            if pos.get('earliest_ar_id') and pos.get('earliest_ar_day'):
                extra = f" (hóa đơn gần nhất {pos['earliest_ar_id']} dự kiến thu {_iso_to_vn(pos['earliest_ar_day'])})"
            finding = f'Hồ sơ đang có **{rm_faq.vnd(overdue_ar)}** công nợ phải thu quá hạn chưa thu hồi{extra}.'
        else:
            finding = f'Lịch sử thanh toán cho thấy khoản phải thu có xu hướng về chậm trung bình **{delay_days} ngày**.'
        signals.append({
            'id': 'ar_delay_risk',
            'priority': 5,
            'label': 'Khoản phải thu có nguy cơ về chậm',
            'finding': finding,
            'question': 'Khả năng thanh toán của đối tác hiện ra sao — họ đã cam kết ngày trả cụ thể chưa hay có nguy cơ chậm kéo dài?',
            'pending': 'xac_minh_doi_tac',
            'chips': ['Đối tác đã cam kết trả đúng hạn', 'Có nguy cơ chậm thêm 15-30 ngày', 'Đang đàm phán thu sớm'],
        })

    # 6. Dòng tiền sắp xuống dưới mức an toàn
    deadline = str(fin.get('ngay_chi_trong_yeu') or '').strip()
    as_of = str(fin.get('ngay_danh_gia') or '').strip()
    days_left = None
    if deadline and as_of:
        try:
            days_left = (date.fromisoformat(deadline) - date.fromisoformat(as_of)).days
        except ValueError:
            days_left = None
    soon_low = first_low is not None and int(first_low) <= 4
    soon_deadline = days_left is not None and days_left <= 14
    known_need_date = vmap.get('ngay_can_von') or deadline
    if need > 0 and (soon_low or soon_deadline) and not _has_tag(note, 'xac_nhan_thoi_diem') and not vmap.get('ngay_can_von'):
        finding = f'Dòng tiền dự báo sẽ xuống dưới mức an toàn từ **tuần {first_low}**.' if first_low else 'Hạn chi trọng yếu đang đến gần.'
        if known_need_date:
            question = f'Hệ thống đang ghi nhận mốc cần vốn là **{_iso_to_vn(known_need_date)}** — thời điểm này có còn chính xác với kế hoạch thực tế không?'
            pending_key = 'xac_nhan_thoi_diem'
            chips = ['Đúng ngày hệ thống ghi nhận', 'Cần giải ngân sớm hơn']
        else:
            question = 'Doanh nghiệp cần có vốn muộn nhất vào ngày nào để kịp thanh toán?'
            pending_key = 'ngay'
            chips = []
        signals.append({
            'id': 'cashflow_below_safety_soon',
            'priority': 6,
            'label': 'Dòng tiền sắp xuống dưới mức an toàn',
            'finding': finding,
            'question': question,
            'pending': pending_key,
            'chips': chips,
        })

    # 7. Hồ sơ thiếu chứng từ
    missing_docs = _missing_docs_list(snapshot)
    if missing_docs and not _has_tag(note, 'bo_sung_chung_tu'):
        preview = ', '.join(missing_docs[:4]) + ('...' if len(missing_docs) > 4 else '')
        signals.append({
            'id': 'missing_documents',
            'priority': 7,
            'label': 'Hồ sơ thiếu chứng từ',
            'finding': f'Hồ sơ hiện còn thiếu hoặc cần xác minh {len(missing_docs)} chứng từ: **{preview}**.',
            'question': 'Bạn có thể bổ sung các chứng từ này ở mục **Hồ sơ** trên ứng dụng trước khi gửi RM, hay cần hướng dẫn cách chuẩn bị?',
            'pending': 'bo_sung_chung_tu',
            'chips': ['Sẽ bổ sung đủ chứng từ trên app', 'Hướng dẫn cách chuẩn bị chứng từ', 'Chưa có sẵn một số chứng từ'],
            'missing_docs': missing_docs,
        })

    signals.sort(key=lambda s: s['priority'])
    return signals


def opening_highlights(
    snapshot: dict[str, Any] | None,
    views: dict[str, str] | list[dict[str, Any]] | None = None,
    limit: int = 3,
) -> tuple[str, list[dict[str, Any]]]:
    """Tóm tắt ngắn các phát hiện ưu tiên cao nhất để đưa vào lời mở đầu của SME Agent."""
    signals = detect_signals(snapshot, views)
    if not signals:
        return '', []
    lines = ['**Lưu ý từ phân tích hồ sơ:**']
    for sig in signals[:limit]:
        lines.append(f"- {sig['finding']}")
    return '\n'.join(lines), signals


def next_proactive_prompt(
    snapshot: dict[str, Any] | None,
    views: dict[str, str] | list[dict[str, Any]] | None = None,
    exclude_ids: set[str] | None = None,
) -> dict[str, Any] | None:
    """Chọn 1 tín hiệu ưu tiên cao nhất chưa được làm rõ để Agent chủ động hỏi."""
    signals = detect_signals(snapshot, views)
    if exclude_ids:
        signals = [s for s in signals if s['id'] not in exclude_ids]
    if not signals:
        return None
    top = signals[0]
    return {
        'signal': top,
        'tra_loi': f"{top['finding']}\n{top['question']}",
        'pending': top['pending'],
        'goi_y': top['chips'],
        'tin_hieu_chu_dong': signals,
    }


def doc_guidance_text(snapshot: dict[str, Any] | None) -> str:
    """Hướng dẫn bổ sung đúng các chứng từ còn thiếu (không hỏi lại giấy tờ đã có)."""
    if not snapshot:
        return 'Hồ sơ chưa đủ dữ liệu để kiểm tra danh mục chứng từ.'
    missing = _missing_docs_list(snapshot)
    if not missing:
        return 'Hiện hệ thống chưa ghi nhận chứng từ nào bị thiếu.'
    lines = ['Bạn vui lòng vào mục **Hồ sơ** trên ứng dụng để cập nhật/đối chiếu các chứng từ sau trước khi gửi RM:']
    for doc in missing[:8]:
        lines.append(f'- **{doc}**')
    if len(missing) > 8:
        lines.append(f'- ... và {len(missing) - 8} chứng từ khác theo danh mục.')
    lines.append('Sau khi bổ sung, bạn bấm phân tích lại để hệ thống cập nhật mức độ hoàn thiện hồ sơ.')
    return '\n'.join(lines)
