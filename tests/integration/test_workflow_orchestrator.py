from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import scenarios.workflow_orchestrator as workflow_orchestrator
from scenarios.review import build_review_snapshot
from storage.db import (
    DEFAULT_DB_PATH,
    DEMO_DEFAULT_PASSWORD,
    connect,
    decide_review,
    ensure_ready_db,
    init_db,
    save_sme_view,
    submit_review,
)


class WorkflowOrchestratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.db = cls.tmp / 'wf.db'
        shutil.copy(DEFAULT_DB_PATH, cls.db)
        init_db(cls.db)
        cls.sme_id = 'SME1091'
        cls.old_env = os.environ.get('WC_DB_PATH')
        os.environ['WC_DB_PATH'] = str(cls.db)
        from app.server import app

        cls.client = TestClient(app)

    def setUp(self) -> None:
        with connect(self.db) as conn:
            with conn:
                conn.execute('DELETE FROM rm_reviews WHERE sme_id = ?', (self.sme_id,))
                conn.execute('DELETE FROM sme_borrowing_views WHERE sme_id = ?', (self.sme_id,))

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.old_env is None:
            os.environ.pop('WC_DB_PATH', None)
        else:
            os.environ['WC_DB_PATH'] = cls.old_env
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_permissions_enforce_rm_approval_only(self) -> None:
        ok_sme, msg_sme = workflow_orchestrator.can_perform('sme', 'rm_decide_approve')
        self.assertFalse(ok_sme)
        self.assertIn('RM', msg_sme)

        ok_sys, _ = workflow_orchestrator.can_perform('system', 'rm_decide_reject')
        self.assertFalse(ok_sys)

        blocked_state = {'gates': {'rm_submitted': True, 'risk_consistency_passed': False, 'can_rm_approve': False}}
        ok_rm, msg_rm = workflow_orchestrator.can_perform('rm', 'rm_decide_approve', blocked_state)
        self.assertFalse(ok_rm)
        self.assertIn('sai lệch', msg_rm.lower())

        ok_state = {'gates': {'rm_submitted': True, 'risk_consistency_passed': True, 'can_rm_approve': True}}
        self.assertTrue(workflow_orchestrator.can_perform('rm', 'rm_decide_approve', ok_state)[0])

    def test_workflow_has_14_steps_and_tracks_sme_confirmation(self) -> None:
        wf = workflow_orchestrator.evaluate_workflow(self.sme_id, db_path=self.db)
        self.assertEqual(len(wf['steps']), 14)
        self.assertEqual([s['order'] for s in wf['steps']], list(range(1, 15)))
        self.assertEqual(wf['current_step'], 'SME_NEED_CONFIRMATION')
        self.assertEqual(wf['current_owner'], 'sme')
        self.assertFalse(wf['gates']['can_rm_approve'])

    def test_mismatch_routes_to_clarification_before_rm(self) -> None:
        save_sme_view(self.sme_id, 'xac_nhan_nhu_cau', 'khong_khop', db_path=self.db)
        save_sme_view(self.sme_id, 'so_tien_mong_muon', '2000000000', db_path=self.db)
        wf = workflow_orchestrator.evaluate_workflow(self.sme_id, db_path=self.db)
        self.assertFalse(wf['gates']['reconciliation_ok'])
        self.assertEqual(wf['current_step'], 'SME_CLARIFICATION')

    def test_rm_return_and_approval_transitions(self) -> None:
        snap = build_review_snapshot(self.sme_id, db_path=self.db)
        rev = submit_review(self.sme_id, snap, db_path=self.db)

        wf_wait = workflow_orchestrator.evaluate_workflow(self.sme_id, db_path=self.db, snapshot=snap)
        self.assertEqual(wf_wait['overall_status'], 'cho_rm_duyet')
        self.assertEqual(wf_wait['current_step'], 'RM_DECISION')
        self.assertTrue(wf_wait['gates']['can_rm_approve'])

        decide_review(
            rev['review_id'], 'rm_test', 'RM Test', 'bo_sung',
            'Vui lòng bổ sung báo cáo tài chính.', '', db_path=self.db,
        )
        wf_ret = workflow_orchestrator.evaluate_workflow(self.sme_id, db_path=self.db, snapshot=snap)
        self.assertEqual(wf_ret['overall_status'], 'can_bo_sung_ho_so')
        self.assertEqual(wf_ret['current_step'], 'SME_CLARIFICATION')
        self.assertEqual(wf_ret['current_owner'], 'sme')

        rev2 = submit_review(self.sme_id, snap, db_path=self.db)
        decide_review(
            rev2['review_id'], 'rm_test', 'RM Test', 'duyet',
            'Đồng ý phương án.', '', db_path=self.db,
        )
        wf_done = workflow_orchestrator.evaluate_workflow(self.sme_id, db_path=self.db, snapshot=snap)
        self.assertEqual(wf_done['overall_status'], 'da_duyet')
        self.assertEqual(wf_done['current_step'], 'FINAL_NOTIFICATION')

    def test_api_workflow_requires_auth_and_returns_state(self) -> None:
        self.assertEqual(self.client.get('/api/me/workflow').status_code, 401)
        res = self.client.post('/api/auth/login', json={'username': self.sme_id, 'password': DEMO_DEFAULT_PASSWORD})
        self.assertEqual(res.status_code, 200)
        headers = {'Authorization': 'Bearer ' + res.json()['session_token']}
        wf_res = self.client.get('/api/me/workflow', headers=headers)
        self.assertEqual(wf_res.status_code, 200)
        body = wf_res.json()
        self.assertEqual(len(body['steps']), 14)
        self.assertIn('gates', body)
        self.assertIn('next_action', body)


if __name__ == '__main__':
    unittest.main()
