from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from storage.db import (
    DEFAULT_DB_PATH,
    connect,
    ensure_ready_db,
    init_db,
    update_financial_assessment_section,
    update_sme_profile_section,
)

CHILD_TABLES = (
    'sme_accounts', 'sme_financial_assessments', 'sme_credit_collateral', 'weekly_cashflow_forecasts',
    'accounts_receivable', 'sales_orders', 'credit_file_items',
)


class SectionUpdateKeepsRelatedDataTests(unittest.TestCase):
    """Lưu một mục hồ sơ không được làm mất dữ liệu các mục khác (INSERT OR REPLACE từng gây cascade xóa)."""

    def setUp(self) -> None:
        ensure_ready_db(db_path=DEFAULT_DB_PATH, auto_seed=True)
        self.tmp = Path(tempfile.mkdtemp())
        self.db = self.tmp / 'u.db'
        shutil.copy(DEFAULT_DB_PATH, self.db)
        init_db(self.db)
        self.sme_id = 'SME1091'

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def counts(self) -> dict[str, int]:
        with connect(self.db) as conn:
            return {t: conn.execute(f'SELECT COUNT(*) FROM {t} WHERE sme_id = ?', (self.sme_id,)).fetchone()[0] for t in CHILD_TABLES}

    def test_profile_update_keeps_everything(self) -> None:
        before = self.counts()
        out = update_sme_profile_section(self.sme_id, {'tinh_thanh': 'Hà Nội'}, db_path=self.db)
        self.assertEqual(out['tinh_thanh'], 'Hà Nội')
        self.assertEqual(self.counts(), before)

    def test_financial_update_keeps_credit_and_applies_change(self) -> None:
        before = self.counts()
        out = update_financial_assessment_section(self.sme_id, {'tien_kha_dung_vnd': 900_000_000}, db_path=self.db)
        self.assertEqual(out['tien_kha_dung_vnd'], 900_000_000)
        self.assertEqual(self.counts(), before)


if __name__ == '__main__':
    unittest.main()
