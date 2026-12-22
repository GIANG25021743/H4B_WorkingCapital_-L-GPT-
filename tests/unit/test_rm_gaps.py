from __future__ import annotations
import unittest
from unittest.mock import patch
import chat.advisor as advisor
import chat.rm_chatbot as rm_chatbot
import scenarios.whatif as whatif
from scenarios.review import build_review_snapshot
from storage.db import DEFAULT_DB_PATH, ensure_ready_db


def _nokey(*a, **k):
    raise advisor.MissingApiKey('x')


class RmGapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.sid = 'SME1091'
        cls.snap = build_review_snapshot(cls.sid, db_path=DEFAULT_DB_PATH)

    def ask(self, q: str) -> dict:
        with patch.object(rm_chatbot, '_call_model', _nokey):
            return rm_chatbot.answer(q, self.snap, sme_id=self.sid)

    def test_regex_parses_new_scenarios(self) -> None:
        self.assertEqual(whatif.parse_whatif_from_text('Nếu khách trả chậm 30 ngày thì sao?'), {'tra_cham_ngay': 30})
        self.assertEqual(whatif.parse_whatif_from_text('Giả sử lãi suất giảm 1%'), {'lai_suat_delta_pt': -1.0})
        self.assertEqual(whatif.parse_whatif_from_text('Lãi suất tăng 0,5%')['lai_suat_delta_pt'], 0.5)
        ov = whatif.parse_whatif_from_text('Nếu tuần 4 thu thêm 3 tỷ thì sao?')
        self.assertEqual(ov['weekly_adjustments']['week_overrides'], [{'tuan': 4, 'thu_delta_vnd': 3_000_000_000}])
        ov = whatif.parse_whatif_from_text('Nếu tuần 6 chi giảm 200 triệu')
        self.assertEqual(ov['weekly_adjustments']['week_overrides'], [{'tuan': 6, 'chi_delta_vnd': -200_000_000}])

    def test_delay_expressed_in_weeks_months_or_words(self) -> None:
        for q, days in (('khách thanh toán chậm nửa tháng', 15), ('Giả sử khách trễ 2 tuần', 14), ('khách trả muộn một tháng', 30), ('trả chậm hai tuần', 14)):
            self.assertEqual(whatif.parse_whatif_from_text(q), {'tra_cham_ngay': days}, q)
        self.assertEqual(whatif.parse_whatif_from_text('chậm 400 ngày'), {})

    def test_delay_and_rate_change_results(self) -> None:
        base_top = self.snap['ranking'][0]
        sim = whatif.simulate_whatif(self.sid, {'lai_suat_delta_pt': -1.0}, base_snapshot=self.snap)
        top = sim['so_sanh']['top_3_gia_dinh'][0]
        self.assertLess(top['chi_phi_uoc_tinh_vnd'], base_top['chi_phi_uoc_tinh_vnd'])
        sim = whatif.simulate_whatif(self.sid, {'tra_cham_ngay': 30}, base_snapshot=self.snap)
        top = sim['so_sanh']['top_3_gia_dinh'][0]
        self.assertEqual(top['delay_simulation_status'], 'SIMULATED')
        self.assertLess(top['stress_delay_min_vnd'], base_top['stress_delay_min_vnd'])
        with self.assertRaises(ValueError):
            whatif.simulate_whatif(self.sid, {'tra_cham_ngay': 0}, base_snapshot=self.snap)

    def test_chatbot_answers_new_questions_without_ai(self) -> None:
        for q in ('Nếu khách trả chậm 30 ngày thì sao?', 'Giả sử lãi suất giảm 1%', 'Nếu tuần 4 thu thêm 3 tỷ thì sao?'):
            res = self.ask(q)
            self.assertEqual(res['nguon'], 'whatif_engine', q)

    def test_nen_duyet_is_consistent(self) -> None:
        text = self.ask('Có nên duyệt không?')['tra_loi']
        self.assertIn('đạt có điều kiện', text)
        self.assertNotIn('Hệ thống xác định có phương án an toàn', text)
        self.assertIn('còn thiếu 2/5', text)

    def test_nen_duyet_headline_and_separate_data_and_docs_for_blocked_case(self) -> None:
        snap = build_review_snapshot('SME0009', db_path=DEFAULT_DB_PATH)
        text = rm_chatbot.rm_faq.nen_duyet(snap, '')['tra_loi']
        self.assertTrue(text.startswith('**Gói #1 P-MB-WC: chưa đạt.**'))
        self.assertNotIn('đạt có điều kiện', text)
        lines = text.split('\n')
        data = [x for x in lines if x.startswith('- Dữ liệu hồ sơ đã nhập: ')]
        docs = [x for x in lines if x.startswith('- Giấy tờ pháp lý và tài chính: còn thiếu 2/5')]
        self.assertEqual((len(data), len(docs)), (1, 1))

    def test_how_to_beat_top1_same_tier_gives_cost_lever(self) -> None:
        snap = build_review_snapshot('SME0009', db_path=DEFAULT_DB_PATH)
        res = rm_chatbot.answer('Làm sao để gói này tốt hơn gói top 1?', snap, sme_id='SME0009')
        self.assertEqual(res['faq_id'], 'lam_sao_hon_hang_1')
        text = res['tra_loi']
        self.assertIn('Để P-VPB-REV xếp trên P-MB-WC', text)
        self.assertIn('Giảm chi phí vay của P-VPB-REV từ 285.768.077 đ xuống không quá', text)
        self.assertIn('không giúp P-VPB-REV vượt P-MB-WC', text)  # đổi khẩu vị Δ không đủ
        self.assertIn('chưa nêu gói cụ thể', text)

    def test_how_to_beat_top1_lower_tier_needs_coverage(self) -> None:
        snap = build_review_snapshot('SME0009', db_path=DEFAULT_DB_PATH)
        text = rm_chatbot.answer('Cần gì để gói P-TCB-OD lên top 1?', snap, sme_id='SME0009')['tra_loi']
        self.assertIn('khác nhóm mức phủ', text)
        self.assertIn('3.714.200.000', text)  # 70% của nhu cầu vốn 5.306 tỷ, làm tròn lên
        self.assertIn('vượt trần áp dụng', text)

    def test_how_to_beat_top1_edge_cases(self) -> None:
        snap = build_review_snapshot('SME0009', db_path=DEFAULT_DB_PATH)
        self.assertIn('đã là gói xếp hạng #1', rm_chatbot.answer('Làm sao để P-MB-WC tốt hơn gói top 1?', snap, sme_id='SME0009')['tra_loi'])
        self.assertIn('Không tìm thấy', rm_chatbot.answer('Làm sao để P-ZZZ-NOPE vượt gói #1?', snap, sme_id='SME0009')['tra_loi'])

    def test_rank_gap_cost_lever_is_exact(self) -> None:
        import core.rank_gap as rank_gap
        snap = build_review_snapshot('SME0009', db_path=DEFAULT_DB_PATH)
        a, b = snap['ranking'][0], snap['ranking'][1]
        res = rank_gap.analyze(a, b, snap['risk_appetite'], snap['nhu_cau_von_vnd'])
        lv = next(x for x in res['levers'] if x['part'] == 'chi_phi')
        # Thay chi phí của B bằng mức cần đạt rồi chấm điểm lại theo công thức: phải hơn A
        from core.ranking import recompute_score
        fixed = {**b, 'chi_phi_uoc_tinh_vnd': lv['cost_needed']}
        self.assertGreater(recompute_score(fixed)[0], a['diem'])
        worse = {**b, 'chi_phi_uoc_tinh_vnd': lv['cost_needed'] + 2000}
        self.assertLess(recompute_score(worse)[0], a['diem'] + 0.001)

    def test_out_of_scope_without_key(self) -> None:
        self.assertEqual(self.ask('Thời tiết hôm nay?')['tra_loi'], rm_chatbot.OUT_OF_SCOPE)
        res = self.ask('So với SME0009 thì sao?')
        self.assertEqual(res['tra_loi'], rm_chatbot.OTHER_CUSTOMER)
        self.assertEqual(self.ask('So sánh với sme 0009 về xếp hạng')['tra_loi'], rm_chatbot.OTHER_CUSTOMER)
        self.assertNotEqual(self.ask('Còn SME1091 thì xếp hạng thế nào?')['tra_loi'], rm_chatbot.OTHER_CUSTOMER)

    def test_ai_answer_naming_other_customer_is_blocked(self) -> None:
        leak = {'tra_loi': 'Khách SME0009 có nhu cầu vốn lớn hơn.', 'can_xac_minh': []}
        with patch.object(rm_chatbot, '_llm_answer', return_value=leak), patch.object(rm_chatbot, 'route_by_keywords', return_value=['rm-ranking']):
            res = rm_chatbot.answer('Cho tôi biết thêm về xếp hạng', self.snap, sme_id=self.sid)
        self.assertEqual(res['tra_loi'], rm_chatbot.OTHER_CUSTOMER)


if __name__ == '__main__':
    unittest.main()