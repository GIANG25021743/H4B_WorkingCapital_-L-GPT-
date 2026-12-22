from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import chat.sme_chatbot as sme_chatbot
import chat.sme_proactive as sme_proactive
from scenarios.review import build_review_snapshot
from storage.db import DEFAULT_DB_PATH, ensure_ready_db, init_db, list_sme_views, save_sme_view


def _synthetic_snapshot() -> dict:
    return {
        'ket_luan_an_toan': 'chua_co_phuong_an_an_toan',
        'ho_so_chung_con_thieu': 'Báo cáo tài chính năm gần nhất|Hợp đồng đầu ra chính',
        'documents': [
            {'ma_ho_so': 'HS01', 'ten_ho_so': 'Giấy phép kinh doanh', 'trang_thai': 'co_san'},
            {'ma_ho_so': 'HS02', 'ten_ho_so': 'Báo cáo tài chính năm gần nhất', 'trang_thai': 'thieu'},
        ],
        'cashflow': {
            'nhu_cau_von_btc_vnd': 2_000_000_000,
            'muc_an_toan_btc_vnd': 300_000_000,
            'so_du_thap_nhat_vnd': -1_700_000_000,
            'tuan_so_du_thap_nhat': 6,
            'so_tuan_am': 3,
            'cac_dot_am': '4-6',
            'tuan_thung_muc_an_toan_dau_tien': 2,
            'thieu_hut_co_cau': 1,
            'chua_phuc_hoi_muc_an_toan_cuoi_ky': 1,
            'ngay_chi_trong_yeu': '2026-12-12',
        },
        'sme_summary': {
            'ngay_danh_gia': '2026-12-03',
            'ngay_chi_trong_yeu': '2026-12-12',
        },
        'ho_so_tin_dung': {
            'han_muc_tong_vnd': 1_500_000_000,
            'han_muc_chua_dung_vnd': 800_000_000,
            'loai_tsbd': 'bat_dong_san',
            'gia_tri_tsbd_vnd': 1_200_000_000,
        },
        'position': {
            'overdue_ar': 450_000_000,
            'earliest_ar_id': 'INV-009',
            'earliest_ar_day': '2026-12-20',
        },
        'ranking': [
            {
                'ma_san_pham': 'P-VPB-FACT',
                'hang': 1,
                'so_tien_tai_tro_vnd': 1_200_000_000,
                'thieu_von_vnd': 800_000_000,
                'stress_risk': 1,
                'stress_5pct_min_vnd': -150_000_000,
                'stress_delay14_min_vnd': -220_000_000,
                'delay_avg_days': 18,
                'safety_blockers': 'POST_FINANCING_NEGATIVE|FUNDING_GAP_UNVERIFIED',
                'product_docs_to_verify': 'Hóa đơn gốc đã giao hàng',
            }
        ],
    }


class SmeProactiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.env = mock.patch.dict(os.environ, {'SME_CHATBOT_AI': '0', 'SEMANTIC_ROUTER': 'off'})
        cls.env.start()
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.db = cls.tmp / 'proactive.db'
        shutil.copy(DEFAULT_DB_PATH, cls.db)
        init_db(cls.db)
        cls.sme_id = 'SME1091'
        cls.snap = build_review_snapshot(cls.sme_id, db_path=cls.db)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_detects_all_7_signals_in_priority_order(self) -> None:
        snap = _synthetic_snapshot()
        views = {'xac_nhan_nhu_cau': 'khong_khop', 'so_tien_mong_muon': '3000000000'}
        signals = sme_proactive.detect_signals(snap, views)
        ids = [s['id'] for s in signals]
        self.assertEqual(
            ids,
            [
                'structural_prolonged_negative',
                'need_mismatch',
                'repayment_risk',
                'need_exceeds_limit',
                'ar_delay_risk',
                'cashflow_below_safety_soon',
                'missing_documents',
            ],
        )

    def test_avoids_reasking_known_collateral_date_and_available_docs(self) -> None:
        snap = _synthetic_snapshot()
        signals = {s['id']: s for s in sme_proactive.detect_signals(snap, {})}

        # Đã có TSBĐ bất động sản 1,2 tỷ -> không hỏi lại có TSBĐ hay không mà hỏi bổ sung thêm
        limit_q = signals['need_exceeds_limit']['question']
        self.assertIn('Đã ghi nhận tài sản bảo đảm hiện có'.lower(), limit_q.lower())
        self.assertIn('bổ sung thêm', limit_q.lower())

        # Đã có ngày chi trọng yếu 2026-12-12 -> hỏi xác nhận mốc này chứ không hỏi nhập lại từ đầu
        date_sig = signals['cashflow_below_safety_soon']
        self.assertEqual(date_sig['pending'], 'xac_nhan_thoi_diem')
        self.assertIn('12/12/2026', date_sig['question'])

        # Nếu đã lưu ngay_can_von trong views thì không hỏi lại tín hiệu thời điểm nữa
        signals_with_date = {s['id']: s for s in sme_proactive.detect_signals(snap, {'ngay_can_von': '2026-12-12'})}
        self.assertNotIn('cashflow_below_safety_soon', signals_with_date)

        # Chứng từ có sẵn ('Giấy phép kinh doanh') không bị liệt kê là thiếu
        docs_sig = signals['missing_documents']
        self.assertNotIn('Giấy phép kinh doanh', docs_sig['missing_docs'])
        self.assertIn('Báo cáo tài chính năm gần nhất', docs_sig['missing_docs'])

    def test_opening_includes_proactive_highlights(self) -> None:
        res = sme_chatbot.start(self.snap, sme_id=self.sme_id, db_path=self.db)
        self.assertEqual(res['pending'], 'xac_nhan')
        self.assertTrue(len(res['tin_hieu_chu_dong']) >= 1)
        self.assertIn('Lưu ý từ phân tích hồ sơ', res['tra_loi'])

    def test_free_text_mismatch_triggers_reason_question(self) -> None:
        res = sme_chatbot.answer('Mình cần vay khoảng 2 tỷ', self.sme_id, self.snap, '', db_path=self.db)
        self.assertEqual(res['pending'], 'nguyen_nhan_chenh_lech')
        self.assertIn('Nguyên nhân chính', res['tra_loi'])

    def test_proactive_clarification_flow_preserves_all_tags(self) -> None:
        # Hỏi chủ động vấn đề hồ sơ
        r1 = sme_chatbot.answer('Hồ sơ có vấn đề gì cần làm rõ?', self.sme_id, _synthetic_snapshot(), '', db_path=self.db)
        self.assertEqual(r1['pending'], 'xac_minh_co_cau')

        # Trả lời -> tự lưu tag [Nguyên nhân dòng tiền âm] và chuyển tiếp sang tín hiệu kế tiếp
        r2 = sme_chatbot.answer('Do chi phí nguyên vật liệu tăng cao', self.sme_id, _synthetic_snapshot(), r1['pending'], db_path=self.db)
        self.assertNotEqual(r2['pending'], 'xac_minh_co_cau')

        # Trả lời thêm một tín hiệu nữa -> không ghi đè tag trước
        if r2['pending'] in sme_proactive.CLARIFICATION_TAGS:
            sme_chatbot.answer('Đối tác cam kết trả tuần sau', self.sme_id, _synthetic_snapshot(), r2['pending'], db_path=self.db)

        views = {v['kind']: v['value'] for v in list_sme_views(self.sme_id, db_path=self.db)}
        self.assertIn('[Nguyên nhân dòng tiền âm]: Do chi phí nguyên vật liệu tăng cao', views.get('ghi_chu', ''))

    def test_missing_docs_guidance(self) -> None:
        r = sme_chatbot.answer(
            'Hướng dẫn cách chuẩn bị chứng từ',
            self.sme_id,
            _synthetic_snapshot(),
            'bo_sung_chung_tu',
            db_path=self.db,
        )
        self.assertIn('Báo cáo tài chính năm gần nhất', r['tra_loi'])
        self.assertNotIn('Giấy phép kinh doanh', r['tra_loi'])


if __name__ == '__main__':
    unittest.main()
