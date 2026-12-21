"""Chatbot nghiệp vụ cho RM.

Thứ tự xử lý một câu hỏi:
1. Nếu là câu hỏi tính thử giả định (what-if) -> tách tham số thay đổi, chạy engine tất định trên bản sao in-memory (whatif.py, không ghi đè DB), rồi diễn giải & so sánh với phương án gốc.
2. Khớp câu hỏi thường gặp -> trả đáp án soạn sẵn (rm_faq.py), không gọi AI.
3. Chọn mô-đun skill cần thiết (analysis_skill/rm/*.md): khớp từ khóa trước, chưa rõ thì hỏi AI chọn. Tối đa 2 mô-đun.
4. Chỉ nạp dữ liệu và tài liệu của mô-đun đã chọn, nhờ AI diễn giải, rồi kiểm tra đầu ra (số liệu, cụm cấm).
Số liệu luôn lấy từ bản chụp phương án hoặc kết quả tính thử do engine tính. AI chỉ diễn giải.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import number_guard
import rm_faq
import whatif
from advisor import FORBIDDEN_PHRASES, MissingApiKey, _call_model, _numbers, _strip_identifiers, load_skill
from storage.db import DEFAULT_DB_PATH

RM_SKILL_DIR = Path(__file__).resolve().parent / 'analysis_skill' / 'rm'
MAX_MODULES = 2
MAX_HISTORY = 6

KEYWORDS = {
    'rm-ranking': r'xếp hạng|hạng|điểm|so sánh|gói nào|top ?3|mức phủ|phủ|trọng số|khẩu vị|delta',
    'rm-eligibility': r'\br(0[1-9]|10)\b|loại|điều kiện|không đạt|chặn|blocker|an toàn',
    'rm-cashflow': r'dòng tiền|nhu cầu vốn|đáy|nguồn trả nợ|stress|chi phí vay|lãi|tuần|thiếu hụt|thiếu vốn',
    'rm-profile': r'hồ sơ|giấy tờ|chứng từ|\bcic\b|tín dụng|tài sản|dư nợ|checklist',
    'rm-decision': r'duyệt|từ chối|bổ sung|ghi chú|quyết định|rủi ro|nên',
    'rm-whatif': r'giả sử|giả định|thử tính|tính thử|tính lại|what[- ]?if',
}

WHATIF_STRONG_RE = re.compile(
    r'giả sử|giả định|thử tính|tính thử|tính lại|what[- ]?if|kịch bản giả định',
    re.I,
)
WHATIF_COND_RE = re.compile(
    r'\bnếu\b[^?\n]{0,90}\b('
    r'tăng|giảm|thêm|bớt|đổi|thay đổi|xuống|lên|đạt|có thêm|bổ sung|'
    r'không còn|hết nợ quá hạn|xóa nợ quá hạn|chuyển sang|đưa về|bằng\s+\d|'
    r'cic\s*(?:nhóm|về|là)?\s*[1-5]|tuần\s*\d{1,2}|'
    r'khẩu vị|trọng số|delta|ưu tiên'
    r')',
    re.I,
)

WHATIF_EXTRACT_PROMPT = """Bạn trích xuất các tham số thay đổi giả định (what-if) từ câu hỏi của RM để hệ thống gọi engine tính toán lại.
Chỉ trả JSON hợp lệ {"overrides": {...}}. Nếu câu hỏi không nêu thay đổi số liệu cụ thể nào, trả {"overrides": {}}.

CÁC KHÓA HỢP LỆ TRONG "overrides" (chỉ điền khóa được yêu cầu thay đổi, đơn vị tiền là số nguyên VND, tỷ lệ là số thập phân ví dụ 0.25 cho 25%):
- Hồ sơ: "so_nam_hoat_dong" (float), "so_thang_hoat_dong" (int), "co_hoa_don_dien_tu" (0|1)
- Tài chính: "pham_vi_tu_van" ("thi_truong"|"chi_vpbank"), "doanh_thu_12_thang_vnd" (int), "loi_nhuan_gop_pct" (float), "chi_phi_van_hanh_tren_doanh_thu" (float), "chi_phi_van_hanh_thang_vnd" (int), "tien_kha_dung_vnd" (int), "so_ngay_co_the_tu_xoay" (int), "ngay_chi_trong_yeu" ("YYYY-MM-DD")
- Tín dụng & TSBĐ: "nhom_no_cic" (1..5), "no_qua_han" (0|1), "ngan_hang_chinh" (str), "du_no_hien_huu_vnd" (int), "han_muc_tong_vnd" (int), "han_muc_chua_dung_vnd" (int), "lai_suat_han_muc_hien_huu" (float), "loai_tsbd" ("khong"|"bat_dong_san"|"may_moc"|"so_tiet_kiem"|"hang_ton"|"dat_nong_nghiep"|"kho_nong_san"), "gia_tri_tsbd_vnd" (int), "cong_no_xac_nhan_vnd" (int), "doanh_thu_san_cho_ve_vnd" (int), "chi_phi_don_hang_vnd" (int), "chung_tu_xuat_vnd" (int), "co_chuong_trinh_chuoi" (0|1), "co_bo_chung_tu_xuat" (0|1)
- Khẩu vị rủi ro: "delta_risk" (int từ -12 đến 12; ví dụ -12 khi ưu tiên giảm chi phí/lãi thấp, 0 cân bằng, 12 khi ưu tiên giải ngân nhanh/đúng hạn)
- Điều chỉnh dòng tiền 26 tuần: "weekly_adjustments": {
    "thu_pct_change": float (ví dụ -0.10 nếu thu giảm 10%, 0.15 nếu thu tăng 15%),
    "chi_pct_change": float (ví dụ 0.05 nếu chi tăng 5%),
    "weeks": [int] (tùy chọn, mặc định cả 26 tuần),
    "week_overrides": [{"tuan": int, "thu_ky_vong_vnd": int?, "chi_ky_vong_vnd": int?, "thu_delta_vnd": int?, "chi_delta_vnd": int?}]
  }

LƯU Ý:
- Quy đổi tiền Việt chính xác: 1 tỷ = 1000000000, 1 triệu = 1000000.
- Nếu RM nói "tăng thêm X" hoặc "giảm đi X" so với số hiện tại của một trường (ví dụ tiền khả dụng, doanh thu, TSBĐ), hãy dựa vào SỐ LIỆU HIỆN TẠI bên dưới để tính giá trị mục tiêu; riêng điều chỉnh theo tuần dùng "thu_delta_vnd" / "chi_delta_vnd".
"""

WHATIF_UNCLEAR = (
    'Tôi nhận thấy bạn muốn tính thử giả định nhưng chưa xác định rõ chỉ tiêu và mức thay đổi. '
    'Bạn có thể nêu cụ thể hơn, ví dụ:\n'
    '- "Giả sử doanh nghiệp có thêm tài sản bảo đảm bất động sản 3 tỷ thì sao?"\n'
    '- "Nếu doanh thu 12 tháng đạt 25 tỷ thì gói nào đạt?"\n'
    '- "Giả sử thu giảm 10% cả 26 tuần thì nhu cầu vốn là bao nhiêu?"\n'
    '- "Nếu tuần 5 giảm chi 200 triệu thì đáy dòng tiền thay đổi thế nào?"\n'
    '- "Nếu CIC nhóm 1 và không còn nợ quá hạn thì có gói nào đạt không?"'
)

STYLE = """Bạn là trợ lý nghiệp vụ cho chuyên viên quan hệ khách hàng (RM) tại ngân hàng. Viết tiếng Việt, dễ hiểu.
QUY TẮC BẮT BUỘC
1. """ + number_guard.PROMPT_RULES + """ Không đổi thứ hạng.
2. Không quyết định duyệt hay từ chối thay RM. Nêu căn cứ và nhắc quyết định thuộc về RM.
3. Cấu trúc câu trả lời: một câu kết luận, rồi 2 đến 4 gạch đầu dòng lý do kèm số, rồi (nếu cần) mục "RM cần kiểm tra".
4. Mã quy tắc (R01 đến R10) giữ kèm lời giải bằng tiếng Việt thường. Thuật ngữ khó giải thích một lần bằng ví dụ ngắn.
5. Nếu dữ liệu không có thông tin được hỏi, nói rõ là chưa có, không suy đoán.
6. Câu hỏi ngoài phạm vi vốn lưu động và hồ sơ đang mở: nói rõ ngoài phạm vi, không trả lời.
7. Không dùng cụm khẳng định chắc chắn như "đã được duyệt" hay "chắc chắn được giải ngân".
ĐỊNH DẠNG: chỉ trả JSON {"tra_loi": str, "can_xac_minh": [str]}. Dùng "- " cho gạch đầu dòng và **chữ đậm** cho ý chính.
"""

ROUTER_PROMPT = """Chọn tối đa 2 mô-đun kỹ năng cần thiết để trả lời câu hỏi của RM. Chỉ chọn trong danh sách.
Nếu câu hỏi không liên quan đến vốn lưu động hoặc hồ sơ doanh nghiệp, trả về danh sách rỗng.
Chỉ trả JSON {"modules": [str]}.
"""

OUT_OF_SCOPE = (
    'Câu hỏi này nằm ngoài phạm vi của trợ lý (vốn lưu động và hồ sơ đang mở). '
    'Bạn có thể hỏi về xếp hạng gói vay, điều kiện bị loại, dòng tiền, hồ sơ cần xác minh hoặc cân nhắc duyệt.'
)
NO_KEY = (
    'Dịch vụ hiện tại chưa cấu hình đủ nên tôi chưa trả lời được câu hỏi mở này. '
    'Hãy chọn một trong các câu hỏi gợi ý bên dưới, các câu đó dùng đáp án soạn sẵn.'
)
AI_DOWN = (
    'Dịch vụ AI tạm thời không phản hồi nên tôi chưa trả lời được câu hỏi mở này. '
    'Bạn có thể thử lại sau hoặc chọn một câu hỏi gợi ý.'
)
REJECTED = (
    'Tôi chưa trả lời được câu này một cách chắc chắn từ số liệu hiện có. '
    'Vui lòng xem các bảng dữ liệu trong hồ sơ hoặc chọn câu hỏi gợi ý.'
)


def load_modules() -> dict[str, dict[str, Any]]:
    """Đọc analysis_skill/rm/*.md: tên, mô tả, khóa dữ liệu cần dùng, nội dung."""
    mods: dict[str, dict[str, Any]] = {}
    for path in sorted(RM_SKILL_DIR.glob('*.md')):
        text = path.read_text(encoding='utf-8')
        m = re.match(r'---\n(.*?)\n---\n(.*)\Z', text.replace('\r\n', '\n'), re.S)
        if not m:
            raise RuntimeError(f'{path.name} thiếu phần đầu (front matter)')
        meta = dict(re.findall(r'^(\w+):\s*(.+)$', m.group(1), re.M))
        mods[meta['name']] = {
            'description': meta['description'],
            'data_keys': [k.strip() for k in meta['data_keys'].split(',') if k.strip()],
            'body': m.group(2).strip(),
        }
    return mods


def route_by_keywords(question: str) -> list[str]:
    scored = []
    for name, pat in KEYWORDS.items():
        n = len(re.findall(pat, question, re.I))
        if n:
            scored.append((n, name))
    scored.sort(key=lambda t: -t[0])
    return [name for _, name in scored[:MAX_MODULES]]


def route_by_llm(question: str, mods: dict[str, dict[str, Any]]) -> list[str]:
    catalog = '\n'.join(f"- {k}: {v['description']}" for k, v in mods.items())
    out = _call_model(f'{ROUTER_PROMPT}\nMÔ-ĐUN:\n{catalog}\n\nCÂU HỎI: {question}')
    return [m for m in out.get('modules', []) if m in mods][:MAX_MODULES]


def _clean_history(history: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    out = []
    for h in (history or [])[-MAX_HISTORY:]:
        role = 'RM' if h.get('role') == 'user' else 'Trợ lý'
        out.append({'role': role, 'text': str(h.get('text', ''))[:500]})
    return out


def is_whatif_question(question: str) -> bool:
    return bool(WHATIF_STRONG_RE.search(question) or WHATIF_COND_RE.search(question))


def extract_whatif_overrides(
    question: str,
    snapshot: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    current = _strip_identifiers({
        'sme_summary': snapshot.get('sme_summary') or {},
        'ho_so_tin_dung': snapshot.get('ho_so_tin_dung') or {},
        'risk_appetite': snapshot.get('risk_appetite') or {},
        'nhu_cau_von_vnd': snapshot.get('nhu_cau_von_vnd'),
        'muc_an_toan_vnd': snapshot.get('muc_an_toan_vnd'),
    })
    hist = '\n'.join(f"{h['role']}: {h['text']}" for h in _clean_history(history))
    prompt = (
        WHATIF_EXTRACT_PROMPT
        + '\nSỐ LIỆU HIỆN TẠI:\n' + json.dumps(current, ensure_ascii=False)
        + ('\n\nLỊCH SỬ TRÒ CHUYỆN GẦN ĐÂY:\n' + hist if hist else '')
        + '\n\nCÂU HỎI CỦA RM: ' + question
    )
    out = _call_model(prompt)
    ov = out.get('overrides')
    return ov if isinstance(ov, dict) else {}


def check_answer(out: dict[str, Any], allowed_data: Any) -> list[str]:
    errs: list[str] = []
    if not str(out.get('tra_loi', '')).strip():
        errs.append('tra_loi trống')
    text = json.dumps(out, ensure_ascii=False)
    lowered = text.lower()
    for phrase in FORBIDDEN_PHRASES:
        for m in re.finditer(re.escape(phrase), lowered):
            before = lowered[max(0, m.start() - 25):m.start()]
            if not re.search(r'không|chưa|chẳng', before):
                errs.append(f"Không được dùng cụm khẳng định chắc chắn: '{phrase}'")
                break
    allowed = _numbers(allowed_data)
    for raw in re.findall(r'\d[\d.,]*\d', text):
        digits = re.sub(r'[.,]', '', raw)
        if len(digits) >= 7 and int(digits) not in allowed:
            errs.append(f'Số {raw} không có trong dữ liệu của hồ sơ')
    return errs


def _guard_output(
    out: dict[str, Any], data: Any, allowed_sources: Any, question: str,
    history: list[dict[str, Any]] | None, policy_text: str,
) -> tuple[dict[str, Any], list[str], str]:
    """AI không được tự viết số: điền số vào chỗ giữ chỗ bằng công thức của hệ thống, từ chối câu có số AI tự viết.

    Trả (câu trả lời đã điền số, danh sách lỗi, gợi ý tên giá trị để gửi lại cho AI khi bị từ chối).
    """
    out = out if isinstance(out, dict) else {}
    slots = number_guard.build_slots(data)
    literals = (
        number_guard.allowed_literals(question, *[h['text'] for h in _clean_history(history) if h['role'] == 'RM'])
        | number_guard.policy_literals(policy_text)
    )
    tra_loi, errs, computed = number_guard.render(str(out.get('tra_loi', '')), slots, literals)
    items: list[str] = []
    for x in out.get('can_xac_minh') or []:
        text, e, c = number_guard.render(str(x), slots, literals)
        items.append(text)
        errs += e
        computed += c
    res = {'tra_loi': tra_loi, 'can_xac_minh': items}
    if not errs:
        errs = check_answer(res, [allowed_sources, computed, [int(d) for d in literals if d]])
    return res, errs, number_guard.slot_hint(slots)


def _llm_answer(question: str, history: list[dict[str, Any]] | None, snapshot: dict[str, Any], names: list[str], mods: dict[str, dict[str, Any]]) -> dict[str, Any]:
    guardrails, reference = load_skill()
    keys = {k for n in names for k in mods[n]['data_keys']}
    data = _strip_identifiers({k: snapshot[k] for k in keys if k in snapshot})
    skills = '\n\n'.join(f"### {n}\n{mods[n]['body']}" for n in names)
    ref = ('\n\nTÀI LIỆU THAM CHIẾU (mã R01-R10 và cờ chặn):\n' + reference) if 'rm-eligibility' in names else ''
    hist = '\n'.join(f"{h['role']}: {h['text']}" for h in _clean_history(history))
    prompt = (
        STYLE + '\nRÀO CHẮN BẮT BUỘC (analysis_skill/SKILL.md):\n' + guardrails
        + '\n\nKỸ NĂNG ĐƯỢC CHỌN:\n' + skills + ref
        + '\n\nDỮ LIỆU HỒ SƠ:\n' + json.dumps(data, ensure_ascii=False)
        + ('\n\nLỊCH SỬ TRÒ CHUYỆN GẦN ĐÂY:\n' + hist if hist else '')
        + '\n\nCÂU HỎI CỦA RM: ' + question
    )
    feedback = ''
    errs: list[str] = []
    for _ in range(2):
        out = _call_model(prompt + feedback)
        res, errs, hint = _guard_output(out, data, snapshot, question, history, guardrails + skills + ref)
        if not errs:
            return res
        feedback = '\n\nLẦN TRƯỚC BỊ TỪ CHỐI VÌ: ' + '; '.join(errs[:6]) + f'\nMột số tên giá trị hợp lệ: {hint}.\nHãy sửa và trả lại JSON.'
    raise ValueError('; '.join(errs))


def _llm_whatif_answer(
    question: str,
    history: list[dict[str, Any]] | None,
    snapshot: dict[str, Any],
    sim_out: dict[str, Any],
    mods: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    guardrails, reference = load_skill()
    skill_body = mods['rm-whatif']['body'] if 'rm-whatif' in mods else ''
    sim_snap = sim_out['snapshot_gia_dinh']
    payload = _strip_identifiers({
        'so_sanh': sim_out['so_sanh'],
        'chi_tiet_gia_dinh': {
            'canh_bao_he_thong': sim_snap.get('canh_bao_he_thong'),
            'ho_so_tin_dung': sim_snap.get('ho_so_tin_dung'),
            'rejected_eligibility': sim_snap.get('rejected_eligibility'),
        },
    })
    hist = '\n'.join(f"{h['role']}: {h['text']}" for h in _clean_history(history))
    prompt = (
        STYLE + '\nRÀO CHẮN BẮT BUỘC (analysis_skill/SKILL.md):\n' + guardrails
        + '\n\nKỸ NĂNG ĐƯỢC CHỌN:\n### rm-whatif\n' + skill_body
        + '\n\nTÀI LIỆU THAM CHIẾU (mã R01-R10 và cờ chặn):\n' + reference
        + '\n\nKẾT QUẢ TÍNH THỬ GIẢ ĐỊNH DO ENGINE TÍNH (GỐC SO VỚI GIẢ ĐỊNH):\n' + json.dumps(payload, ensure_ascii=False)
        + ('\n\nLỊCH SỬ TRÒ CHUYỆN GẦN ĐÂY:\n' + hist if hist else '')
        + '\n\nCÂU HỎI CỦA RM: ' + question
    )
    allowed_sources = [snapshot, sim_out['so_sanh'], sim_snap]
    feedback = ''
    errs: list[str] = []
    for _ in range(2):
        out = _call_model(prompt + feedback)
        res, errs, hint = _guard_output(out, payload, allowed_sources, question, history, guardrails + skill_body + reference)
        if not errs:
            return res
        feedback = '\n\nLẦN TRƯỚC BỊ TỪ CHỐI VÌ: ' + '; '.join(errs[:6]) + f'\nMột số tên giá trị hợp lệ: {hint}.\nHãy sửa và trả lại JSON.'
    raise ValueError('; '.join(errs))


def _whatif_answer(
    question: str,
    history: list[dict[str, Any]] | None,
    snapshot: dict[str, Any],
    sme_id: str,
    db_path: Path | str,
    mods: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    ai_available = True
    overrides: dict[str, Any] = {}
    try:
        overrides = extract_whatif_overrides(question, snapshot, history)
    except MissingApiKey:
        ai_available = False
    except Exception:
        logging.getLogger(__name__).exception('RM chatbot what-if extraction failed, falling back to regex')
        ai_available = False

    if not overrides:
        overrides = whatif.parse_whatif_from_text(question)

    if not overrides:
        return {'tra_loi': WHATIF_UNCLEAR, 'nguon': 'he_thong', 'modules': ['rm-whatif']}

    try:
        sim_out = whatif.simulate_whatif(sme_id, overrides, base_snapshot=snapshot, db_path=db_path)
    except (ValueError, KeyError) as exc:
        return {
            'tra_loi': f'Không thể chạy tính thử giả định với thông số vừa nêu: {exc}. Vui lòng kiểm tra lại giá trị giả định.',
            'nguon': 'he_thong',
            'modules': ['rm-whatif'],
        }

    if ai_available:
        try:
            res = _llm_whatif_answer(question, history, snapshot, sim_out, mods)
            return {**res, 'nguon': 'whatif_ai', 'modules': ['rm-whatif'], 'whatif': sim_out['so_sanh']}
        except Exception:
            logging.getLogger(__name__).exception('RM chatbot what-if AI formatting failed, using deterministic output')

    res = whatif.format_whatif_deterministic(sim_out)
    return {**res, 'nguon': 'whatif_engine', 'modules': ['rm-whatif'], 'whatif': sim_out['so_sanh']}


def answer(
    question: str,
    snapshot: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    sme_id: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    q = question.strip()
    effective_sme_id = str(sme_id or snapshot.get('sme_id') or '').strip()

    if is_whatif_question(q) and effective_sme_id:
        mods = load_modules()
        return _whatif_answer(q, history, snapshot, effective_sme_id, db_path, mods)

    faq = rm_faq.match(q)
    if faq:
        res = faq.fn(snapshot, q)
        return {**res, 'nguon': 'soan_san', 'modules': [faq.module], 'faq_id': faq.id}

    mods = load_modules()
    names = route_by_keywords(q)
    try:
        if not names:
            names = route_by_llm(q, mods)
        if not names:
            return {'tra_loi': OUT_OF_SCOPE, 'nguon': 'he_thong', 'modules': []}
        if 'rm-whatif' in names and effective_sme_id:
            return _whatif_answer(q, history, snapshot, effective_sme_id, db_path, mods)
        res = _llm_answer(q, history, snapshot, names, mods)
    except MissingApiKey:
        return {'tra_loi': NO_KEY, 'nguon': 'he_thong', 'modules': names}
    except ValueError:
        return {'tra_loi': REJECTED, 'nguon': 'he_thong', 'modules': names}
    except Exception:  # lỗi mạng hoặc nhà cung cấp AI: không đưa chi tiết nội bộ ra ngoài
        logging.getLogger(__name__).exception('RM chatbot AI call failed')
        return {'tra_loi': AI_DOWN, 'nguon': 'he_thong', 'modules': names}
    return {**res, 'nguon': 'ai', 'modules': names}
