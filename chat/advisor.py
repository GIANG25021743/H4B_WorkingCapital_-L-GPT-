"""AI giải thích bảng xếp hạng gói vay của 1 SME và đề xuất giải pháp khi chưa có phương án an toàn.

Thứ hạng, điểm, số tiền do engine/ranking.py tính. AI chỉ diễn giải, không được đổi thứ hạng hay bịa số.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import chat.number_guard as number_guard
from core.ranking import build_ranking, check_ranking
from storage.db import DEFAULT_DB_PATH

try:  # python-dotenv là tùy chọn: thiếu thì đọc biến môi trường như bình thường
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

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
2. Chỉ dùng số liệu có trong dữ liệu. Không tự tính tổng, tỷ lệ hay số mới. Khi nêu số tiền, chép nguyên số VND trong dữ liệu.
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
    if data['ket_luan_an_toan'] in ('khong_can_von', 'khong_nen_vay_thieu_hut_co_cau') and any(
        g.get('goi_muc_tieu') for g in out.get('giai_phap', [])
    ):
        errs.append('Không được đề xuất gói vay khi kết luận là không cần vay / không nên vay')
    report = out.get('bao_cao')
    sections = ('chat_luong_ho_so', 'dong_tien_va_nhu_cau', 'sang_loc_san_pham', 'phuong_an_va_rui_ro', 'checklist_hanh_dong')
    if not isinstance(report, dict) or any(not str(report.get(k, '')).strip() for k in sections):
        errs.append('bao_cao phải có đủ 5 mục: ' + ', '.join(sections))
    text = json.dumps(out, ensure_ascii=False)
    lowered = text.lower()
    for phrase in FORBIDDEN_PHRASES:
        for m in re.finditer(re.escape(phrase), lowered):
            before = lowered[max(0, m.start() - 25):m.start()]
            if not re.search(r'không|chưa|chẳng', before):  # câu phủ định ("chưa được duyệt") hợp lệ
                errs.append(f"Không được dùng cụm khẳng định chắc chắn: '{phrase}'")
                break
    allowed = _numbers(data)
    for raw in re.findall(r'\d[\d.,]*\d', text):
        digits = re.sub(r'[.,]', '', raw)
        if len(digits) >= 7 and int(digits) not in allowed:
            errs.append(f'Số {raw} không có trong dữ liệu của hệ thống')
    return errs


class MissingApiKey(RuntimeError):
    """Chưa có API key của nhà cung cấp AI."""


def _call_model(prompt: str) -> dict[str, Any]:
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
    prompt = (
        PROMPT
        + '\nRÀO CHẮN BẮT BUỘC (analysis_skill/SKILL.md):\n' + guardrails
        + '\n\nTÀI LIỆU THAM CHIẾU (analysis_skill/references/error-codes.md):\n' + reference
        + '\n\nDỮ LIỆU:\n' + json.dumps(payload, ensure_ascii=False)
    )
    feedback = ''
    for attempt in range(1, max_attempts + 1):
        out = _call_model(prompt + feedback)
        errs = check_ai(out, data)
        if not errs:
            return {'sme_id': sme_id, 'engine': data, 'ai': out, 'ai_check': 'OK', 'attempts': attempt}
        feedback = '\n\nLẦN TRƯỚC BỊ TỪ CHỐI VÌ: ' + '; '.join(errs) + '\nHãy sửa và trả lại JSON.'
    return {'sme_id': sme_id, 'engine': data, 'ai': None, 'ai_check': 'REJECTED', 'ai_errors': errs}


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(advise(sys.argv[1]), ensure_ascii=False, indent=2))
