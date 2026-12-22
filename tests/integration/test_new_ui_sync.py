from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.server import SAMPLE_CASE_META, app
from storage.db import DEFAULT_DB_PATH, connect, ensure_ready_db


class NewUiBackendSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls._tmp.name) / 'sync_test.db'
        shutil.copy2(DEFAULT_DB_PATH, cls.db_path)
        with connect(cls.db_path) as conn:
            with conn:
                conn.execute('DELETE FROM rm_reviews')
                conn.execute('DELETE FROM sme_session_events')
                conn.execute('DELETE FROM sme_consents')
        cls._old_env = os.environ.get('WC_DB_PATH')
        os.environ['WC_DB_PATH'] = str(cls.db_path)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._old_env is None:
            os.environ.pop('WC_DB_PATH', None)
        else:
            os.environ['WC_DB_PATH'] = cls._old_env
        cls._tmp.cleanup()

    def test_meta_and_all_8_featured_demo_cases_login(self) -> None:
        for route in ('/', '/static/styles.css', '/static/app.js'):
            res = self.client.get(route)
            self.assertEqual(res.status_code, 200, f'Static route failed: {route}')

        r = self.client.get('/api/meta')
        self.assertEqual(r.status_code, 200)
        meta = r.json()
        self.assertIn('purposes', meta)
        self.assertIn('return_reasons', meta)
        self.assertIn('reject_reasons', meta)

        featured_ids = [d['sme_id'] for d in meta['demo_accounts'] if d.get('featured')]
        self.assertEqual(set(featured_ids), set(SAMPLE_CASE_META.keys()))

        for sid in SAMPLE_CASE_META:
            lg = self.client.post('/api/auth/login', json={'username': sid.lower(), 'password': 'demo123'})
            self.assertEqual(lg.status_code, 200, f'Login failed for {sid}: {lg.text}')
            self.assertEqual(lg.json()['sme_id'], sid)

    def test_full_4_step_flow_rm_edits_cross_audit_replay_and_rm_chatbot(self) -> None:
        # 1. SME0009 đăng nhập
        lg = self.client.post('/api/auth/login', json={'username': 'sme0009', 'password': 'demo123'}).json()
        sme_hdr = {'Authorization': f"Bearer {lg['session_token']}"}

        # 2. Bước 0 -> Bước 1: Xem trước dòng tiền 26 tuần (chưa gửi RM)
        cf = self.client.post(
            '/api/me/cashflow-preview',
            headers=sme_hdr,
            json={'consent_data_sharing': True, 'consent_cic': True, 'purpose': 'inventory'},
        )
        self.assertEqual(cf.status_code, 200, cf.text)
        cf_data = cf.json()
        self.assertEqual(cf_data['purpose'], 'inventory')
        self.assertEqual(len(cf_data['cashflow_forecast']['weekly_26']), 26)
        self.assertGreater(len(cf_data['cashflow_forecast']['triggers']), 0)
        self.assertGreater(cf_data['position']['receivable'], 0)
        self.assertGreater(cf_data['position']['payable'], 0)

        # Chưa có bản ghi gửi RM ở bước 1
        rev_before = self.client.get('/api/me/review', headers=sme_hdr).json()
        self.assertEqual(rev_before['status'], 'chua_gui')

        # Đổi mục đích sử dụng vốn ở bước 1
        p_res = self.client.put('/api/me/purpose', headers=sme_hdr, json={'purpose': 'supplier'})
        self.assertEqual(p_res.status_code, 200)
        self.assertEqual(p_res.json()['purpose'], 'supplier')

        # 3. Bước 2: Xem trước trọng số & thống kê ẩn danh (không lộ mã sản phẩm)
        ra = self.client.post('/api/me/risk-appetite', headers=sme_hdr, json={'delta_risk': -6})
        self.assertEqual(ra.status_code, 200)
        ra_data = ra.json()
        cp = ra_data['choice_preview']
        self.assertIsNotNone(cp)
        self.assertGreater(cp['eligible_count'], 0)
        self.assertIn('lead_min_days', cp)
        self.assertIn('cost_min_vnd', cp)
        self.assertNotIn('ma_san_pham', str(cp))

        # 4. Bước 2 -> Bước 3: Xác nhận trọng số, chạy chấm chéo & gửi RM
        an = self.client.post(
            '/api/me/analyze',
            headers=sme_hdr,
            json={'consent_data_sharing': True, 'consent_cic': True, 'delta_risk': -6, 'purpose': 'supplier'},
        )
        self.assertEqual(an.status_code, 200, an.text)
        an_data = an.json()
        self.assertTrue(an_data['cross_audit']['passed'])
        self.assertEqual(len(an_data['cross_audit']['scores']), 4)
        self.assertEqual(an_data['review']['status'], 'cho_rm_duyet')

        # SME vẫn lấy được danh sách các gói vay kèm nhãn trạng thái chờ duyệt
        rk_pending = self.client.get('/api/me/ranking', headers=sme_hdr)
        self.assertEqual(rk_pending.status_code, 200)
        rk_p_data = rk_pending.json()
        self.assertEqual(rk_p_data['review_meta']['status'], 'cho_rm_duyet')
        self.assertGreaterEqual(len(rk_p_data['all_offers']), len(rk_p_data['ranking']))
        first_offer = rk_p_data['all_offers'][0]
        self.assertEqual(
            first_offer['tien_lai_vnd'] + first_offer['phi_khoan_vay_vnd'],
            first_offer['chi_phi_uoc_tinh_vnd'],
        )
        self.assertEqual(len(first_offer['diem_thanh_phan']), 4)
        self.assertEqual(len(rk_p_data['sensitivity']), 3)

        # 5. SME gửi đề nghị giảm số tiền vay trong lúc chờ RM
        need_vnd = rk_p_data['nhu_cau_von_vnd']
        bad_req = self.client.post(
            '/api/me/review/request-amount',
            headers=sme_hdr,
            json={'amount_vnd': need_vnd + 1_000_000, 'note': 'Vượt nhu cầu'},
        )
        self.assertEqual(bad_req.status_code, 400)

        lower_amt = need_vnd - 500_000_000
        ok_req = self.client.post(
            '/api/me/review/request-amount',
            headers=sme_hdr,
            json={'amount_vnd': lower_amt, 'note': 'Đã thu hồi được 500 triệu công nợ'},
        )
        self.assertEqual(ok_req.status_code, 200, ok_req.text)
        self.assertEqual(ok_req.json()['review']['requested']['amount'], lower_amt)

        # 6. RM đăng nhập, xem hồ sơ, thử lỗi chấm chéo trên bản sao và hỏi Chatbot
        rm_lg = self.client.post('/api/auth/login', json={'username': 'rm01', 'password': 'demo123'}).json()
        rm_hdr = {'Authorization': f"Bearer {rm_lg['session_token']}"}

        rm_case = self.client.get('/api/rm/cases/SME0009', headers=rm_hdr)
        self.assertEqual(rm_case.status_code, 200)
        rv = rm_case.json()
        self.assertEqual(rv['requested']['amount'], lower_amt)
        self.assertTrue(rv['snapshot']['cross_audit']['passed'])

        for fault in ('balance', 'weight'):
            rep = self.client.post('/api/rm/cases/SME0009/audit-replay', headers=rm_hdr, json={'error': fault})
            self.assertEqual(rep.status_code, 200)
            self.assertFalse(rep.json()['audit']['passed'], f'Replay {fault} should block')

        # Bản thật trong DB không bị ảnh hưởng bởi replay
        rv_after_replay = self.client.get('/api/rm/cases/SME0009', headers=rm_hdr).json()
        self.assertTrue(rv_after_replay['snapshot']['cross_audit']['passed'])

        # RM Chatbot vẫn hoạt động bình thường trên snapshot mở rộng
        chat_res = self.client.post(
            '/api/rm/cases/SME0009/chat',
            headers=rm_hdr,
            json={'message': 'Doanh nghiệp thiếu vốn bao nhiêu?', 'history': []},
        )
        self.assertEqual(chat_res.status_code, 200)
        self.assertIn('tra_loi', chat_res.json())

        # 7. RM chỉnh sửa phương án & số tiền trước khi duyệt (thiếu lý do why -> bị chặn 400)
        vpb_offer = next(o for o in rv['snapshot']['all_offers'] if o['nha_cung_cap'] == 'VPBank')
        edited_amt = min(vpb_offer['so_tien_tai_tro_vnd'], lower_amt)

        missing_why = self.client.post(
            '/api/rm/cases/SME0009/decision',
            headers=rm_hdr,
            json={
                'review_id': rv['review_id'],
                'submitted_at': rv['submitted_at'],
                'decision': 'duyet',
                'edit': {
                    'title': 'Đề xuất có điều kiện · P-VPB-REV',
                    'reason': 'Phù hợp tài sản hàng tồn kho và số tiền khách hàng đề nghị.',
                    'code': vpb_offer['ma_san_pham'],
                    'amount': edited_amt,
                    'docs': ['Xác nhận tồn kho thực tế'],
                    'note': 'Chuẩn bị bảng kê tồn kho khi làm việc trực tiếp.',
                    'why': '',
                },
            },
        )
        self.assertEqual(missing_why.status_code, 400)

        # Có đủ lý do nội bộ why -> duyệt thành công, tính lại lãi & phí
        ok_decide = self.client.post(
            '/api/rm/cases/SME0009/decision',
            headers=rm_hdr,
            json={
                'review_id': rv['review_id'],
                'submitted_at': rv['submitted_at'],
                'decision': 'duyet',
                'ghi_chu_noi_bo': 'Khách hàng truyền thống tốt.',
                'edit': {
                    'title': f"Đề xuất có điều kiện · {vpb_offer['ma_san_pham']}",
                    'reason': 'Phù hợp tài sản hàng tồn kho và số tiền doanh nghiệp đề nghị.',
                    'code': vpb_offer['ma_san_pham'],
                    'amount': edited_amt,
                    'docs': ['Xác nhận tồn kho thực tế'],
                    'note': 'Chuẩn bị bảng kê tồn kho khi làm việc trực tiếp.',
                    'why': 'Điều chỉnh sang gói VPBank theo mức vay khách đề nghị.',
                },
            },
        )
        self.assertEqual(ok_decide.status_code, 200, ok_decide.text)

        # 8. SME xem kết quả đã duyệt: thấy gói vay gắn nhãn + thay đổi của RM, nhưng KHÔNG thấy why / ghi_chu_noi_bo
        sme_rev_final = self.client.get('/api/me/review', headers=sme_hdr).json()
        self.assertEqual(sme_rev_final['status'], 'rm_da_duyet')
        self.assertNotIn('ghi_chu_noi_bo', sme_rev_final)
        self.assertNotIn('why', sme_rev_final['rm_edits'])
        self.assertEqual(sme_rev_final['rm_edits']['selected_code'], vpb_offer['ma_san_pham'])

        sme_rk_final = self.client.get('/api/me/ranking', headers=sme_hdr).json()
        self.assertEqual(sme_rk_final['review_meta']['status'], 'rm_da_duyet')
        self.assertNotIn('why', sme_rk_final['rm_edits'])
        edited_pkg = next(o for o in sme_rk_final['all_offers'] if o['ma_san_pham'] == vpb_offer['ma_san_pham'])
        self.assertEqual(edited_pkg['so_tien_tai_tro_vnd'], edited_amt)
        self.assertTrue(edited_pkg.get('rm_da_chinh'))

        # 9. Thu hồi đồng ý cuối phiên
        rev_c = self.client.post('/api/me/consent/revoke', headers=sme_hdr)
        self.assertEqual(rev_c.status_code, 200)
        b_after = self.client.get('/api/me/bundle', headers=sme_hdr).json()
        self.assertIsNone(b_after['consent'])


if __name__ == '__main__':
    unittest.main()
