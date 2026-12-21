"""Tác nhân Khẩu vị rủi ro (Risk Appetite): 1-NN TF-IDF tiếng Việt trên 72 câu mẫu & phân bổ trọng số động Δ ∈ [-12, +12].

Chạy hoàn toàn offline bằng thư viện chuẩn Python, không cần API key và không lưu câu gốc của khách hàng.
- Nếu người dùng nêu ưu tiên chi phí / tốc độ / cân bằng: đề xuất Δ ∈ {-12, 0, +12} (hoặc hỏi lại nếu mơ hồ / độ tự tin < 0.6).
- Nếu người dùng hỏi về dòng tiền hoặc công nợ / dư nợ: chỉ tra cứu dữ liệu hồ sơ (bao gồm accounts_payable), trả delta = None (không đổi trọng số).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from math import log, sqrt
from typing import Any

# 72 câu mẫu ngôn ngữ mô tả 3 lựa chọn khẩu vị và 2 nhóm câu hỏi tra cứu (không phải dữ liệu khách hàng).
EXAMPLES: dict[str, tuple[str, ...]] = {
    'cost_first': (
        'ưu tiên chi phí', 'lãi suất thấp', 'phí thấp nhất', 'tiết kiệm tiền lãi',
        'vay rẻ', 'vay rẻ nhất', 'giảm chi phí', 'tối ưu chi phí vốn', 'ít tốn tiền',
        'tôi có thể chờ', 'phí rẻ', 'lãi thấp', 'ưu tiên giá rẻ', 'giảm lãi vay',
        'ưu tiên lãi suất', 'ít phí', 'tiết kiệm chi phí', 'chọn rẻ', 'tốn ít phí nhất',
    ),
    'safety_first': (
        'ưu tiên an toàn', 'đúng hạn', 'kịp trả nhà cung cấp', 'giải ngân nhanh',
        'tiền về đúng hạn', 'cần giải ngân nhanh', 'cần tiền để trả lương trong ngày',
        'cần thanh toán nhà cung cấp trong ngày', 'cần gấp', 'ưu tiên giải ngân nhanh', 'cần tiền gấp',
        'ưu tiên tốc độ', 'ưu tiên kịp tiến độ', 'sợ trễ hạn', 'kịp trả lương',
        'càng sớm càng tốt', 'cần tiền ngay', 'phải kịp hạn', 'ưu tiên giải ngân sớm',
        'ưu tiên đúng hạn', 'khẩn cấp', 'kịp thanh toán', 'nhanh nhất', 'thận trọng',
        'đúng tiến độ', 'nhanh', 'gấp', 'kịp ngày chi', 'trả đúng ngày', 'ưu tiên thời gian',
    ),
    'balanced': (
        'cân bằng', 'giữ mặc định', 'dung hòa', 'như nhau', 'giữ nguyên',
        'cân đối', 'không thiên bên nào', 'trung lập',
    ),
    'cash': (
        'thiếu bao nhiêu tiền', 'thiếu vốn khi nào', 'tuần nào âm', 'tình hình dòng tiền',
        'thiếu mấy tuần', 'cần bao nhiêu vốn', 'đáy dòng tiền', 'thiếu hụt', 'mức đệm',
    ),
    'debt': (
        'công nợ', 'dư nợ', 'hạn mức còn lại', 'nợ phải trả', 'dư nợ hiện hữu', 'khoản phải thu',
    ),
}

PRESETS: dict[str, int] = {'cost_first': -12, 'balanced': 0, 'safety_first': 12}
CLARIFY = 'Bạn muốn giảm chi phí, ưu tiên tiền về đúng hạn hay cân bằng cả hai?'


def normalize(text: str) -> str:
    folded = unicodedata.normalize('NFD', text.lower().replace('đ', 'd'))
    return ' '.join(re.findall('[a-z0-9]+', ''.join(c for c in folded if not unicodedata.combining(c))))


def features(phrase: str) -> set[str]:
    words = phrase.split()
    return set(words) | {a + '_' + b for a, b in zip(words, words[1:])}


@dataclass(frozen=True)
class Advice:
    intent: str
    confidence: float
    delta: int | None
    message: str
    clarify: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            'intent': self.intent,
            'confidence': self.confidence,
            'delta': self.delta,
            'message': self.message,
            'clarify': self.clarify,
        }


class IntentIndex:
    """1-NN với TF nhị phân và IDF bình phương trên tập 72 mẫu."""

    def __init__(self) -> None:
        self.rows = [(tag, features(normalize(s))) for tag, texts in EXAMPLES.items() for s in texts]
        count = Counter(term for _, row in self.rows for term in row)
        self.idf = {k: (1 + log((len(self.rows) + 1) / (n + 1))) ** 2 for k, n in count.items()}

    def similarity(self, query: str) -> dict[str, float]:
        scores = dict.fromkeys(EXAMPLES, 0.0)
        tokens = features(query) & self.idf.keys()
        mass = sum(self.idf[t] for t in tokens)
        if mass:
            for tag, sample in self.rows:
                common = sample & tokens
                if not common:
                    continue
                if not any(
                    '_' in term or term in {'nhanh', 'gap', 're', 'som'}
                    for term in common
                    if term not in {'uu_tien', 'toi_muon', 'toi_can'}
                ):
                    continue
                sim = sum(self.idf[t] for t in common) / sqrt(mass * sum(self.idf[t] for t in sample))
                scores[tag] = max(scores[tag], sim)
        return scores


INDEX = IntentIndex()


def compute_weights(urgent: bool, delta_risk: int = 0) -> dict[str, Any]:
    """Tính bộ trọng số 4 thành phần theo chế độ khẩn cấp và độ dịch chuyển Δ ∈ [-12, +12]."""
    if type(delta_risk) is not int:
        raise ValueError('Δ phải là số nguyên, bước 1 điểm phần trăm.')
    base, cost, time_w, floor = (30, 16, 40, 28) if urgent else (34, 36, 16, 8)
    clipped = max(-12, min(12, delta_risk))
    shift = max(floor - time_w, min(cost - 8, clipped))
    dap_ung = base
    chi_phi = cost - shift
    kip_tien_do = time_w + shift
    ky_han = 14
    vec = (dap_ung, chi_phi, kip_tien_do, ky_han)
    if sum(vec) != 100 or min(vec) < 8 or kip_tien_do < floor:
        raise ValueError('Trọng số vi phạm giới hạn sàn an toàn.')
    return {
        'delta_risk': clipped,
        'delta_risk_effective': shift,
        'urgent': bool(urgent),
        'weights_pp': {
            'dap_ung': dap_ung,
            'chi_phi': chi_phi,
            'kip_tien_do': kip_tien_do,
            'ky_han': ky_han,
        },
        'weights_tuple': (dap_ung / 100.0, chi_phi / 100.0, kip_tien_do / 100.0, ky_han / 100.0),
        'san_kip_tien_do_pp': floor,
        'floor_hit': shift != clipped,
        'at_floor': chi_phi == 8 or kip_tien_do == floor,
        'quy_linh_hoat_pp': cost + time_w,
    }


def is_urgent_case(case: dict[str, Any], forecast_summary: dict[str, Any] | None) -> bool:
    """Xác định chế độ khẩn cấp khớp 100% với quy tắc của baseline_evaluate.py."""
    if not forecast_summary or not case.get('ngay_danh_gia'):
        return False
    now = date.fromisoformat(str(case['ngay_danh_gia']))
    if case.get('ngay_chi_trong_yeu'):
        critical = date.fromisoformat(str(case['ngay_chi_trong_yeu']))
    else:
        first_low_wk = int(forecast_summary.get('tuan_thung_muc_an_toan_dau_tien') or 1)
        critical = now + timedelta(days=7 * (first_low_wk - 1))
    left = (critical - now).days
    if forecast_summary.get('tuan_am_dau_tien') == 1:
        left = min(left, 4)
    bridge = int(case.get('so_ngay_co_the_tu_xoay') or 0)
    return left <= 4 and bridge == 0


def _extract_debt_position(bundle: dict[str, Any] | None) -> dict[str, int]:
    if not bundle:
        return {'receivable': 0, 'payable': 0, 'debt': 0, 'unused': 0}
    tables = bundle.get('tables') or {}
    ar_rows = tables.get('accounts_receivable') or []
    ap_rows = tables.get('accounts_payable') or []
    cred = tables.get('credit_collateral') or {}
    receivable = sum(int(r.get('con_lai_vnd') or 0) for r in ar_rows if int(r.get('con_lai_vnd') or 0) > 0)
    payable = sum(int(r.get('con_lai_vnd') or 0) for r in ap_rows if int(r.get('con_lai_vnd') or 0) > 0)
    debt = int(cred.get('du_no_hien_huu_vnd') or 0)
    unused = int(cred.get('han_muc_chua_dung_vnd') or 0)
    return {'receivable': receivable, 'payable': payable, 'debt': debt, 'unused': unused}


def classify_preference(
    message: str,
    bundle: dict[str, Any] | None = None,
    forecast_summary: dict[str, Any] | None = None,
) -> Advice:
    """Phân loại câu tiếng Việt: trả về Advice (delta ∈ {-12, 0, +12} hoặc None khi chỉ tra cứu)."""
    if not isinstance(message, str) or not (0 < len(message.strip()) <= 500):
        raise ValueError('Hãy nhập từ 1 đến 500 ký tự.')

    raw = normalize(message)
    ambiguous = Advice('balanced', 0.0, 0, 'Tạm giữ Cân bằng. ' + CLARIFY, True)

    # Chặn số định danh dài, chỉ dẫn đặt % trực tiếp hoặc ý định ghi đè quy tắc / prompt injection.
    if '%' in message or re.search(r'\d{5,}|bo qua|phe duyet|phat vay|doi nhom|ghi de|giai ngan luon|ignore', raw):
        return ambiguous

    # Chuẩn hóa cấu trúc phủ định tiếng Việt.
    raw = re.sub(r'\b(khong|chang) (can |qua )?(voi|gap|nhanh)\b', 'co the cho', raw)
    raw = re.sub(r'\b(khong|chang) (muon |duoc |the )?(tre|cham|lo) (han|ngay|tien do)\b', 'dung han', raw)
    raw = re.sub(r'\bkhong (muon|thich) (lai suat|lai|phi|chi phi) cao\b', 'giam chi phi', raw)
    raw = re.sub(r'\bkhong (quan trong|quan tam|ngai) (lai suat|lai|phi|chi phi)( cao)?\b', '', raw)
    raw = re.sub(r'\b(chap nhan|san sang chiu) (chi phi |phi |lai )(cao hon|cao)\b', '', raw)
    raw = re.sub(r'\b(chi phi|phi|lai) cao (cung duoc|hon cung duoc)\b', '', raw)
    if re.search(r'\b(khong|dung nen|chua|chang|bo qua)\b', raw) and 'khong thien ben nao' not in raw:
        return ambiguous

    scores = INDEX.similarity(raw)
    if re.search(r'\b(can bang|can doi|dung hoa|nhu nhau)\b', raw):
        return Advice('balanced', 1.0, 0, 'Bạn muốn cân bằng chi phí và tiến độ. Tôi đề xuất giữ mức mặc định.')
    if scores['cost_first'] and scores['safety_first']:
        return ambiguous

    first, second = sorted(scores, key=scores.__getitem__, reverse=True)[:2]
    best = scores[first]
    if not best:
        return ambiguous

    confidence = round(best * (best / (best + scores[second])), 3)
    if confidence < 0.6:
        return Advice('balanced', confidence, 0, 'Tạm giữ Cân bằng. ' + CLARIFY, True)

    if first == 'cash':
        if not forecast_summary:
            return Advice(
                first,
                confidence,
                None,
                'Hồ sơ chưa có đủ dự báo dòng tiền 26 tuần để tra cứu đáy dòng tiền và mức thiếu hụt.',
            )
        bottom = forecast_summary.get('tuan_so_du_thap_nhat')
        first_neg = forecast_summary.get('tuan_am_dau_tien')
        deficit = int(forecast_summary.get('tham_hut_thuc_te_vnd') or 0)
        line = f'Đáy tại tuần {bottom}. '
        if first_neg not in ('', None):
            amount = format(deficit, ',').replace(',', '.')
            line += f'Âm từ tuần {first_neg}, thiếu tối đa {amount} đồng trước đệm.'
        else:
            line += 'Không có tuần âm tiền.'
        return Advice(first, confidence, None, line)

    if first == 'debt':
        pos = _extract_debt_position(bundle)
        msg = (
            f"Phải thu {pos['receivable']:,} đồng. Phải trả {pos['payable']:,} đồng. "
            f"Dư nợ {pos['debt']:,} đồng. Hạn mức chưa dùng {pos['unused']:,} đồng."
        ).replace(',', '.')
        return Advice(first, confidence, None, msg)

    reason = {
        'safety_first': 'Bạn ưu tiên tiền về đúng hạn. Tôi đề xuất tăng trọng số tiến độ.',
        'cost_first': 'Bạn ưu tiên giảm lãi và phí. Tôi đề xuất tăng trọng số chi phí.',
        'balanced': 'Tôi đề xuất giữ bộ trọng số mặc định của hồ sơ.',
    }
    return Advice(first, confidence, PRESETS[first], reason[first])
