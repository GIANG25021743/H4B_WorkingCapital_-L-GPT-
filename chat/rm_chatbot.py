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

import chat.number_guard as number_guard
import chat.semantic_router as semantic_router
import scenarios.whatif_changes as whatif_changes
import chat.rm_faq as rm_faq
import scenarios.whatif as whatif
from chat.advisor import FORBIDDEN_PHRASES, MissingApiKey, _call_model, _numbers, _strip_identifiers, load_skill
from storage.db import DEFAULT_DB_PATH, load_sme_bundle

RM_SKILL_DIR = Path(__file__).resolve().parent.parent / 'analysis_skill' / 'rm'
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
    r'chậm|trễ|muộn|dời|lùi|hoãn|'
    r'cic\s*(?:nhóm|về|là)?\s*[1-5]|tuần\s*\d{1,2}|'
    r'khẩu vị|trọng số|delta|ưu tiên'
    r')',
    re.I,
)

WHATIF_UNCLEAR = (
    'Tôi nhận thấy bạn muốn tính thử giả định nhưng chưa xác định rõ chỉ tiêu và mức thay đổi. '
    'Bạn có thể nêu cụ thể hơn, ví dụ:\n'
    '- "Giả sử doanh nghiệp có thêm tài sản bảo đảm bất động sản 3 tỷ thì sao?"\n'
    '- "Nếu doanh thu 12 tháng đạt 25 tỷ thì gói nào đạt?"\n'
    '- "Giả sử thu giảm 10% cả 26 tuần thì nhu cầu vốn là bao nhiêu?"\n'
    '- "Nếu tuần 5 giảm chi 200 triệu thì đáy dòng tiền thay đổi thế nào?"\n'
    '- "Nếu CIC nhóm 1 và không còn nợ quá hạn thì có gói nào đạt không?"\n'
    '- "Nếu khách trả chậm 30 ngày thì sao?"\n'
    '- "Giả sử lãi suất giảm 1%"'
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
8. """ + number_guard.CHAT_POLICY + """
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
OTHER_CUSTOMER = (
    'Câu hỏi này nhắc đến khách hàng khác ngoài hồ sơ đang mở nên nằm ngoài phạm vi của trợ lý. '
    'Trợ lý chỉ trả lời về hồ sơ đang mở. Muốn xem khách khác, hãy mở hồ sơ đó rồi hỏi lại.'
)
SME_ID_RE = re.compile(r'\bSME\s*-?\s*(\d{3,6})\b', re.I)
CLARIFY = 'Tôi chưa chắc bạn muốn hỏi điều gì. Bạn muốn hỏi một trong các câu sau?\n'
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
    sme_id: str = '',
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """AI chỉ chép con số RM nói và chọn phép tính; code tính giá trị mới từ hồ sơ hiện tại (xem whatif_changes.py)."""
    current = _strip_identifiers({
        'sme_summary': snapshot.get('sme_summary') or {},
        'ho_so_tin_dung': snapshot.get('ho_so_tin_dung') or {},
        'risk_appetite': snapshot.get('risk_appetite') or {},
        'nhu_cau_von_vnd': snapshot.get('nhu_cau_von_vnd'),
        'muc_an_toan_vnd': snapshot.get('muc_an_toan_vnd'),
    })
    current_case = load_sme_bundle(sme_id, db_path=db_path)['raw_merged_case'] if sme_id else {}
    hist = '\n'.join(f"{h['role']}: {h['text']}" for h in _clean_history(history))
    return whatif_changes.extract_overrides(question, current_case, current, hist, _call_model)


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
    keys = {k for n in names for k in mods[n]['data_keys']} | {'ket_luan_an_toan'}  # mọi câu trả lời phải biết trạng thái an toàn của hệ thống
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
        overrides = extract_whatif_overrides(question, snapshot, history, sme_id, db_path)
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


def _clarify(sem: 'semantic_router.Verdict') -> dict[str, Any]:
    """Không có AI và câu hỏi gần với vài ý định nhưng chưa chắc: gợi ý các câu hỏi chuẩn để RM chọn."""
    items = [it.canonical for it, _ in sem.candidates[:3]]
    return {'tra_loi': CLARIFY + '\n'.join(f'- {c}' for c in items), 'nguon': 'he_thong', 'modules': [], 'ngu_nghia': sem.public()}


def _understood(sem: 'semantic_router.Verdict') -> str:
    return f'*Tôi hiểu câu hỏi là: "{sem.canonical}"*\n\n'


def _mentions_other_customer(text: str, current_id: str) -> bool:
    """Có mã khách (SMEnnnn) khác với hồ sơ đang mở trong văn bản hay không."""
    cur = SME_ID_RE.search(current_id or '')
    cur_num = int(cur.group(1)) if cur else None
    return any(int(m.group(1)) != cur_num for m in SME_ID_RE.finditer(text or ''))


def answer(
    question: str,
    snapshot: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    sme_id: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    q = question.strip()
    effective_sme_id = str(sme_id or snapshot.get('sme_id') or '').strip()

    if _mentions_other_customer(q, effective_sme_id):
        return {'tra_loi': OTHER_CUSTOMER, 'nguon': 'he_thong', 'modules': []}

    if is_whatif_question(q) and effective_sme_id:
        mods = load_modules()
        return _whatif_answer(q, history, snapshot, effective_sme_id, db_path, mods)

    faq = rm_faq.match(q)
    if faq:
        res = faq.fn(snapshot, q)
        return {**res, 'nguon': 'soan_san', 'modules': [faq.module], 'faq_id': faq.id}

    mods = load_modules()
    # Nhận diện theo ngữ nghĩa cho câu mà quy tắc từ khóa bỏ sót (câu diễn đạt khác với câu mẫu)
    sem = semantic_router.classify('rm', q)
    names: list[str] = []
    if sem is not None:
        if sem.status == 'out_of_scope':
            return {'tra_loi': OUT_OF_SCOPE, 'nguon': 'he_thong', 'modules': [], 'ngu_nghia': sem.public()}
        if sem.status == 'match' and sem.kind == 'faq' and (sem_faq := rm_faq.by_id(sem.id)):
            res = sem_faq.fn(snapshot, q)
            res = {**res, 'tra_loi': _understood(sem) + res['tra_loi']}
            return {**res, 'nguon': 'soan_san', 'modules': [sem_faq.module], 'faq_id': sem_faq.id, 'ngu_nghia': sem.public()}
        if sem.status == 'match' and sem.kind == 'whatif' and effective_sme_id:
            res = _whatif_answer(q, history, snapshot, effective_sme_id, db_path, mods)
            return {**res, 'ngu_nghia': sem.public()}
        if sem.status == 'match' and sem.kind == 'module' and sem.id in mods:
            names = [sem.id]
    if not names:
        names = route_by_keywords(q)
    try:
        if not names:
            try:
                names = route_by_llm(q, mods)
            except MissingApiKey:
                if sem is not None and sem.status == 'ambiguous':
                    return _clarify(sem)
                # Không có từ khóa nghiệp vụ nào và chưa có AI để phân loại: coi là ngoài phạm vi hồ sơ này.
                return {'tra_loi': OUT_OF_SCOPE, 'nguon': 'he_thong', 'modules': []}
        if not names:
            return {'tra_loi': OUT_OF_SCOPE, 'nguon': 'he_thong', 'modules': []}
        if 'rm-whatif' in names and effective_sme_id:
            return _whatif_answer(q, history, snapshot, effective_sme_id, db_path, mods)
        res = _llm_answer(q, history, snapshot, names, mods)
        if _mentions_other_customer(json.dumps(res, ensure_ascii=False), effective_sme_id):
            return {'tra_loi': OTHER_CUSTOMER, 'nguon': 'he_thong', 'modules': names}
    except MissingApiKey:
        if sem is not None and sem.status == 'ambiguous':
            return _clarify(sem)
        return {'tra_loi': NO_KEY, 'nguon': 'he_thong', 'modules': names}
    except ValueError:
        return {'tra_loi': REJECTED, 'nguon': 'he_thong', 'modules': names}
    except Exception:  # lỗi mạng hoặc nhà cung cấp AI: không đưa chi tiết nội bộ ra ngoài
        logging.getLogger(__name__).exception('RM chatbot AI call failed')
        return {'tra_loi': AI_DOWN, 'nguon': 'he_thong', 'modules': names}
    return {**res, 'nguon': 'ai', 'modules': names}
