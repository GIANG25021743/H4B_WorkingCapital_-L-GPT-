"""Nhận diện ý định theo ngữ nghĩa bằng embedding cục bộ, dùng chung cho chatbot RM và chatbot SME.

Mỗi ý định có một danh sách câu mẫu (analysis_skill/intents/<scope>.json). Câu hỏi của người dùng được đổi thành vector rồi so cosine
với mọi câu mẫu; điểm của một ý định là điểm cao nhất trong các câu mẫu của nó. Bộ định tuyến chỉ trả lời "người dùng đang hỏi loại
gì", không tính số và không đọc dữ liệu hồ sơ. Số liệu vẫn do các hàm tất định và number_guard xử lý như trước.

Kết quả (Verdict.status):
- match: đủ tin cậy, người gọi chạy nhánh tương ứng.
- out_of_scope: gần nhất với nhóm câu ngoài phạm vi.
- ambiguous: có ứng viên nhưng chưa chắc, người gọi hỏi lại hoặc chuyển cho AI.
- unknown: không giống câu mẫu nào, người gọi giữ hành vi cũ.

Nếu thư viện hoặc mô hình không dùng được, get_router() trả None và chatbot chạy như trước khi có bộ định tuyến này.
Tắt hẳn bằng biến môi trường SEMANTIC_ROUTER=off.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

try:
    import numpy as np
except ImportError:  # chạy không có numpy thì tắt bộ định tuyến, chatbot dùng quy tắc cũ
    np = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parent.parent
INTENT_DIR = ROOT / 'analysis_skill' / 'intents'
CACHE_DIR = Path(os.getenv('SEMANTIC_CACHE_DIR') or ROOT / '.semantic_cache')
DEFAULT_MODEL = 'sentence-transformers/paraphrase-multilingual-mpnet-base-v2'  # ~1 GB; nhẹ hơn: paraphrase-multilingual-MiniLM-L12-v2 (~0.2 GB, kém chính xác hơn)

# Ngưỡng chọn bằng tests/semantic_eval.json với mô hình mặc định (mpnet). Đổi mô hình thì chạy lại đánh giá. Có thể ghi đè bằng biến môi trường.
MATCH_SCORE = float(os.getenv('SEMANTIC_MATCH_SCORE', '0.72'))
MATCH_MARGIN = float(os.getenv('SEMANTIC_MATCH_MARGIN', '0.05'))
OOS_SCORE = float(os.getenv('SEMANTIC_OOS_SCORE', '0.60'))
AMBIGUOUS_SCORE = float(os.getenv('SEMANTIC_AMBIGUOUS_SCORE', '0.50'))
RETRY_AFTER_SECONDS = 300

log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...


def strip_accents(text: str) -> str:
    """Bỏ dấu tiếng Việt để người dùng gõ không dấu vẫn khớp ("co nen duyet khong")."""
    t = text.replace('đ', 'd').replace('Đ', 'D')
    return ''.join(c for c in unicodedata.normalize('NFD', t) if unicodedata.category(c) != 'Mn')


def _normalize(text: str) -> str:
    return re.sub(r'\s+', ' ', text.strip().lower())


def _variants(text: str) -> list[str]:
    """Câu mẫu và bản không dấu của nó (nếu khác)."""
    n = _normalize(text)
    plain = strip_accents(n)
    return [n] if plain == n else [n, plain]


class FastEmbedder:
    """Mô hình chạy cục bộ qua fastembed (ONNX). Tải mô hình lần đầu cần mạng, các lần sau đọc từ thư mục cache."""

    def __init__(self, model: str | None = None) -> None:
        os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')
        from fastembed import TextEmbedding

        self.name = model or os.getenv('SEMANTIC_MODEL') or DEFAULT_MODEL
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        self._model = TextEmbedding(self.name, cache_dir=str(CACHE_DIR / 'models'))
        self._lock = threading.Lock()

    def embed(self, texts: list[str]) -> np.ndarray:
        with self._lock:
            vecs = np.array(list(self._model.embed(texts)), dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return vecs / np.maximum(norms, 1e-9)


@dataclass
class Intent:
    id: str
    kind: str
    canonical: str
    examples: list[str]


@dataclass
class Verdict:
    status: str  # match | out_of_scope | ambiguous | unknown
    intent: Intent | None
    score: float
    margin: float
    candidates: list[tuple[Intent, float]] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.intent.id if self.intent else ''

    @property
    def kind(self) -> str:
        return self.intent.kind if self.intent else ''

    @property
    def canonical(self) -> str:
        return self.intent.canonical if self.intent else ''

    def public(self) -> dict[str, Any]:
        return {'y_dinh': self.id, 'diem': round(self.score, 3), 'cach_biet': round(self.margin, 3)}


def load_intents(scope: str, directory: Path = INTENT_DIR) -> list[Intent]:
    data = json.loads((directory / f'{scope}.json').read_text(encoding='utf-8'))
    out: list[Intent] = []
    seen: set[str] = set()
    for item in data['intents']:
        if item['id'] in seen:
            raise ValueError(f"{scope}.json: ý định trùng id {item['id']}")
        seen.add(item['id'])
        canonical = item.get('canonical') or (item['examples'][0] if item['examples'] else item['id'])
        out.append(Intent(item['id'], item['kind'], canonical, [canonical] + [e for e in item['examples'] if e != canonical]))
    return out


class Router:
    def __init__(self, scope: str, intents: list[Intent], embedder: Embedder, cache: bool = True) -> None:
        self.scope = scope
        self.intents = intents
        self.embedder = embedder
        texts: list[str] = []
        owner: list[int] = []
        for i, it in enumerate(intents):
            for ex in it.examples:
                for v in _variants(ex):
                    texts.append(v)
                    owner.append(i)
        self._owner = np.array(owner)
        self._vectors = self._load_or_build(texts, cache)

    def _load_or_build(self, texts: list[str], cache: bool) -> np.ndarray:
        key = hashlib.sha1((self.embedder.name + '\n' + '\n'.join(texts)).encode('utf-8')).hexdigest()[:16]
        path = CACHE_DIR / f'{self.scope}_{key}.npy'
        if cache and path.exists():
            try:
                vecs = np.load(path)
                if vecs.shape[0] == len(texts):
                    return vecs
            except Exception:
                log.warning('Không đọc được cache vector %s, dựng lại', path)
        vecs = self.embedder.embed(texts)
        if cache:
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                np.save(path, vecs)
            except OSError:
                log.warning('Không ghi được cache vector %s', path)
        return vecs

    def scores(self, question: str) -> list[tuple[Intent, float]]:
        q = self.embedder.embed([_normalize(question)])[0]
        sims = self._vectors @ q
        best = np.full(len(self.intents), -1.0)
        np.maximum.at(best, self._owner, sims)
        order = np.argsort(-best)
        return [(self.intents[i], float(best[i])) for i in order]

    def classify(self, question: str) -> Verdict:
        ranked = self.scores(question)
        top, score = ranked[0]
        # Mô-đun là nhóm rộng bao trùm các FAQ: FAQ đứng đầu không bị coi là mơ hồ chỉ vì mô-đun chứa nó điểm sát bên.
        rival = next((s for it, s in ranked[1:] if not (top.kind in ('faq', 'intent') and it.kind == 'module')), 0.0)
        margin = score - rival
        if score >= MATCH_SCORE and margin >= MATCH_MARGIN:
            status = 'out_of_scope' if top.kind == 'out_of_scope' else 'match'
        elif top.kind == 'out_of_scope' and score >= OOS_SCORE and margin >= MATCH_MARGIN / 2:
            status = 'out_of_scope'
        elif score >= AMBIGUOUS_SCORE and top.kind != 'out_of_scope':
            status = 'ambiguous'
        else:
            status = 'unknown'
        cands = [(it, s) for it, s in ranked[:4] if it.kind != 'out_of_scope' and s >= AMBIGUOUS_SCORE]
        return Verdict(status, top, score, margin, cands)


# ---------------------------------------------------------------- khởi tạo dùng chung

_lock = threading.Lock()
_embedder: Embedder | None = None
_routers: dict[str, Router] = {}
_failed_at: float | None = None
_embedder_factory = FastEmbedder


def enabled() -> bool:
    if np is None:
        return False
    return os.getenv('SEMANTIC_ROUTER', 'on').strip().lower() not in ('off', '0', 'false', 'no')


def set_embedder_factory(factory: Any) -> None:
    """Dùng cho kiểm thử: thay bộ embedding và xóa trạng thái đã khởi tạo."""
    global _embedder_factory
    _embedder_factory = factory
    reset()


def reset() -> None:
    global _embedder, _failed_at
    with _lock:
        _embedder = None
        _failed_at = None
        _routers.clear()


def get_router(scope: str) -> Router | None:
    """Router của scope ('rm' hoặc 'sme'); None nếu tắt hoặc không khởi tạo được (thử lại sau RETRY_AFTER_SECONDS)."""
    global _embedder, _failed_at
    if not enabled():
        return None
    r = _routers.get(scope)
    if r is not None:
        return r
    with _lock:
        if scope in _routers:
            return _routers[scope]
        if _failed_at is not None and time.time() - _failed_at < RETRY_AFTER_SECONDS:
            return None
        try:
            if _embedder is None:
                _embedder = _embedder_factory()
            _routers[scope] = Router(scope, load_intents(scope), _embedder)
            return _routers[scope]
        except Exception:
            log.exception('Không khởi tạo được bộ định tuyến ngữ nghĩa (%s); chatbot dùng quy tắc cũ', scope)
            _failed_at = time.time()
            return None


def classify(scope: str, question: str) -> Verdict | None:
    """Verdict hoặc None nếu bộ định tuyến không dùng được. Không bao giờ ném lỗi ra cho chatbot."""
    if not question or not question.strip():
        return None
    router = get_router(scope)
    if router is None:
        return None
    try:
        return router.classify(question)
    except Exception:
        log.exception('Lỗi khi phân loại ngữ nghĩa')
        return None


def warmup(scopes: tuple[str, ...] = ('rm', 'sme')) -> None:
    """Nạp mô hình và dựng index trước khi có người hỏi (gọi trong luồng nền khi khởi động máy chủ)."""
    for s in scopes:
        get_router(s)
