"""Tách tham số giả định (what-if) từ câu hỏi: AI chỉ chép con số người dùng nói và chọn phép tính, code tự tính kết quả.

Trước đây AI phải tự cộng, trừ, nhân theo số hiện tại để đưa ra giá trị mục tiêu, nghĩa là AI làm toán. Ở đây AI trả danh sách
`changes`; mỗi phần tử gồm chỉ tiêu, phép tính (set, add, sub, scale_pct) và con số người dùng đã nói. Hàm `resolve_changes` lấy số
hiện tại từ hồ sơ và tính giá trị mới bằng Decimal, rồi trả `overrides` đúng định dạng của whatif.apply_overrides.

Rào chắn: mọi con số AI đưa ra (số tiền, phần trăm, số tuần) phải xuất hiện trong câu hỏi của người dùng, kể cả dạng đã đổi
đơn vị ("3 tỷ" = 3000000000, "2 tỷ rưỡi" = 2500000000). Số không truy được về câu hỏi thì cả danh sách bị bác và người gọi quay về
bộ tách bằng regex (whatif.parse_whatif_from_text).
"""
from __future__ import annotations

import json
import logging
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable

import scenarios.whatif as whatif

PROMPT_VERSION = '3.1.0'
MAX_CHANGES = 8
UNITS = {'tỷ': 10**9, 'tỉ': 10**9, 'ty': 10**9, 'triệu': 10**6, 'trieu': 10**6, 'tr': 10**6, 'nghìn': 10**3, 'ngàn': 10**3, 'k': 10**3}
UNIT_RE = '|'.join(sorted(UNITS, key=len, reverse=True))
NUM_RE = r'\d(?:[\d.,]*\d)?'
# Chỉ tiêu dạng chọn: không có phép tính, giá trị do bộ kiểm tra của whatif.apply_overrides ràng buộc.
CATEGORICAL_KINDS = {'bool01', 'scope', 'collateral_type', 'cic', 'iso_date', 'str'}
RATIO_KINDS = {'ratio', 'ratio_nonneg'}
OPS = {'set', 'add', 'sub', 'scale_pct'}

CHANGES_PROMPT = """Bạn tách các thay đổi giả định (what-if) từ câu hỏi của người dùng để hệ thống tự tính lại.
QUAN TRỌNG: KHÔNG tự cộng, trừ, nhân, chia và KHÔNG tự đổi số theo số liệu hiện tại. Chỉ chép con số người dùng đã nói; hệ thống sẽ áp dụng phép tính lên số hiện tại.
Chỉ trả JSON {"changes": [...]}. Nếu câu hỏi không nêu thay đổi cụ thể, trả {"changes": []}.
Mỗi phần tử có một trong ba dạng:
1. Thay đổi một chỉ tiêu hồ sơ: {"field": <tên chỉ tiêu>, "op": "set"|"add"|"sub"|"scale_pct", "value": <số>}
   - set: đặt đúng bằng giá trị. add / sub: cộng / trừ giá trị vào số hiện tại. scale_pct: tăng (value > 0) hoặc giảm (value < 0) theo phần trăm.
   - Tiền: số nguyên đồng đúng như người dùng nói (1 tỷ = 1000000000, 1 triệu = 1000000). Tỷ lệ (biên lợi nhuận, chi phí/doanh thu, lãi suất): số phần trăm như người dùng nói (25 nghĩa là 25%).
   - Chỉ tiêu dạng chọn (phạm vi tư vấn, loại tài sản bảo đảm, cờ có/không, nhóm CIC, ngày): chỉ dùng op "set".
2. Thay đổi thu hoặc chi của nhiều tuần theo phần trăm: {"weekly": "thu"|"chi", "pct": <số có dấu, âm là giảm>, "weeks": [<số tuần>]} (bỏ "weeks" nếu áp dụng cả 26 tuần).
3. Thay đổi thu hoặc chi của MỘT tuần: {"week": <số tuần>, "target": "thu"|"chi", "op": "set"|"add"|"sub", "value": <số tiền đồng>}
4. Kịch bản khoản vay, lãi/phí, thu/chi chậm: {"scenario": "tra_cham_ngay"|"gian_han_ncc_ngay"|"lai_suat_delta_pt"|"phi_khoan_vay_delta_pt"|"so_tien_vay_vnd"|"ky_han_vay_ngay"|"ngay_giai_ngan"|"ngay_tra_no", "value": <số hoặc ngày YYYY-MM-DD>}
   - tra_cham_ngay / gian_han_ncc_ngay: số ngày khách trả chậm / giãn thanh toán nhà cung cấp (dương).
   - lai_suat_delta_pt / phi_khoan_vay_delta_pt: lãi suất / phí đổi bao nhiêu điểm phần trăm, có dấu (giảm 1% là -1).
   - so_tien_vay_vnd: số tiền muốn vay (đồng). ky_han_vay_ngay: kỳ hạn vay (số ngày).
   - ngay_giai_ngan / ngay_tra_no: ngày YYYY-MM-DD.
"""


def field_catalog() -> str:
    lines = []
    for name, (_, kind, label) in whatif.FIELD_SPECS.items():
        extra = ''
        if kind == 'scope':
            extra = ' (giá trị: ' + '|'.join(sorted(whatif.VALID_SCOPE)) + ')'
        elif kind == 'collateral_type':
            extra = ' (giá trị: ' + '|'.join(sorted(whatif.VALID_COLLATERAL)) + ')'
        elif kind == 'bool01':
            extra = ' (giá trị: 0|1)'
        elif kind == 'cic':
            extra = ' (giá trị: 1 đến 5)'
        elif kind == 'iso_date':
            extra = ' (giá trị: YYYY-MM-DD)'
        lines.append(f'- {name}: {label}{extra}')
    return '\n'.join(lines)


def _num(tok: str) -> Decimal | None:
    tok = tok.strip()
    if re.fullmatch(r'\d{1,3}(?:\.\d{3})+', tok):
        tok = tok.replace('.', '')
    elif re.fullmatch(r'\d{1,3}(?:,\d{3})+', tok):
        tok = tok.replace(',', '')
    else:
        tok = tok.replace(',', '.')
    try:
        return Decimal(tok)
    except InvalidOperation:
        return None


def user_numbers(text: str) -> set[Decimal]:
    """Mọi con số người dùng đã nói: số rời, số kèm đơn vị tiền ("3 tỷ", "500 triệu", "2 tỷ rưỡi"), tiền ghép ("2 tỷ 500 triệu")."""
    text = (text or '').lower()
    out: set[Decimal] = set()
    for m in re.finditer(NUM_RE, text):
        n = _num(m.group())
        if n is not None:
            out.add(abs(n))
    for m in re.finditer(rf'({NUM_RE})\s*({UNIT_RE})\b(\s*rưỡi)?', text):
        n = _num(m.group(1))
        if n is not None:
            mult = Decimal(UNITS[m.group(2)])
            out.add(n * mult + (mult / 2 if m.group(3) else Decimal(0)))
    for m in re.finditer(rf'({NUM_RE})\s*(?:tỷ|tỉ|ty)\s*({NUM_RE})\s*(?:triệu|trieu|tr)\b', text):
        a, b = _num(m.group(1)), _num(m.group(2))
        if a is not None and b is not None:
            out.add(a * 10**9 + b * 10**6)
    return out


def _as_decimal(v: Any, what: str) -> Decimal:
    if isinstance(v, bool):
        raise ValueError(f'{what}: giá trị phải là số')
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    if isinstance(v, str) and re.fullmatch(r'-?\d+(?:\.\d+)?', v.strip()):
        return Decimal(v.strip())
    raise ValueError(f'{what}: giá trị phải là số')


def _traceable(v: Decimal, known: set[Decimal], what: str) -> None:
    if abs(v) not in known:
        raise ValueError(f'{what}: số {v} không có trong câu hỏi của người dùng')


def _cur(case: dict[str, Any], field: str) -> Decimal:
    raw = case.get(field)
    if raw in (None, ''):
        raise ValueError(f'{field}: hồ sơ chưa có giá trị hiện tại để cộng, trừ hoặc tăng giảm theo phần trăm')
    return _as_decimal(raw, field)


def resolve_changes(changes: Any, question: str, current_case: dict[str, Any]) -> dict[str, Any]:
    """Đổi danh sách `changes` của AI thành `overrides` cho whatif.apply_overrides. Phép tính do code thực hiện. Lỗi: ValueError."""
    if not isinstance(changes, list) or not changes:
        raise ValueError('changes phải là danh sách không rỗng')
    if len(changes) > MAX_CHANGES:
        raise ValueError(f'tối đa {MAX_CHANGES} thay đổi')
    known = user_numbers(question)
    overrides: dict[str, Any] = {}
    weekly: dict[str, Any] = {}
    weekly_weeks: list[int] | None = None
    week_items: dict[int, dict[str, Any]] = {}

    for ch in changes:
        if not isinstance(ch, dict):
            raise ValueError('mỗi thay đổi phải là một đối tượng')
        if 'field' in ch:
            field = str(ch['field'])
            if field not in whatif.FIELD_SPECS:
                raise ValueError(f'chỉ tiêu không hợp lệ: {field}')
            if field in overrides:
                raise ValueError(f'{field}: khai báo hai lần')
            kind = whatif.FIELD_SPECS[field][1]
            op = str(ch.get('op', ''))
            if op not in OPS:
                raise ValueError(f'{field}: phép tính không hợp lệ: {op}')
            if kind in CATEGORICAL_KINDS:
                if op != 'set':
                    raise ValueError(f'{field}: chỉ tiêu dạng chọn chỉ dùng op "set"')
                overrides[field] = ch.get('value')
                continue
            v = _as_decimal(ch.get('value'), field)
            _traceable(v, known, field)
            if kind in RATIO_KINDS:
                pts = v / 100  # người dùng nói theo phần trăm; hồ sơ lưu tỷ lệ 0..1
                if op == 'set':
                    new = pts
                elif op == 'scale_pct':
                    new = _cur(current_case, field) * (1 + v / 100)
                else:
                    new = _cur(current_case, field) + (pts if op == 'add' else -pts)
                overrides[field] = float(new)
            else:
                if op == 'set':
                    new = v
                elif op == 'scale_pct':
                    new = _cur(current_case, field) * (1 + v / 100)
                else:
                    new = _cur(current_case, field) + (v if op == 'add' else -v)
                overrides[field] = float(new) if kind == 'float_nonneg' else int(new.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        elif 'weekly' in ch:
            side = str(ch['weekly'])
            if side not in ('thu', 'chi'):
                raise ValueError('weekly phải là "thu" hoặc "chi"')
            key = f'{side}_pct_change'
            if key in weekly:
                raise ValueError(f'{key}: khai báo hai lần')
            pct = _as_decimal(ch.get('pct'), key)
            _traceable(pct, known, key)
            weeks = ch.get('weeks')
            wk_list: list[int] | None = None
            if weeks:
                if not isinstance(weeks, list):
                    raise ValueError('weeks phải là danh sách số tuần')
                wk_list = []
                for w in weeks:
                    wd = _as_decimal(w, 'weeks')
                    _traceable(wd, known, 'weeks')
                    wk_list.append(int(wd))
            if weekly and wk_list != weekly_weeks:
                raise ValueError('thu và chi theo phần trăm phải áp dụng cùng một nhóm tuần')
            weekly[key] = float(pct / 100)
            weekly_weeks = wk_list
        elif 'week' in ch:
            wk_dec = _as_decimal(ch['week'], 'week')
            _traceable(wk_dec, known, 'week')
            wk = int(wk_dec)
            side = str(ch.get('target', ''))
            op = str(ch.get('op', ''))
            if side not in ('thu', 'chi') or op not in ('set', 'add', 'sub'):
                raise ValueError('thay đổi theo tuần cần target thu|chi và op set|add|sub')
            v = _as_decimal(ch.get('value'), f'tuần {wk}')
            _traceable(v, known, f'tuần {wk}')
            item = week_items.setdefault(wk, {'tuan': wk})
            if any(k.startswith(side) for k in item if k != 'tuan'):
                raise ValueError(f'tuần {wk}: {side} khai báo hai lần')
            if op == 'set':
                item[f'{side}_ky_vong_vnd'] = int(v)
            else:
                item[f'{side}_delta_vnd'] = int(v if op == 'add' else -v)
        elif 'scenario' in ch:
            name = str(ch['scenario'])
            valid_scenarios = {
                'tra_cham_ngay', 'gian_han_ncc_ngay', 'lai_suat_delta_pt', 'phi_khoan_vay_delta_pt',
                'so_tien_vay_vnd', 'ky_han_vay_ngay', 'ngay_giai_ngan', 'ngay_tra_no',
            }
            if name not in valid_scenarios:
                raise ValueError(f'kịch bản không hợp lệ: {name}')
            if name in overrides:
                raise ValueError(f'{name}: khai báo hai lần')
            if name in ('ngay_giai_ngan', 'ngay_tra_no'):
                overrides[name] = str(ch.get('value') or '').strip()
            else:
                v = _as_decimal(ch.get('value'), name)
                _traceable(v, known, name)
                if name in ('tra_cham_ngay', 'gian_han_ncc_ngay', 'so_tien_vay_vnd', 'ky_han_vay_ngay'):
                    overrides[name] = int(v)
                else:
                    overrides[name] = float(v)
        else:
            raise ValueError('thay đổi phải có field, weekly, week hoặc scenario')

    if weekly or week_items:
        wa: dict[str, Any] = dict(weekly)
        if weekly_weeks:
            wa['weeks'] = weekly_weeks
        if week_items:
            wa['week_overrides'] = list(week_items.values())
        overrides['weekly_adjustments'] = wa
    return overrides


def extract_overrides(
    question: str,
    current_case: dict[str, Any],
    context: dict[str, Any],
    history_text: str,
    call_model: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    """Một lượt gọi AI để tách `changes`, rồi code tính `overrides`. Trả {} nếu không tách được hoặc có số không truy được về câu hỏi.

    Ngoại lệ của call_model (thiếu khóa, lỗi mạng) được ném ra cho người gọi xử lý; chỉ lỗi nội dung (changes sai) trả {}.
    """
    prompt = (
        CHANGES_PROMPT
        + '\nDANH SÁCH CHỈ TIÊU:\n' + field_catalog()
        + '\n\nSỐ LIỆU HIỆN TẠI (chỉ để hiểu ngữ cảnh, KHÔNG dùng để tính):\n' + json.dumps(context, ensure_ascii=False)
        + ('\n\nLỊCH SỬ TRÒ CHUYỆN GẦN ĐÂY:\n' + history_text if history_text else '')
        + '\n\nCÂU HỎI CỦA NGƯỜI DÙNG: ' + question
    )
    out = call_model(prompt)
    changes = out.get('changes') if isinstance(out, dict) else None
    if not changes:
        return {}
    try:
        return resolve_changes(changes, question, current_case)
    except (ValueError, KeyError, TypeError) as exc:
        logging.getLogger(__name__).warning('what-if: bỏ kết quả tách của AI (%s)', exc)
        return {}
