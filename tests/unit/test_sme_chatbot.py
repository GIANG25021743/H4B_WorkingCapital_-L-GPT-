from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest import mock
from datetime import date
from decimal import Decimal
from pathlib import Path

import chat.sme_chatbot as sme_chatbot
from scenarios.review import build_review_snapshot
from storage.db import (
    DEFAULT_DB_PATH,
    add_sme_chat_message,
    ensure_ready_db,
    init_db,
    list_sme_chat_messages,
    list_sme_views,
    load_sme_bundle,
    save_sme_view,
)


class SmeChatbotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.env = mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '0'})  # không gọi AI thật trong test
        cls.env.start()
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.db = cls.tmp / 'chat.db'
        shutil.copy(DEFAULT_DB_PATH, cls.db)
        init_db(cls.db)  # đảm bảo có các bảng chatbot trên bản sao
        cls.sme_id = 'SME1091'
        cls.snap = build_review_snapshot(cls.sme_id, db_path=cls.db)
        assert cls.snap is not None and cls.snap['cashflow']['nhu_cau_von_btc_vnd'] > 0

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def ask(self, text: str, pending: str = '') -> dict:
        return sme_chatbot.answer(text, self.sme_id, self.snap, pending, db_path=self.db)

    def views(self) -> dict[str, str]:
        return {v['kind']: v['value'] for v in list_sme_views(self.sme_id, db_path=self.db)}

    def test_opening_confirms_engine_need(self) -> None:
        res = sme_chatbot.start(self.snap)
        need = self.snap['cashflow']['nhu_cau_von_btc_vnd']
        self.assertIn(sme_chatbot.rm_faq.vnd(need), res['tra_loi'])
        self.assertEqual(res['pending'], 'xac_nhan')
        self.assertEqual(res['goi_y'], sme_chatbot.CONFIRM_CHIPS)

    def test_opening_does_not_ask_purpose(self) -> None:
        text = sme_chatbot.start(self.snap)['tra_loi'].lower()
        self.assertNotIn('mục đích', text)

    def test_need_answer_matches_engine_numbers(self) -> None:
        cf = self.snap['cashflow']
        res = self.ask('Thiếu bao nhiêu tiền?')
        self.assertIn(sme_chatbot.rm_faq.vnd(cf['nhu_cau_von_btc_vnd']), res['tra_loi'])
        self.assertIn(sme_chatbot.rm_faq.vnd(cf['so_du_thap_nhat_vnd']), res['tra_loi'])
        self.assertEqual(res['da_luu'], [])

    def test_trough_answer(self) -> None:
        cf = self.snap['cashflow']
        res = self.ask('Đáy dòng tiền là bao nhiêu?')
        self.assertIn(f"tuần **{cf['tuan_so_du_thap_nhat']}**", res['tra_loi'])

    def test_default_cost_equals_engine_cost(self) -> None:
        top = self.snap['ranking'][0]
        res = self.ask(f"Chi phí vay gói {top['ma_san_pham']} là bao nhiêu?")
        self.assertIn(sme_chatbot.rm_faq.vnd(top['chi_phi_uoc_tinh_vnd']), res['tra_loi'])

    def test_custom_cost_uses_formula(self) -> None:
        top = self.snap['ranking'][0]
        res = self.ask(f"Vay 1 tỷ trong 60 ngày gói {top['ma_san_pham']} thì chi phí bao nhiêu?")
        from storage.db import load_product

        fee = Decimal(str(load_product(top['ma_san_pham'], db_path=self.db)['phi_khoan_vay_pct']))
        expected = int((Decimal(1_000_000_000) * (Decimal(str(top['lai_suat_nam'])) * 60 / 365 + fee)).quantize(Decimal('1'), rounding='ROUND_HALF_UP'))
        self.assertIn(sme_chatbot.rm_faq.vnd(expected), res['tra_loi'])

    def test_whatif_does_not_change_profile_or_save_views(self) -> None:
        before = load_sme_bundle(self.sme_id, db_path=self.db)['raw_merged_case'].copy()
        n_views = len(list_sme_views(self.sme_id, include_history=True, db_path=self.db))
        res = self.ask('Nếu thu giảm 10% thì sao?')
        self.assertEqual(res['nguon'], 'tinh_thu')
        self.assertIn('Nhu cầu vốn', res['tra_loi'])
        after = load_sme_bundle(self.sme_id, db_path=self.db)['raw_merged_case']
        self.assertEqual(before['tien_kha_dung_vnd'], after['tien_kha_dung_vnd'])
        self.assertEqual(n_views, len(list_sme_views(self.sme_id, include_history=True, db_path=self.db)))

    def test_guided_flow_saves_views(self) -> None:
        r = self.ask('Chưa đúng', 'xac_nhan')
        self.assertEqual(r['pending'], 'so_tien')
        r = self.ask('3 tỷ', 'so_tien')
        self.assertEqual(r['pending'], 'ngay')
        r = self.ask('25/12/2027', 'ngay')
        self.assertEqual(r['pending'], 'uu_tien')
        r = self.ask('Ưu tiên chi phí thấp', 'uu_tien')
        self.assertEqual(r['pending'], 'the_chap')
        r = self.ask('Không muốn thế chấp', 'the_chap')
        self.assertEqual(r['pending'], '')
        v = self.views()
        self.assertEqual(v['xac_nhan_nhu_cau'], 'khong_khop')
        self.assertEqual(v['so_tien_mong_muon'], '3000000000')
        self.assertEqual(v['ngay_can_von'], '2027-12-25')
        self.assertEqual(v['uu_tien'], 'chi_phi_thap')
        self.assertEqual(v['san_sang_the_chap'], 'khong')

    def test_new_view_supersedes_old_and_keeps_history(self) -> None:
        save_sme_view(self.sme_id, 'uu_tien', 'giai_ngan_nhanh', db_path=self.db)
        save_sme_view(self.sme_id, 'uu_tien', 'du_so_tien', db_path=self.db)
        self.assertEqual(self.views()['uu_tien'], 'du_so_tien')
        hist = [v for v in list_sme_views(self.sme_id, include_history=True, db_path=self.db) if v['kind'] == 'uu_tien']
        self.assertGreaterEqual(len(hist), 2)
        self.assertEqual(sum(1 for v in hist if not v['superseded']), 1)

    def test_free_text_view_and_questions_are_not_saved(self) -> None:
        res = self.ask('Mình muốn vay nhanh, cần vay khoảng 2 tỷ')
        self.assertEqual({s['kind'] for s in res['da_luu']}, {'so_tien_mong_muon', 'uu_tien'})
        res = self.ask('Gói nào chi phí thấp nhất?')
        self.assertEqual(res['da_luu'], [])

    def test_past_date_rejected(self) -> None:
        ref = date.fromisoformat(self.snap['sme_summary']['ngay_danh_gia'])
        res = self.ask(f'{ref.day:02d}/{ref.month:02d}/{ref.year - 1}', 'ngay')
        self.assertEqual(res['da_luu'], [])
        self.assertEqual(res['pending'], 'ngay')

    def test_invalid_kind_rejected(self) -> None:
        with self.assertRaises(ValueError):
            save_sme_view(self.sme_id, 'muc_dich_vay', 'x', db_path=self.db)

    def test_chat_history_roundtrip(self) -> None:
        add_sme_chat_message(self.sme_id, 'user', 'xin chào', db_path=self.db)
        add_sme_chat_message(self.sme_id, 'bot', 'chào bạn', db_path=self.db)
        msgs = list_sme_chat_messages(self.sme_id, db_path=self.db)
        self.assertEqual([m['role'] for m in msgs[-2:]], ['user', 'bot'])

    def test_no_snapshot_asks_for_analysis(self) -> None:
        res = sme_chatbot.answer('Thiếu bao nhiêu tiền?', self.sme_id, None, '', db_path=self.db)
        self.assertIn('chưa đủ dữ liệu', res['tra_loi'])


class SmeChatbotRoutingTests(SmeChatbotTests):
    """Hồi quy cho các câu trước đây bị chuyển sai nhánh. Kế thừa để dùng chung DB tạm và việc tắt AI."""

    def n_views(self) -> int:
        return len(list_sme_views(self.sme_id, include_history=True, db_path=self.db))

    def test_cheapest_package_compares_cost_not_rank(self) -> None:
        rows = self.snap['ranking']
        best = min(rows, key=lambda r: int(r['chi_phi_uoc_tinh_vnd']))
        for q in ('Gói nào chi phí thấp nhất?', 'Gói nào rẻ nhất?'):
            text = self.ask(q)['tra_loi']
            self.assertIn(f"gói có chi phí ước tính thấp nhất là **{best['ma_san_pham']}**", text)
            for r in rows:
                self.assertIn(r['ma_san_pham'], text)

    def test_rate_question_states_rate_not_cost_formula(self) -> None:
        top = self.snap['ranking'][0]
        text = self.ask(f"Lãi suất gói {top['ma_san_pham']} là bao nhiêu?")['tra_loi']
        self.assertIn(f"{Decimal(str(top['lai_suat_nam'])) * 100:.2f}%/năm", text)
        self.assertNotIn('chi phí ước tính', text)

    def test_rate_with_amount_and_days_still_calculates_cost(self) -> None:
        top = self.snap['ranking'][0]
        text = self.ask(f"Lãi suất gói {top['ma_san_pham']} vay 1 tỷ trong 30 ngày thì phải trả bao nhiêu?")['tra_loi']
        self.assertIn('chi phí ước tính', text)

    def test_if_borrow_amount_is_not_answered_with_unchanged_trough(self) -> None:
        res = self.ask('Nếu tôi vay 2 tỷ thì dòng tiền thế nào?')
        self.assertEqual(res['nguon'], 'tinh_thu')
        self.assertIn(sme_chatbot.rm_faq.vnd(2_000_000_000), res['tra_loi'])
        self.assertIn('Dòng tiền sau vay', res['tra_loi'])
        self.assertEqual(res['da_luu'], [])

    def test_need_date_question(self) -> None:
        nd = sme_chatbot.need_date(self.snap)
        res = self.ask('Ngày cần vốn là khi nào?')
        self.assertIn(sme_chatbot._iso_to_vn(nd), res['tra_loi'])
        self.assertEqual(res['da_luu'], [])

    def test_requests_and_small_talk_are_not_saved_as_notes(self) -> None:
        before = self.n_views()
        for text in ('Cho mình biết các khoản phải thu quá hạn', 'Hôm nay trời đẹp quá', 'Tôi sợ vay nhiều rủi ro lắm'):
            res = self.ask(text)
            self.assertEqual(res['da_luu'], [], text)
            self.assertNotEqual(res['nguon'], 'quan_diem', text)
        self.assertEqual(self.n_views(), before)

    def test_explicit_note_is_still_saved(self) -> None:
        res = self.ask('Góp ý: mong ngân hàng gọi điện trước khi đến văn phòng')
        self.assertEqual({s['kind'] for s in res['da_luu']}, {'ghi_chu'})

    def test_am_keyword_needs_word_boundary(self) -> None:
        res = self.ask('Tâm trạng của bạn thế nào?')
        self.assertNotIn('Số dư thấp nhất', res['tra_loi'])


class SmeChatbotAiTests(unittest.TestCase):
    """Lớp AI của chatbot SME: dùng mô hình giả, không gọi mạng."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.db = cls.tmp / 'chat_ai.db'
        shutil.copy(DEFAULT_DB_PATH, cls.db)
        init_db(cls.db)
        cls.sme_id = 'SME1091'
        cls.snap = build_review_snapshot(cls.sme_id, db_path=cls.db)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def ask(self, text: str, pending: str = '') -> dict:
        return sme_chatbot.answer(text, self.sme_id, self.snap, pending, db_path=self.db)

    def test_open_question_uses_ai_with_validated_numbers(self) -> None:
        need = self.snap['cashflow']['nhu_cau_von_btc_vnd']
        fake = {'tra_loi': 'Doanh nghiệp cần khoảng {{cashflow_nhu_cau_von_btc_vnd}}.'}
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', return_value=fake):
            res = self.ask('Giải thích giúp mình vì sao dòng vốn của công ty hay căng vào cuối quý')
        self.assertEqual(res['nguon'], 'ai')
        self.assertIn(sme_chatbot.rm_faq.vnd(need), res['tra_loi'])  # số do hệ thống điền, không phải AI viết
        self.assertNotIn('{{', res['tra_loi'])
        self.assertIn(sme_chatbot.DISCLAIMER, res['tra_loi'])
        self.assertEqual(res['da_luu'], [])

    def test_ai_answer_with_invented_number_is_rejected(self) -> None:
        fake = {'tra_loi': 'Bạn cần vay 987654321 đồng.'}
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', return_value=fake):
            res = self.ask('Giải thích giúp mình vì sao dòng vốn của công ty hay căng vào cuối quý')
        self.assertEqual(res['nguon'], 'he_thong')
        self.assertIn('Mình chưa hiểu rõ', res['tra_loi'])

    def test_ai_failure_falls_back_to_help(self) -> None:
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', side_effect=RuntimeError('mạng lỗi')):
            res = self.ask('Giải thích giúp mình vì sao dòng vốn của công ty hay căng vào cuối quý')
        self.assertEqual(res['nguon'], 'he_thong')

    def test_ai_disabled_never_calls_model(self) -> None:
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '0'}), mock.patch.object(sme_chatbot, '_model') as m:
            self.ask('Giải thích giúp mình vì sao dòng vốn của công ty hay căng vào cuối quý')
            self.ask('Nếu thu giảm 10% thì sao?')
        m.assert_not_called()

    def test_deterministic_question_does_not_call_ai(self) -> None:
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model') as m:
            res = self.ask('Thiếu bao nhiêu tiền?')
        m.assert_not_called()
        self.assertEqual(res['nguon'], 'tinh_toan')

    def test_whatif_uses_ai_overrides_and_keeps_profile_unchanged(self) -> None:
        before = load_sme_bundle(self.sme_id, db_path=self.db)['raw_merged_case'].copy()
        fake = {'overrides': {'weekly_adjustments': {'thu_pct_change': -0.2}}}
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', return_value=fake) as m:
            res = self.ask('Nếu doanh thu các tuần tới giảm 20% thì sao?')
        m.assert_called_once()
        self.assertEqual(res['nguon'], 'tinh_thu')
        self.assertIn('thu', res['tra_loi'].lower())
        after = load_sme_bundle(self.sme_id, db_path=self.db)['raw_merged_case']
        self.assertEqual(before['tien_kha_dung_vnd'], after['tien_kha_dung_vnd'])

    def test_whatif_falls_back_to_regex_when_ai_fails(self) -> None:
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', side_effect=RuntimeError('mạng lỗi')):
            res = self.ask('Nếu thu giảm 10% thì sao?')
        self.assertEqual(res['nguon'], 'tinh_thu')
        self.assertIn('Nhu cầu vốn', res['tra_loi'])

    def test_ai_prompt_has_no_identifiers_and_no_rm_only_fields(self) -> None:
        captured: list[str] = []

        def fake(prompt: str) -> dict:
            captured.append(prompt)
            return {'tra_loi': 'Mình chưa có thông tin đó.'}

        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', side_effect=fake):
            self.ask('Giải thích giúp mình vì sao dòng vốn của công ty hay căng vào cuối quý')
        self.assertGreaterEqual(len(captured), 2)  # lượt chọn ý định rồi lượt trả lời
        for prompt in captured:
            self.assertNotIn(self.snap['ten_doanh_nghiep'], prompt)
            self.assertNotIn(self.sme_id, prompt)
            self.assertNotIn('rejected_eligibility', prompt)
        router_prompt = next(p for p in captured if p.startswith('Bạn phân loại'))
        self.assertNotIn(str(self.snap['cashflow']['nhu_cau_von_btc_vnd']), router_prompt)  # lượt chọn ý định không nhận số liệu hồ sơ

    # ---- AI xem lại ý định và hiển thị ý định ----
    def _model_for(self, route: dict | Exception | None, answer_text: str = 'Mình chưa có thông tin đó.'):
        def fake(prompt: str) -> dict:
            if prompt.startswith('Bạn phân loại'):
                if isinstance(route, Exception):
                    raise route
                return route if route is not None else {}
            return {'tra_loi': answer_text}
        return fake

    def _ask_ai(self, text: str, route, pending: str = '', answer_text: str = 'Mình chưa có thông tin đó.'):
        fake = self._model_for(route, answer_text)
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', side_effect=fake) as m:
            res = sme_chatbot.answer(text, self.sme_id, self.snap, pending, db_path=self.db)
        return res, m

    def test_rule_match_shows_intent_without_calling_ai(self) -> None:
        res, m = self._ask_ai('Thiếu bao nhiêu tiền?', {'y_dinh': 'mo'})
        m.assert_not_called()
        self.assertEqual(res['y_dinh'], {'nhan': 'Nhu cầu vốn', 'nguon': 'quy_tac'})

    def test_ambiguous_rule_match_is_reviewed_by_ai(self) -> None:
        q = 'Thiếu bao nhiêu tiền và chi phí vay thế nào?'  # khớp cả nhánh chi phí lẫn nhu cầu vốn
        res, m = self._ask_ai(q, {'y_dinh': 'nhu_cau_von', 'mo_ta': 'Bạn hỏi số tiền còn thiếu'})
        self.assertEqual(m.call_count, 1)
        self.assertIn('Nhu cầu vốn dự kiến', res['tra_loi'])
        self.assertEqual(res['y_dinh'], {'nhan': 'Bạn hỏi số tiền còn thiếu', 'nguon': 'ai'})

    def test_suspect_question_keeps_rule_answer_when_ai_unavailable_or_invalid(self) -> None:
        q = 'Thiếu bao nhiêu tiền và chi phí vay thế nào?'
        for route in (RuntimeError('mạng lỗi'), {'y_dinh': 'xoa_ho_so'}, None):
            res, _ = self._ask_ai(q, route)
            self.assertEqual(res['y_dinh']['nguon'], 'quy_tac')
            self.assertIn('chi phí ước tính', res['tra_loi'])  # nhánh chi phí là nhánh quy tắc chọn trước

    def test_week_mention_is_suspect_and_open_intent_goes_to_ai_answer(self) -> None:
        res, m = self._ask_ai('Tại sao tuần 4 lại âm?', {'y_dinh': 'mo', 'mo_ta': 'Bạn hỏi lý do tuần 4 bị âm'}, answer_text='Tuần 4 âm vì chi lớn hơn thu.')
        self.assertEqual(m.call_count, 2)
        self.assertEqual(res['nguon'], 'ai')
        self.assertIn('Tuần 4 âm', res['tra_loi'])
        self.assertEqual(res['y_dinh'], {'nhan': 'Bạn hỏi lý do tuần 4 bị âm', 'nguon': 'ai'})

    def test_unmatched_question_is_understood_by_ai_then_answered_by_engine(self) -> None:
        nd = sme_chatbot.need_date(self.snap)
        res, m = self._ask_ai('Mình phải chuẩn bị tiền vào lúc nào?', {'y_dinh': 'ngay_can_von', 'mo_ta': 'Bạn hỏi ngày cần có vốn'})
        self.assertEqual(m.call_count, 1)  # chỉ lượt chọn ý định, số liệu do engine tính
        self.assertIn(sme_chatbot._iso_to_vn(nd), res['tra_loi'])
        self.assertEqual(res['y_dinh'], {'nhan': 'Bạn hỏi ngày cần có vốn', 'nguon': 'ai'})
        self.assertEqual(res['da_luu'], [])

    def test_provider_failure_makes_one_ai_call_not_two(self) -> None:
        res, m = self._ask_ai('Công ty mình nên làm gì để dòng vốn bớt căng?', RuntimeError('503 UNAVAILABLE'))
        self.assertEqual(m.call_count, 1)  # lượt chọn ý định lỗi thì không gọi tiếp lượt trả lời
        self.assertEqual(res['nguon'], 'he_thong')
        self.assertIn('Mình chưa hiểu rõ', res['tra_loi'])

    def test_unmatched_open_question_is_answered_by_ai_with_label(self) -> None:
        res, m = self._ask_ai('Công ty mình nên làm gì để dòng vốn bớt căng?', {'y_dinh': 'mo', 'mo_ta': 'Bạn hỏi cách cải thiện dòng vốn'})
        self.assertEqual(m.call_count, 2)
        self.assertEqual(res['nguon'], 'ai')
        self.assertEqual(res['y_dinh']['nhan'], 'Bạn hỏi cách cải thiện dòng vốn')

    def test_routed_answer_keeps_pending_state_and_chips(self) -> None:
        res, _ = self._ask_ai('Mình phải chuẩn bị tiền vào lúc nào?', {'y_dinh': 'ngay_can_von', 'mo_ta': 'Ngày cần vốn'}, pending='uu_tien')
        self.assertEqual(res['pending'], 'uu_tien')
        self.assertEqual(res['goi_y'], sme_chatbot.PRIORITY_CHIPS)

    def test_ai_cannot_trigger_saving_views(self) -> None:
        before = len(list_sme_views(self.sme_id, include_history=True, db_path=self.db))
        for route in ({'y_dinh': 'ghi_chu'}, {'y_dinh': 'ghi_quan_diem'}, {'y_dinh': 'uu_tien'}):
            res, _ = self._ask_ai('Mình phải chuẩn bị tiền vào lúc nào?', route)
            self.assertEqual(res['da_luu'], [])  # giá trị ngoài danh sách bị bỏ qua, AI không được lưu gì
        self.assertEqual(len(list_sme_views(self.sme_id, include_history=True, db_path=self.db)), before)

    # ---- hiểu hội thoại dài, tin nhắn ngắn và câu nối tiếp ----
    def _hist(self, last_bot: str) -> list[dict]:
        top = self.snap['ranking'][0]['ma_san_pham']
        return [
            {'role': 'user', 'text': f'Chi phí vay gói {top} là bao nhiêu?'},
            {'role': 'bot', 'text': last_bot},
        ]

    def _ask_ctx(self, text: str, rewrite, history: list[dict], answer_text: str = 'Mình chưa có thông tin đó.'):
        def fake(prompt: str) -> dict:
            if prompt.startswith('Bạn viết lại'):
                if isinstance(rewrite, Exception):
                    raise rewrite
                return rewrite
            if prompt.startswith('Bạn phân loại'):
                return {'y_dinh': 'mo', 'mo_ta': ''}
            return {'tra_loi': answer_text}

        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', side_effect=fake) as m:
            res = sme_chatbot.answer(text, self.sme_id, self.snap, '', db_path=self.db, history=history)
        return res, m

    def test_followup_with_reference_is_rewritten_and_answered_by_engine(self) -> None:
        second = self.snap['ranking'][1]
        res, _ = self._ask_ctx(
            'Còn gói thứ hai?',
            {'cau_hoi': f"Lãi suất gói {second['ma_san_pham']} là bao nhiêu?", 'ro_nghia': True},
            self._hist('Gói **P-VPB-FACT** có chi phí ước tính 116.097.452 đ.'),
        )
        self.assertEqual(res['dien_giai'], f"Lãi suất gói {second['ma_san_pham']} là bao nhiêu?")
        self.assertIn(second['ma_san_pham'], res['tra_loi'])
        self.assertIn(f"{Decimal(str(second['lai_suat_nam'])) * 100:.2f}%/năm", res['tra_loi'])
        self.assertEqual(res['da_luu'], [])

    def test_short_answer_to_assistant_question_is_completed(self) -> None:
        res, _ = self._ask_ctx(
            '2 tỷ thôi',
            {'cau_hoi': 'Chi phí vay 2 tỷ là bao nhiêu?', 'ro_nghia': True},
            self._hist('Bạn muốn mình tính chi phí vay cho số tiền nào?'),
        )
        self.assertIn(sme_chatbot.rm_faq.vnd(2_000_000_000), res['tra_loi'])
        self.assertEqual(res['y_dinh']['nhan'], 'Chi phí vay theo số tiền và kỳ hạn')

    def test_rewrite_with_invented_number_is_rejected(self) -> None:
        res, _ = self._ask_ctx(
            '2 tỷ thôi',
            {'cau_hoi': 'Chi phí vay 7 tỷ trong 45 ngày là bao nhiêu?', 'ro_nghia': True},
            self._hist('Bạn muốn mình tính chi phí vay cho số tiền nào?'),
        )
        self.assertNotIn('dien_giai', res)
        self.assertNotIn(sme_chatbot.rm_faq.vnd(7_000_000_000), res['tra_loi'])

    def test_unsure_or_failed_rewrite_is_ignored(self) -> None:
        for rewrite in ({'cau_hoi': 'Chi phí vay là bao nhiêu?', 'ro_nghia': False}, RuntimeError('503'), {'cau_hoi': '', 'ro_nghia': True}):
            res, _ = self._ask_ctx('ừ', rewrite, self._hist('Bạn cần mình tính số liệu nào không?'))
            self.assertNotIn('dien_giai', res)

    def test_self_contained_short_question_skips_rewrite(self) -> None:
        res, m = self._ask_ctx('Thiếu bao nhiêu tiền?', {'cau_hoi': 'x', 'ro_nghia': True}, self._hist('Gói P-VPB-FACT ...'))
        m.assert_not_called()
        self.assertNotIn('dien_giai', res)

    def test_no_history_means_no_rewrite_call(self) -> None:
        res, m = self._ask_ctx('Còn gói thứ hai?', {'cau_hoi': 'x', 'ro_nghia': True}, [])
        self.assertFalse(any(c.args[0].startswith('Bạn viết lại') for c in m.call_args_list))

    def test_rewritten_text_is_never_used_to_save_views(self) -> None:
        before = len(list_sme_views(self.sme_id, include_history=True, db_path=self.db))
        res, _ = self._ask_ctx(
            'ừ',
            {'cau_hoi': 'Mình muốn vay 2 tỷ và ưu tiên chi phí thấp', 'ro_nghia': True},
            [{'role': 'user', 'text': 'Chi phí vay 2 tỷ là bao nhiêu?'}, {'role': 'bot', 'text': 'Bạn có muốn vay 2 tỷ và ưu tiên chi phí thấp không?'}],
        )
        self.assertEqual(res['da_luu'], [])
        self.assertEqual(len(list_sme_views(self.sme_id, include_history=True, db_path=self.db)), before)

    def test_long_conversation_keeps_saved_views_and_recent_window(self) -> None:
        save_sme_view(self.sme_id, 'so_tien_mong_muon', '3000000000', db_path=self.db)
        history = []
        for i in range(1, 15):
            history.append({'role': 'user', 'text': f'CAU{i:02d}'})
            history.append({'role': 'bot', 'text': f'TRALOI{i:02d}'})
        captured: list[str] = []

        def fake(prompt: str) -> dict:
            captured.append(prompt)
            if prompt.startswith('Bạn viết lại'):
                return {'cau_hoi': 'x', 'ro_nghia': False}
            return {'y_dinh': 'mo', 'mo_ta': ''} if prompt.startswith('Bạn phân loại') else {'tra_loi': 'Bạn đã nói muốn vay 3.000.000.000 đ.'}

        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', side_effect=fake):
            res = sme_chatbot.answer('Vậy còn phần bạn nói lúc đầu?', self.sme_id, self.snap, '', db_path=self.db, history=history)
        rewrite_prompt = next(p for p in captured if p.startswith('Bạn viết lại'))
        self.assertIn('TRALOI14', rewrite_prompt)  # tin gần nhất có mặt
        self.assertNotIn('CAU01', rewrite_prompt)  # tin quá cũ ngoài cửa sổ 12 tin
        self.assertIn('Số tiền muốn vay', rewrite_prompt)  # nhưng ý đã nêu vẫn còn nhờ quan điểm đã lưu
        self.assertIn('3.000.000.000', rewrite_prompt)
        self.assertEqual(res['nguon'], 'ai')
        self.assertIn('3.000.000.000', res['tra_loi'])  # AI được nhắc lại số doanh nghiệp tự nêu

    # ---- AI không được tự viết số ----
    def _ask_text(self, texts: list[str], question: str = 'Giải thích giúp mình vì sao dòng vốn của công ty hay căng vào cuối quý'):
        """Mô hình giả trả lần lượt các câu trong `texts` cho lượt trả lời; lượt chọn ý định luôn là 'mo'."""
        answers = iter(texts)
        prompts: list[str] = []

        def fake(prompt: str) -> dict:
            if prompt.startswith('Bạn phân loại'):
                return {'y_dinh': 'mo', 'mo_ta': ''}
            prompts.append(prompt)
            return {'tra_loi': next(answers)}

        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', side_effect=fake):
            res = self.ask(question)
        return res, prompts

    def test_ai_formula_is_computed_by_system_not_ai(self) -> None:
        r1, r2 = self.snap['ranking'][0], self.snap['ranking'][1]
        diff = int(r2['chi_phi_uoc_tinh_vnd']) - int(r1['chi_phi_uoc_tinh_vnd'])
        text = 'Gói thứ hai chênh {{ranking_2_chi_phi_uoc_tinh_vnd - ranking_1_chi_phi_uoc_tinh_vnd}} và phủ {{ranking_2_ty_le_dap_ung | pct}}.'
        res, _ = self._ask_text([text])
        self.assertEqual(res['nguon'], 'ai')
        self.assertIn(sme_chatbot.rm_faq.vnd(diff), res['tra_loi'])
        self.assertIn(f"{float(r2['ty_le_dap_ung']) * 100:.0f}%", res['tra_loi'])

    def test_ai_small_invented_numbers_are_rejected(self) -> None:
        for bad in ('Đáy dòng tiền rơi vào tuần 9.', 'Lãi suất khoảng 8,5% một năm.', 'Bạn nên vay trong 45 ngày.', 'Khoảng bốn tỷ đồng là đủ.'):
            res, prompts = self._ask_text([bad, bad])
            self.assertEqual(res['nguon'], 'he_thong', bad)  # hai lần đều bị từ chối: chatbot không đưa câu có số bịa
            self.assertNotIn(bad, res['tra_loi'])
            self.assertEqual(len(prompts), 2)

    def test_ai_gets_feedback_and_can_fix_the_answer(self) -> None:
        res, prompts = self._ask_text(['Đáy rơi vào tuần 9.', 'Đáy rơi vào tuần {{cashflow_tuan_so_du_thap_nhat}}.'])
        self.assertEqual(res['nguon'], 'ai')
        self.assertIn(f"tuần {self.snap['cashflow']['tuan_so_du_thap_nhat']}", res['tra_loi'])
        self.assertIn('LẦN TRƯỚC BỊ TỪ CHỐI', prompts[1])

    def test_ai_unknown_slot_or_unsafe_formula_is_rejected(self) -> None:
        for bad in ('Cần {{khong_ton_tai}}.', 'Cần {{cashflow_nhu_cau_von_btc_vnd * 2}}.', 'Cần {{__import__("os").getcwd()}}.'):
            res, _ = self._ask_text([bad, bad])
            self.assertEqual(res['nguon'], 'he_thong', bad)

    def test_ai_may_repeat_numbers_the_user_said(self) -> None:
        res, _ = self._ask_text(['Với khoản 2 tỷ bạn nói, mình chưa tính được dòng tiền sau vay.'], 'Nếu mình gom đủ 2 tỷ thì ổn chứ, giải thích giúp mình')
        self.assertEqual(res['nguon'], 'ai')

    def test_intent_description_with_invented_digits_is_dropped(self) -> None:
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(
            sme_chatbot, '_model', return_value={'y_dinh': 'mo', 'mo_ta': 'Bạn hỏi về khoản vay 45 ngày'}
        ):
            self.assertEqual(sme_chatbot.route_intent('Giải thích giúp mình dòng vốn'), ('mo', ''))
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(
            sme_chatbot, '_model', return_value={'y_dinh': 'mo', 'mo_ta': 'Bạn hỏi về khoản vay 45 ngày'}
        ):
            self.assertEqual(sme_chatbot.route_intent('Vay 45 ngày thì sao'), ('mo', 'Bạn hỏi về khoản vay 45 ngày'))

    def test_suspect_detection(self) -> None:
        sus = sme_chatbot.is_suspect
        det = sme_chatbot.detect_intents
        for q in ('gói nào chi phí thấp nhất?', 'đáy dòng tiền là bao nhiêu?', 'thiếu bao nhiêu tiền?', 'ngày cần vốn là khi nào?'):
            self.assertFalse(sus(q, det(q)), q)
        for q in ('tại sao tuần 4 lại âm?', 'dòng tiền của tôi thế nào?', 'thiếu bao nhiêu tiền và chi phí vay thế nào?'):
            self.assertTrue(sus(q, det(q)), q)


if __name__ == '__main__':
    unittest.main()
