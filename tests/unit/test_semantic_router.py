from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest('cần numpy')

import chat.advisor as advisor
import chat.rm_chatbot as rm_chatbot
import chat.rm_faq as rm_faq
import chat.semantic_router as sr
import chat.sme_chatbot as sme_chatbot
from scenarios.review import build_review_snapshot
from storage.db import DEFAULT_DB_PATH, ensure_ready_db

ROOT = Path(__file__).resolve().parents[2]


class FakeEmbedder:
    """Băm ký tự 3-gram vào vector 256 chiều: câu giống nhau về chữ thì gần nhau. Chỉ dùng để kiểm thử logic."""

    name = 'fake-trigram'

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), 256), dtype=np.float32)
        for i, t in enumerate(texts):
            t = f'  {t}  '
            for j in range(len(t) - 2):
                out[i, hash(t[j:j + 3]) % 256] += 1
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def _verdict(scope: str, intent_id: str, status: str = 'match', score: float = 0.9) -> sr.Verdict:
    it = next(i for i in sr.load_intents(scope) if i.id == intent_id)
    return sr.Verdict(status, it, score, 0.2, [(it, score)])


class IntentFileTests(unittest.TestCase):
    def test_rm_intents_match_code(self) -> None:
        intents = sr.load_intents('rm')
        faq = {i.id: i for i in intents if i.kind == 'faq'}
        self.assertEqual(set(faq), {f.id for f in rm_faq.FAQS})
        for f in rm_faq.FAQS:
            self.assertEqual(faq[f.id].canonical, f.goi_y, f.id)
        modules = {p.stem for p in (ROOT / 'analysis_skill' / 'rm').glob('*.md')}
        self.assertEqual({i.id for i in intents if i.kind == 'module'} | {i.id for i in intents if i.kind == 'whatif'}, modules)
        self.assertTrue(any(i.kind == 'out_of_scope' for i in intents))

    def test_sme_intents_cover_routable(self) -> None:
        ids = {i.id for i in sr.load_intents('sme')}
        self.assertTrue(set(sme_chatbot.ROUTABLE) <= ids)
        self.assertTrue(any(i.kind == 'out_of_scope' for i in sr.load_intents('sme')))

    def test_every_intent_has_examples(self) -> None:
        for scope in ('rm', 'sme'):
            for it in sr.load_intents(scope):
                self.assertGreaterEqual(len(it.examples), 4, f'{scope}/{it.id}')


class RouterLogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.router = sr.Router('rm', sr.load_intents('rm'), FakeEmbedder(), cache=False)

    def test_strip_accents(self) -> None:
        self.assertEqual(sr.strip_accents('Có nên duyệt không? Đáy'), 'Co nen duyet khong? Day')

    def test_exact_example_matches_its_intent(self) -> None:
        v = self.router.classify('Hồ sơ này có nên duyệt không?')
        self.assertEqual((v.status, v.id), ('match', 'nen_duyet'))

    def test_accentless_question_is_matched(self) -> None:
        self.assertEqual(self.router.classify('ho so nay co nen duyet khong').id, 'nen_duyet')

    def test_unrelated_text_is_unknown(self) -> None:
        self.assertEqual(self.router.classify('zxqv wkjh plmn qwrt').status, 'unknown')

    def test_out_of_scope_is_flagged(self) -> None:
        self.assertEqual(self.router.classify('Thời tiết hôm nay thế nào?').status, 'out_of_scope')

    def test_cache_roundtrip(self) -> None:
        with patch.object(sr, 'CACHE_DIR', Path(os.environ.get('TEMP', '.')) / 'sem_cache_test'):
            a = sr.Router('rm', sr.load_intents('rm'), FakeEmbedder(), cache=True)
            b = sr.Router('rm', sr.load_intents('rm'), FakeEmbedder(), cache=True)
        self.assertTrue(np.allclose(a._vectors, b._vectors))

    def test_get_router_falls_back_to_none_when_embedder_fails(self) -> None:
        def boom() -> None:
            raise RuntimeError('không tải được mô hình')

        old_env = os.environ.get('SEMANTIC_ROUTER')
        os.environ['SEMANTIC_ROUTER'] = 'on'
        try:
            sr.set_embedder_factory(boom)
            self.assertIsNone(sr.classify('rm', 'Có nên duyệt không?'))
        finally:
            sr.set_embedder_factory(sr.FastEmbedder)
            if old_env is None:
                os.environ.pop('SEMANTIC_ROUTER', None)
            else:
                os.environ['SEMANTIC_ROUTER'] = old_env

    def test_disabled_returns_none(self) -> None:
        with patch.dict(os.environ, {'SEMANTIC_ROUTER': 'off'}):
            self.assertIsNone(sr.classify('rm', 'Có nên duyệt không?'))


def _nokey(*a, **k):
    raise advisor.MissingApiKey('x')


class RmIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.sid = 'SME1091'
        cls.snap = build_review_snapshot(cls.sid, db_path=DEFAULT_DB_PATH)

    def ask(self, q: str, verdict: sr.Verdict | None):
        with patch.object(rm_chatbot, '_call_model', _nokey), patch.object(sr, 'classify', return_value=verdict):
            return rm_chatbot.answer(q, self.snap, sme_id=self.sid)

    def test_semantic_faq_match_runs_canned_answer_and_echoes_understanding(self) -> None:
        res = self.ask('Anh cho em xin nhận định tổng thể', _verdict('rm', 'tong_quan'))
        self.assertEqual(res['nguon'], 'soan_san')
        self.assertEqual(res['faq_id'], 'tong_quan')
        self.assertTrue(res['tra_loi'].startswith('*Tôi hiểu câu hỏi là: "Tóm tắt hồ sơ này"*'))

    def test_semantic_out_of_scope_beats_keyword_routing(self) -> None:
        res = self.ask('Thời tiết tuần sau thế nào', _verdict('rm', 'ngoai_pham_vi', 'out_of_scope'))
        self.assertEqual(res['tra_loi'], rm_chatbot.OUT_OF_SCOPE)

    def test_semantic_whatif_match_uses_whatif_path(self) -> None:
        res = self.ask('Nếu khách trả tiền muộn một tháng', _verdict('rm', 'rm-whatif'))
        self.assertEqual(res['modules'], ['rm-whatif'])

    def test_ambiguous_without_ai_offers_clarifying_questions(self) -> None:
        a = _verdict('rm', 'tong_quan', 'ambiguous', 0.6)
        b = next(i for i in sr.load_intents('rm') if i.id == 'nen_duyet')
        a.candidates.append((b, 0.58))
        res = self.ask('Cho anh biết thêm về khách', a)
        self.assertTrue(res['tra_loi'].startswith(rm_chatbot.CLARIFY))
        self.assertIn('Tóm tắt hồ sơ này', res['tra_loi'])
        self.assertIn('Hồ sơ này có nên duyệt không?', res['tra_loi'])

    def test_unknown_without_ai_keeps_old_out_of_scope_behaviour(self) -> None:
        res = self.ask('abc xyz', _verdict('rm', 'tong_quan', 'unknown', 0.3))
        self.assertEqual(res['tra_loi'], rm_chatbot.OUT_OF_SCOPE)

    def test_router_unavailable_keeps_old_behaviour(self) -> None:
        self.assertEqual(self.ask('Thời tiết hôm nay?', None)['tra_loi'], rm_chatbot.OUT_OF_SCOPE)


class SmeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.sid = 'SME1091'
        cls.snap = sme_chatbot.fresh_snapshot(cls.sid, db_path=DEFAULT_DB_PATH)

    def ask(self, q: str, verdict: sr.Verdict | None):
        with patch.dict(os.environ, {'SME_CHATBOT_AI': '0'}), patch.object(sr, 'classify', return_value=verdict):
            return sme_chatbot.answer(q, self.sid, self.snap, db_path=DEFAULT_DB_PATH)

    def test_semantic_match_runs_deterministic_branch(self) -> None:
        res = self.ask('Công ty mình còn hụt bao nhiêu nữa?', _verdict('sme', 'nhu_cau_von'))
        self.assertEqual(res['y_dinh']['nguon'], 'ngu_nghia')
        self.assertIn('đ', res['tra_loi'])

    def test_semantic_out_of_scope(self) -> None:
        res = self.ask('Hát cho mình nghe một bài', _verdict('sme', 'ngoai_pham_vi', 'out_of_scope'))
        self.assertEqual(res['tra_loi'], sme_chatbot.OUT_OF_SCOPE)

    def test_open_intent_is_not_forced_into_a_numeric_branch(self) -> None:
        res = self.ask('Mình nên làm gì để bớt căng tiền?', _verdict('sme', 'cau_hoi_mo'))
        self.assertNotEqual(res.get('y_dinh', {}).get('nguon'), 'ngu_nghia')


def _real_model_cached() -> bool:
    return (sr.CACHE_DIR / 'models').exists() or os.getenv('SEMANTIC_REAL_MODEL') == '1'


@unittest.skipUnless(_real_model_cached(), 'chưa có mô hình embedding cục bộ (đặt SEMANTIC_REAL_MODEL=1 để tải và chạy)')
class RealModelQualityTests(unittest.TestCase):
    """Đo chất lượng bằng mô hình thật trên tests/semantic_eval.json. Hai lỗi nguy hiểm phải bằng 0:
    chọn nhầm ý định (wrong) và nhận câu ngoài phạm vi thành câu nghiệp vụ (leak)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ev = json.loads((ROOT / 'tests' / 'semantic_eval.json').read_text(encoding='utf-8'))
        try:
            cls.embedder = sr.FastEmbedder()
        except Exception as exc:  # không có mạng để tải lần đầu
            raise unittest.SkipTest(f'không tải được mô hình: {exc}')

    def _run(self, scope: str) -> dict[str, int]:
        router = sr.Router(scope, sr.load_intents(scope), self.embedder, cache=True)
        c = {'correct': 0, 'wrong': 0, 'false_oos': 0, 'leak': 0, 'in_scope': 0}
        for item in self.ev[scope]:
            v = router.classify(item['q'])
            if item['expect'] == 'ngoai_pham_vi':
                if v.status == 'match':
                    c['leak'] += 1
                    print('LEAK', scope, item['q'], v.id, round(v.score, 2))
                continue
            c['in_scope'] += 1
            if v.status == 'match' and v.id == item['expect']:
                c['correct'] += 1
            elif v.status == 'match':
                c['wrong'] += 1
                print('WRONG', scope, item['q'], v.id, round(v.score, 2))
            elif v.status == 'out_of_scope':
                c['false_oos'] += 1
                print('FALSE_OOS', scope, item['q'], round(v.score, 2))
        return c

    def check(self, scope: str) -> None:
        c = self._run(scope)
        self.assertEqual((c['wrong'], c['false_oos'], c['leak']), (0, 0, 0), c)
        self.assertGreaterEqual(c['correct'], 0.6 * c['in_scope'], c)

    def test_rm_quality(self) -> None:
        self.check('rm')

    def test_sme_quality(self) -> None:
        self.check('sme')


if __name__ == '__main__':
    unittest.main()
