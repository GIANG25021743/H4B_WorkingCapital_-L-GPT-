from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from storage.db import DEFAULT_DB_PATH, DEMO_DEFAULT_PASSWORD, ensure_ready_db, init_db, list_sme_views, submit_review
from scenarios.review import build_review_snapshot


class SmeChatApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.db = cls.tmp / 'api.db'
        shutil.copy(DEFAULT_DB_PATH, cls.db)
        init_db(cls.db)
        cls.old_env = os.environ.get('WC_DB_PATH')
        cls.old_ai = os.environ.get('SME_CHATBOT_AI')
        os.environ['SME_CHATBOT_AI'] = '0'  # không gọi AI thật trong test
        os.environ['WC_DB_PATH'] = str(cls.db)
        from app.server import app

        cls.client = TestClient(app)
        cls.sme_id = 'SME1091'
        snap = build_review_snapshot(cls.sme_id, db_path=cls.db)
        submit_review(cls.sme_id, snap, db_path=cls.db)
        res = cls.client.post('/api/auth/login', json={'username': cls.sme_id, 'password': DEMO_DEFAULT_PASSWORD})
        assert res.status_code == 200, res.text
        cls.h = {'Authorization': 'Bearer ' + res.json()['session_token']}

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.old_env is None:
            os.environ.pop('WC_DB_PATH', None)
        else:
            os.environ['WC_DB_PATH'] = cls.old_env
        if cls.old_ai is None:
            os.environ.pop('SME_CHATBOT_AI', None)
        else:
            os.environ['SME_CHATBOT_AI'] = cls.old_ai
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_requires_login(self) -> None:
        self.assertEqual(self.client.get('/api/me/chat').status_code, 401)
        self.assertEqual(self.client.post('/api/me/chat', json={'message': 'x'}).status_code, 401)

    def test_flow_persists_messages_and_views(self) -> None:
        first = self.client.get('/api/me/chat', headers=self.h).json()
        self.assertEqual(first['pending'], 'xac_nhan')
        self.assertEqual(first['messages'], [])  # lời mở đầu tính lại mỗi lần, không lưu vào lịch sử
        self.assertTrue(first['opening'])

        r = self.client.post('/api/me/chat', headers=self.h, json={'message': 'Đúng rồi', 'pending': 'xac_nhan'}).json()
        self.assertEqual(r['pending'], 'uu_tien')
        r = self.client.post('/api/me/chat', headers=self.h, json={'message': 'Ưu tiên giải ngân nhanh', 'pending': 'uu_tien'}).json()
        self.assertEqual(r['pending'], 'the_chap')
        self.assertEqual({v['kind'] for v in r['views']}, {'xac_nhan_nhu_cau', 'uu_tien'})

        state = self.client.get('/api/me/chat', headers=self.h).json()
        self.assertEqual([m['role'] for m in state['messages']][:4], ['user', 'bot', 'user', 'bot'])
        stored = {v['kind']: v['value'] for v in list_sme_views(self.sme_id, db_path=self.db)}
        self.assertEqual(stored['uu_tien'], 'giai_ngan_nhanh')

    def test_numbers_follow_current_profile_not_stored_snapshot(self) -> None:
        """Sửa hồ sơ sau khi đã gửi RM thì chatbot phải tính lại, không dùng số của bản chụp cũ."""
        import re

        from storage.db import update_financial_assessment_section

        def need_in(text: str) -> str:
            return re.search(r'Nhu cầu vốn dự kiến là \*\*([^*]+)\*\*', text).group(1)

        old = self.client.post('/api/me/chat', headers=self.h, json={'message': 'Thiếu bao nhiêu tiền?'}).json()['tra_loi']
        opening_old = self.client.get('/api/me/chat', headers=self.h).json()['opening']
        update_financial_assessment_section(self.sme_id, {'tien_kha_dung_vnd': 900_000_000}, db_path=self.db)
        new = self.client.post('/api/me/chat', headers=self.h, json={'message': 'Thiếu bao nhiêu tiền?'}).json()['tra_loi']
        opening_new = self.client.get('/api/me/chat', headers=self.h).json()['opening']
        self.assertNotEqual(old, new)
        self.assertNotEqual(opening_old, opening_new)
        self.assertNotIn(need_in(old), opening_new)

    def test_rejects_unknown_pending(self) -> None:
        r = self.client.post('/api/me/chat', headers=self.h, json={'message': 'hi', 'pending': 'muc_dich'})
        self.assertEqual(r.status_code, 400)

    def test_whatif_via_api(self) -> None:
        r = self.client.post('/api/me/chat', headers=self.h, json={'message': 'Nếu thu giảm 10% thì sao?'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['nguon'], 'tinh_thu', r.json()['tra_loi'].encode('ascii', 'replace').decode())


if __name__ == '__main__':
    unittest.main()
