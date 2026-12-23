"""AI giải thích bảng xếp hạng gói vay của 1 SME và đề xuất giải pháp khi chưa có phương án an toàn.

Thứ hạng, điểm, số tiền do engine/ranking.py tính. AI chỉ diễn giải, không được đổi thứ hạng hay bịa số.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import chat.number_guard as number_guard
from core.ranking import build_ranking, check_ranking
from storage.db import DEFAULT_DB_PATH, log_ai_audit

try:  # python-dotenv là tùy chọn: thiếu thì đọc biến môi trường như bình thường
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

PROMPT_VERSION = '3.2.0'
SKILL_DIR = Path(__file__).resolve().parent.parent / 'analysis_skill'


def load_skill() -> tuple[str, str]:
    """Đọc analysis_skill: (rào chắn bắt buộc từ SKILL.md, từ điển mã từ references/error-codes.md).

    Đọc từ file để sửa skill thì AI trong app đổi theo. Thiếu file hoặc thiếu mục thì báo lỗi, không bỏ qua im lặng.
    """
    skill = (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8')
    m = re.search(r'^## Rào chắn an toàn bắt buộc[^\n]*\n(.+)\Z', skill, re.S | re.M)
    if not m or not m.group(1).strip():
        raise RuntimeError('SKILL.md thiếu mục "Rào chắn an toàn bắt buộc"')
    reference = (SKILL_DIR / 'references' / 'error-codes.md').read_text(encoding='utf-8')
    return m.group(1).strip(), reference


# Cụm từ khẳng định chắc chắn bị cấm (rào chắn của skill: không kết luận đã duyệt / chắc chắn giải ngân).
FORBIDDEN_PHRASES = [
    'đã được duyệt', 'đã được phê duyệt', 'chắc chắn được giải ngân', 'chắc chắn được vay',
    'chắc chắn được duyệt', 'đảm bảo giải ngân', 'đảm bảo được vay',
]
# Chỉ được đề xuất giải pháp trong danh sách này (lấy từ recommendation-logic.md và dữ liệu hồ sơ).
ALLOWED_LEVERS = [
    'Đàm phán giãn hạn thanh toán với nhà cung cấp',
    'Thu công nợ sớm từ khách hàng',
    'Bổ sung vốn chủ sở hữu',
    'Giảm quy mô đơn hàng hoặc khoản chi',
    'Kết hợp hai gói vay (mỗi gói tài trợ một phần nhu cầu)',
    'Bổ sung hồ sơ, chứng từ hoặc tài sản bảo đảm còn thiếu',
    'Dời lịch chi hoặc lịch giải ngân cho khớp nguồn thu',
    'Cải thiện biên lợi nhuận và giảm chi phí vận hành',
]

PROMPT = """Bạn là chuyên viên tư vấn vốn lưu động cho SME tại ngân hàng. Viết bằng tiếng Việt.

QUY TẮC BẮT BUỘC
1. Bảng "ranking" đã được hệ thống xếp hạng. KHÔNG đổi thứ hạng, KHÔNG thêm gói ngoài danh sách, KHÔNG bỏ gói nào.
2. """ + number_guard.PROMPT_RULES + """
3. "ket_luan_an_toan" do hệ thống quyết định, chép nguyên vào kết quả.
4. Giải thích lý do bị chặn (cờ an toàn) và lý do bị loại (mã R01–R10 trong "rejected_eligibility") đúng theo
   TÀI LIỆU THAM CHIẾU bên dưới. Không suy đoán nguyên nhân khác.
5. Giải pháp chỉ chọn từ "allowed_levers". Mỗi giải pháp phải gắn với một lý do bị chặn cụ thể và một gói mục tiêu trong ranking.
6. Nếu ket_luan_an_toan = "chua_co_phuong_an_an_toan": nói rõ chưa có phương án an toàn, giải thích vì sao từng gói bị chặn,
   rồi đề xuất các bước để đạt được gói tốt nhất có thể (ưu tiên gói xếp hạng cao nhất có thể khắc phục). Nêu điều kiện cần đạt.
   Không khẳng định giải pháp chắc chắn thành công, chỉ nêu đó là điều kiện cần xác minh.
7. Nếu ket_luan_an_toan = "co_phuong_an_an_toan": giải thích vì sao gói đứng đầu phù hợp, nêu rủi ro và đánh đổi so với gói xếp sau.
8. Nếu ket_luan_an_toan là "khong_can_von" hoặc "khong_nen_vay_thieu_hut_co_cau": không đề xuất vay, chỉ giải thích và nêu hành động phù hợp.
9. Quyết định cuối cùng thuộc về chuyên viên (RM). Ghi rõ những điểm cần RM xác minh.
10. Viết cho chủ doanh nghiệp không chuyên về tài chính: dùng câu tiếng Việt thông thường, giải thích thuật ngữ khó.
    KHÔNG chép mã kỹ thuật (như NAMED_SOURCE_INSUFFICIENT, POST_FINANCING_NEGATIVE, R08, DRAFT_RM_REVIEW_REQUIRED, loan_approved)
    vào kết quả; thay bằng lời diễn đạt. Chỉ giữ nguyên mã gói vay (ví dụ P-MB-WC) và các trường định dạng JSON.
    Tuân thủ RÀO CHẮN BẮT BUỘC bên dưới. Không dùng các cụm khẳng định chắc chắn như "đã được duyệt" hay "chắc chắn được giải ngân".
11. Quy tắc an toàn nghiệp vụ (áp dụng cho mọi nội dung bạn viết):
   """ + number_guard.CHAT_POLICY + """
12. Phần "bao_cao" gồm 5 mục ngắn gọn, mỗi mục dựa trên dữ liệu: chất lượng hồ sơ (profile_audit), dòng tiền và nhu cầu vốn (cashflow),
    sàng lọc sản phẩm R01–R10 (rejected_eligibility), phương án tài trợ và rủi ro (ranking), checklist và hành động tiếp theo
    (ho_so_chung_con_thieu, phuong_an_phi_tin_dung, product_docs_to_verify).

ĐỊNH DẠNG: chỉ trả về JSON đúng schema sau:
{
 "ket_luan_an_toan": str,
 "tom_tat": str,
 "bao_cao": {"chat_luong_ho_so": str, "dong_tien_va_nhu_cau": str, "sang_loc_san_pham": str,
             "phuong_an_va_rui_ro": str, "checklist_hanh_dong": str},
 "xep_hang": [{"ma_san_pham": str, "hang": int, "nhan_xet": str, "ly_do_bi_chan": [str], "rui_ro": str}],
 "giai_phap": [{"uu_tien": int, "hanh_dong": str, "ly_do_bi_chan_giai_quyet": [str], "goi_muc_tieu": str, "dieu_kien_can_dat": str}],
 "can_rm_xac_minh": [str]
}
"giai_phap" để mảng rỗng nếu không cần.
"""


def _numbers(obj: Any, acc: set[int] | None = None) -> set[int]:
    acc = set() if acc is None else acc
    if isinstance(obj, dict):
        for v in obj.values():
            _numbers(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _numbers(v, acc)
    elif isinstance(obj, bool):
        pass
    elif isinstance(obj, (int, float)):
        acc.add(abs(int(obj)))  # so sánh theo giá trị tuyệt đối: dấu âm không nằm trong số AI trích
    elif isinstance(obj, str):
        for m in re.findall(r'\d{7,}', obj):
            acc.add(int(m))
    return acc


# Trường định danh doanh nghiệp hoặc dữ liệu giao diện cồng kềnh không cần gửi cho dịch vụ AI bên ngoài.
IDENTIFYING_KEYS = {
    'ten_doanh_nghiep', 'ma_so_thue_gia_lap', 'tinh_thanh', 'sme_id', 'case_id', 'username',
    'sme_profile', 'weekly_26', 'cross_audit', 'all_offers', 'sensitivity',
}


def _strip_identifiers(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_identifiers(v) for k, v in obj.items() if k not in IDENTIFYING_KEYS}
    if isinstance(obj, list):
        return [_strip_identifiers(v) for v in obj]
    return obj


_SME_ID_RE = re.compile(r'\bSME\s*-?\s*(\d{3,6})\b', re.I)


def find_forbidden_phrases(text: str) -> list[str]:
    """Return forbidden certainty phrases not negated within the same clause (up to 80 chars before match)."""
    lowered = text.lower()
    hits: list[str] = []
    for phrase in FORBIDDEN_PHRASES:
        for m in re.finditer(re.escape(phrase), lowered):
            window_start = max(0, m.start() - 80)
            before = lowered[window_start:m.start()]
            # Restrict negation lookbehind to the current clause (after last sentence/clause punctuation).
            clause_before = re.split(r'[.;!?\n]', before)[-1]
            if not re.search(r'\b(?:không|chưa|chẳng)\b', clause_before):
                hits.append(phrase)
                break
    return hits


def _lever_allowed(action: str) -> bool:
    norm = re.sub(r'\s+', ' ', action.strip().lower()).rstrip('.')
    if not norm:
        return False
    for lever in ALLOWED_LEVERS:
        l_norm = re.sub(r'\s+', ' ', lever.strip().lower()).rstrip('.')
        if norm == l_norm or l_norm in norm:
            return True
    return False


def _mentions_other_sme(text: str, current_id: str) -> bool:
    cur = _SME_ID_RE.search(current_id or '')
    if not cur:
        return False
    cur_num = int(cur.group(1))
    return any(int(m.group(1)) != cur_num for m in _SME_ID_RE.finditer(text or ''))


def check_ai(out: dict[str, Any], data: dict[str, Any]) -> list[str]:
    """Lỗi cấu trúc (bắt buộc sửa) và cảnh báo số liệu lạ. Trả về (lỗi)."""
    errs: list[str] = []
    ranking = data['ranking']
    expected = [(p['ma_san_pham'], p['hang']) for p in ranking]
    got = [(p.get('ma_san_pham'), p.get('hang')) for p in out.get('xep_hang', [])]
    if got != expected:
        errs.append(f'xep_hang phải đúng thứ tự và đúng các gói của hệ thống: {expected}')
    if out.get('ket_luan_an_toan') != data['ket_luan_an_toan']:
        errs.append(f"ket_luan_an_toan phải là '{data['ket_luan_an_toan']}'")
    codes = {p['ma_san_pham'] for p in ranking}
    for g in out.get('giai_phap', []):
        if g.get('goi_muc_tieu') not in codes:
            errs.append(f"goi_muc_tieu '{g.get('goi_muc_tieu')}' không nằm trong ranking")
        action = str(g.get('hanh_dong', '') or '')
        if not _lever_allowed(action):
            errs.append(f"hanh_dong '{action}' không thuộc danh sách allowed_levers")
    if data['ket_luan_an_toan'] in ('khong_can_von', 'khong_nen_vay_thieu_hut_co_cau') and any(
        g.get('goi_muc_tieu') for g in out.get('giai_phap', [])
    ):
        errs.append('Không được đề xuất gói vay khi kết luận là không cần vay / không nên vay')
    report = out.get('bao_cao')
    sections = ('chat_luong_ho_so', 'dong_tien_va_nhu_cau', 'sang_loc_san_pham', 'phuong_an_va_rui_ro', 'checklist_hanh_dong')
    if not isinstance(report, dict) or any(not str(report.get(k, '')).strip() for k in sections):
        errs.append('bao_cao phải có đủ 5 mục: ' + ', '.join(sections))
    text = json.dumps(out, ensure_ascii=False)
    for phrase in find_forbidden_phrases(text):
        errs.append(f"Không được dùng cụm khẳng định chắc chắn: '{phrase}'")
    if data.get('sme_id') and _mentions_other_sme(text, str(data['sme_id'])):
        errs.append('Kết quả không được nhắc đến mã doanh nghiệp khác hồ sơ đang mở')
    allowed = _numbers(data)
    for raw in re.findall(r'\d[\d.,]*\d', text):
        digits = re.sub(r'[.,]', '', raw)
        if len(digits) >= 7 and int(digits) not in allowed:
            errs.append(f'Số {raw} không có trong dữ liệu của hệ thống')
    return errs


class MissingApiKey(RuntimeError):
    """Chưa có API key của nhà cung cấp AI."""


def active_model_name() -> str:
    """Return active LLM provider/model identifier for audit logging."""
    provider = os.getenv('LLM_PROVIDER', 'gemini').strip().lower()
    if provider == 'ollama':
        return f"ollama:{os.getenv('OLLAMA_MODEL', 'qwen3:8b').strip()}"
    return os.getenv('GEMINI_MODEL', 'gemini-3.5-flash').strip()


def _strip_think_tags(text: str) -> str:
    """Strip optional <think>...</think> reasoning blocks emitted by local reasoning models (e.g. Qwen3)."""
    return re.sub(r'<think>.*?</think>', '', text or '', flags=re.S | re.I).strip()


def _call_ollama(prompt: str) -> dict[str, Any]:
    """Call local Ollama server with deterministic JSON output (requires no paid API key)."""
    import httpx

    base_url = os.getenv('OLLAMA_URL', 'http://localhost:11434').rstrip('/')
    model = os.getenv('OLLAMA_MODEL', 'qwen3:8b').strip()
    timeout_s = float(os.getenv('OLLAMA_TIMEOUT_SECONDS', '120'))
    resp = httpx.post(
        f'{base_url}/api/generate',
        json={
            'model': model,
            'prompt': prompt,
            'format': 'json',
            'stream': False,
            'options': {'temperature': 0},
        },
        timeout=timeout_s,
    )
    resp.raise_for_status()
    raw = _strip_think_tags(str(resp.json().get('response', '')))
    return json.loads(raw)


def _call_model(prompt: str) -> dict[str, Any]:
    provider = os.getenv('LLM_PROVIDER', 'gemini').strip().lower()
    if provider == 'ollama':
        return _call_ollama(prompt)
    key = os.getenv('GEMINI_API_KEY')
    if not key:
        raise MissingApiKey('Chưa cấu hình GEMINI_API_KEY trên máy chủ (file .env).')
    try:  # nạp muộn: Core Engine và chatbot soạn sẵn vẫn chạy khi chưa cài google-genai
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise MissingApiKey('Chưa cài thư viện google-genai nên AI đang tắt.') from exc
    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=30_000))  # mili giây
    resp = client.models.generate_content(
        model=os.getenv('GEMINI_MODEL', 'gemini-3.5-flash'),
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type='application/json', temperature=0),
    )
    return json.loads(resp.text)


def _render_advisor_output(
    out: dict[str, Any],
    slots: dict[str, Any],
    policy_lits: set[str],
) -> tuple[dict[str, Any], list[str], list[int]]:
    """Render {{slot}} placeholders inside all narrative fields of advisor JSON and reject raw ungrounded numbers."""
    errs: list[str] = []
    computed: list[int] = []

    def r_str(val: Any) -> str:
        text, e, c = number_guard.render(str(val or ''), slots, policy_lits)
        errs.extend(e)
        computed.extend(c)
        return text

    rendered = dict(out)
    if 'tom_tat' in out:
        rendered['tom_tat'] = r_str(out.get('tom_tat'))
    if isinstance(out.get('bao_cao'), dict):
        rendered['bao_cao'] = {k: r_str(v) for k, v in out['bao_cao'].items()}
    if isinstance(out.get('xep_hang'), list):
        new_xh = []
        for item in out['xep_hang']:
            if not isinstance(item, dict):
                continue
            ni = dict(item)
            ni['nhan_xet'] = r_str(item.get('nhan_xet'))
            ni['rui_ro'] = r_str(item.get('rui_ro'))
            if isinstance(item.get('ly_do_bi_chan'), list):
                ni['ly_do_bi_chan'] = [r_str(x) for x in item['ly_do_bi_chan']]
            new_xh.append(ni)
        rendered['xep_hang'] = new_xh
    if isinstance(out.get('giai_phap'), list):
        new_gp = []
        for item in out['giai_phap']:
            if not isinstance(item, dict):
                continue
            ni = dict(item)
            if isinstance(item.get('ly_do_bi_chan_giai_quyet'), list):
                ni['ly_do_bi_chan_giai_quyet'] = [r_str(x) for x in item['ly_do_bi_chan_giai_quyet']]
            ni['dieu_kien_can_dat'] = r_str(item.get('dieu_kien_can_dat'))
            new_gp.append(ni)
        rendered['giai_phap'] = new_gp
    if isinstance(out.get('can_rm_xac_minh'), list):
        rendered['can_rm_xac_minh'] = [r_str(x) for x in out['can_rm_xac_minh']]
    return rendered, errs, computed


def _safe_audit(**kwargs: Any) -> None:
    try:
        log_ai_audit(**kwargs)
    except Exception:
        pass


def advise(
    sme_id: str,
    max_attempts: int = 2,
    db_path: Path | str = DEFAULT_DB_PATH,
    auto_seed: bool = True,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """`data`: bản chụp phương án đã được RM duyệt. Không truyền thì tính lại từ DB."""
    if data is None:
        data = build_ranking(sme_id, db_path=db_path, auto_seed=auto_seed)
    if data['ket_luan_an_toan'] == 'ho_so_chua_du':
        raise ValueError('Hồ sơ chưa đủ thông tin để xếp hạng gói vay. Vui lòng bổ sung hồ sơ trước.')
    engine_errors = check_ranking(data)
    if engine_errors:
        raise ValueError(f'Bảng xếp hạng lệch luật, không gọi AI: {engine_errors}')

    guardrails, reference = load_skill()
    payload = {**_strip_identifiers(data), 'allowed_levers': ALLOWED_LEVERS}
    slots = number_guard.build_slots(payload)
    policy_lits = number_guard.policy_literals(guardrails + reference)
    prompt = (
        PROMPT
        + '\nRÀO CHẮN BẮT BUỘC (analysis_skill/SKILL.md):\n' + guardrails
        + '\n\nTÀI LIỆU THAM CHIẾU (analysis_skill/references/error-codes.md):\n' + reference
        + '\n\nDỮ LIỆU:\n' + json.dumps(payload, ensure_ascii=False)
    )
    prompt_hash = hashlib.sha256(prompt.encode('utf-8')).hexdigest()[:16]
    model_name = active_model_name()
    started = time.monotonic()
    feedback = ''
    errs: list[str] = []
    for attempt in range(1, max_attempts + 1):
        try:
            raw_out = _call_model(prompt + feedback)
        except Exception as exc:
            _safe_audit(
                role='sme',
                component='advisor',
                status='ERROR',
                sme_id=sme_id,
                model=model_name,
                prompt_version=PROMPT_VERSION,
                prompt_hash=prompt_hash,
                attempts=attempt,
                latency_ms=int((time.monotonic() - started) * 1000),
                error_summary=f'{type(exc).__name__}: {exc}',
                db_path=db_path,
            )
            raise
        rendered_out, render_errs, computed = _render_advisor_output(
            raw_out if isinstance(raw_out, dict) else {},
            slots,
            policy_lits,
        )
        check_data = {**data, '_computed_numbers': computed, 'sme_id': data.get('sme_id') or sme_id}
        errs = render_errs + check_ai(rendered_out, check_data)
        if not errs:
            _safe_audit(
                role='sme',
                component='advisor',
                status='OK',
                sme_id=sme_id,
                model=model_name,
                prompt_version=PROMPT_VERSION,
                prompt_hash=prompt_hash,
                attempts=attempt,
                latency_ms=int((time.monotonic() - started) * 1000),
                db_path=db_path,
            )
            return {'sme_id': sme_id, 'engine': data, 'ai': rendered_out, 'ai_check': 'OK', 'attempts': attempt}
        feedback = (
            '\n\nLẦN TRƯỚC BỊ TỪ CHỐI VÌ: ' + '; '.join(errs[:8])
            + f'\nMột số tên giá trị hợp lệ: {number_guard.slot_hint(slots)}.\nHãy sửa và trả lại JSON.'
        )
    _safe_audit(
        role='sme',
        component='advisor',
        status='REJECTED',
        sme_id=sme_id,
        model=model_name,
        prompt_version=PROMPT_VERSION,
        prompt_hash=prompt_hash,
        attempts=max_attempts,
        latency_ms=int((time.monotonic() - started) * 1000),
        error_summary='; '.join(errs[:5]),
        db_path=db_path,
    )
    return {'sme_id': sme_id, 'engine': data, 'ai': None, 'ai_check': 'REJECTED', 'ai_errors': errs}


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(advise(sys.argv[1]), ensure_ascii=False, indent=2))
