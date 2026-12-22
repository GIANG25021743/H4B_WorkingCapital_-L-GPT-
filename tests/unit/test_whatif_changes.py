from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

import chat.rm_chatbot as rm_chatbot
import chat.sme_chatbot as sme_chatbot
import scenarios.whatif as whatif
import scenarios.whatif_changes as wc
from scenarios.review import build_review_snapshot
from storage.db import DEFAULT_DB_PATH, ensure_ready_db, init_db, load_sme_bundle

CASE = {
    'tien_kha_dung_vnd': '1722765000',
    'doanh_thu_12_thang_vnd': '99714698000',
    'gia_tri_tsbd_vnd': '0',
    'loi_nhuan_gop_pct': '0.2673',
    'so_nam_hoat_dong': '4.5',
    'ngan_hang_chinh': 'VPBank',
}


def D(x) -> Decimal:
    return Decimal(str(x))


class UserNumbersTests(unittest.TestCase):
    def test_amounts_percent_and_week_numbers(self) -> None:
        n = wc.user_numbers('Nếu vay 3 tỷ, thu giảm 10% ở tuần 5 và thêm 500 triệu, hoặc 2 tỷ rưỡi, 2 tỷ 500 triệu, 1,5 tỷ, 1.500.000')
        for expect in (3e9, 10, 5, 5e8, 2.5e9, 1.5e9, 1_500_000):
            self.assertIn(D(expect), n, expect)

    def test_unsaid_numbers_are_absent(self) -> None:
        self.assertNotIn(D(2_222_765_000), wc.user_numbers('Tiền khả dụng tăng thêm 500 triệu'))


class ResolveChangesTests(unittest.TestCase):
    def resolve(self, changes, question, case=CASE):
        return wc.resolve_changes(changes, question, case)

    def test_add_and_sub_are_computed_from_current_value_by_code(self) -> None:
        out = self.resolve([{'field': 'tien_kha_dung_vnd', 'op': 'add', 'value': 500_000_000}], 'tiền khả dụng tăng thêm 500 triệu')
        self.assertEqual(out, {'tien_kha_dung_vnd': 1_722_765_000 + 500_000_000})
        out = self.resolve([{'field': 'tien_kha_dung_vnd', 'op': 'sub', 'value': 200_000_000}], 'tiền khả dụng giảm đi 200 triệu')
        self.assertEqual(out, {'tien_kha_dung_vnd': 1_722_765_000 - 200_000_000})

    def test_scale_pct_uses_decimal_math(self) -> None:
        out = self.resolve([{'field': 'doanh_thu_12_thang_vnd', 'op': 'scale_pct', 'value': -10}], 'doanh thu 12 tháng giảm 10%')
        self.assertEqual(out, {'doanh_thu_12_thang_vnd': 89_743_228_200})  # 99.714.698.000 x 0,9

    def test_set_values(self) -> None:
        out = self.resolve([{'field': 'gia_tri_tsbd_vnd', 'op': 'set', 'value': 3_000_000_000}], 'có thêm tài sản bảo đảm 3 tỷ')
        self.assertEqual(out, {'gia_tri_tsbd_vnd': 3_000_000_000})

    def test_ratio_fields_take_percent_points(self) -> None:
        out = self.resolve([{'field': 'loi_nhuan_gop_pct', 'op': 'set', 'value': 25}], 'biên lợi nhuận gộp đạt 25%')
        self.assertAlmostEqual(out['loi_nhuan_gop_pct'], 0.25)
        out = self.resolve([{'field': 'loi_nhuan_gop_pct', 'op': 'add', 'value': 2}], 'biên lợi nhuận tăng thêm 2%')
        self.assertAlmostEqual(out['loi_nhuan_gop_pct'], 0.2873)

    def test_weekly_percent_and_week_specific_changes(self) -> None:
        out = self.resolve([{'weekly': 'thu', 'pct': -10}], 'thu giảm 10%')
        self.assertEqual(out, {'weekly_adjustments': {'thu_pct_change': -0.1}})
        out = self.resolve([{'weekly': 'thu', 'pct': -10, 'weeks': [5, 6]}, {'weekly': 'chi', 'pct': 5, 'weeks': [5, 6]}], 'thu giảm 10% và chi tăng 5% ở tuần 5 và 6')
        self.assertEqual(out['weekly_adjustments']['weeks'], [5, 6])
        self.assertAlmostEqual(out['weekly_adjustments']['chi_pct_change'], 0.05)
        out = self.resolve([{'week': 5, 'target': 'chi', 'op': 'sub', 'value': 200_000_000}], 'tuần 5 giảm chi 200 triệu')
        self.assertEqual(out['weekly_adjustments']['week_overrides'], [{'tuan': 5, 'chi_delta_vnd': -200_000_000}])
        out = self.resolve([{'week': 5, 'target': 'thu', 'op': 'set', 'value': 1_000_000_000}], 'tuần 5 thu đạt 1 tỷ')
        self.assertEqual(out['weekly_adjustments']['week_overrides'], [{'tuan': 5, 'thu_ky_vong_vnd': 1_000_000_000}])

    def test_categorical_fields_only_allow_set(self) -> None:
        out = self.resolve([{'field': 'loai_tsbd', 'op': 'set', 'value': 'bat_dong_san'}], 'có thêm bất động sản')
        self.assertEqual(out, {'loai_tsbd': 'bat_dong_san'})
        with self.assertRaises(ValueError):
            self.resolve([{'field': 'loai_tsbd', 'op': 'add', 'value': 1}], 'thêm bất động sản')

    def test_ai_doing_the_arithmetic_is_rejected(self) -> None:
        # Người dùng nói "tăng thêm 500 triệu"; AI tự cộng ra số mục tiêu rồi đưa số đó: không truy được về câu hỏi
        with self.assertRaises(ValueError):
            self.resolve([{'field': 'tien_kha_dung_vnd', 'op': 'set', 'value': 2_222_765_000}], 'tiền khả dụng tăng thêm 500 triệu')

    def test_numbers_not_in_the_question_are_rejected(self) -> None:
        for bad in (
            [{'field': 'tien_kha_dung_vnd', 'op': 'set', 'value': 7_000_000_000}],
            [{'field': 'doanh_thu_12_thang_vnd', 'op': 'scale_pct', 'value': -20}],
            [{'weekly': 'thu', 'pct': -0.1}],  # phân số thay vì số phần trăm người dùng nói
            [{'weekly': 'thu', 'pct': -10, 'weeks': [9]}],
            [{'week': 7, 'target': 'chi', 'op': 'add', 'value': 100_000_000}],
        ):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.resolve(bad, 'tiền khả dụng tăng thêm 500 triệu, thu giảm 10%')

    def test_invalid_structures_are_rejected(self) -> None:
        q = 'tiền khả dụng tăng thêm 500 triệu thu giảm 10%'
        for bad in (
            'không phải danh sách', [], [{'field': 'khong_ton_tai', 'op': 'set', 'value': 5e8}],
            [{'field': 'tien_kha_dung_vnd', 'op': 'nhan', 'value': 5e8}],
            [{'field': 'tien_kha_dung_vnd', 'op': 'add', 'value': True}],
            [{'field': 'tien_kha_dung_vnd', 'op': 'add', 'value': 'nửa tỷ'}],
            [{'field': 'tien_kha_dung_vnd', 'op': 'add', 'value': 5e8}] * 2,  # trùng chỉ tiêu
            [{'weekly': 'thu', 'pct': -10, 'weeks': [5]}, {'weekly': 'chi', 'pct': 10}],  # khác nhóm tuần
            [{'weekly': 'luong', 'pct': 10}], [{'x': 1}], ['chuỗi'],
        ):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.resolve(bad, q + ' tuần 5')

    def test_missing_current_value_cannot_be_added_to(self) -> None:
        with self.assertRaises(ValueError):
            self.resolve([{'field': 'tien_kha_dung_vnd', 'op': 'add', 'value': 5e8}], 'thêm 500 triệu', case={})

    def test_too_many_changes_rejected(self) -> None:
        many = [{'week': w, 'target': 'thu', 'op': 'add', 'value': 100_000_000} for w in range(1, 11)]
        with self.assertRaises(ValueError):
            self.resolve(many, 'thêm 100 triệu các tuần 1 2 3 4 5 6 7 8 9 10')


class ExtractOverridesTests(unittest.TestCase):
    def test_returns_overrides_when_ai_output_is_valid(self) -> None:
        model = mock.Mock(return_value={'changes': [{'field': 'tien_kha_dung_vnd', 'op': 'add', 'value': 500_000_000}]})
        out = wc.extract_overrides('tiền khả dụng tăng thêm 500 triệu', CASE, {}, '', model)
        self.assertEqual(out, {'tien_kha_dung_vnd': 2_222_765_000})
        prompt = model.call_args.args[0]
        self.assertIn('KHÔNG tự cộng, trừ, nhân, chia', prompt)
        self.assertIn('tien_kha_dung_vnd: Tiền khả dụng đầu kỳ', prompt)

    def test_returns_empty_for_invalid_or_untraceable_output(self) -> None:
        for reply in ({'changes': [{'field': 'tien_kha_dung_vnd', 'op': 'set', 'value': 9_999_000_000}]}, {'changes': []}, {'overrides': {'tien_kha_dung_vnd': 5e8}}, {}, [], None):
            self.assertEqual(wc.extract_overrides('tiền khả dụng tăng thêm 500 triệu', CASE, {}, '', lambda _p, r=reply: r), {})

    def test_provider_errors_propagate_to_caller(self) -> None:
        with self.assertRaises(RuntimeError):
            wc.extract_overrides('x', CASE, {}, '', mock.Mock(side_effect=RuntimeError('503')))


class EngineIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.db = cls.tmp / 'wi.db'
        shutil.copy(DEFAULT_DB_PATH, cls.db)
        init_db(cls.db)
        cls.sme_id = 'SME1091'
        cls.snap = build_review_snapshot(cls.sme_id, db_path=cls.db)
        cls.cur = int(load_sme_bundle(cls.sme_id, db_path=cls.db)['raw_merged_case']['tien_kha_dung_vnd'])

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_sme_applies_code_computed_value_to_engine(self) -> None:
        fake = {'changes': [{'field': 'tien_kha_dung_vnd', 'op': 'add', 'value': 500_000_000}]}
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', return_value=fake):
            res = sme_chatbot.answer('Nếu tiền khả dụng tăng thêm 500 triệu thì sao?', self.sme_id, self.snap, '', db_path=self.db)
        self.assertEqual(res['nguon'], 'tinh_thu')
        self.assertIn(whatif._vnd(self.cur), res['tra_loi'])  # số hiện tại do code lấy từ hồ sơ
        self.assertIn(whatif._vnd(self.cur + 500_000_000), res['tra_loi'])  # số mới do code cộng

    def test_sme_rejects_ai_precomputed_target_and_never_applies_it(self) -> None:
        wrong = self.cur + 500_000_000
        fake = {'changes': [{'field': 'tien_kha_dung_vnd', 'op': 'set', 'value': wrong}]}  # AI tự cộng rồi đặt giá trị
        with mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '1'}), mock.patch.object(sme_chatbot, '_model', return_value=fake):
            res = sme_chatbot.answer('Nếu tiền khả dụng tăng thêm 500 triệu thì sao?', self.sme_id, self.snap, '', db_path=self.db)
        self.assertNotIn(f'-> {whatif._vnd(wrong)}', res['tra_loi'])

    def test_rm_applies_code_computed_value_to_engine(self) -> None:
        fake = {'changes': [{'field': 'tien_kha_dung_vnd', 'op': 'sub', 'value': 200_000_000}]}
        with mock.patch.object(rm_chatbot, '_call_model', side_effect=[fake, rm_chatbot.MissingApiKey('no key')]):
            res = rm_chatbot.answer(
                'Nếu tiền khả dụng giảm đi 200 triệu thì sao?', self.snap, sme_id=self.sme_id, db_path=self.db,
            )
        self.assertIn('whatif', res)
        self.assertIn(whatif._vnd(self.cur - 200_000_000), res['tra_loi'])


if __name__ == '__main__':
    unittest.main()
