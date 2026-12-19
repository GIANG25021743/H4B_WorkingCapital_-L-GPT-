"""Chatbot nghiệp vụ cho RM.

Thứ tự xử lý một câu hỏi:
1. Khớp câu hỏi thường gặp -> trả đáp án soạn sẵn (rm_faq.py), không gọi AI.
2. Chọn mô-đun skill cần thiết (analysis_skill/rm/*.md): khớp từ khóa trước, chưa rõ thì hỏi AI chọn. Tối đa 2 mô-đun.
3. Chỉ nạp dữ liệu và tài liệu của mô-đun đã chọn, nhờ AI diễn giải, rồi kiểm tra đầu ra (số liệu, cụm cấm).
Số liệu luôn lấy từ bản chụp phương án do engine tính. AI chỉ diễn giải.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import rm_faq
from advisor import FORBIDDEN_PHRASES, MissingApiKey, _call_model, _numbers, _strip_identifiers, load_skill

RM_SKILL_DIR = Path(__file__).resolve().parent / 'analysis_skill' / 'rm'
MAX_MODULES = 2
MAX_HISTORY = 6

KEYWORDS = {
    'rm-ranking': r'xếp hạng|hạng|điểm|so sánh|gói nào|top ?3|mức phủ|phủ',
    'rm-eligibility': r'\br(0[1-9]|10)\b|loại|điều kiện|không đạt|chặn|blocker|an toàn',
    'rm-cashflow': r'dòng tiền|nhu cầu vốn|đáy|nguồn trả nợ|stress|chi phí vay|lãi|tuần|thiếu hụt|thiếu vốn',
    'rm-profile': r'hồ sơ|giấy tờ|chứng từ|\bcic\b|tín dụng|tài sản|dư nợ|checklist',
    'rm-decision': r'duyệt|từ chối|bổ sung|ghi chú|quyết định|rủi ro|nên',
}

STYLE = """Bạn là trợ lý nghiệp vụ cho chuyên viên quan hệ khách hàng (RM) tại ngân hàng. Viết tiếng Việt, dễ hiểu.
QUY TẮC BẮT BUỘC
1. Chỉ dùng số liệu trong phần DỮ LIỆU. Chép nguyên số VND. Không tự tính tổng, tỷ lệ hay số mới. Không đổi thứ hạng.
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
    'Chưa cấu hình dịch vụ AI (GEMINI_API_KEY) nên tôi chưa trả lời được câu hỏi mở này. '
    'Hãy chọn một trong các câu hỏi gợi ý bên dưới, các câu đó dùng đáp án soạn sẵn.'
)
AI_DOWN = (
    'Dịch vụ AI tạm thời không phản hồi nên tôi chưa trả lời được câu hỏi mở này. '
    'Bạn có thể thử lại sau hoặc chọn một câu hỏi gợi ý (các câu đó không cần AI).'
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


def check_answer(out: dict[str, Any], snapshot: dict[str, Any]) -> list[str]:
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
    allowed = _numbers(snapshot)
    for raw in re.findall(r'\d[\d.,]*\d', text):
        digits = re.sub(r'[.,]', '', raw)
        if len(digits) >= 7 and int(digits) not in allowed:
            errs.append(f'Số {raw} không có trong dữ liệu của hồ sơ')
    return errs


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
        errs = check_answer(out, snapshot)
        if not errs:
            return {'tra_loi': str(out['tra_loi']), 'can_xac_minh': [str(x) for x in out.get('can_xac_minh', [])]}
        feedback = '\n\nLẦN TRƯỚC BỊ TỪ CHỐI VÌ: ' + '; '.join(errs) + '\nHãy sửa và trả lại JSON.'
    raise ValueError('; '.join(errs))


def answer(question: str, snapshot: dict[str, Any], history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    q = question.strip()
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
        res = _llm_answer(q, history, snapshot, names, mods)
    except MissingApiKey:
        return {'tra_loi': NO_KEY, 'nguon': 'he_thong', 'modules': names}
    except ValueError:
        return {'tra_loi': REJECTED, 'nguon': 'he_thong', 'modules': names}
    except Exception:  # lỗi mạng hoặc nhà cung cấp AI: không đưa chi tiết nội bộ ra ngoài
        logging.getLogger(__name__).exception('RM chatbot AI call failed')
        return {'tra_loi': AI_DOWN, 'nguon': 'he_thong', 'modules': names}
    return {**res, 'nguon': 'ai', 'modules': names}
