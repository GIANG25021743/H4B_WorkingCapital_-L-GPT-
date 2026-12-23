"""Integration tests for persistent SME notification inbox triggered by RM decisions."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import app.server as server
from storage.db import DEFAULT_DATA_DIR, seed_from_csv


class TestSmeNotifications(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'notif_test.db'
        seed_from_csv(self.db_path, DEFAULT_DATA_DIR, reset=True)
        self._old_db = os.environ.get('WC_DB_PATH')
        os.environ['WC_DB_PATH'] = str(self.db_path)
        self.client = TestClient(server.app)

    def tearDown(self) -> None:
        if self._old_db is None:
            os.environ.pop('WC_DB_PATH', None)
        else:
            os.environ['WC_DB_PATH'] = self._old_db
        self._tmp.cleanup()

    def test_rm_decision_creates_persistent_sme_notification(self) -> None:
        sme_tok = self.client.post('/api/auth/login', json={'username': 'sme0009', 'password': 'demo123'}).json()['session_token']
        sme_h = {'Authorization': f'Bearer {sme_tok}'}

        an = self.client.post(
            '/api/me/analyze',
            headers=sme_h,
            json={'consent_data_sharing': True, 'consent_cic': True, 'purpose': 'inventory', 'delta_risk': 0},
        )
        self.assertEqual(an.status_code, 200)
        rev = an.json()['review']

        # Before RM decision: 0 notifications
        n0 = self.client.get('/api/me/notifications', headers=sme_h)
        self.assertEqual(n0.status_code, 200)
        self.assertEqual(n0.json()['unread_count'], 0)

        rm_tok = self.client.post('/api/auth/login', json={'username': 'rm01', 'password': 'demo123'}).json()['session_token']
        rm_h = {'Authorization': f'Bearer {rm_tok}'}

        dec = self.client.post(
            '/api/rm/cases/SME0009/decision',
            headers=rm_h,
            json={
                'review_id': rev['review_id'],
                'submitted_at': rev['submitted_at'],
                'decision': 'duyet',
                'ghi_chu_gui_sme': 'Mời doanh nghiệp nộp bản gốc chứng từ.',
                'ghi_chu_noi_bo': 'BI_MAT_NOI_BO_RM',
            },
        )
        self.assertEqual(dec.status_code, 200)

        # After RM decision: SME sees 1 unread notification WITHOUT internal note
        n1 = self.client.get('/api/me/notifications', headers=sme_h)
        self.assertEqual(n1.status_code, 200)
        body = n1.json()
        self.assertEqual(body['unread_count'], 1)
        item = body['items'][0]
        self.assertEqual(item['kind'], 'rm_da_duyet')
        self.assertIn('nộp bản gốc chứng từ', item['message'])
        self.assertNotIn('BI_MAT_NOI_BO_RM', str(body))

        # Mark as read
        mr = self.client.post(
            '/api/me/notifications/read',
            headers=sme_h,
            json={'notification_id': item['notification_id']},
        )
        self.assertEqual(mr.status_code, 200)
        self.assertEqual(mr.json()['unread_count'], 0)


if __name__ == '__main__':
    unittest.main()
