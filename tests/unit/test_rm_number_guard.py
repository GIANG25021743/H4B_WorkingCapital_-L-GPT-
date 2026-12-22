from __future__ import annotations

import unittest
from unittest.mock import patch

import chat.rm_chatbot as rm_chatbot
import chat.rm_faq as rm_faq
from scenarios.review import build_review_snapshot
from storage.db import DEFAULT_DB_PATH, ensure_ready_db


class RmNumberGuardTests(unittest.TestCase):
    """Chatbot RM: AI không được tự viết số trong câu trả lời, số do hệ thống tính và điền."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.snap = build_review_snapshot('SME1091', db_path=DEFAULT_DB_PATH)
        assert cls.snap is not None
        cls.mods = rm_chatbot.load_modules()

    def ask(self, replies: list[dict], question: str = 'Hãy diễn giải dòng tiền của hồ sơ này'):
        with patch.object(rm_chatbot, '_call_model', side_effect=replies) as m:
            try:
                res = rm_chatbot._llm_answer(question, None, self.snap, ['rm-cashflow'], self.mods)
            except ValueError as exc:
                return None, str(exc), m
        return res, '', m

    def test_placeholders_are_filled_by_system(self) -> None:
        low = self.snap['cashflow']['so_du_thap_nhat_vnd']
        res, _, _ = self.ask([{
            'tra_loi': '**Đáy dòng tiền** là {{cashflow_so_du_thap_nhat_vnd}} vào tuần {{cashflow_tuan_so_du_thap_nhat}}.',
            'can_xac_minh': ['Kiểm tra mức an toàn {{muc_an_toan_vnd}}.'],
        }])
        self.assertIn(rm_faq.vnd(low), res['tra_loi'])
        self.assertIn(f"tuần {self.snap['cashflow']['tuan_so_du_thap_nhat']}", res['tra_loi'])
        self.assertIn(rm_faq.vnd(self.snap['muc_an_toan_vnd']), res['can_xac_minh'][0])
        self.assertNotIn('{{', res['tra_loi'] + res['can_xac_minh'][0])

    def test_formula_is_computed_by_system(self) -> None:
        safe, low = self.snap['muc_an_toan_vnd'], self.snap['cashflow']['so_du_thap_nhat_vnd']
        res, _, _ = self.ask([{'tra_loi': 'Khoảng cách tới mức an toàn là {{muc_an_toan_vnd - cashflow_so_du_thap_nhat_vnd}}.', 'can_xac_minh': []}])
        self.assertIn(rm_faq.vnd(safe - low), res['tra_loi'])

    def test_numbers_written_by_ai_are_rejected_even_when_small_or_plausible(self) -> None:
        for bad in (
            'Đáy dòng tiền rơi vào tuần 9.',
            'Lãi suất khoảng 8,5% một năm.',
            'Cần vay trong 45 ngày.',
            'Nhu cầu vốn khoảng bốn tỷ đồng.',
            'Thiếu 5.200.000.000 đ.',
        ):
            res, err, m = self.ask([{'tra_loi': bad, 'can_xac_minh': []}, {'tra_loi': bad, 'can_xac_minh': []}])
            self.assertIsNone(res, bad)
            self.assertEqual(m.call_count, 2, bad)  # được gửi lại một lần để sửa rồi bị bác

    def test_number_in_verification_list_is_also_checked(self) -> None:
        bad = {'tra_loi': 'Đáy là {{cashflow_so_du_thap_nhat_vnd}}.', 'can_xac_minh': ['Đối chiếu khoản thu 750.000.000 đ.']}
        res, _, _ = self.ask([bad, bad])
        self.assertIsNone(res)

    def test_rejection_feedback_lists_valid_slot_names(self) -> None:
        _, _, m = self.ask([
            {'tra_loi': 'Đáy ở tuần 9.', 'can_xac_minh': []},
            {'tra_loi': 'Đáy ở tuần {{cashflow_tuan_so_du_thap_nhat}}.', 'can_xac_minh': []},
        ])
        second_prompt = m.call_args_list[1].args[0]
        self.assertIn('LẦN TRƯỚC BỊ TỪ CHỐI', second_prompt)
        self.assertIn('cashflow_', second_prompt)

    def test_rule_codes_and_policy_thresholds_are_allowed(self) -> None:
        res, _, _ = self.ask([{
            'tra_loi': 'Gói bị loại theo R08 vì nguồn trả nợ chưa đủ, dự báo 26 tuần cho thấy đáy {{cashflow_so_du_thap_nhat_vnd}}.',
            'can_xac_minh': [],
        }])
        self.assertIsNotNone(res)

    def test_user_numbers_may_be_repeated(self) -> None:
        with patch.object(rm_chatbot, '_call_model', side_effect=[{'tra_loi': 'Với mức 123456 mà anh nêu, mình chưa tính được.', 'can_xac_minh': []}]):
            res = rm_chatbot._llm_answer('Nếu mức 123456 thì sao', None, self.snap, ['rm-cashflow'], self.mods)
        self.assertIn('123456', res['tra_loi'])

    def test_prompt_explains_placeholder_rules(self) -> None:
        _, _, m = self.ask([{'tra_loi': 'Đáy là {{cashflow_so_du_thap_nhat_vnd}}.', 'can_xac_minh': []}])
        self.assertIn('TUYỆT ĐỐI KHÔNG tự viết con số nào', m.call_args_list[0].args[0])


if __name__ == '__main__':
    unittest.main()
