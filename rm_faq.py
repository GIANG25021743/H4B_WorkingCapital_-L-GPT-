"""Đáp án soạn sẵn cho các câu hỏi RM hay gặp.

Lời văn cố định, số liệu luôn lấy từ bản chụp phương án (snapshot) do engine tính. Không gọi AI.
Mỗi mục: id, câu gợi ý (hiện trên giao diện), mẫu nhận diện câu hỏi, mô-đun skill liên quan, hàm trả lời.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

SKILL_DIR = Path(__file__).resolve().parent / 'analysis_skill'

TIER_TEXT = {
    'A_phu_tu_70': 'nhóm A (phủ từ 70% nhu cầu vốn)',
    'B_phu_45_den_70': 'nhóm B (phủ từ 45% đến dưới 70%)',
    'C_phu_duoi_45': 'nhóm C (phủ dưới 45%)',
}
VERDICT_TEXT = {
    'co_phuong_an_an_toan': 'Có phương án an toàn',
    'chua_co_phuong_an_an_toan': 'Chưa có phương án an toàn (các gói đều còn vướng cờ chặn)',
    'khong_can_von': 'Doanh nghiệp không cần vay vốn',
    'khong_nen_vay_thieu_hut_co_cau': 'Không nên vay: doanh nghiệp thiếu hụt cơ cấu (lỗ vận hành)',
}
BLOCKER_TEXT = {
    'BASELINE_REJECTED': 'chưa đạt ngưỡng cơ bản (số tiền dưới 50 triệu, dùng vốn quá lâu hoặc chưa rõ ngày trả nợ)',
    'LATE_DISBURSEMENT_OR_BRIDGE_UNVERIFIED': 'giải ngân trễ hơn ngày cần chi và chưa có cách bù khoảng chậm',
    'TENOR_EXCEEDED': 'thời gian dùng vốn vượt 1,5 lần kỳ hạn tối đa của sản phẩm',
    'FUNDING_GAP_UNVERIFIED': 'số tiền tài trợ nhỏ hơn nhu cầu vốn, chưa có nguồn bù phần thiếu',
    'STRUCTURAL_DEFICIT': 'doanh nghiệp lỗ vận hành, không dùng vay ngắn hạn để bù lỗ',
    'NAMED_SOURCE_MISSING': 'chưa có khoản thu cụ thể nào để trả nợ',
    'NAMED_SOURCE_INSUFFICIENT': 'các khoản thu cụ thể chưa đủ trả gốc, lãi và phí',
    'POST_FINANCING_NEGATIVE': 'sau khi vay và trả nợ vẫn có tuần số dư âm',
    'POST_FINANCING_BELOW_BUFFER': 'sau khi vay có tuần số dư tụt dưới mức an toàn',
    'SCHEDULE_OUTSIDE_HORIZON': 'ngày trả nợ nằm ngoài cửa sổ dự báo 26 tuần',
    'REPAYMENT_DATE_MISSING': 'thiếu ngày trả nợ tham chiếu',
}
GLOSSARY = {
    'mức phủ': 'Mức phủ (coverage) là tỷ lệ nhu cầu vốn mà gói vay đáp ứng được = số tiền tài trợ / nhu cầu vốn. '
               'Ví dụ cần 1 tỷ, gói cho vay 700 triệu thì mức phủ là 70%.',
    'đáy dòng tiền': 'Đáy dòng tiền là số dư tiền mặt thấp nhất của doanh nghiệp trong 26 tuần tới, kèm tuần xảy ra. '
                     'Đáy càng thấp hơn mức an toàn thì doanh nghiệp càng cần vốn bổ sung.',
    'mức an toàn': 'Mức an toàn là số tiền mặt tối thiểu doanh nghiệp nên giữ = lớn hơn của (14/30 chi phí vận hành tháng) '
                   'và 30 triệu đồng. Dưới mức này, doanh nghiệp có nguy cơ không đủ trả chi phí hằng ngày.',
    'nhu cầu vốn': 'Nhu cầu vốn = mức an toàn trừ đáy dòng tiền (làm tròn lên triệu đồng). Bằng 0 nghĩa là không cần vay.',
    'stress test': 'Stress test thử hai kịch bản xấu: (1) thu giảm 5% và chi tăng 5%; (2) khoản thu dùng để trả nợ về trễ 14 ngày. '
                   'Nếu dòng tiền vẫn không âm, khoản vay chịu được cú sốc nhỏ.',
    'thiếu hụt cơ cấu': 'Thiếu hụt cơ cấu là khi biên lợi nhuận gộp thấp hơn tỷ lệ chi phí vận hành trên doanh thu. '
                        'Doanh nghiệp lỗ ngay trong vận hành, vay vốn lưu động chỉ che lỗ nên hệ thống không khuyến nghị vay.',
    'scf': 'SCF (tài trợ chuỗi cung ứng) là chương trình tài trợ dựa trên đơn hàng hoặc hóa đơn với người mua lớn. '
           'Sản phẩm SCF chỉ áp dụng khi người mua lớn đã mở chương trình này.',
    'nguồn trả nợ': 'Nguồn trả nợ là khoản thu cụ thể (hóa đơn phải thu, đơn hàng, chứng từ xuất, vụ mùa) dự kiến về trước hoặc đúng ngày trả nợ. '
                    'Nguồn chính nên là dòng tiền hoạt động, tài sản bảo đảm chỉ là nguồn dự phòng.',
}


def vnd(n: Any) -> str:
    try:
        return f'{int(n):,}'.replace(',', '.') + ' đ'
    except (TypeError, ValueError):
        return '—'


def pct(x: Any) -> str:
    try:
        return f'{float(x) * 100:.0f}%'
    except (TypeError, ValueError):
        return '—'


def _rules() -> dict[str, tuple[str, str]]:
    """Đọc bảng R01–R10 từ error-codes.md để không lặp nội dung."""
    text = (SKILL_DIR / 'references' / 'error-codes.md').read_text(encoding='utf-8')
    out: dict[str, tuple[str, str]] = {}
    for m in re.finditer(r'^\|\s*`(R\d\d)`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$', text, re.M):
        out[m.group(1)] = (m.group(2).strip(), m.group(3).replace('`', '').strip())
    return out


def _split(v: Any) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()]
    return [s.strip() for s in re.split(r'[|;]', str(v or '')) if s.strip()]


def _blockers_text(raw: Any) -> str:
    items = _split(raw)
    return '; '.join(BLOCKER_TEXT.get(b, b) for b in items) if items else 'không bị chặn'


def _docs_text(d: dict[str, Any]) -> str:
    """Số giấy tờ pháp lý/tài chính còn thiếu, tách riêng khỏi % dữ liệu hồ sơ."""
    names = _split(d.get('ho_so_chung_con_thieu'))
    gt = (d.get('profile_audit') or {}).get('giay_to') or {}
    thieu, co_san = gt.get('thieu'), gt.get('co_san')
    if thieu is None:
        thieu = len(names)
    total = thieu + co_san if isinstance(thieu, int) and isinstance(co_san, int) else None
    if not thieu:
        return 'Giấy tờ pháp lý và tài chính: không thiếu giấy tờ nào' + (f' ({co_san}/{total} đã có)' if total else '') + '.'
    frac = f'{thieu}/{total}' if total else str(thieu)
    return f'Giấy tờ pháp lý và tài chính: còn thiếu {frac}' + (f' ({"; ".join(names)})' if names else '') + '.'


def _data_and_docs(d: dict[str, Any]) -> str:
    audit = d.get('profile_audit') or {}
    return (
        f"Dữ liệu hồ sơ đã nhập đạt {audit.get('completeness_pct', '—')}% (điểm đầy đủ các phần dữ liệu, không thay cho việc đủ giấy tờ). "
        + _docs_text(d)
    )


def _rows(d: dict[str, Any]) -> list[dict[str, Any]]:
    return d.get('ranking') or []


def _verdict(d: dict[str, Any]) -> str:
    return VERDICT_TEXT.get(d.get('ket_luan_an_toan'), str(d.get('ket_luan_an_toan')))


Result = dict[str, Any]


def _res(text: str, verify: list[str] | None = None, note: str = '') -> Result:
    out: Result = {'tra_loi': text}
    if verify:
        out['can_xac_minh'] = verify
    if note:
        out['ban_nhap_ghi_chu'] = note
    return out


# ---------------------------------------------------------------- các hàm trả lời

def tong_quan(d: dict[str, Any], q: str) -> Result:
    cf = d.get('cashflow') or {}
    rows = _rows(d)
    lines = [f'**Kết luận của hệ thống:** {_verdict(d)}.']
    lines.append(
        f"- Nhu cầu vốn: {vnd(d.get('nhu_cau_von_vnd'))}. Mức an toàn: {vnd(d.get('muc_an_toan_vnd'))}. "
        f"Đáy dòng tiền: {vnd(cf.get('so_du_thap_nhat_vnd'))} vào tuần {cf.get('tuan_so_du_thap_nhat', '—')}."
    )
    if rows:
        top = rows[0]
        lines.append(
            f"- Gói xếp hạng 1: {top['ma_san_pham']} ({top['nha_cung_cap']}), tài trợ {vnd(top['so_tien_tai_tro_vnd'])}, "
            f"phủ {pct(top['ty_le_dap_ung'])} nhu cầu, chi phí ước tính {vnd(top['chi_phi_uoc_tinh_vnd'])}."
        )
        lines.append(f"- Có {len(rows)} phương án được đưa vào danh sách gửi duyệt (trên tổng {d.get('so_goi_xep_hang', len(rows))} gói hợp lệ).")
    for w in d.get('canh_bao_he_thong') or []:
        lines.append(f'- Lưu ý: {w}')
    return _res('\n'.join(lines), ['Đối chiếu chứng từ thực tế trước khi quyết định.'])


def vi_sao_hang_1(d: dict[str, Any], q: str) -> Result:
    rows = _rows(d)
    if not rows:
        return _res(f'Hồ sơ này không có gói nào để xếp hạng. Kết luận: {_verdict(d)}.')
    a = rows[0]
    if len(rows) == 1:
        return _res(
            f"**Chỉ có 1 gói trong danh sách:** {a['ma_san_pham']}, {TIER_TEXT.get(a['nhom_phu'], a['nhom_phu'])}, "
            f"điểm {a['diem']}, tài trợ {vnd(a['so_tien_tai_tro_vnd'])}."
        )
    b = rows[1]
    lines = [f"**{a['ma_san_pham']} xếp trên {b['ma_san_pham']}** vì:"]
    if a['nhom_phu'] != b['nhom_phu']:
        lines.append(
            f"- Khác nhóm mức phủ: {a['ma_san_pham']} thuộc {TIER_TEXT.get(a['nhom_phu'])}, "
            f"{b['ma_san_pham']} thuộc {TIER_TEXT.get(b['nhom_phu'])}. Hệ thống luôn xếp nhóm phủ cao hơn lên trước, kể cả khi điểm thấp hơn."
        )
    else:
        lines.append(f"- Cùng {TIER_TEXT.get(a['nhom_phu'])}, nên so điểm: {a['diem']} so với {b['diem']}.")
    lines.append(f"- Số tiền tài trợ: {vnd(a['so_tien_tai_tro_vnd'])} so với {vnd(b['so_tien_tai_tro_vnd'])}.")
    lines.append(f"- Chi phí ước tính: {vnd(a['chi_phi_uoc_tinh_vnd'])} so với {vnd(b['chi_phi_uoc_tinh_vnd'])}.")
    lines.append(f"- Kịp tiến độ giải ngân: {'có' if a['kip_tien_do'] else 'không'} so với {'có' if b['kip_tien_do'] else 'không'}.")
    if a.get('safety_blockers'):
        lines.append(f"- Lưu ý: {a['ma_san_pham']} vẫn còn vướng: {_blockers_text(a['safety_blockers'])}.")
    return _res('\n'.join(lines), ['Xác minh chứng từ riêng của gói đứng đầu trước khi duyệt.'])


def giai_thich_diem(d: dict[str, Any], q: str) -> Result:
    rows = _rows(d)
    ra = d.get('risk_appetite') or {}
    w_pp = ra.get('weights_pp') or {}
    text = (
        '**Điểm (0 đến 100) gồm 4 phần (mức gốc Cân bằng Δ = 0):**\n'
        '- Mức phủ nhu cầu vốn: 34% (khẩn cấp: 30%)\n'
        '- Điểm chi phí (chi phí càng thấp so với số tiền vay càng cao): 36% (khẩn cấp: 16%)\n'
        '- Kịp tiến độ (giải ngân kịp ngày cần chi): 16% (khẩn cấp: 40%)\n'
        '- Kỳ hạn phù hợp: 14%\n'
        'Doanh nghiệp có thể điều chỉnh khẩu vị rủi ro Δ ∈ [−12, +12] để dịch chuyển trọng số giữa Chi phí và Kịp tiến độ '
        '(giữ sàn tối thiểu 8% mỗi tiêu chí, riêng Kịp tiến độ khi khẩn cấp giữ sàn 28%).\n'
        'Dùng vốn lâu hơn 1,25 lần kỳ hạn thì bị trừ 25 điểm, vượt 1,5 lần thì loại.\n'
        'Lưu ý: thứ hạng xét nhóm mức phủ trước, điểm chỉ so trong cùng nhóm.'
    )
    if w_pp:
        mode_txt = 'khẩn cấp' if ra.get('urgent') else 'bình thường'
        d_raw = int(ra.get('delta_risk', 0))
        d_eff = int(ra.get('delta_risk_effective', d_raw))
        text += (
            f"\n\n**Bộ trọng số đang áp dụng trên hồ sơ này** (chế độ {mode_txt}, Δ = {d_raw:+d}, hiệu lực {d_eff:+d}): "
            f"Mức phủ **{w_pp.get('dap_ung')}%** · Chi phí **{w_pp.get('chi_phi')}%** · "
            f"Kịp tiến độ **{w_pp.get('kip_tien_do')}%** · Kỳ hạn **{w_pp.get('ky_han')}%**."
        )
    if rows:
        text += '\n\n**Điểm các gói trong danh sách:** ' + '; '.join(f"{r['ma_san_pham']}: {r['diem']}" for r in rows) + '.'
    return _res(text)


def vi_sao_bi_loai(d: dict[str, Any], q: str) -> Result:
    rules = _rules()
    codes = [c.upper() for c in re.findall(r'p-[a-z0-9\-]+', q, re.I)]
    rejected = d.get('rejected_eligibility') or []
    if not codes:
        if not rejected:
            return _res('Không có gói nào bị loại theo điều kiện R01 đến R10 trong phạm vi tư vấn của hồ sơ này.')
        lines = ['**Các gói bị loại theo điều kiện sản phẩm:**']
        for r in rejected[:12]:
            first = r.get('rule_dau_tien') or ''
            lines.append(f"- {r['ma_san_pham']}: {first} ({rules.get(first, ('', ''))[0]})")
        if len(rejected) > 12:
            lines.append(f'- ... và {len(rejected) - 12} gói khác.')
        lines.append('Hỏi riêng một gói (ví dụ "Vì sao gói P-... bị loại?") để xem đủ lý do.')
        return _res('\n'.join(lines))
    lines: list[str] = []
    for code in codes:
        hit = next((r for r in rejected if r['ma_san_pham'].upper() == code), None)
        in_rank = next((r for r in _rows(d) + (d.get('ranking_con_lai') or []) if r['ma_san_pham'].upper() == code), None)
        base = next((r for r in d.get('rejected_baseline') or [] if r['ma_san_pham'].upper() == code), None)
        if hit:
            lines.append(f"**{code} bị loại vì không đạt điều kiện sản phẩm:**")
            for rc in _split(hit.get('tat_ca_rule')) or [hit.get('rule_dau_tien', '')]:
                if rc:
                    nhom, ynghia = rules.get(rc, ('', ''))
                    lines.append(f'- {rc} ({nhom}): {ynghia}')
            if hit.get('tat_ca_ly_do'):
                lines.append(f"- Chi tiết hồ sơ: {hit['tat_ca_ly_do']}")
        elif base:
            lines.append(f"**{code} đạt điều kiện sản phẩm nhưng bị loại ở bước đánh giá cơ bản:** {base.get('ly_do_loai_danh_gia', '')}")
        elif in_rank:
            lines.append(f"**{code} không bị loại.** Gói đang xếp hạng {in_rank['hang']} (điểm {in_rank['diem']}).")
        else:
            lines.append(f'**{code}**: không tìm thấy trong dữ liệu của hồ sơ này (có thể ngoài phạm vi tư vấn).')
    return _res('\n'.join(lines), ['Hỏi doanh nghiệp bổ sung giấy tờ hoặc tài sản nếu có thể khắc phục điều kiện không đạt.'])


def giai_thich_ma(d: dict[str, Any], q: str) -> Result:
    rules = _rules()
    asked = [c.upper() for c in re.findall(r'\bR\d\d\b', q, re.I)]
    asked = [c for c in asked if c in rules] or list(rules)
    lines = ['**Giải thích mã điều kiện sản phẩm:**']
    for c in asked:
        nhom, ynghia = rules[c]
        lines.append(f'- {c} ({nhom}): {ynghia}')
    return _res('\n'.join(lines))


def nhu_cau_von(d: dict[str, Any], q: str) -> Result:
    cf = d.get('cashflow') or {}
    need = d.get('nhu_cau_von_vnd')
    if not need:
        return _res(
            f"**Doanh nghiệp không cần vay thêm.** Đáy dòng tiền {vnd(cf.get('so_du_thap_nhat_vnd'))} (tuần {cf.get('tuan_so_du_thap_nhat', '—')}) "
            f"không thấp hơn mức an toàn {vnd(d.get('muc_an_toan_vnd'))}."
        )
    text = (
        f"**Nhu cầu vốn: {vnd(need)}.**\n"
        f"- Mức an toàn cần giữ: {vnd(d.get('muc_an_toan_vnd'))}.\n"
        f"- Đáy dòng tiền: {vnd(cf.get('so_du_thap_nhat_vnd'))} vào tuần {cf.get('tuan_so_du_thap_nhat', '—')}.\n"
        'Cách tính: nhu cầu = mức an toàn trừ đáy dòng tiền, làm tròn lên triệu đồng.'
    )
    if d.get('thieu_hut_co_cau'):
        text += '\n- Cảnh báo: doanh nghiệp đang thiếu hụt cơ cấu (lỗ vận hành), vay vốn lưu động không giải quyết gốc vấn đề.'
    return _res(text, ['Đối chiếu dự báo thu chi 26 tuần với sao kê và hợp đồng thực tế.'])


def day_dong_tien(d: dict[str, Any], q: str) -> Result:
    cf = d.get('cashflow') or {}
    return _res(
        GLOSSARY['đáy dòng tiền']
        + f"\n\n**Hồ sơ này:** đáy là {vnd(cf.get('so_du_thap_nhat_vnd'))} vào tuần {cf.get('tuan_so_du_thap_nhat', '—')}, "
        f"mức an toàn là {vnd(d.get('muc_an_toan_vnd'))}."
    )


def nguon_tra_no(d: dict[str, Any], q: str) -> Result:
    items = _split(d.get('nguon_tra_no_engine'))
    lines = [GLOSSARY['nguồn trả nợ'], '']
    if items:
        lines.append('**Nguồn trả nợ engine xác định cho phương án chính:**')
        for it in items:
            m = re.match(r'(.+?)@(\d{4}-\d{2}-\d{2}):(\d+)$', it)
            if m:
                lines.append(f'- {m.group(1)}: dự kiến thu ngày {m.group(2)}, giá trị {vnd(m.group(3))}')
            else:
                lines.append(f'- {it}')
    else:
        lines.append('**Chưa có nguồn trả nợ cụ thể nào được xác định** cho phương án chính (có thể do chưa có phương án an toàn).')
    for r in _rows(d):
        lines.append(
            f"- {r['ma_san_pham']}: ngày trả nợ tham chiếu {r.get('ngay_tra_no_tham_chieu') or '—'}; vướng: {_blockers_text(r.get('safety_blockers'))}."
        )
    return _res('\n'.join(lines), ['Xác minh hóa đơn, hợp đồng hoặc đơn hàng là nguồn trả nợ có thật và đúng hạn.'])


def stress_test(d: dict[str, Any], q: str) -> Result:
    rows = _rows(d)
    lines = [GLOSSARY['stress test'], '']
    if not rows:
        lines.append('Hồ sơ không có gói nào để chạy stress test.')
    for r in rows:
        flag = 'CÓ rủi ro thiếu hụt' if r.get('stress_risk') else 'chịu được cả hai kịch bản'
        delay_status = r.get('delay_simulation_status')
        if delay_status == 'INSUFFICIENT_DATA':
            delay_txt = r.get('delay_simulation_note') or 'Không đủ dữ liệu lịch sử trả chậm thực tế của khách hàng để mô phỏng thu chậm.'
        else:
            avg_txt = f" ({r.get('delay_avg_days')})" if r.get('delay_avg_days') else ''
            delay_min = r.get('stress_delay_min_vnd', r.get('stress_delay14_min_vnd'))
            delay_txt = f"khi khoản thu trễ theo lịch sử trả chậm trung bình{avg_txt}: {vnd(delay_min)}."
        lines.append(
            f"- {r['ma_san_pham']}: {flag}. Số dư thấp nhất khi thu giảm 5% và chi tăng 5%: {vnd(r.get('stress_5pct_min_vnd'))}; "
            f"{delay_txt}"
        )
    return _res('\n'.join(lines), ['Nếu có rủi ro, cân nhắc yêu cầu doanh nghiệp bổ sung nguồn thu hoặc giảm số tiền vay.'])


def chi_phi_vay(d: dict[str, Any], q: str) -> Result:
    rows = _rows(d)
    lines = ['**Cách tính chi phí vay:** số tiền × (lãi suất năm × số ngày dùng vốn / 365 + phí khoản vay).', '']
    for r in rows:
        try:
            rate = f"{float(r['lai_suat_nam']) * 100:.2f}%/năm"
        except (TypeError, ValueError):
            rate = '—'
        lines.append(
            f"- {r['ma_san_pham']}: lãi suất {rate}, dùng vốn {r.get('so_ngay_su_dung_von', '—')} ngày, "
            f"tài trợ {vnd(r['so_tien_tai_tro_vnd'])}, chi phí ước tính {vnd(r['chi_phi_uoc_tinh_vnd'])}."
        )
    lines.append('Lãi suất là số minh họa trong danh mục sản phẩm, không phải báo giá.')
    return _res('\n'.join(lines))


def cic_tin_dung(d: dict[str, Any], q: str) -> Result:
    c = d.get('ho_so_tin_dung') or {}
    group = c.get('nhom_no_cic')
    over = c.get('no_qua_han')
    lines = ['**Tình trạng tín dụng (dữ liệu CIC tra cứu sau khi doanh nghiệp ủy quyền):**']
    lines.append(f"- Nhóm nợ CIC: {group if group not in (None, '') else 'chưa có'} (nhóm 1 tốt nhất, nhóm 5 xấu nhất).")
    lines.append(f"- Nợ quá hạn: {'CÓ' if str(over) == '1' else 'không' if over not in (None, '') else 'chưa có'}.")
    lines.append(f"- Dư nợ hiện hữu: {vnd(c.get('du_no_hien_huu_vnd'))}; hạn mức còn trống: {vnd(c.get('han_muc_chua_dung_vnd'))}.")
    lines.append(f"- Tài sản bảo đảm: {c.get('loai_tsbd') or '—'}, giá trị {vnd(c.get('gia_tri_tsbd_vnd'))}.")
    if str(over) == '1':
        lines.append('- Có nợ quá hạn thì nhiều sản phẩm không nhận hồ sơ mới (quy tắc R02).')
    return _res('\n'.join(lines), ['Tra cứu lại CIC chính thức khi thẩm định chính thức.'])


def ho_so_thieu(d: dict[str, Any], q: str) -> Result:
    audit = d.get('profile_audit') or {}
    lines = [f"**{_data_and_docs(d)}**"]
    missing = audit.get('missing_critical_items') or []
    weak = audit.get('weakness_and_warning_items') or []
    if missing:
        lines.append('Thiếu bắt buộc:')
        lines += [f"- {m.get('label')}: {m.get('impact')}" for m in missing]
    if weak:
        lines.append('Điểm cần củng cố:')
        lines += [f"- {w.get('message')}" for w in weak]
    docs = sorted({x for r in _rows(d) for x in _split(r.get('product_docs_to_verify'))})
    if docs:
        lines.append('Chứng từ sản phẩm RM cần xác minh: ' + '; '.join(docs) + '.')
    if len(lines) == 1:
        lines.append('Không có mục thiếu hay điểm yếu nào được hệ thống ghi nhận.')
    return _res('\n'.join(lines))


def nen_duyet(d: dict[str, Any], q: str) -> Result:
    rows = _rows(d)
    pros: list[str] = []
    cons: list[str] = []
    top = rows[0] if rows else None
    docs_missing = bool(_split(d.get('ho_so_chung_con_thieu')))
    headline = ''
    if d.get('ket_luan_an_toan') == 'co_phuong_an_an_toan' and top:
        conds = []
        if top.get('stress_risk'):
            conds.append('stress test cho thấy nguy cơ thiếu hụt dòng tiền, cần phương án giảm thiểu')
        if docs_missing:
            conds.append('còn thiếu giấy tờ pháp lý và tài chính')
        if conds:
            headline = f"**Gói #{top.get('hang', 1)} {top['ma_san_pham']}: đạt có điều kiện.** Không vướng cờ chặn an toàn, nhưng " + '; '.join(conds) + '.'
        else:
            headline = f"**Gói #{top.get('hang', 1)} {top['ma_san_pham']}: đạt.** Không vướng cờ chặn an toàn."
        pros.append('Không vướng cờ chặn an toàn.')
    elif d.get('ket_luan_an_toan') == 'co_phuong_an_an_toan':
        pros.append('Hệ thống xác định có phương án an toàn.')
    else:
        cons.append(f'Kết luận hệ thống: {_verdict(d)}.')
    if top:
        if top['nhom_phu'] == 'A_phu_tu_70':
            pros.append(f"Gói {top['ma_san_pham']} phủ {pct(top['ty_le_dap_ung'])} nhu cầu vốn ({vnd(top['so_tien_tai_tro_vnd'])}).")
        else:
            cons.append(f"Gói tốt nhất chỉ phủ {pct(top['ty_le_dap_ung'])} nhu cầu, phần thiếu {vnd(top.get('thieu_von_vnd'))} cần nguồn khác.")
        if top.get('safety_blockers'):
            cons.append(f"Gói {top['ma_san_pham']} còn vướng: {_blockers_text(top['safety_blockers'])}.")
        if top.get('stress_risk'):
            cons.append('Stress test cho thấy nguy cơ thiếu hụt dòng tiền.')
        else:
            pros.append('Gói đứng đầu chịu được các kịch bản stress test.')
    if d.get('thieu_hut_co_cau'):
        cons.append('Doanh nghiệp thiếu hụt cơ cấu (lỗ vận hành).')
    c = d.get('ho_so_tin_dung') or {}
    if str(c.get('no_qua_han')) == '1':
        cons.append('Doanh nghiệp đang có nợ quá hạn.')
    elif c.get('nhom_no_cic') in (1, 2, '1', '2'):
        pros.append(f"CIC nhóm {c.get('nhom_no_cic')}, không nợ quá hạn.")
    audit = d.get('profile_audit') or {}
    if audit.get('missing_critical_items') or audit.get('weakness_and_warning_items') or docs_missing:
        cons.append(_data_and_docs(d))
    lines = ([headline] if headline else []) + ['**Điểm ủng hộ:**'] + ([f'- {p}' for p in pros] or ['- (chưa có)'])
    lines += ['**Điểm cần cân nhắc:**'] + ([f'- {c}' for c in cons] or ['- (chưa có)'])
    lines.append('**Quyết định thuộc về RM.** Có thể duyệt (kèm dặn chứng từ), yêu cầu bổ sung hồ sơ, hoặc từ chối kèm lý do.')
    return _res('\n'.join(lines), ['Đối chiếu chứng từ gốc và nguồn trả nợ trước khi duyệt.'])


def soan_ghi_chu(d: dict[str, Any], q: str) -> Result:
    audit = d.get('profile_audit') or {}
    missing = [m.get('label') for m in audit.get('missing_critical_items') or [] if m.get('label')]
    docs = sorted({x for r in _rows(d) for x in _split(r.get('product_docs_to_verify'))})
    if re.search(r'từ chối|không duyệt', q, re.I):
        note = (
            'Kính gửi Quý doanh nghiệp,\n'
            'Sau khi xem xét hồ sơ, chúng tôi chưa thể tiếp tục với phương án vay vốn lưu động lần này. '
            f"Lý do chính: {_verdict(d) if d.get('ket_luan_an_toan') != 'co_phuong_an_an_toan' else '[nêu lý do]'}. "
            'Quý doanh nghiệp có thể cải thiện các điểm trên và gửi lại hồ sơ. Chúng tôi sẵn sàng hỗ trợ trao đổi thêm.'
        )
    elif missing or re.search(r'bổ sung|thiếu', q, re.I):
        note = (
            'Kính gửi Quý doanh nghiệp,\n'
            'Để tiếp tục xem xét phương án vay vốn lưu động, đề nghị Quý doanh nghiệp bổ sung: '
            + ('; '.join(missing) if missing else '[nêu giấy tờ cần bổ sung]')
            + '.\nSau khi cập nhật hồ sơ, vui lòng bấm Phân tích để gửi lại. Thông tin này chưa phải cam kết cho vay.'
        )
    else:
        note = (
            'Kính gửi Quý doanh nghiệp,\n'
            'Chuyên viên đã xem xét hồ sơ và gửi Quý doanh nghiệp các phương án vốn lưu động phù hợp. '
            + ('Khi làm việc trực tiếp, vui lòng chuẩn bị bản gốc các chứng từ: ' + '; '.join(docs) + '. ' if docs else
               'Khi làm việc trực tiếp, vui lòng chuẩn bị bản gốc các chứng từ đã kê khai. ')
            + 'Các phương án này chưa phải cam kết cho vay, kết quả cuối cùng phụ thuộc thẩm định chính thức.'
        )
    return _res(
        '**Bản nháp ghi chú gửi doanh nghiệp** (bạn có thể chỉnh sửa trước khi gửi):\n\n' + note,
        note=note,
    )


def thuat_ngu(d: dict[str, Any], q: str) -> Result:
    low = q.lower()
    hits = [(k, v) for k, v in GLOSSARY.items() if k in low or (k == 'mức phủ' and 'coverage' in low)]
    if not hits:
        hits = list(GLOSSARY.items())
    return _res('\n\n'.join(f'**{k.capitalize()}:** {v}' for k, v in hits))


# ---------------------------------------------------------------- danh mục (thứ tự = độ ưu tiên khi nhiều mẫu cùng khớp)

class Faq:
    def __init__(self, id: str, goi_y: str, pattern: str, module: str, fn: Callable[[dict[str, Any], str], Result]):
        self.id, self.goi_y, self.module, self.fn = id, goi_y, module, fn
        self.regex = re.compile(pattern, re.I)


FAQS: list[Faq] = [
    Faq('giai_thich_ma', 'Mã R05 nghĩa là gì?', r'\bR(0[1-9]|10)\b', 'rm-eligibility', giai_thich_ma),
    Faq('vi_sao_bi_loai', 'Vì sao các gói bị loại?', r'bị loại|không đạt|loại khỏi|không vào top|rejected', 'rm-eligibility', vi_sao_bi_loai),
    Faq('soan_ghi_chu', 'Soạn giúp ghi chú gửi doanh nghiệp', r'soạn|viết.*(ghi chú|lý do)|ghi chú.*(gửi|doanh nghiệp)|lý do từ chối', 'rm-decision', soan_ghi_chu),
    Faq('nen_duyet', 'Hồ sơ này có nên duyệt không?', r'(nên|có thể|có|được) (duyệt|từ chối)|duyệt (được )?không|đánh giá (chung|tổng)|rủi ro (chính|lớn)|điểm (mạnh|yếu)', 'rm-decision', nen_duyet),
    Faq('stress_test', 'Stress test cho thấy điều gì?', r'stress|sức chịu đựng|kịch bản (xấu|thu giảm)|trễ 14', 'rm-cashflow', stress_test),
    Faq('nguon_tra_no', 'Nguồn trả nợ là gì?', r'nguồn trả nợ|trả nợ (bằng|từ)|nguồn thu.*trả', 'rm-cashflow', nguon_tra_no),
    Faq('chi_phi_vay', 'Chi phí vay được tính thế nào?', r'chi phí vay|lãi suất|chi phí.*(tính|bao nhiêu|thế nào)', 'rm-cashflow', chi_phi_vay),
    Faq('day_dong_tien', 'Đáy dòng tiền là gì?', r'đáy dòng tiền|tuần nào.*(thấp|âm)', 'rm-cashflow', day_dong_tien),
    Faq('nhu_cau_von', 'Doanh nghiệp thiếu vốn bao nhiêu?', r'nhu cầu vốn|thiếu (vốn|bao nhiêu)|cần vay bao nhiêu|vay bao nhiêu', 'rm-cashflow', nhu_cau_von),
    Faq('cic_tin_dung', 'Tình trạng CIC và tài sản bảo đảm?', r'\bcic\b|nợ quá hạn|nhóm nợ|dư nợ|tài sản bảo đảm|tsbđ', 'rm-profile', cic_tin_dung),
    Faq('ho_so_thieu', 'Cần xác minh giấy tờ gì trước khi duyệt?', r'(hồ sơ|giấy tờ|chứng từ).*(thiếu|cần|xác minh|kiểm tra)|cần xác minh|checklist', 'rm-profile', ho_so_thieu),
    Faq('giai_thich_diem', 'Điểm được tính thế nào?', r'điểm.*(tính|công thức|thế nào|ra sao)|công thức.*điểm|cách (chấm|tính) điểm', 'rm-ranking', giai_thich_diem),
    Faq('vi_sao_hang_1', 'Vì sao gói #1 xếp trên gói #2?', r'(vì sao|tại sao|sao).*(xếp|đứng đầu|hạng 1|gói (số )?1|gói đầu|trên)|so sánh.*gói|gói nào (tốt|phù hợp) nhất', 'rm-ranking', vi_sao_hang_1),
    Faq('tong_quan', 'Tóm tắt hồ sơ này', r'tóm tắt|tổng quan|tình hình hồ sơ|hồ sơ này (thế nào|ra sao)', 'rm-decision', tong_quan),
    Faq('thuat_ngu', 'Mức phủ (coverage) là gì?', r'là gì|nghĩa là|mức phủ|coverage|thiếu hụt cơ cấu|\bscf\b|mức an toàn', 'rm-ranking', thuat_ngu),
]


def match(question: str) -> Faq | None:
    for f in FAQS:
        if f.regex.search(question):
            return f
    return None


def suggestions() -> list[dict[str, str]]:
    return [{'id': f.id, 'cau_hoi': f.goi_y} for f in FAQS if f.id not in ('giai_thich_ma', 'thuat_ngu')]
