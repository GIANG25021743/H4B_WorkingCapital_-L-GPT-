from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest import mock
from datetime import date
from decimal import Decimal
from pathlib import Path

import sme_chatbot
from review import build_review_snapshot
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
        self.assertIn(sme_chatbot.rm_faq.vnd(2_000_000_000), res['tra_loi'])
        self.assertIn('chưa mô phỏng lại dòng tiền', res['tra_loi'])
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
        fake = {'tra_loi': f'Doanh nghiệp cần khoảng {need} đồng.'}
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', return_value=fake):
            res = self.ask('Giải thích giúp mình vì sao dòng vốn của công ty hay căng vào cuối quý')
        self.assertEqual(res['nguon'], 'ai')
        self.assertIn(str(need), res['tra_loi'])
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
        self.assertTrue(captured)
        self.assertNotIn(self.snap['ten_doanh_nghiep'], captured[0])
        self.assertNotIn(self.sme_id, captured[0])
        self.assertNotIn('rejected_eligibility', captured[0])


if __name__ == '__main__':
    unittest.main()
